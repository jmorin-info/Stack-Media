# -*- coding: utf-8 -*-
"""media-demandes : petit service interne de la pile média (stdlib seule, aucun paquet externe).

 - /webhook/radarr|sonarr : reçoit « Grab » et « Import » des connexions Webhook de Radarr/Sonarr,
   envoie les notifications ntfy (avec affiche) et un toast Kodi (jamais pendant une lecture).
 - /a/<garder|supprimer>/<jeton> : boutons de la notification « Disponible ». Jeton HMAC-SHA256, 7 jours, à usage unique
   (un seul choix par notification). GET = page de confirmation ; POST = exécution.
 - /api/* (jeton porteur) : « Mes demandes » et « Supprimer de la médiathèque » depuis Kodi.

PROTECTION ABSOLUE (supprimer) : seuls les titres AllDebrid du pool sont supprimables. Refus si le dossier du titre n'est pas
sous /data/library/(movies|tv), si le profil est « Local… » (Trident), ou si un fichier n'est pas un lien symbolique vers /mnt/debrid.
Aucun secret n'est journalisé (les jetons sont dans le chemin des requêtes : seule la méthode et l'action sont tracées)."""
import base64, calendar, gzip, hashlib, hmac, ipaddress, json, os, re, secrets, sqlite3, sys, threading, time
import urllib.error, urllib.parse, urllib.request
from http.client import HTTPException   # pwa-bugs-20261222 (le nom « http » est pris par la fonction http() plus bas)
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # python -I n'ajoute pas le dossier du script
import trident   # trident-textes-20261229 : textes « arrivé, fusion possible avec ta copie du Trident » (propositions.json, lecture seule)
import ranger_force   # bouton-ranger-20270102 : « Ranger quand même » : POST /w/ranger-force dépose une demande, la station range
import trident_fusion   # trident-bouton-20261229 : bouton « Fusionner » : POST /w/trident/fusion dépose une demande, la station fusionne (rien n'est exécuté ici)
import dispo   # disponibilité + suggestions (14/12/2026) : module voisin dispo.py
import gouts   # moteur de goûts « Pour toi » (18/12/2026) : module voisin gouts.py (/api/pour-toi, /w/pour-toi, /a/pour-toi*)
import options   # « Regarder maintenant » / « Télécharger », épisodes, tailles et provenance A/H (19/12/2026, portails-20261219)
import seance   # « Séance de la semaine » (19/12/2026, seance-20261219) : /api/seance, /w/seance, /w/seance/v/* (lecture seule du dossier seance)
import tv   # « Lire sur la TV », télécommande, « Quoi de neuf » (19/12/2026, registre-20261219) : /w/tv, /w/tv/etat, /w/nouveautes, /a/tv/*
import mobile   # bloc « Sur ce téléphone » (lot 4 pwa-20261222) : /w/mobile/*
import tvlg   # pwa-tvlg-20261222 : alimentation de la TV LG (/tvlg.js, /w/tv/lg) : dépose une demande, exécutée par scripts/tv-lg.py sur la station
import telecommande   # télécommande complète et « Demander à la TV » (pwa-20261222) : /w/tv/rc, /w/tv/ia, /w/tv/riche, /api/tv/demande
import v102_foyer   # v102-foyer : permissions, invités temporaires, limite d'âge des séries (copies de scripts/lot_foyer/)
import assistant   # « Demande à l'assistant » (assistant-20261219) : /w/assistant, /w/assistant/etat, /api/assistant, /ca-maison.crt
import tls   # HTTPS de la maison, port 8443 du conteneur publié en 8484 (assistant-20261219) : même gestionnaire que le port HTTP
import garder_disque   # « Garder sur le disque » (19/12/2026, rapatriement-20261219) : /api/garder-local*, /w/garder-local* (dépose un ticket, lit l'état ; n'exécute rien)
import tvlumiere   # atmos-tv-20270102 : GET /api/tv/lumiere-atmos et /api/tv/atmos (Lumière et sons, panneau de la box ; lecture seule, jeton)
import techinfo   # techinfo-20261220 : GET /api/qualite/fiche (panneau « Infos techniques » de la box)
import vus   # pwa-vus-20261222 : état vu / non vu (file d'actions, jamais d'écriture Kodi ici), Mes notes (vus.py)
import notes   # notes-20261222 : notes Je n'aime pas / J'aime / J'adore, statut gardé / supprimé, page « Gardés / supprimés » (notes.py)
import reperes   # « Passer l'intro / le récap », « Épisode / film suivant » (19/12/2026, reperes-20261219) : /api/reperes*, /api/suite
try:      # collections-20261219 : collections intelligentes (collec.py) ; rétrospective et santé des fichiers dans Bilan (retro.py)
    import collec, retro
except Exception as _e:    # module absent ou cassé : la page fonctionne sans ces onglets
    collec = retro = None
try:      # lumiere-20261227 (session T5a) : GET /api/sagas-box, écran « Sagas » de la box (lecture seule, filtré Enfants) ; absent = route ignorée
    import sagas_box
except Exception as _e:
    sagas_box = None
try:      # lumiere-20261227 (session T5a) : GET /api/bilan-box, « Mon bilan » sur la box (lecture seule) ; absent = route ignorée
    import bilan_box
except Exception as _e:
    bilan_box = None
import versions   # pwa-versions-20261222 : « Choisir la version » (versions.py) : /w/versions*, /api/versions*, /versions.js
import homecinema   # pwa-suite-20261224 : données home cinéma en lecture seule (/w/home-cinema)
import une     # pwa-suite-20261224 : « À la une » multiple et automatique (/w/une, /api/une)
import journal   # pwa-suite-20261224 : erreurs JavaScript de la page -> journal local (/w/journal-erreur)
import son_lib   # pwa-suite-20261224 : une seule source pour le son (pistes-audio.json)
import monde   # pwa-suite-20261224 : dates mondiales, « Vient de sortir »
import masque   # pwa-suite-20261224 (lot D) : clés d'indexeur masquées ({secret:?})
import gardees   # pwa-suite-20261224 (lot E) : deux versions gardées (versions-gardees.json)
import facon   # pwa-suite-20261224 (lot 5) : « Ma façon de regarder » (réglage par profil)
import intelligence   # pwa-suite-20261224 (lot 2) : « Pourquoi cette version », la suite est prête, journal des décisions, recherche locale
import retour   # pwa-suite-20261224 : « À ton retour » (réglages et essais, cases mémorisées)
import arte   # pwa-suite-20261224 : « Documentaires ARTE » (/w/arte*, lecture des fichiers de la station, demandes déposées)
import images_loc    # pwa-suite-20261224 (lot Accueil) : images locales (/w/img/<nom>.webp, lecture seule), affiches locales
import push      # push-20261225 : notifications de l'application (abonnement par profil et par appareil, préférences) : /w/push/*
import vues    # pwa-suite-20261224 (lot Cohérence) : ce que chaque profil a vu, une seule donnée pour tous les écrans
import memesaga    # pwa-suite-20261224 (lot Recherche) : « Dans la même saga » (/w/meme-saga, lecture seule)
import titres    # pwa-suite-20261224 (lot Recherche) : un titre de la médiathèque est reconnu avant une personne
import filtre_enfants    # pwa-suite-20261224 (lot Cohérence) : filtre commun du profil Enfants sur toute réponse de lecture
import ce_soir    # pwa-suite-20261224 (lot Ce soir) : « Ce soir » (/w/ce-soir) et « Du même réalisateur » (/w/meme-realisateur), lecture seule
import ensemble    # pwa-suite-20261224 (lot À voir ensemble) : liste commune des deux adultes (/w/ensemble)
import sans_commentaires    # vague 3, lot 8 (26/12) : paquets sans commentaires (poids à l'ouverture)
import heures_enfants    # idée C (26/12) : heures permises et « encore un épisode » du profil Enfants (/w/enfants/heures ; rappel, pas un verrou)
import dejavu    # pwa-suite-20261224 (lot Déjà vu) : « Déjà vu » en lot sur une saga (/w/deja-vu)
import gestes    # pwa-suite-20261224 (lot Goûts) : « Pas pour moi », « Tes goûts » (/w/gouts*)
import notifs    # pwa-suite-20261224 (lot Notifications) : centre et « Cette nuit » (/w/notifications, /w/nuit)
import accueil   # pwa-suite-20261224 (lot Accueil) : rayons de l'accueil (/w/accueil, lecture seule)
import sorties_cal   # pwa-suite-20261224 (lot 2) : Sorties (/w/sorties, /w/sorties/agenda.ics, lecture seule)
import mediatheque   # pwa-suite-20261224 (lot 1) : vue « Médiathèque » (/w/mediatheque, lecture seule)
import sante   # pwa-suite-20261224 (lot Épisode et santé) : « Santé de la médiathèque » (/w/sante, lecture seule)
import v102_sante, v102_seance, v102_garder   # v102-sante-seance : note de santé, « Préparer la séance », « À garder ? »
import pistes_titre   # v1.0.2 choix-par-titre : langue et sous-titres retenus par titre
import chaine   # chaine-page-20261228 : « La chaîne, en ce moment » dans le Bilan (/w/chaine, lecture seule)
import progression   # 26/12 (demande jmorin) : arrivée en cours sur la fiche, par film, saison et épisode (/w/progression, lecture seule de la file déjà gardée)
import precedemment   # vague 4 (27/12) : « Précédemment dans… » sur la fiche d'une série en cours (/w/precedemment, lecture seule)
import serie   # pwa-suite-20261224 (lot A) : fiche d'une série, qualité par saison (/w/serie/saisons, lecture seule)
import fiches_cache   # perf-chaine (28/12) : fiche d'un titre sans attendre TMDb (copie sur le disque, relue en arrière-plan)
import series_tele   # lot Télé (26/12) : séries de la télé sans identifiant TMDb (fiche, relevé local)
import versions_ici   # lot Versions (26/12) : choisir entre les fichiers déjà présents (/w/versions-ici)
import choix_alldebrid   # debrid-choix-versions (02/01) : « Versions sur AllDebrid » (/w/choix-alldebrid)
import mes_disques   # lot « Mes disques » (26/12) : copies de ses propres disques déposées sur la station (/w/mes-disques)
import fiche_claire   # vague 4 (27/12) : « Ton fichier » sur la fiche d'un film ou d'un épisode présent (/w/fiche-claire, lecture seule)
import regarder   # pwa-suite-20261224 : « Regarder » et « Versions et qualité » d'un film (/w/regarder/versions, lecture seule)
import recap   # pwa-suite-20261224 : récap « Ton année » (/w/recap, /w/recap/ba/<tmdb>.mp4 : bandes-annonces locales par plages, /recap.js)
import foyer   # pwa-suite-20261224 : profils du foyer (titulaire, second adulte, Enfants…) et profil actif de la TV : /w/profils, /w/tv/profil, /api/tv/profil
import code_profil   # lot code-profil-20270102 : code optionnel par profil adulte (option désactivée par défaut) : /w/profil/code
import portail   # page « Mes demandes » v2 (18/12/2026) : routes /w/vue, /w/vitrine, /w/fiche, /w/chercher, /w/bande-annonce, /w/ba/*
# pwa-qualite-20261223 : heures calmes des notifications (23:00 -> 07:30) : scripts/nuit_calme.py de la station, monté en lecture seule dans
# /opt/media-lib (compose.yaml) ; interrupteur recopié par scripts/demandes-hote-etat.py en /data/nuit-calme.off. Module absent : rien ne change.
try:
    sys.path.insert(0, "/opt/media-lib")
    import nuit_calme
    nuit_calme.INTERRUPTEUR = os.environ.get("NUIT_CALME_INTERRUPTEUR", "/data/nuit-calme.off")
except ImportError:
    nuit_calme = None

E = os.environ
RADARR = (E.get("RADARR_URL", "http://radarr:7878"), E.get("RADARR_API_KEY", ""))
SONARR = (E.get("SONARR_URL", "http://sonarr:8989"), E.get("SONARR_API_KEY", ""))
NTFY_URL, NTFY_TOPIC, NTFY_TOKEN = E.get("NTFY_URL", "http://ntfy:8080"), E.get("NTFY_TOPIC", "media"), E.get("NTFY_TOKEN", "")
KODI_HOTES = [h for h in E.get("KODI_HOTES", "10.0.0.20,10.0.0.21").split(",") if h]
KODI_USER, KODI_PASS = E.get("KODI_USER", ""), E.get("KODI_PASSWORD", "")
SECRET = E["DEMANDES_SECRET"].encode()
API_TOKEN = E["DEMANDES_API_TOKEN"]
WH_USER, WH_PASS = E.get("DEMANDES_WEBHOOK_USER", "webhook"), E["DEMANDES_WEBHOOK_PASSWORD"]
WEB_USER, WEB_PASS = E.get("MEDIA_WEB_USER", ""), E.get("MEDIA_WEB_PASSWORD", "")
# garde (revue 18/12/2026) : une valeur vide ouvrirait l'API, les webhooks ou les liens signés (compare_digest("", "") est vrai)
for _nom, _val, _min in (("DEMANDES_API_TOKEN", API_TOKEN, 32), ("DEMANDES_SECRET", SECRET, 32),
                         ("DEMANDES_WEBHOOK_PASSWORD", WH_PASS, 16), ("MEDIA_WEB_USER", WEB_USER, 1), ("MEDIA_WEB_PASSWORD", WEB_PASS, 1)):
    if len(_val) < _min:
        sys.exit("%s absent ou trop court (%d caractère(s) minimum) : arrêt" % (_nom, _min))
APP = os.path.dirname(os.path.abspath(__file__))
# Profil Enfants (REVUE-CODE I-2, puis décision de jmorin du 19/12/2026 « pas de mdp ») : un FILTRE appliqué côté serveur, plus un verrou.
#  - cookie signé « dprofil » posé quand on passe en Enfants (POST /w/profil) : tant qu'il est là, toutes les routes /w/* de ce navigateur sont
#    traitées en profil Enfants (contenus familiaux, aucune suppression ni action sensible), quel que soit le « profil » envoyé par la page ;
#  - retour à Parent d'un appui (POST /w/profil parent, sans code) ;
#  - en option (hors réseau de la maison seulement) : identifiant web enfants (DEMANDES_WEB_ENFANTS_USER / _PASSWORD) = profil Enfants permanent.
# Accès : aucune identification depuis 10.0.0.0/24 et la station ; identifiants web ailleurs (DEMANDES_RESEAUX_LOCAUX pour changer la liste).
WEB_ENF_USER, WEB_ENF_PASS = E.get("DEMANDES_WEB_ENFANTS_USER", ""), E.get("DEMANDES_WEB_ENFANTS_PASSWORD", "")
_LOCAUX = [ipaddress.ip_network(x.strip()) for x in E.get("DEMANDES_RESEAUX_LOCAUX", "10.0.0.0/24,127.0.0.0/8").split(",") if x.strip()]


def passerelle():
    """Passerelle par défaut du conteneur : tout ce qui vient de la station elle-même (127.0.0.1 publié par docker-proxy) arrive par là."""
    try:
        for l in open("/proc/net/route"):
            c = l.split()
            if c[1] == "00000000" and c[2] != "00000000":
                return ipaddress.ip_address(bytes.fromhex(c[2])[::-1])
    except (OSError, IndexError, ValueError):
        pass
    return None


_PASSERELLE = passerelle()


# audit-securite-20261222 (M-7) : limiteur d'essais Basic hors réseau de la maison : 10 échecs par adresse => refus 5 min (même avec le bon mot de passe). Table bornée (500 adresses).
_ECHECS_WEB = {}


def limiteur_bloque(ip):
    e = _ECHECS_WEB.get(ip)
    return bool(e and e[0] >= 10 and time.time() - e[1] < 300)


def limiteur_echec(ip):
    now = time.time()
    if len(_ECHECS_WEB) >= 500:
        for k in [k for k, v in list(_ECHECS_WEB.items()) if now - v[1] > 300]:
            _ECHECS_WEB.pop(k, None)
        while len(_ECHECS_WEB) >= 500:
            _ECHECS_WEB.pop(min(_ECHECS_WEB, key=lambda k: _ECHECS_WEB[k][1]), None)
    n, t = _ECHECS_WEB.get(ip, (0, 0))
    _ECHECS_WEB[ip] = ((n if now - t <= 300 else 0) + 1, now)


# reprise-20261227 (acces-services-20261226, décision de jmorin « le tailnet n'est pas la maison ») : `tailscale serve` relaie par la station
# (127.0.0.1 -> passerelle Docker) et marque ses requêtes (X-Forwarded-*, Forwarded, Tailscale-*). Une requête de la station ou de la passerelle
# qui porte une de ces marques n'est plus « locale » : identifiants web exigés. Les marques ne peuvent que RETIRER des droits (jamais en donner).
_MARQUES_RELAIS = ("X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto", "Forwarded", "Tailscale-User-Login", "Tailscale-User-Name",
                   "Tailscale-Headers-Info", "Tailscale-App-Capabilities")


def client_local(ip, entetes=None):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    station = a.is_loopback or (_PASSERELLE is not None and a == _PASSERELLE)
    if station and entetes is not None and any(entetes.get(k) is not None for k in _MARQUES_RELAIS):
        return False
    return any(a in n for n in _LOCAUX) or (_PASSERELLE is not None and a == _PASSERELLE)


def cookie_enfants():
    return "enfants." + hmac.new(SECRET, b"profil|enfants", hashlib.sha256).hexdigest()[:32]
STATIQUES = {"/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"), "/sw.js": ("sw.js", "text/javascript"),
             "/icon-192.png": ("icon-192.png", "image/png"), "/icon-512.png": ("icon-512.png", "image/png"),
             "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"), "/favicon.ico": ("icon-192.png", "image/png"),
             "/options.js": ("options.js", "text/javascript"), "/garder.js": ("garder.js", "text/javascript"), "/tv.js": ("tv.js", "text/javascript"), "/remote.js": ("remote.js", "text/javascript")}   # tv.js : registre-20261219   # options.js : portails-20261219
PUBLIC = E.get("DEMANDES_URL_PUBLIQUE", "http://10.0.0.10:8480").rstrip("/")
BIB = E.get("BIBLIOTHEQUE", "/data/library")
BASE_KODI_OK = E.get("KODI_PARTAGE_POOL", "smb://10.0.0.10/media/")   # seules les fiches Kodi de ce partage peuvent être retirées
DB = E.get("DEMANDES_ETAT", "/data/etat.db")
VALIDITE = 7 * 86400
RECENT_JOURS = int(E.get("DEMANDES_RECENT_JOURS", "30"))
VERROU = threading.Lock()


STATIQUES["/assistant.js"] = ("assistant.js", "text/javascript")   # assistant-20261219
STATIQUES["/mobile.js"] = ("mobile.js", "text/javascript")   # lot 4 pwa-20261222 : bloc « Sur ce téléphone »
STATIQUES["/design.js"] = ("design.js", "text/javascript")
STATIQUES["/profils.js"] = ("profils.js", "text/javascript")
STATIQUES["/invites.js"] = ("invites.js", "text/javascript")   # v102-foyer : invités temporaires (second paquet)
STATIQUES["/assistant_plus.js"] = ("assistant_plus.js", "text/javascript")   # v102-assistant : affichage diagnostic, rapport, pourquoi (second paquet)
STATIQUES["/affiche.js"] = ("affiche.js", "text/javascript")
STATIQUES["/regarder.js"] = ("regarder.js", "text/javascript")
STATIQUES["/fiche_claire.js"] = ("fiche_claire.js", "text/javascript")   # vague 4 (27/12) : « Ton fichier »
STATIQUES["/versions_ici.js"] = ("versions_ici.js", "text/javascript")   # lot Versions (26/12) : bloc « Tes versions »
STATIQUES["/choix_alldebrid.js"] = ("choix_alldebrid.js", "text/javascript")   # debrid-choix-versions (02/01) : « Versions sur AllDebrid »
STATIQUES["/qualite_page.js"] = ("qualite_page.js", "text/javascript")   # v102-qualite : « Conseillée », « Ce qui change », regroupement par édition (second paquet)
STATIQUES["/mes_disques.js"] = ("mes_disques.js", "text/javascript")   # lot « Mes disques » (26/12)
STATIQUES["/sorties.js"] = ("sorties.js", "text/javascript")   # pwa-suite-20261224 (lot 2) : Sorties, agenda et mois
STATIQUES["/push.js"] = ("push.js", "text/javascript")   # push-20261225 : Réglages › Notifications
STATIQUES["/memesaga.js"] = ("memesaga.js", "text/javascript")   # pwa-suite-20261224 (lot Recherche)
STATIQUES["/dejavu.js"] = ("dejavu.js", "text/javascript")   # pwa-suite-20261224 (lot Déjà vu)
STATIQUES["/ensemble.js"] = ("ensemble.js", "text/javascript")   # pwa-suite-20261224 (lot À voir ensemble)
STATIQUES["/heures_enfants.js"] = ("heures_enfants.js", "text/javascript")   # idée C (26/12) : heures du profil Enfants
STATIQUES["/heures_enfants_reglage.js"] = ("heures_enfants_reglage.js", "text/javascript")   # intégration vague 3 (27/12) : feuille de réglage, second paquet
STATIQUES["/ou_en_es.js"] = ("ou_en_es.js", "text/javascript")   # intégration vague 3 (27/12) : « Où en es-tu ? » (lot 9, sorti de vus.js), second paquet
STATIQUES["/tv_aide.js"] = ("tv_aide.js", "text/javascript")   # 28/12 : aide (sortie de tv.js), second paquet
STATIQUES["/design_suite.js"] = ("design_suite.js", "text/javascript")   # 28/12 : « Comment faire… » et raccourcis clavier (sortis de design.js), second paquet
STATIQUES["/regarder_feuille.js"] = ("regarder_feuille.js", "text/javascript")   # 28/12 : feuilles « Versions et qualité » et « À choisir » (sorties de regarder.js), second paquet
STATIQUES["/apercu.js"] = ("apercu.js", "text/javascript")   # 28/12 : aperçu à l'appui long, retour haptique (second paquet)
STATIQUES["/affiche_suite.js"] = ("affiche_suite.js", "text/javascript")   # 28/12 : carte home cinéma des Réglages (sortie de affiche.js), second paquet
STATIQUES["/ce_soir.js"] = ("ce_soir.js", "text/javascript")   # pwa-suite-20261224 (lot Ce soir)
STATIQUES["/gestes.js"] = ("gestes.js", "text/javascript")   # pwa-suite-20261224 (lot Goûts)
STATIQUES["/notifs.js"] = ("notifs.js", "text/javascript")   # pwa-suite-20261224 (lot Notifications)
STATIQUES["/accueil.js"] = ("accueil.js", "text/javascript")   # pwa-suite-20261224 (lot Accueil)
STATIQUES["/navigation.js"] = ("navigation.js", "text/javascript")   # pwa-suite-20261224 (lot 1) : barre du bas à cinq entrées, Médiathèque, Demandes
STATIQUES["/horsligne.js"] = ("horsligne.js", "text/javascript")   # vague 3, lots 5 et 6 (26/12) : fiches hors ligne, mesures du téléphone
STATIQUES["/salon.js"] = ("salon.js", "text/javascript")   # idees-vague2-b (26/12) : mode « Salon » (télécommande en grand, /#salon)
STATIQUES["/progression.js"] = ("progression.js", "text/javascript")   # 26/12 : arrivée en cours sur la fiche (progression.py)
STATIQUES["/sante.js"] = ("sante.js", "text/javascript")   # pwa-suite-20261224 (lot Épisode et santé)
STATIQUES["/sante_seance.js"] = ("sante_seance.js", "text/javascript")   # v102-sante-seance (second paquet)
STATIQUES["/chaine.js"] = ("chaine.js", "text/javascript")   # chaine-page-20261228 : « La chaîne, en ce moment » (chaine.py)
STATIQUES["/precedemment.js"] = ("precedemment.js", "text/javascript")   # vague 4 (27/12) : « Précédemment dans… »
STATIQUES["/serie.js"] = ("serie.js", "text/javascript")   # pwa-suite-20261224 (lot A) : fiche d'une série   # pwa-suite-20261224 : « Versions et qualité »
STATIQUES["/ranger_force.js"] = ("ranger_force.js", "text/javascript")   # bouton-ranger-20270102 : « Ranger quand même » (second paquet)
STATIQUES["/prochains.js"] = ("prochains.js", "text/javascript")   # vague 4 (27/12) : prochains épisodes sur la fiche d'une série (prochains.py)
STATIQUES["/demandes.js"] = ("demandes.js", "text/javascript")   # pwa-suite-20261224 (lot Demandes) : groupes de la vue Demandes
STATIQUES["/arte.js"] = ("arte.js", "text/javascript")   # pwa-suite-20261224 : « Documentaires ARTE »
STATIQUES["/retour.js"] = ("retour.js", "text/javascript")   # pwa-suite-20261224 : « À ton retour »
STATIQUES["/vitrine.js"] = ("vitrine.js", "text/javascript")
STATIQUES["/facon.js"] = ("facon.js", "text/javascript")   # pwa-suite-20261224 (lot 5)
STATIQUES["/voyage.js"] = ("voyage.js", "text/javascript")   # pwa-suite-20261224 (lot 5) : « Pour le voyage »
STATIQUES["/lisible.js"] = ("lisible.js", "text/javascript")   # vague 3, lot 11 (26/12) : taille du texte 100 / 115 / 130 %
STATIQUES["/signaler.js"] = ("signaler.js", "text/javascript")   # idees-vague2-a (26/12) : « Signaler un problème » depuis une fiche (retro.py)
STATIQUES["/pistes_titre.js"] = ("pistes_titre.js", "text/javascript")   # v1.0.2 choix-par-titre
STATIQUES["/avatars.js"] = ("avatars.js", "text/javascript")   # 02/01/2027 : photo de profil
STATIQUES["/guide.js"] = ("guide.js", "text/javascript")   # pwa-suite-20261224 (lot 5) : « Ton guide », un par personne
STATIQUES["/intel.js"] = ("intel.js", "text/javascript")   # pwa-suite-20261224 (lot 2) : intelligence de la station   # pwa-suite-20261224 : accueil vitrine
for _n in ("minuteur.js", "bouchons.js", "suite_avant.js", "suite_apres.js"):   # vague 3, lot 8 (26/12) : poids à l'ouverture
    STATIQUES["/" + _n] = (_n, "text/javascript")
STATIQUES["/paquet_suite.js"] = ("paquet_suite.js", "text/javascript")   # pwa-suite-20261224 (lot 4) : scripts chargés après l'ouverture (mémoire)
STATIQUES["/paquet.js"] = ("paquet.js", "text/javascript")   # revue fluidité (1) : servi depuis la mémoire (_versions)   # pwa-suite-20261224 : affichage « cinéma »   # pwa-suite-20261224 : profils du foyer côté page   # design-20261222 : couche de design de la page


# revue-pm-20261219 C-1 : liste blanche de l'en-tête Host (anti DNS rebinding). Sans identifiant depuis le réseau de la maison (décision de jmorin),
# seul le nom par lequel la page est réellement jointe est accepté : une page piégée dont le nom pointe vers la station (rebinding) envoie un autre Host.
# Valeurs vues : 10.0.0.10:8480 (page, add-ons de la box, liens ntfy), https 10.0.0.10:8484 / media.maison:8484 (PWA, micro), 127.0.0.1 / localhost (station),
# demandes:8080 (webhooks Radarr/Sonarr, tuile Homepage) et 127.0.0.1:8080 (contrôle de santé du conteneur). DEMANDES_HOTES_SUPP : ajouts éventuels, séparés par des virgules.
def _hotes():
    h = set()
    for nom in ("10.0.0.10", "127.0.0.1", "localhost", "media.maison"):
        for port in ("8480", "8484"):
            h.add("%s:%s" % (nom, port))
    h.update(("demandes:8080", "media-demandes:8080", "127.0.0.1:8080", "localhost:8080"))
    h.add(urllib.parse.urlsplit(PUBLIC).netloc.lower())
    h.update(x.strip().lower() for x in E.get("DEMANDES_HOTES_SUPP", "").split(",") if x.strip())
    return frozenset(h)


HOTES_OK = _hotes()


def nom_distant(supp=None):
    """Nom complet de la station par Tailscale, d'après DEMANDES_HOTES_SUPP (jamais écrit dans le code : le dépôt est publié) ; "" si absent."""
    for x in (E.get("DEMANDES_HOTES_SUPP", "") if supp is None else supp).split(","):
        n = x.strip().lower().rsplit(":", 1)[0]
        if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+\.ts\.net", n):
            return n
    return ""


def log(m):
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + m, flush=True)


journal.LOG[0] = log   # pwa-suite-20261224


# ---------------------------------------------------------------- état (jetons consommés, journal des suppressions)
def db():
    c = sqlite3.connect(DB, timeout=10)
    c.execute("CREATE TABLE IF NOT EXISTS utilises (nonce TEXT PRIMARY KEY, quand INTEGER, action TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS journal (quand INTEGER, source TEXT, type TEXT, titre TEXT, resultat TEXT)")
    return c


def consommer(nonce, action):
    with VERROU, db() as c:
        c.execute("DELETE FROM utilises WHERE quand < ?", (int(time.time()) - 2 * VALIDITE,))
        try:
            c.execute("INSERT INTO utilises VALUES (?,?,?)", (nonce, int(time.time()), action))
            return True
        except sqlite3.IntegrityError:
            return False


def liberer(nonce):
    with VERROU, db() as c:
        c.execute("DELETE FROM utilises WHERE nonce=?", (nonce,))


def journaliser(source, genre, titre, resultat):
    with VERROU, db() as c:
        c.execute("INSERT INTO journal VALUES (?,?,?,?,?)", (int(time.time()), source, genre, titre, resultat))
    log("journal : %s %s « %s » -> %s" % (source, genre, titre, resultat))


# ---------------------------------------------------------------- jetons signés
def b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def deb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def signer(charge_b64, action):
    return hmac.new(SECRET, ("%s|%s" % (action, charge_b64)).encode(), hashlib.sha256).hexdigest()[:32]


def fabriquer(genre, id_, titre, nonce, action, expire=None):
    charge = b64(json.dumps({"g": genre, "i": id_, "t": titre[:80], "n": nonce, "e": expire or int(time.time()) + VALIDITE},
                            separators=(",", ":"), ensure_ascii=False).encode())
    return "%s.%s" % (charge, signer(charge, action))


def verifier(action, jeton):
    """-> (charge, erreur)"""
    try:
        charge, sig = jeton.rsplit(".", 1)
        if not hmac.compare_digest(sig, signer(charge, action)):
            return None, "lien invalide"
        d = json.loads(deb64(charge))
    except Exception:
        return None, "lien invalide"
    if d.get("e", 0) < time.time():
        return None, "lien expiré (validité 7 jours)"
    return d, None


# ---------------------------------------------------------------- Radarr / Sonarr
class Erreur(Exception):
    """Lot « erreurs et mots » (G1) : une erreur interne porte un CODE DE CAUSE (station, tv, tv_absente, lien, demande, releve, delai) ;
    le texte (code d'état, chemin, nom d'outil) ne sert qu'au journal. Rien de ce texte n'est envoyé au navigateur (dire_erreur)."""
    def __init__(self, message="", cause=""):
        super().__init__(message)
        self.cause = cause


# phrases de plan/maquettes-interface-20261226/etats.html (dictionnaire des phrases d'erreur) : une par cause
CAUSES = {"station": "La médiathèque ne répond pas. Elle redémarre peut-être.",
          "tv": "La lecture n'a pas démarré. La TV est peut-être éteinte.",
          "tv_absente": "La TV du salon est en pause pour l'instant.",
          "lien": "Ce titre ne se lit pas pour l'instant. Il est en cours de réparation.",
          "demande": "La demande n'est pas partie. Rien n'a été enregistré.",
          "releve": "Ce détail n'est pas encore relevé pour ce titre.",
          "delai": "C'est plus long que d'habitude."}
# filet de sécurité : texte qui trahit l'intérieur (code d'état, chemin, nom d'outil, nom d'exception, adresse)
_TECHNIQUE = re.compile(r"HTTP \d|HTTP/|/api/|Kodi|Radarr|Sonarr|Bazarr|Prowlarr|Ombi|AllDebrid|d[ée]brideur|indexeur|release|injoignable \(|illisible sur|"
                        r"[A-Za-z]+(Error|Exception)\b|Errno|\b\d{1,3}(\.\d{1,3}){3}\b|Traceback|://", re.I)


def cause_de(texte):
    """[pur] texte d'une erreur interne -> code de cause, ou "" si le texte est une phrase de la maison (affichable telle quelle)."""
    t = str(texte or "")
    if not _TECHNIQUE.search(t):
        return ""
    if re.search(r"pause d'absence", t):
        return "tv_absente"
    if re.search(r"Kodi|\bTV\b|\bbox\b", t, re.I):
        return "tv"
    if re.search(r"AllDebrid|d[ée]brideur|stream", t, re.I):
        return "lien"
    if re.search(r"timed? ?out|Timeout|délai", t, re.I):
        return "delai"
    return "station"


def dire_erreur(e, ou="", defaut=""):
    """-> (cause, phrase). Le détail part au journal ; l'écran reçoit la phrase de la cause. Une phrase de la maison (sans mot technique) passe telle quelle."""
    cause = getattr(e, "cause", "") or cause_de(e) or defaut
    if not cause:
        return "", str(e)
    log("erreur dite « %s »%s : %s" % (cause, (" sur " + ou) if ou else "", str(e)[:300]))
    return cause, CAUSES.get(cause, CAUSES["station"])


def reponse_erreur(e, ou="", defaut="", cle="message"):
    cause, phrase = dire_erreur(e, ou, defaut)
    r = {"ok": False, cle: phrase}
    if cause:
        r["cause"] = cause
    return r


def propre_sortie(corps):
    """Dernier filet (toutes les routes, tous les modules) : un « message » ou une « erreur » au premier niveau d'une réponse qui porte un mot
    technique est remplacé par la phrase de sa cause ; le texte d'origine va au journal."""
    if not isinstance(corps, dict) or not (corps.get("ok") is False or "erreur" in corps):
        return corps          # seules les réponses d'échec sont relues (un message de réussite peut citer une adresse)
    for k in ("message", "erreur"):
        v = corps.get(k)
        if isinstance(v, str) and v:
            c = cause_de(v)
            if c:
                log("réponse nettoyée (%s) : %s" % (c, v[:300]))
                corps = dict(corps, **{k: CAUSES[c]})
                corps.setdefault("cause", c)
    return corps


class CorpsInvalide(ValueError):
    """pwa-bugs-20261222 : corps de requête absent de forme JSON objet, ou longueur invalide -> 400 (avant : 500 « Erreur interne »)."""


def http(base, chemin, methode="GET", corps=None, entetes=None, delai=30):
    d = None if corps is None else json.dumps(corps).encode()
    r = urllib.request.Request(base + chemin, data=d, method=methode, headers=entetes or {})
    if d is not None:
        r.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(r, timeout=delai) as f:
            t = f.read()
            return json.loads(t) if t else None
    except urllib.error.HTTPError as e:
        raise Erreur("HTTP %s sur %s %s" % (e.code, methode, chemin.split("?")[0]), "station")
    except (urllib.error.URLError, OSError) as e:
        raise Erreur("service injoignable (%s)" % getattr(e, "reason", e), "delai" if isinstance(getattr(e, "reason", e), TimeoutError) else "station")
    except (ValueError, HTTPException) as e:   # pwa-bugs-20261222 : page d'erreur HTML d'un service qui redémarre, réponse tronquée (avant : 500)
        raise Erreur("réponse illisible sur %s %s (%s)" % (methode, chemin.split("?")[0], type(e).__name__), "station")


def arr(genre, chemin, methode="GET", corps=None):
    base, cle = RADARR if genre == "movie" else SONARR
    return http(base, "/api/v3/" + chemin, methode, corps, {"X-Api-Key": cle, "Accept": "application/json"})


def liste_titres(genre):
    return arr(genre, "movie" if genre == "movie" else "series")


def titre_par_id(genre, id_):
    try:
        return arr(genre, ("movie/%s" if genre == "movie" else "series/%s") % int(id_))
    except Erreur:
        return None


def profils(genre):
    return {p["id"]: p["name"] for p in arr(genre, "qualityprofile")}


def fichiers_titre(genre, t):
    if genre == "movie":
        f = t.get("movieFile")
        return [f["path"]] if f and f.get("path") else []
    return [f["path"] for f in arr("tv", "episodefile?seriesId=%d" % t["id"]) if f.get("path")]


def protection(genre, t, noms=None):
    """-> (ok, raison). Refus par défaut : n'autorise que le pool AllDebrid.
    noms : profils de qualité déjà lus (affichage seulement, voir supprimable) ; absent : relus à l'instant (toute suppression réelle)."""
    racine = BIB + ("/movies/" if genre == "movie" else "/tv/")
    chemin = os.path.normpath(t.get("path", "")) + "/"
    if ".." in t.get("path", "") or not chemin.startswith(racine):
        return False, "ce titre n'est pas un titre en streaming (il est sur un disque) : suppression refusée"
    if re.search(r"trident|/var/media", chemin, re.I):
        return False, "chemin Trident ou USB : suppression refusée"
    nom = (profils(genre) if noms is None else noms).get(t.get("qualityProfileId"), "")
    if nom.lower().startswith("local"):
        return False, "profil « %s » (disque Trident) : suppression refusée" % nom
    for p in fichiers_titre(genre, t):
        pn = os.path.normpath(p)
        if not pn.startswith(racine) or re.search(r"trident|/var/media", pn, re.I):
            return False, "un fichier n'est pas en streaming : suppression refusée"
        if not os.path.islink(pn):
            return False, "un fichier n'est pas un lien de lecture (fichier réel) : suppression refusée"
        cible = os.readlink(pn)
        if not cible.startswith("/mnt/debrid/") or re.search(r"trident|/var/media", cible, re.I):
            return False, "un fichier ne pointe pas vers le service de lecture : suppression refusée"
    return True, ""


def trouver(genre, tmdb=None, tvdb=None, imdb=None, id_=None):
    if id_ is not None:
        return titre_par_id(genre, id_)
    for t in liste_titres(genre):
        if tmdb and str(t.get("tmdbId")) == str(tmdb) and tmdb != "0":
            return t
        if genre == "tv" and tvdb and str(t.get("tvdbId")) == str(tvdb) and tvdb != "0":
            return t
        if imdb and t.get("imdbId") and t["imdbId"] == imdb:
            return t
    return None


def libelle(t):
    return "%s (%s)" % (t.get("title", "?"), t["year"]) if t.get("year") else t.get("title", "?")


def affiche(t, large=False):
    for i in t.get("images", []):
        if i.get("coverType") == ("fanart" if large else "poster") and i.get("remoteUrl"):
            u = i["remoteUrl"]
            return u.replace("/original/", "/w780/" if large else "/w500/") if "image.tmdb.org" in u else u
    return ""


# ---------------------------------------------------------------- Kodi
def kodi(methode, params=None):
    if os.path.exists(os.environ.get("BOX_ABSENTE", "/data/box-absente.json")):   # pwa-suite-20261224 : pause d'absence de la box (socle)
        raise Erreur("Kodi injoignable (box en pause d'absence)", "tv_absente")
    auth = "Basic " + base64.b64encode(("%s:%s" % (KODI_USER, KODI_PASS)).encode()).decode()
    derniere = None
    for h in KODI_HOTES:
        try:
            r = urllib.request.Request("http://%s:%s/jsonrpc" % (h, E.get("KODI_PORT", "8080")), method="POST", headers={"Content-Type": "application/json", "Authorization": auth},
                                       data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}}).encode())
            with urllib.request.urlopen(r, timeout=8) as f:
                d = json.loads(f.read())
            if "error" in d:
                raise Erreur("Kodi : %s" % d["error"].get("message", "erreur"), "tv")
            return d.get("result")
        except (urllib.error.URLError, OSError) as e:
            derniere = e
    raise Erreur("Kodi injoignable (%s)" % derniere, "tv")


def kodi_en_lecture():
    try:
        return bool(kodi("Player.GetActivePlayers"))
    except Erreur:
        return True   # en cas de doute : pas de toast


def kodi_toast(titre, message, image="", duree=6000):
    """Notification à l'écran. Jamais pendant une lecture (la notification ntfy reste envoyée)."""
    if kodi_en_lecture():
        return False
    try:
        kodi("GUI.ShowNotification", {"title": titre, "message": message, "displaytime": duree, **({"image": image} if image else {})})
        return True
    except Erreur:
        return False


def kodi_retirer(genre, t):   # remediation-suppression-verrou-kodi : n'est plus appelée par supprimer() (file biblio-file.jsonl)
    """Retrait ciblé de la fiche (VideoLibrary.RemoveMovie/RemoveTVShow). Jamais de Clean global. Seules les fiches du partage « media » (pool)."""
    if genre == "movie":
        res = kodi("VideoLibrary.GetMovies", {"properties": ["uniqueid", "file"]}).get("movies", [])
        cible = [m for m in res if str(m.get("uniqueid", {}).get("tmdb")) == str(t.get("tmdbId")) and m.get("file", "").startswith(BASE_KODI_OK)]
        for m in cible:
            kodi("VideoLibrary.RemoveMovie", {"movieid": m["movieid"]})
    else:
        res = kodi("VideoLibrary.GetTVShows", {"properties": ["uniqueid", "file"]}).get("tvshows", [])
        cible = [s for s in res if s.get("file", "").startswith(BASE_KODI_OK) and (
            str(s.get("uniqueid", {}).get("tvdb")) == str(t.get("tvdbId")) or str(s.get("uniqueid", {}).get("tmdb")) == str(t.get("tmdbId")))]
        for s in cible:
            kodi("VideoLibrary.RemoveTVShow", {"tvshowid": s["tvshowid"]})
    return len(cible)


# ---------------------------------------------------------------- ntfy
def ntfy(titre, message, genre_tags, poster="", actions=None, priorite=3, clic="", suite="", topic=None):
    corps = {"topic": topic or NTFY_TOPIC, "title": titre, "message": message, "tags": genre_tags, "priority": priorite}
    if suite:   # design-20261222 : même suite (sequence_id ntfy) = la notification précédente est REMPLACÉE, pas doublée
        corps["sequence_id"] = suite
    if poster:
        corps["attach"] = poster
        corps["icon"] = poster
    if actions:
        corps["actions"] = actions
    if clic:
        corps["click"] = clic
    try:
        # ia-autour-20261225 : sujets sans téléphone abonné (nuit, essais) : aucun réveil relayé vers ntfy.sh (17 refus « 429 » le 23/12) ;
        # le message reste sur le serveur, à l'identique, pour le bilan du matin. Même règle que lib_commun.entetes_sans_reveil().
        sans_reveil = {"X-UnifiedPush": "1"} if corps["topic"] in ("media-nuit", "media-essai") else {}
        http(NTFY_URL, "/", "POST", corps, dict({"Authorization": "Bearer " + NTFY_TOKEN}, **sans_reveil), 15)
    except Erreur as e:
        log("ntfy : échec (%s)" % e)


# design-20261222 (rafales) : « Téléchargement lancé » et « Disponible » arrivaient en rafale (7 messages en 4 min pour une série,
# un par épisode). Même principe que lib_commun.ntfy (regroupement sur 5 min, commit db8662b), que le conteneur ne peut pas importer
# (scripts/ n'y est pas monté) : par titre et par sorte, les messages d'une fenêtre de 5 min deviennent UNE notification mise à jour
# (sequence_id ntfy), qui liste les épisodes. Mémoire du processus seulement ; un redémarrage ouvre simplement une nouvelle suite.
RAFALE_S = 300
_RAFALES = {}
_RAFALE_VERROU = threading.Lock()


def ntfy_regroupe(sorte, genre, id_, nom, ligne, genre_tags, poster="", actions=None, clic="", tmdb=None):
    """sorte : « Téléchargement lancé » | « Disponible ». ligne : détail d'un événement (épisodes, qualité)."""
    maintenant = time.time()
    # lot A 26/12 (audit B § 2.6 : 75 « Version choisie » en 72 h) : « Version choisie » = UNE suite par jour, tous titres confondus ; chaque envoi
    # remplace le précédent (même sequence_id) et liste les titres du jour. Le bilan, qui garde la dernière version de chaque suite, n'en voit qu'un.
    jour = sorte == "Version choisie"
    # notifications-20261228 (audit session-moonlight, accord de jmorin le 28/12) : une demande re-choisie toutes les 30 min renvoyait le même message
    # « N versions choisies aujourd'hui » (45 envois en 3 jours) et chaque redémarrage ouvrait une nouvelle suite du jour. Désormais une ligne
    # (titre + épisodes + qualité) déjà annoncée dans les 7 derniers jours n'envoie plus rien ; les annonces et la suite du jour sont gardées
    # dans /data/notif-choix.json (NOTIF_CHOIX_ETAT ; survit à un redémarrage). Fichier illisible : mémoire du processus (comportement d'avant).
    # La recherche, le choix et la prise de versions ne sont pas touchés : seul l'envoi de la notification l'est. Code autonome (aucune
    # fonction ni constante de module en plus) : les essais qui extraient ntfy_regroupe seule restent valables.
    import json as _json, os as _os
    choix_f, choix_garde_s = _os.environ.get("NOTIF_CHOIX_ETAT", "/data/notif-choix.json"), 7 * 86400
    etat_choix = {}
    if jour:
        try:
            with open(choix_f, encoding="utf-8") as fh:
                etat_choix = _json.load(fh)
            etat_choix = etat_choix if isinstance(etat_choix, dict) else {}
        except Exception:
            etat_choix = {}
    with _RAFALE_VERROU:
        for k in [k for k, v in _RAFALES.items() if maintenant - v["t"] > (2 * 86400 if k[1] == "jour" else RAFALE_S)]:
            del _RAFALES[k]
        cle = (sorte, "jour", time.strftime("%Y%m%d", time.localtime(maintenant))) if jour else (sorte, genre, id_)
        g = _RAFALES.get(cle)
        if g is None and jour and etat_choix.get("jour") == cle[2] and etat_choix.get("suite") and isinstance(etat_choix.get("lignes"), list):
            g = _RAFALES[cle] = {"suite": str(etat_choix["suite"]), "lignes": [str(x) for x in etat_choix["lignes"]]}   # reprise après redémarrage
        if g is None:
            # bilan-profils-20261224 § 7.7 : le TMDb dans l'identifiant de suite (sequence_id, invisible à l'écran, lu par le bilan)
            g = _RAFALES[cle] = {"suite": ("dem-choix-%s-%s" % (cle[2], secrets.token_hex(4))) if jour else
                                 "dem-%s%s-%s-%s" % ("m" if genre == "movie" else "t", int(tmdb) if str(tmdb or "").isdigit() else 0, secrets.token_hex(4), int(maintenant)), "lignes": []}
        g["t"] = maintenant
        if jour:
            ligne = nom + (((" " if ligne.startswith("(") else " : ") + ligne) if ligne else "")
        if jour:   # notifications-20261228 : une seule notification par demande et par événement
            annonces = {k: v for k, v in (etat_choix.get("annonces") or {}).items() if isinstance(v, (int, float)) and maintenant - v < choix_garde_s}
            if ligne in g["lignes"] or ligne in annonces:
                return
            annonces[ligne] = maintenant
        if ligne and ligne not in g["lignes"]:
            g["lignes"].append(ligne)
        lignes, suite = list(g["lignes"]), g["suite"]
        if jour:
            try:
                tmp = "%s.%d.tmp" % (choix_f, _os.getpid())
                with open(tmp, "w", encoding="utf-8") as fh:
                    _json.dump({"jour": cle[2], "suite": suite, "lignes": lignes, "annonces": annonces}, fh, ensure_ascii=False)
                _os.replace(tmp, choix_f)
            except Exception:
                pass   # état non écrit : la répétition reste arrêtée en mémoire jusqu'au prochain redémarrage
    if jour:
        message = lignes[0] if len(lignes) == 1 else "%d versions choisies aujourd'hui\n%s%s" % (
            len(lignes), "\n".join("• " + x for x in lignes[-12:]), "\n… et %d autre%s plus tôt" % (len(lignes) - 12, "s" if len(lignes) > 13 else "") if len(lignes) > 12 else "")
        if len(lignes) > 1:
            poster, clic = "", ""   # plusieurs titres : ni l'affiche ni la fiche d'un seul
    elif len(lignes) <= 1:
        message = nom + (((" " if lignes[0].startswith("(") else " : ") + lignes[0]) if lignes else "")
        if sorte == "Disponible":
            message = "%s est disponible%s. Tu peux le regarder sur la TV ou sur ton téléphone. Rien à faire." % (
                nom, (" (" + lignes[0] + ")") if lignes else "")   # pwa-design-20261223b (politique notifs-20261223)
    else:
        message = "%s : %d envois\n%s" % (nom, len(lignes), "\n".join("• " + x for x in lignes[-12:]))
    # pwa-qualite-20261223 : pendant les heures calmes, sujet de nuit sans abonnement (repris par le bilan de 07:30) ; en journée, inchangé
    try:
        # pwa-design-20261223b (politique notifs-20261223) : « Version choisie » ne sonne plus (journal du bilan) ; « Disponible » sonne le jour,
        # va au bilan la nuit. nuit_calme.py ancien (sans sujet_page) : comportement d'avant.
        # bilan-profils-20261224 § 7.1 : « Disponible » sur le sujet de celui qui a demandé, s'il est déclaré abonné ; sinon sujet commun (inchangé)
        if nuit_calme and hasattr(nuit_calme, "sujet_demande"):
            sujet = nuit_calme.sujet_demande(sorte, genre, tmdb)
        else:
            sujet = (nuit_calme.sujet_page(sorte) if hasattr(nuit_calme, "sujet_page") else nuit_calme.sujet(urgent=False)) if nuit_calme else None
    except Exception:
        sujet = None
    nuit = bool(sujet) and nuit_calme is not None and sujet == getattr(nuit_calme, "SUJET_NUIT", None)
    ntfy(sorte, message, genre_tags, poster, actions, clic=clic, suite=suite + ("-nuit" if nuit else ""), topic=sujet)


def ntfy_gouts(titre, message, genre_tags, poster="", actions=None, priorite=3, clic="", suite="", topic=None):
    """pwa-design-20261223b (politique notifs-20261223) : « N sorties pour toi » et « Ajouté pour toi » (gouts.py, qui appelle ntfy
    directement) ne sonnent plus : priorité 2 (sans son), et la nuit le sujet de nuit, repris par le bilan de 07:30."""
    try:
        if topic is None and nuit_calme:
            topic = nuit_calme.sujet(urgent=False)
    except Exception:
        topic = None
    ntfy(titre, message, genre_tags, poster, actions, min(priorite, 2), clic, suite, topic)


def actions_disponible(genre, t):
    nonce = secrets.token_hex(8)
    lien = lambda a: "%s/a/%s/%s" % (PUBLIC, a, fabriquer(genre, t["id"], libelle(t), nonce, a))
    # pwa-design-20261223b : « Protéger du ménage » (ex-« Garder » : confondu avec « Garder sur le disque » de la page)
    return [{"action": "http", "label": "Protéger du ménage", "url": lien("garder"), "method": "POST", "clear": True},
            {"action": "http", "label": "Supprimer" if genre == "movie" else "Supprimer la série", "url": lien("supprimer"), "method": "POST", "clear": True}]


def action_tv(genre, t, eps=None):   # registre-20261219 : bouton « ▶ Lire sur la TV » (page de confirmation ; rien ne démarre sans appui)
    try:
        e0 = (eps or [None])[0] if genre == "tv" else None
        if genre == "tv" and not e0:
            return []
        a = tv.action_ntfy(genre, t.get("tmdbId"), libelle(t), e0.get("seasonNumber") if e0 else None, e0.get("episodeNumber") if e0 else None)
        return [a] if a else []
    except Exception as e:
        log("action TV : %r" % (e,))
        return []


# ---------------------------------------------------------------- actions métier
def supprimer(genre, t, source, avec_kodi=True):
    """-> (ok, message). Radarr/Sonarr (fichiers inclus, sans exclusion d'import) puis Kodi (retrait ciblé)."""
    nom = libelle(t)
    ok, raison = protection(genre, t)
    if not ok:
        journaliser(source, genre, nom, "REFUSÉ : " + raison)
        return False, "Refusé pour « %s » : %s." % (nom, raison)
    # on annule d'abord un éventuel téléchargement en cours (sinon il resterait chez AllDebrid / Decypharr)
    for q in file_attente(genre):
        if q.get("movieId" if genre == "movie" else "seriesId") == t["id"]:
            try:
                arr(genre, "queue/%d?removeFromClient=true&blocklist=false" % q["id"], "DELETE")
            except Erreur:
                pass
    fichiers = fichiers_titre(genre, t) if avec_kodi else []   # remediation-suppression-verrou-kodi : relevés AVANT la suppression
    if genre == "movie":
        arr("movie", "movie/%d?deleteFiles=true&addImportExclusion=false" % t["id"], "DELETE")
    else:
        arr("tv", "series/%d?deleteFiles=true&addImportListExclusion=false" % t["id"], "DELETE")
    suite = ""
    if avec_kodi:
        # remediation-suppression-verrou-kodi (27/12) : plus d'écriture directe dans la bibliothèque Kodi (elle ignorait KODI-VERROU et une
        # lecture en cours). Une ligne « Delete » part dans la file biblio-file.jsonl, comme biblio._supprimer : kodi-biblio-file.py la traite
        # sous KODI-VERROU, jamais pendant une lecture (sinon la file attend la minute suivante). Retour arrière : revenir à kodi_retirer ici.
        try:
            file_biblio_retrait(genre, t, fichiers)
            suite = " La fiche disparaîtra de la box dans quelques minutes, jamais pendant un film."
        except OSError as e:
            log("file biblio (suppression) : %r" % (e,))
            suite = " La box n'a pas pu être prévenue : la fiche disparaîtra au prochain nettoyage."
    journaliser(source, genre, nom, "supprimé")
    notes.enregistrer_suppression(genre, t.get("tmdbId"), t.get("title") or nom, t.get("year"), affiche(t), source)   # notes-20261222 : « Supprimé le JJ/MM » + « Le remettre »
    return True, "« %s » supprimé de la médiathèque.%s" % (nom, suite)


def file_attente(genre):
    return (arr(genre, "queue?pageSize=500&includeUnknownMovieItems=false" if genre == "movie" else "queue?pageSize=500") or {}).get("records", [])


def relancer(genre, t):
    racine = BIB + ("/movies/" if genre == "movie" else "/tv/")
    if not (os.path.normpath(t.get("path", "")) + "/").startswith(racine):
        return False, "Ce titre n'est pas en streaming : il ne se gère pas ici."
    cmd = {"name": "MoviesSearch", "movieIds": [t["id"]]} if genre == "movie" else {"name": "SeriesSearch", "seriesId": t["id"]}
    arr(genre, "command", "POST", cmd)
    return True, "Recherche relancée pour « %s »." % libelle(t)


def annuler(genre, t, source="TV"):
    racine = BIB + ("/movies/" if genre == "movie" else "/tv/")
    nom = libelle(t)
    if not (os.path.normpath(t.get("path", "")) + "/").startswith(racine):
        return False, "Ce titre n'est pas en streaming : refusé."
    if genre == "movie" and t.get("hasFile"):
        return False, "« %s » est déjà disponible : utilisez « Supprimer »." % nom
    if genre == "tv" and (t.get("statistics", {}).get("episodeFileCount") or 0) > 0:
        return False, "« %s » a déjà des épisodes : utilisez « Supprimer »." % nom
    for q in file_attente(genre):
        if q.get("movieId" if genre == "movie" else "seriesId") == t["id"]:
            try:
                arr(genre, "queue/%d?removeFromClient=true&blocklist=false" % q["id"], "DELETE")
            except Erreur:
                pass
    if genre == "movie":
        arr("movie", "movie/%d?deleteFiles=false&addImportExclusion=false" % t["id"], "DELETE")
    else:
        arr("tv", "series/%d?deleteFiles=false&addImportListExclusion=false" % t["id"], "DELETE")
    journaliser(source, genre, nom, "demande annulée")
    return True, "Demande annulée : « %s »." % nom


def annuler_partie(t, saison, episode=None, source="TV", simuler=False):
    """Remédiation 27/12 (défaut 3, matrice session-tests) : ne plus attendre une saison ou un épisode d'une série demandée.
    Seuls les épisodes SANS fichier et encore suivis sont touchés : suivi arrêté (episode/monitor), téléchargement en cours retiré
    seulement s'il ne porte que sur eux (un pack qui contient d'autres épisodes reste). Aucun fichier n'est jamais supprimé.
    Saison entière sans aucun fichier : la saison elle-même n'est plus suivie (sinon un épisode ajouté plus tard serait de nouveau attendu).
    simuler (en-tête X-Essai-Navigateur) : tout est lu et compté, rien n'est écrit."""
    nom = libelle(t)
    if not (os.path.normpath(t.get("path", "")) + "/").startswith(BIB + "/tv/"):
        return False, "Cette série n'est pas en streaming : elle ne se gère pas ici."
    liste = [x for x in arr("tv", "episode?seriesId=%d" % t["id"]) or [] if x.get("seasonNumber") == saison and (episode is None or x.get("episodeNumber") == episode)]
    quoi = ("l'épisode %d de la saison %d" % (episode, saison)) if episode is not None else ("la saison %d" % saison)
    if not liste:
        return False, "%s de « %s » n'est pas connu%s." % (quoi[0].upper() + quoi[1:], nom, "" if episode is not None else "e")
    cibles = [x for x in liste if x.get("monitored") and not x.get("hasFile")]
    if not cibles:
        return False, ("Cet épisode est déjà là : rien à arrêter." if episode is not None and liste[0].get("hasFile") else
                       "Rien n'est en attente pour %s : rien à arrêter." % quoi)
    ids = {x["id"] for x in cibles}
    file_ = [q for q in file_attente("tv") if q.get("seriesId") == t["id"]]
    par_dl = {}
    for q in file_:
        par_dl.setdefault(q.get("downloadId") or ("q%s" % q.get("id")), []).append(q)
    a_retirer = [g[0] for g in par_dl.values() if all(q.get("episodeId") in ids for q in g)]   # un seul retrait par téléchargement
    saison_aussi = episode is None and not any(x.get("hasFile") for x in liste)
    n = len(cibles)
    if simuler:
        return True, "Essai : %d épisode%s ne serai%s plus attendu%s (rien n'a été changé)." % (n, "s" if n > 1 else "", "en" if n > 1 else "", "s" if n > 1 else "")
    for q in a_retirer:
        try:
            arr("tv", "queue/%d?removeFromClient=true&blocklist=false" % q["id"], "DELETE")
        except Erreur:
            pass
    arr("tv", "episode/monitor", "PUT", {"episodeIds": sorted(ids), "monitored": False})
    if saison_aussi:
        s2 = arr("tv", "series/%d" % t["id"])
        if any(x.get("seasonNumber") == saison and x.get("monitored") for x in s2.get("seasons") or []):
            for x in s2["seasons"]:
                if x.get("seasonNumber") == saison:
                    x["monitored"] = False
            arr("tv", "series/%d" % t["id"], "PUT", s2)
    journaliser(source, "tv", nom, "plus attendu : %s (%d épisode%s)" % (quoi, n, "s" if n > 1 else ""))
    try:                                                   # contre-examen 27/12 : la fiche relue 1,5 s plus tard doit voir le changement
        options._MEMO.pop("eps:%d" % t["id"], None)
    except Exception:
        pass
    return True, "C'est noté : %s de « %s » ne sera plus téléchargé%s. Ce qui est déjà là reste." % (
        quoi if episode is not None else "%s (%d épisode%s)" % (quoi, n, "s" if n > 1 else ""), nom, "" if episode is not None else "e")


# ---------------------------------------------------------------- « Chercher une meilleure qualité » (15/12/2026)
# Le service ne fait QUE déposer un ticket JSON (/data/ameliorations/<movie|tv>-<id>.json) : la recherche, le choix de la release (strictement
# meilleure, langues conformes, en cache AllDebrid), le changement de profil et l'envoi sont faits sur la station par
# scripts/qualite/ameliorer.py (media-ameliorer.path/.timer). Le service relit les tickets pour la rangée « En cours de téléchargement ».
AMEL = os.path.join(os.path.dirname(DB), "ameliorations")
AMEL_ACTIFS = ("demande", "quota", "envoye")
AMEL_RECENT = 3 * 3600          # un ticket « terminé » reste visible 3 h (« Prêt ! »)
AMEL_FORMATS = ("original", "2160p", "1080p")   # choix de format (02/01) : absent du ticket = « original » (tickets existants inchangés)
CHEMINS_OK = re.compile(r"^/data/(trident/films|trident/series|library/movies|library/tv)/")


def amel_lire():
    sortie = {}
    try:
        noms = os.listdir(AMEL)
    except OSError:
        return sortie
    for n in noms:
        if n.endswith(".json"):
            try:
                with open(os.path.join(AMEL, n), encoding="utf-8") as f:
                    d = json.load(f)
                for k in ("maj", "debut"):   # 25/12 : des tickets portent l'heure en texte (« 1798197612 ») : /w/vue et /w/demandes tombaient en 500
                    if isinstance(d.get(k), str):
                        try:
                            d[k] = float(d[k])
                        except ValueError:
                            d[k] = 0
                sortie[(d.get("genre"), int(d.get("id")))] = d
            except (OSError, ValueError, TypeError):
                continue
    return sortie


def ameliorer(genre, t, saison=None, source="TV", fmt="original"):
    """-> (ok, message). Dépose le ticket ; aucune écriture dans Radarr/Sonarr ici (le script de la station s'en charge, avec ses garde-fous)."""
    nom = libelle(t)
    if fmt not in AMEL_FORMATS:
        return False, "Format de recherche inconnu : rien n'a été demandé."
    if not CHEMINS_OK.match(os.path.normpath(t.get("path", "")) + "/"):
        return False, "« %s » n'est pas dans la médiathèque de la station (disque USB de la box ?) : rien à chercher." % nom
    if genre == "tv" and saison is not None:
        try:
            saison = int(saison)
        except (TypeError, ValueError):
            return False, "Saison invalide."
    else:
        saison = None
    ex = amel_lire().get((genre, t["id"]))
    if ex and ex.get("etat") in AMEL_ACTIFS and time.time() - ex.get("maj", 0) < 36 * 3600:
        return False, "Une recherche de meilleure qualité est déjà en cours pour « %s »." % nom
    os.makedirs(AMEL, exist_ok=True)
    ticket = {"genre": genre, "id": t["id"], "saison": saison, "etat": "demande", "titre": t.get("title", "?"), "format": fmt,
              "message": "Recherche d'une meilleure qualité…", "debut": int(time.time()), "maj": int(time.time()), "faits": []}
    tmp = os.path.join(AMEL, "%s-%d.json.tmp" % (genre, t["id"]))
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ticket, f, ensure_ascii=False)
    os.replace(tmp, os.path.join(AMEL, "%s-%d.json" % (genre, t["id"])))
    _CACHE["t"] = 0
    journaliser(source, genre, nom, "meilleure qualité demandée" + (" (saison %s)" % saison if saison is not None else "")
                + ("" if fmt == "original" else " (%s)" % fmt))
    return True, "Recherche d'une meilleure qualité lancée pour « %s » : suivi dans « En cours de téléchargement »." % nom


def amel_item(genre, t, d, queue, commandes, maintenant):
    """-> (code, texte, progression) d'après le ticket ; None si rien à afficher."""
    etat = d.get("etat")
    if etat == "termine":
        return ("disponible", d.get("message") or "Meilleure qualité disponible", 100) if maintenant - d.get("maj", 0) < AMEL_RECENT else None
    if etat == "echec":   # pwa-suite-20261224 (cohérence, constat 8) : l'échec vient de la station, dit en mots simples (48 h)
        if maintenant - d.get("maj", 0) > 48 * 3600:
            return None
        m = re.search(r"(\d+) prises? marqu", d.get("message") or "")
        cause = ("%s essais refusés : la version n'était pas disponible chez le fournisseur" % m.group(1)) if m else "la version n'a pas pu être récupérée"
        suite = " Nouvel essai plus tard, une saison à la fois." if genre == "tv" else " Nouvel essai plus tard."
        return "echec", "Meilleure qualité : échec (%s).%s Ta version actuelle reste en place." % (cause, suite), 0
    if etat not in AMEL_ACTIFS:
        return None
    if etat == "quota":
        return "attente", "Attente d'un créneau de recherche", 0
    if etat == "envoye":
        if [q for q in queue if q.get("movieId" if genre == "movie" else "seriesId") == t["id"]]:
            code, texte, p = etat_titre(genre, t, queue, commandes, maintenant)
            return code, "Meilleure qualité : " + texte, p
        envoi = d.get("maj") or d.get("debut") or maintenant
        h = time.strftime("%H:%M", time.localtime(envoi))
        if maintenant - envoi > 2 * 3600:
            return "attente", "Meilleure qualité : demandée à %s, rien reçu depuis plus de 2 h" % h, 0
        return "attente", "Meilleure qualité : demandée à %s, en attente du téléchargement" % h, 0
    return "recherche", "Recherche d'une meilleure qualité…", 0


# ---------------------------------------------------------------- « Mes demandes »
# V1-06:debut (18/12/2026) : titre demandé mais pas encore sorti (Radarr isAvailable=False, Sonarr à venir). Texte seulement, codes inchangés.
def _jour_v106(s):
    try:
        return time.strftime("%d/%m/%Y", time.strptime((s or "")[:10], "%Y-%m-%d")) if s else ""
    except ValueError:
        return ""


def pas_sorti_v106(genre, t):
    auj = time.strftime("%Y-%m-%d")
    if genre == "movie":
        if t.get("isAvailable", True) or t.get("hasFile"):
            return None
        cin, vid = (t.get("inCinemas") or "")[:10], (t.get("digitalRelease") or t.get("physicalRelease") or "")[:10]
        if cin and cin <= auj:
            return "Au cinéma (sortie vidéo %s)" % ("le " + _jour_v106(vid) if vid and vid > auj else ": date inconnue")
        p = cin or vid
        return "Pas encore sorti" + (" (le %s)" % _jour_v106(p) if p else "")
    if (t.get("statistics") or {}).get("episodeFileCount"):
        return None
    p = (t.get("firstAired") or t.get("nextAiring") or "")[:10]
    if t.get("status") == "upcoming" or (p and p > auj):
        return "Pas encore sorti" + (" (le %s)" % _jour_v106(p) if p else "")
    return None
# V1-06:fin


# design-20261222 : films dont le fichier est une « version de repli » (instantané publié par scripts/qualite/repli-demandes.py,
# config/qualite n'est pas monté dans le conteneur). Lu au plus une fois par minute ; absent ou illisible = aucun.
_REPLI = {"t": 0, "ids": frozenset()}


def repli_ids():
    if time.time() - _REPLI["t"] > 60:
        _REPLI["t"] = time.time()
        try:
            with open(os.path.join(os.path.dirname(DB), "repli-pwa.json"), encoding="utf-8") as f:
                _REPLI["ids"] = frozenset(int(k) for k, v in (json.load(f).get("films") or {}).items() if v.get("repli"))
        except (OSError, ValueError, AttributeError, TypeError):
            _REPLI["ids"] = frozenset()
    return _REPLI["ids"]


def etat_titre(genre, t, queue, commandes, maintenant):
    """-> (code, texte lisible, progression 0-100)"""
    mine = [q for q in queue if q.get("movieId" if genre == "movie" else "seriesId") == t["id"]]
    ajoute = t.get("added", "")[:19]
    try:
        age = maintenant - calendar.timegm(time.strptime(ajoute, "%Y-%m-%dT%H:%M:%S")) if ajoute else 1e9
    except ValueError:
        age = 1e9
    stats = t.get("statistics", {}) if genre == "tv" else {}
    a_fichier = t.get("hasFile") if genre == "movie" else (stats.get("episodeFileCount") or 0) > 0
    complet = a_fichier if genre == "movie" else (stats.get("episodeCount") and stats.get("episodeFileCount") == stats.get("episodeCount"))
    if mine:
        q = mine[0]
        st, ts = q.get("status", ""), q.get("trackedDownloadState", "")
        if st == "delay":
            return "attente", "Attente d'une meilleure version (délai 30 min)", 0
        if st in ("failed",) or ts in ("failed", "failedPending"):
            return "echec", "Téléchargement en échec", 0
        if ts == "importBlocked" or st == "warning":
            return "bloque", "Bloqué : la station a besoin d'un coup de main", 0
        if st == "downloadClientUnavailable":
            return "echec", "Client de téléchargement indisponible", 0
        if ts in ("importPending", "importing", "importFailed") or st == "completed":
            # chaine-page-20261228 : rangement arrêté (avertissement de la file depuis plus de 30 min, ou rangement qui dure) : dit « bloqué », avec la raison
            bl = next((x for x in (progression.blocage(m_, maintenant) for m_ in mine) if x), None)
            if bl:
                return "bloque", progression.phrase_blocage(bl), 0
            return "import", "Import en cours", 99
        tot = sum(x.get("size", 0) for x in mine)
        reste = sum(x.get("sizeleft", 0) for x in mine)
        p = int(100 * (tot - reste) / tot) if tot else 0
        return "telechargement", "Téléchargement %d %%" % p, p
    if complet:
        return "disponible", "Disponible", 100
    if genre == "tv" and a_fichier:
        # V1-06 : saisons surveillées dont des épisodes sont diffusés mais aucun fichier trouvé
        manq = sum(1 for se in t.get("seasons") or [] if se.get("seasonNumber") and se.get("monitored")
                   and (se.get("statistics") or {}).get("episodeCount") and not (se.get("statistics") or {}).get("episodeFileCount"))
        return "partiel", ("Partiel : %d saison%s introuvable%s · " % (manq, "s" if manq > 1 else "", "s" if manq > 1 else "") if manq else "") + \
            "%d/%d épisodes disponibles" % (stats.get("episodeFileCount", 0), stats.get("episodeCount", 0)), 100 * stats.get("episodeFileCount", 0) // max(1, stats.get("episodeCount", 1))
    ps = pas_sorti_v106(genre, t)            # V1-06 : « Au cinéma » / « Pas encore sorti » au lieu de « Introuvable » (code inchangé)
    if ps:
        return ("introuvable" if t.get("monitored") else "pause"), ps, 0
    if not t.get("monitored"):
        return "pause", "Non surveillé (en pause)", 0
    actives = [c for c in commandes if c.get("status") in ("queued", "started")
               and ((t["id"] in (c.get("body", {}).get("movieIds") or [])) if genre == "movie" else c.get("body", {}).get("seriesId") == t["id"])]
    if actives or age < 300:
        return "recherche", "En recherche", 0
    return "introuvable", "Pas encore trouvé", 0   # design-20261222 : texte court ; l'explication (essais 12 h / repli 24 h) est derrière le (i) de la page


def _meta_fr(genre, t):
    """Audit E10 : titre et résumé français de la fiche (cache de dispo seulement, aucune requête) ; {} sinon."""
    try:
        return dispo.lire("meta", "%s:%d" % ("movie" if genre == "movie" else "tv", int(t.get("tmdbId") or 0)), 30 * 86400) or {}
    except Exception:
        return {}


ETAPES = ["Recherche", "Attente meilleure version", "En route vers chez toi", "Disponible"]   # lot II (maquette, choix 7)
ETAPE_DE = {"recherche": 0, "introuvable": 0, "pause": 0, "attente": 1, "telechargement": 2, "import": 2, "echec": 2, "bloque": 2, "disponible": 3, "partiel": 3}
_VIT = {}          # (genre, id de file) -> (instant, sizeleft, vitesse lissée o/s)
_PROT = {}         # (genre, id, nb fichiers) -> (instant, résultat)
_CACHE = {"t": 0, "v": []}


def duree(sec):
    sec = int(sec)
    if sec < 90:
        return "%d s" % sec
    if sec < 5400:
        return "%d min" % round(sec / 60)
    return "%d h %02d" % (sec // 3600, (sec % 3600) // 60)


def vitesse_reste(genre, mine, maintenant):
    """-> (octets/s ou 0, secondes restantes ou None) d'après la file d'attente (Radarr/Sonarr parlent à Decypharr/AllDebrid)."""
    v, reste_total = 0.0, 0
    for q in mine:
        cle = (genre, q.get("id"))
        sl = q.get("sizeleft", 0) or 0
        reste_total += sl
        prec = _VIT.get(cle)
        if prec and maintenant - prec[0] >= 2:
            inst = max(0.0, (prec[1] - sl) / (maintenant - prec[0]))
            lisse = inst if prec[2] == 0 else 0.5 * inst + 0.5 * prec[2]
            _VIT[cle] = (maintenant, sl, lisse)
            v += lisse
        elif prec:
            v += prec[2]
        else:
            _VIT[cle] = (maintenant, sl, 0.0)
    secondes = None
    for q in mine:                       # temps restant annoncé par le client (Decypharr) en priorité
        tl = q.get("timeleft")
        if tl and re.fullmatch(r"(\d+\.)?\d+:\d\d:\d\d", tl):
            j, _, hms = tl.rpartition(".")
            h, m, sec = [int(x) for x in hms.split(":")]
            secondes = max(secondes or 0, int(j or 0) * 86400 + h * 3600 + m * 60 + sec)
    if secondes is None and v > 0 and reste_total:
        secondes = reste_total / v
    return v, secondes


# chaine-page-20261228 : le bouton « Supprimer » de Mes demandes n'est qu'un AFFICHAGE (toute suppression repasse par protection(), relue à
# l'instant). Avant : toutes les 60 s, pour CHAQUE titre arrivé de la liste, un appel « profils de qualité » et, par série, la liste de ses fichiers
# (mesuré le 28/12 : 32 titres arrivés -> 0,7 à 0,9 s d'attente sur /w/vue une fois par minute, tant que la page est ouverte). Désormais : profils lus
# une fois par minute pour toute la liste, réponse gardée 10 min par titre (la clé change dès que le nombre de fichiers change), oubliée à toute écriture.
TTL_PROT = 600
_PROFILS_VUS = {}


def profils_gardes(genre):
    c = _PROFILS_VUS.get(genre)
    if c and time.time() - c[0] < 60:
        return c[1]
    v = profils(genre)
    _PROFILS_VUS[genre] = (time.time(), v)
    return v


def supprimable(genre, t):
    cle = (genre, t["id"], (t.get("statistics") or {}).get("episodeFileCount"), bool(t.get("hasFile")))
    c = _PROT.get(cle)
    if c and time.time() - c[0] < TTL_PROT:
        return c[1]
    try:
        ok, _ = protection(genre, t, profils_gardes(genre))
    except Exception:
        ok = False
    _PROT[cle] = (time.time(), ok)
    if len(_PROT) > 400:
        for k in [k for k, v in list(_PROT.items()) if time.time() - v[0] > TTL_PROT]:
            _PROT.pop(k, None)
    return ok


def gardes():
    with VERROU, db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS gardes (genre TEXT, id INTEGER, quand INTEGER, PRIMARY KEY (genre, id))")
        return {(g, i) for g, i in c.execute("SELECT genre, id FROM gardes")}


def garder(genre, id_):
    with VERROU, db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS gardes (genre TEXT, id INTEGER, quand INTEGER, PRIMARY KEY (genre, id))")
        c.execute("INSERT OR REPLACE INTO gardes VALUES (?,?,?)", (genre, id_, int(time.time())))


SIMU = os.path.join(os.path.dirname(DB), "simulation.json")


def simulation():
    """Outil de test (14/12/2026) : si /data/simulation.json existe, ses entrées s'ajoutent à la liste (faux téléchargements pour essayer
    l'affichage sur la TV). Absent = aucun effet. Format : liste d'objets {type,id,titre,annee,tmdb,code,progres,reste_s,vitesse,poster,...}."""
    try:
        with open(SIMU, encoding="utf-8") as f:
            faux = json.load(f)
    except (OSError, ValueError):
        return []
    sortie = []
    for x in faux if isinstance(faux, list) else []:
        try:
            code = x.get("code", "telechargement")
            etape = ETAPE_DE.get(code, 0)
            ligne = " > ".join(("[B]%s[/B]" % n if i == etape else n) for i, n in enumerate(ETAPES))
            detail = []
            if code == "telechargement":
                if x.get("vitesse"):
                    detail.append("%.1f Mo/s" % x["vitesse"])
                if x.get("reste_s") is not None:
                    detail.append("reste %s" % duree(x["reste_s"]))
            base = {"type": "movie", "id": 99000, "titre": "Essai", "annee": None, "etat": x.get("etat") or code, "code": code, "progres": 0, "etape": etape,
                    "etapes": ETAPES, "etapes_txt": ligne, "vitesse": 0, "reste_s": None, "tmdb": None, "tvdb": None, "poster": "", "fanart": "",
                    "resume": "(demande simulée pour essai)", "ajoute": time.time(), "supprimable": False, "garde": False}
            base.update(x)
            if code == "telechargement" and not x.get("etat"):
                base["etat"] = "Téléchargement %d %%" % base["progres"] + (" · " + " · ".join(detail) if detail else "")
            sortie.append(base)
        except Exception:
            continue
    return sortie


# pwa-suite-20261224 : listes complètes Radarr / Sonarr (5,7 Mo pour Radarr) gardées 60 s pour « En cours » (avant : relues toutes les 2 s,
# ≈ 1,4 Go/h demandés à Radarr pendant que la page est ouverte, plan/OPTIMISATION-20261223.md § 4). La file et les commandes (petites) restent
# relues à chaque calcul (progression, vitesse) ; tout POST reçu (action de la page, webhook Radarr / Sonarr : ajout, import) vide ce cache.
TTL_TITRES = 60
_TITRES = {}


_TITRES_L = {"movie": threading.Lock(), "tv": threading.Lock()}


# chaine-page-20261228 : une liste périmée depuis peu est servie TOUT DE SUITE et relue en fond (un seul fil par genre). Avant : toutes les 60 s, la
# requête qui tombait sur la liste périmée attendait la relecture complète (mesuré le 28/12 : 0,9 à 1,5 s sur /w/vue et /w/demandes, 40 ms sinon).
# Une écriture (action de la page, webhook) vide toujours le cache (oublier_titres) : la lecture suivante est alors directe, comme avant, et une
# relecture de fond commencée avant l'écriture n'est pas gardée. Station injoignable : la liste d'avant sert 3 min au plus, puis l'erreur revient.
TTL_TITRES_VIEUX = 180
_TITRES_FOND = {}      # genre -> instant du dernier lancement d'une relecture de fond (une à la fois, 15 s entre deux essais)


def _titres_relire(genre, vu):
    try:
        v = liste_titres(genre)
        with _TITRES_L[genre]:
            if _TITRES.get(genre) is vu:      # ni vidé ni remplacé entre-temps
                _TITRES[genre] = (time.time(), v)
    except Exception as e:
        log("titres(%s) : relecture de fond : %s" % (genre, e))
    finally:
        _TITRES_FOND[genre] = -abs(_TITRES_FOND.get(genre, 0))      # négatif : terminé (l'instant reste, pour l'écart de 15 s)


def titres_demandes(genre):
    """Liste Radarr/Sonarr gardée 60 s, UN SEUL appel à la fois par genre (revue fluidité 24/12 : dispo.py passe aussi par ici ;
    avant, deux caches et des appels simultanés : ~1,5 Go/h lus sur Radarr)."""
    c = _TITRES.get(genre)
    maintenant = time.time()
    if c and maintenant - c[0] < TTL_TITRES:
        return c[1]
    if c and maintenant - c[0] < TTL_TITRES_VIEUX and genre in _TITRES_L:
        f = _TITRES_FOND.get(genre, 0)
        if f <= 0 and maintenant - abs(f) >= 15:
            _TITRES_FOND[genre] = maintenant
            threading.Thread(target=_titres_relire, args=(genre, c), daemon=True, name="titres-" + genre).start()
        return c[1]
    with _TITRES_L.get(genre) or threading.Lock():
        c = _TITRES.get(genre)
        if c and time.time() - c[0] < TTL_TITRES:
            return c[1]
        v = liste_titres(genre)
        _TITRES[genre] = (time.time(), v)
        return v


def oublier_titres():
    _TITRES.clear()
    _PROT.clear()          # chaine-page-20261228 : une écriture (action, webhook d'import) : « Supprimer » est recalculé
    _PROFILS_VUS.clear()
    _CACHE["t"] = 0


def trident_texte(genre, t, mine, maintenant):
    """{court, detail} pour un titre bloqué au rangement qui touche le Trident, None sinon (profil Enfants : le filtre commun ne laisse pas passer ces demandes)."""
    bl = next((x for x in (progression.blocage(m_, maintenant) for m_ in mine) if x), None)
    chemins = [t.get("path"), (t.get("movieFile") or {}).get("path") if isinstance(t.get("movieFile"), dict) else None]
    ids = [q.get("downloadId") for q in mine]
    tr = trident.texte(genre, t.get("id"), ids, any(isinstance(c, str) and "trident" in c.lower() for c in chemins), (bl or {}).get("depuis_s"))
    return trident_fusion.completer(tr, genre, t.get("id"), ids)   # trident-bouton-20261229 : « fusion » {dl, bouton, etat, libelle, raison} si l'unité est installée


def demandes():
    maintenant = time.time()
    if maintenant - _CACHE["t"] < 2:
        return _CACHE["v"]
    sortie = []
    gard = gardes()
    for genre in ("movie", "tv"):
        try:
            titres = titres_demandes(genre)
            queue = file_attente(genre)
            commandes = arr(genre, "command") or []
        except Erreur as e:
            log("demandes(%s) : %s" % (genre, e))
            continue
        racine = BIB + ("/movies/" if genre == "movie" else "/tv/")
        ids_file = {q.get("movieId" if genre == "movie" else "seriesId") for q in queue}
        ameliorations = {i: d for (g, i), d in amel_lire().items() if g == genre}
        for t in titres:
            amel = ameliorations.get(t["id"])
            amel_res = amel_item(genre, t, amel, queue, commandes, maintenant) if amel else None
            if not amel_res and not (os.path.normpath(t.get("path", "")) + "/").startswith(racine):
                continue
            try:
                ajoute = calendar.timegm(time.strptime(t.get("added", "")[:19], "%Y-%m-%dT%H:%M:%S"))
            except ValueError:
                ajoute = 0
            recent = maintenant - ajoute < RECENT_JOURS * 86400
            if not (recent or t["id"] in ids_file or amel_res or (genre == "movie" and t["id"] in ranger_force.films())):
                continue
            if amel_res:
                code, texte, p = amel_res
                ajoute = max(ajoute, amel.get("debut", 0))
            else:
                code, texte, p = etat_titre(genre, t, queue, commandes, maintenant)
            mine = [q for q in queue if q.get("movieId" if genre == "movie" else "seriesId") == t["id"]]
            vit, reste = (vitesse_reste(genre, mine, maintenant) if code == "telechargement" else (0, None))
            detail = []
            if code == "telechargement":
                if vit > 0:
                    detail.append("%.1f Mo/s" % (vit / 1048576))
                if reste is not None:
                    detail.append("reste %s" % duree(reste))
            etape = ETAPE_DE.get(code, 0)
            ligne = " > ".join(("[B]%s[/B]" % n if i == etape else n) for i, n in enumerate(ETAPES))
            sortie.append({"type": genre, "id": t["id"], "titre": _meta_fr(genre, t).get("titre") or t.get("title", "?"), "annee": t.get("year"),
                           "etat": texte + (" · " + " · ".join(detail) if detail else ""), "code": code, "progres": p, "etape": etape,
                           "etapes": ETAPES, "etapes_txt": ligne, "vitesse": round(vit / 1048576, 2), "reste_s": None if reste is None else int(reste),
                           "tmdb": t.get("tmdbId"), "tvdb": t.get("tvdbId"), "poster": affiche(t), "fanart": affiche(t, True),
                           "resume": (_meta_fr(genre, t).get("resume") or t.get("overview") or "")[:400], "ajoute": ajoute,
                           "supprimable": code in ("disponible", "partiel") and supprimable(genre, t),
                           "garde": (genre, t["id"]) in gard, "amelioration": bool(amel_res),
                           # chaine-page-20261228 : pourquoi c'est bloqué, en quelques mots (« le nom du fichier n'est pas reconnu, depuis 12 h »)
                           "blocage": next((progression.phrase_blocage(x, True) for x in (progression.blocage(m_, maintenant) for m_ in mine) if x), "") if code == "bloque" else "",
                           # trident-textes-20261229 : titre du Trident arrivé mais bloqué au rangement : {court, detail} lus dans propositions.json (None sinon)
                           "trident": trident_texte(genre, t, mine, maintenant) if code == "bloque" else None,
                           # design-20261222 : « À venir » (pas encore sorti en vidéo / au cinéma) distinct de « Pas encore trouvé » ;
                           # « Version de repli » : fichier pris par scripts/qualite/repli-demandes.py, une meilleure est recherchée
                           "a_venir": code in ("introuvable", "pause") and not amel_res and bool(pas_sorti_v106(genre, t)),
                           # bouton-ranger-20270102 : fichier déjà sur AllDebrid, mis de côté (pas sorti, copie de salle) : le propriétaire décide
                           "ranger_force": ranger_force.info(t["id"]) if genre == "movie" and code in ("introuvable", "pause", "recherche") else None,
                           "repli": genre == "movie" and t["id"] in repli_ids()})
    sortie.extend(simulation())
    sortie.sort(key=lambda x: -x["ajoute"])
    _CACHE.update(t=maintenant, v=sortie[:60])
    for k in [k for k, v in _VIT.items() if maintenant - v[0] > 600]:
        del _VIT[k]
    return _CACHE["v"]


# ---------------------------------------------------------------- profil de qualité automatique (animation) : 13/12/2026
# Animation + langue originale japonaise -> profil « Anime » (sauf demande du profil Enfants -> « Animation MULTi », 18/12/2026) ;
# Animation + autre langue (hors français) -> « Animation MULTi » ;
# sinon inchangé. Jamais sur un titre en profil « Local… » ni hors du pool AllDebrid. Appelé à l'ajout (MovieAdded / SeriesAdd) et,
# en secours, au premier Grab d'un titre NEUF (sans fichier, ajouté depuis moins de 24 h) : les titres anciens ne sont jamais touchés.
PROFIL_ANIME = {"movie": E.get("PROFIL_ANIME_FILMS", "Anime VO"), "tv": E.get("PROFIL_ANIME_SERIES", "Anime VO (MULTi/VOSTFR)")}
PROFIL_ANIMATION = E.get("PROFIL_ANIMATION", "Animation MULTi")
# V1-14 / B1-07 (18/12/2026) : un titre ajouté dans un profil HORS Recyclarr (génériques Any, SD, HD-720p, HD-1080p, Ultra-HD… :
# aucun format noté, pas de mise à niveau ; choisi par erreur dans « Options avancées » d'une demande Ombi administrateur ou
# à l'ajout manuel) passe au profil VO par défaut. « Local… » n'est jamais touché. Noms modifiables par variables d'environnement.
PROFIL_VO = {"movie": E.get("PROFIL_VO_FILMS", "2160p Remux VO"), "tv": E.get("PROFIL_VO_SERIES", "WEB-DL 2160p VO")}
PROFILS_RECYCLARR = {
    "movie": set(filter(None, E.get("PROFILS_RECYCLARR_FILMS", "2160p Remux VO|1080p Bluray/WEB VO|2160p Bluray/WEB VO|Animation MULTi|Anime VO").split("|"))),
    "tv": set(filter(None, E.get("PROFILS_RECYCLARR_SERIES", "WEB-DL 2160p VO|WEB-DL 1080p VO|Anime VO (MULTi/VOSTFR)|Animation MULTi").split("|")))}
PROFIL_VERROU = threading.Lock()


def profil_cible(genre, t):
    """-> nom du profil voulu, ou None (inchangé)."""
    if not ({str(g).lower() for g in (t.get("genres") or [])} & {"animation", "anime"}):
        return None
    langue = ((t.get("originalLanguage") or {}).get("name") or "").strip().lower()
    if not langue or langue == "french":
        return None
    return PROFIL_ANIME[genre] if langue == "japanese" else PROFIL_ANIMATION


def origine_enfants(genre, t):
    """Finitions 18/12/2026 : titre demandé par le profil Enfants ? Étiquette « enfants » (posée par la page 8480, profil Enfants)
    ou demande Ombi du compte « enfants » (non refusée) pour ce titre. En cas de doute (Ombi injoignable) : non."""
    try:
        if any(x.get("label") == "enfants" and x["id"] in (t.get("tags") or []) for x in arr(genre, "tag") or []):
            return True
    except Erreur:
        pass
    try:
        if genre == "movie":
            for d in dispo.ombi("/api/v1/Request/movie") or []:
                if str(d.get("theMovieDbId")) == str(t.get("tmdbId")) and not d.get("denied") and \
                        ((d.get("requestedUser") or {}).get("userName") or "").lower() == "enfants":
                    return True
        else:
            for p in dispo.ombi("/api/v1/Request/tv") or []:
                if not ((t.get("tmdbId") and str(p.get("externalProviderId")) == str(t.get("tmdbId"))) or
                        (t.get("tvdbId") and str(p.get("tvDbId")) == str(t.get("tvdbId")))):
                    continue
                if any(((c.get("requestedUser") or {}).get("userName") or "").lower() == "enfants" and not c.get("denied")
                       for c in p.get("childRequests") or []):
                    return True
    except Exception as e:
        log("origine enfants : Ombi illisible (%s)" % type(e).__name__)
    return False


def marquer_anime(genre, t):
    """Animé japonais : série de type « Anime » (numérotation absolue) + étiquette « anime » (réserve l'indexeur Nyaa.si aux animés). Modifie t (PUT par l'appelant)."""
    if genre == "tv":
        t["seriesType"] = "anime"
    etiq = next((x["id"] for x in arr(genre, "tag") if x.get("label") == "anime"), None)
    if etiq is None:
        etiq = arr(genre, "tag", "POST", {"label": "anime"})["id"]
    if etiq not in (t.get("tags") or []):
        t["tags"] = sorted(set(t.get("tags") or []) | {etiq})


def titre_neuf(genre, t):
    if genre == "movie":
        if t.get("hasFile"):
            return False
    elif (t.get("statistics") or {}).get("episodeFileCount"):
        return False
    try:
        return time.time() - calendar.timegm(time.strptime(t.get("added", "")[:19], "%Y-%m-%dT%H:%M:%S")) < 86400
    except ValueError:
        return False


def profil_auto(genre, id_, source, grab=False):
    """-> texte de résultat ; commence par « corrigé » si le profil a été changé (et la recherche relancée)."""
    with PROFIL_VERROU:
        try:
            t = titre_par_id(genre, id_)
            if not t:
                return "titre introuvable"
            noms = profils(genre)
            actuel = noms.get(t.get("qualityProfileId"), "")
            if actuel.lower().startswith("local"):
                return "profil Local : inchangé"
            racine = BIB + ("/movies/" if genre == "movie" else "/tv/")
            if not (os.path.normpath(t.get("path", "")) + "/").startswith(racine):
                return "pas en streaming : inchangé"
            cible = profil_cible(genre, t)
            if cible == PROFIL_ANIME[genre] and origine_enfants(genre, t):
                cible = PROFIL_ANIMATION      # animé japonais demandé par le profil Enfants : on garde la VF (MULTi), pas « Anime VO »
            if not cible and actuel not in PROFILS_RECYCLARR[genre] | {PROFIL_VO[genre], PROFIL_ANIME[genre], PROFIL_ANIMATION}:
                cible = PROFIL_VO[genre]      # V1-14 : profil générique hors Recyclarr (ex. « Ultra-HD ») -> profil VO
            if cible and cible == actuel:
                if cible == PROFIL_ANIME[genre] and (genre == "tv" and t.get("seriesType") != "anime" or not any(
                        x["label"] == "anime" and x["id"] in (t.get("tags") or []) for x in arr(genre, "tag"))):
                    marquer_anime(genre, t)
                    arr(genre, ("movie/%d" if genre == "movie" else "series/%d") % t["id"], "PUT", t)
                    journaliser(source, genre, libelle(t), "type Anime + étiquette « anime » posés")
                return "déjà conforme"
            if not cible:
                return "inchangé"
            if grab and not titre_neuf(genre, t):
                return "titre ancien : inchangé"
            nouvel = next((i for i, n in noms.items() if n == cible), None)
            if nouvel is None:
                log("profil automatique : profil « %s » introuvable dans %s" % (cible, genre))
                return "profil %s introuvable" % cible
            t["qualityProfileId"] = nouvel
            if cible == PROFIL_ANIME[genre]:
                marquer_anime(genre, t)
            arr(genre, ("movie/%d" if genre == "movie" else "series/%d") % t["id"], "PUT", t)
            suite = ""
            sans_fichier = (not t.get("hasFile")) if genre == "movie" else not (t.get("statistics") or {}).get("episodeFileCount")
            if t.get("monitored") and sans_fichier:
                for q in file_attente(genre):          # un Grab déjà parti avec l'ancien profil est retiré (sans liste noire)
                    if q.get("movieId" if genre == "movie" else "seriesId") == t["id"]:
                        try:
                            arr(genre, "queue/%d?removeFromClient=true&blocklist=false" % q["id"], "DELETE")
                        except Erreur:
                            pass
                relancer(genre, t)
                suite = " + recherche relancée"
            journaliser(source, genre, libelle(t), "profil « %s » -> « %s »%s" % (actuel, cible, suite))
            return "corrigé : %s -> %s%s" % (actuel, cible, suite)
        except Erreur as e:
            log("profil automatique : échec (%s)" % e)
            return "échec (%s)" % e


# ---------------------------------------------------------------- webhooks Radarr / Sonarr
def sur_webhook(genre, d):
    ev = d.get("eventType", "")
    if ev == "Test":
        return "test ok"
    try:                                   # V1-08 : file de la bibliothèque Kodi (traitée sur la station par scripts/kodi-biblio-file.py)
        file_biblio_v108(genre, ev, d)
    except Exception as e:
        log("file bibliothèque : %r" % (e,))
    if ev in ("MovieAdded", "SeriesAdd"):
        t0 = d.get("movie") if genre == "movie" else d.get("series")
        return ("ajout : " + profil_auto(genre, t0["id"], "ajout")) if t0 and "id" in t0 else "ignoré"
    t = d.get("movie") if genre == "movie" else d.get("series")
    if not t or "id" not in t:
        return "ignoré"
    complet = titre_par_id(genre, t["id"]) or t
    nom = libelle(complet)
    poster = affiche(complet)
    if ev == "Grab":
        if profil_auto(genre, t["id"], "premier-grab", grab=True).startswith("corrigé"):
            return "grab annulé (profil corrigé, recherche relancée)"
        rel = d.get("release", {})
        q = rel.get("quality", "")
        det = ""
        if genre == "tv":
            eps = d.get("episodes", [])
            det = ", ".join("S%02dE%02d" % (e.get("seasonNumber", 0), e.get("episodeNumber", 0)) for e in eps[:4]) + (" …" if len(eps) > 4 else "")
        ligne = ("%s%s" % (det, " (%s)" % q if q else "")).strip()   # design-20261222 : regroupé par titre (une notification mise à jour)
        ntfy_regroupe("Version choisie", genre, t["id"], nom, ligne,   # pwa-design-20261223b : ex-« Téléchargement lancé » ; « Télécharger » = sur ce téléphone seulement (glossaire), mot de la frise de suivi
                      ["inbox_tray"], poster, clic=lien_fiche(genre, complet.get("tmdbId")), tmdb=complet.get("tmdbId"))
        return "grab notifié"
    if (genre == "movie" and ev == "Download") or (genre == "tv" and ev == "ImportComplete"):
        if d.get("isUpgrade"):
            return "mise à niveau ignorée"
        det = ""
        if genre == "tv":
            eps = d.get("episodes", [])
            det = ", ".join("S%02dE%02d" % (e.get("seasonNumber", 0), e.get("episodeNumber", 0)) for e in eps[:4]) + (" …" if len(eps) > 4 else "")
        ok, _ = protection(genre, complet)
        acts = (actions_disponible(genre, complet) if ok else []) + action_tv(genre, complet, d.get("episodes") if genre == "tv" else None)   # registre-20261219
        ntfy_regroupe("Disponible", genre, t["id"], nom, det, ["white_check_mark"], poster, acts or None, clic=lien_fiche(genre, complet.get("tmdbId")), tmdb=complet.get("tmdbId"))   # design-20261222 : regroupé
        kodi_toast("Disponible", nom, poster)
        return "import notifié" + ("" if ok else " (sans boutons : titre sur un disque)")
    return "ignoré"


# ---------------------------------------------------------------- V1-08:debut (18/12/2026) : bibliothèque Kodi par événement
# Import, mise à niveau ou renommage dans Radarr/Sonarr -> une ligne dans /data/biblio-file.jsonl (chemins Arr). Le traitement (regroupement
# par dossier sur 60 s, suspendu pendant une lecture ou sous KODI-VERROU, retrait de l'ancienne fiche, scan du seul dossier, report de l'état
# vu et de la reprise) est fait sur la station par scripts/kodi-biblio-file.py. Retour arrière : retirer ce bloc et l'appel dans sur_webhook.
FILE_BIBLIO = os.path.join(os.path.dirname(DB), "biblio-file.jsonl")
# rotation-file-kodi v2 (27/12/2026, défaut 5 de la matrice d'audit) : au-delà de FILE_BIBLIO_MAX octets, la file pleine devient
# biblio-file.jsonl.1 par UN SEUL os.replace, et seulement si .1 est libre (réservé par O_EXCL : jamais écrasé). D'autres processus de
# la station ajoutent à la file sans ce VERROU (arrivee-disques.py, kodi-rattrapage.py, kodi-biblio-file.py) et le lecteur la prend par
# os.replace(f, f.traitement) : le renommage étant atomique, chaque ajout tombe soit dans l'ancien fichier (devenu .1 ou .traitement),
# soit dans le nouveau ; rien n'est jamais supprimé ici. .1 encore présent (pas encore repris par kodi-biblio-file.py, qui le reprend à
# chaque passage) : pas de rotation, la file continue de grossir (une ligne de journal), rien n'est écrasé.
FILE_BIBLIO_MAX = 4194304
FILE_BIBLIO_PLEINE = [0]                    # instant de la dernière ligne de journal « .1 occupé » (une par heure au plus)


def _tourner_file_biblio():
    """Appelée sous VERROU. -> True si la file a été tournée vers .1."""
    try:
        if os.path.getsize(FILE_BIBLIO) <= FILE_BIBLIO_MAX:
            return False
    except OSError:
        return False
    cible = FILE_BIBLIO + ".1"
    try:
        os.close(os.open(cible, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666))   # réservation : échoue si .1 existe
    except FileExistsError:
        if time.time() - FILE_BIBLIO_PLEINE[0] > 3600:
            FILE_BIBLIO_PLEINE[0] = time.time()
            log("file bibliothèque : %s pas encore repris, la file continue de grossir (rien n'est écrasé)" % os.path.basename(cible))
        return False
    try:
        os.replace(FILE_BIBLIO, cible)      # atomique : remplace la réservation vide, ne touche à aucune donnée
        return True
    except FileNotFoundError:               # file prise par le lecteur entre-temps : on rend la réservation si elle est restée vide
        try:
            if os.path.getsize(cible) == 0:
                os.unlink(cible)
        except OSError:
            pass
        return False


def file_biblio_v108(genre, ev, d):
    if ev not in ("Download", "Rename", "ImportComplete"):
        return
    t = (d.get("movie") if genre == "movie" else d.get("series")) or {}
    dossier = t.get("folderPath") or t.get("path") or ""
    nouveaux, anciens = [], [x.get("path") for x in d.get("deletedFiles") or [] if x.get("path")]
    for k in ("movieFile", "episodeFile"):
        if (d.get(k) or {}).get("path"):
            nouveaux.append(d[k]["path"])
    for x in d.get("episodeFiles") or []:
        if x.get("path"):
            nouveaux.append(x["path"])
    for x in (d.get("renamedMovieFiles") or []) + (d.get("renamedEpisodeFiles") or []):
        if x.get("path"):
            nouveaux.append(x["path"])
        if x.get("previousPath"):
            anciens.append(x["previousPath"])
    if not dossier:
        return
    ligne = {"t": int(time.time()), "genre": genre, "ev": ev, "tmdb": t.get("tmdbId"), "dossier": dossier, "nouveaux": nouveaux, "anciens": anciens,
             "upgrade": bool(d.get("isUpgrade"))}
    with VERROU:
        _tourner_file_biblio()
        fd = os.open(FILE_BIBLIO, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o666)
        try:                                # une ligne entière en un seul write (O_APPEND) : jamais de ligne coupée ni mêlée
            os.write(fd, (json.dumps(ligne, ensure_ascii=False) + "\n").encode("utf-8"))
        finally:
            os.close(fd)


def file_biblio_retrait(genre, t, fichiers):
    """remediation-suppression-verrou-kodi : ligne « Delete » (même format que biblio._supprimer) ; retrait fait par kodi-biblio-file.py."""
    ligne = {"t": int(time.time()), "genre": genre, "ev": "Delete", "tmdb": t.get("tmdbId"), "dossier": t.get("path") or "",
             "nouveaux": [], "anciens": list(fichiers or []), "upgrade": False}
    with VERROU:
        _tourner_file_biblio()
        fd = os.open(FILE_BIBLIO, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o666)
        try:                                # une ligne entière en un seul write (O_APPEND) : jamais de ligne coupée ni mêlée
            os.write(fd, (json.dumps(ligne, ensure_ascii=False) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
# ---------------------------------------------------------------- V1-08:fin


# ---------------------------------------------------------------- V1-04:debut (18/12/2026) : chemin Arr d'un titre et signalements
# Logique « Lire » en 4 niveaux de plugin.video.stream.alldebrid (SPEC-PRODUIT § 3.4) : quand le fichier d'une fiche Kodi est inaccessible,
# l'add-on demande ici le fichier ACTUEL connu de Radarr/Sonarr (correspondance tmdb/saison/épisode, jamais par chemin). Lecture seule des *arr.
# /api/biblio/signaler (POST) note « ancienne fiche -> nouveau fichier » dans /data/biblio-signalements.jsonl pour la file de la bibliothèque (V1-08).
# Retour arrière : retirer ce bloc et les deux lignes « V1-04 » des routes (copie d'avant : sauvegardes/mise-en-oeuvre-20261218/V1-kodi-*/serveur.py.avant-v1-04).
ARR_VERS_KODI = (("/data/library/movies/", "smb://10.0.0.10/media/movies/"), ("/data/library/tv/", "smb://10.0.0.10/media/tv/"),
                 ("/data/trident/films/", "smb://10.0.0.10/trident/films/"), ("/data/trident/series/", "smb://10.0.0.10/trident/series/"))
_SERIES_V104 = {"t": 0, "v": []}
SIGNALEMENTS = os.path.join(os.path.dirname(DB), "biblio-signalements.jsonl")


def chemin_kodi(p):
    for a, k in ARR_VERS_KODI:
        if p.startswith(a):
            return k + p[len(a):]
    return ""


def series_v104():
    if time.time() - _SERIES_V104["t"] > 60:
        _SERIES_V104["v"], _SERIES_V104["t"] = liste_titres("tv"), time.time()
    return _SERIES_V104["v"]


def api_chemin(genre, tmdb, s=None, e=None):
    """-> {ok, connu, chemin (Kodi), sorti, date, surveille, titre}."""
    r = {"ok": True, "connu": False, "chemin": "", "sorti": None, "date": "", "surveille": False, "titre": ""}
    if genre == "movie":
        res = arr("movie", "movie?tmdbId=%d" % int(tmdb)) or []
        t = res[0] if res else None
        if not t:
            return r
        f = t.get("movieFile") or {}
        r.update(connu=True, titre=libelle(t), surveille=bool(t.get("monitored")), sorti=bool(t.get("isAvailable")),
                 date=(t.get("digitalRelease") or t.get("physicalRelease") or "")[:10], cinema=(t.get("inCinemas") or "")[:10],
                 chemin=chemin_kodi(f.get("path") or ""))   # V1-05 : date = sortie vidéo ; cinema = sortie en salle
        return r
    t = next((x for x in series_v104() if str(x.get("tmdbId")) == str(tmdb)), None)
    if not t:
        return r
    r.update(connu=True, titre=libelle(t), surveille=bool(t.get("monitored")))
    if s is None or e is None:
        return r
    eps = arr("tv", "episode?seriesId=%d&seasonNumber=%d" % (t["id"], int(s))) or []
    ep = next((x for x in eps if int(x.get("episodeNumber", -1)) == int(e)), None)
    if not ep:
        return r
    quand = ep.get("airDateUtc") or ""
    r.update(surveille=bool(ep.get("monitored")), date=quand[:10],
             sorti=bool(quand) and quand <= time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    if ep.get("hasFile") and ep.get("episodeFileId"):
        f = arr("tv", "episodefile/%d" % int(ep["episodeFileId"])) or {}
        r["chemin"] = chemin_kodi(f.get("path") or "")
    return r


def signaler_v104(c):
    ligne = {k: c.get(k) for k in ("type", "tmdb", "s", "e", "ancien", "nouveau")}
    if ligne["type"] not in ("movie", "tv", "episode") or not str(ligne["tmdb"] or "").isdigit():
        raise ValueError("type ou tmdb invalide")
    ligne["t"] = int(time.time())
    with VERROU:
        if os.path.exists(SIGNALEMENTS) and os.path.getsize(SIGNALEMENTS) > 1048576:
            os.replace(SIGNALEMENTS, SIGNALEMENTS + ".1")
        with open(SIGNALEMENTS, "a", encoding="utf-8") as f:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
    return {"ok": True}
# ---------------------------------------------------------------- V1-04:fin


def lien_fiche(genre, tmdb):
    """Notification touchée : la fiche du titre dans la page (jamais un outil d'administration) ; sans numéro connu : l'accueil."""
    t = str(tmdb or "")
    return PUBLIC + ("/#fiche/%s/%s" % ("movie" if genre == "movie" else "tv", t) if re.fullmatch(r"[1-9]\d{0,8}", t) else "/")


# ---------------------------------------------------------------- HTTP
PAGE = """<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Médiathèque</title><body style="font-family:system-ui;max-width:30em;margin:2em auto;padding:0 1em"><h2>%s</h2><p>%s</p>%s</body></html>"""


# pwa-flux-20261223:debut — requêtes relayées par media-porte (point d'entrée stable 8480 / 8484 ; config/porte/app/porte.py).
# La porte transmet l'adresse réelle du client dans X-Porte-Client « ip;tls;horodatage;signature » (HMAC, clé dérivée de DEMANDES_SECRET :
# secrets/porte.env la contient déjà dérivée, la porte ne connaît pas DEMANDES_SECRET). Sans signature valide (2 min) : en-tête ignoré, l'adresse
# reste celle de la connexion TCP (adresse de la porte, hors réseau de la maison => identifiants exigés). Jamais d'autre en-tête de confiance.
PORTE_CLE = hmac.new(SECRET, b"porte|v1", hashlib.sha256).hexdigest().encode()
_ACTIFS = [0]
_ACTIFS_LOCK = threading.Lock()


def porte_signer(*morceaux):
    return hmac.new(PORTE_CLE, "|".join(str(x) for x in morceaux).encode(), hashlib.sha256).hexdigest()[:32]


def porte_client(h):
    v = h.headers.get("X-Porte-Client")
    octets = h.headers.get("X-Porte-Octets") == "1"
    for k in ("X-Porte-Client", "X-Porte-Octets"):
        del h.headers[k]
    if not v:
        return
    try:
        ip, tls_, t, sig = v.split(";")
        ipaddress.ip_address(ip)
        ok = abs(time.time() - int(t)) < 120 and hmac.compare_digest(sig.encode(), porte_signer("client", ip, tls_, int(t)).encode())
    except (ValueError, TypeError):
        ok = False
    if not ok:
        log("porte : en-tête client refusé")
        return
    h.client_address = (ip, 0)
    h._porte = True
    h._porte_octets = octets
# pwa-flux-20261223:fin


# pwa-suite-20261224 (revue fluidité) : versions calculées et non tenues à la main
def empreinte(b):
    return hashlib.sha1(b).hexdigest()[:10]


_VERS = {"cle": None, "page": b"", "sw": b""}
_VERS_L = threading.Lock()


def _versions():
    """page.html : chaque src="/x.js?v=…" reçoit l'empreinte du fichier ; sw.js : CACHE = "<nom>-<empreinte de la page versionnée>".
    Recalculé quand un fichier change (date et taille), sinon gardé."""
    noms = ["page.html", "sw.js"] + sorted(set(re.findall(r'src="/([a-z_]+\.js)\?v=', open(os.path.join(APP, "page.html"), encoding="utf-8").read())))
    cle = []
    for n in noms:
        try:
            st = os.stat(os.path.join(APP, n)); cle.append((n, st.st_mtime_ns, st.st_size))
        except OSError:
            cle.append((n, 0, 0))
    cle = tuple(cle)
    with _VERS_L:
        if _VERS["cle"] == cle:
            return _VERS
        page = open(os.path.join(APP, "page.html"), encoding="utf-8").read()
        page = page.replace('<meta name="nom-distant" content="">', '<meta name="nom-distant" content="%s">' % nom_distant(), 1)   # liens-20261226

        def rv(m):
            try:
                return 'src="/%s?v=%s"' % (m.group(1), empreinte(open(os.path.join(APP, m.group(1)), "rb").read()))
            except OSError:
                return m.group(0)
        page = re.sub(r'src="/([a-z_]+\.js)\?v=[^"]*"', rv, page)
        paquet = b""
        # vague 3, lot 8 (26/12) : commentaires retirés des deux paquets (en mémoire seulement ; DEMANDES_PAQUET_NU=0 : tels quels)
        nu = sans_commentaires.nettoyer if E.get("DEMANDES_PAQUET_NU", "1") == "1" else (lambda b: b)
        if E.get("DEMANDES_PAQUET", "1") == "1":
            # revue fluidité (1) : les scripts qui se suivent en fin de page (options.js … design.js) servis en UN fichier, même ordre
            ms = list(re.finditer(r'<script src="/([a-z_]+\.js)\?v=[^"]*"></script>', page))
            ms = [m for m in ms if m.group(1) != "profils.js"]
            if len(ms) > 1:
                entre = page[ms[0].start():ms[-1].end()]
                reste = re.sub(r'<script src="/[a-z_]+\.js\?v=[^"]*"></script>|<!--.*?-->|\s+', "", entre, flags=re.S)
                if not reste:
                    morceaux = []
                    for m in ms:
                        try:
                            morceaux.append(nu(open(os.path.join(APP, m.group(1)), "rb").read()))
                        except OSError:
                            morceaux = []
                            break
                    if morceaux:
                        paquet = b"\n;\n".join(morceaux)
                        page = page[:ms[0].start()] + '<script src="/paquet.js?v=%s"></script><!-- %s -->' % (empreinte(paquet), " ".join(m.group(1) for m in ms)) + page[ms[-1].end():]
        suite = b""
        if E.get("DEMANDES_PAQUET", "1") == "1":
            # pwa-suite-20261224 (lot 4) : ce qui n'est pas la vitrine (Bilan, récap, assistant, ARTE, « À ton retour ») arrive après
            # l'ouverture : un second fichier chargé une fois la page affichée, même ordre ; sans le paquet, les balises restent normales
            ms = list(re.finditer(r'<script data-plus-tard src="/([a-z_]+\.js)\?v=[^"]*"></script>', page))
            morceaux = []
            for m in ms:
                try:
                    morceaux.append(nu(open(os.path.join(APP, m.group(1)), "rb").read()))
                except OSError:
                    morceaux = []
                    break
            if morceaux:
                suite = b"\n;\n".join(morceaux)
                for m in reversed(ms):
                    page = page[:m.start()] + page[m.end():]
                i = page.rfind("</body>")
                # lot 8 : window.suiteTot (bouchons.js) le demande tout de suite si un geste en a besoin avant « load » ; une seule fois
                charge = ('<script>(function(){var f=0;function go(){if(f)return;f=1;var s=document.createElement("script");s.src="/paquet_suite.js?v=%s";'
                          's.onerror=function(){if(window.suiteEchec)window.suiteEchec()};document.body.appendChild(s)}window.suiteTot=go;'
                          'if(document.readyState==="complete")setTimeout(go,0);else addEventListener("load",function(){setTimeout(go,0)})})()</script><!-- %s -->'
                          % (empreinte(suite), " ".join(m.group(1) for m in ms)))
                page = page[:i] + charge + page[i:] if i >= 0 else page + charge
        page = page.encode()
        sw = open(os.path.join(APP, "sw.js"), encoding="utf-8").read()
        sw = re.sub(r'const CACHE = "([a-z0-9-]+)"', lambda m: 'const CACHE = "%s-%s"' % (m.group(1), empreinte(page)), sw, count=1).encode()
        _VERS.update(cle=cle, page=page, sw=sw, paquet=paquet, suite=suite)
        return _VERS


def paquet_scripts():
    return _versions().get("paquet") or b""


def paquet_suite():
    return _versions().get("suite") or b""


# revue client 29/12 (n° 4) : /paquet.js?v=X et /paquet_suite.js?v=X rendent le paquet d'empreinte X : celui du moment, ou l'un des derniers servis
# depuis le lancement (une page ouverte avant une mise en service charge encore son second paquet) ; X inconnu : None, et la route répond 404
# plutôt que de mêler deux versions (le service worker rangeait le paquet neuf sous l'ancienne adresse). Sans ?v= : le paquet du moment.
_PAQ_ANC, _PAQ_ANC_L = {}, threading.Lock()


def paquet_selon(chemin, v):
    b = paquet_scripts() if chemin == "/paquet.js" else paquet_suite()
    if not v:
        return b
    with _PAQ_ANC_L:
        e = next((k for k, x in _PAQ_ANC.items() if x is b), None)
        if e is None and b:
            e = empreinte(b)
            _PAQ_ANC[e] = b
            while len(_PAQ_ANC) > 6:
                del _PAQ_ANC[next(iter(_PAQ_ANC))]
        return b if v == e else _PAQ_ANC.get(v)


_STAT = {}


def lire_statique(f):
    """revue fluidité (14) : contenu d'un fichier statique gardé tant que sa date ne change pas (même objet : gzip et empreinte mémorisés)."""
    ch = os.path.join(APP, f)
    st = os.stat(ch)
    c = _STAT.get(ch)
    if c and c[0] == (st.st_mtime_ns, st.st_size):
        return c[1]
    b = open(ch, "rb").read()
    _STAT[ch] = ((st.st_mtime_ns, st.st_size), b)
    return b


_ZIP = {}

# revue de code (13) : Content-Security-Policy. Sources relevées dans le code de la page (page.html, *.js, sw.js, seance.py, gouts.py) :
# - script-src : 'self' (scripts, paquets, sw.js : worker-src retombe sur script-src) + l'empreinte sha256 de CHAQUE script en ligne de la page
#   HTML servie, calculée ici sur le contenu réellement envoyé (page versionnée, chargeur du second paquet, page Séance) : aucun 'unsafe-inline',
#   aucun gestionnaire on*= (ceux d'arte.js sont devenus des écouteurs), aucun eval ni new Function ;
# - img-src : 'self' (images locales, logos, ARTE), data: (icônes SVG en ligne des feuilles de style), https: (affiches et fonds venus des
#   services : TMDb, TheTVDB, fanart… adresses données par Sonarr, Radarr, Ombi : liste ouverte, gardée large) ;
# - connect-src : 'self' (tous les fetch de la page sont relatifs) + TMDb et TheTVDB : le service worker relit ces affiches par fetch() (sw.js),
#   et sa politique est celle de la réponse /sw.js ;
# - non restreints (aucun default-src) : style-src (styles en ligne), media-src (bandes-annonces locales), frame-src (YouTube sans cookie),
#   manifest-src, font-src.
CSP_BASE = "frame-ancestors 'self'; base-uri 'self'; object-src 'none'; form-action 'self'"
CSP_SOURCES = "img-src 'self' data: https:; connect-src 'self' https://image.tmdb.org https://artworks.thetvdb.com"
_CSP_MEMO = {}


def empreintes_scripts(b):
    """Sources « 'sha256-…' » des scripts en ligne d'une page HTML (octets UTF-8). Mémorisé pour le même objet (page versionnée)."""
    m = _CSP_MEMO.get(id(b))
    if m and m[0] is b:
        return m[1]
    vus_ = []
    for x in re.findall(rb"<script(?![^>]*\bsrc\s*=)[^>]*>(.*?)</script\s*>", b, re.S | re.I):
        x = x.replace(b"\r\n", b"\n").replace(b"\r", b"\n")   # le parseur HTML ramène les fins de ligne à LF avant l'empreinte
        e = "'sha256-%s'" % base64.b64encode(hashlib.sha256(x).digest()).decode()
        if e not in vus_:
            vus_.append(e)
    r = " ".join(vus_)
    if len(_CSP_MEMO) >= 64:
        _CSP_MEMO.clear()
    _CSP_MEMO[id(b)] = (b, r)
    return r


def csp(empreintes=""):
    return "%s; script-src 'self'%s; %s" % (CSP_BASE, (" " + empreintes) if empreintes else "", CSP_SOURCES)


def page_versionnee():
    return _versions()["page"]


def sw_versionne():
    return _versions()["sw"]


class H(BaseHTTPRequestHandler):
    server_version = "media-demandes"
    protocol_version = "HTTP/1.1"
    timeout = 30      # revue-pm M-4 : une connexion muette ne garde plus un fil indéfiniment

    def send_response(self, code, message=None):
        """audit-securite 22/12/2026 : en-têtes de sécurité sur TOUTE réponse (aucune route n'a à les poser). revue de code (13) : script-src,
        img-src et connect-src (voir CSP_SOURCES) ; les scripts en ligne d'une page HTML sont autorisés par leur empreinte (posée par envoyer)."""
        super().send_response(code, message)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Content-Security-Policy", csp(self.__dict__.pop("_csp_empreintes", "")))   # moonlight-suivis-20261228 : form-action et Referrer-Policy : repris de Moonlight 4.0.0 (Skolven), plugin.video.moonlight/resources/lib/lum/web.py, l. 155-219 ; 'self' ici, 'none' chez eux
        self.send_header("Referrer-Policy", "same-origin")   # moonlight-suivis-20261228 (same-origin, contre-examen session-page) : aucune adresse de la page n'est transmise aux sites tiers (liens TMDb, YouTube « voir sur… »)
        self.send_header("Permissions-Policy", "geolocation=(), camera=(), payment=()")

    def parse_request(self):   # pwa-flux-20261223 : adresse réelle du client transmise (signée) par media-porte
        ok = super().parse_request()
        if ok:
            porte_client(self)
        return ok

    def handle(self):   # pwa-flux-20261223 : requêtes en cours, pour l'arrêt propre (SIGTERM)
        with _ACTIFS_LOCK:
            _ACTIFS[0] += 1
        try:
            super().handle()
        finally:
            with _ACTIFS_LOCK:
                _ACTIFS[0] -= 1

    def log_message(self, fmt, *a):
        seg = self.path.split("/")
        # pwa-suite-20261224 : les écritures gardent leurs deux premiers segments (« POST /w/profil ») : la garde des essais sait alors les attribuer
        deux = seg[1:2] == ["a"] or (self.command != "GET" and seg[1:2] == ["w"])
        # pwa-suite-20261224 : une écriture sans l'en-tête des essais (X-Essai-Navigateur) vient d'un autre client (jmorin) : marquée « autre-client »
        qui = "" if self.command in ("GET", "HEAD") else (" essai" if self.headers.get("X-Essai-Navigateur") == "1" else " autre-client")
        log("%s /%s %s%s" % (self.command, "/".join(seg[1:3]).split("?")[0] if deux else (seg[1] if len(seg) > 1 else ""), a[1] if len(a) > 1 else "", qui))

    def envoyer(self, code, corps, type_="application/json", cache=None):
        if cache is None and code == 200 and type_ == "text/javascript" and self.command == "GET" and isinstance(corps, bytes):
            v = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("v", [""])[0]
            if v and v == empreinte(corps):   # pwa-suite-20261224 : URL à empreinte = contenu figé : cache long et immuable
                cache = "public, max-age=31536000, immutable"
        """pwa-20261222 : gzip (texte > 1 Ko), ETag + 304 pour la page, les scripts, le manifeste et les images ; les données (JSON) restent no-store."""
        if type_ == "application/json" and not isinstance(corps, bytes):
            if self.command == "GET" and self.path.startswith("/w/"):
                corps = filtre_enfants.filtrer(self, corps)
                corps = images_loc.localiser(corps)   # lot Accueil : affiches et fonds LOCAUX partout où la station les a (repli : adresse d'origine)
            corps = propre_sortie(masque.masquer(corps))   # pwa-suite-20261224 (lot D) : aucune valeur de clé dans une réponse ; lot « erreurs et mots » : aucun texte technique
        b = corps if isinstance(corps, bytes) else (json.dumps(corps, ensure_ascii=False).encode() if type_ == "application/json" else corps.encode())
        statique = code == 200 and self.command == "GET" and type_ in ("text/html", "text/javascript", "application/manifest+json", "image/png")
        if type_ == "text/html":   # revue de code (13) : empreintes posées AVANT le 304 aussi (un 304 met à jour les en-têtes gardés, dont la CSP)
            self._csp_empreintes = empreintes_scripts(b)
        if cache is None:
            cache = ("public, max-age=604800" if type_ == "image/png" else "no-cache") if statique else "no-store"
        mz = _ZIP.get(id(b)) if statique else None
        if mz and mz[0] is b:      # revue fluidité (14) : empreinte et gzip déjà calculés pour ce contenu
            etag, gz = mz[1], mz[2]
        else:
            etag, gz = ('"%s"' % hashlib.sha1(b).hexdigest()[:20] if statique else None), None
        if etag and self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", cache)
            self.send_header("Connection", "close")
            self.end_headers()
            return
        zip_ok = len(b) > 1024 and type_ in ("text/html", "text/javascript", "application/json", "application/manifest+json", "application/x-ndjson") \
            and "gzip" in (self.headers.get("Accept-Encoding") or "")
        if zip_ok:
            brut = b
            b = gz if gz is not None else gzip.compress(b, 6, mtime=0)
            if statique and gz is None and len(_ZIP) < 128:
                _ZIP[id(brut)] = (brut, etag, b)
        try:
            self._envoyer_octets(code, b, type_, cache, etag, zip_ok)
        except OSError:      # pwa-bugs-20261222 : client parti avant la réponse (onglet fermé, lecteur, sonde) : rien à envoyer, pas de trace
            self.close_connection = True
            self._coupe = True

    def _envoyer_octets(self, code, b, type_, cache, etag, zip_ok):
        self.send_response(code)
        self.send_header("Content-Type", type_ + "; charset=utf-8" if not type_.startswith("image/") else type_)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", cache)
        if etag:
            self.send_header("ETag", etag)
        self.send_header("Vary", "Accept-Encoding")
        if zip_ok:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b)

    def page(self, code, titre, texte, bouton=""):
        self.envoyer(code, PAGE % (titre, texte, bouton), "text/html")

    def corps_json(self, brut=False, maxi=65536):
        if hasattr(self, "_corps"):
            c = self._corps
        else:
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise CorpsInvalide("longueur")
            if n < 0 or n > maxi:      # audit-securite 22/12/2026 : une longueur négative faisait lire jusqu'à la fin du flux
                raise CorpsInvalide("longueur")
            try:
                c = json.loads(self.rfile.read(n) or b"{}") if n else {}
            except ValueError:       # pwa-bugs-20261222 : JSON illisible (UnicodeDecodeError et JSONDecodeError en héritent) -> 400
                raise CorpsInvalide("json")
            if not isinstance(c, dict):     # pwa-bugs-20261222 : null, [], "x" : toutes les routes attendent un objet
                raise CorpsInvalide("objet attendu")
            self._corps = c
            chemin_ = self.path.split("?")[0]
            if chemin_ != "/w/action" and series_tele.refuse_corps(chemin_, c):   # lot Télé (26/12) : ni note, ni version, ni copie
                raise CorpsInvalide("série sans TMDb")
        if not brut and isinstance(c, dict) and self.path.startswith(("/w/", "/api/")):   # pwa-suite-20261224 : /api/* aussi
            if self.path.startswith("/w/"):
                self.autorise_web()
            if self.profil_impose() == "enfants":     # REVUE-CODE I-2 : le profil déclaré par la page est ignoré
                c = dict(c, profil="enfants")
        return c

    def hote_ok(self):
        """C-1 : Host dans la liste blanche (le client ne choisit pas la référence)."""
        return self.headers.get("Host", "").strip().lower() in HOTES_OK

    def origine_ok(self):
        """C-1 : garde anti-CSRF des routes de la page : Origin comparé à la MÊME liste blanche (jamais au Host fourni par le client) ;
        Sec-Fetch-Site hors origine = refus ; sans Origin (client hors navigateur) : l'en-tête X-Requested-With exigé par l'appelant reste la barrière."""
        org = self.headers.get("Origin")
        if org is not None:
            m = re.fullmatch(r"https?://([^/\s]+)/?", org.strip(), re.I)
            if not m or m.group(1).lower() not in HOTES_OK:
                return False
            if m.group(1).lower().endswith(":8484") != org.strip().lower().startswith("https://"):   # HTTPS seulement sur 8484, HTTP ailleurs
                return False
        return self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "same-site", "none")

    def autorise_api(self):
        a = self.headers.get("Authorization", "")
        return a.startswith("Bearer ") and hmac.compare_digest(a[7:].encode(), API_TOKEN.encode())

    def autorise_web(self):
        """# audit-securite-20261222 (M-7) : limiteur d'essais (M-7) : enveloppe de _autorise_web_basic ; le réseau de la maison n'est jamais concerné."""
        ip = self.client_address[0]
        if client_local(ip, self.headers):
            return True
        present = self.headers.get("Authorization", "").startswith("Basic ")
        if present and limiteur_bloque(ip):
            return False
        ok = self._autorise_web_basic()
        if present:
            if ok:
                _ECHECS_WEB.pop(ip, None)
            else:
                limiteur_echec(ip)
        return ok

    def _autorise_web_basic(self):
        """Décision de jmorin du 19/12/2026 (« pas de mdp ») : aucune identification depuis le réseau de la maison (10.0.0.0/24),
        la station (127.0.0.0/8, et la passerelle Docker par laquelle arrive tout ce qui vient de la station elle-même) ;
        identifiants web exigés pour toute autre adresse (VPN, Tailscale, autre réseau). L'adresse vient de la connexion TCP (ou de
        l'en-tête signé de media-porte), jamais d'un en-tête du client ; Tailscale par la station : voir client_local (reprise-20261227)."""
        if client_local(self.client_address[0], self.headers):
            return True
        a = self.headers.get("Authorization", "")
        if not WEB_USER or not a.startswith("Basic "):
            return False
        try:
            u, p = base64.b64decode(a[6:]).decode().split(":", 1)
        except Exception:
            return False
        if self.identifiant_enfants():        # REVUE-CODE I-2 : identifiant « enfants » (optionnel)
            return True
        return hmac.compare_digest(u.encode(), WEB_USER.encode()) and hmac.compare_digest(p.encode(), WEB_PASS.encode())

    def identifiant_enfants(self):
        """revue de code (17) : l'identifiant Basic « enfants » est reconnu dès le DÉBUT de la requête (avant foyer.debut_requete), sans toucher
        au limiteur d'essais : un X-Profil adulte n'est alors jamais retenu avec cet identifiant. Pose _enf_login (remis à zéro à chaque appel).
        N'autorise rien : l'accès reste décidé par autorise_web."""
        self._enf_login = False
        if client_local(self.client_address[0], self.headers) or not WEB_USER or limiteur_bloque(self.client_address[0]):
            return False
        a = self.headers.get("Authorization", "")
        if not a.startswith("Basic ") or len(WEB_ENF_USER) < 1 or len(WEB_ENF_PASS) < 8:
            return False
        try:
            u, p = base64.b64decode(a[6:]).decode().split(":", 1)
        except Exception:
            return False
        self._enf_login = hmac.compare_digest(u.encode(), WEB_ENF_USER.encode()) and hmac.compare_digest(p.encode(), WEB_ENF_PASS.encode())
        return self._enf_login

    def profil_impose(self):
        """REVUE-CODE I-2 : « enfants » si le navigateur est verrouillé en profil Enfants (cookie signé) ou connecté avec l'identifiant enfants."""
        if getattr(self, "_enf_login", False) or foyer.api_enfant():   # pwa-suite-20261224 : /api/* d'un profil enfant (TV ou X-Profil)
            return "enfants"
        if getattr(foyer.COURANT, "invite_perime", False):   # v102-foyer : invité expiré, en attente ou inconnu : jamais le catalogue entier
            return "enfants"
        for morceau in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = morceau.strip().partition("=")
            if k == "dprofil" and hmac.compare_digest(v.encode(), cookie_enfants().encode()):
                return "enfants"
        return None

    def route_profil(self):
        """GET|POST /w/profil (REVUE-CODE I-2)."""
        if not self.exiger_web():
            return
        if self.command == "GET":
            return self.envoyer(200, {"profil": self.profil_impose() or "libre", "identifiant_enfants": bool(getattr(self, "_enf_login", False))})
        if self.headers.get("X-Requested-With") != "demandes" or "json" not in self.headers.get("Content-Type", "") or not self.origine_ok():   # audit-securite 22/12/2026 : Origin sur liste blanche aussi ici
            return self.envoyer(403, {"ok": False, "message": "requête refusée"})
        c = self.corps_json(brut=True) or {}
        cible = str(c.get("profil") or "")     # lot code-profil-20270102 : le profil demandé (avant le passage au filtre)
        if foyer.connu(str(c.get("profil") or "")):   # pwa-suite-20261224 : un identifiant de profil du foyer donne son filtre (enfant -> Enfants)
            c["profil"] = foyer.filtre(c["profil"])
        if c.get("profil") == "enfants":
            return self.envoyer_cookie({"ok": True, "profil": "enfants"}, "dprofil=%s; Path=/; Max-Age=34560000; HttpOnly; SameSite=Lax" % cookie_enfants())
        if c.get("profil") != "parent":
            return self.envoyer(400, {"ok": False, "message": "profil inconnu"})
        if getattr(self, "_enf_login", False):
            return self.envoyer(200, {"ok": False, "message": "Cet identifiant est réservé au profil Enfants."})
        # 19/12/2026 (« pas de mdp », décision de jmorin) : retour au profil Parent d'un appui, sans code. Le profil Enfants reste un FILTRE
        # appliqué côté serveur tant qu'il est choisi (contenus familiaux, aucune action sensible), ce n'est plus un verrou.
        refus = code_profil.verifier_entree(cible, c.get("code"))   # lot code-profil-20270102 : None tant que l'option est désactivée
        if refus:
            return self.envoyer(*refus)
        return self.envoyer_cookie({"ok": True, "profil": "parent"}, "dprofil=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax")

    def envoyer_cookie(self, corps, cookie):
        b = json.dumps(corps, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Set-Cookie", cookie)
        self.send_header("Connection", "close")
        try:
            self.end_headers()
            self.wfile.write(b)
        except OSError:      # pwa-bugs-20261222 : client parti
            self._coupe = True

    def imposer_get(self):
        """REVUE-CODE I-2 : en profil Enfants imposé, toute requête GET /w/* est réécrite avec profil=enfants."""
        if not self.path.startswith(("/w/", "/api/")) or self.path.startswith("/w/profil"):   # pwa-suite-20261224 : /api/* aussi (profil enfant de la TV)
            return
        if self.path.startswith("/w/"):
            self.autorise_web()
        if self.profil_impose() != "enfants":
            return
        u = urllib.parse.urlsplit(self.path)
        q = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if k != "profil"] + [("profil", "enfants")]
        self.path = urllib.parse.urlunsplit(("", "", u.path, urllib.parse.urlencode(q), ""))

    def exiger_web(self):
        if self.autorise_web():
            return True
        b = json.dumps({"ok": False, "erreur": "authentification requise"}, ensure_ascii=False).encode()   # pwa-suite-20261224 : JSON comme les autres erreurs
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Mes demandes", charset="UTF-8"')
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")   # revue de code (24) : en-têtes écrits ici, hors envoyer()
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(b)
        return False

    def autorise_webhook(self):
        a = self.headers.get("Authorization", "")
        if not a.startswith("Basic "):
            return False
        try:
            u, p = base64.b64decode(a[6:]).decode().split(":", 1)
        except Exception:
            return False
        return hmac.compare_digest(u.encode(), WH_USER.encode()) and hmac.compare_digest(p.encode(), WH_PASS.encode())

    def refuser_hote(self):
        if self.hote_ok():
            return False
        log("hôte refusé (421) : %r" % (self.headers.get("Host", "")[:60],))
        self.envoyer(421, {"ok": False, "message": "hôte non reconnu"})
        return True

    def do_GET(self):
        dispo._ESSAI.oui = self.headers.get("X-Essai-Navigateur") == "1"   # pwa-qualite-20261223 : essai : aucune recherche d'indexeur lancée
        foyer.COURANT.api_enfant = False; self.identifiant_enfants(); foyer.debut_requete(self, self.profil_impose())   # pwa-suite-20261224 : profil de données (en-tête X-Profil ; /api/* de la box : profil de la TV) ; revue de code (17) : identifiant « enfants » reconnu AVANT
        try:
            if self.refuser_hote():
                return
            if v102_foyer.garde_invite(self, "GET"):   # v102-foyer : un invité ne déclenche aucun GET qui écrit
                return
            if self.path == "/health":
                return self.envoyer(200, {"ok": True})
            if self.path.split("?")[0] == "/w/profil":   # REVUE-CODE I-2
                return self.route_profil()
            self.imposer_get()
            chemin = self.path.split("?")[0]
            if filtre_enfants.garde(self, chemin):   # lot Cohérence : un titre refusé au profil Enfants s'arrête ici, quelle que soit la route
                return
            if heures_enfants.garde(self, chemin) or heures_enfants.route(self, "GET", chemin):   # idée C (26/12) : « Sur ce téléphone » hors des heures, réglage
                return
            if series_tele.route(self, chemin):   # lot Télé (26/12) : séries sans TMDb : jamais demandées à TMDb ni à Sonarr
                return
            if code_profil.route(self, "GET", chemin):   # lot code-profil-20270102 : GET /w/profil/code (état des codes, adultes seulement)
                return
            if foyer.route(self, "GET", chemin):   # pwa-suite-20261224 : /w/profils, /w/tv/profil, /api/tv/profil
                return
            if bilan_box and bilan_box.route(self, "GET", chemin):   # lumiere-20261227 : /api/bilan-box
                return
            if sagas_box and sagas_box.route(self, "GET", chemin):   # lumiere-20261227 : /api/sagas-box
                return
            if recap.route(self, "GET", chemin):   # pwa-suite-20261224 : récap
                return
            if une.route(self, "GET", chemin):   # pwa-suite-20261224 : « À la une » multiple (/w/une, /api/une)
                return
            if homecinema.route(self, "GET", chemin):   # pwa-suite-20261224 : « Ma chaîne home cinéma », ligne « Son »
                return
            if sorties_cal.route(self, "GET", chemin):   # pwa-suite-20261224 (lot 2) : Sorties
                return
            if push.route(self, "GET", chemin) or notifs.route(self, "GET", chemin) or gestes.route(self, "GET", chemin) or memesaga.route(self, "GET", chemin) or dejavu.route(self, "GET", chemin):   # push-20261225, lot Notifications
                return
            if ensemble.route(self, "GET", chemin):   # pwa-suite-20261224 (lot À voir ensemble)
                return
            if ce_soir.route(self, "GET", chemin):   # pwa-suite-20261224 (lot Ce soir)
                return
            if accueil.route(self, "GET", chemin):   # pwa-suite-20261224 (lot Accueil) : Reprendre, Nouveau chez toi, Pour toi, Collections
                return
            if images_loc.route(self, "GET", chemin):   # pwa-suite-20261224 (lot Accueil) : images locales en lecture seule
                return
            if mediatheque.route(self, "GET", chemin):   # pwa-suite-20261224 (lot 1) : vue « Médiathèque »
                return
            if progression.route(self, "GET", chemin):   # 26/12 : arrivée en cours sur la fiche (lecture seule, file gardée 5 s par dispo)
                return
            if precedemment.route(self, "GET", chemin):   # vague 4 (27/12) : « Précédemment dans… » (lecture seule)
                return
            if pistes_titre.route(self, "GET", chemin):   # v1.0.2 choix-par-titre : GET /w/pistes-titre
                return
            if v102_sante.route(self, "GET", chemin) or v102_seance.route(self, "GET", chemin) or v102_garder.route(self, "GET", chemin):   # v102-sante-seance (avant seance.get, qui refuse /w/seance/*)
                return
            if serie.route(self, "GET", chemin) or sante.route(self, "GET", chemin):   # pwa-suite-20261224 (lot A) : qualité par saison ; (lot Épisode et santé) : /w/sante
                return
            if chaine.route(self, "GET", chemin):   # chaine-page-20261228 : /w/chaine
                return
            if mes_disques.route(self, "GET", chemin) or versions_ici.route(self, "GET", chemin) or choix_alldebrid.route(self, "GET", chemin):   # lot Versions (26/12)
                return
            if regarder.route(self, "GET", chemin):   # pwa-suite-20261224 : feuille « Versions et qualité »
                return
            if fiche_claire.route(self, "GET", chemin):   # vague 4 (27/12) : « Ton fichier » (lecture seule)
                return
            if arte.route(self, "GET", chemin):   # pwa-suite-20261224 : « Documentaires ARTE »
                return
            if retour.route(self, "GET", chemin):   # pwa-suite-20261224 : « À ton retour »
                return
            if facon.route(self, "GET", chemin):   # pwa-suite-20261224 (lot 5) : « Ma façon de regarder »
                return
            if intelligence.route(self, "GET", chemin):   # pwa-suite-20261224 (lot 2) : /w/intel/*
                return
            if journal.route(self, "GET", chemin):   # vague 3, lot 6 (26/12) : /w/mesures (temps d'ouverture sur le téléphone)
                return
            if monde.route(self, "GET", chemin):   # pwa-suite-20261224 : « Vient de sortir »
                return
            if regarder.route_choix(self, "GET", chemin):   # pwa-suite-20261224 : « À choisir » (audit d'expert)
                return
            if chemin in STATIQUES:     # manifeste, service worker, icônes : publics (rien de sensible)
                f, ct = STATIQUES[chemin]
                if chemin == "/paquet.js" or chemin == "/paquet_suite.js":   # revue client 29/12 (n° 4) : le paquet de l'empreinte demandée, sinon 404
                    pq = paquet_selon(chemin, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("v", [""])[0])
                    return self.envoyer(200, pq, ct) if pq is not None else self.envoyer(404, {"erreur": "inconnu"})
                if chemin == "/sw.js":   # pwa-suite-20261224 : nom du cache dérivé de l'empreinte de la page et de ses scripts
                    return self.envoyer(200, sw_versionne(), ct)
                return self.envoyer(200, lire_statique(f), ct)
            if re.fullmatch(r"/apple-touch-icon(-\d{2,3}x\d{2,3})?(-precomposed)?\.png", chemin):   # pwa-bugs-20261222 : iOS sonde ces noms (404 avant)
                return self.envoyer(200, open(os.path.join(APP, "apple-touch-icon.png"), "rb").read(), "image/png")
            mi = re.fullmatch(r"/(icon-maskable-512|splash/\d{3,4}x\d{3,4})\.png", chemin)    # pwa-20261222 : icône masquable, écrans de lancement iOS
            if mi and os.path.isfile(os.path.join(APP, mi.group(1) + ".png")):
                return self.envoyer(200, open(os.path.join(APP, mi.group(1) + ".png"), "rb").read(), "image/png")
            if chemin in ("/", "/index.html"):
                if not self.exiger_web():
                    return
                return self.envoyer(200, page_versionnee(), "text/html")   # pwa-suite-20261224 : ?v= = empreinte de chaque script
            if chemin == "/w/demandes":
                if not self.exiger_web():
                    return
                return self.envoyer(200, {"demandes": demandes(), "maj": int(time.time())})
            if chemin in portail.ROUTES or chemin.startswith("/w/ba/"):   # page v2 (18/12/2026) : portail.py (auth web vérifiée dans portail.get)
                return portail.get(self, chemin, urllib.parse.urlsplit(self.path).query)
            if techinfo.route(self, "GET", chemin):   # techinfo-20261220
                return
            if tvlumiere.route(self, "GET", chemin):   # atmos-tv-20270102
                return
            if reperes.route(self, "GET", chemin):   # reperes-20261219 : /api/reperes, /api/reperes/saison, /api/reperes/etat, /api/suite (jeton)
                return
            if assistant.route(self, "GET", chemin):   # assistant-20261219
                return
            if vus.route(self, "GET", chemin):   # pwa-vus-20261222 : /vus.js, /w/vus/etat, /w/vus/notes, /w/vus/masques
                return
            if versions.route(self, "GET", chemin):   # pwa-versions-20261222
                return
            if notes.route(self, "GET", chemin):   # notes-20261222 : /notes.js, /w/note, /w/a-noter, /w/gardes-supprimes, /api/notes, /api/statut
                return
            if tvlg.route(self, "GET", chemin):   # pwa-tvlg-20261222 : /tvlg.js, /w/tv/lg
                return
            if telecommande.route(self, "GET", chemin):   # pwa-20261222
                return
            if mobile.route(self, "GET", chemin):   # pwa-20261222 lot 4 : « Sur ce téléphone »
                return
            if tv.route(self, "GET", chemin):   # registre-20261219 : /w/tv/etat, /w/nouveautes, /a/tv/<jeton>
                return
            if garder_disque.route(self, "GET", chemin):   # rapatriement-20261219 : /api/garder-local/etat, /w/garder-local/etat (garder.py)
                return
            if options.route(self, "GET", chemin):   # /w/options, /w/fichiers, /w/regarder, /w/flux/*, /api/options, /api/fichiers (options.py)
                return
            m = re.fullmatch(r"/a/(garder|supprimer)/([A-Za-z0-9_.\-]+)", self.path)
            if m:
                d, err = verifier(m.group(1), m.group(2))
                if err:
                    return self.page(403, "Lien refusé", err)
                bouton = '<form method="post"><button style="font-size:1.2em;padding:.6em 1.2em">%s</button></form>' % ("Confirmer la suppression" if m.group(1) == "supprimer" else "Protéger du ménage")   # pwa-design-20261223b
                return self.page(200, "Protéger du ménage ou supprimer ?", "« %s »" % d["t"].replace("<", "&lt;"), bouton)
            if self.path == "/api/demandes":
                if not self.autorise_api():
                    return self.envoyer(401, {"erreur": "non autorisé"})
                return self.envoyer(200, {"demandes": demandes()})
            if chemin == "/api/ma-liste":   # FINITIONS-KODI 19/12 : « Ma liste » de la page 8480 lue par Kodi (même jeton que /api/demandes)
                if not self.autorise_api():
                    return self.envoyer(401, {"erreur": "non autorisé"})
                q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                profil = (q.get("profil") or ["parent"])[0]
                if profil not in ("parent", "enfants"):
                    return self.envoyer(400, {"erreur": "profil inconnu"})
                r = portail.ma_liste(profil)
                web = [c for c in r.get("items", []) if c.get("source") == "web"]   # les favoris Kodi sont déjà dans Kodi
                return self.envoyer(200, {"items": web, "maj": r.get("maj")})
            if chemin in ("/api/dispo", "/api/dispo/badges", "/api/dispo/etat", "/api/suggestions"):
                if not self.autorise_api():
                    return self.envoyer(401, {"erreur": "non autorisé"})
                return self.api_dispo(chemin, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
            if chemin == "/api/chemin":   # V1-04
                return self.envoyer(*self.v104_chemin(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))) if self.autorise_api() else self.envoyer(401, {"erreur": "non autorisé"})
            if seance.get(self, chemin):   # « Séance de la semaine » (seance.py, seance-20261219)
                return
            if gouts.route(self, "GET", chemin):   # « Pour toi » (gouts.py)
                return
            if collec and collec.route(self, "GET", chemin):   # collections-20261219 : /collec.js, /w/collections, /w/collection, /api/collections
                return
            if retro and retro.route(self, "GET", chemin):   # collections-20261219 : /retro.js, /w/retro, /w/integrite
                return
            return self.envoyer(404, {"erreur": "inconnu"})
        except Exception as e:
            if getattr(self, "_coupe", False) or isinstance(e, (BrokenPipeError, ConnectionResetError)):   # pwa-bugs-20261222 : client parti
                return
            log("GET erreur : %r" % (e,))
            return self.envoyer(500, {"erreur": CAUSES["station"], "cause": "station"})

    def do_HEAD(self):
        """Lot 4 : VLC / Infuse / iOS sondent parfois le fichier par HEAD avant de lire (seules les routes du fichier répondent)."""
        dispo._ESSAI.oui = self.headers.get("X-Essai-Navigateur") == "1"   # pwa-qualite-20261223 : essai : aucune recherche d'indexeur lancée
        foyer.COURANT.api_enfant = False; self.identifiant_enfants(); foyer.debut_requete(self, self.profil_impose())   # pwa-suite-20261224 : profil de données (en-tête X-Profil ; /api/* de la box : profil de la TV) ; revue de code (17) : identifiant « enfants » reconnu AVANT
        try:
            if self.refuser_hote():
                return
            chemin = self.path.split("?")[0]
            if re.fullmatch(r"/w/mobile/(f|m|st)/.+", chemin) and mobile.route(self, "HEAD", chemin):   # pwa-vlc-20261222 : st = sous-titres
                return
            if chemin.startswith("/w/flux/") and options.route(self, "GET", chemin):   # pwa-vlc-20261222 : HEAD du lien de streaming (avant : 405)
                return
            if chemin.startswith("/w/recap/ba/") and recap.route(self, "HEAD", chemin):   # pwa-suite-20261224
                return
            return self.envoyer(405, {"erreur": "méthode non permise"})
        except Exception as e:
            if getattr(self, "_coupe", False) or isinstance(e, (BrokenPipeError, ConnectionResetError)):
                return
            log("HEAD erreur : %r" % (e,))
            return self.envoyer(500, {"erreur": CAUSES["station"], "cause": "station"})

    def do_POST(self):
        dispo._ESSAI.oui = self.headers.get("X-Essai-Navigateur") == "1"   # pwa-qualite-20261223 : essai : aucune recherche d'indexeur lancée
        foyer.COURANT.api_enfant = False; self.identifiant_enfants(); foyer.debut_requete(self, self.profil_impose())   # pwa-suite-20261224 : profil de données (en-tête X-Profil ; /api/* de la box : profil de la TV) ; revue de code (17) : identifiant « enfants » reconnu AVANT
        try:
            if self.refuser_hote():
                return
            if v102_foyer.garde_invite(self, "POST"):   # v102-foyer : garde unique des invités, liste blanche (tout le reste : 403)
                return
            if self.path == "/w/profil":   # REVUE-CODE I-2
                return self.route_profil()
            if code_profil.route(self, "POST", self.path.split("?")[0]):   # lot code-profil-20270102 : POST /w/profil/code (réglage adulte)
                return
            if foyer.route(self, "POST", self.path.split("?")[0]):   # pwa-suite-20261224
                return
            if arte.route(self, "POST", self.path.split("?")[0]):   # pwa-suite-20261224 : demandes ARTE déposées
                return
            if retour.route(self, "POST", self.path.split("?")[0]):   # pwa-suite-20261224 : case « Vu » / « Pas bon »
                return
            if mes_disques.route(self, "POST", self.path.split("?")[0]) or versions_ici.route(self, "POST", self.path.split("?")[0]) or choix_alldebrid.route(self, "POST", self.path.split("?")[0]):   # lot Versions (26/12)
                return
            if regarder.route_choix(self, "POST", self.path.split("?")[0]):   # pwa-suite-20261224 : décision « À choisir »
                return
            if facon.route(self, "POST", self.path.split("?")[0]):   # pwa-suite-20261224 (lot 5) : « Ma façon de regarder »
                return
            if journal.route(self, "POST", self.path.split("?")[0]):   # pwa-suite-20261224 : erreurs de la page (local seulement)
                return
            if retro and retro.route(self, "POST", self.path.split("?")[0]):   # sante-fichiers-20261226 (03) : POST /w/integrite/laisser
                return
            oublier_titres()   # pwa-suite-20261224 : une action ou un webhook peut changer la liste « En cours »
            if ranger_force.route(self, "POST", self.path.split("?")[0]):   # bouton-ranger-20270102 : POST /w/ranger-force (dépôt d'une demande)
                return
            if trident_fusion.route(self, "POST", self.path.split("?")[0]):   # trident-bouton-20261229 : POST /w/trident/fusion (dépôt d'une demande)
                return
            m = re.fullmatch(r"/a/(garder|supprimer)/([A-Za-z0-9_.\-]+)", self.path)
            if m:
                return self.bouton(m.group(1), m.group(2))
            if reperes.route(self, "POST", self.path.split("?")[0]):   # reperes-20261219 : POST /api/reperes/signaler (jeton)
                return
            if assistant.route(self, "POST", self.path.split("?")[0]):   # assistant-20261219
                return
            if push.route(self, "POST", self.path.split("?")[0]) or notifs.route(self, "POST", self.path.split("?")[0]) or gestes.route(self, "POST", self.path.split("?")[0]) or dejavu.route(self, "POST", self.path.split("?")[0]):   # push-20261225, lot Notifications
                return
            if ensemble.route(self, "POST", self.path.split("?")[0]):   # pwa-suite-20261224 (lot À voir ensemble)
                return
            if heures_enfants.route(self, "POST", self.path.split("?")[0]):   # idée C (26/12) : réglage des heures du profil Enfants (adulte)
                return
            if vus.route(self, "POST", self.path.split("?")[0]):   # pwa-vus-20261222 : /w/vus/marquer, /w/vus/annuler, /w/vus/masquer
                return
            if versions.route(self, "POST", self.path.split("?")[0]):   # pwa-versions-20261222
                return
            if notes.route(self, "POST", self.path.split("?")[0]):   # notes-20261222 : /w/noter, /api/noter
                return
            if pistes_titre.route(self, "POST", self.path.split("?")[0]):   # v1.0.2 choix-par-titre : POST /w/pistes-titre(/appliquer)
                return
            if v102_seance.route(self, "POST", self.path.split("?")[0]):   # v102-sante-seance : POST /w/seance/lancer
                return
            if tvlg.route(self, "POST", self.path.split("?")[0]):   # pwa-tvlg-20261222 : POST /w/tv/lg
                return
            if telecommande.route(self, "POST", self.path.split("?")[0]):   # pwa-20261222
                return
            if mobile.route(self, "POST", self.path.split("?")[0]):   # pwa-20261222 lot 4
                return
            if tv.route(self, "POST", self.path.split("?")[0]):   # registre-20261219 : POST /w/tv, /a/tv/<jeton>
                return
            m = re.fullmatch(r"/webhook/(radarr|sonarr)", self.path)
            if m:
                if not self.autorise_webhook():
                    return self.envoyer(401, {"erreur": "non autorisé"})
                return self.envoyer(200, {"resultat": sur_webhook("movie" if m.group(1) == "radarr" else "tv", self.corps_json(maxi=4 << 20))})   # une saison entière importée dépasse 64 Ko (400 des 25/12 12:20 et 16:32) ; jeton vérifié avant la lecture
            if self.path == "/api/ma-liste":   # FINITIONS-KODI 19/12 : « + Ma liste » / retrait depuis Kodi
                if not self.autorise_api():
                    return self.envoyer(401, {"erreur": "non autorisé"})
                c = self.corps_json() or {}
                genre, profil = c.get("type"), c.get("profil") or "parent"
                try:
                    tmdb = int(c.get("tmdb") or 0)
                except (TypeError, ValueError):
                    tmdb = 0
                if genre not in ("movie", "tv") or tmdb <= 0 or profil not in ("parent", "enfants") or c.get("action") not in ("ajouter", "retirer"):
                    return self.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
                if self.profil_impose() == "enfants":   # revue de code (16) : profil Enfants imposé (TV sur un profil enfant, X-Profil enfant) : sa liste seulement
                    profil = "enfants"
                if profil == "enfants" and c["action"] == "ajouter" and not portail.ok_enfants(genre, tmdb):   # revue de code (16) : même contrôle que portail (liste_ajouter)
                    return self.envoyer(200, {"ok": False, "refuse": True, "dans_liste": False,
                                              "message": "Profil Enfants : seuls les dessins animés et les titres familiaux vont dans la liste."})
                portail.liste_modifier(profil, genre, tmdb, c["action"] == "ajouter")
                return self.envoyer(200, {"ok": True, "dans_liste": c["action"] == "ajouter"})
            if self.path == "/w/action":
                if not self.exiger_web():
                    return
                if self.headers.get("X-Requested-With") != "demandes" or "json" not in self.headers.get("Content-Type", "") or not self.origine_ok():   # C-1
                    return self.envoyer(403, {"ok": False, "message": "requête refusée"})
                c = self.corps_json()
                if isinstance(c, dict) and c.get("action") in ("demander", "prevenir") and not v102_foyer.permis(self, "demander"):   # v102-foyer : permissions.autorise
                    return self.envoyer(200, {"ok": False, "refuse": True, "message": "Ce profil ne peut pas faire de demande."})
                if series_tele.refuse_corps("/w/action", c):   # lot Télé (26/12)
                    return self.envoyer(200, {"ok": False, "refuse": True, "message": series_tele.MESSAGE})
                r = options.action(c)        # « telecharger » (film, saison, épisode) : options.py
                r = r if r is not None else portail.action(c)        # Demander / Me prévenir, garde-fous profil Enfants et anti-répétition de « Relancer »
                if isinstance(r, dict) and r.get("ok") and c.get("action") in ("demander", "prevenir") and str(c.get("tmdb", "")).isdigit():
                    foyer.noter_demande(c.get("type"), int(c["tmdb"]), foyer.donnees(c.get("profil")), c.get("titre") or "", c.get("action"))   # pwa-suite-20261224 : « demandé par » ; « Me prévenir » noté par profil
                return self.envoyer(200, r) if r is not None else self.action_web(c)
            if self.path in ("/api/dispo/lot", "/api/dispo/suivre", "/api/dispo/nuit"):
                if not self.autorise_api():
                    return self.envoyer(401, {"erreur": "non autorisé"})
                return self.api_dispo_post(self.path, self.corps_json())
            m = re.fullmatch(r"/api/(supprimer|relancer|annuler|ameliorer)", self.path)
            if m:
                if not self.autorise_api():
                    return self.envoyer(401, {"erreur": "non autorisé"})
                return self.api(m.group(1), self.corps_json())
            if self.path == "/api/biblio/signaler":   # V1-04
                return self.envoyer(200, signaler_v104(self.corps_json())) if self.autorise_api() else self.envoyer(401, {"erreur": "non autorisé"})
            if garder_disque.route(self, "POST", self.path.split("?")[0]):   # rapatriement-20261219 : /api/garder-local, /w/garder-local (garder.py)
                return
            if options.route(self, "POST", self.path.split("?")[0]):   # /api/telecharger (options.py)
                return
            if gouts.route(self, "POST", self.path.split("?")[0]):   # « Pour toi » (gouts.py)
                return
            return self.envoyer(404, {"erreur": "inconnu"})
        except Erreur as e:
            return self.envoyer(502, reponse_erreur(e, "POST " + self.path.split("?")[0][:60], "station"))
        except (ValueError, TypeError) as e:     # pwa-bugs-20261222 : corps non JSON ou pas un objet (CorpsInvalide), champ de mauvais type (avant : 500)
            log("POST %s : requête invalide (%r)" % (self.path.split("?")[0][:40], e))
            return self.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        except Exception as e:
            if getattr(self, "_coupe", False) or isinstance(e, (BrokenPipeError, ConnectionResetError)):
                return
            log("POST erreur : %r" % (e,))
            return self.envoyer(500, {"ok": False, "cause": "station", "message": CAUSES["station"]})

    def bouton(self, action, jeton):
        d, err = verifier(action, jeton)
        if err:
            return self.page(403, "Lien refusé", err)
        if not consommer(d["n"], action):
            return self.page(409, "Déjà utilisé", "Un choix a déjà été fait pour cette notification (lien à usage unique).")
        if action == "garder":
            journaliser("ntfy", d["g"], d["t"], "gardé")
            return self.page(200, "Gardé", "« %s » est conservé." % d["t"].replace("<", "&lt;"))
        try:
            t = titre_par_id(d["g"], d["i"])
            if t is None:
                ok, msg = False, "« %s » n'existe plus dans la médiathèque." % d["t"]
            else:
                ok, msg = supprimer(d["g"], t, "ntfy")
        except Erreur as e:
            liberer(d["n"])
            log("bouton %s : %s" % (action, e))
            ok, msg = False, "La médiathèque ne répond pas pour l'instant : le lien reste utilisable."
        ntfy("Supprimé" if ok else "Suppression refusée", msg, ["wastebasket"] if ok else ["no_entry"])
        return self.page(200 if ok else 422, "Supprimé" if ok else "Refusé", msg.replace("<", "&lt;"))

    def action_web(self, c):
        genre, action = c.get("type"), c.get("action")
        if genre not in ("movie", "tv") or action not in ("relancer", "annuler", "supprimer", "garder", "ameliorer"):
            return self.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        partie = genre == "tv" and action == "annuler" and c.get("saison") not in (None, "")   # remédiation 27/12 : retirer une saison ou un épisode en attente
        t = trouver(genre, c.get("tmdb") or None) if partie and c.get("id") in (None, "") else titre_par_id(genre, c.get("id"))
        if t is None:
            return self.envoyer(200, {"ok": False, "message": "Ce titre n'existe plus."})
        _CACHE["t"] = 0
        if partie:
            essai = self.headers.get("X-Essai-Navigateur") == "1"
            ok, msg = annuler_partie(t, int(c["saison"]), int(c["episode"]) if c.get("episode") not in (None, "") else None, "web", essai)
            return self.envoyer(200, dict({"ok": ok, "refuse": not ok, "message": msg}, **({"essai": True} if essai else {})))
        if action == "garder":
            garder(genre, t["id"])
            journaliser("web", genre, libelle(t), "gardé")
            return self.envoyer(200, {"ok": True, "message": "« %s » est protégé du ménage : il ne sera plus proposé à la suppression." % libelle(t)})   # pwa-bugs-20261222 : vocabulaire du lot 7
        if action == "ameliorer":
            if c.get("format", "original") not in AMEL_FORMATS:
                return self.envoyer(400, {"ok": False, "refuse": True, "message": "Format de recherche inconnu."})
            ok, msg = ameliorer(genre, t, c.get("saison"), "web", c.get("format") or "original")
        elif action == "supprimer":
            ok, msg = supprimer(genre, t, "web")
        else:
            ok, msg = (relancer if action == "relancer" else annuler)(genre, t, *(("web",) if action == "annuler" else ()))
        return self.envoyer(200, {"ok": ok, "refuse": not ok, "message": msg})

    def v104_chemin(self, q):   # V1-04
        un = lambda k: (q.get(k) or [""])[0]
        genre = {"movie": "movie", "tv": "tv", "episode": "tv"}.get(un("type"))
        if not genre or not un("tmdb").isdigit() or (un("s") and not un("s").isdigit()) or (un("e") and not un("e").isdigit()):
            return 400, {"erreur": "paramètres : type=movie|tv, tmdb=<id>[, s=, e=]"}
        try:
            return 200, api_chemin(genre, un("tmdb"), int(un("s")) if un("s") else None, int(un("e")) if un("e") else None)
        except Erreur as e:
            return 502, reponse_erreur(e, "chemin", "station", "erreur")

    def api_dispo(self, chemin, q):
        un = lambda k, d="": (q.get(k) or [d])[0]
        try:
            if chemin == "/api/dispo/etat":
                return self.envoyer(200, dispo.etat())
            if chemin == "/api/dispo/badges":
                return self.envoyer(200, {"badges": dispo.badges(), "maj": int(time.time())})
            if chemin == "/api/suggestions":
                src = un("source", "disponibles")
                if src not in ("disponibles", "bientot", "recommandes", "cinema"):
                    return self.envoyer(400, {"erreur": "source : disponibles | bientot | recommandes | cinema"})
                return self.envoyer(200, {"source": src, "items": dispo.suggestions(src, un("type", "all"), un("langue"), un("genre"), un("note", "6.5"), un("votes", "300"), un("limite", "40"))})
            genre = {"movie": "movie", "film": "movie", "tv": "tv", "serie": "tv"}.get(un("type"))
            if not genre or not un("tmdb").isdigit():
                return self.envoyer(400, {"erreur": "paramètres : type=movie|tv, tmdb=<identifiant>"})
            s = dispo.statut(genre, int(un("tmdb")), min(int(un("attendre", "0") or 0), 60), un("approfondi") == "1", un("forcer") == "1")
            return self.envoyer(200, s)
        except (dispo.Erreur, Erreur) as e:
            return self.envoyer(502, reponse_erreur(e, chemin, "", "erreur"))

    def api_dispo_post(self, chemin, c):
        try:
            if chemin == "/api/dispo/nuit":
                threading.Thread(target=dispo.nuit, args=(int(c.get("max") or 0) or None,), daemon=True).start()
                return self.envoyer(200, {"ok": True, "message": "pré-calcul lancé en arrière-plan"})
            brut = c.get("items") if isinstance(c.get("items"), list) else []     # pwa-bugs-20261222 : « items » d'un autre type (avant : 500)
            items = [(("movie" if x.get("type") in ("movie", "film") else "tv"), int(x["tmdb"])) for x in brut[:300] if isinstance(x, dict) and str(x.get("tmdb", "")).isdigit()]
            if chemin == "/api/dispo/suivre":
                dispo.noter_pool(["%s:%d" % x for x in items], "accueil")
                return self.envoyer(200, {"ok": True, "suivis": len(items)})
            sortie = {}
            for g, t in items:         # réponse immédiate : uniquement ce qui est déjà en base ; le reste est mis en file (méta + vérification)
                cle = "%s:%d" % (g, t)
                s = dispo.statut_cache(g, t)
                dispo.noter_vu(cle)
                if s is None:
                    dispo.demander(g, t, 6)
                    continue
                sortie[cle] = s
            return self.envoyer(200, {"statuts": sortie})
        except (dispo.Erreur, Erreur, KeyError, ValueError) as e:
            return self.envoyer(400, {"erreur": str(e)})

    def api(self, action, c):
        genre = c.get("type")
        if genre not in ("movie", "tv"):
            return self.envoyer(400, {"ok": False, "message": "type invalide"})
        t = trouver(genre, c.get("tmdb_id") or None, c.get("tvdb_id") or None, c.get("imdb_id") or None, c.get("id"))
        if t is None:
            return self.envoyer(200, {"ok": False, "refuse": True, "message": "Titre introuvable dans la médiathèque : suppression refusée."})
        if action == "supprimer":
            ok, msg = supprimer(genre, t, "TV", avec_kodi=c.get("kodi", True) is not False)
            return self.envoyer(200, {"ok": ok, "refuse": not ok, "message": msg, "titre": libelle(t)})
        if action == "ameliorer":
            if c.get("format", "original") not in AMEL_FORMATS:
                return self.envoyer(400, {"ok": False, "refuse": True, "message": "Format de recherche inconnu."})
            ok, msg = ameliorer(genre, t, c.get("saison"), "TV", c.get("format") or "original")
            return self.envoyer(200, {"ok": ok, "refuse": not ok, "message": msg, "titre": libelle(t)})
        if action == "annuler" and genre == "tv" and c.get("saison") not in (None, ""):   # remédiation 27/12 : retirer une saison ou un épisode en attente
            if c.get("profil") == "enfants":
                return self.envoyer(200, {"ok": False, "refuse": True, "message": "Profil Enfants : action réservée au profil Parent."})
            ok, msg = annuler_partie(t, int(c["saison"]), int(c["episode"]) if c.get("episode") not in (None, "") else None, "TV", self.headers.get("X-Essai-Navigateur") == "1")
            return self.envoyer(200, {"ok": ok, "refuse": not ok, "message": msg, "titre": libelle(t)})
        ok, msg = (relancer if action == "relancer" else annuler)(genre, t)
        return self.envoyer(200, {"ok": ok, "message": msg})


def main():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    db().close()
    try:
        if foyer.initialiser():   # pwa-suite-20261224 : registre des profils (idempotent ; Parent garde toutes les données d'avant)
            log("profils du foyer : registre créé (profils du socle)")
    except OSError as e:
        log("profils du foyer : %s" % type(e).__name__)
    dispo.init({"log": log, "arr": arr, "Erreur": Erreur, "affiche": affiche, "etat_titre": etat_titre, "liste_titres": titres_demandes,
                "file_attente": file_attente, "kodi": kodi})
    gouts.init({"log": log, "arr": arr, "kodi": kodi, "ntfy": ntfy_gouts, "fabriquer": fabriquer, "verifier": verifier, "consommer": consommer})
    memesaga.init({"arr": arr, "dispo": dispo, "portail": portail})
    portail.init({"log": log, "arr": arr, "Erreur": Erreur, "dispo": dispo, "demandes": demandes, "profils": profils, "journaliser": journaliser,
                  "API_TOKEN": API_TOKEN, "vider_cache": lambda: _CACHE.update(t=0)})
    options.init({"log": log, "arr": arr, "Erreur": Erreur, "dispo": dispo, "demandes": demandes, "profils": profils, "journaliser": journaliser,
                  "vider_cache": lambda: _CACHE.update(t=0)})
    garder_disque.init({"log": log, "dispo": dispo, "journaliser": journaliser})   # rapatriement-20261219
    ranger_force.init({"log": log})   # bouton-ranger-20270102
    v102_seance.reprendre()   # v102-sante-seance : reprend l'attente « film atteint » si elle est encore dans sa fenêtre, sinon l'abandonne (dit)
    trident_fusion.init({"log": log})   # trident-bouton-20261229
    tv.init({"log": log, "journaliser": journaliser, "signer": signer, "public": PUBLIC, "consommer": consommer, "liberer": liberer})   # registre-20261219
    assistant.init({"log": log, "arr": arr})   # assistant-20261219
    notes.init({"log": log, "dispo": dispo})   # notes-20261222
    vus.init({"log": log, "kodi": kodi})   # pwa-vus-20261222 (Kodi en LECTURE seule ici)
    versions.init({"log": log, "arr": arr, "http": http, "RADARR": RADARR, "SONARR": SONARR, "Erreur": Erreur, "dispo": dispo, "journaliser": journaliser, "ntfy": ntfy})   # pwa-versions-20261222
    telecommande.init({"log": log})   # pwa-20261222
    mobile.init({"log": log, "arr": arr, "Erreur": Erreur, "journaliser": journaliser})   # pwa-20261222 lot 4
    https_ = tls.demarrer(H, log)   # assistant-20261219 : HTTPS (8484 sur la station ; certificat de l'autorité de la maison)   # pwa-flux-20261223 : serveur gardé pour l'arrêt propre
    reperes.init({"log": log, "arr": arr, "dispo": dispo})
    sorties_cal.init({})   # pwa-suite-20261224 (lot 2)
    mediatheque.init({"titres": titres_demandes})   # pwa-suite-20261224 (lot 1)
    mes_disques.init({"log": log})   # lot « Mes disques » (26/12)
    fiches_cache.init({"log": log, "dispo": dispo, "portail": portail})   # perf-chaine (28/12) : fiches gardées sur le disque, préparées en arrière-plan
    series_tele.init({"log": log, "dispo": dispo})   # lot Télé (26/12)
    versions_ici.init({"log": log, "dispo": dispo})   # lot Versions (26/12)
    choix_alldebrid.init({"log": log})   # debrid-choix-versions (02/01)
    progression.init({"log": log, "dispo": dispo})   # 26/12 : arrivée en cours sur la fiche
    chaine.init({"demandes": demandes})   # chaine-page-20261228
    serie.init({"log": log, "dispo": dispo})   # pwa-suite-20261224 (lot A)   # reperes-20261219
    for m_ in (collec, retro):   # collections-20261219 (lecture seule)
        if m_:
            m_.init({"log": log, "dispo": dispo})
    s = ThreadingHTTPServer(("0.0.0.0", 8080), H)
    s.daemon_threads = True

    def arret_propre(*_):   # pwa-flux-20261223 : SIGTERM (docker restart) : plus de nouvelle connexion (media-porte attend le retour), 6 s pour finir les requêtes en cours
        for srv in (s, https_):
            try:
                srv.socket.close()
            except (AttributeError, OSError):
                pass
        fin = time.time() + 6
        while time.time() < fin and _ACTIFS[0] > 0:
            time.sleep(0.1)
        log("arrêt propre (%d requête(s) encore en cours)" % _ACTIFS[0])
        os._exit(0)
    import signal
    signal.signal(signal.SIGTERM, arret_propre)
    log("media-demandes prêt (port 8080)")
    s.serve_forever()


if __name__ == "__main__":
    main()
