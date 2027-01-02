# -*- coding: utf-8 -*-
"""age_series : même limite d'âge que les films, appliquée aux séries (v1.0.2, lot foyer ; stdlib seule, fonctions pures).
Règle des films (portail.py:259-263 certif_ok_enfants) : « fr:<c> » ou « us:<c> », accepté si <c> est dans CERTIF_FR_OK ou CERTIF_US_OK ;
CLASSIFICATION INCONNUE (vide) = ACCEPTÉE (portail.py:260-261 « if not v: return True »), le filtre de genre (pour_enfants) restant appliqué à côté ;
une erreur de lecture REFUSE le titre (tv.py:379-380 et portail.py:565-566 : except -> False).
Listes recopiées de portail.py:28-30 ; l'essai vérifie qu'elles sont identiques.
Source : le relevé de la station /var/lib/media-fonctions/releve.json, clé sonarr.series[].cert (releve.py:101, texte brut sans préfixe pays). (data/biblio-releve.json,
le relevé de la box, n'a AUCUN champ cert : ne pas l'utiliser.) Ce dossier n'est pas monté dans le conteneur de la page (compose.yaml:456-458 : seulement /app et /data) :
releve.py écrit donc aussi data/fonctions/classifications-series.json (même forme : series[{tmdb, cert}]), visible en /data/fonctions/ par la page.
Trois cas distincts : source illisible ou CHAMP « cert » ABSENT de toutes les fiches = source cassée -> refus signalé ; série absente du relevé ou cert vide = inconnue -> acceptée (règle des films).
Sans préfixe, le pays se déduit comme dans certif_film (portail.py:169) : connu des classifications US -> « us », sinon « fr »."""
CERTIF_FR_OK = {"u", "tp", "10", "12", "-10", "-12", "al"}
CERTIF_US_OK = {"g", "pg", "pg-13", "tv-y", "tv-y7", "tv-g", "tv-pg", "nr"}
CERTIF_US = CERTIF_US_OK | {"r", "nc-17", "tv-ma", "tv-14", "x", "not rated", "unrated"}
TOUS_AGES = {"0+"}               # classification Sonarr « tous publics » absente des listes des films (1 série sur 100 au relevé) : acceptée


def normaliser(brut):
    """'TV-14' -> 'us:TV-14' ; '12' -> 'fr:12' ; 'fr:12' inchangé ; vide/None -> ''. Type illisible : ValueError (l'appelant refuse)."""
    if brut is None:
        return ""
    if not isinstance(brut, str):
        raise ValueError("classification illisible")
    v = brut.strip()
    pays, sep, val = v.partition(":")
    if sep and pays.lower() in ("fr", "us"):
        return pays.lower() + ":" + val.strip() if val.strip() else ""
    if not v:
        return ""
    return ("us:" if v.lower() in CERTIF_US else "fr:") + v


def certif_ok(v):
    """Même décision que portail.certif_ok_enfants, sur une valeur normalisée."""
    if not v:
        return True
    pays, _, val = v.partition(":")
    return val.lower() in TOUS_AGES or val.lower() in (CERTIF_FR_OK if pays == "fr" else CERTIF_US_OK)


def serie_ok_enfants(brut):
    """Classification stockée d'une série -> bool. Inconnue = True (comme les films) ; illisible = False."""
    try:
        return certif_ok(normaliser(brut))
    except ValueError:
        return False


AGE_MAX = 36 * 3600              # le relevé est refait 4 fois par jour (écart maximal 9 h 50) : au-delà de 36 h, il est vieux


def _liste(d):
    """Liste des séries d'un relevé : forme station (sonarr.series) ou forme relais (series). None si illisible."""
    if not isinstance(d, dict):
        return None
    s = d["sonarr"].get("series") if isinstance(d.get("sonarr"), dict) else d.get("series")
    return s if isinstance(s, list) else None


def _quand(d):
    """Date du relevé (epoch) : « sonarr_quand » (station) ou « maj » (relais) ; None si absente ou non numérique."""
    v = d.get("sonarr_quand") if isinstance(d.get("sonarr"), dict) else d.get("maj")
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf") else None


def source_ok(releve, maintenant, age_max=AGE_MAX):
    """-> (ok, raison). Cassée : absente, illisible, vide, sans date, plus vieille que age_max (ou datée du futur), ou champ « cert » absent de toutes les fiches.
    Le refus est à SIGNALER (« non mesuré »), jamais un accord silencieux."""
    L = _liste(releve)
    if L is None:
        return False, "source absente ou illisible"
    L = [x for x in L if isinstance(x, dict)]
    if not L:
        return False, "source vide"
    q = _quand(releve)
    if q is None or maintenant is None or maintenant != maintenant:
        return False, "source sans date"
    if q > maintenant + 3600:
        return False, "source datée du futur"
    if maintenant - q > age_max:
        return False, "source trop vieille"
    if not any("cert" in x for x in L):
        return False, "champ cert absent de toutes les fiches"
    if not any(isinstance(x.get("cert"), str) and x["cert"].strip() for x in L):
        return False, "aucune classification non vide dans le relevé"      # Sonarr a perdu le champ : « cert » vaut null partout
    return True, "ok"


def _tmdb(t):
    """Identifiant TMDb entier positif, ou None (vide, non numérique, bool)."""
    if isinstance(t, bool) or t is None:
        return None
    s = str(t).strip()
    return int(s) if s.isdigit() and int(s) > 0 else None


AGE_GARDE = 14 * 86400           # une classification d'âge ne se périme pas en deux jours : la dernière connue sert jusqu'à 14 jours
PREFIXE_GARDEE = "classification gardée"


def decision(releve, tmdb, maintenant, age_max=AGE_MAX, age_garde=AGE_GARDE):
    """-> (autorise, raison) pour une série. Source cassée ou tmdb invalide : refus (raison à signaler). Seule une série présente ou absente
    d'un relevé SAIN suit la règle des films : sans classification ou absente = acceptée.
    Relevé sain mais VIEUX (plus de age_max, jusqu'à age_garde) : la dernière classification connue de la série est gardée (raison commençant par
    PREFIXE_GARDEE : l'appelant l'écrit au journal) ; une série jamais classée ou absente reste REFUSÉE (« non mesuré »). Au-delà de age_garde : refus."""
    ok, r = source_ok(releve, maintenant, age_max)
    if not ok:
        if r == "source trop vieille" and source_ok(releve, maintenant, age_garde)[0]:
            t = _tmdb(tmdb)
            if t is None:
                return False, "identifiant de série invalide"
            for s in _liste(releve):
                if isinstance(s, dict) and _tmdb(s.get("tmdb")) == t and isinstance(s.get("cert"), str) and s["cert"].strip():
                    return serie_ok_enfants(s["cert"]), "%s %r (relevé ancien)" % (PREFIXE_GARDEE, s["cert"])
            return False, "non mesuré : série sans classification connue et relevé ancien"
        return False, r
    t = _tmdb(tmdb)
    if t is None:
        return False, "identifiant de série invalide"
    for s in _liste(releve):
        if isinstance(s, dict) and _tmdb(s.get("tmdb")) == t:
            return serie_ok_enfants(s.get("cert")), "classification %r" % (s.get("cert"),)
    return True, "série absente du relevé : inconnue"


def cert_de_serie(releve, tmdb):
    """Classification stockée d'une série ; None si absente, ou si tmdb est vide ou non numérique (jamais la première série sans tmdb)."""
    t = _tmdb(tmdb)
    if t is None:
        return None
    for s in _liste(releve) or []:
        if isinstance(s, dict) and _tmdb(s.get("tmdb")) == t:
            return s.get("cert")
    return None
