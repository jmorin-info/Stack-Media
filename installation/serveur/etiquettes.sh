# etiquettes.sh : versions publiées du kit (étiquettes git signées). Bibliothèque lue par mettre-a-jour.sh et installer.sh (audit H7, 23/12/2026).
#
# Principe :
#   - le kit ne suit plus la branche « main » : il suit la DERNIÈRE ÉTIQUETTE publiée de la forme kit-vAAAA.MM.JJ (ou kit-vAAAA.MM.JJ.N) ;
#   - une étiquette n'est acceptée que si elle est ANNOTÉE et SIGNÉE par une clé SSH listée dans le fichier « signataires-autorises »
#     de la copie du kit DÉJÀ INSTALLÉE (jamais celui de la version téléchargée : une version piégée ne peut pas s'autoriser elle-même) ;
#   - une étiquette déjà connue qui aurait bougé, ou une version plus ancienne que celle installée, est refusée.
# La signature d'une étiquette couvre l'empreinte du commit, donc tout l'arbre des fichiers : aucun fichier de sommes séparé n'est nécessaire.
# Rien ici n'écrit hors du dossier git passé en paramètre.

ETQ_MOTIF='kit-v[0-9]*'

# etq_derniere DEPOT : nom de la dernière étiquette publiée (vide s'il n'y en a aucune). Code 2 si le dépôt est injoignable.
etq_derniere() {
  local liste
  liste=$(git ls-remote --tags --refs "$1" "$ETQ_MOTIF" 2>/dev/null) || return 2
  printf '%s\n' "$liste" | sed -n 's#.*refs/tags/##p' | grep -E '^kit-v[0-9]{4}\.[0-9]{2}\.[0-9]{2}(\.[0-9]+)?$' | sort -V | tail -1
}

# etq_plus_recente A B : vrai si A est strictement plus récente que B (B vide : toujours vrai)
etq_plus_recente() {
  [[ -z $2 ]] && return 0
  [[ $1 != "$2" && $(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -1) == "$1" ]]
}

# etq_signataires_valides FICHIER : vrai si le fichier contient au moins une clé (ligne non vide, hors commentaire)
etq_signataires_valides() {
  [[ -f $1 ]] && grep -qE '^[^#[:space:]].* (ssh-ed25519|ssh-rsa|ecdsa-sha2-[a-z0-9-]+|sk-ssh-ed25519@openssh.com) ' "$1"
}

# etq_recuperer GITDIR ETIQUETTE : rapatrie l'étiquette (objet annoté + commit). Refuse si une étiquette du même nom, déjà connue, a bougé.
etq_recuperer() {
  local d=$1 e=$2 avant=""
  avant=$(git -C "$d" rev-parse -q --verify "refs/tags/$e" 2>/dev/null || true)
  if ! git -C "$d" fetch -q --depth 1 --no-tags origin "refs/tags/$e:refs/tags/$e" 2>/dev/null; then
    if [[ -n $avant ]]; then echo "l'étiquette $e publiée n'est plus celle déjà connue ici (elle a été déplacée) : refus" >&2; return 3; fi
    echo "étiquette $e introuvable ou dépôt injoignable" >&2; return 2
  fi
  local apres; apres=$(git -C "$d" rev-parse "refs/tags/$e")
  [[ -z $avant || $avant == "$apres" ]] || { echo "l'étiquette $e a été déplacée depuis la dernière fois : refus" >&2; return 3; }
}

# etq_verifier GITDIR ETIQUETTE SIGNATAIRES : vrai si l'étiquette est annotée et signée par une clé autorisée. Message en clair sinon.
etq_verifier() {
  local d=$1 e=$2 s=$3 type sortie
  etq_signataires_valides "$s" || { echo "aucune clé de publication autorisée dans $s : impossible de vérifier $e" >&2; return 4; }
  type=$(git -C "$d" cat-file -t "refs/tags/$e" 2>/dev/null || true)
  [[ $type == tag ]] || { echo "l'étiquette $e n'est pas annotée (donc pas signée) : refus" >&2; return 5; }
  git -C "$d" cat-file tag "refs/tags/$e" | grep -q -- '-----BEGIN SSH SIGNATURE-----' \
    || { echo "l'étiquette $e n'est pas signée (ou pas avec une clé SSH) : refus" >&2; return 5; }
  if ! sortie=$(git -C "$d" -c gpg.format=ssh -c gpg.ssh.allowedSignersFile="$s" verify-tag "$e" 2>&1); then
    echo "la signature de $e n'est PAS celle d'une clé autorisée : refus" >&2
    printf '%s\n' "$sortie" | grep -vi 'BEGIN\|END' | sed 's/^/      /' | head -3 >&2
    return 6
  fi
  return 0
}
