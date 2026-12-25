#!/usr/bin/env python3
"""veille-firmware-box.py : veille des firmwares de la box AM6B+ (A-12, chantier home-cinema-v1-20261224). Appelé par bilan-media.sh (bloc veille).

Prévient UNE fois (notification « Box : … », politique des notifications : bilan du matin, jamais sonnante) quand paraît :
  - une version d'avdvplus au-delà de R10 (github.com/avdvplus/Builds, tags « avdvplus_R<n> », n > 10) ;
  - la version FINALE de CoreELEC 22 (github.com/CoreELEC/CoreELEC, tag « 22.x-Piers » sans alpha/beta/rc, prerelease false) ;
  - (chaine-image-20261225, P-1) une version de cpm publiée après A15-HEVC du 27/12/2025 (github.com/cpm-code-2025/xbmc et
    github.com/cpm-code/xbmc ; cpm est la lignée dont avdvplus est le fork : plan/COREELEC-CPM-20261225.md). Information seulement :
    on reste en avdvplus R10 ; un dépôt cpm illisible ne fait pas échouer la veille.
Rien n'est installé ni téléchargé, rien n'est envoyé à la box. Requêtes sortantes : 4 GET vers l'API publique GitHub (sans jeton, sans
aucune information de la maison : seul l'en-tête User-Agent « media-bilan »), au plus UNE FOIS PAR JOUR (jour mémorisé dans l'état) ;
les autres passages du jour réaffichent le dernier résultat sans réseau.

usage : python3 -I veille-firmware-box.py --simuler     contrôle (si pas encore fait aujourd'hui), affiche, n'écrit rien, n'envoie rien
        python3 -I veille-firmware-box.py --appliquer   contrôle, notifie les nouveautés (une fois chacune), mémorise l'état
        python3 -I veille-firmware-box.py --retour      supprime l'état (copie dans /var/lib/autre-service/sauvegardes/home-cinema-v1-20261224/)
Sortie : lignes « LIGNE <texte> » (reprises par bilan-media.sh dans le bilan) ; code 0 sauf usage (2).
État : $VEILLE_FIRMWARE_ETAT (défaut /var/lib/media-bilan/veille-firmware.json, 600). Essais : MEDIA_BILAN_GITHUB (URL de base de l'API).
"""
import datetime, json, os, re, shutil, sys, tempfile, time, urllib.error, urllib.request

GH = os.environ.get("MEDIA_BILAN_GITHUB", "https://api.github.com").rstrip("/")
ETAT = os.environ.get("VEILLE_FIRMWARE_ETAT", "/var/lib/media-bilan/veille-firmware.json")
SAUVEGARDES = "/var/lib/autre-service/sauvegardes/home-cinema-v1-20261224"
AVDV_DEPOT, CE_DEPOT = "avdvplus/Builds", "CoreELEC/CoreELEC"
AVDV_INSTALLEE = 10
RE_AVDV = re.compile(r"^avdvplus_R(\d{1,3})$")
RE_CE22_FINALE = re.compile(r"^22\.\d+(\.\d+)?-Piers$")
RE_TAG = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
CPM_DEPOTS = ("cpm-code-2025/xbmc", "cpm-code/xbmc")
CPM_CONNUE = "2025-12-27"                 # A15-HEVC (pré-version, 21.3) : dernière version cpm connue au 24/12/2026 ; A14 stable du 02/03/2025
RE_TAG_CPM = re.compile(r"^[A-Za-z0-9._-]{1,100}$")      # tags cpm longs (« CoreELEC-Amlogic-ng.arm-21.2-Omega_20250302082815.A14 »)


def lire_etat():
    try:
        with open(ETAT, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def ecrire_etat(d):
    os.makedirs(os.path.dirname(ETAT), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".veille-firmware.", dir=os.path.dirname(ETAT))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, ETAT)


def releases(depot, motif=RE_TAG):
    """Liste [{tag, nom, date, pre}] (sans brouillons, tags sûrs) ; lève OSError / ValueError si le réseau ou la réponse fait défaut."""
    req = urllib.request.Request("%s/repos/%s/releases?per_page=20" % (GH, depot),
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": "media-bilan"})
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.load(r)
    if not isinstance(d, list):
        raise ValueError("réponse inattendue")
    return [{"tag": x.get("tag_name"), "nom": str(x.get("name") or x.get("tag_name"))[:80], "date": (x.get("published_at") or "")[:10],
             "pre": bool(x.get("prerelease"))} for x in d if not x.get("draft") and motif.match(str(x.get("tag_name") or ""))]


def analyser_cpm(par_depot):
    """P-1 : {dépôt: liste de releases ou None (illisible)} -> (nouveautés [(clé, titre, corps)], lignes). Pur (testé hors ligne)."""
    out, lignes, toutes = [], [], []
    for depot, rs in par_depot.items():
        if rs is None:
            lignes.append("cpm (%s) : dépôt illisible aujourd'hui" % depot)
            continue
        toutes += [dict(r, depot=depot) for r in rs]
    if toutes:
        r = sorted(toutes, key=lambda x: x["date"])[-1]
        lignes.append("cpm : dernière version %s du %s (lignée d'avdvplus ; on reste en avdvplus R%d)" % (r["nom"][:60], r["date"] or "?", AVDV_INSTALLEE))
    elif any(v is not None for v in par_depot.values()):
        lignes.append("cpm : aucune version publiée")
    for r in sorted((x for x in toutes if (x["date"] or "") > CPM_CONNUE), key=lambda x: x["date"]):
        out.append(("cpm:%s:%s" % (r["depot"], r["tag"]), "Box : nouvelle version cpm %s" % r["nom"][:50],
                    "cpm a publié %s (%s%s). Pour information : la box reste en avdvplus R%d, qui reprend le travail de cpm ; rien n'est installé. "
                    "Voir plan/COREELEC-CPM-20261225.md. Lien : https://github.com/%s/releases/tag/%s"
                    % (r["nom"][:60], r["date"] or "date inconnue", ", pré-version" if r["pre"] else "", AVDV_INSTALLEE, r["depot"], r["tag"])))
    return out, lignes


def analyser(avdv, ce):
    """-> (nouveautés possibles [(clé, titre, corps)], lignes d'information). Pur (testé hors ligne)."""
    out, lignes = [], []
    nums = sorted(((int(m.group(1)), r) for r in avdv for m in [RE_AVDV.match(r["tag"])] if m), key=lambda x: x[0])
    if nums:
        n, r = nums[-1]
        lignes.append("avdvplus : dernière version R%d du %s%s" % (n, r["date"] or "?", " (installée : R%d)" % AVDV_INSTALLEE if n <= AVDV_INSTALLEE else ""))
    for n, r in nums:
        if n > AVDV_INSTALLEE:
            out.append(("avdvplus_R%d" % n, "Box : nouvelle version avdvplus R%d" % n,
                        "avdvplus R%d est publiée (%s). La box est en R%d : rien n'est installé. Avant tout passage, lire les notes de version et "
                        "le chapitre 05 du dossier home cinéma (plan/home-cinema-20261224/05-AM6B-ET-CHAINE-DE-LECTURE.md). Lien : "
                        "https://github.com/%s/releases/tag/%s" % (n, r["date"] or "date inconnue", AVDV_INSTALLEE, AVDV_DEPOT, r["tag"])))
    finales = [r for r in ce if RE_CE22_FINALE.match(r["tag"]) and not r["pre"]]
    pre22 = [r for r in ce if r["tag"].startswith("22.") and r not in finales]
    if finales:
        r = sorted(finales, key=lambda x: x["date"])[0]
        lignes.append("CoreELEC 22 : version finale %s parue le %s" % (r["tag"], r["date"] or "?"))
        out.append(("coreelec22-finale", "Box : CoreELEC 22 finale publiée",
                    "CoreELEC %s (version finale de CoreELEC 22) est publiée (%s). La box reste en avdvplus R%d : rien n'est installé ; "
                    "avdvplus est un fork de CoreELEC 21, attendre une version avdvplus fondée sur la 22. Lien : https://github.com/%s/releases/tag/%s"
                    % (r["tag"], r["date"] or "date inconnue", AVDV_INSTALLEE, CE_DEPOT, r["tag"])))
    elif pre22:
        r = sorted(pre22, key=lambda x: x["date"])[-1]
        lignes.append("CoreELEC 22 : pas encore de version finale (dernière préversion %s du %s)" % (r["tag"], r["date"] or "?"))
    else:
        lignes.append("CoreELEC 22 : aucune version publiée")
    return out, lignes


def notifier(titre, corps):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lib_commun as lc
    return bool(lc.ntfy(titre, corps, 2, ["package"], categorie="meilleure"))


def passage(appliquer, maintenant=None, envoyer=notifier):
    maintenant = maintenant or time.time()
    jour = datetime.date.fromtimestamp(maintenant).isoformat()
    e = lire_etat()
    if e.get("jour") == jour:
        for l in e.get("lignes") or []:
            print("LIGNE Veille firmware de la box : %s (contrôlé aujourd'hui, pas de nouvelle requête)" % l)
        return 0
    try:
        avdv, ce = releases(AVDV_DEPOT), releases(CE_DEPOT)
    except (OSError, ValueError, urllib.error.URLError) as x:
        print("LIGNE Veille firmware de la box : GitHub injoignable ou réponse illisible (%s), contrôle remis à demain" % type(x).__name__)
        if appliquer:                     # une tentative par jour au plus, même en échec
            e.update(jour=jour, lignes=["dernier contrôle en échec (%s)" % type(x).__name__])
            ecrire_etat(e)
        return 0
    nouv, lignes = analyser(avdv, ce)
    cpm = {}
    for depot in CPM_DEPOTS:                # P-1 : cpm en plus ; un dépôt absent ou illisible n'empêche pas le reste
        try:
            cpm[depot] = releases(depot, RE_TAG_CPM)
        except (OSError, ValueError, urllib.error.URLError):
            cpm[depot] = None
    n2, l2 = analyser_cpm(cpm)
    nouv += n2; lignes += l2
    annoncees = set(e.get("annoncees") or [])
    for cle, titre, corps in nouv:
        if cle in annoncees:
            lignes.append("%s : déjà signalé" % titre[6:])
            continue
        lignes.append("NOUVEAU : %s" % titre[6:])
        if not appliquer:
            print("SIMULATION notification (rien n'est envoyé) : %s | %s" % (titre, corps))
        elif envoyer(titre, corps):
            annoncees.add(cle)
        else:
            lignes.append("%s : envoi en échec, retenté demain" % titre[6:])
    for l in lignes:
        print("LIGNE Veille firmware de la box : %s" % l)
    if appliquer:
        e.update(jour=jour, derniere_ok=int(maintenant), annoncees=sorted(annoncees), lignes=lignes)
        ecrire_etat(e)
    return 0


def main(a):
    if "--retour" in a:
        if os.path.exists(ETAT):
            os.makedirs(SAUVEGARDES, exist_ok=True)
            shutil.copy2(ETAT, "%s/veille-firmware-%s.json" % (SAUVEGARDES, time.strftime("%Y%m%d-%H%M%S")))
            os.remove(ETAT)
            print("état de la veille supprimé (copie dans %s)" % SAUVEGARDES)
        print("pour retirer l'appel du bilan : remettre scripts/bilan-media.sh depuis %s/scripts/bilan-media.sh" % SAUVEGARDES)
        return 0
    if "--appliquer" in a:
        return passage(True)
    if "--simuler" in a:
        return passage(False)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
