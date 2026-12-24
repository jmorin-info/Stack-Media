# Installer la box télé (Ugoos AM6B+) : guide pas à pas

Ce kit transforme une box Ugoos AM6B+ sous CoreELEC en « salon » complet :
- accueil Arctic Fuse 3 épuré, en français ;
- « Mes demandes » et lecture par le débrideur ;
- saut des génériques et enchaînement des épisodes ;
- bons réglages d'image et de son ;
- profil Enfants ;
- bibliothèque reliée au serveur de la maison.

Tout se lance **depuis le serveur**, par le réseau. On ne tape rien sur la box, sauf lors de sa toute première mise en route.

**Où taper les commandes** : sur le serveur, connecté depuis l'ordinateur avec `ssh` (comme pour l'installation du serveur), puis dans le dossier du kit de la box :

    cd ~/kit-media/installation/box

Les commandes de ce guide commencent toutes par `sudo` (droits d'administrateur) : le mot de passe demandé est celui de **votre compte sur le serveur**, pas celui de la box. Sans `sudo`, le kit s'arrête tout de suite et rappelle la bonne commande.

**Durée totale** : de 1 h à 2 h la première fois. La plus grande partie sert à préparer la box (étapes 1 à 3) ; l'installation elle-même prend environ 15 min.

**Avant de commencer** : le serveur doit être installé (`installation/serveur/`), puisque la box va chercher ses films et séries chez lui.

---

## Étape 1. Brancher (10 min)

Le son de la maison passe par une **barre de son Samsung HW-Q990C**. Comment la relier dépend du téléviseur. Notice du téléviseur à la main, chercher deux choses :
- une prise HDMI marquée **eARC** (pas seulement « ARC ») ;
- la mention **Dolby Vision**.

| Le téléviseur a… | Branchement conseillé | Ce qu'on obtient |
|---|---|---|
| **eARC et Dolby Vision** | box → **téléviseur** (une entrée HDMI 4K) ; téléviseur (prise **eARC**) → prise « HDMI TO TV (eARC) » de la barre | image parfaite, Dolby Vision compris. Son sans perte (TrueHD / Atmos) si le téléviseur le relaie, ce qui est presque toujours le cas. Le DTS-HD / DTS:X dépend de la marque du téléviseur : à défaut, la box décode, sans perte mais sans DTS:X |
| **eARC sans Dolby Vision** | les deux marchent. **Conseillé : box → entrée HDMI IN de la barre → téléviseur** | son sans perte garanti (TrueHD / Atmos et DTS-HD / DTS:X) ; image 4K 60 Hz HDR10 / HDR10+ sans souci |
| **seulement ARC** (pas eARC) | **box → entrée HDMI IN de la barre → téléviseur** | seule façon d'avoir le son sans perte et l'Atmos ; image 4K 60 Hz HDR10 / HDR10+ |
| **ARC et Dolby Vision** | box → entrée HDMI IN de la barre → téléviseur, **puis vérifier le Dolby Vision** (étape 6) | si le logo Dolby Vision ne s'affiche pas sur un film Dolby Vision, choisir entre le son sans perte (barre au milieu) et le Dolby Vision (box sur le téléviseur, son par ARC, réduit) |

Pourquoi ces choix :
- Les entrées HDMI de la HW-Q990C laissent passer la 4K à 60 Hz avec HDR10 et HDR10+. **Pas** la 4K à 120 Hz : sans importance pour des films.
- Elles ne laissent passer la couleur 4:4:4 qu'en 8 bits. La box s'adapte toute seule, en 4:2:2 ou 4:2:0.
- **Samsung n'annonce pas le Dolby Vision** sur ces entrées. Un utilisateur d'AM6B+ et de HW-Q990C n'a pas eu de Dolby Vision à travers la barre, et l'a retrouvé en branchant la box directement sur le téléviseur. Les tests de presse disent pourtant qu'il passe. D'où la vérification de l'étape 6.

Sur la barre : la mettre à jour (application SmartThings ou menu de la barre). Brancher les câbles HDMI fournis, ou des câbles « Ultra High Speed ».

**Câble réseau** : brancher la box en Ethernet si possible (conseillé pour les films 4K).

## Étape 2. Préparer la box : CoreELEC (45 min à 1 h 30)

Suivre **[MISE-EN-ROUTE-COREELEC.md](MISE-EN-ROUTE-COREELEC.md)**, en 9 étapes courtes : télécharger le logiciel, écrire la carte, premier démarrage avec le bouton caché sous la box, l'assistant, puis réserver l'adresse de la box, la donner au serveur et **relancer l'installateur du serveur**.

**À l'écran** à la fin : l'accueil de Kodi, en bleu (habillage « Estuary »). **Sur le serveur** : `ssh root@<adresse de la box>` affiche le logo CoreELEC.

## Étape 3. Vérifier les réglages de la box (2 min)

1. `BOX_IP` est rempli dans `~/kit-media/installation/serveur/maison.env`, **et** `sudo ./installer.sh --appliquer` a été relancé ensuite (MISE-EN-ROUTE, étape 8). Si l'adresse de la box change un jour : même chose (corriger `BOX_IP`, relancer l'installateur du serveur, puis `sudo ./installer-box.sh --appliquer`).
2. Si le mot de passe de la box a été changé : `BOX_MOT_DE_PASSE_ROOT=<nouveau mot de passe>` dans `~/kit-media/installation/serveur/secrets-maison.env`. Laisser vide si on a gardé celui d'usine (`coreelec`).
3. Facultatif : copier `box.env.exemple` en `box.env` pour changer :
   - le nom du profil principal (`home` par défaut) ;
   - le Wi-Fi à surveiller ;
   - les noms des profils Radarr et Sonarr ;
   - « Qui regarde ? » : `QUI_REGARDE=non` pour ne pas avoir la petite fenêtre de choix du profil (étape 6, point 5).

## Étape 4. Simulation (5 à 10 min)

Sur le serveur, dans `~/kit-media/installation/box` :

```
sudo ./installer-box.sh --simuler
```

**Téléviseur allumé, sur l'entrée de la box** : la box lit ce que l'écran et la barre savent faire.

Le kit lit la box **sans rien y écrire**, puis pose quelques questions. À chaque question, il propose une réponse ; **Entrée** la garde.
- le téléviseur est-il 4K ?
- quel HDR (Dolby Vision, HDR10+, HDR10, aucun) ?
- quel branchement du son (les choix de l'étape 1) ?
- quelle télécommande (celle du téléviseur, Ugoos AM6, UR-01 ou UR-02, ou Flirc) ?
- câble ou Wi-Fi ?
- la box doit-elle se mettre en veille avec le téléviseur ?
- faut-il un profil Enfants ?
- quelle langue audio et quels sous-titres ?

Il télécharge ensuite les add-ons depuis leurs sites officiels, vérifie leurs empreintes, prépare l'habillage et les réglages.

**On doit voir** :
- « 37 étapes « présent » » (36 correctifs et le contrôle des XML), puis deux lignes « sautée » : les polices japonaises et coréennes ne sont pas dans la copie publique, le skin garde les siennes (les noms japonais ou coréens s'affichent en cases vides). Depuis le dépôt d'origine, qui les a : « 39 étapes « présent » », sans ligne « sautée ». Avec `QUI_REGARDE=non`, une étape de moins et une ligne « sautée (option QUI_REGARDE=non) » de plus ;
- « 42 add-ons prêts » ;
- la liste de ce qui changera ;
- « Simulation terminée ».

Les réponses sont enregistrées dans `/var/lib/kit-box/<adresse>/materiel.env`. Pour les reposer : `sudo ./installer-box.sh --simuler --questionnaire`.

## Étape 5. Installation (10 à 20 min)

```
sudo ./installer-box.sh --appliquer
```

**Ne rien lire sur la box pendant ce temps.** Le kit refuse de démarrer si un film est en cours.

Ce qui se passe, et ce qu'on voit à l'écran :
1. **Sauvegarde complète** de la box telle qu'elle était, sur la box et sur le serveur. Elle n'est faite qu'une fois. L'écran devient noir quelques secondes : Kodi s'arrête.
2. Pose des add-ons, de l'habillage, des réglages, des profils et des sources. Chaque élément est vérifié par empreinte.
3. Redémarrage de Kodi : **l'accueil Arctic Fuse 3** apparaît, en français. Rangées Films et Séries ; l'économiseur « ambiance » s'active après 5 minutes.
4. Réglage de la bibliothèque (informations en français), puis **auto-contrôle** :
   - add-ons actifs ;
   - habillage ;
   - profils ;
   - sources joignables ;
   - bibliothèque qui commence à se remplir.

**On doit lire** à la fin : « bilan de l'auto-contrôle : tout est conforme », puis « Installation terminée et contrôlée ».

Le premier remplissage de la bibliothèque peut prendre de quelques minutes à une heure, selon le nombre de films.

## Étape 6. Vérifications à faire soi-même (10 min)

1. Lancer un film en **4K HDR**. Le téléviseur doit afficher « HDR » ou « HDR10+ ». Avec un téléviseur Dolby Vision : lancer un film Dolby Vision, le téléviseur doit afficher « Dolby Vision ».
2. Lancer un film en **TrueHD Atmos** (ou DTS:X). L'écran de la barre doit afficher **« DOLBY ATMOS »** (ou « DTS:X »).
   - S'il affiche « DOLBY DIGITAL » ou « PCM », voir « Si ça échoue ».
   - Côté téléviseur, en eARC : sortie son = **barre de son / eARC**, format audio numérique = **Passthrough** ou **Auto**.
3. Télécommande :
   - flèches, OK, retour ;
   - **appui long sur OK** = menu d'actions (« Mes demandes ») ;
   - touche rouge (télécommande du téléviseur) = menu.
4. Profil Enfants : menu d'extinction > Changer de profil. Seuls des films familiaux s'affichent, en VF.
5. **« Qui regarde ? »** : à l'allumage (si personne n'a choisi depuis longtemps), une petite fenêtre propose les profils du foyer, ceux de la page « Mes demandes » (étape 8 du guide du serveur). Choisir avec les flèches et OK : les rangées « Pour toi », « Ma liste », « Reprendre » suivent alors cette personne, et son prénom s'affiche discrètement avant l'heure, en haut de l'accueil. On la rouvre avec la touche **F7** (à programmer sur une Flirc) ou par le menu d'extinction > « Qui regarde ? ». Retour la ferme sans rien changer. Elle ne change **jamais** de profil Kodi. Si le serveur n'a pas encore les profils, elle ne s'affiche pas. Pour ne plus l'avoir : `QUI_REGARDE=non` dans `box.env`, puis Paramètres > Add-ons > « Qui regarde ? » > Désactiver (ou `--retour`, puis relancer `--appliquer`).

## Revenir à l'état d'origine (5 min)

```
sudo ./installer-box.sh --retour
```

La box retrouve **exactement** son état d'avant le kit : add-ons, réglages, profils, habillage d'origine. La sauvegarde reste disponible ; on peut réinstaller ensuite avec `sudo ./installer-box.sh --appliquer`.

## Si ça échoue

- **Rien n'est cassé** : à chaque arrêt, le kit dit à quelle étape il s'est arrêté. On peut corriger puis relancer `sudo ./installer-box.sh --appliquer`, qui reprend là où il faut. On peut aussi tout annuler avec `sudo ./installer-box.sh --retour`.
- Tout est noté dans le journal `/var/lib/kit-box/<adresse>/journal-<date>.log` (sans aucun mot de passe).

| Message | Que faire |
|---|---|
| « Il faut lancer cette commande avec « sudo » devant » | retaper la commande en ajoutant `sudo ` au début |
| « ne répond pas sur le port SSH » | box allumée ? SSH activé dans l'assistant (CoreELEC > Services) ? `BOX_IP` correcte ? |
| « connexion SSH refusée » | mot de passe : `BOX_MOT_DE_PASSE_ROOT` (d'usine : `coreelec`) |
| « n'est pas une box CoreELEC » / « CoreELEC xx » | installer CoreELEC **21.3** (MISE-EN-ROUTE) |
| « déjà personnalisée sans ce kit » | le kit refuse de toucher une box arrangée autrement. Repartir d'une box neuve ou réinstallée |
| « secret(s) du serveur introuvable(s) » | installer ou terminer d'abord le serveur |
| « ÉCHEC du téléchargement » / « EMPREINTE DIFFÉRENTE » | site officiel momentanément indisponible ou fichier changé : réessayer plus tard. Si l'empreinte reste différente, ne pas forcer : prévenir la personne qui maintient le kit |
| « source … injoignable » | le serveur est-il allumé ? `BOX_IP` est-il juste dans `maison.env`, et `sudo ./installer.sh --appliquer` a-t-il été relancé depuis (c'est lui qui ouvre le partage à la box) ? |
| « une lecture est en cours » | arrêter la lecture, relancer |
| La barre affiche « DOLBY DIGITAL » au lieu de « ATMOS » sur un film TrueHD | téléviseur : sortie eARC + Passthrough. Sinon, relancer `sudo ./installer-box.sh --appliquer --questionnaire` et choisir le branchement « barre-hdmi » après avoir rebranché |
| Pas de Dolby Vision à travers la barre | brancher la box directement sur le téléviseur et relier le téléviseur à la barre en eARC, puis `sudo ./installer-box.sh --appliquer --questionnaire` (choix « tv-earc ») |
| Son coupé une seconde au début des films | comportement connu des barres Samsung au changement de format ; le kit laisse déjà 2 s de pause au changement d'image |

**Jamais** de « Envoyer le journal » dans CoreELEC, ni de commande `paste` sur la box : cela publie le journal sur Internet.

## Ce que la personne qui maintient le kit doit savoir du matériel du foyer

À lui demander avant l'installation, ou à constater pendant la simulation :
1. **Téléviseur** : marque et modèle exact ; 4K ou non ; Dolby Vision ; HDR10+.
   - Une prise **eARC** ? Laquelle ?
   - Le téléviseur relaie-t-il le DTS-HD / DTS:X en eARC (dépend de la marque) ?
2. **Son** : barre Samsung **HW-Q990C** (connue) ; version de son logiciel ; entrées HDMI libres ; caisson et enceintes arrière branchés.
3. **Télécommande** voulue : celle du téléviseur (CEC), celle livrée avec la box (laquelle : modèle inscrit au dos), ou une Flirc.
4. **Réseau** :
   - câble Ethernet possible jusqu'à la box ? Sinon, Wi-Fi 5 GHz et nom du réseau ;
   - box Internet permettant de **réserver les adresses** de la box et du serveur.
5. **Serveur** (Raspberry Pi 4, 4 Go) :
   - adresse fixe ;
   - partage Samba actif ;
   - le Pi 4 ne fait que servir les fichiers (débit suffisant en câble pour un remux 4K). La box lit tout elle-même, sans transcodage.
6. **Usage** : un profil Enfants ? Langue audio préférée (VO sous-titrée ou VF) ? La box doit-elle s'éteindre avec le téléviseur ?

## Ce qui est automatique, ce qui reste manuel

| Automatique (`installer-box.sh`) | Manuel |
|---|---|
| Sauvegarde d'origine et retour | Branchements, mise à jour de la barre |
| Add-ons officiels (téléchargés, vérifiés, versions figées) et maison | Préparation de CoreELEC (image, bouton, assistant, SSH) |
| Habillage corrigé, design, rangées, sons | Adresse fixe dans la box Internet |
| Réglages image et son selon les réponses | Réglages du téléviseur (eARC, Passthrough, mode image) |
| Profils, sources, identifiants Samba, informations en français | Programmation d'une Flirc ; appairage Bluetooth d'une UR-01 |
| Touches (marche neutralisée, épisode suivant, menu d'actions, « Qui regarde ? » sur F7 et dans le menu d'alimentation) | Ville de la météo ; clé OMDb (notes IMDb), facultative, dans TMDb Helper ; touche F7 à programmer sur une Flirc |
| Auto-contrôle (add-ons, sources, bibliothèque) | Vérification à l'œil du HDR / Dolby Vision et de l'Atmos (étape 6) |
| Modules Dolby Vision de l'image avdvplus : **non** | à copier à la main seulement avec avdvplus (MISE-EN-ROUTE) |

## Pour la personne qui maintient le kit

- `manifeste/addons-tiers.spec` : liste des add-ons choisis ; `kit_box.py figer` régénère `addons-tiers.lock` (versions et empreintes).
- `manifeste/chaine-skin.txt` : ordre des correctifs de l'habillage, pris dans `plan/am6b/kit/`.
- `modeles/` : réglages d'habillage et d'add-ons sans donnée personnelle. Pour les régénérer depuis une sauvegarde plus récente de la box de référence : `kit_box.py modeles-extraire <archive> ../../plan/am6b/kit modeles`.
- Essais :
  - `tests/lancer-tests.sh` : faux hôte, simulation, installation, relance, refus, retour ; `BUSYBOX=1` pour le mode busybox ; `CACHE_ADDONS=<dossier>` pour réutiliser des add-ons déjà téléchargés (sinon téléchargement) ;
  - `python3 -I tests/tests-hors-ligne.py` : génération.
- Inventaire détaillé et choix : `INVENTAIRE.md`.
