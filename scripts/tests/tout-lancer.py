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
    ("notifs-politique", [PY, "-I", TESTS + "/notifs-politique-tests.py"], 120, True, "nuit"),   # notifs-20261223 : politique des notifications (table, pannes qui sonnent, essais, doublons, saison regroupée, textes simples, bilan), faux ntfy local
    ("bilan-profils", [PY, "-I", TESTS + "/bilan-profils-tests.py"], 120, True, "nuit"),   # bilan-profils-20261224 : bilan du matin et notifications par profil (à qui revient un titre, bilans de Parent et d'Camille, points déjà signalés, sources absentes, sujets, « Ta semaine », journées réelles des 22-24/12 figées), faux ntfy local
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
    ("liens-sous-titres", [PY, "-I", TESTS + "/liens-sous-titres-test.py"], 30, True, "nuit"),   # coherence-20261225 (constat 4) : liens VLC / Infuse avec le .srt français (paramètre sub), relus comme VLC iOS et Infuse les lisent
    ("file-remux-rythme", [PY, "-I", TESTS + "/file-remux-rythme-test.py"], 30, True, "nuit"),   # coherence-20261225 : file des remux à 5 par nuit, 35 sur 7 jours, ses envois seulement, sous le plafond commun et la garde d espace
    ("bazarr-films-vo", [PY, "-I", TESTS + "/bazarr-films-vo-test.py"], 30, True, "nuit"),   # coherence-20261225 : sous-titres français externes des films en VO par Bazarr (choix, ordre, relances, ligne du bilan)
    ("sorties-monde", [PY, "-I", TESTS + "/sorties-monde-test.py"], 60, True, "nuit"),   # sorties-monde-20261224 : dates mondiales, veille des nouveautés (flux simulés : CAM écarté, film suivi + cache -> une recherche, sans hash -> rien), ligne du bilan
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
    ("kit-box-hors-ligne", [PY, "-I", PILE + "/installation/box/tests/tests-hors-ligne.py"], 120, True, "nuit"),   # kit box : EDID, questionnaire, configuration générée
    ("kit-diagnostic", ["/bin/bash", PILE + "/installation/serveur/tests/test-diagnostic.sh"], 120, True, "nuit"),   # kit serveur : aucun secret dans le diagnostic
    ("kit-images", [PY, "-I", PILE + "/installation/serveur/tests/test-images.py"], 120, True, "nuit"),   # kit serveur : téléchargement des images (doublures)
    ("kit-pret", [PY, "-I", PILE + "/installation/serveur/tests/test-pret.py"], 120, True, "nuit"),   # kit serveur : « prêt à recevoir un film » (doublures)
    ("kit-substitutions", [PY, "-I", PILE + "/installation/serveur/tests/test-substitutions.py"], 120, True, "nuit"),   # kit serveur : remplacements d'adresses
    ("socle", [PY, "-I", TESTS + "/socle-20261224-test.py"], 120, True, "nuit"),   # socle-20261224 : liens de compatibilité, Trident et liens de dossiers, seuils d'espace, messages du bilan
    ("socle-suite", [PY, "-I", TESTS + "/socle-suite-20261224-test.py"], 120, True, "nuit"),   # socle-suite-20261224 : plafond commun des remplacements par nuit, garde d'espace des remplacements
    ("intelligence", [PY, "-I", TESTS + "/intelligence-test.py"], 120, True, "nuit"),   # intelligence-20261224 : superviseur, journal des décisions, anticipation, goûts et habitudes, recherche locale (fausse pile, sans réseau)
    ("rapatriement-banc", [PY, "-I", TESTS + "/rapatriement/banc.py", "{travail}"], 3600, False, "nuit"),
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


def selection(hebdo):
    return [s for s in SERIES if s[4] == "nuit" or (hebdo and s[4] == "hebdo")]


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
    if not hebdo:
        env["ASSISTANT_SOCK"] = "/nonexistent/media-tests-nuit/relais.sock"     # aucun appel au modèle local
    debut = time.time()
    res = []
    for nom, cmd, delai, prive, mode in selection(hebdo):
        r = lancer_serie(nom, cmd, delai, prive, env)
        res.append(r)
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
