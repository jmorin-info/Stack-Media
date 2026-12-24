#!/usr/bin/env python3
"""bilan-rattrapage.py (socle-20261224, constat 12 de la revue du 24/12) : messages utiles restés invisibles, repris dans le bilan du matin.

Le bilan du matin (scripts/bilan-matin.py) ne relit que la nuit (21:00 -> 07:30). Trois choses utiles lui échappaient :
  1. une ÉCHÉANCE annoncée de jour sur le sujet muet (« … expire dans 4 j (28/12/2026) », alerte de 09:00) ;
  2. les annonces de nouvelles versions d'images (Diun, contrôle de 10:00, encore publiées sur le sujet du téléphone) ;
  3. un fournisseur de sous-titres suspendu par Bazarr (config/bazarr/config/throttled_providers.dat), sans aucun message.
Ce script les écrit en lignes courtes dans un fichier d'état que le bilan lit (« À voir sans urgence ») ; il est lancé juste avant le bilan
(ExecStartPre= du drop-in media-bilan-matin.service.d/30-rattrapage-socle-20261224.conf).

usage : bilan-rattrapage.py --simuler     affiche les lignes, n'écrit rien
        bilan-rattrapage.py --appliquer   écrit /var/lib/media-bilan-matin/rattrapage.json (lu par le bilan pendant 20 h)
        bilan-rattrapage.py --retour      retire ce fichier (le bilan redevient comme avant)
Lecture seule partout ailleurs : cache de ntfy (local), fichier de Bazarr. Aucune notification, aucun secret affiché."""
import datetime, importlib.util, json, os, re, sys, time

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
SORTIE = os.environ.get("BILAN_RATTRAPAGE", "/var/lib/media-bilan-matin/rattrapage.json")
BAZARR_SUSPENDUS = os.environ.get("BAZARR_SUSPENDUS", PILE + "/config/bazarr/config/throttled_providers.dat")
ECHEANCE = re.compile(r"expir|[ée]ch[ée]ance", re.I)
VERSION = "Nouvelle version : "


def bilan():
    spec = importlib.util.spec_from_file_location("bilan_matin", os.path.join(PILE, "scripts", "bilan-matin.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def fenetre_jour(maintenant):
    """Journée de la veille non couverte par le bilan : 07:30 -> 21:00 (heures du bilan lues dans bilan-matin.py)."""
    B = bilan()
    hier = datetime.datetime.fromtimestamp(maintenant).date() - datetime.timedelta(days=1)
    h1, m1 = (int(x) for x in B.HEURE_BILAN.split(":"))
    h2, m2 = (int(x) for x in B.DEBUT_NUIT.split(":"))
    debut = datetime.datetime.combine(hier, datetime.time(h1, m1)).timestamp()
    fin = datetime.datetime.combine(hier, datetime.time(h2, m2)).timestamp()
    return debut, fin


def lignes_messages(messages):
    """messages ntfy (déjà dépliés) -> lignes : échéances, puis versions d'images (une ligne)."""
    out, vus, versions = [], set(), []
    for m in messages:
        titre = (m.get("title") or "").strip()
        texte = (m.get("message") or "").strip()
        if titre.startswith(VERSION):
            v = re.sub(r"^.*/", "", titre[len(VERSION):]).strip()
            if v and v not in versions:
                versions.append(v)
            continue
        if ECHEANCE.search(titre) or ECHEANCE.search(texte[:200]):
            quoi = re.sub(r"^(Alerte|Alertes?)\s*:\s*", "", titre if ECHEANCE.search(titre) else texte.splitlines()[0])[:120]
            if quoi in vus:
                continue
            vus.add(quoi)
            out.append("échéance signalée hier à %s : %s" % (time.strftime("%H:%M", time.localtime(m.get("time", 0))), quoi))
    if versions:
        out.append("%s (%s)" % ("nouvelle version d'image" if len(versions) == 1 else "nouvelles versions d'images",
                                ", ".join(versions[:3]) + (" et %d autre%s" % (len(versions) - 3, "s" if len(versions) > 4 else "") if len(versions) > 3 else "")))
    return out


def fournisseurs_suspendus(chemin=BAZARR_SUSPENDUS, maintenant=None):
    """Nombre de fournisseurs de sous-titres suspendus par Bazarr dans les dernières 24 h (fin de suspension future ou récente).
    Le fichier est un dict Python écrit par Bazarr : {'nom': ('Erreur', datetime.datetime(...), '12 hours')} ; seules les dates sont lues."""
    maintenant = maintenant or time.time()
    try:
        brut = open(chemin, encoding="utf-8").read()
    except OSError:
        return 0
    n = 0
    for g in re.finditer(r"datetime\.datetime\(([\d,\s]+)\)", brut):
        try:
            parts = [int(x) for x in g.group(1).split(",") if x.strip()]
            fin = datetime.datetime(*parts[:6]).timestamp()
        except (ValueError, TypeError):
            continue
        if fin > maintenant - 24 * 3600:
            n += 1
    return n


def calculer(maintenant=None, messages=None):
    maintenant = maintenant or time.time()
    erreurs = []
    if messages is None:
        try:
            B = bilan()
            debut, fin = fenetre_jour(maintenant)
            messages = B.deplier(B.ntfy_messages(debut, fin))
        except Exception as e:
            erreurs.append("ntfy : %s" % type(e).__name__)
            messages = []
    lignes = lignes_messages(messages)
    if fournisseurs_suspendus(maintenant=maintenant):
        lignes.append("un fournisseur de sous-titres est suspendu")
    return {"quand": int(maintenant), "quand_fr": time.strftime("%d/%m/%Y %H:%M", time.localtime(maintenant)), "lignes": lignes[:5], "erreurs": erreurs}


def main(a):
    mode = a[0] if a else ""
    if mode == "--retour":
        try:
            os.remove(SORTIE)
            print("retiré :", SORTIE)
        except FileNotFoundError:
            print("rien à retirer")
        return 0
    if mode not in ("--simuler", "--appliquer"):
        print("usage : bilan-rattrapage.py --simuler | --appliquer | --retour", file=sys.stderr)
        return 2
    r = calculer()
    for l in r["lignes"]:
        print("•", l)
    if not r["lignes"]:
        print("(rien à rattraper)")
    for e in r["erreurs"]:
        print("lecture impossible :", e)
    if mode == "--appliquer":
        os.makedirs(os.path.dirname(SORTIE), exist_ok=True)
        tmp = SORTIE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
        os.replace(tmp, SORTIE)
        print("écrit :", SORTIE)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
