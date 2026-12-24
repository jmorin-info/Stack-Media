# Design v3 « salle de cinéma premium » : kit prêt à déployer (préparé le 22/12/2026, lecture seule)

> **Préparé par l'agent design, sans aucune écriture sur la box.** Accès utilisés : `outils/box/kodi-rssh.sh` (`cat`, `tar c`), `kodi-rpc.py` (Get* seulement), aucune capture neuve (la box ne répondait plus à partir de 12:17 : « No route to host » sur 22 et 8080, TV éteinte ou redémarrage en cours ; la copie du skin et des réglages date de 12:10).
> **Ce qui est PROUVÉ** : sur une copie du skin de la box (`/dev/shm/dv3/skin/1080i`, AF3 3.7.5 avec tous les patchs maison déjà posés) : XML bien formé, appliquer deux fois = une fois, retour octet pour octet (dans n'importe quel ordre), aucun include nouveau non défini, compatibilité avec les patchs `af3-patchs` et `skin-vague-2212` (leurs `verifier` restent « present », leurs `appliquer` ne changent rien). Commande : `python3 -I kodi-design-v3.py --simuler` (lecture seule sur la box, ou `--skin DOSSIER`).
> **Ce qui n'est PAS prouvé** : le RENDU à l'écran (aucun Kodi local). Chaque étape est donc posée séparément, avec contrôle automatique (journal + capture non noire) et retour automatique, et la liste des captures à prendre est donnée ci-dessous.
> Dossier de travail unique : `plan/am6b/kit/design-v3/` ; aucun autre dossier du kit n'est modifié.

## 1. Contenu du dossier

| Fichier | Rôle |
|---|---|
| `kodi-design-v3.py` | **déploiement** : `--simuler`, `--verifier`, `--appliquer [étapes]`, `--retour [étapes]` (gardes, copies, rechargement du skin au repos, contrôle, retour automatique) |
| `reglages-skin-v3.py` | réglages de skin (année, durée) et économiseur : `--simuler --appliquer --retour --veille --veille-retour` |
| `patch-v3-fond.py` | dégradés profonds vers le noir (accueil et hubs) |
| `patch-v3-ligne-info.py` | ligne d'infos sur une seule ligne |
| `patch-v3-spotlight.py` | bannière : logo plus grand, résumé 2 lignes, boutons, fondu au changement de titre |
| `patch-v3-fiche.py` | onglets lisibles, casting en ronds |
| `patch-v3-osd.py` | écran de lecture : barre fine, infos discrètes, dégradé noir |
| `patch-v3-veille.py` + `veille/ambiance-v3.window.xml` | économiseur « ambiance » (fenêtre du skin) |
| `patch-v3-zoom-focus.py` | OPTIONNEL : léger zoom du focus |
| `scripts-box/spotlight-actions.py` | script des boutons « Bande-annonce » et « + Ma liste » (déposé dans `/storage/.kodi/userdata/scripts-v3/`) |
| `accueil/skinvariables-shortcut-homewidgets.json` | nouvel ordre et formats des rangées ; `accueil/homewidgets-avant-v3.json` = état d'avant (retour) |
| `v3lib.py` | bibliothèque commune des patchs (marqueurs `V3-*`, original conservé, retour exact) |

Tous les patchs : `python3 -I patch-v3-X.py appliquer|retour|verifier DOSSIER_1080i` ; marqueurs `V3-*` ; écrivent seulement si TOUT est calculé et XML valide ; ancre introuvable = arrêt sans rien écrire (code 2) ; `verifier` = `present`, `absent` ou `partiel`.

## 2. Les changements, un par un

| # | Changement | Fichier ciblé (skin : `/storage/.kodi/addons/skin.arctic.fuse.3/1080i/`) | Réglage ou patch | Effet attendu | Risque |
|---|---|---|---|---|---|
| 1a | Dégradés profonds : gauche 65 %, bas 80 %, haut 40 %, bord droit 35 %, tous NOIRS, sur le fanart plein cadre (accueil et hubs 1101 à 1104, hors fiche), fondu 350 ms | `Includes_Background.xml` (`Background_Main_Overlay`) | patch `fond` | texte lisible sans voile gris, rangées sur noir profond, OLED : plus de pixels éteints | faible : 4 images du skin déjà présentes ; si le fanart paraît trop sombre, baisser les `colordiffuse` du patch |
| 1b | Logo du titre plus grand (180 px de haut sur 800 px de large, au lieu de 135 sur 640) | `Includes_Info.xml` (`Info_Title`, `Info_Panel`), `Includes_Hubs.xml` (`Hub_Spotlight_Info`) | patch `spotlight` | logo ~33 % plus grand ; le bloc remonte de 50 px (top 280 -> 230) ET sa zone s'allonge de 50 px (nouvel include `Info_Panel_Dimensions_V3`, 470 au lieu de 420) : ligne d'infos, résumé et notes restent EXACTEMENT où ils sont | moyen : positions non vues à l'écran ; ailleurs rien ne change (les paramètres gardent les valeurs d'origine) |
| 1c | Résumé limité à 2 lignes (`plotheight` 120 : zone de 80 px, 2 lignes de 39 px) | `Includes_Hubs.xml` | patch `spotlight` | 2 lignes maximum, coupées à la ligne (Kodi n'a pas de « … » sur un texte multiligne) | moyen : si une accroche (« tagline ») existe, elle reste affichée en gras au-dessus (1 ligne) : c'est voulu (statuts « 4K le 1 janv. 2027 ») ; à vérifier sur capture |
| 1d | Boutons **Lire / Plus d'informations / Bande-annonce / + Ma liste**, cercles de 60 px, focus laiton | `Includes_Hubs.xml` (`Hub_Spotlight`, ids 317/318 et 327/328) + `scripts-box/spotlight-actions.py` | patch `spotlight` + étape `scripts` | 4 boutons alignés sur une ligne ; « Bande-annonce » = `Trailer` de la fiche, sinon `plugin.video.bandes.annonces` par identifiant TMDb (comme le menu d'actions) ; « + Ma liste » ajoute ou retire (même API, profil parent) | moyen : le focus du Spotlight est sur un bouton, le script lit donc `Container(301).ListItem.*` ; à essayer sur un film de la médiathèque ET sur un titre TMDb (hors lecture) |
| 1e | Fondu doux (300 ms, sine) du bloc d'infos quand le titre change | `Includes_Hubs.xml` | patch `spotlight` (animation conditionnelle `Container(301).Scrolling`) | le texte s'efface pendant le défilement de la liste (400 ms) puis revient en fondu ; le fanart faisait déjà son fondu enchaîné de 400 ms (`background_fadetime`, inchangé) | faible ; si le texte « clignote » trop, retirer la ligne `animation` (voir § 6) |
| 1f | Ligne d'infos sur UNE ligne : **année · durée · classification · pastille résolution/HDR · 5.1 · codec · étoiles** (la note) ; valeurs en texte fin 28 px, pastilles rondes laiton entre les valeurs ; les légendes minuscules « SORTIE / CLASSÉ » disparaissent | `Includes_Info.xml` (`Info_Line_Caption`, `InfoLine_Content`), `Includes_InfoLine.xml` (`Info_Line_Labels`) | patch `ligne` + réglages `reglages-skin-v3.py --appliquer` | même rendu sur l'accueil, la fiche et l'OSD d'information ; pastilles qualité groupées à droite des valeurs | moyen : style « Pill » et « Text » du skin non utilisés mais l'ordre y change aussi (un rond de plus en tête) ; sans les réglages, la ligne montre la date complète et pas de durée |
| 2 | Rythme de l'accueil : voir § 4 | `…/skin.arctic.fuse.3/skinvariables-shortcut-homewidgets.json` (profil home) | étape `accueil` | alternance paysage / affiches / numérotée | moyen : régénération des modèles (`buildtemplate`) |
| 3a | Onglets lisibles : non sélectionnés 30 % -> 50 % de blanc (Lire, Bande-annonce, Détails du fichier, Options ; Casting, Réalisation…) | `Includes_Buttons.xml` (`Button_Underline_Switcher`) | patch `fiche` | contraste correct sans perdre la hiérarchie (sélectionné 100 % + soulignement laiton) | faible |
| 3b | Casting en ronds (mêmes dimensions de rangée) | `Includes_DialogInfo.xml` (2 rangées `id 50`) | patch `fiche` | visages ronds, 5 par écran ; équipe (réalisation, scénario) inchangée | moyen : mise en page des étiquettes sous les ronds non vue |
| 3c | Même marge gauche partout | (aucun patch) | constat | logo, ligne, résumé, titres de rangées, boutons : tous à x = 80 sur les captures v22 | néant |
| 4a | Barre de progression fine : 12 -> 6 px (cache 8 -> 4), accent laiton (déjà `ColorHighlight` = `focuscolor.name`) | `Includes_OSD.xml` (`OSD_Progress_BarControls`, `_Markers`, `_Bar`) | patch `osd` | trait fin ; la pastille de recherche (112 px) reste | faible (les extrémités arrondies de la texture se tassent) |
| 4b | Temps écoulé / durée discrets : 70 % de blanc, `font_mini` 24 px | `Includes_OSD.xml` (`OSD_Progress_Labels`) | patch `osd` | moins d'éclat sur l'OLED | faible |
| 4c | Fond dégradé noir : 90 % (au lieu de 75 %), départ à 36 % de la hauteur (au lieu de 50 %) | `Includes_OSD.xml` (`OSD_BackgroundFade_*`) | patch `osd` | dégradé plus doux, aucun aplat gris (le « gris » des captures `demo-osd.png` venait du fondu d'ouverture de 300 ms) | faible |
| 4d | Boutons de l'OSD alignés | NON modifié | à régler d'après capture | sur `demo-osd.png` le cercle de focus commence à x = 82, le temps à x = 100 : écart de 18 px à corriger par `left` des deux libellés de `OSD_Progress_Labels` (valeur à choisir sur capture réelle, je ne le devine pas) | — |
| 5 | Économiseur « ambiance » : fond noir, fanart à 55 %, fondu enchaîné 2,5 s toutes les 45 s, aucun zoom ni glissement, logo + horloge en bas (alternance gauche / droite), fondu vers le noir complet après 20 min | `screensaver-arctic-mirage.xml` + add-on `screensaver.arctic.mirage` + réglage Kodi | patch `veille`, installation de l'add-on, `reglages-skin-v3.py --veille` | voir § 5 | moyen (décision OLED, § 5) |
| 6 | Animations | voir § 6 | | | |

## 3. Ordre de déploiement (tout est réversible séparément)

Avant : `git status` propre côté kit, box libre (aucune lecture, TV allumée, `KODI-VERROU` absent). Le déploiement se refuse sinon.

1. `python3 -I kodi-design-v3.py --simuler` : doit finir par `RESULTAT : OK` (lecture seule). `python3 -I reglages-skin-v3.py --simuler` : état des réglages.
2. `python3 -I kodi-design-v3.py --appliquer scripts fond ligne` puis `python3 -I reglages-skin-v3.py --appliquer` ; capturer (§ 7, séries A).
3. `python3 -I kodi-design-v3.py --appliquer spotlight` ; capturer (série B) ; essayer les deux nouveaux boutons.
4. `python3 -I kodi-design-v3.py --appliquer fiche osd` ; capturer (séries C et D).
5. `python3 -I kodi-design-v3.py --appliquer accueil` (rangées) ; capturer (série E).
6. Optionnel, après avoir regardé le défilement des rangées : `--appliquer zoom`.
7. Optionnel, SUR DÉCISION DE JMORIN (§ 5) : installer l'add-on, `--appliquer veille`, `python3 -I reglages-skin-v3.py --veille`.

Ce que fait `--appliquer` pour chaque pose : attend une box libre ; prend `KODI-VERROU` ; copie les fichiers d'avant dans `sauvegardes/design-v3/<TS>-appliquer/` (station) et `/storage/backup-claude-<TS>-design-v3-appliquer/` (box) ; joue les patchs sur des copies `/dev/shm` ; dépose (`cat > fichier.nouveau && mv`) ; attend l'écran au repos (`scripts/kodi-ecran-repos.py`) puis `ReloadSkin()` ; lit les nouvelles lignes de `kodi.log` (motifs `ERROR` de skin / include / `Misplaced [`) et fait une capture ; **si défaut ou capture noire : remet les fichiers de cette pose et recharge** (code 1). Jamais de CEC, de redémarrage de Kodi, de changement de profil, de `VideoLibrary.Clean`.

## 4. Rythme de l'accueil (étape `accueil`)

Formats d'AF3 disponibles par rangée (`widget_style`) : Landscape, Poster, Square, Circle, Board, Flyer, Card, **Ranked** (numérotée, limitée à 9 éléments par le skin), Stack, Disc, Shelf, Timeline, Gatefold. Avant : `L P P P L P L P P P P P L R P` (Ranked relégué en 14e). Après (mêmes 15 rangées, mêmes `guid`, mêmes chemins ; seul l'ordre change, aucun format n'est modifié) :

`1 Reprendre et À suivre [L] · 2 Mes demandes [P] · 3 Disponibles maintenant [P] · 4 Séance de la semaine [L] · 5 Populaires en France [Ranked, la « tendance » numérotée] · 6 Ma liste [P] · 7 Nouveaux films [P] · 8 Nouveaux épisodes [L] · 9 Recommandés pour toi [P] · 10 Collection du jour [L] · 11 Image et son d'exception [P] · 12 Animés [P] · 13 Films français [P] · 14 Dessins animés MULTi [P] · 15 Sur disque USB [P]`

Soit `L P P L R P P L P L P P P P P` : jamais plus de deux affiches d'affilée dans la première moitié, paysage tous les 3 à 4 rangs, la numérotée en 5e position. **Carrés non retenus** : les affiches 2:3 seraient rognées par un format Square. **« Board » (paysage très large) non retenu faute de vue** : variante à capturer pour « Collection du jour » (`widget_style` = `Board` dans le JSON, puis `--appliquer accueil` ; si la hauteur de rangée change, revenir à Landscape). Espacements verticaux : déjà réguliers (pas de rangée fixe du skin, mêmes constantes pour tous les formats) ; titres de rangées et bannière : même marge (x = 80), constat sur `v22-accueil-apres-0214.png` et `v22-reprendre-apres.png`.
Dépôt : `NODES=/storage/.kodi/userdata/profiles/home/addon_data/script.skinvariables/nodes/skin.arctic.fuse.3/` ; fichier `skinvariables-shortcut-homewidgets.json` (identique au kit `v2-accueil` au 22/12). Après dépôt : `RunScript(script.skinvariables,action=buildtemplate,force=True)` puis `ReloadSkin()` (l'outil attend l'écran au repos). **Le hub Films (`1101widgets`) n'est pas touché.** Si l'agent de la box change entre-temps ce JSON (rangée ajoutée), refaire l'ordre sur la version courante.

## 5. Économiseur « ambiance » : décision à prendre par jmorin (OLED)

Rappel : le 19/12 « Arctic Mirage » avait été ABANDONNÉ pour l'OLED (`UIUX-PLAN` n° 19) ; l'économiseur actuel est **Noir à 5 min** (`screensaver.mode = screensaver.xbmc.builtin.black`). La version v3 répond à la demande du 22/12 en réduisant ce qui use l'écran : fanart à 55 % de luminosité, vignette noire, **aucun mouvement** (le zoom 110 -> 130 % et le glissement permanents d'origine sont retirés : rien à redessiner entre deux fondus, ce qui est aussi la réponse au coût), logo à 70 % et horloge à 50 % qui changent de côté à chaque image, **extinction progressive : après 20 minutes, fondu de 60 s vers le noir complet** (le noir reste le noir : rendu OLED parfait).
Installation de l'add-on (par l'agent de la box, il n'est pas installé) : `kodi-send --action="InstallAddon(screensaver.arctic.mirage)"` (dépôt jurialmunkey déjà connu de `Addons33.db`, version 1.9 ; confirmer la boîte si elle s'affiche) ; l'add-on n'est qu'un lanceur de la fenêtre du skin (`screensaver-arctic-mirage.xml`) que le patch `veille` remplace. Gel des mises à jour : ajouter la règle pour cet add-on comme pour les autres (CONFIG-APPLIQUEE § 64).
Pose : `--appliquer veille`, puis `reglages-skin-v3.py --veille` (refuse si l'add-on est absent ; garde l'ancienne valeur). Retour : `reglages-skin-v3.py --veille-retour` (Noir) et `--retour veille`.
**Coût : à MESURER, pas à affirmer** (la mesure de base du 18/12 donne kodi.bin à 75 % d'un cœur avec le Noir, `CONFIG-APPLIQUEE` § 1094) : 3 relevés de 60 s en lecture seule, avant (Noir) et après (ambiance) : `outils/box/kodi-rssh.sh "top -b -n 4 -d 15 | grep -m4 'kodi.bin'"` et `cat /sys/class/thermal/thermal_zone0/temp` ; décision : garder si l'écart est inférieur à ~5 points de CPU.
Source des images : `special://skin/extras/playlists/RandomMovies.xsp` (films au hasard) ; une autre liste : `Skin.SetString(screensaver.arctic.mirage.path,<chemin .xsp>)`.

## 6. Animations : à activer, à ajuster, à couper si ça saccade

| Animation | État | Durée | Action |
|---|---|---|---|
| Fondu du bloc d'infos de la bannière au changement de titre | **ajoutée** (patch `spotlight`) | 300 ms, sine in/out | à couper si le texte clignote : retirer la ligne `animation … Container(301).Scrolling` de `Hub_Spotlight_Info` (retour de l'étape) |
| Fondu enchaîné du fanart de fond | natif, **gardé** | 400 ms (`background_fadetime`) | ne pas descendre sous 300 ms |
| Dégradés de fond (accueil) | **ajoutés** (patch `fond`) | 350 ms à l'apparition, 250 ms à la disparition | — |
| Léger zoom du focus des rangées | **optionnel** (patch `zoom`) | zoom 100 -> 104 %, 180 ms, cubic out | **à retirer en premier** si le défilement des rangées saccade ; 4 % = 8 px, reste dans l'espace de 40 px entre éléments |
| Rebond du cadre de focus (`Animation_FocusBounce`, zoom 96,5 -> 100 %) | natif, gardé | 150 ms | — |
| Estompage des rangées non focalisées (`Animation_Widget_FadeOut`) | natif, gardé | 200 ms vers 30 % | c'est le « fondu des rangées » : rien à ajouter |
| Défilement des rangées (`List_Core`, `scrolltime`) | natif | 400 ms quadratique | envisageable 300 ms pour plus de vivacité (non fait : paramètre commun à toutes les listes) |
| Défilement automatique de la bannière | natif | `autoscrolltime` = 20 s | garder ; 12 s si on veut plus de mouvement |
| Glissement de 440 px de la bannière vers le bas quand on descend dans les rangées (`Hub_Spotlight`, 400 ms quadratique) | natif | 400 ms | pas de réglage ; `Spotlight.EnableSlide` est déjà faux (fondu à la place). Suspect n° 1 d'une saccade sur S922X à 2160p : le dire à jmorin avant de patcher |
| Zoom du fanart quand la bannière est visible (`Background_Main_Zoomer`, 400 ms sine) | natif | 400 ms | candidat à couper si saccade (paramètre `condition_zoomer`) |
| Zoom + glissement permanents de l'économiseur d'origine | **retirés** (patch `veille`) | (10 s et 6 s en boucle) | — |
| Thèmes saisonniers, fonds vidéo | déjà coupés | — | — |

## 7. Captures à prendre pour valider (`scripts/kodi-capture-fb.sh --capturer NOM`, sans navigation autre que celle de l'agent de la box)

- **A (fond, ligne)** : `v3-A1-accueil-bannière` (film avec logo large type « INCEPTION »), `v3-A2-accueil-logo-haut` (logo plus haut que large), `v3-A3-ligne-info` (ligne complète : année · durée · -12 · HD · 5.1 · Dolby · étoiles), `v3-A4-ligne-serie`, `v3-A5-ligne-sans-infos-tech` (titre TMDb : pas de rond orphelin ni de rond en tête).
- **B (spotlight)** : `v3-B1-boutons` (4 boutons, focus sur chacun), `v3-B2-resume-2-lignes` (plot long + accroche), `v3-B3-fondu` (relevé à l'œil par jmorin : texte qui s'efface puis revient), essais : « Bande-annonce » (film bibliothèque et titre TMDb), « + Ma liste » (puis retirer).
- **C (fiche)** : `v3-C1-fiche-film`, `v3-C2-fiche-serie`, `v3-C3-casting-ronds`.
- **D (OSD)** : `v3-D1-osd-pause`, `v3-D2-osd-recherche` (via `scripts/kodi-design.py --demo`, clip maison, jamais un titre de jmorin), `v3-D3-barre-fine-zoom`.
- **E (rangées)** : `v3-E1-reprendre-paysage`, `v3-E2-numerotee`, `v3-E3-collection-du-jour` (+ variante Board).
- **F (veille)** : `v3-F1-veille` (écran de veille actif, vue du logo à gauche puis à droite), mesure de CPU (§ 5).
À regarder en priorité : le bas du bloc d'infos de la bannière (écrêtage), l'alignement vertical des 4 boutons, la hauteur du résumé, la hauteur de la ligne d'infos avec les étoiles, les ronds orphelins.

## 8. Retour arrière

- Par étape : `python3 -I kodi-design-v3.py --retour spotlight` (idem `fond`, `ligne`, `fiche`, `osd`, `zoom`, `veille`, `scripts`, `accueil`) ; tout d'un coup : `--retour` (sans étape ; `accueil` à part : `--retour accueil`). Réglages : `reglages-skin-v3.py --retour` et `--veille-retour`.
- Les patchs sont indépendants : retirer n'importe lequel n'affecte pas les autres (vérifié : 7 retraits isolés == pose sans lui ; retour dans un ordre aléatoire == fichiers d'origine).
- Copies d'avant : `sauvegardes/design-v3/<TS>-appliquer/` et `/storage/backup-claude-<TS>-design-v3-appliquer/` ; à la main : `cp -p /storage/backup-claude-<TS>-design-v3-appliquer/<fichier> /storage/.kodi/addons/skin.arctic.fuse.3/1080i/` puis `kodi-send --action="ReloadSkin()"` à l'écran au repos.
- **Cohabitation avec `af3-patchs.sh`** : ses patchs (sortie, classification, FEL, typo, pastille, ligne-tech, vague-2212…) se posent AVANT ceux du v3 et gardent leurs ancres (vérifié). Pour retirer un patch d'`af3-patchs` qui touche `Includes_InfoLine.xml`, `Includes_Info.xml` ou `Includes_DialogInfo.xml`, **retirer d'abord `ligne` / `spotlight` / `fiche` du v3** (le retour du v3 rend le texte tel qu'il était à la pose, patchs maison compris). Une mise à jour d'AF3 efface tout : `af3-patchs.sh --appliquer` puis `kodi-design-v3.py --appliquer` ; si une ancre a changé, le patch s'arrête sans rien écrire.

## 9. Points de vigilance

1. **Rendu non vu** : c'est la raison des poses par étape. Les valeurs à retoucher d'après capture sont toutes des constantes en tête de patch (`colordiffuse` des dégradés, 190/180/800 du logo, 120 du résumé, 6 px de la barre).
2. **Résumé « 2 lignes »** : l'espace réservé au résumé n'est pas celui du skin d'origine (paramètre `plotheight` non transmis avant) ; si le résumé est écrêté de façon bizarre ou absent, mettre `<param name="plotheight">160</param>` ou retirer la ligne.
3. **Animation de zoom `Focus`** : l'état final est censé être conservé tant que l'élément a le focus (comportement de Kodi pour les animations Focus/Unfocus) ; à confirmer sur capture, sinon retirer l'étape `zoom`.
4. **Boutons de la bannière** : « Bande-annonce » joue en plein écran ; le script est autonome (n'ajoute rien à `plugin.video.mes.demandes`). Les libellés sont en dur en français.
5. **La ligne d'infos change aussi** sur la fiche et l'infobulle de l'OSD (même composant) : c'est voulu (cohérence) ; retour par l'étape `ligne` seule.
6. **Économiseur** : décision OLED (§ 5) ; l'étape `veille` seule ne change rien tant que le réglage n'est pas modifié.
7. Les gardes de `kodi-ecran-noir.py` (chien de garde) ne sont pas touchées ; avec l'ambiance, `System.ScreenSaverActive` reste vrai : le chien de garde ne s'en occupe pas.
8. Mise à jour d'Arctic Fuse 3 : toujours gelée (règles `update_rules`) ; à la prochaine, rejouer `af3-patchs.sh --appliquer` puis ce kit.
