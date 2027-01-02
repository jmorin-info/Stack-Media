#!/bin/bash
# outillage-20261228 : lance un essai LOURD (navigateur Playwright, batterie, banc) sous le MÊME verrou machine que les suites complètes
# (tout-lancer.py) et en priorité basse. Le 28/12 vers 00:55, des navigateurs lancés à côté d'une suite (WebKit à nice 0, Chromium à -8)
# ont repoussé la charge à 22, le niveau qui avait fait tomber media-demandes le 27/12 à 14:40 ; le verrou ne couvrait que les suites.
#   essai-lourd.sh <commande> [arguments…]
# - attend que le verrou soit libre (ESSAI_LOURD_ATTENTE secondes, 1800 par défaut), puis lance la commande en nice 15 et E/S « idle » ;
#   les processus enfants (renderers Chromium compris) héritent de ces priorités au lancement ;
# - attente épuisée : code 75 (EX_TEMPFAIL), rien lancé, et le porteur du verrou est cité ;
# - appelé depuis une série d'une suite (TESTS_SUITE_PARENT posé par tout-lancer) : la suite tient déjà le verrou, pas de nouvelle attente.
# verrou-deux-places-20270102 (demande du propriétaire, 02/01) : DEUX places sur la machine au lieu d'une, de deux sortes différentes :
#   - une suite complète (tout-lancer.py, verrou TESTS_SUITE_VERROU, inchangé : jamais deux suites) ;
#   - un seul navigateur (ou banc) à la fois : verrou TESTS_NAVIGATEUR_VERROU (.navigateur à côté du verrou des suites), pris ici ET par
#     tout-lancer le temps de chacune de ses séries qui lance Playwright (jamais deux navigateurs, même une suite plus un essai à part).
#   Un essai lourd n'attend plus la fin d'une suite : il attend le verrou des navigateurs puis, si une suite tourne, que la charge
#   (moyenne sur 1 min) soit sous ESSAI_CHARGE_MAX (12 par défaut, le 27/12 media-demandes est tombé à 22). Attente bornée par la même
#   ESSAI_LOURD_ATTENTE, code 75 sinon. TESTS_NAVIGATEUR_TENU (posé par tout-lancer pour une série qui tient déjà ce verrou) : pas d'attente.
# Code de sortie : celui de la commande.
set -u
[ $# -ge 1 ] || { echo "usage : essai-lourd.sh <commande> [arguments…]" >&2; exit 2; }
VERROU=${TESTS_SUITE_VERROU:-/var/lib/media-tests-nuit/.suite-machine}
NAV=${TESTS_NAVIGATEUR_VERROU:-$(dirname "$VERROU")/.navigateur}
ATTENTE=${ESSAI_LOURD_ATTENTE:-1800}
CHARGE_MAX=${ESSAI_CHARGE_MAX:-12}
bas() { exec nice -n 15 ionice -c3 "$@"; }
if [ -n "${TESTS_NAVIGATEUR_TENU:-}" ]; then bas "$@"; fi
debut=$(date +%s)
mkdir -p "$(dirname "$NAV")"
exec 9>>"$NAV"
if ! flock -n 9; then
	echo "essai-lourd : un navigateur ou un essai lourd tourne ($(cat "$NAV.qui" 2>/dev/null || echo inconnu)) : attente de sa fin (au plus ${ATTENTE} s)" >&2
	if ! flock -w "$ATTENTE" 9; then
		echo "essai-lourd : verrou des navigateurs toujours pris après ${ATTENTE} s ($(cat "$NAV.qui" 2>/dev/null || echo inconnu)) : rien lancé" >&2
		exit 75
	fi
fi
# deuxième place : si une suite complète tourne (hors série de cette suite), on ne démarre que sous la charge maximale
if [ -z "${TESTS_SUITE_PARENT:-}" ] && [ -e "$VERROU" ] && ! flock -n "$VERROU" true 2>/dev/null; then
	while :; do
		charge=$(cut -d' ' -f1 /proc/loadavg)
		awk -v c="$charge" -v m="$CHARGE_MAX" 'BEGIN{exit !(c < m)}' && break
		if [ $(( $(date +%s) - debut )) -ge "$ATTENTE" ]; then
			echo "essai-lourd : une suite tourne ($(cat "$VERROU.qui" 2>/dev/null || echo inconnu)) et la charge reste à ${charge} (seuil ${CHARGE_MAX}) : rien lancé" >&2
			exit 75
		fi
		echo "essai-lourd : une suite tourne et la charge est à ${charge} (seuil ${CHARGE_MAX}) : attente" >&2
		sleep "${ESSAI_CHARGE_PAS:-15}"
	done
fi
printf 'pid %s, essai lourd %s, depuis %s\n' "$$" "$(basename "$1")" "$(date +%H:%M)" > "$NAV.qui.tmp" 2>/dev/null && mv -f "$NAV.qui.tmp" "$NAV.qui"
# le descripteur 9 (verrou des navigateurs) reste ouvert dans la commande : rendu quand elle se termine, enfants compris
bas "$@"
