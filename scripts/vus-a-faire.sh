#!/usr/bin/env bash
# vus-a-faire.sh : condition de démarrage de media-vus.service (optimisation-20261223).
# Code 0 = au moins une action « en attente » dans la file de la page (vus.db) OU état illisible : le passage a lieu, comme avant.
# Code 1 = file vide : systemd saute le passage (ExecCondition), sans monter le bac à sable de l'unité (≈ 200 ms de CPU par minute évités).
# vus-appliquer.py --appliquer ne fait RIEN quand la file est vide (passe() : « file vide » -> retour 0) : résultat identique.
# Lancé en « + » (hors bac à sable), lecture seule de la base. Variable d'essai : VUS_DB.
set -euo pipefail
DB=${VUS_DB:-/srv/media-stack/config/demandes/data/vus.db}
[[ -e $DB ]] || exit 1                       # base absente : passe() ne fait rien non plus
n=$(/usr/bin/sqlite3 -readonly -cmd ".timeout 5000" "$DB" "SELECT COUNT(*) FROM actions WHERE etat='attente'" 2>/dev/null) || exit 0
[[ $n =~ ^[0-9]+$ ]] || exit 0               # réponse inattendue : on laisse passer (comportement d'avant)
(( n > 0 ))
