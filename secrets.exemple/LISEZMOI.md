# Fichiers de secrets attendus

Ce dossier est un **modèle**. La pile lit ses secrets dans `secrets/` à la racine du dépôt (dossier `700`, fichiers `600`, propriétaire root). Ce dossier n'est pas dans la copie publique : il faut le créer.

```sh
install -d -m 700 secrets secrets/tls
for f in secrets.exemple/*.env.exemple; do install -m 600 "$f" "secrets/$(basename "$f" .exemple)"; done
```

Puis remplir les valeurs. Aucune valeur n'est donnée ici, seulement les noms de variables relevés dans `compose.yaml` et dans le code.

## Qui écrit quoi

| Fichier | Rempli par | Lu par |
|---|---|---|
| `media.env` | vous, à la main | `scripts/10-relier.py`, `scripts/00-preparer.sh`, scripts qui parlent à la box |
| `apps.env` | `scripts/00-preparer.sh --appliquer` (clés générées), complété à la main | presque tous les scripts (`scripts/lib_commun.py`) |
| `radarr.env`, `sonarr.env`, `prowlarr.env`, `decypharr.env`, `recyclarr.env`, `homepage.env` | **dérivés** par `scripts/00-preparer.sh --appliquer` à partir de `media.env` et `apps.env` | conteneurs (`env_file` de `compose.yaml`) |
| `diun.env` | **dérivé** par `scripts/diun-preparer.py --appliquer` | conteneur `diun` |
| `demandes.env`, `dispo.env`, `mobile.env`, `stream.env`, `trailers.env`, `trailarr.env` | vous, à la main (jetons aléatoires : `openssl rand -hex 32`) | conteneurs `demandes`, `stream`, `mobile-flux`, `trailers`, `trailarr` |
| `porte.env` | vous, **dérivé** de `DEMANDES_SECRET` (commande dans [`porte.env.exemple`](porte.env.exemple)) | conteneur `porte` |
| `ombi-enfants.env` | `scripts/ombi-portail.py` (généré s'il manque) | `scripts/ombi-portail.py` |
| `samba_kodi_password` | vous (une ligne : le mot de passe du compte Samba de la box) | secret Docker du conteneur `samba`, `scripts/kodi-appliquer.sh` |
| `tls/ca.crt`, `tls/demandes.crt`, `tls/demandes.key` | vous (autorité locale et certificat du serveur) ; renouvellement : `scripts/tls-maison.sh` | conteneur `demandes` (HTTPS) |
| `sauvegarde-config.cle` | vous (phrase de chiffrement des sauvegardes) | `scripts/sauvegarder-configs.sh`, `scripts/config-restauration-test.py` |
| `tv-lg-c4.json` | `scripts/tv-lg-reglages.py` ou `scripts/tv-lg.py appairer` (clé d'appairage du téléviseur, acceptée une fois à l'écran) | `scripts/tv-lg-reglages.py`, `scripts/tv-lg.py` ; facultatif |

Les jetons partagés (par exemple `RADARR_API_KEY`, `NTFY_TOKEN`, `DEMANDES_API_TOKEN`) doivent avoir la **même valeur** dans tous les fichiers où ils apparaissent. `scripts/rotation-cle.sh` sait les faire tourner partout à la fois.

## Règles

- Un secret ne s'écrit jamais dans un argument de commande, une URL, un journal ou une sortie de script.
- `.gitignore` exclut `secrets/`, `*.env` et `*.key` : ne pas forcer leur ajout.
