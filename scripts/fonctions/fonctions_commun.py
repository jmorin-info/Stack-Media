# -*- coding: utf-8 -*-
"""fonctions_commun.py : outils partagés des « fonctions » de la page (chantier fonctions-20261225).
Bibliothèque seule (stdlib) : aucune action à l'import, aucun réseau. Lecture seule de la pile, écriture atomique sous data/fonctions/.
Variables d'essai : FONCTIONS_RACINE (fausse pile), FONCTIONS_SORTIE, FONCTIONS_ETAT, FONCTIONS_MAINTENANT (epoch), FONCTIONS_SANS_CHOWN."""
import datetime, json, os, re, sqlite3, time, unicodedata

RACINE = os.environ.get("FONCTIONS_RACINE", "/srv/media-stack")
DATA = os.path.join(RACINE, "config/demandes/data")
SORTIE = os.environ.get("FONCTIONS_SORTIE", os.path.join(DATA, "fonctions"))
ETAT = os.environ.get("FONCTIONS_ETAT", "/var/lib/media-fonctions")
RELEVE = os.path.join(ETAT, "releve.json")
SORTIES_MONDE = os.path.join(RACINE, "config/sorties-monde")
MEDIA_UID, MEDIA_GID = 985, 966
TMDB_IMG = "https://image.tmdb.org/t/p/"
# Affiches locales (point 2 du 25/12, nuit). URL_IMAGES est LE préfixe des images servies à la page (paysages, logos, affiches) :
# quand la page a sa route d'images (/…/images/<nom>.webp), c'est la seule valeur à changer (ou FONCTIONS_URL_IMAGES dans l'unité).
# Tant que la page ne sert pas ce préfixe, le champ `affiche` des cartes garde l'adresse d'origine (aucun lecteur actuel cassé) et les
# adresses locales sont données à côté (`affiche_locale`) ; AFFICHES_LOCALES_EN_SERVICE = True (ou FONCTIONS_AFFICHES_LOCALES=1) fait
# pointer `affiche` vers l'affiche locale dès qu'elle existe.
URL_IMAGES = os.environ.get("FONCTIONS_URL_IMAGES", "/data/fonctions/images/")
AFFICHES_LOCALES_EN_SERVICE = os.environ.get("FONCTIONS_AFFICHES_LOCALES", "0") == "1"
MOIS = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

# Règle Enfants de la page (config/demandes/app/portail.py, pour_enfants) : recopiée telle quelle, plus STRICTE sur un point :
# une classification inconnue écarte le titre (jamais de titre hors de leur classification).
CERTIF_ADULTE = {"r", "nc-17", "tv-ma", "tv-14", "16", "18", "-16", "-18", "x"}
CERTIF_OK = {"u", "tp", "10", "12", "-10", "-12", "al", "g", "pg", "pg-13", "tv-y", "tv-y7", "tv-g", "tv-pg"}
GENRES_SOMBRES = {"horreur", "horror", "crime", "thriller", "guerre", "war"}
GENRES_FR = {"Action": "Action", "Adventure": "Aventure", "Animation": "Animation", "Comedy": "Comédie", "Crime": "Crime",
             "Documentary": "Documentaire", "Drama": "Drame", "Family": "Familial", "Fantasy": "Fantastique", "History": "Histoire",
             "Horror": "Horreur", "Music": "Musique", "Mystery": "Mystère", "Romance": "Romance", "Science Fiction": "Science-Fiction",
             "TV Movie": "Téléfilm", "Thriller": "Thriller", "War": "Guerre", "Western": "Western", "Kids": "Enfants",
             "Sci-Fi & Fantasy": "Science-Fiction", "Action & Adventure": "Action", "Reality": "Téléréalité", "Soap": "Feuilleton",
             "War & Politics": "Guerre", "Anime": "Animation", "Talk": "Talk-show", "News": "Actualités",
             # coherence-20261225 : genres des séries venus de TheTVDB
             "Children": "Enfants", "Mini-Series": "Mini-série", "Suspense": "Thriller", "Martial Arts": "Arts martiaux", "Musical": "Comédie musicale",
             "Sport": "Sport", "Food": "Cuisine", "Travel": "Voyage", "Home and Garden": "Maison", "Game Show": "Jeu", "Awards Show": "Cérémonie",
             "Indie": "Indépendant", "Short": "Court métrage", "Biography": "Biographie"}


def maintenant():
    v = os.environ.get("FONCTIONS_MAINTENANT")
    return float(v) if v else time.time()


def aujourdhui():
    return datetime.date.fromtimestamp(maintenant())


def lire_json(chemin, defaut=None):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def lire_jsonl(chemin):
    out = []
    try:
        with open(chemin, encoding="utf-8") as f:
            for l in f:
                try:
                    x = json.loads(l)
                    if isinstance(x, dict):
                        out.append(x)
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def _chown(chemin):
    if os.environ.get("FONCTIONS_SANS_CHOWN"):
        return
    try:
        if os.geteuid() == 0 and chemin.startswith(SORTIE):
            os.chown(chemin, MEDIA_UID, MEDIA_GID)
    except OSError:
        pass


def _dossier(d):
    manquants, x = [], d
    while x and not os.path.isdir(x):
        manquants.append(x)
        x = os.path.dirname(x)
    os.makedirs(d, mode=0o755, exist_ok=True)
    for x in manquants:
        _chown(x)


def ecrire_texte(chemin, texte):
    """Écriture atomique, 644, propriétaire media sous la sortie (la page lit sous ce compte). -> taille en octets."""
    _dossier(os.path.dirname(chemin))
    tmp = "%s.tmp-%d" % (chemin, os.getpid())
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(texte)
    os.chmod(tmp, 0o644)
    _chown(tmp)
    os.replace(tmp, chemin)
    return os.path.getsize(chemin)


def ecrire_json(chemin, d, compact=True):
    return ecrire_texte(chemin, json.dumps(d, ensure_ascii=False, separators=(",", ":") if compact else None,
                                           indent=None if compact else 1) + "\n")


def sqlite_ro(chemin):
    c = sqlite3.connect("file:%s?mode=ro" % chemin, uri=True, timeout=5)
    c.row_factory = sqlite3.Row
    return c


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def jour(s):
    try:
        return datetime.date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


def date_fr(d, annee=None):
    """« 7 janvier » ; l'année est ajoutée si elle n'est pas l'année en cours (ou si annee=True)."""
    d = jour(d) if not isinstance(d, datetime.date) else d
    if not d:
        return ""
    txt = "%d%s %s" % (d.day, "er" if d.day == 1 else "", MOIS[d.month])
    if annee or (annee is None and d.year != aujourdhui().year):
        txt += " %d" % d.year
    return txt


def date_courte(d):
    d = jour(d) if not isinstance(d, datetime.date) else d
    return d.strftime("%d/%m/%Y") if d else ""


def nombre(n):
    return format(int(n or 0), ",").replace(",", "\u202f")


def duree_txt(m):
    try:
        m = int(round(float(m)))
    except (TypeError, ValueError):
        return ""
    if m <= 0:
        return ""
    h, mn = divmod(m, 60)
    return ("%d h %02d" % (h, mn)) if h else "%d min" % mn


def affiche(url, taille="w342"):
    """Affiche allégée pour le téléphone : jamais l'original (plusieurs Mo) dans une rangée."""
    if not url:
        return None
    if url.startswith("/"):
        return TMDB_IMG + taille + url
    return re.sub(r"/t/p/(original|w\d+)/", "/t/p/%s/" % taille, url)


def genres_fr(gs):
    out = []
    for g in gs or []:
        g = GENRES_FR.get(g, g)
        if g and g not in out:
            out.append(g)
    return out


def sans_annee(titre, annee):
    """« Titans (2018) » -> « Titans » quand l'année collée est bien celle du titre (coherence-20261225) ; sinon inchangé."""
    m = re.match(r"^(.*\S)\s*\((\d{4})\)$", titre or "")
    return m.group(1) if m and str(annee or "") == m.group(2) else titre


# Sagas dont le nom français ne se déduit ni des fiches en cache ni du titre des films présents (noms d'usage).
SAGAS_FR = {"Marvel Cinematic Universe": "Univers cinématographique Marvel", "The Hangover": "Very Bad Trip", "The Dark Knight": "The Dark Knight",
            "Has Fallen": "La Chute", "The Conjuring": "Conjuring", "Winx Club": "Winx Club",
            "Jurassic Park": "Jurassic Park", "Tomb Raider": "Tomb Raider", "Serial (Bad) Weddings": "Qu'est-ce qu'on a fait au Bon Dieu ?",
            "The Muppets": "Les Muppets", "Spanish Apartment Trilogy": "L'Auberge espagnole", "The Purge": "American Nightmare", "The Sticks": "Bienvenue chez les Ch'tis",
            "Gnomeo & Juliet": "Gnoméo et Juliette", "A Man and a Woman": "Un homme et une femme", "Lupin the Third": "Lupin III",
            "Horrible Bosses": "Comment tuer son boss ?", "Maleficent": "Maléfique", "March of the Penguins": "La Marche de l'empereur",
            "The Emperor's New Groove": "Kuzco", "The Jungle Bunch": "Les As de la jungle", "The Three Brothers": "Les Trois Frères",
            "Shaun the Sheep": "Shaun le mouton", "Sammy's Adventure": "Sammy", "The Swan Princess": "Le Cygne et la Princesse", "Snow Queen": "La Princesse des glaces",
            "Ride Along": "Mise à l'épreuve", "Buddies": "Les Copains"}
_VIDES = {"the", "a", "an", "le", "la", "les", "l", "un", "une", "de", "du", "des", "d", "et"}


def _racine(titre):
    """« Les Indestructibles 2 » -> « Les Indestructibles » ; « Sicario : La guerre des cartels » -> « Sicario »."""
    t = re.split(r"\s+:\s+|:\s+|\s+[-–]\s+", titre or "")[0]
    return re.sub(r"\s+(\d{1,2}|I{1,3}|IV|VI{0,3}|IX|X)$", "", t).strip()


def nom_saga(brut, cache, titres, premier=True):
    """Nom français d'une saga (coherence-20261225) : nom d'usage connu, nom français en cache, sinon le nom de Radarr s'il commence déjà un titre
    français présent, sinon la partie commune des titres français présents ; à défaut le nom de Radarr. titres : du plus ancien au plus récent ;
    premier : le film le plus ancien de la saga est chez toi (un seul volet, et pas le premier, ne donne pas son nom à la saga)."""
    net = lambda n: re.sub(r"\s*[-–]?\s*(Collection|Saga|la saga|la collection)$", "", n or "", flags=re.I).strip()
    b = net(brut) or brut
    b = SAGAS_FR.get(b, b)
    if b in SAGAS_FR.values():
        return b
    if net(cache):
        return net(cache)
    titres = [t for t in titres if t]
    nu = re.sub(r"\s*\((animated|animation|live[- ]action|reboot|tv movie|disney)\)$", "", b or "", flags=re.I)
    if not titres or any((" %s " % norm(t)).startswith(" %s " % norm(n)) for t in titres for n in (nu, re.sub(r"^The\s+", "", nu)) if norm(n)):
        return b if nu == b or not titres else nu
    if len(titres) == 1 and not premier:
        return b
    racines = [_racine(t) for t in titres]
    mots = [r.split() for r in racines]
    commun = []
    for ligne in zip(*mots):
        if len({norm(m) for m in ligne}) > 1:
            break
        commun.append(ligne[0])
    while commun and (norm(commun[-1]) in _VIDES or not norm(commun[-1])):
        commun.pop()
    r = " ".join(commun).rstrip(" ,;:'’")
    return r if len(norm(r)) >= 3 else b


# ------------------------------------------------------------------------------------------------ profils et « vu »
def profils():
    d = lire_json(os.path.join(DATA, "profils/profils.json"), {}) or {}
    ps = [p for p in d.get("profils") or [] if isinstance(p, dict) and p.get("id")]
    return ps or [{"id": "parent", "nom": "Parent", "enfant": False}, {"id": "enfants", "nom": "Enfants", "enfant": True}]


def regles():
    return [r for r in (lire_json(os.path.join(DATA, "profils/regles.json"), {}) or {}).get("regles") or []
            if isinstance(r, dict) and r.get("genre") in ("movie", "tv") and r.get("vers")]


def proprietaire(genre, tmdb, R):
    for r in R:
        if r["genre"] == genre and str(r.get("tmdb")) == str(tmdb):
            return r["vers"] if r.get("de", "parent") == "parent" else "parent"
    return "parent"


def journal():
    """Séances de la TV (comme la page : séances d'essai et profils Kodi « enfant » écartés)."""
    d, out = os.path.join(DATA, "visionnage"), []
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if n.startswith("journal-") and n.endswith(".jsonl"):
            for x in lire_jsonl(os.path.join(d, n)):
                if x.get("debut") and "enfant" not in str(x.get("profil") or "").lower() \
                        and "zz essai" not in norm(str(x.get("titre")) + " " + str(x.get("serie"))):
                    out.append(x)
    return sorted(out, key=lambda x: x["debut"])


def _attribuer(J, R):
    """Même règle que foyer.attribuer_journal de la page, sans historique de la TV (aucun choix enregistré : tout est « par défaut »)."""
    hist = lire_jsonl(os.path.join(DATA, "profils/tv-historique.jsonl"))
    hist.sort(key=lambda x: x.get("t") or 0)
    out = []
    for x in J:
        pid, par_defaut = "parent", True
        for h in hist:
            if (h.get("t") or 0) <= x["debut"]:
                pid, par_defaut = h.get("profil") or "parent", h.get("par") == "box-auto"
        if par_defaut:
            g, t = ("movie", x.get("tmdb")) if x.get("type") == "movie" else ("tv", x.get("tmdb_serie")) if x.get("type") == "episode" else (None, None)
            for r in R if g else []:
                if r["genre"] == g and str(r.get("tmdb")) == str(t) and pid == r.get("de", "parent") \
                        and (r.get("futur") or x["debut"] < (r.get("pose") or 0)):
                    pid = r["vers"]
        out.append(dict(x, qui=pid))
    return out


VUS_LOT = os.path.join(DATA, "vus-lot", "decisions")


def decisions_vus_lot():
    """« Déjà vu » en lot, une décision par fichier .json écrit par la page :
    {action vu|pas_vu, profil, films[tmdb], series[tmdb] (série entière), saga (id de sagas.json, pour mémoire)|null, quand (epoch)}.
    Appliquées dans l'ordre de « quand » ; jamais modifiées ni effacées ici."""
    out = []
    for n in sorted(os.listdir(VUS_LOT)) if os.path.isdir(VUS_LOT) else []:
        x = lire_json(os.path.join(VUS_LOT, n), None) if n.endswith(".json") else None
        if isinstance(x, dict) and x.get("action") in ("vu", "pas_vu") and isinstance(x.get("profil"), str):
            out.append(x)
    return sorted(out, key=lambda x: x.get("quand") or 0)


VU_MIN_S, VU_MIN_PART = 180, 0.20
REGLE_VUS = ("Un titre est vu par un profil s'il y a au moins une preuve : 1. la télé le compte comme lu (relevé ou sauvegarde de la box) ; 2. une séance "
             "terminée du journal, avec au moins 3 minutes ET un cinquième de la durée réellement regardés (séances du même titre additionnées) ; "
             "3. un marquage « vu » dans la page (épisode, saison ou série : les épisodes présents au moment du geste) ; 4. pour un film, une note "
             "d'au moins une étoile (la note d'une série ne dit rien de ses épisodes). Un « non vu » efface les preuves d'avant lui ; « Annuler » efface "
             "le geste annulé. Un épisode ne compte qu'une fois. Temps regardé = secondes mesurées par le journal, jamais un marquage, une note ou une "
             "durée déduite.")


def temps_mesure(x):
    """Secondes réellement regardées d'une séance du journal ; 0 pour une ligne déduite de Kodi ou un marquage (coherence-20261225)."""
    if x.get("reconstitue") or x.get("origine") == "marquage":
        return 0
    v = x.get("vu_s")
    if v is None:
        v = (x.get("fin") or x["debut"]) - x["debut"]
    return int(max(0, min(v, x["duree"] * 1.05) if x.get("duree") else v))


def _entier(v):
    try:
        return int(v) if v is not None and not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None


def series_connues():
    """-> (tmdb connus, {nom normalisé: tmdb}, {id Sonarr: tmdb}) d'après Sonarr (relevé local) et la télé (biblio-releve.json)."""
    rel = lire_json(os.path.join(DATA, "biblio-releve.json"), {}) or {}
    son = completer_ids(((lire_json(RELEVE, {}) or {}).get("sonarr") or {}).get("series") or [])
    noms = {norm(s.get("titre")): int(s["tmdb"]) for s in son if s.get("tmdb")}
    noms.update({norm(s.get("titre")): int(s["tmdb"]) for s in rel.get("series") or [] if str(s.get("tmdb") or "").isdigit()})
    return set(noms.values()), noms, {s.get("id"): int(s["tmdb"]) for s in son if s.get("tmdb")}


def completer_ids(series):
    """Séries de Sonarr sans identifiant TMDb (coherence-20261225, constat 1.6) : l'identifiant vient de la base de la télé, par l'identifiant
    TVDB (vus-anciens.json, « ids_series », tiré de la sauvegarde locale de la box) ; sinon clé de repli -TVDB (nombre négatif : jamais confondu
    avec un vrai identifiant). Rend des copies ; « id_source » = box | repli. Une série sans aucun identifiant garde tmdb 0."""
    ids = (lire_json(os.path.join(ETAT, "vus-anciens.json"), {}) or {}).get("ids_series") or {}
    out = []
    for s in series:
        if not s.get("tmdb") and s.get("tvdb"):
            t = _entier(ids.get(str(s["tvdb"])))
            s = dict(s, tmdb=t or -int(s["tvdb"]), id_source="box" if t else "repli")
        out.append(s)
    return out


def cle_serie(t):
    return "serie-tvdb-%d" % -t if t < 0 else "serie-%d" % t


def presents_par_serie(ids_sonarr):
    """{tmdb: {(s, e): état}} d'après series-releve.json (tous les épisodes connus ; présents = au_niveau | dessous)."""
    out = {}
    for sid, x in ((lire_json(os.path.join(DATA, "qualite/series-releve.json"), {}) or {}).get("series") or {}).items():
        t = ids_sonarr.get(_entier(sid))
        if t:
            for sa in x.get("saisons") or []:
                for e in sa.get("episodes") or []:
                    if sa.get("saison") is not None and e.get("e") is not None:
                        out.setdefault(t, {})[(int(sa["saison"]), int(e["e"]))] = e.get("etat")
    return out


PRESENT = ("au_niveau", "dessous")


class Vus:
    """LA fonction « vus » (coherence-20261225) : tout écran et tout calcul doit la lire, ou lire ses fichiers data/fonctions/vus/<profil>.json.
    Règle : REGLE_VUS. État par profil : {profil: {"movie:<tmdb>" | "tv:<tmdb>:<s>:<e>": "vu" | ("encours", pct, quand, reste_min)}} ;
    « tv:<tmdb> » = « vu » quand un « Déjà vu » en lot couvre tous les épisodes présents.
    preuves[profil][clé] = [{src tele|sauvegarde|journal|note|marque, t (epoch)|None, jour (date)|None}] ; temps[(profil, clé)] = secondes mesurées."""

    def __init__(self):
        self.R = regles()
        connus, noms, ids = series_connues()
        J = []
        for x in journal():                       # la série d'une séance : tmdb_serie, sinon tmdb (Kodi y met la série), sinon son nom
            if x.get("type") == "episode" and not x.get("tmdb_serie"):
                t = _entier(x.get("tmdb"))
                t = t if t in connus else noms.get(norm(x.get("serie"))) or t
                if t:
                    x = dict(x, tmdb_serie=t)
            J.append(x)
        self.J = _attribuer(J, self.R)
        self.par = {p["id"]: {} for p in profils()}
        self.preuves = {p: {} for p in self.par}
        self.quand, self.temps, self.lots = {}, {}, []
        self.episodes = presents_par_serie(ids)
        self._arrivees = self._premieres_arrivees(ids)
        self._tele()
        self._notes()
        self.entames = {}                        # {(profil, clé): {pct, t, pos, duree, reste_min}} : positions gardées, avant la règle (regle_reprise)
        self._du_debut = {}                      # {(profil, clé): epoch} : « Reprendre du début » efface la position d'avant
        self._non_vus = {}                       # {(profil, clé): epoch} : une reprise d'avant un « non vu » ne revient pas
        encours = self._journal()
        self._entames_tele()
        self._marques()
        self._profils()
        entiers = self._lots()
        self.entames = {pk: en for pk, en in self.entames.items() if en["t"] > max(self._non_vus.get(pk, 0), self._du_debut.get(pk, 0))}
        for pid, P in self.preuves.items():
            par = self.par.setdefault(pid, {})
            for k, L in P.items():
                if L:
                    par[k] = "vu"
                    j = [x["jour"] for x in L if x["jour"]]
                    if j:
                        self.quand[(pid, k)] = max(j)
            for k, (v, t) in encours.get(pid, {}).items():
                if par.get(k) != "vu" and t > self._non_vus.get((pid, k), 0):
                    par[k] = v
                    self.quand[(pid, k)] = datetime.date.fromtimestamp(t)
            for t in entiers.get(pid, ()):
                pres = self.presents(t)
                if all(par.get("tv:%d:%d:%d" % (t, s, e)) == "vu" for s, e in pres):
                    par["tv:%d" % t] = "vu"

    # -------------------------------------------------------- outils
    def presents(self, t):
        return sorted(k for k, etat in self.episodes.get(int(t), {}).items() if etat in PRESENT)

    def _preuve(self, pid, k, src, t=None, j=None):
        j = j or (datetime.date.fromtimestamp(t) if t else None)
        L = self.preuves.setdefault(pid, {}).setdefault(k, [])
        if not any(x["src"] == src and x["t"] == t and x["jour"] == j for x in L):
            L.append({"src": src, "t": t, "jour": j})

    def _premieres_arrivees(self, ids):
        """{(tmdb, s, e): epoch} des épisodes dont le premier événement connu est un import : ils n'étaient pas là avant."""
        out = {}
        for x in sorted(((lire_json(RELEVE, {}) or {}).get("historique") or {}).get("sonarr") or [], key=lambda x: (x["t"], x.get("h") or 0)):
            k = (ids.get(x.get("serie")), x.get("s"), x.get("e"))
            if k[0] and k not in out:
                out[k] = x["t"] if x.get("ev") == "import" else 0
        return out

    def _couverts(self, t, quand, saison=None):
        """Épisodes présents (hors saison 0) au moment d'un geste « série » ou « saison »."""
        return ["tv:%d:%d:%d" % (t, s, e) for s, e in self.presents(t)
                if (s == saison if saison is not None else s > 0) and self._arrivees.get((t, s, e), 0) <= (quand or 0)]

    # -------------------------------------------------------- sources
    def _tele(self):
        rel = lire_json(os.path.join(DATA, "biblio-releve.json"), {}) or {}
        self.releve_maj = rel.get("maj") or 0
        for f in rel.get("films") or []:
            if str(f.get("tmdb") or "").isdigit() and (f.get("vu") or 0) > 0:
                self._preuve(proprietaire("movie", f["tmdb"], self.R), "movie:%d" % int(f["tmdb"]), "tele", None, jour(f.get("der")))
        series = {s.get("id"): s for s in rel.get("series") or []}
        for e in rel.get("episodes") or []:
            t = _entier((series.get(e.get("s")) or {}).get("tmdb") or None)
            if t and (e.get("vu") or 0) > 0 and e.get("se") is not None and e.get("ep") is not None:
                self._preuve(proprietaire("tv", t, self.R), "tv:%d:%d:%d" % (t, int(e["se"]), int(e["ep"])), "tele", None, jour(e.get("der")))
        for pr in ((lire_json(os.path.join(ETAT, "vus-anciens.json"), {}) or {}).get("profils") or {}).values():
            for f in pr.get("films") or []:
                self._preuve(proprietaire("movie", f["tmdb"], self.R), "movie:%d" % f["tmdb"], "sauvegarde", f.get("t"), jour(f.get("quand")))
            for e in pr.get("episodes") or []:
                self._preuve(proprietaire("tv", e["tmdb_serie"], self.R), "tv:%d:%d:%d" % (e["tmdb_serie"], e["s"], e["e"]), "sauvegarde", e.get("t"), jour(e.get("quand")))

    def _notes(self):
        try:
            c = sqlite_ro(os.path.join(DATA, "notes.db"))
            for r in c.execute("select * from notes"):
                if r["genre"] == "movie" and r["tmdb"] and (r["etoiles"] or 0) >= 1 and r["profil"] in self.par:
                    self._preuve(r["profil"], "movie:%d" % int(r["tmdb"]), "note", r["quand"] if "quand" in r.keys() else None)
            c.close()
        except sqlite3.Error:
            pass

    def _journal(self):
        par, encours = {}, {}
        for x in self.J:
            if x.get("type") == "movie" and x.get("tmdb"):
                k = "movie:%d" % int(x["tmdb"])
            elif x.get("type") == "episode" and x.get("tmdb_serie") and x.get("s") is not None and x.get("e") is not None:
                k = "tv:%d:%d:%d" % (int(x["tmdb_serie"]), int(x["s"]), int(x["e"]))
            else:
                continue
            par.setdefault((x["qui"], k), []).append(x)
        for (pid, k), L in par.items():
            self.temps[(pid, k)] = n = sum(temps_mesure(x) for x in L)
            duree = max((x.get("duree") or 0) for x in L)
            for x in L:
                t = x.get("fin") or x["debut"]
                if x.get("termine") and x.get("reconstitue"):          # état « lu » de la télé après une absence, ou marquage
                    self._preuve(pid, k, "marque" if x.get("origine") == "marquage" else "tele", t)
                elif x.get("termine") and n >= VU_MIN_S and n >= VU_MIN_PART * duree:
                    self._preuve(pid, k, "journal", t)
            x = max(L, key=lambda x: x.get("fin") or x["debut"])
            self._entame(pid, k, x.get("fin") or x["debut"], x.get("pos_fin"), x.get("duree"), bool(x.get("termine")))
            if not x.get("termine") and x.get("duree"):
                pct = max(1, min(99, int(100 * (x.get("pos_fin") or 0) / x["duree"])))
                t = x.get("fin") or x["debut"]
                encours.setdefault(pid, {})[k] = (("encours", pct, datetime.date.fromtimestamp(t).isoformat(),
                                                   round(max(0, (x["duree"] - (x.get("pos_fin") or 0)) / 60.0))), t)
        return encours

    def _entame(self, pid, k, t, pos, duree, termine=False):
        """La position la plus récente d'un titre gagne, télé ou journal ; une séance terminée efface les positions d'avant elle."""
        a = self.entames.get((pid, k))
        if a and a["t"] > t:
            return
        pos, duree = pos or 0, duree or 0
        self.entames[(pid, k)] = {"pct": 100 if termine or not duree else int(100 * pos / duree), "t": int(t), "pos": int(pos), "duree": int(duree),
                                  "reste_min": max(1, round((duree - pos) / 60))}

    def _entames_tele(self):
        """Positions gardées par la télé (sauvegarde locale de la box) : au profil de la dernière séance du titre, sinon à son propriétaire."""
        qui = {}
        for x in self.J:
            t = x.get("tmdb") if x.get("type") == "movie" else x.get("tmdb_serie") if x.get("type") == "episode" else None
            if t:
                qui[(x["type"], int(t))] = x["qui"]
        for pr in ((lire_json(os.path.join(ETAT, "vus-anciens.json"), {}) or {}).get("profils") or {}).values():
            for x in pr.get("entames") or []:
                film = "tmdb_serie" not in x
                t = x["tmdb"] if film else x["tmdb_serie"]
                pid = qui.get(("movie" if film else "episode", t)) or proprietaire("movie" if film else "tv", t, self.R)
                if pid in self.par:
                    self._entame(pid, "movie:%d" % t if film else "tv:%d:%d:%d" % (t, x["s"], x["e"]), x["t"], x["pos"], x["duree"])

    def _marques(self):
        """Gestes de la page appliqués sur la télé (vus.db, profil Parent), toutes portées."""
        try:
            c = sqlite_ro(os.path.join(DATA, "vus.db"))
            A = [dict(r) for r in c.execute("select * from actions order by id") if r["etat"] == "faite" and r["tmdb"]]
            c.close()
        except sqlite3.Error:
            return
        annulees = {a.get("ref") for a in A if a["action"] == "restaurer" and a.get("ref")}
        P = self.preuves.setdefault("parent", {})
        for a in A:
            t, q0, q1 = int(a["tmdb"]), a["quand"] or 0, a["fait_quand"] or a["quand"] or 0
            if a["genre"] == "movie":
                ks = ["movie:%d" % t]
            elif a["portee"] == "episode" and a["saison"] is not None and a["episode"] is not None:
                ks = ["tv:%d:%d:%d" % (t, a["saison"], a["episode"])]
            elif a["portee"] in ("saison", "serie"):
                ks = self._couverts(t, q1, a["saison"] if a["portee"] == "saison" else None)
            else:
                continue
            annulee = a.get("id") in annulees
            du_geste = lambda x: x["src"] in ("tele", "sauvegarde") and (q0 - 120 <= x["t"] <= q1 + 120 if x["t"] else x["jour"] == datetime.date.fromtimestamp(q1))
            for k in ks:
                L = P.get(k) or []
                if a["action"] == "vu":           # la télé date le geste comme une lecture : cette date-là n'est pas une preuve à part
                    P[k] = [x for x in L if not du_geste(x)]
                    if not annulee:
                        self._preuve("parent", k, "marque", q1)
                elif a["action"] == "debut" and not annulee:
                    self._du_debut[("parent", k)] = q1
                elif a["action"] == "nonvu" and not annulee:
                    self._non_vus[("parent", k)] = q1
                    P[k] = [x for x in L if (x["src"] == "tele" and x["t"] is None and self.releve_maj > q1) or (x["t"] or 0) > q1]

    def _profils(self):
        for p in self.par:
            if p != "parent":
                for k, v in (lire_json(os.path.join(DATA, "profils/vus-%s.json" % p), {}) or {}).items():
                    if v == "vu":
                        self._preuve(p, k, "marque")
                    else:
                        self.preuves[p].pop(k, None)
                        self._non_vus[(p, k)] = maintenant()

    def _lots(self):
        entiers = {}
        for x in decisions_vus_lot():
            pid, q = x["profil"], x.get("quand")
            if pid not in self.par:
                continue
            films = ["movie:%d" % int(t) for t in x.get("films") or [] if str(t).isdigit()]
            series = [int(t) for t in x.get("series") or [] if str(t).isdigit()]
            for k in films + [k for t in series for k in self._couverts(t, q or maintenant())]:
                if x["action"] == "vu":
                    self._preuve(pid, k, "marque", q)
                else:
                    self.preuves[pid].pop(k, None)
                    self._non_vus[(pid, k)] = q or maintenant()
            for t in series:
                (entiers.setdefault(pid, set()).add if x["action"] == "vu" else entiers.setdefault(pid, set()).discard)(t)
            self.lots.append(dict(x, n=len(films) + len(series)))
        return entiers

    # -------------------------------------------------------- lecture
    def vu(self, pid, genre, tmdb):
        return self.par.get(pid, {}).get("%s:%s" % ("movie" if genre == "movie" else "tv", tmdb)) == "vu"

    def etat(self, pid, k):
        return self.par.get(pid, {}).get(k)

    def films_vus(self, pid):
        """{tmdb: date (texte ISO, "" si inconnue)} des films vus d'un profil."""
        return {int(k[6:]): (self.quand[(pid, k)].isoformat() if (pid, k) in self.quand else "")
                for k, v in self.par.get(pid, {}).items() if v == "vu" and k.startswith("movie:")}

    def derniere_lecture(self, pid, k):
        """(jour, epoch|None) de la dernière lecture réelle (journal ou télé, jamais un marquage) ; (None, None) sinon."""
        L = [x for x in self.preuves.get(pid, {}).get(k) or [] if x["src"] in ("journal", "tele", "sauvegarde") and x["jour"]]
        if not L:
            return None, None
        j = max(x["jour"] for x in L)
        return j, max((x["t"] or 0) for x in L if x["jour"] == j) or None


# ------------------------------------------------------------------------------------------------ règle Enfants
def exclusions():
    x = lire_json(os.path.join(DATA, "enfants-exclusions.json"), {}) or {}
    out = {"movie": set(), "tv": set(), "motifs": [norm(m) for m in x.get("motifs") or [] if norm(m)]}
    for g in ("movie", "tv"):
        v = x.get(g) or {}
        for t in (v if isinstance(v, (list, dict)) else []):
            try:
                out[g].add(int(t))
            except (TypeError, ValueError):
                pass
    return out


def pour_enfants(genre, tmdb, titre, genres, certif, langue, EX):
    """Vrai seulement si la classification est connue et adaptée (au plus « 12 ans »), sans genre sombre, familial ou animation
    non japonaise, et hors de la liste d'exclusion de la page."""
    c = (certif or "").strip().lower()
    if not c or c in CERTIF_ADULTE or c not in CERTIF_OK:
        return False
    try:
        if int(tmdb) in EX[genre]:
            return False
    except (TypeError, ValueError, KeyError):
        pass
    n = " %s " % norm(titre)
    if any(" %s " % m in n for m in EX["motifs"]):
        return False
    g = {norm(x) for x in genres or []}
    if g & GENRES_SOMBRES:
        return False
    if g & {"familial", "family", "kids", "enfants"}:
        return True
    return bool(g & {"animation", "anime"}) and langue != "ja"


# ------------------------------------------------------------------------------------------------ paliers d'image et de son
PALIERS_IMAGE = [(6, "4K Dolby Vision"), (5, "4K HDR"), (4, "4K"), (3, "HD 1080p"), (2, "HD 720p"), (1, "Définition standard"), (0, "Non mesurée")]
PALIERS_SON = [(5, "Atmos ou DTS:X sans perte"), (4, "Sans perte"), (3, "Atmos compressé"), (2, "Multicanal 5.1 ou plus"), (1, "Stéréo ou mono"), (0, "Non mesuré")]
LIB_IMAGE, LIB_SON = dict(PALIERS_IMAGE), dict(PALIERS_SON)


def palier_image(hauteur, dv=False, hdr=False):
    if not hauteur:
        return 0
    if hauteur >= 1200:   # une image 4K large, sans ses bandes noires, fait 1608 à 1920 lignes ; une 1080p jamais plus de 1088
        return 6 if dv else 5 if hdr else 4
    return 3 if hauteur >= 1000 else 2 if hauteur >= 700 else 1


def palier_son(codec, canaux=None):
    t = (codec or "").lower()
    if not t:
        return 0
    if ("truehd" in t and "atmos" in t) or re.search(r"dts[ .:_-]?x\b", t):
        return 5
    if "truehd" in t or "dts-hd ma" in t or "flac" in t or "pcm" in t or "sans perte" in t:
        return 4
    if "atmos" in t:
        return 3
    try:
        c = float(canaux) if canaux is not None else float((re.findall(r"(\d(?:\.\d)?)\s*$", t) or ["0"])[0])
    except ValueError:
        c = 0
    return 2 if c >= 5 else 1


def hauteur_de(texte):
    m = re.search(r"(\d{3,4})p", texte or "")
    if m:
        return int(m.group(1))
    q = (texte or "").lower()
    return 2160 if "2160" in q or "4k" in q else 0


def hauteur_de_resolution(res):
    """« 1920x800 » (largeur x hauteur mesurées) -> hauteur de la CLASSE de définition (2160, 1080, 720 ou la hauteur réelle en SD) ;
    une image large et basse (cinémascope) est classée par sa largeur. 0 si illisible (chantiers-fond-20261225)."""
    m = re.match(r"^\s*(\d{2,5})\s*x\s*(\d{2,5})\s*$", str(res or ""))
    if not m:
        return 0
    w, h = int(m.group(1)), int(m.group(2))
    if w >= 3200 or h >= 1800:
        return 2160
    if w >= 1700 or h >= 1000:
        return 1080
    if w >= 1200 or h >= 700:
        return 720
    return h


def libelle_qualite(pi, ps, remux=False):
    t = LIB_IMAGE.get(pi, "")
    if remux and pi >= 3:
        t += " · disque d'origine"
    if ps:
        t += " · " + SON_COURT[ps]
    return t


SON_COURT = {5: "son Atmos ou DTS:X sans perte", 4: "son sans perte", 3: "son Atmos compressé", 2: "son 5.1", 1: "son stéréo", 0: "son non mesuré"}


# ---------------------------------------------------------------- affiches locales (point 2 du 25/12, nuit)
_CLE_TITRE = re.compile(r"^(film-|serie-|serie-tvdb-)\d+$")


def url_image(nom):
    """Adresse d'une image locale d'après son nom de fichier (ou une ancienne adresse) : un seul préfixe, URL_IMAGES."""
    return URL_IMAGES + os.path.basename(nom) if isinstance(nom, str) and nom else None


def affiches_locales():
    """Clés (film-|serie-<tmdb>) des titres qui ont une affiche locale, d'après images.json (images.py). Fichier absent : ensemble vide."""
    t = (lire_json(os.path.join(SORTIE, "images.json"), {}) or {}).get("titres")
    return {c for c, x in t.items() if isinstance(x, dict) and x.get("affiche")} if isinstance(t, dict) else set()


def _cle_carte(d):
    if isinstance(d.get("cle"), str) and _CLE_TITRE.match(d["cle"]):
        return d["cle"]
    for k in ("affiche_tmdb", "tmdb"):
        t = d.get(k)
        if isinstance(t, int) and not isinstance(t, bool):
            g = "movie" if k == "affiche_tmdb" else d.get("genre", "movie")     # volet de saga : pas de genre, c'est un film
            if g in ("movie", "tv"):
                return "%s-%d" % ("film" if g == "movie" else "serie", t)
    return None


def poser_affiches(o, locales, en_service=None):
    """Parcourt une sortie et complète chaque carte qui porte `affiche` (texte ou null) : `affiche_distante` = l'adresse d'origine,
    `affiche_locale` = {petite (185 px), grande (342 px)} si le titre a une affiche locale, sinon null ; `affiche` ne change (-> grande
    locale) que si la route d'images est en service. Jamais un champ changé de type. -> nombre de cartes complétées."""
    en_service = AFFICHES_LOCALES_EN_SERVICE if en_service is None else en_service
    n = 0
    if isinstance(o, dict):
        if "affiche" in o and "affiche_distante" not in o and (o["affiche"] is None or isinstance(o["affiche"], str)):
            cle = _cle_carte(o)
            if cle:
                loc = {"petite": "%s%s-affiche-185.webp" % (URL_IMAGES, cle), "grande": "%s%s-affiche-342.webp" % (URL_IMAGES, cle)} if cle in locales else None
                o["affiche_distante"] = o["affiche"]
                o["affiche_locale"] = loc
                if loc and en_service:
                    o["affiche"] = loc["grande"]
                n += 1
        for v in o.values():
            if isinstance(v, (dict, list)):
                n += poser_affiches(v, locales, en_service)
    elif isinstance(o, list):
        for v in o:
            if isinstance(v, (dict, list)):
                n += poser_affiches(v, locales, en_service)
    return n
