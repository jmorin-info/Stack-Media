# Inventaire de la box de référence (Ugoos AM6B+ de la maison) et sort de chaque élément dans le kit

> **Document de travail de la personne qui maintient le kit** : pour installer une box, lire [LISEZMOI.md](LISEZMOI.md). Les fichiers `plan/…` et `GUIDE-EXPLOITATION.md` cités ci-dessous restent sur la machine d'origine : ils ne font pas partie de la copie publique (audit produit du 23/12, C38).

Établi le 23/12/2026 **sans aucun accès à la box de référence**. Sources :
- la sauvegarde hebdomadaire déjà rapatriée `box-20261219-110518.tar.zst` ;
- le journal des changements `plan/am6b/CONFIG-APPLIQUEE.md` (jusqu'au § 70) ;
- les audits vidéo et audio du 19/12 ;
- le kit `plan/am6b/kit/` et ses fichiers `versions-attendues.txt` et `design-tv-poses.txt` ;
- le guide `GUIDE-EXPLOITATION.md` (design TV posé le 22/12).

Ce qui a été posé sur la box après la sauvegarde du 19/12 (design v3, design TV, épisode suivant, sons d'interface) est reconstitué d'après ces documents. La prochaine sauvegarde hebdomadaire permettra de régénérer les modèles : `kit_box.py modeles-extraire`.

Classement de chaque élément :
- **[TOUS]** identique pour tous, posé tel quel ;
- **[MATÉRIEL]** dépend du téléviseur, du son, de la télécommande ou du réseau du foyer : réglé par le questionnaire, jamais recopié ;
- **[FOYER]** dépend du serveur du foyer : adresses et identifiants pris dans `maison.env` et les secrets du serveur ;
- **[PERSO]** propre à la maison de référence : **exclu** du kit.

## 1. Système

| Élément | Box de référence | Kit |
|---|---|---|
| Système | CoreELEC 21.3-Omega, build avdvplus R10 (20260905215525), noyau 4.9 « ng », espace utilisateur arm 32 bits | [TOUS] le kit exige CoreELEC **21.x** (Kodi 21) et refuse une autre version. Le build avdvplus n'est pas obligatoire : voir MISE-EN-ROUTE |
| Kodi | 21.3 « Omega » | [TOUS] |
| Modules Dolby Vision `dovi.ko` / `dovi5.ko` (`/storage/.config`) | présents (exigés par avdvplus) | [MATÉRIEL] **non fournis** (binaires de tiers) : étape manuelle de MISE-EN-ROUTE, seulement avec avdvplus et un téléviseur Dolby Vision |
| Mises à jour de CoreELEC | manuelles (§ 10 et MAJ-COREELEC-20261222) | [TOUS] rien n'est changé |
| `autostart.sh` | attente d'un réseau stable (30 s au plus), économie d'énergie Wi-Fi coupée, profil principal forcé au démarrage | [TOUS] version générique `modeles/config/autostart.sh` (sans les adresses de la maison) |
| Filet noyau `sysctl.d/90-panne.conf` | `softlockup_panic=1`, `panic=10` | [TOUS] posé |
| Arrêt propre de Kodi (`kodi.service.d/v1-07-arret-propre.conf`) | posé le 18/12 | [TOUS] posé |
| Pare-feu CoreELEC | profil « Réseau domestique » (`RULES="home"`) | [TOUS] posé (`.cache/services/iptables.conf`) |
| `hdmi-garde` (écran noir à l'allumage du LG C4) | service lié à Kodi | [MATÉRIEL] option `HDMI_GARDE=oui` (`box.env`), désactivée par défaut |
| `wifi-watch` (reconnexion Wi-Fi après une veille) | service, réseau Wi-Fi de la box de référence | [MATÉRIEL] posé seulement si la box est en Wi-Fi **et** si `WIFI_SSID` est renseigné. Le nom du réseau de la maison est **exclu** |
| `usb-bibliotheque` (disque USB ajouté à la bibliothèque) | service, adresses du serveur de la maison | [FOYER] posé, adresses remplacées par celles du serveur du foyer |
| `temoin-station` (la box signale à l'écran une station muette depuis 15 min) | service, adresse du serveur de la maison | [PERSO] posé par `scripts/temoin-station-box.sh`, pas repris par le kit |
| Mot de passe root SSH | changé par la maison | [FOYER] lu dans `secrets-maison.env` (`BOX_MOT_DE_PASSE_ROOT`) ; le kit ne le change pas |
| Réseau : Wi-Fi + CPL de secours, adresses fixes réservées | propre à la maison | [PERSO] exclu ; [MATÉRIEL] question « câble ou Wi-Fi » |

## 2. Add-ons

Le kit ne redistribue **aucun** add-on tiers. Chacun est téléchargé à l'installation depuis sa source officielle, à la version de la référence, puis son empreinte est vérifiée (`manifeste/addons-tiers.lock`).

Les versions sont figées : avec Arctic Fuse 3 3.8.8 et TMDb Helper 6.22.9 (les dernières au 23/12), trois correctifs maison ne s'appliquent plus. Ce sont `patch-classification`, `v3-spotlight` et TMDBH-FR (essai hors ligne du 23/12). Les mises à jour automatiques sont donc gelées.

### 2.1 Tiers (téléchargés, versions figées)

| Add-on | Version (référence → kit) | Source officielle | Rôle |
|---|---|---|---|
| skin.arctic.fuse.3 | 3.7.5 → 3.7.5 | dépôt jurialmunkey, révision `8d9dd603` (avant la purge du 23/12) | habillage. Zip officiel **identique** à la copie de la box (prouvé hors ligne), sauf les fichiers corrigés par la maison |
| plugin.video.themoviedb.helper | 6.22.8 → 6.22.8 | GitHub jurialmunkey, révision `4cd6d711` (le zip 6.22.8 n'est plus publié) | fiches, lecteurs |
| script.skinvariables | 2.3.21 → 2.3.21 | GitHub, révision `160cfd30` | rangées et menus de l'habillage |
| script.module.jurialmunkey | 0.2.39 | GitHub, révision `b0628ab9` | bibliothèque commune |
| script.module.infotagger | 0.1.0 | dépôt jurialmunkey | exigé par TMDb Helper |
| script.texturemaker | 0.2.11 | dépôt jurialmunkey | |
| resource.font.inter.unicode | 0.0.2 | dépôt jurialmunkey | police |
| resource.images.arctic.splash | 1.1.4 → **1.2.0** | dépôt jurialmunkey | la 1.1.4 n'est plus publiée (AF3 demande ≥ 1.1.1) |
| screensaver.arctic.mirage | 1.9 | dépôt jurialmunkey | économiseur « ambiance » (design v3) |
| repository.jurialmunkey | 3.7 → **3.8** | dépôt jurialmunkey | avis de mises à jour seulement |
| service.upnext | 1.4.1 | dépôt officiel Kodi (Omega) | enchaînement des épisodes |
| service.languagepreferencemanager | 1.1.0 | dépôt officiel Kodi | choix automatique des pistes |
| script.module.autocompletion | 2.1.1 | dépôt officiel Kodi | suggestions de recherche |
| resource.language.fr_fr | 11.0.112 | dépôt officiel Kodi | |
| resource.images.studios.coloured | 0.0.24 | dépôt officiel Kodi | logos des studios |
| resource.images.weathericons.white | 0.0.6 | dépôt officiel Kodi | |
| weather.openmeteo | 1.0.29 | dépôt officiel Kodi | météo (la ville se choisit sur la box) |
| script.skinshortcuts, script.module.* (requests, certifi, urllib3, idna, chardet, six, dateutil, pytz, qrcode, addon.signals, unidecode, simpleeval, imdbratings) | versions de l'index officiel | dépôt officiel Kodi | dépendances, ajoutées et figées par `kit_box.py figer` |

Les add-ons fournis avec CoreELEC (scrapers TMDb, `inputstream.adaptive`, `script.module.pil`…) ne sont pas téléchargés : voir `manifeste/systeme-coreelec-21.txt`.

### 2.2 Correctifs maison des tiers (rejoués sur le serveur, jamais sur la box)

- **Arctic Fuse 3** : 38 étapes (`manifeste/chaine-skin.txt`), plus un contrôle que tous les XML sont bien formés. La 38e (`qui-regarde-entete`, prénom de « Qui regarde ? » avant l'heure dans l'en-tête) n'est jouée qu'avec l'option `QUI_REGARDE=oui` (défaut) de `box.env`. Elles couvrent les rangées « Mes demandes » et la disponibilité, la traduction française complète, la provenance, la bande-annonce en plein écran, la séance, les logos, les polices CJK, le focus, l'OSD, la classification en français, la pastille, la vague du 22/12, le design v3 (fond, ligne d'info, Spotlight, fiche, OSD, veille) et les 9 correctifs du design TV.
  - Toutes sont jouées hors ligne sur le zip officiel 3.7.5 ; résultat : tout « présent », XML bien formés.
  - Non posés, comme sur la référence : `v3-zoom` et `v3-osdalign`.
- **TMDb Helper** : TMDBH-FR (dates et libellés en français).
- **Language Preference Manager 1.1.0** : variante « régionale ».
- **Autocomplétion** : `client=firefox`.

### 2.3 Maison (code de la maison, copié depuis `plan/am6b/kit/`)

| Add-on | Version | Réglages posés |
|---|---|---|
| plugin.video.mes.demandes | 1.7.0 | [FOYER] `service_url` = `http://<serveur>:8480`, jeton du serveur |
| plugin.video.mes.suggestions | 1.3.2 | utilise les réglages de « Mes demandes » |
| plugin.video.stream.alldebrid | 1.3.2 | [FOYER] `serveur_url` = `http://<serveur>:8481`, jeton, hôte de secours |
| plugin.video.bandes.annonces | 1.0.5 | [FOYER] `config.json` (profil maître) = `http://<serveur>:8485`, jeton |
| script.demande.media | 1.3.1 | [FOYER] Radarr / Sonarr du serveur, profils de qualité (`box.env`) |
| script.infos.techniques, script.seance.lancer | 1.0.1, 1.0.0 | |
| service.reperes.saut | 1.4.0 | lit le service de « Mes demandes » ; « Ton avis ? » à la fin d'un film (réglage `note_fin`, oui par défaut) |
| service.seance.cinema | 1.2.1 | réglages de la référence (4 bandes-annonces, mardi) |
| resource.uisounds.maison.discret / .present | 1.0.0 | sons d'interface (« discret » actif) |
| service.qui.regarde | 1.1.0 | « Qui regarde ? » : choix du profil du foyer, avec sa photo (route `/api/tv/profil` du serveur, adresse de « Mes demandes », aucun jeton). Touche F7 (`userdata/keymaps/zz-qui-regarde.xml`) et entrée en tête du menu d'alimentation (home et Enfants). Ne change jamais de profil Kodi. Option `QUI_REGARDE` de `box.env` (défaut `oui`) : à `non`, ni l'add-on, ni la touche, ni l'entrée de menu, ni le patch d'en-tête ne sont posés |

### 2.4 Exclus

| Add-on | Raison |
|---|---|
| pvr.freebox | [PERSO] box Internet de la maison, jeton d'appairage |
| plugin.video.youtube | [PERSO] clés API et comptes personnels ; installable à la main |
| plugin.video.imdb.trailers, plugin.program.autocompletion (désactivé), skin.arctic.fuse.2, skin.cpm.estuary, skin.avdvplus.estuary | inutiles (secours ou essais) |
| repository.jamal2362 | rôle inconnu : **question à la maison** |

## 3. Habillage et design

| Élément | Kit |
|---|---|
| Réglages d'Arctic Fuse 3 (354 hors défaut, profil principal ; idem Enfants) | [TOUS] `modeles/profils/*/addon_data/skin.arctic.fuse.3/settings.xml`, tirés de la sauvegarde du 19/12, avec les réglages des lots v3 et TV du 22/12 (14 réglages). **Vidés** : date de dernière connexion, dossier des fonds de démarrage personnels |
| Rangées et menus (nœuds SkinVariables) | [TOUS] référence du 19/12 + 8 fichiers JSON du design TV (`kit/design-tv/json/apres`) ; « À la une » = `spotlight-recents.json` |
| Boutons du Spotlight (`userdata/scripts-v3/spotlight-actions.py`) | [TOUS] posé |
| Listes intelligentes (13 `kit-*.xsp` + `usb-films.xsp` ; 6 pour Enfants) | [TOUS] posées |
| Fonds de démarrage `userdata/fonds-demarrage/` | [PERSO] exclus (images personnelles) |
| Favoris (`favourites.xml`) | [PERSO] exclus |
| Économiseur | [TOUS] « ambiance » (`screensaver.arctic.mirage`), 5 min |

## 4. Réglages de Kodi (`guisettings.xml`)

Le détail est dans `manifeste/reglages-communs.json`. Les réglages sont posés « à froid », Kodi arrêté.

- **[TOUS] profils** : habillage, sons maison, français, clavier AZERTY, bibliothèque mise à jour au démarrage et en arrière-plan, sélection = lecture, sagas regroupées, première saison non vue sélectionnée.
  - Sous-titres : taille 32, bordure 12, couleur gris clair, position, polices imposées.
  - Divers : SMB 3 minimum, cache de 512 Mo, météo Open-Meteo, écrans annexes éteints, compression dynamique coupée, extinction = veille, add-ons inconnus autorisés, mises à jour en avis seulement.
- **[TOUS] profil principal** : audio anglais d'abord (Language Preference Manager règle le reste), sous-titres français, résumés des non-vus masqués. Le questionnaire peut passer l'audio en VF (`PREFERENCE_LANGUE=vf`).
- **[TOUS] profil Enfants** : audio français, pas de sous-titres, suppression de fichiers interdite, luminance de l'interface 45.
- **[FOYER]** serveur web de Kodi (port 8080), avec identifiant et mot de passe repris des secrets du serveur. L'application du serveur pilote Kodi par JSON-RPC.
- **[MATÉRIEL]** affichage, liste blanche, délai de changement de fréquence, Dolby Vision, sortie et formats audio : voir § 6.
- **[PERSO] exclus** : identifiant d'appareil (`deviceuuid` : celui de la box du foyer est conservé), charge VSVDB Dolby Vision et luminances propres au LG C4 de la maison, identifiants du serveur web.

## 5. Profils, sources, bibliothèque

| Élément | Référence | Kit |
|---|---|---|
| Profils | maître ; « home » (principal) ; « Enfants » (sans code, sans droit sur les sources, base/sources/mots de passe partagés par liens) ; démarrage sur « home » | [TOUS] identique ; nom du principal réglable (`KODI_PROFIL_PRINCIPAL`) ; Enfants facultatif (questionnaire) |
| Sources | `smb://<serveur>/media/movies/`, `…/tv/` ; disque Trident ; disque USB | [FOYER] Films et Séries vers le serveur du foyer ; Trident et disque USB [PERSO] exclus (`usb-bibliotheque` ajoute un disque branché) |
| Identifiants SMB | `passwords.xml` (600) | [FOYER] utilisateur `kodi`, mot de passe du serveur (`secrets/samba_kodi_password`) |
| Scrapers | TMDb films et séries en français, fanart.tv | [TOUS] posés dans la base du profil principal |
| `advancedsettings.xml` | délais réseau et SMB, état « vu » importé des NFO, pas de nettoyage automatique, bonus exclus | [TOUS] copie du kit (sans la ligne propre au disque « Nouveau nom ») |
| Bibliothèque, états vu, reprises, notes, historique, « Ma liste » | | [PERSO] **jamais** copiés |
| Comptes (TMDb, Trakt, OMDb, YouTube) | clés et jetons | [PERSO] exclus. La clé OMDb (notes IMDb / Rotten Tomatoes) se saisit à la main si on en veut une |

## 6. Ce qui dépend du matériel du foyer [MATÉRIEL]

| Sujet | Référence (à NE PAS recopier) | Kit |
|---|---|---|
| Téléviseur | LG OLED77C4, entrée HDMI 4, 4K, Dolby Vision TV-led, VS10 coupé | questionnaire + lecture de l'EDID (`/sys/class/amhdmitx/amhdmitx0`) : 4K oui/non ; DV / HDR10+ / HDR10 / SDR |
| Interface et liste blanche | 2160p 60 Hz ; 16 modes (2160p et 1080p × 23,976…60 Hz) | idem si 4K, sinon 1080p (8 modes) |
| Délai au changement de fréquence | 1,5 s | 2 s si une barre de son est dans la chaîne (silence d'environ 1 s de la Samsung au changement de format) |
| Couleur 4:2:2 12 bits (`resolution.ini`) | posé pour le LG | **non posé** : CoreELEC choisit selon l'EDID. Si la barre est entre la box et la TV, son entrée HDMI 2.0 impose du 4:2:2 ou 4:2:0 en 4K HDR |
| Son | box → TV → eARC → Samsung HW-Q930B ; 7.1 ; passthrough AC3, E-AC3, DTS, TrueHD, DTS-HD | cas principal **Samsung HW-Q990C** : 4 branchements possibles (voir LISEZMOI, « Brancher ») |
| CEC | la TV ne met pas la box en veille ; la box n'éteint ni ne rallume la TV ; changement de source = pause | identique par défaut ; question « la box suit-elle la TV en veille ? » |
| Télécommande | Flirc USB (clavier) ; touche rouge CEC = menu | questionnaire : CEC (défaut), télécommandes Ugoos AM6 / UR-01 / UR-02 (`remote.conf` officiels CoreELEC, licence CC0) ou Flirc (programmation manuelle) |
| Bouton Marche de la télécommande | neutralisé (pas de veille par erreur) | [TOUS] posé |
| Réseau | Wi-Fi 5 GHz + CPL de secours | question câble / Wi-Fi |

## 7. Touches et services de fond posés

- `userdata/keymaps/zz-bouton-marche-ignorer.xml` : bouton Marche sans effet.
- `userdata/keymaps/zz-episode-suivant.xml` : page suivante ou chaîne + en lecture = épisode suivant.
- `profiles/home/keymaps/zz-menu-actions.xml` (appui long OK, touche Menu, touche C = menu d'actions de « Mes demandes ») et `remote.xml` (touche rouge = menu contextuel).
- Services : `usb-bibliotheque`, `wifi-watch` (si Wi-Fi), `hdmi-garde` (option). Avec Kodi : `service.reperes.saut`, `service.seance.cinema`, `service.upnext`, `service.languagepreferencemanager`.

## 8. Adaptations à prévoir dans un lot ultérieur (code existant NON modifié)

1. **Identifiant interne « parent »**. Il est codé en dur dans les add-ons maison (`mes.demandes`, `mes.suggestions`, `demande.media`, `seance.cinema`, `spotlight-actions.py`) et dans l'application du serveur (`PROFILS=("parent","enfants")`). Cela fonctionne chez le foyer, puisque les deux côtés sont identiques, mais il faudrait le renommer « principal » des deux côtés en même temps.
2. Valeurs par défaut `10.0.0.10` dans les `settings.xml` des add-ons maison et dans `secours.py`. Elles sont sans effet, car le kit écrit les réglages du foyer, mais elles seraient à neutraliser.
3. **`plan/am6b/kit/profil-enfants/arbre/guisettings.xml` contient l'identifiant du serveur web de la box de référence, en clair**. Ce fichier n'est pas utilisé par ce kit. Il faut le retirer ou le masquer.
4. `plan/am6b/kit/wifi-watch/wifi-watch.sh` et `usb-bibliotheque.py` contiennent des adresses de la maison. Le kit les remplace ou retire les commentaires à la copie.
