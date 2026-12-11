"""Configuration du catalogue (variables d'environnement facultatives, valeurs par défaut sûres)."""
import os
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("CATALOGUE_DATA_DIR") or RACINE / "data")
DB_PATH = DATA_DIR / "catalogue.db"
# Base PostgreSQL (Neon ou autre) : utilisée lorsque DATABASE_URL est défini ; sinon SQLite (DB_PATH).
# Ne jamais afficher ni journaliser cette valeur : elle contient le mot de passe.
DATABASE_URL = os.environ.get("DATABASE_URL") or None
DATABASE_SCHEMA = None   # réservé aux tests (schéma isolé par test)
SAUVEGARDES_DIR = DATA_DIR / "sauvegardes"
DIST_DIR = RACINE / "dist"
# Hébergement (Render) : la plateforme fournit le port dans PORT et exige une écoute sur 0.0.0.0.
# En local (Windows), sans ces variables : 127.0.0.1 et port 5174, comme avant.
# CATALOGUE_PORT et CATALOGUE_HOST, s'ils sont définis, sont toujours prioritaires.
EN_HEBERGEMENT = bool(os.environ.get("RENDER") or os.environ.get("PORT"))
PORT = int(os.environ.get("CATALOGUE_PORT") or os.environ.get("PORT") or "5174")
HOST = os.environ.get("CATALOGUE_HOST") or ("0.0.0.0" if EN_HEBERGEMENT else "127.0.0.1")
# Dossier des PDF (facultatif) : sans lui, aucun lien « Ouvrir le document » n'est proposé.
DOCUMENTS_DIR = Path(os.environ["CATALOGUE_DOCUMENTS_DIR"]) if os.environ.get("CATALOGUE_DOCUMENTS_DIR") else None
SAUVEGARDES_A_GARDER = 10

def avertissement_stockage():
    """Message si l'hébergement tourne sans dossier de données explicite : la base risque d'être effacée."""
    if DATABASE_URL:          # la base est externe (PostgreSQL) : rien ne dépend du disque local
        return None
    if EN_HEBERGEMENT and not os.environ.get("CATALOGUE_DATA_DIR"):
        return ("CATALOGUE_DATA_DIR n'est pas défini : la base est enregistrée dans le dossier de l'application "
                "et peut être effacée au redémarrage. Montez un disque persistant et définissez CATALOGUE_DATA_DIR.")
    return None


# Espace d'administration (mot de passe, import/export, modification). Désactivé si la variable est absente.
ADMIN_MOT_DE_PASSE = os.environ.get("CATALOGUE_ADMIN_PASSWORD") or None
ADMIN_SESSION_HEURES = 8
ADMIN_TAILLE_IMPORT_MAX = 50 * 1024 * 1024   # octets
