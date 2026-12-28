# ==============================================================================
# Programme          : export_doc_html.py
# Chef de Projet     : Mister Ed'
# Assistant en chef  : Gemini
# Rôle               : Générateur d'archives HTML horodatées (prêtes pour export
#                      PDF) incluant TOUS les fichiers .md du dossier projet
#                      sans écraser les versions précédentes.
# ==============================================================================

from datetime import datetime
import html
from pathlib import Path
import re
import webbrowser

def md_to_html(md_text: str) -> str:
    """Convertit un texte Markdown simple en HTML propre."""
    lines = md_text.splitlines()
    out = []
    in_list = False
    in_table = False

    for line in lines:
        s = line.strip()

        if not s:
            if in_list:
                out.append("</ul>")
                in_list = False
            if in_table:
                out.append("</table>")
                in_table = False
            continue

        if s == "---":
            out.append("<hr>")
            continue

        # Tableaux Markdown
        if s.startswith("|") and s.endswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(set(c) <= {"-", ":"} for c in cells):
                continue
            if not in_table:
                out.append("<table>")
                in_table = True
                row_html = "".join(
                    f"<th>{_inline_fmt(c)}</th>" for c in cells
                )
            else:
                row_html = "".join(
                    f"<td>{_inline_fmt(c)}</td>" for c in cells
                )
            out.append(f"<tr>{row_html}</tr>")
            continue
        elif in_table:
            out.append("</table>")
            in_table = False

        # Titres
        if s.startswith("# "):
            out.append(f"<h1>{_inline_fmt(s[2:])}</h1>")
        elif s.startswith("## "):
            out.append(f"<h2>{_inline_fmt(s[3:])}</h2>")
        elif s.startswith("### "):
            out.append(f"<h3>{_inline_fmt(s[4:])}</h3>")
        # Listes (puces ou numérotées)
        elif s.startswith(("* ", "- ")) or re.match(r"^\d+\.\s", s):
            if not in_list:
                out.append("<ul>")
                in_list = True
            item_txt = re.sub(r"^(\* |- |\d+\.\s)", "", s)
            out.append(f"<li>{_inline_fmt(item_txt)}</li>")
        else:
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append(f"<p>{_inline_fmt(s)}</p>")

    if in_list:
        out.append("</ul>")
    if in_table:
        out.append("</table>")
    return "\n".join(out)


def _inline_fmt(text: str) -> str:
    """Gère le gras **...**, l'italique *...* et le code `...`."""
    esc = html.escape(text)
    esc = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc)
    esc = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", esc)
    esc = re.sub(r"`(.+?)`", r"<code>\1</code>", esc)
    return esc


def _collect_markdown_files(base_dir: Path) -> list[Path]:
    """Récupère README.md et ANALYSE.md en priorité, puis tous les autres .md par ordre alphabétique."""
    all_md = {p.name.lower(): p for p in base_dir.glob("*.md") if p.is_file()}
    ordered: list[Path] = []
    for priority in ("readme.md", "analyse.md"):
        if priority in all_md:
            ordered.append(all_md.pop(priority))
    for name in sorted(all_md.keys()):
        ordered.append(all_md[name])
    return ordered


def build_versioned_doc():
    base_dir = Path(__file__).resolve().parent
    archive_dir = base_dir / "Archives_Docs"
    archive_dir.mkdir(exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    date_fr = datetime.now().strftime("%d/%m/%Y à %H:%M")

    md_files = _collect_markdown_files(base_dir)
    if not md_files:
        print("Aucun fichier .md trouvé dans le dossier.")
        return

    sections = []
    for p in md_files:
        content = p.read_text(encoding="utf-8")
        sections.append(
            f"<section class='doc-block'>"
            f"<div class='file-tag'>📄 {html.escape(p.name)}</div>"
            f"{md_to_html(content)}"
            f"</section>"
        )

    fichiers_inclus = ", ".join(p.name for p in md_files)

    page = f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<title>Multi-Cam Studio • Documentation ({stamp})</title>
<style>
  body {{ font-family: 'Segoe UI', Tahoma, sans-serif; color: #111827; background: #f1f5f9; padding: 24px; max-width: 920px; margin: auto; line-height: 1.55; }}
  .banner {{ background: #0f172a; color: #f8fafc; padding: 14px 20px; border-radius: 8px; display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; }}
  .banner button {{ background: #38bdf8; color: #0f172a; border: none; padding: 8px 14px; border-radius: 6px; font-weight: bold; cursor: pointer; }}
  .doc-block {{ background: #ffffff; padding: 26px 32px; border-radius: 8px; box-shadow: 0 2px 6px rgba(0,0,0,0.08); margin-bottom: 24px; position: relative; }}
  .file-tag {{ display: inline-block; background: #e0f2fe; color: #0369a1; font-family: Consolas, monospace; font-size: 0.82rem; font-weight: bold; padding: 3px 9px; border-radius: 4px; margin-bottom: 10px; }}
  h1 {{ color: #0284c7; border-bottom: 2px solid #0284c7; padding-bottom: 6px; font-size: 1.45rem; margin-top: 4px; }}
  h2 {{ color: #0f172a; margin-top: 22px; font-size: 1.15rem; }}
  h3 {{ color: #1e293b; margin-top: 16px; font-size: 1.02rem; }}
  code {{ background: #e2e8f0; padding: 2px 5px; border-radius: 4px; font-family: Consolas, monospace; font-size: 0.9em; }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 8px 12px; text-align: left; }}
  th {{ background: #f8fafc; }}
  hr {{ border: none; border-top: 1px solid #e2e8f0; margin: 18px 0; }}
  @media print {{
    body {{ background: #ffffff; padding: 0; }}
    .banner button {{ display: none; }}
    .doc-block {{ box-shadow: none; padding: 0; page-break-after: always; }}
    .doc-block:last-child {{ page-break-after: auto; }}
  }}
</style>
</head>
<body>
  <div class="banner">
    <div>
      <strong>🎥 Multi-Cam Studio • Archive Documentation</strong><br>
      <small>Généré le {date_fr} • ID : {stamp} • Chef de Projet : Mister Ed' | Assistant : Gemini</small><br>
      <small style="color:#94a3b8;">Fichiers inclus ({len(md_files)}) : {html.escape(fichiers_inclus)}</small>
    </div>
    <button onclick="window.print()">🖨️ Enregistrer en PDF</button>
  </div>
  {"".join(sections)}
</body>
</html>"""

    out_file = archive_dir / f"MultiCam_Studio_Doc_{stamp}.html"
    out_file.write_text(page, encoding="utf-8")
    print(f"Archive générée ({len(md_files)} fichiers .md) : {out_file}")
    webbrowser.open(out_file.resolve().as_uri())


if __name__ == "__main__":
    build_versioned_doc()
