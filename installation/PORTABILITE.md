# Portabilité de la pile média : audit pour une installation ailleurs

> Audit du 23/12/2026, fait sur la copie publique de la pile (dépôt `Stack-Media`, commit 27c298c).
> Matériel visé : un **Raspberry Pi 4 avec 4 Go** de mémoire (cible principale), ou à défaut un **PC sous Windows** (WSL2).
> Le kit d'installation qui en découle est dans `installation/serveur/` ; mode d'emploi pour l'utilisateur : `installation/LISEZMOI.md`.
> Rien n'a été modifié dans la pile d'origine : les adaptations sont faites **à la pose**, par le kit (`kit.py poser`).
> La partie 7 propose les modifications à faire plus tard dans les scripts.
> **Mise à jour du 23/12/2026 (après-midi)** : essais arm64 de la version publiée et de la version suivante du kit, installation de Docker par le kit, limite de Docker Hub, Windows relu : partie 9.

## 1. Verdict

| Question | Réponse | Preuve |
|---|---|---|
| Les images existent-elles en arm64 ? | **Oui, toutes** (15 images du registre, aux empreintes épinglées de `compose.yaml`) ; l'image locale `media-trailers` se construit aussi en arm64 | manifestes lus un par un (partie 2) ; tirage et démarrage réels dans une machine arm64 émulée |
| La pile COMPLÈTE (19 conteneurs) tient-elle dans un Pi 4 de 4 Go ? | **Non, pas de façon fiable.** À vide elle occupe déjà environ 2,4 Go. Avec une vraie bibliothèque, comptez environ 2,9 Go en marche normale, et les pics de Sonarr, Decypharr, Byparr et Trailarr ajoutent chacun de 1 à 2 Go | partie 3 |
| Un profil réduit « pi4-4go » tient-il dans 4 Go ? | **Oui.** 13 conteneurs, avec des limites mémoire par conteneur : environ 1,05 Go à vide, environ 1,85 Go estimés avec une bibliothèque de la taille de celle d'origine. Il reste donc de 1,5 à 2 Go pour le système et le cache, plus 2 Go de mémoire compressée (zram) | **essai réel** : Debian 13 arm64, processeur Cortex-A72 émulé (celui du Pi 4), 4 Go. Auto-contrôle **VERT**, 1,8 Go utilisés au maximum pendant l'installation, mémoire d'échange inutilisée |
| Pi 4 8 Go, Pi 5 8 Go ou 16 Go ? | Ces modèles font tourner la pile **complète** (profil `complet`, choisi automatiquement au-delà de 6 Go). Le Pi 5 est environ 2 à 3 fois plus rapide en calcul | estimation tirée des mesures ; pas d'essai sur ces modèles |
| PC Windows ? | Possible, avec la pile complète si le PC a 8 Go ou plus. Mais rien n'a été essayé sur un vrai Windows, et il y a quatre contraintes réelles (partie 6) | script `installer-windows.ps1` vérifié par PSScriptAnalyzer, essais Pester avec doublures de Windows (15 verts), réglages relus contre la documentation Microsoft (partie 9) ; **jamais exécuté sur Windows** |

## 2. Images arm64 (manifestes vérifiés le 23/12/2026)

Toutes les empreintes épinglées dans `compose.yaml` désignent un **index multi-architecture** qui contient `linux/arm64`. Pour lscr.io, `docker manifest inspect` répond « manifest verification failed » : la vérification a donc été faite directement sur ghcr.io.

| Image | arm64 | Taille arm64 tirée (Pi) | Conteneur(s) | Profil pi4-4go |
|---|---|---|---|---|
| lscr.io/linuxserver/radarr 7.0.3 | oui | 348 Mo | radarr | gardé |
| lscr.io/linuxserver/sonarr 4.0.20 | oui | 319 Mo | sonarr | gardé |
| lscr.io/linuxserver/prowlarr 3.1.0 | oui | 311 Mo | prowlarr | gardé |
| lscr.io/linuxserver/bazarr 1.6.2 | oui | 622 Mo | bazarr | gardé |
| lscr.io/linuxserver/ombi 4.53.10 | oui | – | ombi | **retiré** |
| cy01/blackhole v2.7.2 (Decypharr) | oui | 200 Mo | decypharr | gardé |
| ghcr.io/gethomepage/homepage v2.10.0 | oui | 402 Mo | homepage | gardé |
| ghcr.io/thephaseless/byparr 3.1.1 | oui | – | byparr | **retiré** |
| ghcr.io/cleanuparr/cleanuparr 2.11.3 | oui | – | cleanuparr | **retiré** |
| nandyalu/trailarr 0.14.5 | oui | – | trailarr | **retiré** |
| binwiederhier/ntfy v2.38.4 | oui | 121 Mo | ntfy | gardé |
| crazymax/diun 4.34.0 | oui | 85 Mo | diun | gardé |
| crazymax/samba 4.23.8 | oui | 165 Mo | samba | gardé |
| recyclarr/recyclarr 9.0.0 | oui | 255 Mo | recyclarr | gardé |
| python 3.13.11-alpine3.23 | oui | 74 Mo | demandes, porte, stream, mobile-flux | gardé (sauf mobile-flux) |
| `media-trailers:actuel` (construite sur place, Dockerfile `config/trailers/build`) | oui (python alpine + apk) | – | trailers | **retiré** |

Total tiré sur le Pi émulé (profil pi4-4go) : **11 images, 2,76 Go**. Profil complet sur PC : 16 images, 10,7 Go.

**Non portable** : `outils/bin/dovi_tool` est un exécutable x86-64, absent de la publication. Les fonctions Dolby Vision (`qualite-dv`, audit et inventaire DV) ne marchent donc nulle part hors de la station d'origine, et pas du tout en arm64 tant qu'un binaire `aarch64` n'est pas fourni.

## 3. Mémoire par conteneur

Valeurs en Mio, mesurées avec `docker stats` (« actuel ») et `memory.peak` du cgroup (« pic », cache de pages compris).

| Conteneur | Origine, actuel (grosse bibliothèque) | Origine, pic | Essai PC vierge (profil complet) | Essai Pi 4 émulé vierge (pi4-4go) | Limite pi4-4go |
|---|---|---|---|---|---|
| sonarr | 440 | 2 369 | 219 | 142 | 1 100 m |
| radarr | 354 | 527 | 254 | 161 | 900 m |
| byparr | 330 | 1 214 | 150 | – | (retiré) |
| ombi | 275 | 371 | 317 | – | (retiré) |
| bazarr | 270 | 482 | 201 | 190 | 512 m |
| trailarr | 206 | 1 431 | 157 | – | (retiré) |
| cleanuparr | 174 | 246 | 284 | – | (retiré) |
| prowlarr | 173 | 257 | 214 | 107 | 512 m |
| recyclarr | 159 | 202 | 162 | 193 | 384 m |
| demandes | 126 | 172 | 45 | 30 | 256 m |
| homepage | 121 | 227 | 106 | 105 | 256 m |
| decypharr | 88 | 1 599 | 81 | 15 à 55 | 1 g |
| samba | 40 | 709 | 67 | 15 | 512 m |
| ntfy | 28 | 65 | 60 | 26 | (compose) |
| stream | 25 | 40 | 16 | 16 | (compose) |
| mobile-flux | 15 | 62 | 14 | – | (retiré) |
| porte | 14 | 22 | 14 | 13 | (compose) |
| trailers | 13 | 20 | 13 | – | (retiré) |
| diun | 11 | 13 | 72 | 33 | (compose) |
| **Total** | **2 862** | | **≈ 2 445** | **≈ 1 050** | |
| Mémoire utilisée par toute la machine (maximum relevé toutes les 10 s) | | | 2 509 sur 7 947 | **1 797 sur 3 918** | |

Les 13 conteneurs gardés dans pi4-4go totalisent **1 849 Mio** avec la bibliothèque d'origine. Sur un Pi 4 de 4 Go (environ 3,8 Go utilisables, dont environ 350 Mo pour Raspberry Pi OS Lite), il reste donc environ 1,5 Go pour le cache et les pointes. S'y ajoutent les 2 Go de zram, qui servent d'amortisseur sans écrire sur le disque.

Ce que les limites `mem_limit` (fichier `compose.maison.yaml`, profil pi4-4go) protègent : une pointe de Sonarr (2,4 Go en pic sur la station d'origine) ou de Decypharr (1,6 Go) ne peut plus faire tomber toute la machine. Le pire cas devient le redémarrage d'**un** conteneur, que la politique `restart` relance.

Pics mémoire des services de l'hôte à l'origine (`MemoryPeak`, cache compris) : remplacements-langue 7,2 Go, sauvegarde 3 Go, restauration-essai 2,4 Go, intégrité 2 Go, tests de nuit 1,5 Go, restauration de config 1,4 Go, repères 813 Mo, bilan 762 Mo. Les tâches de plus de 1 Go sont toutes retirées du jeu de minuteries en pi4-4go (condition « gros », partie 5). La sauvegarde reste : sur une petite bibliothèque, elle a pris 87 Mo au plus pendant l'essai.

**Ce que l'essai ne prouve pas** :
- les performances d'un vrai Pi : l'émulation est 10 à 20 fois plus lente, ce qui ne permet de juger que la mémoire et le bon fonctionnement ;
- la lecture de deux films 4K remux en même temps (rclone + Samba sur le Pi 4) ;
- l'usure d'une carte SD ;
- le comportement d'un SSD branché en USB.

## 4. Profil « pi4-4go » : ce qu'on garde, ce qu'on perd

Ce profil est choisi automatiquement quand la machine a moins de 6 000 Mo (`PROFIL_MATERIEL=auto`) ; on peut aussi le forcer. Il est écrit dans `compose.maison.yaml` : les conteneurs écartés reçoivent `profiles: [complet]`, et `COMPOSE_PROFILES` reste vide.

**Gardés (13)** : radarr, sonarr, prowlarr, bazarr, decypharr, recyclarr, samba, ntfy, homepage, demandes (page « Mes demandes »), porte (accès hors de la maison), stream (lecture de secours), diun.

**Retirés, et ce que l'utilisateur perd** :

| Retiré | Fonction perdue |
|---|---|
| trailarr + trailers | les **bandes-annonces** dans Kodi (add-on « bandes annonces » et ouverture d'une fiche) |
| mobile-flux | la **lecture dans le navigateur du téléphone** (HLS). La page « Mes demandes » reste entière : demander, suivre, recevoir les notifications |
| ombi | l'interface Ombi (demandes « à la Netflix » pour d'autres comptes). La page « Mes demandes » la remplace pour la maison |
| byparr | les **indexeurs protégés par Cloudflare** (certains sites publics). Les indexeurs privés ou à clé d'API n'en ont pas besoin |
| cleanuparr | le nettoyage automatique de la file d'attente bloquée (fichiers « stalled »). Radarr et Sonarr gardent leurs propres délais |
| minuteries « gros » | contrôle d'intégrité, repères de génériques (saut automatique calculé sur le serveur), conversion remux, essai de restauration de nuit, synchronisation des sous-titres par lot |

**Réglages système du profil** :
- **zram** : `zram-tools`, zstd, 50 % de la mémoire, priorité 100. Il n'est posé que s'il n'existe pas déjà une zone d'échange. Si le noyau n'a pas de module zram (cas vu sur l'image cloud d'Ubuntu), le kit pose à la place un **fichier d'échange de 2 Go** (`/swapfile-media`).
- **media.slice** : la valeur d'origine est `MemoryHigh=12G`. Le kit la ramène à **85 % de la mémoire** par `media.slice.d/10-maison.conf`, soit environ 3,3 Go sur un Pi 4 de 4 Go.
- **Disque** : **démarrer le Pi sur un SSD en USB 3** (prises bleues) plutôt que sur une carte SD. Bases SQLite des *arr, cache rclone, images Docker : une carte SD s'use en quelques mois et ralentit tout. Le cache rclone est limité à 8 Go sur le disque système (200 Go si un disque de bibliothèque est déclaré).
- **Réseau** : le Pi en **câble Ethernet**. Il reçoit le film d'Internet et le renvoie à la box en même temps.

Pour remettre un conteneur retiré, par exemple Byparr si un indexeur l'exige : mettre `PROFIL_MATERIEL=complet` (tous les conteneurs) ou, à la main, `COMPOSE_PROFILES=complet` puis `docker compose up -d byparr`. Ce réglage fin n'est **pas** prévu dans le kit (question ouverte, partie 8).

## 5. Minuteries (unités systemd) : classement

Il y a 64 minuteries dans la publication. Le kit en pose 5 (+ son propre contrôle de nuit) en `MINUTERIES=essentiel`, et jusqu'à environ 40 en `complet`, selon des conditions.

**A. Essentiel** (toujours posées) :
- `media-sauvegarde` (sauvegarde chiffrée de nuit) ;
- `media-homepage-etat` ;
- `media-tls-expiration` ;
- `media-bazarr-profils` ;
- `media-notifier-echec@` ;
- `media-kit-controle` (créée par le kit : `installer.sh --verifier --nuit` à 06:25, notification en cas d'échec).

**B. Complet**, avec conditions dans `kit.py` (`COMPLET`) :
- **toujours** : ameliorer (.path + .timer), anime, versions (.path + .timer), repli-demandes, repli-series, collections, pour-toi, pour-toi-digest, langues-hebdo. Essayées une à une sur Ubuntu 24.04 : toutes en succès. Plus episodes-recents depuis le 23/12 (essayée dans la machine virtuelle de l'essai du kit : succès) ;
- **box** (si `BOX_IP` est renseignée) : vus, notes-synchro, bazarr-prio, kodi-maliste, kodi-nettoyage, kodi-fonds, box-sauvegarde, box-restauration, controle-interface, journal-visionnage, secours-index, alertes, bilan, nettoyage, controle-nuit, bilan-matin, home-cinema (relevé de la chaîne de lecture à 07:05, depuis le 24/12/2026) ;
- **disque** (disque de bibliothèque déclaré) : rapatriement (.path, .timer, surveiller) ;
- **ombi** : ombi-enfants ;
- **trailers** : trailers-maj ; **box + trailarr** : trailarr-kodi ;
- **gros** (profil complet seulement) : integrite, reperes, reperes-nouveaux, mobile-worker, remux-file, restauration-essai, et bazarr-synchro-lot (qui lit `config/integrite/etat.json` : le kit lance une première passe d'intégrité) ;
- **tv** (`TV_LG=oui`) : tv-lg (.path), tv-veille.

**C. Exclues** : propres à la station d'origine ou cassées hors d'elle :
- greys-* et trident-* : disques d'archives Trident, dossier `scripts/trident` non publié ;
- trailarr-ouvrir / trailarr-fermer ;
- ecran-noir ;
- box-telemetrie ;
- assistant : Ollama de la station ;
- isolement : `media-isolement.sh` non publié ;
- ata5-veille : port SATA précis ;
- garde-devnull ;
- journal-archive ;
- seance ;
- series-montee ;
- tests-nuit ;
- ecoute-langues ;
- pwa-garde ;
- arr-ntfy-nuit ;
- ssd-usure : NVMe en dur ;
- remplacements-langue : 7,2 Go de pic ;
- hors-cache, kodi-biblio, kodi-rattrapage, pistes-observation, pistes-table : chemins ou tables de la station, pas encore essayées ailleurs (leurs unités sont publiées depuis le 24/12) ;
- ajoutées depuis le 24/12/2026 à la liste explicite `PROPRES_STATION` de `kit.py` (chaque unité de la station a désormais une raison écrite ; un essai, `serveur/tests/test-kit-suite.py`, échoue si une nouvelle unité n'est ni posée par le kit ni rangée là) : demandes-hote-etat, disques-releve, disques-veille, journal-archive-arret, qualite-audit, qualite-dv, qualite-inventaire, qualite-preuve, resume-hebdo, trident-corbeille, trident-hebdo, trident-kodi, dv-cm (inventaire Dolby Vision du 24/12 : outil dovi_tool x86-64 non publié) ; et, chantiers du 24/12 au soir pas encore essayés ailleurs : arte-catalogue, arte-demandes, arte-file, qualite-retour-son, sante-animes, son-animation, versions-reelles, qualite-a-choisir (+ ses décisions), sorties-monde et veille-nouveautes (unités sous `scripts/sorties/` ; sorties-monde, en lecture seule, est le premier candidat à entrer dans le kit) ; box-sonde (sonde de retour de la pause d'absence : lit `config/kodi-ssh/known_hosts`, que le kit de la box ne remplit pas). La pause d'absence elle-même suit les unités de la box posées par le kit (drop-ins `ExecCondition`, sans effet tant que `config/BOX-ABSENTE` n'existe pas) ; on la lève à la main : `scripts/box-absence.py --retour`.

**Matériel propre à la maison d'origine, non repris** :
- **TV LG** : `tv-lg-c4.json`, unités tv-lg / tv-veille. L'option `TV_LG=oui` + `TV_IP` / `TV_MAC` existe, mais elle **n'a pas été essayée**.
- **Télécommande Flirc** : côté box, voir le kit box.
- **Disques Trident** : dossiers `trident/` créés **vides** pour que les scripts ne cassent pas.
- **NVMe**.
- **Assistant vocal** (Ollama).

## 6. PC sous Windows : contraintes réelles

1. **Port 445** : Windows le tient pour son propre partage de fichiers (service « Serveur », LanmanServer). En réseau « miroir », Samba de la pile ne peut pas le prendre. Or **le kit box ne sait joindre Samba que sur 445**. Deux choix :
   - `installer-windows.ps1 -LibererPort445` désactive le service « Serveur » : le PC ne partage plus ses dossiers ni ses imprimantes, et il faut redémarrer ;
   - sinon Samba part sur 4450 et **la box ne lit pas la bibliothèque**.
2. **Windows Update** redémarre le PC. La tâche planifiée (au démarrage, sans session) relance Ubuntu, donc la pile revient seule. Il y a tout de même une coupure de 5 à 10 minutes. Les heures d'activité (8 h - 2 h) limitent les redémarrages à la nuit, sans les empêcher.
3. **Veille** : le script la coupe sur secteur. Un portable sur batterie ou fermé peut quand même s'endormir.
4. **systemd dans WSL** : il est pris en charge depuis WSL 0.67.6 (`systemd=true`), mais WSL arrête la distribution quand plus rien ne tourne (« systemd services will NOT keep your WSL instance alive »). La tâche `sleep infinity` et `[general] instanceIdleTimeout=-1` (valeur documentée « to disable auto shutdown ») l'en empêchent. L'ancien `vmIdleTimeout=-1` a été retiré : la documentation ne prévoit pas -1 pour ce réglage. **Non vérifié sur un vrai Windows.**

Il faut aussi : Windows 11 22H2 ou plus (réseau miroir), et la virtualisation activée dans le BIOS. Docker Desktop **ne doit pas** tourner : le kit installe Docker Engine dans Ubuntu. Consommation : un PC allumé jour et nuit consomme de 30 à 60 W, contre 5 à 7 W pour un Pi 4.

L'essai sur **Ubuntu 24.04** (la distribution que WSL installe) a fonctionné, auto-contrôle VERT. Mais c'était une machine virtuelle classique, pas WSL.

## 7. Modifications à faire plus tard dans la pile d'origine

En attendant, le kit fait chacune de ces adaptations à la pose (`kit.py`, tables `adapter`, `REMPLACEMENTS`, `LISTES_ORIGINE`). Les numéros de ligne sont ceux de la publication 27c298c.

| Fichier : ligne | Valeur en dur | Proposition |
|---|---|---|
| `scripts/lib_commun.py:17` | `RACINE` (seule variable déjà prévue : `MEDIA_STACK_RACINE`) | l'utiliser partout au lieu de `/srv/media-stack` en dur (plus de 300 occurrences). Le kit garde le chemin fixe |
| `scripts/lib_commun.py:69,70,74` | `PWA_PUBLIC`, `HOMEPAGE_PUBLIC`, `ICONES_URL` (nom Tailscale) | `MEDIA_URL_PUBLIQUE` lue dans `secrets/apps.env` ou `.env` |
| `scripts/lib_commun.py:133` | `LIENS_LAN` avec l'IP du serveur | dériver de `LAN_IP` (`.env`) |
| `scripts/*.d/durcissement-*.conf:8` | `InaccessiblePaths=` vers des chemins de la station | préfixer chaque chemin par `-` (inexistant = ignoré). Sinon : échec 226/NAMESPACE ailleurs |
| `scripts/*.d/durcissement-*.conf:22,28` | `IPAddressAllow=` serveur, box, box de secours | `IPAddressAllow=` construit par un générateur depuis `.env` |
| `scripts/media.slice:13` | `MemoryHigh=12G` | drop-in de la maison (le kit pose `media.slice.d/10-maison.conf`) |
| `scripts/sauvegarder-configs.sh:121-126` | liste des « pièces attendues » propres à la station (TV LG, assistant, SATA, journal en RAM…) | **fait le 23/12** : liste lue dans `plan/pieces-attendues.txt` (écrit par le kit) ; fichier absent (station d'origine) : liste d'origine, comportement inchangé (`scripts/tests/pieces-attendues-test.py`) |
| `scripts/sauvegarder-configs.sh:178` | copie `GUIDE.md` et `.gitattributes`, absents de la publication | `--ignore-missing-args` ou publier ces deux fichiers |
| `scripts/sauvegarder-configs.sh` (archive) | les états `/var/lib/media-*` étaient copiés mais jamais archivés (`tar … srv etc usr`), `dovi_tool` exclu | **fait le 23/12** (`migration-nuc-20261223`) : `var` archivé, `dovi_tool`, états en sous-dossier et `/var/lib/prive-sauvegarde` (premier niveau) ajoutés. Déménagement d'une pile existante : [MIGRATION-NUC.md](MIGRATION-NUC.md) |
| `scripts/nuit_calme.py:18` | `SUJET_NUIT = "media-nuit"` | `NTFY_SUJET_NUIT` dans `apps.env` |
| `scripts/ssd-usure.sh:10` | `/dev/nvme1n1 /dev/nvme0n1` | déjà `SSD_DEVS` : à documenter, et à détecter automatiquement |
| `scripts/diun-preparer.py:14`, `scripts/restauration-essai-complet.sh:113` | `UID, GID = 985, 966` | lire `PUID` / `PGID` de `.env` |
| `scripts/bazarr-profil-audio.py:48` | URL du serveur ; listes `ST_INCRUSTES` / `ANIMES_VF` = numéros de séries Sonarr **de la maison d'origine** | URL depuis `.env` ; listes dans `config/bazarr-profil-audio.json`. Le kit les vide |
| `scripts/bazarr-profil-audio.py` (constantes de profils) | profils Bazarr par numéro (2 VO, 3 VF, 4 animé, 5 rien) | chercher le profil par son nom. Le kit crée les 5 profils sous ces numéros |
| `scripts/qualite/qualite_lib.py:380`, `scripts/hors-cache.py:44` | `{1: 'TorrentLeech', 2: 'C411'}` (numéros d'indexeurs Prowlarr) | chercher par nom dans Prowlarr. Chez un autre utilisateur, les numéros diffèrent ou n'existent pas |
| `scripts/qualite/ameliorer.py:30`, `repli-series.py:190`, `episodes-recents.py:57`, `versions-prendre.py:286` | noms d'indexeurs C411 / TorrentLeech | liste `INDEXEURS_PRIVES` dans un réglage |
| `scripts/episodes-recents.py:22` (et `doublons-appliquer.sh`, `greys-saisons.py`, `remplacement-vf/anim_*.py`) | `from api import call`, avec `api.py` dans `scripts/trident/`, non publié | **fait le 23/12** : `scripts/trident/api.py` publié seul (rien de privé : appels à Radarr/Sonarr par leurs clés de `secrets/`) ; `episodes-recents` remis dans le jeu complet |
| `scripts/retrait-unite-echue.sh:75`, `scripts/media-slice.sh:13,158` | sauvegardes « avant » vers un dossier de la station | `/var/lib/media-sauvegardes/avant` |
| `scripts/config-restauration-test.py:37-79` | `PIECES` : fichiers de la maison d'origine, et seuils de la station (archive de 20 Mio, 20 bases, 5 bases non vides). **Échec garanti** ailleurs | **fait le 23/12** : même fichier `plan/pieces-attendues.txt` ; s'il est présent, seuils d'une maison neuve (512 Kio, 5 bases, Radarr et Sonarr non vides). Station inchangée. Depuis le 23/12 après-midi, l'essai de restauration est dans les minuteries du kit (jeu « essentiel », chaque dimanche 05:10) et joué une fois à l'installation |
| `scripts/controle-nuit.py:123,179,190,194,202,209` | débrideur, Trident, Samba, Kodi sans garde | sauter un contrôle quand l'élément est absent (box vide, pas de Trident) |
| `scripts/bilan-media.sh:123,359,497-530,548` | IP, veille CoreELEC, `check_box` sans garde si BOX est vide, cloisonnement | gardes `[[ -n $BOX ]]` |
| `scripts/resume-hebdo.py:195` | `disk_usage` du Trident sans garde : exception | `if os.path.ismount(...)` |
| `scripts/homepage-etat.py:335-368` | tuiles box et TV, liens Tailscale | tuiles conditionnelles |
| `config/demandes/app/serveur.py:45,64,136` ; `porte.py:38` ; `stream/serveur.py:57` | `KODI_HOTES`, réseaux locaux, liste Host, `_MAISON` | déjà réglables par variables d'environnement, **sauf** `stream/serveur.py:57`. Le kit renseigne les variables dans `demandes.env` / `porte.env`. Lecture seule : ce dossier appartient à un autre chantier |
| `config/recyclarr/recyclarr.yml:321,330,345,357` | cite le format Sonarr « Multi-Season Pack (hors Recyclarr) », créé à la main à l'origine. Sans lui, Recyclarr refuse les profils de séries | le créer par `10-relier.py`. Le kit le crée (7 motifs, score -10000) |
| `config/decypharr/config.json`, `auth.json` | non publiés (secrets). L'image n'applique pas `DECYPHARR_API_TOKEN` : sans `auth.json`, Radarr et Sonarr ne peuvent pas joindre Decypharr (HTTP 400 « Authentication ») | modèle `config.json.exemple` dans la publication. Le kit génère les deux fichiers |
| Publication (`scripts/publier-github.sh`) | unités publiées sans leur script (`media-isolement`, `trident/*.py`) ; drop-ins sans unité | aligner la liste blanche |

## 8. Questions ouvertes (pour le mainteneur de la pile)

- ~~Faut-il publier `installation/` dans `Stack-Media` ?~~ Fait le 23/12 : `installation/` est dans la liste blanche de `publier-github.sh`, relu fichier par fichier ; le kit s'installe depuis la copie publique (essai complet en machine virtuelle).
- Faut-il un réglage pour ajouter **un** conteneur au profil pi4-4go (par exemple Byparr si un indexeur de la maison l'exige) ?
- ~~Faut-il corriger `api.py` dans la pile d'origine ?~~ Fait le 23/12 (publié seul) : `episodes-recents` est dans le jeu complet.
- Faut-il valider l'option TV LG (`TV_LG=oui`), qui n'a pas été essayée ?

## 9. Essais du 23/12/2026 (après-midi) : arm64, Docker installé par le kit, Docker Hub, Windows

### 9.1 Ce qui a été essayé

Les machines d'essai sont des Raspberry Pi 4 émulés par qemu (processeur Cortex-A72, 4 cœurs, 4 Go, mémoire vue 3 917 Mo). Chacune a reçu une image **vierge** de Raspberry Pi OS Lite 64 bits du site officiel :
- « Trixie » du 22/12/2026 ;
- « Bookworm » du 20/12/2026.

Ce que ferait Raspberry Pi Imager (utilisateur, SSH, nom d'hôte) a été reproduit hors ligne. Le noyau du Pi ne démarre pas sur la machine `virt` de qemu : c'est le noyau Debian 13 arm64 qui le remplace. Docker n'était **pas** installé : le kit l'a installé lui-même, et il a fait de vrais téléchargements.

| Essai | Résultat | Durée (émulé) | Mémoire au plus haut |
|---|---|---|---|
| Trixie, kit **publié** (`git clone` du dépôt public, commit 7113d5a), profil pi4-4go, fausse clé de débrideur | 1er passage : **arrêt à l'étape 14** (défaut A ci-dessous) ; relancé comme le message le demande : **VERT** | 16 min 33 s + 5 min 07 s | 1 701 Mo utilisés sur 3 917, échange 1 Mo |
| Trixie, `mettre-a-jour.sh --appliquer` vers la version suivante du kit (dépôt d'essai local) | **VERT**, aucune image retéléchargée | 4 min 24 s | – |
| Trixie, `mettre-a-jour.sh --retour` | **VERT**, version et kit d'avant revenus, données restaurées | 9 min 19 s | 1 594 Mo |
| Trixie, `installer.sh --retour`, puis `--retour --purger` | rien ne reste de la pile ; utilisateur media supprimé | 2 min 52 s + 7 s | – |
| Bookworm, kit **suivant**, Docker installé par le kit (Docker 29.10.2, compose 5.8.1) | **VERT en un seul passage** | 18 min 16 s | 1 624 Mo, échange 0 |
| Bookworm, `--retour --purger` du kit suivant | rien ne reste | 2 min 12 s | – |
| **Kit final** (avec la relance de Radarr/Sonarr), installation neuve après purge, Trixie | **VERT en un seul passage**, restauration d'essai réussie | 17 min 20 s | 1 722 Mo, échange 1 Mo |
| **Kit final**, installation neuve après purge, Bookworm | **VERT en un seul passage**, restauration d'essai réussie | 14 min 48 s | 1 702 Mo, échange 0 |
| Double lancement de l'installateur pendant une installation | refusé : « une autre exécution de l'installateur est en cours » ; l'installation en cours n'est pas touchée | – | – |

Un vrai Pi 4 est plus rapide que cette émulation pour le calcul. L'écart n'est pas mesuré ici, et ces durées sont donc un plafond. Les téléchargements, eux, dépendent de la connexion.

### 9.2 Défauts trouvés et corrigés

- **A. Recyclarr échouait à la première installation sur Pi.** Quand on crée beaucoup de formats d'un coup, Radarr et Sonarr répondent parfois une erreur 500 (« The given key 'NN' was not present in the dictionary ») alors que le format est bien créé. Leur liste en mémoire perd ce format. Recyclarr veut alors le recréer, et la base refuse (« UNIQUE constraint failed: CustomFormats.Name »). Le kit publié faisait 3 essais, puis s'arrêtait.

  Le kit suivant fonctionne ainsi :
  - il recommence tant que le nombre de formats progresse, 8 passages au plus ;
  - quand un passage n'avance plus, il relance Radarr et Sonarr, au plus 3 fois : ils relisent leur base, et Recyclarr reconnaît les formats existants par leur nom.

  Essais :
  - sans la relance, la seconde installation sur chacune des deux machines est restée bloquée à 232 formats ;
  - avec la relance, les deux sont repassées au **VERT** ;
  - une installation neuve complète avec le kit final est rapportée dans la partie 9.1.
- **B. Sans réseau, le contrôle préalable finissait sur une erreur muette du shell.** Une commande `ip route get` échouait. C'est corrigé : le message dit maintenant « le serveur n'est relié à aucun réseau, vérifier le câble Ethernet… ».
- **C. `mettre-a-jour.sh --retour` relançait le NOUVEAU kit sur l'ANCIENNE pile.** Le kit revient désormais à sa propre version d'avant.
- **H7 (23/12). `mettre-a-jour.sh` suivait la branche `main` sans vérification.** Il ne prend plus que la dernière étiquette publiée `kit-vAAAA.MM.JJ`, **signée** par une clé SSH de `serveur/signataires-autorises` (copie déjà installée), refuse une étiquette déplacée ou plus ancienne, affiche notes et fichiers changés et demande « oui ». `installer.sh` clone la même étiquette (repli sur `main`, signalé, tant qu'aucune n'est publiée). Essais : `serveur/tests/test-etiquettes.sh` (10 cas, dépôt local, clés jetables). Les essais de mise à jour ci-dessus datent d'avant ce changement.
- **Clé de publication (24/12, kit-signature-20261224).** Une clé ed25519 dédiée (signature seulement) est inscrite dans `serveur/signataires-autorises` (empreinte `SHA256:r+udFgUlYe82upRqnyjMHglb2iKxcQ1+s4+DPElYunQ`). Chaque publication crée une étiquette signée `kit-vAAAA.MM.JJ` (`.N` si le jour en a déjà une), la vérifie avec `git verify-tag` contre les signataires de la copie publiée, puis la pousse sans forcer ; une étiquette n'est jamais déplacée, réutilisée ni supprimée. Outils : `serveur/etiquettes-publication.sh`. Essais : `serveur/tests/test-publication-etiquette.sh` (clés jetables ; sur la machine d'origine, le vrai script de publication vers un dépôt local jetable, puis `mettre-a-jour.sh` qui accepte l'étiquette et refuse celle d'une autre clé). L'installateur ne remplace plus une liste de clés déjà en place par celle du dossier d'où on le relance.
- **H6 (23/12). Remplacement d'adresses en plusieurs passes.** Une maison en 10.0.0.x voyait l'adresse du serveur devenir celle de la box. Remplacement en **une seule passe** (`kit.py remplacer_une_passe`, `kit_box.py remplacer_references`). Essais : `serveur/tests/test-substitutions.py` (pose complète de la copie publique avec un réseau 10.0.0.x : 0 écart ; 145 avant la correction).
- **D. Raspberry Pi OS Bookworm n'avait pas de mémoire compressée.** Il a seulement un fichier d'échange de 512 Mo sur le disque (`/var/swap`). Le kit le prenait pour une zone d'échange suffisante et ne posait pas zram. zram est maintenant ajouté dès qu'il manque. Il passe avant le fichier disque et n'use pas le SSD. Trixie a déjà son zram de 2 Go.
- **E. Contrôleur mémoire des conteneurs.** Le noyau Raspberry Pi le désactive par défaut (ticket raspberrypi/linux n° 6980) : sans lui, les `mem_limit` du profil pi4-4go seraient **ignorés**. Le kit ajoute `cgroup_enable=memory` dans `/boot/firmware/cmdline.txt`, avec une copie de l'ancien fichier, puis demande un redémarrage. La détection, la modification et le message ont été essayés avec des doublures. **Le redémarrage avec le vrai noyau du Pi n'a pas pu l'être** : l'émulation utilise le noyau Debian, où le contrôleur est actif.
- **F. Docker Hub.** Le kit publié tirait 6 images de Docker Hub pour un Pi. Il annonçait une limite de « 100 images par 6 h » et s'arrêtait au premier refus.
- **G. Windows.** Quatre défauts, détaillés en 9.4.

### 9.3 Docker Hub : combien de tirages, et que se passe-t-il à la limite

- **Mesure.** Une installation pi4-4go avec le kit publié demande **6 tirages** sur Docker Hub : ntfy, diun, samba, Decypharr, recyclarr et python. Le compteur de l'adresse est passé de 100 à 92 pendant cet essai, mais d'autres machines du même réseau peuvent l'avoir entamé.
- **Avec le kit suivant : 1 tirage** (ntfy seulement). Les cinq autres images sont prises à la **même empreinte sha256**, donc identiques octet pour octet, sur le registre officiel de leur projet :
  - `ghcr.io/crazy-max/diun` et `ghcr.io/crazy-max/samba` ;
  - `ghcr.io/recyclarr/recyclarr` ;
  - `ghcr.io/sirrobot01/decypharr` ;
  - `public.ecr.aws/docker/library/python`, recopie officielle de Docker.

  Chaque empreinte a été vérifiée le 23/12. Le kit l'indique dans `compose.maison.yaml` (`image:`), en gardant l'empreinte.
- **Ordre.** Les images qui ne viennent pas de Docker Hub passent d'abord, celles qui n'existent que sur Docker Hub en dernier.
- **En cas de refus.** Le kit lit le compteur de Docker Hub par une requête HEAD, qui ne coûte rien, et l'affiche. En cas de refus 429, il essaie la recopie de Google `mirror.gcr.io`, à la même empreinte. Si tout refuse, il **attend en le disant** : « PAUSE … ce n'est PAS une panne … nouvel essai automatique à HH:MM ». Il réessaie toutes les 5 minutes, pendant 60 minutes au plus. Ensuite il s'arrête avec la marche à suivre : relancer plus tard, ou `sudo docker login` avec un compte gratuit.
- **Reprise.** Une image déjà présente n'est jamais retéléchargée. La liste des sources est enregistrée au fur et à mesure.
- **Essais.** Le chemin réel a été suivi dans la VM Bookworm (1 tirage Docker Hub). Le refus, l'attente, le miroir, le disque plein et l'heure fausse sont éprouvés hors ligne par `tests/test-images.py`, avec des doublures (28 contrôles verts).
- **Fenêtre de la limite.** La documentation de Docker indique 100 tirages par 6 h pour un anonyme, et 200 avec un compte gratuit ; les requêtes HEAD ne comptent pas. L'en-tête renvoyé le 23/12 disait pourtant `100;w=3600`, soit par heure. Le kit affiche ce que Docker Hub annonce.

### 9.4 Windows (`installer-windows.ps1`) : relu, corrigé, toujours non essayé

| Défaut | Correction |
|---|---|
| Fichier en UTF-8 **sans BOM** : Windows PowerShell 5.1, celui de Windows 11, le lit en ANSI, et tous les messages accentués sortent illisibles | enregistré avec BOM ; un essai Pester le vérifie |
| `maison.env` lu par `Get-Content` (ANSI) et réécrit par `Set-Content -Encoding UTF8` (avec BOM) sous PowerShell 5.1 : `MAISON_NOM` accentué abîmé | lecture et écriture en UTF-8 sans BOM (`LireTexte`, `EcrireTexte`, `ReglerLigne`), essayées par Pester |
| Pare-feu : seul 4450 était ouvert. Après `-LibererPort445`, Samba est sur **445**, que ni le pare-feu Windows ni celui d'Hyper-V n'ouvraient : la box n'aurait pas lu la bibliothèque | le port ouvert est celui de `SAMBA_PORT` après la décision sur 445 |
| `.wslconfig` : `vmIdleTimeout=-1` n'est pas une valeur documentée | `[general] instanceIdleTimeout=-1`, valeur documentée |
| Heures d'activité écrites dans une clé de réglage utilisateur non documentée | stratégie documentée (`HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate` : `SetActiveHours`, `ActiveHoursStart`, `ActiveHoursEnd` ; 18 h au plus), retirée par `-Retour` |
| Sortie de `wsl.exe` en UTF-16 | `WSL_UTF8=1`. C'est un réglage des notes de version de WSL, pas de la documentation Learn |
| `wsl --install` dépendait du Microsoft Store | second essai avec `--web-download`, option documentée |

**Points relus et conformes à la documentation Microsoft :**
- `[boot] systemd=true` (WSL 0.67.6 ou plus) ;
- `networkingMode=mirrored` (Windows 11 22H2 ou plus) ;
- `hostAddressLoopback` dans `[experimental]` ;
- règle `New-NetFirewallHyperVRule` avec `VMCreatorId {40E0AC32-46A5-438A-A0B2-2B479E8F2E90}`.

**Non documentés par Microsoft, et donc risqués :**
- WSL lancé au démarrage de Windows par une tâche planifiée S4U, sans session ouverte ;
- le comportement de Docker Engine dans WSL en mode miroir avec des ports publiés. Microsoft signale un échec de `-p` avec **Docker Desktop** dans ce mode.

L'installation hors ligne (`wsl --install --from-file`, WSL 2.4.4 ou plus) n'est pas utilisée.

### 9.5 Ce qui reste non prouvé

- **Un vrai Raspberry Pi 4** : vitesse, chauffe, alimentation réelle, `vcgencmd`, comportement d'un SSD en USB (UAS), et redémarrage avec `cgroup_enable=memory` sur le noyau du Pi.
- **La personnalisation par Raspberry Pi Imager 2** (cloud-init sur Trixie) : elle a été reproduite à la main.
- **Une vraie clé AllDebrid** : seul le refus d'une fausse clé est éprouvé, avec le message « AllDebrid REFUSE la clé ».
- **Le kit de la box enchaîné après ce serveur** : il n'a pas été relancé ici. Les noms de fichiers qu'il relit n'ont pas changé.
- **Windows**, voir 9.4.
