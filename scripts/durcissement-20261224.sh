#!/usr/bin/env bash
# durcissement-20261224 : pose ou retire les bacs à sable systemd (drop-in 50-durcissement-20261224.conf) des tâches media-*
# qui tournaient en root sans aucune protection (audit 23/12, M9). Rapport : plan/DURCISSEMENT-20261224.md.
#
# usage : durcissement-20261224.sh --simuler  [unité…]   dit ce qui serait posé, contrôle chaque drop-in du dépôt (systemd-analyze verify
#                                                         sur une copie), n'écrit rien
#         durcissement-20261224.sh --appliquer [unité…]  copie d'avant, pose, systemd-analyze verify, daemon-reload (drop-in retiré si verify échoue)
#         durcissement-20261224.sh --retour   [unité…]   copie d'avant, retire les drop-in, daemon-reload
#         durcissement-20261224.sh --verifier            lecture seule : drop-in posés = dépôt, verify sans erreur (code 1 sinon)
# Sans liste d'unités : toutes celles de UNITES ci-dessous. Les unités sont nommées sans « .service ».
# Source des drop-in : scripts/<unité>.service.d/50-durcissement-20261224.conf (copie fidèle de /etc/systemd/system/<unité>.service.d/).
# Copies d'avant : /var/lib/autre-service/sauvegardes/durcissement-20261224/<horodatage>/.
# Un drop-in ne prend effet qu'au prochain démarrage de la tâche (aucune tâche n'est lancée ni redémarrée par ce script).
set -euo pipefail
export LC_ALL=C.UTF-8

PILE=/srv/media-stack
NOM=50-durcissement-20261224.conf
ETC=/etc/systemd/system
SAUV=/var/lib/autre-service/sauvegardes/durcissement-20261224

# Unités durcies ET prouvées le 24/12/2026 (exécution réelle en mode sans effet, ou passage normal relu) — voir le rapport.
UNITES=(
  media-ata5-veille
  media-box-restauration
  media-ecran-noir
  media-garde-devnull
  media-journal-archive
  media-journal-visionnage
  media-kodi-biblio
  media-kodi-fonds
  media-kodi-maliste
  media-pistes-observation
  media-rapatriement
  media-rapatriement-surveiller
  media-trident-corbeille
  media-trident-hebdo
)

MODE=${1:-}
case "$MODE" in --simuler|--appliquer|--retour|--verifier) shift ;; *) echo "usage : $0 --simuler | --appliquer | --retour | --verifier [unité…]" >&2; exit 2 ;; esac
if (($#)); then
  for u in "$@"; do
    [[ " ${UNITES[*]} " == *" ${u%.service} "* ]] || { echo "unité hors de la liste du durcissement : $u" >&2; exit 2; }
  done
  LISTE=("${@%.service}")
else
  LISTE=("${UNITES[@]}")
fi

source_de() { echo "$PILE/scripts/$1.service.d/$NOM"; }
pose_de()   { echo "$ETC/$1.service.d/$NOM"; }

# systemd-analyze verify de l'unité avec le drop-in du dépôt, sans rien poser : copie dans un dossier prioritaire (SYSTEMD_UNIT_PATH)
verifier_copie() {
  local u=$1 t sortie
  t=$(mktemp -d); mkdir -p "$t/$u.service.d"; cp "$(source_de "$u")" "$t/$u.service.d/$NOM"
  sortie=$(SYSTEMD_UNIT_PATH="$t:" systemd-analyze verify "$u.service" 2>&1 | grep -v -E '^\s*$' || true)
  rm -rf "$t"
  [[ -z $sortie ]] || { echo "  verify ($u) : $sortie"; return 1; }
}
verifier_pose() {
  local sortie
  sortie=$(systemd-analyze verify "$ETC/$1.service" 2>&1 | grep -v -E '^\s*$' || true)
  [[ -z $sortie ]] || { echo "  verify ($1) : $sortie"; return 1; }
}
copie_avant() {
  local ts=$1 u=$2
  mkdir -p "$SAUV/$ts"
  [[ -d $ETC/$u.service.d ]] && cp -a "$ETC/$u.service.d" "$SAUV/$ts/" || true
  cp -a "$ETC/$u.service" "$SAUV/$ts/" 2>/dev/null || true
}

ko=0
case "$MODE" in
  --simuler)
    for u in "${LISTE[@]}"; do
      s=$(source_de "$u"); p=$(pose_de "$u")
      [[ -f $s ]] || { echo "$u : drop-in absent du dépôt ($s)"; ko=1; continue; }
      [[ -f $ETC/$u.service ]] || { echo "$u : unité absente de $ETC"; ko=1; continue; }
      if [[ -f $p ]] && cmp -s "$s" "$p"; then etat="déjà posé, identique"
      elif [[ -f $p ]]; then etat="posé mais DIFFÉRENT du dépôt : serait remplacé"
      else etat="serait posé"; fi
      if verifier_copie "$u"; then echo "$u : $etat ; verify OK"; else echo "$u : $etat ; verify EN ÉCHEC"; ko=1; fi
    done
    echo "simulation : rien n'a été écrit"
    ;;
  --appliquer)
    ts=$(date +%Y%m%d-%H%M%S); n=0
    for u in "${LISTE[@]}"; do
      s=$(source_de "$u"); p=$(pose_de "$u")
      [[ -f $s && -f $ETC/$u.service ]] || { echo "$u : drop-in du dépôt ou unité absent : ignoré"; ko=1; continue; }
      if [[ -f $p ]] && cmp -s "$s" "$p"; then echo "$u : déjà posé"; continue; fi
      copie_avant "$ts" "$u"
      install -D -m 644 "$s" "$p"
      if verifier_pose "$u"; then echo "$u : posé"; n=$((n + 1))
      else rm -f "$p"; rmdir --ignore-fail-on-non-empty "$ETC/$u.service.d"; echo "$u : verify en échec, drop-in RETIRÉ"; ko=1; fi
    done
    systemctl daemon-reload
    echo "$n drop-in posé(s) ; copies d'avant : $SAUV/$ts ; effet au prochain démarrage de chaque tâche"
    ;;
  --retour)
    ts=$(date +%Y%m%d-%H%M%S); n=0
    for u in "${LISTE[@]}"; do
      p=$(pose_de "$u")
      [[ -f $p ]] || { echo "$u : rien à retirer"; continue; }
      copie_avant "$ts" "$u"
      rm -f "$p"; rmdir --ignore-fail-on-non-empty "$ETC/$u.service.d"
      echo "$u : retiré"; n=$((n + 1))
    done
    systemctl daemon-reload
    echo "$n drop-in retiré(s) ; copies : $SAUV/$ts"
    ;;
  --verifier)
    for u in "${LISTE[@]}"; do
      s=$(source_de "$u"); p=$(pose_de "$u")
      if [[ ! -f $p ]]; then echo "$u : NON POSÉ"; ko=1
      elif ! cmp -s "$s" "$p"; then echo "$u : posé DIFFÉRENT du dépôt"; ko=1
      elif ! verifier_pose "$u"; then ko=1
      else echo "$u : OK"; fi
    done
    ;;
esac
exit $ko
