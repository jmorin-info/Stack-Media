#!/usr/bin/env bash
# Poste sur ntfy (sujet « media ») l'échec d'une unité systemd. Appelé par media-notifier-echec@<unité>.service (OnFailure=).
# usage : media-notifier.sh <unité>      (ou : media-notifier.sh --test)
# Le jeton est lu dans secrets/apps.env et transmis à curl par l'entrée standard (jamais dans la ligne de commande ni dans les journaux).
# Limite : si le serveur ntfy lui-même est à l'arrêt (ex. media-stack.service en échec), la notification ne part pas : l'échec reste dans journalctl.
set -euo pipefail
ENVF=/srv/media-stack/secrets/apps.env
U=${1:?unité manquante}
NTFY_URL_LAN=; NTFY_TOKEN=; NTFY_TOPIC=media
while IFS='=' read -r k v; do case $k in NTFY_TOKEN|NTFY_TOPIC) printf -v "$k" '%s' "$v";; esac; done < <(grep -E '^NTFY_(TOKEN|TOPIC)=' "$ENVF")
[[ -n $NTFY_TOKEN ]] || { echo "jeton ntfy absent de $ENVF" >&2; exit 1; }
if [[ $U == --test ]]; then T="[essai] Test de l'alerte d'échec"; M="Notification de test de media-notifier.sh (aucun échec réel)."; P=4; G=probleme
else
  # REGISTRE-20261219 : anti-répétition, une alerte par unité toutes les 6 h (unités lancées toutes les 1 à 5 min)
  ETAT=/run/media-notifier; mkdir -p "$ETAT"; F="$ETAT/${U//\//_}"
  if [[ -f $F ]] && (( $(date +%s) - $(stat -c %Y "$F") < 21600 )); then echo "alerte déjà envoyée pour $U il y a moins de 6 h"; exit 0; fi
  touch "$F"
  T="Problème : échec de $U"; P=4; G=probleme
  M="L'unité $U a échoué le $(date '+%d/%m/%Y à %H:%M') sur $(hostname). Détail : journalctl -u $U -n 50 --no-pager"
fi
# bilan-matin-20261223 : heures calmes (23:00-07:30, scripts/nuit_calme.py) : un échec NON urgent part sur le sujet media-nuit,
# repris par le bilan du matin (07:30). Urgent (toujours poussé sur le téléphone) : la pile, la recréation des conteneurs, le pare-feu
# de la pile, ou la sauvegarde des configurations quand la précédente a aussi échoué (dernière archive de plus de 30 h).
URGENT=1
if [[ $U != --test ]]; then
  case ${U%.service} in
    media-stack|media-slice-nuit|media-isolement) ;;
    media-sauvegarde)
      RECENT=0
      for A in /var/lib/media-sauvegardes/media-config-*.tar.zst*; do
        [[ $A == *.sha256 || ! -f $A ]] && continue
        (( $(date +%s) - $(stat -c %Y "$A") < 108000 )) && RECENT=1
      done
      (( RECENT )) && URGENT=0 ;;
    *) URGENT=0 ;;
  esac
fi
if (( ! URGENT )) && printf '%s' "$M" | timeout 40 python3 -I -c 'import sys; sys.path.insert(0, "/srv/media-stack/scripts"); import lib_commun as lc, nuit_calme; s = nuit_calme.sujet(); sys.exit(2 if not s else (0 if lc.ntfy(sys.argv[1], sys.stdin.read().strip(), priorite=int(sys.argv[2]), categorie="probleme", topic=s) else 1))' "$T" "$P"; then
  echo "heures calmes : échec noté pour le bilan du matin (sujet media-nuit)"; exit 0
fi
# 2e passe homepage-ntfy-20261222 : envoi par lib_commun.ntfy (titre « Échec : <unité> », lien vers Homepage, échecs rapprochés regroupés en
# un seul message) ; si Python ou lib_commun échoue, ancien envoi direct par curl (cette alerte est le filet de sécurité de toutes les unités).
if printf '%s' "$M" | timeout 40 python3 -I /srv/media-stack/scripts/lib_commun.py ntfy "$T" --priorite "$P" --categorie probleme; then exit 0; fi
echo "lib_commun indisponible : envoi direct" >&2
printf 'header = "Authorization: Bearer %s"\n' "$NTFY_TOKEN" |
  curl -sS --max-time 20 --retry 2 -K - -o /dev/null -H "Title: =?UTF-8?B?$(printf %s "$T" | base64 -w0)?=" -H "Priority: $P" -H "Tags: $G" -H "Icon: https://station.exemple.ts.net:3010/icons/notif-probleme.png" -d "$M" "http://127.0.0.1:2586/$NTFY_TOPIC"
