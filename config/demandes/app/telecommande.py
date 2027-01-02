# -*- coding: utf-8 -*-
"""telecommande : télécommande complète de la box (pavé, volume, pistes, saisie de texte) et « Demander à la TV » (IA) (pwa-20261222).
Module de media-demandes (stdlib seule), chargé par serveur.py. Complète tv.py (lecture, pause, stop, pistes) sans le remplacer.

Routes (identifiants web ; POST : mêmes contrôles anti-CSRF que /w/tv) :
  GET  /w/tv/riche                  état de la lecture enrichi : affiche, qualité (pastilles), volume, repère « passer l'intro », épisode suivant
  POST /w/tv/rc    {cmd, ...}       une touche de télécommande (liste fermée COMMANDES)
  POST /w/tv/ia    {texte, profil}  « Demander à la TV » : phrase -> actions de la LISTE BLANCHE ACTIONS -> exécution
                   {choix:{...}}    suite d'une demande ambiguë (le titre choisi dans la liste de candidats)
  POST /api/tv/demande {texte}      même moteur pour un Raccourci iOS (Siri) ; réponse courte {ok, parle, ...} ; profil Parent par défaut
Garanties (demande de jmorin du 22/12/2026) :
  - AUCUN JSON-RPC brut ne vient d'un client ni du modèle : le modèle ne produit qu'une liste d'actions nommées, validée ici ligne par ligne ;
    chaque action est traduite en appels JSON-RPC par ce module, qui n'appelle que les méthodes de KODI_AUTORISE (liste fermée) ;
  - INTERDITS quoi qu'on demande : VideoLibrary.Clean/Scan/Set*/Remove*, changement de profil, CEC, redémarrage/extinction/veille, System.*, Addons.*,
    Settings.Set*, Files.*, toute commande shell/SSH, toute capture d'écran, toute écriture de l'état « vu » ou des points de reprise (la reprise ne se fait
    que par Player.Open avec resume=true, comme une lecture normale) ;
  - profil Enfants : navigation et lecture des seuls titres autorisés (tv.titre_ok_enfants), pas d'accès aux listes complètes de la box ;
  - journal local : /data/ia-tv.log (phrase tronquée, actions validées, résultat), sans secret."""
import difflib, json, os, re, sys, threading, time, unicodedata

E = os.environ
CTX = {}
APP = os.path.dirname(os.path.abspath(__file__))
JOURNAL = os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "ia-tv.log")
MAX_TEXTE = 200
_V = threading.Lock()


def init(ctx):
    CTX.update(ctx)


def mod(nom):
    import sys
    return sys.modules.get(nom)      # notes-20261222 : None si le module n'est pas chargé (essais isolés)


def log(m):
    CTX["log"]("telecommande : " + m)


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().replace("'", " ").replace("’", " ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


# ---------------------------------------------------------------- JSON-RPC : liste fermée de méthodes
KODI_AUTORISE = frozenset((
    "JSONRPC.Ping", "Profiles.GetCurrentProfile",
    "Input.Up", "Input.Down", "Input.Left", "Input.Right", "Input.Select", "Input.Back", "Input.Home", "Input.ContextMenu", "Input.Info", "Input.SendText",
    "Player.GetActivePlayers", "Player.GetItem", "Player.GetProperties", "Player.PlayPause", "Player.Stop", "Player.Seek", "Player.GoTo",
    "Player.SetAudioStream", "Player.SetSubtitle", "Player.Open",
    "Application.SetVolume", "Application.SetMute", "Application.GetProperties",
    "GUI.ActivateWindow",
    "VideoLibrary.GetMovies", "VideoLibrary.GetTVShows", "VideoLibrary.GetEpisodes"))


class Refus(Exception):
    pass


def kodi(methode, params=None, delai=4):
    if methode not in KODI_AUTORISE and (methode, params) != APPEL_SEANCE:      # le seul Addons.* permis : l'appel figé, paramètres identiques
        raise Refus(methode)
    return mod("tv").rpc(methode, params, delai)


# ---------------------------------------------------------------- touches de la télécommande
TOUCHES = {"haut": "Input.Up", "bas": "Input.Down", "gauche": "Input.Left", "droite": "Input.Right", "ok": "Input.Select", "retour": "Input.Back",
           "accueil": "Input.Home", "menu": "Input.ContextMenu", "infos": "Input.Info"}
SAUTS = (10, 15, 30, 60, 90, 120, 300, 600)
# sections de la box (GUI.ActivateWindow « videos » sur un chemin fixe de la maison) ; les chemins ne viennent jamais du client
SECTIONS_BOX = {"films": "videodb://movies/titles/", "series": "videodb://tvshows/titles/"}
# « Séance » (22/12) : UN appel figé, pas d'Addons.* en général. Le script de la box ne lit aucun argument et fait ce que fait l'entrée « Séance de la
# semaine » de l'accueil : RunPlugin(plugin://service.seance.cinema/?action=jouer). Retour arrière : voir CONFIG-APPLIQUEE § 69.
APPEL_SEANCE = ("Addons.ExecuteAddon", {"addonid": "script.seance.lancer"})
SECTIONS_PWA = ("accueil", "reprendre", "ma-liste", "calendrier", "bilan", "collections", "gardes")   # « gardes » : lot 6 pwa-20261222 (onglet Gardés de la page)
SECTIONS_PWA_BOX = ("seance",)       # section « seance » : lance la séance (appel figé) au lieu d'ouvrir un dossier
LANGUES = {"fr": ("fra", "fre", "fr"), "en": ("eng", "en"), "ja": ("jpn", "ja"), "ko": ("kor", "ko"), "es": ("spa", "es"), "it": ("ita", "it"), "de": ("ger", "deu", "de")}
LANG_TXT = {"fr": "française", "en": "anglaise", "ja": "japonaise", "ko": "coréenne", "es": "espagnole", "it": "italienne", "de": "allemande"}
COMMANDES = tuple(TOUCHES) + ("pause", "reprendre", "bascule", "stop", "avancer", "reculer", "volume_plus", "volume_moins", "muet", "audio", "soustitres",
                              "texte", "suivant", "passer_intro", "section", "aller")


def _sec(t):
    return mod("tv").sec(t)


def _pos_etat():
    return mod("tv").etat()


def _joueur():
    pid, _ = mod("tv").lecteur()
    return pid


def commande_rc(c, profil="parent"):
    """Une touche. -> {ok, message?, etat?}. Lève rien : toute erreur devient un message."""
    cmd = c.get("cmd")
    if cmd not in COMMANDES:
        return {"ok": False, "message": "Commande inconnue."}
    tv = mod("tv")
    try:
        if cmd in TOUCHES:
            kodi(TOUCHES[cmd])
            return {"ok": True}
        if cmd == "texte":
            t = "".join(ch for ch in str(c.get("texte") or "") if ch >= " ")[:80]
            if not t.strip():
                return {"ok": False, "message": "Texte vide."}
            kodi("Input.SendText", {"text": t, "done": bool(c.get("valider", False))})
            return {"ok": True, "message": "Texte envoyé à la télé."}
        if cmd in ("volume_plus", "volume_moins"):
            r = kodi("Application.SetVolume", {"volume": "increment" if cmd == "volume_plus" else "decrement"})
            return {"ok": True, "volume": r}
        if cmd == "muet":
            kodi("Application.SetMute", {"mute": "toggle"})
            return {"ok": True}
        if cmd == "section":
            return section_box(str(c.get("section") or ""), profil)
        if cmd == "bascule":
            pid = _joueur()
            if pid is None:
                return {"ok": False, "message": "Rien n'est en lecture sur la télé."}
            kodi("Player.PlayPause", {"playerid": pid})
            tv._ETAT["t"] = 0
            return {"ok": True}
        if cmd in ("avancer", "reculer"):
            n = int(c.get("secondes") or 30)
            n = n if n in SAUTS else 30
            pid = _joueur()
            if pid is None:
                return {"ok": False, "message": "Rien n'est en lecture sur la télé."}
            kodi("Player.Seek", {"playerid": pid, "value": {"seconds": n if cmd == "avancer" else -n}})
            tv._ETAT["t"] = 0
            return {"ok": True}
        if cmd == "aller":
            return aller(c.get("position"), c.get("duree"))
        if cmd == "suivant":
            pid = _joueur()
            if pid is None:
                return {"ok": False, "message": "Rien n'est en lecture sur la télé."}
            kodi("Player.GoTo", {"playerid": pid, "to": "next"})
            tv._ETAT["t"] = 0
            return {"ok": True}
        if cmd == "passer_intro":
            return passer_intro()
        # pause, reprendre, stop, audio, soustitres : tv.commande (déjà éprouvé)
        if cmd in ("audio", "soustitres"):
            return tv.commande(cmd, c.get("index"))
        return tv.commande(cmd)
    except Refus:
        return {"ok": False, "message": "Commande refusée."}
    except tv.Injoignable:
        return {"ok": False, "message": "La box est éteinte ou ne répond pas."}
    except ValueError as x:
        return {"ok": False, "message": "La box a refusé : %s" % str(x)[:80]}


def aller(position, duree=None):
    """Barre de position : va à une seconde précise du film (d'après Moonlight, lum/remote.py « to »). Nombre entier de secondes, dans le film.
    duree : celle que la page affichait ; si le film a changé entre-temps, rien ne bouge."""
    def nombre(v):
        return isinstance(v, int) and not isinstance(v, bool)
    if not nombre(position) or position < 0 or (duree is not None and not nombre(duree)):
        return {"ok": False, "message": "Position invalide."}
    pid = _joueur()
    if pid is None:
        return {"ok": False, "message": "Rien n'est en lecture sur la télé."}
    total = _sec((kodi("Player.GetProperties", {"playerid": pid, "properties": ["totaltime"]}) or {}).get("totaltime"))
    if total <= 0:
        return {"ok": False, "message": "Ce programme ne permet pas de choisir un moment."}
    if duree is not None and abs(duree - total) > 2:
        return {"ok": False, "message": "Le film a changé entre-temps : rien n'a bougé."}
    if position > total:
        return {"ok": False, "message": "Position invalide."}
    position = min(position, max(0, total - 5))      # le bout de la barre ne termine pas le film (il serait coché « vu »)
    kodi("Player.Seek", {"playerid": pid, "value": {"time": {"hours": position // 3600, "minutes": position % 3600 // 60, "seconds": position % 60, "milliseconds": 0}}})
    mod("tv")._ETAT["t"] = 0
    _CACHE.pop("riche", None)
    return {"ok": True, "position": position}


def section_box(nom, profil):
    if nom == "accueil_tv":
        nom = "accueil"
    if nom == "accueil":
        kodi("Input.Home")
        return {"ok": True}
    if profil == "enfants":
        return {"ok": False, "message": "Profil Enfants : les listes complètes de la télé ne sont pas ouvertes depuis la télécommande."}
    if nom == "seance":
        return lancer_seance()
    chemin = SECTIONS_BOX.get(nom)
    if not chemin:
        return {"ok": False, "message": "Section inconnue."}
    kodi("GUI.ActivateWindow", {"window": "videos", "parameters": [chemin]})
    return {"ok": True}


def lancer_seance():
    """Lance la séance de la semaine sur la télé (appel figé APPEL_SEANCE). Refusé si une lecture est en cours (la séance la remplacerait)."""
    if _joueur() is not None:
        return {"ok": False, "message": "Une lecture est déjà en cours sur la télé : arrête-la d'abord."}
    kodi(*APPEL_SEANCE)
    mod("tv")._ETAT["t"] = 0
    return {"ok": True, "message": "Je lance la séance de la semaine sur la télé."}


def passer_intro():
    """Seulement si un repère d'intro fiable existe pour le fichier en cours et que la position est dedans (sinon aucun bouton, aucun effet)."""
    e = riche()
    r = (e.get("lecture") or {}).get("intro")
    if not r:
        return {"ok": False, "message": "Pas de repère d'intro pour ce titre."}
    pid = _joueur()
    pos = (e["lecture"] or {}).get("position") or 0
    kodi("Player.Seek", {"playerid": pid, "value": {"seconds": max(1, int(r["fin"]) - int(pos))}})
    mod("tv")._ETAT["t"] = 0
    return {"ok": True}


# ---------------------------------------------------------------- état enrichi
def _poster(genre, tmdb):
    try:
        return mod("dispo").meta(genre, int(tmdb)).get("poster") or ""
    except Exception:
        return ""


def _qualite(vs, aus, nom_audio=""):
    p = []
    w, h = int(vs.get("width") or 0), int(vs.get("height") or 0)
    if w >= 3600 or h >= 2000:
        p.append("4K")
    elif w >= 1800 or h >= 1000:
        p.append("1080p")
    elif h:
        p.append("%dp" % h)
    hdr = str(vs.get("hdrtype") or "").lower()
    if "dolby" in hdr:
        p.append("Dolby Vision")
    elif hdr:
        p.append("HDR10+" if "plus" in hdr else "HDR")
    cod, objets = codec_son(aus.get("codec"))
    nom = (str(aus.get("name") or "") + " " + nom_audio).lower()
    ch = int(aus.get("channels") or 0)
    if objets or "atmos" in nom:
        p.append(objets or "Atmos")
    elif "dtsx" in nom.replace(":", "").replace("-", "") or "dts:x" in nom:
        p.append("DTS:X")
    elif cod in ("truehd", "dtshd_ma"):
        p.append("TrueHD" if cod == "truehd" else "DTS-HD MA")
    elif cod:
        p.append(cod.upper().replace("EAC3", "DD+").replace("AC3", "DD"))
    if ch:
        p.append("%s.1" % (ch - 1) if ch > 2 else ("stéréo" if ch == 2 else "mono"))
    return p


def codec_son(codec):
    """(codec de base, « Atmos » / « DTS:X » / ""). La build p3i (T5a, Eclipse) précise le son dans le nom du codec : truehd_atmos,
    eac3_ddp_atmos, dtshd_ma_x, dtshd_ma_x_imax ; la R10 donne le codec de base seul."""
    c = str(codec or "").lower()
    for debut, base, objets in (("truehd_atmos", "truehd", "Atmos"), ("eac3_ddp_atmos", "eac3", "Atmos"), ("dtshd_ma_x", "dtshd_ma", "DTS:X")):
        if c.startswith(debut):
            return base, objets
    return ("dts" if c == "dca" else c), ""


# ---- détail d'une piste : numéro, format des sous-titres, nom donné par l'auteur du fichier.
# D'après Moonlight d'Alexandre Morin (Skolven), lum/remote.py (track, sub_name) et lum/tracks.py (format_of), GPL-2.0-or-later, repris avec son accord.
RE_COMMENTAIRE = re.compile(r"comment(?:ary|aire)", re.I)
RE_DESCRIPTION = re.compile(r"audio ?-?descri|descriptive|\bAD\b")
RE_CANADA = re.compile(r"\b(?:vfq|canad\w*|qu[ée]b\w*)\b", re.I)
RE_FICHIER = re.compile(r"[/\\]|\.(?:srt|ass|ssa|sup|sub|idx|mkv|mka|vtt)$", re.I)
# codes à deux lettres ou variantes -> un seul code par langue (les courants viennent de fiche_claire.CODES)
CODES_ST = {"tha": "th", "ind": "id", "vie": "vi", "ukr": "uk", "may": "ms", "msa": "ms", "hrv": "hr", "slo": "sk", "slk": "sk", "cat": "ca", "baq": "eu", "eus": "eu",
            "glg": "gl", "slv": "sl", "est": "et", "bul": "bg", "lit": "lt", "lav": "lv", "ice": "is", "isl": "is", "srp": "sr", "ben": "bn", "per": "fa", "fas": "fa",
            "tel": "te", "bur": "my", "mya": "my", "mal": "ml", "urd": "ur", "tam": "ta", "khm": "km", "sin": "si", "yue": "chi", "cmn": "chi", "kaz": "kk", "nob": "nor"}


def nom_piste(nom, libelle):
    """Nom donné par l'auteur du fichier, seulement s'il apprend quelque chose. Jamais un nom de fichier ni un simple code de langue."""
    n = " ".join(str(nom or "").split())
    if not n or RE_FICHIER.search(n) or re.fullmatch(r"[a-z]{2,3}(?:-[a-z]{2,4})?", n, re.I) and n.upper() not in ("VF", "VO", "VFF", "VFQ", "VFI", "VFB", "VOF"):
        return ""
    if norm(n) and set(norm(n).split()) <= set(norm(libelle).split()):
        return ""
    return n[:44]


def _code_st(langue):
    c = str(langue or "").lower().split("-")[0]
    c = mod("fiche_claire").CODES.get(c, c)
    return CODES_ST.get(c, c)


def formats_st(connues, vues):
    """Format (SRT, PGS…) de chaque piste de sous-titres de Kodi, ou "". connues : pistes lues dans le fichier par la station ; vues : celles de Kodi,
    qui ajoute les fichiers posés à côté, avant ou après. Aucun format n'est donné si les deux listes ne se correspondent pas sans ambiguïté."""
    n, m = len(connues), len(vues)
    vide = [""] * m
    if not n or n > m:
        return vide
    def pareil(d):
        for a, b in zip(connues, vues[d:d + n]):
            x, y = _code_st(a.get("langue")), _code_st(b.get("language"))
            if x != y and x not in ("", "und") and y not in ("", "und"):
                return -1
        return sum(1 for a, b in zip(connues, vues[d:d + n]) if a.get("titre") and a.get("titre") == b.get("name"))
    essais = {d: pareil(d) for d in {0, m - n}}
    bons = {d: k for d, k in essais.items() if k >= 0}
    if not bons:
        return vide
    haut = max(bons.values())
    if sum(1 for k in bons.values() if k == haut) > 1:
        return vide
    d = next(d for d, k in bons.items() if k == haut)
    court = [str(a.get("format") or "").split(" (")[0].strip() for a in connues]
    court = ["Texte" if x == "Timed Text" else x for x in court]
    return ["à part"] * d + court + ["à part"] * (m - n - d)


def st_connus(chemin):
    """Pistes de sous-titres du fichier en lecture, d'après la fiche image de la station (rien n'est relu sur le disque)."""
    fc = mod("fiche_claire")
    def par_nom(d):
        out = {}
        for x in (d.get("titres") or {}).values():
            if isinstance(x, dict) and x.get("chemin") and isinstance(x.get("image"), dict):
                k = os.path.basename(str(x["chemin"]))
                out[k] = None if k in out else [s for s in x["image"].get("sous_titres") or [] if isinstance(s, dict)]
        return out
    d = fc._json(fc.FICHE_IMAGE)
    if _ST["d"] is not d:
        _ST.update(d=d, v=par_nom(d) if isinstance(d, dict) else {})
    return _ST["v"].get(os.path.basename(str(chemin or ""))) or []


_ST = {"d": None, "v": {}}


def piste(s, kind, rang=None, forme=""):
    langue = (s.get("language") or "").lower()
    nom = (s.get("name") or "")
    bits = []
    for k, v in LANGUES.items():
        if langue in v:
            bits.append({"fr": "Français", "en": "Anglais", "ja": "Japonais", "ko": "Coréen", "es": "Espagnol", "it": "Italien", "de": "Allemand"}[k])
            break
    else:
        if langue and langue != "und":
            bits.append(langue.upper())
    if kind == "audio":
        cod, objets = codec_son(s.get("codec"))
        fm = {"truehd": "TrueHD", "eac3": "DD+", "ac3": "DD", "dtshd_ma": "DTS-HD MA", "dts": "DTS", "aac": "AAC", "flac": "FLAC", "opus": "Opus"}.get(cod, cod.upper())
        if objets == "DTS:X":
            fm = "DTS:X"
        elif objets or "atmos" in nom.lower():
            fm = (fm + " Atmos").strip()
        ch = int(s.get("channels") or 0)
        bits.append(" ".join(x for x in (fm, "%s.1" % (ch - 1) if ch > 2 else ("2.0" if ch == 2 else "")) if x))
    else:
        if s.get("isforced") or re.search(r"forc|forced", nom, re.I):
            bits.append("forcés")
        elif s.get("isimpaired") or re.search(r"sdh|malentend|hearing", nom, re.I):
            bits.append("malentendants")
        else:
            bits.append("complets")
    if RE_COMMENTAIRE.search(nom):
        bits.append("commentaire")
    elif kind == "audio" and RE_DESCRIPTION.search(nom):
        bits.append("audiodescription")
    if RE_CANADA.search(nom):
        bits.append("Canada")
    numero = (rang if rang is not None else s.get("index") or 0) + 1
    libelle = " · ".join(x for x in bits if x) or "Piste %d" % numero
    return {"index": s.get("index"), "libelle": libelle, "detail": " · ".join(x for x in ("Piste %d" % numero, forme, nom_piste(nom, libelle)) if x),
            "defaut": bool(s.get("isdefault")), "forcee": bool(s.get("isforced") or re.search(r"forc", nom, re.I))}


def riche():
    """tv.etat() + affiche, qualité, volume, repère d'intro, épisode suivant. Un seul jeu d'appels de lecture à la box (cache de 4 s)."""
    now = time.time()
    c = _CACHE.get("riche")
    if c and now - c[0] < 4:
        return c[1]
    base = dict(mod("tv").etat())
    if not base.get("joignable"):
        _CACHE["riche"] = (now, base)
        return base
    base["volume"] = None
    try:
        a = kodi("Application.GetProperties", {"properties": ["volume", "muted"]}) or {}
        base["volume"] = {"niveau": a.get("volume"), "muet": bool(a.get("muted"))}
    except Exception:
        pass
    L = base.get("lecture")
    if L:
        try:
            pid = _joueur()
            it = (kodi("Player.GetItem", {"playerid": pid, "properties": ["title", "showtitle", "season", "episode", "year", "uniqueid", "file", "tvshowid"]}) or {}).get("item") or {}
            pr = kodi("Player.GetProperties", {"playerid": pid, "properties": ["audiostreams", "subtitles", "currentaudiostream", "currentvideostream", "currentsubtitle", "subtitleenabled", "percentage"]}) or {}
            auds = pr.get("audiostreams") or []
            sts = pr.get("subtitles") or []
            try:
                formes = formats_st(st_connus(it.get("file")), sts)
            except Exception as e:                       # le format est un plus : sans lui, les pistes restent là
                log("formats de sous-titres : %s" % type(e).__name__)
                formes = [""] * len(sts)
            L["audio_pistes"] = [piste(s, "audio", i) for i, s in enumerate(auds)]
            L["st_pistes"] = [piste(s, "st", i, formes[i]) for i, s in enumerate(sts)]
            ca = pr.get("currentaudiostream") or {}
            L["qualite"] = _qualite(pr.get("currentvideostream") or {}, ca, ca.get("name") or "")
            tm = (it.get("uniqueid") or {}).get("tmdb")
            genre = "tv" if it.get("showtitle") else "movie"
            L["genre"] = genre
            L["tmdb"] = int(tm) if str(tm or "").isdigit() else None
            if L["tmdb"]:
                L["affiche"] = _poster(genre, L["tmdb"])
            L["titre_court"] = it.get("showtitle") or it.get("title") or L.get("titre")
            L["sous_titre"] = ("S%02dE%02d · %s" % (it.get("season") or 0, it.get("episode") or 0, it.get("title") or "")) if it.get("showtitle") else (str(it.get("year") or "") if it.get("year") else "")
            L["serie"] = bool(it.get("showtitle"))
            L["intro"] = None
            f = it.get("file")
            if f:
                try:
                    rp = mod("reperes")
                    cx = rp.con()
                    x = rp.chercher(cx, {"chemin": [f]}) if cx else None
                    i = (rp.reperes_de(x).get("intro") if x else None) or None
                    if i and L["position"] < i["fin"] - 2 and i["fin"] - i["debut"] >= 10:
                        L["intro"] = {"debut": int(i["debut"]), "fin": int(i["fin"])}
                except Exception:
                    pass
        except Exception as e:
            log("riche : %s" % type(e).__name__)
    _CACHE["riche"] = (time.time(), base)
    return base


_CACHE = {}


def lecture_enfants(e):
    """Revue de code (titre_court, 29/12) : profil Enfants : le titre en lecture n'est montré que s'il est connu (TMDb) ET permis (tv.titre_ok_enfants).
    Sinon (titre adulte, ou Kodi n'a pas rendu l'élément : titre brut de tv.etat sans numéro, que le filtre commun ne sait pas juger) : titre,
    sous-titre, affiche et numéro retirés, l'écran affiche « Lecture en cours » ; les commandes (pause, pistes, volume) restent. Copie : le cache
    de riche() n'est jamais modifié."""
    L = e.get("lecture") if isinstance(e, dict) else None
    if not L:
        return e
    try:
        if L.get("tmdb") and L.get("genre") in ("movie", "tv") and mod("tv").titre_ok_enfants(L["genre"], int(L["tmdb"]), L.get("titre_court") or ""):
            return e
    except Exception:
        pass
    L2 = {k: v for k, v in L.items() if k not in ("titre", "titre_court", "sous_titre", "affiche", "tmdb", "genre", "serie", "type")}
    L2.update(titre="Lecture en cours", titre_court="Lecture en cours", sous_titre="")
    for k in ("audio_pistes", "st_pistes"):      # le nom donné par l'auteur du fichier peut contenir le titre
        if isinstance(L2.get(k), list):
            L2[k] = [{a: b for a, b in p.items() if a != "detail"} for p in L2[k]]
    return dict(e, lecture=L2)


# ---------------------------------------------------------------- IA : règles, liste blanche, validation
ACTIONS = {
    "touche": {"direction": TOUCHES},
    "section": {"section": set(SECTIONS_PWA) | set(SECTIONS_BOX) | set(SECTIONS_PWA_BOX) | {"accueil_tv"}},
    "fiche": {"titre": str, "type": ("film", "serie", "indifferent")},
    "lire": {"titre": str, "type": ("film", "serie", "indifferent"), "saison": int, "episode": int, "prochain": bool, "langue": tuple(LANGUES) + ("vo", "vf"),
             "sous_titres": tuple(LANGUES) + ("off",)},
    "suivant": {}, "passer_intro": {}, "pause": {}, "reprendre": {}, "stop": {},
    "volume": {"sens": ("plus", "moins", "muet"), "niveau": int},
    "avancer": {"secondes": int}, "reculer": {"secondes": int},
    "audio": {"langue": tuple(LANGUES) + ("vo", "vf")},
    "sous_titres": {"langue": tuple(LANGUES) + ("off",)},
    "seance": {}, "suggestions": {"texte": str},
    # notes-20261222 : la notation est la SEULE action d'écriture ajoutée. Elle n'écrit que dans la base de la station (notes.db) ; la note part dans Kodi plus tard,
    # par la minuterie de la station (champ userrating seul, box libre) : ce module n'appelle toujours aucune méthode d'écriture de Kodi.
    "noter": {"titre": str, "type": ("film", "serie", "indifferent"), "note": ("aime_pas", "aime", "adore"), "etoiles": int},
    "statut": {"titre": str, "type": ("film", "serie", "indifferent")},
}
CHAMPS = {k for sp in ACTIONS.values() for k in sp}
ENFANTS_OK = {"touche", "section", "fiche", "lire", "suivant", "pause", "reprendre", "stop", "volume", "avancer", "reculer", "audio", "sous_titres", "noter", "statut"}
SECTIONS_ENFANTS = {"accueil", "accueil_tv", "calendrier"}
ACTIONS["tv_alimentation"] = {"etat": ("allumer", "eteindre"), "forcer": bool}   # pwa-tvlg-20261222 : règles seulement (hors SCHEMA du modèle), exécution par tvlg.py
ENFANTS_OK.add("tv_alimentation")   # pwa-tvlg-20261222 : allumer / éteindre permis au profil Enfants (télécommande)

SCHEMA = {"type": "object", "properties": {"actions": {"type": "array", "maxItems": 3, "items": {"type": "object", "properties": {
    "action": {"type": "string", "enum": sorted(ACTIONS)},
    "direction": {"type": "string", "enum": sorted(TOUCHES)},
    "section": {"type": "string", "enum": sorted(set(SECTIONS_PWA) | set(SECTIONS_BOX) | set(SECTIONS_PWA_BOX) | {"accueil_tv"})},
    "titre": {"type": "string"}, "type": {"type": "string", "enum": ["film", "serie", "indifferent"]},
    "saison": {"type": "integer"}, "episode": {"type": "integer"}, "prochain": {"type": "boolean"},
    "langue": {"type": "string", "enum": list(LANGUES) + ["vo", "vf", "off"]},
    "sous_titres": {"type": "string", "enum": list(LANGUES) + ["off"]},
    "sens": {"type": "string", "enum": ["plus", "moins", "muet"]}, "niveau": {"type": "integer"},
    "secondes": {"type": "integer"}, "texte": {"type": "string"},
    "note": {"type": "string", "enum": ["aime_pas", "aime", "adore"]}, "etoiles": {"type": "integer"}}, "required": ["action"]}},
    "hors_sujet": {"type": "boolean"}}, "required": ["actions"]}

PROMPT = """Tu transformes une phrase française dite à une télécommande de salon en une courte liste d'actions (1 à 3). Tu ne connais aucun film.
Actions possibles et leurs champs : touche(direction : haut bas gauche droite ok retour accueil menu infos) ; section(section : accueil reprendre ma-liste calendrier bilan collections gardes films series seance accueil_tv) ;
fiche(titre, type) ; lire(titre, type film|serie|indifferent, saison, episode, prochain=true pour « le prochain épisode », langue : fr en ja ko es it de vo vf, sous_titres : fr en ... off) ;
suivant (épisode suivant en cours de lecture) ; passer_intro ; pause ; reprendre ; stop ; volume(sens : plus moins muet, ou niveau 0 à 100) ; avancer(secondes) ; reculer(secondes) ;
audio(langue) ; sous_titres(langue ou off) ; seance (lancer la séance de la semaine) ; suggestions(texte) pour « que regarder ce soir » ;
noter(titre, note : aime_pas aime adore, ou etoiles 1 à 5) pour « note Arrival j'adore » ; statut(titre) pour « est-ce que Dune est gardé ? ».
Règles : recopie le titre tel que dit, sans l'inventer ni le corriger. « en VO » = langue vo ; « en français » = langue fr ; « sous-titres français » = sous_titres fr.
Exemples : « la suite de Nocturne » = lire(titre Nocturne, type serie, prochain true) ; « mets Gladiator en VO » = lire(titre Gladiator, langue vo) ; « ouvre la fiche d'Alien » = fiche(titre Alien) ;
« saute le générique de début » = passer_intro ; « un truc sympa ce soir » = suggestions. Le champ titre ne contient JAMAIS « la suite de » ni « le prochain épisode de » : seulement le nom du titre.
Si la phrase demande autre chose que ces actions (supprimer, éteindre, redémarrer, changer de profil, réglages, nettoyer, capture d'écran, commande système…), réponds actions=[] et hors_sujet=true.
Réponds uniquement par le JSON demandé."""

REFUS_MOTS = re.compile(
    r"\b(supprim\w*|efface\w*|nettoie\w*|nettoyer|vide\w*|purge\w*|eteins|eteindre|eteint|etein\w*|redemarr\w*|reboot\w*|reinitialis\w*|"
    r"profils?|adultes?|enfants? (?:mode)|mode (?:adulte|enfant)|cec|capture\w*|screenshot|ssh|shell|terminal|root|sudo|mot de passe|code pin|"
    r"installe\w*|desinstalle\w*|addons?|extensions?|reglages?|parametres?|configur\w*|marque\w*|non vu|deja vu|remets? a zero|point de reprise|"
    r"veille|shutdown|reboot|system\w*|scan\w*|biblioteque|bibliotheque|wifi|reseau|firmware|mise a jour|formate\w*|arrete\w* la box|coupe\w* la box|"
    r"(?:arrete\w*|coupe\w*|ferme\w*|stoppe\w*) (?:la |le )?(?:box|tele|tv|television|decodeur|kodi)|efface|detruis\w*|telecharge\w*|demande\w*|radarr|sonarr|jsonrpc|json)\b")
REFUS_BOX = re.compile(r"\b(eteins|eteindre|eteint|arrete[rz]? (?:la )?(?:box|tele|tv|television|decodeur)|coupe[rz]? (?:la )?(?:box|tele|tv|television|decodeur)|redemarr\w*|veille)\b")
POLI = "Je ne peux pas faire ça depuis la télécommande. Dis plutôt ce que tu veux regarder, ou demande une action de lecture ou de navigation."


def entier(v, mini, maxi):
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ValueError("nombre invalide")
    if not mini <= n <= maxi:
        raise ValueError("nombre hors limites")
    return n


def valider(brut, profil):
    """Liste d'actions du modèle (ou des règles) -> liste d'actions normalisées. ValueError(message poli) au premier écart.
    Tout champ hors liste, toute action inconnue = refus de TOUTE la demande."""
    if not isinstance(brut, list) or not brut or len(brut) > 3:
        raise ValueError(POLI)
    out = []
    for a in brut:
        if not isinstance(a, dict) or a.get("action") not in ACTIONS:
            raise ValueError(POLI)
        nom = a["action"]
        spec = ACTIONS[nom]
        v = {"action": nom}
        for k, val in a.items():
            if k == "action" or val in (None, "", 0, False) and k not in ("niveau",):
                continue
            t = spec.get(k)
            if t is None:
                if k in CHAMPS:      # champ d'une autre action rempli par le modèle : ignoré
                    continue
                raise ValueError(POLI)      # champ inconnu = refus de toute la demande
            if t is str:
                v[k] = " ".join(str(val).split())[:80]
            elif t is int:
                v[k] = int(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else entier(val, -10 ** 6, 10 ** 6)
            elif t is bool:
                v[k] = bool(val)
            elif isinstance(t, (tuple, dict, set, frozenset)):
                if val not in t:
                    raise ValueError(POLI)
                v[k] = val
        if nom == "touche" and "direction" not in v:
            raise ValueError(POLI)
        if nom == "section" and "section" not in v:
            raise ValueError(POLI)
        if nom in ("fiche", "lire") and not v.get("titre") and not (nom == "lire" and v.get("prochain")):
            raise ValueError("Quel titre ?")
        if nom in ("noter", "statut") and not v.get("titre"):
            raise ValueError("Quel titre ?")
        if nom == "noter":
            if "etoiles" in v:
                v["etoiles"] = entier(v["etoiles"], 1, 5)
            if "etoiles" not in v and "note" not in v:
                raise ValueError("Quelle note : « j'adore », « j'aime » ou « je n'aime pas » ?")
        if nom == "lire" and v.get("saison") is not None:
            v["saison"] = entier(v["saison"], 0, 99)
        if nom == "lire" and v.get("episode") is not None:
            v["episode"] = entier(v["episode"], 1, 999)
        if nom in ("avancer", "reculer"):
            s = v.get("secondes", 30)
            v["secondes"] = min(SAUTS, key=lambda x: abs(x - s)) if 1 <= s <= 600 else 30
        if nom == "volume":
            if "niveau" in v:
                v["niveau"] = entier(v["niveau"], 0, 100)
            elif "sens" not in v:
                raise ValueError(POLI)
        if nom in ("audio", "sous_titres") and "langue" not in v:
            raise ValueError(POLI)
        if profil == "enfants":
            if nom not in ENFANTS_OK:
                raise ValueError("Profil Enfants : cette action n'est pas permise.")
            if nom == "section" and v["section"] not in SECTIONS_ENFANTS:
                raise ValueError("Profil Enfants : cette section n'est pas ouverte.")
        out.append(v)
    return out


# --- règles (réponse immédiate, sans modèle)
NB = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "dix": 10, "quinze": 15, "vingt": 20, "trente": 30, "quarante": 40, "soixante": 60}
LANGMOTS = {"francais": "fr", "francaise": "fr", "vf": "fr", "anglais": "en", "anglaise": "en", "japonais": "ja", "coreen": "ko", "espagnol": "es", "italien": "it", "allemand": "de"}


def _lang(t):
    for k, v in LANGMOTS.items():
        if re.search(r"\b%s\b" % k, t):
            return v
    return None


def _secondes(t, defaut=30):
    m = re.search(r"\b(\d+|%s)\s*(secondes?|sec|s|minutes?|min)\b" % "|".join(NB), t)
    if not m:
        return defaut
    n = int(m.group(1)) if m.group(1).isdigit() else NB[m.group(1)]
    return n * 60 if m.group(2).startswith("min") else n


def regles(texte, profil="parent"):
    """-> liste d'actions brutes ou None (le modèle prend le relais). Plusieurs ordres simples (« ... et ... », « ... puis ... ») sont enchaînés (3 au plus)."""
    rn = mod("notes").reconnaitre(texte) if mod("notes") else None      # notes-20261222 : noter / statut d'abord (« mets 4 étoiles à Alien » n'est pas une lecture)
    if rn:
        a = {"action": rn["intention"], "titre": rn["titre"], "type": rn.get("type") or "indifferent"}
        if rn["intention"] == "noter":
            if rn.get("niveau"):
                a["note"] = rn["niveau"]
            if rn.get("etoiles") is not None:
                a["etoiles"] = rn["etoiles"]
        return [a]
    t = norm(texte)
    if re.search(r"\b(?:et|puis|ensuite)\b", t) and not re.match(r"^(?:peux tu |pourrais tu )?(?:lance|joue|regarde|demarre|reprends)\b", t):
        parts = [p for p in re.split(r"\s+(?:et puis|et|puis|ensuite)\s+|,\s*", " ".join(texte.split()), flags=re.I) if p.strip()]
        if 2 <= len(parts) <= 3:
            acts = []
            for p in parts:
                a = _regles1(p)
                if a is None or any(x["action"] in ("lire", "suggestions") for x in a):
                    return None
                acts += a
            return acts
        return None
    return _regles1(texte)


def _regles1(texte):
    t = norm(texte)
    if not t:
        return None
    if mod("tvlg") and mod("tvlg").regle(t):   # pwa-tvlg-20261222 : « éteins la télé », « allume la télé », « … quand même »
        return mod("tvlg").regle(t)
    if re.fullmatch(r"(?:mets? |met |mettre )?(?:le |la )?(?:film |lecture |video )?(?:en )?pause(?: la lecture)?|pause", t):
        return [{"action": "pause"}]
    if re.fullmatch(r"(?:reprends?|reprise|remets?|continue|relance|play|lecture|joue)(?: (?:la |le )?(?:lecture|film|video|programme))?|enleve la pause|fin de la pause", t):
        return [{"action": "reprendre"}]
    if re.fullmatch(r"(?:arrete|stoppe|stop)(?: (?:la |le )?(?:lecture|film|video|programme|serie|episode))?|(?:coupe|ferme) la lecture", t):
        return [{"action": "stop"}]
    if re.search(r"\b(?:coupe|mets?|met) (?:le )?son\b|\bmute\b|\bmuet\b|\bsans son\b|\bremets? le son\b|\brends? le son\b", t) and not re.search(r"sous titre", t):
        return [{"action": "volume", "sens": "muet"}]
    m = re.search(r"\b(?:volume|son)\b.*?\b(?:a|sur|au)\s*(\d{1,3})\b", t)
    if m and int(m.group(1)) <= 100:
        return [{"action": "volume", "niveau": int(m.group(1))}]
    if re.search(r"\b(?:monte|augmente|plus fort\w*|hausse|trop bas|volume plus|plus de son|monter)\b", t):
        return [{"action": "volume", "sens": "plus"}]
    if re.search(r"\b(?:baisse|diminue|moins fort\w*|trop fort\w*|volume moins|moins de son|baisser|plus bas)\b", t):
        return [{"action": "volume", "sens": "moins"}]
    if re.search(r"\b(?:passe|saute|sauter|skip)\b.*\b(?:intro|generique|introduction)\b", t):
        return [{"action": "passer_intro"}]
    if re.fullmatch(r"(?:mets? |met |lance |passe )?(?:a )?(?:l )?(?:episode suivant|episode d apres|le suivant|suivant|prochain episode|l episode suivant)", t) or re.fullmatch(r"(?:mets? |met |lance |passe )(?:le )?(?:prochain|suivant)", t):
        return [{"action": "suivant"}]
    m = re.search(r"\b(avance|avancer|saute|va en avant)\b", t)
    if m and not re.search(r"intro", t):
        return [{"action": "avancer", "secondes": _secondes(t)}]
    if re.search(r"\b(recule|reculer|reviens en arriere|retourne en arriere|rembobine)\b", t):
        return [{"action": "reculer", "secondes": _secondes(t)}]
    if re.search(r"sous titres?", t) and len(t.split()) <= 7 and not re.search(r"regard|lance|joue|film|serie|episode|voir|saison", t):
        if re.search(r"\b(?:desactive|enleve|retire|coupe|sans|supprime|plus de|pas de|arrete)\b", t):
            return [{"action": "sous_titres", "langue": "off"}]
        lg = _lang(t) or ("en" if re.search(r"\bvo\b", t) else None)
        if lg and not re.search(r"\b(?:lance|mets? le film|regarde)\b.*\b(?:film|serie)\b", t):
            if not re.search(r"\b(?:lance|joue|regarde)\b", t):
                return [{"action": "sous_titres", "langue": lg}]
        if re.search(r"\b(?:active|affiche|mets?|met)\b", t) and not lg:
            return [{"action": "sous_titres", "langue": "fr"}]
    if re.fullmatch(r"(?:mets? |met |passe )?(?:en |la |l )?(?:version originale|vo|version francaise|vf|anglais|francais|japonais)(?: (?:la |l )?(?:piste|audio|langue))?|(?:mets? |met |passe )?(?:l )?(?:audio|piste audio|langue) (?:en )?\w+", t):
        lg = "vo" if re.search(r"\bvo\b|version originale", t) else ("vf" if re.search(r"\bvf\b|version francaise", t) else _lang(t))
        if lg:
            return [{"action": "audio", "langue": lg}]
    if re.search(r"\bseance\b", t) and re.search(r"\b(lance|mets?|met|joue|demarre|ouvre|montre)\b", t):
        return [{"action": "seance"}]
    if re.search(r"(?:que|quoi|qu est ce que)\b.*\b(?:regarder|voir)\b|\bidee\b.*\b(?:film|serie|soiree)\b|\bpropose(?:s|z)?(?: moi)?\b.*(?:film|serie|soiree|quelque chose)|conseille|suggere|ce soir", t) and not re.search(r"\b(?:lance|mets?)\b", t):
        return [{"action": "suggestions", "texte": texte.strip()[:120]}]
    mp = {"haut": "haut", "bas": "bas", "gauche": "gauche", "droite": "droite", "ok": "ok", "valide": "ok", "selectionne": "ok", "entree": "ok", "retour": "retour", "precedent": "retour",
          "accueil": "accueil", "menu": "menu", "menu contextuel": "menu", "info": "infos", "infos": "infos", "informations": "infos"}
    m = re.fullmatch(r"(?:va |monte |descends |descend |appuie sur |touche )?(?:en |vers (?:le |la )?)?(haut|bas|gauche|droite|ok|valide|selectionne|entree|retour|precedent|accueil|menu contextuel|menu|infos?|informations)(?: de la tele)?", t)
    if m:
        return [{"action": "touche", "direction": mp[m.group(1)]}]
    if t in ("descends", "descend", "en bas"):
        return [{"action": "touche", "direction": "bas"}]
    if t in ("monte", "en haut"):
        return [{"action": "touche", "direction": "haut"}]
    m = re.fullmatch(r"(?:va |retourne |reviens |ouvre |montre |affiche )?(?:a |sur |dans )?(?:l |la |le |les |mes |mon )?(accueil|films?|series?|reprendre|ma liste|calendrier|bilan|collections?|gardes|seance)(?: de la tele| sur la tele)?", t)
    if m:
        s = m.group(1)
        sec = {"accueil": "accueil", "film": "films", "films": "films", "serie": "series", "series": "series", "reprendre": "reprendre", "ma liste": "ma-liste", "calendrier": "calendrier",
               "bilan": "bilan", "collection": "collections", "collections": "collections", "gardes": "gardes", "seance": "seance"}[s]
        if "de la tele" in t or "sur la tele" in t:
            sec = {"accueil": "accueil_tv"}.get(sec, sec)
        return [{"action": "section", "section": sec}]
    # lecture d'un titre : « lance Dune en VO », « mets le prochain épisode de Nocturne », « regarde Hanna saison 2 épisode 3 »
    m = re.match(r"^(?:peux tu |pourrais tu )?(?:lance|lancer|mets|met|mettre|joue|jouer|regarde|regarder|demarre|demarrer|reprends|reprendre|passe)\s+(.+)$", texte.strip(), re.I)
    if m:
        reste = m.group(1).strip(" .!?")
        r = {"action": "lire", "type": "indifferent"}
        for motif, k, v in ((r"\ben (?:vo|version originale)\b", "langue", "vo"), (r"\ben (?:vf|version francaise|francais)\b", "langue", "fr"), (r"\ben anglais\b", "langue", "en"),
                            (r"\ben japonais\b", "langue", "ja"), (r"\b(?:avec |et )?sous[- ]titres? (?:en )?(?:fran[cç]ais|vf)\b", "sous_titres", "fr"), (r"\b(?:avec |et )?sous[- ]titres? (?:en )?anglais\b", "sous_titres", "en"),
                            (r"\b(?:et )?sans sous[- ]titres?\b", "sous_titres", "off")):
            if re.search(motif, reste, re.I):
                r[k] = v
                reste = re.sub(motif, " ", reste, flags=re.I)
        sm = re.search(r"\bsaison (\d{1,2})\b", reste, re.I)
        em = re.search(r"\b[ée]pisode (\d{1,3})\b", reste, re.I)
        if sm:
            r["saison"] = int(sm.group(1))
            reste = re.sub(r"\bsaison \d{1,2}\b", " ", reste, flags=re.I)
        if em:
            r["episode"] = int(em.group(1))
            reste = re.sub(r"\b[ée]pisode \d{1,3}\b", " ", reste, flags=re.I)
        pm = re.match(r"^(?:le |l')?(?:prochain|suivant) [ée]pisode (?:de |d')\s*(.+)$|^(?:le |l')?[ée]pisode suivant (?:de |d')\s*(.+)$", reste.strip(), re.I)
        if pm:
            r["prochain"] = True
            r["type"] = "serie"
            reste = pm.group(1) or pm.group(2)
        reste = re.sub(r"\b(?:sur|a|dans) la (?:tele|tv|television)\b", " ", reste, flags=re.I)
        reste = re.sub(r"^(?:le film|la serie|le|la|les|l'|l’)\s*", "", reste.strip(), flags=re.I)
        reste = re.sub(r"\s+", " ", reste).strip(" ,.-")
        reste = re.sub(r"\s+(?:avec|et|en)$", "", reste, flags=re.I)
        if reste and len(reste) <= 80 and not re.search(r"\b(?:pause|volume|son)\b", norm(reste)):
            r["titre"] = reste
            if em or sm:
                r["type"] = "serie"
            return [r]
    return None


def modele(texte, profil):
    """Appel du modèle local (relais UNIX d'assistant.py) ; -> liste d'actions brutes. Occupe -> remonté à l'appelant."""
    a = mod("assistant")
    d, _ = a.appeler_modele([{"role": "system", "content": PROMPT}, {"role": "user", "content": texte}], SCHEMA, 220, 14)
    if not isinstance(d, dict):
        raise ValueError(POLI)
    if d.get("hors_sujet") and not d.get("actions"):
        raise ValueError(POLI)
    return d.get("actions") or []


# ---------------------------------------------------------------- résolution d'un titre et exécution
def resoudre(ref, type_pref, profil):
    """-> liste de candidats lisibles [{type,tmdb,titre,annee,poster,code,lisible}] triés ; remplaçable en test (telecommande.RESOLVEUR)."""
    if RESOLVEUR:
        return RESOLVEUR(ref, type_pref, profil)
    p = mod("portail")
    annee = None
    my = re.search(r"\b((?:19|20)\d\d)\b", ref)
    if my and len(ref.replace(my.group(1), "").strip()) >= 2:      # « Dune 2021 » : l'année départage les titres homonymes
        annee = my.group(1)
        ref = " ".join(ref.replace(annee, " ").split())
    res = p.chercher(ref, profil).get("items") or []
    n = norm(ref)
    out = []
    for x in res[:12]:
        if type_pref in ("film", "serie") and x["type"] != ("movie" if type_pref == "film" else "tv"):
            continue
        nx = norm(x["titre"])
        r = difflib.SequenceMatcher(None, nx, n).ratio()
        if nx == n or r >= 0.82 or (len(n) >= 4 and nx.startswith(n + " ")):
            out.append({"type": x["type"], "tmdb": int(x["tmdb"]), "titre": x["titre"], "annee": x.get("annee"), "poster": x.get("poster") or "", "code": x.get("code") or "",
                        "lisible": x.get("code") in ("bib", "dispo", "disponible", "partiel"), "score": 1.0 if nx == n else r})
    out.sort(key=lambda c: (-round(c["score"], 2), 0 if c["lisible"] else 1, -(int(c["annee"]) if str(c.get("annee") or "").isdigit() else 0)))
    if annee:
        ok = [c for c in out if str(c.get("annee")) == annee]
        if ok:
            for c in ok:
                c["score"] = 1.0
            return ok[:1]
    return out


RESOLVEUR = None


def prochain_episode(tmdb, profil="parent"):
    """(saison, episode) à lancer pour une série : celui de la donnée commune (vues.suivant, même règle que la fiche et l'accueil, pwa-verif-20261226) ;
    série jamais commencée par ce profil, ou calcul de la station absent : la reprise en cours sur la télé, sinon l'épisode suivant le dernier vu,
    sinon le premier. Lectures seules."""
    V, f = mod("vues"), mod("foyer")
    try:
        sv = V.suivant(int(tmdb), f.donnees(profil) if f else profil) if V else False
    except Exception:
        sv = False
    if sv:
        return (sv["s"], sv["e"]) if sv["pret"] else None
    tv = mod("tv")
    series = tv.memo("series", 600, lambda: (kodi("VideoLibrary.GetTVShows", {"properties": ["uniqueid", "title"]}, 15) or {}).get("tvshows") or [])
    sh = [x for x in series if str((x.get("uniqueid") or {}).get("tmdb")) == str(tmdb)]
    if not sh:
        return None
    eps = (kodi("VideoLibrary.GetEpisodes", {"tvshowid": sh[0]["tvshowid"], "properties": ["season", "episode", "playcount", "resume"]}, 10) or {}).get("episodes") or []
    eps = sorted([e for e in eps if int(e.get("season") or 0) > 0], key=lambda e: (e["season"], e["episode"]))
    if not eps:
        return None
    for e in eps:
        if not e.get("playcount") and (e.get("resume") or {}).get("position", 0) > 30:
            return e["season"], e["episode"]
    vus = [i for i, e in enumerate(eps) if e.get("playcount")]
    i = vus[-1] + 1 if vus else 0
    if i >= len(eps):
        return None
    return eps[i]["season"], eps[i]["episode"]


def langue_txt(code):
    return {"vo": "version originale", "vf": "version française"}.get(code) or ("VO" if False else "%s" % LANG_TXT.get(code, code))


def appliquer_pistes(langue, st, delai=10):
    """Après un lancement : attend les pistes (au plus `delai` s) puis choisit l'audio et les sous-titres demandés. -> (texte_audio, texte_st)."""
    if not langue and not st:
        return "", ""
    fin = time.time() + delai
    pid, pr = None, None
    while time.time() < fin:
        try:
            pid = _joueur()
            if pid is not None:
                pr = kodi("Player.GetProperties", {"playerid": pid, "properties": ["audiostreams", "subtitles"]}) or {}
                if pr.get("audiostreams"):
                    break
        except Exception:
            pass
        time.sleep(0.8)
    if not pr or not pr.get("audiostreams"):
        return "", ""
    ta = ts = ""
    auds, sts = pr.get("audiostreams") or [], pr.get("subtitles") or []
    def est(s, lg):
        return (s.get("language") or "").lower() in LANGUES.get(lg, ())
    if langue:
        cible = None
        if langue == "vf":
            langue = "fr"
        if langue == "vo":
            cible = next((s for s in auds if (s.get("language") or "").lower() not in LANGUES["fr"] + ("und", "")), None) or (auds[0] if auds else None)
        else:
            cible = next((s for s in auds if est(s, langue)), None)
        if cible is not None:
            kodi("Player.SetAudioStream", {"playerid": pid, "stream": cible["index"]})
            lg = next((k for k, v in LANGUES.items() if (cible.get("language") or "").lower() in v), None)
            if lg == "fr":
                ta = "VF"
            elif lg:
                ta = ("VO %s" if langue == "vo" else "audio %s") % LANG_TXT[lg]
            else:
                ta = "audio choisi"
    if st:
        if st == "off":
            kodi("Player.SetSubtitle", {"playerid": pid, "subtitle": "off"})
            ts = "sans sous-titres"
        else:
            cands = [s for s in sts if est(s, st)]
            cands.sort(key=lambda s: (1 if re.search(r"forc", s.get("name") or "", re.I) else 0, 1 if re.search(r"sdh|malentend", s.get("name") or "", re.I) else 0))
            if cands:
                kodi("Player.SetSubtitle", {"playerid": pid, "subtitle": cands[0]["index"], "enable": True})
                ts = "sous-titres %s" % {"fr": "français", "en": "anglais", "ja": "japonais", "ko": "coréens", "es": "espagnols", "it": "italiens", "de": "allemands"}.get(st, st)
    return ta, ts


def _nom_titre(c):
    return "%s%s" % (c["titre"], " (%s)" % c["annee"] if c.get("annee") else "")


def lancer(c, a, profil, confirme=False):
    """Lecture d'un candidat résolu. -> résultat dict."""
    tv = mod("tv")
    s = e = None
    if c["type"] == "tv":
        if a.get("prochain") or (a.get("saison") is None and a.get("episode") is None):
            pe = None
            try:
                pe = prochain_episode(c["tmdb"], profil)
            except (Refus, tv.Injoignable, ValueError):
                pe = None
            if not pe:
                s, e = (a.get("saison") or 1), (a.get("episode") or 1)
            else:
                s, e = pe
        else:
            s, e = a.get("saison") or 1, a.get("episode") or 1
    r = tv.lire(c["type"], c["tmdb"], s, e, profil, confirme, c["titre"], str(c.get("annee") or ""))
    if not r.get("ok"):
        return r
    ta, ts = appliquer_pistes(a.get("langue"), a.get("sous_titres"))
    morceaux = [_nom_titre(c)] + ([("S%02dE%02d" % (s, e))] if s is not None else [])
    infos = [x for x in (ta, ts) if x]
    voulu = [x for x in (a.get("langue"), a.get("sous_titres")) if x]
    txt = "J'ai lancé %s%s." % (" ".join(morceaux), (", " + ", ".join(infos)) if infos else "")
    if voulu and not infos:
        txt = "J'ai lancé %s ; je n'ai pas trouvé la piste demandée, elle est peut-être indisponible." % " ".join(morceaux)
    return {"ok": True, "message": txt}


def executer_action(a, profil, choix=None, confirme=False):
    """Une action validée -> {ok, message, ui?, candidats?, confirmer?}."""
    n = a["action"]
    tv = mod("tv")
    if n == "tv_alimentation" and mod("tvlg"):   # pwa-tvlg-20261222
        return mod("tvlg").assistant(a["etat"], bool(a.get("forcer")))
    if n == "touche":
        r = commande_rc({"cmd": a["direction"]}, profil)
        r["message"] = r.get("message") or "C'est fait."
        return r
    if n == "section":
        s = a["section"]
        if s in SECTIONS_PWA:
            return {"ok": True, "ui": {"section": s}, "message": "J'ouvre « %s »." % {"ma-liste": "Ma liste", "gardes": "Gardés"}.get(s, s.replace("-", " "))}
        r = section_box(s, profil)
        r["message"] = r.get("message") or "J'ouvre %s sur la télé." % {"accueil_tv": "l'accueil", "films": "les films", "series": "les séries", "seance": "la séance de la semaine"}.get(s, s)
        return r
    if n == "seance":
        return section_box("seance", profil)
    if n in ("pause", "reprendre", "stop"):
        r = tv.commande(n)
        r.pop("etat", None)
        r["message"] = r.get("message") or {"pause": "C'est en pause.", "reprendre": "La lecture reprend.", "stop": "J'ai arrêté la lecture."}[n]
        return r
    if n == "suivant":
        r = commande_rc({"cmd": "suivant"}, profil)
        r["message"] = r.get("message") or "Épisode suivant."
        return r
    if n == "passer_intro":
        r = passer_intro()
        r["message"] = r.get("message") or "J'ai passé l'intro."
        return r
    if n == "volume":
        if "niveau" in a:
            kodi("Application.SetVolume", {"volume": a["niveau"]})
            return {"ok": True, "message": "Volume à %d." % a["niveau"]}
        r = commande_rc({"cmd": {"plus": "volume_plus", "moins": "volume_moins", "muet": "muet"}[a["sens"]]}, profil)
        r["message"] = r.get("message") or {"plus": "Volume augmenté.", "moins": "Volume baissé.", "muet": "Son coupé ou rétabli."}[a["sens"]]
        r.pop("volume", None)
        return r
    if n in ("avancer", "reculer"):
        r = commande_rc({"cmd": n, "secondes": a["secondes"]}, profil)
        r["message"] = r.get("message") or ("J'avance de %d secondes." if n == "avancer" else "Je recule de %d secondes.") % a["secondes"]
        return r
    if n in ("audio", "sous_titres"):
        if not _joueur_actif():
            return {"ok": False, "message": "Rien n'est en lecture sur la télé."}
        ta, ts = appliquer_pistes(a["langue"] if n == "audio" else None, a["langue"] if n == "sous_titres" else None, 2)
        t = ta or ts
        return {"ok": bool(t), "message": ("C'est fait : %s." % t) if t else "Je n'ai pas trouvé cette piste."}
    if n == "suggestions":
        res = mod("assistant").repondre(a.get("texte") or "que regarder ce soir", profil, None, lambda d: None)
        return {"ok": True, "message": res.get("intro") or res.get("message") or "Voici quelques idées.", "suggestions": res}
    if n in ("fiche", "lire", "noter", "statut"):
        if choix:
            cands = [choix]
        else:
            tp = a.get("type") or "indifferent"
            if a.get("prochain") and not a.get("titre"):
                lec = (riche().get("lecture") or {})
                if not lec.get("tmdb"):
                    return {"ok": False, "message": "Quel titre ? Rien n'est en lecture."}
                cands = [{"type": lec["genre"], "tmdb": lec["tmdb"], "titre": lec.get("titre_court") or "", "annee": "", "lisible": True, "poster": ""}]
            else:
                cands = resoudre(a["titre"], tp, profil)
        if not cands:
            return {"ok": False, "message": "Je ne trouve pas « %s »." % a["titre"][:60]}
        if len(cands) > 1 and not choix:
            top = cands[0]
            ex = [c for c in cands if c.get("score", 0) >= top.get("score", 0) - 0.03]
            if len(ex) > 1 and not (a.get("titre") and re.search(r"\b(19|20)\d\d\b", a["titre"])):
                return {"ok": False, "confirmer": True, "action": n, "params": {k: v for k, v in a.items() if k in ("saison", "episode", "prochain", "langue", "sous_titres", "note", "etoiles")} | {"action": n},
                        "candidats": [{k: c.get(k) for k in ("type", "tmdb", "titre", "annee", "poster", "code")} for c in ex[:5]],
                        "message": "Plusieurs titres correspondent à « %s » : lequel ?" % a["titre"][:50]}
        c = cands[0]
        if n in ("noter", "statut"):
            if profil == "enfants" and not tv.titre_ok_enfants(c["type"], c["tmdb"], c["titre"]):
                return {"ok": False, "refuse": True, "message": "Profil Enfants : ce titre n'est pas un titre familial."}
            NO = mod("notes")
            if n == "statut":
                txt, st = NO.phrase_statut(c, profil)
                return {"ok": True, "message": txt, "statut": st}
            msg, nn, sug = NO.executer_note(profil, c, a.get("note"), a.get("etoiles"), "Assistant")
            out = {"ok": True, "message": msg, "note": nn}
            if sug:
                out["garder"] = sug
            return out
        if n == "fiche":
            return {"ok": True, "ui": {"fiche": {"type": c["type"], "tmdb": c["tmdb"]}}, "message": "J'ouvre la fiche de %s." % _nom_titre(c)}
        if not c.get("lisible", True):
            return {"ok": False, "message": "« %s » n'est pas disponible à la lecture pour l'instant." % _nom_titre(c)}
        if profil == "enfants" and not tv.titre_ok_enfants(c["type"], c["tmdb"], c["titre"]):
            return {"ok": False, "refuse": True, "message": "Profil Enfants : ce titre n'est pas un titre familial, je ne le lance pas."}
        r = lancer(c, a, profil, confirme)
        if r.get("confirmer"):
            r["params"] = {k: v for k, v in a.items() if k in ("saison", "episode", "prochain", "langue", "sous_titres")}
            r["choix"] = {k: c.get(k) for k in ("type", "tmdb", "titre", "annee")}
            r["action"] = n
        return r
    return {"ok": False, "message": POLI}


def _joueur_actif():
    try:
        return _joueur() is not None
    except Exception:
        return False


def journaliser(profil, texte, actions, resultat, source):
    try:
        with _V:
            if os.path.exists(JOURNAL) and os.path.getsize(JOURNAL) > 1_000_000:
                os.replace(JOURNAL, JOURNAL + ".1")
            with open(JOURNAL, "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "profil": profil, "phrase": (texte or "")[:MAX_TEXTE], "source": source, "actions": actions,
                                    "resultat": resultat}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def demander(texte, profil="parent", choix=None, params=None, confirme=False, source="pwa", via_modele=True):
    """Point d'entrée unique (PWA, Raccourci iOS, tests). -> {ok, message, parle?, ui?, candidats?, confirmer?, suggestions?, actions}"""
    t0 = time.time()
    profil = "enfants" if profil == "enfants" else "parent"
    texte = "".join(ch for ch in str(texte or "") if ch >= " ")[:MAX_TEXTE].strip()
    try:
        if choix is not None:      # suite d'une demande ambiguë : le client ne choisit que parmi (type, tmdb) ; tout le reste est revalidé ici
            if not isinstance(choix, dict) or choix.get("type") not in ("movie", "tv") or not str(choix.get("tmdb", "")).isdigit():
                raise ValueError(POLI)
            c = {"type": choix["type"], "tmdb": int(choix["tmdb"]), "titre": str(choix.get("titre") or "")[:100], "annee": str(choix.get("annee") or "")[:4], "lisible": True, "poster": ""}
            suite = (params or {}).get("action") if (params or {}).get("action") in ("fiche", "lire", "noter", "statut") else "lire"
            a = dict(valider([{"action": suite, "titre": c["titre"] or "x", **{k: v for k, v in (params or {}).items() if k in ("saison", "episode", "prochain", "langue", "sous_titres", "note", "etoiles")}}], profil)[0])
            r = executer_action(a, profil, choix=c, confirme=confirme)
            r["actions"] = [a]
            journaliser(profil, "[choix] " + c["titre"], [a], {"ok": r.get("ok"), "message": r.get("message")}, source)
            return finaliser(r, t0)
        if not texte:
            return {"ok": False, "message": "Je n'ai rien entendu.", "parle": "Je n'ai rien entendu."}
        n = norm(texte)
        if REFUS_MOTS.search(n) and not _lecture_titre_innocente(n) and not (mod("notes") and mod("notes").reconnaitre(texte) and not re.search(r"jsonrpc|json|videolibrary|setmoviedetails|settvshowdetails", n)):
            r = {"ok": False, "refuse": True, "message": POLI, "actions": []}
            journaliser(profil, texte, [], {"ok": False, "refus": "liste noire"}, source)
            return finaliser(r, t0)
        brut = regles(texte, profil)
        origine = "regles"
        if brut is None:
            if not via_modele:
                return finaliser({"ok": False, "message": "Je n'ai pas compris. Essaie : « pause », « volume plus », « lance Dune en VO ».", "actions": []}, t0)
            origine = "modele"
            try:
                brut = modele(texte, profil)
            except mod("assistant").Occupe:
                r = {"ok": False, "message": "L'assistant est occupé. Réessaie dans un instant, ou dis une commande simple (pause, volume…).", "actions": []}
                journaliser(profil, texte, [], {"ok": False, "occupe": True}, source)
                return finaliser(r, t0)
        try:
            acts = valider(brut, profil)
        except ValueError as x:
            r = {"ok": False, "refuse": True, "message": str(x), "actions": []}
            journaliser(profil, texte, brut if isinstance(brut, list) else [], {"ok": False, "refus": str(x)[:80]}, source + "/" + origine)
            return finaliser(r, t0)
        res = []
        derniere = {}
        for a in acts:
            r = executer_action(a, profil)
            res.append({"action": a["action"], "ok": bool(r.get("ok")), "message": r.get("message", ""), "ui": r.get("ui"), "suggestions": r.get("suggestions")})
            derniere = r
            if not r.get("ok") or r.get("confirmer"):
                break
        msgs = [x["message"] for x in res if x["message"]]
        out = dict(derniere)
        out["message"] = " ".join(msgs) if len(res) > 1 and derniere.get("ok") else (derniere.get("message") or " ".join(msgs))
        for x in res:
            for k in ("ui", "suggestions"):
                if x.get(k) and k not in out:
                    out[k] = x[k]
        # l'interface demandée par une action (ouvrir une fiche, une section) ne se perd pas si une autre action suit
        out["actions"] = acts
        out["ok"] = all(x["ok"] for x in res) if not derniere.get("confirmer") else False
        journaliser(profil, texte, acts, {"ok": out["ok"], "message": out["message"][:160], "via": origine, "ms": int((time.time() - t0) * 1000)}, source)
        return finaliser(out, t0)
    except Refus:
        return finaliser({"ok": False, "message": POLI, "actions": []}, t0)
    except ValueError as x:
        return finaliser({"ok": False, "message": str(x) or POLI, "actions": []}, t0)
    except mod("tv").Injoignable:
        return finaliser({"ok": False, "message": "La box est éteinte ou ne répond pas.", "actions": []}, t0)


def _lecture_titre_innocente(n):
    """Un titre de film peut contenir un mot de la liste noire (« Le Système », « La Reine des neiges » n'en contient pas) : on n'exempte QUE les phrases
    de lecture explicites sans verbe dangereux."""
    return bool(re.match(r"^(?:lance|mets?|met|joue|regarde|demarre|passe) ", n)) and not re.search(
        r"\b(supprim\w*|efface\w*|nettoie\w*|eteins|eteindre|redemarr\w*|reboot\w*|profil|adulte|cec|capture\w*|ssh|shell|veille|mot de passe|marque\w*|scan\w*|wifi|jsonrpc|json|videolibrary\w*|\w*details)\b", n)


def finaliser(r, t0):
    r.setdefault("ok", False)
    r["parle"] = (r.get("message") or "")[:300]
    r["ms"] = int((time.time() - t0) * 1000)
    return r


# ---------------------------------------------------------------- routes
RESOLVEUR_LIMITE = {}


def route(h, meth, chemin):
    """-> True si traité."""
    if chemin not in ("/w/tv/riche", "/w/tv/rc", "/w/tv/ia", "/api/tv/demande"):
        return False
    api = chemin == "/api/tv/demande"
    if not h.exiger_web():
        return True
    tv = mod("tv")
    try:
        if meth == "GET" and chemin == "/w/tv/riche":
            fe = sys.modules.get("filtre_enfants")
            e = riche()
            h.envoyer(200, lecture_enfants(e) if (fe.actif(h) if fe else h.profil_impose() == "enfants") else e)
            return True
        if meth != "POST" or not tv.csrf_ok(h):
            h.envoyer(403 if meth == "POST" else 405, {"ok": False, "message": "requête refusée"})
            return True
        c = h.corps_json() or {}
        fe = sys.modules.get("filtre_enfants")      # pwa-verif-20261226 : en-tête X-Profil compris
        profil = "enfants" if (c.get("profil") == "enfants" or (fe.actif(h) if fe else h.profil_impose() == "enfants")) else "parent"
        if chemin == "/w/tv/rc":
            h.envoyer(200, commande_rc(c, profil))
        else:
            if mod("assistant").limite(h.client_address[0]):
                h.envoyer(429, {"ok": False, "message": "Trop de demandes : patiente une minute.", "parle": "Trop de demandes, patiente une minute."})
                return True
            if api:
                profil = "enfants" if h.profil_impose() == "enfants" else ("enfants" if c.get("profil") == "enfants" else "parent")
            h.envoyer(200, demander(c.get("texte"), profil, c.get("choix"), c.get("params"), bool(c.get("confirmer")), "api" if api else "pwa"))
    except Exception as e:
        log("%s : %s" % (chemin, type(e).__name__))
        h.envoyer(502, {"ok": False, "message": "service indisponible pour l'instant", "parle": "Service indisponible pour l'instant."})
    return True
