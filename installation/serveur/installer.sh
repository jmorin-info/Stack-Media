#!/usr/bin/env bash
# installer.sh : installe la pile média (Docker Compose « media » + minuteries systemd) sur une machine NEUVE.
# Cibles : Debian 12/13, Raspberry Pi OS 64 bits (arm64), Ubuntu 22.04/24.04 (y compris sous WSL2 avec systemd).
#
#   sudo ./installer.sh --simuler        contrôles + plan détaillé ; n'écrit rien, n'installe rien
#   sudo ./installer.sh --appliquer      installation complète (15 à 60 min selon la machine et la connexion)
#                                        idempotent et reprenable : après une coupure, relancer la même commande
#   sudo ./installer.sh --verifier       auto-contrôle seul (rejouable à tout moment, ne change rien)
#   sudo ./installer.sh --retour         désinstalle : minuteries, conteneurs, fichiers posés ; configuration et secrets
#                                        ARCHIVÉS (pas effacés) dans /var/lib/media-kit/retour-<date>.tar.gz (600).
#                                        La bibliothèque, Docker, les paquets et les sauvegardes locales (/var/lib/media-sauvegardes)
#                                        ne sont pas touchés (audits-20261227).
#   sudo ./installer.sh --retour --purger   idem, puis efface les sauvegardes locales, l'archive de retour, les sauvegardes d'avant mise à jour, la copie de référence,
#                                           la copie du kit et l'utilisateur media (seuls les journaux restent dans /var/lib/media-kit/journal)
#   sudo ./installer.sh --identifiants   affiche (à l'écran seulement, jamais dans le journal) les identifiants générés
#
# Fichiers lus : maison.env et secrets-maison.env (à côté de ce script ; modèles : *.exemple).
# Journal : /var/lib/media-kit/journal/ (aucun secret n'y est écrit).
set -euo pipefail
umask 022
export LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive

KIT=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
PILE=/srv/media-stack
MEDIA=/srv/media
ETAT=/var/lib/media-kit
SOURCE=$ETAT/source
PROJET=media
MODE=${1:-}; OPTION=${2:-}
case "$MODE" in --simuler|--appliquer|--verifier|--retour|--identifiants) ;; *)
  echo "usage : $0 --simuler | --appliquer | --verifier | --retour [--purger] | --identifiants" >&2; exit 2;; esac
[[ $(id -u) == 0 ]] || { echo "À lancer en root : sudo $0 $MODE" >&2; exit 2; }

# ------------------------------------------------------------------ journal et affichage
T0=$(date +%s)
mkdir -p -m 700 "$ETAT" "$ETAT/journal"
JOURNAL=$ETAT/journal/$(date +%Y%m%d-%H%M%S)-${MODE#--}.log
[[ $MODE == --identifiants ]] || exec > >(tee -a "$JOURNAL") 2>&1
SIM=0; [[ $MODE == --simuler ]] && SIM=1
ETAPE_NUM=0
etape() { ETAPE_NUM=$((ETAPE_NUM+1)); printf '\n[%s +%ss] ==== Étape %02d : %s\n' "$(date +%H:%M:%S)" "$(( $(date +%s) - T0 ))" "$ETAPE_NUM" "$*"; }
info()  { printf '   %s\n' "$*"; }
ok()    { printf '   OK      %s\n' "$*"; }
NB_AFAIRE=0
afaire(){ NB_AFAIRE=$((NB_AFAIRE+1)); printf '   À FAIRE %s\n' "$*"; }
echec() { printf '   ÉCHEC   %s\n' "$*"
          if (( SIM )); then printf "\nL'essai à blanc s'est arrêté à l'étape %02d (rien n'a été modifié). Corriger puis relancer : sudo %s --simuler\n" "$ETAPE_NUM" "$0"
          else printf "\nL'installation s'est arrêtée à l'étape %02d. Corriger puis relancer : sudo %s --appliquer\n(les étapes déjà faites sont reconnues et passées). Journal : %s\n" "$ETAPE_NUM" "$0" "$JOURNAL"; fi
          printf "Besoin d'aide ? sudo %s/diagnostic.sh écrit un fichier sans aucun mot de passe, à envoyer à la personne qui a fourni le kit.\n" "$KIT"
          exit 1; }
# toute erreur non prévue donne un message en français (et non une trace muette)
erreur_inattendue() {
  local rc=$1 ligne=$2 commande=$3
  (( BASH_SUBSHELL == 0 )) || return 0
  trap - ERR
  printf '\n   ÉCHEC   erreur inattendue (code %s) à la ligne %s, commande : %s\n' "$rc" "$ligne" "${commande:0:160}"
  case $commande in
    *apt-get*) printf "   Cause fréquente : le système fait ses mises à jour automatiques juste après le premier démarrage. Attendre 10 minutes.\n";;
    *curl*|*git*) printf "   Cause fréquente : coupure de la connexion Internet. Vérifier le câble et la box, puis relancer.\n";;
  esac
  echec "relancer la même commande (c'est souvent passager) ; si l'erreur revient au même endroit, envoyer le diagnostic"
}
set -E
trap 'erreur_inattendue $? $LINENO "$BASH_COMMAND"' ERR
faire() { if (( SIM )); then printf '   [simulation] %s\n' "$*"; else "$@"; fi; }
attendre() { local max=$1; shift; local i=0; until "$@" >/dev/null 2>&1; do i=$((i+5)); (( i >= max )) && return 1; sleep 5; done; }
dc() { (cd "$PILE" && docker compose -p "$PROJET" "$@"); }

# ------------------------------------------------------------------ réglages
lire_reglages() {
  [[ -f $KIT/maison.env ]] || { echo "maison.env absent : cp $KIT/maison.env.exemple $KIT/maison.env, puis le remplir" >&2; exit 2; }
  # lecture SANS exécution (pas de « source ») : seules les lignes NOM=valeur sont prises
  local f l k v
  for f in "$KIT/maison.env" "$KIT/secrets-maison.env"; do
    [[ -f $f ]] || continue
    while IFS= read -r l || [[ -n $l ]]; do
      l=${l%$'\r'}; [[ $l =~ ^[A-Z][A-Z0-9_]*= ]] || continue
      k=${l%%=*}; v=${l#*=}; v=${v#\"}; v=${v%\"}; v=${v#\'}; v=${v%\'}
      printf -v "R_$k" '%s' "$v"
    done < "$f"
  done
  if [[ -f $KIT/secrets-maison.env ]]; then
    local d; d=$(stat -c %a "$KIT/secrets-maison.env")
    [[ $d == 600 || $d == 400 ]] || { (( SIM )) || chmod 600 "$KIT/secrets-maison.env"; info "secrets-maison.env : droits $d ramenés à 600"; }
  fi
  : "${R_MAISON_NOM:=Maison}" "${R_FUSEAU:=Europe/Paris}" "${R_LANGUE_INTERFACE:=fr}" "${R_TV_LG:=non}" "${R_DISQUE_LOCAL:=non}"
  : "${R_PREFERENCE_LANGUE:=vo}" "${R_QUALITE_MAX:=2160p}" "${R_SOUS_TITRES:=fr,en}" "${R_NTFY_SUJET:=media}" "${R_PROFIL_MATERIEL:=auto}"
  : "${R_MINUTERIES:=essentiel}" "${R_SOURCE_DEPOT:=https://github.com/Dionyware/Stack-Media.git}" "${R_SOURCE_REF:=}"
  : "${R_RESEAU_DOCKER:=172.31.90.0/24}" "${R_SAMBA_PORT:=445}"
  : "${R_SERVEUR_IP:=}" "${R_SERVEUR_NOM:=}" "${R_RESEAU_LOCAL:=}" "${R_PASSERELLE:=}" "${R_BOX_IP:=}" "${R_BOX_IP_SECOURS:=}"
  : "${R_TV_IP:=}" "${R_TV_MAC:=}" "${R_DISQUE_LOCAL_UUID:=}" "${R_SOURCE_ARCHIVE:=}"
  : "${R_DEBRIDEUR_CLE_API:=}" "${R_WEB_UTILISATEUR:=}" "${R_WEB_MOT_DE_PASSE:=}" "${R_TORRENTLEECH_UTILISATEUR:=}"
  : "${R_TORRENTLEECH_MOT_DE_PASSE:=}" "${R_C411_CLE_API:=}" "${R_BOX_MOT_DE_PASSE_ROOT:=}"
  # kit-suite-20261224 : profils du foyer et chaîne home cinéma (facultatifs)
  : "${R_FOYER_ADULTES:=}" "${R_CHAINE_LECTEUR:=}" "${R_CHAINE_TV:=}" "${R_CHAINE_BARRE:=}"
  # (aucune de ces détections ne doit arrêter le script : sans réseau, controle_reseau le dit en clair)
  [[ -z $R_SERVEUR_IP ]] && R_SERVEUR_IP=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -1 || true)
  IFACE=$(ip -4 -o addr show 2>/dev/null | awk -v ip="$R_SERVEUR_IP" '{split($4,a,"/"); if (a[1]==ip) {print $2; exit}}' || true)
  if [[ -z $R_RESEAU_LOCAL && -n $IFACE ]]; then
    R_RESEAU_LOCAL=$(ip -4 -o addr show dev "$IFACE" 2>/dev/null | awk -v ip="$R_SERVEUR_IP" '{split($4,a,"/"); if (a[1]==ip) print $4}' | head -1)
    R_RESEAU_LOCAL=$(python3 -I -c 'import ipaddress,sys; print(ipaddress.ip_interface(sys.argv[1]).network)' "$R_RESEAU_LOCAL" 2>/dev/null || true)
  fi
  [[ -n $R_PASSERELLE ]] || R_PASSERELLE=$(ip -4 route show default 2>/dev/null | awk '{print $3; exit}' || true)
  MEM_MO=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
  PROFIL=$R_PROFIL_MATERIEL; [[ $PROFIL == auto ]] && { (( MEM_MO < 6000 )) && PROFIL=pi4-4go || PROFIL=complet; }
  ARCH=$(dpkg --print-architecture 2>/dev/null || uname -m)
  WSL=0; grep -qi microsoft /proc/sys/kernel/osrelease 2>/dev/null && WSL=1
  NOM_PUBLIC=${R_SERVEUR_NOM:-$R_SERVEUR_IP}
}

controler_reglages() {
  local err=0 v x py='import ipaddress,sys
try: ipaddress.ip_address(sys.argv[1])
except Exception: sys.exit(1)'
  python3 -I -c "$py" "$R_SERVEUR_IP" 2>/dev/null || { echo "   ERREUR : SERVEUR_IP invalide ou introuvable ($R_SERVEUR_IP)"; err=1; }
  if [[ -z $IFACE ]]; then
    local actuelle; actuelle=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -1)
    echo "   ERREUR : l'adresse du serveur a changé : maison.env indique SERVEUR_IP=$R_SERVEUR_IP, mais le serveur a maintenant l'adresse ${actuelle:-inconnue}."
    echo "            Le plus sûr : dans la box Internet, réserver l'adresse $R_SERVEUR_IP pour ce serveur (bail DHCP fixe), puis sudo reboot."
    echo "            Sinon : remplacer la ligne par SERVEUR_IP=${actuelle:-<nouvelle adresse>} dans maison.env, relancer --appliquer, puis relancer aussi le kit de la box."
    err=1
  fi
  [[ -z $IFACE ]] && return 1   # adresse introuvable : les contrôles suivants en découleraient, inutile de les afficher
  python3 -I -c 'import ipaddress,sys; ipaddress.ip_network(sys.argv[1])' "$R_RESEAU_LOCAL" 2>/dev/null || { echo "   ERREUR : RESEAU_LOCAL invalide ($R_RESEAU_LOCAL)"; err=1; }
  [[ $R_RESEAU_DOCKER =~ ^[0-9]+\.[0-9]+\.[0-9]+\.0/24$ ]] || { echo "   ERREUR : RESEAU_DOCKER doit être un /24 (ex. 172.31.90.0/24)"; err=1; }
  python3 -I -c 'import ipaddress,sys; sys.exit(1 if ipaddress.ip_network(sys.argv[1]).overlaps(ipaddress.ip_network(sys.argv[2])) else 0)' "$R_RESEAU_LOCAL" "$R_RESEAU_DOCKER" 2>/dev/null \
    || { echo "   ERREUR : RESEAU_DOCKER ($R_RESEAU_DOCKER) chevauche le réseau de la maison ($R_RESEAU_LOCAL)"; err=1; }
  if ip -4 route 2>/dev/null | grep -v 'br-media' | awk '{print $1}' | grep -q "^${R_RESEAU_DOCKER%.0/24}\."; then
    docker network inspect media-net >/dev/null 2>&1 || { echo "   ERREUR : RESEAU_DOCKER ($R_RESEAU_DOCKER) est déjà routé sur cette machine (WSL ?) : en choisir un autre"; err=1; }
  fi
  for v in BOX_IP BOX_IP_SECOURS TV_IP; do x="R_$v"; [[ -z ${!x} ]] || python3 -I -c "$py" "${!x}" || { echo "   ERREUR : $v invalide"; err=1; }; done
  [[ $R_TV_LG =~ ^(oui|non)$ ]] || { echo "   ERREUR : TV_LG = oui ou non"; err=1; }
  [[ $R_TV_LG == non || ( -n $R_TV_IP && -n $R_TV_MAC ) ]] || { echo "   ERREUR : TV_LG=oui exige TV_IP et TV_MAC"; err=1; }
  [[ $R_DISQUE_LOCAL =~ ^(oui|non)$ ]] || { echo "   ERREUR : DISQUE_LOCAL = oui ou non"; err=1; }
  [[ $R_DISQUE_LOCAL == non || -e /dev/disk/by-uuid/$R_DISQUE_LOCAL_UUID ]] || { echo "   ERREUR : DISQUE_LOCAL=oui : aucun disque d'UUID « $R_DISQUE_LOCAL_UUID » (lsblk -f)"; err=1; }
  [[ $R_PREFERENCE_LANGUE =~ ^(vo|vf)$ ]] || { echo "   ERREUR : PREFERENCE_LANGUE = vo ou vf"; err=1; }
  [[ $R_QUALITE_MAX =~ ^(2160p|1080p)$ ]] || { echo "   ERREUR : QUALITE_MAX = 2160p ou 1080p"; err=1; }
  [[ $R_SOUS_TITRES =~ ^[a-z]{2}(,[a-z]{2})*$ ]] || { echo "   ERREUR : SOUS_TITRES = codes à 2 lettres séparés par des virgules"; err=1; }
  [[ $R_LANGUE_INTERFACE =~ ^(fr|en)$ ]] || { echo "   ERREUR : LANGUE_INTERFACE = fr ou en"; err=1; }
  [[ $R_NTFY_SUJET =~ ^[a-z0-9][a-z0-9-]{1,40}$ ]] || { echo "   ERREUR : NTFY_SUJET : minuscules, chiffres, tirets"; err=1; }
  [[ $PROFIL =~ ^(complet|pi4-4go)$ ]] || { echo "   ERREUR : PROFIL_MATERIEL = auto, complet ou pi4-4go"; err=1; }
  [[ $R_MINUTERIES =~ ^(essentiel|complet)$ ]] || { echo "   ERREUR : MINUTERIES = essentiel ou complet"; err=1; }
  [[ $R_SAMBA_PORT =~ ^[0-9]+$ ]] || { echo "   ERREUR : SAMBA_PORT numérique"; err=1; }
  [[ -e /usr/share/zoneinfo/$R_FUSEAU ]] || { echo "   ERREUR : fuseau inconnu ($R_FUSEAU)"; err=1; }
  [[ $R_MAISON_NOM =~ ^[[:alnum:][:space:]\'-]{1,40}$ ]] || { echo "   ERREUR : MAISON_NOM : lettres, chiffres, espaces (40 au plus)"; err=1; }
  # profils du foyer : prénoms séparés par des virgules (lettres, espaces, tirets, apostrophes ; 20 caractères chacun ; 7 au plus)
  FOYER="$R_FOYER_ADULTES" python3 -I -c '
import os, re, sys
n = [x.strip() for x in os.environ["FOYER"].split(",") if x.strip()]
ok = len(n) <= 7 and all(re.match(r"^[^\W\d_](?:[^\W_]|[ \x27-]){0,19}$", x) for x in n) and len({x.lower() for x in n}) == len(n)
sys.exit(0 if ok else 1)' 2>/dev/null || { echo "   ERREUR : FOYER_ADULTES : prénoms séparés par des virgules (lettres, espaces, tirets ; 20 caractères chacun, 7 au plus, sans doublon)"; err=1; }
  for v in CHAINE_LECTEUR CHAINE_TV CHAINE_BARRE; do x="R_$v"; (( ${#x} > 0 )) && [[ $(printf %s "${!x}" | wc -m) -le 120 ]] || { echo "   ERREUR : $v : 120 caractères au plus"; err=1; }; done
  return $err
}

resume_reglages() {
  info "machine        : $(. /etc/os-release; echo "$PRETTY_NAME") / $ARCH / $(nproc) processeurs / $MEM_MO Mo$( (( WSL )) && echo ' / WSL2')"
  info "serveur        : $R_SERVEUR_IP (interface ${IFACE:-?}, réseau ${R_RESEAU_LOCAL:-?}, passerelle ${R_PASSERELLE:-?}) ; nom : $NOM_PUBLIC"
  info "box            : ${R_BOX_IP:-(pas encore)}${R_BOX_IP_SECOURS:+ / $R_BOX_IP_SECOURS} ; TV LG : $R_TV_LG ; disque local : $R_DISQUE_LOCAL"
  info "profil         : $PROFIL ; minuteries : $R_MINUTERIES ; langue : $R_PREFERENCE_LANGUE ; qualité : $R_QUALITE_MAX ; ntfy : $R_NTFY_SUJET"
  info "foyer          : ${R_FOYER_ADULTES:-Parent (défaut)} + Enfants ; chaîne home cinéma : ${R_CHAINE_LECTEUR:-lecteur ?} / ${R_CHAINE_TV:-téléviseur ?} / ${R_CHAINE_BARRE:-barre ?}"
  info "source         : ${R_SOURCE_ARCHIVE:-$R_SOURCE_DEPOT (${R_SOURCE_REF:-dernière version publiée kit-v…})}"
  info "secrets saisis : débrideur $( [[ -n $R_DEBRIDEUR_CLE_API ]] && echo oui || echo non), indexeurs $( [[ -n $R_TORRENTLEECH_UTILISATEUR$R_C411_CLE_API ]] && echo oui || echo non), box $( [[ -n $R_BOX_MOT_DE_PASSE_ROOT ]] && echo oui || echo non) (valeurs jamais affichées)"
}

ecrire_parametres() {   # paramètres lus par kit.py (aucun secret)
  local MU=985 MG=966; getent passwd media >/dev/null && { MU=$(id -u media); MG=$(id -g media); }
  FOYER="$R_FOYER_ADULTES" CH_L="$R_CHAINE_LECTEUR" CH_T="$R_CHAINE_TV" CH_B="$R_CHAINE_BARRE" python3 -I - "$ETAT/parametres.json" <<PY
import json, os, sys
p = dict(serveur_ip="$R_SERVEUR_IP", nom_public="$NOM_PUBLIC", serveur_nom="$R_SERVEUR_NOM", reseau_local="$R_RESEAU_LOCAL",
         passerelle="$R_PASSERELLE", box_ip="$R_BOX_IP", box_ip_secours="$R_BOX_IP_SECOURS", tv_lg="$R_TV_LG", tv_ip="$R_TV_IP",
         tv_mac="$R_TV_MAC", fuseau="$R_FUSEAU", iface="$IFACE", reseau_docker="$R_RESEAU_DOCKER", media_uid=$MU, media_gid=$MG,
         maison_nom="$R_MAISON_NOM", langue_interface="$R_LANGUE_INTERFACE", preference_langue="$R_PREFERENCE_LANGUE",
         qualite_max="$R_QUALITE_MAX", sous_titres="$R_SOUS_TITRES", ntfy_sujet="$R_NTFY_SUJET", profil="$PROFIL",
         minuteries="$R_MINUTERIES", samba_port=int("$R_SAMBA_PORT"), wsl=$WSL, pile="$PILE", media="$MEDIA", etat="$ETAT",
         disque_local="$R_DISQUE_LOCAL", mem_mo=$MEM_MO, arch="$ARCH", kit="$KIT",
         debrideur=bool("$R_DEBRIDEUR_CLE_API"), indexeurs=bool("$R_TORRENTLEECH_UTILISATEUR$R_C411_CLE_API"),
         # kit-suite-20261224 : textes libres passés par l'environnement (jamais insérés dans ce programme)
         foyer_adultes=os.environ["FOYER"], chaine_lecteur=os.environ["CH_L"], chaine_tv=os.environ["CH_T"], chaine_barre=os.environ["CH_B"])
open(sys.argv[1], "w").write(json.dumps(p, indent=1, ensure_ascii=False))
PY
  chmod 600 "$ETAT/parametres.json"
}

# ------------------------------------------------------------------ contrôles du premier lancement (messages pour un non-spécialiste)
PORTS_PILE="8480 8484 8481 2586 3010 7878 8989 9696 6767"
MODELE=$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || true)
EST_PI=0; [[ $MODELE == Raspberry\ Pi* ]] && EST_PI=1

controle_machine() {
  . /etc/os-release
  case "$ID" in debian|raspbian|ubuntu) ;; *) echec "système non pris en charge : $PRETTY_NAME. Il faut Raspberry Pi OS 64 bits (ou Debian, Ubuntu)";; esac
  if [[ $ARCH != amd64 && $ARCH != arm64 ]]; then
    [[ $ARCH == armhf ]] && echec "c'est Raspberry Pi OS 32 bits qui est installé ; il faut la version 64 bits. Réécrire le SSD avec Raspberry Pi Imager en choisissant « Raspberry Pi OS Lite (64-bit) » (PREPARER-LE-PI.md, étape 1)"
    echec "architecture $ARCH non prise en charge (64 bits obligatoire)"
  fi
  [[ $(ps -p 1 -o comm=) == systemd ]] || echec "systemd n'est pas actif (WSL : [boot] systemd=true dans /etc/wsl.conf puis wsl --shutdown)"
  if (( MEM_MO < 3500 )); then
    (( EST_PI )) && echec "ce Raspberry Pi n'a que $MEM_MO Mo de mémoire : il faut un modèle de 4 Go ou plus (la pile ne tient pas dans 2 Go)"
    echec "mémoire insuffisante : $MEM_MO Mo (4 Go au minimum)"
  fi
  LIBRE=$(df -BG --output=avail / | tail -1 | tr -dc 0-9)
  (( LIBRE >= 20 )) || echec "place libre insuffisante : ${LIBRE} Go sur le disque du système (20 Go au minimum). Un SSD de 120 Go ou plus est conseillé ; si le SSD est plus grand, le système ne l'utilise peut-être pas entier : sudo raspi-config > Advanced Options > Expand Filesystem, puis redémarrer"
  # disque de démarrage : une carte SD s'use en quelques mois sous cette charge (bases de données, images, cache)
  local racine; racine=$(findmnt -n -o SOURCE / 2>/dev/null || true)
  if [[ $racine == /dev/mmcblk* ]]; then
    if [[ ${R_CARTE_SD_ACCEPTEE:-non} == oui ]]; then afaire "le système est sur la carte SD (CARTE_SD_ACCEPTEE=oui) : elle s'usera vite ; passer au SSD dès que possible"
    else echec "le Raspberry Pi a démarré sur la CARTE SD, et non sur le SSD. Éteindre (sudo poweroff), RETIRER la carte SD, vérifier que le SSD est branché sur une prise USB BLEUE, puis rallumer. Si le Pi ne démarre pas sans carte : PREPARER-LE-PI.md, partie « Le Pi ne démarre pas sur le SSD ». (Installer quand même sur la carte, déconseillé : CARTE_SD_ACCEPTEE=oui dans maison.env)"; fi
  fi
  if dmesg 2>/dev/null | grep -q -E 'uas_eh_abort_handler|uas_eh_device_reset'; then
    afaire "l'adaptateur USB du SSD a des ratés (pilote UAS) : risque de blocages. Voir PREPARER-LE-PI.md, partie « Adaptateur USB du SSD » (réglage quirks)"
  fi
  # alimentation du Pi : vcgencmd get_throttled (bit 0 : sous-tension maintenant ; bit 16 : sous-tension depuis le démarrage)
  local th v
  if (( EST_PI )) && command -v vcgencmd >/dev/null && th=$(vcgencmd get_throttled 2>/dev/null) && [[ $th == throttled=0x* ]]; then
    v=$(( ${th#throttled=} ))
    if (( v & 0x1 )); then
      echec "ALIMENTATION INSUFFISANTE en ce moment ($th) : le Pi manque de courant, ce qui peut abîmer le SSD. Utiliser l'alimentation officielle Raspberry Pi 5,1 V 3 A (USB-C), sans rallonge ni multiprise USB ; un SSD qui consomme beaucoup a besoin d'un boîtier alimenté. Puis relancer"
    elif (( v & 0x10000 )); then
      afaire "le Pi a manqué de courant depuis son démarrage ($th) : vérifier que c'est bien l'alimentation officielle 5,1 V 3 A ; sinon blocages et SSD abîmé possibles"
    fi
    (( v & 0x80008 )) && afaire "le Pi a chauffé jusqu'à se ralentir ($th) : le placer à l'air libre ou ajouter un boîtier ventilé"
  fi
  ok "système $PRETTY_NAME, $ARCH, mémoire $MEM_MO Mo, place libre ${LIBRE} Go, démarrage sur ${racine:-?}${MODELE:+ ($MODELE)}"
}

controle_reseau() {
  if [[ -z $(ip -4 route show default 2>/dev/null) ]]; then
    echec "le serveur n'est relié à aucun réseau. Vérifier le câble Ethernet (les voyants de la prise du Pi doivent s'allumer) et que la box Internet est allumée, puis relancer"
  fi
  local h trouve=0
  for h in github.com download.docker.com ghcr.io registry-1.docker.io; do getent hosts "$h" >/dev/null 2>&1 && trouve=$((trouve+1)); done
  if (( trouve == 0 )); then
    if timeout 8 curl -sk -o /dev/null --max-time 6 https://1.1.1.1 || timeout 8 curl -sk -o /dev/null --max-time 6 https://9.9.9.9 \
       || timeout 6 ping -c1 -W3 1.1.1.1 >/dev/null 2>&1; then
      echec "Internet répond, mais les noms des sites ne sont pas trouvés (DNS). Redémarrer la box Internet, puis le serveur (sudo reboot), et relancer"
    fi
    echec "pas d'accès à Internet (ni les noms de sites, ni une adresse directe ne répondent). Vérifier que la box Internet est connectée (un autre appareil va-t-il sur Internet ?), puis relancer"
  fi
  (( trouve == 4 )) || afaire "certains sites ne sont pas trouvés (DNS : $trouve sur 4) ; l'installation continue, un téléchargement pourra échouer"
  # heure : le Pi n'a pas d'horloge ; tant qu'elle n'est pas réglée par Internet, les sites sécurisés sont refusés
  local i sync
  for i in $(seq 1 18); do
    sync=$(timedatectl show -p NTPSynchronized --value 2>/dev/null || echo inconnu)
    [[ $sync != no ]] && break
    (( i == 1 )) && info "réglage de l'heure par Internet en cours (jusqu'à 90 s)…"
    sleep 5
  done
  if (( $(date +%Y) < 2025 )); then
    echec "l'heure du serveur est fausse (il affiche le $(date '+%d/%m/%Y %H:%M')) : les sites sécurisés vont refuser la connexion. Attendre 2 minutes que l'heure se règle seule (elle vient d'Internet), puis relancer. Si elle reste fausse : sudo systemctl restart systemd-timesyncd"
  fi
  local rc=0; timeout 20 curl -sS -o /dev/null https://download.docker.com 2>/dev/null || rc=$?
  case $rc in
    0) ;;
    60|35|51|58) echec "les connexions sécurisées sont refusées (certificat) : l'heure du serveur est sans doute fausse ($(date '+%d/%m/%Y %H:%M')). Attendre 2 minutes puis relancer ; sinon : sudo systemctl restart systemd-timesyncd";;
    6) echec "le site download.docker.com n'est pas trouvé (DNS) : redémarrer la box Internet puis le serveur, et relancer";;
    *) echec "download.docker.com ne répond pas (code $rc) : connexion coupée, ou filtrée (contrôle parental de la box, pare-feu) ; vérifier puis relancer";;
  esac
  ok "réseau : Internet, DNS et heure ($(date '+%d/%m/%Y %H:%M'), synchronisée : ${sync:-?})"
}

controle_ports() {
  # un port de la pile déjà pris par un autre programme empêcherait son conteneur de démarrer
  local p qui pris=()
  local ports=$PORTS_PILE; [[ $R_SAMBA_PORT == 445 ]] && ports+=" 445" || ports+=" $R_SAMBA_PORT"
  for p in $ports; do
    qui=$(ss -ltnpH 2>/dev/null | awk -v p=":$p" '$4 ~ p"$" {print $NF; exit}')
    [[ -z $qui ]] && continue
    [[ $qui == *docker-proxy* || $qui == *rootlesskit* ]] && docker ps --format '{{.Names}}' 2>/dev/null | grep -q '^media-' && continue   # la pile elle-même (nouvelle passe)
    qui=$(sed -n 's/.*(("\([^"]*\)".*/\1/p' <<< "$qui"); pris+=("$p (programme « ${qui:-inconnu} »)")
  done
  if (( ${#pris[@]} )); then
    if [[ ${pris[*]} == *"445 ("* ]]; then
      echec "le port 445 (partage de fichiers pour la box) est déjà utilisé, par Windows ou un autre Samba : voir LISEZMOI.md (réglage SAMBA_PORT). Ports pris : ${pris[*]}"
    fi
    echec "des ports de la pile sont déjà utilisés sur ce serveur : ${pris[*]}. Un autre logiciel du même genre tourne déjà ici : l'arrêter, ou utiliser un Pi qui ne sert qu'à la pile"
  fi
  ok "ports de la pile libres ($ports)"
}

controle_debrideur() {
  local c=$R_DEBRIDEUR_CLE_API
  [[ -z $c ]] && { afaire "clé du débrideur absente (DEBRIDEUR_CLE_API dans secrets-maison.env) : l'installation se fait, mais aucun film ne sera téléchargé tant qu'elle manque"; return 0; }
  if [[ ! $c =~ ^[A-Za-z0-9_-]{10,80}$ ]]; then
    afaire "la clé du débrideur contient des espaces, des guillemets ou des caractères inattendus : la recopier EXACTEMENT depuis alldebrid.com (Mon compte > Clés API), sur une seule ligne, sans espace ni guillemets"
    return 0
  fi
  # vérification auprès d'AllDebrid : la clé passe par l'environnement, jamais en argument ni à l'écran
  local r
  r=$(CLE="$c" timeout 25 python3 -I -c '
import json, os, urllib.request, urllib.error
q = urllib.request.Request("https://api.alldebrid.com/v4/user", headers={"Authorization": "Bearer " + os.environ["CLE"], "User-Agent": "kit-pile-media"})
try:
    d = json.load(urllib.request.urlopen(q, timeout=20))
except urllib.error.HTTPError as e:
    try: d = json.load(e)
    except Exception: print("injoignable HTTP %d" % e.code); raise SystemExit
except Exception as e:
    print("injoignable"); raise SystemExit
if d.get("status") == "success":
    u = d.get("data", {}).get("user", {})
    print("premium" if u.get("isPremium") else "gratuit")
else:
    print((d.get("error") or {}).get("code", "inconnu"))
' 2>/dev/null || echo injoignable)
  case $r in
    premium) ok "clé du débrideur acceptée par AllDebrid (compte premium)";;
    gratuit) afaire "AllDebrid accepte la clé, mais le compte n'est PAS premium : aucun téléchargement tant que l'abonnement n'est pas actif";;
    AUTH_BAD_APIKEY|AUTH_MISSING_APIKEY) afaire "AllDebrid REFUSE la clé (clé inconnue). La recopier depuis alldebrid.com (Mon compte > Clés API) dans secrets-maison.env, puis : sudo $0 --appliquer. L'installation continue en attendant";;
    AUTH_BLOCKED) afaire "AllDebrid bloque la clé car elle est utilisée depuis une nouvelle adresse : un COURRIEL de confirmation a été envoyé au titulaire du compte. Cliquer sur le lien du courriel, puis relancer : sudo $0 --appliquer";;
    AUTH_USER_BANNED) afaire "AllDebrid indique que ce compte est suspendu : voir avec AllDebrid (aucun téléchargement possible)";;
    injoignable*) info "AllDebrid ne répond pas pour l'instant : clé non vérifiée (l'auto-contrôle de la fin le dira)";;
    *) afaire "AllDebrid répond « $r » pour la clé : la vérifier sur alldebrid.com";;
  esac
}

controle_cgroup_memoire() {
  # Les limites de mémoire par conteneur (profil pi4-4go) exigent le contrôleur « memory ». Le noyau de Raspberry Pi OS le
  # désactive par défaut (cgroup_disable=memory) ; « cgroup_enable=memory » dans cmdline.txt le réactive (redémarrage nécessaire).
  grep -qw memory /sys/fs/cgroup/cgroup.controllers 2>/dev/null && { ok "contrôle de la mémoire des conteneurs disponible (cgroup memory)"; return 0; }
  local cl=/boot/firmware/cmdline.txt
  if (( EST_PI )) && [[ -f $cl ]]; then
    if grep -qw 'cgroup_enable=memory' "$cl"; then
      echec "cgroup_enable=memory est déjà dans $cl mais n'est pas encore actif : redémarrer le Pi (sudo reboot), puis relancer la même commande"
    fi
    if (( SIM )); then info "[simulation] ajouter cgroup_enable=memory à $cl (copie : $ETAT/cmdline.txt.avant-kit), puis demander un redémarrage"; return 0; fi
    [[ -f $ETAT/cmdline.txt.avant-kit ]] || cp -p "$cl" "$ETAT/cmdline.txt.avant-kit"
    sed -i '1 s/[[:space:]]*$/ cgroup_enable=memory/' "$cl"
    echo cmdline-cgroup >> "$ETAT/installe-par-le-kit.txt"
    printf '\n   REDÉMARRAGE NÉCESSAIRE (une seule fois) : le kit a activé le contrôle de la mémoire des conteneurs dans %s.\n' "$cl"
    printf '   Taper : sudo reboot   puis, une fois reconnecté (ssh), relancer exactement la même commande :\n      cd %s && sudo ./installer.sh --appliquer\n' "$KIT"
    exit 3
  fi
  afaire "le contrôleur de mémoire des conteneurs (cgroup memory) est absent : les limites mémoire du profil $PROFIL ne s'appliqueront pas"
}

# ------------------------------------------------------------------ étapes
e_paquets() {
  local manquants=() p
  for p in ca-certificates curl git jq sqlite3 zstd gnupg rsync openssl python3 fuse3 iproute2 procps; do
    dpkg -s "$p" >/dev/null 2>&1 || manquants+=("$p"); done
  if (( ${#manquants[@]} == 0 )); then ok "paquets de base déjà présents"; return; fi
  info "à installer : ${manquants[*]}"
  faire apt-get -o DPkg::Lock::Timeout=900 update -qq
  faire apt-get -o DPkg::Lock::Timeout=900 install -y -qq --no-install-recommends "${manquants[@]}"
  (( SIM )) || ok "paquets installés"
}

e_docker() {
  if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then
    ok "Docker présent : $(docker --version | cut -d, -f1), compose $(docker compose version --short)"
  else
    . /etc/os-release
    local distro=$ID; [[ $distro == raspbian ]] && distro=debian
    info "installation de Docker Engine depuis le dépôt officiel Docker ($distro $VERSION_CODENAME, $ARCH)"
    faire install -m 0755 -d /etc/apt/keyrings
    faire curl -fsSL "https://download.docker.com/linux/$distro/gpg" -o /etc/apt/keyrings/docker.asc
    faire chmod a+r /etc/apt/keyrings/docker.asc
    if (( SIM )); then info "[simulation] écrire /etc/apt/sources.list.d/docker.list"
    else printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/%s %s stable\n' "$ARCH" "$distro" "$VERSION_CODENAME" > /etc/apt/sources.list.d/docker.list; fi
    faire apt-get -o DPkg::Lock::Timeout=900 update -qq
    faire apt-get -o DPkg::Lock::Timeout=900 install -y -qq docker-ce docker-ce-cli containerd.io docker-compose-plugin
    (( SIM )) || echo docker-ce >> "$ETAT/installe-par-le-kit.txt"
  fi
  (( SIM )) && return
  systemctl enable --now docker >/dev/null 2>&1 || true
  attendre 60 docker info || echec "le démon Docker ne répond pas (systemctl status docker)"
  local v; v=$(docker compose version --short | sed 's/^v//')
  python3 -I -c 'import sys; a=[int(x) for x in sys.argv[1].split(".")[:2]]; sys.exit(0 if a>=[2,24] else 1)' "$v" \
    || echec "docker compose $v trop ancien (2.24 au moins)"
  ok "Docker opérationnel (compose $v, pilote cgroup $(docker info -f '{{.CgroupDriver}}'))"
}

e_utilisateur() {
  # 985:966 = numéros de l'installation d'origine (image locale, scripts, sauvegardes) ; sinon numéros libres + substitution à la pose
  if getent passwd media >/dev/null; then ok "utilisateur media déjà présent ($(id media))"; return; fi
  local u=985 g=966
  if getent group $g >/dev/null; then g=999; while getent group $g >/dev/null; do g=$((g-1)); done; fi
  if getent passwd $u >/dev/null; then u=999; while getent passwd $u >/dev/null; do u=$((u-1)); done; fi
  faire groupadd -r -g "$g" media
  faire useradd -r -u "$u" -g "$g" -M -d /nonexistent -s /usr/sbin/nologin media
  (( SIM )) || { echo utilisateur-media >> "$ETAT/installe-par-le-kit.txt"; ok "utilisateur media créé ($(id media))"; }
}

e_stockage() {
  local MU=985 MG=966; getent passwd media >/dev/null && { MU=$(id -u media); MG=$(id -g media); }
  faire install -d -m 755 "$MEDIA" "$MEDIA/bibliotheque-locale" "$MEDIA/library"
  # /srv/media/library doit être un POINT DE MONTAGE (liaisons « rslave » des conteneurs ; media-attendre-prerequis.sh le vérifie) :
  # le disque local (DISQUE_LOCAL=oui) ou, sinon, un dossier du disque système lié par « bind ».
  local unite=/etc/systemd/system/srv-media-library.mount quoi="$MEDIA/bibliotheque-locale" type=none opts=bind
  [[ $R_DISQUE_LOCAL == oui ]] && { quoi=/dev/disk/by-uuid/$R_DISQUE_LOCAL_UUID; type=auto; opts=defaults,nofail,noatime; }
  local voulu; voulu=$(printf '[Unit]\nDescription=Bibliotheque de la pile media (installation/serveur/installer.sh)\nBefore=media-stack.service\n\n[Mount]\nWhat=%s\nWhere=%s/library\nType=%s\nOptions=%s\n\n[Install]\nWantedBy=multi-user.target' "$quoi" "$MEDIA" "$type" "$opts")
  if [[ -f $unite && $(cat "$unite") == "$voulu" ]]; then ok "montage de la bibliothèque déjà posé"
  elif (( SIM )); then info "[simulation] écrire $unite ($quoi -> $MEDIA/library)"
  else printf '%s\n' "$voulu" > "$unite"; grep -qx "$unite" "$ETAT/unites.txt" 2>/dev/null || echo "$unite" >> "$ETAT/unites.txt"; systemctl daemon-reload; fi
  if (( ! SIM )); then
    systemctl enable --now srv-media-library.mount >/dev/null 2>&1 || true
    mountpoint -q "$MEDIA/library" || echec "$MEDIA/library n'est pas monté (systemctl status srv-media-library.mount)"
    ok "bibliothèque montée sur $MEDIA/library ($( [[ $R_DISQUE_LOCAL == oui ]] && echo 'disque local' || echo 'disque système'), $(df -h --output=avail "$MEDIA/library" | tail -1 | tr -d ' ') libres)"
  fi
  local d
  (( SIM )) && info "[simulation] créer les dossiers de $MEDIA (films, séries, liens du débrideur, cache), propriétaire media"
  (( SIM )) || for d in library/movies library/tv library/.decypharr-symlinks library/.decypharr-symlinks/radarr library/.decypharr-symlinks/sonarr \
           library/trailers-trident debrid debrid/alldebrid mobile mobile/hls trident "trident/Films" "trident/Séries"; do
    faire install -d -o "$MU" -g "$MG" -m 755 "$MEDIA/$d"; done
  (( SIM )) || install -d -o "$MU" -g "$MG" -m 750 "$MEDIA/library/.cache-debrid"
  (( SIM )) || install -d -o "$MU" -g "$MG" -m 775 "$MEDIA/library/arrivee-disques"   # source obligatoire du conteneur samba (create_host_path: false)
  # racine de la vitrine des disques : source obligatoire (create_host_path: false) de plusieurs conteneurs. Seulement si elle manque :
  # films/ et series/ sont posés, immuables, par scripts/disques-evenements-installer.sh
  (( SIM )) || [[ -d $MEDIA/vitrine ]] || install -d -m 755 "$MEDIA/vitrine"
  (( SIM )) || ok "arborescence $MEDIA prête (trident/ : dossiers VIDES, aucun disque d'archives dans cette maison)"
  if [[ $PROFIL == pi4-4go ]]; then
    # zram (mémoire compressée) même s'il existe déjà un petit fichier d'échange sur disque (Raspberry Pi OS Bookworm : /var/swap
    # de 512 Mo, dphys-swapfile) : zram passe avant lui (priorité 100) et n'use pas le SSD ; Trixie a déjà son zram (rpi-swap)
    if swapon --noheadings --show=NAME 2>/dev/null | grep -q '^/dev/zram'; then ok "mémoire compressée déjà présente : $(swapon --noheadings --show=NAME,SIZE | tr '\n' ' ')"
    else
      faire apt-get -o DPkg::Lock::Timeout=900 install -y -qq --no-install-recommends zram-tools
      if (( ! SIM )); then printf 'ALGO=zstd\nPERCENT=50\nPRIORITY=100\n' > /etc/default/zramswap; echo zram-tools >> "$ETAT/installe-par-le-kit.txt"
        if systemctl restart zramswap 2>/dev/null && swapon --noheadings --show=NAME 2>/dev/null | grep -q '^/dev/zram'; then
          ok "mémoire compressée zram : $(swapon --noheadings --show=NAME,SIZE | tr '\n' ' ')"
        else   # noyau sans module zram (certaines images « cloud » / WSL) : fichier d'échange de 2 Go sur le disque
          systemctl disable --now zramswap >/dev/null 2>&1 || true; systemctl reset-failed zramswap >/dev/null 2>&1 || true
          if [[ ! -f /swapfile-media ]]; then fallocate -l 2G /swapfile-media && chmod 600 /swapfile-media && mkswap -q /swapfile-media; fi
          swapon /swapfile-media 2>/dev/null || true
          grep -q '^/swapfile-media ' /etc/fstab || echo '/swapfile-media none swap sw,pri=10 0 0' >> /etc/fstab
          echo swapfile >> "$ETAT/installe-par-le-kit.txt"; ok "zram indisponible sur ce noyau : fichier d'échange /swapfile-media (2 Go) à la place"
        fi
      fi
    fi
  fi
}

e_source() {
  # Copie de référence du dépôt (jamais modifiée) dans /var/lib/media-kit/source ; la pile posée en est dérivée.
  if [[ -n $R_SOURCE_ARCHIVE ]]; then
    [[ -f $R_SOURCE_ARCHIVE ]] || echec "archive introuvable : $R_SOURCE_ARCHIVE"
    local emp; emp=$(sha256sum "$R_SOURCE_ARCHIVE" | cut -c1-16)
    if [[ -f $SOURCE/compose.yaml && $(cat "$ETAT/source-version.txt" 2>/dev/null) == "archive-$emp" ]]; then ok "copie de référence déjà extraite (archive-$emp)"; return; fi
    if (( SIM )); then info "[simulation] extraire $R_SOURCE_ARCHIVE dans $SOURCE"; return; fi
    rm -rf "$SOURCE.nouveau"; mkdir -p "$SOURCE.nouveau"
    tar -xzf "$R_SOURCE_ARCHIVE" -C "$SOURCE.nouveau" --no-same-owner
    local c; c=$(find "$SOURCE.nouveau" -maxdepth 3 -name compose.yaml -print -quit); [[ -n $c ]] || echec "l'archive ne contient pas compose.yaml"
    rm -rf "$SOURCE"; mv "$(dirname "$c")" "$SOURCE"; rm -rf "$SOURCE.nouveau"
    (cd "$SOURCE" && find . -type f ! -path './.git/*' | sed 's#^\./##' | sort) > "$ETAT/source-fichiers.txt"
    echo "archive-$emp" > "$ETAT/source-version.txt"
  else
    if [[ -d $SOURCE/.git ]]; then
      ok "copie de référence déjà présente ($(git -C "$SOURCE" rev-parse --short HEAD)) ; nouvelles versions : mettre-a-jour.sh"
    else
      # version à installer (audit H7) : la dernière étiquette publiée kit-v…, signée ; jamais « main » sauf s'il n'existe encore aucune étiquette
      # shellcheck source=etiquettes.sh
      . "$KIT/etiquettes.sh"
      local ref=$R_SOURCE_REF etq="" rc=0
      case "$ref" in ""|derniere) ref="" ;; esac
      if [[ -z $ref ]]; then
        etq=$(etq_derniere "$R_SOURCE_DEPOT") || rc=$?
        (( rc == 0 )) || echec "dépôt injoignable : $R_SOURCE_DEPOT (connexion Internet ?)"
        if [[ -n $etq ]]; then ref=$etq
        else ref=main; afaire "aucune version publiée (étiquette kit-v…) sur le dépôt : installation depuis la branche main, NON VÉRIFIÉE"; fi
      elif [[ $ref == kit-v* ]]; then etq=$ref; fi
      if (( SIM )); then info "[simulation] git clone --depth 1 $R_SOURCE_DEPOT ($ref) -> $SOURCE"; return; fi
      rm -rf "$SOURCE"; git clone -q --depth 1 --branch "$ref" "$R_SOURCE_DEPOT" "$SOURCE" || echec "clonage de $R_SOURCE_DEPOT ($ref)"
      if [[ -n $etq ]]; then
        etq_recuperer "$SOURCE" "$etq" || { rm -rf "$SOURCE"; echec "étiquette $etq : récupération refusée"; }
        if etq_signataires_valides "$KIT/signataires-autorises"; then
          etq_verifier "$SOURCE" "$etq" "$KIT/signataires-autorises" || { rm -rf "$SOURCE"; echec "version $etq refusée : signature non vérifiée (rien n'a été installé)"; }
          ok "version $etq : signature vérifiée"
        else
          afaire "version $etq installée sans vérification de signature : ce kit ne contient encore aucune clé de publication (signataires-autorises)"
        fi
        echo "$etq" > "$ETAT/etiquette.txt"
      fi
    fi
    (( SIM )) && return
    git -C "$SOURCE" ls-files | sort > "$ETAT/source-fichiers.txt"
    git -C "$SOURCE" rev-parse HEAD > "$ETAT/source-version.txt"
  fi
  [[ -f $SOURCE/compose.yaml ]] || echec "la source ne contient pas compose.yaml"
  ok "source : $(wc -l < "$ETAT/source-fichiers.txt") fichiers, version $(cut -c1-16 "$ETAT/source-version.txt")"
}

e_pose() {
  if (( SIM )); then info "[simulation] poser les fichiers de la source dans $PILE avec les substitutions de la maison (adresses, nom, fuseau, interface, chemins de la station d'origine)"; return; fi
  ecrire_parametres
  install -d -m 755 "$PILE"
  python3 -I "$KIT/kit.py" poser "$ETAT/parametres.json" "$SOURCE" "$ETAT/source-fichiers.txt" || echec "pose des fichiers"
  [[ -d $PILE/box/kit && ! -e $PILE/plan/am6b/kit ]] && { install -d -m 755 "$PILE/plan/am6b"; ln -s ../../box/kit "$PILE/plan/am6b/kit"; }
  # fichiers absents du dépôt public mais copiés par scripts/sauvegarder-configs.sh (rsync en échec sinon)
  [[ -e $PILE/GUIDE.md ]] || printf '# Pile média de la maison\n\nDocumentation : docs/ (dépôt public). Installation : %s (installer.sh, LISEZMOI.md).\n' "$KIT" > "$PILE/GUIDE.md"
  [[ -e $PILE/.gitattributes ]] || : > "$PILE/.gitattributes"
  local MU MG a; MU=$(id -u media); MG=$(id -g media)
  install -d -m 755 "$PILE/config" "$PILE/cache" "$PILE/sauvegardes"
  for a in prowlarr radarr sonarr bazarr decypharr recyclarr cleanuparr homepage ombi trailarr ntfy diun byparr demandes/data stream/data trailers/data; do
    install -d -o "$MU" -g "$MG" -m 755 "$PILE/config/$a"; done
  install -d -o "$MU" -g "$MG" -m 755 "$PILE/cache/decypharr" "$PILE/cache/trailers"
  chown -R "$MU:$MG" "$PILE/config/recyclarr" "$PILE/config/homepage" "$PILE/config/demandes/data" "$PILE/config/stream/data" "$PILE/config/trailers/data"
  install -d -m 755 "$PILE/config/samba"
}

gen() { openssl rand -hex "${1:-16}"; }
genmdp() { openssl rand -base64 30 | tr -d '/+=\n' | cut -c1-"${1:-20}"; }
# CLE=valeur dans un fichier de secrets, SANS affichage ; une valeur existante n'est remplacée que si $4 = forcer
poser_cle() { local f=$1 k=$2 v=$3 force=${4:-}; touch "$f"; chmod 600 "$f"
  if grep -q "^$k=" "$f"; then [[ $force == forcer ]] || return 0; local t; t=$(mktemp -p "$(dirname "$f")"); grep -v "^$k=" "$f" > "$t" || true; cat "$t" > "$f"; rm -f "$t"; fi
  printf '%s=%s\n' "$k" "$v" >> "$f"; }
lire_cle() { sed -n "s/^$2=//p" "$1" 2>/dev/null | tail -1; }

e_secrets() {
  local S=$PILE/secrets A=$PILE/secrets/apps.env M=$PILE/secrets/media.env T=$PILE/secrets/jetons-kit.env k
  if (( SIM )); then info "[simulation] générer les clés internes (apps.env, jetons de la page, ntfy, Samba, HTTPS, chiffrement des sauvegardes) : aucune valeur affichée"; return; fi
  install -d -m 700 "$S" "$S/tls"
  for k in RADARR_API_KEY SONARR_API_KEY PROWLARR_API_KEY RECYCLARR_API_KEY DECYPHARR_TOKEN; do poser_cle "$A" "$k" "$(gen 16)"; done
  poser_cle "$A" KODI_WEB_USER kodi; poser_cle "$A" KODI_WEB_PASSWORD "$(genmdp 20)"
  poser_cle "$A" ADMIN_USER admin; poser_cle "$A" ADMIN_PASSWORD "$(genmdp 24)"
  poser_cle "$A" MEDIA_UID "$(id -u media)" forcer; poser_cle "$A" MEDIA_GID "$(id -g media)" forcer
  poser_cle "$A" SAMBA_USER kodi
  if [[ -n $R_WEB_UTILISATEUR ]]; then poser_cle "$A" MEDIA_WEB_USER "$R_WEB_UTILISATEUR" forcer; else poser_cle "$A" MEDIA_WEB_USER admin; fi
  if [[ -n $R_WEB_MOT_DE_PASSE ]]; then poser_cle "$A" MEDIA_WEB_PASSWORD "$R_WEB_MOT_DE_PASSE" forcer; else poser_cle "$A" MEDIA_WEB_PASSWORD "$(genmdp 20)"; fi
  poser_cle "$A" NTFY_URL_LAN "http://$R_SERVEUR_IP:2586" forcer; poser_cle "$A" NTFY_URL_INTERNE "http://ntfy:8080" forcer
  poser_cle "$A" NTFY_TOPIC "$R_NTFY_SUJET" forcer; poser_cle "$A" NTFY_USER media; poser_cle "$A" NTFY_PASSWORD "$(genmdp 24)"
  poser_cle "$A" NTFY_TEL_USER telephone; poser_cle "$A" NTFY_TEL_PASSWORD "$(genmdp 16)"
  poser_cle "$M" ALLDEBRID_API_KEY "$R_DEBRIDEUR_CLE_API" forcer
  poser_cle "$M" TORRENTLEECH_USER "$R_TORRENTLEECH_UTILISATEUR" forcer; poser_cle "$M" TORRENTLEECH_PASSWORD "$R_TORRENTLEECH_MOT_DE_PASSE" forcer
  poser_cle "$M" C411_API_KEY "$R_C411_CLE_API" forcer
  poser_cle "$M" COREELEC_HOST "$R_BOX_IP" forcer; poser_cle "$M" COREELEC_HOST_SECOURS "$R_BOX_IP_SECOURS" forcer
  poser_cle "$M" COREELEC_PASSWORD "$R_BOX_MOT_DE_PASSE_ROOT" forcer
  for k in DEMANDES_SECRET DEMANDES_API_TOKEN DEMANDES_WEBHOOK_PASSWORD TRAILERS_TOKEN TRAILERS_SIGNKEY STREAM_API_TOKEN MOBILE_TOKEN TRAILARR_WEBUI_PASSWORD; do
    poser_cle "$T" "$k" "$(gen 24)"; done
  [[ -s $S/samba_kodi_password ]] || { genmdp 24 > "$S/samba_kodi_password"; chmod 600 "$S/samba_kodi_password"; }
  [[ -s $S/sauvegarde-config.cle ]] || { gen 32 > "$S/sauvegarde-config.cle"; chmod 600 "$S/sauvegarde-config.cle"; }
  # HTTPS de la page (8484) : autorité locale de la maison (10 ans) + certificat du serveur (IP et nom, 2 ans)
  # autorité avec les extensions exigées par Python 3.13, iOS et Android (CA:TRUE, keyUsage) ; refaite si une ancienne en manque
  # (usage étendu du certificat du serveur écrit par son OID 1.3.6.1.5.5.7.3.1 = authentification de serveur TLS)
  if [[ ! -s $S/tls/ca.key ]] || ! openssl x509 -in "$S/tls/ca.crt" -noout -ext keyUsage 2>/dev/null | grep -q 'Certificate Sign'; then
    openssl req -x509 -newkey rsa:3072 -nodes -days 3650 -subj "/CN=Autorite locale ${R_MAISON_NOM//[^A-Za-z0-9 ]/}" \
      -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,cRLSign,keyCertSign" -addext "subjectKeyIdentifier=hash" \
      -keyout "$S/tls/ca.key" -out "$S/tls/ca.crt" 2>/dev/null
    rm -f "$S/tls/demandes.crt"
  fi
  if [[ ! -s $S/tls/demandes.crt ]] || ! openssl x509 -in "$S/tls/demandes.crt" -noout -ext subjectAltName 2>/dev/null | grep -qF "IP Address:$R_SERVEUR_IP"; then
    local san="IP:$R_SERVEUR_IP,IP:127.0.0.1,DNS:localhost"; [[ -n $R_SERVEUR_NOM ]] && san+=",DNS:$R_SERVEUR_NOM"
    openssl req -newkey rsa:2048 -nodes -subj "/CN=$NOM_PUBLIC" -keyout "$S/tls/demandes.key" -out "$S/tls/demandes.csr" 2>/dev/null
    openssl x509 -req -in "$S/tls/demandes.csr" -CA "$S/tls/ca.crt" -CAkey "$S/tls/ca.key" -CAcreateserial -days 730 \
      -extfile <(printf 'subjectAltName=%s\nextendedKeyUsage=1.3.6.1.5.5.7.3.1\nkeyUsage=critical,keyEncipherment,digitalSignature\nbasicConstraints=CA:FALSE\nauthorityKeyIdentifier=keyid\n' "$san") -out "$S/tls/demandes.crt" 2>/dev/null
    rm -f "$S/tls/demandes.csr"
  fi
  chmod 600 "$S"/tls/*.key "$S"/tls/*.srl 2>/dev/null || true; chmod 644 "$S/tls/ca.crt" "$S/tls/demandes.crt"
  chown media:media "$S/tls/demandes.key"   # lu par « demandes » et « porte » (uid media)
  ok "secrets internes prêts : $(find "$S" -type f | wc -l) fichiers (600, sauf 2 certificats publics) ; aucune valeur affichée"
}

e_configuration() {
  if (( SIM )); then info "[simulation] écrire $PILE/.env, compose.maison.yaml (profil $PROFIL), config/samba/config.yml, media.slice (+ limite mémoire)"; return; fi
  ecrire_parametres
  python3 -I "$KIT/kit.py" fichiers "$ETAT/parametres.json" || echec "génération de .env / compose.maison.yaml / Samba"
  if ! cmp -s "$PILE/scripts/media.slice" /etc/systemd/system/media.slice; then
    install -m 644 "$PILE/scripts/media.slice" /etc/systemd/system/media.slice
    grep -qx /etc/systemd/system/media.slice "$ETAT/unites.txt" 2>/dev/null || echo /etc/systemd/system/media.slice >> "$ETAT/unites.txt"
  fi
  install -d -m 755 /etc/systemd/system/media.slice.d
  printf '# installer.sh : plafond adapté à la machine (%s Mo) ; origine : 12G\n[Slice]\nMemoryHigh=%sM\n' "$MEM_MO" "$(( MEM_MO * 85 / 100 ))" > /etc/systemd/system/media.slice.d/10-maison.conf
  systemctl daemon-reload
  dc config -q || echec "docker compose config refuse la configuration"
  # copie des réglages de la maison dans plan/ (compris dans la sauvegarde chiffrée de nuit : utile pour reconstruire)
  install -d -m 700 "$PILE/plan/maison"; install -m 600 "$KIT/maison.env" "$PILE/compose.maison.yaml" "$PILE/plan/maison/"
  ok ".env, compose.maison.yaml, Samba, media.slice ; services actifs ($PROFIL) : $(dc config --services | wc -l) ($(dc config --services | sort | tr '\n' ' '))"
}

e_images() {
  if (( SIM )); then info "[simulation] tirer les images (épinglées par empreinte, variante $ARCH) puis construire l'image locale media-trailers / media-dovi"; return; fi
  # téléchargement par kit.py : registres de secours officiels (même empreinte), limite de Docker Hub lue et annoncée,
  # attente automatique (60 min au plus) si elle est atteinte, reprise : une image déjà présente n'est jamais retéléchargée
  python3 -I "$KIT/kit.py" images "$ETAT/parametres.json" || echec "téléchargement des programmes (message ci-dessus)"
  # les images prises sur un registre de secours sont désignées dans compose.maison.yaml
  python3 -I "$KIT/kit.py" fichiers "$ETAT/parametres.json" >/dev/null || echec "génération de compose.maison.yaml"
  dc config -q || echec "docker compose config refuse la configuration"
  if dc config --images | grep -q '^media-'; then
    if ! docker image inspect media-trailers:actuel >/dev/null 2>&1; then
      info "construction de l'image locale media-trailers (Python, ffmpeg, yt-dlp)"
      ionice -c3 nice -n 10 docker build -q -t media-trailers:actuel "$PILE/config/trailers/build" >/dev/null || echec "construction de media-trailers"
    fi
    docker image inspect media-dovi:1 >/dev/null 2>&1 || docker tag media-trailers:actuel media-dovi:1
    ok "image locale media-trailers:actuel (+ étiquette media-dovi:1)"
  fi
  ok "images présentes : $(docker images -q | sort -u | wc -l), $(docker system df --format '{{.Type}} {{.Size}}' | awk '/^Images/ {print $2}')"
}

e_ntfy() {
  if (( SIM )); then info "[simulation] démarrer ntfy, comptes « media » (écriture) et « telephone » (lecture), jeton d'envoi"; return; fi
  dc up -d --no-deps ntfy >/dev/null 2>&1 || echec "démarrage de ntfy"
  attendre 120 docker exec media-ntfy wget -q --spider http://127.0.0.1:8080/v1/health || echec "ntfy ne répond pas"
  python3 -I "$KIT/kit.py" ntfy "$ETAT/parametres.json" || echec "comptes ntfy"
}

e_derives() {
  if (( SIM )); then info "[simulation] dériver radarr/sonarr/prowlarr/decypharr/recyclarr/homepage/demandes/dispo/stream/trailers/trailarr/mobile/porte/diun.env"; return; fi
  python3 -I "$KIT/kit.py" deriver "$ETAT/parametres.json" || echec "fichiers de secrets dérivés"
  (cd "$PILE" && python3 -I scripts/diun-preparer.py --appliquer >/dev/null) && ok "Diun : liste des images et diun.env" \
    || afaire "Diun : scripts/diun-preparer.py --appliquer a échoué (alerte de nouvelles versions seulement)"
}

e_demarrage() {
  local U=/etc/systemd/system/media-stack.service D=/etc/systemd/system/media-stack.service.d
  if (( SIM )); then info "[simulation] poser media-stack.service (+ 10-maison.conf) puis démarrer la pile (up --wait)"; return; fi
  install -m 644 "$PILE/scripts/media-stack.service" "$U"; grep -qx "$U" "$ETAT/unites.txt" 2>/dev/null || echo "$U" >> "$ETAT/unites.txt"
  install -d -m 755 "$D"
  cat > "$D/10-maison.conf" <<EOF
# Posé par installation/serveur/installer.sh (retour : installer.sh --retour)
[Unit]
RequiresMountsFor=
RequiresMountsFor=$MEDIA/library $PILE
[Service]
Environment=MEDIA_IFACE=$IFACE
# sans « -f » : .env désigne compose.yaml + compose.maison.yaml (COMPOSE_FILE) et les profils actifs (COMPOSE_PROFILES)
ExecStart=
ExecStart=/usr/bin/docker compose -p $PROJET up -d --wait --wait-timeout 1500
ExecStop=
ExecStop=/usr/bin/docker compose -p $PROJET down --timeout 30
TimeoutStartSec=1800
EOF
  systemctl daemon-reload; systemctl enable media-stack.service >/dev/null 2>&1
  local t=$(date +%s)
  # un contrôle de santé peut échouer une fois au tout premier démarrage d'une machine lente (Pi, carte SD) : deux nouveaux essais
  local essai
  for essai in 1 2 3; do
    # déjà en marche (nouvelle passe) : « up -d » ne recrée que les conteneurs dont la configuration a changé ; sinon démarrage par l'unité
    if systemctl is-active --quiet media-stack.service; then dc up -d --wait --wait-timeout 1500 >/dev/null && break
    else
      # relance après un échec : remise à zéro du compteur de démarrages de systemd (sinon « Start request repeated too quickly »)
      systemctl reset-failed media-stack.service 2>/dev/null || true
      systemctl restart media-stack.service && break
    fi
    dc ps -a --format '   {{.Name}}  {{.Status}}' || true
    (( essai < 3 )) || echec "démarrage de la pile (journalctl -u media-stack -n 80)"
    info "démarrage incomplet (essai $essai/3 : un conteneur pas encore « sain ») ; nouvel essai dans 60 s"; sleep 60
  done
  ok "pile démarrée en $(( $(date +%s) - t )) s : $(docker ps --filter label=com.docker.compose.project=$PROJET -q | wc -l) conteneurs en marche"
}

e_applications() {
  if (( SIM )); then info "[simulation] par API : Radarr/Sonarr (compte, dossiers racine, client Decypharr, nommage Kodi, langue), Prowlarr (applications, Byparr, indexeurs fournis), Bazarr (liaisons, langues), Recyclarr (profils), webhooks de la page, notifications ntfy"; return; fi
  python3 -I "$KIT/kit.py" applications "$ETAT/parametres.json" || echec "réglage des applications par API"
}

e_minuteries() {
  if (( SIM )); then info "[simulation] poser les unités du jeu « $R_MINUTERIES » (dossiers .d adaptés) et le contrôle de nuit du kit, puis activer les minuteries"; return; fi
  python3 -I "$KIT/kit.py" minuteries "$ETAT/parametres.json" || echec "pose des minuteries"
}

e_sauvegarde() {
  local d=/var/lib/media-sauvegardes a
  if (( SIM )); then info "[simulation] première sauvegarde chiffrée des configurations (media-sauvegarde.service) puis déchiffrement d'essai"; return; fi
  if [[ -n $(find "$d" -maxdepth 1 -name 'media-config-*.tar.zst.gpg' -mmin -1440 2>/dev/null) ]]; then ok "sauvegarde de moins de 24 h déjà présente"
  else systemctl start media-sauvegarde.service || afaire "première sauvegarde en échec : journalctl -u media-sauvegarde -n 50"; fi
  a=$(ls -1t "$d"/media-config-*.tar.zst.gpg 2>/dev/null | head -1 || true)
  [[ -n $a ]] || { afaire "aucune sauvegarde produite"; return; }
  local g; g=$(mktemp -d); chmod 700 "$g"
  local n; n=$(GNUPGHOME=$g gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$PILE/secrets/sauvegarde-config.cle" -d "$a" 2>/dev/null | zstd -dcq | tar -tf - | grep -c -e 'srv/media-stack/compose.yaml' -e 'srv/media-stack/secrets/apps.env') || true
  if [[ ${n:-0} -ge 2 ]]; then
    ok "sauvegarde $(basename "$a") ($(du -h "$a" | cut -f1)) : déchiffrée et relue (contient compose.yaml et les secrets)"
  else afaire "la sauvegarde $(basename "$a") ne se relit pas"; fi
  rm -rf "$g"
  # essai de restauration complet de cette sauvegarde (le même que celui du dimanche) : bases relues, pièces présentes
  if systemctl cat media-config-restauration.service >/dev/null 2>&1; then
    if systemctl start media-config-restauration.service; then ok "essai de restauration de la sauvegarde réussi (refait chaque dimanche à 05:10)"
    else afaire "essai de restauration de la sauvegarde en échec : journalctl -u media-config-restauration -n 40"; fi
  fi
}

verifier() { ecrire_parametres; python3 -I "$KIT/kit.py" verifier "$ETAT/parametres.json"; }

retour() {
  local A=$ETAT/retour-$(date +%Y%m%d-%H%M%S).tar.gz u
  etape "désinstallation (retour)"
  if [[ -f $ETAT/unites.txt ]]; then
    for u in $(sort -u "$ETAT/unites.txt" | xargs -rn1 basename | grep -vE '\.slice$'); do systemctl disable --now "$u" >/dev/null 2>&1 || true; done
  fi
  if [[ -f $PILE/compose.yaml ]]; then (cd "$PILE" && COMPOSE_PROFILES=complet docker compose -p "$PROJET" down -v --remove-orphans --timeout 30 2>&1 | tail -1) || true; fi
  docker ps -aq --filter label=com.docker.compose.project=$PROJET | xargs -r docker rm -f >/dev/null
  docker network rm media-net >/dev/null 2>&1 || true
  if [[ -d $PILE ]]; then
    tar -czf "$A" --ignore-failed-read -C / "${PILE#/}/secrets" "${PILE#/}/config" "${PILE#/}/.env" "${PILE#/}/compose.maison.yaml" 2>/dev/null || true
    chmod 600 "$A"; ok "configuration et secrets archivés : $A ($(du -h "$A" | cut -f1))"
  fi
  findmnt -n "$MEDIA/debrid/alldebrid" >/dev/null 2>&1 && { fusermount3 -uz "$MEDIA/debrid/alldebrid" 2>/dev/null || umount -l "$MEDIA/debrid/alldebrid" || true; }
  if [[ -f $ETAT/unites.txt ]]; then
    while read -r u; do [[ -n $u && $u == /etc/systemd/system/* ]] && rm -rf "$u" "$u.d"; done < <(sort -u "$ETAT/unites.txt")
    rm -f "$ETAT/unites.txt"
  fi
  rm -rf /etc/systemd/system/media-stack.service.d /etc/systemd/system/media.slice.d
  systemctl daemon-reload; systemctl reset-failed 'media-*' >/dev/null 2>&1 || true
  systemctl stop media.slice >/dev/null 2>&1 || true
  rm -rf --one-file-system "$PILE"
  # audits-20261227 (F9) : les sauvegardes locales (/var/lib/media-sauvegardes : configuration chiffrée, copies de la box) restent au
  # simple --retour (une désinstallation ne doit pas effacer la seule copie) ; seul --retour --purger les efface, et le dit
  rm -rf /var/lib/media-controle /var/lib/media-bilan /var/lib/media-kit-controle /run/media-notifier
  docker images --format '{{.Repository}}:{{.Tag}}' | grep -E '^media-(trailers|dovi):' | xargs -r docker rmi >/dev/null 2>&1 || true
  ok "pile, unités, minuteries retirées ; $MEDIA/library conservé ; Docker, paquets et images du registre conservés (docker image prune -a pour les images)"
  if [[ $OPTION != --purger && -d /var/lib/media-sauvegardes ]]; then
    info "sauvegardes locales CONSERVÉES dans /var/lib/media-sauvegardes ($(du -sh /var/lib/media-sauvegardes 2>/dev/null | cut -f1)) : « $0 --retour --purger » les efface"
  fi
  if [[ $OPTION == --purger ]]; then
    rm -rf /var/lib/media-sauvegardes; ok "sauvegardes locales effacées (/var/lib/media-sauvegardes)"
    rm -f "$A"; rm -rf "$SOURCE" "$ETAT"/{parametres.json,poses.txt,source-fichiers.txt,source-version.txt,retour-*.tar.gz}
    mountpoint -q "$MEDIA/library" && umount "$MEDIA/library" 2>/dev/null || true
    if grep -qx utilisateur-media "$ETAT/installe-par-le-kit.txt" 2>/dev/null; then userdel media 2>/dev/null || true; groupdel media 2>/dev/null || true; ok "utilisateur media supprimé"; fi
    if grep -qx swapfile "$ETAT/installe-par-le-kit.txt" 2>/dev/null; then swapoff /swapfile-media 2>/dev/null || true; rm -f /swapfile-media; sed -i '\#^/swapfile-media #d' /etc/fstab; fi
    rm -rf "$ETAT"/{kit,avant-maj-*.gpg,maj-precedente.txt,migrations-faites,installe-par-le-kit.txt,tirage.err,images-sources.json,tirages-docker-hub.log}
    # cgroup_enable=memory (ajouté pour les Pi) est laissé dans cmdline.txt : sans effet gênant ; copie d'origine gardée à côté des journaux
    [[ -f $ETAT/cmdline.txt.avant-kit ]] && info "réglage de démarrage d'origine du Pi gardé dans $ETAT/cmdline.txt.avant-kit (cgroup_enable=memory reste actif)"
    find "$MEDIA" -depth -type d -empty -delete 2>/dev/null || true
    [[ -d $MEDIA ]] && info "$MEDIA contient des fichiers : conservé" || ok "$MEDIA (vide) supprimé"
    ok "purge faite (journaux conservés dans $ETAT/journal)"
  fi
  local reste=0
  [[ -z $(docker ps -aq --filter label=com.docker.compose.project=$PROJET) ]] || { echo "   RESTE des conteneurs"; reste=1; }
  [[ -e $PILE ]] && { echo "   RESTE $PILE"; reste=1; }
  compgen -G '/etc/systemd/system/media-*' >/dev/null && { echo "   RESTE des unités : $(ls -d /etc/systemd/system/media-* | tr '\n' ' ')"; reste=1; }
  docker network inspect media-net >/dev/null 2>&1 && { echo "   RESTE le réseau media-net"; reste=1; }
  (( reste == 0 )) && ok "rien ne reste de la pile (conteneurs, réseau, unités, $PILE)"
  return $reste
}

# ------------------------------------------------------------------ programme principal
# verrou (mettre-a-jour.sh le prend lui-même et exporte MEDIA_KIT_VERROU_TENU=1 pour ses appels à l'installateur)
if [[ ${MEDIA_KIT_VERROU_TENU:-0} != 1 ]]; then
  exec 8>/run/lock/media-kit.lock; flock -n 8 || { echo "une autre exécution de l'installateur est en cours" >&2; exit 1; }
fi
lire_reglages

case $MODE in
  --identifiants)
    A=$PILE/secrets/apps.env; [[ -f $A ]] || { echo "pas encore installé"; exit 1; }
    echo "Identifiants de la maison (à recopier dans un gestionnaire de mots de passe ; ne jamais les envoyer par message) :"
    echo "  Radarr, Sonarr, Prowlarr, page hors de la maison : $(lire_cle "$A" MEDIA_WEB_USER) / $(lire_cle "$A" MEDIA_WEB_PASSWORD)"
    echo "  ntfy (application du téléphone : serveur http://$R_SERVEUR_IP:2586, sujet $(lire_cle "$A" NTFY_TOPIC)) : $(lire_cle "$A" NTFY_TEL_USER) / $(lire_cle "$A" NTFY_TEL_PASSWORD)"
    echo "  Samba (source de la box) : kodi / $(cat "$PILE/secrets/samba_kodi_password")"
    echo "  Serveur web de Kodi (à régler sur la box) : $(lire_cle "$A" KODI_WEB_USER) / $(lire_cle "$A" KODI_WEB_PASSWORD)"
    echo "  Clé de la page pour les add-ons de la box : DEMANDES_API_TOKEN dans $PILE/secrets/jetons-kit.env"
    echo "  Clé de chiffrement des sauvegardes (à recopier TELLE QUELLE hors du serveur, dans le gestionnaire de mots de passe) : $(head -1 "$PILE/secrets/sauvegarde-config.cle")"
    echo "     une fois recopiée : sudo touch /var/lib/media-bilan/cle-sauvegarde-hors-station.ok (l'auto-contrôle cesse de la réclamer)"
    echo "  Certificat des téléphones (page HTTPS) : sur le téléphone, ouvrir http://$R_SERVEUR_IP:8480/ca-maison.crt et l'installer (LISEZMOI.md, étape 6)"
    exit 0 ;;
  --verifier) etape "auto-contrôle"; resume_reglages; verifier; exit $? ;;
  --retour) retour; exit $? ;;
esac

etape "contrôles préalables"
resume_reglages
controle_machine
controle_reseau
controler_reglages || echec "réglages incorrects dans maison.env (voir ci-dessus : chaque ligne ERREUR dit quoi corriger)"
# adresse détectée recopiée dans maison.env (le kit de la box la lit là) ; seulement si la ligne est vide
if (( ! SIM )) && grep -q '^SERVEUR_IP=$' "$KIT/maison.env"; then
  sed -i "s/^SERVEUR_IP=\$/# (détectée à l'installation ; à figer aussi dans la box Internet : bail DHCP fixe)\nSERVEUR_IP=$R_SERVEUR_IP/" "$KIT/maison.env"
  ok "adresse du serveur détectée ($R_SERVEUR_IP) et notée dans maison.env"
fi
controle_ports
controle_debrideur
[[ -f $KIT/secrets-maison.env ]] || afaire "secrets-maison.env absent : installation sans débrideur ni indexeurs (à compléter plus tard)"
controle_cgroup_memoire

etape "paquets de base";                   e_paquets
etape "Docker Engine et docker compose";   e_docker
etape "utilisateur système media";         e_utilisateur
etape "stockage et arborescence";          e_stockage
etape "copie de référence du dépôt";       e_source
etape "pose de la pile (substitutions)";   e_pose
etape "secrets internes générés";          e_secrets
etape "fichiers de configuration";         e_configuration
etape "images Docker";                     e_images
etape "notifications (ntfy)";              e_ntfy
etape "fichiers de secrets dérivés";       e_derives
etape "démarrage de la pile";              e_demarrage
etape "réglage des applications par API";  e_applications
etape "minuteries ($R_MINUTERIES)";        e_minuteries
etape "première sauvegarde";               e_sauvegarde
if (( SIM )); then
  etape "fin de l'essai à blanc"
  info "rien n'a été modifié. Aucun obstacle bloquant trouvé."
  (( NB_AFAIRE )) && info "$NB_AFAIRE point(s) « À FAIRE » ci-dessus : ils n'empêchent pas l'installation, on peut les régler avant ou après."
  info "Pour installer : sudo $0 --appliquer"
  exit 0
fi
etape "auto-contrôle final"
rc=0; verifier || rc=$?
printf '\nDurée totale : %d min %02d s. Journal : %s\n' "$(( ($(date +%s)-T0)/60 ))" "$(( ($(date +%s)-T0)%60 ))" "$JOURNAL"
# suite : la box (kit voisin installation/box/, qui relit maison.env, secrets-maison.env et les secrets générés ici)
# le kit box tourne de préférence à côté de ce kit (il y relit maison.env et secrets-maison.env ; il trouve box/kit dans le même dépôt),
# sinon depuis la pile posée ($PILE/installation/box : maison.env relu dans plan/maison/)
KB=""; for d in "$KIT/../box" "$PILE/installation/box"; do [[ -x $d/installer-box.sh ]] && { KB=$(cd "$d" && pwd); break; }; done
if (( rc == 0 )) && [[ -n $KB ]]; then
  printf '\nÉtape suivante, la box : réglages dans %s (modèle box.env.exemple), puis\n   sudo %s --simuler\n(voir %s)\n' "$KB/box.env" "$KB/installer-box.sh" "$KB/LISEZMOI.md"
fi
exit $rc
