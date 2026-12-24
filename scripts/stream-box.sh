#!/usr/bin/env bash
# stream-box.sh : installe sur la box (CoreELEC) l'add-on plugin.video.stream.alldebrid (lecture de secours en streaming, 14/12/2026).
#   --simuler    contrôles seulement (identité, lecture en cours, verrou, état) : aucune écriture
#   --appliquer  sauvegarde (box + station), copie l'add-on (plan/am6b/kit/plugin.video.stream.alldebrid), réglages (jeton jamais affiché, 600),
#                lecteur TMDb Helper « stream_alldebrid.json », active l'add-on, branche le lecteur par défaut (API de réglages de Kodi)
#   --retour     rétablit « Demander » comme lecteur par défaut, désactive et supprime l'add-on, son lecteur et ses réglages
# Garde-fous : identité CoreELEC vérifiée ; refus pendant une lecture ; KODI-VERROU posé SEULEMENT pendant l'écriture (attente si tenu) ;
#   aucune commande CEC, aucun Clean, aucun redémarrage de Kodi. Hôte : COREELEC_HOST (secrets/media.env), puis COREELEC_HOST_SECOURS s'il est configuré.
set -euo pipefail
umask 077
PILE=/srv/media-stack; KIT=$PILE/plan/am6b/kit; ID=plugin.video.stream.alldebrid; VERROU=$PILE/KODI-VERROU
ADDONS=/storage/.kodi/addons; PROF=/storage/.kodi/userdata/profiles/home; AD=$PROF/addon_data/$ID; TH=$PROF/addon_data/plugin.video.themoviedb.helper
MODE=${1:-}; [[ $MODE == --simuler || $MODE == --appliquer || $MODE == --retour ]] || { echo "usage : $0 --simuler|--appliquer|--retour" >&2; exit 2; }
die() { echo "ERREUR : $*" >&2; exit 1; }; info() { echo "  $*"; }
TMP=$(mktemp -d /dev/shm/stream-box.XXXXXX); VERROU_POSE=0
nettoyer() { [[ $VERROU_POSE == 1 ]] && rm -f "$VERROU"; rm -rf "$TMP"; }; trap nettoyer EXIT
sec() { grep -m1 "^$1=" "$PILE/secrets/$2" | cut -d= -f2- || true; }
sec COREELEC_PASSWORD media.env | tr -d '\n' > "$TMP/pw"; printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ask"; chmod 700 "$TMP/ask"
H=""; for h in "$(sec COREELEC_HOST media.env | tr -d '\r\n')" "$(sec COREELEC_HOST_SECOURS media.env | tr -d '\r\n')"; do [[ -n $h ]] || continue; timeout 4 bash -c "exec 3<>/dev/tcp/$h/22" 2>/dev/null && { H=$h; break; }; done; [[ -n $H ]] || die "box injoignable (COREELEC_HOST, secours COREELEC_HOST_SECOURS si configuré)"
rs() { env SSH_ASKPASS="$TMP/ask" SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts \
  -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR root@$H "$@"; }
rpc() { python3 -I - "$@" <<'PY'
import base64, json, sys, urllib.request
env = {}
for l in open('/srv/media-stack/secrets/apps.env', encoding='utf-8'):
    if '=' in l and not l.startswith('#'):
        k, v = l.rstrip('\n').split('=', 1); env[k] = v.strip('"\'')
h, m, p = sys.argv[1], sys.argv[2], json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
a = base64.b64encode(f"{env['KODI_WEB_USER']}:{env['KODI_WEB_PASSWORD']}".encode()).decode()
r = urllib.request.Request(f"http://{h}:8080/jsonrpc", data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": m, "params": p}).encode(), headers={"Content-Type": "application/json", "Authorization": "Basic " + a})
d = json.load(urllib.request.urlopen(r, timeout=60)); print(json.dumps(d.get("result", d.get("error"))))
PY
}
echo "== Contrôles (box $H)"
[[ $(rs hostname) == CoreELEC ]] || die "hostname inattendu : ce n'est pas la box CoreELEC"
rs 'grep -q "^NAME=\"CoreELEC\"" /etc/os-release' || die "os-release : pas CoreELEC"
info "identité : CoreELEC confirmée ($(rs 'grep ^VERSION= /etc/os-release'))"
[[ $(rpc "$H" Player.GetActivePlayers) == "[]" ]] || die "lecture en cours : report (aucune écriture pendant une lecture)"
info "aucune lecture en cours"
info "add-on : $(rs "[ -f $ADDONS/$ID/addon.xml ] && echo présent || echo absent") ; lecteur TMDb Helper : $(rs "[ -f $TH/players/stream_alldebrid.json ] && echo posé || echo absent")"
[[ $MODE == --simuler ]] && { info "verrou : $( [[ -e $VERROU ]] && cat $VERROU || echo libre )"; echo "(simulation : rien écrit)"; exit 0; }
echo "== Verrou"
for i in $(seq 1 1200); do [[ -e $VERROU ]] || break; (( i == 1 )) && info "verrou tenu par : $(cat $VERROU) : attente (jusqu'à 40 min)"; sleep 2; done
[[ -e $VERROU ]] && die "verrou toujours tenu après 40 min : rien écrit"
( set -o noclobber; echo "agent media-stream $(date +%FT%T) (add-on streaming AllDebrid)" > "$VERROU" ) 2>/dev/null || die "verrou pris par un autre agent entre-temps"; VERROU_POSE=1
[[ $(rpc "$H" Player.GetActivePlayers) == "[]" ]] || die "lecture démarrée entre-temps : report"
TS=$(date +%Y%m%d-%H%M%S)
if [[ $MODE == --appliquer ]]; then
  echo "== Sauvegarde"
  B=/storage/backup-claude-$TS-stream; SAUV=$PILE/sauvegardes/kodi-$TS-stream; mkdir -p "$SAUV"; chmod 700 "$SAUV"
  rs "mkdir -p $B && chmod 700 $B && cd $PROF/addon_data && tar -cf $B/tmdbhelper-addon_data.tar plugin.video.themoviedb.helper/settings.xml plugin.video.themoviedb.helper/players plugin.video.themoviedb.helper/reconfigured_players && ls $B"
  rs "cat $B/tmdbhelper-addon_data.tar" > "$SAUV/tmdbhelper-addon_data.tar"; info "copies : box $B ; station $SAUV"
  echo "== Écriture"
  rpc "$H" Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":false}" >/dev/null 2>&1 || true; sleep 2   # arrête le service avant de remplacer le code
  tar -C "$KIT" --exclude=__pycache__ -cf - "$ID" | rs "rm -rf $ADDONS/$ID.new && mkdir -p $ADDONS/$ID.new && tar -C $ADDONS/$ID.new --strip-components=1 -xf - && rm -rf $ADDONS/$ID && mv $ADDONS/$ID.new $ADDONS/$ID && chown -R root:root $ADDONS/$ID"
  info "add-on copié"
  { printf '<settings version="2">\n    <setting id="serveur_url">http://10.0.0.10:8481</setting>\n    <setting id="jeton">%s</setting>\n</settings>\n' "$(sec STREAM_API_TOKEN stream.env)"; } \
    | rs "mkdir -p $AD && chmod 700 $AD && cat > $AD/settings.xml.new && chmod 600 $AD/settings.xml.new && mv -f $AD/settings.xml.new $AD/settings.xml"
  info "réglages écrits (600)"
  rs "cat > $TH/players/stream_alldebrid.json.new && chmod 644 $TH/players/stream_alldebrid.json.new && mv -f $TH/players/stream_alldebrid.json.new $TH/players/stream_alldebrid.json" < "$KIT/tmdbhelper-player-stream_alldebrid.json"
  info "lecteur TMDb Helper posé"
  rs 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1 || true'; sleep 6
  info "activation : $(rpc "$H" Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":true}")"
  sleep 4
  rs "kodi-send --action='RunPlugin(plugin://$ID/?action=configurer)' >/dev/null 2>&1 || true"; info "lecteur par défaut : branchement demandé (RunPlugin)"
  sleep 3
  rs "grep -E 'default_player_(movies|episodes)' $TH/settings.xml" | sed 's/^/  /'
  echo "retour : $0 --retour ; sauvegarde $B"
else
  echo "== Retour arrière"
  rs "kodi-send --action='RunPlugin(plugin://$ID/?action=retablir)' >/dev/null 2>&1 || true"; info "lecteur par défaut : rétablissement demandé (RunPlugin)"; sleep 4
  rpc "$H" Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":false}" >/dev/null || true; sleep 3
  rs "rm -rf $ADDONS/$ID $AD $TH/players/stream_alldebrid.json; kodi-send --action=\"UpdateLocalAddons\" >/dev/null 2>&1 || true"
  rs "grep -E 'default_player_(movies|episodes)' $TH/settings.xml" | sed 's/^/  /'
  info "add-on, lecteur et réglages supprimés"
fi
rm -f "$VERROU"; VERROU_POSE=0; echo "verrou levé"
