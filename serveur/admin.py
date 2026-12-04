"""Authentification de l'espace d'administration : mot de passe unique (variable d'environnement).

* Le mot de passe n'est jamais écrit dans le code ni dans la base ; il vient de CATALOGUE_ADMIN_PASSWORD.
* Sans cette variable, l'espace d'administration est désactivé.
* Le mot de passe est comparé en temps constant (hmac.compare_digest) ; un échec ralentit la réponse.
* Une connexion réussie donne un jeton aléatoire, valable ADMIN_SESSION_HEURES heures, gardé en mémoire
  du serveur : un redémarrage ferme toutes les sessions.
"""
import hmac
import secrets
import threading
import time

from . import config

_verrou = threading.Lock()
_sessions: dict = {}   # jeton -> instant d'expiration (secondes, time.time())


def active() -> bool:
    return bool(config.ADMIN_MOT_DE_PASSE)


def _purger(maintenant: float) -> None:
    for jeton in [j for j, fin in _sessions.items() if fin <= maintenant]:
        del _sessions[jeton]


def connecter(mot_de_passe) -> "tuple[str, float] | None":
    """Retourne (jeton, expiration) si le mot de passe est bon, sinon None."""
    if not active() or not isinstance(mot_de_passe, str):
        time.sleep(0.5)
        return None
    attendu = config.ADMIN_MOT_DE_PASSE.encode("utf-8")
    if not hmac.compare_digest(attendu, mot_de_passe.encode("utf-8")):
        time.sleep(1.0)   # ralentit les essais répétés
        return None
    jeton = secrets.token_urlsafe(32)
    fin = time.time() + config.ADMIN_SESSION_HEURES * 3600
    with _verrou:
        _purger(time.time())
        _sessions[jeton] = fin
    return jeton, fin


def verifier(jeton) -> bool:
    if not active() or not jeton:
        return False
    with _verrou:
        _purger(time.time())
        return jeton in _sessions


def deconnecter(jeton) -> None:
    with _verrou:
        _sessions.pop(jeton, None)
