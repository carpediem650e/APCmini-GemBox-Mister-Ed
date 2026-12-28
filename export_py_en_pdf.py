# ==============================================================================
# Programme          : export_py_en_pdf.py
# Chef de Projet     : Mister Ed'
# Assistant en chef  : Gemini
# Rôle               : Export par lot de tous les fichiers .py et .md en PDF
#                      horodatés (préfixe AAAAMMJJ_HHMM_nom.ext.pdf) compatible
#                      PyFPDF 1.7 avec filtrage latin-1 intégral.
# ==============================================================================

from datetime import datetime
import os
import textwrap
from fpdf import FPDF


def _to_latin1(texte: str) -> str:
    remplacements = {
        "\u2014": "-",
        "\u2013": "-",
        "\u2019": "'",
        "\u2018": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2026": "...",
        "\u2022": "*",
    }
    for k, v in remplacements.items():
        texte = texte.replace(k, v)
    return texte.encode("latin-1", errors="replace").decode("latin-1")


class CodePDF(FPDF):

    def __init__(self, filename, date_str):
        super().__init__()
        self.filename = _to_latin1(filename)
        self.date_str = _to_latin1(date_str)

    def header(self):
        self.set_font("Courier", "B", 8)
        self.set_text_color(100, 100, 100)
        largeur_utile = self.w - self.l_margin - self.r_margin
        titre_gauche = _to_latin1(
            f"APC GemBox Live | {self.filename} ({self.date_str})"
        )
        titre_droite = _to_latin1("Chef : Mister Ed' | Assistant : Gemini")
        self.cell(largeur_utile * 0.58, 6, titre_gauche, 0, 0, "L")
        self.cell(largeur_utile * 0.42, 6, titre_droite, 0, 1, "R")
        self.ln(4)

    def footer(self):
        self.set_y(-15)
        self.set_font("Courier", "I", 8)
        self.set_text_color(128, 128, 128)
        self.cell(0, 10, f"Page {self.page_no()}", 0, 0, "C")


def convertir_sources_en_pdf(dossier_source, dossier_sortie="exports_pdf"):
    if not os.path.exists(dossier_sortie):
        os.makedirs(dossier_sortie)

    extensions = (".py", ".md")
    fichiers = sorted(
        f
        for f in os.listdir(dossier_source)
        if os.path.isfile(os.path.join(dossier_source, f))
        and f.lower().endswith(extensions)
    )

    if not fichiers:
        print("Aucun fichier .py ou .md trouvé dans ce dossier.")
        return

    maintenant = datetime.now()
    prefixe_horodate = maintenant.strftime("%Y%m%d_%H%M")
    date_affichage = maintenant.strftime("%d/%m/%Y %H:%M")

    for fichier in fichiers:
        chemin_complet = os.path.join(dossier_source, fichier)
        # Conserve l'extension source (.py.pdf ou .md.pdf)
        nom_pdf = f"{prefixe_horodate}_{fichier}.pdf"
        chemin_pdf = os.path.join(dossier_sortie, nom_pdf)

        pdf = CodePDF(fichier, date_affichage)
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()
        pdf.set_font("Courier", size=8)
        pdf.set_text_color(20, 20, 20)

        with open(chemin_complet, "r", encoding="utf-8", errors="replace") as f:
            lignes = f.readlines()

        for index, ligne in enumerate(lignes, start=1):
            contenu = _to_latin1(ligne.rstrip().replace("\t", "    "))
            morceaux = (
                textwrap.wrap(
                    contenu,
                    width=98,
                    break_long_words=True,
                    replace_whitespace=False,
                )
                or [""]
            )

            for i_m, morceau in enumerate(morceaux):
                prefixe = f"{index:04d} | " if i_m == 0 else "     | "
                pdf.set_x(pdf.l_margin)
                pdf.cell(0, 4, prefixe + morceau, 0, 1, "L")

        pdf.output(chemin_pdf)
        print(f"Généré : {chemin_pdf}")


if __name__ == "__main__":
    DOSSIER_PROJET = "."
    convertir_sources_en_pdf(DOSSIER_PROJET)
