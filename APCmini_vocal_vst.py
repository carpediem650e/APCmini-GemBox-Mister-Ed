# APCmini_vocal_vst.py
"""Transcription chant -> MIDI + rendu VST3 / synthese (gamme + timbre) sur pad libre."""

from pathlib import Path
import json
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import numpy as np
import soundfile as sf

from APCmini_config import SCENES, TRACKS

DEFAULT_VST3_PATH = r"C:\Program Files\Common Files\VST3\Analog Lab V.vst3"

ROOT_NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
SCALE_INTERVALS = {
    "Chromatique": None,
    "Majeure": (0, 2, 4, 5, 7, 9, 11),
    "Mineure": (0, 2, 3, 5, 7, 8, 10),
    "Mineure harm.": (0, 2, 3, 5, 7, 8, 11),
    "Mineure mel.": (0, 2, 3, 5, 7, 9, 11),
    "Penta min.": (0, 3, 5, 7, 10),
    "Penta maj.": (0, 2, 4, 7, 9),
    "Blues min.": (0, 3, 5, 6, 7, 10),
    "Blues maj.": (0, 2, 3, 4, 7, 9),
    "Dorienne": (0, 2, 3, 5, 7, 9, 10),
    "Phrygienne": (0, 1, 3, 5, 7, 8, 10),
    "Phryg. dom.": (0, 1, 4, 5, 7, 8, 10),
    "Lydienne": (0, 2, 4, 6, 7, 9, 11),
    "Lydienne dom.": (0, 2, 4, 6, 7, 9, 10),
    "Mixolydienne": (0, 2, 4, 5, 7, 9, 10),
    "Locrienne": (0, 1, 3, 5, 6, 8, 10),
    "Altered": (0, 1, 3, 4, 6, 8, 10),
    "Tons entiers": (0, 2, 4, 6, 8, 10),
    "Diminuee D-T": (0, 1, 3, 4, 6, 7, 9, 10),
    "Hirajoshi": (0, 2, 3, 7, 8),
}
TIMBRES = ("Piano", "Rhodes", "Nappe", "Clavinet", "Orgue", "Basse ronde", "Cello")


def _build_scale_pcs(root_name: str, scale_name: str) -> set[int] | None:
    intervals = SCALE_INTERVALS.get(scale_name)
    if not intervals:
        return None
    root_idx = ROOT_NOTES.index(root_name) if root_name in ROOT_NOTES else 0
    return {(root_idx + step) % 12 for step in intervals}


def _find_free_slot(self, src_track: int, src_scene: int):
    for t in range(src_track + 1, TRACKS):
        if self.sounds[t][src_scene] is None:
            return src_scene, t
    for t in range(TRACKS):
        if t != src_track and self.sounds[t][src_scene] is None:
            return src_scene, t
    for s in range(SCENES):
        for t in range(TRACKS):
            if self.sounds[t][s] is None:
                return s, t
    return None, None


def _yin_pitch_hz(frame: np.ndarray, sr: int, fmin: float = 85.0, fmax: float = 1050.0) -> float:
    n = len(frame)
    tau_min = max(2, int(sr / fmax))
    tau_max = min(n // 2, int(sr / fmin))
    if tau_max <= tau_min:
        return 0.0
    diff = np.zeros(tau_max + 1, dtype=np.float32)
    for tau in range(1, tau_max + 1):
        delta = frame[:-tau] - frame[tau:]
        diff[tau] = float(np.dot(delta, delta))
    cmnd = np.ones_like(diff)
    running = 0.0
    for tau in range(1, tau_max + 1):
        running += float(diff[tau])
        cmnd[tau] = diff[tau] * tau / running if running > 1e-9 else 1.0
    for tau in range(tau_min, tau_max):
        if cmnd[tau] < 0.28:
            while tau + 1 < tau_max and cmnd[tau + 1] < cmnd[tau]:
                tau += 1
            return float(sr) / float(tau)
    best_tau = int(tau_min + np.argmin(cmnd[tau_min:tau_max]))
    if cmnd[best_tau] < 0.45:
        return float(sr) / float(best_tau)
    return 0.0


def extract_melody_events(
    audio: np.ndarray,
    sr: int,
    bpm: float,
    subdiv: int = 4,
    rms_gate: float = 0.015,
    min_note_sec: float = 0.08,
    scale_pcs: set[int] | None = None,
) -> list[tuple[float, float, int, int]]:
    mono = audio.mean(axis=1) if audio.ndim == 2 else np.asarray(audio, dtype=np.float32)
    win = 2048
    hop = 512
    if len(mono) < win:
        return []

    raw_notes = []
    raw_rms = []
    for pos in range(0, len(mono) - win + 1, hop):
        frame = mono[pos : pos + win]
        rms = float(np.sqrt(np.mean(frame * frame)))
        raw_rms.append(rms)
        if rms < rms_gate:
            raw_notes.append(-1)
            continue
        hz = _yin_pitch_hz(frame, sr)
        if hz <= 0.0:
            raw_notes.append(-1)
            continue
        note = int(round(69.0 + 12.0 * np.log2(hz / 440.0)))
        if scale_pcs:
            if (note % 12) not in scale_pcs:
                note = min(
                    range(note - 2, note + 3),
                    key=lambda cand: (0 if (cand % 12) in scale_pcs else 99, abs(cand - note)),
                )
        raw_notes.append(max(24, min(108, note)))

    smooth = list(raw_notes)
    for i in range(2, len(raw_notes) - 2):
        w = [x for x in raw_notes[i - 2 : i + 3] if x >= 0]
        smooth[i] = int(np.median(w)) if len(w) >= 3 else -1

    grid_sec = (60.0 / max(40.0, float(bpm))) / float(max(1, subdiv))
    hop_sec = hop / float(sr)
    events = []
    cur_note = -1
    start_idx = 0
    peaks = []
    for idx, note in enumerate(smooth + [-1]):
        if note == cur_note:
            if cur_note >= 0 and idx < len(raw_rms):
                peaks.append(raw_rms[idx])
            continue
        if cur_note >= 0:
            t0 = start_idx * hop_sec
            t1 = idx * hop_sec
            if (t1 - t0) >= min_note_sec:
                q0 = round(t0 / grid_sec) * grid_sec
                q1 = max(q0 + grid_sec, round(t1 / grid_sec) * grid_sec)
                vel = int(max(45, min(122, round((max(peaks) if peaks else 0.1) * 420.0))))
                events.append((q0, q1 - q0, cur_note, vel))
        cur_note = note
        start_idx = idx
        peaks = [raw_rms[idx]] if (cur_note >= 0 and idx < len(raw_rms)) else []
    return events


def _save_midi_file(events, out_mid: Path, bpm: float):
    import mido

    mid = mido.MidiFile(ticks_per_beat=480)
    trk = mido.MidiTrack()
    mid.tracks.append(trk)
    tempo = mido.bpm2tempo(float(bpm))
    trk.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))
    msgs = []
    for start_s, dur_s, note, vel in events:
        t_on = max(0, int(round(mido.second2tick(start_s, 480, tempo))))
        t_off = max(t_on + 1, int(round(mido.second2tick(start_s + dur_s, 480, tempo))))
        msgs.append((t_on, 1, mido.Message("note_on", note=int(note), velocity=int(vel), time=0)))
        msgs.append((t_off, 0, mido.Message("note_off", note=int(note), velocity=0, time=0)))
    msgs.sort(key=lambda item: (item[0], item[1]))
    last_tick = 0
    for tick, _prio, msg in msgs:
        msg.time = tick - last_tick
        last_tick = tick
        trk.append(msg)
    mid.save(str(out_mid))


def _render_synth_numpy(events, duration_sec: float, sample_rate: int, timbre: str = "Piano") -> np.ndarray:
    total = max(1, int(round(float(duration_sec) * float(sample_rate))))
    left = np.zeros(total, dtype=np.float32)
    right = np.zeros(total, dtype=np.float32)

    for start_s, dur_s, midi_note, vel in events:
        i0 = max(0, int(round(float(start_s) * sample_rate)))
        if i0 >= total:
            continue
        tail_map = {
            "Nappe": 0.55,
            "Cello": 0.30,
            "Rhodes": 0.40,
            "Orgue": 0.06,
            "Clavinet": 0.08,
            "Basse ronde": 0.14,
            "Piano": 0.35,
        }
        tail_s = tail_map.get(timbre, 0.35)
        note_len = min(total - i0, max(64, int(round((float(dur_s) + tail_s) * sample_rate))))
        t = np.arange(note_len, dtype=np.float32) / float(sample_rate)
        note_eff = float(midi_note) - 12.0 if timbre == "Basse ronde" else float(midi_note)
        f0 = 440.0 * (2.0 ** ((note_eff - 69.0) / 12.0))
        amp = (float(vel) / 127.0) * 0.28

        if timbre == "Rhodes":
            trem = (1.0 + 0.16 * np.sin(2.0 * np.pi * 4.5 * t)).astype(np.float32)
            tone_l = (
                1.00 * np.sin(2.0 * np.pi * f0 * t) * np.exp(-t * 1.8)
                + 0.34 * np.sin(2.0 * np.pi * (f0 * 2.0) * t) * np.exp(-t * 5.0)
                + 0.14 * np.sin(2.0 * np.pi * (f0 * 7.0) * t) * np.exp(-t * 28.0)
            ).astype(np.float32) * trem
            tone_r = tone_l
            att_s = 0.004
        elif timbre == "Nappe":
            tone_l = (
                0.70 * np.sin(2.0 * np.pi * (f0 * 0.997) * t)
                + 0.45 * np.sin(2.0 * np.pi * (f0 * 2.002) * t)
                + 0.20 * np.sin(2.0 * np.pi * (f0 * 3.0) * t)
            ).astype(np.float32)
            tone_r = (
                0.70 * np.sin(2.0 * np.pi * (f0 * 1.003) * t)
                + 0.45 * np.sin(2.0 * np.pi * (f0 * 1.998) * t)
                + 0.20 * np.sin(2.0 * np.pi * (f0 * 3.0) * t)
            ).astype(np.float32)
            att_s = min(0.09, max(0.015, float(dur_s) * 0.35))
        elif timbre == "Clavinet":
            tone_l = (
                0.85 * np.sin(2.0 * np.pi * f0 * t) * np.exp(-t * 7.5)
                + 0.62 * np.sin(2.0 * np.pi * (f0 * 2.0) * t) * np.exp(-t * 9.0)
                + 0.45 * np.sin(2.0 * np.pi * (f0 * 3.0) * t) * np.exp(-t * 12.0)
                + 0.28 * np.sin(2.0 * np.pi * (f0 * 5.0) * t) * np.exp(-t * 18.0)
            ).astype(np.float32)
            tone_r = tone_l
            att_s = 0.002
        elif timbre == "Orgue":
            rot = (1.0 + 0.14 * np.sin(2.0 * np.pi * 6.0 * t)).astype(np.float32)
            rot_r = (1.0 - 0.14 * np.sin(2.0 * np.pi * 6.0 * t)).astype(np.float32)
            base_org = (
                0.75 * np.sin(2.0 * np.pi * (f0 * 0.5) * t)
                + 0.90 * np.sin(2.0 * np.pi * f0 * t)
                + 0.45 * np.sin(2.0 * np.pi * (f0 * 2.0) * t)
                + 0.30 * np.sin(2.0 * np.pi * (f0 * 3.0) * t)
                + 0.18 * np.sin(2.0 * np.pi * (f0 * 4.0) * t)
            ).astype(np.float32)
            tone_l = base_org * rot
            tone_r = base_org * rot_r
            att_s = 0.006
        elif timbre == "Basse ronde":
            tone_l = (
                1.00 * np.sin(2.0 * np.pi * f0 * t) * np.exp(-t * 3.2)
                + 0.32 * np.sin(2.0 * np.pi * (f0 * 2.0) * t) * np.exp(-t * 6.5)
                + 0.08 * np.sin(2.0 * np.pi * (f0 * 3.0) * t) * np.exp(-t * 12.0)
            ).astype(np.float32)
            tone_r = tone_l
            att_s = 0.005
        elif timbre == "Cello":
            vib = (1.0 + 0.0045 * np.sin(2.0 * np.pi * 5.4 * t)).astype(np.float32)
            ph = (2.0 * np.pi * f0 * np.cumsum(vib) / float(sample_rate)).astype(np.float32)
            bow = np.zeros(note_len, dtype=np.float32)
            for h_idx in range(1, 7):
                bow += (1.0 / float(h_idx)) * np.sin(ph * float(h_idx))
            tone_l = bow * 0.65
            tone_r = bow * 0.65
            att_s = min(0.065, max(0.015, float(dur_s) * 0.25))
        else:
            tone_l = (
                1.00 * np.sin(2.0 * np.pi * f0 * t) * np.exp(-t * 2.4)
                + 0.42 * np.sin(2.0 * np.pi * (f0 * 2.0012) * t) * np.exp(-t * 4.2)
                + 0.18 * np.sin(2.0 * np.pi * (f0 * 3.0038) * t) * np.exp(-t * 6.8)
                + 0.08 * np.sin(2.0 * np.pi * (f0 * 4.0085) * t) * np.exp(-t * 9.5)
            ).astype(np.float32)
            tone_r = tone_l
            att_s = 0.005

        att = min(note_len, max(8, int(round(att_s * sample_rate))))
        ramp_in = np.linspace(0.0, 1.0, att, dtype=np.float32)
        tone_l = tone_l.copy()
        tone_r = tone_r.copy()
        tone_l[:att] *= ramp_in
        tone_r[:att] *= ramp_in

        rel_start = min(note_len, max(att, int(round(float(dur_s) * sample_rate))))
        rel_len = note_len - rel_start
        if rel_len > 1:
            ramp_out = np.linspace(1.0, 0.0, rel_len, dtype=np.float32)
            tone_l[rel_start:] *= ramp_out
            tone_r[rel_start:] *= ramp_out

        left[i0 : i0 + note_len] += tone_l * amp
        right[i0 : i0 + note_len] += tone_r * amp

    out = np.column_stack((left, right)).astype(np.float32)
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 1e-6:
        out *= 0.70 / peak
    return out


def _ask_vocal_options(self):
    saved_root = getattr(self, "_last_vocal_root", "C")
    saved_scale = getattr(self, "_last_vocal_scale", "Mineure")
    saved_timbre = getattr(self, "_last_vocal_timbre", "Piano")

    dlg = tk.Toplevel(self.root)
    dlg.title("Chant -> MIDI / VST3")
    dlg.configure(bg="#1f2937", padx=18, pady=14, highlightthickness=2, highlightbackground="#6366f1")
    dlg.resizable(False, False)
    dlg.transient(self.root)

    res = {"ok": False}
    root_var = tk.StringVar(value=saved_root)
    scale_var = tk.StringVar(value=saved_scale)
    timbre_var = tk.StringVar(value=saved_timbre)

    r1 = tk.Frame(dlg, bg="#1f2937")
    r1.pack(fill="x", pady=4)
    tk.Label(r1, text="Tonalite :", bg="#1f2937", fg="#f8fafc", font=("Segoe UI", 9, "bold"), width=12, anchor="w").pack(side="left")
    ttk.Combobox(r1, textvariable=root_var, values=ROOT_NOTES, state="readonly", width=6, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))
    ttk.Combobox(r1, textvariable=scale_var, values=tuple(SCALE_INTERVALS.keys()), state="readonly", width=16, font=("Segoe UI", 9, "bold")).pack(side="left")

    r2 = tk.Frame(dlg, bg="#1f2937")
    r2.pack(fill="x", pady=4)
    tk.Label(r2, text="Timbre repli :", bg="#1f2937", fg="#f8fafc", font=("Segoe UI", 9, "bold"), width=12, anchor="w").pack(side="left")
    ttk.Combobox(r2, textvariable=timbre_var, values=TIMBRES, state="readonly", width=13, font=("Segoe UI", 9, "bold")).pack(side="left")

    def _validate(_e=None):
        res["ok"] = True
        dlg.destroy()

    btns = tk.Frame(dlg, bg="#1f2937")
    btns.pack(fill="x", pady=(12, 0))
    tk.Button(btns, text="Annuler", command=dlg.destroy, bg="#374151", fg="#ffffff", font=("Segoe UI", 9, "bold"), padx=12, pady=4, cursor="hand2").pack(side="right", padx=(6, 0))
    tk.Button(btns, text="Convertir", command=_validate, bg="#4f46e5", fg="#ffffff", font=("Segoe UI", 9, "bold"), padx=14, pady=4, cursor="hand2").pack(side="right")

    dlg.bind("<Return>", _validate)
    dlg.bind("<Escape>", lambda _e: dlg.destroy())
    try:
        import APCmini_dialogs
        APCmini_dialogs.center_on_parent(dlg, self.root)
    except Exception:
        pass
    dlg.grab_set()
    dlg.focus_set()
    self.root.wait_window(dlg)
    if not res["ok"]:
        return None
    self._last_vocal_root = root_var.get()
    self._last_vocal_scale = scale_var.get()
    self._last_vocal_timbre = timbre_var.get()
    return self._last_vocal_root, self._last_vocal_scale, self._last_vocal_timbre


def vocal_pad_to_vst3(self, track: int, scene: int):
    if getattr(self, "_vocal_vst_running", False):
        return
    key = (track, scene)
    src_path = self.clip_paths.get(key)
    sound = self.sounds[track][scene]
    if sound is None or not src_path or not Path(src_path).exists():
        if hasattr(self, "status"):
            self.status.config(text="Ce pad est vide (aucune prise voix).", fg="#fbbf24")
        return

    dst_scene, dst_track = _find_free_slot(self, track, scene)
    if dst_scene is None:
        messagebox.showwarning(
            "Grille pleine",
            "Aucun pad libre disponible pour recevoir la piste VST3.",
            parent=self.root,
        )
        return

    opts = _ask_vocal_options(self)
    if opts is None:
        return
    root_name, scale_name, timbre = opts
    scale_pcs = _build_scale_pcs(root_name, scale_name)

    vst_path = Path(DEFAULT_VST3_PATH)
    if not vst_path.exists():
        picked = filedialog.askopenfilename(
            title="Choisir un plugin instrument VST3",
            initialdir=r"C:\Program Files\Common Files\VST3",
            filetypes=[("Plugin VST3", "*.vst3")],
            parent=self.root,
        )
        if picked:
            vst_path = Path(picked)

    raw_ref = (
        self.raw_sounds[track][scene]
        if hasattr(self, "raw_sounds") and self.raw_sounds[track][scene] is not None
        else sound
    )
    sr = int(self.audio_engine.samplerate) if getattr(self, "audio_engine", None) else 44100
    from APCmini_pads import get_scene_target_bpm

    scene_bpm = float(get_scene_target_bpm(self, scene))
    cur_p = int(getattr(self, "current_page", 0))
    prefix = f"P{cur_p + 1}_" if cur_p > 0 else ""
    base_name = Path(src_path).stem.split("_", 1)[-1] if "_" in Path(src_path).stem else Path(src_path).stem
    dest_wav = self.clips_dir / f"{prefix}S{dst_scene + 1}+T{dst_track + 1}_[VST] {base_name}.wav"
    dest_mid = dest_wav.with_suffix(".mid")
    dur_sec = max(0.5, len(raw_ref) / float(sr))

    self._vocal_vst_running = True
    self.root.config(cursor="watch")
    if hasattr(self, "status"):
        self.status.config(
            text=f"Transcription chant ({root_name} {scale_name} / {timbre})...",
            fg="#fbbf24",
        )

    def _worker():
        try:
            events = extract_melody_events(
                raw_ref,
                sr=sr,
                bpm=scene_bpm,
                subdiv=4,
                scale_pcs=scale_pcs,
            )
            if not events:
                raise RuntimeError("Aucune note chantee detectee au-dessus du seuil RMS.")
            _save_midi_file(events, dest_mid, bpm=scene_bpm)

            need_fallback = not vst_path.exists()
            used_engine = vst_path.stem
            if not need_fallback:
                events_json = dest_wav.with_suffix(".events.json")
                events_json.write_text(json.dumps(events), encoding="utf-8")
                worker_code = (
                    "import json, sys, mido, numpy as np, soundfile as sf\n"
                    "from pedalboard import load_plugin\n"
                    "vst_p, ev_p, out_p, dur_s, sr_v = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]), float(sys.argv[5])\n"
                    "events = json.loads(open(ev_p, encoding='utf-8').read())\n"
                    "plugin = load_plugin(vst_p)\n"
                    "msgs = []\n"
                    "for s0, d0, nt, vl in events:\n"
                    "    msgs.append(mido.Message('note_on', note=int(nt), velocity=int(vl), time=float(s0)))\n"
                    "    msgs.append(mido.Message('note_off', note=int(nt), velocity=0, time=float(s0 + d0)))\n"
                    "msgs.sort(key=lambda m: m.time)\n"
                    "rendered = plugin(msgs, duration=dur_s, sample_rate=sr_v)\n"
                    "arr = np.asarray(rendered, dtype=np.float32)\n"
                    "if arr.ndim == 2 and arr.shape[0] <= 2 and arr.shape[1] > 2:\n"
                    "    arr = arr.T\n"
                    "if arr.ndim == 1:\n"
                    "    arr = np.column_stack((arr, arr))\n"
                    "sf.write(out_p, arr, int(sr_v), subtype='FLOAT')\n"
                )
                runner = [sys.executable] if not getattr(sys, "frozen", False) else ["py"]
                kw = {}
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                if flags:
                    kw["creationflags"] = flags
                try:
                    proc = subprocess.run(
                        runner + ["-c", worker_code, str(vst_path), str(events_json), str(dest_wav), str(dur_sec), str(sr)],
                        capture_output=True,
                        text=True,
                        timeout=60,
                        **kw,
                    )
                    need_fallback = proc.returncode != 0 or not dest_wav.exists()
                finally:
                    events_json.unlink(missing_ok=True)

            if not need_fallback:
                chk, _chk_sr = sf.read(str(dest_wav), dtype="float32", always_2d=True)
                if chk.size == 0 or float(np.max(np.abs(chk))) < 1e-4:
                    need_fallback = True

            if need_fallback:
                used_engine = f"{timbre} NumPy"
                fb = _render_synth_numpy(events, duration_sec=dur_sec, sample_rate=sr, timbre=timbre)
                sf.write(str(dest_wav), fb, sr, subtype="FLOAT")

            def _on_ok():
                try:
                    from APCmini_clips import load_audio_buffer, save_session_warp_state
                    from APCmini_pads import refresh_pad
                    import APCmini_pages
                    import APCmini_undo

                    APCmini_undo.record_pads_before_change(
                        self, [(dst_track, dst_scene)], label="Chant vers VST3"
                    )
                    buf = load_audio_buffer(dest_wav, sr)
                    self.raw_sounds[dst_track][dst_scene] = buf
                    self.sounds[dst_track][dst_scene] = buf
                    self.clip_paths[(dst_track, dst_scene)] = dest_wav
                    self.clip_bpms[(dst_track, dst_scene)] = float(scene_bpm)
                    refresh_pad(self, dst_track, dst_scene)
                    save_session_warp_state(self)
                    APCmini_pages.mark_set_dirty(self, True)
                    APCmini_pages.refresh_page_buttons(self)
                    if hasattr(self, "sync_hardware_leds"):
                        self.sync_hardware_leds()
                    if hasattr(self, "status"):
                        self.status.config(
                            text=(
                                f"Melodie ({len(events)} notes, {root_name} {scale_name}) "
                                f"via {used_engine} -> S{dst_scene + 1}/T{dst_track + 1}"
                            ),
                            fg="#86efac",
                        )
                finally:
                    self._vocal_vst_running = False
                    self.root.config(cursor="")

            self.root.after(0, _on_ok)
        except Exception as err:
            def _on_err(e=err):
                self._vocal_vst_running = False
                self.root.config(cursor="")
                messagebox.showerror("Chant -> VST3", str(e), parent=self.root)

            self.root.after(0, _on_err)

    threading.Thread(target=_worker, daemon=True).start()
