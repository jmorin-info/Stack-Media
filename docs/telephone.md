# Regarder sur le téléphone

Depuis la page « Mes demandes » (voir [pwa.md](pwa.md)), un titre de la médiathèque peut se regarder sur le téléphone, sans passer par la télé. La règle de l'installation d'origine : **l'original d'abord**, dans sa pleine qualité. Une version allégée existe, mais seulement à la demande.

| Bloc « Sur ce téléphone » | Télécommande |
|---|---|
| ![Regarder, Télécharger dans VLC, Autres façons de regarder](captures/pwa-sur-ce-telephone.jpg) | ![Télécommande avec l'état de la TV](captures/pwa-telecommande.jpg) |

Captures faites avec des données de démonstration (court métrage libre de droits) ; aucun fichier n'a été envoyé pendant la prise de vue.

## Les façons de regarder

| Bouton | Ce qui se passe | Quand l'utiliser |
|---|---|---|
| **Regarder** | l'original : le téléphone reçoit un lien vers le fichier (4K, HDR, pistes sans perte, tous les sous-titres) et l'ouvre dans VLC, ou dans Safari si Safari sait le lire tel quel | le cas général ; c'est le premier bouton proposé |
| **Télécharger dans VLC** / **Télécharger** | le fichier original est enregistré sur le téléphone (dans VLC pour un MKV ou un AVI, dans Fichiers pour un MP4) | pour regarder hors connexion |
| **Regarder ici** (sous « Autres façons de regarder », avec Infuse) | lecture dans le navigateur (HLS) | un MP4 en H.264 ou HEVC est lu tel quel ; les autres fichiers sont convertis à la volée (image d'origine, son ramené en stéréo, couche Dolby Vision retirée), et la page le dit |
| **Version allégée** (MP4 1080p) | conversion faite à la demande, sur le processeur, une à la fois | seulement sous « Autres façons de regarder » ; jamais présélectionnée, jamais préparée sans un appui |
| **Regarder en streaming** | lien direct vers une version déjà en cache chez le débrideur, sans rien garder | titre absent de la médiathèque |

Pour une saison : fiche de la série › « Plus d'options » › « Saison sur ce téléphone » donne la liste des épisodes originaux, un appui par épisode. Sur ordinateur et tablette en paysage, le bloc s'appelle « Sur cet appareil ».

## Contrôle avant lecture et « pourquoi ça n'a pas marché »

Avant d'ouvrir VLC, la page fait un contrôle rapide ([`config/demandes/app/vlc.py`](../config/demandes/app/vlc.py)) :

- le fichier existe et son extension est acceptée ;
- son débit moyen est comparé au débit mesuré de la connexion du téléphone. Pour un remux 4K (50 à 70 Mb/s), la page l'indique (« fichier lourd, Wi-Fi rapide conseillé, ou télécharge-le pour le regarder hors connexion ») sans proposer d'elle-même une version allégée ;
- un lien neuf est fabriqué à chaque appui (valable 48 h). Quand la page est ouverte en HTTPS avec l'autorité de certification de la maison, VLC reçoit l'adresse HTTP du réseau local, parce qu'une application tierce ne connaît pas forcément cette autorité.

En bas du bloc, « VLC ou le téléchargement n'a pas marché ? Pourquoi » affiche les derniers essais avec leur heure et la cause relevée côté serveur : lien expiré, connexion coupée, fichier jamais demandé (VLC n'est pas installé, ou l'ouverture a été bloquée), extension refusée. Le serveur ne voit pas ce qui se passe dans l'application elle-même ; la page le dit quand c'est le cas.

## Un service de fichiers séparé : `porte`

Jusqu'au 22/12/2026, les fichiers lus par VLC, les téléchargements et « Regarder ici » passaient par le même processus que la page. Chaque redémarrage de la page (une mise à jour, par exemple) coupait toutes les lectures en cours.

Le conteneur `porte` ([`config/porte/app/porte.py`](../config/porte/app/porte.py), bibliothèque standard de Python) tient maintenant les ports 8480 et 8484 à la place de `demandes` :

1. il relaie chaque requête vers `demandes` sans rien décider lui-même ; l'adresse réelle du client est transmise dans un en-tête signé (HMAC), que `demandes` ne croit que si la signature est bonne ;
2. pour un fichier, `demandes` fait tous ses contrôles (accès, profil, jeton, liste blanche) puis répond « sers ce fichier » (chemin et nom signés, valables 2 minutes) ; c'est la porte qui envoie les octets, après avoir revérifié la liste blanche (racines autorisées, extension, lien résolu, lecture seule) ;
3. si `demandes` redémarre, la porte attend son retour (jusqu'à 45 s) au lieu de renvoyer une erreur.

La porte a un système de fichiers en lecture seule, aucun état et aucune capacité. Sa clé (`secrets/porte.env`, variable `PORTE_SECRET`) est dérivée de `DEMANDES_SECRET` (voir [`secrets.exemple/`](../secrets.exemple/LISEZMOI.md)). Elle ne change pas quand la page change : elle n'a à redémarrer que pour une modification de `porte.py`, et ce redémarrage-là coupe les lectures.

Mesures faites le 23/12/2026 dans l'installation d'origine :

- lien VLC sur un film 4K de 65 Go : page redémarrée après 332 Mo, transfert poursuivi jusqu'à 2 000 Mo, empreinte SHA-256 identique au fichier ;
- « Regarder ici » sur le même créneau : 54 segments, aucune erreur ;
- coupure réseau à 40 Mo puis reprise avec le même lien et un en-tête `Range` : octets identiques ;
- redémarrage de la page : 0,3 à 0,5 s (10 s avant, quand Python en PID 1 ignorait l'arrêt demandé par Docker).

## Limites connues

- Non vérifié côté application : le comportement réel de VLC et d'Infuse sur iOS (ouverture du lien depuis l'icône de l'écran d'accueil, reprise après coupure, lecture d'un remux 4K Dolby Vision profil 7 avec TrueHD). Les essais ont été faits en imitant leurs requêtes (`Range`, `HEAD`, connexions parallèles), pas sur un iPhone.
- « Regarder ici » : l'avance rapide lointaine attend que la conversion soit arrivée jusque-là (3 à 33 s mesurées, davantage pour un remux 4K) ; le son est en stéréo ; les sous-titres en image (PGS) ne sont pas convertis ; un seul flux à la fois. Les vidéos entrelacées, le XviD, le DivX et certains HEVC de plateformes ne passent pas dans Safari : la page propose alors VLC.
- VLC pour iOS ne charge pas un sous-titre `.srt` posé à côté du fichier : il faut choisir une piste intégrée dans le lecteur.
- Hors de la maison, la page n'est joignable que par un accès distant déjà en place (dans l'installation d'origine, un réseau privé virtuel) ; rien n'est exposé sur Internet. Par ce chemin, la page s'ouvre sans identifiant (voir [pwa.md](pwa.md#accès-et-sécurité)) : n'y mettre que des appareils de confiance.

## Tests

[`scripts/tests/pwa-flux-tests.py`](../scripts/tests/pwa-flux-tests.py) (porte, signatures, reprise, arrêt ciblé de « Regarder ici ») et [`scripts/tests/pwa-vlc-tests.py`](../scripts/tests/pwa-vlc-tests.py) (contrôle avant lecture, liens, causes d'échec) tournent hors ligne, avec les autres tests de la nuit (voir [sauvegarde-et-restauration.md](sauvegarde-et-restauration.md)).
