# -*- coding: utf-8 -*-
"""ensemble.py : « À voir ensemble », liste commune des adultes (chantier fonctions-20261225).

La page n'écrit que des décisions, une par fichier, dans data/ensemble/decisions/ (nom libre en .json, écriture atomique : fichier
temporaire puis renommage) : {"action": "ajouter"|"retirer", "genre": "movie"|"tv", "tmdb": <int>, "profil": "<id>", "quand": <epoch>}.
Ce module les relit dans l'ordre de « quand » (la dernière décision sur un titre gagne) et écrit ensemble.json : titres, qui l'a proposé,
quand, qui l'a déjà vu, « vous ne l'avez vu ni l'un ni l'autre », et le lien vers « Ce soir » (rempli par ce_soir.py).
Les décisions ne sont jamais modifiées ni effacées ici."""
import datetime, os

import fonctions_commun as F

DOSSIER = os.path.join(F.DATA, "ensemble", "decisions")


def decisions():
    out = []
    for n in sorted(os.listdir(DOSSIER)) if os.path.isdir(DOSSIER) else []:
        if not n.endswith(".json"):
            continue
        x = F.lire_json(os.path.join(DOSSIER, n), None)
        if isinstance(x, dict) and x.get("action") in ("ajouter", "retirer") and x.get("genre") in ("movie", "tv") and str(x.get("tmdb") or "").isdigit():
            out.append(x)
    return sorted(out, key=lambda x: x.get("quand") or 0)


def vu_par(D, pid, genre, tmdb):
    if D.vus.vu(pid, genre, tmdb):
        return True
    pre = "tv:%d:" % int(tmdb)            # série : un épisode vu suffit à dire « déjà commencée »
    return genre == "tv" and any(k.startswith(pre) and v == "vu" for k, v in (D.vus.par.get(pid) or {}).items())


def calculer(D):
    adultes = D.adultes
    noms = {p["id"]: p["nom"] for p in D.profils}
    liste = {}
    for x in decisions():
        k = (x["genre"], int(x["tmdb"]))
        if x["action"] == "ajouter":
            liste.setdefault(k, {"propose_par": x.get("profil"), "quand": x.get("quand")})
        else:
            liste.pop(k, None)
    titres = []
    for (genre, tmdb), d in sorted(liste.items(), key=lambda kv: -(kv[1].get("quand") or 0)):
        info = D.film(tmdb) if genre == "movie" else D.serie(tmdb)
        vus = [p["id"] for p in adultes if vu_par(D, p["id"], genre, tmdb)]
        q = datetime.date.fromtimestamp(d["quand"]) if d.get("quand") else None
        aucun = not vus
        phrase = "Proposé par %s%s." % (noms.get(d["propose_par"], "l'un de vous"), " le %s" % F.date_fr(q) if q else "")
        if aucun:
            phrase += " Vous ne l'avez vu ni l'un ni l'autre." if len(adultes) == 2 else " Personne ne l'a encore vu."
        else:
            phrase += " %s l'%s déjà vu." % (" et ".join(noms[v] for v in vus), "ont" if len(vus) > 1 else "a")
        if genre == "movie" and not info["possede"]:
            phrase += " Pas encore chez toi."
        titres.append({"cle": "%s-%d" % ("film" if genre == "movie" else "serie", tmdb), "genre": genre, "tmdb": tmdb, "titre": info["titre"],
                       "annee": info["annee"], "affiche": info["affiche"], "duree_min": info["duree_min"], "enfants": info["enfants"],
                       "possede": info["possede"], "propose_par": {"id": d["propose_par"], "nom": noms.get(d["propose_par"])}, "quand": q.isoformat() if q else None,
                       "vu_par": [{"id": v, "nom": noms[v]} for v in vus], "ni_l_un_ni_l_autre": aucun, "phrase": phrase, "ce_soir": None})
    return {"genere": F.date_courte(D.auj), "maj": int(F.maintenant()), "groupe": "+".join(p["id"] for p in adultes[:2]),
            "decisions": {"dossier": "/data/ensemble/decisions/",
                          "forme": "un fichier .json par décision, écrit par la page (temporaire puis renommage) : {action ajouter|retirer, genre movie|tv, "
                                   "tmdb, profil, quand (epoch)} ; la dernière décision sur un titre gagne ; relu à chaque calcul (06:35, 17:25, et dès "
                                   "qu'un fichier arrive : media-fonctions-ensemble.path)"},
            "forme": "titres[{cle, genre, tmdb, titre, annee, affiche, duree_min, enfants, possede, propose_par{id, nom}, quand, vu_par[{id, nom}], "
                     "ni_l_un_ni_l_autre, phrase, ce_soir{groupe, creneau, rang}|null}] (le plus récent d'abord)",
            "titres": titres}
