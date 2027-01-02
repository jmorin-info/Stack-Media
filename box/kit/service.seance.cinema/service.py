# -*- coding: utf-8 -*-
"""service.seance.cinema : « Séance de la semaine » avant un film, comme au cinéma (Kodi 21, CoreELEC, AM6B+).

Quand jmorin lance un FILM de la bibliothèque (pas un épisode, pas une reprise, pas une bande-annonce, pas un flux plugin/http, pas le profil
Enfants) et que la séance de la semaine n'a pas encore été vue : le film est remplacé, dès son ouverture (onPlayBackStarted, avant
l'image), par la liste [ouverture] + bandes-annonces + [intro son] + film. Une seule fois par semaine (état par profil).
Option « intro à chaque film » : [intro] + film, même hors séance.

Commandes pendant la séance (rien à apprendre, rien d'installé dans les touches de Kodi) :
  Suivant, ou toute avance rapide / saut en avant (flèche droite, haut)  -> élément suivant (bande-annonce, puis intro, puis film)
  Stop, ou Retour (sortie du plein écran)                               -> toute la séance est passée : le film démarre aussitôt
  Pause sur une bande-annonce                                           -> menu : Reprendre / + Ma liste / Me prévenir / Passer au film
Garde-fous : la décision n'utilise que le manifeste en cache (aucun appel HTTP) ; test TCP 445 de la station (0,8 s) et présence des
fichiers ; au-delà de 2 s ou à la moindre erreur, le film continue sans séance. En cas d'échec après remplacement, le film est relancé depuis
le début (il n'avait pas de point de reprise). Le film est rejoué comme élément de bibliothèque (movieid) : Dolby Vision, changement de
fréquence, Language Preference Manager, reprise et « vu » se comportent comme pour une lecture normale."""
import os
import sys
import threading
import time

import xbmc
import xbmcgui
import xbmcvfs

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))
import seance_commun as C          # noqa: E402
import seance_liste as S          # noqa: E402

BUDGET = 2.0                # s : délai maximal de décision avant de laisser le film tranquille
FENETRE_HOME = xbmcgui.Window(10000)


DOSSIER = os.path.dirname(os.path.abspath(__file__))
# actions Kodi (xbmcgui.ACTION_*)
A_SELECT, A_RIGHT, A_NEXT, A_STEPF, A_BIGF, A_FWD = 7, 2, 14, 20, 22, 77
A_PAUSE, A_PLAY, A_STOP, A_BACK, A_MENU, A_CTX, A_INFO, A_OSD = 12, 79, 13, 92, 10, 117, 11, 24


class Bouton(xbmcgui.WindowXMLDialog):
    """« Passer au film ▶ » (agent box 19/12, demande de jmorin) : superposé à la séance, jamais sur le film. OK = film tout de suite ;
    Suivant / droite / avance = clip suivant ; Retour = film ; Stop = arrêt (le service lance le film) ; Pause = pause ;
    Menu contextuel ou Info sur une bande-annonce = + Ma liste / Me prévenir. Visible 5 s au début de chaque clip, puis fondu ;
    réapparaît au moindre appui (le premier appui sur OK quand il est caché ne fait que l'afficher)."""

    moteur = None          # posé après la création (les fenêtres XML de Kodi prennent leurs arguments dans __new__)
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
            self.moteur.passer_au_film()

    def onAction(self, action):
        m, a = self.moteur, action.getId()
        if m is None:
            return
        etait = self.visible()
        if a in (A_RIGHT, A_NEXT, A_STEPF, A_BIGF, A_FWD):
            m.playnext(); self.montrer(); return
        if a in (A_BACK, A_MENU):
            m.passer_au_film(); return
        if a == A_STOP:
            m.stop(); return
        if a in (A_PAUSE, A_PLAY):
            m.pause(); self.montrer(); return
        if a in (A_CTX, A_INFO, A_OSD):
            m.menu_demande = True; self.montrer(); return
        if a == A_SELECT:
            if etait:
                m.passer_au_film()
            else:
                self.montrer()
            return
        self.montrer()


class Moteur(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.etat = None             # None | "seance" (avant un film) | "libre" (séance rejouée à la demande)
        self.film = None
        self.n_avant = 0
        self.desc = []
        self.ignorer_jusqua = 0.0    # pendant un remplacement : on ignore les rappels d'arrêt/de démarrage parasites
        self.debut_element = 0.0
        self.menu_demande = False
        self.film_atteint = False
        self.verif = 0.0
        self.a_reprendre = None      # (fichier, position, date) : reprise à vérifier une fois le film atteint

    # ------------------------------------------------------------ rappels de Kodi
    def onPlayBackStarted(self):
        try:
            if self.etat:
                return self.suivre()
            mode = FENETRE_HOME.getProperty(C.PROP + "Mode")
            if mode == "film" and time.time() - float(FENETRE_HOME.getProperty(C.PROP + "Pose") or 0) > 90:
                FENETRE_HOME.clearProperty(C.PROP + "Mode")      # séance annoncée mais jamais partie (coupure) : ne pas l'appliquer à une autre lecture
                mode = ""
            if mode == "film":                        # séance construite AU DÉPART du film (action=film) : le film n'a pas commencé
                import json
                FENETRE_HOME.clearProperty(C.PROP + "Mode")
                self.etat, self.film_atteint = "seance", False
                self.film = json.loads(FENETRE_HOME.getProperty(C.PROP + "Film") or "null")
                self.desc = json.loads(FENETRE_HOME.getProperty(C.PROP + "Desc") or "[]")
                self.n_avant = int(FENETRE_HOME.getProperty(C.PROP + "N") or 0)
                self.debut_element = time.time()
                self.ignorer_jusqua = time.time() + 4
                return
            if mode == "libre":                       # séance lancée à la demande par le plugin
                FENETRE_HOME.clearProperty(C.PROP + "Mode")
                self.etat, self.film, self.film_atteint = "libre", None, False
                self.n_avant = int(FENETRE_HOME.getProperty(C.PROP + "N") or 0)
                self.debut_element = time.time()
                return
            if time.time() < self.ignorer_jusqua:
                return
            self.intercepter()
        except Exception as e:
            C.log("onPlayBackStarted : %s" % e, xbmc.LOGWARNING)

    def onPlayBackSeek(self, temps, decalage):
        if self.etat and decalage > 0 and self.position() < self.n_avant and time.time() - self.debut_element > 1.0:
            C.log("avance pendant la séance : élément suivant")
            self.playnext()

    def onPlayBackSeekChapter(self, chapitre):
        if self.etat and self.position() < self.n_avant:
            self.playnext()

    def onPlayBackPaused(self):
        if self.etat and self.position() < self.n_avant:
            self.menu_demande = True

    def onPlayBackStopped(self):
        self.a_verifier()

    def onPlayBackEnded(self):
        self.a_verifier()

    def onPlayBackError(self):
        self.a_verifier()

    def a_verifier(self):
        """Kodi peut signaler une fin entre deux éléments d'une liste : la décision est prise 1,5 s plus tard dans la boucle,
        seulement si plus rien ne joue (Stop pendant la séance, liste interrompue, fichier injouable)."""
        if self.etat and time.time() >= self.ignorer_jusqua:
            self.verif = time.time() + 1.5

    # ------------------------------------------------------------ logique
    def position(self):
        try:
            return xbmc.PlayList(xbmc.PLAYLIST_VIDEO).getposition()
        except Exception:
            return -1

    def fin(self):
        self.fermer_bouton()
        self.etat, self.film, self.n_avant, self.desc, self.menu_demande = None, None, 0, [], False

    # ------------------------------------------------------------ bouton « Passer au film »
    def libelle_clip(self, i):
        d = self.desc[i] if 0 <= i < len(self.desc) else {}
        g = d.get("genre")
        nb = sum(1 for x in self.desc if x.get("genre") == "bande")
        if g == "bande":
            k = sum(1 for x in self.desc[:i + 1] if x.get("genre") == "bande")
            return "Bande-annonce %d/%d \u00b7 %s" % (k, nb, ((d.get("x") or {}).get("titre") or ""))
        if g == "intro":
            return "Intro son" + (" \u00b7 Dolby Atmos" if "atmos" in (d.get("clip") or "") else " \u00b7 DTS:X" if "dtsx" in (d.get("clip") or "") else "")
        return "Prochainement"

    def montrer_bouton(self):
        if self.etat != "seance" or not self.film or self.position() >= self.n_avant:
            return
        try:
            if getattr(self, "bouton", None) is None:
                self.bouton = Bouton("seance-bouton.xml", DOSSIER, "default", "1080i")
                self.bouton.moteur = self
                self.bouton.show()
            titre = (self.film or {}).get("titre") or ""
            self.bouton.setProperty("Bouton", "Passer \u00e0 l'\u00e9pisode \u25b6" if (self.film or {}).get("episodeid") else "Passer au film \u25b6")
            self.bouton.setProperty("Detail", self.libelle_clip(self.position()) + ("  \u2192  " + titre if titre else ""))
            self.bouton.montrer()
        except Exception as e:
            C.log("bouton : %s" % e, xbmc.LOGWARNING)

    def fermer_bouton(self):
        b = getattr(self, "bouton", None)
        self.bouton = None
        if b is not None:
            try:
                b.close()
            except Exception:
                pass

    def suivre(self):
        """Un élément de NOTRE liste démarre."""
        self.debut_element = time.time()
        if self.etat == "seance" and self.position() < self.n_avant:
            self.montrer_bouton()
        else:
            self.fermer_bouton()
        if self.position() >= self.n_avant and self.etat == "seance":
            C.log("film atteint : fin de la séance")
            self.film_atteint = True
            if (self.film or {}).get("reprise"):
                self.a_reprendre = (self.film["file"], self.film["reprise"], time.time())
            self.fin()
        elif self.etat == "libre" and self.position() >= self.n_avant:
            self.fin()

    def intercepter(self):
        t0 = time.time()
        if not C.reglage_bool("interception", True) or C.profil_enfants():
            C.log("pas de séance : interception coupée ou profil Enfants")
            return
        pid, joueurs = None, []
        while pid is None and time.time() - t0 < 1.5:  # agent box 19/12 : au rappel onPlayBackStarted, le lecteur n'est souvent pas encore listé
            joueurs = C.rpc("Player.GetActivePlayers") or []
            pid = next((p["playerid"] for p in joueurs if p.get("type") == "video"), None)
            if pid is None:
                xbmc.sleep(100)
        if pid is None:
            C.log("pas de séance : aucun lecteur vidéo actif au démarrage (%s)" % joueurs)
            return
        it = (C.rpc("Player.GetItem", {"playerid": pid, "properties": ["file", "resume", "title", "playcount"]}) or {}).get("item") or {}
        if it.get("type") != "movie" or not it.get("id") or int(it["id"]) <= 0:
            C.log("pas de séance : élément %s/%s non film de la bibliothèque" % (it.get("type"), it.get("id")))
            return                                    # épisode, fichier, plugin, bande-annonce TMDb Helper…
        f = it.get("file") or ""
        if f.startswith(("plugin://", "http://", "https://", "pvr://")) or "/seance/" in f or "trailer" in f.lower():
            return
        if (it.get("resume") or {}).get("position", 0) > 0:
            C.log("pas de séance : reprise")
            return                                    # reprise (ou film entamé) : jamais de séance
        props = C.rpc("Player.GetProperties", {"playerid": pid, "properties": ["playlistid", "position"]}) or {}
        if props.get("playlistid", -1) == 1 and xbmc.PlayList(xbmc.PLAYLIST_VIDEO).size() > 1:
            C.log("pas de séance : liste de lecture de l'utilisateur")
            return                                    # liste de lecture de l'utilisateur : on n'y touche pas
        m = C.manifeste_cache()
        seance_due = bool(C.reglage_bool("actif", True) and m and C.periode_ok(m) and not C.deja_vue(m) and C.bandes(m))
        intro_active = C.reglage_bool("intro", True)
        intro_chaque = intro_active and C.reglage_int("intro_mode", 0) == 1 and bool(((m or {}).get("clips") or {}).get("intro_neutre"))
        if not seance_due and not intro_chaque:
            C.log("pas de séance : due=%s (manifeste=%s, période=%s, déjà vue=%s)" % (seance_due, bool(m), bool(m) and C.periode_ok(m), bool(m) and C.deja_vue(m)))
            return
        station = C.station_joignable(m) if m and (C.bandes(m) or m.get("clips")) else False
        if not station:
            seance_due = False                        # bandes-annonces : sur la station seulement
            C.log("station injoignable : pas de bandes-annonces (intro locale seulement si présente sur la box)")
        bandes = C.bandes_choisies(m, {"movieid": int(it["id"])}, max(1, min(6, C.reglage_int("nombre", 4)))) if seance_due else []   # assorties au film (1.4.0)
        if bandes:
            bandes = [x for x in bandes if time.time() - t0 < BUDGET and xbmcvfs.exists(x["chemin_smb"])]
        if not bandes and not intro_chaque:
            C.log("rien à passer avant le film (fichiers absents ou station éteinte)")
            return
        if time.time() - t0 > BUDGET:
            C.log("décision trop lente (%.1f s) : film sans séance" % (time.time() - t0))
            return
        self.film = {"movieid": int(it["id"]), "file": f, "titre": it.get("title") or it.get("label") or ""}
        if bandes:
            C.marquer_vue(m)                          # marqué AVANT la lecture : jamais deux fois, même en cas de plantage
        self.ignorer_jusqua = time.time() + 4
        try:
            pl, self.n_avant, self.desc = S.composer(m, bandes, C.reglage_bool("ouverture", True), intro_active, self.film, station)
            if self.n_avant == 0:
                C.log("rien à jouer avant le film : film laissé tel quel")
                self.film = None
                return
            self.etat, self.film_atteint = "seance", False
            C.log("séance : %d élément(s) avant « %s » (décision %.2f s)" % (self.n_avant, self.film["titre"], time.time() - t0))
            self.play(pl)
            self.debut_element = time.time()
            if bandes:
                C.notifier("Suivant : bande-annonce suivante · Stop/Retour : film · Pause : + Ma liste", 6000)
        except Exception as e:
            C.log("remplacement impossible (%s) : relance du film" % e, xbmc.LOGWARNING)
            self.lancer_film()
            self.fin()

    def lancer_film(self):
        if not self.film:
            return
        film = self.film
        self.ignorer_jusqua = time.time() + 4
        self.film_atteint = True
        try:
            C.rpc("Player.Open", {"item": {"episodeid": film["episodeid"]} if film.get("episodeid") else {"movieid": film["movieid"]}, "options": {"resume": bool(film.get("reprise"))}})
        except Exception as e:
            C.log("relance du film impossible : %s" % e, xbmc.LOGERROR)

    def passer_au_film(self):
        """Saute tout ce qui reste avant le film (Retour, menu, bouton « Passer au film »)."""
        self.fermer_bouton()
        if self.etat == "seance" and not self.film_atteint:
            try:
                C.rpc("Player.GoTo", {"playerid": 1, "to": self.n_avant})
            except Exception:
                self.ignorer_jusqua = time.time() + 4
                self.stop()
                self.lancer_film()
            xbmc.executebuiltin("ActivateWindow(fullscreenvideo)")
        elif self.etat == "libre":
            self.stop()
            self.fin()

    def menu(self):
        self.menu_demande = False
        i = self.position()
        d = self.desc[i] if 0 <= i < len(self.desc) else {}
        x = d.get("x")
        choix = ["Reprendre"] + (["+ Ma liste", "Me prévenir à la sortie"] if x else []) + (["Passer au film"] if self.etat == "seance" else ["Arrêter la séance"])
        r = xbmcgui.Dialog().select(x.get("titre") if x else C.NOM, choix)
        sel = choix[r] if r >= 0 else "Reprendre"
        if sel == "+ Ma liste":
            ok, msg = C.ajouter_a_liste(x); C.notifier(msg)
        elif sel == "Me prévenir à la sortie":
            ok, msg = C.prevenir(x); C.notifier(msg[:120])
        elif sel in ("Passer au film", "Arrêter la séance"):
            return self.passer_au_film()
        if self.isPlaying() and xbmc.getCondVisibility("Player.Paused"):
            self.pause()

    # ------------------------------------------------------------ boucle
    def verifier_reprise(self):
        """Filet : le film devait reprendre à une position ; s'il est reparti du début, on y va (une seule fois)."""
        fichier, position, depuis = self.a_reprendre
        if time.time() - depuis < 3:
            return
        if self.isPlayingVideo() and self.getPlayingFile() == fichier and self.getTotalTime() > 0:
            self.a_reprendre = None
            if self.getTime() < position - 60:
                C.log("reprise : saut à %d s" % position)
                self.seekTime(position)
        elif time.time() - depuis > 30:
            self.a_reprendre = None

    def surveiller(self, mon):
        if self.a_reprendre:
            self.verifier_reprise()
        b = getattr(self, "bouton", None)
        if b is not None and b.visible() and time.time() - b.vu_le > 5:
            b.cacher()
        """Retour pendant la séance : la vidéo continue en fond (fenêtrée, DV coupé) -> on considère que la séance est passée."""
        if self.etat and self.isPlayingVideo() and self.position() < self.n_avant and time.time() - self.debut_element > 3:
            if not xbmc.getCondVisibility("Window.IsActive(fullscreenvideo)") and not xbmc.getCondVisibility("Window.IsActive(videoosd)"):
                self.hors_plein_ecran = getattr(self, "hors_plein_ecran", 0) + 1
                if self.hors_plein_ecran >= 4:          # agent box 19/12 : 1 s hors plein écran (4 tours), pas un simple changement de fenêtre
                    self.hors_plein_ecran = 0
                    C.log("Retour pendant la séance : passage au film")
                    self.passer_au_film()
            else:
                self.hors_plein_ecran = 0
        if self.menu_demande and self.etat:
            self.menu()
        if self.verif and time.time() >= self.verif:
            self.verif = 0.0
            if self.etat and not self.isPlaying():
                if self.etat == "seance" and not self.film_atteint:
                    C.log("séance interrompue (Stop) : le film démarre")
                    self.lancer_film()
                self.fin()


def rafraichir_en_fond():
    threading.Thread(target=C.rafraichir_manifeste, daemon=True).start()


def main():
    mon = xbmc.Monitor()
    moteur = Moteur()
    C.log("service démarré (1.4.0)")                 # lu par scripts/seance-140-box.py --verifier
    prochain = time.time() + 20                      # premier rafraîchissement 20 s après le démarrage (réseau prêt)
    prochaine_due = time.time() + 25                 # propriété Window(Home).Property(seance.due) : lue par la fiche et les rangées maison
    while not mon.abortRequested():
        if time.time() >= prochain:
            prochain = time.time() + 1800
            if not moteur.etat:
                rafraichir_en_fond()
        if time.time() >= prochaine_due and not moteur.etat:
            prochaine_due = time.time() + 30
            try:
                m = C.manifeste_cache()
                due = bool(not C.profil_enfants() and C.reglage_bool("actif", True) and m and C.periode_ok(m) and not C.deja_vue(m) and C.bandes(m))
                if due != (FENETRE_HOME.getProperty("seance.due") == "1"):
                    FENETRE_HOME.setProperty("seance.due", "1") if due else FENETRE_HOME.clearProperty("seance.due")
                due_s = due and C.reglage_int("portee", 1) == 1          # réglage « films / films et séries » (défaut : films et séries)
                if due_s != (FENETRE_HOME.getProperty("seance.due.serie") == "1"):
                    FENETRE_HOME.setProperty("seance.due.serie", "1") if due_s else FENETRE_HOME.clearProperty("seance.due.serie")
            except Exception as e:
                C.log("seance.due : %s" % e, xbmc.LOGWARNING)
        try:
            moteur.surveiller(mon)
        except Exception as e:
            C.log("surveillance : %s" % e, xbmc.LOGWARNING)
        if mon.waitForAbort(0.25 if moteur.etat else 1.0):
            break
    C.log("service arrêté")


if __name__ == "__main__":
    main()
