# ==============================================================================
# Programme          : APCmini_undo.py
# Chef de Projet     : Mister Ed'
# Assistant en chef  : Gemini
# Rôle               : Historique Undo / Redo (Ctrl+Z / Ctrl+Y) ciblé par pad,
#                      sans copie globale des 4 pages.
# ==============================================================================

from pathlib import Path
import tkinter as tk
from tkinter import ttk

MAX_HISTORY = 25

def _ensure_stacks(app):
    if not hasattr(app, "_undo_stack"):
        app._undo_stack = []
    if not hasattr(app, "_redo_stack"):
        app._redo_stack = []

def _capture_pad_state(app, page_idx: int, track: int, scene: int) -> dict:
    """Capture l'état complet d'un pad précis (RAM, métadonnées Warp et octets du .wav)."""
    import APCmini_pages

    APCmini_pages.ensure_pages_initialized(app)
    bank = app.page_banks[page_idx]
    key = (track, scene)

    raw_buf = bank["raw_sounds"][track][scene]
    cur_buf = bank["sounds"][track][scene]
    clip_path = bank["clip_paths"].get(key)
    file_bytes = None
    if clip_path is not None:
        p = Path(clip_path)
        if p.is_file():
            try:
                file_bytes = p.read_bytes()
            except OSError:
                file_bytes = None

    return {
        "page": int(page_idx),
        "track": int(track),
        "scene": int(scene),
        "raw_sound": raw_buf.copy() if raw_buf is not None else None,
        "sound": cur_buf.copy() if cur_buf is not None else None,
        "clip_path": str(clip_path) if clip_path is not None else None,
        "file_bytes": file_bytes,
        "clip_bpm": bank["clip_bpms"].get(key),
        "warped": key in bank.get("warped_pads", set()),
        "applied_warp_bpm": bank.get("applied_warp_bpms", {}).get(key),
    }

def _restore_pad_state(app, snap: dict):
    """Restaure un pad précis en RAM, sur disque et sur la grille / LEDs."""
    import APCmini_pages
    import APCmini_metronome

    APCmini_pages.ensure_pages_initialized(app)
    p_idx = snap["page"]
    track = snap["track"]
    scene = snap["scene"]
    key = (track, scene)
    bank = app.page_banks[p_idx]

    old_path = bank["clip_paths"].get(key)
    new_path_str = snap["clip_path"]
    new_path = Path(new_path_str) if new_path_str else None

    if old_path is not None and (new_path is None or Path(old_path) != new_path):
        try:
            if Path(old_path).is_file():
                Path(old_path).unlink()
        except OSError:
            pass

    if new_path is not None and snap["file_bytes"] is not None:
        try:
            new_path.parent.mkdir(parents=True, exist_ok=True)
            new_path.write_bytes(snap["file_bytes"])
        except OSError:
            pass

    raw_restored = snap["raw_sound"].copy() if snap["raw_sound"] is not None else None
    cur_restored = snap["sound"].copy() if snap["sound"] is not None else None
    bank["raw_sounds"][track][scene] = raw_restored
    bank["sounds"][track][scene] = cur_restored

    if new_path is not None:
        bank["clip_paths"][key] = new_path
    else:
        bank["clip_paths"].pop(key, None)

    if snap["clip_bpm"] is not None:
        bank["clip_bpms"][key] = float(snap["clip_bpm"])
    else:
        bank["clip_bpms"].pop(key, None)

    if snap["warped"]:
        bank["warped_pads"].add(key)
    else:
        bank["warped_pads"].discard(key)

    if snap["applied_warp_bpm"] is not None:
        bank["applied_warp_bpms"][key] = float(snap["applied_warp_bpm"])
    else:
        bank["applied_warp_bpms"].pop(key, None)

    bank["_warped_cache"].pop(key, None)

    if int(getattr(app, "current_page", 0)) == p_idx:
        app.raw_sounds[track][scene] = raw_restored
        app.sounds[track][scene] = cur_restored
        if new_path is not None:
            app.clip_paths[key] = new_path
        else:
            app.clip_paths.pop(key, None)
        if snap["clip_bpm"] is not None:
            app.clip_bpms[key] = float(snap["clip_bpm"])
        else:
            app.clip_bpms.pop(key, None)
        if snap["warped"]:
            app.warped_pads.add(key)
        else:
            app.warped_pads.discard(key)
        if snap["applied_warp_bpm"] is not None:
            app.applied_warp_bpms[key] = float(snap["applied_warp_bpm"])
        else:
            app.applied_warp_bpms.pop(key, None)
        if cur_restored is None and app.active_scene[track] == scene:
            app.stop_track(track)
            app.active_scene[track] = None
            APCmini_pages.set_track_playing_page(app, track, None)
            APCmini_metronome._stop_clock_if_idle(app)
        app.refresh_pad(track, scene)

def record_pads_before_change(app, coords, label: str = "Modification", page_idx=None):
    """À appeler juste avant une modification sur une liste de couples (track, scene)."""
    _ensure_stacks(app)
    p_idx = int(getattr(app, "current_page", 0)) if page_idx is None else int(page_idx)
    unique_coords = sorted({(int(t), int(s)) for (t, s) in coords})
    if not unique_coords:
        return
    entry = {
        "label": str(label),
        "pads": [_capture_pad_state(app, p_idx, t, s) for (t, s) in unique_coords],
    }
    app._undo_stack.append(entry)
    if len(app._undo_stack) > MAX_HISTORY:
        del app._undo_stack[0]
    app._redo_stack.clear()

def record_zone_before_change(app, t_min: int, t_max: int, s_min: int, s_max: int, label: str = "Zone"):
    """Raccourci pour capturer un rectangle complet (track, scene) avant action par lot."""
    coords = [
        (t, s)
        for t in range(min(t_min, t_max), max(t_min, t_max) + 1)
        for s in range(min(s_min, s_max), max(s_min, s_max) + 1)
    ]
    record_pads_before_change(app, coords, label=label)

def _apply_history_step(app, source_stack: list, target_stack: list, verb: str, infinitive: str):
    import APCmini_clips
    import APCmini_pages

    if not source_stack:
        if hasattr(app, "status"):
            app.status.config(text=f"Rien à {infinitive}.", fg="#fbbf24")
        return False

    entry = source_stack.pop()
    inverse_pads = [
        _capture_pad_state(app, item["page"], item["track"], item["scene"])
        for item in entry["pads"]
    ]
    target_stack.append({"label": entry["label"], "pads": inverse_pads})

    for item in entry["pads"]:
        _restore_pad_state(app, item)

    APCmini_clips.save_session_warp_state(app)
    APCmini_clips.update_warp_buttons_state(app)
    APCmini_pages.mark_set_dirty(app, True)
    APCmini_pages.refresh_page_buttons(app)
    if hasattr(app, "status"):
        app.status.config(
            text=f"{verb} : {entry['label']} ({len(entry['pads'])} pad(s))",
            fg="#38bdf8",
        )
    return True

def undo_last_action(app, event=None):
    """Annule la dernière opération enregistrée (Ctrl+Z)."""
    if event is not None and type(event.widget) is tk.Entry:
        return None
    _ensure_stacks(app)
    _apply_history_step(app, app._undo_stack, app._redo_stack, "Annulé", "annuler")
    return "break"

def redo_last_action(app, event=None):
    """Rétablit la dernière opération annulée (Ctrl+Y)."""
    if event is not None and type(event.widget) is tk.Entry:
        return None
    _ensure_stacks(app)
    _apply_history_step(app, app._redo_stack, app._undo_stack, "Rétabli", "rétablir")
    return "break"

def clear_history(app):
    """Vide les piles Undo/Redo (à appeler lors d'un chargement de preset ou kit vierge)."""
    _ensure_stacks(app)
    app._undo_stack.clear()
    app._redo_stack.clear()

def bind_undo_shortcuts(app):
    """Branche Ctrl+Z et Ctrl+Y sur la fenêtre principale."""
    _ensure_stacks(app)
    app.root.bind_all("<Control-z>", lambda e: undo_last_action(app, e))
    app.root.bind_all("<Control-Z>", lambda e: undo_last_action(app, e))
    app.root.bind_all("<Control-y>", lambda e: redo_last_action(app, e))
    app.root.bind_all("<Control-Y>", lambda e: redo_last_action(app, e))
