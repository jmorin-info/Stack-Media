# -*- coding: utf-8 -*-
"""service.reperes.saut : « Passer l'intro ▶ », « Passer le récap ▶ », « Épisode suivant ▶ » / « Film suivant ▶ » (agent box, 19/12/2026).

1.1.0 (uiux-20261219, lot reperes-boutons) : aligné sur le format final de l'API (page_demandes.md § 13, repères).
- Au Player.OnAVStart d'un ÉPISODE ou d'un FILM de la bibliothèque seulement (rien pour une bande-annonce, un clip de la séance,
  la musique, la TV) : repères pris dans le cache de la saison, sinon UNE requête /api/reperes (2 s au plus). Puis le cache de la
  saison est rempli (/api/reperes/saison, une fois toutes les 6 h) pour les épisodes suivants.
- Aucun travail dans la boucle de lecture : un fil dort jusqu'à la prochaine limite de fenêtre (0,5 à 30 s, réveillé par un saut,
  une pause ou une reprise), au lieu de lire le temps toutes les 0,5 s.
- Bouton non modal en bas à droite, focus sur le bouton, affiché 8 s puis fermé (la télécommande revient au lecteur) ; jamais
  par-dessus l'OSD, un dialogue ou l'interface (vidéo en fond) ; jamais en même temps qu'Up Next ; reproposé seulement si la
  position ressort puis rentre dans la fenêtre (saut en arrière).
- Générique de fin : /api/suite (profil=enfants en profil Enfants) 45 s avant ; épisode disponible = « Épisode suivant ▶ »,
  pas encore diffusé = notification « Prochain épisode le … », pas téléchargé = « Demander l'épisode ▶ » ; film : saga dans la
  médiathèque ou en streaming = « Film suivant ▶ », à demander = « Demander la suite ▶ », bientôt = notification, sinon
  « Suggestions ▶ » (jamais en profil Enfants). Scène après le générique probable : rien d'automatique, mention sous le titre.
- Menu contextuel / Info pendant le bouton : « Ce repère est faux » (POST /api/reperes/signaler), avancer de 85 s, annuler.
- Aucun saut sans appui (réglage « auto » faux par défaut, intro et récap seulement). Station injoignable : pas de bouton,
  une ligne d'information au journal, plus aucune requête pendant 5 min.

1.1.1 (corrections après relecture du lot) :
- Écran occupé (OSD, barre de recherche, dialogue, Up Next) pendant la fenêtre d'un repère pas encore proposé : le fil relit l'écran
  toutes les ECRAN_S (1 s) au lieu de dormir jusqu'à la limite suivante ; le bouton (intro, récap, épisode ou film suivant) apparaît
  donc moins de 1 s après la fermeture de l'OSD, tant qu'on est encore dans la fenêtre utile.
- Chemin inconnu de la station : une requête de plus avec tvdb + saison + épisode (ou tmdb du film), puis cet identifiant est gardé.
- Valeur inattendue de l'API : ignorée, au plus UNE ligne d'information au journal par lecture, le suivi continue.
- Profil Enfants sans configuration : adresse et jeton lus (lecture seule) dans « Mes demandes » du profil home (voir saut.config).

1.1.2 (finition après relecture) :
- En pause, rythme normal (10 s) même si l'écran est occupé pendant la fenêtre d'un repère (avant : un réveil par seconde).
- Repère déjà proposé puis Up Next, OSD ou dialogue : plus d'attente d'écran libre (rythme normal).
- Vidéo en fond derrière l'interface pendant une fenêtre utile : relecture lente (INTERFACE_S = 5 s) et seulement tant que la
  fenêtre n'est pas passée ; OSD, barre de recherche, dialogue, Up Next : 1 s (fermeture rapide attendue).
- Erreur de code dans une étape du suivi : UNE ligne WARNING (type et ligne), puis recul de 5 s doublé jusqu'à 60 s, sans arrêter
  Kodi ; « valeur inattendue de la station » est réservé aux valeurs ignorées par saut.py.
- Pendant les 8 s du bouton, les touches non gérées (volume, muet, avance, recul, élément suivant ou précédent, sous-titres…)
  ferment le bouton puis sont rejouées au lecteur : la télécommande garde leur effet normal.

1.3.0 (box-episodes-20261222, « passage à l'épisode suivant plus fluide », demande de jmorin) : voir resources/lib/suite.py.
- Lancement par le bouton « Lire » de la fiche (TMDb Helper) : TMDb Helper remplit la liste de lecture avec le reste de la saison
  d'après TMDb (adresses plugin://, épisodes absents compris), ce qui faisait taire Up Next (« Playlist integration disabled ») :
  ces éléments suivants sont retirés de la liste dès le début de l'épisode ; Up Next retrouve alors son mode bibliothèque, le même
  que depuis « Reprendre » ou la médiathèque (fenêtre « Épisode suivant », compte à rebours, épisode suivant mis en file : pas de
  retour au menu ; épisode marqué vu, reprise).
- Si Up Next ne peut pas reconnaître l'épisode (titre de série de TMDb différent de celui de la médiathèque), la suite calculée sur
  la médiathèque lui est donnée par son intégration officielle (« upnext_data ») ; « Lire » ou la fin du compte à rebours renvoie
  play_info au service, qui lance l'épisode (Player.Open, reprise s'il était entamé). Fenêtre au générique si un repère existe.
- Pas de suite (dernier épisode) : notification qui le dit (prochain le … si la station connaît la date).
- Fichier suivant lu à l'avance 2 min 30 avant la fin ; pistes audio et sous-titres choisis à la main reprises à l'épisode suivant.
- Le bouton « Épisode suivant ▶ » des repères n'est plus affiché pour les épisodes (Up Next le remplace) ; « Film suivant ▶ » inchangé.
- RunScript(service.reperes.saut,suivant) : saut manuel vers l'épisode suivant (touches et bouton ⏭ de l'OSD).
- Correctif : épisode sans repère, le suivi s'arrêtait sur TypeError à la ligne « repère : aucun » (1.2.1, 22/12).

1.4.0 (28/12/2026) : « Ton avis ? » juste après un film regardé jusqu'à la fin, voir resources/lib/note_fin.py (réglage « note_fin »).
Ordre : « Film suivant ▶ » pendant le générique ; la question seulement après l'arrêt, si aucune autre lecture n'est partie.

1.5.0 (30/12/2026, lot A « scène cachée », d'après Moonlight 4.4.0 de Skolven, GPL-2.0-or-later) : au générique d'un film, « Aller à la
scène ▶ » quand la station connaît l'heure de la scène avec assez de confiance (saut.scenes_sures) ; jamais automatique, même fenêtre et
mêmes touches que « Passer l'intro ». Sinon la mention seule (« scène après le générique » / « pas de scène »).
1.5.0 (30/12/2026, lot B, d'après Moonlight 4.4.0, stats.Recorder) : position rendue après une coupure de courant, voir resources/lib/coupure.py
(écriture toutes les 60 s dans addon_data pendant une lecture seulement ; rien au repos).

1.5.1 (31/12/2026, idée de Moonlight 4.10.2 de Skolven) : mémoire de « Ton avis ? » écrite pour de bon avant de remplacer l'ancienne ;
illisible, elle est mise de côté (.abime) au lieu d'être écrasée."""
import os
import sys
import threading
import time
import traceback

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))
import coupure as C        # noqa: E402
import note_fin as N       # noqa: E402
import saut as L          # noqa: E402
import suite as S         # noqa: E402

ADDON = xbmcaddon.Addon()
DOSSIER = os.path.dirname(os.path.abspath(__file__))
VISIBLE_S = 8.0
ECRAN_S = 1.0             # OSD, barre de recherche, dialogue, Up Next pendant une fenêtre utile : relecture toutes les secondes
INTERFACE_S = 5.0         # vidéo en fond derrière l'interface pendant une fenêtre utile : relecture lente
PAUSE_S = 10.0            # en pause : rythme normal (une reprise réveille le fil aussitôt)
RECUL_S, RECUL_MAX_S = 5.0, 60.0   # erreur de code dans une étape : 5, 10, 20, 40 puis 60 s
A_SELECT, A_LEFT, A_RIGHT, A_UP, A_DOWN = 7, 1, 2, 3, 4
A_PAUSE, A_PLAY, A_STOP, A_BACK, A_MENU, A_CTX, A_INFO, A_OSD, A_PLAYPAUSE = 12, 79, 13, 92, 10, 117, 11, 24, 229
PAS = {A_LEFT: "StepBack", A_RIGHT: "StepForward", A_UP: "ChapterOrBigStepForward", A_DOWN: "ChapterOrBigStepBack"}
# touches que le bouton ne gère pas : il se ferme et l'action est rejouée au lecteur (nom de l'action dans les keymaps de Kodi)
REJOUER = {14: "SkipNext", 15: "SkipPrevious", 18: "FullScreen", 19: "AspectRatio", 20: "StepForward", 21: "StepBack",
           22: "BigStepForward", 23: "BigStepBack", 25: "ShowSubtitles", 26: "NextSubtitle", 27: "CodecInfo",
           56: "AudioNextLanguage", 77: "FastForward", 78: "Rewind", 88: "VolumeUp", 89: "VolumeDown", 91: "Mute",
           97: "ChapterOrBigStepForward", 98: "ChapterOrBigStepBack"}
IGNORER = {0, 999} | set(range(100, 111))   # rien, noop, souris (le clic passe par onClick)
UPNEXT = ("script-upnext-upnext.xml", "script-upnext-upnext-simple.xml", "script-upnext-stillwatching.xml", "script-upnext-stillwatching-simple.xml")
GENRES = {"episode": "ep", "movie": "film"}


def log(m, niveau=xbmc.LOGINFO):
    xbmc.log("[service.reperes.saut] %s" % m, niveau)


def upnext_actif():
    return any(xbmc.getCondVisibility("Window.IsActive(%s)" % w) for w in UPNEXT)


def ecran():
    """-> 0 si la vidéo est en plein écran sans OSD ni dialogue (seul cas où le bouton peut prendre le focus), sinon le délai de
    relecture : ECRAN_S pour l'OSD, la barre de recherche ou un dialogue (vite refermés), INTERFACE_S pour la vidéo en fond."""
    if not xbmc.getCondVisibility("Window.IsActive(fullscreenvideo)"):
        return INTERFACE_S
    if xbmc.getCondVisibility("Window.IsActive(videoosd) | Window.IsActive(seekbar) | System.HasActiveModalDialog"):
        return ECRAN_S
    return 0


class Bouton(xbmcgui.WindowXMLDialog):
    """Même fenêtre que le bouton « Passer au film ▶ » de service.seance.cinema. OK = action ; Retour = fermer ;
    Menu contextuel / Info = « Ce repère est faux » ; OSD = fermer et ouvrir l'OSD ; flèches, pause, stop passés au lecteur."""
    moteur = None
    vu_le = 0.0

    def montrer(self):
        self.setProperty("Visible", "1")
        self.vu_le = time.time()
        try:
            self.setFocusId(10)
        except Exception:
            pass

    def cacher(self):
        self.setProperty("Visible", "")

    def visible(self):
        return self.getProperty("Visible") == "1"

    def onClick(self, cid):
        if cid == 10 and self.moteur:
            self.moteur.agir()

    def onAction(self, action):
        m, a = self.moteur, action.getId()
        if m is None:
            return
        if a in (A_BACK, A_MENU):
            m.fermer(); return
        # 1.1.2b : le dialogue ne consomme pas ces actions, Kodi les applique déjà au lecteur. Les renvoyer les doublait
        # (pause aussitôt annulée par PlayerControl(Play), volume de deux crans, avance doublée) : on ne renvoie plus rien.
        if a == A_STOP:
            m.fermer(); return
        if a in (A_PAUSE, A_PLAY, A_PLAYPAUSE):
            return
        if a == A_OSD:
            m.fermer(); xbmc.executebuiltin("ActivateWindow(videoosd)"); return
        if a in (A_CTX, A_INFO):
            m.menu_demande = True; m.reveil.set(); return
        if a == A_SELECT:
            m.agir(); return
        if a in PAS:
            xbmc.executebuiltin("Action(%s)" % PAS[a]); return
        if a in IGNORER:
            return
        m.fermer()                                       # touche non gérée : Kodi l'a déjà appliquée au lecteur, on ferme seulement


class PauseLongue:
    """Arrêt automatique après une pause prolongée (vague 22/12/2026, validé par jmorin) : au rappel onPlayBackPaused un SEUL minuteur est armé (aucune boucle) ;
    1 min avant l'échéance, notification discrète ; à l'échéance, si la lecture est toujours en pause et qu'aucune touche n'a été pressée pendant cette minute,
    Player.Stop (Kodi enregistre alors lui-même le point de reprise et l'état vu), retour à l'accueil. Reprise, arrêt, fin ou erreur : minuteurs annulés.
    Jamais pendant la séance (propriété SeanceCinema.Mode) ni sur un clip de /storage/seance-clips (sauf réglage de test pause_clips). Réglages : pause_stop, pause_min."""
    def __init__(self, joueur):
        self.j = joueur
        self.t = None
        self.lock = threading.Lock()

    def annuler(self):
        with self.lock:
            if self.t:
                self.t.cancel()
                self.t = None

    def _armer(self, delai, cible):
        with self.lock:
            if self.t:
                self.t.cancel()
            self.t = threading.Timer(delai, cible)
            self.t.daemon = True
            self.t.start()

    def _minutes(self):
        try:                                                      # essai : SetProperty(Reperes.PauseMin,1,home) prime sur le réglage (disparaît au redémarrage de Kodi)
            return max(1, int(xbmcgui.Window(10000).getProperty("Reperes.PauseMin") or ADDON.getSetting("pause_min") or 30))
        except ValueError:
            return 30

    def _exclu(self):
        if xbmcgui.Window(10000).getProperty("SeanceCinema.Mode"):
            return True
        try:
            f = self.j.getPlayingFile()
        except Exception:
            return True
        return f.startswith("/storage/seance-clips/") and (ADDON.getSetting("pause_clips") != "true" and not xbmcgui.Window(10000).getProperty("Reperes.PauseClips"))

    def en_pause(self):
        if ADDON.getSetting("pause_stop") == "false" or not self.j.isPlayingVideo() or self._exclu():
            return
        total = self._minutes() * 60
        self._armer(max(0, total - 60), self._avertir)

    def _avertir(self):
        try:
            if not xbmc.getCondVisibility("Player.Paused") or self._exclu():
                return
            xbmcgui.Dialog().notification("Pause prolongée", "Lecture arrêtée dans 1 min (pause prolongée)", xbmcgui.NOTIFICATION_INFO, 8000, False)
            log("pause prolongée : avertissement, arrêt dans 60 s sauf appui ou reprise")
            self._armer(60, self._arreter)
        except Exception as e:
            log("pause prolongée : %r" % (e,), xbmc.LOGWARNING)

    def _arreter(self):
        try:
            if not xbmc.getCondVisibility("Player.Paused") or self._exclu():
                return
            if xbmc.getCondVisibility("System.IdleTime(55)"):          # aucun appui pendant l'avertissement
                fichier = os.path.basename(self.j.getPlayingFile().split("?")[0])
                pos = self.j.getTime()
                self.j.note.fin("auto")                                # personne devant la télé : pas de question
                self.j.stop()                                          # Kodi enregistre le point de reprise et l'état vu à l'arrêt
                log("pause prolongée : lecture arrêtée à %.0f s (%s)" % (pos, fichier))
                time.sleep(2)
                xbmc.executebuiltin("ActivateWindow(home)")
            else:                                                      # une touche a été pressée : on repart pour un tour complet
                log("pause prolongée : appui détecté, arrêt annulé")
                self._armer(self._minutes() * 60, self._avertir)
        except Exception as e:
            log("pause prolongée : %r" % (e,), xbmc.LOGWARNING)


class Moteur(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.gen = 0
        self.reveil = threading.Event()
        self.pause = PauseLongue(self)
        self.suite = Suite(self)
        self.note = N.NoteFin(self, ADDON.getSetting)
        self.coupure_ev = threading.Event()
        chemin = xbmcvfs.translatePath(C.FICHIER)           # addon_data du profil Kodi : un fichier par profil
        try:
            profil = xbmc.getInfoLabel("System.ProfileName") or ""
        except Exception:
            profil = ""
        self.coupure = C.Releve(chemin, profil)
        self.reprise = C.Reprise(chemin, profil, journal=log)   # lu AVANT toute lecture : positions laissées par une coupure
        self.raz()

    def raz(self):
        self.actif = None        # type du repère affiché, ou None
        self.deja = set()        # repères déjà proposés tant que la position reste dans leur fenêtre
        self.rep = {}
        self.genre = ""
        self.fichier = ""
        self.item = {}
        self.ident = None
        self.repli = None
        self.anom0 = L.anomalies()
        self.anom_dite = False
        self.err_dite = False
        self.recul = 0.0
        self.cle = None
        self.enfants = False
        self.offre = None
        self.suite_faite = False
        self.note_faite = False
        self.saison_faite = False
        self.fenetre = None
        self.ferme_a = 0.0
        self.menu_demande = False

    # ------------------------------------------------------------ rappels de Kodi (aucun travail ici)
    def onPlayBackStarted(self):
        self.note.lecture()                                  # ferme aussitôt la question du film précédent

    def onAVStarted(self):
        self.note.image()
        self.pause.annuler()
        self.gen += 1
        self.reveil.set()
        self.suite.reveil.set()
        threading.Thread(target=self.suivre, args=(self.gen,), daemon=True).start()
        threading.Thread(target=self.suite.suivre, args=(self.gen,), daemon=True).start()
        threading.Thread(target=self.note.suivre, daemon=True).start()
        threading.Thread(target=self.suivre_coupure, args=(self.gen,), daemon=True).start()

    def suivre_coupure(self, gen):
        """Lot B : position écrite toutes les 60 s pendant un film ou un épisode de la médiathèque (rien au repos)."""
        try:
            time.sleep(0.5)
            if gen != self.gen or not self.isPlayingVideo() or xbmcgui.Window(10000).getProperty("SeanceCinema.Mode"):
                return
            fichier = self.getPlayingFile()
            self.reprise.oublier(fichier)                    # le même titre est relancé : Kodi gère sa reprise
            if not self.coupure.debut(fichier, L.lire_item(), self.getTotalTime()):
                return
            self.coupure_ev.clear()
            self.coupure.suivre(self, lambda: gen == self.gen, lambda s: self.coupure_ev.wait(s))
        except Exception as e:
            log("coupure : %s" % type(e).__name__, xbmc.LOGWARNING)

    def entretien_coupure(self):
        """Boucle du service (toutes les 5 s) : rien du tout sauf s'il reste une position à rendre (au plus 30 min après le démarrage)."""
        if self.reprise.en_attente():
            r = self.reprise.tenter(S.rpc, xbmc.getCondVisibility, os.path.exists,
                                    lambda t: xbmcgui.Dialog().notification("Reprise", t[:90], xbmcgui.NOTIFICATION_INFO, 6000, False))
            if r == "rendue":
                log("coupure : position rendue à Kodi")

    def _fin(self, cause):
        self.coupure.fin()
        self.coupure_ev.set()
        self.note.fin(cause)
        self.pause.annuler()
        self.gen += 1
        self.reveil.set()
        self.suite.reveil.set()
        self.fermer()

    def onPlayBackStopped(self):
        self._fin("arret")

    def onPlayBackEnded(self):
        self._fin("fin")

    def onPlayBackError(self):
        self._fin("erreur")

    def _reveiller(self, *a):
        self.reveil.set()
        self.suite.reveil.set()

    onPlayBackSeek = onPlayBackSeekChapter = onPlayBackSpeedChanged = _reveiller

    def onPlayBackPaused(self):
        self.reveil.set()
        self.suite.reveil.set()
        self.pause.en_pause()

    def onPlayBackResumed(self):
        self.pause.annuler()
        self.reveil.set()
        self.suite.reveil.set()

    # ------------------------------------------------------------ fil de suivi (un par lecture)
    def suivre(self, gen):
        try:
            time.sleep(0.3)                                  # laisser Kodi finir d'ouvrir le fichier
            if gen != self.gen or ADDON.getSetting("actif") == "false" or not self.isPlayingVideo():
                return
            fichier = self.getPlayingFile()
            if fichier.startswith("pvr://") or xbmcgui.Window(10000).getProperty("SeanceCinema.Mode"):
                return
            item = L.lire_item()
            genre = GENRES.get(item.get("type"))
            if not genre:                                    # bande-annonce, clip, fichier hors bibliothèque : rien
                self.suite.reperes_connus(gen, {})
                return
            ident = L.identifiants(item, fichier)
            repli = L.ident_bibliotheque(item)
            if not ident or gen != self.gen:
                self.suite.reperes_connus(gen, {})
                return
            self.fermer()
            self.raz()
            self.fichier, self.item, self.genre, self.ident = fichier, item, genre, ident
            self.repli = repli if repli != ident else None
            self.enfants = L.profil_enfants()
            self.cle = L.cle_saison(item) if genre == "ep" else None
            rep = L.depuis_cache(self.cle, item, fichier)
            if rep is None:
                d, self.ident = L.chercher_reperes(ident, self.repli)       # chemin inconnu : une requête de plus, au plus
                rep = L.propres(d.get("reperes"))
                if d:
                    L.ranger(self.cle, item.get("episode"), fichier, rep)
            if gen != self.gen:
                return
            self.rep = L.propres(rep)
            if genre == "ep":                                # 1.3.0 : générique d'épisode = fenêtre d'Up Next (Suite), pas de bouton ici
                self.suite.reperes_connus(gen, self.rep)
                self.rep.pop("generique_fin", None)
            self.signaler_anomalie()
            nom = os.path.basename(fichier.split("?")[0])
            if not self.rep:
                # 22/12 : cas sans repère journalisé en INFO (une ligne par lecture) : couverture réelle 2 %, il faut pouvoir la mesurer ;
                # repli à 1 appui : RunScript(service.reperes.saut,saut) = fin de chapitre ou +%d s (main.py)
                # 1.3.0 : « "%s" % self.cle » levait TypeError (la clé est un triplet) et arrêtait le suivi de tous les épisodes sans repère
                log("repère : aucun pour %s (%s) ; repli +%d s sur la touche « saut »" % (nom, "/".join(str(v) for v in self.cle) if self.cle else genre, L.repli_s()))
                if self.cle and not L.station_muette():
                    L.remplir_saison(self.cle)
                return
            log("repères %s pour %s" % (",".join(sorted(self.rep)), nom))
            mon = xbmc.Monitor()
            while gen == self.gen and not mon.abortRequested() and self.isPlayingVideo():
                try:
                    w = self.etape()
                    self.recul = 0.0
                except Exception as e:                       # erreur de code (les valeurs de la station sont filtrées par saut.py)
                    w = self.erreur(e)
                self.signaler_anomalie()
                if w is None:
                    continue
                self.reveil.wait(w)
                self.reveil.clear()
        except Exception as e:
            log("suivi : %r" % (e,), xbmc.LOGWARNING)
        finally:
            if gen == self.gen:
                self.fermer()

    def etape(self):
        """Un réveil du fil : -> secondes à dormir, ou None pour enchaîner tout de suite."""
        t, duree = self.getTime(), self.getTotalTime()
        if not self.suite_faite and "generique_fin" in self.rep and L.faut_preparer_suite(self.rep, t, duree):
            self.preparer_suite()
            return None
        relire = self.tick(t, duree)
        if self.fenetre is None and not self.saison_faite and self.cle and not L.repere_actif(self.rep, t, duree):
            self.saison_faite = True
            L.remplir_saison(self.cle)
            return None
        if self.fenetre is not None or self.menu_demande:
            return 0.5
        if xbmc.getCondVisibility("Player.Paused"):
            return PAUSE_S                                   # 1.1.2 : la pause passe avant l'attente d'écran libre
        w = L.attente(self.rep, t, duree, self._vitesse())
        if relire:                                           # écran occupé pendant une fenêtre utile : relu dans 1 s (OSD…) ou 5 s
            return min(relire, w)                            # (interface), jamais au-delà de la fin de la fenêtre
        return w

    def erreur(self, e):
        """Erreur de code dans une étape : UNE ligne WARNING par lecture (type et ligne, aucun contenu), puis recul 5 -> 60 s."""
        if not self.err_dite:
            self.err_dite = True
            ou = "?"
            try:
                f = traceback.extract_tb(e.__traceback__)[-1]
                ou = "%s:%d" % (os.path.basename(f.filename), f.lineno)
            except Exception:
                pass
            log("suivi : erreur interne %s (%s) ; nouvel essai dans %.0f s, Kodi n'est pas gêné" % (type(e).__name__, ou, RECUL_S),
                xbmc.LOGWARNING)
        self.recul = min(RECUL_MAX_S, self.recul * 2) if self.recul else RECUL_S
        return self.recul

    def signaler_anomalie(self):
        """Au plus une ligne au journal par lecture pour les valeurs inattendues de la station (jamais de contenu sensible)."""
        if not self.anom_dite and L.anomalies() != self.anom0:
            self.anom_dite = True
            log("valeur inattendue de la station ignorée ; suivi poursuivi")

    def _vitesse(self):
        try:
            return float(xbmc.getInfoLabel("Player.PlaySpeed") or 1)
        except ValueError:
            return 1.0

    def preparer_suite(self):
        self.suite_faite = True
        g = self.rep.get("generique_fin") or {}
        post, scene = bool(g.get("post_generique")), g.get("scene") if isinstance(g.get("scene"), str) else ""
        s, self.ident = L.chercher_suite(self.ident, self.repli, self.enfants)   # chemin inconnu : une requête de plus, au plus
        self.offre = L.offre_fin(self.genre, s, self.enfants, post, scene)
        x = s.get("suite") if isinstance(s.get("suite"), dict) else {}
        if self.genre == "ep" and x.get("etat") == "disponible" and isinstance(x.get("smb"), str) and isinstance(x.get("saison"), int):
            k = L.cle_saison(dict(self.item, season=x["saison"]))
            L.ranger(k, x.get("episode"), x["smb"], x.get("reperes"))     # repères de l'épisode suivant : aucune requête à son début

    def tick(self, t, duree):
        """Ouvre, garde ou ferme le bouton. -> 0 si rien n'attend, sinon le délai de relecture de l'écran (s) : un bouton ou une
        note PAS ENCORE proposé attend que l'écran se libère."""
        voulu = L.repere_actif(self.rep, t, duree)
        self.deja &= {voulu}                                 # sortie de fenêtre : le repère pourra être reproposé
        if voulu == "generique_fin":
            o = self.offre
            if o and o.get("action") == "note":
                if not self.note_faite:
                    occupe = ecran()
                    if occupe:
                        return occupe
                    self.note_faite = True
                    xbmcgui.Dialog().notification("À suivre", o["texte"], xbmcgui.NOTIFICATION_INFO, 6000, False)
                voulu = None
            elif not o:
                voulu = None
        bloque = 0
        if voulu and upnext_actif():
            bloque = ECRAN_S if self.fenetre is None and voulu not in self.deja else 0   # 1.1.2 : déjà proposé = rien à attendre
            voulu = None                                     # jamais deux fenêtres
        f = self.fenetre
        if f is not None:
            if self.menu_demande:
                self.menu_demande = False
                self.menu()
                return 0
            if voulu != self.actif:
                self.fermer()
            elif self.ferme_a and time.time() >= self.ferme_a:
                self.fermer()
            elif not self.ferme_a and time.time() - f.vu_le > VISIBLE_S:
                f.cacher()                                   # fondu de 0,6 s puis fermeture : la télécommande revient au lecteur
                self.ferme_a = time.time() + 0.7
            return 0
        self.menu_demande = False
        if voulu is None or voulu in self.deja:
            return bloque
        if voulu in ("intro", "recap") and ADDON.getSetting("auto") == "true":
            self.deja.add(voulu)
            self.actif = voulu
            log("saut automatique %s" % voulu)
            self.agir()
            return 0
        occupe = ecran()
        if occupe:
            return occupe                                    # OSD, barre de recherche, dialogue : 1 s ; interface : 5 s
        self.deja.add(voulu)
        self.actif = voulu
        self.afficher(voulu)
        return 0

    def afficher(self, type_):
        if type_ == "recap":
            libelle, detail = "Passer le récap ▶", "Récap"
        elif type_ == "intro":
            libelle, detail = "Passer l'intro ▶", "Intro"
        elif type_.startswith("scene:"):                     # lot A : scène après le générique, heure sûre
            libelle, detail = "Aller à la scène ▶", "Scène après le générique"
        else:
            libelle, detail = self.offre["libelle"], self.offre.get("detail") or ""
        self.fenetre = Bouton("saut-bouton.xml", DOSSIER, "default", "1080i")
        self.fenetre.moteur = self
        self.ferme_a = 0.0
        self.fenetre.setProperty("Bouton", libelle)
        self.fenetre.setProperty("Detail", detail)
        self.fenetre.show()
        self.fenetre.montrer()

    def fermer(self):
        f, self.fenetre, self.actif, self.ferme_a = self.fenetre, None, None, 0.0
        if f is not None:
            try:
                f.close()
            except Exception:
                pass

    # ------------------------------------------------------------ actions (sur appui seulement)
    def agir(self):
        type_, o = self.actif, self.offre
        self.fermer()
        if type_ in ("intro", "recap"):
            fin = L._f(self.rep.get(type_) or {}, "fin")
            if fin and fin > 0:
                log("saut %s vers %.0f s" % (type_, fin))
                self.seekTime(fin)
        elif type_ and type_.startswith("scene:"):
            cible = L.cible_scene(self.rep, type_, self.getTotalTime() if self.isPlayingVideo() else 0)
            if cible:
                log("saut vers la scène après le générique (%.0f s)" % cible)
                self.seekTime(cible)
        elif type_ == "generique_fin" and o:
            threading.Thread(target=self.agir_suite, args=(o,), daemon=True).start()   # réseau ou dialogue : hors du fil de la fenêtre

    def agir_suite(self, o):
        try:
            if o["action"] == "ouvrir":
                self.note.suite_lancee = True                # la suite est choisie : pas de question sur ce film
                L.ouvrir(o["item"], o.get("genre") or self.genre)
            elif o["action"] == "demander":
                ok, msg = L.demander(o["corps"], self.enfants)
                xbmcgui.Dialog().notification("Demande", msg[:120], xbmcgui.NOTIFICATION_INFO if ok else xbmcgui.NOTIFICATION_WARNING, 5000, False)
            elif o["action"] == "choisir":
                films = o["films"]
                noms = ["%s%s" % (f.get("titre") or "", " (%s)" % f["annee"] if f.get("annee") else "") for f in films]
                i = xbmcgui.Dialog().select("Suggestions", noms)
                if i >= 0:
                    self.note.suite_lancee = True
                    f = films[i]
                    L.ouvrir({"movieid": f["kodi"]} if isinstance(f.get("kodi"), int) else {"smb": f["smb"]}, "film")
        except Exception as e:
            log("suite : %r" % (e,), xbmc.LOGWARNING)

    def menu(self):
        type_ = self.actif
        self.fermer()
        if not type_ or type_.startswith("scene:"):         # la scène n'est pas un repère signalable : le bouton se ferme seulement
            return
        n = L.repli_s()
        i = xbmcgui.Dialog().select("Repère", ["Ce repère est faux", "Avancer de %d s" % n, "Annuler"])
        if i == 0:
            ok = L.signaler(self.ident, type_)
            xbmcgui.Dialog().notification("Repère", "Signalé, merci : il ne sera plus proposé" if ok else "Station injoignable",
                                          xbmcgui.NOTIFICATION_INFO, 3000, False)
            if ok:
                self.rep.pop(type_, None)
                if self.cle:
                    L.ranger(self.cle, self.item.get("episode"), self.fichier, self.rep)
        elif i == 1 and self.isPlayingVideo():
            self.seekTime(self.getTime() + n)


class Suite:
    """Épisode suivant d'un épisode de la médiathèque (1.3.0) : un fil par lecture, qui dort entre deux échéances (aucune boucle serrée).
    Étapes : identifier l'épisode, calculer la suite (suite.prochain), donner la suite à Up Next (ou son veto), reprendre les pistes
    choisies à la main, lire à l'avance le fichier suivant, et dire pourquoi il n'y a pas de suite le cas échéant."""
    def __init__(self, moteur):
        self.m = moteur
        self.reveil = threading.Event()
        self.rep_ev = threading.Event()
        self.rep_gen, self.rep = -1, {}

    def reperes_connus(self, gen, rep):
        self.rep_gen, self.rep = gen, dict(rep or {})
        self.rep_ev.set()

    def _rep(self, gen, delai=2.5):
        fin = time.time() + delai
        while self.rep_gen != gen and time.time() < fin and gen == self.m.gen:
            self.rep_ev.wait(0.25)
            self.rep_ev.clear()
        return self.rep if self.rep_gen == gen else {}

    def suivre(self, gen):
        try:
            time.sleep(0.4)
            m = self.m
            if gen != m.gen or ADDON.getSetting("suite") == "false" or not m.isPlayingVideo():
                return
            fichier = m.getPlayingFile()
            if fichier.startswith("pvr://") or xbmcgui.Window(10000).getProperty("SeanceCinema.Mode"):
                return
            item = L.lire_item()
            if not S.item_episode(item, fichier):
                return
            liste = S.liste_video()
            if liste["tmdbh_suivants"]:
                S.retirer_suivants(liste)
                log("liste de lecture TMDb Helper : %d élément(s) suivant(s) retiré(s) (lancement par la fiche)" % liste["tmdbh_suivants"],
                    xbmc.LOGWARNING)
            elif liste["suivants"]:
                log("suite : liste de lecture (%d élément(s) après celui-ci), Up Next la suit" % liste["suivants"])
                return
            cur, eps = S.episode_courant(item, fichier)
            if not cur:
                log("suite : épisode hors médiathèque (%s), rien" % os.path.basename(fichier.split("?")[0]))
                return
            etat, x = S.prochain(eps, cur)
            if etat == "ignorer" or gen != m.gen:
                return
            num = S.sxe(cur.get("season"), cur.get("episode"))
            if S.upnext_reconnait(cur):
                # Up Next en mode bibliothèque (le sien, maintenu) : rien à lui donner ; message seulement en fin de série
                log("suite de %s : Up Next (bibliothèque)%s" % (num, "" if etat == "ok" else ", aucune suite (%s)" % etat))
                if etat == "absent":
                    etat = "rien"                            # Up Next choisit lui-même par-dessus un trou : pas de message contraire
                suivant = S.details(x["episodeid"]) if etat == "ok" else None
                S.pistes_debut(cur, lambda: gen == m.gen)
                self.echeances(gen, cur, item, fichier, etat, x, suivant, None)
                return
            rep = self._rep(gen)
            duree = m.getTotalTime() if m.isPlayingVideo() else 0
            offset = S.offset_generique(rep, duree)
            suivant = S.details(x["episodeid"]) if etat == "ok" else None
            if etat == "ok" and not suivant:
                etat = "fin"
            if gen != m.gen:
                return
            S.envoyer_upnext(S.donnees_upnext(cur, suivant, offset))
            if suivant:
                log("suite de %s : %s (Up Next, données du service%s)" % (num, S.sxe(suivant.get("season"), suivant.get("episode")),
                                                      ", fenêtre au générique %d s" % offset if offset else ""))
            else:
                log("suite de %s : aucune (%s%s) ; Up Next sans proposition" % (num, etat, " " + S.sxe(x.get("season"), x.get("episode")) if etat == "absent" else ""))
            S.pistes_debut(cur, lambda: gen == m.gen)
            self.echeances(gen, cur, item, fichier, etat, x, suivant, offset)
        except Exception as e:
            log("suite : %r" % (e,), xbmc.LOGWARNING)

    def echeances(self, gen, cur, item, fichier, etat, x, suivant, offset):
        """Dort jusqu'à la lecture anticipée (suite présente) ou jusqu'à l'heure de la notification (pas de suite)."""
        m = self.m
        pre_fait, msg_fait = suivant is None, suivant is not None or etat == "rien"
        pist_fait = suivant is None                          # pistes notées juste avant la fenêtre d'Up Next (le mode bibliothèque ne nous appelle pas)
        while gen == m.gen and m.isPlayingVideo() and not (pre_fait and msg_fait and pist_fait):
            try:
                t, duree = m.getTime(), m.getTotalTime()
            except RuntimeError:
                return
            if duree <= 0:
                w = 2.0
            else:
                t_pre = duree - S.PRECHAUFFE_S
                t_msg = offset if offset else duree - S.delai_upnext(duree, S.reglage_upnext)
                t_pist = (offset if offset else duree - S.delai_upnext(duree, S.reglage_upnext)) - 2
                if not pist_fait and t >= t_pist:
                    pist_fait = True
                    S.noter_choix_avant_suite()
                if not pre_fait and t >= t_pre:
                    pre_fait = True
                    threading.Thread(target=S.prechauffer, args=(suivant.get("file") or "",), daemon=True).start()
                if not msg_fait and t >= t_msg:
                    if ecran() == 0:
                        msg_fait = True
                        s = {}
                        if etat == "fin" and not L.station_muette():
                            s, _ = L.chercher_suite(L.identifiants(item, fichier), L.ident_bibliotheque(item), L.profil_enfants())
                        texte = S.message_fin(etat, x if etat == "absent" else None, s)
                        log("suite : notification « %s »" % texte)
                        xbmcgui.Dialog().notification("Épisode suivant", texte, xbmcgui.NOTIFICATION_INFO, 8000, False)
                    else:
                        t_msg = t + 1.0
                cibles = [c - t for c, fait in ((t_pre, pre_fait), (t_msg, msg_fait), (t_pist, pist_fait)) if not fait]
                w = max(1.0, min([30.0] + [c for c in cibles if c > 0])) if cibles else 30.0
                if xbmc.getCondVisibility("Player.Paused"):
                    w = 10.0
            self.reveil.wait(w)
            self.reveil.clear()

    def lancer(self, episodeid):
        """play_info renvoyé par Up Next (bouton Lire ou fin du compte à rebours)."""
        try:
            if not isinstance(episodeid, int) or episodeid <= 0:
                return
            S.noter_choix_avant_suite()
            log("suite (Up Next) : épisode %d" % episodeid)
            S.rpc("Player.Open", {"item": {"episodeid": episodeid}, "options": {"resume": True}})
        except Exception as e:
            log("suite : lancement %r" % (e,), xbmc.LOGWARNING)


class Moniteur(xbmc.Monitor):
    """Reçoit le play_info d'Up Next (NotifyAll « upnextprovider.SIGNAL », message service.reperes.saut_play_action)."""
    def __init__(self, moteur):
        super().__init__()
        self.m = moteur

    def onNotification(self, sender, method, data):
        if not method.endswith("service.reperes.saut_play_action"):
            return
        d = S.decoder(data)
        threading.Thread(target=self.m.suite.lancer, args=(d.get("episodeid"),), daemon=True).start()


def main():
    m = Moteur()
    mon = Moniteur(m)
    log("service démarré (1.5.1)")
    while not mon.abortRequested():
        mon.waitForAbort(5)
        try:
            m.note.entretien()
        except Exception as e:
            log("note de fin : %s" % type(e).__name__, xbmc.LOGWARNING)
        try:
            m.entretien_coupure()
        except Exception as e:
            log("coupure : %s" % type(e).__name__, xbmc.LOGWARNING)
    m.gen += 1
    m.note.lecture()
    m.reveil.set()
    m.fermer()


if __name__ == "__main__":
    main()
