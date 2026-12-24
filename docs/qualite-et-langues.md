# Qualité et langues

Deux préférences guident toute la chaîne : **la meilleure image et le meilleur son que la box sait lire**, et **la langue qui convient au type de titre**. Elles sont posées à trois endroits : les profils de Radarr et Sonarr (Recyclarr), le choix fait par les services maison (`demandes`, `stream`), et des contrôles de nuit qui rattrapent ce qui a échappé aux deux premiers.

## Règles de langue

| Type de titre | Ce qui est cherché |
|---|---|
| Prise de vues réelles étrangère | version originale + sous-titres français ; à défaut sous-titres anglais ; à défaut version française |
| Film ou série français | version française |
| Animé japonais | piste japonaise + sous-titres français |
| Dessin animé occidental | MULTi (piste française et piste originale) |

Le type est déduit de la langue d'origine et des genres que donnent Radarr et Sonarr (TMDb). Le profil de qualité correspondant est attribué au moment de la demande par `demandes`.

- [`scripts/qualite/controle-langues.py`](../scripts/qualite/controle-langues.py) vérifie toute la bibliothèque chaque semaine (lecture seule) et classe les écarts : version originale manquante, animé sans japonais, animation sans VF, film français sans VF, sous-titres français manquants. Avec `--file`, il place les films fautifs dans la file de remplacement.
- [`scripts/bazarr-profil-audio.py`](../scripts/bazarr-profil-audio.py) choisit le profil de sous-titres de Bazarr selon la langue **audio réelle** : s'il y a une autre langue que le français, sous-titres français complets, sous-titres forcés français, puis anglais ; si l'audio est uniquement français, seulement les sous-titres forcés.
- [`scripts/bazarr-prioritaires.py`](../scripts/bazarr-prioritaires.py) passe d'abord les séries en cours de visionnage ; [`scripts/bazarr-synchro-lot.py`](../scripts/bazarr-synchro-lot.py) resynchronise par lots, la nuit, les sous-titres signalés comme décalés.

## Profils de qualité

Définis dans [`config/recyclarr/recyclarr.yml`](../config/recyclarr/recyclarr.yml), à partir des guides TRaSH (variantes françaises).

| Radarr | Contenu |
|---|---|
| 2160p Remux VO | Remux 2160p, puis Bluray ou WEB 2160p |
| 1080p Bluray/WEB VO | repli pour un lien réseau faible vers la box |
| 2160p Bluray/WEB VO | 4K plus léger, sans remux |
| Animation MULTi | même qualité que le premier, MULTi fortement préféré, VF seule pénalisée |
| Anime VO | japonais + sous-titres français, MULTi contenant le japonais accepté |

| Sonarr | Contenu |
|---|---|
| WEB-DL 2160p VO, WEB-DL 1080p VO | séries en prise de vues réelles |
| Anime VO (MULTi/VOSTFR) | animés |
| Animation MULTi | dessins animés |

Les profils 4K continuent de chercher une meilleure version tant qu'elle existe (seuil d'arrêt fixé au-dessus du score maximal).

### Dolby Vision

La box d'origine (Ugoos AM6B+ sous CoreELEC) lit le Dolby Vision profil 7 avec sa couche d'amélioration complète. Les profils 4K classent donc :

FEL (profil 7, couche complète) > MEL (profil 7, couche minimale) > profil 7 non précisé > profil 8 > Dolby Vision sans profil > profil 5 > HDR10.

Les formats personnalisés correspondants ne sont pas dans les guides TRaSH : ils sont dans [`config/recyclarr/custom-formats/`](../config/recyclarr/custom-formats/) et déclarés comme source locale dans [`config/recyclarr/settings.yml`](../config/recyclarr/settings.yml). Comme le nom d'une version ne dit pas toujours la vérité, [`scripts/qualite/qualite-dv-file.py`](../scripts/qualite/qualite-dv-file.py) lit le profil réel du fichier après import et pose une étiquette `dv-*` dans Radarr.

### Son

Pistes sans perte préférées : TrueHD (Atmos), DTS:X, DTS-HD MA. [`scripts/qualite/file-remux.py`](../scripts/qualite/file-remux.py) tient une file de films à remplacer par un remux avec piste sans perte, ou parce que le contrôle d'intégrité a trouvé un défaut (piste manquante, durée incohérente). Il garde la même coupe du film (pas de version longue à la place d'une version cinéma).

## Remplacer sans casser

- Tous les remplacements passent par le même mécanisme ([`scripts/qualite/ameliorer.py`](../scripts/qualite/ameliorer.py)) : mêmes règles de langue, version déjà en cache chez le débrideur, ancien fichier dans la corbeille de Radarr.
- Plafond de remplacements par semaine glissante, partagé entre l'audit hebdomadaire et les files.
- Budget de requêtes par indexeur : la limite horaire de Prowlarr est partagée entre les tâches de fond et une réserve pour les demandes faites à la main ([`scripts/qualite/qualite_lib.py`](../scripts/qualite/qualite_lib.py)).
- Un remplacement se défait avec `qualite-audit.py --retour`.

## Depuis la télé ou la page

Sur une fiche Kodi (menu contextuel) ou dans la page « Mes demandes », « Chercher une meilleure qualité » dépose un ticket ; `media-ameliorer.path` le traite aussitôt et une notification dit ce qui a été trouvé. Pendant la lecture, l'add-on [`script.infos.techniques`](../box/kit/script.infos.techniques/) affiche ce que le fichier contient vraiment (profil Dolby Vision, pistes, sous-titres, sortie HDMI).

« Choisir la version » (voir [pwa.md](pwa.md#choisir-la-version)) permet aussi de prendre une version précise à la main. La case « Garder mon choix » protège ensuite ce titre, cet épisode ou cette saison de tous les remplacements automatiques décrits ici ([`scripts/qualite/choix_manuel.py`](../scripts/qualite/choix_manuel.py)).

## Demandes introuvables : repli progressif

Radarr et Sonarr ne cherchent une version qu'à l'ajout, puis n'écoutent que les nouvelles publications. Une version ancienne entrée en cache plus tard chez le débrideur n'était donc jamais reprise, et une demande pouvait rester « pas trouvée » parce que la seule version en cache était un peu moins bien notée que le profil ne l'exige. Deux scripts, un pour les films et un pour les épisodes, refont la recherche et assouplissent les critères par paliers :

| Palier | Quand | Ce qui peut être pris (toujours une version déjà en cache, empreinte vérifiée) |
|---|---|---|
| 0 | 6 h après la demande (ou la diffusion) | la meilleure version acceptée par le profil : la recherche est simplement refaite |
| 1 | après 24 h | aussi une version écartée seulement pour sa taille, un groupe noté de faible qualité, un encodage x265 en HD, une qualité hors du profil (WEB 720p, HDTV) ou l'absence de sources ; **les règles de langue restent strictes** |
| 2 | après 72 h | le cran suivant des règles de langue (VF seule pour un titre étranger, VO seule pour un dessin animé) ; un film ou une série français garde la VF, un animé garde le japonais |

- **Jamais** : enregistrement en salle, SD (sauf série d'avant 2008 au palier 2), disque Blu-ray brut, version agrandie (upscale), version absente du cache ; pour les séries, pas d'AV1 non plus.
- **Une version de repli reste suivie** : la recherche est refaite régulièrement et seule une version acceptée par le profil (une vraie amélioration) la remplace. La page « Mes demandes » affiche « Version de repli : une meilleure est recherchée ».
- **Séries** : recherche par saison dès que deux épisodes d'une même saison manquent ; un pack qui couvrirait un épisode déjà présent est refusé (aucun fichier existant n'est remplacé) ; pour l'épisode du jour d'une série en cours, rien avant 24 h, le temps que la bonne version sorte.
- **Modération** : une recherche par titre toutes les 12 h au plus, quelques recherches par passage, budget horaire des indexeurs partagé, verrou commun avec les autres traitements de qualité, arrêt si un indexeur privé est suspendu. Une notification à chaque repli.
- Scripts : [`scripts/qualite/repli-demandes.py`](../scripts/qualite/repli-demandes.py) (films, `media-repli-demandes`, toutes les 2 h) et [`scripts/qualite/repli-series.py`](../scripts/qualite/repli-series.py) (épisodes, `media-repli-series`, toutes les 2 h, décalé). Modes `--etat`, `--simuler`, `--appliquer`, `--retour` (arrête la minuterie, ne supprime aucun fichier). La liste noire « hors cache » ([`scripts/hors-cache.py`](../scripts/hors-cache.py)) revérifie le cache toutes les 12 h et rend tout de suite une version entrée en cache.
- Vérifié dans l'installation d'origine (22/12/2026) : un film repris au palier 1 (version MULTi en cache, pistes et fin du fichier contrôlées) et six épisodes d'une série repris au palier 1 (VO avec sous-titres français). Pas encore vérifié en réel : le palier 2, la prise d'un pack de saison de repli (testée hors ligne seulement) et le remplacement d'une version de repli par la suite. Tests hors ligne : [`scripts/tests/repli-series-test.py`](../scripts/tests/repli-series-test.py).

Les bornes de taille minimale des guides TRaSH étaient trop hautes pour certains encodages 1080p et 2160p corrects ; elles ont été abaissées dans [`config/recyclarr/recyclarr.yml`](../config/recyclarr/recyclarr.yml) (bloc `quality_definition`).

## Audit des langues par écoute

Les étiquettes de langue des pistes audio sont souvent absentes ou fausses, surtout sur les fichiers anciens. Le contrôle hebdomadaire laissait donc beaucoup de titres en « langue inconnue ». Un audit complet a été fait le 22 et le 23/12/2026 :

- **Méthode** : pour chaque piste sans étiquette fiable, quelques extraits de 25 à 30 s sont pris là où les sous-titres montrent qu'on parle (un par quart du film, hors génériques), extraits dans un conteneur sans réseau, médias en lecture seule, à très basse priorité ; puis la langue est reconnue par un service de transcription **local** (faster-whisper), rien ne sort de la machine. Une saison est jugée sur plusieurs épisodes répartis.
- **Résultat** : la plupart des titres de langue inconnue étaient en VF seule ; l'écoute a aussi trouvé des étiquettes inversées et deux fichiers inversés entre deux fiches (signalés, non déplacés). Les titres pour enfants ne sont remplacés que par des versions qui gardent la VF.
- Les outils de cet audit étaient ponctuels et liés aux disques de l'installation d'origine : ils ne sont pas dans cette copie. Ce qui reste, c'est son produit (le plan de remplacement) et le script de nuit ci-dessous, qui refait la même vérification avant et après chaque prise.

## Remplacements de langue, la nuit

[`scripts/qualite/remplacements-langue.py`](../scripts/qualite/remplacements-langue.py) (minuterie `media-remplacements-langue`, chaque nuit à 00:20) remplace, au plus **10 films et 1 ou 2 saisons par nuit**, des versions en VF seule par une version VF + VO en cache chez le débrideur. L'ordre de sécurité pour chaque titre :

1. **avant toute prise** : la version retenue doit être au moins aussi bonne (définition, source, image) ; une version qui perd un cran n'est jamais prise automatiquement. Elle est lue chez le débrideur et sondée par ffprobe : les pistes audio réelles doivent contenir les langues voulues (une piste sans étiquette est écoutée) ; la durée doit coller à l'ancien fichier ou à la durée officielle de l'épisode ;
2. **prise puis import** : l'ancienne version n'est retirée qu'à l'import de la nouvelle, par Radarr ou Sonarr, dans leur corbeille (60 jours) ;
3. **après import** : lien valide, nouveau sondage, ancien fichier bien présent dans la corbeille ; en cas d'échec, **retour automatique** (nouvelle version à la corbeille, ancienne remise) ;
4. deux échecs de vérification de suite arrêtent le traitement jusqu'à une reprise à la main (`--reprendre`).

Fenêtre de nuit fixe (nouvelles prises jusqu'à 02:40, fin au plus tard à 03:00, pour ne pas croiser la sauvegarde ni les tests), budget d'indexeurs plus bas que celui des tâches de fond, aucune écriture vers la box : l'état vu et le point de reprise sont reportés sur la nouvelle fiche par la file de mise à jour de Kodi. Chaque remplacement est noté avec sa commande de retour ; `--retour film:ID`, `serie:ID:S` ou `nuit:AAAAMMJJ` défait un titre ou une nuit entière.

État au 23/12/2026 : en service depuis la nuit du 22 au 23/12. Le retour automatique a servi une fois (une saison dont l'ancien fichier était en fait une autre série : la vérification de durée a été corrigée depuis pour comparer aussi à la durée officielle). Pas encore de bilan sur plusieurs nuits. Tests hors ligne : [`scripts/tests/remplacements-langue-test.py`](../scripts/tests/remplacements-langue-test.py). Installation : [`scripts/remplacements-langue-installer.sh`](../scripts/remplacements-langue-installer.sh) `--simuler`, `--appliquer`, `--retour`.

Le plan des titres à remplacer (`config/qualite/remplacements-langue/plan.json`) vient de l'audit ci-dessus et n'est pas publié : sur une autre installation, `remplacements-langue.py --preparer` attend un relevé équivalent.

## Sous-titres : moins de faux manques

Bazarr comptait comme « manquants » des sous-titres inutiles (sous-titres forcés français pour une VO déjà sous-titrée, sous-titres français pour un animé doublé en français ou des sous-titres incrustés dans l'image). [`scripts/bazarr-profil-audio.py`](../scripts/bazarr-profil-audio.py) gère maintenant cinq profils, dont « Animé VO : français, sinon anglais (sans forcés) » et « Rien à chercher » (sous-titres incrustés, animés en VF). Effet mesuré dans l'installation d'origine : le nombre d'épisodes signalés comme incomplets a été divisé par deux environ ; les vrais manques restent cherchés.
