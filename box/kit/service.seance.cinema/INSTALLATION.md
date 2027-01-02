# service.seance.cinema 1.0.0 — « Séance de la semaine » (installation et tests pour l'agent de la box)

Écrit le 19/12/2026 par la session « séance ». **Rien n'a été installé ni écrit sur la box.** Seul l'agent de la box est autorisé
à le faire, en suivant ce document. Partie station : déjà en place et testée (voir `GUIDE.md` § « Séance de la semaine »).

## 1. Ce que fait l'add-on

Comme au cinéma : quand jmorin lance un **film de la bibliothèque**, Kodi passe d'abord, une fois par semaine :

1. le carton d'ouverture « Prochainement » (`clips/ouverture.mkv`, 5 s) ;
2. les bandes-annonces de la semaine (4 par défaut, 1 à 6), classées selon ses goûts ;
3. l'intro son juste avant le film, choisie selon le film : Dolby Vision + Atmos → `intro-dv-atmos`, Atmos → `intro-atmos`,
   DTS:X → `intro-dtsx`, sinon `intro-neutre` (« Bonne séance », 7 s, HEVC 2160p, E-AC3 5.1) ;
4. puis le film, qui démarre seul.

Jamais sur un épisode, une reprise (point de reprise > 0), une bande-annonce, un flux `plugin://` ou `http`, une liste de lecture de
l'utilisateur, ni sur le profil Enfants (nom de profil contenant « enfant » ou « kids »).

Commandes pendant la séance (aucune touche à reprogrammer) :

| Touche | Effet |
|---|---|
| Suivant (`skipnext`), flèche droite, haut, avance rapide (tout saut en avant) | élément suivant (bande-annonce, intro, puis film) |
| Stop | toute la séance est passée : le film démarre aussitôt (depuis le début) |
| Retour (sortie du plein écran) | idem : saut direct au film, retour au plein écran |
| Pause sur une bande-annonce | menu : Reprendre / + Ma liste / Me prévenir à la sortie / Passer au film |

Entrées de l'accueil :

- rangée (widget) : `plugin://service.seance.cinema/` (« ▶ Séance de la semaine », « Démos Dolby / DTS », puis chaque bande-annonce,
  menu contextuel + Ma liste / Me prévenir / Lancer à partir d'ici) ;
- bouton : `RunPlugin(plugin://service.seance.cinema/?action=jouer)` ;
- démos : `plugin://service.seance.cinema/?action=demos` (collection jouable pour tester son et image, sans fiche de bibliothèque).

Réglages (Add-ons > Services > Séance de la semaine) : activé, nombre de bandes-annonces (4), proposée à partir du (mercredi), carton
d'ouverture, **Rejouer la séance avant le prochain film** (bouton), intro son (oui), intro « avec la séance de la semaine » (défaut) ou
« avant chaque film », dossier local des intros et démos (`/storage/seance-clips/`), interception des films (niveau avancé).

### Version 1.4.0 (02/01/2027) : bandes-annonces assorties au film

Au lancement d'un film, les bandes-annonces ne sont plus « les premières de la semaine » : `C.bandes_choisies` (seance_commun.py) les choisit avec `bandes_annonces.choisir`
(copies identiques de `scripts/lot_seance/bandes_annonces.py` et `profil.py`, posées dans `resources/lib/`) **parmi les bandes du manifeste en cache**, donc déjà sur la station :
aucune recherche, aucun téléchargement, aucun appel HTTP. Le film est lu par JSON-RPC local (genre, TMDb, saga, titre, classification) ; genres anglais ou français des deux côtés
ramenés au français. Écartées : la bande du film lancé et celles déjà passées lors des dernières séances (24 clés gardées dans `etat.json`). Peu de bandes assorties : 2 au moins
sont jouées si possible ; aucune ne va : liste hebdomadaire sans le film, jamais zéro bande ni la bande du film lui-même. Le choix est gardé dans `etat.json` (semaine + film) :
`main.py` (bouton Lecture, « Séance » à la demande) et `service.py` (lecture lancée hors plugin) jouent la MÊME liste. « Due » reste fondé sur le manifeste ; la séance libre (bouton
de l'accueil, rangée, « à partir d'ici », + Ma liste) et les épisodes gardent la liste hebdomadaire ; profil Enfants : aucune séance.
Réglage **« Bandes-annonces assorties au film »** (activé par défaut) : désactivé = comportement exact de la 1.3.0. Erreur, module illisible ou choix plus long que 1 s : 1.3.0 aussi.
Pose : `python3 -I scripts/seance-140-box.py --simuler` puis `--appliquer` (retour : `--retour TS`) ; essais : `seance-bandes-assorties-test.py`, `seance-140-pose-test.py`.
Tests box à ajouter : **T12** film d'horreur (ou autre genre présent au manifeste) : le journal `kodi.log` dit « bandes assorties à … » et les bandes jouées vont avec le genre ;
**T13** réglage coupé : les 4 premières de la semaine, comme avant. Non essayé sur la vraie box.

## 2. Prérequis côté box (à vérifier, lecture seule)

- Kodi 21.3, profil `home` (jmorin). Add-on **plugin.video.mes.demandes** installé et configuré : `service_url`
  (`http://10.0.0.10:8480`) et `service_token` sont relus par cet add-on (aucun secret dans son code).
- Accès SMB `smb://10.0.0.10/media/` déjà mémorisé (`passwords.xml`) : les fichiers sont dans `smb://10.0.0.10/media/seance/`
  (dossier **hors sources** de la bibliothèque : aucune fiche, aucun scan ; ne PAS l'ajouter comme source).
- Test d'accès : `Files.GetDirectory` sur `smb://10.0.0.10/media/seance/2026-S51/` doit lister 6 fichiers.
- Décodage : VP9 2160p 10 bits et H.264 relevés dans `/sys/class/amstream/vcodec_profile` le 19/12 ; AV1 non (`av1_unsupport`) :
  la station ne télécharge jamais d'AV1.

## 3. Installation (agent de la box)

Respecter `KODI-VERROU`, refuser pendant une lecture, sauvegarde datée avant tout (comme `scripts/trailers-box.sh`).

1. Copier le dossier `plan/am6b/kit/service.seance.cinema/` vers `/storage/.kodi/addons/service.seance.cinema/` (sans `INSTALLATION.md`
   si on préfère ; sans `__pycache__`). Propriétaire root, 644 / 755.
2. `UpdateLocalAddons`, puis `Addons.SetAddonEnabled {"addonid":"service.seance.cinema","enabled":true}` (dans le profil home).
3. Vérifier dans `kodi.log` : `[service.seance.cinema] service démarré`, puis dans les 30 s aucun « manifeste : service injoignable ».
   Le manifeste est mis en cache dans `special://profile/addon_data/service.seance.cinema/manifeste.json`.
4. (Facultatif) Rangée de l'accueil « Séance de la semaine » : widget AF3 sur `plugin://service.seance.cinema/` ; bouton
   `RunPlugin(plugin://service.seance.cinema/?action=jouer)`. Mêmes règles que les autres rangées du kit (`v2-accueil`), au plus une rangée.
5. (Facultatif, recommandé) Copie locale des intros et démos, pour que l'intro marche station éteinte :
   `scripts/seance-clips-box.sh --simuler [--dest DIR] [--essentiel]` puis `--appliquer` avec le même DIR. Choisir DIR :
   `/storage/seance-clips` (défaut) si la place le permet (marge 1 Go), sinon un disque USB sain (`/var/media/<disque>/seance-clips`) et
   régler « Dossier local » de l'add-on sur ce chemin. `--essentiel` = ouverture + intros seulement (au 19/12 : ≈ 0,36 Go = Dolby « Amaze » TrueHD Atmos + DTS:X « Movement »
   + clips maison). Collection complète : ≈ 4,5 Go (16 clips, `seance/clips/demos/catalogue.json`) + intros.
   Retour : `--retour --dest DIR` (ne supprime que les fichiers listés dans `DIR/.seance-sync.json`).

Retour arrière de l'add-on : `Addons.SetAddonEnabled` false, supprimer `/storage/.kodi/addons/service.seance.cinema/` et
`userdata/profiles/home/addon_data/service.seance.cinema/`, retirer la rangée/bouton éventuels.

## 4. Tests à faire (dans cet ordre, TV allumée, jmorin prévenu)

| # | Test | Attendu |
|---|---|---|
| T1 | Rangée `plugin://service.seance.cinema/` | 6 bandes-annonces de la semaine S51, libellés avec résolution et version (VOSTFR/VO) |
| T2 | « ▶ Séance de la semaine » | carton « Prochainement », puis les bandes-annonces en plein écran ; flèche droite → suivante ; Stop → arrêt |
| T3 | Lancer un film SDR sans point de reprise (ex. un film 1080p) | séance (4 BA) + intro neutre + film ; **le film démarre à 0:00**, LPM choisit audio/sous-titres comme d'habitude (`kodi.log` : LPM après `onAVStarted` du film) |
| T4 | Relancer un autre film | **pas** de séance (déjà vue cette semaine) ; avec « intro avant chaque film », seulement l'intro |
| T5 | Réglage « Rejouer la séance » puis film Dolby Vision + Atmos (FEL) | séance + intro (`intro-dv-atmos` si déposée, sinon `intro-atmos`, sinon neutre) ; **le film passe bien en DV** (bascule DV, FEL), passthrough TrueHD Atmos, fréquence d'affichage du film (23,976) |
| T6 | Pendant une BA : Stop | le film démarre tout de suite, depuis le début |
| T7 | Pendant une BA : Retour | saut direct au film, plein écran |
| T8 | Pendant une BA : Pause → « + Ma liste » | notification « ajouté à Ma liste » ; le titre apparaît dans Ma liste (page 8480) |
| T9 | Épisode de série, reprise d'un film entamé, profil Enfants, bande-annonce TMDb Helper | aucune séance |
| T10 | Station injoignable (simuler : réglage « service_url » faux NE suffit PAS, c'est le cache qui sert ; couper le SMB en débranchant le câble réseau de la station n'est pas souhaitable) : à défaut, vérifier dans `kodi.log` la ligne « décision … s » (< 2 s) au T3 | le film n'attend jamais plus de 2 s |
| T11 | Après le film de T3 | le film est marqué vu normalement à la fin ; **aucune** bande-annonce n'apparaît dans la bibliothèque, ni dans « En cours » |

Relevés utiles : `grep service.seance.cinema kodi.log`, `Player.GetItem` pendant la séance, `Playlist.GetItems {"playlistid":1}`.

## 5. Risques connus (à surveiller)

- **Interception de `Player.OnPlay`** : Kodi n'offre pas de crochet « avant lecture ». Le service réagit à `onPlayBackStarted` (fichier
  ouvert, avant la première image en général) et remplace la lecture par la liste. On peut donc voir une fraction de seconde du film, et la
  TV peut basculer brièvement de mode (fréquence, DV) avant la première bande-annonce. Si c'est gênant : réglage « Intercepter le lancement
  des films » = non, et la séance se lance par la rangée ou le bouton.
- **Listes de lecture Kodi** : la séance utilise la liste vidéo (id 1) ; elle est vidée au lancement. Le service n'intervient pas si
  l'utilisateur jouait déjà une liste de plus d'un élément. Mélange (shuffle) désactivé ; répétition non modifiée (si jmorin a activé
  « répéter tout » sur la liste vidéo, la liste recommencerait après le film : vérifier `Player.GetProperties repeat` = off).
- Kodi peut signaler une « fin » entre deux éléments : le service attend 1,5 s et ne relance le film seul que si plus rien ne joue.
- Le film est rejoué comme **élément de bibliothèque** (`movieid`) : fiche, reprise, « vu », LPM, DV et fréquence se comportent comme une
  lecture normale. Les bandes-annonces sont des fichiers hors bibliothèque : Kodi peut noter un point de reprise dans sa table `files`
  (invisible dans les rangées de la bibliothèque).
- Retour pendant la séance : la vidéo continue un court instant en fond (lecture fenêtrée, « skip DV for windowed playback ») avant le saut
  au film ; sans conséquence pour le film.
- `streamdetails` : la détection Atmos/DTS:X repose sur les codecs de Kodi 21 (`truehd_atmos`, `eac3_ddp_atmos`, `dtshd_ma_x`), puis sur le
  nom du fichier. Un film mal sondé prend l'intro neutre (sans gravité).
- Intros (refaites le 19/12 après la démonstration) : `intro-dv-atmos` = `intro-atmos` = Dolby « Element » 4K (MKV 2160p **23,976**, Dolby Vision P8.1 + TrueHD Atmos 7.1 en 1re piste, E-AC3 Atmos en 2e, 110 s) : aucune bascule de fréquence entre la séance, l'intro et un film 23,976 ;
  `intro-dtsx` = DTS:X (MKV 2160p 23,976 HDR10, 50 s). Ancien « Amaze » 1080p24 (2 bascules HDMI) abandonné. Cartons : `ouverture` « Prochainement » (5 s) et `annonce` « Votre film va commencer · Bonne séance » (6 s), tous deux
  2160p 23,976 HEVC 10 bits, E-AC3 5.1 **muette** par défaut ; `intro-neutre` = `annonce` (repli). Copie box : `seance-clips-box.sh --essentiel` copie maintenant aussi `annonce` (6 fichiers, ~1,5 Go : l'Element est copié sous 2 noms).
  Vérifier au T5 que la 1re piste (TrueHD Atmos) est bien celle jouée par Kodi (LPM ne doit pas basculer sur la piste AC3/E-AC3).
- Séance normalisée (19/12) : ouverture, bandes-annonces et intro neutre sont TOUS en 3840x2160 23,976 HEVC 10 bits SDR : plus de
  bascule HDMI entre deux clips (relevé avant : 7 bascules en 18 s). Les démos ne sont pas réencodées.
