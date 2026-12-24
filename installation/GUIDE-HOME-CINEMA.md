# Guide home cinéma : tirer le meilleur de la box, du téléviseur et de la barre de son

Ce guide s'adresse à une maison installée avec le kit (serveur + box Ugoos AM6B+ sous CoreELEC). Il explique, en mots simples, comment l'image et le son voyagent du fichier jusqu'aux enceintes, ce qu'il faut régler une fois, ce qu'il faut vérifier à l'œil et à l'oreille, et comment décrire sa chaîne au serveur (fichier `chaine-decodage.json`).

Rien dans ce guide n'est obligatoire : sans lui, tout fonctionne. Il sert à s'assurer qu'on profite vraiment de ce que les fichiers contiennent.

---

## 1. La chaîne en trois maillons

```
 fichier (film ou épisode)
      │  par le réseau de la maison
      v
 1. la BOX (lecteur)        décode l'image ; NE décode PAS le son : elle l'envoie tel quel (« bitstream », « passthrough »)
      │  câble HDMI
      v
 2. le TÉLÉVISEUR           affiche l'image (Dolby Vision, HDR10, SDR) ; relaie le son sans y toucher
      │  câble HDMI, prise marquée « eARC »
      v
 3. la BARRE DE SON          décode le son (Dolby Atmos, DTS:X…) et le répartit sur ses enceintes
```

La qualité peut se perdre **sans bruit** à trois endroits :
- sur la **box**, si un réglage convertit l'image ou décode le son (le kit pose les bons réglages : passthrough complet, Dolby Vision transmis au téléviseur) ;
- sur le **téléviseur**, si le mode d'image ajoute des traitements (lissage, « amélioration » des couleurs), ou si l'entrée HDMI de la box est réglée en « PCM » au lieu de « Bitstream » / « Pass Through » ;
- entre le **téléviseur et la barre**, si la prise utilisée n'est pas l'eARC, ou si le téléviseur ne relaie pas certains formats (très souvent le DTS sans perte).

## 2. Brancher

Deux façons, à choisir selon le matériel :

| Branchement | Pour | Contre |
|---|---|---|
| **box → téléviseur**, puis **téléviseur (prise eARC) → barre** | le plus sûr pour l'image : le Dolby Vision va directement au téléviseur | le son dépend de ce que le téléviseur sait relayer ; beaucoup de téléviseurs récents ne relaient **pas** le DTS-HD ni le DTS:X |
| **box → barre (entrée HDMI IN) → téléviseur** | la barre reçoit tout le son, DTS compris | l'image traverse la barre : selon les modèles, le **Dolby Vision peut se perdre** (à vérifier à l'œil) |

Le kit de la box pose les réglages qui correspondent à la réponse donnée au questionnaire (`SON_BRANCHEMENT`). En cas de doute, commencer par **box → téléviseur → barre en eARC**.

Sur le téléviseur, une fois :
- activer l'**eARC** (souvent : Son > Sortie audio > eARC / HDMI ARC) ;
- format audio numérique : **Pass Through** (ou « Bitstream », ou « Auto ») ; jamais « PCM » ;
- sur l'entrée HDMI de la box : activer le mode « couleur profonde » / « HDMI Ultra HD Deep Colour » (le nom varie selon la marque).

## 3. Régler l'image (au goût, mais avec un point de départ fidèle)

Point de départ conseillé, en **SDR, en HDR10 et en Dolby Vision** (chaque type d'image a sa propre mémoire sur la plupart des téléviseurs : régler pendant la lecture d'un film de chaque type) :
- mode d'image **Filmmaker** (ou « Cinéma », « Film », « Calibré » selon la marque) ;
- **lissage de mouvement coupé** (TruMotion, Motion Plus, Motionflow…) ;
- « Super résolution », réductions de bruit, « amélioration » IA : **coupées** ;
- capteur de lumière : à couper le soir si l'image change toute seule ;
- en **HDR10** : essayer le **mappage de tons dynamique désactivé**, puis activé, sur une scène connue, et garder ce que l'on préfère.

« Fidèle » ne veut pas dire « plus beau » : si l'image paraît trop sombre dans la journée, c'est normal ; garder un mode lumineux pour la journée et le mode fidèle pour le soir est un bon compromis.

## 4. Vérifier à l'œil et à l'oreille (une soirée suffit)

1. **Dolby Vision** : lancer un film Dolby Vision. Le téléviseur doit afficher « Dolby Vision » (bandeau ou panneau d'informations). Sur la box, l'écran d'informations du kit (« Infos techniques ») indique le profil (profil 7 FEL ou MEL, profil 8).
2. **Dolby Atmos** : lancer un film en TrueHD Atmos. L'afficheur de la barre doit indiquer « DOLBY ATMOS ». S'il affiche « DOLBY DIGITAL » ou « PCM », la chaîne perd quelque chose (voir le point 1 de la partie « Si ça ne va pas »).
3. **DTS** : lancer un film en DTS-HD MA (ou DTS:X). L'afficheur doit indiquer « DTS-HD » ou « DTS:X ». C'est la vérification la plus importante en eARC : de nombreux téléviseurs ne relaient que le cœur DTS 5.1 (avec perte), voire rien.
4. **Noter** ce que l'on a vu, avec la date, dans le profil de décodage (partie 5).

## 5. Décrire sa chaîne au serveur : `chaine-decodage.json`

Le serveur garde une fiche de la chaîne de la maison : `/srv/media-stack/config/home-cinema/chaine-decodage.json`. Le kit la pose à l'installation (d'après `CHAINE_LECTEUR`, `CHAINE_TV` et `CHAINE_BARRE` de `maison.env`) et **ne la remplace jamais** ensuite. Elle sert **à l'affichage seulement** : la page et le bilan disent ce que la chaîne sait jouer ; aucun choix de fichier ou de piste n'en dépend.

Ce qu'elle contient :
- `chaine` : les trois appareils, en clair ;
- `sources` : d'où vient chaque information (notice, fiche du fabricant, ce que l'on a vu sur l'afficheur), **avec une date** ;
- `formats` : pour chaque format de son, trois cases :
  - `tv_relaie` : le téléviseur le transmet-il à la barre ?
  - `barre_decode` : la barre le décode-t-elle ?
  - `vu_afficheur` : l'a-t-on vu sur l'afficheur de la barre ?

  Chaque case vaut `true` (prouvé), `false` (prouvé absent) ou `"a_verifier"`. Une case ne passe à `true` qu'avec une source datée.

Exemple, après avoir vu « DTS:X » sur l'afficheur le 3 janvier :

```json
"sources": {
  "afficheur": {"quoi": "Afficheur de la barre pendant un film DTS:X", "date": "2027-01-03", "etiquette": "vu", "ref": "soirée d'essai"}
},
"formats": {
  "dtsx": {"nom": "DTS:X", "tv_relaie": true, "barre_decode": true, "preuves": ["afficheur"], "vu_afficheur": true}
}
```

Pour modifier le fichier : `sudo nano /srv/media-stack/config/home-cinema/chaine-decodage.json`. Pour vérifier qu'il est bien formé :

    python3 -I /srv/media-stack/scripts/home-cinema-releve.py --verifier-profil

**Barre Samsung HW-Q990C** : si `CHAINE_BARRE` la nomme, le kit prérempli la fiche d'après les fiches officielles de Samsung (Dolby Atmos, TrueHD, Dolby Digital Plus, DTS:X, DTS-HD MA et HRA, DTS : décodés). Ce qui reste à vérifier : ce que **le téléviseur** relaie, et le passage du Dolby Vision si la box est branchée sur la barre (un utilisateur de la même box l'a perdu ainsi). Détails et sources : [box/AUDIO-VIDEO-HW-Q990C.md](box/AUDIO-VIDEO-HW-Q990C.md).

## 6. Ce que fait la pile avec tout ça

Avec la box déclarée et `MINUTERIES=complet`, un relevé tourne chaque matin à 07:05 (lecture seule) :
- **exposition au DTS** : combien de films de la médiathèque ont un son DTS, et lesquels ont été regardés ; utile pour savoir si un téléviseur qui ne relaie pas le DTS est un vrai problème chez soi ;
- **Dolby Vision perdu** : une séance d'un film Dolby Vision qui s'est jouée en HDR10 ou en SDR est signalée au bilan du matin (« Dolby Vision perdu à la lecture »), sans rien changer.

La pile **ne règle jamais** le téléviseur ni la barre, et n'envoie rien à la box pendant une lecture.

## 7. Bon à savoir

- **Dolby Vision, CM 2.9 et CM 4.0** : ce sont deux versions des « consignes » d'affichage que transporte un film Dolby Vision. Un CM 4.0 n'est un plus que s'il contient de vrais réglages fins par écran (niveau « L8 ») ; un CM 2.9 bien fait n'a rien d'inférieur. « CM6 » n'existe pas.
- **HDR10+** : beaucoup de téléviseurs (dont plusieurs marques d'OLED) ne l'affichent pas et le montrent en HDR10. Sans conséquence si les meilleures versions sont en Dolby Vision.
- **Mises à jour** : ne pas mettre à jour le téléviseur, la barre ou le logiciel de la box sans raison ; certaines mises à jour sont irréversibles. Une notification signale les nouvelles versions du logiciel de la box (veille quotidienne, avec la box déclarée et `MINUTERIES=complet`).
- **Avant d'acheter** (barre, téléviseur, lecteur) : vérifier d'abord, avec le relevé « exposition au DTS », combien de films sont concernés ; vérifier sur la fiche du fabricant la prise en charge de l'eARC, du Dolby Atmos et du DTS:X ; attendre des essais publiés pour un modèle annoncé.

## 8. Si ça ne va pas

| Ce que l'on voit | Cause probable | Que faire |
|---|---|---|
| La barre affiche « PCM » ou « DOLBY DIGITAL » sur un film Atmos | entrée HDMI du téléviseur en PCM, ou prise non eARC | téléviseur : format audio Pass Through ; brancher la barre sur la prise marquée eARC ; relancer le film |
| Un film DTS-HD est muet, ou la barre affiche « DTS » seulement | le téléviseur ne relaie pas le DTS sans perte | normal pour beaucoup de téléviseurs ; noter `tv_relaie: false` pour ce format. Pour l'avoir : brancher la box sur l'entrée HDMI de la barre (en vérifiant le Dolby Vision) |
| Le téléviseur affiche « HDR » au lieu de « Dolby Vision » | réglage de la box, ou Dolby Vision bloqué par la barre (branchement par la barre) | relancer le kit de la box (`--appliquer`) ; essayer le branchement box → téléviseur |
| Une seconde de son coupée au début d'un film | bascule de format de la barre | normal (Samsung le décrit pour ses barres) ; le kit ajoute déjà une courte pause au changement de cadence |
