#!/usr/bin/env bash
# Archive texte compressé du journal systemd (le journal lui-même est en RAM, Storage=volatile : il écrivait ~48 Mo/min sur le NVMe système).
# Appelé toutes les 5 min (media-journal-archive.timer) et à l'arrêt (media-journal-archive-arret.service).
# Sortie : /var/log/si-journal-archive/journal-AAAA-MM-JJ.log.zst (trames zstd concaténées : zstdcat / zstdgrep). Rétention : 30 jours.
# Curseur : /var/lib/media-journal-archive/curseur (perdu au redémarrage : le nouveau boot repart du début du journal en RAM).
# Retour arrière : voir plan/GUIDE-EXPLOITATION.md (§ 4 quater).
set -euo pipefail
export LC_ALL=C
D=/var/log/si-journal-archive; E=/var/lib/media-journal-archive
mkdir -p "$D" "$E"
CUR=$E/curseur
OUT=$D/journal-$(date +%F).log.zst
TMP=$(mktemp -p "$E" lot.XXXXXX); trap 'rm -f "$TMP"' EXIT
if [[ -s $CUR ]] && journalctl --cursor-file="$CUR" -o short-iso-precise --no-pager -q > "$TMP" 2>/dev/null; then :
else journalctl -b -o short-iso-precise --no-pager -q --cursor-file="$CUR" > "$TMP"; fi
if [[ -s $TMP ]]; then zstd -q -3 -c "$TMP" >> "$OUT"; fi
find "$D" -name 'journal-*.log.zst' -mtime +30 -delete
