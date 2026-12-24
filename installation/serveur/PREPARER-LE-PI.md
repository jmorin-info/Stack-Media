# Préparer le Raspberry Pi 4 (avant l'installation de la pile)

Ce guide prépare le Pi : système 64 bits « Lite » écrit sur le SSD, démarrage sur ce SSD, accès à distance (SSH), adresse fixe. Il faut compter **30 minutes**. Ensuite, on passe au guide [LISEZMOI.md](../LISEZMOI.md), étape 3.

Chaque point a été vérifié le 23/12/2026 dans la documentation officielle de Raspberry Pi. Les sources sont citées à la fin, numérotées [1] à [9]. Quand un point vient d'une autre source, c'est dit.

## Le matériel

- **Raspberry Pi 4 de 4 Go** (ou plus).
- **L'alimentation officielle Raspberry Pi 4 USB-C (5,1 V, 3 A).** Une alimentation de téléphone ne suffit pas toujours. Le Pi 4 a besoin de 5,1 V, et l'alimentation officielle de 3 A est celle que Raspberry Pi recommande [1]. Avec moins, on a une « sous-tension » : le Pi ralentit, se bloque, et le SSD peut s'abîmer.
- **Un SSD en USB**, c'est-à-dire un SSD SATA dans un boîtier ou un adaptateur USB 3, ou un SSD USB tout fait, de 120 Go ou plus. Les prises USB du Pi 4 fournissent en tout **1,2 A** au plus [1]. Un SSD consomme bien moins, mais un **disque dur à plateaux** demande en général un boîtier alimenté [2].
- Un **câble Ethernet** vers la box Internet.
- Un ordinateur, pour écrire le système sur le SSD.
- Facultatif : une carte micro-SD, seulement si le Pi refuse de démarrer sur le SSD (voir plus bas).

## Étape 1 : écrire le système sur le SSD avec Raspberry Pi Imager (15 min)

1. Sur l'ordinateur, installer **Raspberry Pi Imager** depuis raspberrypi.com/software [3]. Prendre la version 2 ou une plus récente : la personnalisation de Raspberry Pi OS « Trixie » se fait désormais par *cloud-init*, et d'après des utilisateurs, les anciennes versions d'Imager ne l'appliquent pas toujours [4].
2. Brancher le SSD sur l'ordinateur.
3. Imager présente une suite d'onglets : *Device*, *OS*, *Storage*, *Customisation*, *Writing* [3]. Pour passer de l'un à l'autre, cliquer sur *Next*.
   - **Device** : choisir **Raspberry Pi 4**.
   - **OS** : choisir **Raspberry Pi OS Lite (64-bit)**. Il se trouve dans la rubrique « Raspberry Pi OS (other) », selon la version d'Imager. Attention : il faut bien **Lite** et bien **64-bit**. La version 32 bits est refusée par l'installateur, et la version de bureau consomme de la mémoire pour rien.
   - **Storage** : choisir le **SSD**. Laisser cochée l'option qui masque les disques de l'ordinateur (*Exclude system drives*) [3].
   - **Customisation** :
     - *Hostname* : `serveur-media` ;
     - *Localisation* : Paris, fuseau Europe/Paris, clavier fr ;
     - *User* : un nom d'utilisateur en minuscules et un mot de passe, **à noter** ;
     - *Wi-Fi* : rien (le Pi sera en câble) ;
     - *Remote access* : **activer SSH** (*Enable SSH*), avec *Use password authentication* [3].
   - **Writing** : vérifier le résumé, puis *Write*, puis confirmer l'effacement. Imager vérifie l'écriture, ce qui prend quelques minutes [3].
4. Débrancher le SSD de l'ordinateur.

## Étape 2 : premier démarrage sur le SSD (5 min)

1. **Retirer toute carte micro-SD du Pi.**
2. Brancher le SSD sur une prise USB **bleue** (USB 3), puis le câble Ethernet, puis l'alimentation, en dernier.
3. Attendre **3 minutes**. Le premier démarrage applique les réglages d'Imager et agrandit le système à toute la taille du SSD.

Le Pi 4 démarre sur USB sans réglage avec un chargeur de démarrage (*bootloader*) récent. Quand le réglage `BOOT_ORDER` est vide, l'ordre par défaut est « carte SD, puis USB, en boucle » (`0xf41`) [2]. La prise en charge du démarrage USB fait partie du chargeur de démarrage par défaut depuis la version du 03/09/2020 [5]. Les premiers Pi 4 vendus peuvent donc avoir besoin d'une mise à jour [2].

### Le Pi ne démarre pas sur le SSD

Signes : les voyants s'allument, mais `ssh` ne répond pas au bout de 5 minutes, et l'appareil n'apparaît pas dans la box Internet.

1. **Mettre à jour le chargeur de démarrage.** Avec Imager, sur une carte micro-SD, choisir *OS* > *Misc utility images* > *Bootloader (Pi 4 family)* > **USB Boot**. Écrire la carte, la mettre dans le Pi **sans le SSD**, puis allumer. Quand le voyant vert clignote régulièrement (environ 10 secondes), c'est fini. Éteindre, retirer la carte, rebrancher le SSD et rallumer. La documentation officielle décrit ce menu avec l'entrée *SD Card Boot* [2]. L'entrée *USB Boot* existe dans Imager mais n'est pas citée dans la documentation : si elle manque, *SD Card Boot* met aussi à jour le chargeur, qui essaie ensuite l'USB quand il n'y a pas de carte [2].
2. **Autre méthode, si l'on a déjà un Raspberry Pi OS qui démarre sur carte SD** :
   - lancer `sudo rpi-eeprom-update -a`, puis `sudo reboot` [6] ;
   - lancer ensuite `sudo rpi-eeprom-update` : les lignes `CURRENT` et `LATEST` doivent porter la même date [6] ;
   - `vcgencmd bootloader_version` affiche la version installée [2] ;
   - on peut aussi passer par `sudo raspi-config` > *Advanced Options* > *Boot Order* > *NVMe/USB Boot* [6].
3. **L'adaptateur USB du SSD pose problème** : voir la partie suivante.

## Adaptateur USB du SSD : le réglage « quirks »

Certains adaptateurs USB-SATA fonctionnent au démarrage, puis échouent quand Linux les fait passer en mode rapide « UAS » [2]. Les signes :
- des blocages ou une lenteur extrême ;
- des messages `uas_eh_abort_handler` dans `dmesg` ;
- des déconnexions.

L'installateur prévient s'il voit ces messages.

Le remède consiste à obliger Linux à utiliser le pilote simple `usb-storage` pour cet adaptateur. Source : paramètre `usb-storage.quirks` du noyau Linux [7], fil épinglé par un ingénieur Raspberry Pi [8].

1. Trouver l'identifiant de l'adaptateur. Lancer `lsusb` et repérer la ligne du boîtier du SSD, par exemple `ID 152d:0578 JMicron…`. Les deux nombres séparés par « : » sont `VID:PID`.
2. Lancer `sudo nano /boot/firmware/cmdline.txt` (c'est ce fichier sur les systèmes actuels [6]). Ajouter **au début de la ligne**, sans en créer une seconde, `usb-storage.quirks=152d:0578:u` suivi d'une espace, avec bien sûr l'identifiant trouvé. Le fichier doit rester sur **une seule ligne**.
3. Enregistrer, puis `sudo reboot`.
4. Vérifier : `dmesg | grep usb-storage` doit afficher « UAS is blacklisted for this device, using usb-storage instead » [8].

Le mode simple est un peu plus lent, mais il est stable. Les SSD USB tout faits et les boîtiers des grandes marques n'en ont souvent pas besoin.

## Étape 3 : réserver l'adresse du Pi dans la box Internet (5 min)

La documentation officielle recommande la **réservation DHCP**, aussi appelée « bail statique ». Elle se règle **dans la box Internet**, à partir de l'adresse matérielle (MAC) du Pi, et la marche à suivre dépend du fabricant de la box [6].

1. Ouvrir l'interface de la box. Par exemple 192.168.1.1, ou l'adresse inscrite sous la box.
2. Chercher la liste des appareils connectés et repérer `serveur-media`.
3. Choisir « réserver l'adresse », « bail DHCP statique » ou « adresse IP fixe ».
4. Noter l'adresse, par exemple `192.168.1.50`. C'est l'**adresse du Pi** dans la suite.

Sans cette réservation, la box peut un jour donner une autre adresse au Pi. La box télé et le téléphone ne le trouvent alors plus. L'auto-contrôle de nuit le signale (« l'adresse du serveur a changé »).

## Étape 4 : se connecter au Pi (2 min)

Depuis l'ordinateur, ouvrir PowerShell sous Windows ou Terminal sur Mac, puis lancer :

    ssh utilisateur@192.168.1.50

Remplacer `utilisateur` par le nom choisi à l'étape 1 et l'adresse par celle de l'étape 3. Répondre `yes` à la première question, puis taper le mot de passe : il ne s'affiche pas pendant la frappe, c'est normal.

Contrôles rapides, une fois connecté :

| Commande | Résultat attendu |
|---|---|
| `uname -m` | `aarch64` (sinon le système n'est pas 64 bits : refaire l'étape 1) |
| `findmnt -n -o SOURCE /` | `/dev/sda2` (le SSD). `/dev/mmcblk0p2` signifie que le Pi a démarré sur une carte SD : la retirer |
| `vcgencmd get_throttled` | `throttled=0x0`. Autre chose qu'un zéro signale un manque de courant ou une surchauffe (voir le tableau ci-dessous) [9] |
| `df -h /` | presque toute la taille du SSD |

Ce que signifie `get_throttled` [9] :

| Valeur | Signification |
|---|---|
| `0x1` | sous-tension en ce moment |
| `0x4` | Pi ralenti en ce moment |
| `0x8` | Pi trop chaud en ce moment |
| `0x10000` | sous-tension depuis le démarrage |
| `0x40000` | ralentissement depuis le démarrage |
| `0x50005` | sous-tension et ralentissement, maintenant et depuis le démarrage : changer d'alimentation |

La suite se passe dans [LISEZMOI.md](../LISEZMOI.md), à partir de l'étape 4, « Récupérer le kit ».

## Ce que fait l'installateur sur un Pi, sans qu'on le demande

**Le contrôle de la mémoire des conteneurs.** Le noyau de Raspberry Pi OS désactive par défaut le contrôleur de mémoire des groupes de processus (cgroup memory). Un ingénieur Raspberry Pi l'a confirmé en août 2025 pour le noyau 6.12 : « available but disabled by default » [10]. Sans ce contrôleur, les limites de mémoire du profil `pi4-4go` ne s'appliquent pas. Un seul programme gourmand pourrait alors bloquer tout le Pi.

L'installateur ajoute donc `cgroup_enable=memory` à `/boot/firmware/cmdline.txt`. Il garde une copie de l'ancien fichier dans `/var/lib/media-kit/cmdline.txt.avant-kit`. Ensuite il demande **un** redémarrage : taper `sudo reboot`, se reconnecter, puis relancer la même commande. `cgroup_memory=1` n'est pas nécessaire [10].

**Les autres contrôles du Pi.** L'installateur vérifie aussi :
- l'alimentation (`vcgencmd get_throttled`) : il s'arrête en cas de sous-tension en cours ;
- le disque de démarrage : il s'arrête s'il voit une carte SD ;
- les erreurs UAS de l'adaptateur du SSD.

## Sources (consultées le 23/12/2026)

1. Raspberry Pi, *Raspberry Pi hardware* : « Power supply » (5,1 V ; alimentation 3 A recommandée pour le Pi 4 ; 1,2 A au total sur les prises USB ; seuil de sous-tension). https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-supply
2. Raspberry Pi, *Raspberry Pi hardware* : « USB mass storage boot » (Pi 4 : démarrage USB par défaut avec BOOT_ORDER, mise à jour possible pour les premiers Pi 4 ; adaptateurs USB-SATA et mode UAS ; disque dur et hub alimenté), « BOOT_ORDER » (`0xf41` par défaut), « bootloader_reflash » (*Misc utility images > Bootloader*), `vcgencmd bootloader_version`. https://www.raspberrypi.com/documentation/computers/raspberry-pi.html
3. Raspberry Pi, *Raspberry Pi Imager* (onglets Device, OS, Storage, Customisation, Writing ; Remote access > Enable SSH). https://www.raspberrypi.com/documentation/computers/imager.html et https://www.raspberrypi.com/software/
4. Raspberry Pi, actualité *cloud-init on Raspberry Pi OS* (27/11/2025 : Raspberry Pi OS « Trixie » utilise cloud-init ; Imager 2.0 génère cette configuration). https://www.raspberrypi.com/news/cloud-init-on-raspberry-pi-os/. Le problème des anciennes versions d'Imager n'est rapporté que dans les commentaires de ce billet, pas par Raspberry Pi.
5. Raspberry Pi, notes de version de l'EEPROM du Pi 4 (version 2020-09-03 devenue la version par défaut : démarrage sur stockage USB, alternance SD / USB). https://github.com/raspberrypi/rpi-eeprom/blob/master/firmware-2711/release-notes.md
6. Raspberry Pi, *Configuration* : mise à jour du chargeur (`rpi-eeprom-update -a`), `raspi-config` > Advanced Options > Boot Order / Bootloader Version, `/boot/firmware/cmdline.txt`, « Manage DHCP and static IP » (réservation DHCP recommandée, à faire dans le routeur). https://www.raspberrypi.com/documentation/computers/configuration.html
7. Noyau Linux, *kernel-parameters* : `usb-storage.quirks=VID:PID:Flags`, drapeau `u` = IGNORE_UAS. https://www.kernel.org/doc/Documentation/admin-guide/kernel-parameters.txt
8. Forum officiel Raspberry Pi, fil épinglé « STICKY: If you have a Raspberry Pi 4 and are getting bad speeds transferring data to/from USB3.0 SSDs, read this » (format `usb-storage.quirks=aaaa:bbbb:u` en tête de cmdline.txt, symptômes, vérification par dmesg). https://forums.raspberrypi.com/viewtopic.php?t=245931
9. Raspberry Pi, *Raspberry Pi OS* : `vcgencmd get_throttled` (signification des bits). https://www.raspberrypi.com/documentation/computers/os.html#vcgencmd
10. Raspberry Pi, dépôt du noyau, ticket n° 6980 (noyau 6.12, fermé le 04/08/2025) : contrôleur mémoire « available but disabled by default », réactivé par `cgroup_enable=memory` dans cmdline.txt, sans `cgroup_memory=1`. https://github.com/raspberrypi/linux/issues/6980
