# -*- coding: utf-8 -*-
"""sorties_cal : calendrier des sorties (pwa-suite-20261224, demande expresse de jmorin du 25/12 ; maquette plan/maquettes-interface-20261225/calendrier.html).
Un seul endroit pour « ce qui arrive » : remplace « Bientôt », l'ancien calendrier et la séance de la semaine.

Lecture seule : /data/fonctions/calendrier.json et calendrier-pour-toi[-<profil>].ics (écrits par la station, chantier fonctions-20261225).
Aucune requête vers un indexeur, la box ou la TV. Fichier absent ou illisible : rien.
Routes :
  GET /w/sorties            -> {ok, titres{cle: …}, evenements{id: …}, vues{pour_toi, tout}, legende, genere} pour le profil de la page
                               (Enfants : vues tout_enfants et pour_toi_enfants, titres `enfants: true` seulement ; « raisons » du seul profil) ;
  GET /w/sorties/agenda.ics -> agenda du profil (text/calendar), à ajouter au calendrier du téléphone ;
  GET /w/sorties/suivis.ics -> flux « Mes suivis » (moonlight-suivis-20261228) ;
  les deux .ics : ?qui=<profil> (D1, 28/12) quand la requête n'a pas d'en-tête X-Profil (abonnement webcal, lien « Télécharger »)."""
import json, os, re, sys, threading, time, urllib.parse

DOSSIER = os.environ.get("FONCTIONS_DOSSIER", "/data/fonctions")


def _aff(t):
    """Lot Accueil (26/12) : affiche LOCALE (185 px) quand la station l'a, sinon l'adresse d'origine en https, sinon rien."""
    try:
        import images_loc
        loc = images_loc.affiche("tv" if t.get("genre") == "tv" else "movie", t.get("tmdb"), grande=False)
        if loc:
            return loc
    except Exception:
        pass
    u = t.get("affiche")
    return u if isinstance(u, str) and u.startswith("https://") else ""
CTX = {}
_MEMO = {}
_VERROU = threading.Lock()


def init(ctx):
    CTX.update(ctx or {})


def _lire(nom):
    p = os.path.join(DOSSIER, nom)
    try:
        m = os.stat(p).st_mtime
    except OSError:
        return None
    with _VERROU:
        c = _MEMO.get(p)
        if c and c[0] == m:
            return c[1]
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = None
    with _VERROU:
        _MEMO[p] = (m, d)
    return d


def _t(x):
    return x if isinstance(x, str) else ""


def _d(x):
    return x if isinstance(x, dict) else {}


def _l(x):
    return x if isinstance(x, list) else []


def _date(x):
    return x if isinstance(x, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", x) else ""


MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
NUM = re.compile(r"\s*S0*(\d{1,4})E0*(\d{1,4})\b")
SAISON = re.compile(r"\s*Saison (\d{1,4}), début")


def _le(date, auj):
    a, m, j = (int(x) for x in date.split("-"))
    return "le %s %s%s" % ("1er" if j == 1 else j, MOIS[m - 1], "" if date[:4] == auj[:4] else " %d" % a)


def episode(ev, t, auj):
    """[pur] Épisode d'un événement de série -> {"s", "e", "fin", "etat"} ou {}. L'état est celui de CET épisode (saisons.episodes[].chez_toi du
    calendrier) : la station ne donne que l'état de la série entière, qui disait « Chez toi » pour un épisode pas encore diffusé."""
    if t.get("genre") != "tv":
        return {}
    li, date = _t(ev.get("libelle")), _date(ev.get("date"))
    m, d = NUM.match(li), SAISON.match(li)
    if not m and not d:
        return {}
    s, e = int((m or d).group(1)), int(m.group(2)) if m else 0
    S = _d(_d(t.get("saisons")).get(str(s)))
    L = [x for x in _l(S.get("episodes")) if isinstance(x, dict) and isinstance(x.get("e"), int) and not isinstance(x.get("e"), bool)]
    if not e:                                  # « Saison 1, début » : le premier épisode de ce jour-là, sinon le premier
        e = min((x["e"] for x in L if x.get("date") == date), default=1)
    x = next((x for x in L if x["e"] == e), None)
    code = _t(_d(t.get("etat")).get("code"))
    if x is not None and x.get("chez_toi") is True or x is None and date <= auj and code == "chez_toi":
        et = {"code": "chez_toi", "libelle": "Chez toi"}
    elif date > auj:
        et = {"code": "a_venir", "libelle": "À venir " + _le(date, auj)}
    elif date == auj:
        et = {"code": "a_venir", "libelle": "Aujourd'hui"}
    else:
        et = {"code": "diffuse", "libelle": "Diffusé"}
    return {"s": s, "e": e, "fin": ev.get("type") == "fin_saison", "etat": dict(et, detail="")}


def pour_profil(d, profil, enfant, auj=None, fel=None):
    """[pure] calendrier complet -> ce que la page de ce profil reçoit. Lecture TOLÉRANTE (lot 2, 25/12) : un titre, un événement, une
    section ou un jour d'un autre type est sauté ; un champ absent ou d'un autre type devient une valeur neutre ; jamais d'exception.
    fel (lot E, 30/12) : {tmdb: date du disque|""} (sorties.fel_table) ; un film au catalogue reçoit « fel » (phrase) et, date connue, une
    ligne « Vrai FEL (disque) » dans ses dates. Information seulement, aucune action ; jamais pour Enfants."""
    if not isinstance(d, dict) or not isinstance(d.get("titres"), dict) or not isinstance(d.get("vues"), dict):
        return {"ok": False, "message": "Calendrier pas encore prêt."}
    V = d["vues"]
    auj = auj or time.strftime("%Y-%m-%d")
    toi = _d(V.get("pour_toi_enfants" if enfant else "pour_toi_%s" % profil))
    tout = _d(V.get("tout_enfants" if enfant else "tout"))
    titres = {}
    for k, t in d["titres"].items():
        if not isinstance(k, str) or not isinstance(t, dict) or not _t(t.get("titre")):
            continue
        if enfant and t.get("enfants") is not True:
            continue
        e = _d(t.get("etat"))
        x = {"genre": "tv" if t.get("genre") == "tv" else "movie", "tmdb": t.get("tmdb") if isinstance(t.get("tmdb"), int) else 0,
             "titre": _t(t.get("titre")), "annee": t.get("annee") if isinstance(t.get("annee"), int) else None,
             "affiche": _aff(t),
             "genres": [g for g in _l(t.get("genres")) if isinstance(g, str)],
             "duree_min": t.get("duree_min") if isinstance(t.get("duree_min"), int) else None,
             "etat": {"code": _t(e.get("code")), "libelle": _t(e.get("libelle")), "detail": _t(e.get("detail"))},
             "dates": [{"libelle": _t(y.get("libelle")), "date": _date(y.get("date")), "sens": _t(y.get("sens"))}
                       for y in _l(t.get("dates")) if isinstance(y, dict) and _t(y.get("libelle"))],
             "prenable": {"date": _date(_d(t.get("prenable")).get("date")), "phrase": _t(_d(t.get("prenable")).get("phrase"))}}
        # ia-autour-20261225 (dates) : date estimée (epochs en NOMBRE seulement, tout autre type devient None) et « repoussé au … »
        v, rp = _d(t.get("video")), _d(t.get("repousse"))
        n = lambda z: z if isinstance(z, int) and not isinstance(z, bool) else None
        x["video"] = {"t": n(v.get("t")), "t_min": n(v.get("t_min")), "t_max": n(v.get("t_max")), "estimee": v.get("estimee") is True,
                      "confiance": _t(v.get("confiance")), "phrase": _t(v.get("phrase")), "explication": _t(v.get("explication"))}
        x["repousse"] = ({"sens": "avance" if rp.get("sens") == "avance" else "repousse", "libelle": _t(rp.get("libelle")), "detail": _t(rp.get("detail"))}
                         if _t(rp.get("libelle")) else None)
        fd = (fel or {}).get(str(x["tmdb"])) if x["genre"] == "movie" and x["tmdb"] and not enfant else None
        if isinstance(fd, str):                  # lot E (30/12) : vrai FEL, information seulement
            S_ = sys.modules.get("sorties")
            x["fel"] = S_.fel_ligne(fd) if S_ else "Existe en vrai FEL"
            if _date(fd):
                x["dates"].append({"libelle": "Vrai FEL (disque)", "date": _date(fd), "sens": ""})
        pt = _d(t.get("pour_toi")).get(profil)   # « où ça en est pour toi » (phrase de la station, 25/12)
        if isinstance(pt, str) and pt:
            x["pour_toi"] = pt
        r = _d(t.get("raisons")).get(profil)
        if isinstance(r, str) and r:
            x["raison"] = r
        a = _d(t.get("actions"))
        x["actions"] = {"demander": a.get("demander") is True and not enfant, "deja_demande": a.get("deja_demande") is True,
                        "prevenir": a.get("prevenir_video") is True and not enfant, "prevenu": profil in _l(a.get("prevenir_deja")),
                        "ma_liste": bool(_d(a.get("ma_liste")).get(profil))}
        titres[k] = x
    ev = {}
    for e in _l(d.get("evenements")):
        if isinstance(e, dict) and e.get("cle") in titres and _date(e.get("date")) and isinstance(e.get("id"), (int, str)):
            ev[str(e["id"])] = {"id": e["id"], "cle": e["cle"], "date": e["date"], "libelle": _t(e.get("libelle")), "phrase": _t(e.get("phrase")),
                                "estime": e.get("estime") is True, **episode(e, d["titres"][e["cle"]], auj)}

    def filtre(v):
        S = []
        for s in _l(v.get("sections")):
            if not isinstance(s, dict):
                continue
            J = []
            for j in _l(s.get("jours")):
                if not isinstance(j, dict):
                    continue
                ids = [str(i) for i in _l(j.get("evenements")) if isinstance(i, (int, str)) and str(i) in ev]
                if ids:
                    J.append({"date": _date(j.get("date")), "libelle": _t(j.get("libelle")), "evenements": ids})
            if J:
                S.append({"id": _t(s.get("id")), "libelle": _t(s.get("libelle")) or "Plus tard", "nb": sum(len(j["evenements"]) for j in J), "jours": J})
        n7, n30 = v.get("nb_cette_semaine"), v.get("nb_ce_mois")
        return {"nb": sum(s["nb"] for s in S), "sections": S, "nb_cette_semaine": n7 if isinstance(n7, int) else None,
                "nb_ce_mois": n30 if isinstance(n30, int) else None}

    return {"ok": True, "titres": titres, "evenements": ev, "vues": {"pour_toi": filtre(toi), "tout": filtre(tout)}, "enfant": bool(enfant),
            "legende": _t(d.get("legende_prenable")), "genere": _t(d.get("genere")), "maj": d.get("maj") if isinstance(d.get("maj"), int) else None}


def nouveau(d, enfant, limite=40):
    """[pure] nouveau.json -> « Nouveau chez toi » (7 derniers jours) : les arrivées d'abord (films, saisons, épisodes), les montées de
    qualité à part (regroupées, dépliables). Lecture tolérante ; Enfants : titres marqués enfants seulement."""
    s = _d(_d(d).get("sept_jours"))
    arr, mon = [], []
    for j in _l(s.get("jours")):
        for x in _l(_d(j).get("titres")):
            if not isinstance(x, dict) or not _t(x.get("titre")) or not isinstance(x.get("tmdb"), int):
                continue
            if enfant and x.get("enfants") is not True:
                continue
            y = {"genre": "tv" if x.get("genre") == "tv" else "movie", "tmdb": x["tmdb"], "titre": x["titre"],
                 "affiche": _aff(x), "phrase": _t(x.get("phrase")),
                 "quoi": _t(x.get("quoi")), "quand": x.get("quand") if isinstance(x.get("quand"), (int, float)) else 0}
            (mon if y["quoi"] == "montee" else arr).append(y)
    arr.sort(key=lambda y: -y["quand"])
    mon.sort(key=lambda y: -y["quand"])
    return {"arrives": arr[:limite], "nb_arrives": len(arr), "montees": mon[:limite * 3], "nb_montees": len(mon)}


def ics(profil, enfant, suivis=False):
    """Agenda du profil : le fichier de la station (aucune raison ni prénom dedans) ; Enfants : rien.
    suivis : le flux « Mes suivis » (calendrier-suivis*.ics), seulement les titres que le profil suit, avec alarme la veille à 10 h
    (moonlight-suivis-20261228 ; repris de Moonlight 4.0.0 (Skolven), plugin.video.moonlight/resources/lib/lum/web.py, calendar(), l. 107-121)."""
    if enfant:
        return None
    base = "calendrier-suivis" if suivis else "calendrier-pour-toi"
    for nom in ("%s-%s.ics" % (base, profil), base + ".ics") if profil != "parent" else (base + ".ics",):
        if not re.fullmatch(r"calendrier-(pour-toi|suivis)(-[a-z0-9_-]{1,32})?\.ics", nom):
            continue
        p = os.path.join(DOSSIER, nom)
        if os.path.isfile(p):
            if nom == base + ".ics" and profil != "parent":
                return None   # l'agenda du titulaire n'est jamais donné à un autre profil
            with open(p, "rb") as f:
                return f.read()
    return None


def route(h, meth, chemin):
    if chemin not in ("/w/sorties", "/w/sorties/agenda.ics", "/w/sorties/suivis.ics") or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    f_ = sys.modules.get("foyer")
    profil = (f_.qui() if f_ else None) or "parent"
    if chemin.endswith(".ics") and f_ and not f_.qui():
        # contre-examen-20261228 : l'agenda du téléphone (webcal) et le lien « Télécharger » partent SANS l'en-tête X-Profil :
        # sans ce paramètre, un autre adulte du foyer recevait l'agenda (ou les suivis) de Parent. ?qui= n'est lu qu'en l'absence
        # d'en-tête, et seulement pour un profil connu ; un profil enfant reste refusé plus bas (404).
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(getattr(h, "path", "") or "").query).get("qui", [""])[0]
        if q and q != profil and f_.connu(q):
            profil = q
    try:
        enfant = h.profil_impose() == "enfants" or profil == "enfants" or bool(f_ and f_.enfant(profil))
    except Exception:
        enfant = True   # dans le doute : la vue la plus restreinte
    if chemin.endswith(".ics"):
        b = ics(profil, enfant, chemin.endswith("/suivis.ics"))
        if b is None:
            h.envoyer(404, {"ok": False, "message": "Pas d'agenda pour ce profil."})
        else:
            h.envoyer(200, b, "text/calendar")   # le serveur ajoute « ; charset=utf-8 »
        return True
    try:
        S_ = sys.modules.get("sorties")
        r = pour_profil(_lire("calendrier.json"), profil, enfant, fel=S_.fel_table() if S_ and hasattr(S_, "fel_table") and not enfant else None)
        try:
            r["nouveau"] = nouveau(_lire("nouveau.json"), enfant)
        except Exception:
            r["nouveau"] = {"arrives": [], "nb_arrives": 0, "montees": [], "nb_montees": 0}
        h.envoyer(200, r)
    except Exception as e:
        h.envoyer(200, {"ok": False, "message": "Calendrier illisible pour l'instant (%s)." % type(e).__name__})
    return True
