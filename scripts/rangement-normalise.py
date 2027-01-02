#!/usr/bin/env python3
"""rangement-normalise.py (rangement-normalise-20261229) : CONTRÔLEUR du rangement des films et des séries, pour que Kodi les indexe bien.
Il PROPOSE ; il ne déplace, ne renomme et n'écrit RIEN sur les médias. La règle est décrite dans plan/rangement-normalise-20261229/REGLE.md.

usage : rangement-normalise.py --racine DOSSIER [--type films|series] [--racine …] [--simuler] [--sortie DOSSIER]
        rangement-normalise.py --liste INVENTAIRE.json [--simuler] [--sortie DOSSIER]
  --racine   dossier à contrôler (répétable). Sans --type : un dossier nommé Films/movies est un dossier de films, Séries/Series/tv
             un dossier de séries ; sinon ses sous-dossiers de ces noms sont contrôlés (un niveau de plus au besoin), le reste est compté
             « hors source ».
  --liste    inventaire d'une box, format version 1 : {"version": 1, "disques": [{"nom", "uuid", "systeme", "fichiers": [{"chemin", "taille"}]}]}
             (chemins RELATIFS à la racine du disque). Rien n'est lu sur la box : seul ce fichier.
  --simuler  le seul mode (implicite). Il n'existe AUCUN mode d'écriture sur les médias : --appliquer est refusé (code 2).
  --sortie   où écrire PROPOSITIONS.json et CHOIX.md (défaut : plan/rangement-normalise-20261229/ du dépôt). Refusé dans une racine
             contrôlée et sous /srv/media, /mnt, /var/media.

Classes : conforme | renommable (sans doute) | ambigu | non-reconnu | tolere. CHOIX.md liste les propositions à cocher, TOUTES décochées.
Garde-fous : noms et tailles seulement (lstat, jamais le contenu) ; un lien n'est jamais suivi (ni /mnt/debrid ni ailleurs : sa cible est lue
comme un texte, rien n'est ouvert) ; dossiers cachés et dossiers système ignorés ; refus entre 02:30 et 04:45, bornes comprises (code 4).
Variable d'essai : RANGEMENT_HEURE (« HH:MM » imposée).
Codes : 0 fait ; 1 erreur ; 2 usage ; 4 plage horaire interdite.
Essais : python3 -I scripts/tests/rangement-normalise-test.py"""
import datetime, hashlib, json, os, re, stat, sys, unicodedata
from collections import Counter, defaultdict

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(ICI)
SORTIE_DEFAUT = os.path.join(PILE, "plan", "rangement-normalise-20261229")
INTERDIT = ((2, 30), (4, 45))
INTERDITS_SORTIE = ("/srv/media", "/mnt", "/var/media")
DOSSIER_SAISON = "Season %02d"           # nomenclature réelle de Sonarr (seasonFolderFormat « Season {season:00} »), voir REGLE.md
DOSSIER_SPECIAUX = "Specials"            # specialsFolderFormat de Sonarr
CHEMIN_MAX = 240                         # caractères depuis la racine du disque (MAX_PATH 260 - « X:\ » - marge des voisins « .fr.forced.srt »)
COMPOSANTE_MAX = 255                     # unités UTF-16 par composante (NTFS et exFAT)
VIDEOS = (".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".m2ts", ".mpg", ".mpeg", ".webm", ".flv", ".iso", ".vob", ".divx", ".ogm")
SOUS_TITRES = (".srt", ".ass", ".ssa", ".sub", ".idx", ".sup", ".vtt")
IMAGES = (".jpg", ".jpeg", ".png", ".tbn", ".webp")
NOMS_FILMS = {"films", "movies", "film"}
NOMS_SERIES = {"series", "tv", "tvshows", "trident-series"}
IGNORES = {"$recycle.bin", "system volume information", "found.000", "lost+found", "@eadir", "#recycle"}
RESERVES = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % i for i in range(1, 10)} | {"LPT%d" % i for i in range(1, 10)}
CLASSES = ("conforme", "renommable", "ambigu", "non-reconnu", "tolere", "dcp")   # dcp-20270102 : « dcp » = un DCP proposé en bloc
ANNEE_MAX = datetime.date.today().year + 1

RX_FILM = re.compile(r"^(?P<titre>.+?) \((?P<annee>(?:19|20)\d\d)\)(?: \{(?P<base>tmdb|imdb|tvdb)-(?P<num>\w+)\})?"
                     r"(?: - Version (?P<version>[^/]+)| \((?P<version2>Version [^)]+)\))?$")
RX_ID = re.compile(r"\{(tmdb|tvdb|imdb)-(\w+)\}", re.I)
RX_EDITION_MARQUE = re.compile(r"\{edition-([^}]+)\}", re.I)
EDITIONS = [(re.compile(p, re.I), e) for p, e in (
    (r"(?<![a-z])imax(?![a-z])", "IMAX"), (r"extended|version[ ._-]longue|(?<![a-z])longue(?![a-z])", "Extended"),
    (r"director'?s?[ ._-]?cut|version[ ._-]du[ ._-]r[ée]alisateur", "Directors Cut"), (r"(?<![a-z])unrated(?![a-z])", "Unrated"),
    (r"(?<![a-z])uncut(?![a-z])", "Uncut"), (r"theatrical|version[ ._-]cin[ée]ma", "Theatrical"), (r"final[ ._-]cut", "Final Cut"),
    (r"remaster(?:ed|is[ée]e?)?", "Remastered"))]
RX_TECH = re.compile(r"(?:^|(?<=[ ._\-(\[]))(2160p|1080[pi]|720p|576p|480p|4k|uhd|hdr\d*|bluray|blu-ray|bdrip|brrip|dvdrip|dvd|webrip|web-?dl|"
                     r"web|hdtv|sdtv|remux|x264|x265|h\.?264|h\.?265|hevc|avc|xvid|divx|aac|ac3|eac3|dts|truehd|atmos|multi|vff|vfq|vf2|vf|"
                     r"vostfr|vo|french|truefrench|subfrench|vfi|10bit|8bit)(?=$|[ ._\-)\]])", re.I)
RX_EPISODE = re.compile(r"(?<![a-z0-9])s(\d{1,3})[ ._-]?e(\d{1,4})((?:[ ._-]?-?[ ._-]?e\d{1,4})*)(?![0-9])", re.I)
RX_EPISODE_X = re.compile(r"(?<![a-z0-9])(\d{1,2})x(\d{1,3})(?![0-9p])", re.I)
RX_EPISODE_MOT = re.compile(r"(?:^|[ ._-])(?:[ée]pisode|episode|ep)[ ._-]?(\d{1,3})(?![0-9])", re.I)
RX_ABSOLU = re.compile(r"(?:^|[ ._\-\]])(?:-\s*)?(\d{2,4})(?=$|[ ._\-\[(])")
RX_SAISON = re.compile(r"(?:^|[ ._-])(?:season|saison|series|staffel|temporada|s)[ ._-]*(\d{1,3})(?:$|[ ._-])", re.I)
# dossier de bonus (nom entier, ou « Season 2 Extras ») ; vidéo de bonus (mot dans le nom, hors du titre du film : « Extra » peut être un titre)
RX_BONUS_DOSSIER = re.compile(r"(?:.*[ ._-])?(?:extras?|bonus|featurettes?|trailers?|bandes?[ ._-]annonces?|making[ ._-]?of|behind[ ._-]the[ ._-]scenes|"
                              r"deleted[ ._-]scenes|interviews?|shorts|scenes|samples?|others?|suppl[ée]ments?)", re.I)
RX_BONUS = re.compile(r"(?:^|[ ._\-\[])(bonus|featurettes?|making[ ._-]?of|behind[ ._-]the[ ._-]scenes|deleted[ ._-]scenes|trailer|"
                      r"bande[ ._-]annonce|teaser|sample)(?:$|[ ._\-\]])", re.I)
# Règle d'empilement de Kodi (moviestacking par défaut) : « cd1 », « dvd2 », « part3 », « pt1 », « disc2 », « disk1 », chiffres ou a-d
# (un séparateur avant le mot et une fin de mot après la marque : « Captain » n'est pas « pt a »)
RX_PILE = [re.compile(r"^(.*?)([ _.-]+(?:cd|dvd|p(?:ar)?t|dis[ck])[ _.-]*[0-9]+)(?![0-9a-z])(.*?)$", re.I),
           re.compile(r"^(.*?)([ _.-]+(?:cd|dvd|p(?:ar)?t|dis[ck])[ _.-]*[a-d])(?![0-9a-z])(.*?)$", re.I)]
RX_PERSO = re.compile(r"^\d{4}-\d{2}-\d{2}[ _]\d{2}[.h:]\d{2}|^(?:IMG|VID|MVI|DSC|MOV|GOPR|PXL)[_-]?\d{3,}", re.I)   # vidéo personnelle datée
RX_PARTIE = re.compile(r"^(.*?)[ ._-]*(?:partie|volet|vol\.?|volume|tome|chapitre)[ ._-]*(\d{1,2}|[ivx]{1,4})(?![0-9a-z])(.*)$", re.I)
RX_LANGUE_ST = re.compile(r"^\.(?P<langue>[a-z]{2,3}(?:-[a-z]{2})?)(?P<drapeaux>(?:\.(?:forced|sdh|hi|cc|default|force|forcé))*)$", re.I)


def _dcp():
    """dcp-20270102 : scripts/dcp.py (nom DCI) et disques.py (DCP reconnu par les noms), chargés à la demande."""
    sys.path.insert(0, ICI)
    import dcp
    return dcp


class Usage(Exception):
    pass


class Heure(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------------------- outils
def nfc(t):
    return unicodedata.normalize("NFC", str(t or ""))


def cle_titre(t):
    """Forme de comparaison : sans accents, sans casse, sans ponctuation, « & » = « and »."""
    t = unicodedata.normalize("NFKD", nfc(t).replace("&", " and ").replace("’", "'"))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^0-9a-z]+", "", t)


def nom_sur(t):
    """Nom accepté à la fois par NTFS (windows_names) et par exFAT : \\ / : * ? \" < > | et caractères de contrôle remplacés, point ou espace final
    retiré, nom réservé de Windows (CON, NUL, COM1…) suffixé d'un « _ »."""
    t = nfc(t).replace("’", "'")
    t = re.sub(r"\s*:\s+", " - ", t).replace(":", "-")
    t = re.sub(r"(?<=\d)\s*/\s*(?=\d)", " sur ", t)
    t = re.sub(r"[/\\]", "-", t).replace("*", "-")
    t = re.sub(r'[<>|"?\x00-\x1f\x7f]', "", t)
    t = re.sub(r"[\uf001-\uf0ff]", "", t)                      # substituts SMB/Mac (U+F0xx) d'un caractère interdit ou d'un espace final
    t = re.sub(r"\s+", " ", t).strip(" .")
    tete = t.split(".")[0].strip().upper()
    if tete in RESERVES:
        t = t.split(".")[0].strip() + "_" + t[len(t.split(".")[0]):]
    return t


def defauts_nom(nom):
    """Liste des défauts d'une composante de chemin au regard de NTFS et d'exFAT."""
    d = []
    if re.search(r'[\\:*?"<>|\x00-\x1f\x7f]', nom):
        d.append("caractère interdit en NTFS/exFAT")
    if nom != nom.rstrip(" ."):
        d.append("point ou espace final")
    if re.search(r"[\uf001-\uf0ff]", nom):
        d.append("caractère de substitution SMB/Mac (U+F0xx, en fait un caractère interdit ou un espace final)")
    if nom.split(".")[0].strip().upper() in RESERVES:
        d.append("nom réservé de Windows")
    if len(nom.encode("utf-16-le")) // 2 > COMPOSANTE_MAX:
        d.append("composante de plus de %d caractères" % COMPOSANTE_MAX)
    return d


def heure_interdite():
    h = os.environ.get("RANGEMENT_HEURE")
    if h:
        hh, mm = (int(x) for x in h.split(":"))
    else:
        n = datetime.datetime.now()
        hh, mm = n.hour, n.minute
    return INTERDIT[0] <= (hh, mm) <= INTERDIT[1]


def edition_de(texte):
    m = RX_EDITION_MARQUE.search(texte)
    if m:
        return m.group(1).strip()
    for rx, e in EDITIONS:
        if rx.search(texte):
            return e
    return None


def base_ext(nom):
    i = nom.rfind(".")
    return (nom[:i], nom[i:].lower()) if i > 0 else (nom, "")


def lire_film(nom):
    """Titre et année tirés d'un nom libre -> (titre, année, sûr) ou None. « sûr » : année entre parenthèses ou crochets, ou suivie
    d'étiquettes de version ; une année nue en fin de nom peut faire partie du titre (« … 1984 ») : pas sûr."""
    n = nfc(nom)
    n = RX_ID.sub(" ", RX_EDITION_MARQUE.sub(" ", n))
    if " " not in n.strip() or re.search(r"\.(?:19|20)\d\d\.", n):
        n = re.sub(r"[._]+", " ", n)
    n = re.sub(r"\s+", " ", n).strip()
    candidats = list(re.finditer(r"(?:^|(?<=[ (\[]))(?P<a>(?:19|20)\d\d)(?=$|[ )\]])", n))
    for m in reversed(candidats):
        a = int(m.group("a"))
        titre = n[:m.start()].rstrip(" -([").strip()
        if not titre or a > ANNEE_MAX:
            continue
        titre = re.sub(r"^\[[^\]]*\]\s*", "", titre).strip(" -")
        if not titre:
            continue
        reste = n[m.end():].lstrip(")] ").strip()
        avant = n[m.start() - 1] if m.start() > 0 else ""
        sur = avant in "(["                                 # une année suivie d'étiquettes (nom de version) reste à vérifier
        return nom_sur(titre), a, sur
    return None


def pile_de(stem):
    """(préfixe, marque) si le nom suit la règle d'empilement de Kodi, sinon None."""
    for rx in RX_PILE:
        m = rx.match(stem)
        if m and m.group(1).strip(" ._-"):
            return m.group(1), m.group(2).strip(" ._-")
    return None


def cle_element(*parts):
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:8]


# ---------------------------------------------------------------------------------------------------------------------------- inventaire
def inventorier(racine):
    """Parcours SANS suivre les liens : noms, tailles (lstat) et cible des liens lue comme un texte. Dossiers cachés et système ignorés."""
    entrees, ignores = [], 0
    pile = [""]
    while pile:
        rel = pile.pop()
        try:
            it = sorted(os.scandir(os.path.join(racine, rel) if rel else racine), key=lambda e: e.name)
        except OSError:
            continue
        for e in it:
            nom = nfc(e.name)
            if nom.startswith(".") or nom.casefold() in IGNORES:
                ignores += 1
                continue
            r = rel + "/" + nom if rel else nom
            try:
                st = os.lstat(e.path)
            except OSError:
                continue
            if stat.S_ISLNK(st.st_mode):
                try:
                    cible = os.readlink(e.path)
                except OSError:
                    cible = "?"
                entrees.append({"chemin": r, "lien": cible})
            elif stat.S_ISDIR(st.st_mode):
                entrees.append({"chemin": r, "dossier": True})
                pile.append(r)
            elif stat.S_ISREG(st.st_mode):
                entrees.append({"chemin": r, "taille": st.st_size})
    return entrees, ignores


def lire_liste(chemin):
    with open(chemin, encoding="utf-8") as f:
        d = json.load(f)
    if not isinstance(d, dict) or d.get("version") != 1 or not isinstance(d.get("disques"), list):
        raise Usage("inventaire de box : format version 1 attendu ({\"version\": 1, \"disques\": [...]})")
    disques = []
    for i, dq in enumerate(d["disques"]):
        entrees, dossiers = [], set()
        for f in dq.get("fichiers") or []:
            c = nfc(f.get("chemin") or "").strip("/")
            if not c or f.get("chemin", "").startswith("/") or ".." in c.split("/"):
                raise Usage("inventaire de box : chemin non relatif refusé (%r)" % f.get("chemin"))
            parts = c.split("/")
            if any(p.startswith(".") or p.casefold() in IGNORES for p in parts):
                continue
            for k in range(1, len(parts)):
                dossiers.add("/".join(parts[:k]))
            e = {"chemin": c, "taille": f.get("taille")}
            if f.get("lien"):
                e = {"chemin": c, "lien": f["lien"]}
            entrees.append(e)
        entrees += [{"chemin": x, "dossier": True} for x in sorted(dossiers)]
        disques.append({"nom": dq.get("nom") or "disque-%d" % (i + 1), "uuid": dq.get("uuid"), "systeme": dq.get("systeme"),
                        "entrees": entrees, "box": True})
    return disques


# ---------------------------------------------------------------------------------------------------------------------------- arbre
class Arbre:
    def __init__(self, entrees):
        self.fichiers, self.liens, self.dossiers = {}, {}, set()
        self.enfants = defaultdict(list)
        for e in entrees:
            c = e["chemin"]
            p = os.path.dirname(c)
            if e.get("dossier"):
                self.dossiers.add(c)
            elif "lien" in e:
                self.liens[c] = e["lien"]
            else:
                self.fichiers[c] = e.get("taille")
            self.enfants[p].append(c)
        for c in list(self.fichiers) + list(self.liens):          # dossiers implicites
            p = os.path.dirname(c)
            while p and p not in self.dossiers:
                self.dossiers.add(p)
                self.enfants[os.path.dirname(p)].append(p)
                p = os.path.dirname(p)

    def sous(self, rel):
        return [c for c in self.enfants.get(rel, [])]

    def sous_dossiers(self, rel):
        return sorted(c for c in self.sous(rel) if c in self.dossiers)

    def fichiers_de(self, rel):
        return sorted(c for c in self.sous(rel) if c in self.fichiers or c in self.liens)

    def tout_sous(self, rel):
        pre = rel + "/" if rel else ""
        return [c for c in list(self.fichiers) + list(self.liens) if c.startswith(pre)]


def est_video(c):
    return base_ext(os.path.basename(c))[1] in VIDEOS


def est_st(c):
    return base_ext(os.path.basename(c))[1] in SOUS_TITRES


def est_lien_debrid(cible):
    return "/mnt/debrid" in (cible or "") or "/debrid/" in (cible or "")


# ---------------------------------------------------------------------------------------------------------------------------- contrôle
class Controle:
    def __init__(self, disque, prefixe):
        self.disque, self.prefixe, self.elements = disque, prefixe, []
        self.films, self.series, self.episodes = [], [], defaultdict(list)

    def ajouter(self, type_, ancien, classe, raison, nouveau=None, fiche=None, voisins=None, taille=None, lien=None, **extra):
        e = {"cle": cle_element(self.disque, ancien, nouveau or ""), "disque": self.disque, "type": type_, "ancien": ancien,
             "nouveau": nouveau, "classe": classe, "raison": raison, "fiche_a_ecrire": fiche or [], "voisins": voisins or []}
        if taille is not None:
            e["taille"] = taille
        if lien is not None:
            e["lien"] = lien
        e.update(extra)
        self.elements.append(e)
        return e

    def longueur(self, rel):
        return len(self.prefixe + rel)


def voisins_de(arbre, video, nouveau):
    """Fichiers qui accompagnent la vidéo (même dossier, nom qui commence par son nom) -> [[ancien, nouveau]]."""
    d, stem = os.path.dirname(video), base_ext(os.path.basename(video))[0]
    nd, nstem = os.path.dirname(nouveau), base_ext(os.path.basename(nouveau))[0]
    out = []
    for c in arbre.fichiers_de(d):
        b = os.path.basename(c)
        if c != video and b.startswith(stem) and b[len(stem):len(stem) + 1] in (".", "-") and not est_video(c):
            n = (nd + "/" if nd else "") + nstem + b[len(stem):]
            if n != c:
                out.append([c, n])
    return out


def fiche_film(arbre, video, dossier_ok):
    d, stem = os.path.dirname(video), base_ext(os.path.basename(video))[0]
    noms = {os.path.basename(c).lower() for c in arbre.fichiers_de(d)}
    manque = []
    if (stem + ".nfo").lower() not in noms and ("movie.nfo" not in noms or not dossier_ok):
        manque.append("nfo (TMDb)")
    if not any(n in noms for n in ([(stem + "-poster" + x).lower() for x in IMAGES] + (["poster" + x for x in IMAGES] + ["folder" + x for x in IMAGES] if dossier_ok else []))):
        manque.append("poster")
    if not any(n in noms for n in ([(stem + "-fanart" + x).lower() for x in IMAGES] + (["fanart" + x for x in IMAGES] if dossier_ok else []))):
        manque.append("fanart")
    return manque


def nom_film(titre, annee, edition=None, marque=None):
    n = "%s (%d)" % (nom_sur(titre), annee)
    if edition:
        n += " {edition-%s}" % edition
    if marque:
        n += " " + marque
    return n


def controler_films(C, arbre, base):
    """base : chemin relatif du dossier de films dans l'arbre ('' = racine)."""
    pre = base + "/" if base else ""
    videos = [c for c in arbre.tout_sous(base) if est_video(c)]
    par_dossier = defaultdict(list)
    for v in videos:
        par_dossier[os.path.dirname(v)].append(v)
    for d, vs in sorted(par_dossier.items()):
        rel_d = d[len(pre):] if d.startswith(pre) else ("" if d == base else d)
        parts = rel_d.split("/") if rel_d else []
        if any(RX_BONUS_DOSSIER.fullmatch(p.strip()) for p in parts):
            for v in vs:
                C.ajouter("film", v, "tolere", "bonus ou supplément (dossier « %s ») : hors de la règle, Kodi ne doit pas en faire un film" % parts[-1],
                          taille=arbre.fichiers.get(v))
            continue
        fd = RX_FILM.match(nfc(parts[-1])) if parts else None
        coeur_d = "%s (%s)" % (fd.group("titre"), fd.group("annee")) if fd else ""

        def bonus(v):
            st_ = nfc(base_ext(os.path.basename(v))[0])
            if coeur_d and st_.casefold().startswith(coeur_d.casefold()):
                st_ = st_[len(coeur_d):]
            return bool(RX_BONUS.search(st_))
        principaux = [v for v in vs if not bonus(v) and not RX_PERSO.match(os.path.basename(v))]
        for v in vs:
            if RX_PERSO.match(os.path.basename(v)):
                C.ajouter("film", v, "tolere", "vidéo personnelle (nom daté d'un appareil) : hors de la règle, pas un film à identifier",
                          taille=arbre.fichiers.get(v))
            elif v not in principaux:
                C.ajouter("film", v, "tolere", "bande-annonce, extrait ou supplément : hors de la règle", taille=arbre.fichiers.get(v))
        # piles de Kodi et parties non empilées
        piles, parties = defaultdict(list), defaultdict(list)
        for v in principaux:
            s = base_ext(os.path.basename(v))[0]
            p = pile_de(s)
            if p:
                piles[cle_titre(p[0])].append(v)
            m = RX_PARTIE.match(s)
            if m and not p:
                parties[cle_titre(m.group(1))].append(v)
        empiles = {v for g in piles.values() if len(g) >= 2 for v in g}
        en_parties = {v for g in parties.values() if len(g) >= 2 for v in g}
        film_dossier = RX_FILM.match(nfc(parts[-1])) if len(parts) == 1 else None
        seuls = [v for v in principaux if v not in empiles and v not in en_parties]
        nb = len(seuls) + sum(1 for g in piles.values() if len(g) >= 2) + sum(1 for g in parties.values() if len(g) >= 2)
        for v in principaux:
            controler_un_film(C, arbre, base, pre, v, parts, film_dossier, v in empiles, v in en_parties, nb)


def controler_un_film(C, arbre, base, pre, v, parts, film_dossier, empile, en_partie, nb_films):
    nom = os.path.basename(v)
    stem, ext = base_ext(nom)
    taille = arbre.fichiers.get(v)
    lien = arbre.liens.get(v)
    ed = edition_de(stem)
    marque_pile = None
    if empile:
        marque_pile = re.sub(r"[^a-z]", "", pile_de(stem)[1].lower()) + re.sub(r"\D", "", pile_de(stem)[1]).lstrip("0")
        if not re.search(r"\d", marque_pile):
            marque_pile = pile_de(stem)[1].lower().replace(" ", "")
    defauts = [x for p in v[len(pre):].split("/") for x in defauts_nom(p)]
    commun = dict(taille=taille, lien=("débrideur (non suivi)" if est_lien_debrid(lien) else lien) if lien is not None else None)

    def proposer(classe, raison, titre, annee, edition, dossier_version=None):
        dossier = nom_film(titre, annee) if not dossier_version else dossier_version
        fichier = nom_film(titre, annee, edition) + (" " + marque_pile if marque_pile else "")
        nouveau = pre + dossier + "/" + fichier + ext
        if C.longueur(nouveau) > CHEMIN_MAX:
            return C.ajouter("film", v, "ambigu", raison + " ; le chemin proposé dépasse %d caractères : titre à raccourcir à la main" % CHEMIN_MAX,
                             nouveau=None, **commun)
        if nouveau == v:
            return C.ajouter("film", v, "conforme", "déjà au nom de la règle", fiche=fiche_film(arbre, v, True), **commun)
        return C.ajouter("film", v, classe, raison, nouveau=nouveau, fiche=fiche_film(arbre, v, False), voisins=voisins_de(arbre, v, nouveau), **commun)

    if en_partie:
        lu = film_dossier and (film_dossier.group("titre"), int(film_dossier.group("annee")))
        m = RX_PARTIE.match(stem)
        nouveau = None
        if lu:
            num = m.group(2)
            num = str({"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5}.get(num.lower(), num)).lstrip("0") if not num.isdigit() else num.lstrip("0")
            nouveau = pre + parts[0] + "/" + nom_film(lu[0], lu[1], ed) + " cd%s" % num + ext
        return C.ajouter("film", v, "ambigu", "film en plusieurs parties que Kodi n'empile pas (« %s ») : une pile (cdN) ou des films distincts ? à décider"
                         % m.group(0)[len(m.group(1)):].strip(" ._-")[:40], nouveau=nouveau, **commun)
    if film_dossier:
        titre, annee = film_dossier.group("titre"), int(film_dossier.group("annee"))
        version = film_dossier.group("version") or film_dossier.group("version2")
        coeur = "%s (%d)" % (titre, annee)
        if nb_films > 1:
            return C.ajouter("film", v, "ambigu", "plusieurs films dans le dossier d'un seul film (%s) : lequel est « %s » ?" % (nb_films, coeur), **commun)
        if defauts:
            return proposer("renommable", "nom refusé par le disque (%s)" % ", ".join(sorted(set(defauts))), titre, annee, ed, nom_sur(parts[0]))
        s = nfc(stem)
        suite = s[len(coeur):] if s.casefold().startswith(coeur.casefold()) else None
        if suite is not None and (suite == "" or suite[0] in " .-[{"):
            fiche = fiche_film(arbre, v, True)
            raison = "règle respectée" + (" (marque d'identifiant et étiquettes de Radarr admises)" if RX_ID.search(s) or "[" in suite else "")
            if version and not ed:
                raison += " ; autre version rangée à côté (« - Version %s »)" % version
            return C.ajouter("film", v, "conforme", raison, fiche=fiche, **commun)
        lu = lire_film(stem)
        if lu and cle_titre(lu[0]) == cle_titre(titre) and lu[1] == annee:
            return proposer("renommable", "le fichier ne porte pas le nom de son dossier", titre, annee, ed, parts[0])
        if lu and (cle_titre(lu[0]) != cle_titre(titre) or lu[1] != annee):
            return C.ajouter("film", v, "ambigu", "le fichier annonce « %s (%d) », le dossier « %s » : lequel croire ?" % (lu[0], lu[1], coeur), **commun)
        return proposer("renommable", "nom de fichier sans titre lisible : il prend le nom de son dossier", titre, annee, ed, parts[0])
    # pas de dossier de film à la règle : dossier de genre, collection, dossier mal nommé ou fichier à la racine
    lu = None
    source = None
    if parts:
        dernier = nfc(parts[-1])
        lu_d = lire_film(dernier)
        if lu_d and nb_films == 1 and not RX_BONUS_DOSSIER.fullmatch(dernier):
            lu, source = lu_d, "dossier"
    if not lu:
        lu = lire_film(stem)
        source = "fichier" if lu else None
    if not lu:
        if parts and nb_films == 1 and len(parts) >= 1 and not lire_film(parts[-1]):
            return C.ajouter("film", v, "non-reconnu", "ni titre ni année lisibles (dossier « %s ») : identification requise (fiche TMDb)" % "/".join(parts),
                             fiche=["nfo (TMDb)", "poster", "fanart"], **commun)
        return C.ajouter("film", v, "non-reconnu", "ni année ni identifiant dans le nom : identification requise (fiche TMDb)",
                         fiche=["nfo (TMDb)", "poster", "fanart"], **commun)
    titre, annee, sur = lu
    if "(" in titre or "[" in titre:
        return proposer("ambigu", "parenthèse dans le titre lu (« %s ») : pays, chaîne ou titre ? à vérifier" % titre, titre, annee, ed)
    ou = ("sous un dossier de genre ou de collection (« %s ») que Kodi ne lit pas comme un film" % "/".join(parts)) if len(parts) > 1 or (
        parts and source == "fichier") else ("dossier « %s » sans « (année) »" % parts[0] if parts else "fichier posé à la racine, sans dossier à lui")
    if not sur:
        return proposer("ambigu", "%s ; année lue sans parenthèses dans le %s (« %s ») : peut faire partie du titre, ou nom de version à vérifier"
                        % (ou, source, annee), titre, annee, ed)
    return proposer("renommable", "%s ; titre et année lus dans le nom du %s" % (ou, source), titre, annee, ed)


# ---------------------------------------------------------------------------------------------------------------------------- séries
def lire_episode(stem):
    """-> (saison, [épisodes], reste) ; saison None si seul un numéro d'épisode est lu."""
    m = RX_EPISODE.search(stem)
    if m:
        eps = [int(m.group(2))] + [int(x) for x in re.findall(r"\d+", m.group(3) or "")]
        return int(m.group(1)), eps, stem[m.end():], stem[:m.start()]
    m = RX_EPISODE_X.search(stem)
    if m and not re.search(r"\d{3,4}x\d{3,4}", stem):
        return int(m.group(1)), [int(m.group(2))], stem[m.end():], stem[:m.start()]
    return None


def numero_seul(stem):
    """Numéro d'épisode sans saison (numérotation absolue des animés) : « Titre - 127 », « [Groupe] Titre - 0127 [1080p] »."""
    nu = re.sub(r"\[[^\]]*\]|\([^)]*\)|(?<!\d)(?:19|20)\d\d(?!\d)|\d{3,4}[pi](?![a-z])|[xh]\.?26[45]|\d+bit", " ", stem, flags=re.I)
    return bool(RX_ABSOLU.search(" " + nu + " "))


def nom_saison(n):
    return DOSSIER_SPECIAUX if n == 0 else DOSSIER_SAISON % n


def saison_du_dossier(nom):
    n = re.sub(r"[\uf001-\uf0ff]", "", nfc(nom)).strip()
    if n == DOSSIER_SPECIAUX or re.fullmatch(r"(?i)specials?|sp[ée]ciaux|hors[ ._-]s[ée]rie", n):
        return 0
    m = RX_SAISON.search(" " + n + " ")
    return int(m.group(1)) if m else None


def titre_episode(reste):
    r = re.sub(r"[._]+", " ", reste) if " " not in reste.strip() else reste
    r = re.sub(r"^[\s\-–]+", "", r)
    r = re.sub(r"^\d{2,4}\s+-\s+", "", r)                    # numéro absolu à la Sonarr (« - 001 - »)
    t = RX_TECH.search(" " + r)
    if t:
        r = r[:max(0, t.start() - 1)]
    r = re.sub(r"[\[(].*$", "", r)
    r = re.sub(r"[\s\-]*(?:www\.|www-)\S*.*$", "", r, flags=re.I)                # adresse de site collée au nom
    return nom_sur(r.strip(" -"))[:90].strip(" .-")


def controler_series(C, arbre, base, toleres_racine=False):
    pre = base + "/" if base else ""
    for v in [c for c in arbre.fichiers_de(base) if est_video(c)]:
        lu = lire_episode(base_ext(os.path.basename(v))[0])
        lf = lire_film(lu[3]) if lu else None
        if lu and lf and lf[2]:
            n = "%s (%d)" % (lf[0], lf[1])
            nouveau = pre + n + "/" + nom_saison(lu[0]) + "/" + nom_episode(n, lu[0], lu[1], titre_episode(lu[2])) + base_ext(v)[1]
            C.ajouter("episode", v, "renommable", "épisode posé hors du dossier de sa série", nouveau=nouveau, voisins=voisins_de(arbre, v, nouveau),
                      taille=arbre.fichiers.get(v))
        else:
            C.ajouter("episode", v, "non-reconnu", "vidéo posée à la racine des séries, sans série ni année lisibles", taille=arbre.fichiers.get(v))
    for d in arbre.sous_dossiers(base):
        if toleres_racine:
            n = sum(1 for c in arbre.tout_sous(d) if est_video(c))
            C.ajouter("dossier-serie", d, "tolere", "série à la racine du disque actuel : tolérée, aucun déplacement proposé (%d vidéos)" % n, videos=n)
            continue
        controler_une_serie(C, arbre, pre, d)


def nom_episode(serie, saison, eps, titre):
    n = "%s - S%02dE%02d" % (serie, saison, eps[0]) + "".join("-E%02d" % e for e in eps[1:])
    return n + (" - " + titre if titre else "")


def controler_une_serie(C, arbre, pre, d):
    nom_d = nfc(d[len(pre):])
    m = RX_FILM.match(nom_d)
    videos = [c for c in arbre.tout_sous(d) if est_video(c)]
    noms = {os.path.basename(c).lower() for c in arbre.fichiers_de(d)}
    fiche = [] if "tvshow.nfo" in noms else ["tvshow.nfo (TVDB ou TMDb)"]
    if "poster.jpg" not in noms and "poster.png" not in noms:
        fiche.append("poster")
    if "fanart.jpg" not in noms and "fanart.png" not in noms:
        fiche.append("fanart")
    # titre de référence : le dossier s'il suit la règle, sinon la forme « Titre (Année) » la plus fréquente des épisodes
    prefixes = Counter()
    for v in videos:
        lu = lire_episode(base_ext(os.path.basename(v))[0])
        if lu:
            mm = re.match(r"^(.+?) \(((?:19|20)\d\d)\) - $", nfc(lu[3]))
            if mm:
                prefixes[(mm.group(1), int(mm.group(2)))] += 1
    ident = RX_ID.search(nom_d)
    if m:
        ref = (m.group("titre"), int(m.group("annee")))
        C.ajouter("dossier-serie", d, "conforme", "règle respectée" + (" (marque d'identifiant de Sonarr admise)" if ident else ""), fiche=fiche,
                  videos=len(videos), identifiant=bool(ident) or "tvshow.nfo" in noms)
    elif prefixes:
        ref = prefixes.most_common(1)[0][0]
        nouveau = pre + nom_sur("%s (%d)" % ref)
        if cle_titre(ref[0]) == cle_titre(nom_d):
            C.ajouter("dossier-serie", d, "renommable", "dossier sans « (année) » ; ses épisodes disent « %s (%d) »" % ref, nouveau=nouveau, fiche=fiche,
                      videos=len(videos), identifiant="tvshow.nfo" in noms)
        else:
            C.ajouter("dossier-serie", d, "ambigu", "le dossier « %s » et ses épisodes (« %s (%d) ») ne portent pas le même titre : lequel garder ?"
                      % (nom_d, ref[0], ref[1]), nouveau=nouveau, fiche=fiche, videos=len(videos), identifiant="tvshow.nfo" in noms)
    else:
        lu = lire_film(nom_d)
        ref = (lu[0], lu[1]) if lu else None
        if lu and lu[2]:
            C.ajouter("dossier-serie", d, "renommable", "année lue dans le nom du dossier", nouveau=pre + "%s (%d)" % ref, fiche=fiche, videos=len(videos),
                      identifiant="tvshow.nfo" in noms)
        else:
            C.ajouter("dossier-serie", d, "non-reconnu" if not lu else "ambigu", "série sans année lisible (ni dossier ni épisodes) : identification requise"
                      " (tvshow.nfo TVDB ou TMDb)", fiche=fiche, videos=len(videos), identifiant="tvshow.nfo" in noms)
    C.series.append({"dossier": d, "ref": ref, "disque": C.disque, "id": ident.group(0) if ident else None})
    serie = "%s (%d)" % ref if ref else None
    sure = C.elements[-1]["classe"] in ("conforme", "renommable")
    # dossiers de saison
    for sd in arbre.sous_dossiers(d):
        nom_s = nfc(os.path.basename(sd))
        if RX_BONUS_DOSSIER.fullmatch(nom_s.strip()):
            n = sum(1 for c in arbre.tout_sous(sd) if est_video(c))
            C.ajouter("dossier-saison", sd, "tolere", "bonus ou suppléments : hors de la règle (%d vidéos)" % n, videos=n)
            continue
        s = saison_du_dossier(nom_s)
        if s is None:
            eps = {lire_episode(base_ext(os.path.basename(v))[0])[0] for v in arbre.tout_sous(sd) if est_video(v) and lire_episode(base_ext(os.path.basename(v))[0])}
            if len(eps) == 1:
                s = eps.pop()
                C.ajouter("dossier-saison", sd, "renommable", "dossier « %s » : ses épisodes sont tous de la saison %d" % (nom_s, s),
                          nouveau=os.path.dirname(sd) + "/" + nom_saison(s))
            else:
                C.ajouter("dossier-saison", sd, "ambigu", "dossier « %s » : saison illisible%s" % (nom_s, " (épisodes de %d saisons)" % len(eps) if eps else ""))
        elif nom_s != nom_saison(s):
            C.ajouter("dossier-saison", sd, "renommable", "dossier de saison « %s » : la règle (Sonarr) dit « %s »" % (nom_s, nom_saison(s)),
                      nouveau=os.path.dirname(sd) + "/" + nom_saison(s))
    for v in videos:
        e = controler_un_episode(C, arbre, d, v, serie)
        if e["classe"] == "renommable" and not sure:
            e["classe"] = "ambigu"
            e["raison"] += " ; titre de la série à trancher d'abord (dossier ambigu)"


def controler_un_episode(C, arbre, d, v, serie):
    rel = v[len(d) + 1:]
    parts = rel.split("/")
    nom = parts[-1]
    stem, ext = base_ext(nom)
    commun = dict(taille=arbre.fichiers.get(v), lien=("débrideur (non suivi)" if est_lien_debrid(arbre.liens.get(v)) else arbre.liens.get(v))
                  if v in arbre.liens else None)
    if any(RX_BONUS_DOSSIER.fullmatch(p.strip()) for p in parts[:-1]) or RX_BONUS.search(stem):
        return C.ajouter("episode", v, "tolere", "bonus ou supplément : hors de la règle", **commun)
    saison_d = saison_du_dossier(parts[-2]) if len(parts) >= 2 else None
    if len(parts) > 2:
        saison_d = saison_du_dossier(parts[-2])
    lu = lire_episode(stem)
    defauts = [x for p in parts for x in defauts_nom(p)]
    if not lu:
        m = RX_EPISODE_MOT.search(stem)
        if m and saison_d is not None and int(m.group(1)) < 100 and serie:
            nouveau = d + "/" + nom_saison(saison_d) + "/" + nom_episode(serie, saison_d, [int(m.group(1))], "") + ext
            return C.ajouter("episode", v, "renommable", "épisode %s du dossier de la saison %d, sans SxxEyy" % (m.group(1), saison_d), nouveau=nouveau,
                             voisins=voisins_de(arbre, v, nouveau), **commun)
        if numero_seul(stem) or m:
            return C.ajouter("episode", v, "ambigu", "numérotation absolue (ou sans saison) : la saison et l'épisode viennent de l'ordre TVDB/TMDb ;"
                             " à ranger par Sonarr (type anime) ou par scripts/qualite/ranger-absolu.py, jamais deviné", **commun)
        return C.ajouter("episode", v, "non-reconnu", "ni SxxEyy ni numéro d'épisode dans le nom", **commun)
    s, eps, reste, avant = lu
    C.episodes[(C.disque, d, s, tuple(eps))].append(v)
    if saison_d is not None and saison_d != s:
        return C.ajouter("episode", v, "ambigu", "épisode S%02d rangé dans le dossier de la saison %d : lequel est juste ?" % (s, saison_d), **commun)
    conforme_nom = serie and nfc(stem).startswith(serie + " - S%02dE%02d" % (s, eps[0]))
    if not conforme_nom and serie:
        mm = re.match(r"^(.+?) \(((?:19|20)\d\d)\) - $", nfc(avant))
        if mm and re.fullmatch(r"S\d{2,3}E\d{2,4}", RX_EPISODE.search(stem).group(0)):
            conforme_nom = True                                  # titre propre aux épisodes (« House (2004) » dans « Dr House ») : le dossier en décide
    bon_dossier = len(parts) == 2 and parts[0] == nom_saison(s)
    if conforme_nom and not defauts:
        if bon_dossier:
            return C.ajouter("episode", v, "conforme", "règle respectée", **commun)
        if len(parts) == 1:
            nouveau = d + "/" + nom_saison(s) + "/" + nom
            return C.ajouter("episode", v, "renommable", "épisode posé dans le dossier de la série, hors de son dossier de saison", nouveau=nouveau,
                             voisins=voisins_de(arbre, v, nouveau), **commun)
        return C.ajouter("episode", v, "conforme", "nom conforme ; suit le renommage de son dossier de saison", **commun)
    if not serie:
        return C.ajouter("episode", v, "ambigu", "série sans titre ni année sûrs : le nom de l'épisode attend celui de la série", **commun)
    nouveau = d + "/" + nom_saison(s) + "/" + nom_episode(serie, s, eps, titre_episode(reste)) + ext
    if C.longueur(nouveau) > CHEMIN_MAX:
        nouveau = d + "/" + nom_saison(s) + "/" + nom_episode(serie, s, eps, "") + ext
    raison = ("nom refusé par le disque (%s)" % ", ".join(sorted(set(defauts)))) if defauts else "SxxEyy lu, nom hors de la règle « Titre (Année) - SxxEyy - titre »"
    return C.ajouter("episode", v, "renommable", raison, nouveau=nouveau, voisins=voisins_de(arbre, v, nouveau), **commun)


# ---------------------------------------------------------------------------------------------------------------------------- sous-titres
def controler_sous_titres(C, arbre, bases):
    vus = {e["ancien"] for e in C.elements}
    tol = {e["ancien"] for e in C.elements if e["classe"] == "tolere"}
    for base in bases:
        for st in [c for c in arbre.tout_sous(base) if est_st(c)]:
            if st in vus or any(st.startswith(t + "/") for t in tol):
                continue
            d, nom = os.path.dirname(st), os.path.basename(st)
            vids = [c for c in arbre.fichiers_de(d) if est_video(c)]
            if any(nom.startswith(base_ext(os.path.basename(v))[0] + ".") for v in vids):
                continue                                         # à côté de sa vidéo : conforme, non listé un par un
            stem, ext = base_ext(nom)
            m = re.search(r"(\.[a-z]{2,3}(?:-[a-z]{2})?(?:\.(?:forced|sdh|hi|cc))*)$", stem, re.I)
            if len(vids) == 1 and m and RX_LANGUE_ST.match(m.group(1)):
                nouveau = d + "/" + base_ext(os.path.basename(vids[0]))[0] + m.group(1).lower() + ext
                C.ajouter("sous-titre", st, "renommable", "sous-titre qui ne porte pas le nom de sa vidéo (Kodi ne l'associe pas)", nouveau=nouveau)
            elif not vids and d:
                parent = os.path.dirname(d)
                pv = [c for c in arbre.fichiers_de(parent) if est_video(c)]
                if len(pv) == 1 and m:
                    nouveau = parent + "/" + base_ext(os.path.basename(pv[0]))[0] + m.group(1).lower() + ext
                    C.ajouter("sous-titre", st, "renommable", "sous-titre rangé dans un sous-dossier : il va à côté de sa vidéo", nouveau=nouveau)
                else:
                    C.ajouter("sous-titre", st, "non-reconnu", "sous-titre sans vidéo reconnue à côté")
            else:
                ep = lire_episode(stem)
                memes = [x for x in vids if ep and lire_episode(base_ext(os.path.basename(x))[0])
                         and lire_episode(base_ext(os.path.basename(x))[0])[:2] == ep[:2]]
                if len(memes) == 1 and m:
                    nouveau = d + "/" + base_ext(os.path.basename(memes[0]))[0] + m.group(1).lower() + ext
                    C.ajouter("sous-titre", st, "ambigu", "sous-titre d'une autre version du même épisode (S%02dE%02d) : peut être décalé ; le garder"
                              " sous le nom de la vidéo présente ?" % (ep[0], ep[1][0]), nouveau=nouveau)
                elif vids:
                    C.ajouter("sous-titre", st, "ambigu", "sous-titre dont la vidéo n'est plus là, ou sans langue lisible : à quelle vidéo le rattacher ?")
                else:
                    C.ajouter("sous-titre", st, "non-reconnu", "sous-titre sans vidéo")


# ---------------------------------------------------------------------------------------------------------------------------- disques
def sources(arbre, nom_racine, type_force, box):
    """-> [(base, type)], [hors source], toleres_racine"""
    if type_force:
        return [("", type_force)], [], False
    k = cle_titre(nom_racine)
    if k in NOMS_FILMS:
        return [("", "films")], [], False
    if k in {cle_titre(x) for x in NOMS_SERIES}:
        return [("", "series")], [], False
    out, hors = [], []

    def explorer(rel, prof):
        for sd in arbre.sous_dossiers(rel):
            kk = cle_titre(os.path.basename(sd))
            if kk in NOMS_FILMS:
                out.append((sd, "films"))
            elif kk in {cle_titre(x) for x in NOMS_SERIES}:
                out.append((sd, "series"))
            elif prof == 0 and not box and any(cle_titre(os.path.basename(x)) in NOMS_FILMS | {cle_titre(y) for y in NOMS_SERIES}
                                              for x in arbre.sous_dossiers(sd)):
                explorer(sd, 1)
            elif prof == 0:
                hors.append(sd)
    explorer("", 0)
    return out, hors, box


def extraire_dcp(entrees):
    """dcp-20270102 : un DCP n'est jamais découpé. -> (entrées hors DCP, {dossier DCP: (taille, nombre de fichiers)}). Ses fichiers (.mxf, .xml)
    sortent du contrôle : ni vidéo, ni sous-titre, ni renommage ; le dossier est proposé en bloc vers DCP/<Titre (Année)>."""
    D = _dcp().D
    dcps = D.dossiers_dcp([e["chemin"] for e in entrees if not e.get("dossier")])
    if not dcps:
        return entrees, {}
    garde, blocs = [], {d: [0, 0] for d in dcps}
    for e in entrees:
        x = e["chemin"] if e["chemin"] in dcps else D.dans_dcp(e["chemin"], dcps)
        if x is None:
            garde.append(e)
        elif e["chemin"] != x:
            blocs[x][0] += e.get("taille") or 0
            blocs[x][1] += 0 if e.get("dossier") else 1
    return garde, {d: tuple(v) for d, v in blocs.items()}


def proposer_dcp(C, d, taille, n):
    """dcp-20270102 : titre et année lus dans les NOMS (dossier du DCP, nom DCI, dossier parent « Titre (Année) ») ; rien n'est ouvert."""
    M = _dcp()
    nom = nfc(os.path.basename(d))
    parent = nfc(os.path.basename(os.path.dirname(d)))
    fp, fd = RX_FILM.match(parent), RX_FILM.match(nom)
    dci = M.nom_dci(nom)
    titre = (fd or fp).group("titre") if (fd or fp) else (M.titre_lisible(dci["titre_brut"]) if dci else None)
    annee = int((fd or fp).group("annee")) if (fd or fp) else None
    commun = dict(taille=taille, fichiers=n, nom_dci=bool(dci))
    if titre and annee:
        cible = "%s/%s (%d)" % (M.DOSSIER_DCP, nom_sur(titre), annee)
        return C.ajouter("dcp", d, "dcp", "DCP (copie de cinéma, %d fichiers) : jamais découpé ; à ranger en bloc à la racine du disque, hors de"
                         " Films/ et Séries/, par scripts/dcp.py (--simuler puis --appliquer), qui fait aussi la version de lecture" % n,
                         nouveau=cible, **commun)
    return C.ajouter("dcp", d, "dcp", "DCP (copie de cinéma, %d fichiers) : jamais découpé ; titre ou année illisible dans les noms : "
                     "scripts/dcp.py --dcp … --titre … --annee AAAA" % n, **commun)


def analyser(disque, entrees, type_force=None, box=False, nom_racine="", prefixe=""):
    entrees, dcps = extraire_dcp(entrees)              # dcp-20270102
    arbre = Arbre(entrees)
    C = Controle(disque, prefixe)
    for d, (taille, n) in sorted(dcps.items()):
        proposer_dcp(C, d, taille, n)
    srcs, hors, box_racine = sources(arbre, nom_racine, type_force, box)
    notes = []
    for base, t in srcs:
        (controler_films if t == "films" else controler_series)(C, arbre, base)
    if box:
        a_films = any(t == "films" for _, t in srcs)
        a_series = any(t == "series" for _, t in srcs)
        def typee_series(d):
            vs = [base_ext(os.path.basename(v))[0] for v in arbre.tout_sous(d) if est_video(v)]
            return any(lire_episode(x) for x in vs) or sum(1 for x in vs if numero_seul(x)) >= 2     # SxxEyy, ou numéros d'épisode (animés)
        racine_series = [d for d in hors if typee_series(d)]
        autres = [d for d in hors if d not in racine_series]
        for d in racine_series:
            n = sum(1 for c in arbre.tout_sous(d) if est_video(c))
            C.ajouter("dossier-serie", d, "tolere", "série à la racine du disque actuel : tolérée, aucun déplacement proposé (%d vidéos)" % n, videos=n)
        for d in autres:
            for v in [c for c in arbre.tout_sous(d) if est_video(c)]:
                C.ajouter("film", v, "ambigu", "vidéo sous un dossier de la racine qui n'est ni Films/ ni Séries/ : la source racine est typée séries ;"
                          " aucun déplacement proposé avant l'essai de la box", taille=arbre.fichiers.get(v))
        for v in [c for c in arbre.fichiers_de("") if est_video(c)]:
            C.ajouter("film", v, "ambigu", "vidéo isolée à la racine du disque : la source racine est typée séries, Kodi ne l'indexe pas comme un film ;"
                      " aucun déplacement proposé avant l'essai de la box (une source racine + Films/ sur le même disque)", taille=arbre.fichiers.get(v))
        if racine_series and (a_films or a_series):
            notes.append("séries à la racine ET dossier Films/ ou Séries/ sur le même disque : le plan de sources de la box change ; à éprouver par"
                         " la box avant toute copie")
        elif racine_series and not srcs:
            notes.append("disque sans Films/ ni Séries/ : source racine typée séries, tolérée telle quelle")
        if not re.fullmatch(r"BOX-\d{2}", disque):
            notes.append("nom de disque hors de la convention BOX-NN (sans rapport avec la règle de rangement ; voir le plan du disque de la box)")
    else:
        for d in hors:
            notes.append("hors source (non contrôlé) : %s (%d fichiers)" % (d, len(arbre.tout_sous(d))))
    controler_sous_titres(C, arbre, [b for b, _ in srcs] + ([d for d in hors] if box else []))
    collisions(C, arbre)
    C.liens = dict(arbre.liens)
    liens = sum(1 for c in arbre.liens if any(c.startswith(b + "/") or not b for b, _ in srcs))
    liens_debrid = sum(1 for c, x in arbre.liens.items() if est_lien_debrid(x) and any(c.startswith(b + "/") or not b for b, _ in srcs))
    return C, {"sources": [{"chemin": b or ".", "type": t} for b, t in srcs], "notes": notes, "liens": liens, "liens_debrideur": liens_debrid}


def liens_entrants(controles):
    """Un dossier visé par un lien d'un autre disque contrôlé dans le même passage (cible lue comme un texte) : le renommer casserait le lien."""
    cibles = [(C.disque, a, x) for C in controles for a, x in C.liens.items() if not est_lien_debrid(x)]
    for C in controles:
        for e in C.elements:
            if not e["nouveau"]:
                continue
            vers = [(d, a) for d, a, x in cibles if x.rstrip("/").endswith("/" + e["ancien"]) or x.rstrip("/") == e["ancien"]]
            if vers:
                e["classe"] = "ambigu" if e["classe"] == "renommable" else e["classe"]
                e["raison"] += " ; un lien d'un autre disque y mène (%s/%s) : à renommer avec lui" % vers[0]
                e["lien_entrant"] = ["%s/%s" % x for x in vers]


def collisions(C, arbre):
    """NTFS et exFAT ignorent la casse : une proposition dont la cible existe déjà (autre que l'élément lui-même), ou que deux propositions
    visent, devient « ambigu » (fusion de deux dossiers, doublon possible) ; jamais un écrasement proposé comme sûr."""
    existants = {nfc(x).casefold() for x in list(arbre.fichiers) + list(arbre.liens) + list(arbre.dossiers)}
    vises = Counter(nfc(e["nouveau"]).casefold() for e in C.elements if e["nouveau"])
    for e in C.elements:
        if not e["nouveau"]:
            continue
        n, a = nfc(e["nouveau"]).casefold(), nfc(e["ancien"]).casefold()
        if n != a and n in existants:
            e["classe"] = "ambigu" if e["classe"] in ("renommable", "ambigu") else e["classe"]
            e["raison"] += " ; « %s » existe déjà : fusion ou doublon, à décider" % os.path.basename(e["nouveau"])
            e["collision"] = True
        elif any(nfc(x).casefold() in existants and nfc(x) not in arbre.dossiers
                 for x in [os.path.dirname(e["nouveau"])] if x and x != os.path.dirname(e["ancien"])):
            e["classe"] = "ambigu" if e["classe"] in ("renommable", "ambigu") else e["classe"]
            e["raison"] += " ; le dossier « %s » existe déjà avec une autre casse (NTFS et exFAT ne la distinguent pas)" % os.path.dirname(e["nouveau"])
            e["collision"] = True
        elif vises[n] > 1:
            e["classe"] = "ambigu" if e["classe"] in ("renommable", "ambigu") else e["classe"]
            e["raison"] += " ; %d propositions visent ce même nom" % vises[n]
            e["collision"] = True


# ---------------------------------------------------------------------------------------------------------------------------- bilan
def doublons(controles):
    films = defaultdict(list)
    for C in controles:
        for e in C.elements:
            if e["type"] != "film" or e["classe"] == "tolere":
                continue
            p = e["ancien"].split("/")
            d = p[-2] if len(p) >= 2 else ""
            m = RX_FILM.match(nfc(d))
            if m and (m.group("version") or m.group("version2")):
                continue
            mid = RX_ID.search(d) or RX_ID.search(p[-1])
            if mid and mid.group(1).lower() == "tmdb":
                k = "tmdb-" + mid.group(2)
            elif m:
                k = cle_titre(m.group("titre")) + "|" + m.group("annee")
            else:
                lu = lire_film(base_ext(p[-1])[0])
                if not lu:
                    continue
                k = cle_titre(lu[0]) + "|%d" % lu[1]
            films[k].append((C.disque, os.path.dirname(e["ancien"]) or e["ancien"]))
    df = {k: sorted(set(v)) for k, v in films.items() if len(set(v)) > 1}
    series = defaultdict(list)
    for C in controles:
        for s in C.series:
            if s["ref"] and not re.search(r" - Version |\(Version ", os.path.basename(s["dossier"])):
                series[cle_titre(s["ref"][0]) + "|%d" % s["ref"][1]].append((C.disque, s["dossier"]))
    ds = {k: sorted(set(v)) for k, v in series.items() if len(set(v)) > 1}
    de = []
    for C in controles:
        for (dq, d, s, eps), vs in C.episodes.items():
            if len(vs) > 1:
                de.append({"disque": dq, "serie": d, "episode": "S%02dE%02d" % (s, eps[0]), "fichiers": vs})
    return {"films": df, "series": ds, "episodes": de}


def ecrire_choix(chemin, controles, infos):
    L = ["# Choix : rangement normalisé (proposition du contrôleur, rien n'a bougé)", "",
         "Coche (`[x]`) les propositions à faire, puis transmets ce fichier : le passage à l'acte se fera PAR LOT, avec un retour par lot",
         "(voir plan/rangement-normalise-20261229/REGLE.md, § Passage à l'acte). Aucun outil ne lit encore ce fichier : rien ne bouge sans un outil à venir.",
         "Toutes les cases sont décochées. « (rien à cocher) » : à identifier ou à décider à la main. Ne change que la case : une ligne dont la clé",
         "ou le nouveau nom ne correspond plus au rapport (PROPOSITIONS.json) sera refusée. Conformes et tolérés : comptés en tête, non listés.", ""]
    for C in controles:
        inf = infos[C.disque]
        cpt = Counter(e["classe"] for e in C.elements)
        L.append("## %s" % C.disque)
        L.append("")
        L.append("Sources : %s. Comptes : %s." % (", ".join("%s (%s)" % (s["chemin"], s["type"]) for s in inf["sources"]) or "aucune",
                                                   ", ".join("%s %d" % (k, cpt.get(k, 0)) for k in CLASSES)))
        for n in inf["notes"]:
            L.append("- note : " + n)
        L.append("")
        for e in C.elements:
            if e["classe"] in ("conforme", "tolere"):
                continue
            L.append("### %s — %s%s" % (e["ancien"], e["classe"], " — lien" if e.get("lien") else ""))
            if e["nouveau"]:
                L.append("- [ ] %s | %s | %s" % (e["cle"], e["classe"], e["nouveau"]))
                L.append("      %s%s" % (e["raison"], (" ; fiche à écrire : " + ", ".join(e["fiche_a_ecrire"])) if e["fiche_a_ecrire"] else ""))
            else:
                L.append("- (rien à cocher) %s | %s" % (e["classe"], e["raison"]))
            L.append("")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("\n".join(L).rstrip() + "\n")


def verifier_sortie(sortie, racines):
    s = os.path.realpath(sortie)
    for r in racines:
        rr = os.path.realpath(r)
        if s == rr or s.startswith(rr.rstrip("/") + "/"):
            raise Usage("--sortie dans une racine contrôlée : refusé (aucune écriture sur les médias)")
    for x in INTERDITS_SORTIE:
        if s == x or s.startswith(x + "/"):
            raise Usage("--sortie sous %s : refusé (aucune écriture sur les médias)" % x)
    return s


def main(argv):
    racines, listes, sortie, t_courant = [], [], SORTIE_DEFAUT, None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--appliquer", "--ecrire", "--retour", "--deplacer"):
            raise Usage("%s : ce contrôleur n'a AUCUN mode d'écriture ; il propose seulement (--simuler)" % a)
        if a == "--simuler":
            pass
        elif a in ("--racine", "--type", "--liste", "--sortie"):
            if i + 1 >= len(argv):
                raise Usage("%s attend une valeur" % a)
            val = argv[i + 1]
            i += 1
            if a == "--racine":
                racines.append([val.rstrip("/") or "/", None])
            elif a == "--type":
                if val not in ("films", "series") or not racines:
                    raise Usage("--type films|series suit un --racine")
                racines[-1][1] = val
            elif a == "--liste":
                listes.append(val)
            else:
                sortie = val
        else:
            raise Usage("argument inconnu : %s" % a)
        i += 1
    if not racines and not listes:
        raise Usage("--racine DOSSIER ou --liste FICHIER.json attendu")
    if heure_interdite():
        raise Heure()
    sortie = verifier_sortie(sortie, [r for r, _ in racines])
    controles, infos = [], {}
    for r, t in racines:
        if os.path.islink(r):
            raise Usage("--racine est un lien : jamais suivi (%s)" % r)
        if est_lien_debrid(os.path.abspath(r) + "/"):
            raise Usage("--racine sous le débrideur : refusé (%s)" % r)
        if not os.path.isdir(r):
            raise Usage("--racine introuvable : %s" % r)
        if heure_interdite():
            raise Heure()
        entrees, ignores = inventorier(r)
        nom = os.path.basename(r)
        C, inf = analyser(r, entrees, t, False, nom, nom + "/")
        inf["ignores"] = ignores
        controles.append(C)
        infos[r] = inf
    for l in listes:
        for dq in lire_liste(l):
            C, inf = analyser(dq["nom"], dq["entrees"], None, True, "", "")
            inf.update({"uuid": dq["uuid"], "systeme": dq["systeme"], "inventaire": l})
            controles.append(C)
            infos[dq["nom"]] = inf
    if heure_interdite():
        raise Heure()
    liens_entrants(controles)
    dbl = doublons(controles)
    rapport = {"version": 1, "outil": "rangement-normalise", "genere": datetime.datetime.now().isoformat(timespec="seconds"),
               "regle": "plan/rangement-normalise-20261229/REGLE.md", "dossier_saison": DOSSIER_SAISON.replace("%02d", "NN"),
               "disques": [], "doublons": dbl}
    for C in controles:
        cpt = Counter(e["classe"] for e in C.elements)
        inf = infos[C.disque]
        films = [e for e in C.elements if e["type"] == "film" and e["classe"] != "tolere"]
        sans_id_f = sum(1 for e in films if "nfo (TMDb)" in e["fiche_a_ecrire"] and not RX_ID.search(e["ancien"]))
        sans_id_s = sum(1 for e in C.elements if e["type"] == "dossier-serie" and e["classe"] != "tolere" and not e.get("identifiant"))
        rapport["disques"].append(dict(inf, nom=C.disque, comptes={k: cpt.get(k, 0) for k in CLASSES},
                                       par_type={k: dict(Counter(e["classe"] for e in C.elements if e["type"] == k)) for k in
                                                 sorted({e["type"] for e in C.elements})},
                                       identifiant_absent={"films": sans_id_f, "series": sans_id_s}, elements=C.elements))
    os.makedirs(sortie, exist_ok=True)
    with open(os.path.join(sortie, "PROPOSITIONS.json"), "w", encoding="utf-8") as f:
        json.dump(rapport, f, ensure_ascii=False, indent=1)
    ecrire_choix(os.path.join(sortie, "CHOIX.md"), controles, infos)
    for d in rapport["disques"]:
        print("%s : %s ; identifiant absent : %d films, %d séries" % (d["nom"], ", ".join("%s %d" % (k, d["comptes"][k]) for k in CLASSES),
                                                                    d["identifiant_absent"]["films"], d["identifiant_absent"]["series"]))
        for n in d["notes"]:
            print("  note : " + n)
    print("doublons : %d films, %d séries, %d épisodes" % (len(dbl["films"]), len(dbl["series"]), len(dbl["episodes"])))
    print("écrit : %s/PROPOSITIONS.json, %s/CHOIX.md (rien n'a bougé sur les médias)" % (sortie, sortie))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Usage as ex:
        print("usage : %s" % ex, file=sys.stderr)
        sys.exit(2)
    except Heure:
        print("refusé : entre 02:30 et 04:45 (travaux de nuit sur les disques) ; à relancer plus tard", file=sys.stderr)
        sys.exit(4)
