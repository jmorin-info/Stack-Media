# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-2.0-or-later
# Repris de Moonlight (Skolven), version 4.1.1, fichier d'origine plugin.video.moonlight/resources/lib/lum/marks.py, GPL-2.0-or-later, adapté pour Stack-Media
"""« Ton avis ? » juste après un film regardé jusqu'à la fin (1.4.0, 28/12/2026).

Échelle : celle de « Noter » (plugin.video.mes.demandes/contexte_noter.py), et aucune autre. Envoi : /api/noter, au profil qui regarde.
- Film de la médiathèque seulement, vu jusqu'au générique et réellement déroulé (une avance rapide jusqu'à la fin ne compte pas).
- Jamais en profil Kodi Enfants, ni si « Qui regarde ? » indique un enfant (au début ou à la fin), ni si l'on ne sait pas qui regarde.
- Tout se passe APRÈS la lecture : « Film suivant ▶ » s'affiche pendant le générique ; s'il est choisi, ou si une autre lecture part, rien n'est
  demandé. L'écran doit être libre (ni boîte, ni économiseur), sinon on attend 20 s au plus puis on renonce. Une lecture ferme la fenêtre.
- Une seule question par visionnage (notée AVANT l'ouverture) ; un film déjà noté n'est pas redemandé.
- Station muette : la note du titulaire va dans Kodi (la synchro l'importe) ; celle d'un autre adulte est gardée sur la box et renvoyée."""
import json
import os
import threading
import time
import urllib.parse

import xbmc
import xbmcgui
import xbmcvfs

import coupure
import saut as L
import suite as S

NIVEAUX = [("Je n'aime pas", 1), ("J'aime", 4), ("J'adore", 5)]     # = contexte_noter.NIVEAUX (les essais comparent les deux)
BOUTONS = {11: 1, 12: 4, 13: 5}
TITULAIRE = "parent"         # seul profil dont la note est aussi le userrating de Kodi (notes.py, notes-synchro.py)
XML = "note-fin.xml"
DOSSIER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FICHIER = "special://profile/addon_data/service.reperes.saut/note-fin.json"
RELEVE_S = 5.0               # position relevée toutes les 5 s pendant un film
PAS = 10                     # s : grain de ce qui a été vu
DUREE_MIN = 1200             # s : en dessous, ni film ni question (clip, court-métrage)
FIN_PART = 0.90              # = playcountminimumpercent de la box ; le générique connu passe avant
VU_PART = 0.75               # part réellement déroulée de ce qui précède la position finale
CALME_S = 2.5                # après l'arrêt : laisser partir la lecture suivante
LIBRE_MAX_S = 20.0           # attente d'un écran libre, puis on renonce
PATIENCE_S = 30.0            # sans appui, la fenêtre se ferme
OUVERTE_MAX_S = 90.0         # quoi qu'il arrive (kodi-ecran-repos.py refuse un rechargement du skin tant qu'elle est ouverte)
REBOND_S = 0.8               # un OK parti trop tôt ne note pas
MEME_SOIR_S = 12 * 3600
RENVOI_S = 300
A_FERMER = (9, 10, 13, 92)   # dossier parent, menu précédent, Stop, Retour
VERROU = threading.RLock()


def log(m, niveau=xbmc.LOGINFO):
    xbmc.log("[service.reperes.saut] note de fin : %s" % m, niveau)


def notifier(texte, ms=4000):
    xbmcgui.Dialog().notification("Noter", texte[:90], xbmcgui.NOTIFICATION_INFO, ms, False)


# ---------------------------------------------------------------- ce qui a été vu
class Vu:
    """Tranches de 10 s réellement déroulées. Un film repris compte comme vu jusqu'au point de reprise."""
    def __init__(self, depart, horloge, reprise=0.0):
        self.depart = self.pos = max(0.0, depart)
        self.horloge = self.debut = horloge
        self.reprise = reprise
        self.tranches = set(range(int(self.pos // PAS)))

    def relever(self, t, horloge):
        ecoule = horloge - self.horloge
        if 0 <= t - self.pos <= ecoule * 1.6 + 2:            # lecture normale (jusqu'à x1,5) ; un saut ou une avance rapide ne compte pas
            self.tranches.update(range(int(self.pos // PAS), int(t // PAS) + 1))
        elif self.reprise > 0 and horloge - self.debut < 25 and abs(t - self.reprise) < 60:      # Kodi (ou la séance) saute au point de reprise
            self.depart = t
            self.tranches.update(range(int(t // PAS)))
        self.pos, self.horloge = t, horloge

    def jusqu_a_la_fin(self, duree, generique=None):
        if duree < DUREE_MIN:
            return False
        seuil = duree * FIN_PART
        if generique and duree * 0.7 <= generique < duree:
            seuil = generique - 30
        return self.pos >= seuil and len(self.tranches) * PAS >= self.pos * VU_PART


# ---------------------------------------------------------------- mémoire de la box (questions posées, notes à renvoyer)
def _lire():
    d, c = None, xbmcvfs.translatePath(FICHIER)
    try:
        with open(c, encoding="utf-8") as f:
            d = json.load(f)
        abime = not isinstance(d, dict)
    except OSError:
        abime = False
    except ValueError:
        abime = True
    if abime:        # les notes en attente d'envoi n'existent que là : l'original est mis de côté, jamais écrasé (idée de Moonlight 4.10.2, Skolven)
        try:
            os.replace(c, c + ".abime")
        except OSError:
            pass
    d = d if isinstance(d, dict) else {}
    return {"posees": d["posees"] if isinstance(d.get("posees"), dict) else {}, "file": d["file"] if isinstance(d.get("file"), list) else []}


def _ecrire(d):
    if not coupure.ecrire_fichier(xbmcvfs.translatePath(FICHIER), d):      # écrit pour de bon (fsync) avant de remplacer l'ancien
        raise OSError("mémoire des notes non écrite")


def deja_posee(tmdb, depart):
    """Même visionnage : question posée il y a moins de 12 h, ou film seulement REPRIS depuis (le générique qu'on termine le lendemain)."""
    t = _lire()["posees"].get(str(tmdb))
    return isinstance(t, (int, float)) and (time.time() - t < MEME_SOIR_S or depart > 120)


def noter_posee(tmdb):
    with VERROU:
        d = _lire()
        d["posees"][str(tmdb)] = int(time.time())
        d["posees"] = dict(sorted(d["posees"].items(), key=lambda x: x[1])[-300:])
        _ecrire(d)


def garder(note):
    """Note à renvoyer plus tard : la plus récente remplace l'ancienne pour le même profil et le même film."""
    with VERROU:
        d = _lire()
        d["file"] = [x for x in d["file"] if (x.get("profil"), x.get("tmdb")) != (note["profil"], note["tmdb"])] + [note]
        _ecrire(d)


def retirer(note):
    with VERROU:
        d = _lire()
        d["file"] = [x for x in d["file"] if x != note]
        _ecrire(d)


# ---------------------------------------------------------------- qui regarde, déjà noté
def _propriete(k):
    return xbmcgui.Window(10000).getProperty("QuiRegarde." + k)


def enfant_affiche():
    return L.profil_enfants() or _propriete("Enfant") == "1"


def qui():
    """-> (identifiant, nom) de l'adulte qui regarde, ou None (enfant, ou inconnu). La station d'abord, sinon le dernier profil connu."""
    if enfant_affiche():
        return None
    d = L.appeler("GET", "/api/tv/profil")
    if d.get("ok") is True and isinstance(d.get("profil"), str) and d["profil"]:
        return None if d.get("enfant") is not False else (d["profil"], str(d.get("nom") or ""))
    pid = _propriete("Id")
    return (pid, _propriete("Nom")) if pid else None


def notes_station(profil):
    """-> {tmdb: étoiles} des films notés par ce profil, ou None (station muette).
    Pour un autre adulte, None aussi tant que la station n'a pas api-noter-profil.patch : sa note irait au titulaire."""
    d = L.appeler("GET", "/api/notes?" + urllib.parse.urlencode({"profil": profil}))
    if (profil != TITULAIRE and d.get("noter_profil") is not True) or not isinstance(d.get("notes"), list):
        return None
    return {x.get("tmdb"): x.get("etoiles") for x in d["notes"] if isinstance(x, dict) and x.get("type") == "movie" and x.get("etoiles")}


def fiche(movieid):
    return S.rpc("VideoLibrary.GetMovieDetails", {"movieid": movieid, "properties": ["title", "year", "uniqueid", "userrating", "art"]}).get("moviedetails") or {}


def film_lu(item, fichier):
    """-> movieid du film de la médiathèque en cours de lecture, ou None. Le bouton « Lire » de la fiche passe par TMDb Helper : Kodi donne alors
    « unknown » et l'adresse plugin:// ; le film est retrouvé par son identifiant TMDb, ou par son fichier exact."""
    mid = item.get("id")
    if item.get("type") == "movie":
        return mid if isinstance(mid, int) and mid > 0 else None
    if item.get("type") not in (None, "", "unknown") or S.item_episode(item, fichier):
        return None
    for a in (str(item.get("file") or ""), fichier):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(a).query)) if a.startswith(S.TMDBH) else {}
        if q.get("info") == "play" and q.get("tmdb_type") == "movie" and q.get("tmdb_id"):
            films = S.rpc("VideoLibrary.GetMovies", {"properties": ["uniqueid"]}).get("movies") or []
            return next((x.get("movieid") for x in films if str((x.get("uniqueid") or {}).get("tmdb") or "") == q["tmdb_id"]), None)
    nom = os.path.basename(fichier)
    films = S.rpc("VideoLibrary.GetMovies", {"filter": {"field": "filename", "operator": "is", "value": nom}, "properties": ["file"]}).get("movies") if nom else None
    return next((x.get("movieid") for x in films or [] if x.get("file") == fichier), None)


# ---------------------------------------------------------------- envoi
def envoyer(note, kodi=False):
    """-> True (reçue), False (refusée pour de bon), None (à renvoyer)."""
    r = L.appeler("POST", "/api/noter", {"type": "movie", "tmdb": note["tmdb"], "etoiles": note["etoiles"], "titre": note["titre"], "annee": note["annee"],
                                         "source": "Kodi", "kodi": kodi, "profil": note["profil"]}, delai=L.DELAI_SUITE)
    if r.get("ok") is True:
        return True
    return False if r.get("_http") in (400, 403, 404) else None


def enregistrer(note, movieid):
    """Même chemin que « Noter » : userrating de Kodi (titulaire seulement) puis station. Rien n'est écrit si une lecture est partie entre-temps."""
    if xbmc.getCondVisibility("Player.HasMedia"):
        garder(note)
        log("lecture en cours : note gardée, envoi après")
        return
    dans_kodi = False
    if note["profil"] == TITULAIRE:
        S.rpc("VideoLibrary.SetMovieDetails", {"movieid": movieid, "userrating": 2 * note["etoiles"]})
        dans_kodi = fiche(movieid).get("userrating") == 2 * note["etoiles"]
    r = envoyer(note, dans_kodi)
    if r:
        notifier("Noté : %s" % next(n for n, e in NIVEAUX if e == note["etoiles"]))
    elif dans_kodi:
        notifier("Noté sur la télé ; la station l'importera plus tard")
    elif r is None:
        garder(note)
        notifier("Note gardée sur la box, envoyée dès que la station répondra", 5000)
    else:
        notifier("Note refusée par la station : à refaire depuis la page", 5000)
    log("enregistrée (Kodi : %s, station : %s)" % ("oui" if dans_kodi else "non", {True: "oui", False: "refusée", None: "muette"}[r]))


def renvoyer():
    """Notes gardées : renvoyées hors lecture. Une note posée depuis sur la page l'emporte. Station d'avant : on garde (elle noterait au mauvais profil)."""
    for note in _lire()["file"]:
        if L.station_muette() or xbmc.getCondVisibility("Player.HasMedia"):
            return
        connues = notes_station(note.get("profil") or "")
        if connues is None:
            return
        r = True if note.get("tmdb") in connues else envoyer(note)
        if r is None:
            return
        retirer(note)
        log("note gardée : %s" % ("transmise" if r else "refusée par la station"), xbmc.LOGINFO if r else xbmc.LOGWARNING)
        if not r:
            notifier("Note de « %s » refusée : à refaire depuis la page" % str(note.get("titre") or "")[:30], 6000)


# ---------------------------------------------------------------- fenêtre
class Fenetre(xbmcgui.WindowXMLDialog):
    # Repris de Moonlight (Skolven), version 4.1.1, fichier d'origine plugin.video.moonlight/resources/lib/lum/marks.py (classe Rate),
    # GPL-2.0-or-later, adapté pour Stack-Media : trois boutons de l'échelle maison au lieu de dix demi-étoiles ; OK ignoré la première seconde.
    pret = finie = rendue = False                # affichée ; à fermer ; doModal terminé
    resultat = None
    textes = {}
    ouverte = dernier = 0.0

    def onInit(self):
        if self.pret or self.finie:              # skin rechargé, ou lecture partie avant l'affichage : la fenêtre se ferme
            self.pret = True
            self.fermer()
            return
        self.pret = True
        for k, v in self.textes.items():
            self.setProperty(k, v)
        self.ouverte = self.dernier = time.monotonic()
        self.setFocusId(12)

    def onClick(self, cid):
        if cid in BOUTONS and self.pret and not self.finie and time.monotonic() - self.ouverte >= REBOND_S:
            self.resultat = BOUTONS[cid]
            self.fermer()

    def onAction(self, action):
        self.dernier = time.monotonic()
        if action.getId() in A_FERMER:
            self.fermer()

    def fermer(self):
        self.finie = True
        self.close()


def surveiller(w, perime):
    """Ferme la fenêtre sans appui, au bout de 90 s, ou dès qu'une lecture, l'économiseur ou l'arrêt de Kodi arrive."""
    # Repris de Moonlight (Skolven), version 4.1.1, fichier d'origine plugin.video.moonlight/resources/lib/lum/marks.py (fonction expire),
    # GPL-2.0-or-later, adapté pour Stack-Media : durée totale bornée, lecture et économiseur surveillés.
    mon, debut = xbmc.Monitor(), time.monotonic()
    while not w.finie:
        t = time.monotonic()
        if perime() or t - (w.dernier or debut) >= PATIENCE_S or t - debut >= OUVERTE_MAX_S or mon.waitForAbort(0.25):
            break
    while not w.rendue:                          # on insiste jusqu'à la fermeture réelle : elle ne doit jamais rester à l'écran
        w.fermer()
        if mon.waitForAbort(0.25):
            break


# ---------------------------------------------------------------- suivi d'un film
class NoteFin:
    def __init__(self, moteur, reglage):
        self.m, self.reglage = moteur, reglage
        self.lectures = 0            # une lecture de plus = toute question en attente ou ouverte est abandonnée
        self.cause = ""              # fin, arret, erreur, auto
        self.suite_lancee = False
        self.arret = threading.Event()
        self.renvoi = time.time() + 60

    # ------------------------------------------------ rappels de Kodi (aucun travail ici)
    def lecture(self):
        self.lectures += 1
        self.cause, self.suite_lancee = "", False
        self.arret.set()

    def image(self):
        """Première image : un rappel d'arrêt de la lecture précédente arrivé en retard ne compte pas pour celle-ci."""
        self.cause = ""

    def fin(self, cause):
        self.cause = self.cause or cause
        self.arret.set()

    # ------------------------------------------------ fil de la lecture
    def actif(self):
        return self.reglage("note_fin") != "false"

    def suivre(self):
        n = self.lectures
        try:
            time.sleep(0.5)
            vu = self._suivre(n)
            if vu:
                self.apres(n, *vu)
        except Exception as e:
            log("%s" % type(e).__name__, xbmc.LOGWARNING)

    def _suivre(self, n):
        """Relève la position jusqu'à la fin. -> (movieid, départ) si la question peut se poser."""
        m = self.m
        if n != self.lectures or not self.actif() or enfant_affiche() or not m.isPlayingVideo():
            return None
        fichier = m.getPlayingFile()
        if fichier.startswith("pvr://") or "/seance" in fichier or "trailer" in fichier.lower():
            return None
        mid = film_lu(L.lire_item(), fichier)
        if not mid:
            return None
        reprise = S.rpc("VideoLibrary.GetMovieDetails", {"movieid": mid, "properties": ["resume"]}).get("moviedetails") or {}
        vu = Vu(m.getTime(), time.monotonic(), L._f(reprise.get("resume") or {}, "position") or 0.0)
        duree, apres = 0, None
        self.arret.clear()
        while n == self.lectures and not self.cause:
            try:
                vu.relever(m.getTime(), time.monotonic())
                duree = m.getTotalTime() or duree
            except RuntimeError:                              # plus de lecture : le rappel de fin arrive
                pass
            if apres is None and duree and vu.pos >= duree * 0.7:
                apres = S.liste_video()["suivants"]
            self.arret.wait(RELEVE_S)
            self.arret.clear()
            if xbmc.Monitor().abortRequested():
                return None
        if n != self.lectures or self.suite_lancee or self.cause not in ("fin", "arret") or (self.cause == "fin" and apres):
            return None
        generique = L._f(self.generique(fichier), "debut")
        if not vu.jusqu_a_la_fin(duree, generique):
            return None
        return mid, vu.depart

    def generique(self, fichier):
        """Repère du générique, si c'est bien ce film que le moteur a suivi."""
        return (self.m.rep.get("generique_fin") or {}) if self.m.fichier == fichier else {}

    def perime(self, n):
        return n != self.lectures or self.suite_lancee or xbmc.getCondVisibility("Player.HasMedia") or xbmc.getCondVisibility("System.ScreenSaverActive")

    def apres(self, n, movieid, depart):
        """À la fin d'un film vu en entier."""
        # Repris de Moonlight (Skolven), version 4.1.1, fichier d'origine plugin.video.moonlight/resources/lib/lum/marks.py (fonctions after et ask),
        # GPL-2.0-or-later, adapté pour Stack-Media : attente d'un écran libre, profil qui regarde, notes de la station.
        t0, mon = time.monotonic(), xbmc.Monitor()
        d = fiche(movieid)
        tmdb = str((d.get("uniqueid") or {}).get("tmdb") or "")
        if not tmdb.isdigit() or deja_posee(tmdb, depart):
            return
        tmdb, q = int(tmdb), qui()
        if q is None:
            log("rien demandé : enfant, ou profil inconnu")
            return
        connues = notes_station(q[0])
        if connues is None and q[0] != TITULAIRE:
            log("rien demandé : station muette ou pas à jour, note de ce profil invérifiable")
            return
        if (q[0] == TITULAIRE and d.get("userrating")) or tmdb in (connues or {}):
            return
        calme = 0
        while calme < 2 or time.monotonic() - t0 < CALME_S:    # libre deux fois de suite, 2,5 s au moins après l'arrêt
            if self.perime(n) or time.monotonic() - t0 > LIBRE_MAX_S or mon.waitForAbort(0.25):
                log("rien demandé : autre lecture, économiseur ou écran occupé")
                return
            occupe = xbmc.getCondVisibility("System.HasActiveModalDialog | Window.IsActive(fullscreenvideo)")
            calme = 0 if occupe or xbmcgui.Window(10000).getProperty("SeanceCinema.Mode") else calme + 1
        if enfant_affiche() or not self.actif():
            return
        noter_posee(tmdb)                                      # AVANT l'ouverture : jamais deux fois, même en cas de plantage
        w = Fenetre(XML, DOSSIER, "default", "1080i")
        w.textes = {"Titre": d.get("title") or "", "Annee": str(d.get("year") or ""), "Affiche": (d.get("art") or {}).get("poster") or "",
                    "Profil": "Avis de %s" % q[1] if q[1] else ""}
        threading.Thread(target=surveiller, args=(w, lambda: self.perime(n)), daemon=True).start()
        try:
            w.doModal()
        finally:
            w.finie = w.rendue = True
        etoiles = w.resultat
        del w
        if etoiles:
            enregistrer({"profil": q[0], "tmdb": tmdb, "etoiles": etoiles, "titre": d.get("title") or "", "annee": d.get("year") or None}, movieid)
        elif n != self.lectures:
            self.plein_ecran(mon)

    def plein_ecran(self, mon):
        """Lecture lancée d'ailleurs (téléphone) pendant la question : Kodi peut refuser le plein écran sous une fenêtre modale."""
        if not mon.waitForAbort(1.5) and self.m.isPlayingVideo() and not xbmc.getCondVisibility("Window.IsActive(fullscreenvideo)"):
            xbmc.executebuiltin("ActivateWindow(fullscreenvideo)")

    def entretien(self):
        """Appelé par la boucle du service (toutes les 5 s) : renvoi des notes gardées, toutes les 5 min au plus."""
        if time.time() >= self.renvoi:
            self.renvoi = time.time() + RENVOI_S
            if not L.profil_enfants() and not xbmc.getCondVisibility("Player.HasMedia"):
                renvoyer()
