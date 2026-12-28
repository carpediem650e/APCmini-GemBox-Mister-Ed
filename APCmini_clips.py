# ==============================================================================
# Programme          : APCmini_clips.py
# Chef de Projet     : Mister Ed'
# Assistant en chef  : Gemini
# Rôle               : Moteur de clips, Warp asynchrone WSOLA, gestion des
#                      zones MultiPads, lancement de scènes synchronisé (vert
#                      garanti) et capture Master Mix WAV 24-bit.
# ==============================================================================

import gc
import re
import shutil
import tkinter as tk
from tkinter import messagebox, simpledialog
import numpy as np
import soundfile as sf

from APCmini_config import SCENES, TRACKS

def load_audio_buffer(path, target_samplerate):
    """Charge un fichier audio (.wav, .ogg, .mp3, .flac) en tableau float32 stéréo pré-chauffé en RAM."""
    data, sr = sf.read(str(path), dtype="float32", always_2d=True)

    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]

    if sr != target_samplerate and len(data) > 0:
        duration = len(data) / sr
        new_length = int(round(duration * target_samplerate))
        old_idx = np.linspace(0, len(data) - 1, num=len(data))
        new_idx = np.linspace(0, len(data) - 1, num=new_length)
        left = np.interp(new_idx, old_idx, data[:, 0])
        right = np.interp(new_idx, old_idx, data[:, 1])
        data = np.column_stack((left, right)).astype(np.float32)

    data = np.ascontiguousarray(data, dtype=np.float32)

    # Pré-chauffage mémoire Windows : force l'allocation des pages RAM physiques (1 lecture par page de 4 Ko)
    # pour éviter les défauts de pages matériels au tout premier lancement en live.
    if len(data) > 0:
        _ = float(data[::512, 0].sum())

    return data

def copy_clip(self, track, scene):
    path = self.clip_paths.get((track, scene))
    if not path or not path.exists():
        self.status.config(
            text="Ce pad ne contient aucun clip à copier.", fg="#fbbf24"
        )
        return
    self._zone_clipboard = None
    self.clip_clipboard = path
    self.status.config(text=f"Clip copié : {path.name}", fg="#86efac")

def paste_clip(self, track, scene):
    import APCmini_pages
    import APCmini_undo

    APCmini_undo.record_pads_before_change(
        self, [(track, scene)], label="Coller clip"
    )

    if paste_zone_clips(self, track, scene):
        save_session_warp_state(self)
        APCmini_pages.mark_set_dirty(self, True)
        APCmini_pages.refresh_page_buttons(self)
        return

    source = getattr(self, "clip_clipboard", None)
    if not source or not source.exists():
        self.status.config(text="Aucun clip copié.", fg="#fbbf24")
        return

    key = (track, scene)
    old_path = self.clip_paths.get(key)
    if self.sounds[track][scene] is not None:
        if not messagebox.askyesno(
            "Remplacer le clip ?",
            f"Le pad S{scene + 1} / T{track + 1} contient déjà un clip. "
            "Le remplacer ?",
            parent=self.root,
        ):
            return

    if APCmini_pages.is_pad_playing_on_current_page(self, track, scene):
        self.stop_track(track)
        self.active_scene[track] = None
        APCmini_pages.set_track_playing_page(self, track, None)

    self.clips_dir.mkdir(parents=True, exist_ok=True)
    cur_p = int(getattr(self, "current_page", 0))
    prefix = f"P{cur_p + 1}_" if cur_p > 0 else ""
    clean_stem = re.sub(
        r"^(?:(?:P\d+_)?S\d+\+T\d+_)+", "", source.stem, flags=re.IGNORECASE
    )
    if not clean_stem:
        clean_stem = source.stem
    destination = self.clips_dir / (
        f"{prefix}S{scene + 1}+T{track + 1}_{clean_stem}{source.suffix.lower()}"
    )

    try:
        if old_path and old_path.exists() and old_path != destination:
            old_path.unlink()
        if source.resolve() != destination.resolve():
            shutil.copy2(source, destination)
        buf = load_audio_buffer(destination, self.audio_engine.samplerate)
        if hasattr(self, "raw_sounds"):
            self.raw_sounds[track][scene] = buf
        self.sounds[track][scene] = buf
        self.clip_paths[key] = destination
        self.refresh_pad(track, scene)
        self.sync_hardware_leds()

        save_session_warp_state(self)
        APCmini_pages.mark_set_dirty(self, True)
        APCmini_pages.refresh_page_buttons(self)
        self.status.config(text="Clip collé sur le pad.", fg="#86efac")
    except Exception as error:
        self.status.config(
            text=f"Impossible de coller le clip : {error}", fg="#f87171"
        )

def delete_clip(self, track, scene):
    import APCmini_pages
    import APCmini_undo

    APCmini_undo.record_pads_before_change(
        self, [(track, scene)], label="Suppression clip"
    )

    key = (track, scene)
    path = self.clip_paths.get(key)
    if self.sounds[track][scene] is None and (
        not hasattr(self, "raw_sounds") or self.raw_sounds[track][scene] is None
    ):
        self.status.config(text="Ce pad est déjà vide.", fg="#fbbf24")
        return
    if not messagebox.askyesno(
        "Supprimer le clip ?",
        f"Supprimer le clip du pad S{scene + 1} / T{track + 1} ?",
        parent=self.root,
    ):
        return
    if APCmini_pages.is_pad_playing_on_current_page(self, track, scene):
        self.stop_track(track)
        self.active_scene[track] = None
        APCmini_pages.set_track_playing_page(self, track, None)
    try:
        if path and path.exists():
            path.unlink()
        self.sounds[track][scene] = None
        if hasattr(self, "raw_sounds"):
            self.raw_sounds[track][scene] = None
        self.clip_paths.pop(key, None)
        if hasattr(self, "warped_pads"):
            self.warped_pads.discard(key)
        if hasattr(self, "clip_bpms"):
            self.clip_bpms.pop(key, None)
        if hasattr(self, "applied_warp_bpms"):
            self.applied_warp_bpms.pop(key, None)
        if hasattr(self, "_warped_cache"):
            self._warped_cache.pop(key, None)
        if hasattr(self, "_active_warps"):
            self._active_warps.pop(key, None)

        save_session_warp_state(self)
        APCmini_pages.mark_set_dirty(self, True)
        APCmini_pages.refresh_page_buttons(self)

        if hasattr(self, "warp_sync_btn"):
            import APCmini_pads

            unsynced = sum(
                1
                for (t, s) in getattr(self, "warped_pads", set())
                if self.sounds[t][s] is not None
                and (
                    getattr(self, "applied_warp_bpms", {}).get((t, s)) is None
                    or abs(
                        self.applied_warp_bpms[(t, s)]
                        - APCmini_pads.get_scene_target_bpm(self, s)
                    )
                    >= 0.2
                )
            )
            self.warp_sync_btn.config(
                text="⚡ WARP !" if unsynced > 0 else "⚡ WARP",
                bg="#dc2626" if unsynced > 0 else "#374151",
                fg="#ffffff",
            )

        self.refresh_pad(track, scene)
        self.sync_hardware_leds()
        self.status.config(
            text="Clip supprimé du dossier des clips.", fg="#86efac"
        )
    except OSError as error:
        self.status.config(
            text=f"Impossible de supprimer le fichier : {error}",
            fg="#f87171",
        )

def rename_clip(self, track, scene):
    key = (track, scene)
    path = self.clip_paths.get(key)
    if not path or not path.exists():
        self.status.config(
            text="Ce pad ne contient aucun clip à renommer.", fg="#fbbf24"
        )
        return
    current_name = re.sub(
        r"^(?:P\d+_)?S\d+\+T\d+_", "", path.stem, flags=re.IGNORECASE
    )
    new_name = simpledialog.askstring(
        "Renommer le clip",
        "Nouveau nom :",
        initialvalue=current_name,
        parent=self.root,
    )
    if new_name is None:
        return
    new_name = new_name.strip()
    if not new_name:
        self.status.config(text="Le nom ne peut pas être vide.", fg="#fbbf24")
        return
    new_name = re.sub(r'[<>:"/\\|?*]', "_", new_name)
    cur_p = int(getattr(self, "current_page", 0))
    prefix = f"P{cur_p + 1}_" if cur_p > 0 else ""
    destination = self.clips_dir / (
        f"{prefix}S{scene + 1}+T{track + 1}_{new_name}{path.suffix.lower()}"
    )
    if destination.exists() and destination.resolve() != path.resolve():
        messagebox.showerror(
            "Nom déjà utilisé",
            "Un fichier portant ce nom existe déjà.",
            parent=self.root,
        )
        return
    try:
        path.rename(destination)
        self.clip_paths[key] = destination
        self.status.config(
            text=f"Clip renommé : {destination.name}", fg="#86efac"
        )
        self.refresh_pad(track, scene)
    except OSError as error:
        self.status.config(
            text=f"Impossible de renommer le fichier : {error}",
            fg="#f87171",
        )

def is_clip_oneshot(self, track, scene):
    path = self.clip_paths.get((track, scene))
    if not path:
        return False
    return "[1S]" in path.stem.upper()

def toggle_clip_loop_mode(self, track, scene):
    """Bascule un pad entre LOOP (boucle) et ONE-SHOT ([1S])."""
    key = (track, scene)
    path = self.clip_paths.get(key)
    if not path or not path.exists():
        self.status.config(text="Ce pad est vide.", fg="#fbbf24")
        return

    cur_p = int(getattr(self, "current_page", 0))
    prefix = f"P{cur_p + 1}_" if cur_p > 0 else ""
    raw_name = re.sub(
        r"^(?:P\d+_)?S\d+\+T\d+_", "", path.stem, flags=re.IGNORECASE
    )
    if "[1S]" in raw_name.upper():
        new_name = re.sub(r"\[1S\]\s*", "", raw_name, flags=re.IGNORECASE).strip()
        mode_label = "LOOP (boucle)"
    else:
        new_name = f"[1S] {raw_name}"
        mode_label = "ONE-SHOT (lecture unique)"

    destination = (
        self.clips_dir
        / f"{prefix}S{scene + 1}+T{track + 1}_{new_name}{path.suffix.lower()}"
    )
    try:
        path.rename(destination)
        self.clip_paths[key] = destination
        self.refresh_pad(track, scene)
        self.status.config(
            text=f"Pad S{scene + 1}/T{track + 1} passé en {mode_label}",
            fg="#86efac",
        )
    except OSError as error:
        self.status.config(
            text=f"Impossible de modifier le mode : {error}", fg="#f87171"
        )

def reload_clips(self):
    import APCmini_pages

    if getattr(self, "_set_dirty", False):
        cur_name = getattr(self, "_current_loaded_preset", None)
        label_set = f"le preset « {cur_name} »" if cur_name else "la grille actuelle"
        if not messagebox.askyesno(
            "Modifications non sauvegardées",
            f"Des modifications non sauvegardées sont présentes sur {label_set}.\n\n"
            "Recharger les clips va écraser ces changements.\n"
            "Veux-tu continuer ?",
            parent=self.root,
        ):
            return

    self.stop_all()
    self.sounds = [[None for _ in range(SCENES)] for _ in range(TRACKS)]
    self.raw_sounds = [[None for _ in range(SCENES)] for _ in range(TRACKS)]
    self.clip_paths.clear()
    self.clip_bpms = {}
    self.load_clips()
    for track in range(TRACKS):
        for scene in range(SCENES):
            self.refresh_pad(track, scene)
    self.sync_hardware_leds()
    APCmini_pages.mark_set_dirty(self, False)
    self.status.config(
        text=f"Clips rechargés (Warp actif à {self.bpm.get()} BPM) : {self.clips_dir}",
        fg="#86efac",
    )

def apply_warp_to_clip(self, track, scene):
    """Applique le warping WSOLA uniquement si le mode Warp est explicitement activé sur ce pad."""
    if not hasattr(self, "raw_sounds") or not hasattr(self, "clip_bpms"):
        return
    raw = self.raw_sounds[track][scene]
    if raw is None:
        self.sounds[track][scene] = None
        return

    warped_set = getattr(self, "warped_pads", set())
    if (track, scene) not in warped_set:
        self.sounds[track][scene] = raw
        return

    src_bpm = self.clip_bpms.get((track, scene))
    import APCmini_pads

    target_bpm = APCmini_pads.get_scene_target_bpm(self, scene)
    sr = (
        self.audio_engine.samplerate
        if getattr(self, "audio_engine", None)
        else 44100
    )

    if not src_bpm or abs(src_bpm - target_bpm) < 0.2:
        self.sounds[track][scene] = raw
    else:
        from APCmini_warp import time_stretch_wsola

        ratio = src_bpm / max(1.0, target_bpm)
        self.sounds[track][scene] = time_stretch_wsola(raw, sr, ratio)

def rewarp_all_clips(self):
    """Recalcule uniquement les clips non encore en cache au BPM cible et passe leurs badges W au bleu."""
    import threading
    import APCmini_pads
    from APCmini_pads import refresh_pad

    if getattr(self, "_rewarp_running", False):
        return
    if not hasattr(self, "raw_sounds"):
        return

    for attr, default in (
        ("_warped_cache", {}),
        ("applied_warp_bpms", {}),
        ("clip_bpms", {}),
    ):
        if not hasattr(self, attr):
            setattr(self, attr, default)

    warped_set = getattr(self, "warped_pads", set())
    target_bpm = float(self.bpm.get()) if hasattr(self, "bpm") else 120.0
    sr = (
        self.audio_engine.samplerate
        if getattr(self, "audio_engine", None)
        else 44100
    )

    jobs = []
    restored_from_cache = 0

    for t, s in sorted(warped_set):
        if self.sounds[t][s] is None:
            continue
        raw_buf = self.raw_sounds[t][s]
        if raw_buf is None:
            continue
        key = (t, s)
        src_bpm = self.clip_bpms.get(key)
        path = self.clip_paths.get(key)
        fname = path.name if path else f"S{s + 1}/T{t + 1}"

        pad_target = APCmini_pads.get_scene_target_bpm(self, s)
        applied = self.applied_warp_bpms.get(key)
        if applied is not None and abs(applied - pad_target) < 0.2:
            refresh_pad(self, t, s)
            restored_from_cache += 1
            continue

        cached = self._warped_cache.get(key)
        if src_bpm is not None and cached is not None:
            c_src, c_tgt, c_buf = cached
            if abs(c_src - src_bpm) < 0.05 and abs(c_tgt - pad_target) < 0.2:
                self.applied_warp_bpms[key] = pad_target
                self.sounds[t][s] = c_buf
                if self.active_scene[t] == s and self.audio_engine is not None:
                    with self.audio_engine._lock:
                        trk = self.audio_engine._tracks[t]
                        if trk["audio"] is not None and len(c_buf) > 0:
                            rel_pos = trk["pos"] / float(
                                max(1, len(trk["audio"]))
                            )
                            trk["audio"] = c_buf
                            trk["pos"] = int(rel_pos * len(c_buf)) % len(c_buf)
                refresh_pad(self, t, s)
                restored_from_cache += 1
                continue

        jobs.append((t, s, raw_buf, src_bpm, fname))

    if not jobs:
        if hasattr(self, "warp_sync_btn"):
            self.warp_sync_btn.config(
                text="⚡ WARP", bg="#374151", fg="#ffffff"
            )
        if hasattr(self, "status"):
            msg = (
                f"✓ Tous les clips warpés ({restored_from_cache}) sont déjà calés sur {int(target_bpm)} BPM."
                if restored_from_cache
                else "Aucun clip warpé (« W ») à recalculer sur la grille."
            )
            self.status.config(
                text=msg, fg="#86efac" if restored_from_cache else "#9ca3af"
            )
        return

    self._rewarp_running = True
    if hasattr(self, "warp_sync_btn"):
        self.warp_sync_btn.config(
            text="⏳ WARP...", bg="#dc2626", state="disabled"
        )
    if hasattr(self, "root"):
        self.root.config(cursor="watch")
    if hasattr(self, "status"):
        self.status.config(
            text=f"⏳ Recalcul du Warping ({len(jobs)} clip(s) → {int(target_bpm)} BPM)...",
            fg="#fbbf24",
        )

    loading_win = None
    progress_lbl = None
    if hasattr(self, "root"):
        loading_win = tk.Toplevel(self.root)
        loading_win.overrideredirect(True)
        loading_win.attributes("-topmost", True)
        loading_win.configure(
            bg="#1f2937",
            padx=24,
            pady=16,
            highlightthickness=2,
            highlightbackground="#38bdf8",
            cursor="watch",
        )
        tk.Label(
            loading_win,
            text=f"⚡ Synchronisation Warp ({int(target_bpm)} BPM)",
            bg="#1f2937",
            fg="#ffffff",
            font=("Segoe UI", 11, "bold"),
            cursor="watch",
        ).pack(pady=(0, 6))
        progress_lbl = tk.Label(
            loading_win,
            text=f"Préparation de {len(jobs)} clip(s)...",
            bg="#1f2937",
            fg="#fbbf24",
            font=("Segoe UI", 10),
            cursor="watch",
        )
        progress_lbl.pack()
        try:
            import APCmini_dialogs

            APCmini_dialogs.center_on_parent(loading_win, self.root)
        except Exception:
            pass
        self.root.update()

    def _worker():
        from APCmini_warp import detect_clip_bpm, time_stretch_wsola

        results = []
        for idx, (t, s, raw_buf, src_bpm, fname) in enumerate(jobs, start=1):

            def _upd_msg(i=idx, fn=fname):
                if progress_lbl is not None and progress_lbl.winfo_exists():
                    progress_lbl.config(
                        text=f"Clip {i} / {len(jobs)} : {fn[:32]}..."
                    )
                if hasattr(self, "status"):
                    self.status.config(
                        text=f"⏳ Warping {i} / {len(jobs)} : {fn}...",
                        fg="#fbbf24",
                    )

            if hasattr(self, "root"):
                self.root.after(0, _upd_msg)

            if src_bpm is None:
                src_bpm = detect_clip_bpm(raw_buf, sr, filename=fname)

            pad_tgt = float(APCmini_pads.get_scene_target_bpm(self, s))
            warped_buf = time_stretch_wsola(
                raw_buf,
                sr,
                src_bpm / max(1.0, pad_tgt),
                source_bpm=src_bpm,
                target_bpm=pad_tgt,
            )

            if len(warped_buf) > 0:
                _ = float(warped_buf[::512, 0].sum())

            results.append((t, s, src_bpm, warped_buf))

        def _on_done():
            try:
                for t, s, src_bpm, warped_buf in results:
                    key = (t, s)
                    self.clip_bpms[key] = src_bpm
                    _pb = float(APCmini_pads.get_scene_target_bpm(self, s))
                    self.applied_warp_bpms[key] = _pb
                    self._warped_cache[key] = (src_bpm, _pb, warped_buf)
                    self.sounds[t][s] = warped_buf

                    if (
                        self.active_scene[t] == s
                        and self.audio_engine is not None
                    ):
                        with self.audio_engine._lock:
                            trk = self.audio_engine._tracks[t]
                            if (
                                trk["audio"] is not None
                                and len(warped_buf) > 0
                            ):
                                rel_pos = trk["pos"] / float(
                                    max(1, len(trk["audio"]))
                                )
                                trk["audio"] = warped_buf
                                trk["pos"] = int(
                                    rel_pos * len(warped_buf)
                                ) % len(warped_buf)

                    refresh_pad(self, t, s)

                save_session_warp_state(self)

                if hasattr(self, "warp_sync_btn"):
                    self.warp_sync_btn.config(
                        text="⚡ WARP",
                        bg="#374151",
                        fg="#ffffff",
                        state="normal",
                    )
                if hasattr(self, "status"):
                    total_ready = len(results) + restored_from_cache
                    self.status.config(
                        text=f"✓ {total_ready} clip(s) warpé(s) calé(s) sur {int(target_bpm)} BPM.",
                        fg="#86efac",
                    )
            finally:
                self._rewarp_running = False
                if loading_win is not None:
                    try:
                        loading_win.destroy()
                    except Exception:
                        pass
                if hasattr(self, "root"):
                    self.root.config(cursor="")

        self.root.after(0, _on_done)

    threading.Thread(target=_worker, daemon=True).start()
def rewarp_all_pages_clips(self):
    """Synchronise au BPM cible tous les clips warpés sur les 4 pages (A, B, C, D) d'un seul clic."""
    import threading
    import APCmini_pads
    import APCmini_pages
    from APCmini_pads import refresh_pad

    if getattr(self, "_rewarp_running", False):
        return

    APCmini_pages.ensure_pages_initialized(self)
    APCmini_pages._save_current_bank_scalars(self)

    target_bpm = float(self.bpm.get()) if hasattr(self, "bpm") else 120.0
    sr = (
        self.audio_engine.samplerate
        if getattr(self, "audio_engine", None)
        else 44100
    )
    cur_p = int(getattr(self, "current_page", 0))
    playing_pages = getattr(self, "active_page_track", [None] * TRACKS)

    jobs = []
    restored_from_cache = 0

    for p_idx in range(APCmini_pages.NUM_PAGES):
        bank = self.page_banks[p_idx]
        p_label = APCmini_pages.PAGE_LABELS[p_idx]
        warped_set = bank.get("warped_pads", set())

        for t, s in sorted(warped_set):
            if bank["sounds"][t][s] is None:
                continue
            raw_buf = bank["raw_sounds"][t][s]
            if raw_buf is None:
                continue
            key = (t, s)
            src_bpm = bank["clip_bpms"].get(key)
            path = bank["clip_paths"].get(key)
            if path:
                short_stem = re.sub(
                    r"^(?:(?:P\d+_)?S\d+\+T\d+_)+",
                    "",
                    path.stem,
                    flags=re.IGNORECASE,
                )
                short_name = (short_stem or path.stem)[:30]
                fname = f"[{p_label}] {short_name}"
            else:
                fname = f"[{p_label}] S{s + 1}/T{t + 1}"

            pad_target = APCmini_pads.get_scene_target_bpm(self, s, p_idx)
            applied = bank["applied_warp_bpms"].get(key)
            if applied is not None and abs(applied - pad_target) < 0.2:
                if p_idx == cur_p:
                    refresh_pad(self, t, s)
                restored_from_cache += 1
                continue

            cached = bank["_warped_cache"].get(key)
            if src_bpm is not None and cached is not None:
                c_src, c_tgt, c_buf = cached
                if abs(c_src - src_bpm) < 0.05 and abs(c_tgt - pad_target) < 0.2:
                    bank["applied_warp_bpms"][key] = pad_target
                    bank["sounds"][t][s] = c_buf
                    is_trk_here = self.active_scene[t] == s and (
                        playing_pages[t] is None
                        or int(playing_pages[t]) == p_idx
                    )
                    if is_trk_here and self.audio_engine is not None:
                        with self.audio_engine._lock:
                            trk = self.audio_engine._tracks[t]
                            if trk["audio"] is not None and len(c_buf) > 0:
                                rel_pos = trk["pos"] / float(
                                    max(1, len(trk["audio"]))
                                )
                                trk["audio"] = c_buf
                                trk["pos"] = int(rel_pos * len(c_buf)) % len(
                                    c_buf
                                )
                    if p_idx == cur_p:
                        refresh_pad(self, t, s)
                    restored_from_cache += 1
                    continue

            jobs.append((p_idx, t, s, raw_buf, src_bpm, fname))

    if not jobs:
        update_warp_buttons_state(self)
        if hasattr(self, "status"):
            msg = (
                f"✓ Tous les clips warpés ({restored_from_cache}) sur les 4 pages sont calés sur {int(target_bpm)} BPM."
                if restored_from_cache
                else "Aucun clip warpé (« W ») à recalculer sur les 4 pages."
            )
            self.status.config(
                text=msg, fg="#86efac" if restored_from_cache else "#9ca3af"
            )
        return

    self._rewarp_running = True
    if hasattr(self, "warp_sync_btn"):
        self.warp_sync_btn.config(state="disabled")
    if hasattr(self, "warp_all_btn"):
        self.warp_all_btn.config(
            text="⏳ ALL...", bg="#dc2626", state="disabled"
        )
    if hasattr(self, "root"):
        self.root.config(cursor="watch")
    if hasattr(self, "status"):
        self.status.config(
            text=f"⏳ Warping Global ({len(jobs)} clip(s) sur 4 pages → {int(target_bpm)} BPM)...",
            fg="#fbbf24",
        )

    loading_win = None
    progress_lbl = None
    if hasattr(self, "root"):
        loading_win = tk.Toplevel(self.root)
        loading_win.overrideredirect(True)
        loading_win.attributes("-topmost", True)
        loading_win.configure(
            bg="#1f2937",
            padx=24,
            pady=16,
            highlightthickness=2,
            highlightbackground="#38bdf8",
            cursor="watch",
        )
        tk.Label(
            loading_win,
            text=f"⚡ Synchronisation Warp 4 Pages ({int(target_bpm)} BPM)",
            bg="#1f2937",
            fg="#ffffff",
            font=("Segoe UI", 11, "bold"),
            cursor="watch",
        ).pack(pady=(0, 6))
        progress_lbl = tk.Label(
            loading_win,
            text=f"Préparation de {len(jobs)} clip(s)...",
            bg="#1f2937",
            fg="#fbbf24",
            font=("Segoe UI", 10),
            cursor="watch",
        )
        progress_lbl.pack()
        try:
            import APCmini_dialogs

            APCmini_dialogs.center_on_parent(loading_win, self.root)
        except Exception:
            pass
        self.root.update()

    def _worker():
        from APCmini_warp import detect_clip_bpm, time_stretch_wsola

        results = []
        for idx, (p_idx, t, s, raw_buf, src_bpm, fname) in enumerate(
            jobs, start=1
        ):

            def _upd_msg(i=idx, fn=fname):
                if progress_lbl is not None and progress_lbl.winfo_exists():
                    progress_lbl.config(text=f"Clip {i} / {len(jobs)} : {fn}...")
                if hasattr(self, "status"):
                    self.status.config(
                        text=f"⏳ Warping Global {i} / {len(jobs)} : {fn}...",
                        fg="#fbbf24",
                    )

            if hasattr(self, "root"):
                self.root.after(0, _upd_msg)

            if src_bpm is None:
                src_bpm = detect_clip_bpm(raw_buf, sr, filename=fname)

            pad_tgt = float(APCmini_pads.get_scene_target_bpm(self, s, p_idx))
            warped_buf = time_stretch_wsola(
                raw_buf,
                sr,
                src_bpm / max(1.0, pad_tgt),
                source_bpm=src_bpm,
                target_bpm=pad_tgt,
            )

            if len(warped_buf) > 0:
                _ = float(warped_buf[::512, 0].sum())

            results.append((p_idx, t, s, src_bpm, warped_buf))

        def _on_done():
            try:
                now_cur_p = int(getattr(self, "current_page", 0))
                now_playing_pages = getattr(
                    self, "active_page_track", [None] * TRACKS
                )

                for p_idx, t, s, src_bpm, warped_buf in results:
                    bank = self.page_banks[p_idx]
                    key = (t, s)
                    bank["clip_bpms"][key] = src_bpm
                    _pb = float(
                        APCmini_pads.get_scene_target_bpm(self, s, p_idx)
                    )
                    bank["applied_warp_bpms"][key] = _pb
                    bank["_warped_cache"][key] = (src_bpm, _pb, warped_buf)
                    bank["sounds"][t][s] = warped_buf

                    is_trk_here = self.active_scene[t] == s and (
                        now_playing_pages[t] is None
                        or int(now_playing_pages[t]) == p_idx
                    )
                    if is_trk_here and self.audio_engine is not None:
                        with self.audio_engine._lock:
                            trk = self.audio_engine._tracks[t]
                            if (
                                trk["audio"] is not None
                                and len(warped_buf) > 0
                            ):
                                rel_pos = trk["pos"] / float(
                                    max(1, len(trk["audio"]))
                                )
                                trk["audio"] = warped_buf
                                trk["pos"] = int(
                                    rel_pos * len(warped_buf)
                                ) % len(warped_buf)

                    if p_idx == now_cur_p:
                        refresh_pad(self, t, s)

                save_session_warp_state(self)

                if hasattr(self, "warp_sync_btn"):
                    self.warp_sync_btn.config(state="normal")
                if hasattr(self, "warp_all_btn"):
                    self.warp_all_btn.config(state="normal")
                update_warp_buttons_state(self)

                if hasattr(self, "status"):
                    total_ready = len(results) + restored_from_cache
                    self.status.config(
                        text=f"✓ {total_ready} clip(s) warpé(s) sur les 4 pages calé(s) sur {int(target_bpm)} BPM.",
                        fg="#86efac",
                    )
            finally:
                self._rewarp_running = False
                if loading_win is not None:
                    try:
                        loading_win.destroy()
                    except Exception:
                        pass
                if hasattr(self, "root"):
                    self.root.config(cursor="")

        self.root.after(0, _on_done)

    threading.Thread(target=_worker, daemon=True).start()

def update_warp_buttons_state(self):
    """Met à jour l'état rouge/gris de [WARP] et [WARP ALL] selon le BPM propre de chaque scène."""
    import APCmini_pads
    import APCmini_pages

    APCmini_pages.ensure_pages_initialized(self)
    cur_p = int(getattr(self, "current_page", 0))
    unsynced_cur = 0
    unsynced_all = 0

    for p_idx in range(APCmini_pages.NUM_PAGES):
        bank = self.page_banks[p_idx]
        p_warped = bank.get("warped_pads", set())
        p_applied = bank.get("applied_warp_bpms", {})
        p_sounds = bank["sounds"]
        for t, s in p_warped:
            if p_sounds[t][s] is None:
                continue
            sc_bpm = APCmini_pads.get_scene_target_bpm(self, s, p_idx)
            app_val = p_applied.get((t, s))
            if app_val is None or abs(float(app_val) - sc_bpm) >= 0.2:
                unsynced_all += 1
                if p_idx == cur_p:
                    unsynced_cur += 1

    if hasattr(self, "warp_sync_btn"):
        self.warp_sync_btn.config(
            text="⚡ WARP !" if unsynced_cur > 0 else "⚡ WARP",
            bg="#dc2626" if unsynced_cur > 0 else "#374151",
            fg="#ffffff",
        )
    if hasattr(self, "warp_all_btn"):
        self.warp_all_btn.config(
            text="⚡ WARP ALL !" if unsynced_all > 0 else "⚡ WARP ALL",
            bg="#dc2626" if unsynced_all > 0 else "#374151",
            fg="#ffffff",
        )
    return unsynced_cur, unsynced_all

def save_session_warp_state(self):
    """Mémorise les pads warpés ('W'), leurs BPM sources, les Follow Actions et signale le changement de page."""
    import json
    import APCmini_pages

    if not hasattr(self, "clips_dir"):
        return
    state_file = self.clips_dir / "session_warp.json"
    warped_list = [
        f"{t},{s}"
        for (t, s) in sorted(getattr(self, "warped_pads", set()))
        if self.sounds[t][s] is not None
    ]
    bpms_dict = {
        f"{t},{s}": float(val)
        for (t, s), val in getattr(self, "clip_bpms", {}).items()
        if self.sounds[t][s] is not None and val is not None
    }
    applied_dict = {
        f"{t},{s}": float(val)
        for (t, s), val in getattr(self, "applied_warp_bpms", {}).items()
        if self.sounds[t][s] is not None and val is not None
    }
    payload = {
        "last_preset": getattr(self, "_current_loaded_preset", None),
        "bpm": int(self.bpm.get()) if hasattr(self, "bpm") else 120,
        "time_signature": (
            str(self.time_signature.get())
            if hasattr(self, "time_signature")
            else "4/4"
        ),
        "warped_pads": warped_list,
        "clip_bpms": bpms_dict,
        "applied_warp_bpms": applied_dict,
        "scene_follow_enabled": bool(
            getattr(self, "scene_follow_enabled", False)
        ),
        "scene_follow_actions": {
            str(k): v
            for k, v in getattr(self, "scene_follow_actions", {}).items()
        },
    }
    try:
        state_file.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    except OSError:
        pass

    APCmini_pages.mark_set_dirty(self, True)
    APCmini_pages.refresh_page_buttons(self)

def _update_global_warp_status(
    self, finished_name=None, finished_bpm=None, target_bpm=None
):
    """Met à jour la barre de statut et le sablier selon tous les warpings encore en cours."""
    if not hasattr(self, "status"):
        return
    remaining = list(getattr(self, "_active_warps", {}).values())
    if remaining:
        names = ", ".join(remaining[:2]) + (
            f" (+{len(remaining) - 2})" if len(remaining) > 2 else ""
        )
        prefix = f"✓ « {finished_name} » prêt  |  " if finished_name else ""
        self.status.config(
            text=f"{prefix}⏳ Warping ({len(remaining)}) : {names}...",
            fg="#fbbf24",
        )
        if hasattr(self, "root"):
            self.root.config(cursor="watch")
    else:
        if hasattr(self, "root"):
            self.root.config(cursor="")
        if finished_name:
            self.status.config(
                text=f"✓ Warping terminé sur « {finished_name} » ({finished_bpm} → {int(target_bpm)} BPM).",
                fg="#86efac",
            )

def _run_pad_warp_async(
    self, track, scene, raw_ref, path, forced_src_bpm=None, on_ui_done=None
):
    """Exécute la détection BPM et le WSOLA (ou réutilise le cache exact) et passe le badge W en bleu."""
    import threading

    key = (track, scene)
    for attr, default in (
        ("_active_warps", {}),
        ("_warped_cache", {}),
        ("applied_warp_bpms", {}),
        ("clip_bpms", {}),
    ):
        if not hasattr(self, attr):
            setattr(self, attr, default)

    if key in self._active_warps:
        return

    sr = (
        self.audio_engine.samplerate
        if getattr(self, "audio_engine", None)
        else 44100
    )
    target_bpm = __import__("APCmini_pads").get_scene_target_bpm(self, scene)
    fname = path.name

    known_src = (
        forced_src_bpm if forced_src_bpm is not None else self.clip_bpms.get(key)
    )
    cached = self._warped_cache.get(key)
    if known_src is not None and cached is not None:
        c_src, c_tgt, c_buf = cached
        if abs(c_src - known_src) < 0.05 and abs(c_tgt - target_bpm) < 0.1:
            self.clip_bpms[key] = c_src
            self.warped_pads.add(key)
            self.applied_warp_bpms[key] = target_bpm
            self.sounds[track][scene] = c_buf
            if (
                self.active_scene[track] == scene
                and self.audio_engine is not None
            ):
                with self.audio_engine._lock:
                    trk = self.audio_engine._tracks[track]
                    if trk["audio"] is not None and len(c_buf) > 0:
                        rel_pos = trk["pos"] / float(max(1, len(trk["audio"])))
                        trk["audio"] = c_buf
                        trk["pos"] = int(rel_pos * len(c_buf)) % len(c_buf)
            from APCmini_pads import refresh_pad

            refresh_pad(self, track, scene)
            save_session_warp_state(self)
            _update_global_warp_status(
                self,
                finished_name=fname,
                finished_bpm=c_src,
                target_bpm=target_bpm,
            )
            if on_ui_done:
                on_ui_done()
            return

    self._active_warps[key] = fname
    _update_global_warp_status(self)

    def _worker():
        from APCmini_warp import detect_clip_bpm, time_stretch_wsola

        src_bpm = (
            forced_src_bpm
            if forced_src_bpm is not None
            else self.clip_bpms.get(key)
        )
        if src_bpm is None:
            src_bpm = detect_clip_bpm(raw_ref, sr, filename=fname)

        warped_buf = time_stretch_wsola(
            raw_buf=raw_ref,
            sr=sr,
            ratio=src_bpm / max(1.0, target_bpm),
            source_bpm=src_bpm,
            target_bpm=target_bpm,
        )

        if len(warped_buf) > 0:
            _ = float(warped_buf[::512, 0].sum())

        def _on_done():
            self._active_warps.pop(key, None)
            self.clip_bpms[key] = src_bpm
            self.warped_pads.add(key)
            self.applied_warp_bpms[key] = target_bpm
            self._warped_cache[key] = (src_bpm, target_bpm, warped_buf)
            self.sounds[track][scene] = warped_buf

            if (
                self.active_scene[track] == scene
                and self.audio_engine is not None
            ):
                with self.audio_engine._lock:
                    trk = self.audio_engine._tracks[track]
                    if trk["audio"] is not None and len(warped_buf) > 0:
                        rel_pos = trk["pos"] / float(max(1, len(trk["audio"])))
                        trk["audio"] = warped_buf
                        trk["pos"] = int(rel_pos * len(warped_buf)) % len(
                            warped_buf
                        )

            from APCmini_pads import refresh_pad

            refresh_pad(self, track, scene)
            save_session_warp_state(self)
            _update_global_warp_status(
                self,
                finished_name=fname,
                finished_bpm=src_bpm,
                target_bpm=target_bpm,
            )
            if on_ui_done:
                on_ui_done()

        self.root.after(0, _on_done)

    threading.Thread(target=_worker, daemon=True).start()

def show_clip_info(self, track, scene):
    """Affiche les infos du clip, détecte son BPM d'origine (même Warp OFF) et pilote le Warping."""
    import threading
    from APCmini_warp import detect_clip_bpm

    key = (track, scene)
    path = self.clip_paths.get(key)
    sound = self.sounds[track][scene]
    if sound is None or not path or not path.exists():
        self.status.config(
            text="Ce pad est vide (aucune info disponible).", fg="#fbbf24"
        )
        return

    for attr, default in (
        ("warped_pads", set()),
        ("clip_bpms", {}),
        ("applied_warp_bpms", {}),
        ("_active_warps", {}),
    ):
        if not hasattr(self, attr):
            setattr(self, attr, default)

    sr = (
        self.audio_engine.samplerate
        if getattr(self, "audio_engine", None)
        else 44100
    )
    raw_ref = (
        self.raw_sounds[track][scene]
        if hasattr(self, "raw_sounds")
        and self.raw_sounds[track][scene] is not None
        else sound
    )
    orig_dur_sec = len(raw_ref) / float(sr)
    size_bytes = path.stat().st_size
    size_str = (
        f"{size_bytes / (1024 * 1024):.2f} Mo"
        if size_bytes >= 1024 * 1024
        else f"{max(1, size_bytes // 1024)} Ko"
    )

    try:
        info_sf = sf.info(str(path))
        src_fmt = f"{info_sf.format_info} / {info_sf.samplerate} Hz ({info_sf.channels} ch)"
    except Exception:
        src_fmt = f"{path.suffix.upper().lstrip('.')} / {sr} Hz"

    mode_str = "ONE-SHOT" if is_clip_oneshot(self, track, scene) else "LOOP"

    win = tk.Toplevel(self.root)
    win.title(f"Infos du clip - S{scene + 1} / T{track + 1}")
    win.configure(
        bg="#1f2937",
        padx=20,
        pady=16,
        highlightthickness=2,
        highlightbackground="#38bdf8",
    )
    win.resizable(False, False)
    win.transient(self.root)

    info_var = tk.StringVar()
    detecting_bpm = [False]

    def build_details_text():
        cur_sound = self.sounds[track][scene]
        dur_sec = (len(cur_sound) if cur_sound is not None else 0) / float(sr)
        mins, secs = int(dur_sec // 60), dur_sec % 60
        dur_str = f"{mins}m {secs:05.2f}s" if mins > 0 else f"{secs:.2f} s"
        beats = dur_sec / max(
            0.01,
            self.beat_duration() if hasattr(self, "beat_duration") else 0.5,
        )
        bars = beats / max(
            1, self.beats_per_bar() if hasattr(self, "beats_per_bar") else 4
        )

        src_bpm = self.clip_bpms.get(key)
        if detecting_bpm[0]:
            bpm_str = "⏳ Analyse du tempo..."
        elif src_bpm:
            bpm_str = f"{src_bpm:.1f} BPM (estimé)"
        else:
            bpm_str = "Non calculé"

        if key in self._active_warps:
            warp_str = "⏳ CALCUL EN COURS..."
        elif key in self.warped_pads and src_bpm:
            applied = self.applied_warp_bpms.get(key)
            sc_target_bpm = __import__("APCmini_pads").get_scene_target_bpm(
                self, scene
            )
            state_tag = (
                f"cal\u00e9 sur {int(round(sc_target_bpm))} BPM"
                if applied is not None
                and abs(float(applied) - sc_target_bpm) < 0.2
                else f"EN ATTENTE ({int(round(sc_target_bpm))} BPM - \u21bb WARP !)"
            )
            warp_str = f"ACTIF ({src_bpm:.1f} BPM → {state_tag})"
        else:
            warp_str = "DÉSACTIVÉ"

        info_var.set(
            f"Emplacement : Scène {scene + 1} / Piste {track + 1} ({mode_str})\n"
            f"Fichier     : {path.name} ({size_str})\n"
            f"Tempo du clip : {bpm_str}\n"
            f"Warping     : {warp_str}\n"
            f"Durée       : {dur_str} ({bars:.2f} mesures / {beats:.1f} temps)\n"
            f"Format      : {src_fmt}"
        )

    def _detect_bpm_async(force=False):
        if detecting_bpm[0]:
            return
        if not force and self.clip_bpms.get(key) is not None:
            return
        detecting_bpm[0] = True
        build_details_text()

        def _worker():
            bpm_val = detect_clip_bpm(raw_ref, sr, filename=path.name)

            def _done():
                detecting_bpm[0] = False
                self.clip_bpms[key] = float(bpm_val)
                save_session_warp_state(self)
                if win.winfo_exists():
                    build_details_text()

            self.root.after(0, _done)

        threading.Thread(target=_worker, daemon=True).start()

    build_details_text()
    tk.Label(
        win,
        textvariable=info_var,
        bg="#1f2937",
        fg="#ffffff",
        font=("Segoe UI", 10),
        justify="left",
    ).pack(anchor="w", pady=(0, 14))

    def _sync_buttons():
        if not win.winfo_exists():
            return
        busy = key in self._active_warps
        warped = key in self.warped_pads
        warp_btn.config(
            text="⏳ Calcul..."
            if busy
            else ("Warp : ON" if warped else "Warp : OFF"),
            bg="#b45309" if busy else ("#16a34a" if warped else "#374151"),
            state="disabled" if busy else "normal",
        )
        div_btn.config(state="disabled" if busy else "normal")
        mul_btn.config(state="disabled" if busy else "normal")
        win.config(cursor="watch" if busy else "")
        build_details_text()

    def toggle_warp():
        if key in self._active_warps:
            return
        if key in self.warped_pads:
            self.warped_pads.discard(key)
            self.applied_warp_bpms.pop(key, None)
            self.sounds[track][scene] = raw_ref
            self.refresh_pad(track, scene)
            save_session_warp_state(self)
            _sync_buttons()
            return

        if orig_dur_sec > 45.0:
            est = max(2, int(round(orig_dur_sec * 0.08)))
            if not messagebox.askyesno(
                "Fichier long",
                f"Durée : {orig_dur_sec:.0f}s (~{est} à {est*2}s de calcul).\nLancer le Warping ?",
                parent=win,
            ):
                return
        _run_pad_warp_async(
            self, track, scene, raw_ref, path, on_ui_done=_sync_buttons
        )
        _sync_buttons()

    def multiply_clip_bpm(factor):
        if key in self._active_warps:
            return
        cur_bpm = self.clip_bpms.get(key) or float(self.bpm.get())
        new_bpm = round(cur_bpm * factor, 1)
        if 40.0 <= new_bpm <= 300.0:
            self.clip_bpms[key] = new_bpm
            save_session_warp_state(self)
            if key in self.warped_pads:
                _run_pad_warp_async(
                    self,
                    track,
                    scene,
                    raw_ref,
                    path,
                    forced_src_bpm=new_bpm,
                    on_ui_done=_sync_buttons,
                )
            _sync_buttons()

    btn_row = tk.Frame(win, bg="#1f2937")
    btn_row.pack(fill="x")
    warp_btn = tk.Button(
        btn_row,
        command=toggle_warp,
        fg="#ffffff",
        font=("Segoe UI", 9, "bold"),
        padx=10,
        pady=4,
        cursor="hand2",
    )
    warp_btn.pack(side="left", padx=(0, 6))
    tk.Button(
        btn_row,
        text="🔍 BPM",
        command=lambda: _detect_bpm_async(force=True),
        bg="#1d4ed8",
        fg="#ffffff",
        font=("Segoe UI", 9, "bold"),
        padx=8,
        pady=4,
        cursor="hand2",
    ).pack(side="left", padx=(0, 6))
    div_btn = tk.Button(
        btn_row,
        text="BPM ÷2",
        command=lambda: multiply_clip_bpm(0.5),
        bg="#b45309",
        fg="#ffffff",
        font=("Segoe UI", 9, "bold"),
        padx=8,
        pady=4,
        cursor="hand2",
    )
    div_btn.pack(side="left", padx=(0, 4))
    mul_btn = tk.Button(
        btn_row,
        text="BPM ×2",
        command=lambda: multiply_clip_bpm(2.0),
        bg="#0e7490",
        fg="#ffffff",
        font=("Segoe UI", 9, "bold"),
        padx=8,
        pady=4,
        cursor="hand2",
    )
    mul_btn.pack(side="left", padx=(0, 10))
    tk.Button(
        btn_row,
        text="Fermer",
        command=win.destroy,
        bg="#15803d",
        fg="#ffffff",
        font=("Segoe UI", 10, "bold"),
        padx=14,
        pady=4,
        cursor="hand2",
    ).pack(side="right")

    _sync_buttons()
    _detect_bpm_async(force=False)
    win.bind("<Escape>", lambda _e: win.destroy())
    win.bind("<Return>", lambda _e: win.destroy())
    try:
        import APCmini_dialogs

        APCmini_dialogs.center_on_parent(win, self.root)
    except Exception:
        pass
    win.grab_set()
    win.focus_set()

    def _open_editor():
        win.destroy()
        from APCmini_clip_editor import open_clip_editor

        open_clip_editor(self, track, scene)

    tk.Button(
        btn_row,
        text="✂ Éditer",
        command=_open_editor,
        bg="#6d28d9",
        fg="#ffffff",
        font=("Segoe UI", 9, "bold"),
        padx=10,
        pady=4,
        cursor="hand2",
    ).pack(side="left", padx=(0, 8))

def _begin_audio_recording(self):
    try:
        length_text = self.record_length.get()
        if length_text in ("Libre", "FREE"):
            limit_frames = None
        else:
            try:
                bars = int(length_text.split()[0])
            except (ValueError, IndexError):
                bars = 4
            duration = bars * self.beats_per_bar() * self.beat_duration()
            limit_frames = round(duration * self.audio_engine.samplerate)

        print("=== DÉBUT ENREGISTREMENT ===")
        print(
            "Canaux entrée ASIO :",
            self.audio_engine.selection["input_channels"],
        )
        print("Limite frames :", limit_frames)

        self.audio_engine.start_recording(limit_frames=limit_frames)
        self.recording = True
        self._start_recording_pad_blink()

        self.record_button.config(
            text=(
                "⏹ ARRÊTER L'ENREGISTREMENT"
                if limit_frames is None
                else f"⏺ REC - {length_text}"
            )
        )
        self.status.config(
            text=f"Enregistrement en cours - durée : {length_text}.",
            fg="#f87171",
        )
    except Exception as error:
        import traceback

        traceback.print_exc()
        self.recording = False
        self.recording_target = None
        self.record_button.config(text="⏺ CHOISIR UN PAD")
        self.status.config(
            text=f"Impossible de démarrer l'enregistrement : {error}",
            fg="#f87171",
        )
def update_audio_meter(self):
    import APCmini_pages

    if getattr(self, "_closing", False):
        return
    try:
        if not self.root.winfo_exists():
            return
    except tk.TclError:
        return

    if self.audio_engine is not None:
        # 1. Éteint automatiquement les pads One-Shot qui ont fini de jouer
        while self.audio_engine.finished_tracks:
            done_track = self.audio_engine.finished_tracks.popleft()
            done_scene = self.active_scene[done_track]
            self.active_scene[done_track] = None
            APCmini_pages.set_track_playing_page(self, done_track, None)
            if done_scene is not None:
                self.refresh_pad(done_track, done_scene)

        bar_dur = max(0.05, self.beats_per_bar() * self.beat_duration())

        # 1b. Met à jour la barre de progression + graduations de mesures sur chaque pad actif
        if getattr(self, "audio_engine", None) is not None:
            from APCmini_pads import update_pad_progress

            for track in range(TRACKS):
                scene = self.active_scene[track]
                if scene is not None:
                    ratio = self.audio_engine.get_track_progress(track)
                    if ratio is not None:
                        dur_sec = self.audio_engine.get_track_duration_sec(track)
                        num_bars = (dur_sec / bar_dur) if dur_sec else 1
                        update_pad_progress(
                            self, track, scene, ratio, num_bars=num_bars
                        )

        # 1c. Met à jour la barre bleu roi + graduations sur le pad en cours d'enregistrement (LEN-REC)
        if (
            getattr(self, "recording", False)
            and getattr(self, "recording_target", None) is not None
        ):
            rec_ratio = self.audio_engine.get_record_progress()
            if rec_ratio is not None:
                from APCmini_pads import update_pad_progress

                t_rec, s_rec = self.recording_target
                rec_dur = self.audio_engine.get_record_duration_sec()
                rec_bars = (rec_dur / bar_dur) if rec_dur else 1
                update_pad_progress(
                    self,
                    t_rec,
                    s_rec,
                    rec_ratio,
                    color="#0044ff",
                    num_bars=rec_bars,
                )

        # 2. Clignotement (~240 ms) : One-Shot + Boutons de Page actifs (Jaune) + Pad en enregistrement (Rouge/Blanc)
        tick = getattr(self, "_oneshot_blink_tick", 0) + 1
        self._oneshot_blink_tick = tick
        if tick % 6 == 0:
            self._oneshot_blink_on = not getattr(
                self, "_oneshot_blink_on", False
            )
            APCmini_pages.refresh_page_buttons(
                self, blink_on=self._oneshot_blink_on
            )

            for track in range(TRACKS):
                scene = self.active_scene[track]
                if scene is not None and is_clip_oneshot(self, track, scene):
                    self.refresh_pad(track, scene)

            is_rec_state = (
                getattr(self, "recording", False)
                or getattr(self, "recording_countdown", False)
                or getattr(self, "recording_armed", False)
            )
            rec_target = getattr(
                self, "recording_target", getattr(self, "recording_pad", None)
            )
            if is_rec_state and rec_target is not None:
                t_rec, s_rec = rec_target
                rec_page = getattr(
                    self,
                    "recording_page",
                    int(getattr(self, "current_page", 0)),
                )
                if int(getattr(self, "current_page", 0)) == int(rec_page):
                    rec_col = (
                        "#ffffff" if self._oneshot_blink_on else "#dc2626"
                    )
                    btn = getattr(self, "pad_buttons", {}).get((t_rec, s_rec))
                    if btn is not None:
                        btn.config(bg=rec_col)
                        if hasattr(btn, "_text_id"):
                            btn.itemconfig(
                                btn._text_id,
                                fill="#111827"
                                if self._oneshot_blink_on
                                else "#ffffff",
                                text="⏺ REC",
                            )
                    if hasattr(self, "set_hardware_pad_color"):
                        self.set_hardware_pad_color(t_rec, s_rec, rec_col)

            from APCmini_pads import refresh_scene_buttons

            refresh_scene_buttons(self)

        # 3. Met à jour le vu-mètre d'entrée en continu + arrêt auto d'enregistrement
        if hasattr(self, "input_meter"):
            self.input_meter["value"] = min(
                100, int(self.audio_engine.input_peak * 100)
            )
        if self.recording and self.audio_engine.auto_stop_requested:
            self.audio_engine.auto_stop_requested = False
            rec_target = getattr(
                self, "recording_target", getattr(self, "recording_pad", None)
            )
            self.stop_pad_recording()
            if rec_target is not None:
                from APCmini_pads import update_pad_progress

                update_pad_progress(self, rec_target[0], rec_target[1], 0.0)
                self.refresh_pad(rec_target[0], rec_target[1])

    elif hasattr(self, "input_meter"):
        self.input_meter["value"] = 0

    if not getattr(self, "_closing", False):
        try:
            self.root.after(40, self.update_audio_meter)
        except tk.TclError:
            pass

def choose_move_destination(self, track, scene):
    if self.sounds[track][scene] is None:
        self.status.config(text="Le pad source est vide.", fg="#fbbf24")
        return
    destination_track = simpledialog.askinteger(
        "Déplacer / échanger",
        f"Piste de destination (1-{TRACKS}) :",
        minvalue=1,
        maxvalue=TRACKS,
        parent=self.root,
    )
    if destination_track is None:
        return
    destination_scene = simpledialog.askinteger(
        "Déplacer / échanger",
        f"Scène de destination (1-{SCENES}) :",
        minvalue=1,
        maxvalue=SCENES,
        parent=self.root,
    )
    if destination_scene is None:
        return
    self.move_swap_clip(
        (track, scene), (destination_track - 1, destination_scene - 1)
    )

############# move_swap_clip multi-pages (APCmini_clips.py) #############
def move_swap_clip(self, source_key, target_key):
    """Déplace ou échange deux clips sur la page active, met à jour les fichiers et marque la session modifiée."""
    import APCmini_pages
    import APCmini_undo

    APCmini_undo.record_pads_before_change(
        self, [source_key, target_key], label="Déplacement / Échange"
    )

    source_track, source_scene = source_key
    target_track, target_scene = target_key
    if source_key == target_key:
        return
    if self.sounds[source_track][source_scene] is None:
        self.status.config(text="Le pad source est vide.", fg="#fbbf24")
        return

    source_path = self.clip_paths.get(source_key)
    target_path = self.clip_paths.get(target_key)
    target_has_clip = self.sounds[target_track][target_scene] is not None
    if not source_path or not source_path.exists():
        self.status.config(text="Fichier source introuvable.", fg="#f87171")
        return
    if target_has_clip and (not target_path or not target_path.exists()):
        self.status.config(text="Fichier cible introuvable.", fg="#f87171")
        return

    cur_p = int(getattr(self, "current_page", 0))
    prefix = f"P{cur_p + 1}_" if cur_p > 0 else ""

    def destination_path(key, old_path):
        track, scene = key
        name = re.sub(
            r"^(?:P\d+_)?S\d+\+T\d+_", "", old_path.stem, flags=re.IGNORECASE
        )
        return self.clips_dir / (
            f"{prefix}S{scene + 1}+T{track + 1}_{name}{old_path.suffix.lower()}"
        )

    source_new = destination_path(target_key, source_path)
    target_new = (
        destination_path(source_key, target_path) if target_path else None
    )
    self.clips_dir.mkdir(parents=True, exist_ok=True)
    for track, scene in (source_key, target_key):
        if APCmini_pages.is_pad_playing_on_current_page(self, track, scene):
            self.stop_track(track)
            self.active_scene[track] = None
            APCmini_pages.set_track_playing_page(self, track, None)

    temp_source = source_path.with_name(source_path.name + ".tmpmove")
    temp_target = (
        target_path.with_name(target_path.name + ".tmpmove")
        if target_path
        else None
    )
    moved = []
    try:
        source_path.rename(temp_source)
        moved.append((temp_source, source_path))
        if target_path:
            target_path.rename(temp_target)
            moved.append((temp_target, target_path))
        temp_source.rename(source_new)
        moved.append((source_new, temp_source))
        if temp_target:
            temp_target.rename(target_new)
            moved.append((target_new, temp_target))

        source_sound = self.sounds[source_track][source_scene]
        target_sound = self.sounds[target_track][target_scene]
        self.sounds[target_track][target_scene] = source_sound
        self.sounds[source_track][source_scene] = target_sound

        if hasattr(self, "raw_sounds"):
            src_raw = self.raw_sounds[source_track][source_scene]
            tgt_raw = self.raw_sounds[target_track][target_scene]
            self.raw_sounds[target_track][target_scene] = src_raw
            self.raw_sounds[source_track][source_scene] = tgt_raw

        self.clip_paths.pop(source_key, None)
        self.clip_paths.pop(target_key, None)
        self.clip_paths[target_key] = source_new
        if target_sound is not None:
            self.clip_paths[source_key] = target_new

        self.refresh_pad(source_track, source_scene)
        self.refresh_pad(target_track, target_scene)
        self.sync_hardware_leds()
        save_session_warp_state(self)
        APCmini_pages.mark_set_dirty(self, True)
        APCmini_pages.refresh_page_buttons(self)
        self.status.config(
            text="Clip déplacé." if target_sound is None else "Clips échangés.",
            fg="#86efac",
        )
    except OSError as error:
        for current, original in reversed(moved):
            try:
                if current.exists() and not original.exists():
                    current.rename(original)
            except OSError:
                pass
        self.status.config(
            text=f"Impossible de déplacer/échanger les clips : {error}",
            fg="#f87171",
        )

def launch_clip_now(self, track, scene):
    """Lance immédiatement le clip (track, scene) sur la page active, ou l'arrête s'il tourne déjà sur cette page."""
    import APCmini_pages

    if hasattr(self, "pending_scene") and track < len(self.pending_scene):
        self.pending_scene[track] = None
    if hasattr(self, "pending_page") and track < len(self.pending_page):
        self.pending_page[track] = None

    sound = self.sounds[track][scene]
    if sound is None:
        self.status.config(
            text=f"Fichier absent : scène {scene + 1}, piste {track + 1}",
            fg="#fbbf24",
        )
        return

    was_playing_here = APCmini_pages.is_pad_playing_on_current_page(
        self, track, scene
    )
    previous_scene = self.active_scene[track]
    self.stop_track(track)

    if was_playing_here:
        self.active_scene[track] = None
        APCmini_pages.set_track_playing_page(self, track, None)
        self.refresh_pad(track, scene)
        return

    self.active_scene[track] = scene
    APCmini_pages.set_track_playing_page(self, track)
    self.update_track_output(track)
    self.audio_engine.play_track(
        track,
        sound,
        delay_ms=self.track_delay_ms[track],
        send_amount=self.track_send[track],
        loop=not is_clip_oneshot(self, track, scene),
    )
    if previous_scene is not None and previous_scene != scene:
        self.refresh_pad(track, previous_scene)
    self.refresh_pad(track, scene)

def launch_clip(self, track, scene):
    self.launch_on_next_beat(track, scene)

def launch_scene(self, scene):
    """Lance toutes les pistes de la scène sur la page active, ou l'arrête si elle joue déjà."""
    import time
    import APCmini_metronome
    import APCmini_pads
    import APCmini_pages

    APCmini_pages.ensure_pages_initialized(self)
    target_page = int(getattr(self, "current_page", 0))
    page_sounds = self.page_banks[target_page]["sounds"]
    _scene_bpms = APCmini_pads.ensure_scene_bpms(self, target_page)
    if 0 <= scene < len(_scene_bpms) and _scene_bpms[scene] is not None:
        _target_bpm = max(40, min(240, int(round(float(_scene_bpms[scene])))))
        self._scene_driven_bpm_change = True
        try:
            if int(round(float(self.bpm.get()))) != _target_bpm:
                self.bpm.set(_target_bpm)
        except Exception:
            self.bpm.set(_target_bpm)
        finally:
            self._scene_driven_bpm_change = False

    tracks_with_clip = [
        t for t in range(TRACKS) if page_sounds[t][scene] is not None
    ]
    tracks_to_stop_other = [
        t
        for t in range(TRACKS)
        if page_sounds[t][scene] is None
        and (
            self.active_scene[t] is not None
            or (
                hasattr(self, "pending_scene")
                and self.pending_scene[t] is not None
            )
        )
    ]

    is_scene_already_playing = (
        len(tracks_with_clip) > 0
        and all(
            APCmini_pages.is_pad_playing_on_current_page(self, t, scene)
            for t in tracks_with_clip
        )
        and len(tracks_to_stop_other) == 0
    )

    if is_scene_already_playing:
        tracks_to_start = []
        tracks_to_stop = list(tracks_with_clip)
    else:
        tracks_to_start = tracks_with_clip
        tracks_to_stop = tracks_to_stop_other

    self._last_launched_scene = scene
    self._scene_started_page = target_page

    if not tracks_to_start and not tracks_to_stop:
        self.status.config(
            text=f"Aucun clip dans la scène {scene + 1}", fg="#fbbf24"
        )
        return

    q_mode = (
        self.quantize_mode.get() if hasattr(self, "quantize_mode") else "1 TEMPS"
    )
    is_grid_active = (
        getattr(self, "_master_timer_id", None) is not None
        and self.next_beat_time is not None
    )

    if not hasattr(self, "_pending_launches"):
        self._pending_launches = {}
    if not hasattr(self, "pending_scene"):
        self.pending_scene = [None] * TRACKS
    if not hasattr(self, "pending_page"):
        self.pending_page = [None] * TRACKS

    for track in tracks_to_start + tracks_to_stop:
        old_job = self._pending_launches.pop(track, None)
        if old_job is not None:
            old_after_id, old_scene = old_job
            try:
                self.root.after_cancel(old_after_id)
            except Exception:
                pass
            self.pending_scene[track] = None
            self.pending_page[track] = None
            if old_scene != scene:
                self.refresh_pad(track, old_scene)

    def _execute_scene_bundle():
        was_running = bool(getattr(self, "clock_running", False))
        is_visible = int(getattr(self, "current_page", 0)) == target_page
        touched_pads = set()

        # 1. Purge d'abord TOUS les états d'attente avant d'allumer les pads
        for track in tracks_to_start + tracks_to_stop:
            self._pending_launches.pop(track, None)
            self.pending_scene[track] = None
            self.pending_page[track] = None

        # 2. Démarre tous les clips de la scène cible
        for track in tracks_to_start:
            sound = page_sounds[track][scene]
            if sound is None:
                continue
            prev = self.active_scene[track]
            self.stop_track(track)
            self.active_scene[track] = scene
            APCmini_pages.set_track_playing_page(self, track, target_page)
            self.update_track_output(track)
            self.audio_engine.play_track(
                track,
                sound,
                delay_ms=self.track_delay_ms[track],
                send_amount=self.track_send[track],
                loop=not is_clip_oneshot(self, track, scene),
            )
            if is_visible:
                if prev is not None and prev != scene:
                    touched_pads.add((track, prev))
                touched_pads.add((track, scene))

        # 3. Stoppe les pistes non présentes dans la scène cible
        for track in tracks_to_stop:
            prev = self.active_scene[track]
            self.stop_track(track)
            self.active_scene[track] = None
            APCmini_pages.set_track_playing_page(self, track, None)
            if is_visible:
                if prev is not None:
                    touched_pads.add((track, prev))
                touched_pads.add((track, scene))

        if APCmini_metronome._has_active_clips(self):
            self._last_launched_scene = scene
            self._scene_started_page = target_page
            if not was_running:
                APCmini_metronome._ensure_clock_started(self)
                self._scene_started_beat = 0
            else:
                bpb = self.beats_per_bar()
                cur_b = max(0, int(getattr(self, "_metronome_beat", 1)) - 1)
                self._scene_started_beat = cur_b - (cur_b % bpb)
        else:
            self._scene_started_beat = None
            APCmini_metronome._stop_clock_if_idle(self)

        # 4. Rafraîchit tous les pads et LEDs MK2 une fois tous les états stabilisés
        if is_visible:
            for t_pad, s_pad in touched_pads:
                self.refresh_pad(t_pad, s_pad)
            if hasattr(self, "sync_hardware_leds"):
                self.sync_hardware_leds()

    if not is_grid_active or q_mode == "INSTANT":
        _execute_scene_bundle()
    else:
        target = self._next_quantized_time()
        delay_ms = max(0, int(round((target - time.perf_counter()) * 1000)))

        for track in tracks_to_start + tracks_to_stop:
            self.pending_scene[track] = scene
            self.pending_page[track] = target_page
            self.refresh_pad(track, scene)

        after_id = self.root.after(delay_ms, _execute_scene_bundle)
        for track in tracks_to_start + tracks_to_stop:
            self._pending_launches[track] = (after_id, scene)

    if is_scene_already_playing:
        self.status.config(
            text=f"⏹ Arrêt de la Scène {scene + 1} ({len(tracks_to_stop)} clip(s))",
            fg="#fbbf24",
        )
    else:
        msg = f"▶ Scène {scene + 1} lancée - {len(tracks_to_start)} clip(s)"
        if tracks_to_stop:
            msg += f" ({len(tracks_to_stop)} piste(s) arrêtée(s))"
        self.status.config(text=msg, fg="#86efac")
def delete_zone_clips(self, track_start, track_end, scene_start, scene_end):
    """Supprime tous les clips présents dans le rectangle sélectionné."""
    import APCmini_pages
    import APCmini_undo

    APCmini_undo.record_zone_before_change(
        self,
        track_start,
        track_end,
        scene_start,
        scene_end,
        label="Suppression zone",
    )

    t_min, t_max = min(track_start, track_end), max(track_start, track_end)
    s_min, s_max = min(scene_start, scene_end), max(scene_start, scene_end)

    targets = [
        (t, s)
        for t in range(t_min, t_max + 1)
        for s in range(s_min, s_max + 1)
        if self.sounds[t][s] is not None
        or (
            hasattr(self, "raw_sounds")
            and self.raw_sounds[t][s] is not None
        )
    ]

    if not targets:
        self.status.config(
            text="Aucun clip dans la zone sélectionnée.", fg="#fbbf24"
        )
        return

    if not messagebox.askyesno(
        "Supprimer la zone ?",
        f"Supprimer définitivement {len(targets)} clip(s)\n"
        f"(Scènes {s_min + 1}-{s_max + 1} / Pistes {t_min + 1}-{t_max + 1}) ?",
        parent=self.root,
    ):
        return

    deleted = 0
    for track, scene in targets:
        key = (track, scene)
        path = self.clip_paths.get(key)
        if self.active_scene[track] == scene:
            self.stop_track(track)
            self.active_scene[track] = None
        try:
            if path and path.exists():
                path.unlink()
            self.sounds[track][scene] = None
            if hasattr(self, "raw_sounds"):
                self.raw_sounds[track][scene] = None
            self.clip_paths.pop(key, None)
            if hasattr(self, "warped_pads"):
                self.warped_pads.discard(key)
            if hasattr(self, "clip_bpms"):
                self.clip_bpms.pop(key, None)
            if hasattr(self, "applied_warp_bpms"):
                self.applied_warp_bpms.pop(key, None)
            if hasattr(self, "_warped_cache"):
                self._warped_cache.pop(key, None)
            if hasattr(self, "_active_warps"):
                self._active_warps.pop(key, None)
            self.refresh_pad(track, scene)
            deleted += 1
        except OSError as error:
            print(f"Erreur suppression {path} : {error}")

    save_session_warp_state(self)
    if hasattr(self, "warp_sync_btn"):
        import APCmini_pads

        unsynced = sum(
            1
            for (t, s) in getattr(self, "warped_pads", set())
            if self.sounds[t][s] is not None
            and (
                getattr(self, "applied_warp_bpms", {}).get((t, s)) is None
                or abs(
                    self.applied_warp_bpms[(t, s)]
                    - APCmini_pads.get_scene_target_bpm(self, s)
                )
                >= 0.2
            )
        )
        self.warp_sync_btn.config(
            text="⚡ WARP !" if unsynced > 0 else "⚡ WARP",
            bg="#dc2626" if unsynced > 0 else "#374151",
            fg="#ffffff",
        )

    self.sync_hardware_leds()
    self.status.config(
        text=f"{deleted} clip(s) supprimé(s) dans la zone.",
        fg="#86efac",
    )

def get_master_mixes_dir(self):
    """Retourne le dossier configuré pour les Mix Master (le crée si nécessaire)."""
    from pathlib import Path
    import APCmini_config

    cfg = APCmini_config.read_config()
    raw_dir = cfg.get("mixes_dir") or getattr(self, "mixes_dir", None)
    mix_dir = (
        Path(raw_dir).expanduser() if raw_dir else (self.clips_dir / "Mixes")
    )
    mix_dir.mkdir(parents=True, exist_ok=True)
    return mix_dir

def open_master_mixes_folder(self):
    """Ouvre le répertoire des Mix Master dans l'Explorateur Windows."""
    import os

    try:
        mix_dir = get_master_mixes_dir(self)
        os.startfile(str(mix_dir))
        if hasattr(self, "status"):
            self.status.config(
                text=f"Dossier Mix ouvert : {mix_dir}", fg="#93c5fd"
            )
    except Exception as err:
        if hasattr(self, "status"):
            self.status.config(
                text=f"Impossible d'ouvrir le dossier Mix : {err}",
                fg="#f87171",
            )

# [MISTER_ED_RESSOURCES_START]
def get_resources_dir(self):
    """Retourne le dossier préféré des ressources musicales (ou None si non défini)."""
    from pathlib import Path
    import APCmini_config

    cfg = APCmini_config.read_config()
    raw_dir = str(cfg.get("resources_dir") or getattr(self, "resources_dir", "") or "").strip()
    if not raw_dir:
        return None
    return Path(raw_dir).expanduser()


def open_resources_folder(self):
    """Ouvre le dossier préféré des ressources musicales dans l'Explorateur Windows."""
    import os
    from tkinter import messagebox

    res_dir = get_resources_dir(self)
    if res_dir is None or not res_dir.is_dir():
        if hasattr(self, "status"):
            self.status.config(
                text="Aucun dossier Ressources valide configuré (ouvre le Setup).",
                fg="#fbbf24",
            )
        messagebox.showinfo(
            "Dossier des ressources",
            "Configure d'abord ton dossier préféré des ressources musicales dans le Setup.",
            parent=getattr(self, "root", None),
        )
        return
    try:
        os.startfile(str(res_dir))
        if hasattr(self, "status"):
            self.status.config(
                text=f"Dossier Ressources ouvert : {res_dir}",
                fg="#93c5fd",
            )
    except Exception as err:
        if hasattr(self, "status"):
            self.status.config(
                text=f"Impossible d'ouvrir le dossier Ressources : {err}",
                fg="#f87171",
            )
# [MISTER_ED_RESSOURCES_END]


# [MISTER_ED_SCENE_LABELS_START]
def open_clips_folder(self):
    """Ouvre le dossier des clips des pads (self.clips_dir) dans l'Explorateur Windows."""
    import os
    from pathlib import Path
    from tkinter import messagebox

    clips_dir = getattr(self, "clips_dir", None)
    if clips_dir is None:
        return
    clips_path = Path(clips_dir).expanduser()
    if not clips_path.is_dir():
        if hasattr(self, "status"):
            self.status.config(
                text=f"Dossier Clips introuvable : {clips_path}",
                fg="#fbbf24",
            )
        messagebox.showinfo(
            "Dossier des clips",
            f"Le dossier des clips est introuvable :\n{clips_path}",
            parent=getattr(self, "root", None),
        )
        return
    try:
        os.startfile(str(clips_path))
        if hasattr(self, "status"):
            self.status.config(
                text=f"Dossier Clips ouvert : {clips_path}",
                fg="#93c5fd",
            )
    except Exception as err:
        if hasattr(self, "status"):
            self.status.config(
                text=f"Impossible d'ouvrir le dossier Clips : {err}",
                fg="#f87171",
            )
# [MISTER_ED_SCENE_LABELS_END]

def toggle_master_mix_recording(self):
    """Arme ou arrête l'enregistrement du Master Mix stéréo en WAV 24-bit."""
    from datetime import datetime
    import soundfile as sf

    if self.audio_engine is None:
        return

    if not getattr(self, "_master_mix_recording", False):
        self._master_mix_recording = True
        self.audio_engine.start_mix_recording(wait_for_audio=True)
        if hasattr(self, "mix_rec_btn"):
            self.mix_rec_btn.config(
                text="⏹ STOP MIX", bg="#dc2626", fg="#ffffff"
            )
        if hasattr(self, "status"):
            self.status.config(
                text="⏺ Mix armé : l'enregistrement démarrera dès la lecture d'un clip...",
                fg="#fbbf24",
            )
    else:
        self._master_mix_recording = False
        mix_data = self.audio_engine.stop_mix_recording()
        if hasattr(self, "mix_rec_btn"):
            self.mix_rec_btn.config(
                text="⏺ REC MIX", bg="#1f2937", fg="#f87171"
            )

        if mix_data is None or len(mix_data) == 0:
            if hasattr(self, "status"):
                self.status.config(
                    text="Enregistrement Mix annulé (aucun son joué).",
                    fg="#fbbf24",
                )
            return

        mixes_dir = get_master_mixes_dir(self)
        stamp = datetime.now().strftime("%Y-%m-%d_%H%Mm%S")
        bpm_tag = int(self.bpm.get()) if hasattr(self, "bpm") else 120
        dest = mixes_dir / f"Mix_{stamp}_{bpm_tag}Bpm.wav"

        sr = self.audio_engine.samplerate
        dur_sec = len(mix_data) / float(sr)
        mins, secs = int(dur_sec // 60), dur_sec % 60
        dur_str = f"{mins}m {secs:04.1f}s" if mins > 0 else f"{secs:.1f}s"

        try:
            sf.write(str(dest), mix_data, sr, subtype="PCM_24")
            if hasattr(self, "status"):
                self.status.config(
                    text=f"✓ Master Mix sauvegardé ({dur_str}) : {dest.name}",
                    fg="#86efac",
                )
        except Exception as err:
            if hasattr(self, "status"):
                self.status.config(
                    text=f"Erreur sauvegarde Mix : {err}", fg="#f87171"
                )

def toggle_zone_warp(self, track_start, track_end, scene_start, scene_end):
    """Active ou désactive le Warping par lot sur tous les clips du rectangle sélectionné."""
    t_min, t_max = min(track_start, track_end), max(track_start, track_end)
    s_min, s_max = min(scene_start, scene_end), max(scene_start, scene_end)

    targets = [
        (t, s)
        for t in range(t_min, t_max + 1)
        for s in range(s_min, s_max + 1)
        if self.sounds[t][s] is not None
    ]
    if not targets:
        self.status.config(
            text="Aucun clip dans la zone sélectionnée.", fg="#fbbf24"
        )
        return

    warped_set = getattr(self, "warped_pads", set())
    enable_warp = any(key not in warped_set for key in targets)

    if not enable_warp:
        for t, s in targets:
            key = (t, s)
            warped_set.discard(key)
            if hasattr(self, "applied_warp_bpms"):
                self.applied_warp_bpms.pop(key, None)
            if (
                hasattr(self, "raw_sounds")
                and self.raw_sounds[t][s] is not None
            ):
                self.sounds[t][s] = self.raw_sounds[t][s]
            self.refresh_pad(t, s)
        save_session_warp_state(self)
        self.status.config(
            text=f"Warping désactivé sur {len(targets)} clip(s).", fg="#86efac"
        )
    else:
        started = 0
        for t, s in targets:
            key = (t, s)
            if key in warped_set:
                continue
            path = self.clip_paths.get(key)
            raw_ref = (
                self.raw_sounds[t][s]
                if hasattr(self, "raw_sounds")
                and self.raw_sounds[t][s] is not None
                else self.sounds[t][s]
            )
            if raw_ref is not None and path:
                _run_pad_warp_async(self, t, s, raw_ref, path)
                started += 1
        self.status.config(
            text=f"⏳ Warping lancé sur {started} clip(s) de la zone...",
            fg="#fbbf24",
        )

def toggle_zone_loop_mode(
    self, track_start, track_end, scene_start, scene_end
):
    """Bascule tout le bloc sélectionné entre LOOP et ONE-SHOT ([1S])."""
    t_min, t_max = min(track_start, track_end), max(track_start, track_end)
    s_min, s_max = min(scene_start, scene_end), max(scene_start, scene_end)

    targets = [
        (t, s)
        for t in range(t_min, t_max + 1)
        for s in range(s_min, s_max + 1)
        if self.sounds[t][s] is not None and self.clip_paths.get((t, s))
    ]
    if not targets:
        self.status.config(
            text="Aucun clip dans la zone sélectionnée.", fg="#fbbf24"
        )
        return

    make_oneshot = any(not is_clip_oneshot(self, t, s) for t, s in targets)
    changed = 0
    for t, s in targets:
        if is_clip_oneshot(self, t, s) != make_oneshot:
            toggle_clip_loop_mode(self, t, s)
            changed += 1

    mode_lbl = "ONE-SHOT ([1S])" if make_oneshot else "LOOP"
    self.status.config(
        text=f"✓ {changed} clip(s) passés en {mode_lbl}.", fg="#86efac"
    )

def normalize_zone_clips(
    self, track_start, track_end, scene_start, scene_end, target_db=-0.5
):
    """Normalise à -0.5 dB tous les clips présents dans le rectangle sélectionné (RAM + disque + Warp)."""
    import APCmini_pages
    import APCmini_undo

    APCmini_undo.record_zone_before_change(
        self,
        track_start,
        track_end,
        scene_start,
        scene_end,
        label="Normalisation zone",
    )

    t_min, t_max = min(track_start, track_end), max(track_start, track_end)
    s_min, s_max = min(scene_start, scene_end), max(scene_start, scene_end)

    targets = [
        (t, s)
        for t in range(t_min, t_max + 1)
        for s in range(s_min, s_max + 1)
        if self.sounds[t][s] is not None
        and self.clip_paths.get((t, s)) is not None
    ]
    if not targets:
        self.status.config(
            text="Aucun clip à normaliser dans la zone sélectionnée.",
            fg="#fbbf24",
        )
        return

    sr = (
        self.audio_engine.samplerate
        if getattr(self, "audio_engine", None)
        else 44100
    )
    target_lin = 10.0 ** (float(target_db) / 20.0)
    warped_set = getattr(self, "warped_pads", set())
    normalized_count = 0

    for track, scene in targets:
        key = (track, scene)
        path = self.clip_paths.get(key)
        if not path or not path.exists():
            continue

        raw_buf = (
            self.raw_sounds[track][scene]
            if hasattr(self, "raw_sounds")
            and self.raw_sounds[track][scene] is not None
            else self.sounds[track][scene]
        )
        if raw_buf is None or len(raw_buf) == 0:
            continue

        peak = float(np.max(np.abs(raw_buf)))
        if peak < 1e-6:
            continue

        gain = target_lin / peak
        norm_raw = np.ascontiguousarray(
            np.clip(raw_buf * gain, -1.0, 1.0), dtype=np.float32
        )

        try:
            sf.write(str(path), norm_raw, sr, subtype="FLOAT")
        except Exception as err:
            print(f"Erreur normalisation {path} : {err}")
            continue

        if hasattr(self, "raw_sounds"):
            self.raw_sounds[track][scene] = norm_raw

        if hasattr(self, "_warped_cache"):
            self._warped_cache.pop(key, None)

        if key in warped_set:
            if hasattr(self, "applied_warp_bpms"):
                self.applied_warp_bpms.pop(key, None)
            _run_pad_warp_async(self, track, scene, norm_raw, path)
        else:
            self.sounds[track][scene] = norm_raw
            if self.active_scene[track] == scene and self.audio_engine is not None:
                with self.audio_engine._lock:
                    trk = self.audio_engine._tracks[track]
                    if trk["audio"] is not None and len(norm_raw) > 0:
                        rel_pos = trk["pos"] / float(max(1, len(trk["audio"])))
                        trk["audio"] = norm_raw
                        trk["pos"] = int(rel_pos * len(norm_raw)) % len(
                            norm_raw
                        )
            self.refresh_pad(track, scene)

        normalized_count += 1

    save_session_warp_state(self)
    APCmini_pages.mark_set_dirty(self, True)
    APCmini_pages.refresh_page_buttons(self)
    self.status.config(
        text=f"✓ {normalized_count} clip(s) normalisé(s) à {target_db} dB dans la zone.",
        fg="#86efac",
    )

def copy_zone_clips(self, track_start, track_end, scene_start, scene_end):
    """Mémorise le bloc rectangulaire complet (buffers RAM brut & warpé, fichiers et métadonnées Warp)."""
    t_min, t_max = min(track_start, track_end), max(track_start, track_end)
    s_min, s_max = min(scene_start, scene_end), max(scene_start, scene_end)

    items = []
    for t in range(t_min, t_max + 1):
        for s in range(s_min, s_max + 1):
            key = (t, s)
            path = self.clip_paths.get(key)
            if self.sounds[t][s] is not None and path and path.exists():
                raw_buf = (
                    self.raw_sounds[t][s]
                    if hasattr(self, "raw_sounds")
                    and self.raw_sounds[t][s] is not None
                    else self.sounds[t][s]
                )
                items.append({
                    "dt": t - t_min,
                    "ds": s - s_min,
                    "path": path,
                    "sound": self.sounds[t][s].copy(),
                    "raw_sound": raw_buf.copy(),
                    "is_warped": key in getattr(self, "warped_pads", set()),
                    "src_bpm": getattr(self, "clip_bpms", {}).get(key),
                    "applied_bpm": getattr(self, "applied_warp_bpms", {}).get(
                        key
                    ),
                })

    if not items:
        self.status.config(
            text="Aucun clip à copier dans cette zone.", fg="#fbbf24"
        )
        return

    self._zone_clipboard = {
        "width": t_max - t_min + 1,
        "height": s_max - s_min + 1,
        "items": items,
    }
    self.clip_clipboard = None
    self.status.config(
        text=f"📋 Zone copiée ({len(items)} clip(s)) - clic droit sur le pad haut-gauche cible → Coller Zone.",
        fg="#38bdf8",
    )

def paste_zone_clips(self, anchor_track, anchor_scene):
    """Colle instantanément le bloc mémorisé avec ses buffers déjà warpés au sample exact."""
    zone_data = getattr(self, "_zone_clipboard", None)
    if not zone_data or not zone_data.get("items"):
        return False

    items = zone_data["items"]
    out_of_bounds = [
        it
        for it in items
        if anchor_track + it["dt"] >= TRACKS
        or anchor_scene + it["ds"] >= SCENES
    ]
    if out_of_bounds:
        messagebox.showwarning(
            "Zone trop grande",
            f"Le bloc ({zone_data['height']}L × {zone_data['width']}C) déborde de la grille depuis "
            f"S{anchor_scene + 1}/T{anchor_track + 1}.",
            parent=self.root,
        )
        return True

    conflicts = [
        it
        for it in items
        if self.sounds[anchor_track + it["dt"]][anchor_scene + it["ds"]]
        is not None
    ]
    if conflicts:
        if not messagebox.askyesno(
            "Remplacer les clips existants ?",
            f"{len(conflicts)} pad(s) de destination contiennent déjà un clip.\nLes remplacer ?",
            parent=self.root,
        ):
            return True

    for attr, default in (
        ("raw_sounds", [[None for _ in range(SCENES)] for _ in range(TRACKS)]),
        ("warped_pads", set()),
        ("clip_bpms", {}),
        ("applied_warp_bpms", {}),
        ("_warped_cache", {}),
    ):
        if not hasattr(self, attr):
            setattr(self, attr, default)

    self.clips_dir.mkdir(parents=True, exist_ok=True)
    cur_p = int(getattr(self, "current_page", 0))
    prefix = f"P{cur_p + 1}_" if cur_p > 0 else ""
    target_bpm = float(self.bpm.get()) if hasattr(self, "bpm") else 120.0
    pasted = 0
    needs_rewarp = False

    for it in items:
        t_dest = anchor_track + it["dt"]
        s_dest = anchor_scene + it["ds"]
        dest_key = (t_dest, s_dest)
        src_path = it["path"]
        if not src_path.exists():
            continue

        if self.active_scene[t_dest] == s_dest:
            self.stop_track(t_dest)
            self.active_scene[t_dest] = None

        old_path = self.clip_paths.get(dest_key)
        clean_name = re.sub(
            r"^(?:P\d+_)?S\d+\+T\d+_",
            "",
            src_path.stem,
            flags=re.IGNORECASE,
        )
        dest_path = (
            self.clips_dir
            / f"{prefix}S{s_dest + 1}+T{t_dest + 1}_{clean_name}{src_path.suffix.lower()}"
        )

        try:
            if old_path and old_path.exists() and old_path != dest_path:
                old_path.unlink()
            if src_path.resolve() != dest_path.resolve():
                shutil.copy2(src_path, dest_path)

            raw_copy = it["raw_sound"].copy()
            warped_copy = it["sound"].copy()

            self.raw_sounds[t_dest][s_dest] = raw_copy
            self.sounds[t_dest][s_dest] = warped_copy
            self.clip_paths[dest_key] = dest_path

            src_bpm = it.get("src_bpm")
            app_bpm = it.get("applied_bpm")

            if src_bpm is not None:
                self.clip_bpms[dest_key] = float(src_bpm)
            else:
                self.clip_bpms.pop(dest_key, None)

            if it.get("is_warped"):
                self.warped_pads.add(dest_key)
                if app_bpm is not None:
                    self.applied_warp_bpms[dest_key] = float(app_bpm)
                    if src_bpm is not None:
                        self._warped_cache[dest_key] = (
                            float(src_bpm),
                            float(app_bpm),
                            warped_copy,
                        )
                    if abs(float(app_bpm) - target_bpm) >= 0.2:
                        needs_rewarp = True
                else:
                    self.applied_warp_bpms.pop(dest_key, None)
                    needs_rewarp = True
            else:
                self.warped_pads.discard(dest_key)
                self.applied_warp_bpms.pop(dest_key, None)
                self._warped_cache.pop(dest_key, None)

            self.refresh_pad(t_dest, s_dest)
            pasted += 1
        except Exception as err:
            print(f"Erreur collage zone {dest_path} : {err}")

    if needs_rewarp and hasattr(self, "warp_sync_btn"):
        self.warp_sync_btn.config(text="⚡ WARP !", bg="#dc2626", fg="#ffffff")

    save_session_warp_state(self)
    self.sync_hardware_leds()
    self.status.config(
        text=f"✓ {pasted} clip(s) collés (Warp conservé à l'identique).",
        fg="#86efac",
    )
    return True

def start_move_zone_clips(
    self, track_start, track_end, scene_start, scene_end
):
    """Arme le déplacement d'une zone rectangulaire vers le prochain pad cliqué."""
    t_min, t_max = min(track_start, track_end), max(track_start, track_end)
    s_min, s_max = min(scene_start, scene_end), max(scene_start, scene_end)

    items = [
        (t, s)
        for t in range(t_min, t_max + 1)
        for s in range(s_min, s_max + 1)
        if self.sounds[t][s] is not None
    ]
    if not items:
        self.status.config(
            text="Aucun clip à déplacer dans cette zone.", fg="#fbbf24"
        )
        return

    self._pending_zone_move = (t_min, t_max, s_min, s_max)
    self.status.config(
        text=f"➔ Clique sur le pad haut-gauche de destination pour déplacer les {len(items)} clip(s)...",
        fg="#38bdf8",
    )

def move_zone_clips(self, anchor_track, anchor_scene):
    """Déplace tout le bloc vers (anchor_track, anchor_scene) et efface les pads sources."""
    bounds = getattr(self, "_pending_zone_move", None)
    if bounds is None:
        return False
    self._pending_zone_move = None

    t_min, t_max, s_min, s_max = bounds
    dt_shift = anchor_track - t_min
    ds_shift = anchor_scene - s_min
    if dt_shift == 0 and ds_shift == 0:
        return True

    copy_zone_clips(self, t_min, t_max, s_min, s_max)
    zone_data = getattr(self, "_zone_clipboard", None)
    if not zone_data:
        return True

    out_of_bounds = [
        it
        for it in zone_data["items"]
        if anchor_track + it["dt"] >= TRACKS
        or anchor_scene + it["ds"] >= SCENES
    ]
    if out_of_bounds:
        self._zone_clipboard = None
        messagebox.showwarning(
            "Destination hors grille",
            "La zone déplacée déborde de la grille 8×8.",
            parent=self.root,
        )
        return True

    new_coords = {
        (anchor_track + it["dt"], anchor_scene + it["ds"])
        for it in zone_data["items"]
    }
    old_coords = {
        (t_min + it["dt"], s_min + it["ds"]) for it in zone_data["items"]
    }

    paste_zone_clips(self, anchor_track, anchor_scene)
    self._zone_clipboard = None

    for t_old, s_old in old_coords - new_coords:
        key = (t_old, s_old)
        if self.active_scene[t_old] == s_old:
            self.stop_track(t_old)
            self.active_scene[t_old] = None
        old_p = self.clip_paths.pop(key, None)
        if old_p and old_p.exists():
            try:
                old_p.unlink()
            except OSError:
                pass
        self.sounds[t_old][s_old] = None
        if hasattr(self, "raw_sounds"):
            self.raw_sounds[t_old][s_old] = None
        if hasattr(self, "warped_pads"):
            self.warped_pads.discard(key)
        if hasattr(self, "clip_bpms"):
            self.clip_bpms.pop(key, None)
        if hasattr(self, "applied_warp_bpms"):
            self.applied_warp_bpms.pop(key, None)
        if hasattr(self, "_warped_cache"):
            self._warped_cache.pop(key, None)
        self.refresh_pad(t_old, s_old)

    save_session_warp_state(self)
    self.sync_hardware_leds()
    self.status.config(text="✓ Zone déplacée avec succès.", fg="#86efac")
    return True

############# Partie 1 / 2 - load_clips : Lecture session_warp.json & Rechargement Preset complet #############
def load_clips(self):
    """Restaure le BPM, le dernier Preset (4 pages A..D) ou les clips de la session dès le démarrage."""
    import json
    import APCmini_pages

    APCmini_pages.ensure_pages_initialized(self)

    for attr, default in (
        ("raw_sounds", [[None for _ in range(SCENES)] for _ in range(TRACKS)]),
        ("clip_bpms", {}),
        ("warped_pads", set()),
        ("applied_warp_bpms", {}),
        ("_warped_cache", {}),
    ):
        if not hasattr(self, attr):
            setattr(self, attr, default)

    if not self.clips_dir.exists():
        print(f"Dossier introuvable : {self.clips_dir}")
        return

    saved_warped = set()
    saved_bpms = {}
    saved_applied = {}
    last_preset = None
    saved_bpm = None
    saved_sig = None

    state_file = self.clips_dir / "session_warp.json"
    if state_file.exists():
        try:
            st = json.loads(state_file.read_text(encoding="utf-8"))
            if isinstance(st, dict):
                saved_warped = set(st.get("warped_pads", []))
                saved_bpms = st.get("clip_bpms", {})
                saved_applied = st.get("applied_warp_bpms", {})
                last_preset = st.get("last_preset")
                saved_bpm = st.get("bpm")
                saved_sig = st.get("time_signature")
        except Exception:
            pass

    if saved_bpm is not None and hasattr(self, "bpm"):
        self.bpm.set(int(saved_bpm))
        if hasattr(self, "on_bpm_changed"):
            self.on_bpm_changed()
    if saved_sig and hasattr(self, "time_signature"):
        self.time_signature.set(str(saved_sig))

    # Démarrage rapide sur grille vide : remet à zéro les Follow Actions et liste les presets
    self.scene_follow_enabled = False
    self.scene_follow_actions = {}
    for bank in getattr(self, "page_banks", []):
        bank["scene_follow_enabled"] = False
        bank["scene_follow_actions"] = {}

    try:
        import APCmini_pads

        APCmini_pads.refresh_scene_follow_buttons(self)
    except Exception:
        pass

    try:
        import APCmini_presets

        APCmini_presets.refresh_preset_list(self)
    except Exception:
        pass

    self._current_loaded_preset = None
    if hasattr(self, "preset_var"):
        self.preset_var.set("")
    if hasattr(self, "preset_combo"):
        self.preset_combo.set("")
    APCmini_pages.switch_page(self, 0, silent=True)
    APCmini_pages.mark_set_dirty(self, False)
    if hasattr(self, "status"):
        self.status.config(
            text="Grille vide pr\u00eate \u2014 choisis un preset dans la liste pour le charger.",
            fg="#86efac",
        )
    return
