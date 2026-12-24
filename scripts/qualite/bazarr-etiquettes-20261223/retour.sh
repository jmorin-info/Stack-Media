#!/usr/bin/env bash
# Retour arrière du chantier bazarr-etiquettes-20261223 (langue entendue des pistes audio, profils Bazarr).
# usage : retour.sh --simuler | --appliquer
#  1) arrête et retire la minuterie media-ecoute-langues (unité, minuterie, bac à sable) ;
#  2) remet bazarr-profil-audio.py, pistes-audio.py, remplacements-langue.py, son test tels qu'avant (copies datées) ; retire la ligne
#     « ecoute-langues » des tests de nuit (scripts/tests/tout-lancer.py) ;
#  3) relance une fois bazarr-profil-audio.py --appliquer (ancienne règle) : les titres passés en profil 3 / 5 sur la foi de l'écoute
#     retrouvent le profil que donnent les étiquettes (le passage de la minuterie le ferait de toute façon dans les 30 min).
# Le fichier d'état de l'écoute (sauvegardes/ecoute-langues/) est gardé (ignoré par les anciens scripts) ; le supprimer n'est pas utile.
# Nouveaux fichiers laissés en place (inertes une fois la minuterie retirée) : scripts/ecoute-langues.py, scripts/langues_entendues.py,
# scripts/tests/ecoute-langues-test.py.
set -euo pipefail
MODE="${1:-}"
[[ "$MODE" == "--simuler" || "$MODE" == "--appliquer" ]] || { echo "usage : $0 --simuler | --appliquer" >&2; exit 2; }
B=/var/lib/autre-service/sauvegardes/bazarr-etiquettes-20261223
P=/srv/media-stack
H=20261223-092509
faire() { if [[ "$MODE" == "--appliquer" ]]; then echo "+ $*"; "$@"; else echo "[simulation] $*"; fi; }

for f in scripts/bazarr-profil-audio.py scripts/pistes-audio.py scripts/qualite/remplacements-langue.py \
         scripts/tests/remplacements-langue-test.py; do
  c="$B/$(echo "$f" | tr / _).avant-$H"
  [[ -f "$c" ]] || { echo "copie absente : $c" >&2; exit 1; }
done
faire systemctl disable --now media-ecoute-langues.timer
faire rm -f /etc/systemd/system/media-ecoute-langues.service /etc/systemd/system/media-ecoute-langues.timer
faire rm -rf /etc/systemd/system/media-ecoute-langues.service.d
faire systemctl daemon-reload
for f in scripts/bazarr-profil-audio.py scripts/pistes-audio.py scripts/qualite/remplacements-langue.py \
         scripts/tests/remplacements-langue-test.py; do
  faire cp -p "$B/$(echo "$f" | tr / _).avant-$H" "$P/$f"
done
# tests de nuit : seule la ligne de ce chantier est retirée (le reste du fichier peut avoir changé depuis)
faire sed -i '/"ecoute-langues", \[PY, "-I", TESTS + "\/ecoute-langues-test.py"\]/d' "$P/scripts/tests/tout-lancer.py"
faire /usr/bin/python3 -I "$P/scripts/bazarr-profil-audio.py" --appliquer
echo "fini ($MODE)"
