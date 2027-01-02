<p align="center"><img src="docs/visuels/ouverture.svg" alt="Stack-Media. La séance est à la maison. Une salle de cinéma dans le noir, traversée par le faisceau d'un projecteur." width="100%"></p>

# Stack-Media

**Une médiathèque personnelle, hébergée à la maison, qui se comporte comme un service de streaming.** On demande un film ou une série depuis le téléphone ou la télé, et il arrive dans Kodi, le lecteur de la télé, dans la meilleure qualité disponible, avec les bonnes langues et les bons sous-titres. C'est la copie publique et nettoyée d'une installation réelle : un projet personnel publié tel quel, pas un produit fini. Première version stable : **1.0.0** ([journal des versions](CHANGELOG.md)). Un [kit d'installation](#installer-chez-soi) l'accompagne ; il n'a encore été essayé que sur des machines virtuelles et contre une fausse box.

<p align="center">
<a href="#demander-un-film-ou-une-série">Demander</a> ·
<a href="#obtenir-la-meilleure-version">Trouver</a> ·
<a href="#regarder-sur-la-télé-ou-le-téléphone">Regarder</a> ·
<a href="#architecture-et-automatisations">En coulisses</a> ·
<a href="#installer-chez-soi">Installer</a> ·
<a href="#limites-et-avertissement">Limites</a> ·
<a href="#crédits-et-licences">Crédits</a> ·
<a href="docs/">Documentation</a> ·
<a href="CHANGELOG.md">Versions</a>
</p>

<p align="center"><img src="docs/visuels/ecrans.webp" alt="Un téléviseur affiche une liste de films libres, Sintel sélectionné ; à ses côtés, deux téléphones montrent l'accueil de la page, avec Big Buck Bunny à la une, et la fiche de Tears of Steel avec le bouton « Lire sur la TV »." width="100%"></p>

De vraies captures dans un décor dessiné, avec des films libres et des **données de démonstration**.

<details>
<summary><b>Toutes les captures, et comment elles ont été faites</b></summary>

- **Demander et suivre** : [accueil](docs/captures/pwa-accueil.jpg), [recherche](docs/captures/pwa-recherche.jpg), [fiche d'un titre à demander](docs/captures/pwa-fiche.jpg), [suivi d'une demande](docs/captures/pwa-suivi.jpg), [Ombi](docs/captures/ombi-decouvrir.png).
- **Choisir et regarder** : [fiche d'un titre de la médiathèque](docs/captures/pwa-fiche-mediatheque.jpg), [Choisir la version](docs/captures/pwa-versions.jpg) (versions d'exemple), [sur le téléphone](docs/captures/pwa-sur-ce-telephone.jpg), [télécommande](docs/captures/pwa-telecommande.jpg).
- **Présentation** : [Réglages › Apparence](docs/captures/pwa-reglages.jpg), [mode clair](docs/captures/pwa-clair.jpg), [sur ordinateur](docs/captures/pwa-ordinateur.jpg).
- **Style Verre** (par défaut depuis le 28/12, Classique au choix dans Réglages › Apparence › Style) : [accueil](docs/captures/pwa-verre-accueil.jpg), [fiche](docs/captures/pwa-verre-fiche.jpg), [Bilan](docs/captures/pwa-verre-bilan.jpg) et [Sorties](docs/captures/pwa-verre-sorties.jpg).
- **Sur la télé** (Kodi, habillage Arctic Fuse 3 en 3.8.8 sur fond noir) : [accueil](docs/captures/box-accueil.jpg), [fiche](docs/captures/box-fiche.jpg) et [liste](docs/captures/box-liste.jpg), avec l'heure de fin du film. Voir [docs/box-kodi.md](docs/box-kodi.md).

Les captures de la page viennent de la vraie page : films libres de droits ou du domaine public, demandes « en cours » simulées, aucune note, aucun historique de visionnage, profil principal affiché « Parent ». Les captures du style Verre font exception : elles montrent la vraie page d'un foyer, avec ses affiches, son prénom et son Bilan de visionnage, publiés avec l'accord de son propriétaire. Aucune écriture n'est partie vers le serveur pendant les prises de vue. Sur la télé, la fiche et la liste montrent des films libres de la fondation Blender. L'[accueil de la télé](docs/captures/box-accueil.jpg) montre une vraie médiathèque, publiée avec l'accord de son propriétaire.

</details>

<p align="center"><img src="docs/visuels/acte-1.svg" alt="Acte I : Demander" width="100%"></p>

## Demander un film ou une série

Tout commence par une envie de film. On ouvre « Mes demandes », une page web qui s'installe sur le téléphone comme une application, et on appuie sur un bouton.

<p align="center"><img src="docs/visuels/scene-demander.webp" alt="Trois téléphones côte à côte : la fiche d'Elephants Dream avec le bouton « Demander », le suivi de la demande Cosmos Laundromat à 42 %, et le choix entre trois versions de Tears of Steel." width="100%"></p>

- **Un seul bouton doré par fiche**, selon l'état du titre : « Demander », « Me prévenir », « Reprendre » ou « Lire sur la TV ». Une série entière se demande d'un geste.
- **Un suivi étape par étape** : Demandé › Recherche d'une version › Version choisie › Récupération › Prêt à regarder, avec « Et ensuite ? » pour savoir ce qui vient.
- **Des notifications qui se taisent** : le téléphone ne sonne que pour « disponible » et les vraies pannes. Le reste est repris le lendemain à 07:30 dans un bilan du matin, sans son.

<details>
<summary><b>Recherche, assistant et autres façons de demander</b></summary>

- La recherche tolère les fautes de frappe.
- Un assistant répond aux questions en langage naturel. Il est servi par un modèle local et ne propose que des titres présents dans les données.
- On peut aussi demander depuis Kodi (fiche TMDb Helper, menu contextuel) ou depuis le portail Ombi.
- La page a une présentation épurée, un mode clair, sombre ou automatique, une mise en page pour téléphone, tablette et ordinateur, et des raccourcis clavier.

</details>

<details>
<summary><b>Un profil par personne, des notes et des suggestions</b></summary>

- Chacun a sa liste, ses notes, ses suggestions et son bilan du matin, sur la page comme sur la télé (« Qui regarde ? » à l'allumage).
- Il n'y a pas de mot de passe entre les profils. Le profil Enfants ne voit que les titres familiaux.
- Les notes et l'état vu / non vu se modifient depuis la page, puis sont envoyés à Kodi quand la box est libre.
- Pour découvrir : suggestions « Pour toi », collections intelligentes, bilan de visionnage.

</details>

Pour aller plus loin : [la page « Mes demandes »](docs/pwa.md).

<p align="center"><img src="docs/visuels/acte-2.svg" alt="Acte II : Trouver la meilleure copie" width="100%"></p>

## Obtenir la meilleure version

La demande est partie, la pile prend le relais. Elle interroge des **indexeurs** (des catalogues de versions disponibles), retient la meilleure et la confie à un **débrideur** : un service en ligne sur abonnement, ici AllDebrid, qui récupère le fichier et le met à disposition.

<p align="center"><img src="docs/visuels/trajet.svg" alt="Le trajet d'un film en cinq étapes : demandé, recherche d'une version, version choisie, récupération, prêt à regarder" width="100%"></p>

- **La meilleure qualité que la box sait lire**, en image comme en son. Quand une meilleure version apparaît, elle peut remplacer l'ancienne.
- **La bonne langue** : version originale sous-titrée pour les films étrangers, version française pour les films français, japonais sous-titré pour les animés, français et langue d'origine (MULTi) pour les dessins animés.
- **Le dernier mot reste au spectateur** : « Choisir la version » montre toutes les versions connues, et « Garder mon choix » protège la sienne des remplacements automatiques.

<details>
<summary><b>Qui fait quoi, et où est le fichier</b></summary>

Prowlarr cherche, Radarr (films) et Sonarr (séries) choisissent, Decypharr fait passer la version retenue par le débrideur. Le fichier est monté, pas copié : la bibliothèque contient des liens symboliques, c'est-à-dire des raccourcis vers le fichier.

On choisit ensuite comment regarder :

- **tout de suite**, en streaming, si la version est déjà en cache chez le débrideur ;
- **dans la médiathèque**, en l'y ajoutant ;
- **« Garder sur le disque »**, pour une copie locale vérifiée à l'octet, y compris d'une série entière : chaque épisode est copié et vérifié au même chemin que le lien qu'il remplace.

« Choisir la version » fonctionne pour un film, un épisode ou une saison. La liste donne la taille, l'image, le son, les langues et la disponibilité immédiate (« Prête » ou non). On regarde une version tout de suite, ou on la garde.

</details>

<details>
<summary><b>L'ordre de préférence, et les titres introuvables</b></summary>

- **Image** : Dolby Vision profil 7 FEL (couche d'amélioration complète), puis MEL (couche minimale), puis profil 8, puis HDR10.
- **Son** : TrueHD Atmos, DTS:X ou DTS-HD MA.
- **Montée en qualité** : des files de remplacement remontent les titres vers une meilleure version quand elle apparaît, sous plafond et budget de requêtes.
- **Demande introuvable** : elle est recherchée de nouveau, puis acceptée par paliers. Une version correcte au bout de 24 h, une autre langue au bout de 72 h, remplacée quand la bonne version arrive.

</details>

<details>
<summary><b>Langues, sous-titres et santé des fichiers</b></summary>

- Bazarr complète les sous-titres selon la langue audio réelle.
- Les pistes mal étiquetées ont été identifiées par écoute, avec une reconnaissance de langue locale.
- Un traitement de nuit remplace les versions en français seul (VF) par des versions avec français et langue d'origine (VF + VO), vérifiées avant et après import, avec retour automatique en cas d'échec.
- La nuit, chaque film et épisode est vérifié : lisible, complet, bonne durée, langues. La page propose, rien n'est supprimé tout seul.

</details>

Pour aller plus loin : [qualité et langues](docs/qualite-et-langues.md).

<p align="center"><img src="docs/visuels/acte-3.svg" alt="Acte III : Éteindre la lumière" width="100%"></p>

## Regarder, sur la télé ou le téléphone

Le titre est prêt, il ne reste qu'à s'installer. Sur la télé, Kodi tourne sur une petite box sous CoreELEC. Sur le téléphone, c'est l'original d'abord, dans VLC ou Infuse.

<p align="center"><img src="docs/visuels/scene-salon.webp" alt="Un salon dans la pénombre : le téléviseur affiche la fiche de Tears of Steel ; au premier plan, un téléphone montre la télécommande de la page." width="100%"></p>

- **Sur la télé** : un accueil réduit à 8 rangées, « Passer l'intro », « Aller à la scène » quand un film cache une scène dans son générique, l'enchaînement des épisodes, un profil Enfants, et une séance hebdomadaire de bandes-annonces.
- **Avec le téléphone en main** : une télécommande complète, « Lire sur la TV », et des phrases libres comme « lance tel film en VO ».
- **Pour l'image et le son** : un [guide home cinéma](installation/GUIDE-HOME-CINEMA.md) simple, pour vérifier qu'ils arrivent intacts jusqu'au téléviseur et à la barre de son.

Une partie de ces fonctions n'a pas encore été vérifiée en conditions réelles : la liste est dans [« Limites et avertissement »](#limites-et-avertissement).

<details>
<summary><b>La télé en détail</b></summary>

- L'habillage Arctic Fuse 3 est retouché par des patchs réversibles.
- L'enchaînement des épisodes est calculé sur la médiathèque.
- Un panneau affiche les infos techniques de ce qu'on regarde.
- Un mode secours prend le relais quand le serveur est éteint.
- Pendant un film ou un épisode, la position est notée chaque minute : une coupure de courant ne la fait plus perdre.
- Le téléviseur s'allume (Wake-on-LAN, un réveil par le réseau) et s'éteint par le réseau, avec une extinction automatique quand rien n'est regardé. La télécommande du téléphone a son bouton Allumer / Éteindre.
- Les phrases libres sont traduites en actions prises dans une liste fermée.
- Une fiche de la chaîne home cinéma de la maison sert à l'affichage.

Voir [box Kodi et téléviseur](docs/box-kodi.md).

</details>

<details>
<summary><b>Le téléphone en détail</b></summary>

- L'original s'ouvre dans VLC ou Infuse, avec un contrôle avant lecture et un journal « pourquoi ça n'a pas marché ».
- On peut aussi lire dans le navigateur (HLS converti à la volée) ou télécharger l'original.
- Les fichiers passent par un petit service séparé : un redémarrage de la page ne coupe plus une lecture.

Voir [regarder sur le téléphone](docs/telephone.md).

</details>

<p align="center"><img src="docs/visuels/coulisses.svg" alt="En coulisses" width="100%"></p>

## Architecture et automatisations

Une machine Linux fait tout tourner : 20 services Docker Compose et plusieurs dizaines de minuteries systemd, les tâches programmées de Linux. Dans le schéma, `porte` est le point d'entrée de la page « Mes demandes » ; il envoie aussi les fichiers lus sur le téléphone.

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

    classDef ecran fill:#D4A54A,stroke:#8A6A2C,color:#000000
    classDef service fill:#0E0E10,stroke:#D4A54A,color:#F5F0E6
    classDef dehors fill:#2A2A2E,stroke:#A8A29A,color:#F5F0E6
    class tel,tv ecran
    class porte,demandes,ombi,arr,prowlarr,decypharr,biblio,samba,stream,bazarr,ntfy,timers service
    class idx,debrid dehors
```

En laiton, les écrans de la maison ; en noir, le serveur ; en gris, les services extérieurs. Services, ports, réseau et stockage sont décrits dans [docs/architecture.md](docs/architecture.md).

### La régie de nuit

Les minuteries (fichiers `scripts/media-*.timer` et `scripts/media-*.path`) couvrent la qualité (inventaire, audit, remplacements), les langues et les sous-titres, les repères, la box (sauvegarde, chien de garde, nettoyage ciblé), la surveillance et les sauvegardes. Quelques exemples :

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

<details>
<summary><b>Surveillance, tests et sauvegardes</b></summary>

- Un tableau de bord Homepage et des notifications ntfy.
- Des tests hors ligne chaque nuit, en bac à sable : plus de 300 séries, rejouées en entier avant chaque version publiée.
- Un contrôle de bout en bout chaque matin.
- Des sauvegardes relues chaque nuit, et la pile entière reconstruite chaque semaine dans un bac isolé.
- Une partie des unités systemd en bac à sable : l'état exact est dans [« Limites et avertissement »](#limites-et-avertissement).

Voir [sauvegardes, essais de restauration et contrôles](docs/sauvegarde-et-restauration.md).

</details>

<details>
<summary><b>Les composants, dossier par dossier</b></summary>

| Dossier | Contenu | Documentation |
|---|---|---|
| [`compose.yaml`](compose.yaml) | la pile : Decypharr, Prowlarr, Byparr, Radarr, Sonarr, Bazarr, Recyclarr, Cleanuparr, Ombi, Trailarr, Samba, Homepage, ntfy, Diun, Lingarr et les services maison | [architecture](docs/architecture.md) |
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

</details>

<details>
<summary><b>Les règles de la maison (principes d'exploitation)</b></summary>

- Tout script qui écrit a un mode `--simuler` (rien n'est écrit) et un mode `--appliquer`, et le plus souvent un `--retour`.
- Rien n'est écrit sur la box pendant une lecture, pause comprise ; un verrou partagé sérialise les écritures.
- Pas de suppression automatique de média : les remplacements passent par la corbeille de Radarr, et la page ne peut supprimer que des titres servis par le débrideur, jamais un fichier local.
- Les recherches sur les indexeurs ont un budget horaire partagé entre les tâches de fond et les demandes faites à la main.
- Ports publiés sur l'adresse locale et `127.0.0.1` seulement ; conteneurs sans gain de privilèges ; un échec d'unité envoie une notification.
- Les secrets vivent dans `secrets/`, hors du dépôt. Le script qui produit cette copie bloque la publication s'il y retrouve une valeur de ces fichiers.

</details>

<p align="center"><img src="docs/visuels/monter-sa-salle.svg" alt="Monter sa salle" width="100%"></p>

## Installer chez soi

**Ce qu'il faut réunir :**

- une machine Linux avec systemd et Docker Compose, et une bibliothèque montée ;
- un compte chez un débrideur et des indexeurs : sans eux, aucun film n'arrive ;
- pour la télé, une box CoreELEC avec Kodi 21, Arctic Fuse 3 et TMDb Helper.

### Avec le kit

Le dossier [`installation/`](installation/LISEZMOI.md) contient un kit qui fait l'essentiel de la mise en route, pour un Raspberry Pi 4 (4 Go suffisent), un PC sous Linux ou Windows (WSL, le Linux intégré à Windows), puis une box Ugoos AM6B+ sous CoreELEC.

```bash
git clone --depth 1 https://github.com/Dionyware/Stack-Media.git kit-media
cd kit-media/installation/serveur
cp maison.env.exemple maison.env
cp secrets-maison.env.exemple secrets-maison.env
chmod 600 secrets-maison.env
# remplir les deux fichiers, puis :
sudo ./installer.sh --simuler     # ne change rien, montre ce qui sera fait
sudo ./installer.sh --appliquer
```

Dans les réglages, on choisit aussi les prénoms du foyer (un profil chacun, plus « Enfants ») et, si on veut, les appareils de la chaîne home cinéma. Le kit adapte les chemins, les adresses et la taille de la pile à la maison, règle les applications par API, finit par un auto-contrôle et liste ce qui reste « À FAIRE » à la main.

**Commencer ici : [le mode d'emploi du kit](installation/LISEZMOI.md).**

### Ce qui a été essayé, et ce qui ne l'a pas été

Ces essais partent de cette copie publique, et non de l'installation d'origine.

| | Essayé | **Pas** essayé |
|---|---|---|
| **Serveur** | un Raspberry Pi 4 **émulé** et une machine virtuelle Debian 13, avec une fausse clé de débrideur | un vrai Raspberry Pi (processeur arm64, carte SD ou disque USB), un vrai PC sous Windows |
| **Box** | un faux boîtier CoreELEC | une vraie box |
| **Services** | | un vrai compte chez un débrideur, de vrais indexeurs |

Le kit est donc à lancer en `--simuler` d'abord. Un auto-contrôle « vert » veut dire que la pile tourne, pas qu'un film arrivera ; une ligne à part le précise.

<details>
<summary><b>Le détail des essais du kit</b></summary>

- **Serveur** : installation complète sur un Raspberry Pi 4 émulé (Raspberry Pi OS Lite 64 bits vierge) et dans une machine virtuelle Debian 13 vierge réglée comme un Pi 4 de 4 Go. Auto-contrôle vert, puis mise à jour d'une version à la suivante, retour arrière et désinstallation complète.
- **Box** : installation, auto-contrôle et retour arrière contre un faux boîtier CoreELEC (un faux Kodi qui répond comme le vrai), avec les réglages produits par le serveur d'essai ; tests hors ligne du kit.

</details>

<details>
<summary><b>Installer à la main, sans le kit</b></summary>

**À fournir** : le fichier `.env` (adresse locale, uid et gid, chemins ; modèle [`.env.exemple`](.env.exemple)) et les fichiers de `secrets/` (clé du débrideur, identifiants des indexeurs, accès à la box). Une partie est générée par `scripts/00-preparer.sh` ; la liste des noms est dans [`secrets.exemple/`](secrets.exemple/LISEZMOI.md).

**Dans l'ordre** :

1. préparer (`scripts/00-preparer.sh`) ;
2. compléter les secrets ;
3. construire l'image locale ;
4. démarrer la pile ;
5. relier les applications par API (`scripts/10-relier.py`, `demandes-relier.py`, `ntfy-relier.py`, `ombi-relier.py`) ;
6. installer les minuteries ;
7. préparer la box.

Le détail est dans [docs/installation.md](docs/installation.md).

**À adapter**, car propre à l'installation d'origine : les chemins (`/srv/media-stack`, `/srv/media/...`) et les adresses du réseau local écrits en dur dans les scripts et les unités, le matériel (box, téléviseur, télécommande, disques), les indexeurs. Quelques modules liés à des disques et des données personnels ne sont pas publiés ; les unités qui les appellent sont signalées dans [docs/automatisations.md](docs/automatisations.md).

</details>

### Toute la documentation

[Architecture](docs/architecture.md) · [mise en route](docs/installation.md) · [page « Mes demandes »](docs/pwa.md) · [regarder sur le téléphone](docs/telephone.md) · [box Kodi et téléviseur](docs/box-kodi.md) · [qualité et langues](docs/qualite-et-langues.md) · [automatisations](docs/automatisations.md) · [sauvegardes, essais de restauration et contrôles](docs/sauvegarde-et-restauration.md)

<p align="center"><img src="docs/visuels/avant-la-seance.svg" alt="Avant la séance : limites et avertissement" width="100%"></p>

## Limites et avertissement

À lire avant d'installer quoi que ce soit.

- **Droit d'auteur** : chacun est responsable de l'usage qu'il fait de ces outils et du respect du droit d'auteur dans son pays.
- **Une installation personnelle** : les scripts supposent ses chemins, son réseau et son matériel. Il faut lire avant de lancer, et toujours commencer par `--simuler`.
- **Des services extérieurs nécessaires** : le projet dépend d'un service de débridage (ici AllDebrid) et d'indexeurs. Sans eux, seules la page, Kodi et la bibliothèque locale fonctionnent.

**Pas encore vérifié en conditions réelles** (le détail est dans chaque page de documentation) :

- l'allumage et l'extinction du téléviseur par le réseau ;
- « Aller à la scène » (scène cachée du générique), la reprise après une coupure de courant et la fenêtre « Ton avis ? » de la box, essayées hors box seulement ;
- l'interface épurée de la box, « Choisir la version » sur la box et l'enchaînement des épisodes, posés téléviseur éteint, sans contrôle à l'écran ;
- la lecture dans VLC et Infuse sur un vrai iPhone : seul le moteur de Safari a été essayé, sous Linux.

**Sécurité** :

- **Droits des unités** : presque toutes les unités tournent en root. Dans le dépôt (31/12/2026), 110 services sur 129 ont un système de fichiers protégé en écriture par systemd, les autres pas encore.
- **Portée des tests** : ceux de la nuit parlent à de faux serveurs. Ils ne prouvent rien sur la vraie box, le vrai débrideur ni les vrais indexeurs.
- **Accès à distance** : la page n'est joignable hors de la maison que par un réseau privé virtuel (Tailscale). Par défaut, un appareil qui arrive par ce chemin doit donner les identifiants de la page ; la variable `PORTE_TAILNET_CONFIANCE` de la porte, vide par défaut, dispense un par un les appareils de confiance.

**Bon à savoir** :

- Les patchs de l'habillage visent des versions précises d'Arctic Fuse 3 et de TMDb Helper. Une mise à jour peut les rendre inopérants (`scripts/af3-patchs.sh --verifier` le détecte).
- L'assistant suppose un modèle local servi par Ollama sur la même machine. Sans lui, la page revient à une recherche par règles.
- Les commentaires du code sont en français et gardent des références au journal de travail d'origine (dates, noms de chantiers).

<p align="center"><img src="docs/visuels/generique.svg" alt="Générique : crédits et licences" width="100%"></p>

## Crédits et licences

**Avec** : Radarr, Sonarr, Prowlarr, Bazarr, Recyclarr et les guides TRaSH, Cleanuparr, Decypharr, Byparr, Ombi, Trailarr, Homepage, ntfy, Diun, Lingarr, Samba (image crazymax), yt-dlp, FFmpeg, dovi_tool, Ollama, Kodi, CoreELEC, l'habillage Arctic Fuse 3 et TMDb Helper de jurialmunkey, les icônes Lucide (licence ISC, [`config/homepage/icons/LICENSE-lucide.txt`](config/homepage/icons/LICENSE-lucide.txt)).

**À l'écran** : *Elephants Dream*, *Big Buck Bunny*, *Sintel*, *Tears of Steel* et *Cosmos Laundromat*, films libres de la fondation Blender (© Blender Foundation, licence Creative Commons Attribution).

**Code repris de Moonlight** (auteur : Skolven), sous licence GPL-2.0-or-later ([texte de la licence](docs/licences/GPL-2.0.txt)), adapté ; l'origine est notée en tête ou à côté de chaque passage :

- [`box/kit/plugin.video.mes.demandes/mes_sagas.py`](box/kit/plugin.video.mes.demandes/mes_sagas.py) : sagas ;
- [`box/kit/service.reperes.saut/`](box/kit/service.reperes.saut/CREDITS.txt) : question « Ton avis ? » en fin de film ([`note_fin.py`](box/kit/service.reperes.saut/resources/lib/note_fin.py)), fenêtres du bouton « Aller à la scène » ([`saut.py`](box/kit/service.reperes.saut/resources/lib/saut.py)), position rendue après une coupure de courant ([`coupure.py`](box/kit/service.reperes.saut/resources/lib/coupure.py)) ;
- [`scripts/reperes/mkv_index.py`](scripts/reperes/mkv_index.py) et une partie de [`scripts/reperes/reperes_lib.py`](scripts/reperes/reperes_lib.py) : recherche des scènes cachées ;
- [`box/kit/plugin.video.mes.disques/systeme.py`](box/kit/plugin.video.mes.disques/systeme.py) : éjection et place des disques ; [`seul.py`](box/kit/plugin.video.mes.disques/seul.py) et [`sante.py`](box/kit/plugin.video.mes.disques/sante.py) : films présents sur un seul disque, santé des disques ;
- [`scripts/fonctions/calendrier.py`](scripts/fonctions/calendrier.py) : rappel de la veille et agenda « Mes suivis » ;
- [`scripts/qualite/atmos_oamd.py`](scripts/qualite/atmos_oamd.py) : position des sons Atmos (format étudié dans truehdd et oamd, par Rainbaby, licence Apache 2.0).

## License

This project is licensed under the GNU General Public License v3.0.
See the [LICENSE](LICENSE) file for details.

Les add-ons Kodi du kit portent chacun leur licence, indiquée dans leur `addon.xml` (GPL ou, pour les sons, CC0) ; le code repris, les icônes et les images de films gardent celle de leur origine, indiquée ci-dessus.
