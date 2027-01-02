# Journal des versions

Chaque publication porte une étiquette signée `kit-vAAAA.MM.JJ` : c'est elle que suit `installation/serveur/mettre-a-jour.sh`. Les numéros comme 1.0.0 désignent les étapes du projet : chacun a son étiquette `vX.Y.Z` et sa page dans « Releases », sur le même contenu.

## 1.0.4 (02/01/2027)

### Nouveau
- Vitrine des disques : un nouveau disque de films ou de séries arrive dans la pile sans recréer les conteneurs.

### Amélioré
- Page (style Verre) : accueil, menu Plus et Réglages plus épurés, barre du bas plus transparente.
- Box : le menu « Qui regarde ? » attend d'être prêt avant de s'afficher.

### Corrigé
- Installation neuve : le dossier d'arrivée des disques est créé. Il manquait depuis la 1.0.0 et empêchait le partage réseau (Samba) de démarrer.
- Télévision : le choix du profil est bien pris en compte.
- Télécommande : le bouton de fermeture n'est plus coupé au bord de l'écran.
- Bilan de nuit : les films déjà réglés ne sont plus comptés comme en attente de choix.
- Langue et sous-titres par titre : effacer le dernier réglage ne remplace plus la copie de secours.
- AllDebrid : deux choix faits en même temps sont tous les deux gardés.

## 1.0.3 (02/01/2027)

### Nouveau
- Fiche d'un titre : langue et sous-titres retenus pour ce titre, puis appliqués au lancement sur la télévision.
- Profils : photo à choisir ou à importer, recadrée sur l'appareil, sans ses informations de lieu ; douze dessins fournis.
- Fiche, calendrier et sagas : un film qui existe sur un disque en vrai Dolby Vision FEL est signalé, à titre d'information seulement.
- Univers étendus : films et séries dans un même ordre de visionnage (ordre de sortie ou de l'histoire).
- AllDebrid : écrans pour choisir une version et pour ranger un ajout. Ils restent inactifs sans la partie station, qui n'est pas fournie.

### Amélioré
- Séance : bandes-annonces assorties au film lancé, parmi celles déjà présentes sur la station.
- Essais : une suite complète et un navigateur peuvent tourner en même temps.
- Page : recherche dans la barre du bas (style Verre), réglages en touchant l'avatar, Ma liste et Recherche sur deux colonnes au téléphone, affichage sur grand écran et tablette.

### Corrigé
- Fiche : « Plus d'options » et « Garder » reviennent après une lecture ratée ou un nouvel affichage.
- Fiche ouverte par un lien direct ou une notification : toutes les options sont présentes.

## 1.0.2 (02/01/2027)

Ce que la page sait dire de tes fichiers, et une maison à plusieurs.

### Nouveau
- Fiche d'un titre : note du fichier avec ses raisons, d'où il vient, et ce qui change entre les versions déjà présentes.
- « Préparer la séance » : contrôle avant le film (lecteur, télévision, fichier, son, sous-titres). La séance ne se lance qu'après une confirmation.
- « À garder ? » : propositions de titres à copier sur le disque ; chaque copie reste un geste.
- Profils invités temporaires, avec des droits réduits. C'est un garde-fou d'usage, pas une sécurité.
- Assistant : explique pourquoi un titre manque ou ce qui ne va pas, à partir de relevés expurgés ; il propose, il n'exécute rien.
- Santé : historique des incidents et contrôle de la configuration en place.
- Lumière du film et position des sons Atmos affichées pendant la lecture, pour les films déjà calculés.
- Passage sur une nouvelle machine : `installation/serveur/nuc-pret.py` dit si elle est prête, en lecture seule.
- Copies de cinéma (DCP) non chiffrées : reconnues comme un seul titre, vérifiées, et une version de lecture peut en être faite sans toucher à l'original.
- Code facultatif par profil adulte, désactivé par défaut.
- Amélioration d'un titre : choix du format recherché.

### Amélioré
- Les titres signalés « Sous-titres décalés » passent en premier au recalage de nuit.

## 1.0.1 (02/01/2027)

Corrections et préparation de la suite.

### Corrigé
- Un disque qui revient sans avoir été démonté ne demande plus de recréer les conteneurs quand ils lisent toujours le bon montage.
- Un fichier rangé sous forme de lien n'est plus compté comme manquant quand sa cible n'est visible que dans les conteneurs.
- Sous-titres en image : un fichier MKV à la structure abîmée est relu par un second outil ; rien n'est lancé quand un disque est absent ou en quarantaine.
- Recherche des scènes cachées : elle n'est plus coupée par un plafond de durée et reprend correctement après une pause.

### Préparé, pas encore visible dans la page
- Calcul de nuit de la courbe de lumière Dolby Vision et de la position des sons Atmos, à partir des films déjà sur les disques. Non installé par défaut.
- Disques USB du lecteur : donner un nom à un disque, recevoir des copies de la station, voir les films présents sur un seul disque et l'état de santé de chaque disque (« inconnu » tant qu'aucune mesure n'existe). Code et essais seulement, rien n'est posé sur le lecteur.

## 1.0.0 (02/01/2027)

Première version stable. Elle rassemble ce qui a été construit et publié par étapes depuis le 24/12/2026.

### La page « Mes demandes »
- Demander un film ou une série, suivre chaque étape, choisir sa version, garder un titre sur le disque.
- Un profil par personne, un profil Enfants, des notes, des suggestions, un bilan de visionnage et un agenda des sorties.
- Télécommande du lecteur, lecture de l'original sur le téléphone (VLC, Infuse) ou dans le navigateur.
- Style Verre par défaut, style Classique au choix, modes clair et sombre, téléphone, tablette et ordinateur.
- Nouveau : fiches film et série refaites en style Verre (grande image, titre posé dessus, détails du fichier après le résumé).

### La qualité et les langues
- Préférence pour la meilleure image et le meilleur son que la box sait lire, avec vérification avant et après chaque remplacement.
- Contrôle des langues réellement parlées, sous-titres complétés, recalés sur la parole et, au besoin, traduits par un modèle local.
- Relevé des fichiers rattachés au mauvais film ou au mauvais épisode, sans aucune correction automatique.

### La télé
- Accueil réduit, épisodes enchaînés, « Passer l'intro », « Passer le récap », sagas, disques locaux, mode secours.
- Nouveau : « Aller à la scène » quand un film cache une scène dans son générique.
- Nouveau : la position est rendue après une coupure de courant.
- Nouveau : la fenêtre « Ton avis ? » est réécrite de zéro ; elle ne reprend plus d'écran d'un autre habillage.

### L'exploitation
- Essais hors ligne chaque nuit, contrôle de bout en bout chaque matin, sauvegardes chiffrées et restauration à blanc.
- Une fiche de la télé n'est plus retirée parce que le disque qui porte son fichier est débranché.
- Nouveau : un disque branché ou retiré est reconnu tout seul, et l'état des disques est relevé dans un registre unique.
- Corrigé : la copie de sauvegarde envoyée hors de la maison n'est plus supprimée juste après son envoi.
- Kit d'installation pour le serveur et la box, mise à jour par étiquettes signées, retour arrière.

### Licence
- Le projet passe sous licence GNU GPL version 3. Le code repris garde la sienne : voir les crédits du README.

### Ce qui reste à vérifier en conditions réelles
- Essais du 02/01/2027 : 303 séries vertes sur 304. La dernière, `listes-regles`, porte sur les films de la maison d'origine : 2 d'entre eux ont changé de rang sans figurer dans la liste de suivi.
- Le kit n'a été essayé que sur un Raspberry Pi émulé, une machine virtuelle et une fausse box.
- La liste complète est dans « Limites et avertissement » du README.
