# Architecture

La pile tourne sur une seule machine Linux : une pile Docker Compose (projet `media`, fichier [`compose.yaml`](../compose.yaml)) et des unités systemd pour l'entretien ([`scripts/`](../scripts/)). La télé est une box CoreELEC avec Kodi, pilotée depuis le serveur par SSH et JSON-RPC.

## Vue d'ensemble

```mermaid
flowchart LR
    subgraph Clients
        tel["Téléphone / PC<br/>PWA Mes demandes"]
        tv["Box CoreELEC<br/>Kodi + add-ons maison"]
    end

    subgraph Serveur["Serveur (Docker Compose, réseau media-net)"]
        porte["porte<br/>ports 8480 / 8484, fichiers"]
        demandes["demandes<br/>page, API, assistant"]
        ombi["Ombi"]
        radarr["Radarr"]
        sonarr["Sonarr"]
        prowlarr["Prowlarr"]
        byparr["Byparr"]
        decypharr["Decypharr<br/>client torrent émulé + rclone"]
        bazarr["Bazarr"]
        stream["stream<br/>lecture de secours"]
        trailers["trailers / Trailarr"]
        mobile["mobile-flux<br/>HLS à la volée"]
        samba["Samba"]
        notif["ntfy"]
        home["Homepage"]
    end

    biblio[("Bibliothèque<br/>movies/ tv/<br/>liens symboliques")]
    debrid(("Débrideur"))
    idx(("Indexeurs"))
    ollama["Ollama<br/>(hôte, via relais)"]
    timers["Minuteries systemd<br/>qualité, langues, repères,<br/>sauvegardes, contrôles"]

    tel --> porte
    porte --> demandes
    porte --> biblio
    tel --> ombi
    tv -->|"API à jeton"| porte
    tv -->|"SMB"| samba
    tv -->|"secours"| stream
    demandes --> radarr
    demandes --> sonarr
    demandes -.-> ollama
    ombi --> radarr
    ombi --> sonarr
    radarr --> prowlarr
    sonarr --> prowlarr
    prowlarr --> idx
    prowlarr -.-> byparr
    radarr --> decypharr
    sonarr --> decypharr
    decypharr --> debrid
    decypharr --> biblio
    stream --> prowlarr
    stream --> debrid
    bazarr --> radarr
    bazarr --> sonarr
    samba --> biblio
    mobile --> biblio
    radarr -->|"webhooks"| demandes
    sonarr -->|"webhooks"| demandes
    demandes --> notif
    timers --> radarr
    timers --> sonarr
    timers --> bazarr
    timers -->|"SSH, JSON-RPC"| tv
    timers -.->|"Wake-on-LAN, webOS"| tele["Téléviseur"]
```

Le conteneur `porte` est le seul point d'entrée de la page : il relaie les requêtes vers `demandes` et envoie lui-même les fichiers lus sur le téléphone, ce qui permet de redémarrer la page sans couper une lecture (voir [telephone.md](telephone.md)). Le téléviseur est piloté depuis l'hôte, pas depuis un conteneur (voir [box-kodi.md](box-kodi.md)).

## Le trajet d'une demande

1. Une demande part de la page « Mes demandes », d'Ombi, ou de Kodi (add-on `script.demande.media` depuis une fiche TMDb Helper). Elle arrive dans Radarr (films) ou Sonarr (séries) avec un profil de qualité choisi selon le type de titre (voir [qualite-et-langues.md](qualite-et-langues.md)).
2. Radarr ou Sonarr interrogent Prowlarr, qui interroge les indexeurs. Byparr sert de proxy anti-Cloudflare ; Prowlarr ne s'en sert que pour les indexeurs qui portent son étiquette.
3. La version retenue est envoyée à Decypharr, qui se présente comme un client qBittorrent mais transmet le torrent au débrideur. Le contenu du débrideur est monté par rclone (montage FUSE `DEBRID_MOUNT`) et Decypharr crée des liens symboliques dans la bibliothèque : le fichier n'est pas copié sur le disque.
4. Radarr ou Sonarr importent le lien et appellent le webhook de `demandes`, qui envoie une notification ntfy (avec l'affiche) et, si personne ne regarde, une notification discrète dans Kodi.
5. La box lit la bibliothèque par Samba. Bazarr complète les sous-titres.
6. Si l'on veut une copie locale, « Garder sur le disque » ([`scripts/rapatrier.py`](../scripts/rapatrier.py)) remplace le lien par une copie identique à l'octet, vérifiée, un titre à la fois. Pour une série rangée sur un disque local, chaque épisode est copié sur ce disque au même chemin que le lien qu'il remplace ; l'état vu et le point de reprise dans Kodi ne changent pas.

Sans passer par la bibliothèque, le service `stream` ([`config/stream/app/serveur.py`](../config/stream/app/serveur.py)) cherche une version déjà en cache chez le débrideur et renvoie un lien direct : c'est la lecture « en streaming » proposée par la page et la lecture de secours de la box.

## Services de `compose.yaml`

| Service | Image | Port publié | Rôle | Code ou configuration dans ce dépôt |
|---|---|---|---|---|
| `decypharr` | cy01/blackhole | 8282 | client torrent émulé, débrideur, montage rclone | aucune (configuration créée par l'application) |
| `prowlarr` | linuxserver/prowlarr | 9696 | indexeurs | liaisons : [`scripts/10-relier.py`](../scripts/10-relier.py) |
| `byparr` | byparr | 8191 (local) | proxy anti-Cloudflare | aucune |
| `radarr`, `sonarr` | linuxserver | 7878, 8989 | films, séries | liaisons : [`scripts/10-relier.py`](../scripts/10-relier.py) ; profils : [`config/recyclarr/`](../config/recyclarr/) |
| `recyclarr` | recyclarr | aucun | profils de qualité et formats personnalisés | [`config/recyclarr/`](../config/recyclarr/) |
| `bazarr` | linuxserver/bazarr | 6767 | sous-titres | réglé par [`scripts/bazarr-profil-audio.py`](../scripts/bazarr-profil-audio.py) et voisins |
| `cleanuparr` | cleanuparr | 11011 | nettoyage des files d'attente bloquées | aucune |
| `ombi` | linuxserver/ombi | 3579 | portail de demandes | [`config/ombi-init/`](../config/ombi-init/), thème : [`scripts/ombi-theme.css`](../scripts/ombi-theme.css) |
| `trailarr` | trailarr | 7889 | bandes-annonces locales (fenêtre de nuit) | [`scripts/trailarr-fenetre.py`](../scripts/trailarr-fenetre.py) |
| `trailers` | image locale `media-trailers` | 8485 | bandes-annonces à la demande (yt-dlp) | [`config/trailers/`](../config/trailers/) (code et Dockerfile) |
| `demandes` | python alpine | aucun (derrière `porte`) | page « Mes demandes », API de la box, webhooks | [`config/demandes/app/`](../config/demandes/app/) |
| `porte` | python alpine | 8480, 8484 (HTTPS) | point d'entrée de la page : relais des requêtes, envoi des fichiers, attente pendant un redémarrage de `demandes` | [`config/porte/app/`](../config/porte/app/) |
| `stream` | python alpine | 8481 | lecture en streaming depuis le débrideur | [`config/stream/app/`](../config/stream/app/) |
| `mobile-flux` | image locale `media-dovi:1` | aucun | remux HLS pour le téléphone | [`scripts/mobile/`](../scripts/mobile/) |
| `samba` | crazymax/samba | 445 | partage en lecture seule de la bibliothèque vers la box | modèle : [`config/samba/config.yml.exemple`](../config/samba/config.yml.exemple) (le vrai fichier contient un mot de passe) |
| `homepage` | gethomepage | 3010 | tableau de bord | [`config/homepage/`](../config/homepage/) |
| `ntfy` | ntfy | 2586 | notifications | aucune |
| `diun` | crazymax/diun | aucun | alerte quand une image a une nouvelle version | liste générée par [`scripts/diun-preparer.py`](../scripts/diun-preparer.py) |

Les deux images locales se construisent depuis [`config/trailers/build/Dockerfile`](../config/trailers/build/Dockerfile) (Python, ffmpeg, yt-dlp) : `media-trailers:actuel` par [`scripts/trailers-maj.sh`](../scripts/trailers-maj.sh), et `media-dovi:1` est une étiquette posée sur la même image.

## Réseau

- Les ports ne sont publiés que sur l'adresse du serveur dans le réseau local (`LAN_IP`) et sur `127.0.0.1`, jamais sur `0.0.0.0`.
- Les conteneurs partagent un pont dédié (`media-net`, `br-media`, sous-réseau fixe), avec des DNS publics explicites.
- Prowlarr, Radarr et Sonarr exigent une connexion même depuis le réseau local. La page « Mes demandes » n'en demande pas depuis le réseau local, mais en demande une depuis ailleurs ; ses routes d'écriture ont un contrôle anti-CSRF.
- Les services maison (`demandes`, `porte`, `stream`, `trailers`) n'utilisent que la bibliothèque standard de Python : aucun paquet tiers à installer.
- L'adresse réelle du client arrive à `demandes` dans un en-tête signé par `porte` (HMAC) ; un en-tête de ce nom venu de l'extérieur est retiré.

## Stockage

| Emplacement (installation d'origine) | Contenu |
|---|---|
| `/srv/media-stack` | ce dépôt, plus `secrets/`, `config/*/data/`, `cache/`, `sauvegardes/` et `plan/` (rapports produits par les scripts) |
| `LIBRARY_ROOT` (`/srv/media/library`) | bibliothèque : `movies/`, `tv/`, liens de Decypharr, copies gardées |
| `DEBRID_MOUNT` (`/srv/media/debrid`) | montage FUSE du débrideur, propagé aux conteneurs (`rshared`) |
| `/srv/media/trident` | disque d'archives personnel, monté en lecture pour Radarr, Sonarr et Samba |
| `/srv/media/mobile` | versions mobiles converties, segments HLS |

## Ressources et durcissement

- Tous les conteneurs : `no-new-privileges`, limite de processus, journaux plafonnés, poids CPU bas. Ils sont placés dans une tranche systemd dédiée ([`scripts/media.slice`](../scripts/media.slice), installée par [`scripts/media-slice.sh`](../scripts/media-slice.sh)) pour passer après le reste de la machine en cas de saturation.
- Les conteneurs maison (`demandes`, `porte`, `stream`, `mobile-flux`, `trailers`) tournent avec l'uid de l'utilisateur `media`, système de fichiers en lecture seule, sans capacités, avec un `/tmp` en mémoire. Les autres conteneurs ont `cap_drop: ALL` plus les seules capacités dont leur image a besoin.
- Les unités systemd ont un bac à sable (dossiers `*.service.d/durcissement-*.conf` : chemins en écriture listés, adresses IP autorisées) posé par [`scripts/durcir-unite.sh`](../scripts/durcir-unite.sh), et une alerte ntfy en cas d'échec ([`scripts/media-notifier-echec@.service`](../scripts/media-notifier-echec@.service)).
- L'assistant n'a pas d'accès direct au modèle de langage : `demandes` parle à un relais local ([`scripts/media-assistant-relais.py`](../scripts/media-assistant-relais.py), unité `media-assistant.service`) par une socket UNIX ; le relais refuse quand le GPU est occupé par autre chose.
