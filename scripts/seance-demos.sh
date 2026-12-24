#!/usr/bin/env bash
# seance-demos.sh : catalogue et rôles d'intro des bandes-démo déposées dans /srv/media/library/seance/clips/demos/ (19/12/2026).
#   --simuler | --appliquer | --retour   (voir scripts/seance-demos.py). Conteneur jetable SANS réseau, utilisateur media, racine en lecture seule :
#   les fichiers déposés (non fiables) ne sont que lus par ffprobe, jamais exécutés. Sauvegarde du catalogue avant --appliquer/--retour.
set -euo pipefail
PILE=/srv/media-stack; CLIPS=/srv/media/library/seance/clips; IMAGE=media-trailers:actuel
MODE=${1:-}; [[ $MODE == --simuler || $MODE == --appliquer || $MODE == --retour ]] || { echo "usage : $0 --simuler|--appliquer|--retour" >&2; exit 2; }
mountpoint -q /srv/media/library || { echo "ERREUR : pool non monté" >&2; exit 1; }
install -d -o media -g media -m 755 "$CLIPS" "$CLIPS/demos"
if [[ ! -f $CLIPS/demos/LISEZMOI.txt ]]; then
  install -o media -g media -m 644 /dev/stdin "$CLIPS/demos/LISEZMOI.txt" <<'TXT'
Dépôt des bandes-démo (Dolby, DTS, THX, IMAX, Trinnov…) de la « Séance de la semaine ».
Déposer ici les fichiers d'origine (.mkv, .m2ts, .mp4), meilleure version (4K, TrueHD Atmos / DTS:X sans perte), puis sur la station :
  /srv/media-stack/scripts/seance-demos.sh --appliquer
Facultatif : provenance.json {"fichier.mkv": "https://…"} ; roles.json {"intro-atmos": "fichier.mkv"} pour imposer une intro.
Usage strictement personnel. Les fichiers refusés vont dans .refuses/ avec la raison.
TXT
fi
if [[ $MODE != --simuler ]]; then
  S=$PILE/sauvegardes/seance/demos-$(date +%Y%m%d-%H%M%S); mkdir -p "$S"
  cp -a "$CLIPS/demos/catalogue.json" "$CLIPS/demos/.liens-poses.json" "$S/" 2>/dev/null || true; ls -la "$CLIPS" > "$S/clips-avant.txt"
fi
LIBRE=$(df -B1 --output=avail /srv/media/library | tail -1); echo "espace libre du pool : $((LIBRE/1024/1024/1024)) Go"
docker run --rm --network none --user 985:966 --read-only --cap-drop ALL --security-opt no-new-privileges --memory 512m --tmpfs /tmp:size=16m \
  -e TZ=Europe/Paris -e PYTHONDONTWRITEBYTECODE=1 -e DEMOS_PLAFOND_GO="${DEMOS_PLAFOND_GO:-40}" \
  -v "$PILE/scripts/seance-demos.py:/seance-demos.py:ro" -v "$CLIPS:/clips:$([[ $MODE == --simuler ]] && echo ro || echo rw)" \
  "$IMAGE" python3 -I /seance-demos.py "$MODE"
