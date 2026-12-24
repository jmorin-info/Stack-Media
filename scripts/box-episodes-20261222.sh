#!/usr/bin/env bash
# box-episodes-20261222.sh : « passage à l'épisode suivant plus fluide » sur la box AM6B+ (demande de jmorin du 22/12/2026).
#
# Ce qui est posé (détail et raisons : plan/am6b/CONFIG-APPLIQUEE.md § 70, plan/GUIDE-EXPLOITATION.md « Épisode suivant ») :
#   1. service.reperes.saut 1.3.0 (kit) : suite calculée sur la médiathèque et donnée à Up Next (intégration officielle upnext_data),
#      message quand il n'y a pas de suite, lecture anticipée du fichier suivant, pistes choisies à la main reprises, action
#      RunScript(service.reperes.saut,suivant), correctif du TypeError de 1.2.1 ;
#   2. Up Next (profils home et enfants) : includeWatched=true (revisionnage), enablePlaylist=true (listes « Lire à partir d'ici »),
#      home seulement : autoPlayCreditsTime=15 (au générique connu : lecture de la suite 15 s après son début) ;
#   3. TMDb Helper : NON modifié (un patch « pas de liste de saison » a été essayé le 22/12 puis retiré : sans sa liste, TMDb Helper
#      lance l'adresse plugin:// et Kodi ne reconnaît plus l'épisode de la médiathèque ; c'est le service qui retire la liste) ;
#      la sauvegarde contient toujours son fichier kodi.py et --retour le remet tel quel ;
#   4. keymap userdata/keymaps/zz-episode-suivant.xml (touches pageup, channel_up, next_track en lecture = épisode suivant) ;
#   5. Arctic Fuse 3 : patch OSD-SUIVANT (kit af3-patchs/patch-osd-suivant.py, bouton ⏭ de l'OSD), puis ReloadSkin écran au repos.
#
# Modes :
#   --verifier   LECTURE SEULE : état des 5 points.
#   --simuler    ce que ferait --appliquer (rien n'est écrit).
#   --appliquer  box libre (aucune lecture, pause comprise, et 120 s sans appui), sous KODI-VERROU ; copie sur la box
#                /storage/backup-claude-<TS>-episodes/ et sur la station /var/lib/autre-service/sauvegardes/box-episodes-20261222/<TS>/ ;
#                ReloadSkin seulement si l'écran est au repos (kodi-ecran-repos.py), media-ecran-noir.timer suspendu pendant ce temps.
#   --retour TS  remet l'état de la sauvegarde TS (mêmes gardes) : add-on 1.2.1, réglages d'Up Next, TMDb Helper, keymap retirée,
#                patch de l'OSD retiré (ReloadSkin écran au repos, sinon le dit).
# Jamais : CEC, changement de profil, VideoLibrary.Clean, advancedsettings.xml, /flash, `paste`. Secrets jamais affichés.
set -euo pipefail
P=/srv/media-stack; KIT=$P/plan/am6b/kit; V=$P/KODI-VERROU; RPC=$P/outils/box/kodi-rpc.py
SB=/var/lib/autre-service/sauvegardes/box-episodes-20261222
ADD=/storage/.kodi/addons; HOME_P=/storage/.kodi/userdata/profiles/home; ENF_P=/storage/.kodi/userdata/profiles/enfants
UN_H=$HOME_P/addon_data/service.upnext/settings.xml; UN_E=$ENF_P/addon_data/service.upnext/settings.xml
TK=$ADD/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/player/dialog/item/kodi.py
IA=$ADD/skin.arctic.fuse.3/1080i/Includes_Actions.xml
KM=/storage/.kodi/userdata/keymaps/zz-episode-suivant.xml
MODE=${1:-}; ARG=${2:-}
case $MODE in --verifier|--simuler|--appliquer) [[ $# -eq 1 ]] ;; --retour) [[ $ARG =~ ^[0-9]{8}-[0-9]{6}$ ]] ;; *) false ;; esac ||
  { echo "usage : $0 --verifier | --simuler | --appliquer | --retour AAAAMMJJ-HHMMSS" >&2; exit 2; }
TS=$(date +%Y%m%d-%H%M%S)
TMP=$(mktemp -d /dev/shm/box-episodes.XXXXXX); chmod 700 "$TMP"; PRIS=0
fin() { local rc=$?; [[ $PRIS == 1 ]] && grep -q "^box-episodes pid $$ " "$V" 2>/dev/null && rm -f "$V"
        [[ -n ${TIMER_ARRETE:-} ]] && systemctl start media-ecran-noir.timer 2>/dev/null; rm -rf "$TMP"; exit $rc; }
trap fin EXIT; trap 'exit 143' TERM INT
grep -m1 '^COREELEC_PASSWORD=' $P/secrets/media.env | cut -d= -f2- | tr -d '\r\n' > "$TMP/pw"; chmod 600 "$TMP/pw"
printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ap"; chmod 700 "$TMP/ap"
H=$(grep -m1 '^COREELEC_HOST=' $P/secrets/media.env | cut -d= -f2- | tr -d '\r\n')
rssh() { SSH_ASKPASS=$TMP/ap SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o UserKnownHostsFile=$P/config/kodi-ssh/known_hosts \
  -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR \
  -o ControlMaster=auto -o "ControlPath=$TMP/cm" -o ControlPersist=120 root@"$H" "$@"; }
rpc() { python3 -I "$RPC" "$@"; }
dit() { echo "  $*"; }

lecture_vide() { rpc Player.GetActivePlayers | grep -q '"result": \[\]'; }
box_libre() { lecture_vide && python3 -I -c "import sys; sys.path.insert(0,'$P/scripts'); import lib_commun as lc; sys.exit(0 if lc.kodi_libre(120) else 1)"; }
dmesg_n() { rssh 'dmesg | grep -ciE "soft lockup|vfree\(\)|Internal error" || true' </dev/null; }
controle_cible() { rssh 'grep -q CoreELEC /etc/os-release && hostname' </dev/null >/dev/null || { echo "cible inattendue (pas CoreELEC) : rien fait" >&2; exit 1; }; }

# réglage d'un settings.xml (format 2) : régler FICHIER CLE VALEUR (sur une copie locale)
regler() { python3 -I - "$1" "$2" "$3" <<'EOF'
import re, sys
f, k, v = sys.argv[1:4]
s = open(f, encoding="utf-8").read()
pat = re.compile(r'<setting id="%s"(?: default="true")?>[^<]*</setting>' % re.escape(k))
new = '<setting id="%s">%s</setting>' % (k, v)
if pat.search(s):
    s = pat.sub(new, s, count=1)
else:
    s = s.replace("</settings>", "    %s\n</settings>" % new, 1)
open(f, "w", encoding="utf-8").write(s)
EOF
}
lire_reglage() { python3 -I -c "import re,sys; m=re.search(r'<setting id=\"%s\"(?: default=\"true\")?>([^<]*)</setting>'%sys.argv[2], open(sys.argv[1],encoding='utf-8').read()); print(m.group(1) if m else '(défaut)')" "$1" "$2"; }

verifier() {
  local e=0 v
  v=$(rpc Addons.GetAddonDetails '{"addonid":"service.reperes.saut","properties":["version","enabled"]}' | grep -o '"version": "[0-9.]*"' || true)
  [[ $v == *1.3.0* ]] && dit "OK service.reperes.saut 1.3.0" || { dit "ÉCART service.reperes.saut : $v"; e=1; }
  rssh "cat $UN_H" </dev/null > "$TMP/unh.xml"; rssh "cat $UN_E 2>/dev/null || true" </dev/null > "$TMP/une.xml"
  for k in includeWatched enablePlaylist autoPlayCreditsTime; do dit "Up Next home : $k = $(lire_reglage "$TMP/unh.xml" $k)"; done
  for k in includeWatched enablePlaylist; do dit "Up Next enfants : $k = $(lire_reglage "$TMP/une.xml" $k)"; done
  v=$(rssh "grep -c 'TMDBH-SUITE' $TK || true" </dev/null)
  [[ $v == 0 ]] && dit "OK TMDb Helper d'origine" || { dit "ÉCART TMDb Helper : patch TMDBH-SUITE présent (retirer : --retour)"; e=1; }
  rssh "cat $IA" </dev/null > "$TMP/ia.xml"; v=$(python3 -I "$KIT/af3-patchs/patch-osd-suivant.py" verifier "$TMP/ia.xml")
  [[ $v == present ]] && dit "OK OSD-SUIVANT" || { dit "ÉCART OSD-SUIVANT $v"; e=1; }
  v=$(rssh "{ md5sum < $KM; } 2>/dev/null || true" </dev/null | cut -d' ' -f1)
  [[ $v == "$(md5sum < "$KIT/episode-suivant/zz-episode-suivant.xml" | cut -d' ' -f1)" ]] && dit "OK keymap zz-episode-suivant.xml" || { dit "ÉCART keymap"; e=1; }
  return $e
}

garde() {
  controle_cible
  box_libre || { echo "box occupée (lecture, pause comprise, ou appui depuis moins de 120 s) : rien écrit, relancer plus tard" >&2; exit 3; }
  ( set -o noclobber; echo "box-episodes pid $$ $(date '+%F %T')" > "$V" ) 2>/dev/null || { echo "KODI-VERROU présent : rien écrit" >&2; exit 3; }
  PRIS=1
  box_libre || { echo "box occupée après la prise du verrou : rien écrit" >&2; exit 3; }
  D0=$(dmesg_n); dit "dmesg (soft lockup / vfree / Internal error) avant : $D0"
}

sauvegarder() {
  local B=/storage/backup-claude-$TS-episodes
  rssh "mkdir -p $B && cd / && tar cf $B/avant.tar --exclude=__pycache__ ${ADD#/}/service.reperes.saut ${UN_H#/} \$(ls ${UN_E#/} 2>/dev/null) ${TK#/} ${IA#/} \$(ls ${KM#/} 2>/dev/null) && ls -l $B" </dev/null | sed 's/^/  box : /'
  mkdir -p "$SB/$TS"; rssh "cat $B/avant.tar" </dev/null > "$SB/$TS/avant.tar"; dit "station : $SB/$TS/avant.tar ($(stat -c %s "$SB/$TS/avant.tar") o)"
}

redemarrer_addon() {  # $1 addonid : désactivé puis réactivé (service relancé, réglages relus)
  rpc Addons.SetAddonEnabled "{\"addonid\":\"$1\",\"enabled\":false}" >/dev/null; sleep 2
  rpc Addons.SetAddonEnabled "{\"addonid\":\"$1\",\"enabled\":true}" >/dev/null; sleep 3
}

recharger_skin() {
  if python3 -I $P/scripts/kodi-ecran-repos.py && lecture_vide; then
    if systemctl is-active --quiet media-ecran-noir.timer; then systemctl stop media-ecran-noir.timer; TIMER_ARRETE=1; fi
    timeout 30 $P/outils/box/kodi-rssh.sh 'kodi-send --action="ReloadSkin()" >/dev/null 2>&1' || true; sleep 20
    dit "ReloadSkin fait"
    [[ -n ${TIMER_ARRETE:-} ]] && { systemctl start media-ecran-noir.timer; TIMER_ARRETE=; dit "media-ecran-noir.timer réactivé"; }
  else
    dit "écran pas au repos : skin NON rechargé ; à faire plus tard : $P/outils/box/reloadskin-quand-repos.sh"
  fi
}

appliquer() {   # $1 = 1 écrire, 0 simuler
  local w=$1
  echo "== 1. service.reperes.saut 1.3.0"
  if [[ $w == 1 ]]; then
    tar -C "$KIT" --exclude=__pycache__ -cf - service.reperes.saut | rssh "rm -rf $ADD/service.reperes.saut && tar -C $ADD -xf - && chmod -R go-w $ADD/service.reperes.saut"
    rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null' </dev/null; sleep 4; redemarrer_addon service.reperes.saut
    rssh 'grep -a "service.reperes.saut\] service démarré" /storage/.kodi/temp/kodi.log | tail -1' </dev/null | sed 's/^/  /'
  else dit "le kit 1.3.0 remplacerait l'add-on installé"; fi
  echo "== 2. Up Next"
  rssh "cat $UN_H" </dev/null > "$TMP/unh.xml"; cp "$TMP/unh.xml" "$TMP/unh.avant"
  regler "$TMP/unh.xml" includeWatched true; regler "$TMP/unh.xml" enablePlaylist true; regler "$TMP/unh.xml" autoPlayCreditsTime 15
  rssh "cat $UN_E 2>/dev/null || true" </dev/null > "$TMP/une.xml"; cp "$TMP/une.xml" "$TMP/une.avant"
  [[ -s $TMP/une.xml ]] && { regler "$TMP/une.xml" includeWatched true; regler "$TMP/une.xml" enablePlaylist true; }
  diff "$TMP/unh.avant" "$TMP/unh.xml" | sed 's/^/  home : /' || true; diff "$TMP/une.avant" "$TMP/une.xml" | sed 's/^/  enfants : /' || true
  if [[ $w == 1 ]]; then
    rpc Addons.SetAddonEnabled '{"addonid":"service.upnext","enabled":false}' >/dev/null; sleep 2
    rssh "cat > $UN_H.claude-new && mv -f $UN_H.claude-new $UN_H" < "$TMP/unh.xml"
    [[ -s $TMP/une.xml ]] && rssh "cat > $UN_E.claude-new && mv -f $UN_E.claude-new $UN_E" < "$TMP/une.xml"
    rpc Addons.SetAddonEnabled '{"addonid":"service.upnext","enabled":true}' >/dev/null; sleep 3
  fi
  echo "== 4. keymap"
  if [[ $w == 1 ]]; then rssh "mkdir -p $(dirname $KM) && cat > $KM.claude-new && mv -f $KM.claude-new $KM && kodi-send --action='Action(reloadkeymaps)' >/dev/null" < "$KIT/episode-suivant/zz-episode-suivant.xml"; dit "posée, keymaps rechargées"
  else dit "serait posée : $KM"; fi
  echo "== 5. Arctic Fuse 3 OSD-SUIVANT"
  rssh "cat $IA" </dev/null > "$TMP/ia.xml"; cp "$TMP/ia.xml" "$TMP/ia.avant"
  python3 -I "$KIT/af3-patchs/patch-osd-suivant.py" appliquer "$TMP/ia.xml" >/dev/null
  if cmp -s "$TMP/ia.xml" "$TMP/ia.avant"; then dit "déjà posé"
  elif [[ $w == 1 ]]; then rssh "cat > $IA.claude-new && mv -f $IA.claude-new $IA" < "$TMP/ia.xml"; dit "posé"; recharger_skin
  else dit "serait posé (puis ReloadSkin écran au repos)"; fi
}

retour() {
  local T=$SB/$ARG/avant.tar R=$TMP/r
  [[ -s $T ]] || { echo "sauvegarde introuvable : $T" >&2; exit 2; }
  mkdir -p "$R"; tar -C "$R" -xf "$T"
  echo "== add-on service.reperes.saut remis"
  tar -C "$R/${ADD#/}" -cf - service.reperes.saut | rssh "rm -rf $ADD/service.reperes.saut && tar -C $ADD -xf -"
  rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null' </dev/null; sleep 4; redemarrer_addon service.reperes.saut
  echo "== réglages d'Up Next remis"
  rpc Addons.SetAddonEnabled '{"addonid":"service.upnext","enabled":false}' >/dev/null; sleep 2
  rssh "cat > $UN_H" < "$R/${UN_H#/}"; [[ -s $R/${UN_E#/} ]] && rssh "cat > $UN_E" < "$R/${UN_E#/}"
  rpc Addons.SetAddonEnabled '{"addonid":"service.upnext","enabled":true}' >/dev/null
  echo "== TMDb Helper remis"; rssh "cat > $TK && rm -f $(dirname $TK)/__pycache__/kodi.*" < "$R/${TK#/}"; redemarrer_addon plugin.video.themoviedb.helper
  echo "== keymap"; if [[ -s $R/${KM#/} ]]; then rssh "cat > $KM" < "$R/${KM#/}"; else rssh "rm -f $KM" </dev/null; fi
  rssh "kodi-send --action='Action(reloadkeymaps)' >/dev/null" </dev/null
  echo "== OSD"; rssh "cat > $IA" < "$R/${IA#/}"; recharger_skin
}

case $MODE in
  --verifier) controle_cible; verifier ;;
  --simuler) controle_cible; appliquer 0 ;;
  --appliquer) garde; sauvegarder; appliquer 1; echo "== contrôle"; verifier || true; dit "dmesg après : $(dmesg_n) (avant : $D0)"; dit "retour : $0 --retour $TS" ;;
  --retour) garde; retour; dit "dmesg après : $(dmesg_n) (avant : $D0)" ;;
esac
