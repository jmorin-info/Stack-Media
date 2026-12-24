# -*- coding: utf-8 -*-
"""Appels au service media-demandes (adresse et jeton lus dans les réglages de l'add-on « Mes demandes » : aucun secret dans ce code)."""
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import xbmc
import xbmcaddon
import xbmcvfs

FENETRE = 10000                                    # Home
# Fond du badge (skin, colordiffuse ARGB) : le skin ne peut pas tester une valeur dans une condition, il reçoit donc directement couleur et fond.
# 22/12 : UNE famille de pastilles (laiton foncé = à voir / en cours, ardoise = chez toi / à venir), même teinte que la provenance (Streaming / Disque)
COULEURS_BADGE = {"dispo": "E0A97F2F", "bib": "E0455A64", "encours": "E0A97F2F", "bientot": "E0455A64", "cinema": "E0A97F2F"}
FOND_BADGE = "common/box.png"


# finitions 19/12 : libellés courts pour l'affiche (« Dans ta médiathèque » était tronqué en « Dans ta médiat… ») ;
# la phrase complète reste dans DispoDetail. Le service media-demandes n'est pas modifié.
BADGES_COURTS = {"Dans ta médiathèque": "Chez toi", "Pas encore dispo": "À demander", "Pas encore disponible": "À demander"}


def badge_court(label):
    """Libellé COURT pour la petite pastille de coin (22/12) : « Bientôt · 12 mars 2027 » -> « 12 mars », « 1 janv. 2027 » -> « 1 janv. »."""
    import re
    t = BADGES_COURTS.get(label or "", label or "")
    t = re.sub(r"^(Bientôt|Prévu|Sortie)\s*[·:]\s*", "", t)
    return re.sub(r"\s+(19|20)\d{2}$", "", t)


def badge_visuel(code, label):
    """-> (couleur, fond) du badge ; ("", "") quand il n'y a pas de badge (texture vide = rien de dessiné)."""
    if not label:
        return "", ""
    return COULEURS_BADGE.get(code, "E0455A64"), FOND_BADGE


COULEURS = {"dispo": "FF6BCB77", "bib": "FF4D96FF", "encours": "FF4D96FF", "bientot": "FFB388FF", "cinema": "FFFF9F45", "indispo": "FFAAAAAA"}


class Erreur(Exception):
    pass


def reglages():
    for ident in ("plugin.video.mes.demandes", "plugin.video.mes.suggestions"):
        try:
            a = xbmcaddon.Addon(ident)
        except RuntimeError:
            continue
        url, jeton = (a.getSetting("service_url") or "").strip().rstrip("/"), (a.getSetting("service_token") or "").strip()
        if url and jeton:
            return url, jeton
    raise Erreur("jeton du service non renseigné (réglages de l'add-on « Mes demandes »)")


def appeler(chemin, corps=None, delai=30):
    base, jeton = reglages()
    req = urllib.request.Request(base + chemin, method="GET" if corps is None else "POST", data=None if corps is None else json.dumps(corps).encode("utf-8"))
    req.add_header("Authorization", "Bearer " + jeton)
    if corps is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=delai) as r:
            return json.loads(r.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as e:
        raise Erreur("jeton refusé" if e.code == 401 else "erreur HTTP %s" % e.code)
    except (urllib.error.URLError, OSError) as e:
        raise Erreur("service injoignable (%s)" % getattr(e, "reason", e))


def requete(**kw):
    return urllib.parse.urlencode({k: v for k, v in kw.items() if v not in (None, "")})


# ---------------------------------------------------------------- profil et cache local (1.1.0)
CACHE_FRAIS = 900            # s : en dessous, le cache est servi sans appel réseau
CACHE_MAX = 14 * 86400       # s : au-delà, le cache est ignoré (trop vieux pour être montré)
DELAI_COURT = 5              # s : délai réseau quand rien n'est en cache (rangée d'accueil : ne jamais faire attendre)
DELAI_FOND = 12              # s : délai du rafraîchissement fait APRÈS l'affichage


def profil():
    """Profil du moteur « Pour toi » d'après le profil Kodi actif : « enfants » si son nom le dit, sinon « parent »."""
    nom = (xbmc.getInfoLabel("System.ProfileName") or "").strip().lower()
    return "enfants" if "enfant" in nom or "kids" in nom else "parent"


def _dossier_cache():
    d = xbmcvfs.translatePath("special://profile/addon_data/plugin.video.mes.suggestions/cache/")
    if not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    return d


def _fichier_cache(chemin):
    return os.path.join(_dossier_cache(), hashlib.sha1(chemin.encode("utf-8")).hexdigest()[:20] + ".json")


def cache_lire(chemin):
    """-> (données ou None, âge en secondes). Fichier illisible, abîmé ou trop vieux = (None, 0)."""
    try:
        f = _fichier_cache(chemin)
        age = time.time() - os.path.getmtime(f)
        if age < 0 or age > CACHE_MAX:
            return None, 0
        with open(f, encoding="utf-8") as h:
            d = json.load(h)
        return (d, age) if isinstance(d, dict) else (None, 0)
    except (OSError, ValueError):
        return None, 0


def cache_ecrire(chemin, donnees):
    """Écriture atomique ; une erreur disque n'empêche jamais l'affichage."""
    try:
        f = _fichier_cache(chemin)
        tmp = "%s.%d.tmp" % (f, os.getpid())
        with open(tmp, "w", encoding="utf-8") as h:
            json.dump(donnees, h, ensure_ascii=False)
        os.replace(tmp, f)
    except OSError:
        pass


def obtenir(chemin):
    """-> (données, à_rafraîchir). Cache frais : servi tel quel. Cache ancien : servi tout de suite, rafraîchi après l'affichage.
    Pas de cache : un seul appel court ; en cas d'échec, liste vide (la rangée se masque) et l'erreur est journalisée par l'appelant."""
    d, age = cache_lire(chemin)
    if d is not None:
        return d, age > CACHE_FRAIS
    d = appeler(chemin, delai=DELAI_COURT)
    cache_ecrire(chemin, d)
    return d, False


def rafraichir(chemin):
    """Après l'affichage : met le cache à jour pour le prochain passage. Silencieux si la station ne répond pas."""
    try:
        cache_ecrire(chemin, appeler(chemin, delai=DELAI_FOND))
    except Erreur:
        pass
