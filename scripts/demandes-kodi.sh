#!/bin/bash
# Déploie (ou retire) l'add-on « Mes demandes » + le hub « Mes demandes » d'Arctic Fuse 3 sur la box Kodi.
#   --appliquer : sauvegarde sur la box, installe plugin.video.mes.demandes, écrit son réglage (jeton 600), active le hub 1103
#   --retour    : désactive le hub, retire l'add-on et ses réglages (la sauvegarde reste)
# Exige le VERROU Kodi pris par l'appelant. Aucun redémarrage de Kodi, aucune commande CEC, aucun Clean.
# Secrets : mot de passe SSH par SSH_ASKPASS (fichier temporaire 600), jeton du service par stdin : jamais affichés.
set -euo pipefail
umask 077
PILE=/srv/media-stack; KIT=$PILE/plan/am6b/kit
MODE=${1:-}; [[ $MODE == --appliquer || $MODE == --retour ]] || { echo "usage : $0 --appliquer|--retour" >&2; exit 2; }
grep -q '^agent media-demandes' $PILE/KODI-VERROU 2>/dev/null || { echo "prendre d'abord le VERROU Kodi" >&2; exit 3; }
sec() { grep -m1 "^$1=" "$PILE/secrets/$2" | cut -d= -f2- | tr -d '\n'; }
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
sec COREELEC_PASSWORD media.env > $TMP/pw; printf '#!/bin/sh\ncat %s\n' $TMP/pw > $TMP/ap; chmod 700 $TMP/ap
H=${KH:-$(sec COREELEC_HOST media.env)}
rssh() { SSH_ASKPASS=$TMP/ap SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts \
  -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR root@$H "$@"; }
rpc() { python3 -I - "$1" "$2" "$H" <<'PY'
import json,sys,base64,urllib.request
e={}
for l in open('/srv/media-stack/secrets/apps.env'):
    if '=' in l and not l.startswith('#'): k,v=l.strip().split('=',1); e[k]=v
r=urllib.request.Request('http://%s:8080/jsonrpc'%sys.argv[3],data=json.dumps({'jsonrpc':'2.0','id':1,'method':sys.argv[1],'params':json.loads(sys.argv[2])}).encode(),headers={'Content-Type':'application/json','Authorization':'Basic '+base64.b64encode((e['KODI_WEB_USER']+':'+e['KODI_WEB_PASSWORD']).encode()).decode()})
print(json.dumps(json.load(urllib.request.urlopen(r,timeout=15)))[:200])
PY
}
[[ $(rssh hostname) == CoreELEC ]] && rssh 'grep -qi coreelec /etc/os-release' || { echo "hôte non CoreELEC : arrêt" >&2; exit 4; }
echo "cible : CoreELEC confirmé"
# revue-pm I-3 : aucune écriture (add-on, réglages, hub) pendant une lecture ; la régénération du skin exige en plus l'écran au repos (kodi-ecran-repos.py : lecture vide ET repos)
[[ $(rpc Player.GetActivePlayers '{}' | grep -o '"result": *\[[^]]' | wc -l) == 0 ]] || { echo "lecture en cours : rien n'est écrit (relancer hors lecture)" >&2; exit 5; }
AD=/storage/.kodi/userdata/profiles/home/addon_data
if [[ $MODE == --appliquer ]]; then
  B=/storage/backup-claude-$(date +%Y%m%d-%H%M%S)-demandes
  rssh "mkdir -p $B && cd $AD && tar cf $B/addon_data.tar script.skinvariables script.demande.media && echo sauvegarde : $B"
  tar -C $KIT --exclude=__pycache__ -cf - plugin.video.mes.demandes | rssh 'tar -C /storage/.kodi/addons -xf - && chmod -R go-w /storage/.kodi/addons/plugin.video.mes.demandes'
  printf '<settings version="2">\n  <setting id="service_url">http://10.0.0.10:8480</setting>\n  <setting id="service_token">%s</setting>\n</settings>\n' "$(sec DEMANDES_API_TOKEN demandes.env)" \
    | rssh "mkdir -p -m 700 $AD/plugin.video.mes.demandes && cat > $AD/plugin.video.mes.demandes/settings.xml && chmod 600 $AD/plugin.video.mes.demandes/settings.xml"
  rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1; sleep 4'
  rpc Addons.SetAddonEnabled '{"addonid":"plugin.video.mes.demandes","enabled":true}'
  rssh 'python3 -I - appliquer' < $KIT/hub-demandes.py
else
  rssh 'python3 -I - retour' < $KIT/hub-demandes.py
  rpc Addons.SetAddonEnabled '{"addonid":"plugin.video.mes.demandes","enabled":false}' || true
  rssh "rm -rf /storage/.kodi/addons/plugin.video.mes.demandes $AD/plugin.video.mes.demandes"
fi
python3 -I /srv/media-stack/scripts/kodi-ecran-repos.py && rssh 'kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)" >/dev/null 2>&1; echo régénération du skin demandée' || echo "écran pas au repos : buildtemplate NON lancé (relancer plus tard)"
