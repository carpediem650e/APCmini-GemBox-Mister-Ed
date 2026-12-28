# ==============================================================================
# Programme          : APCmini_midi.py
# Chef de Projet     : Mister Ed'
# Assistant en chef  : Gemini
# Rôle               : Couche MIDI bidirectionnelle APC mini MK2 (Shift+S8/T1
#                      AUTO ON/OFF, Shift+Master Fader -> Métronome, REC ARM
#                      direct sur pad libre, MIDI Clock Out 24 PPQN).
# ==============================================================================

import time
from tkinter import messagebox
import mido
import mido.backends.rtmidi  # Import explicite indispensable pour PyInstaller !
import rtmidi  # Force PyInstaller à embarquer la DLL rtmidi

mido.set_backend("mido.backends.rtmidi")

import APCmini_presets
from APCmini_config import (
    APC_HINT,
    MASTER_FADER_CC,
    MODE_BUTTON_NOTES,
    MUTED,
    SCENE_BUTTON_NOTE_START,
    SCENES,
    SHIFT_NOTE,
    TRACK_FADER_CC_START,
    TRACKS,
)

def _pick_best_port(matches):
    """Privilégie le port principal APC mini MK2 plutôt que MIDIIN2/MIDIOUT2."""
    primary = [
        m
        for m in matches
        if "midiin2" not in m.lower() and "midiout2" not in m.lower()
    ]
    return primary[0] if primary else matches[0]

def _init_apc_mk2_sysex(midi_out, midi_in=None):
    """Réveille proprement l'APC mini MK2 en mode Ableton/Live (double handshake + purge)."""
    sysex_intro = mido.Message(
        "sysex",
        data=[0x47, 0x7F, 0x4F, 0x60, 0x00, 0x04, 0x01, 0x00, 0x00, 0x00],
    )
    time.sleep(0.12)
    for _ in range(2):
        try:
            midi_out.send(sysex_intro)
        except Exception:
            pass
        time.sleep(0.08)
    if midi_in is not None:
        try:
            for _msg in midi_in.iter_pending():
                pass
        except Exception:
            pass

def connect_midi(self, warn_if_missing=True):
    while True:
        try:
            input_ports = mido.get_input_names()
            output_ports = mido.get_output_names()
        except Exception as error:
            self.status.config(
                text=f"Impossible de détecter les ports MIDI : {error}",
                fg="#fbbf24",
            )
            return False

        input_matches = [
            name for name in input_ports if APC_HINT.lower() in name.lower()
        ]
        output_matches = [
            name for name in output_ports if APC_HINT.lower() in name.lower()
        ]

        messages = []
        in_ok = False
        out_ok = False

        if input_matches:
            best_in = _pick_best_port(input_matches)
            old_in = getattr(self, "midi_in", None)
            if old_in is not None:
                try:
                    old_in.close()
                except Exception:
                    pass
            self.midi_in = None
            try:
                self.midi_in = mido.open_input(best_in)
                messages.append(f"Entrée : {best_in}")
                in_ok = True
            except Exception as error:
                messages.append(f"Entrée MIDI bloquée : {error}")
        else:
            messages.append("Entrée APC non détectée")

        if output_matches:
            best_out = _pick_best_port(output_matches)
            old_out = getattr(self, "midi_out", None)
            if old_out is not None:
                try:
                    old_out.close()
                except Exception:
                    pass
            self.midi_out = None
            try:
                time.sleep(0.06)
                self.midi_out = mido.open_output(best_out)
                _init_apc_mk2_sysex(
                    self.midi_out, getattr(self, "midi_in", None)
                )
                messages.append(f"Sortie : {best_out}")
                out_ok = True
            except Exception as error:
                messages.append(f"Sortie MIDI bloquée : {error}")
        else:
            messages.append("Sortie APC non détectée")

        if in_ok and out_ok:
            self.status.config(text=" | ".join(messages), fg="#86efac")
            return True

        if not warn_if_missing:
            self.status.config(text=" | ".join(messages), fg="#fbbf24")
            return False

        retry = messagebox.askretrycancel(
            "APC mini MK2 non connecté",
            "Le contrôleur AKAI APC mini MK2 n'a pas pu être ouvert :\n\n"
            + "\n".join(f"• {m}" for m in messages)
            + "\n\nVérifiez que l'appareil est branché en USB et qu'aucun "
            "DAW (Ableton, etc.) ne verrouille le port MIDI.\n\n"
            "• Réessayer : relancer la détection\n"
            "• Annuler : continuer uniquement à la souris",
            parent=self.root,
        )
        if not retry:
            self.status.config(
                text="Mode souris uniquement (APC mini MK2 non connecté)",
                fg="#fbbf24",
            )
            return False

def _register_shift_solo_tap(self):
    """Ne modifie le BPM via le bouton SHIFT seul qu'à partir de 4 frappes consécutives."""
    import APCmini_metronome

    now = time.perf_counter()
    taps = getattr(self, "_shift_solo_taps", [])
    if taps and (now - taps[-1]) > 2.5:
        taps = []
    taps.append(now)
    if len(taps) > 8:
        taps = taps[-8:]
    self._shift_solo_taps = taps
    if len(taps) < 4:
        if hasattr(self, "status"):
            self.status.config(
                text=f"SHIFT Tap : frappe {len(taps)}/4 (tempo inchangé)",
                fg="#fbbf24",
            )
        return
    self._tap_times = list(taps[:-1])
    APCmini_metronome.tap_tempo(self)

def handle_midi(self, message):
    # Ignorer les messages si le contrôleur est en mode Note/Drum (canaux != 0)
    # ou si l'écoute MIDI est mise en pause manuellement.
    if getattr(self, "midi_paused", False):
        return
    if getattr(message, "channel", 0) != 0:
        return

    # Gestion de Shift (122) : sert de modificateur ET déclenche TAP Tempo si pressé seul
    if message.type == "note_off" and message.note == SHIFT_NOTE:
        self.shift_held = False
        self.update_hardware_track_leds()
        # [MISTER_ED_SCENE_LABELS_START]
        from APCmini_pads import refresh_scene_buttons
        refresh_scene_buttons(self)
        # [MISTER_ED_SCENE_LABELS_END]
        if not getattr(self, "_shift_combo_used", False):
            _register_shift_solo_tap(self)
        return

    if message.type == "note_on" and message.note == SHIFT_NOTE:
        is_pressed = message.velocity > 0
        self.shift_held = is_pressed
        # [MISTER_ED_SCENE_LABELS_START]
        from APCmini_pads import refresh_scene_buttons
        refresh_scene_buttons(self)
        # [MISTER_ED_SCENE_LABELS_END]
        if is_pressed:
            self._shift_combo_used = False
        else:
            if not getattr(self, "_shift_combo_used", False):
                _register_shift_solo_tap(self)
        self.update_hardware_track_leds()
        return

    # Si un autre bouton ou fader est actionné pendant que Shift est maintenu, annule le Tap Tempo seul
    if getattr(self, "shift_held", False):
        if (
            message.type == "note_on" and message.velocity > 0
        ) or message.type == "control_change":
            self._shift_combo_used = True
            self._shift_solo_taps = []

    if message.type == "note_on" and message.velocity > 0:
        note = message.note

        # Grille principale 8x8 (Notes 0 à 63)
        if 0 <= note <= 63:
            if getattr(self, "shift_held", False):
                # Shift + Pad 1..4 rangée haute (56..59) -> Pages A..D
                if note in (56, 57, 58, 59):
                    import APCmini_pages

                    APCmini_pages.switch_page(self, note - 56)
                    return
                # Shift + Pad S8, T1 (note 0) -> Interrupteur AUTO : ON/OFF Follow Actions
                if note == 0:
                    import APCmini_pads

                    APCmini_pads.toggle_scene_follow_master(self)
                    return
                # Shift + Pad S8, T8 (note 7) -> Interrupteur Go ON/OFF (REC + Scene)
                if note == 7:
                    if hasattr(self, "rec_with_scene"):
                        new_val = not bool(self.rec_with_scene.get())
                        self.rec_with_scene.set(new_val)
                        if hasattr(self, "status"):
                            self.status.config(
                                text="Go ON : la sc\u00e8ne partira avec l'enregistrement." if new_val else "Go OFF : enregistrement seul sans lancer la sc\u00e8ne.",
                                fg="#4ade80" if new_val else "#cbd5e1",
                            )
                    return
                    return

            track = note % TRACKS
            scene = SCENES - 1 - (note // TRACKS)

            is_rec_mode = getattr(
                self, "recording_armed", False
            ) or (getattr(self, "track_btn_mode", "MUTE") == "REC")

            if is_rec_mode:
                if (
                    getattr(self, "recording", False)
                    or getattr(self, "recording_countdown", False)
                ):
                    self.stop_pad_recording()
                    return
                if self.sounds[track][scene] is None:
                    self._arm_recording_on_pad(track, scene)
                    return
                elif getattr(self, "recording_armed", False):
                    self.status.config(
                        text="Pad occupé : choisis un pad vide.", fg="#fbbf24"
                    )
                    return

            self.launch_clip(track, scene)
            return

        # Boutons du bas 100..107
        if 100 <= note < 100 + TRACKS:
            if self.shift_held:
                if note == 104:  # Shift + Bouton 5 (Up) -> Preset précédent
                    APCmini_presets.step_mix_preset(self, -1)
                    return
                if note == 105:  # Shift + Bouton 6 (Down) -> Preset suivant
                    APCmini_presets.step_mix_preset(self, 1)
                    return
                if note == 106:  # Shift + Bouton 7 (Left) -> Scène précédente
                    self.set_fader_mode("LEFT")
                    return
                if note == 107:  # Shift + Bouton 8 (Right) -> Scène suivante
                    self.set_fader_mode("RIGHT")
                    return
                for mode, mode_note in MODE_BUTTON_NOTES.items():
                    if note == mode_note:
                        self.set_fader_mode(mode)
                        return
                return

            track = note - 100
            btn_mode = getattr(self, "track_btn_mode", "MUTE")
            if btn_mode == "STOP":
                scene = self.active_scene[track]
                self.stop_track(track)
                self.active_scene[track] = None
                if scene is not None:
                    self.refresh_pad(track, scene)
            elif btn_mode == "SOLO":
                self.toggle_track_solo(track)
            elif btn_mode == "REC":
                free_scene = next(
                    (
                        s
                        for s in range(SCENES)
                        if self.sounds[track][s] is None
                    ),
                    None,
                )
                if free_scene is not None:
                    self._arm_recording_on_pad(track, free_scene)
                else:
                    self.status.config(
                        text=f"Piste {track + 1} pleine !", fg="#fbbf24"
                    )
            else:
                self.toggle_track_mute(track)
            return

        # Boutons latéraux 112..119 (Scènes + Soft Keys avec Shift)
        if SCENE_BUTTON_NOTE_START <= note < SCENE_BUTTON_NOTE_START + SCENES:
            idx = note - SCENE_BUTTON_NOTE_START
            if self.shift_held:
                if idx == 0:  # 112 : Clip Stop
                    self.set_apc_button_mode("STOP")
                elif idx == 1:  # 113 : Solo
                    self.set_apc_button_mode("SOLO")
                elif idx == 2:  # 114 : Mute
                    self.set_apc_button_mode("MUTE")
                elif idx == 3:  # 115 : Rec Arm
                    self.set_apc_button_mode("REC")
                elif idx == 4:  # 116 : Start/Stop Métronome
                    self.toggle_metronome()
                # [MISTER_ED_RESSOURCES_START]
                elif idx == 5:  # 117 : Shift + Note -> Dossier Ressources
                    import APCmini_clips
                    APCmini_clips.open_resources_folder(self)
                # [MISTER_ED_RESSOURCES_END]
                # [MISTER_ED_SCENE_LABELS_START]
                elif idx == 6:  # 118 : Shift + Clips -> Dossier Clips des pads
                    import APCmini_clips
                    APCmini_clips.open_clips_folder(self)
                # [MISTER_ED_SCENE_LABELS_END]
                elif idx == 7:  # 119 : Stop All Clips
                    self.stop_all_quantized()
                return

            self.launch_scene(idx)
            return

    if message.type == "control_change":
        if (
            TRACK_FADER_CC_START
            <= message.control
            < TRACK_FADER_CC_START + TRACKS
        ):
            track = message.control - TRACK_FADER_CC_START
            self.handle_hardware_fader(track, message.value)
        elif message.control == MASTER_FADER_CC:
            # Shift + Fader Master -> Contrôle le volume du métronome (0..150)
            if getattr(self, "shift_held", False):
                metro_val = int(round((message.value / 127.0) * 150))
                if hasattr(self, "metro_volume"):
                    self.metro_volume.set(metro_val)
                if hasattr(self, "set_metronome_volume"):
                    self.set_metronome_volume(metro_val)
                if hasattr(self, "status"):
                    self.status.config(
                        text=f"Volume Métronome : {metro_val}%",
                        fg="#38bdf8",
                    )
            else:
                if hasattr(self, "master_scale"):
                    self.master_scale.set(message.value)
                self.set_master_volume(message.value)

def poll_midi(self):
    if self.midi_in is not None:
        for message in self.midi_in.iter_pending():
            self.handle_midi(message)
    self.root.after(10, self.poll_midi)

# --- MIDI CLOCK OUT (24 PPQN) ---

def get_midi_clock_output_names():
    """Liste les ports de sortie MIDI disponibles pour l'envoi de la MIDI Clock."""
    if mido is None:
        return ["Désactivé"]
    try:
        names = [n for n in mido.get_output_names() if "APC mini" not in n]
    except Exception:
        names = []
    return ["Désactivé"] + names

def set_midi_clock_port(self, port_name):
    """Ouvre ou ferme le port de sortie dédié à la MIDI Clock."""
    old_port = getattr(self, "_midi_clock_out_port", None)
    if old_port is not None:
        try:
            old_port.send(mido.Message("stop"))
            old_port.close()
        except Exception:
            pass
    self._midi_clock_out_port = None
    self.midi_clock_port_name = port_name
    if not port_name or port_name == "Désactivé" or mido is None:
        if hasattr(self, "status"):
            self.status.config(text="MIDI Clock Out : Désactivé", fg=MUTED)
        return

    try:
        self._midi_clock_out_port = mido.open_output(port_name)
        if hasattr(self, "status"):
            self.status.config(
                text=f"MIDI Clock Out actif : {port_name}", fg="#86efac"
            )
        if getattr(self, "clock_running", False):
            send_midi_clock_start(self)
    except Exception as err:
        self._midi_clock_out_port = None
        if hasattr(self, "status"):
            self.status.config(
                text=f"Erreur MIDI Clock ({port_name}) : {err}", fg="#f87171"
            )

def send_midi_clock_start(self):
    """Envoie Start (0xFA) et démarre la boucle 24 PPQN."""
    port = getattr(self, "_midi_clock_out_port", None)
    if port is None or mido is None:
        return
    try:
        port.send(mido.Message("start"))
    except Exception:
        return
    self._midi_clock_running = True
    self._midi_clock_next_time = time.perf_counter()
    _midi_clock_tick(self)

def send_midi_clock_stop(self):
    """Arrête les pulses et envoie Stop (0xFC)."""
    self._midi_clock_running = False
    after_id = getattr(self, "_midi_clock_after_id", None)
    if after_id is not None:
        try:
            self.root.after_cancel(after_id)
        except Exception:
            pass
    self._midi_clock_after_id = None

    port = getattr(self, "_midi_clock_out_port", None)
    if port is not None and mido is not None:
        try:
            port.send(mido.Message("stop"))
        except Exception:
            pass

def _midi_clock_tick(self):
    """Envoie 24 pulses MIDI Clock par noire avec rattrapage de dérive."""
    if not getattr(self, "_midi_clock_running", False):
        return
    port = getattr(self, "_midi_clock_out_port", None)
    if port is None or mido is None:
        self._midi_clock_running = False
        return

    now = time.perf_counter()
    pulse_sec = self.beat_duration() / 24.0
    if (
        getattr(self, "_midi_clock_next_time", None) is None
        or (now - self._midi_clock_next_time) > 0.25
    ):
        self._midi_clock_next_time = now

    try:
        port.send(mido.Message("clock"))
    except Exception:
        self._midi_clock_running = False
        return

    self._midi_clock_next_time += pulse_sec
    delay_ms = max(
        1, int((self._midi_clock_next_time - time.perf_counter()) * 1000)
    )
    self._midi_clock_after_id = self.root.after(
        delay_ms, lambda: _midi_clock_tick(self)
    )
