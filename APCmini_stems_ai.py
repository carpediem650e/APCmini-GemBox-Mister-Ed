# APCmini_stems_ai.py
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import messagebox

from APCmini_config import SCENES, TRACKS

def _find_target_tracks(self, src_track, src_scene):
    """Trouve 4 pistes libres sur la scène (en priorité juste à droite de src_track)."""
    right_free = [t for t in range(src_track + 1, TRACKS) if self.sounds[t][src_scene] is None]
    if len(right_free) >= 4:
        return src_scene, right_free[:4]

    same_scene_free = [t for t in range(TRACKS) if t != src_track and self.sounds[t][src_scene] is None]
    if len(same_scene_free) >= 4:
        return src_scene, same_scene_free[:4]

    for s in range(SCENES):
        if s != src_scene:
            free_tracks = [t for t in range(TRACKS) if self.sounds[t][s] is None]
            if len(free_tracks) >= 4:
                return s, free_tracks[:4]

    return None, []

def _hidden_subprocess_kwargs() -> dict:
    """Masque la console Windows lors des appels subprocess (py / demucs / pip)."""
    kw = {}
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if flags:
        kw["creationflags"] = flags
    if hasattr(subprocess, "STARTUPINFO"):
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        kw["startupinfo"] = si
    return kw

def _ensure_demucs_installed(self):
    """Vérifie si demucs est installé et propose de l'installer si besoin."""
    runner = [sys.executable] if not getattr(sys, "frozen", False) else ["py"]
    try:
        res = subprocess.run(runner + ["-c", "import demucs"], capture_output=True, text=True, timeout=10, **_hidden_subprocess_kwargs())
        if res.returncode == 0:
            return True
    except Exception:
        pass

    if not messagebox.askyesno(
        "Installer le moteur IA Demucs ?",
        "Le module IA 'demucs' n'est pas encore installé.\n"
        "L'installer maintenant ? (~1 à 2 min, fonctionne ensuite 100 % hors-ligne)",
        parent=self.root,
    ):
        return False

    self.root.config(cursor="watch")
    if hasattr(self, "status"):
        self.status.config(text="⏳ Installation de Demucs en cours...", fg="#fbbf24")
    self.root.update()
    try:
        subprocess.check_call(runner + ["-m", "pip", "install", "demucs"], **_hidden_subprocess_kwargs())
        return True
    except Exception as err:
        messagebox.showerror("Erreur d'installation", f"Impossible d'installer demucs :\n{err}", parent=self.root)
        return False
    finally:
        self.root.config(cursor="")

def split_clip_into_4_stems(self, track, scene):
    """Sépare un clip en 4 stems (DRUMS, BASS, OTHER, VOCALS) via Demucs en arrière-plan."""
    if getattr(self, "_ai_stems_running", False):
        return

    key = (track, scene)
    src_path = self.clip_paths.get(key)
    sound = self.sounds[track][scene]
    if sound is None or not src_path or not Path(src_path).exists():
        return

    target_scene, target_tracks = _find_target_tracks(self, track, scene)
    if target_scene is None:
        messagebox.showwarning("Manque de pistes libres", "Il faut 4 pads libres sur la scène pour accueillir Drums, Bass, Other et Vocals.", parent=self.root)
        return

    if not _ensure_demucs_installed(self):
        return

    tracks_str = ", ".join(f"T{t + 1}" for t in target_tracks)
    if not messagebox.askyesno(
        "Séparation IA 4 Stems",
        f"Éclater « {Path(src_path).name} » sur Scène {target_scene + 1} ({tracks_str}) ?\n"
        "• [DRUMS] • [BASS] • [OTHER] • [VOCALS]",
        parent=self.root,
    ):
        return

    self._ai_stems_running = True
    self.root.config(cursor="watch")
    if hasattr(self, "status"):
        self.status.config(text=f"⏳ Extraction IA Stems sur « {Path(src_path).name} »...", fg="#fbbf24")

    loading_win = tk.Toplevel(self.root)
    loading_win.overrideredirect(True)
    loading_win.attributes("-topmost", True)
    loading_win.configure(bg="#1f2937", padx=24, pady=16, highlightthickness=2, highlightbackground="#38bdf8", cursor="watch")
    tk.Label(loading_win, text="🎛️ Extraction IA des 4 Stems (Demucs)", bg="#1f2937", fg="#ffffff", font=("Segoe UI", 11, "bold"), cursor="watch").pack(pady=(0, 6))
    tk.Label(loading_win, text=f"Calcul en cours sur « {Path(src_path).name[:32]} »...", bg="#1f2937", fg="#fbbf24", font=("Segoe UI", 10), cursor="watch").pack()
    try:
        import APCmini_dialogs
        APCmini_dialogs.center_on_parent(loading_win, self.root)
    except Exception:
        pass
    self.root.update()

    raw_ref = self.raw_sounds[track][scene] if hasattr(self, "raw_sounds") and self.raw_sounds[track][scene] is not None else sound
    sr = self.audio_engine.samplerate if getattr(self, "audio_engine", None) else 44100
    is_src_warped = key in getattr(self, "warped_pads", set())
    src_bpm = getattr(self, "clip_bpms", {}).get(key)
    base_name = Path(src_path).stem.split("_", 1)[-1] if "_" in Path(src_path).stem else Path(src_path).stem

    def _worker():
        import soundfile as sf
        tmp_dir = Path(tempfile.mkdtemp(prefix="apc_stems_"))
        try:
            in_wav = tmp_dir / "source_input.wav"
            sf.write(str(in_wav), raw_ref, sr, subtype="FLOAT")
            out_root = tmp_dir / "separated"
            runner = [sys.executable] if not getattr(sys, "frozen", False) else ["py"]
            proc = subprocess.run(runner + ["-m", "demucs", "-n", "htdemucs", "-o", str(out_root), str(in_wav)], capture_output=True, text=True, **_hidden_subprocess_kwargs())
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr[-350:] if proc.stderr else "Échec de Demucs")

            stems_folder = out_root / "htdemucs" / "source_input"
            generated = [(lbl, stems_folder / f"{k}.wav") for k, lbl in (("drums", "DRUMS"), ("bass", "BASS"), ("other", "OTHER"), ("vocals", "VOCALS"))]

            def _on_success():
                try:
                    from APCmini_clips import load_audio_buffer, save_session_warp_state
                    from APCmini_pads import refresh_pad
                    for (lbl, tmp_wav), t_dest in zip(generated, target_tracks):
                        dest_name = f"S{target_scene + 1}+T{t_dest + 1}_[{lbl}] {base_name}.wav"
                        dest_path = self.clips_dir / dest_name
                        shutil.copy2(tmp_wav, dest_path)
                        buf = load_audio_buffer(dest_path, sr)
                        self.raw_sounds[t_dest][target_scene] = buf
                        self.sounds[t_dest][target_scene] = buf
                        self.clip_paths[(t_dest, target_scene)] = dest_path
                        if src_bpm is not None:
                            self.clip_bpms[(t_dest, target_scene)] = float(src_bpm)
                        if is_src_warped:
                            self.warped_pads.add((t_dest, target_scene))
                        refresh_pad(self, t_dest, target_scene)

                    save_session_warp_state(self)
                    if is_src_warped and hasattr(self, "warp_sync_btn"):
                        self.warp_sync_btn.config(text="↻ WARP !", bg="#dc2626", fg="#ffffff")
                    if hasattr(self, "status"):
                        self.status.config(text=f"✔ 4 Stems IA créés sur Scène {target_scene + 1} ({tracks_str})", fg="#86efac")
                finally:
                    shutil.rmtree(tmp_dir, ignore_errors=True)
                    self._ai_stems_running = False
                    if loading_win.winfo_exists():
                        loading_win.destroy()
                    self.root.config(cursor="")

            self.root.after(0, _on_success)
        except Exception as err:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            def _on_error(e=err):
                self._ai_stems_running = False
                if loading_win.winfo_exists():
                    loading_win.destroy()
                self.root.config(cursor="")
                messagebox.showerror("Erreur Stems IA", str(e), parent=self.root)
            self.root.after(0, _on_error)

    threading.Thread(target=_worker, daemon=True).start()
