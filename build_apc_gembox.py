"""
================================================================================
Fichier : build_apc_gembox.py
Projet  : APC GemBox Live — Mister Ed © Live
Rôle    : Compilation PyInstaller horodatée dans Releases/ (avec sauvegarde des
          sources .py/.md/.ico/.png dans le ZIP) et mise à jour directe de ./dist/.
Auteurs : Mister Ed © & son assistant en chef Gemini
================================================================================
"""

from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

APP_NAME = "APC GemBox Live"
ENTRY_SCRIPT = "APCmini_main.py"
ICON_FILE = "Gembox_icon.ico"
MISTER_ED_LOGO = "mister_ed_logo.png"
APP_LOGO = "logo.png"
VERSION_LABEL = "Version 3.1"
VERSION_TUPLE = (3, 1, 0, 0)
VERSION_STR = "3.1.0.0"

def write_build_info(base_dir: Path, stamp: str, build_date_fr: str) -> Path:
    """Génère build_info.json lu par la fenêtre 'À propos' de l'application."""
    info_path = base_dir / "build_info.json"
    data = {
        "version": VERSION_LABEL,
        "build_id": stamp,
        "build_date": build_date_fr,
    }
    info_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return info_path

def write_version_info(base_dir: Path) -> Path:
    """Crée un fichier de métadonnées Windows pour légitimer l'exécutable auprès d'Avast."""
    ver_path = base_dir / "version_info.txt"
    v_str = ", ".join(map(str, VERSION_TUPLE))
    content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({v_str}),
    prodvers=({v_str}),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
      StringTable(
        '040C04B0',
        [StringStruct('CompanyName', 'Mister Ed © Live'),
        StringStruct('FileDescription', 'APC GemBox Live — Clip Launcher & DJ Player'),
        StringStruct('FileVersion', '{VERSION_STR}'),
        StringStruct('InternalName', 'APCGemBoxLive'),
        StringStruct('LegalCopyright', 'Copyright © 2026 Mister Ed Live'),
        StringStruct('OriginalFilename', '{APP_NAME}.exe'),
        StringStruct('ProductName', 'APC GemBox Live'),
        StringStruct('ProductVersion', '{VERSION_STR}')])
      ]),
    VarFileInfo([VarStruct('Translation', [1036, 1200])])
  ]
)
"""
    ver_path.write_text(content, encoding="utf-8")
    return ver_path

def create_release_zip(zip_path: Path, built_app_folder: Path, base_dir: Path):
    """Crée un ZIP complet contenant l'exécutable compilé ET les sources .py/.md/.ico/.png (hors audio)."""
    source_exts = {".py", ".md", ".ico", ".json", ".spec", ".png"}
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in built_app_folder.rglob("*"):
            if file_path.is_file():
                arcname = Path(APP_NAME) / file_path.relative_to(built_app_folder)
                zf.write(file_path, arcname)

        for src_file in base_dir.iterdir():
            if src_file.is_file() and src_file.suffix.lower() in source_exts:
                zf.write(src_file, Path("Sources") / src_file.name)

def build():
    base_dir = Path(__file__).resolve().parent
    entry_path = base_dir / ENTRY_SCRIPT
    if not entry_path.exists():
        print(f"❌ Fichier principal introuvable : {entry_path}")
        sys.exit(1)

    now = datetime.now()
    stamp = now.strftime("%Y%m%d_%H%M")
    build_date_fr = now.strftime("%d/%m/%Y à %H:%M")

    # Ferme proprement toute instance précédente encore ouverte avant de remplacer dist/
    subprocess.run(
        ["taskkill", "/F", "/IM", f"{APP_NAME}.exe"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    releases_root = base_dir / "Releases"
    archive_dist_dir = releases_root / f"APC_GemBox_Live_{stamp}"
    work_dir = base_dir / "build" / f"work_{stamp}"
    fixed_dist_root = base_dir / "dist"
    fixed_app_dir = fixed_dist_root / APP_NAME

    releases_root.mkdir(exist_ok=True)
    fixed_dist_root.mkdir(exist_ok=True)

    ico_path = base_dir / ICON_FILE
    if not ico_path.exists():
        found_icos = list(base_dir.glob("*.ico"))
        if found_icos:
            ico_path = found_icos[0]

    med_logo_path = base_dir / MISTER_ED_LOGO
    app_logo_path = base_dir / APP_LOGO

    ver_path = write_version_info(base_dir)
    info_path = write_build_info(base_dir, stamp, build_date_fr)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--noupx",
        "--collect-all=tkinterdnd2",
        "--collect-all=mido",
        "--collect-all=rtmidi",
        "--hidden-import=mido.backends.rtmidi",
        f"--name={APP_NAME}",
        f"--version-file={ver_path}",
        f"--distpath={archive_dist_dir}",
        f"--workpath={work_dir}",
        f"--add-data={info_path};.",
    ]

    if ico_path.exists():
        cmd.append(f"--icon={ico_path}")
        cmd.append(f"--add-data={ico_path};.")

    if med_logo_path.exists():
        cmd.append(f"--add-data={med_logo_path};.")

    if app_logo_path.exists():
        cmd.append(f"--add-data={app_logo_path};.")

    cmd.append(str(entry_path))

    print(f"🚀 Lancement du build horodaté : {archive_dist_dir}")
    res = subprocess.run(cmd, cwd=str(base_dir))
    if res.returncode != 0:
        print("❌ Erreur lors de la compilation PyInstaller.")
        sys.exit(res.returncode)

    built_app_folder = archive_dist_dir / APP_NAME
    if built_app_folder.exists():
        shutil.copy2(info_path, built_app_folder / "build_info.json")
        if ico_path.exists():
            shutil.copy2(ico_path, built_app_folder / ico_path.name)
        if med_logo_path.exists():
            shutil.copy2(med_logo_path, built_app_folder / med_logo_path.name)
        if app_logo_path.exists():
            shutil.copy2(app_logo_path, built_app_folder / app_logo_path.name)

        if fixed_app_dir.exists():
            shutil.rmtree(fixed_app_dir, ignore_errors=True)
        shutil.copytree(built_app_folder, fixed_app_dir, dirs_exist_ok=True)

    zip_file = releases_root / f"APC_GemBox_Live_{stamp}.zip"
    create_release_zip(zip_file, built_app_folder, base_dir)

    print("\n✅ COMPILATION & SAUVEGARDE SOURCES TERMINÉES !")
    print(f"📌 Raccourci fixe (dist) : {fixed_app_dir / (APP_NAME + '.exe')}")
    print(f"📁 Archive horodatée    : {built_app_folder}")
    print(f"📦 Archive ZIP (+ .py)  : {zip_file}")

if __name__ == "__main__":
    build()

try:
    import make_release_zip
    make_release_zip.build_public_release_zip()
except Exception as _zip_err:
    print(f"Avertissement ZIP public : {_zip_err}")
