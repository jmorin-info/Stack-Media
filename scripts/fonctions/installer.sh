#!/bin/bash
# fonctions-20261225 : pose de media-fonctions-calcul (06:35 et 17:25, et à chaque décision « À voir ensemble » : media-fonctions-ensemble.path) : relevé local de Radarr/Sonarr puis calcul des données des fonctions de la page.
#   --simuler (défaut) : dit ce qui serait posé, vérifie la syntaxe des unités et des scripts ; n'écrit rien.
#   --appliquer        : copies d'avant, pose de l'unité et du bac à sable, dossiers, minuterie activée (pas de passage immédiat :
#                        le premier passage est celui de la minuterie, ou à la main : systemctl start media-fonctions-calcul.service).
#   --retour           : minuterie arrêtée et retirée, sorties et relevé mis de côté (rien de jmorin n'est touché).
set -euo pipefail
MODE=${1:---simuler}
S=/srv/media-stack/scripts/fonctions
E=/etc/systemd/system
B=/var/lib/autre-service/sauvegardes/fonctions-20261225
SORTIE=/srv/media-stack/config/demandes/data/fonctions
U=media-fonctions-calcul
P=media-fonctions-ensemble
DEC=/srv/media-stack/config/demandes/data/ensemble/decisions
LOT=/srv/media-stack/config/demandes/data/vus-lot/decisions
case "$MODE" in
  --simuler)
    echo "poserait : $E/$U.service, $E/$U.timer, $E/$U.service.d/durcissement-fonctions-20261225.conf, $E/$P.path ; dossiers $SORTIE, $DEC et $LOT (media, 755) et /var/lib/media-fonctions"
    systemd-analyze verify "$S/$U.service" "$S/$U.timer" "$S/$P.path" "$S/media-episodes-fr.service" 2>&1 | grep -v "^$" || true
    for f in "$S"/*.py; do python3 -I -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$f" && echo "syntaxe ok : $(basename "$f")"; done ;;
  --appliquer)
    AV="$B/avant-pose-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$AV"
    for x in "$U.service" "$U.timer" "$P.path"; do [[ -e "$E/$x" ]] && cp -p "$E/$x" "$AV/" || true; done
    install -d -m 755 -o media -g media "$SORTIE"
    install -d -m 755 -o media -g media "$(dirname "$DEC")" "$DEC" "$(dirname "$LOT")" "$LOT"
    install -d -m 750 /var/lib/media-fonctions
    install -m 644 "$S/$U.service" "$S/$U.timer" "$S/$P.path" "$S/media-episodes-fr.service" "$E/"   # vague 3, lot 7 : relevé de nuit lancé par le drop-in episodes-fr
    install -d "$E/$U.service.d"
    install -m 644 "$S/$U.service.d/"*.conf "$E/$U.service.d/"
    systemctl daemon-reload
    systemctl enable "$U.timer"
    systemctl start "$U.timer"
    systemctl enable --now "$P.path"
    systemctl list-timers "$U.timer" --no-pager
    systemctl is-active "$P.path" ;;
  --retour)
    systemctl disable --now "$U.timer" "$P.path" 2>/dev/null || true
    rm -f "$E/$U.service" "$E/$U.timer" "$E/$P.path" "$E/media-episodes-fr.service"
    rm -rf "$E/$U.service.d"
    systemctl daemon-reload
    python3 -I "$S/fonctions.py" --retour || true
    python3 -I "$S/releve.py" --retour || true
    python3 -I "$S/images.py" --retour || true
    python3 -I "$S/episodes_fr.py" --retour || true
    python3 -I "$S/vus_anciens.py" --retour || true
    python3 -I "$S/fel.py" --retour || true        # lot E (30/12/2026)
    python3 -I "$S/paquets.py" --retour || true    # lot F (30/12/2026)
    echo "minuterie retirée ; sorties mises de côté sous $B/retour/" ;;
  *) echo "usage : $0 [--simuler|--appliquer|--retour]"; exit 2 ;;
esac
