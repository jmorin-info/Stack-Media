#!/usr/bin/env python3
"""bazarr-films-vo.py (coherence-20261225, constat 4 ; accord de jmorin du 25/12) : sous-titres français EXTERNES (.fr.srt à côté du fichier)
pour les films en version originale qui n'en ont pas, cherchés par Bazarr, étalés.

Pourquoi : sur le téléphone, VLC et Infuse ouvrent le fichier original par un lien et prennent la piste de sous-titres « par défaut »
(souvent l'anglais) ; un .srt français externe peut leur être passé avec le lien (paramètre `sub`). Les pistes intégrées ne servent pas.

Films retenus : origine non française (Radarr), piste audio de la langue d'origine présente (Radarr), AUCUN sous-titre français externe
non forcé (Bazarr, champ `path`). Ordre : bientôt regardé (intelligence/anticiper/priorite.json), puis Ma liste (tous profils), puis le
reste (ajouts récents d'abord).
Recherche : Bazarr seul (PATCH /api/movies/subtitles, fr, non forcé, non malentendant), ses fournisseurs habituels, sa synchronisation
habituelle (use_subsync) ; AUCUN sous-titre généré ici, aucun fichier vidéo touché, rien d'écrasé (seuls les films SANS .srt français
externe sont cherchés ; Bazarr écrit <nom>.fr.srt à côté).
Rythme : PAR_PASSAGE recherches par passage, PAUSE s d'écart, deux passages par jour (minuterie media-bazarr-films-vo) : quelques dizaines
par jour, sous les limites des fournisseurs. Un film sans résultat est relancé après RELANCE_J jours, ESSAIS_MAX fois au plus.
Bilan : une ligne « Sous-titres français ajoutés : N » par passage qui en a trouvé (classe B, au bilan).
usage : python3 -I bazarr-films-vo.py --etat | --simuler [--n N] | --appliquer [--n N] | --retour
        --retour : arrête la minuterie (les .srt déjà posés restent : ce sont des fichiers à côté, sans effet sur la vidéo)."""
import json, os, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
try:                                                             # ia-autour-20261225 : la décision est DITE (journal de nuit), jamais devinée
    sys.path.append('/srv/media-stack/scripts/intelligence'); import journal_ecrire as JE
except Exception:                                                # le journal ne doit jamais empêcher la tâche de tourner
    class JE:
        decision = staticmethod(lambda *a, **k: False)

DOSSIER = os.environ.get("BAZARR_VO_ETAT", "/var/lib/media-bazarr-vo")
ETAT = DOSSIER + "/etat.json"
JOURNAL = DOSSIER + "/vo.log"
BAZARR, RADARR = "http://127.0.0.1:6767", "http://127.0.0.1:7878/api/v3"
DATA = "/srv/media-stack/config/demandes/data"
PRIORITE = DATA + "/intelligence/anticiper/priorite.json"
MA_LISTE = DATA + "/ma-liste.json"
PAR_PASSAGE, PAUSE, ATTENTE = 15, 60, 90
RELANCE_J, ESSAIS_MAX = 14, 3
LANGUES = {"english": "eng", "japanese": "jpn", "spanish": "spa", "german": "ger", "italian": "ita", "korean": "kor", "chinese": "chi",
           "mandarin": "chi", "cantonese": "chi", "portuguese": "por", "russian": "rus", "swedish": "swe", "danish": "dan", "norwegian": "nor",
           "dutch": "dut", "hindi": "hin", "turkish": "tur", "polish": "pol", "thai": "tha", "hebrew": "heb", "arabic": "ara", "finnish": "fin",
           "icelandic": "ice", "greek": "gre", "persian": "per", "indonesian": "ind", "czech": "cze", "hungarian": "hun", "romanian": "rum"}


def cle(nom):
    v = lc.env(nom, fichiers=("apps.env",))
    if not v:
        sys.exit("clé absente : " + nom)
    return v


def http(base, k, chemin, entete, methode="GET", delai=300):
    r = urllib.request.Request(base + chemin, method=methode, headers={entete: k})
    with urllib.request.urlopen(r, timeout=delai) as f:
        b = f.read()
    return json.loads(b) if b.strip() else None


def log(m):
    lc.journal(m, JOURNAL)


def charger():
    try:
        return json.load(open(ETAT))
    except (OSError, ValueError):
        return {"films": {}, "passages": []}


def sauver(e):
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    tmp = ETAT + ".tmp"
    json.dump(e, open(tmp, "w"), ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT)


def fr_externe(m):
    """Sous-titre français NON forcé posé à côté du fichier (Bazarr : `path` renseigné). Les pistes intégrées ne comptent pas."""
    return any(s.get("code2") == "fr" and not s.get("forced") and s.get("path") for s in m.get("subtitles") or [])


def code_origine(film):
    n = ((film.get("originalLanguage") or {}).get("name") or "").strip().lower()
    return "fre" if n == "french" else LANGUES.get(n, n[:3] if n else "")


ALTERNES = {"ger": ("ger", "deu"), "chi": ("chi", "zho"), "dut": ("dut", "nld"), "per": ("per", "fas"), "cze": ("cze", "ces"),
            "gre": ("gre", "ell"), "rum": ("rum", "ron"), "ice": ("ice", "isl")}


def vo_presente(film):
    """La piste de la langue d'origine est (ou peut être) dans le fichier, d'après Radarr (mediaInfo.audioLanguages : « eng/fre », « und »).
    Langue « und » (non étiquetée) : retenue (VO probable, un .srt français ne gêne pas) ; seules des langues connues SANS la VO
    (ex. « fre » seul : VF seule) écartent le film."""
    o = code_origine(film)
    langues = [x.strip().lower() for x in ((((film.get("movieFile") or {}).get("mediaInfo") or {}).get("audioLanguages")) or "").split("/") if x.strip()]
    if not o or not langues:
        return False
    if any(x in ALTERNES.get(o, (o,)) or x == ((film.get("originalLanguage") or {}).get("name") or "").lower() for x in langues):
        return True
    return any(x in ("und", "unk", "unknown") for x in langues)


def rangs_priorite(priorite, ma_liste):
    """{tmdb: (palier, rang)} : 0 = bientôt regardé, 1 = Ma liste ; absent = le reste."""
    out = {}
    for n, t in enumerate((priorite or {}).get("titres") or []):
        c = str((t or {}).get("cle") or "")
        if c.startswith("film-") and c[5:].isdigit():
            out.setdefault(int(c[5:]), (0, n))
    n = 0
    for profil in sorted((ma_liste or {}).keys()):
        for x in (ma_liste or {}).get(profil) or []:
            if x.get("type") == "movie" and x.get("tmdb"):
                out.setdefault(int(x["tmdb"]), (1, n)); n += 1
    return out


def candidats(films_radarr, films_bazarr, etat, rangs, maintenant=None):
    """Liste ordonnée des films à chercher et compteurs. Pure (testée hors ligne)."""
    maintenant = maintenant or time.time()
    bz = {m.get("radarrId"): m for m in films_bazarr}
    out, cpt = [], {"vo": 0, "avec_srt": 0, "sans_srt": 0, "attente": 0, "abandon": 0}
    for f in films_radarr:
        if not f.get("hasFile") or code_origine(f) in ("fre", "") or not vo_presente(f):
            continue
        m = bz.get(f["id"])
        if m is None:
            continue
        cpt["vo"] += 1
        if fr_externe(m):
            cpt["avec_srt"] += 1; continue
        cpt["sans_srt"] += 1
        d = (etat.get("films") or {}).get(str(f["id"])) or {}
        if d.get("essais", 0) >= ESSAIS_MAX:
            cpt["abandon"] += 1; continue
        if d.get("t") and maintenant - d["t"] < RELANCE_J * 86400:
            cpt["attente"] += 1; continue
        palier, rang = rangs.get(int(f.get("tmdbId") or 0), (2, 0))
        out.append({"id": f["id"], "tmdb": f.get("tmdbId"), "titre": "%s (%s)" % (f.get("title"), f.get("year")), "palier": palier, "rang": rang,
                    "ajoute": f.get("added") or "", "essais": d.get("essais", 0)})
    out.sort(key=lambda x: (x["palier"], x["rang"], x["essais"], [-ord(c) for c in x["ajoute"]]))
    return out, cpt


def passage(simuler, n, maintenant=None):
    kb, kr = cle("BAZARR_API_KEY"), cle("RADARR_API_KEY")
    etat = charger()
    try:
        priorite = json.load(open(PRIORITE))
    except (OSError, ValueError):
        priorite = {}
    try:
        ma_liste = json.load(open(MA_LISTE))
    except (OSError, ValueError):
        ma_liste = {}
    films_r = http(RADARR, kr, "/movie", "X-Api-Key", delai=300)
    films_b = http(BAZARR, kb, "/api/movies?start=0&length=-1", "X-API-KEY", delai=300)["data"]
    cand, cpt = candidats(films_r, films_b, etat, rangs_priorite(priorite, ma_liste), maintenant)
    paliers = [sum(1 for x in cand if x["palier"] == p) for p in (0, 1, 2)]
    log("films en VO : %d ; avec .srt français : %d ; sans : %d (à chercher maintenant %d : bientôt %d, Ma liste %d, reste %d ; en attente de "
        "relance %d ; abandonnés %d)%s" % (cpt["vo"], cpt["avec_srt"], cpt["sans_srt"], len(cand), paliers[0], paliers[1], paliers[2],
                                          cpt["attente"], cpt["abandon"], "  [simulation]" if simuler else ""))
    if simuler:
        for x in cand[:n]:
            log("  chercherait %s [%s]" % (x["titre"], ("bientôt", "Ma liste", "reste")[x["palier"]]))
        return cpt, cand
    trouves = []
    for i, x in enumerate(cand[:n]):
        debut = time.time()
        q = urllib.parse.urlencode({"radarrid": x["id"], "language": "fr", "forced": "False", "hi": "False"})
        res = "ok"
        try:
            http(BAZARR, kb, "/api/movies/subtitles?" + q, "X-API-KEY", "PATCH", delai=600)
        except urllib.error.HTTPError as ex:
            res = "HTTP %d" % ex.code
        except Exception as ex:
            res = type(ex).__name__
        ok, t0 = False, time.time()
        while True:                                   # la recherche Bazarr se termine en tâche de fond : on attend le .fr.srt
            try:
                m = http(BAZARR, kb, "/api/movies?radarrid%5B%5D=" + str(x["id"]), "X-API-KEY")["data"][0]
                ok = fr_externe(m)
            except Exception:
                ok = False
            if ok or time.time() - t0 > ATTENTE:
                break
            time.sleep(10)
        d = etat["films"].get(str(x["id"])) or {}
        etat["films"][str(x["id"])] = {"t": time.time(), "date": time.strftime("%F %T"), "res": "trouve" if ok else "rien",
                                      "essais": d.get("essais", 0) + (0 if ok else 1), "titre": x["titre"]}
        sauver(etat)
        if ok:
            trouves.append(x["titre"])
            JE.decision("sous-titres", "sous_titres_trouves", "langue", "il manquait des sous-titres français",
                        ("film-%s" % x["tmdb"]) if x.get("tmdb") else "film-r%s" % x["id"], titre=x["titre"], langue="fre")
        log("  %s [%s] : %s%s" % (x["titre"], ("bientôt", "Ma liste", "reste")[x["palier"]], "TROUVÉ" if ok else "rien pour l'instant",
                                   "" if res == "ok" or ok else " [" + res + "]"))
        if i < min(n, len(cand)) - 1:
            time.sleep(max(0, PAUSE - (time.time() - debut)))
    etat["passages"] = (etat.get("passages") or [])[-60:] + [{"date": time.strftime("%F %T"), "cherches": min(n, len(cand)),
                                                              "trouves": len(trouves), "restants": max(0, len(cand) - n)}]
    sauver(etat)
    log("passage : %d cherchés, %d trouvés, %d restants" % (min(n, len(cand)), len(trouves), max(0, len(cand) - n)))
    if trouves:
        lc.ntfy("Sous-titres français ajoutés : %d" % len(trouves), ", ".join(trouves[:8]) + (" …" if len(trouves) > 8 else ""), categorie="soustitres")
    return cpt, cand


def bilan():
    e = charger()
    t = sum(1 for v in e["films"].values() if v.get("res") == "trouve")
    print("films cherchés : %d ; .srt français trouvés : %d ; derniers passages :" % (len(e["films"]), t))
    for p in (e.get("passages") or [])[-6:]:
        print("  %s : %d cherchés, %d trouvés, %d restants" % (p["date"], p["cherches"], p["trouves"], p["restants"]))


def retour():
    subprocess.run(["systemctl", "disable", "--now", "media-bazarr-films-vo.timer"])
    print("minuterie arrêtée ; les .srt déjà posés restent (fichiers à côté, la vidéo n'est jamais touchée)")


if __name__ == "__main__":
    a = sys.argv[1:]
    try:
        os.nice(10)
    except OSError:
        pass
    n = int(a[a.index("--n") + 1]) if "--n" in a else PAR_PASSAGE
    if "--etat" in a:
        bilan()
    elif "--simuler" in a:
        passage(True, n)
    elif "--appliquer" in a:
        passage(False, n)
    elif "--retour" in a:
        retour()
    else:
        print("modes : --etat | --simuler [--n N] | --appliquer [--n N] | --retour")
        sys.exit(2)
