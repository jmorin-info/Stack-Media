#!/usr/bin/env python3
"""pistes-langue-20261226 : étiquette de langue de 8 pistes de sous-titres françaises marquées « und » (audit fonctions-lot-langues du 26/12).

Seule écriture possible dans une vidéo : « mkvpropedit <fichier> --edit track:<n> --set language=fre » (--retour : language=und).
C'est une modification de l'en-tête Matroska (élément Tracks), pas une réécriture du fichier.

Usage :
  pistes-langue-corriger.py --simuler      contrôle chaque cible et affiche la commande ; n'écrit rien
  pistes-langue-corriger.py --appliquer    contrôles + gardes, journal « avant », mkvpropedit, vérification mkvmerge -J, journal « après »
  pistes-langue-corriger.py --retour       remet « und » sur les pistes corrigées d'après le journal (mêmes gardes et vérifications)
  [--cibles fichier.json]                  autre liste de cibles (essais)

Garde-fous : .mkv seulement ; fichier ordinaire (ni lien symbolique, ni lien dur multiple, ni chemin qui se résout ailleurs) ; système de
fichiers local (refus de fuse/cifs/nfs : rien sur AllDebrid) ; piste retrouvée par son UID, de type sous-titres, codec et nom attendus, langue
de départ attendue ; aucun processus n'a le fichier ouvert (lecture Kodi par Samba, téléphone, traitement) ; Kodi ne lit rien ; disque Trident
accepté par « disques-veille.py --garde trident » ; verrou exclusif. Après coup : seul language (et language_ietf, posé par mkvpropedit avec
language) de la piste visée a changé, toutes les autres propriétés des pistes et du conteneur sont identiques, taille inchangée à 1 Mio près.
Journal : /var/lib/autre-service/sauvegardes/pistes-langue/journal.jsonl (fichier, piste, ancienne et nouvelle langue, taille et mtime avant/après).
Codes : 0 tout bon, 1 au moins une cible refusée ou en échec, 2 usage.
"""
import datetime, fcntl, json, os, stat, subprocess, sys

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
JDIR = os.environ.get("PISTES_LANGUE_DIR", "/var/lib/autre-service/sauvegardes/pistes-langue")
JOURNAL = os.path.join(JDIR, "journal.jsonl")
SANS_GARDES_EXTERNES = os.environ.get("PISTES_LANGUE_ESSAI") == "1"   # essais : pas d'appel à Kodi ni à disques-veille
FS_REFUSES = ("fuse", "cifs", "smb", "nfs", "9p", "sshfs", "rclone", "davfs", "overlay")
ECART_TAILLE_MAX = 1024 * 1024

F, S = "/srv/media/trident/Films/", "/srv/media/trident/Séries/"
# uid relevés le 26/12 par mkvmerge -J ; « id » = numéro mkvmerge (0 = première piste), le n de track:<n> vaut rang + 1
CIBLES = [
    {"titre": "Meurs un autre jour (2002)", "uid": 2027693704, "codec": "HDMV PGS", "nom": "French : Subtitles",
     "fichier": F + "Die Another Day (2002) {tmdb-36669}/Die Another Day (2002) {tmdb-36669} [MULTi][Remux-1080p][DTS 5.1][h264].mkv"},
    {"titre": "Le monde ne suffit pas (1999)", "uid": 13322865926597191355, "codec": "SubRip/SRT", "nom": "French : Subtitles",
     "fichier": F + "The World Is Not Enough (1999) {tmdb-36643}/The World Is Not Enough (1999) {tmdb-36643} [MULTi VFI][Remux-1080p][DTS 5.1][AVC].mkv"},
    {"titre": "Demain ne meurt jamais (1997)", "uid": 2266240662, "codec": "HDMV PGS", "nom": "French : Subtitles",
     "fichier": F + "Tomorrow Never Dies (1997) {tmdb-714}/Tomorrow Never Dies (1997) {tmdb-714} [MULTi][Remux-1080p][DTS 5.1][h264].mkv"},
    {"titre": "Dangereusement vôtre (1985)", "uid": 1705360264, "codec": "HDMV PGS", "nom": "French : Subtitles",
     "fichier": F + "A View to a Kill (1985) {tmdb-707}/A View to a Kill (1985) {tmdb-707} [MULTi][Remux-1080p][DTS 5.1][AVC]-GLaDOS.mkv"},
    {"titre": "Casino Royale (1967)", "uid": 11564980975893969824, "codec": "HDMV PGS", "nom": "French : Subtitles",
     "fichier": F + "Casino Royale (1967) {tmdb-12208}/Casino Royale (1967) {tmdb-12208} [MULTi][Remux-1080p][AC3 2.0][AVC]-GLaDOS.mkv"},
    {"titre": "Rocketman (2019)", "uid": 3396444677266154920, "codec": "SubRip/SRT", "nom": "French",
     "fichier": F + "Rocketman (2019) {tmdb-504608}/Rocketman (2019) {tmdb-504608} [MULTi][WEBDL-1080p][AC3 5.1][h264]-H264-Slay3R.mkv"},
    {"titre": "La Casa de Papel S02E04", "uid": 1554479872356902608, "codec": "SubRip/SRT", "nom": "French - Fansub",
     "fichier": S + "La Casa de Papel/Season 02/Money Heist (2017) - S02E04 - Its Dolphin Time [HDTV-1080p][AAC 2.0][x264].mkv"},
    {"titre": "Super Dragon Ball Heroes S01E05", "uid": 17915090246029771652, "codec": "SubStationAlpha", "nom": None,
     "fichier": S + "Dragon Ball Super Heroes/Season 01/Super Dragon Ball Heroes (2018) - S01E05 - 005 - The Mightiest Warrior! "
                    "Super Saiyan 4 Vegetto!! [VOSTFR][HDTV-1080p][h264 8bit][AAC 2.0][JA].mkv"},
]


class Refus(Exception):
    pass


def maintenant():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def journal(entree):
    os.makedirs(JDIR, exist_ok=True)
    with open(JOURNAL, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict({"horodatage": maintenant()}, **entree), ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def type_fs(chemin):
    """Type du système de fichiers du point de montage le plus long qui contient le chemin (/proc/self/mountinfo)."""
    meilleur, fstype = "", "?"
    with open("/proc/self/mountinfo") as f:
        for l in f:
            g, d = l.split(" - ", 1)
            mp = g.split()[4].encode().decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")
            if (chemin == mp or chemin.startswith(mp.rstrip("/") + "/")) and len(mp) >= len(meilleur):
                meilleur, fstype = mp, d.split()[0]
    return fstype


def controle_fichier(p):
    if not os.path.isabs(p) or os.path.normpath(p) != p:
        raise Refus("chemin non absolu ou non normalisé")
    if not p.lower().endswith(".mkv"):
        raise Refus("pas un .mkv")
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        raise Refus("fichier absent")
    if stat.S_ISLNK(st.st_mode):
        raise Refus("lien symbolique (fichier distant ou lien) : refusé")
    if not stat.S_ISREG(st.st_mode):
        raise Refus("pas un fichier ordinaire")
    if os.path.realpath(p) != p:
        raise Refus("un dossier du chemin est un lien : refusé")
    if st.st_nlink != 1:
        raise Refus("fichier à liens durs multiples (%d) : refusé" % st.st_nlink)
    fs = type_fs(p)
    if any(fs.startswith(x) for x in FS_REFUSES):
        raise Refus("système de fichiers %s (non local) : refusé" % fs)
    return st


def _ouvert(p):
    """Processus qui ont le fichier ouvert : balayage de /proc/*/fd (voit aussi smbd pour Kodi et les conteneurs)."""
    st = os.stat(p)
    qui = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            fds = os.listdir("/proc/%s/fd" % pid)
        except OSError:
            continue
        for fd in fds:
            try:
                s = os.stat("/proc/%s/fd/%s" % (pid, fd))
            except OSError:
                continue
            if (s.st_dev, s.st_ino) == (st.st_dev, st.st_ino):
                try:
                    nom = open("/proc/%s/comm" % pid).read().strip()
                except OSError:
                    nom = "?"
                qui.append("%s(%s)" % (nom, pid))
                break
    return qui


def kodi_lit():
    sys.path.insert(0, os.path.join(PILE, "outils", "box"))
    import importlib
    k = importlib.import_module("kodi-rpc")
    r = k.rpc("Player.GetActivePlayers")
    return r.get("result")


def garde_disque(p):
    if not p.startswith("/srv/media/trident/"):
        return
    r = subprocess.run([sys.executable, os.path.join(PILE, "scripts", "disques-veille.py"), "--garde", "trident"],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise Refus("garde disque Trident refusée : %s" % (r.stdout + r.stderr).strip()[:300])


def sonde(p):
    r = subprocess.run(["mkvmerge", "-J", p], capture_output=True, text=True, timeout=600)
    if r.returncode not in (0, 1):
        raise Refus("mkvmerge -J en échec (%d)" % r.returncode)
    j = json.loads(r.stdout)
    if not (j.get("container") or {}).get("recognized") or (j.get("container") or {}).get("type") != "Matroska":
        raise Refus("conteneur non Matroska")
    return j


def trouver(j, uid):
    for rang, t in enumerate(j.get("tracks") or []):
        if (t.get("properties") or {}).get("uid") == uid:
            return rang, t
    raise Refus("piste d'uid %s introuvable" % uid)


def controle_piste(c, j, langue_attendue):
    rang, t = trouver(j, c["uid"])
    pr = t["properties"]
    if t.get("type") != "subtitles":
        raise Refus("la piste n'est pas un sous-titre")
    if t.get("codec") != c["codec"]:
        raise Refus("codec %r au lieu de %r" % (t.get("codec"), c["codec"]))
    if pr.get("track_name") != c.get("nom"):
        raise Refus("nom %r au lieu de %r" % (pr.get("track_name"), c.get("nom")))
    if pr.get("language") != langue_attendue:
        raise Refus("langue actuelle %r, attendue %r" % (pr.get("language"), langue_attendue))
    if t.get("id") != rang:
        raise Refus("numérotation mkvmerge inattendue (id %s, rang %d)" % (t.get("id"), rang))
    return rang + 1, t


def comparer(avant, apres, uid):
    """Écarts autres que language/language_ietf de la piste visée (liste vide = conforme)."""
    ecarts = []
    if avant.get("container") != apres.get("container"):
        ecarts.append("propriétés du conteneur modifiées")
    ta, tb = avant.get("tracks") or [], apres.get("tracks") or []
    if len(ta) != len(tb):
        return ecarts + ["nombre de pistes %d -> %d" % (len(ta), len(tb))]
    for a, b in zip(ta, tb):
        pa, pb = dict(a.get("properties") or {}), dict(b.get("properties") or {})
        if pa.get("uid") == uid:
            for k in ("language", "language_ietf"):
                pa.pop(k, None)
                pb.pop(k, None)
        if {k: v for k, v in a.items() if k != "properties"} != {k: v for k, v in b.items() if k != "properties"} or pa != pb:
            diff = sorted(k for k in set(pa) | set(pb) if pa.get(k) != pb.get(k))
            ecarts.append("piste %s modifiée (%s)" % (a.get("id"), ", ".join(diff) or "type/codec"))
    for k in ("attachments", "chapters", "global_tags", "track_tags"):
        if avant.get(k) != apres.get(k):
            ecarts.append("%s modifiés" % k)
    return ecarts


def traiter(c, mode, nouvelle, ancienne):
    p = c["fichier"]
    st = controle_fichier(p)
    j = sonde(p)
    n, t = controle_piste(c, j, ancienne)
    cmd = ["mkvpropedit", p, "--edit", "track:%d" % n, "--set", "language=%s" % nouvelle]
    if mode == "simuler":
        print("SIMULÉ   %s : piste %d (%s, %r) %s -> %s\n         %s" % (c["titre"], n, t["codec"], c.get("nom"), ancienne, nouvelle,
                                                                       " ".join(_q(x) for x in cmd)))
        return True
    if not SANS_GARDES_EXTERNES:
        garde_disque(p)
        actifs = kodi_lit()
        if actifs:
            raise Refus("Kodi lit quelque chose (%s) : réessayer plus tard" % json.dumps(actifs))
    qui = _ouvert(p)
    if qui:
        raise Refus("fichier ouvert par %s : réessayer plus tard" % ", ".join(qui))
    base = {"action": mode, "titre": c["titre"], "fichier": p, "piste": n, "id_mkvmerge": t["id"], "uid": c["uid"],
            "ancienne_langue": ancienne, "nouvelle_langue": nouvelle, "taille_avant": st.st_size, "mtime_avant": st.st_mtime}
    journal(dict(base, etape="avant", commande=cmd))
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    st2 = os.stat(p)
    j2 = sonde(p)
    _, t2 = trouver(j2, c["uid"])
    ecarts = comparer(j, j2, c["uid"])
    if t2["properties"].get("language") != nouvelle:
        ecarts.append("langue après : %r" % t2["properties"].get("language"))
    if abs(st2.st_size - st.st_size) > ECART_TAILLE_MAX:
        ecarts.append("taille %d -> %d" % (st.st_size, st2.st_size))
    ok = r.returncode == 0 and not ecarts
    journal(dict(base, etape="apres", ok=ok, code_mkvpropedit=r.returncode, sortie=(r.stdout + r.stderr).strip()[-400:],
                 taille_apres=st2.st_size, mtime_apres=st2.st_mtime, language_ietf_apres=t2["properties"].get("language_ietf"), ecarts=ecarts))
    print("%s %s : piste %d %s -> %s ; taille %d -> %d%s" % ("FAIT    " if ok else "ÉCHEC   ", c["titre"], n, ancienne,
                                                            t2["properties"].get("language"), st.st_size, st2.st_size,
                                                            "" if ok else " ; " + "; ".join(ecarts or [r.stdout.strip()[-200:]])))
    return ok


def _q(s):
    import shlex
    return shlex.quote(s)


def cibles_retour():
    """Cibles corrigées avec succès d'après le journal (dernière action réussie par fichier+uid = appliquer)."""
    if not os.path.exists(JOURNAL):
        return []
    dernier = {}
    for l in open(JOURNAL, encoding="utf-8"):
        e = json.loads(l)
        if e.get("etape") == "apres" and e.get("ok"):
            dernier[(e["fichier"], e["uid"])] = e
    connues = {(c["fichier"], c["uid"]): c for c in CIBLES}
    out = []
    for k, e in dernier.items():
        if e["action"] == "appliquer" and k in connues:
            out.append(dict(connues[k], ancienne=e["nouvelle_langue"], nouvelle=e["ancienne_langue"]))
    return out


def main(argv):
    global CIBLES
    modes = [a for a in argv if a in ("--simuler", "--appliquer", "--retour")]
    if len(modes) != 1:
        print(__doc__)
        return 2
    mode = modes[0][2:]
    if "--cibles" in argv:
        CIBLES = json.load(open(argv[argv.index("--cibles") + 1], encoding="utf-8"))
    os.makedirs(JDIR, exist_ok=True)
    verrou = open(os.path.join(JDIR, ".verrou"), "w")
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("une autre exécution est en cours : abandon")
        return 1
    if mode == "retour":
        liste = cibles_retour()
        if not liste:
            print("rien à remettre (aucune correction réussie dans le journal)")
            return 0
    else:
        liste = [dict(c, ancienne="und", nouvelle="fre") for c in CIBLES]
    bons = 0
    for c in liste:
        try:
            if traiter(c, mode, c["nouvelle"], c["ancienne"]):
                bons += 1
        except Refus as e:
            print("REFUSÉ   %s : %s" % (c["titre"], e))
        except Exception as e:  # noqa : une cible en erreur n'arrête pas les autres
            print("ERREUR   %s : %s: %s" % (c["titre"], type(e).__name__, e))
    print("bilan %s : %d/%d" % (mode, bons, len(liste)))
    return 0 if bons == len(liste) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
