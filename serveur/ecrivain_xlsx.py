"""Écrivain .xlsx minimal : bibliothèque standard uniquement (zipfile + XML), aucune dépendance.

Produit un classeur à une feuille, lisible par Excel, LibreOffice et par notre propre lecteur (lecteur_xlsx).
"""
import io
import re
import zipfile
from xml.sax.saxutils import escape

_RE_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")   # caractères interdits en XML 1.0


def _ref(i: int, j: int) -> str:
    lettres, n = "", j + 1
    while n:
        n, reste = divmod(n - 1, 26)
        lettres = chr(65 + reste) + lettres
    return f"{lettres}{i + 1}"


def ecrire_xlsx(entetes: list, lignes: list, nom_feuille: str = "Mémoires") -> bytes:
    """Retourne le contenu binaire d'un .xlsx contenant `entetes` puis `lignes` (listes de valeurs)."""
    nom = escape(_RE_CONTROLE.sub("", nom_feuille)[:31])
    rangees = []
    for i, ligne in enumerate([entetes] + lignes):
        cellules = []
        for j, valeur in enumerate(ligne):
            if valeur is None or valeur == "":
                continue
            texte = escape(_RE_CONTROLE.sub("", str(valeur)))
            cellules.append(f'<c r="{_ref(i, j)}" t="inlineStr"><is><t xml:space="preserve">{texte}</t></is></c>')
        rangees.append(f'<row r="{i + 1}">{"".join(cellules)}</row>')
    feuille = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
               f'<sheetData>{"".join(rangees)}</sheetData></worksheet>')
    classeur = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                f'<sheets><sheet name="{nom}" sheetId="1" r:id="rId1"/></sheets></workbook>')
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
             '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
             '</Types>')
    racine = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
              '</Relationships>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '</Relationships>')
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", racine)
        z.writestr("xl/workbook.xml", classeur)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/worksheets/sheet1.xml", feuille)
    return tampon.getvalue()
