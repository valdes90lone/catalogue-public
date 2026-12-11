"""Migre la base SQLite locale (data/catalogue.db) vers PostgreSQL (Neon).

Usage (depuis le dossier du projet, DATABASE_URL défini dans l'environnement) :
    python migrer_vers_postgres.py --simulation          # essai complet, annulé, rien n'est enregistré
    python migrer_vers_postgres.py                       # migration réelle (refusée si la cible contient déjà autre chose)
    python migrer_vers_postgres.py --ecraser --confirmer ECRASER   # remplacement explicite (sauvegarde JSON faite avant)

La source SQLite n'est jamais modifiée. L'URL de connexion n'est jamais affichée.
"""
import argparse
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent
sys.path.insert(0, str(RACINE))

from serveur import config, migration  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Migration SQLite -> PostgreSQL (Neon).")
    parser.add_argument("--source", type=Path, default=config.DB_PATH, help="base SQLite source (défaut : data/catalogue.db)")
    parser.add_argument("--simulation", action="store_true", help="copier, vérifier, puis tout annuler")
    parser.add_argument("--ecraser", action="store_true", help="autoriser le remplacement d'une base PostgreSQL non vide")
    parser.add_argument("--confirmer", default="", help=f"mot de confirmation exigé avec --ecraser : {migration.CONFIRMATION}")
    parser.add_argument("--details", action="store_true", help="en cas d'erreur, affiche aussi la trace technique complète")
    args = parser.parse_args(argv)

    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        print("ERREUR : la variable DATABASE_URL n'est pas définie. Définissez-la avec l'adresse Neon, puis relancez.")
        return 2
    horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
    dossier_rapports = RACINE / "rapports"
    rapport = dossier_rapports / f"migration-{horodatage}.txt"
    try:
        resultat = migration.migrer(
            args.source, url, simulation=args.simulation, ecraser=args.ecraser,
            confirmation=args.confirmer, sauvegarde_dir=RACINE / "sauvegardes" / "migration",
            rapport=rapport)
    except migration.ErreurMigration as err:
        # Le message dit l'étape et la classe d'erreur PostgreSQL ; l'adresse de connexion est retirée.
        print(f"ARRÊT : {err}")
        print("La transaction PostgreSQL a été annulée : aucune donnée partielle n'est enregistrée.")
        if args.details:
            cause = err.__cause__ or err
            print("\n--- Trace technique ---")
            print(f"Classe : {type(cause).__module__}.{type(cause).__name__}")
            traceback.print_exception(type(cause), cause, cause.__traceback__)
        return 1
    except Exception as err:  # noqa: BLE001 - jamais l'URL dans les messages
        print(f"ERREUR INATTENDUE ({type(err).__name__}) : la migration a été annulée.")
        if args.details:
            traceback.print_exc()
        return 1
    print(resultat.get("message") or f"Migration terminée : {resultat['resultat']}")
    print(f"Lignes copiées : {resultat['lignes_source']}")
    print(f"Source SQLite inchangée : {'oui' if resultat['source_inchangee'] else 'NON'}")
    print(f"Rapport : {rapport}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
