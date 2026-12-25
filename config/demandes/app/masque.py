"""pwa-suite-20261224 (lot D) : jamais la clé d'un indexeur (ni aucun paramètre de clé) dans un fichier écrit par la page ni dans une réponse.
Même repère que la station (scripts/qualite/qualite_lib.py, commit 1e14878) : la valeur devient « {secret:?} » ; le travailleur de la station
retrouve la clé par le nom de l'indexeur (clé <INDEXEUR>_API_KEY des secrets), en mémoire seulement. La page n'a pas accès aux secrets."""
import re

PARAM_CLE = re.compile(r'(?i)([?&](?:apikey|api_key|passkey|key|token)=)([^&#"\s]+)')
REPERE = "{secret:?}"


def chaine(s):
    if not isinstance(s, str) or "=" not in s:
        return s
    return PARAM_CLE.sub(lambda m: m.group(1) + (m.group(2) if m.group(2).startswith("{secret:") else REPERE), s)


def masquer(o):
    """Copie de o (dict / liste / chaîne) sans valeur de clé ; le reste à l'identique."""
    if isinstance(o, str):
        return chaine(o)
    if isinstance(o, dict):
        return {k: masquer(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [masquer(v) for v in o]
    return o


def contient_cle(texte):
    """Vrai si le texte porte un paramètre de clé NON masqué (pour les essais)."""
    return any(not m.group(2).startswith("{secret:") for m in PARAM_CLE.finditer(texte or ""))
