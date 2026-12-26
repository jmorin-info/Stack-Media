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
try:   # pwa-suite-20261224 : délai de la corbeille (14 jours), lu à un seul endroit (corbeille.py)
    import corbeille
except ImportError:   # module chargé par son chemin (essais) : corbeille.py est à côté
    import importlib.util as _iu, os as _os
    _sp = _iu.spec_from_file_location("corbeille", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "corbeille.py"))
    corbeille = _iu.module_from_spec(_sp)
    _sp.loader.exec_module(corbeille)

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


# pwa-suite-20261224 : séances d'essai (« ZZ Essai enchaînement (test Claude) », fichiers d'essai de la box sous /var/media) hors du Bilan :
# elles étaient masquées à l'affichage mais comptées dans les totaux (heures, plus longue soirée, séries les plus regardées).
ESSAI = re.compile(r"^\s*ZZ\b|\(test\b|\[essai\]", re.I)


def essai(x):
    return any(ESSAI.search(str(x.get(k) or "")) for k in ("serie", "titre"))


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
                    if isinstance(x, dict) and x.get("debut") and "enfant" not in str(x.get("profil") or "").lower() and not essai(x):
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
    f_ = sys.modules.get("foyer")       # pwa-suite-20261224 : chaque séance de la TV va au profil actif de la TV à son début (avant tout choix : Parent)
    if f_:
        try:
            J = f_.attribuer_journal(J)
        except Exception as e:
            CTX["log"]("retro (profils) : %s" % type(e).__name__)
    f_ = sys.modules.get("foyer")
    vues = _communs(f_)
    if vues:                                   # contrat « vus » : le journal ne donne plus que les séances (temps), les comptes viennent de la donnée commune
        J = [x for x in J if x.get("origine") != "marquage" and x.get("reconstitue") is not True and x.get("type") in ("movie", "episode")]
    debut_mesure = min((x["debut"] for x in J if x.get("reconstitue") is not True), default=None)
    ev, deja = [], set()
    for x in J:
        t = datetime.datetime.fromtimestamp(x["debut"])
        d = t.date()
        q = x.get("q") or {}
        rec = x.get("reconstitue") is True       # lot Cohérence (1.1) : ligne écrite au réveil de la box d'après « vu » : elle dit QUOI, jamais COMBIEN de temps
        e = {"src": "reconstitue" if rec else "mesure", "date": d, "debut": x["debut"], "fin": x.get("fin") or x["debut"], "min": 0 if rec else (x.get("vu_s") or 0) / 60,
             "type": "movie" if x.get("type") == "movie" else "episode" if x.get("type") == "episode" else "autre", "termine": bool(x.get("termine")),
             "k4": str(q.get("res") or "").lower() in ("4k", "2160", "2160p"), "dv": "dolby" in str(q.get("hdr") or ""), "atmos": None}
        e["qui"] = x.get("qui") or "parent"
        if e["type"] == "movie":
            e["tmdb"] = x.get("tmdb")
            e["titre"] = (rad.get(x.get("tmdb")) or {}).get("title") or x.get("titre")
            mi = (((rad.get(x.get("tmdb")) or {}).get("movieFile") or {}).get("mediaInfo") or {})
            e["atmos"] = any("Atmos" in (a.get("codec") or "") for a in mi.get("audioStreams") or []) if mi else None
            deja.add(("movie", x.get("tmdb"), d.isoformat()))
        elif e["type"] == "episode":
            e["serie_tmdb"] = x.get("tmdb_serie") or (x.get("tmdb") if x.get("tmdb") in son else None)      # les séances du lecteur rangent parfois la série dans « tmdb »
            e["serie"] = x.get("serie") or (son.get(x.get("tmdb_serie")) or {}).get("title")      # titre Kodi (français)
            e["se"] = (x.get("s"), x.get("e"))
            deja.add(("ep", e["serie"], x.get("s"), x.get("e"), d.isoformat()))
        else:
            e["titre"] = x.get("titre")
        e["compte"] = not vues
        ev.append(e)
    if vues:
        ids = {k: x for V in vues.values() for k, x in V["series"].items() if isinstance(k, int)}
        noms = {str(x.get("titre") or "").lower(): k for k, x in ids.items()}
        for e, x in zip(ev, J):                # la série d'une séance : « tmdb_serie », sinon « tmdb » (anciennes lignes), sinon son nom
            if e["type"] == "episode" and not e.get("serie_tmdb"):
                e["serie_tmdb"] = x.get("tmdb") if x.get("tmdb") in ids else noms.get(str(e.get("serie") or "").lower())
        return ev + _evenements_vus(vues, rad, son), debut_mesure, rad, son, r
    for f in r.get("films") or []:
        d = jour(f.get("der"))
        if not d or not f.get("vu"):
            continue
        tm = int(f["tmdb"]) if str(f.get("tmdb") or "").isdigit() else None
        if ("movie", tm, d.isoformat()) in deja:
            continue
        deja.add(("movie", tm, d.isoformat()))        # lot Cohérence (1.5) : deux fichiers du même titre dans le relevé = une seule fois
        q = f.get("q") or {}
        ev.append({"src": "reconstitue", "qui": f_.proprietaire_defaut("movie", tm) if f_ else "parent", "date": d, "debut": None, "min": f.get("min") or 0, "type": "movie", "tmdb": tm,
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
        deja.add(("ep", nom, x.get("se"), x.get("ep"), d.isoformat()))
        q = x.get("q") or {}
        ev.append({"src": "reconstitue", "qui": f_.proprietaire_defaut("tv", tm) if f_ else "parent", "date": d, "debut": None, "min": x.get("min") or 0, "type": "episode", "serie_tmdb": tm, "serie": nom,
                   "se": (x.get("se"), x.get("ep")), "termine": True, "k4": q.get("k4"), "dv": q.get("dv"), "atmos": q.get("atmos")})
    return ev, debut_mesure, rad, son, r


def _communs(f_):
    """{profil: donnée commune « vu »} (vues.de) ; {} : fichiers de la station absents, ancien calcul."""
    V = sys.modules.get("vues")
    if not V:
        return {}
    try:
        ids = [p["id"] for p in f_.liste()] if f_ and hasattr(f_, "liste") else ["parent"]
        out = {p: V.de(p) for p in dict.fromkeys(["parent"] + ids) if p != "enfants"}
        return {k: v for k, v in out.items() if v} if out.get("parent") else {}
    except Exception as e:
        print("retro (vus) : %s" % type(e).__name__, flush=True)
        return {}


def _evenements_vus(vues, rad, son):
    """Un événement par titre vu : il compte pour un, sans durée (les minutes viennent des séances mesurées). « marque » : geste ou note, pas une séance."""
    out = []
    for qui, V in vues.items():
        def ev(x, **k):
            t = x.get("quand")
            if t:
                out.append(dict({"src": "vu", "compte": True, "marque": x.get("origine") in ("marque", "note"), "qui": qui, "date": datetime.date.fromtimestamp(t), "debut": None, "min": 0,
                                 "termine": True, "k4": None, "dv": None, "atmos": None}, **k))
        for t, f in V["films"].items():
            ev(f, type="movie", tmdb=t, titre=f.get("titre") or (rad.get(t) or {}).get("title"))
        for t, s in V["series"].items():
            for k, e in s["vus_ep"].items():
                ev(e, type="episode", serie_tmdb=t if isinstance(t, int) else None, serie=s.get("titre") or (son.get(t) or {}).get("title"), se=k)
    return out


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


def separer(ev):
    """-> (tele, marque), deux tests sur un événement COMPTÉ. Regardé à la télé : séance terminée suivie par la station, ou lecture relevée par la
    télé. Marqué vu : geste ou note, sans séance. Les deux ne sont jamais mélangés à l'écran (Bilan, « Ton visionnage »)."""
    cle = lambda e: (e.get("qui") or "parent", e["type"], e.get("tmdb") or e.get("titre")) if e["type"] == "movie" else (e.get("qui") or "parent", e["type"], e.get("serie_tmdb") or e.get("serie"), tuple(e.get("se") or ()))
    S = {cle(e) for e in ev if e["type"] != "autre" and not e.get("marque") and (e.get("compte", True) or e.get("termine"))}
    return (lambda e: bool(e.get("compte", True)) and cle(e) in S), (lambda e: bool(e.get("compte", True)) and cle(e) not in S)


def calcul(cle, qui=None):
    """qui : profil de données (Bilan du profil) ; None : vue « Foyer » (tout le monde). Le relevé Kodi (reconstitué) est à Parent."""
    ev, debut_mesure, rad, son, r = evenements()
    P = [e for e in ev if e["date"].strftime("%Y-%m" if len(cle) == 7 else "%Y") == cle and (qui is None or e.get("qui", "parent") == qui)]
    total = sum(e["min"] for e in P)
    mes = sum(e["min"] for e in P if e["src"] == "mesure")
    films, series, real, act, genres, sag = {}, {}, {}, {}, {}, {}
    cr = _lire(CREDITS, {})
    tele, marque = separer(ev)
    for e in P:
        if e["type"] == "movie" and e.get("tmdb"):
            f = films.setdefault(e["tmdb"], {"type": "movie", "tmdb": e["tmdb"], "titre": e.get("titre"), "fois": 0, "min": 0, "mf": 0, "tele": 0, "marques": 0})
            f["fois"] += 1 if e.get("compte", True) and (e["termine"] or e["src"] == "reconstitue") else 0
            f["tele"] += tele(e)
            f["marques"] += marque(e)
            f["mf"] += 1 if (e["termine"] and e["src"] == "mesure") else 0      # pwa-suite-20261224 : lectures complètes MESURÉES (film revu)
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
            s = series.setdefault(e.get("serie_tmdb") or e["serie"], {"type": "tv", "titre": e["serie"], "tmdb": e.get("serie_tmdb"), "episodes": 0, "min": 0, "tele": 0, "marques": 0})
            s["episodes"] += 1 if e.get("compte", True) else 0
            s["tele"] += tele(e)
            s["marques"] += marque(e)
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
        if not e["min"]:
            continue
        if e["src"] == "mesure":
            k = (datetime.datetime.fromtimestamp(e["debut"]) - datetime.timedelta(hours=6)).date()
        else:
            k = e["date"]
        s = soirs.setdefault(k, {"min": 0, "titres": [], "mesure": True, "debut": None, "fin": None})
        s["min"] += e["min"]
        s["mesure"] = s["mesure"] and e["src"] == "mesure"   # pwa-suite-20261224 (cohérence, constat 9) : « mesurée » seulement si tout l'est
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
                  if s["debut"] and s["mesure"] else ""}   # horaire seulement si toute la soirée est mesurée
    # séries terminées / abandonnées (relevé Kodi : épisodes vus / total, dernière lecture)
    aujourd = datetime.date.today()
    fin_p = lambda d: d and d.strftime("%Y-%m" if len(cle) == 7 else "%Y") == cle
    term, aband = [], []
    f_ = sys.modules.get("foyer")
    for s in r.get("series") or []:
        if qui is not None:   # pwa-suite-20261224 : relevé Kodi à Parent, sauf titre attribué à un autre profil par une règle
            tm_ = int(s["tmdb"]) if str(s.get("tmdb") or "").isdigit() else None
            if (f_.proprietaire_defaut("tv", tm_) if f_ else "parent") != qui:
                continue
        d = jour(s.get("der"))
        if not fin_p(d):
            continue
        tm = int(s["tmdb"]) if str(s.get("tmdb") or "").isdigit() else None
        t = son.get(tm) or {}
        nom = s.get("titre") or t.get("title")
        if s.get("total") and s.get("vus", 0) >= s["total"]:
            term.append({"type": "tv", "titre": nom, "tmdb": tm, "poster": poster(t), "episodes": s["total"], "statut": "série terminée" if t.get("status") == "ended" else "à jour"})
        elif 0 < s.get("vus", 0) < (s.get("total") or 0) and (aujourd - d).days >= 60:
            aband.append({"type": "tv", "titre": nom, "tmdb": tm, "poster": poster(t), "vus": s["vus"], "total": s["total"], "der": d.strftime("%d/%m/%Y")})
    V_ = _communs(f_).get(qui or "parent")
    if V_:                                     # même donnée que la fiche : « 29 sur 89 », et la suite dite telle quelle
        term, aband = [], []
        for tm, s in V_["series"].items():
            d = datetime.date.fromtimestamp(s["quand"]) if s.get("quand") else None
            t, p = son.get(tm) or {}, s.get("prochain") or {}
            if not fin_p(d):
                continue
            nom = s.get("titre") or t.get("title")
            if s.get("finie"):
                term.append({"type": "tv", "titre": nom, "tmdb": tm, "poster": poster(t), "episodes": s.get("vus_presents") or len(s["vus_ep"]),
                             "statut": "suite pas encore chez toi" if p.get("etat") == "pas_chez_toi" else "série terminée" if t.get("status") == "ended" else "à jour"})
            elif (aujourd - d).days >= 60:
                aband.append({"type": "tv", "titre": nom, "tmdb": tm, "poster": poster(t), "vus": s.get("vus_presents") or 0, "total": s.get("presents") or 0, "der": d.strftime("%d/%m/%Y")})
    top = lambda dct, n: [{"nom": k, "heures": round(v / 60, 1)} for k, v in sorted(dct.items(), key=lambda kv: -kv[1])[:n] if v > 0]
    # un essai de moins de 10 minutes sans épisode ni film terminé n'est pas « regardé » (« 0 épisode ») ; son temps reste dans le total
    vrai = lambda x: x["tele"] or x["marques"] or x["min"] >= 10
    ftop = sorted((f for f in films.values() if vrai(f)), key=lambda f: (-(f["tele"] or f["min"] >= 10), -f["fois"], -f["min"]))
    stop = sorted((s for s in series.values() if vrai(s)), key=lambda s: (-s["min"], -s["tele"], -s["episodes"]))
    for x, L in [(f, rad) for f in ftop] + [(s, son) for s in stop]:
        x["poster"] = poster(L.get(x["tmdb"]))
        x["duree"] = h_txt(x["min"]) if x["min"] >= 1 else ""
        x["heures"] = round(x.pop("min") / 60, 1)
    a_part = [dict(x) for x in ftop + stop if x["marques"]][:12]
    ftop, stop = ftop[:8], stop[:8]
    jours_actifs = len({e["date"] for e in P if not e.get("marque")})
    nb = lambda t, f: sum(1 for e in P if e["type"] == t and f(e))
    lib = ("%s %s" % (MOIS[int(cle[5:7])], cle[:4])) if len(cle) == 7 else "l'année " + cle
    return {"periode": cle, "libelle": lib, "type": "mois" if len(cle) == 7 else "annee", "heures": round(total / 60, 1), "duree": h_txt(total),
            "heures_mesurees": round(mes / 60, 1), "heures_reconstituees": round((total - mes) / 60, 1),
            "n_films": sum(1 for e in P if e["type"] == "movie" and e.get("compte", True)), "n_episodes": sum(1 for e in P if e["type"] == "episode" and e.get("compte", True)), "jours_actifs": jours_actifs,
            "tele": {"films": nb("movie", tele), "episodes": nb("episode", tele)}, "marques": {"films": nb("movie", marque), "episodes": nb("episode", marque), "titres": a_part},
            "films": ftop, "series": stop, "realisateurs": top(real, 5), "acteurs": top(act, 6),
            "genres": [{"nom": g, "pct": round(100 * m / tg)} for g, m in sorted(gfr.items(), key=lambda kv: -kv[1])[:6] if m > 0],
            "parts": {"k4": part("k4"), "dv": part("dv"), "atmos": part("atmos")},
            "sagas": sorted(sag.values(), key=lambda s: -len(s["titres"]))[:6], "series_terminees": term[:10], "series_abandonnees": aband[:10],
            # sans « type » : le récap montre cette affiche en grand, l'image locale de 342 points y serait floue
            "revus": [{"tmdb": f["tmdb"], "titre": f["titre"], "fois": f["mf"], "poster": poster(rad.get(f["tmdb"]))}
                      for f in sorted(films.values(), key=lambda f: -f["mf"]) if f["mf"] >= 2][:3],
            "soiree": soiree, "mesure_depuis": time.strftime("%d/%m/%Y à %H:%M", time.localtime(debut_mesure)) if debut_mesure else None,
            "releve": r.get("maj")}


def perso(qui, c):
    """pwa-suite-20261224 : ce qui est propre au profil dans le Bilan : ses notes et ses demandes (période c)."""
    out = {"notes": {"adore": 0, "aime": 0, "naime": 0}, "demandes": 0}
    N, f_ = sys.modules.get("notes"), sys.modules.get("foyer")
    ids = [p["id"] for p in f_.liste()] if (f_ and qui is None) else [qui or "parent"]
    for pid in ids:
        try:
            for n in (N.toutes(pid) if N else {}).values():
                e = int(n.get("etoiles") or 0)
                k = "adore" if e >= 5 else "aime" if e >= 4 else "naime" if 0 < e <= 2 else None
                if k:
                    out["notes"][k] += 1
        except Exception:
            pass
    if f_:
        try:
            with open(f_.chemin("demandes-par.jsonl"), encoding="utf-8") as fh:
                for l in fh:
                    try:
                        x = json.loads(l)
                    except ValueError:
                        continue
                    if (qui is None or x.get("profil") == qui) and time.strftime("%Y-%m" if len(c) == 7 else "%Y", time.localtime(x.get("t") or 0)) == c:
                        out["demandes"] += 1
        except OSError:
            pass
    return out


def retro(profil, cle=None, qui="?"):
    if profil == "enfants":
        return {"absent": True}
    f_ = sys.modules.get("foyer")
    if qui == "?":
        qui = f_.donnees(profil) if f_ else None
    def f():
        ev = evenements()[0]
        pers = periodes([e for e in ev if qui is None or e.get("qui", "parent") == qui])
        c = cle if cle and re.fullmatch(r"\d{4}(-\d{2})?", cle) else datetime.date.today().strftime("%Y-%m")
        d = calcul(c, qui)
        d["periodes"] = pers
        d["vue"] = "foyer" if qui is None else "profil"
        d["qui"] = qui
        d["qui_nom"] = ((f_.trouver(qui) or {}).get("nom") if (f_ and qui) else None) or ("Foyer" if qui is None else qui)
        d["perso"] = perso(qui, c)
        d["methode"] = "Le temps est celui vraiment passé devant la télé. Un titre marqué « vu » ou noté compte comme vu, sans temps."
        if d["heures_reconstituees"]:
            d["methode"] += " Avant ce suivi, la durée du titre est comptée une fois, à sa dernière lecture."
        return d
    k = "retro:%s:%s" % (cle or "", qui or "*foyer")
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
    for p in d.get("problemes") or []:   # pwa-suite-20261224 : libellé court et clair pour les sous-titres générés
        if isinstance(p, dict) and (p.get("genere") or "reconnaissance de la parole" in str(p.get("texte") or "")):
            p["texte"] = "Sous-titres en français généré seulement (pas encore de vrai sous-titre français)"
            p["proposition"] = "Rien à faire : la recherche d'un vrai sous-titre français continue toute seule"
    if isinstance(d.get("garde_fous"), str):   # audit E8 : la station remplace la nuit certaines versions de langue : ne pas dire le contraire
        d["garde_fous"] = d["garde_fous"].replace("Rien n'est supprimé ni remplacé automatiquement.",
                                                  "Rien n'est supprimé. Une version dans la mauvaise langue peut être remplacée la nuit ; l'ancienne va dans la corbeille (" + corbeille.phrase() + ").")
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
        h.envoyer(200, retro(profil, q.get("periode"), None if q.get("vue") == "foyer" else "?") if chemin == "/w/retro" else integrite(profil))   # pwa-suite-20261224 : vue=foyer
    except Exception as e:
        CTX["log"]("retro : %s" % type(e).__name__)
        h.envoyer(502, {"erreur": "rétrospective indisponible pour l'instant"})
    return True
