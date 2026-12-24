#!/usr/bin/env bash
# rotation-cle.sh (revue du 18/12/2026) : rotation d'un secret PARTAGÉ entre plusieurs fichiers de secrets/*.env.
# Pourquoi : la clé AllDebrid est copiée dans 4 .env (+ config/decypharr/config.json), la clé Prowlarr dans 5 .env ;
# changer seulement media.env laisserait media-stream et media-demandes (dispo.py) sur l'ancienne valeur.
#
# Modes :
#   --simuler  <alldebrid|prowlarr>   liste les fichiers/variables qui portent la valeur actuelle et les conteneurs à recréer (n'écrit rien)
#   --appliquer <alldebrid|prowlarr>  demande la NOUVELLE valeur (saisie masquée, deux fois ; jamais en argument),
#                                     copie datée (600) puis remplace partout, recrée les conteneurs concernés
#   --retour <horodatage>             restaure la copie sauvegardes/rotation-cle-<horodatage>/ et recrée les mêmes conteneurs
#
# Aucune valeur n'est jamais affichée (seulement des noms de variables et des longueurs).
# Ne touche ni Kodi ni la box. Recréer « stream » coupe une lecture de secours en cours : choisir un moment sans lecture.
set -euo pipefail
umask 077

RACINE=/srv/media-stack
SECRETS=$RACINE/secrets
SAUV=$RACINE/sauvegardes
PY=/usr/bin/python3

usage() { echo "usage : $0 --simuler|--appliquer <alldebrid|prowlarr> | --retour <horodatage>" >&2; exit 2; }
[[ $# -ge 2 ]] || usage
MODE=$1; ARG=$2

# fichier .env -> services compose qui le chargent (apps.env et media.env : lus par les scripts, aucun conteneur)
services_de() {
  case "$1" in
    decypharr.env) echo decypharr ;; prowlarr.env) echo prowlarr ;; radarr.env) echo radarr ;; sonarr.env) echo sonarr ;;
    trailarr.env) echo trailarr ;; trailers.env) echo trailers ;; recyclarr.env) echo recyclarr ;; homepage.env) echo homepage ;;
    demandes.env|dispo.env) echo demandes ;; stream.env) echo stream ;; diun.env) echo diun ;;
    *) ;;
  esac
}

# groupe -> variable de référence (fichier:VARIABLE) dont la valeur actuelle sert à retrouver toutes les copies
reference_de() {
  case "$1" in
    alldebrid) echo "media.env:ALLDEBRID_API_KEY" ;;
    prowlarr)  echo "prowlarr.env:PROWLARR__AUTH__APIKEY" ;;
    *) echo "groupe inconnu : $1 (alldebrid ou prowlarr)" >&2; exit 2 ;;
  esac
}

# Recherche (et remplacement en mode ecrire) des copies d'une valeur ; n'affiche jamais de valeur.
# Sortie : une ligne « fichier.env:VARIABLE » par copie trouvée.
PYCODE='
import os, sys, glob
mode, secrets, ref = sys.argv[1], sys.argv[2], sys.argv[3]
rf, rv = ref.split(":", 1)
def lire(p):
    with open(p) as f:
        return f.read().split("\n")
ancien = None
for l in lire(os.path.join(secrets, rf)):
    if l.startswith(rv + "="):
        ancien = l.split("=", 1)[1]
if not ancien:
    sys.exit("valeur de référence absente ou vide : " + ref)
nouveau = os.environ.get("ROT_NOUVELLE", "") if mode == "ecrire" else ""
if mode == "ecrire":
    if len(nouveau) < 16 or any(c.isspace() for c in nouveau) or nouveau == ancien:
        sys.exit("nouvelle valeur refusée (moins de 16 caractères, espace, ou identique à l actuelle)")
for p in sorted(glob.glob(os.path.join(secrets, "*.env"))):
    lignes, touche = lire(p), False
    for i, l in enumerate(lignes):
        if "=" in l and not l.startswith("#"):
            k, v = l.split("=", 1)
            if v == ancien:
                print("%s:%s" % (os.path.basename(p), k))
                if mode == "ecrire":
                    lignes[i] = k + "=" + nouveau; touche = True
    if touche:
        st = os.stat(p); tmp = p + ".rotation.tmp"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            f.write("\n".join(lignes))
        os.chown(tmp, st.st_uid, st.st_gid); os.chmod(tmp, st.st_mode & 0o777); os.replace(tmp, p)
'

copies() { "$PY" -I -c "$PYCODE" "$1" "$SECRETS" "$2"; }

services_pour() { # liste de « fichier:VAR » sur stdin -> services uniques
  local fv f
  while read -r fv; do f=${fv%%:*}; services_de "$f"; done | sort -u | tr '\n' ' '
}

case "$MODE" in
  --simuler|--appliquer)
    GROUPE=$ARG; REF=$(reference_de "$GROUPE")
    LISTE=$(copies lire "$REF")
    SERVICES=$(services_pour <<<"$LISTE")
    echo "Groupe $GROUPE (référence $REF) : $(wc -l <<<"$LISTE") copie(s) dans secrets/ :"
    sed 's/^/  - /' <<<"$LISTE"
    [[ $GROUPE == alldebrid ]] && echo "  - config/decypharr/config.json (api_key, download_api_keys) via scripts/inject-cle-alldebrid.py"
    echo "Conteneurs à recréer : ${SERVICES:-aucun}"
    case "$GROUPE" in
      alldebrid) echo "Après : contrôler Decypharr (état du compte), le montage /srv/media/debrid/alldebrid, /health de 8480 et 8481 ; si Radarr/Sonarr/Samba ne revoient pas le montage : docker compose -p media restart samba radarr sonarr" ;;
      prowlarr)  echo "Après : Prowlarr > Paramètres > Applications > Synchroniser (met la clé à jour dans les indexeurs de Radarr/Sonarr), widget Homepage, /health de 8480 et 8481" ;;
    esac
    if [[ $MODE == --simuler ]]; then echo "SIMULATION : rien n'a été écrit."; exit 0; fi

    HORO=$(date +%Y%m%d-%H%M%S); D=$SAUV/rotation-cle-$HORO
    read -rs -p "Nouvelle valeur pour $GROUPE (masquée) : " N1; echo
    read -rs -p "Confirmer : " N2; echo
    [[ -n $N1 && $N1 == "$N2" ]] || { echo "valeurs différentes ou vides : abandon" >&2; exit 1; }
    mkdir -m 700 -p "$D"
    while read -r fv; do cp -a "$SECRETS/${fv%%:*}" "$D/"; done <<<"$LISTE"
    [[ $GROUPE == alldebrid ]] && cp -a "$RACINE/config/decypharr/config.json" "$D/decypharr-config.json"
    echo "$SERVICES" > "$D/services.txt"; echo "$GROUPE" > "$D/groupe.txt"
    echo "Copie datée : $D"
    ROT_NOUVELLE=$N1 copies ecrire "$REF" >/dev/null
    unset N1 N2
    if [[ $GROUPE == alldebrid ]]; then "$PY" -I "$RACINE/scripts/inject-cle-alldebrid.py" --appliquer; fi
    # contrôle : l'ancienne valeur ne doit plus être nulle part (la nouvelle est désormais la référence)
    RESTE=$(copies lire "$REF" | wc -l)
    echo "Copies portant désormais la nouvelle valeur : $RESTE (attendu : $(wc -l <<<"$LISTE"))"
    if [[ -n ${SERVICES// /} ]]; then
      cd "$RACINE" && docker compose -p media up -d --no-deps --force-recreate $SERVICES
    fi
    echo "Retour arrière : $0 --retour $HORO"
    ;;
  --retour)
    D=$SAUV/rotation-cle-$ARG
    [[ -d $D && -f $D/services.txt ]] || { echo "copie introuvable : $D" >&2; exit 1; }
    for f in "$D"/*.env; do [[ -e $f ]] && cp -a "$f" "$SECRETS/"; done
    [[ -f $D/decypharr-config.json ]] && cp -a "$D/decypharr-config.json" "$RACINE/config/decypharr/config.json"
    SERVICES=$(cat "$D/services.txt")
    if [[ -n ${SERVICES// /} ]]; then cd "$RACINE" && docker compose -p media up -d --no-deps --force-recreate $SERVICES; fi
    echo "Restauré depuis $D (conteneurs recréés : ${SERVICES:-aucun}). Penser à remettre l'ancienne clé côté service (site AllDebrid / Prowlarr) si elle a été révoquée."
    ;;
  *) usage ;;
esac
