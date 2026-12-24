#!/bin/bash
# usage: rssh.sh 'commande'   (stdin transmis)
P=/srv/media-stack; T=$(mktemp -d /dev/shm/kb.XXXX); chmod 700 $T; trap 'rm -rf $T' EXIT
grep -m1 '^COREELEC_PASSWORD=' $P/secrets/media.env | cut -d= -f2- | tr -d '\r\n' > $T/pw; chmod 600 $T/pw
printf '#!/bin/sh\ncat %s\n' $T/pw > $T/ap; chmod 700 $T/ap
H=$(grep -m1 '^COREELEC_HOST=' $P/secrets/media.env | cut -d= -f2- | tr -d '\r\n')
SSH_ASKPASS=$T/ap SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o UserKnownHostsFile=$P/config/kodi-ssh/known_hosts -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR root@$H "$@"
