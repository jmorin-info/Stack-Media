#!/usr/bin/env python3
"""Lance ensemble les séries de tests HORS LIGNE de la pile média (tests-nuit-20261222) : vérification de non-régression de chaque nuit.

usage : tout-lancer.py --simuler            liste ce qui serait lancé (et ce qui est écarté, avec la raison) ; ne lance rien
        tout-lancer.py --lancer [--hebdo]   lance les séries retenues, l'une après l'autre, chacune avec son délai maximal
        tout-lancer.py --analyse-statique   série « analyse statique » (audits-20261227) : .py compilés, bash -n, ruff et shellcheck si présents
                                            --hebdo : ajoute les séries qui appellent le modèle local (qwen3:14b, GPU), sinon hors ligne

Garde-fous :
  - seules les séries « hors ligne » sont retenues (faux serveurs locaux, racines temporaires) : aucune ne lit ni n'écrit Radarr, Sonarr,
    Bazarr, Ombi, la PWA réels ni la box (inventaire ci-dessous, établi en lisant le code de chaque série) ;
  - chaque série (sauf le banc du rapatriement, qui crée des unités systemd transitoires) tourne dans un espace réseau PRIVÉ
    (unshare -n, boucle locale seule) : même une erreur dans un test ne peut joindre ni la vraie pile ni la box ;
  - l'unité media-tests-nuit.service ajoute ProtectSystem=strict et IPAddressDeny=any (sauf localhost) pour tout le reste ;
  - hors --hebdo, le relais du modèle est rendu introuvable (ASSISTANT_SOCK) : rien ne part vers Ollama.

Résultat : résumé « N séries, X vertes, Y rouges » ; rapport plan/tests/AAAA-MM-JJ.md (détail des rouges) ; état /var/lib/media-tests-nuit/dernier.json
(tuile Homepage « Tests de la nuit ») ; code de retour 3 s'il y a du rouge (1 = erreur du lanceur lui-même, 2 = usage ou passage déjà en cours dans le même dossier d'état,
75 = passage sauté : une autre suite complète tient le verrou de la machine). Notification ntfy (lib_commun.ntfy) seulement en cas de rouge ou de retour
au vert après un rouge. Les valeurs des secrets réels sont masquées dans le rapport (les séries n'utilisent que de faux secrets)."""
import datetime, fcntl, json, os, re, shutil, signal, subprocess, sys, tempfile, time

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")   # essais-racine-20261227 : racine essayable (arbre de travail), défaut inchangé
TESTS = PILE + "/scripts/tests"
ETAT = os.environ.get("TESTS_NUIT_ETAT", "/var/lib/media-tests-nuit")
TRAVAIL = os.environ.get("TESTS_NUIT_TRAVAIL", ETAT + "/travail")   # hors PrivateTmp : les unités transitoires du banc doivent le voir
RAPPORTS = os.environ.get("TESTS_NUIT_RAPPORTS", PILE + "/plan/tests")
PY = "/usr/bin/python3"
sys.path.insert(0, PILE + "/scripts")
# essais-racine-20261227 : le venv de tv-lg est un outil de la station, non versionné ; un arbre de travail sans venv prend celui de la station
VENV_TV_LG = PILE + "/outils/venv-tv-lg/bin/python"
if not os.path.exists(VENV_TV_LG):
    VENV_TV_LG = "/srv/media-stack/outils/venv-tv-lg/bin/python"
# essais-racine-20261227 : variables d'essai, absentes la nuit (rien ne change) : séries à ne pas lancer (noms séparés par des espaces
# ou des virgules, ex. le banc du rapatriement qui crée des unités transitoires) ; TESTS_NUIT_SANS_NTFY=1 : aucune notification du lanceur
SAUTER = set(os.environ.get("TESTS_NUIT_SAUTER", "").replace(",", " ").split())

# (nom, commande, délai maximal en s, réseau privé, mode) ; mode « nuit » = chaque nuit, « hebdo » = seulement avec --hebdo
# Commandes relatives à TESTS ; {travail} = dossier de travail neuf et vide propre à la série.
SERIES = [
    ("lib_commun", [PY, "-I", TESTS + "/test_lib_commun.py"], 120, True, "nuit"),
    ("box-absence", [PY, "-I", TESTS + "/box-absence-test.py"], 300, True, "nuit"),   # box-absence-20261224 : pause d'absence de la box (condition, aucune requête, sonde, files gardées)
    ("tmdbh-fr", [PY, "-I", TESTS + "/tmdbh-fr-test.py"], 60, True, "nuit"),
    ("lpm-logique", [PY, "-I", TESTS + "/lpm-logique/test_lpm.py"], 60, True, "nuit"),
    ("notes", [PY, "-I", TESTS + "/notes-tests.py"], 300, True, "nuit"),
    ("kodi-verrous", [PY, "-I", TESTS + "/kodi-verrous-test.py"], 300, True, "nuit"),   # reprise-20261227 : gardes de lecture et KODI-VERROU (faux kodi-rpc/ssh/curl, pile copiée)
    ("vus", [PY, "-I", TESTS + "/vus-tests.py"], 300, True, "nuit"),      # pwa-vus-20261222 : état vu, faux Kodi
    ("pwa-routes", [PY, "-I", TESTS + "/pwa-routes-tests.py"], 600, True, "nuit"),   # pwa-bugs-20261222 : 1 444 vérifications des routes, faux services (≈ 2 min)
    ("infos-techniques", [PY, "-I", TESTS + "/infos-techniques-test.py"], 120, True, "nuit"),
    ("telecommande", [PY, "-I", TESTS + "/telecommande-tests.py", "--sans-modele"], 300, True, "nuit"),
    ("tv-lg", [VENV_TV_LG, "-I", TESTS + "/tv-lg-tests.py"], 180, True, "nuit"),   # tv-lg-20261222 : faux téléviseur webOS, faux Kodi
    ("tvlg-pwa", [PY, "-I", TESTS + "/tvlg-pwa-tests.py"], 120, True, "nuit"),   # pwa-tvlg-20261222 : module tvlg.py de la page, faux hôte
    ("assistant-notes", [PY, "-I", TESTS + "/assistant-notes-tests.py", "--sans-modele"], 300, True, "nuit"),
    ("kodi-faux-hote", ["/bin/bash", TESTS + "/kodi-faux-hote/lancer-sans-droits.sh"], 900, True, "nuit"),   # box-absence-20261224 (B) : compte media-faux-hote sans droits, copie en lecture seule, sans réseau
    ("repli-series", [PY, "-I", TESTS + "/repli-series-test.py"], 120, True, "nuit"),   # repli-series-20261222 : faux Sonarr HTTP + fausse base Prowlarr
    ("remplacements-langue", [PY, "-I", TESTS + "/remplacements-langue-test.py"], 120, True, "nuit"),   # remplacements-langue-20261222 : faux Radarr, fausses sondes, retour dans un dossier temporaire
    ("ecoute-langues", [PY, "-I", TESTS + "/ecoute-langues-test.py"], 120, True, "nuit"),   # bazarr-etiquettes-20261223 : langue entendue (état, choix des fichiers, profils Bazarr, table des pistes), fausses sondes, dossier temporaire
    ("versions", [PY, "-I", TESTS + "/versions/versions-tests.py"], 180, True, "nuit"),   # pwa-versions-20261222 : « Choisir la version », faux Radarr / débrideur / media-stream
    ("parite-echelle", [PY, "-I", TESTS + "/versions/parite-echelle-test.py"], 30, True, "nuit"),   # vague1-20261226 : échelle image / son de la page = celle de la station (qualite_lib), pur
    ("pwa-vlc", [PY, "-I", TESTS + "/pwa-vlc-tests.py"], 120, True, "nuit"),   # pwa-vlc-20261222 : VLC / Infuse sur le téléphone, faux fichiers, serveur local, aucun service réel   # pwa-versions-20261222 : « Choisir la version », faux Radarr / débrideur / media-stream
    ("pwa-flux", [PY, "-I", TESTS + "/pwa-flux-tests.py"], 180, True, "nuit"),   # pwa-flux-20261223 : lectures qui survivent au redémarrage de la page (vraie porte, fausse page), arrêt ciblé de « Regarder ici », original d'abord
    ("bilan-matin", [PY, "-I", TESTS + "/bilan-matin-tests.py"], 120, True, "nuit"),   # bilan-matin-20261223 : heures calmes, aiguillage ntfy (rien envoyé), budget du soir, bilan et calendrier sur faits fabriqués
    ("pwa-qualite", [PY, "-I", TESTS + "/pwa-qualite-tests.py"], 120, True, "nuit"),   # pwa-qualite-20261223 : heures calmes des notifications de la page, budget des indexeurs dans la file de dispo.py
    ("pwa-design-b", [PY, "-I", TESTS + "/pwa-design-20261223b-tests.py"], 120, True, "nuit"),   # pwa-design-20261223b : Pour toi, Pas intéressé, recherches récentes, filtres, suivi de la demande, ligne de version (node, hors réseau)
    ("anime-budget", [PY, "-I", TESTS + "/anime-budget-test.py"], 120, True, "nuit"),
    ("optimisation", [PY, "-I", TESTS + "/optimisation-test.py"], 120, True, "nuit"),   # optimisation-20261223 : coût réel des recherches de saison de remplacements-langue, condition de media-vus (faux Sonarr, base temporaire)   # anime-20261223 : coût réel des recherches Sonarr, réservations du budget commun, recherche des animés par Prowlarr (faux Sonarr / Prowlarr, fausse prowlarr.db)
    ("qualite-classement", [PY, "-I", PILE + "/scripts/qualite/preuve/banc-classement.py", "--hors-ligne"], 120, True, "nuit"),   # qualite-preuve-20261223 : référence du propriétaire + classement des scripts de remplacement sur 69 noms figés (aucun réseau)
    ("dv-cm", [PY, "-I", TESTS + "/dv-cm-test.py"], 120, True, "nuit"),   # dv-cm-20261224 : version CM 2.9 / 4.0, profils, niveaux sur RPU factices (dovi_tool generate), gardes de lecture / transfert / disques, choix des titres, inventaire temporaire
    ("lumiere-atmos", ["/usr/bin/env", "TMPDIR={travail}", PY, "-I", TESTS + "/lumiere-atmos-test.py"], 300, True, "nuit"),   # dv-atmos-station-20261231 : précalcul « Lumière du film » (L1 sur RPU factices) et « Les sons dans la pièce » (OAMD sur unités TrueHD fabriquées), heures 02:30-04:45 et --jusqua, locaux seulement, seuil AllDebrid, déjà calculé, faux Radarr ; bout en bout sur un MKV fabriqué (vrai conteneur de sonde, réseau coupé ; TMPDIR hors du /tmp privé de l'unité)
    ("planning-nuit", [PY, "-I", TESTS + "/planning-nuit-test.py"], 60, True, "nuit"),   # planning-nuit-20261228 : horaires décalés, verrou commun flock /run/media-nuit-gpu.lock, code 75 = passage sauté
    ("attente-unite-en-cours", ["/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "MEDIA_STACK_RACINE=" + PILE, PY, "-I", TESTS + "/attente-unite-en-cours-test.py"], 120, True, "nuit"),   # attente-unite-en-cours-20261229 : lib_commun.unite_en_cours (oneshot « activating » vu en cours, attente d'un verrou flock non comptée), faux systemctl, faux /proc ; son-animation / remux-file sans interblocage
    ("ecran-noir-afbc", [PY, "-I", TESTS + "/ecran-noir-afbc-test.py"], 120, True, "nuit"),   # audits-20261227 (I7.12) : gardes « écran noir » sous R10 et p3i T5a (faux ssh, pile jetable)
    ("box-eclipse", [PY, "-I", TESTS + "/box-eclipse-test.py"], 60, True, "nuit"),   # 31/12/2026 : outils de la box sous Eclipse (os-release sans CoreELEC dans NAME)
    ("pistes-langue-corriger", ["/usr/bin/env", "TMPDIR={travail}", PY, "-I", TESTS + "/pistes-langue-corriger-test.py"], 300, True, "nuit"),   # audits-20261227 (I7.12) : langue des pistes de sous-titres ; vidéo fabriquée par « docker run -v » : TMPDIR hors du /tmp privé de l'unité
    ("sonarr-memoire", [PY, "-I", TESTS + "/sonarr-memoire-test.py"], 60, True, "nuit"),   # audits-20261227 (I7.12) : sonarr-memoire-nuit.py (gardes, docker, systemctl et horloge remplacés)
    # fiabilite-disques-20261223 : séries écrites mais jamais lancées la nuit (audit 23/12 M7), puis tests des fonctions qui suppriment
    ("garder-trident", [PY, "-I", TESTS + "/garder-trident-test.py"], 120, True, "nuit"),   # « Garder sur le disque » pour les séries du Trident (Sonarr/Radarr factices)
    ("episode-suivant", [PY, "-I", TESTS + "/episode-suivant-test.py"], 60, True, "nuit"),   # logique « épisode suivant » de service.reperes.saut (hors Kodi)
    ("seance-fin", [PY, "-I", TESTS + "/seance-fin-test.py"], 120, True, "nuit"),   # carton de séance (heure de fin, compte à rebours) et « Séance » à la demande (hors Kodi)
    ("seance-bandes-assorties", [PY, "-I", TESTS + "/seance-bandes-assorties-test.py"], 120, True, "nuit"),   # v1.0.2 (02/01/2027) : add-on séance 1.4.0, bandes-annonces assorties au film (hors Kodi)
    ("seance-140-pose", [PY, "-I", TESTS + "/seance-140-pose-test.py"], 120, True, "nuit"),   # v1.0.2 (02/01/2027) : pose de la 1.4.0 sur fausse box (coupure, reprise, retour)
    ("note-fin", [PY, "-I", TESTS + "/note-fin-test.py"], 180, True, "nuit"),   # note-fin-20261228 : « Ton avis ? » à la fin d'un film (vrai service, faux Kodi, vrais notes.py et foyer.py sur base temporaire)
    ("note-fin-pose", [PY, "-I", TESTS + "/note-fin-pose-test.py"], 120, True, "nuit"),   # note-fin-20261228 : pose et retour sur une fausse box
    ("mes-demandes-176-pose", [PY, "-I", TESTS + "/mes-demandes-176-pose-test.py"], 120, True, "nuit"),   # moonlight-telecommande-20261231 : pose 1.7.5 -> 1.7.6 sur une fausse box
    ("reperes-saut-151-pose", [PY, "-I", TESTS + "/reperes-saut-151-pose-test.py"], 120, True, "nuit"),   # moonlight-telecommande-20261231 : pose 1.5.0 -> 1.5.1 sur une fausse box
    ("moonlight-telecommande", [PY, "-I", TESTS + "/moonlight-telecommande-20261231-test.py"], 120, True, "nuit"),   # barre de position, détail des pistes, rechargement calme, notes abîmées
    ("infos-techniques-102-pose", [PY, "-I", TESTS + "/infos-techniques-102-pose-test.py"], 120, True, "nuit"),   # infos-techniques-102-20270102 : pose 1.0.1 -> 1.0.2 sur une fausse box
    ("reperes-saut-150-pose", [PY, "-I", TESTS + "/reperes-saut-150-pose-test.py"], 120, True, "nuit"),   # moonlight-reperes-20261230 : pose 1.4.0 -> 1.5.0 de service.reperes.saut sur une fausse box (coupure et reprise, retour exact, refus de nuit, vérifier) ; 1.4.0 de référence en données, sans git
    ("coupure", [PY, "-I", TESTS + "/coupure-test.py"], 120, True, "nuit"),   # lot B moonlight-reperes-20261230 : position rendue après une coupure (faux Kodi, addon_data temporaire)
    ("theintrodb", [PY, "-I", TESTS + "/theintrodb-test.py"], 120, True, "nuit"),   # lot G moonlight-reperes-20261230 : interrupteur REPERES_TIDB, ce qui part, cache 10 jours (faux TheIntroDB sur 127.0.0.1)
    ("reperes-historique-illisible", [PY, "-I", TESTS + "/reperes-historique-illisible-test.py"], 60, True, "nuit"),   # reperes-historique-illisible-20261231 : historique Sonarr ou Radarr illisible -> passage « nouveaux » incomplet, curseur gardé, imports relus au passage suivant (faux Arr, base en mémoire)
    ("scene-cachee", [PY, "-I", TESTS + "/scene-cachee-test.py"], 120, True, "nuit"),   # lot A moonlight-reperes-20261230 : index des sous-titres, décision, publication, bouton (faux Kodi, base temporaire)
    ("reperes-nouveaux-debrid", [PY, "-I", TESTS + "/reperes-nouveaux-debrid-test.py"], 120, True, "nuit"),   # reperes-nouveaux-20261231 : passe « nouveaux » (fichier AllDebrid sauté au plafond, locaux poursuivis, historique avancé seulement après un passage complet) et est_debrid sur toute la chaîne de liens (liens fabriqués, faux Arr, base en mémoire)
    ("reperes-scenes-rattrapage", [PY, "-I", TESTS + "/reperes-scenes-rattrapage-test.py"], 120, True, "nuit"),   # reperes-nuit-20261231 : rattrapage de la scène cachée, 150 index par nuit au plus (REPERES_SCENES_PAR_NUIT), locaux d'abord, heure de fin, plage 02:30-04:45, reprise exacte, abandon après 3 essais (horloge simulée, base en mémoire)
    ("pieces-attendues", [PY, "-I", TESTS + "/pieces-attendues-test.py"], 120, True, "nuit"),   # pièces attendues de la sauvegarde (archives fabriquées)
    ("sauvegardes", [PY, "-I", TESTS + "/sauvegardes-test.py"], 300, True, "nuit"),   # audits-20261227 (I7.9, I7.15) : hors-site (rclone crypt local), disque proche, essai de restauration complète (faux docker), refus de github et privée
    ("sauvegarde-retention", [PY, "-I", TESTS + "/sauvegarde-retention-test.py"], 30, True, "nuit"),   # sauvegarde-retention-20270102 : la Release du jour n'est jamais la première supprimée (tri published_at)
    ("sauvegarde-depot-prive", [PY, "-I", TESTS + "/sauvegarde-depot-prive-test.py"], 30, True, "nuit"),   # sauvegarde-retention-20270102 : injoignable réessayé, jamais pris pour « non privé », rien n'est envoyé sans « privé » confirmé
    ("config-restauration-liens", [PY, "-I", TESTS + "/config-restauration-liens-test.py"], 60, True, "nuit"),   # 29/12/2026 : règle « lien hors arbre » du test de restauration (liens d'activation systemd admis si l'unité est dans l'archive ; archives fabriquées, arrêt avant extraction)
    ("compose-config", [PY, "-I", TESTS + "/compose-config-test.py"], 120, True, "nuit"),   # audits-20261227 (I7.5) : docker compose config sur env factices, mem_limit, restart, healthcheck, ports ; aucun conteneur
    ("analyse-statique", [PY, "-I", TESTS + "/tout-lancer.py", "--analyse-statique"], 300, True, "nuit"),   # audits-20261227 (M14) : compilation de chaque .py, bash -n de chaque .sh ; ruff et shellcheck s'ils sont installés
    ("notifs-20261227", [PY, "-I", TESTS + "/notifs-20261227-test.py"], 120, True, "nuit"),   # notifs-20261227 : contrôle de qualité et bilan des traductions de nuit, « Prêt à regarder » (faux Bazarr / Sonarr / ntfy, aucun réseau)
    ("st-rythme", [PY, "-I", TESTS + "/st-rythme-test.py"], 60, True, "nuit"),   # st-rythme-20261228 : 6 puis 20 traductions par nuit selon les contrôles du matin
    ("st-nuit-memoire", [PY, "-I", TESTS + "/st-nuit-memoire-test.py"], 60, True, "nuit"),   # audit-6-7-20261228 (point 6) : seul le passage de nuit écrit derniere_nuit ; un essai --hors-nuit la lit sans la modifier (faux Bazarr, état temporaire)
    ("st-traduire-budget", [PY, "-I", TESTS + "/st-traduire-budget-test.py"], 60, True, "nuit"),   # st-suite-20261228 : heure limite de prise de la traduction (02:30, --jusqua) sous le verrou commun de nuit ; horloge fabriquée, faux Bazarr, état temporaire
    ("st-traduire-debit", [PY, "-I", TESTS + "/st-traduire-debit-test.py"], 60, True, "nuit"),   # st-debit-20261229 : passages de jour de la traduction (plafond borné, box, station, mémoire de la nuit intacte), fichier .en.ass extrait retiré après contrôle, --menage-residus (faux Bazarr, faux Lingarr, disque temporaire)
    ("st-traduire-debrid", [PY, "-I", TESTS + "/st-traduire-debrid-test.py"], 60, True, "nuit"),   # st-traduire-debrid-20261230 : jamais de piste intégrée d'un fichier AllDebrid (Bazarr lirait le fichier entier), ni pour traduire ni au contrôle du bilan
    ("lingarr-relais-nettoyage", [PY, "-I", TESTS + "/lingarr-relais-nettoyage-test.py"], 60, True, "nuit"),   # relais-nettoyage-20261229 : le relais Lingarr -> Ollama retire des répliques traduites les restes de raisonnement (</think>) et les accolades que pysubs2 effacerait, balises ASS gardées, réponse saine à l'octet près, coupure par variable (faux Ollama, relais chargé dans l'essai sur 127.0.0.1)
    ("st-traduire-rapide", [PY, "-I", TESTS + "/st-traduire-rapide-test.py"], 60, True, "nuit"),   # st-rapide-20261229 : bilan du matin, sous-titre remplacé par un fournisseur gardé (marque de traduction ET historique de Bazarr lu), doute gardé et dit, contrôle de langue sur les fichiers gardés, horodatages à 20 ms (faux Bazarr, disque temporaire)
    ("st-traduire-cache", [PY, "-I", TESTS + "/st-traduire-cache-test.py"], 60, True, "nuit"),   # st-cache-20261229 : traduction rejetée oubliée par Lingarr (voie « remove », la demande du titre seule, simulation muette, pannes tolérées), réplique amputée d'un passage entre accolades signalée par le bilan, jamais retirée (faux Lingarr, fausse base, faux Bazarr, disque temporaire)
    ("precedemment", [PY, "-I", TESTS + "/precedemment-test.py"], 120, True, "nuit"),   # precedemment-20261227 (faux modèle, faux relais) ; audit-6-7-20261228 (point 7) : Sonarr muet, HTTP 500 ou réponse inattendue = precedemment.json gardé, code non nul (faux Sonarr local)
    ("st-calage", ["/usr/bin/python3", TESTS + "/st-calage-test.py"], 120, True, "nuit"),   # st-calage-20261228 : calage des sous-titres sur la parole
    ("st-suspects", ["/usr/bin/python3", TESTS + "/st-suspects-test.py"], 120, True, "nuit"),   # srt-suspects-20261228 : sous-titres qui dépassent la vidéo ou tronqués, classés ; seuls cadence et décalage constant corrigés
    ("st-retour-tenu", ["/usr/bin/python3", TESTS + "/st-retour-tenu-test.py"], 120, True, "nuit"),   # contre-lecture-st-20261229 (I1) : un --retour de st-suspects ou de st-calage n'est plus défait au passage suivant (correction, retour, passage : fichier laissé)
    ("unites-entetes", [PY, "-I", TESTS + "/unites-entetes-test.py"], 30, True, "nuit"),   # contre-lecture-st-20261229 (I2) : en-têtes des unités installées le 28/12 (st-suspects, bazarr-arrivees, st-ocr-jour, kodi-coherence) et le 29/12 (pistes-defaut-lot, st-traduire-jour ; minuteries-finitions-20261229), mentions de kit.py et du guide, fichiers du dépôt seulement
    ("st-controle-langue", [PY, "-I", TESTS + "/st-controle-langue-test.py"], 60, True, "nuit"),   # st-qualite-20261228 : mots douteux signalés dans les traductions de nuit
    ("bazarr-profil-vf", [PY, "-I", TESTS + "/bazarr-profil-vf-test.py"], 60, True, "nuit"),   # profil-vf-20261228 : pistes étiquetées français, langue inconnue de Bazarr ; controles-episodes-profils-20261229 : exceptions décidées par le propriétaire (--simuler / --appliquer / --retour contre un faux Bazarr, fichier absent, vide, mal formé), film en profil 3 avec un .fr.srt complet
    ("bazarr-profil-controle", [PY, "-I", TESTS + "/bazarr-profil-controle-test.py"], 60, True, "nuit"),   # controles-episodes-profils-20261229 : profil Bazarr contre la langue réelle des épisodes (lecture seule, faux Bazarr et Sonarr), exceptions listées « décision du propriétaire »
    ("episodes-rattachement", [PY, "-I", TESTS + "/episodes-rattachement-test.py"], 60, True, "nuit"),   # controles-episodes-profils-20261229 : fichier rattaché à un autre épisode que celui de son nom (faux Sonarr)
    ("rattachement-corriger", [PY, "-I", TESTS + "/rattachement-corriger-test.py"], 120, True, "nuit"),   # rattachement-corriger-20261230 : corrections lot par lot (faux Sonarr HTTP local, faux disque, fausse lecture)
    ("st-films", [PY, "-I", TESTS + "/st-films-20261228-test.py"], 60, True, "nuit"),   # st-films-20261228 : file par paliers (séries en cours, films à voir ou récents, reste), 2 films par nuit, bilan des films
    ("ntfy-regroupe", [PY, "-I", TESTS + "/ntfy-regroupe-test.py"], 60, True, "nuit"),   # regroupement des notifications de la page (ntfy factice)
    ("disques-veille", [PY, "-I", TESTS + "/disques-veille-test.py"], 120, True, "nuit"),   # garde « disques présents », alerte unique puis « revenu », quarantaine, messages noyau du 20/12
    ("registre-disques", [PY, "-I", TESTS + "/registre-disques-test.py"], 120, True, "nuit"),   # registre-disques-20261229 : registre unique des disques (faux lsblk/findmnt/fstab, inventaire de la box, copies_connues), racine temporaire
    ("disques-evenements", [PY, "-I", TESTS + "/disques-evenements-test.py"], 120, True, "nuit"),   # disques-evenements-20261230 : disque branché ou retiré (quarantaine, vitrine, indexation ciblée), faux lsblk/findmnt/mount/Arr
    ("disques-vitrine-ro", [PY, "-I", TESTS + "/disques-vitrine-ro-unshare-test.py"], 60, True, "nuit"),   # disques-evenements-20261230 : lecture seule de la vitrine par un point intermédiaire, essais réels sous unshare (root et unshare nécessaires, sinon 0 vérification = rouge)
    ("vitrine-etape2", [PY, "-I", TESTS + "/vitrine-etape2-test.py"], 60, True, "nuit"),   # vitrine-etape2-20270102 : installeur de l'étape 2 (unité de liaison, Samba, recréations, retour) sur faux systemctl/docker, tout sous /tmp
    ("pwa-garde-nuit", [PY, "-I", TESTS + "/pwa-garde-nuit-test.py"], 60, True, "nuit"),   # vague3-20261226 (lot 1) : garde de nuit de la page avec pwa-regressions (faux scripts, aucun navigateur) : une seule notification, mode rapide, retour au vert
    ("controle-sautees", [PY, "-I", TESTS + "/controle-sautees-test.py"], 60, True, "nuit"),   # vague3-20261226 (lot 2) : tâches toujours sautées et essais muets (contrôle de 06:25), verrous des bancs, NTFY_ESSAI=1 des séries
    ("suppressions", [PY, "-I", TESTS + "/suppressions-test.py"], 120, True, "nuit"),   # verrous, corbeille du Trident (purge), doublons : cas limites (disque absent, arrêt au milieu, chemin inattendu)
    ("rouge-bout-en-bout", [PY, "-I", TESTS + "/rouge-bout-en-bout-test.py"], 120, True, "nuit"),   # rouge fabriqué : lanceur -> ntfy (faux, local) -> bilan du matin
    ("erreurs-unites", [PY, "-I", TESTS + "/erreurs-unites-test.py"], 60, True, "nuit"),   # environnement-20261225 : journal des échecs des unités (faux journal)
    ("garde-reparation", [PY, "-I", TESTS + "/garde-reparation-test.py"], 120, True, "nuit"),   # auto-reparation-20261226 : garde-canal, relance bornée, cause de l'essai (faux docker)
    ("menage-systeme", [PY, "-I", TESTS + "/menage-systeme-test.py"], 120, True, "nuit"),   # menage-systeme-20261228 : ménage hebdomadaire du disque système (faux dépôt git, faux /proc, faux docker / journalctl / apt-get, interdits, --retour)
    ("menage-pool", [PY, "-I", TESTS + "/menage-pool-test.py"], 120, True, "nuit"),   # menage-pool-20261228 : ménage du pool (faux pool, fausse corbeille, faux Radarr / Sonarr en fichier ; jamais de suppression, .srt et dossiers privés intouchés, --retour)
    ("trident-identifier", [PY, "-I", TESTS + "/trident-identifier-test.py"], 120, True, "nuit"),   # trident-identifier-20261228 : fichiers du Trident absents de Kodi (faux Trident, faux relevé Kodi, fausse base de fiches ; dossiers privés jamais listés, nfo seulement « sûr » et coché, --retour ; sortie-privee-20261229 : zéro demande sans liste validée, seuls les titres cochés de A-VALIDER.txt partent)
    ("trident-ranger-genres", [PY, "-I", TESTS + "/trident-ranger-genres-test.py"], 120, True, "nuit"),   # trident-ranger-genres-20261229 : rangement des dossiers de genre du Trident (faux Trident, faux rapport, fausse box ; rien sans coche, ni « laisser » ni doublon, cible existante refusée, 02:30-04:45, lecture en cours, --retour ; kodi-scan-cible.py lot)
    ("liens-telephone", [PY, "-I", TESTS + "/liens-telephone-test.py"], 60, True, "nuit"),   # liens-tailscale-20261225 : aucun lien envoyé au téléphone ne garde l'adresse de la maison (faux ntfy local)
    ("doublons-liens", [PY, "-I", TESTS + "/doublons-liens-test.py"], 60, True, "nuit"),   # liens-tailscale-20261225 : doublons-liste.py ignore les liens symboliques (dossier fictif)
    ("adresses-tailscale", [PY, "-I", TESTS + "/adresses-tailscale-test.py"], 60, True, "nuit"),   # liens-tailscale-20261225 : règles du contrôle des adresses servies par Tailscale (doublures) ; le vrai passage est dans controle-nuit.py (06:25)
    ("trailers-echecs", [PY, "-I", TESTS + "/trailers-echecs-test.py"], 60, True, "nuit"),   # environnement-20261225 : bandes-annonces, échecs retenus et correspondance 7 jours (hors ligne)
    ("acces-services", [PY, "-I", TESTS + "/acces-services-test.py"], 180, True, "nuit"),   # acces-services-20261226 : tailnet distant, corps de la porte, trailers entiers, /pret
    ("notifs-politique", [PY, "-I", TESTS + "/notifs-politique-tests.py"], 120, True, "nuit"),   # notifs-20261223 : politique des notifications (table, pannes qui sonnent, essais, doublons, saison regroupée, textes simples, bilan), faux ntfy local
    ("bilan-profils", [PY, "-I", TESTS + "/bilan-profils-tests.py"], 120, True, "nuit"),   # bilan-profils-20261224 : bilan du matin et notifications par profil (à qui revient un titre, bilans de Parent et de Camille, points déjà signalés, sources absentes, sujets, « Ta semaine », journées réelles des 22-24/12 figées), faux ntfy local
    ("durcissement", [PY, "-I", TESTS + "/durcissement-20261224-test.py"], 300, True, "nuit"),   # durcissement-20261224 : drop-in des bacs à sable media-* valides (systemd-analyze verify sur copie), posés = dépôt, protections de base
    ("home-cinema-v1", [PY, "-I", TESTS + "/home-cinema-v1-test.py"], 120, True, "nuit"),   # home-cinema-v1-20261224 : exposition au DTS, Dolby Vision perdu (journal relu), profil de décodage, veille des firmwares (faux GitHub local) ; le nettoyage des pixels (A-16) est dans la série tv-lg
    ("home-cinema-v2", [PY, "-I", TESTS + "/home-cinema-v2-test.py"], 120, True, "nuit"),   # home-cinema-v2-20261224 : interrupteurs de la vague 2 (règle d'or), B-7 endormie allumée sur copie, banc des fichiers, simulateur sans écriture ni recherche
    ("son-animation", [PY, "-I", TESTS + "/son-animation-test.py"], 120, True, "nuit"),   # son-animation-20261224 : file du son des dessins animés, hors ligne (arrivée meilleure / écartée / pause après deux échecs)
    ("versions-reelles", [PY, "-I", TESTS + "/versions-reelles-test.py"], 120, True, "nuit"),   # versions-reelles-20261224 : relevé des versions réelles, hors ligne (lecture seule, budget, groupes IMAX)
    ("audit-expert", [PY, "-I", TESTS + "/audit-expert-test.py"], 120, True, "nuit"),   # audit-expert-integration-20261224 : garde du son, contrôle après arrivée et retour automatique (simulés), piste d'origine
    ("listes-regles", [PY, "-I", PILE + "/scripts/qualite/preuve/controle-listes-regles.py", "--verifier"], 300, False, "nuit"),   # audit-expert-integration-20261224 (constat 6) : une règle v2 active ne change le rang d'aucun film possédé hors de la liste rendue dans plan/ (Radarr GET seulement)
    ("a-choisir", [PY, "-I", TESTS + "/a-choisir-test.py"], 60, True, "nuit"),   # audit-expert-integration-20261224 : décisions de la page (prendre -> ticket aux heures creuses, garder -> plus reproposée, clé inconnue -> ignorée)
    ("chaine-image", [PY, "-I", TESTS + "/chaine-image-test.py"], 60, True, "nuit"),   # chaine-image-20261225 : profil image, « ce que ta chaîne en fait », avertissement FEL, réglages DV lus dans une sauvegarde (archives synthétiques), build relevé
    ("coherence-qualite", [PY, "-I", TESTS + "/coherence-qualite-test.py"], 60, True, "nuit"),   # coherence-20261225 (constats 13, 14) : épisode seul hors saisons au plafond ; sante-animes sous le plafond, séries en sous-titres IA ou en échecs répétés sautées
    ("controle-arrivee", [PY, "-I", TESTS + "/controle-arrivee-test.py"], 60, True, "nuit"),   # coherence-20261225 : contrôle après arrivée (nom contre mesure de toutes les pistes), contrôle des remplacements jamais « ok » sans mesure, sondes sur toutes les pistes vidéo, son de la VO
    ("push", [PY, "-I", TESTS + "/push-test.py"], 180, True, "nuit"),   # push-20261225 : notifications de l'application sur le téléphone, hors ligne (vecteur RFC 8291, signature, file, regroupement, heures calmes, abonnements morts, journal sans contenu personnel, module de la page, service worker)
    ("liens-sous-titres", [PY, "-I", TESTS + "/liens-sous-titres-test.py"], 30, True, "nuit"),   # coherence-20261225 (constat 4) : liens VLC / Infuse avec le .srt français (paramètre sub), relus comme VLC iOS et Infuse les lisent
    ("file-remux-rythme", [PY, "-I", TESTS + "/file-remux-rythme-test.py"], 30, True, "nuit"),   # coherence-20261225 : file des remux à 5 par nuit, 35 sur 7 jours, ses envois seulement, sous le plafond commun et la garde d espace
    ("bazarr-films-vo", [PY, "-I", TESTS + "/bazarr-films-vo-test.py"], 30, True, "nuit"),   # coherence-20261225 : sous-titres français externes des films en VO par Bazarr (choix, ordre, relances, ligne du bilan)
    ("films-rattachement", [PY, "-I", TESTS + "/films-rattachement-test.py"], 60, True, "nuit"),   # films-rattachement-20261230 : film rattaché peut-être à un autre film (titre, année, durée, éditions, même fichier ; faux Radarr)
    ("bazarr-series-vo", [PY, "-I", TESTS + "/bazarr-series-vo-test.py"], 30, True, "nuit"),   # qualite-lot-20261225 : sous-titres français externes des épisodes en VO (30 par jour, recalés écartés, file prioritaire respectée, minuterie hors 17-23 h)
    ("mobile-st-image", [PY, "-I", TESTS + "/mobile-st-image-test.py"], 30, True, "nuit"),   # home-cinema-st-20261226 : sous-titres FR seulement en image (PGS) dits au téléphone
    ("bazarr-synchro-lot", [PY, "-I", TESTS + "/bazarr-synchro-lot-test.py"], 60, True, "nuit"),   # home-cinema-st-20261226 : recalage Bazarr attendu puis mesuré, tentatives notées, « déjà tenté » au rapport
    ("bazarr-prioritaires", [PY, "-I", TESTS + "/bazarr-prioritaires-test.py"], 60, True, "nuit"),   # audits-20261227 (I5.7) : sous-titres FR des épisodes en cours (faux Bazarr, Kodi et Sonarr locaux, horloge simulée), plafond --n
    ("chaine-langues", [PY, "-I", TESTS + "/chaine-langues-20261228-test.py"], 60, True, "nuit"),   # chaine-langues-20261228 : bilan et calage, VF entendue, ST incrustés hors file, série stérile, films « prêts », sous-titres à l'arrivée, couverture
    ("bazarr-prioritaires-relance", [PY, "-I", TESTS + "/bazarr-prioritaires-relance-test.py"], 60, True, "nuit"),   # sous-titres-20261227 : relance espacée après 3 échecs, couverture FR
    ("bazarr-arrivees", [PY, "-I", TESTS + "/bazarr-arrivees-test.py"], 60, True, "nuit"),   # contre-lecture-st-20261229 (I3) : Bazarr muet = code 0, délai de 120 s et budget sous le TimeoutStartSec, « echec-delai » repris une fois, pas de recherche en double avec series-vo et prioritaires (faux Bazarr, horloge simulée)
    ("garder-vf-series", [PY, "-I", TESTS + "/garder-vf-series-test.py"], 30, True, "nuit"),   # qualite-lot-20261225 : autre version d une série prise en gardant la VF À CÔTÉ (dossier voisin, accompagnants, épisodes prouvés seulement, refus si occupé ou autre disque, image 4:3 progressive)
    ("corbeille-jours", [PY, "-I", TESTS + "/corbeille-jours-test.py"], 30, True, "nuit"),   # qualite-lot-20261225 point 3 : durée réelle de la corbeille Radarr/Sonarr lue à un endroit (repli 14), « Revenir » jamais promis après la purge
    ("kodi-nfo", [PY, "-I", TESTS + "/kodi-nfo-test.py"], 60, True, "nuit"),   # kodi-nfo-20261225 : NFO d'épisode des nouveaux fichiers sans fiche (numérotation inconnue de TMDb), rattrapage sans remise en file sans fin (faux Kodi, faux Sonarr)
    ("kodi-biblio-fiabilite", [PY, "-I", TESTS + "/kodi-biblio-fiabilite-test.py"], 60, True, "nuit"),   # reprise-20261227 : rotation .1 reprise, essais bornés, rebuts, verrou et lecture inchangés (faux Kodi en mémoire)
    ("arrivee-disques", [PY, "-I", TESTS + "/arrivee-disques-test.py"], 600, True, "nuit"),   # arrivee-disques : rangement des copies de ses propres disques (bac à sable, faux Radarr/Sonarr/Kodi)
    ("arrivee-identifier", [PY, "-I", TESTS + "/arrivee-identifier-test.py"], 600, True, "nuit"),   # disques-numerises-20261228 : titres des copies de ses propres disques (sûr : nommé ; douteux : question), contrôle du fichier, retour
    ("box-suivi", [PY, "-I", TESTS + "/box-suivi-test.py"], 30, True, "nuit"),   # suivi-20261226 : « Mes demandes » de la box après plus de 2 jours de veille
    ("kodi-ecran-repos", [PY, "-I", TESTS + "/kodi-ecran-repos-test.py"], 60, True, "nuit"),   # fiabilite-20261228 : garde de ReloadSkin (lecture, repos, fenêtres, économiseur Python), tous les appelants, faux Kodi local
    ("lecture-pendant-taches", [PY, "-I", TESTS + "/lecture-pendant-taches-test.py"], 30, True, "nuit"),   # fiabilite-20261228 : un film lancé pendant une tâche qui écrit dans Kodi l'arrête au prochain pas (faux Kodi en mémoire)
    ("chaine-kodi", [PY, "-I", TESTS + "/chaine-kodi-20261228-test.py"], 60, True, "nuit"),   # chaine-kodi-20261228 : rapport de cohérence station / Kodi, adresses d'illustrations, nettoyage (fichiers doubles, journal des retraits), fonds lus une fois, patch du greffon de suggestions (faux Kodi en mémoire, disques d'essai)
    ("kodi-resumes-fr", [PY, "-I", TESTS + "/kodi-resumes-fr-20261228-test.py"], 120, True, "nuit"),   # kodi-resumes-fr-20261228 : résumés d'épisode en français (nfo-resumes-fr.py), faux TMDb, faux Kodi, .nfo temporaires, KODI-VERROU d'essai
    ("skin-suivi", [PY, "-I", TESTS + "/skin-suivi-test.py"], 120, True, "nuit"),   # af3-suivi : suivi du skin (archives refusées, une annonce par version, agent en panne) et pose sur fausse box avec retour
    ("fond-noir", [PY, "-I", TESTS + "/fond-noir-test.py"], 60, True, "nuit"),   # lumiere-20261227 : fond noir pur d'AF3 (réglages et retour, correctif 3.8), fausse pile
    ("mes-disques", [PY, "-I", TESTS + "/mes-disques-test.py"], 120, True, "nuit"),   # moonlight/disques-20261228 : éjection (faux montages, fausses commandes), liste, skin, vrai service usb-bibliotheque dans un fil
    ("temoin-station", [PY, "-I", TESTS + "/temoin-station-test.py"], 60, True, "nuit"),   # temoin-station-20261228 : la box surveille la station (faux serveurs, horloge simulée)
    ("mes-disques-pose", [PY, "-I", TESTS + "/mes-disques-pose-test.py"], 60, True, "nuit"),   # moonlight/disques-20261228 : pose, menu Alimentation, retour, sur une fausse box
    ("disque-neuf", [PY, "-I", TESTS + "/disque-neuf-test.py"], 300, True, "nuit"),   # lumiere-20261227 : question pour un disque USB inconnu (démon réel, faux Kodi local, vrais dossiers), pose et retour
    ("disques-noms", [PY, "-I", TESTS + "/disques-noms-test.py"], 600, True, "nuit"),   # disques-noms-20261230 : nom BOX-NN des disques USB (vrais outils d'étiquette sur des images temporaires, montage simulé), démon réel, disque déjà en place renommé avec sa base (schéma de Kodi 21, titres inventés), retour ; --mutations à la main
    ("copie-box-receveur", [PY, "-I", TESTS + "/copie-box-receveur-test.py"], 180, True, "nuit"),   # copie-box-receveur-20261230 : receveur de la box (« Copier sur la box ») : UUID, 20 Go, FAT32, reprise à l'octet, coupure ou disque retiré à chaque étape, collisions, chemins malveillants, « Supprimer après lecture », pose (dossiers temporaires, faux disques, faux Kodi) ; --mutations à la main
    ("copies-question", [PY, "-I", TESTS + "/copies-question-test.py"], 400, True, "nuit"),   # disques-box-ensemble-20261231 : accord pour recevoir les copies de la station (question, disque vide, racine jamais enregistrée, analyse différée, choix changé, disque du propriétaire intact), démon réel et faux Kodi ; --mutations à la main
    ("disques-seul-sante", [PY, "-I", TESTS + "/disques-seul-sante-test.py"], 60, True, "nuit"),   # disques-seul-sante-20261230 : films présents sur ce seul disque et santé des disques (inventaire v1 inventé, faux Kodi, fausse station sur la boucle locale)
    ("ba-autres-videos", [PY, "-I", TESTS + "/ba-autres-videos-test.py"], 30, True, "nuit"),   # ba-autres-videos-20261227 : réécritures TMDb Helper « autres vidéos » (contrôle, repose par motif, retour), add-on 1.0.7 (hors ligne)
    ("box-icones", [PY, "-I", TESTS + "/box-icones-test.py"], 30, True, "nuit"),   # box-erreurs-20261226 : aucune icône par défaut emballée donnée à Kodi, « Mes demandes » vide non signalée
    ("guid-sans-cle", [PY, "-I", TESTS + "/guid-sans-cle-test.py"], 30, True, "nuit"),   # coherence-20261225 : jamais la clé d un indexeur dans un ticket ni un fichier (adresse reconstruite à la prise)
    ("a-choisir-pertes", [PY, "-I", TESTS + "/a-choisir-pertes-test.py"], 60, True, "nuit"),   # coherence-20261225 : toutes les pertes mesurées sur la carte, confirmation des pertes graves (b6), retours depuis la page
    ("bilan-nuit-ordre", [PY, "-I", TESTS + "/bilan-nuit-ordre-test.py"], 60, True, "nuit"),   # coherence-20261225 : bilan, ce qui a changé des fichiers d abord, regroupements, ligne du plafond, Foyer
    ("garder-les-deux", [PY, "-I", TESTS + "/garder-les-deux-test.py"], 60, True, "nuit"),   # garder-les-deux-20261225 : ancienne version gardée à côté (dossier voisin), principal et Radarr inchangés, retour exact, action des cartes
    ("garder-les-deux-rescan", [PY, "-I", TESTS + "/garder-les-deux-rescan-test.py"], 60, True, "nuit"),   # garder-les-deux-rescan-20261229 : RescanMovie avec « movieId », un film par commande (jamais « movieIds », qui relisait toute la bibliothèque)
    ("etiquettes-nom", [PY, "-I", TESTS + "/etiquettes-nom-test.py"], 60, True, "nuit"),   # reprises-indexeur-20261225 : versions allégées toujours écartées, « French » du titre, FRENCH.SUBS, MUET, doublage VF2 > VFF > VF > VFQ
    ("publier-version", [PY, "-I", TESTS + "/publier-version-test.py"], 60, True, "nuit"),   # 31/12 : étiquette v1.0.0 et Release sur une publication déjà faite ; faux dépôt, fausse API, clés jetables
    ("series-a3", [PY, "-I", TESTS + "/series-a3-test.py"], 60, True, "nuit"),   # series-nouveautes-20261225 : séparation Blu-ray / WEB des profils Sonarr (préparée, non appliquée), cas réel de deux épisodes
    ("equipes", [PY, "-I", TESTS + "/equipes-test.py"], 60, True, "nuit"),   # lexique-equipes-20261225 : pastille d'équipe (affichage seulement), nom d'origine et équipe à l'import
    ("series-regles", [PY, "-I", TESTS + "/series-regles-test.py"], 60, True, "nuit"),   # series-nouveautes-20261225 : A8 (trois phrases), A4 / A7 (pack ou épisodes), A1 / A2 (relevé par saison)
    ("maquettes-donnees", [PY, "-I", TESTS + "/maquettes-donnees-test.py"], 60, True, "nuit"),   # C2 / C3, liste complète des versions, filtres, dates des demandes
    ("erreurs-optimisation", [PY, "-I", TESTS + "/erreurs-optimisation-test.py"], 60, True, "nuit"),   # erreurs-optimisation-20261225 : clé hors du journal de Sonarr, prise d'une version (3 essais, sortie du bon titre)
    ("plafond-part", [PY, "-I", TESTS + "/plafond-part-test.py"], 60, True, "nuit"),   # erreurs-optimisation-20261225 (option A) : part garantie de la montée automatique dans le plafond de nuit
    ("corbeille-voies", [PY, "-I", TESTS + "/corbeille-voies-test.py"], 60, True, "nuit"),   # erreurs-optimisation-20261225 : jamais de corbeille avant l'import contrôlé du remplaçant
    ("ranger-absolu", [PY, "-I", TESTS + "/ranger-absolu-test.py"], 60, True, "nuit"),   # naruto-absolu-20261225 : rangement par numéro absolu (règle des animés, pertes, corbeille)
    ("rangement-normalise", [PY, "-I", TESTS + "/rangement-normalise-test.py"], 60, True, "nuit"),   # rangement-normalise-20261229 : contrôleur du rangement (propose, ne déplace rien) : noms NTFS, éditions, parties, absolus, spéciaux, box tolérée, plage horaire
    ("dcp", [PY, "-I", TESTS + "/dcp-test.py"], 600, True, "nuit"),   # dcp-20270102 : DCP reconnus (détection, nom DCI, intégrité SHA-1, refus chiffré/incomplet/corrompu), version de lecture HEVC 10 bits BT.709 + FLAC + chapitres, rangement DCP/ et retour, .mxf jamais comptés (dossier temporaire, ffmpeg local)
    ("image-origine", [PY, "-I", TESTS + "/image-origine-test.py"], 60, True, "nuit"),   # image-origine-20261225 : format d'image d'origine des animés avant la résolution, allégées prouvées par le débit
    ("recaler-sous-titres", [PY, "-I", TESTS + "/recaler-sous-titres-test.py"], 120, True, "nuit"),   # recalage-parties-20261225 : sous-titres recalés partie par partie, refus si un écart dépasse 0,3 s
    ("chantiers-fond", [PY, "-I", TESTS + "/chantiers-fond-test.py"], 120, True, "nuit"),   # chantiers-fond-20261225 : définition mesurée des films, sous-titres externes et langues entendues au relevé des séries, file Bazarr des épisodes
    ("tickets-forme", [PY, "-I", TESTS + "/tickets-forme-test.py"], 60, True, "nuit"),   # tickets-maj-20261225 : forme des tickets d amélioration lus par la page (un « maj » en texte l a fait répondre 500)
    ("ameliorer-echecs", [PY, "-I", TESTS + "/ameliorer-echecs-test.py"], 60, True, "nuit"),   # vague1-20261226 : erreurs passagères de Radarr/Sonarr (nouvel essai borné), « rien de mieux prêt », --simuler sans écriture, verrou relâché par --anime
    ("sorties-monde", [PY, "-I", TESTS + "/sorties-monde-test.py"], 60, True, "nuit"),   # sorties-monde-20261224 : dates mondiales, veille des nouveautés (flux simulés : CAM écarté, film suivi + cache -> une recherche, sans hash -> rien), ligne du bilan
    ("sorties-dates", [PY, "-I", TESTS + "/sorties-dates-test.py"], 60, True, "nuit"),   # ia-autour-20261225 (dates) : dates en nombre, règle mesurée salle -> vidéo et estimation unique avec fourchette, confiance par source, reports, « vient d'être annoncé », cadence de la seconde source (hors ligne)
    ("priorite-bientot", [PY, "-I", TESTS + "/priorite-bientot-test.py"], 60, True, "nuit"),   # intelligence-20261224 (suite 1) : ordre « regardé bientôt » dans les files de qualité (0 inversion de classe, même nombre examiné ; absent / périmé / coupé = ordre d avant)
    ("sous-titres-ia", [PY, "-I", TESTS + "/sous-titres-ia-test.py"], 120, True, "nuit"),   # sous-titres-ia-20261224 : non-écrasement, manifeste, retour exact, mise en forme, filtres, génériques fabriqués (aucun modèle, aucune vidéo)
    ("sante-fichiers", [PY, "-I", TESTS + "/sante-fichiers-test.py"], 60, True, "nuit"),   # sante-fichiers-20261224 : règles du contrôle « Santé des fichiers » (niveaux à traiter / information, replis de langue, version longue, bonus courts, « ... » dans un titre, profils Bazarr vides, recontrôle des sous-titres) sur des sorties ffprobe fabriquées
    ("kit-suite", [PY, "-I", PILE + "/installation/serveur/tests/test-kit-suite.py"], 120, True, "nuit"),   # kit-suite-20261224 : kit d'installation (profils du foyer aux noms génériques, sujets ntfy par profil, fiche de la chaîne home cinéma, chaque unité media-* posée par le kit ou rangée « propre à la station »)
    ("arte", [PY, "-I", TESTS + "/arte-test.py"], 120, True, "nuit"),   # arte-20261224 : documentaires ARTE (catalogue figé, thèmes, propositions par profil, choix VF / VOSTF, demandes de la page, faux téléchargeur avec coupure et reprise, remux mkvmerge réel, gardes, mode automatique coupé)
    # socle-20261224 (constat 10) : séries écrites cette semaine mais jamais lancées la nuit (page : profils, récap ; kit : celles qui tournent hors ligne
    # sans sudo, sans le vrai script de publication, sans PowerShell ni téléchargement ; écartées : lancer-tests.sh de la box, test-etiquettes.sh,
    # test-publication-etiquette.sh, installer-windows.Tests.ps1)
    ("pwa-profils", [PY, "-I", TESTS + "/pwa-profils-20261224-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : profils du foyer (migration, registre, TV, séances, vus par profil)
    ("pwa-recap", [PY, "-I", TESTS + "/pwa-recap-20261224-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : récap (bandes-annonces locales, plages, profil de spectateur)
    ("pwa-regarder", [PY, "-I", TESTS + "/pwa-regarder-20261224-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : essais hors ligne (dossiers temporaires)
    ("pwa-arte", [PY, "-I", TESTS + "/pwa-arte-20261224-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : essais hors ligne (dossiers temporaires)
    ("pwa-box-absente", [PY, "-I", TESTS + "/pwa-box-absente-20261224-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : essais hors ligne (dossiers temporaires)
    ("fiches-cache", [PY, "-I", TESTS + "/fiches-cache-test.py"], 180, True, "nuit"),   # perf-chaine-20261228 : fiche servie du disque, relue et préparée en arrière-plan ; box muette sans attente
    ("enfants-age", [PY, "-I", TESTS + "/enfants-age-test.py"], 60, True, "nuit"),   # lot-page-3 : âge d'un film absent demandé à Radarr ; sans réponse, refusé aux Enfants
    ("pwa-dispo-reelles", [PY, "-I", TESTS + "/pwa-dispo-reelles-20261224-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : essais hors ligne (dossiers temporaires)
    ("pwa-journal-erreurs", [PY, "-I", TESTS + "/pwa-journal-erreurs-20261224-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : essais hors ligne (dossiers temporaires)
    ("pwa-une", [PY, "-I", TESTS + "/pwa-une-20261224-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : essais hors ligne (dossiers temporaires)
    ("pwa-monde", [PY, "-I", TESTS + "/pwa-monde-20261224-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : essais hors ligne (dossiers temporaires)
    ("pwa-retour", [PY, "-I", TESTS + "/pwa-retour-20261224-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : essais hors ligne (dossiers temporaires)
    ("pwa-son", [PY, "-I", TESTS + "/pwa-son-20261224-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : une seule source pour le son (dossier temporaire)
    ("pwa-lot1", [PY, "-I", TESTS + "/pwa-lot1-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 lot 1 : échec dit en clair, une source des semaines, vocabulaire, saison (dossier temporaire)
    ("pwa-intel", [PY, "-I", TESTS + "/pwa-intel-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 lot 2 : intelligence de la station sur la page (dossier temporaire)
    ("pwa-mouvement", [PY, "-I", TESTS + "/pwa-mouvement-20261225-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 lot 3 : garde-fous du mouvement (lecture des fichiers)
    ("pwa-poids", [PY, "-I", TESTS + "/pwa-poids-20261225-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 lot 4 : second paquet chargé après l'ouverture (lecture des fichiers)
    ("pwa-lot5", [PY, "-I", TESTS + "/pwa-lot5-20261225-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 lot 5 : façon de regarder, guide, voyage (lecture des fichiers)
    ("pwa-lotc", [PY, "-I", TESTS + "/pwa-lotc-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 lot C : jamais de nom de fichier à l'écran (routes de l'accueil en lecture), revue design
    ("pwa-lotd", [PY, "-I", TESTS + "/pwa-lotd-20261225-tests.py"], 180, True, "nuit"),   # pwa-suite-20261224 lot D : aucune clé en clair (fichiers et réponses), « Tu perds », retour
    ("pwa-lote", [PY, "-I", TESTS + "/pwa-lote-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 lot E : deux versions gardées (hors ligne)
    ("pwa-loti", [PY, "-I", TESTS + "/pwa-loti-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 lot I : lexique, doublage, fiabilité (hors ligne)
    ("pwa-lotf", [PY, "-I", TESTS + "/pwa-lotf-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 lot F : jamais de version allégée, « French » du titre (hors ligne)
    ("pwa-lotii", [PY, "-I", TESTS + "/pwa-lotii-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 lot II : Versions et qualité (maquette), équipe, sigles (hors ligne)
    ("pwa-lotg", [PY, "-I", TESTS + "/pwa-lotg-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 lot G : défauts de l'audit erreurs-optimisation (hors ligne)
    ("pwa-lota", [PY, "-I", TESTS + "/pwa-lota-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 lot A : fiche d'une série, qualité par saison ; essais sans recherche (hors ligne)
    ("pwa-vague3-reperes", [PY, "-I", TESTS + "/pwa-vague3-reperes-tests.py"], 120, True, "nuit"),   # vague 3, lot 4 (26/12) : hors ligne
    ("pwa-vague3-finitions", [PY, "-I", TESTS + "/pwa-vague3-finitions-tests.py"], 120, True, "nuit"),   # vague 3, lot 12 (26/12) : hors ligne
    ("pwa-image-origine", [PY, "-I", TESTS + "/pwa-image-origine-tests.py"], 120, True, "nuit"),   # vague 3, lot 3 (26/12) : hors ligne
    ("pwa-lotv", [PY, "-I", TESTS + "/pwa-lotv-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 lot V : écarts de « Versions et qualité », aucun nom d'outil à l'écran
    ("pwa-nav5", [PY, "-I", TESTS + "/pwa-nav5-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : barre du bas à cinq entrées, Médiathèque, lecture tolérante des routes (hors ligne)
    ("pwa-sorties", [PY, "-I", TESTS + "/pwa-sorties-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : Sorties (agenda, mois, nouveau chez toi, agenda .ics) (hors ligne)
    ("pwa-mots", [PY, "-I", TESTS + "/pwa-mots-20261226-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : erreurs et mots (codes de cause, aucun nom d'outil, restes du lot V, correctifs prêts) (hors ligne)
    ("pwa-images", [PY, "-I", TESTS + "/pwa-images-20261226-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : images locales servies par la page (/w/img, traversée de chemin, lecture tolérante) (hors ligne)
    ("pwa-accueil", [PY, "-I", TESTS + "/pwa-accueil-20261226-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : rayons de l'accueil, Médiathèque sur l'index, profil Enfants, fichiers abîmés (hors ligne)
    # audits-20261227 (I7.12) : essais existants jamais inscrits au lanceur (passage hors ligne vert le 27/12 avant inscription)
    ("pwa-enfants", [PY, "-I", TESTS + "/pwa-enfants-20261226-tests.py"], 120, True, "nuit"),   # vague 3 lot 13 : profil Enfants (profil d'ouverture, rien de technique, aucun code ni mot de passe)
    ("pwa-depart", [PY, "-I", TESTS + "/pwa-depart-20261226-tests.py"], 120, True, "nuit"),   # vague 3 lot 16 : « Note dix titres que tu connais » (fonction pure, route des goûts, node)
    ("pwa-gardes-bilan", [PY, "-I", TESTS + "/pwa-gardes-bilan-20261226-tests.py"], 120, True, "nuit"),   # vague 3 lot 14 : Bilan sans cartes vides, Gardés en grille (node, lecture du code)
    ("pwa-profils-notifs", [PY, "-I", TESTS + "/pwa-profils-notifs-20261226-tests.py"], 120, True, "nuit"),   # vague 3 lot 13 constat 4 : qui reçoit quoi (second adulte, Enfants), dossier temporaire
    ("pwa-garde-donnees", [PY, "-I", TESTS + "/pwa-garde-donnees-20261226-tests.py"], 120, True, "nuit"),   # lot A : garde « fichier de données modifié pendant l'essai » de pwa-qualite
    ("pwa-idees-sagas", [PY, "-I", TESTS + "/pwa-idees-sagas-20261226-tests.py"], 60, True, "nuit"),   # idees-20261226 : « Sagas à compléter » en français (faux portail, faux Radarr)
    ("pwa-idees-suivi", [PY, "-I", TESTS + "/pwa-idees-suivi-20261226-tests.py"], 60, True, "nuit"),   # idees-20261226 : suivre une demande (renvois « Plus › Demandes », rang du rappel)
    ("pwa-design-fiches", [PY, "-I", TESTS + "/pwa-design-fiches-20261230-tests.py"], 60, True, "nuit"),   # 30/12 : fiches film et série (Verre seul) : portée, cibles, contraste, rien de caché, places réservées ; hors ligne
    ("pwa-epure", [PY, "-I", TESTS + "/pwa-epure-20261229-tests.py"], 60, True, "nuit"),   # écrans épurés (29/12) : feuille seule bornée à Verre, rien de supprimé, états à action gardés en vue (lecture des sources, aucun réseau)
    ("pwa-assistant-action", [PY, "-I", TESTS + "/pwa-assistant-action-20261226-tests.py"], 300, True, "nuit"),   # pwa-suite-20261224 : l'action vient des règles, jamais du modèle (modèle simulé, hors ligne)
    ("pwa-liens", [PY, "-I", TESTS + "/pwa-liens-20261226-tests.py"], 60, True, "nuit"),   # liens-20261226 : liens vers un autre port justes depuis les 5 adresses de la page (maison, Tailscale) (node, hors ligne)
    ("pwa-notifications", [PY, "-I", TESTS + "/pwa-notifications-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Notifications) : centre, gestes « lu », « Cette nuit », lien des notifications (hors ligne, aucun envoi)
    ("pwa-gouts", [PY, "-I", TESTS + "/pwa-gouts-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Goûts) : « Pas pour moi », goûts passés à la recherche (hors ligne)
    ("pwa-recherche", [PY, "-I", TESTS + "/pwa-recherche-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Recherche) : titre avant personne, « Dans la même saga » (hors ligne)
    ("pwa-dejavu", [PY, "-I", TESTS + "/pwa-dejavu-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Déjà vu) : « Déjà vu » en lot sur une saga (hors ligne)
    ("pwa-coherence", [PY, "-I", TESTS + "/pwa-coherence-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Cohérence) : même « vu » partout, Bilan par profil, filtre Enfants (hors ligne)
    ("pwa-enfants-regle", [PY, "-I", TESTS + "/pwa-enfants-regle-20261228-tests.py"], 60, True, "nuit"),   # parcours-20261227 : profil Enfants, jamais un titre que sa fiche refuse
    ("profils-enfants", [PY, "-I", TESTS + "/profils-enfants-20261229-tests.py"], 120, True, "nuit"),   # revue-code 29/12 (constats 1, 2, 3, 11, 12, 14, 18, 19) : séparation des profils et profil Enfants côté serveur (médiathèque, vitrine, calendrier, caches, profil de la TV, titre en lecture, préférences push, Content-Length négatif), hors ligne
    ("sous-titres-ranger", [PY, "-I", TESTS + "/sous-titres-ranger-test.py"], 60, True, "nuit"),   # renommage des sous-titres externes (hors ligne)
    ("sous-titres-controle", [PY, "-I", TESTS + "/sous-titres-controle-test.py"], 60, True, "nuit"),   # relevé des sous-titres externes mauvais ou mal nommés (hors ligne, lecture seule)
    ("st-ocr-pgs", [PY, "-I", TESTS + "/st-ocr-pgs-test.py"], 300, True, "nuit"),   # pgs-ocr-20261227 : OCR local des PGS français -> SRT hors bibliothèque (faux PGS, MKV d'essai, faux Sonarr, fausse box)
    ("st-ocr-echecs", [PY, "-I", TESTS + "/st-ocr-echecs-test.py"], 300, True, "nuit"),   # st-suite-20261228 : mémoire des échecs de l'OCR (reculs 1, 3, 7 jours, abandon au 4e, signalé) ; faux Sonarr, fausse box, faux mkvextract, horloge fournie
    ("pistes-defaut", [PY, "-I", TESTS + "/pistes-defaut-test.py"], 120, True, "nuit"),   # st-suite-20261228 : rapport des pistes par défaut contraires aux préférences (lecture seule) ; faux Radarr / Sonarr, faux ffprobe, cache, périmètre
    ("pistes-defaut-corriger", [PY, "-I", TESTS + "/pistes-defaut-corriger-test.py"], 180, True, "nuit"),   # pistes-defaut-corriger-20261228 : drapeaux default / forced des .mkv par mkvpropedit (petits .mkv fabriqués par mkvmerge, faux Radarr / Sonarr, fausse box, faux mkvpropedit pour les pannes, journal et --retour)
    ("pistes-defaut-lot", [PY, "-I", TESTS + "/pistes-defaut-lot-test.py"], 180, True, "nuit"),   # pistes-nuit-20261229 : lot de nuit des pistes par défaut (unité, bac à sable comparé aux chemins écrits, cache rafraîchi, lot borné, résumé du matin ; petits .mkv fabriqués)
    ("minuteries-installer", [PY, "-I", TESTS + "/minuteries-installer-test.py"], 60, True, "nuit"),   # minuteries-finitions-20261229 : installeur des minuteries media-pistes-defaut-lot et media-st-traduire-jour (--simuler, --appliquer, --retour) ; faux /etc, faux systemctl et faux systemd-analyze dans un dossier temporaire, rien de réel touché
    ("relais-installeur", [PY, "-I", TESTS + "/media-lingarr-relais-installer-test.py"], 120, True, "nuit"),   # relais-installeur-20261229 : installeur de la copie installée du relais de traduction (--simuler, --appliquer, --retour, reports code 75, retour automatique) ; faux systemctl, faux relais sur 127.0.0.1, dossier temporaire
    ("pwa-sante2", [PY, "-I", TESTS + "/pwa-sante2-20261226-tests.py"], 90, True, "nuit"),   # Santé : chiffres justes et détail (hors ligne)
    ("pwa-disques", [PY, "-I", TESTS + "/pwa-disques-20261226-tests.py"], 600, True, "nuit"),   # « Mes disques » (hors ligne)
    ("pwa-tele", [PY, "-I", TESTS + "/pwa-tele-20261226-tests.py"], 120, True, "nuit"),   # séries de la télé sans TMDb (hors ligne)
    ("pwa-ensemble", [PY, "-I", TESTS + "/pwa-ensemble-20261226-tests.py"], 90, True, "nuit"),   # « À voir ensemble » (hors ligne)
    ("pwa-rien-au-repos", [PY, "-I", TESTS + "/pwa-rien-au-repos-20261229-tests.py"], 120, True, "nuit"),   # rien-au-repos-20261229 : page masquée ou sans geste = aucune requête, écriture ni réveil (télécommande, Salon, TV, Mes disques, heures Enfants, Choisir ensemble, bande-annonce ; node, fausse page, horloge simulée)
    ("pwa-idees-ergonomie", [PY, "-I", TESTS + "/pwa-idees-ergonomie-20261229-tests.py"], 60, True, "nuit"),   # page, 02/01/2027 : idées I2 (Verre), I3, I5, I6, I7 et grand écran ; I1, I4, I8 absents
    ("pwa-garder-present", [PY, "-I", TESTS + "/pwa-garder-present-20270102-tests.py"], 60, True, "nuit"),   # 02/01/2027 : « Garder » revient après une lecture ratée ou un redessin de la fiche
    ("pwa-options-reprise", [PY, "-I", TESTS + "/pwa-options-reprise-20270102-tests.py"], 60, True, "nuit"),   # 02/01/2027 : les options de la fiche reviennent après une lecture ratée de /w/options
    ("pwa-versions-chez-toi", [PY, "-I", TESTS + "/pwa-versions-chez-toi-20261226-tests.py"], 90, True, "nuit"),   # « Tes versions », fichiers déjà présents (hors ligne)
    ("pwa-verif", [PY, "-I", TESTS + "/pwa-verif-20261226-tests.py"], 90, True, "nuit"),   # règle « Reprendre » commune, filtre Enfants (hors ligne)
    ("pwa-defauts", [PY, "-I", TESTS + "/pwa-defauts-20261226-tests.py"], 90, True, "nuit"),   # défauts de la revue du 25/12 (hors ligne)
    ("pwa-soir", [PY, "-I", TESTS + "/pwa-soir-20261226-tests.py"], 90, True, "nuit"),   # « Ce soir », même réalisateur, Collections par lots (hors ligne)
    ("pwa-demandes", [PY, "-I", TESTS + "/pwa-demandes-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Cohérence) : même « vu » partout, Bilan par profil, filtre Enfants (hors ligne)
    ("pwa-episode-sante", [PY, "-I", TESTS + "/pwa-episode-sante-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Cohérence) : même « vu » partout, Bilan par profil, filtre Enfants (hors ligne)
    ("pwa-msg-couche", [PY, "-I", TESTS + "/pwa-msg-couche-20261229-tests.py"], 60, True, "nuit"),   # 29/12 : le message de résultat au-dessus de la fiche et des feuilles (node, DOM simulé, hors ligne)
    ("verre-liquide", [PY, "-I", TESTS + "/verre-liquide-20261229-tests.py"], 60, True, "nuit"),   # 29/12 : style Verre borné (ni Classique ni Enfants), flou sur les seuls éléments fixes, replis, contrastes AA calculés (hors ligne)
    ("pwa-appuis-muets", [PY, "-I", TESTS + "/pwa-appuis-muets-20261229-tests.py"], 60, True, "nuit"),   # 29/12 : un appui qui ne peut pas aboutir le dit (fragments réels de la page, node, hors ligne)
    ("pwa-tv-allumer-lire", [PY, "-I", TESTS + "/pwa-tv-allumer-lire-20261229-tests.py"], 60, True, "nuit"),   # 29/12 : « Allumer la TV et lire » lance vraiment la lecture (fragments réels de tvlg.js et tv.js, node, feuille/réseau/horloge simulés)
    ("kit-box-hors-ligne", [PY, "-I", PILE + "/installation/box/tests/tests-hors-ligne.py"], 120, True, "nuit"),   # kit box : EDID, questionnaire, configuration générée
    ("kit-dossiers-compose", [PY, "-I", PILE + "/installation/serveur/tests/test-dossiers-compose.py"], 60, True, "nuit"),   # 02/01/2027 : tout dossier obligatoire de compose.yaml est créé à l'installation
    ("kit-diagnostic", ["/bin/bash", PILE + "/installation/serveur/tests/test-diagnostic.sh"], 120, True, "nuit"),   # kit serveur : aucun secret dans le diagnostic
    ("kit-images", [PY, "-I", PILE + "/installation/serveur/tests/test-images.py"], 120, True, "nuit"),   # kit serveur : téléchargement des images (doublures)
    ("kit-pret", [PY, "-I", PILE + "/installation/serveur/tests/test-pret.py"], 120, True, "nuit"),   # kit serveur : « prêt à recevoir un film » (doublures)
    ("kit-substitutions", [PY, "-I", PILE + "/installation/serveur/tests/test-substitutions.py"], 120, True, "nuit"),   # kit serveur : remplacements d'adresses
    ("kit-nuc-pret", [PY, "-I", PILE + "/installation/serveur/tests/test-nuc-pret.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : contrôle de la nouvelle machine avant migration
    ("garder-propositions-unite", [PY, "-I", TESTS + "/garder-propositions-unite-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : unité et minuterie 07:40
    ("foyer", [PY, "-I", TESTS + "/foyer-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : permissions, invités, âge des séries
    ("empreinte", [PY, "-I", TESTS + "/empreinte-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : empreintes des fichiers
    ("note-fichier", [PY, "-I", TESTS + "/note-fichier-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : note de qualité d'un fichier
    ("provenance", [PY, "-I", TESTS + "/provenance-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : source, équipe et date d'arrivée
    ("seance-preparer", [PY, "-I", TESTS + "/seance-preparer-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : préparation, enchaînement et bandes-annonces
    ("versions-possedees", [PY, "-I", TESTS + "/versions-possedees-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : comparaison des fichiers possédés
    ("controle-sante-v102", [PY, "-I", TESTS + "/controle-sante-v102-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : incidents, note de santé, dérive
    ("assistant-plus", [PY, "-I", TESTS + "/assistant-plus-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : pourquoi, diagnostic, rapport (sans modèle)
    ("assistant-releve-unite", [PY, "-I", TESTS + "/assistant-releve-unite-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : unité et minuterie du relevé expurgé
    ("v102-page-qualite", [PY, "-I", TESTS + "/v102-page-qualite-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : branchement de la page, faux services
    ("v102-page-sante-seance", [PY, "-I", TESTS + "/v102-page-sante-seance-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : branchement de la page, faux services
    ("v102-page-foyer-assistant", [PY, "-I", TESTS + "/v102-page-foyer-assistant-test.py"], 180, True, "nuit"),   # v1.0.2 (02/01/2027) : branchement de la page, faux services
    ("pistes-titre", [PY, "-I", TESTS + "/pistes-titre-test.py"], 120, True, "nuit"),   # v1.0.2 (02/01/2027) : langue et sous-titres retenus par titre (serveur, faux lecteur, Enfants, fichier abîmé, écritures simultanées, accroches sur copie)
    ("pwa-photo-profil", [PY, "-I", TESTS + "/pwa-photo-profil-20270102-tests.py"], 90, True, "nuit"),   # 02/01/2027 : photo de profil (vrai JPEG exigé, métadonnées retirées, droits, cadrage, repli sur l'initiale)
    ("pistes-titre-js", [PY, "-I", TESTS + "/pistes-titre-js-test.py"], 60, True, "nuit"),   # v1.0.2 (02/01/2027) : la ligne et la feuille « Langue et sous-titres » (node, faux DOM, faux réseau)
    ("v102-page-invites", [PY, "-I", TESTS + "/v102-page-invites-test.py"], 300, True, "nuit"),   # v1.0.2 (02/01/2027) : un invité ne modifie rien (vrai do_POST, faux services)
    ("versions-lib-nan", [PY, "-I", TESTS + "/versions-lib-nan-test.py"], 60, True, "nuit"),   # v1.0.2 : mesure infinie ou illisible = non mesurée
    ("noms-dossiers", [PY, "-I", TESTS + "/noms-dossiers-test.py"], 60, True, "nuit"),   # v1.0.2 (02/01/2027) : aucun dossier de scripts/ au nom d'un module de la page
    ("bilan-sante", [PY, "-I", TESTS + "/bilan-sante-tests.py"], 60, True, "nuit"),   # bilan-sante-20261227 : bilan de santé de la pile (juges sur faits fabriqués, anti-répétition ntfy, page échappée, serveur en lecture seule, --retour)
    ("debrid-releve", ["/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "MEDIA_STACK_RACINE=" + PILE, PY, "-I", TESTS + "/debrid-releve-test.py"], 60, True, "nuit"),   # releve-debrid-20261228 : relevé des lectures AllDebrid (environnement vidé, faux /proc, fausse API rc, aucun docker ni montage)
    ("alertes-veille", ["/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "MEDIA_STACK_RACINE=" + PILE, PY, "-I", TESTS + "/alertes-veille-test.py"], 120, True, "nuit"),   # alertes-veille-20261228 : veille de purge, boucles de remplacement, grosses lectures AllDebrid (faux Radarr/Sonarr en GET, fausse corbeille, faux relevé, faux ntfy)
    ("durees-taches", ["/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "MEDIA_STACK_RACINE=" + PILE, PY, "-I", TESTS + "/durees-taches-test.py"], 60, True, "nuit"),   # durees-taches-20261228 : durées réelles des tâches media-* (environnement vidé, faux systemctl, exécutions fabriquées, aucun vrai systemd)
    ("chemins-conteneur-hote", [PY, "-I", TESTS + "/chemins-conteneur-hote-20261229-test.py"], 60, True, "nuit"),   # chemins-conteneur-hote-20261229 : chemins de conteneur traduits d'après compose.yaml, lien /data/library absent
    ("fiches-montage-absent", [PY, "-I", TESTS + "/fiches-montage-absent-20261230-test.py"], 60, True, "nuit"),   # fiches-montage-absent-20261230 : disque attendu absent (liaison de vitrine vide) = fiche Kodi gardée
    ("kodi-partage-disques", [PY, "-I", TESTS + "/kodi-partage-disques-20261230-test.py"], 60, True, "nuit"),   # kodi-partage-disques-20261230 : disques de la vitrine (smb://…/disques/) connus de kodi-biblio-file et kodi-nettoyage-cible ; sans vitrine, rien ne change
    ("kodi-scans-demandes", [PY, "-I", TESTS + "/kodi-scans-demandes-test.py"], 180, True, "nuit"),   # kodi-scans-demandes-20261230 : demandes de scan Kodi ciblé (faux Kodi, faux montages, protections cassées une à une)
    ("socle", [PY, "-I", TESTS + "/socle-20261224-test.py"], 120, True, "nuit"),   # socle-20261224 : liens de compatibilité, Trident et liens de dossiers, seuils d'espace, messages du bilan
    ("socle-suite", [PY, "-I", TESTS + "/socle-suite-20261224-test.py"], 120, True, "nuit"),   # socle-suite-20261224 : plafond commun des remplacements par nuit, garde d'espace des remplacements
    ("intelligence", [PY, "-I", TESTS + "/intelligence-test.py"], 120, True, "nuit"),   # intelligence-20261224 : superviseur, journal des décisions, anticipation, goûts et habitudes, recherche locale (fausse pile, sans réseau)
    ("fiches-completes", [PY, "-I", TESTS + "/fiches-completes-20261228-test.py"], 120, True, "nuit"),   # fiches-completes-20261228 : champs vides remplis par la station, repli anglais jamais gardé, mesure de complétude, titres d'épisode des .nfo (faux dossiers)
    ("fonctions", [PY, "-I", TESTS + "/fonctions-test.py"], 120, True, "nuit"),   # fonctions-20261225 : sagas, calendrier des sorties, reprises, ce soir, prêt, santé, fiches (fausse pile, sans réseau)
    ("fel", [PY, "-I", TESTS + "/fel-20261230-test.py"], 60, True, "nuit"),   # moonlight-fel-univers-20261230 (lot E) : vrai FEL en information seulement (catalogue fabriqué, réseau interdit) : digest repris de Moonlight, une lecture par jour la nuit, ancienne liste gardée, fiche, calendrier, saga, alerte Parent seul sans version, rien pour Enfants
    ("univers-paquets", [PY, "-I", TESTS + "/univers-paquets-20261230-test.py"], 60, True, "nuit"),   # moonlight-fel-univers-20261230 (lot F) : univers étendus films et séries (paquets fabriqués, réseau interdit) : slim repris de Moonlight, une lecture par semaine la nuit, 3 titres pour un univers nouveau, extension sans doublon des 9 univers et des sagas, saisons, deux ordres, Enfants, Collections
    ("donnees-claires", [PY, "-I", TESTS + "/donnees-claires-test.py"], 120, True, "nuit"),   # coherence-20261225 : titres, genres et sagas en français, année non collée, épisodes déjà là, trois parts de définition, marque « enfants » commune (fausse pile)
    ("notifications-claires", [PY, "-I", TESTS + "/notifications-claires-test.py"], 120, True, "nuit"),   # coherence-20261225 : alertes en phrases entières et mots simples, technique pour Parent, alerte close quand c'est rétabli (fausse base, aucun envoi)
    ("vus-unique", [PY, "-I", TESTS + "/vus-unique-test.py"], 120, True, "nuit"),   # coherence-20261225 : une seule fonction « vus » : union sans doublon, marquage de série, durée minimale, notes, séries sans TMDb (fausse pile)
    ("marquage-sans-temps", [PY, "-I", TESTS + "/marquage-sans-temps-test.py"], 120, True, "nuit"),   # coherence-20261225 : un marquage « vu » ne compte jamais comme du temps regardé (faux Kodi, fausse base)
    ("notifs-point-commun", [PY, "-I", TESTS + "/notifs-point-commun-test.py"], 120, True, "nuit"),   # ia-autour-20261225 : aucun envoi ntfy ne contourne lib_commun (recherche statique) ; sujets sans téléphone sans réveil ntfy.sh
    ("correctif-sorties-calme", [PY, "-I", TESTS + "/correctif-sorties-calme-test.py"], 120, True, "nuit"),   # ia-autour-20261225 : correctif prêt de la page (sorties.py, heures calmes), sur une copie
    ("assistant-mesures", [PY, "-I", TESTS + "/assistant-mesures-test.py"], 120, True, "nuit"),   # ia-autour-20261225 : compteur de l'assistant (relais et page), sans texte, journal borné (hors ligne)
    ("criteres-banc", [PY, "-I", TESTS + "/criteres-banc-test.py"], 120, True, "nuit"),   # ia-autour-20261225 : recherche par phrase sans modèle, banc de 60 phrases (avant / après) et résultats sur le vrai catalogue (lecture seule)
    ("criteres-banc-independant", [PY, "-I", TESTS + "/criteres-banc-independant-test.py"], 60, True, "nuit"),   # ia-autour-20261225 : banc INDÉPENDANT de 80 phrases tapées au téléphone, dont 20 gardées de côté (jamais utilisées pour corriger)
    ("criteres-banc-2", [PY, "-I", TESTS + "/criteres-banc-2-test.py"], 60, True, "nuit"),   # ia-autour-20261225 amélioration 9 : studio, tri, exclusions, noir et blanc, genres composés ; 40 phrases dont 20 gardées de côté ; filtre et goûts
    ("criteres-banc-3", [PY, "-I", TESTS + "/criteres-banc-3-test.py"], 60, True, "nuit"),   # ia-autour-20261225 : sujets libres dans la recherche par phrase (mots-clés locaux ; 15 phrases de travail, 15 gardées de côté)
    ("pertinence-recherche", [PY, "-I", TESTS + "/pertinence-recherche-test.py"], 120, True, "nuit"),   # pertinence-20261228 : 96 demandes jugées comme la page les sert, extrait versionné, seuils qui signalent une baisse
    ("pertinence-accueil", [PY, "-I", TESTS + "/pertinence-accueil-test.py"], 60, True, "nuit"),   # pertinence-20261228 : « Pour toi » et « Ce soir » sur une médiathèque inventée (suites, sagas, variété, raisons à deux, renouvellement)
    ("gouts-profil", [PY, "-I", TESTS + "/gouts-profil-test.py"], 60, True, "nuit"),   # ia-autour-20261225 amélioration 10 : goûts corrigeables (gestes de la page, le plus récent gagne, rien effacé), effet sur la recherche par phrase et la saison suivante, unité .path
    ("journal-dites", [PY, "-I", TESTS + "/journal-dites-test.py"], 60, True, "nuit"),   # ia-autour-20261225 amélioration 11 : décisions dites par leur source (fonction commune), raison non précisée comptée, résumé court de 80 caractères, correctifs prêts des sources encore applicables
    ("journal-sources", [PY, "-I", TESTS + "/journal-sources-test.py"], 60, True, "nuit"),   # ia-autour-20261225 : langue, son, séries, remux, audit et sous-titres d'épisodes disent leur décision (doublures, dossier d'essai ; vrais journaux jamais touchés)
    ("correctif-assistant-criteres", [PY, "-I", TESTS + "/correctif-assistant-criteres-test.py"], 120, True, "nuit"),   # ia-autour-20261225 : correctif prêt de la page (assistant.py + criteres.py), sur une copie
    ("correctif-barre-recherche", [PY, "-I", TESTS + "/correctif-barre-recherche-test.py"], 120, True, "nuit"),   # ia-autour-20261225 : correctif prêt de la page (barre de recherche), sur une copie, base en ligne en doublure
    ("notifications-centre", [PY, "-I", TESTS + "/notifications-centre-test.py"], 120, True, "nuit"),   # ia-autour-20261225 : centre de notifications (journal par profil, lu, préférences, regroupement, simulation de l'envoi), données fabriquées
    ("pas-pret-soir", [PY, "-I", TESTS + "/pas-pret-soir-test.py"], 60, True, "nuit"),   # soir-dimanche-tmdb-20261228 : « Pas prêt pour ce soir » sonne le soir même pendant l'essai (une fois, avant 22:00, jamais Enfants), autres types inchangés
    ("saison-suivante", [PY, "-I", TESTS + "/saison-suivante-test.py"], 60, True, "nuit"),   # ia-autour-20261225 : saison suivante (simulation) : suivi, 80 %, diffusion, plafonds, animé épisode par épisode, Enfants exclus
    ("saison-suivante-action", [PY, "-I", TESTS + "/saison-suivante-action-test.py"], 60, True, "nuit"),   # ia-autour-20261225 : action réelle de la saison suivante et annulation (doublures), plafond commun, source du journal, automatisme INACTIF
    ("journal-nuit", [PY, "-I", TESTS + "/journal-nuit-test.py"], 60, True, "nuit"),   # ia-autour-20261225 : journal par nuit des décisions (pourquoi, mesures à part, résumé sans nom d'outil, 30 nuits), élément « nuit » du centre, compteur lisible du plafond
    ("audit-fichiers", [PY, "-I", TESTS + "/audit-fichiers-test.py"], 60, True, "nuit"),   # reprise-20261227 (bibliotheque-reconciliation) : audit en lecture seule des fichiers de la bibliothèque, arbre et faux Radarr/Sonarr
    ("integrite-pool", [PY, "-I", TESTS + "/integrite-pool-test.py"], 60, True, "nuit"),   # reprise-20261227 (bibliotheque-reconciliation) : santé des fichiers sur le pool WD hors Radarr/Sonarr, entrées coupées comptées
    ("doublons-auto", [PY, "-I", TESTS + "/doublons-auto-test.py"], 60, True, "nuit"),   # reprise-20261227 : doublons-auto (dossiers gardés exprès, garder mon choix, corbeille seule) et integrite doublons(), faux disque
    ("controle-nuit", [PY, "-I", TESTS + "/controle-nuit-test.py"], 60, True, "nuit"),   # audits-20261227 : contrôle de 06:25 (secrets dans tous les journaux, mémoire des conteneurs, corbeilles, non urgents)
    ("images-diun", [PY, "-I", TESTS + "/images-diun-test.py"], 60, True, "nuit"),   # audits-20261227 : images épinglées et préparation Diun
    ("trident-propagation", [PY, "-I", TESTS + "/trident-propagation-test.py"], 60, True, "nuit"),   # audits-20261227 : propagation du montage Trident (root et unshare nécessaires, sinon 0 vérification = rouge)
    ("publication-numeros-serie", [PY, "-I", TESTS + "/publication-numeros-serie-test.py"], 60, True, "nuit"),   # audits-20261227 : copie publique, numéros de série des disques retirés, manifeste explicite, nom du compte du propriétaire absent des fichiers publiés hors exemptions nommées (hors ligne)
    ("suite-verrou", [PY, "-I", TESTS + "/suite-verrou-test.py"], 120, True, "nuit"),   # outillage-20261227 : une seule suite complète à la fois sur la machine (verrou machine, attente bornée, priorité basse)
    ("chaine-nuit", ["/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "MEDIA_STACK_RACINE=" + PILE, PY, "-I", TESTS + "/chaine-nuit-test.py"], 120, True, "nuit"),   # chaine-nuit-perf-20261228 : ligne « Chaîne complète » (tâches de nuit sautées ou pas lancées), boucles de redémarrage (faux systemctl, faux docker)
    ("poser-sur-main", [PY, "-I", TESTS + "/poser-sur-main-test.py"], 120, True, "nuit"),   # outillage-20261227 : pose sur main sans écraser le travail en cours, manifeste complété, DEMANDES-VERROU (dépôt temporaire)
    ("essai-lourd", [PY, "-I", TESTS + "/essai-lourd-test.py"], 60, True, "nuit"),   # outillage-20261228 : essais lourds (navigateurs, bancs) sous le verrou machine des suites, priorité basse
    ("trident-fusion", ["/usr/bin/env", "TMPDIR={travail}", PY, "-I", TESTS + "/trident-fusion-test.py"], 300, True, "nuit"),   # trident-fusion-20261228 : fusion d'un film du Trident avec la MULTi arrivée (petits mkv fabriqués par « docker run -v », décalage connu, faux Radarr, refus, retour)
    ("trident-fusion-demandes", [PY, "-I", TESTS + "/trident-fusion-demandes-test.py"], 120, True, "nuit"),   # trident-fusion-demandes-20261229 : demandes « Fusionner » de la page exécutées une à une (faux dossier, faux trident-fusion : fait, refus, report 02:30-04:45, box en lecture, retour, mal formée, deux à la fois)
    ("maj-images", [PY, "-I", TESTS + "/maj-images-test.py"], 400, True, "nuit"),   # maj-images-20261229 : mises à jour des images Docker (faux docker, faux registre, fausses API, dépôt temporaire) : succès, retour, base migrée, coupures, reports, accords (≈ 45 s)
    ("debrid-ajout-manuel", [PY, "-I", TESTS + "/debrid-ajout-manuel-test.py"], 60, True, "nuit"),   # debrid-ajout-episodes-20270102 : fichier ajouté à la main sur AllDebrid rattaché au film ou à l'épisode en attente (faux Radarr / Sonarr)
    ("debrid-ranger", [PY, "-I", TESTS + "/debrid-ranger-test.py"], 60, True, "nuit"),   # bouton-ranger-20270102 : « Ranger quand même », partie station (faux Radarr)
    ("pwa-ranger-force", [PY, "-I", TESTS + "/pwa-ranger-force-tests.py"], 120, True, "nuit"),   # bouton-ranger-20270102 : « Ranger quand même », partie page (copie du serveur, réseau privé, faux Radarr)
    ("debrid-ajout-complet", [PY, "-I", TESTS + "/debrid-ajout-complet-test.py"], 60, True, "nuit"),   # debrid-indexation-complete-20270102 : films et séries absents ajoutés sans recherche (faux Radarr / Sonarr)
    ("debrid-choix-versions", [PY, "-I", TESTS + "/debrid-choix-versions-test.py"], 60, True, "nuit"),   # debrid-choix-versions-20270102 : meilleure version choisie (copie, 4:3, qualité, IMAX / longue, son, taille), choix de la page pris en compte (faux Radarr)
    ("choix-alldebrid", [PY, "-I", TESTS + "/choix-alldebrid-test.py"], 60, True, "nuit"),   # debrid-choix-versions-20270102 : « Versions sur AllDebrid » : lecture, garde invité / enfant / CSRF / essai, choix écrit et relu par l'outil   # debrid-indexation-complete-20270102 : films et séries absents de Radarr / Sonarr ajoutés sans recherche (lookup sûr), relevé par élément, plafonds 5 / 10, fenêtre de nuit (faux Radarr / Sonarr)
    ("import-noms-debrid", [PY, "-I", TESTS + "/import-noms-debrid-test.py"], 60, True, "nuit"),   # trident-fusion-20261228 : imports bloqués par un nom illisible, fusion seulement PROPOSÉE pour le Trident (faux Radarr / Sonarr, fausse simulation)
    ("chaine-lib", [PY, "-I", TESTS + "/chaine-lib-test.py"], 60, True, "nuit"),   # contre-lecture-20261229 (I6, essai du 28/12 jamais inscrit) : chaine_lib.py, étapes de la file, raisons en français, client en lecture seule, pagination (faux Radarr / Sonarr en mémoire)
    ("delais-chaine", [PY, "-I", TESTS + "/delais-chaine-test.py"], 60, True, "nuit"),   # contre-lecture-20261229 (I6) : délais demande -> prise -> arrivée -> sous-titres -> box, historique Bazarr page par page (faux historiques, faux Bazarr, journal Kodi temporaire)
    ("demandes-en-route", [PY, "-I", TESTS + "/demandes-en-route-test.py"], 60, True, "nuit"),   # contre-lecture-20261229 (I6) : demandes en route et bloquées, raisons dites (faux Radarr / Sonarr en mémoire, GET seulement)
    ("copie-source", [PY, "-I", TESTS + "/copie-source-test.py"], 120, True, "nuit"),   # copie-source-box-20261229 : source d'une copie vers un disque de la box (faux Radarr / Sonarr / WebDAV) : origine Trident, pool, lien ; AllDebrid refusé ; lien mort ; place (marge D4) ; plage 02:30-04:45 ; manifeste ; source-existe ; registre à deux accords
    ("hors-cache-base", [PY, "-I", TESTS + "/hors-cache-base-test.py"], 60, True, "nuit"),   # contre-lecture-20261229 (I6) : hors-cache.py, base Prowlarr verrouillée un instant : la garde du quota ne saute plus (base sqlite d'essai, rien d'écrit)
    ("garder-propositions", [PY, "-I", TESTS + "/garder-propositions-test.py"], 60, True, "nuit"),   # garder-intelligent-20261229 : proposeur « Garder sur la station » (budget, seuil, Trident jamais rendu, lien mort, seule copie, hors registre, double version, GET seulement ; fausses sources, titres inventés)
    ("arr-donnees-justes", [PY, "-I", TESTS + "/arr-donnees-justes-test.py"], 60, True, "nuit"),   # suivi-fichiers-20261229 : qualités Radarr corrigées d'après la résolution réelle et liste des VF seules (script du 19/12 mis sous git) : arguments, fonctions pures, simulation / application / retour sur un faux Radarr en mémoire
    ("calibration-son", [PY, "-I", TESTS + "/calibration-son-test.py"], 120, True, "nuit"),   # calibration-son-20261231 : calibration.js (RMS, consignes au cran, synchro) sous node sur signaux en mémoire, gardes de calibration.py (faux Kodi), fabriquer-signaux.py --simuler (dossier temporaire, docker jamais lancé)
    ("rapatriement-banc", [PY, "-I", TESTS + "/rapatriement/banc.py", "{travail}"], 3600, False, "semaine"),   # environnement-20261225 : 528 s sur 655 ; dimanche, ou dès que rapatrier.py, le banc ou l'unité changent (SEMAINE)
    ("telecommande+modele", [PY, "-I", TESTS + "/telecommande-tests.py"], 1200, True, "hebdo"),
    ("assistant-notes+modele", [PY, "-I", TESTS + "/assistant-notes-tests.py"], 1200, True, "hebdo"),
]

# Écartées (jamais lancées par ce script), d'après la lecture de leur code.
ECARTEES = [
    ("scripts/assistant-tests.py", "touche la vraie pile + modèle local", "interroge la vraie PWA 8480 avec les identifiants de secrets/demandes.env ; --repli arrête le relais media-assistant"),
    ("scripts/v2-kodi-tests.py", "touche la box", "JSON-RPC Files.GetDirectory vers 10.0.0.20:8080"),
    ("scripts/kodi-test-langues.py", "touche la box", "lit la box (JSON-RPC, SSH) ; --lancer ouvre une lecture sur la TV"),
    ("scripts/secours-essai.py", "touche la box", "essai réel du mode secours sur la box (lecture AllDebrid)"),
    ("scripts/test-cloisonnement.sh", "touche la vraie pile", "docker exec dans les vrais conteneurs, sondes TCP vers la station, réseau pro et Internet"),
    ("scripts/box-restauration-test.py", "touche la vraie pile", "lit les vraies sauvegardes de la box (déjà lancé par media-box-restauration.timer)"),
    ("scripts/config-restauration-test.py", "touche la vraie pile", "lit les vraies sauvegardes des configurations (déjà lancé par media-config-restauration.timer)"),
    ("scripts/retrait-sde/tests-disques.sh", "touche la vraie pile", "tests SMART / badblocks des disques (destructif pour sde)"),
    ("scripts/archives/2026-12-22-audit/divers/trailers-test.py", "archivé", "hors service depuis l'audit du 22/12"),
]

# audits-20261227 (I7.1) : catégorie de chaque série, pour compter la couverture (§11 de l'audit). Une série non citée ici est « unitaire »
# (fonctions pures, lecture du code, dossiers temporaires). Affichée par --simuler et au rapport (table et compte par catégorie).
# bilan-juste-20261229 : « données-réelles » = série qui lit la VRAIE médiathèque (GET seulement, réseau de l'unité) : son rouge vient des
# données du jour (un film possédé, une liste pas encore rendue), pas d'une régression du code. Le bilan du matin (scripts/bilan-matin.py,
# CATEGORIE_DONNEES : même nom) le dit à part, sans point « tests en rouge ». Avant : listes-regles était comptée « unitaire » par défaut.
CATEGORIES = ("unitaire", "faux-services", "contrat", "adaptateur", "persistance", "panne", "restauration", "sécurité", "données-réelles")
_CATEGORIE = {
    "données-réelles": "listes-regles",
    "faux-services": "pistes-defaut st-traduire-budget st-traduire-debit st-traduire-debrid st-traduire-rapide st-traduire-cache lingarr-relais-nettoyage box-absence kodi-verrous vus pwa-routes telecommande tv-lg tvlg-pwa assistant-notes repli-series remplacements-langue "
                     "ecoute-langues versions pwa-vlc bilan-matin optimisation garder-trident ntfy-regroupe garde-reparation menage-systeme kodi-biblio-fiabilite kodi-scans-demandes "
                     "arrivee-disques arrivee-identifier bazarr-films-vo films-rattachement bazarr-series-vo bazarr-synchro-lot bazarr-prioritaires bazarr-arrivees marquage-sans-temps fonctions kit-images chaine-langues "
                     "kit-pret audit-fichiers integrite-pool sonarr-memoire ecran-noir-afbc pwa-assistant-action pwa-idees-sagas rapatriement-banc "
                     "trident-fusion trident-fusion-demandes import-noms-debrid chaine-lib delais-chaine demandes-en-route attente-unite-en-cours copie-source garder-propositions kit-nuc-pret controle-sante-v102 trident-ranger-genres maj-images disques-evenements "
                     "telecommande+modele assistant-notes+modele",
    "contrat": "push tickets-forme notifs-politique notifs-point-commun compose-config analyse-statique",
    "adaptateur": "tmdbh-fr kodi-nfo pwa-liens kit-substitutions kit-box-hors-ligne liens-sous-titres mobile-st-image pistes-langue-corriger pistes-defaut-corriger pistes-defaut-lot dv-cm minuteries-installer relais-installeur "
                  "chaine-image dcp",
    "persistance": "notes gouts-profil journal-dites journal-sources journal-nuit notifications-centre corbeille-jours pwa-profils pwa-garde-donnees "
                   "erreurs-unites assistant-mesures trailers-echecs box-suivi",
    "panne": "st-ocr-echecs copie-box-receveur copies-question disques-veille rouge-bout-en-bout controle-sautees pwa-garde-nuit pwa-box-absente acces-services pwa-flux suppressions box-icones "
             "pwa-journal-erreurs chaine-nuit hors-cache-base",
    "restauration": "pieces-attendues sauvegardes sauvegarde-retention sauvegarde-depot-prive",
    "sécurité": "durcissement liens-telephone adresses-tailscale guid-sans-cle pwa-lotd kit-diagnostic pwa-images pwa-enfants kodi-faux-hote",
}
_CATEGORIE = {nom: cat for cat, noms in _CATEGORIE.items() for nom in noms.split()}


def categorie(nom):
    return _CATEGORIE.get(nom, "unitaire")


def compte_categories(noms):
    """-> « unitaire 120, faux-services 35, ... » dans l'ordre de CATEGORIES ; les catégories sans série sont dites « 0 » (trou de couverture)."""
    n = {c: 0 for c in CATEGORIES}
    for x in noms:
        n[categorie(x)] += 1
    return ", ".join("%s %d" % (c, n[c]) for c in CATEGORIES)


def maintenant_fr(t=None):
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(t or time.time()))


# environnement-20261225 : séries « semaine » (longues) : le dimanche, ou si un des fichiers surveillés a changé depuis leur dernier passage vert
# (repère ETAT/semaine-<nom>, posé après un passage vert), ou si ce repère a plus de 7 jours.
SEMAINE = {"rapatriement-banc": [PILE + "/scripts/rapatrier.py", PILE + "/scripts/media-rapatriement.service", PILE + "/scripts/media-rapatriement.path",
                                 TESTS + "/rapatriement"]}


def semaine_due(nom, maintenant=None):
    t = time.localtime(maintenant or time.time())
    try:
        vu = os.path.getmtime(os.path.join(ETAT, "semaine-" + nom))
    except OSError:
        return True
    if t.tm_wday == 6 or (maintenant or time.time()) - vu > 7 * 86400:
        return True
    for chemin in SEMAINE.get(nom, []):
        for racine, _, fichiers in (os.walk(chemin) if os.path.isdir(chemin) else [(os.path.dirname(chemin), [], [os.path.basename(chemin)])]):
            for f in fichiers:
                try:
                    if os.path.getmtime(os.path.join(racine, f)) > vu:
                        return True
                except OSError:
                    continue
    return False


def selection(hebdo):
    return [s for s in SERIES if s[0] not in SAUTER and (s[4] == "nuit" or (hebdo and s[4] == "hebdo") or (s[4] == "semaine" and semaine_due(s[0])))]


def simuler(hebdo):
    if PILE != "/srv/media-stack":         # essais-racine-20261227 : lignes absentes la nuit
        print("Racine essayée (MEDIA_STACK_RACINE) : " + PILE)
    if SAUTER:
        print("Sautées (TESTS_NUIT_SAUTER) : " + ", ".join(sorted(SAUTER)))
    print("Séries retenues (%s) :" % ("nuit + hebdomadaire" if hebdo else "nuit"))
    for nom, cmd, delai, prive, mode in selection(hebdo):
        print("  %-24s %-14s délai %5d s  %-22s %s" % (nom, categorie(nom), delai, "réseau privé" if prive else "réseau de l'unité",
                                                       " ".join(os.path.relpath(c, PILE) if c.startswith(PILE) else c for c in cmd)))
    print("Par catégorie : " + compte_categories(s[0] for s in selection(hebdo)))
    if not hebdo:
        print("Mode hebdomadaire (--hebdo, non programmé) : " + ", ".join(s[0] for s in SERIES if s[4] == "hebdo") + " (appellent le modèle local)")
    print("Écartées :")
    for f, cat, pourquoi in ECARTEES:
        print("  %-58s %-36s %s" % (f, cat, pourquoi))
    print("Rapport : %s/%s.md ; état : %s/dernier.json" % (RAPPORTS, time.strftime("%Y-%m-%d"), ETAT))
    return 0


def secrets_reels():
    """Valeurs des secrets réels (pour les masquer dans le rapport) ; jamais affichées."""
    vals = set()
    d = PILE + "/secrets"
    try:
        noms = os.listdir(d)
    except OSError:
        return vals
    for n in noms:
        p = os.path.join(d, n)
        try:
            if not os.path.isfile(p) or os.path.getsize(p) > 200000:
                continue
            for l in open(p, encoding="utf-8", errors="replace"):
                l = l.strip()
                v = l.split("=", 1)[1].strip().strip("'\"") if "=" in l and not l.startswith("#") else (l if "=" not in l and not l.startswith("#") else "")
                if len(v) >= 6:
                    vals.add(v)
        except OSError:
            pass
    return vals


def masquer(texte, vals):
    for v in sorted(vals, key=len, reverse=True):
        texte = texte.replace(v, "***")
    return texte


# socle-20261224 (constat 10) : nombre de vérifications réellement faites, lu dans la sortie de chaque série (formats existants, sans toucher
# aux séries). Le premier motif trouvé gagne ; aucun motif = « ? » (série à faire compter). Série au code 0 mais 0 vérification = ROUGE.
_N = r"(?<![\d/.:])(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)"     # « 1 444 » (espace fine ou insécable) ou « 1444 » ; jamais la fin d'une date (22/12/2026)
COMPTES = [
    (r"R[ée]sultat\s*:\s*" + _N + r"\s+r[ée]ussis?,\s+" + _N + r"\s+en\s+[ée]chec", (1, 2)),   # « Résultat : 29 réussis, 0 en échec »
    (_N + r"\s+vertes?,\s+" + _N + r"\s+rouges?", (1, 2)),                      # « 35 vertes, 0 rouges »
    (r"BILAN\s*:\s*\d+\s*/\s*(\d+)\s+contr[ôo]les", (1,)),          # banc du rapatriement
    (_N + r"\s+v[ée]rifications?\b", (1,)),                                    # « => 57 vérifications, 0 échec(s) »
    (_N + r"\s+ok,\s+" + _N + r"\s+[ée]chec", (1, 2)),                         # « profils : 67 ok, 0 échec(s) »
    (r"\bRan\s+" + _N + r"\s+tests?\b", (1,)),                                  # unittest
    (_N + r"\s+passed\b", (1,)),                                              # pytest
    (r"\d+\s*/\s*(\d+)\s+(?:OK|r[ée]ussi|vert)", (1,)),
    (_N + r"\s+(?:contr[ôo]les|tests|essais|cas)\b(?!\s+list)", (1,)),    # audits-20261227 : « (21 contrôles listés) » d'un sous-essai n'est pas le total
]
LIGNE_OK = re.compile(r"^\s*(?:\[OK\]|OK\b|✓|ok\s|PASS\b)")


def compter(texte):
    """-> nombre de vérifications (int) ou None si la sortie ne le dit pas. Le DERNIER total écrit est retenu (résumé final)."""
    for motif, groupes in COMPTES:
        tout = list(re.finditer(motif, texte, re.I))
        if tout:
            return sum(int(re.sub(r"\D", "", tout[-1].group(g))) for g in groupes)
    n = sum(1 for l in texte.splitlines() if LIGNE_OK.match(l))
    return n or None


def lancer_serie(nom, cmd, delai, prive, env):
    travail = os.path.join(TRAVAIL, "%s-%s" % (nom, time.strftime("%Y%m%d-%H%M%S")))
    if any("TMPDIR={travail}" in c for c in cmd):     # audits-20261227 : dossier temporaire visible du démon Docker (pas le /tmp privé de l'unité)
        os.makedirs(travail, mode=0o755, exist_ok=True)
    cmd = [c.replace("{travail}", travail) for c in cmd]
    if prive:
        cmd = ["/usr/bin/unshare", "--net", "--", "/bin/sh", "-c", '/usr/sbin/ip link set lo up && exec "$@"', "sh"] + cmd
    t0 = time.time()
    nav = None
    if utilise_navigateur(cmd) and not os.environ.get("TESTS_NAVIGATEUR_TENU"):   # verrou-deux-places-20270102 : jamais deux navigateurs
        nav = prendre_navigateur()
        if nav is None:
            texte = "ÉCHEC verrou des navigateurs toujours pris après %d s : série non lancée\n" % NAV_ATTENTE
            return {"nom": nom, "ok": False, "code": CODE_SAUTE, "depasse": False, "delai": delai, "duree": round(time.time() - t0, 1),
                    "sortie": texte, "verifications": 1, "zero": False}
        env = dict(env or os.environ, TESTS_NAVIGATEUR_TENU="1")
    try:
        return _lancer_serie_suite(nom, cmd, delai, env, travail, t0)
    finally:
        if nav is not None:
            nav.close()


def _lancer_serie_suite(nom, cmd, delai, env, travail, t0):
    sortie = tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")
    p = subprocess.Popen(cmd, cwd="/", stdout=sortie, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    depasse = False
    try:
        code = p.wait(timeout=delai)
    except subprocess.TimeoutExpired:
        depasse = True
        # SIGINT d'abord : les « finally » des séries (démontages, unités transitoires) ont le temps de s'exécuter ; puis SIGKILL du groupe
        for sig, attente in ((signal.SIGINT, 60), (signal.SIGKILL, 10)):
            try:
                os.killpg(p.pid, sig)
            except ProcessLookupError:
                break
            try:
                p.wait(timeout=attente)
                break
            except subprocess.TimeoutExpired:
                continue
        code = p.returncode if p.returncode is not None else -9
    duree = time.time() - t0
    sortie.seek(0)
    texte = sortie.read()
    sortie.close()
    # dossier de travail : supprimé s'il ne porte plus aucun montage
    if os.path.isdir(travail):
        montages = [l.split()[4] for l in open("/proc/self/mountinfo") if l.split()[4].startswith(travail)]
        if not montages:
            shutil.rmtree(travail, ignore_errors=True)
    ok = code == 0 and not depasse
    n = compter(texte)
    zero = ok and n == 0                  # socle-20261224 : « vert » sans aucune vérification = rouge
    return {"nom": nom, "ok": ok and not zero, "code": code, "depasse": depasse, "delai": delai, "duree": round(duree, 1), "sortie": texte,
            "verifications": n, "zero": zero}


def ecrire_atomique(chemin, texte, mode=0o644):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(chemin), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(tmp, mode)
    os.replace(tmp, chemin)


def rapport(res, debut, hebdo, vals):
    jour = time.strftime("%Y-%m-%d", time.localtime(debut))
    chemin = os.path.join(RAPPORTS, jour + ".md")
    rouges = [r for r in res if not r["ok"]]
    l = ["## Passage du %s (%s)" % (maintenant_fr(debut), "nuit + hebdomadaire" if hebdo else "nuit"), "",
         "%d séries, %d vertes, %d rouges ; durée totale %d s." % (len(res), len(res) - len(rouges), len(rouges), round(time.time() - debut)), "",
         "Séries par catégorie : %s." % compte_categories(r["nom"] for r in res), "",       # audits-20261227 (I7.1)
         "| Série | Catégorie | Résultat | Durée | Vérifications |", "|---|---|---|---|---|"]
    for r in res:
        etat = "verte" if r["ok"] else ("**ROUGE** (aucune vérification faite)" if r.get("zero") else "**ROUGE** (délai de %d s dépassé)" % r["delai"] if r["depasse"] else "**ROUGE** (code %s)" % r["code"])
        l.append("| %s | %s | %s | %.0f s | %s |" % (r["nom"], categorie(r["nom"]), etat, r["duree"], "?" if r.get("verifications") is None else r["verifications"]))
    l += ["", "Vérifications : %d au total (« ? » : la série n'écrit pas son nombre de vérifications)." % sum(r.get("verifications") or 0 for r in res)]
    for r in rouges:
        lignes = masquer(r["sortie"], vals).splitlines()
        echecs = [x for x in lignes if re.search(r"ÉCHEC|ECHEC|\[KO\]|FAIL|ERROR|Error|Traceback|KO\b", x)][:40]
        l += ["", "### %s : rouge" % r["nom"], "", "Lignes en échec :", "", "```"] + (echecs or ["(aucune ligne d'échec repérée : voir la fin de la sortie)"]) + ["```", "",
              "Fin de la sortie (80 dernières lignes) :", "", "```"] + lignes[-80:] + ["```"]
    texte = "\n".join(l) + "\n\n"
    ancien = ""
    try:
        ancien = open(chemin, encoding="utf-8").read()
    except OSError:
        ancien = "# Tests de la nuit du %s\n\nProduit par `scripts/tests/tout-lancer.py` (unité `media-tests-nuit`). Plus récent en haut.\n\n" % time.strftime("%d/%m/%Y", time.localtime(debut))
    tete, _, reste = ancien.partition("## Passage")
    ecrire_atomique(chemin, tete + texte + ("## Passage" + reste if reste else ""), 0o644)
    return chemin


def travail_sur(chemin, mini=6e9):
    """socle-20261224 (constat 8) : dossier de travail en mémoire (/run, tmpfs) seulement s'il y reste `mini` octets libres ; sinon le
    dossier d'état sur disque (comme avant). Le banc du rapatriement monte au plus environ 1,4 Go ; /run plein gênerait tout le système."""
    if not chemin.startswith("/run/"):
        return chemin
    try:
        st = os.statvfs(os.path.dirname(chemin.rstrip("/")) if os.path.isdir(os.path.dirname(chemin.rstrip("/"))) else "/run")
        if st.f_bavail * st.f_frsize >= mini:
            return chemin
    except OSError:
        pass
    print("dossier de travail : moins de %d Go libres dans /run, repli sur %s" % (mini / 1e9, ETAT + "/travail"))
    return ETAT + "/travail"


# outillage-20261227 : UNE seule suite complète à la fois sur la machine, quel que soit son état (nuit, arbre de travail, essai isolé).
# Le 27/12 vers 14:40, deux suites lancées en même temps (plus d'autres essais) ont poussé la charge à 22 : dockerd a décroché et
# media-demandes a redémarré en boucle pendant un quart d'heure. Le verrou ETAT/.verrou ne protégeait qu'un même dossier d'état.
# Une suite qui trouve le verrou pris attend (TESTS_SUITE_ATTENTE secondes, 30 min par défaut : la nuit attend la fin d'un essai
# manuel), puis abandonne en disant qui le tient, avec le code 75 (chaine-nuit-perf-20261228 ; 2 avant) : c'est un passage SAUTÉ, pas un
# échec, le même code que flock quand le verrou commun de nuit n'est pas obtenu (SuccessExitStatus=75 de media-tests-nuit.service).
# Le 28/12 à 12:36 le code 2 a mis l'unité en échec (« non corrigé » au bilan, notification OnFailure) alors que rien n'était cassé :
# un essai lourd tenait le verrou depuis 12:05. Le fichier est dans l'état de l'unité de nuit (StateDirectory,
# accessible en écriture sous ProtectSystem=strict) ; TESTS_SUITE_VERROU ne sert qu'aux essais de ce verrou.
SUITE_VERROU = os.environ.get("TESTS_SUITE_VERROU", "/var/lib/media-tests-nuit/.suite-machine")
SUITE_ATTENTE = float(os.environ.get("TESTS_SUITE_ATTENTE", "1800"))
SUITE_PAS = float(os.environ.get("TESTS_SUITE_PAS", "15"))
CODE_SAUTE = 75   # passage sauté (une autre suite tient le verrou) : succès pour systemd, comme le code -E 75 de flock
# verrou-deux-places-20270102 (demande du propriétaire, 02/01) : une suite et UN navigateur peuvent tourner ensemble, jamais deux navigateurs.
# Le verrou des navigateurs (.navigateur, à côté de celui des suites) est pris par essai-lourd.sh et, ici, le temps de chaque série qui
# lance Playwright ; une suite ne démarre à côté d'un essai lourd que sous la charge maximale (moyenne 1 min < SUITE_CHARGE_MAX).
NAV_VERROU = os.environ.get("TESTS_NAVIGATEUR_VERROU", os.path.join(os.path.dirname(SUITE_VERROU), ".navigateur"))
NAV_ATTENTE = float(os.environ.get("TESTS_NAVIGATEUR_ATTENTE", "1800"))
SUITE_CHARGE_MAX = float(os.environ.get("SUITE_CHARGE_MAX", os.environ.get("ESSAI_CHARGE_MAX", "12")))
_NAVIGATEUR = {}


def utilise_navigateur(cmd):
    """-> vrai si la série lance Playwright (son script .py le cite). Lu une fois par script."""
    for c in cmd:
        if c.endswith(".py") and os.path.isfile(c):
            if c not in _NAVIGATEUR:
                try:
                    t = open(c, encoding="utf-8", errors="replace").read()
                except OSError:
                    t = ""
                _NAVIGATEUR[c] = "playwright" in t
            if _NAVIGATEUR[c]:
                return True
    return False


def verrou_tenu(chemin):
    """-> vrai si quelqu'un tient ce verrou flock (sans le prendre durablement)."""
    try:
        f = open(chemin, "a+")
    except OSError:
        return False
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(f, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    finally:
        f.close()


def charge():
    try:
        return float(open("/proc/loadavg").read().split()[0])
    except (OSError, ValueError, IndexError):
        return 0.0


def prendre_navigateur(attente=None):
    """-> fichier du verrou des navigateurs, tenu (à fermer après la série), ou None après l'attente bornée."""
    attente = NAV_ATTENTE if attente is None else attente
    os.makedirs(os.path.dirname(NAV_VERROU), mode=0o755, exist_ok=True)
    f = open(NAV_VERROU, "a+")
    fin = time.monotonic() + attente
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() >= fin:
                f.close()
                return None
            time.sleep(min(5.0, max(0.2, fin - time.monotonic())))
    try:
        with open(NAV_VERROU + ".qui.tmp", "w", encoding="utf-8") as q:
            q.write("pid %d, série d'une suite (racine %s), depuis %s\n" % (os.getpid(), PILE, time.strftime("%H:%M")))
        os.replace(NAV_VERROU + ".qui.tmp", NAV_VERROU + ".qui")
    except OSError:
        pass
    return f


def prendre_verrou_machine():
    """-> fichier verrouillé (à garder ouvert jusqu'à la fin), ou None si une autre suite le tient encore après l'attente.
    Une série lancée PAR une suite (TESTS_SUITE_PARENT=pid, posé par lancer() dans l'environnement des séries) qui rappelle le lanceur
    (controle-sautees le fait, avec de fausses séries) ne reprend pas le verrou : la suite parente le tient déjà."""
    if os.environ.get("TESTS_SUITE_PARENT"):
        return open(os.devnull)
    os.makedirs(os.path.dirname(SUITE_VERROU), mode=0o755, exist_ok=True)
    f = open(SUITE_VERROU, "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        try:
            qui = open(SUITE_VERROU + ".qui", encoding="utf-8").read().strip()
        except OSError:
            qui = "inconnu"
        print("une autre suite complète tourne sur la machine (%s) : attente de sa fin (au plus %d s)" % (qui, SUITE_ATTENTE), flush=True)
        # verrou-suite-file-20261228 : attente BLOQUANTE sur le verrou (comme « flock -w » d'essai-lourd.sh), bornée par une alarme.
        # Avant : un essai toutes les SUITE_PAS s ; les essais lourds en file, eux bloqués sur le verrou, le reprenaient toujours
        # avant la suite, qui abandonnait au bout de 30 min quand plusieurs essais s'enchaînaient (28/12, 12:06-12:36).
        class _Delai(Exception):
            pass

        def _sonne(signum, frame):
            raise _Delai()
        ancien = signal.signal(signal.SIGALRM, _sonne)
        try:
            if SUITE_ATTENTE > 0:
                signal.setitimer(signal.ITIMER_REAL, SUITE_ATTENTE)
                fcntl.flock(f, fcntl.LOCK_EX)
            else:
                raise _Delai()
        except _Delai:
            try:
                qui = open(SUITE_VERROU + ".qui", encoding="utf-8").read().strip()
            except OSError:
                qui = "inconnu"
            print("une autre suite complète tourne sur la machine (%s) : rien lancé" % qui, file=sys.stderr)
            f.close()
            return None
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, ancien)
    # deuxième place : un essai lourd (navigateur) tourne déjà -> on ne démarre que sous la charge maximale (attente bornée, 75 sinon)
    fin = time.monotonic() + max(SUITE_ATTENTE, 0)
    while verrou_tenu(NAV_VERROU) and charge() >= SUITE_CHARGE_MAX:
        if time.monotonic() >= fin:
            print("un essai lourd tourne et la charge reste à %.1f (seuil %g) : rien lancé" % (charge(), SUITE_CHARGE_MAX), file=sys.stderr)
            f.close()
            return None
        print("un essai lourd tourne et la charge est à %.1f (seuil %g) : attente" % (charge(), SUITE_CHARGE_MAX), flush=True)
        time.sleep(SUITE_PAS)
    try:
        with open(SUITE_VERROU + ".qui.tmp", "w", encoding="utf-8") as q:
            q.write("pid %d, racine %s, depuis %s\n" % (os.getpid(), PILE, time.strftime("%H:%M")))
        os.replace(SUITE_VERROU + ".qui.tmp", SUITE_VERROU + ".qui")
    except OSError:
        pass
    return f


def priorite_basse():
    """outillage-20261227 : une suite lancée à la main tourne d'office sous nice 10 et en E/S « idle » (l'unité de nuit le fait déjà : Nice=15,
    IOSchedulingClass=idle ; on ne remonte jamais une priorité). Les séries héritent de la priorité du lanceur."""
    try:
        if os.getpriority(os.PRIO_PROCESS, 0) < 10:
            os.setpriority(os.PRIO_PROCESS, 0, 10)
    except OSError:
        pass
    try:
        subprocess.run(["ionice", "-c3", "-p", str(os.getpid())], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


def lancer(hebdo):
    global TRAVAIL
    if PILE != "/srv/media-stack" and os.path.realpath(ETAT) == "/var/lib/media-tests-nuit":   # essais-racine-20261227 : un arbre de travail n'écrit jamais l'état réel (tuile Homepage)
        print("racine d'essai %s : définir TESTS_NUIT_ETAT (l'état réel %s n'est pas pour un essai)" % (PILE, ETAT), file=sys.stderr)
        return 2
    TRAVAIL = travail_sur(TRAVAIL)
    os.makedirs(ETAT, mode=0o755, exist_ok=True)
    os.makedirs(TRAVAIL, mode=0o700, exist_ok=True)
    verrou = open(os.path.join(ETAT, ".verrou"), "w")
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("un passage est déjà en cours : rien lancé")
        return 2
    machine = prendre_verrou_machine()
    if machine is None:
        return CODE_SAUTE
    priorite_basse()
    try:
        precedent = json.load(open(os.path.join(ETAT, "dernier.json"), encoding="utf-8"))
    except (OSError, ValueError):
        precedent = None
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "HOME", "TERM")}
    env.setdefault("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")
    env["HOME"] = TRAVAIL                  # /root est masqué par ProtectHome= dans l'unité
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["MEDIA_DECISIONS_DITES"] = os.path.join(TRAVAIL, "decisions-dites")   # environnement-20261225 : décisions « dites » des essais hors des vrais journaux (le 25/12, Digger et « Serie S08E08 » y étaient écrits)
    env["TESTS_SUITE_PARENT"] = str(os.getpid())   # outillage-20261227 : une série qui rappelle le lanceur ne reprend pas le verrou machine
    env["NTFY_ESSAI"] = "1"               # vague3-20261226 (lot 2) : toute notification d'une série part sur le sujet des essais (lib_commun.en_essai), même quand une série lance un VRAI script ; la notification du lanceur (plus bas) reste sur le vrai sujet
    env["ARRIVEE_ESSAI_BASE"] = TRAVAIL    # correctif-20261226 : vidéos fabriquées par « docker run -v » : le démon Docker ne voit pas le /tmp privé de l'unité (PrivateTmp), il voit TRAVAIL
    if "MEDIA_STACK_RACINE" in os.environ:  # essais-racine-20261227 : la racine essayée est transmise aux séries (absente la nuit : rien ne change)
        env["MEDIA_STACK_RACINE"] = PILE
    if not hebdo:
        env["ASSISTANT_SOCK"] = "/nonexistent/media-tests-nuit/relais.sock"     # aucun appel au modèle local
    debut = time.time()
    res = []
    for nom, cmd, delai, prive, mode in selection(hebdo):
        r = lancer_serie(nom, cmd, delai, prive, env)
        res.append(r)
        if r["ok"] and nom in SEMAINE:          # environnement-20261225 : repère du dernier passage vert d'une série « semaine »
            open(os.path.join(ETAT, "semaine-" + nom), "w").close()
        print("%-24s %s (%.0f s, %s vérifications)" % (nom, "verte" if r["ok"] else ("ROUGE : aucune vérification" if r.get("zero") else "ROUGE : délai dépassé" if r["depasse"] else "ROUGE : code %s" % r["code"]),
                                                    r["duree"], "?" if r.get("verifications") is None else r["verifications"]), flush=True)
    rouges = [r["nom"] for r in res if not r["ok"]]
    resume = "%d séries, %d vertes, %d rouges" % (len(res), len(res) - len(rouges), len(rouges))
    print(resume + ((" : " + ", ".join(rouges)) if rouges else ""))
    vals = secrets_reels()
    chemin = rapport(res, debut, hebdo, vals)
    print("rapport : " + chemin)
    etat = {"quand": int(debut), "quand_fr": maintenant_fr(debut), "hebdo": hebdo, "total": len(res), "vertes": len(res) - len(rouges),
            "rouges": rouges, "rapport": os.path.relpath(chemin, PILE), "duree": round(time.time() - debut),
            "series": [dict({k: r.get(k) for k in ("nom", "ok", "code", "depasse", "duree", "verifications")}, categorie=categorie(r["nom"])) for r in res],
            "verifications": sum(r.get("verifications") or 0 for r in res)}   # socle-20261224 (constat 10)
    ecrire_atomique(os.path.join(ETAT, "dernier.json"), json.dumps(etat, ensure_ascii=False, indent=1) + "\n", 0o644)
    # notification : rouge, ou retour au vert après un rouge ; rien quand tout va bien
    avant_rouge = bool(precedent and precedent.get("rouges"))
    if os.environ.get("TESTS_NUIT_SANS_NTFY") == "1":   # essais-racine-20261227 : passage d'essai, aucune notification
        print("notification coupée (TESTS_NUIT_SANS_NTFY=1)")
        return 3 if rouges else 0
    try:
        import lib_commun, nuit_calme
        sujet = nuit_calme.sujet()         # heures calmes : pas de téléphone la nuit, le bilan du matin reprend le message
        if rouges:
            lib_commun.ntfy("Tests de la nuit : %d rouge(s)" % len(rouges), resume + " : " + ", ".join(rouges) + ". Détail : " + etat["rapport"],
                            categorie="probleme", priorite=3, topic=sujet)
        elif avant_rouge:
            lib_commun.ntfy("Tests de la nuit : retour au vert", resume + " (rouges au passage précédent : " + ", ".join(precedent["rouges"]) + ")",
                            categorie="repare", topic=sujet)
    except Exception as e:                # la notification ne doit jamais masquer le résultat
        print("notification impossible : %s" % type(e).__name__)
    return 3 if rouges else 0


# audits-20261227 (M14) : série « analyse statique ». Compile en mémoire chaque .py de la pile (aucun .pyc écrit) et passe bash -n sur chaque .sh ;
# ruff (erreurs seulement : syntaxe, noms indéfinis) et shellcheck (-S error) s'ils sont installés, sinon dits « sautés » (jamais rouges).
ANALYSE_EXCLUS = {".git", "node_modules", "__pycache__"}


def fichiers_pile(racine, ext):
    for r, ds, fs in os.walk(racine):
        ds[:] = sorted(d for d in ds if d not in ANALYSE_EXCLUS and not d.startswith("venv"))
        for f in sorted(fs):
            p = os.path.join(r, f)
            if f.endswith(ext) and os.path.isfile(p) and not os.path.islink(p):
                yield p


def analyse_statique(racine=PILE):
    # audits-20261227 (contre-vérification) : UNE vérification par outil (compilation, bash -n, ruff, shellcheck), pas une par fichier :
    # sinon le total « Vérifications : N » du rapport bondissait de ~1 300 sans couverture réelle. Chaque fichier fautif reste nommé.
    n, ko = 0, []

    def verifier(nom, cond, detail=""):
        nonlocal n
        n += 1
        if not cond:
            ko.append(nom)
            print("  ÉCHEC " + nom + (" : " + str(detail)[:300] if detail else ""), flush=True)
        else:
            print("  ok    " + nom, flush=True)
    py = list(fichiers_pile(racine, ".py"))
    py_ko = []
    for p in py:
        try:
            source = open(p, "rb").read()
        except OSError:
            continue                       # illisible pour le compte des tests : ni vert ni rouge
        try:
            compile(source, p, "exec", dont_inherit=True)
        except (SyntaxError, ValueError) as e:
            py_ko.append(os.path.relpath(p, racine))
            print("  ÉCHEC %s : ne compile pas : %s" % (os.path.relpath(p, racine), str(e)[:300]), flush=True)
    verifier("compilation de %d .py" % len(py), not py_ko, ", ".join(py_ko))
    sh = list(fichiers_pile(racine, ".sh"))
    sh_ko = []
    for p in sh:
        r = subprocess.run(["/bin/bash", "-n", p], capture_output=True, text=True)
        if r.returncode != 0:
            sh_ko.append(os.path.relpath(p, racine))
            print("  ÉCHEC %s : bash -n : %s" % (os.path.relpath(p, racine), r.stderr.strip()[:300]), flush=True)
    verifier("bash -n sur %d .sh" % len(sh), not sh_ko, ", ".join(sh_ko))
    ruff = shutil.which("ruff")
    if ruff and py:
        r = subprocess.run([ruff, "check", "--no-cache", "--quiet", "--select", "E9,F63,F7,F82", racine], capture_output=True, text=True)
        verifier("ruff (E9, F63, F7, F82)", r.returncode == 0, r.stdout[-300:])
    else:
        print("  info  ruff absent : sauté")
    sc = shutil.which("shellcheck")
    if sc and sh:
        r = subprocess.run([sc, "-S", "error"] + sh, capture_output=True, text=True)
        verifier("shellcheck -S error", r.returncode == 0, r.stdout[-300:])
    else:
        print("  info  shellcheck absent : sauté")
    print("=> %d vérifications, %d échec(s)" % (n, len(ko)))
    return 1 if ko else 0


def main(a):
    hebdo = "--hebdo" in a
    if "--analyse-statique" in a:
        return analyse_statique()
    if "--simuler" in a:
        return simuler(hebdo)
    if "--lancer" in a:
        return lancer(hebdo)
    print("usage : tout-lancer.py --simuler | --lancer [--hebdo] | --analyse-statique", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
