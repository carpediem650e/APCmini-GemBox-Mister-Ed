# ==============================================================================
# Programme          : APCmini_presets.py
# Chef de Projet     : Mister Ed'
# Assistant en chef  : Gemini
# Rôle               : Sauvegarde et rappel complet des presets 4 pages (A..D =
#                      256 pads) avec résolution automatique des chemins
#                      relatifs/absolus, cache Warp et console de mixage.
# ==============================================================================

import json
from pathlib import Path
import re
import shutil
import tkinter as tk
from tkinter import messagebox, simpledialog
import soundfile as sf

from APCmini_clips import load_audio_buffer
from APCmini_config import BASE_DIR, SCENES, TRACKS

PRESETS_FILE = BASE_DIR / "presets.json"
PRESET_BANKS_DIR = BASE_DIR / "preset_banks"
DEFAULT_BLANK_PRESET = "- Preset -"

def _read_presets_file() -> dict:
    try:
        data = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}

def _write_presets_file(presets: dict) -> bool:
    try:
        PRESETS_FILE.write_text(
            json.dumps(presets, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return True
    except OSError as error:
        messagebox.showerror("Erreur de sauvegarde", str(error))
        return False

def _safe_folder_name(name: str) -> str:
    """Nettoie un nom de preset pour en faire un nom de dossier Windows valide et non réservé."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name)).strip().rstrip(".")
    if not cleaned:
        cleaned = "preset_sans_nom"
    reserved_win = {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    }
    if cleaned.upper() in reserved_win:
        cleaned = f"{cleaned}_set"
    return cleaned

def get_preset_names() -> list[str]:
    return sorted(_read_presets_file().keys(), key=str.casefold)

def refresh_preset_list(self, select_name=None):
    names = [DEFAULT_BLANK_PRESET] + get_preset_names()
    if hasattr(self, "preset_combo"):
        self.preset_combo["values"] = names
    if hasattr(self, "preset_var"):
        if select_name and select_name in names:
            self.preset_var.set(select_name)
        elif self.preset_var.get() not in names:
            self.preset_var.set(DEFAULT_BLANK_PRESET)

def save_mix_preset(self, initial_name=None):
    """Sauvegarde les 4 pages (A, B, C, D = jusqu'à 256 pads) en préservant les buffers originaux."""
    import APCmini_pages

    APCmini_pages._save_current_bank_scalars(self)

    if initial_name is not None:
        current = str(initial_name).strip()
    else:
        current = (
            self.preset_combo.get().strip()
            if hasattr(self, "preset_combo")
            else (self.preset_var.get().strip() if hasattr(self, "preset_var") else "")
        )
    if current == DEFAULT_BLANK_PRESET:
        current = ""

    name = simpledialog.askstring(
        "Sauvegarder un Preset complet (4 Pages + Mixage)",
        "Nom du Preset / Set :",
        initialvalue=current,
        parent=self.root,
    )
    if name is None:
        return
    name = name.strip()
    if not name or name == DEFAULT_BLANK_PRESET:
        self.status.config(text="Nom de preset invalide.", fg="#fbbf24")
        return

    presets = _read_presets_file()
    if name in presets and name != current:
        if not messagebox.askyesno(
            "Écraser le preset ?",
            f"Un preset nommé « {name} » existe déjà.\nVeux-tu le remplacer ?",
            parent=self.root,
        ):
            return

    bank_dir = PRESET_BANKS_DIR / _safe_folder_name(name)
    if bank_dir.exists():
        shutil.rmtree(bank_dir, ignore_errors=True)
    bank_dir.mkdir(parents=True, exist_ok=True)

    sr = self.audio_engine.samplerate if getattr(self, "audio_engine", None) else 44100
    pages_payload = []
    total_pads_saved = 0
    total_warped_saved = 0

    for p_idx in range(APCmini_pages.NUM_PAGES):
        bank = self.page_banks[p_idx]
        p_warped = bank["warped_pads"]
        p_applied = bank["applied_warp_bpms"]
        p_pad_map = {}

        for (track, scene), src_path in bank["clip_paths"].items():
            if src_path and Path(src_path).exists():
                prefix = f"P{p_idx + 1}_" if p_idx > 0 else ""
                clean_stem = re.sub(r"^(?:(?:P\d+_)?S\d+\+T\d+_)+", "", Path(src_path).stem, flags=re.IGNORECASE)
                if not clean_stem:
                    clean_stem = Path(src_path).stem

                raw_src = (
                    bank["raw_sounds"][track][scene]
                    if bank["raw_sounds"][track][scene] is not None
                    else bank["sounds"][track][scene]
                )
                if raw_src is not None:
                    dest_file = bank_dir / f"{prefix}S{scene + 1}+T{track + 1}_{clean_stem}.wav"
                    sf.write(str(dest_file), raw_src, sr, subtype="FLOAT")
                else:
                    dest_file = bank_dir / f"{prefix}S{scene + 1}+T{track + 1}_{clean_stem}{Path(src_path).suffix.lower()}"
                    shutil.copyfile(str(src_path), str(dest_file))

                p_pad_map[f"{track},{scene}"] = str(dest_file)

        p_warped_list = [f"{t},{s}" for (t, s) in sorted(p_warped) if f"{t},{s}" in p_pad_map]
        p_bpms_dict = {
            f"{t},{s}": float(v)
            for (t, s), v in bank["clip_bpms"].items()
            if f"{t},{s}" in p_pad_map and v is not None
        }
        p_applied_dict = {
            f"{t},{s}": float(v)
            for (t, s), v in p_applied.items()
            if f"{t},{s}" in p_pad_map and v is not None
        }

        total_pads_saved += len(p_pad_map)
        total_warped_saved += len(p_warped_list)

        pages_payload.append({
            "pad_map": p_pad_map,
            "scene_bpms": list(bank.get("scene_bpms", [])),
            "warped_pads": p_warped_list,
            "clip_bpms": p_bpms_dict,
            "applied_warp_bpms": p_applied_dict,
            "scene_follow_enabled": bool(bank.get("scene_follow_enabled", False)),
            "scene_follow_actions": {str(k): v for k, v in bank.get("scene_follow_actions", {}).items()},
        })

    page_a = pages_payload[0]
    presets[name] = {
        "bank_dir": str(bank_dir),
        "pages": pages_payload,
        "active_page": 0,
        "pad_map": page_a["pad_map"],
        "warped_pads": page_a["warped_pads"],
        "clip_bpms": page_a["clip_bpms"],
        "applied_warp_bpms": page_a["applied_warp_bpms"],
        "scene_follow_enabled": page_a["scene_follow_enabled"],
        "scene_follow_actions": page_a["scene_follow_actions"],
        "track_volume": list(self.track_volume),
        "track_pan": list(self.track_pan),
        "track_send": list(self.track_send),
        "track_reverb": list(getattr(self, "track_reverb", [0.0] * TRACKS)),
        "track_delay_ms": list(self.track_delay_ms),
        "track_muted": list(self.track_muted),
        "track_solo": list(self.track_solo),
        "master_volume": float(self.master_volume),
        "bpm": int(self.bpm.get()),
        "time_signature": str(self.time_signature.get()),
    }

    if _write_presets_file(presets):
        self._current_loaded_preset = name
        from APCmini_clips import save_session_warp_state
        save_session_warp_state(self)
        APCmini_pages.mark_set_dirty(self, False)
        APCmini_pages.refresh_page_buttons(self)
        refresh_preset_list(self, select_name=name)
        self.status.config(
            text=f"Preset « {name} » sauvegardé ({total_pads_saved} pads sur 4 pages, {total_warped_saved} warpés)",
            fg="#86efac",
        )

def load_mix_preset(self, event=None):
    """Restaure les 4 pages (A, B, C, D), propose de sauver si modifié, recalcule le Warp et positionne sur Page A."""
    import APCmini_pages
    import APCmini_clips
    from APCmini_warp import detect_clip_bpm, time_stretch_wsola

    name = ""
    if hasattr(self, "preset_combo"):
        try:
            name = self.preset_combo.get().strip()
        except Exception:
            name = ""
    if not name and event is not None and getattr(event, "widget", None) is not None:
        name = event.widget.get().strip()
    if not name and hasattr(self, "preset_var"):
        name = self.preset_var.get().strip()

    if not name:
        return

    if hasattr(self, "preset_var"):
        self.preset_var.set(name)

    if name == DEFAULT_BLANK_PRESET:
        APCmini_pages.ensure_pages_initialized(self)
        has_any = any(
            self.page_banks[p]["sounds"][t][s] is not None
            for p in range(APCmini_pages.NUM_PAGES)
            for t in range(TRACKS)
            for s in range(SCENES)
        ) or any(
            self.sounds[t][s] is not None
            for t in range(TRACKS) for s in range(SCENES)
        )
        if getattr(self, "_current_loaded_preset", None) is None and not has_any:
            return
        if not messagebox.askyesno(
            "Nouveau Set Vierge ?",
            "Vider les 4 pages et réinitialiser la console pour un nouveau set vierge ?",
            parent=self.root,
        ):
            prev_p = getattr(self, "_current_loaded_preset", None) or DEFAULT_BLANK_PRESET
            refresh_preset_list(self, select_name=prev_p)
            return

        clear_grid_preset(self, ask_confirm=False)
        return

    if event is not None and getattr(self, "_current_loaded_preset", None) == name:
        self.status.config(
            text=f"Le preset « {name} » est déjà chargé (clique sur ↻ pour le réinitialiser).",
            fg="#38bdf8",
        )
        return

    def _has_unsaved_changes() -> bool:
        if getattr(self, "_set_dirty", False):
            return True
        prev = getattr(self, "_current_loaded_preset", None)
        if not prev:
            return False
        saved = _read_presets_file().get(prev)
        if not isinstance(saved, dict):
            return False
        saved_pages = saved.get("pages") or [saved]
        APCmini_pages.ensure_pages_initialized(self)
        for p_idx in range(APCmini_pages.NUM_PAGES):
            bank = self.page_banks[p_idx]
            cur_keys = {f"{t},{s}" for (t, s), p in bank["clip_paths"].items() if p}
            cur_warped = {f"{t},{s}" for (t, s) in bank.get("warped_pads", set()) if f"{t},{s}" in cur_keys}
            ref = saved_pages[p_idx] if p_idx < len(saved_pages) else {}
            ref_keys = set((ref.get("pad_map") or {}).keys())
            ref_warped = set(ref.get("warped_pads") or [])
            if cur_keys != ref_keys or cur_warped != ref_warped:
                return True
        return False

    if _has_unsaved_changes():
        prev_name = getattr(self, "_current_loaded_preset", None)
        label_prev = f"« {prev_name} »" if prev_name else "actuel"
        choice = messagebox.askyesnocancel(
            "Modifications non sauvegardées",
            f"Le set {label_prev} contient des modifications non sauvegardées.\n\n"
            f"Veux-tu les sauvegarder avant de charger « {name} » ?",
            parent=self.root,
        )
        if choice is None:
            refresh_preset_list(self, select_name=prev_name or DEFAULT_BLANK_PRESET)
            return
        if choice is True:
            save_mix_preset(self, initial_name=prev_name or "")
            if _has_unsaved_changes():
                refresh_preset_list(
                    self,
                    select_name=getattr(self, "_current_loaded_preset", None) or DEFAULT_BLANK_PRESET,
                )
                return

    if hasattr(self, "preset_var"):
        self.preset_var.set(name)
    if hasattr(self, "preset_combo"):
        self.preset_combo.set(name)

    presets = _read_presets_file()
    data = presets.get(name)
    if not isinstance(data, dict):
        self.status.config(text=f"Preset introuvable : {name}", fg="#f87171")
        return

    if "bpm" in data and data["bpm"] is not None:
        self._scene_driven_bpm_change = True
        try:
            self.bpm.set(int(data["bpm"]))
            if hasattr(self, "on_bpm_changed"):
                self.on_bpm_changed()
        finally:
            self._scene_driven_bpm_change = False
    if "time_signature" in data and data["time_signature"]:
        self.time_signature.set(str(data["time_signature"]))

    self.status.config(
        text=f"⏳ Chargement du preset « {name} » ({self.bpm.get()} BPM)...",
        fg="#fbbf24",
    )
    self.root.config(cursor="watch")

    loading_win = tk.Toplevel(self.root)
    loading_win.overrideredirect(True)
    loading_win.attributes("-topmost", True)
    loading_win.configure(
        bg="#1f2937", padx=24, pady=16,
        highlightthickness=2, highlightbackground="#38bdf8",
        cursor="watch",
    )
    tk.Label(
        loading_win, text=f"⏳ Chargement du preset « {name} »",
        bg="#1f2937", fg="#ffffff", font=("Segoe UI", 11, "bold"),
        cursor="watch",
    ).pack(pady=(0, 6))
    progress_lbl = tk.Label(
        loading_win, text="Préparation des fichiers audio...",
        bg="#1f2937", fg="#fbbf24", font=("Segoe UI", 10), cursor="watch",
    )
    progress_lbl.pack()

    try:
        import APCmini_dialogs
        APCmini_dialogs.center_on_parent(loading_win, self.root)
    except Exception:
        pass
    self.root.update()

    try:
        self.stop_all()

        self.clips_dir.mkdir(parents=True, exist_ok=True)
        for existing in self.clips_dir.iterdir():
            if existing.is_file() and re.match(r"^(?:P\d+_)?S\d+\+T\d+_", existing.name, flags=re.IGNORECASE):
                try:
                    existing.unlink()
                except OSError:
                    pass

        APCmini_pages.reset_all_pages(self)
        import APCmini_undo
        APCmini_undo.clear_history(self)

        pages_list = data.get("pages")
        if not isinstance(pages_list, list) or len(pages_list) == 0:
            pages_list = [{
                "pad_map": data.get("pad_map", {}),
                "warped_pads": data.get("warped_pads", []),
                "clip_bpms": data.get("clip_bpms", {}),
                "applied_warp_bpms": data.get("applied_warp_bpms", {}),
                "scene_follow_enabled": data.get("scene_follow_enabled", False),
                "scene_follow_actions": data.get("scene_follow_actions", {}),
            }]

        target_sr = self.audio_engine.samplerate if getattr(self, "audio_engine", None) else 44100
        target_bpm = float(self.bpm.get())
        loaded_count = 0
        bank_fallback_dir = PRESET_BANKS_DIR / _safe_folder_name(name)
        saved_bank_dir = Path(data["bank_dir"]) if data.get("bank_dir") else bank_fallback_dir

        from concurrent.futures import ThreadPoolExecutor
        tasks = []
        for p_idx, p_data in enumerate(pages_list[:APCmini_pages.NUM_PAGES]):
            bank = self.page_banks[p_idx]
            _loaded_sb = p_data.get("scene_bpms")
            if isinstance(_loaded_sb, list) and len(_loaded_sb) == SCENES:
                bank["scene_bpms"] = [max(40, min(240, int(round(float(x))))) for x in _loaded_sb]
            bank["scene_follow_enabled"] = bool(p_data.get("scene_follow_enabled", False))
            raw_fa = p_data.get("scene_follow_actions", {})
            bank["scene_follow_actions"] = {int(k): v for k, v in raw_fa.items()} if isinstance(raw_fa, dict) else {}
            p_warped = set(p_data.get("warped_pads", []))
            p_bpms = p_data.get("clip_bpms", {})
            p_applied = p_data.get("applied_warp_bpms", {})
            sc_bpms = bank.get("scene_bpms")
            for key_str, saved_file_str in p_data.get("pad_map", {}).items():
                saved_file = Path(saved_file_str)
                if not saved_file.is_file():
                    cand1 = bank_fallback_dir / saved_file.name
                    cand2 = saved_bank_dir / saved_file.name
                    if cand1.is_file():
                        saved_file = cand1
                    elif cand2.is_file():
                        saved_file = cand2
                    else:
                        continue
                try:
                    t_str, s_str = key_str.split(",")
                    track, scene = int(t_str), int(s_str)
                except ValueError:
                    continue
                if 0 <= track < TRACKS and 0 <= scene < SCENES:
                    pad_tgt = float(sc_bpms[scene]) if isinstance(sc_bpms, list) and scene < len(sc_bpms) else target_bpm
                    tasks.append((p_idx, track, scene, key_str, saved_file, key_str in p_warped, p_bpms.get(key_str), p_applied.get(key_str), pad_tgt))

        def _load_one_preset_pad(item):
            p_idx, track, scene, key_str, saved_file, is_w, src_hint, app_hint, pad_tgt = item
            clean_stem = re.sub(r"^(?:(?:P\d+_)?S\d+\+T\d+_)+", "", saved_file.stem, flags=re.IGNORECASE) or saved_file.stem
            prefix = f"P{p_idx + 1}_" if p_idx > 0 else ""
            dest = self.clips_dir / f"{prefix}S{scene + 1}+T{track + 1}_{clean_stem}{saved_file.suffix.lower()}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(str(saved_file), str(dest))
            raw_buf = load_audio_buffer(dest, target_sr)
            src_b = float(src_hint) if src_hint is not None else detect_clip_bpm(raw_buf, target_sr, filename=saved_file.name)
            play_buf = raw_buf
            cached = None
            app_out = float(app_hint) if app_hint is not None else None
            if is_w:
                if abs(src_b - pad_tgt) >= 0.2:
                    play_buf = time_stretch_wsola(raw_buf, target_sr, src_b / pad_tgt, source_bpm=src_b, target_bpm=pad_tgt)
                cached = (src_b, pad_tgt, play_buf)
                app_out = pad_tgt
            return (p_idx, track, scene, dest, raw_buf, play_buf, src_b, is_w, cached, app_out)

        if tasks:
            progress_lbl.config(text=f"Chargement parallele de {len(tasks)} clip(s)...")
            loading_win.update_idletasks()
            with ThreadPoolExecutor(max_workers=min(4, len(tasks))) as pool:
                results = list(pool.map(_load_one_preset_pad, tasks))
            for p_idx, track, scene, dest, raw_buf, play_buf, src_b, is_w, cached, app_out in results:
                bank = self.page_banks[p_idx]
                bank["raw_sounds"][track][scene] = raw_buf
                bank["sounds"][track][scene] = play_buf
                bank["clip_paths"][(track, scene)] = dest
                bank["clip_bpms"][(track, scene)] = src_b
                if is_w:
                    bank["warped_pads"].add((track, scene))
                if cached is not None:
                    bank["_warped_cache"][(track, scene)] = cached
                if app_out is not None:
                    bank["applied_warp_bpms"][(track, scene)] = app_out
                loaded_count += 1

        progress_lbl.config(text="Mise à jour de la grille et de l'APC Mini MK2...")
        loading_win.update()

        def _fit_list(values, default_val):
            lst = list(values) if isinstance(values, list) else []
            return (lst + [default_val] * TRACKS)[:TRACKS]

        self.track_volume = [float(v) for v in _fit_list(data.get("track_volume"), 0.8)]
        self.track_pan = [float(v) for v in _fit_list(data.get("track_pan"), 0.0)]
        self.track_send = [float(v) for v in _fit_list(data.get("track_send"), 0.0)]
        self.track_reverb = [float(v) for v in _fit_list(data.get("track_reverb"), 0.0)]
        self.track_delay_ms = [int(v) for v in _fit_list(data.get("track_delay_ms"), 180)]
        self.track_muted = [bool(v) for v in _fit_list(data.get("track_muted"), False)]
        self.track_solo = [bool(v) for v in _fit_list(data.get("track_solo"), False)]
        self.master_volume = float(data.get("master_volume", 0.8))

        for track in range(TRACKS):
            if self.audio_engine is not None:
                self.audio_engine.set_track_delay(track, self.track_delay_ms[track])
        self.update_all_volumes()

        self.sync_faders_to_mode()
        if hasattr(self, "master_scale"):
            self.master_scale.set(round(self.master_volume * 127))
        if hasattr(self, "refresh_track_headers"):
            self.refresh_track_headers()
        if hasattr(self, "update_hardware_track_leds"):
            self.update_hardware_track_leds()

        APCmini_pages._apply_bank_to_app(self, 0)
        APCmini_pages.refresh_page_buttons(self)

        self._fader_picked_up = [False] * TRACKS
        self._current_loaded_preset = name
        refresh_preset_list(self, select_name=name)

        APCmini_clips.save_session_warp_state(self)
        APCmini_pages.mark_set_dirty(self, False)
        APCmini_clips.update_warp_buttons_state(self)

        unsynced = sum(
            1 for p_idx in range(APCmini_pages.NUM_PAGES)
            for (t, s) in self.page_banks[p_idx]["warped_pads"]
            if self.page_banks[p_idx]["sounds"][t][s] is not None and (
                self.page_banks[p_idx]["applied_warp_bpms"].get((t, s)) is None
                or abs(float(self.page_banks[p_idx]["applied_warp_bpms"][(t, s)]) - __import__('APCmini_pads').get_scene_target_bpm(self, s, p_idx)) >= 0.2
            )
        )
        import APCmini_pads
        APCmini_pads.sync_scene_bpm_widgets(self)
        bpm_display = int(self.bpm.get())
        if unsynced > 0:
            self.status.config(
                text=f"Preset « {name} » ({bpm_display} BPM, {loaded_count} pads) - {unsynced} clip(s) W rouge.",
                fg="#fbbf24",
            )
        else:
            self.status.config(
                text=f"Preset « {name} » chargé ({bpm_display} BPM, {loaded_count} pads sur 4 pages) - Page A",
                fg="#86efac",
            )
    finally:
        try:
            loading_win.destroy()
        except Exception:
            pass
        self.root.config(cursor="")

# [MISTER_ED_PRESET_RCLICK_V9_START]
def delete_mix_preset(self, target_name=None):
    if target_name is not None:
        name = str(target_name).strip()
    else:
        name = (
            self.preset_combo.get().strip()
            if hasattr(self, "preset_combo")
            else (self.preset_var.get().strip() if hasattr(self, "preset_var") else "")
        )
    if not name or name == DEFAULT_BLANK_PRESET:
        return
    presets = _read_presets_file()
    if name not in presets:
        return

    is_loaded = getattr(self, "_current_loaded_preset", None) == name
    prompt = (
        f"Supprimer d\u00e9finitivement le preset \u00ab {name} \u00bb et vider les 4 pages ?"
        if is_loaded
        else f"Supprimer d\u00e9finitivement le preset \u00ab {name} \u00bb de la liste ?"
    )
    if not messagebox.askyesno(
        "Supprimer le preset ?",
        prompt,
        parent=self.root,
    ):
        return

    data = presets.pop(name, {})
    bank_dir = data.get("bank_dir")
    if bank_dir and Path(bank_dir).exists():
        shutil.rmtree(bank_dir, ignore_errors=True)

    if _write_presets_file(presets):
        if is_loaded:
            clear_grid_preset(self, ask_confirm=False)
            self.status.config(text=f"Preset \u00ab {name} \u00bb supprim\u00e9 et grille nettoy\u00e9e.", fg="#fbbf24")
        else:
            cur_loaded = getattr(self, "_current_loaded_preset", None)
            refresh_preset_list(self, select_name=cur_loaded or DEFAULT_BLANK_PRESET)
            self.status.config(text=f"Preset \u00ab {name} \u00bb supprim\u00e9 de la liste.", fg="#fbbf24")
# [MISTER_ED_PRESET_RCLICK_V9_END]

def clear_grid_preset(self, ask_confirm: bool = True):
    """Vide complètement les 4 pages (A, B, C, D = 256 pads), réinitialise les effets et remet sur - Preset -."""
    import APCmini_undo
    APCmini_undo.clear_history(self)
    import APCmini_pages
    import APCmini_clips

    if ask_confirm:
        if not messagebox.askyesno(
            "Nouvelle grille vierge (4 Pages)",
            "Vider tous les pads des 4 pages (A, B, C, D) et réinitialiser les effets ?\n(Tes presets sauvegardés ne seront pas supprimés.)",
            parent=self.root,
        ):
            return

    self.stop_all()
    if hasattr(self, "audio_engine") and self.audio_engine is not None:
        try:
            self.audio_engine.stop_metronome()
        except Exception:
            pass

    self.track_send = [0.0] * TRACKS
    self.track_reverb = [0.0] * TRACKS
    self.update_all_volumes()
    if hasattr(self, "sync_faders_to_mode"):
        self.sync_faders_to_mode()

    if hasattr(self, "pad_colors"):
        self.pad_colors.clear()
    if hasattr(self, "pad_play_modes"):
        self.pad_play_modes.clear()

    if hasattr(self, "clips_dir") and self.clips_dir.exists():
        for existing in self.clips_dir.iterdir():
            if existing.is_file() and re.match(r"^(?:P\d+_)?S\d+\+T\d+_", existing.name, flags=re.IGNORECASE):
                try:
                    existing.unlink()
                except OSError:
                    pass

    APCmini_pages.reset_all_pages(self)
    APCmini_pages._apply_bank_to_app(self, 0)
    self._current_loaded_preset = None

    APCmini_clips.update_warp_buttons_state(self)
    APCmini_clips.save_session_warp_state(self)
    APCmini_pages.mark_set_dirty(self, False)
    APCmini_pages.refresh_page_buttons(self)

    refresh_preset_list(self, select_name=DEFAULT_BLANK_PRESET)
    self.status.config(text="Grille vidée sur les 4 pages (nouveau kit vierge, effets à zéro).", fg="#93c5fd")

def step_mix_preset(self, delta: int):
    """Passe au preset précédent (-1) ou suivant (+1) dans la liste."""
    names = get_preset_names()
    if not names:
        self.status.config(text="Aucun preset sauvegardé.", fg="#fbbf24")
        return
    current = (
        self.preset_combo.get().strip()
        if hasattr(self, "preset_combo")
        else (self.preset_var.get().strip() if hasattr(self, "preset_var") else "")
    )
    if current in names:
        idx = (names.index(current) + delta) % len(names)
    else:
        idx = 0 if delta >= 0 else len(names) - 1
    target_name = names[idx]
    if hasattr(self, "preset_var"):
        self.preset_var.set(target_name)
    if hasattr(self, "preset_combo"):
        self.preset_combo.set(target_name)
    load_mix_preset(self)
