#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gouts_profil.py (ia-autour-20261225, amélioration 10) : les goûts CORRIGEABLES de chaque profil, à partir des gestes de la page.

La page écrit UN fichier par geste dans config/demandes/data/intelligence/gouts/decisions/ (nom libre finissant par .json) :
  {quand: <epoch>, profil, sorte: "genre" | "personne" | "titre", valeur (genre, personne) ou cle (titre : film-<tmdb> / serie-<tmdb>),
   geste: "pas_pour_moi" | "plus_comme_ca" | "annuler", raison: <texte libre, facultatif>}
  pas_pour_moi = écarté ; plus_comme_ca = voulu (« j'en veux plus comme ça ») ; annuler = le geste précédent sur la même chose est défait.
Le geste le plus récent gagne (par profil, sorte et chose). Aucun fichier de geste n'est jamais effacé ni déplacé : c'est l'historique.

Ce script écrit config/demandes/data/intelligence/gouts/<profil>.json (lu par la page, par l'agent des fonctions, par la recherche par
phrase et par la saison suivante) et gouts/etat.json (gestes lus, gestes ignorés et pourquoi). Il ne touche à aucun autre fichier
(pour-toi.json appartient à l'agent des fonctions). Pur, sans réseau, sans modèle. Contrat : plan/ia-autour-20261225/GOUTS.md.

Modes : --simuler (dit ce qui serait écrit, n'écrit rien) | --appliquer | --retour (met de côté les fichiers par profil ; les gestes restent)."""
import os, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intel_commun as ic
import criteres as C

DOSSIER = os.path.join(ic.SORTIE, "gouts")
GESTES = os.path.join(DOSSIER, "decisions")
SORTES = {"genre": "genres", "personne": "personnes", "titre": "titres"}
GESTES_OK = ("pas_pour_moi", "plus_comme_ca", "annuler")
DIT = {"pas_pour_moi": "pas pour moi", "plus_comme_ca": "plus comme ça"}
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
_GENRES = {C.norm(g): g for g in C.GENRES}


def jour_long(t, maintenant):
    """« le 25 décembre » (l'année n'est dite que si ce n'est pas l'année en cours)."""
    d, m = time.localtime(t), time.localtime(maintenant)
    return "le %s %s%s" % ("1er" if d.tm_mday == 1 else d.tm_mday, MOIS[d.tm_mon - 1], "" if d.tm_year == m.tm_year else " %d" % d.tm_year)


def lire_gestes(dossier=None):
    """-> (gestes valides triés du plus ancien au plus récent, ignorés [{fichier, pourquoi}]). Un fichier illisible n'arrête rien."""
    dossier = dossier or GESTES
    bons, ignores = [], []
    try:
        noms = sorted(n for n in os.listdir(dossier) if n.endswith(".json"))
    except OSError:
        return bons, ignores
    for n in noms:
        x = ic.lire_json(os.path.join(dossier, n), None)
        g, pourquoi = valider(x)
        if g:
            bons.append(dict(g, fichier=n))
        else:
            ignores.append({"fichier": n, "pourquoi": pourquoi})
    bons.sort(key=lambda g: (g["quand"], g["fichier"]))
    return bons, ignores


def valider(x):
    """Geste brut -> (geste propre, None) ou (None, pourquoi il est ignoré)."""
    if not isinstance(x, dict):
        return None, "illisible"
    q = x.get("quand")
    if not isinstance(q, (int, float)) or isinstance(q, bool) or q <= 0:
        return None, "date absente ou pas un nombre"
    if not isinstance(x.get("profil"), str) or not x["profil"]:
        return None, "profil absent"
    if x.get("sorte") not in SORTES:
        return None, "sorte inconnue (genre, personne ou titre)"
    if x.get("geste") not in GESTES_OK:
        return None, "geste inconnu (pas_pour_moi, plus_comme_ca ou annuler)"
    g = {"quand": int(q), "profil": x["profil"], "sorte": x["sorte"], "geste": x["geste"], "raison": str(x.get("raison") or "").strip()[:200]}
    if x["sorte"] == "titre":
        cle = x.get("cle") or x.get("valeur")
        if not isinstance(cle, str) or not cle.split("-")[0] in ("film", "serie") or not cle.split("-")[-1].isdigit():
            return None, "clé de titre attendue (film-<tmdb> ou serie-<tmdb>)"
        g["cle"], g["id"] = cle, cle
    else:
        v = x.get("valeur")
        if not isinstance(v, str) or not v.strip():
            return None, "valeur absente"
        v = " ".join(v.split())[:80]
        if x["sorte"] == "genre":
            if C.norm(v) not in _GENRES:
                return None, "genre inconnu (liste du moteur de critères)"
            v = _GENRES[C.norm(v)]
        g["valeur"], g["id"] = v, C.norm(v)
    return g, None


def calculer(gestes, profils, titres=None, maintenant=None):
    """Gestes (du plus ancien au plus récent) -> {profil: fiche des goûts}. Fonction pure. titres : {cle: titre} pour l'affichage."""
    maintenant = maintenant or time.time()
    titres = titres or {}
    etat = {p: {} for p in profils}                                  # profil -> (sorte, id) -> dernier geste
    n = {p: 0 for p in profils}
    for g in gestes:
        if g["profil"] not in etat:
            continue
        n[g["profil"]] += 1
        etat[g["profil"]][(g["sorte"], g["id"])] = g                 # le plus récent gagne (liste triée)
    out = {}
    for p in profils:
        f = {"profil": p, "genere": int(maintenant), "contrat": 1, "n_gestes": n[p]}
        for s in SORTES.values():
            f[s] = {"ecartes": [], "voulus": []}
        f["annules"] = []
        for (sorte, _), g in sorted(etat[p].items(), key=lambda kv: -kv[1]["quand"]):
            e = {"quand": g["quand"], "raison": g["raison"], "geste": g["geste"]}
            if sorte == "titre":
                e["cle"], e["titre"] = g["cle"], titres.get(g["cle"])
                nom = e["titre"] or g["cle"]
            else:
                e["valeur"] = g["valeur"]
                nom = g["valeur"]
            e["nom"] = nom
            if g["geste"] == "annuler":
                e["sorte"] = sorte
                e["phrase"] = "Tu as annulé ton choix, %s" % jour_long(g["quand"], maintenant)
                f["annules"].append(e)
                continue
            e["phrase"] = "Tu as dit : %s, %s" % (DIT[g["geste"]], jour_long(g["quand"], maintenant)) + (" (« %s »)" % g["raison"] if g["raison"] else "")
            f[SORTES[sorte]]["ecartes" if g["geste"] == "pas_pour_moi" else "voulus"].append(e)
        ne = sum(len(f[s]["ecartes"]) for s in SORTES.values())
        nv = sum(len(f[s]["voulus"]) for s in SORTES.values())
        f["phrase"] = ("Tu n'as encore rien écarté ni demandé en plus." if not ne + nv else
                       " ; ".join(x for x in ("%s écarté%s" % (ne, "s" if ne > 1 else "") if ne else "", "%d voulu%s en plus" % (nv, "s" if nv > 1 else "") if nv else "") if x) + ".")
        out[p] = f
    return out


def charger(profil, dossier=None):
    """Goûts d'un profil pour les autres scripts (criteres.filtrer(gouts=…), saison suivante). Absent ou illisible : None (aucun effet)."""
    x = ic.lire_json(os.path.join(dossier or DOSSIER, "%s.json" % profil), None)
    return x if isinstance(x, dict) and x.get("contrat") == 1 else None


def titres_ecartes(gouts):
    """Clés des titres écartés d'une fiche de goûts (ensemble vide si pas de fiche)."""
    return {x.get("cle") for x in ((gouts or {}).get("titres") or {}).get("ecartes") or [] if isinstance(x, dict) and x.get("cle")}


def _titres():
    idx = ic.lire_json(os.path.join(ic.DATA, "fonctions/fiches/index.json"), {}) or {}
    return {x["cle"]: x.get("titre") for x in idx.get("titres") or [] if isinstance(x, dict) and x.get("cle")}


def main(a):
    mode = a[0] if a else ""
    if mode not in ("--simuler", "--appliquer", "--retour"):
        print("modes : --simuler | --appliquer | --retour", file=sys.stderr)
        return 2
    profils = [p["id"] for p in ic.profils()]
    if mode == "--retour":
        t = int(time.time())
        for p in profils + ["etat"]:
            f = os.path.join(DOSSIER, "%s.json" % p)
            if os.path.exists(f):
                os.replace(f, f + ".retour-%d" % t)
        print("fichiers de goûts mis de côté (les gestes de la page restent en place)")
        return 0
    t = ic.maintenant()
    gestes, ignores = lire_gestes()
    inconnus = sorted({g["profil"] for g in gestes if g["profil"] not in profils})
    ignores += [{"fichier": g["fichier"], "pourquoi": "profil inconnu"} for g in gestes if g["profil"] not in profils]
    fiches = calculer(gestes, profils, _titres(), t)
    print("gestes lus : %d ; ignorés : %d%s" % (len(gestes), len(ignores), (" ; profils inconnus : " + ", ".join(inconnus)) if inconnus else ""))
    for p in profils:
        f = fiches[p]
        print("%s : %s" % (p, f["phrase"]))
        for s in SORTES.values():
            for e in f[s]["ecartes"] + f[s]["voulus"]:
                print("    %s %s : %s" % (s[:-1], e["nom"], e["phrase"]))
    if mode == "--appliquer":
        if not os.path.isdir(GESTES):                               # dossier des gestes : au compte media, la page y écrit
            os.makedirs(GESTES, mode=0o755, exist_ok=True)
            for d in (DOSSIER, GESTES):
                ic._chown_media(d)
        for p in profils:
            ic.ecrire_json(os.path.join(DOSSIER, "%s.json" % p), fiches[p])
        ic.ecrire_json(os.path.join(DOSSIER, "etat.json"), {"genere": int(t), "contrat": 1, "gestes_lus": len(gestes), "ignores": ignores[:50],
                                                            "n_ignores": len(ignores), "profils": profils})
        print("écrit : %s/<profil>.json (%d) et etat.json" % (DOSSIER, len(profils)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
