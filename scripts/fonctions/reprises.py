# -*- coding: utf-8 -*-
"""reprises.py : « Reprendre partout », tenu par la station, par profil (chantier fonctions-20261225).

Réunit « Reprendre » (séance commencée et pas finie), « La suite est prête » (épisode suivant d'une série) et la reprise de la une,
à partir du journal de visionnage (position, durée, fin), des marques de la page et de l'état « épisode suivant » de l'intelligence.
Marche box éteinte : rien n'est demandé à la box, et la box n'est jamais écrite. Les positions gardées par la télé viennent de sa sauvegarde locale
(vus_anciens.py). Règle : regle_reprise.py, la même que la page (pwa-verif-20261226).
Limite : une lecture faite sur le téléphone (VLC, Infuse) ne remonte aucune position : elle n'apparaît pas ici."""
import datetime, re

import fonctions_commun as F
import fiches
import regle_reprise
import vus_profils

GARDE_JOURS = 60


def _ep(s, e):
    return "S%d É%d" % (s, e)


MANQUES = {"sous-titres français absents (fichier externe)": "il manque les sous-titres français",
           "aucun épisode suivant dans la médiathèque": "pas encore chez toi"}


def _manques(l):
    return [MANQUES.get(str(z), str(z)) for z in l or []]


def _a_jour(ss):
    m = re.search(r"S(\d+)E(\d+) le (\d{4}-\d{2}-\d{2})", ss)
    if m:
        return "Tu es à jour. Prochain épisode (%s) le %s." % (_ep(int(m.group(1)), int(m.group(2))), F.date_fr(m.group(3)))
    if "absent" in ss:
        m2 = re.search(r"S(\d+)E(\d+)", ss)
        return "La suite (%s) est déjà diffusée mais pas encore chez toi." % (_ep(int(m2.group(1)), int(m2.group(2))) if m2 else "saison suivante")
    return "Tu es à jour de ce qui est chez toi."


def _quand_txt(d, auj):
    n = (auj - d).days
    return "aujourd'hui" if n == 0 else "hier" if n == 1 else ("il y a %d jours" % n if n < 7 else "le %s" % F.date_fr(d))


def _carte(info, genre, tmdb, titre, quand, auj):
    return {"cle": "%s-%d" % ("film" if genre == "movie" else "serie", tmdb), "genre": genre, "tmdb": tmdb, "titre": info["titre"] or titre,
            "affiche": info["affiche"], "quand": quand.isoformat(), "quand_txt": _quand_txt(quand, auj), "source": "tv", "enfants": info["enfants"]}


def _entamee(i, en, auj, se=None):
    """Carte « reprendre » d'après une position gardée (télé ou journal)."""
    ep, q = _ep(*se) if se else None, datetime.date.fromtimestamp(en["t"])
    i.update(type="reprendre", episode="S%02dE%02d" % se if se else None, position_s=en["pos"], duree_s=en["duree"], pct=en["pct"], reste_min=en["reste_min"],
             quand=q.isoformat(), quand_txt=_quand_txt(q, auj), pret=None, manques=[],
             ligne="%s · reste %s" % (ep, F.duree_txt(en["reste_min"])) if ep else "Reste %s" % F.duree_txt(en["reste_min"]),
             phrase="Tu t'es arrêté %s à %s%s." % (_quand_txt(q, auj), F.duree_txt(en["pos"] / 60) or "0 min", " de %s" % ep if ep else ""))
    return i


def _film_entame(D, pid, tmdb):
    k = "movie:%d" % tmdb
    vu = D.vus.etat(pid, k) == "vu"
    return regle_reprise.entame_compte(D.vus.entames.get((pid, k)), vu, vus_profils._preuve(D.vus, pid, k)[1] if vu else None)


def _accorder(D, pid, i):
    """coherence-20261225 (constats 1.3, 2.5), pwa-verif-20261226 (règle commune regle_reprise) : une ligne de série dit la même chose que
    vus/<profil>.json et porte la date de la dernière lecture réelle (celle du geste s'il n'y a que des marquages). None si rien n'est vu ni commencé."""
    t, V = i["tmdb"], D.vus
    p = vus_profils.prochain(D, pid, t)
    pre = "tv:%d:" % t
    vus = {tuple(int(n) for n in k.split(":")[2:]): k for k, v in V.par.get(pid, {}).items() if k.startswith(pre) and v == "vu"}
    vus = {se: k for se, k in vus.items() if se[0] > 0}
    if vus:
        i["dernier_vu"] = "S%02dE%02d" % max(vus)
        js = [j for j in (V.derniere_lecture(pid, k)[0] for k in vus.values()) if j] or [V.quand[(pid, k)] for k in vus.values() if (pid, k) in V.quand]
        if js:
            i["quand"], i["quand_txt"] = max(js).isoformat(), _quand_txt(max(js), D.auj)
    if p and p["etat"] == "reprendre":
        return _entamee(i, V.entames[(pid, "tv:%d:%d:%d" % (t, p["s"], p["e"]))], D.auj, (p["s"], p["e"]))
    if not vus:
        return None
    if t not in V.episodes:                      # série que Sonarr ne connaît pas : ce que dit l'intelligence, sinon rien à proposer
        return i if i.get("type") in ("suite", "a_jour") else None
    if p and p["etat"] == "chez_toi" and i.get("type") == "suite" and i["episode"] == "S%02dE%02d" % (p["s"], p["e"]):
        return i                                 # même épisode que l'intelligence : elle sait aussi s'il manque un sous-titre à part
    if p and p["etat"] == "chez_toi":
        ep, n = _ep(p["s"], p["e"]), p.get("non_vus")
        x = next((e for s, k, e in fiches.episodes_presents(D).get(t, []) if (s, k) == (p["s"], p["e"])), {})
        pret = bool(x.get("st_fr") or "fre" in (x.get("langues") or []))
        manque = "" if pret else " Il manque les sous-titres français."
        i.update(type="suite", episode="S%02dE%02d" % (p["s"], p["e"]), position_s=0, duree_s=None, pct=0, reste_min=None, pret=pret,
                 manques=[] if pret else ["il manque les sous-titres français"],
                 ligne="%s · %s" % (ep, "%d épisode%s non vu%s" % (n, "s" * (n > 1), "s" * (n > 1)) if n else "épisode suivant"),
                 phrase=p["libelle"] + "." + manque if n else ("La suite est prête : %s." % ep) if pret else "Épisode suivant %s : il manque les sous-titres français." % ep)
        if n:
            i["non_vus"] = n
        return i
    avant = vus_profils.non_vus_avant(D, pid, t)
    i.update(type="a_jour", episode=None, position_s=None, duree_s=None, pct=None, reste_min=None, ligne="Rien après" if avant else "À jour", pret=False, manques=[],
             phrase=regle_reprise.phrase_a_jour(p["libelle"] if p else "", avant))
    return i


def calculer(D, sagas_res=None):
    auj = D.auj
    suite = {(x.get("profil"), x.get("tmdb")): x for x in (D.suite.get("series") or [])}
    par_nom = {F.norm(x.get("titre")): int(x["tmdb"]) for x in D.series.values() if x.get("tmdb")}
    for x in D.vus.J:                      # séances d'épisode sans identifiant : rattachées par le nom de la série (Sonarr)
        if x.get("type") == "episode" and not x.get("tmdb_serie") and par_nom.get(F.norm(x.get("serie"))):
            x["tmdb_serie"] = par_nom[F.norm(x.get("serie"))]
    out = {}
    for p in D.profils:
        pid = p["id"]
        dernier = {}
        for x in D.vus.J:
            if x["qui"] != pid:
                continue
            if x.get("type") == "movie" and x.get("tmdb"):
                k = ("movie", int(x["tmdb"]))
            elif x.get("type") == "episode" and x.get("tmdb_serie"):
                k = ("tv", int(x["tmdb_serie"]))
            else:
                continue
            if not dernier.get(k) or (x.get("fin") or x["debut"]) >= (dernier[k].get("fin") or dernier[k]["debut"]):
                dernier[k] = x
        items = []
        for (genre, tmdb), x in dernier.items():
            quand = datetime.date.fromtimestamp(x.get("fin") or x["debut"])
            if (auj - quand).days > GARDE_JOURS:
                continue
            info = D.film(tmdb) if genre == "movie" else D.serie(tmdb)
            if p.get("enfant") and not info["enfants"]:
                continue
            base = _carte(info, genre, tmdb, x.get("serie") or x.get("titre"), quand, auj)
            if genre == "movie" and _film_entame(D, pid, tmdb):
                items.append(_entamee(base, D.vus.entames[(pid, "movie:%d" % tmdb)], auj))
                continue
            if genre == "movie":
                continue          # film fini : rien à reprendre (la note est proposée ailleurs)
            sx = suite.get((pid, tmdb)) or {}
            sv = sx.get("suivant") or {}
            vu_ep = "S%02dE%02d" % (x["s"], x["e"])
            if sx and sx.get("dernier_vu") and sx["dernier_vu"] > vu_ep:
                vu_ep = sx["dernier_vu"]
            if sv.get("episode"):
                m = re.match(r"S(\d+)E(\d+)", sv["episode"])
                ep = _ep(int(m.group(1)), int(m.group(2))) if m else sv["episode"]
                pret = bool(sv.get("pret"))
                manques = _manques(sv.get("manques"))
                base.update(type="suite", episode=sv["episode"], position_s=0, duree_s=None, pct=0, reste_min=None,
                            ligne="%s · épisode suivant" % ep, pret=pret, manques=manques,
                            phrase=("La suite est prête : %s." % ep) if pret else ("Épisode suivant %s : %s." % (ep, manques[0] if manques else "pas encore prêt")))
            else:
                phrase = _a_jour(sx.get("saison_suivante") or "")
                base.update(type="a_jour", episode=None, position_s=None, duree_s=None, pct=None, reste_min=None, ligne="À jour", pret=False,
                            manques=[], phrase=phrase)
            base["dernier_vu"] = vu_ep
            items.append(base)
        vus_ici = {i["tmdb"] for i in items if i["genre"] == "tv"}
        for (sp, tm), sx in suite.items():      # séries suivies d'après le relevé de la TV (avant le journal) : la suite seulement
            if sp != pid or tm in vus_ici:
                continue
            info = D.serie(tm)
            if p.get("enfant") and not info["enfants"]:
                continue
            sv = sx.get("suivant") or {}
            try:
                jj, mm = [int(v) for v in (sx.get("dernier_vu_le") or "").split("/")]
                q = datetime.date(auj.year if (mm, jj) <= (auj.month, auj.day) else auj.year - 1, mm, jj)
            except ValueError:
                q = auj - datetime.timedelta(days=GARDE_JOURS)
            if (auj - q).days > GARDE_JOURS:
                continue
            manques = _manques(sv.get("manques"))
            if not sv.get("episode"):
                items.append({"cle": "serie-%d" % tm, "genre": "tv", "tmdb": tm, "titre": info["titre"] or sx.get("titre"), "affiche": info["affiche"],
                              "quand": q.isoformat(), "quand_txt": _quand_txt(q, auj), "source": "tv", "enfants": info["enfants"], "type": "a_jour",
                              "episode": None, "position_s": None, "duree_s": None, "pct": None, "reste_min": None, "ligne": "À jour", "pret": False,
                              "manques": [], "dernier_vu": sx.get("dernier_vu"), "phrase": _a_jour(sx.get("saison_suivante") or "")})
                continue
            m = re.match(r"S(\d+)E(\d+)", sv["episode"])
            ep = _ep(int(m.group(1)), int(m.group(2))) if m else sv["episode"]
            items.append({"cle": "serie-%d" % tm, "genre": "tv", "tmdb": tm, "titre": info["titre"] or sx.get("titre"), "affiche": info["affiche"],
                          "quand": q.isoformat(), "quand_txt": _quand_txt(q, auj), "source": "tv", "enfants": info["enfants"], "type": "suite",
                          "episode": sv["episode"], "position_s": 0, "duree_s": None, "pct": 0, "reste_min": None,
                          "ligne": "%s · épisode suivant" % ep, "pret": bool(sv.get("pret")), "manques": manques, "dernier_vu": sx.get("dernier_vu"),
                          "phrase": ("La suite est prête : %s." % ep) if sv.get("pret") else ("Épisode suivant %s : %s." % (ep, manques[0] if manques else "pas encore prêt"))})
        ici = {(i["genre"], i["tmdb"]) for i in items}
        for (q, k), en in D.vus.entames.items():      # pwa-verif-20261226 : commencés d'après la télé seulement (sauvegarde de la box), sans séance au journal
            m = k.split(":")
            genre, tmdb = m[0], int(m[1])
            if q != pid or (genre, tmdb) in ici or not regle_reprise.PCT_MIN <= en["pct"] < regle_reprise.PCT_MAX or genre == "movie" and not _film_entame(D, pid, tmdb):
                continue
            info = (D.film if genre == "movie" else D.serie)(tmdb)
            if not info["titre"] or p.get("enfant") and not info["enfants"]:
                continue
            ici.add((genre, tmdb))
            i = _carte(info, genre, tmdb, "", datetime.date.fromtimestamp(en["t"]), auj)
            items.append(_entamee(i, en, auj) if genre == "movie" else dict(i, type=None))
        items = [i for i in (_accorder(D, pid, i) if i["genre"] == "tv" else i for i in items) if i]
        items = [i for i in items if (auj - F.jour(i["quand"])).days <= GARDE_JOURS]
        ordre = {"reprendre": 0, "suite": 1, "a_jour": 2}
        items.sort(key=lambda i: (ordre[i["type"]], [-ord(c) for c in i["quand"]]))
        out[pid] = items
    return {"genere": F.date_courte(auj), "maj": int(F.maintenant()),
            "regle": "La position la plus récente d'un titre gagne (journal ou télé) ; un titre déjà vu ne se reprend que si l'entame est plus récente que le « vu ». "
                     "La box n'est jamais écrite. Les lectures sur le téléphone ne remontent pas de position.",
            "forme": "profils{profil: [{cle, genre movie|tv, tmdb, titre, affiche, enfants, type reprendre|suite|a_jour, episode SxxEyy|null, "
                     "position_s, duree_s, pct, reste_min, ligne, phrase, pret bool|null, manques[], quand, quand_txt, source tv, dernier_vu?, non_vus?}]} ; "
                     "ordre : reprendre, puis suite, puis à jour ; le plus récent d'abord",
            "profils": out}
