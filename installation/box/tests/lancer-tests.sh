#!/usr/bin/env bash
# Essais du kit BOX contre un FAUX hôte local : aucune connexion à une vraie box, secrets factices, tout dans un dossier temporaire.
# Copie étendue du principe de scripts/tests/kodi-faux-hote/ (non modifié) : faux systemctl/pidof, faux Kodi JSON-RPC (tests/faux-kodi.py).
# Usage : tests/lancer-tests.sh            (BUSYBOX=1 : commandes « box » exécutées par busybox, comme CoreELEC ; GARDER=1 : garder le dossier)
# Prérequis : le cache des add-ons officiels (CACHE_ADDONS, défaut /var/lib/kit-box/cache-essais) ; sans lui, téléchargement (réseau).
set -euo pipefail
ICI=$(cd "$(dirname "$0")" && pwd)
KITBOX=$(cd "$ICI/.." && pwd)
INST=$KITBOX/installer-box.sh
CACHE=${CACHE_ADDONS:-/var/lib/kit-box/cache-essais}
W=$(mktemp -d /tmp/kit-box-essai.XXXXXX)
port() { python3 -I -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])'; }
NOK=0; ok() { echo "  [OK] $*"; }; ko() { echo "  [KO] $*"; NOK=$((NOK+1)); }
verif() { local d=$1; shift; if "$@"; then ok "$d"; else ko "$d"; fi; }
PIDS=()
fin() { for f in "$W"/box*; do [[ -x $f/bin/systemctl ]] && "$f/bin/systemctl" stop kodi 2>/dev/null; done; [[ ${GARDER:-0} == 1 ]] && echo "(dossier gardé : $W)" || rm -rf "$W"; }
trap fin EXIT

SECRETS_FAUX='FauxWeb123|FauxSamba456|FauxJetonDemandes|FauxJetonStream|FauxJetonBA|FauxCleRadarr|FauxCleSonarr|FauxRootSsh'

# ---------------------------------------------------------------- fabrique d'une fausse box CoreELEC 21 « neuve » (après l'assistant)
faux_box() {   # faux_box DOSSIER PORT [reference]
  local F=$1 PH=$2
  local UD=$F/storage/.kodi/userdata
  mkdir -p "$F/bin" "$F/run" "$F/etc" "$UD/Database" "$F/storage/.kodi/addons" "$F/storage/.config" "$F/storage/.cache/services" \
    "$F/usr/share/kodi/addons" "$F/sys/class/amhdmitx/amhdmitx0"
  printf 'NAME="CoreELEC"\nVERSION="21.3-Omega_avdvplus_R10 (FAUX)"\nVERSION_ID="21.3"\n' > "$F/etc/os-release"
  cat > "$F/bin/systemctl" <<EOF
#!/bin/sh
P=$F/run/kodi.pid
vivant() { [ -f \$P ] && kill -0 \$(cat \$P) 2>/dev/null; }
case "\$1" in
 stop) if vivant; then kill \$(cat \$P); while vivant; do sleep 0.2; done; fi; rm -f \$P; echo stop >> $F/run/journal-kodi ;;
 start) vivant && exit 0; FAUX_FILMS=3 FAUX_SERIES=2 nohup python3 -I $ICI/faux-kodi.py $F $PH >>$F/run/kodi.log 2>&1 & echo \$! > \$P; sleep 0.7; echo start >> $F/run/journal-kodi ;;
 daemon-reload) : ;;
esac
EOF
  printf '#!/bin/sh\n[ "$1" = kodi.bin ] && [ -f %s/run/kodi.pid ] && kill -0 $(cat %s/run/kodi.pid) 2>/dev/null\n' "$F" "$F" > "$F/bin/pidof"
  printf '#!/bin/sh\nexit 0\n' > "$F/bin/sysctl"
  chmod +x "$F/bin/"*
  if [[ ${BUSYBOX:-0} == 1 ]]; then
    for a in tar sha256sum df du ls cat mkdir chmod mv grep rm tail cut sleep sed awk readlink dirname; do ln -sf "$(command -v busybox)" "$F/bin/$a"; done
  fi
  # Kodi d'usine : guisettings du profil maître, base des add-ons au schéma de Kodi 21, scrapers fournis par le système
  printf '<settings version="2"><setting id="lookandfeel.skin">skin.estuary</setting><setting id="services.deviceuuid">uuid-faux</setting></settings>\n' > "$UD/guisettings.xml"
  sqlite3 "$UD/Database/Addons33.db" "CREATE TABLE installed (id INTEGER PRIMARY KEY, addonID TEXT UNIQUE, enabled BOOLEAN, installDate TEXT, lastUpdated TEXT, lastUsed TEXT, origin TEXT NOT NULL DEFAULT '', disabledReason INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE update_rules (id integer primary key, addonID TEXT, updateRule INTEGER); CREATE UNIQUE INDEX idxUpdate_rules ON update_rules(addonID, updateRule);"
  while read -r a; do [[ -z $a || $a == \#* ]] && continue; mkdir -p "$F/usr/share/kodi/addons/$a"; printf '<addon id="%s" version="1.0.0"/>\n' "$a" > "$F/usr/share/kodi/addons/$a/addon.xml"; done < "$KITBOX/manifeste/systeme-coreelec-21.txt"
  for s in metadata.themoviedb.org.python metadata.tvshows.themoviedb.org.python; do
    mkdir -p "$F/usr/share/kodi/addons/$s/resources"
    cat > "$F/usr/share/kodi/addons/$s/resources/settings.xml" <<'EOF'
<settings version="1"><section id="s"><category id="c"><group id="1">
<setting id="language" type="string"><default>en-US</default><constraints><options><option label="1">en-US</option><option label="2">fr-FR</option></options></constraints></setting>
<setting id="tmdbcertcountry" type="string"><default>us</default><constraints><options><option label="1">us</option><option label="2">fr</option></options></constraints></setting>
<setting id="enable_fanarttv_artwork" type="boolean"><default>true</default></setting>
</group></category></section></settings>
EOF
  done
  # écran : téléviseur 4K HDR10 / HDR10+ sans Dolby Vision, barre de son entre box et TV (TrueHD et DTS-HD annoncés)
  local S=$F/sys/class/amhdmitx/amhdmitx0
  echo 1 > "$S/hpd_state"
  printf '1080p60hz\n2160p24hz\n2160p50hz\n2160p60hz*\n' > "$S/disp_cap"
  printf 'HDR10Plus Supported: 1\nHDR Static Metadata:\n    Supported EOTF:\n        Traditional SDR: 1\n        Traditional HDR: 0\n        SMPTE ST 2084: 1\n        Hybrid Log-Gamma: 1\n' > "$S/hdr_cap"
  printf "The Rx don't support DolbyVision\n" > "$S/dv_cap"
  printf 'CodingType MaxChannels SamplingFreq SampleSize\nPCM, 8 ch, 32/44.1/48/88.2/96/176.4/192 kHz, size 16/20/24 bit\nAC-3, 8 ch, 32/44.1/48 kHz,  MaxBitRate 640kHz\nDolby Digital+, 8 ch, 44.1/48 kHz,  DepVaule 0x1\nDTS, 8 ch, 44.1/48 kHz\nDTS-HD, 8 ch, 44.1/48/88.2/96/176.4/192 kHz\nMAT, 8 ch, 48/192 kHz,  DepVaule 0x1\n' > "$S/aud_cap"
  if [[ ${3:-} == reference ]]; then   # box déjà personnalisée sans le kit (comme la box de référence)
    mkdir -p "$F/storage/.kodi/addons/plugin.video.mes.demandes"; echo '<addon id="plugin.video.mes.demandes" version="1.7.0"/>' > "$F/storage/.kodi/addons/plugin.video.mes.demandes/addon.xml"
  fi
  "$F/bin/systemctl" start kodi; "$F/bin/systemctl" stop kodi; "$F/bin/systemctl" start kodi    # premier démarrage « d'usine »
}

empreinte_box() {   # empreinte des dossiers de la box qui comptent (hors run/ et journaux)
  ( cd "$1/storage" && find .kodi .config .cache/services \( -type f -o -type l \) 2>/dev/null | grep -v '/temp/\|\.pyc$\|__pycache__' | sort \
    | while IFS= read -r f; do if [ -L "$f" ]; then echo "L $(readlink "$f") $f"; else echo "$(sha256sum < "$f" | cut -c1-64) $f"; fi; done ) | sha256sum | cut -c1-16
}

# ---------------------------------------------------------------- configuration factice du foyer
CONF=$W/conf; mkdir -p "$CONF/secrets"
printf 'SERVEUR_IP=192.168.50.10\nBOX_IP=\nPREFERENCE_LANGUE=vo\nQUALITE_MAX=2160p\n' > "$CONF/maison.env"
printf 'BOX_MOT_DE_PASSE_ROOT=FauxRootSsh\n' > "$CONF/secrets-maison.env"
printf 'KODI_USER=kodi\nKODI_PASSWORD=FauxWeb123\nDEMANDES_API_TOKEN=FauxJetonDemandes\nSTREAM_API_TOKEN=FauxJetonStream\nTRAILERS_TOKEN=FauxJetonBA\nRADARR_API_KEY=FauxCleRadarr\nSONARR_API_KEY=FauxCleSonarr\n' > "$CONF/secrets/demandes.env"
printf 'FauxSamba456\n' > "$CONF/secrets/samba_kodi_password"
printf 'WIFI_SSID=\n' > "$CONF/box.env"
chmod 600 "$CONF"/secrets/* "$CONF/secrets-maison.env"
export MAISON_ENV=$CONF/maison.env SECRETS_MAISON=$CONF/secrets-maison.env SECRETS_DIR=$CONF/secrets BOX_ENV=$CONF/box.env KIT_BOX_ETAT=$W/etat
[[ ${BUSYBOX:-0} == 1 ]] && export KODI_FAUX_SH="busybox sh" && echo "(mode busybox : commandes de la box exécutées par busybox sh)"
prepa_cache() { mkdir -p "$W/etat/$1/cache"; [[ -d $CACHE ]] && cp -al "$CACHE"/. "$W/etat/$1/cache/" 2>/dev/null || cp -a "$CACHE"/. "$W/etat/$1/cache/" 2>/dev/null || true; }
GARDE=MAISON_ENV,SECRETS_MAISON,SECRETS_DIR,BOX_ENV,KIT_BOX_ETAT,KODI_FAUX,KODI_FAUX_HTTP,KODI_FAUX_SH,PATH   # variables du faux hôte gardées par sudo
lancer() { local rc=0; "$INST" "$@" > "$W/sortie.txt" 2>&1 || rc=$?; return $rc; }
sans_secret() { ! grep -qE "$SECRETS_FAUX" "$W/sortie.txt" $(ls "$W"/etat/*/journal-*.log 2>/dev/null); }

# ================================================================ A. box neuve
F=$W/box; PH=$(port)
faux_box "$F" "$PH"
export KODI_FAUX=$F KODI_FAUX_HTTP=$PH
prepa_cache faux
AVANT=$(empreinte_box "$F")

echo "### A0. commandes du guide telles qu'écrites (audit produit C36)"
# sans sudo, par un compte ordinaire : message clair en français, rien d'écrit
# (copie dans un dossier lisible par tous : le dépôt d'essai peut être en 700)
NR=$(mktemp -d /tmp/kit-box-nonroot.XXXXXX); mkdir -p "$NR/installation/box"; cp "$INST" "$NR/installation/box/"; chmod -R a+rX "$NR"
rc=0; ( cd "$NR/installation/box" && runuser -u nobody -- ./installer-box.sh --simuler ) > "$W/sortie.txt" 2>&1 || rc=$?; rm -rf "$NR"
verif "sans sudo : refus (rc=$rc)" test "$rc" = 2
verif "sans sudo : message en français qui donne la bonne commande" grep -q "sudo ./installer-box.sh --simuler" "$W/sortie.txt"
verif "sans sudo : aucun message anglais « Permission denied »" bash -c "! grep -qi 'permission denied' '$W/sortie.txt'"
verif "sans sudo : box inchangée" test "$(empreinte_box "$F")" = "$AVANT"

echo "### A1. sudo ./installer-box.sh --simuler (depuis installation/box/, comme dans le guide ; --preserve-env garde l'adresse du faux hôte ; sudo -E est refusé par sudo-rs)"
rc=0; ( cd "$KITBOX" && sudo --preserve-env="$GARDE" ./installer-box.sh --simuler --non-interactif ) > "$W/sortie.txt" 2>&1 || rc=$?
verif "code retour 0 (rc=$rc)" test "$rc" = 0
verif "chaîne du skin complète (« présent » partout)" grep -q "étapes « présent »" "$W/sortie.txt"
verif "add-ons tiers vérifiés (empreintes)" grep -q "add-ons prêts" "$W/sortie.txt"
verif "réponse détectée : TV 4K HDR10+ sans Dolby Vision" grep -q "TV_HDR  *hdr10plus" "$W/sortie.txt"
verif "réponse proposée : son par eARC (défaut sûr), TrueHD et DTS-HD annoncés" grep -q "SON_BRANCHEMENT  *tv-earc" "$W/sortie.txt"
verif "explications des choix affichées" grep -q "Son « bitstream » (passthrough)" "$W/sortie.txt"
verif "box strictement inchangée" test "$(empreinte_box "$F")" = "$AVANT"
verif "aucune sauvegarde ni marqueur posé sur la box" test ! -e "$F/storage/.kit-maison"
verif "aucun secret dans la sortie ni le journal" sans_secret

echo "### A2. sudo ./installer-box.sh --appliquer"
rc=0; ( cd "$KITBOX" && sudo --preserve-env="$GARDE" ./installer-box.sh --appliquer --non-interactif ) > "$W/sortie.txt" 2>&1 || rc=$?
verif "code retour 0 (rc=$rc)" test "$rc" = 0 || tail -30 "$W/sortie.txt"
UD=$F/storage/.kodi/userdata
verif "sauvegarde d'origine sur la box et sur le serveur, sha256 identiques" bash -c "cmp -s '$F/storage/.kit-maison/origine.tar' '$W/etat/faux/origine/origine.tar'"
verif "habillage Arctic Fuse 3 actif (JSON-RPC, contrôle)" grep -q "habillage actif : skin.arctic.fuse.3" "$W/sortie.txt"
verif "add-ons : tous connus et actifs" grep -q "\[OK\] add-ons actifs" "$W/sortie.txt"
verif "sources Films et Séries joignables" bash -c "grep -c 'joignable' '$W/sortie.txt' | grep -q 2"
verif "bibliothèque qui se remplit (3 films, 2 séries)" grep -q "bibliothèque : 3 film(s), 2 série(s)" "$W/sortie.txt"
verif "profils home + Enfants" grep -q "profil « Enfants » présent" "$W/sortie.txt"
verif "passwords.xml en 600, identifiant SMB vers le serveur du foyer" bash -c "[ \$(stat -c %a '$UD/profiles/home/passwords.xml') = 600 ] && grep -q 'smb://192.168.50.10/media' '$UD/profiles/home/passwords.xml'"
verif "sources.xml sans identifiant" bash -c "! grep -q FauxSamba456 '$UD/profiles/home/sources.xml'"
verif "Enfants partage Database, sources, mots de passe (liens)" bash -c "[ -L '$UD/profiles/enfants/Database' ] && [ -L '$UD/profiles/enfants/sources.xml' ] && [ -L '$UD/profiles/enfants/passwords.xml' ]"
verif "scrapers TMDb en français sur les 2 sources" bash -c "sqlite3 '$UD/profiles/home/Database/MyVideos131.db' \"select count(*) from path where strSettings like '%fr-FR%'\" | grep -q 2"
verif "Addons33.db : add-ons inscrits actifs et gelés" bash -c "[ \$(sqlite3 '$UD/Database/Addons33.db' 'select count(*) from installed where enabled=1') -ge 40 ] && [ \$(sqlite3 '$UD/Database/Addons33.db' 'select count(*) from update_rules') -ge 40 ]"
verif "réglage audio : passthrough TrueHD (barre)" grep -q '<setting id="audiooutput.truehdpassthrough">true' "$UD/profiles/home/guisettings.xml"
verif "réglage écran : liste blanche 16 modes" bash -c "grep -o 'id=\"videoscreen.whitelist\">[^<]*' '$UD/profiles/home/guisettings.xml' | tr ',' '\n' | grep -c pstd | grep -q 16"
verif "réglages des add-ons maison : service du foyer" grep -q "http://192.168.50.10:8480" "$UD/profiles/home/addon_data/plugin.video.mes.demandes/settings.xml"
verif "correctif TMDb Helper en français présent" bash -c "grep -rq 'fr_format' '$F/storage/.kodi/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/'"
verif "aucun secret dans la sortie ni le journal" sans_secret
ARRETS=$(grep -c stop "$F/run/journal-kodi")

echo "### A3. --appliquer relancé (idempotence)"
rc=0; lancer --appliquer --non-interactif || rc=$?
verif "code retour 0 (rc=$rc)" test "$rc" = 0
verif "rien à poser" grep -q "rien à poser : la box est déjà conforme" "$W/sortie.txt"
verif "scrapers déjà configurés" grep -q "déjà configuré" "$W/sortie.txt"
verif "Kodi n'a pas été arrêté" test "$(grep -c stop "$F/run/journal-kodi")" = "$ARRETS"
verif "sauvegarde d'origine conservée telle quelle" grep -q "déjà faite lors de la première installation" "$W/sortie.txt"

echo "### A4. lecture en cours : le kit refuse d'arrêter Kodi"
: > "$F/run/lecture-en-cours"
printf 'HDMI_GARDE=oui\n' >> "$CONF/box.env"     # un changement à poser
rc=0; lancer --appliquer --non-interactif || rc=$?
verif "refus (rc=$rc), message clair" bash -c "[ $rc != 0 ] && grep -q 'une lecture est en cours' '$W/sortie.txt'"
rm -f "$F/run/lecture-en-cours"
rc=0; lancer --appliquer --non-interactif || rc=$?
verif "reprise après la lecture : option posée (rc=$rc)" bash -c "[ $rc = 0 ] && [ -L '$F/storage/.config/system.d/kodi.service.wants/hdmi-garde.service' ]"
sed -i '/HDMI_GARDE/d' "$CONF/box.env"

echo "### A5. sudo ./installer-box.sh --retour"
rc=0; ( cd "$KITBOX" && sudo --preserve-env="$GARDE" ./installer-box.sh --retour ) > "$W/sortie.txt" 2>&1 || rc=$?
verif "code retour 0 (rc=$rc)" test "$rc" = 0
"$F/bin/systemctl" stop kodi; "$F/bin/systemctl" start kodi
verif "box revenue EXACTEMENT à l'état d'origine (empreinte de .kodi, .config, .cache/services)" test "$(empreinte_box "$F")" = "$AVANT"
verif "aucun secret dans la sortie" sans_secret

echo "### A6. --appliquer après --retour (réinstallation)"
rc=0; lancer --appliquer --non-interactif || rc=$?
verif "code retour 0 (rc=$rc)" test "$rc" = 0
verif "contrôle conforme" grep -q "tout est conforme" "$W/sortie.txt"
"$F/bin/systemctl" stop kodi

# ================================================================ B. box déjà personnalisée sans le kit (box de référence) : refus
echo "### B. box personnalisée hors kit : refus sans rien toucher"
F2=$W/box-ref; PH2=$(port)
faux_box "$F2" "$PH2" reference
export KODI_FAUX=$F2 KODI_FAUX_HTTP=$PH2
AV2=$(empreinte_box "$F2")
rc=0; lancer --appliquer --non-interactif || rc=$?
verif "refus (rc=$rc)" test "$rc" != 0
verif "message « déjà personnalisée »" grep -q "déjà personnalisée sans ce kit" "$W/sortie.txt"
verif "box inchangée" test "$(empreinte_box "$F2")" = "$AV2"
"$F2/bin/systemctl" stop kodi

echo
if [[ $NOK == 0 ]]; then echo "TOUS LES ESSAIS SONT PASSÉS"; else echo "$NOK ESSAI(S) EN ÉCHEC"; fi
exit $NOK
