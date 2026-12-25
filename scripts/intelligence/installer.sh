#!/bin/bash
# intelligence-20261224 : pose des minuteries media-intelligence-* (superviseur 07:14, décisions toutes les 30 min, jour 06:05 et 17:05)
# et media-preparer-suite (06:20 et 16:20 : seule tâche qui demande quelque chose, par les voies existantes et leurs gardes).
#   --simuler (défaut) : dit ce qui serait posé, vérifie la syntaxe des unités ; n'écrit rien.
#   --appliquer        : copies d'avant, pose des unités et du bac à sable, dossiers de sortie, minuteries activées, premier passage de chaque tâche.
#   --retour           : minuteries arrêtées et retirées, sorties mises de côté (rien de jmorin n'est touché : ces tâches n'écrivent que leurs propres fichiers).
set -euo pipefail
MODE=${1:---simuler}
S=/srv/media-stack/scripts/intelligence
E=/etc/systemd/system
B=/var/lib/autre-service/sauvegardes/intelligence-20261224
SORTIE=/srv/media-stack/config/demandes/data/intelligence
UNITES="media-intelligence-superviseur media-intelligence-decisions media-intelligence-jour media-preparer-suite media-saison-suivante"
CHEMINS="media-intelligence-gouts"   # unités .path (pas de minuterie) : relancées quand la page dépose un geste
case "$MODE" in
  --simuler)
    for u in $UNITES; do echo "poserait : $E/$u.service, $E/$u.timer"; done
    for u in $CHEMINS; do echo "poserait : $E/$u.service, $E/$u.path"; done
    echo "poserait : $E/media-intelligence-.service.d/durcissement-intelligence-20261224.conf ; dossiers $SORTIE (media, 755) et /var/lib/media-intelligence"
    systemd-analyze verify $S/media-intelligence-*.service $S/media-intelligence-*.timer 2>&1 | grep -v "^$" || true
    for f in $S/*.py; do python3 -I -m py_compile "$f" && echo "syntaxe ok : $(basename "$f")"; done
    rm -rf $S/__pycache__ ;;
  --appliquer)
    mkdir -p $B/avant-pose
    for u in $UNITES; do for x in service timer; do [[ -e $E/$u.$x ]] && cp -p $E/$u.$x $B/avant-pose/ || true; done; done
    install -d -m 755 -o media -g media $SORTIE
    install -d -m 750 /var/lib/media-intelligence
    for u in $UNITES; do install -m 644 $S/$u.service $S/$u.timer $E/; done
    for u in $CHEMINS; do install -m 644 $S/$u.service $S/$u.path $E/; done
    install -d $E/media-intelligence-.service.d
    install -m 644 $S/media-intelligence-.service.d/*.conf $E/media-intelligence-.service.d/
    install -d $E/media-preparer-suite.service.d
    install -m 644 $S/media-preparer-suite.service.d/*.conf $E/media-preparer-suite.service.d/
    systemctl daemon-reload
    systemctl start media-intelligence-decisions.service
    systemctl start media-intelligence-jour.service
    systemctl start media-intelligence-superviseur.service
    # media-preparer-suite : pas de passage immédiat (premier passage à l'heure de sa minuterie, ou à la main)
    for u in $UNITES; do systemctl enable --now $u.timer; done
    for u in $CHEMINS; do systemctl start $u.service; systemctl enable --now $u.path; done
    systemctl list-timers 'media-intelligence-*' --no-pager ;;
  --retour)
    for u in $UNITES; do systemctl disable --now $u.timer 2>/dev/null || true; rm -f $E/$u.service $E/$u.timer; done
    for u in $CHEMINS; do systemctl disable --now $u.path 2>/dev/null || true; rm -f $E/$u.service $E/$u.path; done
    rm -rf $E/media-intelligence-.service.d $E/media-preparer-suite.service.d
    systemctl daemon-reload
    for p in superviseur journal-decisions anticiper usage recherche preparer-suite; do python3 -I $S/$p.py --retour || true; done
    echo "minuteries retirées ; sorties mises de côté sous $B/retour/" ;;
  *) echo "usage : $0 [--simuler|--appliquer|--retour]"; exit 2 ;;
esac
