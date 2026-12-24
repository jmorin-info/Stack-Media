#!/bin/bash
# Rangée d'accueil « En cours de téléchargement » (Arctic Fuse 3) + barre de progression sur les affiches (add-on plugin.video.mes.demandes 1.1.0).
#   --fichiers : sauvegarde sur la box, installe l'add-on (service, rangée, lecture) puis le redémarre par désactivation/activation (pas de redémarrage de Kodi)
#   --skin     : patch du skin (barre + libellé sur Layout_Poster) puis ReloadSkin()
#   --rangee   : ajoute la rangée en tête de l'accueil puis régénère les inclusions du skin
#   --tout     : les trois, dans cet ordre
#   --retour   : retire la rangée, le patch du skin, remet l'add-on 1.0.0 (sauvegarde la plus récente « rangee-demandes » de la box)
#   --etat     : lecture seule
# Exige le VERROU Kodi posé par l'appelant (ligne commençant par « rangee-demandes »). Aucune commande CEC, aucun Clean, aucun redémarrage de Kodi.
# Secrets : mot de passe SSH par SSH_ASKPASS (fichier temporaire 600) ; le jeton du service reste dans les réglages de l'add-on (non touchés).
set -euo pipefail
umask 077
PILE=/srv/media-stack; KIT=$PILE/plan/am6b/kit
MODE=${1:-}
case $MODE in --fichiers|--skin|--rangee|--tout|--retour|--etat) ;; *) echo "usage : $0 --fichiers|--skin|--rangee|--tout|--retour|--etat" >&2; exit 2;; esac
[[ $MODE == --etat ]] || grep -q '^rangee-demandes' $PILE/KODI-VERROU 2>/dev/null || { echo "prendre d'abord le VERROU Kodi (ligne « rangee-demandes … »)" >&2; exit 3; }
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
echo "cible : CoreELEC confirmé ($H)"
AD=/storage/.kodi/userdata/profiles/home/addon_data
N=$AD/script.skinvariables/nodes/skin.arctic.fuse.3
SK=/storage/.kodi/addons/skin.arctic.fuse.3/1080i
lecture() { [[ $(rpc Player.GetActivePlayers '{}' | grep -o '"result": *\[[^]]' | wc -l) == 0 ]]; }

sauvegarde() {
  B=/storage/backup-claude-$(date +%Y%m%d-%H%M%S)-rangee-demandes
  rssh "mkdir -p $B && tar cf $B/fichiers.tar -C /storage/.kodi/addons plugin.video.mes.demandes -C $AD script.skinvariables 2>/dev/null; cp -p $SK/Includes_Layouts.xml $B/ && echo sauvegarde : $B"
  S=$PILE/sauvegardes/kodi-$(date +%Y%m%d-%H%M%S)-rangee-demandes; mkdir -p $S; chmod 700 $S
  rssh "tar cf - -C $B ." | tar -C $S -xf - && echo "copie station : $S"
}
fichiers() {
  tar -C $KIT --exclude=__pycache__ -cf - plugin.video.mes.demandes | rssh 'tar -C /storage/.kodi/addons -xf - && chmod -R go-w /storage/.kodi/addons/plugin.video.mes.demandes'
  rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1; sleep 4'
  rpc Addons.SetAddonEnabled '{"addonid":"plugin.video.mes.demandes","enabled":false}'; sleep 2
  rpc Addons.SetAddonEnabled '{"addonid":"plugin.video.mes.demandes","enabled":true}'
  rssh 'grep -m1 "version=" /storage/.kodi/addons/plugin.video.mes.demandes/addon.xml | cut -c1-120'
}
# revue-pm I-3 : ReloadSkin et buildtemplate seulement hors lecture ET écran au repos (kodi-ecran-repos.py exige les deux)
recharger_skin() { if python3 -I /srv/media-stack/scripts/kodi-ecran-repos.py; then rssh "$1"; else echo "écran pas au repos ou lecture en cours : rechargement du skin NON lancé (relancer plus tard)"; fi; }
skin()    { rssh 'python3 -I - appliquer' < $KIT/skin-demandes/patch-skin.py; recharger_skin 'kodi-send --action="ReloadSkin()" >/dev/null 2>&1; echo ReloadSkin demandé'; }
rangee()  { rssh 'python3 -I - appliquer' < $KIT/rangee-demandes.py; if python3 -I /srv/media-stack/scripts/kodi-ecran-repos.py; then rssh 'kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)" >/dev/null 2>&1; echo régénération du skin demandée'; else echo "écran pas au repos : buildtemplate NON lancé (relancer plus tard)"; fi; }
case $MODE in
  --etat)
    rssh 'python3 -I - etat' < $KIT/skin-demandes/patch-skin.py; rssh 'python3 -I - etat' < $KIT/rangee-demandes.py
    rssh 'grep -m1 "version=" /storage/.kodi/addons/plugin.video.mes.demandes/addon.xml | cut -c1-120; ls /storage/.kodi/addons/plugin.video.mes.demandes' ;;
  --fichiers) lecture || { echo "lecture en cours : rien n'est écrit" >&2; exit 5; }; sauvegarde; fichiers ;;
  --skin)     lecture || { echo "lecture en cours : rien n'est écrit" >&2; exit 5; }; skin ;;
  --rangee)   lecture || { echo "lecture en cours : rien n'est écrit" >&2; exit 5; }; rangee ;;
  --tout)     lecture || { echo "lecture en cours : rien n'est écrit" >&2; exit 5; }; sauvegarde; fichiers; rangee; skin ;;
  --retour)
    lecture || { echo "lecture en cours : rien n'est écrit" >&2; exit 5; }   # revue-pm I-3
    rssh 'python3 -I - retour' < $KIT/rangee-demandes.py; rssh 'python3 -I - retour' < $KIT/skin-demandes/patch-skin.py
    recharger_skin 'kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)" >/dev/null 2>&1; sleep 3; kodi-send --action="ReloadSkin()" >/dev/null 2>&1'
    echo "Pour l'add-on 1.0.0 : restaurer plugin.video.mes.demandes depuis fichiers.tar de la sauvegarde « rangee-demandes » (ou le kit de sauvegardes/rangee-demandes-20261214-avant/) puis rpc Addons.SetAddonEnabled faux/vrai." ;;
esac
