# -*- coding: utf-8 -*-
"""invites : profils invités temporaires (v1.0.2, lot foyer ; stdlib seule, horloge injectée : tout `maintenant` est un epoch en secondes).
Un invité a une date de fin, des permissions réduites (permissions.CLASSES['invite']) et N'INFLUENCE NI les goûts NI les « vus » des autres :
influence(...) sert de garde aux modules qui écrivent (gouts.construire_profils, vus, notes, gestes).
Expiré = ARCHIVÉ, jamais supprimé : la fiche passe de « profils » à « archives » avec « archive_le » ; rien n'est effacé, même une entrée illisible
(elle est archivée telle quelle dans {"illisible": …}). Un registre dont le JSON est illisible n'est JAMAIS réécrit (création refusée, rien d'actif).
Lecture défensive : une entrée est ACTIVE si c'est un dict, id texte, création et fin numériques et finies, création <= maintenant, et
maintenant < min(fin, création + DUREE_MAX) (« fin plafonnée »). Trois états : actif ; EN ATTENTE (création dans le futur d'au plus 24 h, fin plafonnée pas passée :
horloge qui a reculé, inactif mais PAS archivé, il redevient actif quand l'horloge est juste) ; expiré (fin plafonnée passée, entrée illisible, fin infinie ou texte,
création à plus de 24 h dans le futur = traitée comme illisible), seul état archivé.
Écritures sous verrou fcntl.flock (lecture-modification-écriture) et fichier temporaire unique.
Aucun code : garde-fou d'usage, pas une sécurité (voir permissions.py)."""
import contextlib, fcntl, json, math, os, re, tempfile

ID_OK = re.compile(r"^inv-[a-z0-9-]{2,20}$")
DUREE_MAX = 30 * 86400           # au plus 30 jours
FICHIER = "invites.json"


def _lire(dossier):
    """-> (registre, sain). sain=False : fichier présent mais illisible (ne rien réécrire). Absent = registre vide sain."""
    chemin = os.path.join(dossier, FICHIER)
    if not os.path.exists(chemin):
        return {"version": 1, "profils": [], "archives": []}, True
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("profils"), list) and isinstance(d.get("archives"), list):
            return d, True
    except (OSError, ValueError):
        pass
    return {"version": 1, "profils": [], "archives": []}, False


def _ecrire(dossier, d):
    os.makedirs(dossier, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=FICHIER + ".", suffix=".tmp", dir=dossier)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(dossier, FICHIER))
    except BaseException:
        try:
            os.unlink(tmp)          # écriture ratée (disque plein, valeur non sérialisable) : aucun temporaire laissé
        except OSError:
            pass
        raise


@contextlib.contextmanager
def _verrou(dossier):
    os.makedirs(dossier, exist_ok=True)
    with open(os.path.join(dossier, FICHIER + ".lock"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _id(x):
    return x["id"] if isinstance(x, dict) and isinstance(x.get("id"), str) else None


AVANCE_MAX = 24 * 3600           # création plus de 24 h dans le futur : traitée comme illisible


def _etat(x, maintenant):
    """-> « actif » | « attente » | « expire »."""
    if not (_num(maintenant) and isinstance(x, dict) and isinstance(x.get("id"), str) and _num(x.get("fin")) and _num(x.get("cree"))):
        return "expire"
    if maintenant >= min(x["fin"], x["cree"] + DUREE_MAX):
        return "expire"
    if x["cree"] <= maintenant:
        return "actif"
    return "attente" if x["cree"] - maintenant <= AVANCE_MAX else "expire"


def _vivant(x, maintenant):
    return _etat(x, maintenant) == "actif"


def creer(dossier, ident, nom, fin, maintenant, filtre="parent"):
    """-> (ok, message). `fin` : epoch futur, au plus DUREE_MAX. `filtre` : « parent » ou « enfants ». Identifiant déjà pris (actif ou archivé) : refusé."""
    ident = (ident or "").strip().lower()
    if not ID_OK.match(ident):
        return False, "Identifiant d'invité invalide (inv-…)."
    if filtre not in ("parent", "enfants"):
        return False, "Filtre inconnu."
    if not _num(maintenant) or not _num(fin) or not (maintenant < fin <= maintenant + DUREE_MAX):
        return False, "La fin doit être dans le futur et dans les %d jours." % (DUREE_MAX // 86400)
    with _verrou(dossier):
        d, sain = _lire(dossier)
        if not sain:
            return False, "Registre des invités illisible : rien n'est écrit."
        if any(_id(x) == ident for x in d["profils"] + d["archives"]):
            return False, "Cet invité existe déjà."
        d["profils"].append({"id": ident, "nom": (nom or "").strip()[:24] or "Invité", "cree": maintenant, "fin": fin, "filtre": filtre})
        _ecrire(dossier, d)
    return True, "ok"


def archiver_expires(dossier, maintenant):
    """Déplace les invités expirés ou illisibles vers « archives ». Idempotent, ne supprime rien. -> ids archivés (None pour une entrée illisible)."""
    if not _num(maintenant):
        return []
    with _verrou(dossier):
        d, sain = _lire(dossier)
        if not sain:
            return []
        vieux = [x for x in d["profils"] if _etat(x, maintenant) == "expire"]
        if not vieux:
            return []
        d["profils"] = [x for x in d["profils"] if _etat(x, maintenant) != "expire"]
        d["archives"] += [dict(x, archive_le=maintenant) if isinstance(x, dict) else {"illisible": x, "archive_le": maintenant} for x in vieux]
        _ecrire(dossier, d)
    return [_id(x) for x in vieux]


def actifs(dossier, maintenant):
    """-> {id: fiche} des invités vivants à cet instant (sans écrire : l'expiration est vraie avant l'archivage)."""
    d, sain = _lire(dossier)
    return {x["id"]: x for x in d["profils"] if _vivant(x, maintenant)} if sain else {}


def est_invite(dossier, profil, maintenant):
    return (profil or "").strip().lower() in actifs(dossier, maintenant)


def influence(dossier, profil, maintenant):
    """Vrai si les gestes de ce profil peuvent nourrir les goûts et les « vus » du foyer. Invité actif, expiré ou archivé : jamais (préfixe inv-)."""
    p = (profil or "").strip().lower()
    return not (p.startswith("inv-") or est_invite(dossier, p, maintenant))


def archives(dossier):
    return list(_lire(dossier)[0]["archives"])
