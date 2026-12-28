# ==============================================================================
# Programme          : APCmini_main.py
# Chef de Projet     : Mister Ed'
# Assistant en chef  : Gemini
# Rôle               : Point d'entrée principal avec verrou d'instance unique
#                      Windows (réactivation de la fenêtre existante + message
#                      explicite), ASIO et gestion propre de la boucle Tkinter.
# ==============================================================================

import ctypes
from ctypes import wintypes
import os
import signal

# Doit être défini avant tout import susceptible de charger sounddevice.
os.environ["SD_ENABLE_ASIO"] = "1"

from pathlib import Path
from tkinterdnd2 import TkinterDnD

import APCmini_config
from APCmini_interface import APCInterface
import APCmini_setup_dialog

_SINGLE_INSTANCE_MUTEX = None
WINDOW_TITLE = "APC GemBox Live - Clip Launcher & DJ Player"

def _activate_existing_instance() -> bool:
    """
    Vérifie via un Mutex Windows nommé si une instance tourne déjà.
    Si oui, ramène sa fenêtre au premier plan, affiche un message clair et renvoie True.
    """
    global _SINGLE_INSTANCE_MUTEX
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32 = ctypes.WinDLL("user32", use_last_error=True)

        mutex_name = "Local\\APC_GemBox_Live_SingleInstance_Mutex_v1"
        handle = kernel32.CreateMutexW(None, False, mutex_name)
        last_err = ctypes.get_last_error()
        _SINGLE_INSTANCE_MUTEX = handle

        # ERROR_ALREADY_EXISTS (183) -> une autre instance est déjà ouverte
        if handle and last_err == 183:
            found_hwnd = None

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def _enum_cb(hwnd, _lparam):
                nonlocal found_hwnd
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    if "APC GemBox Live" in buf.value:
                        found_hwnd = hwnd
                        return False
                return True

            user32.EnumWindows(_enum_cb, 0)
            if found_hwnd:
                # SW_RESTORE = 9 (restaure si minimisée)
                if user32.IsIconic(found_hwnd):
                    user32.ShowWindow(found_hwnd, 9)
                user32.SetForegroundWindow(found_hwnd)

            print(
                "[APC GemBox Live] Une instance est déjà ouverte — fenêtre ramenée au premier plan."
            )
            # MB_OK (0x0) | MB_ICONINFORMATION (0x40) | MB_TOPMOST (0x40000)
            user32.MessageBoxW(
                found_hwnd,
                "APC GemBox Live est déjà en cours d'exécution.\n\nLa fenêtre existante a été ramenée au premier plan.",
                "APC GemBox Live — Instance déjà active",
                0x00040040,
            )
            return True
    except Exception:
        pass
    return False

def main():
    if _activate_existing_instance():
        return

    root = TkinterDnD.Tk()

    # Identifiant Windows + icône par défaut pour TOUTES les fenêtres (Setup et Interface)
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "apc.gembox.live.1"
        )
    except Exception:
        pass

    if APCmini_config.ICON_FILE.exists():
        root.iconbitmap(default=str(APCmini_config.ICON_FILE))

    config = APCmini_config.read_config()
    clips_dir = config.get("clips_dir")
    if not clips_dir:
        config = APCmini_setup_dialog.show_setup(root, config)
        if config is None:
            root.destroy()
            return
        APCmini_config.CONFIG_FILE.write_text(
            APCmini_config.json.dumps(config, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    else:
        Path(clips_dir).expanduser().mkdir(parents=True, exist_ok=True)

    if config is None:
        root.destroy()
        return

    app = APCInterface(
        root,
        audio_device=config.get("audio_device"),
        metro_audio_device=config.get("metro_audio_device"),
        clips_dir=Path(config["clips_dir"]).expanduser(),
    )

    def _fit_top_left():
        if not root.winfo_exists():
            return
        import APCmini_scale

        APCmini_scale._fit_window_to_content(
            app, getattr(app, "_ui_scale", 1.0)
        )
        root.geometry("+0+0")

    _fit_top_left()
    root.after(60, _fit_top_left)

    def _on_sigint(_signum, _frame):
        print("\nFermeture propre demandée (Ctrl+C)...")
        root.after(0, app.close)

    signal.signal(signal.SIGINT, _on_sigint)

    def _poll_sigint():
        if root.winfo_exists():
            root.after(200, _poll_sigint)

    root.after(200, _poll_sigint)

    try:
        root.mainloop()
    except KeyboardInterrupt:
        app.close()

if __name__ == "__main__":
    main()
