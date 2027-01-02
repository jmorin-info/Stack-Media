# Déménager la pile vers une nouvelle machine (par exemple un mini-PC), à l'identique

Ce guide sert quand la pile **tourne déjà** quelque part (l'« ancienne machine ») et doit passer sur une nouvelle machine x86-64 ou ARM 64 bits (la « nouvelle machine »), avec tout ce qu'elle sait : films et séries suivis, réglages, demandes, historique, notes, minuteries, mots de passe internes.

Ce n'est **pas** une installation neuve : pour une maison neuve, voir [LISEZMOI.md](LISEZMOI.md). Ici, rien n'est inventé : tout vient de la **sauvegarde chiffrée de la nuit** de l'ancienne machine.

**Il faut, et il suffit** : le dépôt (ce kit), la dernière archive `media-config-AAAAMMJJ-HHMMSS.tar.zst.gpg` avec sa clé `sauvegarde-config.cle`, et les disques de l'ancienne machine (disque de la bibliothèque, disque d'archives s'il y en a un). L'outil est `installation/serveur/migrer.sh`.

---

## 1. Ce que la migration emporte, et ce qu'elle n'emporte pas

| Élément | Emporté ? | Comment |
|---|---|---|
| Bases et réglages des applications (Radarr, Sonarr, Prowlarr, Bazarr, Ombi, ntfy, page « Mes demandes »…) | oui | archive de la nuit (`config/`, bases copiées à chaud par `.backup`) |
| Données de la page (Ma liste, vus, notes, demandes, repères de génériques, profils du foyer) | oui | archive (`config/demandes/data`, `config/reperes`) |
| Bilan par profil (`config/bilan-profils.json`) et fiche de la chaîne home cinéma (`config/home-cinema/`) | oui | archive (`config/`) ; rien à refaire |
| Secrets internes (clés des applications, jetons, certificat de la maison, mots de passe Samba et ntfy) | oui | archive (`secrets/`), sauf la clé des sauvegardes elle-même, à apporter à part |
| Scripts, `compose.yaml`, `.env`, documents | oui | archive |
| Unités systemd (`media-*`, `prive-*`, `hors-site-*`) et leur état d'activation | oui | archive (fichiers) + MANIFESTE (état) ; `migrer.sh` les réactive une par une |
| États des minuteries (`/var/lib/media-*`, `/var/lib/prive-sauvegarde`) | oui **depuis le 23/12/2026** | avant cette date, ces états étaient copiés mais jamais mis dans l'archive (correction `migration-nuc-20261223` dans `scripts/sauvegarder-configs.sh`) |
| Outil Dolby Vision `outils/bin/dovi_tool` | oui **depuis le 23/12/2026** | même correction ; dans une archive plus ancienne, le recopier à la main (`migrer.sh` le signale) |
| Relais de l'assistant, rotation des journaux, réglages du journal système, règles udev des coffres (`99-prive-*`) | oui | archive (liste « hors config ») |
| Règle udev des disques branchés ou retirés (`99-media-disques.rules`) et registre des disques (`config/disques.json`, `disques-copies.json`) | oui **depuis le 01/01/2027** pour la règle (elle était oubliée : seules les `99-prive-*` étaient prises) ; le registre l'était déjà (`config/`) | archive ; `migrer.sh --appliquer` pose la règle (pas pendant `--a-blanc`) ; avant cette date, recopier `/etc/udev/rules.d/99-media-disques.rules` (ou `scripts/99-media-disques.rules` du dépôt) |
| Relais Lingarr (`media-lingarr-relais`, copie installée `/usr/local/lib/media-lingarr-relais/`) | unité : oui ; copie installée : oui **depuis le 01/01/2027**, sinon refaite depuis `scripts/` | archive ; **laissé désactivé** (il exige Ollama et 12 Go de VRAM), comme les passages `media-st-traduire` et `media-st-traduire-jour` |
| Exception nftables du relais (conteneur Lingarr vers passerelle, port 11435) | oui | dans `scripts/media-isolement.sh` (unité `media-isolement`), rien à faire |
| Exception ufw du relais | posée par `migrer.sh --appliquer` **si ufw est actif** (adresses lues dans `media-isolement.sh`), retirée par `--retour` | sinon : rien à faire (pas de ufw actif, pas de règle) |
| Redirections HTTPS du tailnet (`tailscale serve`, page en https://NOM:8484, autres ports) | **non** | liste dans `MANIFESTE.txt` ; `migrer.sh` affiche les commandes à taper en fin de passage |
| Réglages du service Ollama et noms des modèles | **notés** seulement (`MANIFESTE.txt`, depuis le 01/01/2027) | rien n'est installé : voir « Ollama » plus bas |
| `/etc/fstab` (lignes des disques) | oui | archive ; `migrer.sh` ajoute à la nouvelle machine **les seules lignes des disques de la pile**, contrôlées par UUID |
| `crypttab` (coffre), pare-feu `nftables.conf` | posés à côté | `/var/lib/media-migration/a-fusionner/` : à relire et fusionner **à la main** ; `migrer.sh` le rappelle en fin de passage. Le coffre et ses unités `prive-*` n'ont jamais été essayés sur la nouvelle machine |
| Films et séries (fichiers) | **non** | ils sont sur les disques, qui **déménagent** avec la machine (mêmes chemins, exigés par les liens et par Kodi) |
| Images Docker | **non** | retéléchargées (`migrer.sh --preparer`) ou recopiées depuis l'ancienne machine (`--exporter-images`, puis `--images-depuis`) |
| Historique git du dépôt de travail (`.git`, environ 300 Mo) | **non** | pas dans l'archive (trop gros) ; à recopier à part (partie 3 bis, point 3) ; `migrer.sh` le rappelle en fin de passage |
| Environnements Python régénérables (`outils/venv-*`) | **non** | `migrer.sh` affiche la commande pour les recréer (Internet nécessaire) |
| Copies « avant » des chantiers (`sauvegardes/`, environ 1 Go) | **non** (sauf les réglages TV) | historiques, non nécessaires au fonctionnement |
| Unités créées **après** la dernière sauvegarde | **non** | d'où la **sauvegarde finale** du jour J (étape 9) |
| Ce qui dépend de l'ancienne machine | **adapté** | interface réseau, chemins absents (rendus facultatifs dans les unités), dossiers vides à recréer, port SATA de veille (désactivé exprès) |

**Ce qui reste lié à l'ancienne machine** (à décider avant le jour J) :
- **l'assistant de la page** (« Demande à l'assistant ») s'appuie sur un modèle de langue local (Ollama, sur la carte graphique de l'ancienne machine). Sur la nouvelle machine, il **revient tout seul à la recherche classique** (essayé) : rien ne casse. Pour le garder, il faudrait installer Ollama et le modèle sur la nouvelle machine (sans carte graphique, les réponses seraient lentes) ;
- **Ollama** (service de la station, réglages `ollama.service.d` : `OLLAMA_HOST`, `OLLAMA_MODELS`, `OLLAMA_KEEP_ALIVE`, `OLLAMA_NUM_PARALLEL`, cache KV…, et modèles dont `qwen4:35b-a3b`) n'est **pas** emporté : la sauvegarde de nuit en note désormais les réglages (liste blanche : `OLLAMA_HOST`, `MODELS`, `KEEP_ALIVE`, `MAX_LOADED_MODELS`, `NUM_PARALLEL`, `FLASH_ATTENTION`, `KV_CACHE_TYPE`, `CONTEXT_LENGTH`, `MAX_QUEUE`, `LOAD_TIMEOUT`, `VULKAN` ; pas les variables ROCm/HIP propres au matériel) et les noms de modèles dans `MANIFESTE.txt` (commandes `ufw` et `ollama` bornées à 10 s). Le relais Lingarr et les traductions de sous-titres (`media-st-traduire`, `media-st-traduire-jour`) restent **désactivés** ; pour les garder : installer Ollama, reposer les réglages, télécharger le modèle (plusieurs dizaines de Go, 12 Go de VRAM exigés par le relais), puis `systemctl enable --now media-lingarr-relais media-st-traduire.timer media-st-traduire-jour.timer`, ou relancer `migrer.sh --appliquer --garder-tout` ;
- **l'écoute des langues** (`media-ecoute-langues`) utilise un service de reconnaissance vocale local de l'ancienne machine : la minuterie est **laissée désactivée** sur la nouvelle machine. Le reste du contrôle des langues (Bazarr, pistes audio) continue ;
- **aucune carte graphique n'est nécessaire** à la pile elle-même : la box lit tout sans transcodage.

---

## 2. Préparation, à blanc, pendant que l'ancienne machine sert encore (J-7 à J-1, 1 à 2 h)

Rien de tout cela ne touche l'ancienne machine ni le réseau de la maison.

1. **Installer le système** sur la nouvelle machine : Debian 13 (ou Ubuntu serveur récent), 64 bits, câble Ethernet, accès `ssh`. Lui laisser pour l'instant **son** adresse.
2. **Récupérer le kit** sur la nouvelle machine :

       git clone --depth 1 https://github.com/Dionyware/Stack-Media.git kit-media
       cd kit-media/installation/serveur

2 bis. **Contrôler la machine** (lecture seule, sur la nouvelle machine ; voir aussi l'étape 5) :

       python3 -I nuc-pret.py --archive /root/migration/media-config-….tar.zst.gpg --cle /root/migration/sauvegarde-config.cle

   Il dit, ligne par ligne, PRÊT, À FAIRE ou BLOQUANT avec l'action : système (Ubuntu ou Debian), processeur, mémoire, place, interface et adresse, ports de la pile, disques attendus par UUID (fstab, crypttab et registre `config/disques.json` de l'archive), `mergerfs` et `ntfs3`, utilisateur `media` et ses numéros, Tailscale, horloge et fuseau. Avant le jour J, disques et adresse manquent forcément (À FAIRE) ; **le jour J, relancer avec `--jour-j`** : ils deviennent BLOQUANT. Sans archive : `--fstab`, `--crypttab`, `--uuid`, `--adresse`, `--uid`, `--gid`. Code de sortie 0 (tout prêt), 3 (à faire), 1 (bloquant).
3. **Préparer la machine** (paquets, Docker, utilisateur `media` avec les mêmes numéros que l'ancienne machine, images) :

       sudo ./migrer.sh --preparer --simuler
       sudo ./migrer.sh --preparer

   Pour éviter les limites de téléchargement de Docker Hub : sur l'**ancienne** machine, `sudo ./migrer.sh --exporter-images /chemin/images.tar` (lecture seule, environ 3 Go), recopier le fichier, puis ici `sudo ./migrer.sh --preparer --images-depuis /chemin/images.tar`.
4. **Recopier la dernière archive et la clé** sur la nouvelle machine (clé USB ou `scp`), dans un dossier réservé à root (`sudo install -d -m 700 /root/migration`).
5. **Contrôler** :

       sudo ./migrer.sh --simuler /root/migration/media-config-….tar.zst.gpg --cle /root/migration/sauvegarde-config.cle

   On doit lire : somme et déchiffrement « OK », utilisateur `media` présent, disques « absents » (normal : ils sont encore dans l'ancienne machine), images présentes, ports libres.
6. **Répétition complète, isolée** :

       sudo ./migrer.sh --a-blanc /root/migration/media-config-….tar.zst.gpg --cle /root/migration/sauvegarde-config.cle

   La pile démarre **coupée de tout** : ports sur l'adresse locale 127.0.0.2 seulement, aucun conteneur ne peut joindre Internet ni le réseau de la maison (ni indexeurs, ni débrideur, ni box, ni notifications), minuteries posées mais pas activées, disques remplacés par des dossiers vides. À la fin : « Contrôle d'équivalence : archive -> ici » doit dire **0 écart**. Les lignes « ATTENDU » (adresse, minuteries posées mais pas activées) sont normales.
7. **Défaire la répétition** : `sudo ./migrer.sh --retour`.
8. **Ce que vous devez faire vous-même avant le jour J** :
   - avoir la **clé des sauvegardes** ailleurs que sur l'ancienne machine (gestionnaire de mots de passe) ;
   - savoir **réserver une adresse** dans la box Internet (page d'administration, « DHCP » ou « baux statiques ») ;
   - pour un disque interne de l'ancienne machine : un **boîtier USB 3** ou une baie libre dans la nouvelle machine ;
   - si l'ancienne machine était dans **Tailscale** : y inscrire la nouvelle (`tailscale up`) ; si son nom change, ajouter `--nom-tailscale ANCIEN=NOUVEAU` au jour J ;
   - choisir une **heure creuse** et prévenir la maison (coupure de 1 h à 1 h 30, voir partie 4).

## 3. Le jour J

**Ordre en une ligne** : `nuc-pret.py` (veille) → sommeil de l'ancienne machine (9) → dernière sauvegarde et empreinte (10-11) → extinction, disques déplacés (12-13) → adresse reprise (14-15) → **`nuc-pret.py --jour-j` : aucun BLOQUANT** → `migrer.sh --appliquer` (16-17) → partie 3 bis (manuel) → vérifications (18-22) → sauvegarde finale de la nouvelle machine. L'ancienne machine n'est ni effacée ni modifiée au-delà de `--sommeil` ; on la garde au moins une semaine.

### Geler, sauvegarder, mettre l'ancienne machine en sommeil (15 min)

9. Sur l'**ancienne** machine, dans le dossier du kit :

       sudo ./migrer.sh --sommeil --simuler
       sudo ./migrer.sh --sommeil

   Il arrête les minuteries puis la pile, **désactive** leurs unités (la liste est gardée pour le retour) et met en commentaire les lignes des disques dans `/etc/fstab`, pour que la machine redémarre sans eux. **Rien n'est supprimé.**
10. **Dernière sauvegarde**, pile arrêtée (donc rien ne bouge plus) :

        sudo systemctl start media-sauvegarde.service
        ls -t /var/lib/media-sauvegardes/media-config-*.gpg | head -1

    Puis l'**empreinte** de l'ancienne machine, pour la comparaison finale : `sudo ./migrer.sh --empreinte /root/empreinte-ancienne.json`.
11. Recopier sur la nouvelle machine, dans `/root/migration/` : la nouvelle archive, son fichier `.sha256` et `empreinte-ancienne.json`.

### Déplacer les disques (15 à 25 min)

12. Éteindre l'ancienne machine (`sudo poweroff`). Débrancher le **disque d'archives** (USB) ; démonter le disque de la bibliothèque s'il est interne (boîtier USB 3 ou baie de la nouvelle machine).
13. Brancher les disques sur la **nouvelle** machine. Les chemins seront les mêmes qu'avant : ils sont retrouvés par leur identifiant (UUID), quel que soit le port.

### Reprendre l'adresse (5 à 10 min)

14. Dans la box Internet : **déplacer la réservation** de l'adresse de l'ancienne machine vers la nouvelle (même adresse, nouvel appareil). Ancienne machine éteinte, il n'y a pas de conflit.
15. Redémarrer la nouvelle machine (`sudo reboot`), puis vérifier qu'elle porte l'adresse : `ip -4 addr`. Box, téléphones et certificat de la page continuent ainsi de marcher **sans rien changer**.

### Restaurer et démarrer (5 à 10 min)

15 bis. **Contrôle juste avant** : `python3 -I nuc-pret.py --jour-j --archive … --cle …` ; il ne doit rester aucun BLOQUANT (disques branchés, adresse portée, ports libres). Les « À FAIRE » restants (Tailscale, Ollama) se règlent après.
16. Sur la nouvelle machine :

        cd ~/kit-media/installation/serveur
        sudo ./migrer.sh --appliquer /root/migration/media-config-….tar.zst.gpg --cle /root/migration/sauvegarde-config.cle --origine /root/migration/empreinte-ancienne.json

    L'interface réseau de la nouvelle machine (son nom change souvent) est trouvée d'après l'adresse. Il contrôle l'archive, monte les disques, restaure, démarre dans l'ordre (isolement, relais de l'assistant, pile), compare **tout** à l'archive et à l'ancienne machine, puis, **seulement s'il n'y a aucun écart avec l'archive**, réactive les minuteries une par une et les compare nom par nom.
17. On doit lire à la fin : `RÉSULTAT : VERT — pile identique à l'origine (aux différences attendues près)`. Les rapports sont dans `/var/lib/media-migration/rapports/`.
17 bis. Si des séries du disque USB ont été déplacées sur le pool (leur dossier est alors un lien vers `/data/library/…`, le chemin des conteneurs) : `sudo /srv/media-stack/scripts/liens-compat.sh --simuler`, puis `--appliquer`. Le script déclare le lien `/data/library` de la machine dans `tmpfiles.d` (recréé à chaque démarrage) et le crée ; il se relance sans risque, un lien déjà là n'est jamais remplacé. Les scripts qui passent par `lib_commun.chemin_reel` (rapport de cohérence de Kodi, contrôle de la nuit) lisent ces séries même sans lui, d'après les montages de `compose.yaml` ; les autres en ont encore besoin. Le contrôle de la nuit le dit « à voir » s'il manque.

### Ce qui reste manuel, après un `RÉSULTAT : VERT` (partie 3 bis)

`migrer.sh` le rappelle en fin de passage (étape « ce qui reste à faire À LA MAIN »). Dans cet ordre :

1. **Tailscale** : `tailscale up` ; si l'ancien nom est encore pris (console Tailscale), retirer ou renommer l'ancienne machine d'abord, sinon `--nom-tailscale`. Puis les `tailscale serve --bg --https=PORT http://127.0.0.1:PORTLOCAL` affichés par `migrer.sh` (la page en HTTPS sur le port 8484 en fait partie ; le téléphone doit l'ouvrir sans profil : à vérifier, jamais essayé sur une autre machine).
2. **Coffre et pare-feu** : relire `/var/lib/media-migration/a-fusionner/crypttab` et `nftables.conf`, fusionner à la main ce qui sert (mêmes UUID), `systemctl daemon-reload`.
3. **Historique git** (facultatif) : sur l'ancienne machine (lecture seule) `tar -C /srv/media-stack -cf - .git | zstd -T2 > /root/git.tar.zst` ; sur la nouvelle : `zstd -dc /root/git.tar.zst | tar -C /srv/media-stack -xpf -` puis `git -C /srv/media-stack status` (doit être propre hors secrets ignorés).
4. **Disques** : `sudo /srv/media-stack/scripts/disques-evenements-installer.sh --racine-vitrine --simuler`, puis `--appliquer` (dossiers de la vitrine, immuables ; jamais créés par la migration). Puis `python3 -I /srv/media-stack/scripts/disques-inventaire.py` (simulation par défaut) : l'écart avec `config/disques.json` doit être nul. Les points de montage vides immuables (`chattr +i`) du Trident et du WD (fiabilité du 23/12) ne sont **pas** reposés : `scripts/fiabilite-disques-20261223.sh --simuler`, à relire avant de lancer.
5. **Ollama**, si on le veut ici : voir partie 1.
6. **Sauvegarde finale de la nouvelle machine** : `sudo systemctl start media-sauvegarde.service`, puis copier l'archive et la clé hors de la machine.

### Vérifier (15 min)

18. **Page** : sur le téléphone, ouvrir la page « Mes demandes » comme d'habitude (même adresse) : les affiches, Ma liste et les demandes en cours sont là.
19. **Box** : sur la télé, ouvrir un film déjà présent et le lancer quelques secondes ; ouvrir « Mes demandes » dans Kodi.
20. **Notifications** : dans l'application ntfy du téléphone, le sujet habituel doit recevoir les messages suivants (bilan du matin, film prêt) ; pour un essai immédiat, publier un message depuis l'application sur ce sujet.
21. **Demande d'essai sans rien commander** : dans la page, chercher un titre absent et ouvrir sa fiche : les versions disponibles doivent s'afficher (preuve que les indexeurs et le débrideur répondent). **Ne pas valider** la demande.
22. **Minuteries** : `systemctl list-timers 'media-*'` : les prochaines heures de passage sont affichées.

## 4. Durée de la coupure

Mesurée le 23/12/2026 dans une machine virtuelle (voir partie 7), avec des disques simulés :

| Étape | Durée |
|---|---|
| gel, mise en sommeil, dernière sauvegarde, empreinte | 5 à 10 min (sauvegarde : 50 s) |
| recopie de l'archive (1 à 1,5 Go) | 1 à 5 min |
| déplacement des disques, ancienne machine éteinte | 15 à 25 min |
| reprise de l'adresse, redémarrage | 5 à 10 min |
| `migrer.sh --appliquer` (images déjà chargées) | 5 à 7 min mesurées ; plus long avec une vraie bibliothèque (premier démarrage de Radarr et Sonarr) |
| vérifications | 15 min |
| **coupure totale** | **environ 1 h à 1 h 30** ; plafond raisonnable 2 h 30 |

## 5. Ce qui peut mal tourner

| Symptôme | Cause probable | Que faire |
|---|---|---|
| « l'adresse … n'est pas sur cette machine » | réservation pas encore déplacée, ou bail pas renouvelé | étapes 14 et 15, puis relancer `--appliquer` |
| « disque … absent » | disque pas branché, ou boîtier USB qui ne présente pas le disque | rebrancher ; `lsblk -f` doit montrer l'UUID attendu |
| « le numéro 985 … est déjà pris » | un compte système de la nouvelle machine a pris le numéro de l'utilisateur `media` | déplacer **ce** compte (`usermod -u` / `groupmod -g`), jamais l'inverse |
| écarts d'équivalence avec l'archive | archive incomplète ou ancienne | lire `/var/lib/media-migration/rapports/equivalence-archive.txt` ; les minuteries restent désactivées tant que ce n'est pas réglé |
| écarts avec l'ancienne machine seulement | la pile a changé entre l'empreinte et la sauvegarde | normal si l'empreinte n'a pas été prise **après** le gel ; sinon relancer étapes 10 à 16 |
| Recyclarr redémarre en boucle | pas d'Internet sur la nouvelle machine | vérifier la passerelle et le DNS |
| la box ne trouve plus les films | adresse différente de l'ancienne | reprendre l'adresse (étape 14) ; sinon relancer `installer-box.sh` avec la nouvelle adresse |
| « outils/bin/dovi_tool … » | archive antérieure au 23/12/2026 | recopier le fichier depuis l'ancienne machine (somme attendue dans `outils/bin/dovi_tool.sha256`) |

## 6. Revenir en arrière

À tout moment, **tant que l'ancienne machine n'a pas été effacée** (elle ne l'est jamais par ces scripts) :

1. Sur la nouvelle machine : `sudo ./migrer.sh --retour` (arrête et retire la pile posée, met de côté ce qui a été posé, retire ses lignes de `/etc/fstab` ; disques, Docker et images ne sont pas touchés), puis `sudo poweroff`.
2. Remettre les disques dans l'ancienne machine, et la réservation d'adresse sur elle.
3. Allumer l'ancienne machine, puis : `sudo ./migrer.sh --reveil --simuler` et `sudo ./migrer.sh --reveil` (rétablit les lignes des disques, réactive exactement les unités d'avant, redémarre la pile).

`--retour` retire aussi (depuis le 01/01/2027) la règle udev `99-media-*` (mise de côté dans `retour-…`), la règle ufw posée par la migration et la copie installée du relais Lingarr **seulement si ce dossier a été créé par la migration** (s'il existait déjà, il reste). La règle ufw n'est annoncée « retirée » et sa trace n'est effacée que si `ufw` a réussi ; sinon `--retour` affiche la commande exacte à taper (`sudo ufw delete allow in on br-media proto tcp from … to … port …`) et garde la trace. **Ne défait pas** : ce qui a été fait à la main (Tailscale, `tailscale serve`, fusion du `crypttab` ou de `nftables.conf`, `.git` recopié, vitrine et `chattr +i`, Ollama) : à défaire à la main, rien de cela n'est dangereux pour les disques. Si la nouvelle machine a pris le nom Tailscale de l'ancienne, remettre l'ancienne en ligne peut obliger à la renommer.

Ce qui a été fait sur la nouvelle machine entre-temps (nouvelles demandes, vus) n'est pas reporté sur l'ancienne. Pour un retour après plusieurs jours, faire l'inverse : sauvegarde sur la nouvelle, puis `--appliquer` de cette archive.

## 7. Ce qui a été prouvé, et ce qui ne l'a pas été

Essai du 23/12/2026 dans une machine virtuelle x86-64 **Debian 13 vierge** (4 cœurs, 8 Go), **isolée** (aucun accès au réseau local ni à Internet après le chargement des images), avec la **vraie** archive de la nuit et deux disques simulés portant les mêmes UUID que les vrais (bibliothèque vide, disque d'archives avec un film factice) :
- `--preparer`, `--simuler`, `--a-blanc`, puis `--appliquer` avec l'adresse de l'ancienne machine donnée à la machine virtuelle ;
- 19 conteneurs démarrés et sains (Recyclarr excepté : il exige Internet, option `--sans-internet` réservée à ce genre d'essai) ;
- **contrôle d'équivalence avec l'archive : 0 écart** (films et séries par identifiant TMDb / TVDB, nombre et empreinte des listes, servies par les API ; indexeurs ; profils de qualité, de langue et de sous-titres ; formats personnalisés ; données de la page ; réglages Recyclarr ; secrets par empreinte ; unités nom par nom) ; différences attendues : l'adresse, le port SATA désactivé exprès, deux étiquettes Radarr inutilisées effacées par son ménage interne au premier démarrage ;
- 78 unités réactivées comme sur l'origine.

**Pas prouvé** : de vrais disques déplacés (contenu réel, ntfs3 sur le disque d'archives, mergerfs sur une vraie bibliothèque) ; la reprise réelle de l'adresse par la box Internet ; la box télé et les téléphones après la bascule ; la durée du premier démarrage de Radarr et Sonarr avec une vraie bibliothèque ; `--sommeil` et `--reveil` sur une vraie ancienne machine (relus et simulés seulement) ; le service vocal et l'assistant sur la nouvelle machine (laissés de côté, voir partie 1).

**Ajouts du 01/01/2027, essayés seulement hors ligne** (essai `installation/serveur/tests/test-nuc-pret.py`, 24 contrôles : `nuc-pret.py` sur des machines fabriquées, lecture en flux d'une archive chiffrée fabriquée, et les fonctions ajoutées à `migrer.sh` et `sauvegarder-configs.sh` lancées seules avec de fausses commandes `ufw`, `ollama`, `timeout` dans un PATH temporaire) ; `migrer.sh` n'a **pas** été relancé depuis ces ajouts (relu, `bash -n` seulement) :
- pose de la règle udev `99-media-disques`, de la copie installée du relais et de la règle ufw, et leur retrait par `--retour` ;
- désactivation du relais Lingarr et des traductions (`media-st-traduire`, `-jour`) sur la nouvelle machine ;
- l'affichage final « à la main » (commandes `tailscale serve` tirées du manifeste ; un HTTPS sans port donne `--https=443` ; un manifeste absent est dit sans interrompre le script) ;
- `nuc-pret.py` sur une vraie machine cible (Ubuntu 26.04, processeur N100 ou équivalent) : jamais lancé là-bas ; sur la station, il s'arrête (« ancienne machine ») ;
- le dépôt Docker sur Ubuntu : l'essai du 23/12 était en Debian 13 ; `migrer.sh --preparer` choisit `download.docker.com/linux/ubuntu` d'après le nom de code, qui peut ne pas exister encore pour une version toute récente ;
- `mergerfs` sur Ubuntu (dépôt « universe ») et `ntfs3` du noyau Ubuntu ;
- tout ce qui touche au coffre (`prive-*`, `crypttab`), aux redirections HTTPS du tailnet, à la vitrine des disques et aux `chattr +i` sur une autre machine ;
- une archive de nuit plus récente que le 01/01/2027 (la règle udev et la copie du relais n'existent dans aucune archive plus ancienne : la règle est alors à recopier ; la copie du relais est refaite depuis `scripts/`).
