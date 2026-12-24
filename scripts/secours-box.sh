#!/usr/bin/env bash
# secours-box.sh : installe sur la box (CoreELEC) le MODE SECOURS (PC éteint, 20/12/2026) : plugin.video.stream.alldebrid 1.3.0, clé AllDebrid
# (fichier 600), patch SECOURS du bouton Lecture de la fiche (Arctic Fuse 3). La liste des titres AllDebrid n'est PAS poussée : le service de
# l'add-on la tire de la station (media-stream /secours/index) quand le PC est allumé.
#   --simuler    contrôles seulement (aucune écriture)
#   --verifier   état sur la box (add-on, clé, liste, patch du skin) : lecture seule
#   --appliquer  sauvegarde (box + station), add-on, clé, patch du skin ; ReloadSkin seulement si l'écran est au repos
#   --retour     remet l'add-on d'avant, retire la clé, la liste et le patch du skin (octet pour octet)
# Garde-fous : unité media-lot-soir-20261220 inactive (sinon refus) ; identité CoreELEC ; Player.GetActivePlayers vide ET System.IdleTime(600) ;
#   KODI-VERROU pris seulement pendant l'écriture ; kodi-ecran-repos.py avant tout ReloadSkin ; aucun Clean, aucun CEC, aucun changement de profil,
#   advancedsettings.xml et bouton marche intacts. La clé passe par l'entrée standard SSH (jamais en argument, jamais affichée).
set -euo pipefail
umask 077
PILE=/srv/media-stack; KIT=$PILE/plan/am6b/kit; ID=plugin.video.stream.alldebrid; VERROU=$PILE/KODI-VERROU
ADDONS=/storage/.kodi/addons; DATA=/storage/.kodi/userdata/addon_data/$ID; SKIN=${AF3_SKIN:-/storage/.kodi/addons/skin.arctic.fuse.3}/1080i/Includes_Actions.xml
MODE=${1:-}; [[ $MODE == --simuler || $MODE == --verifier || $MODE == --appliquer || $MODE == --retour ]] || { echo "usage : $0 --simuler|--verifier|--appliquer|--retour" >&2; exit 2; }
die() { echo "ERREUR : $*" >&2; exit 1; }; info() { echo "  $*"; }
TMP=$(mktemp -d /dev/shm/secours-box.XXXXXX); VERROU_POSE=0
nettoyer() { [[ $VERROU_POSE == 1 ]] && grep -q '^secours-box' "$VERROU" 2>/dev/null && rm -f "$VERROU"; rm -rf "$TMP"; }; trap nettoyer EXIT
sec() { grep -m1 "^$1=" "$PILE/secrets/$2" | cut -d= -f2- | tr -d '\r\n' || true; }
sec COREELEC_PASSWORD media.env > "$TMP/pw"; printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ask"; chmod 700 "$TMP/ask"
H=$(sec COREELEC_HOST media.env)
rs() { env SSH_ASKPASS="$TMP/ask" SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts \
  -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR root@"$H" "$@"; }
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
libre() { [[ $(rpc "$H" Player.GetActivePlayers) == "[]" ]] && [[ $(rpc "$H" XBMC.GetInfoBooleans '{"booleans":["System.IdleTime(600)"]}') == *true* ]]; }

echo "== Contrôles (box $H)"
[[ $(rs hostname) == CoreELEC ]] || die "hostname inattendu : ce n'est pas la box CoreELEC"
rs 'grep -q "^NAME=\"CoreELEC\"" /etc/os-release' || die "os-release : pas CoreELEC"
info "identité : CoreELEC confirmée"
info "add-on : $(rs "grep -o 'version=\"[0-9.]*\"' $ADDONS/$ID/addon.xml | sed -n 2p") ; clé : $(rs "[ -f $DATA/secours.cle ] && stat -c '%a' $DATA/secours.cle || echo absente") ; liste : $(rs "[ -f $DATA/secours-index.json ] && stat -c '%s octets' $DATA/secours-index.json || echo absente")"
info "patch skin : $(rs "cat $SKIN" | python3 -I $KIT/secours/patch-secours.py verifier /dev/stdin 2>/dev/null || true)"
[[ $MODE == --verifier ]] && exit 0
if systemctl is-active --quiet media-lot-soir-20261220; then
  [[ $MODE == --simuler ]] && info "ATTENTION : media-lot-soir-20261220 encore actif : --appliquer refuserait" || die "media-lot-soir-20261220 est actif : aucune écriture sur la box"
fi
if ! libre; then
  [[ $MODE == --simuler ]] && info "box pas au repos (lecture ou touche < 10 min) : --appliquer refuserait" || die "box pas au repos (Player.GetActivePlayers non vide ou System.IdleTime(600) faux) : report"
fi
info "verrou : $( [[ -e $VERROU ]] && cat "$VERROU" || echo libre )"
[[ $MODE == --simuler ]] && { echo "(simulation : rien écrit)"; exit 0; }

echo "== Verrou"
[[ -e $VERROU ]] && die "KODI-VERROU tenu par : $(cat "$VERROU") : rien écrit"
( set -o noclobber; echo "secours-box pid $$ $(date +%FT%T) (mode secours PC éteint)" > "$VERROU" ) 2>/dev/null || die "verrou pris par un autre agent entre-temps"; VERROU_POSE=1
libre || die "box plus au repos après la pose du verrou : report"
TS=$(date +%Y%m%d-%H%M%S); B=/storage/backup-claude-$TS-secours; ST=$PILE/sauvegardes/secours-box/$TS; mkdir -p "$ST"; chmod 700 "$ST"

if [[ $MODE == --appliquer ]]; then
  echo "== Sauvegarde"
  rs "mkdir -p $B && chmod 700 $B && cd $ADDONS && tar -cf $B/addon-avant.tar $ID && cp -p $SKIN $B/Includes_Actions.xml.avant"
  rs "cat $B/addon-avant.tar" > "$ST/addon-avant.tar"; rs "cat $SKIN" > "$ST/Includes_Actions.xml.avant"
  info "copies : box $B ; station $ST"
  echo "== Add-on 1.3.0"
  rpc "$H" Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":false}" >/dev/null 2>&1 || true; sleep 2
  tar -C "$KIT" --exclude=__pycache__ -cf - "$ID" | rs "rm -rf $ADDONS/$ID.new && mkdir -p $ADDONS/$ID.new && tar -C $ADDONS/$ID.new --strip-components=1 -xf - && rm -rf $ADDONS/$ID && mv $ADDONS/$ID.new $ADDONS/$ID"
  info "code copié"
  echo "== Clé AllDebrid (fichier 600, jamais affichée)"
  K=$(sec ALLDEBRID_API_KEY media.env); [[ -n $K ]] || die "ALLDEBRID_API_KEY vide"
  printf '%s' "$K" | rs "mkdir -p $DATA && chmod 700 $DATA && cat > $DATA/secours.cle.new && chmod 600 $DATA/secours.cle.new && mv -f $DATA/secours.cle.new $DATA/secours.cle"; unset K
  info "secours.cle : $(rs "stat -c '%a %U %s octets' $DATA/secours.cle")"
  rs 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1 || true'; sleep 6
  info "activation : $(rpc "$H" Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":true}")"
  echo "== Patch SECOURS du skin"
  rs "cat $SKIN" > "$TMP/IA.xml"; cp "$TMP/IA.xml" "$TMP/IA.avant"
  python3 -I "$KIT/secours/patch-secours.py" appliquer "$TMP/IA.xml"
  if ! cmp -s "$TMP/IA.xml" "$TMP/IA.avant"; then
    rs "cat > $SKIN.claude-new && mv -f $SKIN.claude-new $SKIN" < "$TMP/IA.xml"
    cmp -s <(rs "cat $SKIN") "$TMP/IA.xml" || die "relecture du skin différente"
    info "Includes_Actions.xml patché"
    if python3 -I "$PILE/scripts/kodi-ecran-repos.py" && libre; then rs 'kodi-send --action="ReloadSkin()" >/dev/null 2>&1'; info "ReloadSkin demandé (écran au repos)"; sleep 20
    else info "écran pas au repos : ReloadSkin NON fait (le patch agira au prochain rechargement du skin)"; fi
  else info "patch déjà présent"; fi
  echo "== Contrôle"
  for i in $(seq 1 30); do rs "[ -s $DATA/secours-index.json ]" && break; sleep 5; done
  info "add-on : $(rpc "$H" Addons.GetAddonDetails "{\"addonid\":\"$ID\",\"properties\":[\"version\",\"enabled\"]}")"
  info "liste : $(rs "[ -f $DATA/secours-index.json ] && stat -c '%s octets (%a)' $DATA/secours-index.json || echo 'pas encore reçue (le service la tire dans la minute qui suit le démarrage)'")"
  echo "retour : $0 --retour ; copies $B et $ST"
else
  echo "== Retour arrière"
  AV=$(ls -1d "$PILE"/sauvegardes/secours-box/*/ 2>/dev/null | tail -1); [[ -n $AV && -f $AV/addon-avant.tar ]] || die "aucune sauvegarde d'avant dans sauvegardes/secours-box/"
  rpc "$H" Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":false}" >/dev/null 2>&1 || true; sleep 2
  rs "rm -rf $ADDONS/$ID && cd $ADDONS && tar -xf -" < "$AV/addon-avant.tar"
  rs "rm -rf $DATA"
  rs "cat $SKIN" > "$TMP/IA.xml"; cp "$TMP/IA.xml" "$TMP/IA.avant"
  python3 -I "$KIT/secours/patch-secours.py" retour "$TMP/IA.xml"
  if ! cmp -s "$TMP/IA.xml" "$TMP/IA.avant"; then
    rs "cat > $SKIN.claude-new && mv -f $SKIN.claude-new $SKIN" < "$TMP/IA.xml"
    if python3 -I "$PILE/scripts/kodi-ecran-repos.py" && libre; then rs 'kodi-send --action="ReloadSkin()" >/dev/null 2>&1'; sleep 20; else info "ReloadSkin non fait : effet au prochain rechargement"; fi
  fi
  rs 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1 || true'; sleep 5
  info "activation : $(rpc "$H" Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":true}")"
  info "add-on remis : $(rs "grep -o 'version=\"[0-9.]*\"' $ADDONS/$ID/addon.xml | sed -n 2p")"
fi
rm -f "$VERROU"; VERROU_POSE=0; echo "verrou levé"
