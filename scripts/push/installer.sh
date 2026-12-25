#!/bin/bash
# push-20261225 : pose de l'envoi des notifications de l'application (media-push-envoi : minuterie toutes les 2 min, déclenchement sur
# demande d'essai depuis la page). Tant qu'aucun téléphone n'a activé les notifications, chaque passe ne contacte personne.
#   --simuler (défaut) : dit ce qui serait posé, vérifie la syntaxe ; n'écrit rien.
#   --appliquer        : copies d'avant, dossiers, unités et bac à sable, minuterie et surveillance activées. Exige la clé d'envoi
#                        (scripts/push/push-cles.py --appliquer --origine <adresse HTTPS de l'application>).
#   --retour           : minuterie et surveillance arrêtées et retirées ; abonnements, file et clé laissés en place (rien ne part sans la minuterie).
set -euo pipefail
MODE=${1:---simuler}
S=/srv/media-stack/scripts/push
E=/etc/systemd/system
B=/var/lib/autre-service/sauvegardes/ia-autour-20261225/push
D=/srv/media-stack/config/demandes/data/push
U=media-push-envoi
case "$MODE" in
  --simuler)
    echo "poserait : $E/$U.service, $E/$U.timer, $E/$U.path, $E/$U.service.d/durcissement-push-20261225.conf"
    echo "poserait : dossiers $D/abonnements et $D/essais (media, 700), /var/lib/media-push (root, 700)"
    systemd-analyze verify $S/$U.service $S/$U.timer $S/$U.path 2>&1 | grep -v "^$" || true
    for f in $S/*.py; do python3 -I -m py_compile "$f" && echo "syntaxe ok : $(basename "$f")"; done
    rm -rf $S/__pycache__
    python3 -I $S/push-cles.py --simuler ;;
  --appliquer)
    [[ -s /srv/media-stack/secrets/push-vapid.json ]] || { echo "clé d'envoi absente : lancer d'abord push-cles.py --appliquer --origine <adresse HTTPS>"; exit 1; }
    mkdir -p -m 700 $B/avant-pose
    for x in service timer path; do [[ -e $E/$U.$x ]] && cp -p $E/$U.$x $B/avant-pose/ || true; done
    [[ -d $E/$U.service.d ]] && cp -rp $E/$U.service.d $B/avant-pose/ || true
    install -d -m 700 -o media -g media $D $D/abonnements $D/essais $D/essais-derniers
    install -d -m 700 /var/lib/media-push
    install -m 644 $S/$U.service $S/$U.timer $S/$U.path $E/
    install -d $E/$U.service.d
    install -m 644 $S/$U.service.d/*.conf $E/$U.service.d/
    systemctl daemon-reload
    systemctl enable --now $U.timer $U.path
    systemctl start $U.service
    systemctl list-timers "$U.timer" --no-pager ;;
  --retour)
    systemctl disable --now $U.timer $U.path 2>/dev/null || true
    rm -f $E/$U.service $E/$U.timer $E/$U.path
    rm -rf $E/$U.service.d
    systemctl daemon-reload
    echo "envoi retiré ; abonnements ($D), file (/var/lib/media-push) et clé laissés en place" ;;
  *) echo "usage : $0 [--simuler|--appliquer|--retour]"; exit 2 ;;
esac
