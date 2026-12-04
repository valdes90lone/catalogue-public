import json
import sqlite3
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from serveur import base, config, importation
from serveur.lecteur_xlsx import lire_xlsx
from tests.utilitaires import ENTETES, Environnement, Serveur, fabriquer_xlsx, ligne

MOT = "mot-de-passe-de-test-123"
DONNEES = [
    ligne("Awa SOW", "Gestion des archives", "sow.pdf", "Droit", None, "2018"),
    ligne("Paul DOSSOU", "Impôts locaux", "dossou.pdf", "Impôts", "M. Kpade", "1979/80"),
]


def appel(srv, methode, chemin, corps=None, jeton=None, brut=None, type_="application/json"):
    entetes = {"Content-Type": type_}
    if jeton:
        entetes["Authorization"] = f"Bearer {jeton}"
    donnees = brut if brut is not None else (json.dumps(corps).encode("utf-8") if corps is not None else None)
    req = urllib.request.Request(f"http://127.0.0.1:{srv.port}{chemin}", data=donnees, method=methode, headers=entetes)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


class Base(unittest.TestCase):
    def setUp(self):
        self.env = Environnement().__enter__()
        self.addCleanup(self.env.__exit__, None, None, None)
        p = mock.patch.object(config, "ADMIN_MOT_DE_PASSE", MOT)
        p.start()
        self.addCleanup(p.stop)
        self.xlsx = self.env.racine / "src.xlsx"
        fabriquer_xlsx(self.xlsx, [ENTETES] + DONNEES)
        importation.importer(self.xlsx, "excel")
        self.srv = Serveur().__enter__()
        self.addCleanup(self.srv.__exit__, None, None, None)
        self.jeton = json.loads(appel(self.srv, "POST", "/api/admin/connexion", {"mot_de_passe": MOT})[1])["jeton"]

    def id_de(self, theme):
        conn = sqlite3.connect(config.DB_PATH)
        try:
            return conn.execute("SELECT id FROM memoires WHERE theme=?", (theme,)).fetchone()[0]
        finally:
            conn.close()

    def nombre(self):
        conn = sqlite3.connect(config.DB_PATH)
        try:
            return conn.execute("SELECT COUNT(*) FROM memoires").fetchone()[0]
        finally:
            conn.close()


class TestLectureSeulePublique(Base):
    def test_ecritures_publiques_toujours_refusees(self):
        i = self.id_de("Gestion des archives")
        for methode in ("POST", "PUT", "PATCH", "DELETE"):
            statut, corps, _ = appel(self.srv, methode, f"/api/memoires/{i}", {"theme": "x"})
            self.assertEqual(statut, 405, methode)
            self.assertEqual(json.loads(corps)["detail"]["code"], "lecture_seule")
        self.assertEqual(self.nombre(), 2)

    def test_lecture_publique_inchangee(self):
        statut, corps, _ = appel(self.srv, "GET", "/api/memoires")
        self.assertEqual(statut, 200)


class TestAuthentification(Base):
    def test_mot_de_passe_incorrect(self):
        statut, corps, _ = appel(self.srv, "POST", "/api/admin/connexion", {"mot_de_passe": "mauvais"})
        self.assertEqual(statut, 401)
        self.assertEqual(json.loads(corps)["detail"]["code"], "mot_de_passe_incorrect")

    def test_routes_admin_sans_jeton_refusees(self):
        i = self.id_de("Gestion des archives")
        self.assertEqual(appel(self.srv, "GET", "/api/admin/export")[0], 401)
        self.assertEqual(appel(self.srv, "PATCH", f"/api/admin/memoires/{i}", {"theme": "x"})[0], 401)
        self.assertEqual(appel(self.srv, "GET", "/api/admin/session", jeton="faux")[0], 401)
        self.assertEqual(self.nombre(), 2)

    def test_session_valide_puis_deconnexion(self):
        self.assertEqual(appel(self.srv, "GET", "/api/admin/session", jeton=self.jeton)[0], 200)
        self.assertEqual(appel(self.srv, "POST", "/api/admin/deconnexion", jeton=self.jeton)[0], 200)
        self.assertEqual(appel(self.srv, "GET", "/api/admin/session", jeton=self.jeton)[0], 401)

    def test_espace_desactive_sans_mot_de_passe(self):
        with mock.patch.object(config, "ADMIN_MOT_DE_PASSE", None):
            statut, corps, _ = appel(self.srv, "GET", "/api/admin/export", jeton=self.jeton)
            self.assertEqual(statut, 503)
            self.assertEqual(json.loads(corps)["detail"]["code"], "admin_desactive")


class TestModification(Base):
    def test_modifier_fiche_visible_publiquement(self):
        i = self.id_de("Gestion des archives")
        statut, corps, _ = appel(self.srv, "PATCH", f"/api/admin/memoires/{i}",
                                 {"theme": "  Gestion   électronique des archives ", "directeur": "Dr Hounkpe"},
                                 jeton=self.jeton)
        self.assertEqual(statut, 200)
        fiche = json.loads(corps)
        self.assertEqual(fiche["theme"], "Gestion électronique des archives")
        self.assertTrue(fiche["modifie_admin"])
        _, pub, _ = appel(self.srv, "GET", f"/api/memoires/{i}")
        self.assertEqual(json.loads(pub)["directeur"], "Dr Hounkpe")

    def test_doublon_refuse(self):
        i = self.id_de("Gestion des archives")
        statut, corps, _ = appel(self.srv, "PATCH", f"/api/admin/memoires/{i}",
                                 {"auteur": "Paul DOSSOU", "theme": "Impôts locaux", "fichier": "dossou.pdf"},
                                 jeton=self.jeton)
        self.assertEqual(statut, 409)
        self.assertEqual(json.loads(corps)["detail"]["code"], "doublon")

    def test_champs_invalides(self):
        i = self.id_de("Gestion des archives")
        for corps in ({"inconnu": "x"}, {"auteur": 12}, {"theme": "x" * 5000}, {"auteur": "", "theme": "", "fichier": ""}):
            self.assertEqual(appel(self.srv, "PATCH", f"/api/admin/memoires/{i}", corps, jeton=self.jeton)[0], 422, corps)

    def test_fiche_inexistante(self):
        self.assertEqual(appel(self.srv, "PATCH", "/api/admin/memoires/9999", {"theme": "x"}, jeton=self.jeton)[0], 404)


class TestImportRespecteLesModifications(Base):
    def test_reimport_ne_ecrase_pas_une_fiche_modifiee(self):
        i = self.id_de("Gestion des archives")
        appel(self.srv, "PATCH", f"/api/admin/memoires/{i}", {"directeur": "Dr Hounkpe"}, jeton=self.jeton)
        rapport = importation.importer(self.xlsx, "excel")
        self.assertEqual(rapport["preservees_manuelles"], 1)
        self.assertEqual(self.nombre(), 2)
        conn = sqlite3.connect(config.DB_PATH)
        try:
            self.assertEqual(conn.execute("SELECT directeur FROM memoires WHERE id=?", (i,)).fetchone()[0], "Dr Hounkpe")
        finally:
            conn.close()

    def test_modification_d_identite_pas_de_doublon_au_reimport(self):
        i = self.id_de("Gestion des archives")
        appel(self.srv, "PATCH", f"/api/admin/memoires/{i}", {"theme": "Thème corrigé"}, jeton=self.jeton)
        rapport = importation.importer(self.xlsx, "excel")
        self.assertEqual(self.nombre(), 2, rapport)
        self.assertTrue(rapport["controle_ok"])

    def test_synchronisation_ne_supprime_pas_une_fiche_modifiee(self):
        i = self.id_de("Impôts locaux")
        appel(self.srv, "PATCH", f"/api/admin/memoires/{i}", {"directeur": "Dr X"}, jeton=self.jeton)
        vide = self.env.racine / "vide.xlsx"
        fabriquer_xlsx(vide, [ENTETES, ligne("Awa SOW", "Gestion des archives", "sow.pdf", "Droit", None, "2018")])
        rapport = importation.importer(vide, "excel", synchroniser=True)
        self.assertEqual(rapport["supprimees"], 0)
        self.assertEqual(self.nombre(), 2)


class TestExportEtImportHttp(Base):
    def test_export_puis_reimport_identique(self):
        statut, corps, entetes = appel(self.srv, "GET", "/api/admin/export", jeton=self.jeton)
        self.assertEqual(statut, 200)
        self.assertIn("attachment", entetes.get("Content-Disposition", ""))
        chemin = self.env.racine / "export.xlsx"
        chemin.write_bytes(corps)
        lignes = lire_xlsx(chemin)
        self.assertEqual(lignes[0], ENTETES)
        self.assertEqual(len(lignes), 3)
        rapport = importation.importer(chemin, "excel", synchroniser=True)
        self.assertEqual(self.nombre(), 2)
        self.assertEqual(rapport["ajoutees"], 0)

    def test_import_http_excel(self):
        nouveau = self.env.racine / "nouveau.xlsx"
        fabriquer_xlsx(nouveau, [ENTETES, ligne("Koffi AGBO", "Fiscalité des PME", "agbo.pdf", "Impôts", None, "2021")])
        statut, corps, _ = appel(self.srv, "POST", "/api/admin/import?type=excel", jeton=self.jeton,
                                 brut=nouveau.read_bytes(), type_="application/octet-stream")
        self.assertEqual(statut, 200, corps)
        self.assertEqual(json.loads(corps)["ajoutees"], 1)
        self.assertEqual(self.nombre(), 3)

    def test_import_http_refuse_fichier_invalide(self):
        statut, corps, _ = appel(self.srv, "POST", "/api/admin/import?type=excel", jeton=self.jeton,
                                 brut=b"pas un classeur", type_="application/octet-stream")
        self.assertEqual(statut, 422)
        self.assertEqual(json.loads(corps)["detail"]["code"], "import_refuse")
        self.assertEqual(self.nombre(), 2)

    def test_type_import_inconnu(self):
        statut, _, _ = appel(self.srv, "POST", "/api/admin/import?type=pdf", jeton=self.jeton,
                             brut=b"x", type_="application/octet-stream")
        self.assertEqual(statut, 422)


if __name__ == "__main__":
    unittest.main()
