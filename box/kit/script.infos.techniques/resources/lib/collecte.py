# -*- coding: utf-8 -*-
"""Collecte des informations techniques de la lecture en cours. LECTURE SEULE : infolabels Kodi, JSON-RPC Player.GetProperties,
/sys et /proc de CoreELEC, `iw dev wlan0 link`, et (une fois par fichier) la fiche qualité de la station.
Aucune valeur n'est inventée : ce qui n'est pas lisible s'affiche « inconnu ». RACINE (variable INFOS_TECH_RACINE) sert aux essais hors Kodi."""
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request

import xbmc
import xbmcaddon
import xbmcvfs

import lumiere_sons

RACINE = os.environ.get("INFOS_TECH_RACINE", "")
NA = "inconnu"
GRIS = "[COLOR 80ededed]"
FIN = "[/COLOR]"


def lire(chemin, n=4000):
    """contenu texte d'un fichier système (sous RACINE), '' si illisible."""
    try:
        with open(RACINE + chemin, "r", errors="replace") as f:
            return f.read(n).strip()
    except Exception:
        return ""


def info(label):
    try:
        v = xbmc.getInfoLabel(label)
    except Exception:
        return ""
    return "" if v in (None, "Busy") else v


def booleen(expr):
    try:
        return bool(xbmc.getCondVisibility(expr))
    except Exception:
        return False


def ligne(nom, valeur):
    return "%s%s%s  %s" % (GRIS, nom, FIN, valeur if valeur not in (None, "") else NA)


def octets(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return NA
    for u in ("o", "Ko", "Mo", "Go", "To"):
        if n < 1024 or u == "To":
            return ("%.0f %s" % (n, u)) if u == "o" else ("%.1f %s" % (n, u)).replace(".", ",")
        n /= 1024.0


def mbit(octets_par_s):
    return ("%.1f Mbit/s" % (octets_par_s * 8 / 1e6)).replace(".", ",")


def secondes(txt):
    try:
        return float(txt)
    except (TypeError, ValueError):
        return 0.0


def jsonrpc(methode, params=None):
    try:
        r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}})))
        return r.get("result") or {}
    except Exception:
        return {}


# ---------------------------------------------------------------- fonctions pures (testables)
def provenance(chemin):
    """A = flux AllDebrid (lien débridé / add-on / http), H = fichier réel (disque, Trident, USB). D'après le chemin lu par Kodi."""
    c = (chemin or "").lower()
    if not c:
        return NA
    if c.startswith(("plugin://", "http://", "https://")) or "alldebrid" in c or "debrid" in c:
        return "A  (streaming AllDebrid)"
    return "H  (fichier sur disque)"


def chemin_court(dossier):
    d = urllib.parse.unquote(dossier or "")
    d = re.sub(r"^[a-z]+://([^/@]*@)?[^/]+/", "", d)           # smb://hote/… -> …
    d = d.rstrip("/")
    parts = [p for p in d.split("/") if p]
    return "/".join(parts[-3:]) if parts else NA


def dv_decrire(dv):
    """profil de la base qualité ('7-FEL', '7-MEL', '8', '5', '') -> (texte, couches)."""
    if not dv:
        return None
    if dv.startswith("7"):
        sous = "FEL (couche d'amélioration complète)" if dv.endswith("FEL") else "MEL (couche minimale)" if dv.endswith("MEL") else ""
        return ("profil 7 · " + sous).strip(" ·"), "BL + EL + RPU"
    if dv == "8":
        return "profil 8 (compatible HDR10)", "BL + RPU (pas de EL)"
    if dv == "5":
        return "profil 5 (IPT-PQ-C2)", "couche unique + RPU"
    return "profil " + dv, NA


def hdr_decrire(type_kodi, statut_hdmi):
    t = (type_kodi or "").lower()
    noms = {"dolbyvision": "Dolby Vision", "hdr10": "HDR10", "hdr10plus": "HDR10+", "hlg": "HLG", "": ""}
    base = noms.get(t, t.upper())
    return base or "SDR"


def atmos_dtsx(nom_piste, codec, nom_fichier):
    blob = ("%s %s %s" % (nom_piste, codec, nom_fichier)).lower()
    if "atmos" in blob:
        return "Dolby Atmos"
    if "dts:x" in blob or "dts-x" in blob or "dtsx" in blob or "dts x" in blob:
        return "DTS:X"
    return ""


CODECS_AUDIO = {"truehd": "Dolby TrueHD", "eac3": "Dolby Digital Plus", "ac3": "Dolby Digital", "dtshd_ma": "DTS-HD MA", "dtshd_hra": "DTS-HD HRA",
                "dca": "DTS", "dts": "DTS", "aac": "AAC", "flac": "FLAC", "pcm": "PCM", "opus": "Opus", "mp3": "MP3"}
CODECS_VIDEO = {"hevc": "HEVC (H.265)", "h265": "HEVC (H.265)", "h264": "H.264 (AVC)", "avc": "H.264 (AVC)", "av1": "AV1", "vp9": "VP9", "mpeg2video": "MPEG-2", "vc1": "VC-1"}
CANAUX = {"1": "1.0", "2": "2.0", "3": "2.1", "6": "5.1", "7": "6.1", "8": "7.1"}
IMAGE_SS = ("pgs", "hdmv_pgs_subtitle", "dvdsub", "dvd_subtitle", "vobsub", "dvb_subtitle", "xsub")


def definition(largeur, hauteur):
    try:
        w, h = int(largeur), int(hauteur)
    except (TypeError, ValueError):
        return NA
    nom = "4K UHD" if h >= 2000 or w >= 3600 else "Full HD" if h >= 1000 or w >= 1800 else "HD" if h >= 700 else "SD"
    return "%dx%d (%s)" % (w, h, nom)


def mode_hdmi(mode, vic, attr):
    m = re.match(r"(\d+)([ip])(\d+)hz", mode or "")
    if m:
        res = "%s%s  ·  %s Hz" % (m.group(1), m.group(2), m.group(3))
    else:
        res = mode or NA
    espace, prof = NA, NA
    a = [x.strip() for x in (attr or "").replace("\n", ",").split(",") if x.strip()]
    for x in a:
        if "bit" in x:
            prof = x.replace("bit", " bits")
        elif x in ("444", "422", "420", "rgb", "RGB"):
            espace = {"444": "YCbCr 4:4:4", "422": "YCbCr 4:2:2", "420": "YCbCr 4:2:0", "rgb": "RGB", "RGB": "RGB"}[x]
    return res, espace, prof


def lire_proc_net():
    """{interface: (octets_recus, instant)}"""
    out, t = {}, time.time()
    for l in lire("/proc/net/dev", 20000).splitlines()[2:]:
        if ":" in l:
            n, d = l.split(":", 1)
            c = d.split()
            if c:
                out[n.strip()] = (int(c[0]), t)
    return out


def lire_cpu():
    l = lire("/proc/stat", 400).splitlines()
    if not l:
        return None
    v = [int(x) for x in l[0].split()[1:8]]
    return sum(v), v[3] + (v[4] if len(v) > 4 else 0)


def wifi(lancer=None):
    """(signal dBm, débit négocié) via `iw dev wlan0 link` ; (None, None) si pas de Wi-Fi."""
    try:
        sortie = (lancer or (lambda: subprocess.run(["iw", "dev", "wlan0", "link"], capture_output=True, text=True, timeout=3).stdout))()
    except Exception:
        return None, None, None
    s = re.search(r"signal:\s*(-?\d+)", sortie or "")
    b = re.search(r"tx bitrate:\s*([\d.]+)\s*MBit/s", sortie or "")
    f = re.search(r"freq:\s*(\d+)", sortie or "")
    return (int(s.group(1)) if s else None, float(b.group(1)) if b else None, int(f.group(1)) if f else None)


def station():
    """(adresse, jeton) de la station : réglages de « Mes demandes », sinon de « Mes suggestions » ; ("", "") si absents. Jamais journalisé."""
    for ident in ("plugin.video.mes.demandes", "plugin.video.mes.suggestions"):
        try:
            a = xbmcaddon.Addon(ident)
        except RuntimeError:
            continue
        url, jeton = (a.getSetting("service_url") or "").strip().rstrip("/"), (a.getSetting("service_token") or "").strip()
        if url and jeton:
            return url, jeton
    return "", ""


def tmdb_en_lecture():
    """Identifiant TMDb du film en lecture (Kodi 19+ : VideoPlayer.UniqueID(tmdb), sinon Player.GetItem), '' si inconnu ou si ce n'est pas un film."""
    v = info("VideoPlayer.UniqueID(tmdb)")
    if not v:
        it = (jsonrpc("Player.GetItem", {"playerid": 1, "properties": ["uniqueid"]}).get("item") or {})
        if it.get("type") == "movie":
            v = str((it.get("uniqueid") or {}).get("tmdb") or "")
    return v if v.isdigit() and len(v) <= 9 else ""


class Collecteur:
    """Une instance par ouverture du panneau. passe() renvoie {carte: texte}."""

    def __init__(self, lancer_iw=None):
        self.lancer_iw = lancer_iw
        self.fichier = None
        self.statique = {}
        self.json_t = 0.0
        self.props = {}
        self.fiche = {"etat": "attente"}
        self.net0 = lire_proc_net()
        self.cpu0 = lire_cpu()
        self.reglages = self._reglages_audio()
        self.ls = lumiere_sons.LumiereSons(station)

    # -- une fois par fichier ------------------------------------------------
    def _reglages_audio(self):
        r = {}
        for cle in ("audiooutput.passthrough", "audiooutput.truehdpassthrough", "audiooutput.dtshdpassthrough", "audiooutput.eac3passthrough", "audiooutput.channels"):
            v = jsonrpc("Settings.GetSettingValue", {"setting": cle}).get("value")
            if v is not None:
                r[cle] = v
        return r

    def _nouveau_fichier(self, chemin):
        self.fichier = chemin
        nom = info("Player.Filename")
        taille = None
        try:
            taille = xbmcvfs.Stat(chemin).st_size()
        except Exception:
            pass
        self.statique = {"nom": nom, "taille": taille or None, "dossier": info("Player.Folderpath"), "chemin": chemin}
        self.fiche = {"etat": "attente"}
        self.props = {}
        self.json_t = 0.0
        threading.Thread(target=self._charger_fiche, args=(nom, taille), daemon=True).start()

    def _charger_fiche(self, nom, taille):
        """GET /api/qualite/fiche (jeton de « Mes demandes »), une seule fois par fichier, 4 s au plus."""
        try:
            url, jeton = station()
            if not (url and jeton):
                self.fiche = {"etat": "pas de réglage"}
                return
            q = urllib.parse.urlencode({"nom": nom, "taille": taille or 0})
            req = urllib.request.Request(url + "/api/qualite/fiche?" + q, headers={"Authorization": "Bearer " + jeton})
            with urllib.request.urlopen(req, timeout=4) as r:
                d = json.loads(r.read().decode("utf-8", "replace") or "{}")
            self.fiche = dict(d, etat="ok" if d.get("trouve") else "absente")
        except Exception:
            self.fiche = {"etat": "station injoignable"}

    # -- JSON-RPC, au plus toutes les 4 s ---------------------------------------
    def _proprietes(self):
        if time.time() - self.json_t < 4 and self.props:
            return
        self.json_t = time.time()
        p = jsonrpc("Player.GetProperties", {"playerid": 1, "properties": ["currentaudiostream", "audiostreams", "currentsubtitle", "subtitleenabled",
                                                                          "subtitles", "videostreams", "currentvideostream", "cachepercentage", "time", "totaltime"]})
        if p:
            self.props = p

    # -- cartes --------------------------------------------------------------
    def passe(self):
        chemin = info("Player.Filenameandpath")
        if chemin != self.fichier:
            self._nouveau_fichier(chemin)
        self._proprietes()
        return {"fichier": self.c_fichier(), "video": self.c_video(), "audio": self.c_audio(), "soustitres": self.c_soustitres(),
                "hdmi": self.c_hdmi(), "lecture": self.c_lecture(), "box": self.c_box(), **self.c_lumiere_sons()}

    def c_lumiere_sons(self):
        """Page « Lumière et sons » : vide tant que la station n'a rien calculé pour ce film, et jamais dans le profil Enfants."""
        try:
            nom = info("System.ProfileName").lower()
            f = self.fiche
            dv = (dv_decrire(f.get("dv")) or ("",))[0] if f.get("etat") == "ok" else ""
            r = self.ls.maj(tmdb_en_lecture(), "enfant" in nom or "kids" in nom, dv, secondes(info("Player.Time(secs)")))
        except Exception:
            r = {"lumiere": "", "sons": "", "dispo": ""}
        return {"lumiere": r["lumiere"], "sons": r["sons"], "lumiere_dispo": r["dispo"]}

    def c_fichier(self):
        s = self.statique
        nom = s.get("nom") or NA
        return "\n".join([ligne("Nom", nom if len(nom) < 90 else nom[:87] + "…"), ligne("Taille", octets(s["taille"]) if s.get("taille") else NA),
                          ligne("Provenance", provenance(s.get("chemin"))), ligne("Dossier", chemin_court(s.get("dossier")))])

    def c_video(self):
        l = []
        cv = (self.props.get("currentvideostream") or {})
        w = info("Player.Process(videowidth)") or cv.get("width")
        h = info("Player.Process(videoheight)") or cv.get("height")
        l.append(ligne("Définition", definition(w, h)))
        codec = (info("VideoPlayer.VideoCodec") or cv.get("codec") or "").lower()
        l.append(ligne("Codec", CODECS_VIDEO.get(codec, codec.upper())))
        dec = info("Player.Process(videodecoder)")
        pf = info("Player.Process(pixformat)")
        l.append(ligne("Décodage", " · ".join(x for x in (dec, pf) if x)))
        f = self.fiche
        taille, duree = self.statique.get("taille"), secondes(info("Player.Duration(secs)"))
        l.append(ligne("Débit moyen", mbit(taille / duree) if taille and duree > 60 else NA))
        fps = info("Player.Process(videofps)")
        l.append(ligne("Fréquence", ("%s images/s" % fps.replace(".", ",")) if fps else NA))
        hdr = hdr_decrire(info("VideoPlayer.HdrType"), lire("/sys/class/amhdmitx/amhdmitx0/hdmi_hdr_status", 80))
        l.append(ligne("HDR", hdr))
        d = dv_decrire(f.get("dv")) if f.get("etat") == "ok" else None
        if hdr == "Dolby Vision" or d:
            if d:
                l.append(ligne("Dolby Vision", d[0] + " (base qualité)"))
                l.append(ligne("Couches", d[1]))
            else:
                l.append(ligne("Dolby Vision", "non lu (absent de la base qualité)" if f.get("etat") == "absente" else "profil : base qualité " + f.get("etat", NA)))
        elif f.get("etat") == "ok" and f.get("hdr"):
            l.append(ligne("Base qualité", "%s · %s" % (f.get("hdr"), f.get("codec"))))
        return "\n".join(l)

    def c_audio(self):
        l = []
        ca = (self.props.get("currentaudiostream") or {})
        nom_piste = ca.get("name") or ""
        codec = (info("VideoPlayer.AudioCodec") or ca.get("codec") or "").lower()
        lang = (info("VideoPlayer.AudioLanguage") or ca.get("language") or "").upper()
        ch = info("VideoPlayer.AudioChannels") or str(ca.get("channels") or "")
        pistes = self.props.get("audiostreams") or []
        l.append(ligne("Piste", ("%s sur %d" % (ca.get("index", 0) + 1, len(pistes))) if pistes and "index" in ca else NA))
        l.append(ligne("Langue", lang))
        special = atmos_dtsx(nom_piste, codec, self.statique.get("nom", ""))
        l.append(ligne("Codec", (CODECS_AUDIO.get(codec, codec.upper()) + ((" · " + special) if special else "")) if codec else NA))
        l.append(ligne("Canaux", CANAUX.get(ch, ch) if ch else NA))
        pt = booleen("Player.Passthrough")
        l.append(ligne("Passthrough", "actif (flux envoyé tel quel)" if pt else "non (décodé par la box)"))
        if pt:
            sortie = "bitstream %s" % (CODECS_AUDIO.get(codec, codec.upper()) or NA)
        else:
            dec = info("Player.Process(audiodecoder)")
            sortie = "PCM %s canaux%s" % (ch or "?", " (décodeur %s)" % dec if dec else "")
        l.append(ligne("Vers la barre", sortie))
        return "\n".join(l)

    def c_soustitres(self):
        p = self.props
        l = []
        actifs = bool(p.get("subtitleenabled"))
        cs = p.get("currentsubtitle") or {}
        liste = p.get("subtitles") or []
        l.append(ligne("Affichage", "activé" if actifs else "désactivé"))
        l.append(ligne("Pistes", str(len(liste)) if liste else "aucune"))
        if actifs and cs:
            nom = cs.get("name") or ""
            lang = (cs.get("language") or "").upper()
            l.append(ligne("Piste", "%s sur %d" % (cs.get("index", 0) + 1, len(liste)) if liste else NA))
            l.append(ligne("Langue", lang))
            blob = (nom + " " + (info("VideoPlayer.SubtitlesName") or "")).lower()
            genre = "image (PGS / VobSub)" if any(k in blob for k in ("pgs", "vobsub", "dvd", "image")) else "texte (SRT / ASS)" if any(k in blob for k in ("srt", "subrip", "ass", "ssa", "text", "webvtt", "ext")) else NA
            l.append(ligne("Type", genre))
            l.append(ligne("Nom", nom if len(nom) < 60 else nom[:57] + "…"))
        return "\n".join(l)

    def c_hdmi(self):
        mode = lire("/sys/class/display/mode", 40)
        vic = lire("/sys/class/amhdmitx/amhdmitx0/disp_mode", 40)
        res, espace, prof = mode_hdmi(mode, vic, lire("/sys/class/amhdmitx/amhdmitx0/attr", 80))
        statut = lire("/sys/class/amhdmitx/amhdmitx0/hdmi_hdr_status", 80) or NA
        dv_on = lire("/sys/class/amdolby_vision/dv_video_on", 8)
        dv = "oui (%s)" % statut if statut.lower().startswith("dolby") else ("oui" if dv_on == "1" else "non")
        frac = lire("/sys/class/amhdmitx/amhdmitx0/frac_rate_policy", 8)
        if frac == "1" and " Hz" in res:      # fréquences fractionnaires : 23 -> 23,976 ; 29 -> 29,97 ; 59 -> 59,94
            res = re.sub(r"(\d+) Hz", lambda m: {"23": "23,976", "29": "29,97", "59": "59,94"}.get(m.group(1), m.group(1)) + " Hz", res)
        l = [ligne("Mode", res + (" (%s)" % vic if vic else "")), ligne("Espace couleur", espace), ligne("Profondeur", prof),
             ligne("HDR envoyé", statut), ligne("Dolby Vision actif", dv)]
        return "\n".join(l)

    def c_lecture(self):
        l = []
        vd = lire("/sys/class/vdec/vdec_status", 1500)
        perdues = re.search(r"drop count\s*:\s*(\d+)", vd)
        total = re.search(r"frame count\s*:\s*(\d+)", vd)
        l.append(ligne("Images perdues", ("%s sur %s" % (perdues.group(1), total.group(1))) if perdues and total else NA))
        cache = info("Player.CacheLevel") or str(self.props.get("cachepercentage") or "")
        l.append(ligne("Cache", cache + " %" if cache else NA))
        net = lire_proc_net()
        debit, iface = None, None
        for n, (o, t) in net.items():
            if n in self.net0 and n != "lo":
                o0, t0 = self.net0[n]
                if t > t0:
                    d = (o - o0) / (t - t0)
                    if debit is None or d > debit:
                        debit, iface = d, n
        self.net0 = net
        l.append(ligne("Débit réseau", ("%s (%s)" % (mbit(debit), iface)) if debit is not None else NA))
        sig, nego, freq = wifi(self.lancer_iw)
        if sig is not None:
            l.append(ligne("Wi-Fi signal", "%d dBm%s" % (sig, "  · " + ("excellent" if sig > -55 else "bon" if sig > -67 else "juste" if sig > -75 else "faible") )))
            l.append(ligne("Wi-Fi négocié", ("%d Mbit/s · %s GHz" % (nego, "5" if freq and freq > 4000 else "2,4")) if nego else NA))
        else:
            l.append(ligne("Réseau", "filaire ou Wi-Fi illisible"))
        return "\n".join(l)

    def c_box(self):
        t = lire("/sys/class/thermal/thermal_zone0/temp", 12)
        temp = ("%.0f °C" % (int(t) / 1000.0)) if t.lstrip("-").isdigit() else NA
        cpu = lire_cpu()
        charge = NA
        if cpu and self.cpu0 and cpu[0] > self.cpu0[0]:
            charge = "%.0f %%" % (100.0 * (1 - (cpu[1] - self.cpu0[1]) / float(cpu[0] - self.cpu0[0])))
        self.cpu0 = cpu
        mem = dict(re.findall(r"(\w+):\s+(\d+) kB", lire("/proc/meminfo", 1500)))
        try:
            tot, dispo = int(mem["MemTotal"]) * 1024, int(mem["MemAvailable"]) * 1024
            m = "%s utilisés sur %s" % (octets(tot - dispo), octets(tot))
        except (KeyError, ValueError):
            m = NA
        ce = re.search(r'^VERSION="?([^"\n]+)', lire("/etc/os-release", 600), re.M)
        ver = "CoreELEC %s  ·  Kodi %s" % (ce.group(1).split("_")[0] if ce else NA, info("System.BuildVersion").split(" ")[0] or NA)
        return "\n".join(["%s     %s" % (ligne("Température SoC", temp), ligne("Charge CPU", charge)), ligne("Mémoire", m), ver])
