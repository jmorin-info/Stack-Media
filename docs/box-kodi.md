# La box Kodi

Côté télé : une Ugoos AM6B+ sous CoreELEC 21 (Kodi 21), avec l'habillage Arctic Fuse 3 et l'add-on TMDb Helper. Tout ce qui est posé sur la box est dans [`box/kit/`](../box/kit/) ; les outils qui la pilotent depuis le serveur sont dans [`scripts/`](../scripts/) (noms en `kodi-*`, `box-*`, `af3-*`) et [`outils/box/`](../outils/box/).

**Pas de capture de la box ici.** Les captures publiées jusqu'au 23/12/2026 montraient l'interface d'avant l'épuration et un historique de visionnage réel : elles ont été retirées le 24/12/2026. L'interface épurée (voir plus bas) a été posée sans écran et n'a encore été vue par personne ; elle sera photographiée après vérification sur un vrai téléviseur, avec une médiathèque de démonstration.

## Principes

- **Le serveur pilote.** Les changements sur la box partent de scripts du serveur, par SSH ([`outils/box/kodi-rssh.sh`](../outils/box/kodi-rssh.sh)) et par l'API JSON-RPC de Kodi ([`outils/box/kodi-rpc.py`](../outils/box/kodi-rpc.py)).
- **Jamais pendant une lecture.** Avant d'écrire, un script vérifie qu'aucun lecteur n'est actif et que la box est inactive depuis un moment, puis prend le verrou `KODI-VERROU`. Sinon il reporte.
- **Patchs à marqueurs.** Les modifications de l'habillage et des add-ons tiers sont des patchs idempotents, délimités par des marqueurs : appliquer deux fois revient à appliquer une fois, et chaque patch a un retour octet pour octet. [`scripts/af3-patchs.sh`](../scripts/af3-patchs.sh) `--verifier` contrôle qu'ils sont tous en place (après une mise à jour de l'habillage, par exemple), `--appliquer` les repose, `--retour` les retire. Les mises à jour automatiques d'Arctic Fuse 3 et de TMDb Helper sont gelées pour que les patchs ne soient pas écrasés en silence.
- **Sauvegarde avant tout changement**, sur la box et sur le serveur, et sauvegarde hebdomadaire testée par une restauration à blanc (voir [automatisations.md](automatisations.md)).

## Contenu du kit

### Add-ons maison

| Dossier | Rôle |
|---|---|
| [`plugin.video.mes.demandes`](../box/kit/plugin.video.mes.demandes/) | suivre ses demandes et supprimer un titre de la médiathèque |
| [`plugin.video.mes.suggestions`](../box/kit/plugin.video.mes.suggestions/) | rangées « disponibles », « bientôt », « recommandés » et badges de disponibilité |
| [`script.demande.media`](../box/kit/script.demande.media/) | demander un film ou une série depuis une fiche TMDb Helper |
| [`plugin.video.bandes.annonces`](../box/kit/plugin.video.bandes.annonces/) | bandes-annonces des titres hors bibliothèque, servies par le conteneur `trailers` |
| [`plugin.video.stream.alldebrid`](../box/kit/plugin.video.stream.alldebrid/) | lecture de secours en streaming depuis le débrideur, y compris quand le serveur est éteint |
| [`service.reperes.saut`](../box/kit/service.reperes.saut/) | boutons « Passer l'intro », « Passer le récap », « Épisode suivant » et « Film suivant » |
| [`script.infos.techniques`](../box/kit/script.infos.techniques/) | panneau « Infos techniques » pendant la lecture (fichier, vidéo, audio, sous-titres, HDMI) |
| [`service.seance.cinema`](../box/kit/service.seance.cinema/), [`script.seance.lancer`](../box/kit/script.seance.lancer/) | « comme au cinéma » : bandes-annonces de la semaine, puis le film |

### Habillage et réglages

| Dossier | Rôle |
|---|---|
| [`af3-patchs/`](../box/kit/af3-patchs/), [`skin-*`](../box/kit/), [`v3-logos/`](../box/kit/v3-logos/), [`focus-retour/`](../box/kit/focus-retour/), [`ba-plein-ecran/`](../box/kit/ba-plein-ecran/), [`menu-actions/`](../box/kit/menu-actions/) | patchs d'Arctic Fuse 3 : rangée « Mes demandes », badges de disponibilité, provenance (débrideur ou disque), traduction française complète, logos de studios, focus au retour de lecture, menu d'actions |
| [`design-v3/`](../box/kit/design-v3/) | thème « salle de cinéma » préparé pour l'accueil, avec son guide de pose |
| [`tmdbh-fr/`](../box/kit/tmdbh-fr/) | correctif de TMDb Helper pour l'affichage en français |
| [`v2-accueil/`](../box/kit/v2-accueil/), [`am6b-ux/`](../box/kit/am6b-ux/), [`playlists/`](../box/kit/playlists/) | rangées de l'accueil (listes intelligentes `.xsp`, widgets) |
| [`profil-enfants/`](../box/kit/profil-enfants/) | construit un profil Kodi « Enfants » à partir du profil principal |
| [`service.qui.regarde/`](../box/kit/service.qui.regarde/), [`qui-regarde/`](../box/kit/qui-regarde/) | « Qui regarde ? » : à l'allumage (et touche F7), choix de la personne parmi les profils du foyer de la page ; les rangées « Pour toi », « Ma liste », « Reprendre » la suivent et son prénom s'affiche avant l'heure. Ne change jamais de profil Kodi. Option `QUI_REGARDE` du kit de la box |
| [`uisounds-maison/`](../box/kit/uisounds-maison/) | sons d'interface fabriqués par synthèse |
| [`flirc/`](../box/kit/flirc/) | correspondance des touches d'une télécommande Flirc (récepteur USB vu comme un clavier) |
| [`advancedsettings.xml`](../box/kit/advancedsettings.xml) | cache et lecture réseau |

Les polices `polices-cjk/*.ttf` (affichage des titres japonais, chinois et coréens) ne sont pas publiées à cause de leur poids : [`af3-patchs/polices-cjk/construire.py`](../box/kit/af3-patchs/polices-cjk/construire.py) les reconstruit à partir des polices de l'habillage.

### Services système de la box

Sur la box ne tournent que quelques services légers :

| Dossier | Rôle |
|---|---|
| [`wifi-watch/`](../box/kit/wifi-watch/) | garde le Wi-Fi préféré connecté après une mise en veille |
| [`hdmi-garde/`](../box/kit/hdmi-garde/) | répare l'écran noir à l'allumage du téléviseur |
| [`usb-bibliotheque/`](../box/kit/usb-bibliotheque/) | ajoute à la bibliothèque tout disque USB branché sur la box |
| [`kodi-service/`](../box/kit/kodi-service/) | arrêt propre de Kodi (réglages enregistrés) |
| [`secours/`](../box/kit/secours/) | mode secours : si le serveur ne répond pas, le bouton Lecture passe par le débrideur ; l'add-on de secours tire du serveur, quand il est allumé, l'index des titres disponibles |

### Ajouts du 22/12/2026

| Dossier | Rôle |
|---|---|
| [`episode-suivant/`](../box/kit/episode-suivant/) | touches « suivant » du clavier (la télécommande Flirc est vue comme un clavier) : épisode suivant pendant un épisode, comportement normal pendant un film |
| [`design-tv/`](../box/kit/design-tv/) | patchs de l'interface épurée (voir plus bas) et réglages de l'habillage avant / après |
| [`bouton-marche/`](../box/kit/bouton-marche/) | le bouton marche de la télécommande ne met plus la box en veille (le Wi-Fi ne revenait pas après la veille) |

## Enchaînement des épisodes

Constat de départ : lancé depuis la fiche TMDb Helper, un épisode remplissait la liste de lecture avec le reste de la saison selon TMDb, y compris des épisodes absents de la médiathèque ; la fenêtre « Épisode suivant » d'Up Next était alors incohérente. Ce qui est posé :

- l'add-on [`service.reperes.saut`](../box/kit/service.reperes.saut/) retire de la liste de lecture les éléments ajoutés par TMDb Helper, calcule la suite sur la médiathèque (épisode suivant, sinon premier épisode de la saison suivante, jamais par-dessus un épisode manquant) et la donne à Up Next par son intégration officielle ; la fenêtre s'ouvre au début du générique quand un repère existe ;
- pas de suite : une notification dit pourquoi (dernier épisode disponible avec la date du prochain, dernier épisode de la série, épisode manquant) ;
- le fichier suivant est lu à l'avance quelques minutes avant la fin, pour réveiller le disque ou ouvrir le lien du débrideur ;
- un choix de piste audio ou de sous-titres fait à la main est reposé sur l'épisode suivant de la même série ;
- le bouton « suivant » de la barre de lecture (patch `OSD-SUIVANT` de [`scripts/af3-patchs.sh`](../scripts/af3-patchs.sh)) et les touches du clavier vont à l'épisode suivant.

TMDb Helper n'est pas modifié. Pose et retour : [`scripts/box-episodes-20261222.sh`](../scripts/box-episodes-20261222.sh) (`--verifier`, `--simuler`, `--appliquer`, `--retour`). Testé hors ligne ([`scripts/tests/episode-suivant-test.py`](../scripts/tests/episode-suivant-test.py)) et posé sur la box ; **pas encore vu à l'écran** (téléviseur éteint pendant la pose).

## Interface épurée

Le 22/12/2026, l'interface de Kodi a été rapprochée de la page « Mes demandes » (mêmes mots, moins d'éléments) par [`scripts/design-tv-20261222.sh`](../scripts/design-tv-20261222.sh), en sept lots indépendants :

| Lot | Changement |
|---|---|
| `reglages` | plus de logo de studio, une seule note (IMDb), plus de logos audio ni d'étoiles |
| `accueil` | 8 rangées au lieu de 15 (Reprendre, Demandes en cours, Arrivés récemment, Nouveaux épisodes, Ma liste, À voir maintenant, Pour toi, Séance de la semaine) ; les rangées thématiques passent dans « Films » ; focus sur « Reprendre » au démarrage |
| `barre` | barre du haut : Films, Séries, Ma liste, Demandes |
| `libelles` | titre de ce qu'on regarde dans la barre de lecture, temps plus grand, indices et compteurs inutiles masqués |
| `osdalign` | alignement des boutons de lecture |
| `pastilles` | sur les affiches, une pastille seulement pour une exception (« Au cinéma », « Bientôt », « À demander ») |
| `fiche` | un vrai bouton « Lire » ou « Reprendre », puis Bande-annonce, Noter, Plus |

Chaque lot est un patch à marqueurs avec un retour octet pour octet (`--retour LOT` ou `--retour tout`). **Ces lots ont été posés sans image** (téléviseur débranché) : le mode `--appliquer --sans-ecran` remplace la capture d'écran par des contrôles sans image (XML valide, journal de Kodi sans nouvelle erreur, fenêtres et focus relus par JSON-RPC, mémoire). Le rendu réel n'a pas été regardé ; en cas de défaut visible, `--retour LOT` le retire. Mesure faite avant la pose : les 8 rangées gardées chargent 43 % moins d'éléments que les 15 d'avant ; la mesure après n'a pas été faite.

## Le téléviseur : allumer et éteindre par le réseau

L'installation d'origine pilote aussi le téléviseur (un LG sous webOS), sans HDMI-CEC :

- **Éteindre** : commande webOS envoyée par le réseau local (WebSocket sécurisé, clé d'appairage acceptée une fois à l'écran). Refusé si une lecture est en cours sur la box (pause comprise), sauf confirmation.
- **Allumer** : paquet Wake-on-LAN vers l'adresse matérielle du téléviseur (l'API webOS n'a pas de commande « allumer »). Le réveil par le réseau doit être activé dans les réglages du téléviseur.
- **Extinction programmée** : dans 30 min, dans 1 h, ou à la fin de la lecture (la lecture est mise en pause, puis le téléviseur s'éteint).
- **Extinction automatique** (filet de sécurité, minuterie `media-tv-veille`, toutes les 10 min) : seulement si le téléviseur est allumé sur l'entrée de la box, sans lecture ni pause, box inactive depuis 30 min et verrou de la box libre ; jamais sur une autre entrée. Une notification le signale.

Depuis la page : en haut de la télécommande (voir [pwa.md](pwa.md)), un bouton Allumer / Éteindre et un bouton de minuterie ; « Lire sur la TV » propose d'allumer d'abord. La page ne parle pas au téléviseur : elle dépose une demande, traitée sur l'hôte par [`scripts/tv-lg.py`](../scripts/tv-lg.py) (unités `media-tv-lg.path` et `media-tv-lg.service`), parce qu'un paquet de diffusion ne sort pas d'un conteneur ponté.

Fichiers : [`scripts/tv-lg.py`](../scripts/tv-lg.py), [`scripts/tv-lg-reglages.py`](../scripts/tv-lg-reglages.py) (client webOS et appairage), [`scripts/tv-lg-installer.sh`](../scripts/tv-lg-installer.sh) (`--simuler`, `--appliquer`, `--retour`). Environnement Python dédié `outils/venv-tv-lg` (paquets `bscpylgtv` et `websockets`, voir [installation.md](installation.md)). Adresse IP et adresse matérielle du téléviseur : variables `TV_LG_IP` et `TV_LG_MAC` (les valeurs par défaut du code sont des exemples).

**État vérifié** : testé hors ligne avec un faux téléviseur webOS et un faux Kodi ([`scripts/tests/tv-lg-tests.py`](../scripts/tests/tv-lg-tests.py), [`scripts/tests/tvlg-pwa-tests.py`](../scripts/tests/tvlg-pwa-tests.py)) et dans la page avec des requêtes simulées. **Non prouvé sur le vrai téléviseur** : l'allumage par Wake-on-LAN (dépend des réglages du téléviseur et de sa liaison réseau en veille) et l'extinction sous la version de webOS de l'installation d'origine ; l'essai complet (`tv-lg.py essai-complet`) reste à faire téléviseur allumé.

## Mise en place, dans l'ordre

1. Box sous CoreELEC avec SSH activé ; Arctic Fuse 3, TMDb Helper et leurs dépendances installés depuis leurs dépôts. Les versions attendues par les patchs sont dans [`box/kit/af3-patchs/versions-attendues.txt`](../box/kit/af3-patchs/versions-attendues.txt) et vérifiées par `af3-patchs.sh --verifier`.
2. `COREELEC_HOST` et `COREELEC_PASSWORD` dans `secrets/media.env`, `KODI_WEB_USER`, `KODI_WEB_PASSWORD` et `SAMBA_USER` dans `secrets/apps.env`, mot de passe Samba dans `secrets/samba_kodi_password`.
3. [`scripts/kodi-appliquer.sh`](../scripts/kodi-appliquer.sh) `--simuler`, puis `--appliquer` : sauvegarde, sources Samba, scrapers, serveur web de Kodi, réglages de cache, contrôle. `--retour` restaure la sauvegarde.
4. [`scripts/af3-patchs.sh`](../scripts/af3-patchs.sh) `--verifier`, puis `--appliquer`.
5. Les scripts d'installation des éléments optionnels : [`scripts/secours-box.sh`](../scripts/secours-box.sh), [`scripts/box-hdmi-garde.sh`](../scripts/box-hdmi-garde.sh), [`scripts/box-telemetrie-installer.sh`](../scripts/box-telemetrie-installer.sh), [`scripts/ecran-noir-installer.sh`](../scripts/ecran-noir-installer.sh), [`scripts/reperes-installer.sh`](../scripts/reperes-installer.sh), [`scripts/box-episodes-20261222.sh`](../scripts/box-episodes-20261222.sh), [`scripts/design-tv-20261222.sh`](../scripts/design-tv-20261222.sh), [`scripts/box-bouton-marche.sh`](../scripts/box-bouton-marche.sh), [`scripts/tv-lg-installer.sh`](../scripts/tv-lg-installer.sh), `box/kit/usb-bibliotheque/installer.sh`. Tous ont un mode `--simuler`.
6. Les minuteries de la box côté serveur (sauvegarde, télémétrie, chien de garde, nettoyage ciblé) : voir [automatisations.md](automatisations.md).

Les scripts cherchent le kit sous `plan/am6b/kit/` (son emplacement dans le dépôt d'origine) : après un clonage, créer le lien `mkdir -p plan/am6b && ln -s ../../box/kit plan/am6b/kit`.
