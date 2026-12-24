# Mise en route

Ce dépôt est la copie d'une installation réelle, pas un paquet. Ce guide dit dans quel ordre la remonter et ce qu'il faut adapter. Chaque script cité a un mode `--simuler` : le lancer d'abord, lire ce qu'il ferait, puis `--appliquer`.

## Installer avec le kit (le plus simple)

Le dossier [`installation/`](../installation/LISEZMOI.md) fait tout ce qui suit sans intervention : paquets, Docker, utilisateur `media`, arborescence, adaptation des chemins et des adresses à la maison, secrets internes, démarrage, liaisons par API, minuteries, première sauvegarde et auto-contrôle ; puis le kit de la box. Guide pas à pas : [installation/LISEZMOI.md](../installation/LISEZMOI.md) ; ce qui change d'une machine à l'autre (Pi 4, PC, Windows) : [installation/PORTABILITE.md](../installation/PORTABILITE.md).

Prouvé à partir de cette copie publique : installation complète sur un Raspberry Pi 4 émulé (Raspberry Pi OS Lite 64 bits vierge) et dans une machine virtuelle Debian 13 vierge réglée comme un Pi 4 de 4 Go (auto-contrôle vert), mise à jour vers la version suivante, retour arrière, désinstallation ; kit de la box contre un faux boîtier CoreELEC. Non prouvé : vrai Raspberry Pi, vrai Windows, vraie box, vrai débrideur, vrais indexeurs. Un auto-contrôle vert veut dire que la pile tourne ; sans abonnement à un débrideur et sans indexeur, aucun film n'arrive.

La suite de cette page décrit la mise en route **à la main**, pour qui veut comprendre ou adapter chaque étape.

## Ce qui est propre à l'installation d'origine

À relire et adapter avant de lancer quoi que ce soit :

- **Chemins en dur** : `/srv/media-stack` (ce dépôt), `/srv/media/library` (bibliothèque), `/srv/media/debrid` (montage du débrideur), `/srv/media/trident` (disque d'archives), `/srv/media/mobile`. Ils apparaissent dans `compose.yaml`, dans les unités systemd et dans de nombreux scripts. Le plus simple est de garder les mêmes chemins.
- **Adresses du réseau local** : `10.0.0.x` (serveur, box, passerelle), écrites dans des scripts, des unités (`IPAddressAllow=`) et la liste blanche `Host` de la page. Le sous-réseau du pont Docker (`172.31.90.0/24`) est fixé dans `compose.yaml`.
- **Identifiants numériques** : l'utilisateur système `media` (uid et gid lus dans `.env`), et l'uid `985` dans [`config/trailers/build/Dockerfile`](../config/trailers/build/Dockerfile).
- **Matériel** : la box (Ugoos AM6B+), le téléviseur LG sous webOS (réglages, allumage et extinction pilotés par [`scripts/tv-lg-reglages.py`](../scripts/tv-lg-reglages.py) et [`scripts/tv-lg.py`](../scripts/tv-lg.py) ; adresse et adresse matérielle à donner par `TV_LG_IP` et `TV_LG_MAC`), une télécommande Flirc, un port SATA neutralisé (`media-ata5-veille.service`), le suivi d'usure de SSD NVMe.
- **Services extérieurs** : un compte AllDebrid ; deux indexeurs privés déclarés par [`scripts/10-relier.py`](../scripts/10-relier.py) (à remplacer par les vôtres), plus un indexeur public d'animés ajouté à la main dans Prowlarr ; un modèle local servi par Ollama sur la machine hôte pour l'assistant (facultatif : sans lui, la page revient à une recherche par règles).
- **Modules absents de cette copie** : la gestion du disque d'archives (`scripts/trident/`), le cloisonnement nftables (`scripts/media-isolement.sh`), les sauvegardes des données privées et les outils ponctuels de l'audit des langues (voir [qualite-et-langues.md](qualite-et-langues.md)). Les unités qui les appellent sont présentes mais échoueront.

## Prérequis

- Linux avec systemd, Docker Engine et le greffon `docker compose` (v2).
- Python 3 sur l'hôte. Les scripts n'utilisent que la bibliothèque standard, sauf deux environnements virtuels facultatifs : `outils/venv-tv-lg` (paquets `bscpylgtv` et `websockets`, pour le téléviseur) et `outils/venv-playwright` (Playwright avec Chromium et WebKit, pour les parcours et les captures de la page).
- Outils appelés par les scripts : `ffprobe`/`ffmpeg`, `sqlite3`, `curl`, `openssl`, `zstd`, `gpg`, `rsync`, `smartctl`, `sshpass` (facultatif), `dovi_tool` (attendu dans `outils/bin/`, pour lire le profil Dolby Vision).
- Une bibliothèque montée (dans l'installation d'origine, un pool `mergerfs`) : `scripts/00-preparer.sh` refuse de continuer si `LIBRARY_ROOT` n'est pas un point de montage.
- Pour la télé : une box CoreELEC avec Kodi 21 (voir [box-kodi.md](box-kodi.md)).

## Ordre de mise en route

1. **Dépôt et arborescence**
   ```sh
   git clone <ce dépôt> /srv/media-stack && cd /srv/media-stack
   mkdir -p plan/am6b && ln -s ../../box/kit plan/am6b/kit    # les scripts cherchent le kit de la box à cet endroit
   cp .env.exemple .env                                     # puis remplir LAN_IP, PUID, PGID…
   ```
2. **Secrets saisis à la main** : créer `secrets/` (`700`) et `secrets/media.env` (`600`) d'après [`secrets.exemple/`](../secrets.exemple/LISEZMOI.md).
3. **Préparation** : `scripts/00-preparer.sh --simuler` puis `--appliquer`. Crée l'utilisateur `media`, l'arborescence de la bibliothèque, génère les clés de `secrets/apps.env` et dérive `radarr.env`, `sonarr.env`, `prowlarr.env`, `decypharr.env`, `recyclarr.env`, `homepage.env`. `--retour` défait ce qui peut l'être sans toucher à la bibliothèque.
4. **Autres secrets** : `demandes.env`, `porte.env` (clé `PORTE_SECRET`, dérivée de `DEMANDES_SECRET` : voir [`secrets.exemple/porte.env.exemple`](../secrets.exemple/porte.env.exemple)), `dispo.env`, `mobile.env`, `stream.env`, `trailers.env`, `trailarr.env`, `samba_kodi_password`, le certificat de `secrets/tls/` ; `config/samba/config.yml` d'après [`config/samba/config.yml.exemple`](../config/samba/config.yml.exemple) ; `scripts/diun-preparer.py --appliquer` pour Diun.
5. **Images locales** :
   ```sh
   docker build -t media-trailers:actuel config/trailers/build
   docker tag media-trailers:actuel media-dovi:1
   ```
6. **Démarrage** : `docker compose -p media up -d` (19 conteneurs), ou l'unité [`scripts/media-stack.service`](../scripts/media-stack.service) copiée dans `/etc/systemd/system/` (elle attend `docker.service` et `--wait` la santé des conteneurs). Les conteneurs sont rangés dans la tranche systemd [`scripts/media.slice`](../scripts/media.slice) : l'installer (voir [`scripts/media-slice.sh`](../scripts/media-slice.sh)) ou régler `MEDIA_CGROUP_PARENT` dans `.env`.
7. **Liaisons par API**, chacune en `--simuler` puis `--appliquer` :
   - [`scripts/10-relier.py`](../scripts/10-relier.py) : Radarr et Sonarr (dossiers, Decypharr comme client, métadonnées Kodi, interface en français), Prowlarr (indexeurs, Byparr, applications) ;
   - recopier la clé API de Bazarr dans `apps.env`, relancer `00-preparer.sh --appliquer` (pour `homepage.env`), puis régler Bazarr ;
   - [`scripts/demandes-relier.py`](../scripts/demandes-relier.py) : webhooks de Radarr et Sonarr vers `demandes` ;
   - [`scripts/ntfy-relier.py`](../scripts/ntfy-relier.py) : notifications des applications ;
   - [`scripts/ombi-relier.py`](../scripts/ombi-relier.py) puis [`scripts/ombi-portail.py`](../scripts/ombi-portail.py) : Ombi et son compte enfants.
8. **Profils de qualité** : le conteneur `recyclarr` applique [`config/recyclarr/recyclarr.yml`](../config/recyclarr/recyclarr.yml) selon son propre calendrier ; pour forcer : `docker exec media-recyclarr recyclarr sync`.
9. **Minuteries** : copier les unités voulues dans `/etc/systemd/system/` avec leurs dossiers `.d` (voir [automatisations.md](automatisations.md)). Commencer par `media-sauvegarde`, `media-controle-nuit` et `media-alertes`, puis les tests de la nuit et l'essai de restauration (voir [sauvegarde-et-restauration.md](sauvegarde-et-restauration.md)). Quelques éléments ont leur propre installateur, chacun avec `--simuler` : [`scripts/remplacements-langue-installer.sh`](../scripts/remplacements-langue-installer.sh), [`scripts/tv-lg-installer.sh`](../scripts/tv-lg-installer.sh).
10. **Box** : voir [box-kodi.md](box-kodi.md).

## Arrêter et revenir en arrière

- `systemctl stop media-stack` arrête la pile ; `docker compose -p media restart <service>` relance un seul conteneur. Ne pas arrêter `decypharr` seul : les autres conteneurs perdraient le montage du débrideur.
- [`scripts/90-retour-arriere.sh`](../scripts/90-retour-arriere.sh) `--appliquer` supprime conteneurs et réseau, démonte le montage orphelin et déplace `config/` dans `sauvegardes/` (rien n'est effacé) ; `--retour` relance tout. La bibliothèque et les secrets ne sont jamais touchés.
- Sauvegardes des configurations : [`scripts/sauvegarder-configs.sh`](../scripts/sauvegarder-configs.sh) (`--verifier` contrôle une archive).
