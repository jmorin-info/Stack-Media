#!/bin/bash
# V3-09 Samba : mem_limit 1g -> 3g (service samba seulement) ; vfs objects vide (sans fruit/streams_xattr) ; host msdfs = no
# Usage : v3-09-samba.sh --simuler | --appliquer | --retour
#   --simuler   : montre ce qui serait changé, n'écrit rien (défaut si aucun argument)
#   --appliquer : copie datée sous sauvegardes/mise-en-oeuvre-20261218/V3-09-<HHMMSS>/, modifie, recrée le seul conteneur samba
#   --retour    : remet mem_limit 1g et retire les 2 lignes V3-09 de config.yml (copie datée aussi), recrée samba
# À lancer SEULEMENT sans lecture en cours : la recréation du conteneur coupe le SMB de la box ~5 s.
# Garde : si Kodi est injoignable ou répond de façon inattendue, on S'ARRÊTE (on ne suppose pas « pas de lecture »).
# REPAR-V3 (19/12/2026) : modes, garde Kodi stricte, mot de passe hors ligne de commande (curl -K -), copie datée intégrée.
set -euo pipefail
PILE=/srv/media-stack
MODE=${1:---simuler}
case "$MODE" in --simuler|--appliquer|--retour) ;; *) echo "mode inconnu : $MODE (--simuler|--appliquer|--retour)"; exit 2;; esac
cd "$PILE"

lecture_en_cours() {   # 0 = lecture ou état inconnu (=> ne rien faire), 1 = aucune lecture confirmée
  local u p r
  u=$(sed -n 's/^\(export \)\{0,1\}KODI_WEB_USER=//p' secrets/apps.env | tail -1 | tr -d "\"'")
  p=$(sed -n 's/^\(export \)\{0,1\}KODI_WEB_PASSWORD=//p' secrets/apps.env | tail -1 | tr -d "\"'")
  [ -n "$u" ] && [ -n "$p" ] || { echo "identifiants Kodi introuvables : arrêt"; return 0; }
  r=$(printf 'user = "%s:%s"\n' "$u" "$p" | curl -s -m 8 -K - -H 'Content-Type: application/json' \
        -d '{"jsonrpc":"2.0","id":0,"method":"Player.GetActivePlayers"}' http://10.0.0.20:8080/jsonrpc || true)
  case "$r" in
    *'"result":[]'*) return 1 ;;
    *playerid*) echo "lecture en cours : rien fait"; return 0 ;;
    *) echo "Kodi injoignable ou réponse inattendue : rien fait (garde de lecture non vérifiable)"; return 0 ;;
  esac
}

etat() {
  echo "compose.yaml (samba) : $(python3 -c "s=open('compose.yaml').read();a=s.index('  samba:\n');b=s.index('\n  homepage:',a);print([l.strip() for l in s[a:b].splitlines() if 'mem_limit' in l])")"
  echo "config.yml V3-09 : $(grep -c 'V3-09' config/samba/config.yml || true) ligne(s)"
}

modifier() {   # $1 = appliquer|retour|simuler
  python3 - "$1" <<'PY'
import sys
m = sys.argv[1]
NV = '    mem_limit: 3g                          # V3-09 (19/12/2026, B3-30) : 1g -> 3g (cache de pages a sa limite)\n'
AV = '    mem_limit: 1g\n'
L1 = '  - "vfs objects ="                 # V3-09 (19/12/2026, B3-34) : sans fruit ni streams_xattr (modules macOS inutiles)\n'
L2 = '  - "host msdfs = no"               # V3-09 : pas de DFS (avertissements parse_dfs_path)\n'
ANC = '  - "use sendfile = yes"\n'
p = 'compose.yaml'; s = open(p).read()
a = s.index('  samba:\n'); b = s.index('\n  homepage:', a); bloc = s[a:b]
c = open('config/samba/config.yml').read()
if m in ('appliquer', 'simuler'):
    if bloc.count(AV) != 1 or c.count(ANC) != 1 or L1 in c:
        print('état inattendu (déjà appliqué ?) : rien fait'); sys.exit(3)
    if m == 'simuler':
        print('appliquerait : mem_limit 1g -> 3g ; + "vfs objects =" ; + "host msdfs = no" ; recréation du conteneur samba'); sys.exit(0)
    s = s[:a] + bloc.replace(AV, NV) + s[b:]; c = c.replace(ANC, ANC + L1 + L2)
else:
    if bloc.count(NV) != 1:
        print('mem_limit 3g V3-09 absent : rien à retirer côté compose'); sys.exit(3)
    s = s[:a] + bloc.replace(NV, AV) + s[b:]; c = c.replace(L1, '').replace(L2, '')
open(p, 'w').write(s); open('config/samba/config.yml', 'w').write(c)
print('fichiers modifiés')
PY
}

etat
if [ "$MODE" = --simuler ]; then modifier simuler; exit 0; fi
if lecture_en_cours; then exit 1; fi
D=sauvegardes/mise-en-oeuvre-20261218/V3-09-$(date +%H%M%S)
mkdir -p "$D"; cp -a compose.yaml config/samba/config.yml "$D"/
echo "copie datée : $PILE/$D"
modifier "${MODE#--}"
docker compose -p media config -q
docker compose -p media up -d --no-deps samba
etat
echo "retour : $0 --retour  (ou recopier $D/compose.yaml et $D/config.yml puis docker compose -p media up -d --no-deps samba)"
