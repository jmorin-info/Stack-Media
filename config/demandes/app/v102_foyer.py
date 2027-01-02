# -*- coding: utf-8 -*-
"""v102_foyer : colle du lot foyer v1.0.2 (stdlib seule). Limite d'âge des séries, permissions par profil, invités temporaires.
Garde-fou d'usage, PAS une sécurité : le profil vient d'un en-tête ou d'un cookie, sans code (décision du propriétaire).
Les trois modules v102_permissions / v102_invites / v102_age_series sont des copies identiques de scripts/lot_foyer/ (un essai le vérifie)."""
import os, secrets, sys, time

import v102_age_series as AGE
import v102_invites as INV
import v102_permissions as PERM

FONCTIONS = os.path.join(os.path.dirname(os.environ.get("DEMANDES_ETAT", "/data/etat.db")), "fonctions")
FICHIER_CLASSIF = "classifications-series.json"
DUREES_H = (1, 6, 24, 72, 168)          # durées proposées (heures) ; DUREE_MAX de invites : 30 jours


# ---------------------------------------------------------------- limite d'âge des séries
def releve_classifications():
    """Relevé des classifications de séries (écrit par releve.py, vu en /data/fonctions/) ; {} s'il manque : la décision refuse alors « non mesuré »."""
    try:
        import accueil
        return accueil.lire(FICHIER_CLASSIF)
    except Exception:
        return {}


_AVERTI = {"t": 0.0}


def serie_ok(tmdb, maintenant=None):
    """-> (bool, raison). Relevé absent, cassé ou trop vieux (plus de 14 jours) : refus « non mesuré » (jamais un accord silencieux).
    Relevé de plus de 36 h : la dernière classification connue de la série est gardée, avec un avertissement au journal (au plus un par heure)."""
    try:
        ok, raison = AGE.decision(releve_classifications(), tmdb, time.time() if maintenant is None else maintenant)
    except Exception:
        return False, "non mesuré"
    if raison.startswith(AGE.PREFIXE_GARDEE) and time.time() - _AVERTI["t"] > 3600:
        _AVERTI["t"] = time.time()
        print("v102_foyer : relevé des classifications de plus de 36 h, dernière classification connue gardée pour les séries (Enfants)", flush=True)
    return ok, raison


def etat_source(maintenant=None):
    """'ok' | 'ancien' (plus de 36 h, moins de 14 jours : classifications gardées) | 'cassee' (absent, illisible, vide ou plus de 14 jours : séries refusées)."""
    t = time.time() if maintenant is None else maintenant
    try:
        R = releve_classifications()
        if AGE.source_ok(R, t)[0]:
            return "ok"
        return "ancien" if AGE.source_ok(R, t, AGE.AGE_GARDE)[0] else "cassee"
    except Exception:
        return "cassee"


def signature_age(maintenant=None):
    """Change quand la source des classifications devient saine, ancienne, cassée ou nouvelle : les mémoires de verdicts Enfants sont alors vidées."""
    try:
        m = os.stat(os.path.join(FONCTIONS, FICHIER_CLASSIF)).st_mtime_ns
    except OSError:
        m = None
    return (m, etat_source(maintenant))


# ---------------------------------------------------------------- invités et permissions
def _dossier():
    import foyer
    return foyer.DOSSIER


def invites_actifs(maintenant=None):
    try:
        return INV.actifs(_dossier(), time.time() if maintenant is None else maintenant)
    except Exception:
        return {}


def influence(profil, maintenant=None):
    """Faux pour un invité (actif, expiré ou archivé) : ses gestes n'alimentent ni les goûts ni les « vus » du foyer."""
    try:
        return INV.influence(_dossier(), profil, time.time() if maintenant is None else maintenant)
    except Exception:
        return not str(profil or "").startswith("inv-")


def autorise(profil, action):
    """Permission du profil pour une action (permissions.autorise). Profil vide (page sans profil) : comportement actuel, c'est-à-dire adulte
    si le filtre n'est pas « enfants » : l'appelant passe déjà le profil résolu."""
    import foyer
    inv = invites_actifs()
    enfants = {p["id"] for p in foyer.liste() if p.get("enfant")}
    return PERM.autorise(profil, action, enfants=enfants, invites=set(inv), connus={p["id"] for p in foyer.liste()})


def permis(h, action):
    """Permission du profil de CETTE requête (h : le gestionnaire). Sans profil : le filtre décide (« enfants » ou titulaire), comme avant.
    Invité expiré dont le navigateur envoie encore l'identifiant : aucun droit. Un adulte a tout, un enfant garde ses droits actuels."""
    import foyer
    if getattr(foyer.COURANT, "invite_perime", False):
        return False
    q = foyer.qui()
    if not q:
        return PERM.autorise("enfants" if h.profil_impose() == "enfants" else "parent", action)
    return autorise(q, action)


def creer_invite(c, maintenant=None):
    """{nom, heures, filtre?} -> (code, réponse). Identifiant inv-<nombre> fabriqué ici (jamais choisi par le client)."""
    t = time.time() if maintenant is None else maintenant
    try:
        h = float(c.get("heures"))
    except (TypeError, ValueError):
        return 400, {"ok": False, "message": "Durée invalide."}
    nom = c.get("nom") if isinstance(c.get("nom"), str) else ""
    import foyer
    nom = foyer.nom_ok(nom) or "Invité"
    filtre = "enfants" if c.get("filtre") == "enfants" else "parent"
    for _ in range(5):      # identifiant tiré au hasard : deux créations dans la même seconde ne se heurtent pas ; un doublon improbable est retiré
        ident = "inv-" + secrets.token_hex(4)
        ok, m = INV.creer(_dossier(), ident, nom, t + h * 3600, t, filtre)
        if ok or "existe" not in m:
            break
    if not ok:
        return 409 if "existe" in m else 400, {"ok": False, "message": m}
    foyer._CACHE["t"] = 0
    return 200, {"ok": True, "id": ident, "message": "Invité « %s » créé." % nom}


def permis_profil(filtre, action):
    """Pour les modules qui ne reçoivent pas le gestionnaire (tv.lire) : profil de la requête en cours (foyer.qui) ou, à défaut, le filtre."""
    import foyer
    if getattr(foyer.COURANT, "invite_perime", False):
        return False
    q = foyer.qui()
    return autorise(q, action) if q else PERM.autorise("enfants" if filtre == "enfants" else "parent", action)


# ---------------------------------------------------------------- garde unique des invités (liste blanche, en tête de do_POST)
MESSAGE_INVITE = "Ce profil ne peut pas modifier la médiathèque."
# seules écritures permises à un invité ACTIF : lancer sur la télé, télécommande, changer de profil, préparer ou lancer une séance
TV_ACTIONS = ("lire", "pause", "reprendre", "stop", "avancer", "reculer", "audio", "soustitres", "etat")
RC_COMMANDES = ("haut", "bas", "gauche", "droite", "ok", "retour", "accueil", "menu", "infos", "pause", "reprendre", "stop", "avancer", "reculer",
                "volume_plus", "volume_moins", "muet", "audio", "soustitres", "suivant", "passer_intro")
GET_QUI_ECRIVENT = ("/w/mobile/verifier",)      # seul GET de la page qui écrit un fichier (journal des lectures, lectures.jsonl) ; relevé par balayage de toutes les routes
POST_INVITE_LIBRES = ("/w/profil", "/w/seance/preparer", "/w/seance/lancer")     # /w/seance/* : le module refuse lui-même les invités (garde conservée)


def invite_brut(h):
    """Identifiant envoyé par la page (X-Profil) s'il commence par « inv- », sinon None. Lu tel quel : actif, expiré, en attente ou inventé."""
    q = (h.headers.get("X-Profil") or "").strip().lower()[:24]
    return q if q.startswith("inv-") else None


def garde_invite(h, methode="POST"):
    """À appeler au tout début de do_POST (et des autres méthodes d'écriture). -> True si la requête a été REFUSÉE (réponse envoyée).
    Liste blanche : rien n'est permis à un invité qui n'y figure pas, donc une route future est refusée d'office.
    Invité expiré, en attente ou inconnu : seul « changer de profil » passe. Adultes et Enfants : jamais concernés (sans en-tête inv-)."""
    q = invite_brut(h)
    if q is None:
        return False
    import foyer
    chemin = h.path.split("?")[0]
    actif = q in foyer.invites_actifs()
    if chemin == "/w/profil":
        return False
    if methode != "POST":      # GET : la lecture reste permise (c'est le but d'un invité) ; seuls les GET qui ÉCRIVENT (relevé du 02/01 : un seul) sont refusés
        if chemin not in GET_QUI_ECRIVENT:
            return False
        actif = False
    if actif and methode == "POST":
        if chemin in POST_INVITE_LIBRES:
            return False
        if chemin in ("/w/tv", "/w/tv/rc"):
            try:
                c = h.corps_json() or {}
            except Exception:
                c = {}
            if isinstance(c, dict) and ((chemin == "/w/tv" and c.get("action") in TV_ACTIONS) or (chemin == "/w/tv/rc" and c.get("cmd") in RC_COMMANDES)):
                return False
    h.envoyer(403, {"ok": False, "refuse": True, "message": MESSAGE_INVITE})
    return True
