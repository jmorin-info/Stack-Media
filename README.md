# Stack-Media

Une médiathèque personnelle hébergée à la maison, qui se comporte comme un service de streaming : on demande un film ou une série depuis le téléphone ou la télé, et il arrive dans Kodi dans la meilleure qualité disponible, avec les bonnes langues et les bons sous-titres. Ce dépôt est la copie publique et nettoyée d'une installation réelle (Docker Compose, unités systemd, add-ons Kodi). C'est un projet personnel publié tel quel, pas un produit fini : un kit d'installation l'accompagne (voir « Installer chez soi avec le kit »), mais il n'a été essayé que sur des machines virtuelles et contre une fausse box.

| Accueil de la page | Fiche d'un titre à demander | Suivi d'une demande | Sur le téléphone |
|---|---|---|---|
| ![Accueil de la page « Mes demandes »](docs/captures/pwa-accueil.jpg) | ![Fiche : un seul bouton doré, « Demander »](docs/captures/pwa-fiche.jpg) | ![Suivi d'une demande : Demandé, Recherche d'une version, Version choisie, Récupération, Prêt à regarder](docs/captures/pwa-suivi.jpg) | ![Regarder ou télécharger l'original sur le téléphone](docs/captures/pwa-sur-ce-telephone.jpg) |

Les captures sont faites sur la vraie page, avec des **données de démonstration** : films libres de droits ou du domaine public, demandes « en cours » simulées, aucune note, aucun historique de visionnage, profil principal affiché « Parent ». Aucune écriture n'est partie vers le serveur pendant les prises de vue. D'autres captures : [recherche](docs/captures/pwa-recherche.jpg), [fiche d'un titre de la médiathèque](docs/captures/pwa-fiche-mediatheque.jpg), [Choisir la version](docs/captures/pwa-versions.jpg) (versions d'exemple), [télécommande](docs/captures/pwa-telecommande.jpg), [Réglages › Apparence](docs/captures/pwa-reglages.jpg), [mode clair](docs/captures/pwa-clair.jpg), [sur ordinateur](docs/captures/pwa-ordinateur.jpg), [Ombi](docs/captures/ombi-decouvrir.png). Il n'y a pas de capture de la box : la nouvelle interface de Kodi n'a pas encore été vue sur un écran (voir [docs/box-kodi.md](docs/box-kodi.md)).

## Fonctionnalités

- **Demander** depuis une page web installable (PWA « Mes demandes » : sur chaque fiche, un seul bouton doré selon l'état du titre, « Demander », « Me prévenir », « Reprendre » ou « Lire sur la TV » ; une série entière se demande d'un geste), depuis Kodi (fiche TMDb Helper, menu contextuel) ou depuis Ombi. Recherche tolérante aux fautes ; assistant en langage naturel servi par un modèle local, qui ne propose que des titres présents dans les données.
- **Récupérer** : Prowlarr cherche, Radarr et Sonarr choisissent, Decypharr fait passer la version retenue par un débrideur (AllDebrid). Le fichier est monté, pas copié : la bibliothèque contient des liens symboliques.
- **Choisir comment regarder** : tout de suite en streaming (version déjà en cache chez le débrideur), ajout à la médiathèque, ou « Garder sur le disque » pour une copie locale vérifiée à l'octet, y compris d'une série entière (chaque épisode copié et vérifié au même chemin que le lien qu'il remplace).
- **Choisir la version** : la liste de toutes les versions connues d'un film, d'un épisode ou d'une saison, avec taille, image, son, langues et disponibilité immédiate (« Prête » ou non) ; on en regarde une tout de suite ou on la garde, et « Garder mon choix » la protège des remplacements automatiques.
- **Viser la meilleure qualité** que la box sait lire : Dolby Vision profil 7 FEL, puis MEL, puis profil 8, puis HDR10 ; son TrueHD Atmos, DTS:X ou DTS-HD MA. Des files de remplacement remontent les titres vers une meilleure version quand elle apparaît, sous plafond et budget de requêtes. Une demande introuvable est recherchée de nouveau, puis acceptée par paliers (une version correcte au bout de 24 h, une autre langue au bout de 72 h), et remplacée quand la bonne version arrive.
- **Respecter les langues** : version originale sous-titrée pour les films étrangers, version française pour les films français, japonais sous-titré pour les animés, MULTi pour les dessins animés. Bazarr complète les sous-titres selon la langue audio réelle. Les pistes mal étiquetées ont été identifiées par écoute (reconnaissance de langue locale), et un traitement de nuit remplace les versions en VF seule par des versions VF + VO, vérifiées avant et après import, avec retour automatique en cas d'échec.
- **Regarder sur la télé** : Kodi sur une box CoreELEC, habillage Arctic Fuse 3 retouché par des patchs réversibles : accueil réduit à 8 rangées, « Passer l'intro », enchaînement des épisodes calculé sur la médiathèque, panneau d'infos techniques, profil Enfants, séance hebdomadaire de bandes-annonces, mode secours quand le serveur est éteint. Le téléviseur s'allume (Wake-on-LAN) et s'éteint par le réseau, avec une extinction automatique quand rien n'est regardé.
- **Piloter depuis le téléphone** : télécommande complète avec bouton Allumer / Éteindre du téléviseur, « Lire sur la TV », et phrases libres (« lance tel film en VO ») traduites en actions prises dans une liste fermée.
- **Une page refaite** : présentation épurée, mode clair, sombre ou automatique, mise en page pour téléphone, tablette et ordinateur, raccourcis clavier ; suivi d'une demande étape par étape (« Demandé › Recherche d'une version › Version choisie › Récupération › Prêt à regarder ») avec « Et ensuite ? ».
- **Des notifications qui se taisent** : le téléphone ne sonne que pour « disponible » et les vraies pannes ; le reste est repris le lendemain à 07:30 dans un bilan du matin, sans son.
- **Un profil par personne** : chacun a sa liste, ses notes, ses suggestions et son bilan du matin, sur la page comme sur la télé (« Qui regarde ? » à l'allumage). Pas de mot de passe ; le profil Enfants ne voit que les titres familiaux.
- **La santé des fichiers** : la nuit, chaque film et épisode est vérifié (lisible, complet, bonne durée, langues) ; la page propose, rien n'est supprimé tout seul.
- **Le home cinéma** : un guide simple pour vérifier que l'image et le son arrivent intacts jusqu'au téléviseur et à la barre de son, et une fiche de la chaîne de la maison qui sert à l'affichage : [installation/GUIDE-HOME-CINEMA.md](installation/GUIDE-HOME-CINEMA.md).
- **Regarder sur le téléphone** : l'original d'abord, dans VLC ou Infuse, avec un contrôle avant lecture et un journal « pourquoi ça n'a pas marché » ; lecture dans le navigateur (HLS converti à la volée) ; téléchargement de l'original. Les fichiers passent par un petit service séparé, si bien qu'un redémarrage de la page ne coupe plus une lecture.
- **Noter et découvrir** : notes et état vu / non vu modifiables depuis la page puis envoyés à Kodi quand la box est libre, suggestions « Pour toi », collections intelligentes, bilan de visionnage.
- **Surveiller** : tableau de bord Homepage, notifications ntfy, tests hors ligne chaque nuit en bac à sable (33 séries, toutes vertes la nuit du 24/12/2026), contrôle de bout en bout chaque matin, sauvegardes relues chaque nuit et pile entière reconstruite chaque semaine dans un bac isolé ; une partie des unités systemd en bac à sable (voir « Limites »).

## Architecture

```mermaid
flowchart LR
    tel["Téléphone / PC<br/>PWA Mes demandes"] --> porte["porte"] --> demandes["demandes"]
    tel --> ombi["Ombi"]
    tv["Box CoreELEC<br/>Kodi"] -->|"API à jeton"| porte
    demandes --> arr["Radarr / Sonarr"]
    ombi --> arr
    arr --> prowlarr["Prowlarr"] --> idx(("Indexeurs"))
    arr --> decypharr["Decypharr"] --> debrid(("Débrideur"))
    decypharr --> biblio[("Bibliothèque<br/>liens symboliques")]
    biblio --> samba["Samba"] -->|"SMB"| tv
    tv -.->|"secours"| stream["stream"] --> debrid
    bazarr["Bazarr"] --> arr
    arr -->|"webhooks"| demandes --> ntfy["ntfy"]
    timers["Minuteries systemd"] -->|"SSH, JSON-RPC"| tv
    timers --> arr
```

Une machine Linux fait tout tourner : 19 services Docker Compose (dont `porte`, la porte d'entrée de la page qui sert aussi les fichiers) et environ 70 minuteries systemd (69 dans cette copie, 74 sur la machine d'origine au 24/12/2026 : 5 récentes ne sont pas encore versionnées). Détail des services, des ports, du réseau et du stockage : [docs/architecture.md](docs/architecture.md).

Documentation : [architecture](docs/architecture.md), [mise en route](docs/installation.md), [page « Mes demandes »](docs/pwa.md), [regarder sur le téléphone](docs/telephone.md), [box Kodi et téléviseur](docs/box-kodi.md), [qualité et langues](docs/qualite-et-langues.md), [automatisations](docs/automatisations.md), [sauvegardes, essais de restauration et contrôles](docs/sauvegarde-et-restauration.md).

## Composants

| Dossier | Contenu | Documentation |
|---|---|---|
| [`compose.yaml`](compose.yaml) | la pile : Decypharr, Prowlarr, Byparr, Radarr, Sonarr, Bazarr, Recyclarr, Cleanuparr, Ombi, Trailarr, Samba, Homepage, ntfy, Diun et les services maison | [architecture](docs/architecture.md) |
| [`config/demandes/app/`](config/demandes/app/) | la PWA « Mes demandes » : serveur Python (bibliothèque standard seulement), page, télécommande, assistant | [pwa](docs/pwa.md) |
| [`config/porte/app/`](config/porte/app/) | point d'entrée de la page et envoi des fichiers lus sur le téléphone | [téléphone](docs/telephone.md) |
| [`config/stream/app/`](config/stream/app/) | lecture en streaming depuis le débrideur | [architecture](docs/architecture.md) |
| [`config/trailers/`](config/trailers/) | service de bandes-annonces et Dockerfile des images locales | [architecture](docs/architecture.md) |
| [`config/recyclarr/`](config/recyclarr/) | profils de qualité et formats Dolby Vision personnalisés | [qualité et langues](docs/qualite-et-langues.md) |
| [`config/homepage/`](config/homepage/) | tableau de bord (thème sombre, icônes Lucide) | |
| [`config/ombi-init/`](config/ombi-init/) | script de démarrage d'Ombi (manifeste PWA) | |
| [`config/samba/`](config/samba/) | modèle de configuration du partage Samba | [mise en route](docs/installation.md) |
| [`scripts/`](scripts/) | automatisations et unités `.service`, `.timer`, `.path` | [automatisations](docs/automatisations.md) |
| [`scripts/qualite/`](scripts/qualite/) | meilleure qualité, files de remplacement, contrôle des langues | [qualité et langues](docs/qualite-et-langues.md) |
| [`scripts/reperes/`](scripts/reperes/) | calcul des repères d'intro, de récap et de générique | |
| [`scripts/mobile/`](scripts/mobile/) | conversion HLS à la volée et version allégée à la demande | [téléphone](docs/telephone.md) |
| [`scripts/lib_commun.py`](scripts/lib_commun.py) | fonctions partagées : secrets, journal, ntfy, JSON-RPC de Kodi | |
| [`scripts/tests/`](scripts/tests/) | tests de la nuit, avec un faux Kodi, de faux Radarr et Sonarr et un faux téléviseur | [sauvegarde et restauration](docs/sauvegarde-et-restauration.md) |
| [`box/kit/`](box/kit/) | ce qui est posé sur la box : add-ons maison, patchs de l'habillage, profil Enfants, sons, télécommande | [box Kodi](docs/box-kodi.md) |
| [`outils/box/`](outils/box/) | accès à la box depuis le serveur (SSH, JSON-RPC) | [box Kodi](docs/box-kodi.md) |
| [`secrets.exemple/`](secrets.exemple/LISEZMOI.md) | noms des variables attendues dans chaque fichier de secrets, sans valeur | [mise en route](docs/installation.md) |

## Démarrage

Ce qu'il faut : une machine Linux avec systemd et Docker Compose, une bibliothèque montée, un compte chez un débrideur, des indexeurs, et pour la télé une box CoreELEC avec Kodi 21, Arctic Fuse 3 et TMDb Helper.

Ce qu'il faut fournir : le fichier `.env` (adresse locale, uid et gid, chemins ; modèle [`.env.exemple`](.env.exemple)) et les fichiers de `secrets/` (clé du débrideur, identifiants des indexeurs, accès à la box ; une partie est générée par `scripts/00-preparer.sh` ; liste des noms dans [`secrets.exemple/`](secrets.exemple/LISEZMOI.md)).

Dans l'ordre : préparer (`scripts/00-preparer.sh`), compléter les secrets, construire l'image locale, démarrer la pile, relier les applications par API (`scripts/10-relier.py`, `demandes-relier.py`, `ntfy-relier.py`, `ombi-relier.py`), installer les minuteries, puis préparer la box. Le détail est dans [docs/installation.md](docs/installation.md).

Ce qui est propre à l'installation d'origine, et qu'il faudra adapter : les chemins (`/srv/media-stack`, `/srv/media/...`) et les adresses du réseau local écrits en dur dans les scripts et les unités, le matériel (box, téléviseur, télécommande, disques), les indexeurs. Quelques modules liés à des disques et des données personnels ne sont pas publiés ; les unités qui les appellent sont signalées dans [docs/automatisations.md](docs/automatisations.md).

## Installer chez soi avec le kit

Le dossier [`installation/`](installation/LISEZMOI.md) contient un kit qui fait cette mise en route tout seul, pour un Raspberry Pi 4 (4 Go suffisent), un PC sous Linux ou Windows (WSL), puis une box Ugoos AM6B+ sous CoreELEC. On remplit deux fichiers de réglages (`maison.env`, `secrets-maison.env`), on lance `sudo ./installer.sh --simuler` puis `--appliquer`, et le kit adapte les chemins, les adresses et la taille de la pile à la maison, règle les applications par API et finit par un auto-contrôle. Mode d'emploi : [installation/LISEZMOI.md](installation/LISEZMOI.md). On y choisit aussi les prénoms du foyer (un profil chacun, plus « Enfants ») et, si on veut, les appareils de la chaîne home cinéma.

Ce qui a été essayé, à partir de cette copie publique (et non de l'installation d'origine) :

- **serveur** : installation complète sur un Raspberry Pi 4 **émulé** (Raspberry Pi OS Lite 64 bits vierge) et dans une machine virtuelle Debian 13 vierge réglée comme un Pi 4 de 4 Go, avec une fausse clé de débrideur : auto-contrôle vert, puis mise à jour d'une version à la suivante, retour arrière et désinstallation complète. « Vert » veut dire que la pile tourne, pas qu'un film arrivera : sans abonnement à un débrideur et sans indexeur, rien n'arrive, et l'auto-contrôle le signale sur une ligne à part ;
- **box** : installation, auto-contrôle et retour arrière contre un faux boîtier CoreELEC (un faux Kodi qui répond comme le vrai), avec les réglages produits par le serveur d'essai ; tests hors ligne du kit.

Ce qui n'a **pas** été essayé : un vrai Raspberry Pi (processeur arm64, carte SD ou disque USB), un vrai PC sous Windows, une vraie box, un vrai compte chez un débrideur et de vrais indexeurs. Le kit est donc à lancer en `--simuler` d'abord, et ses messages « À FAIRE » sont à lire.

## Automatisations

Les minuteries couvrent la qualité (inventaire, audit, remplacements), les langues et les sous-titres, les repères, la box (sauvegarde, chien de garde, nettoyage ciblé), la surveillance et les sauvegardes. Quelques exemples :

| Minuterie | Quand | Rôle |
|---|---|---|
| `media-ameliorer` | toutes les 3 min et à chaque ticket | « Chercher une meilleure qualité » demandé depuis la télé ou la page |
| `media-qualite-audit` | chaque semaine | recherche d'une meilleure version, avec plafond de remplacements |
| `media-reperes` | chaque nuit | calcul des repères « Passer l'intro » et « Épisode suivant » |
| `media-controle-nuit` | chaque matin | contrôle de bout en bout, une seule notification en cas d'anomalie |
| `media-sauvegarde` | chaque nuit | archive chiffrée des configurations, testée ensuite par une restauration à blanc |
| `media-repli-demandes`, `media-repli-series` | toutes les 2 h | demandes introuvables : nouvelle recherche, puis repli progressif |
| `media-remplacements-langue` | chaque nuit | versions en VF seule remplacées par des VF + VO vérifiées |
| `media-restauration-essai` | chaque semaine | reconstruction complète de la pile dans un bac isolé |

Tableau complet : [docs/automatisations.md](docs/automatisations.md).

## Principes d'exploitation

- Tout script qui écrit a un mode `--simuler` (rien n'est écrit) et un mode `--appliquer`, et le plus souvent un `--retour`.
- Rien n'est écrit sur la box pendant une lecture, pause comprise ; un verrou partagé sérialise les écritures.
- Pas de suppression automatique de média : les remplacements passent par la corbeille de Radarr, et la page ne peut supprimer que des titres servis par le débrideur, jamais un fichier local.
- Les recherches sur les indexeurs ont un budget horaire partagé entre les tâches de fond et les demandes faites à la main.
- Ports publiés sur l'adresse locale et `127.0.0.1` seulement ; conteneurs sans gain de privilèges ; un échec d'unité envoie une notification.
- Les secrets vivent dans `secrets/`, hors du dépôt. Le script qui produit cette copie bloque la publication s'il y retrouve une valeur de ces fichiers.

## Limites et avertissement

- C'est une installation personnelle : les scripts supposent ses chemins, son réseau et son matériel. Il faut lire avant de lancer, et toujours commencer par `--simuler`.
- Le projet dépend d'un service de débridage (ici AllDebrid) et d'indexeurs ; sans eux, seules la page, Kodi et la bibliothèque locale fonctionnent.
- Certaines fonctions récentes n'ont pas été vérifiées en conditions réelles : l'allumage du téléviseur par le réseau, l'interface épurée de la box, « Choisir la version » sur la box et l'enchaînement des épisodes (posés téléviseur éteint, sans contrôle à l'écran), la lecture dans VLC et Infuse sur un vrai iPhone (seul le moteur de Safari a été essayé, sous Linux). Le détail est dans chaque page de documentation.
- Sécurité des unités : sur la machine d'origine (24/12/2026), presque toutes les unités tournent en root ; 55 services sur 82 ont un système de fichiers en lecture seule et des droits réduits, les autres pas encore. Les tests de la nuit parlent à de faux serveurs : ils ne prouvent rien sur la vraie box, le vrai débrideur ni les vrais indexeurs.
- Accès à distance : dans l'installation d'origine, la page est joignable hors de la maison par un réseau privé virtuel dont le relais arrive comme une connexion locale ; elle y est donc ouverte **sans identifiant**, contrairement à ce que prévoit le code pour « ailleurs ». C'est acceptable seulement si ce réseau privé ne contient que des appareils de confiance.
- Les patchs de l'habillage visent des versions précises d'Arctic Fuse 3 et de TMDb Helper ; une mise à jour peut les rendre inopérants (`scripts/af3-patchs.sh --verifier` le détecte).
- L'assistant suppose un modèle local servi par Ollama sur la même machine ; sans lui, la page revient à une recherche par règles.
- Les commentaires du code sont en français et gardent des références au journal de travail d'origine (dates, noms de chantiers).
- Chacun est responsable de l'usage qu'il fait de ces outils et du respect du droit d'auteur dans son pays.

## Crédits

Radarr, Sonarr, Prowlarr, Bazarr, Recyclarr et les guides TRaSH, Cleanuparr, Decypharr, Byparr, Ombi, Trailarr, Homepage, ntfy, Diun, Samba (image crazymax), yt-dlp, FFmpeg, dovi_tool, Ollama, Kodi, CoreELEC, l'habillage Arctic Fuse 3 et TMDb Helper de jurialmunkey, les icônes Lucide (licence ISC, [`config/homepage/icons/LICENSE-lucide.txt`](config/homepage/icons/LICENSE-lucide.txt)).
