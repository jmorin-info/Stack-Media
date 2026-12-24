#!/usr/bin/env bash
# diagnostic.sh : rassemble dans UN fichier texte tout ce qu'il faut pour être aidé à distance, SANS AUCUN SECRET.
#
#   sudo ./diagnostic.sh            écrit le fichier et dit comment l'envoyer (rien n'est envoyé automatiquement)
#   sudo ./diagnostic.sh --simuler  dit ce qui serait rassemblé, n'écrit rien
#
# Contenu : versions (système, kit, Docker), matériel (modèle, alimentation, température, disque de démarrage), réseau
# (adresses de la maison, DNS, heure), état des conteneurs et de leur mémoire, unités en échec, dernières erreurs des journaux,
# dernier auto-contrôle, réglages de maison.env (sans secrets-maison.env : seulement « rempli » / « vide » pour chaque clé).
# Masquage : toutes les valeurs des fichiers de secrets (secrets-maison.env, /srv/media-stack/secrets/*) et les formes connues
# (clé=, token, Bearer, mot de passe dans une adresse...) sont remplacées par «masqué» ; puis le fichier final est relu, et
# s'il contenait encore une seule valeur secrète il serait détruit (rien n'est alors écrit). Test : tests/test-diagnostic.sh.
set -uo pipefail
export LC_ALL=C.UTF-8
KIT=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
PILE=${MEDIA_KIT_PILE:-/srv/media-stack}
ETAT=${MEDIA_KIT_ETAT:-/var/lib/media-kit}
MODE=${1:-}
case "$MODE" in ""|--appliquer) MODE=--appliquer;; --simuler) ;; *) echo "usage : sudo $0 [--simuler]" >&2; exit 2;; esac
if [[ $(id -u) != 0 && -z ${MEDIA_KIT_ESSAI:-} ]]; then echo "À lancer avec sudo : sudo $0" >&2; exit 2; fi

if [[ $MODE == --simuler ]]; then
  echo "diagnostic.sh rassemblerait : versions, matériel, réseau, heure, conteneurs, mémoire, unités en échec, journaux récents,"
  echo "dernier auto-contrôle et réglages de maison.env, dans un fichier texte (600), toutes valeurs secrètes masquées. Rien n'est écrit."
  exit 0
fi

DATE=$(date +%Y%m%d-%H%M%S)
TMP=$(mktemp -d); chmod 700 "$TMP"; trap 'rm -rf "$TMP"' EXIT
BRUT=$TMP/brut.txt
DEST_DIR=${MEDIA_KIT_DIAG_DEST:-}
if [[ -z $DEST_DIR ]]; then
  if [[ -n ${SUDO_USER:-} && $SUDO_USER != root ]]; then DEST_DIR=$(getent passwd "$SUDO_USER" | cut -d: -f6); else DEST_DIR=$ETAT; fi
fi
FINAL=$DEST_DIR/diagnostic-$(hostname -s 2>/dev/null || echo serveur)-$DATE.txt

section() { printf '\n========== %s ==========\n' "$*"; }
cmd() {   # cmd TITRE COMMANDE... : sortie (et erreurs) d'une commande, limitée à 25 s
  printf '\n--- %s\n' "$1"; shift
  timeout 25 "$@" 2>&1 | head -n 400 || true
}
dc() { (cd "$PILE" && timeout 60 docker compose -p media "$@"); }

{
  echo "DIAGNOSTIC DE LA PILE MÉDIA — $(date '+%d/%m/%Y %H:%M:%S %Z')"
  echo "Fichier produit par installation/serveur/diagnostic.sh. Les valeurs secrètes sont remplacées par «masqué»."

  section "Versions"
  cmd "système" sh -c '. /etc/os-release; echo "$PRETTY_NAME"; uname -srm'
  cmd "modèle" sh -c 'tr -d "\0" < /proc/device-tree/model 2>/dev/null || echo "(pas un Raspberry Pi)"; echo; grep -m1 -i "model name" /proc/cpuinfo || true; nproc'
  cmd "kit" sh -c "echo 'dossier : $KIT'; git -C '$KIT' log -1 --format='commit %h du %ad' --date=short 2>/dev/null || true; echo -n 'pile posée depuis : '; cut -c1-16 '$ETAT/source-version.txt' 2>/dev/null || echo '(pas encore)'; sha256sum '$KIT'/installer.sh '$KIT'/kit.py 2>/dev/null | cut -c1-16"
  cmd "Docker" sh -c 'docker version --format "moteur {{.Server.Version}} / client {{.Client.Version}}" 2>&1; docker compose version 2>&1; docker info --format "pilote de stockage {{.Driver}}, cgroup {{.CgroupDriver}} v{{.CgroupVersion}}, avertissements : {{len .Warnings}}" 2>&1; docker info 2>&1 | grep -i warning || true'

  section "Matériel et alimentation"
  cmd "alimentation et température (Raspberry Pi)" sh -c 'command -v vcgencmd >/dev/null && { vcgencmd get_throttled; vcgencmd measure_temp; vcgencmd measure_volts core; vcgencmd bootloader_version | head -2; } || echo "vcgencmd absent"'
  cmd "sous-tension relevée par le noyau" sh -c 'journalctl -k -b --no-pager 2>/dev/null | grep -i -E "under-?voltage|voltage normalised" | tail -5; dmesg 2>/dev/null | grep -i -E "under-?voltage" | tail -3; true'
  cmd "mémoire" free -m
  cmd "échange (zram)" sh -c 'swapon --show 2>&1; cat /sys/fs/cgroup/cgroup.controllers 2>/dev/null | sed "s/^/contrôleurs cgroup : /"; grep -o "cgroup_[a-z_]*=[a-z0-9]*" /proc/cmdline || true'
  cmd "disques" sh -c 'df -h / /srv /var/lib/docker 2>/dev/null | uniq; echo; lsblk -o NAME,SIZE,TYPE,TRAN,MODEL,MOUNTPOINTS 2>/dev/null; echo; echo "démarrage sur : $(findmnt -n -o SOURCE /)"'
  cmd "USB (adaptateur du SSD)" sh -c 'lsusb 2>/dev/null; dmesg 2>/dev/null | grep -i -E "uas|usb-storage|I/O error|reset (high|super)speed" | tail -15; true'

  section "Réseau et heure"
  cmd "adresses" sh -c 'ip -4 -brief addr; echo; ip -4 route'
  cmd "heure" sh -c 'date; timedatectl 2>&1 | grep -E "synchronized|NTP|Time zone"'
  cmd "DNS et accès Internet" sh -c 'for h in github.com download.docker.com registry-1.docker.io ghcr.io api.alldebrid.com; do printf "%-24s " "$h"; getent hosts "$h" | head -1 | awk "{print \$1}" | grep . || echo "INTROUVABLE (DNS)"; done; curl -sS -o /dev/null -w "HTTPS github.com : %{http_code}\n" --max-time 15 https://github.com 2>&1'
  cmd "ports à l'écoute" sh -c 'ss -ltnp 2>/dev/null | awk "NR==1 || /:(445|2586|3010|6767|7878|8282|8480|8481|8484|8989|9696) /"'
  cmd "réglage de l'adresse du serveur" sh -c "grep -E '^(SERVEUR_IP|RESEAU_LOCAL|BOX_IP|BOX_IP_SECOURS|PROFIL_MATERIEL|MINUTERIES|SAMBA_PORT|DISQUE_LOCAL|SOURCE_REF)=' '$KIT/maison.env' 2>/dev/null || echo 'maison.env absent'"

  section "Réglages de la maison (secrets-maison.env : seulement rempli / vide)"
  cmd "maison.env (sans commentaires)" sh -c "grep -E '^[A-Z][A-Z0-9_]*=' '$KIT/maison.env' 2>/dev/null"
  cmd "secrets-maison.env" sh -c "[ -f '$KIT/secrets-maison.env' ] && grep -E '^[A-Z][A-Z0-9_]*=' '$KIT/secrets-maison.env' | sed -E 's/^([A-Z0-9_]+)=(.+)$/\1=(rempli)/; s/^([A-Z0-9_]+)=$/\1=(vide)/' || echo 'absent'"

  section "Conteneurs"
  cmd "état" sh -c "cd '$PILE' 2>/dev/null && docker compose -p media ps -a --format '{{.Name}}\t{{.State}}\t{{.Status}}' 2>&1 || docker ps -a 2>&1"
  cmd "mémoire par conteneur" docker stats --no-stream --format '{{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}'
  cmd "images" sh -c "docker images --format '{{.Repository}}:{{.Tag}}\t{{.Size}}' 2>&1; cat '$ETAT/images-sources.json' 2>/dev/null; tail -20 '$ETAT/tirages-docker-hub.log' 2>/dev/null"
  for c in $(docker ps -a --filter label=com.docker.compose.project=media --format '{{.Names}}' 2>/dev/null); do
    st=$(docker inspect -f '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}} redémarrages={{.RestartCount}} code={{.State.ExitCode}} oom={{.State.OOMKilled}}' "$c" 2>/dev/null)
    printf '\n--- %s : %s\n' "$c" "$st"
    # dernières lignes d'erreur (ou les 15 dernières si le conteneur va mal)
    if [[ $st == running\ healthy* || $st == "running  "* ]] && [[ $st == *redémarrages=0* ]]; then
      timeout 20 docker logs --tail 400 "$c" 2>&1 | grep -i -E 'error|erreur|fatal|exception|panic|\[err' | tail -8
    else
      timeout 20 docker logs --tail 40 "$c" 2>&1 | tail -40
    fi
  done

  section "Services systemd"
  cmd "unités media-* en échec" systemctl list-units --failed --plain --no-legend 'media-*'
  cmd "minuteries media-*" systemctl list-timers --all --no-pager 'media-*'
  cmd "media-stack (40 dernières lignes)" journalctl -u media-stack --no-pager -n 40
  for u in $(systemctl list-units --failed --plain --no-legend 'media-*' 2>/dev/null | awk '{print $1}'); do
    cmd "$u (20 dernières lignes)" journalctl -u "$u" --no-pager -n 20
  done
  cmd "erreurs du système (1 h)" sh -c 'journalctl -p err --since "-1h" --no-pager 2>/dev/null | tail -30'

  section "Kit : dernier auto-contrôle et dernier journal"
  cmd "dernier auto-contrôle" sh -c "cat /var/lib/media-kit-controle/dernier.json 2>/dev/null || echo 'aucun'"
  J=$(ls -1t "$ETAT"/journal/*.log 2>/dev/null | grep -v -- '-identifiants' | head -1)
  [[ -n $J ]] && cmd "journal $(basename "$J") (150 dernières lignes)" tail -n 150 "$J"
  cmd "journaux du kit" sh -c "ls -1t '$ETAT'/journal/ 2>/dev/null | head -10"
} > "$BRUT" 2>&1

# ------------------------------------------------------------------ masquage (les valeurs secrètes ne passent jamais en argument)
python3 -I - "$BRUT" "$TMP/final.txt" "$KIT/secrets-maison.env" "$PILE/secrets" "$ETAT/kit/secrets-maison.env" <<'PY'
import os, re, sys
brut, final, *sources = sys.argv[1:]
valeurs = set()
def lire(f):
    try:
        t = open(f, encoding="utf-8", errors="replace").read()
    except OSError:
        return
    if f.endswith((".crt", ".srl")):
        return
    if "-----BEGIN" in t:   # clé privée entière : chaque ligne du corps
        valeurs.update(l.strip() for l in t.splitlines() if len(l.strip()) >= 16 and not l.startswith("-----"))
        return
    for l in t.splitlines():
        l = l.strip()
        if not l or l.startswith("#"):
            continue
        if "=" in l and re.match(r"^[A-Za-z_][A-Za-z0-9_.]*=", l):
            v = l.split("=", 1)[1].strip().strip('"').strip("'")
        else:
            v = l   # fichier d'une seule valeur (samba_kodi_password, sauvegarde-config.cle)
        if len(v) >= 6:
            valeurs.add(v)
for s in sources:
    if os.path.isdir(s):
        for r, _, fs in os.walk(s):
            for f in fs:
                lire(os.path.join(r, f))
    else:
        lire(s)
# des réglages ordinaires (pas des secrets) qui se trouvent aussi dans les fichiers de secrets
for banal in ("admin", "kodi", "media", "telephone", "webhook", "http://ntfy:8080", "AllDebrid", "alldebrid", "true", "false"):
    valeurs.discard(banal)
valeurs = {v for v in valeurs if not re.fullmatch(r"https?://[0-9.]+:\d+|[0-9.]+|\d+", v)}
t = open(brut, encoding="utf-8", errors="replace").read()
for v in sorted(valeurs, key=len, reverse=True):
    t = t.replace(v, "«masqué»")
motifs = [
    (r"(?i)((?:api[_-]?key|apikey|token|jeton|password|passwd|mot_de_passe|secret|auth)[\"']?\s*[:=]\s*[\"']?)[^\s\"'&,;}]{6,}", r"\1«masqué»"),
    (r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}", r"\1«masqué»"),
    (r"(?i)([?&](?:apikey|api_key|token|key|pass(?:word)?)=)[^&\s\"']+", r"\1«masqué»"),
    (r"(://[^/\s:@]+:)[^@\s/]+@", r"\1«masqué»@"),
    (r"\btk_[A-Za-z0-9]{10,}", "«masqué»"),
    (r"(?i)\b[0-9a-f]{32,}\b", "«masqué»"),
]
for m, r in motifs:
    t = re.sub(m, r, t)
# contrôle final : aucune valeur secrète ne doit rester
restes = [v for v in valeurs if v in t]
if restes:
    sys.stderr.write("ARRÊT : %d valeur(s) secrète(s) encore présente(s) après masquage ; aucun fichier n'est écrit.\n" % len(restes))
    sys.exit(3)
fd = os.open(final, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as f:
    f.write(t)
print(len(valeurs))
PY
rc=$?
if (( rc != 0 )); then echo "Le diagnostic n'a pas pu être produit sans risque (code $rc). Rien n'a été écrit." >&2; exit 1; fi
install -d -m 755 "$DEST_DIR" 2>/dev/null || true
install -m 600 "$TMP/final.txt" "$FINAL"
[[ -n ${SUDO_USER:-} && $SUDO_USER != root && $DEST_DIR != "$ETAT" ]] && chown "$SUDO_USER:" "$FINAL" 2>/dev/null
IP=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -1)
cat <<EOF

Diagnostic écrit : $FINAL ($(du -h "$FINAL" | cut -f1)), sans aucun mot de passe ni clé.
Pour l'envoyer, depuis l'ordinateur (PowerShell sous Windows, Terminal sur Mac) :
    scp ${SUDO_USER:-utilisateur}@${IP:-ADRESSE-DU-SERVEUR}:$FINAL .
puis joindre le fichier à un courriel. On peut aussi l'ouvrir avant (c'est du texte) pour voir ce qu'il contient.
EOF
