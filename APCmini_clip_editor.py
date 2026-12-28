# ==============================================================================
# Programme          : APCmini_clip_editor.py
# Chef de Projet     : Mister Ed'
# Assistant en chef  : Gemini
# Rôle               : Clip Workbench — Éditeur audio intégré (Shift Blanchir,
#                      Alt Stretch, Ctrl Déplacer bloc, Ctrl+Shift Fade,
#                      calage rythmique 1..240 mesures, détection/forçage BPM,
#                      Lissage Hermite).
# ==============================================================================

from pathlib import Path
import re
import tkinter as tk
from tkinter import messagebox, ttk
import numpy as np
import soundfile as sf

def _cosine_fade_in(length: int) -> np.ndarray:
    if length <= 1:
        return np.ones((max(0, length), 1), dtype=np.float32)
    t = np.linspace(0.0, np.pi, length, dtype=np.float32)
    return (0.5 * (1.0 - np.cos(t)))[:, None]

def _cosine_fade_out(length: int) -> np.ndarray:
    if length <= 1:
        return np.ones((max(0, length), 1), dtype=np.float32)
    t = np.linspace(0.0, np.pi, length, dtype=np.float32)
    return (0.5 * (1.0 + np.cos(t)))[:, None]

def _apply_fades(buf: np.ndarray, sr: int, fade_in_ms: float, fade_out_ms: float) -> np.ndarray:
    out = buf.copy()
    total = len(out)
    if total == 0:
        return out
    fi = min(total, int(round(sr * max(0.0, fade_in_ms) / 1000.0)))
    fo = min(total, int(round(sr * max(0.0, fade_out_ms) / 1000.0)))
    if fi > 1:
        out[:fi] *= _cosine_fade_in(fi)
    if fo > 1:
        out[-fo:] *= _cosine_fade_out(fo)
    return out

def _apply_directional_fade(buf: np.ndarray, sr: int, anchor: int, target: int) -> np.ndarray:
    """Applique un Fade In (target > anchor) ou Fade Out (target < anchor) sans clic de raccord."""
    out = buf.copy()
    total = len(out)
    a = max(0, min(total, int(anchor)))
    b = max(0, min(total, int(target)))
    if total <= 1 or a == b:
        return out

    declick = min(total, max(8, int(round(sr * 0.004))))

    if b > a:
        # Fade In sur [a : b] : part de 0 à a et rejoint 1.0 à b (raccord continu à droite)
        length = b - a
        if a > 1:
            pre = min(a, declick)
            out[a - pre : a] *= _cosine_fade_out(pre)
        if length > 1:
            out[a:b] *= _cosine_fade_in(length)
    else:
        # Fade Out sur [b : a] : part de 1.0 à b (raccord continu à gauche) et descend à 0 à a
        length = a - b
        if length > 1:
            out[b:a] *= _cosine_fade_out(length)
        if a < total - 1:
            post = min(total - a, declick)
            out[a : a + post] *= _cosine_fade_in(post)

    return np.ascontiguousarray(out, dtype=np.float32)

def _smooth_clicks_hermite(buf: np.ndarray, sr: int, s0: int = 0, s1: int = None) -> tuple[np.ndarray, int]:
    """Gomme les clics/sauts de raccord sur [s0:s1] par interpolation cubique d'Hermite (sans ecretage)."""
    out = buf.copy()
    total = len(out)
    if total < 32:
        return out, 0
    a = max(0, min(total, int(s0)))
    b = total if s1 is None else max(a, min(total, int(s1)))
    seg_len = b - a
    if seg_len < 32:
        return out, 0

    is_1d = out.ndim == 1
    work = out[a:b, None].astype(np.float64) if is_1d else out[a:b].astype(np.float64)
    n_samp, n_ch = work.shape
    half_win = max(12, min(96, int(round(sr * 0.0015))))
    slope_span = 4
    repaired_total = 0

    for ch in range(n_ch):
        x = work[:, ch]
        d2 = np.abs(x[2:] - 2.0 * x[1:-1] + x[:-2])
        if len(d2) < 16:
            continue

        pad = 24
        d2_pad = np.pad(d2, pad, mode="reflect")
        win_view = np.lib.stride_tricks.sliding_window_view(d2_pad, 2 * pad + 1)
        local_med = np.median(win_view, axis=1)
        thresh = np.maximum(0.015, local_med * 7.0)
        hits = np.flatnonzero(d2 > thresh) + 1
        if len(hits) == 0:
            continue

        clusters = []
        c_start = int(hits[0])
        c_end = int(hits[0])
        merge_gap = max(8, half_win // 2)
        for idx in hits[1:]:
            idx_i = int(idx)
            if idx_i - c_end <= merge_gap:
                c_end = idx_i
            else:
                clusters.append((c_start, c_end))
                c_start = idx_i
                c_end = idx_i
        clusters.append((c_start, c_end))

        for cs, ce in clusters:
            i0 = max(slope_span, cs - half_win)
            i1 = min(n_samp - 1 - slope_span, ce + half_win)
            span = i1 - i0
            if span < 4:
                continue
            y0 = float(x[i0])
            y1 = float(x[i1])
            m0 = float(x[i0] - x[i0 - slope_span]) / float(slope_span)
            m1 = float(x[i1 + slope_span] - x[i1]) / float(slope_span)
            t = np.linspace(0.0, 1.0, span + 1, dtype=np.float64)
            t2 = t * t
            t3 = t2 * t
            h00 = 2.0 * t3 - 3.0 * t2 + 1.0
            h10 = t3 - 2.0 * t2 + t
            h01 = -2.0 * t3 + 3.0 * t2
            h11 = t3 - t2
            x[i0 : i1 + 1] = h00 * y0 + h10 * (span * m0) + h01 * y1 + h11 * (span * m1)
            repaired_total += 1

    if is_1d:
        out[a:b] = work[:, 0].astype(np.float32)
    else:
        out[a:b] = work.astype(np.float32)
    return np.ascontiguousarray(out, dtype=np.float32), repaired_total

def _silence_slice_with_fades(buf: np.ndarray, sr: int, m0: int, m1: int, fi_ms: float, fo_ms: float) -> np.ndarray:
    out = buf.copy()
    total = len(out)
    a, b = max(0, min(total, int(m0))), max(0, min(total, int(m1)))
    if total == 0 or b <= a:
        return out
    out[a:b] = 0.0
    if a > 1:
        fo = min(a, max(int(round(sr * 0.003)), int(round(sr * max(0.0, fo_ms) / 1000.0))))
        if fo > 1:
            out[a - fo : a] *= _cosine_fade_out(fo)
    if b < total - 1:
        fi = min(total - b, max(int(round(sr * 0.003)), int(round(sr * max(0.0, fi_ms) / 1000.0))))
        if fi > 1:
            out[b : b + fi] *= _cosine_fade_in(fi)
    return np.ascontiguousarray(out, dtype=np.float32)

def _move_block_preserve_length(buf: np.ndarray, d0: int, d1: int, dest: int) -> np.ndarray:
    """Extrait [d0:d1] et le réinsère à la position dest sans changer la durée totale."""
    total = len(buf)
    a, b = max(0, min(total, int(d0))), max(0, min(total, int(d1)))
    if total == 0 or b <= a:
        return buf.copy()
    block = buf[a:b].copy()
    rest = np.concatenate([buf[:a], buf[b:]], axis=0)
    insert_at = max(0, min(len(rest), int(dest)))
    return np.ascontiguousarray(
        np.concatenate([rest[:insert_at], block, rest[insert_at:]], axis=0),
        dtype=np.float32,
    )

def _normalize_buffer(buf: np.ndarray, target_db: float = -0.5) -> np.ndarray:
    if len(buf) == 0:
        return buf
    peak = float(np.max(np.abs(buf)))
    if peak < 1e-6:
        return buf.copy()
    return np.clip(buf * ((10.0 ** (target_db / 20.0)) / peak), -1.0, 1.0).astype(np.float32)

def _apply_gain_db(buf: np.ndarray, gain_db: float) -> np.ndarray:
    if len(buf) == 0 or abs(gain_db) < 0.05:
        return buf.copy()
    return np.clip(buf * (10.0 ** (gain_db / 20.0)), -1.0, 1.0).astype(np.float32)

def open_clip_editor(app, track: int, scene: int):
    """Clip Workbench : Shift (Blanchir), Alt (Stretch <->/-> <-), Ctrl (Déplacer bloc avec origine estompée)."""
    from APCmini_warp import detect_clip_bpm, time_stretch_wsola

    key = (track, scene)
    path = app.clip_paths.get(key)
    raw_src = (
        app.raw_sounds[track][scene]
        if hasattr(app, "raw_sounds") and app.raw_sounds[track][scene] is not None
        else app.sounds[track][scene]
    )
    if raw_src is None or not path or not path.exists():
        if hasattr(app, "status"):
            app.status.config(text="Ce pad est vide (rien à éditer).", fg="#fbbf24")
        return

    sr = app.audio_engine.samplerate if getattr(app, "audio_engine", None) else 44100
    bpb = app.beats_per_bar() if hasattr(app, "beats_per_bar") else 4
    try:
        import APCmini_pads
        scene_bpm = float(APCmini_pads.get_scene_target_bpm(app, scene))
    except Exception:
        scene_bpm = float(app.bpm.get()) if hasattr(app, "bpm") else 120.0

    existing_clip_bpm = getattr(app, "clip_bpms", {}).get(key)
    init_bpm = float(existing_clip_bpm) if existing_clip_bpm is not None else scene_bpm

    state = {
        "base_buf": raw_src.copy(),
        "working_buf": raw_src.copy(),
        "start_sample": 0,
        "end_sample": len(raw_src),
        "editor_bpm": init_bpm,
        "bar_samples": max(1, int(round((60.0 / max(1.0, init_bpm)) * bpb * sr))),
        "t1": None,
        "t2": None,
        "s1": None,
        "s2": None,
        "d1": None,
        "d2": None,
        "f1": None,
        "f2": None,
        "follow": None,
        "mod": None,
        "mouse_inside": False,
        "mouse_x": None,
        "drag_target": None,
        "local_undo": [],
        "previewing": False,
        "zoom": 1.0,
        "view_start": 0,
        "playhead_after_id": None,
        "blink_on": False,
        "blink_after_id": None,
    }

    def _ordered(k1: str, k2: str):
        a, b = state[k1], state[k2]
        if a is None or b is None:
            return None
        lo, hi = (a, b) if a <= b else (b, a)
        return (lo, hi) if hi > lo else None

    def _push_undo():
        state["local_undo"].append((
            state["working_buf"].copy(),
            int(state["start_sample"]),
            int(state["end_sample"]),
            state["t1"], state["t2"],
            state["s1"], state["s2"],
            state["d1"], state["d2"],
            state["f1"], state["f2"],
        ))
        if len(state["local_undo"]) > 20:
            del state["local_undo"][0]

    def _pop_undo(_event=None):
        if state["follow"] is not None:
            state["follow"] = None
            _draw_waveform()
            return "break"
        if not state["local_undo"]:
            return "break"
        prev_buf, ps0, ps1, pt1, pt2, pst1, pst2, pd1, pd2, pf1, pf2 = state["local_undo"].pop()
        state["working_buf"] = prev_buf
        state["start_sample"] = ps0
        state["end_sample"] = ps1
        state["t1"], state["t2"] = pt1, pt2
        state["s1"], state["s2"] = pst1, pst2
        state["d1"], state["d2"] = pd1, pd2
        state["f1"], state["f2"] = pf1, pf2
        state["follow"] = None
        _draw_waveform()
        _restart_preview_if_playing()
        return "break"

    app.root.update_idletasks()
    parent_w = max(920, app.root.winfo_width())
    parent_x = app.root.winfo_x()
    parent_y = app.root.winfo_y()
    parent_h = app.root.winfo_height()
    fixed_h = 472

    win = tk.Toplevel(app.root)
    win.title(f"✂ Clip Workbench - S{scene + 1} / T{track + 1} ({path.name})")
    win.configure(bg="#111827", padx=16, pady=12, highlightthickness=2, highlightbackground="#38bdf8")
    win.resizable(False, False)
    win.transient(app.root)
    win.attributes("-topmost", True)
    win.grab_set()

    pos_y = parent_y + max(20, (parent_h - fixed_h) // 2)
    win.geometry(f"{parent_w}x{fixed_h}+{parent_x}+{pos_y}")

    W = parent_w - 36
    H = 190
    info_var = tk.StringVar()
    guide_var = tk.StringVar()
    snap_var = tk.StringVar(value="OFF")

    ind_silence = None
    ind_stretch = None
    ind_move = None
    ind_fade = None

    header = tk.Frame(win, bg="#111827", height=26)
    header.pack(fill="x", pady=(0, 6))
    header.pack_propagate(False)

    tk.Label(
        header,
        text=f"✂ Édition : S{scene + 1} / T{track + 1} - {path.name[:40]}",
        bg="#111827", fg="#38bdf8",
        font=("Segoe UI", 10, "bold"),
        anchor="w",
    ).pack(side="left", fill="y")
    tk.Label(
        header, textvariable=info_var,
        bg="#111827", fg="#ffffff",
        font=("Segoe UI", 9, "bold"),
        anchor="e", width=62,
    ).pack(side="right", fill="y")

    canvas = tk.Canvas(
        win, width=W, height=H,
        bg="#0f172a",
        highlightthickness=2,
        highlightbackground="#334155",
        cursor="sb_h_double_arrow",
    )
    canvas.pack(pady=(0, 2))

    hbar = tk.Scrollbar(win, orient="horizontal")
    hbar.pack(fill="x", pady=(0, 4))

    tk.Label(
        win,
        textvariable=guide_var,
        bg="#1e293b",
        fg="#f8fafc",
        font=("Segoe UI", 9, "bold"),
        anchor="w",
        padx=10,
        pady=4,
    ).pack(fill="x", pady=(0, 4))

    def _active_family():
        fl = state["follow"]
        if fl in ("t1", "t2", "silence_confirm"):
            return "shift"
        if fl in ("s1", "s2", "stretch_target"):
            return "alt"
        if fl in ("d1", "d2", "move_target"):
            return "ctrl"
        if fl in ("f1", "f2", "fade_confirm"):
            return "ctrl_shift"
        return state["mod"]

    def _update_mode_indicators():
        if ind_silence is None or ind_stretch is None or ind_move is None:
            return
        fam = _active_family()
        lit = state["blink_on"]

        ind_silence.config(
            bg=("#ea580c" if lit else "#7c2d12") if fam == "shift" else "#1f2937",
            fg="#ffffff" if fam == "shift" else "#fdba74",
        )
        ind_stretch.config(
            bg=("#9333ea" if lit else "#4c1d95") if fam == "alt" else "#1f2937",
            fg="#ffffff" if fam == "alt" else "#d8b4fe",
        )
        ind_move.config(
            bg=("#0891b2" if lit else "#164e63") if fam == "ctrl" else "#1f2937",
            fg="#ffffff" if fam == "ctrl" else "#67e8f9",
        )
        if ind_fade is not None:
            ind_fade.config(
                bg=("#059669" if lit else "#064e3b") if fam == "ctrl_shift" else "#1f2937",
                fg="#ffffff" if fam == "ctrl_shift" else "#6ee7b7",
            )

        fl = state["follow"]
        if fl == "t2":
            guide_var.set("Shift - T2 suit la souris : 2e clic pour fixer T2.")
            canvas.config(cursor="crosshair")
        elif fl == "silence_confirm":
            guide_var.set("Shift - 3e clic (ou Suppr) pour blanchir [T1 : T2] (Échap annule).")
            canvas.config(cursor="crosshair")
        elif fl == "s2":
            guide_var.set("Alt - S2 suit la souris : 2e clic pour fixer la tranche à étirer.")
            canvas.config(cursor="crosshair")
        elif fl == "stretch_target":
            guide_var.set("Alt - Déplace la souris (<-> étirer / -> <- squeezer), 3e clic pour appliquer.")
            canvas.config(cursor="sb_h_double_arrow")
        elif fl == "d2":
            guide_var.set("Ctrl - D2 suit la souris : 2e clic pour saisir le bloc.")
            canvas.config(cursor="crosshair")
        elif fl == "move_target":
            guide_var.set("Ctrl - Le bloc suit la souris (origine estompée), 3e clic pour déposer.")
            canvas.config(cursor="fleur")
        elif fl == "f2":
            guide_var.set("Ctrl+Shift - Droite = Fade In, Gauche = Fade Out : 2e clic pour appliquer.")
            canvas.config(cursor="crosshair")
        elif fl == "fade_confirm":
            guide_var.set("Ctrl+Shift - 3e clic pour appliquer Fade In / Fade Out sur [F1 : F2] (Échap annule).")
            canvas.config(cursor="crosshair")
        else:
            guide_var.set("Shift = Blanchir  |  Alt = Stretch  |  Ctrl = Déplacer  |  Ctrl+Shift = Fade zone (3 clics)")
            canvas.config(cursor="sb_h_double_arrow")

    def _blink_tick():
        if not win.winfo_exists():
            state["blink_after_id"] = None
            return
        if _active_family() is not None:
            state["blink_on"] = not state["blink_on"]
        else:
            state["blink_on"] = False
        _update_mode_indicators()
        state["blink_after_id"] = win.after(50, _blink_tick)

    def _get_view_range():
        total = len(state["working_buf"])
        if total == 0:
            return 0, 1
        span = max(64, int(round(total / max(1.0, state["zoom"]))))
        v0 = max(0, min(total - span, state["view_start"]))
        state["view_start"] = v0
        return v0, v0 + span

    def _apply_snap(sample_pos: int, total: int, allow_beyond: bool = False) -> int:
        mode = snap_var.get()
        upper = max(total, sample_pos) if allow_beyond else total
        if mode == "OFF":
            return max(0, min(upper, sample_pos))
        cur_bar = state["bar_samples"]
        beat_samples = max(1, cur_bar / float(max(1, bpb)))
        if mode == "1 Mesure":
            grid = float(cur_bar)
        elif mode == "1/4 Temps":
            grid = max(1.0, beat_samples / 4.0)
        else:
            grid = beat_samples
        return max(0, min(upper, int(round(round(sample_pos / grid) * grid))))

    def _x_to_sample(x_coord: float, allow_beyond: bool = False) -> int:
        total = len(state["working_buf"])
        v0, v1 = _get_view_range()
        span = max(1, v1 - v0)
        x = max(0.0, min(float(W), float(x_coord)))
        raw_pos = v0 + int(round((x / float(W)) * span))
        return _apply_snap(raw_pos, total, allow_beyond=allow_beyond)

    def _poll_hardware_mod():
        try:
            import ctypes
            fn = ctypes.windll.user32.GetAsyncKeyState
            fn.argtypes = [ctypes.c_int]
            fn.restype = ctypes.c_short
            shift_on = (fn(0xA0) < 0) or (fn(0xA1) < 0)
            ctrl_on = (fn(0xA2) < 0) or (fn(0xA3) < 0)
            if shift_on and ctrl_on:
                return "ctrl_shift"
            if shift_on:
                return "shift"
            if ctrl_on:
                return "ctrl"
            if fn(0xA4) < 0:
                return "alt"
        except Exception:
            pass
        return None

    def _detect_mod(event):
        hw = _poll_hardware_mod()
        state["mod"] = hw
        return hw

    def _draw_hover_ruler():
        canvas.delete("hover_ruler")
        buf = state["working_buf"]
        total = len(buf)
        if total == 0 or not state["mouse_inside"] or state["mouse_x"] is None:
            return

        cur_bar = state["bar_samples"]
        fl = state["follow"]
        mod = state["mod"]
        allow_beyond = fl == "stretch_target"
        pos = _x_to_sample(state["mouse_x"], allow_beyond=allow_beyond)
        v0, v1 = _get_view_range()
        span = max(1, v1 - v0)
        xr = max(0.0, min(float(W), ((pos - v0) / float(span)) * W))

        if fl is None and mod is None:
            beat_s = max(1.0, cur_bar / float(max(1, bpb)))
            tot_beats = pos / beat_s
            m_num = int(tot_beats // bpb) + 1
            b_num = int(tot_beats % bpb) + 1
            canvas.create_line(xr, 14, xr, H, fill="#94a3b8", width=1, dash=(2, 2), tags="hover_ruler")
            bx = max(46.0, min(float(W) - 46.0, xr))
            canvas.create_rectangle(bx - 44, H - 19, bx + 44, H - 2, fill="#1e293b", outline="#64748b", width=1, tags="hover_ruler")
            canvas.create_text(
                bx, H - 10, text=f"M{m_num}.{b_num}  {pos / sr:.2f}s",
                fill="#f8fafc", font=("Segoe UI", 7, "bold"), tags="hover_ruler",
            )
            return

        if fl == "stretch_target":
            sl_s = _ordered("s1", "s2")
            if sl_s is not None:
                s_lo, s_hi = sl_s
                old_len = max(1, s_hi - s_lo)
                new_len = max(64, pos - s_lo)
                ratio = new_len / float(old_len)
                is_expand = new_len >= old_len
                arrow = "<->" if is_expand else "-> <-"
                col = "#c084fc" if is_expand else "#f472b6"
                x_s1 = max(0.0, min(float(W), ((s_lo - v0) / float(span)) * W))
                x_left, x_right = min(x_s1, xr), max(x_s1, xr)
                canvas.create_rectangle(
                    x_left, 20, max(x_left + 2.0, x_right), H - 20,
                    fill="#2e1065", stipple="gray50", outline=col, width=1, tags="hover_ruler",
                )
                src_seg = buf[s_lo:s_hi]
                mono_seg = src_seg.mean(axis=1) if src_seg.ndim == 2 else src_seg
                mid_y = H / 2.0
                px_w = max(1, int(round(xr - x_s1)))
                n_seg = len(mono_seg)
                if n_seg > 0 and xr > x_s1 + 2:
                    for dx in range(0, px_w, 2):
                        u0 = int((dx / float(px_w)) * n_seg)
                        u1 = min(n_seg, max(u0 + 1, int(((dx + 2) / float(px_w)) * n_seg)))
                        if u0 < n_seg:
                            pk = float(np.max(np.abs(mono_seg[u0:u1])))
                            amp = min(mid_y - 24, pk * (mid_y - 26))
                            px = x_s1 + dx
                            canvas.create_line(px, mid_y - amp, px, mid_y + amp, fill=col, width=1, tags="hover_ruler")
                canvas.create_line(xr, 0, xr, H, fill=col, width=2, dash=(4, 2), tags="hover_ruler")
                canvas.create_line(x_s1, mid_y, xr, mid_y, fill=col, width=2, arrow="both", tags="hover_ruler")
                bx = max(56.0, min(float(W) - 56.0, xr))
                canvas.create_rectangle(bx - 54, 24, bx + 54, 42, fill=col, outline="#ffffff", width=1, tags="hover_ruler")
                canvas.create_text(
                    bx, 33, text=f"{arrow} {ratio:.2f}x ({new_len / sr:.2f}s)",
                    fill="#111827", font=("Segoe UI", 7, "bold"), tags="hover_ruler",
                )
            return

        if fl == "move_target":
            sl_d = _ordered("d1", "d2")
            if sl_d is not None:
                d0, d1 = sl_d
                blk_len = max(1, d1 - d0)
                dest = max(0, min(max(0, total - blk_len), pos))
                x0 = max(0.0, min(float(W), ((dest - v0) / float(span)) * W))
                x1 = max(x0 + 3.0, min(float(W), ((dest + blk_len - v0) / float(span)) * W))
                canvas.create_rectangle(
                    x0, 22, x1, H - 22,
                    fill="#083344", stipple="gray50", outline="#22d3ee", width=2, tags="hover_ruler",
                )
                blk = buf[d0:d1]
                mono_blk = blk.mean(axis=1) if blk.ndim == 2 else blk
                mid_y = H / 2.0
                px_span = max(1, int(round(x1 - x0)))
                for dx in range(0, px_span, 2):
                    u0 = int((dx / float(px_span)) * len(mono_blk))
                    u1 = min(len(mono_blk), max(u0 + 1, int(((dx + 2) / float(px_span)) * len(mono_blk))))
                    if u0 < len(mono_blk):
                        pk = float(np.max(np.abs(mono_blk[u0:u1])))
                        amp = min(mid_y - 26, pk * (mid_y - 28))
                        px = x0 + dx
                        canvas.create_line(px, mid_y - amp, px, mid_y + amp, fill="#67e8f9", width=1, tags="hover_ruler")
                beat_s = max(1.0, cur_bar / float(max(1, bpb)))
                for bt_i in range(int(v0 // beat_s), int(v1 // beat_s) + 1):
                    if bt_i % bpb == 0:
                        continue
                    gx = ((bt_i * beat_s - v0) / float(span)) * W
                    if x0 <= gx <= x1:
                        canvas.create_line(gx, 14, gx, H, fill="#475569", width=1, dash=(3, 3), tags="hover_ruler")
                for b_i in range(int(v0 // cur_bar), int(v1 // cur_bar) + 1):
                    gx = ((b_i * cur_bar - v0) / float(span)) * W
                    if x0 <= gx <= x1:
                        canvas.create_line(gx, 0, gx, H, fill="#94a3b8", width=1, tags="hover_ruler")
                canvas.create_line(x0, 0, x0, H, fill="#22d3ee", width=2, tags="hover_ruler")
                bx = max(44.0, min(float(W) - 44.0, x0))
                canvas.create_rectangle(bx - 42, 24, bx + 42, 42, fill="#0891b2", outline="#ffffff", width=1, tags="hover_ruler")
                canvas.create_text(
                    bx, 33, text=f"-> {dest / sr:.2f}s", fill="#ffffff", font=("Segoe UI", 7, "bold"), tags="hover_ruler"
                )
            return

        if fl in ("t1", "t2", "silence_confirm") or (fl is None and mod == "shift"):
            line_col, box_col = "#fdba74", "#ea580c"
            lbl = "BLANCHIR?" if fl == "silence_confirm" else (fl.upper() if fl else "T1")
        elif fl in ("s1", "s2") or (fl is None and mod == "alt"):
            line_col, box_col = "#d8b4fe", "#9333ea"
            lbl = fl.upper() if fl else "S1"
        elif fl in ("f1", "f2", "fade_confirm") or (fl is None and mod == "ctrl_shift"):
            line_col, box_col = "#6ee7b7", "#059669"
            lbl = ("FADE IN" if (state["f1"] is not None and pos >= state["f1"]) else "FADE OUT") if fl == "f2" else "F1"
        else:
            line_col, box_col = "#67e8f9", "#0891b2"
            lbl = fl.upper() if fl else "D1"

        canvas.create_line(xr, 0, xr, H, fill=line_col, width=2, tags="hover_ruler")
        bx = max(36.0, min(float(W) - 36.0, xr))
        canvas.create_rectangle(bx - 34, 24, bx + 34, 41, fill=box_col, outline="#ffffff", width=1, tags="hover_ruler")
        canvas.create_text(bx, 32, text=f"{lbl} {pos / sr:.2f}s", fill="#ffffff", font=("Segoe UI", 7, "bold"), tags="hover_ruler")

    def _update_info_label():
        s0, s1 = state["start_sample"], state["end_sample"]
        sel_samples = max(1, s1 - s0)
        dur_sec = sel_samples / float(sr)
        bars = sel_samples / float(state["bar_samples"])
        beats = bars * bpb
        info_var.set(
            f"Zoom {state['zoom']:.1f}×  |  {dur_sec:.2f}s ({bars:.2f} mes. / {beats:.1f} tps)  |  "
            f"[{s0 / sr:.2f}s → {s1 / sr:.2f}s]"
        )

    def _draw_zone(k1: str, k2: str, tag1: str, tag2: str, fill_c: str, out_c: str, badge_c: str, v0: int, span: int, ghost_origin: bool = False):
        sl = _ordered(k1, k2)
        if sl is not None:
            xm0 = max(0.0, min(float(W), ((sl[0] - v0) / float(span)) * W))
            xm1 = max(0.0, min(float(W), ((sl[1] - v0) / float(span)) * W))
            if xm1 > xm0:
                if ghost_origin:
                    canvas.create_rectangle(
                        xm0, 0, xm1, H,
                        fill="#0f172a", stipple="gray75", outline=out_c, dash=(4, 2), width=1,
                    )
                else:
                    canvas.create_rectangle(xm0, 0, xm1, H, fill=fill_c, stipple="gray25", outline=out_c, width=1)
        for tag_txt, pos_val in ((tag1, state[k1]), (tag2, state[k2])):
            if pos_val is not None:
                xt = ((pos_val - v0) / float(span)) * W
                if 0 <= xt <= W:
                    canvas.create_line(xt, 0, xt, H, fill=out_c, width=2, dash=(3, 2) if ghost_origin else ())
                    bx = max(14.0, min(float(W) - 14.0, xt))
                    canvas.create_rectangle(bx - 11, H - 20, bx + 11, H - 3, fill=badge_c, outline="#ffffff", width=1)
                    canvas.create_text(bx, H - 11, text=tag_txt, fill="#ffffff", font=("Segoe UI", 7, "bold"))

    def _draw_waveform():
        canvas.delete("all")
        buf = state["working_buf"]
        total = len(buf)
        if total == 0:
            return

        cur_bar = state["bar_samples"]
        v0, v1 = _get_view_range()
        span = max(1, v1 - v0)
        hbar.set(v0 / float(total), v1 / float(total))

        mid_y = H / 2.0
        canvas.create_line(0, mid_y, W, mid_y, fill="#1e293b", width=1)

        z = float(state["zoom"])
        beat_samples = max(1.0, cur_bar / float(max(1, bpb)))
        if z >= 6.0:
            step_16 = max(1.0, beat_samples / 4.0)
            for q in range(int(v0 // step_16), int(v1 // step_16) + 1):
                if q % 2 == 0:
                    continue
                qx = ((q * step_16 - v0) / float(span)) * W
                if 0 <= qx <= W:
                    canvas.create_line(qx, 18, qx, H, fill="#243247", width=1, dash=(1, 3))
                    bar_i = int(q // (bpb * 4)) + 1
                    beat_i = int((q // 4) % bpb) + 1
                    sub_i = int(q % 4) + 1
                    canvas.create_text(qx + 2, 5, text=f"{bar_i}.{beat_i}.{sub_i}", fill="#94a3b8", font=("Segoe UI", 6), anchor="nw")
        if z >= 3.0:
            step_8 = max(1.0, beat_samples / 2.0)
            for e_idx in range(int(v0 // step_8), int(v1 // step_8) + 1):
                if e_idx % 2 == 0:
                    continue
                ex = ((e_idx * step_8 - v0) / float(span)) * W
                if 0 <= ex <= W:
                    canvas.create_line(ex, 16, ex, H, fill="#334155", width=1, dash=(2, 3))
                    if z >= 3.0:
                        bar_i = int(e_idx // (bpb * 2)) + 1
                        beat_i = int((e_idx // 2) % bpb) + 1
                        canvas.create_text(ex + 2, 5, text=f"{bar_i}.{beat_i}+", fill="#cbd5e1", font=("Segoe UI", 6, "bold"), anchor="nw")
        for bt in range(int(v0 // beat_samples), int(v1 // beat_samples) + 1):
            if bt % bpb == 0:
                continue
            bx = ((bt * beat_samples - v0) / float(span)) * W
            if 0 <= bx <= W:
                canvas.create_line(bx, 14, bx, H, fill="#475569", width=1, dash=(3, 3))
                bar_i = int(bt // bpb) + 1
                beat_i = int(bt % bpb) + 1
                canvas.create_text(bx + 2, 4, text=f"{bar_i}.{beat_i}", fill="#cbd5e1", font=("Segoe UI", 7, "bold"), anchor="nw")

        for b in range(int(v0 // cur_bar), int(v1 // cur_bar) + 1):
            bx = ((b * cur_bar - v0) / float(span)) * W
            if 0 <= bx <= W:
                canvas.create_line(bx, 0, bx, H, fill="#94a3b8", width=1)
                canvas.create_text(bx + 3, 3, text=f"M{b + 1}", fill="#ffffff", font=("Segoe UI", 8, "bold"), anchor="nw")
        vis_scale = 1.0
        try:
            vis_scale = 10.0 ** (float(gain_var.get()) / 20.0)
            if norm_var.get():
                sel_slice = buf[state["start_sample"] : state["end_sample"]]
                if len(sel_slice) > 0:
                    pk_sel = float(np.max(np.abs(sel_slice))) * vis_scale
                    if pk_sel > 1e-6:
                        vis_scale *= (10.0 ** (-0.5 / 20.0)) / pk_sel
        except Exception:
            vis_scale = 1.0

        moving_sl = _ordered("d1", "d2") if state["follow"] == "move_target" else None
        mono = buf.mean(axis=1) if buf.ndim == 2 else buf
        step = max(1, span // W)
        for x in range(W):
            i0 = v0 + int((x / float(W)) * span)
            i1 = min(v1, i0 + max(1, step))
            if i0 >= i1:
                continue
            pk = float(np.max(np.abs(mono[i0:i1])))
            in_sel = state["start_sample"] <= i0 <= state["end_sample"]
            in_origin_move = moving_sl is not None and (moving_sl[0] <= i0 <= moving_sl[1])
            eff_pk = min(1.0, pk * vis_scale) if in_sel else pk
            amp = min(mid_y - 4, eff_pk * (mid_y - 6))
            if in_origin_move:
                col = "#164e63"  # Onde d'origine fortement estompée pendant le transport
            else:
                col = "#38bdf8" if in_sel else "#334155"
            canvas.create_line(x, mid_y - amp, x, mid_y + amp, fill=col, width=1)

        _draw_zone("t1", "t2", "T1", "T2", "#f97316", "#fb923c", "#ea580c", v0, span)
        _draw_zone("s1", "s2", "S1", "S2", "#a855f7", "#c084fc", "#9333ea", v0, span)
        if state["f1"] is not None and state["f2"] is not None:
            fa, fb = int(state["f1"]), int(state["f2"])
            xf_a = ((fa - v0) / float(span)) * W
            xf_b = ((fb - v0) / float(span)) * W
            x_lo, x_hi = min(xf_a, xf_b), max(xf_a, xf_b)
            if x_hi > x_lo + 1:
                is_in = fb >= fa
                col_f = "#4ade80" if is_in else "#fb7185"
                canvas.create_rectangle(
                    max(0.0, x_lo), 0, min(float(W), x_hi), H,
                    fill="#10b981" if is_in else "#e11d48", stipple="gray25", outline=col_f, width=1,
                )
                pts = []
                for k in range(21):
                    u = k / 20.0
                    px = x_lo + u * (x_hi - x_lo)
                    env = 0.5 * (1.0 - np.cos(u * np.pi)) if is_in else 0.5 * (1.0 + np.cos(u * np.pi))
                    pts.extend([px, H - env * (H - 10)])
                canvas.create_line(*pts, fill=col_f, width=3)
            if 0 <= xf_a <= W:
                canvas.create_line(xf_a, 0, xf_a, H, fill="#34d399", width=2)
        _draw_zone(
            "d1", "d2", "D1", "D2", "#06b6d4", "#22d3ee", "#0891b2", v0, span,
            ghost_origin=(state["follow"] == "move_target"),
        )

        x_start = ((state["start_sample"] - v0) / float(span)) * W
        x_end = ((state["end_sample"] - v0) / float(span)) * W
        if x_start > 0:
            canvas.create_rectangle(0, 0, min(W, x_start), H, fill="#020617", stipple="gray50", outline="")
        if x_end < W:
            canvas.create_rectangle(max(0, x_end), 0, W, H, fill="#020617", stipple="gray50", outline="")

        try:
            fi_samples = int(round(sr * max(0.0, float(fade_in_var.get())) / 1000.0))
            fo_samples = int(round(sr * max(0.0, float(fade_out_var.get())) / 1000.0))
        except Exception:
            fi_samples, fo_samples = 0, 0

        if fi_samples > 0:
            x_fi = ((state["start_sample"] + fi_samples - v0) / float(span)) * W
            if x_fi > x_start:
                pts = []
                for k in range(15):
                    u = k / 14.0
                    pts.extend([x_start + u * (x_fi - x_start), H - (0.5 * (1.0 - np.cos(u * np.pi))) * (H - 8)])
                canvas.create_line(*pts, fill="#4ade80", width=2)

        if fo_samples > 0:
            x_fo = ((state["end_sample"] - fo_samples - v0) / float(span)) * W
            if x_end > x_fo:
                pts = []
                for k in range(15):
                    u = k / 14.0
                    pts.extend([x_fo + u * (x_end - x_fo), H - (0.5 * (1.0 + np.cos(u * np.pi))) * (H - 8)])
                canvas.create_line(*pts, fill="#fb7185", width=2)

        if 0 <= x_start <= W:
            canvas.create_line(x_start, 0, x_start, H, fill="#22c55e", width=2)
            canvas.create_polygon(x_start, 0, x_start + 10, 0, x_start, 12, fill="#22c55e", outline="")
        if 0 <= x_end <= W:
            canvas.create_line(x_end, 0, x_end, H, fill="#ef4444", width=2)
            canvas.create_polygon(x_end, 0, x_end - 10, 0, x_end, 12, fill="#ef4444", outline="")

        _draw_hover_ruler()
        _update_mode_indicators()
        _update_info_label()

    def _set_zoom(new_zoom: float, anchor_ratio: float = None):
        total = len(state["working_buf"])
        if total == 0:
            return
        old_v0, old_v1 = _get_view_range()
        anchor_sample = (
            old_v0 + anchor_ratio * (old_v1 - old_v0)
            if anchor_ratio is not None
            else 0.5 * (state["start_sample"] + state["end_sample"])
        )
        state["zoom"] = max(1.0, min(128.0, float(new_zoom)))
        new_span = max(64, int(round(total / state["zoom"])))
        ratio = anchor_ratio if anchor_ratio is not None else 0.5
        state["view_start"] = int(round(anchor_sample - ratio * new_span))
        _draw_waveform()

    def _on_hbar(*args):
        total = len(state["working_buf"])
        if total == 0:
            return
        v0, v1 = _get_view_range()
        if args[0] == "moveto":
            state["view_start"] = int(round(float(args[1]) * total))
        elif args[0] == "scroll":
            state["view_start"] = v0 + int(args[1]) * max(1, (v1 - v0) // 8)
        _draw_waveform()

    hbar.config(command=_on_hbar)

    def _set_mod(mod_name):
        if state["mod"] != mod_name:
            state["mod"] = mod_name
            _draw_hover_ruler()
            _update_mode_indicators()

    def _clear_mod(mod_name):
        if state["mod"] == mod_name:
            state["mod"] = None
            _draw_hover_ruler()
            _update_mode_indicators()

    def _on_wave_enter(event):
        state["mouse_inside"] = True
        state["mouse_x"] = event.x
        state["mod"] = _detect_mod(event)
        _draw_hover_ruler()
        _update_mode_indicators()

    def _on_wave_leave(_event):
        state["mouse_inside"] = False
        canvas.delete("hover_ruler")
        _update_mode_indicators()

    def _on_wave_motion(event):
        state["mouse_inside"] = True
        state["mouse_x"] = event.x
        state["mod"] = _detect_mod(event)
        fl = state["follow"]
        if fl in ("t2", "s2", "d2", "f2") and len(state["working_buf"]) > 0:
            state[fl] = _x_to_sample(event.x)
            _draw_waveform()
            return
        _draw_hover_ruler()
        _update_mode_indicators()

    def _commit_slice_fade():
        fa, fb = state["f1"], state["f2"]
        state["follow"] = None
        state["f1"] = None
        state["f2"] = None
        if fa is None or fb is None or int(fa) == int(fb):
            _draw_waveform()
            return
        _push_undo()
        state["working_buf"] = _apply_directional_fade(state["working_buf"], sr, int(fa), int(fb))
        _draw_waveform()
        _restart_preview_if_playing()

    def _commit_silence(_event=None):
        sl = _ordered("t1", "t2")
        state["follow"] = None
        if sl is None:
            _draw_waveform()
            return
        _push_undo()
        state["working_buf"] = _silence_slice_with_fades(
            state["working_buf"], sr, sl[0], sl[1], float(fade_in_var.get()), float(fade_out_var.get())
        )
        state["t1"] = None
        state["t2"] = None
        _draw_waveform()
        _restart_preview_if_playing()

    def _apply_stretch_target(target_end: int):
        sl_s = _ordered("s1", "s2")
        state["follow"] = None
        if sl_s is None:
            _draw_waveform()
            return
        buf = state["working_buf"]
        total = len(buf)
        s_lo, s_hi = sl_s
        old_len = max(1, s_hi - s_lo)
        clamped_target = max(s_lo + 64, min(total, int(target_end)))
        new_len = max(64, clamped_target - s_lo)
        if abs(new_len - old_len) < 64:
            state["s1"] = None
            state["s2"] = None
            _draw_waveform()
            return
        ratio = max(0.25, min(4.0, new_len / float(old_len)))
        _push_undo()
        stretched = time_stretch_wsola(buf[s_lo:s_hi], sr, ratio)
        out = buf.copy()
        write_len = min(len(stretched), total - s_lo)
        # Si squeeze : blanchit d'abord [s_lo : s_hi] pour ne jamais decaler la suite apres s_hi
        if write_len < old_len:
            out[s_lo:s_hi] = 0.0
        seg = stretched[:write_len].copy()
        declick = min(write_len // 2, max(4, int(round(sr * 0.003))))
        if declick > 1:
            if s_lo > 0:
                seg[:declick] *= _cosine_fade_in(declick)
            if (s_lo + write_len) < total:
                seg[-declick:] *= _cosine_fade_out(declick)
        out[s_lo : s_lo + write_len] = seg
        state["working_buf"] = np.ascontiguousarray(out, dtype=np.float32)
        state["s1"] = None
        state["s2"] = None
        _draw_waveform()
        _restart_preview_if_playing()

    def _apply_move_target(dest_pos: int):
        sl_d = _ordered("d1", "d2")
        state["follow"] = None
        if sl_d is None:
            _draw_waveform()
            return
        _push_undo()
        state["working_buf"] = _move_block_preserve_length(state["working_buf"], sl_d[0], sl_d[1], dest_pos)
        state["d1"] = None
        state["d2"] = None
        _draw_waveform()
        _restart_preview_if_playing()

    def _on_wave_press(event):
        total = len(state["working_buf"])
        if total == 0:
            return
        state["mouse_inside"] = True
        state["mouse_x"] = event.x

        fl = state["follow"]
        if fl == "t2":
            state["t2"] = _x_to_sample(event.x)
            state["follow"] = "silence_confirm" if _ordered("t1", "t2") is not None else None
            _draw_waveform()
            return
        if fl == "silence_confirm":
            _commit_silence()
            return
        if fl == "s2":
            state["s2"] = _x_to_sample(event.x)
            state["follow"] = "stretch_target" if _ordered("s1", "s2") is not None else None
            _draw_waveform()
            return
        if fl == "stretch_target":
            _apply_stretch_target(_x_to_sample(event.x, allow_beyond=True))
            return
        if fl == "d2":
            state["d2"] = _x_to_sample(event.x)
            state["follow"] = "move_target" if _ordered("d1", "d2") is not None else None
            _draw_waveform()
            return
        if fl == "move_target":
            _apply_move_target(_x_to_sample(event.x))
            return
        if fl == "f2":
            state["f2"] = _x_to_sample(event.x)
            _commit_slice_fade()
            return

        mod = _detect_mod(event)
        if mod in ("shift", "alt", "ctrl", "ctrl_shift"):
            k1, k2 = {"shift": ("t1", "t2"), "alt": ("s1", "s2"), "ctrl": ("d1", "d2"), "ctrl_shift": ("f1", "f2")}[mod]
            pos = _x_to_sample(event.x)
            state[k1] = pos
            state[k2] = pos
            state["follow"] = k2
            _draw_waveform()
            return

        v0, v1 = _get_view_range()
        span = max(1, v1 - v0)
        x = max(0, min(W, event.x))
        x_start = ((state["start_sample"] - v0) / float(span)) * W
        x_end = ((state["end_sample"] - v0) / float(span)) * W
        state["drag_target"] = "start" if abs(x - x_start) <= abs(x - x_end) else "end"
        _on_wave_drag(event)

    def _on_wave_drag(event):
        total = len(state["working_buf"])
        target = state["drag_target"]
        if total == 0 or not target:
            return
        pos = _x_to_sample(event.x)
        min_gap = max(1, int(0.05 * sr))
        if target == "start":
            state["start_sample"] = max(0, min(state["end_sample"] - min_gap, pos))
        else:
            state["end_sample"] = max(state["start_sample"] + min_gap, min(total, pos))
        _draw_waveform()

    def _on_wave_release(_event):
        was_drag = state["drag_target"] is not None
        state["drag_target"] = None
        if was_drag and state["previewing"]:
            _restart_preview_if_playing()

    def _on_pan_press(event):
        state["pan_start_x"] = event.x
        state["pan_start_view"] = state["view_start"]
        canvas.config(cursor="fleur")

    def _on_pan_drag(event):
        total = len(state["working_buf"])
        if total == 0 or "pan_start_x" not in state:
            return
        v0, v1 = _get_view_range()
        dx = event.x - state["pan_start_x"]
        state["view_start"] = state["pan_start_view"] - int(round((dx / float(W)) * max(1, v1 - v0)))
        _draw_waveform()

    def _on_pan_release(_event):
        state.pop("pan_start_x", None)
        canvas.config(cursor="sb_h_double_arrow")

    def _on_mousewheel(event):
        ratio = max(0.0, min(1.0, event.x / float(W)))
        _set_zoom(state["zoom"] * (1.6 if event.delta > 0 else (1.0 / 1.6)), anchor_ratio=ratio)

    canvas.bind("<Enter>", _on_wave_enter)
    canvas.bind("<Leave>", _on_wave_leave)
    canvas.bind("<Motion>", _on_wave_motion)
    def _on_wave_press_any(event):
        _on_wave_press(event)
        return "break"

    canvas.bind("<ButtonPress-1>", _on_wave_press_any)
    canvas.bind("<Alt-ButtonPress-1>", _on_wave_press_any)
    canvas.bind("<Shift-ButtonPress-1>", _on_wave_press_any)
    canvas.bind("<Control-ButtonPress-1>", _on_wave_press_any)
    canvas.bind("<B1-Motion>", _on_wave_drag)
    canvas.bind("<ButtonRelease-1>", _on_wave_release)
    canvas.bind("<ButtonPress-2>", _on_pan_press)
    canvas.bind("<B2-Motion>", _on_pan_drag)
    canvas.bind("<ButtonRelease-2>", _on_pan_release)
    canvas.bind("<MouseWheel>", _on_mousewheel)

    def _build_processed_selection() -> np.ndarray:
        seg = state["working_buf"][state["start_sample"] : state["end_sample"]].copy()
        if len(seg) == 0:
            return seg
        seg = _apply_gain_db(seg, float(gain_var.get()))
        if norm_var.get():
            seg = _normalize_buffer(seg, target_db=-0.5)
        seg = _apply_fades(seg, sr, float(fade_in_var.get()), float(fade_out_var.get()))
        return np.ascontiguousarray(seg, dtype=np.float32)

    def _animate_playhead():
        canvas.delete("playhead")
        if not state["previewing"] or not win.winfo_exists():
            state["playhead_after_id"] = None
            return
        ratio = app.audio_engine.get_track_progress(track) if getattr(app, "audio_engine", None) else None
        if ratio is not None:
            s0, s1 = state["start_sample"], state["end_sample"]
            cur = s0 + ratio * max(1, s1 - s0)
            v0, v1 = _get_view_range()
            px = ((cur - v0) / float(max(1, v1 - v0))) * W
            if 0 <= px <= W:
                canvas.create_line(px, 0, px, H, fill="#facc15", width=2, tags="playhead")
                canvas.create_polygon(px - 5, 0, px + 5, 0, px, 8, fill="#facc15", outline="", tags="playhead")
        state["playhead_after_id"] = win.after(30, _animate_playhead)

    def _stop_preview():
        state["previewing"] = False
        if state.get("playhead_after_id") is not None:
            try:
                win.after_cancel(state["playhead_after_id"])
            except Exception:
                pass
            state["playhead_after_id"] = None
        if canvas.winfo_exists():
            canvas.delete("playhead")
        if getattr(app, "audio_engine", None) is not None:
            app.stop_track(track)
            app.active_scene[track] = None
            app.refresh_pad(track, scene)
        if play_btn.winfo_exists():
            play_btn.config(text="▶ Pré-écouter (Boucle)", bg="#16a34a")

    def _restart_preview_if_playing():
        if not state["previewing"] or getattr(app, "audio_engine", None) is None:
            return
        seg = _build_processed_selection()
        if len(seg) == 0:
            _stop_preview()
            return
        if state.get("playhead_after_id") is not None:
            try:
                win.after_cancel(state["playhead_after_id"])
            except Exception:
                pass
            state["playhead_after_id"] = None
        app.stop_track(track)
        app.update_track_output(track)
        app.audio_engine.play_track(
            track, seg, delay_ms=app.track_delay_ms[track], send_amount=app.track_send[track], loop=True
        )
        _animate_playhead()

    def _toggle_preview():
        if state["previewing"]:
            _stop_preview()
            return
        if getattr(app, "audio_engine", None) is None:
            return
        seg = _build_processed_selection()
        if len(seg) == 0:
            return
        app.stop_track(track)
        app.update_track_output(track)
        app.audio_engine.play_track(
            track, seg, delay_ms=app.track_delay_ms[track], send_amount=app.track_send[track], loop=True
        )
        state["previewing"] = True
        play_btn.config(text="⏹ Arrêter écoute", bg="#dc2626")
        _animate_playhead()

    custom_bars_var = tk.IntVar(value=32)
    clip_bpm_var = tk.DoubleVar(value=round(init_bpm, 1))
    force_bpm_var = tk.BooleanVar(value=existing_clip_bpm is not None)
    _syncing_bpm_ui = [False]

    def _apply_editor_bpm(new_bpm: float, auto_check_force: bool = True):
        clamped = round(max(40.0, min(300.0, float(new_bpm))), 1)
        state["editor_bpm"] = clamped
        state["bar_samples"] = max(1, int(round((60.0 / max(1.0, clamped)) * bpb * sr)))
        _syncing_bpm_ui[0] = True
        try:
            clip_bpm_var.set(clamped)
        finally:
            _syncing_bpm_ui[0] = False
        if auto_check_force:
            force_bpm_var.set(True)
        _draw_waveform()

    def _on_bpm_spin_changed(*_args):
        if _syncing_bpm_ui[0]:
            return
        try:
            val = float(str(clip_bpm_var.get()).replace(",", "."))
        except (ValueError, tk.TclError):
            return
        if 40.0 <= val <= 300.0:
            _apply_editor_bpm(val, auto_check_force=True)

    def _detect_editor_bpm():
        seg = state["working_buf"][state["start_sample"] : state["end_sample"]]
        if len(seg) == 0:
            seg = state["working_buf"]
        detected = detect_clip_bpm(seg, sr, filename=path.name)
        _apply_editor_bpm(detected, auto_check_force=True)
        guide_var.set(f"🔍 BPM détecté : {detected:.1f} BPM (Forcer BPM activé).")

    def _mul_editor_bpm(factor: float):
        try:
            cur = float(str(clip_bpm_var.get()).replace(",", "."))
        except (ValueError, tk.TclError):
            cur = state["editor_bpm"]
        nxt = round(cur * factor, 1)
        if 40.0 <= nxt <= 300.0:
            _apply_editor_bpm(nxt, auto_check_force=True)
            guide_var.set(f"⚡ BPM ajusté à {nxt:.1f} BPM (Forcer BPM activé).")

    def _snap_bars(num_bars: int, update_spinbox: bool = True):
        n_clean = max(1, min(240, int(num_bars)))
        if update_spinbox:
            custom_bars_var.set(n_clean)
        target_len = max(1, n_clean * int(state["bar_samples"]))
        needed_total = int(state["start_sample"]) + target_len
        buf = state["working_buf"]
        if len(buf) < needed_total:
            _push_undo()
            missing = needed_total - len(buf)
            pad_shape = (missing, buf.shape[1]) if buf.ndim == 2 else (missing,)
            pad = np.zeros(pad_shape, dtype=np.float32)
            state["working_buf"] = np.ascontiguousarray(np.concatenate([buf, pad], axis=0), dtype=np.float32)
        state["end_sample"] = needed_total
        _draw_waveform()
        _restart_preview_if_playing()

    def _apply_custom_bars(_event=None):
        try:
            val = int(custom_bars_var.get())
        except (ValueError, tk.TclError):
            val = 32
        _snap_bars(val, update_spinbox=True)

    def _smooth_working():
        _push_undo()
        smoothed, n_fix = _smooth_clicks_hermite(
            state["working_buf"], sr, state["start_sample"], state["end_sample"]
        )
        if n_fix == 0:
            if state["local_undo"]:
                state["local_undo"].pop()
            guide_var.set("Lissage : aucun clic detecte sur la selection.")
            return
        state["working_buf"] = smoothed
        _draw_waveform()
        _restart_preview_if_playing()
        guide_var.set(f"Lissage : {n_fix} artefact(s) gomme(s) par interpolation d'Hermite (Ctrl+Z annule).")

    def _reverse_working():
        _push_undo()
        state["working_buf"] = np.ascontiguousarray(state["working_buf"][::-1].copy(), dtype=np.float32)
        total = len(state["working_buf"])
        old_s0, old_s1 = state["start_sample"], state["end_sample"]
        state["start_sample"] = total - old_s1
        state["end_sample"] = total - old_s0
        for k in ("t1", "t2", "s1", "s2", "d1", "d2", "f1", "f2"):
            state[k] = None
        state["follow"] = None
        _draw_waveform()
        _restart_preview_if_playing()

    def _reset_all():
        _stop_preview()
        state["working_buf"] = state["base_buf"].copy()
        state["start_sample"] = 0
        state["end_sample"] = len(state["working_buf"])
        for k in ("t1", "t2", "s1", "s2", "d1", "d2", "f1", "f2"):
            state[k] = None
        state["follow"] = None
        state["local_undo"].clear()
        state["zoom"] = 1.0
        state["view_start"] = 0
        custom_bars_var.set(32)
        _apply_editor_bpm(init_bpm, auto_check_force=False)
        force_bpm_var.set(existing_clip_bpm is not None)
        fade_in_var.set(5)
        fade_out_var.set(10)
        gain_var.set(0.0)
        norm_var.set(False)
        _draw_waveform()

    bar1 = tk.Frame(win, bg="#1f2937", padx=8, pady=7)
    bar1.pack(fill="x", pady=(0, 5))

    tk.Label(bar1, text="Zoom:", bg="#1f2937", fg="#ffffff", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 2))
    tk.Button(bar1, text="-", command=lambda: _set_zoom(state["zoom"] / 2.0), bg="#374151", fg="#ffffff", font=("Segoe UI", 8, "bold"), width=2, cursor="hand2").pack(side="left", padx=1)
    tk.Button(bar1, text="+", command=lambda: _set_zoom(state["zoom"] * 2.0), bg="#374151", fg="#ffffff", font=("Segoe UI", 8, "bold"), width=2, cursor="hand2").pack(side="left", padx=1)
    tk.Button(bar1, text="1x", command=lambda: _set_zoom(1.0), bg="#374151", fg="#93c5fd", font=("Segoe UI", 8, "bold"), padx=4, cursor="hand2").pack(side="left", padx=(1, 6))

    tk.Label(bar1, text="Snap:", bg="#1f2937", fg="#fbbf24", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 2))
    ttk.Combobox(bar1, textvariable=snap_var, values=("OFF", "1/4 Temps", "1 Temps", "1 Mesure"), state="readonly", width=8, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 6))

    tk.Label(bar1, text="Durée:", bg="#1f2937", fg="#ffffff", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 2))
    for nb in (1, 2, 4, 8, 16):
        tk.Button(bar1, text=f"{nb}M", command=lambda n=nb: _snap_bars(n), bg="#0284c7", fg="#ffffff", font=("Segoe UI", 8, "bold"), padx=4, pady=2, cursor="hand2").pack(side="left", padx=1)

    bars_spin = tk.Spinbox(
        bar1,
        from_=1,
        to=240,
        increment=1,
        textvariable=custom_bars_var,
        command=_apply_custom_bars,
        width=4,
        font=("Segoe UI", 8, "bold"),
        justify="center",
    )
    bars_spin.pack(side="left", padx=(3, 1))
    bars_spin.bind("<Return>", _apply_custom_bars)
    tk.Button(
        bar1,
        text="M",
        command=_apply_custom_bars,
        bg="#0369a1",
        fg="#ffffff",
        font=("Segoe UI", 8, "bold"),
        padx=4,
        pady=2,
        cursor="hand2",
    ).pack(side="left", padx=(0, 5))

    # Contrôles BPM du clip (Détection, ÷2, ×2, Case BPM, Coche Forcer BPM)
    tk.Button(bar1, text="🔍 BPM", command=_detect_editor_bpm, bg="#1d4ed8", fg="#ffffff", font=("Segoe UI", 8, "bold"), padx=5, pady=2, cursor="hand2").pack(side="left", padx=(2, 1))
    tk.Button(bar1, text="÷2", command=lambda: _mul_editor_bpm(0.5), bg="#b45309", fg="#ffffff", font=("Segoe UI", 8, "bold"), padx=4, pady=2, cursor="hand2").pack(side="left", padx=1)
    tk.Button(bar1, text="×2", command=lambda: _mul_editor_bpm(2.0), bg="#0e7490", fg="#ffffff", font=("Segoe UI", 8, "bold"), padx=4, pady=2, cursor="hand2").pack(side="left", padx=1)

    bpm_spin = tk.Spinbox(
        bar1,
        from_=40.0,
        to=300.0,
        increment=0.5,
        textvariable=clip_bpm_var,
        command=_on_bpm_spin_changed,
        width=5,
        font=("Segoe UI", 8, "bold"),
        justify="center",
    )
    bpm_spin.pack(side="left", padx=(3, 2))
    bpm_spin.bind("<Return>", _on_bpm_spin_changed)
    clip_bpm_var.trace_add("write", _on_bpm_spin_changed)

    tk.Checkbutton(
        bar1,
        text="Forcer BPM",
        variable=force_bpm_var,
        bg="#1f2937",
        fg="#fbbf24",
        selectcolor="#111827",
        activebackground="#1f2937",
        activeforeground="#ffffff",
        font=("Segoe UI", 8, "bold"),
    ).pack(side="left", padx=(0, 5))

    tk.Button(bar1, text="Lissage", command=_smooth_working, bg="#0f766e", fg="#ffffff", font=("Segoe UI", 8, "bold"), padx=5, pady=2, cursor="hand2").pack(side="left", padx=1)
    tk.Button(bar1, text="⇄ Rev", command=_reverse_working, bg="#7c3aed", fg="#ffffff", font=("Segoe UI", 8, "bold"), padx=5, pady=2, cursor="hand2").pack(side="left", padx=(3, 2))
    tk.Button(bar1, text="↺ Reset", command=_reset_all, bg="#4b5563", fg="#ffffff", font=("Segoe UI", 8, "bold"), padx=6, pady=2, cursor="hand2").pack(side="right")

    def _on_level_change(*_args):
        _draw_waveform()
        _restart_preview_if_playing()

    bar2 = tk.Frame(win, bg="#1f2937", padx=10, pady=7)
    bar2.pack(fill="x", pady=(0, 8))

    fade_in_var = tk.IntVar(value=5)
    fade_out_var = tk.IntVar(value=10)
    gain_var = tk.DoubleVar(value=0.0)
    norm_var = tk.BooleanVar(value=False)

    fade_in_var.trace_add("write", _on_level_change)
    fade_out_var.trace_add("write", _on_level_change)
    gain_var.trace_add("write", _on_level_change)
    norm_var.trace_add("write", _on_level_change)

    tk.Label(bar2, text="Fade In (ms):", bg="#1f2937", fg="#ffffff", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 3))
    tk.Spinbox(bar2, from_=0, to=2000, increment=5, textvariable=fade_in_var, command=_on_level_change, width=5, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))

    tk.Label(bar2, text="Fade Out (ms):", bg="#1f2937", fg="#ffffff", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 3))
    tk.Spinbox(bar2, from_=0, to=2000, increment=5, textvariable=fade_out_var, command=_on_level_change, width=5, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))

    tk.Label(bar2, text="Gain (dB):", bg="#1f2937", fg="#ffffff", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 3))
    tk.Spinbox(bar2, from_=-24.0, to=18.0, increment=0.5, textvariable=gain_var, width=5, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))

    tk.Checkbutton(
        bar2, text="Norm. -0.5 dB", variable=norm_var,
        bg="#1f2937", fg="#86efac", selectcolor="#111827",
        activebackground="#1f2937", activeforeground="#ffffff", font=("Segoe UI", 8, "bold"),
    ).pack(side="left", padx=(0, 10))

    # Voyants d'état clignotants (aucun clic requis pour activer Shift / Alt / Ctrl)
    ind_move = tk.Label(bar2, text="Ctrl • Déplacer", bg="#1f2937", fg="#67e8f9", font=("Segoe UI", 8, "bold"), padx=7, pady=2, relief="ridge", bd=1)
    ind_move.pack(side="right", padx=2)
    ind_stretch = tk.Label(bar2, text="Alt • Stretch", bg="#1f2937", fg="#d8b4fe", font=("Segoe UI", 8, "bold"), padx=7, pady=2, relief="ridge", bd=1)
    ind_stretch.pack(side="right", padx=2)
    ind_silence = tk.Label(bar2, text="Shift • Blanchir", bg="#1f2937", fg="#fdba74", font=("Segoe UI", 8, "bold"), padx=7, pady=2, relief="ridge", bd=1)
    ind_silence.pack(side="right", padx=2)
    ind_fade = tk.Label(bar2, text="Ctrl+Shift • Fade", bg="#1f2937", fg="#6ee7b7", font=("Segoe UI", 8, "bold"), padx=7, pady=2, relief="ridge", bd=1)
    ind_fade.pack(side="right", padx=2)

    def _commit_to_pad(target_track: int, target_scene: int, as_new: bool):
        _stop_preview()
        final_buf = _build_processed_selection()
        if len(final_buf) == 0:
            messagebox.showwarning("Sélection vide", "La zone sélectionnée est vide.", parent=win)
            return
        _ = float(final_buf[::512, 0].sum())

        dest_key = (target_track, target_scene)
        try:
            import APCmini_undo
            APCmini_undo.record_pads_before_change(app, [dest_key], label="Édition clip")
        except Exception:
            pass

        app.clips_dir.mkdir(parents=True, exist_ok=True)
        clean_stem = re.sub(r"^S\d+\+T\d+_", "", path.stem, flags=re.IGNORECASE)
        if as_new:
            clean_stem = f"{clean_stem}_Edit"

        new_path = app.clips_dir / f"S{target_scene + 1}+T{target_track + 1}_{clean_stem}.wav"
        old_path = app.clip_paths.get(dest_key)
        try:
            if old_path and old_path.exists() and old_path != new_path:
                old_path.unlink()
            sf.write(str(new_path), final_buf, sr, subtype="FLOAT")
        except Exception as err:
            messagebox.showerror("Erreur d'enregistrement", str(err), parent=win)
            return

        if hasattr(app, "raw_sounds"):
            app.raw_sounds[target_track][target_scene] = final_buf
        app.sounds[target_track][target_scene] = final_buf
        app.clip_paths[dest_key] = new_path
        if hasattr(app, "_warped_cache"):
            app._warped_cache.pop(dest_key, None)
        if hasattr(app, "applied_warp_bpms"):
            app.applied_warp_bpms.pop(dest_key, None)

        forced_bpm_val = None
        if force_bpm_var.get():
            try:
                forced_bpm_val = round(
                    max(40.0, min(300.0, float(str(clip_bpm_var.get()).replace(",", ".")))),
                    1,
                )
            except (ValueError, tk.TclError):
                forced_bpm_val = float(state["editor_bpm"])
            if hasattr(app, "clip_bpms"):
                app.clip_bpms[dest_key] = forced_bpm_val
        elif hasattr(app, "clip_bpms") and dest_key not in app.clip_bpms:
            app.clip_bpms[dest_key] = float(scene_bpm)

        from APCmini_clips import save_session_warp_state, _run_pad_warp_async
        if dest_key in getattr(app, "warped_pads", set()):
            src_to_use = forced_bpm_val if forced_bpm_val is not None else getattr(app, "clip_bpms", {}).get(dest_key, float(scene_bpm))
            _run_pad_warp_async(app, target_track, target_scene, final_buf, new_path, forced_src_bpm=float(src_to_use))
        else:
            app.refresh_pad(target_track, target_scene)

        save_session_warp_state(app)
        app.sync_hardware_leds()
        if hasattr(app, "status"):
            bpm_msg = f" @ {forced_bpm_val:.1f} BPM forcé" if forced_bpm_val is not None else ""
            app.status.config(
                text=f"✓ Clip édité enregistré sur S{target_scene + 1} / T{target_track + 1} ({len(final_buf) / sr:.2f}s{bpm_msg}).",
                fg="#86efac",
            )
        win.destroy()

    def _save_to_new_free_pad():
        free_slot = next(
            ((t_idx, s_idx) for s_idx in range(len(app.sounds[0])) for t_idx in range(len(app.sounds)) if app.sounds[t_idx][s_idx] is None),
            None,
        )
        if free_slot is None:
            messagebox.showwarning("Grille pleine", "Aucun pad vide disponible sur la grille 8×8.", parent=win)
            return
        _commit_to_pad(free_slot[0], free_slot[1], as_new=True)

    bar3 = tk.Frame(win, bg="#111827")
    bar3.pack(fill="x", pady=(2, 0))

    play_btn = tk.Button(bar3, text="▶ Pré-écouter (Boucle)", command=_toggle_preview, bg="#16a34a", fg="#ffffff", font=("Segoe UI", 10, "bold"), padx=14, pady=5, cursor="hand2")
    play_btn.pack(side="left")

    def _on_close():
        if state.get("blink_after_id") is not None:
            try:
                win.after_cancel(state["blink_after_id"])
            except Exception:
                pass
            state["blink_after_id"] = None
        _stop_preview()
        win.destroy()

    tk.Button(bar3, text="Annuler", command=_on_close, bg="#374151", fg="#ffffff", font=("Segoe UI", 9, "bold"), padx=12, pady=5, cursor="hand2").pack(side="right", padx=(6, 0))
    tk.Button(bar3, text="+ Sauver sur pad libre", command=_save_to_new_free_pad, bg="#0e7490", fg="#ffffff", font=("Segoe UI", 9, "bold"), padx=12, pady=5, cursor="hand2").pack(side="right", padx=(6, 0))
    tk.Button(bar3, text="💾 Appliquer au pad", command=lambda: _commit_to_pad(track, scene, as_new=False), bg="#15803d", fg="#ffffff", font=("Segoe UI", 9, "bold"), padx=12, pady=5, cursor="hand2").pack(side="right")

    _draw_waveform()
    _blink_tick()

    win.protocol("WM_DELETE_WINDOW", _on_close)
    win.bind("<KeyPress-Shift_L>", lambda _e: _set_mod("shift"))
    win.bind("<KeyPress-Shift_R>", lambda _e: _set_mod("shift"))
    win.bind("<KeyRelease-Shift_L>", lambda _e: _clear_mod("shift"))
    win.bind("<KeyRelease-Shift_R>", lambda _e: _clear_mod("shift"))
    def _on_alt_press(_e=None):
        state["mod"] = "alt"
        _draw_hover_ruler()
        _update_mode_indicators()
        return "break"

    def _on_alt_release(_e=None):
        if state["mod"] == "alt":
            state["mod"] = None
            _draw_hover_ruler()
            _update_mode_indicators()
        return "break"

    win.bind("<KeyPress-Alt_L>", _on_alt_press)
    win.bind("<KeyPress-Alt_R>", _on_alt_press)
    win.bind("<KeyRelease-Alt_L>", _on_alt_release)
    win.bind("<KeyRelease-Alt_R>", _on_alt_release)
    win.bind("<KeyPress-Control_L>", lambda _e: _set_mod("ctrl"))
    win.bind("<KeyPress-Control_R>", lambda _e: _set_mod("ctrl"))
    win.bind("<KeyRelease-Control_L>", lambda _e: _clear_mod("ctrl"))
    win.bind("<KeyRelease-Control_R>", lambda _e: _clear_mod("ctrl"))
    def _on_escape(_event=None):
        has_active = (
            state.get("follow") is not None
            or any(state.get(k) is not None for k in ("t1", "t2", "s1", "s2", "d1", "d2", "f1", "f2"))
        )
        if has_active:
            state["follow"] = None
            for k in ("t1", "t2", "s1", "s2", "d1", "d2", "f1", "f2"):
                state[k] = None
            _draw_waveform()
            return "break"
        _on_close()
        return "break"

    win.bind("<Escape>", _on_escape)
    win.bind("<space>", lambda _e: _toggle_preview())
    win.bind("<Delete>", _commit_silence)
    win.bind("<Control-z>", _pop_undo)
    win.bind("<Control-Z>", _pop_undo)

    win.grab_set()
    win.focus_force()
