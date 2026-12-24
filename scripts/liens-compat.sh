#!/usr/bin/env bash
# socle-20261224 (constat 3) : déclare les liens de compatibilité du déplacement vers le WD (/data/library et config/samba/library)
# dans /etc/tmpfiles.d, pour qu'ils soient recréés à chaque démarrage. Source versionnée : scripts/media-liens-compat.tmpfiles.conf.
#   --simuler   : dit ce qui serait fait (fichier installé ou non, identique ou non, liens présents) ; n'écrit rien
#   --appliquer : copie datée de l'ancien fichier s'il existe, installe le fichier (644), puis systemd-tmpfiles --create sur CE fichier seul
#                 (type L : un lien déjà présent n'est jamais remplacé) ; contrôle les deux liens
#   --retour    : retire /etc/tmpfiles.d/media-liens-compat.conf (remet la copie d'avant s'il y en avait une) ; les liens restent en place
set -euo pipefail
PILE=/srv/media-stack
SRC=$PILE/scripts/media-liens-compat.tmpfiles.conf
DST=/etc/tmpfiles.d/media-liens-compat.conf
SAUV=/var/lib/autre-service/sauvegardes/socle-20261224/etc
LIENS=("/data/library|/srv/media/library" "$PILE/config/samba/library|/srv-media")

controler() {
  local l c rc=0
  for l in "${LIENS[@]}"; do
    c=$(readlink "${l%%|*}" 2>/dev/null || true)
    if [[ $c == "${l##*|}" ]]; then echo "  lien OK : ${l%%|*} -> $c"; else echo "  lien ABSENT ou différent : ${l%%|*} (lu : ${c:-rien}, attendu ${l##*|})"; rc=1; fi
  done
  return $rc
}

case "${1:-}" in
  --simuler)
    if [[ ! -f $DST ]]; then echo "[simulation] $DST absent : serait installé depuis $SRC"
    elif cmp -s "$SRC" "$DST"; then echo "[simulation] $DST déjà identique au dépôt"
    else echo "[simulation] $DST différent du dépôt : serait remplacé (copie d'avant sous $SAUV)"; fi
    controler || true ;;
  --appliquer)
    mkdir -p "$SAUV"
    if [[ -f $DST ]] && ! cmp -s "$SRC" "$DST"; then cp -p "$DST" "$SAUV/media-liens-compat.conf.avant-$(date +%Y%m%d-%H%M%S)"; fi
    install -m 644 -o root -g root "$SRC" "$DST"
    systemd-tmpfiles --create "$DST"
    cmp -s "$SRC" "$DST" && echo "installé : $DST (identique au dépôt)"
    controler ;;
  --retour)
    a=$(ls -1t "$SAUV"/media-liens-compat.conf.avant-* 2>/dev/null | head -1 || true)
    if [[ -n $a ]]; then install -m 644 "$a" "$DST"; echo "remis : $a -> $DST"; else rm -f "$DST"; echo "retiré : $DST (les liens restent en place)"; fi ;;
  *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2 ;;
esac
