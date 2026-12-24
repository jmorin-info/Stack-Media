#!/bin/sh
# renommer-nouveau-nom.sh : range le disque USB « Nouveau nom » (NTFS) au format Kodi
#   <Série (Année)>/Season XX/<Série> SxxEyy.ext   (scraper TMDb TV, fr)
# À EXÉCUTER SUR LA BOX CoreELEC (sh / busybox). Généré le 13/12/2026 ; NON exécuté à la livraison.
#
#   sh renommer-nouveau-nom.sh                  simulation (défaut) : aucune écriture, affiche le plan et les contrôles
#   sh renommer-nouveau-nom.sh --simuler        idem
#   sh renommer-nouveau-nom.sh --appliquer      renomme (mv dans le même disque), journal des renommages
#   sh renommer-nouveau-nom.sh --retour [JOURNAL]   remet les anciens noms depuis un journal (le plus récent par défaut)
#
# Garanties : aucun écrasement (cible existante = ignoré et signalé) ; seulement mkdir / mv / rmdir de dossiers vides,
#   uniquement sous la racine du disque ; rien n'est supprimé ; $RECYCLE.BIN, System Volume Information, found.000 intacts ;
#   aucune écriture si un contrôle échoue (disque absent, monté en lecture seule, cible en double, caractère interdit NTFS).
# Variables : RACINE (défaut /var/media/Nouveau nom), JOURNAL_DIR (défaut /storage/renommages-nouveau-nom).
# Avant --appliquer : ne rien lire depuis ce disque ; après : rescan ciblé (voir NOUVEAU-NOM-RENOMMAGE.md).
set -eu

RACINE=${RACINE:-/var/media/Nouveau nom}
JOURNAL_DIR=${JOURNAL_DIR:-/storage/renommages-nouveau-nom}
MODE=simuler
JSRC=""
while [ $# -gt 0 ]; do
  case "$1" in
    --simuler) MODE=simuler ;;
    --appliquer) MODE=appliquer ;;
    --retour) MODE=retour; if [ $# -gt 1 ]; then case "$2" in --*) ;; *) JSRC=$2; shift ;; esac; fi ;;
    *) echo "usage : $0 [--simuler | --appliquer | --retour [JOURNAL]]" >&2; exit 2 ;;
  esac
  shift
done

info() { printf '%s\n' "$*"; }
die()  { printf '!! %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- table des renommages (ancien|nouveau, relatifs à la racine)
table() {
cat <<'TABLE'
Dark.Matter.2024.S02E06.What.the.Universe.Is.Made.Of.2160p.ATVP.WEB-DL.DDP5.1.Atmos.DV.HDR10Plus.H.265-Kitsune.mkv|Dark Matter (2024)/Season 02/Dark Matter S02E06.mkv
Dark.Matter.2024.S02E07.The.Pyramid.2160p.ATVP.WEB-DL.DDP5.1.Atmos.DV.HDR10Plus.H.265-Kitsune.mkv|Dark Matter (2024)/Season 02/Dark Matter S02E07.mkv
Dark.Matter.2024.S02E08.The.Basic.Oneness.of.Everything.2160p.ATVP.WEB-DL.DDP5.1.Atmos.DV.HDR10Plus.H.265-Kitsune.mkv|Dark Matter (2024)/Season 02/Dark Matter S02E08.mkv
Dark.Matter.2024.S02E09.How.to.Build.the.Box.2160p.ATVP.WEB-DL.DDP5.1.Atmos.DV.HDR10Plus.H.265-Kitsune.mkv|Dark Matter (2024)/Season 02/Dark Matter S02E09.mkv
Dark.Matter.2024.S02E10.No.Quiet.Life.2160p.ATVP.WEB-DL.DDP5.1.Atmos.DV.HDR10Plus.H.265-Kitsune.mkv|Dark Matter (2024)/Season 02/Dark Matter S02E10.mkv
Greys.Anatomy.S23E01.FASTSUB.VOSTFR.1080p.WEB-DL.DDP5.1.H.264-TVPASSION.mkv|Grey's Anatomy (2005)/Season 23/Grey's Anatomy S23E01.mkv
Greys.Anatomy.S23E02.FASTSUB.VOSTFR.1080p.WEB-DL.DDP5.1.H.264-TVPASSION.mkv|Grey's Anatomy (2005)/Season 23/Grey's Anatomy S23E02.mkv
Greys.Anatomy.S23E03.FASTSUB.VOSTFR.1080p.WEB-DL.DDP5.1.H.264-TVPASSION.mkv|Grey's Anatomy (2005)/Season 23/Grey's Anatomy S23E03.mkv
Greys.Anatomy.S23E04.FASTSUB.VOSTFR.1080p.WEB-DL.DDP5.1.H.264-TVPASSION.mkv|Grey's Anatomy (2005)/Season 23/Grey's Anatomy S23E04.mkv
Greys.Anatomy.S23E05.FASTSUB.VOSTFR.1080p.WEB.EAC3.5.1.H264-PRZT.mkv|Grey's Anatomy (2005)/Season 23/Grey's Anatomy S23E05.mkv
Greys.Anatomy.S23E06.VOSTFR.FASTSUB.1080p.WEB.EAC3.5.1.H264-PRZT.mkv|Grey's Anatomy (2005)/Season 23/Grey's Anatomy S23E06.mkv
The Institute S02/the.institute.2025.s02e01.2160p.web.h265-cakes.mkv|The Institute (2025)/Season 02/The Institute S02E01.mkv
The Institute S02/the.institute.2025.s02e02.2160p.web.h265-cakes.mkv|The Institute (2025)/Season 02/The Institute S02E02.mkv
The Institute S02/the.institute.2025.s02e03.2160p.web.h265-cakes.mkv|The Institute (2025)/Season 02/The Institute S02E03.mkv
The Institute S02/the.institute.2025.s02e04.2160p.web.h265-cakes.mkv|The Institute (2025)/Season 02/The Institute S02E04.mkv
The Institute S02/the.institute.2025.s02e05.2160p.web.h265-cakes.mkv|The Institute (2025)/Season 02/The Institute S02E05.mkv
The Terminal List S1/The Terminal List (2022) S01E01 (2160p AMZN WEB-DL H265 HDR10+ DDP 5.1 English - HONE).mkv|The Terminal List (2022)/Season 01/The Terminal List S01E01.mkv
The Terminal List S1/The Terminal List (2022) S01E02 (2160p AMZN WEB-DL H265 HDR10+ DDP 5.1 English - HONE).mkv|The Terminal List (2022)/Season 01/The Terminal List S01E02.mkv
The Terminal List S1/The Terminal List (2022) S01E03 (2160p AMZN WEB-DL H265 HDR10+ DDP 5.1 English - HONE).mkv|The Terminal List (2022)/Season 01/The Terminal List S01E03.mkv
The Terminal List S1/The Terminal List (2022) S01E04 (2160p AMZN WEB-DL H265 HDR10+ DDP 5.1 English - HONE).mkv|The Terminal List (2022)/Season 01/The Terminal List S01E04.mkv
The Terminal List S1/The Terminal List (2022) S01E05 (2160p AMZN WEB-DL H265 HDR10+ DDP 5.1 English - HONE).mkv|The Terminal List (2022)/Season 01/The Terminal List S01E05.mkv
The Terminal List S1/The Terminal List (2022) S01E07 (2160p AMZN WEB-DL H265 HDR10+ DDP 5.1 English - HONE).mkv|The Terminal List (2022)/Season 01/The Terminal List S01E07.mkv
The Terminal List S1/The Terminal List (2022) S01E08 (2160p AMZN WEB-DL H265 HDR10+ DDP 5.1 English - HONE).mkv|The Terminal List (2022)/Season 01/The Terminal List S01E08.mkv
op - 1086-1155/One.Piece.E1086.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 21/One Piece S21E195.mkv
op - 1086-1155/One.Piece.E1087.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 21/One Piece S21E196.mkv
op - 1086-1155/One.Piece.E1088.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 21/One Piece S21E197.mkv
op - 1086-1155/One.Piece.E1089.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E01.mkv
op - 1086-1155/One.Piece.E1090.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E02.mkv
op - 1086-1155/One.Piece.E1091.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E03.mkv
op - 1086-1155/One.Piece.E1092.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E04.mkv
op - 1086-1155/One.Piece.E1093.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E05.mkv
op - 1086-1155/One.Piece.E1094.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E06.mkv
op - 1086-1155/One.Piece.E1095.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E07.mkv
op - 1086-1155/One.Piece.E1096.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E08.mkv
op - 1086-1155/One.Piece.E1097.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E09.mkv
op - 1086-1155/One.Piece.E1098.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E10.mkv
op - 1086-1155/One.Piece.E1099.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E11.mkv
op - 1086-1155/One.Piece.E1100.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E12.mkv
op - 1086-1155/One.Piece.E1101.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E13.mkv
op - 1086-1155/One.Piece.E1102.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E14.mkv
op - 1086-1155/One.Piece.E1103.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E15.mkv
op - 1086-1155/One.Piece.E1104.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E16.mkv
op - 1086-1155/One.Piece.E1105.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E17.mkv
op - 1086-1155/One.Piece.E1106.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E18.mkv
op - 1086-1155/One.Piece.E1107.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E19.mkv
op - 1086-1155/One.Piece.E1108.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E20.mkv
op - 1086-1155/One.Piece.E1109.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E21.mkv
op - 1086-1155/One.Piece.E1110.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E22.mkv
op - 1086-1155/One.Piece.E1111.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E23.mkv
op - 1086-1155/One.Piece.E1112.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E24.mkv
op - 1086-1155/One.Piece.E1113.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E25.mkv
op - 1086-1155/One.Piece.E1114.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E26.mkv
op - 1086-1155/One.Piece.E1115.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E27.mkv
op - 1086-1155/One.Piece.E1116.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E28.mkv
op - 1086-1155/One.Piece.E1117.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E29.mkv
op - 1086-1155/One.Piece.E1118.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E30.mkv
op - 1086-1155/One.Piece.E1119.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E31.mkv
op - 1086-1155/One.Piece.E1120.v2.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E32.mkv
op - 1086-1155/One.Piece.E1121.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E33.mkv
op - 1086-1155/One.Piece.E1122.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E34.mkv
op - 1086-1155/One.Piece.E1123.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E35.mkv
op - 1086-1155/One.Piece.E1124.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E36.mkv
op - 1086-1155/One.Piece.E1125.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E37.mkv
op - 1086-1155/One.Piece.E1126.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E38.mkv
op - 1086-1155/One.Piece.E1127.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E39.mkv
op - 1086-1155/One.Piece.E1128.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E40.mkv
op - 1086-1155/One.Piece.E1129.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E41.mkv
op - 1086-1155/One.Piece.E1130.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E42.mkv
op - 1086-1155/One.Piece.E1131.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E43.mkv
op - 1086-1155/One.Piece.E1132.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E44.mkv
op - 1086-1155/One.Piece.E1133.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E45.mkv
op - 1086-1155/One.Piece.E1134.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E46.mkv
op - 1086-1155/One.Piece.E1135.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E47.mkv
op - 1086-1155/One.Piece.E1136.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E48.mkv
op - 1086-1155/One.Piece.E1137.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E49.mkv
op - 1086-1155/One.Piece.E1138.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E50.mkv
op - 1086-1155/One.Piece.E1139.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E51.mkv
op - 1086-1155/One.Piece.E1140.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E52.mkv
op - 1086-1155/One.Piece.E1141.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E53.mkv
op - 1086-1155/One.Piece.E1142.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E54.mkv
op - 1086-1155/One.Piece.E1143.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E55.mkv
op - 1086-1155/One.Piece.E1144.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E56.mkv
op - 1086-1155/One.Piece.E1145.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E57.mkv
op - 1086-1155/One.Piece.E1146.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E58.mkv
op - 1086-1155/One.Piece.E1147.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E59.mkv
op - 1086-1155/One.Piece.E1148.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E60.mkv
op - 1086-1155/One.Piece.E1149.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E61.mkv
op - 1086-1155/One.Piece.E1150.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E62.mkv
op - 1086-1155/One.Piece.E1151.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E63.mkv
op - 1086-1155/One.Piece.E1152.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E64.mkv
op - 1086-1155/One.Piece.E1153.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E65.mkv
op - 1086-1155/One.Piece.E1154.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E66.mkv
op - 1086-1155/One.Piece.E1155.VOSTFR.1080p.WEBRiP.x265-KAF.mkv|One Piece (1999)/Season 22/One Piece S22E67.mkv
TABLE
}
TABLE=$(table)

# ---------------------------------------------------------------- contrôles communs
[ -d "$RACINE" ] || die "racine absente : $RACINE (disque débranché ?)"
if [ "${SANS_CONTROLE_MONTAGE:-}" != "1" ]; then
  LIGNE=$(grep -F " $(printf '%s' "$RACINE" | sed 's/ /\\040/g') " /proc/mounts || true)
  [ -n "$LIGNE" ] || die "$RACINE n'est pas un point de montage (disque non monté)"
  case "$LIGNE" in *" fuseblk "*|*" ntfs"*|*" exfat "*|*" vfat "*|*" ext4 "*) ;; *) die "système de fichiers inattendu : $LIGNE" ;; esac
  if [ "$MODE" != simuler ]; then
    case " $(printf '%s' "$LIGNE" | awk '{print $4}' | tr ',' ' ') " in *" rw "*) ;; *) die "disque monté en lecture seule" ;; esac
  fi
fi
cd "$RACINE"
DEV_RACINE=$(stat -c %d . 2>/dev/null || echo "")

# Nom sûr pour NTFS/exFAT : pas de \ : * ? " < > | ni de point/espace final, composante <= 255 caractères, pas de « .. », pas de chemin absolu
nom_sur() {
  case "$1" in /*|*..*|*'\'*|*:*|*'*'*|*'?'*|*'"'*|*'<'*|*'>'*|*'|'*|*.|*' ') return 1 ;; esac
  case "$1" in */.|*/' '|*./*|*' /'*) return 1 ;; esac
  [ "$(printf '%s' "$1" | awk -F/ '{m=0; for(i=1;i<=NF;i++) if (length($i)>m) m=length($i); print m}')" -le 255 ] || return 1
  return 0
}
dans_racine() { # chemin relatif sans « .. » : reste sous la racine
  case "$1" in ""|/*|../*|*/../*|*/..|..) return 1 ;; esac; return 0
}

mm() { # mv strictement sans écrasement ; $1 source $2 cible (relatifs à la racine)
  [ ! -e "$2" ] && [ ! -L "$2" ] || return 1
  mkdir -p "$(dirname "$2")"
  mv "$1" "$2"
}

vider_parents() { # rmdir des dossiers devenus vides (jamais autre chose), de $1 vers la racine
  d=$(dirname "$1")
  while [ "$d" != "." ] && [ "$d" != "/" ] && [ -n "$d" ]; do
    rmdir "$d" 2>/dev/null || break
    d=$(dirname "$d")
  done
}

# ---------------------------------------------------------------- retour arrière
if [ "$MODE" = retour ]; then
  if [ -z "$JSRC" ]; then JSRC=$(ls -1t "$JOURNAL_DIR"/journal-*.txt 2>/dev/null | head -n 1 || true); fi
  [ -n "$JSRC" ] && [ -f "$JSRC" ] || die "journal introuvable (dossier $JOURNAL_DIR)"
  info "RETOUR depuis $JSRC sur « $RACINE »"
  ok=0; ko=0
  while IFS='|' read -r nouveau ancien; do   # le journal stocke : nouveau|ancien
    [ -n "$nouveau" ] || continue
    case "$nouveau" in '#'*) continue ;; esac
    dans_racine "$nouveau" && dans_racine "$ancien" || { info "IGNORÉ (chemin hors racine) : $nouveau"; ko=$((ko+1)); continue; }
    if [ ! -e "$nouveau" ]; then info "ABSENT    : $nouveau"; ko=$((ko+1)); continue; fi
    if [ -e "$ancien" ]; then info "CONFLIT   : $ancien existe déjà (rien écrasé)"; ko=$((ko+1)); continue; fi
    mm "$nouveau" "$ancien" && { info "RETOUR    : $nouveau -> $ancien"; ok=$((ok+1)); vider_parents "$nouveau"; } || { info "ÉCHEC     : $nouveau"; ko=$((ko+1)); }
  done < "$JSRC"
  info "retour : $ok remis, $ko ignorés/échecs"
  [ "$ko" -eq 0 ] || exit 1
  exit 0
fi

# ---------------------------------------------------------------- pré-contrôles de la table
DOUBLES=$(printf '%s\n' "$TABLE" | awk -F'|' '{print $2}' | sort | uniq -d)
[ -z "$DOUBLES" ] || die "cibles en double dans la table : $DOUBLES"
N=0; DEJA=0; ABSENT=0; CONFLIT=0; PRET=0; BAD=0
PLAN=""
while IFS='|' read -r ancien nouveau; do
  [ -n "$ancien" ] || continue
  N=$((N+1))
  if ! dans_racine "$ancien" || ! dans_racine "$nouveau" || ! nom_sur "$nouveau"; then info "NOM INVALIDE : $nouveau"; BAD=$((BAD+1)); continue; fi
  if [ -e "$nouveau" ] && [ ! -e "$ancien" ]; then DEJA=$((DEJA+1)); continue; fi
  if [ ! -e "$ancien" ]; then info "ABSENT   : $ancien"; ABSENT=$((ABSENT+1)); continue; fi
  if [ -e "$nouveau" ]; then info "CONFLIT  : $nouveau existe déjà (source $ancien conservée)"; CONFLIT=$((CONFLIT+1)); continue; fi
  if [ -n "$DEV_RACINE" ] && [ "$(stat -c %d "$ancien" 2>/dev/null || echo x)" != "$DEV_RACINE" ]; then info "AUTRE DISQUE : $ancien"; BAD=$((BAD+1)); continue; fi
  PRET=$((PRET+1))
done <<EOT
$TABLE
EOT
info "table : $N entrées | à renommer $PRET | déjà faits $DEJA | absents $ABSENT | conflits $CONFLIT | invalides $BAD"

# fichiers vidéo présents sur le disque mais absents de la table (informatif ; corbeille et dossiers système ignorés)
HORSLISTE=$(find . -type f \( -iname '*.mkv' -o -iname '*.mp4' -o -iname '*.avi' -o -iname '*.m4v' -o -iname '*.ts' \) 2>/dev/null \
  | sed 's|^\./||' | grep -v -e '^\$RECYCLE\.BIN/' -e '^System Volume Information/' -e '^found\.[0-9]*/' \
  | while IFS= read -r f; do
      printf '%s\n' "$TABLE" | awk -F'|' -v f="$f" '$1==f || $2==f {t=1} END{exit t?0:1}' || printf '%s\n' "$f"
    done || true)
HORS=0
if [ -n "$HORSLISTE" ]; then
  HORS=$(printf '%s\n' "$HORSLISTE" | wc -l)
  printf '%s\n' "$HORSLISTE" | while IFS= read -r f; do info "HORS TABLE : $f (non touché)"; done
fi
info "vidéos hors table : $HORS"

if [ "$MODE" = simuler ]; then
  printf '%s\n' "$TABLE" | awk -F'|' '{printf "  %s\n    -> %s\n", $1, $2}'
  info "SIMULATION : rien n'a été modifié. Relancer avec --appliquer pour renommer."
  [ "$BAD" -eq 0 ] && [ "$ABSENT" -eq 0 ] || exit 1
  exit 0
fi

# ---------------------------------------------------------------- application
[ "$BAD" -eq 0 ] || die "noms invalides : abandon avant toute écriture"
[ "$PRET" -gt 0 ] || { info "rien à renommer"; exit 0; }
mkdir -p "$JOURNAL_DIR"
J="$JOURNAL_DIR/journal-$(date +%Y%m%d-%H%M%S).txt"
printf '# renommages « %s » (format : nouveau|ancien, relatifs à la racine)\n' "$RACINE" > "$J"
info "journal : $J"
ok=0; ko=0
while IFS='|' read -r ancien nouveau; do
  [ -n "$ancien" ] || continue
  [ -e "$ancien" ] && [ ! -e "$nouveau" ] || continue
  if mm "$ancien" "$nouveau"; then
    printf '%s|%s\n' "$nouveau" "$ancien" >> "$J"
    ok=$((ok+1))
  else
    info "ÉCHEC : $ancien"; ko=$((ko+1))
  fi
done <<EOT
$TABLE
EOT
# anciens dossiers devenus vides (rmdir ne supprime que du vide)
printf '%s\n' "$TABLE" | awk -F'|' '{print $1}' | while IFS= read -r a; do vider_parents "$a"; done
sync
info "terminé : $ok renommés, $ko échecs. Retour : sh $0 --retour $J"
[ "$ko" -eq 0 ] || exit 1
