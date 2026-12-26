# -*- coding: utf-8 -*-
"""ensemble.py : « À voir ensemble », liste commune des adultes (chantier fonctions-20261225 ; règle de la page depuis le lot ensemble2 du 26/12).

La page n'écrit que des décisions, une par fichier, dans data/ensemble/decisions/ (nom libre en .json, écriture atomique : fichier
temporaire puis renommage) : {"action": "ajouter"|"retirer", "genre": "movie"|"tv", "tmdb": <int>, "profil": "<id>", "quand": <epoch>}.
Ce module les relit dans l'ordre de « quand » et en déduit l'état de chaque titre avec la MÊME règle que la page (config/demandes/app/ensemble.py,
etats(), mêmes délais) : « ajouter » de l'un = proposition ; « ajouter » de l'autre = accord ; « retirer » de l'autre avant son accord = « pas ce soir »
(un jour : il peut encore dire oui) ; « retirer » ensuite, ou par celui qui propose = retiré (dix minutes pour « Annuler »).
ensemble.json garde sa forme : titres proposés ou acceptés, qui l'a proposé, quand, qui l'a déjà vu, « vous ne l'avez vu ni l'un ni l'autre »,
le lien vers « Ce soir » (rempli par ce_soir.py, titres acceptés seulement) ; s'y ajoutent « etat » (propose|accepte), « attend » (profil qui doit
répondre, ou null) et « propose_t » (epoch de la proposition). Les décisions ne sont jamais modifiées ni effacées ici."""
import datetime, json, os, re

import fonctions_commun as F

DOSSIER = os.path.join(F.DATA, "ensemble", "decisions")
MAX_OCTETS = 4096                                            # comme la page : une décision plus grosse est ignorée
REFUS_S, REMETTRE_S = 86400, 600                             # comme la page : « pas ce soir » vaut un jour ; un retrait s'annule pendant dix minutes


def _num(x):
    return x if isinstance(x, int) and not isinstance(x, bool) and 0 < x < 10 ** 9 else 0


def _n(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) < 1e12 else None


def decisions():
    """Décisions lisibles, dans l'ordre (quand, nom du fichier), avec la même tolérance que la page : fichier abîmé, trop gros ou d'une autre
    forme ignoré. -> [{action, genre, tmdb (int), profil, quand}]."""
    try:
        noms = sorted(n for n in os.listdir(DOSSIER) if n.endswith(".json"))
    except OSError:
        return []
    out = []
    for n in noms:
        ch = os.path.join(DOSSIER, n)
        try:
            if os.stat(ch).st_size > MAX_OCTETS:
                continue
            with open(ch, encoding="utf-8") as f:
                x = json.load(f)
        except (OSError, ValueError, RecursionError):
            continue
        if not isinstance(x, dict):
            continue
        t = x.get("tmdb")
        t = int(t) if isinstance(t, str) and re.fullmatch(r"[1-9]\d{0,8}", t) else _num(t)
        p = x.get("profil")
        if x.get("action") in ("ajouter", "retirer") and x.get("genre") in ("movie", "tv") and t and _n(x.get("quand")) is not None \
                and isinstance(p, str) and p.strip():
            out.append({"action": x["action"], "genre": x["genre"], "tmdb": t, "profil": p, "quand": x["quand"]})
    return sorted(out, key=lambda x: x["quand"])


def etats(ids, L, maintenant):
    """[pur] Copie de etats() de la page (config/demandes/app/ensemble.py) : même règle, mêmes délais ; l'essai fonctions-test.py compare les deux.
    Seul ajout : « le », epoch de la proposition en cours (ne change aucun état).
    -> {(genre, tmdb): {etat propose|accepte|refuse|retire, par (qui propose), quand (dernier geste), qui (dernier geste), le}}."""
    E = {}
    for x in L:
        p, q, k = x["profil"], x["quand"], (x["genre"], x["tmdb"])
        if p not in ids:
            continue
        e = E.get(k)
        if x["action"] == "ajouter":
            if e and e["etat"] == "propose" and p != e["par"]:
                E[k] = dict(e, etat="accepte", quand=q, qui=p)
            elif e and e["etat"] == "refuse" and p == e["qui"] and q - e["quand"] <= REFUS_S:      # oui finalement
                E[k] = dict(e, etat="accepte", quand=q, qui=p)
            elif e and e["etat"] == "retire" and p == e["qui"] and q - e["quand"] <= REMETTRE_S:   # « Annuler » après un retrait
                E[k] = dict(e, etat="accepte", quand=q, qui=p)
            elif not e or e["etat"] in ("refuse", "retire"):
                E[k] = {"etat": "propose", "par": p, "quand": q, "qui": p, "le": q}
        elif e:
            if e["etat"] == "propose" and p != e["par"]:
                E[k] = dict(e, etat="refuse", quand=q, qui=p)
            elif e["etat"] == "accepte":
                E[k] = dict(e, etat="retire", quand=q, qui=p)
            elif e["etat"] == "propose":
                del E[k]
    return {k: e for k, e in E.items() if e["etat"] in ("propose", "accepte") or maintenant - e["quand"] <= (REFUS_S if e["etat"] == "refuse" else REMETTRE_S)}


def vu_par(D, pid, genre, tmdb):
    if D.vus.vu(pid, genre, tmdb):
        return True
    pre = "tv:%d:" % int(tmdb)            # série : un épisode vu suffit à dire « déjà commencée »
    return genre == "tv" and any(k.startswith(pre) and v == "vu" for k, v in (D.vus.par.get(pid) or {}).items())


def calculer(D):
    adultes = D.adultes
    couple = [p["id"] for p in adultes[:2]] if len(adultes) >= 2 else []      # comme la page : les deux premiers adultes du registre
    noms = {p["id"]: p["nom"] for p in D.profils}
    E = etats(couple, decisions(), F.maintenant())
    titres = []
    for (genre, tmdb), e in sorted(((k, e) for k, e in E.items() if e["etat"] in ("propose", "accepte")), key=lambda kv: -kv[1]["quand"]):
        info = D.film(tmdb) if genre == "movie" else D.serie(tmdb)
        vus = [p["id"] for p in adultes if vu_par(D, p["id"], genre, tmdb)]
        q = datetime.date.fromtimestamp(e["le"]) if e.get("le") else None
        aucun = not vus
        attend = next((p for p in couple if p != e["par"]), None) if e["etat"] == "propose" else None
        phrase = "Proposé par %s%s." % (noms.get(e["par"], "l'un de vous"), " le %s" % F.date_fr(q) if q else "")
        phrase += " Vous êtes d'accord tous les deux." if e["etat"] == "accepte" else " En attente de la réponse de %s." % noms.get(attend, "l'autre")
        if aucun:
            phrase += " Vous ne l'avez vu ni l'un ni l'autre." if len(adultes) == 2 else " Personne ne l'a encore vu."
        else:
            phrase += " %s l'%s déjà vu." % (" et ".join(noms[v] for v in vus), "ont" if len(vus) > 1 else "a")
        if genre == "movie" and not info["possede"]:
            phrase += " Pas encore chez toi."
        titres.append({"cle": "%s-%d" % ("film" if genre == "movie" else "serie", tmdb), "genre": genre, "tmdb": tmdb, "titre": info["titre"],
                       "annee": info["annee"], "affiche": info["affiche"], "duree_min": info["duree_min"], "enfants": info["enfants"],
                       "possede": info["possede"], "propose_par": {"id": e["par"], "nom": noms.get(e["par"])}, "quand": q.isoformat() if q else None,
                       "vu_par": [{"id": v, "nom": noms[v]} for v in vus], "ni_l_un_ni_l_autre": aucun, "phrase": phrase, "ce_soir": None,
                       "etat": e["etat"], "attend": attend, "propose_t": int(e["le"]) if e.get("le") else None})
    return {"genere": F.date_courte(D.auj), "maj": int(F.maintenant()), "groupe": "+".join(p["id"] for p in adultes[:2]),
            "decisions": {"dossier": "/data/ensemble/decisions/",
                          "forme": "un fichier .json par décision, écrit par la page (temporaire puis renommage) : {action ajouter|retirer, genre movie|tv, "
                                   "tmdb, profil, quand (epoch)} ; état déduit avec la règle de la page (etats() de app/ensemble.py : « ajouter » de l'un = "
                                   "proposition, de l'autre = accord, « retirer » de l'autre avant son accord = pas ce soir pendant un jour) ; relu à chaque "
                                   "calcul (06:35, 17:25, et dès qu'un fichier arrive : media-fonctions-ensemble.path)"},
            "forme": "titres[{cle, genre, tmdb, titre, annee, affiche, duree_min, enfants, possede, propose_par{id, nom}, quand (date de la proposition), "
                     "vu_par[{id, nom}], ni_l_un_ni_l_autre, phrase, ce_soir{groupe, creneau, rang}|null (titres acceptés seulement), etat propose|accepte, "
                     "attend (profil qui doit répondre)|null, propose_t (epoch de la proposition)}] (le dernier geste d'abord)",
            "titres": titres}
