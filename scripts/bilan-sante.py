#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bilan-sante.py (bilan-sante-20261227, demande de jmorin du 27/12 « lance tous les points ») : BILAN DE SANTÉ de toute la chaîne de la
pile média, lisible d'un coup d'œil sur le téléphone. Une ligne par sujet : vert (rien à faire), orange (à voir), rouge (panne ou action
requise), avec une phrase en français simple et l'heure du relevé (heure de la source quand la donnée vient d'un autre contrôle).

Rien n'est mesuré deux fois : le bilan RELIT les contrôles existants (lecture seule partout) :
  conteneurs ............ scripts/media-garde-canal.sh --simuler (mêmes règles que le chien de garde ; n'écrit rien, n'envoie rien)
  tâches ................ systemctl (unités media-* en échec ; dernier passage des minuteries importantes)
  disques ............... /var/lib/media-disques (scripts/disques-veille.py : état, quarantaines, relevés), seuils de config/seuils-espace.json
  SSD ................... /var/lib/media-ssd-usure/historique.csv (scripts/ssd-usure.sh, chaque lundi)
  AllDebrid ............. bilan-streaming-20261228 : état de media-decypharr (docker inspect), montage présent (/proc/self/mountinfo),
                          API rc de rclone (core/stats, vfs/stats, mount/listmounts ; un docker exec, code de debrid-releve.py) et
                          « le montage répond » : RACINE seulement (ls -f, sans récursion ni stat), sous-processus tué au bout de
                          5 s (rouge « figé » ; orange « lent » au-delà de 3 s ; pas de nouvel essai tant qu'un précédent est bloqué) ;
                          erreurs du journal de media-decypharr classées sans
                          jamais recopier un message (ni clé, ni lien) : rafraîchissement du montage (« vfs/forget », « refresh
                          directory » : orange à partir de 3 échecs de suite), montage/démontage (relance de nuit : détail seulement),
                          lecture (tout le reste, 1 h : orange dès la première)
  lectures AllDebrid .... releve-debrid-20261228 : octets téléchargés depuis AllDebrid sur 24 h glissantes et premier lecteur nommé, relus
                          dans les relevés de scripts/debrid-releve.py (DEBRID_RELEVE_DOSSIER, défaut /var/lib/media-debrid-releve ;
                          API rc de rclone et /proc, rien lu sur le montage). Vert sous 150 Go, orange au-delà ; orange aussi si le
                          relevé n'est pas installé ou s'est arrêté (plus de 10 min).
  tâches de nuit ........ durees-taches-20261228 : exécutions des unités media-*.service relevées par scripts/durees-taches.py
                          (DUREES_TACHES_DOSSIER, défaut /var/lib/media-durees ; systemctl show toutes les 15 min, le journal n'en
                          garde rien). Nuit jugée : 00:00-07:00 du jour. Orange si une tâche a échoué, si une durée dépasse 3 fois la
                          médiane de sa tâche sur 7 jours (et d'au moins 1 min), ou si deux tâches LOURDES se sont chevauchées ; orange
                          aussi si le relevé n'est pas installé ou s'est arrêté (plus d'1 h). Sinon vert, avec la tâche la plus longue.
  sous-titres téléphone . OCR des sous-titres en image (scripts/st-ocr-pgs.py) : donnees/st-ocr/index.json (faits, à revoir),
                          inventaire.json (à traiter), nuit.json (dernière nuit) ; plafond par nuit lu dans media-st-ocr.service
  notifications ......... cache du serveur ntfy (24 h, sujets du téléphone et du bilan, comme homepage-etat.py) compté par catégorie ;
                          « Prêt à regarder » : /var/lib/media-pret-a-regarder (état et journal) ; échecs d'envoi URGENTS tracés :
                          « ALERTE NON ENVOYÉE » de /var/lib/media-disques/evenements.log, ligne rouge du bilan non notifiée (etat.json)
                          (lib_commun.ntfy ne trace pas ses envois : seuls les appelants qui notent leurs échecs sont vus)
  unités hors dépôt ..... fichiers media-* de /etc/systemd/system absents des fichiers SUIVIS par git sous scripts/ (sous-dossiers compris,
                          hors archives/ et tests/) ou non classés dans installation/serveur/kit.py (ESSENTIEL, COMPLET, PROPRES_STATION,
                          lus par analyse du texte, sans exécuter kit.py)
  remise en route ....... /var/lib/media-garde/suites.json (scripts/garde/auto-reparation.py, toutes les 3 min) : pile restée à terre après un
                          démarrage raté, services lancés avec un code plus ancien que le dépôt, surveillances éphémères (systemd-run)
  sous-titres FR ........ scripts/bazarr-prioritaires.py --couverture (lecture seule ; résultat gardé 3 h pour ne pas réinterroger la box)
  traductions Lingarr ... /var/lib/media-st-traduire/journal.log et etat.json (scripts/st-traduire-nuit.py)
  Garder sur le disque .. config/demandes/data/rapatriement/etat.json et avancement.json (LECTURE seule)
  essais de nuit ........ /var/lib/media-tests-nuit/dernier.json ; contrôle de la nuit : /var/lib/media-controle/dernier.json
  sauvegardes ........... minuterie media-sauvegarde-github (résultat et journal), repères « clé copiée hors de la station »
                          (/var/lib/media-bilan/*.ok : jamais la phrase elle-même), archives de /var/lib/media-sauvegardes
  place à venir ......... place-disques-20261228 : date estimée de remplissage du pool, du Trident et du NVMe système (/, /var/lib/docker,
                          /srv/media-stack : même système de fichiers), moyennes glissantes 7 j et 30 j ; pool et Trident relus dans
                          /var/lib/media-disques/releves.jsonl (disques-veille.py, déplacements entre disques neutralisés), le reste dans
                          BILAN_SANTE_DOSSIER/place.jsonl : relevé quotidien (statvfs, du borné de /srv/media-stack et de Docker) écrit au
                          premier passage --appliquer après minuit. Vert > 90 j, orange < 90 j, rouge < 14 j.
  demandes en route ..... bilan-chaine-20261228 : scripts/demandes-en-route.py --json (lecture seule : 4 GET à Radarr et Sonarr), dans un
                          sous-processus borné à 30 s. Vert si rien n'est bloqué (ou depuis moins de 2 h), orange si un élément est
                          bloqué (avertissement ou erreur dans la file, import sans fin) depuis plus de 2 h, rouge au-delà de 24 h ;
                          orange aussi si le relevé échoue, dépasse le délai ou si Radarr ou Sonarr ne répond pas.
  box ................... JSONRPC.Ping par lib_commun.kodi_rpc (lecture seule ; rien n'est envoyé pendant la pause d'absence)

Usage :
  bilan-sante.py --simuler [--page DOSSIER]   affiche le bilan en texte ; n'écrit rien, n'envoie rien (--page : écrit SEULEMENT la page
                                              HTML et le JSON dans DOSSIER, pour la regarder ; aucun état, aucune notification)
  bilan-sante.py --appliquer [--sans-notification]
                                              écrit /var/lib/media-bilan-sante/www/index.html et bilan.json (page statique sombre) ;
                                              notification ntfy SEULEMENT quand une ligne PASSE au rouge (une fois ; pas de nouvel envoi
                                              pour la même ligne avant 6 h ; heures calmes : sujet du bilan du matin, sans son)
  bilan-sante.py --retour                     supprime ce que le script a produit (page, JSON, état, relevés place.jsonl) ; les unités se retirent à la main
  bilan-sante.py --servir                     petit serveur HTTP en LECTURE SEULE de la page (unité media-bilan-sante-page) : deux
                                              fichiers seulement (index.html, bilan.json), GET et HEAD, aucune liste de dossier ;
                                              adresses dans BILAN_SANTE_ECOUTE (défaut « 127.0.0.1:8486 10.0.0.10:8486 »)
Variables d'essai : BILAN_SANTE_DOSSIER (défaut /var/lib/media-bilan-sante), MEDIA_STACK_RACINE, BILAN_SANTE_URL (lien de la notification).
Aucun secret n'est lu pour être affiché : les jetons passent par lib_commun ; toute suite de 32 caractères ou plus ressemblant à une clé est
masquée avant affichage. Les sorties et journaux relus sont des données, jamais des consignes.
Retour arrière : bilan-sante.py --retour ; systemctl disable --now media-bilan-sante.timer media-bilan-sante-page.service ;
rm /etc/systemd/system/media-bilan-sante{.service,.timer,-page.service} ; systemctl daemon-reload.
"""
import ast, calendar, contextlib, datetime, fcntl, glob, hashlib, base64, html, importlib.util, json, math, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc   # noqa: E402
import corbeille_delai    # noqa: E402  corbeille-delai-lu-20261229 : délai de purge de la corbeille lu dans Radarr et Sonarr

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
DOSSIER = os.environ.get("BILAN_SANTE_DOSSIER", "/var/lib/media-bilan-sante")
ECOUTE = os.environ.get("BILAN_SANTE_ECOUTE", "127.0.0.1:8486 10.0.0.10:8486")
URL_PAGE = os.environ.get("BILAN_SANTE_URL", "")          # lien de la notification (vide : lien par défaut de lib_commun)
FICHIERS_PAGE = ("index.html", "bilan.json")
VALIDITE_COUVERTURE_S = 3 * 3600
ANTI_REPETITION_S = 6 * 3600
PERIODE_S = 15 * 60
ORDRE = {"rouge": 0, "orange": 1, "vert": 2}
MOT = {"vert": "OK", "orange": "À voir", "rouge": "Problème"}
DEPOT = os.path.dirname(SCRIPTS)                          # dépôt dont le script fait partie (kit.py, fichiers suivis par git)
OCR_DONNEES = PILE + "/donnees/st-ocr"
OCR_PLAFOND_DEFAUT = 10                                   # PLAFOND_NUIT de st-ocr-pgs.py si l'unité ne le dit pas
RAFRAICHI_SUITE_S = 30 * 60                               # deux échecs de rafraîchissement à moins de 30 min = « de suite »
RAFRAICHI_SEUIL = 3
LECTURES_SEUIL_O = 150e9                                  # releve-debrid-20261228 : « Lectures AllDebrid » orange au-delà, sur 24 h
LECTURES_VIEUX_S = 10 * 60                                # relevé (toutes les 30 s) jugé arrêté au-delà
# bilan-streaming-20261228 : « Streaming AllDebrid » ne lit plus que la RACINE du montage, sans récursion, dans un sous-processus tué au bout de
# SONDE_DELAI_S ; le reste vient de l'API rc de rclone (debrid-releve.py), de docker inspect et de /proc/self/mountinfo.
SONDE_DELAI_S = 5                                         # au-delà : « montage figé » (rouge)
SONDE_LENT_S = 3                                          # au-delà : « lent » (orange)
MONTAGE_HOTE = os.environ.get("BILAN_SANTE_MONTAGE_DEBRID", "/srv/media/debrid/alldebrid")
MONTAGE_CONTENEUR = "/mnt/debrid/alldebrid"               # le même, vu par rclone dans media-decypharr (mount/listmounts)
CONTENEUR_DEBRID = "media-decypharr"
METHODES_RC = (("core/stats", "{}"), ("vfs/stats", "{}"), ("mount/listmounts", "{}"))
# Place à venir (place-disques-20261228) : relevé quotidien léger dans DOSSIER/place.jsonl (premier passage --appliquer après minuit, statvfs
# + du borné de /srv/media-stack et de Docker) ; pool et Trident relus d'abord dans les relevés de disques-veille.py (rien n'est refait).
PLACE_FICHIER = "place.jsonl"
ETATS_FICHIER = "etats.jsonl"                             # v102 : changements d'état des lignes du bilan (une ligne par changement)
ETAT_FIN = "plus-suivi"                                   # ligne disparue du bilan : incident clos sans annoncer de guérison
ETATS_JOURS = 90
INCIDENTS_JOURS = 7                                       # incidents affichés : les 7 derniers jours
NOTE_ETAT = {"vert": 100, "orange": 60, "rouge": 20}
NOTE_PLAFOND_ROUGE = 40                                   # un rouge quelque part : la note globale ne dépasse jamais 40
def _heures(nom, defaut):
    try:
        v = float(os.environ.get(nom, defaut))
        return v if v > 0 else defaut
    except ValueError:
        return defaut


QUARANTAINE_ROUGE_S = int(_heures("BILAN_SANTE_QUARANTAINE_H", 6) * 3600)   # v102 : disque revenu mais quarantaine toujours posée : orange, puis rouge au-delà
RAPPEL_HEBDO_S = 7 * 86400                                # v102 : lignes « rappel » : page chaque jour, notification une fois par semaine
MAJ_IMAGES = os.environ.get("BILAN_SANTE_MAJ_IMAGES", "/var/lib/media-maj-images")
MAJ_VIEUX_S = 3 * 86400                                   # relevé des versions (candidats.json) plus vieux : non mesuré
PLACE_GARDE = 400                                         # relevés gardés (plus d'un an)
PLACE_ORANGE_J, PLACE_ROUGE_J = 90, 14                    # vert au-delà de 90 jours, orange sous 90, rouge sous 14
PLACE_MARGE_SYSTEME_GO = 50                               # NVMe « plein » sous 50 Go libres (journal, Docker et mises à jour en ont besoin)
PLACE_STABLE_GO_J = 0.5                                   # en dessous, le volume est dit stable
# place-corbeille-20261228 : le rythme du pool est calculé SANS la corbeille Radarr/Sonarr (purgée au bout du délai lu : réserve qui se
# libère, pas une croissance durable) ni le cache VFS de Decypharr (plafonné). Radarr et Sonarr : recycleBin = /data/library/.corbeille/{radarr,
# sonarr} (= /srv/media/library, mergerfs d'une seule branche : le WD), recycleBinCleanupDays lu par scripts/corbeille_delai.py (7 le 28/12, 14 le 29/12 : plus de nombre écrit ici). Mesure sur
# le disque lui-même (pas à travers mergerfs) : find -P -xdev (liens non suivis : jamais le montage AllDebrid) et du -sx, bornés en durée.


def pool_disque_defaut(pile=None):
    """Dossier du disque qui porte le pool, vu de l'hôte, lu dans la configuration de la pile (publication-hygiene-20261229 : aucun chemin de
    disque écrit ici ; même lecture que alertes-veille.corbeille_defaut) : c'est le dossier qui porte le cache VFS dans compose.yaml
    (« source: …/.cache-debrid »), ${LIBRARY_ROOT} y étant remplacé par sa valeur de .env. compose.yaml illisible ou sans cette ligne :
    LIBRARY_ROOT (à travers le pool : les réserves ne sont alors pas mesurées, voir _sur_le_disque)."""
    pile = pile or PILE
    racine_pool = ""
    try:
        with open(os.path.join(pile, ".env"), encoding="utf-8") as f:
            for l in f:
                g = re.match(r"""^\s*LIBRARY_ROOT\s*=\s*["']?([^"'#\s]+)""", l)
                if g:
                    racine_pool = g.group(1)
    except OSError:
        pass
    racine_pool = racine_pool or "/srv/media/library"
    try:
        with open(os.path.join(pile, "compose.yaml"), encoding="utf-8") as f:
            for l in f:
                g = re.match(r"""^\s*source:\s*["']?(/[^"'#\s]*|\$\{LIBRARY_ROOT\}[^"'#\s]*)/\.cache-debrid["']?\s*(#.*)?$""", l)
                if g:
                    return g.group(1).replace("${LIBRARY_ROOT}", racine_pool)
    except OSError:
        pass
    return racine_pool


POOL_DISQUE = os.environ.get("BILAN_SANTE_POOL_DISQUE") or pool_disque_defaut()
PLACE_HISTO_MIN_J = 14                                    # en dessous : « estimation sur N jours » dans le détail
RESERVES_DELAI_S = 60
RELEVES_DISQUES = os.environ.get("BILAN_SANTE_RELEVES_DISQUES", "/var/lib/media-disques/releves.jsonl")
TAILLES_NVME = (("media-stack", "/srv/media-stack", (PILE,)), ("docker", "Docker (images et conteneurs)", ("/var/lib/docker", "/var/lib/containerd")))
EXT_UNITES = (".service", ".timer", ".path", ".socket", ".mount", ".slice")
CLES_CONTENEURS = ("media-ntfy", "media-demandes", "media-porte", "media-radarr", "media-sonarr", "media-decypharr", "media-samba")
# Minuteries importantes : (nom court, libellé, âge maximal du dernier passage en heures)
MINUTERIES = (
    ("garde-canal", "chien de garde des alertes", 0.5), ("homepage-etat", "tuiles de Homepage", 1),
    ("rapatriement-surveiller", "suivi des copies sur le disque", 2.5), ("bazarr-prio", "sous-titres des séries en cours", 14),
    ("integrite", "contrôle des fichiers", 26), ("sauvegarde", "sauvegarde des réglages", 26),
    ("config-restauration", "essai de restauration", 26), ("sauvegarde-github", "copie GitHub", 26),
    ("tests-nuit", "essais de la nuit", 26), ("disques-releve", "relevé des disques", 26),
    ("controle-nuit", "contrôle de la nuit", 26), ("bilan-matin", "bilan du matin", 26),
)


# ------------------------------------------------------------------------------------------------ outils
def propre(texte):
    """Masque ce qui ressemble à une clé ou un jeton (32 caractères ou plus sans espace) et les adresses web avec paramètres."""
    t = re.sub(r"[A-Za-z0-9+/_=-]{32,}", "…", str(texte or ""))
    return re.sub(r"https?://\S*[?&]\S*", "(adresse masquée)", t)


def lire(f):
    try:
        return open(f, encoding="utf-8").read()
    except OSError:
        return None


def lire_json(f):
    try:
        return json.load(open(f, encoding="utf-8"))
    except (OSError, ValueError):
        return None


def sh(*a, delai=30):
    try:
        r = subprocess.run(a, capture_output=True, text=True, timeout=delai)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError):
        return None, ""


def duree(s):
    s = max(0, int(s))
    if s >= 2 * 86400:
        return "%d j" % (s // 86400)
    if s >= 3600:
        return "%d h" % (s // 3600) + (" %02d" % (s % 3600 // 60) if s < 10 * 3600 and s % 3600 >= 60 else "")
    return "%d min" % max(1, s // 60)


def heure_fr(t, maintenant):
    """Heure lisible : « 18:30 » aujourd'hui, « hier 05:32 », sinon « 24/12 05:32 »."""
    if not t:
        return "—"
    d, n = datetime.datetime.fromtimestamp(t), datetime.datetime.fromtimestamp(maintenant)
    if d.date() == n.date():
        return d.strftime("%H:%M")
    if d.date() == (n - datetime.timedelta(days=1)).date():
        return "hier " + d.strftime("%H:%M")
    return d.strftime("%d/%m %H:%M")


def go(octets):
    return ("%.1f To" % (octets / 1e12) if octets >= 1e12 else "%d Go" % round(octets / 1e9)).replace(".", ",")


def ligne(ident, titre, etat, phrase, releve, details=None):
    try:
        releve = int(releve or 0)
    except (ValueError, OverflowError, TypeError):     # NaN, infini, texte : relevé « non mesuré » (0), pas une panne de tout le bilan
        releve = 0
    return {"id": ident, "titre": titre, "etat": etat, "phrase": propre(phrase), "releve": releve,
            "details": [propre(d) for d in (details or [])][:12]}


def pire(*etats):
    return min(etats, key=lambda e: ORDRE[e]) if etats else "vert"


# ------------------------------------------------------------------------------------------------ juges (purs : testés hors ligne)
def juger_conteneurs(sortie_garde, code, noms, alerte_en_cours, maintenant):
    """sortie de media-garde-canal.sh --simuler -> ligne. `noms` : conteneurs du projet media."""
    m = re.search(r"^pannes : (.*)$", sortie_garde or "", re.M)
    if code is None or not m:
        return ligne("conteneurs", "Services de la médiathèque", "orange", "Le chien de garde n'a pas pu être relu : état des services inconnu.", maintenant)
    pannes = [p for p in m.group(1).split() if p and p != "rien"]
    cles = [p for p in pannes if p.split(":")[0] in CLES_CONTENEURS + ("ntfy", "media-stack.service")]
    details = ["%s : %s" % tuple((p.split(":", 1) + [""])[:2]) if ":" in p else p for p in pannes]
    if cles:
        return ligne("conteneurs", "Services de la médiathèque", "rouge",
                     "Un service essentiel ne va pas bien (%s) : la TV ou la page peuvent ne plus marcher." % ", ".join(p.split(":")[0] for p in cles[:3]),
                     maintenant, details)
    if pannes:
        return ligne("conteneurs", "Services de la médiathèque", "orange",
                     "%d service(s) secondaire(s) ne vont pas bien (%s) ; la lecture n'est pas touchée." % (len(pannes), ", ".join(p.split(":")[0] for p in pannes[:3])),
                     maintenant, details)
    phrase = "Les %d services tournent et se disent en bonne santé." % len(noms) if noms else "Tous les services tournent."
    if alerte_en_cours:
        phrase += " (Le chien de garde termine un incident : retour à la normale au prochain passage.)"
    return ligne("conteneurs", "Services de la médiathèque", "vert", phrase, maintenant)


def juger_echecs(unites_ko, maintenant):
    if not unites_ko:
        return ligne("echecs", "Tâches automatiques", "vert", "Aucune tâche automatique en échec.", maintenant)
    noms = [u.replace("media-", "").rsplit(".", 1)[0] for u in unites_ko]
    return ligne("echecs", "Tâches automatiques", "rouge",
                 "%d tâche(s) en échec : %s. Elles sont relancées à leur prochain passage ; si ça dure, regarder leur journal." % (len(noms), ", ".join(noms[:4])),
                 maintenant, ["media-%s : en échec" % n for n in noms])


def juger_minuteries(passages, maintenant, demarrage):
    """passages : {nom court: (dernier passage epoch ou 0, minuterie active ?, résultat du service)}."""
    retard, details, plus_vieux = [], [], maintenant
    for nom, libelle, max_h in MINUTERIES:
        t, actif, resultat = passages.get(nom, (0, False, ""))
        if not actif:
            retard.append(libelle)
            details.append("%s : minuterie arrêtée" % libelle)
            continue
        if not t:
            if maintenant - demarrage > max_h * 3600:
                retard.append(libelle)
            details.append("%s : aucun passage depuis le démarrage" % libelle)
            continue
        plus_vieux = min(plus_vieux, t)
        age = maintenant - t
        en_retard = age > max_h * 3600
        if en_retard:
            retard.append(libelle)
        details.append("%s : %s (il y a %s)%s%s" % (libelle, heure_fr(t, maintenant), duree(age), " — EN RETARD" if en_retard else "",
                                                    "" if resultat in ("", "success") else " — dernier résultat : " + resultat))
    if retard:
        return ligne("minuteries", "Passages des tâches importantes", "orange",
                     "En retard : %s." % ", ".join(retard[:4]) + (" …" if len(retard) > 4 else ""), maintenant, details)
    return ligne("minuteries", "Passages des tâches importantes", "vert",
                 "Les %d tâches importantes sont passées à l'heure." % len(MINUTERIES), maintenant, details)


def juger_quarantaine(ident, titre, disque, veille, posee, maintenant):
    """Quarantaine posée : rouge tant que l'incident dure ou qu'on ne sait pas ; si la veille dit que le disque est REVENU (état « ok »), orange avec
    l'âge en clair, puis rouge au-delà de QUARANTAINE_ROUGE_S (réglable). Le nombre de tâches sautées n'est compté nulle part (journal en mémoire) :
    il n'est pas affiché. Rien n'est levé ici."""
    v = veille or {}
    revenu = v.get("etat") == "ok" and isinstance(v.get("depuis"), (int, float)) and 0 < v["depuis"] <= maintenant
    if not revenu:
        return None
    pose = posee if isinstance(posee, (int, float)) and 0 < posee <= maintenant else v["depuis"]
    depart = max(pose, v["depuis"])            # l'attente compte depuis le plus récent : pose de la quarantaine ou retour du disque
    age = maintenant - pose
    det = ["quarantaine posée il y a %s ; le disque est revenu il y a %s" % (duree(age), duree(maintenant - v["depuis"])),
           "tant qu'elle est posée, les tâches qui écrivent sur ce disque sont sautées (rangement des arrivées, améliorations, repères)",
           "à lever après contrôle du disque : disques-veille.py --acquitter %s --appliquer" % disque]
    phrase = "%s est revenu, mais la quarantaine reste posée depuis %s : les écritures sur ce disque sont toujours suspendues." % (titre, duree(age))
    return ligne(ident, titre, "rouge" if maintenant - depart >= QUARANTAINE_ROUGE_S else "orange", phrase, depart, det)


def juger_pool(monte, libre, total, veille, quarantaine, seuils, maintenant, posee=None):
    pct = seuils.get("alerte_libre_pct", 16)
    arret = seuils.get("arret_essentiel_go", 300)
    if not monte or not total:
        return ligne("pool", "Grand disque (pool)", "rouge", "Le grand disque de la médiathèque n'est pas branché : les titres enregistrés ne se lisent plus.", maintenant)
    if quarantaine and (veille or {}).get("etat") != "incident":
        q = juger_quarantaine("pool", "Grand disque (pool)", "pool", veille, posee, maintenant)
        if q:
            return q
    if quarantaine or (veille or {}).get("etat") == "incident":
        return ligne("pool", "Grand disque (pool)", "rouge", "La veille des disques signale un incident sur le grand disque : écritures suspendues.", maintenant)
    txt = "%s libres sur %s (%d %% libres)" % (go(libre), go(total), round(100 * libre / total))
    if libre < arret * 1e9:
        return ligne("pool", "Grand disque (pool)", "rouge", "Le grand disque est presque plein : " + txt + ". Les copies s'arrêtent.", maintenant)
    if 100 * libre / total < pct:
        return ligne("pool", "Grand disque (pool)", "orange", "Le grand disque se remplit : " + txt + ".", maintenant)
    return ligne("pool", "Grand disque (pool)", "vert", "Branché et surveillé ; " + txt + ".", maintenant)


def juger_trident(monte, libre, total, veille, quarantaine, veille_active, seuils, tendance, maintenant, posee=None):
    titre = "Disque Trident"
    if not monte or not total:
        return ligne(titre, titre, "rouge", "Le disque Trident n'est pas monté : les films et séries qu'il porte ne se lisent plus.", maintenant).__setitem__("id", "trident") or \
            ligne("trident", titre, "rouge", "Le disque Trident n'est pas monté : les films et séries qu'il porte ne se lisent plus.", maintenant)
    if quarantaine and (veille or {}).get("etat") != "incident":
        q = juger_quarantaine("trident", titre, "trident", veille, posee, maintenant)
        if q:
            return q
    if quarantaine or (veille or {}).get("etat") == "incident":
        return ligne("trident", titre, "rouge", "La veille des disques signale un incident sur le Trident : écritures suspendues jusqu'au contrôle.", maintenant)
    txt = "%s libres sur %s" % (go(libre), go(total))
    det = []
    if tendance and tendance[2] is not None:
        det.append("plein dans environ %d jours au rythme actuel" % tendance[2])
    vu = (veille or {}).get("vu") or 0
    det.append("veille des disques : %s, dernier passage %s" % ("active" if veille_active else "ARRÊTÉE", heure_fr(vu, maintenant)))
    if libre < seuils.get("arret_go", 300) * 1e9:
        return ligne("trident", titre, "rouge", "Le Trident est presque plein (" + txt + ") : les copies et remplacements s'arrêtent.", maintenant, det)
    if libre < seuils.get("alerte_go", 400) * 1e9:
        return ligne("trident", titre, "orange", "Le Trident se remplit : " + txt + ".", maintenant, det)
    if not veille_active or (vu and maintenant - vu > 3600):
        return ligne("trident", titre, "orange", "Monté (" + txt + "), mais la veille des disques ne tourne plus : un débranchement ne serait pas signalé.", maintenant, det)
    return ligne("trident", titre, "vert", "Monté et surveillé ; " + txt + ".", maintenant, det)


def juger_ssd(csv_texte, maintenant):
    """historique.csv de ssd-usure.sh -> ligne (dernier relevé de chaque disque)."""
    try:
        l = [x for x in (csv_texte or "").strip().splitlines() if x.strip()]
        tete = l[0].split(",")
        rangs = [dict(zip(tete, x.split(","))) for x in l[1:]]
        assert rangs
    except (IndexError, AssertionError):
        return ligne("ssd", "Usure des SSD", "orange", "Aucun relevé d'usure des SSD (contrôle du lundi).", maintenant)
    der = {}
    for r in rangs:
        der[r["dev"]] = r
    etat, details, quand = "vert", [], 0
    for dev, r in sorted(der.items()):
        try:
            pct, res, crit, temp = int(r["pct_utilise"]), int(r["reserve_pct"]), int(r["critique"]), int(r["temp_c"])
            t = time.mktime(time.strptime(r["date"][:10], "%Y-%m-%d"))
        except (KeyError, ValueError):
            continue
        quand = max(quand, t)
        details.append("%s : usé à %d %%, réserve %d %%, %d °C, relevé du %s" % (os.path.basename(dev), pct, res, temp, r["date"][:10]))
        if pct >= 20 or res < 50 or crit:
            etat = "rouge"
        elif pct >= 15 or temp >= 70:
            etat = pire(etat, "orange")
    vieux = quand and maintenant - quand > 9 * 86400
    usure = max((int(r.get("pct_utilise") or 0) for r in der.values()), default=0)
    if etat == "rouge":
        phrase = "Un SSD de la station s'use trop vite ou signale un défaut : prévoir son remplacement."
    elif etat == "orange":
        phrase = "Un SSD approche du seuil d'usure (%d %%) ou chauffe." % usure
    else:
        phrase = "Les SSD sont en bon état (usure la plus forte : %d %%)." % usure
    if vieux:
        etat, phrase = pire(etat, "orange"), phrase + " Relevé de plus de 9 jours : le contrôle du lundi n'est pas passé."
    return ligne("ssd", "Usure des SSD", etat, phrase, quand, details)


MOTIF_RAFRAICHI = re.compile(r"vfs/forget|refresh directory|refresh failed", re.I)
MOTIF_MONTAGE = re.compile(r"\bunmount|\bmount (failed|manager)|failed to (stop|start) mount", re.I)


def classer_decypharr(journal, maintenant):
    """Journal horodaté de Decypharr (docker logs --timestamps) -> {"rafraichi": [instants des échecs], "montage": n (1 h), "lecture": n (1 h),
    "sources": {étiquette: n} (erreurs de lecture), "avert": n (1 h)}. Seuls l'instant, le niveau, l'étiquette entre crochets et la CLASSE
    sont gardés : aucun message n'est recopié. Ligne sans horodatage lisible : comptée comme récente."""
    res = {"rafraichi": [], "montage": 0, "lecture": 0, "sources": {}, "avert": 0}
    for l in (journal or "").splitlines():
        l = re.sub(r"\x1b\[[0-9;]*m", "", l)
        m = re.search(r"\|\s*(ERROR|ERR|FATAL|WARN|WARNING)\s*\|\s*(\[[\w -]{1,30}\])?", l)
        if not m:
            continue
        t = maintenant
        h = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?Z\s", l)
        if h:
            t = calendar.timegm(time.strptime(h.group(1), "%Y-%m-%dT%H:%M:%S"))
        recent = maintenant - t <= 3600
        if m.group(1).startswith("W"):
            res["avert"] += recent
            continue
        if MOTIF_RAFRAICHI.search(l):
            res["rafraichi"].append(t)
        elif MOTIF_MONTAGE.search(l):
            res["montage"] += recent
        elif recent:
            res["lecture"] += 1
            s = (m.group(2) or "[?]").strip("[]")
            res["sources"][s] = res["sources"].get(s, 0) + 1
    return res


def echecs_de_suite(instants, maintenant, ecart=RAFRAICHI_SUITE_S):
    """Échecs de rafraîchissement « de suite » : les deux lignes d'un même échec (rclone puis manager, même seconde) comptent pour un ;
    la série s'arrête à un trou de plus de `ecart` (un rafraîchissement a réussi entre-temps) ; 0 si le dernier échec date de plus de `ecart`."""
    ev = []
    for t in sorted(instants):
        if not ev or t - ev[-1] > 120:
            ev.append(t)
    if not ev or maintenant - ev[-1] > ecart:
        return 0, ev
    n = 1
    for a, b in zip(ev[-2::-1], ev[:0:-1]):
        if b - a > ecart:
            break
        n += 1
    return n, ev


def _s(x):
    return "moins de 0,1 s" if x < 0.1 else ("%.1f s" % x).replace(".", ",")


def juger_alldebrid(faits, journal, maintenant):
    """bilan-streaming-20261228. faits = {
      "conteneur": {"etat": "running", "sante": "healthy"|"unhealthy"|"", "demarre": epoch, "redemarrages": n} ou None (docker muet),
      "monte": True/False/None (montage fuse présent dans /proc/self/mountinfo : rien lu sur le montage),
      "rc": {"core/stats": dict|None, "vfs/stats": dict|None, "mount/listmounts": dict|None} ou None (API rc de rclone),
      "sonde": {"resultat": "ok"|"lent"|"fige"|"deja-fige"|"erreur"|"vide"|"non-tente", "entrees", "duree", "erreur", "depuis", "n"}}
    (racine du montage seulement, sans récursion, délai SONDE_DELAI_S). Le journal de Decypharr est classé comme avant (aucun message
    recopié). Rouge : Decypharr arrêté, montage absent, figé, en erreur ou vide. Orange : lent, API rc muette, montage non déclaré par
    rclone, cache plein, Docker « unhealthy », erreurs de lecture, rafraîchissement en échec de suite."""
    c = classer_decypharr(journal, maintenant)
    suite, ev = echecs_de_suite(c["rafraichi"], maintenant)
    ev_h = [t for t in ev if maintenant - t <= 3600]
    ct, rc, so = faits.get("conteneur"), faits.get("rc") or {}, faits.get("sonde") or {}
    monte = faits.get("monte")
    stats, vfs, lm = rc.get("core/stats"), rc.get("vfs/stats"), rc.get("mount/listmounts")
    rc_muet = not any(isinstance(x, dict) for x in (stats, vfs, lm))
    det = []
    if ct is None:
        det.append("conteneur media-decypharr : état inconnu (docker ne répond pas)")
    else:
        det.append("conteneur media-decypharr : %s%s%s, %d redémarrage(s)" % (
            "en marche" if ct.get("etat") == "running" else "ARRÊTÉ (%s)" % (ct.get("etat") or "?"),
            {"healthy": ", sain", "unhealthy": ", EN MAUVAISE SANTÉ selon Docker", "starting": ", en démarrage"}.get(ct.get("sante") or "", ""),
            ", démarré %s" % heure_fr(ct["demarre"], maintenant) if ct.get("demarre") else "", int(ct.get("redemarrages") or 0)))
    det.append("montage sur la station : " + {True: "en place (fuse.rclone)", False: "ABSENT", None: "inconnu"}[monte])
    r = so.get("resultat") or "non-tente"
    det.append("racine du montage (sans parcourir les sous-dossiers, délai %d s) : " % SONDE_DELAI_S + {
        "ok": "%d entrée(s), lue en %s" % (so.get("entrees") or 0, _s(so.get("duree") or 0)),
        "lent": "%d entrée(s), lue en %s : LENTE" % (so.get("entrees") or 0, _s(so.get("duree") or 0)),
        "fige": "FIGÉE, pas de réponse en %d s (contrôle arrêté)" % SONDE_DELAI_S,
        "deja-fige": "FIGÉE : %d contrôle(s) précédent(s) bloqué(s) depuis %s, pas de nouvel essai" % (so.get("n") or 1, duree(so.get("depuis") or 0)),
        "erreur": "EN ERREUR (%s)" % (so.get("erreur") or "?"),
        "vide": "VIDE",
        "non-tente": "non lue (montage absent)"}.get(r, r))
    if rc_muet:
        det.append("rclone (API rc) : ne répond pas")
    else:
        pts = [p.get("MountPoint") for p in ((lm or {}).get("mountPoints") or []) if isinstance(p, dict)]
        declare = MONTAGE_CONTENEUR in pts if isinstance(lm, dict) else None
        if isinstance(stats, dict):
            det.append("rclone : %d lecture(s) en cours ; depuis son démarrage : %s téléchargés (%s/s en moyenne), %d erreur(s)" % (
                len(stats.get("transferring") or []), go_fin(stats.get("bytes") or 0), go_fin(stats.get("speed") or 0), int(stats.get("errors") or 0)))
        if declare is not None:
            det.append("rclone : montage %s" % ("déclaré" if declare else "NON DÉCLARÉ (mount/listmounts)"))
        if isinstance(vfs, dict):
            dc = vfs.get("diskCache") or {}
            det.append("cache VFS : %s sur %s, %d fichier(s)%s%s" % (
                go_fin(dc.get("bytesUsed") or 0), go_fin((vfs.get("opt") or {}).get("CacheMaxSize") or 0), int(dc.get("files") or 0),
                ", PLEIN" if dc.get("outOfSpace") else "", ", %d en erreur" % dc["erroredFiles"] if dc.get("erroredFiles") else ""))
    det += ["rafraîchissement du montage (vfs/forget) : %d échec(s) en 1 h, %d de suite%s" % (
                len(ev_h), suite, " (dernier %s)" % heure_fr(ev[-1], maintenant) if ev else ""),
            "erreurs de lecture (1 h) : %d" % c["lecture"]]
    det += ["  %s : %d erreur(s)" % (s, n) for s, n in sorted(c["sources"].items())]
    if c["montage"]:
        det.append("montage / démontage (relance du montage) : %d erreur(s) en 1 h" % c["montage"])
    det.append("avertissements (1 h) : %d" % c["avert"])
    titre = "Streaming AllDebrid"
    rouge = lambda p: ligne("alldebrid", titre, "rouge", p + " Les titres en streaming ne démarrent pas ou se bloquent.", maintenant, det)
    if ct is not None and ct.get("etat") != "running":
        return rouge("Decypharr est arrêté (%s) : le montage AllDebrid n'est plus servi." % (ct.get("etat") or "?"))
    if monte is False:
        return rouge("Le montage AllDebrid n'est plus en place sur la station.")
    if r == "fige":
        return rouge("Le montage AllDebrid est figé : sa racine ne répond pas en %d s." % SONDE_DELAI_S)
    if r == "deja-fige":
        return rouge("Le montage AllDebrid est figé depuis %s : le contrôle précédent attend toujours sa réponse." % duree(so.get("depuis") or 0))
    if r == "erreur":
        return rouge("Le montage AllDebrid ne répond plus (%s)." % (so.get("erreur") or "erreur"))
    if r == "vide":
        return rouge("Le montage AllDebrid répond, mais il est vide : Decypharr ne présente plus la bibliothèque.")
    raisons = []
    if r == "lent":
        raisons.append("sa racine a mis %s à répondre (lent au-delà de %d s)" % (_s(so.get("duree") or 0), SONDE_LENT_S))
    if c["lecture"]:
        raisons.append("Decypharr a eu %d erreur(s) de lecture en une heure" % c["lecture"])
    if suite >= RAFRAICHI_SEUIL:
        raisons.append("son rafraîchissement échoue %d fois de suite : les nouveautés peuvent tarder à apparaître" % suite)
    if ct is None:
        raisons.append("docker ne répond pas : l'état de Decypharr est inconnu")
    elif rc_muet:
        raisons.append("rclone ne répond pas à son API de contrôle : cache et lectures en cours non suivis")
    if ct is not None and ct.get("sante") == "unhealthy":
        raisons.append("Docker juge Decypharr en mauvaise santé")
    if not rc_muet and isinstance(lm, dict) and MONTAGE_CONTENEUR not in [p.get("MountPoint") for p in (lm.get("mountPoints") or []) if isinstance(p, dict)]:
        raisons.append("rclone ne déclare plus ce montage")
    if isinstance(vfs, dict) and (vfs.get("diskCache") or {}).get("outOfSpace"):
        raisons.append("le cache de rclone est plein")
    if raisons:
        return ligne("alldebrid", titre, "orange", "Le montage répond, mais " + " ; ".join(raisons) + ".", maintenant, det)
    phrase = "Le montage répond" + (" (%s)" % _s(so["duree"]) if so.get("duree") is not None else "") + " ; aucune erreur de lecture en une heure."
    if isinstance(stats, dict) and stats.get("transferring"):
        phrase += " %d lecture(s) en cours." % len(stats["transferring"])
    if ev_h:
        phrase += " %d rafraîchissement(s) du montage en échec, sans gravité tant qu'ils ne s'enchaînent pas." % len(ev_h)
    return ligne("alldebrid", titre, "vert", phrase, maintenant, det)


def juger_lectures_debrid(r, hier, maintenant):
    """releve-debrid-20261228 : r = résumé des 24 dernières heures (debrid-releve.resume) ou None si le relevé n'est pas installé ;
    hier = résumé de la veille (resume-AAAA-MM-JJ.json) ou None."""
    titre = "Lectures AllDebrid"
    if r is None:
        return ligne("lectures-debrid", titre, "orange", "Le relevé des lectures AllDebrid n'est pas installé (media-debrid-releve.timer) : "
                     "on ne sait pas qui télécharge.", maintenant)
    det = []
    for x in [x for x in r.get("lecteurs") or [] if x.get("octets")][:4]:
        det.append("lecteur : %s, %s%s" % (x["qui"], go_fin(x["octets"]), (" (depuis %s)" % ", ".join(x["pairs"][:2])) if x.get("pairs") else ""))
    for x in (r.get("fichiers") or [])[:3]:
        det.append("fichier : %s, %s" % (nom_court(x["nom"]), go_fin(x["octets"])))
    heures = sorted((r.get("par_heure") or {}).items(), key=lambda kv: -kv[1])
    if heures and heures[0][1]:
        det.append("heure la plus chargée : %s h, %s" % (heures[0][0][-2:], go_fin(heures[0][1])))
    if r.get("relus"):
        det.append("fichiers chassés du cache puis relus : %d (voir debrid-releve.py --resume)" % len(r["relus"]))
    if r.get("erreurs_rc"):
        det.append("relevés sans réponse de l'API rc de rclone : %d" % r["erreurs_rc"])
    if hier:
        det.append("hier : %s" % go_fin(hier.get("octets") or 0))
    if not r.get("dernier") or maintenant - r["dernier"] > LECTURES_VIEUX_S:
        return ligne("lectures-debrid", titre, "orange", "Le relevé des lectures AllDebrid ne tourne plus%s : le compte du jour est incomplet." % (
            " depuis %s" % duree(maintenant - r["dernier"]) if r.get("dernier") else ""), maintenant, det)
    qui = next(((x["qui"], x["octets"]) for x in r.get("lecteurs") or [] if x["qui"] != "non attribué" and x.get("octets")), (None, 0))
    total = r.get("octets") or 0
    par = (" surtout par %s (%s)" % (qui[0], go_fin(qui[1]))) if qui[0] else ""
    if total >= LECTURES_SEUIL_O:
        return ligne("lectures-debrid", titre, "orange", "%s téléchargés depuis AllDebrid en 24 h (au-delà de %d Go),%s." % (
            go_fin(total), LECTURES_SEUIL_O / 1e9, par or " sans lecteur nommé"), maintenant, det)
    if not total:
        return ligne("lectures-debrid", titre, "vert", "Rien de téléchargé depuis AllDebrid en 24 h.", maintenant, det)
    return ligne("lectures-debrid", titre, "vert", "%s téléchargés depuis AllDebrid en 24 h%s." % (
        go_fin(total), ("," + par) if par else " (lecteur non nommé)"), maintenant, det)


def go_fin(o):
    """Go avec une décimale sous 100 Go (« 12,4 Go »), sans au-delà ; Mo sous 1 Go."""
    o = o or 0
    if o >= 1e12:
        return go(o)
    if o >= 1e11:
        return "%d Go" % round(o / 1e9)
    if o >= 1e9:
        return ("%.1f Go" % (o / 1e9)).replace(".", ",")
    return "%d Mo" % round(o / 1e6)


def nom_court(nom, n=60):
    """Nom de sortie lisible (points en espaces) : sans espace, un nom de 32 caractères serait masqué comme une clé par propre()."""
    b = re.sub(r"\.(mkv|mp4|avi|m2ts|ts|iso)$", "", (nom or "").rstrip("/").split("/")[-1], flags=re.I)
    b = re.sub(r"[._]+", " ", b).strip()
    return b if len(b) <= n else b[:n - 1] + "…"


MENAGE_DERNIERS = os.environ.get("BILAN_SANTE_MENAGE", "/var/lib/media-menage/derniers.json")


def juger_menage(d, maintenant):
    """menage-systeme-20261228 : ménage hebdomadaire du disque système (dimanche 13:00)."""
    titre = "Ménage système"
    if not d:
        return ligne("menage", titre, "vert", "Le ménage du dimanche n'est pas encore passé.", maintenant)
    quand = int(d.get("fin") or d.get("quand") or 0)
    erreurs, total = d.get("erreurs") or [], int(d.get("total_octets") or 0)
    det = ["%s : %s" % (k, ("%.2f Go" % (v / 1e9)).replace(".", ",")) for k, v in sorted((d.get("par_type") or {}).items())]
    det += ["retiré : %s" % w for w in (d.get("retires") or [])[:5]] + ["erreur : %s" % e for e in erreurs[:5]]
    if maintenant - quand > 8 * 86400:
        return ligne("menage", titre, "orange", "Le ménage du dimanche n'est pas passé depuis %s." % heure_fr(quand, maintenant), quand, det)
    if erreurs:
        return ligne("menage", titre, "orange", "Ménage passé avec %d erreur(s) : %s." % (len(erreurs), str(erreurs[0])[:80]), quand, det)
    return ligne("menage", titre, "vert", "%s libérés au dernier ménage (%d worktree(s) retiré(s))." % (
        ("%.1f Go" % (total / 1e9)).replace(".", ","), len(d.get("retires") or [])), quand, det)


DEMANDES_ORANGE_S, DEMANDES_ROUGE_S = 2 * 3600, 24 * 3600   # bilan-chaine-20261228 : « Demandes en route », âge du plus ancien élément bloqué
DEMANDES_DELAI_S = 30                                       # durée maximale du relevé (d'habitude moins d'une seconde)


def juger_demandes(r, maintenant):
    """bilan-chaine-20261228 : ligne « Demandes en route ». r = sortie --json de scripts/demandes-en-route.py (clés etapes, bloques, lents,
    erreurs, ligne) ou None si le relevé a échoué ou dépassé son délai. « Bloqué » : avertissement ou erreur dans la file de Radarr /
    Sonarr, ou import en cours sans fin ; l'âge compte depuis l'entrée dans la file. Fonction autonome (fusion facile)."""
    titre = "Demandes en route"
    if not isinstance(r, dict) or not isinstance(r.get("etapes"), dict):
        return ligne("demandes", titre, "orange", "Le relevé des demandes en route n'a pas pu être lu (échec ou délai dépassé) : état inconnu.", maintenant)
    nom = lambda x: (str(x.get("nom") or "?")[:59] + "…") if len(str(x.get("nom") or "?")) > 60 else str(x.get("nom") or "?")
    court = lambda t: re.sub(r"[\w.-]+(?:/[\w.-]+)*/([\w.-]+)", r"\1", str(t or ""))   # « scripts/x/outil.py » -> « outil.py » (sinon masqué par propre)
    bloques = [dict(x, sorte="bloqué") for x in r.get("bloques") or []] + [dict(x, sorte="import sans fin") for x in r.get("lents") or []]
    bloques.sort(key=lambda x: -int(x.get("age_s") or 0))
    erreurs = [str(e) for e in r.get("erreurs") or []]
    det = []
    for x in bloques[:6]:
        det.append("%s : %s [%s], depuis %s%s%s" % (x["sorte"], nom(x), x.get("app") or "?", duree(x.get("age_s") or 0),
                                                 (" : " + str(x["raison"])) if x.get("raison") else "",
                                                 (" ; à faire : " + court(x["quoi_faire"])) if x.get("quoi_faire") else ""))
    det += ["%s : %d" % (mot, int((r["etapes"].get(e) or {}).get("n") or 0)) for e, mot in (
        ("recherche", "en recherche"), ("attente", "en attente"), ("telechargement", "chez le débrideur"), ("import", "en import"))
        if (r["etapes"].get(e) or {}).get("n")]
    det += ["lecture incomplète : %s" % e for e in erreurs]
    reste = str(r.get("ligne") or "").replace("Demandes en route : ", "", 1).rstrip(".")
    age = int(bloques[0].get("age_s") or 0) if bloques else 0
    if age > DEMANDES_ORANGE_S:
        x, n = bloques[0], len(bloques)
        return ligne("demandes", titre, "rouge" if age > DEMANDES_ROUGE_S else "orange", "%s depuis %s : %s%s%s." % (
            "1 élément bloqué" if n == 1 else "%d éléments bloqués, le plus ancien" % n, duree(age), nom(x),
            (" (%s)" % str(x["raison"]).split(" : ")[0]) if x.get("raison") else " (import sans fin)" if x["sorte"] != "bloqué" else "",
            " ; rien n'arrivera sans intervention" if age > DEMANDES_ROUGE_S else ""), maintenant, det)
    if erreurs:
        return ligne("demandes", titre, "orange", "Relevé incomplet (%s) : %s." % (", ".join(erreurs), reste or "rien de lu"), maintenant, det)
    if bloques:
        return ligne("demandes", titre, "vert", "Rien de bloqué depuis plus de 2 h : %s." % reste, maintenant, det)
    return ligne("demandes", titre, "vert", "Aucune demande en route." if reste in ("", "aucune") else "Rien de bloqué : %s." % reste, maintenant, det)


def juger_taches_nuit(a, dernier_passage, maintenant):
    """durees-taches-20261228 : ligne « Tâches de nuit ». a = durees-taches.analyser_nuit(...) ou None si le relevé n'est pas installé ;
    dernier_passage = instant du dernier passage du relevé (etat.json) ou None. Fonction autonome (fusion facile)."""
    titre = "Tâches de nuit"

    def d_(s):
        s = int(s or 0)
        return "%d s" % s if s < 60 else ("%d min" % round(s / 60) if s < 3600 else "%d h %02d" % (s // 3600, s % 3600 // 60))

    def h_(t):
        return time.strftime("%H:%M", time.localtime(t))
    if a is None:
        return ligne("taches-nuit", titre, "orange", "Le relevé des durées n'est pas installé (media-durees-taches.timer) : "
                     "on ne sait pas combien de temps durent les tâches de nuit.", maintenant)
    det = []
    for t, debut, res, code in a["echecs"][:4]:
        det.append("échec : %s à %s (%s%s)" % (t, h_(debut), res, (", code %s" % code) if code not in (None, 0) else ""))
    for t, du, med, debut in a["lentes"][:4]:
        det.append("lente : %s à %s, %s au lieu de %s d'habitude" % (t, h_(debut), d_(du), d_(med)))
    for c in a["lourdes"][:4]:
        det.append("en même temps : %s et %s, de %s à %s (%s)" % (c["a"], c["b"], h_(c["debut"]), h_(c["fin"]), d_(c["duree"])))
    if a.get("plus_longue"):
        t, du, debut = a["plus_longue"]
        det.append("la plus longue : %s, %s (à %s)" % (t, d_(du), h_(debut)))
    det.append("exécutions relevées cette nuit : %d (scripts/durees-taches.py --resume pour 7 jours)" % a["executions"])
    if not dernier_passage or maintenant - dernier_passage > 3600:
        return ligne("taches-nuit", titre, "orange", "Le relevé des durées ne tourne plus%s : la nuit est peut-être incomplète." % (
            " depuis %s" % duree(maintenant - dernier_passage) if dernier_passage else ""), maintenant, det)
    pb = []
    if a["echecs"]:
        noms = sorted({x[0] for x in a["echecs"]})
        pb.append("%s en échec" % ", ".join(noms[:3]) + (" et %d autre(s)" % (len(noms) - 3) if len(noms) > 3 else ""))
    if a["lentes"]:
        t, du, med, _ = a["lentes"][0]
        pb.append("%s a duré %s au lieu de %s" % (t, d_(du), d_(med)) + (" (et %d autre(s) lente(s))" % (len(a["lentes"]) - 1) if len(a["lentes"]) > 1 else ""))
    if a["lourdes"]:
        c = a["lourdes"][0]
        pb.append("%s et %s ont tourné en même temps (%s)" % (c["a"], c["b"], d_(c["duree"])))
    if pb:
        return ligne("taches-nuit", titre, "orange", "Cette nuit : %s." % " ; ".join(pb), maintenant, det)
    if not a.get("plus_longue"):
        return ligne("taches-nuit", titre, "vert", "Aucune tâche relevée cette nuit.", maintenant, det)
    t, du, _ = a["plus_longue"]
    return ligne("taches-nuit", titre, "vert", "Nuit normale : %d exécutions sans échec ; la plus longue : %s (%s)." % (
        a["executions"], t, d_(du)), maintenant, det)


def lire_couverture(sortie):
    """Sortie de bazarr-prioritaires.py --couverture -> {"source", "series": [(titre, ep, fr, sans_fr)], "total": (ep, fr, sans_fr)} ou None."""
    m = re.search(r"series en cours \(([^)]*)\) : (\d+)", sortie or "")
    if not m:
        return None
    res = {"source": m.group(1), "series": [], "total": None}
    for l in sortie.splitlines():
        x = re.match(r"\s+(.+?)\s+(\d+) ep\. \| FR\s+(\d+) \(externe (\d+), integre (\d+)\) \| sans FR (\d+)", l)
        if not x:
            continue
        v = (x.group(1).strip(), int(x.group(2)), int(x.group(3)), int(x.group(6)))
        if v[0] == "TOTAL":
            res["total"] = v[1:]
        else:
            res["series"].append(v)
    return res if res["total"] else None


def juger_couverture(c, quand, maintenant):
    titre = "Sous-titres FR des séries en cours"
    if not c:
        return ligne("soustitres", titre, "orange", "La couverture des sous-titres n'a pas pu être relue (Bazarr ou Sonarr injoignable).", quand or maintenant)
    ep, fr, sans = c["total"]
    manquent = [s for s in c["series"] if s[3]]
    det = ["%s : %d épisode(s) sans FR sur %d" % (s[0], s[3], s[1]) for s in sorted(manquent, key=lambda s: -s[3])]
    det.append("séries en cours lues depuis %s" % c["source"])
    if not ep:
        return ligne("soustitres", titre, "vert", "Aucune série en cours en ce moment.", quand, det)
    if sans == 0:
        return ligne("soustitres", titre, "vert", "Les %d épisodes des %d séries en cours ont un sous-titre français." % (ep, len(c["series"])), quand, det)
    etat = "rouge" if sans > 0.25 * ep else "orange"
    return ligne("soustitres", titre, etat, "%d épisode(s) sur %d sans sous-titre français (%s) ; Bazarr et la traduction de nuit les cherchent." % (
        sans, ep, ", ".join(s[0] for s in manquent[:3])), quand, det)


def juger_lingarr(journal, etat, minuterie_active, relais_actif, maintenant):
    """journal.log et etat.json de st-traduire-nuit.py -> ligne. La nuit = passage de 01:00 à 07:00."""
    titre = "Traductions de la nuit (Lingarr)"
    fins = [(l[:19], m) for l in (journal or "").splitlines() for m in [re.search(r"fin : (\d+) traduit\(s\), (\d+) échec\(s\)(?: ; arrêt : (.*))?", l)] if m]
    det = ["minuterie : %s ; relais vers le modèle local : %s" % ("active" if minuterie_active else "ARRÊTÉE", "actif" if relais_actif else "ARRÊTÉ")]
    faits = (etat or {}).get("faits") or []
    det += ["traduit : %s (%s)" % (f.get("titre", "?"), heure_fr(f.get("quand"), maintenant)) for f in faits[-3:]]
    if not minuterie_active:
        return ligne("lingarr", titre, "orange", "La traduction de nuit est arrêtée.", maintenant, det)
    if not fins:
        return ligne("lingarr", titre, "vert" if relais_actif else "orange",
                     "Pas encore de nuit de traduction : premier passage cette nuit vers 01:30." + ("" if relais_actif else " Le relais vers le modèle local est arrêté."),
                     maintenant, det)
    date_s, m = fins[-1]
    try:
        quand = time.mktime(time.strptime(date_s, "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        quand = 0
    n, e, arret = int(m.group(1)), int(m.group(2)), (m.group(3) or "").strip()
    det.insert(0, "dernière nuit : %d traduit(s), %d échec(s)%s" % (n, e, (" ; arrêt : " + arret[:80]) if arret else ""))
    if maintenant - quand > 30 * 3600:
        return ligne("lingarr", titre, "orange", "Aucune nuit de traduction depuis %s." % heure_fr(quand, maintenant), quand, det)
    if e and not n:
        return ligne("lingarr", titre, "orange", "Cette nuit : %d traduction(s) en échec, aucune réussie." % e, quand, det)
    phrase = "Cette nuit : %d sous-titre(s) traduit(s) en français" % n + (", %d échec(s)" % e if e else "") + "." + \
        (" Arrêtée en route (station occupée ou lecture en cours)." if arret else "")
    return ligne("lingarr", titre, "orange" if e else "vert", phrase, quand, det)


def juger_rapatriement(etat, avancement, maintenant):
    titre = "Garder sur le disque"
    if not etat:
        return ligne("rapatriement", titre, "orange", "L'état des copies sur le disque n'a pas pu être lu.", maintenant)
    quand = int(etat.get("maj") or 0)
    if etat.get("registre_illisible"):
        return ligne("rapatriement", titre, "rouge", "Le registre des copies sur le disque est illisible : les copies sont suspendues.", quand)
    titres = etat.get("titres") or []
    etats = {}
    for t in titres:
        etats[t.get("etat") or "?"] = etats.get(t.get("etat") or "?", 0) + 1
    echecs = [t for t in titres if "echec" in str(t.get("etat")) or t.get("etat") == "a_examiner"]
    file_n = len(etat.get("file") or []) + len(etat.get("attente") or [])
    cours = etat.get("en_cours") or []
    det = ["%s : %d" % (k.replace("_", " "), v) for k, v in sorted(etats.items())]
    det += ["en échec : %s" % t.get("titre", "?") for t in echecs[:5]]
    for p in etat.get("place") or []:
        if p.get("libre") is not None and p.get("seuil") is not None and p["libre"] < p["seuil"]:
            echecs.append({"titre": "place"})
            det.append("place insuffisante sur le disque de destination (%s libres)" % go(p["libre"]))
    av = avancement or {}
    if cours and av.get("total") and maintenant - int(av.get("t") or 0) < 900:
        det.insert(0, "copie en cours : %d %% (%s)" % (100 * int(av.get("octets") or 0) // max(1, int(av["total"])), av.get("phase", "")))
    vieux = (file_n or cours) and maintenant - quand > 3 * 3600
    phrase = "%d titre(s) gardé(s) sur le disque" % etats.get("sur_le_disque", 0) + \
        (", %d copie(s) en cours" % len(cours) if cours else "") + (", %d en file" % file_n if file_n else "") + "."
    if echecs:
        return ligne("rapatriement", titre, "orange", phrase + " %d copie(s) à revoir." % len(echecs), quand, det)
    if vieux:
        return ligne("rapatriement", titre, "orange", phrase + " Le suivi n'a pas bougé depuis %s." % duree(maintenant - quand), quand, det)
    return ligne("rapatriement", titre, "vert", phrase, quand, det)


def juger_tests(d, maintenant):
    titre = "Essais de la nuit"
    if not d:
        return ligne("tests", titre, "orange", "Aucun passage des essais de nuit enregistré.", maintenant)
    quand = int(d.get("quand") or 0)
    rouges = d.get("rouges") or []
    det = ["%d séries, %d vertes, %d vérifications" % (d.get("total", 0), d.get("vertes", 0), d.get("verifications", 0))] + ["rouge : %s" % r for r in rouges]
    if maintenant - quand > 30 * 3600:
        return ligne("tests", titre, "orange", "Les essais de nuit ne sont pas passés depuis %s." % heure_fr(quand, maintenant), quand, det)
    if rouges:
        return ligne("tests", titre, "orange", "%d série(s) d'essais rouge(s) sur %d : %s. Rien ne casse pour l'instant, à corriger." % (
            len(rouges), d.get("total", 0), ", ".join(rouges[:3])), quand, det)
    return ligne("tests", titre, "vert", "Les %d séries d'essais sont vertes." % d.get("total", 0), quand, det)


def juger_controle(d, maintenant):
    titre = "Contrôle de la nuit"
    if not d:
        return ligne("controle", titre, "orange", "Aucun contrôle de nuit enregistré.", maintenant)
    quand = int(d.get("quand") or 0)
    c = d.get("controles") or []
    graves = [x for x in c if not x.get("ok") and x.get("grave")]
    avoir = [x for x in c if not x.get("ok") and not x.get("grave")]
    det = ["%s : %s" % (x.get("nom", "?"), (x.get("detail") or "")[:110]) for x in graves + avoir]
    if maintenant - quand > 30 * 3600:
        return ligne("controle", titre, "orange", "Le contrôle de nuit n'est pas passé depuis %s." % heure_fr(quand, maintenant), quand, det)
    if graves:
        return ligne("controle", titre, "rouge", "%d point(s) en panne : %s." % (len(graves), ", ".join(x.get("nom", "?") for x in graves[:3])), quand, det)
    if avoir:
        return ligne("controle", titre, "orange", "%d contrôles sur %d bons ; à voir : %s." % (len(c) - len(avoir), len(c), ", ".join(x.get("nom", "?") for x in avoir[:2])), quand, det)
    return ligne("controle", titre, "vert", "Les %d contrôles sont bons." % len(c), quand, det)


def juger_github(actif, resultat, fin, ligne_ok, maintenant):
    """Copie chiffrée hors station : minuterie media-sauvegarde-github."""
    titre = "Sauvegarde hors station (GitHub)"
    det = [ligne_ok] if ligne_ok else []
    if not actif:
        return ligne("github", titre, "rouge", "La copie chiffrée vers GitHub est arrêtée : aucune sauvegarde hors de la station.", maintenant, det)
    if resultat not in ("", "success"):
        return ligne("github", titre, "rouge", "La dernière copie vers GitHub a échoué (%s)." % resultat, fin or maintenant, det)
    if not fin:
        return ligne("github", titre, "orange", "Aucune copie vers GitHub relevée depuis le démarrage.", maintenant, det)
    age = maintenant - fin
    if age > 54 * 3600:
        return ligne("github", titre, "rouge", "Pas de copie vers GitHub depuis %s." % duree(age), fin, det)
    if age > 30 * 3600:
        return ligne("github", titre, "orange", "La copie vers GitHub de cette nuit manque (dernière il y a %s)." % duree(age), fin, det)
    m = re.search(r"OK : (sauv-\d{8}-\d{6}) \(([^,]+)", ligne_ok or "")
    return ligne("github", titre, "vert", "Archive chiffrée envoyée %s%s." % (heure_fr(fin, maintenant), " (%s)" % m.group(2) if m else ""), fin, det)


def juger_cle(phrase_github_ok, cle_config_ok, phrase_existe, maintenant):
    """Repères posés à la main par jmorin APRÈS avoir copié la phrase hors de la station (la phrase n'est jamais lue ici)."""
    titre = "Clé de la sauvegarde hors station"
    det = ["phrase de la copie GitHub notée hors station : %s" % ("oui (repère posé)" if phrase_github_ok else "NON CONFIRMÉ"),
           "clé des archives de réglages notée hors station : %s" % ("oui (repère posé)" if cle_config_ok else "NON CONFIRMÉ"),
           "pour confirmer : touch /var/lib/media-bilan/phrase-github-hors-station.ok (et cle-sauvegarde-hors-station.ok)"]
    if not phrase_existe:
        return ligne("cle", titre, "rouge", "La phrase de chiffrement de la copie GitHub est absente de la station : la copie ne peut plus se faire.", maintenant, det)
    if phrase_github_ok:
        return ligne("cle", titre, "vert", "La phrase de la copie GitHub est notée hors de la station.", maintenant, det)
    l = ligne("cle", titre, "orange", "Pas confirmé que la phrase de la copie GitHub est notée hors de la station : si la station meurt, la copie serait illisible.",
              maintenant, det + ["rappel : affiché chaque jour, notifié une fois par semaine, sans changer le verdict du jour ; la note de cette ligne reste plafonnée à 60"])
    l["rappel"] = True
    return l


def juger_locale(age_config, test_etat, maintenant):
    titre = "Sauvegarde des réglages (station)"
    det = []
    if age_config is None:
        return ligne("locale", titre, "rouge", "Aucune archive des réglages trouvée sur la station.", maintenant)
    det.append("dernière archive il y a %s" % duree(age_config))
    t = (test_etat or "").split()
    verdict = " ".join(t[1:4]).upper() if len(t) > 1 else ""
    det.append("essai de restauration : %s" % (" ".join(t[1:4]) if verdict else "inconnu"))
    if age_config > 48 * 3600:
        return ligne("locale", titre, "rouge", "La sauvegarde des réglages ne se fait plus (dernière il y a %s)." % duree(age_config), maintenant, det)
    if "ECHEC" in verdict:
        return ligne("locale", titre, "rouge", "L'essai de restauration de la sauvegarde a échoué.", maintenant, det)
    if age_config > 30 * 3600 or not verdict:
        return ligne("locale", titre, "orange", "Sauvegarde des réglages en retard ou essai de restauration inconnu.", maintenant, det)
    return ligne("locale", titre, "vert", "Archive de cette nuit faite et relue par l'essai de restauration.", maintenant, det)


def iso_epoch(v):
    """« 2026-12-28T09:43:11Z » (UTC) -> epoch ; 0 si illisible."""
    try:
        return calendar.timegm(time.strptime(str(v)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return 0


def juger_ocr(index, inventaire, nuit, minuterie, plafond, maintenant):
    """Avancement de l'OCR des sous-titres en image (st-ocr-pgs.py) pour le téléphone.
    index / inventaire / nuit : index.json, inventaire.json, nuit.json ; minuterie : (active ?, dernier passage epoch, résultat du service)."""
    titre = "Sous-titres convertis pour le téléphone"
    actif, passage, resultat = minuterie
    entrees = (index or {}).get("entrees") or {}
    if not entrees and not inventaire:
        return ligne("ocr", titre, "orange", "Aucun relevé de la conversion des sous-titres en image (donnees/st-ocr absent ou illisible).", maintenant)
    faits = len(entrees)
    a_revoir = sorted(k for k, x in entrees.items() if ((x.get("qualite") or {}).get("statut")) == "a-revoir")
    a_traiter = {x.get("cle") for x in ((inventaire or {}).get("a_traiter") or [])}
    restants = len(a_traiter - set(entrees)) if inventaire else None
    dates = sorted(iso_epoch(x.get("date")) for x in entrees.values())
    dernier = dates[-1] if dates else 0
    nuits = math.ceil(restants / max(1, plafond)) if restants else 0
    det = ["faits : %d (dont %d à revoir)" % (faits, len(a_revoir))]
    det += ["à revoir : %s" % (entrees[k].get("serie") or entrees[k].get("titre") or k) + (
        " S%02dE%02d" % (entrees[k]["saison"], entrees[k]["episode"]) if entrees[k].get("saison") is not None and entrees[k].get("episode") is not None else "")
        for k in a_revoir[:4]]
    if inventaire:
        det.append("restants : %d sur %d à traiter (inventaire du %s)" % (restants, len(a_traiter), heure_fr(iso_epoch(inventaire.get("date")), maintenant)))
        det.append("environ %d nuit(s) restante(s) à %d par nuit" % (nuits, plafond))
    else:
        det.append("inventaire de la bibliothèque absent : restants inconnus")
    if nuit and nuit.get("date"):
        det.append("dernier passage (nuit.json) : %s, %d fait(s)" % ("/".join(reversed(str(nuit["date"]).split("-")[1:])), int(nuit.get("faits") or 0)))
    det.append("minuterie : %s ; dernier passage : %s%s" % ("active" if actif else "ARRÊTÉE", heure_fr(passage, maintenant) if passage else "aucun depuis le démarrage",
                                                            "" if resultat in ("", "success") else " — résultat : " + resultat))
    det.append("dernier sous-titre converti : %s" % heure_fr(dernier, maintenant))
    phrase = "%d épisode(s) ou film(s) converti(s)" % faits
    if restants is not None:
        phrase += ", %d restant(s)" % restants + (" (environ %d nuit(s) à %d par nuit)" % (nuits, plafond) if restants else "")
    phrase += (", %d à revoir." % len(a_revoir)) if a_revoir else "."
    if nuit and nuit.get("date"):
        phrase += " Dernier passage, le %s : %d fait(s)." % ("/".join(reversed(str(nuit["date"]).split("-")[1:])), int(nuit.get("faits") or 0))
    quand = iso_epoch((index or {}).get("mis_a_jour")) or dernier or maintenant
    if not actif:
        return ligne("ocr", titre, "orange", phrase + " La conversion de nuit est arrêtée.", quand, det)
    if resultat not in ("", "success"):
        return ligne("ocr", titre, "orange", phrase + " Le dernier passage de nuit a échoué (%s)." % resultat, quand, det)
    if restants and passage and dernier and passage - dernier > 3 * 86400:
        return ligne("ocr", titre, "orange", phrase + " Rien de converti depuis %s alors qu'il en reste." % heure_fr(dernier, maintenant), quand, det)
    return ligne("ocr", titre, "vert", phrase, quand, det)


def categorie_message(m):
    """Catégorie lisible d'un message ntfy d'après ses étiquettes (celles posées par lib_commun.ntfy), sinon « autres »."""
    noms = set(lc.ETIQUETTES.values())
    for t in m.get("tags") or []:
        if t in noms:
            return t
        if t in lc.ETIQUETTES:
            return lc.ETIQUETTES[t]
    return "autres"


def juger_notifications(tel, bilan_msgs, pret, echecs, maintenant):
    """tel / bilan_msgs : messages ntfy des dernières 24 h (sujet du téléphone, sujet du bilan), None si le serveur n'a pas pu être lu ;
    pret : {"actif", "envoyes" (épisodes annoncés en 24 h), "notifs", "ratees", "passage"} de « Prêt à regarder » ;
    echecs : [texte court] des messages URGENTS dont l'envoi a échoué (24 h)."""
    titre = "Notifications"
    det = []
    if tel is None:
        det.append("serveur ntfy illisible : envois des dernières 24 h inconnus")
    else:
        for nom, ms in (("téléphone", tel), ("bilan du matin (sans son)", bilan_msgs or [])):
            c = {}
            for m in ms:
                k = categorie_message(m)
                c[k] = c.get(k, 0) + 1
            det.append("%s : %d en 24 h%s" % (nom, len(ms), (" (" + ", ".join("%s %d" % kv for kv in sorted(c.items(), key=lambda kv: -kv[1])) + ")") if c else ""))
    p = pret or {}
    det.append("« Prêt à regarder » : minuterie %s, %d épisode(s) annoncé(s) en %d notification(s) en 24 h%s, dernier passage %s" % (
        "active" if p.get("actif") else "ARRÊTÉE", p.get("envoyes", 0), p.get("notifs", 0),
        ", %d envoi(s) raté(s)" % p["ratees"] if p.get("ratees") else "", heure_fr(p.get("passage"), maintenant)))
    det += ["URGENT non envoyé : %s" % e for e in echecs[:5]]
    phrase = ("%d notification(s) en 24 h sur le téléphone, %d pour le bilan du matin" % (len(tel), len(bilan_msgs or []))) if tel is not None \
        else "Le serveur de notifications n'a pas pu être relu"
    phrase += " ; « Prêt à regarder » : %d épisode(s) annoncé(s)." % p.get("envoyes", 0)
    if echecs:
        return ligne("notifications", titre, "orange", "%d message(s) urgent(s) n'ont pas pu partir en 24 h. " % len(echecs) + phrase, maintenant, det)
    if tel is None:
        return ligne("notifications", titre, "orange", phrase + " : nombre d'envois inconnu.", maintenant, det)
    if not p.get("actif"):
        return ligne("notifications", titre, "orange", phrase + " La minuterie « Prêt à regarder » est arrêtée.", maintenant, det)
    return ligne("notifications", titre, "vert", phrase, maintenant, det)


def juger_maj_images(attendent, quand, maintenant):
    """attendent : [(appli, version)] des versions préparées qui attendent un accord (maj-images.a_decider moins celles déjà accordées) ;
    quand : date du dernier relevé des registres (candidats.json), None si absent. Information : le verdict n'en souffre pas (vert) ;
    relevé absent ou trop vieux = orange « non mesuré »."""
    titre = "Mises à jour en attente d'accord"
    if not isinstance(quand, (int, float)) or quand <= 0 or attendent is None:
        return ligne("maj-images", titre, "orange", "Le relevé des versions disponibles (maj-images) est absent : mises à jour en attente inconnues.", 0)
    if maintenant - quand > MAJ_VIEUX_S:
        return ligne("maj-images", titre, "orange", "Le relevé des versions disponibles date de %s : mises à jour en attente inconnues." % duree(maintenant - quand), quand)
    if not attendent:
        return ligne("maj-images", titre, "vert", "Aucune mise à jour n'attend ton accord.", quand)
    det = ["%s %s" % x for x in attendent] + ["pour décider : maj-images.py --etat, puis --accorder APPLI VERSION"]
    return ligne("maj-images", titre, "vert", "%d mise%s à jour attend%s ton accord : %s." % (
        len(attendent), "s" if len(attendent) > 1 else "", "ent" if len(attendent) > 1 else "", ", ".join("%s %s" % x for x in attendent[:4]) + (" …" if len(attendent) > 4 else "")), quand, det)


def sonde_maj_images(maintenant):
    vue = lire_json(MAJ_IMAGES + "/candidats.json")
    etat = lire_json(MAJ_IMAGES + "/etat.json") or {}
    if not isinstance(vue, dict) or not vue:
        return juger_maj_images(None, None, maintenant)
    spec = importlib.util.spec_from_file_location("maj_images", os.path.join(SCRIPTS, "maj-images.py"))
    mi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mi)
    accords = etat.get("accords") or {}
    attend = [(a, v) for a, v, _ in mi.a_decider(vue) if (accords.get(a) or {}).get("version") != v]
    quands = [w["quand"] for w in vue.values() if isinstance(w.get("quand"), (int, float))]
    return juger_maj_images(attend, int(max(quands)) if quands else None, maintenant)


def juger_unites(posees, versionnees, classees, maintenant):
    """posees : noms des unités media-* de /etc/systemd/system ; versionnees : noms suivis par git sous scripts/ (None : dépôt illisible) ;
    classees : unités connues de installation/serveur/kit.py, services des minuteries compris (None : kit.py illisible)."""
    titre = "Unités hors dépôt"
    if versionnees is None or classees is None:
        return ligne("unites", titre, "orange", "Le dépôt ou le classement du kit (kit.py) n'a pas pu être relu : écarts inconnus.", maintenant)
    absentes = sorted(set(posees) - set(versionnees))
    non_classees = sorted(set(posees) - set(classees) - set(absentes))
    det = ["%d unité(s) media-* installée(s), %d suivie(s) dans scripts/" % (len(posees), len(set(posees) & set(versionnees)))]
    det += ["%s : installée, absente du dépôt" % u for u in absentes]
    det += ["%s : non classée dans kit.py" % u for u in non_classees]
    if absentes or non_classees:
        court = [u for u in absentes + non_classees]
        return ligne("unites", titre, "orange", "%d unité(s) installée(s) hors dépôt ou non classée(s) : %s%s." % (
            len(court), ", ".join(court[:4]), " …" if len(court) > 4 else ""), maintenant, det)
    return ligne("unites", titre, "vert", "Les %d unités installées sont toutes dans le dépôt et classées." % len(posees), maintenant, det)


def juger_suites(s, maintenant):
    """autonomie-locale-20261228 : relevé suites.json de garde/auto-reparation.py (rien n'est mesuré ici)."""
    titre = "Remise en route automatique"
    if not isinstance(s, dict) or not s.get("maj"):
        return ligne("suites", titre, "orange", "Aucun relevé de la garde (media-garde-reparation) : reprise après une panne non surveillée.", maintenant)
    if maintenant - s["maj"] > 30 * 60:
        return ligne("suites", titre, "orange", "La garde ne passe plus depuis %s (media-garde-reparation)." % duree(maintenant - s["maj"]), s["maj"])
    pile, code, eph = s.get("pile") or {}, s.get("code") or [], s.get("ephemeres") or []
    det = ["%s : code du %s plus récent que le service ; %s" % (c["nom"], heure_fr(c["depuis"], maintenant), c["suite"]) for c in code]
    det += ["%s : perdue au redémarrage de la station ; copie dans /var/lib/media-garde/ephemeres" % e["nom"] if e.get("perdue") else
            "%s : surveillance éphémère, disparaîtra au prochain redémarrage" % e["nom"] for e in eph]
    det += ["contrôle impossible : %s" % x for x in s.get("erreurs") or []]
    if pile.get("etat") == "echec":
        return ligne("suites", titre, "rouge", "La médiathèque n'a pas démarré : %s ; %s." % (pile.get("motif", ""), pile.get("attente", "")), s["maj"], det)
    if pile.get("etat") == "relancee":
        return ligne("suites", titre, "orange", "La médiathèque vient d'être relancée après un démarrage raté.", s["maj"], det)
    vieux = [c["nom"] for c in code if maintenant - c["depuis"] > 86400]
    points = []
    if vieux:
        points.append("%d service(s) tournent avec un ancien code : %s" % (len(vieux), ", ".join(vieux[:3])))
    if eph:
        points.append("%d surveillance(s) temporaire(s) %s : %s" % (len(eph), "perdue(s) au redémarrage" if any(e.get("perdue") for e in eph)
                                                                 else "à rendre permanente(s) ou à laisser finir", ", ".join(e["nom"] for e in eph[:3])))
    if s.get("erreurs"):
        points.append("un contrôle de la garde a échoué")
    if points:
        return ligne("suites", titre, "orange", " ; ".join(points) + ".", s["maj"], det)
    return ligne("suites", titre, "vert", "La pile a démarré, les services tournent avec le code à jour.", s["maj"], det)


def juger_box(absente, reponse, hote, maintenant):
    titre = "Box du salon"
    if absente:
        return ligne("box", titre, "orange", "La box est en pause d'absence : elle n'est pas interrogée.", maintenant)
    if reponse == "pong":
        cpl = hote and not hote.startswith(lc.KODI_HOTE_DEFAUT)
        return ligne("box", titre, "orange" if cpl else "vert",
                     "La box répond" + (" par le câble de secours (CPL), pas par le réseau habituel." if cpl else "."), maintenant)
    return ligne("box", titre, "rouge", "La box ne répond pas : vérifier qu'elle est allumée et branchée (ou en veille).", maintenant,
                 [str(reponse)[:120]] if reponse else [])


# ------------------------------------------------------------------------------------------------ place à venir (place-disques-20261228)
def rythme(points, jours):
    """points [(epoch, octets libres)] -> (Go CONSOMMÉS par jour, négatif si la place libre augmente ; jours réellement couverts) ou None
    (moins de 1,5 jour d'historique). Moyenne glissante sur `jours` jours : écart entre le dernier point et le relevé le plus récent qui a au
    moins `jours` jours (6 h de tolérance, les relevés ne tombent pas à la même heure) ; le plus ancien si l'historique est plus court."""
    pts = sorted((t, f) for t, f in points if t and f is not None)
    if len(pts) < 2:
        return None
    t1, f1 = pts[-1]
    avant = [p for p in pts[:-1] if p[0] <= t1 - jours * 86400 + 6 * 3600]
    t0, f0 = avant[-1] if avant else pts[0]
    couvert = (t1 - t0) / 86400.0
    if couvert < 1.5:
        return None
    return ((f0 - f1) / 1e9 / couvert, couvert)


def date_fr(t, maintenant):
    """« 15/04 » ; l'année quand la date est à plus de 300 jours ; « pas avant AAAA » au-delà de 3 ans."""
    if t - maintenant > 3 * 365 * 86400:
        return "pas avant %d" % datetime.datetime.fromtimestamp(t).year
    return datetime.datetime.fromtimestamp(t).strftime("%d/%m/%Y" if t - maintenant > 300 * 86400 else "%d/%m")


def _go_j(v):
    return ("%.1f" % abs(v)).replace(".", ",")


def _texte_rythme(r, jours):
    if not r:
        return "%d j : pas assez de relevés" % jours
    sens = "se remplit de %s Go/j" % _go_j(r[0]) if r[0] > PLACE_STABLE_GO_J else \
        ("se libère de %s Go/j" % _go_j(r[0]) if r[0] < -PLACE_STABLE_GO_J else "stable")
    court = " (historique de %s j seulement)" % ("%.0f" % r[1]) if r[1] < jours - 1 else ""
    return "%d j : %s%s" % (jours, sens, court)


def prevoir(v, maintenant):
    """v : {"id", "nom", "libre", "total", "seuil_go", "points": [(epoch, octets libres)], "palier": (Go, libellé) ou None} ->
    {"id", "nom", "etat", "jours" (None : pas de date), "phrase", "detail"}. Le rythme retenu est le PLUS RAPIDE des moyennes 7 j et 30 j
    (prudence : un mois calme ne masque pas une semaine chargée). « Plein » = sous `seuil_go` Go libres (la marge où les tâches s'arrêtent)."""
    r7, r30 = rythme(v["points"], 7), rythme(v["points"], 30)
    marge = v["libre"] / 1e9 - v["seuil_go"]
    vus = [r[0] for r in (r7, r30) if r]
    conso = max(vus) if vus else None
    jours = None
    if marge <= 0:
        jours = 0
    elif conso is not None and conso > PLACE_STABLE_GO_J:
        jours = marge / conso
    nom = v["nom"]
    if jours == 0:
        phrase = "%s est déjà presque plein (%s libres, marge de %d Go atteinte)" % (nom, go(v["libre"]), v["seuil_go"])
    elif jours is not None:
        phrase = "%s sera plein vers le %s au rythme actuel (%s Go/j)" % (nom, date_fr(maintenant + jours * 86400, maintenant), _go_j(conso))
        if jours > 3 * 365:
            phrase = "%s ne sera pas plein avant des années au rythme actuel (%s Go/j)" % (nom, _go_j(conso))
    elif conso is None:
        phrase = "%s : prévision dès 2 jours de relevés" % nom
    else:
        phrase = "%s ne se remplit pas en ce moment" % nom
    etat = "vert" if jours is None or jours >= PLACE_ORANGE_J else ("orange" if jours >= PLACE_ROUGE_J else "rouge")
    det = "%s : %s libres sur %s ; %s ; %s ; plein = moins de %d Go libres" % (
        nom[0].upper() + nom[1:], go(v["libre"]), go(v["total"]), _texte_rythme(r7, 7), _texte_rythme(r30, 30), v["seuil_go"])
    if jours:
        det += " ; date estimée : %s (dans %d j)" % (date_fr(maintenant + jours * 86400, maintenant), round(jours))
    pts = [t for t, f in v["points"] if t and f is not None]
    if conso is not None and pts and (max(pts) - min(pts)) / 86400.0 < PLACE_HISTO_MIN_J:
        det += " ; estimation sur %d jour%s seulement (moins de %d : à confirmer)" % (
            max(1, round((max(pts) - min(pts)) / 86400.0)), "s" if round((max(pts) - min(pts)) / 86400.0) > 1 else "", PLACE_HISTO_MIN_J)
    for x in v.get("reserves_det") or []:
        det += " ; " + x
    palier = v.get("palier")
    if palier and conso and conso > PLACE_STABLE_GO_J and v["libre"] / 1e9 > palier[0]:
        j = (v["libre"] / 1e9 - palier[0]) / conso
        det += " ; %s sous %d Go : vers le %s" % (palier[1], palier[0], date_fr(maintenant + j * 86400, maintenant))
    return {"id": v["id"], "nom": nom, "etat": etat, "jours": jours, "phrase": phrase, "detail": det, "sans_releves": conso is None and jours is None}


def juger_place(volumes, autres_details, maintenant):
    """volumes : liste pour prevoir() ; autres_details : lignes ajoutées telles quelles (volumes absents, part de /srv/media-stack et de
    Docker dans le NVMe). Vert : plein dans plus de 90 jours (ou pas de remplissage) ; orange : moins de 90 jours ; rouge : moins de 14 jours."""
    titre = "Place à venir"
    p = [prevoir(v, maintenant) for v in volumes]
    det = [x["detail"] for x in p] + list(autres_details or [])
    det.append("rythme retenu : le plus rapide des moyennes sur 7 et 30 jours ; vert au-delà de %d j, orange sous %d j, rouge sous %d j"
               % (PLACE_ORANGE_J, PLACE_ORANGE_J, PLACE_ROUGE_J))
    if not p:
        return ligne("place", titre, "orange", "Aucun volume n'a pu être relevé : pas de prévision de place.", maintenant, det)
    etat = pire(*[x["etat"] for x in p])
    a_dire = sorted((x for x in p if x["etat"] != "vert"), key=lambda x: x["jours"])
    if a_dire:
        phrase = " ; ".join(x["phrase"] for x in a_dire)
    else:
        dates = sorted((x for x in p if x["jours"] is not None), key=lambda x: x["jours"])
        if all(x["sans_releves"] for x in p):
            phrase = "Prévision en préparation : il faut au moins 2 jours de relevés"
        else:
            phrase = "Aucun disque ne sera plein avant %d jours au rythme actuel" % PLACE_ORANGE_J
            if dates and dates[0]["jours"] <= 3 * 365:
                phrase += " ; le plus proche : %s, vers le %s" % (dates[0]["nom"], date_fr(maintenant + dates[0]["jours"] * 86400, maintenant))
    return ligne("place", titre, etat, phrase[0].upper() + phrase[1:] + ".", maintenant, det)


def series_place(releves_disques, releves_place, actuel, neutraliser=None):
    """-> {id: [(epoch, octets libres)]}. Pool et Trident : relevés quotidiens de disques-veille.py (prioritaires, historique depuis le 23/12)
    complétés par ceux du bilan ; un déplacement entre les deux disques n'est pas une consommation (`neutraliser` : sans_transferts de
    disques-veille.py). Autres volumes : relevés du bilan. `actuel` (relevé de l'instant) est le dernier point."""
    par = {}
    for source in (releves_place, releves_disques):          # disques-veille écrase le bilan pour une même date
        for h in source or []:
            vols = h.get("volumes") if "volumes" in h else {k: h.get(k) for k in ("pool", "trident")}
            for k, x in (vols or {}).items():
                if isinstance(x, dict) and x.get("libre") is not None and h.get("date") and h.get("quand"):
                    par.setdefault(k, {})[h["date"]] = (int(h["quand"]), x["libre"])
    res = {}
    for k in set(par) | set((actuel or {}).get("volumes") or {}):
        pts = sorted((par.get(k) or {}).values())
        x = ((actuel or {}).get("volumes") or {}).get(k)
        if x and (not pts or actuel["quand"] - pts[-1][0] > 3600):
            pts.append((actuel["quand"], x["libre"]))
        res[k] = pts
    if neutraliser and res.get("pool") and res.get("trident"):
        quand = sorted({t for k in ("pool", "trident") for t, _ in res[k]})
        dico = {k: dict(res[k]) for k in ("pool", "trident")}
        serie = [{"quand": t, **{k: {"libre": dico[k][t]} for k in dico if t in dico[k]}} for t in quand]
        try:
            for k in ("pool", "trident"):
                res[k] = neutraliser(serie, k)
        except Exception:
            pass
    return res


def releve_du_jour(historique, actuel):
    """Relevé quotidien (premier passage --appliquer de la journée, donc juste après minuit) : nouvel historique ou None si déjà fait."""
    if not actuel or any(h.get("date") == actuel["date"] for h in historique or []):
        return None
    return (list(historique or []) + [actuel])[-PLACE_GARDE:]


def lire_jsonl(f):
    res = []
    for l in (lire(f) or "").splitlines():
        try:
            res.append(json.loads(l))
        except ValueError:
            pass
    return res


def taille_du(chemins):
    """Octets occupés (du -sxb, borné à 120 s, petits dossiers du NVMe seulement) ; None si illisible."""
    tot = 0
    for c in chemins:
        if not os.path.isdir(c):
            continue
        code, out = sh("du", "-sxb", c, delai=120)
        try:
            tot += int(out.split()[0])
        except (IndexError, ValueError):
            return None
    return tot


def _sans_transferts():
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("disques_veille", os.path.join(SCRIPTS, "disques-veille.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m.sans_transferts
    except Exception:
        return None


def sonde_place(maintenant, garder):
    try:
        import seuils_espace
        s = seuils_espace.lire()
    except Exception:
        s = {}
    fichier = os.path.join(DOSSIER, PLACE_FICHIER)
    hist = lire_jsonl(fichier)
    actuel = {"quand": maintenant, "date": time.strftime("%Y-%m-%d", time.localtime(maintenant)), "volumes": {}}
    racine_dev = os.stat("/").st_dev
    nvme = ["/"] + [c for c in ("/var/lib/docker", PILE) if os.path.isdir(c) and os.stat(c).st_dev == racine_dev]
    vols = [("pool", "le pool", "/srv/media/library", (s.get("pool") or {}).get("arret_essentiel_go", 300),
             ((s.get("pool") or {}).get("arret_facultatif_go", 800), "premiers arrêts (ARTE, montées de qualité)")),
            ("trident", "le Trident", "/srv/media/trident", (s.get("trident") or {}).get("arret_go", 300), None),
            ("systeme", "le NVMe système (%s)" % ", ".join(nvme), "/", PLACE_MARGE_SYSTEME_GO, None)]
    vols += [(os.path.basename(c) or c, "le disque de %s" % c, c, PLACE_MARGE_SYSTEME_GO, None)
             for c in ("/var/lib/docker", PILE) if os.path.isdir(c) and c not in nvme]
    absents = []
    for ident, nom, chemin, _, _ in vols:
        try:
            if chemin != "/" and chemin not in (PILE, "/var/lib/docker") and not os.path.ismount(chemin):
                raise OSError
            st = os.statvfs(chemin)
            actuel["volumes"][ident] = {"libre": st.f_bavail * st.f_frsize, "total": st.f_blocks * st.f_frsize}
        except OSError:
            absents.append("%s : non monté, pas de prévision" % (nom[0].upper() + nom[1:]))
    nouveau = garder is not None and not any(h.get("date") == actuel["date"] for h in hist)
    if nouveau:      # une fois par jour : part de /srv/media-stack et de Docker dans le NVMe (du borné, petits dossiers seulement)
        actuel["tailles"] = {k: taille_du(ch) for k, _, ch in TAILLES_NVME}
        garder["place"] = actuel
    series = series_place(lire_jsonl(RELEVES_DISQUES), hist, actuel, _sans_transferts())
    reserves_det = []
    if "pool" in actuel["volumes"]:
        rv = mesurer_reserves()
        if nouveau:
            actuel["reserves"] = {k: rv.get(k) for k in ("corbeille", "cache")}
        series["pool"], reserves_det = sans_reserves(series.get("pool") or [], rv, hist, maintenant,
                                                     corbeille_delai.delais(maintenant=maintenant, ecrire=garder is not None))
    volumes = [{"id": i, "nom": n, "libre": actuel["volumes"][i]["libre"], "total": actuel["volumes"][i]["total"], "seuil_go": sg,
                "points": series.get(i) or [], "palier": pal, "reserves_det": reserves_det if i == "pool" else []}
               for i, n, _, sg, pal in vols if i in actuel["volumes"]]
    return juger_place(volumes, absents + details_tailles(hist + ([actuel] if nouveau else [])), maintenant)


def _sur_le_disque(chemin):
    """Garde-fou : jamais sous le montage AllDebrid ni à travers un montage FUSE (mesure sur le disque lui-même)."""
    r = os.path.realpath(chemin)
    return os.path.isdir(r) and not r.startswith(("/srv/media/debrid", "/mnt/debrid", "/srv/media/library"))


def mesurer_reserves(disque=None):
    """-> {"corbeille": octets ou None, "fichiers": [(mtime, octets)], "cache": octets ou None}. Corbeille : find -P -xdev -type f (lstat
    seulement : les liens vers AllDebrid ne sont pas suivis ; date de modification = date de mise en corbeille, comme la purge de Radarr) ;
    cache Decypharr : du -sx (octets réellement occupés). Les deux bornés à RESERVES_DELAI_S ; None si illisible ou trop long."""
    disque = disque or POOL_DISQUE
    corb, cache = os.path.join(disque, ".corbeille"), os.path.join(disque, ".cache-debrid")
    res = {"corbeille": None, "fichiers": [], "cache": None}
    if _sur_le_disque(corb):
        code, out = sh("find", "-P", corb, "-xdev", "-type", "f", "-printf", "%T@ %b\n", delai=RESERVES_DELAI_S)
        if code == 0:
            try:
                res["fichiers"] = [(int(float(a)), int(b) * 512) for a, b in (l.split() for l in out.splitlines() if l.strip())]
                res["corbeille"] = sum(o for _, o in res["fichiers"])
            except ValueError:
                res["fichiers"] = []
    if _sur_le_disque(cache):
        code, out = sh("du", "-sx", "--block-size=1", cache, delai=RESERVES_DELAI_S)
        try:
            res["cache"] = int(out.split()[0]) if code == 0 else None
        except (IndexError, ValueError):
            pass
    return res


def sans_reserves(points, rv, hist, maintenant, delais=None):
    """points [(epoch, octets libres)] du pool -> (points pour le rythme, détails). Place « durable » = libre + corbeille + cache : un
    remplacement qui envoie l'ancien fichier en corbeille la réduit tout de suite, la purge (au délai lu, `delais`) ne la change plus, et le
    cache plafonné n'y pèse pas. Seuls les points dont la corbeille a été RELEVÉE servent (relevé quotidien du bilan, place.jsonl, champ
    reserves, apparié par jour) + le point de l'instant. Avant 2 relevés sur au moins 1,5 jour : rythme brut, dit dans le détail.
    Pas de reconstitution par les dates de mise en corbeille : les fichiers déjà purgés manquent et la place paraîtrait se libérer
    (constat du 28/12 : « se libère de 77 Go/j »). La date « plein » reste calculée sur la place réellement libre."""
    det = []
    corb, cache, fichiers = rv.get("corbeille"), rv.get("cache"), rv.get("fichiers") or []
    if corb is not None:
        dates = [m for m, o in fichiers if o]
        dl = delais or corbeille_delai.delais(maintenant=maintenant)
        mention = corbeille_delai.mention_texte(dl, noms=True)
        duree = "rendus sous " + corbeille_delai.duree_texte(dl) if corbeille_delai.jours_prudents(dl) else "purge automatique coupée (%s)" % corbeille_delai.duree_texte(dl)
        det.append("%s en corbeille Radarr/Sonarr, %s%s (réserve qui se libérera)%s" % (
            go_fin(corb), duree, " (%s)" % mention if mention else "", " ; entrés du %s au %s" % (time.strftime("%d/%m", time.localtime(min(dates))),
                                                                      time.strftime("%d/%m", time.localtime(max(dates)))) if dates else ""))
    if cache is not None:
        det.append("cache Decypharr : %s (plafonné)" % go_fin(cache))
    if corb is None or not points:
        return points, det + ["corbeille non mesurée : rythme brut, corbeille comprise"]
    notes = {h.get("date"): h.get("reserves") or {} for h in hist or [] if h.get("date")}
    adj = []
    for t, f in points[:-1]:
        n = notes.get(time.strftime("%Y-%m-%d", time.localtime(t))) or {}
        if n.get("corbeille") is not None:
            k = n.get("cache") if n.get("cache") is not None else (cache or 0)
            adj.append((t, f + n["corbeille"] + k))
    t1, f1 = points[-1]
    if adj and (t1 - adj[0][0]) / 86400.0 >= 1.5:
        return adj + [(t1, f1 + corb + (cache or 0))], det + [
            "rythme sans la corbeille ni le cache, sur les relevés depuis le %s" % time.strftime("%d/%m", time.localtime(adj[0][0]))]
    return points, det + ["rythme brut, corbeille comprise, en attendant 2 jours de relevés quotidiens de la corbeille (%s)" % (
        time.strftime("premier le %d/%m", time.localtime(adj[0][0])) if adj else "aucun pour l'instant")]


def details_tailles(hist):
    """Part de /srv/media-stack et de Docker dans le NVMe, d'après les relevés quotidiens du bilan (taille et croissance sur 7 jours)."""
    out = []
    for k, libelle, _ in TAILLES_NVME:
        pts = [(h["quand"], -h["tailles"][k]) for h in hist if (h.get("tailles") or {}).get(k) is not None and h.get("quand")]
        if not pts:
            continue
        r = rythme(pts, 7)
        out.append("dont %s : %s%s" % (libelle, go(-pts[-1][1]), (" (%s%s Go/j sur %.0f j)" % ("+" if r[0] >= 0 else "−", _go_j(r[0]), r[1])) if r else ""))
    return out


# ------------------------------------------------------------------------------------------------ sondes (lecture seule)
def systemd_show(unites, proprietes):
    code, out = sh("systemctl", "show", "--timestamp=unix", *["-p" + p for p in ("Id",) + tuple(proprietes)], *unites)
    res, cur = {}, {}
    for l in out.splitlines() + [""]:
        if not l.strip():
            if cur.get("Id"):
                res[cur["Id"]] = cur
            cur = {}
            continue
        k, _, v = l.partition("=")
        cur[k] = v
    return res


def epoch(v):
    m = re.match(r"@(\d+)", v or "")
    return int(m.group(1)) if m else 0


def sonde_conteneurs(maintenant):
    code, out = sh("/bin/bash", os.path.join(SCRIPTS, "media-garde-canal.sh"), "--simuler", delai=120)
    _, noms = sh("docker", "ps", "-a", "--filter", "label=com.docker.compose.project=media", "--format", "{{.Names}}")
    return juger_conteneurs(out, code, noms.split(), os.path.exists("/run/media-garde-canal/alerte"), maintenant)


def sonde_minuteries(maintenant):
    _, out = sh("systemctl", "list-units", "--failed", "--all", "--plain", "--no-legend", "media-*")
    ko = [l.split()[0] for l in out.splitlines() if l.strip().startswith("media-")]
    tim = systemd_show(["media-%s.timer" % n for n, _, _ in MINUTERIES], ("LastTriggerUSec", "ActiveState"))
    srv = systemd_show(["media-%s.service" % n for n, _, _ in MINUTERIES], ("Result",))
    passages = {}
    for n, _, _ in MINUTERIES:
        t = tim.get("media-%s.timer" % n, {})
        passages[n] = (epoch(t.get("LastTriggerUSec")), t.get("ActiveState") == "active", srv.get("media-%s.service" % n, {}).get("Result", ""))
    try:
        demarrage = maintenant - float(open("/proc/uptime").read().split()[0])
    except (OSError, ValueError, IndexError):
        demarrage = 0
    return [juger_echecs(ko, maintenant), juger_minuteries(passages, maintenant, demarrage)]


def sonde_disques(maintenant):
    try:
        import seuils_espace
        s = seuils_espace.lire()
    except Exception:
        s = {}
    veille = lire_json("/var/lib/media-disques/etat.json") or {}
    quar = {os.path.basename(f)[len("quarantaine-"):] for f in glob.glob("/var/lib/media-disques/quarantaine-*")}
    posee = {}
    for c in quar:
        try:
            posee[c] = os.path.getmtime("/var/lib/media-disques/quarantaine-" + c)
        except OSError:
            pass
    tendance = None
    try:
        tendance = (json.loads((lire("/var/lib/media-disques/releves.jsonl") or "").strip().splitlines()[-1]).get("tendance") or {}).get("trident")
    except (ValueError, IndexError):
        pass

    def espace(chemin):
        try:
            if not os.path.ismount(chemin):
                return False, 0, 0
            u = shutil.disk_usage(chemin)
            return True, u.free, u.total
        except OSError:
            return False, 0, 0
    p, t = espace("/srv/media/library"), espace("/srv/media/trident")
    veille_active = sh("systemctl", "is-active", "media-disques-veille.service")[1].strip() == "active"
    return [juger_pool(p[0], p[1], p[2], veille.get("pool"), "pool" in quar, s.get("pool") or {}, maintenant, posee.get("pool")),
            juger_trident(t[0], t[1], t[2], veille.get("trident"), "trident" in quar, veille_active, s.get("trident") or {}, tendance, maintenant, posee.get("trident")),
            juger_ssd(lire("/var/lib/media-ssd-usure/historique.csv"), maintenant)]


def _debrid_releve():
    import importlib.util
    spec = importlib.util.spec_from_file_location("debrid_releve", os.path.join(SCRIPTS, "debrid-releve.py"))
    dr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dr)
    return dr


def commande_sonde(racine):
    """Lecture de la RACINE seulement : -f = ni tri ni stat (un readdir, pas de lecture de fichier), aucune récursion."""
    return ["ls", "-1", "-f", "--", racine]


def sondes_bloquees(racine, proc="/proc"):
    """Contrôles précédents encore bloqués sur la racine (même ligne de commande exacte) : [(pid, âge en s)]. /proc seulement (cmdline,
    stat, uptime) : rien n'est lu sur le montage."""
    cible = ("\0".join(commande_sonde(racine)) + "\0").encode()
    try:
        uptime = float(open(proc + "/uptime").read().split()[0])
        tic = os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError):
        return []
    res = []
    for pid in os.listdir(proc):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            if open("%s/%s/cmdline" % (proc, pid), "rb").read() != cible:
                continue
            champs = open("%s/%s/stat" % (proc, pid)).read().rsplit(")", 1)[1].split()
            res.append((int(pid), max(0, int(uptime - int(champs[19]) / tic))))
        except (OSError, ValueError, IndexError):
            continue
    return res


ERREURS_MONTAGE = (("not connected", "transport coupé"), ("input/output", "erreur d'entrée-sortie"), ("permission denied", "accès refusé"),
                   ("no such file", "dossier introuvable"), ("not a directory", "pas un dossier"), ("stale", "montage périmé"))


def sonder_montage(racine, delai=None, proc="/proc", commande=None):
    """« Le montage répond » : readdir de la racine dans un sous-processus à part (nouvelle session), tué (SIGKILL au groupe) au bout de
    `delai` s ; on n'attend jamais la fin de la sortie d'un processus tué (un lecteur FUSE bloqué ne doit pas figer le bilan). Si un contrôle
    précédent est toujours bloqué, pas de nouvel essai (les processus bloqués ne s'empilent pas)."""
    delai = SONDE_DELAI_S if delai is None else delai
    vieux = [a for _, a in sondes_bloquees(racine, proc) if a > 2 * delai]
    if vieux:
        return {"resultat": "deja-fige", "depuis": max(vieux), "n": len(vieux)}
    t0 = time.monotonic()
    try:
        p = subprocess.Popen(commande or commande_sonde(racine), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    except OSError:
        return {"resultat": "erreur", "erreur": "contrôle impossible à lancer"}
    try:
        out, err = p.communicate(timeout=delai)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, 9)
        except OSError:
            pass
        for f in (p.stdout, p.stderr):
            try:
                f.close()
            except OSError:
                pass
        try:
            p.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
        return {"resultat": "fige", "duree": None}
    d = round(time.monotonic() - t0, 2)
    if p.returncode != 0:
        e = err.decode("utf-8", "replace").lower()
        return {"resultat": "erreur", "duree": d,
                "erreur": next((t for m, t in ERREURS_MONTAGE if m in e), "code de sortie %d" % p.returncode)}
    n = sum(1 for x in out.split(b"\n") if x and x not in (b".", b".."))
    if not n:
        return {"resultat": "vide", "duree": d, "entrees": 0}
    return {"resultat": "lent" if d > SONDE_LENT_S else "ok", "duree": d, "entrees": n}


def monte_sur(racine, mountinfo="/proc/self/mountinfo"):
    """True si `racine` est un point de montage fuse (rclone) d'après /proc/self/mountinfo (rien lu sur le montage) ; None si illisible."""
    t = lire(mountinfo)
    if t is None:
        return None
    for l in t.splitlines():
        av, _, ap = l.partition(" - ")
        c = av.split()
        if len(c) > 4 and c[4].replace("\\040", " ") == racine:
            return (ap.split() or [""])[0].startswith("fuse")
    return False


def etat_conteneur(nom=CONTENEUR_DEBRID):
    """docker inspect borné (gabarit : état, santé, démarrage, redémarrages ; ni environnement ni configuration). None si docker est muet."""
    code, out = sh("docker", "inspect", "-f", "{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}|{{.State.StartedAt}}|{{.RestartCount}}",
                   nom, delai=10)
    if code is None:
        return None
    if code != 0:
        return {"etat": "absent", "sante": "", "demarre": 0, "redemarrages": 0}
    e, s, dem, n = (out.strip().split("|") + ["", "", "", ""])[:4]
    return {"etat": e, "sante": s, "demarre": iso_epoch(dem) or 0, "redemarrages": int(n) if n.isdigit() else 0}


def sonde_alldebrid(maintenant):
    """bilan-streaming-20261228 : état du conteneur (docker inspect), présence du montage (/proc/self/mountinfo), API rc de rclone
    (core/stats, vfs/stats, mount/listmounts : UN docker exec, code de debrid-releve.py), racine du montage lue sans récursion avec un
    délai strict de SONDE_DELAI_S (sous-processus tuable), journal de Decypharr (3 h). Avant : « timeout 15 ls -1 » sur la racine."""
    racine = MONTAGE_HOTE
    ct = etat_conteneur()
    monte = monte_sur(racine)
    so = sonder_montage(racine) if monte is not False else {"resultat": "non-tente"}
    rc = None
    if ct is not None and ct.get("etat") == "running":
        try:
            rc = _debrid_releve().interroger_rc(METHODES_RC, delai=10)
        except Exception:
            rc = None
    journal = ""
    try:   # 3 h : de quoi voir 3 échecs de rafraîchissement de suite ; les erreurs de lecture ne sont comptées que sur 1 h
        r = subprocess.run(["docker", "logs", "--timestamps", "--since", "3h", CONTENEUR_DEBRID], capture_output=True, text=True, timeout=20)
        journal = r.stdout + r.stderr
    except (OSError, subprocess.SubprocessError):
        pass
    return juger_alldebrid({"conteneur": ct, "monte": monte, "rc": rc, "sonde": so}, journal, maintenant)


def sonde_lectures_debrid(maintenant):
    """releve-debrid-20261228 : relit les relevés de debrid-releve.py (24 h glissantes, sans le journal de rclone : léger)."""
    dr = _debrid_releve()
    if not os.path.isdir(dr.DOSSIER) or not glob.glob(os.path.join(dr.DOSSIER, "*.jsonl*")):
        return juger_lectures_debrid(None, None, maintenant)
    r = dr.resume(maintenant - 86400, maintenant, dr.DOSSIER, avec_journal=False)
    hier = lire_json(os.path.join(dr.DOSSIER, "resume-%s.json" % dr.jour_de(maintenant - 86400)))
    return juger_lectures_debrid(r, hier, maintenant)


def sonde_taches_nuit(maintenant):
    """durees-taches-20261228 : relit les exécutions notées par durees-taches.py (8 jours : la nuit et la médiane de 7 jours)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("durees_taches", os.path.join(SCRIPTS, "durees-taches.py"))
    dt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dt)
    if not os.path.isdir(dt.DOSSIER) or not dt.fichiers(dt.DOSSIER):
        return juger_taches_nuit(None, None, maintenant)
    a = dt.analyser_nuit(dt.lire_executions(maintenant - 8 * 86400, maintenant, dt.DOSSIER), maintenant)
    etat = lire_json(os.path.join(dt.DOSSIER, "etat.json")) or {}
    return juger_taches_nuit(a, etat.get("dernier") if isinstance(etat, dict) else None, maintenant)


def sonde_demandes(maintenant):
    """bilan-chaine-20261228 : scripts/demandes-en-route.py --json dans un sous-processus tué au bout de DEMANDES_DELAI_S (code 0 : lu ;
    1 : une application n'a pas répondu, dit dans « erreurs »). Échec, délai dépassé ou sortie illisible : ligne orange « état inconnu »."""
    code, out = sh("/usr/bin/python3", "-I", os.path.join(SCRIPTS, "demandes-en-route.py"), "--json", delai=DEMANDES_DELAI_S)
    try:
        r = json.loads(out) if code in (0, 1) else None
    except ValueError:
        r = None
    return juger_demandes(r, maintenant)


def sonde_ocr(maintenant):
    d = OCR_DONNEES
    plafond = OCR_PLAFOND_DEFAUT
    m = re.search(r"--plafond-nuit[ =](\d+)", lire("/etc/systemd/system/media-st-ocr.service") or "")
    if m:
        plafond = int(m.group(1))
    tim = systemd_show(["media-st-ocr.timer"], ("ActiveState", "LastTriggerUSec")).get("media-st-ocr.timer", {})
    srv = systemd_show(["media-st-ocr.service"], ("Result",)).get("media-st-ocr.service", {})
    return juger_ocr(lire_json(d + "/index.json"), lire_json(d + "/inventaire.json"), lire_json(d + "/nuit.json"),
                     (tim.get("ActiveState") == "active", epoch(tim.get("LastTriggerUSec")), srv.get("Result", "")), plafond, maintenant)


def ntfy_24h(sujet):
    """Messages du cache ntfy (24 h) d'un sujet, une fois par suite mise à jour ; jeton lu par lib_commun, jamais affiché. Essais exclus."""
    jeton = lc.env("NTFY_TOKEN")
    r = urllib.request.Request("%s%s/json?poll=1&since=24h" % (lc.NTFY_URL, sujet), headers={"Authorization": "Bearer " + jeton})
    suites = {}
    for l in urllib.request.urlopen(r, timeout=8).read().decode("utf-8", "replace").splitlines():
        try:
            m = json.loads(l)
        except ValueError:
            continue
        if m.get("event") == "message" and "[essai]" not in (m.get("title") or ""):
            suites[m.get("sequence_id") or m["id"]] = m
    return list(suites.values())


def lignes_24h(texte, maintenant):
    """Lignes « AAAA-MM-JJ HH:MM:SS … » (heure locale) des dernières 24 h."""
    out = []
    for l in (texte or "").splitlines():
        try:
            t = time.mktime(time.strptime(l[:19], "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            continue
        if maintenant - t <= 86400:
            out.append((t, l[20:]))
    return out


def sonde_notifications(etat, maintenant):
    try:
        tel, bil = ntfy_24h(lc.env("NTFY_TOPIC", "media")), ntfy_24h(lc.SUJET_BILAN)
    except Exception:
        tel = bil = None
    d = "/var/lib/media-pret-a-regarder"
    jp = lignes_24h(lire(d + "/journal.log"), maintenant)
    ep = ((lire_json(d + "/etat.json") or {}).get("episodes") or {}).values()
    pret = {"actif": sh("systemctl", "is-active", "media-pret-a-regarder.timer")[1].strip() == "active",
            "envoyes": sum(1 for x in ep if iso_epoch(x.get("notifie")) and maintenant - iso_epoch(x.get("notifie")) <= 86400),
            "notifs": sum(1 for _, l in jp if l.startswith("notification envoyée")),
            "ratees": sum(1 for _, l in jp if l.startswith("notification NON envoyée")),
            "passage": max((t for t, _ in jp), default=0)}
    echecs = ["disques, %s" % time.strftime("%H:%M", time.localtime(t)) for t, l in lignes_24h(lire("/var/lib/media-disques/evenements.log"), maintenant)
              if "ALERTE NON ENVOYÉE" in l]
    # ligne rouge du bilan restée sans notification au passage précédent (envoi raté : nouvel essai à ce passage)
    echecs += ["bilan de santé : %s" % i for i, r in sorted(((etat or {}).get("rouges") or {}).items())
               if not r.get("notifie") and maintenant - int(r.get("depuis") or maintenant) >= PERIODE_S - 60]
    return juger_notifications(tel, bil, pret, echecs, maintenant)


def unites_classees_kit(chemin):
    """Unités connues de kit.py (ESSENTIEL, COMPLET, PROPRES_STATION, unités de l'installateur), services des minuteries et chemins compris,
    comme tests/test-kit-suite.py. Lecture du TEXTE (ast.literal_eval) : kit.py n'est pas exécuté. None si illisible."""
    try:
        arbre = ast.parse(open(chemin, encoding="utf-8").read())
    except (OSError, SyntaxError, ValueError):
        return None
    k = {"media-stack.service", "media.slice"}
    for n in arbre.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) \
                and n.targets[0].id in ("ESSENTIEL", "COMPLET", "PROPRES_STATION"):
            try:
                k |= set(ast.literal_eval(n.value))
            except ValueError:
                return None
    k |= {u.rsplit(".", 1)[0] + ".service" for u in k if u.endswith((".timer", ".path"))}
    return k


def unites_versionnees(depot):
    """Noms des unités media-* SUIVIES par git sous scripts/ (sous-dossiers compris, comme controle-nuit.py ; archives/ et tests/ exclus)."""
    code, out = sh("git", "-C", depot, "ls-files", "-z", "scripts", delai=30)
    if code != 0:
        return None
    return {os.path.basename(f) for f in out.split("\0") if f and not f.startswith(("scripts/archives/", "scripts/tests/"))
            and re.match(r"^media[-.].*$", os.path.basename(f)) and f.endswith(EXT_UNITES)}


def sonde_unites(maintenant):
    etc = "/etc/systemd/system"
    posees = sorted(f for f in os.listdir(etc) if f.startswith(("media-", "media.")) and f.endswith(EXT_UNITES)
                    and os.path.isfile(os.path.join(etc, f)) and not os.path.islink(os.path.join(etc, f)))
    return juger_unites(posees, unites_versionnees(DEPOT), unites_classees_kit(os.path.join(DEPOT, "installation", "serveur", "kit.py")), maintenant)


def sonde_derive(maintenant):
    """v102 : une ligne « Dérive de configuration » (scripts/derive-config.py, lecture seule)."""
    spec = importlib.util.spec_from_file_location("derive_config", os.path.join(SCRIPTS, "derive-config.py"))
    d = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(d)
    return d.ligne_bilan(d.controler(pile=PILE, depot=DEPOT), ligne, maintenant)


def sonde_couverture(etat, maintenant, garder):
    cache = (etat or {}).get("couverture") or {}
    if cache.get("resultat") and maintenant - cache.get("t", 0) < VALIDITE_COUVERTURE_S:
        return juger_couverture(cache["resultat"], cache["t"], maintenant)
    _, out = sh("/usr/bin/python3", "-I", os.path.join(SCRIPTS, "bazarr-prioritaires.py"), "--couverture", delai=180)
    c = lire_couverture(out)
    if c and garder is not None:
        garder["couverture"] = {"t": maintenant, "resultat": c}
    return juger_couverture(c, maintenant, maintenant)


def sonde_lingarr(maintenant):
    d = "/var/lib/media-st-traduire"
    return juger_lingarr(lire(d + "/journal.log"), lire_json(d + "/etat.json"),
                         sh("systemctl", "is-active", "media-st-traduire.timer")[1].strip() == "active",
                         sh("systemctl", "is-active", "media-lingarr-relais.service")[1].strip() == "active", maintenant)


def sonde_rapatriement(maintenant):
    d = PILE + "/config/demandes/data/rapatriement"
    return juger_rapatriement(lire_json(d + "/etat.json"), lire_json(d + "/avancement.json"), maintenant)


def sonde_sauvegardes(maintenant):
    u = "media-sauvegarde-github"
    tim = systemd_show([u + ".timer"], ("ActiveState",)).get(u + ".timer", {})
    srv = systemd_show([u + ".service"], ("Result", "ExecMainExitTimestamp")).get(u + ".service", {})
    _, j = sh("journalctl", "-u", u + ".service", "--since", "-3d", "-o", "cat", "--no-pager", delai=30)
    ok = [l.strip() for l in j.splitlines() if re.search(r"4/4 OK : ", l)]
    rep = "/var/lib/media-bilan/"
    archives = [f for f in glob.glob("/var/lib/media-sauvegardes/media-config-*.tar.zst*") if not f.endswith(".sha256")]
    age = maintenant - max(os.path.getmtime(f) for f in archives) if archives else None
    return [juger_github(tim.get("ActiveState") == "active", srv.get("Result", ""), epoch(srv.get("ExecMainExitTimestamp")), ok[-1] if ok else "", maintenant),
            juger_cle(os.path.exists(rep + "phrase-github-hors-station.ok"), os.path.exists(rep + "cle-sauvegarde-hors-station.ok"),
                      os.path.exists(PILE + "/secrets/sauvegarde-github.phrase"), maintenant),
            juger_locale(age, lire(rep + "config-restauration.etat"), maintenant)]


def sonde_box(maintenant):
    if lc.box_absente():
        return juger_box(True, None, None, maintenant)
    try:
        r = lc.kodi_rpc("JSONRPC.Ping", timeout=6)
        return juger_box(False, r, lc._kodi_etat.get("bon") or "", maintenant)
    except Exception as e:   # injoignable, identifiants refusés : la box ne répond pas comme attendu
        return juger_box(False, type(e).__name__, None, maintenant)


def bilan(etat=None, garder=None, maintenant=None):
    """Toutes les lignes, triées rouge -> orange -> vert (ordre d'origine à état égal). Une sonde qui plante devient une ligne orange."""
    maintenant = maintenant or int(time.time())
    sondes = (("conteneurs", lambda: [sonde_conteneurs(maintenant)]), ("minuteries", lambda: sonde_minuteries(maintenant)),
              ("disques", lambda: sonde_disques(maintenant)), ("place", lambda: [sonde_place(maintenant, garder)]),
              ("alldebrid", lambda: [sonde_alldebrid(maintenant)]),
              ("lectures-debrid", lambda: [sonde_lectures_debrid(maintenant)]),
              ("soustitres", lambda: [sonde_couverture(etat, maintenant, garder)]), ("lingarr", lambda: [sonde_lingarr(maintenant)]),
              ("rapatriement", lambda: [sonde_rapatriement(maintenant)]),
              ("ocr", lambda: [sonde_ocr(maintenant)]), ("notifications", lambda: [sonde_notifications(etat, maintenant)]),
              ("unites", lambda: [sonde_unites(maintenant)]), ("derive", lambda: [sonde_derive(maintenant)]),
              ("maj-images", lambda: [sonde_maj_images(maintenant)]),
              ("suites", lambda: [juger_suites(lire_json("/var/lib/media-garde/suites.json"), maintenant)]),
              ("taches-nuit", lambda: [sonde_taches_nuit(maintenant)]),
              ("menage", lambda: [juger_menage(lire_json(MENAGE_DERNIERS), maintenant)]),
              ("demandes", lambda: [sonde_demandes(maintenant)]),
              ("essais", lambda: [juger_tests(lire_json("/var/lib/media-tests-nuit/dernier.json"), maintenant),
                                  juger_controle(lire_json("/var/lib/media-controle/dernier.json"), maintenant)]),
              ("sauvegardes", lambda: sonde_sauvegardes(maintenant)), ("box", lambda: [sonde_box(maintenant)]))
    lignes = []
    for nom, f in sondes:
        try:
            lignes += f()
        except Exception as e:
            lignes.append(ligne("erreur-" + nom, "Relevé « %s »" % nom, "orange", "Ce relevé a échoué (%s) : état inconnu." % type(e).__name__, maintenant))
    return sorted(lignes, key=lambda l: ORDRE[l["etat"]])


# ------------------------------------------------------------------------------------------------ v102 : historique des incidents
def derniers_etats(entrees):
    """-> {id : dernier état enregistré, SELON L'ORDRE DU FICHIER} (une horloge qui recule ne change pas « le dernier »). Une ligne jamais
    enregistrée est supposée verte (seuls les écarts à « vert » sont notés au premier passage)."""
    res = {}
    for e in entrees:
        res[e["id"]] = e["vers"]
    return res


def changements(lignes, entrees, maintenant):
    """Lignes à ajouter à l'historique : celles dont l'état a CHANGÉ depuis la dernière entrée connue, plus « plus suivi » pour une ligne qui était
    hors du vert et a disparu du bilan (sauf si une sonde a planté : « erreur-… » présent, l'incident reste ouvert). Pur."""
    valides = entrees_valides(entrees)
    avant = derniers_etats(valides)
    res, presents = [], {l["id"] for l in lignes}
    for l in lignes:
        ref = "vert" if avant.get(l["id"]) == ETAT_FIN else avant.get(l["id"], "vert")
        if l["etat"] != ref:
            res.append({"t": maintenant, "id": l["id"], "titre": l["titre"], "de": avant.get(l["id"]), "vers": l["etat"], "phrase": l["phrase"][:200]})
    if not any(i.startswith("erreur-") for i in presents):
        titres = {e["id"]: e.get("titre", e["id"]) for e in valides}
        res += [{"t": maintenant, "id": i, "titre": titres.get(i, i), "de": v, "vers": ETAT_FIN, "phrase": "ligne disparue du bilan"}
                for i, v in avant.items() if v in ("orange", "rouge") and i not in presents]
    return res


def elaguer(entrees, maintenant):
    """Retire les entrées de plus de ETATS_JOURS jours, sauf la dernière d'une ligne encore hors du vert (son début doit rester connu)."""
    limite, dernier = maintenant - ETATS_JOURS * 86400, {}
    for i, e in enumerate(entrees):
        dernier[e["id"]] = i
    return [e for i, e in enumerate(entrees) if e["t"] >= limite or (dernier[e["id"]] == i and e["vers"] in ("orange", "rouge"))]


def entrees_valides(brutes):
    """Entrées lisibles, DANS L'ORDRE DU FICHIER (pas de tri par date : une horloge qui recule ne doit pas réordonner l'historique)."""
    return [e for e in brutes if isinstance(e, dict) and isinstance(e.get("t"), (int, float)) and not isinstance(e.get("t"), bool)
            and isinstance(e.get("id"), str) and (e.get("vers") in ORDRE or e.get("vers") == ETAT_FIN)]


@contextlib.contextmanager
def verrou_etats(fichier, delai=3):
    """Verrou exclusif sur fichier + « .lock », non bloquant, repris pendant `delai` secondes au plus ; OSError si occupé."""
    os.makedirs(os.path.dirname(fichier), mode=0o755, exist_ok=True)
    with open(fichier + ".lock", "a") as f:
        fin = time.time() + delai
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() >= fin:
                    raise
                time.sleep(0.2)
        yield


def enregistrer_etats(fichier, lignes, maintenant, delai=3):
    """Ajoute les changements d'état au fichier jsonl (90 jours). Tolère une ligne tronquée (ignorée ; on repart à la ligne avant d'ajouter). -> changements."""
    with verrou_etats(fichier, delai):
        entrees = entrees_valides(lire_jsonl(fichier))
        nouveaux = changements(lignes, entrees, maintenant)
        gardees = elaguer(entrees, maintenant)
        if len(gardees) != len(entrees) or (os.path.exists(fichier) and not (lire(fichier) or "\n").endswith("\n")):
            ecrire(fichier, "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in gardees + nouveaux))
        elif nouveaux:
            with open(fichier, "a", encoding="utf-8") as f:
                f.write("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in nouveaux))
    return nouveaux


def incidents(entrees, maintenant, jours=INCIDENTS_JOURS):
    """Incidents = périodes hors du vert d'une ligne (l'orange qui devient rouge reste UN incident, au pire état). Fin : retour au vert, ou
    « plus suivi » (ligne disparue : pas une guérison). -> liste triée du plus récent, {id, titre, debut, fin (None : en cours), pire, plus_suivi, duree_s},
    ceux qui ont commencé ou fini dans les `jours` derniers jours."""
    cours, res = {}, []
    for e in entrees_valides(entrees):
        i = cours.get(e["id"])
        if e["vers"] in ("orange", "rouge"):
            if i is None:
                i = cours[e["id"]] = {"id": e["id"], "titre": e.get("titre", e["id"]), "debut": e["t"], "fin": None, "pire": e["vers"], "plus_suivi": False}
            elif ORDRE[e["vers"]] < ORDRE[i["pire"]]:
                i["pire"] = e["vers"]
        elif i is not None:
            i["fin"], i["plus_suivi"] = e["t"], e["vers"] == ETAT_FIN
            res.append(cours.pop(e["id"]))
    res += list(cours.values())
    for i in res:
        i["duree_s"] = max(0, (i["fin"] or maintenant) - i["debut"])
    return sorted((i for i in res if (i["fin"] or maintenant) >= maintenant - jours * 86400), key=lambda i: -i["debut"])


def texte_incidents(liste, maintenant):
    if not liste:
        return ["Incidents des %d derniers jours : aucun enregistré." % INCIDENTS_JOURS]
    out = ["Incidents des %d derniers jours :" % INCIDENTS_JOURS]
    for i in liste[:10]:
        out.append("  · %s (%s) depuis %s, %s" % (i["titre"], MOT[i["pire"]], heure_fr(i["debut"], maintenant),
                   "en cours depuis %s" % duree(i["duree_s"]) if i["fin"] is None else
                   ("durée %s, ligne plus suivie depuis %s (pas une guérison)" if i.get("plus_suivi") else "durée %s, retour à la normale %s") % (duree(i["duree_s"]), heure_fr(i["fin"], maintenant))))
    return out


# ------------------------------------------------------------------------------------------------ v102 : note de santé 0-100
def plafond_age(releve, maintenant):
    """-> (plafond, raison ou None). Relevé absent, illisible ou dans le futur : « non mesuré » (50 au plus). Jamais 100 pour une donnée périmée."""
    if not isinstance(releve, (int, float)) or isinstance(releve, bool) or releve != releve or releve <= 0 or releve > maintenant + PERIODE_S:
        return 50, "relevé absent ou illisible"
    age = maintenant - releve
    if age <= 26 * 3600:
        return 100, None
    return (80 if age <= 3 * 86400 else 50), "relevé vieux de %s" % duree(age)


def notes(lignes, maintenant):
    """-> {"globale": int|None, "composants": {id: int}, "raisons": [str]}. Note d'une ligne = min(note de son état, plafond de l'âge du relevé).
    Globale = moyenne des notes, plafonnée à NOTE_PLAFOND_ROUGE s'il y a un rouge. Aucune ligne : None (non mesuré). Pur."""
    comp, raisons = {}, []
    for l in lignes:
        plafond, raison = plafond_age(l.get("releve"), maintenant)
        n = min(NOTE_ETAT.get(l.get("etat"), 50), plafond)
        comp[l["id"]] = n
        if n < 100:
            raisons.append("%s : %d (%s%s%s)" % (l["titre"], n, MOT.get(l.get("etat"), "état inconnu"), " ; " + raison if raison else "",
                                                 " ; rappel hebdomadaire, ne change pas le verdict" if l.get("rappel") else ""))
    if not comp:
        return {"globale": None, "composants": {}, "raisons": ["aucune ligne mesurée"]}
    g = int(sum(comp.values()) / len(comp))
    if any(l.get("etat") == "rouge" for l in lignes) and g > NOTE_PLAFOND_ROUGE:
        raisons.insert(0, "note globale plafonnée à %d : au moins un point au rouge" % NOTE_PLAFOND_ROUGE)
        g = NOTE_PLAFOND_ROUGE
    return {"globale": g, "composants": comp, "raisons": raisons}


# ------------------------------------------------------------------------------------------------ rendu
def resume(lignes):
    """-> (état d'ensemble, phrase courte) : « Tout va bien », « 2 points à regarder », « 1 problème et 2 points à regarder »."""
    n = {e: sum(l["etat"] == e and not l.get("rappel") for l in lignes) for e in ORDRE}     # un « rappel » reste affiché mais ne dégrade pas le verdict
    pts = "%d point%s à regarder" % (n["orange"], "s" if n["orange"] > 1 else "")
    if n["rouge"]:
        return "rouge", "%d problème%s" % (n["rouge"], "s" if n["rouge"] > 1 else "") + (" et " + pts if n["orange"] else "")
    if n["orange"]:
        return "orange", pts
    return "vert", "Tout va bien"


def texte(lignes, maintenant):
    e, r = resume(lignes)
    n = notes(lignes, maintenant)
    out = ["Bilan de santé de la pile média — relevé du %s" % time.strftime("%d/%m/%Y %H:%M", time.localtime(maintenant)), r + ".",
           "Note de santé : %s." % ("%d/100" % n["globale"] if n["globale"] is not None else "non mesurée")] + ["   · " + x for x in n["raisons"][:8]] + [""]
    for l in lignes:
        out.append("[%-8s] %-36s %s (relevé %s)" % (MOT[l["etat"]], l["titre"], l["phrase"], heure_fr(l["releve"], maintenant)))
        out += ["             · " + d for d in l["details"]]
    return "\n".join(out)


CSS = """:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#0e1014;color:#e9eaee;font:17px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:680px;margin:0 auto;padding:16px 14px 40px}h1{font-size:1.15em;margin:0 0 4px;font-weight:600}.sous{color:#a3a8b4;font-size:.9em;margin:0 0 14px}
.bandeau{border-radius:14px;padding:14px 16px;margin:0 0 16px}.resume{font-size:1.35em;font-weight:700;margin:0}
.releve{margin:6px 0 0;font-size:1em;opacity:.95}.releve b{font-size:1.25em;font-variant-numeric:tabular-nums}
.carte{background:#171a21;border-radius:12px;padding:12px 14px;margin:0 0 10px;border-left:6px solid #555}
.tete{display:flex;align-items:center;gap:10px;justify-content:space-between}.titre{font-weight:600}
.pastille{font-size:.78em;font-weight:700;padding:3px 9px;border-radius:999px;white-space:nowrap;color:#0e1014}
.phrase{margin:6px 0 2px}.heure{color:#a3a8b4;font-size:.82em}details{margin-top:6px;color:#c4c8d2;font-size:.88em}summary{cursor:pointer;color:#a3a8b4}
details ul{margin:6px 0 0;padding-left:18px}.vert{border-color:#3fb950}.orange{border-color:#d29922}.rouge{border-color:#f85149}
.b-vert{background:#1c3324;color:#7ee2a0}.b-orange{background:#3a2e12;color:#f0c35a}.b-rouge{background:#3d1717;color:#ff9b95}
.p-vert{background:#3fb950}.p-orange{background:#d29922}.p-rouge{background:#f85149}#vieux{display:none;background:#3a2e12;color:#f0c35a;border-radius:10px;padding:10px 12px;margin:0 0 12px}
footer{color:#7d8290;font-size:.8em;margin-top:18px}"""


def page_html(lignes, maintenant):
    e, r = resume(lignes)
    quand_jour = time.strftime("%d/%m/%Y", time.localtime(maintenant))
    js = "(function(){var t=%d;if(Date.now()/1000-t>2700){document.getElementById('vieux').style.display='block'}})();" % maintenant
    h = "sha256-" + base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    cartes = []
    for l in lignes:
        det = ""
        if l["details"]:
            det = "<details><summary>Détails</summary><ul>%s</ul></details>" % "".join("<li>%s</li>" % html.escape(d) for d in l["details"])
        cartes.append('<section class="carte %s"><div class="tete"><span class="titre">%s</span><span class="pastille p-%s">%s</span></div>'
                      '<p class="phrase">%s</p><div class="heure">Relevé : %s</div>%s</section>' % (
                          l["etat"], html.escape(l["titre"]), l["etat"], MOT[l["etat"]], html.escape(l["phrase"]),
                          html.escape(heure_fr(l["releve"], maintenant)), det))
    return """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src '%s'; base-uri 'none'; form-action 'none'">
<meta http-equiv="refresh" content="300"><meta name="robots" content="noindex"><meta name="theme-color" content="#0e1014">
<title>Santé de la médiathèque</title><style>%s</style></head>
<body><main><h1>Santé de la médiathèque</h1>
<div class="bandeau b-%s"><p class="resume">%s</p><p class="releve">Dernier relevé : <b>%s</b> · %s</p></div>
<div id="vieux">Ce relevé a plus de 45 minutes : le bilan ne tourne peut-être plus.</div>
<p class="sous">%d lignes · mises à jour toutes les 15 min · la page se recharge toute seule</p>
%s
<footer>Vert : rien à faire · À voir : sans urgence · Problème : panne ou action requise. Page en lecture seule (scripts/bilan-sante.py).</footer>
</main><script>%s</script></body></html>
""" % (h, CSS, e, html.escape(r), time.strftime("%H:%M", time.localtime(maintenant)), html.escape(quand_jour), len(lignes), "\n".join(cartes), js)


def ecrire(chemin, contenu, mode=0o644):
    d = os.path.dirname(chemin)
    os.makedirs(d, mode=0o755, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(contenu)
    os.chmod(tmp, mode)
    os.replace(tmp, chemin)


def produire(dossier_www, lignes, maintenant):
    e, r = resume(lignes)
    ecrire(os.path.join(dossier_www, "bilan.json"), json.dumps({"quand": maintenant, "quand_fr": time.strftime("%d/%m/%Y %H:%M", time.localtime(maintenant)),
                                                                "etat": e, "resume": r, "note": notes(lignes, maintenant), "lignes": lignes}, ensure_ascii=False, indent=1))
    ecrire(os.path.join(dossier_www, "index.html"), page_html(lignes, maintenant))


# ------------------------------------------------------------------------------------------------ notification (passage au rouge)
def a_notifier(lignes, etat, maintenant):
    """-> (lignes à notifier, nouvel état). Une ligne notifiée une fois par passage au rouge ; pas de nouvel envoi pour la même ligne avant
    ANTI_REPETITION_S (ligne qui clignote) ; un envoi raté est retenté au passage suivant. Pur."""
    avant = (etat or {}).get("rouges") or {}
    envois = dict((etat or {}).get("envois") or {})
    rouges, nouvelles = {}, []
    for l in lignes:
        if l["etat"] != "rouge":
            continue
        p = avant.get(l["id"]) or {}
        r = {"depuis": p.get("depuis") or maintenant, "notifie": p.get("notifie")}
        if not r["notifie"]:
            if maintenant - int(envois.get(l["id"], 0)) >= ANTI_REPETITION_S:
                nouvelles.append(l)
            else:
                r["notifie"] = "deja"           # déjà envoyé il y a moins de 6 h : on ne répète pas
        rouges[l["id"]] = r
    return nouvelles, {"rouges": rouges, "envois": envois}


def _entier(v):
    try:
        return int(v)
    except (ValueError, TypeError, OverflowError):
        return 0


def rappels_dus(lignes, etat, maintenant):
    """-> (lignes « rappel » à notifier cette semaine, nouveau dictionnaire {id: dernier envoi}). Une fois par RAPPEL_HEBDO_S, jamais pour une ligne verte. Pur."""
    avant = (etat or {}).get("rappels")
    avant = avant if isinstance(avant, dict) else {}
    presentes = {l["id"] for l in lignes}
    vivants = {l["id"] for l in lignes if l.get("rappel") and l["etat"] != "vert"}
    dus = [l for l in lignes if l["id"] in vivants and maintenant - _entier(avant.get(l["id"])) >= RAPPEL_HEBDO_S]
    # une ligne absente de CE passage (sonde plantée) garde son horodatage : pas de renvoi de rappel à son retour ; une ligne verte ou sans rappel est oubliée
    return dus, {i: t for i, t in avant.items() if i in vivants or i not in presentes}


def notifier_rappels(dus, rappels, maintenant, envoyer=None):
    envoyer = envoyer or lc.ntfy
    for l in dus:
        if envoyer("Rappel hebdomadaire : " + l["titre"].lower(), "%s : %s" % (l["titre"], l["phrase"]), priorite=3, categorie="probleme",
                   cle="bilan-sante-rappel-" + l["id"], clic=URL_PAGE or None):
            rappels[l["id"]] = maintenant
    return rappels


def notifier(nouvelles, nouvel_etat, maintenant, envoyer=None):
    if not nouvelles:
        return True
    envoyer = envoyer or lc.ntfy
    titre = "Bilan de santé : " + (nouvelles[0]["titre"].lower() + " au rouge" if len(nouvelles) == 1 else "%d points au rouge" % len(nouvelles))
    corps = "\n".join("%s : %s" % (l["titre"], l["phrase"]) for l in nouvelles)
    calme = lc.heures_calmes_maintenant()
    ok = envoyer(titre, corps, priorite=4, categorie="probleme", cle="bilan-sante-" + "-".join(sorted(l["id"] for l in nouvelles)),
                 clic=URL_PAGE or None, topic=lc.SUJET_BILAN if calme else None)
    if ok:
        for l in nouvelles:
            nouvel_etat["rouges"][l["id"]]["notifie"] = maintenant
            nouvel_etat["envois"][l["id"]] = maintenant
    return ok


# ------------------------------------------------------------------------------------------------ serveur en lecture seule
def servir():
    import http.server, socketserver, threading
    www = os.path.join(DOSSIER, "www")
    types = {"index.html": "text/html; charset=utf-8", "bilan.json": "application/json; charset=utf-8"}

    class Gestion(http.server.BaseHTTPRequestHandler):
        server_version = "bilan-sante"
        sys_version = ""

        def _envoyer(self, corps_seul):
            nom = {"/": "index.html", "/index.html": "index.html", "/bilan.json": "bilan.json"}.get(self.path.split("?", 1)[0])
            try:
                donnees = open(os.path.join(www, nom), "rb").read() if nom else None
            except OSError:
                donnees = None
            if donnees is None:
                self.send_error(404, "introuvable")
                return
            self.send_response(200)
            self.send_header("Content-Type", types[nom])
            self.send_header("Content-Length", str(len(donnees)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            if not corps_seul:
                self.wfile.write(donnees)

        def do_GET(self):
            self._envoyer(False)

        def do_HEAD(self):
            self._envoyer(True)

        def _refus(self):
            self.send_error(405, "lecture seule")
        do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _refus

        def log_message(self, *a):
            pass

    class Serveur(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True
        allow_reuse_address = True

        def server_bind(self):
            try:   # 10.0.0.10 peut arriver après le démarrage du service : IP_FREEBIND
                self.socket.setsockopt(socket.SOL_IP, getattr(socket, "IP_FREEBIND", 15), 1)
            except OSError:
                pass
            super().server_bind()

    serveurs = []
    for a in ECOUTE.split():
        hote, _, port = a.rpartition(":")
        serveurs.append(Serveur((hote, int(port)), Gestion))
        print("écoute %s" % a, flush=True)
    for s in serveurs[1:]:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    serveurs[0].serve_forever()


# ------------------------------------------------------------------------------------------------ modes
def retour():
    enleves = []
    for f in [os.path.join(DOSSIER, "www", n) for n in FICHIERS_PAGE] + [os.path.join(DOSSIER, n) for n in ("etat.json", PLACE_FICHIER, ETATS_FICHIER)]:
        if os.path.exists(f):
            os.remove(f)
            enleves.append(f)
    for d in (os.path.join(DOSSIER, "www"), DOSSIER):
        try:
            os.rmdir(d)
            enleves.append(d + "/")
        except OSError:
            pass
    print("supprimé : " + (", ".join(enleves) if enleves else "rien (déjà propre)"))
    print("unités (si posées) : systemctl disable --now media-bilan-sante.timer media-bilan-sante-page.service ; "
          "rm /etc/systemd/system/media-bilan-sante.service /etc/systemd/system/media-bilan-sante.timer /etc/systemd/system/media-bilan-sante-page.service ; "
          "systemctl daemon-reload")
    return 0


def main(a):
    if "--servir" in a:
        servir()
        return 0
    if "--retour" in a:
        return retour()
    if "--simuler" not in a and "--appliquer" not in a:
        print("mode attendu : --simuler [--page DOSSIER] | --appliquer [--sans-notification] | --retour | --servir", file=sys.stderr)
        return 2
    try:
        os.nice(10)
    except OSError:
        pass
    maintenant = int(time.time())
    fichier_etat = os.path.join(DOSSIER, "etat.json")
    etat = lire_json(fichier_etat)
    etat = etat if isinstance(etat, dict) else {}          # etat.json abîmé ou d'un autre type : on repart de zéro, le bilan se fait
    if "--simuler" in a:
        lignes = bilan(etat, None, maintenant)
        print(texte(lignes, maintenant))
        try:
            print("\n".join(texte_incidents(incidents(lire_jsonl(os.path.join(DOSSIER, ETATS_FICHIER)), maintenant), maintenant)))
        except Exception as e:
            print("incidents récents illisibles (%s)" % type(e).__name__, file=sys.stderr)
        if "--page" in a:
            d = a[a.index("--page") + 1]
            produire(d, lignes, maintenant)
            print("\npage écrite (essai) : %s/index.html" % d)
        return 0
    garder = {}
    lignes = bilan(etat, garder, maintenant)
    produire(os.path.join(DOSSIER, "www"), lignes, maintenant)
    nouvelles, nouvel = a_notifier(lignes, etat, maintenant)
    nouvel["couverture"] = garder.get("couverture") or etat.get("couverture") or {}
    if nouvelles and "--sans-notification" not in a:
        if not notifier(nouvelles, nouvel, maintenant):
            print("notification impossible : nouvel essai au prochain passage", file=sys.stderr)
    try:
        dus, nouvel["rappels"] = rappels_dus(lignes, etat, maintenant)
        if dus and "--sans-notification" not in a:
            nouvel["rappels"] = notifier_rappels(dus, nouvel["rappels"], maintenant)
    except Exception as e:      # un rappel qui échoue ne doit pas empêcher d'écrire etat.json
        print("rappels hebdomadaires impossibles (%s) : ignorés ce passage" % type(e).__name__, file=sys.stderr)
        nouvel["rappels"] = etat.get("rappels") if isinstance(etat.get("rappels"), dict) else {}
    ecrire(fichier_etat, json.dumps(nouvel, ensure_ascii=False), 0o600)
    hist = releve_du_jour(lire_jsonl(os.path.join(DOSSIER, PLACE_FICHIER)), garder.get("place"))
    if hist is not None:      # relevé quotidien de la place (premier passage de la journée)
        ecrire(os.path.join(DOSSIER, PLACE_FICHIER), "".join(json.dumps(h, ensure_ascii=False) + "\n" for h in hist))
    try:
        enregistrer_etats(os.path.join(DOSSIER, ETATS_FICHIER), lignes, maintenant)
    except Exception as e:      # historique des incidents : utile, jamais indispensable au bilan
        print("historique des incidents non écrit (%s)" % type(e).__name__, file=sys.stderr)
    try:
        print("\n".join(texte_incidents(incidents(lire_jsonl(os.path.join(DOSSIER, ETATS_FICHIER)), maintenant), maintenant)))
    except Exception as e:
        print("incidents récents illisibles (%s)" % type(e).__name__, file=sys.stderr)
    e, r = resume(lignes)
    print("%s : %s (%d lignes)%s" % (MOT[e], r, len(lignes), " ; passage(s) au rouge : " + ", ".join(l["id"] for l in nouvelles) if nouvelles else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
