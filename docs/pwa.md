# La page « Mes demandes » (PWA)

Une application web installable sur l'écran d'accueil du téléphone, utilisable aussi sur tablette et sur ordinateur, servie par le conteneur `demandes` (le conteneur `porte` tient les ports et envoie les fichiers : voir [telephone.md](telephone.md)). Code : [`config/demandes/app/`](../config/demandes/app/). Le serveur n'utilise que la bibliothèque standard de Python 3.13 ; la page est du HTML, du CSS et du JavaScript sans framework ni étape de construction.

| Fiche d'un titre de la médiathèque | Recherche | Choisir la version | Réglages › Apparence |
|---|---|---|---|
| ![Fiche : « Lire sur la TV » en doré, puis Sur ce téléphone](captures/pwa-fiche-mediatheque.jpg) | ![Recherche : année sous chaque titre, filtres Films, Séries, Chez toi](captures/pwa-recherche.jpg) | ![Liste des versions d'un film (données d'exemple)](captures/pwa-versions.jpg) | ![Réglages : apparence automatique, claire ou sombre](captures/pwa-reglages.jpg) |

Autres captures : [accueil](captures/pwa-accueil.jpg), [fiche d'un titre à demander](captures/pwa-fiche.jpg), [suivi d'une demande](captures/pwa-suivi.jpg), [mode clair](captures/pwa-clair.jpg), [ordinateur](captures/pwa-ordinateur.jpg), [télécommande](captures/pwa-telecommande.jpg).

Ces captures sont faites sur la vraie page, avec des **données de démonstration** injectées dans le navigateur d'essai : films libres de droits ou du domaine public, deux demandes « en cours » inventées, aucune note, aucun état « vu », aucun historique, profil principal affiché « Parent ». Les versions de « Choisir la version » sont inventées (groupe « ESSAI ») : la vraie liste interroge les indexeurs. Toutes les écritures étaient simulées ; la fiche d'un titre à demander reste donc sur « Vérification en cours », car la vérification de disponibilité est coupée pendant les essais.

## Ce que fait la page

- **Chercher et demander** : recherche tolérante aux fautes, avec l'année sous chaque titre, des filtres (Films, Séries, Chez toi, époque) et les recherches récentes ; fiche complète (bande-annonce, disponibilité, dates de sortie) avec **un seul bouton doré selon l'état du titre** : « Demander », « Me prévenir » (pas encore sorti : demandé tout seul à sa sortie), « Reprendre S1 É3 sur la TV » ou « Lire sur la TV ». Une série se demande en entier d'un geste (« Demander la série »), ou saison par saison. La demande part vers Radarr ou Sonarr avec le profil qui correspond au type de titre ; les choix rares (Garder sur le disque, Choisir la version, provenance) sont rangés sous « Plus d'options ».
- **Suivre** : demandes en cours avec leur étape, comme un colis (« Demandé › Recherche d'une version › Version choisie › Récupération › Prêt à regarder »), la raison quand elles n'avancent pas (« À venir », « Pas encore trouvé », « Version de repli » : voir [qualite-et-langues.md](qualite-et-langues.md)) et « Et ensuite ? » (ce qui sera retenté, et quand) ; arrivées récentes, calendrier, « Ma liste ».
- **Choisir comment regarder** : « Lire sur la TV », « Regarder en streaming » (version déjà en cache chez le débrideur), « Sur ce téléphone » (voir [telephone.md](telephone.md)), « Garder sur le disque » (copie locale vérifiée).
- **Choisir la version** : toutes les versions connues d'un film, d'un épisode ou d'une saison (voir plus bas).
- **Vu / non vu et notes** : modifiables depuis la page, envoyés ensuite à Kodi (voir plus bas).
- **Télécommande** : pavé directionnel, lecture, volume, pistes audio et sous-titres, saisie de texte, phrase libre (« lance tel film en VO ») traduite en actions prises dans une liste fermée côté serveur, et en haut l'état du téléviseur avec un bouton Allumer / Éteindre (voir [box-kodi.md](box-kodi.md)).
- **Garder ou supprimer** : « Garder sur le disque » fait une copie locale ; « Protéger du ménage » empêche qu'un titre vu soit proposé à la suppression. La suppression ne touche que les titres servis par le débrideur, jamais un fichier local ; elle est toujours confirmée, et « Gardés / supprimés récemment » permet de remettre un titre.
- **Découvrir** : « Pour toi » (page entière, rangées par raison, « Pas intéressé » pour écarter une suggestion), collections intelligentes, séance de la semaine, Plus › « Bilan ».
- **Aide** : une seule aide, « Comment faire… » (le (?) en haut, ou Plus › Aide) : chaque question donne la marche à suivre et un bouton qui y mène.
- **Assistant** : une question en langage naturel, par exemple « un thriller court en 4K que je n'ai pas vu ».
- **Profils du foyer** : un profil par personne (prénoms choisis à l'installation, jusqu'à 8), plus un profil Enfants. Chacun a sa liste, ses notes, ses suggestions, ses séries en cours et son bilan du matin ; la médiathèque reste commune ; pas de mot de passe. Une série regardée avant les profils peut être rattachée à quelqu'un (`scripts/profils-reattribuer.py`). Le profil Enfants est filtré côté serveur (genres familiaux et animation ; ni suppression, ni annulation, ni choix de version, ni état vu).

## Présentation

La page a été redessinée le 22/12/2026, puis simplifiée le 23/12/2026 (un bouton principal par fiche, « Plus d'options », mots de tous les jours : plus de noms de logiciels ni de « en cache » sur les fiches). Les principes retenus :

1. **L'image d'abord** : grandes images, texte posé dessus, affiches sans boutons.
2. **Une seule action en couleur par écran** (laiton) : l'action principale, l'onglet actif, la progression et le focus clavier. Rien d'autre n'est coloré.
3. **Pas de cadres** : on sépare par trois niveaux de surface et par l'espace.
4. **Les explications derrière un (i)**, les choix rares dans une feuille (bas d'écran sur téléphone, fenêtre au centre sur ordinateur) ou un repli.
5. **Au plus deux repères par affiche** : un état utile en haut, la qualité en bas (« 4K DV »).
6. **Rien n'est retiré** : chaque fonction reste à un ou deux touchers, avec le même mot partout (« Demander » = ajouter à la médiathèque, « Télécharger » = sur ce téléphone, « Garder sur le disque » = copie locale…).

Usages repris d'iOS (pas son apparence) : barre d'onglets en bas, grand titre qui se réduit au défilement, feuilles qu'on ferme en glissant, listes groupées façon Réglages, action destructive en rouge et en dernier. Le bouton retour du téléphone ferme la fiche ou la feuille au lieu de quitter la page. La loupe cherche aussi les fonctions (taper « notes », « télécharger », « clair »…).

Contrôles automatiques faits sur les maquettes et sur la page (Chromium et WebKit, 360, 390 et 1366 px) : aucun texte sous un contraste de 4,5:1, aucune zone d'appui sous 44 px, aucun défilement horizontal. Le rendu dans Safari sur un vrai iPhone (feuilles avec le clavier ouvert, flou d'arrière-plan) n'a été vérifié que dans le moteur WebKit de Linux.

### Mode clair et mode sombre

Plus › **Réglages** › Apparence : **Sombre** (par défaut), **Clair** ou **Automatique** (suit l'appareil). Le choix est gardé sur l'appareil (`localStorage`) et appliqué par un court script en tête de page, avant le premier affichage. En clair, l'accent laiton est assombri pour le texte et les icônes, et gardé tel quel pour le fond des boutons, afin que les contrastes restent au-dessus de 4,5:1. Les boutons posés sur une image et la vidéo en plein écran restent sombres. Sur iPhone, la couleur de la barre d'état ne change qu'au lancement suivant de l'application installée (limite d'iOS).

### Téléphone, tablette, ordinateur

La même page s'adapte à la largeur :

| Largeur | Mise en page |
|---|---|
| moins de 700 px (téléphone) | barre d'onglets en bas |
| 700 à 899 px (tablette en portrait) | barre en bas gardée, grilles plus larges |
| 900 px et plus (tablette en paysage, ordinateur) | onglets en haut, contenu limité à 1600 px, feuilles en fenêtres centrées, télécommande en panneau à droite |
| 1100 px et plus | fiche en deux colonnes (titre et résumé à gauche, saisons et façons de regarder à droite) |

Sur ordinateur, l'installation se fait par l'icône « Installer » de Chrome ou Edge ; le manifeste suffit.

### Raccourcis clavier (ordinateur)

| Touche | Effet |
|---|---|
| `/` ou `Ctrl+K` (`Cmd+K` sur Mac) | rechercher |
| `Échap` | fermer la fiche, la feuille ou la recherche |
| `←` `→` | passer d'une affiche à l'autre dans une rangée |
| `Entrée` | ouvrir |
| clic droit sur une affiche | fiche et menu du titre (vu, note…) |
| `?` | liste des raccourcis |

Le focus clavier est visible (contour laiton) au clavier seulement ; les rangées défilent aussi à la molette ou au pavé tactile.

## Choisir la version

Par défaut, les règles de langue et la recherche automatique de meilleure qualité décident. « Choisir la version » laisse choisir à la main ([`versions.py`](../config/demandes/app/versions.py), [`versions_lib.py`](../config/demandes/app/versions_lib.py), [`versions.js`](../config/demandes/app/versions.js)).

- **Où** : film de la médiathèque : fiche › « Version et pistes » › Choisir la version ; film pas encore demandé : fiche › « Plus d'options » ; série : sous la liste des épisodes (versions « saison complète ») ou dans le menu « … » d'un épisode. Sur la télé, depuis le menu contextuel de l'add-on « Mes demandes » (pas encore vu à l'écran).
- **La liste** : une ligne par version (celle de la médiathèque et celles que renvoient les indexeurs) avec titre court (« 4K Remux · Dolby Vision · TrueHD Atmos »), taille, langues, débit moyen, groupe, et une pastille : **Prête** (déjà en cache chez le débrideur, se lit tout de suite), **Pas prête**, **À vérifier** (indexeur qui ne donne pas l'empreinte), **Chez toi / Sur le disque** (la version actuelle). Marques : Actuelle, Recommandée, « Hors de tes règles de langue », « Pas lisible par la box », « Lecture délicate ». Tri (Recommandée, Plus grosse, Meilleure qualité) et filtres (4K, Dolby Vision, Avec VF).
- **Coût** : la première ouverture lance une recherche (5 à 10 s en général) ; le résultat reste en mémoire 15 minutes ; « Chercher de nouveau » au plus toutes les 5 minutes, dans le budget de requêtes des indexeurs.
- **Actions sur une version prête** : regarder tout de suite sur la TV ou sur le téléphone, ou « Prendre pour ma médiathèque ». L'ancienne version reste en place jusqu'à l'arrivée et la vérification de la nouvelle (taille, définition, langue attendue), puis part à la corbeille de Radarr ou Sonarr. Remplacer un fichier local demande une seconde confirmation. Le traitement est fait sur l'hôte par [`scripts/versions-prendre.py`](../scripts/versions-prendre.py) (unités `media-versions.path` et `media-versions.timer`).
- **Version pas prête** : rien n'est téléchargé hors du débrideur ; « Me prévenir si elle devient prête » revérifie toutes les 6 h pendant 14 jours.
- **Garder mon choix** : case en bas de la liste. La recherche automatique de meilleure qualité, le repli des demandes introuvables et les remplacements de langue ne touchent plus ce titre, cet épisode ou cette saison (lu par [`scripts/qualite/choix_manuel.py`](../scripts/qualite/choix_manuel.py)).

Vérifié sur la page (Chromium et WebKit, écritures simulées) et par [`scripts/tests/versions/`](../scripts/tests/versions/). Non vérifié : l'entrée « Choisir la version » de l'add-on Kodi à l'écran (posée le 22/12/2026, télé éteinte).

## Vu / non vu et notes

- **Noter** : « Je n'aime pas », « Moyen », « J'aime », « J'adore » depuis la ligne sous le titre d'une fiche, depuis « À noter » ou depuis Plus › Mes notes (toutes les notes, filtres, recherche, tri). Chaque changement affiche « Annuler » pendant quelques secondes. Les notes sont recopiées dans le champ `userrating` de Kodi par [`scripts/notes-synchro.py`](../scripts/notes-synchro.py) (toutes les 15 minutes).
- **Marquer vu / non vu** : un épisode (rond devant son numéro), jusqu'à un épisode, une saison, une série, un film ; « Reprendre du début » ; « Retirer de Reprendre ». Les actions de série et de saison demandent une confirmation.
- **Comment ça arrive sur Kodi** : la page lit l'état dans la bibliothèque de Kodi (lecture seule) et **met l'action en file** ([`vus.py`](../config/demandes/app/vus.py)). Sur l'hôte, [`scripts/vus-appliquer.py`](../scripts/vus-appliquer.py) (unités `media-vus.path` et `media-vus.timer`) l'applique quand la box est libre : aucune lecture en cours, pause comprise, télécommande inutilisée depuis 30 s, verrou de la box libre. Seuls le compteur de lecture, la date de dernière lecture et le point de reprise sont écrits, puis relus. En attendant, l'épisode porte un sablier. « Annuler » après l'envoi (jusqu'à une heure) remet l'état d'avant.
- Marquer vu ne supprime rien : un titre vu peut seulement être **proposé** dans Bilan › « Vu, à supprimer ? » après 30 jours, et ne part jamais sans confirmation.

Vérifié avec un faux Kodi ([`scripts/tests/vus-tests.py`](../scripts/tests/vus-tests.py)) et dans la page avec des écritures simulées.

## Comment l'assistant reste fiable

Le modèle de langage (local, servi par Ollama sur la machine hôte) ne connaît pas le catalogue et n'a aucun outil ([`assistant.py`](../config/demandes/app/assistant.py)) :

1. il traduit la question en une requête structurée, contrainte par un schéma JSON puis revalidée ;
2. du code interroge les vraies données (collections, Sonarr, goûts) et applique le filtre du profil Enfants ;
3. le modèle choisit 3 à 5 titres parmi ces seuls résultats et écrit une raison courte ; un titre absent des résultats est rejeté.

Les actions proposées (lire, mettre en pause) ne partent qu'après un appui sur un bouton. Si le relais est arrêté ou si le GPU est occupé, la page revient à une recherche par règles.

## Modules du serveur

| Module | Rôle |
|---|---|
| [`serveur.py`](../config/demandes/app/serveur.py) | point d'entrée, authentification, webhooks de Radarr et Sonarr, notifications, API à jeton pour la box |
| [`portail.py`](../config/demandes/app/portail.py) | vues de la page (demandes enrichies, vitrine, fiche, calendrier) |
| [`dispo.py`](../config/demandes/app/dispo.py) | disponibilité d'un titre (médiathèque, en cours, en cache chez le débrideur, au cinéma, pas encore sorti) |
| [`options.py`](../config/demandes/app/options.py) | choix « Regarder maintenant » ou « Télécharger », qualité, taille, provenance |
| [`versions.py`](../config/demandes/app/versions.py), [`versions_lib.py`](../config/demandes/app/versions_lib.py) | « Choisir la version » : liste, analyse du nom, compatibilité avec la box, dépôt des choix |
| [`sorties.py`](../config/demandes/app/sorties.py) | dates de sortie détaillées et « bonne version attendue » |
| [`gouts.py`](../config/demandes/app/gouts.py) | goûts et suggestions « Pour toi » |
| [`notes.py`](../config/demandes/app/notes.py), [`vus.py`](../config/demandes/app/vus.py) | notes, statut gardé ou supprimé ; état vu et file des actions vu / non vu |
| [`collec.py`](../config/demandes/app/collec.py), [`retro.py`](../config/demandes/app/retro.py), [`biblio.py`](../config/demandes/app/biblio.py) | collections, rétrospective, statistiques et santé (lecture seule) |
| [`tv.py`](../config/demandes/app/tv.py), [`telecommande.py`](../config/demandes/app/telecommande.py) | lire sur la télé, télécommande, commandes en langage naturel |
| [`tvlg.py`](../config/demandes/app/tvlg.py) | état du téléviseur et dépôt des demandes Allumer / Éteindre (exécutées sur l'hôte) |
| [`mobile.py`](../config/demandes/app/mobile.py), [`vlc.py`](../config/demandes/app/vlc.py) | bloc « Sur ce téléphone », contrôle avant lecture, journal des essais |
| [`garder_disque.py`](../config/demandes/app/garder_disque.py) | dépôt des tickets « Garder sur le disque » et lecture de leur état |
| [`reperes.py`](../config/demandes/app/reperes.py) | repères « Passer l'intro » et « Épisode suivant » pour la box |
| [`seance.py`](../config/demandes/app/seance.py) | séance de la semaine |
| [`techinfo.py`](../config/demandes/app/techinfo.py) | fiche qualité d'un fichier pour le panneau « Infos techniques » de la box |
| [`assistant.py`](../config/demandes/app/assistant.py) | assistant en langage naturel |
| [`tls.py`](../config/demandes/app/tls.py) | HTTPS (micro, reconnaissance vocale et service worker exigent un contexte sécurisé) |

Côté page, [`design.js`](../config/demandes/app/design.js) porte la présentation (une section par lot, thèmes, mise en page adaptative, raccourcis) ; retirer sa balise de `page.html` rend l'ancienne présentation.

## Accès et sécurité

- Ports 8480 (HTTP) et 8484 (HTTPS), publiés par le conteneur `porte` sur l'adresse locale du serveur et `127.0.0.1` seulement.
- Pas d'identifiant depuis le réseau local (choix de l'installation d'origine) ; le code prévoit un identifiant obligatoire et un limiteur d'essais depuis ailleurs. **Limite constatée** : une connexion qui arrive par un relais tournant sur la machine elle-même (dans l'installation d'origine, le relais du réseau privé virtuel utilisé hors de la maison) passe par la passerelle Docker et est classée « maison » : elle n'a pas d'identifiant à donner. L'adresse du client vue par la page vient d'un en-tête signé par la porte. L'en-tête `Host` est vérifié contre une liste blanche (protection contre le DNS rebinding) et les requêtes d'écriture contre le CSRF.
- Les liens des notifications (« Protéger du ménage », « Supprimer ») portent un jeton HMAC à usage unique, valable 7 jours.
- Le certificat HTTPS vient d'une autorité locale à installer sur le téléphone (voir [`secrets.exemple/tls/`](../secrets.exemple/tls/LISEZMOI.md)).

## Tests

[`scripts/tests/pwa-routes-tests.py`](../scripts/tests/pwa-routes-tests.py) (toutes les routes de la page), [`scripts/tests/notes-tests.py`](../scripts/tests/notes-tests.py), [`scripts/tests/vus-tests.py`](../scripts/tests/vus-tests.py), [`scripts/tests/telecommande-tests.py`](../scripts/tests/telecommande-tests.py) (avec un faux Kodi), [`scripts/tests/tvlg-pwa-tests.py`](../scripts/tests/tvlg-pwa-tests.py), [`scripts/tests/assistant-notes-tests.py`](../scripts/tests/assistant-notes-tests.py) et [`scripts/assistant-tests.py`](../scripts/assistant-tests.py). Les parcours et les captures passent par Playwright, service worker bloqué et écritures simulées, à travers les garde-fous communs de [`scripts/pwa_essai_commun.py`](../scripts/pwa_essai_commun.py) (aucune vérification d'indexeur, aucune requête vers la box ni le téléviseur). Les captures de ce dépôt y ajoutent des données de démonstration (voir plus haut) ; le script qui les fait n'est pas publié, car il lit les données de l'installation d'origine pour les remplacer.
