#!/usr/bin/python3 -I
# -*- coding: utf-8 -*-
"""resume-hebdo.py : résumé de la semaine de la pile média (22/12/2026, minuterie media-resume-hebdo, dimanche 18:30).

Envoie UNE notification ntfy (catégorie « ajout », sans émoji, bouton « Ouvrir » vers la PWA) et écrit la page lisible
plan/resumes/AAAA-Sxx.md (semaine ISO). Lecture seule partout : aucune écriture dans Radarr, Sonarr, Bazarr, ni sur la box (aucune requête vers elle).

Sources (clés d'API lues par lib_commun.env, jamais affichées) :
  Radarr / Sonarr : historique des 7 derniers jours (imports, suppressions pour mise à niveau, échecs), calendrier, séries suivies
  Bazarr          : historique des sous-titres (téléchargés / mis à niveau / resynchronisés)
  Station         : séance (library/seance/seance.json), espace disque (pool, Trident), SSD (historique.csv), sauvegardes (/var/lib),
                    échecs d'unités media-* (journal systemd), temps de visionnage (config/demandes/data/visionnage/journal-AAAA.jsonl,
                    écrit par media-journal-visionnage : lu sur disque, sans interroger la box).
Une section illisible devient « indisponible » : le résumé part quand même.

usage : python3 -I resume-hebdo.py --simuler            affiche la notification et la page, n'écrit ni n'envoie rien
        python3 -I resume-hebdo.py --envoyer            écrit plan/resumes/AAAA-Sxx.md et envoie la notification
        python3 -I resume-hebdo.py --envoyer --essai    idem, titre « [essai] » (premier envoi de contrôle)
Retour arrière : supprimer la minuterie (systemctl disable --now media-resume-hebdo.timer) et les pages plan/resumes/."""
import csv, datetime, glob, json, os, re, shutil, subprocess, sys, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = lc.RACINE
DOSSIER_PAGES = PILE + "/plan/resumes"
MAINTENANT = datetime.datetime.now().astimezone()
DEBUT = MAINTENANT - datetime.timedelta(days=7)
JOURS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def jour_fr(d):
    return "%s %d %s" % (JOURS[d.weekday()], d.day, MOIS[d.month - 1])


def pluriel(n, un, plusieurs=None):
    return "%d %s" % (n, un if n < 2 else (plusieurs or un + "s"))


def duree_h(s):
    s = int(s)
    return "%d h %02d" % (s // 3600, s % 3600 // 60) if s >= 3600 else "%d min" % (s // 60)


def taille(o):
    for u, d in (("To", 1 << 40), ("Go", 1 << 30), ("Mo", 1 << 20)):
        if o >= d:
            return ("%.1f %s" % (o / d, u)).replace(".", ",")
    return "%d o" % o


def utc(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone()


def api(port, chemin, cle, entete="X-Api-Key", timeout=90):
    r = urllib.request.Request("http://127.0.0.1:%d%s" % (port, chemin), headers={entete: lc.env(cle)})
    return json.loads(urllib.request.urlopen(r, timeout=timeout).read())


def section(f):
    """Appelle f() ; en cas d'erreur renvoie (None, message sans secret)."""
    try:
        return f(), None
    except Exception as e:
        return None, "indisponible (%s)" % type(e).__name__


# ------------------------------------------------------------------ Radarr / Sonarr
def depuis():
    return DEBUT.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def qualite(x):
    return (x.get("quality") or {}).get("quality", {}).get("name", "?")


def films():
    h = api(7878, "/api/v3/history/since?date=%s&includeMovie=true" % depuis(), "RADARR_API_KEY")
    maj = {x["movieId"]: x for x in h if x["eventType"] == "movieFileDeleted" and (x.get("data") or {}).get("reason") == "Upgrade"}
    nouveaux, meilleurs, vus = [], [], set()
    for x in sorted((y for y in h if y["eventType"] == "downloadFolderImported"), key=lambda y: y["date"]):
        mid = x["movieId"]
        if mid in vus:
            continue
        vus.add(mid)
        m = x.get("movie") or {}
        titre = "%s (%s)" % (m.get("title", "?"), m.get("year", "?"))
        if mid in maj:
            meilleurs.append((titre, qualite(maj[mid]), qualite(x)))
        else:
            nouveaux.append((titre, qualite(x)))
    echecs = sum(1 for x in h if x["eventType"] == "downloadFailed")
    return {"nouveaux": nouveaux, "meilleurs": meilleurs, "echecs": echecs}


def episodes():
    h = api(8989, "/api/v3/history/since?date=%s&includeSeries=true&includeEpisode=true" % depuis(), "SONARR_API_KEY")
    maj = {x["episodeId"]: x for x in h if x["eventType"] == "episodeFileDeleted" and (x.get("data") or {}).get("reason") == "Upgrade"}
    nouveaux, meilleurs, vus = {}, {}, set()
    for x in sorted((y for y in h if y["eventType"] == "downloadFolderImported"), key=lambda y: y["date"]):
        eid = x["episodeId"]
        if eid in vus:
            continue
        vus.add(eid)
        s = (x.get("series") or {}).get("title", "?")
        if eid in maj:
            d = meilleurs.setdefault(s, {"n": 0, "trans": {}})
            d["n"] += 1
            t = (qualite(maj[eid]), qualite(x))
            d["trans"][t] = d["trans"].get(t, 0) + 1
        else:
            e = x.get("episode") or {}
            d = nouveaux.setdefault(s, {"n": 0, "dernier": None})
            d["n"] += 1
            d["dernier"] = "S%02dE%02d" % (e.get("seasonNumber", 0), e.get("episodeNumber", 0))
    echecs = sum(1 for x in h if x["eventType"] == "downloadFailed")
    return {"nouveaux": nouveaux, "meilleurs": meilleurs, "echecs": echecs}


def suivi_series():
    """Séries continues suivies avec des fichiers : prochain épisode attendu (calendrier de Sonarr, 150 jours)."""
    d0 = datetime.date.today()
    cal = api(8989, "/api/v3/calendar?start=%s&end=%s&includeSeries=true&unmonitored=false" % (d0, d0 + datetime.timedelta(days=150)), "SONARR_API_KEY")
    series = {s["id"]: s for s in api(8989, "/api/v3/series", "SONARR_API_KEY")}
    prochain = {}
    for c in sorted(cal, key=lambda c: c.get("airDateUtc") or "9"):
        s = series.get(c["seriesId"])
        if not s or not s.get("monitored") or s.get("status") != "continuing" or not (s.get("statistics") or {}).get("episodeFileCount"):
            continue
        if c["seriesId"] not in prochain and c.get("airDateUtc"):
            prochain[c["seriesId"]] = (s["title"], c["seasonNumber"], c["episodeNumber"], utc(c["airDateUtc"]), c.get("hasFile"))
    return sorted(prochain.values(), key=lambda t: t[3]), cal


def a_venir():
    """Sorties de la semaine suivante : épisodes (Sonarr) et films (Radarr : cinéma, numérique, physique)."""
    d0 = datetime.date.today()
    d1 = d0 + datetime.timedelta(days=7)
    eps = []
    for c in sorted(api(8989, "/api/v3/calendar?start=%s&end=%s&includeSeries=true&unmonitored=false" % (d0, d1), "SONARR_API_KEY"), key=lambda c: c.get("airDateUtc") or ""):
        if c.get("airDateUtc"):
            eps.append(((c.get("series") or {}).get("title", "?"), c["seasonNumber"], c["episodeNumber"], utc(c["airDateUtc"])))
    fl = []
    for c in api(7878, "/api/v3/calendar?start=%s&end=%s&unmonitored=false" % (d0, d1), "RADARR_API_KEY"):
        fl.append((c.get("title", "?"), c.get("year", ""), c.get("digitalRelease") or c.get("physicalRelease") or c.get("inCinemas") or ""))
    return eps, fl


# ------------------------------------------------------------------ Bazarr
def soustitres():
    """Historique Bazarr des 7 jours : action 1 = téléchargé, 2 = envoi manuel, 3 = mis à niveau, 5 = resynchronisé."""
    cpt = {"films": {"trouves": 0, "maj": 0, "sync": 0}, "episodes": {"trouves": 0, "maj": 0, "sync": 0}}
    series = {}
    for genre, chemin in (("films", "/api/movies/history"), ("episodes", "/api/episodes/history")):
        debut = 0
        while debut < 6000:
            page = api(6767, "%s?start=%d&length=300" % (chemin, debut), "BAZARR_API_KEY", "X-API-KEY").get("data") or []
            if not page:
                break
            stop = False
            for x in page:
                try:
                    t = datetime.datetime.strptime(x["parsed_timestamp"], "%m/%d/%y %H:%M:%S").astimezone()
                except Exception:
                    continue
                if t < DEBUT:
                    stop = True
                    continue
                a = x.get("action")
                langue = ((x.get("language") or {}).get("code2") or "").lower()
                if a in (1, 2):
                    cpt[genre]["trouves"] += 1
                    if genre == "episodes":
                        series[x.get("seriesTitle", "?")] = series.get(x.get("seriesTitle", "?"), 0) + 1
                elif a == 3:
                    cpt[genre]["maj"] += 1
                elif a == 5:
                    cpt[genre]["sync"] += 1
            if stop or len(page) < 300:
                break
            debut += 300
    cpt["series"] = sorted(series.items(), key=lambda kv: -kv[1])[:4]
    return cpt


# ------------------------------------------------------------------ station
def seance():
    d = json.load(open("/srv/media/library/seance/seance.json", encoding="utf-8"))
    return {"semaine": d.get("semaine"), "genere": d.get("genere_le", "")[:10], "titres": [i.get("titre", "?") for i in d.get("items", [])]}


def espace():
    out = {}
    for nom, chemin in (("Pool (bibliothèque)", "/srv/media/library"), ("Trident", "/srv/media/trident")):
        u = shutil.disk_usage(chemin)
        out[nom] = (u.free, u.total, round(100 * u.free / u.total))
    return out


def sante():
    s = {}
    # échecs d'unités media-* (journal systemd en RAM : couvre depuis le dernier démarrage)
    try:
        j = subprocess.run(["journalctl", "--since", "-7d", "-p", "warning", "--no-pager", "-o", "cat", "_PID=1"], capture_output=True, text=True, timeout=60).stdout
        unites = {}
        for l in j.splitlines():
            m = re.match(r"(media-[\w@.\-]+?)\.service: Failed with result", l)
            if m:
                unites[m.group(1)] = unites.get(m.group(1), 0) + 1
        s["echecs_unites"] = unites
    except Exception:
        s["echecs_unites"] = None
    try:
        actifs = subprocess.run(["systemctl", "--failed", "--no-legend", "--plain", "media-*"], capture_output=True, text=True, timeout=30).stdout.split()
        s["en_echec_maintenant"] = [u for u in actifs if u.startswith("media-") and u.endswith(".service")]
    except Exception:
        s["en_echec_maintenant"] = None
    # SSD : dernière ligne par disque de l'historique hebdomadaire
    try:
        derniers = {}
        for l in csv.DictReader(open("/var/lib/media-ssd-usure/historique.csv", encoding="utf-8")):
            derniers[l["dev"]] = l
        s["ssd"] = [(os.path.basename(k), v["pct_utilise"], v["temp_c"], v["date"], v.get("critique", "0")) for k, v in sorted(derniers.items())]
    except Exception:
        s["ssd"] = None
    # sauvegardes
    sv = {}
    try:
        t = open("/var/lib/prive-sauvegarde/derniere-reussite").read().strip()
        sv["privée chiffrée"] = time.time() - int(t)
    except Exception:
        pass
    try:
        a = sorted(glob.glob("/var/lib/media-sauvegardes/media-config-*.tar.zst"))
        if a:
            sv["configurations"] = time.time() - os.path.getmtime(a[-1])
    except Exception:
        pass
    try:
        for l in open("/var/lib/media-bilan/box-sauvegarde.etat"):
            if l.startswith("derniere_reussite="):
                sv["box (archive déjà faite)"] = time.time() - int(l.split("=", 1)[1])
    except Exception:
        pass
    s["sauvegardes"] = sv
    return s


def visionnage():
    """Temps réellement vu sur 7 jours d'après le journal de la station (aucune requête vers la box)."""
    fichiers = sorted(glob.glob(PILE + "/config/demandes/data/visionnage/journal-*.jsonl"))
    if not fichiers:
        return None
    t0 = DEBUT.timestamp()
    total, nb, premier, titres = 0, 0, None, {}
    for f in fichiers[-2:]:
        for l in open(f, encoding="utf-8"):
            try:
                x = json.loads(l)
            except Exception:
                continue
            premier = min(premier, x["debut"]) if premier else x["debut"]
            if x.get("type") in ("autre",) or x["debut"] < t0:
                continue
            total += int(x.get("vu_s") or 0)
            nb += 1
            nom = x.get("serie") or x.get("titre") or "?"
            titres[nom] = titres.get(nom, 0) + int(x.get("vu_s") or 0)
    return {"secondes": total, "seances": nb, "depuis": datetime.datetime.fromtimestamp(premier).astimezone() if premier else None,
            "haut": sorted(titres.items(), key=lambda kv: -kv[1])[:3]}


# ------------------------------------------------------------------ composition
def trans_courante(d):
    t = max(d["trans"].items(), key=lambda kv: kv[1])[0]
    return "%s -> %s" % t if t[0] != t[1] else "%s, meilleure source" % t[0]


def composer():
    sem = MAINTENANT.isocalendar()
    etiquette = "%d-S%02d" % (sem[0], sem[1])
    R = {}
    for nom, f in (("films", films), ("eps", episodes), ("suivi", suivi_series), ("venir", a_venir), ("st", soustitres),
                   ("seance", seance), ("espace", espace), ("sante", sante), ("vision", visionnage)):
        R[nom], R[nom + "_err"] = section(f)
    L = ["# Résumé de la semaine %s" % etiquette, "",
         "Du %s au %s (7 jours glissants, généré le %s à %s)." % (jour_fr(DEBUT), jour_fr(MAINTENANT), jour_fr(MAINTENANT), MAINTENANT.strftime("%H:%M")), ""]
    N = []   # lignes de la notification

    # ajouts
    L.append("## Ajouts")
    nf, ne = (R["films"] or {}).get("nouveaux"), (R["eps"] or {}).get("nouveaux")
    if R["films"] is None or R["eps"] is None:
        L.append("- Films / épisodes : " + (R["films_err"] or R["eps_err"]))
        N.append("Ajouts : indisponible")
    else:
        nep = sum(d["n"] for d in ne.values())
        L.append("- **Films** : %s" % pluriel(len(nf), "nouveau film", "nouveaux films"))
        for t, q in nf[:12]:
            L.append("  - %s, %s" % (t, q))
        if len(nf) > 12:
            L.append("  - … et %d autres" % (len(nf) - 12))
        L.append("- **Épisodes** : %s dans %s" % (pluriel(nep, "nouvel épisode", "nouveaux épisodes"), pluriel(len(ne), "série")))
        for s, d in sorted(ne.items(), key=lambda kv: -kv[1]["n"])[:10]:
            L.append("  - %s : %s (dernier %s)" % (s, pluriel(d["n"], "épisode"), d["dernier"]))
        N.append("Ajouts : %s, %s" % (pluriel(len(nf), "film"), pluriel(nep, "épisode")))
    L.append("")

    # meilleures versions
    L.append("## Meilleures versions obtenues")
    if R["films"] is None or R["eps"] is None:
        L.append("- " + (R["films_err"] or R["eps_err"]))
    else:
        mf, me = R["films"]["meilleurs"], R["eps"]["meilleurs"]
        nme = sum(d["n"] for d in me.values())
        L.append("- **Films** : %s remplacé(s) par une meilleure version" % len(mf))
        for t, a, b in mf[:10]:
            L.append("  - %s : %s" % (t, ("%s -> %s" % (a, b)) if a != b else a + ", meilleure source"))
        L.append("- **Épisodes** : %s dans %s" % (pluriel(nme, "épisode"), pluriel(len(me), "série")))
        for s, d in sorted(me.items(), key=lambda kv: -kv[1]["n"])[:8]:
            L.append("  - %s : %s (%s)" % (s, pluriel(d["n"], "épisode"), trans_courante(d)))
        N.append("Meilleures versions : %s, %s" % (pluriel(len(mf), "film"), pluriel(nme, "épisode")))
    L.append("")

    # sous-titres
    L.append("## Sous-titres")
    st = R["st"]
    if st is None:
        L.append("- " + R["st_err"])
    else:
        tf, te = st["films"]["trouves"], st["episodes"]["trouves"]
        L.append("- **Trouvés** (Bazarr) : %d pour des films, %d pour des épisodes" % (tf, te))
        L.append("- Mis à niveau : %d ; resynchronisés : %d" % (st["films"]["maj"] + st["episodes"]["maj"], st["films"]["sync"] + st["episodes"]["sync"]))
        if st["series"]:
            L.append("- Séries les mieux servies : " + ", ".join("%s (%d)" % kv for kv in st["series"]))
        N.append("Sous-titres : %d trouvés, %d resynchronisés" % (tf + te, st["films"]["sync"] + st["episodes"]["sync"]))
    L.append("")

    # séries en cours
    L.append("## Séries en cours : prochain épisode attendu")
    if R["suivi"] is None:
        L.append("- " + R["suivi_err"])
    else:
        prochain = R["suivi"][0]
        for titre, s, e, quand, deja in prochain[:12]:
            L.append("- %s : S%02dE%02d, %s%s" % (titre, s, e, jour_fr(quand), " (déjà téléchargé)" if deja else ""))
        if not prochain:
            L.append("- aucune série suivie avec un épisode annoncé")
        elif len(prochain) > 12:
            L.append("- … et %d autres séries" % (len(prochain) - 12))
        if prochain:
            t, s, e, quand, _ = prochain[0]
            N.append("Prochain épisode : %s S%02dE%02d, %s" % (t, s, e, jour_fr(quand)))
    L.append("")

    # semaine suivante
    L.append("## Sorties attendues la semaine prochaine")
    if R["venir"] is None:
        L.append("- " + R["venir_err"])
    else:
        eps, fl = R["venir"]
        for t, s, e, quand in eps:
            L.append("- Épisode : %s S%02dE%02d, %s" % (t, s, e, jour_fr(quand)))
        for t, a, d in fl:
            L.append("- Film : %s (%s) %s" % (t, a, ("sortie " + d[:10]) if d else ""))
        if not eps and not fl:
            L.append("- rien d'annoncé dans le calendrier")
        N.append("Semaine prochaine : %s, %s" % (pluriel(len(eps), "épisode"), pluriel(len(fl), "film")))
    L.append("")

    # séance
    L.append("## Séance de la semaine")
    if R["seance"] is None:
        L.append("- " + R["seance_err"])
    else:
        s = R["seance"]
        L.append("- Séance %s (composée le %s) : %s" % (s["semaine"], s["genere"], ", ".join(s["titres"]) or "vide"))
        N.append("Séance : %s" % pluriel(len(s["titres"]), "bande-annonce", "bandes-annonces"))
    L.append("")

    # visionnage
    L.append("## Temps de visionnage")
    v = R["vision"]
    if v is None:
        L.append("- non disponible (aucun journal de visionnage sur la station : rien n'est interrogé sur la box)" if not R["vision_err"] else "- " + R["vision_err"])
    else:
        part = ""
        if v["depuis"] and v["depuis"] > DEBUT:
            part = " (journal commencé le %s : semaine incomplète)" % jour_fr(v["depuis"])
        L.append("- %s en %s%s" % (duree_h(v["secondes"]), pluriel(v["seances"], "séance"), part))
        if v["haut"]:
            L.append("- Les plus regardés : " + ", ".join("%s (%s)" % (t, duree_h(s)) for t, s in v["haut"]))
        N.append("Visionnage : %s" % duree_h(v["secondes"]))
    L.append("")

    # espace
    L.append("## Espace disque")
    if R["espace"] is None:
        L.append("- " + R["espace_err"])
    else:
        for nom, (libre, total, pct) in R["espace"].items():
            L.append("- %s : %s libres sur %s (%d %%)%s" % (nom, taille(libre), taille(total), pct, "  **espace faible**" if pct < 10 else ""))
        e = R["espace"]
        N.append("Espace libre : pool %s, Trident %s (%d %%)" % (taille(e["Pool (bibliothèque)"][0]), taille(e["Trident"][0]), e["Trident"][2]))
    L.append("")

    # santé
    L.append("## Santé")
    S = R["sante"]
    problemes = 0
    if S is None:
        L.append("- " + R["sante_err"])
    else:
        eu = S.get("echecs_unites")
        if eu is None:
            L.append("- Échecs de tâches : journal illisible")
        else:
            n = sum(eu.values())
            problemes += len(S.get("en_echec_maintenant") or [])
            L.append("- Échecs de tâches media-* : %d depuis le dernier démarrage de la station (journal en mémoire)%s" % (n, " (" + ", ".join("%s %d" % (k[6:], c) for k, c in sorted(eu.items(), key=lambda kv: -kv[1])[:6]) + ")" if eu else ""))
            L.append("- Encore en échec maintenant : %s" % (", ".join(S["en_echec_maintenant"]) if S.get("en_echec_maintenant") else "aucune"))
        df = (R["films"] or {}).get("echecs", 0) + (R["eps"] or {}).get("echecs", 0)
        L.append("- Téléchargements échoués (Radarr + Sonarr) : %d" % df)
        if S.get("ssd"):
            for d, pct, temp, date, crit in S["ssd"]:
                L.append("- SSD %s : %s %% d'usure, %s °C (relevé du %s)%s" % (d, pct, temp, date, "  **critique**" if crit not in ("0", "") else ""))
                if crit not in ("0", ""):
                    problemes += 1
        if S.get("sauvegardes"):
            L.append("- Sauvegardes : " + " ; ".join("%s il y a %s" % (k, duree_h(v) if v < 172800 else "%d j" % (v // 86400)) for k, v in S["sauvegardes"].items()))
        eu = S.get("echecs_unites") or {}
        N.append("Santé : %s, SSD %s" % ("%s, aucune en cours" % pluriel(sum(eu.values()), "échec de tâche", "échecs de tâches") if eu and not S.get("en_echec_maintenant") else
                                         ("rien à signaler" if not eu else "%d tâche(s) encore en échec" % len(S["en_echec_maintenant"])),
                                         "/".join("%s %%" % x[1] for x in (S.get("ssd") or [])) or "n.d."))
    L.append("")
    L.append("---")
    L.append("Page générée par `scripts/resume-hebdo.py` (minuterie `media-resume-hebdo`, dimanche 18:30). Lecture seule sur Radarr, Sonarr, Bazarr ; aucune requête vers la box.")
    return etiquette, "\n".join(L) + "\n", "\n".join(N)


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ("--simuler", "--envoyer"):
        sys.exit("usage : --simuler | --envoyer [--essai]")
    essai = "--essai" in a
    etiquette, page, corps = composer()
    semaine = etiquette.split("-S")[1]
    titre = "%sRésumé de la semaine %s" % ("[essai] " if essai else "", semaine)
    if essai:
        page = page.replace("# Résumé de la semaine", "# [essai] Résumé de la semaine", 1)
    if a[0] == "--simuler":
        print("=== NOTIFICATION (catégorie ajout, bouton Ouvrir -> %s/) ===\n%s\n%s\n\n=== PAGE plan/resumes/%s.md ===\n%s" % (lc.PWA_PUBLIC, titre, corps, etiquette, page))
        return 0
    os.makedirs(DOSSIER_PAGES, exist_ok=True)
    chemin = "%s/%s.md" % (DOSSIER_PAGES, etiquette)
    tmp = chemin + ".tmp"
    open(tmp, "w", encoding="utf-8").write(page)
    os.replace(tmp, chemin)
    lc.journal("page écrite : %s" % chemin)
    ok = lc.ntfy(titre, corps, categorie="ajout", ouvrir=lc.PWA_PUBLIC + "/", regrouper=False)
    lc.journal("notification %s" % ("envoyée" if ok else "NON envoyée"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
