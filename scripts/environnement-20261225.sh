#!/usr/bin/env bash
# environnement-20261225.sh : réglages systemd SANS RISQUE du chantier environnement-20261225 (erreurs et sobriété des unités media-*).
# Chaque réglage est un drop-in nommé *-environnement-20261225.conf, écrit dans le dépôt (scripts/<unité>.d) ET dans /etc/systemd/system.
#   A  (retiré le 25/12 : media-mobile-worker supprimée avec la conversion allégée, accord jmorin)
#   B  services lancés par une unité .path : limite de démarrage 40 par 2 min au lieu de 5 par 10 s (comme media-rapatriement ; une rafale de
#      clics dans la page mettait l'unité .path en échec « start-limit-hit », et elle ne surveillait plus rien jusqu'à un reset-failed)
#   C  OnFailure=media-notifier-echec@%n.service sur 7 unités qui n'alertaient pas (anti-répétition de 6 h par unité dans media-notifier.sh)
#   D  journal des erreurs (même contenu que scripts/journal-erreurs.sh) sur les 7 unités rangées hors du premier niveau de scripts/
#   E  priorité de fond (Nice, E/S au repos) pour 3 tâches de fond qui tournaient à la priorité normale
#   F  media-series-montee : 04:05 -> 04:20 (collision avec media-qualite-a-choisir à 04:05 : même plafond de nuit, même budget d'indexeurs)
#   G  nouvelle minuterie media-erreurs-unites (journal des échecs pour le bilan du matin) : unité posée et activée
#   H  media-reperes : 23:00 -> 01:00 (audit L10 : 1 Go lu à l'heure où l'on regarde ; fin inchangée à 19:00)
#   I  cinq minuteries d'une minute qui partaient à la même seconde (vus, journal-visionnage, kodi-biblio, pistes-observation, ecran-noir) :
#      AccuracySec=1s + RandomizedDelaySec=15s (audit L6 ; même travail, lancements étalés)
#   J  passage unique media-sonarr-memoire (nuit du 26/12, 02:00-05:00) : recrée media-sonarr pour mem_limit 4g si aucune prise ni import
#   K  nouvelle minuterie media-trailers-preparer (06:45) : bandes-annonces des premiers titres de l'accueil préparées (audit E9)
# Horaire changé : systemd calcule la prochaine échéance depuis le DERNIER DÉCLENCHEMENT de la minuterie (gardé au daemon-reload, à l'arrêt
# et à la relance, même désactivée puis réactivée : essayé le 25/12 sur des minuteries d'essai activées). Si le nouvel horaire tombe entre ce
# dernier déclenchement et maintenant, elle part TOUT DE SUITE (media-series-montee le 25/12 à 11:07, media-reperes à 11:35, arrêtée à 11:35:40).
# Garde : un drop-in d'horaire dont l'échéance recalculée est déjà passée n'est PAS posé (« à poser plus tard ») ; relancer le script après
# le prochain passage normal de la minuterie.
# usage : environnement-20261225.sh --simuler | --appliquer | --retour
#   --simuler   liste ce qui serait posé (et ce qui l'est déjà) ; n'écrit rien
#   --appliquer copie datée de l'existant (/var/lib/autre-service/sauvegardes/environnement-20261225/systemd-AAAAMMJJ-HHMMSS), pose, daemon-reload, contrôle
#   --retour    retire les drop-ins et la minuterie G (dépôt et /etc), daemon-reload
set -euo pipefail
PILE=/srv/media-stack
S=$PILE/scripts
U=/etc/systemd/system
TAG=environnement-20261225
SAUV=/var/lib/autre-service/sauvegardes/$TAG/systemd-$(date +%Y%m%d-%H%M%S)
MODE=${1:-}
case "$MODE" in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler|--appliquer|--retour" >&2; exit 2 ;; esac

ENTETE="# $TAG (scripts/environnement-20261225.sh) ; retour : scripts/environnement-20261225.sh --retour"
declare -a POSES=()   # « unité|fichier|contenu »
ajouter() { POSES+=("$1|$2|$3"); }

for u in media-qualite-a-choisir-decisions media-arte-demandes media-ameliorer media-versions media-vus media-tv-lg; do
  ajouter $u.service 40-limite-rafale-$TAG.conf "$ENTETE
# Lancée par une unité .path : une rafale de dépôts (clics dans la page) ne doit pas mettre l'unité .path en échec (start-limit-hit).
# Même réglage que media-rapatriement (prouvé par le banc, scénario P2) ; une vraie boucle de plantage reste bornée.
[Unit]
StartLimitIntervalSec=2min
StartLimitBurst=40"
done
for u in media-demandes-hote-etat media-intelligence-decisions media-intelligence-jour media-intelligence-superviseur media-preparer-suite \
         media-qualite-a-choisir-decisions media-arte-demandes; do
  ajouter $u.service 45-alerte-echec-$TAG.conf "$ENTETE
# Alerte d'échec, comme les autres unités media-* (une par unité toutes les 6 h au plus, sujet de nuit aux heures calmes).
[Unit]
OnFailure=media-notifier-echec@%n.service"
done
for u in media-intelligence-decisions media-intelligence-jour media-intelligence-superviseur media-preparer-suite media-sorties-monde \
         media-veille-nouveautes media-sante-animes; do
  ajouter $u.service 60-journal-erreurs-socle-20261224.conf "# socle-20261224 (constat 2) : les erreurs des tâches reviennent dans le journal (posé par scripts/journal-erreurs.sh ; retour : --retour UNITÉ).
# Après 10-journal-sobre.conf (LogLevelMax=notice) : sortie normale écartée comme avant, sortie d'erreur gardée au niveau « notice ».
# $TAG : posé par scripts/environnement-20261225.sh pour les unités rangées hors du premier niveau de scripts/ (retour : --retour de ce script)
[Service]
StandardOutput=null
StandardError=journal
SyslogLevel=notice"
done
for u in media-journal-archive media-ssd-usure media-pour-toi-digest; do
  ajouter $u.service 05-priorite-$TAG.conf "$ENTETE
# Tâche de fond : cède le processeur et le disque au reste de la station.
[Service]
Nice=10
IOSchedulingClass=idle"
done
ajouter media-series-montee.timer 40-horaire-$TAG.conf "$ENTETE
# 04:05 -> 04:20 : media-qualite-a-choisir part aussi à 04:05 (même plafond de nuit, même budget d'indexeurs ; refus du 25/12 04:05:22).
[Timer]
OnCalendar=
OnCalendar=*-*-* 04:20:00"
ajouter media-reperes.timer 40-horaire-$TAG.conf "$ENTETE
# 23:00 -> 01:00 (audit L10) : la passe lit environ 1 Go, à 23:00 on regarde encore ; fin inchangée (--jusqua 19:00).
# Priorité déjà au plus bas (Nice 19, E/S au repos, poids 20) : cède aux tâches de 01:15 (intégrité) et 00:20 (remplacements de langue).
[Unit]
Description=Repères d'intro et de générique : de 01:00 à 19:00 (environnement-20261225 ; avant 23:00, accord jmorin 20/12)
[Timer]
OnCalendar=
OnCalendar=*-*-* 01:00:00"
for u in media-vus media-journal-visionnage media-kodi-biblio media-pistes-observation media-ecran-noir; do
  ajouter $u.timer 40-etalement-$TAG.conf "$ENTETE
# Audit L6 : sept minuteries d'une minute partaient à la même seconde (regroupement de systemd dans la marge AccuracySec).
# Marge d'1 s et 0 à 15 s de délai tiré à chaque fois : même travail, lancements étalés.
[Timer]
AccuracySec=1s
RandomizedDelaySec=15s"
done

part_aussitot() {   # $1 = minuterie, $2 = horaire OnCalendar : 0 si l'échéance recalculée depuis le dernier déclenchement est passée
  local der pro
  der=$(systemctl show "$1" -p LastTriggerUSec --value); [[ -n $der && $der != n/a ]] || return 1
  pro=$(systemd-analyze calendar --base-time="$der" "$2" 2>/dev/null | sed -n 's/^ *Next elapse: //p')
  [[ -n $pro ]] && (( $(date -d "$pro" +%s) <= $(date +%s) ))
}
poser() {   # $1 = unité, $2 = fichier, $3 = contenu
  local u=$1 f=$2 c=$3 cal
  if [[ $u == *.timer && $MODE == --appliquer ]] && ! { [[ -f $U/$u.d/$f ]] && [[ $(cat "$U/$u.d/$f") == "$c" ]]; }; then
    cal=$(printf '%s\n' "$c" | sed -n 's/^OnCalendar=\(..*\)$/\1/p' | tail -1)
    if [[ -n $cal ]] && part_aussitot "$u" "$cal"; then
      echo "  à poser plus tard  $u.d/$f : « $cal » partirait tout de suite (dernier passage avant cet horaire) ; relancer après le prochain passage"
      return 0
    fi
  fi
  case $MODE in
    --simuler)
      if [[ -f $U/$u.d/$f ]] && [[ $(cat "$U/$u.d/$f") == "$c" ]]; then echo "  déjà posé  $u.d/$f"; else echo "  à poser    $u.d/$f"; fi ;;
    --appliquer)
      mkdir -p "$SAUV/etc" "$S/$u.d" "$U/$u.d"
      [[ -f $U/$u.d/$f ]] && { mkdir -p "$SAUV/etc/$u.d"; cp -p "$U/$u.d/$f" "$SAUV/etc/$u.d/"; }
      printf '%s\n' "$c" > "$S/$u.d/$f"; chmod 644 "$S/$u.d/$f"
      install -m 644 "$S/$u.d/$f" "$U/$u.d/$f"; echo "  posé       $u.d/$f" ;;
    --retour)
      rm -f "$S/$u.d/$f" "$U/$u.d/$f"; rmdir "$S/$u.d" "$U/$u.d" 2>/dev/null || true; echo "  retiré     $u.d/$f" ;;
  esac
}
for p in "${POSES[@]}"; do IFS='|' read -r u f c <<<"$p"; poser "$u" "$f" "$(printf '%s' "${p#*|*|}")"; done

# G : minuterie du journal des échecs ; J : passage unique de Sonarr ; K : préparation des bandes-annonces
case $MODE in
  --simuler) echo "  $( [[ -f $U/media-trailers-preparer.timer ]] && echo 'déjà posée ' || echo 'à poser    ') media-trailers-preparer.{service,timer} (enable, 06:45)" ;;
  --appliquer)
    for f in media-trailers-preparer.service media-trailers-preparer.timer; do
      [[ -f $U/$f ]] && { mkdir -p "$SAUV/etc"; cp -p "$U/$f" "$SAUV/etc/"; }
      install -m 644 "$S/$f" "$U/$f"
    done ;;
  --retour)
    systemctl disable --now media-trailers-preparer.timer 2>/dev/null || true
    rm -f "$U/media-trailers-preparer.service" "$U/media-trailers-preparer.timer"; echo "  retiré     media-trailers-preparer.{service,timer} (fichiers du dépôt gardés)" ;;
esac
case $MODE in
  --simuler) echo "  $( [[ -f $U/media-sonarr-memoire.timer ]] && echo 'déjà posée ' || echo 'à poser    ') media-sonarr-memoire.{service,timer} (enable, 26/12 02:00)" ;;
  --appliquer)
    for f in media-sonarr-memoire.service media-sonarr-memoire.timer; do
      [[ -f $U/$f ]] && { mkdir -p "$SAUV/etc"; cp -p "$U/$f" "$SAUV/etc/"; }
      install -m 644 "$S/$f" "$U/$f"
    done ;;
  --retour)
    systemctl disable --now media-sonarr-memoire.timer 2>/dev/null || true
    rm -f "$U/media-sonarr-memoire.service" "$U/media-sonarr-memoire.timer"; echo "  retiré     media-sonarr-memoire.{service,timer} (fichiers du dépôt gardés ; compose.yaml : scripts/sonarr-memoire-nuit.py --retour)" ;;
esac
case $MODE in
  --simuler) echo "  $( [[ -f $U/media-erreurs-unites.timer ]] && echo 'déjà posée ' || echo 'à poser    ') media-erreurs-unites.{service,timer} (enable --now)" ;;
  --appliquer)
    for f in media-erreurs-unites.service media-erreurs-unites.timer; do
      [[ -f $U/$f ]] && cp -p "$U/$f" "$SAUV/etc/"
      install -m 644 "$S/$f" "$U/$f"
    done ;;
  --retour)
    systemctl disable --now media-erreurs-unites.timer 2>/dev/null || true
    rm -f "$U/media-erreurs-unites.service" "$U/media-erreurs-unites.timer"; echo "  retiré     media-erreurs-unites.{service,timer} (fichiers du dépôt gardés)" ;;
esac

[[ $MODE == --simuler ]] && { echo "(simulation : rien n'est écrit)"; exit 0; }
systemctl daemon-reload
if [[ $MODE == --appliquer ]]; then
  systemctl enable --now media-erreurs-unites.timer 2>&1 | sed 's/^/  /'
  systemctl enable --now media-sonarr-memoire.timer 2>&1 | sed 's/^/  /'
  systemctl enable --now media-trailers-preparer.timer 2>&1 | sed 's/^/  /'
  echo "copie de l'existant : $SAUV"
  ko=0
  chk() { local v; v=$(systemctl show "$1" -p "$2" --value); [[ $v == *"$3"* ]] || { echo "  CONTRÔLE KO : $1 $2=$v (attendu : $3)"; ko=1; }; }
  chk media-vus.service StartLimitBurst 40
  chk media-qualite-a-choisir-decisions.service OnFailure media-notifier-echec
  chk media-intelligence-jour.service StandardOutput null
  chk media-ssd-usure.service Nice 10
  chk media-series-montee.timer TimersCalendar "04:20:00"
  chk media-erreurs-unites.timer ActiveState active
  chk media-reperes.timer TimersCalendar "01:00:00"
  chk media-ecran-noir.timer RandomizedDelayUSec 15s
  chk media-vus.timer AccuracyUSec 1s
  chk media-sonarr-memoire.timer TimersCalendar "2026-12-26 02:00:00"
  chk media-sonarr-memoire.service Environment DOCKER_CONFIG
  chk media-trailers-preparer.timer TimersCalendar "06:45:00"
  for t in media-reperes media-sonarr-memoire; do
    n=$(systemctl show $t.timer -p NextElapseUSecRealtime --value)
    [[ -n $n ]] && (( $(date -d "$n" +%s) > $(date +%s) + 3600 )) || { echo "  CONTRÔLE KO : $t.timer prochaine échéance « $n » (attendue cette nuit)"; ko=1; }
  done
  (( ko )) && { echo "=> contrôle en échec"; exit 1; }
  echo "=> contrôle OK"
fi
