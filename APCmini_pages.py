############# APCmini_pages.py — Gestionnaire des 4 Pages (A, B, C, D = 256 pads) + Clignotement Jaune #############
from pathlib import Path
import shutil
import tkinter as tk
from APCmini_config import SCENES, TRACKS

PAGE_LABELS = ("A", "B", "C", "D")
NUM_PAGES = len(PAGE_LABELS)

def _new_empty_bank():
    """Crée une structure de banque vierge pour une matrice 8x8."""
    return {
        "sounds": [[None for _ in range(SCENES)] for _ in range(TRACKS)],
        "raw_sounds": [[None for _ in range(SCENES)] for _ in range(TRACKS)],
        "clip_paths": {},
        "clip_bpms": {},
        "warped_pads": set(),
        "applied_warp_bpms": {},
        "_warped_cache": {},
        "scene_follow_enabled": False,
        "scene_follow_actions": {},
    }

def ensure_pages_initialized(app):
    """Initialise les 4 pages (A, B, C, D) en reliant la Page A aux données actives."""
    for attr, default in (
        ("raw_sounds", [[None for _ in range(SCENES)] for _ in range(TRACKS)]),
        ("clip_bpms", {}),
        ("warped_pads", set()),
        ("applied_warp_bpms", {}),
        ("_warped_cache", {}),
        ("scene_follow_enabled", False),
        ("scene_follow_actions", {}),
    ):
        if not hasattr(app, attr):
            setattr(app, attr, default)

    if not hasattr(app, "active_page_track") or len(app.active_page_track) != TRACKS:
        app.active_page_track = [None] * TRACKS

    if not hasattr(app, "page_banks") or len(app.page_banks) != NUM_PAGES:
        app.page_banks = [_new_empty_bank() for _ in range(NUM_PAGES)]
        app.current_page = 0
        app.page_banks[0] = {
            "sounds": app.sounds,
            "raw_sounds": app.raw_sounds,
            "clip_paths": app.clip_paths,
            "clip_bpms": app.clip_bpms,
            "warped_pads": app.warped_pads,
            "applied_warp_bpms": app.applied_warp_bpms,
            "_warped_cache": app._warped_cache,
            "scene_follow_enabled": app.scene_follow_enabled,
            "scene_follow_actions": app.scene_follow_actions,
        }
    elif not hasattr(app, "current_page"):
        app.current_page = 0

def _save_current_bank_scalars(app):
    """Mémorise l'état de la page active avant de basculer."""
    ensure_pages_initialized(app)
    idx = app.current_page
    bank = app.page_banks[idx]
    bank["sounds"] = app.sounds
    bank["raw_sounds"] = app.raw_sounds
    bank["clip_paths"] = app.clip_paths
    bank["clip_bpms"] = app.clip_bpms
    bank["warped_pads"] = app.warped_pads
    bank["applied_warp_bpms"] = app.applied_warp_bpms
    bank["_warped_cache"] = app._warped_cache
    bank["scene_follow_enabled"] = bool(getattr(app, "scene_follow_enabled", False))
    bank["scene_follow_actions"] = dict(getattr(app, "scene_follow_actions", {}))

def _apply_bank_to_app(app, page_idx: int):
    """Branche les références actives de l'application sur la banque page_idx et rafraîchit l'UI."""
    app.current_page = page_idx
    import APCmini_pads
    APCmini_pads.sync_scene_bpm_widgets(app)
    bank = app.page_banks[page_idx]

    app.sounds = bank["sounds"]
    app.raw_sounds = bank["raw_sounds"]
    app.clip_paths = bank["clip_paths"]
    app.clip_bpms = bank["clip_bpms"]
    app.warped_pads = bank["warped_pads"]
    app.applied_warp_bpms = bank["applied_warp_bpms"]
    app._warped_cache = bank["_warped_cache"]
    app.scene_follow_enabled = bank["scene_follow_enabled"]
    app.scene_follow_actions = bank["scene_follow_actions"]

    if hasattr(app, "pad_buttons"):
        for t in range(TRACKS):
            for s in range(SCENES):
                app.refresh_pad(t, s)

    try:
        from APCmini_pads import refresh_scene_follow_buttons
        refresh_scene_follow_buttons(app)
    except Exception:
        pass

    if hasattr(app, "sync_hardware_leds"):
        app.sync_hardware_leds()

    try:
        import APCmini_clips
        APCmini_clips.update_warp_buttons_state(app)
    except Exception:
        pass

    refresh_page_buttons(app)

def _get_playing_pages(app) -> set:
    """Retourne l'ensemble des index de pages (0..3) ayant au moins un clip en lecture."""
    playing = set()
    active_scenes = getattr(app, "active_scene", [])
    playing_pages = getattr(app, "active_page_track", [])
    for t in range(min(len(active_scenes), len(playing_pages))):
        if active_scenes[t] is not None and playing_pages[t] is not None:
            playing.add(int(playing_pages[t]))
    return playing

def refresh_page_buttons(app, blink_on: bool = None):
    """Met à jour les boutons [A] [B] [C] [D] : jaune vif clignotant quand la page joue, bleu sinon si sélectionnée."""
    ensure_pages_initialized(app)
    if blink_on is None:
        blink_on = bool(getattr(app, "_oneshot_blink_on", True))

    playing_pages = _get_playing_pages(app)

    for idx, btn in enumerate(getattr(app, "page_buttons", [])):
        bank = app.page_banks[idx]
        has_clips = any(bank["sounds"][t][s] is not None for t in range(TRACKS) for s in range(SCENES))
        is_playing = idx in playing_pages
        is_current = (idx == app.current_page)

        lbl = f"{PAGE_LABELS[idx]}•" if has_clips else PAGE_LABELS[idx]

        if is_playing:
            bg_col = "#facc15" if blink_on else "#a16207"
            fg_col = "#111827" if blink_on else "#fef08a"
            btn.config(
                text=lbl,
                bg=bg_col,
                fg=fg_col,
                activebackground=bg_col,
                activeforeground=fg_col,
                relief="sunken" if is_current else "raised",
            )
        elif is_current:
            btn.config(
                text=lbl,
                bg="#0284c7",
                fg="#ffffff",
                activebackground="#0284c7",
                activeforeground="#ffffff",
                relief="sunken",
            )
        else:
            bg_idle = "#1f2937" if has_clips else "#111827"
            fg_idle = "#86efac" if has_clips else "#9ca3af"
            btn.config(
                text=lbl,
                bg=bg_idle,
                fg=fg_idle,
                activebackground=bg_idle,
                activeforeground=fg_idle,
                relief="raised",
            )

def switch_page(app, target_page: int, silent: bool = False):
    """Bascule instantanément sur la page 0..3 (A..D) sans couper l'audio en cours."""
    ensure_pages_initialized(app)
    target_page = max(0, min(NUM_PAGES - 1, int(target_page)))
    _save_current_bank_scalars(app)
    _apply_bank_to_app(app, target_page)

    if not silent and hasattr(app, "status"):
        nb_clips = sum(1 for t in range(TRACKS) for s in range(SCENES) if app.sounds[t][s] is not None)
        app.status.config(
            text=f"📑 Page {PAGE_LABELS[target_page]} active ({nb_clips} clip(s) sur cette matrice)",
            fg="#38bdf8",
        )

def reset_all_pages(app):
    """Réinitialise intégralement les 4 pages (A, B, C, D) à vide sans conserver aucune référence."""
    app.page_banks = [_new_empty_bank() for _ in range(NUM_PAGES)]
    app.active_page_track = [None] * TRACKS
    if hasattr(app, "pending_scene"):
        app.pending_scene = [None] * TRACKS
    if hasattr(app, "pending_page"):
        app.pending_page = [None] * TRACKS
    _apply_bank_to_app(app, 0)

def build_page_selector(app, parent_frame):
    """Construit la barre [A] [B] [C] [D] dans la barre supérieure."""
    ensure_pages_initialized(app)
    bg_col = parent_frame.cget("bg")
    frame = tk.Frame(parent_frame, bg=bg_col)
    tk.Label(frame, text="PAGE :", bg=bg_col, fg="#ffffff", font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 4))

    app.page_buttons = []
    for idx, letter in enumerate(PAGE_LABELS):
        btn = tk.Button(
            frame,
            text=letter,
            command=lambda p=idx: switch_page(app, p),
            width=3,
            font=("Segoe UI", 9, "bold"),
            bd=2,
            cursor="hand2",
        )
        btn.pack(side="left", padx=2)
        app.page_buttons.append(btn)

    refresh_page_buttons(app)
    return frame

def mark_set_dirty(app, dirty: bool = True):
    """Indique que la grille ou ses réglages ont été modifiés depuis la dernière sauvegarde."""
    app._set_dirty = bool(dirty)

def confirm_exit_if_dirty(app) -> bool:
    """Demande confirmation avant de quitter si des modifications n'ont pas été sauvées dans un Preset."""
    if not getattr(app, "_set_dirty", False):
        return True

    from tkinter import messagebox
    cur_name = getattr(app, "_current_loaded_preset", None)
    label_preset = f"le preset « {cur_name} »" if cur_name else "un nouveau preset"

    ans = messagebox.askyesnocancel(
        "Modifications non sauvegardées",
        f"La grille ou ses réglages ont été modifiés.\n\n"
        f"Veux-tu sauvegarder {label_preset} avant de quitter ?",
        parent=app.root,
    )
    if ans is None:
        return False
    if ans is True:
        app.save_mix_preset()
    return True

def set_track_playing_page(app, track: int, page_idx: int = None):
    """Enregistre sur quelle page (0..3) la piste track est en train de jouer et rafraîchit les onglets."""
    if not hasattr(app, "active_page_track") or len(app.active_page_track) != TRACKS:
        app.active_page_track = [None] * TRACKS
    app.active_page_track[track] = int(getattr(app, "current_page", 0)) if page_idx is None else page_idx
    refresh_page_buttons(app)

def is_pad_playing_on_current_page(app, track: int, scene: int) -> bool:
    """Retourne True uniquement si le clip actif sur track appartient bien à la page actuellement affichée."""
    if app.active_scene[track] != scene:
        return False
    playing_pages = getattr(app, "active_page_track", None)
    if not playing_pages or playing_pages[track] is None:
        return False
    return int(playing_pages[track]) == int(getattr(app, "current_page", 0))
