#!/usr/bin/env bash
# lancer-sans-droits.sh : la série kodi-faux-hote sous un utilisateur SANS DROITS (box-absence-20261224, B ; accord de jmorin du 24/12/2026).
# Pourquoi : les commandes « distantes » du faux hôte s'exécutent localement ; en root, un bug de chemin pouvait toucher un fichier de la station
# (incident du 12/12 : mot de passe root de la station changé). Ici :
#   - compte système dédié media-faux-hote (sans mot de passe, sans shell, sans dossier), aucune capacité, NoNewPrivileges ;
#     (pas DynamicUser : il impose RestrictSUIDSGID, dont le filtre seccomp fait échouer tar sur ce noyau, « Function not implemented ») ;
#   - aucun réseau (PrivateNetwork : boucle locale seule) ; /tmp privé, seul endroit inscriptible (ProtectSystem=strict, ProtectHome) ;
#   - /srv/media-stack remplacé par un tmpfs où ne sont montées, en LECTURE SEULE, que des COPIES des fichiers utiles (scripts du kit Kodi,
#     faux hôte, advancedsettings.xml du kit) : ni secrets, ni config, ni médiathèque, ni le vrai dépôt ne sont visibles.
# Aucun test n'exige root (le test « changer-mdp-ssh » vise le faux chpasswd du faux hôte) : aucun n'est sauté.
# Lancé en root par tout-lancer.py (série « kodi-faux-hote ») ; code de sortie = celui de lancer-tests.sh.
set -euo pipefail
PILE=/srv/media-stack
[[ $(id -u) == 0 ]] || { echo "à lancer en root (il prépare la copie puis lâche les droits)"; exit 2; }
# copie dans un dossier visible de systemd (le /tmp de media-tests-nuit est privé) : à côté du dossier de travail de la nuit, sinon /tmp
BASE=${TESTS_NUIT_TRAVAIL:+${TESTS_NUIT_TRAVAIL%/*}}
# environnement-20261225 : tout-lancer.py ne transmet pas TESTS_NUIT_TRAVAIL aux séries, mais met HOME = dossier de travail de la nuit
# (/run/media-tests-nuit/travail, partagé avec l'hôte) ; sans ce repli la copie partait dans le /tmp PRIVÉ de media-tests-nuit, invisible
# de l'unité transitoire : « Failed to set up mount namespacing: /srv/media-stack/plan » (226/NAMESPACE, nuits des 24 et 25/12).
if [[ -z $BASE && ( ${HOME:-} == /run/media-tests-nuit/* || ${HOME:-} == /var/lib/media-tests-nuit/* ) && -d $HOME && -w $HOME ]]; then BASE=$HOME; fi
BASE=${BASE:-/tmp}
ST=$(mktemp -d "$BASE/kfh-copie.XXXXXX"); chmod 700 "$ST"
trap 'rm -rf "$ST"' EXIT
# la copie doit être visible de systemd (espace de montage de l'hôte) : sinon dire pourquoi plutôt qu'un 226 muet
if [[ -r /proc/1/root/ ]] && [[ ! -d /proc/1/root$ST ]]; then
  echo "ÉCHEC : la copie $ST n'est pas visible de systemd (/tmp privé ?) : définir TESTS_NUIT_TRAVAIL vers un dossier partagé" >&2; exit 1
fi
install -d -m 0755 "$ST/scripts/tests/kodi-faux-hote" "$ST/plan/am6b/kit"
for f in kodi-appliquer.sh kodi-activer-connexions.sh kodi-outils.py; do install -m 0755 "$PILE/scripts/$f" "$ST/scripts/$f"; done
for f in lancer-tests.sh faux-kodi.py faux-arr.py; do install -m 0755 "$PILE/scripts/tests/kodi-faux-hote/$f" "$ST/scripts/tests/kodi-faux-hote/$f"; done
install -m 0644 "$PILE/plan/am6b/kit/advancedsettings.xml" "$ST/plan/am6b/kit/advancedsettings.xml"
cp -r "$PILE/plan/am6b/kit/playlists" "$ST/plan/am6b/kit/playlists"; chmod -R a+rX "$ST/plan"
# TemporaryFileSystem en lecture-écriture (root seul, 0755) : en « :ro », systemd ne peut pas y créer les points de montage plan/ et scripts/
# (échec 226/NAMESPACE du 25/12) ; le compte d essai ne peut toujours rien y écrire, les deux dossiers montés restent en lecture seule.
rc=0; systemd-run --quiet --pipe --wait --collect --service-type=exec --unit="essai-kodi-faux-hote-$$" \
  -p User=media-faux-hote -p Group=media-faux-hote -p PrivateNetwork=yes -p PrivateTmp=yes -p ProtectSystem=strict -p ProtectHome=yes -p NoNewPrivileges=yes \
  -p CapabilityBoundingSet= -p AmbientCapabilities= -p RuntimeMaxSec=900 \
  -p "TemporaryFileSystem=$PILE:mode=0755" -p "BindReadOnlyPaths=$ST/scripts:$PILE/scripts $ST/plan:$PILE/plan" \
  -p "InaccessiblePaths=-/etc/autre-service -/srv/autre-service-secrets -/srv/autre-service-kb -/srv/autre-service-app -/srv/media -/var/lib/autre-service" \
  -p WorkingDirectory=/tmp -E LANG=C.UTF-8 \
  /bin/bash "$PILE/scripts/tests/kodi-faux-hote/lancer-tests.sh" || rc=$?
exit $rc
