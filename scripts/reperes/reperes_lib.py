#!/usr/bin/env python3
"""reperes_lib.py : calcul des repères « intro », « récap » et « générique de fin » (reperes-20261219, demande de jmorin).

Tout est calculé sur la station, CPU seulement (numpy sur l'hôte, ffmpeg dans un conteneur jetable sans réseau ; jamais le GPU).
Sources, par ordre de confiance :
  1. chapitres du fichier (ffprobe) nommés intro/opening/générique/recap/previously/credits/ending/outro ;
  2. empreinte audio maison (type Haitsma-Kalker, 32 bits par trame de 0,1 s, 8 kHz mono) : dans une même saison, le générique revient
     à l'identique ; alignement de chaque épisode avec ses voisins (diagonales du produit des empreintes, taux d'erreur binaire lissé) ;
     consensus entre plusieurs voisins ; bornes affinées sur les silences (énergie RMS de la même lecture : aucune lecture de plus) ;
  3. générique de fin à l'image (films et épisodes) : 15 dernières minutes échantillonnées sur les images clés en 160x90 gris
     (fond majoritairement noir + texte clair = carton de générique), puis affinage à la seconde autour de la bascule ;
     « scène post-générique probable » si des images normales reviennent après le défilement.
Les empreintes sont gardées en base : une saison n'est relue qu'une fois, un nouvel épisode ne lit que ses propres minutes."""
import json, os, re, subprocess, time
import numpy as np

PILE = "/srv/media-stack"
IMAGE = "media-dovi:1"
SONDE_DIR = PILE + "/scripts/reperes"
PUID, PGID = "985", "966"
SR, HOP, WIN = 8000, 400, 2048          # 8 kHz ; empreinte gardée toutes les 0,05 s ; fenêtre 0,256 s
FPS_EMP = SR / HOP                      # 20 trames/s gardées
FPS = FPS_EMP / 2                       # alignement à 10 trames/s, sur les deux phases de l'autre épisode
# hôte -> conteneur (mêmes chemins que les Arr ; les liens AllDebrid pointent vers /mnt/debrid/alldebrid)
MONTAGES = (("/srv/media/trident/Séries", "/data/trident/series"), ("/srv/media/trident/Films", "/data/trident/films"),
            ("/srv/media/library", "/data/library"), ("/srv/media/debrid", "/mnt/debrid"))
CPUS = os.environ.get("REPERES_CPUS", "1.5")


class LectureErreur(Exception):
    pass


def vers_conteneur(chemin):
    for h, c in MONTAGES:
        if chemin.startswith(h + "/"):
            return c + chemin[len(h):]
    if any(chemin.startswith(c + "/") for _, c in MONTAGES):
        return chemin
    raise LectureErreur("chemin hors bibliothèque (refusé) : %s" % chemin)


def vers_hote(chemin):
    for h, c in MONTAGES:
        if chemin.startswith(c + "/"):
            return h + chemin[len(c):]
    return chemin


def est_debrid(chemin_hote):
    try:
        return os.path.islink(chemin_hote) and "/debrid/" in os.readlink(chemin_hote)
    except OSError:
        return False


def _docker(args, delai):
    cmd = ["docker", "run", "--rm", "-i", "--network", "none", "--user", "%s:%s" % (PUID, PGID), "--cap-drop", "ALL",
           "--security-opt", "no-new-privileges", "--read-only", "--tmpfs", "/tmp:size=16m", "--memory", "512m", "--cpus", CPUS,
           "--cpu-shares", "2", "--blkio-weight", "10", "--pids-limit", "64", "--label", "media.reperes=1",
           "-v", SONDE_DIR + "/sonde.py:/sonde.py:ro"]
    for h, c in MONTAGES:
        if h == "/srv/media/trident/Séries" or h == "/srv/media/trident/Films":
            cmd += ["-v", "%s:%s:ro" % (h, c)]           # seulement Films et Séries du Trident : jamais les dossiers privés
        else:
            cmd += ["-v", "%s:%s:ro,rslave" % (h, c)]
    cmd += ["--entrypoint", "python3", IMAGE, "-I", "/sonde.py"] + args
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=delai)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "ps", "-q", "--filter", "label=media.reperes=1"], capture_output=True)
        raise LectureErreur("délai dépassé (%d s)" % delai)
    lignes = r.stderr.decode("utf-8", "replace").strip().splitlines()
    try:
        meta = json.loads(lignes[-1])
    except (IndexError, ValueError):
        raise LectureErreur("sonde : %s" % (lignes[-1][:200] if lignes else "sans réponse (code %d)" % r.returncode))
    return r.stdout, meta


def info(chemin_hote):
    out, meta = _docker(["info", vers_conteneur(chemin_hote)], 180)
    try:
        d = json.loads(out.decode("utf-8", "replace") or "{}")
    except ValueError:
        d = {}
    if not d.get("format"):
        raise LectureErreur("ffprobe illisible : %s" % meta.get("erreur", "")[:150])
    fmt = d["format"]
    flux = d.get("streams") or []
    return {"duree": float(fmt.get("duration") or 0), "debit": int(fmt.get("bit_rate") or 0), "taille": int(fmt.get("size") or 0),
            "chapitres": [{"debut": float(c.get("start_time") or 0), "fin": float(c.get("end_time") or 0),
                           "titre": (c.get("tags") or {}).get("title", "")} for c in d.get("chapters") or []],
            "audio": sum(1 for s in flux if s.get("codec_type") == "audio"), "video": sum(1 for s in flux if s.get("codec_type") == "video")}


def audio(chemin_hote, debut, duree, debit_max):
    out, meta = _docker(["audio", vers_conteneur(chemin_hote), "%.3f" % debut, "%.3f" % duree, "%d" % debit_max], 900)
    if meta.get("code") != 0 and len(out) < SR * 2 * 10:
        raise LectureErreur("audio illisible : %s" % meta.get("erreur", "")[:150])
    return np.frombuffer(out[:len(out) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0, int(meta.get("octets") or 0)


def images(chemin_hote, instants, precis=False, w=160, h=90):
    if not instants:
        return np.zeros((0, h, w), np.uint8), [], 0
    out, meta = _docker(["images", vers_conteneur(chemin_hote), str(w), str(h), "1" if precis else "0",
                         ",".join("%.2f" % t for t in instants)], 60 + 25 * len(instants))
    n = len(out) // (w * h)
    arr = np.frombuffer(out[:n * w * h], dtype=np.uint8).reshape(n, h, w)
    return arr, meta.get("ok") or [0] * n, int(meta.get("octets") or 0)


# ---------------------------------------------------------------- 1. chapitres
MOTS = {"intro": re.compile(r"\b(intro|opening|op|ouverture|g[ée]n[ée]rique( de d[ée]but| d'ouverture)?|theme|title ?seq|main title|open)\b", re.I),
        "recap": re.compile(r"\b(recap|r[ée]cap(itulatif)?|previously|pr[ée]c[ée]demment|resume|r[ée]sum[ée])\b", re.I),
        "generique_fin": re.compile(r"\b(credits?|ending|ed|end ?credits|outro|g[ée]n[ée]rique( de fin)?|fin|end)\b", re.I),
        "apercu": re.compile(r"\b(preview|next ?episode|aper[çc]u|prochain|avant[- ]premi[eè]re|teaser)\b", re.I)}
GENERIQUE_SEUL = re.compile(r"^\s*g[ée]n[ée]rique\s*$", re.I)


def reperes_chapitres(chap, duree):
    """-> {type: {debut, fin, confiance, source, detail}} d'après les titres de chapitres (« Chapter 01 » ignorés)."""
    out = {}
    if not chap or len(chap) < 2:
        return out
    for i, c in enumerate(chap):
        t = (c["titre"] or "").strip()
        if not t or re.fullmatch(r"(chap(ter|itre)?\s*)?\d+|\d\d:\d\d(:\d\d)?(\.\d+)?", t, re.I):
            continue
        l = c["fin"] - c["debut"]
        if l < 3:
            continue
        typ = None
        if MOTS["recap"].search(t):
            typ = "recap"
        elif MOTS["apercu"].search(t):
            typ = "apercu"
        elif GENERIQUE_SEUL.match(t):
            typ = "intro" if c["debut"] < duree * 0.4 else "generique_fin"
        elif MOTS["generique_fin"].search(t) and c["debut"] > duree * 0.5:
            typ = "generique_fin"
        elif MOTS["intro"].search(t) and c["debut"] < duree * 0.4:
            typ = "intro"
        if typ and typ not in out and l < (600 if typ != "generique_fin" else 1500):
            out[typ] = {"debut": round(c["debut"], 2), "fin": round(c["fin"], 2), "confiance": 0.95, "source": "chapitres",
                        "detail": {"titre": t[:60]}}
    if "generique_fin" in out:
        out["generique_fin"]["post_generique"] = out["generique_fin"]["fin"] < duree - 15 and "apercu" not in out
    return out


# ---------------------------------------------------------------- 2. empreinte audio
_BANDES = None


def _bandes():
    global _BANDES
    if _BANDES is None:
        f = np.fft.rfftfreq(WIN, 1.0 / SR)
        bords = np.geomspace(300, 3000, 34)
        _BANDES = [(int(np.searchsorted(f, bords[i])), max(int(np.searchsorted(f, bords[i + 1])), int(np.searchsorted(f, bords[i])) + 1))
                   for i in range(33)]
    return _BANDES


def empreinte(pcm):
    """-> (empreinte uint32 [n], énergie dB [n] (uint8, 0..100), valide bool [n]) ; une trame toutes les 0,05 s."""
    n = max(0, (len(pcm) - WIN) // HOP + 1)
    if n < 20:
        return np.zeros(0, np.uint32), np.zeros(0, np.uint8), np.zeros(0, bool)
    idx = np.arange(WIN)[None, :] + HOP * np.arange(n)[:, None]
    trames = pcm[idx] * np.hanning(WIN).astype(np.float32)
    spec = np.abs(np.fft.rfft(trames, axis=1)) ** 2
    E = np.stack([spec[:, a:b].sum(axis=1) for a, b in _bandes()], axis=1) + 1e-10
    E = np.log(E)
    d = E[:, :-1] - E[:, 1:]                       # 32 différences entre bandes voisines
    bits = np.zeros((n, 32), bool)
    bits[1:] = (d[1:] - d[:-1]) > 0                # puis différence dans le temps
    fp = (bits.astype(np.uint64) << np.arange(32, dtype=np.uint64)).sum(axis=1).astype(np.uint32)
    rms = np.sqrt((pcm[idx] ** 2).mean(axis=1)) + 1e-9
    db = np.clip(20 * np.log10(rms) + 100, 0, 100).astype(np.uint8)
    valide = db > 30                               # silence numérique ou quasi : jamais compté comme concordance
    valide[0] = False
    return fp, db, valide


def _plus_longue(bonne, minimum):
    """Plus longue suite de True (tolère des trous de 1 s) -> (début, fin) en indices, ou None."""
    meilleur, deb, trou, cur = None, None, 0, None
    for i, b in enumerate(np.append(bonne, False)):
        if b:
            if deb is None:
                deb = i
            cur, trou = i, 0
        elif deb is not None:
            trou += 1
            if trou > 10 or i == len(bonne):
                if cur - deb + 1 >= minimum and (meilleur is None or cur - deb > meilleur[1] - meilleur[0]):
                    meilleur = (deb, cur + 1)
                deb, trou = None, 0
    return meilleur


def _aligner(fa, va, fb, vb, min_s, seuil):
    na, nb = len(fa), len(fb)
    mini = int(min_s * FPS)
    if na < mini or nb < mini:
        return None
    k = np.ones(15, np.float32) / 15                # lissage 1,5 s
    courbes = []
    for dec in range(-(na - mini), nb - mini):    # b = a + dec
        a0, b0 = max(0, -dec), max(0, dec)
        L = min(na - a0, nb - b0)
        if L < mini:
            continue
        x = np.bitwise_count(fa[a0:a0 + L] ^ fb[b0:b0 + L]).astype(np.float32) / 32.0
        ok = va[a0:a0 + L] & vb[b0:b0 + L]
        x[~ok] = 0.5
        if L >= 15:
            x = np.convolve(x, k, mode="same")
        nbon = int((x < seuil).sum())
        if nbon >= mini:
            courbes.append((nbon, dec, a0, b0, L, x))
    courbes.sort(key=lambda c: -c[0])
    meilleur = None
    for nbon, dec, a0, b0, L, x in courbes[:12]:   # seules les diagonales les plus prometteuses sont examinées en détail
        seg = _plus_longue(x < seuil, mini)
        if seg and (meilleur is None or seg[1] - seg[0] > meilleur[3] - meilleur[2]):
            ber = float(np.bitwise_count(fa[a0 + seg[0]:a0 + seg[1]] ^ fb[b0 + seg[0]:b0 + seg[1]]).mean() / 32.0)
            meilleur = (dec, a0, seg[0], seg[1], ber)
    return meilleur


def aligner(A, B, min_s=8.0, seuil=0.30):
    """Segment commun le plus long entre deux empreintes (fp, db, valide) à 20 trames/s.
    A est pris à 10 trames/s, B sur ses deux phases (décalage de 0,05 s) : la meilleure phase gagne.
    -> dict {a0, a1, b0, b1 (secondes relatives au début de chaque fenêtre), ber, duree} ou None."""
    fa, va = A[0][::2], A[2][::2]
    res = None
    for ph in (0, 1):
        m = _aligner(fa, va, B[0][ph::2], B[2][ph::2], min_s, seuil)
        if m and (res is None or (m[3] - m[2], -m[4]) > (res[0][3] - res[0][2], -res[0][4])):
            res = (m, ph)
    if not res:
        return None
    (dec, a0, s0, s1, ber), ph = res
    return {"a0": (a0 + s0) / FPS, "a1": (a0 + s1) / FPS, "b0": (a0 + s0 + dec) / FPS + ph / FPS_EMP, "b1": (a0 + s1 + dec) / FPS + ph / FPS_EMP,
            "ber": round(ber, 3), "duree": (s1 - s0) / FPS}


def affiner_silence(db, debut, fin, zone_debut=0.0):
    """Bornes calées sur un silence proche : début reculé (<= 2 s) et fin avancée (<= 2,5 s) jusqu'au creux d'énergie le plus net."""
    def creux(t0, t1):
        i0, i1 = int(max(0, (t0 - zone_debut) * FPS_EMP)), int(min(len(db), (t1 - zone_debut) * FPS_EMP))
        if i1 - i0 < 3:
            return None
        seg = db[i0:i1].astype(float)
        j = int(np.argmin(seg))
        return (zone_debut + (i0 + j) / FPS_EMP) if seg[j] < 45 or seg[j] < np.median(db) - 25 else None
    d = creux(debut - 2.0, debut + 0.3)
    f = creux(fin - 0.3, fin + 2.5)
    return (d if d is not None else debut), (f if f is not None else fin)


def consensus(candidats, tol=2.5):
    """candidats : liste de (debut, fin, ber) pour UN épisode (un par voisin).
    -> (debut, fin, nb_accords, ber_moyen) du groupe le plus soutenu, ou None."""
    if not candidats:
        return None
    best = None
    for c in candidats:
        grp = [x for x in candidats if abs(x[0] - c[0]) <= tol and abs(x[1] - c[1]) <= tol * 2]
        if best is None or len(grp) > len(best) or (len(grp) == len(best) and sum(x[1] - x[0] for x in grp) > sum(x[1] - x[0] for x in best)):
            best = grp
    deb = float(np.median([x[0] for x in best]))
    fin = float(np.median([x[1] for x in best]))
    return deb, fin, len(best), float(np.mean([x[2] for x in best]))


def confiance_audio(nb_accords, nb_voisins, ber, duree, typ):
    c = 0.45 + 0.17 * min(nb_accords, 3)
    if nb_voisins >= 2 and nb_accords == 1:
        c -= 0.15                                      # un seul voisin sur plusieurs : douteux
    c -= max(0.0, ber - 0.18) * 1.5
    if typ == "intro" and not (10 <= duree <= 150):
        c -= 0.25
    if typ == "generique_fin" and duree < 12:
        c -= 0.2
    return round(max(0.0, min(0.97, c)), 2)


# ---------------------------------------------------------------- 3. générique de fin à l'image
def classer_image(im):
    """-> 'carton' (fond sombre + texte plus clair), 'noir', ou 'scene'. Seuils relatifs : les remux HDR non tonemappés ont un texte à 100-140/255 seulement."""
    im = im.astype(np.int16)
    if (im < 30).mean() < 0.75:          # texte dense (générique en colonnes) accepté tant que 75 % des pixels restent sombres
        return "scene"
    if np.percentile(im, 99.5) < 30:
        return "noir"
    if (im > 45).mean() >= 0.0015:
        return "carton"
    return "noir"


def generique_image(chemin_hote, duree, fenetre=900.0, pas=6.0):
    """Début du générique de fin d'après l'image. -> (dict ou None, octets lus, détail)."""
    if duree < 300:
        return None, 0, {"raison": "trop court"}
    t0 = max(duree * 0.6, duree - fenetre)
    instants = list(np.arange(t0, duree - 1.0, pas))
    ims, ok, octets = images(chemin_hote, instants)
    classes = [classer_image(im) if o else "?" for im, o in zip(ims, ok)]
    n = len(classes)
    sombre = [c in ("carton", "noir", "?") for c in classes]
    # début du générique = première image sombre à partir de laquelle au moins 70 % des images restantes sont sombres (cartons et noirs ;
    # tolère une scène post-générique ou à mi-générique), sur au moins 90 s et avec au moins 4 cartons de texte
    meilleur = None
    for i in range(n - 2):
        if not (sombre[i] and sombre[i + 1]):
            continue
        reste = sombre[i:]
        if (n - i) * pas >= 90 and sum(reste) / len(reste) >= 0.7 and sum(1 for c in classes[i:] if c == "carton") >= 4:
            meilleur = i
            break
    # variante sans texte lisible (générique très fin) : longue suite sombre seule, 150 s au moins, jusqu'à la fin
    if meilleur is None:
        for i in range(n - 2):
            if sombre[i] and sombre[i + 1] and (n - i) * pas >= 150 and sum(sombre[i:]) / (n - i) >= 0.85:
                meilleur = i
                break
    detail = {"classes": "".join({"carton": "C", "noir": "N", "scene": "s", "?": "?"}[c] for c in classes), "t0": round(t0, 1), "pas": pas}
    if meilleur is None:
        return None, octets, detail
    i = meilleur
    cart = sum(1 for c in classes[i:] if c == "carton")
    t_deb = instants[i]
    # affinage : une image par seconde sur les pas précédant la première image sombre
    fins = [t_deb - pas + k for k in range(1, int(pas))]
    ims2, ok2, oct2 = images(chemin_hote, fins, precis=True)
    octets += oct2
    for t, im, o in zip(fins, ims2, ok2):
        if o and classer_image(im) in ("carton", "noir"):
            t_deb = t
            break
    # scène à mi-générique ou post-générique : au moins 2 images « scène » consécutives plus d'une minute après le début du défilement
    # (3 images « scène » de suite, soit 18 s au moins, et pas dans les 20 dernières secondes : logo du studio exclu)
    post_i = next((q for q in range(i + 10, n - 2) if classes[q] == classes[q + 1] == classes[q + 2] == "scene"
                   and instants[q] < duree - 20), None)
    dernier_sombre = max(q for q in range(i, n) if sombre[q])
    t_fin_gen = min(duree, instants[dernier_sombre] + pas)
    if t_fin_gen > duree - 2 * pas:
        t_fin_gen = duree
    longueur = t_fin_gen - t_deb
    conf = 0.55 + min(0.3, cart / 40.0)
    if cart < 8:
        conf -= 0.1
    if longueur < 60:
        conf -= 0.2
    detail.update({"cartons": cart, "fin_defilement": round(t_fin_gen, 1)})
    return {"debut": round(t_deb, 1), "fin": round(t_fin_gen, 1), "confiance": round(max(0, min(0.9, conf)), 2),
            "source": "image", "post_generique": post_i is not None,
            "post_debut": round(instants[post_i], 1) if post_i is not None else None}, octets, detail
