# Préparer la box télé (Ugoos AM6B+) : CoreELEC en étapes courtes

À la fin de ce guide, la box démarre sur CoreELEC (le logiciel qui fait d'elle un lecteur de films), elle est reliée au réseau et le serveur peut lui parler. Ensuite, c'est le kit qui fait tout le reste.

**Durée** : 45 min à 1 h 30. **Il faut** : la box et sa télécommande, une **carte microSD de 8 Go ou plus** (ou une clé USB), un ordinateur, un cure-dent, le téléviseur.

Ce guide n'a pas encore été suivi sur une vraie box : voir « Ce qui n'est pas prouvé » à la fin.

Mots utiles :
- **image** : un gros fichier qui contient tout le logiciel, à « écrire » sur la carte ;
- **SSH** : la porte par laquelle le serveur pilote la box ;
- **adresse IP** : le numéro de la box sur le réseau de la maison (par exemple `192.168.1.60`).

---

## Étape 1. Télécharger le logiciel (sur l'ordinateur, 5 min)

1. Aller sur **coreelec.org**, rubrique « Downloads » (ou sur github.com/CoreELEC/CoreELEC/releases).
2. Prendre la version **21.3-Omega**, fichier dont le nom finit par **`Amlogic-ng.arm-21.3-Omega-Generic.img.gz`**.

**Ce qu'on doit voir** : un fichier de quelques centaines de Mo dans le dossier Téléchargements. Ne pas l'ouvrir.

## Étape 2. Écrire la carte (sur l'ordinateur, 10 min)

1. Installer **balenaEtcher** (gratuit, Windows, Mac ou Linux).
2. Mettre la carte microSD dans l'ordinateur (adaptateur si besoin).
3. Dans balenaEtcher : « Flash from file » → choisir le fichier de l'étape 1 → « Select target » → la carte → « Flash ».

**Ce qu'on doit voir** : « Flash Complete! ». Si Windows propose ensuite de « formater » la carte : **refuser**.

## Étape 3. Ajouter le fichier propre à cette box (sur l'ordinateur, 5 min)

1. Retirer la carte puis la remettre. Un disque nommé **COREELEC** apparaît.
2. Dans COREELEC, ouvrir le dossier **`device_trees`**.
3. Copier le fichier **`g12b_s922x_ugoos_am6b.dtb`** et le coller **à la racine** du disque COREELEC (pas dans un dossier).
4. Renommer cette copie en **`dtb.img`**. Sous Windows, vérifier que le nom n'est pas devenu `dtb.img.dtb` (afficher les extensions des fichiers).
5. Éjecter proprement la carte.

**Ce qu'on doit voir** : à la racine de COREELEC, un fichier `dtb.img`, à côté de `kernel.img` et `config.ini`.

## Étape 4. Premier démarrage (10 min)

1. Brancher la box au téléviseur (HDMI) et au réseau (câble Ethernet conseillé). **Ne pas** brancher l'alimentation.
2. Mettre la carte dans la box.
3. Sous la box, repérer le petit trou **Recovery**. Y enfoncer le cure-dent et **garder appuyé**.
4. Brancher l'alimentation **en gardant appuyé** 5 à 10 secondes, puis relâcher.

**Ce qu'on doit voir** : le logo **CoreELEC** sur le téléviseur, puis un écran d'accueil avec des questions (l'« assistant »).
**Si l'écran reste sur Android** : débrancher l'alimentation et recommencer le point 3, en appuyant plus longtemps.

## Étape 5. L'assistant (5 min)

Avec la télécommande :
1. Langue : **Français**.
2. Nom : laisser `CoreELEC`.
3. Réseau : avec un câble, rien à faire ; en Wi-Fi, choisir le réseau (de préférence celui en « 5 GHz ») et taper son mot de passe.
4. Écran « Partage et accès à distance » : **activer SSH**. C'est indispensable.
5. Terminer.

**Ce qu'on doit voir** : l'accueil de Kodi, **en bleu**, avec « Films », « Séries », etc. dans un menu à gauche.

## Étape 6. Noter l'adresse de la box (2 min)

1. Sur la box : **Paramètres** (roue dentée) → **Informations système** → **Réseau**.
2. Noter l'**adresse IP** affichée (par exemple `192.168.1.60`).

## Étape 7. Lui réserver cette adresse (5 min)

Dans la page d'administration de la **box Internet** (souvent `192.168.1.1`), rubrique « DHCP » ou « Baux statiques » : réserver l'adresse notée pour l'appareil nommé `CoreELEC`. C'est la même opération que pour le serveur.

**Pourquoi** : sinon l'adresse peut changer un jour, et le serveur ne trouve plus la box.

## Étape 8. Dire au serveur où est la box (5 min)

Sur le serveur (connecté en `ssh` comme à l'installation du serveur) :

    cd ~/kit-media/installation/serveur
    nano maison.env

1. Trouver la ligne `BOX_IP=` et y mettre l'adresse : `BOX_IP=192.168.1.60`. Enregistrer (Ctrl+O, Entrée), quitter (Ctrl+X).
2. **Relancer l'installateur du serveur**, pour qu'il ouvre la porte à la box (partage des films, page « Mes demandes ») :

       sudo ./installer.sh --appliquer

**Ce qu'on doit voir** : « RÉSULTAT : VERT ». La ligne « À FAIRE … BOX_IP » a disparu.

## Étape 9. Vérifier que le serveur atteint la box (2 min)

Toujours sur le serveur :

    ssh root@192.168.1.60

(avec l'adresse de la box). À la première connexion, répondre `yes`. Mot de passe : **`coreelec`**.

**Ce qu'on doit voir** : un grand logo CoreELEC en lettres, puis une ligne qui finit par `#`. Taper `exit` pour revenir au serveur.

Changer ce mot de passe est conseillé : une fois connecté, taper `passwd`, puis le nouveau mot de passe deux fois. Le reporter ensuite dans `~/kit-media/installation/serveur/secrets-maison.env`, ligne `BOX_MOT_DE_PASSE_ROOT=`.

**C'est fini** : retour au [guide de la box](LISEZMOI.md), étape 4.

---

## Précautions

- **Jamais** « Envoyer le journal » / « Submit Log » dans les menus de CoreELEC, ni la commande `paste` : cela publie le journal sur Internet.
- **Mises à jour de CoreELEC** : les laisser en manuel. Une version majeure (22) demandera de revalider le kit.
- On peut rester indéfiniment sur la carte microSD : c'est la configuration la plus simple.

## Pour la personne qui maintient le kit

Informations vérifiées le 23/12/2026 sur les sources citées.

| Choix d'image | Pour qui | Source |
|---|---|---|
| **CoreELEC 21.3-Omega « Amlogic-ng » officielle** (04/11/2025) : `CoreELEC-Amlogic-ng.arm-21.3-Omega-Generic.img.gz` | **conseillé** : version stable, même branche Kodi 21 que le kit | coreelec.org / github.com/CoreELEC/CoreELEC/releases |
| Build **avdvplus R10** (06/09/2026), basé sur la 21.3 | seulement avec un téléviseur **Dolby Vision**, pour le profil 7 FEL ; exige `dovi.ko` et `dovi5.ko` (liens du guide `/t/51231`) ; pas d'aide sur le forum officiel | https://github.com/avdvplus/Builds/releases |
| CoreELEC 22 « Piers » (rc2 du 10/11/2026) | **non** : pré-version ; le kit refuse toute version autre que 21 | |
| Builds **cpm** (A14 stable du 02/03/2025, A15-HEVC pré-version du 27/12/2025) | **non** : avdvplus est un fork direct de cpm et en reprend le travail jusqu'en R10 ; une build cpm serait un retour en arrière (non maintenue, A15 limitée au HEVC). Lignée : cpm → avdvplus | `plan/COREELEC-CPM-20261225.md` |

- Guide du forum pour l'AM6B+ : https://discourse.coreelec.org/t/51231 (09/11/2025), branche « ng » 21.3 pour le FEL Dolby Vision.
- **SSH dès le premier démarrage** (sans écran) : ajouter `coreelec='quiet ssh'` dans `config.ini` de la partition COREELEC (https://wiki.coreelec.org/coreelec:ssh).
- Démarrage depuis Android : `adb reboot update` ; autres méthodes : https://wiki.coreelec.org/coreelec:ceboot. Avec un firmware Android récent, la box redémarre ensuite seule sur la carte tant qu'elle est branchée (témoignage, https://discourse.coreelec.org/t/58662, 14/05/2026).
- **Installation interne (eMMC)** : pas officiellement prise en charge sur l'AM6B+ (`ceemmc -x` répond « System is not supported » sur le firmware 0.5.4n, https://discourse.coreelec.org/t/52747 ; dernier firmware Ugoos 0.5.4n2 du 08/04/2026 ; https://wiki.coreelec.org/coreelec:ceemc_ins). Seulement après une installation réussie du kit.
- **Télécommandes** : CEC (télécommande du téléviseur) par défaut ; Ugoos AM6, UR-01, UR-02 : le kit pose le `remote.conf` officiel (https://github.com/CoreELEC/remotes, dossier `AmRemote`, CC0) ; UR-01 en Bluetooth : Vol+ et Vol− ensemble ; réveil infrarouge : https://wiki.coreelec.org/coreelec:irwakeup ; Flirc : logiciel Flirc, profil « Kodi ».
- **Dolby Vision** : mode **TV-led** (choix du kit). Sans téléviseur Dolby Vision, profils 7 et 8 en HDR10 ; les rares profil 5 sortent en vert et violet.
- Pas de script de premier démarrage déposé sur `/flash` : CoreELEC n'a aucun mécanisme officiel pour copier un script de la partition de démarrage vers `/storage` (seul `/storage/.config/autostart.sh` est lancé avant Kodi). C'est le serveur qui fait tout, par SSH.

| Étape | Automatisable ? |
|---|---|
| Image, `dtb.img`, `config.ini` | manuel sur un ordinateur (une carte préparée peut resservir) |
| Démarrage sur la carte (bouton Recovery) | manuel (geste physique) |
| Assistant (langue, réseau, SSH) | manuel ; SSH peut être pré-activé par `config.ini` |
| Réserver l'adresse | manuel (box Internet) |
| Tout le reste | **automatique** : `sudo ./installer-box.sh --appliquer` depuis le serveur |

## Ce qui n'est pas prouvé

Ce guide n'a pas été suivi sur une AM6B+ réelle. Il assemble le guide du forum (`/t/51231`), le wiki CoreELEC (pages `ssh`, `ceboot`, `ceemc_ins`, `irwakeup`), la page des builds avdvplus et l'expérience de la box de référence (installée en 2025). L'emplacement exact du bouton Recovery, le comportement au démarrage et les intitulés exacts des menus (étapes 5 et 6) peuvent différer selon le firmware de la box et la version de CoreELEC.
