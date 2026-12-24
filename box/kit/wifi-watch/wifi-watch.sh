#!/bin/sh
# wifi-watch.sh (v2, 14/12/2026) : garde le Wi-Fi préféré connecté, quelles que soient les pannes après une veille CEC.
# Deux familles de pannes, observées sur l'AM6B+ (pilote Broadcom dhd) :
#   A. le service Wi-Fi est visible mais connman le laisse en « failure »/« idle » (association ratée au réveil) :
#      connman ne retente jamais ; on lance « connmanctl connect » avec des délais qui s'allongent.
#   B. (v2) la puce Wi-Fi a « crashé » à la reprise (« chip crash eventing, reason=0x8001 » puis WL_REG_ON bas) : wlan0 reste DOWN,
#      connman n'a plus AUCUN service Wi-Fi (rien à reconnecter, la v1 ne faisait rien, la box restait sur le CPL 10.0.0.21).
#      On relance un scan, puis un cycle radio (connmanctl disable/enable wifi), avec des délais progressifs et sans limite
#      (0, 30 s, 1 min, 2 min, 5 min, puis toutes les 10 min) jusqu'au retour du service.
# Le secours Ethernet n'est jamais touché : connman le réactive seul quand le Wi-Fi tombe (SingleConnectedTechnology) et le relâche
# quand le Wi-Fi revient. Si le Wi-Fi ne revient jamais, la box reste joignable sur le CPL (10.0.0.21).
# Neutralisation : touch /storage/.config/wifi-watch.off   Retour arrière : voir CONFIG-APPLIQUEE.md (§ 17.3 et § 23).
# Variables d'essai : WW_PAS (période en s, défaut 15), WW_LOG, WW_SSID.
SSID=${WW_SSID:-MonWifi-5GHz}
PAS=${WW_PAS:-15}
LOG=${WW_LOG:-/storage/.claude-wifi-watch.log}
OFF=/storage/.config/wifi-watch.off
log() { echo "$(date '+%F %T') $*" >> "$LOG"; }
# CoreELEC n'a pas la commande « timeout » : cm lance connmanctl en arrière-plan, attend au plus 25 s (une commande « scan wifi »
# est restée bloquée environ 2 min pendant les essais du 14/12), tue le processus s'il traîne, puis affiche sa sortie.
SORTIE=/tmp/wifi-watch.sortie
cm() {
  rm -f "$SORTIE"; connmanctl "$@" > "$SORTIE" 2>/dev/null &
  p=$!; n=0
  while kill -0 "$p" 2>/dev/null && [ "$n" -lt 125 ]; do sleep 0.2; n=$((n + 1)); done
  kill "$p" 2>/dev/null; wait "$p" 2>/dev/null
  cat "$SORTIE" 2>/dev/null
}
trouver() { cm services | grep -F " $SSID " | head -1 | awk '{print $NF}'; }
etat_de() { cm services "$1" | sed -n 's/^ *State = //p'; }
# attend au plus $1 s l'apparition du service Wi-Fi (code 0 dès qu'il est visible)
attendre_service() { a=0; while [ "$a" -lt "$1" ]; do [ -n "$(trouver)" ] && return 0; sleep 2; a=$((a + 3)); done; return 1; }
# wlan0 a-t-elle le drapeau IFF_UP ? (non après un « chip crash » : le pilote éteint la puce et wlan0 reste DOWN)
wlan_up() { [ $(( $(cat /sys/class/net/wlan0/flags 2>/dev/null || echo 0) & 1 )) -eq 1 ]; }
# délai (s) avant la n-ième action de relance quand le service est absent : 0, 30, 60, 120, 300, puis 600
delai_absent() { case "$1" in 0) echo 0;; 1) echo 30;; 2) echo 60;; 3) echo 120;; 4) echo 300;; *) echo 600;; esac; }

tentatives=0     # famille A : essais de connexion
dernier=0        # famille A : date du dernier essai
absent=0         # famille B : passages consécutifs sans service visible
actions=0        # famille B : actions de relance faites dans la série
dernier_b=0      # famille B : date de la dernière action
log "démarrage v2 (SSID=$SSID, période ${PAS}s)"
while true; do
  sleep "$PAS"
  [ -e "$OFF" ] && continue
  [ "$(stat -c %s "$LOG" 2>/dev/null || echo 0)" -gt 100000 ] && { tail -n 200 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"; }
  svc=$(trouver)

  # ---------- famille B : service absent (puce éteinte, pas de scan, ou réseau hors de portée)
  if [ -z "$svc" ]; then
    tentatives=0
    absent=$((absent + 1))
    [ "$absent" -lt 2 ] && continue                       # 2 passages de tolérance : un scan peut être en cours
    maintenant=$(date +%s)
    d=$(delai_absent "$actions")
    [ $((maintenant - dernier_b)) -lt "$d" ] && continue
    dernier_b=$maintenant
    actions=$((actions + 1))
    if [ "$actions" -eq 1 ] && wlan_up; then
      log "service $SSID absent depuis $((absent * PAS)) s : scan (action 1)"
      cm scan wifi >/dev/null
      attendre_service 15
    else
      log "service $SSID absent, wlan0 $(wlan_up && echo UP || echo DOWN) : cycle radio disable/enable wifi (action $actions)"
      cm disable wifi >/dev/null; sleep 3
      cm enable wifi >/dev/null
      attendre_service 30 || { cm scan wifi >/dev/null; attendre_service 15; }
    fi
    svc=$(trouver)
    if [ -n "$svc" ]; then
      log "service $SSID revenu (état $(etat_de "$svc")) après l'action $actions"
      absent=0; actions=0
    else
      log "résultat : service $SSID toujours absent"
    fi
    continue
  fi
  absent=0; actions=0

  # ---------- famille A : service visible
  etat=$(etat_de "$svc")
  case "$etat" in
    ready|online|association|configuration) tentatives=0; continue ;;
  esac
  # état « failure » ou « idle » : on retente, avec un délai qui s'allonge (15 s x3, puis 30 s x5, puis 2 min x4, puis 5 min)
  maintenant=$(date +%s)
  if   [ "$tentatives" -lt 3 ]; then delai=0
  elif [ "$tentatives" -lt 8 ]; then delai=30
  elif [ "$tentatives" -lt 12 ]; then delai=120
  else delai=300; fi
  [ $((maintenant - dernier)) -lt "$delai" ] && continue
  dernier=$maintenant
  tentatives=$((tentatives + 1))
  # après 3 échecs : un cycle de la radio (disable/enable) pour sortir d'un pilote bloqué
  if [ "$tentatives" -eq 4 ]; then
    log "3 échecs : cycle radio (disable/enable wifi)"
    cm disable wifi >/dev/null; sleep 3; cm enable wifi >/dev/null; attendre_service 30 || true
    svc=$(trouver)
    [ -n "$svc" ] || continue
  fi
  log "état=$etat : connexion (tentative $tentatives)"
  connmanctl connect "$svc" >/dev/null 2>&1 &
  pid=$!
  n=0; while kill -0 "$pid" 2>/dev/null && [ "$n" -lt 40 ]; do sleep 1; n=$((n + 1)); done
  kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
  etat=$(etat_de "$svc")
  log "résultat : état=${etat:-aucun}"
done
