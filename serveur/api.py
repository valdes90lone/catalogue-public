"""Serveur web du catalogue : API PUBLIQUE en lecture seule, espace d'administration protégé, site (dist/).

Bibliothèque standard uniquement.
* /api/memoires… : GET et HEAD seulement, base ouverte en lecture seule (mode=ro). Inchangé.
* /api/admin/… : espace d'administration. Toutes les routes exigent un jeton obtenu avec le mot de passe
  (en-tête « Authorization: Bearer … »). Seules ces routes acceptent des écritures.
Toute autre écriture reçoit 405.
"""
import datetime
import json
import mimetypes
import re
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import admin, base, config, edition, importation, requetes
from .lecteur_xlsx import ErreurXlsx

TRIS_VALIDES = set(requetes.TRIS)
_RE_ID = re.compile(r"^/api/memoires/(\d{1,12})(/document)?$")
_RE_ID_ADMIN = re.compile(r"^/api/admin/memoires/(\d{1,12})$")
TAILLE_JSON_MAX = 64 * 1024

PAGE_SANS_SITE = """<!doctype html><html lang="fr"><meta charset="utf-8"><title>Catalogue</title>
<body style="font-family:system-ui;max-width:40rem;margin:3rem auto;padding:0 1rem;line-height:1.5">
<h1>Le site n'est pas encore construit</h1>
<p>Le serveur du catalogue fonctionne (<a href="/api/sante">/api/sante</a>), mais le dossier <code>dist</code> est absent.</p>
<p>Construisez le site une fois : <code>npm install</code> puis <code>npm run build</code> (ou relancez <code>start.bat</code>).</p>
</body></html>"""


class Erreur(Exception):
    def __init__(self, statut, message, code="erreur"):
        super().__init__(message)
        self.statut, self.message, self.code = statut, message, code


def _entier(valeurs, nom, defaut=None, mini=None, maxi=None):
    brut = valeurs.get(nom, [None])[0]
    if brut in (None, ""):
        return defaut
    try:
        n = int(brut)
    except ValueError:
        raise Erreur(422, f"Paramètre « {nom} » invalide.", "parametre_invalide")
    if (mini is not None and n < mini) or (maxi is not None and n > maxi):
        raise Erreur(422, f"Paramètre « {nom} » hors limites.", "parametre_invalide")
    return n


def _texte(valeurs, nom, maxi=255):
    brut = valeurs.get(nom, [None])[0]
    if brut is None:
        return None
    if len(brut) > maxi:
        raise Erreur(422, f"Paramètre « {nom} » trop long.", "parametre_invalide")
    return brut.strip() or None


class _Index:
    """Index des PDF (nom de fichier -> chemin), construit à la demande si un dossier est configuré."""
    chemins = None

    @classmethod
    def trouver(cls, nom):
        if config.DOCUMENTS_DIR is None or not nom or not config.DOCUMENTS_DIR.is_dir():
            return None
        if cls.chemins is None:
            cls.chemins = {}
            for p in config.DOCUMENTS_DIR.rglob("*"):
                if p.is_file():
                    cls.chemins.setdefault(p.name.casefold(), p)
        return cls.chemins.get(Path(nom).name.casefold())


class Gestionnaire(BaseHTTPRequestHandler):
    server_version = "Catalogue"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------ utilitaires
    def log_message(self, *_):   # journal d'accès désactivé (seules les erreurs sont affichées)
        pass

    def _envoyer(self, statut, corps: bytes, type_="application/json; charset=utf-8", extra=None):
        self.send_response(statut)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)

    def _json(self, statut, objet):
        self._envoyer(statut, json.dumps(objet, ensure_ascii=False).encode("utf-8"), extra={"Cache-Control": "no-store"})

    def _erreur_json(self, statut, code, message):
        self._json(statut, {"detail": {"code": code, "message": message}})

    def _proteger(self, traitement):
        """Exécute `traitement` ; transforme les erreurs en réponses JSON sans jamais exposer de trace."""
        try:
            traitement()
        except Erreur as e:
            self._erreur_json(e.statut, e.code, e.message)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # erreur inattendue : jamais de trace envoyée au navigateur
            print(f"Erreur interne : {e!r}", file=sys.stderr)
            try:
                self._erreur_json(500, "erreur_interne", "Erreur interne du serveur.")
            except Exception:
                pass

    # ---------------------------------------------------------------- routage
    def do_GET(self):
        def traiter():
            chemin = urlsplit(self.path)
            url = unquote(chemin.path)
            valeurs = parse_qs(chemin.query)
            if url.startswith("/api/admin/") or url == "/api/admin":
                self._api_admin(self.command, url, valeurs)
            elif url.startswith("/api/") or url == "/api":
                self._api(url, valeurs)
            else:
                self._site(url)
        self._proteger(traiter)

    do_HEAD = do_GET

    def _ecriture(self):
        """Écritures : acceptées UNIQUEMENT sur /api/admin/… ; le reste est refusé."""
        # Le corps de la requête peut ne pas être lu (refus) : on ferme la connexion pour ne pas
        # laisser ces octets corrompre la requête suivante.
        self.close_connection = True

        def traiter():
            chemin = urlsplit(self.path)
            url = unquote(chemin.path)
            if not url.startswith("/api/admin/"):
                return self._refuser_lecture_seule()
            self._api_admin(self.command, url, parse_qs(chemin.query))
        self._proteger(traiter)

    do_POST = do_PUT = do_PATCH = do_DELETE = _ecriture

    def do_OPTIONS(self):
        self.close_connection = True
        self._refuser_lecture_seule()

    def _refuser_lecture_seule(self):
        corps = json.dumps({"detail": {"code": "lecture_seule",
                                       "message": "Ce catalogue est en lecture seule."}}).encode("utf-8")
        self._envoyer(405, corps, extra={"Allow": "GET, HEAD"})

    # -------------------------------------------------------------------- API
    def _api(self, url, valeurs):
        if not base.existe():
            raise Erreur(503, "Base de données absente : lancez l'importation.", "base_absente")
        conn = base.ouvrir_lecture()
        try:
            if url == "/api/sante":
                return self._json(200, {"statut": "ok", "memoires": requetes.total(conn)})
            if url == "/api/memoires":
                tri = _texte(valeurs, "tri", 20) or "titre"
                if tri not in TRIS_VALIDES:
                    raise Erreur(422, "Tri inconnu.", "parametre_invalide")
                return self._json(200, requetes.lister(
                    conn, q=_texte(valeurs, "q", 200), filiere=_texte(valeurs, "filiere"),
                    annee=_entier(valeurs, "annee", None, 1900, 2100), auteur=_texte(valeurs, "auteur", 200),
                    tri=tri, page=_entier(valeurs, "page", 1, 1), taille=_entier(valeurs, "taille", 24, 1, 100)))
            if url == "/api/memoires/facettes":
                return self._json(200, requetes.facettes(conn))
            m = _RE_ID.match(url)
            if m:
                fiche = requetes.obtenir(conn, int(m.group(1)))
                if fiche is None:
                    raise Erreur(404, "Mémoire introuvable.", "introuvable")
                pdf = _Index.trouver(fiche["fichier"])
                if m.group(2):
                    if pdf is None:
                        raise Erreur(404, "Document introuvable.", "document_introuvable")
                    return self._envoyer(200, pdf.read_bytes(), "application/pdf",
                                         {"Content-Disposition": "inline"})
                fiche["document_disponible"] = pdf is not None
                return self._json(200, fiche)
            raise Erreur(404, "Adresse inconnue.", "introuvable")
        finally:
            conn.close()

    # ------------------------------------------------------- administration
    def _exiger_admin(self):
        if not admin.active():
            raise Erreur(503, "L'espace d'administration est désactivé (mot de passe non configuré).", "admin_desactive")
        entete = self.headers.get("Authorization", "")
        jeton = entete[7:].strip() if entete.startswith("Bearer ") else None
        if not admin.verifier(jeton):
            raise Erreur(401, "Session absente ou expirée : reconnectez-vous.", "non_connecte")
        return jeton

    def _corps_json(self):
        try:
            taille = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise Erreur(400, "Requête mal formée.", "requete_invalide")
        if taille <= 0 or taille > TAILLE_JSON_MAX:
            raise Erreur(413 if taille > TAILLE_JSON_MAX else 400, "Corps de requête absent ou trop volumineux.", "requete_invalide")
        try:
            objet = json.loads(self.rfile.read(taille).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise Erreur(400, "Données JSON invalides.", "json_invalide")
        if not isinstance(objet, dict):
            raise Erreur(400, "Données JSON invalides.", "json_invalide")
        return objet

    def _api_admin(self, methode, url, valeurs):
        if url == "/api/admin/connexion" and methode == "POST":
            corps = self._corps_json()
            resultat = admin.connecter(corps.get("mot_de_passe"))
            if resultat is None:
                raise Erreur(401, "Mot de passe incorrect.", "mot_de_passe_incorrect")
            jeton, fin = resultat
            return self._json(200, {"jeton": jeton,
                                    "expire_a": datetime.datetime.fromtimestamp(fin, datetime.timezone.utc).isoformat()})
        if url == "/api/admin/deconnexion" and methode == "POST":
            admin.deconnecter(self._exiger_admin())
            return self._json(200, {"ok": True})
        self._exiger_admin()
        if url == "/api/admin/session" and methode == "GET":
            return self._json(200, {"ok": True})
        if url == "/api/admin/export" and methode == "GET":
            if not base.existe():
                raise Erreur(503, "Base de données absente : importez d'abord des mémoires.", "base_absente")
            nom = f"memoires-{datetime.date.today().isoformat()}.xlsx"
            return self._envoyer(200, edition.exporter_xlsx(),
                                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                 {"Content-Disposition": f'attachment; filename="{nom}"'})
        if url == "/api/admin/import" and methode == "POST":
            return self._importer(valeurs)
        m = _RE_ID_ADMIN.match(url)
        if m:
            memoire_id = int(m.group(1))
            if not base.existe():
                raise Erreur(503, "Base de données absente : importez d'abord des mémoires.", "base_absente")
            if methode == "GET":
                conn = base.ouvrir_lecture()
                try:
                    fiche = edition.lire_fiche_complete(conn, memoire_id)
                finally:
                    conn.close()
                if fiche is None:
                    raise Erreur(404, "Mémoire introuvable.", "introuvable")
                return self._json(200, fiche)
            if methode == "PATCH":
                try:
                    return self._json(200, edition.modifier(memoire_id, self._corps_json()))
                except edition.ErreurEdition as e:
                    raise Erreur(e.statut, e.message, e.code)
        raise Erreur(404, "Adresse inconnue.", "introuvable")

    def _importer(self, valeurs):
        type_source = _texte(valeurs, "type", 10)
        if type_source not in ("excel", "base"):
            raise Erreur(422, "Type d'import inconnu (excel ou base).", "parametre_invalide")
        synchroniser = _texte(valeurs, "synchroniser", 5) in ("1", "oui", "true")
        feuille = _texte(valeurs, "feuille", 100)
        try:
            taille = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise Erreur(400, "Requête mal formée.", "requete_invalide")
        if taille <= 0:
            raise Erreur(411, "Le fichier à importer est absent.", "requete_invalide")
        if taille > config.ADMIN_TAILLE_IMPORT_MAX:
            raise Erreur(413, "Fichier trop volumineux (50 Mo maximum).", "fichier_trop_grand")
        suffixe = ".xlsx" if type_source == "excel" else ".db"
        with tempfile.TemporaryDirectory(prefix="import-") as dossier:
            chemin = Path(dossier) / f"source{suffixe}"
            with open(chemin, "wb") as f:
                restant = taille
                while restant > 0:
                    morceau = self.rfile.read(min(restant, 1024 * 1024))
                    if not morceau:
                        raise Erreur(400, "Fichier incomplet.", "requete_invalide")
                    f.write(morceau)
                    restant -= len(morceau)
            try:
                rapport = importation.importer(chemin, type_source, synchroniser=synchroniser, feuille=feuille)
            except (importation.ErreurImport, ErreurXlsx) as e:
                raise Erreur(422, str(e), "import_refuse")
        return self._json(200, rapport)

    # ------------------------------------------------------------------- site
    def _site(self, url):
        dist = config.DIST_DIR
        if not (dist / "index.html").is_file():
            return self._envoyer(200, PAGE_SANS_SITE.encode("utf-8"), "text/html; charset=utf-8")
        racine = dist.resolve()
        cible = (racine / url.lstrip("/")).resolve()
        if cible.is_file() and (cible == racine or racine in cible.parents):
            type_ = mimetypes.guess_type(cible.name)[0] or "application/octet-stream"
            if type_.startswith("text/") or type_ in ("application/javascript", "application/json"):
                type_ += "; charset=utf-8"
            cache = "public, max-age=31536000, immutable" if "/assets/" in url else "no-cache"
            return self._envoyer(200, cible.read_bytes(), type_, {"Cache-Control": cache})
        if Path(url).suffix and "/assets/" in url:   # fichier de ressource réellement absent
            return self._envoyer(404, b"Not found", "text/plain; charset=utf-8")
        # routes de l'application (/memoire/12, /admin, etc.) : on renvoie la page d'accueil du site
        self._envoyer(200, (dist / "index.html").read_bytes(), "text/html; charset=utf-8", {"Cache-Control": "no-cache"})


def creer_serveur(host=None, port=None) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host or config.HOST, config.PORT if port is None else port), Gestionnaire)
    srv.daemon_threads = True
    return srv
