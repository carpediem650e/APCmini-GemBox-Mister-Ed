from tempo_clock_link import launch_guit_amp

def _open_guit_amp_mister_ed(app=None):
    if app is not None:
        try:
            import APCmini_metronome
            from tempo_clock_link import trigger_bpm_sync_from_button
            cur_bpm = float(app.bpm.get()) if hasattr(app, "bpm") else 120.0
            cur_sig = str(app.time_signature.get()) if hasattr(app, "time_signature") else "4/4"
            trigger_bpm_sync_from_button(cur_bpm, cur_sig, bool(getattr(app, "clock_running", False)))
        except Exception:
            pass
    exe = Path(r"L:\PYTHON Development\Guit'Amp Mister Ed\dist\Guit'Amp Mister Ed\Guit'Amp Mister Ed.exe")
    py_file = Path(r"L:\PYTHON Development\Guit'Amp Mister Ed\guit_amp_mister_ed.py")
    target = exe if exe.is_file() else py_file
    try:
        launch_guit_amp(target)
    except Exception as err:
        from tkinter import messagebox
        messagebox.showerror("Guit'Amp Mister Ed", str(err), parent=getattr(app, "root", None))

# APCmini_interface.py

import json
import time
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

import APCmini_setup_dialog
import APCmini_dialogs
APCmini_dialogs.install_centered_dialogs()

import APCmini_config
import APCmini_midi
import APCmini_pads
import APCmini_faders
import APCmini_tracks
import APCmini_beats
import APCmini_clips
import APCmini_metronome
import APCmini_presets
import APCmini_top_bar
import APCmini_scale

from APCmini_audio_devices import get_asio_input_ports, get_asio_mono_input_ports
from APCmini_config import (
    CLIPS_DIR,
    TRACKS,
    SCENES,
    BACKGROUND,
    TEXT,
    MUTED,
    WHITE,
    BLUE,
    PANEL,
    DEFAULT_FADER_VALUE,
)
from APCmini_init_audio import init_audio


class APCInterface:
    def __init__(
        self,
        root,
        audio_device=None,
        metro_audio_device=None,
        clips_dir=None,
        audio_input_device=None,
        audio_input_channels=None,
    ):
        self.root = root
        try:
            self.root.withdraw()
        except tk.TclError:
            pass

        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("apc.gembox.live.1")
        except Exception:
            pass

        if APCmini_config.ICON_FILE.exists():
            self.root.iconbitmap(default=str(APCmini_config.ICON_FILE))

        saved_config = APCmini_config.read_config()

        self.clips_dir = Path(
            clips_dir
            or saved_config.get("clips_dir")
            or CLIPS_DIR
        ).expanduser()

        self.audio_engine = None
        try:
            self.audio_engine = init_audio(saved_config, blocksize=256)
        except Exception as err:
            messagebox.showwarning(
                "Configuration Audio requise",
                f"Impossible d'ouvrir le flux audio :\n{err}\n\n"
                "Clique sur ⚙ pour sélectionner tes périphériques audio.",
                parent=self.root,
            )

        self.root.title("APC GemBox Live — Clip Launcher & DJ Player")
        self.root.configure(
            bg=BACKGROUND,
            highlightthickness=5,
            highlightbackground="#000000",
            highlightcolor="#ffffff",
            bd=0,
        )
        self.root.geometry("1120x980+0+0")
        self.root.minsize(1100, 720)

        self.midi_in = None
        self.midi_out = None
        self.midi_paused = False
        self.shift_held = False

        self._pad_drag_source = None
        self._pad_drag_start_xy = (0, 0)
        self._pad_was_dragged = False

        self.recording = False
        self.recording_countdown = False
        self.recording_armed = False
        self._recording_count = 0
        self._countdown_after_id = None

        self.fader_values = {}
        self.fader_mode = "VOLUME"
        self._updating_faders = False
        self.fader_scales = []
        self._fader_picked_up = [True] * TRACKS

        self.sounds = [
            [None for _ in range(SCENES)]
            for _ in range(TRACKS)
        ]
        self.active_scene = [None] * TRACKS
        self.track_volume = [DEFAULT_FADER_VALUE / 127.0] * TRACKS
        self.track_pan = [0.0] * TRACKS
        self.track_send = [0.0] * TRACKS
        self.track_reverb = [0.0] * TRACKS
        self.track_delay_ms = [180] * TRACKS
        self.master_volume = 1.0

        self.track_muted = [False] * TRACKS
        self.track_solo = [False] * TRACKS
        self.track_btn_mode = "MUTE"
        self.mute_buttons = []
        self.solo_buttons = []

        self.bpm = tk.IntVar(value=120)
        self.bpm.trace_add("write", lambda *args: APCmini_metronome.on_bpm_changed(self, *args))
        self.time_signature = tk.StringVar(value="4/4")
        self.countin_bars = tk.IntVar(value=1)
        self.record_length = tk.StringVar(value="4 BEATS")
        self.metro_volume = tk.IntVar(value=100)
        self.quantize_mode = tk.StringVar(value="1 MESURE")
        self.metronome_on = False
        self.next_beat_time = None
        self._metronome_beat = 0

        if self.audio_engine is not None:
            self._init_metronome_output()

        self.pad_buttons = {}
        self.scene_buttons = []
        self.mode_buttons = {}

        self.clip_paths = {}
        self.clip_clipboard = None

        self.build_interface()
        import APCmini_undo
        APCmini_undo.bind_undo_shortcuts(self)
        self.connect_midi()
        self.update_all_volumes()
        self.root.update_idletasks()

        if self.audio_engine is not None:
            self.load_clips()
            for track in range(TRACKS):
                for scene in range(SCENES):
                    self.refresh_pad(track, scene)
            self.sync_hardware_leds()

        target_scale = APCmini_scale._normalize_choice(saved_config.get("ui_scale", 1.0))
        if target_scale != 1.0:
            APCmini_scale.apply_ui_scale(self, target_scale, save=False, reveal=False)
        else:
            APCmini_scale._fit_window_to_content(self, 1.0)

        try:
            self.root.deiconify()
            self.root.update_idletasks()
            if target_scale != 1.0:
                self.root.after_idle(lambda s=target_scale: APCmini_scale.apply_ui_scale(self, s, save=False))
        except tk.TclError:
            pass

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(10, self.poll_midi)
        self.root.after(40, self.update_audio_meter)

    def _get_compatible_input_ports(self, config, in_ch):
        """Retourne uniquement les entrées ayant le même pilote (ASIO / WASAPI / MME) que la sortie."""
        from APCmini_audio_devices import get_asio_output_ports
        all_in = get_asio_mono_input_ports() if in_ch == 1 else get_asio_input_ports()
        out_name = config.get("audio_device")
        out_port = next((p for p in get_asio_output_ports() if p.get("name") == out_name), None)
        if out_port and out_port.get("hostapi"):
            target_api = out_port["hostapi"]
            filtered = [p for p in all_in if p.get("hostapi") == target_api]
            if filtered:
                return filtered
        return all_in

    def apply_audio_config(self, config):
        """Redémarre le moteur audio à chaud en laissant au pilote ASIO le temps de libérer ses tampons."""
        self.stop_all()
        if hasattr(self, "rec_latency_ms"):
            try:
                config["rec_latency_ms"] = max(0, min(300, int(self.rec_latency_ms.get())))
            except (ValueError, tk.TclError):
                pass
        if hasattr(self, "quick_input_var"):
            in_ch = int(config.get("audio_input_channels", 1))
            self.input_ports_list = self._get_compatible_input_ports(config, in_ch)
            if hasattr(self, "quick_in_box"):
                self.quick_in_box["values"] = [p["name"] for p in self.input_ports_list]
            self.quick_input_var.set(config.get("audio_input_device") or "")

        if self.audio_engine is not None:
            self.audio_engine.close()
            self.audio_engine = None
            time.sleep(0.25)

        last_err = None
        for attempt in range(3):
            try:
                self.audio_engine = init_audio(config, blocksize=256)
                last_err = None
                break
            except Exception as err:
                last_err = err
                if "-9992" in str(err) and attempt < 2:
                    time.sleep(0.25)
                    continue
                raise

        if last_err is not None:
            raise last_err

        if self.audio_engine is not None and "rec_latency_ms" in config:
            self.audio_engine.set_rec_latency_ms(config["rec_latency_ms"])
        self._init_metronome_output()
        self.update_all_volumes()

    def on_quick_input_change(self, _event=None):
        selected_name = self.quick_input_var.get()
        port = next(
            (p for p in self.input_ports_list if p["name"] == selected_name),
            None,
        )
        if port is None:
            return

        old_cfg = APCmini_config.read_config()
        new_cfg = dict(old_cfg)
        new_cfg["audio_input_device"] = port["name"]
        new_cfg["audio_input_device_index"] = port["device_index"]
        new_cfg["audio_input_channels"] = len(port.get("channels", (1,)))
        if hasattr(self, "rec_latency_ms"):
            try:
                new_cfg["rec_latency_ms"] = max(0, min(300, int(self.rec_latency_ms.get())))
            except (ValueError, tk.TclError):
                pass

        try:
            self.apply_audio_config(new_cfg)
        except Exception as err:
            prev_name = old_cfg.get("audio_input_device", "")
            if prev_name:
                self.quick_input_var.set(prev_name)

            detail = str(err)
            if "Illegal combination" in detail or "-9993" in detail:
                msg = (
                    "Impossible d'associer cette entrée audio avec la sortie actuelle.\n\n"
                    "Sous Windows, l'entrée et la sortie doivent utiliser le même type de pilote "
                    "(par exemple toutes les deux en ASIO, ou toutes les deux en WASAPI / MME).\n\n"
                    "Ouvrez la configuration (⚙) pour choisir une sortie compatible."
                )
            else:
                msg = f"Erreur lors de l'ouverture du périphérique audio :\n{detail}"

            messagebox.showwarning("Combinaison audio incompatible", msg, parent=self.root)
            self.status.config(text="Entrée audio incompatible avec la sortie actuelle.", fg="#fbbf24")
            return

        APCmini_config.CONFIG_FILE.write_text(
            json.dumps(new_cfg, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def on_quick_input_mode_change(self, event=None):
        is_mono = self.quick_in_mode_var.get() == "Mono"
        cfg = APCmini_config.read_config()
        self.input_ports_list = self._get_compatible_input_ports(cfg, 1 if is_mono else 2)
        input_names = [p["name"] for p in self.input_ports_list]
        self.quick_in_box["values"] = input_names
        if input_names:
            self.quick_input_var.set(input_names[0])
        else:
            self.quick_input_var.set("")
        self.on_quick_input_change()

    def read_config(self):
        return APCmini_config.read_config()

    def show_setup(self):
        return APCmini_setup_dialog.show_setup(
            self.root,
            APCmini_config.read_config(),
        )

    def open_setup(self):
        return APCmini_setup_dialog.open_setup(self)

    def connect_midi(self, warn_if_missing=True):
        return APCmini_midi.connect_midi(self, warn_if_missing=warn_if_missing)

    def handle_midi(self, message):
        return APCmini_midi.handle_midi(self, message)

    def poll_midi(self):
        return APCmini_midi.poll_midi(self)

    def build_faders(self, body):
        return APCmini_faders.build_faders(self, body)

    def set_master_volume(self, value):
        return APCmini_faders.set_master_volume(self, value)

    def set_track_volume(self, track, volume):
        return APCmini_faders.set_track_volume(self, track, volume)

    def set_fader_mode(self, mode):
        return APCmini_faders.set_fader_mode(self, mode)

    def sync_faders_to_mode(self):
        return APCmini_faders.sync_faders_to_mode(self)

    def on_fader_change(self, track, value):
        return APCmini_faders.on_fader_change(self, track, value)

    def handle_hardware_fader(self, track, raw_value):
        return APCmini_faders.handle_hardware_fader(self, track, raw_value)

    def update_all_volumes(self):
        return APCmini_tracks.update_all_volumes(self)

    def update_track_output(self, track):
        return APCmini_tracks.update_track_output(self, track)

    def set_track_pan(self, track, pan):
        return APCmini_tracks.set_track_pan(self, track, pan)

    def set_track_send(self, track, amount):
        return APCmini_tracks.set_track_send(self, track, amount)

    def set_track_delay(self, track, delay_ms):
        return APCmini_tracks.set_track_delay(self, track, delay_ms)

    def toggle_track_mute(self, track):
        return APCmini_tracks.toggle_track_mute(self, track)

    def toggle_track_solo(self, track):
        return APCmini_tracks.toggle_track_solo(self, track)

    def stop_track(self, track):
        return APCmini_tracks.stop_track(self, track)

    def beat_duration(self):
        return APCmini_beats.beat_duration(self)

    def beats_per_bar(self):
        return APCmini_beats.beats_per_bar(self)

    def reload_clips(self):
        return APCmini_clips.reload_clips(self)

    def load_clips(self):
        return APCmini_clips.load_clips(self)

    def copy_clip(self, track, scene):
        return APCmini_clips.copy_clip(self, track, scene)

    def paste_clip(self, track, scene):
        return APCmini_clips.paste_clip(self, track, scene)

    def delete_clip(self, track, scene):
        return APCmini_clips.delete_clip(self, track, scene)

    def delete_zone_clips(self, track_start, track_end, scene_start, scene_end):
        return APCmini_clips.delete_zone_clips(
            self, track_start, track_end, scene_start, scene_end
        )

    def rename_clip(self, track, scene):
        return APCmini_clips.rename_clip(self, track, scene)

    def toggle_clip_loop_mode(self, track, scene):
        return APCmini_clips.toggle_clip_loop_mode(self, track, scene)

    def _begin_audio_recording(self):
        return APCmini_clips._begin_audio_recording(self)

    def update_audio_meter(self):
        return APCmini_clips.update_audio_meter(self)

    def choose_move_destination(self, track, scene):
        return APCmini_clips.choose_move_destination(self, track, scene)

    def move_swap_clip(self, source_key, target_key):
        return APCmini_clips.move_swap_clip(self, source_key, target_key)

    def launch_clip_now(self, track, scene):
        return APCmini_clips.launch_clip_now(self, track, scene)

    def launch_clip(self, track, scene):
        return APCmini_clips.launch_clip(self, track, scene)

    def launch_scene(self, scene):
        return APCmini_clips.launch_scene(self, scene)

    def _init_metronome_output(self, device_index=None):
        return APCmini_metronome._init_metronome_output(
            self,
            device_index=device_index,
        )

    def set_metronome_volume(self, value):
        return APCmini_metronome.set_metronome_volume(self, value)

    def stop_all_quantized(self):
        return APCmini_metronome.stop_all_quantized(self)

    def save_mix_preset(self):
        return APCmini_presets.save_mix_preset(self)

    def load_mix_preset(self):
        return APCmini_presets.load_mix_preset(self)

    def delete_mix_preset(self):
        return APCmini_presets.delete_mix_preset(self)

    def launch_on_next_beat(self, track, scene):
        return APCmini_metronome.launch_on_next_beat(self, track, scene)

    def _next_quantized_time(self):
        return APCmini_metronome._next_quantized_time(self)

    def metronome_tick(self):
        return APCmini_metronome.metronome_tick(self)

    def toggle_metronome(self):
        return APCmini_metronome.toggle_metronome(self)

    def _play_metronome_click(self, is_bar=False):
        return APCmini_metronome._play_metronome_click(
            self,
            is_bar=is_bar,
        )

    def _schedule_countdown_tick(self):
        return APCmini_metronome._schedule_countdown_tick(self)

    def _start_recording_countdown(self):
        return APCmini_metronome._start_recording_countdown(self)

    def _recording_countdown_tick(self):
        return APCmini_metronome._recording_countdown_tick(self)

    def reset_clock_counter(self, event=None):
        return APCmini_metronome.reset_clock_counter(self, event)

    def _standalone_click_tick(self):
        return APCmini_metronome._standalone_click_tick(self)

    def pad_click(self, track, scene):
        return APCmini_pads.pad_click(self, track, scene)

    def pad_drag_start(self, event):
        return APCmini_pads.pad_drag_start(self, event)

    def pad_drag_motion(self, event):
        return APCmini_pads.pad_drag_motion(self, event)

    def pad_drag_drop(self, event):
        return APCmini_pads.pad_drag_drop(self, event)

    def refresh_pad(self, track, scene):
        return APCmini_pads.refresh_pad(self, track, scene)

    def _stop_recording_pad_blink(self):
        return APCmini_pads._stop_recording_pad_blink(self)

    def pad_sample_name(self, track, scene):
        return APCmini_pads.pad_sample_name(self, track, scene)

    def build_pad_grid(self, body):
        return APCmini_pads.build_pad_grid(self, body)

    def show_pad_menu(self, event, track, scene):
        return APCmini_pads.show_pad_menu(self, event, track, scene)

    def stop_pad_recording(self):
        return APCmini_pads.stop_pad_recording(self)

    def _save_pad_recording(self, recorded_data):
        return APCmini_pads._save_pad_recording(self, recorded_data)

    def _start_recording_pad_blink(self):
        return APCmini_pads._start_recording_pad_blink(self)

    def _recording_pad_blink_tick(self):
        return APCmini_pads._recording_pad_blink_tick(self)

    def start_pad_selection(self):
        return APCmini_pads.start_pad_selection(self)

    def start_pad_recording(self):
        return APCmini_pads.start_pad_recording(self)

    def _arm_recording_on_pad(self, track, scene):
        return APCmini_pads._arm_recording_on_pad(self, track, scene)

    def on_pad_drop(self, event, track, scene):
        return APCmini_pads.on_pad_drop(self, event, track, scene)

    def set_hardware_pad_color(self, track, scene, color):
        return APCmini_pads.set_hardware_pad_color(self, track, scene, color)

    def set_hardware_button_led(self, note, enabled):
        return APCmini_pads.set_hardware_button_led(self, note, enabled)

    def update_hardware_track_leds(self):
        return APCmini_pads.update_hardware_track_leds(self)

    def update_hardware_mode_leds(self):
        return APCmini_pads.update_hardware_mode_leds(self)

    def sync_hardware_leds(self):
        return APCmini_pads.sync_hardware_leds(self)

    def update_beat_display(self, beat_index, is_countdown=False, remaining=0, neg_bar=None):
        return APCmini_top_bar.update_beat_display(
            self, beat_index,
            is_countdown=is_countdown,
            remaining=remaining, neg_bar=neg_bar
        )

    def reset_beat_display(self):
        return APCmini_top_bar.reset_beat_display(self)

    def build_menu_bar(self):
        """Construit la barre de menu Windows native (Fichier, Affichage, Contrôleur, Aide)."""
        menubar = tk.Menu(self.root)

        # --- Menu Fichier ---
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(
            label="🆕 Nouveau kit vierge",
            command=lambda: APCmini_presets.clear_grid_preset(self),
        )
        file_menu.add_command(
            label="💾 Sauvegarder le Preset...",
            command=lambda: APCmini_presets.save_mix_preset(self),
        )
        file_menu.add_separator()
        file_menu.add_command(
            label="⚙ Configuration Audio & Dossier...",
            command=self.open_setup,
        )
        file_menu.add_separator()
        file_menu.add_command(label="Quitter", command=self.close)
        menubar.add_cascade(label="Fichier", menu=file_menu)

        # --- Menu Affichage (Échelle proportionnelle 100 % / 87.5 % / 75 %) ---
        view_menu = tk.Menu(menubar, tearoff=0)
        self.ui_scale_var = tk.StringVar(value="100%")
        for lbl, fac in APCmini_scale.SCALE_CHOICES:
            view_menu.add_radiobutton(
                label=f"Taille {lbl}",
                variable=self.ui_scale_var,
                value=lbl,
                command=lambda f=fac: APCmini_scale.apply_ui_scale(self, f),
            )
        menubar.add_cascade(label="Affichage", menu=view_menu)

        # --- Menu Contrôleur ---
        ctrl_menu = tk.Menu(menubar, tearoff=0)
        ctrl_menu.add_command(
            label="■ Stop All Clips",
            command=self.stop_all_quantized,
        )
        ctrl_menu.add_command(
            label="◄ Preset précédent (Shift + Up)",
            command=lambda: APCmini_presets.step_mix_preset(self, -1),
        )
        ctrl_menu.add_command(
            label="► Preset suivant (Shift + Down)",
            command=lambda: APCmini_presets.step_mix_preset(self, 1),
        )

        clock_menu = tk.Menu(ctrl_menu, tearoff=0)
        self.midi_clock_var = tk.StringVar(value="Désactivé")
        for port_name in APCmini_midi.get_midi_clock_output_names():
            clock_menu.add_radiobutton(
                label=port_name,
                variable=self.midi_clock_var,
                value=port_name,
                command=lambda p=port_name: APCmini_midi.set_midi_clock_port(self, p),
            )
        ctrl_menu.add_separator()
        ctrl_menu.add_cascade(label="⏱ MIDI Clock Out", menu=clock_menu)

        menubar.add_cascade(label="Contrôleur", menu=ctrl_menu)

        # --- Menu Aide (Help & About) ---
        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(
            label="🎹 Guide & Raccourcis APC mini MK2",
            command=self.show_help_dialog,
        )
        help_menu.add_separator()
        help_menu.add_command(
            label="ⓘ À propos d'APC GemBox Live",
            command=self.show_about_dialog,
        )
        menubar.add_cascade(label="Aide", menu=help_menu)

        self.root.config(menu=menubar)

    def show_help_dialog(self):
        """Affiche la fenêtre d'aide et les raccourcis de l'APC mini MK2 centrée sur la fenêtre."""
        win = tk.Toplevel(self.root)
        win.title("Aide — Raccourcis APC GemBox Live")
        win.configure(bg=BACKGROUND)
        win.resizable(False, False)
        win.transient(self.root)

        help_text = (
            "🎹 RACCOURCIS HARDWARE (AKAI APC MINI MK2)\n"
            "──────────────────────────────────────────────────────\n"
            "• Boutons latéraux droits (112..119) :\n"
            "   - Appui simple : Lancer la scène 1 à 8\n"
            "   - Shift + 1 : Mode Clip Stop  |  Shift + 2 : Mode Solo\n"
            "   - Shift + 3 : Mode Mute       |  Shift + 4 : Mode Rec Arm\n"
            "   - Shift + 5 : Métronome       |  Shift + 6 : Tap Tempo\n"
            "   - Shift + 7 : Quant (Temps/Mesure) | Shift + 8 : Stop All\n\n"
            "   - Shift seul (4 frappes) : Tap Tempo sécurisé\n"
            "   - Spinbox BPM sous SCENE 1..8 : Tempo et Warp propres à chaque scène\n\n"
            "• Boutons du bas (100..107) :\n"
            "   - Appui simple : Action active sur la piste (Stop/Solo/Mute/Rec)\n"
            "   - Shift + 1..4 : Mode des faders (Volume, Pan, Delay, Reverb)\n"
            "   - Shift + 5 (Up) : Preset précédent\n"
            "   - Shift + 6 (Down) : Preset suivant\n\n"
            "🖱 SOURIS, GRILLE & HISTORIQUE\n"
            "──────────────────────────────────────────────────────\n"
            "• Clic gauche sur un pad : Lancer / Arrêter le clip\n"
            "• Clic droit sur un pad : Menu radial (Infos, Éditer, Loop/1-Shot...)\n"
            "• Glisser-déposer : Importer un fichier audio ou déplacer un pad\n"
            "• Shift + glisser : Sélectionner une zone (Suppr / Norm. -0.5 dB)\n"
            "• Ctrl + Z / Ctrl + Y : Annuler / Rétablir (25 étapes ciblées par pad)\n"
            "• Menu Affichage : MAX-Auto (zone utile par écran), 100%, 87.5%, 75%\n\n"
            "✂ CLIP WORKBENCH (ÉDITEUR AUDIO)\n"
            "──────────────────────────────────────────────────────\n"
            "• Shift + 3 clics : Blanchir [T1 : T2] (rampes demi-cosinus anti-clic)\n"
            "• Alt + 3 clics : Stretch sur-place [S1 : S2] (←→ / →←, sans décaler la suite)\n"
            "• Ctrl + 3 clics : Déplacer le bloc [D1 : D2] (origine estompée)\n"
            "• Ctrl + Shift + 2 clics : Fade In (droite) / Fade Out (gauche)\n"
            "• Boutons 1M..16M : Longueur exacte au sample près (complète en silence)\n"
            "• Bouton Lissage : Gomme les clics locaux (interpolation d'Hermite)\n"
            "• Échap : Avorte l'action en cours (2e appui : ferme la fenêtre)"
        )

        tk.Label(
            win,
            text=help_text,
            justify="left",
            bg=BACKGROUND,
            fg=WHITE,
            font=("Consolas", 10),
            padx=20,
            pady=16,
        ).pack()

        tk.Button(
            win,
            text="Fermer",
            command=win.destroy,
            bg="#334155",
            fg=WHITE,
            padx=16,
            pady=4,
            cursor="hand2",
        ).pack(pady=(0, 14))

        win.bind("<Escape>", lambda _e: win.destroy())
        win.bind("<Return>", lambda _e: win.destroy())

        APCmini_dialogs.center_on_parent(win, self.root)
        win.grab_set()
        win.focus_set()

    def show_about_dialog(self):
        """Affiche la fenêtre À propos (Mister Ed © & Gemini) avec infos de build dynamiques."""
        import sys

        base_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
        res_dir = Path(getattr(sys, "_MEIPASS", base_dir))
        info_file = base_dir / "build_info.json"
        if not info_file.exists():
            info_file = res_dir / "build_info.json"

        version_txt = "Version 3.0"
        build_txt = "Mode Développement (.py)"

        if info_file.exists():
            try:
                data = json.loads(info_file.read_text(encoding="utf-8"))
                version_txt = data.get("version", version_txt)
                b_date = data.get("build_date", "")
                b_id = data.get("build_id", "")
                build_txt = f"Build du {b_date}  •  ID : {b_id}"
            except Exception:
                pass

        win = tk.Toplevel(self.root)
        win.title("À propos — APC GemBox Live")
        win.configure(bg=BACKGROUND)
        win.resizable(False, False)
        win.transient(self.root)

        tk.Label(
            win,
            text="🎛 APC GemBox Live",
            bg=BACKGROUND,
            fg="#38bdf8",
            font=("Segoe UI", 16, "bold"),
        ).pack(pady=(18, 2))

        tk.Label(
            win,
            text=(
                f"Clip Launcher, Looper & DJ Player pour Akai APC mini MK2\n"
                f"{version_txt}\n"
                "ASIO 256/512 • Affichage MAX-Auto • Undo/Redo • Clip Workbench"
            ),
            bg=BACKGROUND,
            fg=WHITE,
            font=("Segoe UI", 10),
        ).pack(pady=(0, 6))

        tk.Label(
            win,
            text=build_txt,
            bg=BACKGROUND,
            fg="#fbbf24",
            font=("Consolas", 9, "bold"),
        ).pack(pady=(0, 12))

        tk.Label(
            win,
            text="Conçu et développé avec passion par\nMister Ed © & son assistant en chef Gemini 🤖",
            bg=BACKGROUND,
            fg="#86efac",
            font=("Segoe UI", 10, "bold"),
        ).pack(pady=(0, 12))

        tk.Label(
            win,
            text="Branchez votre APC mini MK2, chargez vos samples,\nenvoyez le groove et amusez-vous bien en live comme en studio !",
            bg=BACKGROUND,
            fg=MUTED,
            font=("Segoe UI", 9, "italic"),
            padx=24,
        ).pack(pady=(0, 16))

        tk.Button(
            win,
            text="OK",
            command=win.destroy,
            bg="#15803d",
            fg=WHITE,
            font=("Segoe UI", 10, "bold"),
            padx=20,
            pady=4,
            cursor="hand2",
        ).pack(pady=(0, 14))

        win.bind("<Escape>", lambda _e: win.destroy())
        win.bind("<Return>", lambda _e: win.destroy())

        APCmini_dialogs.center_on_parent(win, self.root)
        win.grab_set()
        win.focus_set()

    def build_interface(self):
        self.build_menu_bar()
        outer_frame = tk.Frame(self.root, bg=BACKGROUND)
        outer_frame.pack(fill="both", expand=True)

        self._scroll_canvas = tk.Canvas(
            outer_frame, bg=BACKGROUND, highlightthickness=0, bd=0
        )
        self._v_scrollbar = ttk.Scrollbar(
            outer_frame, orient="vertical", command=self._scroll_canvas.yview
        )

        self._scroll_canvas.configure(yscrollcommand=self._v_scrollbar.set)
        self._v_scrollbar.pack(side="right", fill="y")
        self._scroll_canvas.pack(side="left", fill="both", expand=True)

        self.main_container = tk.Frame(self._scroll_canvas, bg=BACKGROUND)
        self._canvas_window = self._scroll_canvas.create_window(
            (0, 0), window=self.main_container, anchor="nw"
        )

        def _on_container_configure(_event=None):
            self._scroll_canvas.configure(scrollregion=self._scroll_canvas.bbox("all"))

        def _on_canvas_configure(event):
            req_w = self.main_container.winfo_reqwidth()
            self._scroll_canvas.itemconfigure(
                self._canvas_window,
                width=max(event.width, req_w)
            )

        self.main_container.bind("<Configure>", _on_container_configure)
        self._scroll_canvas.bind("<Configure>", _on_canvas_configure)

        def _on_mousewheel(event):
            if self.main_container.winfo_height() > self._scroll_canvas.winfo_height():
                self._scroll_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        self._scroll_canvas.bind_all("<MouseWheel>", _on_mousewheel)
        def _on_space_pause(event):
            w = event.widget
            if w.winfo_class() in ("Entry", "Spinbox", "Text", "TEntry", "TSpinbox"):
                return
            if w.winfo_toplevel() is not self.root:
                return
            ae = getattr(self, "audio_engine", None)
            if ae is None or not hasattr(ae, "toggle_pause"):
                return
            paused = ae.toggle_pause()
            import APCmini_metronome
            APCmini_metronome._publish_tempo_link(self, running=not paused, reset_bar=False)
            if hasattr(self, "status"):
                self.status.config(text="Lecture en PAUSE (Espace pour reprendre)." if paused else "Lecture reprise.", fg="#fbbf24" if paused else "#4ade80")
            return "break"
        self.root.bind("<space>", _on_space_pause)

        self.content_box = tk.Frame(self.main_container, bg=BACKGROUND)
        self.content_box.pack(anchor="center", padx=16, pady=4)

        APCmini_top_bar.build_top_bar(self)

        body = tk.Frame(self.content_box, bg=BACKGROUND)
        body.pack(fill="x", pady=0)
        body.columnconfigure(0, weight=1)

        self.build_pad_grid(body)
        self.build_mute_solo_bar()
        self.build_faders(body)
        self.build_bottom_bar()

    def build_mute_solo_bar(self):
        """Ajoute les boutons M (Mute) et S (Solo) sous la grille des pads."""
        self.mute_buttons = []
        self.solo_buttons = []

        self.apc_btn_mode_button = tk.Button(
            self.pad_panel,
            text="APC: MUTE",
            command=self.toggle_apc_button_mode,
            bg="#374151",
            fg=WHITE,
            font=("Segoe UI", 9, "bold"),
            width=10,
        )
        self.apc_btn_mode_button.grid(row=9, column=0, padx=3, pady=4)

        for track in range(TRACKS):
            cell = tk.Frame(self.pad_panel, bg=PANEL)
            cell.grid(row=9, column=track + 1, padx=2, pady=4)

            m_btn = tk.Button(
                cell,
                text="M",
                width=3,
                font=("Segoe UI", 9, "bold"),
                bg="#374151",
                fg=WHITE,
                command=lambda t=track: self.toggle_track_mute(t),
            )
            m_btn.pack(side="left", padx=1)

            s_btn = tk.Button(
                cell,
                text="S",
                width=3,
                font=("Segoe UI", 9, "bold"),
                bg="#374151",
                fg=WHITE,
                command=lambda t=track: self.toggle_track_solo(t),
            )
            s_btn.pack(side="left", padx=1)

            self.mute_buttons.append(m_btn)
            self.solo_buttons.append(s_btn)

        tk.Button(
            self.pad_panel,
            text="■ STOP Q",
            command=self.stop_all_quantized,
            bg="#991b1b",
            fg=WHITE,
            font=("Segoe UI", 9, "bold"),
            width=8,
        ).grid(row=9, column=9, padx=3, pady=4)

    def set_apc_button_mode(self, mode):
        self.track_btn_mode = mode
        colors = {
            "MUTE": ("#374151", WHITE),
            "SOLO": ("#eab308", "#111827"),
            "STOP": ("#2563eb", WHITE),
            "REC": ("#dc2626", WHITE),
        }
        bg, fg = colors.get(mode, ("#374151", WHITE))
        if hasattr(self, "apc_btn_mode_button"):
            self.apc_btn_mode_button.config(text=f"APC: {mode}", bg=bg, fg=fg)
        self.status.config(text=f"Mode boutons pistes APC : {mode}", fg="#86efac")
        self.update_hardware_track_leds()

    def toggle_apc_button_mode(self):
        order = ("MUTE", "SOLO", "STOP", "REC")
        next_mode = order[(order.index(self.track_btn_mode) + 1) % len(order)]
        self.set_apc_button_mode(next_mode)

    def tap_tempo(self):
        now = time.perf_counter()
        taps = getattr(self, "_tap_times", [])
        if taps and (now - taps[-1]) > 2.5:
            taps = []
        taps.append(now)
        self._tap_times = taps[-4:]
        if len(self._tap_times) >= 2:
            avg_dt = (self._tap_times[-1] - self._tap_times[0]) / (len(self._tap_times) - 1)
            new_bpm = max(40, min(240, round(60.0 / avg_dt)))
            self.bpm.set(new_bpm)
            self.status.config(text=f"Tap Tempo : {new_bpm} BPM", fg="#86efac")

    def refresh_track_headers(self):
        for track in range(TRACKS):
            if track < len(self.mute_buttons):
                self.mute_buttons[track].config(
                    bg="#dc2626" if self.track_muted[track] else "#374151",
                    fg=WHITE,
                )
            if track < len(self.solo_buttons):
                self.solo_buttons[track].config(
                    bg="#eab308" if self.track_solo[track] else "#374151",
                    fg="#111827" if self.track_solo[track] else WHITE,
                )

    def toggle_midi_pause(self):
        self.midi_paused = not self.midi_paused
        if self.midi_paused:
            self.midi_pause_btn.config(text="⏸ MIDI PAUSE (DAW)", bg="#d97706", fg="#111827")
            self.status.config(text="MIDI en pause — contrôle exclusif DAW.", fg="#fbbf24")
        else:
            self.midi_pause_btn.config(text="🎹 MIDI ACTIF", bg="#16a34a", fg="#ffffff")
            self.sync_hardware_leds()
            self.status.config(text="MIDI actif — Clip Launcher repris.", fg="#86efac")

    def build_bottom_bar(self):
        # [MISTER_ED_RESSOURCES_START]
        parent = getattr(self, "content_box", getattr(self, "main_container", self.root))
        bottom = tk.Frame(parent, bg=PANEL)
        bottom.pack(fill="x", padx=16, pady=(6, 6))

        btn_font = ("Segoe UI", 10, "bold")
        common_btn = dict(
            font=btn_font,
            relief="raised",
            bd=2,
            padx=11,
            pady=3,
            cursor="hand2",
        )

        tk.Button(
            bottom,
            text="EXIT",
            command=self.close,
            bg="#6B0B83",
            fg=TEXT,
            activebackground="#106E15",
            **common_btn,
        ).pack(side="left", padx=2)

        tk.Button(
            bottom,
            text="↻ RECHARGER CLIPS",
            command=self.reload_clips,
            bg="#374151",
            fg=TEXT,
            activebackground="#4b5563",
            **common_btn,
        ).pack(side="left", padx=2)

        self.midi_pause_btn = tk.Button(
            bottom,
            text="● MIDI ACTIF",
            command=self.toggle_midi_pause,
            bg="#16a34a",
            fg="#ffffff",
            **common_btn,
        )
        self.midi_pause_btn.pack(side="left", padx=2)

        tk.Button(
            bottom,
            text="■ ARRÊTER TOUT",
            command=lambda: APCmini_metronome.panic_stop_all(self),
            bg="#861319",
            fg=WHITE,
            activebackground="#3e956f",
            **common_btn,
        ).pack(side="left", padx=2)

        tk.Button(
            bottom,
            text="Guit'Amp",
            command=lambda: _open_guit_amp_mister_ed(self),
            bg="#2b2216",
            fg="#f5c451",
            activebackground="#463621",
            activeforeground="#fef08a",
            **common_btn,
        ).pack(side="left", padx=2)

        tk.Button(
            bottom,
            text="RESSOURCES",
            command=lambda: APCmini_clips.open_resources_folder(self),
            bg="#1e3a5f",
            fg="#93c5fd",
            activebackground="#2563eb",
            activeforeground="#ffffff",
            **common_btn,
        ).pack(side="left", padx=2)

        self.setup_button = tk.Button(
            bottom,
            text="⚙",
            command=self.open_setup,
            bg="#374151",
            fg=WHITE,
            activebackground="#4b5563",
            activeforeground=WHITE,
            width=3,
            **common_btn,
        )
        self.setup_button.pack(side="right", padx=(4, 2))

        tk.Label(
            bottom,
            text="Vert = Loop · Vert/Blanc = 1-Shot · Shift+Glisser = Suppr Zone",
            bg=BACKGROUND,
            fg=WHITE,
            font=("Segoe UI", 8, "bold"),
        ).pack(side="right", padx=10)
        # [MISTER_ED_RESSOURCES_END]

    def update_mode_button_styles(self):
        for mode, button in self.mode_buttons.items():
            if mode == self.fader_mode:
                button.config(
                    bg="#16a34a",
                    fg="#ffffff",
                    activebackground="#22c55e",
                )
            else:
                button.config(
                    bg="#374151",
                    fg=TEXT,
                    activebackground="#4b5563",
                )

    def stop_all(self):
        for track in range(TRACKS):
            scene = self.active_scene[track]
            self.stop_track(track)
            self.active_scene[track] = None
            if scene is not None:
                self.refresh_pad(track, scene)

    def close(self):
        if getattr(self, "_closing", False):
            return

        import APCmini_pages
        if not APCmini_pages.confirm_exit_if_dirty(self):
            return

        self._closing = True

        # Sauvegarde explicite de la latence REC (LAT ms) dans config.json avant de quitter
        if hasattr(self, "rec_latency_ms"):
            try:
                lat_val = max(0, min(300, int(self.rec_latency_ms.get())))
                cfg = APCmini_config.read_config()
                cfg["rec_latency_ms"] = lat_val
                APCmini_config.CONFIG_FILE.write_text(
                    json.dumps(cfg, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
            except Exception:
                pass

        # 1. Stoppe l'horloge maître et le métronome pour éviter tout tick pendant la fermeture
        self.metronome_on = False
        self.clock_running = False
        timer_id = getattr(self, "_master_timer_id", None)
        if timer_id is not None:
            try:
                self.root.after_cancel(timer_id)
            except Exception:
                pass
            self._master_timer_id = None

        if (
            self.recording
            or self.recording_countdown
            or self.recording_armed
        ):
            self.stop_pad_recording()

        for track in range(TRACKS):
            self.stop_track(track)

        # 2. Éteint tous les pads et boutons physiques de l'APC Mini MK2 avant de fermer le port
        if self.midi_out is not None:
            try:
                APCmini_midi.send_midi_clock_stop(self)
                APCmini_pads.clear_hardware_leds(self)
                time.sleep(0.1)
            except Exception as err:
                print(f"Erreur fermeture MIDI : {err}")

        if self.midi_in is not None:
            self.midi_in.close()

        if self.midi_out is not None:
            self.midi_out.close()

        if self.audio_engine is not None:
            self.audio_engine.close()

        try:
            self.root.destroy()
        except tk.TclError:
            pass
