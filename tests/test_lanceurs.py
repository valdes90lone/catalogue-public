"""Garde-fous des lanceurs Windows (.bat) : aucun chemin Python codé en dur, détection centralisée."""
import re
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


class TestLanceurs(unittest.TestCase):
    def lire(self, nom):
        return (RACINE / nom).read_bytes().decode("ascii")

    def test_aucun_chemin_python_code_en_dur(self):
        for nom in ("start.bat", "importer.bat", "trouver_python.bat", "diagnostic_python.bat"):
            texte = self.lire(nom)
            self.assertNotRegex(texte, r"(?i)[A-Z]:\\Python\d", nom)
            self.assertNotRegex(texte, r"(?i)Programs\\Python\\Python\d", nom)
            self.assertNotRegex(texte, r"(?i)python3[01]\d", nom)

    def test_detection_centralisee_et_verifiee(self):
        detecteur = self.lire("trouver_python.bat")
        self.assertIn("sys.version_info >= (%PY_MIN%)", detecteur)   # chaque candidat est testé
        self.assertNotIn("where py", detecteur)                       # plus de simple présence du lanceur
        for nom in ("start.bat", "importer.bat"):
            self.assertIn('call "%~dp0trouver_python.bat"', self.lire(nom), nom)

    def test_site_reconstruit_a_chaque_lancement(self):
        # Un dist/ ancien ne doit jamais rester servi : start.bat doit appeler npm run build sans condition.
        texte = self.lire("start.bat")
        self.assertIn("call npm run build", texte)
        self.assertNotIn('if not exist "dist\\index.html" (', texte)

    def test_fins_de_ligne_crlf(self):
        for nom in ("start.bat", "importer.bat", "trouver_python.bat", "diagnostic_python.bat"):
            octets = (RACINE / nom).read_bytes()
            self.assertEqual(octets.count(b"\n"), octets.count(b"\r\n"), nom)


if __name__ == "__main__":
    unittest.main()
