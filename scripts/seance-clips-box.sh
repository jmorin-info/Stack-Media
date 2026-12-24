#!/usr/bin/env bash
# seance-clips-box.sh : copie LOCALE sur la box (AM6B+, CoreELEC) des clips de la « Séance de la semaine » (19/12/2026) :
#   ouverture, annonce, intros (intro-neutre, intro-atmos, intro-dv-atmos, intro-dtsx : liens résolus) et, sauf --essentiel, toute la collection demos/.
#   But : l'intro avant le film (et les démos) marchent même station éteinte. L'add-on service.seance.cinema lit d'abord ce dossier
#   (réglage « Dossier local », défaut /storage/seance-clips/), puis Samba.
#
#   --simuler   [--dest DIR] [--essentiel]   contrôles + liste de ce qui serait copié, place nécessaire / libre : AUCUNE écriture
#   --appliquer [--dest DIR] [--essentiel]   copie (scp), contrôle sha256 de chaque fichier sur la box, journal DIR/.seance-sync.json
#   --retour    [--dest DIR]                 supprime SEULEMENT les fichiers listés dans DIR/.seance-sync.json (puis le journal)
# N'écrit QUE dans DIR (refus si DIR n'est pas sous /storage/ ou /var/media/). Refus pendant une lecture. KODI-VERROU pendant l'écriture.
# À LANCER PAR L'AGENT DE LA BOX (seul autorisé à écrire sur la box) ; il choisit DIR : stockage interne s'il y a la place, sinon disque USB sain.
set -euo pipefail
umask 077
PILE=/srv/media-stack; CLIPS=/srv/media/library/seance/clips; VERROU=$PILE/KODI-VERROU
MODE=${1:-}; shift || true
DEST=/storage/seance-clips; ESS=0
while [[ $# -gt 0 ]]; do case $1 in --dest) DEST=${2:?}; shift 2 ;; --essentiel) ESS=1; shift ;; *) echo "option inconnue : $1" >&2; exit 2 ;; esac; done
[[ $MODE == --simuler || $MODE == --appliquer || $MODE == --retour ]] || { echo "usage : $0 --simuler|--appliquer|--retour [--dest DIR] [--essentiel]" >&2; exit 2; }
DEST=${DEST%/}
[[ $DEST =~ ^/(storage|var/media)/[A-Za-z0-9._\ -]+(/[A-Za-z0-9._\ -]+)*$ && $DEST != *..* ]] || { echo "ERREUR : destination refusée ($DEST) : sous /storage/ ou /var/media/ seulement" >&2; exit 1; }
die() { echo "ERREUR : $*" >&2; exit 1; }
TMP=$(mktemp -d /dev/shm/seance-box.XXXXXX); VERROU_POSE=0
nettoyer() { [[ $VERROU_POSE == 1 ]] && rm -f "$VERROU"; rm -rf "$TMP"; }; trap nettoyer EXIT
sec() { grep -m1 "^$1=" "$PILE/secrets/$2" | cut -d= -f2- | tr -d '\r\n' || true; }
sec COREELEC_PASSWORD media.env > "$TMP/pw"; printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ask"; chmod 700 "$TMP/ask"
H=""; for h in "$(sec COREELEC_HOST media.env)" "$(sec COREELEC_HOST_SECOURS media.env)"; do [[ -n $h ]] || continue; timeout 4 bash -c "exec 3<>/dev/tcp/$h/22" 2>/dev/null && { H=$h; break; }; done
[[ -n $H ]] || die "box injoignable"
SSHO=(-o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts -o PubkeyAuthentication=no
      -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR -o ControlMaster=auto -o "ControlPath=$TMP/cm" -o ControlPersist=120)
rs() { env SSH_ASKPASS="$TMP/ask" SSH_ASKPASS_REQUIRE=force ssh "${SSHO[@]}" root@"$H" "$@"; }
rcp() { env SSH_ASKPASS="$TMP/ask" SSH_ASKPASS_REQUIRE=force scp -O -q "${SSHO[@]}" "$@"; }
q() { printf '%q' "$1"; }
[[ $(rs hostname </dev/null) == CoreELEC ]] && rs 'grep -q "^NAME=\"CoreELEC\"" /etc/os-release' </dev/null || die "hôte $H : pas la box CoreELEC"
echo "box $H (CoreELEC confirmée) ; destination $DEST"

sans_lecture() {   # M-13 : aussi avant --retour
  [[ $(python3 -I - "$H" <<'PY'
import base64, json, sys, urllib.request
env = {}
for l in open('/srv/media-stack/secrets/apps.env', encoding='utf-8'):
    if '=' in l and not l.startswith('#'):
        k, v = l.rstrip('\n').split('=', 1); env[k] = v.strip('"\'')
a = base64.b64encode(f"{env['KODI_WEB_USER']}:{env['KODI_WEB_PASSWORD']}".encode()).decode()
r = urllib.request.Request(f"http://{sys.argv[1]}:8080/jsonrpc", data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "Player.GetActivePlayers"}).encode(),
                           headers={"Content-Type": "application/json", "Authorization": "Basic " + a})
print(json.dumps(json.load(urllib.request.urlopen(r, timeout=15)).get("result")))
PY
) == "[]" ]] || die "lecture en cours sur la box : report"
}

if [[ $MODE == --retour ]]; then
  J=$(rs "cat $(q "$DEST/.seance-sync.json") 2>/dev/null" </dev/null || true)
  [[ -n $J ]] || { echo "aucun journal $DEST/.seance-sync.json : rien à retirer"; exit 0; }
  sans_lecture
  ( set -o noclobber; echo "seance-clips-box $$ $(date '+%F %T')" > "$VERROU" ) 2>/dev/null || die "KODI-VERROU tenu : $(cat "$VERROU" 2>/dev/null)"; VERROU_POSE=1   # M-13 : prise atomique
  python3 -I -c 'import json,sys; [print(f) for f in json.loads(sys.argv[1])["fichiers"]]' "$J" | while IFS= read -r f; do
    [[ $f != *..* && $f != /* ]] || continue
    rs "rm -f $(q "$DEST/$f")" </dev/null && echo "retiré : $f"
  done
  rs "rm -f $(q "$DEST/.seance-sync.json"); find $(q "$DEST") -depth -type d -empty -delete 2>/dev/null || true" </dev/null
  echo "retour fait"; exit 0
fi

# liste à copier (liens résolus) : chemin relatif sous clips/ -> fichier réel sur la station
LISTE=$TMP/liste; : > "$LISTE"
for f in "$CLIPS"/ouverture.* "$CLIPS"/annonce.* "$CLIPS"/intro-*.*; do [[ -e $f ]] && printf '%s\t%s\n' "$(basename "$f")" "$(readlink -f "$f")" >> "$LISTE"; done
if [[ $ESS == 0 && -d $CLIPS/demos ]]; then
  find "$CLIPS/demos" -maxdepth 1 -type f \( -iname '*.mkv' -o -iname '*.m2ts' -o -iname '*.mts' -o -iname '*.ts' -o -iname '*.mp4' -o -iname '*.m4v' -o -iname '*.mov' -o -name catalogue.json \) \
    -printf 'demos/%f\t%p\n' >> "$LISTE"
fi
[[ -s $LISTE ]] || die "aucun clip sur la station ($CLIPS)"
TOTAL=0; while IFS=$'\t' read -r rel src; do TOTAL=$((TOTAL + $(stat -c %s "$src"))); done < "$LISTE"
PARENT=$DEST; while ! rs "test -d $(q "$PARENT")" </dev/null; do PARENT=$(dirname "$PARENT"); done
# correctif agent box 19/12 : df de BusyBox (CoreELEC) sans -B1/--output, et « | tail » masquait l'échec : df -k partout
LIBRE=$(rs "df -k $(q "$PARENT") | awk 'NR==2{print \$4*1024}'" </dev/null | tr -d ' ')
echo "à copier : $(wc -l < "$LISTE") fichier(s), $((TOTAL/1024/1024)) Mo ; libre sur la box ($PARENT) : $((LIBRE/1024/1024)) Mo"
(( LIBRE > TOTAL + 1073741824 )) || die "place insuffisante (marge 1 Go) : essayer --essentiel ou un disque USB (--dest /var/media/<disque>/seance-clips)"
sed 's/^/  /; s/\t.*//' "$LISTE"
[[ $MODE == --simuler ]] && { echo "SIMULATION : rien n'est écrit sur la box"; exit 0; }

sans_lecture
( set -o noclobber; echo "seance-clips-box $$ $(date '+%F %T')" > "$VERROU" ) 2>/dev/null || die "KODI-VERROU tenu : $(cat "$VERROU" 2>/dev/null)"; VERROU_POSE=1   # M-13 : prise atomique
rs "mkdir -p $(q "$DEST/demos")" </dev/null
COPIES=()
while IFS=$'\t' read -r rel src; do
  s1=$(sha256sum "$src" | cut -d' ' -f1)
  s2=$(rs "sha256sum $(q "$DEST/$rel") 2>/dev/null | cut -d' ' -f1" </dev/null || true)
  if [[ $s1 != "$s2" ]]; then
    rcp "$src" "root@$H:$(q "$DEST/$rel.part")"
    s2=$(rs "sha256sum $(q "$DEST/$rel.part") | cut -d' ' -f1" </dev/null)
    [[ $s1 == "$s2" ]] || { rs "rm -f $(q "$DEST/$rel.part")" </dev/null; die "sha256 différent après copie : $rel"; }
    rs "mv -f $(q "$DEST/$rel.part") $(q "$DEST/$rel")" </dev/null
    echo "copié + sha256 ok : $rel"
  else
    echo "déjà à jour (sha256) : $rel"
  fi
  COPIES+=("$rel")
done < "$LISTE"
python3 -I -c 'import json,sys,time; print(json.dumps({"maj": time.strftime("%FT%T"), "source": "station seance/clips", "fichiers": sys.argv[1:]}, ensure_ascii=False))' "${COPIES[@]}" > "$TMP/j"
rcp "$TMP/j" "root@$H:$(q "$DEST/.seance-sync.json")"
echo "fait : ${#COPIES[@]} fichier(s) dans $DEST (régler « Dossier local » de l'add-on sur $DEST/ si ce n'est pas /storage/seance-clips/)"
