#!/usr/bin/env bash
# disques-evenements-installer.sh : pose (ou retire) la réaction aux disques branchés ou retirés (disques-evenements-20261230).
# écrit le 30/12/2026 ; étape 1 posée sur accord du propriétaire (31/12/2026). Rien n'est posé sans --appliquer ; --simuler (défaut) dit ce qui serait fait.
#
#   --simuler                 (défaut) dit ce qui serait posé ; n'écrit rien
#   --appliquer               pose la règle udev, l'unité et la minuterie, prépare la racine de la vitrine (dossiers immuables) ;
#                             REFUSÉ si disques-evenements.py --verifier-pose ne reconnaît pas le pool tel que le registre l'attend
#   --racine-vitrine [--appliquer]  prépare SEULEMENT films/ et series/ de la vitrine (ni montage, ni unité, ni règle)
#   --vitrine ALIAS --appliquer   prépare les deux points de vitrine d'UN disque du registre : /srv/media/vitrine/{films,series}/ALIAS
# Relançable : ce qui est déjà juste (root:root, 0555, +i) est sauté ; sinon +i est levé, le dossier réglé, +i remis. Un trap remet +i
# sur un dossier parent laissé sans drapeau si le script s'arrête au milieu.
#
# RÈGLE DE LA VITRINE : sous films/ et series/, il n'y a QUE des points de disque (un dossier par alias du registre, vide). Le lecteur de
# la box (points_vitrine() de lib_commun, branche kodi-partage-disques) prend TOUT dossier qu'il y trouve : l'installeur n'y crée rien
# d'autre, et refuse un alias que le registre ne connaît pas.
#   --retour                  retire la règle, l'unité et la minuterie (copie datée d'abord) ; ne démonte RIEN, ne touche à aucun disque
#
# Choix du point de montage vide NON INSCRIPTIBLE (demande de la session de la box, 30/12) : chattr +i sur chaque dossier sous-jacent,
# comme /srv/media/trident et /mnt/media/hdd-wd6t depuis le 23/12, plus des droits 0555 root:root. Pourquoi +i et pas seulement 000 :
# root ignore les droits ; seul le drapeau immuable empêche AUSSI une tâche lancée en root d'écrire sur le disque système quand le disque
# est absent. Un montage de liaison PAR-DESSUS un dossier immuable reste possible ; disque absent, le dossier reste vide et en lecture.
# Le point reste TOTALEMENT VIDE (aucun fichier, même caché) : Radarr et Sonarr ne sautent l'analyse d'un titre absent que si sa racine
# est vide ou absente (DiskScanService.Scan, FolderEmpty compte les fichiers cachés). Le repère d'absence est tenu par
# disques-evenements.py HORS de la vitrine (/var/lib/media-disques/absents/<alias>). disques-evenements.py refuse de lier un point qui
# n'a pas le drapeau +i (lsattr).
#
# La racine /srv/media/vitrine est rendue « shared » (mount --bind sur elle-même, --make-rshared) pour que les liaisons posées
# dessous arrivent dans les conteneurs qui la montent en rslave (patch compose proposé : plan/disques-evenements-20261230/compose-vitrine.patch).
# Ordre de mise en service : voir plan/disques-evenements-20261230/FONCTIONNEMENT.md (veille seule, puis vitrine d'essai, puis indexation).
set -euo pipefail

PILE="${MEDIA_STACK_RACINE:-/srv/media-stack}"
VITRINE="${MEDIA_VITRINE:-/srv/media/vitrine}"
SAUVE="/var/lib/autre-service/sauvegardes/disques-evenements-$(date +%Y%m%d-%H%M%S)"
UDEV=/etc/udev/rules.d/99-media-disques.rules
UNITES=(media-disques-evenements.service media-disques-evenements.timer)
MODE=simuler
ALIAS=""
RACINE_SEULE=0
PARENT_SANS_I=""     # dossier dont +i a été levé : remis par le trap si le script s'arrête au milieu

remettre_i() {
  if [ -n "$PARENT_SANS_I" ] && [ -d "$PARENT_SANS_I" ]; then
    chattr +i "$PARENT_SANS_I" && echo "(trap) +i remis sur $PARENT_SANS_I" >&2 || echo "ATTENTION : +i NON remis sur $PARENT_SANS_I" >&2
  fi
}
trap remettre_i EXIT

while [ $# -gt 0 ]; do
  case "$1" in
    --simuler) MODE=simuler ;;
    --appliquer) [ "$MODE" = retour ] && { echo "--appliquer et --retour : l'un ou l'autre" >&2; exit 2; }; MODE=appliquer ;;
    --retour) MODE=retour ;;
    --vitrine) shift; ALIAS="${1:-}" ;;
    --racine-vitrine) RACINE_SEULE=1 ;;
    *) echo "option inconnue : $1 (voir l'en-tête du script)" >&2; exit 2 ;;
  esac
  shift
done
[ "$(id -u)" = 0 ] || [ "$MODE" = simuler ] || { echo "à lancer en root" >&2; exit 2; }
if [ -n "$ALIAS" ] && ! [[ "$ALIAS" =~ ^[a-z][a-z0-9-]{0,30}$ ]]; then
  echo "alias invalide : $ALIAS (celui du registre : minuscules, chiffres, tiret)" >&2; exit 2
fi

faire() {   # affiche la commande ; ne l'exécute qu'avec --appliquer ou --retour
  if [ "$MODE" = simuler ]; then printf '[simulation] %s\n' "$*"; else printf 'FAIT  %s\n' "$*"; "$@"; fi
}

immuable() { lsattr -d "$1" 2>/dev/null | awk '{print $1}' | grep -q i; }

regler_dossier() {   # root:root 0555 +i ; sauté si déjà juste ; sinon +i levé, réglé, remis (relançable)
  local p="$1"
  if [ -d "$p" ] && immuable "$p" && [ "$(stat -c '%u:%g %a' "$p")" = "0:0 555" ]; then echo "$p : déjà prêt"; return 0; fi
  if [ -d "$p" ] && immuable "$p"; then faire chattr -i "$p"; fi
  faire chown root:root "$p"
  faire chmod 0555 "$p"
  faire chattr +i "$p"
}

point_vitrine() {   # dossier TOTALEMENT vide, 0555, immuable ; jamais sur un point déjà monté ; rien d'autre n'est créé
  local p="$1"
  if findmnt -rn "$p" >/dev/null 2>&1; then echo "$p est monté : laissé tel quel"; return 0; fi
  if [ -d "$p" ] && [ -n "$(ls -A "$p" 2>/dev/null)" ]; then
    echo "REFUS : $p n'est pas vide (rien n'est déplacé ni effacé ; un point de vitrine ne contient RIEN, même caché)" >&2; return 1
  fi
  local parent; parent="$(dirname "$p")"
  if [ ! -d "$parent" ]; then
    echo "REFUS : $parent n'existe pas : préparer d'abord la racine ($0 --racine-vitrine --appliquer)" >&2; return 1
  fi
  if [ ! -d "$p" ]; then
    local leve=0
    if immuable "$parent"; then
      leve=1
      [ "$MODE" = simuler ] || PARENT_SANS_I="$parent"
      faire chattr -i "$parent"          # le parent (films/ ou series/) est immuable : levé le temps du mkdir, remis par le trap au besoin
    fi
    faire mkdir "$p"
    if [ "$leve" = 1 ]; then
      faire chattr +i "$parent"
      PARENT_SANS_I=""
    fi
  fi
  regler_dossier "$p"
}

alias_du_registre() {   # l'alias doit être celui d'un disque de contenu du registre (lecture seule)
  python3 -I - "$PILE/scripts" "$1" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import disques as D
t, d = D.par_alias(D.lire(strict=True), sys.argv[2])
sys.exit(0 if t == "disque" and d.get("role") == "bibliotheque-perso" and d.get("lieu") == "station" else 1)
PY
}

preparer_racine() {   # films/ et series/ : rien d'autre n'est créé sous la vitrine
  for g in films series; do
    [ -d "$VITRINE/$g" ] || faire mkdir -p "$VITRINE/$g"
    regler_dossier "$VITRINE/$g"      # rien ne s'écrit à côté des points de vitrine
  done
}

controle_unites() {
  bash -n "$0"
  python3 -I -m py_compile "$PILE/scripts/disques-evenements.py"
  if command -v systemd-analyze >/dev/null 2>&1; then
    systemd-analyze verify "$PILE/scripts/media-disques-evenements.service" "$PILE/scripts/media-disques-evenements.timer" 2>&1 \
      | grep -v 'media-notifier-echec\|media-disques-veille' || true
  fi
  udevadm verify "$PILE/scripts/99-media-disques.rules" 2>/dev/null || echo "(udevadm verify indisponible : règle relue à la main)"
}

case "$MODE" in
  simuler|appliquer)
    if [ -n "$ALIAS" ]; then
      if ! alias_du_registre "$ALIAS"; then
        echo "REFUS : « $ALIAS » n'est pas l'alias d'un disque de contenu du registre : rien n'est créé sous la vitrine" >&2; exit 1
      fi
      for g in films series; do point_vitrine "$VITRINE/$g/$ALIAS"; done
      echo "Points de vitrine de « $ALIAS » prêts. La liaison elle-même est posée par disques-evenements.py, si le registre la valide."
      exit 0
    fi
    if [ "$RACINE_SEULE" = 1 ]; then
      preparer_racine
      echo "Racine de la vitrine prête (films/, series/) ; ni montage, ni unité posés."
      exit 0
    fi
    controle_unites
    # garde-fou de première pose : un pool mal reconnu mettrait toute la pile en quarantaine
    if python3 -I "$PILE/scripts/disques-evenements.py" --verifier-pose; then
      echo "contrôle de première pose : pool reconnu"
    elif [ "$MODE" = appliquer ]; then
      echo "REFUS : le pool n'est pas reconnu tel que le registre l'attend (voir ci-dessus) : rien n'est posé" >&2; exit 1
    else
      echo "[simulation] --appliquer serait REFUSÉ : pool mal reconnu (voir ci-dessus)"
    fi
    faire mkdir -p "$SAUVE"
    for f in "$UDEV" "${UNITES[@]/#//etc/systemd/system/}"; do
      [ -e "$f" ] && faire cp -a "$f" "$SAUVE/" || true
    done
    # racine de la vitrine : deux dossiers immuables, racine partagée pour la propagation
    preparer_racine
    if ! findmnt -rn "$VITRINE" >/dev/null 2>&1; then
      faire mount --bind "$VITRINE" "$VITRINE"
    fi
    faire mount --make-rshared "$VITRINE"
    echo "(la liaison de la racine ne survit pas à un redémarrage : D-E3, réglée par l'étape 2 : scripts/vitrine-etape2-installer.sh,"
    echo " unité media-vitrine-liaison.service ; non posée ici)"
    faire install -m 0644 "$PILE/scripts/99-media-disques.rules" "$UDEV"
    for u in "${UNITES[@]}"; do faire install -m 0644 "$PILE/scripts/$u" "/etc/systemd/system/$u"; done
    faire systemctl daemon-reload
    faire udevadm control --reload
    faire systemctl enable --now media-disques-evenements.timer
    echo "Contrôle : systemctl list-timers media-disques-evenements.timer ; python3 -I $PILE/scripts/disques-evenements.py --etat"
    echo "Retour : $0 --retour"
    ;;
  retour)
    faire mkdir -p "$SAUVE"
    faire systemctl disable --now media-disques-evenements.timer || true
    for f in "$UDEV" "${UNITES[@]/#//etc/systemd/system/}"; do
      if [ -e "$f" ]; then faire cp -a "$f" "$SAUVE/"; faire rm -f "$f"; fi
    done
    faire systemctl daemon-reload
    faire udevadm control --reload
    echo "Retiré. Les liaisons de la vitrine, les quarantaines et l'état (/var/lib/media-disques/evenements) restent tels quels :"
    echo "rien n'est démonté ni effacé. Copies : $SAUVE"
    ;;
esac
