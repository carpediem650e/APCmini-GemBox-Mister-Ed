"""Conversion chant mono (.wav) -> notes MIDI + rendu plugin VST3 pour GemBox."""

from pathlib import Path
import wave
import numpy as np


def _read_mono_wav(wav_path: str | Path) -> tuple[np.ndarray, int]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = int(wf.getframerate())
        ch = int(wf.getnchannels())
        sw = int(wf.getsampwidth())
        raw = wf.readframes(wf.getnframes())
    if sw == 2:
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 4:
        data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Format WAV non gere ({sw * 8} bits)")
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data, sr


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
        if cmnd[tau] < 0.14:
            while tau + 1 < tau_max and cmnd[tau + 1] < cmnd[tau]:
                tau += 1
            return float(sr) / float(tau)
    return 0.0


def wav_to_midi_notes(
    wav_path: str | Path,
    bpm: float = 120.0,
    subdiv: int = 4,
    rms_gate: float = 0.015,
    min_note_sec: float = 0.08,
    scale_pcs: set[int] | None = None,
) -> list[tuple[float, float, int, int]]:
    """Retourne [(start_sec, dur_sec, midi_note, velocity), ...] quantifie au tempo."""
    audio, sr = _read_mono_wav(wav_path)
    win = 2048
    hop = 512
    if len(audio) < win:
        return []

    raw_midi = []
    raw_rms = []
    for pos in range(0, len(audio) - win + 1, hop):
        frame = audio[pos : pos + win]
        rms = float(np.sqrt(np.mean(frame * frame)))
        raw_rms.append(rms)
        if rms < rms_gate:
            raw_midi.append(-1)
            continue
        hz = _yin_pitch_hz(frame, sr)
        if hz <= 0.0:
            raw_midi.append(-1)
            continue
        note = int(round(69.0 + 12.0 * np.log2(hz / 440.0)))
        if scale_pcs:
            pc = note % 12
            if pc not in scale_pcs:
                note = min(
                    range(note - 2, note + 3),
                    key=lambda cand: (0 if (cand % 12) in scale_pcs else 99, abs(cand - note)),
                )
        raw_midi.append(max(24, min(108, note)))

    # Lissage median sur 5 trames pour supprimer les micro-glisses vocaux
    smooth = list(raw_midi)
    for i in range(2, len(raw_midi) - 2):
        window = [x for x in raw_midi[i - 2 : i + 3] if x >= 0]
        if len(window) >= 3:
            smooth[i] = int(np.median(window))
        else:
            smooth[i] = -1

    grid_sec = (60.0 / max(40.0, float(bpm))) / float(max(1, subdiv))
    hop_sec = hop / float(sr)
    events: list[tuple[float, float, int, int]] = []

    cur_note = -1
    start_idx = 0
    peaks: list[float] = []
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


def save_notes_to_mid(events: list[tuple[float, float, int, int]], out_mid: str | Path, bpm: float = 120.0):
    import mido

    mid = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    tempo = mido.bpm2tempo(float(bpm))
    track.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))

    msgs: list[tuple[int, int, mido.Message]] = []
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
        track.append(msg)
    mid.save(str(out_mid))


def render_notes_with_vst3(
    events: list[tuple[float, float, int, int]],
    vst3_path: str | Path,
    duration_sec: float,
    sample_rate: int = 48000,
) -> np.ndarray:
    """Rend une liste de notes MIDI via un instrument VST3 (ex: piano Arturia)."""
    import mido
    from pedalboard import load_plugin

    plugin = load_plugin(str(vst3_path))
    midi_msgs: list[mido.Message] = []
    for start_s, dur_s, note, vel in events:
        midi_msgs.append(
            mido.Message("note_on", note=int(note), velocity=int(vel), time=float(start_s))
        )
        midi_msgs.append(
            mido.Message("note_off", note=int(note), velocity=0, time=float(start_s + dur_s))
        )
    midi_msgs.sort(key=lambda m: m.time)
    return plugin(midi_msgs, duration=float(duration_sec), sample_rate=float(sample_rate))
