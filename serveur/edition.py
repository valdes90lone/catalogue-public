"""Espace d'administration : modification d'une fiche et export complet des mémoires.

Une modification :
  * ne touche qu'aux 9 champs d'origine (les champs calculés sont recalculés) ;
  * marque la fiche `modifie_admin = 1` : les imports suivants ne l'écraseront plus ;
  * conserve `signature_source` (identité d'origine) pour que l'import retrouve toujours la fiche.
"""
from . import base
from .champs import CHAMPS_IDENTIFIANTS, CHAMPS_ORIGINAUX, LONGUEURS_MAX
from .ecrivain_xlsx import ecrire_xlsx
from .importation import _empreinte, maintenant
from .normalisation import calculer_champs

ENTETES_EXPORT = ["Auteur", "Theme", "Filiere (LLM)", "Directeur", "Annee (LLM)",
                  "Filiere (Chemin)", "Sous-Filiere", "Annee (Chemin)", "Fichier"]


class ErreurEdition(Exception):
    def __init__(self, statut, message, code):
        super().__init__(message)
        self.statut, self.message, self.code = statut, message, code


def _proprete(champ: str, valeur):
    if valeur is None:
        return None
    if not isinstance(valeur, str):
        raise ErreurEdition(422, f"Le champ « {champ} » doit être un texte.", "champ_invalide")
    texte = " ".join(valeur.split())          # espaces et retours à la ligne normalisés
    if len(texte) > LONGUEURS_MAX[champ]:
        raise ErreurEdition(422, f"Le champ « {champ} » dépasse {LONGUEURS_MAX[champ]} caractères.", "champ_trop_long")
    return texte or None


def lire_fiche_complete(conn, memoire_id: int):
    r = conn.execute("SELECT * FROM memoires WHERE id=?", (memoire_id,)).fetchone()
    if r is None:
        return None
    return {**{c: r[c] for c in CHAMPS_ORIGINAUX}, "id": r["id"], "filiere": r["filiere"],
            "annee_ref": r["annee_ref"], "modifie_admin": bool(r["modifie_admin"]), "maj_le": r["maj_le"]}


def modifier(memoire_id: int, changements: dict) -> dict:
    """Applique `changements` (sous-ensemble des 9 champs d'origine) à la fiche `memoire_id`."""
    if not isinstance(changements, dict) or not changements:
        raise ErreurEdition(422, "Aucune modification fournie.", "rien_a_modifier")
    inconnus = set(changements) - set(CHAMPS_ORIGINAUX)
    if inconnus:
        raise ErreurEdition(422, f"Champs inconnus : {', '.join(sorted(inconnus))}.", "champ_inconnu")
    propres = {c: _proprete(c, v) for c, v in changements.items()}

    conn = base.ouvrir_ecriture()
    try:
        conn.execute("BEGIN IMMEDIATE")
        actuelle = lire_fiche_complete(conn, memoire_id)
        if actuelle is None:
            raise ErreurEdition(404, "Mémoire introuvable.", "introuvable")
        nouvelles = {c: propres[c] if c in propres else actuelle[c] for c in CHAMPS_ORIGINAUX}
        if all(nouvelles[c] == actuelle[c] for c in CHAMPS_ORIGINAUX):
            conn.execute("ROLLBACK")
            return actuelle
        if not any(nouvelles[c] for c in CHAMPS_IDENTIFIANTS):
            raise ErreurEdition(422, "Au moins un des champs auteur, thème ou fichier doit être renseigné.", "identifiant_vide")
        calc = calculer_champs(nouvelles)
        collision = conn.execute("SELECT id FROM memoires WHERE signature=? AND id<>?",
                                 (calc["signature"], memoire_id)).fetchone()
        if collision is not None:
            raise ErreurEdition(409, "Une autre mémoire porte déjà cet auteur, ce thème et ce fichier.", "doublon")
        conn.execute(
            f"UPDATE memoires SET {', '.join(c + '=?' for c in CHAMPS_ORIGINAUX)}, empreinte=?, signature=?, "
            "filiere=?, annee_ref=?, auteur_norm=?, theme_norm=?, recherche=?, modifie_admin=1, maj_le=? WHERE id=?",
            [nouvelles[c] for c in CHAMPS_ORIGINAUX] + [
                _empreinte(nouvelles), calc["signature"], calc["filiere"], calc["annee_ref"],
                calc["auteur_norm"], calc["theme_norm"], calc["recherche"], maintenant(), memoire_id])
        conn.execute("COMMIT")
        return lire_fiche_complete(conn, memoire_id)
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def exporter_xlsx() -> bytes:
    """Classeur .xlsx avec les 9 colonnes d'origine : il peut être réimporté tel quel."""
    conn = base.ouvrir_lecture()
    try:
        lignes = [[r[c] for c in CHAMPS_ORIGINAUX] for r in conn.execute(
            f"SELECT {', '.join(CHAMPS_ORIGINAUX)} FROM memoires ORDER BY theme_norm, auteur_norm, id")]
    finally:
        conn.close()
    return ecrire_xlsx(ENTETES_EXPORT, lignes, "Mémoires")
