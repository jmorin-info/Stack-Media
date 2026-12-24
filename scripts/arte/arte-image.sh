#!/usr/bin/env bash
# arte-image.sh (chantier arte-20261224) : image isolée « media-arte » (yt-dlp ÉPINGLÉ + ffmpeg), utilisée par arte-telecharger.py.
# Aucune minuterie : la mise à jour se fait à la main (ARTE change rarement son lecteur ; si un téléchargement échoue avec
# « yt-dlp code 1 », lancer d'abord --simuler, puis --appliquer).
#   --simuler    dit la version épinglée (scripts/arte/image/ytdlp.version) et la dernière version stable sur PyPI ; ne change rien
#   --appliquer  si une version plus récente existe (ou --forcer) : construit media-arte:yt-<version>, la TESTE (lecture des formats d'un
#                documentaire ARTE, sans téléchargement), puis seulement alors la fait passer en « actuel » et écrit la version épinglée
#   --retour     remet l'image « precedent » en « actuel » (et la version épinglée correspondante)
# L'image ne touche jamais le système : rien n'est installé hors de Docker.
set -euo pipefail
B=/srv/media-stack/scripts/arte/image; MODE=""; FORCE=0
TEST_ID=${ARTE_TEST_ID:-128047-000-A}
for a in "$@"; do case $a in --simuler|--appliquer|--retour) MODE=$a;; --forcer) FORCE=1;; *) echo "usage : $0 --simuler|--appliquer [--forcer]|--retour" >&2; exit 2;; esac; done
[[ -n $MODE ]] || { echo "usage : $0 --simuler|--appliquer [--forcer]|--retour" >&2; exit 2; }
if [[ $MODE == --retour ]]; then
  docker image inspect media-arte:precedent >/dev/null 2>&1 || { echo "aucune image « precedent »" >&2; exit 1; }
  docker tag media-arte:precedent media-arte:actuel
  v=$(docker run --rm --network none media-arte:actuel --version); echo "$v" > "$B/ytdlp.version"
  echo "retour fait : media-arte:actuel = yt-dlp $v"; exit 0
fi
actuelle=$(cat "$B/ytdlp.version")
derniere=$(curl -fsS --max-time 30 https://pypi.org/pypi/yt-dlp/json | python3 -I -c 'import json,sys;print(json.load(sys.stdin)["info"]["version"])')
[[ $derniere =~ ^[0-9]{4}\.[0-9]+\.[0-9]+$ ]] || { echo "version PyPI inattendue : $derniere" >&2; exit 1; }
echo "yt-dlp épinglé : $actuelle ; dernière version stable : $derniere"
if [[ $derniere == "$actuelle" && $FORCE == 0 ]]; then echo "à jour"; exit 0; fi
[[ $MODE == --simuler ]] && { echo "(simulation : construirait media-arte:yt-$derniere, la testerait, puis la ferait passer en « actuel »)"; exit 0; }
docker build -q --build-arg "YTDLP_VERSION=$derniere" -t "media-arte:yt-$derniere" "$B" >/dev/null
echo "image construite : media-arte:yt-$derniere"
docker run --rm --network bridge --dns 1.1.1.1 --user 985:966 --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges:true \
  "media-arte:yt-$derniere" --no-warnings -F "https://www.arte.tv/fr/videos/$TEST_ID/" | grep -q '1920x1080' \
  || { echo "ÉCHEC du test de la nouvelle image (aucun format 1080p lu) : l'image actuelle reste en place" >&2; exit 1; }
echo "test de la nouvelle image : OK"
docker image inspect media-arte:actuel >/dev/null 2>&1 && docker tag media-arte:actuel media-arte:precedent
docker tag "media-arte:yt-$derniere" media-arte:actuel
echo "$derniere" > "$B/ytdlp.version"
echo "mise à jour faite : yt-dlp $actuelle -> $derniere (retour arrière : $0 --retour ; pensez à commiter scripts/arte/image/ytdlp.version)"
