#!/usr/bin/env python3
"""provenance.py (v102, lot fichiers) : pour un titre POSSÉDÉ, « d'où il vient » : source (remux, Blu-ray, WEB...), équipe de publication,
date d'arrivée, lieu (disque de la station / lien distant / disque de la box). LECTURE SEULE.

Données : déjà stockées (entrée de config/qualite/fiche-image.json : nom_origine, provenance, chemin) ou lues dans Radarr / Sonarr par GET
sur 127.0.0.1, comme scripts/films-rattachement.py (movieFile : dateAdded, releaseGroup, quality, sceneName ; historique « downloadFolderImported »).
Le NOM DE L'INDEXEUR n'est jamais lu ni affiché (convention de config/demandes/app/intelligence.py). Aucune requête aux indexeurs.
Donnée absente = champ à null, jamais inventé.

Usage :
  provenance.py --radarr TMDB            (GET /movie?tmdbId puis /history/movie) ; --sonarr EPISODEFILEID (GET /episodefile) ; --json
Codes : 0 fait, 1 service injoignable, 2 usage."""
import datetime, json, os, re, sys, urllib.request

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
RADARR = os.environ.get("FICHIERS_RADARR_URL", "http://127.0.0.1:7878").rstrip("/")
SONARR = os.environ.get("FICHIERS_SONARR_URL", "http://127.0.0.1:8989").rstrip("/")
MOIS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
SANS_EQUIPE = {"dl", "rip", "hd", "web", "x264", "x265", "h264", "h265", "hevc", "avc", "remux", "bluray", "webdl", "webrip", "mkv", "dts", "truehd", "atmos", "hdr", "sdr", "dv", "uhd", "multi", "vff", "vfq", "vf", "vostfr", "extended", "imax", "proper", "repack", "ac3", "eac3", "aac", "flac", "dd5", "ddp5", "ddp", "av1", "hevc10"}
LIEUX = {"station": "sur un disque de la station", "distant": "chez le débrideur (lien distant)", "box": "sur un disque de la box",
         "inconnu": "lieu non déterminé"}
SOURCES = (("remux", "remux Blu-ray"), ("bluray", "Blu-ray"), ("web-dl", "WEB"), ("webrip", "WEB (capture)"), ("hdtv", "télévision"), ("dvd", "DVD"))


def source_de(texte):
    """-> (code, libellé) lus dans un nom ou une qualité Radarr/Sonarr, ou (None, None)."""
    t = (texte or "").lower()
    if "remux" in t:
        return SOURCES[0]
    if re.search(r"blu-?ray|bdrip|brrip|bdmv", t):
        return SOURCES[1]
    if re.search(r"web-?dl|amzn|dsnp|atvp|hmax", t):
        return SOURCES[2]
    if "webrip" in t:
        return SOURCES[3]
    if "hdtv" in t:
        return SOURCES[4]
    if "dvd" in t:
        return SOURCES[5]
    return None, None


def equipe_de(nom):
    """Équipe = ce qui suit le DERNIER tiret du nom (sans extension), d'un seul mot : « Film.2020.x264-GRP.mkv » -> GRP. Un nom sans équipe
    (« Spider-Man.2002.1080p.x264 » : après le tiret, « Man.2002.1080p.x264 ») ne rend rien, ni un mot technique (WEB-DL -> DL)."""
    n = re.sub(r"\.(?:mkv|mp4|avi|ts|m2ts)$", "", (nom or "").strip(), flags=re.I)
    if "-" not in n:
        return None
    g = n.rsplit("-", 1)[1].strip()
    if not re.fullmatch(r"[A-Za-z0-9@_]{2,25}", g) or g.lower() in SANS_EQUIPE or re.fullmatch(r"\d+p?|x26[45]|h26[45]|\d+bit", g, re.I):
        return None
    return g


def lieu_de(chemin, provenance=None, est_lien_distant=None):
    """'station' | 'distant' | 'box' | 'inconnu'. provenance : champ de fiche-image (« débrideur », « Trident », « pool »)."""
    if provenance == "débrideur":
        return "distant"
    if provenance in ("Trident", "pool"):
        return "station"
    c = chemin or ""
    if c == "/var/media" or c.startswith("/var/media/"):     # préfixe de dossier (disque de la box), pas un mot « usb » dans un titre
        return "box"
    if est_lien_distant is not None and c:
        try:
            return "distant" if est_lien_distant(c) else "station"
        except OSError:
            return "inconnu"
    return "inconnu"


def vers_hote(chemin):
    """Chemin vu par le conteneur -> chemin de la station (mêmes correspondances que scripts/qualite/dv-cm.py)."""
    return chemin.replace("/data/trident/films", "/srv/media/trident/Films").replace("/data/trident/series", "/srv/media/trident/Séries") \
                 .replace("/data/library", "/srv/media/library")


def lien_distant_hote(chemin):
    """True si le fichier est un lien symbolique vers /mnt/debrid ; OSError si le chemin n'existe pas sur la station (lieu inconnu)."""
    h = vers_hote(chemin)
    if not os.path.lexists(h):
        raise FileNotFoundError(h)
    return os.path.islink(h) and (lambda d: d == "/mnt/debrid" or d.startswith("/mnt/debrid/"))(os.readlink(h))


class FuseauIndisponible(Exception):
    pass


def date_locale(iso, fuseau=None):
    """Date (AAAA-MM-JJ) d'un horodatage Radarr/Sonarr (UTC, « ...Z ») dans le fuseau de la maison (FICHIERS_FUSEAU, défaut Europe/Paris),
    identique dans un conteneur en UTC. None si l'horodatage est illisible ; FuseauIndisponible si zoneinfo n'a pas ses données (jamais
    une date fausse)."""
    try:
        t = re.sub(r"(\.\d{6})\d+", r"\1", str(iso).strip().replace("Z", "+00:00"))    # .NET écrit 7 décimales
        d = datetime.datetime.fromisoformat(t)
    except ValueError:
        return None
    if not d.tzinfo:
        return d.strftime("%Y-%m-%d")
    nom = fuseau or os.environ.get("FICHIERS_FUSEAU", "Europe/Paris")
    try:
        import zoneinfo
        z = zoneinfo.ZoneInfo(nom)
    except (ImportError, ValueError, OSError, KeyError) as e:       # ZoneInfoNotFoundError est un KeyError
        raise FuseauIndisponible("fuseau horaire %s indisponible (%s)" % (nom, type(e).__name__))
    return d.astimezone(z).strftime("%Y-%m-%d")


def date_lisible(iso):
    """« 13 décembre 2026 » (date locale) ou None."""
    j = date_locale(iso)        # peut lever FuseauIndisponible : géré par provenance()
    if not j:
        return None
    d = datetime.datetime.strptime(j, "%Y-%m-%d")
    return "%d %s %d" % (d.day, MOIS[d.month - 1], d.year)


def provenance(fichier, historique=None, fiche=None, est_lien_distant=None):
    """fichier : movieFile / episodeFile (dateAdded, releaseGroup, quality, sceneName, originalFilePath, path, id) ou {} ;
    historique : enregistrements d'historique de CE fichier (eventType, date, sourceTitle, data.fileId) ; fiche : entrée de fiche-image.json.
    -> {source, equipe, arrivee, lieu, phrase}. Les champs inconnus restent null."""
    fichier, fiche = fichier or {}, fiche or {}
    imports = [h for h in (historique or []) if h.get("eventType") == "downloadFolderImported"
               and fichier.get("id") is not None and str((h.get("data") or {}).get("fileId") or "") == str(fichier["id"])]   # sans fileId : jamais attribué
    imports.sort(key=lambda h: str(h.get("date") or ""))
    noms = [fiche.get("nom_origine"), fichier.get("sceneName")] + [h.get("sourceTitle") for h in imports] + \
           [os.path.basename(fichier.get("originalFilePath") or "")]
    q = (fichier.get("quality") or {}).get("quality") or {}
    qualite = " ".join(str(q.get(c) or "") for c in ("name", "source", "modifier") if q.get(c) not in (None, "none", "unknown", "Unknown"))
    code, lib = source_de(" ".join(n for n in noms if n) + " " + (qualite or ""))
    equipe = fichier.get("releaseGroup") or next((h["data"]["releaseGroup"] for h in imports if (h.get("data") or {}).get("releaseGroup")), None) or next((e for e in (equipe_de(n) for n in noms if n) if e), None)
    iso = fichier.get("dateAdded") or (imports[0].get("date") if imports else None)
    lieu = lieu_de(fichier.get("path") or fiche.get("chemin"), fiche.get("provenance"), est_lien_distant)
    avert = None
    try:
        arrivee = date_lisible(iso) if iso else None
        jour = date_locale(iso) if arrivee else None
    except FuseauIndisponible as e:
        arrivee = jour = None
        avert = "date d'arrivée non affichée : " + str(e)
    morceaux = []
    if lib: morceaux.append("source : " + lib)
    if equipe: morceaux.append("équipe " + equipe)
    if arrivee: morceaux.append("arrivé le " + arrivee)
    if avert: morceaux.append(avert)
    morceaux.append(LIEUX[lieu])
    return {"source": {"code": code, "libelle": lib} if code else None, "equipe": equipe,
            "arrivee": {"iso": jour, "lisible": arrivee} if arrivee else None, "avertissement": avert,
            "lieu": {"code": lieu, "libelle": LIEUX[lieu]}, "phrase": " · ".join(morceaux)}


def _cle():
    for nom, var in (("apps.env", "RADARR_API_KEY="), ("radarr.env", "RADARR__AUTH__APIKEY=")):
        try:
            for l in open(os.path.join(PILE, "secrets", nom), encoding="utf-8"):
                if l.startswith(var) and l.split("=", 1)[1].strip():
                    return l.split("=", 1)[1].strip()
        except OSError:
            pass
    return ""


def _cle_sonarr():
    try:
        for l in open(os.path.join(PILE, "secrets", "apps.env"), encoding="utf-8"):
            if l.startswith("SONARR_API_KEY="):
                return l.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def _get(base, chemin, k):
    req = urllib.request.Request(base + "/api/v3" + chemin, headers={"X-Api-Key": k})   # GET : rien n'est envoyé
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main(argv):
    a = [x for x in argv if x != "--json"]
    if len(a) != 2 or a[0] not in ("--radarr", "--sonarr") or not a[1].isdigit():
        print("usage : provenance.py (--radarr TMDB | --sonarr EPISODEFILEID) [--json]", file=sys.stderr)
        return 2
    try:
        if a[0] == "--radarr":
            k = _cle()
            film = (_get(RADARR, "/movie?tmdbId=" + a[1], k) or [{}])[0]
            h = _get(RADARR, "/history/movie?movieId=%s" % film.get("id"), k) if film.get("id") else []
            res = provenance(film.get("movieFile"), h, None, lien_distant_hote)
        else:
            res = provenance(_get(SONARR, "/episodefile/" + a[1], _cle_sonarr()), None, None, lien_distant_hote)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        print("service injoignable ou réponse illisible (%s)" % type(e).__name__)
        return 1
    print(json.dumps(res, ensure_ascii=False) if "--json" in argv else res["phrase"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
