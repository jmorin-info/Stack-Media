# -*- coding: utf-8 -*-
"""retro : rétrospective façon « Wrapped » et « Santé des fichiers » de l'onglet Bilan (19/12/2026, chantier collections-20261219).
Module de media-demandes (stdlib seule), chargé par serveur.py. LECTURE SEULE : aucune requête vers la box, aucune écriture.

Sources (toutes déjà sur la station) :
  - MESURÉ : journal de visionnage data/visionnage/journal-AAAA.jsonl (scripts/journal-visionnage.py, une lecture JSON-RPC par minute au
    plus, depuis le 19/12/2026) : chaque séance avec son heure, le temps réellement vu, les reprises et revisionnages ;
  - RECONSTITUÉ : relevé Kodi de nuit data/biblio-releve.json (biblio.py) : seulement la DERNIÈRE lecture de chaque titre (date sans
    heure ; une reprise ou un revisionnage ne compte qu'une fois ; durée = durée du titre) ; utilisé pour ce qui précède le journal et
    pour ce que le journal n'a pas vu (box injoignable) ;
  - Radarr/Sonarr (cache de dispo.titres_arr) : genres, sagas, statut des séries, qualité ; distribution : data/collections/credits.json.
Profil Enfants : rien (comme le reste de l'onglet Bilan) ; les séances jouées dans un profil Kodi « enfant… » ne comptent pas pour Parent.

Routes (identifiants web) : GET /w/retro?profil=&periode=AAAA|AAAA-MM ; GET /w/integrite?profil= (rapport du contrôle d'intégrité de nuit,
data/integrite/rapport.json, écrit par scripts/integrite-biblio.py) ; GET /retro.js."""
import datetime, json, os, re, sys, threading, time, urllib.parse

E = os.environ
CTX = {}
DATA = os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db"))
RELEVE = os.path.join(DATA, "biblio-releve.json")
VISIONNAGE = os.path.join(DATA, "visionnage")
CREDITS = os.path.join(DATA, "collections", "credits.json")
INTEGRITE = os.path.join(DATA, "integrite", "rapport.json")
APP = os.path.dirname(os.path.abspath(__file__))
MOIS = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
_MEMO, _V = {}, threading.Lock()


def init(ctx):
    CTX.update(ctx)


def _lire(p, defaut):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError):
        return defaut


def journal():
    out = []
    try:
        noms = sorted(n for n in os.listdir(VISIONNAGE) if n.startswith("journal-") and n.endswith(".jsonl"))
    except OSError:
        return out
    for n in noms:
        try:
            with open(os.path.join(VISIONNAGE, n), encoding="utf-8") as f:
                for l in f:
                    try:
                        x = json.loads(l)
                    except ValueError:
                        continue
                    if isinstance(x, dict) and x.get("debut") and "enfant" not in str(x.get("profil") or "").lower():
                        out.append(x)
        except OSError:
            pass
    return out


def jour(s):
    try:
        return datetime.date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


def h_txt(minutes):
    h, m = divmod(int(round(minutes)), 60)
    return ("%d h %02d" % (h, m)) if h else "%d min" % m


def date_txt(d):
    return "%s %d %s %d" % (JOURS[d.weekday()], d.day, MOIS[d.month], d.year)


# ---------------------------------------------------------------- événements (mesurés + reconstitués), sans doublon
def evenements():
    dispo = CTX["dispo"]
    rad = {t.get("tmdbId"): t for t in dispo.titres_arr("movie")}
    son = {t.get("tmdbId"): t for t in dispo.titres_arr("tv")}
    r = _lire(RELEVE, {})
    series_k = {s.get("id"): s for s in r.get("series") or []}
    J = journal()
    debut_mesure = min((x["debut"] for x in J), default=None)
    ev, deja = [], set()
    for x in J:
        t = datetime.datetime.fromtimestamp(x["debut"])
        d = t.date()
        q = x.get("q") or {}
        e = {"src": "mesure", "date": d, "debut": x["debut"], "fin": x.get("fin") or x["debut"], "min": (x.get("vu_s") or 0) / 60,
             "type": "movie" if x.get("type") == "movie" else "episode" if x.get("type") == "episode" else "autre", "termine": bool(x.get("termine")),
             "k4": str(q.get("res") or "").lower() in ("4k", "2160", "2160p"), "dv": "dolby" in str(q.get("hdr") or ""), "atmos": None}
        if e["type"] == "movie":
            e["tmdb"] = x.get("tmdb")
            e["titre"] = (rad.get(x.get("tmdb")) or {}).get("title") or x.get("titre")
            mi = (((rad.get(x.get("tmdb")) or {}).get("movieFile") or {}).get("mediaInfo") or {})
            e["atmos"] = any("Atmos" in (a.get("codec") or "") for a in mi.get("audioStreams") or []) if mi else None
            deja.add(("movie", x.get("tmdb"), d.isoformat()))
        elif e["type"] == "episode":
            e["serie_tmdb"] = x.get("tmdb_serie")
            e["serie"] = x.get("serie") or (son.get(x.get("tmdb_serie")) or {}).get("title")      # titre Kodi (français)
            e["se"] = (x.get("s"), x.get("e"))
            deja.add(("ep", e["serie"], x.get("s"), x.get("e"), d.isoformat()))
        else:
            e["titre"] = x.get("titre")
        ev.append(e)
    for f in r.get("films") or []:
        d = jour(f.get("der"))
        if not d or not f.get("vu"):
            continue
        tm = int(f["tmdb"]) if str(f.get("tmdb") or "").isdigit() else None
        if ("movie", tm, d.isoformat()) in deja:
            continue
        q = f.get("q") or {}
        ev.append({"src": "reconstitue", "date": d, "debut": None, "min": f.get("min") or 0, "type": "movie", "tmdb": tm,
                   "titre": (rad.get(tm) or {}).get("title") or f.get("titre"), "termine": True, "k4": q.get("k4"), "dv": q.get("dv"), "atmos": q.get("atmos")})
    for x in r.get("episodes") or []:
        d = jour(x.get("der"))
        if not d or not x.get("vu"):
            continue
        s = series_k.get(x.get("s")) or {}
        tm = int(s["tmdb"]) if str(s.get("tmdb") or "").isdigit() else None
        nom = s.get("titre") or (son.get(tm) or {}).get("title")      # titre Kodi (français)
        if ("ep", nom, x.get("se"), x.get("ep"), d.isoformat()) in deja:
            continue
        q = x.get("q") or {}
        ev.append({"src": "reconstitue", "date": d, "debut": None, "min": x.get("min") or 0, "type": "episode", "serie_tmdb": tm, "serie": nom,
                   "se": (x.get("se"), x.get("ep")), "termine": True, "k4": q.get("k4"), "dv": q.get("dv"), "atmos": q.get("atmos")})
    return ev, debut_mesure, rad, son, r


def periodes(ev):
    m, a = {}, {}
    for e in ev:
        k = e["date"].strftime("%Y-%m")
        m[k] = m.get(k, 0) + e["min"]
        a[str(e["date"].year)] = a.get(str(e["date"].year), 0) + e["min"]
    lib = lambda k: ("%s %s" % (MOIS[int(k[5:7])], k[:4])) if len(k) == 7 else "Année " + k
    return [{"cle": k, "libelle": lib(k), "heures": round(v / 60, 1)} for k, v in sorted(m.items(), reverse=True)] + \
           [{"cle": k, "libelle": lib(k), "heures": round(v / 60, 1)} for k, v in sorted(a.items(), reverse=True)]


def poster(t):
    try:
        return sys.modules["portail"]._affiche_arr(t) if t else ""
    except Exception:
        return ""


def calcul(cle):
    ev, debut_mesure, rad, son, r = evenements()
    P = [e for e in ev if e["date"].strftime("%Y-%m" if len(cle) == 7 else "%Y") == cle]
    total = sum(e["min"] for e in P)
    mes = sum(e["min"] for e in P if e["src"] == "mesure")
    films, series, real, act, genres, sag = {}, {}, {}, {}, {}, {}
    cr = _lire(CREDITS, {})
    for e in P:
        if e["type"] == "movie" and e.get("tmdb"):
            f = films.setdefault(e["tmdb"], {"tmdb": e["tmdb"], "titre": e.get("titre"), "fois": 0, "min": 0})
            f["fois"] += 1 if (e["termine"] or e["src"] == "reconstitue") else 0
            f["min"] += e["min"]
            t = rad.get(e["tmdb"]) or {}
            c = cr.get(str(e["tmdb"])) or {}
            for n in c.get("r") or []:
                real[n] = real.get(n, 0) + e["min"]
            for n in (c.get("a") or [])[:4]:
                act[n] = act.get(n, 0) + e["min"]
            for g in t.get("genres") or []:
                genres[g] = genres.get(g, 0) + e["min"]
            col = t.get("collection") or {}
            if col.get("title"):
                s = sag.setdefault(col["title"], {"nom": re.sub(r"\s*(Collection|Saga)$", "", col["title"]).strip(), "titres": []})
                if t.get("title") not in s["titres"]:
                    s["titres"].append(t.get("title"))
        elif e["type"] == "episode" and e.get("serie"):
            s = series.setdefault(e["serie"], {"titre": e["serie"], "tmdb": e.get("serie_tmdb"), "episodes": 0, "min": 0})
            s["episodes"] += 1
            s["min"] += e["min"]
            for g in (son.get(e.get("serie_tmdb")) or {}).get("genres") or []:
                genres[g] = genres.get(g, 0) + e["min"]
    g_ = sys.modules.get("gouts")
    gfr = {}
    for g, m in genres.items():
        for n in (g_.genres_canon([g]) if g_ and hasattr(g_, "genres_canon") else [g]):
            gfr[n] = gfr.get(n, 0) + m
    tg = sum(gfr.values()) or 1
    # parts image/son : sur les minutes dont la qualité est connue
    def part(k):
        conn = [e for e in P if e.get(k) is not None]
        m = sum(e["min"] for e in conn)
        return round(100 * sum(e["min"] for e in conn if e.get(k)) / m) if m else None
    # plus longue soirée (de 06:00 à 06:00) : séances mesurées à l'heure près ; reconstitué : par date
    soirs = {}
    for e in P:
        if e["src"] == "mesure":
            k = (datetime.datetime.fromtimestamp(e["debut"]) - datetime.timedelta(hours=6)).date()
        else:
            k = e["date"]
        s = soirs.setdefault(k, {"min": 0, "titres": [], "mesure": False, "debut": None, "fin": None})
        s["min"] += e["min"]
        s["mesure"] = s["mesure"] or e["src"] == "mesure"
        nom = e.get("titre") if e["type"] != "episode" else "%s S%02dE%02d" % (e.get("serie"), e["se"][0] or 0, e["se"][1] or 0)
        if nom and nom not in s["titres"]:
            s["titres"].append(nom)
        if e.get("debut"):
            s["debut"] = min(s["debut"] or e["debut"], e["debut"])
            s["fin"] = max(s["fin"] or 0, e.get("fin") or e["debut"])
    soiree = None
    if soirs:
        k, s = max(soirs.items(), key=lambda kv: kv[1]["min"])
        soiree = {"date": k.isoformat(), "date_txt": date_txt(k), "duree": h_txt(s["min"]), "min": round(s["min"]), "titres": s["titres"][:8],
                  "mesure": s["mesure"], "horaire": ("de %s à %s" % (time.strftime("%H:%M", time.localtime(s["debut"])), time.strftime("%H:%M", time.localtime(s["fin"]))))
                  if s["debut"] else ""}
    # séries terminées / abandonnées (relevé Kodi : épisodes vus / total, dernière lecture)
    aujourd = datetime.date.today()
    fin_p = lambda d: d and d.strftime("%Y-%m" if len(cle) == 7 else "%Y") == cle
    term, aband = [], []
    for s in r.get("series") or []:
        d = jour(s.get("der"))
        if not fin_p(d):
            continue
        tm = int(s["tmdb"]) if str(s.get("tmdb") or "").isdigit() else None
        t = son.get(tm) or {}
        nom = s.get("titre") or t.get("title")
        if s.get("total") and s.get("vus", 0) >= s["total"]:
            term.append({"titre": nom, "tmdb": tm, "poster": poster(t), "episodes": s["total"], "statut": "série terminée" if t.get("status") == "ended" else "à jour"})
        elif 0 < s.get("vus", 0) < (s.get("total") or 0) and (aujourd - d).days >= 60:
            aband.append({"titre": nom, "tmdb": tm, "poster": poster(t), "vus": s["vus"], "total": s["total"], "der": d.strftime("%d/%m/%Y")})
    top = lambda dct, n: [{"nom": k, "heures": round(v / 60, 1)} for k, v in sorted(dct.items(), key=lambda kv: -kv[1])[:n] if v > 0]
    ftop = sorted(films.values(), key=lambda f: (-f["fois"], -f["min"]))[:8]
    for f in ftop:
        f["poster"] = poster(rad.get(f["tmdb"]))
        f["heures"] = round(f.pop("min") / 60, 1)
    stop = sorted(series.values(), key=lambda s: -s["min"])[:8]
    for s in stop:
        s["poster"] = poster(son.get(s["tmdb"]))
        s["heures"] = round(s.pop("min") / 60, 1)
    jours_actifs = len({e["date"] for e in P})
    lib = ("%s %s" % (MOIS[int(cle[5:7])], cle[:4])) if len(cle) == 7 else "l'année " + cle
    return {"periode": cle, "libelle": lib, "type": "mois" if len(cle) == 7 else "annee", "heures": round(total / 60, 1), "duree": h_txt(total),
            "heures_mesurees": round(mes / 60, 1), "heures_reconstituees": round((total - mes) / 60, 1),
            "n_films": sum(1 for e in P if e["type"] == "movie"), "n_episodes": sum(1 for e in P if e["type"] == "episode"), "jours_actifs": jours_actifs,
            "films": ftop, "series": stop, "realisateurs": top(real, 5), "acteurs": top(act, 6),
            "genres": [{"nom": g, "pct": round(100 * m / tg)} for g, m in sorted(gfr.items(), key=lambda kv: -kv[1])[:6]],
            "parts": {"k4": part("k4"), "dv": part("dv"), "atmos": part("atmos")},
            "sagas": sorted(sag.values(), key=lambda s: -len(s["titres"]))[:6], "series_terminees": term[:10], "series_abandonnees": aband[:10],
            "soiree": soiree, "mesure_depuis": time.strftime("%d/%m/%Y à %H:%M", time.localtime(debut_mesure)) if debut_mesure else None,
            "releve": r.get("maj")}


def retro(profil, cle=None):
    if profil == "enfants":
        return {"absent": True}
    def f():
        ev = evenements()[0]
        pers = periodes(ev)
        c = cle if cle and re.fullmatch(r"\d{4}(-\d{2})?", cle) else datetime.date.today().strftime("%Y-%m")
        d = calcul(c)
        d["periodes"] = pers
        d["methode"] = ("Mesuré : séances notées par la station chaque minute pendant la lecture (heure, temps réellement vu, reprises, "
                        "revisionnages). Reconstitué : dernière lecture de chaque titre d'après Kodi (date sans heure, une reprise ou un "
                        "revisionnage ne compte qu'une fois, durée = durée du titre).")
        return d
    k = "retro:%s" % (cle or "")
    with _V:
        c = _MEMO.get(k)
        if c and time.time() - c[0] < 120:
            return c[1]
    v = f()
    with _V:
        _MEMO[k] = (time.time(), v)
        if len(_MEMO) > 50:
            _MEMO.clear()
    return v


def integrite(profil):
    if profil == "enfants":
        return {"absent": True}
    d = _lire(INTEGRITE, {})
    if not d:
        return {"pret": False, "message": "Premier contrôle des fichiers la nuit prochaine (01:15, faible priorité)."}
    return d


def route(h, methode, chemin):
    if methode != "GET":
        return False
    if chemin == "/retro.js":
        with open(os.path.join(APP, "retro.js"), "rb") as f:
            h.envoyer(200, f.read(), "text/javascript")
        return True
    if chemin not in ("/w/retro", "/w/integrite"):
        return False
    if not h.exiger_web():
        return True
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}
    profil = "enfants" if q.get("profil") == "enfants" else "parent"
    pe = q.get("periode")
    if pe and not re.fullmatch(r"\d{4}(-(0[1-9]|1[0-2]))?", pe):      # revue-pm M-9 : « 2026-13 » levait IndexError (MOIS[13])
        h.envoyer(400, {"erreur": "période invalide (AAAA ou AAAA-MM, mois 01 à 12)"})
        return True
    try:
        h.envoyer(200, retro(profil, q.get("periode")) if chemin == "/w/retro" else integrite(profil))
    except Exception as e:
        CTX["log"]("retro : %s" % type(e).__name__)
        h.envoyer(502, {"erreur": "rétrospective indisponible pour l'instant"})
    return True
