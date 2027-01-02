#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""st-calage.py (st-calage-20261228) : contrôle, sur la PAROLE, le calage des sous-titres français et anglais posés récemment par Bazarr.

Pourquoi : l'audit du 28/12 comparait deux sous-titres entre eux ; il ne voit rien quand les deux dérivent pareil ou quand l'un manque
(une saison entière en avance de 5 à 13 s, une autre en retard de 4 s). Ici la référence est la piste audio.

Mesure : énergie de la bande vocale (250-3400 Hz, 10 valeurs par seconde) sur 5 extraits de 4 min, corrélée aux répliques ; un extrait
compte s'il a un maximum net. BON : tous les extraits nets à 0,6 s près. DÉCALÉ : au moins deux à plus de 1 s. Sinon INDÉCIS.
Calage : pour chaque réplique, contraste entre la parole pendant et juste autour ; décalage constant ou par paliers (coupures) par
Viterbi. Une cadence d'image fausse (25 / 24 / 23,976 i/s) est cherchée sur toute la piste et corrigée d'abord. La version calée est mesurée à son tour sur 10 extraits et n'est retenue que si elle est nette et bonne, fin comprise (accepte()).
Validé le 28/12 sur 3 épisodes dont la réponse était connue (écart médian 0,1 à 0,2 s).

Périmètre : vrais fichiers locaux seulement (jamais un lien, jamais le débrideur) ; au-delà de DEBIT_MAX (remux), la
référence n'est plus la parole mais les sous-titres intégrés, lus sur quelques passages (sur_integres), sous-titres d'au moins 60 répliques (les fichiers vidés exprès, texte gravé dans l'image, sont donc ignorés).
Les titres signalés « Sous-titres décalés » depuis la page passent en premier (calage-signales-20270102), même sortis de la fenêtre de jours ;
un fichier déjà mesuré et inchangé depuis n'est pas remesuré (le résultat serait le même) : son état est seulement redit.
Rien ne se fait pendant une lecture sur la box (lecture seule de son état). Seuls les horodatages changent, jamais le texte.

usage : python3 st-calage.py --simuler   [--jours N] [--n N] [--refaire] [--fichier X.srt]...   mesure et propose ; n'écrit que l'état des mesures
        python3 st-calage.py --appliquer [mêmes options]                            remplace les décalés acceptés, après sauvegarde
        python3 st-calage.py --retour [MOTIF | --lot ID]                            remet les originaux (tous, un titre, ou un passage)
Un fichier remis par --retour est noté « remis » dans l'état (contre-lecture-st-20261229) : il n'est plus ni mesuré ni recalé tant
qu'il n'a pas changé (taille, date), même nommé par --fichier ; --refaire lève cette protection.
Minuterie media-st-calage.timer (06:20, --appliquer) ; un message ntfy sans sonnerie si quelque chose a été recalé.
État, journal et originaux : /var/lib/media-st-calage (ST_CALAGE_ETAT)."""
import hashlib, importlib.util, json, os, re, shutil, sqlite3, stat, subprocess, sys, time

import numpy as np

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import lib_commun as lc   # noqa: E402
DOSSIER = os.environ.get("ST_CALAGE_ETAT", "/var/lib/media-st-calage")
ETAT, JOURNAL = DOSSIER + "/etat.json", DOSSIER + "/journal.json"
BAZARR_DB = "file:/srv/media-stack/config/bazarr/db/bazarr.db?mode=ro"
SIGNALES = os.environ.get("ST_CALAGE_SIGNALES", "/srv/media-stack/config/demandes/data/integrite/signalements.json")   # écrit par la page (retro.signaler)
SIGNALES_J = 60                              # même durée que la page
RACINES = (("/data/trident/films", "/srv/media/trident/Films"), ("/data/trident/series", "/srv/media/trident/Séries"),
           ("/data/library", "/srv/media/library"))
VIDEOS = (".mkv", ".mp4", ".avi", ".m4v")
DEBIT_MAX, REPLIQUES_MIN, N_DEFAUT, JOURS = 12e6, 60, 20, 3
ATTENTE_J = 21                               # un sous-titre vu dans la fenêtre attend sa mesure au plus 21 jours
EXTRAIT, POINTS, POINTS_FIN = 240, (.12, .3, .48, .66, .84), (.05, .14, .23, .32, .41, .5, .59, .68, .77, .86, .92)
MARGE, NET, BON, MAUVAIS = 40, .06, .6, 1.0
PASSAGE, POINTS_INT, POINTS_INT_FIN = 130, (.08, .8, .25, .6, .42, .7, .14, .5, .88), (.16, .75, .34, .55, .2, .65, .47)
COUTS = (10., 16., 30.)
CADENCES, DERIVE_MAX = (1., 25 / 23.976, 23.976 / 25, 24 / 23.976, 23.976 / 24, 25 / 24, 24 / 25), 150
HORO = re.compile(rb"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})(\s*-->\s*)(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})")


# ------------------------------------------------------------------------------------------------ fichiers .srt
def lire(p):
    with open(p, "rb") as f:
        b = f.read()

    def t(g, i):
        return int(g[i]) * 3600 + int(g[i + 1]) * 60 + int(g[i + 2]) + int(g[i + 3]) / 1000
    return b, [(t(m.groups(), 0), t(m.groups(), 5)) for m in HORO.finditer(b)]


def horo(t):
    t = max(0, round(t * 1000))
    return b"%02d:%02d:%02d,%03d" % (t // 3600000, t // 60000 % 60, t // 1000 % 60, t % 1000)


def reecrire(b, temps):
    it = iter(temps)

    def f(m):
        a, z = next(it)
        return horo(a) + m.group(5) + horo(z)
    return HORO.sub(f, b)


def decaler(ts, o):
    """Horodatages décalés de o (par réplique) ; à un palier, une réplique ne chevauche pas la suivante si elle ne le faisait pas."""
    n = [[a + d, z + d] for (a, z), d in zip(ts, o)]
    for i in range(len(n) - 1):
        if ts[i][1] <= ts[i + 1][0] + .001 and n[i][1] > n[i + 1][0]:
            n[i][1] = max(n[i][0] + .3, n[i + 1][0] - .04)
    return n


# ------------------------------------------------------------------------------------------------ mesure
def conteneur(p):
    for c, h in RACINES:
        if p.startswith(h + "/"):
            return c + p[len(h):]
    return None


def hote(p):
    for c, h in RACINES:
        if p.startswith(c + "/"):
            return h + p[len(c):]
    return None


def duree(video):
    r = subprocess.run(["docker", "exec", "media-bazarr", "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                        conteneur(video)], capture_output=True, text=True, timeout=60)
    try:
        return float(r.stdout)
    except ValueError:
        if r.returncode:                     # chaine-langues-20261228 : conteneur arrêté ou ffprobe en échec = panne passagère, pas une vidéo
            raise OSError("ffprobe : code %d" % r.returncode)   # courte : rien n'est noté, le fichier sera repris au passage suivant
        return 0.0


def energie(video, debut, n):
    """Énergie vocale centrée réduite, 10 valeurs par seconde (ffmpeg du conteneur Bazarr, lecture seule, priorité basse)."""
    r = subprocess.run(["docker", "exec", "media-bazarr", "nice", "-n", "15", "ffmpeg", "-v", "error", "-threads", "1", "-ss", str(int(debut)),
                        "-t", str(int(n)), "-i", conteneur(video), "-map", "0:a:0", "-vn", "-af", "highpass=f=250,lowpass=f=3400", "-ac", "1",
                        "-ar", "8000", "-f", "s16le", "-"], capture_output=True, timeout=900)
    x = np.frombuffer(r.stdout[:len(r.stdout) // 2 * 2], dtype="<i2").astype(float)
    k = len(x) // 800
    if k < 600:
        return np.zeros(0)
    e = np.log10(np.sqrt((x[:k * 800].reshape(k, 800) ** 2).mean(1)) + 10)
    return (e - e.mean()) / (e.std() + 1e-9)


def mesurer(e, debut, ts, marge=MARGE):
    """(décalage à AJOUTER aux répliques pour tomber sur la parole, net ?) sur un extrait."""
    n = len(e)
    if not n:
        return 0.0, False
    T = np.zeros(n + 20 * marge)
    for a, z in ts:
        i, j = int((a - debut + marge) * 10), int((min(z, a + 6) - debut + marge) * 10)
        if j > 0 and i < len(T):
            T[max(0, i):j] = 1
    sc = []
    for s in range(0, 20 * marge, 2):
        w = T[s:s + n]
        f = w.mean()
        sc.append(((w - f) * e).mean() / (np.sqrt(f * (1 - f)) + 1e-3) if .1 < f < .97 else -1)
    sc = np.array(sc)
    b = int(sc.argmax())
    z = sc.copy()
    z[max(0, b - 15):b + 16] = -1
    return round(marge - b * 2 / 10, 1), bool(sc[b] - z.max() >= NET)


def verdict(mes):
    """[(décalage, net)] -> BON | DECALE | INDECIS. Un maximum collé au bord de la fenêtre n'est pas une mesure."""
    v = [d for d, net in mes if net and abs(d) < MARGE - 2]
    if len(v) < 2:
        return "INDECIS"
    if all(abs(d) <= BON for d in v):
        return "BON"
    return "DECALE" if sum(abs(d) > MAUVAIS for d in v) >= 2 else "INDECIS"


def accepte(mes):
    """Version calée retenue : au moins 5 extraits nets à BON près, AUCUN extrait net entre BON et 10 s (vrai défaut de calage), et au plus
    un maximum lointain (au-delà de 10 s : musique ou bruit, pas un décalage)."""
    v = [abs(d) for d, net in mes if net]
    return sum(d <= BON for d in v) >= 5 and not any(BON < d <= 10 for d in v) and sum(d > 10 for d in v) <= 1


def aligner(F, P):
    """Débuts de répliques F contre instants P d'une piste intégrée du même passage -> (décalage à ajouter, part expliquée, 2e part)."""
    if len(F) < 6 or len(P) < 6:
        return None
    F, P, S = np.array(F), np.array(P), np.arange(-15, 15.01, .05)
    f = np.array([(np.abs((F[:, None] + s) - P[None]).min(1) < .2).mean() for s in S])
    b = int(f.argmax())
    z = f.copy()
    z[max(0, b - 10):b + 11] = 0
    ok = S[f >= f[b] - 1e-9]
    return round(float(np.median(ok[np.abs(ok - S[b]) < .6])), 2), round(float(f[b]), 2), round(float(z.max()), 2)


def pistes_integrees(video):
    """Index des pistes de sous-titres français puis anglais du fichier, hors « forced »."""
    r = subprocess.run(["docker", "exec", "media-bazarr", "ffprobe", "-v", "error", "-select_streams", "s", "-show_entries",
                        "stream=index:stream_tags=language,title:stream_disposition=forced", "-of", "json", conteneur(video)],
                       capture_output=True, text=True, timeout=120)
    try:
        j = json.loads(r.stdout or "{}").get("streams", [])
    except ValueError:
        return []
    out = [(s.get("tags", {}).get("language", ""), int(s["index"])) for s in j if not s.get("disposition", {}).get("forced")
           and "forc" not in (s.get("tags", {}).get("title") or "").lower()]
    return [i for g in (("fre", "fra"), ("eng",)) for lg, i in out if lg in g]


def instants(video, pistes, debut, n):
    """{index: [instants]} des sous-titres intégrés entre debut et debut + n (lecture partielle, même pour un remux)."""
    r = subprocess.run(["docker", "exec", "media-bazarr", "nice", "-n", "15", "ffprobe", "-v", "error", "-read_intervals", "%d%%+%d" % (debut, n),
                        "-show_entries", "packet=stream_index,pts_time", "-of", "csv=p=0", "-select_streams", "s", conteneur(video)],
                       capture_output=True, text=True, timeout=900)
    q = {}
    for l in r.stdout.split("\n"):
        x = l.split(",")
        if len(x) >= 2 and x[0].isdigit() and int(x[0]) in pistes and re.match(r"^[\d.]+$", x[1]):
            q.setdefault(int(x[0]), []).append(float(x[1]))
    return q


def sur_integres(video, d, ts, points, assez=5):
    """st-interne-20261228 : [décalage] par passage, d'après la piste intégrée qui explique le mieux les répliques. Un passage compte si au
    moins 85 % des répliques y tombent à 0,2 s près (60 % si le texte est découpé autrement) et si aucun autre décalage n'en explique
    presque autant. Arrêt dès `assez` passages."""
    pistes, par = pistes_integrees(video)[:8], {}
    if not pistes:
        return []
    for x in points:
        a = int(d * x)
        q = instants(video, set(pistes), a, PASSAGE)
        F = [t for t, _ in ts if a + 15 <= t <= a + PASSAGE - 15]
        for i in pistes:
            m = aligner(F, q.get(i, []))
            if m and (m[1] >= .85 and m[1] - m[2] >= .2 or m[1] >= .6 and m[1] - m[2] >= .3):
                par.setdefault(i, []).append(m[0])
        if any(len(y) >= assez for y in par.values()):
            break
    return max((par[i] for i in pistes if i in par), key=len, default=[])


def examiner_lourd(video, d, b, ts):
    """Remux : la piste audio obligerait à lire des dizaines de Go. Seul un décalage CONSTANT est corrigé : revérifié
    ailleurs sur 3 passages, ou mesuré pareil sur au moins 4 sans aucun démenti."""
    m = sur_integres(video, d, ts, POINTS_INT)
    if len(m) < 3:
        return {"etat": "ECARTE", "raison": "gros film sans sous-titre intégré comparable", "mesures": m}
    if all(abs(x) <= BON for x in m):
        return {"etat": "BON", "mesures": m}
    r = {"etat": "DECALE", "mesures": m, "accepte": False, "paliers": "sur les sous-titres intégrés : " + " ".join("%+.1f" % x for x in m)}
    if max(m) - min(m) > .4:
        r["paliers"] += " (variable)"
        return r
    n = [(a + float(np.median(m)), z + float(np.median(m))) for a, z in ts]
    ap = sur_integres(video, d, n, POINTS_INT_FIN)
    r.update(apres=ap, accepte=(len(ap) >= 3 or len(m) >= 4) and all(abs(x) <= .4 for x in ap))
    if r["accepte"]:
        r["contenu"] = reecrire(b, n)
    return r


def cadence_probable(e, ts):
    """(rapport, décalage) si le sous-titre a été fait pour une autre cadence d'image (25 i/s contre 23,976 : plus de 2 s de dérive par
    minute, invisible aux mesures par extraits, qui répondent INDÉCIS ; 32 épisodes d'une même série le 28/12). Corrélation de toute la
    piste audio avec les répliques étirées, à +/- DERIVE_MAX s. None si rien de net ou si la cadence est déjà la bonne."""
    n, vus = len(e), []
    N, k = 2 * n, np.arange(-DERIVE_MAX * 10, DERIVE_MAX * 10 + 1)
    F = np.fft.rfft(e, N)
    for x in CADENCES:
        w = np.zeros(n)
        for a, z in ts:
            w[max(0, int(a * x * 10)):max(0, int(min(z, a + 6) * x * 10))] = 1
        w = (w - w.mean()) / (w.std() + 1e-9)
        c = (np.fft.irfft(F * np.conj(np.fft.rfft(w, N)), N) / n)[k]
        b = int(c.argmax())
        z = c.copy()
        z[max(0, b - 20):b + 21] = -9
        vus.append((float(c[b]), float(c[b] - z.max()), x, k[b] / 10))
    note, ecart, x, d = max(vus)
    return (x, d) if x != 1. and note >= .1 and ecart >= .05 else None


def paliers_confirmes(e, n, o):
    """Chaque palier (décalage constant) d'une version calée à paliers doit être confirmé par au moins une mesure à lui, fine (fenêtre de
    10 s), et démenti par aucune : à la fin d'un épisode, parole et chanson mêlées donnaient un faux palier de 1,9 s (1x11, 28/12)."""
    coupes = [0] + [i for i in range(1, len(o)) if abs(o[i] - o[i - 1]) > .05] + [len(o)]
    if len(coupes) == 2:
        return True
    for i, j in zip(coupes, coupes[1:]):
        a, z = n[i][0], n[j - 1][1]
        pas = max(60, min(120, (z - a) / 3))
        mes = [mesurer(e[int(x * 10):int(min(x + pas, z) * 10)], x, n, 10) for x in np.arange(a, max(a + 1, z - pas / 2), pas) if min(x + pas, z) - x >= 40]
        v = [abs(d) for d, net in mes if net and abs(d) < 8]
        if not v or sum(d <= BON for d in v) <= sum(d > BON for d in v):
            return False
    return True


def caler(ts, e, lo=-15., hi=22., cout=10.):
    """Décalage par réplique : contraste de parole pendant / juste autour, Viterbi où changer de décalage coûte `cout`."""
    S, c, n = np.arange(lo, hi + .01, .1), np.concatenate([[0], np.cumsum(e)]), len(e)

    def moy(a, z):
        i = np.clip((a * 10).round().astype(int), 0, n - 1)
        j = np.maximum(np.clip((z * 10).round().astype(int), 1, n), i + 1)
        return (c[j] - c[i]) / (j - i)
    E = []
    for k, (a, z) in enumerate(ts):
        z = min(z, a + 6)
        av, ap = ts[k - 1][1] if k else 0, ts[k + 1][0] if k + 1 < len(ts) else z + 9
        r, o, w = moy(a + S, z + S), 0, 0
        if a - av > .5:
            o, w = o + moy(a + S - min(1., a - av), a + S - .1), w + 1
        if ap - z > .5:
            o, w = o + moy(z + S + .2, z + S + min(1.2, ap - z)), w + 1
        E.append((r - o / w) * min(1, (z - a) / 1.5) if w else r * .3)
    a, B = E[0].copy(), np.zeros((len(E), len(S)), int)
    for i in range(1, len(E)):
        j = a.argmax()
        reste = a >= a[j] - cout
        B[i] = np.where(reste, np.arange(len(S)), j)
        a = np.where(reste, a, a[j] - cout) + E[i]
    k, o = int(a.argmax()), np.zeros(len(E))
    for i in range(len(E) - 1, -1, -1):
        o[i] = S[k]
        k = B[i][k]
    return o


def paliers(ts, o):
    return " ".join("%d:%02d %+.1f" % (t // 60, t % 60, d) for t, d in
                    [(0, o[0])] + [(ts[i][0], o[i]) for i in range(1, len(o)) if abs(o[i] - o[i - 1]) > .05])


# ------------------------------------------------------------------------------------------------ état et choix
def charger(p, vide):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return vide


def sauver(p, d):
    os.makedirs(DOSSIER, exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def local(p):
    """Vrai fichier d'une racine connue : ni lien, ni débrideur."""
    try:
        return conteneur(p) is not None and stat.S_ISREG(os.lstat(p).st_mode) and os.path.realpath(p) == p and "/debrid" not in p
    except OSError:
        return False


def video_de(srt):
    d, n = os.path.split(srt)
    try:
        c = [f for f in os.listdir(d) if f.lower().endswith(VIDEOS) and n.startswith(os.path.splitext(f)[0] + ".")]
    except OSError:
        return None
    return os.path.join(d, max(c, key=len)) if c else None


def recents(jours):
    """Sous-titres fr / en posés ou remplacés par Bazarr depuis `jours` jours (historique, lecture seule), du plus récent au plus ancien."""
    out = []
    c = sqlite3.connect(BAZARR_DB, uri=True)
    try:
        for t in ("table_history", "table_history_movie"):
            for p, q in c.execute("select subtitles_path, max(timestamp) from %s where action in (1, 2, 3, 6) and subtitles_path is not null "
                                  "and timestamp >= datetime('now', ?) group by subtitles_path" % t, ("-%d days" % jours,)):
                out.append((str(q), p))
    finally:
        c.close()
    return [hote(p) or p for _, p in sorted(out, reverse=True) if re.search(r"\.(fr|en)(\.\w+)*\.srt$", p or "") and ".forced." not in p]


def signales(maintenant=None, fichier=None, base=None):
    """calage-signales-20270102 : .srt fr / en à côté des vidéos signalées « Sous-titres décalés » depuis la page, du signalement le plus récent
    au plus ancien. Lecture seule ; fichier absent ou abîmé, titre inconnu de Bazarr, lien ou dossier illisible : rien pour ce titre, jamais d'erreur."""
    maintenant, out = maintenant or time.time(), []
    try:
        with open(fichier or SIGNALES, encoding="utf-8") as f:
            d = json.load(f)
        L = [x for x in d["signalements"] if isinstance(x, dict) and x.get("choix") == "sous-titres" and isinstance(x.get("tmdb"), int)
             and isinstance(x.get("quand"), (int, float)) and 0 <= maintenant - x["quand"] <= SIGNALES_J * 86400]
        c = sqlite3.connect(base or BAZARR_DB, uri=True)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        return []
    try:
        for x in sorted(L, key=lambda x: -x["quand"]):
            if x.get("type") == "movie":
                q = c.execute("select path from table_movies where cast(tmdbId as text) = ?", (str(x["tmdb"]),))
            elif x.get("type") == "episode":
                q = c.execute("select e.path from table_episodes e join table_shows s on s.sonarrSeriesId = e.sonarrSeriesId "
                              "where cast(s.tmdbId as text) = ? and e.season = ? and e.episode = ?", (str(x["tmdb"]), x.get("saison"), x.get("episode")))
            else:
                continue
            for (v,) in q.fetchall():
                v = hote(v or "")
                if not v or os.path.islink(v):
                    continue
                base_v = os.path.splitext(os.path.basename(v))[0] + "."
                try:
                    noms = sorted(os.listdir(os.path.dirname(v)))
                except OSError:
                    continue
                out += [p for n in noms if n.startswith(base_v) and re.fullmatch(r"(fr|en)(\.(hi|sdh|cc))?\.srt", n[len(base_v):])
                        for p in [os.path.join(os.path.dirname(v), n)] if p not in out]
    except sqlite3.Error:
        pass
    finally:
        c.close()
    return out


def lecture_en_cours():
    sp = importlib.util.spec_from_file_location("st", os.path.join(ICI, "st-traduire-nuit.py"))
    st = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(st)
    return st.lecture_en_cours


# ------------------------------------------------------------------------------------------------ passage
def examiner(srt):
    """-> dict(etat, ...) ; « contenu » (octets calés) seulement si DECALE et accepté."""
    v = video_de(srt)
    if not v or not local(v) or not local(srt):
        return {"etat": "ECARTE", "raison": "vidéo absente, lien ou débrideur"}
    b, ts = lire(srt)
    if len(ts) < REPLIQUES_MIN:
        return {"etat": "ECARTE", "raison": "%d répliques" % len(ts)}
    d = duree(v)
    if d < 600:
        return {"etat": "ECARTE", "raison": "durée inconnue ou courte"}
    if os.path.getsize(v) * 8 / d > DEBIT_MAX:
        return examiner_lourd(v, d, b, ts)
    mes = [mesurer(energie(v, d * x, EXTRAIT), int(d * x), ts) for x in POINTS]
    r = {"etat": verdict(mes), "mesures": mes}
    if r["etat"] == "BON":
        return r
    e = energie(v, 0, d)
    if len(e) < 6000:                        # chaine-langues-20261228 : piste audio illisible (moins de 10 min décodées) : la recherche de
        raise OSError("piste audio illisible")   # cadence plantait (FFT de 0 point) et arrêtait tout le passage ; « mesure impossible »
    cad, base = cadence_probable(e, ts), ts
    if cad:
        base = [(a * cad[0] + cad[1], z * cad[0] + cad[1]) for a, z in ts]
        r.update(etat="DECALE", cadence="x %.4f %+.1f s" % cad)
    elif r["etat"] != "DECALE":
        return r
    for cout in COUTS:                       # refusé : on retente avec moins de paliers
        o = caler(base, e, *((-6., 6.) if cad else ()), cout=cout)
        n = decaler(base, o)
        ap = [mesurer(e[int(d * x) * 10:(int(d * x) + EXTRAIT) * 10], int(d * x), n) for x in POINTS_FIN]
        r.update(paliers=(("cadence %s ; " % r["cadence"]) if cad else "") + paliers(base, o), apres=ap, accepte=accepte(ap) and paliers_confirmes(e, n, o))
        if r["accepte"]:
            break
    if r["accepte"]:
        r["contenu"] = reecrire(b, n)
    return r


def remplacer(srt, contenu, lot=""):
    j = charger(JOURNAL, [])
    av = sha(srt)
    os.makedirs(DOSSIER + "/originaux", exist_ok=True)
    copie = "%s/originaux/%05d-%s" % (DOSSIER, len(j), os.path.basename(srt))
    shutil.copy2(srt, copie)
    if sha(copie) != av:
        raise OSError("copie infidèle")
    j.append({"lot": lot, "quand": time.strftime("%Y-%m-%d %H:%M:%S"), "fichier": srt, "copie": copie, "avant": av,
              "apres": hashlib.sha256(contenu).hexdigest()})
    sauver(JOURNAL, j)                       # journal AVANT l'écriture : un arrêt au milieu reste réparable
    with open(srt, "r+b") as f:              # même fichier : propriétaire et droits gardés
        f.write(contenu)
        f.truncate()


def titre_court(srt):
    """« Série 1x09 » ou « Film (2016) » d'après le nom du fichier, avec la langue."""
    b = os.path.basename(srt)
    g = re.match(r"(.+?)(?: \(\d{4}\))? - S(\d+)E(\d+)", b)
    t = "%s %dx%s" % (g.group(1), int(g.group(2)), g.group(3)) if g else re.split(r" [\[{]", b)[0]
    return t + (" (anglais)" if re.search(r"\.en(\.\w+)*\.srt$", b) else "")


def annoncer(remplaces):
    """Un seul message, sans sonnerie (règle « soustitres-nuit » de lib_commun), et seulement si quelque chose a changé."""
    if not remplaces:
        return False
    t = sorted(titre_court(p) for p in remplaces)
    s = "s" if len(t) > 1 else ""
    return lc.ntfy("Sous-titres de la nuit : %d recalé%s" % (len(t), s),
                   "Recalé%s sur la parole : %s. Les originaux sont gardés." % (s, ", ".join(t[:8]) + (" et %d autre(s)" % (len(t) - 8) if len(t) > 8 else "")),
                   categorie="soustitres", regrouper=False)


def file_attente(etat, liste, maintenant=None):
    """chaine-langues-20261228 : la liste du jour, puis les fichiers vus dans la fenêtre un passage précédent mais pas encore mesurés
    (état ATTENTE, ATTENTE_J jours au plus). Sans cela, au-delà de N arrivées par jour, les plus anciens sortaient de la fenêtre de
    `jours` jours sans jamais avoir été mesurés (131 sous-titres posés en 3 jours le 28/12 pour 20 mesures par nuit). Pure."""
    maintenant = maintenant or time.time()
    vus = set(liste)
    return list(liste) + sorted((p for p, x in etat.items() if x.get("etat") == "ATTENTE" and p not in vus
                                 and maintenant - x.get("vu", 0) <= ATTENTE_J * 86400), key=lambda p: -etat[p].get("vu", 0))


def remis_a_la_main(ancien, cle):
    """contre-lecture-st-20261229 : vrai si le fichier a été remis par --retour et n'a pas changé depuis (même taille, même date).
    Sans cela, le retour changeait la clé du fichier, qui était remesuré puis recorrigé au passage suivant : retour défait. Pure."""
    return bool((ancien or {}).get("remis")) and (ancien or {}).get("cle") == cle


def passage(appliquer, jours, n, fichiers, refaire=False):
    etat, faits, libre, remplaces = charger(ETAT, {}), 0, lecture_en_cours(), []
    laisses = 0
    lot = time.strftime("%Y%m%d-%H%M%S")
    sig = [] if fichiers else signales()
    for p in sig:
        x = etat.get(p) or {}
        print("SIGNALÉ  %s%s" % (os.path.basename(p), (" : déjà mesuré, %s%s" % (x["etat"], ", recalé" if x.get("remplace") else ""))
                                 if x.get("etat") not in (None, "ATTENTE") else " : mesuré en premier"))
    for srt in fichiers or sig + [p for p in file_attente(etat, recents(jours)) if p not in set(sig)]:
        if faits >= n:
            if fichiers:
                break
            try:
                s = os.stat(srt)
            except OSError:
                continue
            ancien = etat.get(srt) or {}
            if ancien.get("cle") != [s.st_size, int(s.st_mtime)] and ancien.get("etat") != "ATTENTE":
                etat[srt] = {"etat": "ATTENTE", "vu": int(time.time())}  # vu dans la fenêtre, mesuré un prochain passage
            continue
        try:
            s = os.stat(srt)
        except OSError:
            continue
        cle = [s.st_size, int(s.st_mtime)]
        ancien = etat.get(srt) or {}
        if remis_a_la_main(ancien, cle) and not refaire:
            laisses += 1
            print("%-8s %s : remis à la main, laissé (--refaire pour le remesurer)" % ("REMIS", os.path.basename(srt)))
            continue
        if not fichiers and ancien.get("cle") == cle and not (appliquer and ancien.get("accepte") and not ancien.get("remplace")):
            continue
        occupe, detail = libre()
        if occupe:
            print("arrêt : %s" % detail)
            break
        faits += 1
        try:
            r = examiner(srt)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            print("%s : mesure impossible (%s)" % (os.path.basename(srt), str(e) or type(e).__name__))
            if not fichiers and srt not in etat:
                etat[srt] = {"etat": "ATTENTE", "vu": int(time.time())}   # repris au passage suivant, même sorti de la fenêtre
            continue
        contenu = r.pop("contenu", None)
        suite = ""
        if r["etat"] == "DECALE":
            suite = " | " + r["paliers"] + (" | calage retenu" if contenu else " | calage pas assez net : laissé")
            if contenu and appliquer:
                remplacer(srt, contenu, lot)
                s = os.stat(srt)
                cle, r["remplace"] = [s.st_size, int(s.st_mtime)], True
                suite += ", remplacé"
                remplaces.append(srt)
        print("%-8s %s%s" % (r["etat"], os.path.basename(srt), suite or (" (%s)" % r["raison"] if r.get("raison") else "")))
        etat[srt] = dict(r, cle=cle, quand=time.strftime("%Y-%m-%d %H:%M:%S"))
        sauver(ETAT, etat)
    if remplaces:
        print("lot %s : %d remplacé(s) ; retour : st-calage.py --retour --lot %s" % (lot, len(remplaces), lot))
        print("message du matin : %s" % ("envoyé" if annoncer(remplaces) else "NON envoyé"))
    for p in [p for p, x in etat.items() if x.get("etat") == "ATTENTE" and (time.time() - x.get("vu", 0) > ATTENTE_J * 86400 or not os.path.exists(p))]:
        del etat[p]                          # attente périmée, ou sous-titre remplacé ou retiré depuis
    sauver(ETAT, etat)
    c = [x.get("etat") for x in etat.values()]
    print("%d examiné(s) ce passage ; au total %d bons, %d décalés, %d indécis, %d écartés, %d en attente de mesure%s" % (
        faits, *(c.count(k) for k in ("BON", "DECALE", "INDECIS", "ECARTE", "ATTENTE")),
        (" ; %d remis à la main, laissé(s)" % laisses) if laisses else ""))
    return 0


def retour(motif="", lot=None):
    """Remet les originaux. contre-lecture-st-20261229 : chaque fichier remis est noté dans l'état ({"remis": true, "cle": [taille,
    date du fichier remis]}) : les passages suivants le laissent tant qu'il n'a pas changé (remis_a_la_main), sauf --refaire."""
    j, n, etat = charger(JOURNAL, []), 0, charger(ETAT, {})
    for x in reversed(j):
        if x.get("remis") or motif not in x["fichier"] or lot and x.get("lot") != lot:
            continue
        if not os.path.exists(x["fichier"]) or sha(x["fichier"]) != x["apres"]:
            print("changé depuis, laissé : %s" % x["fichier"])
            continue
        with open(x["copie"], "rb") as f, open(x["fichier"], "r+b") as g:
            g.write(f.read())
            g.truncate()
        x["remis"] = True
        n += 1
        s = os.stat(x["fichier"])
        etat[x["fichier"]] = dict({k: v for k, v in (etat.get(x["fichier"]) or {}).items() if k != "remplace"}, remis=True,
                                  cle=[s.st_size, int(s.st_mtime)], remis_quand=time.strftime("%Y-%m-%d %H:%M:%S"))
        sauver(ETAT, etat)                   # tout de suite : un arrêt au milieu ne laisse pas un fichier remis sans sa marque
    if j:
        sauver(JOURNAL, j)
    print("%d fichier(s) remis" % n)
    return 0


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print(__doc__.split("usage :")[1], file=sys.stderr)
        return 2
    if a[0] == "--retour":
        if "--lot" in a:
            return retour("", a[a.index("--lot") + 1])
        return retour(a[1] if len(a) > 1 else "")

    def val(o, d):
        return max(1, int(a[a.index(o) + 1])) if o in a else d
    return passage(a[0] == "--appliquer", val("--jours", JOURS), val("--n", N_DEFAUT), [a[i + 1] for i, x in enumerate(a) if x == "--fichier"],
                   "--refaire" in a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
