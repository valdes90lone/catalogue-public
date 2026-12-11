"""Déploiement : hôte/port (local et Render), démarrage réel du serveur, routes du site construit."""
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from serveur import base, config
from tests.utilitaires import Environnement, Serveur

RACINE = Path(__file__).resolve().parent.parent
VARIABLES_HEBERGEMENT = ("PORT", "CATALOGUE_PORT", "CATALOGUE_HOST", "RENDER")


def config_avec(env_extra):
    """Valeurs HOST/PORT lues par un processus Python neuf, avec un environnement contrôlé."""
    env = {k: v for k, v in os.environ.items() if k not in VARIABLES_HEBERGEMENT}
    env.update(env_extra)
    sortie = subprocess.run([sys.executable, "-c", "import serveur.config as c; print(c.HOST, c.PORT)"],
                            cwd=RACINE, env=env, capture_output=True, text=True, check=True).stdout.split()
    return sortie[0], int(sortie[1])


class TestHoteEtPort(unittest.TestCase):
    def test_local_windows_inchange(self):
        self.assertEqual(config_avec({}), ("127.0.0.1", 5174))

    def test_render_port_fourni_et_ecoute_totale(self):
        self.assertEqual(config_avec({"PORT": "10000"}), ("0.0.0.0", 10000))
        self.assertEqual(config_avec({"RENDER": "true", "PORT": "10000"}), ("0.0.0.0", 10000))

    def test_variables_catalogue_prioritaires(self):
        self.assertEqual(config_avec({"PORT": "10000", "CATALOGUE_PORT": "5180"}), ("0.0.0.0", 5180))
        self.assertEqual(config_avec({"PORT": "10000", "CATALOGUE_HOST": "127.0.0.1"}), ("127.0.0.1", 10000))


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ecoute_sur_toutes_les_interfaces(port):
    """Vrai si /proc/net/tcp indique un socket en LISTEN sur 0.0.0.0:port (Linux uniquement)."""
    voulu = f"00000000:{port:04X}"
    with open("/proc/net/tcp") as f:
        for ligne in f.readlines()[1:]:
            champs = ligne.split()
            if champs[1] == voulu and champs[3] == "0A":   # 0A = LISTEN
                return True
    return False


@unittest.skipUnless(os.path.exists("/proc/net/tcp"), "vérification de l'écoute réservée à Linux")
class TestDemarrageReel(unittest.TestCase):
    def test_demarrage_avec_PORT_ecoute_sur_0_0_0_0(self):
        port = port_libre()
        with Environnement() as env:
            environnement = {k: v for k, v in os.environ.items() if k not in VARIABLES_HEBERGEMENT}
            environnement.update({"PORT": str(port), "CATALOGUE_DATA_DIR": str(env.racine / "data")})
            processus = subprocess.Popen([sys.executable, "catalogue.py", "demarrer", "--sans-navigateur"],
                                         cwd=RACINE, env=environnement, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                reponse = None
                for _ in range(100):
                    try:
                        reponse = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/sante", timeout=2).read()
                        break
                    except (urllib.error.URLError, ConnectionError):
                        time.sleep(0.1)
                self.assertIsNotNone(reponse, "le serveur ne répond pas sur le port fourni par PORT")
                self.assertIn(b'"statut": "ok"', reponse)
                self.assertTrue(ecoute_sur_toutes_les_interfaces(port), "le serveur n'écoute pas sur 0.0.0.0")
            finally:
                processus.terminate()
                processus.wait(timeout=10)


class TestAvertissementStockage(unittest.TestCase):
    def test_avertissement_hebergement_sans_dossier_de_donnees(self):
        with mock.patch.object(config, "EN_HEBERGEMENT", True), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CATALOGUE_DATA_DIR", None)
            self.assertIn("CATALOGUE_DATA_DIR", config.avertissement_stockage())
            os.environ["CATALOGUE_DATA_DIR"] = "/var/data"
            self.assertIsNone(config.avertissement_stockage())

    def test_pas_d_avertissement_en_local(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            for v in ("PORT", "RENDER"):
                os.environ.pop(v, None)
            with mock.patch.object(config, "EN_HEBERGEMENT", False):
                self.assertIsNone(config.avertissement_stockage())


class TestDonneesPersistantes(unittest.TestCase):
    def test_redemarrage_ne_reinitialise_jamais_la_base(self):
        from tests.utilitaires import ENTETES, fabriquer_xlsx, ligne
        from serveur import importation
        with Environnement() as env:
            xlsx = env.racine / "src.xlsx"
            fabriquer_xlsx(xlsx, [ENTETES, ligne("Awa SOW", "Gestion des archives", "sow.pdf", "Droit", None, "2018")])
            importation.importer(xlsx, "excel")
            self.assertFalse(base.initialiser())            # redémarrage : la base existe, rien n'est recréé
            self.assertEqual(importation.resume_base()["total"], 1)


class TestRoutesSiteConstruit(unittest.TestCase):
    def setUp(self):
        self.env = Environnement().__enter__()
        self.addCleanup(self.env.__exit__, None, None, None)
        dist = self.env.racine / "dist"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("<!doctype html><div id=root></div>", encoding="utf-8")
        (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
        base.initialiser()   # comme au démarrage réel : la base existe avant le serveur
        self.srv = Serveur().__enter__()
        self.addCleanup(self.srv.__exit__, None, None, None)

    def test_routes_de_l_application_servent_index(self):
        for chemin in ("/", "/admin", "/memoire/12", "/memoire/12/"):
            statut, _, corps = self.srv.requete(chemin)
            self.assertEqual(statut, 200, chemin)
            self.assertIn(b"<div id=root>", corps, chemin)

    def test_ressources_et_api(self):
        statut, entetes, _ = self.srv.requete("/assets/app.js")
        self.assertEqual(statut, 200)
        self.assertIn("javascript", entetes["Content-Type"])
        self.assertEqual(self.srv.requete("/assets/absent.js")[0], 404)
        self.assertEqual(self.srv.json("/api/sante")[0], 200)
        with mock.patch.object(config, "ADMIN_MOT_DE_PASSE", None):
            self.assertEqual(self.srv.requete("/api/admin/session")[0], 503)   # sans mot de passe : désactivée
        with mock.patch.object(config, "ADMIN_MOT_DE_PASSE", "mot-de-passe-de-test-123"):
            self.assertEqual(self.srv.requete("/api/admin/session")[0], 401)   # avec mot de passe : protégée

    def test_ecritures_publiques_refusees(self):
        self.assertEqual(self.srv.requete("/api/memoires", methode="POST")[0], 405)


if __name__ == "__main__":
    unittest.main()
