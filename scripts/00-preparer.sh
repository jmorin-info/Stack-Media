#!/usr/bin/env bash
# Préparation de la pile média « media » : utilisateur système, arborescence, fichiers de secrets dérivés.
# Modes : --simuler (défaut sûr : n'écrit rien) | --appliquer | --retour (supprime les fichiers dérivés et l'arborescence VIDE)
# Aucun secret n'est affiché : seuls les NOMS de variables apparaissent.
set -euo pipefail
umask 077

PILE=/srv/media-stack
SECRETS=$PILE/secrets
LIBRARY_ROOT=${LIBRARY_ROOT:-/srv/media/library}   # pool mergerfs (doit être monté)
DEBRID_MOUNT=${DEBRID_MOUNT:-/srv/media/debrid}    # parent du montage FUSE AllDebrid (rshared)
MODE=${1:-}
case "$MODE" in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler|--appliquer|--retour" >&2; exit 2;; esac

run() { if [[ $MODE == --appliquer || $MODE == --retour ]]; then "$@"; else echo "[simulation] $*"; fi; }

if [[ $MODE == --retour ]]; then
  echo "Retour : suppression des fichiers de secrets DÉRIVÉS (media.env, apps.env et samba_kodi_password conservés)"
  for f in radarr sonarr prowlarr decypharr homepage recyclarr; do run rm -f "$SECRETS/$f.env"; done
  echo "Bibliothèque : AUCUNE suppression. Dossiers techniques vides retirés seulement s'ils sont vides."
  for d in "$LIBRARY_ROOT/.decypharr-symlinks/radarr" "$LIBRARY_ROOT/.decypharr-symlinks/sonarr" "$LIBRARY_ROOT/.decypharr-symlinks" "$DEBRID_MOUNT/alldebrid" "$DEBRID_MOUNT"; do
    if [[ -d $d ]] && ! mountpoint -q "$d"; then run rmdir --ignore-fail-on-non-empty "$d"; fi; done
  echo "Cache VFS $LIBRARY_ROOT/.cache-debrid conservé (rm -rf manuel si souhaité). Utilisateur « media » conservé (userdel media)."
  exit 0
fi

# 1. Utilisateur système dédié
if ! getent passwd media >/dev/null; then
  run useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin media
else echo "utilisateur media : déjà présent ($(id media))"; fi
MUID=$(id -u media 2>/dev/null || echo "<uid media>"); MGID=$(id -g media 2>/dev/null || echo "<gid media>")

# 2. Arborescence : bibliothèque sur le pool, montage debrid, configuration
if ! mountpoint -q "$LIBRARY_ROOT"; then echo "ERREUR : $LIBRARY_ROOT n'est pas monté (pool mergerfs) : arrêt." >&2; exit 1; fi
for d in movies tv .decypharr-symlinks/radarr .decypharr-symlinks/sonarr; do run install -d -o "$MUID" -g "$MGID" -m 0755 "$LIBRARY_ROOT/$d"; done
run install -d -o "$MUID" -g "$MGID" -m 0750 "$LIBRARY_ROOT/.cache-debrid"
run install -d -o "$MUID" -g "$MGID" -m 0755 "$DEBRID_MOUNT" "$DEBRID_MOUNT/alldebrid"   # parent lié en rshared, rclone monte dans le sous-dossier
run mkdir -p "$PILE/cache/decypharr"
for a in prowlarr radarr sonarr bazarr decypharr recyclarr cleanuparr samba homepage byparr; do run mkdir -p "$PILE/config/$a"; done
for a in prowlarr radarr sonarr bazarr decypharr recyclarr cleanuparr homepage byparr; do run chown -R "$MUID:$MGID" "$PILE/config/$a"; done
run chown -R "$MUID:$MGID" "$PILE/cache"
# Samba : config.yml lisible ; ses dossiers internes (lib, cache) doivent appartenir à root, sinon smbd refuse de démarrer
[[ -f $PILE/config/samba/config.yml ]] && run chown "$MUID:$MGID" "$PILE/config/samba/config.yml"
for d in lib cache; do if [[ -d $PILE/config/samba/$d ]]; then run chown -R root:root "$PILE/config/samba/$d"; fi; done
[[ -f $SECRETS/samba_kodi_password ]] || { if [[ $MODE == --appliquer ]]; then openssl rand -base64 18 | tr -d '/+=\n' > "$SECRETS/samba_kodi_password"; chmod 600 "$SECRETS/samba_kodi_password"; echo "généré : samba_kodi_password"; else echo "[simulation] générer samba_kodi_password"; fi; }

# 3. Clés générées (source de vérité : apps.env, 600) — créées une seule fois
APPS=$SECRETS/apps.env
gen() { local k=$1 v; if [[ $MODE == --appliquer ]] && ! grep -q "^$k=" "$APPS" 2>/dev/null; then v=$(openssl rand -hex 16); printf '%s=%s\n' "$k" "$v" >> "$APPS"; echo "généré : $k"; elif [[ $MODE == --simuler ]]; then echo "[simulation] générer $k si absent"; fi; }
[[ $MODE == --appliquer ]] && { touch "$APPS"; chmod 600 "$APPS"; }
for k in RADARR_API_KEY SONARR_API_KEY PROWLARR_API_KEY DECYPHARR_TOKEN RECYCLARR_API_KEY; do gen "$k"; done
if [[ $MODE == --appliquer ]] && ! grep -q '^KODI_WEB_PASSWORD=' "$APPS"; then printf 'KODI_WEB_USER=kodi\nKODI_WEB_PASSWORD=%s\n' "$(openssl rand -base64 15 | tr -d '/+=')" >> "$APPS"; echo "généré : KODI_WEB_USER / KODI_WEB_PASSWORD"; fi
if [[ $MODE == --appliquer ]] && ! grep -q '^ADMIN_PASSWORD=' "$APPS"; then printf 'ADMIN_USER=jmorin\nADMIN_PASSWORD=%s\n' "$(openssl rand -base64 18 | tr -d '/+=')" >> "$APPS"; echo "généré : ADMIN_USER / ADMIN_PASSWORD"; fi
grep -q '^MEDIA_UID=' "$APPS" 2>/dev/null || { [[ $MODE == --appliquer ]] && printf 'MEDIA_UID=%s\nMEDIA_GID=%s\n' "$MUID" "$MGID" >> "$APPS"; } || true

# 4. Fichiers d'environnement dérivés (600), lus par docker compose via env_file
if [[ $MODE == --appliquer ]]; then
  set -a; . "$SECRETS/media.env"; . "$APPS"; set +a
  w() { local f=$SECRETS/$1.env; shift; : > "$f"; chmod 600 "$f"; printf '%s\n' "$@" >> "$f"; echo "écrit : $f"; }
  w radarr   "RADARR__AUTH__APIKEY=$RADARR_API_KEY"
  w sonarr   "SONARR__AUTH__APIKEY=$SONARR_API_KEY"
  w prowlarr "PROWLARR__AUTH__APIKEY=$PROWLARR_API_KEY"
  w decypharr "DECYPHARR_DEBRIDS__0__NAME=AllDebrid" "DECYPHARR_DEBRIDS__0__PROVIDER=alldebrid" "DECYPHARR_DEBRIDS__0__API_KEY=$ALLDEBRID_API_KEY" "DECYPHARR_USE_AUTH=true" "DECYPHARR_AUTH_TOKEN_ONLY=true" "DECYPHARR_API_TOKEN=$DECYPHARR_TOKEN"
  w recyclarr "RADARR_API_KEY=$RADARR_API_KEY" "SONARR_API_KEY=$SONARR_API_KEY" "RECYCLARR_API_KEY=$RECYCLARR_API_KEY"
  w homepage "HOMEPAGE_VAR_RADARR_KEY=$RADARR_API_KEY" "HOMEPAGE_VAR_SONARR_KEY=$SONARR_API_KEY" "HOMEPAGE_VAR_PROWLARR_KEY=$PROWLARR_API_KEY" \
     "HOMEPAGE_VAR_BAZARR_KEY=${BAZARR_API_KEY:-}" "HOMEPAGE_VAR_DECYPHARR_TOKEN=$DECYPHARR_TOKEN"
else
  echo "[simulation] écrire radarr.env sonarr.env prowlarr.env decypharr.env recyclarr.env homepage.env (600)"
fi
echo "Terminé ($MODE)."
