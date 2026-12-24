#!/usr/bin/env python3
"""notifs-politique.py : politique des notifications (chantier notifs-20261223) : rejeu, mise en place, retour arrière.

  --simuler [--jours AAAAMMJJ,AAAAMMJJ] [--cache FICHIER ...] [--textes]
        Rejoue les notifications réellement publiées (cache ntfy, copié puis lu en lecture seule) à travers la politique de lib_commun :
        par jour, total / sur le téléphone / qui sonnent, AVANT et APRÈS ; « après » est donné deux fois : (1) ce chantier seul,
        (2) avec en plus les lignes décrites pour la page Mes demandes, Diun et Ombi (hors de portée de ce chantier).
        --textes : liste des notifications qui restent sur le téléphone, avec leur texte réécrit ; bilans du matin rejoués (23/12 et 24/12).
        N'envoie rien, n'écrit rien (hors un dossier temporaire effacé).
  --appliquer   droits du canal d'essai (ntfy : jmorin en écriture sur « media-essai »), politique allumée (retire config/notifs-politique.off),
                connexions ntfy de Sonarr / Radarr basculées hors téléphone (arr-ntfy-nuit.py --appliquer). Copies : /var/lib/autre-service/sauvegardes/notifs-20261223/
  --retour      coupe la politique (crée config/notifs-politique.off : comportement d'avant, à l'identique), remet Sonarr / Radarr sur la règle
                des heures calmes seule ; affiche la commande de restauration complète des fichiers.
Aucune notification n'est jamais envoyée par ce script. Aucune requête vers la box ni la TV.
"""
import collections, datetime, glob, importlib.util, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import lib_commun as lc   # noqa: E402
import nuit_calme as nc   # noqa: E402

PILE = lc.RACINE
INTERRUPTEUR = os.path.join(PILE, "config", "notifs-politique.off")
SAUVEGARDE = "/var/lib/autre-service/sauvegardes/notifs-20261223"
CACHE = os.path.join(PILE, "config", "ntfy", "cache.db")

PAGE = ("Téléchargement lancé", "Version choisie", "Disponible")
DIUN = re.compile(r"^(nouvelle version|image republiée)|(is available|has been updated)$", re.I)


def lire_caches(fichiers):
    """Messages publiés (événement « message »), dédoublonnés par identifiant, triés par heure. Chaque cache est copié avant lecture."""
    tmp, out = tempfile.mkdtemp(prefix="notifs-rejeu-"), {}
    try:
        for i, f in enumerate(fichiers):
            c = os.path.join(tmp, "c%d.db" % i)
            shutil.copy(f, c)
            db = sqlite3.connect("file:%s?mode=ro" % c, uri=True)
            for r in db.execute("select mid, sequence_id, time, topic, title, message, priority, tags from messages where event='message'"):
                out[r[0]] = dict(zip(("id", "sequence_id", "time", "topic", "title", "message", "priority", "tags"), r))
            db.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for m in out.values():
        m["priority"] = m["priority"] or 3                 # 0 = défaut ntfy = 3
        m["tags"] = [t for t in (m["tags"] or "").split(",") if t]
    return sorted(out.values(), key=lambda m: m["time"])


def emetteur(m):
    t = m["title"] or ""
    if t in PAGE and set(m["tags"]) & {"inbox_tray", "white_check_mark"}:
        return "page"
    if re.match(r"^\d+ sorties pour toi", t):
        return "page-sorties"
    if DIUN.search(t):
        return "diun"
    if re.match(r"^(Sonarr|Radarr|Prowlarr) - ", t):
        return "applis"
    if t.startswith("Médiathèque : "):
        return "ombi"
    if t.startswith("La séance de la semaine"):
        return "seance"
    return "lib_commun"


def titre_de_decision(m):
    """Un message regroupé (« 3 ajouts », « 2 points à voir ») est décidé d'après son premier message d'origine."""
    if set(m["tags"]) & {"regroupé", "groupe"} or re.match(r"^\d+ (ajouts|points à voir|meilleures versions|problèmes|observations|réparations)$", m["title"] or ""):
        l = (m["message"] or "").splitlines()[0] if m["message"] else ""
        if "[essai" in l:                                   # rafale d'essais : décidée comme un essai
            return re.sub(r"^•\s*", "", l), ""
        for g in (re.match(r"^• (.+?) : (.*)$", l), re.match(r"^• (.+) : (.*)$", l)):   # titre court, puis titre qui contient lui-même « : »
            if g and lc.regle_de(re.sub(r"^\W+\s*", "", g.group(1)), g.group(2)):
                return re.sub(r"^\W+\s*", "", g.group(1)), g.group(2)
    return re.sub(r"^[^\w\[«]+\s*", "", m["title"] or ""), m["message"] or ""


def rejouer(messages, avec_hors_portee):
    """Chaque message -> {"m", "topic", "priorite", "titre", "texte", "regle", "classe"} après la politique (simulation pure)."""
    tel = lc.env("NTFY_TOPIC", "media")
    sys.argv = [os.path.abspath(__file__)]                 # le rejeu lui-même n'est pas un « essai » (il est lancé avec --simuler)
    out, sonnes = [], []                                   # sonnes : (heure, objets, suite de série) des notifications A déjà parties
    for m in messages:
        quand = datetime.datetime.fromtimestamp(m["time"])
        e = emetteur(m)
        titre, texte = titre_de_decision(m)
        d = lc.decider(titre, texte, m["priority"], maintenant=quand)
        r = {"m": m, "topic": tel, "priorite": m["priority"], "titre": m["title"], "texte": m["message"], "regle": d["regle"], "classe": d["classe"]}
        calme = nc.heures_calmes(quand)
        if d["mode"] == "essai":
            r["topic"] = lc.SUJET_ESSAI
        elif e == "page":
            if avec_hors_portee:
                r["topic"] = nc.sujet_page(m["title"], quand) or tel
                if m["title"] == "Disponible":                          # ligne 2 décrite pour serveur.py (texte simple)
                    r["texte"] = re.sub(r"\.$", ". Tu peux le regarder sur la TV ou sur ton téléphone. Rien à faire.", m["message"] or "")
            else:
                r["topic"] = nc.sujet(False, quand) or tel            # page d'aujourd'hui : heures calmes seules
        elif e in ("diun", "ombi", "page-sorties"):
            r["topic"] = lc.SUJET_BILAN if (avec_hors_portee or (calme and e == "diun")) else tel
            if e == "diun":
                r["priorite"] = 2                                       # modèle français de Diun, priorité 2, depuis le 22/12
        elif e in ("applis", "seance"):
            r["topic"] = lc.sujet_externe(e if e == "applis" else "hebdo", quand) or tel
        else:
            mode = d["mode"]
            if mode == "appelant" and calme and not re.search(r"^(disque|.*écran noir)", titre, re.I) and m["priority"] < 5:
                mode = "bilan"                                          # l'appelant passe par nuit_calme : non urgent la nuit -> media-nuit
            if mode in ("bilan", "journal"):
                r["topic"] = lc.SUJET_BILAN
            elif mode in ("sonne", "discret"):
                r["titre"], r["texte"] = lc.reformuler(d["regle"], titre, texte)
                r["priorite"] = max(m["priority"], 3) if mode == "sonne" else 2
        if r["topic"] == tel and (d["mode"] == "sonne" or e == "page"):
            objs = lc.objets(r["titre"], r["texte"]) or lc.objets(m["title"], m["message"])
            if objs and any(m["time"] - h <= lc.FENETRE_OBJET_S and (o & objs) for h, o, _ in sonnes):
                r["topic"], r["regle"] = None, "doublon"                # même épisode / film déjà annoncé : rien
            elif objs and d["regle"] == "nouvel-episode":
                serie = next(iter(objs)).rsplit(":", 2)[0]
                prec = [x for x in sonnes if x[2] == serie and m["time"] - x[0] <= lc.FENETRE_SERIE_S]
                if prec:
                    r["priorite"], r["regle"] = 2, "mise à jour de série"
                sonnes.append((m["time"], objs, serie))
            elif objs:
                sonnes.append((m["time"], objs, None))
        out.append(r)
    return out


def compter(rs, jour, apres=True):
    tel = lc.env("NTFY_TOPIC", "media")
    j = [r for r in rs if time.strftime("%Y%m%d", time.localtime(r["m"]["time"])) == jour]
    if not apres:
        return len(j), sum(1 for r in j if r["m"]["topic"] == tel), sum(1 for r in j if r["m"]["topic"] == tel and r["m"]["priority"] >= 3), \
            sum(1 for r in j if r["m"]["topic"] == tel and r["m"]["priority"] >= 4)
    return len(j), sum(1 for r in j if r["topic"] == tel), sum(1 for r in j if r["topic"] == tel and r["priorite"] >= 3), \
        sum(1 for r in j if r["topic"] == tel and r["priorite"] >= 4)


def bilan_rejoue(rs, matin):
    """Bilan du matin `matin` (AAAAMMJJ) composé avec les messages rejoués (ceux qui seraient sur le sujet du bilan ou du téléphone)."""
    spec = importlib.util.spec_from_file_location("bilan_matin", os.path.join(ICI, "bilan-matin.py"))
    bm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bm)
    debut, fin = bm.fenetre(matin)
    msgs = [dict(r["m"], topic=r["topic"], title=r["titre"], message=r["texte"]) for r in rs
            if r["topic"] in (lc.env("NTFY_TOPIC", "media"), lc.SUJET_BILAN) and debut <= r["m"]["time"] <= fin]
    d = bm.collecter(debut, fin)
    d["messages"] = msgs
    d["erreurs"] = [e for e in d["erreurs"] if not e.startswith("messages")]
    return bm.composer(d), debut, fin


def simuler(a):
    jours = (a[a.index("--jours") + 1] if "--jours" in a else "20261222,20261223").split(",")
    caches = [a[i + 1] for i, x in enumerate(a) if x == "--cache"] or [CACHE]
    messages = lire_caches(caches)
    print("Rejeu de %d notifications publiées (%s -> %s), sources : %s" % (len(messages), time.strftime("%d/%m %H:%M", time.localtime(messages[0]["time"])),
                                                                         time.strftime("%d/%m %H:%M", time.localtime(messages[-1]["time"])), ", ".join(caches)))
    r1, r2 = rejouer(messages, False), rejouer(messages, True)
    print("\n%-10s | %-28s | %-28s | %-28s" % ("jour", "AVANT total/tél./sonnent(>=3)/>=4", "APRÈS (ce chantier seul)", "APRÈS (+ page, Diun, Ombi)"))
    for j in jours:
        print("%-10s | %-28s | %-28s | %-28s" % (j, "%d / %d / %d / %d" % compter(r1, j, False), "%d / %d / %d / %d" % compter(r1, j), "%d / %d / %d / %d" % compter(r2, j)))
    fam = collections.Counter((r["regle"] or "(table : aucune règle)", r["classe"] or "-", "téléphone" if r["topic"] == "media" else (r["topic"] or "rien"))
                              for r in r1 if time.strftime("%Y%m%d", time.localtime(r["m"]["time"])) in jours)
    print("\nFamilles (jours rejoués, ce chantier seul) :")
    for (regle, classe, ou), n in sorted(fam.items(), key=lambda x: -x[1]):
        print("  %3d  %-22s classe %s -> %s" % (n, regle, classe, ou))
    if "--textes" in a:
        for nom, rs in (("ce chantier seul", r1), ("avec les lignes hors de portée", r2)):
            print("\nRestent sur le téléphone (%s) :" % nom)
            for r in rs:
                if r["topic"] == "media" and time.strftime("%Y%m%d", time.localtime(r["m"]["time"])) in jours:
                    print("  %s p%d %-44s | %s" % (time.strftime("%d/%m %H:%M", time.localtime(r["m"]["time"])), r["priorite"], (r["titre"] or "")[:44],
                                                    (r["texte"] or "").replace("\n", " / ")[:150]))
        for matin in ("20261223", "20261224"):
            b, debut, fin = bilan_rejoue(r2, matin)
            print("\nBilan rejoué du %s/%s (fenêtre %s -> %s ; santé lue maintenant) : %s [priorité %d, bouton %s]\n%s" % (
                matin[6:], matin[4:6], time.strftime("%d/%m %H:%M", time.localtime(debut)), time.strftime("%d/%m %H:%M", time.localtime(fin)),
                b["titre"], 2, b["lien"], b["texte"]))
    print("\n(simulation : rien envoyé, rien écrit)")
    return 0


def sh(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return p.returncode, (p.stdout + p.stderr).strip()


def appliquer():
    if not os.path.isdir(SAUVEGARDE):
        print("copie datée absente (%s) : rien n'est fait" % SAUVEGARDE)
        return 1
    if not os.path.exists(SAUVEGARDE + "/ntfy/auth.db.avant"):
        os.makedirs(SAUVEGARDE + "/ntfy", exist_ok=True)
        shutil.copy2(PILE + "/config/ntfy/auth.db", SAUVEGARDE + "/ntfy/auth.db.avant")
    c, o = sh("docker", "exec", "media-ntfy", "ntfy", "access")
    if "topic %s" % lc.SUJET_ESSAI not in o:
        c, o = sh("docker", "exec", "media-ntfy", "ntfy", "access", "jmorin", lc.SUJET_ESSAI, "rw")
        print("ntfy : jmorin en lecture-écriture sur %s : %s" % (lc.SUJET_ESSAI, "fait" if c == 0 else "ÉCHEC"))
    else:
        print("ntfy : droits sur %s déjà en place" % lc.SUJET_ESSAI)
    if os.path.exists(INTERRUPTEUR):
        os.remove(INTERRUPTEUR)
    print("politique : allumée (%s absent)" % INTERRUPTEUR)
    c, o = sh(sys.executable, "-I", os.path.join(ICI, "arr-ntfy-nuit.py"), "--appliquer")
    print("Sonarr / Radarr :", o.replace("\n", " ; "))
    return 0 if c == 0 else 1


def retour():
    open(INTERRUPTEUR, "w").close()
    print("politique : coupée (%s créé) : lib_commun, page, Sonarr / Radarr, séance et alertes du matin reprennent le comportement d'avant" % INTERRUPTEUR)
    c, o = sh(sys.executable, "-I", os.path.join(ICI, "arr-ntfy-nuit.py"), "--appliquer")
    print("Sonarr / Radarr :", o.replace("\n", " ; "))
    print("Restauration complète des fichiers (si voulue) :\n  S=%s/scripts ; cd %s/scripts && cp $S/{lib_commun.py,nuit_calme.py,bilan-matin.py,arr-ntfy-nuit.py,"
          "bilan-media.sh,seance-semaine.sh} . && cp $S/tests/bilan-matin-tests.py tests/   (ou git revert du commit notifs-20261223)\n"
          "  droits ntfy du canal d'essai : docker exec media-ntfy ntfy access --reset jmorin %s" % (SAUVEGARDE, PILE, lc.SUJET_ESSAI))
    return 0 if c == 0 else 1


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : notifs-politique.py --simuler [--jours AAAAMMJJ,…] [--cache FICHIER] [--textes] | --appliquer | --retour", file=sys.stderr)
        return 2
    return simuler(a) if a[0] == "--simuler" else (appliquer() if a[0] == "--appliquer" else retour())


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
