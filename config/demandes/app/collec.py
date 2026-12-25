# -*- coding: utf-8 -*-
"""collec : collections intelligentes de la médiathèque (19/12/2026, chantier collections-20261219, demande de jmorin).
Module de media-demandes (stdlib seule), chargé par serveur.py. LECTURE SEULE : il ne lit que data/collections/collections.json,
calculé toutes les heures sur la station par scripts/collections-calcul.py (Radarr, qualité réelle, état vu Kodi, Wikidata pour les
films primés). Aucun indexeur, aucune requête TMDb, aucune écriture (Radarr, Sonarr, Kodi).

Routes :
  GET /collec.js                                  script de la page (onglet « Collections »), public comme les autres fichiers statiques
  GET /w/collections?profil=                      (identifiants web) toutes les collections, 12 affiches par collection
  GET /w/collection?id=&profil=                   (identifiants web) une collection complète (60 titres au plus)
  GET /api/collections?profil=&groupe=&id=&ordre=&limite=   (jeton DEMANDES_API_TOKEN, comme /api/demandes) pour les rangées et le hub Kodi
Profil Enfants : filtrage CÔTÉ SERVEUR (profil imposé par le cookie signé ou l'identifiant enfants, cf. REVUE-CODE I-2) : seuls les films
familiaux passent (portail.pour_enfants : genres, classification, langue ; liste d'exclusion ; mots-clés adultes ; contrôle TMDb en cache).
"""
import json, os, re, sys, threading, time, urllib.parse

E = os.environ
CTX = {}
DATA = os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db"))
FICHIER = os.path.join(DATA, "collections", "collections.json")
APP = os.path.dirname(os.path.abspath(__file__))
_C = {"mtime": None, "d": None}
_V = threading.Lock()
GROUPES = {"vitrines": "Vitrines", "ce-soir": "Pour ce soir", "a-finir": "À finir", "sagas": "Sagas", "realisateurs": "Réalisateurs",
           "acteurs": "Acteurs", "primes": "Films primés", "ambiances": "Ambiances", "jamais-vus": "Jamais vus", "decennies": "Par décennie"}


def init(ctx):
    CTX.update(ctx)


def P():
    return sys.modules.get("portail")


def donnees():
    """collections.json relu à chaud (date de modification) ; None tant que le premier calcul n'a pas eu lieu."""
    try:
        mt = os.stat(FICHIER).st_mtime
    except OSError:
        return None
    with _V:
        if mt != _C["mtime"]:
            try:
                with open(FICHIER, encoding="utf-8") as f:
                    _C["d"] = json.load(f)
                _C["mtime"] = mt
            except (OSError, ValueError):
                pass
        return _C["d"]


_ENF = {}


def ok_enfants(tmdb, f):
    """Règle du profil Enfants, gardée en mémoire tant que la fiche, la marque « enfants » et la liste d'exclusion ne changent pas (lot Cohérence : 140 ms par
    ouverture avant). La marque de la médiathèque décide d'abord : Collections et Médiathèque montrent les mêmes titres."""
    p, a = P(), sys.modules.get("accueil")
    marque = None
    if a:
        d = a.lire("fiches/index.json")
        if _ENF.get("src") is not d:
            _ENF.update(src=d, v={x.get("cle"): x.get("enfants") is True for x in a.index_titres()}, r={})
        marque = _ENF["v"].get("film-%s" % tmdb)
    x = p.exclusions()["mtime"] if p and hasattr(p, "exclusions") else None
    if _ENF.get("x") != x or _ENF.get("c") != _C["mtime"] or time.time() - _ENF.get("t", 0) > 21600:
        _ENF.update(x=x, c=_C["mtime"], t=time.time(), r={})
    r = _ENF.setdefault("r", {})
    if tmdb not in r:
        r[tmdb] = marque is not False and _ok_enfants(tmdb, f)
    return r[tmdb]


def _ok_enfants(tmdb, f):
    """Même règle que le reste de la page (portail.pour_enfants + exclusions), sur les données locales de Radarr ; prudente en cas de doute."""
    p = P()
    if not p or f.get("ad"):
        return False
    try:
        if p.exclu("movie", int(tmdb), f.get("t") or "", f.get("to") or ""):
            return False
        if not p.pour_enfants(f.get("g") or [], f.get("cert") or "", f.get("l") or ""):
            return False
        c = CTX["dispo"].lire("meta", "enf:movie:%d" % int(tmdb), 0)      # contrôle TMDb déjà fait par la page (genres, mots-clés) : s'il dit adulte, on écarte
        return not (c and c.get("adulte"))
    except Exception:
        return False


def badges(q):
    b = []
    if q.get("k4"):
        b.append("4K")
    dv = q.get("dv")
    if dv:
        b.append("DV FEL" if dv == "7-FEL" else "DV MEL" if dv == "7-MEL" else "Dolby Vision")
    elif "HDR10" in (q.get("hdr") or ""):
        b.append("HDR10+" if "Plus" in q["hdr"] else "HDR10")
    if q.get("thd_atmos") or q.get("atmos"):
        b.append("Atmos")
    if q.get("dtsx"):
        b.append("DTS:X")
    if q.get("remux"):
        b.append("Remux")
    return b


def item(tmdb, f, rang=None, annees=None, qui="parent"):
    x = {"type": "movie", "tmdb": int(tmdb), "titre": f.get("t"), "titre_orig": f.get("to"), "annee": f.get("a"), "poster": f.get("p") or "",
         "fanart": f.get("fa") or "", "duree_min": f.get("d") or 0, "genres": f.get("g") or [], "note": f.get("note") or 0, "vu": qui in f["vu_par"] if isinstance(f.get("vu_par"), list) else bool(f.get("vu")),
         "vu_le": f.get("der") or "", "badges": badges(f.get("q") or {}), "provenance": f.get("prov") or "", "code": "bib",
         "realisation": f.get("r") or []}
    if rang is not None:
        x["rang"] = rang
    if annees and str(tmdb) in annees and annees[str(tmdb)]:
        x["prix_annee"] = annees[str(tmdb)]
    return x


COURT = ("fanart", "realisation", "genres", "titre_orig", "provenance", "vu_le")


def liste(profil, ident=None, limite=12, ordre=None, groupe=None, court=False, depuis=0):
    d = donnees()
    if not isinstance(d, dict) or not d:   # pwa-suite-20261224 : lecture tolérante (fichier d'un autre type = pas encore calculé)
        return {"pret": False, "collections": [], "message": "Premier calcul des collections en cours (toutes les heures sur la station)."}
    F = d.get("films") if isinstance(d.get("films"), dict) else {}
    F = {k: v for k, v in F.items() if isinstance(v, dict)}
    enf = profil == "enfants"
    sortie = []
    for c in d.get("collections") if isinstance(d.get("collections"), list) else []:
        try:
            x = _une(c, F, enf, ident, limite, ordre, groupe, court, depuis, profil)   # pwa-suite-20261224 : une collection abîmée est sautée, pas la page
        except (KeyError, TypeError, ValueError, AttributeError):
            x = None
        if x:
            sortie.append(x)
    return {"pret": True, "maj": d.get("maj"), "collections": sortie, "groupes": GROUPES,
            "source": "Calculé chaque heure par la station, d'après ta médiathèque et ce que tu as vu."}


def _une(c, F, enf, ident, limite, ordre, groupe, court, depuis=0, profil="parent"):
    if isinstance(c, dict):
        if (ident and c["id"] != ident) or (groupe and c["groupe"] != groupe):
            return None
        if enf and c["groupe"] in ("acteurs",):            # têtes d'affiche : surtout des films pour adultes, rien d'utile
            return None
        ids = c.get("histoire") if (ordre == "histoire" and c.get("histoire")) else c["items"]
        ids = [i for i in ids if str(i) in F and (not enf or ok_enfants(i, F[str(i)]))]
        if not ids or (enf and len(ids) < 2 and c["groupe"] not in ("vitrines",)):
            return None
        hist = [i for i in (c.get("histoire") or []) if i in ids] if c.get("histoire") else None
        x = {"id": c["id"], "groupe": c["groupe"], "groupe_txt": GROUPES.get(c["groupe"], c["groupe"]), "titre": c["titre"],
             "sous": c["sous"] if not enf else "%d titre%s" % (len(ids), "s" if len(ids) > 1 else ""), "n": len(ids) if enf else c["n"],
             "ordre": "histoire" if (ordre == "histoire" and c.get("histoire")) else "sortie", "a_ordre_histoire": bool(c.get("histoire")),
             "items": [item(i, F[str(i)], depuis + k + 1, c.get("annees"), profil) for k, i in enumerate(ids[depuis:depuis + limite])],
             "depuis": depuis, "possibles": len(ids)}
        if court:                                    # vue d'ensemble de la page : champs utiles à l'affichage seulement
            for it in x["items"]:
                for k in COURT:
                    it.pop(k, None)
        if hist and ident:
            x["ordre_histoire"] = hist
        return x


def route(h, methode, chemin):
    if methode != "GET":
        return False
    if chemin == "/collec.js":
        with open(os.path.join(APP, "collec.js"), "rb") as f:
            h.envoyer(200, f.read(), "text/javascript")
        return True
    if chemin not in ("/w/collections", "/w/collection", "/api/collections"):
        return False
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}
    if chemin == "/api/collections":
        if not h.autorise_api():
            h.envoyer(401, {"erreur": "non autorisé"})
            return True
        profil = q.get("profil", "parent")
        if profil not in ("parent", "enfants"):
            h.envoyer(400, {"erreur": "profil : parent | enfants"})
            return True
        try:
            lim = max(1, min(60, int(q.get("limite") or 25)))
        except ValueError:
            lim = 25
        h.envoyer(200, liste(profil, q.get("id") or None, lim, q.get("ordre"), q.get("groupe") or None))
        return True
    if not h.exiger_web():
        return True
    profil = "enfants" if q.get("profil") == "enfants" else "parent"      # serveur.imposer_get a déjà forcé « enfants » si le navigateur est verrouillé
    if chemin == "/w/collections":
        h.envoyer(200, liste(profil, None, 10, court=True))
    else:
        if not q.get("id"):
            h.envoyer(400, {"erreur": "paramètre id manquant"})
            return True
        dep = int(q["depuis"]) if re.fullmatch(r"\d{1,5}", q.get("depuis", "")) else 0
        r = liste(profil, q["id"], 60, q.get("ordre"), depuis=dep)      # lot Cohérence (2.3) : 60 titres à la fois, « Suite » pour les suivants
        h.envoyer(200 if r.get("collections") or not r.get("pret") else 404, r if r.get("collections") or not r.get("pret") else {"erreur": "collection inconnue"})
    return True
