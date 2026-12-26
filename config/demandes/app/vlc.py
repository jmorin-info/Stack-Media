"""vlc : lecture dans VLC / Infuse depuis le téléphone, fiabilisée et expliquée (pwa-vlc-20261222, demande de jmorin :
« pourquoi sur épisode et film, la lecture sur VLC ne fonctionne pas toujours »).

Ce que fait ce module (chargé par mobile.init ; aucune écriture hors de /data) :
  1. Contrôle AVANT d'ouvrir VLC : GET /w/mobile/verifier?type=movie|ep&id=<Radarr|Sonarr> : le fichier est-il là et lisible
     (64 Kio lus au début et à la fin, en temps borné : c'est ce que VLC lit d'abord pour l'index d'un MKV), quel est son débit
     (poids / durée), une copie « Garder sur le disque » est-elle en cours, y a-t-il une version mobile prête, des sous-titres FR à côté ?
     Réponse : niveau ok | attention | impossible, cause et phrase en clair, lien NEUF (jeton de 48 h) pour VLC / Infuse.
  2. Journal des essais de lecture (/data/mobile/lectures.jsonl, sans jeton ni chemin) : contrôle, ouverture demandée par la page,
     première requête réellement reçue de VLC / Infuse, refus (lien expiré, fichier absent, format, profil), liens de streaming perdus,
     redémarrages de la page. GET /w/mobile/diagnostic : « Pourquoi ça n'a pas marché ? » (dernier essai, cause en clair, conseil).
     python3 -I vlc.py --bilan <journal> [heures] : compteurs par cause (contrôle de nuit).
  3. Liens de streaming « /w/flux/<id> » (Regarder en streaming, Choisir la version) : gardés dans /data/flux-liens.json (600) au lieu
     de la seule mémoire : un redémarrage de media-demandes (71 le 22/12) ne les fait plus disparaître ; durée 3 h au lieu de 40 min ;
     redirections du débrideur résolues côté station avant de répondre à VLC ; réponse au HEAD (Infuse) ; lien refusé par le débrideur =
     réponse claire et cause journalisée.
  4. Sous-titres : GET /w/mobile/st/<jeton>/<nom>.srt sert le .srt français posé à côté du fichier (Bazarr), s'il existe.
Sécurité : mêmes règles que mobile.py (aucun chemin ne vient du client, liste blanche de racines, profil Enfants, jamais d'écriture
dans la médiathèque). Le fichier des liens de streaming contient des liens du débrideur : droits 600, purge 24 h après expiration."""
import http.client, json, os, re, sys, threading, time, urllib.parse

E = os.environ
CTX = {}
DATA = E.get("MOBILE_DATA", "/data/mobile")
JOURNAL = E.get("VLC_JOURNAL", DATA + "/lectures.jsonl")
DIRECTS = os.path.join(os.path.dirname(JOURNAL) or ".", "envois-directs.json")   # envois faits par la page elle-même, ouverts en ce moment
FLUX_FICHIER = E.get("VLC_FLUX_FICHIER", os.path.join(os.path.dirname(DATA.rstrip("/")) or "/data", "flux-liens.json"))
RAPATRIEMENT = E.get("VLC_RAPATRIEMENT_ETAT", "/data/rapatriement/etat.json")
TTL_FLUX = 3 * 3600          # 40 min avant : trop court pour reprendre un film après une pause ou rouvrir VLC
GARDE_EXPIRES = 24 * 3600    # un lien expiré reste connu 24 h : « expiré » plutôt que « inconnu » dans le diagnostic
JOURNAL_MAX = 3000
DELAI_ESSAI = 8.0            # lecture d'essai du fichier (s) : au-delà, la source est jugée trop lente pour VLC
SRT_SUFFIXES = (".fr.srt", ".fre.srt", ".fra.srt", ".french.srt", ".fr.forced.srt", ".fr.sdh.srt", ".fr.hi.srt")
_LOCK = threading.Lock()
_VU = {}
_RESOLU = {}
_DESACTIVE_JUSQUA = [0.0]

# cause -> (phrase en clair, conseil) ; « ok » n'est pas un échec
CAUSES = {
    "ok": ("Le lien répondait et VLC a bien reçu le fichier.", ""),
    "lien_expire": ("Le lien de lecture avait expiré : il venait d'une fiche restée ouverte longtemps ou de l'historique de VLC.",
                    "Rouvre la fiche et touche de nouveau VLC : un lien neuf est fabriqué à chaque fois."),
    "lien_invalide": ("Le lien de lecture était abîmé (copié en partie, ou modifié).", "Rouvre la fiche et touche de nouveau VLC."),
    "lien_streaming_expire": ("Le lien de streaming avait expiré.", "Relance « Regarder en streaming » ou « Choisir la version »."),
    "lien_streaming_perdu": ("Le lien de streaming n'existait plus : lien de plus de 24 h, ou station redémarrée avant le correctif du 22/12 au soir (ces liens ne survivaient pas à un redémarrage).",
                             "Relance « Regarder en streaming » ou « Choisir la version »."),
    "debrideur_refuse": ("Le service de streaming a refusé le lien (lien périmé ou fichier retiré).", "Relance « Regarder en streaming », ou choisis une autre version."),
    "source_absente": ("Le fichier n'est plus là : lien de streaming cassé, ou disque débranché.", "Choisis une autre version, ou demande le titre de nouveau."),
    "source_lente": ("Le fichier a mis trop longtemps à répondre (streaming lent ou disque qui se réveille).", "Réessaie dans une minute ; sinon « Télécharger dans VLC » pour le regarder hors connexion."),   # pwa-flux-20261223 : plus de version allégée conseillée (règle de jmorin : toujours la meilleure qualité)
    "format_refuse": ("Ce type de fichier n'était pas servi par la station.", "Regarde-le sur la TV, ou demande une autre version."),
    "plus_dans_mediatheque": ("Le titre n'a plus de fichier dans la médiathèque (remplacé ou supprimé).", "Rouvre la fiche : la nouvelle version s'affichera."),
    "profil_enfants": ("Profil Enfants : ce titre est réservé au profil Parent.", "Passe sur le profil Parent."),
    "occupe": ("Trop de lectures en même temps sur la station.", "Ferme les autres lectures (TV, autre téléphone) puis réessaie."),
    "trop_lourd": ("Le fichier est plus lourd que ce que ta connexion pouvait faire passer : VLC risque de s'arrêter pour charger.",
                   "Wi-Fi rapide conseillé, ou « Télécharger dans VLC » en Wi-Fi pour le regarder ensuite hors connexion (fichier original, pleine qualité)."),   # pwa-flux-20261223
    "vlc_pas_ouvert": ("VLC n'a jamais demandé le fichier : l'application ne s'est pas ouverte (VLC pas installé, ou l'iPhone a bloqué l'ouverture).",
                       "Vérifie que « VLC for Mobile » est installé (App Store). Depuis l'icône de l'écran d'accueil, accepte « Ouvrir dans VLC » ; sinon ouvre la page dans Safari."),
    "coupure": ("La station a redémarré pendant la lecture (mise à jour de la page) : VLC a perdu la connexion.",
                "Rouvre la fiche et relance VLC : il reprend où tu en étais."),
    "service": ("La station n'a pas pu répondre (service momentanément indisponible).", "Réessaie dans une minute."),
}
ECHECS = set(CAUSES) - {"ok", "trop_lourd"}      # pwa-verif-20261226 : une mesure de débit informe, ce n'est pas une lecture ratée
COURT = {"lien_expire": "lien expiré", "lien_invalide": "lien abîmé", "lien_streaming_expire": "lien de streaming expiré",
         "lien_streaming_perdu": "lien de streaming perdu", "debrideur_refuse": "refusé par le service de streaming", "source_absente": "fichier absent",
         "source_lente": "fichier trop lent", "format_refuse": "format refusé", "plus_dans_mediatheque": "plus dans la médiathèque",
         "profil_enfants": "profil Enfants", "occupe": "station occupée", "trop_lourd": "connexion trop lente", "vlc_pas_ouvert": "VLC pas ouvert",
         "coupure": "coupure (redémarrage)", "service": "service indisponible"}


def init(ctx):
    CTX.update(ctx)
    try:
        os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
    except OSError:
        pass
    journal("demarrage", "ok")
    coupes_au_redemarrage()
    accrocher_flux()


def log(m):
    CTX.get("log", print)("vlc : " + m)


# ---------------------------------------------------------------- journal des essais (sans jeton ni chemin)
def journal(ev, cause, titre="", **kw):
    d = {"t": int(time.time()), "ev": ev, "cause": cause}
    if titre:
        d["titre"] = str(titre)[:120]
    d.update({k: v for k, v in kw.items() if v not in (None, "")})
    l = json.dumps(d, ensure_ascii=False) + "\n"
    with _LOCK:
        try:
            with open(JOURNAL, "a", encoding="utf-8") as f:
                f.write(l)
            if os.path.getsize(JOURNAL) > 900_000:
                lignes = open(JOURNAL, encoding="utf-8").readlines()[-JOURNAL_MAX:]
                with open(JOURNAL + ".tmp", "w", encoding="utf-8") as f:
                    f.writelines(lignes)
                os.replace(JOURNAL + ".tmp", JOURNAL)
        except OSError:
            pass


def lire_journal(chemin=None, depuis=0):
    out = []
    try:
        for l in open(chemin or JOURNAL, encoding="utf-8"):
            try:
                d = json.loads(l)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("t", 0) >= depuis:
                out.append(d)
    except OSError:
        pass
    return out


def appli(ua):
    u = (ua or "").lower()
    if "vlc" in u:
        return "VLC"
    if "infuse" in u:
        return "Infuse"
    if "applecoremedia" in u or "atv/" in u:
        return "lecteur iOS"
    if "mozilla" in u:
        return "navigateur"
    return "autre"


def acces(h):
    hote = (h.headers.get("Host") or "").lower()
    if ".ts.net" in hote or hote.startswith("station"):
        return "Tailscale"
    ip = h.client_address[0] if h.client_address else ""
    return "maison" if ip.startswith("10.0.0.") else "station"


# ---------------------------------------------------------------- événements reçus de mobile.py (route /w/mobile/f)
def cause_refus(message):
    m = (message or "").lower()
    if "profil enfants" in m:
        return "profil_enfants"
    if "extension" in m:
        return "format_refuse"
    if "fichier introuvable" in m or "hors bibliothèque" in m:
        return "source_absente"
    if "médiathèque" in m or "radarr" in m:
        return "plus_dans_mediatheque"
    if "expiré" in m or "invalide" in m:
        return "lien_invalide"
    return "service"


def etat_jeton(t):
    """-> (cause, genre, ident) d'un jeton refusé : « lien_expire » si la signature est bonne mais la date passée (titre retrouvable)."""
    m = sys.modules.get("mobile")
    try:
        import base64, hmac
        p, s = t.rsplit(".", 1)
        if not hmac.compare_digest(s.encode(), m.signer(p).encode()):
            return "lien_invalide", None, None
        d = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
        return ("lien_expire" if d.get("x", 0) < time.time() else "lien_invalide"), d.get("g"), d.get("i")
    except Exception:
        return "lien_invalide", None, None


def titre_de(genre, ident):
    try:
        return sys.modules["mobile"].resoudre(genre, int(ident))["titre"]
    except Exception:
        return ""


def refus_fichier(h, jeton, message):
    cause = cause_refus(message)
    titre = ""
    if cause == "lien_invalide":
        cause, g, i = etat_jeton(jeton)
        if g and i:
            titre = titre_de(g, i)
    cle = ("refus", jeton[-12:], cause)
    if _deja(cle, 60):
        return
    journal("refus", cause, titre, app=appli(h.headers.get("User-Agent")), acces=acces(h))


def occupe(h, titre=""):
    if not _deja(("occupe", titre), 60):
        journal("refus", "occupe", titre, app=appli(h.headers.get("User-Agent")), acces=acces(h))


def lecture(h, r, jeton, code):
    """Première requête reçue d'une même lecture (VLC envoie des dizaines de requêtes Range : une ligne par lecture et par 10 min)."""
    app = appli(h.headers.get("User-Agent"))
    h._lecture = {"titre": str(r.get("titre") or "")[:120], "app": app, "acces": acces(h), "cle": "%s:%s" % (r.get("genre"), r.get("id"))}
    if "mesure=1" in (h.path or "") or _deja(("lecture", jeton[-12:], app), 600):   # mesure de débit faite par la page : pas une lecture
        return
    rg = (h.headers.get("Range") or "")[:40]
    journal("lecture", "ok", r.get("titre"), app=app, acces=acces(h), code=code, plage=rg, cle="%s:%s" % (r.get("genre"), r.get("id")),
            dl=("dl=1" in (h.path or "")) or None)


# pwa-verif-20261226 : media-porte envoie les octets et survit au redémarrage de la page : aucune lecture n'est coupée. Seul un envoi fait par la page
# elle-même (sans la porte) l'est : ceux qui sont ouverts sont notés sur disque, et ceux qui y restent au démarrage suivant ont été coupés.
_OUVERTS = {}


def _ecrire_ouverts():
    try:
        with open(DIRECTS + ".tmp", "w", encoding="utf-8") as f:
            json.dump(list(_OUVERTS.values()), f, ensure_ascii=False)
        os.replace(DIRECTS + ".tmp", DIRECTS)
    except OSError:
        pass


def envoi_debut(h, nom):
    """Un envoi direct commence -> repère à rendre à envoi_fin."""
    i, d = object(), dict(getattr(h, "_lecture", None) or {"titre": str(nom or "")[:120], "app": appli(h.headers.get("User-Agent")), "acces": acces(h)})
    with _LOCK:
        _OUVERTS[i] = d
        _ecrire_ouverts()
    return i


def envoi_fin(i):
    with _LOCK:
        if _OUVERTS.pop(i, None) is not None:
            _ecrire_ouverts()


def coupes_au_redemarrage():
    try:
        with open(DIRECTS, encoding="utf-8") as f:
            L = json.load(f)
        os.remove(DIRECTS)
    except (OSError, ValueError):
        return
    vus = set()
    for x in L if isinstance(L, list) else []:      # VLC ouvre plusieurs connexions pour une lecture : une seule ligne
        if isinstance(x, dict) and (x.get("cle"), x.get("titre"), x.get("app")) not in vus:
            vus.add((x.get("cle"), x.get("titre"), x.get("app")))
            journal("coupure", "coupure", x.get("titre"), app=x.get("app"), acces=x.get("acces"), cle=x.get("cle"))


def _deja(cle, duree):
    now = time.time()
    with _LOCK:
        if len(_VU) > 2000:
            for k in [k for k, v in _VU.items() if now - v > 3600]:
                _VU.pop(k, None)
        if now - _VU.get(cle, 0) < duree:
            return True
        _VU[cle] = now
    return False


# ---------------------------------------------------------------- noms de fichier dans les liens
def nom_url(nom):
    """Nom de fichier du lien remis à VLC / Infuse : ASCII sans espace ni signe (« L'Attaque des Titans - S01E01.mkv » ->
    « L-Attaque-des-Titans-S01E01.mkv »). Le serveur ne s'en sert pas (seul le jeton compte) ; un nom sans caractère à encoder reste
    valable même si une application décode l'adresse deux fois (espaces, apostrophes, « & », « + », « # », accents)."""
    import unicodedata
    mm = re.fullmatch(r"(.*?)(\.[A-Za-z0-9]{1,5})?", nom or "", re.S)
    base, ext = mm.group(1), mm.group(2) or ""
    a = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    a = re.sub(r"[^A-Za-z0-9]+", "-", a).strip("-")[:120] or "video"
    e = re.sub(r"[^A-Za-z0-9.]", "", ext)[:6]
    return a + e


# ---------------------------------------------------------------- contrôle avant d'ouvrir VLC
def essai_lecture(chemin, taille):
    """Lit 64 Kio au début et à la fin (index d'un MKV), en temps borné. -> (ok, millisecondes, erreur)."""
    res = {}

    def lire():
        t0 = time.time()
        try:
            with open(chemin, "rb") as f:
                if not f.read(65536):
                    raise OSError("vide")
                if taille > 131072:
                    f.seek(taille - 65536)
                    f.read(65536)
            res["ms"] = int((time.time() - t0) * 1000)
        except OSError as e:
            res["err"] = type(e).__name__
    th = threading.Thread(target=lire, daemon=True)
    th.start()
    th.join(DELAI_ESSAI)
    if th.is_alive():
        return False, int(DELAI_ESSAI * 1000), "lent"
    if "err" in res:
        return False, 0, res["err"]
    return True, res["ms"], ""


def debit_conseil(mbps):
    """Débit moyen du fichier (Mb/s) -> (classe, conseil court)."""
    if mbps <= 0:
        return "inconnu", ""
    if mbps <= 8:
        return "leger", "passe aussi en 4G"
    if mbps <= 20:
        return "moyen", "bonne 4G, 5G ou Wi-Fi"
    if mbps <= 40:
        return "lourd", "Wi-Fi conseillé"
    return "tres_lourd", "Wi-Fi rapide conseillé, ou télécharge-le dans VLC pour le regarder hors connexion"   # pwa-flux-20261223 : information neutre, plus de version allégée conseillée


def debit_fichier(r, s=None):
    d = (s or {}).get("duree_s") or r.get("duree_s") or 0
    return round(r["taille"] * 8 / d / 1e6) if d and r.get("taille") else 0


def copie_en_cours(genre, ident):
    """« Garder sur le disque » en cours pour ce titre ? (etat.json publié par la station ; lecture seule)"""
    cle = ("film:%d" if genre == "movie" else "episode:%d") % ident
    try:
        d = json.load(open(RAPATRIEMENT, encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for t in (d.get("en_cours") or []):
        if t.get("cle") == cle:
            return {"pct": t.get("pct"), "etat": "en_cours"}
    for t in (d.get("titres") or []):
        if t.get("cle") == cle and t.get("etat") in ("en_cours", "en_file", "demande"):
            return {"pct": t.get("pct"), "etat": t.get("etat")}
    return None


def srt_fr(chemin_arr):
    """.srt français posé à côté du fichier (même nom de base). Chemin dérivé de celui de Radarr/Sonarr, jamais du client."""
    m = sys.modules["mobile"]
    p = chemin_arr
    for a, b in m.TRADUCTION:
        if p.startswith(a):
            p = b + p[len(a):]
    base = os.path.splitext(p)[0]
    for suf in SRT_SUFFIXES:
        c = base + suf
        if ".." in c.split("/") or not c.startswith(m.RACINES):
            continue
        r = os.path.realpath(c)
        if r.startswith(m.RACINES) and r.endswith(".srt") and os.path.isfile(r) and 0 < os.path.getsize(r) < 5_000_000:
            return r
    return None


def verifier(h, genre, ident):
    m = sys.modules["mobile"]
    base = {"ok": False, "genre": genre, "id": ident}
    try:
        genre, ident, r = m.resoudre_choisi(h, genre, ident)   # lot Versions (26/12) : la version retenue pour ce profil
        m.verifie_profil(h, r)
    except m.Refus as e:
        c = cause_refus(str(e))
        journal("controle", c, acces=acces(h))
        return dict(base, niveau="impossible", cause=c, message=CAUSES[c][0], conseil=CAUSES[c][1])
    titre = r["titre"]
    try:
        reel = m.chemin_sur(r["chemin"])
    except m.Refus as e:
        c = cause_refus(str(e))
        journal("controle", c, titre, acces=acces(h))
        return dict(base, niveau="impossible", cause=c, titre=titre, message=CAUSES[c][0], conseil=CAUSES[c][1])
    ok, ms, err = essai_lecture(reel, r["taille"])
    with m._LOCK:
        s = (m._SONDES.get((r["chemin"], r["taille"])) or (0, None))[1]   # sonde déjà faite par /w/mobile/info : pas de nouvel appel (jusqu'à 90 s)
    mbps = debit_fichier(r, s)
    classe, conseil = debit_conseil(mbps)
    ext = os.path.splitext(reel)[1].lower()
    jet = m.jeton(genre, ident)
    rep = dict(base, ok=True, titre=titre, nom=r["nom"], ext=ext.lstrip("."), taille=r["taille"], taille_txt=m.taille_txt(r["taille"]),
               debit_mbps=mbps, debit_classe=classe, debit_conseil=conseil, lecture_ms=ms,
               video=(s or {}).get("video") or "", lien="/w/mobile/f/%s/%s" % (jet, nom_url(r["nom"] + ext)),
               lien_dl="/w/mobile/f/%s/%s?dl=1" % (jet, nom_url(r["nom"] + ext)), niveau="ok", cause="ok", message="", conseil="")
    if not ok:
        c = "source_lente" if err == "lent" else "source_absente"
        rep.update(niveau="impossible", cause=c, message=CAUSES[c][0], conseil=CAUSES[c][1])
    elif classe == "tres_lourd":
        rep.update(niveau="attention", message="Fichier très lourd (%d Mb/s en moyenne) : %s." % (mbps, conseil))
    cp = copie_en_cours(genre, ident)
    if cp:
        rep["copie"] = "Copie vers le disque de la station en cours%s : la lecture n'est pas coupée (le fichier est remplacé d'un bloc, octet pour octet)." % (
            " (%d %%)" % cp["pct"] if isinstance(cp.get("pct"), (int, float)) else "")
    st = srt_fr(r["chemin"])
    if st:
        rep["srt"] = "/w/mobile/st/%s/%s" % (jet, nom_url(r["nom"] + ".fr.srt"))
    # pwa-suite-20261224 (cohérence, constat 4) : la règle du foyer veut-elle des sous-titres français (piste servie hors VF) ?
    sl = sys.modules.get("son_lib")
    p = sl.piste(r.get("tmdb")) if sl and r.get("genre") == "movie" else None
    rep["st_fr_voulus"] = (p["langue"] != "fre") if p else (r.get("langue") or "") not in ("French", "")
    tr = m.travail_de(genre, ident)
    if tr:
        rep["mobile"] = m.vue_travail(tr)
    rep["mobile_possible"] = s is None or "Dolby Vision profil 5" not in (s.get("raison") or "")
    rep["mobile_est_txt"] = "~" + m.taille_txt(m.estimation(r, s))
    rep["ici"] = bool(s and s.get("lisible"))
    journal("controle", rep["cause"], titre, acces=acces(h), debit=mbps, ms=ms, cle="%s:%d" % (genre, ident))
    return rep


# ---------------------------------------------------------------- diagnostic « Pourquoi ça n'a pas marché ? »
def analyser(evs, maintenant=None):
    """Rattache chaque ouverture demandée par la page à ce qui a suivi. -> liste d'essais {t, titre, app, acces, cause}."""
    maintenant = maintenant or time.time()
    evs = [e for e in evs if e.get("acces") != "station"]   # requêtes de la station elle-même (essais, agents) : pas des essais de jmorin
    essais, mesures = [], {}
    for i, e in enumerate(evs):
        ev = e.get("ev")
        if ev == "ouverture":
            suite = [x for x in evs[i + 1:] if x["t"] - e["t"] <= 120 and x.get("cle") == e.get("cle") and x.get("ev") in ("lecture", "refus")]
            if suite:
                continue      # la requête de VLC (ou son refus) est comptée pour elle-même
            if maintenant - e["t"] < 120:
                continue      # trop tôt pour conclure
            essais.append(dict(e, cause="vlc_pas_ouvert"))
        elif ev in ("refus", "flux", "coupure"):
            essais.append(e)
        elif ev == "lecture":
            apres = next((x for x in evs[i + 1:] if x.get("cle") and x.get("cle") == e.get("cle") and x.get("ev") in ("lecture", "coupure")), {})
            if apres.get("ev") != "coupure":      # coupée : la ligne « coupure » la remplace
                essais.append(e)
        elif ev == "mesure" and e.get("cause") == "trop_lourd":
            k = e.get("cle") or e.get("titre")
            if e["t"] - mesures.get(k, 0) > 600:  # la page mesure deux fois (vérification, puis ouverture) : une seule ligne
                essais.append(e)
            mesures[k] = e["t"]
    return essais


def en_clair(e):
    c = e.get("cause") or "ok"
    ph, cs = CAUSES.get(c, CAUSES["service"])
    return {"heure": time.strftime("%d/%m %H:%M", time.localtime(e.get("t", 0))), "titre": e.get("titre") or "", "app": e.get("app") or "",
            "acces": e.get("acces") or "", "cause": c, "echec": c in ECHECS, "phrase": ph, "conseil": cs,
            "detail": ("%s Mb/s mesurés pour un fichier de %s Mb/s" % (e.get("mesure"), e.get("debit"))) if e.get("mesure") else ""}


def bilan(evs, depuis):
    """Compteurs par cause (essais échoués) depuis « depuis » (epoch) ; redémarrages comptés à part."""
    ess = [e for e in analyser(evs) if e["t"] >= depuis]
    n = {}
    for e in ess:
        if e.get("cause") in ECHECS:
            n[e["cause"]] = n.get(e["cause"], 0) + 1
    return {"essais": len(ess), "echecs": sum(n.values()), "par_cause": dict(sorted(n.items(), key=lambda x: -x[1])),
            "mesures": sum(1 for e in ess if e.get("ev") == "mesure"),
            "lectures_ok": sum(1 for e in ess if e.get("cause") == "ok" and e.get("ev") == "lecture"),
            "redemarrages": sum(1 for e in evs if e.get("ev") == "demarrage" and e["t"] >= depuis)}


def diagnostic():
    evs = lire_journal(depuis=time.time() - 7 * 86400)
    ess = analyser(evs)
    derniers = [en_clair(e) for e in ess[-12:]][::-1]
    dernier_echec = next((x for x in derniers if x["echec"]), None)
    return {"ok": True, "derniers": derniers, "dernier_echec": dernier_echec, "bilan_24h": bilan(evs, time.time() - 86400)}


# ---------------------------------------------------------------- liens de streaming /w/flux (options.py, versions.py)
class FluxPersistant(dict):
    """dict {id: (url, expiration)} d'options._FLUX, recopié sur disque à chaque ajout ou retrait (écriture atomique, 600)."""

    def __setitem__(self, k, v):
        super().__setitem__(k, v)
        self.sauver()
        threading.Thread(target=resoudre_redirections, args=(k, v[0]), daemon=True).start()

    def pop(self, k, *d):
        """options.regarder retire les liens expirés : on les garde 24 h pour dire « expiré » plutôt que « inconnu »."""
        v = self.get(k)
        if v and v[1] > time.time() - GARDE_EXPIRES:
            return v
        return super().pop(k, *d)

    def sauver(self):
        now = time.time()
        d = {k: [v[0], v[1]] for k, v in list(self.items()) if v[1] > now - GARDE_EXPIRES}
        try:
            fd = os.open(FLUX_FICHIER + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(d, f)
            os.replace(FLUX_FICHIER + ".tmp", FLUX_FICHIER)
        except OSError:
            pass


def charger_flux():
    d = FluxPersistant()
    try:
        brut = json.load(open(FLUX_FICHIER))
        now = time.time()
        for k, v in brut.items():
            if isinstance(v, list) and len(v) == 2 and str(v[0]).startswith("http") and v[1] > now - GARDE_EXPIRES:
                dict.__setitem__(d, k, (v[0], float(v[1])))
    except (OSError, ValueError, AttributeError):
        pass
    return d


def accrocher_flux():
    """Branche la persistance et la durée de 3 h sur options.py (module chargé avant mobile) sans en réécrire les routes."""
    o = sys.modules.get("options")
    if not o or getattr(o, "_vlc_accroche", False):
        return
    anc = o._FLUX
    n = charger_flux()
    for k, v in anc.items():
        dict.__setitem__(n, k, v)
    o._FLUX = n
    o.TTL_FLUX = TTL_FLUX
    o.flux = flux
    o._vlc_accroche = True


def resoudre_redirections(ident, url, delai=5):
    """Suit jusqu'à 4 redirections du lien du débrideur (requête d'un octet). Résultat gardé : (code, url finale)."""
    if time.time() < _DESACTIVE_JUSQUA[0]:
        return
    u0 = url
    try:
        for _ in range(5):
            u = urllib.parse.urlsplit(url)
            C = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
            c = C(u.hostname, u.port, timeout=delai)
            try:
                c.request("GET", (u.path or "/") + ("?" + u.query if u.query else ""), headers={"Range": "bytes=0-0", "User-Agent": "media-demandes"})
                rep = c.getresponse()
                st, loc = rep.status, rep.getheader("Location")
            finally:
                c.close()
            if st in (301, 302, 303, 307, 308) and loc:
                url = urllib.parse.urljoin(url, loc)
                continue
            with _LOCK:
                _RESOLU[ident] = (st, url if url != u0 else None, time.time())
            return
    except (OSError, http.client.HTTPException, ValueError):
        _DESACTIVE_JUSQUA[0] = time.time() + 600      # pas d'accès Internet : on n'insiste pas, VLC suivra lui-même
        with _LOCK:
            _RESOLU.pop(ident, None)


def flux(h, ident):
    """Remplace options.flux : 302 vers le lien (final) du débrideur, GET et HEAD ; refus expliqués et journalisés."""
    o = sys.modules["options"]
    v = o._FLUX.get(ident)
    app, ac = appli(h.headers.get("User-Agent")), acces(h)
    if not v or v[1] < time.time():
        c = "lien_streaming_expire" if v else "lien_streaming_perdu"
        if not _deja(("flux", ident, c), 60):
            journal("flux", c, app=app, acces=ac)
        return h.envoyer(404 if not v else 410, {"erreur": CAUSES[c][0] + " " + CAUSES[c][1]})
    with _LOCK:
        res = _RESOLU.get(ident)
    if res and res[0] in (401, 403, 404, 410, 451):
        if not _deja(("flux", ident, "debrideur_refuse"), 60):
            journal("flux", "debrideur_refuse", app=app, acces=ac, code=res[0])
        return h.envoyer(502, {"erreur": CAUSES["debrideur_refuse"][0] + " " + CAUSES["debrideur_refuse"][1]})
    if not _deja(("flux", ident, "ok", app), 600):
        journal("flux", "ok", app=app, acces=ac)
    h.send_response(302)
    h.send_header("Location", (res[1] if res and res[1] else None) or v[0])
    h.send_header("Cache-Control", "no-store")
    h.send_header("Content-Length", "0")
    h.end_headers()


# ---------------------------------------------------------------- routes (appelées par mobile.route)
def route(h, meth, chemin, q):
    """-> True si traité. Accès web déjà vérifié par mobile.route."""
    m = sys.modules["mobile"]
    if meth in ("GET", "HEAD"):
        if chemin == "/w/mobile/verifier":
            genre = q.get("type") if q.get("type") in ("movie", "ep", "mv", "ev") else None
            if not genre:
                raise m.Refus("type inconnu")
            h.envoyer(200, verifier(h, genre, m.entier(q.get("id"))))
            return True
        if chemin == "/w/mobile/diagnostic":
            h.envoyer(200, diagnostic())
            return True
        mm = re.fullmatch(r"/w/mobile/st/([A-Za-z0-9_\-]{10,300}\.[0-9a-f]{32})/([^/]{1,300})", chemin)
        if mm:
            genre, ident = m.lire_jeton(mm.group(1))
            r = m.resoudre(genre, ident)
            m.verifie_profil(h, r)
            st = srt_fr(r["chemin"])
            if not st:
                h.envoyer(404, {"erreur": "pas de sous-titres français à côté de ce fichier"})
                return True
            b = open(st, "rb").read()
            h.send_response(200)
            h.send_header("Content-Type", "application/x-subrip; charset=utf-8")
            h.send_header("Content-Length", str(len(b)))
            h.send_header("Content-Disposition", "attachment; " + m.en_tete_nom(r["nom"] + ".fr.srt"))
            h.send_header("Cache-Control", "private, no-store")
            h.send_header("Connection", "close")
            h.end_headers()
            if h.command != "HEAD":
                h.wfile.write(b)
            return True
        return False
    if meth == "POST" and chemin == "/w/mobile/essai":
        c = h.corps_json() or {}
        genre = c.get("type") if c.get("type") in ("movie", "ep", "mv", "ev") else None
        if not genre:
            raise m.Refus("type inconnu")
        ident = m.entier(c.get("id"))
        quoi = c.get("quoi") if c.get("quoi") in ("ouverture", "mesure") else "ouverture"
        app = c.get("app") if c.get("app") in ("VLC", "Infuse", "VLC (téléchargement)") else "VLC"
        try:
            mesure = round(float(c.get("mesure") or 0), 1) or None
            debit = int(c.get("debit") or 0) or None
        except (TypeError, ValueError):
            mesure = debit = None
        cause = "trop_lourd" if (quoi == "mesure" and mesure and debit and mesure < debit) else "ok"
        journal(quoi, cause, str(c.get("titre") or "")[:120], app=app, acces=acces(h), mesure=mesure, debit=debit, cle="%s:%d" % (genre, ident))
        h.envoyer(200, {"ok": True})
        return True
    return False


if __name__ == "__main__":
    # python3 -I vlc.py --bilan <journal> [heures] : compteurs par cause (contrôle de nuit), JSON sur la sortie
    if len(sys.argv) >= 3 and sys.argv[1] == "--bilan":
        heures = float(sys.argv[3]) if len(sys.argv) > 3 else 24
        evs = lire_journal(sys.argv[2])
        b = bilan(evs, time.time() - heures * 3600)
        b["phrases"] = {k: CAUSES[k][0] for k in b["par_cause"]}
        b["resume"] = ", ".join("%s : %d" % (COURT.get(k, k), n) for k, n in b["par_cause"].items())
        print(json.dumps(b, ensure_ascii=False))
    else:
        sys.exit("usage : vlc.py --bilan <journal lectures.jsonl> [heures]")
