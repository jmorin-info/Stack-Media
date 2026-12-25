#!/usr/bin/env python3
"""journal-erreurs-unites.py (environnement-20261225) : journal des ÉCHECS de toutes les unités media-* (et des unités d'essai transitoires),
lisible par le bilan du matin : quoi, quand, combien de fois, cause connue, corrigé ou non.

  --simuler    lit le journal systemd et affiche le relevé (Markdown) ; n'écrit rien
  --appliquer  fusionne avec le relevé précédent (le journal systemd est en mémoire : perdu au redémarrage), écrit
               /var/lib/media-erreurs/erreurs.json (+ erreurs.md lisible) ; 30 jours gardés
  --retour     retire les deux fichiers produits (une copie datée est gardée à côté : erreurs.json.retour-AAAAMMJJ-HHMMSS)
  Options : --jours N (fenêtre lue dans le journal, 2 par défaut) ; --journal FICHIER (lignes JSON de « journalctl -o json », pour les essais) ;
            --etat DOSSIER (au lieu de /var/lib/media-erreurs) ; --causes FICHIER (au lieu de scripts/journal-erreurs-causes.json)

Ce qui compte comme échec : « Failed with result '…' » écrit par systemd pour l'unité (exit-code, timeout, signal, start-limit-hit, core-dump…).
Détail retenu : code de sortie, « start operation timed out », « Failed to set up … » de l'espace de noms, et les 3 dernières lignes
d'erreur du script (sortie d'erreur gardée au niveau notice par 60-journal-erreurs-socle-20261224.conf), masquées (jetons, clés).
État de chaque échec :
  « corrigé »         une cause connue (journal-erreurs-causes.json) couvre l'échec : cause, correction, preuve ;
  « attendu »         échec voulu par un essai (contre-épreuve) ;
  « repassé au vert » l'unité a réussi un passage APRÈS son dernier échec (sans cause écrite) ;
  « unité retirée »   l'unité n'existe plus ;
  « non corrigé »     sinon.
Classes : « tâche » (media-*) ou « essai » (essai-*, banc-*, unités transitoires des séries) ; seules les tâches entrent dans la ligne du bilan.
Lecture seule de systemd (journalctl, systemctl show) ; aucune unité démarrée ni modifiée ; aucun réseau."""
import datetime, json, os, re, subprocess, sys, time

PILE = "/srv/media-stack"
ETAT = "/var/lib/media-erreurs"
CAUSES = PILE + "/scripts/journal-erreurs-causes.json"
GARDE_J = 30
MOTIF_UNITE = re.compile(r"^((?:media|essai|banc|retrait-recharge)-[A-Za-z0-9@._\\-]+\.(?:service|path|timer|socket|mount))$")
ECHEC = re.compile(r"^(?P<u>\S+): Failed with result '(?P<r>[^']+)'")
DETAILS = [(re.compile(r"^(?P<u>\S+): Main process exited, code=(?P<c>\w+), status=(?P<s>\S+)"), lambda m: "%s %s" % (m["c"], m["s"])),
           (re.compile(r"^(?P<u>\S+): (?P<t>start operation timed out|Start request repeated too quickly)"), lambda m: m["t"]),
           (re.compile(r"^(?P<u>\S+): (?P<t>Failed to set up .{0,160}|Failed at step \S+ .{0,80})"), lambda m: m["t"])]
SECRET = re.compile(r"(?i)((?:token|jeton|apikey|api_key|password|mot.de.passe|secret|bearer|authorization)[\"' :=]+)[^\s\"',;&]+")


def unite_suivie(u):
    return bool(u) and bool(MOTIF_UNITE.match(u))


def classe(u):
    return "tache" if u.startswith("media-") else "essai"


def masquer(t):
    return SECRET.sub(r"\1***", t)[:220]


def lire_journal(jours, fichier=None):
    """-> itérable de dict (lignes JSON de journalctl). Seulement les messages de systemd (PID 1 et exécuteur) et la sortie des unités suivies."""
    if fichier:
        with open(fichier, encoding="utf-8") as f:
            for l in f:
                if l.strip():
                    yield json.loads(l)
        return
    depuis = jours if isinstance(jours, str) else "-%dd" % jours
    champs = ["-o", "json", "--no-pager", "-q", "--output-fields", "MESSAGE,UNIT,_SYSTEMD_UNIT,_PID,PRIORITY,__REALTIME_TIMESTAMP"]

    def jctl(args):
        r = subprocess.run(["journalctl", "--since", depuis] + args + champs, capture_output=True, text=True, errors="replace", timeout=240)
        out = []
        for l in r.stdout.splitlines():
            try:
                out.append(json.loads(l))
            except ValueError:
                continue
        return out
    # 1. messages de systemd (PID 1) filtrés par motif côté journal : 0,4 s pour 2 jours (le filtre « -u media-* » coûtait 9 s, tout le journal 14 s)
    lignes = jctl(["_PID=1", "--grep", "Failed with result|Main process exited|start operation timed out|repeated too quickly"])
    # 2. sortie d'erreur des seules unités en échec (requête exacte par unité : quelques ms)
    for u in sorted({m["u"] for m in (ECHEC.match(j.get("MESSAGE") or "") if isinstance(j.get("MESSAGE"), str) else None for j in lignes) if m}):
        if unite_suivie(u) and u.endswith(".service"):
            lignes += [j for j in jctl(["_SYSTEMD_UNIT=" + u, "-p", "notice"]) if str(j.get("_PID")) != "1"]
    lignes.sort(key=lambda j: int(j.get("__REALTIME_TIMESTAMP", "0")))
    yield from lignes


def relever(lignes):
    """-> liste d'échecs {unite, quand (s), resultat, detail, sortie}. Pur (hors la lecture des lignes)."""
    detail, sortie, echecs = {}, {}, []
    for j in lignes:
        msg = j.get("MESSAGE")
        if isinstance(msg, list):              # message binaire : ignoré
            continue
        msg = msg or ""
        su = j.get("_SYSTEMD_UNIT") or ""
        if unite_suivie(su) and str(j.get("_PID")) != "1" and not j.get("UNIT"):    # sortie d'erreur du script (niveau notice ou plus grave)
            try:
                if int(j.get("PRIORITY", 6)) <= 5:
                    sortie.setdefault(su, []).append(masquer(msg.strip()))
                    sortie[su] = sortie[su][-3:]
            except ValueError:
                pass
            continue
        for motif, f in DETAILS:
            m = motif.match(msg)
            if m and unite_suivie(m["u"]):
                detail[m["u"]] = masquer(f(m))
                break
        m = ECHEC.match(msg)
        if m and unite_suivie(m["u"]):
            u = m["u"]
            quand = int(j.get("__REALTIME_TIMESTAMP", "0")) / 1e6
            echecs.append({"unite": u, "quand": round(quand, 3), "resultat": m["r"], "detail": detail.pop(u, ""), "sortie": sortie.pop(u, [])})
    return echecs


def charger_causes(chemin):
    try:
        c = json.load(open(chemin, encoding="utf-8"))
        return [x for x in c.get("causes", []) if x.get("motif")]
    except (OSError, ValueError):
        return []


def cause_de(e, causes):
    for c in causes:
        if not re.search(c["motif"], e["unite"]):
            continue
        if c.get("resultat") and not re.fullmatch(c["resultat"], e["resultat"]):
            continue
        if c.get("detail") and not re.search(c["detail"], e.get("detail", "") + " " + " ".join(e.get("sortie", []))):
            continue
        jusqu = c.get("jusqu_au")              # échecs postérieurs à la correction : pas couverts (la correction n'a pas suffi)
        if jusqu and e["quand"] > datetime.datetime.fromisoformat(jusqu).timestamp():
            continue
        return c
    return None


def etat_unite(u):
    """-> (chargée, dernier passage réussi après quand ?) d'après systemctl show (lecture seule)."""
    try:
        o = subprocess.run(["systemctl", "show", u, "-p", "LoadState", "-p", "Result", "-p", "ExecMainExitTimestamp", "-p", "InactiveEnterTimestamp",
                            "-p", "ActiveState", "-p", "ActiveEnterTimestamp", "-p", "Type", "-p", "RemainAfterExit"],
                           capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return None, None, None
    p = dict(l.split("=", 1) for l in o.splitlines() if "=" in l)
    def ts(v):
        try:
            return datetime.datetime.strptime(" ".join(v.split()[1:3]), "%Y-%m-%d %H:%M:%S").timestamp() if v else None
        except ValueError:
            return None
    if p.get("ActiveState") == "active" and p.get("Type") != "oneshot":     # service permanent relancé depuis : son démarrage compte comme passage réussi
        return p.get("LoadState"), "success", ts(p.get("ActiveEnterTimestamp"))
    return p.get("LoadState"), p.get("Result"), ts(p.get("InactiveEnterTimestamp")) or ts(p.get("ExecMainExitTimestamp"))


def statuer(echecs, causes, etat=etat_unite):
    """Ajoute « statut » (+ cause, correction, preuve) à chaque échec. Le dernier échec d'une unité regarde l'état actuel de l'unité."""
    dernier = {}
    for e in echecs:
        dernier[e["unite"]] = max(dernier.get(e["unite"], 0), e["quand"])
    memo = {}
    for e in echecs:
        c = cause_de(e, causes)
        if c:
            e.update(statut=c.get("statut", "corrigé"), cause=c.get("cause", ""), correction=c.get("correction", ""), preuve=c.get("preuve", ""))
            continue
        u = e["unite"]
        if u not in memo:
            memo[u] = etat(u)
        charge, res, fin = memo[u]
        if charge == "not-found":
            e["statut"] = "unité retirée" if classe(u) == "tache" else "essai terminé"
        elif e["quand"] < dernier[u]:
            e["statut"] = "repassé au vert" if res == "success" else "non corrigé"
        elif res == "success" and fin and fin >= e["quand"]:
            e["statut"] = "repassé au vert"
        else:
            e["statut"] = "non corrigé"
    return echecs


def fusionner(ancien, nouveaux, maintenant):
    vus, out = set(), []
    for e in (ancien or []) + nouveaux:                  # les nouveaux (statut recalculé) remplacent les anciens de même clé
        cle = (e["unite"], round(e["quand"]))
        if cle in vus:
            out = [x for x in out if (x["unite"], round(x["quand"])) != cle]
        vus.add(cle)
        out.append(e)
    limite = maintenant - GARDE_J * 86400
    return sorted((e for e in out if e["quand"] >= limite), key=lambda e: e["quand"])


def regrouper(echecs):
    g = {}
    for e in echecs:
        x = g.setdefault(e["unite"], {"unite": e["unite"], "classe": classe(e["unite"]), "fois": 0, "premier": e["quand"], "dernier": e["quand"],
                                      "resultats": {}, "statut": e["statut"], "cause": "", "correction": "", "detail": ""})
        x["fois"] += 1
        x["premier"], x["dernier"] = min(x["premier"], e["quand"]), max(x["dernier"], e["quand"])
        x["resultats"][e["resultat"]] = x["resultats"].get(e["resultat"], 0) + 1
        if e["quand"] >= x["dernier"]:
            x["statut"], x["detail"] = e["statut"], e.get("detail") or (e.get("sortie") or [""])[-1]
            x["cause"], x["correction"] = e.get("cause", ""), e.get("correction", "")
    return sorted(g.values(), key=lambda x: (x["classe"] != "tache", x["statut"] != "non corrigé", -x["dernier"]))


def hm(t):
    return datetime.datetime.fromtimestamp(t).strftime("%d/%m %H:%M")


def ligne_bilan(groupes, depuis):
    """Une ligne pour le bilan du matin (tâches seulement, échecs depuis `depuis`), None s'il n'y en a pas."""
    t = [g for g in groupes if g["classe"] == "tache" and g["dernier"] >= depuis]
    if not t:
        return None
    nc = [g["unite"].replace(".service", "") for g in t if g["statut"] == "non corrigé"]
    n = sum(g["fois"] for g in t)
    s = "Échecs des tâches (24 h) : %d sur %d unité%s" % (n, len(t), "s" if len(t) > 1 else "")
    return s + (" ; non corrigé%s : %s." % ("s" if len(nc) > 1 else "", ", ".join(nc[:4]) + (" …" if len(nc) > 4 else "")) if nc else " ; toutes expliquées ou repassées au vert.")


def markdown(groupes, maintenant, lb):
    L = ["# Échecs des unités media-* et des essais", "", "_Relevé du %s par `scripts/journal-erreurs-unites.py` (%d jours gardés)._" % (hm(maintenant), GARDE_J), ""]
    L += ["Ligne du bilan : %s" % (lb or "aucun échec de tâche en 24 h."), ""]
    for cl, titre in (("tache", "Tâches (media-*)"), ("essai", "Unités d'essai transitoires")):
        gg = [g for g in groupes if g["classe"] == cl]
        L += ["## %s (%d)" % (titre, len(gg)), ""]
        if not gg:
            L += ["Aucun échec.", ""]
            continue
        L += ["| Unité | Fois | Premier | Dernier | Résultat | Statut | Détail / cause |", "|---|---:|---|---|---|---|---|"]
        for g in gg:
            res = ", ".join("%s×%d" % (k, v) if v > 1 else k for k, v in g["resultats"].items())
            info = (g["cause"] + (" — correction : " + g["correction"] if g["correction"] else "")) if g["cause"] else g["detail"]
            L.append("| `%s` | %d | %s | %s | %s | %s | %s |" % (g["unite"], g["fois"], hm(g["premier"]), hm(g["dernier"]), res, g["statut"], info.replace("|", "/")))
        L.append("")
    return "\n".join(L) + "\n"


def ecrire(chemin, texte):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(tmp, 0o644)
    os.replace(tmp, chemin)


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : journal-erreurs-unites.py --simuler | --appliquer | --retour [--jours N] [--journal F] [--etat D] [--causes F]", file=sys.stderr)
        return 2
    opt = {k: v for k, v in zip(a[1::2], a[2::2])}
    etat = opt.get("--etat", ETAT)
    fj, fm = os.path.join(etat, "erreurs.json"), os.path.join(etat, "erreurs.md")
    if a[0] == "--retour":
        for f in (fj, fm):
            if os.path.exists(f):
                os.replace(f, f + ".retour-" + time.strftime("%Y%m%d-%H%M%S"))
                print("retiré : %s (copie gardée à côté)" % f)
        return 0
    maintenant = time.time()
    try:
        prec = json.load(open(fj, encoding="utf-8"))
        ancien, dernier = prec.get("echecs", []), prec.get("quand")
    except (OSError, ValueError):
        ancien, dernier = [], None
    jours = int(opt.get("--jours", "2"))
    if dernier and "--jours" not in opt and maintenant - dernier < jours * 86400:   # incrémental : depuis le passage précédent (marge 10 min)
        jours = "@%d" % (dernier - 600)
    nouveaux = statuer(relever(lire_journal(jours, opt.get("--journal"))), charger_causes(opt.get("--causes", CAUSES)))
    # les échecs déjà connus sont re-statués (une unité peut être repassée au vert depuis)
    ancien = statuer([{k: v for k, v in e.items() if k not in ("statut", "cause", "correction", "preuve")} for e in ancien], charger_causes(opt.get("--causes", CAUSES)))
    tous = fusionner(ancien, nouveaux, maintenant)
    groupes = regrouper(tous)
    lb = ligne_bilan(groupes, maintenant - 86400)
    md = markdown(groupes, maintenant, lb)
    if a[0] == "--simuler":
        print(md)
        print("(simulation : rien n'est écrit ; %d échec(s) relevé(s) dans le journal, %d au total avec le relevé précédent)" % (len(nouveaux), len(tous)))
        return 0
    ecrire(fj, json.dumps({"quand": int(maintenant), "ligne_bilan": lb, "groupes": groupes, "echecs": tous}, ensure_ascii=False, indent=1))
    ecrire(fm, md)
    print("écrit : %s et %s (%d échec(s), %d unité(s)) ; bilan : %s" % (fj, fm, len(tous), len(groupes), lb or "rien"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
