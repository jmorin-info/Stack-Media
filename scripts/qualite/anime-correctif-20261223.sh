#!/usr/bin/env bash
# anime-20261223 : correctif de la recherche des animés (budget commun des indexeurs + packs refusés par Sonarr).
#   --simuler   : contrôle (syntaxe, tests hors ligne) et liste des tentatives du 23/12 refusées par Sonarr qui seraient rendues retentables
#   --appliquer : idem, puis marque ces tentatives « refus … » (elles ne bloquent plus : le pack sera retenté au passage suivant)
#   --retour    : remet les scripts, la base des tentatives et le journal d'avant (copies de /var/lib/autre-service/sauvegardes/anime-20261223/)
# Le code (ameliorer.py, qualite_lib.py, repli-series.py, series-montee.py, episodes-recents.py) est déjà en place ; ce script n'y touche
# qu'en --retour. Aucune requête vers les indexeurs, le débrideur ni la box.
set -euo pipefail
PILE=/srv/media-stack
S=/var/lib/autre-service/sauvegardes/anime-20261223
DB=$PILE/config/qualite/etat.db
REQ="SELECT film_id, release, date, resultat FROM tentatives WHERE film_id = -91 AND date LIKE '2026-12-23 14:45:%' AND resultat LIKE 'serie S%'"

controler() {
  for f in qualite/ameliorer.py qualite/qualite_lib.py qualite/repli-series.py qualite/series-montee.py episodes-recents.py; do
    python3 -I -c "import ast, sys; ast.parse(open(sys.argv[1]).read())" "$PILE/scripts/$f"
  done
  python3 -I "$PILE/scripts/tests/anime-budget-test.py" > /tmp/anime-budget-test.out 2>&1 || { tail -20 /tmp/anime-budget-test.out; echo "tests en échec"; exit 1; }
  echo "syntaxe et tests hors ligne : verts"
}

case "${1:-}" in
  --simuler)
    controler
    echo "tentatives refusées par Sonarr le 23/12 (Naruto Shippuden) qui deviendraient retentables :"
    sqlite3 "file:$DB?mode=ro" "$REQ"
    ;;
  --appliquer)
    controler
    [ -f "$S/etat/etat.db.avant" ] || { echo "copie d'avant absente : $S/etat/etat.db.avant"; exit 1; }
    sqlite3 "$DB" "UPDATE tentatives SET resultat = 'refus ' || substr(resultat, 7) || ' : One or more episodes is not monitored (23/12, avant correctif)' WHERE film_id = -91 AND date LIKE '2026-12-23 14:45:%' AND resultat LIKE 'serie S%'"
    echo "contrôle :"; sqlite3 "file:$DB?mode=ro" "SELECT count(*) || ' tentative(s) marquée(s) refus' FROM tentatives WHERE film_id = -91 AND resultat LIKE 'refus%'"
    ;;
  --retour)
    for f in ameliorer.py qualite_lib.py repli-series.py series-montee.py; do cp -p "$S/scripts/qualite/$f" "$PILE/scripts/qualite/$f"; done
    cp -p "$S/scripts/episodes-recents.py" "$PILE/scripts/episodes-recents.py"
    cp -p "$S/scripts/tests/tout-lancer.py" "$PILE/scripts/tests/tout-lancer.py"
    sqlite3 "$DB" "UPDATE tentatives SET resultat = 'serie ' || substr(resultat, 7, instr(substr(resultat, 7), ' ') - 1) WHERE film_id = -91 AND resultat LIKE 'refus S%(23/12, avant correctif)'"
    rm -f "$PILE/config/qualite/budget-reservations.json"
    echo "scripts d'avant remis ; tentatives remises ; réservations effacées (anime-etat.json conservé : sans effet sur l'ancien code)"
    ;;
  *) echo "usage : $0 --simuler | --appliquer | --retour"; exit 2 ;;
esac
