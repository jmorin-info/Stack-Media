#!/usr/bin/env bash
# liens-veille-pose.sh (socle-suite-20261224, partie C) : pose / retire la veille des liens AllDebrid (drop-in de media-rapatriement-surveiller).
# usage : liens-veille-pose.sh --simuler | --appliquer | --retour
set -euo pipefail
S=/srv/media-stack/scripts
U=media-rapatriement-surveiller.service
NOM=60-liens-veille-socle-suite-20261224.conf
SRC=$S/$U.d/$NOM
DST=/etc/systemd/system/$U.d/$NOM
SAUV=/var/lib/autre-service/sauvegardes/socle-suite-20261224/liens-veille
case "${1:-}" in
  --simuler)
    echo "poserait $DST (copie de $SRC) puis daemon-reload ; installé : $([[ -f $DST ]] && echo oui || echo non)"
    bash -n "$0" ;;
  --appliquer)
    mkdir -p "$SAUV"; [[ -f $DST ]] && cp -p "$DST" "$SAUV/$NOM.avant-$(date +%Y%m%d-%H%M%S)"
    install -m 644 "$SRC" "$DST"; systemctl daemon-reload
    cmp -s "$SRC" "$DST" && systemctl show "$U" -p ExecStartPost --value | grep -q liens-veille.py && echo "posé et vérifié"
    echo "unités media-* en échec : $(systemctl list-units 'media-*' --state=failed --no-legend | wc -l)" ;;
  --retour)
    rm -f "$DST"; systemctl daemon-reload
    /usr/bin/python3 -I $S/liens-veille.py --retour
    echo "retiré ; unités media-* en échec : $(systemctl list-units 'media-*' --state=failed --no-legend | wc -l)" ;;
  *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2 ;;
esac
