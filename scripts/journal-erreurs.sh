#!/usr/bin/env bash
# journal-erreurs.sh (socle-20261224, constat 2 de la revue du 24/12) : remet les ERREURS des tâches dans le journal.
# Depuis le 22/12, media-.service.d/10-journal-sobre.conf (LogLevelMax=notice, commun aux unités media-*) écarte toute la sortie des scripts :
# systemd range la sortie standard ET la sortie d'erreur au niveau « info », filtré. Une tâche en échec ne laissait que « status=1/FAILURE »,
# alors que la notification d'échec renvoie à « journalctl -u … -n 50 ».
# Correctif (un drop-in par unité, nommé ci-dessous, appliqué APRÈS 10-journal-sobre.conf) :
#   StandardOutput=null       la sortie normale reste écartée (comme aujourd'hui : volume inchangé)
#   StandardError=journal     la sortie d'erreur va au journal…
#   SyslogLevel=notice        …au niveau « notice », que LogLevelMax=notice laisse passer (tracebacks Python, messages « >&2 » des scripts)
# Les lignes « Starting / Finished » de systemd restent écartées (niveau info).
# (Jusqu'au 25/12, exclues : les unités dont un ExecCondition/ExecStart écrivait des lignes « <N> » sur la SORTIE STANDARD (garde des disques,
# 40-disques-20261223.conf : « <5>garde … tâche sautée ») : StandardOutput=null les ferait disparaître. Les y ajouter seulement après avoir
# fait écrire ces lignes sur la sortie d'erreur (disques-veille.py) : fait le 25/12 (environnement-20261225).)
#
# usage : journal-erreurs.sh --simuler  [UNITÉ… | --toutes]   liste ce qui serait posé (et ce qui est exclu, avec la raison) ; n'écrit rien
#         journal-erreurs.sh --appliquer UNITÉ… | --toutes     copie datée de l'existant, drop-in dans scripts/<unité>.d ET /etc/systemd/system,
#                                                               daemon-reload, contrôle (posé = dépôt, propriétés lues par systemctl show)
#         journal-erreurs.sh --retour   [UNITÉ… | --toutes]    retire le drop-in (dépôt et /etc), daemon-reload
# UNITÉ : nom complet (media-sauvegarde.service). --toutes : toutes les media-*.service du dépôt, sauf les exclues.
set -euo pipefail
PILE=/srv/media-stack
S=$PILE/scripts
U=/etc/systemd/system
NOM=60-journal-erreurs-socle-20261224.conf
SAUV=/var/lib/autre-service/sauvegardes/socle-20261224/journal-erreurs
MODE=${1:-}; shift || true
case "$MODE" in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler|--appliquer|--retour UNITÉ… | --toutes" >&2; exit 2 ;; esac

contenu() {
  cat <<'EOF'
# socle-20261224 (constat 2) : les erreurs des tâches reviennent dans le journal (posé par scripts/journal-erreurs.sh ; retour : --retour UNITÉ).
# Après 10-journal-sobre.conf (LogLevelMax=notice) : sortie normale écartée comme avant, sortie d'erreur gardée au niveau « notice ».
[Service]
StandardOutput=null
StandardError=journal
SyslogLevel=notice
EOF
}

exclue() {   # $1 = unité ; raison sur la sortie si exclue
  local u=$1 d
  [[ $u == media-*.service && -f $S/$u ]] || { echo "unité absente du dépôt"; return 0; }
  # environnement-20261225 : la garde des disques écrit désormais ses lignes <N> sur la sortie d'erreur (disques-veille.py) : plus d'exclusion
  if grep -lsE '^(StandardOutput|StandardError)=' "$S/$u" "$S/$u.d"/*.conf 2>/dev/null | grep -qv "/$NOM$"; then echo "sorties déjà réglées par l'unité"; return 0; fi
  return 1
}

if [[ ${1:-} == --toutes ]]; then
  mapfile -t UNITES < <(cd "$S" && ls -1 media-*.service 2>/dev/null | grep -v '@')
else
  UNITES=("$@")
fi
[[ ${#UNITES[@]} -gt 0 ]] || { echo "aucune unité donnée (UNITÉ… ou --toutes)" >&2; exit 2; }

poses=0; exclues=0; changees=()
for u in "${UNITES[@]}"; do
  if [[ $MODE != --retour ]] && r=$(exclue "$u"); then echo "  exclue  $u : $r"; exclues=$((exclues+1)); continue; fi
  case $MODE in
    --simuler)
      if [[ -f $U/$u.d/$NOM ]]; then echo "  déjà posé  $u"; else echo "  à poser   $u"; fi ;;
    --appliquer)
      mkdir -p "$SAUV" "$S/$u.d" "$U/$u.d"
      [[ -f $U/$u.d/$NOM ]] && cp -p "$U/$u.d/$NOM" "$SAUV/$u.$NOM.avant-$(date +%Y%m%d-%H%M%S)"
      contenu > "$S/$u.d/$NOM"; chmod 644 "$S/$u.d/$NOM"
      install -m 644 "$S/$u.d/$NOM" "$U/$u.d/$NOM"
      changees+=("$u"); echo "  posé      $u" ;;
    --retour)
      rm -f "$S/$u.d/$NOM" "$U/$u.d/$NOM"; rmdir "$S/$u.d" "$U/$u.d" 2>/dev/null || true
      changees+=("$u"); echo "  retiré    $u" ;;
  esac
  poses=$((poses+1))
done
if [[ $MODE != --simuler && ${#changees[@]} -gt 0 ]]; then
  systemctl daemon-reload
  ko=0
  for u in "${changees[@]}"; do
    v=$(systemctl show "$u" -p StandardOutput -p StandardError -p SyslogLevel --value | tr '\n' ' ')
    if [[ $MODE == --appliquer ]]; then
      cmp -s "$S/$u.d/$NOM" "$U/$u.d/$NOM" && [[ $v == "null journal notice "* || $v == "null journal 5 "* ]] || { echo "  CONTRÔLE KO $u : $v" >&2; ko=1; }
    fi
  done
  echo "unités media-* en échec : $(systemctl list-units 'media-*' --state=failed --no-legend | wc -l)"
  [[ $ko == 0 ]] || exit 1
fi
echo "=> $poses unité(s) $([[ $MODE == --retour ]] && echo traitée\(s\) || echo retenue\(s\)), $exclues exclue(s)"
