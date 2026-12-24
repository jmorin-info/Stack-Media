#!/usr/bin/env bash
# Essais de mettre-a-jour.sh / etiquettes.sh (audit H7) : versions étiquetées et signées, sans réseau ni dépôt public.
# Tout se passe dans un dossier temporaire : faux dépôt « public » local, clés SSH jetables, faux /var/lib/media-kit.
# Seuls les chemins de refus et la simulation sont joués (aucune sauvegarde, aucune installation réelle).
# Usage : sudo bash tests/test-etiquettes.sh
set -euo pipefail
ICI=$(cd "$(dirname "$0")/.." && pwd)
W=$(mktemp -d /tmp/test-etiquettes.XXXXXX); trap 'rm -rf "$W"' EXIT
NOK=0; ok() { echo "  [OK] $*"; }; ko() { echo "  [KO] $*"; NOK=$((NOK+1)); }
verif() { local d=$1; shift; if "$@"; then ok "$d"; else ko "$d"; fi; }
G=(git -c user.name=essai -c user.email=essai@exemple.invalid -c init.defaultBranch=main -c advice.detachedHead=false)

ssh-keygen -q -t ed25519 -N "" -C "" -f "$W/cle-autorisee"
ssh-keygen -q -t ed25519 -N "" -C "" -f "$W/cle-pirate"
signer() { "${G[@]}" -C "$W/travail" -c gpg.format=ssh -c user.signingkey="$1" tag -s -m "$3" "$2"; }

# faux dépôt public : une version de départ signée
git init -q --bare "$W/public.git"
"${G[@]}" init -q "$W/travail"; mkdir -p "$W/travail/installation/serveur"
echo "v1" > "$W/travail/compose.yaml"; "${G[@]}" -C "$W/travail" add -A; "${G[@]}" -C "$W/travail" commit -qm v1
signer "$W/cle-autorisee" kit-v2026.12.20 "Version de départ"
"${G[@]}" -C "$W/travail" remote add origin "$W/public.git"; "${G[@]}" -C "$W/travail" push -q origin main --tags

# faux /var/lib/media-kit : copie de référence à kit-v2026.12.20, kit installé avec la clé autorisée
E=$W/etat; mkdir -p "$E/kit"
"${G[@]}" clone -q --depth 1 --branch kit-v2026.12.20 "file://$W/public.git" "$E/source"
echo kit-v2026.12.20 > "$E/etiquette.txt"
cp "$ICI/mettre-a-jour.sh" "$ICI/etiquettes.sh" "$E/kit/"
printf '#!/bin/sh\necho INSTALLATEUR-APPELE\n' > "$E/kit/installer.sh"; chmod 755 "$E/kit/"*.sh
echo "SOURCE_REF=" > "$E/kit/maison.env"
printf 'publication-kit namespaces="git" %s\n' "$(cut -d' ' -f1,2 "$W/cle-autorisee.pub")" > "$E/kit/signataires-autorises"
export MEDIA_KIT_ETAT=$E MEDIA_KIT_VERROU=$W/verrou
maj() { local rc=0; setsid -w bash "$E/kit/mettre-a-jour.sh" "$@" < /dev/null > "$W/sortie.txt" 2>&1 || rc=$?; echo "$rc"; }
tete() { git -C "$E/source" rev-parse HEAD; }
T0=$(tete)
nouvelle() {   # $1 = contenu de compose.yaml, $2 = étiquette, $3 = clé (vide : annotée non signée ; « legere » : étiquette légère)
  echo "$1" > "$W/travail/compose.yaml"; "${G[@]}" -C "$W/travail" commit -qam "$1"
  case "${3:-}" in "") "${G[@]}" -C "$W/travail" tag -a -m "non signée" "$2" ;; legere) "${G[@]}" -C "$W/travail" tag "$2" ;; *) signer "$3" "$2" "Notes : $1" ;; esac
  "${G[@]}" -C "$W/travail" push -q origin main "refs/tags/$2"
}

echo "### 1. version signée par la clé autorisée : simulation"
nouvelle v2 kit-v2026.12.24 "$W/cle-autorisee"
rc=$(maj --simuler)
verif "code 0 (rc=$rc)" test "$rc" = 0
verif "signature vérifiée" grep -q "signature de kit-v2026.12.24 vérifiée" "$W/sortie.txt"
verif "notes de version affichées" grep -q "Notes : v2" "$W/sortie.txt"
verif "fichiers qui changent affichés" grep -q "compose.yaml" "$W/sortie.txt"
verif "rien n'a changé" test "$(tete)" = "$T0"

echo "### 2. --appliquer sans terminal et sans --oui : confirmation impossible, refus"
rc=$(maj --appliquer)
verif "refus (rc=$rc)" test "$rc" = 1
verif "message clair" grep -q "confirmation impossible sans terminal" "$W/sortie.txt"
verif "installateur NON appelé" bash -c "! grep -q INSTALLATEUR-APPELE '$W/sortie.txt'"
verif "rien n'a changé" test "$(tete)" = "$T0"

echo "### 3. version plus récente signée par une clé NON autorisée"
nouvelle v3 kit-v2026.12.25 "$W/cle-pirate"
rc=$(maj --simuler)
verif "refus (rc=$rc)" test "$rc" = 1
verif "message « pas une clé autorisée »" grep -q "n'est PAS celle d'une clé autorisée" "$W/sortie.txt"
verif "rien n'a changé" test "$(tete)" = "$T0"

echo "### 4. étiquette annotée NON signée"
nouvelle v4 kit-v2026.12.26 ""
rc=$(maj --simuler); verif "refus (rc=$rc)" test "$rc" = 1; verif "message « pas signée »" grep -q "n'est pas signée" "$W/sortie.txt"

echo "### 5. étiquette légère"
nouvelle v5 kit-v2026.12.27 legere
rc=$(maj --simuler); verif "refus (rc=$rc)" test "$rc" = 1; verif "message « pas annotée »" grep -q "n'est pas annotée" "$W/sortie.txt"

echo "### 6. étiquette déplacée après coup (même nom, autre contenu, même clé autorisée)"
nouvelle v6 kit-v2026.12.28 "$W/cle-autorisee"
rc=$(maj --simuler); verif "première lecture acceptée (rc=$rc)" test "$rc" = 0
"${G[@]}" -C "$W/travail" tag -d kit-v2026.12.28 >/dev/null; echo v6bis > "$W/travail/compose.yaml"; "${G[@]}" -C "$W/travail" commit -qam v6bis
signer "$W/cle-autorisee" kit-v2026.12.28 "déplacée"; "${G[@]}" -C "$W/travail" push -q -f origin main "refs/tags/kit-v2026.12.28"
rc=$(maj --simuler); verif "refus (rc=$rc)" test "$rc" = 1; verif "message « déplacée »" grep -q "déplacée" "$W/sortie.txt"

echo "### 7. version plus ANCIENNE que celle en place"
echo kit-v2026.12.31 > "$E/etiquette.txt"
rc=$(maj --simuler); verif "refus (rc=$rc)" test "$rc" = 1; verif "message « plus ancienne »" grep -q "plus ancienne que la version en place" "$W/sortie.txt"
echo kit-v2026.12.20 > "$E/etiquette.txt"

echo "### 8. SOURCE_REF : branche refusée, version figée acceptée"
echo "SOURCE_REF=dev" > "$E/kit/maison.env"
rc=$(maj --simuler); verif "SOURCE_REF=dev refusé (rc=$rc)" test "$rc" = 2
echo "SOURCE_REF=kit-v2026.12.24" > "$E/kit/maison.env"
rc=$(maj --simuler); verif "SOURCE_REF=kit-v2026.12.24 accepté (rc=$rc)" test "$rc" = 0
verif "c'est bien la version figée" grep -q "version figée par SOURCE_REF : kit-v2026.12.24" "$W/sortie.txt"

echo "### 9. aucune clé autorisée dans le kit installé"
echo "SOURCE_REF=kit-v2026.12.24" > "$E/kit/maison.env"; grep '^#' "$ICI/signataires-autorises" > "$E/kit/signataires-autorises" || true
git -C "$E/source" tag -d kit-v2026.12.24 >/dev/null
rc=$(maj --simuler); verif "refus (rc=$rc)" test "$rc" = 1; verif "message « aucune clé »" grep -q "aucune clé de publication autorisée" "$W/sortie.txt"

echo "### 10. sans sudo : message en français"
cp -r "$E/kit" "$W/kit-lisible"; chmod -R a+rX "$W/kit-lisible"; chmod a+rx "$W"
rc=0; (cd /tmp && runuser -u nobody -- bash "$W/kit-lisible/mettre-a-jour.sh" --simuler) > "$W/sortie.txt" 2>&1 || rc=$?
verif "refus (rc=$rc)" test "$rc" = 2; verif "message « sudo »" grep -q "avec « sudo » devant" "$W/sortie.txt"

echo
if (( NOK == 0 )); then echo "TOUS LES ESSAIS SONT PASSÉS"; else echo "$NOK ESSAI(S) EN ÉCHEC"; fi
exit "$NOK"
