#!/usr/bin/env bash
# Essais de la publication des versions signées (kit-signature-20261224), sans réseau ni GitHub.
#   Partie A (partout) : etiquettes-publication.sh avec des clés jetables (nom libre, clé autorisée ou non, création, contrôle).
#   Partie B (machine du mainteneur seulement : script de publication et clé présents) : le VRAI script de publication en mode
#     essai, vers un dépôt nu jetable (faux « origin ») et une copie jetable ; puis mettre-a-jour.sh accepte l'étiquette créée,
#     refuse une étiquette signée par une autre clé. La vraie copie publique et GitHub ne sont jamais touchés (contrôlé à la fin).
# Usage : sudo bash tests/test-publication-etiquette.sh
set -euo pipefail
ICI=$(cd "$(dirname "$0")/.." && pwd)
W=$(mktemp -d /tmp/test-publication-etiquette.XXXXXX); trap 'rm -rf "$W"' EXIT
NOK=0; ok() { echo "  [OK] $*"; }; ko() { echo "  [KO] $*"; NOK=$((NOK+1)); }
verif() { local d=$1; shift; if "$@"; then ok "$d"; else ko "$d"; fi; }
G=(git -c user.name=essai -c user.email=essai@exemple.invalid -c init.defaultBranch=main -c advice.detachedHead=false)
# shellcheck source=../etiquettes.sh
. "$ICI/etiquettes.sh"
# shellcheck source=../etiquettes-publication.sh
. "$ICI/etiquettes-publication.sh"

ssh-keygen -q -t ed25519 -N "" -C "" -f "$W/cle-autorisee"; rm -f "$W/cle-autorisee.pub"
ssh-keygen -q -t ed25519 -N "" -C "" -f "$W/cle-pirate"; rm -f "$W/cle-pirate.pub"
printf '# essai\npublication-kit namespaces="git" %s\n' "$(ssh-keygen -y -f "$W/cle-autorisee")" > "$W/signataires"
echo "# aucune clé" > "$W/signataires-vide"

echo "### A1. nom libre de l'étiquette du jour"
verif "aucune étiquette : nom du jour" test "$(printf '' | ep_nom_libre kit-v2026.12.24)" = kit-v2026.12.24
verif "celle du jour existe : .1" test "$(printf 'kit-v2026.12.24\n' | ep_nom_libre kit-v2026.12.24)" = kit-v2026.12.24.1
verif "jour, .1 et .3 existent : .4" test "$(printf 'kit-v2026.12.24\nkit-v2026.12.24.1\nkit-v2026.12.24.3\nkit-v2026.12.23.9\n' | ep_nom_libre kit-v2026.12.24)" = kit-v2026.12.24.4
verif "noms distants (ls-remote) compris" test "$(printf 'abc\trefs/tags/kit-v2026.12.24\nabc\trefs/tags/autre\n' | ep_noms | ep_nom_libre kit-v2026.12.24)" = kit-v2026.12.24.1

echo "### A2. clé de signature autorisée ou non"
rc=0; ep_cle_autorisee "$W/cle-autorisee" "$W/signataires" 2>/dev/null || rc=$?; verif "clé autorisée acceptée (rc=$rc)" test "$rc" = 0
rc=0; ep_cle_autorisee "$W/cle-pirate" "$W/signataires" 2>/dev/null || rc=$?; verif "autre clé refusée (rc=$rc)" test "$rc" = 6
rc=0; ep_cle_autorisee "$W/cle-autorisee" "$W/signataires-vide" 2>/dev/null || rc=$?; verif "aucune clé autorisée : refus (rc=$rc)" test "$rc" = 4
rc=0; ep_cle_autorisee "$W/absente" "$W/signataires" 2>/dev/null || rc=$?; verif "clé absente : refus (rc=$rc)" test "$rc" = 4
cp -p "$W/cle-autorisee" "$W/cle-ouverte"; chmod 644 "$W/cle-ouverte"
rc=0; ep_cle_autorisee "$W/cle-ouverte" "$W/signataires" 2>/dev/null || rc=$?; verif "clé lisible par tous : refus (rc=$rc)" test "$rc" = 4

echo "### A3. création et contrôle d'une étiquette"
"${G[@]}" init -q "$W/depot"; "${G[@]}" -C "$W/depot" commit -q --allow-empty -m v1
verif "création signée" ep_creer "$W/depot" kit-v2026.12.24 "$W/cle-autorisee" "Notes A3"
verif "contrôle (signature + identité noreply)" ep_controler "$W/depot" kit-v2026.12.24 "$W/signataires"
verif "identité = adresse noreply" test "$(git -C "$W/depot" for-each-ref --format='%(taggeremail)' refs/tags/kit-v2026.12.24)" = "<jmorin-info@users.noreply.github.com>"
rc=0; ep_creer "$W/depot" kit-v2026.12.24 "$W/cle-autorisee" "x" 2>/dev/null || rc=$?; verif "nom déjà pris : jamais réutilisé (rc=$rc)" test "$rc" = 3
rc=0; ep_creer "$W/depot" main "$W/cle-autorisee" "x" 2>/dev/null || rc=$?; verif "nom hors forme kit-v… refusé (rc=$rc)" test "$rc" = 2
ep_creer "$W/depot" kit-v2026.12.24.1 "$W/cle-pirate" "pirate"
rc=0; ep_controler "$W/depot" kit-v2026.12.24.1 "$W/signataires" 2>/dev/null || rc=$?; verif "signée par une autre clé : refus (rc=$rc)" test "$rc" = 6
"${G[@]}" -C "$W/depot" -c gpg.format=ssh -c user.signingkey="$W/cle-autorisee" tag -s -m "autre identité" kit-v2026.12.24.2
rc=0; ep_controler "$W/depot" kit-v2026.12.24.2 "$W/signataires" 2>/dev/null || rc=$?; verif "bonne clé mais adresse réelle : refus (rc=$rc)" test "$rc" = 7

PUB=/srv/media-stack/scripts/publier-github.sh
VRAIE_CLE=/srv/media-stack/secrets/signature-kit.key
if [[ ! -f $PUB || ! -f $VRAIE_CLE || $(id -u) != 0 ]]; then
  echo "### B. sautée : seulement sur la machine du mainteneur, en root (script de publication et clé de signature présents)"
else
  echo "### B. le vrai script de publication, vers un dépôt local jetable"
  VRAIE=/srv/media-stack-publication
  temoin() { { git -C "$VRAIE" rev-parse HEAD 2>/dev/null; git -C "$VRAIE" tag -l 2>/dev/null; } | sha256sum; }
  T_AVANT=$(temoin)
  git init -q --bare -b main "$W/origine.git"
  pub() { local rc=0; env PUBLIER_ESSAI_DEST="$1" PUBLIER_ESSAI_ORIGINE="$W/origine.git" PUBLIER_ESSAI_JOUR=2026.12.24 ${2:+PUBLIER_ESSAI_CLE=$2} \
      bash "$PUB" "$3" < /dev/null > "$W/pub.txt" 2>&1 || rc=$?; echo "$rc"; }
  distantes() { git ls-remote --tags --refs "$W/origine.git" 'kit-v*'; }

  echo "### B1. --simuler : étiquette prévue, rien d'envoyé"
  rc=$(pub "$W/copie" "" --simuler)
  verif "code 0 (rc=$rc)" test "$rc" = 0
  verif "étiquette prévue affichée" grep -q "Étiquette prévue : kit-v2026.12.24 " "$W/pub.txt"
  verif "contrôles existants toujours joués" grep -q "valeurs de secrets contrôlées" "$W/pub.txt"
  verif "rien d'envoyé" test -z "$(distantes)"

  echo "### B2. --simuler avec une clé NON autorisée, puis sans clé"
  rc=$(pub "$W/copie" "$W/cle-pirate" --simuler)
  verif "refus (rc=$rc)" test "$rc" = 1
  verif "message « aucune clé de signature autorisée »" grep -q "BLOQUÉ : aucune clé de signature autorisée" "$W/pub.txt"
  rc=$(pub "$W/copie" "$W/absente" --simuler); verif "sans clé : refus (rc=$rc)" test "$rc" = 1

  echo "### B3. garde-fou : le mode essai ne vise jamais un dépôt distant ni la vraie copie"
  rc=0; PUBLIER_ESSAI_DEST="$W/copie" PUBLIER_ESSAI_ORIGINE="https://exemple.invalid/x.git" bash "$PUB" --simuler > "$W/pub.txt" 2>&1 || rc=$?
  verif "origine distante refusée (rc=$rc)" test "$rc" = 2
  rc=0; PUBLIER_ESSAI_DEST="$VRAIE" PUBLIER_ESSAI_ORIGINE="$W/origine.git" bash "$PUB" --simuler > "$W/pub.txt" 2>&1 || rc=$?
  verif "vraie copie refusée (rc=$rc)" test "$rc" = 2

  echo "### B4. --appliquer : commit, étiquette signée, vérifiée, poussée"
  rc=$(pub "$W/copie" "" --appliquer)
  verif "code 0 (rc=$rc)" test "$rc" = 0
  verif "étiquette créée et vérifiée" grep -q "Étiquette kit-v2026.12.24 créée et vérifiée" "$W/pub.txt"
  verif "étiquette présente sur l'origine" grep -q "refs/tags/kit-v2026.12.24$" <(distantes)
  SHA1=$(git ls-remote "$W/origine.git" refs/tags/kit-v2026.12.24 | cut -f1)
  "${G[@]}" clone -q --branch kit-v2026.12.24 "$W/origine.git" "$W/verif"
  verif "git verify-tag avec les signataires de la copie" git -C "$W/verif" -c gpg.ssh.allowedSignersFile="$W/verif/installation/serveur/signataires-autorises" verify-tag kit-v2026.12.24
  verif "identité de l'étiquette = noreply" test "$(git -C "$W/verif" for-each-ref --format='%(taggeremail)' refs/tags/kit-v2026.12.24)" = "<jmorin-info@users.noreply.github.com>"
  verif "aucune autre adresse dans l'objet étiquette" bash -c "! git -C '$W/verif' cat-file tag kit-v2026.12.24 | grep -E '@' | grep -v 'jmorin-info@users.noreply.github.com'"

  echo "### B5. --appliquer sans changement : aucune nouvelle étiquette"
  rc=$(pub "$W/copie" "" --appliquer)
  verif "code 0 (rc=$rc)" test "$rc" = 0; verif "« rien de nouveau »" grep -q "Rien de nouveau à publier" "$W/pub.txt"
  verif "une seule étiquette en ligne" test "$(distantes | wc -l)" = 1

  echo "### B6. deuxième version le même jour (autre copie) : suffixe .1, la première ne bouge pas"
  rc=$(pub "$W/copie2" "" --appliquer)
  verif "code 0 (rc=$rc)" test "$rc" = 0
  verif "kit-v2026.12.24.1 en ligne" grep -q "refs/tags/kit-v2026.12.24.1$" <(distantes)
  verif "kit-v2026.12.24 inchangée" test "$(git ls-remote "$W/origine.git" refs/tags/kit-v2026.12.24 | cut -f1)" = "$SHA1"

  echo "### B7. mettre-a-jour.sh (signataires de la copie installée) accepte la version publiée"
  E=$W/etat; mkdir -p "$E/kit"
  "${G[@]}" clone -q --depth 1 --branch kit-v2026.12.24 "file://$W/origine.git" "$E/source"
  echo kit-v2026.12.24 > "$E/etiquette.txt"
  cp "$ICI/mettre-a-jour.sh" "$ICI/etiquettes.sh" "$E/kit/"
  printf '#!/bin/sh\necho INSTALLATEUR-APPELE\n' > "$E/kit/installer.sh"; chmod 755 "$E/kit/"*.sh
  echo "SOURCE_REF=" > "$E/kit/maison.env"
  cp "$W/copie/installation/serveur/signataires-autorises" "$E/kit/signataires-autorises"
  maj() { local rc=0; MEDIA_KIT_ETAT=$E MEDIA_KIT_VERROU=$W/verrou setsid -w bash "$E/kit/mettre-a-jour.sh" "$@" < /dev/null > "$W/maj.txt" 2>&1 || rc=$?; echo "$rc"; }
  rc=$(maj --simuler)
  verif "code 0 (rc=$rc)" test "$rc" = 0
  verif "signature vérifiée" grep -q "signature de kit-v2026.12.24.1 vérifiée" "$W/maj.txt"
  verif "notes de version affichées" grep -q "Kit kit-v2026.12.24.1 : publication du" "$W/maj.txt"
  verif "installateur NON appelé (simulation)" bash -c "! grep -q INSTALLATEUR-APPELE '$W/maj.txt'"

  echo "### B8. étiquette plus récente signée par une AUTRE clé : refusée"
  "${G[@]}" clone -q "$W/origine.git" "$W/pirate"
  "${G[@]}" -C "$W/pirate" commit -q --allow-empty -m pirate
  ep_creer "$W/pirate" kit-v2026.12.25 "$W/cle-pirate" "pirate"
  git -C "$W/pirate" push -q origin refs/tags/kit-v2026.12.25
  rc=$(maj --simuler)
  verif "refus (rc=$rc)" test "$rc" = 1
  verif "message « pas une clé autorisée »" grep -q "n'est PAS celle d'une clé autorisée" "$W/maj.txt"

  verif "vraie copie publique intacte (commit et étiquettes)" test "$(temoin)" = "$T_AVANT"
fi

echo
if (( NOK == 0 )); then echo "TOUS LES ESSAIS SONT PASSÉS"; else echo "$NOK ESSAI(S) EN ÉCHEC"; fi
exit "$NOK"
