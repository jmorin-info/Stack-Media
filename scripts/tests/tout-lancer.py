#!/usr/bin/env python3
"""Lance ensemble les séries de tests HORS LIGNE de la pile média (tests-nuit-20261222) : vérification de non-régression de chaque nuit.

usage : tout-lancer.py --simuler            liste ce qui serait lancé (et ce qui est écarté, avec la raison) ; ne lance rien
        tout-lancer.py --lancer [--hebdo]   lance les séries retenues, l'une après l'autre, chacune avec son délai maximal
                                            --hebdo : ajoute les séries qui appellent le modèle local (qwen3:14b, GPU), sinon hors ligne

Garde-fous :
  - seules les séries « hors ligne » sont retenues (faux serveurs locaux, racines temporaires) : aucune ne lit ni n'écrit Radarr, Sonarr,
    Bazarr, Ombi, la PWA réels ni la box (inventaire ci-dessous, établi en lisant le code de chaque série) ;
  - chaque série (sauf le banc du rapatriement, qui crée des unités systemd transitoires) tourne dans un espace réseau PRIVÉ
    (unshare -n, boucle locale seule) : même une erreur dans un test ne peut joindre ni la vraie pile ni la box ;
  - l'unité media-tests-nuit.service ajoute ProtectSystem=strict et IPAddressDeny=any (sauf localhost) pour tout le reste ;
  - hors --hebdo, le relais du modèle est rendu introuvable (ASSISTANT_SOCK) : rien ne part vers Ollama.

Résultat : résumé « N séries, X vertes, Y rouges » ; rapport plan/tests/AAAA-MM-JJ.md (détail des rouges) ; état /var/lib/media-tests-nuit/dernier.json
(tuile Homepage « Tests de la nuit ») ; code de retour 3 s'il y a du rouge (1 = erreur du lanceur lui-même, 2 = usage ou passage déjà en cours). Notification ntfy (lib_commun.ntfy) seulement en cas de rouge ou de retour
au vert après un rouge. Les valeurs des secrets réels sont masquées dans le rapport (les séries n'utilisent que de faux secrets)."""
import datetime, fcntl, json, os, re, shutil, signal, subprocess, sys, tempfile, time

PILE = "/srv/media-stack"
TESTS = PILE + "/scripts/tests"
ETAT = os.environ.get("TESTS_NUIT_ETAT", "/var/lib/media-tests-nuit")
TRAVAIL = os.environ.get("TESTS_NUIT_TRAVAIL", ETAT + "/travail")   # hors PrivateTmp : les unités transitoires du banc doivent le voir
RAPPORTS = os.environ.get("TESTS_NUIT_RAPPORTS", PILE + "/plan/tests")
PY = "/usr/bin/python3"
sys.path.insert(0, PILE + "/scripts")

# (nom, commande, délai maximal en s, réseau privé, mode) ; mode « nuit » = chaque nuit, « hebdo » = seulement avec --hebdo
# Commandes relatives à TESTS ; {travail} = dossier de travail neuf et vide propre à la série.
SERIES = [
    ("lib_commun", [PY, "-I", TESTS + "/test_lib_commun.py"], 120, True, "nuit"),
    ("box-absence", [PY, "-I", TESTS + "/box-absence-test.py"], 300, True, "nuit"),   # box-absence-20261224 : pause d'absence de la box (condition, aucune requête, sonde, files gardées)
    ("tmdbh-fr", [PY, "-I", TESTS + "/tmdbh-fr-test.py"], 60, True, "nuit"),
    ("lpm-logique", [PY, "-I", TESTS + "/lpm-logique/test_lpm.py"], 60, True, "nuit"),
    ("notes", [PY, "-I", TESTS + "/notes-tests.py"], 300, True, "nuit"),
    ("vus", [PY, "-I", TESTS + "/vus-tests.py"], 300, True, "nuit"),      # pwa-vus-20261222 : état vu, faux Kodi
    ("pwa-routes", [PY, "-I", TESTS + "/pwa-routes-tests.py"], 600, True, "nuit"),   # pwa-bugs-20261222 : 1 444 vérifications des routes, faux services (≈ 2 min)
    ("infos-techniques", [PY, "-I", TESTS + "/infos-techniques-test.py"], 120, True, "nuit"),
    ("telecommande", [PY, "-I", TESTS + "/telecommande-tests.py", "--sans-modele"], 300, True, "nuit"),
    ("tv-lg", [PILE + "/outils/venv-tv-lg/bin/python", "-I", TESTS + "/tv-lg-tests.py"], 180, True, "nuit"),   # tv-lg-20261222 : faux téléviseur webOS, faux Kodi
    ("tvlg-pwa", [PY, "-I", TESTS + "/tvlg-pwa-tests.py"], 120, True, "nuit"),   # pwa-tvlg-20261222 : module tvlg.py de la page, faux hôte
    ("assistant-notes", [PY, "-I", TESTS + "/assistant-notes-tests.py", "--sans-modele"], 300, True, "nuit"),
    ("kodi-faux-hote", ["/bin/bash", TESTS + "/kodi-faux-hote/lancer-sans-droits.sh"], 900, True, "nuit"),   # box-absence-20261224 (B) : compte media-faux-hote sans droits, copie en lecture seule, sans réseau
    ("repli-series", [PY, "-I", TESTS + "/repli-series-test.py"], 120, True, "nuit"),   # repli-series-20261222 : faux Sonarr HTTP + fausse base Prowlarr
    ("remplacements-langue", [PY, "-I", TESTS + "/remplacements-langue-test.py"], 120, True, "nuit"),   # remplacements-langue-20261222 : faux Radarr, fausses sondes, retour dans un dossier temporaire
    ("ecoute-langues", [PY, "-I", TESTS + "/ecoute-langues-test.py"], 120, True, "nuit"),   # bazarr-etiquettes-20261223 : langue entendue (état, choix des fichiers, profils Bazarr, table des pistes), fausses sondes, dossier temporaire
    ("versions", [PY, "-I", TESTS + "/versions/versions-tests.py"], 180, True, "nuit"),   # pwa-versions-20261222 : « Choisir la version », faux Radarr / débrideur / media-stream
    ("pwa-vlc", [PY, "-I", TESTS + "/pwa-vlc-tests.py"], 120, True, "nuit"),   # pwa-vlc-20261222 : VLC / Infuse sur le téléphone, faux fichiers, serveur local, aucun service réel   # pwa-versions-20261222 : « Choisir la version », faux Radarr / débrideur / media-stream
    ("pwa-flux", [PY, "-I", TESTS + "/pwa-flux-tests.py"], 180, True, "nuit"),   # pwa-flux-20261223 : lectures qui survivent au redémarrage de la page (vraie porte, fausse page), arrêt ciblé de « Regarder ici », original d'abord
    ("bilan-matin", [PY, "-I", TESTS + "/bilan-matin-tests.py"], 120, True, "nuit"),   # bilan-matin-20261223 : heures calmes, aiguillage ntfy (rien envoyé), budget du soir, bilan et calendrier sur faits fabriqués
    ("pwa-qualite", [PY, "-I", TESTS + "/pwa-qualite-tests.py"], 120, True, "nuit"),   # pwa-qualite-20261223 : heures calmes des notifications de la page, budget des indexeurs dans la file de dispo.py
    ("pwa-design-b", [PY, "-I", TESTS + "/pwa-design-20261223b-tests.py"], 120, True, "nuit"),   # pwa-design-20261223b : Pour toi, Pas intéressé, recherches récentes, filtres, suivi de la demande, ligne de version (node, hors réseau)
    ("anime-budget", [PY, "-I", TESTS + "/anime-budget-test.py"], 120, True, "nuit"),
    ("optimisation", [PY, "-I", TESTS + "/optimisation-test.py"], 120, True, "nuit"),   # optimisation-20261223 : coût réel des recherches de saison de remplacements-langue, condition de media-vus (faux Sonarr, base temporaire)   # anime-20261223 : coût réel des recherches Sonarr, réservations du budget commun, recherche des animés par Prowlarr (faux Sonarr / Prowlarr, fausse prowlarr.db)
    ("qualite-classement", [PY, "-I", PILE + "/scripts/qualite/preuve/banc-classement.py", "--hors-ligne"], 120, True, "nuit"),   # qualite-preuve-20261223 : référence de jmorin + classement des scripts de remplacement sur 69 noms figés (aucun réseau)
    ("dv-cm", [PY, "-I", TESTS + "/dv-cm-test.py"], 120, True, "nuit"),   # dv-cm-20261224 : version CM 2.9 / 4.0, profils, niveaux sur RPU factices (dovi_tool generate), gardes de lecture / transfert / disques, choix des titres, inventaire temporaire
    # fiabilite-disques-20261223 : séries écrites mais jamais lancées la nuit (audit 23/12 M7), puis tests des fonctions qui suppriment
    ("garder-trident", [PY, "-I", TESTS + "/garder-trident-test.py"], 120, True, "nuit"),   # « Garder sur le disque » pour les séries du Trident (Sonarr/Radarr factices)
    ("episode-suivant", [PY, "-I", TESTS + "/episode-suivant-test.py"], 60, True, "nuit"),   # logique « épisode suivant » de service.reperes.saut (hors Kodi)
    ("pieces-attendues", [PY, "-I", TESTS + "/pieces-attendues-test.py"], 120, True, "nuit"),   # pièces attendues de la sauvegarde (archives fabriquées)
    ("ntfy-regroupe", [PY, "-I", TESTS + "/ntfy-regroupe-test.py"], 60, True, "nuit"),   # regroupement des notifications de la page (ntfy factice)
    ("disques-veille", [PY, "-I", TESTS + "/disques-veille-test.py"], 120, True, "nuit"),   # garde « disques présents », alerte unique puis « revenu », quarantaine, messages noyau du 20/12
    ("suppressions", [PY, "-I", TESTS + "/suppressions-test.py"], 120, True, "nuit"),   # verrous, corbeille du Trident (purge), doublons : cas limites (disque absent, arrêt au milieu, chemin inattendu)
    ("rouge-bout-en-bout", [PY, "-I", TESTS + "/rouge-bout-en-bout-test.py"], 120, True, "nuit"),   # rouge fabriqué : lanceur -> ntfy (faux, local) -> bilan du matin
    ("erreurs-unites", [PY, "-I", TESTS + "/erreurs-unites-test.py"], 60, True, "nuit"),   # environnement-20261225 : journal des échecs des unités (faux journal)
    ("liens-telephone", [PY, "-I", TESTS + "/liens-telephone-test.py"], 60, True, "nuit"),   # liens-tailscale-20261225 : aucun lien envoyé au téléphone ne garde l'adresse de la maison (faux ntfy local)
    ("doublons-liens", [PY, "-I", TESTS + "/doublons-liens-test.py"], 60, True, "nuit"),   # liens-tailscale-20261225 : doublons-liste.py ignore les liens symboliques (dossier fictif)
    ("adresses-tailscale", [PY, "-I", TESTS + "/adresses-tailscale-test.py"], 60, True, "nuit"),   # liens-tailscale-20261225 : règles du contrôle des adresses servies par Tailscale (doublures) ; le vrai passage est dans controle-nuit.py (06:25)
    ("trailers-echecs", [PY, "-I", TESTS + "/trailers-echecs-test.py"], 60, True, "nuit"),   # environnement-20261225 : bandes-annonces, échecs retenus et correspondance 7 jours (hors ligne)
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
    ("bazarr-series-vo", [PY, "-I", TESTS + "/bazarr-series-vo-test.py"], 30, True, "nuit"),   # qualite-lot-20261225 : sous-titres français externes des épisodes en VO (30 par jour, recalés écartés, file prioritaire respectée, minuterie hors 17-23 h)
    ("garder-vf-series", [PY, "-I", TESTS + "/garder-vf-series-test.py"], 30, True, "nuit"),   # qualite-lot-20261225 : autre version d une série prise en gardant la VF À CÔTÉ (dossier voisin, accompagnants, épisodes prouvés seulement, refus si occupé ou autre disque, image 4:3 progressive)
    ("corbeille-jours", [PY, "-I", TESTS + "/corbeille-jours-test.py"], 30, True, "nuit"),   # qualite-lot-20261225 point 3 : durée réelle de la corbeille Radarr/Sonarr lue à un endroit (repli 14), « Revenir » jamais promis après la purge
    ("kodi-nfo", [PY, "-I", TESTS + "/kodi-nfo-test.py"], 60, True, "nuit"),   # kodi-nfo-20261225 : NFO d'épisode des nouveaux fichiers sans fiche (numérotation inconnue de TMDb), rattrapage sans remise en file sans fin (faux Kodi, faux Sonarr)
    ("arrivee-disques", [PY, "-I", TESTS + "/arrivee-disques-test.py"], 600, True, "nuit"),   # arrivee-disques : rangement des copies de ses propres disques (bac à sable, faux Radarr/Sonarr/Kodi)
    ("guid-sans-cle", [PY, "-I", TESTS + "/guid-sans-cle-test.py"], 30, True, "nuit"),   # coherence-20261225 : jamais la clé d un indexeur dans un ticket ni un fichier (adresse reconstruite à la prise)
    ("a-choisir-pertes", [PY, "-I", TESTS + "/a-choisir-pertes-test.py"], 60, True, "nuit"),   # coherence-20261225 : toutes les pertes mesurées sur la carte, confirmation des pertes graves (b6), retours depuis la page
    ("bilan-nuit-ordre", [PY, "-I", TESTS + "/bilan-nuit-ordre-test.py"], 60, True, "nuit"),   # coherence-20261225 : bilan, ce qui a changé des fichiers d abord, regroupements, ligne du plafond, Foyer
    ("garder-les-deux", [PY, "-I", TESTS + "/garder-les-deux-test.py"], 60, True, "nuit"),   # garder-les-deux-20261225 : ancienne version gardée à côté (dossier voisin), principal et Radarr inchangés, retour exact, action des cartes
    ("etiquettes-nom", [PY, "-I", TESTS + "/etiquettes-nom-test.py"], 60, True, "nuit"),   # reprises-indexeur-20261225 : versions allégées toujours écartées, « French » du titre, FRENCH.SUBS, MUET, doublage VF2 > VFF > VF > VFQ
    ("series-a3", [PY, "-I", TESTS + "/series-a3-test.py"], 60, True, "nuit"),   # series-nouveautes-20261225 : séparation Blu-ray / WEB des profils Sonarr (préparée, non appliquée), cas réel de deux épisodes
    ("equipes", [PY, "-I", TESTS + "/equipes-test.py"], 60, True, "nuit"),   # lexique-equipes-20261225 : pastille d'équipe (affichage seulement), nom d'origine et équipe à l'import
    ("series-regles", [PY, "-I", TESTS + "/series-regles-test.py"], 60, True, "nuit"),   # series-nouveautes-20261225 : A8 (trois phrases), A4 / A7 (pack ou épisodes), A1 / A2 (relevé par saison)
    ("maquettes-donnees", [PY, "-I", TESTS + "/maquettes-donnees-test.py"], 60, True, "nuit"),   # C2 / C3, liste complète des versions, filtres, dates des demandes
    ("erreurs-optimisation", [PY, "-I", TESTS + "/erreurs-optimisation-test.py"], 60, True, "nuit"),   # erreurs-optimisation-20261225 : clé hors du journal de Sonarr, prise d'une version (3 essais, sortie du bon titre)
    ("plafond-part", [PY, "-I", TESTS + "/plafond-part-test.py"], 60, True, "nuit"),   # erreurs-optimisation-20261225 (option A) : part garantie de la montée automatique dans le plafond de nuit
    ("corbeille-voies", [PY, "-I", TESTS + "/corbeille-voies-test.py"], 60, True, "nuit"),   # erreurs-optimisation-20261225 : jamais de corbeille avant l'import contrôlé du remplaçant
    ("ranger-absolu", [PY, "-I", TESTS + "/ranger-absolu-test.py"], 60, True, "nuit"),   # naruto-absolu-20261225 : rangement par numéro absolu (règle des animés, pertes, corbeille)
    ("image-origine", [PY, "-I", TESTS + "/image-origine-test.py"], 60, True, "nuit"),   # image-origine-20261225 : format d'image d'origine des animés avant la résolution, allégées prouvées par le débit
    ("recaler-sous-titres", [PY, "-I", TESTS + "/recaler-sous-titres-test.py"], 120, True, "nuit"),   # recalage-parties-20261225 : sous-titres recalés partie par partie, refus si un écart dépasse 0,3 s
    ("chantiers-fond", [PY, "-I", TESTS + "/chantiers-fond-test.py"], 120, True, "nuit"),   # chantiers-fond-20261225 : définition mesurée des films, sous-titres externes et langues entendues au relevé des séries, file Bazarr des épisodes
    ("tickets-forme", [PY, "-I", TESTS + "/tickets-forme-test.py"], 60, True, "nuit"),   # tickets-maj-20261225 : forme des tickets d amélioration lus par la page (un « maj » en texte l a fait répondre 500)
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
    ("pwa-lotv", [PY, "-I", TESTS + "/pwa-lotv-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 lot V : écarts de « Versions et qualité », aucun nom d'outil à l'écran
    ("pwa-nav5", [PY, "-I", TESTS + "/pwa-nav5-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : barre du bas à cinq entrées, Médiathèque, lecture tolérante des routes (hors ligne)
    ("pwa-sorties", [PY, "-I", TESTS + "/pwa-sorties-20261225-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : Sorties (agenda, mois, nouveau chez toi, agenda .ics) (hors ligne)
    ("pwa-mots", [PY, "-I", TESTS + "/pwa-mots-20261226-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : erreurs et mots (codes de cause, aucun nom d'outil, restes du lot V, correctifs prêts) (hors ligne)
    ("pwa-images", [PY, "-I", TESTS + "/pwa-images-20261226-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : images locales servies par la page (/w/img, traversée de chemin, lecture tolérante) (hors ligne)
    ("pwa-accueil", [PY, "-I", TESTS + "/pwa-accueil-20261226-tests.py"], 120, True, "nuit"),   # pwa-suite-20261224 : rayons de l'accueil, Médiathèque sur l'index, profil Enfants, fichiers abîmés (hors ligne)
    ("pwa-assistant-action", [PY, "-I", TESTS + "/pwa-assistant-action-20261226-tests.py"], 300, True, "nuit"),   # pwa-suite-20261224 : l'action vient des règles, jamais du modèle (modèle simulé, hors ligne)
    ("pwa-liens", [PY, "-I", TESTS + "/pwa-liens-20261226-tests.py"], 60, True, "nuit"),   # liens-20261226 : liens vers un autre port justes depuis les 5 adresses de la page (maison, Tailscale) (node, hors ligne)
    ("pwa-notifications", [PY, "-I", TESTS + "/pwa-notifications-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Notifications) : centre, gestes « lu », « Cette nuit », lien des notifications (hors ligne, aucun envoi)
    ("pwa-gouts", [PY, "-I", TESTS + "/pwa-gouts-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Goûts) : « Pas pour moi », goûts passés à la recherche (hors ligne)
    ("pwa-recherche", [PY, "-I", TESTS + "/pwa-recherche-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Recherche) : titre avant personne, « Dans la même saga » (hors ligne)
    ("pwa-dejavu", [PY, "-I", TESTS + "/pwa-dejavu-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Déjà vu) : « Déjà vu » en lot sur une saga (hors ligne)
    ("pwa-coherence", [PY, "-I", TESTS + "/pwa-coherence-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Cohérence) : même « vu » partout, Bilan par profil, filtre Enfants (hors ligne)
    ("sous-titres-ranger", [PY, "-I", TESTS + "/sous-titres-ranger-test.py"], 60, True, "nuit"),   # renommage des sous-titres externes (hors ligne)
    ("pwa-sante2", [PY, "-I", TESTS + "/pwa-sante2-20261226-tests.py"], 90, True, "nuit"),   # Santé : chiffres justes et détail (hors ligne)
    ("pwa-disques", [PY, "-I", TESTS + "/pwa-disques-20261226-tests.py"], 600, True, "nuit"),   # « Mes disques » (hors ligne)
    ("pwa-tele", [PY, "-I", TESTS + "/pwa-tele-20261226-tests.py"], 120, True, "nuit"),   # séries de la télé sans TMDb (hors ligne)
    ("pwa-ensemble", [PY, "-I", TESTS + "/pwa-ensemble-20261226-tests.py"], 90, True, "nuit"),   # « À voir ensemble » (hors ligne)
    ("pwa-versions-chez-toi", [PY, "-I", TESTS + "/pwa-versions-chez-toi-20261226-tests.py"], 90, True, "nuit"),   # « Tes versions », fichiers déjà présents (hors ligne)
    ("pwa-verif", [PY, "-I", TESTS + "/pwa-verif-20261226-tests.py"], 90, True, "nuit"),   # règle « Reprendre » commune, filtre Enfants (hors ligne)
    ("pwa-defauts", [PY, "-I", TESTS + "/pwa-defauts-20261226-tests.py"], 90, True, "nuit"),   # défauts de la revue du 25/12 (hors ligne)
    ("pwa-soir", [PY, "-I", TESTS + "/pwa-soir-20261226-tests.py"], 90, True, "nuit"),   # « Ce soir », même réalisateur, Collections par lots (hors ligne)
    ("pwa-demandes", [PY, "-I", TESTS + "/pwa-demandes-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Cohérence) : même « vu » partout, Bilan par profil, filtre Enfants (hors ligne)
    ("pwa-episode-sante", [PY, "-I", TESTS + "/pwa-episode-sante-20261226-tests.py"], 60, True, "nuit"),   # pwa-suite-20261224 (lot Cohérence) : même « vu » partout, Bilan par profil, filtre Enfants (hors ligne)
    ("kit-box-hors-ligne", [PY, "-I", PILE + "/installation/box/tests/tests-hors-ligne.py"], 120, True, "nuit"),   # kit box : EDID, questionnaire, configuration générée
    ("kit-diagnostic", ["/bin/bash", PILE + "/installation/serveur/tests/test-diagnostic.sh"], 120, True, "nuit"),   # kit serveur : aucun secret dans le diagnostic
    ("kit-images", [PY, "-I", PILE + "/installation/serveur/tests/test-images.py"], 120, True, "nuit"),   # kit serveur : téléchargement des images (doublures)
    ("kit-pret", [PY, "-I", PILE + "/installation/serveur/tests/test-pret.py"], 120, True, "nuit"),   # kit serveur : « prêt à recevoir un film » (doublures)
    ("kit-substitutions", [PY, "-I", PILE + "/installation/serveur/tests/test-substitutions.py"], 120, True, "nuit"),   # kit serveur : remplacements d'adresses
    ("socle", [PY, "-I", TESTS + "/socle-20261224-test.py"], 120, True, "nuit"),   # socle-20261224 : liens de compatibilité, Trident et liens de dossiers, seuils d'espace, messages du bilan
    ("socle-suite", [PY, "-I", TESTS + "/socle-suite-20261224-test.py"], 120, True, "nuit"),   # socle-suite-20261224 : plafond commun des remplacements par nuit, garde d'espace des remplacements
    ("intelligence", [PY, "-I", TESTS + "/intelligence-test.py"], 120, True, "nuit"),   # intelligence-20261224 : superviseur, journal des décisions, anticipation, goûts et habitudes, recherche locale (fausse pile, sans réseau)
    ("fonctions", [PY, "-I", TESTS + "/fonctions-test.py"], 120, True, "nuit"),   # fonctions-20261225 : sagas, calendrier des sorties, reprises, ce soir, prêt, santé, fiches (fausse pile, sans réseau)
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
    ("gouts-profil", [PY, "-I", TESTS + "/gouts-profil-test.py"], 60, True, "nuit"),   # ia-autour-20261225 amélioration 10 : goûts corrigeables (gestes de la page, le plus récent gagne, rien effacé), effet sur la recherche par phrase et la saison suivante, unité .path
    ("journal-dites", [PY, "-I", TESTS + "/journal-dites-test.py"], 60, True, "nuit"),   # ia-autour-20261225 amélioration 11 : décisions dites par leur source (fonction commune), raison non précisée comptée, résumé court de 80 caractères, correctifs prêts des sources encore applicables
    ("journal-sources", [PY, "-I", TESTS + "/journal-sources-test.py"], 60, True, "nuit"),   # ia-autour-20261225 : langue, son, séries, remux, audit et sous-titres d'épisodes disent leur décision (doublures, dossier d'essai ; vrais journaux jamais touchés)
    ("correctif-assistant-criteres", [PY, "-I", TESTS + "/correctif-assistant-criteres-test.py"], 120, True, "nuit"),   # ia-autour-20261225 : correctif prêt de la page (assistant.py + criteres.py), sur une copie
    ("correctif-barre-recherche", [PY, "-I", TESTS + "/correctif-barre-recherche-test.py"], 120, True, "nuit"),   # ia-autour-20261225 : correctif prêt de la page (barre de recherche), sur une copie, base en ligne en doublure
    ("notifications-centre", [PY, "-I", TESTS + "/notifications-centre-test.py"], 120, True, "nuit"),   # ia-autour-20261225 : centre de notifications (journal par profil, lu, préférences, regroupement, simulation de l'envoi), données fabriquées
    ("saison-suivante", [PY, "-I", TESTS + "/saison-suivante-test.py"], 60, True, "nuit"),   # ia-autour-20261225 : saison suivante (simulation) : suivi, 80 %, diffusion, plafonds, animé épisode par épisode, Enfants exclus
    ("saison-suivante-action", [PY, "-I", TESTS + "/saison-suivante-action-test.py"], 60, True, "nuit"),   # ia-autour-20261225 : action réelle de la saison suivante et annulation (doublures), plafond commun, source du journal, automatisme INACTIF
    ("journal-nuit", [PY, "-I", TESTS + "/journal-nuit-test.py"], 60, True, "nuit"),   # ia-autour-20261225 : journal par nuit des décisions (pourquoi, mesures à part, résumé sans nom d'outil, 30 nuits), élément « nuit » du centre, compteur lisible du plafond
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
    return [s for s in SERIES if s[4] == "nuit" or (hebdo and s[4] == "hebdo") or (s[4] == "semaine" and semaine_due(s[0]))]


def simuler(hebdo):
    print("Séries retenues (%s) :" % ("nuit + hebdomadaire" if hebdo else "nuit"))
    for nom, cmd, delai, prive, mode in selection(hebdo):
        print("  %-24s délai %5d s  %-22s %s" % (nom, delai, "réseau privé" if prive else "réseau de l'unité", " ".join(os.path.relpath(c, PILE) if c.startswith(PILE) else c for c in cmd)))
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
    (_N + r"\s+(?:contr[ôo]les|tests|essais|cas)\b", (1,)),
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
    cmd = [c.replace("{travail}", travail) for c in cmd]
    if prive:
        cmd = ["/usr/bin/unshare", "--net", "--", "/bin/sh", "-c", '/usr/sbin/ip link set lo up && exec "$@"', "sh"] + cmd
    t0 = time.time()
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
         "| Série | Résultat | Durée | Vérifications |", "|---|---|---|---|"]
    for r in res:
        etat = "verte" if r["ok"] else ("**ROUGE** (aucune vérification faite)" if r.get("zero") else "**ROUGE** (délai de %d s dépassé)" % r["delai"] if r["depasse"] else "**ROUGE** (code %s)" % r["code"])
        l.append("| %s | %s | %.0f s | %s |" % (r["nom"], etat, r["duree"], "?" if r.get("verifications") is None else r["verifications"]))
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


def lancer(hebdo):
    global TRAVAIL
    TRAVAIL = travail_sur(TRAVAIL)
    os.makedirs(ETAT, mode=0o755, exist_ok=True)
    os.makedirs(TRAVAIL, mode=0o700, exist_ok=True)
    verrou = open(os.path.join(ETAT, ".verrou"), "w")
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("un passage est déjà en cours : rien lancé")
        return 2
    try:
        precedent = json.load(open(os.path.join(ETAT, "dernier.json"), encoding="utf-8"))
    except (OSError, ValueError):
        precedent = None
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "HOME", "TERM")}
    env.setdefault("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")
    env["HOME"] = TRAVAIL                  # /root est masqué par ProtectHome= dans l'unité
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["MEDIA_DECISIONS_DITES"] = os.path.join(TRAVAIL, "decisions-dites")   # environnement-20261225 : décisions « dites » des essais hors des vrais journaux (le 25/12, Digger et « Serie S08E08 » y étaient écrits)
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
            "series": [{k: r.get(k) for k in ("nom", "ok", "code", "depasse", "duree", "verifications")} for r in res],
            "verifications": sum(r.get("verifications") or 0 for r in res)}   # socle-20261224 (constat 10)
    ecrire_atomique(os.path.join(ETAT, "dernier.json"), json.dumps(etat, ensure_ascii=False, indent=1) + "\n", 0o644)
    # notification : rouge, ou retour au vert après un rouge ; rien quand tout va bien
    avant_rouge = bool(precedent and precedent.get("rouges"))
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


def main(a):
    hebdo = "--hebdo" in a
    if "--simuler" in a:
        return simuler(hebdo)
    if "--lancer" in a:
        return lancer(hebdo)
    print("usage : tout-lancer.py --simuler | --lancer [--hebdo]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
