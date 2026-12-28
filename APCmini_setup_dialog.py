# APCmini_setup_dialog.py

import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import APCmini_dialogs
APCmini_dialogs.install_centered_dialogs()

from APCmini_audio_devices import (
    get_asio_input_ports,
    get_asio_mono_input_ports,
    get_asio_output_ports,
)
from APCmini_config import BACKGROUND, CONFIG_FILE, TEXT, read_config

DEFAULT_DEVICE_LABEL = "Système par défaut"


def _normalize_devices(devices):
    normalized = []
    for device in devices or []:
        if isinstance(device, dict) and "device_index" in device:
            item = dict(device)
            item["device_index"] = int(item["device_index"])
            item.setdefault("name", f"Périphérique {item['device_index']}")
            normalized.append(item)
    return normalized

def _device_label(device):
    return device["name"]

def _match_saved_device(devices, saved_index, saved_name):
    if saved_name:
        for device in devices:
            if device.get("name") == saved_name:
                return _device_label(device)

    matches = [
        device for device in devices
        if str(device.get("device_index")) == str(saved_index)
    ]
    if len(matches) == 1:
        return _device_label(matches[0])

    return _device_label(devices[0]) if devices else DEFAULT_DEVICE_LABEL

def _selected_device(devices, selected_label):
    if selected_label == DEFAULT_DEVICE_LABEL:
        return None
    for device in devices:
        if _device_label(device) == selected_label:
            return device
    return None

def open_setup(self):
    old_clips_dir = Path(self.clips_dir).resolve()
    config = show_setup(self.root, read_config())
    if config is None:
        return

    new_clips_dir = Path(config["clips_dir"]).expanduser()
    self.clips_dir = new_clips_dir
    self.mixes_dir = Path(config.get("mixes_dir") or (new_clips_dir / "Mixes")).expanduser()
    # [MISTER_ED_RESSOURCES_START]
    raw_res = str(config.get("resources_dir") or "").strip()
    self.resources_dir = Path(raw_res).expanduser() if raw_res else None
    # [MISTER_ED_RESSOURCES_END]

    if hasattr(self, "apply_audio_config"):
        try:
            self.apply_audio_config(config)
        except Exception as err:
            messagebox.showerror("Erreur ASIO", str(err), parent=self.root)

    if hasattr(self, "quick_in_mode_var"):
        ch = int(config.get("audio_input_channels", 1))
        self.quick_in_mode_var.set("Mono" if ch == 1 else "Stéréo")
        self.input_ports_list = get_asio_mono_input_ports() if ch == 1 else get_asio_input_ports()
        self.quick_in_box["values"] = [p["name"] for p in self.input_ports_list]
        self.quick_input_var.set(config.get("audio_input_device") or "")

    # Ne recharge les clips que si le dossier des clips a réellement changé
    if new_clips_dir.resolve() != old_clips_dir:
        self.reload_clips()
    elif hasattr(self, "status"):
        self.status.config(
            text="Configuration audio et répertoires mise à jour (grille conservée).",
            fg="#86efac",
        )

def show_setup(root, config):
    config = config if isinstance(config, dict) else {}

    dialog = tk.Toplevel(root)
    dialog.title("Configuration du Clip Launcher (ASIO)")
    dialog.configure(bg=BACKGROUND)
    dialog.resizable(False, False)
    dialog.transient(root)
    dialog.grab_set()

    result = {"config": None}

    try:
        saved_channels = int(config.get("audio_input_channels", 1))
    except (TypeError, ValueError):
        saved_channels = 1
    saved_channels = 1 if saved_channels not in (1, 2) else saved_channels

    input_channels_var = tk.StringVar(
        value="Mono" if saved_channels == 1 else "Stéréo"
    )

    output_devices = _normalize_devices(get_asio_output_ports())
    stereo_input_devices = _normalize_devices(get_asio_input_ports())
    mono_input_devices = _normalize_devices(get_asio_mono_input_ports())

    def current_input_list():
        return list(
            mono_input_devices
            if input_channels_var.get() == "Mono"
            else stereo_input_devices
        )

    input_devices = current_input_list()

    output_labels = [DEFAULT_DEVICE_LABEL] + [
        _device_label(d) for d in output_devices
    ]
    input_labels = [DEFAULT_DEVICE_LABEL] + [
        _device_label(d) for d in input_devices
    ]

    output_var = tk.StringVar(value=_match_saved_device(
        output_devices,
        config.get("audio_device_index"),
        config.get("audio_device"),
    ))
    metro_output_var = tk.StringVar(value=_match_saved_device(
        output_devices,
        config.get("metro_audio_device_index"),
        config.get("metro_audio_device"),
    ))
    input_var = tk.StringVar(value=_match_saved_device(
        input_devices,
        config.get("audio_input_device_index"),
        config.get("audio_input_device"),
    ))

    # [MISTER_ED_RESSOURCES_START]
    clips_var = tk.StringVar(value=str(config.get("clips_dir") or "").strip())
    mixes_var = tk.StringVar(value=str(config.get("mixes_dir") or "").strip())
    resources_var = tk.StringVar(value=str(config.get("resources_dir") or "").strip())

    tk.Label(
        dialog, text="Sortie des clips (ex: 3-4)", bg=BACKGROUND, fg=TEXT
    ).grid(row=0, column=0, padx=10, pady=10, sticky="w")
    ttk.Combobox(
        dialog,
        textvariable=output_var,
        values=output_labels,
        state="readonly",
        width=50,
    ).grid(row=0, column=1, columnspan=2, padx=5, pady=10, sticky="w")

    tk.Label(
        dialog, text="Sortie du métronome (ex: 1-2)", bg=BACKGROUND, fg=TEXT
    ).grid(row=1, column=0, padx=10, pady=10, sticky="w")
    ttk.Combobox(
        dialog,
        textvariable=metro_output_var,
        values=output_labels,
        state="readonly",
        width=50,
    ).grid(row=1, column=1, columnspan=2, padx=5, pady=10, sticky="w")

    def on_channels_mode_changed(_event=None):
        input_devices[:] = current_input_list()
        new_labels = [DEFAULT_DEVICE_LABEL] + [
            _device_label(d) for d in input_devices
        ]
        input_combo["values"] = new_labels
        if input_var.get() not in new_labels:
            input_var.set(
                new_labels[1] if len(new_labels) > 1 else DEFAULT_DEVICE_LABEL
            )

    tk.Label(
        dialog, text="Canaux d'enregistrement", bg=BACKGROUND, fg=TEXT
    ).grid(row=2, column=0, padx=10, pady=10, sticky="w")
    channels_combo = ttk.Combobox(
        dialog,
        textvariable=input_channels_var,
        values=("Mono", "Stéréo"),
        state="readonly",
        width=12,
    )
    channels_combo.grid(row=2, column=1, padx=5, pady=10, sticky="w")
    channels_combo.bind("<<ComboboxSelected>>", on_channels_mode_changed)

    tk.Label(
        dialog, text="Entrée d'enregistrement", bg=BACKGROUND, fg=TEXT
    ).grid(row=3, column=0, padx=10, pady=10, sticky="w")
    input_combo = ttk.Combobox(
        dialog,
        textvariable=input_var,
        values=input_labels,
        state="readonly",
        width=50,
    )
    input_combo.grid(row=3, column=1, columnspan=2, padx=5, pady=10, sticky="w")

    tk.Label(dialog, text="Dossier des clips", bg=BACKGROUND, fg=TEXT).grid(
        row=4, column=0, padx=10, pady=10, sticky="w"
    )
    tk.Entry(dialog, textvariable=clips_var, width=52).grid(
        row=4, column=1, padx=5, pady=10
    )

    def choose_folder():
        folder = filedialog.askdirectory(
            parent=dialog,
            initialdir=clips_var.get() or str(Path.home()),
        )
        if folder:
            clips_var.set(folder)

    tk.Button(dialog, text="Parcourir...", command=choose_folder).grid(
        row=4, column=2, padx=10, pady=10
    )

    tk.Label(dialog, text="Dossier des Mix Master", bg=BACKGROUND, fg=TEXT).grid(
        row=5, column=0, padx=10, pady=10, sticky="w"
    )
    tk.Entry(dialog, textvariable=mixes_var, width=52).grid(
        row=5, column=1, padx=5, pady=10
    )

    def choose_mix_folder():
        folder = filedialog.askdirectory(
            parent=dialog,
            initialdir=mixes_var.get() or clips_var.get() or str(Path.home()),
        )
        if folder:
            mixes_var.set(folder)

    tk.Button(dialog, text="Parcourir...", command=choose_mix_folder).grid(
        row=5, column=2, padx=10, pady=10
    )

    tk.Label(dialog, text="Dossier des ressources", bg=BACKGROUND, fg=TEXT).grid(
        row=6, column=0, padx=10, pady=10, sticky="w"
    )
    tk.Entry(dialog, textvariable=resources_var, width=52).grid(
        row=6, column=1, padx=5, pady=10
    )

    def choose_resources_folder():
        folder = filedialog.askdirectory(
            parent=dialog,
            initialdir=resources_var.get() or clips_var.get() or str(Path.home()),
        )
        if folder:
            resources_var.set(folder)

    tk.Button(dialog, text="Parcourir...", command=choose_resources_folder).grid(
        row=6, column=2, padx=10, pady=10
    )

    def save_and_close():
        folder = Path(clips_var.get()).expanduser()
        if not folder.exists() or not folder.is_dir():
            messagebox.showerror(
                "Dossier invalide",
                "Choisissez un dossier de clips qui existe.",
                parent=dialog,
            )
            return

        raw_mix = mixes_var.get().strip()
        if not raw_mix:
            messagebox.showwarning(
                "Dossier manquant",
                "Choisis un dossier pour les Mix Master avant d'enregistrer.",
                parent=dialog,
            )
            return
        mix_folder = Path(raw_mix).expanduser()
        try:
            mix_folder.mkdir(parents=True, exist_ok=True)
        except OSError as err:
            messagebox.showerror(
                "Dossier Mix invalide",
                f"Impossible de cr\u00e9er le dossier Mix :\n{err}",
                parent=dialog,
            )
            return

        raw_res = resources_var.get().strip()
        res_folder_str = ""
        if raw_res:
            res_folder = Path(raw_res).expanduser()
            if not res_folder.exists() or not res_folder.is_dir():
                messagebox.showerror(
                    "Dossier ressources invalide",
                    "Choisissez un dossier de ressources qui existe (ou laissez vide).",
                    parent=dialog,
                )
                return
            res_folder_str = str(res_folder)

        sel_out = _selected_device(output_devices, output_var.get())
        sel_metro = _selected_device(output_devices, metro_output_var.get())
        sel_in = _selected_device(input_devices, input_var.get())

        saved_config = {
            **config,
            "clips_dir": str(folder),
            "mixes_dir": str(mix_folder),
            "resources_dir": res_folder_str,
            "audio_device": sel_out["name"] if sel_out else None,
            "audio_device_index": sel_out["device_index"] if sel_out else None,
            "metro_audio_device": sel_metro["name"] if sel_metro else None,
            "metro_audio_device_index": sel_metro["device_index"] if sel_metro else None,
            "audio_input_device": sel_in["name"] if sel_in else None,
            "audio_input_device_index": sel_in["device_index"] if sel_in else None,
            "audio_input_channels": 1 if input_channels_var.get() == "Mono" else 2,
        }

        try:
            CONFIG_FILE.write_text(
                json.dumps(saved_config, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError as error:
            messagebox.showerror(
                "Erreur de configuration", str(error), parent=dialog
            )
            return

        result["config"] = saved_config
        dialog.destroy()

    tk.Button(dialog, text="Enregistrer", command=save_and_close).grid(
        row=7, column=1, padx=5, pady=15, sticky="e"
    )
    tk.Button(dialog, text="Annuler", command=dialog.destroy).grid(
        row=7, column=2, padx=10, pady=15
    )
    # [MISTER_ED_RESSOURCES_END]

    dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
    APCmini_dialogs.center_on_parent(dialog, root)
    dialog.lift()
    dialog.focus_force()
    root.wait_window(dialog)

    return result["config"]
