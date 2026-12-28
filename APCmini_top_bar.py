# ==============================================================================
# Programme          : APCmini_top_bar.py
# Chef de Projet     : Mister Ed'
# Assistant en chef  : Gemini
# Rôle               : Bandeau supérieur complet (logos APC & Mister Ed',
#                      afficheur de statut, transport, BPM, Métronome,
#                      Quantification, Signature, Count-In, Len-Rec, option
#                      REC + Scène cochée par défaut, boutons Warp, entrée audio,
#                      latence et gestionnaire de presets).
# ==============================================================================

import tkinter as tk
from tkinter import ttk

import APCmini_config
import APCmini_presets
from APCmini_audio_devices import get_asio_input_ports, get_asio_mono_input_ports
from APCmini_config import BACKGROUND, MUTED, TEXT, WHITE, BLUE

def _draw_apc_logo(parent):
    canvas = tk.Canvas(
        parent, width=44, height=44,
        bg=BACKGROUND, highlightthickness=0
    )
    colors = [
        ["#38bdf8", "#a78bfa", "#fb7185", "#fb923c"],
        ["#22c55e", "#facc15", "#2dd4bf", "#a3e635"],
        ["#f472b6", "#38bdf8", "#22c55e", "#fb923c"],
        ["#a78bfa", "#fb7185", "#facc15", "#2dd4bf"],
    ]
    for r in range(4):
        for c in range(4):
            x0, y0 = 3 + c * 10, 3 + r * 10
            canvas.create_rectangle(
                x0, y0, x0 + 7, y0 + 7,
                fill=colors[r][c], outline=""
            )
    return canvas

def _load_mister_ed_logo(parent):
    """Charge et redimensionne mister_ed_logo.png à la hauteur exacte du bandeau STATUS (26 px)."""
    logo_file = APCmini_config.BASE_DIR / "mister_ed_logo.png"
    if not logo_file.exists():
        return None
    try:
        from PIL import Image, ImageTk
        im = Image.open(logo_file).convert("RGBA")
        bbox = im.getbbox()
        if bbox:
            im = im.crop(bbox)
        arr = im.load()
        w, h = im.size
        for y in range(h):
            for x in range(w):
                r, g, b, a = arr[x, y]
                if a > 20 and r < 90 and g < 90 and b < 90:
                    arr[x, y] = (248, 250, 252, a)
        target_h = 26
        target_w = max(1, int(round(w * (target_h / float(h)))))
        im = im.resize((target_w, target_h), Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(im)
    except Exception:
        return None

def build_top_bar(self):
    """Construit l'en-tête encadré et les 3 barres de contrôle parfaitement alignées."""
    import json
    parent = getattr(self, "content_box", getattr(self, "main_container", self.root))

    restored_bpm = None
    restored_sig = None
    if hasattr(self, "clips_dir"):
        st_file = self.clips_dir / "session_warp.json"
        if st_file.exists():
            try:
                st_data = json.loads(st_file.read_text(encoding="utf-8"))
                if isinstance(st_data, dict):
                    if st_data.get("last_preset") and not getattr(self, "_current_loaded_preset", None):
                        self._current_loaded_preset = st_data["last_preset"]
                    if st_data.get("bpm") is not None:
                        restored_bpm = int(st_data["bpm"])
                    if st_data.get("time_signature"):
                        restored_sig = str(st_data["time_signature"])
            except Exception:
                pass

    last_p = getattr(self, "_current_loaded_preset", None)
    if last_p:
        try:
            p_data = APCmini_presets._read_presets_file().get(last_p)
            if isinstance(p_data, dict):
                if p_data.get("bpm") is not None:
                    restored_bpm = int(p_data["bpm"])
                if p_data.get("time_signature"):
                    restored_sig = str(p_data["time_signature"])
        except Exception:
            pass

    if restored_bpm is not None and hasattr(self, "bpm"):
        self.bpm.set(restored_bpm)
    if restored_sig and hasattr(self, "time_signature"):
        self.time_signature.set(restored_sig)

    header = tk.Frame(parent, bg=BACKGROUND)
    header.pack(fill="x", padx=16, pady=(4, 4))

    ico_path = APCmini_config.ICON_FILE
    if ico_path and ico_path.exists():
        try:
            self.root.iconbitmap(default=str(ico_path))
        except Exception:
            pass

    # 1. Logo gauche (APC / logo.png)
    logo_path = APCmini_config.BASE_DIR / "logo.png"
    if logo_path.exists():
        img = tk.PhotoImage(file=str(logo_path))
        if img.width() > 64 or img.height() > 64:
            factor = max(1, round(max(img.width(), img.height()) / 48))
            img = img.subsample(factor, factor)
        self._logo_img = img
        self._logo_label = tk.Label(header, image=self._logo_img, bg=BACKGROUND)
        self._logo_label.pack(side="left", padx=(0, 14))
        self.root.iconphoto(False, self._logo_img)
    else:
        self._logo_label = _draw_apc_logo(header)
        self._logo_label.pack(side="left", padx=(0, 14))

    # 2. Logo droit (MISTER ED') calé à la hauteur du bandeau STATUS
    self._mister_ed_logo_img = _load_mister_ed_logo(header)
    if self._mister_ed_logo_img is not None:
        self._mister_ed_label = tk.Label(
            header,
            image=self._mister_ed_logo_img,
            bg=BACKGROUND,
        )
        self._mister_ed_label.pack(side="right", anchor="s", padx=(14, 0), pady=(0, 4))

    # 3. Bloc central (Titre + Barre de statut)
    title_box = tk.Frame(header, bg=BACKGROUND)
    title_box.pack(side="left", fill="x", expand=True)

    tk.Label(
        title_box,
        text="APC GemBox Live  |  CLIP LAUNCHER & DJ PLAYER",
        bg=BACKGROUND,
        fg=WHITE,
        font=("Segoe UI", 15, "bold"),
    ).pack(pady=(0, 3))

    status_frame = tk.Frame(
        title_box,
        bg="#0f172a",
        height=32,
        highlightthickness=1,
        highlightbackground="#38bdf8",
        bd=0,
    )
    status_frame.pack(fill="x", padx=12, pady=(0, 2))
    status_frame.pack_propagate(False)

    self.status = tk.Label(
        status_frame,
        text=f"Dossier audio : {self.clips_dir}",
        bg="#0f172a",
        fg="#86efac",
        font=("Segoe UI", 11, "bold"),
        anchor="center",
        wraplength=0,
        padx=12,
    )
    self.status.pack(fill="both", expand=True)

    top_grid = tk.Frame(parent, bg=BACKGROUND)
    top_grid.pack(fill="x", padx=16, pady=(2, 6))
    top_grid.columnconfigure(1, weight=1)

    row0 = tk.Frame(top_grid, bg=BACKGROUND)
    row0.grid(row=0, column=0, columnspan=5, sticky="ew", pady=(0, 6))

    tk.Label(row0, text="BPM :", bg=BACKGROUND, fg=WHITE, font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, 4))
    self.bpm_spinbox = tk.Spinbox(row0, from_=40, to=240, textvariable=self.bpm, width=4, font=("Segoe UI", 11, "bold"))
    self.bpm_spinbox.pack(side="left", padx=(0, 8))

    self.metronome_button = tk.Button(
        row0, width=13, text="🔇 MÉTRO Off", command=self.toggle_metronome,
        font=("Segoe UI", 11, "bold"), fg=WHITE, bg=BLUE, padx=6
    )
    self.metronome_button.pack(side="left", padx=(0, 8))

    tk.Label(row0, text="VOL :", bg=BACKGROUND, fg=WHITE, font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 4))
    tk.Scale(
        row0, from_=0, to=150, orient=tk.HORIZONTAL,
        variable=self.metro_volume,
        command=self.set_metronome_volume,
        length=75, showvalue=False,
        bg=BACKGROUND, troughcolor="#374151", highlightthickness=0
    ).pack(side="left", padx=(0, 8))

    if self.quantize_mode.get() not in ("INSTANT", "1 TEMPS", "1 MESURE", "2 MESURES", "4 MESURES"):
        self.quantize_mode.set("1 MESURE")

    tk.Label(row0, text="QUANT :", bg=BACKGROUND, fg=WHITE, font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 4))
    self.quantize_box = ttk.Combobox(
        row0,
        textvariable=self.quantize_mode,
        values=("INSTANT", "1 TEMPS", "1 MESURE", "2 MESURES", "4 MESURES"),
        state="readonly", width=10, font=("Segoe UI", 10, "bold")
    )
    self.quantize_box.pack(side="left", padx=(0, 8))
    self.quantize_box.bind(
        "<<ComboboxSelected>>",
        lambda _e: (
            self.quantize_mode.set(self.quantize_box.get()),
            self.status.config(text=f"Quantification : {self.quantize_box.get()}", fg="#38bdf8")
            if hasattr(self, "status") else None,
        ),
    )

    tk.Label(row0, text="SIGN :", bg=BACKGROUND, fg=WHITE, font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, 4))
    ttk.Combobox(
        row0, textvariable=self.time_signature,
        values=("2/4", "3/4", "4/4", "5/4", "6/8", "7/8"),
        state="readonly", width=4, font=("Segoe UI", 11, "bold")
    ).pack(side="left", padx=(0, 8))

    tk.Label(row0, text="COUNT-IN :", bg=BACKGROUND, fg=WHITE, font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, 4))
    tk.Spinbox(row0, from_=1, to=8, textvariable=self.countin_bars, width=2, font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, 8))

    tk.Label(row0, text="LEN-REC :", bg=BACKGROUND, fg=WHITE, font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, 4))
    ttk.Combobox(
        row0, textvariable=self.record_length,
        values=("1 BEAT", "2 BEATS", "4 BEATS", "8 BEATS", "16 BEATS", "32 BEATS", "FREE"),
        state="readonly", width=8, font=("Segoe UI", 11, "bold")
    ).pack(side="left", padx=(0, 8))

    if not hasattr(self, "rec_with_scene"):
        self.rec_with_scene = tk.BooleanVar(value=False)
    tk.Checkbutton(
        row0,
        text="REC + Scène",
        variable=self.rec_with_scene,
        bg=BACKGROUND,
        fg="#4ade80",
        selectcolor="#111827",
        activebackground=BACKGROUND,
        activeforeground="#86efac",
        font=("Segoe UI", 10, "bold"),
        cursor="hand2",
    ).pack(side="left")

    saved_config = APCmini_config.read_config()
    in_ch = int(saved_config.get("audio_input_channels", 1))
    self.quick_in_mode_var = tk.StringVar(value="Mono" if in_ch == 1 else "Stéréo")
    if hasattr(self, "_get_compatible_input_ports"):
        self.input_ports_list = self._get_compatible_input_ports(saved_config, in_ch)
    else:
        self.input_ports_list = get_asio_mono_input_ports() if in_ch == 1 else get_asio_input_ports()
    input_names = [p["name"] for p in self.input_ports_list]
    self.quick_input_var = tk.StringVar(
        value=saved_config.get("audio_input_device") or (input_names[0] if input_names else "")
    )

    default_lat = max(0, min(300, int(saved_config.get("rec_latency_ms", 20))))
    self.rec_latency_ms = tk.IntVar(value=default_lat)
    if getattr(self, "audio_engine", None) is not None:
        self.audio_engine.set_rec_latency_ms(default_lat)

    def _on_rec_latency_changed(*_args):
        try:
            val = max(0, min(300, int(self.rec_latency_ms.get())))
        except (ValueError, tk.TclError):
            return
        if getattr(self, "audio_engine", None) is not None:
            self.audio_engine.set_rec_latency_ms(val)
        try:
            cfg = APCmini_config.read_config()
            cfg["rec_latency_ms"] = val
            APCmini_config.write_config(cfg)
        except Exception:
            pass
        if hasattr(self, "status"):
            self.status.config(text=f"Compensation latence REC : {val} ms", fg="#38bdf8")

    self.rec_latency_ms.trace_add("write", _on_rec_latency_changed)

    import APCmini_clips
    import APCmini_metronome

    def _on_key_tap(event):
        if isinstance(event.widget, (tk.Entry, tk.Spinbox, ttk.Combobox)):
            return
        APCmini_metronome.tap_tempo(self)

    self.root.bind("<KeyPress-t>", _on_key_tap)
    self.root.bind("<KeyPress-T>", _on_key_tap)

    ############# Bloc Ligne 1 : Boutons WARP (Page active) + WARP ALL (4 Pages) + Entrée Audio #############
    warp_btns_frame = tk.Frame(top_grid, bg=BACKGROUND)
    warp_btns_frame.grid(row=1, column=0, sticky="w", padx=(0, 8), pady=3)

    self.warp_sync_btn = tk.Button(
        warp_btns_frame,
        text="⚡ WARP",
        width=8,
        command=lambda: APCmini_clips.rewarp_all_clips(self),
        bg="#374151",
        fg=WHITE,
        activebackground="#dc2626",
        activeforeground=WHITE,
        font=("Segoe UI", 9, "bold"),
        pady=2,
        cursor="hand2",
    )
    self.warp_sync_btn.pack(side="left", padx=(0, 4))

    self.warp_all_btn = tk.Button(
        warp_btns_frame,
        text="⚡ WARP ALL",
        width=11,
        command=lambda: APCmini_clips.rewarp_all_pages_clips(self),
        bg="#374151",
        fg=WHITE,
        activebackground="#dc2626",
        activeforeground=WHITE,
        font=("Segoe UI", 9, "bold"),
        pady=2,
        cursor="hand2",
    )
    self.warp_all_btn.pack(side="left")

    APCmini_clips.update_warp_buttons_state(self)

    in_group = tk.Frame(top_grid, bg=BACKGROUND)
    in_group.grid(row=1, column=1, columnspan=3, sticky="e", padx=(0, 8), pady=3)

    tk.Label(in_group, text="IN :", bg=BACKGROUND, fg=WHITE, font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 4))

    self.quick_in_box = ttk.Combobox(
        in_group,
        textvariable=self.quick_input_var,
        values=input_names,
        state="readonly", width=26, font=("Segoe UI", 9, "bold")
    )
    self.quick_in_box.pack(side="left", padx=(0, 4))
    self.quick_in_box.bind("<<ComboboxSelected>>", self.on_quick_input_change)

    self.quick_in_mode_box = ttk.Combobox(
        in_group,
        textvariable=self.quick_in_mode_var,
        values=("Mono", "Stéréo"),
        state="readonly", width=6, font=("Segoe UI", 9, "bold")
    )
    self.quick_in_mode_box.pack(side="left", padx=(0, 8))
    self.quick_in_mode_box.bind("<<ComboboxSelected>>", self.on_quick_input_mode_change)

    tk.Label(in_group, text="LAT :", bg=BACKGROUND, fg="#38bdf8", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 2))
    self.lat_spinbox = tk.Spinbox(
        in_group,
        from_=0, to=300, increment=5,
        textvariable=self.rec_latency_ms,
        command=_on_rec_latency_changed,
        width=4, font=("Segoe UI", 9, "bold"),
    )
    self.lat_spinbox.pack(side="left", padx=(0, 2))
    tk.Label(in_group, text="ms", bg=BACKGROUND, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 8))

    tk.Label(in_group, text="LEVEL :", bg=BACKGROUND, fg=WHITE, font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 4))
    self.input_meter = ttk.Progressbar(in_group, orient="horizontal", mode="determinate", maximum=100, length=115)
    self.input_meter.pack(side="left")

    self.record_button = tk.Button(
        top_grid, text="⏺ CHOISIR UN PAD", command=self.start_pad_selection,
        bg="#c01616", fg=WHITE, activebackground="#b91c1c", activeforeground=WHITE,
        font=("Segoe UI", 10, "bold"), width=18,
    )
    self.record_button.grid(row=1, column=4, sticky="ew", pady=3)

    ############# Bloc Ligne 2 : Mesures/Temps + Sélecteur PAGE A/B/C/D + PRESET #############
    beat_left = tk.Frame(top_grid, bg=BACKGROUND)
    beat_left.grid(row=2, column=0, columnspan=2, sticky="w", pady=3)

    self.bar_counter_label = tk.Label(
        beat_left, text="MESURE : -   |   TEMPS : -", width=22, anchor="center",
        bg="#1f2937", fg="#38bdf8", font=("Segoe UI", 10, "bold"),
        pady=2, relief="ridge", bd=1
    )
    self.bar_counter_label.pack(side="left", padx=(0, 8))
    self.bar_counter_label.configure(cursor="hand2")
    self.bar_counter_label.bind("<Double-Button-1>", self.reset_clock_counter)

    self.beat_leds_frame = tk.Frame(beat_left, bg=BACKGROUND)
    self.beat_leds_frame.pack(side="left", padx=(0, 12))
    self.beat_led_labels = []
    self._last_beat_led_count = 0
    rebuild_beat_leds(self, self.beats_per_bar())

    import APCmini_pages
    page_bar = APCmini_pages.build_page_selector(self, beat_left)
    page_bar.pack(side="left", padx=(4, 0))

    tk.Label(top_grid, text="PRESET :", bg=BACKGROUND, fg=WHITE, font=("Segoe UI", 11, "bold")).grid(row=2, column=2, sticky="e", padx=(0, 6), pady=3)
    self.preset_var = tk.StringVar()
    self.preset_combo = ttk.Combobox(
        top_grid, textvariable=self.preset_var, state="readonly",
        width=20, font=("Segoe UI", 10, "bold")
    )
    self.preset_combo.grid(row=2, column=3, sticky="ew", padx=(0, 10), pady=3)
    self.preset_combo.bind("<<ComboboxSelected>>", lambda e: APCmini_presets.load_mix_preset(self, e))
    # [MISTER_ED_PRESET_RCLICK_V10_START]
    def _ask_delete_preset_item(preset_name):
        name = str(preset_name or "").strip()
        if not name or name == APCmini_presets.DEFAULT_BLANK_PRESET:
            return
        try:
            self.root.tk.call("ttk::combobox::Unpost", str(self.preset_combo))
        except Exception:
            pass
        self.root.after(
            10,
            lambda n=name: APCmini_presets.delete_mix_preset(self, target_name=n),
        )

    def _tcl_preset_rclick(widget_path, y_str):
        try:
            w_str = str(widget_path)
            if not w_str.startswith(f"{self.preset_combo}.popdown"):
                return ""
            idx_raw = self.root.tk.call(w_str, "nearest", int(float(y_str)))
            idx = int(idx_raw)
            if idx < 0:
                return ""
            item_name = str(self.root.tk.call(w_str, "get", idx)).strip()
            _ask_delete_preset_item(item_name)
            return "break"
        except Exception:
            return ""

    _tcl_cb_name = self.root.register(_tcl_preset_rclick)
    self.root.tk.eval(
        f"bind ComboboxListbox <ButtonPress-3> {{ if {{[{_tcl_cb_name} %W %y] eq \"break\"}} {{ break }} }}"
    )
    self.root.tk.eval(
        f"bind ComboboxListbox <ButtonRelease-3> {{ if {{[string match {self.preset_combo}.popdown* %W]}} {{ break }} }}"
    )
    # [MISTER_ED_PRESET_RCLICK_V10_END]

    preset_btns = tk.Frame(top_grid, bg=BACKGROUND)
    preset_btns.grid(row=2, column=4, sticky="ew", pady=3)

    tk.Button(
        preset_btns, text="▶", command=self.load_mix_preset,
        bg="#16a34a", fg=WHITE, font=("Segoe UI", 10, "bold"), width=3
    ).pack(side="left", padx=(0, 4))

    tk.Button(
        preset_btns, text="💾 Sauver", command=self.save_mix_preset,
        bg="#1d4ed8", fg=WHITE, font=("Segoe UI", 9, "bold"), padx=6
    ).pack(side="left", padx=(0, 4))

    tk.Button(
        preset_btns, text="🆕", command=lambda: APCmini_presets.clear_grid_preset(self),
        bg="#4b5563", fg=WHITE, font=("Segoe UI", 9, "bold"), width=3
    ).pack(side="left", padx=(0, 4))

    tk.Button(
        preset_btns, text="🗑", command=self.delete_mix_preset,
        bg="#991b1b", fg=WHITE, font=("Segoe UI", 9, "bold"), width=3
    ).pack(side="left")

    last_p = getattr(self, "_current_loaded_preset", None)
    APCmini_presets.refresh_preset_list(self, select_name=last_p)

def rebuild_beat_leds(self, count):
    if count == self._last_beat_led_count:
        return
    for lbl in self.beat_led_labels:
        lbl.destroy()
    self.beat_led_labels = []
    self._last_beat_led_count = count

    for i in range(count):
        lbl = tk.Label(
            self.beat_leds_frame,
            text=str(i + 1),
            width=3,
            height=1,
            bg="#1f2937",
            fg="#6b7280",
            font=("Segoe UI", 10, "bold"),
            relief="solid",
            bd=1,
        )
        lbl.pack(side="left", padx=2)
        self.beat_led_labels.append(lbl)

def update_beat_display(self, beat_index, is_countdown=False, remaining=0, neg_bar=None):
    if not hasattr(self, "beat_led_labels"):
        return
    bpb = self.beats_per_bar()
    rebuild_beat_leds(self, bpb)

    bar_num = (beat_index // bpb) + 1
    beat_in_bar = beat_index % bpb

    if is_countdown:
        bar_str = f"{neg_bar}" if neg_bar is not None else f"-{remaining}"
        self.bar_counter_label.config(
            text=f"MESURE : {bar_str}   |   TEMPS : {beat_in_bar + 1}/{bpb}",
            fg="#fbbf24",
        )
    else:
        self.bar_counter_label.config(
            text=f"MESURE : {bar_num:02d}   |   TEMPS : {beat_in_bar + 1}/{bpb}",
            fg="#38bdf8",
        )

    for i, lbl in enumerate(self.beat_led_labels):
        if i == beat_in_bar:
            color = "#f59e0b" if is_countdown else ("#ef4444" if i == 0 else "#22c55e")
            lbl.config(bg=color, fg="#111827")
        else:
            lbl.config(bg="#1f2937", fg="#6b7280")

def reset_beat_display(self):
    if not hasattr(self, "beat_led_labels"):
        return
    self.bar_counter_label.config(text="MESURE : -   |   TEMPS : -", fg="#38bdf8")
    for lbl in self.beat_led_labels:
        lbl.config(bg="#1f2937", fg="#6b7280")
