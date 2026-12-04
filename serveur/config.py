"""Configuration du catalogue (variables d'environnement facultatives, valeurs par défaut sûres)."""
import os
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("CATALOGUE_DATA_DIR") or RACINE / "data")
DB_PATH = DATA_DIR / "catalogue.db"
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

# Espace d'administration (mot de passe, import/export, modification). Désactivé si la variable est absente.
ADMIN_MOT_DE_PASSE = os.environ.get("CATALOGUE_ADMIN_PASSWORD") or None
ADMIN_SESSION_HEURES = 8
ADMIN_TAILLE_IMPORT_MAX = 50 * 1024 * 1024   # octets
