#!/usr/bin/env bash
# box-qui-regarde-20261224.sh : « Qui regarde ? » sur la box AM6B+ de la maison (profils-box-20261224, demande du 24/12/2026).
# PRÉPARÉ LE 24/12/2026 SANS ACCÈS À LA BOX, JAMAIS LANCÉ : à lancer TV allumée, quelqu'un devant l'écran.
# (La box de la maison est personnalisée hors du kit : installer-box.sh la refuse ; ce script pose seulement ce lot.)
#
# Ce qui est posé (détail : plan/PROFILS-BOX-20261224.md) :
#   1. add-on service.qui.regarde 1.0.0 (kit plan/am6b/kit/service.qui.regarde) : petite fenêtre « Qui regarde ? » + service ;
#   2. keymap userdata/keymaps/zz-qui-regarde.xml (F7 = la fenêtre ; fichier à part, aucun keymap existant modifié) ;
#   3. entrée « Qui regarde ? » en tête du menu d'alimentation de l'accueil (nœud SkinVariables skinvariables-shortcut-powermenu.json
#      des profils home et enfants), puis buildtemplate et ReloadSkin seulement si l'écran est au repos.
#   4. 02/01/2027 : prénom et photo de profil dans l'en-tête de l'accueil (kit/qui-regarde/patch-entete-qui-regarde.py).
#
# Modes :
#   --verifier   LECTURE SEULE : état des 3 points.
#   --simuler    ce que ferait --appliquer (lecture seule).
#   --appliquer  box libre (aucune lecture, pause comprise, et 120 s sans appui), sous KODI-VERROU ; copie sur la box
#                /storage/backup-claude-<TS>-qui-regarde/ et sur la station /var/lib/autre-service/sauvegardes/profils-box-20261224/<TS>/.
#   --retour TS  remet l'état de la sauvegarde TS (mêmes gardes) : add-on retiré (ou remis), keymap retirée, menus d'avant.
# Jamais : CEC, changement de profil Kodi, advancedsettings.xml, /flash, `paste`, POST vers la station. Secrets jamais affichés.
set -euo pipefail
P=/srv/media-stack; KIT=$P/plan/am6b/kit; V=$P/KODI-VERROU; RPC=$P/outils/box/kodi-rpc.py
SB=/var/lib/autre-service/sauvegardes/profils-box-20261224
ADD=/storage/.kodi/addons; AID=service.qui.regarde
KM=/storage/.kodi/userdata/keymaps/zz-qui-regarde.xml
NOEUD=addon_data/script.skinvariables/nodes/skin.arctic.fuse.3/skinvariables-shortcut-powermenu.json
ENT=/storage/.kodi/addons/skin.arctic.fuse.3/1080i/Includes_Furniture.xml; PE=$KIT/qui-regarde/patch-entete-qui-regarde.py
GEN='/storage/.kodi/addons/skin.arctic.fuse.3/1080i/script-skinvariables-generator-includes--*.xml'   # menus affichés (un par profil déjà ouvert)
MENU_H=/storage/.kodi/userdata/profiles/home/$NOEUD; MENU_E=/storage/.kodi/userdata/profiles/enfants/$NOEUD
VERSION=$(python3 -I -c 'import sys,xml.etree.ElementTree as E; print(E.parse(sys.argv[1]).getroot().get("version"))' "$KIT/$AID/addon.xml")
MODE=${1:-}; ARG=${2:-}
case $MODE in --verifier|--simuler|--appliquer) [[ $# -eq 1 ]] ;; --retour) [[ $# -eq 2 && $ARG =~ ^[0-9]{8}-[0-9]{6}$ ]] ;; *) false ;; esac ||
  { echo "usage : $0 --verifier | --simuler | --appliquer | --retour AAAAMMJJ-HHMMSS" >&2; exit 2; }
TS=$(date +%Y%m%d-%H%M%S)
TMP=$(mktemp -d /dev/shm/box-qui-regarde.XXXXXX); chmod 700 "$TMP"; PRIS=0
fin() { local rc=$?; [[ $PRIS == 1 ]] && grep -q "^box-qui-regarde pid $$ " "$V" 2>/dev/null && rm -f "$V"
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
controle_cible() { rssh 'grep -q "^ID=\"coreelec\"" /etc/os-release && hostname' </dev/null >/dev/null || { echo "cible inattendue (pas CoreELEC) : rien fait" >&2; exit 1; }; }

# menu d'alimentation : ajoute l'entrée en tête (idempotent) sur une copie locale ; « present » / « absent » en lecture
menu() { python3 -I - "$1" "$2" "$KIT/qui-regarde/menu-alimentation-entree.json" <<'EOF'
import json, sys
mode, f, e = sys.argv[1], sys.argv[2], json.load(open(sys.argv[3], encoding="utf-8"))
try:
    m = json.load(open(f, encoding="utf-8"))
except (OSError, ValueError):
    print("illisible"); sys.exit(0)
la = isinstance(m, list) and any(isinstance(x, dict) and x.get("path") == e["path"] for x in m)
if mode == "lire":
    print("present" if la else "absent"); sys.exit(0)
if isinstance(m, list) and not la:
    with open(f, "w", encoding="utf-8", newline="\n") as fh:
        json.dump([e] + m, fh, ensure_ascii=False, indent=4)
print("ok")
EOF
}

verifier() {
  local e=0 v
  v=$(rpc Addons.GetAddonDetails "{\"addonid\":\"$AID\",\"properties\":[\"version\",\"enabled\"]}" || true)
  [[ $v == *"\"version\": \"$VERSION\""* && $v == *'"enabled": true'* ]] && dit "OK $AID $VERSION actif" || { dit "ÉCART $AID : $(grep -o '"version": "[0-9.]*"\|"enabled": [a-z]*' <<<"$v" | tr '\n' ' ')"; e=1; }
  v=$(rssh "{ md5sum < $KM; } 2>/dev/null || true" </dev/null | cut -d' ' -f1)
  [[ $v == "$(md5sum < "$KIT/qui-regarde/zz-qui-regarde.xml" | cut -d' ' -f1)" ]] && dit "OK keymap zz-qui-regarde.xml (F7)" || { dit "ÉCART keymap"; e=1; }
  rssh "grep -n '<f7' /usr/share/kodi/system/keymaps/*.xml /storage/.kodi/userdata/keymaps/*.xml /storage/.kodi/userdata/profiles/*/keymaps/*.xml 2>/dev/null | grep -v zz-qui-regarde || true" </dev/null \
    | sed 's/^/  autre usage de F7 (à examiner) : /'
  for f in "$MENU_H" "$MENU_E"; do
    rssh "cat $f 2>/dev/null || true" </dev/null > "$TMP/m.json"
    [[ -s $TMP/m.json ]] || { dit "menu absent : $f (profil sans nœud)"; continue; }
    v=$(menu lire "$TMP/m.json"); [[ $v == present ]] && dit "OK menu d'alimentation : $f" || { dit "ÉCART menu ($v) : $f"; e=1; }
  done
  v=$(rssh "grep -l guid-qui-regarde $GEN 2>/dev/null | wc -l" </dev/null | tr -dc 0-9)
  [[ ${v:-0} -ge 1 ]] && dit "OK menu affiché (généré) : contient l'entrée" || { dit "ÉCART menu affiché : pas encore régénéré"; e=1; }
  rssh "cat $ENT" </dev/null > "$TMP/e.xml"; v=$(python3 -I "$PE" verifier "$TMP/e.xml"); [[ $v == present ]] && dit "OK en-tête (prénom et photo)" || { dit "ÉCART en-tête ($v)"; e=1; }
  rssh "grep -a '\[$AID\]' /storage/.kodi/temp/kodi.log | tail -4" </dev/null | sed 's/^/  journal : /' || true
  return $e
}

garde() {
  controle_cible
  box_libre || { echo "box occupée (lecture, pause comprise, ou appui depuis moins de 120 s) : rien écrit, relancer plus tard" >&2; exit 3; }
  ( set -o noclobber; echo "box-qui-regarde pid $$ $(date '+%F %T')" > "$V" ) 2>/dev/null || { echo "KODI-VERROU présent : rien écrit" >&2; exit 3; }
  PRIS=1
  box_libre || { echo "box occupée après la prise du verrou : rien écrit" >&2; exit 3; }
  D0=$(dmesg_n); dit "dmesg (soft lockup / vfree / Internal error) avant : $D0"
}

sauvegarder() {
  local B=/storage/backup-claude-$TS-qui-regarde
  rssh "mkdir -p $B && cd / && tar cf $B/avant.tar --exclude=__pycache__ \$(ls -d ${ADD#/}/$AID ${KM#/} ${MENU_H#/} ${MENU_E#/} ${ENT#/} 2>/dev/null) && ls -l $B" </dev/null | sed 's/^/  box : /'
  mkdir -p "$SB/$TS"; rssh "cat $B/avant.tar" </dev/null > "$SB/$TS/avant.tar"
  rssh "[ -d $ADD/$AID ] && echo present || echo absent" </dev/null > "$SB/$TS/addon-avant.txt"
  dit "station : $SB/$TS/avant.tar ($(stat -c %s "$SB/$TS/avant.tar") o) ; add-on avant : $(cat "$SB/$TS/addon-avant.txt")"
}

genere_date() { rssh "stat -c %Y $GEN 2>/dev/null | sort -n | tail -1" </dev/null || true; }
recharger_skin() {
  if python3 -I $P/scripts/kodi-ecran-repos.py && lecture_vide; then
    if systemctl is-active --quiet media-ecran-noir.timer; then systemctl stop media-ecran-noir.timer; TIMER_ARRETE=1; fi
    # 02/01/2027 : le menu généré est attendu (3 min au plus) avant ReloadSkin ; rechargé trop tôt ce jour-là, il était resté celui du 29/12
    local a n=""; a=$(genere_date)
    rssh 'kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)" >/dev/null 2>&1' </dev/null || true
    for _ in $(seq 1 36); do sleep 5; n=$(genere_date); [[ -n $n && $n != "$a" ]] && break; n=""; done
    if [[ -z $n ]]; then dit "ÉCART menus NON régénérés en 3 min : skin non rechargé, à relancer écran au repos"
    else
      sleep 5
      if python3 -I $P/scripts/kodi-ecran-repos.py --fenetre && lecture_vide; then
        timeout 30 $P/outils/box/kodi-rssh.sh 'kodi-send --action="ReloadSkin()" >/dev/null 2>&1' || true; sleep 20
        dit "menus reconstruits (buildtemplate) et skin rechargé"
      else dit "menus reconstruits ; lecture ou fenêtre ouverte : skin non rechargé (reloadskin-quand-repos.sh plus tard)"; fi
    fi
    [[ -n ${TIMER_ARRETE:-} ]] && { systemctl start media-ecran-noir.timer; TIMER_ARRETE=; dit "media-ecran-noir.timer réactivé"; }
  else
    dit "écran pas au repos : menus NON reconstruits ; plus tard, écran au repos : buildtemplate de script.skinvariables puis $P/outils/box/reloadskin-quand-repos.sh"
  fi
}

appliquer() {   # $1 = 1 écrire, 0 simuler
  local w=$1 change=0 f
  echo "== 1. add-on $AID $VERSION"
  if [[ $w == 1 ]]; then
    tar -C "$KIT" --exclude=__pycache__ --exclude='*.pyc' -cf - "$AID" | rssh "rm -rf $ADD/$AID && tar -C $ADD -xf - && chmod -R go-w $ADD/$AID"
    rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null' </dev/null; sleep 4
    rpc Addons.SetAddonEnabled "{\"addonid\":\"$AID\",\"enabled\":true}" >/dev/null; sleep 3
    rssh "grep -a '\[$AID\] service démarré' /storage/.kodi/temp/kodi.log | tail -1" </dev/null | sed 's/^/  /'
  else dit "serait copié dans $ADD/$AID puis activé (UpdateLocalAddons, Addons.SetAddonEnabled)"; fi
  echo "== 2. keymap F7"
  rssh "grep -n '<f7' /usr/share/kodi/system/keymaps/*.xml /storage/.kodi/userdata/keymaps/*.xml /storage/.kodi/userdata/profiles/*/keymaps/*.xml 2>/dev/null | grep -v zz-qui-regarde || true" </dev/null \
    | sed 's/^/  F7 déjà utilisé (à examiner avant de garder F7) : /'
  if [[ $w == 1 ]]; then rssh "mkdir -p $(dirname $KM) && cat > $KM.claude-new && mv -f $KM.claude-new $KM && kodi-send --action='Action(reloadkeymaps)' >/dev/null" < "$KIT/qui-regarde/zz-qui-regarde.xml"; dit "posée, keymaps rechargées"
  else dit "serait posée : $KM"; fi
  echo "== 3. menu d'alimentation (home, enfants)"
  for f in "$MENU_H" "$MENU_E"; do
    rssh "cat $f 2>/dev/null || true" </dev/null > "$TMP/m.json"
    [[ -s $TMP/m.json ]] || { dit "absent (profil sans nœud) : $f"; continue; }
    [[ $(menu lire "$TMP/m.json") == present ]] && { dit "déjà présent : $f"; continue; }
    cp "$TMP/m.json" "$TMP/m.avant"; menu ajouter "$TMP/m.json" >/dev/null
    python3 -I -c 'import json,sys; json.load(open(sys.argv[1]))' "$TMP/m.json" || { echo "JSON produit invalide : rien écrit" >&2; exit 1; }
    if [[ $w == 1 ]]; then rssh "cat > $f.claude-new && mv -f $f.claude-new $f" < "$TMP/m.json"; dit "posé : $f"; change=1
    else dit "serait posé : $f"; diff "$TMP/m.avant" "$TMP/m.json" | sed -n '1,8s/^/    /p' || true; fi
  done
  echo "== 4. en-tête de l'accueil (prénom et photo)"
  rssh "cat $ENT" </dev/null > "$TMP/e.xml"; cp "$TMP/e.xml" "$TMP/e.avant"
  if python3 -I "$PE" appliquer "$TMP/e.xml" >/dev/null 2>"$TMP/e.err"; then
    if cmp -s "$TMP/e.xml" "$TMP/e.avant"; then dit "déjà présent"
    elif [[ $w == 1 ]]; then rssh "cat > $ENT.claude-new && chmod 644 $ENT.claude-new && mv -f $ENT.claude-new $ENT" < "$TMP/e.xml"; dit "posé : $ENT"; change=1
    else dit "serait posé : $ENT"; fi
  else dit "en-tête laissé tel quel : $(head -c 200 "$TMP/e.err")"; fi
  [[ $w == 1 && $change == 1 ]] && recharger_skin || true
}

retour() {
  local T=$SB/$ARG/avant.tar R=$TMP/r f
  [[ -s $T ]] || { echo "sauvegarde introuvable : $T" >&2; exit 2; }
  mkdir -p "$R"; tar -C "$R" -xf "$T"
  echo "== add-on"
  rpc Addons.SetAddonEnabled "{\"addonid\":\"$AID\",\"enabled\":false}" >/dev/null || true; sleep 2
  if [[ -d $R/${ADD#/}/$AID ]]; then
    tar -C "$R/${ADD#/}" -cf - "$AID" | rssh "rm -rf $ADD/$AID && tar -C $ADD -xf -"
    rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null' </dev/null; sleep 4
    rpc Addons.SetAddonEnabled "{\"addonid\":\"$AID\",\"enabled\":true}" >/dev/null; dit "version d'avant remise"
  else
    rssh "rm -rf $ADD/$AID; kodi-send --action='UpdateLocalAddons' >/dev/null" </dev/null; dit "retiré (absent avant la pose)"
  fi
  echo "== keymap"
  if [[ -s $R/${KM#/} ]]; then rssh "cat > $KM" < "$R/${KM#/}"; else rssh "rm -f $KM" </dev/null; fi
  rssh "kodi-send --action='Action(reloadkeymaps)' >/dev/null" </dev/null; dit "keymap d'avant (ou aucune)"
  echo "== menus d'alimentation"
  for f in "$MENU_H" "$MENU_E"; do [[ -s $R/${f#/} ]] && rssh "cat > $f" < "$R/${f#/}" && dit "remis : $f"; done
  [[ -s $R/${ENT#/} ]] && rssh "cat > $ENT" < "$R/${ENT#/}" && dit "remis : $ENT"
  recharger_skin
}

case $MODE in
  --verifier) controle_cible; verifier ;;
  --simuler) controle_cible; appliquer 0 ;;
  --appliquer) garde; sauvegarder; appliquer 1; echo "== contrôle"; verifier || true; dit "dmesg après : $(dmesg_n) (avant : $D0)"; dit "retour : $0 --retour $TS" ;;
  --retour) garde; retour; dit "dmesg après : $(dmesg_n) (avant : $D0)" ;;
esac
