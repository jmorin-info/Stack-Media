"""pwa-suite-20261224 : « À la une » multiple et automatique (demande de jmorin du 24/12 : « plusieurs propositions à la une, plus dynamique »).

GET /w/une        (page, auth web)  -> {"items": [...], "creneau": "...", "calcule": epoch}
GET /api/une      (box, jeton)      -> même sélection, profil de la TV (prépare l'accueil de la TV ; rien n'est envoyé à la box)

Sélection de 5 à 7 propositions par profil de données (adultes ; profil Enfants : seulement des titres adaptés), à partir de ce que
la page connaît déjà (aucune nouvelle source externe, aucune requête lente : uniquement des caches) :
  reprise        /w/reprendre du profil (séances de la TV attribuées, marques)          bouton « Reprendre » (TV)
  episode        nouvel épisode arrivé d'une série que le profil regarde                 bouton « Lire » (TV)
  arrivee        demande de CE profil tout juste arrivée (48 h)                          bouton « Lire » (TV)
  nouveaute      arrivée récente de la médiathèque (7 jours)                             bouton « Lire » (TV)
  liste          titre de Ma liste pas encore vu, présent dans la médiathèque            bouton « Lire » (TV)
  gout           suggestion « Pour toi » (notes J'adore, genres regardés), demandable    bouton « Demander »
  saison         titre de saison (Noël en décembre, Halloween fin octobre)              bouton selon l'état
  seance         titre de la séance de la semaine (bandes-annonces du mercredi)          bouton « Détails »
  affiche        à l'affiche ou attendu prochainement (Pour toi : au cinéma / bientôt)   bouton « Détails »
Règles : jamais un titre noté « Je n'aime pas », jamais deux fois la même saga, pas de titre déjà vu sauf en reprise, priorité à ce qui se lit
tout de suite. Dynamique : l'ordre dépend du moment (soir : films ; matin et journée : épisodes ; week-end : films aussi en journée) et
tourne d'un créneau de 4 h à l'autre (graine = profil + jour + créneau) : stable pendant le créneau, jamais aléatoire au rechargement.
Cache par (profil, filtre, créneau) ; recalcul au plus toutes les 10 min si une arrivée change la donne (empreinte des sources).
"""
import datetime, hashlib, re, sys, threading, time

_C = {}
_V = threading.Lock()
N_MAX, N_MIN = 7, 5
NOEL = re.compile(r"no[eë]l|christmas|xmas|grinch|f[eê]tes de fin d|r[ée]veillon|santa|home alone|maman, j'ai rat[ée]|love actually|"
                  r"p[oô]le express|polar express|\bklaus\b|^elf$|gremlins|nativity", re.I)
HALLOWEEN = re.compile(r"halloween|citrouille|sorci[eè]re|fant[oô]me", re.I)


def arrive_txt(t, maintenant):
    """Jour d'arrivée par jour CALENDAIRE (pwa-suite-20261224, lot Notifications : « aujourd'hui » contredisait « Hier » du rayon « Nouveau chez toi »)."""
    if t <= 0:
        return "Arrivé récemment"
    a, b = time.localtime(t), time.localtime(maintenant)
    n = round((time.mktime((b.tm_year, b.tm_mon, b.tm_mday, 12, 0, 0, 0, 0, -1)) - time.mktime((a.tm_year, a.tm_mon, a.tm_mday, 12, 0, 0, 0, 0, -1))) / 86400)
    if n <= 0:
        return "Arrivé cette nuit" if a.tm_hour < 7 else "Arrivé aujourd'hui"
    return "Arrivé hier" if n == 1 else "Arrivé il y a %d jours" % n if n < 7 else "Arrivé récemment"


def mod(n):
    return sys.modules.get(n)


# ---------------------------------------------------------------- moment de la journée [pur]
def creneau(maintenant=None):
    """-> (moment, week_end, cle) ; moment : matin (6-12 h), journee (12-18 h), soir (18-24 h), nuit (0-6 h). Créneaux de 4 h pour la graine."""
    t = time.localtime(maintenant if maintenant is not None else time.time())
    h = t.tm_hour
    moment = "nuit" if h < 6 else "matin" if h < 12 else "journee" if h < 18 else "soir"
    we = t.tm_wday >= 5 or (t.tm_wday == 4 and h >= 18)
    return moment, we, "%04d%02d%02d-%d" % (t.tm_year, t.tm_mon, t.tm_mday, h // 4)


def saison_du_jour(maintenant=None):
    d = datetime.date.fromtimestamp(maintenant if maintenant is not None else time.time())
    if d.month == 12 or (d.month == 1 and d.day <= 6):
        return "noel", NOEL, "Pour les fêtes"
    if d.month == 10 and d.day >= 20 or (d.month == 11 and d.day == 1):
        return "halloween", HALLOWEEN, "Pour Halloween"
    return None, None, None


ORDRES = {   # ordre des sortes selon le moment ; la 1re place va à ce qui se lit tout de suite
    "soir": ["reprise", "arrivee", "gout_film", "saison", "nouveaute", "liste", "episode", "seance", "affiche", "gout"],
    "matin": ["reprise", "episode", "arrivee", "liste", "nouveaute", "saison", "gout", "seance", "affiche", "gout_film"],
    "journee": ["reprise", "episode", "arrivee", "nouveaute", "liste", "saison", "gout", "seance", "affiche", "gout_film"],
    "nuit": ["reprise", "episode", "arrivee", "liste", "nouveaute", "saison", "gout", "seance", "affiche", "gout_film"],
}


def _h(graine, x):
    return hashlib.sha1(("%s|%s:%s" % (graine, x.get("type"), x.get("tmdb"))).encode()).hexdigest()


def choisir(cands, moment, week_end, graine, aime_pas=frozenset(), vus=frozenset(), sagas=None, n=N_MAX):
    """[pur] cands : [{sorte, type, tmdb, titre, lisible, ...}] -> 5 à 7 propositions variées.
    aime_pas / vus : ensembles de (type, tmdb). sagas : {(type, tmdb): id de saga}."""
    sagas = sagas or {}
    ordre = list(ORDRES["soir" if (week_end and moment in ("journee", "soir")) else moment])
    pref = "movie" if (moment == "soir" or week_end) else "tv"
    par_sorte = {}
    for c in cands:
        s = c["sorte"]
        if s == "gout" and c.get("type") == "movie":
            s = "gout_film"
        par_sorte.setdefault(s, []).append(c)
    for s, L in par_sorte.items():   # dans une sorte : lisible d'abord, puis le type du moment, puis la rotation du créneau
        recent = s in ("arrivee", "episode", "nouveaute")   # les arrivées : la plus récente d'abord ; le reste tourne avec le créneau
        L.sort(key=lambda c: (not c.get("lisible"), c.get("type") != pref, -(c.get("poids") or 0) // 10,
                              -(c.get("ajoute") or 0) if recent else 0, _h(graine, c)))
    pris, cles, sag = [], set(), set()

    def ok(c):
        k = (c.get("type"), int(c.get("tmdb") or 0))
        if not k[1] or k in cles or k in aime_pas:
            return False
        if c["sorte"] != "reprise" and k in vus:
            return False
        sg = sagas.get(k)
        if sg and sg in sag:
            return False
        return True

    for tour in (1, 2):   # 1er tour : une proposition par sorte ; 2e tour : on complète dans le même ordre
        for s in ordre:
            for c in par_sorte.get(s, []):
                if len(pris) >= n:
                    break
                if ok(c):
                    k = (c.get("type"), int(c.get("tmdb") or 0))
                    pris.append(c)
                    cles.add(k)
                    if sagas.get(k):
                        sag.add(sagas[k])
                    break
    # pwa-suite-20261224 (cohérence, constat 4) : d'abord ce qui se lit tout de suite chez lui ; un titre absent (à demander) au plus,
    # jamais en première position ; les places libérées vont à d'autres titres lisibles
    absents = [c for c in pris if not c.get("lisible")]
    lis = [c for c in pris if c.get("lisible")]
    for c in absents[1:]:
        cles.discard((c.get("type"), int(c.get("tmdb") or 0)))
    reste = sorted((c for L in par_sorte.values() for c in L if c.get("lisible")), key=lambda c: (-(c.get("poids") or 0), _h(graine, c)))
    for c in reste:
        if len(lis) + min(1, len(absents)) >= n:
            break
        if ok(c):
            k = (c.get("type"), int(c.get("tmdb") or 0))
            lis.append(c)
            cles.add(k)
            if sagas.get(k):
                sag.add(sagas[k])
    if absents:
        lis.insert(min(2, len(lis)) if lis else 0, absents[0])
    return lis


# ---------------------------------------------------------------- candidats (caches de la page seulement)
def _fanart_cache(genre, tmdb):
    d = mod("dispo")
    try:
        m = d.lire("meta", "%s:%d" % ("movie" if genre == "movie" else "tv", int(tmdb)), 10 ** 9) if d else None
        return (m or {}).get("fanart") or ""
    except Exception:
        return ""


def _se(txt):
    m = re.search(r"S(\d+)\s*[EÉ](\d+)", txt or "")
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def candidats(profil, pid, maintenant=None):
    """profil : filtre de la page (« parent » / « enfants ») ; pid : profil de données (un adulte, enfants…)."""
    p, f_ = mod("portail"), mod("foyer")
    maintenant = maintenant or time.time()
    out = []
    collec = mod("collec")
    films = ((collec.donnees() or {}).get("films") or {}) if collec else {}

    def fa(genre, tmdb, defaut=""):
        if genre == "movie" and str(tmdb) in films and films[str(tmdb)].get("fa"):
            return films[str(tmdb)]["fa"].replace("/t/p/original/", "/t/p/w1280/")
        return defaut or _fanart_cache(genre, tmdb)

    def base(x, sorte, raison, bouton, lisible, poids=0, **plus):
        g, t = x.get("type"), x.get("tmdb")
        if g not in ("movie", "tv") or not str(t or "").isdigit():
            return None
        if g == "tv" and bouton.get("action") == "tv" and not bouton.get("s"):   # la TV lit un épisode précis : sinon, la fiche (épisodes)
            bouton = {"libelle": "Voir les épisodes", "action": "fiche"}
        return dict({"sorte": sorte, "type": g, "tmdb": int(t), "titre": x.get("titre") or "", "annee": x.get("annee"),
                     "poster": x.get("poster") or "", "fanart": fa(g, t, x.get("fanart") or ""), "raison": raison, "bouton": bouton,
                     "lisible": lisible, "poids": poids, "badges": x.get("badges") or [], "enfants": x.get("enfants")}, **plus)

    # reprise : reprises.json (une seule source avec le rayon « Reprendre ») ; à défaut, l'ancienne liste de la page
    ac = mod("accueil")
    faites = bool(ac and ac.d_(ac.lire("reprises.json").get("profils")))      # fichier lu : lui seul fait foi, même vide pour ce profil
    try:
        for i, x in enumerate(ac.reprises(pid, profil == "enfants") if ac else []):
            if x["suite"] and not x["pret"]:
                continue
            s, e = x["s"], x["e"]
            if x["type"] == "tv" and s is not None:
                r = "Il te reste %d min" % x["reste"] if x["pct"] and x["reste"] else "Épisode %d de la saison %d" % (e, s) if x["pct"] else x["phrase"].rstrip(".") if x.get("non_vus") else "La suite est prête"
                bt = {"libelle": ("Reprendre S%d É%d" if x["pct"] else "Lire S%d É%d") % (s, e), "action": "tv", "s": s, "e": e}
            else:
                r = "Il te reste %d min" % x["reste"] if x["reste"] else "Tu l'as commencé"
                bt = {"libelle": "Reprendre", "action": "tv"}
            c = base(x, "reprise", r, bt, True, poids=100 - 10 * min(i, 5))      # la plus récente d'abord
            if c:
                out.append(c)
    except Exception:
        pass
    try:
        for x in ([] if faites else (p.reprendre(profil) or {}).get("items") or []):
            s, e = _se(x.get("sous"))
            pct = int(x.get("pct") or 0)
            if x.get("type") == "tv" and s:
                r = "Tu en es à l'épisode %d de la saison %d" % (e, s) if pct else "Prochain épisode : saison %d, épisode %d" % (s, e)
                bt = {"libelle": "Reprendre S%d É%d" % (s, e) if pct else "Lire S%d É%d" % (s, e), "action": "tv", "s": s, "e": e}
            else:
                r = "Commencé%s" % (" (%d %%)" % pct if pct else "")
                bt = {"libelle": "Reprendre", "action": "tv"}
            c = base(x, "reprise", r, bt, True, poids=100)
            if c:
                out.append(c)
    except Exception:
        pass
    series_suivies = set()
    try:
        for x in f_.attribuer_journal() if f_ else []:
            if x.get("qui") == pid and x.get("type") == "episode" and x.get("debut", 0) > maintenant - 60 * 86400:
                series_suivies.add(int(x.get("tmdb_serie") or x.get("tmdb") or 0))
        series_suivies |= {int(x["tmdb"]) for x in (p.reprendre(profil) or {}).get("items") or [] if x.get("type") == "tv" and str(x.get("tmdb", "")).isdigit()}
    except Exception:
        pass
    par = f_.demandes_par() if f_ else {}
    # arrivées (demandes du profil, nouveaux épisodes, nouveautés)
    try:
        for x in (p.vue(profil) or {}).get("demandes") or []:
            if x.get("section") != "recents":
                continue
            age = maintenant - float(x.get("ajoute") or 0)
            quand = arrive_txt(float(x.get("ajoute") or 0), maintenant)
            g = x.get("type")
            bt = {"libelle": "Lire sur la TV", "action": "tv"} if g == "movie" else {"libelle": "Lire sur la TV", "action": "tv"}
            k = (g, int(x.get("tmdb") or 0))
            if par.get(k) == pid and age < 48 * 3600:
                c = base(x, "arrivee", quand + " · tu l'avais demandé", bt, True, poids=90)
            elif g == "tv" and k[1] in series_suivies and age < 7 * 86400:
                c = base(x, "episode", "Nouvel épisode · " + quand.lower().replace("arrivé", "arrivé").capitalize(), bt, True, poids=80)
            elif age < 7 * 86400:
                tech = [b for b in (x.get("badges") or []) if b in ("4K", "Dolby Vision", "Atmos")]
                c = base(x, "nouveaute", quand + (" · " + " · ".join("DV" if b == "Dolby Vision" else b for b in tech) if tech else ""), bt, True, poids=60)
            else:
                c = base(x, "nouveaute", "Dans ta médiathèque", bt, True, poids=10)
            if c:
                c["ajoute"] = float(x.get("ajoute") or 0)
                out.append(c)
    except Exception:
        pass
    # Ma liste (présent sur le disque)
    try:
        for x in (p.ma_liste(profil) or {}).get("items") or []:
            if x.get("code") == "bib":
                c = base(x, "liste", "Dans ta liste, pas encore vu", {"libelle": "Lire sur la TV", "action": "tv"}, True, poids=50)
                if c:
                    out.append(c)
    except Exception:
        pass
    # Pour toi (goûts), à l'affiche, bientôt, saison
    nom_s, motif, raison_s = saison_du_jour(maintenant)
    try:
        v = p.vitrine(profil) or {}
        for x in v.get("pour_toi") or []:
            r = (x.get("raison") or "").split(" · ")
            r = next((y for y in r if y.startswith("Parce que")), None) or next((y for y in r if y.startswith(("Comme ", "Avec ", "Réalisé", "Saga"))), None) \
                or ("Pour toi · " + r[0].lower() if r and r[0] else "Pour toi")
            r = re.sub(r"\s*-\s*Saga\s*»", " »", r)
            if x.get("code") == "dispo":
                c = base(x, "gout", r, {"libelle": "Demander", "action": "demander"}, False, poids=int(x.get("affinite") or 0))
            elif x.get("code") in ("cinema", "bientot"):
                c = base(x, "affiche", (x.get("badge") or "Bientôt") + (" · " + r if r.startswith("Parce que") else ""),
                         {"libelle": "Détails", "action": "fiche"}, False, poids=int(x.get("affinite") or 0))
            else:
                c = None
            if c:
                out.append(c)
        if motif:
            for x in (v.get("dispo") or []) + (v.get("pour_toi") or []):
                if motif.search((x.get("titre") or "") + " " + (x.get("resume") or "")) and x.get("code") == "dispo":
                    c = base(x, "saison", raison_s, {"libelle": "Demander", "action": "demander"}, False, poids=40)
                    if c:
                        out.append(c)
    except Exception:
        pass
    if motif:   # saison : d'abord ce qui est déjà sur le disque (collections.json : films de la médiathèque)
        for t, x in films.items():
            if motif.search((x.get("t") or "") + " " + (x.get("to") or "")) and str(t).isdigit():
                c = base({"type": "movie", "tmdb": int(t), "titre": x.get("t"), "annee": x.get("a"), "poster": x.get("p", "").replace("/original/", "/w500/")},
                         "saison", raison_s, {"libelle": "Lire sur la TV", "action": "tv"}, True, poids=45)
                if c:
                    out.append(c)
    # séance de la semaine
    try:
        s_ = mod("seance")
        m = s_.manifeste() if s_ else {}
        for x in (m.get("items") or [])[:6]:
            if str(x.get("tmdb") or "").isdigit():
                c = base({"type": x.get("type") or "movie", "tmdb": x["tmdb"], "titre": x.get("titre"), "annee": x.get("annee"), "poster": x.get("poster") or ""},
                         "seance", "Séance de la semaine", {"libelle": "Détails", "action": "fiche"}, False, poids=30)
                if c:
                    out.append(c)
    except Exception:
        pass
    # Enfants : seulement des titres adaptés (mêmes règles que la fiche)
    if profil == "enfants" or (f_ and f_.enfant(pid)):
        refuse = getattr(p, "enfants_refuse", None)
        out = [c for c in out if c.get("enfants") is True or (refuse and not refuse(c["type"], c["tmdb"]))]
    # pas d'image large : on ne met pas à la une (l'affiche seule ne fait pas un fond)
    return [c for c in out if c.get("fanart") or c.get("poster")]


def _contexte(pid):
    """(aime_pas, adore, vus, sagas) du profil."""
    aime_pas, vus, sagas = set(), set(), {}
    n = mod("notes")
    try:
        for k, v in (n.toutes(pid) or {}).items():
            if v.get("etoiles") == 1:
                aime_pas.add((k[0], int(k[1])))
    except Exception:
        pass
    try:   # films vus : collections.json (Kodi, profil unique = Parent) ; autres profils : leurs séances et marques
        f_ = mod("foyer")
        if pid in (None, "parent"):
            for t, x in ((mod("collec").donnees() or {}).get("films") or {}).items():
                if x.get("vu") and str(t).isdigit():
                    vus.add(("movie", int(t)))
        elif f_:
            for k, v in (f_.vus_profil(pid) or {}).items():
                if v == "vu" and k.startswith("movie:"):
                    vus.add(("movie", int(k.split(":")[1])))
    except Exception:
        pass
    try:
        for c in ((mod("collec").donnees() or {}).get("collections") or []):
            if str(c.get("id", "")).startswith(("saga-", "univers-")):
                for t in c.get("items") or []:
                    sagas.setdefault(("movie", int(t)), c["id"])
    except Exception:
        pass
    return aime_pas, vus, sagas


def selection(profil, pid, maintenant=None, forcer=False):
    maintenant = maintenant or time.time()
    moment, we, cle_c = creneau(maintenant)
    cle = (profil, pid, cle_c)
    with _V:
        c = _C.get(cle)
        ancien = None if c else next((v for k, v in _C.items() if k[:2] == cle[:2]), None)
    if c and not forcer and maintenant - c["t"] < 600:
        return c["v"]
    if ancien and not forcer and threading.current_thread().name != "une-calcul":
        # créneau qui change : l'ancienne sélection répond tout de suite, la nouvelle se calcule à côté (aucune ouverture lente)
        qui = getattr(getattr(mod("foyer"), "COURANT", None), "qui", None)
        def calc():
            f_ = mod("foyer")
            if f_:
                f_.COURANT.qui = qui
            try:
                selection(profil, pid, maintenant)
            except Exception:
                pass
        if not ancien.get("_calcul"):
            ancien["_calcul"] = True
            threading.Thread(target=calc, daemon=True, name="une-calcul").start()
        return ancien["v"]
    cands = candidats(profil, pid, maintenant)
    aime_pas, vus, sagas = _contexte(pid)
    graine = "%s|%s" % (pid, cle_c)
    if c and not forcer:   # stabilité : on garde la sélection du créneau ; seules les arrivées nouvelles (arrivee/episode) la changent
        nouv = {(x["type"], x["tmdb"]) for x in cands if x["sorte"] in ("arrivee", "episode")} - {(x["type"], x["tmdb"]) for x in c["v"]["items"]}
        if not nouv:
            with _V:
                c["t"] = maintenant
            return c["v"]
    items = choisir(cands, moment, we, graine, frozenset(aime_pas), frozenset(vus), sagas)
    for x in items:
        x.pop("ajoute", None)
        x.pop("poids", None)
        x.pop("enfants", None)
    v = {"ok": True, "items": items, "moment": moment, "week_end": we, "creneau": cle_c, "calcule": int(maintenant)}
    with _V:
        for k in [k for k in _C if k[2] != cle_c and k[:2] == cle[:2]]:
            del _C[k]
        _C[cle] = {"t": maintenant, "v": v}
    return v


def route(h, meth, chemin):
    if chemin not in ("/w/une", "/api/une") or meth != "GET":
        return False
    if chemin == "/api/une":
        if not h.autorise_api():
            h.envoyer(401, {"erreur": "non autorisé"})
            return True
    elif not h.exiger_web():
        return True
    import urllib.parse as u
    q = dict(u.parse_qsl(u.urlsplit(h.path).query))
    f_ = mod("foyer")
    pid = (f_.qui() if f_ else None) or "parent"
    enf = h.profil_impose() == "enfants" or q.get("profil") == "enfants" or bool(f_ and f_.enfant(pid))
    try:
        v = selection("enfants" if enf else "parent", pid)
        if chemin == "/w/une":      # lot Accueil : image en paysage, logo et teinte LOCAUX (la box garde ses adresses complètes)
            im = mod("images_loc")
            v = dict(v, items=[dict(x, local=im.titre(x["type"], x["tmdb"])) for x in v["items"]]) if im else v
        h.envoyer(200, v)
    except Exception as e:
        h.envoyer(200, {"ok": False, "items": [], "message": type(e).__name__})
    return True
