#!/usr/bin/env bash
# mettre-a-jour.sh : fait passer la maison à la dernière publication de la pile (dépôt public), en gardant
# ses réglages (maison.env), ses secrets (secrets/) et les données des applications (config/*).
#
#   sudo ./mettre-a-jour.sh --simuler     montre ce qui changerait (nouvelle version, notes, fichiers modifiés) ; ne change rien
#   sudo ./mettre-a-jour.sh --appliquer   montre la même chose, DEMANDE CONFIRMATION, puis : sauvegarde chiffrée « avant », nouvelle
#                                         version, migrations, réinstallation idempotente, auto-contrôle ; échec : retour automatique
#   sudo ./mettre-a-jour.sh --retour      revient à la version d'avant la dernière mise à jour (fichiers ET données des applications)
# Option : --oui (avec --appliquer) répond « oui » à la confirmation (usage sans terminal).
#
# Versions (audit H7, 23/12/2026) : seules les ÉTIQUETTES publiées kit-v* sont installées, jamais la branche main. Une étiquette
# est refusée si elle n'est pas signée par une clé de signataires-autorises (copie DÉJÀ installée), si elle a été déplacée, ou si
# elle est plus ancienne que la version en place. SOURCE_REF=kit-v… dans maison.env fige une version précise.
#
# Le script travaille dans /var/lib/media-kit (copie du kit et copie de référence du dépôt). Journal : /var/lib/media-kit/journal/.
# Migrations : chaque fichier installation/serveur/migrations/NNN-*.sh de la NOUVELLE version est joué une seule fois
# (après la pose, avant le redémarrage), avec --appliquer ; la liste des migrations faites est dans /var/lib/media-kit/migrations-faites.
set -euo pipefail
export LC_ALL=C.UTF-8
ETAT=${MEDIA_KIT_ETAT:-/var/lib/media-kit}   # MEDIA_KIT_ETAT : essais seulement (tests/test-etiquettes.sh)
SOURCE=$ETAT/source
KIT=$ETAT/kit
PILE=/srv/media-stack
MODE=${1:-}
case "$MODE" in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler | --appliquer [--oui] | --retour" >&2; exit 2;; esac
OUI=0; [[ ${2:-} == --oui ]] && OUI=1
[[ $(id -u) == 0 ]] || { echo "Il faut lancer cette commande avec « sudo » devant : sudo $0 $*" >&2; exit 2; }
[[ -d $SOURCE/.git && -f $KIT/installer.sh ]] || { echo "installation du kit introuvable ($SOURCE, $KIT) : installer d'abord avec installer.sh --appliquer" >&2; exit 2; }
mkdir -p -m 700 "$ETAT/journal"
exec > >(tee -a "$ETAT/journal/$(date +%Y%m%d-%H%M%S)-maj${MODE#-}.log") 2>&1
exec 8>"${MEDIA_KIT_VERROU:-/run/lock/media-kit.lock}"; flock -n 8 || { echo "une installation ou une mise à jour est déjà en cours" >&2; exit 1; }
export MEDIA_KIT_VERROU_TENU=1   # l'installateur appelé plus bas ne reprend pas le verrou
t() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

[[ -f $KIT/etiquettes.sh ]] || { echo "kit incomplet : $KIT/etiquettes.sh manquant (réinstaller : sudo ./installer.sh --appliquer depuis un kit récent)" >&2; exit 2; }
# shellcheck source=etiquettes.sh
. "$KIT/etiquettes.sh"
REF=$(sed -n 's/^SOURCE_REF=//p' "$KIT/maison.env" 2>/dev/null | tail -1)
case "$REF" in ""|main|derniere) REF="" ;; kit-v*) ;;
  *) echo "SOURCE_REF=$REF (maison.env) : seules les versions publiées kit-v… sont acceptées ; laisser vide pour suivre la dernière" >&2; exit 2 ;; esac
AVANT=$(git -C "$SOURCE" rev-parse HEAD)
ETQ_AVANT=$(cat "$ETAT/etiquette.txt" 2>/dev/null || true)

restaurer_donnees() {   # $1 = archive chiffrée faite juste avant la mise à jour
  local a=$1 g d; g=$(mktemp -d); d=$(mktemp -d -p /var/tmp); chmod 700 "$g" "$d"
  t "arrêt de la pile et restauration des données des applications depuis $(basename "$a")"
  # minuteries suspendues pendant la restauration (l'installateur les relance, étape 15) : une tâche partie pile arrêtée
  # finissait « en échec » et l'auto-contrôle refusait alors le retour (essai du 23/12 : media-repli-series)
  systemctl stop 'media-*.timer' 'media-*.path' 2>/dev/null || true
  systemctl stop media-stack.service
  GNUPGHOME=$g gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$PILE/secrets/sauvegarde-config.cle" -d "$a" | zstd -dcq | tar -xpf - -C "$d" --numeric-owner
  rsync -a --delete "$d/srv/media-stack/config/" "$PILE/config/"
  rsync -a "$d/srv/media-stack/secrets/" "$PILE/secrets/"
  rm -rf "$g" "$d"
}

if [[ $MODE == --retour ]]; then
  [[ -f $ETAT/maj-precedente.txt ]] || { echo "aucune mise à jour à défaire"; exit 1; }
  read -r PREC ARCH PREC_ETQ < "$ETAT/maj-precedente.txt"
  t "retour à la version ${PREC:0:12} (actuelle ${AVANT:0:12})"
  git -C "$SOURCE" fetch -q --depth 1 origin "$PREC" 2>/dev/null || true
  git -C "$SOURCE" reset -q --hard "$PREC"
  # le kit revient lui aussi à sa version d'avant (sinon le NOUVEAU kit réinstallerait l'ANCIENNE pile)
  for f in installer.sh kit.py mettre-a-jour.sh diagnostic.sh etiquettes.sh; do
    [[ ! -f $SOURCE/installation/serveur/$f ]] || install -m 755 "$SOURCE/installation/serveur/$f" "$KIT/$f"; done
  # signataires-autorises n'est PAS ramené en arrière : une clé retirée par une version récente le reste
  [[ -f $ARCH ]] && restaurer_donnees "$ARCH" || t "ATTENTION : archive d'avant introuvable : seules les versions des fichiers et des images reviennent"
  "$KIT/installer.sh" --appliquer
  if [[ -n ${PREC_ETQ:-} && $PREC_ETQ != - ]]; then echo "$PREC_ETQ" > "$ETAT/etiquette.txt"; else rm -f "$ETAT/etiquette.txt"; fi
  rm -f "$ETAT/maj-precedente.txt"
  t "retour terminé"; exit 0
fi

DEPOT=$(git -C "$SOURCE" remote get-url origin)
if [[ -z $REF ]]; then
  t "recherche de la dernière version publiée (étiquettes kit-v…)"
  rc=0; ETQ=$(etq_derniere "$DEPOT") || rc=$?
  (( rc == 0 )) || { t "ÉCHEC : dépôt injoignable ($DEPOT) : vérifier la connexion Internet, puis relancer"; exit 1; }
  [[ -n $ETQ ]] || { t "aucune version publiée (aucune étiquette kit-v…) : rien à installer"; exit 0; }
else
  ETQ=$REF; t "version figée par SOURCE_REF : $ETQ"
fi
if [[ $ETQ == "$ETQ_AVANT" ]]; then t "déjà à jour ($ETQ)"; exit 0; fi
etq_plus_recente "$ETQ" "$ETQ_AVANT" || { t "REFUS : $ETQ est plus ancienne que la version en place ($ETQ_AVANT). Pour revenir en arrière : --retour"; exit 1; }
etq_recuperer "$SOURCE" "$ETQ" || { t "REFUS : rien n'a été changé"; exit 1; }
etq_verifier "$SOURCE" "$ETQ" "$KIT/signataires-autorises" || { t "REFUS : version non vérifiée, rien n'a été changé"; exit 1; }
t "signature de $ETQ vérifiée (clé autorisée)"
APRES=$(git -C "$SOURCE" rev-parse "refs/tags/$ETQ^{commit}")
if [[ $APRES == "$AVANT" ]]; then echo "$ETQ" > "$ETAT/etiquette.txt"; t "déjà à jour (${AVANT:0:12}, étiquette $ETQ)"; exit 0; fi
echo; t "nouvelle version : ${ETQ_AVANT:-${AVANT:0:12}} -> $ETQ (${APRES:0:12})"
echo "   Notes de version :"
git -C "$SOURCE" tag -l --format='%(contents:subject)%0a%(contents:body)' "$ETQ" | sed '/-----BEGIN SSH SIGNATURE-----/,$d' | sed 's/^/      /' | head -30
echo "   Fichiers qui changent :"
git -C "$SOURCE" diff --stat "$AVANT" "$APRES" 2>/dev/null | tail -25 | sed 's/^/      /' || echo "      (liste indisponible)"
if git -C "$SOURCE" diff --name-only "$AVANT" "$APRES" 2>/dev/null | grep -q '^compose.yaml$'; then
  t "compose.yaml change : nouvelles images possibles (téléchargement de quelques centaines de Mo à quelques Go)"; fi
[[ $MODE == --simuler ]] && { t "simulation : rien n'a été changé. Pour installer : sudo $0 --appliquer"; exit 0; }
if (( ! OUI )); then
  [[ -r /dev/tty ]] && { : < /dev/tty; } 2>/dev/null || { t "REFUS : confirmation impossible sans terminal (ajouter --oui pour confirmer d'avance)"; exit 1; }
  printf '\nInstaller %s ? Une sauvegarde est faite avant, et --retour reste possible. Taper « oui » puis Entrée : ' "$ETQ" > /dev/tty
  read -r rep < /dev/tty || rep=""
  [[ ${rep,,} == oui ]] || { t "abandon demandé : rien n'a été changé"; exit 0; }
fi

t "sauvegarde chiffrée « avant » (configurations et bases des applications)"
systemctl start media-sauvegarde.service
ARCH=$(ls -1t /var/lib/media-sauvegardes/media-config-*.tar.zst.gpg | head -1)
cp -p "$ARCH" "$ETAT/avant-maj-$(date +%Y%m%d-%H%M%S).tar.zst.gpg"; ARCH=$(ls -1t "$ETAT"/avant-maj-*.gpg | head -1)
ls -1t "$ETAT"/avant-maj-*.gpg | tail -n +4 | xargs -r rm -f   # 3 gardées
echo "$AVANT $ARCH ${ETQ_AVANT:--}" > "$ETAT/maj-precedente.txt"

git -C "$SOURCE" reset -q --hard "$APRES"
echo "$ETQ" > "$ETAT/etiquette.txt"
# le kit se met à jour lui-même s'il est publié avec la pile (installation/serveur/ du dépôt)
if [[ -f $SOURCE/installation/serveur/installer.sh ]]; then
  for f in installer.sh kit.py mettre-a-jour.sh diagnostic.sh etiquettes.sh; do [[ ! -f $SOURCE/installation/serveur/$f ]] || install -m 755 "$SOURCE/installation/serveur/$f" "$KIT/$f"; done
  # nouvelle liste de clés : adoptée seulement parce que la version qui l'apporte vient d'être vérifiée avec l'ancienne
  [[ ! -s $SOURCE/installation/serveur/signataires-autorises ]] || install -m 644 "$SOURCE/installation/serveur/signataires-autorises" "$KIT/signataires-autorises"
  t "kit d'installation mis à jour depuis la nouvelle version"
fi
# migrations de la nouvelle version, une seule fois chacune
touch "$ETAT/migrations-faites"
for m in "$SOURCE"/installation/serveur/migrations/[0-9][0-9][0-9]-*.sh; do
  [[ -f $m ]] || continue; n=$(basename "$m")
  grep -qx "$n" "$ETAT/migrations-faites" && continue
  t "migration $n"; bash "$m" --appliquer && echo "$n" >> "$ETAT/migrations-faites" || { t "migration $n en ÉCHEC : retour"; exec "$0" --retour; }
done
t "réinstallation idempotente (pose, configuration, images, redémarrage, réglages par API, minuteries, auto-contrôle)"
if "$KIT/installer.sh" --appliquer; then
  t "mise à jour réussie (${APRES:0:12}). Retour possible : sudo $0 --retour"
else
  t "l'installation ou l'auto-contrôle a échoué : retour automatique à ${AVANT:0:12}"
  exec "$0" --retour
fi
