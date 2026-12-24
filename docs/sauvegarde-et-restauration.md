# Sauvegardes, essais de restauration et contrôles de nuit

Une sauvegarde qu'on n'a jamais relue ne prouve rien. L'installation d'origine enchaîne donc chaque nuit : sauvegarde, relecture de l'archive, tests hors ligne, puis un contrôle de bout en bout le matin. Une fois par semaine, la pile entière est reconstruite à partir de l'archive dans un bac isolé.

## Le déroulé d'une nuit

| Heure | Unité | Ce qui se passe |
|---|---|---|
| 04:30 | `media-sauvegarde` | archive chiffrée des configurations ([`scripts/sauvegarder-configs.sh`](../scripts/sauvegarder-configs.sh)), copiée sur un second disque |
| 04:50 | `media-config-restauration` | relecture de la dernière archive en mémoire : déchiffrement, empreintes, ouverture des bases ([`scripts/config-restauration-test.py`](../scripts/config-restauration-test.py)) ; rien n'est restauré |
| 05:30 | `media-tests-nuit` | tests de non-régression hors ligne ([`scripts/tests/tout-lancer.py`](../scripts/tests/tout-lancer.py)) |
| 05:50, le mercredi | `media-restauration-essai` | essai de restauration complet dans un bac isolé (voir plus bas) |
| 06:25 | `media-controle-nuit` | contrôle de bout en bout en lecture seule ([`scripts/controle-nuit.sh`](../scripts/controle-nuit.sh)) |

La box a sa propre sauvegarde (`media-box-sauvegarde`, le dimanche, réglages de Kodi et configuration du système) et son test à blanc (`media-box-restauration`, le lundi) : voir [automatisations.md](automatisations.md).

## Tests de la nuit

`tout-lancer.py --lancer` exécute une série de bancs d'essai qui ne parlent qu'à de faux serveurs locaux : faux Kodi, faux Radarr et Sonarr, faux téléviseur, fausses bases de Prowlarr. Exemples : [`scripts/tests/vus-tests.py`](../scripts/tests/vus-tests.py), [`scripts/tests/pwa-routes-tests.py`](../scripts/tests/pwa-routes-tests.py), [`scripts/tests/repli-series-test.py`](../scripts/tests/repli-series-test.py), [`scripts/tests/remplacements-langue-test.py`](../scripts/tests/remplacements-langue-test.py), [`scripts/tests/tv-lg-tests.py`](../scripts/tests/tv-lg-tests.py), le banc du rapatriement ([`scripts/tests/rapatriement/`](../scripts/tests/rapatriement/)). La nuit du 24/12/2026, 33 séries ont tourné, toutes vertes, en 13 minutes environ.

Depuis le 24/12/2026, un banc couvre aussi les cas limites des fonctions qui suppriment ou déplacent (verrous, corbeille et doublons du disque d'archives : disque absent, arrêt au milieu). Ce que ces tests ne prouvent pas : le comportement face à la vraie box, au vrai débrideur et aux vrais indexeurs, puisqu'ils ne parlent qu'à des imitations. Une tuile verte dit donc « rien de ce qui est testé n'a régressé », pas « tout marche ».

L'unité [`scripts/media-tests-nuit.service`](../scripts/media-tests-nuit.service) les enferme dans un bac à sable systemd : système de fichiers en lecture seule sauf le dossier des résultats, `/tmp` privé, réseau limité à la boucle locale (`IPAddressAllow=localhost`, `IPAddressDeny=any`). Une notification ntfy part seulement quand le résultat passe au rouge ou revient au vert ; une tuile Homepage donne l'état.

## Contrôle du matin

[`scripts/controle-nuit.sh`](../scripts/controle-nuit.sh) (moteur : [`scripts/controle-nuit.py`](../scripts/controle-nuit.py)) vérifie, en lecture seule, une quarantaine de points : conteneurs sains (19 attendus), unités `media-*` en échec, résultat des sauvegardes et des tests, verrou de la box tenu trop longtemps, cohérence entre les unités installées et celles du dépôt, rapports des tâches de nuit, fichiers modifiés et non enregistrés depuis plus de 48 h. Il envoie une seule notification s'il trouve une anomalie et met à jour une tuile de Homepage (vert, orange « à voir », rouge). `--simuler` affiche le résultat sans rien envoyer.

## Essai de restauration complet (hebdomadaire)

[`scripts/restauration-essai-complet.sh`](../scripts/restauration-essai-complet.sh) (moteur : [`scripts/restauration-essai.py`](../scripts/restauration-essai.py)) répond à la question « si la machine meurt, est-ce que l'archive suffit ? » :

1. relevé des conteneurs réels et de leurs chiffres (nombre de films, de séries, de profils, d'indexeurs, de demandes, de notes, de tuiles…), en lecture seule ;
2. contrôle d'empreinte, déchiffrement en flux et extraction de la dernière archive dans un dossier dédié ;
3. copie de `compose.yaml` transformée : autre nom de projet, **aucun port publié**, réseau Docker **interne sans passerelle**, montages de la bibliothèque et du débrideur remplacés par des dossiers vides en lecture seule, pas de FUSE, aucune image tirée ; le script refuse de continuer si une de ces règles n'est pas tenue ;
4. démarrage de la copie, puis mêmes mesures depuis une sonde branchée sur le réseau interne ; preuve d'isolement (adresses publiques injoignables, noms publics non résolus) ;
5. comparaison avec la pile réelle, arrêt et suppression de la copie, contrôle qu'il ne reste ni conteneur, ni réseau, ni volume, ni dossier ;
6. nouveau relevé des conteneurs réels : ils doivent être identiques (mêmes identifiants, même heure de démarrage).

Commandes : `--simuler` (contrôles préalables, rien n'est écrit), `--lancer` (environ 3 minutes), `--lancer --garder` (laisse la copie démarrée, sans port), `--nettoyer`.

Ce qui a été vérifié dans l'installation d'origine (22 et 23/12/2026) : à partir d'une archive fraîche, la copie démarre en 37 à 42 s et retrouve les mêmes chiffres que la pile réelle pour Radarr, Sonarr, Prowlarr, Bazarr, Ombi, la page « Mes demandes », ntfy, Homepage, Cleanuparr et Samba. Recyclarr ne démarre pas sans accès à Internet : c'est attendu. Une archive de plus de quelques heures peut manquer des changements récents ; l'essai le montre en comparant les chiffres.

Ce qui n'a pas été vérifié : une reconstruction sur une machine neuve (estimée à 1 h 30 à 2 h de travail, non chronométrée).

## À prévoir soi-même

- **La clé de chiffrement des archives** (`secrets/sauvegarde-config.cle`) doit exister ailleurs que sur le disque de la machine : sans elle, les archives sont illisibles après une panne de ce disque.
- **Une copie hors de la machine** : la pile publiée ne copie les archives que sur un second disque local. Les scripts de copie hors site de l'installation d'origine ne sont pas publiés.
- **La bibliothèque elle-même** n'est pas sauvegardée par ces scripts : les liens vers le débrideur se recréent à partir de Radarr et Sonarr, les fichiers gardés sur le disque, non.
