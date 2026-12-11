"""Migration des données SQLite (data/catalogue.db) vers PostgreSQL (Neon).

Garanties :
* la base SQLite source est ouverte en LECTURE SEULE et son SHA-256 est vérifié avant et après ;
* une copie de sauvegarde (fichier + sauvegardes/) est possible avant toute opération ;
* les identifiants, dates, signatures et historiques d'import sont copiés à l'identique ;
* la copie se fait dans UNE transaction : en cas d'erreur, rien n'est écrit ;
* la vérification compare les LIGNES (empreinte de chaque fiche), pas seulement les compteurs ;
* une base PostgreSQL déjà remplie n'est jamais écrasée sans confirmation explicite (« ECRASER »),
  et son contenu est d'abord sauvegardé en JSON ;
* l'URL de connexion n'apparaît jamais dans les rapports ni dans les messages.
"""
import hashlib
import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from . import base

TABLES = ("memoires", "imports", "meta")
CONFIRMATION = "ECRASER"


class ErreurMigration(Exception):
    pass


def _colonnes_schema(table: str) -> list:
    """Colonnes d'une table, telles que définies par le schéma (source de vérité unique)."""
    tampon = sqlite3.connect(":memory:")
    try:
        tampon.executescript(base.SCHEMA)
        return [r[1] for r in tampon.execute(f"PRAGMA table_info({table})")]
    finally:
        tampon.close()


COLONNES = {t: _colonnes_schema(t) for t in TABLES}


def sha256_fichier(chemin: Path) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloc)
    return h.hexdigest()


def _ouvrir_source(chemin: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{chemin.resolve().as_uri()}?mode=ro", uri=True)


def lire_source(chemin: Path) -> dict:
    """Contenu de la source (lecture seule) : lignes prêtes pour PostgreSQL, comptes et intégrité."""
    if not chemin.is_file():
        raise ErreurMigration(f"Base source introuvable : {chemin}")
    conn = _ouvrir_source(chemin)
    try:
        integrite = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrite != "ok":
            raise ErreurMigration(f"La base source est endommagée (integrity_check : {integrite}). Migration annulée.")
        donnees = {}
        for table in TABLES:
            presentes = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            select = []
            for col in COLONNES[table]:
                if col in presentes:
                    select.append(col)
                elif table == "memoires" and col == "signature_source":   # base antérieure à l'administration
                    select.append("signature AS signature_source")
                elif table == "memoires" and col == "modifie_admin":
                    select.append("0 AS modifie_admin")
                else:
                    raise ErreurMigration(f"Colonne « {col} » absente de la table « {table} » de la source.")
            ordre = "id" if table != "meta" else "cle"
            donnees[table] = [tuple(r) for r in conn.execute(
                f"SELECT {', '.join(select)} FROM {table} ORDER BY {ordre}")]
    finally:
        conn.close()
    return {"integrite": integrite, "donnees": donnees}


def _empreinte(donnees: dict) -> dict:
    """Empreinte SHA-256 de chaque table (lignes triées, valeurs canoniques)."""
    empreintes = {}
    for table in TABLES:
        h = hashlib.sha256()
        for ligne in sorted(donnees[table], key=lambda r: str(r[0])):
            h.update(json.dumps(list(ligne), ensure_ascii=False, default=str).encode("utf-8"))
            h.update(b"\n")
        empreintes[table] = h.hexdigest()
    return empreintes


def _compter(conn, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def _lire_cible(conn) -> dict:
    donnees = {}
    for table in TABLES:
        colonnes = COLONNES[table]
        ordre = "id" if table != "meta" else "cle"
        donnees[table] = [tuple(r) for r in conn.execute(
            f"SELECT {', '.join(colonnes)} FROM {table} ORDER BY {ordre}")]
    return donnees


def _verifier_sequences(conn) -> dict:
    """Le prochain identifiant généré doit être supérieur à tous les identifiants existants."""
    resultat = {}
    for table in ("memoires", "imports"):
        seq = conn.execute("SELECT pg_get_serial_sequence(?, 'id')", (table,)).fetchone()[0]
        maxi = conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}").fetchone()[0]
        derniere, appelee = conn.execute(f"SELECT last_value, is_called FROM {seq}").fetchone()
        suivant = derniere + 1 if appelee else derniere
        if suivant <= maxi:
            raise ErreurMigration(f"Séquence de « {table} » en retard : prochain identifiant {suivant}, "
                                  f"maximum existant {maxi}.")
        resultat[table] = {"max_id": maxi, "prochain_id": suivant}
    return resultat


def _reinitialiser_sequences(conn) -> None:
    for table in ("memoires", "imports"):
        seq = conn.execute("SELECT pg_get_serial_sequence(?, 'id')", (table,)).fetchone()[0]
        conn.execute(f"SELECT setval('{seq}', (SELECT COALESCE(MAX(id), 0) + 1 FROM {table}), false)")


def _sauvegarder_source(source: Path, dossier: Path, horodatage: str) -> dict:
    """Copie de la source et de son dossier sauvegardes/ : la source d'origine n'est jamais déplacée."""
    dossier.mkdir(parents=True, exist_ok=True)
    copie = dossier / f"catalogue-source-{horodatage}.db"
    shutil.copyfile(source, copie)
    if sha256_fichier(copie) != sha256_fichier(source):
        raise ErreurMigration("La copie de sauvegarde ne correspond pas à la source. Migration annulée.")
    anciennes = source.parent / "sauvegardes"
    nb_sauvegardes = 0
    # Les anciennes sauvegardes sont copiées à part ; rien n'est copié si le dossier cible est déjà ce dossier.
    if anciennes.is_dir() and anciennes.resolve() != dossier.resolve():
        cible = dossier / f"sauvegardes-source-{horodatage}"
        shutil.copytree(anciennes, cible, dirs_exist_ok=True)
        nb_sauvegardes = sum(1 for _ in cible.iterdir())
    return {"copie": str(copie), "sha256": sha256_fichier(copie), "sauvegardes_copiees": nb_sauvegardes}


def _sans_secret(url: str, texte: str) -> str:
    """Retire le mot de passe de la connexion de tout message d'erreur."""
    from urllib.parse import urlsplit
    mdp = urlsplit(url).password
    return texte.replace(mdp, "***") if mdp else texte


def _colonnes_manquantes(conn) -> list:
    """Colonnes du schéma absentes d'une table « memoires » ancienne (hors colonnes ajoutées automatiquement)."""
    presentes = base.colonnes(conn, "memoires")
    if not presentes:
        return []
    ajoutees = {"signature_source", "modifie_admin"}
    return sorted(set(COLONNES["memoires"]) - ajoutees - presentes)


def migrer(source: Path, url: str, *, simulation: bool = False, ecraser: bool = False,
           confirmation: str = None, schema: str = None, sauvegarde_dir: Path = None,
           rapport: Path = None) -> dict:
    """Copie la base SQLite `source` vers PostgreSQL `url`. Retourne le rapport de migration.

    Tout ce qui touche PostgreSQL (création des tables, ajout de colonnes, copie) se fait dans UNE
    transaction : la simulation la annule, une erreur la annule. Chaque erreur indique l'étape en cours.
    """
    if not url or not url.startswith(("postgresql://", "postgres://")):
        raise ErreurMigration("DATABASE_URL absent ou invalide (attendu : postgresql://...).")
    suivi = {"etape": "préparation"}
    try:
        return _migrer(source, url, suivi, simulation=simulation, ecraser=ecraser, confirmation=confirmation,
                       schema=schema, sauvegarde_dir=sauvegarde_dir, rapport=rapport)
    except ErreurMigration as err:
        raise ErreurMigration(_sans_secret(url, str(err))) from err
    except Exception as err:  # noqa: BLE001 - on garde la cause réelle, sans l'adresse de connexion
        lignes = _sans_secret(url, str(err)).strip().splitlines()
        detail = lignes[0] if lignes else ""
        raise ErreurMigration(f"échec à l'étape « {suivi['etape']} » : {type(err).__name__} : {detail}") from err


def _migrer(source, url, suivi, *, simulation, ecraser, confirmation, schema, sauvegarde_dir, rapport):
    source = Path(source)
    horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
    debut = datetime.now()
    suivi["etape"] = "lecture de la source SQLite (lecture seule)"
    sha_avant = sha256_fichier(source) if source.is_file() else None
    lue = lire_source(source)
    donnees = lue["donnees"]
    empreinte_source = _empreinte(donnees)
    rapport_donnees = {
        "date": debut.isoformat(timespec="seconds"), "mode": "simulation" if simulation else "migration",
        "source": str(source), "sha256_source_avant": sha_avant,
        "integrite_source": lue["integrite"],
        "lignes_source": {t: len(donnees[t]) for t in TABLES},
        "empreinte_source": empreinte_source,
    }
    if sauvegarde_dir and not simulation:
        suivi["etape"] = "sauvegarde de la source"
        rapport_donnees["sauvegarde"] = _sauvegarder_source(source, Path(sauvegarde_dir), horodatage)

    suivi["etape"] = "connexion à PostgreSQL"
    conn = base.connecter_postgres(url, schema=schema)
    try:
        suivi["etape"] = "ouverture de la transaction"
        conn.execute("BEGIN")
        try:
            suivi["etape"] = "contrôle de la structure de la cible (avant toute modification)"
            manquantes = _colonnes_manquantes(conn)
            if manquantes:
                raise ErreurMigration("La table « memoires » de PostgreSQL est une ancienne version et ne contient pas "
                                      f"ces colonnes : {', '.join(manquantes)}. Aucune modification faite.")
            suivi["etape"] = "création des tables (IF NOT EXISTS)"
            for instruction in base._instructions(base.SCHEMA_POSTGRES):
                conn.execute(instruction)
            suivi["etape"] = "mise à niveau des colonnes d'administration"
            base._migrer(conn)

            suivi["etape"] = "lecture de la cible"
            cible_avant = _lire_cible(conn)
            rapport_donnees["lignes_cible_avant"] = {t: len(cible_avant[t]) for t in TABLES}
            # Une cible contenant seulement la ligne de version (créée au démarrage du serveur) est vide.
            vide = not cible_avant["memoires"] and not cible_avant["imports"]
            if not vide:
                if _empreinte(cible_avant) == empreinte_source:
                    conn.execute("ROLLBACK")
                    rapport_donnees["resultat"] = "deja_migree"
                    rapport_donnees["message"] = ("La base PostgreSQL contient déjà exactement ces données : "
                                                  "rien n'a été modifié.")
                    return _finaliser(rapport_donnees, rapport, url, schema, source, sha_avant, deja=True)
                if not ecraser:
                    raise ErreurMigration("La base PostgreSQL contient déjà des données différentes. Aucune modification. "
                                          "Pour la remplacer, relancez avec --ecraser et confirmez en saisissant "
                                          f"{CONFIRMATION}.")
                if confirmation != CONFIRMATION:
                    raise ErreurMigration(f"Remplacement refusé : confirmation « {CONFIRMATION} » absente.")
                if not simulation:
                    suivi["etape"] = "sauvegarde JSON de la cible avant remplacement"
                    dossier = Path(sauvegarde_dir or "sauvegardes-migration")
                    sauvegarde_cible = dossier / f"postgres-avant-remplacement-{horodatage}.json"
                    base.exporter_json(conn, sauvegarde_cible)
                    rapport_donnees["sauvegarde_postgres_avant_remplacement"] = str(sauvegarde_cible)

            # Suppression avant copie : pour une cible « vide », seule la ligne de version (meta) est retirée
            # ici, pour être remplacée par celle de la source au lieu de la dupliquer.
            suivi["etape"] = "vidage des tables de la cible avant copie"
            for t in ("memoires", "imports", "meta"):
                conn.execute(f"DELETE FROM {t}")
            suivi["etape"] = "copie des mémoires"
            conn.executemany(
                f"INSERT INTO memoires ({', '.join(COLONNES['memoires'])}) VALUES ({', '.join('?' * len(COLONNES['memoires']))})",
                donnees["memoires"])
            suivi["etape"] = "copie des imports"
            conn.executemany(
                f"INSERT INTO imports ({', '.join(COLONNES['imports'])}) VALUES ({', '.join('?' * len(COLONNES['imports']))})",
                donnees["imports"])
            suivi["etape"] = "copie de meta"
            conn.executemany(
                f"INSERT INTO meta ({', '.join(COLONNES['meta'])}) VALUES ({', '.join('?' * len(COLONNES['meta']))})",
                donnees["meta"])
            suivi["etape"] = "réglage des identifiants automatiques"
            _reinitialiser_sequences(conn)
            suivi["etape"] = "vérification avant validation"
            if _empreinte(_lire_cible(conn)) != empreinte_source:
                raise ErreurMigration("Vérification avant validation : les données copiées diffèrent de la source.")
            rapport_donnees["sequences"] = _verifier_sequences(conn)
            if simulation:
                suivi["etape"] = "annulation (simulation)"
                conn.execute("ROLLBACK")
                rapport_donnees["resultat"] = "simulation_ok"
                rapport_donnees["message"] = ("Simulation réussie : tout a été copié et vérifié, puis annulé. "
                                              "Rien n'est enregistré dans PostgreSQL.")
            else:
                suivi["etape"] = "validation de la transaction"
                conn.execute("COMMIT")
                rapport_donnees["resultat"] = "migre"
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    suivi["etape"] = "vérification finale"
    return _finaliser(rapport_donnees, rapport, url, schema, source, sha_avant)


def _finaliser(rapport_donnees, rapport, url, schema, source, sha_avant, deja=False) -> dict:
    """Vérification indépendante après validation (nouvelle connexion) puis rapport."""
    if not deja and rapport_donnees.get("resultat") == "migre":
        conn = base.connecter_postgres(url, lecture=True, schema=schema)
        try:
            apres = _lire_cible(conn)
            rapport_donnees["sequences_apres"] = _verifier_sequences(conn)
        finally:
            conn.close()
        empreinte_apres = _empreinte(apres)
        rapport_donnees["empreinte_cible"] = empreinte_apres
        rapport_donnees["lignes_cible_apres"] = {t: len(apres[t]) for t in TABLES}
        rapport_donnees["signatures_identiques"] = (
            sorted(r[COLONNES["memoires"].index("signature")] for r in apres["memoires"])
            == sorted(r[COLONNES["memoires"].index("signature")] for r in _lire_source_signatures(source)))
        if empreinte_apres != rapport_donnees["empreinte_source"] or not rapport_donnees["signatures_identiques"]:
            raise ErreurMigration("Vérification finale en échec : la base PostgreSQL ne correspond pas à la source.")
    sha_apres = sha256_fichier(source) if source.is_file() else None
    rapport_donnees["sha256_source_apres"] = sha_apres
    rapport_donnees["source_inchangee"] = sha_apres == sha_avant
    if not rapport_donnees["source_inchangee"]:
        raise ErreurMigration("La base SQLite source a été modifiée pendant la migration : anomalie grave.")
    rapport_donnees["duree_secondes"] = round((datetime.now() - datetime.fromisoformat(rapport_donnees["date"])).total_seconds(), 1)
    if rapport:
        Path(rapport).parent.mkdir(parents=True, exist_ok=True)
        Path(rapport).write_text(_texte_rapport(rapport_donnees), encoding="utf-8")
        rapport_donnees["fichier_rapport"] = str(rapport)
    return rapport_donnees


def _lire_source_signatures(source: Path) -> list:
    lue = lire_source(source)
    return lue["donnees"]["memoires"]


def _texte_rapport(r: dict) -> str:
    lignes = [
        "RAPPORT DE MIGRATION SQLite -> PostgreSQL",
        f"Date : {r['date']}",
        f"Résultat : {r.get('resultat')}",
        r.get("message", ""),
        f"Source : {r['source']}",
        f"SHA-256 source avant : {r['sha256_source_avant']}",
        f"SHA-256 source après : {r['sha256_source_apres']}  (identique : {'oui' if r['source_inchangee'] else 'NON'})",
        f"Intégrité source : {r['integrite_source']}",
        f"Lignes source : {r['lignes_source']}",
        f"Lignes cible avant : {r.get('lignes_cible_avant')}",
    ]
    if "lignes_cible_apres" in r:
        lignes.append(f"Lignes cible après : {r['lignes_cible_apres']}")
        lignes.append(f"Signatures identiques : {'oui' if r['signatures_identiques'] else 'NON'}")
        lignes.append(f"Empreinte source : {r['empreinte_source']}")
        lignes.append(f"Empreinte cible  : {r['empreinte_cible']}")
    if "sequences" in r:
        lignes.append(f"Séquences : {r['sequences']}")
    if "sauvegarde" in r:
        lignes.append(f"Sauvegarde source : {r['sauvegarde']}")
    if "sauvegarde_postgres_avant_remplacement" in r:
        lignes.append(f"Sauvegarde PostgreSQL avant remplacement : {r['sauvegarde_postgres_avant_remplacement']}")
    lignes.append(f"Durée : {r.get('duree_secondes', '?')} s")
    return "\n".join(lignes) + "\n"
