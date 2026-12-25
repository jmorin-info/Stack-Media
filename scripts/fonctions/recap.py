# -*- coding: utf-8 -*-
"""recap.py : « Ta semaine », récapitulatif des 7 derniers jours par profil (chantier fonctions-20261225, point 4). Aucun réseau.

Depuis le journal de la TV (séances attribuées au profil comme sur la page : champ « qui ») : temps passé devant des films et des
épisodes (secondes réellement vues), titres finis (séance terminée), série du moment (le plus d'épisodes vus), et ce qui est arrivé
(nouveau.json, 7 jours ; profil Enfants : titres adaptés seulement). Sans séance : état « calme » dit honnêtement (box en pause, etc.)."""
import datetime, os

import fonctions_commun as F

JOURS = 7


def calculer(D, nouveau_res=None):
    auj = D.auj
    debut_j = auj - datetime.timedelta(days=JOURS - 1)
    debut = int(datetime.datetime.combine(debut_j, datetime.time()).timestamp())
    fin = int(F.maintenant())
    sem = {"debut": debut, "fin": fin, "libelle": "du %s au %s" % (str(debut_j.day) + ("er" if debut_j.day == 1 else "") if debut_j.month == auj.month
                                                                   else F.date_fr(debut_j), F.date_fr(auj))}
    box = F.lire_json(os.path.join(F.DATA, "box-absente.json"), {}) or {}
    pause = box.get("depuis") if box.get("absente") else None
    arrives = [x for j in ((nouveau_res or {}).get("sept_jours") or {}).get("jours") or [] for x in j["titres"]]
    out = {}
    for p in D.profils:
        pid = p["id"]
        J = [x for x in D.vus.J if x.get("qui") == pid and debut <= x["debut"] <= fin and x.get("type") in ("movie", "episode")
             and x.get("origine") != "marquage"]                  # coherence-20261225 : marquer « vu » n'est pas regarder
        temps = sum(F.temps_mesure(x) for x in J) / 60.0
        finis, vus_cles, par_serie = [], set(), {}
        for x in sorted(J, key=lambda x: -x["debut"]):
            if x.get("type") == "episode":
                t = x.get("tmdb_serie") or x.get("tmdb")
                if not t:
                    continue
                t = int(t)
                ep = "S%02dE%02d" % (x.get("s") or 0, x.get("e") or 0)
                if x.get("termine") and D.vus.etat(pid, "tv:%d:%d:%d" % (t, x.get("s") or 0, x.get("e") or 0)) == "vu":
                    par_serie.setdefault(t, set()).add(ep)
                k = ("tv", t, ep)
                info = D.serie(t)
                titre = info["titre"] or x.get("serie")
            else:
                if not x.get("tmdb"):
                    continue
                t, ep = int(x["tmdb"]), None
                k = ("movie", t, None)
                info = D.film(t)
                titre = info["titre"] or x.get("titre")
            if not x.get("termine") or D.vus.etat(pid, "movie:%d" % t if k[0] == "movie" else "tv:%d:%d:%d" % (t, x.get("s") or 0, x.get("e") or 0)) != "vu" or k in vus_cles or (p.get("enfant") and not info["enfants"]):
                continue
            vus_cles.add(k)
            finis.append({"cle": "%s-%d" % ("film" if k[0] == "movie" else "serie", t), "genre": k[0], "tmdb": t, "titre": titre,
                          "episode": ep, "affiche": info["affiche"], "quand": int(x.get("fin") or x["debut"])})
        sdm = None
        if par_serie:
            t, eps = max(par_serie.items(), key=lambda kv: (len(kv[1]), kv[0]))
            sdm = {"tmdb": t, "cle": "serie-%d" % t, "titre": D.serie(t)["titre"], "episodes": len(eps), "affiche": D.serie(t)["affiche"]}
        arr = [{"cle": x["cle"], "quoi": x["quoi"], "phrase": x["phrase"], "titre": x["titre"], "affiche": x["affiche"], "quand": x["quand"]}
               for x in arrives if not p.get("enfant") or x.get("enfants")]
        calme = not J
        if calme:
            ph = "Semaine calme : rien regardé sur la TV ces 7 derniers jours"
            if pause and pause >= debut - 7 * 86400:
                ph += " (la box est en pause depuis le %s)" % F.date_fr(datetime.date.fromtimestamp(pause))
            na = sum(1 for x in arr if x["quoi"] != "montee")
            nm = len(arr) - na
            bouts = [x for x in ("%d titre%s arrivé%s" % (na, "s" if na > 1 else "", "s" if na > 1 else "") if na else "",
                                 "%d amélioré%s" % (nm, "s" if nm > 1 else "") if nm else "") if x]
            ph += (" ; chez toi, %s." % " et ".join(bouts)) if bouts else "."
        else:
            nf = sum(1 for x in finis if x["genre"] == "movie")
            ne = sum(1 for x in finis if x["genre"] == "tv")
            morceaux = [x for x in ("%d film%s" % (nf, "s" if nf > 1 else "") if nf else "", "%d épisode%s" % (ne, "s" if ne > 1 else "") if ne else "") if x]
            ph = "Cette semaine : %s devant la TV" % (F.duree_txt(temps) or "quelques minutes")
            ph += (", %s fini%s" % (" et ".join(morceaux), "s" if nf + ne > 1 else "")) if morceaux else ", rien fini"
            ph += (", surtout « %s »." % sdm["titre"]) if sdm and sdm["episodes"] >= 2 else "."
        out[pid] = {"semaine": {"debut": debut, "fin": fin}, "etat": "calme" if calme else "active", "phrase": ph,
                    "temps_vu_min": int(round(temps)), "seances": len(J), "titres_finis": finis[:30], "serie_du_moment": sdm, "arrive": arr[:30],
                    "nb_arrives": len(arr)}
    return {"genere": F.date_courte(auj), "maj": int(F.maintenant()), "semaine": sem,
            "box_en_pause_depuis": int(pause) if pause else None,
            "regle": "7 derniers jours glissants ; séances de la TV attribuées au profil comme sur la page ; temps = secondes réellement vues "
                     "(films et épisodes) ; un titre est fini quand la séance est terminée ; « arrivé » = nouveau.json (7 jours).",
            "forme": "semaine{debut, fin (epoch), libelle} ; profils{profil: {semaine{debut, fin}, etat active|calme, phrase, temps_vu_min, seances, "
                     "titres_finis[{cle, genre, tmdb, titre, episode SxxEyy|null, affiche, quand (epoch)}] (plus récent d'abord), "
                     "serie_du_moment{tmdb, cle, titre, episodes, affiche}|null, arrive[{cle, quoi, phrase, titre, affiche, quand}], nb_arrives}}",
            "profils": out}
