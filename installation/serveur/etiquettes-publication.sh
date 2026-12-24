# etiquettes-publication.sh : côté MAINTENEUR, création des étiquettes signées kit-vAAAA.MM.JJ[.N] (kit-signature-20261224).
# Bibliothèque lue par le script de publication de la copie publique, APRÈS etiquettes.sh (dont elle réutilise etq_signataires_valides,
# etq_plus_recente et etq_verifier : l'étiquette est vérifiée exactement comme mettre-a-jour.sh la vérifiera chez l'autre maison).
# Une maison qui installe le kit n'en a pas besoin. Essais : tests/test-publication-etiquette.sh.
# Règles : une étiquette n'est jamais déplacée ni réutilisée (pas de « tag -f », pas de « push --force » sur une étiquette) ;
# l'identité de l'étiquette est l'adresse « noreply » de GitHub, jamais une adresse réelle. Rien n'est affiché de la clé privée.

EP_NOM=jmorin-info
EP_ADRESSE=jmorin-info@users.noreply.github.com
EP_FORME='^kit-v[0-9]{4}\.[0-9]{2}\.[0-9]{2}(\.[0-9]+)?$'

# ep_noms : sur l'entrée, des lignes « …refs/tags/NOM » ou « NOM » ; en sortie, les noms d'étiquettes kit-v… bien formés, une fois chacun
ep_noms() { sed -e 's#.*refs/tags/##' -e 's#\^{}$##' | grep -E "$EP_FORME" | sort -uV; }

# ep_nom_libre BASE : BASE = kit-vAAAA.MM.JJ ; entrée = étiquettes existantes (ep_noms). Affiche BASE si libre, sinon BASE.N (N = plus grand + 1).
ep_nom_libre() {
  local base=$1 e max=-1 motif
  motif="^${base//./\\.}\\.([0-9]+)$"
  while IFS= read -r e; do
    if [[ $e == "$base" ]]; then
      if (( max < 0 )); then max=0; fi
    elif [[ $e =~ $motif ]]; then
      if (( 10#${BASH_REMATCH[1]} > max )); then max=$((10#${BASH_REMATCH[1]})); fi
    fi
  done
  if (( max < 0 )); then echo "$base"; else echo "$base.$((max + 1))"; fi
}

# ep_cle_autorisee CLE SIGNATAIRES : vrai si la clé privée CLE (600) signe un essai que SIGNATAIRES accepte (espace « git »).
# Codes : 4 pas de clé / aucune clé autorisée, 5 la clé ne signe pas, 6 la clé n'est pas dans SIGNATAIRES.
ep_cle_autorisee() {
  local cle=$1 sig=$2 t p rc=0
  [[ -f $cle ]] || { echo "clé de signature introuvable : $cle" >&2; return 4; }
  [[ $(stat -c %a "$cle") == 600 ]] || { echo "clé de signature $cle : droits $(stat -c %a "$cle") (600 attendus)" >&2; return 4; }
  etq_signataires_valides "$sig" || { echo "aucune clé autorisée dans $sig" >&2; return 4; }
  t=$(mktemp -d); printf 'essai de signature kit\n' > "$t/m"
  if ! ssh-keygen -q -Y sign -n git -f "$cle" "$t/m" >/dev/null 2>&1; then
    echo "la clé $cle ne sait pas signer (clé abîmée ou protégée par une phrase de passe)" >&2; rc=5
  else
    p=$(ssh-keygen -Y find-principals -s "$t/m.sig" -f "$sig" 2>/dev/null | head -1 || true)
    if [[ -z $p ]] || ! ssh-keygen -Y verify -f "$sig" -I "$p" -n git -s "$t/m.sig" < "$t/m" >/dev/null 2>&1; then
      echo "la clé $cle n'est PAS autorisée par $sig" >&2; rc=6
    fi
  fi
  rm -rf "$t"; return $rc
}

# ep_empreinte CLE : empreinte SHA256 de la partie publique (jamais la clé privée)
ep_empreinte() { ssh-keygen -y -f "$1" 2>/dev/null | ssh-keygen -lf - 2>/dev/null | awk '{print $2}'; }

# ep_creer GITDIR NOM CLE MESSAGE : étiquette annotée signée sur HEAD. Refuse un nom existant (jamais de -f).
ep_creer() {
  local d=$1 e=$2 cle=$3 msg=$4
  [[ $e =~ $EP_FORME ]] || { echo "nom d'étiquette invalide : $e" >&2; return 2; }
  if git -C "$d" rev-parse -q --verify "refs/tags/$e" >/dev/null; then echo "l'étiquette $e existe déjà : jamais réutilisée" >&2; return 3; fi
  printf '%s\n' "$msg" | git -C "$d" -c gpg.format=ssh -c user.signingkey="$cle" -c user.name="$EP_NOM" -c user.email="$EP_ADRESSE" \
    tag -s -F - "$e" >/dev/null
}

# ep_controler GITDIR NOM SIGNATAIRES : signature acceptée par SIGNATAIRES (etq_verifier) ET identité « noreply » du signataire
ep_controler() {
  local d=$1 e=$2 s=$3 qui
  etq_verifier "$d" "$e" "$s" || return $?
  qui=$(git -C "$d" for-each-ref --format='%(taggeremail)' "refs/tags/$e")
  [[ $qui == "<$EP_ADRESSE>" ]] || { echo "l'étiquette $e porte l'identité $qui au lieu de l'adresse noreply : refus" >&2; return 7; }
}
