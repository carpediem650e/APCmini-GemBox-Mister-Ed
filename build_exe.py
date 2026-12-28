# build_exe.py
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MAIN_SCRIPT = BASE_DIR / "APCmini_main.py"
ICON_PATH = BASE_DIR / "logo.ico"
LOGO_PNG = BASE_DIR / "logo.png"


def main():
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("Installation de PyInstaller en cours...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onefile",
        "--name",
        "APC_GemBox_Live",
        "--collect-all",
        "tkinterdnd2",
        "--collect-all",
        "soundfile",
        "--hidden-import",
        "mido.backends.rtmidi",
    ]

    if ICON_PATH.exists():
        cmd.extend(["--icon", str(ICON_PATH)])
        cmd.extend(["--add-data", f"{ICON_PATH};."])

    if LOGO_PNG.exists():
        cmd.extend(["--add-data", f"{LOGO_PNG};."])

    cmd.append(str(MAIN_SCRIPT))

    print("Compilation autonome de APC_GemBox_Live.exe en cours...")
    subprocess.check_call(cmd, cwd=str(BASE_DIR))
    print(f"\n✔ Compilation réussie ! Exécutable prêt : {BASE_DIR / 'dist' / 'APC_GemBox_Live.exe'}")


if __name__ == "__main__":
    main()
