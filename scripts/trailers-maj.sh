#!/usr/bin/env bash
# trailers-maj.sh : mise à jour de yt-dlp dans l'image locale « media-trailers » (14/12/2026). Minuteur : media-trailers-maj.timer (dimanche 05:10).
#   --simuler    dit ce qui serait fait (version installée / dernière version stable sur PyPI), ne change rien
#   --appliquer  si une version plus récente existe : construit media-trailers:yt-<version>, la TESTE (résolution d'une vidéo), puis seulement
#                alors la fait passer en « actuel » et recrée le conteneur ; sinon l'image actuelle reste en place (échec = code 1 -> ntfy via OnFailure)
#   --forcer     avec --appliquer : reconstruit même si la version est identique
#   --retour     remet l'image « précédent » (celle d'avant la dernière mise à jour) en « actuel »
# Sauvegarde « avant » : l'ancienne image garde son étiquette media-trailers:yt-<ancienne version> et media-trailers:precedent.
set -euo pipefail
PILE=/srv/media-stack; B=$PILE/config/trailers/build; MODE=""; FORCE=0
for a in "$@"; do case $a in --simuler|--appliquer|--retour) MODE=$a;; --forcer) FORCE=1;; *) echo "usage : $0 --simuler|--appliquer [--forcer]|--retour" >&2; exit 2;; esac; done
[[ -n $MODE ]] || { echo "usage : $0 --simuler|--appliquer [--forcer]|--retour" >&2; exit 2; }
cd "$PILE"
recreer() {
  docker compose -p media up -d --no-deps trailers >/dev/null
  for i in $(seq 1 30); do
    [[ $(docker inspect -f '{{.State.Health.Status}}' media-trailers 2>/dev/null) == healthy ]] && { echo "conteneur sain ($(docker exec media-trailers yt-dlp --version))"; return 0; }
    sleep 2
  done
  echo "conteneur non sain après 60 s" >&2; return 1
}
if [[ $MODE == --retour ]]; then
  docker image inspect media-trailers:precedent >/dev/null 2>&1 || { echo "aucune image « precedent »" >&2; exit 1; }
  docker tag media-trailers:precedent media-trailers:actuel
  v=$(docker run --rm --entrypoint yt-dlp media-trailers:actuel --version); echo "$v" > "$B/ytdlp.version"
  recreer; echo "retour fait (yt-dlp $v)"; exit 0
fi
actuelle=$(cat "$B/ytdlp.version")
derniere=$(curl -fsS --max-time 30 https://pypi.org/pypi/yt-dlp/json | python3 -I -c 'import json,sys;print(json.load(sys.stdin)["info"]["version"])')
[[ $derniere =~ ^[0-9]{4}\.[0-9]+\.[0-9]+$ ]] || { echo "version PyPI inattendue : $derniere" >&2; exit 1; }
echo "yt-dlp installé : $actuelle ; dernière version stable : $derniere"
if [[ $derniere == "$actuelle" && $FORCE == 0 ]]; then echo "à jour"; exit 0; fi
[[ $MODE == --simuler ]] && { echo "(simulation : construirait media-trailers:yt-$derniere, la testerait, puis recréerait le conteneur)"; exit 0; }
docker build -q --build-arg "YTDLP_VERSION=$derniere" -t "media-trailers:yt-$derniere" "$B" >/dev/null
echo "image construite : media-trailers:yt-$derniere"
# test : l'extraction YouTube doit lister des formats (client par défaut de yt-dlp), conteneur jetable, mêmes restrictions que le service
docker run --rm --network media-net --dns 1.1.1.1 --user 985:966 --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges:true -e HOME=/tmp \
  --entrypoint yt-dlp "media-trailers:yt-$derniere" --no-warnings -F "https://www.youtube.com/watch?v=-kQnR_39zDs" | grep -q 'mp4' \
  || { echo "ÉCHEC du test de la nouvelle image : l'image actuelle reste en place" >&2; exit 1; }
echo "test de la nouvelle image : OK"
docker tag media-trailers:actuel media-trailers:precedent
docker tag "media-trailers:yt-$derniere" media-trailers:actuel
echo "$derniere" > "$B/ytdlp.version"
recreer || { echo "ÉCHEC après bascule : retour à l'image précédente" >&2; "$0" --retour || true; exit 1; }
echo "mise à jour faite : yt-dlp $actuelle -> $derniere (retour arrière : $0 --retour)"
