#!/usr/bin/env python3
"""bilan-profils.py : bilan du matin et notifications PAR PROFIL du foyer (chantier bilan-profils-20261224) : rejeu, mise en place, retour.

  --simuler [--jours AAAAMMJJ,…] [--direct]
        Rejoue le bilan du matin de chaque profil adulte pour les journées données (par défaut 22, 23 et 24/12/2026), à partir des
        journées figées de plan/tests/bilan-profils-20261224/ (aucune lecture de la station), ou en relisant la station (--direct).
        Les points « déjà signalés » s'enchaînent d'un jour à l'autre comme en vrai. Puis compte, par personne et par jour, les
        notifications qui auraient sonné (cache ntfy copié, lu en lecture seule). N'envoie rien, n'écrit rien.
  --appliquer [--abonne PROFIL] [--desabonne PROFIL] [--page]
        Pose les droits ntfy des sujets par profil (media-<profil> : écriture pour le compte des scripts, lecture seule pour un compte
        ntfy du même nom que le profil s'il existe), écrit l'état config/bilan-profils.json et retire l'interrupteur.
        --abonne : déclare que le téléphone de ce profil est abonné à son sujet (ses « nouvel épisode » y sonnent ; pour
        l'administrateur, le bilan quitte le sujet commun). Sans --abonne, rien ne change sur le sujet commun.
        --page : écrit aussi une copie de l'état dans les données de la page Mes demandes (config/demandes/data/bilan-profils.json),
        pour que la page adresse « Disponible » au demandeur. À ne faire qu'avec l'accord de qui tient la page (voir le rapport) ;
        une fois la copie créée, --appliquer et --retour la tiennent à jour.
  --retour      Pose l'interrupteur config/bilan-profils.off : bilan unique sur le sujet commun et notifications communes, comme avant.
                Affiche les commandes de restauration complète (fichiers, droits ntfy).
Aucune notification n'est envoyée par ce script. Aucune requête vers la box ni la TV. Aucun secret lu en clair ni affiché.
"""
import collections, datetime, importlib.util, json, os, shutil, subprocess, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import lib_commun as lc   # noqa: E402
import nuit_calme as nc   # noqa: E402

PILE = lc.RACINE
ETAT = os.path.join(PILE, "config", "bilan-profils.json")
INTERRUPTEUR = os.path.join(PILE, "config", "bilan-profils.off")
SAUVEGARDE = "/var/lib/autre-service/sauvegardes/bilan-profils-20261224"
JEUX = os.path.join(PILE, "plan", "tests", "bilan-profils-20261224")
COPIE_PAGE = os.path.join(PILE, "config", "demandes", "data", "bilan-profils.json")   # vue par le conteneur de la page : /data/bilan-profils.json
COMPTE_SCRIPTS = "jmorin"            # compte ntfy du jeton des scripts (comme notifs-politique.py)
ADMIN = "parent"
JOURS_DEFAUT = "20261222,20261223,20261224"


def charger(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, os.path.join(ICI, fichier))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def sh(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return p.returncode, (p.stdout + p.stderr).strip()


def etat_lire():
    try:
        with open(ETAT, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def etat_modele(adultes, ancien):
    """État voulu : un sujet media-<profil> par profil adulte ; les déclarations « abonne » déjà faites sont gardées."""
    avant = ancien.get("profils") or {}
    return {"version": 1, "actif": True, "commun": lc.env("NTFY_TOPIC", "media"), "admin": ADMIN,
            "profils": {p: {"sujet": "media-" + p, "abonne": bool((avant.get(p) or {}).get("abonne"))} for p in adultes}}


# ---------------------------------------------------------------------------------------------------------------- rejeu
def journee(bm, jour, direct):
    """Faits d'une journée : figés (plan/tests/…) ou relus sur la station (--direct)."""
    if direct:
        debut, fin = bm.fenetre(jour)
        return bm.collecter(debut, fin), "relue sur la station"
    f = os.path.join(JEUX, "jeu-%s.json" % jour)
    with open(f, encoding="utf-8") as h:
        return bm.defiger(json.load(h)), "figée (%s)" % os.path.relpath(f, PILE)


def sonneries(jours, etat):
    """Par jour et par personne : notifications qui auraient sonné (priorité 3 ou plus) avec la politique et l'adressage par profil,
    si chacun était abonné à son sujet. Source : cache ntfy (72 h), lecture seule ; profils lus maintenant."""
    np_ = charger("notifs_politique", "notifs-politique.py")
    argv = list(sys.argv)
    rs = np_.rejouer(np_.lire_caches([np_.CACHE]), True)
    sys.argv = argv
    foyer = lc.foyer_lire()
    tel, out = lc.env("NTFY_TOPIC", "media"), collections.defaultdict(lambda: collections.Counter())
    for r in rs:
        j = time.strftime("%Y%m%d", time.localtime(r["m"]["time"]))
        if j not in jours or r["topic"] != tel or r["priorite"] < 3:
            continue
        qui = []
        if r["regle"] in ("nouvel-episode", "disponible", "mise à jour de série") or (r["m"]["title"] or "") == "Disponible":
            objs = lc.objets(r["titre"], r["texte"]) or lc.objets(r["m"]["title"], r["m"]["message"])
            nom = next(iter(objs)).split(":")[1] if objs else ""
            genre = "tv" if any(o.startswith("e:") for o in objs) else "movie"
            qui = lc.foyer_destinataires(foyer, genre, None, nom, etat.get("admin") or ADMIN)
        for p in qui or [etat.get("admin") or ADMIN]:
            out[j][p] += 1
    return out


def simuler(a):
    jours = (a[a.index("--jours") + 1] if "--jours" in a else JOURS_DEFAUT).split(",")
    direct = "--direct" in a
    bm = charger("bilan_matin", "bilan-matin.py")
    etat = nc.profils_notifs() or etat_modele([ADMIN, "camille"], {})
    sujets = {p["sujet"]: pid for pid, p in etat["profils"].items()}
    memoire = {}
    for jour in jours:
        try:
            d, source = journee(bm, jour, direct)
        except (OSError, ValueError) as e:
            print("\n##### %s/%s : journée indisponible (%s)" % (jour[6:], jour[4:6], type(e).__name__))
            continue
        d["memoire"] = memoire
        print("\n##### Bilan du %s/%s/%s, journée %s ; fenêtre %s -> %s" % (
            jour[6:], jour[4:6], jour[:4], source, time.strftime("%d/%m %H:%M", time.localtime(d["debut"])), time.strftime("%d/%m %H:%M", time.localtime(d["fin"]))))
        if d.get("erreurs"):
            print("(lectures manquantes : %s)" % ", ".join(d["erreurs"]))
        for p in bm.adultes(d, etat):
            b = bm.composer_profil(d, p["id"], etat.get("admin") or ADMIN, sujets)
            print("\n--- %s (sujet %s) : %s [sans son, %d lignes]\n%s" % (p["nom"], etat["profils"].get(p["id"], {}).get("sujet", "commun"), b["titre"],
                                                                        len(b["texte"].splitlines()), b["texte"]))
            if b.get("memoire") is not None:
                memoire = b["memoire"]
            if datetime.datetime.fromtimestamp(d["fin"]).weekday() == 6:
                s = bm.composer_semaine(d, p["id"], b, [])
                print("\n--- %s, bilan de la semaine : %s\n%s" % (p["nom"], s["titre"], s["texte"]))
    try:
        so = sonneries(jours, etat)
        print("\n##### Notifications qui sonnent, par jour et par personne (politique + adressage, chacun abonné à son sujet)")
        for j in jours:
            print("%s/%s : %s" % (j[6:], j[4:6], ", ".join("%s %d" % (p, n) for p, n in sorted(so[j].items())) or "aucune"))
    except Exception as e:
        print("\n(compte des sonneries impossible : %s)" % type(e).__name__)
    print("\n(simulation : rien envoyé, rien écrit)")
    return 0


# ---------------------------------------------------------------------------------------------------------------- mise en place
def appliquer(a):
    if not os.path.isdir(SAUVEGARDE):
        print("copie datée absente (%s) : rien n'est fait" % SAUVEGARDE)
        return 1
    try:
        adultes = [p["id"] for p in lc.foyer_lire(demandes=False)["profils"] if not p["enfant"]]
    except Exception as e:
        adultes = sorted((etat_lire().get("profils") or {}).keys())
        print("profils illisibles sur la page (%s) : profils déjà connus gardés (%s)" % (type(e).__name__, ", ".join(adultes) or "aucun"))
        if not adultes:
            return 1
    etat = etat_modele(adultes, etat_lire())
    for option, valeur in (("--abonne", True), ("--desabonne", False)):
        for i, x in enumerate(a):
            if x == option and i + 1 < len(a):
                if a[i + 1] not in etat["profils"]:
                    print("profil inconnu ou enfant : %s (profils adultes : %s)" % (a[i + 1], ", ".join(adultes)))
                    return 2
                etat["profils"][a[i + 1]]["abonne"] = valeur
    if not os.path.exists(SAUVEGARDE + "/ntfy/auth.db.avant"):
        os.makedirs(SAUVEGARDE + "/ntfy", exist_ok=True)
        shutil.copy2(PILE + "/config/ntfy/auth.db", SAUVEGARDE + "/ntfy/auth.db.avant")
    c, droits = sh("docker", "exec", "media-ntfy", "ntfy", "access")
    if c != 0:
        print("ntfy : liste des droits illisible : rien n'est fait")
        return 1
    comptes = {l.split()[1] for l in droits.splitlines() if l.startswith("user ") and len(l.split()) > 1}
    erreurs = 0
    for pid, p in etat["profils"].items():
        for compte, droit, mot in ((COMPTE_SCRIPTS, "rw", "read-write"), (pid, "ro", "read-only")):
            if compte not in comptes:
                if compte == pid:
                    print("ntfy : pas de compte « %s » (à créer par jmorin pour le téléphone, voir plan/NTFY-ABONNEMENT.md)" % compte)
                continue
            bloc = droits.split("user %s " % compte, 1)[1].split("\nuser ", 1)[0] if ("user %s " % compte) in droits else ""
            if ("%s access to topic %s\n" % (mot, p["sujet"])) in bloc + "\n" or (compte == COMPTE_SCRIPTS == pid and "read-write access to topic %s\n" % p["sujet"] in bloc + "\n"):
                print("ntfy : %s a déjà le droit %s sur %s" % (compte, droit, p["sujet"]))
                continue
            if compte == pid == COMPTE_SCRIPTS:
                continue
            c, _ = sh("docker", "exec", "media-ntfy", "ntfy", "access", compte, p["sujet"], droit)
            erreurs += 0 if c == 0 else 1
            print("ntfy : %s en %s sur %s : %s" % (compte, "lecture-écriture" if droit == "rw" else "lecture seule", p["sujet"], "fait" if c == 0 else "ÉCHEC"))
    # écrit sur place (pas de remplacement de fichier) : un montage du fichier dans un conteneur resterait valable
    for cible in [ETAT] + ([COPIE_PAGE] if "--page" in a or os.path.exists(COPIE_PAGE) else []):
        with open(cible, "w", encoding="utf-8") as f:
            json.dump(etat, f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.chmod(cible, 0o644)
        if cible == COPIE_PAGE:
            print("copie pour la page : %s" % COPIE_PAGE)
    if os.path.exists(INTERRUPTEUR):
        os.remove(INTERRUPTEUR)
    print("état : %s écrit ; interrupteur %s absent (bilans par profil actifs)" % (ETAT, INTERRUPTEUR))
    for pid, p in etat["profils"].items():
        print("  %s : sujet %s, %s" % (pid, p["sujet"], "téléphone déclaré abonné" if p["abonne"] else "pas encore déclaré abonné (ses notifications restent sur le sujet commun)"))
    if not etat["profils"].get(ADMIN, {}).get("abonne"):
        print("  sujet commun « %s » : garde le bilan de l'administrateur tant que « %s » n'est pas déclaré abonné" % (etat["commun"], ADMIN))
    return 1 if erreurs else 0


def retour():
    open(INTERRUPTEUR, "w").close()
    if os.path.exists(COPIE_PAGE):       # la page ne voit pas l'interrupteur : sa copie de l'état est éteinte ("actif": false)
        with open(COPIE_PAGE, "w", encoding="utf-8") as f:
            json.dump(dict(etat_lire(), actif=False), f, ensure_ascii=False, indent=1)
        print("copie de la page éteinte (%s)" % COPIE_PAGE)
    print("interrupteur posé (%s) : dès le prochain passage, bilan unique sur le sujet commun et notifications communes, comme avant" % INTERRUPTEUR)
    print("Reprendre les bilans par profil : python3 -I %s/bilan-profils.py --appliquer" % ICI)
    print("Restauration complète des fichiers (si voulue) :\n  S=%s/scripts ; cd %s/scripts && cp $S/{lib_commun.py,nuit_calme.py,bilan-matin.py,notifs-politique.py} . "
          "&& cp $S/tests/tout-lancer.py tests/   (ou git revert du commit bilan-profils-20261224)" % (SAUVEGARDE, PILE))
    for pid, p in (etat_lire().get("profils") or {}).items():
        print("  droits ntfy (facultatif) : docker exec media-ntfy ntfy access --reset %s %s" % (COMPTE_SCRIPTS, p.get("sujet")))
    return 0


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : bilan-profils.py --simuler [--jours AAAAMMJJ,…] [--direct] | --appliquer [--abonne PROFIL] [--desabonne PROFIL] [--page] | --retour", file=sys.stderr)
        return 2
    return simuler(a) if a[0] == "--simuler" else (appliquer(a) if a[0] == "--appliquer" else retour())


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
