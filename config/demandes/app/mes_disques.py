# -*- coding: utf-8 -*-
"""mes_disques : écran « Mes disques » (lot du 26/12/2026 ; stdlib seule). L'utilisateur dépose sur la station les copies tirées de SES PROPRES disques ;
scripts/arrivee-disques.py les range. La page montre où en est chaque fichier, compare avec la copie déjà là, et note un CHOIX : rien d'autre.

Sources, écrites par la station, relues à chaque demande (lecture tolérante) : /data/fonctions/arrivee.json et /data/fonctions/rattachements.json.
Seule écriture : /data/arrivee/decisions.json = {"version": 1, "fichiers": {id: {choix: garder|laisser, taille, t}}, "versions": {id: {choix: tmdb|"non", taille, t}}},
écriture atomique, 2 000 choix au plus. La station l'applique au passage suivant ; un choix se retire tant que le fichier attend encore.
Aucun chemin ne vient du client : seulement des identifiants relus ici. Jamais de remplacement ni de suppression.
Routes : GET  /w/mes-disques
         POST /w/mes-disques {ids: [...], choix: garder|laisser|annuler} | {version: id, choix: <tmdb>|"non"|"annuler"}
Profil Enfants : refusé."""
import json, os, re, sys, threading, time

CTX = {}
RACINE = os.path.dirname(os.environ.get("DEMANDES_ETAT", "/data/etat.db"))
ARRIVEE, LIENS, DECISIONS = (os.path.join(RACINE, *p) for p in (("fonctions", "arrivee.json"), ("fonctions", "rattachements.json"), ("arrivee", "decisions.json")))
MAX_IDS, MAX_CHOIX, MAX_FICHIERS = 400, 2000, 1000
RX_ID = re.compile(r"[0-9a-f]{10}")
REFUS = {"ok": False, "refuse": True, "message": "Cet écran est réservé aux adultes."}
LANGUES = {"fre": "français", "fra": "français", "fr": "français", "eng": "anglais", "en": "anglais", "jpn": "japonais", "ja": "japonais", "ger": "allemand", "deu": "allemand",
           "spa": "espagnol", "ita": "italien", "por": "portugais", "kor": "coréen", "chi": "chinois", "zho": "chinois", "rus": "russe", "dut": "néerlandais", "nld": "néerlandais"}
_V = threading.Lock()


def init(ctx):
    CTX.update(ctx or {})


def mod(n):
    return sys.modules.get(n)


# ---------------------------------------------------------------- lecture tolérante
def d_(x):
    return x if isinstance(x, dict) else {}


def l_(x):
    return x if isinstance(x, list) else []


def t_(x, n=400):
    return x[:n] if isinstance(x, str) else ""


def n_(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) < 1e18 else 0


def lire(p):
    try:
        with open(p, encoding="utf-8") as f:
            return d_(json.load(f))
    except (OSError, ValueError):
        return {}


def go(o):
    g = n_(o) / 1e9
    return ("%.1f Go" % g if g >= 0.95 else "%d Mo" % round(n_(o) / 1e6)).replace(".", ",").replace(",0 ", " ") if o else ""


def duree(s):
    s = int(n_(s))
    return "" if s <= 0 else "%d h %02d" % (s // 3600, s % 3600 // 60) if s >= 3600 else "%d min" % (s // 60)


def langue(c):
    return LANGUES.get(str(c).lower(), "")


def noms_langues(L):
    r = []
    for c in sorted(l_(L), key=lambda c: 0 if langue(c) == "français" else 1):
        n = langue(c) or ("" if str(c).lower() in ("und", "", "mul", "zxx") else str(c)[:12])
        if n and n not in r:
            r.append(n)
    t = ", ".join(r)
    return t[:1].upper() + t[1:]


# ---------------------------------------------------------------- les deux copies en mots, puis le conseil
def definition(f):
    l, h = n_(f.get("largeur")), n_(f.get("hauteur"))
    return (4, "4K") if l > 2600 or h > 1500 else (3, "1080p") if l > 1300 or h > 800 else (2, "720p") if l > 1100 or h > 650 else (1, "%dp" % h if h else "")


def plage(f):
    p = t_(f.get("plage"))
    return (3, "Dolby Vision") if "DV" in p else (2, "HDR") if p and p != "SDR" else (0, "")


def rang_son(nom):
    sans_perte = bool(re.search(r"truehd|dts-hd ma|dts[-:]x|flac|pcm|alac", nom, re.I))
    canaux = re.search(r"(\d\.\d)$", nom)
    return (2 if sans_perte else 1, 1 if re.search(r"atmos|dts[-:]x", nom, re.I) else 0, float(canaux.group(1)) if canaux else 0)


def meilleure_piste(f):
    P = [p for p in l_(f.get("son")) if isinstance(p, dict) and t_(p.get("nom"))]
    return max(P, key=lambda p: rang_son(p["nom"]), default=None)


def format_image(f):
    r = n_(f.get("rapport"))
    return "4:3" if r and abs(r - 4 / 3) < 0.06 else "16:9" if r and abs(r - 16 / 9) < 0.08 else ""


def en_mots(f, anime=False):
    """Faits bruts d'une copie -> lignes affichées ; ce qui n'est pas connu n'est pas écrit."""
    f = d_(f)
    p = meilleure_piste(f)
    im = [definition(f)[1], format_image(f) if anime else "", plage(f)[1], "copie intégrale du disque" if f.get("remux") else ""]
    so = [p["nom"][:40].replace("DTS-X", "DTS:X"), "sans perte" if rang_son(p["nom"])[0] == 2 else "compressé"] if p else []
    return {"image": " · ".join(x for x in im if x), "son": " · ".join(so), "langues": noms_langues(f.get("langues")), "st": "Oui" if f.get("sous_titres_fr") else "Non",
            "edition": {"IMAX": "IMAX", "longue": "Version longue"}.get(f.get("edition"), "Non précisée"), "taille": " · ".join(x for x in (go(f.get("taille")), duree(f.get("duree_s"))) if x)}


def liste_fr(L):
    return L[0] if len(L) == 1 else ", ".join(L[:-1]) + " et " + L[-1]


def conseil(c):
    """Comparaison -> {"avis": garder|laisser|"", "phrases": [...], "mieux": {ligne: "n"|"a"}}. Ordre des goûts établis : pour un animé, le format d'image d'origine
    avant la définition ; puis la meilleure image, le meilleur son, la VF et les sous-titres français, l'IMAX et la version longue. « mieux » : quelle copie gagne la ligne."""
    c = d_(c)
    a, n = d_(c.get("actuelle")), d_(c.get("nouvelle"))
    if not a or not n:
        return {"avis": "", "phrases": ["Je ne connais pas le détail de ta copie actuelle : je ne peux pas te conseiller."], "mieux": {}}
    plus, moins, mieux, notes = [], [], {}, []

    def juger(ligne, d, gain, perte):
        if d:
            mieux[ligne] = "n" if d > 0 else "a"
            (plus if d > 0 else moins).append(gain if d > 0 else perte)
    fa, fn, origine = format_image(a), format_image(n), c.get("origine")
    da, dn = definition(a), definition(n)
    if c.get("anime") and fa and fn and fa != fn:
        if origine in (fa, fn):
            juger("image", 1 if fn == origine else -1, "l'image en %s (son format d'origine)" % fn, "l'image en %s (son format d'origine)" % fa)
            if (dn[0] > da[0]) != (fn == origine) and dn[0] != da[0]:
                notes.append("%s est plus définie (%s), mais le format d'origine passe avant." % ("La nouvelle" if dn[0] > da[0] else "L'actuelle", max(da, dn)[1]))
        else:
            notes.append("L'une est en %s, l'autre en %s : garde les deux, le temps de voir laquelle montre l'image entière." % (fa, fn))
    if "image" not in mieux:
        if dn[0] != da[0]:
            juger("image", dn[0] - da[0], "une image plus définie (%s au lieu de %s)" % (dn[1], da[1]), "l'image la plus définie (%s)" % da[1])
        elif plage(n)[0] != plage(a)[0]:
            juger("image", plage(n)[0] - plage(a)[0], "le " + plage(n)[1], "le " + plage(a)[1])
        elif bool(n.get("remux")) != bool(a.get("remux")):
            juger("image", 1 if n.get("remux") else -1, "l'image intégrale du disque", "l'image intégrale du disque")
    pa, pn = meilleure_piste(a), meilleure_piste(n)
    if pa and pn:
        ra, rn = rang_son(pa["nom"]), rang_son(pn["nom"])
        juger("son", (rn > ra) - (rn < ra), "un meilleur son (%s)" % pn["nom"], "le meilleur son (%s)" % pa["nom"])
    la, ln = ({langue(x) for x in l_(f.get("langues"))} & {"français", "anglais", "japonais"} for f in (a, n))
    if la and ln and la != ln:
        g, p = sorted(ln - la, key=lambda x: x != "français"), sorted(la - ln, key=lambda x: x != "français")
        if g:
            plus.append("le " + liste_fr(g))
        if p:
            moins.append("le " + liste_fr(p))
        if not (g and p):
            mieux["langues"] = "n" if g else "a"
    if bool(n.get("sous_titres_fr")) != bool(a.get("sous_titres_fr")):
        juger("st", 1 if n.get("sous_titres_fr") else -1, "des sous-titres français", "les sous-titres français")
    rang = {"IMAX": 2, "longue": 1}
    ea, en = rang.get(a.get("edition"), 0), rang.get(n.get("edition"), 0)
    dit = {2: "l'IMAX", 1: "la version longue"}
    if ea != en:
        mieux["edition"] = "n" if en > ea else "a"
        if en:
            plus.append(dit[en])
        if ea:
            moins.append(dit[ea])
    ph = []
    if plus:
        ph.append("La nouvelle copie apporte %s." % liste_fr(plus))
        if moins:
            ph.append("Ta copie actuelle garde %s." % liste_fr(moins))
    elif moins:
        ph.append("Ta copie actuelle a déjà tout, et garde %s." % liste_fr(moins))
    elif not notes:
        ph.append("Les deux copies se valent : tu ne perds rien à la laisser de côté.")
    return {"avis": "garder" if plus or any("garde les deux" in x for x in notes) else "laisser", "phrases": ph + notes, "mieux": mieux}


# ---------------------------------------------------------------- choix gardés
def lire_choix():
    d = lire(DECISIONS)
    ok = lambda k, v, bons: isinstance(k, str) and RX_ID.fullmatch(k) and isinstance(v, dict) and bons(v.get("choix")) and type(v.get("taille")) is int
    return {"fichiers": {k: v for k, v in d_(d.get("fichiers")).items() if ok(k, v, lambda x: x in ("garder", "laisser"))},
            "versions": {k: v for k, v in d_(d.get("versions")).items() if ok(k, v, lambda x: x == "non" or type(x) is int and x > 0)}}


def ecrire_choix(c):
    os.makedirs(os.path.dirname(DECISIONS), exist_ok=True)
    tmp = DECISIONS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dict({"version": 1}, **c), f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, DECISIONS)


# ---------------------------------------------------------------- vue
def commun(L):
    """Valeurs d'une saison -> « 1080p » ou « 1080p (20 épisodes) ; 720p (2) » : les plus fréquentes d'abord, deux au plus."""
    n = {}
    for x in L:
        if x:
            n[x] = n.get(x, 0) + 1
    r = sorted(n.items(), key=lambda x: -x[1])
    return r[0][0] if len(r) == 1 else " ; ".join("%s (%d%s)" % (a, b, " épisode%s" % ("s" if b > 1 else "") if i == 0 else "") for i, (a, b) in enumerate(r[:2]))


def etat_choix(x, C):
    """Choix de la page pour CE fichier (même taille), sinon rien."""
    v = C["fichiers"].get(x.get("id"))
    return v["choix"] if v and v["taille"] == x.get("taille") else ""


def simple(x):
    m = d_(x.get("mesure"))
    nom = t_(x.get("fichier")).rsplit("/", 1)
    return {"id": t_(x.get("id"), 40), "titre": t_(x.get("titre")) or nom[-1], "nom": nom[-1], "dossier": nom[0] if len(nom) > 1 else "", "phrase": t_(x.get("phrase")),
            "faits": " · ".join(y for y in (t_(m.get("image")).replace(" x ", " × "), duree(n_(m.get("duree_min")) * 60), go(x.get("taille"))) if y)}


def cartes(attente, C):
    """Fichiers qui attendent un choix : une carte par film, une carte par saison."""
    groupes = {}
    for x in attente:
        k = ("tv", n_(x.get("arr")), n_(x.get("saison"))) if x.get("genre") == "tv" else ("movie", x.get("id"))
        groupes.setdefault(k, []).append(x)
    out = []
    for k, L in groupes.items():
        tv, F = k[0] == "tv", []
        for x in sorted(L, key=lambda x: t_(x.get("num"))):
            c = d_(x.get("comparaison"))
            F.append({"id": x["id"], "num": t_(x.get("num"), 20), "nom": simple(x)["nom"], "choix": etat_choix(x, C), "garder": "garder-les-deux" in l_(x.get("choix")), "phrase": t_(x.get("phrase")),
                      "actuelle": en_mots(c["actuelle"], c.get("anime")) if d_(c.get("actuelle")) else None, "nouvelle": en_mots(c.get("nouvelle"), c.get("anime")), "conseil": conseil(c)})
        avis = {f["conseil"]["avis"] for f in F}
        if len(F) == 1:
            a, n, co = F[0]["actuelle"], F[0]["nouvelle"], F[0]["conseil"]
        else:
            col = lambda q: {l: commun([f[q][l] for f in F if f[q]]) for l in F[0]["nouvelle"]}
            a, n = col("actuelle") if any(f["actuelle"] for f in F) else None, col("nouvelle")
            tot = lambda q: go(sum(n_(d_(d_(d_(x.get("comparaison")).get(q))).get("taille")) for x in L))
            n["taille"] = tot("nouvelle") + " en tout"
            if a:
                a["taille"] = tot("actuelle") + " en tout"
            if len(avis) == 1:
                M = [f["conseil"] for f in F]
                co = {"avis": M[0]["avis"], "phrases": max(([m["phrases"], sum(y["phrases"] == m["phrases"] for y in M)] for m in M), key=lambda z: z[1])[0],
                      "mieux": {l: M[0]["mieux"][l] for l in M[0]["mieux"] if all(m["mieux"].get(l) == M[0]["mieux"][l] for m in M)}}
            else:
                g = sum(f["conseil"]["avis"] == "garder" for f in F)
                co = {"avis": "melange", "mieux": {}, "phrases": ["Ça dépend des épisodes : la nouvelle copie apporte quelque chose pour %d sur %d. Le détail est épisode par épisode." % (g, len(F))]}
        x = L[0]
        out.append({"cle": F[0]["id"], "genre": k[0], "tmdb": int(n_(x.get("tmdb"))) or None, "titre": t_(x.get("serie")) if tv else t_(x.get("titre")),
                    "saison": int(n_(x.get("saison"))) if tv else None, "actuelle": a, "nouvelle": n, "conseil": co, "fichiers": F,
                    "choix": F[0]["choix"] if len({f["choix"] for f in F}) == 1 else "melange", "garder": any(f["garder"] for f in F), "phrase": F[0]["phrase"]})
    return sorted(out, key=lambda x: (bool(x["choix"] in ("garder", "laisser")), x["titre"].lower(), x["saison"] or 0))


def copie(x, C):
    o = [{"tmdb": int(n_(y.get("tmdb"))), "titre": t_(y.get("titre")), "annee": int(n_(y.get("annee"))) or None, "duree": duree(y.get("duree_s")), "definition": t_(y.get("definition"), 10),
          "taille": go(y.get("taille"))} for y in l_(x.get("options"))[:6] if isinstance(y, dict) and n_(y.get("tmdb")) > 0 and t_(y.get("titre"))]
    v = C["versions"].get(x.get("id"))
    return {"id": t_(x.get("id"), 40), "nom": t_(x.get("fichier")), "dossier": t_(x.get("dossier")), "phrase": t_(x.get("phrase")), "options": o,
            "faits": " · ".join(y for y in (t_(x.get("definition"), 10), duree(x.get("duree_s")), noms_langues(x.get("langues")), go(x.get("taille"))) if y),
            "choix": v["choix"] if v and v["taille"] == x.get("taille") else ""}


def vue():
    d, r, C = lire(ARRIVEE), lire(LIENS), lire_choix()
    ok = lambda k: [x for x in l_(d.get(k))[:MAX_FICHIERS] if isinstance(x, dict) and RX_ID.fullmatch(t_(x.get("id"))) and t_(x.get("fichier"))]
    try:
        maj = int(time.mktime(time.strptime(t_(d.get("genere")), "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        maj = None
    P = ok("a_preciser")
    ranges = [dict(simple(x), genre=x.get("genre") if x.get("genre") in ("movie", "tv") else None, tmdb=int(n_(x.get("tmdb"))) or None, quand=t_(x.get("quand"))[:16])
              for x in l_(d.get("ranges"))[:50] if isinstance(x, dict) and t_(x.get("fichier"))]
    v = {"ok": True, "pret": bool(d), "maj": maj, "dossier": t_(d.get("dossier")), "incident": t_(d.get("incident")),
         "comparer": cartes([x for x in P if l_(x.get("choix")) and x.get("genre") in ("movie", "tv")], C),
         "a_preciser": [simple(x) for x in P if not (l_(x.get("choix")) and x.get("genre") in ("movie", "tv"))],
         "en_cours": [dict(simple(x), choix=etat_choix(x, C), actif=x.get("phrase") == "Rangement en cours.") for x in ok("recus")], "ranges": ranges, "refuses": [simple(x) for x in ok("refuses")],
         "ignores": len(l_(d.get("ignores")))}
    L = {k: [copie(x, C) for x in l_(r.get(k))[:200] if isinstance(x, dict) and RX_ID.fullmatch(t_(x.get("id")))] for k in ("a_confirmer", "relies", "ecartes")}
    for x, y in zip(L["relies"], [x for x in l_(r.get("relies"))[:200] if isinstance(x, dict) and RX_ID.fullmatch(t_(x.get("id")))]):
        x.update(tmdb=int(n_(y.get("tmdb"))) or None, titre=t_(y.get("titre")), annee=int(n_(y.get("annee"))) or None, confirme=y.get("confirme") is True)
    return dict(v, copies=L)


# ---------------------------------------------------------------- choix
def poser(c):
    choix = c.get("choix")
    with _V:
        C = lire_choix()
        if os.path.exists(DECISIONS) and os.path.getsize(DECISIONS) > 60 and not (C["fichiers"] or C["versions"]) and "version" not in lire(DECISIONS):
            os.replace(DECISIONS, DECISIONS + ".abime")            # fichier abîmé : mis de côté, jamais écrasé sans trace
        r = poser_copie(c, choix, C) if "version" in c else poser_fichiers(c, choix, C)
        if r["ok"]:
            for k in C:
                while len(C[k]) > MAX_CHOIX:
                    C[k].pop(next(iter(C[k])))
            ecrire_choix(C)
    return dict(r, vue=vue())


def poser_fichiers(c, choix, C):
    ids = c.get("ids")
    if choix not in ("garder", "laisser", "annuler") or not isinstance(ids, list) or not 1 <= len(ids) <= MAX_IDS or not all(isinstance(i, str) and RX_ID.fullmatch(i) for i in ids):
        return {"ok": False, "message": "Cette demande n'a pas été comprise."}
    d, ids = lire(ARRIVEE), list(dict.fromkeys(ids))
    la = {x["id"]: x for k in ("a_preciser", "recus") for x in l_(d.get(k)) if isinstance(x, dict) and isinstance(x.get("id"), str) and type(x.get("taille")) is int}
    if not la:
        return {"ok": False, "message": "Ces fichiers ne sont plus dans le dossier d'arrivée."}
    if choix == "annuler":
        faits = [i for i in ids if i in C["fichiers"] and i in la and la[i].get("phrase") != "Rangement en cours."]
        if not faits:
            return {"ok": False, "message": "Trop tard pour revenir en arrière : la station a déjà commencé, ou fini." if any(i in C["fichiers"] for i in ids) else "Rien à annuler."}
        for i in faits:
            C["fichiers"].pop(i)
        return {"ok": True, "message": "Choix annulé."}
    bons = [i for i in ids if i in la and ("garder-les-deux" in l_(la[i].get("choix")) if choix == "garder" else l_(la[i].get("choix")))]
    if not bons:
        return {"ok": False, "message": "Ces fichiers n'attendent plus de choix."}
    for i in bons:
        C["fichiers"].pop(i, None)
        C["fichiers"][i] = {"choix": choix, "taille": la[i]["taille"], "t": int(time.time())}
    for i in [i for i, x in C["fichiers"].items() if i not in la and time.time() - n_(x.get("t")) > 86400]:      # fichiers rangés ou partis depuis
        C["fichiers"].pop(i)
    n = len(bons)
    if choix == "garder":
        return {"ok": True, "message": "C'est noté : les deux copies seront gardées au prochain passage." if n == 1 else "C'est noté : %d copies seront gardées en plus au prochain passage." % n}
    return {"ok": True, "message": "Laissé de côté : rien ne change dans ta médiathèque." if n == 1 else "%d fichiers laissés de côté : rien ne change dans ta médiathèque." % n}


def poser_copie(c, choix, C):
    i, r = c.get("version"), lire(LIENS)
    x = next((x for k in ("a_confirmer", "relies", "ecartes") for x in l_(r.get(k)) if isinstance(x, dict) and isinstance(i, str) and x.get("id") == i and type(x.get("taille")) is int), None)
    if not isinstance(i, str) or not RX_ID.fullmatch(i) or not (choix in ("non", "annuler") or type(choix) is int):
        return {"ok": False, "message": "Cette demande n'a pas été comprise."}
    if choix == "annuler":
        return {"ok": True, "message": "Choix annulé."} if C["versions"].pop(i, None) else {"ok": False, "message": "Rien à annuler."}
    if not x or (choix != "non" and choix not in [y.get("tmdb") for y in l_(x.get("options")) if isinstance(y, dict)]):
        return {"ok": False, "message": "Ce fichier n'est plus proposé."}
    C["versions"].pop(i, None)
    C["versions"][i] = {"choix": choix, "taille": x["taille"], "t": int(time.time())}
    return {"ok": True, "message": "C'est noté : ce fichier ne sera pas relié." if choix == "non" else "C'est noté : tu pourras choisir cette copie sur la fiche du film après le prochain passage."}


def route(h, meth, chemin):
    if chemin != "/w/mes-disques":
        return False
    if not h.exiger_web():
        return True
    fe = mod("filtre_enfants")
    if not fe or fe.actif(h):
        h.envoyer(403, REFUS)
        return True
    try:
        if meth == "GET":
            h.envoyer(200, vue())
        elif meth != "POST":
            h.envoyer(405, {"ok": False})
        elif not mod("tv").csrf_ok(h):
            h.envoyer(403, {"ok": False, "message": "requête refusée"})
        elif h.headers.get("X-Essai-Navigateur") == "1":
            h.envoyer(200, {"ok": False, "essai": True, "message": "Essai : rien n'est retenu."})
        else:
            h.envoyer(200, poser(h.corps_json() or {}))
    except Exception as x:
        if type(x).__name__ == "CorpsInvalide":
            raise
        CTX.get("log", print)("mes_disques : %s" % type(x).__name__)
        h.envoyer(502, {"ok": False, "message": "La médiathèque ne répond pas pour l'instant."})
    return True
