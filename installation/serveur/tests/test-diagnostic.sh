#!/usr/bin/env bash
# test-diagnostic.sh : vérifie que diagnostic.sh ne laisse passer AUCUN secret.
# Des secrets factices sont posés dans un faux kit, une fausse pile et de faux journaux (docker, journalctl, systemctl
# sont des doublures qui les recrachent, sous plusieurs formes). Le fichier produit ne doit en contenir aucun.
#   bash tests/test-diagnostic.sh        (sans root ; n'utilise ni Docker ni systemd réels)
set -euo pipefail
ICI=$(cd "$(dirname "$0")/.." && pwd)
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
K=$W/kit; PILE=$W/pile; ETAT=$W/etat; B=$W/bin
mkdir -p "$K" "$PILE/secrets/tls" "$ETAT/journal" "$B" "$W/sortie"
cp "$ICI/diagnostic.sh" "$K/"
alea() { openssl rand -hex "$1"; }
CLE_DEB=AbCd$(alea 8)XyZ; MDP_WEB="Mdp-$(alea 6)!"; RAD=$(alea 16); SAMBA=$(openssl rand -base64 18 | tr -d '/+='); SAUV=$(alea 32)
NTFY=tk_$(alea 14); JETON=$(alea 24); BOXMDP="box$(alea 5)"
printf 'MAISON_NOM="Essai"\nSERVEUR_IP=192.0.2.10\nBOX_IP=192.0.2.20\n' > "$K/maison.env"
printf 'DEBRIDEUR_CLE_API=%s\nWEB_UTILISATEUR=admin\nWEB_MOT_DE_PASSE=%s\nBOX_MOT_DE_PASSE_ROOT=%s\nC411_CLE_API=\n' "$CLE_DEB" "$MDP_WEB" "$BOXMDP" > "$K/secrets-maison.env"
printf 'RADARR_API_KEY=%s\nMEDIA_WEB_USER=admin\nMEDIA_WEB_PASSWORD=%s\nNTFY_TOKEN=%s\n' "$RAD" "$MDP_WEB" "$NTFY" > "$PILE/secrets/apps.env"
printf 'DEMANDES_API_TOKEN=%s\n' "$JETON" > "$PILE/secrets/jetons-kit.env"
printf '%s\n' "$SAMBA" > "$PILE/secrets/samba_kodi_password"; printf '%s\n' "$SAUV" > "$PILE/secrets/sauvegarde-config.cle"
openssl genrsa 1024 2>/dev/null > "$PILE/secrets/tls/demandes.key"
CLE_PRIVEE_LIGNE=$(sed -n 2p "$PILE/secrets/tls/demandes.key")
# ce que les journaux pourraient contenir : chaque secret sous une forme différente
FUITES="radarr | GET /api/v3/system/status?apikey=$RAD 200
decypharr | alldebrid key=$CLE_DEB refused
sonarr | Authorization: Bearer $NTFY
bazarr | {\"password\": \"$MDP_WEB\"}
samba | smb://kodi:$SAMBA@192.0.2.10/media
porte | jeton $JETON accepté
sauvegarde | gpg --passphrase $SAUV
box | root password $BOXMDP
tls | $CLE_PRIVEE_LIGNE"
printf '%s\n' "$FUITES" > "$ETAT/journal/20261223-120000-appliquer.log"
for c in docker journalctl; do printf '#!/bin/sh\ncat <<"FIN"\n%s\nFIN\n' "$FUITES" > "$B/$c"; chmod +x "$B/$c"; done
printf '#!/bin/sh\necho "media-sauvegarde.service loaded failed failed"\n' > "$B/systemctl"; chmod +x "$B/systemctl"
rc=0; PATH=$B:$PATH MEDIA_KIT_ESSAI=1 MEDIA_KIT_PILE=$PILE MEDIA_KIT_ETAT=$ETAT MEDIA_KIT_DIAG_DEST=$W/sortie bash "$K/diagnostic.sh" > "$W/sortie.txt" 2>&1 || rc=$?
F=$(ls "$W"/sortie/diagnostic-*.txt 2>/dev/null | head -1)
echec=0
[[ $rc == 0 && -n $F ]] || { echo "ÉCHEC : diagnostic.sh rc=$rc, fichier ${F:-absent}"; cat "$W/sortie.txt"; exit 1; }
[[ $(stat -c %a "$F") == 600 ]] || { echo "ÉCHEC : droits $(stat -c %a "$F") au lieu de 600"; echec=1; }
n=0
for v in "$CLE_DEB" "$MDP_WEB" "$RAD" "$SAMBA" "$SAUV" "$NTFY" "$JETON" "$BOXMDP" "$CLE_PRIVEE_LIGNE"; do
  n=$((n+1))
  if grep -qF -- "$v" "$F"; then echo "ÉCHEC : secret n°$n présent dans le diagnostic"; echec=1; fi
done
grep -q '«masqué»' "$F" || { echo "ÉCHEC : aucun masquage visible"; echec=1; }
grep -q 'DEBRIDEUR_CLE_API=(rempli)' "$F" || { echo "ÉCHEC : l'état « rempli » de la clé du débrideur manque"; echec=1; }
grep -q 'C411_CLE_API=(vide)' "$F" || { echo "ÉCHEC : l'état « vide » manque"; echec=1; }
grep -q 'BOX_IP=192.0.2.20' "$F" || { echo "ÉCHEC : les réglages ordinaires de maison.env manquent"; echec=1; }
grep -q 'media-sauvegarde.service' "$F" || { echo "ÉCHEC : l'unité en échec manque"; echec=1; }
(( echec == 0 )) && echo "OK : $n secrets factices posés sous 9 formes, aucun dans le diagnostic ($(wc -l < "$F") lignes, droits 600)"
exit $echec
