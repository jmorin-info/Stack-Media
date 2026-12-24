#!/bin/bash
# Retour arrière du chantier bazarr-force-series-20261223 (« français forcé » plus réclamé pour les séries en VF, 23/12/2026).
#   --simuler  (défaut) : affiche ce qui serait remis, ne change rien
#   --appliquer         : remet les copies datées et les profils d'avant
#   --retour            : synonyme de --appliquer (retour arrière complet)
# Ce qui est remis : scripts/bazarr-profil-audio.py et scripts/tests/ecoute-langues-test.py (copies d'avant) ; titres des profils 6 / 7
# remis à leur profil d'avant (profils-titres.avant.json), puis profils 6 et 7 supprimés (profils-langues.avant.json).
# Ce qui n'est PAS défait : sous-titres trouvés par la recherche ciblée (Bazarr > titre > supprimer si besoin) ; aucun fichier vidéo
# n'a été touché par ce chantier. Dernier recours : base complète de Bazarr d'avant dans $S/bazarr/bazarr.db (conteneur arrêté).
set -euo pipefail
MODE=${1:---simuler}
[[ $MODE == --retour ]] && MODE=--appliquer
[[ $MODE == --simuler || $MODE == --appliquer ]] || { echo "mode : --simuler | --appliquer | --retour" >&2; exit 2; }
S=/var/lib/autre-service/sauvegardes/bazarr-force-series-20261223
P=/srv/media-stack
for f in "$S/scripts/bazarr-profil-audio.py" "$S/scripts/ecoute-langues-test.py" "$S/profils-titres.avant.json" "$S/profils-langues.avant.json"; do
  [[ -s $f ]] || { echo "copie absente : $f" >&2; exit 1; }
done
echo "bazarr-profil-audio.py   <- $S/scripts/bazarr-profil-audio.py"
echo "ecoute-langues-test.py   <- $S/scripts/ecoute-langues-test.py"
if [[ $MODE == --simuler ]]; then
  python3 -I $P/scripts/qualite/bazarr-force-series-20261223/profils.py --retour
  exit 0
fi
systemctl stop media-bazarr-profils.timer
install -m 0750 "$S/scripts/bazarr-profil-audio.py" $P/scripts/bazarr-profil-audio.py
install -m 0755 "$S/scripts/ecoute-langues-test.py" $P/scripts/tests/ecoute-langues-test.py
python3 -I $P/scripts/qualite/bazarr-force-series-20261223/profils.py --retour --appliquer
systemctl start media-bazarr-profils.timer
python3 -I $P/scripts/bazarr-profil-audio.py --simuler | tail -2
echo "retour fait"
