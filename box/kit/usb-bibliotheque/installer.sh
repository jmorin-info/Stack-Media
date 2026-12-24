#!/usr/bin/env bash
# Installe le service usb-bibliotheque sur l'AM6B+ (par SSH, SSH_ASKPASS, secret jamais affiché).
#   --simuler            lecture seule : cible, état du service, disques présents (usb-bibliotheque.py simuler)
#   --appliquer          verrou KODI-VERROU, sauvegarde box + station, dépose script + unité, active le service
#   --retour             arrête et retire le service (les sources et lignes de base déjà enregistrées restent :
#                        usb-bibliotheque.py oublier LABEL pour les retirer ; sauvegardes dans /storage/backup-claude-*-usb/)
set -euo pipefail
MODE=${1:-}; [[ $MODE == --simuler || $MODE == --appliquer || $MODE == --retour ]] || { echo "usage : $0 --simuler|--appliquer|--retour" >&2; exit 2; }
PILE=/srv/media-stack; KIT=$PILE/plan/am6b/kit/usb-bibliotheque; VERROU=$PILE/KODI-VERROU
TS=$(date +%Y%m%d-%H%M%S); umask 077
H=$(grep -m1 '^COREELEC_HOST=' $PILE/secrets/media.env | cut -d= -f2-)
T=$(mktemp -d /dev/shm/usb-inst.XXXX); POSSEDE=0
liberer() { [[ $POSSEDE == 1 ]] && rm -f "$VERROU"; rm -rf "$T"; }
trap liberer EXIT
grep -m1 '^COREELEC_PASSWORD=' $PILE/secrets/media.env | cut -d= -f2- | tr -d '\n' > $T/p
printf '#!/bin/sh\ncat %s/p\n' "$T" > $T/a; chmod 700 $T/a
rssh() { SSH_ASKPASS=$T/a SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts -o PubkeyAuthentication=no -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR root@$H "$@"; }
[[ $(rssh hostname) == CoreELEC ]] || { echo "hôte inattendu : arrêt" >&2; exit 1; }
rssh 'grep -q "^NAME=\"CoreELEC\"" /etc/os-release' || { echo "os-release non CoreELEC : arrêt" >&2; exit 1; }
prendre() {   # attend que le verrou n'existe plus, puis le crée atomiquement
  until ( set -o noclobber; echo "usb-auto $(date +%Y-%m-%dT%H:%M:%S)" > "$VERROU" ) 2>/dev/null; do sleep 5; done; POSSEDE=1
}
B=/storage/backup-claude-$TS-usb; D=/storage/.config/usb-bibliotheque; P=/storage/.kodi/userdata/profiles/home
case $MODE in
--simuler)
  rssh "systemctl is-active usb-bibliotheque 2>&1 | head -1; ls $D 2>&1; ls /var/media; [ -f $D/usb-bibliotheque.py ] && python3 $D/usb-bibliotheque.py simuler || true";;
--appliquer)
  python3 -I -m py_compile $KIT/usb-bibliotheque.py; rm -rf $KIT/__pycache__
  prendre
  rssh "set -e; mkdir -p $B $D; chmod 700 $B; cp -a $P/sources.xml $B/; sqlite3 $P/Database/MyVideos131.db \".backup $B/MyVideos131.db\"; ls $D > $B/avant-usb.txt; echo sauvegarde $B"
  mkdir -p $PILE/sauvegardes/kodi-$TS-usb; chmod 700 $PILE/sauvegardes/kodi-$TS-usb
  rssh "cd $B && tar -cf - sources.xml MyVideos131.db" | tar -xf - -C $PILE/sauvegardes/kodi-$TS-usb
  rssh "cat > $D/usb-bibliotheque.py.new && chmod 755 $D/usb-bibliotheque.py.new && mv -f $D/usb-bibliotheque.py.new $D/usb-bibliotheque.py" < $KIT/usb-bibliotheque.py
  rssh "cat > /storage/.config/system.d/usb-bibliotheque.service" < $KIT/usb-bibliotheque.service
  rssh "python3 -m py_compile $D/usb-bibliotheque.py && rm -rf $D/__pycache__ && systemctl daemon-reload && systemctl enable --now usb-bibliotheque && sleep 2 && systemctl is-active usb-bibliotheque"
  # le service traite aussitôt les disques déjà branchés : on garde le verrou jusqu'à la fin de leur scan (15 min au plus)
  n=$(rssh "ls -1 /var/media | wc -l"); fin=$((SECONDS+900))
  while (( SECONDS < fin )); do
    f=$(rssh "grep -c 'scan terminé' /storage/.claude-usb-biblio.log 2>/dev/null || true")
    [[ ${f:-0} -ge $n ]] && break; sleep 10
  done
  rssh "tail -15 /storage/.claude-usb-biblio.log" | cut -c1-200
  echo "appliqué ; retour : $0 --retour (sauvegarde $B)";;
--retour)
  prendre
  rssh "systemctl disable --now usb-bibliotheque; rm -f /storage/.config/system.d/usb-bibliotheque.service; systemctl daemon-reload; rm -rf $D/usb-bibliotheque.py $D/__pycache__"
  echo "service retiré (état et sauvegardes conservés dans $D)";;
esac
