#!/bin/bash
# Badges de disponibilité + boîte adaptée + sources de rangées « suggestions » sur la box AM6B+ (14/12/2026).
#   --etat       : lecture seule
#   --fichiers   : sauvegarde, installe plugin.video.mes.suggestions (nouveau) + script.demande.media 1.1.0 + lecteur TMDb Helper « Demander », active (UpdateLocalAddons + Addons.SetAddonEnabled)
#   --skin       : patch Arctic Fuse 3 (badge en haut des affiches Poster/Landscape + bandeau en tête de la fiche) puis ReloadSkin()
#   --tout       : sauvegarde + fichiers + skin
#   --retour     : retire le patch du skin, supprime l'add-on suggestions, remet script.demande.media 1.0.0 et le lecteur d'origine
#   --capture N  : capture d'écran de l'écran actuel -> plan/am6b/captures/N.png (aucune navigation)
# Exige le VERROU Kodi posé par l'appelant (ligne commençant par « dispo-badges »), aucune lecture en cours (sauf --etat / --capture).
# Aucune commande CEC, aucun Clean, aucun redémarrage de Kodi. Secrets : mot de passe SSH par SSH_ASKPASS (fichier temporaire 600).
set -euo pipefail
umask 077
PILE=/srv/media-stack; KIT=$PILE/plan/am6b/kit
MODE=${1:-}
case $MODE in --etat|--fichiers|--skin|--tout|--retour|--capture) ;; *) echo "usage : $0 --etat|--fichiers|--skin|--tout|--retour|--capture NOM" >&2; exit 2;; esac
[[ $MODE == --etat || $MODE == --capture ]] || grep -q '^dispo-badges' $PILE/KODI-VERROU 2>/dev/null || { echo "prendre d'abord le VERROU Kodi (ligne « dispo-badges … »)" >&2; exit 3; }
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
TH=$AD/plugin.video.themoviedb.helper
SK=/storage/.kodi/addons/skin.arctic.fuse.3/1080i
lecture() { [[ $(rpc Player.GetActivePlayers '{}' | grep -o '"result": *\[[^]]' | wc -l) == 0 ]]; }

sauvegarde() {
  B=/storage/backup-claude-$(date +%Y%m%d-%H%M%S)-dispo-badges
  rssh "mkdir -p $B && tar cf $B/fichiers.tar -C /storage/.kodi/addons script.demande.media plugin.video.mes.suggestions 2>/dev/null; cp -p $SK/Includes_Layouts.xml $SK/DialogVideoInfo.xml $B/; cp -p $TH/players/demande_media.json $B/ 2>/dev/null; echo sauvegarde : $B"
  S=$PILE/sauvegardes/kodi-$(date +%Y%m%d-%H%M%S)-dispo-badges; mkdir -p $S; chmod 700 $S
  rssh "tar cf - -C $B ." | tar -C $S -xf - && echo "copie station : $S"
}
fichiers() {
  tar -C $KIT --exclude=__pycache__ -cf - plugin.video.mes.suggestions script.demande.media | rssh 'tar -C /storage/.kodi/addons -xf - && chmod -R go-w /storage/.kodi/addons/plugin.video.mes.suggestions /storage/.kodi/addons/script.demande.media'
  # V1-03 (18/12/2026) : le lecteur TMDb Helper « Demander » (demande_media.json) n'est plus installé : non résoluble, il passait par
  # dummy.mp4 (bascules HDMI, boucles). « Demander » se fait par les boîtes de plugin.video.stream.alldebrid (RunScript, sans dummy).
  rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1; sleep 5'
  rpc Addons.SetAddonEnabled '{"addonid":"plugin.video.mes.suggestions","enabled":true}'
  rpc Addons.SetAddonEnabled '{"addonid":"script.demande.media","enabled":false}'; sleep 2
  rpc Addons.SetAddonEnabled '{"addonid":"script.demande.media","enabled":true}'
  rssh 'for a in plugin.video.mes.suggestions script.demande.media; do grep -o "<addon[^>]*" /storage/.kodi/addons/$a/addon.xml | grep -m1 -o " version=\"[^\"]*\""; done'
}
# revue-pm I-3 : ReloadSkin seulement hors lecture ET écran au repos (kodi-ecran-repos.py exige les deux)
recharger_skin() { if python3 -I /srv/media-stack/scripts/kodi-ecran-repos.py; then rssh "$1"; else echo "écran pas au repos ou lecture en cours : rechargement du skin NON lancé (relancer plus tard)"; fi; }
skin() { rssh 'python3 -I - appliquer' < $KIT/skin-dispo/patch-skin.py; recharger_skin 'kodi-send --action="ReloadSkin()" >/dev/null 2>&1; echo ReloadSkin demandé'; }
case $MODE in
  --etat)
    rssh 'python3 -I - etat' < $KIT/skin-dispo/patch-skin.py
    rssh 'for a in plugin.video.mes.suggestions script.demande.media plugin.video.mes.demandes plugin.video.stream.alldebrid; do printf "%s : " $a; { grep -o "<addon[^>]*" /storage/.kodi/addons/$a/addon.xml | grep -m1 -o " version=\"[^\"]*\""; } 2>/dev/null || echo absent; done' ;;
  --capture)
    NOM=${2:?nom}; rssh "rm -f /storage/screenshots/dispo-$NOM.png; kodi-send --action='TakeScreenshot(/storage/screenshots/dispo-$NOM.png,sync)' >/dev/null 2>&1; sleep 2; cat /storage/screenshots/dispo-$NOM.png" > $PILE/plan/am6b/captures/$NOM.png
    ls -l $PILE/plan/am6b/captures/$NOM.png ;;
  --fichiers) lecture || { echo "lecture en cours : rien n'est écrit" >&2; exit 5; }; sauvegarde; fichiers ;;
  --skin)     lecture || { echo "lecture en cours : rien n'est écrit" >&2; exit 5; }; skin ;;
  --tout)     lecture || { echo "lecture en cours : rien n'est écrit" >&2; exit 5; }; sauvegarde; fichiers; skin ;;
  --retour)
    lecture || { echo "lecture en cours : rien n'est écrit" >&2; exit 5; }   # revue-pm I-3
    rssh 'python3 -I - retour' < $KIT/skin-dispo/patch-skin.py
    rpc Addons.SetAddonEnabled '{"addonid":"plugin.video.mes.suggestions","enabled":false}'
    rssh 'rm -rf /storage/.kodi/addons/plugin.video.mes.suggestions'; recharger_skin 'kodi-send --action="ReloadSkin()" >/dev/null 2>&1'
    echo "Pour script.demande.media 1.0.0 et le lecteur d'origine : restaurer fichiers.tar et demande_media.json de la sauvegarde « dispo-badges » la plus récente (box : /storage/backup-claude-*-dispo-badges, station : sauvegardes/kodi-*-dispo-badges)." ;;
esac
