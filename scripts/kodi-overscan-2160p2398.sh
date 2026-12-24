#!/usr/bin/env bash
# kodi-overscan-2160p2398.sh : remet à zéro la calibration d'overscan du SEUL mode 3840x2160 @ 23.98 (aujourd'hui 23/14/1905/1073,
# relevée par l'audit vidéo du 19/12/2026, AUDIT-VIDEO-LG-C4-20261219.md § 2b-1) dans les profils Kodi « home » et « enfants » :
# cadre 0/0/1920/1080 (coordonnées de l'interface 1080p), ligne de sous-titres 1042, comme tous les autres modes.
#
# PRÉPARÉ LE 19/12/2026, NON LANCÉ. À lancer SEULEMENT quand jmorin a activé « Juste balayage » (Just Scan) sur l'entrée HDMI 4 de la LG :
# cette calibration compense probablement un recadrage de la TV.
#
# Usage : kodi-overscan-2160p2398.sh --simuler | --appliquer | --retour DOSSIER
#   --simuler   lecture seule : valeurs actuelles du mode dans les deux profils
#   --appliquer CoreELEC vérifié, aucune lecture, KODI-VERROU pris ; copie datée des 2 guisettings.xml (box + station) ;
#               ARRÊT de Kodi (sinon Kodi réécrit guisettings.xml à sa fermeture), édition, redémarrage, contrôle (crashlog)
#   --retour    remet les 2 fichiers de DOSSIER (copie station de --appliquer), même arrêt/redémarrage
# Ne jamais lancer dans la minute qui suit un rechargement de l'accueil (buildtemplate SkinVariables) : voir CONFIG-APPLIQUEE § 42.
set -euo pipefail
umask 077
PILE=/srv/media-stack; VERROU=$PILE/KODI-VERROU
MODE=${1:-}; RET=${2:-}
case $MODE in --simuler|--appliquer) ;; --retour) [[ -d $RET ]] || { echo "--retour exige le dossier de sauvegarde" >&2; exit 2; } ;; *) echo "usage : $0 --simuler|--appliquer|--retour DOSSIER" >&2; exit 2;; esac
sec() { grep -m1 "^$1=" "$PILE/secrets/$2" | cut -d= -f2- | tr -d '\r\n'; }
TMP=$(mktemp -d /dev/shm/overscan.XXXXXX); PRIS=0; KODI_ARRETE=0
# I-8 (revue 19/12) : quoi qu'il arrive après l'arrêt de Kodi, le piège le relance (jamais d'écran noir laissé derrière)
fin() { local rc=$?; if [[ $KODI_ARRETE == 1 ]]; then rssh 'systemctl start kodi' </dev/null || true; echo "Kodi relancé (piège de sortie)"; fi
        [[ $PRIS == 1 ]] && grep -q '^kodi-overscan' "$VERROU" 2>/dev/null && rm -f "$VERROU"; rm -rf "$TMP"; exit $rc; }
trap fin EXIT
sec COREELEC_PASSWORD media.env > "$TMP/pw"; chmod 600 "$TMP/pw"; printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ap"; chmod 700 "$TMP/ap"
printf 'user = "%s:%s"\n' "$(sec KODI_WEB_USER apps.env)" "$(sec KODI_WEB_PASSWORD apps.env)" > "$TMP/curl"; chmod 600 "$TMP/curl"
H=$(sec COREELEC_HOST media.env)
rssh() { SSH_ASKPASS=$TMP/ap SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts \
  -o PubkeyAuthentication=no -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR -o ControlMaster=auto -o "ControlPath=$TMP/cm" -o ControlPersist=120 root@"$H" "$@"; }
rpc() { curl -s -m 15 -K "$TMP/curl" -H 'Content-Type: application/json' -d "$1" "http://$H:8080/jsonrpc" || true; }
die() { echo "ERREUR : $*" >&2; exit 1; }
[[ $(rssh hostname </dev/null) == CoreELEC ]] && rssh 'grep -qi "^NAME=\"CoreELEC\"" /etc/os-release' </dev/null || die "cible non CoreELEC"
PROFILS=(/storage/.kodi/userdata/profiles/home/guisettings.xml /storage/.kodi/userdata/profiles/enfants/guisettings.xml)

# Édition Python sur la station (fichier rapatrié), mode 3840x2160 @ 23.98 seulement.
EDIT='
import re,sys
f=sys.argv[1]; s=open(f,encoding="utf-8").read()
def bloc(m):
    b=m.group(0)
    if "<description>3840x2160 @ 23.98" not in b: return b
    b=re.sub(r"<subtitles>\d+</subtitles>","<subtitles>1042</subtitles>",b)
    return re.sub(r"<overscan>.*?</overscan>","<overscan>\n                <left>0</left>\n                <top>0</top>\n                <right>1920</right>\n                <bottom>1080</bottom>\n            </overscan>",b,flags=re.S)
n=re.sub(r"<resolution>.*?</resolution>",bloc,s,flags=re.S)
open(f,"w",encoding="utf-8").write(n); print("modifié" if n!=s else "déjà à zéro")'
LIRE='
import re,sys
for b in re.findall(r"<resolution>(.*?)</resolution>",open(sys.argv[1],encoding="utf-8").read(),re.S):
    if "<description>3840x2160 @ 23.98" in b:
        o=re.search(r"<left>(-?\d+)</left>\s*<top>(-?\d+)</top>\s*<right>(-?\d+)</right>\s*<bottom>(-?\d+)</bottom>",b).groups()
        print("  cadre", "/".join(o), "sous-titres", re.search(r"<subtitles>(\d+)",b).group(1))'

for p in "${PROFILS[@]}"; do echo "$p :"; rssh "cat $p" </dev/null > "$TMP/g.xml"; python3 -I -c "$LIRE" "$TMP/g.xml"; done
[[ $MODE == --simuler ]] && { echo "(simulation : rien écrit)"; exit 0; }

[[ $(rpc '{"jsonrpc":"2.0","id":1,"method":"Player.GetActivePlayers"}') == *'"result":[]'* ]] || die "lecture en cours (ou Kodi muet) : rien écrit"
( set -o noclobber; echo "kodi-overscan $MODE $(date '+%F %T') pid $$" > "$VERROU" ) 2>/dev/null || die "KODI-VERROU déjà pris"
PRIS=1
TS=$(date +%Y%m%d-%H%M%S); ST=$PILE/sauvegardes/kodi-overscan/$TS; mkdir -p "$ST"
N0=$(rssh 'ls /storage/.kodi/temp | grep -c crashlog || true' </dev/null)
rssh "mkdir -p /storage/backup-claude-$TS-overscan && cp -p /storage/.kodi/userdata/profiles/home/guisettings.xml /storage/backup-claude-$TS-overscan/home-guisettings.xml; cp -p /storage/.kodi/userdata/profiles/enfants/guisettings.xml /storage/backup-claude-$TS-overscan/enfants-guisettings.xml" </dev/null
rssh 'systemctl stop kodi' </dev/null
KODI_ARRETE=1
# 1) lire et préparer les DEUX profils, 2) tout valider, 3) seulement alors écrire (aucun profil modifié si un seul échoue)
for p in "${PROFILS[@]}"; do
  n=$(basename "$(dirname "$p")")
  rssh "cat $p" </dev/null > "$ST/$n-guisettings.xml.avant"
  [[ -s $ST/$n-guisettings.xml.avant ]] || die "lecture vide : $n (Kodi relancé, rien écrit)"
  if [[ $MODE == --appliquer ]]; then cp "$ST/$n-guisettings.xml.avant" "$TMP/$n.xml"; python3 -I -c "$EDIT" "$TMP/$n.xml"
  else [[ -s $RET/$n-guisettings.xml.avant ]] || die "copie absente : $RET/$n-guisettings.xml.avant (Kodi relancé, rien écrit)"; cp "$RET/$n-guisettings.xml.avant" "$TMP/$n.xml"; fi
  python3 -I -c 'import sys,xml.dom.minidom;xml.dom.minidom.parse(sys.argv[1])' "$TMP/$n.xml" || die "XML invalide : $n (Kodi relancé, rien écrit)"
done
for p in "${PROFILS[@]}"; do
  n=$(basename "$(dirname "$p")")
  rssh "cat > $p.claude-new && mv $p.claude-new $p" < "$TMP/$n.xml"
done
rssh 'systemctl start kodi' </dev/null
KODI_ARRETE=0
for i in $(seq 1 30); do sleep 2; [[ $(rpc '{"jsonrpc":"2.0","id":1,"method":"JSONRPC.Ping"}') == *pong* ]] && break; done
sleep 15
N1=$(rssh 'ls /storage/.kodi/temp | grep -c crashlog || true' </dev/null)
for p in "${PROFILS[@]}"; do echo "$p après :"; rssh "cat $p" </dev/null > "$TMP/g.xml"; python3 -I -c "$LIRE" "$TMP/g.xml"; done
[[ $N1 == "$N0" ]] && echo "aucun nouveau crashlog" || echo "ATTENTION : nouveau crashlog ($N0 -> $N1)"
echo "copie d'avant : $ST (retour : $0 --retour $ST)"
