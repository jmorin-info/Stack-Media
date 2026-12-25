#!/usr/bin/env python3
"""box-absence.py : pause « absence » de la box Kodi (chantier box-absence-20261224, accord de jmorin du 24/12/2026, « ok pour tout »).

Un seul interrupteur : config/BOX-ABSENTE. Tant qu'il existe :
  - les unités qui ne servent qu'à la box sont SAUTÉES sans échec (drop-in ExecCondition -> scripts/box-absence-condition.sh) ;
  - lib_commun.kodi_rpc, outils/box/kodi-rpc.py, kodi-rssh.sh, trident/rssh.sh et les appels propres des scripts mixtes (ameliorer,
    bazarr-prioritaires, rapatrier, reperes-calcul, bilan-media.sh, homepage-etat) n'envoient RIEN aux deux adresses de la box ;
  - un témoin config/demandes/data/box-absente.json (vu par le conteneur de la page sous /data) dit la même chose à la page.
Les files (bibliothèque, vu / non vu, notes) restent sur la station et repartent au retour : rien n'est jeté.

Levée : à la main (`--retour`, ou `rm config/BOX-ABSENTE`), ou SEULE par la sonde (`--sonde`, toutes les 10 min, ExecStartPre de
media-homepage-etat) : ssh-keyscan sur les deux adresses (aucun identifiant envoyé, aucune authentification), clé d'hôte présentée
comparée aux clés déjà connues de la station (config/kodi-ssh/known_hosts). Clé connue APRÈS au moins un passage sans réponse depuis la
pose (la box est partie puis revenue ; posée box encore là, la pause tient jusqu'à son départ) = c'est LA box : pause levée, rattrapages étalés
(décalages de box-absence-condition.sh). Clé inconnue = un autre appareil à cette adresse : pause gardée, ligne d'alerte au bilan (une par jour).

usage : box-absence.py --simuler            état, et ce que ferait chaque unité (rien n'est écrit)
        box-absence.py --appliquer          MET la box en pause d'absence
        box-absence.py --retour             LÈVE la pause (reprise étalée)
        box-absence.py --sonde [--simuler]  un passage de la sonde de retour
        box-absence.py --etat               état court
Variables d'essai : BOX_ABSENCE_INTERRUPTEUR, BOX_ABSENCE_TEMOIN, BOX_ABSENCE_ETAT, BOX_ABSENCE_KNOWN_HOSTS, BOX_ABSENCE_KEYSCAN,
BOX_ABSENCE_ADRESSES (« ip,ip »), BOX_ABSENCE_REVEIL, BOX_ABSENCE_ETAT_PAGE.

environnement-20261225 — demandes de la page (config/demandes/data/box-reveil.json, lu par la sonde chaque minute) :
  {"demande": "reveil" | "pause", "quand": <epoch, nombre>, "profil": "<id>"}
  « reveil » lève la pause, « pause » la pose (comme --appliquer, cause « bouton de la page »). Refusée (journalisée « demande-refusee »,
  rien ne change) si le fichier est malformé, si « quand » a plus de 10 min (ou est dans le futur), ou s'il porte une marque d'essai
  (clé « essai » ou « test » vraie, ou « essai » / « test » dans le profil). La demande est TOUJOURS consommée (copie sous ETAT, puis
  retrait) : avant, le déplacement vers /var/lib échouait dans le bac à sable de la sonde (deux montages distincts, EXDEV) et une
  demande « reveil » restée en place relevait la pause à chaque minute (pause remise, puis relevée quelques secondes après).
  État pour la page (config/demandes/data/box-pause-etat.json), réécrit à chaque passage s'il change :
  {"en_pause": bool, "depuis": <epoch>|null, "levee_a": <epoch>|null, "cause": "<texte>"|null}"""
import base64, hashlib, json, os, subprocess, sys, time

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
INTERRUPTEUR = os.environ.get("BOX_ABSENCE_INTERRUPTEUR", PILE + "/config/BOX-ABSENTE")
TEMOIN = os.environ.get("BOX_ABSENCE_TEMOIN", PILE + "/config/demandes/data/box-absente.json")
ETAT = os.environ.get("BOX_ABSENCE_ETAT", "/var/lib/media-box-absence")
EN_PAUSE, REPRISE, JOURNAL = ETAT + "/en-pause", ETAT + "/reprise", ETAT + "/evenements.jsonl"
PARTIE = ETAT + "/absence-constatee"   # la sonde n'a plus rien vu aux deux adresses depuis la pose : un « retour » est alors possible
SAMBA_ETAT = ETAT + "/samba.json"      # voie passive : lecture soutenue d'une vidéo par la box sur le partage Samba
CLES_DERNIER = ETAT + "/keyscan-dernier"
RECONSTITUE = ETAT + "/reconstitution-faite"
REVEIL = os.environ.get("BOX_ABSENCE_REVEIL", PILE + "/config/demandes/data/box-reveil.json")   # bouton « Je suis rentré » de la page
SMBSTATUS = os.environ.get("BOX_ABSENCE_SMBSTATUS", "")             # essais : fichier texte « smbstatus -b » puis « -L » (séparés par ====)
SMB_IO = os.environ.get("BOX_ABSENCE_SMB_IO", "")                   # essais : fichier JSON {pid: rchar}
LECTURE_MIN_S, LECTURE_MIN_OCTETS = 120, 50 * 1024 * 1024
KEYSCAN_INTERVALLE = 600
VIDEO = (".mkv", ".mp4", ".m4v", ".avi", ".m2ts", ".ts", ".mov", ".wmv", ".iso", ".webm")
KNOWN = os.environ.get("BOX_ABSENCE_KNOWN_HOSTS", PILE + "/config/kodi-ssh/known_hosts")
KEYSCAN = os.environ.get("BOX_ABSENCE_KEYSCAN", "/usr/bin/ssh-keyscan")
CONDITION = os.path.dirname(os.path.abspath(__file__)) + "/box-absence-condition.sh"
UNITES = ["media-kodi-biblio", "media-vus", "media-notes-synchro", "media-kodi-maliste", "media-journal-visionnage", "media-pistes-observation",
          "media-box-telemetrie", "media-kodi-fonds", "media-box-sauvegarde", "media-kodi-nettoyage", "media-trident-kodi", "media-kodi-rattrapage",
          "media-controle-interface", "media-trailarr-kodi", "media-seance", "media-ecran-noir"]
INCONNU_INTERVALLE = 86400
ETAT_PAGE = os.environ.get("BOX_ABSENCE_ETAT_PAGE", PILE + "/config/demandes/data/box-pause-etat.json")
DEMANDE_MAX_AGE = 600


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def absente():
    return os.path.exists(INTERRUPTEUR)


def depuis():
    """Début de la pause (date du fichier interrupteur), ou None."""
    try:
        return os.path.getmtime(INTERRUPTEUR)
    except OSError:
        return None


def _ecrire(chemin, texte, mode=0o644, media=False):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(tmp, mode)
    if media and os.geteuid() == 0:
        try:
            st = os.stat(os.path.dirname(chemin)); os.chown(tmp, st.st_uid, st.st_gid)
        except OSError:
            pass
    os.replace(tmp, chemin)


def evenement(genre, t=None, **d):
    os.makedirs(ETAT, exist_ok=True)
    with open(JOURNAL, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(d, genre=genre, t=int(t or time.time())), ensure_ascii=False) + "\n")


def evenements(t0=0):
    r = []
    try:
        for l in open(JOURNAL, encoding="utf-8"):
            try:
                e = json.loads(l)
            except ValueError:
                continue
            if e.get("t", 0) >= t0:
                r.append(e)
    except OSError:
        pass
    return r


def reprise():
    try:
        return int(open(REPRISE).read().strip() or 0) or None
    except (OSError, ValueError):
        return None


def synchroniser(simuler=False, cause=None, profil=None):
    """Interrupteur posé (par ce script ou à la main) -> témoin de la page et marqueur de pause présents, événement « pause » une fois."""
    if not absente():
        return False
    t = depuis()
    if not os.path.exists(EN_PAUSE):
        if simuler:
            log("[simulation] marqueur de pause et témoin de la page à écrire"); return True
        _ecrire(EN_PAUSE, "%d\n" % t)
        _ecrire(ETAT + "/pause-debut", "%d\n" % t)
        for f in (REPRISE, PARTIE, RECONSTITUE):
            try:
                os.remove(f)
            except OSError:
                pass
        evenement("pause", t=t, **({"cause": cause} if cause else {}), **({"profil": profil} if profil else {}))
    if not os.path.exists(TEMOIN) and not simuler:
        _ecrire(TEMOIN, json.dumps({"absente": True, "depuis": int(t), "source": "config/BOX-ABSENTE"}) + "\n", 0o640, media=True)
    return True


def activer(simuler=False, cause=None, profil=None):
    if absente():
        log("déjà en pause depuis le", time.strftime("%d/%m %H:%M", time.localtime(depuis())))
    elif simuler:
        log("[simulation] création de", INTERRUPTEUR)
    else:
        _ecrire(INTERRUPTEUR, "Pause d'absence de la box : posée le %s. Levée : rm de ce fichier, ou scripts/box-absence.py --retour, "
                "ou seule par la sonde quand la box revient (clé d'hôte connue).\n" % time.strftime("%d/%m/%Y %H:%M"), 0o644)
        os.chmod(INTERRUPTEUR, 0o644)
    synchroniser(simuler, cause, profil)
    if not simuler:
        etat_page()
    return 0


def lever(cause, adresse=None, simuler=False):
    if simuler:
        log("[simulation] levée de la pause (%s%s)" % (cause, " : " + adresse if adresse else "")); return 0
    for f in (INTERRUPTEUR, TEMOIN, EN_PAUSE, PARTIE, SAMBA_ETAT, RECONSTITUE):
        try:
            os.remove(f)
        except OSError:
            pass
    t = int(time.time())
    _ecrire(REPRISE, "%d\n" % t)
    evenement("reprise", t=t, cause=cause, adresse=adresse)
    log("pause levée (%s) : rattrapages étalés sur 30 min, écran noir sans cycle HDMI ni redémarrage pendant 30 min" % cause)
    etat_page()
    return 0


def etat_page():
    """environnement-20261225 : {en_pause, depuis, levee_a, cause} pour la page (« En pause depuis… », « Pause levée à 16:58 »)."""
    ev = [e for e in evenements() if e.get("genre") in ("pause", "reprise")]
    der = ev[-1] if ev else {}
    if absente():
        d = {"en_pause": True, "depuis": int(depuis() or 0) or None, "levee_a": None,
             "cause": der.get("cause") if der.get("genre") == "pause" else None}
    else:
        r = reprise()
        d = {"en_pause": False, "depuis": None, "levee_a": r, "cause": der.get("cause") if der.get("genre") == "reprise" else None}
    texte = json.dumps(d, ensure_ascii=False) + "\n"
    try:
        if open(ETAT_PAGE, encoding="utf-8").read() == texte:
            return d
    except OSError:
        pass
    try:
        _ecrire(ETAT_PAGE, texte, 0o644, media=True)
    except OSError as e:
        log("état pour la page non écrit (%s)" % type(e).__name__)
    return d


def lire_demande(maintenant=None):
    """-> (demande, profil, refus) d'après REVEIL ; (None, None, None) s'il n'y a pas de demande."""
    if not os.path.exists(REVEIL):
        return None, None, None
    try:
        d = json.load(open(REVEIL, encoding="utf-8"))
    except (OSError, ValueError):
        return None, None, "fichier illisible ou malformé"
    if not isinstance(d, dict):
        return None, None, "fichier malformé"
    dem, quand, profil = d.get("demande", "reveil"), d.get("quand"), d.get("profil")
    if dem not in ("reveil", "pause"):
        return None, None, "demande inconnue"
    if isinstance(quand, bool) or not isinstance(quand, (int, float)):
        return dem, None, "« quand » absent ou pas un nombre"
    if not isinstance(profil, str) or not profil.strip():
        return dem, None, "« profil » absent"
    if any(d.get(k) for k in ("essai", "test")) or any(m in profil.lower() for m in ("essai", "test")):
        return dem, profil, "marque d'essai"
    age = (maintenant or time.time()) - quand
    if age > DEMANDE_MAX_AGE or age < -60:
        return dem, profil, "demande vieille de %d min" % (age // 60) if age > 0 else "date dans le futur"
    return dem, profil, None


def consommer_demande(dem):
    """Copie sous ETAT puis retrait (pas de déplacement : REVEIL et ETAT sont deux montages distincts dans le bac à sable)."""
    try:
        os.makedirs(ETAT, exist_ok=True)
        with open(REVEIL, "rb") as s, open(ETAT + "/box-%s-traite-%s.json" % (dem or "demande", time.strftime("%Y%m%d-%H%M%S")), "wb") as c:
            c.write(s.read())
    except OSError:
        pass
    try:
        os.remove(REVEIL)
        return True
    except OSError as e:
        log("demande de la page NON retirée (%s) : elle sera relue" % type(e).__name__)
        return False


def traiter_demande(simuler=False, maintenant=None):
    """None s'il n'y a rien à faire ; sinon le code de retour de la sonde (la demande a été traitée, acceptée ou refusée)."""
    dem, profil, refus = lire_demande(maintenant)
    if dem is None and refus is None:
        return None
    if simuler:
        log("[simulation] demande de la page : %s%s" % (dem, " REFUSÉE (%s)" % refus if refus else "")); return 0
    consommer_demande(dem)
    if refus:
        evenement("demande-refusee", demande=dem, profil=profil, raison=refus)
        log("demande « %s » de la page refusée : %s" % (dem, refus))
        etat_page()
        return 0
    if dem == "pause":
        if absente():
            log("demande de pause de la page : déjà en pause"); etat_page(); return 0
        log("demande de pause de la page (%s)" % profil)
        return activer(cause="bouton de la page", profil=profil)
    if absente() or os.path.exists(EN_PAUSE):
        return lever("bouton « Je suis rentré » de la page")
    log("demande de réveil de la page : pas de pause en cours, rien à faire"); etat_page()
    return 0


def cles_connues():
    r = set()
    try:
        for l in open(KNOWN, encoding="utf-8"):
            p = l.split()
            if len(p) >= 3 and not l.startswith("#"):
                r.add((p[1], p[2]))
    except OSError:
        pass
    return r


def empreinte(blob):
    try:
        return "SHA256:" + base64.b64encode(hashlib.sha256(base64.b64decode(blob)).digest()).decode().rstrip("=")
    except (ValueError, TypeError):
        return "?"


def cles_presentees(adresse):
    """Clés d'hôte présentées sur le port 22 (ssh-keyscan : échange de clés seulement, aucun identifiant, aucune authentification)."""
    try:
        r = subprocess.run([KEYSCAN, "-T", "5", "-t", "ed25519,ecdsa,rsa", adresse], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return set()
    out = set()
    for l in r.stdout.splitlines():
        p = l.split()
        if len(p) >= 3 and not l.startswith("#"):
            out.add((p[1], p[2]))
    return out


def adresses():
    a = os.environ.get("BOX_ABSENCE_ADRESSES")
    if a:
        return [x for x in a.split(",") if x]
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lib_commun as lc
    h = lc.env("COREELEC_HOST", fichiers=("media.env",)) or lc.KODI_HOTE_DEFAUT
    s = lc.env("COREELEC_HOST_SECOURS", fichiers=("media.env",)) or lc.KODI_HOTE_REPLI
    return [h] + ([s] if s != h else [])


def _smb():
    """(sessions {pid: ip}, fichiers [(pid, chemin, accès)]) du conteneur media-samba (lecture seule, côté station)."""
    if SMBSTATUS:
        b, l = open(SMBSTATUS, encoding="utf-8").read().split("====")
    else:
        run = lambda *a: subprocess.run(["docker", "exec", "media-samba", "smbstatus"] + list(a), capture_output=True, text=True, timeout=30).stdout
        b, l = run("-b"), run("-L")
    sessions = {}
    for ligne in b.splitlines():
        m = __import__("re").match(r"\s*(\d+)\s+\S+\s+\S+\s+(\S+)", ligne)
        if m:
            sessions[m.group(1)] = m.group(2).split("(")[0]
    fichiers = []
    for ligne in l.splitlines():
        c = ligne.split()
        if len(c) >= 13 and c[0].isdigit():           # … SharePath Name Jour Mois JJ HH:MM:SS AAAA
            fichiers.append((c[0], c[6].rstrip("/") + "/" + " ".join(c[7:-5]), c[4]))
    return sessions, fichiers


def _rchar(pid):
    if SMB_IO:
        return int(json.load(open(SMB_IO)).get(pid, 0))
    r = subprocess.run(["docker", "exec", "media-samba", "cat", "/proc/%s/io" % pid], capture_output=True, text=True, timeout=30).stdout
    for ligne in r.splitlines():
        if ligne.startswith("rchar:"):
            return int(ligne.split()[1])
    return 0


def lecture_samba(maintenant=None):
    """Voie passive (rien envoyé à la box) : un même fichier vidéo ouvert en lecture par une session venue d'une adresse de la box,
    depuis plus de 2 min, avec plus de 50 Mo lus par cette session depuis = quelqu'un regarde. Renvoie le fichier, ou None."""
    t = maintenant or time.time()
    try:
        sessions, fichiers = _smb()
    except Exception:
        return None
    box = set(adresses())
    vus = [(p, f) for p, f, acces in fichiers if sessions.get(p) in box and f.lower().endswith(VIDEO) and "RDONLY" in acces.upper()]
    try:
        avant = json.load(open(SAMBA_ETAT))
    except (OSError, ValueError):
        avant = {}
    if not vus:
        _ecrire(SAMBA_ETAT, "{}\n"); return None
    cle = "%s|%s" % vus[0]
    for p, f in vus:
        if "%s|%s" % (p, f) == avant.get("cle"):
            cle = avant["cle"]
    p, f = cle.split("|", 1)
    lu = _rchar(p)
    if avant.get("cle") != cle:
        _ecrire(SAMBA_ETAT, json.dumps({"cle": cle, "debut": int(t), "rchar0": lu}) + "\n"); return None
    if t - avant["debut"] >= LECTURE_MIN_S and lu - avant["rchar0"] >= LECTURE_MIN_OCTETS:
        return f
    return None


def sonde(simuler=False, maintenant=None):
    r = traiter_demande(simuler, maintenant)            # environnement-20261225 : demandes de la page (réveil ou pause), validées
    if r is not None:
        return r
    if not simuler:
        etat_page()
    if not absente():
        if os.path.exists(EN_PAUSE):                     # interrupteur retiré à la main : reprise constatée ici
            return lever("manuelle (fichier retiré)", simuler=simuler)
        reconstituer(simuler)
        return 0
    synchroniser(simuler)                                # voie 2 (bouton « Je suis rentré » de la page) : traiter_demande() ci-dessus
    f = lecture_samba(maintenant)                        # voie 1 : lecture soutenue vue sur le partage Samba (passif)
    if f:
        return lever("lecture d'une vidéo par la box (Samba : %s)" % os.path.basename(f), simuler=simuler)
    try:                                                 # voie 3 : départ puis retour par la clé d'hôte, au plus toutes les 10 min
        if (maintenant or time.time()) - float(open(CLES_DERNIER).read().strip()) < KEYSCAN_INTERVALLE:
            return 0
    except (OSError, ValueError):
        pass
    if not simuler:
        _ecrire(CLES_DERNIER, "%d\n" % (maintenant or time.time()))
    connues = cles_connues()
    if not connues:
        log("aucune clé d'hôte connue de la box (%s) : la sonde ne peut rien reconnaître, pause gardée" % KNOWN); return 0
    muettes = 0
    for a in adresses():
        vues = cles_presentees(a)
        if not vues:
            muettes += 1
            continue
        if vues & connues:
            if not os.path.exists(PARTIE):     # pause posée box encore là : on attend qu'elle soit partie, puis revenue
                log("%s : la box est encore là (jamais vue absente depuis la pose) : pause gardée" % a)
                continue
            log("%s présente la clé d'hôte connue de la box" % a)
            return lever("sonde : box revenue", adresse=a, simuler=simuler)
        fp = sorted(empreinte(b) for _, b in vues)[0]
        deja = [e for e in evenements(time.time() - INCONNU_INTERVALLE) if e.get("genre") == "inconnu" and e.get("adresse") == a and e.get("empreinte") == fp]
        log("%s répond avec une clé d'hôte INCONNUE (%s) : ce n'est pas la box, pause gardée" % (a, fp))
        if not deja and not simuler:
            evenement("inconnu", adresse=a, empreinte=fp)
    if muettes == len(adresses()) and not os.path.exists(PARTIE) and not simuler:
        _ecrire(PARTIE, "%d\n" % time.time())
        log("aucune réponse aux adresses de la box : départ constaté, le prochain retour lèvera la pause")
    return 0


def reconstituer(simuler=False, rpc=None, maintenant=None):
    """Au réveil (9 min après la reprise, box libre) : ce que Kodi a gardé pendant la pause (dernière lecture, compteur, reprise) devient
    des lignes « reconstitue » du journal de visionnage. Perdu : les séances répétées d'un même titre (seule la dernière reste), la durée
    réellement vue, la qualité image / son, le profil Enfants (Kodi ne répond que pour le profil ouvert)."""
    t = maintenant or time.time()
    r = reprise()
    if not r or os.path.exists(RECONSTITUE) or t - r < 9 * 60:
        return 0
    try:
        debut = int(open(ETAT + "/pause-debut").read().strip())
    except (OSError, ValueError):
        debut = None
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lib_commun as lc
    if rpc is None:
        if not lc.kodi_libre():
            return 0                                     # jamais pendant une lecture : au passage suivant
        rpc = lc.kodi_rpc
    if not debut:
        _ecrire(RECONSTITUE, "pas de date de pause\n"); return 0
    apres = {"field": "lastplayed", "operator": "after", "value": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(debut))}
    lignes = []
    for m in (rpc("VideoLibrary.GetMovies", {"filter": apres, "properties": ["title", "year", "lastplayed", "playcount", "resume", "runtime", "uniqueid", "file"]}) or {}).get("movies", []):
        lignes.append(_ligne_rec("movie", m, (m.get("uniqueid") or {}).get("tmdb"), None))
    series = {}
    for e in (rpc("VideoLibrary.GetEpisodes", {"filter": apres, "properties": ["title", "showtitle", "season", "episode", "lastplayed", "playcount", "resume", "runtime", "tvshowid", "file"]}) or {}).get("episodes", []):
        sid = e.get("tvshowid")
        if sid not in series:
            try:
                series[sid] = ((rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": sid, "properties": ["uniqueid", "year"]}) or {}).get("tvshowdetails") or {})
            except Exception:
                series[sid] = {}
        lignes.append(_ligne_rec("episode", e, (series[sid].get("uniqueid") or {}).get("tmdb"), series[sid].get("year")))
    separer_marquages(lignes, marquages_page())
    if simuler:
        log("[simulation] %d séance(s) reconstituée(s), dont %d marquage(s) « vu » sans lecture" % (
            len(lignes), sum(1 for l in lignes if l["origine"] == "marquage"))); return 0
    dossier = os.environ.get("BOX_ABSENCE_VISIONNAGE", PILE + "/config/demandes/data/visionnage")
    for l in sorted(lignes, key=lambda x: x["debut"]):
        p = "%s/journal-%s.jsonl" % (dossier, time.strftime("%Y", time.localtime(l["debut"])))
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(l, ensure_ascii=False) + "\n")
    _ecrire(RECONSTITUE, "%d séances\n" % len(lignes))
    n = sum(1 for l in lignes if l["origine"] == "marquage")
    evenement("reconstitution", seances=len(lignes) - n, marquages=n)
    return 0


def marquages_page():
    """coherence-20261225 : marquages « vu » de la page déjà faits sur la télé -> [(genre, tmdb, portée, saison, épisode, début, fin)].
    Lecture seule de data/vus.db ; base absente ou illisible : [] (la règle des lectures impossibles de separer_marquages reste)."""
    base = os.environ.get("BOX_ABSENCE_VUS", PILE + "/config/demandes/data/vus.db")
    try:
        import sqlite3
        c = sqlite3.connect("file:%s?mode=ro" % base, uri=True, timeout=5)
        try:
            return [tuple(r) for r in c.execute("select genre, tmdb, portee, saison, episode, quand, fait_quand from actions "
                                                "where action='vu' and etat='faite' and tmdb is not null and fait_quand is not null")]
        finally:
            c.close()
    except Exception:
        return []


MARGE_MARQUAGE_S, RAFALE_S = 120, 60


def separer_marquages(lignes, marques):
    """coherence-20261225 (constat 1.1) : un marquage « vu » (série, saison, épisode, film) n'est JAMAIS du temps regardé. Kodi date un
    marquage comme une lecture ; est donc un marquage une ligne finie :
      1. dont la date tombe pendant l'exécution d'un marquage de la page qui la couvre (vus.db) ; ou
      2. finie à moins de 60 s d'une autre : deux titres entiers ne se finissent pas dans la même minute (geste fait à la télécommande).
    Effet : vu_s = 0, début = fin, « origine » = marquage ; l'état « vu » (termine) reste. Les autres : « origine » = kodi (durée déduite)."""
    fins = sorted(l["fin"] for l in lignes if l["termine"])
    for l in lignes:
        l["origine"] = "kodi"
        if not l["termine"]:
            continue
        t = l.get("tmdb_serie") if l["type"] == "episode" else l.get("tmdb")
        g = "tv" if l["type"] == "episode" else "movie"
        page = any(m[0] == g and m[1] == t and m[5] - MARGE_MARQUAGE_S <= l["fin"] <= m[6] + MARGE_MARQUAGE_S
                   and (m[2] in ("serie", "film") or m[3] == l.get("s") and (m[2] == "saison" or m[4] == l.get("e"))) for m in marques)
        if page or sum(1 for f in fins if abs(f - l["fin"]) < RAFALE_S) > 1:
            l.update(vu_s=0, debut=l["fin"], origine="marquage")
    return lignes


def _ligne_rec(genre, x, tmdb, annee):
    try:
        fin = int(time.mktime(time.strptime(x.get("lastplayed") or "", "%Y-%m-%d %H:%M:%S")))
    except ValueError:
        fin = int(time.time())
    duree = int(x.get("runtime") or 0)
    pos = int(float((x.get("resume") or {}).get("position") or 0))
    termine = bool(x.get("playcount")) and pos == 0
    vu = duree if termine else pos
    tmdb = int(tmdb) if str(tmdb or "").isdigit() else None
    return {"titre": x.get("title"), "annee": str(annee or x.get("year") or ""), "serie": x.get("showtitle"), "s": x.get("season"), "e": x.get("episode"),
            "type": genre, "tmdb": tmdb, **({"tmdb_serie": tmdb} if genre == "episode" else {}), "fichier": "", "prov": "?", "profil": "home", "q": {},
            "debut": fin - vu, "fin": fin, "vu_s": vu, "pos_fin": pos or duree, "duree": duree, "termine": termine, "v": 1, "reconstitue": True}


def ligne_bilan(t0):
    """Lignes du bilan pour les événements depuis t0 (le bilan passe une fois par jour : chaque événement y paraît une fois)."""
    r = []
    for e in evenements(t0):
        quand = time.strftime("%d/%m à %H:%M", time.localtime(e["t"]))
        if e["genre"] == "pause":
            r.append("Box en pause d'absence depuis le %s%s : ses automatismes sont suspendus, rien ne lui est envoyé ; reprise seule à son retour." % (
                quand, " (%s)" % e["cause"] if e.get("cause") else ""))
        elif e["genre"] == "demande-refusee":
            r.append("Demande « %s » de la page refusée le %s (%s) : rien n'a changé." % (e.get("demande") or "?", quand, e.get("raison") or "?"))
        elif e["genre"] == "reprise":
            r.append("Box revenue le %s (%s) : pause levée, rattrapages étalés sur 30 min." % (quand, e.get("cause") or "?"))
        elif e["genre"] == "reconstitution":
            m = e.get("marquages") or 0
            r.append("Visionnage pendant l'absence : %d séance(s) reconstituée(s) d'après Kodi (dernière lecture de chaque titre seulement)%s." % (
                e.get("seances", 0), ", et %d titre(s) marqué(s) vu(s) sans être comptés comme regardés" % m if m else ""))
        elif e["genre"] == "inconnu":
            r.append("ALERTE box : un appareil INCONNU répond à l'adresse %s (clé %s, le %s) ; ce n'est pas la box, pause gardée." % (
                e.get("adresse"), (e.get("empreinte") or "?")[:20], quand))
    return r


def etat():
    if absente():
        log("box en PAUSE d'absence depuis le", time.strftime("%d/%m %H:%M", time.localtime(depuis())))
    else:
        r = reprise()
        log("box active" + (" (reprise le %s)" % time.strftime("%d/%m %H:%M", time.localtime(r)) if r else ""))
    return 0


def main(av):
    simuler = "--simuler" in av
    if "--sonde" in av:
        return sonde(simuler)
    if "--appliquer" in av:
        return activer(cause="manuelle (--appliquer)")
    if "--retour" in av:
        return lever("manuelle (--retour)") if (absente() or os.path.exists(EN_PAUSE)) else (log("pas de pause en cours") or 0)
    if "--etat" in av:
        return etat()
    if simuler:
        etat()
        for u in UNITES:
            c = subprocess.run([CONDITION, u]).returncode
            log("  %-28s %s" % (u, "tourne" if c == 0 else "SAUTÉE"))
        if not absente():
            log("--appliquer poserait la pause : toutes ces unités seraient sautées")
        return 0
    print(__doc__.split("usage :")[1].split("Variables")[0], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
