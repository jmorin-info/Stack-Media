#!/usr/bin/env python3
"""Nettoyage CIBLE de la bibliothèque Kodi (AM6B+) : retire les fiches dont le fichier a disparu DE LA STATION.

Pourquoi pas VideoLibrary.Clean : vérifié sur Kodi 21.3 (JSON-RPC 13.10), le paramètre « directory » ne limite PAS le
nettoyage (un Clean « directory » sur la station a supprimé le film d'un faux disque USB /var/media). Ici on décide nous-mêmes :
  - périmètre = uniquement les fiches dont le chemin commence par smb://<station>/media/ ou smb://<station>/trident/ ;
    tout le reste (/var/media/..., plugin://, /storage/...) est IGNORÉ ;
  - une fiche est retirée seulement si son fichier est absent sur la station (symlinks Decypharr suivis) ;
  - retrait par VideoLibrary.RemoveMovie / RemoveEpisode / RemoveTVShow (base uniquement, aucun fichier supprimé).
Garde-fous : racine indisponible (disque Trident, pool, montage AllDebrid) = rien pour ce périmètre ; plafond de retraits
(par périmètre : max(10, 3 %) sauf --max ; dépassé = rien retiré pour ce périmètre, code 0 + une notification ntfy de niveau 3,
V1-09) ; code 1 seulement si une racine est indisponible ; verrou KODI-VERROU respecté ; Kodi injoignable = report sans erreur.

usage : kodi-nettoyage-cible.py (--simuler|--appliquer) [--max N] [--ignorer-verrou]
Secrets lus dans secrets/*.env, jamais affichés.
"""
import base64, json, os, re, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = "/srv/media-stack"
SECRETS = os.environ.get("KIT_SECRETS", PILE + "/secrets")
STATION = os.environ.get("KIT_STATION_IP", "10.0.0.10")
HTTP_PORT = int(os.environ.get("KIT_KODI_PORT", "8080"))
# préfixe Kodi -> dossier station (mêmes correspondances que le conteneur media-samba)
PERIMETRES = [
    (f"smb://{STATION}/media/", "/srv/media/library/", "pool"),
    (f"smb://{STATION}/trident/films/", "/srv/media/trident/Films/", "trident-films"),
    (f"smb://{STATION}/trident/series/", "/srv/media/trident/Séries/", "trident-series"),
]
SYMLINK_CONTENEUR = ("/mnt/debrid/", "/srv/media/debrid/")   # chemin vu par le conteneur -> chemin hôte
RACINES_SAINES = {   # une racine doit répondre et être non vide, sinon le périmètre est sauté
    "pool": ["/srv/media/library/movies", "/srv/media/library/tv", "/srv/media/debrid/alldebrid/__all__"],
    "trident-films": ["/srv/media/trident/Films"],
    "trident-series": ["/srv/media/trident/Séries"],
}


def log(m):
    print(m, flush=True)


def env(p):
    d = {}
    if os.path.isfile(p):
        for l in open(p, encoding="utf-8"):
            l = l.strip()
            if l and not l.startswith("#") and "=" in l:
                k, v = l.split("=", 1)
                d[k] = v
    return d


S = {**env(SECRETS + "/media.env"), **env(SECRETS + "/apps.env")}
HOTE = os.environ.get("KIT_KODI_HOTE", S.get("COREELEC_HOST", ""))
AUTH = base64.b64encode(f"{S.get('KODI_WEB_USER','')}:{S.get('KODI_WEB_PASSWORD','')}".encode()).decode()


def rpc(methode, params=None, timeout=60):
    # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire (jamais Clean). KIT_KODI_HOTE / KIT_KODI_PORT = essais contre le faux hôte.
    essai = "KIT_KODI_HOTE" in os.environ or "KIT_KODI_PORT" in os.environ
    return lc.kodi_rpc(methode, params, timeout=timeout, hote=f"{HOTE}:{HTTP_PORT}" if essai else None)


def perimetre(chemin):
    for pref, racine, nom in PERIMETRES:
        if chemin.startswith(pref):
            return nom, racine + chemin[len(pref):]
    return None, None


def racine_saine(nom):
    for d in RACINES_SAINES[nom]:
        try:
            if not os.path.isdir(d) or not os.listdir(d):
                return False
        except OSError:
            return False
    if nom.startswith("trident") and not os.path.ismount("/srv/media/trident"):
        return False
    if nom == "pool" and not os.path.ismount("/srv/media/library"):
        return False
    return True


def existe(p):
    """Fichier présent sur la station ; un lien symbolique est suivi (cible Decypharr vue de l'hôte)."""
    try:
        if os.path.islink(p):
            cible = os.readlink(p)
            if cible.startswith(SYMLINK_CONTENEUR[0]):
                cible = SYMLINK_CONTENEUR[1] + cible[len(SYMLINK_CONTENEUR[0]):]
            elif not os.path.isabs(cible):
                cible = os.path.join(os.path.dirname(p), cible)
            return os.path.exists(cible)
        return os.path.exists(p)
    except OSError:
        return True   # doute = on garde


VIDEOS = (".mkv", ".mp4", ".avi", ".m2ts", ".ts", ".iso")
# Réparation 18/12 : une bande-annonce ou un bonus local (« movie-trailer.mp4 », « -sample », « -featurette »…) ne tient pas lieu du film.
BONUS = re.compile(r"(?:^|[-._ ])(trailer|sample|featurette|behindthescenes|deleted|deletedscene|interview|scene|short|extra|other|bonus)$", re.I)


def remplace(typ, local, saison, episode):
    """Vrai si une AUTRE vidéo présente tient lieu de ce fichier (même dossier ; même SxxEyy pour un épisode).
    Cas d'une version remplacée par une meilleure : la fiche est périmée, pas perdue, et ne compte pas dans le plafond."""
    d = os.path.dirname(local)
    try:
        noms = os.listdir(d)
    except OSError:
        return False
    motif = re.compile(r"S%02dE%02d(?!\d)" % (saison, episode), re.I) if typ == "episode" else None
    for f in noms:
        if (f.lower().endswith(VIDEOS) and not BONUS.search(os.path.splitext(f)[0]) and f != os.path.basename(local)
                and (motif is None or motif.search(f)) and existe(os.path.join(d, f))):
            return True
    return False


def main():
    args = sys.argv[1:]
    if not args or args[0] not in ("--simuler", "--appliquer"):
        print("usage : kodi-nettoyage-cible.py (--simuler|--appliquer) [--max N]", file=sys.stderr)
        return 2
    appliquer = args[0] == "--appliquer"
    plafond = int(args[args.index("--max") + 1]) if "--max" in args else None
    if os.path.exists(PILE + "/KODI-VERROU") and "--ignorer-verrou" not in args:   # option réservée à qui détient le verrou
        log("KODI-VERROU présent : nettoyage reporté")
        return 0
    if not HOTE:
        log("ERREUR : COREELEC_HOST absent des secrets")
        return 1
    try:
        rpc("JSONRPC.Ping", timeout=10)
    except Exception as e:
        log(f"Kodi injoignable ({type(e).__name__}) : nettoyage reporté")
        return 0
    if rpc("Player.GetActivePlayers"):
        log("lecture en cours : nettoyage reporté")
        return 0

    elements = []   # (type, id, chemin, périmètre)
    for m in rpc("VideoLibrary.GetMovies", {"properties": ["file"]}, 120).get("movies", []):
        elements.append(("movie", m["movieid"], m["file"], m["label"], 0, 0))
    for e in rpc("VideoLibrary.GetEpisodes", {"properties": ["file", "tvshowid", "season", "episode"]}, 180).get("episodes", []):
        elements.append(("episode", e["episodeid"], e["file"], e["label"], e.get("season", -1), e.get("episode", -1)))
    sains = {}
    manquants, remplaces, ignores, vus = {}, {}, 0, {}
    for typ, ident, chemin, libelle, saison, episode in elements:
        nom, local = perimetre(chemin)
        if nom is None:
            ignores += 1
            continue
        vus[nom] = vus.get(nom, 0) + 1
        if nom not in sains:
            sains[nom] = racine_saine(nom)
        if not sains[nom]:
            continue
        if not existe(local):
            cible = remplaces if remplace(typ, local, saison, episode) else manquants
            cible.setdefault(nom, []).append((typ, ident, chemin, libelle))
    log(f"fiches : {len(elements)} ; hors périmètre (USB /var/media, etc.) ignorées : {ignores}")
    code = 0
    a_retirer = []
    depasses = []
    for nom in sorted({p[2] for p in PERIMETRES}):
        n = vus.get(nom, 0)
        if n and not sains.get(nom, False):
            log(f"  [{nom}] racine station indisponible : périmètre SAUTÉ ({n} fiches conservées)")
            code = 1
            continue
        liste = manquants.get(nom, [])
        perimees = remplaces.get(nom, [])
        a_retirer += perimees   # version remplacée, fichier de remplacement présent : hors plafond
        limite = plafond if plafond is not None else max(10, int(n * 0.03))
        log(f"  [{nom}] {n} fiches, {len(perimees)} périmée(s) (version remplacée), {len(liste)} sans fichier (plafond {limite})")
        if len(liste) > limite:
            # V1-09 (B1-10) : plafond dépassé = garde-fou qui a JOUÉ, pas une panne : code 0 + une notification ntfy (niveau 3).
            # Le code 1 reste réservé à une racine indisponible.
            log(f"  [{nom}] plafond dépassé : {len(liste)} fiche(s) orpheline(s) > {limite}, rien retiré pour ce périmètre "
                f"(contrôler, puis relancer avec --max {len(liste)})")
            depasses.append(f"{nom} : {len(liste)} > {limite}")
            continue
        a_retirer += liste
    for typ, ident, chemin, libelle in a_retirer:
        log(f"  {'RETRAIT' if appliquer else 'à retirer'} {typ} {ident} : {libelle} ({chemin})")
        if appliquer:
            rpc({"movie": "VideoLibrary.RemoveMovie", "episode": "VideoLibrary.RemoveEpisode"}[typ],
                {{"movie": "movieid", "episode": "episodeid"}[typ]: ident})
    if appliquer and a_retirer:
        # séries sans aucun épisode dont le dossier station a disparu
        eps = {e["tvshowid"] for e in rpc("VideoLibrary.GetEpisodes", {"properties": ["tvshowid"]}, 180).get("episodes", [])}
        for t in rpc("VideoLibrary.GetTVShows", {"properties": ["file"]}, 120).get("tvshows", []):
            nom, local = perimetre(t["file"])
            if nom and sains.get(nom) and t["tvshowid"] not in eps and not os.path.isdir(local):
                log(f"  RETRAIT série vide {t['tvshowid']} : {t['label']}")
                rpc("VideoLibrary.RemoveTVShow", {"tvshowid": t["tvshowid"]})
    log(f"terminé : {len(a_retirer)} fiche(s) {'retirée(s)' if appliquer else 'à retirer (simulation)'}")
    if depasses:
        msg = ("Nettoyage Kodi : plafond dépassé, rien retiré pour " + " ; ".join(depasses)
               + ". Contrôler les fiches orphelines puis relancer kodi-nettoyage-cible.py --appliquer --max N.")
        if appliquer:
            ntfy("Nettoyage Kodi : plafond dépassé", msg)
        else:
            log("  (simulation : notification ntfy non envoyée) " + msg)
    return code


def ntfy(titre, message):
    """Une notification par lib_commun.ntfy (2e passe homepage-ntfy-20261222 : famille « box », priorité « à voir », lien vers Homepage).
    Jeton jamais affiché ; échec d'envoi = journalisé, sans erreur."""
    # bilan-matin-20261223 : heures calmes -> sujet media-nuit (repris par le bilan du matin)
    try:
        import nuit_calme; sujet = nuit_calme.sujet()
    except Exception:
        sujet = None
    if lc.ntfy(titre, message, 3, topic=sujet):
        log("  ntfy : notification envoyée")
    else:
        log("  ntfy : envoi impossible (jeton absent ou serveur injoignable)")


if __name__ == "__main__":
    sys.exit(main())
