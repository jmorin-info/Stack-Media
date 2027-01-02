#!/usr/bin/env bash
# vitrine-etape2-installer.sh : ÉTAPE 2 de la vitrine des disques (disques-evenements-20261230, décision du propriétaire du 02/01/2027, n°12).
# Rien n'est posé sans --appliquer ; --simuler (défaut) dit ce qui serait fait et ne change RIEN (lecture seule).
#
#   --simuler    (défaut) contrôles en lecture + la liste exacte de ce que --appliquer ferait, dans l'ordre
#   --appliquer  1. copie datée de tout ce qui va changer (sauvegardes/vitrine-etape2-<date>/)
#                2. unité media-vitrine-liaison.service (D-E3 : liaison de la racine de la vitrine + rshared AU DÉMARRAGE, avant docker)
#                   et unité media-disques-evenements.service remise à jour (ordre après la liaison)
#                3. partage Samba « disques » ajouté à config/samba/config.yml (lecture seule, compte kodi) s'il manque
#                4. recréation, UN à la fois, de porte, mobile-flux, demandes, bazarr, radarr, sonarr puis samba (le volume /srv/media/vitrine
#                   arrive en rslave) ; après chacun : conteneur sain, vitrine vue avec la bonne propagation, sinon ARRÊT (rien de plus n'est recréé)
#                5. contrôle final
#   --retour     remet le partage Samba et les deux unités d'avant (copie la plus ANCIENNE = celle d'avant tout changement, ou --sauvegarde DOSSIER) ; ne démonte RIEN ;
#                ne recrée AUCUN conteneur (le volume vide de la vitrine y reste, sans effet) : voir « RETOUR » dans plan/vitrine-etape2-20270102/CHOIX.md
#   --recreer    avec --retour seulement : recrée ensuite les sept conteneurs, APRÈS retour de compose.yaml à la version sans vitrine
#
# Préalables exigés (sinon REFUS avant toute écriture) : pose de la branche sur main (compose.yaml contient les sept volumes de la vitrine),
# étape 1 en service (minuterie active, racine montée, films/ et series/ immuables), aucune quarantaine en cours, aucun verrou
# (DEMANDES-VERROU, KODI-VERROU), les sept conteneurs sains. Ne lève aucune quarantaine, ne monte aucun disque, n'écrit nulle part dans
# /srv/media/vitrine, ne touche ni Radarr, ni Sonarr (pas de requête HTTP), ni Kodi, ni la box.
# Tous les chemins et toutes les commandes système se règlent par variables (essais HORS système) :
#   MEDIA_STACK_RACINE VITRINE_PROJET_DIR VITRINE_SAMBA MEDIA_VITRINE VITRINE_ETC VITRINE_SAUVEGARDES VITRINE_ETAT VITRINE_BIN (dossier d'où viennent systemctl, docker,
#   mount, mountpoint, findmnt, lsattr, systemd-analyze, udevadm ; défaut : le PATH normal).
set -euo pipefail

PILE="${MEDIA_STACK_RACINE:-/srv/media-stack}"
VITRINE="${MEDIA_VITRINE:-/srv/media/vitrine}"
ETC="${VITRINE_ETC:-/etc/systemd/system}"
SAUVEGARDES="${VITRINE_SAUVEGARDES:-/var/lib/autre-service/sauvegardes}"
ETAT="${VITRINE_ETAT:-/var/lib/media-disques}"
BIN="${VITRINE_BIN:-}"
PROJ="${VITRINE_PROJET_DIR:-$PILE}"     # dossier du projet compose (.env, config/, verrous) ; ne diffère de PILE que pour une simulation depuis une branche
SAMBA="${VITRINE_SAMBA:-$PROJ/config/samba/config.yml}"
PROJET=media
UNITE_L=media-vitrine-liaison.service
UNITE_E=media-disques-evenements.service
TIMER=media-disques-evenements.timer
# ordre de recréation : les moins visibles d'abord, samba (Kodi) en dernier et le plus court possible
SERVICES=(porte mobile-flux demandes bazarr radarr sonarr samba)
MODE=simuler
DOSSIER_SAUVE=""
RECREER=0
PAS_DE_PAUSE="${VITRINE_SANS_ATTENTE:-0}"

cmd() { if [ -n "$BIN" ]; then printf '%s/%s' "$BIN" "$1"; else printf '%s' "$1"; fi; }
SYSTEMCTL="$(cmd systemctl)"; DOCKER="$(cmd docker)"; MOUNTPOINT="$(cmd mountpoint)"; LSATTR="$(cmd lsattr)"; ANALYSE="$(cmd systemd-analyze)"

while [ $# -gt 0 ]; do
  case "$1" in
    --simuler) MODE=simuler ;;
    --appliquer) [ "$MODE" = retour ] && { echo "--appliquer et --retour : l'un ou l'autre" >&2; exit 2; }; MODE=appliquer ;;
    --retour) MODE=retour ;;
    --recreer) RECREER=1 ;;
    --sauvegarde) shift; DOSSIER_SAUVE="${1:-}" ;;
    *) echo "option inconnue : $1 (voir l'en-tête du script)" >&2; exit 2 ;;
  esac
  shift
done
[ "$RECREER" = 0 ] || [ "$MODE" = retour ] || { echo "--recreer ne va qu'avec --retour" >&2; exit 2; }
[ "$(id -u)" = 0 ] || [ "$MODE" = simuler ] || [ -n "$BIN" ] || { echo "à lancer en root" >&2; exit 2; }

faire() {   # affiche ; n'exécute qu'avec --appliquer ou --retour
  if [ "$MODE" = simuler ]; then printf '[simulation] %s\n' "$*"; else printf 'FAIT  %s\n' "$*"; "$@"; fi
}
BLOQ=0
refus() {   # --appliquer : arrêt net, rien n'est écrit ; --simuler : noté, la simulation continue pour montrer tout le déroulement
  if [ "$MODE" = simuler ]; then BLOQ=$((BLOQ + 1)); echo "BLOQUANT (--appliquer serait REFUSÉ) : $*" >&2; return 0; fi
  echo "REFUS : $*" >&2; exit 1
}
dc() { "$DOCKER" compose -p "$PROJET" --project-directory "$PROJ" -f "$PILE/compose.yaml" "$@"; }

immuable() { "$LSATTR" -d "$1" 2>/dev/null | awk '{print $1}' | grep -q i; }

# ------------------------------------------------------------------------------------------------ contrôles (lecture seule)
preconditions() {
  echo "== Contrôles (lecture seule)"
  bash -n "$0"
  if [ -f "$PILE/scripts/$UNITE_L" ] && command -v "$ANALYSE" >/dev/null 2>&1; then
    "$ANALYSE" verify "$PILE/scripts/$UNITE_L" 2>&1 | sed 's/^/   systemd-analyze : /' || true
  fi
  [ -f "$PILE/scripts/$UNITE_L" ] || refus "$PILE/scripts/$UNITE_L absent (branche pas posée)"
  local n; n="$(grep -cE 'source: /srv/media/vitrine([, ]|$)' "$PILE/compose.yaml" || true)"
  [ "$n" = 7 ] || refus "compose.yaml ne contient pas les 7 volumes de la vitrine ($n trouvés) : poser la branche sur main d'abord"
  echo "   compose.yaml : 7 volumes de vitrine"
  dc config --quiet || refus "compose.yaml invalide (docker compose config)"
  echo "   docker compose config : valide"
  "$SYSTEMCTL" is-active --quiet "$TIMER" || refus "étape 1 pas en service : $TIMER inactive"
  echo "   étape 1 : $TIMER active"
  "$MOUNTPOINT" -q "$VITRINE" || refus "étape 1 : $VITRINE n'est pas une liaison montée (D-E3 : à refaire à la main, voir RETOUR de l'étape 1)"
  for g in films series; do
    [ -d "$VITRINE/$g" ] || refus "étape 1 : $VITRINE/$g absent"
    immuable "$VITRINE/$g" || refus "étape 1 : $VITRINE/$g n'est pas immuable (+i)"
  done
  echo "   vitrine : racine montée, films/ et series/ immuables"
  local q; q="$(find "$ETAT" -maxdepth 1 -name 'quarantaine-*' ! -name '*.levee-*' 2>/dev/null | head -5 | tr '\n' ' ' || true)"
  [ -z "$q" ] || refus "quarantaine en cours ($q) : rien n'est recréé pendant une quarantaine ; la lever d'abord (jamais par ce script)"
  echo "   aucune quarantaine en cours"
  for v in DEMANDES-VERROU KODI-VERROU; do
    [ ! -e "$PROJ/$v" ] || refus "verrou $v pris : une autre session travaille sur la page ou la box"
  done
  echo "   aucun verrou (DEMANDES-VERROU, KODI-VERROU)"
  local s
  for s in "${SERVICES[@]}"; do
    case "$("$DOCKER" inspect -f '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' "media-$s" 2>/dev/null)" in
      "running healthy"|"running ") ;;
      *) refus "conteneur media-$s pas sain : rien n'est recréé" ;;
    esac
  done
  echo "   conteneurs sains : ${SERVICES[*]}"
  [ -f "$SAMBA" ] || refus "config Samba absente : $SAMBA"
}

partage_present() { grep -q '^  - name: disques$' "$SAMBA"; }

# ------------------------------------------------------------------------------------------------ pièces
copie_avant() {
  local d; d="$SAUVEGARDES/vitrine-etape2-$(date +%Y%m%d-%H%M%S)-$$"     # $$ : une relance dans la même seconde n'écrase jamais la copie d'avant
  SAUVE="$d"
  faire mkdir -p "$d"
  faire cp -a "$PILE/compose.yaml" "$d/compose.yaml"
  faire cp -a "$SAMBA" "$d/samba-config.yml"
  local f
  for f in "$UNITE_L" "$UNITE_E" "$TIMER"; do [ ! -e "$ETC/$f" ] || faire cp -a "$ETC/$f" "$d/$f"; done
  if [ "$MODE" = simuler ]; then
    echo "[simulation] écrire $d/mounts-avant.txt (docker inspect : montages et propagation des 7 conteneurs) et $d/RETOUR.txt"
  else
    local s
    for s in "${SERVICES[@]}"; do
      { echo "== media-$s"; "$DOCKER" inspect -f '{{range .Mounts}}{{.Destination}} {{.Propagation}} rw={{.RW}}{{"\n"}}{{end}}' "media-$s"; } >> "$d/mounts-avant.txt"
    done
    printf 'Retour de l etape 2 de la vitrine (%s) :\n  cd %s && bash scripts/vitrine-etape2-installer.sh --retour --sauvegarde %s\n  (ne demonte rien, ne recree aucun conteneur ; voir plan/vitrine-etape2-20270102/CHOIX.md, section RETOUR)\nCompose avant : %s/compose.yaml (git : revert du commit de la branche)\n' \
      "$(date '+%d/%m/%Y %H:%M')" "$PILE" "$d" "$d" > "$d/RETOUR.txt"
    echo "   copie : $d"
  fi
}

poser_unites() {
  faire install -m 0644 "$PILE/scripts/$UNITE_L" "$ETC/$UNITE_L"
  faire install -m 0644 "$PILE/scripts/$UNITE_E" "$ETC/$UNITE_E"
  faire "$SYSTEMCTL" daemon-reload
  # enable --now : la liaison est déjà là et déjà partagée ; l'unité le constate sans rien changer (mountpoint -q, make-rshared idempotent)
  faire "$SYSTEMCTL" enable --now "$UNITE_L"
}

poser_partage() {
  if partage_present; then echo "partage « disques » : déjà dans $SAMBA"; return 0; fi
  if [ "$MODE" = simuler ]; then echo "[simulation] ajouter le partage « disques » (lecture seule, compte kodi, chemin /srv-disques) à la fin de $SAMBA"; return 0; fi
  tail -c1 "$SAMBA" | od -An -c | grep -q '\\n' || printf '\n' >> "$SAMBA"
  cat >> "$SAMBA" <<'PARTAGE'
  # Disques de contenu (vitrine, étape 2, 02/01/2027) : un seul partage pour tous les nouveaux disques (smb://<station>/disques/films/<alias>/).
  - name: disques
    comment: Disques de contenu (vitrine), lecture seule
    path: /srv-disques
    browsable: yes
    readonly: yes
    guestok: no
    validusers: kodi
    veto: no
    options:
      - "follow symlinks = yes"
      - "wide links = yes"
PARTAGE
  echo "FAIT  partage « disques » ajouté à $SAMBA"
}

vitrine_vue() {   # le conteneur voit la vitrine, et en rslave (propagation relue par docker inspect)
  local s="$1" dest
  case "$s" in samba) dest=/srv-disques ;; radarr|sonarr|bazarr) dest=/data/disques ;; *) dest=/data/disques ;;
  esac
  local prop
  prop="$("$DOCKER" inspect -f '{{range .Mounts}}{{if eq .Source "'"$VITRINE"'"}}{{.Destination}} {{.Propagation}}{{end}}{{end}}' "media-$s" 2>/dev/null)"
  [ -n "$prop" ] || return 1
  case "$prop" in *rslave*) return 0 ;; *) return 1 ;; esac
}

attendre_sain() {
  local s="$1" i st
  for i in $(seq 1 60); do
    st="$("$DOCKER" inspect -f '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' "media-$s" 2>/dev/null || true)"
    case "$st" in "running healthy"|"running ") return 0 ;; esac
    [ "$PAS_DE_PAUSE" = 1 ] || sleep 5
  done
  return 1
}

recreer() {
  local s
  for s in "${SERVICES[@]}"; do
    faire dc up -d --no-deps "$s"
    if [ "$MODE" != simuler ]; then
      attendre_sain "$s" || { echo "ARRÊT : media-$s pas sain après recréation ; les suivants ne sont PAS recréés. Retour : voir $SAUVE/RETOUR.txt" >&2; exit 1; }
      vitrine_vue "$s" || { echo "ARRÊT : media-$s ne voit pas la vitrine en rslave ; les suivants ne sont PAS recréés." >&2; exit 1; }
      echo "   media-$s : sain, vitrine vue en rslave"
    fi
  done
}

controle_final() {
  "$MOUNTPOINT" -q "$VITRINE" || { echo "ALERTE : $VITRINE n'est plus une liaison" >&2; exit 1; }
  "$SYSTEMCTL" is-enabled --quiet "$UNITE_L" || { echo "ALERTE : $UNITE_L non activée" >&2; exit 1; }
  partage_present || { echo "ALERTE : partage disques absent de $SAMBA" >&2; exit 1; }
  echo "Contrôle final : liaison montée, $UNITE_L activée, partage disques présent, 7 conteneurs sains."
  echo "Suite (jamais faite ici) : sources Kodi smb://<station>/disques/ (session de la box), puis pour un premier disque : disques-evenements-installer.sh --vitrine ALIAS --appliquer, entrée « vitrine » du registre, dossier racine Radarr/Sonarr."
  echo "Retour : bash $0 --retour --sauvegarde $SAUVE"
}

# ------------------------------------------------------------------------------------------------ déroulement
SAUVE=""
case "$MODE" in
  simuler|appliquer)
    preconditions
    echo "== Ce qui est fait (ordre exact)"
    copie_avant
    poser_unites
    poser_partage
    recreer
    if [ "$MODE" = appliquer ]; then controle_final; else
      echo "[simulation] contrôle final, puis message du retour"
      [ "$BLOQ" = 0 ] || echo "BILAN : $BLOQ point(s) bloquant(s) : --appliquer serait REFUSÉ tant qu'ils durent."
      echo "Indisponibilité attendue : quelques secondes à une minute par service, un à la fois (porte, mobile-flux, demandes, bazarr, radarr, sonarr, samba). Kodi perd SMB le temps de la recréation de samba (lectures en cours coupées)."
      echo "--- recréations que docker compose annonce (--dry-run, rien n'est fait) :"
      dc --dry-run up -d --no-deps "${SERVICES[@]}" 2>&1 | grep -E 'Recreate$|Recreate ' | sed 's/^/   /' || true
    fi
    ;;
  retour)
    if [ -z "$DOSSIER_SAUVE" ]; then
      DOSSIER_SAUVE="$(ls -1d "$SAUVEGARDES"/vitrine-etape2-* 2>/dev/null | grep -v -- '-retour-' | sort | head -1 || true)"     # la PLUS ANCIENNE : celle d'avant tout changement

    fi
    [ -n "$DOSSIER_SAUVE" ] && [ -d "$DOSSIER_SAUVE" ] || refus "aucune copie « vitrine-etape2-* » sous $SAUVEGARDES (voir --sauvegarde DOSSIER)"
    echo "copie utilisée : $DOSSIER_SAUVE"
    SAUVE="$SAUVEGARDES/vitrine-etape2-retour-$(date +%Y%m%d-%H%M%S)"
    faire mkdir -p "$SAUVE"
    [ ! -e "$SAMBA" ] || faire cp -a "$SAMBA" "$SAUVE/samba-config.yml"
    [ ! -f "$DOSSIER_SAUVE/samba-config.yml" ] || faire cp -a "$DOSSIER_SAUVE/samba-config.yml" "$SAMBA"
    faire "$SYSTEMCTL" disable --now "$UNITE_L" || true
    faire rm -f "$ETC/$UNITE_L"
    if [ -f "$DOSSIER_SAUVE/$UNITE_E" ]; then faire cp -a "$DOSSIER_SAUVE/$UNITE_E" "$ETC/$UNITE_E"; fi
    faire "$SYSTEMCTL" daemon-reload
    echo "Retiré : unité de liaison, partage disques. La liaison de la vitrine reste montée (rien n'est démonté) ; les conteneurs gardent le volume vide."
    if [ "$RECREER" = 1 ]; then
      [ "$(grep -cE 'source: /srv/media/vitrine([, ]|$)' "$PILE/compose.yaml" || true)" = 0 ] || refus "compose.yaml contient encore la vitrine : le remettre d'abord (git revert du commit de la pose) ; rien n'est recréé"
      recreer
    else
      echo "Les conteneurs ne sont PAS recréés. Pour les recréer sans la vitrine : revert du commit dans compose.yaml, puis bash $0 --retour --recreer."
    fi
    ;;
esac
