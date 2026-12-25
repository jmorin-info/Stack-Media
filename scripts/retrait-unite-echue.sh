#!/usr/bin/env bash
# retrait-unite-echue.sh : désactive et archive une unité media-* dont la minuterie à date fixe est échue (comme media-v1-13-controle le 22/12/2026).
# Suite de l'audit des automatisations du 22/12/2026 (§ 5 point 1, accord de jmorin). Lancé par une minuterie à passage unique (media-<x>-retrait).
#   --simuler  UNITE DERNIERE [PROGRAMMEUR]   affiche ce qui serait fait, n'écrit rien
#   --appliquer UNITE DERNIERE [PROGRAMMEUR]  attend la fin d'un passage en cours, vérifie que le dernier passage a eu lieu (LastTrigger >= DERNIERE),
#                                             copie les unités dans /var/lib/autre-service/sauvegardes/retrait-UNITE-AAAAMMJJ-HHMMSS/, disable --now,
#                                             retire les fichiers de /etc/systemd/system, git mv de scripts/ vers scripts/archives/2026-12-22-audit/unites-echues/
#                                             (commit de ces seuls chemins), daemon-reload, ntfy. PROGRAMMEUR (facultatif) : unité de retrait à archiver
#                                             de la même façon à la fin (sa minuterie est elle aussi à date fixe : sinon elle deviendrait « échue »).
#   --retour   UNITE SAUVEGARDE              remet les fichiers de la sauvegarde dans /etc et scripts/, daemon-reload, enable --now de la minuterie.
# Exemple : retrait-unite-echue.sh --appliquer media-greys-saisons "2026-12-25 01:30" media-greys-retrait
set -euo pipefail
PILE=${RETRAIT_PILE:-/srv/media-stack}   # variables d'essai : RETRAIT_PILE (clone du dépôt), RETRAIT_PAS_NTFY, RETRAIT_ATTENTE_S
ETC=/etc/systemd/system
ARCH_REL=scripts/archives/2026-12-22-audit/unites-echues
MODE=${1:-}; U=${2:-}; ARG=${3:-}; PROG=${4:-}
case "$MODE" in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler|--appliquer UNITE DERNIERE [PROGRAMMEUR] | --retour UNITE SAUVEGARDE" >&2; exit 2;; esac
[[ $U =~ ^media-[a-z0-9-]+$ ]] || { echo "unité invalide : $U" >&2; exit 2; }
[[ -z $PROG || $PROG =~ ^media-[a-z0-9-]+$ ]] || { echo "programmeur invalide : $PROG" >&2; exit 2; }
log() { echo "$(date '+%F %T') $*"; }
notifier() {   # titre, message, priorité (le jeton reste dans lib_commun)
  [[ -z ${RETRAIT_PAS_NTFY:-} ]] || { log "ntfy (désactivée pour l'essai) : $1"; return 0; }
  python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import lib_commun as lc; lc.ntfy(sys.argv[2], sys.argv[3], priorite=int(sys.argv[4]), tags=["package"])' \
    /srv/media-stack/scripts "$1" "$2" "${3:-2}" >/dev/null 2>&1 || log "ntfy : non envoyée"
}
fichiers() {   # fichiers d'unité (et dossiers .d) de $1 sous le dossier $2
  local b; for b in "$2/$1.timer" "$2/$1.service" "$2/$1.timer.d" "$2/$1.service.d"; do [[ -e $b ]] && echo "$b"; done; return 0
}
archiver() {   # $1 = unité : copie, disable --now, retrait de /etc, git mv vers les archives
  local u=$1 f rel
  mkdir -p "$SAUV/$u/etc" "$SAUV/$u/scripts"
  for f in $(fichiers "$u" "$ETC"); do cp -a "$f" "$SAUV/$u/etc/"; done
  for f in $(fichiers "$u" "$PILE/scripts"); do cp -a "$f" "$SAUV/$u/scripts/"; done
  systemctl disable --now "$u.timer" 2>&1 | sed 's/^/  /' || true
  for f in $(fichiers "$u" "$ETC"); do rm -rf -- "$f"; log "retiré : $f"; done
  mkdir -p "$PILE/$ARCH_REL"
  for f in $(fichiers "$u" "$PILE/scripts"); do
    rel=${f#$PILE/}
    if [[ -n $(git -C "$PILE" ls-files -- "$rel") ]]; then
      git -C "$PILE" mv -k "$rel" "$ARCH_REL/" && CHEMINS+=("$rel" "$ARCH_REL/$(basename "$rel")")
    else mv "$f" "$PILE/$ARCH_REL/"; CHEMINS+=("$ARCH_REL/$(basename "$rel")"); fi
    log "archivé : $rel -> $ARCH_REL/"
  done
}

if [[ $MODE == --retour ]]; then
  S=$ARG; [[ -d $S/$U/etc ]] || { echo "sauvegarde introuvable : $S/$U" >&2; exit 2; }
  cp -a "$S/$U/etc/." "$ETC/"; cp -a "$S/$U/scripts/." "$PILE/scripts/"
  systemctl daemon-reload; systemctl enable --now "$U.timer"
  log "retour fait : $U remise en place (fichiers d'archive laissés dans $ARCH_REL : à retirer par git rm si besoin)"; exit 0
fi

DERNIERE=$ARG; lim=$(date -d "$DERNIERE" +%s) || { echo "date invalide : $DERNIERE" >&2; exit 2; }
[[ -f $ETC/$U.timer ]] || { log "rien à faire : $ETC/$U.timer absent (déjà retirée ?)"; exit 0; }

if [[ $MODE == --simuler ]]; then
  echo "== simulation (rien n'est écrit) : retrait de $U, dernier passage attendu $DERNIERE"
  echo "minuterie : $(systemctl is-enabled "$U.timer" 2>/dev/null || true) ; dernier déclenchement : $(systemctl show "$U.timer" -p LastTriggerUSec --value)"
  echo "fichiers /etc : $(fichiers "$U" "$ETC" | tr '\n' ' ')"; echo "fichiers scripts/ -> $ARCH_REL : $(fichiers "$U" "$PILE/scripts" | tr '\n' ' ')"
  [[ -n $PROG ]] && echo "puis la même chose pour $PROG : $(fichiers "$PROG" "$ETC" | tr '\n' ' ')"
  exit 0
fi

# --appliquer : laisser démarrer un éventuel passage de rattrapage (Persistent=true au démarrage), puis attendre sa fin (2 h au plus)
sleep "${RETRAIT_ATTENTE_S:-120}"
for _ in $(seq 1 240); do systemctl is-active --quiet "$U.service" || break; sleep 30; done
if systemctl is-active --quiet "$U.service"; then
  log "REFUS : $U.service tourne encore après 2 h ; rien n'est retiré"; notifier "Retrait de $U reporté" "Le passage de $U tourne encore : retrait non fait. Relancer : systemctl start ${PROG:-…}.service" 3; exit 1
fi
der=$(systemctl show "$U.timer" -p LastTriggerUSec --value); der_s=$(date -d "$der" +%s 2>/dev/null || echo 0)
if (( der_s < lim )); then
  log "REFUS : le dernier passage ($DERNIERE) n'a pas eu lieu (dernier déclenchement : ${der:-aucun}) ; rien n'est retiré"
  notifier "Retrait de $U reporté" "Le passage du $DERNIERE n'a pas eu lieu : $U est gardée. Relancer : systemctl start ${PROG:-…}.service" 3; exit 1
fi
SAUV=/var/lib/autre-service/sauvegardes/retrait-$U-$(date +%Y%m%d-%H%M%S); mkdir -p "$SAUV"; chmod 700 "$SAUV"
exec > >(tee -a "$SAUV/journal.log") 2>&1   # le journal systemd ne garde pas les messages d'information (LogLevelMax=notice)
CHEMINS=()
res=$(systemctl show "$U.service" -p Result --value)
log "== retrait de $U (dernier passage $der, résultat $res ; sauvegarde $SAUV)"
archiver "$U"
[[ -n $PROG ]] && archiver "$PROG"
printf '| `unites-echues/` | `%s` | retirée automatiquement le %s (dernier passage %s, résultat %s) ; copie : `%s` |\n' "$U.{timer,service}" "$(date '+%d/%m/%Y %H:%M')" "$der" "$res" "$SAUV" >> "$PILE/scripts/archives/2026-12-22-audit/LISEZMOI.md"
CHEMINS+=(scripts/archives/2026-12-22-audit/LISEZMOI.md)
# coherence-20261225 : le rechargement de systemd est fait À LA FIN, et en différé quand l'unité de retrait s'archive elle-même : recharger
# pendant qu'elle tourne lui retire ses réglages (TimeoutStartSec=3h -> délai par défaut, déjà dépassé) et systemd la tue (échec du 25/12 04:02).
recharger() {
  if [[ -n $PROG ]]; then
    systemd-run --quiet --collect --on-active=90 --unit="retrait-recharge-$(date +%s)" /bin/sh -c \
      "systemctl daemon-reload; systemctl reset-failed $U.service $U.timer $PROG.service $PROG.timer 2>/dev/null || true" \
      || { log "rechargement différé impossible : rechargement immédiat"; systemctl daemon-reload; }
    log "rechargement de systemd programmé dans 90 s (après la fin de $PROG)"
  else
    systemctl daemon-reload; systemctl reset-failed "$U.service" "$U.timer" 2>/dev/null || true
  fi
}
if git -C "$PILE" commit -q -m "Retrait programmé de $U (minuterie à date fixe échue) : désactivée, retirée de /etc, archivée dans $ARCH_REL

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" -- "${CHEMINS[@]}" 2>&1; then log "commit fait"; else log "commit non fait (chemins laissés indexés)"; fi
notifier "$U retirée" "Minuterie échue (dernier passage $der, résultat $res) : désactivée et archivée ($ARCH_REL). Retour : $PILE/scripts/retrait-unite-echue.sh --retour $U $SAUV" 2
log "fait"
recharger
