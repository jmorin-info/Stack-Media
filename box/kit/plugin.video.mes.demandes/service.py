# -*- coding: utf-8 -*-
"""Service « Mes demandes » : alimente la rangée d'accueil « En cours de téléchargement ».
Une seule requête HTTP vers la station toutes les 20 s tant qu'une demande est active (60 s sinon), aucune pendant une lecture
ni quand l'écran de veille est actif. Le résultat est mis en cache dans la fenêtre Home ; la propriété Demandes.Reload change
seulement quand l'affichage change (le skin recharge alors la rangée). Rien n'est écrit sur la station.
UIUX 19/12 (lot services-perf) : le suivi (addon_data) n'est réécrit que s'il change (avant : une écriture sur la mémoire flash à chaque
passage, soit toutes les 20 à 60 s) ; le cache de la fenêtre, seulement si son contenu change ou s'il a disparu.
Lot services-reglages (19/12, 1.4.3) : réponse inattendue de l'API (null, liste, JSON abîmé, champ manquant) = une seule ligne
au journal tant que l'anomalie dure (avant : une LOGERROR toutes les 60 s), rangée laissée telle quelle ; « Nouveautés » : une
absence déjà notée n'est plus écrasée par la première mise en veille qui suit un redémarrage de Kodi.
1.4.4 (finition) : cette absence n'est gardée que si personne n'a touché la télécommande depuis le démarrage du service
(xbmc.getGlobalIdleTime() couvre tout ce temps). Si l'utilisateur a repris la main après un redémarrage ou une coupure, l'ancien
« absent » est oublié : une veille courte qui suit ne donne plus d'avis « Nouveautés depuis ta dernière visite »."""
import json
import os
import time

import xbmc
import xbmcgui
import xbmcvfs

import demandes_etat as E
from demandes_api import Erreur, appeler

PAUSE_ACTIF, PAUSE_REPOS, PAUSE_LECTURE = 20, 60, 30
CHAMPS = ("type", "id", "code", "titre")              # champs sans lesquels E.construire() ne peut rien afficher


def incident(etat, texte):
    """Lot services-reglages (19/12) : une seule ligne au journal tant que la panne dure (station injoignable OU réponse inattendue),
    au lieu d'une LOGERROR toutes les 60 s. La ligne suivante n'est écrite qu'après un passage redevenu normal."""
    if not etat.get("erreur"):
        xbmc.log("[plugin.video.mes.demandes] service : %s" % texte, xbmc.LOGWARNING)
    etat["erreur"] = True
    return PAUSE_REPOS


def demandes_valides(reponse):
    """-> (liste de demandes exploitables, anomalie ou ""). Réponse attendue : {"demandes": [ {type, id, code, titre, …}, … ]}.
    Une réponse inattendue (null, liste, champ absent) est une anomalie : la rangée affichée est alors gardée telle quelle. Une entrée
    abîmée est écartée (les autres restent affichées) ; un « progres » absent ou non numérique vaut 0."""
    if not isinstance(reponse, dict) or not isinstance(reponse.get("demandes"), list):
        return None, "réponse inattendue de /api/demandes (%s)" % type(reponse.get("demandes") if isinstance(reponse, dict) else reponse).__name__
    sortie, ecartees = [], 0
    for d in reponse["demandes"]:
        if not isinstance(d, dict) or any(d.get(k) in (None, "") for k in CHAMPS):
            ecartees += 1
            continue
        if not isinstance(d.get("progres"), (int, float)) or isinstance(d.get("progres"), bool):
            d = dict(d, progres=0)
        sortie.append(d)
    if ecartees and not sortie:                         # tout est abîmé : la rangée affichée est gardée (pas vidée à tort)
        return None, "réponse inattendue de /api/demandes (%d demande(s) abîmée(s), aucune exploitable)" % ecartees
    return sortie, ("%d demande(s) abîmée(s) écartée(s)" % ecartees if ecartees else "")


def cycle(etat):
    """-> secondes avant le prochain passage."""
    if xbmc.Player().isPlaying() or xbmc.getCondVisibility("System.ScreenSaverActive"):
        return PAUSE_LECTURE
    try:
        reponse = appeler("GET", "/api/demandes", delai=20)
    except Erreur as e:
        return incident(etat, e)
    except ValueError:                                  # JSON abîmé (appeler ne l'attrape pas)
        return incident(etat, "réponse illisible de /api/demandes (JSON abîmé)")
    demandes, anomalie = demandes_valides(reponse)
    if demandes is None:
        return incident(etat, anomalie)                 # rangée laissée telle quelle, rien n'est écrit
    try:
        pause = traiter(etat, demandes)
    except Exception as e:                              # donnée inattendue plus loin (construire, bibliothèque, disque)
        return incident(etat, "traitement : %r" % (e,))
    if anomalie:
        incident(etat, anomalie)                        # entrées écartées : affichage des autres, une seule ligne au journal
    else:
        etat["erreur"] = False
    return pause


def traiter(etat, demandes):
    suivi = E.charger_suivi()
    if not isinstance(suivi, dict):                     # suivi.json abîmé (liste, nombre) : on repart de zéro
        suivi = {}
    avant = json.dumps(suivi, sort_keys=True)
    rangee = E.construire(demandes, suivi)
    for x in rangee:                                    # fiche de la bibliothèque pour les titres prêts (cherchée jusqu'à ce que Kodi l'ait indexée)
        if x["code"] == "pret":
            if not x.get("dbid"):
                x["dbid"] = E.trouver_bibliotheque(x)
                if x["dbid"]:
                    suivi[x["cle"]]["dbid"] = x["dbid"]
    if json.dumps(suivi, sort_keys=True) != avant:     # rien à écrire si rien n'a changé (la flash de la box n'est plus usée à chaque passage)
        E.sauver_suivi(suivi)
    contenu = json.dumps(rangee, sort_keys=True)
    if contenu != etat.get("contenu") or not E.fenetre().getProperty(E.P_CACHE):
        E.ecrire_cache(rangee)                          # cache complet (reste, vitesse…) dès qu'un champ change
        etat["contenu"] = contenu
    sig = E.signature(rangee)
    if sig != etat.get("sig"):
        etat["sig"] = sig
        etat["n"] = etat.get("n", 0) + 1
        E.fenetre().setProperty(E.P_RELOAD, "%d-%d" % (int(time.time()), etat["n"]))
    return PAUSE_ACTIF if any(x["code"] in E.ACTIFS or x["code"] == "pret" and not x.get("dbid") for x in rangee) else PAUSE_REPOS


class Accueil(xbmc.Monitor):
    """Analyse UI/UX n° 15 (19/12) : au premier réveil de l'écran de veille après plus de 6 h d'absence, une seule notification
    « Nouveautés depuis ta dernière visite : 3 nouveaux films · 5 épisodes » (bibliothèque Kodi du profil, JSON-RPC local, deux comptes
    limités à 1 élément). Jamais pendant une lecture.
    Lot services-perf (19/12) : l'absence se compte depuis la MISE EN VEILLE (dernière activité), et non plus depuis le réveil précédent
    (avant : deux films enchaînés sans veille, puis 5 min de veille, donnaient une notification à tort). Coût au repos : nul (deux rappels
    de Kodi, un petit fichier JSON écrit à la mise en veille et au réveil, aucune requête réseau, aucun sondage)."""
    FICHIER = "special://profile/addon_data/plugin.video.mes.demandes/derniere-visite.json"
    SEUIL = 6 * 3600
    MARGE_S = 60                                        # le service démarre quelques secondes après Kodi (inactivité comptée depuis Kodi)

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.debut = time.time()                        # démarrage du service (= de Kodi, à quelques secondes près)
        try:                                            # 1.4.4b : Kodi 21 n'arme son compteur d'inactivité qu'au premier appel
            xbmc.getGlobalIdleTime()                    # ou à la première touche ; sans cet appel, il vaudrait 0 au matin
        except Exception:
            pass

    def personne_depuis_demarrage(self):
        """Vrai si aucune touche n'a été pressée depuis le démarrage du service (Kodi redémarré la nuit, box rallumée sous veille).
        En cas de doute (fonction absente, valeur illisible) : faux, donc l'ancienne absence est oubliée (pas d'avis à tort)."""
        try:
            inactif = float(xbmc.getGlobalIdleTime())
        except Exception:
            return False
        return inactif + self.MARGE_S >= time.time() - self.debut

    def onScreensaverActivated(self):
        try:
            # lot services-reglages : une absence déjà notée (Kodi redémarré pendant la nuit, box coupée) n'est pas écrasée ;
            # 1.4.4 : seulement si personne n'a repris la main depuis le redémarrage. « vu » la remplace à chaque réveil.
            if not (self.absent_valide(self.lire()) and self.personne_depuis_demarrage()):
                self.ecrire({"absent": time.time()})
        except Exception as e:
            xbmc.log("[plugin.video.mes.demandes] accueil : %r" % (e,), xbmc.LOGWARNING)

    def onScreensaverDeactivated(self):
        try:
            self.accueillir()
        except Exception as e:
            xbmc.log("[plugin.video.mes.demandes] accueil : %r" % (e,), xbmc.LOGWARNING)

    def lire(self):
        try:
            with open(xbmcvfs.translatePath(self.FICHIER), encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    @staticmethod
    def absent_valide(d):
        """Vrai si d porte une mise en veille plausible (nombre, passé) : elle est gardée jusqu'au réveil. Une date dans le futur
        (horloge revenue en arrière) ou abîmée est remplacée."""
        v = d.get("absent")
        return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= time.time()

    def ecrire(self, d):
        chemin = xbmcvfs.translatePath(self.FICHIER)
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin + ".tmp", "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(chemin + ".tmp", chemin)

    def accueillir(self):
        d, maintenant = self.lire(), time.time()
        try:
            absent = float(d.get("absent") or 0)       # ancien format {"t": …} ignoré : pas de notification au premier réveil
        except (TypeError, ValueError):
            absent = 0
        self.ecrire({"vu": maintenant})                 # une seule notification par absence
        if not absent or not self.SEUIL <= maintenant - absent < 60 * 86400 or xbmc.Player().isPlaying():
            return
        depuis = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(absent))
        filtre = {"field": "dateadded", "operator": "after", "value": depuis}
        nf = self.compter("VideoLibrary.GetMovies", filtre)
        ne = self.compter("VideoLibrary.GetEpisodes", filtre)
        texte = message(nf, ne)
        if texte and not xbmc.Player().isPlaying():
            xbmcgui.Dialog().notification("Nouveautés depuis ta dernière visite", texte, xbmcgui.NOTIFICATION_INFO, 7000)

    @staticmethod
    def compter(methode, filtre):
        r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode,
                                                       "params": {"filter": filtre, "limits": {"end": 1}}})))
        return int(((r.get("result") or {}).get("limits") or {}).get("total") or 0)


def message(nf, ne):
    """-> « 3 nouveaux films · 5 épisodes », « 1 nouveau film », « 2 épisodes » ou "" (rien de neuf)."""
    morceaux = []
    if nf:
        morceaux.append("%d nouveau%s film%s" % (nf, "x" if nf > 1 else "", "s" if nf > 1 else ""))
    if ne:
        morceaux.append("%d épisode%s" % (ne, "s" if ne > 1 else ""))
    return " · ".join(morceaux)


def main():
    mon = Accueil()
    etat = {}
    xbmc.log("[plugin.video.mes.demandes] service démarré (1.7.6)", xbmc.LOGINFO)      # lu par scripts/mes-demandes-176-box.py --verifier
    mon.waitForAbort(8)                                 # laisse Kodi finir son démarrage
    while not mon.abortRequested():
        try:
            pause = cycle(etat)
            etat.pop("exception", None)
        except Exception as e:                          # ne jamais planter Kodi ; la même erreur n'est écrite qu'une fois de suite
            if etat.get("exception") != repr(e):
                xbmc.log("[plugin.video.mes.demandes] service : erreur %r" % (e,), xbmc.LOGERROR)
            etat["exception"] = repr(e)
            pause = PAUSE_REPOS
        if mon.waitForAbort(pause):
            break


main()
