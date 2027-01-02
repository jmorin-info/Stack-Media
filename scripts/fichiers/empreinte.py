#!/usr/bin/env python3
"""empreinte.py (v102, lot fichiers) : empreinte PARTIELLE d'un fichier vidéo local, indépendante de son nom : taille + sha256 de 3 blocs
d'1 Mio (début, milieu, fin). Sert à retrouver un fichier renommé ou déplacé (il garde la même empreinte) et à rendre au fichier sa
fiche de mesure quand le nom ne la retrouve plus.

Deux empreintes partielles égales disent « PROBABLEMENT le même fichier », jamais « identique » : seule l'empreinte complète
(scripts/trident/doublons-liste.py) prouve l'égalité. Les réponses portent toujours « probable: true ».

Ne lit JAMAIS un lien distant (lien symbolique, /mnt/debrid) : seuls les fichiers réels des disques de la station. LECTURE SEULE des
médias ; seul l'index JSON est écrit, de façon atomique (fichier temporaire puis os.replace).

Passe bornée : au plus --n fichiers (60), --max-mo Mio lus (256), --duree secondes (1800), rien après --jusqua HH:MM. Gardes de
scripts/qualite/dv-cm.py relues AVANT CHAQUE fichier (disques sains, aucun transfert, aucune lecture en cours) : la passe s'efface, sans
erreur, dès qu'une garde refuse.

Usage :
  empreinte.py --simuler [--racine DIR ...] [--n N]      (défaut) plan : fichiers qui seraient lus ; AUCUNE lecture de média, rien d'écrit
  empreinte.py --appliquer [--racine DIR ...] [--n N] [--max-mo M] [--duree S] [--jusqua HH:MM] [--pause S]
  empreinte.py --renommes                                 entrées de l'index dont le fichier a disparu et dont l'empreinte se retrouve ailleurs
  empreinte.py --retrouver CHEMIN                         empreinte de CHEMIN (lecture de 3 Mio) puis fichiers de l'index qui la partagent
Index : config/qualite/empreintes.json (EMPREINTES_INDEX pour les essais). Racines par défaut : EMPREINTES_RACINES (séparées par « : »).
Fichiers vides ou illisibles : enregistrés (taille, date, statut, sans clé) pour ne pas être relus chaque nuit ; taille ou date changées pendant
la lecture : rien enregistré. Index abîmé : mis de côté en « .abime.<date> ».
Codes : 0 fait (ou passage arrêté proprement par une garde), 1 index illisible, 2 usage."""
import datetime, hashlib, importlib.util, json, os, sys, time

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
INDEX = os.environ.get("EMPREINTES_INDEX", PILE + "/config/qualite/empreintes.json")
RACINES = [r for r in os.environ.get("EMPREINTES_RACINES", "/srv/media/trident/Films:/srv/media/trident/Séries:/srv/media/library").split(":") if r]
BLOC = 1 << 20
EXT = (".mkv", ".mp4", ".m4v", ".avi", ".ts", ".m2ts", ".mov", ".wmv", ".webm")
DISTANT = ("/mnt/debrid",)
DEFAUTS = {"n": 60, "max_mo": 256, "duree": 1800, "pause": 0.5}


def est_distant(chemin):
    """Lien symbolique ou chemin résolu sous un montage distant : jamais lu."""
    try:
        r = os.path.realpath(chemin)
        return os.path.islink(chemin) or any(r == d or r.startswith(d + "/") for d in DISTANT)
    except OSError:
        return True


def cle(taille, blocs):
    return "%d:%s" % (taille, hashlib.sha256("".join(blocs).encode()).hexdigest()[:32])


def empreinte(chemin):
    """-> None (lien distant ou chemin absent : rien à dire) ou {'statut', 'taille', 'mtime', ...}.
    statut « ok » : + 'blocs' (3 sha256), 'cle', 'probable': True ; « vide » et « illisible » : à enregistrer tels quels (taille et date) pour ne
    pas les relire chaque nuit ; « change » : taille ou date modifiées PENDANT la lecture, à ne rien enregistrer (fichier en cours d'écriture).
    Lit au plus 3 Mio ; un fichier de 3 Mio ou moins est lu en entier, en trois tiers."""
    if est_distant(chemin):
        return None
    try:
        avant = os.stat(chemin)
    except OSError:
        return None
    r = {"taille": avant.st_size, "mtime": int(avant.st_mtime), "statut": "ok"}
    if avant.st_size <= 0:
        return dict(r, statut="vide")
    taille = avant.st_size
    try:
        with open(chemin, "rb") as f:
            if taille <= 3 * BLOC:
                tiers = -(-taille // 3)
                morceaux = [f.read(tiers) for _ in range(3)]
            else:
                morceaux = []
                for pos in (0, (taille - BLOC) // 2, taille - BLOC):
                    f.seek(pos)
                    morceaux.append(f.read(BLOC))
            try:
                os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)     # ne pas charger le cache disque pour rien
            except (AttributeError, OSError):
                pass
        apres = os.stat(chemin)
    except OSError:
        return dict(r, statut="illisible")
    if (apres.st_size, apres.st_mtime_ns) != (avant.st_size, avant.st_mtime_ns):
        return dict(r, statut="change")
    blocs = [hashlib.sha256(m).hexdigest() for m in morceaux]
    return dict(r, blocs=blocs, cle=cle(taille, blocs), probable=True)


def lire_index(chemin=None, ecriture=False):
    """Index absent : vide. Index illisible ou de forme inattendue : MIS DE CÔTÉ (« .abime.<date> »), jamais écrasé en silence ; on repart
    d'un index vide et on le dit. La mise de côté est une écriture : seulement avec ecriture=True (--appliquer) ; en lecture (--simuler,
    --renommes, --retrouver) l'index reste en place, vide en mémoire, avec un avertissement. Autre erreur d'accès (droits...) : remontée (OSError), rien n'est écrit."""
    chemin = chemin or INDEX
    try:
        brut = open(chemin, encoding="utf-8").read()
    except FileNotFoundError:
        return {"version": 1, "entrees": {}}
    try:
        d = json.loads(brut)
        if isinstance(d, dict) and isinstance(d.get("entrees"), dict):
            return d
    except ValueError:
        pass
    if not ecriture:
        print("index abîmé (lu comme vide, laissé en place) : " + chemin, file=sys.stderr)
        return {"version": 1, "entrees": {}}
    cote = "%s.abime.%s" % (chemin, datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    os.replace(chemin, cote)
    print("index abîmé mis de côté : " + cote, file=sys.stderr)
    return {"version": 1, "entrees": {}}


def ecrire_index(idx, chemin=None):
    """Écriture atomique : fichier temporaire dans le même dossier, fsync, os.replace."""
    chemin = chemin or INDEX
    os.makedirs(os.path.dirname(chemin) or ".", exist_ok=True)
    tmp = "%s.tmp.%d" % (chemin, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, chemin)


def meme_fichier_probable(idx, cle_empreinte, sauf=None):
    """Chemins de l'index qui portent cette empreinte : « probablement le même fichier », jamais une preuve."""
    if not cle_empreinte:
        return []                       # fichiers vides ou illisibles : aucune clé, jamais « le même fichier »
    return sorted(c for c, e in idx["entrees"].items() if e.get("cle") == cle_empreinte and c != sauf)


def renommes(idx, existe=os.path.exists):
    """Entrées dont le fichier a disparu ET dont l'empreinte est portée par un fichier présent d'un autre chemin."""
    out = []
    for c, e in sorted(idx["entrees"].items()):
        if existe(c) or not e.get("cle"):
            continue
        n = [x for x in meme_fichier_probable(idx, e.get("cle"), sauf=c) if existe(x)]
        if n:
            out.append({"ancien": c, "nouveaux": n, "taille": e.get("taille"), "probable": True})
    return out


def fichiers_locaux(racines):
    for r in racines:
        for dossier, sous, noms in os.walk(r):
            sous.sort()
            for n in sorted(noms):
                if n.lower().endswith(EXT):
                    yield os.path.join(dossier, n)


def a_lire(idx, racines, n):
    """Fichiers réels jamais lus (ou dont taille/date ont changé), au plus n. Liens distants ignorés sans lecture."""
    out = []
    for c in fichiers_locaux(racines):
        if est_distant(c):
            continue
        try:
            st = os.stat(c)
        except OSError:
            continue
        e = idx["entrees"].get(c)
        if e and e.get("taille") == st.st_size and e.get("mtime") == int(st.st_mtime):
            continue
        out.append(c)
        if len(out) >= n:
            break
    return out


def charger_gardes():
    """Réutilise les gardes de scripts/qualite/dv-cm.py (nom à tiret : chargement par chemin) -> fonction () -> raison ou None."""
    ici = os.path.dirname(os.path.abspath(__file__))
    chemin = os.path.join(os.path.dirname(ici), "qualite", "dv-cm.py")
    spec = importlib.util.spec_from_file_location("dv_cm_gardes", chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.gardes


def passe(idx, racines, appliquer, gardes, n=DEFAUTS["n"], max_mo=DEFAUTS["max_mo"], duree=DEFAUTS["duree"], jusqua=None,
          pause=DEFAUTS["pause"], maintenant=time.time, dormir=time.sleep):
    """-> {plan, lus, changes, arret}. Sans appliquer : aucune garde, aucune lecture. S'arrête (arret = raison) dès qu'une garde refuse,
    qu'un plafond est atteint ou que l'heure limite est passée ; l'index n'est modifié qu'en mémoire (l'appelant l'écrit)."""
    plan = a_lire(idx, racines, n)
    res = {"plan": plan, "lus": [], "changes": [], "arret": None}
    if not appliquer:
        return res
    debut, lu_mo = maintenant(), 0
    for c in plan:
        if maintenant() - debut > duree:
            res["arret"] = "durée maximale atteinte"; break
        if jusqua and maintenant() >= jusqua:
            res["arret"] = "heure limite passée"; break
        if lu_mo + 3 > max_mo:
            res["arret"] = "plafond de lecture atteint"; break
        raison = gardes()
        if raison:
            res["arret"] = raison; break
        e = empreinte(c)
        lu_mo += 3
        if e is None:
            continue
        if e["statut"] == "change":
            res["changes"].append(c)        # en cours d'écriture : rien d'enregistré, repris à la prochaine passe
            continue
        idx["entrees"][c] = {"taille": e["taille"], "mtime": e["mtime"], "statut": e["statut"], "blocs": e.get("blocs"), "cle": e.get("cle"),
                             "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        res["lus"].append(c)
        dormir(pause)
    return res


def heure_limite(hhmm):
    h, m = (int(x) for x in hhmm.split(":"))
    t = datetime.datetime.now().replace(hour=h, minute=m, second=0, microsecond=0)
    if t.timestamp() <= time.time():
        t += datetime.timedelta(days=1)
    return t.timestamp()


def main(argv):
    opt, racines, mode, i, a = {}, [], "--simuler", 0, list(argv)
    try:
        while i < len(a):
            x = a[i]
            if x in ("--simuler", "--appliquer", "--renommes"):
                mode = x
            elif x in ("--racine", "--n", "--max-mo", "--duree", "--jusqua", "--pause", "--retrouver"):
                i += 1
                if x == "--racine": racines.append(a[i])
                else: opt[x[2:].replace("-", "_")] = a[i]
                if x == "--retrouver": mode = x
            else:
                raise ValueError(x)
            i += 1
        num = lambda k: float(opt.get(k, DEFAUTS[k]))
        n, max_mo, duree, pause = int(num("n")), num("max_mo"), num("duree"), num("pause")
        jusqua = heure_limite(opt["jusqua"]) if opt.get("jusqua") else None
    except (IndexError, ValueError):
        print("usage : empreinte.py [--simuler | --appliquer | --renommes | --retrouver CHEMIN] [--racine DIR] [--n N] [--max-mo M] [--duree S] [--jusqua HH:MM] [--pause S]", file=sys.stderr)
        return 2
    try:
        idx = lire_index(ecriture=(mode == "--appliquer"))
    except OSError as e:
        print("index illisible (%s) : rien fait" % type(e).__name__, file=sys.stderr)
        return 1
    if mode == "--renommes":
        for r in renommes(idx):
            print("%s -> %s (probablement le même fichier)" % (r["ancien"], ", ".join(r["nouveaux"])))
        return 0
    if mode == "--retrouver":
        e = empreinte(opt["retrouver"])
        if not e or e["statut"] != "ok":
            print("fichier absent, distant, vide, illisible ou en cours d'écriture : non lu")
            return 0
        for c in meme_fichier_probable(idx, e["cle"], sauf=opt["retrouver"]):
            print("%s (probablement le même fichier)" % c)
        return 0
    appliquer = mode == "--appliquer"
    if appliquer:
        os.nice(10)
    r = passe(idx, racines or RACINES, appliquer, charger_gardes() if appliquer else None, n=n, max_mo=max_mo, duree=duree, jusqua=jusqua, pause=pause)
    if appliquer:
        ecrire_index(idx)
        print("%d fichier(s) lus%s" % (len(r["lus"]), " ; arrêt : " + r["arret"] if r["arret"] else ""))
    else:
        print("simulation : %d fichier(s) seraient lus, rien lu ni écrit" % len(r["plan"]))
        for c in r["plan"][:20]:
            print("  " + c)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
