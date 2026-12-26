"""pwa-suite-20261224 (lot E) : deux versions gardées d'un même film (contrat station 2d23f96, plan/GARDER-LES-DEUX-20261225.md).
Source : /data/qualite/versions-gardees.json = {"genere", "films": {"<tmdb>": [{id, version, libelle, radarr_id, titre, taille_go, depuis, fichier}]}}.
Fichier absent ou illisible : rien. Aucun chemin ne vient du client : le client donne l'identifiant (« 634649-imax »), la page relit le fichier.
Lecture seule : la page ne déplace, ne renomme et n'écrit aucun fichier vidéo."""
import json
import os
import re

SOURCE = os.environ.get("VERSIONS_GARDEES", "/data/qualite/versions-gardees.json")
RATTACHEES = os.environ.get("VERSIONS_RATTACHEES") or os.path.join(os.path.dirname(SOURCE), "versions-rattachees.json")   # lot « Mes disques » (26/12)
RACINE = "/data/library/movies/"
RX_ID = re.compile(r"^(\d{1,9})-[a-z0-9_-]{1,24}$")
_CACHE, _CACHE_R = {"m": None, "d": {}}, {"m": None, "d": {}}


def _lire():
    """Versions gardées, plus les secondes copies reliées à leur film par la station (versions-rattacher.py : même forme, rang 50 et plus)."""
    d, r = _source(SOURCE, _CACHE, RACINE), _source(RATTACHEES, _CACHE_R, (RACINE, "/data/trident/films/"), 50)
    return {t: d.get(t, []) + [x for x in r.get(t, []) if x["fichier"] not in {y["fichier"] for y in d.get(t, [])}] for t in {**d, **r}} if r else d


def _source(source, cache, racines, rang=0):
    try:
        m = os.stat(source).st_mtime
    except OSError:
        return {}
    if cache["m"] == m:
        return cache["d"]
    try:
        with open(source, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for tm, L in ((d or {}).get("films") or {}).items() if isinstance((d or {}).get("films"), dict) else []:
        if not str(tm).isdigit() or not isinstance(L, list):
            continue
        bons = []
        for i, x in enumerate(L):
            if not isinstance(x, dict) or not RX_ID.match(str(x.get("id") or "")) or str(x["id"]).split("-")[0] != str(tm):
                continue
            f = str(x.get("fichier") or "")
            if not f.startswith(racines) or ".." in f.split("/") or os.path.normpath(f) != f or "\x00" in f:
                continue
            if rang + i < 100:                                       # deux chiffres au plus dans les jetons du téléphone
                bons.append(dict(x, n=rang + i))
        if bons:
            out[int(tm)] = bons
    cache.update(m=m, d=out)
    return out


def pour(tmdb):
    try:
        return list(_lire().get(int(tmdb)) or [])
    except (TypeError, ValueError):
        return []


def par_id(vid):
    m = RX_ID.match(str(vid or ""))
    if not m:
        return None
    return next((x for x in pour(m.group(1)) if x["id"] == vid), None)


def ident(x, tmdb):
    """Identifiant entier pour les jetons du téléphone (mobile.py) : tmdb * 100 + rang dans la liste."""
    return int(tmdb) * 100 + int(x["n"])


def par_ident(i):
    tmdb, n = divmod(int(i), 100)
    return next((x for x in pour(tmdb) if x["n"] == n), None)


def vf_d_abord(profil, langue_prevue):
    """Profil Enfants, ou règle de langue « VF » du profil : la version avec piste française devient le bouton principal."""
    return profil == "enfants" or str(langue_prevue or "").upper().startswith("VF")


def public(x):
    return {"id": x["id"], "ident": ident(x, str(x["id"]).split("-")[0]), "version": str(x.get("version") or ""), "libelle": str(x.get("libelle") or "Autre version"),
            "taille_go": x.get("taille_go"), "depuis": str(x.get("depuis") or "")[:10]}


def pour_fiche(tmdb, profil, langue_prevue):
    L = [public(x) for x in pour(tmdb)]
    if not L:
        return None
    vf = next((x for x in L if x["version"].upper() == "VF"), None) if vf_d_abord(profil, langue_prevue) else None
    return {"versions": L, "principale": vf["id"] if vf else ""}
