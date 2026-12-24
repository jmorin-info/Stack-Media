#!/usr/bin/env bash
# installer-box.sh : installe sur la box télé (Ugoos AM6B+ sous CoreELEC 21) l'environnement de salon de la maison
# (habillage Arctic Fuse 3 épuré, add-ons maison, réglages vidéo et son, profils, sources vers le serveur), DEPUIS le serveur, par SSH.
#
#   ./installer-box.sh --simuler      lit la box, pose les questions, prépare tout sur le serveur ; N'ÉCRIT RIEN sur la box
#   ./installer-box.sh --appliquer    sauvegarde d'origine (une seule fois), pose, vérifie, auto-contrôle ; relançable sans risque
#   ./installer-box.sh --retour       remet la box exactement dans l'état sauvegardé avant la première installation
# Options : --non-interactif (réponses par défaut ou celles déjà enregistrées), --questionnaire (reposer les questions),
#           --hors-ligne (add-ons tiers pris dans le cache seulement)
# Fichiers lus : ../serveur/maison.env, ../serveur/secrets-maison.env, box.env (facultatif), secrets générés du serveur (SECRETS_DIR).
# Journal : $KIT_BOX_ETAT/<adresse de la box>/journal-<date>.log (aucun secret n'y est écrit).
# Essais : KODI_FAUX=<dossier> remplace la box par un faux hôte local (tests/lancer-tests.sh).
set -euo pipefail
umask 077
export LC_COLLATE=C          # tris (sort, comm, join) indépendants de la langue du serveur
ICI=$(cd "$(dirname "$0")" && pwd)
DEPOT=$(cd "$ICI/../.." && pwd)
# scripts et add-ons de la box : plan/am6b/kit dans le dépôt d'origine, box/kit dans la copie publique (scripts/publier-github.sh)
KIT=$DEPOT/plan/am6b/kit; [[ -d $KIT ]] || KIT=$DEPOT/box/kit
MODE=${1:-}
case "$MODE" in --simuler|--appliquer|--retour) shift ;; *) echo "usage : $0 --simuler | --appliquer | --retour [--non-interactif] [--questionnaire] [--hors-ligne]" >&2; exit 2 ;; esac
# root obligatoire (audit produit C36) : sans lui, « Permission denied » en anglais avant tout message en français
if [[ $(id -u) != 0 ]]; then
  echo "Il faut lancer cette commande avec « sudo » devant (droits d'administrateur du serveur) :" >&2
  echo "   sudo ./installer-box.sh $MODE $*" >&2
  echo "Le mot de passe demandé est celui de VOTRE compte sur le serveur (celui de la connexion ssh), pas celui de la box." >&2
  exit 2
fi
NONINT=0; REQUESTION=0; HORSLIGNE=""
for o in "$@"; do
  case "$o" in --non-interactif) NONINT=1 ;; --questionnaire) REQUESTION=1 ;; --hors-ligne) HORSLIGNE=--hors-ligne ;;
    *) echo "option inconnue : $o" >&2; exit 2 ;; esac
done

# ------------------------------------------------------------------ configuration
lire() { [[ -f $2 ]] || return 0; sed -n "s/^$1=//p" "$2" | tail -1 | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"; }
BOX_ENV=${BOX_ENV:-$ICI/box.env}
cfg() { local v; v=$(lire "$1" "$BOX_ENV"); [[ -n $v ]] || v=$(lire "$1" "$MAISON_ENV"); printf '%s' "${v:-${2:-}}"; }
MAISON_ENV=${MAISON_ENV:-$(lire MAISON_ENV "$BOX_ENV")}; MAISON_ENV=${MAISON_ENV:-$ICI/../serveur/maison.env}
SECRETS_MAISON=${SECRETS_MAISON:-$(lire SECRETS_MAISON "$BOX_ENV")}; SECRETS_MAISON=${SECRETS_MAISON:-$ICI/../serveur/secrets-maison.env}
SECRETS_DIR=${SECRETS_DIR:-$(lire SECRETS_DIR "$BOX_ENV")}; SECRETS_DIR=${SECRETS_DIR:-/srv/media-stack/secrets}
case "$MAISON_ENV" in /*) ;; *) MAISON_ENV=$ICI/$MAISON_ENV ;; esac
case "$SECRETS_MAISON" in /*) ;; *) SECRETS_MAISON=$ICI/$SECRETS_MAISON ;; esac
# lancé depuis la pile posée (/srv/media-stack/installation/box) : l'installateur du serveur y a copié maison.env dans plan/maison/
[[ -f $MAISON_ENV || ! -f $DEPOT/plan/maison/maison.env ]] || MAISON_ENV=$DEPOT/plan/maison/maison.env
FAUX=${KODI_FAUX:-}
R=$FAUX                                   # préfixe de la racine de la box (vide en réel)
H=$(cfg BOX_IP)
[[ -n $FAUX ]] && H=${H:-faux}
[[ -n $H ]] || { echo "ERREUR : BOX_IP vide (maison.env ou box.env) : adresse de la box inconnue" >&2; exit 2; }
ETAT=${KIT_BOX_ETAT:-$(lire KIT_BOX_ETAT "$BOX_ENV")}; ETAT=${ETAT:-/var/lib/kit-box}
E=$ETAT/$H                                # dossier de cette box sur le serveur
mkdir -p "$E/cache" "$E/origine"; chmod 700 "$ETAT" "$E"
TS=$(date +%Y%m%d-%H%M%S)
JOURNAL=$E/journal-$TS.log
exec > >(tee -a "$JOURNAL") 2>&1
TMP=$(mktemp -d /tmp/kit-box.XXXXXX)
ST=$R/storage; KD=$ST/.kodi; UD=$KD/userdata; AD=$KD/addons; KM=$ST/.kit-maison
KB=(python3 -I "$ICI/outils/kit_box.py")
# kit-suite-20261224 : options de box.env désactivables (« non ») : lues par kit_box.py (add-ons maison, chaîne du skin, touches)
QUI_REGARDE=$(cfg QUI_REGARDE oui)
[[ $QUI_REGARDE =~ ^(oui|non)$ ]] || { echo "ERREUR : QUI_REGARDE = oui ou non (box.env)" >&2; exit 2; }
export KB_SANS=""; [[ $QUI_REGARDE == non ]] && KB_SANS=QUI_REGARDE
KODI_ARRETE=0; SSH_MAITRE=0; ETAPE=""

etape() { ETAPE=$1; echo; echo "=== $(date +%T) $1"; }
info() { echo "  $*"; }
ok() { echo "  [OK] $*"; }
die() { echo "  [ÉCHEC] $*" >&2; exit 1; }

nettoyer() {
  local rc=$?
  if [[ $KODI_ARRETE == 1 ]]; then
    echo "  Kodi avait été arrêté par le kit : redémarrage" >&2
    rssh "systemctl start kodi" </dev/null || echo "  redémarrage impossible : sur la box, débrancher puis rebrancher l'alimentation" >&2
  fi
  if [[ $rc != 0 ]]; then
    echo >&2
    echo "*** Arrêt sur erreur pendant l'étape « $ETAPE » (code $rc). La box n'est pas abîmée : l'étape peut être relancée" >&2
    echo "*** (« $0 --appliquer »), ou tout remis comme avant : « $0 --retour ». Journal : $JOURNAL" >&2
  fi
  [[ $SSH_MAITRE == 1 ]] && ssh "${SSHOPT[@]}" -O exit "$U@$H" >/dev/null 2>&1 || true
  rm -rf "$TMP"
  exit $rc
}
trap nettoyer EXIT

# ------------------------------------------------------------------ accès à la box
U=root
MDP=$(lire BOX_MOT_DE_PASSE_ROOT "$SECRETS_MAISON"); [[ -n $MDP ]] || MDP=coreelec
printf '%s' "$MDP" > "$TMP/pw"; unset MDP
printf '#!/bin/sh\ncat %q\n' "$TMP/pw" > "$TMP/askpass"; chmod 700 "$TMP/askpass"
AUTH=(env SSH_ASKPASS="$TMP/askpass" SSH_ASKPASS_REQUIRE=force DISPLAY=none)
command -v sshpass >/dev/null && AUTH=(sshpass -f "$TMP/pw")
mkdir -p "$E/ssh"; chmod 700 "$E/ssh"
SSHOPT=(-o ControlMaster=auto -o "ControlPath=$TMP/cm" -o ControlPersist=900 -o ConnectTimeout=8
        -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$E/ssh/known_hosts"
        -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive
        -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR -o ServerAliveInterval=15)
rssh() {   # commande sur la box (sh busybox) ; l'entrée standard est transmise
  if [[ -n $FAUX ]]; then PATH="$FAUX/bin:$PATH" KODI_FAUX="$FAUX" ${KODI_FAUX_SH:-sh} -c "$1"
  else "${AUTH[@]}" ssh "${SSHOPT[@]}" "$U@$H" "$1"; fi
}
ouvrir_ssh() {
  [[ -n $FAUX ]] && return 0
  timeout 5 bash -c "exec 3<>/dev/tcp/$H/22" 2>/dev/null \
    || die "la box $H ne répond pas sur le port SSH (22) : box allumée ? SSH activé (LISEZMOI, étape 3) ? bonne adresse dans maison.env ?"
  "${AUTH[@]}" ssh "${SSHOPT[@]}" -o ControlMaster=yes -fN "$U@$H" </dev/null >/dev/null 2>"$TMP/ssh.err" \
    || { sed 's/^/  ssh : /' "$TMP/ssh.err" >&2; die "connexion SSH refusée : mot de passe root de la box (BOX_MOT_DE_PASSE_ROOT dans secrets-maison.env ; d'usine : coreelec)"; }
  SSH_MAITRE=1
}
if [[ -n $FAUX ]]; then URL=http://127.0.0.1:${KODI_FAUX_HTTP:?}; else URL=http://$H:8080; fi
kodi_actif() { rssh 'pidof kodi.bin >/dev/null 2>&1' </dev/null; }
kodi_arreter() {
  [[ $KODI_ARRETE == 1 ]] && return 0
  rssh 'systemctl stop kodi; i=0; while pidof kodi.bin >/dev/null 2>&1; do i=$((i+1)); [ $i -gt 60 ] && exit 1; sleep 1; done' </dev/null \
    || die "Kodi ne s'arrête pas"
  KODI_ARRETE=1; info "Kodi arrêté proprement (il a écrit ses réglages)"
}
kodi_demarrer() { rssh "systemctl start kodi" </dev/null; KODI_ARRETE=0; info "Kodi démarré"; }
rpc() { "${KB[@]}" rpc "$URL" "$TMP/conf.json.auth" "$@"; }
lecture_en_cours() {   # 0 = une lecture est en cours (Kodi joignable en JSON-RPC avec les identifiants du kit)
  [[ -f $TMP/conf.json.auth ]] || return 1
  local r; r=$(rpc Player.GetActivePlayers 2>/dev/null) || return 1
  [[ $r != "[]" ]]
}

# ------------------------------------------------------------------ 1. contrôles
etape "1. Contrôles (serveur et box)"
info "mode : $MODE ; box : $U@$H$([[ -n $FAUX ]] && echo " (FAUX HÔTE LOCAL : $FAUX)") ; journal : $JOURNAL"
for t in python3 ssh tar sha256sum; do command -v "$t" >/dev/null || die "outil manquant sur le serveur : $t"; done
python3 -I -c 'import sqlite3, zipfile, tarfile' || die "python3 du serveur sans sqlite3"
[[ -d $KIT ]] || die "dossier du kit introuvable ($DEPOT/plan/am6b/kit ou $DEPOT/box/kit) : le dépôt complet est nécessaire"
[[ -f $MAISON_ENV ]] || die "maison.env introuvable ($MAISON_ENV) : installer d'abord le serveur (installation/serveur)"
ouvrir_ssh
rssh "cat '$R/etc/os-release'" </dev/null > "$TMP/os-release" 2>/dev/null || die "lecture de /etc/os-release impossible"
grep -q '^NAME="CoreELEC"' "$TMP/os-release" || die "la machine $H n'est pas une box CoreELEC ($(head -1 "$TMP/os-release"))"
VERSION=$(sed -n 's/^VERSION="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' "$TMP/os-release")
info "système : CoreELEC $VERSION"
case "$VERSION" in 21.*) ok "CoreELEC 21 (Kodi 21 « Omega ») : version prévue par le kit" ;;
  *) die "CoreELEC $VERSION : le kit est écrit et vérifié pour CoreELEC 21 (Kodi 21). Installer la 21.3 (MISE-EN-ROUTE-COREELEC.md)" ;; esac
rssh "[ -d '$UD' ] && [ -d '$KD/addons' ]" </dev/null || die "Kodi n'a jamais démarré sur cette box ($UD absent) : terminer d'abord l'assistant de premier démarrage"
LIBRE=$(rssh "df -k '$ST' | tail -1" </dev/null | awk '{print $4}')
UTIL=$(rssh "du -sk '$KD' '$ST/.config' 2>/dev/null | awk '{s+=\$1} END {print s+0}'" </dev/null)
info "espace libre : $((LIBRE/1024)) Mo ; taille actuelle de .kodi + .config : $((UTIL/1024)) Mo"
(( LIBRE > UTIL * 2 + 600*1024 )) || die "espace insuffisant sur la box pour la sauvegarde d'origine et les add-ons"

# Garde : une box déjà personnalisée SANS ce kit (par exemple la box de référence) n'est jamais modifiée.
INSTALLEE=$(rssh "[ -f '$KM/origine.tar' ] && echo oui || echo non" </dev/null)
if [[ $INSTALLEE == non ]]; then
  PERSO=$(rssh "for a in plugin.video.mes.demandes skin.arctic.fuse.3 service.reperes.saut; do [ -d '$AD/'\$a ] && echo \$a; done; grep -l 'Enfants' '$UD/profiles.xml' 2>/dev/null; true" </dev/null | tr '\n' ' ')
  [[ -z $PERSO ]] || die "cette box est déjà personnalisée sans ce kit ($PERSO) : refus, rien n'a été touché. Le kit ne s'installe que sur une box neuve ou réinstallée."
  ok "box sans personnalisation antérieure : première installation"
else
  ok "box déjà passée par le kit (sauvegarde d'origine présente sur la box) : reprise / mise à niveau"
fi

# ------------------------------------------------------------------ 2. retour
if [[ $MODE == --retour ]]; then
  etape "2. Retour à l'état d'origine"
  [[ $INSTALLEE == oui ]] || { [[ -f $E/origine/origine.tar ]] || die "aucune sauvegarde d'origine (ni sur la box ni sur le serveur) : rien à remettre"; }
  if [[ $INSTALLEE == non ]]; then
    info "sauvegarde absente de la box : renvoi de la copie du serveur"
    rssh "mkdir -p '$KM' && cat > '$KM/origine.tar.kit-new' && mv '$KM/origine.tar.kit-new' '$KM/origine.tar'" < "$E/origine/origine.tar"
  fi
  ATT=$(cut -d' ' -f1 "$E/origine/origine.tar.sha256" 2>/dev/null || rssh "cat '$KM/origine.tar.sha256'" </dev/null | cut -d' ' -f1)
  SUR=$(rssh "sha256sum '$KM/origine.tar'" </dev/null | cut -d' ' -f1)
  [[ -n $ATT && $ATT == "$SUR" ]] || die "empreinte de la sauvegarde d'origine différente de celle enregistrée : retour refusé (rien n'a été touché)"
  ok "sauvegarde d'origine intacte (sha256 ${SUR:0:16}…)"
  lecture_en_cours && die "une lecture est en cours : réessayer quand rien n'est lu" || true
  kodi_arreter
  rssh "set -e; cd '$ST'; rm -rf .kit-retour; mkdir .kit-retour; tar -xf '$KM/origine.tar' -C .kit-retour
    [ -d .kit-retour/.kodi ] || { echo 'archive sans .kodi'; exit 1; }
    for d in .kodi .config .cache/services; do
      rm -rf \"\$d.kit-retire\"; [ -e \"\$d\" ] && mv \"\$d\" \"\$d.kit-retire\"
      if [ -e \".kit-retour/\$d\" ]; then mkdir -p \"\$(dirname \"\$d\")\"; mv \".kit-retour/\$d\" \"\$d\"; fi
    done
    for d in .kodi .config .cache/services; do rm -rf \"\$d.kit-retire\"; done
    rm -rf .kit-retour; rm -f '$KM/etat'" </dev/null || die "restauration interrompue : relancer « $0 --retour »"
  ok "dossiers .kodi, .config et .cache/services remis à l'identique de la sauvegarde d'origine"
  kodi_demarrer
  info "la sauvegarde d'origine reste sur la box ($KM/origine.tar) et sur le serveur ($E/origine/)"
  echo; echo "Retour terminé : la box est revenue à son état d'avant le kit. Journal : $JOURNAL"
  exit 0
fi

# ------------------------------------------------------------------ 3. lecture de la box : écran, son, réglages actuels
etape "3. Lecture de l'écran et du son branchés (EDID), réponses au questionnaire"
mkdir -p "$TMP/edid" "$TMP/gui"
for f in hpd_state disp_cap dv_cap hdr_cap aud_cap; do
  rssh "cat '$R/sys/class/amhdmitx/amhdmitx0/$f' 2>/dev/null || true" </dev/null > "$TMP/edid/$f"
done
"${KB[@]}" edid "$TMP/edid" > "$E/edid.json"
python3 -I -c 'import json,sys; e=json.load(open(sys.argv[1])); a=e.get("audio") or {}
print("  écran branché :", "oui" if e["branche"] else "NON (téléviseur éteint ou débranché : valeurs proposées par défaut)")
print("  4K : %s ; HDR10 : %s ; HDR10+ : %s ; Dolby Vision : %s" % tuple({True:"oui",False:"non",None:"inconnu"}[e.get(k)] for k in ("4k","hdr10","hdr10plus","dv")))
print("  son annoncé : %s" % (", ".join(k for k in ("ac3","eac3","dts","dtshd","truehd") if a.get(k)) or "inconnu") + ((" ; PCM %d canaux" % a["pcm_canaux"]) if a else ""))' "$E/edid.json"
MAT=$E/materiel.env
QARGS=("$E/edid.json" "$MAT" --maison "$MAISON_ENV")
[[ -f $MAT && $REQUESTION == 0 ]] && QARGS+=(--reponses "$MAT")
[[ $NONINT == 1 ]] && QARGS+=(--non-interactif)
"${KB[@]}" questionnaire "${QARGS[@]}"
chmod 600 "$MAT"
"${KB[@]}" reglages-materiel "$MAT" "$E/edid.json" "$TMP/reglages-materiel.json" >/dev/null
for p in home:profiles/home maitre:. enfants:profiles/enfants; do
  rssh "cat '$UD/${p#*:}/guisettings.xml' 2>/dev/null || true" </dev/null > "$TMP/gui/${p%%:*}.xml"
  [[ -s $TMP/gui/${p%%:*}.xml ]] || rm -f "$TMP/gui/${p%%:*}.xml"
done

# ------------------------------------------------------------------ 4. préparation sur le serveur (rien n'est écrit sur la box)
etape "4. Préparation sur le serveur : add-ons officiels vérifiés, habillage corrigé, réglages"
KB_MAISON=$MAISON_ENV KB_BOX=$BOX_ENV KB_SECRETS_DIR=$SECRETS_DIR KB_MATERIEL=$MAT KB_REGLMAT=$TMP/reglages-materiel.json \
  KB_GUI_DIR=$TMP/gui KB_KIT=$KIT "${KB[@]}" conf "$TMP/conf.json"
A=$TMP/addons; mkdir -p "$A"
info "add-ons tiers (sources officielles, empreintes du manifeste) :"
"${KB[@]}" addons-preparer "$ICI/manifeste/addons-tiers.lock" "$E/cache" "$A" $HORSLIGNE | sed -n '/ÉCHEC\|ABSENT\|DIFF/p;$p'
info "correctifs maison des add-ons tiers :"
"${KB[@]}" tiers-patcher "$A" "$KIT"
info "habillage Arctic Fuse 3 : chaîne de correctifs (manifeste/chaine-skin.txt), jouée sur une copie locale :"
"${KB[@]}" skin-construire "$A/skin.arctic.fuse.3" "$KIT" "$ICI/manifeste/chaine-skin.txt" > "$TMP/skin.log" || { cat "$TMP/skin.log"; die "chaîne du skin en échec"; }
info "$(grep -c '^  ok' "$TMP/skin.log") étapes « présent » ; $(tail -1 "$TMP/skin.log")"
grep '^  --' "$TMP/skin.log" | sed 's/^  --/  sautée :/' || true
info "add-ons maison :"
# copie déjà POSÉE par le kit serveur (pile installée : compose.maison.yaml présent) : ses adresses sont déjà celles de la maison,
# un second remplacement les mélangerait (audit H6) ; copie brute (dépôt cloné) : adresses de référence remplacées en une passe
if [[ -f $DEPOT/compose.maison.yaml ]]; then
  "${KB[@]}" maison-preparer "$KIT" "$ICI/manifeste/addons-maison.txt" "$A"
else
  "${KB[@]}" maison-preparer "$KIT" "$ICI/manifeste/addons-maison.txt" "$A" "$(cfg SERVEUR_IP)" "$(cfg BOX_IP_SECOURS)"
fi
ls "$A" | sort > "$TMP/addons.txt"
python3 -I - "$ICI/manifeste/addons-tiers.lock" "$TMP/addons.txt" "$TMP/origines.json" <<'PY'
import json, sys
lock = {l.split("|")[0]: l.split("|")[4] for l in open(sys.argv[1]) if l.strip() and not l.startswith("#")}
o = {a.strip(): {"origine": lock.get(a.strip(), ""), "gel": True} for a in open(sys.argv[2]) if a.strip()}
json.dump(o, open(sys.argv[3], "w"))
PY
info "$(wc -l < "$TMP/addons.txt") add-ons prêts (tiers figés + maison), mises à jour automatiques gelées"
G=$TMP/arbre
"${KB[@]}" generer "$TMP/conf.json" "$G"
"${KB[@]}" scanner "$ICI/modeles" >/dev/null || die "trace personnelle dans les modèles du kit"

# ------------------------------------------------------------------ 5. comparaison avec la box (lecture seule)
etape "5. Ce qui change sur la box"
python3 -I "$ICI/outils/empreintes.py" "$A" $(cat "$TMP/addons.txt") > "$TMP/emp.local"
rssh "python3 -I - '$AD' $(tr '\n' ' ' < "$TMP/addons.txt")" < "$ICI/outils/empreintes.py" > "$TMP/emp.box" 2>/dev/null || die "calcul des empreintes impossible sur la box (python3 absent ?)"
join <(sort "$TMP/emp.local") <(sort "$TMP/emp.box") | awk '$2 != $3 {print $1}' > "$TMP/addons-a-poser.txt"
info "add-ons à poser ou remplacer : $(wc -l < "$TMP/addons-a-poser.txt") sur $(wc -l < "$TMP/addons.txt")$(awk 'NR<=6{printf " %s",$1} END{if(NR>6)printf " …"}' "$TMP/addons-a-poser.txt")"
( cd "$G" && find storage \( -type f -o -type l \) | grep -v '^storage/.kit-maison' | sort ) > "$TMP/fichiers.txt"
mkdir -p "$TMP/copie-box"
grep '\.xml$' "$TMP/fichiers.txt" | rssh "cd '$R/' && L=''; while IFS= read -r f; do [ -f \"\$f\" ] && [ ! -L \"\$f\" ] && L=\"\$L \$f\"; done; [ -z \"\$L\" ] || tar -cf - \$L" \
  | { tar -xf - -C "$TMP/copie-box" 2>/dev/null; cat >/dev/null; } || true
"${KB[@]}" aligner "$G" "$TMP/copie-box"
( cd "$G" && while IFS= read -r f; do if [ -L "$f" ]; then echo "L $(readlink "$f") $f"; else echo "$(sha256sum < "$f" | cut -c1-64) $f"; fi; done < "$TMP/fichiers.txt" ) > "$TMP/sha.local"
rssh "cd '$R/' && while IFS= read -r f; do if [ -L \"\$f\" ]; then echo \"L \$(readlink \"\$f\") \$f\"; elif [ -f \"\$f\" ]; then echo \"\$(sha256sum < \"\$f\" | cut -c1-64) \$f\"; fi; done" < "$TMP/fichiers.txt" > "$TMP/sha.box"
comm -23 <(sort "$TMP/sha.local") <(sort "$TMP/sha.box") | awk '{print $NF}' > "$TMP/fichiers-a-poser.txt"
info "fichiers de réglages à poser : $(wc -l < "$TMP/fichiers-a-poser.txt") sur $(wc -l < "$TMP/fichiers.txt")"
sort "$TMP/fichiers-a-poser.txt" | sed -n '1,40s/^/    /p'
DB_ADDONS=$(rssh "ls '$UD/Database' 2>/dev/null" </dev/null | grep -E '^Addons[0-9]+\.db$' | sort -V | tail -1 || true)
[[ -n $DB_ADDONS ]] || die "base des add-ons de Kodi absente ($UD/Database/Addons*.db) : laisser Kodi démarrer une fois, puis relancer"
rssh "cat '$UD/Database/$DB_ADDONS'" </dev/null > "$TMP/$DB_ADDONS"
DBA=0; "${KB[@]}" addons-db "$TMP/$DB_ADDONS" "$TMP/addons.txt" "$TMP/origines.json" --verifier || DBA=$?
[[ $DBA == 0 || $DBA == 10 ]] || die "lecture de $DB_ADDONS impossible"

if [[ $MODE == --simuler ]]; then
  etape "Simulation terminée"
  info "rien n'a été écrit sur la box. Préparation complète réussie sur le serveur (add-ons vérifiés, skin corrigé, réglages générés)."
  info "réponses du questionnaire : $MAT (modifiables) ; pour installer : $0 --appliquer"
  exit 0
fi

# ------------------------------------------------------------------ 6. sauvegarde d'origine (une seule fois)
etape "6. Sauvegarde complète de l'état d'origine de la box"
lecture_en_cours && die "une lecture est en cours : réessayer quand rien n'est lu" || true
if [[ $INSTALLEE == oui ]]; then
  ok "sauvegarde d'origine déjà faite lors de la première installation ($KM/origine.tar) : conservée telle quelle"
  [[ -f $E/origine/origine.tar ]] || { rssh "cat '$KM/origine.tar'" </dev/null > "$E/origine/origine.tar"; sha256sum "$E/origine/origine.tar" | sed 's#  .*#  origine.tar#' > "$E/origine/origine.tar.sha256"; info "copie rapatriée sur le serveur"; }
else
  kodi_arreter
  rssh "set -e; mkdir -p '$KM'; chmod 700 '$KM'; cd '$ST'; L=''; for d in .kodi .config .cache/services; do [ -e \"\$d\" ] && L=\"\$L \$d\"; done
    tar -cf '$KM/origine.tar.part' \$L; mv '$KM/origine.tar.part' '$KM/origine.tar'; sha256sum '$KM/origine.tar' | sed 's#  .*#  origine.tar#' > '$KM/origine.tar.sha256'" </dev/null \
    || die "sauvegarde d'origine impossible : rien n'a été modifié"
  rssh "cat '$KM/origine.tar'" </dev/null > "$E/origine/origine.tar.part" && mv "$E/origine/origine.tar.part" "$E/origine/origine.tar"
  rssh "cat '$KM/origine.tar.sha256'" </dev/null > "$E/origine/origine.tar.sha256"
  [[ $(sha256sum < "$E/origine/origine.tar" | cut -c1-64) == $(cut -d' ' -f1 "$E/origine/origine.tar.sha256") ]] \
    || die "la copie de la sauvegarde sur le serveur ne correspond pas à celle de la box : arrêt avant toute modification"
  ok "sauvegarde d'origine : $KM/origine.tar sur la box et $E/origine/ sur le serveur ($(du -h "$E/origine/origine.tar" | cut -f1), sha256 identiques)"
fi

# ------------------------------------------------------------------ 7. pose (Kodi arrêté : il réécrirait ses fichiers à l'arrêt)
etape "7. Pose des add-ons, de l'habillage et des réglages"
if [[ ! -s $TMP/addons-a-poser.txt && ! -s $TMP/fichiers-a-poser.txt && $DBA == 0 ]]; then
  ok "rien à poser : la box est déjà conforme"
else
  kodi_arreter
  rssh "cat '$UD/Database/$DB_ADDONS'" </dev/null > "$TMP/$DB_ADDONS"     # relue Kodi arrêté (état définitif)
  n=0
  while read -r a; do
    tar -C "$A" --owner=0 --group=0 --numeric-owner -cf - "$a" \
      | rssh "set -e; cd '$AD'; rm -rf '$a.kit-new' '$a.kit-ancien'; mkdir '$a.kit-new'; tar -xf - -C '$a.kit-new'; cat >/dev/null
              [ -e '$a' ] && mv '$a' '$a.kit-ancien'; mv '$a.kit-new/$a' '$a'; rm -rf '$a.kit-new' '$a.kit-ancien'"
    n=$((n+1))
  done < "$TMP/addons-a-poser.txt"
  [[ $n == 0 ]] || ok "$n add-on(s) posés"
  python3 -I "$ICI/outils/empreintes.py" "$A" $(cat "$TMP/addons.txt") | sort > "$TMP/emp.local"
  rssh "python3 -I - '$AD' $(tr '\n' ' ' < "$TMP/addons.txt")" < "$ICI/outils/empreintes.py" | sort > "$TMP/emp.box"
  cmp -s "$TMP/emp.local" "$TMP/emp.box" || { diff "$TMP/emp.local" "$TMP/emp.box" | sed -n 1,5p; die "vérification des add-ons sur la box : écart d'empreinte"; }
  ok "vérification : les $(wc -l < "$TMP/addons.txt") add-ons de la box sont identiques à ceux préparés (empreintes)"
  if [[ -s $TMP/fichiers-a-poser.txt ]]; then
    # un vrai dossier ou fichier à la place d'un lien du profil Enfants est mis de côté (il est dans la sauvegarde d'origine)
    rssh "cd '$UD/profiles/enfants' 2>/dev/null || exit 0; for f in Database sources.xml passwords.xml; do [ -e \"\$f\" ] && [ ! -L \"\$f\" ] && mv \"\$f\" \"\$f.kit-avant-$TS\"; done; exit 0" </dev/null
    tar -C "$G" --owner=0 --group=0 --numeric-owner -cf - -T "$TMP/fichiers-a-poser.txt" | rssh "tar -xf - -C '$R/'; r=\$?; cat >/dev/null; exit \$r"
    ( cd "$G" && while IFS= read -r f; do if [ -L "$f" ]; then echo "L $(readlink "$f") $f"; else echo "$(sha256sum < "$f" | cut -c1-64) $f"; fi; done < "$TMP/fichiers.txt" ) | sort > "$TMP/sha.local"
    rssh "cd '$R/' && while IFS= read -r f; do if [ -L \"\$f\" ]; then echo \"L \$(readlink \"\$f\") \$f\"; elif [ -f \"\$f\" ]; then echo \"\$(sha256sum < \"\$f\" | cut -c1-64) \$f\"; fi; done" < "$TMP/fichiers.txt" | sort > "$TMP/sha.box"
    cmp -s "$TMP/sha.local" "$TMP/sha.box" || { comm -3 "$TMP/sha.local" "$TMP/sha.box" | awk '{print $NF}' | sed -n 1,5p; die "vérification des fichiers posés : écart"; }
    ok "vérification : les $(wc -l < "$TMP/fichiers.txt") fichiers de réglages sont en place (sha256)"
  fi
  "${KB[@]}" addons-db "$TMP/$DB_ADDONS" "$TMP/addons.txt" "$TMP/origines.json"
  rssh "cat > '$UD/Database/$DB_ADDONS.kit-new' && mv '$UD/Database/$DB_ADDONS.kit-new' '$UD/Database/$DB_ADDONS'" < "$TMP/$DB_ADDONS"
  rssh "cat '$UD/Database/$DB_ADDONS'" </dev/null > "$TMP/verif.db"
  "${KB[@]}" addons-db "$TMP/verif.db" "$TMP/addons.txt" "$TMP/origines.json" --verifier || die "vérification de $DB_ADDONS : inscriptions manquantes"
  rssh "systemctl daemon-reload 2>/dev/null; sysctl -p '$ST/.config/sysctl.d/90-panne.conf' >/dev/null 2>&1; true" </dev/null
  date '+%F %T' | rssh "cat > '$KM/etat'"
  kodi_demarrer
fi

# ------------------------------------------------------------------ 8. bibliothèque : sources et scrapers (base du profil principal)
etape "8. Bibliothèque : informations en français (TMDb) sur Films et Séries"
"${KB[@]}" attendre "$URL" "$TMP/conf.json.auth" 240
i=0; MV=""
while (( i < 60 )); do
  MV=$(rssh "ls '$UD/profiles/home/Database' 2>/dev/null" </dev/null | grep -E '^MyVideos[0-9]+\.db$' | sort -V | tail -1 || true)
  [[ -n $MV ]] && break; sleep 2; i=$((i+1))
done
[[ -n $MV ]] || die "base vidéo du profil principal non créée par Kodi (profiles/home/Database/MyVideos*.db)"
for s in metadata.themoviedb.org.python metadata.tvshows.themoviedb.org.python; do
  rssh "for f in '$AD/$s/resources/settings.xml' '$R/usr/share/kodi/addons/$s/resources/settings.xml'; do [ -f \"\$f\" ] && { cat \"\$f\"; exit 0; }; done; exit 0" </dev/null > "$TMP/regl-$s.xml"
done
FILMS=$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["films"])' "$G/generer.json")
SERIES=$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["series"])' "$G/generer.json")
rssh "cat '$UD/profiles/home/Database/$MV'" </dev/null > "$TMP/$MV"
SCR=0; "${KB[@]}" scrapers "$TMP/$MV" "$FILMS" "$SERIES" "$TMP/regl-metadata.themoviedb.org.python.xml" "$TMP/regl-metadata.tvshows.themoviedb.org.python.xml" --simuler || SCR=$?
if [[ $SCR == 10 ]]; then
  kodi_arreter
  rssh "cat '$UD/profiles/home/Database/$MV'" </dev/null > "$TMP/$MV"
  "${KB[@]}" scrapers "$TMP/$MV" "$FILMS" "$SERIES" "$TMP/regl-metadata.themoviedb.org.python.xml" "$TMP/regl-metadata.tvshows.themoviedb.org.python.xml"
  rssh "cat > '$UD/profiles/home/Database/$MV.kit-new' && mv '$UD/profiles/home/Database/$MV.kit-new' '$UD/profiles/home/Database/$MV'" < "$TMP/$MV"
  rssh "cat '$UD/profiles/home/Database/$MV'" </dev/null > "$TMP/verif-$MV"
  "${KB[@]}" scrapers "$TMP/verif-$MV" "$FILMS" "$SERIES" "$TMP/regl-metadata.themoviedb.org.python.xml" "$TMP/regl-metadata.tvshows.themoviedb.org.python.xml" --simuler \
    || die "vérification des scrapers : écart après écriture"
  kodi_demarrer
  "${KB[@]}" attendre "$URL" "$TMP/conf.json.auth" 240
elif [[ $SCR != 0 ]]; then
  die "configuration des scrapers impossible (code $SCR)"
fi

# ------------------------------------------------------------------ 9. activation et auto-contrôle
etape "9. Activation des add-ons et auto-contrôle"
"${KB[@]}" activer "$URL" "$TMP/conf.json.auth" "$TMP/addons.txt" | tail -3
rpc Addons.ExecuteAddon '{"addonid":"script.skinvariables","params":["action=buildtemplate","force=True"]}' >/dev/null 2>&1 \
  && info "modèles de l'accueil reconstruits (SkinVariables)" || info "reconstruction des modèles de l'accueil : à la prochaine ouverture du skin"
PROF=$(cfg KODI_PROFIL_PRINCIPAL home)
python3 -I - "$TMP/addons.txt" "$G/generer.json" "$PROF" "$TMP/attendus.json" <<'PY'
import json, sys
g = json.load(open(sys.argv[2]))
json.dump({"profil": sys.argv[3], "profils": [sys.argv[3]] + (["Enfants"] if g["enfants"] else []),
           "addons": [a.strip() for a in open(sys.argv[1]) if a.strip()], "sources": [g["films"], g["series"]],
           "scanner": True, "attente_scan": 240}, open(sys.argv[4], "w"))
PY
CTRL=0; "${KB[@]}" controle "$URL" "$TMP/conf.json.auth" "$TMP/attendus.json" || CTRL=$?
echo
if [[ $CTRL == 0 ]]; then
  echo "Installation terminée et contrôlée. Sur le téléviseur : l'accueil Arctic Fuse 3 en français, rangées Films et Séries."
else
  echo "Installation posée, mais l'auto-contrôle signale des points à revoir (ci-dessus). Voir LISEZMOI, « Si ça échoue »."
fi
echo "Retour à l'état d'origine à tout moment : $0 --retour     Journal : $JOURNAL"
exit $CTRL
