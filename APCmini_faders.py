# APCmin_faders.py

import tkinter as tk
import tkinterdnd2 as TkinterDnD

from pathlib import Path
import json

from APCmini_config import (
    TRACKS, TRACK_COLORS, 
    TEXT, PANEL, MODES, MODE_LABELS,
    DEFAULT_FADER_VALUE,
)

def handle_faders(self, channel, value):
    # Accès aux attributs de APCInterface via interface
    self.fader_values[channel] = value
    self.fader_mode = "VOLUME"
    self._updating_faders = False
    self.fader_scales = []    

def build_faders(self, body):
    self.fader_panel = self.pad_panel
    self.mode_bar = tk.Frame(self.fader_panel, bg=PANEL)
    self.mode_bar.grid(row=10, column=1, columnspan=8, pady=(2, 2))
    for mode in MODES:
        button = tk.Button(
            self.mode_bar, text=MODE_LABELS[mode],
            command=lambda m=mode: self.set_fader_mode(m),
            relief="raised", padx=12, pady=2, bd=2, cursor="hand2",
            justify="center",
            font=("Segoe UI", 10, "bold"), bg="#374151", fg=TEXT,
            activebackground="#4b5563", activeforeground=TEXT,
        )
        button.pack(side="left", padx=4)
        self.mode_buttons[mode] = button

    for track in range(TRACKS):
        tk.Label(
            self.fader_panel, text=f"- T {track + 1}", bg=PANEL,
            fg=TRACK_COLORS[track], font=("Segoe UI", 13, "bold"),
        ).grid(row=11, column=track + 1, padx=3)
    tk.Label(
        self.fader_panel, text="MASTER", bg=PANEL, fg=TEXT,
        font=("Segoe UI", 12, "bold"),
    ).grid(row=11, column=9, padx=4)

    self._updating_faders = True
    for track in range(TRACKS):
        scale = tk.Scale(
            self.fader_panel, from_=127, to=0, orient=tk.VERTICAL,
            length=85, width=40, showvalue=True, resolution=1,
            bg=PANEL, fg=TEXT, troughcolor="#374151",
            highlightthickness=0, activebackground=TRACK_COLORS[track],
            command=lambda value, t=track:
                self.on_fader_change(t, value),
        )
        scale.set(DEFAULT_FADER_VALUE)
        scale.grid(row=12, column=track + 1, padx=2)
        self.fader_scales.append(scale)
    self.master_scale = tk.Scale(
        self.fader_panel, from_=127, to=0, orient=tk.VERTICAL, length=85,
        width=45, showvalue=True, resolution=1, bg=PANEL, fg=TEXT,
        troughcolor="#374151", highlightthickness=0,
        activebackground="#ffffff", command=self.set_master_volume,
    )
    self.master_scale.set(80)
    self.master_scale.grid(row=12, column=9, padx=2)
    self._updating_faders = False
    update_mode_button_styles(self)
    self.sync_faders_to_mode()

def _current_fader_midi_target(self, track):
    """Retourne la valeur MIDI (0..127) correspondant au réglage actuel de la piste."""
    if self.fader_mode == "VOLUME":
        val = round(self.track_volume[track] * 127)
    elif self.fader_mode == "PAN":
        val = round((self.track_pan[track] + 1.0) * 63.5)
    elif self.fader_mode == "SEND":
        val = round(self.track_send[track] * 127)
    else:
        val = round((self.track_delay_ms[track] - 40) / 460 * 127)
    return max(0, min(127, val))

def step_scene(self, delta):
    """Lance la scène non-vide précédente (-1) ou suivante (+1) sans jamais rester bloqué."""
    from APCmini_config import SCENES, TRACKS

    # Repère toutes les scènes qui contiennent au moins un clip
    populated = [
        s for s in range(SCENES)
        if any(self.sounds[t][s] is not None for t in range(TRACKS))
    ]
    if not populated:
        if hasattr(self, "status"):
            self.status.config(text="Aucune scène avec des clips à enchaîner.", fg="#fbbf24")
        return

    active_scenes = [s for s in getattr(self, "active_scene", []) if s is not None]
    pending_scenes = [s for s in getattr(self, "pending_scene", []) if s is not None]
    last_scene = getattr(self, "_last_launched_scene", None)

    # 1. Si une scène est déjà en attente de quantification (sablier), on part d'elle
    if pending_scenes:
        current_scene = pending_scenes[0]
    # 2. Sinon, si la dernière scène lancée joue encore sur au moins une piste, on part d'elle
    elif last_scene is not None and last_scene in active_scenes:
        current_scene = last_scene
    # 3. Sinon, on prend la scène active la plus fréquente (ou la dernière mémorisée)
    elif active_scenes:
        current_scene = max(set(active_scenes), key=active_scenes.count)
    else:
        current_scene = last_scene

    if current_scene in populated:
        idx = populated.index(current_scene)
        target_scene = populated[(idx + delta) % len(populated)]
    else:
        target_scene = populated[0] if delta > 0 else populated[-1]

    self._last_launched_scene = target_scene
    if hasattr(self, "launch_scene"):
        self.launch_scene(target_scene)
    if hasattr(self, "status"):
        self.status.config(
            text=f"Enchaînement vers la Scène {target_scene + 1}",
            fg="#86efac",
        )


def set_fader_mode(self, mode):
    if mode in ("UP", "DOWN"):
        btn = self.mode_buttons.get(mode)
        if btn is not None:
            btn.config(bg="#2563eb", fg="#ffffff", relief="sunken")
            self.root.after(150, lambda: update_mode_button_styles(self))
        import APCmini_presets
        APCmini_presets.step_mix_preset(self, -1 if mode == "UP" else 1)
        return

    if mode in ("LEFT", "RIGHT"):
        btn = self.mode_buttons.get(mode)
        if btn is not None:
            btn.config(bg="#16a34a", fg="#ffffff", relief="sunken")
            self.root.after(150, lambda: update_mode_button_styles(self))
        step_scene(self, -1 if mode == "LEFT" else 1)
        return

    if mode not in MODES:
        return
    self.fader_mode = mode
    # Active le verrouillage Soft Takeover sur les 8 faders physiques
    self._fader_picked_up = [False] * TRACKS
    update_mode_button_styles(self)
    self.sync_faders_to_mode()
    self.update_hardware_mode_leds()
    if hasattr(self, "status"):
        descriptions = {
            "VOLUME": "Volume par piste",
            "PAN": "Panoramique gauche / droite",
            "SEND": "Delay (Send) — niveau d’écho",
            "DEVICE": "Reverb (Device) — paramètre d’effet",
        }
        description = descriptions.get(mode, MODE_LABELS[mode].replace("\n", " "))
        self.status.config(
            text=f"Mode faders : {description} (rattrapage doux actif)",
            fg="#86efac",
        )


def sync_faders_to_mode(self):
    if not self.fader_scales:
        return
    self._updating_faders = True
    try:
        for track, scale in enumerate(self.fader_scales):
            scale.set(_current_fader_midi_target(self, track))
    finally:
        self._updating_faders = False


def handle_hardware_fader(self, track, raw_value):
    """Gère le rattrapage doux (Soft Takeover) des faders physiques MIDI."""
    raw_value = max(0, min(127, int(raw_value)))
    picked_up = getattr(self, "_fader_picked_up", None)
    if picked_up is None:
        self._fader_picked_up = [True] * TRACKS
        picked_up = self._fader_picked_up

    target = _current_fader_midi_target(self, track)

    if not picked_up[track]:
        # Tolérance de ±3 pas MIDI pour accrocher en douceur
        if abs(raw_value - target) <= 3:
            picked_up[track] = True
        else:
            direction = "monter" if raw_value < target else "descendre"
            if hasattr(self, "status"):
                self.status.config(
                    text=f"Rattrapage T{track + 1} : {direction} vers {target} (fader à {raw_value})",
                    fg="#fbbf24",
                )
            return

    if track < len(self.fader_scales):
        self.fader_scales[track].set(raw_value)
    self.on_fader_change(track, raw_value)

def on_fader_change(self, track, value):
    if self._updating_faders:
        return
    raw_value = max(0, min(127, int(float(value))))
    if self.fader_mode == "VOLUME":
        self.set_track_volume(track, raw_value / 127.0)
    elif self.fader_mode == "PAN":
        self.set_track_pan(track, (raw_value - 63.5) / 63.5)
    elif self.fader_mode == "SEND":
        self.set_track_send(track, raw_value / 127.0)
    elif self.fader_mode == "DEVICE":
        import APCmini_tracks
        APCmini_tracks.set_track_reverb(self, track, raw_value / 127.0)

def set_track_volume(self, track, volume):
    self.track_volume[track] = max(0.0, min(1.0, volume))
    self.update_track_output(track)

def set_master_volume(self, value):
    self.master_volume = max(0.0, min(1.0, int(float(value)) / 127.0))
    self.update_all_volumes()

def update_mode_button_styles(self):
    """Met à jour le style visuel (couleur et relief) des boutons de mode fader."""
    if not hasattr(self, "mode_buttons"):
        return
    active_mode = getattr(self, "fader_mode", "VOLUME")
    for mode, btn in self.mode_buttons.items():
        if mode == active_mode:
            btn.config(
                bg="#16a34a",
                fg="#ffffff",
                relief="sunken",
                bd=2,
            )
        else:
            btn.config(
                bg="#374151",
                fg="#ffffff",
                relief="raised",
                bd=2,
            )

def build_faders(self, body):
    self.fader_panel = self.pad_panel

    # Bloc Master Mix placé dans la colonne de gauche (column=0) juste sous APC: MUTE (row=9)
    import APCmini_clips
    import APCmini_metronome

    mix_box = tk.Frame(self.fader_panel, bg=PANEL)
    mix_box.grid(row=10, column=0, rowspan=3, padx=3, pady=4, sticky="n")

    self.mix_rec_btn = tk.Button(
        mix_box,
        text="⏺ REC MIX",
        command=lambda: APCmini_clips.toggle_master_mix_recording(self),
        bg="#1f2937",
        fg="#f87171",
        activebackground="#dc2626",
        activeforeground="#ffffff",
        font=("Segoe UI", 9, "bold"),
        width=10,
        pady=4,
        relief="raised",
        bd=2,
        cursor="hand2",
    )
    self.mix_rec_btn.pack(pady=(2, 6))

    tk.Button(
        mix_box,
        text="📂 MIXES",
        command=lambda: APCmini_clips.open_master_mixes_folder(self),
        bg="#374151",
        fg="#93c5fd",
        activebackground="#4b5563",
        activeforeground="#ffffff",
        font=("Segoe UI", 9, "bold"),
        width=10,
        pady=4,
        relief="raised",
        bd=2,
        cursor="hand2",
    ).pack()

    # Barre des 8 boutons de mode parfaitement centrée et alignée sur les 8 colonnes T 1..T 8
    self.mode_bar = tk.Frame(self.fader_panel, bg=PANEL)
    self.mode_bar.grid(row=10, column=1, columnspan=8, sticky="ew", pady=(2, 2))
    for col_idx in range(TRACKS):
        self.mode_bar.columnconfigure(col_idx, weight=1, uniform="mode_cols")

    for idx, mode in enumerate(MODES):
        button = tk.Button(
            self.mode_bar, text=MODE_LABELS[mode],
            command=lambda m=mode: self.set_fader_mode(m),
            relief="raised", padx=4, pady=1, bd=2, cursor="hand2",
            font=("Segoe UI", 9, "bold"), bg="#374151", fg="#ffffff",
            activebackground="#4b5563", activeforeground="#ffffff",
        )
        button.grid(row=0, column=idx, sticky="ew", padx=3)
        self.mode_buttons[mode] = button

    # Bouton TAP Tempo placé dans la colonne de droite (column=9) juste sous ■ STOP Q (row=9)
    self.tap_btn = tk.Button(
        self.fader_panel,
        text="TAP",
        command=lambda: APCmini_metronome.tap_tempo(self),
        bg="#1f2937",
        fg="#38bdf8",
        activebackground="#0284c7",
        activeforeground="#ffffff",
        font=("Segoe UI", 9, "bold"),
        width=8,
        pady=1,
        relief="raised",
        bd=2,
        cursor="hand2",
    )
    self.tap_btn.grid(row=10, column=9, padx=3, pady=(2, 2))

    for track in range(TRACKS):
        tk.Label(
            self.fader_panel, text=f"- T {track + 1}", bg=PANEL,
            fg=TRACK_COLORS[track], font=("Segoe UI", 13, "bold"),
        ).grid(row=11, column=track + 1, padx=3)
    tk.Label(
        self.fader_panel, text="MASTER", bg=PANEL, fg=TEXT,
        font=("Segoe UI", 12, "bold"),
    ).grid(row=11, column=9, padx=4)

    self._updating_faders = True
    for track in range(TRACKS):
        scale = tk.Scale(
            self.fader_panel, from_=127, to=0, orient=tk.VERTICAL,
            length=85, width=40, showvalue=True, resolution=1,
            bg=PANEL, fg=TEXT, troughcolor="#374151",
            highlightthickness=0, activebackground=TRACK_COLORS[track],
            command=lambda value, t=track:
                self.on_fader_change(t, value),
        )
        scale.set(DEFAULT_FADER_VALUE)
        scale.grid(row=12, column=track + 1, padx=2)
        self.fader_scales.append(scale)
    self.master_scale = tk.Scale(
        self.fader_panel, from_=127, to=0, orient=tk.VERTICAL, length=85,
        width=45, showvalue=True, resolution=1, bg=PANEL, fg=TEXT,
        troughcolor="#374151", highlightthickness=0,
        activebackground="#ffffff", command=self.set_master_volume,
    )
    self.master_scale.set(80)
    self.master_scale.grid(row=12, column=9, padx=2)
    self._updating_faders = False
    update_mode_button_styles(self)
    self.sync_faders_to_mode()
