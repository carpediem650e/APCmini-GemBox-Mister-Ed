from pathlib import Path
import json
import re
import zipfile

WELCOME_TEXT = 'Bienvenue dans APC GemBox Live 3.0 !\n====================================\n\nMerci de tester cette station autonome de lancement de clips, looper et\nediteur audio concue pour le controleur Akai APC mini MK2 (et utilisable\naussi entierement a la souris et au clavier).\n\nDEMARRAGE RAPIDE\n----------------\n1. Decompressez l\'integralite de l\'archive dans un dossier de votre choix\n   (par exemple C:\\APC GemBox Live\\). Ne separez jamais l\'executable de\n   son dossier _internal.\n2. Lancez "APC GemBox Live.exe". L\'application s\'ouvre sur une grille vide.\n3. Choisissez votre interface audio dans la barre superieure (ASIO recommande,\n   ou ASIO4ALL si vous n\'avez pas de pilote ASIO materiel).\n4. Glissez-deposez vos fichiers audio sur les pads (ou utilisez le clic droit\n   sur un pad pour acceder aux infos, au Warp et au Clip Workbench).\n\nNOUVEAUTES CLES DE LA VERSION 3.0\n---------------------------------\n- BPM par scene (40..240) sous SCENE 1..8 (pages A, B, C, D) : chaque scene\n  pilote automatiquement le tempo maitre et le Warp de ses propres clips,\n  y compris lors des enchainements automatiques (Follow Actions).\n- Clip Workbench (clic droit -> Editer) :\n    * Shift + 3 clics      : blanchir une zone [T1 : T2] (rampes anti-clic)\n    * Alt + 3 clics        : stretch sur-place [S1 : S2] sans decaler la suite\n    * Ctrl + 3 clics       : deplacer un bloc [D1 : D2] (origine estompee)\n    * Ctrl+Shift + 2 clics : Fade In (droite) ou Fade Out (gauche)\n    * 1M..16M              : calage exact au sample pres\n    * Bouton Lissage       : gommage local des clics (interpolation d\'Hermite)\n    * Echap                : annule l\'action en cours (2e appui : ferme)\n- Historique Undo / Redo (Ctrl+Z / Ctrl+Y) cible par pad (25 etapes).\n- Bouton SHIFT seul de l\'APC mini MK2 protege par 4 frappes consecutives.\n- Extraction des 4 stems IA (Demucs) sans fenetre console (requiert Python\n  installe sur le PC uniquement pour cette option ; tout le reste fonctionne\n  sans Python).\n\nConsultez README.md pour le detail complet des raccourcis materiels MK2.\nBonnes sessions !\n'


def build_public_release_zip(base_dir: Path | None = None) -> Path:
    root = Path(base_dir) if base_dir is not None else Path(__file__).resolve().parent
    src = root / "dist" / "APC GemBox Live"
    if not src.is_dir():
        raise FileNotFoundError(f"Dossier introuvable : {src}")

    version_tag = "v3.0"
    info_file = root / "build_info.json"
    if info_file.is_file():
        try:
            data = json.loads(info_file.read_text(encoding="utf-8"))
            m = re.search(r"(\d+(?:\.\d+)+)", str(data.get("version", "")))
            if m:
                version_tag = f"v{m.group(1)}"
        except Exception:
            pass

    releases_dir = root / "Releases"
    releases_dir.mkdir(parents=True, exist_ok=True)
    out_zip = releases_dir / f"APC_GemBox_Live_{version_tag}_Windows.zip"
    if out_zip.exists():
        out_zip.unlink()

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for item in sorted(src.rglob("*")):
            rel = item.relative_to(src)
            if rel.parts and rel.parts[0].lower() == "clips":
                continue
            if len(rel.parts) == 1 and item.suffix.lower() in {".py", ".pyc"}:
                continue
            if item.is_file():
                zf.write(item, Path("APC GemBox Live") / rel)

        for extra in ("build_info.json", "README.md"):
            ep = root / extra
            if ep.is_file() and not (src / extra).is_file():
                zf.write(ep, Path("APC GemBox Live") / extra)

        zf.writestr("APC GemBox Live/LISEZMOI_BIENVENUE.txt", WELCOME_TEXT.encode("utf-8"))

    size_mb = out_zip.stat().st_size / (1024 * 1024)
    print(f"Archive publique prete : {out_zip} ({size_mb:.1f} Mo)")
    return out_zip


if __name__ == "__main__":
    build_public_release_zip()
