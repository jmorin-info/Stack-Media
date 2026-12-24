#!/usr/bin/env bash
# tls-maison.sh : certificat HTTPS de la page « Mes demandes » (https://10.0.0.10:8484), autorité locale de la maison (assistant-20261219).
#   --simuler   : affiche les dates d'expiration (autorité, certificat serveur), ne change rien
#   --appliquer : renouvelle le certificat serveur (397 jours, IP:10.0.0.10) avec l'autorité existante, puis redémarre media-demandes
#   --retour    : remet le certificat serveur précédent (copie .avant-<date>), puis redémarre media-demandes
# La clé de l'autorité (secrets/tls/ca.key, 600 root) n'est jamais affichée ni copiée ailleurs. Le téléphone n'a rien à refaire
# tant que l'autorité ne change pas (validité 10 ans).
set -euo pipefail
D=/srv/media-stack/secrets/tls
cd "$D"
case "${1:-}" in
  --simuler)
    for f in ca.crt demandes.crt; do printf '%s : ' "$f"; openssl x509 -in "$f" -noout -enddate; done
    openssl verify -CAfile ca.crt demandes.crt ;;
  --appliquer)
    umask 077
    S=$(date +%Y%m%d-%H%M%S)
    cp -p demandes.crt "demandes.crt.avant-$S"; cp -p demandes.key "demandes.key.avant-$S"
    openssl ecparam -name prime256v1 -genkey -noout -out demandes.key.neuf 2>/dev/null
    openssl req -new -key demandes.key.neuf -config demandes.cnf -out demandes.csr
    openssl x509 -req -in demandes.csr -CA ca.crt -CAkey ca.key -CAserial ca.srl -days 397 -sha256 -extfile demandes.cnf -extensions ext -out demandes.crt.neuf 2>/dev/null
    rm -f demandes.csr
    openssl verify -CAfile ca.crt demandes.crt.neuf >/dev/null
    chown 985:966 demandes.key.neuf demandes.crt.neuf; chmod 600 demandes.key.neuf; chmod 644 demandes.crt.neuf
    # écriture en place (même inode) : les fichiers sont montés un par un dans le conteneur
    cat demandes.key.neuf > demandes.key; cat demandes.crt.neuf > demandes.crt; rm -f demandes.key.neuf demandes.crt.neuf
    docker restart media-demandes >/dev/null
    openssl x509 -in demandes.crt -noout -enddate ;;
  --retour)
    A=$(ls -1t demandes.crt.avant-* 2>/dev/null | head -1); [[ -n "$A" ]] || { echo "aucune copie précédente"; exit 1; }
    K=${A/crt/key}
    cat "$K" > demandes.key; cat "$A" > demandes.crt
    docker restart media-demandes >/dev/null
    openssl x509 -in demandes.crt -noout -enddate ;;
  *) echo "usage : $0 --simuler|--appliquer|--retour"; exit 2 ;;
esac
