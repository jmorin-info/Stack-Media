#!/bin/sh
# corriger-onepiece-absolu.sh : renumérote One Piece (1999) du disque « Nouveau nom » selon TMDb (tv 37854, ordre « aired » par défaut).
# Constat (API TMDb, fr, 13/12/2026) : les saisons TMDb de One Piece portent des numéros d'épisode ABSOLUS :
#   saison 21 = épisodes 892 à 1088, saison 22 = épisodes 1089 à 1155 (et non 1-197 / 1-67).
# Donc : Season 21/One Piece S21E195 -> S21E1086 (E195 -> E1086, +891) ; Season 22/One Piece S22E01 -> S22E1089 (+1088).
# À EXÉCUTER SUR LA BOX (sh / busybox) ; renomme en place (mv, même dossier), jamais d'écrasement, journal nouveau|ancien.
#   sh corriger-onepiece-absolu.sh [--simuler] | --appliquer | --retour [JOURNAL]
set -eu
RACINE=${RACINE:-/var/media/Nouveau nom}
JOURNAL_DIR=${JOURNAL_DIR:-/storage/renommages-nouveau-nom}
OP="$RACINE/One Piece (1999)"
MODE=simuler; JSRC=""
while [ $# -gt 0 ]; do
  case "$1" in
    --simuler) MODE=simuler ;;
    --appliquer) MODE=appliquer ;;
    --retour) MODE=retour; if [ $# -gt 1 ]; then case "$2" in --*) ;; *) JSRC=$2; shift ;; esac; fi ;;
    *) echo "usage : $0 [--simuler | --appliquer | --retour [JOURNAL]]" >&2; exit 2 ;;
  esac
  shift
done
die() { printf '!! %s\n' "$*" >&2; exit 1; }
[ -d "$OP" ] || die "dossier absent : $OP"

# plan : lignes « nouveau|ancien » relatives à $OP
plan() {
  i=195; while [ $i -le 197 ]; do
    printf 'Season 21/One Piece S21E%d.mkv|Season 21/One Piece S21E%03d.mkv\n' $((i + 891)) "$i"; i=$((i + 1)); done
  i=1; while [ $i -le 67 ]; do
    printf 'Season 22/One Piece S22E%d.mkv|Season 22/One Piece S22E%02d.mkv\n' $((i + 1088)) "$i"; i=$((i + 1)); done
}

if [ "$MODE" = retour ]; then
  [ -n "$JSRC" ] || JSRC=$(ls -1t "$JOURNAL_DIR"/journal-onepiece-absolu-*.txt 2>/dev/null | head -1 || true)
  [ -n "$JSRC" ] && [ -f "$JSRC" ] || die "journal introuvable"
  n=0
  grep -v '^#' "$JSRC" | while IFS='|' read -r nouveau ancien; do
    [ -n "$nouveau" ] || continue
    if [ -e "$OP/$nouveau" ] && [ ! -e "$OP/$ancien" ]; then mv "$OP/$nouveau" "$OP/$ancien"; echo "retour : $ancien"
    else echo "ignoré : $nouveau"; fi
  done
  exit 0
fi

ok=0; deja=0; absent=0; conflit=0
while IFS='|' read -r nouveau ancien; do
  if [ -e "$OP/$nouveau" ]; then deja=$((deja + 1))
  elif [ ! -e "$OP/$ancien" ]; then absent=$((absent + 1)); echo "absent : $ancien"
  else ok=$((ok + 1)); fi
done <<EOT
$(plan)
EOT
echo "à renommer : $ok ; déjà fait : $deja ; absents : $absent"
[ "$absent" -eq 0 ] || [ "$deja" -gt 0 ] || die "fichiers manquants : rien fait"
[ "$ok" -gt 0 ] || { echo "rien à renommer"; exit 0; }
[ "$MODE" = appliquer ] || { echo "(simulation : rien écrit)"; exit 0; }
mount | grep -F "$RACINE" | grep -q 'rw[ ,]' || die "disque non monté en lecture-écriture"
mkdir -p "$JOURNAL_DIR"
J="$JOURNAL_DIR/journal-onepiece-absolu-$(date +%Y%m%d-%H%M%S).txt"
echo "# One Piece : renumérotation absolue TMDb (nouveau|ancien, relatifs à $OP)" > "$J"
while IFS='|' read -r nouveau ancien; do
  if [ -e "$OP/$ancien" ] && [ ! -e "$OP/$nouveau" ]; then
    mv "$OP/$ancien" "$OP/$nouveau" && echo "$nouveau|$ancien" >> "$J"
  fi
done <<EOT
$(plan)
EOT
echo "journal : $J ($(grep -vc '^#' "$J") renommages)"
