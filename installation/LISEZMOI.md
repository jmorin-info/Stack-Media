# Installer la pile média chez soi : guide pas à pas

Ce kit installe le **serveur** de la maison : il trouve les films et séries, les rend lisibles sur la box, gère la page « Mes demandes » sur le téléphone et envoie les notifications. Ensuite, le kit de la **box** télé (`installation/box/`, voir son propre [LISEZMOI](box/LISEZMOI.md)) relie la box à ce serveur.

Ordre à suivre : **0. « Avant de commencer »** (ci-dessous), **1. le serveur** (ce guide), **2. la box**.

---

## Avant de commencer (à lire en entier : 10 min)

### Comment ça marche, en trois lignes
1. Sur le téléphone, on demande un film dans la page « Mes demandes ».
2. Le serveur le cherche dans des catalogues en ligne (les **indexeurs**), puis le fait mettre à disposition par un **service de débridage**, un service payant qui garde les fichiers sur ses propres serveurs.
3. La box télé le lit en continu depuis ce service, à travers le serveur, comme une vidéo en ligne : rien n'est téléchargé en entier à la maison.

**Sans service de débridage payant et sans au moins un indexeur, l'installation se termine quand même « au vert », mais aucun film n'arrive.** L'auto-contrôle de la fin le dit (ligne « PRÊT À RECEVOIR UN FILM »).

### Le matériel
- le **serveur** : un Raspberry Pi 4 (4 Go) avec son alimentation officielle, un SSD en USB de 120 Go ou plus et un câble Ethernet (voir « Quel serveur choisir ? ») ;
- la **box télé** Ugoos AM6B+, une carte microSD de 8 Go ou plus, un cure-dent (voir [box/LISEZMOI.md](box/LISEZMOI.md)) ;
- un **ordinateur** pour préparer le SSD et la carte, et pour taper les commandes ;
- un **téléphone** (Android ou iPhone) ;
- une **box Internet** dont on connaît le mot de passe d'administration (pour réserver des adresses).

### Les comptes à créer soi-même (le kit ne peut pas le faire)
1. **Le service de débridage : AllDebrid**, seul service pris en charge. **Compte payant obligatoire** (abonnement). Une fois abonné : alldebrid.com > Mon compte > Clés API > créer une clé, et la recopier dans `secrets-maison.env` (étape 4).
2. **Au moins un indexeur**. Deux familles :
   - les indexeurs **privés** : sur inscription (parfois sur invitation, parfois payants), les plus fiables. Le kit en règle **deux tout seul** si l'on y a un compte : TorrentLeech (identifiant et mot de passe) et C411 (clé API), à recopier dans `secrets-maison.env` ;
   - les indexeurs **publics** : sans compte, à ajouter à la main **après** l'installation, dans Prowlarr : ouvrir `http://ADRESSE-DU-PI:9696` dans le navigateur de l'ordinateur > *Indexeurs* (*Indexers* si l'interface est en anglais) > *Ajouter un indexeur* (*Add Indexer*) > choisir dans la liste (filtres langue « French » pour des films en français, et « Public ») > *Tester* (*Test* : une coche verte doit apparaître) > *Enregistrer* (*Save*). Ils sont moins fiables ; certains se protègent par Cloudflare et ne marchent pas sur un Pi 4 de 4 Go.
   Le kit ne fournit pas de liste d'indexeurs : chacun choisit ceux qui sont disponibles et autorisés chez lui, et ne demande que ce qu'il a le droit de regarder.
3. Facultatifs et gratuits : **opensubtitles.com** (sous-titres, étape 6), l'application **ntfy** sur le téléphone (notifications, étape 6), un compte **Docker Hub** (seulement si le téléchargement des programmes bloque, étape 5).

### Ce que ça coûte (ordre de grandeur)
- **Matériel** : de l'ordre de 100 à 150 € pour le serveur (Pi, alimentation, SSD), et autant pour la box télé. Rien si l'on réutilise un PC déjà allumé jour et nuit.
- **Service de débridage** : un abonnement de quelques euros par mois.
- **Indexeurs privés** : de gratuit à quelques euros par mois selon le site.
- **Électricité** : environ 15 € par an pour un Pi.

### Le temps à prévoir
- comptes (débrideur, indexeurs) : 30 min ;
- serveur : environ 1 h, dont 20 à 40 min d'attente ;
- box télé : 1 à 2 h ;
- **en tout, une demi-journée**. Ensuite, un film demandé arrive en général en quelques minutes.

### Petit lexique
| Mot | Ce que c'est |
|---|---|
| **service de débridage** (débrideur) | service payant en ligne qui récupère les fichiers à notre place et les rend lisibles en continu. Ici : AllDebrid |
| **indexeur** | site qui répertorie les fichiers disponibles ; le serveur y cherche les films demandés |
| **clé API** | long code personnel qui permet à un programme d'utiliser un compte sans son mot de passe. À garder secret |
| **Prowlarr** | le programme du serveur qui gère les indexeurs (page `http://ADRESSE-DU-PI:9696`) |
| **Radarr**, **Sonarr** | les programmes qui suivent les films (Radarr) et les séries (Sonarr) |
| **Bazarr** | le programme qui trouve les sous-titres |
| **ntfy** | l'application de notifications du téléphone (« film prêt ») |
| **adresse IP** | le numéro d'un appareil sur le réseau de la maison, par exemple `192.168.1.50` |
| **réserver une adresse** (bail DHCP fixe) | régler la box Internet pour qu'un appareil garde toujours la même adresse |
| **terminal** | fenêtre où l'on tape des commandes (PowerShell sous Windows, Terminal sur Mac) |
| **ssh** | commande pour piloter le serveur (ou la box télé) depuis l'ordinateur, par le réseau |
| **sudo** | mot placé devant une commande pour l'exécuter avec les droits d'administrateur ; il demande le mot de passe de **votre compte** sur le serveur |
| **nano** | éditeur de texte du terminal : Ctrl+O puis Entrée pour enregistrer, Ctrl+X pour quitter |
| **certificat** | petit fichier à installer une fois sur le téléphone pour qu'il fasse confiance à la page sécurisée (HTTPS) du serveur |
| **CoreELEC**, **Kodi** | le logiciel de la box télé (CoreELEC) et son lecteur de films (Kodi) |
| **WSL**, **BIOS** | (voie Windows seulement) le Linux intégré à Windows ; le réglage de démarrage du PC où l'on active la virtualisation |
| **Docker**, **conteneur** | la façon dont les programmes du serveur sont installés, chacun dans sa boîte ; rien à faire soi-même |

---

## Quel serveur choisir ?

**Recommandation : le Raspberry Pi 4 (4 Go), démarré sur un SSD en USB et branché en câble Ethernet.**

| | Raspberry Pi 4, 4 Go | PC sous Windows |
|---|---|---|
| Pile installée | profil réduit « pi4-4go » : 13 services sur 19 | pile complète (si 8 Go de mémoire ou plus) |
| Mémoire mesurée | 1,7 Go utilisés au maximum sur 3,9 Go pendant les essais (Pi 4 émulé, 23/12) ; environ 1,85 Go prévus avec une grande bibliothèque | 2,5 Go utilisés pendant l'essai (PC virtuel de 8 Go) |
| Fonctionne seul, jour et nuit | oui : rien d'autre ne tourne dessus | Windows Update redémarre le PC ; la veille est à couper ; la pile tourne dans WSL (sous-système Linux) |
| La box lit la bibliothèque | oui, directement | seulement si l'on **désactive le partage de fichiers de Windows** : Windows et la box se disputent le même port (445) |
| Électricité | 5 à 7 W (environ 15 € par an) | 30 à 60 W (environ 70 à 140 € par an) |
| Essayé | oui, sur un Pi 4 **émulé** avec Raspberry Pi OS Lite 64 bits vierge (Bookworm et Trixie) : Docker installé par le kit, installation complète, auto-contrôle vert, mise à jour, retour, désinstallation. **Pas encore sur un vrai Pi** | **non** : le script Windows n'a jamais tourné sur un vrai Windows |

**Ce que le Pi 4 de 4 Go n'a pas**, par rapport à l'installation complète :
- les bandes-annonces dans Kodi ;
- la lecture des films dans le navigateur du téléphone (la page « Mes demandes » reste entière) ;
- l'interface Ombi ;
- le contournement de Cloudflare pour certains sites d'indexeurs publics ;
- le nettoyage automatique des téléchargements bloqués ;
- les tâches de nuit lourdes : saut des génériques calculé sur le serveur, contrôle d'intégrité.

L'essentiel est là : demander un film, le regarder sur la box en 4K, les sous-titres, les notifications. Détails et chiffres : [PORTABILITE.md](PORTABILITE.md).

Le PC Windows vaut mieux seulement s'il est déjà allumé jour et nuit, sous Windows 11, avec 8 Go ou plus, et si l'on tient aux bandes-annonces. Un Pi 4 de 8 Go ou un Pi 5 ferait aussi tourner la pile complète : le kit le détecte seul.

---

## Avec un Raspberry Pi (durée : environ 1 h, dont 20 à 40 min d'attente)

### Il faut
- un Raspberry Pi 4 (4 Go ou plus) avec son alimentation officielle ;
- un **SSD en USB** de 120 Go ou plus, branché sur une prise **bleue** (USB 3) ;
- un câble Ethernet vers la box Internet ;
- un ordinateur pour préparer le SSD.

### 1 et 2. Préparer le Pi et réserver son adresse (30 min)
Suivre **[serveur/PREPARER-LE-PI.md](serveur/PREPARER-LE-PI.md)** : écrire Raspberry Pi OS Lite (64-bit) sur le SSD avec Raspberry Pi Imager (nom `serveur-media`, SSH activé), démarrer le Pi **sans carte SD**, réserver son adresse dans la box Internet (par exemple `192.168.1.50`), et que faire si le Pi ne démarre pas sur le SSD.

### 3. Se connecter au Pi
Depuis l'ordinateur, dans un terminal (PowerShell sous Windows) :

    ssh utilisateur@192.168.1.50

### 4. Récupérer le kit et le régler (10 min)

    sudo apt-get update
    sudo apt-get install -y git
    git clone --depth 1 https://github.com/jmorin-info/Stack-Media.git kit-media
    cd kit-media/installation/serveur
    cp maison.env.exemple maison.env
    cp secrets-maison.env.exemple secrets-maison.env
    chmod 600 secrets-maison.env
    nano maison.env

Si le kit a été fourni sur une clé USB ou en archive, le copier sur le Pi à la place du `git clone`.

Dans `maison.env`, chaque réglage est expliqué. Le plus souvent, on laisse tout tel quel, sauf :
- `MAISON_NOM` ;
- `FOYER_ADULTES` : les prénoms des adultes de la maison, séparés par des virgules, par exemple `FOYER_ADULTES="Alex,Sam"`. Chacun aura **son profil** (voir « Les profils du foyer » plus bas). Le premier est la personne qui s'occupe du serveur : elle seule reçoit aussi les nouvelles techniques. Un profil « Enfants » est ajouté d'office ;
- `CHAINE_LECTEUR`, `CHAINE_TV`, `CHAINE_BARRE` (facultatif) : la marque et le modèle de la box, du téléviseur et de la barre de son, par exemple `CHAINE_BARRE="Samsung HW-Q990C"`. Laisser vide si on ne sait pas : cela se remplit plus tard (voir « Le home cinéma » plus bas) ;
- `BOX_IP`, l'adresse de la box télé (à remplir plus tard si elle n'est pas encore prête) ;
- `PREFERENCE_LANGUE` : `vo` pour la version originale sous-titrée, `vf` pour le doublage français ;
- `QUALITE_MAX` : `2160p` si la télé est 4K, sinon `1080p`.

Puis, de la même façon, `nano secrets-maison.env` :
- `DEBRIDEUR_CLE_API=` : la **clé API d'AllDebrid** (voir « Avant de commencer » ; sans elle, aucun film n'arrive) ;
- si l'on a un compte chez eux : `TORRENTLEECH_UTILISATEUR=` et `TORRENTLEECH_MOT_DE_PASSE=`, ou `C411_CLE_API=` (indexeurs privés réglés automatiquement). Sinon, laisser vide : les indexeurs publics s'ajoutent après l'installation (étape 6).

Ces deux fichiers ne quittent jamais le Pi. Ne les envoyer à personne par message.

Enregistrer avec Ctrl+O puis Entrée, quitter avec Ctrl+X.

### 5. Essai à blanc, puis installation (20 à 40 min)

    sudo ./installer.sh --simuler

Le kit vérifie le Pi (alimentation, disque de démarrage, mémoire), le réseau (câble, DNS, heure), les ports, la clé du débrideur, puis montre ce qu'il va faire, sans rien changer. S'il signale un problème, le message dit quoi faire (voir aussi « Si quelque chose ne va pas » plus bas). Ensuite :

    sudo ./installer.sh --appliquer

**Sur un Raspberry Pi, la première fois**, l'installateur peut s'arrêter tout de suite avec « REDÉMARRAGE NÉCESSAIRE » : il a activé le contrôle de la mémoire des conteneurs (désactivé d'origine sur Raspberry Pi OS). Taper `sudo reboot`, attendre 2 minutes, se reconnecter (`ssh`), revenir dans le dossier (`cd kit-media/installation/serveur`) et relancer `sudo ./installer.sh --appliquer`.

L'installation passe par 17 étapes, chacune affichée avec « OK » :
- Docker ;
- utilisateur et dossiers ;
- copie de la pile ;
- mots de passe internes (générés, jamais affichés) ;
- téléchargement des programmes (environ 2,8 Go sur un Pi) ;
- démarrage ;
- réglage automatique des applications ;
- tâches de nuit ;
- première sauvegarde ;
- **auto-contrôle**.

À la fin, il doit afficher :

    RÉSULTAT : VERT — tout ce qui est automatique fonctionne

c'est-à-dire « **installé** ». Juste en dessous, une seconde ligne dit si une demande peut **vraiment** aboutir :

    PRÊT À RECEVOIR UN FILM : OUI — clé du débrideur acceptée, indexeur(s) qui répondent, une recherche d'essai renvoie des résultats

Si elle dit **NON**, elle liste quoi faire, dans l'ordre (par exemple « aucun indexeur : en ajouter au moins un dans Prowlarr », ou « le compte du débrideur n'est pas payant »). Le faire, puis contrôler avec `sudo ./installer.sh --verifier`. Viennent enfin les lignes « À FAIRE » (ce que seul un humain peut faire, étape 6).

Si une étape échoue, le message dit quoi corriger. On relance la même commande : les étapes déjà faites sont reconnues et passées.

Pendant le téléchargement des programmes, un message « PAUSE : Docker Hub … refuse pour l'instant de nouveaux téléchargements » n'est **pas une panne** : Docker Hub, qui fournit une partie des programmes, limite le nombre de téléchargements par adresse Internet. Le kit prend déjà tout ce qu'il peut ailleurs (registres officiels de secours : il ne reste qu'un ou deux téléchargements sur Docker Hub pour un Pi), puis **attend seul** et réessaie toutes les 5 minutes, pendant une heure au plus, en affichant l'heure du prochain essai. On peut laisser faire, ou couper (Ctrl+C) et relancer plus tard la même commande. Si cela dure : créer un compte gratuit sur hub.docker.com, taper `sudo docker login` (nom et mot de passe du compte), et relancer.

### 6. Les « À FAIRE » de la fin
1. **Mots de passe de la maison** :

       sudo ./installer.sh --identifiants

   les affiche à l'écran (et nulle part ailleurs). Les recopier dans un gestionnaire de mots de passe (Bitwarden, KeePass, celui du téléphone…).
2. **Clé des sauvegardes** : la même commande l'affiche (ligne « Clé de chiffrement des sauvegardes », une suite de lettres et de chiffres). La recopier **telle quelle** dans le gestionnaire de mots de passe : sans elle, une sauvegarde ne se relit pas, et si le Pi meurt elle disparaît avec lui. Ensuite, pour que l'auto-contrôle cesse de la réclamer :

       sudo touch /var/lib/media-bilan/cle-sauvegarde-hors-station.ok

3. **Indexeurs** : si `PRÊT À RECEVOIR UN FILM` dit « aucun indexeur », en ajouter au moins un dans Prowlarr (voir « Avant de commencer », point 2), puis `sudo ./installer.sh --verifier`.
4. **Téléphone, notifications** : installer l'application **ntfy**, ajouter le serveur `http://ADRESSE-DU-PI:2586`, le sujet `media` et le compte `telephone` (mot de passe : point 1). C'est ce qui donne les notifications « film prêt » et les alertes. Chaque adulte peut **en plus** s'abonner à son propre sujet (voir « Les profils du foyer »).
5. **Téléphone, page « Mes demandes »** : ouvrir `http://ADRESSE-DU-PI:8480` et l'ajouter à l'écran d'accueil.
6. **Téléphone, certificat** (pour la version sécurisée de la page, `https://ADRESSE-DU-PI:8484`, nécessaire au micro et à l'installation de la page comme une application) : sur le téléphone, ouvrir `http://ADRESSE-DU-PI:8480/ca-maison.crt`, puis :
   - **Android** : Paramètres > Sécurité > Chiffrement et identifiants > Installer un certificat > Certificat CA, choisir le fichier téléchargé ;
   - **iPhone** : Réglages > « Profil téléchargé » > Installer ; puis Réglages > Général > Informations > Réglages des certificats > activer le certificat de la maison.
   Les intitulés varient selon les marques et les versions ; ce point n'a pas été essayé sur un téléphone avec un serveur installé par le kit.
7. **Sous-titres** : créer un compte gratuit sur opensubtitles.com et l'ajouter dans Bazarr (`http://ADRESSE-DU-PI:6767`, Réglages > Fournisseurs).

### 7. Passer à la box
L'installateur indique à la fin la commande suivante. Il suffit de suivre le guide [installation/box/LISEZMOI.md](box/LISEZMOI.md). Le kit de la box relit tout seul `maison.env`, `secrets-maison.env` et les mots de passe internes du serveur : rien n'est à recopier. Une fois l'adresse de la box connue, la mettre dans `maison.env` (`BOX_IP=`) **puis relancer** `sudo ./installer.sh --appliquer` : c'est ce qui ouvre le partage des films à la box. Même chose si l'adresse de la box change un jour.

### 8. Les profils du foyer

Chaque personne de la maison a son profil dans la page « Mes demandes » : sa liste, ses notes, ses suggestions « Pour toi », ses séries en cours. La médiathèque, elle, reste commune. On change de profil d'un toucher, en haut de la page ; il n'y a **ni mot de passe ni code** (ce n'est pas un contrôle parental). Le profil « Enfants » ne montre que les films et séries familiaux.

- Les profils de départ sont ceux de `FOYER_ADULTES` (plus « Enfants »). On peut en ajouter ou en renommer ensuite depuis la page.
- **Bilan du matin** : chaque matin à 07:30, une notification **sans son** résume la nuit, **pour chacun** : ce qui est arrivé pour lui, ce qui sort ce soir, une ligne pour tout le foyer. Le dimanche, en plus, « Ta semaine ». Seul le premier profil reçoit aussi la santé de la pile (sauvegarde, disques, tâches en échec).
- **Recevoir son bilan sur son téléphone** : dans l'application ntfy, s'abonner au sujet `media-` suivi de l'identifiant du profil, en minuscules et sans accents (par exemple `media-sam` pour Sam ; pour le premier profil, c'est `media-parent`). Même serveur et même compte `telephone` qu'au point 4 de l'étape 6. Puis le dire au serveur, une fois par personne :

      sudo python3 -I /srv/media-stack/scripts/bilan-profils.py --appliquer --abonne sam

  Tant qu'une personne n'est pas déclarée abonnée, ses notifications continuent d'arriver sur le sujet commun `media` : **rien n'est perdu**. Revenir à un seul bilan commun : `sudo python3 -I /srv/media-stack/scripts/bilan-profils.py --retour`.
- **Rattacher une série à une autre personne** (par exemple une série que l'on regardait avant les profils) : `sudo python3 -I /srv/media-stack/scripts/profils-reattribuer.py --simuler --titre "Titre de la série" --de parent --vers sam`, relire, puis la même commande avec `--appliquer`.
- **Sur la télé** : la box affiche « Qui regarde ? » à l'allumage (et sur la touche F7) pour choisir le profil ; voir [box/LISEZMOI.md](box/LISEZMOI.md). Option `QUI_REGARDE=non` dans `box.env` pour ne pas l'avoir.

### 9. Le home cinéma (facultatif)

La page « Mes demandes » et le bilan peuvent dire ce que la chaîne de la maison sait jouer (Dolby Atmos, DTS:X…) et signaler une lecture qui a perdu le Dolby Vision. Pour cela, le serveur a besoin de connaître les appareils : `CHAINE_LECTEUR`, `CHAINE_TV`, `CHAINE_BARRE` dans `maison.env`, puis `sudo ./installer.sh --appliquer`. Le détail (formats « à vérifier », ce que montre l'afficheur de la barre) se complète à la main dans `/srv/media-stack/config/home-cinema/chaine-decodage.json` ; le kit ne remplace jamais ce fichier une fois posé. Mode d'emploi en français simple : [GUIDE-HOME-CINEMA.md](GUIDE-HOME-CINEMA.md). Une barre **Samsung HW-Q990C** est reconnue : ses formats sont préremplis d'après les fiches de Samsung, seul le téléviseur reste à vérifier.

**Rien n'est choisi automatiquement d'après ce fichier** : il sert à l'affichage. Le relevé (chaque matin à 07:05) n'existe qu'avec la box déclarée et `MINUTERIES=complet`.

### 10. La santé des fichiers

Avec la pile complète (PC ou Pi de 8 Go et plus, `MINUTERIES=complet`), un contrôle de nuit vérifie chaque film et épisode (fichier lisible, complet, bonne durée, langues), quelques-uns par nuit, et les résultats s'affichent dans la page, onglet **Bilan > « Santé des fichiers »**. **Rien n'est jamais supprimé ni remplacé tout seul** : la page propose, on décide. Sur un Pi 4 de 4 Go, ce contrôle n'est pas posé (trop lourd).

---

## Avec un PC sous Windows (NON ESSAYÉ SUR UN VRAI WINDOWS)

> **Cette voie n'a jamais tourné sur un vrai Windows.** Ce qui a été vérifié : l'analyse du script (PSScriptAnalyzer), ses parties qui ne demandent pas Windows (essais Pester avec des doublures de Windows), et chacun de ses réglages relu contre la documentation Microsoft de WSL (décembre 2026). Ce qui ne l'a pas été : WSL lui-même, le réseau « miroir » avec Docker, le pare-feu Hyper-V, le redémarrage sans session ouverte. **Pour une installation sans aide, préférer le Raspberry Pi.**

Il faut Windows 11 (version 22H2 ou plus récente), 8 Go de mémoire au moins, la virtualisation activée dans le BIOS, un câble Ethernet et 40 Go libres. **Docker Desktop ne doit pas être lancé.**

1. Régler l'adresse fixe du PC dans la box Internet (comme à l'étape 2 du Pi).
2. Télécharger le kit (bouton « Code > Download ZIP » sur github.com/jmorin-info/Stack-Media) et le décompresser. Dans `installation\serveur`, copier `maison.env.exemple` en `maison.env` et `secrets-maison.env.exemple` en `secrets-maison.env`, puis les remplir avec le Bloc-notes, comme à l'étape 4 du Pi.
3. Ouvrir **PowerShell en tant qu'administrateur** dans ce dossier, puis :

       Set-ExecutionPolicy -Scope Process Bypass
       .\installer-windows.ps1 -Simuler
       .\installer-windows.ps1 -LibererPort445

   `-LibererPort445` coupe le partage de fichiers de Windows : le PC ne partage plus ses dossiers ni son imprimante avec les autres ordinateurs. **C'est nécessaire pour que la box lise les films.** Windows demandera un ou deux redémarrages : relancer la même commande après chacun.
4. Test : redémarrer le PC **sans ouvrir de session**, attendre 5 minutes, puis ouvrir `http://ADRESSE-DU-PC:8480` sur le téléphone.

Ce qu'il faut savoir :
- les mises à jour de Windows redémarrent le PC (la nuit, en principe) : la pile revient seule, avec une coupure de quelques minutes ;
- la veille est désactivée sur secteur ; un portable fermé ou sur batterie s'endormira quand même ;
- tout se passe ensuite dans Ubuntu : `wsl -d Ubuntu-24.04 -u root`, puis les mêmes commandes que sur le Pi, dans `/root/kit/serveur`.

Retour arrière : `.\installer-windows.ps1 -Retour` (remet les réglages de Windows), puis, dans Ubuntu, `installer.sh --retour`.

---

## Si quelque chose ne va pas

Chaque arrêt affiche une ligne « ÉCHEC » ou « À FAIRE » qui dit quoi faire. Les cas les plus courants :

| Le message parle de… | Que faire |
|---|---|
| « relié à aucun réseau » | brancher le câble Ethernet entre le Pi et la box (les voyants de la prise doivent s'allumer), puis relancer |
| « DNS », « noms des sites ne sont pas trouvés » | redémarrer la box Internet, puis le Pi (`sudo reboot`), puis relancer |
| « l'heure du serveur est fausse » | attendre 2 minutes (le Pi règle son heure par Internet au démarrage), puis relancer |
| « démarré sur la CARTE SD » | éteindre (`sudo poweroff`), retirer la carte SD, rallumer : le Pi démarre sur le SSD |
| « ALIMENTATION INSUFFISANTE » / « manqué de courant » | prendre l'alimentation officielle Raspberry Pi 5,1 V 3 A, sans rallonge USB |
| « adaptateur USB du SSD a des ratés » | PREPARER-LE-PI.md, partie « Adaptateur USB du SSD » |
| « l'adresse du serveur a changé » | réserver l'adresse indiquée dans la box Internet (étape 3), puis `sudo reboot` |
| « ports … déjà utilisés » | le Pi fait déjà tourner un autre logiciel du même genre : utiliser un Pi qui ne sert qu'à la pile |
| « AllDebrid REFUSE la clé » | recopier la clé depuis alldebrid.com (Mon compte > Clés API) dans `secrets-maison.env`, puis relancer |
| « AllDebrid bloque la clé … nouvelle adresse » | ouvrir le courriel d'AllDebrid et cliquer sur le lien de confirmation, puis relancer |
| « PAUSE : Docker Hub » | rien : le kit attend et réessaie seul (voir étape 5) |
| « REDÉMARRAGE NÉCESSAIRE » | `sudo reboot`, se reconnecter, relancer la même commande |
| « erreur inattendue » | relancer la même commande ; si elle revient au même endroit, envoyer le diagnostic (ci-dessous) |

**Pour être aidé à distance** :

    sudo ./diagnostic.sh

écrit un fichier texte (`diagnostic-serveur-media-<date>.txt`, dans le dossier personnel) avec tout ce qu'il faut pour comprendre le problème : versions, état du Pi (alimentation, température, disque), réseau, conteneurs, dernières erreurs, résultat de l'auto-contrôle. **Il ne contient aucun mot de passe ni aucune clé** : toutes les valeurs secrètes sont masquées, et le fichier est détruit s'il en restait une seule. La commande affiche comment le copier sur l'ordinateur (`scp …`) pour l'envoyer par courriel.

## Au quotidien

| Je veux… | Commande (dans le dossier du kit) |
|---|---|
| vérifier que tout va bien | `sudo ./installer.sh --verifier` : même auto-contrôle qu'à l'installation. Il tourne aussi chaque nuit à 06:25 et envoie une notification en cas de problème |
| savoir si une demande peut aboutir | même commande : ligne « PRÊT À RECEVOIR UN FILM » |
| changer un réglage (ex. ajouter l'adresse de la box) | modifier `maison.env`, puis `sudo ./installer.sh --appliquer` (quelques secondes si rien d'autre ne change) |
| recevoir son bilan du matin sur son téléphone | s'abonner au sujet `media-<profil>` dans ntfy, puis `sudo python3 -I /srv/media-stack/scripts/bilan-profils.py --appliquer --abonne <profil>` (étape 8) |
| mettre à jour | `sudo /var/lib/media-kit/kit/mettre-a-jour.sh --simuler` (montre la nouvelle version et ce qui change), puis `sudo /var/lib/media-kit/kit/mettre-a-jour.sh --appliquer` (redemande confirmation : taper `oui`). Seules les versions **publiées et signées** par la personne qui maintient le kit sont acceptées. Il sauvegarde d'abord et revient seul en arrière si l'auto-contrôle n'est pas vert |
| annuler la dernière mise à jour | `sudo /var/lib/media-kit/kit/mettre-a-jour.sh --retour` |
| tout désinstaller | `sudo ./installer.sh --retour` : configuration et mots de passe sont mis de côté dans une archive. `--retour --purger` efface aussi cette archive. La bibliothèque n'est jamais effacée |

Une sauvegarde chiffrée des réglages est faite chaque nuit dans `/var/lib/media-sauvegardes`, et **chaque dimanche à 05:10 un essai de restauration** la déchiffre et relit toutes ses bases (notification sur le téléphone en cas d'échec). Elle reste sur le Pi : la clé, elle, doit être gardée **ailleurs** (voir « À FAIRE »).

## Aide à distance

- **Diagnostic** : `sudo ./diagnostic.sh` (voir « Si quelque chose ne va pas ») : c'est **le** fichier à envoyer. Les journaux du kit sont aussi dans `/var/lib/media-kit/journal/`, sans aucun mot de passe. Ne jamais envoyer `secrets-maison.env` ni la sortie de `--identifiants`.
- **Notifications** : la personne qui a fourni le kit peut aussi s'abonner au sujet ntfy de la maison pour voir passer les alertes (à convenir).
- **Prise en main à distance** : le plus simple est que la personne qui a fourni le kit aide à installer **Tailscale** sur le Pi (réseau privé chiffré, gratuit). Il peut alors s'y connecter en `ssh` sans ouvrir de port sur la box Internet. Sur Windows : Tailscale ou l'Assistance rapide de Windows.
- **Mises à jour** : la personne qui a fourni le kit publie des versions numérotées et signées (`kit-vAAAA.MM.JJ`) ; `mettre-a-jour.sh` ne prend que celles-là, jamais un travail en cours. Mode d'emploi ci-dessous.

### Recevoir une mise à jour

1. La personne qui maintient le kit vous prévient qu'une version est publiée (par exemple `kit-v2026.12.24`) : rien n'arrive tout seul.
2. Sur le serveur : `sudo /var/lib/media-kit/kit/mettre-a-jour.sh --simuler` montre la version, ses notes et les fichiers qui changent, sans rien changer.
3. Puis `sudo /var/lib/media-kit/kit/mettre-a-jour.sh --appliquer` et taper `oui` : sauvegarde, installation, auto-contrôle ; s'il n'est pas vert, retour automatique. Pour annuler plus tard : `--retour`.
4. Message « REFUS … signature » : ne rien forcer, prévenir la personne qui maintient le kit (la version n'est pas signée par la bonne clé).
5. Message « aucune clé de publication autorisée » (kit installé avant le 24/12/2026, une seule fois) : `git clone --depth 1 https://github.com/jmorin-info/Stack-Media.git ~/kit-neuf`, puis `sudo install -m 644 ~/kit-neuf/installation/serveur/signataires-autorises /var/lib/media-kit/kit/`, puis reprendre au point 2.
6. Contrôle de la clé, au téléphone avec la personne qui maintient le kit : `grep -v '^#' /var/lib/media-kit/kit/signataires-autorises | cut -d' ' -f3- | ssh-keygen -lf -` doit afficher `SHA256:r+udFgUlYe82upRqnyjMHglb2iKxcQ1+s4+DPElYunQ`.

**Pour la personne qui maintient le kit** : la clé privée de signature est `/srv/media-stack/secrets/signature-kit.key` sur la machine d'origine (jamais dans git, jamais affichée). La sauvegarde chiffrée de chaque nuit l'emporte (elle prend `secrets/`), mais cette sauvegarde reste sur la même machine : **en garder une copie ailleurs** (clé USB rangée avec la clé des sauvegardes). Sans elle, plus aucune mise à jour n'est acceptée chez les autres maisons jusqu'à ce qu'on y pose une nouvelle clé publique à la main (point 5). Si elle est volée : publier tout de suite, signée avec elle, une version dont `signataires-autorises` ne contient plus qu'une nouvelle clé.
- **Déménager la pile vers une autre machine** (avec ses films, réglages et historique) : [MIGRATION-NUC.md](MIGRATION-NUC.md).
