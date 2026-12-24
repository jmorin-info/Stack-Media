#!/usr/bin/env bash
# kodi-appliquer.sh : kit Kodi pour l'Ugoos AM6B+ (CoreELEC 21.3 avdvplus, Kodi 21, profil « home »).
#
# Modes :
#   --simuler                 aucune écriture sur la box (SSH en lecture seule si joignable, sinon données d'exemple)
#   --appliquer               arrêt de Kodi, sauvegarde box + station, fichiers, scrapers, serveur web, réglages, contrôle
#   --retour [HORODATAGE]     restaure la sauvegarde /storage/backup-claude-<HORODATAGE> (la dernière par défaut)
#   --changer-mdp-ssh --simuler|--appliquer
#                             change le mot de passe SSH root de la box et met à jour media.env.
#                             DÉSACTIVÉ par défaut : exige KODI_AUTORISER_MDP_SSH=oui (demande explicite de jmorin).
#
# Ordre --appliquer : contrôles -> arrêt propre de Kodi (systemctl stop kodi ; Kodi écrit alors ses réglages)
#   -> sauvegarde horodatée sur la box ET copie sur la station (bases cohérentes car Kodi est arrêté)
#   -> advancedsettings.xml, sources.xml, passwords.xml, scrapers (table path de MyVideos*.db)
#   -> démarrage -> serveur web par JSON-RPC (Settings.SetSettingValue, TCP 9090 via tunnel SSH)
#   -> cache 512 Mo / readfactor adaptatif / SMB3 min / bibliothèque / add-on cassé désactivé (JSON-RPC HTTP)
#   -> redémarrage -> contrôle (JSONRPC.Ping authentifié, sources, lecture SMB).
# Secrets : jamais affichés ni passés en argument. Le mot de passe SSH transite par un fichier temporaire 600
#   (sshpass -f si présent, sinon SSH_ASKPASS), supprimé à la sortie.
# Test : KODI_FAUX=<dossier> remplace la box par un faux hôte local (voir scripts/tests/kodi-faux-hote/).
set -euo pipefail
umask 077

PILE=/srv/media-stack
OUTILS=$PILE/scripts/kodi-outils.py
KIT=$PILE/plan/am6b/kit
export KIT_SECRETS=${KIT_SECRETS:-$PILE/secrets}
export KIT_SAUVEGARDES=${KIT_SAUVEGARDES:-$PILE/sauvegardes}
SECRETS=$KIT_SECRETS
SAUV=$KIT_SAUVEGARDES
FAUX=${KODI_FAUX:-}
R=${FAUX}                       # préfixe de la racine de la box (vide en réel)
ST=$R/storage
UD=$ST/.kodi/userdata
TS=$(date +%Y%m%d-%H%M%S)

usage() { echo "usage : $0 --simuler | --appliquer | --retour [AAAAMMJJ-HHMMSS] | --changer-mdp-ssh --simuler|--appliquer" >&2; exit 2; }
MODE=""; MDP=0; HORO=""
for a in "$@"; do
  case $a in
    --simuler|--appliquer|--retour) [[ -z $MODE ]] || usage; MODE=$a ;;
    --changer-mdp-ssh) MDP=1 ;;
    [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]) HORO=$a ;;
    *) usage ;;
  esac
done
[[ -n $MODE ]] || usage
[[ $MDP == 1 && $MODE == --retour ]] && usage
[[ -n $HORO && $MODE != --retour ]] && usage

etape() { printf '\n== %s\n' "$*"; }
info()  { printf '  %s\n' "$*"; }
die()   { printf 'ERREUR : %s\n' "$*" >&2; exit 1; }
py()    { python3 -I "$OUTILS" "$@"; }
sec()   { grep -m1 "^$1=" "$SECRETS/$2" 2>/dev/null | cut -d= -f2- || true; }   # à rediriger, jamais afficher

TMP=$(mktemp -d "/dev/shm/kodi-kit.XXXXXX" 2>/dev/null || mktemp -d)
KODI_ARRETE=0
SSH_MAITRE=0
nettoyer() {
  local rc=$?
  if [[ $KODI_ARRETE == 1 ]]; then
    echo "!! Kodi était arrêté par le kit : tentative de redémarrage" >&2
    rssh "systemctl start kodi" || echo "!! redémarrage impossible : sur la box, lancer « systemctl start kodi »" >&2
  fi
  if [[ $rc != 0 && $MODE == --appliquer && $MDP == 0 && -n ${BOX_SAUV:-} ]]; then
    echo "!! Échec (code $rc). Retour arrière : $0 --retour $TS" >&2
  fi
  [[ $SSH_MAITRE == 1 ]] && ssh "${SSHOPT[@]}" -O exit "$U@$H" >/dev/null 2>&1 || true
  rm -rf "$TMP"
  exit $rc
}
trap nettoyer EXIT

# ------------------------------------------------------------------ secrets et outils
etape "Contrôles locaux"
for t in python3 ssh tar sha256sum; do command -v "$t" >/dev/null || die "outil manquant : $t"; done
for k in COREELEC_HOST COREELEC_PASSWORD; do [[ -n $(sec "$k" media.env) ]] || die "secret manquant : $k (media.env)"; done
for k in KODI_WEB_USER KODI_WEB_PASSWORD SAMBA_USER; do [[ -n $(sec "$k" apps.env) ]] || die "secret manquant : $k (apps.env)"; done
[[ -s $SECRETS/samba_kodi_password ]] || die "secret manquant : samba_kodi_password"
[[ -f $KIT/advancedsettings.xml ]] || die "fichier du kit manquant : $KIT/advancedsettings.xml"
H=$(sec COREELEC_HOST media.env)
U=${KODI_SSH_USER:-root}          # CoreELEC n'accepte que root en SSH
info "secrets présents (noms seulement) : COREELEC_HOST COREELEC_PASSWORD KODI_WEB_USER KODI_WEB_PASSWORD SAMBA_USER samba_kodi_password"
info "box : $U@$H$([[ -n $FAUX ]] && echo " (FAUX HÔTE LOCAL : $FAUX)")"

sec COREELEC_PASSWORD media.env | tr -d '\n' > "$TMP/pw"; chmod 600 "$TMP/pw"
creer_askpass() { printf "#!/bin/sh\ncat '%s'\n" "$2" > "$1"; chmod 700 "$1"; }
auth_pour() {   # auth_pour FICHIER_MDP -> remplit AUTH
  if command -v sshpass >/dev/null; then AUTH=(sshpass -f "$1")
  else creer_askpass "$TMP/askpass-$(basename "$1")" "$1"; AUTH=(env SSH_ASKPASS="$TMP/askpass-$(basename "$1")" SSH_ASKPASS_REQUIRE=force); fi
}
auth_pour "$TMP/pw"
command -v sshpass >/dev/null && info "authentification : sshpass -f (fichier temporaire 600)" \
  || info "authentification : SSH_ASKPASS (sshpass absent de la station ; fichier temporaire 600)"
# Faux hôte : rien n'est écrit dans la pile réelle (le dossier SSH va dans le dossier temporaire).
if [[ -n $FAUX ]]; then SSHDIR=$TMP/kodi-ssh; else SSHDIR=$PILE/config/kodi-ssh; fi
mkdir -p "$SSHDIR"; chmod 700 "$SSHDIR"
SSHOPT=(-o ControlMaster=auto -o "ControlPath=$TMP/cm" -o ControlPersist=900 -o ConnectTimeout=8
        -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$SSHDIR/known_hosts"
        -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive
        -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR -o ServerAliveInterval=15)

rssh() {   # commande distante (sh POSIX / busybox) ; stdin transmis
  if [[ -n $FAUX ]]; then PATH="$FAUX/bin:$PATH" KODI_FAUX="$FAUX" ${KODI_FAUX_SH:-sh} -c "$1"
  else "${AUTH[@]}" ssh "${SSHOPT[@]}" "$U@$H" "$1"; fi
}
ouvrir_ssh() {
  [[ -n $FAUX ]] && return 0
  "${AUTH[@]}" ssh "${SSHOPT[@]}" -o ControlMaster=yes -fN "$U@$H" </dev/null >/dev/null 2>"$TMP/ssh.err" \
    || { sed 's/^/  ssh : /' "$TMP/ssh.err" >&2; return 1; }
  SSH_MAITRE=1
}
joignable() { [[ -n $FAUX ]] || timeout 4 bash -c "exec 3<>/dev/tcp/$H/22" 2>/dev/null; }

if [[ -n $FAUX ]]; then HTTP=127.0.0.1:${KODI_FAUX_HTTP:?}; else HTTP=$H:8080; fi
TCP=""
ouvrir_tunnel() {   # JSON-RPC TCP 9090 de la box (écoute sur 127.0.0.1 côté box) via le maître SSH
  if [[ -n $FAUX ]]; then TCP=127.0.0.1:${KODI_FAUX_TCP:?}; return 0; fi
  local lp; lp=$(python3 -I -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
  ssh "${SSHOPT[@]}" -O forward -L "127.0.0.1:$lp:127.0.0.1:9090" "$U@$H" >/dev/null 2>&1 && TCP=127.0.0.1:$lp || TCP=""
}

kodi_arreter() {
  rssh 'systemctl stop kodi; i=0; while pidof kodi.bin >/dev/null 2>&1; do i=$((i+1)); [ $i -gt 40 ] && exit 1; sleep 1; done' \
    || die "Kodi ne s'arrête pas"
  KODI_ARRETE=1; info "Kodi arrêté proprement (réglages écrits par Kodi)"
}
kodi_demarrer() { rssh "systemctl start kodi"; KODI_ARRETE=0; info "Kodi démarré"; }
attendre() { py kodi attendre --http "$HTTP" ${TCP:+--tcp "$TCP"}; }
pousser() {   # pousser FICHIER_LOCAL CHEMIN_DISTANT PERMS (écriture atomique)
  rssh "cat > '$2.claude-new' && chmod $3 '$2.claude-new' && mv -f '$2.claude-new' '$2'" < "$1"
  info "écrit : $2"
}

# ------------------------------------------------------------------ accès box
EN_LIGNE=0
etape "Accès à la box"
if joignable && ouvrir_ssh; then
  EN_LIGNE=1
  rssh "cat '$R/etc/os-release'" > "$TMP/os-release" || true
  grep -qi coreelec "$TMP/os-release" || die "l'hôte $H n'est pas une CoreELEC : arrêt"
  info "système : $(grep -m1 '^VERSION=' "$TMP/os-release" | cut -d= -f2- | tr -d '"')"
  rssh "[ -d '$UD' ]" || die "$UD absent"
  info "Kodi : $(rssh 'pidof kodi.bin >/dev/null 2>&1 && echo actif || echo arrêté')"
  info "espace libre /storage : $(rssh "df -k '$ST' | tail -1" | awk '{printf "%d Mo", $4/1024}')"
else
  [[ $MODE == --simuler ]] || die "box $H injoignable (SSH) : rien n'a été fait"
  info "box $H INJOIGNABLE : simulation hors ligne sur des données d'exemple"
fi

# ------------------------------------------------------------------ mode : mot de passe SSH
if [[ $MDP == 1 ]]; then
  etape "Changement du mot de passe SSH root de la box (mode optionnel)"
  if [[ $MODE == --simuler || $EN_LIGNE == 0 ]]; then
    info "[simulation] générer 24 caractères alphanumériques (fichier temporaire 600)"
    info "[simulation] sur la box : chpasswd (ou passwd) via stdin, jamais en argument"
    info "[simulation] vérifier une NOUVELLE connexion SSH avec le nouveau mot de passe"
    info "[simulation] si OK : copie de media.env dans $SAUV/<date>-kodi-mdp-ssh/ puis COREELEC_PASSWORD mis à jour"
    info "[simulation] si KO : l'ancien mot de passe est remis par la connexion déjà ouverte"
    info "Pour appliquer (sur demande explicite de jmorin) : KODI_AUTORISER_MDP_SSH=oui $0 --changer-mdp-ssh --appliquer"
    exit 0
  fi
  [[ ${KODI_AUTORISER_MDP_SSH:-non} == oui ]] || die "mode désactivé par défaut : relancer avec KODI_AUTORISER_MDP_SSH=oui si jmorin le demande"
  python3 -I -c 'import secrets,string;a=string.ascii_letters+string.digits;print("".join(secrets.choice(a) for _ in range(24)),end="")' > "$TMP/pw.nouveau"
  rssh "ls -l '$R/etc/shadow'" | sed 's/^/  /'
  changer='IFS= read -r p; if command -v chpasswd >/dev/null 2>&1; then printf "%s:%s\n" "'"$U"'" "$p" | chpasswd; else printf "%s\n%s\n" "$p" "$p" | passwd "'"$U"'" >/dev/null; fi'
  if [[ -n $FAUX ]]; then   # faux hôte : JAMAIS le chpasswd/passwd de la station (busybox sh préfère ses applets)
    [[ -x $FAUX/bin/chpasswd && $FAUX == /tmp/* ]] || die "faux hôte invalide pour ce mode"
    changer='IFS= read -r p; printf "%s:%s\n" "'"$U"'" "$p" | "'"$FAUX"'/bin/chpasswd"'
  fi
  { cat "$TMP/pw.nouveau"; echo; } | rssh "$changer" || die "changement refusé par la box : mot de passe inchangé"
  ok=0
  if [[ -n $FAUX ]]; then cmp -s "$FAUX/etc/mdp-root" "$TMP/pw.nouveau" && ok=1
  else
    auth_pour "$TMP/pw.nouveau"; NOUV=("${AUTH[@]}"); auth_pour "$TMP/pw"
    "${NOUV[@]}" ssh "${SSHOPT[@]}" -o ControlMaster=no -o ControlPath=none "$U@$H" true </dev/null && ok=1
  fi
  if [[ $ok != 1 ]]; then
    { cat "$TMP/pw"; echo; } | rssh "$changer" || true
    die "nouvelle connexion KO : ancien mot de passe remis ; media.env inchangé"
  fi
  d="$SAUV/$TS-kodi-mdp-ssh"; mkdir -p "$d"; chmod 700 "$d"; cp -p "$SECRETS/media.env" "$d/media.env"
  python3 -I - "$SECRETS/media.env" "$TMP/pw.nouveau" <<'EOF'
import sys
env, nouveau = sys.argv[1], open(sys.argv[2]).read().strip()
lignes = open(env).read().splitlines()
lignes = [("COREELEC_PASSWORD=" + nouveau) if l.startswith("COREELEC_PASSWORD=") else l for l in lignes]
open(env, "w").write("\n".join(lignes) + "\n")
EOF
  chmod 600 "$SECRETS/media.env"
  [[ $(sec COREELEC_PASSWORD media.env) == "$(cat "$TMP/pw.nouveau")" ]] || die "media.env non mis à jour (copie : $d/media.env)"
  info "mot de passe SSH changé, vérifié par une nouvelle connexion, media.env mis à jour (ancienne copie : $d/media.env)"
  info "retour : remettre $d/media.env puis changer le mot de passe sur la box (passwd)"
  exit 0
fi

# ------------------------------------------------------------------ profil Kodi
etape "Profil Kodi"
if [[ $EN_LIGNE == 1 ]]; then rssh "cat '$UD/profiles.xml' 2>/dev/null || true" > "$TMP/profiles.xml"
else cat > "$TMP/profiles.xml" <<'EOF'
<profiles><lastloaded>1</lastloaded><useloginscreen>false</useloginscreen>
<profile><name>Master user</name><directory pathversion="1">special://masterprofile/</directory></profile>
<profile><name>home</name><directory pathversion="1">special://masterprofile/profiles/home/</directory>
<hasdatabases>true</hasdatabases><hassources>true</hassources></profile></profiles>
EOF
fi
[[ -s $TMP/profiles.xml ]] || rm -f "$TMP/profiles.xml"
IFS='|' read -r PDIR PNOM PDB PSRC < <(py profil "$TMP/profiles.xml") || true
[[ -n ${PDIR:-} && -n ${PNOM:-} ]] || die "profil Kodi indéterminé"
PREL=""; [[ $PDIR == . ]] || PREL="$PDIR/"
R_SRC=$([[ $PSRC == 1 ]] && echo "${PREL}sources.xml" || echo sources.xml)
R_PWD="${PREL}passwords.xml"
R_GUI="${PREL}guisettings.xml"
R_DBD=$([[ $PDB == 1 ]] && echo "${PREL}Database" || echo Database)
R_PL="${PREL}playlists/video"      # special://profile/playlists/video (listes par genre pour les widgets)
PLS=""; for f in "$KIT"/playlists/*.xsp; do PLS="$PLS $R_PL/kit-$(basename "$f")"; done
info "profil au démarrage : « $PNOM » ($PDIR) ; sources : $R_SRC ; base : $R_DBD"

# ------------------------------------------------------------------ mode --retour
if [[ $MODE == --retour ]]; then
  etape "Retour arrière"
  if [[ -z $HORO ]]; then
    HORO=$(rssh "ls -1d '$ST'/backup-claude-* 2>/dev/null | tail -1" | sed 's#.*backup-claude-##')
    [[ -n $HORO ]] || HORO=$(ls -1d "$SAUV"/kodi-[0-9]* 2>/dev/null | tail -1 | sed 's#.*/kodi-##')
  fi
  [[ -n $HORO ]] || die "aucune sauvegarde trouvée (box ni station)"
  B=$ST/backup-claude-$HORO; LOC=$SAUV/kodi-$HORO
  info "sauvegarde : $B (copie station : $LOC)"
  attendu=$(cut -d' ' -f1 "$LOC/userdata.tar.sha256" 2>/dev/null || true)
  surbox=$(rssh "sha256sum '$B/userdata.tar' 2>/dev/null | cut -d' ' -f1" || true)
  if [[ -z $surbox || ( -n $attendu && $surbox != "$attendu" ) ]]; then
    [[ -s $LOC/userdata.tar ]] || die "sauvegarde absente ou altérée sur la box et pas de copie station"
    info "sauvegarde box absente ou différente : la copie station sera renvoyée"
    rssh "mkdir -p '$B' && chmod 700 '$B'"
    for f in userdata.tar liste.txt absents.txt; do pousser "$LOC/$f" "$B/$f" 600; done
  fi
  info "fichiers restaurés : $(rssh "cat '$B/liste.txt'" | tr '\n' ' ')"
  info "fichiers retirés (absents avant le kit) : $(rssh "cat '$B/absents.txt' 2>/dev/null" | tr '\n' ' ')"
  info "pensez d'abord à : kodi-activer-connexions.sh --retour (si les connexions Radarr/Sonarr ont été activées)"
  kodi_arreter
  rssh "cd '$UD' && tar -xf '$B/userdata.tar' && if [ -f '$B/absents.txt' ]; then while IFS= read -r f; do [ -n \"\$f\" ] && rm -f \"\$f\"; done < '$B/absents.txt'; fi"
  info "sauvegarde $HORO restaurée"
  kodi_demarrer
  info "contrôle : Kodi relancé ; vérifier l'écran d'accueil. La sauvegarde $B est conservée."
  exit 0
fi

# ------------------------------------------------------------------ état actuel (lecture)
AV=$TMP/avant; NV=$TMP/nouveau; mkdir -p "$AV/$R_DBD" "$NV"
MV=""
lire_etat() {   # copie en LECTURE des fichiers actuels (Kodi peut tourner : simulation uniquement)
  local f
  for f in advancedsettings.xml mediasources.xml "$R_SRC" "$R_PWD" "$R_GUI"; do
    mkdir -p "$(dirname "$AV/$f")"
    rssh "cat '$UD/$f' 2>/dev/null || true" > "$AV/$f"; [[ -s $AV/$f ]] || rm -f "$AV/$f"
  done
  MV=$(rssh "ls '$UD/$R_DBD' 2>/dev/null" | grep -E '^MyVideos[0-9]+\.db$' | sort -V | tail -1 || true)
  if [[ -n $MV ]]; then rssh "cat '$UD/$R_DBD/$MV'" > "$AV/$R_DBD/$MV"; fi
}
lire_scraper() {   # réglages du scraper installé (profil utilisateur puis système)
  rssh "for f in '$ST/.kodi/addons/$1/resources/settings.xml' '$R/usr/share/kodi/addons/$1/resources/settings.xml'; do [ -f \"\$f\" ] && { cat \"\$f\"; exit 0; }; done; exit 0" > "$TMP/regl-$1.xml"
  if [[ -s $TMP/regl-$1.xml ]]; then info "réglages du scraper $1 : lus sur la box"; else rm -f "$TMP/regl-$1.xml"; info "scraper $1 : réglages introuvables"; fi
}
SCR_F=metadata.themoviedb.org.python; SCR_S=metadata.tvshows.themoviedb.org.python

generer() {   # construit les fichiers cibles dans $NV à partir de $AV
  local modedb=$1
  etape "Fichiers cibles"
  cp "$KIT/advancedsettings.xml" "$NV/advancedsettings.xml"
  if [[ -f $AV/advancedsettings.xml ]] && ! cmp -s "$AV/advancedsettings.xml" "$NV/advancedsettings.xml"; then
    info "advancedsettings.xml existant : il sera remplacé (copie dans la sauvegarde). Différences :"
    diff -u "$AV/advancedsettings.xml" "$NV/advancedsettings.xml" | sed -E 's#(<pass>)[^<]*#\1***#; s/^/    /' || true
  else info "advancedsettings.xml : $([[ -f $AV/advancedsettings.xml ]] && echo identique || echo 'création (absent aujourd’hui)')"; fi
  info "sources.xml ($R_SRC) :"
  py sources "$AV/$R_SRC" "$NV/sources.xml" | sed 's/^/  /'
  diff -u "$AV/$R_SRC" "$NV/sources.xml" 2>/dev/null | sed -E 's#(://)[^/@ <]+@#\1***@#g; s#(://[^ <?]*)\?[^< ]*#\1?***#g; s/^/    /' || true
  if [[ -f $AV/mediasources.xml ]]; then
    info "mediasources.xml (emplacements réseau mémorisés) :"
    py mediasources "$AV/mediasources.xml" "$NV/mediasources.xml" | sed 's/^/  /'
  fi
  info "passwords.xml ($R_PWD) :"
  py passwords "$AV/$R_PWD" "$NV/passwords.xml" | sed 's/^/  /'
  DB_OK=0
  if [[ -n $MV ]]; then
    info "scrapers dans $R_DBD/$MV (table path) :"
    cp "$AV/$R_DBD/$MV" "$NV/$MV"
    if py scrapers "$NV/$MV" "$TMP/regl-$SCR_F.xml" "$TMP/regl-$SCR_S.xml" "$modedb" | sed 's/^/  /'; then DB_OK=1
    else info "étape scrapers abandonnée : base inchangée, procédure manuelle (KIT-KODI.md §5)"; fi
  else info "base MyVideos*.db introuvable : scrapers à régler à la main (KIT-KODI.md §5)"; fi
}

# ------------------------------------------------------------------ mode --simuler
if [[ $MODE == --simuler ]]; then
  if [[ $EN_LIGNE == 1 ]]; then
    etape "Lecture de l'état actuel (lecture seule)"
    lire_etat; lire_scraper "$SCR_F"; lire_scraper "$SCR_S"
  else
    mkdir -p "$(dirname "$AV/$R_SRC")"
    cat > "$AV/$R_SRC" <<'EOF'
<sources><video><default pathversion="1"></default>
<source><name>AllDebrid</name><path pathversion="1">nfs://https://myfiles.debrid.it/exemple/</path><allowsharing>true</allowsharing></source>
<source><name>Disque USB</name><path pathversion="1">/var/media/Nouveau nom/</path><allowsharing>true</allowsharing></source>
</video><files><default pathversion="1"></default></files></sources>
EOF
    info "(exemple : source debrid cassée + disque USB ; pas de base : étape scrapers non simulable hors ligne)"
  fi
  generer --simuler
  etape "Actions prévues (--appliquer)"
  cat <<EOF
  1. systemctl stop kodi (attente de la fin de kodi.bin)
  2. sauvegarde : $ST/backup-claude-<date>/userdata.tar (+ liste.txt, absents.txt, sha256)
     copie station : $SAUV/kodi-<date>/ (700), empreinte vérifiée
  3. écrire $UD/advancedsettings.xml, $UD/$R_SRC, $UD/$R_PWD (600), listes par genre $UD/$R_PL/kit-*.xsp$([[ ${DB_OK:-0} == 1 ]] && echo ", $UD/$R_DBD/$MV")
  4. systemctl start kodi ; serveur web : Settings.SetSettingValue (port 8080, KODI_WEB_*) via JSON-RPC TCP 9090
     (tunnel SSH) ; repli si 9090 fermé : édition de $R_GUI Kodi ARRÊTÉ
  5. JSON-RPC HTTP : cache 512 Mo, readfactor adaptatif, SMB min SMB3, bibliothèque (maj au démarrage, illustrations max),
     désactivation de plugin.program.autocompletion
  6. systemctl restart kodi ; contrôle : Ping authentifié, profil, sources, lecture SMB movies/ et tv/
EOF
  if [[ $EN_LIGNE == 1 ]]; then
    etape "JSON-RPC (lecture)"
    if py kodi ping-http --http "$HTTP"; then
      info "serveur web déjà actif avec KODI_WEB_* ; réglages prévus :"
      py kodi reglages --http "$HTTP" --profil "$PNOM" --simuler | sed 's/^/  /' || true
    else
      info "serveur web inactif ou autres identifiants (normal avant le kit)"
      ouvrir_tunnel
      if [[ -n $TCP ]] && py kodi ping-tcp --tcp "$TCP"; then info "JSON-RPC TCP 9090 via tunnel SSH : OK (voie d'amorçage retenue)"
      else info "JSON-RPC TCP 9090 indisponible : repli prévu (édition de guisettings Kodi arrêté)"; fi
    fi
  fi
  etape "Simulation terminée : aucune écriture sur la box"
  exit 0
fi

# ------------------------------------------------------------------ mode --appliquer
LOC=$SAUV/kodi-$TS; mkdir -p "$LOC"; chmod 700 "$LOC"
exec > >(tee -a "$LOC/journal.txt") 2>&1
etape "Arrêt de Kodi"
kodi_arreter

etape "Sauvegarde"
BOX_SAUV=$ST/backup-claude-$TS
LISTE="advancedsettings.xml profiles.xml guisettings.xml sources.xml passwords.xml mediasources.xml $R_GUI $R_SRC $R_PWD$PLS"
rssh "set -e; mkdir -p '$BOX_SAUV'; chmod 700 '$BOX_SAUV'; cd '$UD'; : > '$BOX_SAUV/liste.txt'; : > '$BOX_SAUV/absents.txt'
for f in $LISTE; do grep -qxF \"\$f\" '$BOX_SAUV/liste.txt' '$BOX_SAUV/absents.txt' && continue
  if [ -e \"\$f\" ]; then echo \"\$f\" >> '$BOX_SAUV/liste.txt'; else echo \"\$f\" >> '$BOX_SAUV/absents.txt'; fi; done
for f in Database/*.db '$R_DBD'/*.db; do [ -e \"\$f\" ] && ! grep -qxF \"\$f\" '$BOX_SAUV/liste.txt' && echo \"\$f\" >> '$BOX_SAUV/liste.txt'; done
tar -cf '$BOX_SAUV/userdata.tar' -T '$BOX_SAUV/liste.txt' 2>/dev/null || tar -cf '$BOX_SAUV/userdata.tar' \$(cat '$BOX_SAUV/liste.txt')
sha256sum '$BOX_SAUV/userdata.tar' > '$BOX_SAUV/userdata.tar.sha256'"
info "box : $BOX_SAUV ($(rssh "cat '$BOX_SAUV/liste.txt'" | wc -l) fichiers, absents avant : $(rssh "cat '$BOX_SAUV/absents.txt'" | tr '\n' ' '))"
for f in userdata.tar userdata.tar.sha256 liste.txt absents.txt; do rssh "cat '$BOX_SAUV/$f'" > "$LOC/$f"; done
printf '%s|%s|%s|%s\n' "$PDIR" "$PNOM" "$PDB" "$PSRC" > "$LOC/profil.txt"
[[ $(sha256sum "$LOC/userdata.tar" | cut -d' ' -f1) == "$(cut -d' ' -f1 "$LOC/userdata.tar.sha256")" ]] \
  || die "copie station de la sauvegarde altérée : arrêt avant toute modification"
info "station : $LOC (empreinte vérifiée)"
tar -xf "$LOC/userdata.tar" -C "$AV"
MV=$(ls "$AV/$R_DBD" 2>/dev/null | grep -E '^MyVideos[0-9]+\.db$' | sort -V | tail -1 || true)
lire_scraper "$SCR_F"; lire_scraper "$SCR_S"

generer --appliquer

etape "Écriture des fichiers (Kodi arrêté)"
pousser "$NV/advancedsettings.xml" "$UD/advancedsettings.xml" 644
pousser "$NV/sources.xml" "$UD/$R_SRC" 644
pousser "$NV/passwords.xml" "$UD/$R_PWD" 600
[[ -f $NV/mediasources.xml ]] && pousser "$NV/mediasources.xml" "$UD/mediasources.xml" 644
rssh "mkdir -p '$UD/$R_PL'"
for f in "$KIT"/playlists/*.xsp; do pousser "$f" "$UD/$R_PL/kit-$(basename "$f")" 644; done
if [[ $DB_OK == 1 ]]; then
  if rssh "ls '$UD/$R_DBD/$MV'-journal '$UD/$R_DBD/$MV'-wal >/dev/null 2>&1"; then
    info "journal SQLite présent à côté de $MV : base NON remplacée (procédure manuelle)"
  else pousser "$NV/$MV" "$UD/$R_DBD/$MV" 644; fi
fi

etape "Démarrage de Kodi et serveur web"
kodi_demarrer
ouvrir_tunnel
WEB_OK=0
if attendre; then
  if py kodi ping-http --http "$HTTP"; then WEB_OK=1; info "serveur web déjà actif avec KODI_WEB_*"
  elif [[ -n $TCP ]] && py kodi ping-tcp --tcp "$TCP"; then
    py kodi web --http "$HTTP" --tcp "$TCP" --profil "$PNOM" && WEB_OK=1
  fi
fi
if [[ $WEB_OK == 0 ]]; then
  info "JSON-RPC TCP indisponible : repli, édition de $R_GUI avec Kodi ARRÊTÉ"
  kodi_arreter
  rssh "cat '$UD/$R_GUI' 2>/dev/null || true" > "$TMP/gui.xml"
  py gui-web "$TMP/gui.xml" "$TMP/gui-nouveau.xml"
  pousser "$TMP/gui-nouveau.xml" "$UD/$R_GUI" 600
  kodi_demarrer
  py kodi attendre --http "$HTTP" || die "serveur web toujours injoignable"
fi

etape "Réglages par JSON-RPC (HTTP authentifié)"
py kodi reglages --http "$HTTP" --profil "$PNOM"

etape "Redémarrage de Kodi"
rssh "systemctl restart kodi"
py kodi attendre --http "$HTTP"

etape "Contrôle"
py kodi controle --http "$HTTP" --profil "$PNOM"

etape "Terminé"
info "sauvegarde box : $BOX_SAUV ; copie station : $LOC ; journal : $LOC/journal.txt"
info "retour arrière : $0 --retour $TS"
info "suite : $PILE/scripts/kodi-activer-connexions.sh --simuler puis --appliquer"
