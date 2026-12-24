#!/bin/bash
# usage: durcir-unite.sh unite "chemins en ecriture" [internet|local] ["lignes supplementaires du drop-in, separees par \n"]
#   3e argument « internet » : pas de filtre d adresses IP (unites qui appellent une API publique) ; sinon boucle locale, 10.0.0.10 et reseau Docker seulement.
set -euo pipefail
U=$1; RW=$2; NET=${3:-local}; EXTRA=${4:-}
if [[ $NET == internet ]]; then IPL="# acces Internet autorise (API publique) : pas de filtre IP"; else IPL=$(printf "IPAddressAllow=localhost 10.0.0.10 172.31.90.0/24\nIPAddressDeny=any"); fi
D=/etc/systemd/system/$U.service.d
mkdir -p $D
cat > $D/durcissement-20261222.conf <<EOF
# Bac a sable systemd (audit securite 22/12/2026, point 2). Retour : rm ce fichier puis systemctl daemon-reload
[Service]
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$RW
ProtectHome=yes
InaccessiblePaths=/etc/autre-service /srv/autre-service-secrets /srv/autre-service-kb /srv/autre-service-app /root
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictAddressFamilies=AF_UNIX AF_INET
$IPL
CapabilityBoundingSet=CAP_CHOWN CAP_FOWNER CAP_DAC_OVERRIDE
SystemCallFilter=@system-service
SystemCallArchitectures=native
EOF
[[ -z $EXTRA ]] && true || printf "# complements propres a cette unite\n%b\n" "$EXTRA" >> $D/durcissement-20261222.conf
systemctl daemon-reload
