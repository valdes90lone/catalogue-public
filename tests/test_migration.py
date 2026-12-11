"""Migration SQLite -> PostgreSQL. Les tests PostgreSQL ne tournent qu'avec TEST_DATABASE_URL."""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from serveur import base, migration
from tests.utilitaires import Environnement


def creer_source(chemin: Path) -> None:
    """Base SQLite au format réel : identifiants non contigus, accents, champs vides, fiche modifiée."""
    conn = sqlite3.connect(chemin)
    conn.executescript(base.SCHEMA)
    for id_, auteur, theme, admin in [
        (1, "Hélène Lefèvre", "Économie des œuvres", 0),
        (2, "", "Thème sans auteur", 1),
        (5, "Zoé Ångström", None, 0),
    ]:
        conn.execute(
            "INSERT INTO memoires (id, signature, signature_source, modifie_admin, empreinte, auteur, theme, "
            "filiere, annee_ref, auteur_norm, theme_norm, recherche, cree_le, maj_le) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (id_, f"sig{id_}", f"src{id_}", admin, f"emp{id_}", auteur, theme,
             "Histoire", 2020 + id_, auteur.lower(), (theme or "").lower(), f"{auteur} {theme}".lower(),
             "2026-01-01T10:00:00", "2026-01-02T11:00:00"))
    conn.execute("INSERT INTO imports (date_import, source, type_source, lignes_lues, lignes_rejetees, "
                 "doublons_fusionnes, ajoutees, mises_a_jour, inchangees, absentes_source, supprimees, total_apres) "
                 "VALUES ('2026-01-01','memoires.xlsx','excel',3,0,0,3,0,0,0,0,3)")
    conn.execute("INSERT INTO meta (cle, valeur) VALUES ('version_schema', '1')")
    conn.commit()
    conn.close()


def lignes_pg(url, schema, sql):
    conn = base.connecter_postgres(url, lecture=True, schema=schema)
    try:
        return [tuple(r) for r in conn.execute(sql)]
    finally:
        conn.close()


@unittest.skipUnless(os.environ.get("TEST_DATABASE_URL"), "TEST_DATABASE_URL absent : tests PostgreSQL ignorés")
class TestMigrationPostgres(unittest.TestCase):

    def setUp(self):
        self.env = Environnement().__enter__()
        self.source = self.env.racine / "source.db"
        creer_source(self.source)
        self.hash_avant = migration.sha256_fichier(self.source)
        self.url = self.env.url_test
        self.schema = self.env.schema

    def tearDown(self):
        self.env.__exit__(None, None, None)

    def migrer(self, **kw):
        return migration.migrer(self.source, self.url, schema=self.schema,
                                sauvegarde_dir=self.env.racine / "sauvegardes", **kw)

    def test_copie_identique_ids_conserves(self):
        r = self.migrer()
        self.assertEqual(r["resultat"], "migre")
        ids = lignes_pg(self.url, self.schema, "SELECT id, signature, signature_source, modifie_admin, auteur FROM memoires ORDER BY id")
        self.assertEqual([i[0] for i in ids], [1, 2, 5])
        self.assertEqual(ids[1][3], 1)                        # modifie_admin conservé
        self.assertEqual(ids[2][4], "Zoé Ångström")          # accents intacts
        self.assertEqual(ids[1][4], "")                       # champ vide conservé vide
        self.assertTrue(r["signatures_identiques"])
        self.assertEqual(r["empreinte_cible"], r["empreinte_source"])
        self.assertEqual(lignes_pg(self.url, self.schema, "SELECT COUNT(*) FROM imports")[0][0], 1)

    def test_source_jamais_modifiee(self):
        r = self.migrer()
        self.assertEqual(migration.sha256_fichier(self.source), self.hash_avant)
        self.assertTrue(r["source_inchangee"])

    def test_sequence_au_dela_du_maximum(self):
        self.migrer()
        conn = base.connecter_postgres(self.url, schema=self.schema)
        try:
            conn.execute("INSERT INTO memoires (signature, empreinte, cree_le, maj_le, auteur) "
                         "VALUES ('nouvelle','x','t','t','Nouveau')")
            nid = conn.execute("SELECT id FROM memoires WHERE signature='nouvelle'").fetchone()[0]
        finally:
            conn.close()
        self.assertGreater(nid, 5)

    def test_relance_sans_doublon(self):
        self.migrer()
        r = self.migrer()
        self.assertEqual(r["resultat"], "deja_migree")
        self.assertEqual(lignes_pg(self.url, self.schema, "SELECT COUNT(*) FROM memoires")[0][0], 3)

    def test_cible_differente_refusee_sans_ecrasement(self):
        self.migrer()
        conn = base.connecter_postgres(self.url, schema=self.schema)
        try:
            conn.execute("UPDATE memoires SET auteur='Modifié' WHERE id=1")
        finally:
            conn.close()
        with self.assertRaises(migration.ErreurMigration):
            self.migrer()
        self.assertEqual(lignes_pg(self.url, self.schema, "SELECT auteur FROM memoires WHERE id=1")[0][0], "Modifié")

    def test_ecrasement_sans_confirmation_refuse(self):
        self.migrer()
        conn = base.connecter_postgres(self.url, schema=self.schema)
        try:
            conn.execute("UPDATE memoires SET auteur='Modifié' WHERE id=1")
        finally:
            conn.close()
        with self.assertRaises(migration.ErreurMigration):
            self.migrer(ecraser=True, confirmation="oui")
        self.assertEqual(lignes_pg(self.url, self.schema, "SELECT auteur FROM memoires WHERE id=1")[0][0], "Modifié")

    def test_ecrasement_confirme_sauvegarde_json(self):
        self.migrer()
        conn = base.connecter_postgres(self.url, schema=self.schema)
        try:
            conn.execute("DELETE FROM memoires WHERE id=2")
        finally:
            conn.close()
        r = self.migrer(ecraser=True, confirmation=migration.CONFIRMATION)
        self.assertEqual(r["resultat"], "migre")
        self.assertTrue(Path(r["sauvegarde_postgres_avant_remplacement"]).is_file())
        self.assertEqual(lignes_pg(self.url, self.schema, "SELECT COUNT(*) FROM memoires")[0][0], 3)

    def test_simulation_n_ecrit_rien(self):
        r = self.migrer(simulation=True)
        self.assertEqual(r["resultat"], "simulation_ok")
        # Aucune table créée : la simulation est entièrement annulée, DDL compris.
        self.assertIsNone(lignes_pg(self.url, self.schema, "SELECT to_regclass('memoires')")[0][0])

    def test_rapport_sans_identifiants(self):
        rapport = self.env.racine / "rapports" / "r.txt"
        self.migrer(rapport=rapport)
        texte = rapport.read_text(encoding="utf-8")
        self.assertIn("Résultat : migre", texte)
        self.assertNotIn(self.url, texte)
        self.assertNotIn("postgresql://", texte)

    def test_source_absente(self):
        self.source.unlink()
        with self.assertRaises(migration.ErreurMigration):
            self.migrer()

    def test_cible_initialisee_par_le_serveur_acceptee(self):
        """Cas Render : le serveur a déjà créé les tables (ligne de version seulement) avant la migration."""
        conn = base.connecter_postgres(self.url, schema=self.schema)
        try:
            for instruction in base._instructions(base.SCHEMA_POSTGRES):
                conn.execute(instruction)
            base._migrer(conn)
            conn.execute("INSERT INTO meta(cle, valeur) VALUES ('version_schema', '1') ON CONFLICT (cle) DO NOTHING")
        finally:
            conn.close()
        r = self.migrer()
        self.assertEqual(r["resultat"], "migre")
        self.assertEqual(lignes_pg(self.url, self.schema, "SELECT COUNT(*) FROM memoires")[0][0], 3)
        self.assertEqual(lignes_pg(self.url, self.schema, "SELECT COUNT(*) FROM meta")[0][0], 1)

    def test_simulation_sur_cible_initialisee_ne_modifie_rien(self):
        conn = base.connecter_postgres(self.url, schema=self.schema)
        try:
            for instruction in base._instructions(base.SCHEMA_POSTGRES):
                conn.execute(instruction)
            base._migrer(conn)
            conn.execute("INSERT INTO meta(cle, valeur) VALUES ('version_schema', '1') ON CONFLICT (cle) DO NOTHING")
        finally:
            conn.close()
        self.assertEqual(self.migrer(simulation=True)["resultat"], "simulation_ok")
        self.assertEqual(lignes_pg(self.url, self.schema, "SELECT COUNT(*) FROM memoires")[0][0], 0)
        self.assertEqual(lignes_pg(self.url, self.schema, "SELECT valeur FROM meta")[0][0], "1")

    def test_ancienne_table_refusee_avant_toute_modification(self):
        conn = base.connecter_postgres(self.url, schema=self.schema)
        try:
            conn.execute("CREATE TABLE memoires (id INTEGER PRIMARY KEY, signature TEXT)")
        finally:
            conn.close()
        with self.assertRaises(migration.ErreurMigration) as ctx:
            self.migrer(simulation=True)
        self.assertIn("ancienne version", str(ctx.exception))
        self.assertIn("filiere", str(ctx.exception))
        colonnes = lignes_pg(self.url, self.schema,
            "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() "
            "AND table_name = 'memoires' ORDER BY ordinal_position")
        self.assertEqual([c[0] for c in colonnes], ["id", "signature"])

    def test_erreur_nomme_l_etape_et_masque_le_mot_de_passe(self):
        from urllib.parse import urlsplit
        mdp = urlsplit(self.url).password
        conn = base.connecter_postgres(self.url, schema=self.schema)
        try:
            conn.execute("CREATE TABLE memoires (id INTEGER PRIMARY KEY, signature TEXT)")
        finally:
            conn.close()
        try:
            self.migrer()
        except migration.ErreurMigration as err:
            texte = str(err)
        self.assertNotIn(mdp, texte)
        self.assertNotIn("postgresql://", texte)

    def test_url_non_postgres_refusee(self):
        with self.assertRaises(migration.ErreurMigration):
            migration.migrer(self.source, "sqlite:///autre.db")


class TestMigrationSourceSqlite(unittest.TestCase):
    """Vérifications qui ne demandent pas de PostgreSQL."""

    def test_colonnes_schema_coherentes(self):
        self.assertIn("signature_source", migration.COLONNES["memoires"])
        self.assertIn("modifie_admin", migration.COLONNES["memoires"])
        self.assertEqual(migration.COLONNES["meta"], ["cle", "valeur"])

    def test_lecture_source_ancienne_sans_colonnes_recentes(self):
        with tempfile.TemporaryDirectory() as tmp:
            chemin = Path(tmp) / "ancienne.db"
            conn = sqlite3.connect(chemin)
            conn.executescript(base.SCHEMA.replace("    signature_source TEXT,", "")
                               .replace("    modifie_admin   INTEGER NOT NULL DEFAULT 0,", ""))
            conn.execute("INSERT INTO memoires (id, signature, empreinte, cree_le, maj_le) "
                         "VALUES (1,'s','e','t','t')")
            conn.commit()
            conn.close()
            lue = migration.lire_source(chemin)
            ligne = lue["donnees"]["memoires"][0]
            cols = migration.COLONNES["memoires"]
            self.assertEqual(ligne[cols.index("signature_source")], "s")
            self.assertEqual(ligne[cols.index("modifie_admin")], 0)

    def test_source_corrompue_refusee(self):
        with tempfile.TemporaryDirectory() as tmp:
            chemin = Path(tmp) / "bad.db"
            chemin.write_bytes(b"ceci n'est pas une base sqlite" * 200)
            with self.assertRaises(Exception):
                migration.lire_source(chemin)


if __name__ == "__main__":
    unittest.main()
