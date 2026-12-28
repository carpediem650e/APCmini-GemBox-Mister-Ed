# ==============================================================================
# Programme          : APCmini_pads.py
# Chef de Projet     : Mister Ed'
# Assistant en chef  : Gemini
# Rôle               : Matrice 8x8, barres de progression isolées par page,
#                      badges Warp, menus radiaux, sélection MultiPads par zone,
#                      BPM par scène, Follow Actions et synchronisation LEDs MK2.
# ==============================================================================

from pathlib import Path
import tkinter as tk
import re
import math
import shutil
import mido

from tkinterdnd2 import DND_FILES
from tkinter import messagebox, simpledialog, ttk

import os
os.environ["SD_ENABLE_ASIO"] = "1"
import soundfile as sf
import sounddevice as sd

from APCmini_clips import load_audio_buffer, is_clip_oneshot

from APCmini_config import (
    TRACKS, TRACK_COLORS, SCENES,
    SCENE_BUTTON_NOTE_START, WHITE,
    TEXT, MUTED, PANEL, EMPTY_COLOR,
    PLAYING_COLOR, MODE_BUTTON_NOTES,
    AUDIO_SUFFIXES
)

def pad_sample_name(self, track, scene):
    path = self.clip_paths.get((track, scene))
    if not path:
        return "-"
    name = re.sub(r"^S\d+\+T\d+_", "", path.stem, flags=re.IGNORECASE)
    return name[:32]

def _scene_label_text(self, scene):
    """Formate le texte court affiché sur le bouton SCENE 1..8 selon sa Follow Action (avec page cible)."""
    actions = getattr(self, "scene_follow_actions", {})
    rule = actions.get(scene)
    if not rule or rule.get("action", "NONE") == "NONE":
        return f"SCENE {scene + 1}"
    act = rule["action"]
    bars = int(rule.get("bars", 4))
    page_letters = ("A", "B", "C", "D")
    cur_p = int(getattr(self, "current_page", 0))
    tgt_p = int(rule.get("target_page", cur_p))
    p_prefix = f"{page_letters[tgt_p]}:" if (act == "GOTO" and tgt_p != cur_p) else ""

    short_map = {
        "NEXT": "SUIV",
        "PREV": "PRÉC",
        "FIRST": "S1",
        "RANDOM": "RND",
        "STOP": "STOP",
        "GOTO": f"{p_prefix}S{int(rule.get('target', 0)) + 1}",
    }
    tag = short_map.get(act, "")
    return f"S{scene + 1} {tag} {bars}m"

def refresh_scene_follow_buttons(self):
    """Actualise l'aspect visuel de l'interrupteur général et des 8 boutons SCENE."""
    enabled = bool(getattr(self, "scene_follow_enabled", False))
    if hasattr(self, "auto_scene_btn"):
        self.auto_scene_btn.config(
            text="AUTO : ON" if enabled else "AUTO : OFF",
            bg="#16a34a" if enabled else "#374151",
            fg="#ffffff" if enabled else "#cbd5e1",
        )
    actions = getattr(self, "scene_follow_actions", {})
    for s, btn in enumerate(getattr(self, "scene_config_buttons", [])):
        rule = actions.get(s)
        has_rule = bool(rule and rule.get("action", "NONE") != "NONE")
        btn.config(
            text=_scene_label_text(self, s),
            bg="#1e3a8a" if (has_rule and enabled) else ("#1f2937" if has_rule else "#111827"),
            fg="#93c5fd" if has_rule else MUTED,
        )

def toggle_scene_follow_master(self):
    """Interrupteur général ON/OFF global (commun aux 4 pages A, B, C, D)."""
    new_state = not bool(getattr(self, "scene_follow_enabled", False))
    self.scene_follow_enabled = new_state
    import APCmini_pages
    APCmini_pages.ensure_pages_initialized(self)
    for b in self.page_banks:
        b["scene_follow_enabled"] = new_state
    refresh_scene_follow_buttons(self)
    sync_scene_bpm_widgets(self)
    import APCmini_clips
    APCmini_clips.save_session_warp_state(self)
    if hasattr(self, "status"):
        state_str = "ACTIVÉ (4 pages)" if new_state else "DÉSACTIVÉ (4 pages)"
        self.status.config(
            text=f"Enchaînement automatique des scènes : {state_str}",
            fg="#86efac" if new_state else "#fbbf24",
        )

def open_scene_follow_dialog(self, scene):
    """Ouvre la fenêtre de configuration de la post-action d'une scène (y compris saut inter-pages A..D)."""
    if not hasattr(self, "scene_follow_actions"):
        self.scene_follow_actions = {}

    cur_p = int(getattr(self, "current_page", 0))
    page_letters = ("A", "B", "C", "D")
    cur = self.scene_follow_actions.get(
        scene, {"action": "NONE", "bars": 4, "target": 0, "target_page": cur_p}
    )

    win = tk.Toplevel(self.root)
    win.title(f"Post-action - Page {page_letters[cur_p]} / Scène {scene + 1}")
    win.configure(bg="#1f2937", padx=20, pady=16, highlightthickness=2, highlightbackground="#38bdf8")
    win.resizable(False, False)
    win.transient(self.root)

    tk.Label(
        win, text=f"⚡ Enchaînement automatique - Page {page_letters[cur_p]} / Scène {scene + 1}",
        bg="#1f2937", fg="#ffffff", font=("Segoe UI", 11, "bold"),
    ).pack(anchor="w", pady=(0, 10))

    action_labels = {
        "Aucune (Boucle infinie)": "NONE",
        "Scène Suivante": "NEXT",
        "Scène Précédente": "PREV",
        "Première Scène (S1)": "FIRST",
        "Aléatoire (Random)": "RANDOM",
        "Scène / Page précise": "GOTO",
        "Stop All (Arrêt complet)": "STOP",
    }
    inv_labels = {v: k for k, v in action_labels.items()}

    act_var = tk.StringVar(value=inv_labels.get(cur.get("action", "NONE"), "Aucune (Boucle infinie)"))
    bars_var = tk.IntVar(value=int(cur.get("bars", 4)))
    saved_tp = int(cur.get("target_page", cur_p))
    page_var = tk.StringVar(value=page_letters[max(0, min(3, saved_tp))])
    target_var = tk.IntVar(value=int(cur.get("target", 0)) + 1)

    row1 = tk.Frame(win, bg="#1f2937")
    row1.pack(fill="x", pady=4)
    tk.Label(row1, text="Action après lecture :", bg="#1f2937", fg="#e5e7eb", font=("Segoe UI", 10, "bold"), width=22, anchor="w").pack(side="left")
    ttk.Combobox(row1, textvariable=act_var, values=list(action_labels.keys()), state="readonly", width=24, font=("Segoe UI", 10)).pack(side="left")

    row2 = tk.Frame(win, bg="#1f2937")
    row2.pack(fill="x", pady=4)
    tk.Label(row2, text="Après N mesures :", bg="#1f2937", fg="#e5e7eb", font=("Segoe UI", 10, "bold"), width=22, anchor="w").pack(side="left")
    tk.Spinbox(row2, from_=1, to=64, textvariable=bars_var, width=5, font=("Segoe UI", 10, "bold")).pack(side="left")

    row3 = tk.Frame(win, bg="#1f2937")
    row3.pack(fill="x", pady=4)
    tk.Label(row3, text="Page cible (si précise) :", bg="#1f2937", fg="#93c5fd", font=("Segoe UI", 10, "bold"), width=22, anchor="w").pack(side="left")
    ttk.Combobox(row3, textvariable=page_var, values=page_letters, state="readonly", width=4, font=("Segoe UI", 10, "bold")).pack(side="left")

    row4 = tk.Frame(win, bg="#1f2937")
    row4.pack(fill="x", pady=4)
    tk.Label(row4, text="Scène cible (si précise) :", bg="#1f2937", fg="#e5e7eb", font=("Segoe UI", 10, "bold"), width=22, anchor="w").pack(side="left")
    tk.Spinbox(row4, from_=1, to=SCENES, textvariable=target_var, width=5, font=("Segoe UI", 10, "bold")).pack(side="left")

    def _save_rule():
        code = action_labels.get(act_var.get(), "NONE")
        if code == "NONE":
            self.scene_follow_actions.pop(scene, None)
        else:
            tp_idx = page_letters.index(page_var.get()) if page_var.get() in page_letters else cur_p
            self.scene_follow_actions[scene] = {
                "action": code,
                "bars": max(1, min(64, int(bars_var.get()))),
                "target_page": tp_idx,
                "target": max(0, min(SCENES - 1, int(target_var.get()) - 1)),
            }
        self.scene_follow_enabled = True
        refresh_scene_follow_buttons(self)
        import APCmini_clips
        APCmini_clips.save_session_warp_state(self)
        win.destroy()

    btn_row = tk.Frame(win, bg="#1f2937")
    btn_row.pack(fill="x", pady=(14, 0))
    tk.Button(btn_row, text="✓ Valider", command=_save_rule, bg="#16a34a", fg="#ffffff", font=("Segoe UI", 10, "bold"), padx=14, pady=4, cursor="hand2").pack(side="left")
    tk.Button(btn_row, text="Annuler", command=win.destroy, bg="#374151", fg="#ffffff", font=("Segoe UI", 10, "bold"), padx=14, pady=4, cursor="hand2").pack(side="right")

    win.bind("<Escape>", lambda _e: win.destroy())
    win.bind("<Return>", lambda _e: _save_rule())
    try:
        import APCmini_dialogs
        APCmini_dialogs.center_on_parent(win, self.root)
    except Exception:
        pass
    win.grab_set()

def build_pad_grid(self, body):
    pad_panel = tk.Frame(
        body, bg=PANEL, padx=4, pady=4,
        highlightthickness=8,
        highlightbackground="#CD0303",
        highlightcolor="#b91c1c", bd=0,
    )
    self.pad_panel = pad_panel
    pad_panel.grid(row=0, column=0, sticky="ew", padx=(0, 0))
    for col in range(10):
        pad_panel.columnconfigure(col, weight=1)

    if not hasattr(self, "scene_follow_enabled"):
        self.scene_follow_enabled = False
    if not hasattr(self, "scene_follow_actions"):
        self.scene_follow_actions = {}

    self.auto_scene_btn = tk.Button(
        pad_panel,
        text="AUTO : ON" if self.scene_follow_enabled else "AUTO : OFF",
        command=lambda: toggle_scene_follow_master(self),
        bg="#16a34a" if self.scene_follow_enabled else "#374151",
        fg="#ffffff" if self.scene_follow_enabled else "#cbd5e1",
        activebackground="#15803d",
        activeforeground="#ffffff",
        font=("Segoe UI", 9, "bold"),
        width=11,
        relief="raised",
        bd=2,
        cursor="hand2",
    )
    self.auto_scene_btn.grid(row=0, column=0, padx=3, pady=4)

    for track in range(TRACKS):
        tk.Label(
            pad_panel, text=f"T {track + 1}", bg=PANEL,
            fg=TRACK_COLORS[track],
            font=("Segoe UI", 12, "bold"),
            width=8,
        ).grid(row=0, column=track + 1, padx=2, pady=4)
    if not hasattr(self, "rec_with_scene"):
        self.rec_with_scene = tk.BooleanVar(value=False)
    self.rec_autolaunch_scene = bool(self.rec_with_scene.get())
    def _sync_rec_go(*_a):
        on = bool(self.rec_with_scene.get())
        self.rec_autolaunch_scene = on
        if hasattr(self, "rec_go_btn") and self.rec_go_btn.winfo_exists():
            self.rec_go_btn.config(text="Go ON" if on else "Go OFF", bg="#16a34a" if on else "#374151", fg="#f8fafc")
    def _toggle_rec_go():
        self.rec_with_scene.set(not bool(self.rec_with_scene.get()))
        _sync_rec_go()
    self.rec_with_scene.trace_add("write", _sync_rec_go)
    self.rec_go_btn = tk.Button(
        pad_panel,
        text="Go OFF",
        command=_toggle_rec_go,
        width=8,
        bg="#374151",
        fg="#f8fafc",
        activebackground="#22c55e",
        activeforeground="#111827",
        relief="raised",
        bd=2,
        pady=4,
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
    )
    self.rec_go_btn.grid(row=0, column=9, padx=4, pady=3)

    pad_w, pad_h = 68, 52
    self.scene_config_buttons = []

    for scene in range(SCENES):
        grid_row = scene + 1
        if not hasattr(self, "scene_bpm_vars") or scene == 0:
            self.scene_bpm_vars = []
        scene_left_cell = tk.Frame(pad_panel, bg=pad_panel.cget("bg"))
        scene_left_cell.grid(row=grid_row, column=0, padx=3, pady=4, sticky="ns")
        sc_cfg_btn = tk.Button(
            scene_left_cell,
            text=_scene_label_text(self, scene),
            command=lambda s=scene: open_scene_follow_dialog(self, s),
            bg="#111827",
            fg=MUTED,
            activebackground="#1e3a8a",
            activeforeground="#ffffff",
            font=("Segoe UI", 9, "bold"),
            width=11,
            relief="raised",
            bd=2,
            cursor="hand2",
        )
        sc_cfg_btn.pack(fill="x", pady=(0, 1))
        self.scene_config_buttons.append(sc_cfg_btn)
        try:
            _init_bpm = max(40, min(240, int(round(float(self.bpm.get())))))
        except Exception:
            _init_bpm = 120
        _sb_var = tk.StringVar(value=str(_init_bpm))
        _sb_var.trace_add("write", lambda *_a, s=scene: _on_scene_bpm_edited(self, s))
        _sb_row = tk.Frame(scene_left_cell, bg=pad_panel.cget("bg"))
        _sb_row.pack(side="bottom", fill="x")
        tk.Label(_sb_row, text="BPM", bg=pad_panel.cget("bg"), fg="#cbd5e1", font=("Segoe UI", 7, "bold")).pack(side="left", padx=(2, 2))
        tk.Spinbox(
            _sb_row,
            from_=40,
            to=240,
            increment=1,
            textvariable=_sb_var,
            command=lambda s=scene: _on_scene_bpm_edited(self, s),
            width=5,
            font=("Segoe UI", 8, "bold"),
            justify="center",
        ).pack(side="right")
        self.scene_bpm_vars.append(_sb_var)

        for track in range(TRACKS):
            exists = self.sounds[track][scene] is not None
            button = tk.Canvas(
                pad_panel,
                width=pad_w,
                height=pad_h,
                bg=TRACK_COLORS[track] if exists else EMPTY_COLOR,
                highlightthickness=0,
                relief="raised",
                bd=2,
                cursor="hand2",
            )
            button.grid(
                row=grid_row, column=track + 1, padx=3, pady=2,
                sticky="nsew",
            )

            button._prog_id = button.create_rectangle(
                0, pad_h - 5, 0, pad_h,
                fill="#ffffff", outline="", width=0
            )
            button._text_id = button.create_text(
                pad_w / 2,
                pad_h / 2,
                text=self.pad_sample_name(track, scene) if exists else "-",
                fill="#111827" if exists else "#657184",
                font=("Segoe UI", 8, "bold"),
                width=pad_w - 6,
                justify="center",
                anchor="center",
            )
            button._pad_size = (pad_w, pad_h)

            def _on_pad_resize(event, b=button):
                b._pad_size = (event.width, event.height)
                b.coords(b._text_id, event.width / 2, event.height / 2)
                b.itemconfig(b._text_id, width=max(20, event.width - 6))

            button.bind("<Configure>", _on_pad_resize)

            button.bind(
                "<Button-3>",
                lambda event, t=track, s=scene: self.show_pad_menu(event, t, s),
            )

            button.drop_target_register(DND_FILES)
            button.dnd_bind("<<DropEnter>>", lambda event: "copy")
            button.dnd_bind(
                "<<Drop>>",
                lambda event, t=track, s=scene: self.on_pad_drop(event, t, s),
            )

            def _on_press(event, t=track, s=scene, b=button):
                b.config(relief="sunken")
                self._pad_press_pos = (event.x_root, event.y_root)
                self._pad_did_drag = False
                self.pad_drag_start(event)

            def _on_motion(event):
                px, py = getattr(self, "_pad_press_pos", (event.x_root, event.y_root))
                if abs(event.x_root - px) > 5 or abs(event.y_root - py) > 5:
                    self._pad_did_drag = True
                self.pad_drag_motion(event)

            def _on_release(event, t=track, s=scene, b=button):
                b.config(relief="raised")
                self.pad_drag_drop(event)
                if not getattr(self, "_pad_did_drag", False):
                    self.pad_click(t, s)

            button.bind("<ButtonPress-1>", _on_press)
            button.bind("<B1-Motion>", _on_motion)
            button.bind("<ButtonRelease-1>", _on_release)

            self.pad_buttons[(track, scene)] = button

        # [MISTER_ED_SCENE_LABELS_START]
        # [MISTER_ED_SCENE_V7_START]
        scene_shift_labels = (
            # [MISTER_ED_SCENE_V8_START]
            "Clp Stp",
            # [MISTER_ED_SCENE_V8_END]
            "Solo",
            "Mute",
            "RecArm",
            "M\u00e9tro",
            "",
            "Clips",
            "Stp All",
        )
        # [MISTER_ED_SCENE_V7_END]
        # [MISTER_ED_SCENE_V4_START]
        # [MISTER_ED_SCENE_V5_START]
        sc_w, sc_h = 38, 38
        scene_button = tk.Canvas(
            pad_panel,
            width=sc_w,
            height=sc_h,
            bg=EMPTY_COLOR,
            highlightthickness=0,
            relief="raised",
            bd=2,
            cursor="hand2",
        )
        scene_button._sc_size = (sc_w, sc_h)
        scene_button._play_id = scene_button.create_text(
            sc_w / 2,
            11,
            text="\u25b6",
            fill=WHITE,
            font=("Segoe UI", 8, "bold"),
            anchor="center",
        )
        scene_button._shift_id = scene_button.create_text(
            sc_w / 2,
            26,
            text=scene_shift_labels[scene],
            fill="#4b5563",
            # [MISTER_ED_SCENE_V6_START]
            font=("Bahnschrift SemiCondensed", 8, "bold"),
            # [MISTER_ED_SCENE_V6_END]
            anchor="center",
        )
        # [MISTER_ED_SCENE_V5_END]
        # [MISTER_ED_SCENE_V4_END]
        scene_button.bind(
            "<ButtonPress-1>",
            lambda _e, b=scene_button: b.config(relief="sunken"),
        )
        scene_button.bind(
            "<ButtonRelease-1>",
            lambda _e, s=scene, b=scene_button: (b.config(relief="raised"), self.launch_scene(s)),
        )
        scene_button.grid(row=grid_row, column=9, padx=4, pady=4)
        # [MISTER_ED_SCENE_LABELS_END]
        self.scene_buttons.append(scene_button)

    refresh_scene_follow_buttons(self)

def _stop_recording_pad_blink(self):
    after_id = getattr(self, "_recording_pad_blink_after_id", None)
    if after_id is not None:
        try:
            self.root.after_cancel(after_id)
        except tk.TclError:
            pass
        self._recording_pad_blink_after_id = None

    target = getattr(self, "recording_target", None)
    if target is not None:
        button = self.pad_buttons.get(target)
        original_color = getattr(self, "_recording_pad_original_color", None)
        if button is not None and original_color is not None:
            button.config(bg=original_color)

def _start_recording_pad_blink(self):
    self._stop_recording_pad_blink()
    if self.recording_target is None:
        return

    self._recording_pad_blink_on = False
    track, scene = self.recording_target
    button = self.pad_buttons.get((track, scene))
    if button is not None:
        self._recording_pad_original_color = button.cget("bg")
        self._recording_pad_blink_tick()

def _recording_pad_blink_tick(self):
    if not self.recording or self.recording_target is None:
        self._stop_recording_pad_blink()
        return

    track, scene = self.recording_target
    button = self.pad_buttons.get((track, scene))
    if button is None:
        return

    self._recording_pad_blink_on = not self._recording_pad_blink_on
    color = "#ffffff" if self._recording_pad_blink_on else "#ff3030"
    button.config(bg=color)

    self._recording_pad_blink_after_id = self.root.after(
        300, self._recording_pad_blink_tick
    )

def update_pad_progress(self, track, scene, ratio: float, color="#facc15", num_bars=None):
    """Met à jour la barre de progression (10 px) + les graduations verticales permanentes de mesures."""
    import APCmini_pages

    is_playing_here = APCmini_pages.is_pad_playing_on_current_page(self, track, scene)
    is_rec_here = (color == "#0044ff")
    if not is_playing_here and not is_rec_here:
        ratio = 0.0

    button = self.pad_buttons.get((track, scene))
    if button is None or not hasattr(button, "_prog_id"):
        return
    w = button.winfo_width()
    h = button.winfo_height()
    if w <= 1 or h <= 1:
        w, h = getattr(button, "_pad_size", (68, 52))

    if num_bars is not None and int(round(float(num_bars))) >= 2:
        button._last_num_bars = int(round(float(num_bars)))
    elif not is_playing_here and not is_rec_here:
        button._last_num_bars = 1

    n_int = int(getattr(button, "_last_num_bars", 1))

    ratio = max(0.0, min(1.0, float(ratio)))
    show_bar = is_playing_here or is_rec_here or ratio > 0.0
    bar_w = max(3, int(w * ratio)) if show_bar else 0

    button.coords(button._prog_id, 0, h - 10, bar_w, h)
    button.itemconfig(button._prog_id, fill=color)
    button.tag_raise(button._prog_id)

    button.delete("bar_tick")
    if show_bar and 2 <= n_int <= 32:
        for i in range(1, n_int):
            x = int(w * (i / float(n_int)))
            button.create_line(
                x, h - 10, x, h,
                fill="#0f172a", width=2, tags="bar_tick"
            )
        button.tag_raise("bar_tick")

def refresh_pad(self, track, scene):
    """Met à jour l'affichage graphique du pad (couleur, barre, badge W) et la LED matérielle pour la page active."""
    import APCmini_pages

    cur_p = int(getattr(self, "current_page", 0))
    button = self.pad_buttons[(track, scene)]
    exists = self.sounds[track][scene] is not None
    active = APCmini_pages.is_pad_playing_on_current_page(self, track, scene)

    p_scenes = getattr(self, "pending_scene", [None] * TRACKS)
    p_pages = getattr(self, "pending_page", None)
    pending = (p_scenes[track] == scene) and (p_pages is None or p_pages[track] in (None, cur_p))

    is_warped = exists and ((track, scene) in getattr(self, "warped_pads", set()))

    w = button.winfo_width()
    h = button.winfo_height()
    if w <= 1 or h <= 1:
        w, h = getattr(button, "_pad_size", (68, 52))

    if pending:
        color = "#facc15"
        button.config(bg=TRACK_COLORS[track] if exists else EMPTY_COLOR)
        if not hasattr(button, "_pending_box"):
            button._pending_box = button.create_rectangle(
                2, 2, w - 2, h - 2,
                outline="#facc15", width=4
            )
        else:
            button.coords(button._pending_box, 2, 2, w - 2, h - 2)
            button.itemconfig(button._pending_box, state="normal")
        button.tag_raise(button._pending_box)
        button.itemconfig(
            button._text_id,
            fill="#111827" if exists else "#facc15",
            text="⏳ " + self.pad_sample_name(track, scene),
        )
    else:
        if hasattr(button, "_pending_box"):
            button.itemconfig(button._pending_box, state="hidden")

        if active:
            is_1s = is_clip_oneshot(self, track, scene)
            blink_white = is_1s and getattr(self, "_oneshot_blink_on", False)
            color = "#ffffff" if blink_white else PLAYING_COLOR
            button.config(bg=color)
            button.itemconfig(
                button._text_id,
                fill="#111827",
                text=self.pad_sample_name(track, scene),
            )
        elif exists:
            color = TRACK_COLORS[track]
            button.config(bg=color)
            button.itemconfig(
                button._text_id,
                fill="#111827",
                text=self.pad_sample_name(track, scene),
            )
            update_pad_progress(self, track, scene, 0.0)
        else:
            color = "#000000"
            button.config(bg=EMPTY_COLOR)
            button.itemconfig(button._text_id, fill="#657184", text="-")
            update_pad_progress(self, track, scene, 0.0)

    # Badge visuel "W" : Bleu (#0284c7) si calé au BPM actuel, Rouge (#dc2626) si en attente de calcul
    if is_warped:
        target_bpm = get_scene_target_bpm(self, scene)
        applied_bpm = getattr(self, "applied_warp_bpms", {}).get((track, scene))
        is_synced = (applied_bpm is not None) and (abs(applied_bpm - target_bpm) < 0.2)
        badge_bg = "#0284c7" if is_synced else "#dc2626"

        bx1, by1, bx2, by2 = max(4, w - 18), 3, max(18, w - 3), 17
        if not hasattr(button, "_warp_badge_bg"):
            button._warp_badge_bg = button.create_rectangle(
                bx1, by1, bx2, by2,
                fill=badge_bg, outline="#ffffff", width=1
            )
            button._warp_badge_txt = button.create_text(
                (bx1 + bx2) / 2, (by1 + by2) / 2,
                text="W", fill="#ffffff", font=("Segoe UI", 7, "bold")
            )
        else:
            button.coords(button._warp_badge_bg, bx1, by1, bx2, by2)
            button.coords(button._warp_badge_txt, (bx1 + bx2) / 2, (by1 + by2) / 2)
            button.itemconfig(button._warp_badge_bg, fill=badge_bg, state="normal")
            button.itemconfig(button._warp_badge_txt, state="normal")
        button.tag_raise(button._warp_badge_bg)
        button.tag_raise(button._warp_badge_txt)
    else:
        if hasattr(button, "_warp_badge_bg"):
            button.itemconfig(button._warp_badge_bg, state="hidden")
            button.itemconfig(button._warp_badge_txt, state="hidden")

    self.set_hardware_pad_color(track, scene, color)
    refresh_scene_buttons(self)

def refresh_scene_buttons(self):
    import APCmini_pages

    if not hasattr(self, "scene_buttons") or len(self.scene_buttons) < SCENES:
        return
    blink_on = getattr(self, "_oneshot_blink_on", False)
    for scene in range(SCENES):
        has_clip = any(self.sounds[t][scene] is not None for t in range(TRACKS))
        is_playing = any(
            APCmini_pages.is_pad_playing_on_current_page(self, t, scene)
            for t in range(TRACKS)
        )
        if is_playing:
            bg = "#4ade80" if blink_on else PLAYING_COLOR
            fg = "#111827"
            led_vel = 1 if blink_on else 2
        # [MISTER_ED_SCENE_V4_START]
        # [MISTER_ED_SCENE_V5_START]
        elif has_clip:
            bg = "#1d6b43"
            fg = "#e2e8f0"
            led_vel = 1
        # [MISTER_ED_SCENE_V5_END]
        # [MISTER_ED_SCENE_V4_END]
        else:
            bg = EMPTY_COLOR
            fg = "#657184"
            led_vel = 0

        # [MISTER_ED_SCENE_LABELS_START]
        sc_btn = self.scene_buttons[scene]
        sc_btn.config(bg=bg)
        if hasattr(sc_btn, "_play_id"):
            sc_btn.itemconfig(sc_btn._play_id, fill=fg)
        if hasattr(sc_btn, "_shift_id"):
            shift_on = bool(getattr(self, "shift_held", False))
            # [MISTER_ED_SCENE_V4_START]
            shift_fg = (
                ("#000000" if is_playing else "#ffffff")
                if shift_on
                else ("#1f2937" if is_playing else ("#94a3b8" if has_clip else "#4b5563"))
            )
            # [MISTER_ED_SCENE_V4_END]
            sc_btn.itemconfig(sc_btn._shift_id, fill=shift_fg)
        # [MISTER_ED_SCENE_LABELS_END]
        if getattr(self, "midi_out", None) is not None:
            try:
                self.midi_out.send(
                    mido.Message("note_on", note=SCENE_BUTTON_NOTE_START + scene, velocity=led_vel)
                )
            except Exception:
                pass
# Sélection du pad : méthode isolée appelée par le bouton.
def start_pad_selection(self):
    self.start_pad_recording()

def start_pad_recording(self):
    if sd is None:
        tk.messagebox.showerror(
            "Dépendance manquante",
            "Installe sounddevice avec :\npython -m pip install sounddevice",
            parent=self.root,
        )
        return
    if self.recording or self.recording_countdown or self.recording_armed:
        self.stop_pad_recording()
        return
    self.recording_armed = True
    self.record_button.config(text="Choisis un pad libre...")
    self.status.config(
        text="Clique sur un pad libre pour choisir la destination.",
        fg="#fbbf24",
    )

def stop_pad_recording(self):
    if self.recording_armed:
        self.recording_armed = False
        self.record_button.config(text="⏺ CHOISIR UN PAD")
        self.status.config(text="Sélection du pad annulée.", fg=MUTED)
        return
    if self.recording_countdown:
        self.recording_countdown = False
        self._countdown_waiting_bar = False
        if getattr(self, "_countdown_after_id", None) is not None:
            try:
                self.root.after_cancel(self._countdown_after_id)
            except tk.TclError:
                pass
            self._countdown_after_id = None
        target = self.recording_target
        self.recording_target = None
        if target is not None:
            self.refresh_pad(target[0], target[1])
        self.record_button.config(text="⏺ CHOISIR UN PAD")
        self.status.config(text="Décompte annulé.", fg=MUTED)
        import APCmini_metronome
        APCmini_metronome._stop_clock_if_idle(self)
        return
    if not self.recording:
        return
    self.recording = False
    self._stop_recording_pad_blink()

    try:
        recorded_data = self.audio_engine.stop_recording()
        self._save_pad_recording(recorded_data)
    except Exception as error:
        self.status.config(
            text=f"Erreur pendant l'arrêt de l'enregistrement : {error}",
            fg="#f87171",
        )
    finally:
        self.record_button.config(text="⏺ CHOISIR UN PAD")
        import APCmini_metronome
        APCmini_metronome._stop_clock_if_idle(self)

def _save_pad_recording(self, recorded_data):
    if getattr(self, 'recording_target', None) is not None and recorded_data is not None and len(recorded_data) > 0:
        import APCmini_undo
        APCmini_undo.record_pads_before_change(self, [self.recording_target], label='Enregistrement pad')
    key = self.recording_target
    self.recording_target = None
    if key is None:
        return

    if recorded_data is None or len(recorded_data) == 0:
        self.status.config(
            text="Aucun son reçu de l'entrée audio.", fg="#fbbf24"
        )
        return

    track, scene = key
    self.clips_dir.mkdir(parents=True, exist_ok=True)
    old_path = self.clip_paths.get(key)

    existing_nums = set()
    for p in self.clips_dir.glob("S*+T*_Clip*.wav"):
        m = re.search(r"_Clip\s+(\d+)", p.name, re.IGNORECASE)
        if m:
            existing_nums.add(int(m.group(1)))

    index = 1
    while index in existing_nums:
        index += 1

    samplerate = self.audio_engine.samplerate
    bpm_val = int(self.bpm.get()) if hasattr(self, "bpm") else 120
    beat_dur = self.beat_duration() if hasattr(self, "beat_duration") else (60.0 / max(1, bpm_val))
    duration_sec = len(recorded_data) / float(samplerate)
    num_beats = max(1, round(duration_sec / max(0.01, beat_dur)))
    beat_label = "Beat" if num_beats == 1 else "Beats"

    destination = self.clips_dir / (
        f"S{scene + 1}+T{track + 1}_Clip {index:02d} - {bpm_val} Bpm - {num_beats} {beat_label}.wav"
    )

    try:
        sf.write(
            str(destination),
            recorded_data,
            samplerate,
            subtype="PCM_24",
        )
        if self.active_scene[track] == scene:
            self.stop_track(track)
            self.active_scene[track] = None

        raw_buf = load_audio_buffer(destination, samplerate)
        if not hasattr(self, "raw_sounds"):
            self.raw_sounds = [[None for _ in range(SCENES)] for _ in range(TRACKS)]
        if not hasattr(self, "clip_bpms"):
            self.clip_bpms = {}
        if not hasattr(self, "warped_pads"):
            self.warped_pads = set()

        # Hérite directement du BPM maître exact et laisse Warp sur OFF par défaut
        self.raw_sounds[track][scene] = raw_buf
        self.sounds[track][scene] = raw_buf
        self.clip_paths[key] = destination
        self.clip_bpms[key] = float(bpm_val)
        self.warped_pads.discard(key)
        if hasattr(self, "applied_warp_bpms"):
            self.applied_warp_bpms.pop(key, None)

        if old_path and old_path != destination and old_path.exists():
            try:
                old_path.unlink()
            except OSError:
                pass
        self.refresh_pad(track, scene)
        self.sync_hardware_leds()
        import APCmini_pages
        APCmini_pages.mark_set_dirty(self, True)
        APCmini_pages.refresh_page_buttons(self)

        self.status.config(
            text=f"Enregistrement sauvegardé : {destination.name}",
            fg="#86efac",
        )
        self.launch_clip_now(track, scene)
    except Exception as error:
        self.status.config(
            text=f"Impossible de sauvegarder l'enregistrement : {error}",
            fg="#f87171",
        )

def on_pad_drop(self, event, track, scene):
    import APCmini_undo
    APCmini_undo.record_pads_before_change(self, [(track, scene)], label='Import fichier')
    import APCmini_pages
    APCmini_pages.mark_set_dirty(self, True)
    APCmini_pages.refresh_page_buttons(self)
    paths = self.root.tk.splitlist(event.data)
    if not paths:
        return
    source = Path(paths[0])
    if not source.is_file() or source.suffix.lower() not in AUDIO_SUFFIXES:
        self.status.config(
            text="Dépose un fichier audio .wav, .ogg, .mp3 ou .flac",
            fg="#fbbf24",
        )
        return
    if self.sounds[track][scene] is not None:
        replace = messagebox.askyesno(
            "Remplacer le sample ?",
            f"Le pad S{scene + 1} / T{track + 1} contient déjà un sample.\n"
            "Veux-tu le remplacer ?",
            parent=self.root,
        )
        if not replace:
            return "break"

    self.clips_dir.mkdir(parents=True, exist_ok=True)
    destination = self.clips_dir / (
        f"S{scene + 1}+T{track + 1}_{source.stem}{source.suffix.lower()}"
    )

    try:
        if self.active_scene[track] == scene:
            self.stop_track(track)
            self.active_scene[track] = None

        shutil.copy2(source, destination)
        target_sr = self.audio_engine.samplerate
        raw_buf = load_audio_buffer(destination, target_sr)

        if not hasattr(self, "raw_sounds"):
            self.raw_sounds = [[None for _ in range(SCENES)] for _ in range(TRACKS)]
        if not hasattr(self, "clip_bpms"):
            self.clip_bpms = {}
        if not hasattr(self, "warped_pads"):
            self.warped_pads = set()

        self.raw_sounds[track][scene] = raw_buf
        self.sounds[track][scene] = raw_buf
        self.clip_paths[(track, scene)] = destination
        self.warped_pads.discard((track, scene))
        self.clip_bpms.pop((track, scene), None)

        self.refresh_pad(track, scene)
        self.sync_hardware_leds()
        self.status.config(
            text=f"Clip chargé sur scène {scene + 1}, piste {track + 1}",
            fg="#86efac",
        )
    except Exception as error:
        self.status.config(
            text=f"Impossible de charger le clip : {error}", fg="#f87171"
        )

def _arm_recording_on_pad(self, track, scene):
    # Aligne immédiatement le BPM maître sur celui de la scène cible avant de démarrer le décompte
    target_scene_bpm = max(40, min(240, int(round(get_scene_target_bpm(self, scene)))))
    self._scene_driven_bpm_change = True
    try:
        if hasattr(self, "bpm") and int(round(float(self.bpm.get()))) != target_scene_bpm:
            self.bpm.set(target_scene_bpm)
            if hasattr(self, "on_bpm_changed"):
                self.on_bpm_changed()
    except Exception:
        if hasattr(self, "bpm"):
            self.bpm.set(target_scene_bpm)
    finally:
        self._scene_driven_bpm_change = False

    self.recording_armed = False
    self.recording_target = (track, scene)
    self.recording_page = int(getattr(self, "current_page", 0))

    button = self.pad_buttons.get((track, scene))
    if button is not None:
        self._recording_pad_original_color = button.cget("bg")
        button.configure(bg="#ffffff")

    self.recording_chunks = []
    if hasattr(self, "rec_with_scene") and bool(self.rec_with_scene.get()):
        for _t in range(TRACKS):
            try:
                self.stop_track(_t)
            except Exception:
                pass
        if hasattr(self, "active_scene"):
            self.active_scene = [None] * TRACKS
        if hasattr(self, "pending_scene"):
            self.pending_scene = [None] * TRACKS
        self._metronome_beat = 0
    self.recording_countdown = True
    try:
        bars = max(1, min(8, int(self.countin_bars.get())))
    except (ValueError, tk.TclError):
        bars = 1

    bpb = self.beats_per_bar()
    self._recording_count = bars * bpb

    is_grid_active = getattr(self, "_master_timer_id", None) is not None
    if is_grid_active:
        current_beat = getattr(self, "_metronome_beat", 0)
        self._countdown_waiting_bar = (current_beat % bpb) != 0
    else:
        self._metronome_beat = 0
        self._countdown_waiting_bar = False

    self.record_button.config(text=f"Décompte : {self._recording_count}")
    self.status.config(
        text=(
            f"Enregistrement sur S{scene + 1} / T{track + 1} ({target_scene_bpm} BPM) - "
            f"décompte de {bars} mesure(s) en {self.time_signature.get()}."
        ),
        fg="#fbbf24",
    )

    import APCmini_metronome
    APCmini_metronome._ensure_clock_started(self)

def pad_click(self, track, scene):
    import APCmini_clips

    if APCmini_clips.move_zone_clips(self, track, scene):
        return

    if getattr(self, "_selected_zone", None) is not None:
        _clear_zone_selection(self)

    if getattr(self, "recording_armed", False):
        if self.sounds[track][scene] is None:
            self._arm_recording_on_pad(track, scene)
        else:
            self.status.config(text="Pad occupé : choisis un pad vide.", fg="#fbbf24")
        return

    self.launch_clip(track, scene)

def _pad_key_from_widget(self, widget):
    return next(
        (key for key, btn in self.pad_buttons.items() if btn is widget),
        None,
    )

def _clear_zone_rect(self):
    """Supprime le rectangle de sélection graphique sur la grille."""
    for btn in self.pad_buttons.values():
        btn.delete("zone_outline")

def _highlight_zone(self, key_a, key_b):
    t1, s1 = key_a
    t2, s2 = key_b
    t_min, t_max = min(t1, t2), max(t1, t2)
    s_min, s_max = min(s1, s2), max(s1, s2)

    for (t, s), btn in self.pad_buttons.items():
        btn.delete("zone_outline")
        if t_min <= t <= t_max and s_min <= s <= s_max:
            btn.config(bg="#f97316")
            if hasattr(btn, "_text_id"):
                btn.itemconfig(btn._text_id, fill="#ffffff")

            w = btn.winfo_width() or getattr(btn, "_pad_size", (68, 52))[0]
            h = btn.winfo_height() or getattr(btn, "_pad_size", (68, 52))[1]
            if t == t_min:
                btn.create_line(2, 0, 2, h, fill="#fef08a", width=3, tags="zone_outline")
            if t == t_max:
                btn.create_line(w - 2, 0, w - 2, h, fill="#fef08a", width=3, tags="zone_outline")
            if s == s_min:
                btn.create_line(0, 2, w, 2, fill="#fef08a", width=3, tags="zone_outline")
            if s == s_max:
                btn.create_line(0, h - 2, w, h - 2, fill="#fef08a", width=3, tags="zone_outline")
        else:
            self.refresh_pad(t, s)

def pad_drag_start(self, event):
    """Démarre un déplacement de pad simple ou une sélection rectangulaire MultiPads (Shift + Clic)."""
    self._pad_drag_source = event.widget
    self._pad_drag_start_xy = (event.x_root, event.y_root)
    self._pad_was_dragged = False
    self._zone_select_active = bool(getattr(event, "state", 0) & 0x0001)
    if self._zone_select_active:
        self._pad_did_drag = True
        start_key = _pad_key_from_widget(self, event.widget)
        if start_key is not None:
            _highlight_zone(self, start_key, start_key)

def pad_drag_motion(self, event):
    """Met à jour l'extension du rectangle de sélection MultiPads pendant le glissement."""
    if self._pad_drag_source is None:
        return
    start_x, start_y = self._pad_drag_start_xy
    if abs(event.x_root - start_x) + abs(event.y_root - start_y) >= 8:
        self._pad_was_dragged = True
        self._pad_did_drag = True

    if getattr(self, "_zone_select_active", False):
        self._pad_did_drag = True
        start_key = _pad_key_from_widget(self, self._pad_drag_source)
        target_widget = self.root.winfo_containing(event.x_root, event.y_root)
        end_key = _pad_key_from_widget(self, target_widget)
        if start_key is not None and end_key is not None:
            _highlight_zone(self, start_key, end_key)

def pad_drag_drop(self, event):
    """Termine le glissement : ouvre le menu radial MultiPads (si Shift) ou déplace/échange le pad."""
    source_button = self._pad_drag_source
    if source_button is None:
        return

    is_zone = getattr(self, "_zone_select_active", False)
    self._zone_select_active = False

    target_button = self.root.winfo_containing(event.x_root, event.y_root)
    source_key = _pad_key_from_widget(self, source_button)
    target_key = _pad_key_from_widget(self, target_button)

    if is_zone:
        self._pad_was_dragged = True
        self._pad_did_drag = True
        self._pad_drag_source = None
        if source_key is not None and target_key is not None:
            t_min = min(source_key[0], target_key[0])
            t_max = max(source_key[0], target_key[0])
            s_min = min(source_key[1], target_key[1])
            s_max = max(source_key[1], target_key[1])
            self._selected_zone = (t_min, t_max, s_min, s_max)
            show_zone_menu(self, event, t_min, t_max, s_min, s_max)
        else:
            _clear_zone_selection(self)
        return "break"

    if not self._pad_was_dragged:
        self._pad_drag_source = None
        return

    if source_key is not None and target_key is not None and source_key != target_key:
        self.move_swap_clip(source_key, target_key)
    self._pad_drag_source = None
    return "break"

def _clear_zone_selection(self):
    """Efface le surlignage de zone et réinitialise la sélection active."""
    self._selected_zone = None
    _clear_zone_rect(self)
    for t in range(TRACKS):
        for s in range(SCENES):
            self.refresh_pad(t, s)

def show_zone_menu(self, event, t_min, t_max, s_min, s_max):
    """Ouvre le menu radial d'actions par lot sur la zone MultiPads sélectionnée."""
    previous = getattr(self, "_radial_menu", None)
    if previous:
        try:
            previous.destroy()
        except tk.TclError:
            pass

    menu = tk.Toplevel(self.root)
    self._radial_menu = menu
    menu.overrideredirect(True)
    menu.attributes("-topmost", True)
    menu.geometry(f"+{event.x_root - 120}+{event.y_root - 120}")
    canvas = tk.Canvas(
        menu, width=240, height=240,
        bg="#202938", highlightthickness=0
    )
    canvas.pack()

    import APCmini_clips

    def _finish_and_clear():
        _clear_zone_selection(self)

    options = [
        (
            "Norm.\n(-0.5dB)",
            lambda: (APCmini_clips.normalize_zone_clips(self, t_min, t_max, s_min, s_max), _finish_and_clear()),
            "#059669", "#10b981",
        ),
        (
            "Warp\nON/OFF",
            lambda: (APCmini_clips.toggle_zone_warp(self, t_min, t_max, s_min, s_max), _finish_and_clear()),
            "#0284c7", "#0ea5e9",
        ),
        (
            "Loop /\n1-Shot",
            lambda: (APCmini_clips.toggle_zone_loop_mode(self, t_min, t_max, s_min, s_max), _finish_and_clear()),
            "#6d28d9", "#7c3aed",
        ),
        (
            "Copier\nZone",
            lambda: (APCmini_clips.copy_zone_clips(self, t_min, t_max, s_min, s_max), _finish_and_clear()),
            "#0e7490", "#0891b2",
        ),
        (
            "Déplacer\nZone",
            lambda: (APCmini_clips.start_move_zone_clips(self, t_min, t_max, s_min, s_max), _finish_and_clear()),
            "#c2410c", "#ea580c",
        ),
        (
            "Suppri-\nmer",
            lambda: (self.delete_zone_clips(t_min, t_max, s_min, s_max), _finish_and_clear()),
            "#b91c1c", "#dc2626",
        ),
        (
            "Annuler",
            _finish_and_clear,
            "#4b5563", "#6b7280",
        ),
    ]

    nb_t = t_max - t_min + 1
    nb_s = s_max - s_min + 1
    center_x = 120
    center_y = 124
    radius = 78
    canvas.create_oval(
        center_x - 42, center_y - 42, center_x + 42, center_y + 42,
        fill="#111827", outline="#f97316", width=2,
    )
    canvas.create_text(
        center_x, center_y,
        text=f"ZONE\n{nb_s}L x {nb_t}C",
        fill="#fef08a", font=("Segoe UI", 9, "bold"), justify="center",
    )

    for i, (label, action, base_col, hover_col) in enumerate(options):
        angle = -math.pi / 2 + i * (2 * math.pi / len(options))
        x = center_x + radius * math.cos(angle)
        y = center_y + radius * math.sin(angle)
        tag = f"zopt_{i}"
        oval_id = canvas.create_oval(
            x - 27, y - 27, x + 27, y + 27,
            fill=base_col, outline="#e2e8f0", width=1, tags=(tag,),
        )
        canvas.create_text(
            x, y, text=label, fill="white", font=("Segoe UI", 8, "bold"),
            justify="center", tags=(tag,),
        )

        def run_action(_event, cb=action):
            menu.destroy()
            cb()

        def on_enter(_event, oid=oval_id, col=hover_col):
            canvas.itemconfig(oid, fill=col, width=2, outline="#ffffff")

        def on_leave(_event, oid=oval_id, col=base_col):
            canvas.itemconfig(oid, fill=col, width=1, outline="#e2e8f0")

        canvas.tag_bind(tag, "<Button-1>", run_action)
        canvas.tag_bind(tag, "<Enter>", on_enter)
        canvas.tag_bind(tag, "<Leave>", on_leave)

    def _on_dismiss(_event=None):
        try:
            menu.destroy()
        except tk.TclError:
            pass
        _clear_zone_selection(self)

    menu.bind("<Escape>", _on_dismiss)
    menu.bind("<FocusOut>", _on_dismiss)
    menu.focus_set()

def set_hardware_pad_color(self, track, scene, color):
    if self.midi_out is None:
        return
    pad_note = (SCENES - 1 - scene) * TRACKS + track
    color = color.lstrip("#")
    red, green, blue = (
        int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)
    )
    data = [
        0x47, 0x7F, 0x4F, 0x24, 0x00, 0x08,
        pad_note, pad_note,
        red >> 7, red & 0x7F, green >> 7, green & 0x7F,
        blue >> 7, blue & 0x7F,
    ]
    try:
        self.midi_out.send(mido.Message("sysex", data=data))
    except Exception as error:
        if hasattr(self, "status"):
            self.status.config(
                text=f"Erreur d'envoi MIDI : {error}", fg="#f87171"
            )

def set_hardware_button_led(self, note, enabled):
    if self.midi_out is None:
        return
    try:
        self.midi_out.send(mido.Message(
            "note_on", channel=0, note=note, velocity=1 if enabled else 0
        ))
    except Exception:
        pass

def update_hardware_track_leds(self):
    """Allume les boutons du bas (100-107) et latéraux (112-119) selon le mode."""
    if self.midi_out is None:
        return

    mode = getattr(self, "track_btn_mode", "MUTE")
    soft_key_map = {"STOP": 112, "SOLO": 113, "MUTE": 114, "REC": 115}

    if getattr(self, "shift_held", False):
        selected_note = MODE_BUTTON_NOTES[self.fader_mode]
        for note in MODE_BUTTON_NOTES.values():
            self.set_hardware_button_led(note, note == selected_note)

        active_soft_note = soft_key_map.get(mode)
        for s_note in range(SCENE_BUTTON_NOTE_START, SCENE_BUTTON_NOTE_START + SCENES):
            if s_note in soft_key_map.values():
                self.set_hardware_button_led(s_note, s_note == active_soft_note)
            elif s_note == 116:
                self.set_hardware_button_led(s_note, getattr(self, "metronome_on", False))
            elif s_note == 118:
                q_mode = getattr(self, "quantize_mode", None)
                self.set_hardware_button_led(s_note, bool(q_mode and q_mode.get() == "MESURE"))
            else:
                self.set_hardware_button_led(s_note, False)
        return

    for track in range(TRACKS):
        if mode == "SOLO":
            active = self.track_solo[track]
        elif mode == "STOP":
            active = self.active_scene[track] is not None
        elif mode == "REC":
            active = any(self.sounds[track][s] is None for s in range(SCENES))
        else:
            active = self.track_muted[track]
        self.set_hardware_button_led(100 + track, active)

    for scene in range(SCENES):
        has_clip = any(
            self.sounds[track][scene] is not None for track in range(TRACKS)
        )
        self.set_hardware_button_led(SCENE_BUTTON_NOTE_START + scene, has_clip)

def update_hardware_mode_leds(self):
    self.update_hardware_track_leds()

def sync_hardware_leds(self):
    import APCmini_pages

    if self.midi_out is None:
        return
    for track in range(TRACKS):
        for scene in range(SCENES):
            if self.sounds[track][scene] is None:
                color = "#000000"
            elif APCmini_pages.is_pad_playing_on_current_page(self, track, scene):
                color = PLAYING_COLOR
            else:
                color = TRACK_COLORS[track]
            self.set_hardware_pad_color(track, scene, color)
    for scene in range(SCENES):
        has_clip = any(
            self.sounds[track][scene] is not None for track in range(TRACKS)
        )
        self.set_hardware_button_led(SCENE_BUTTON_NOTE_START + scene, has_clip)
    self.update_hardware_track_leds()

def clear_hardware_leds(self):
    """Éteint tous les pads RGB (0..63) et boutons (100..119) de l'APC Mini MK2."""
    midi_out = getattr(self, "midi_out", None)
    if midi_out is None:
        return
    try:
        for note in range(64):
            midi_out.send(mido.Message("note_on", channel=0, note=note, velocity=0))

        for pad_note in range(64):
            data = [
                0x47, 0x7F, 0x4F, 0x24,
                0x00, 0x08,
                pad_note, pad_note,
                0x00, 0x00, 0x00, 0x00,
                0x00, 0x00,
            ]
            midi_out.send(mido.Message("sysex", data=data))

        for note in list(range(100, 108)) + list(range(112, 120)):
            midi_out.send(mido.Message("note_on", channel=0, note=note, velocity=0))
    except Exception as err:
        print(f"Erreur extinction LEDs APC Mini : {err}")

def show_pad_menu(self, event, track, scene):
    selected_zone = getattr(self, "_selected_zone", None)
    if selected_zone is not None:
        t_min, t_max, s_min, s_max = selected_zone
        if t_min <= track <= t_max and s_min <= scene <= s_max:
            show_zone_menu(self, event, t_min, t_max, s_min, s_max)
            return
        _clear_zone_selection(self)

    previous = getattr(self, "_radial_menu", None)
    if previous:
        try:
            previous.destroy()
        except tk.TclError:
            pass

    menu = tk.Toplevel(self.root)
    self._radial_menu = menu
    menu.overrideredirect(True)
    menu.attributes("-topmost", True)
    menu.geometry(f"+{event.x_root - 120}+{event.y_root - 120}")
    canvas = tk.Canvas(
        menu, width=240, height=240,
        bg="#202938", highlightthickness=0
    )
    canvas.pack()

    from APCmini_clips import show_clip_info
    from APCmini_stems_ai import split_clip_into_4_stems
    from APCmini_vocal_vst import vocal_pad_to_vst3

    has_zone_clip = bool(getattr(self, "_zone_clipboard", None))
    paste_label = "Coller\nZone" if has_zone_clip else "Coller"

    options = [
        ("Infos\nClip", lambda t, s: show_clip_info(self, t, s), "#1d4ed8", "#2563eb"),
        ("Stems\nIA (4)", lambda t, s: split_clip_into_4_stems(self, t, s), "#0f766e", "#0d9488"),
        ("Chant\nVST3", lambda t, s: vocal_pad_to_vst3(self, t, s), "#4338ca", "#6366f1"),
        ("Copier", self.copy_clip, "#0e7490", "#0891b2"),
        (paste_label, self.paste_clip, "#15803d", "#16a34a"),
        ("Loop /\n1-Shot", self.toggle_clip_loop_mode, "#6d28d9", "#7c3aed"),
        ("Renom-\nmer", self.rename_clip, "#b45309", "#d97706"),
        ("Move /\nSwitch", self.choose_move_destination, "#c2410c", "#ea580c"),
        ("Suppri-\nmer", self.delete_clip, "#b91c1c", "#dc2626"),
    ]

    center_x = center_y = 120
    radius = 82
    canvas.create_oval(
        78, 78, 162, 162, fill="#111827", outline="#64748b", width=2
    )
    canvas.create_text(
        center_x, center_y, text=f"S{scene + 1}\nT{track + 1}",
        fill="white", font=("Segoe UI", 10, "bold"), justify="center",
    )
    for i, (label, action, base_col, hover_col) in enumerate(options):
        angle = -math.pi / 2 + i * (2 * math.pi / len(options))
        x = center_x + radius * math.cos(angle)
        y = center_y + radius * math.sin(angle)
        tag = f"option_{i}"
        oval_id = canvas.create_oval(
            x - 28, y - 28, x + 28, y + 28,
            fill=base_col, outline="#e2e8f0", width=1, tags=(tag,),
        )
        canvas.create_text(
            x, y, text=label, fill="white", font=("Segoe UI", 8, "bold"),
            justify="center", tags=(tag,),
        )

        def run_action(_event, callback=action):
            menu.destroy()
            if callback is not None:
                callback(track, scene)

        def on_enter(_event, oid=oval_id, col=hover_col):
            canvas.itemconfig(oid, fill=col, width=2, outline="#ffffff")

        def on_leave(_event, oid=oval_id, col=base_col):
            canvas.itemconfig(oid, fill=col, width=1, outline="#e2e8f0")

        canvas.tag_bind(tag, "<Button-1>", run_action)
        canvas.tag_bind(tag, "<Enter>", on_enter)
        canvas.tag_bind(tag, "<Leave>", on_leave)

    menu.bind("<Escape>", lambda _event: menu.destroy())
    menu.bind("<FocusOut>", lambda _event: menu.destroy())
    menu.focus_set()

def ensure_scene_bpms(app, page_idx=None):
    """Garantit une liste scene_bpms (initialisee au BPM maitre courant) sur la page."""
    import APCmini_pages
    APCmini_pages.ensure_pages_initialized(app)
    p_idx = int(getattr(app, "current_page", 0)) if page_idx is None else int(page_idx)
    bank = app.page_banks[p_idx]
    try:
        default_bpm = max(40, min(240, int(round(float(app.bpm.get())))))
    except Exception:
        default_bpm = 120
    bpms = bank.get("scene_bpms")
    if not isinstance(bpms, list) or len(bpms) != SCENES:
        bpms = [default_bpm] * SCENES
        bank["scene_bpms"] = bpms
    return bpms

def sync_scene_bpm_widgets(app):
    """Rafraichit les 8 Spinbox BPM de scene pour la page active."""
    bpm_vars = getattr(app, "scene_bpm_vars", None)
    if not bpm_vars or len(bpm_vars) < SCENES:
        return
    bpms = ensure_scene_bpms(app)
    app._syncing_scene_bpm_ui = True
    try:
        for s_idx in range(SCENES):
            bpm_vars[s_idx].set(str(int(round(float(bpms[s_idx])))))
    finally:
        app._syncing_scene_bpm_ui = False

def _on_scene_bpm_edited(app, scene_idx: int):
    if getattr(app, "_syncing_scene_bpm_ui", False):
        return
    bpm_vars = getattr(app, "scene_bpm_vars", None)
    if not bpm_vars or scene_idx >= len(bpm_vars):
        return
    raw = str(bpm_vars[scene_idx].get()).strip()
    if not raw:
        return
    try:
        val = max(40, min(240, int(round(float(raw.replace(",", "."))))))
    except ValueError:
        return
    bpms = ensure_scene_bpms(app)
    if bpms[scene_idx] == val:
        return
    bpms[scene_idx] = val
    for t_idx in range(TRACKS):
        refresh_pad(app, t_idx, scene_idx)
    try:
        import APCmini_clips
        APCmini_clips.update_warp_buttons_state(app)
    except Exception:
        pass

def get_scene_target_bpm(app, scene_idx: int, page_idx=None) -> float:
    """Retourne le BPM cible propre a la scene (page_idx, scene_idx), sinon le BPM maitre."""
    try:
        bpms = ensure_scene_bpms(app, page_idx)
        if 0 <= int(scene_idx) < len(bpms) and bpms[int(scene_idx)] is not None:
            return float(max(40, min(240, int(round(float(bpms[int(scene_idx)]))))))
    except Exception:
        pass
    try:
        return float(app.bpm.get())
    except Exception:
        return 120.0
