# -*- coding: utf-8 -*-
"""intel_commun : outils communs du chantier intelligence-20261224 (stdlib seule, aucun réseau, aucun secret).

Règles tenues ici pour tous les scripts du dossier :
  - LECTURE SEULE de tout ce qui n'est pas à nous ; les seules écritures vont sous SORTIE (config/demandes/data/intelligence, lue par la page)
    et ETAT (/var/lib/media-intelligence, mémoire interne) ;
  - écriture atomique (fichier temporaire puis os.replace) : jamais d'open(f, 'w') sur un fichier qu'on vient de relire ;
  - bases SQLite ouvertes en lecture seule (mode=ro) ;
  - variables d'environnement pour les essais : INTEL_RACINE, INTEL_SORTIE, INTEL_ETAT, INTEL_MAINTENANT (epoch figé).
"""
import datetime, json, os, re, sqlite3, time, unicodedata

RACINE = os.environ.get("INTEL_RACINE", "/srv/media-stack")
SORTIE = os.environ.get("INTEL_SORTIE", os.path.join(RACINE, "config/demandes/data/intelligence"))
ETAT = os.environ.get("INTEL_ETAT", "/var/lib/media-intelligence")
DATA = os.path.join(RACINE, "config/demandes/data")
REGLAGES = os.path.join(RACINE, "config/intelligence/reglages.json")
MEDIA_UID, MEDIA_GID = 985, 966          # compte « media » du conteneur de la page : nos sorties doivent lui rester lisibles


def maintenant():
    v = os.environ.get("INTEL_MAINTENANT")
    return float(v) if v else time.time()


def lire_json(chemin, defaut=None):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def lire_jsonl(chemin, limite=None):
    out = []
    try:
        with open(chemin, encoding="utf-8") as f:
            for l in f:
                l = l.strip()
                if not l:
                    continue
                try:
                    out.append(json.loads(l))
                except ValueError:
                    continue
    except OSError:
        return []
    return out[-limite:] if limite else out


def _chown_media(chemin):
    if os.environ.get("INTEL_SANS_CHOWN"):
        return
    try:
        if os.geteuid() == 0 and chemin.startswith(SORTIE):
            os.chown(chemin, MEDIA_UID, MEDIA_GID)
    except OSError:
        pass


def ecrire_json(chemin, donnees, indent=1):
    """Écriture atomique ; dossiers créés en 755 ; fichiers en 644 (la page lit sous le compte media)."""
    d = os.path.dirname(chemin)
    if not os.path.isdir(d):
        manquants = []
        x = d
        while x and not os.path.isdir(x):
            manquants.append(x)
            x = os.path.dirname(x)
        os.makedirs(d, mode=0o755, exist_ok=True)
        for x in manquants:                       # chaque dossier créé appartient à media (pas seulement le dernier)
            _chown_media(x)
    tmp = "%s.tmp-%d" % (chemin, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(donnees, f, ensure_ascii=False, indent=indent, sort_keys=False)
        f.write("\n")
    os.chmod(tmp, 0o644)
    _chown_media(tmp)
    os.replace(tmp, chemin)


def ajouter_jsonl(chemin, objets, garder=5000):
    """Ajout en fin de fichier ; au-delà de `garder` lignes, réécriture atomique des dernières seulement."""
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "a", encoding="utf-8") as f:
        for o in objets:
            f.write(json.dumps(o, ensure_ascii=False) + "\n")
    lignes = lire_jsonl(chemin)
    if len(lignes) > garder:
        tmp = chemin + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for o in lignes[-garder:]:
                f.write(json.dumps(o, ensure_ascii=False) + "\n")
        os.replace(tmp, chemin)


def sqlite_ro(chemin):
    """Connexion en lecture seule (immutable non utilisé : les bases changent pendant la lecture, on préfère mode=ro)."""
    c = sqlite3.connect("file:%s?mode=ro" % chemin, uri=True, timeout=5)
    c.row_factory = sqlite3.Row
    return c


def norm(s):
    """Texte comparable : minuscules, sans accents, sans ponctuation, espaces simples."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def jour_fr(t, heure=False):
    d = datetime.datetime.fromtimestamp(t)
    return d.strftime("%d/%m %H:%M") if heure else d.strftime("%d/%m")


def date_iso(t):
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")


def epoch(s):
    """'2026-12-24 19:37:39', '2026-12-24T19:37:39Z', '2026-12-24' ou epoch -> epoch (heure locale ; Z = UTC)."""
    if s is None or s == "":
        return None
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s).strip()
    try:
        if s.endswith("Z"):
            return datetime.datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp()
        s2 = s.replace("T", " ")
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.datetime.strptime(s2[:len(datetime.datetime(2000, 1, 1).strftime(fmt))], fmt).timestamp()
            except ValueError:
                continue
    except ValueError:
        return None
    return None


def reglages():
    """config/intelligence/reglages.json (absent : valeurs par défaut du code de chaque script)."""
    return lire_json(REGLAGES, {}) or {}


def profils():
    """Profils de la page (data/profils/profils.json) ; repli : Parent seul."""
    p = lire_json(os.path.join(DATA, "profils/profils.json"), {}) or {}
    L = [x for x in p.get("profils") or [] if isinstance(x, dict) and x.get("id")]
    return L or [{"id": "parent", "nom": "Parent", "enfant": False}]


def pluriel(n, mot, mots=None):
    return "%d %s" % (n, mot if n == 1 else (mots or mot + "s"))


def et(noms, n=3):
    noms = [str(x) for x in noms if x]
    if not noms:
        return ""
    if len(noms) > n:
        return ", ".join(noms[:n]) + " et %d autre%s" % (len(noms) - n, "s" if len(noms) - n > 1 else "")
    return noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]
