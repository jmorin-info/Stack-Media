# Automatisations

L'entretien de la pile repose sur des unités systemd rangées dans [`scripts/`](../scripts/) : un `.service` (ce qui s'exécute), un `.timer` ou un `.path` (quand), et parfois un dossier `.service.d/` (bac à sable, limites de ressources) ou `.timer.d/` (horaire modifié). Ce dépôt en contient 69 minuteries et 5 déclencheurs de chemin (compte du 24/12/2026 ; la machine d'origine en a 74 : 5 récentes ne sont pas encore versionnées, donc pas publiées).

Il n'y a pas d'installateur général : on copie les unités voulues dans `/etc/systemd/system/` (avec leurs dossiers `.d`), puis `systemctl daemon-reload` et `systemctl enable --now <nom>.timer`. Les chemins `/srv/media-stack/...` sont écrits en dur dans les unités.

## Règles communes

- Chaque script qui écrit quelque chose a un mode `--simuler` (rien n'est écrit) et un mode `--appliquer` ; la plupart ont aussi `--retour`.
- Avant d'écrire sur la box, un script vérifie qu'aucune lecture n'est en cours (pause comprise) et prend un verrou partagé ([`scripts/lib_commun.py`](../scripts/lib_commun.py), [`scripts/verrous.py`](../scripts/verrous.py)). S'il ne peut pas, il remet à plus tard.
- Les recherches sur les indexeurs ont un budget horaire ; les tâches de fond le partagent avec les demandes faites à la main.
- Tous les services `media-*` (sauf l'unité de notification elle-même et l'archive du journal à l'arrêt) déclarent `OnFailure=media-notifier-echec@%n.service` : un échec envoie une notification ntfy.
- **Notifications calmes** : une table commune ([`scripts/lib_commun.py`](../scripts/lib_commun.py), `POLITIQUE`) décide de ce qui sonne. Seuls « disponible », « nouvel épisode », une version allégée demandée à la main et les vraies pannes sonnent ; le reste part sur un sujet sans abonné que le bilan du matin (07:30) relit et résume, sans son. Les messages d'essai partent sur un sujet à part.
- Les calculs lourds (repères, intégrité, conversions) tournent avec une priorité basse, sur le processeur seulement, et s'arrêtent quand quelqu'un regarde.
- Une partie des services a un bac à sable systemd, et la plupart un délai maximal : voir « Durcissement des unités » plus bas.

## Minuteries

Horaires de l'installation d'origine. « Toutes les N min » correspond à `OnUnitActiveSec`.

### Demandes, qualité et langues

| Minuterie | Quand | Script | Rôle |
|---|---|---|---|
| `media-ameliorer` (+ `.path`) | toutes les 3 min, et dès qu'un ticket est déposé | `scripts/qualite/ameliorer.py` | traite les demandes « Chercher une meilleure qualité » venues de Kodi ou de la page, suit la recherche, notifie |
| `media-anime` | chaque jour 03:50 | `scripts/qualite/ameliorer.py` | recherche complémentaire des animés japonais sous plusieurs noms (anglais, japonais, français) |
| `media-qualite-dv` | toutes les 10 min | `scripts/qualite/qualite-dv-file.py` | lit le profil Dolby Vision réel des fichiers importés et pose les étiquettes `dv-*` |
| `media-qualite-inventaire` | vendredi 22:00 | `scripts/qualite/qualite-inventaire.py` | inventaire de la qualité réelle de la bibliothèque (lecture des en-têtes seulement) |
| `media-qualite-audit` | vendredi 22:15 | `scripts/qualite/qualite-audit.py` | cherche une meilleure version disponible, avec un plafond de remplacements par semaine |
| `media-remux-file` | chaque jour 03:10 | `scripts/qualite/file-remux.py` | file de remplacement vers un remux ou une piste sans perte, un film par passage |
| `media-repli-demandes` | toutes les 2 h (heures impaires, à la 17e minute) | `scripts/qualite/repli-demandes.py` | films demandés et introuvables : nouvelle recherche, puis repli progressif (voir [qualite-et-langues.md](qualite-et-langues.md#demandes-introuvables--repli-progressif)) |
| `media-repli-series` | toutes les 2 h (heures paires, à la 47e minute) | `scripts/qualite/repli-series.py` | même chose pour les épisodes de séries |
| `media-remplacements-langue` | chaque nuit 00:20 (fin au plus tard 03:00) | `scripts/qualite/remplacements-langue.py` | remplace au plus 10 films et 1 ou 2 saisons en VF seule par une version VF + VO vérifiée avant et après import, retour automatique en cas d'échec |
| `media-series-montee` | chaque jour 04:05 | `scripts/qualite/series-montee.py` | montée de qualité progressive des séries (épisodes défectueux, saisons en basse définition), sous budget |
| `media-episodes-recents` | toutes les 30 min | `scripts/episodes-recents.py` | rattrape les nouveaux épisodes des séries suivies et notifie leur arrivée |
| `media-greys-saisons` | dates fixes, temporaire | `scripts/greys-saisons.py` | recherche douce, deux saisons par passage, des saisons manquantes d'une série longue |
| `media-greys-retrait` | une fois, après le dernier passage | `scripts/retrait-unite-echue.sh` | désactive et archive l'unité temporaire ci-dessus, puis se retire elle-même |
| `media-ecoute-langues` | chaque jour 13:40 (45 min au plus) | `scripts/ecoute-langues.py` | écoute des pistes audio dont l'étiquette de langue est douteuse ; la langue entendue sert à Bazarr et aux remplacements |
| `media-qualite-preuve` | 23:50, sauf vendredi | `scripts/qualite/preuve/preuve-nuit.py` | preuve « meilleure version » : banc de classement, lecture réelle de quelques fichiers, indicateur repris par le bilan |
| `media-langues-hebdo` | dimanche 09:10 | `scripts/qualite/controle-langues.py` | contrôle de conformité aux règles de langue, notification seulement s'il y a de nouveaux défauts |
| `media-bazarr-profils` | toutes les 30 min | `scripts/bazarr-profil-audio.py` | choisit le profil de sous-titres de Bazarr selon la langue audio réelle |
| `media-bazarr-prio` | 07:20 et 17:20 | `scripts/bazarr-prioritaires.py` | sous-titres français en priorité pour les séries en cours de visionnage |
| `media-bazarr-synchro-lot` | chaque jour 02:50 | `scripts/bazarr-synchro-lot.py` | resynchronise par lots les sous-titres signalés décalés |
| `media-kodi-maliste` | toutes les 30 min | `scripts/kodi-maliste-sync.py` | les favoris « Ma liste » de Kodi deviennent des demandes Radarr ou Sonarr |
| `media-ombi-enfants` | toutes les 5 min | `scripts/ombi-enfants.py` | refuse les demandes du compte enfants hors animation et familial |

### Garder sur le disque

| Minuterie | Quand | Script | Rôle |
|---|---|---|---|
| `media-rapatriement` (+ `.path`) | à la 35e minute de chaque heure, et dès qu'une demande arrive | `scripts/rapatrier.py` | copie locale identique à l'octet d'un titre lu depuis le débrideur, un à la fois, vérifiée |
| `media-rapatriement-surveiller` | toutes les heures | `scripts/rapatrier.py` | remet en file un titre gardé dont une nouvelle version est arrivée, reprend les copies interrompues |

### Box et Kodi

| Minuterie | Quand | Script | Rôle |
|---|---|---|---|
| `media-home-cinema` | chaque jour 07:05 | `scripts/home-cinema-releve.py` | relevé de la chaîne de lecture (exposition au DTS, Dolby Vision perdu à la lecture), en lecture seule ; fiche `config/home-cinema/chaine-decodage.json` (voir [le guide](../installation/GUIDE-HOME-CINEMA.md)) |
| `media-journal-visionnage` | toutes les minutes | `scripts/journal-visionnage.py` | journal de visionnage : une lecture JSON-RPC au plus par minute, rien si la box est éteinte |
| `media-notes-synchro` | toutes les 15 min | `scripts/notes-synchro.py` | synchronise les notes de la page avec le champ `userrating` de Kodi |
| `media-vus` (+ `.path`) | dès qu'une action est déposée, nouvel essai chaque minute | `scripts/vus-appliquer.py` | applique sur la box les actions vu / non vu / reprendre du début faites dans la page, box libre seulement (voir [pwa.md](pwa.md#vu--non-vu-et-notes)) |
| `media-versions` (+ `.path`) | dès qu'un choix est déposé, suivi toutes les 5 min | `scripts/versions-prendre.py` | « Choisir la version » : prise de la version choisie, suivi de l'import, vérification, « garder mon choix » |
| `media-tv-lg.path` | dès qu'une demande est déposée | `scripts/tv-lg.py demandes` | allumer, éteindre ou programmer l'extinction du téléviseur à la demande de la page (voir [box-kodi.md](box-kodi.md#le-téléviseur--allumer-et-éteindre-par-le-réseau)) |
| `media-tv-veille` | toutes les 10 min | `scripts/tv-lg.py veille` | éteint le téléviseur resté allumé sur l'entrée de la box, sans lecture, box inactive depuis 30 min |
| `media-ecran-noir` | toutes les minutes | `scripts/kodi-ecran-noir.py` | chien de garde : si l'accueil reste noir, réaffiche, recharge l'habillage, puis redémarre Kodi (au plus une fois par 30 min) |
| `media-box-telemetrie` | toutes les 15 min | `scripts/box-telemetrie.py` | mémoire de Kodi sur la box ; alerte au-delà d'un seuil |
| `media-controle-interface` | chaque jour 06:35 | `scripts/controle-interface.py` | contrôle en lecture seule de l'interface de la box (patchs présents, erreurs du journal de Kodi, temps d'affichage de l'accueil) |
| `media-kodi-fonds` | 05:45 puis chaque heure de 06:15 à 22:15 | `scripts/kodi-fonds-demarrage.py` | renouvelle les fonds de l'écran de chargement avec des images de la médiathèque |
| `media-kodi-nettoyage` | chaque jour 04:40 | `scripts/kodi-nettoyage-cible.py` | retire de Kodi les fiches dont le fichier a disparu du serveur (jamais de nettoyage global, jamais les disques USB de la box) |
| `media-collections` | chaque heure à la 23e minute | `scripts/collections-calcul.py` | collections intelligentes pour la page et pour Kodi |
| `media-reperes` | chaque jour 23:00 | `scripts/reperes/reperes-calcul.py` | calcule les repères « Passer l'intro », « Passer le récap » et générique de fin, la nuit, à très basse priorité |
| `media-reperes-nouveaux` | 10 min après le démarrage | `scripts/reperes/reperes-calcul.py` | repères des titres importés depuis le dernier passage, en nombre limité |
| `media-trailarr-ouvrir` / `media-trailarr-fermer` | 01:00 / 04:15 | `scripts/trailarr-fenetre.py` | ouvre puis referme la fenêtre de nuit où Trailarr télécharge les bandes-annonces |
| `media-trailarr-kodi` | 04:20, 14:00, 21:30 | `scripts/trailarr-kodi.py` | relie les bandes-annonces locales aux fiches Kodi |
| `media-trailers-maj` | dimanche 05:10 | `scripts/trailers-maj.sh` | reconstruit l'image `media-trailers` avec la dernière version de yt-dlp, la teste, puis bascule |
| `media-seance` | mercredi et jeudi 06:30 | `scripts/seance-semaine.sh` | compose la « séance de la semaine » (bandes-annonces des sorties) |
| `media-secours-index` | chaque heure à la 17e minute | `scripts/secours-index.py` | index des fiches Kodi vers le cache du débrideur, tiré par la box pour le mode secours (serveur éteint) |

### Surveillance, sauvegardes et ménage

| Minuterie | Quand | Script | Rôle |
|---|---|---|---|
| `media-controle-nuit` | chaque jour 06:25 | `scripts/controle-nuit.sh` | contrôle de bout en bout en lecture seule ; une seule notification s'il y a une anomalie, tuile sur Homepage |
| `media-bilan-matin` | chaque jour 07:30 | `scripts/bilan-matin.py` | bilan du matin : une notification sans son qui résume les 24 dernières heures (arrivées, remplacements, santé, ce qui est à trancher) ; un bilan par profil (sujets `media-<profil>`, « Ta semaine » le dimanche) quand `scripts/bilan-profils.py --appliquer` a été lancé |
| `media-arr-ntfy-nuit` | toutes les 30 min | `scripts/arr-ntfy-nuit.py` | heures calmes de Sonarr et Radarr : leurs messages vont au bilan de 23:00 à 07:30 |
| `media-disques-releve` | chaque jour 06:55 | `scripts/disques-veille.py` | relevé de l'espace libre des disques et tendance (jours avant le seuil) |
| `media-pwa-garde` | chaque jour 05:45 | `scripts/pwa-garde-nuit.py` | contrôle de la page dans deux navigateurs (tout est touchable, le retour marche), écritures simulées ; notification seulement en cas de défaut |
| `media-demandes-hote-etat` | toutes les minutes | `scripts/demandes-hote-etat.py` | publie pour la page le budget commun des indexeurs et l'interrupteur des heures calmes |
| `media-alertes` | chaque jour 09:00 | `scripts/bilan-media.sh` | alertes ciblées (services, disques, sauvegardes) |
| `media-bilan` | dimanche 10:00 | `scripts/bilan-media.sh` | bilan hebdomadaire par ntfy |
| `media-resume-hebdo` | dimanche 18:30 | `scripts/resume-hebdo.py` | résumé de la semaine (lecture seule de Radarr, Sonarr et Bazarr, aucune requête vers la box) |
| `media-pour-toi` | chaque jour 02:40 | `config/demandes/app/gouts.py` (par `docker exec` dans `media-demandes`) | calcule les goûts et les suggestions « Pour toi », sans recherche d'indexeur |
| `media-pour-toi-digest` | vendredi 18:30 | `config/demandes/app/gouts.py` | notification hebdomadaire des sorties susceptibles de plaire |
| `media-homepage-etat` | toutes les 10 min | `scripts/homepage-etat.py` | met à jour les tuiles d'état de Homepage |
| `media-integrite` | chaque jour 01:15 | `scripts/integrite-biblio.py` | contrôle d'intégrité des fichiers, faible priorité, en pause pendant une lecture ; résultats dans la page, Bilan > « Santé des fichiers » (rien n'est supprimé ni remplacé tout seul) |
| `media-sauvegarde` | chaque jour 04:30 | `scripts/sauvegarder-configs.sh` | archive chiffrée des configurations, copiée sur un second disque |
| `media-config-restauration` | chaque jour 04:50 | `scripts/config-restauration-test.py` | test de restauration à blanc de la dernière archive (en mémoire, rien n'est restauré) |
| `media-tests-nuit` | chaque jour 05:30 | `scripts/tests/tout-lancer.py` | tests de non-régression hors ligne, en bac à sable, avec de faux serveurs locaux |
| `media-restauration-essai` | mercredi 05:50 | `scripts/restauration-essai-complet.sh` | reconstruit la pile entière à partir de l'archive dans un bac isolé (sans port ni accès réseau), compare, puis supprime tout (voir [sauvegarde-et-restauration.md](sauvegarde-et-restauration.md)) |
| `media-box-sauvegarde` | dimanche 05:00, rattrapage chaque heure | `scripts/sauvegarde-box.sh` | sauvegarde de la box (réglages de Kodi, configuration, réseau), lecture seule côté box |
| `media-box-restauration` | lundi 06:40 | `scripts/box-restauration-test.py` | test de restauration à blanc de la dernière sauvegarde de la box |
| `media-nettoyage` | chaque jour 09:30 | `scripts/bilan-media.sh` | supprime les sauvegardes « avant modification » de plus de 30 jours |
| `media-tls-expiration` | lundi 08:00 | `scripts/tls-expiration.py` | rappel avant l'expiration du certificat HTTPS de la page |
| `media-ssd-usure` | lundi 08:30 | `scripts/ssd-usure.sh` | usure des SSD NVMe (smartctl), alerte au-delà d'un seuil |
| `media-journal-archive` | toutes les 5 min | `scripts/journal-archive.sh` | archive compressée du journal systemd (tenu en mémoire sur cette machine) |
| `media-garde-devnull` | toutes les 10 min | `scripts/garde-devnull.sh` | vérifie et répare les droits de `/dev/null`, garde une preuve, alerte |

### Module non publié

| Minuterie | Quand | Script | Rôle |
|---|---|---|---|
| `media-trident-hebdo` | dimanche 03:30 | `scripts/trident/trident-hebdo.py` | identifie et importe dans Radarr les films ajoutés à la main sur un disque d'archives, puis traite les doublons |
| `media-trident-kodi` | chaque jour 05:20 | `scripts/trident/trident-hebdo.py` | file d'attente des mises à jour ciblées de Kodi pour ces imports |
| `media-trident-corbeille` | chaque jour 05:05 | `scripts/trident/trident-corbeille.py` | corbeille des doublons, purge à 30 jours après un avertissement |

Les scripts de `scripts/trident/` ne sont pas dans cette copie : ils décrivent l'organisation d'un disque personnel. Les trois unités sont laissées pour montrer le principe ; elles échoueront si on les active telles quelles.

## Services sans minuterie

| Unité | Rôle |
|---|---|
| `media-stack.service` | démarre et arrête la pile (`docker compose -p media up -d --wait`) |
| `media-assistant.service` | relais local entre la page et le modèle de langage (Ollama) |
| `media-mobile-worker.service` | file des conversions « version allégée » demandées à la main (MP4 1080p, processeur seulement, une à la fois, quota disque) ; rien n'est converti sans demande |
| `media-tv-lg.service` | exécute les demandes de la page pour le téléviseur (déclenché par `media-tv-lg.path`) |
| `media-notifier-echec@.service` | notification ntfy d'échec, appelée par `OnFailure` |
| `media-journal-archive-arret.service` | dernière archive du journal à l'arrêt de la machine |
| `media-isolement.service` | pose une table nftables qui cloisonne le pont `br-media` ; son script (`media-isolement.sh`) n'est pas publié car il décrit des réseaux propres à l'installation d'origine |
| `media-ata5-veille.service` | correctif matériel propre à la machine d'origine (port SATA vide mis en veille) |

## Durcissement des unités

- **Bac à sable** : 44 services de cette copie ont un fichier `<unité>.service.d/durcissement-*.conf` posé par [`scripts/durcir-unite.sh`](../scripts/durcir-unite.sh) : système de fichiers en lecture seule sauf les chemins listés (`ReadWritePaths=`), `/home` et les dossiers d'autres services de la machine inaccessibles, `/tmp` privé, pas de nouveaux privilèges, noyau et cgroups protégés, appels système filtrés, et, sauf pour les unités qui appellent une API publique, réseau limité à la boucle locale, à l'adresse du serveur et au réseau Docker de la pile (`IPAddressAllow=` puis `IPAddressDeny=any`). Le script prend l'unité, les chemins en écriture et le type de réseau en arguments ; le retour consiste à supprimer le fichier puis `systemctl daemon-reload`.
- **Délai maximal et arrêts voulus** (fichiers `30-echecs-20261222.conf`) : un service `oneshot` n'a pas de délai par défaut, et un blocage figerait sa minuterie sans alerte : `TimeoutStartSec=` en pose un. Les scripts qui rendent leurs verrous quand systemd les arrête sortent avec le code 143 : `SuccessExitStatus=143` fait qu'un arrêt voulu n'envoie plus d'alerte, alors qu'un dépassement du délai en envoie toujours une.
- **Journal sobre** : les lignes d'information répétitives ne sont plus écrites dans le journal système ; les contrôles qui en dépendaient lisent désormais le rapport du script.
- **Ce qui manque encore** (relevé du 24/12/2026 sur la machine d'origine) : 81 des 82 services tournent en root ; 55 ont un système de fichiers en lecture seule (`ProtectSystem=strict`), les 27 autres pas encore, dont des tâches qui parlent à la box chaque minute. Le passage sous un utilisateur sans droits est prévu, pas fait.
- **Vérification** : chaque unité durcie a été lancée au moins une fois sous son bac à sable dans l'installation d'origine ; le contrôle du matin compare les unités installées avec celles du dépôt et signale toute unité `media-*` en échec.

Quelques dossiers `.service.d/` (par exemple ceux de `media-kodi-biblio` et `media-kodi-rattrapage`) appartiennent à des unités qui ne sont pas encore dans cette copie (les cinq unités non versionnées citées en haut de page).
