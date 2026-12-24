#!/bin/bash
# Après la démonstration : dès 2 min sans lecture, remet John Wick 4 à neuf s'il a été arrêté tôt (< 10 min), puis relance la mise en français des films.
set -u
D=/srv/media-stack/outils/box; calme=0
for i in $(seq 1 1440); do
  if python3 -I $D/kodi-rpc.py Player.GetActivePlayers | grep -q '"result": \[\]'; then calme=$((calme+1)); else calme=0; fi
  [ $calme -ge 12 ] && break; sleep 10
done
# M-17 : plus d'identifiant en dur ; le film est retrouvé par son titre (demo-seance.py), l'id relevé à --preparer n'est qu'un repère
mid=$(python3 -I $D/kodi-rpc.py VideoLibrary.GetMovies '{"filter":{"field":"title","operator":"is","value":"John Wick : Chapitre 4"},"properties":["title"]}' | python3 -c 'import sys,json;m=json.loads(sys.stdin.read().splitlines()[-1])["result"].get("movies",[]);print(m[0]["movieid"] if len(m)==1 else 0)')
[ "$mid" -gt 0 ] || { echo "film introuvable ou ambigu : rien restauré"; exit 1; }
pos=$(python3 -I $D/kodi-rpc.py VideoLibrary.GetMovieDetails "{\"movieid\":$mid,\"properties\":[\"resume\",\"playcount\"]}" | python3 -c 'import sys,json;d=json.loads(sys.stdin.read().splitlines()[-1])["result"]["moviedetails"];print(int(d["resume"]["position"]) if d["playcount"]==0 else 99999)')
echo "$(date +%T) fin de lecture, reprise JW4 = $pos s"
if [ "$pos" -lt 600 ]; then python3 -I $D/demo-seance.py --restaurer; else echo "film regardé : état laissé tel quel"; fi
cd /srv/media-stack && for n in $(seq 1 60); do python3 -I scripts/kodi-films-fr.py --appliquer --reprendre && break; sleep 30; done
