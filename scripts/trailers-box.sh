#!/usr/bin/env bash
# trailers-box.sh : installe sur la box (CoreELEC) l'add-on plugin.video.bandes.annonces et sa configuration (14/12/2026).
#   --simuler    contrôles seulement (identité de la box, lecture en cours, verrou, état de l'add-on et de la ligne TMDb Helper) : aucune écriture
#   --appliquer  copie l'add-on (plan/am6b/kit/plugin.video.bandes.annonces), écrit addon_data/.../config.json (600, jeton jamais affiché),
#                active l'add-on (UpdateLocalAddons + Addons.SetAddonEnabled). Le service de l'add-on pose ensuite la ligne dans TMDb Helper.
#   --retour     désactive l'add-on, remet la ligne d'origine de TMDb Helper (copie .avant-bandes-annonces), supprime l'add-on et son addon_data
# Garde-fous : identité CoreELEC vérifiée avant toute écriture ; refus pendant une lecture ; KODI-VERROU posé SEULEMENT pendant l'écriture
#   (attente si un autre agent le tient) ; aucune commande CEC, aucun Clean, aucun redémarrage de Kodi. Hôte : COREELEC_HOST (secrets/media.env), puis COREELEC_HOST_SECOURS s'il est configuré.
set -euo pipefail
umask 077
PILE=/srv/media-stack; KIT=$PILE/plan/am6b/kit/plugin.video.bandes.annonces; VERROU=$PILE/KODI-VERROU
ID=plugin.video.bandes.annonces; ADDONS=/storage/.kodi/addons; AD=/storage/.kodi/userdata/addon_data/$ID
TMDBD=$ADDONS/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/items/database
TMDBH=$TMDBD/itemmeta_factories/concrete_classes/baseroutes.py; TMDBS=$TMDBD/details/storedmetadata.py
MODE=${1:-}; [[ $MODE == --simuler || $MODE == --appliquer || $MODE == --retour ]] || { echo "usage : $0 --simuler|--appliquer|--retour" >&2; exit 2; }
die() { echo "ERREUR : $*" >&2; exit 1; }; info() { echo "  $*"; }
TMP=$(mktemp -d /dev/shm/trailers-box.XXXXXX); VERROU_POSE=0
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
info "add-on : $(rs "[ -f $ADDONS/$ID/addon.xml ] && echo présent || echo absent") ; modifications TMDb Helper posées : $(rs "grep -c 'bandes-annonces: ' $TMDBH $TMDBS | tr '\n' ' '")"
[[ $MODE == --simuler ]] && { info "verrou : $( [[ -e $VERROU ]] && cat $VERROU || echo libre )"; echo "(simulation : rien écrit)"; exit 0; }
echo "== Verrou"
ATTENTE=${TRAILERS_ATTENTE_VERROU:-120}   # minutes
ecrit=0; for i in $(seq 1 $((ATTENTE * 30))); do
  if ( set -o noclobber; echo "agent trailers-box $(date +%FT%T) (add-on bandes-annonces)" > "$VERROU" ) 2>/dev/null; then ecrit=1; VERROU_POSE=1; break; fi
  (( i == 1 )) && info "verrou tenu par : $(cat $VERROU 2>/dev/null) : attente (jusqu'à $ATTENTE min)"; sleep 2
done
[[ $ecrit == 1 ]] || die "verrou toujours tenu après $ATTENTE min : rien écrit"
[[ $(rpc "$H" Player.GetActivePlayers) == "[]" ]] || die "lecture démarrée entre-temps : report"
if [[ $MODE == --appliquer ]]; then
  echo "== Écriture"
  TS=$(date +%Y%m%d-%H%M%S); SAUV=$PILE/sauvegardes/trailers-box-$TS; mkdir -p "$SAUV"
  for f in "$TMDBH" "$TMDBS"; do
    if rs "grep -q 'bandes-annonces: ' $f"; then rs "cat $f.avant-bandes-annonces" > "$SAUV/$(basename $f).avant" 2>/dev/null || true; else rs "cat $f" > "$SAUV/$(basename $f).avant"; fi
  done; info "copies avant : $SAUV/"
  rpc "$H" Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":false}" >/dev/null 2>&1 || true; sleep 2   # (ré)installation : le service redémarre avec la nouvelle version
  tar -C "$KIT/.." -cf - "$ID" | rs "rm -rf $ADDONS/$ID.new && mkdir -p $ADDONS/$ID.new && tar -C $ADDONS/$ID.new --strip-components=1 -xf - && rm -rf $ADDONS/$ID && mv $ADDONS/$ID.new $ADDONS/$ID && chown -R root:root $ADDONS/$ID"
  info "add-on copié"
  { printf '{"url": "http://10.0.0.10:8485", "token": "%s"}\n' "$(sec TRAILERS_TOKEN trailers.env)"; } | rs "mkdir -p $AD && chmod 700 $AD && cat > $AD/config.json.new && chmod 600 $AD/config.json.new && mv -f $AD/config.json.new $AD/config.json"
  info "config.json écrit (600)"
  rs "rm -f $TMDBD/details/__pycache__/storedmetadata.*.pyc $TMDBD/itemmeta_factories/concrete_classes/__pycache__/baseroutes.*.pyc"   # .pyc non revalidés par CoreELEC : retirés pour recompilation
  rs 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1 || true'; sleep 6
  info "activation : $(rpc "$H" Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":true}")"
  sleep 10
  info "NB : le service de TMDb Helper garde ses modules en mémoire ; les modifications ne jouent qu'après un redémarrage de Kodi (non fait ici)"
  info "modifications TMDb Helper : $(rs "grep -c 'bandes-annonces: ' $TMDBH $TMDBS | tr '\n' ' '")"
else
  echo "== Retour arrière"
  rpc "$H" Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":false}" >/dev/null || true; sleep 3
  for f in "$TMDBH" "$TMDBS"; do rs "[ -f $f.avant-bandes-annonces ] && cp $f.avant-bandes-annonces $f.new && mv -f $f.new $f && rm -f $f.avant-bandes-annonces || true"; done
  rs "rm -rf $ADDONS/$ID $AD; kodi-send --action=\"UpdateLocalAddons\" >/dev/null 2>&1 || true"
  info "modifications TMDb Helper restantes : $(rs "grep -c 'bandes-annonces: ' $TMDBH $TMDBS | tr '\n' ' '"), add-on supprimé"
fi
rm -f "$VERROU"; VERROU_POSE=0; echo "verrou levé"
