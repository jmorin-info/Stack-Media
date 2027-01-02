# -*- coding: utf-8 -*-
"""v102_versions : clé « possedees » de GET /w/versions-ici (film), v1.0.2, chantier qualité (02/01/2027). Lecture seule, rien n'est supprimé ni remplacé.
Enveloppe les modules du lot « versions possédées » COPIÉS à l'identique dans v102/ (comparer, compatibilite, regroupement, fiche, qualite_lib ;
essai : copies identiques aux originaux de scripts/). Fiches : fiche-image.json si le fichier y est (par chemin), sinon ce que dit le gestionnaire
(définition, plage dynamique, taille, durée) ; tout le reste est « non mesuré ». Le choix manuel passe toujours avant (choisir(..., choix))."""
import os, sys

import fiche_claire as FC

DOSSIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "v102")
_M = {}


def modules():
    """(comparer, compatibilite, regroupement, fiche) ou None si un module manque."""
    if not _M:
        if DOSSIER not in sys.path:
            sys.path.append(DOSSIER)
        try:
            import comparer, compatibilite, regroupement, fiche
            _M.update(C=comparer, K=compatibilite, R=regroupement, F=fiche)
        except Exception:
            _M["erreur"] = True
    return None if _M.get("erreur") else (_M["C"], _M["K"], _M["R"], _M["F"])


def _idx_chemin(d):
    out = {}
    for k, x in (d.get("titres") or {}).items():
        if isinstance(x, dict) and x.get("chemin"):
            out[str(x["chemin"])] = (k, x)
    return out


def fiche_par_chemin(chemin):
    return _index_chemin().get(str(chemin or ""))


def _index_chemin():
    d = FC._json(FC.FICHE_IMAGE)
    cle = "v102:chemin"
    with FC._V:
        c = FC._C.get(cle)
        if c and c[0] is d:
            return c[1]
    try:
        v = _idx_chemin(d) if isinstance(d, dict) else {}
    except Exception:
        v = {}
    with FC._V:
        FC._C[cle] = (d, v)
    return v


def _mesuree(id_, nom, f, libelle):
    """Fiche d'après le gestionnaire (mediaInfo) : seulement ce qu'il a lu ; le reste reste None."""
    mi = (f or {}).get("mediaInfo") or {}
    try:
        h = int(str(mi.get("resolution") or "").lower().split("x")[-1])
    except ValueError:
        h = None
    dr = str(mi.get("videoDynamicRangeType") or "")
    hdr = "HDR10+" if "HDR10PLUS" in dr.upper().replace(" ", "") else "HDR10" if "HDR10" in dr.upper() else "HLG" if "HLG" in dr.upper() else "SDR" if dr.upper() == "SDR" else None
    return {"id": id_, "libelle": libelle, "nom": nom, "hauteur": h, "hdr": hdr, "dv": None if "DV" in dr.upper() or not dr else "aucun" if hdr else None,
            "taille": (f or {}).get("size") if isinstance((f or {}).get("size"), int) else None,
            "qualite": (((f or {}).get("quality") or {}).get("quality") or {}).get("name")}


def fiches(t, f, chemin, service, V, L):
    """Une fiche par entrée de L (id identique) : la principale puis les voisins."""
    F_ = modules()[3]
    out = []
    taille = f.get("size") if isinstance(f.get("size"), int) else 0
    for x in L:
        if x["id"] == "principale":
            fi = FC.fiche_image(service, f.get("id") if isinstance(f.get("id"), int) else -1, taille)
            k = "%s:%s:%s" % (service, f.get("id"), taille)
            fic = F_.depuis_fiche_image(k, fi, x["nom"]) if fi else _mesuree(x["id"], os.path.basename(chemin or ""), f, x["nom"])
        else:
            v = next((v for v in V if v["id"] == x["id"]), {})
            e = fiche_par_chemin(v.get("fichier"))
            fic = F_.depuis_fiche_image(e[0], e[1], x["nom"]) if e else {"id": x["id"], "libelle": x["nom"], "nom": os.path.basename(str(v.get("fichier") or ""))}
        fic["id"], fic["libelle"] = x["id"], x["nom"]
        out.append(fic)
    return out


def possedees(t, f, chemin, service, V, L, gardes, choix):
    """-> dict « possedees » ou None (module absent, panne : la page garde son rendu d'avant)."""
    m = modules()
    if not m or len(L) < 2:
        return None
    C, K, R, _ = m
    try:
        F = fiches(t, f, chemin, service, V, L)
        return {"comparaison": C.comparer(F), "groupes": R.grouper(F, set(gardes or ())), "compat": {x["id"]: K.compat(x) for x in F}, "meilleure": K.choisir(F, choix)}
    except Exception:
        return None
