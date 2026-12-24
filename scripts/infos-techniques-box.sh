#!/usr/bin/env bash
# infos-techniques-box.sh : installe sur la box (CoreELEC) le panneau « Infos techniques » (20/12/2026) :
#   - add-on script.infos.techniques 1.0.0 (kit) ; lecture seule, rien ne tourne tant que le panneau est fermé
#   - ligne « Infos techniques » dans le panneau Vidéo de l'OSD (patch INFOS-TECH, Custom_1148_OSD_VideoStreams.xml)
#   - indice « appuyer bas : liste de lecture » remonté en zone sûre (patch HINT-OSD, DialogSeekBar.xml)
#   - touche jaune en lecture plein écran = le panneau (patch INFOS-TECH-TOUCHE, keymaps/remote.xml du profil home)
#   --simuler | --verifier (lecture seule) | --appliquer | --retour
# Garde-fous : identité CoreELEC ; Player.GetActivePlayers vide ET System.IdleTime(600) ; KODI-VERROU pendant l'écriture ; sauvegarde box + station
#   (sauvegardes/infos-techniques/<TS>/) ; kodi-ecran-repos.py avant tout ReloadSkin ; jamais de Clean, de CEC, de changement de profil ;
#   advancedsettings.xml, bouton marche et points de reprise intacts. Un fichier modifié est relu après écriture.
# Si le skin n'est pas rechargé (écran pas au repos), les patchs agiront au prochain rechargement : « déployé, à valider ».
set -euo pipefail
umask 077
PILE=/srv/media-stack; KIT=$PILE/plan/am6b/kit; ID=script.infos.techniques; VERROU=$PILE/KODI-VERROU
ADD=/storage/.kodi/addons; DEST=/storage/.kodi/addons/script.infos.techniques; SK=/storage/.kodi/addons/skin.arctic.fuse.3/1080i; KM=/storage/.kodi/userdata/profiles/home/keymaps/remote.xml
MODE=${1:-}; [[ $MODE == --simuler || $MODE == --verifier || $MODE == --appliquer || $MODE == --retour ]] || { echo "usage : $0 --simuler|--verifier|--appliquer|--retour" >&2; exit 2; }
die() { echo "ERREUR : $*" >&2; exit 1; }; info() { echo "  $*"; }
TMP=$(mktemp -d /dev/shm/infos-tech.XXXXXX); VERROU_POSE=0
nettoyer() { [[ $VERROU_POSE == 1 ]] && grep -q '^infos-techniques-box' "$VERROU" 2>/dev/null && rm -f "$VERROU"; rm -f "$TMP"/*; rmdir "$TMP" 2>/dev/null || true; }; trap nettoyer EXIT
sec() { grep -m1 "^$1=" "$PILE/secrets/$2" | cut -d= -f2- | tr -d '\r\n' || true; }
sec COREELEC_PASSWORD media.env > "$TMP/pw"; printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ask"; chmod 700 "$TMP/ask"
H=$(sec COREELEC_HOST media.env)
rsin() { env SSH_ASKPASS="$TMP/ask" SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts \
  -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR root@"$H" "$@"; }
rs() { rsin "$@" </dev/null; }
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
libre() { [[ $(rpc "$H" Player.GetActivePlayers) == "[]" ]] && [[ $(rpc "$H" XBMC.GetInfoBooleans "{\"booleans\":[\"System.IdleTime(${BOX_IDLE_S:-600})\"]}") == *true* ]]; }
# nom|script du kit|fichier de la box
PATCHS=("indice OSD|$KIT/af3-patchs/patch-hint-osd.py|$SK/DialogSeekBar.xml" "ligne Infos techniques|$KIT/af3-patchs/patch-infos-techniques.py|$SK/Custom_1148_OSD_VideoStreams.xml"
        "touche jaune|$KIT/af3-patchs/patch-keymap-jaune.py|$KM")

echo "== Contrôles (box $H)"
[[ $(rs hostname) == CoreELEC ]] || die "hostname inattendu : ce n'est pas la box CoreELEC"
rs 'grep -q "^NAME=\"CoreELEC\"" /etc/os-release' || die "os-release : pas CoreELEC"
info "identité : CoreELEC confirmée"
info "add-on : $(rs "grep -o 'version=\"[0-9.]*\"' $DEST/addon.xml 2>/dev/null | sed -n 2p" || true)"
for p in "${PATCHS[@]}"; do IFS='|' read -r nom sc f <<< "$p"; rs "cat $f" > "$TMP/v.xml"; info "$nom : $(python3 -I "$sc" verifier "$TMP/v.xml" 2>&1 || true)"; done
[[ $MODE == --verifier ]] && exit 0
if systemctl is-active --quiet 'media-lot-soir-20261220*'; then
  [[ $MODE == --simuler ]] && info "ATTENTION : un lot media-lot-soir-20261220* est actif : --appliquer refuserait" || die "un lot media-lot-soir-20261220* est actif : aucune écriture"
fi
if ! libre; then
  [[ $MODE == --simuler ]] && info "box pas au repos (lecture ou touche < 10 min) : --appliquer refuserait" || die "box pas au repos : report"
fi
[[ $MODE == --simuler ]] && { echo "(simulation : rien écrit)"; exit 0; }

echo "== Verrou"
[[ -e $VERROU ]] && die "KODI-VERROU tenu par : $(cat "$VERROU") : rien écrit"
( set -o noclobber; echo "infos-techniques-box pid $$ $(date +%FT%T)" > "$VERROU" ) 2>/dev/null || die "verrou pris entre-temps"; VERROU_POSE=1
libre || die "box plus au repos après la pose du verrou : report"
TS=$(date +%Y%m%d-%H%M%S); B=/storage/backup-claude-$TS-infos-tech; ST=$PILE/sauvegardes/infos-techniques/$TS; mkdir -p "$ST"; chmod 700 "$ST"

if [[ $MODE == --appliquer ]]; then
  echo "== Sauvegarde"
  rs "mkdir -p $B && chmod 700 $B && cp -p $SK/DialogSeekBar.xml $SK/Custom_1148_OSD_VideoStreams.xml $KM $B/ && ls $B"
  for f in DialogSeekBar.xml Custom_1148_OSD_VideoStreams.xml; do rs "cat $SK/$f" > "$ST/$f.avant"; done; rs "cat $KM" > "$ST/remote.xml.avant"
  info "copies : box $B ; station $ST"
  echo "== Add-on $ID"
  tar -C "$KIT" --exclude=__pycache__ -cf - "$ID" | rsin "mkdir -p $DEST.new && tar -C $DEST.new --strip-components=1 -xf - && chmod -R go-w $DEST.new && mv $DEST.new $DEST.nouveau && { [ ! -d $DEST ] || mv $DEST $DEST.ancien; } && mv $DEST.nouveau $DEST"
  info "code copié (l'éventuel ancien dossier reste en $DEST.ancien, hors des add-ons : à supprimer à la main)"
  rs 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1 || true'; sleep 5
  info "activation : $(rpc "$H" Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":true}")"
  info "add-on : $(rpc "$H" Addons.GetAddonDetails "{\"addonid\":\"$ID\",\"properties\":[\"version\",\"enabled\"]}")"
  echo "== Patchs (skin, keymap)"; N=0
  for p in "${PATCHS[@]}"; do IFS='|' read -r nom sc f <<< "$p"
    rs "cat $f" > "$TMP/c.xml"; cp "$TMP/c.xml" "$TMP/c.avant"
    python3 -I "$sc" appliquer "$TMP/c.xml" >/dev/null || die "échec du patch « $nom » sur copie : rien envoyé pour celui-ci"
    if cmp -s "$TMP/c.xml" "$TMP/c.avant"; then info "$nom : déjà posé"; continue; fi
    rsin "cat > $f.claude-new && mv -f $f.claude-new $f" < "$TMP/c.xml"
    cmp -s <(rs "cat $f") "$TMP/c.xml" || die "relecture différente : $f (retour : $0 --retour)"
    info "$nom : posé"; N=$((N+1))
  done
  rs 'kodi-send --action="Action(reloadkeymaps)" >/dev/null 2>&1 || true'
  if [[ $N -gt 0 ]]; then
    if python3 -I "$PILE/scripts/kodi-ecran-repos.py" && libre; then rs 'kodi-send --action="ReloadSkin()" >/dev/null 2>&1'; info "ReloadSkin demandé (écran au repos)"; sleep 25
    else info "écran pas au repos : ReloadSkin NON fait (les patchs agiront au prochain rechargement du skin)"; fi
  fi
  echo "retour : $0 --retour ; copies $B et $ST"
else
  echo "== Retour arrière"; N=0
  for p in "${PATCHS[@]}"; do IFS='|' read -r nom sc f <<< "$p"
    rs "cat $f" > "$TMP/c.xml"; cp "$TMP/c.xml" "$TMP/c.avant"
    python3 -I "$sc" retour "$TMP/c.xml" >/dev/null || die "échec du retour « $nom »"
    if ! cmp -s "$TMP/c.xml" "$TMP/c.avant"; then rsin "cat > $f.claude-new && mv -f $f.claude-new $f" < "$TMP/c.xml"; info "$nom : retiré"; N=$((N+1)); fi
  done
  rpc "$H" Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":false}" >/dev/null 2>&1 || true
  rs "[ ! -d $DEST ] || mv $DEST /storage/backup-claude-$TS-infos-tech-addon-retire"
  rs 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1 || true'
  rs 'kodi-send --action="Action(reloadkeymaps)" >/dev/null 2>&1 || true'
  if [[ $N -gt 0 ]]; then
    if python3 -I "$PILE/scripts/kodi-ecran-repos.py" && libre; then rs 'kodi-send --action="ReloadSkin()" >/dev/null 2>&1'; sleep 20; else info "ReloadSkin non fait : effet au prochain rechargement"; fi
  fi
fi
rm -f "$VERROU"; VERROU_POSE=0; echo "verrou levé"
