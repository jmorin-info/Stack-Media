# -*- coding: utf-8 -*-
"""Service de plugin.video.stream.alldebrid.
 1. Filet de sécurité : si la lecture d'un fichier de la BIBLIOTHÈQUE échoue (disque absent, partage indisponible), relance la lecture en
    streaming AllDebrid (notification « Disque absent : lecture en streaming »), sans dialogue.
 2. Après un streaming d'un titre hors bibliothèque : propose « Ajouter à ma médiathèque » (Radarr/Sonarr via script.demande.media).
 3. Analyse UI/UX n° 16 (lot services-perf, 19/12) : avant une lecture à fort débit (fichier 2160p/4K/UHD, ou image 4K une fois
    démarrée), une seule notification par session Kodi si la route par défaut n'est pas wlan0 (box sur le CPL de secours). Même garde
    que le streaming (`lib.alerte_cpl`, propriété partagée de la fenêtre Home) : rien au repos, une lecture de /proc/net/route par lecture.
Aucune écriture dans la bibliothèque, aucune commande CEC, jamais de VideoLibrary.Clean."""
import json
import re
import threading
import time
import urllib.parse

import xbmc
import xbmcgui
import xbmcvfs

import secours
from lib import FENETRE, ID, NOM, PROP_ACTIF, PROP_EN_COURS, L, S, alerte_cpl, biblio_par_fichier, log, notifier

DEJA = {}            # chemin -> horodatage de la dernière interception (anti-boucle)
PROPOSES = set()     # titres déjà proposés à l'ajout pendant cette session
# Un remux 1080p (30-40 Mbit/s) passe le CPL (70 Mbit/s mesurés). Lot services-reglages (19/12, 1.2.2) : bornes « ni lettre ni chiffre »
# au lieu de \b, pour qui le tiret bas est une lettre (« Film_4K_HDR », « _UHD_ » n'étaient pas reconnus) ; « 4KDreams » reste exclu.
FORT_DEBIT = re.compile(r"(?i)(2160p|(?<![a-z0-9])(?:4k|uhd)(?![a-z0-9]))")


def chemin_de_l_echec(depuis):
    """Chemin du fichier dont l'ouverture vient d'échouer : journal Kodi (« CVideoPlayer::OpenInputStream - error opening [...] » écrite
    depuis le début de cette tentative de lecture) (aucun repli sur l'infolabel : trop risqué)."""
    try:
        f = xbmcvfs.File(xbmcvfs.translatePath("special://logpath/kodi.log"))
        try:
            n = f.size()
            f.seek(max(0, n - 80000), 0)
            texte = f.read()
        finally:
            f.close()
        for ligne in reversed(texte.splitlines()):
            m = re.search(r"error opening \[(.+)\]", ligne)   # V1-04 : gourmand (les noms contiennent des [..] : « [Bluray-480p] »)
            if not m:
                continue
            try:
                quand = time.mktime(time.strptime(ligne[:19], "%Y-%m-%d %H:%M:%S"))
            except ValueError:
                quand = 0
            if quand >= depuis - 2:
                return m.group(1), "journal"
            break
    except Exception as ex:
        log("lecture du journal : %s" % ex, xbmc.LOGWARNING)
    return "", ""


class Joueur(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.flux = None
        self.t = 0.0
        self.total = 0.0
        self.dernier_essai = 0.0
        self.av = False          # l'image a-t-elle démarré pour la lecture en cours ?
        self.debut = 0.0
        self.sec = None          # lecture en mode secours en cours : {type, dbid, pc0} (reprise et état vu écrits sur la fiche à l'arrêt)

    def onAVStarted(self):
        self.av = True
        self.flux = None
        if xbmc.getInfoLabel("VideoPlayer.VideoResolution") == "4K":      # n° 16 : nom de fichier muet, image 4K quand même
            alerte_cpl()
        raw = FENETRE.getProperty(PROP_ACTIF)
        try:
            fichier = self.getPlayingFile()
        except Exception:
            fichier = ""
        if raw and fichier.startswith(("http://", "https://")):
            try:
                d = json.loads(raw)
                if time.time() - d.get("t", 0) < 300:
                    self.flux = d
            except ValueError:
                pass
        FENETRE.clearProperty(PROP_ACTIF)
        self.t, self.total = 0.0, 0.0
        self.sec = None
        brut = FENETRE.getProperty(secours.PROP_LECTURE)
        if brut and fichier.startswith(("http://", "https://")):
            try:
                d = json.loads(brut)
                if time.time() - d.get("t", 0) < 300:
                    self.sec = d
            except ValueError:
                pass
        FENETRE.clearProperty(secours.PROP_LECTURE)

    def onPlayBackError(self):
        self.echec()

    def echec(self):
        if S("intercepter") == "false" or FENETRE.getProperty(PROP_EN_COURS):
            return
        chemin, source = chemin_de_l_echec(self.debut or time.time())
        log("échec de lecture ; fichier=%s (source %s)" % (chemin.split("/")[-1] if chemin else "inconnu", source or "-"))
        if not chemin or chemin.startswith(("http://", "https://", "plugin://")):
            return
        if time.time() - DEJA.get(chemin, 0) < 120:
            return
        info = biblio_par_fichier(chemin)
        if not info:
            log("ce fichier n'est pas dans la bibliothèque : pas d'interception")
            return
        DEJA[chemin] = time.time()
        for _ in range(6):      # ferme la boîte « Lecture impossible » de Kodi (elle peut apparaître après le rappel)
            xbmc.executebuiltin("Dialog.Close(okdialog,true)")
            xbmc.sleep(250)
        notifier(L(30100), 6000)
        xbmc.executebuiltin('PlayMedia("plugin://%s/?action=play_file&file=%s")' % (ID, urllib.parse.quote(chemin, safe="")))

    def _fin_secours(self, termine):
        sec, t, total = self.sec, self.t, self.total
        self.sec = None
        if not sec or total <= 0:
            return
        vu = termine or t >= 0.92 * total
        if not vu and t < secours.MIN_REPRISE:
            return
        # écrit APRÈS la sauvegarde propre de Kodi (qui a lieu à l'arrêt) : même résultat, le nôtre fait foi
        threading.Timer(3, lambda: secours.noter_etat(sec["type"], sec["dbid"], t, total, vu, sec.get("pc0", 0))).start()
        log("secours : %s enregistré sur la fiche (%d s sur %d)" % ("état vu" if vu else "point de reprise", t, total))

    def _fin(self, termine):
        self._fin_secours(termine)
        flux, t, total = self.flux, self.t, self.total
        self.flux = None
        if not flux or flux.get("dans_biblio") or S("proposer_ajout") == "false":
            return
        cle = "%s:%s" % (flux["type"], flux["tmdb"])
        if cle in PROPOSES or not (termine or t > 180):
            return
        PROPOSES.add(cle)
        threading.Thread(target=self._proposer, args=(flux,), daemon=True).start()

    def _proposer(self, flux):
        xbmc.sleep(2500)
        if self.isPlaying():
            return
        if xbmcgui.Dialog().yesno(NOM, L(30105) % flux.get("titre", "?"), autoclose=60000):
            xbmc.executebuiltin("RunScript(script.demande.media,type=%s,tmdb_id=%s,confirm=false)"
                                % ("movie" if flux["type"] == "movie" else "tv", flux["tmdb"]))

    def onPlayBackStarted(self):
        self.av, self.debut = False, time.time()
        try:
            fichier = self.getPlayingFile()
        except Exception:
            fichier = ""
        if FORT_DEBIT.search(urllib.parse.unquote(fichier)):           # n° 16 : avant que l'image démarre
            alerte_cpl()

    def onPlayBackStopped(self):
        # Kodi 21 : une ouverture qui échoue n'appelle PAS onPlayBackError ; elle enchaîne OnPlay puis OnStop sans jamais démarrer l'image
        # (et écrit « CVideoPlayer::OpenInputStream - error opening [...] » dans le journal).
        if not self.av and self.debut and time.time() - self.debut < 120:
            self.echec()
        self._fin(False)

    def onPlayBackEnded(self):
        self._fin(True)


SYNC = {"dernier": 0.0, "actif": False, "etat": 0.0}


def entretien_secours(joueur):
    """Mode secours : tient la propriété « secours.actif » du skin (test TCP mis en cache 45 s, dans un fil : jamais bloquant) et tire l'index de la
    station toutes les heures, PC allumé, jamais pendant une lecture. Aucune écriture hors du dossier de données de l'add-on."""
    if SYNC["actif"] or not secours.actif():
        return
    SYNC["actif"] = True

    def tache():
        try:
            if secours.pc_joignable() and time.time() - SYNC["dernier"] > 3500 and not joueur.isPlaying():
                SYNC["dernier"] = time.time()
                r = secours.synchroniser()
                if r == "erreur":
                    SYNC["dernier"] = time.time() - 3000      # nouvel essai dans ~10 min
        except Exception as ex:
            log("entretien secours : %s" % type(ex).__name__, xbmc.LOGWARNING)
        finally:
            SYNC["actif"] = False
    threading.Thread(target=tache, daemon=True).start()


def principal():
    mon = xbmc.Monitor()
    joueur = Joueur()
    log("service démarré")
    SYNC["dernier"] = time.time() - 3400          # première synchronisation ~1 min après le démarrage
    while not mon.waitForAbort(1 if joueur.sec else 3):
        if time.time() - SYNC["etat"] > 15:
            SYNC["etat"] = time.time()
            entretien_secours(joueur)
        if (joueur.flux or joueur.sec) and joueur.isPlayingVideo():
            try:
                joueur.t, joueur.total = joueur.getTime(), joueur.getTotalTime()
            except Exception:
                pass
    log("service arrêté")


principal()
