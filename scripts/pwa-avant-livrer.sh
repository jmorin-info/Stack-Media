#!/usr/bin/env bash
# pwa-avant-livrer.sh (pwa-qualite-20261223) : À LANCER PAR TOUT CHANTIER QUI MODIFIE LA PAGE « Mes demandes » (config/demandes/app/),
# après ses modifications et AVANT de livrer (commit, compte rendu). Lecture seule pour la pile : rien n'est écrit chez Radarr, Sonarr, Kodi,
# la TV ou dans les données de la page ; les essais de navigateur bloquent le service worker et simulent toute écriture
# (scripts/pwa_essai_commun.py) ; la preuve (aucun paquet vers la box ou la TV, aucune écriture vue par le serveur) est vérifiée à la fin.
#
# Étapes : 1. syntaxe (Python, JavaScript, page) ; 2. règles de la maison (aucun émoji, cache du service worker incrémenté si un fichier
# servi a changé) ; 3. essais hors réseau de la page ; 4. « tout est touchable » + « retour » dans Chromium et WebKit (2 thèmes, 390 et 1440 px).
# usage : scripts/pwa-avant-livrer.sh --simuler   (affiche les étapes, ne lance rien)
#         scripts/pwa-avant-livrer.sh --appliquer [--rapide]   (--rapide : navigateur Chromium seul ; à réserver aux retouches de texte)
# Sortie : 0 = livrable ; 1 = au moins un défaut grave (le détail est dans le dossier affiché). Durée : 10 à 20 min (5 min en --rapide).
set -euo pipefail
PILE=/srv/media-stack
APP=$PILE/config/demandes/app
PY=$PILE/outils/venv-playwright/bin/python
NODE=$(ls -d $PILE/outils/venv-playwright/lib/python3*/site-packages/playwright/driver/node 2>/dev/null | head -1)
MODE=${1:-}
RAPIDE=${2:-}
case "$MODE" in --simuler|--appliquer) ;; *) sed -n 2,13p "$0"; exit 2 ;; esac
OUT=$PILE/plan/tests/pwa-avant-livrer/$(date +%Y%m%d-%H%M%S)
ECHECS=0
etape() { echo; echo "== $*"; }
ko() { echo "  ÉCHEC : $*"; ECHECS=$((ECHECS + 1)); }

if [ "$MODE" = --simuler ]; then
  echo "Étapes prévues (rien n'est lancé) :"
  echo "  1. python3 -m py_compile $APP/*.py ; node --check $APP/*.js ; scripts de page.html"
  echo "  2. aucun émoji dans les fichiers servis ; sw.js : CACHE changé si un fichier servi a changé depuis le dernier commit"
  echo "  3. scripts/tests : pwa-routes, pwa-qualite, ntfy-regroupe, vus, notes, pwa-vlc, pwa-flux, versions"
  echo "  4. $PY scripts/pwa-qualite.py garde $OUT/garde ${RAPIDE:+--moteur chromium}"
  echo "  5. $PY scripts/pwa-regressions.py --verifier"
  exit 0
fi
mkdir -p "$OUT"
echo "Dossier des résultats : $OUT"

etape "1. Syntaxe"
for f in "$APP"/*.py; do python3 -m py_compile "$f" 2>"$OUT/py.err" || ko "Python : $f ($(head -c 200 "$OUT/py.err"))"; done
for f in "$APP"/*.js; do "$NODE" --check "$f" 2>"$OUT/js.err" || ko "JavaScript : $f ($(head -c 200 "$OUT/js.err"))"; done
python3 -I - "$APP/page.html" "$OUT" <<'EOF' || ko "scripts de page.html"
import re, subprocess, sys, glob
html = open(sys.argv[1], encoding="utf-8").read()
node = glob.glob("/srv/media-stack/outils/venv-playwright/lib/python3*/site-packages/playwright/driver/node")[0]
for i, s in enumerate(re.findall(r"<script>(.*?)</script>", html, re.S)):
    f = "%s/page-script-%d.js" % (sys.argv[2], i)
    open(f, "w", encoding="utf-8").write(s)
    r = subprocess.run([node, "--check", f], capture_output=True, text=True)
    if r.returncode:
        print("  script %d : %s" % (i, r.stderr[-300:])); sys.exit(1)
EOF

etape "2. Règles de la maison"
python3 -I - "$APP" <<'EOF' || ko "émoji dans un fichier servi"
import re, sys, glob
emo = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2B55\u23E9-\u23FA\uFE0F]")
mauvais = []
for f in glob.glob(sys.argv[1] + "/*.js") + [sys.argv[1] + "/page.html"]:
    for n, l in enumerate(open(f, encoding="utf-8"), 1):
        for m in emo.finditer(l):
            if not re.search(r"\\u|//|/\*", l[:m.start()][-3:]):
                mauvais.append("%s:%d %r" % (f.rsplit("/", 1)[1], n, l[max(0, m.start() - 30):m.end() + 10]))
for x in mauvais[:10]: print("  " + x)
sys.exit(1 if mauvais else 0)
EOF
SERVIS=$(git -C $PILE diff --name-only HEAD -- config/demandes/app | grep -E '\.(js|html|png|webmanifest)$' | grep -v 'sw\.js' || true)
if [ -n "$SERVIS" ]; then
  if git -C $PILE diff HEAD -- config/demandes/app/sw.js | grep -q '^+const CACHE'; then echo "  cache du service worker incrémenté"; else ko "fichiers servis modifiés ($SERVIS) sans changer CACHE dans sw.js"; fi
else echo "  aucun fichier servi modifié depuis le dernier commit"; fi

etape "3. Essais hors réseau"
for t in pwa-routes-tests.py pwa-qualite-tests.py ntfy-regroupe-test.py vus-tests.py notes-tests.py pwa-vlc-tests.py pwa-flux-tests.py versions/versions-tests.py; do
  n=$(basename "$t" .py)
  if timeout 900 python3 -I "$PILE/scripts/tests/$t" >"$OUT/$n.log" 2>&1; then echo "  ok   $t"; else ko "$t (voir $OUT/$n.log)"; fi
done

etape "4. Navigateur : tout est touchable, retour"
if timeout 3600 "$PY" "$PILE/scripts/pwa-qualite.py" garde "$OUT/garde" ${RAPIDE:+--moteur chromium} >"$OUT/garde.log" 2>&1; then
  tail -1 "$OUT/garde.log"
else
  tail -1 "$OUT/garde.log"; { grep "DÉFAUT \[grave\]" "$OUT/garde.log" || python3 -c "import json,sys;[print('  DÉFAUT [grave]',x.get('vue'),':',x.get('quoi'),x.get('detail')) for x in json.load(open(sys.argv[1])).get('defauts',[]) if x.get('gravite')=='grave']" "$OUT/garde/garde-rapport.json" || true; } | sort -u | head -15; ko "pwa-qualite.py garde (voir $OUT/garde.log)"
fi

echo; echo "== 5. Aucune régression : fiches ouvertes depuis l'accueil, écrans au repos, boutons attendus présents"
if PWA_RAPIDE="${RAPIDE:+1}" timeout 1200 "$PY" "$PILE/scripts/pwa-regressions.py" --verifier >"$OUT/regressions.log" 2>&1; then
  tail -1 "$OUT/regressions.log"
else
  grep RÉGRESSION "$OUT/regressions.log" | head -20 | cut -c1-300; ko "pwa-regressions.py (voir $OUT/regressions.log ; changement voulu : --reference)"
fi

echo
if [ "$ECHECS" -eq 0 ]; then echo "LIVRABLE : aucun défaut bloquant ($OUT)"; exit 0; fi
echo "NON LIVRABLE : $ECHECS échec(s) ; corriger puis relancer ($OUT)"; exit 1
