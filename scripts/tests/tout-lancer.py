#!/usr/bin/env python3
"""Lance ensemble les séries de tests HORS LIGNE de la pile média (tests-nuit-20261222) : vérification de non-régression de chaque nuit.

usage : tout-lancer.py --simuler            liste ce qui serait lancé (et ce qui est écarté, avec la raison) ; ne lance rien
        tout-lancer.py --lancer [--hebdo]   lance les séries retenues, l'une après l'autre, chacune avec son délai maximal
                                            --hebdo : ajoute les séries qui appellent le modèle local (qwen3:14b, GPU), sinon hors ligne

Garde-fous :
  - seules les séries « hors ligne » sont retenues (faux serveurs locaux, racines temporaires) : aucune ne lit ni n'écrit Radarr, Sonarr,
    Bazarr, Ombi, la PWA réels ni la box (inventaire ci-dessous, établi en lisant le code de chaque série) ;
  - chaque série (sauf le banc du rapatriement, qui crée des unités systemd transitoires) tourne dans un espace réseau PRIVÉ
    (unshare -n, boucle locale seule) : même une erreur dans un test ne peut joindre ni la vraie pile ni la box ;
  - l'unité media-tests-nuit.service ajoute ProtectSystem=strict et IPAddressDeny=any (sauf localhost) pour tout le reste ;
  - hors --hebdo, le relais du modèle est rendu introuvable (ASSISTANT_SOCK) : rien ne part vers Ollama.

Résultat : résumé « N séries, X vertes, Y rouges » ; rapport plan/tests/AAAA-MM-JJ.md (détail des rouges) ; état /var/lib/media-tests-nuit/dernier.json
(tuile Homepage « Tests de la nuit ») ; code de retour 3 s'il y a du rouge (1 = erreur du lanceur lui-même, 2 = usage ou passage déjà en cours). Notification ntfy (lib_commun.ntfy) seulement en cas de rouge ou de retour
au vert après un rouge. Les valeurs des secrets réels sont masquées dans le rapport (les séries n'utilisent que de faux secrets)."""
import datetime, fcntl, json, os, re, shutil, signal, subprocess, sys, tempfile, time

PILE = "/srv/media-stack"
TESTS = PILE + "/scripts/tests"
ETAT = os.environ.get("TESTS_NUIT_ETAT", "/var/lib/media-tests-nuit")
TRAVAIL = os.environ.get("TESTS_NUIT_TRAVAIL", ETAT + "/travail")   # hors PrivateTmp : les unités transitoires du banc doivent le voir
RAPPORTS = os.environ.get("TESTS_NUIT_RAPPORTS", PILE + "/plan/tests")
PY = "/usr/bin/python3"
sys.path.insert(0, PILE + "/scripts")

# (nom, commande, délai maximal en s, réseau privé, mode) ; mode « nuit » = chaque nuit, « hebdo » = seulement avec --hebdo
# Commandes relatives à TESTS ; {travail} = dossier de travail neuf et vide propre à la série.
SERIES = [
    ("lib_commun", [PY, "-I", TESTS + "/test_lib_commun.py"], 120, True, "nuit"),
    ("tmdbh-fr", [PY, "-I", TESTS + "/tmdbh-fr-test.py"], 60, True, "nuit"),
    ("lpm-logique", [PY, "-I", TESTS + "/lpm-logique/test_lpm.py"], 60, True, "nuit"),
    ("notes", [PY, "-I", TESTS + "/notes-tests.py"], 300, True, "nuit"),
    ("vus", [PY, "-I", TESTS + "/vus-tests.py"], 300, True, "nuit"),      # pwa-vus-20261222 : état vu, faux Kodi
    ("pwa-routes", [PY, "-I", TESTS + "/pwa-routes-tests.py"], 600, True, "nuit"),   # pwa-bugs-20261222 : 1 444 vérifications des routes, faux services (≈ 2 min)
    ("infos-techniques", [PY, "-I", TESTS + "/infos-techniques-test.py"], 120, True, "nuit"),
    ("telecommande", [PY, "-I", TESTS + "/telecommande-tests.py", "--sans-modele"], 300, True, "nuit"),
    ("tv-lg", [PILE + "/outils/venv-tv-lg/bin/python", "-I", TESTS + "/tv-lg-tests.py"], 180, True, "nuit"),   # tv-lg-20261222 : faux téléviseur webOS, faux Kodi
    ("tvlg-pwa", [PY, "-I", TESTS + "/tvlg-pwa-tests.py"], 120, True, "nuit"),   # pwa-tvlg-20261222 : module tvlg.py de la page, faux hôte
    ("assistant-notes", [PY, "-I", TESTS + "/assistant-notes-tests.py", "--sans-modele"], 300, True, "nuit"),
    ("kodi-faux-hote", ["/bin/bash", TESTS + "/kodi-faux-hote/lancer-tests.sh"], 900, True, "nuit"),
    ("repli-series", [PY, "-I", TESTS + "/repli-series-test.py"], 120, True, "nuit"),   # repli-series-20261222 : faux Sonarr HTTP + fausse base Prowlarr
    ("remplacements-langue", [PY, "-I", TESTS + "/remplacements-langue-test.py"], 120, True, "nuit"),   # remplacements-langue-20261222 : faux Radarr, fausses sondes, retour dans un dossier temporaire
    ("ecoute-langues", [PY, "-I", TESTS + "/ecoute-langues-test.py"], 120, True, "nuit"),   # bazarr-etiquettes-20261223 : langue entendue (état, choix des fichiers, profils Bazarr, table des pistes), fausses sondes, dossier temporaire
    ("versions", [PY, "-I", TESTS + "/versions/versions-tests.py"], 180, True, "nuit"),   # pwa-versions-20261222 : « Choisir la version », faux Radarr / débrideur / media-stream
    ("pwa-vlc", [PY, "-I", TESTS + "/pwa-vlc-tests.py"], 120, True, "nuit"),   # pwa-vlc-20261222 : VLC / Infuse sur le téléphone, faux fichiers, serveur local, aucun service réel   # pwa-versions-20261222 : « Choisir la version », faux Radarr / débrideur / media-stream
    ("pwa-flux", [PY, "-I", TESTS + "/pwa-flux-tests.py"], 180, True, "nuit"),   # pwa-flux-20261223 : lectures qui survivent au redémarrage de la page (vraie porte, fausse page), arrêt ciblé de « Regarder ici », original d'abord
    ("bilan-matin", [PY, "-I", TESTS + "/bilan-matin-tests.py"], 120, True, "nuit"),   # bilan-matin-20261223 : heures calmes, aiguillage ntfy (rien envoyé), budget du soir, bilan et calendrier sur faits fabriqués
    ("pwa-qualite", [PY, "-I", TESTS + "/pwa-qualite-tests.py"], 120, True, "nuit"),   # pwa-qualite-20261223 : heures calmes des notifications de la page, budget des indexeurs dans la file de dispo.py
    ("pwa-design-b", [PY, "-I", TESTS + "/pwa-design-20261223b-tests.py"], 120, True, "nuit"),   # pwa-design-20261223b : Pour toi, Pas intéressé, recherches récentes, filtres, suivi de la demande, ligne de version (node, hors réseau)
    ("anime-budget", [PY, "-I", TESTS + "/anime-budget-test.py"], 120, True, "nuit"),
    ("optimisation", [PY, "-I", TESTS + "/optimisation-test.py"], 120, True, "nuit"),   # optimisation-20261223 : coût réel des recherches de saison de remplacements-langue, condition de media-vus (faux Sonarr, base temporaire)   # anime-20261223 : coût réel des recherches Sonarr, réservations du budget commun, recherche des animés par Prowlarr (faux Sonarr / Prowlarr, fausse prowlarr.db)
    # fiabilite-disques-20261223 : séries écrites mais jamais lancées la nuit (audit 23/12 M7), puis tests des fonctions qui suppriment
    ("garder-trident", [PY, "-I", TESTS + "/garder-trident-test.py"], 120, True, "nuit"),   # « Garder sur le disque » pour les séries du Trident (Sonarr/Radarr factices)
    ("episode-suivant", [PY, "-I", TESTS + "/episode-suivant-test.py"], 60, True, "nuit"),   # logique « épisode suivant » de service.reperes.saut (hors Kodi)
    ("pieces-attendues", [PY, "-I", TESTS + "/pieces-attendues-test.py"], 120, True, "nuit"),   # pièces attendues de la sauvegarde (archives fabriquées)
    ("ntfy-regroupe", [PY, "-I", TESTS + "/ntfy-regroupe-test.py"], 60, True, "nuit"),   # regroupement des notifications de la page (ntfy factice)
    ("disques-veille", [PY, "-I", TESTS + "/disques-veille-test.py"], 120, True, "nuit"),   # garde « disques présents », alerte unique puis « revenu », quarantaine, messages noyau du 20/12
    ("suppressions", [PY, "-I", TESTS + "/suppressions-test.py"], 120, True, "nuit"),   # verrous, corbeille du Trident (purge), doublons : cas limites (disque absent, arrêt au milieu, chemin inattendu)
    ("rouge-bout-en-bout", [PY, "-I", TESTS + "/rouge-bout-en-bout-test.py"], 120, True, "nuit"),   # rouge fabriqué : lanceur -> ntfy (faux, local) -> bilan du matin
    ("notifs-politique", [PY, "-I", TESTS + "/notifs-politique-tests.py"], 120, True, "nuit"),   # notifs-20261223 : politique des notifications (table, pannes qui sonnent, essais, doublons, saison regroupée, textes simples, bilan), faux ntfy local
    ("qualite-classement", [PY, "-I", PILE + "/scripts/qualite/preuve/banc-classement.py", "--hors-ligne"], 120, True, "nuit"),   # qualite-preuve-20261223 : référence de jmorin + classement des scripts de remplacement sur 69 noms figés (aucun réseau)
    ("rapatriement-banc", [PY, "-I", TESTS + "/rapatriement/banc.py", "{travail}"], 3600, False, "nuit"),
    ("telecommande+modele", [PY, "-I", TESTS + "/telecommande-tests.py"], 1200, True, "hebdo"),
    ("assistant-notes+modele", [PY, "-I", TESTS + "/assistant-notes-tests.py"], 1200, True, "hebdo"),
]

# Écartées (jamais lancées par ce script), d'après la lecture de leur code.
ECARTEES = [
    ("scripts/assistant-tests.py", "touche la vraie pile + modèle local", "interroge la vraie PWA 8480 avec les identifiants de secrets/demandes.env ; --repli arrête le relais media-assistant"),
    ("scripts/v2-kodi-tests.py", "touche la box", "JSON-RPC Files.GetDirectory vers 10.0.0.20:8080"),
    ("scripts/kodi-test-langues.py", "touche la box", "lit la box (JSON-RPC, SSH) ; --lancer ouvre une lecture sur la TV"),
    ("scripts/secours-essai.py", "touche la box", "essai réel du mode secours sur la box (lecture AllDebrid)"),
    ("scripts/test-cloisonnement.sh", "touche la vraie pile", "docker exec dans les vrais conteneurs, sondes TCP vers la station, réseau pro et Internet"),
    ("scripts/box-restauration-test.py", "touche la vraie pile", "lit les vraies sauvegardes de la box (déjà lancé par media-box-restauration.timer)"),
    ("scripts/config-restauration-test.py", "touche la vraie pile", "lit les vraies sauvegardes des configurations (déjà lancé par media-config-restauration.timer)"),
    ("scripts/retrait-sde/tests-disques.sh", "touche la vraie pile", "tests SMART / badblocks des disques (destructif pour sde)"),
    ("scripts/archives/2026-12-22-audit/divers/trailers-test.py", "archivé", "hors service depuis l'audit du 22/12"),
]


def maintenant_fr(t=None):
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(t or time.time()))


def selection(hebdo):
    return [s for s in SERIES if s[4] == "nuit" or (hebdo and s[4] == "hebdo")]


def simuler(hebdo):
    print("Séries retenues (%s) :" % ("nuit + hebdomadaire" if hebdo else "nuit"))
    for nom, cmd, delai, prive, mode in selection(hebdo):
        print("  %-24s délai %5d s  %-22s %s" % (nom, delai, "réseau privé" if prive else "réseau de l'unité", " ".join(os.path.relpath(c, PILE) if c.startswith(PILE) else c for c in cmd)))
    if not hebdo:
        print("Mode hebdomadaire (--hebdo, non programmé) : " + ", ".join(s[0] for s in SERIES if s[4] == "hebdo") + " (appellent le modèle local)")
    print("Écartées :")
    for f, cat, pourquoi in ECARTEES:
        print("  %-58s %-36s %s" % (f, cat, pourquoi))
    print("Rapport : %s/%s.md ; état : %s/dernier.json" % (RAPPORTS, time.strftime("%Y-%m-%d"), ETAT))
    return 0


def secrets_reels():
    """Valeurs des secrets réels (pour les masquer dans le rapport) ; jamais affichées."""
    vals = set()
    d = PILE + "/secrets"
    try:
        noms = os.listdir(d)
    except OSError:
        return vals
    for n in noms:
        p = os.path.join(d, n)
        try:
            if not os.path.isfile(p) or os.path.getsize(p) > 200000:
                continue
            for l in open(p, encoding="utf-8", errors="replace"):
                l = l.strip()
                v = l.split("=", 1)[1].strip().strip("'\"") if "=" in l and not l.startswith("#") else (l if "=" not in l and not l.startswith("#") else "")
                if len(v) >= 6:
                    vals.add(v)
        except OSError:
            pass
    return vals


def masquer(texte, vals):
    for v in sorted(vals, key=len, reverse=True):
        texte = texte.replace(v, "***")
    return texte


def lancer_serie(nom, cmd, delai, prive, env):
    travail = os.path.join(TRAVAIL, "%s-%s" % (nom, time.strftime("%Y%m%d-%H%M%S")))
    cmd = [c.replace("{travail}", travail) for c in cmd]
    if prive:
        cmd = ["/usr/bin/unshare", "--net", "--", "/bin/sh", "-c", '/usr/sbin/ip link set lo up && exec "$@"', "sh"] + cmd
    t0 = time.time()
    sortie = tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")
    p = subprocess.Popen(cmd, cwd="/", stdout=sortie, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    depasse = False
    try:
        code = p.wait(timeout=delai)
    except subprocess.TimeoutExpired:
        depasse = True
        # SIGINT d'abord : les « finally » des séries (démontages, unités transitoires) ont le temps de s'exécuter ; puis SIGKILL du groupe
        for sig, attente in ((signal.SIGINT, 60), (signal.SIGKILL, 10)):
            try:
                os.killpg(p.pid, sig)
            except ProcessLookupError:
                break
            try:
                p.wait(timeout=attente)
                break
            except subprocess.TimeoutExpired:
                continue
        code = p.returncode if p.returncode is not None else -9
    duree = time.time() - t0
    sortie.seek(0)
    texte = sortie.read()
    sortie.close()
    # dossier de travail : supprimé s'il ne porte plus aucun montage
    if os.path.isdir(travail):
        montages = [l.split()[4] for l in open("/proc/self/mountinfo") if l.split()[4].startswith(travail)]
        if not montages:
            shutil.rmtree(travail, ignore_errors=True)
    ok = code == 0 and not depasse
    return {"nom": nom, "ok": ok, "code": code, "depasse": depasse, "delai": delai, "duree": round(duree, 1), "sortie": texte}


def ecrire_atomique(chemin, texte, mode=0o644):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(chemin), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(tmp, mode)
    os.replace(tmp, chemin)


def rapport(res, debut, hebdo, vals):
    jour = time.strftime("%Y-%m-%d", time.localtime(debut))
    chemin = os.path.join(RAPPORTS, jour + ".md")
    rouges = [r for r in res if not r["ok"]]
    l = ["## Passage du %s (%s)" % (maintenant_fr(debut), "nuit + hebdomadaire" if hebdo else "nuit"), "",
         "%d séries, %d vertes, %d rouges ; durée totale %d s." % (len(res), len(res) - len(rouges), len(rouges), round(time.time() - debut)), "",
         "| Série | Résultat | Durée |", "|---|---|---|"]
    for r in res:
        etat = "verte" if r["ok"] else ("**ROUGE** (délai de %d s dépassé)" % r["delai"] if r["depasse"] else "**ROUGE** (code %s)" % r["code"])
        l.append("| %s | %s | %.0f s |" % (r["nom"], etat, r["duree"]))
    for r in rouges:
        lignes = masquer(r["sortie"], vals).splitlines()
        echecs = [x for x in lignes if re.search(r"ÉCHEC|ECHEC|\[KO\]|FAIL|ERROR|Error|Traceback|KO\b", x)][:40]
        l += ["", "### %s : rouge" % r["nom"], "", "Lignes en échec :", "", "```"] + (echecs or ["(aucune ligne d'échec repérée : voir la fin de la sortie)"]) + ["```", "",
              "Fin de la sortie (80 dernières lignes) :", "", "```"] + lignes[-80:] + ["```"]
    texte = "\n".join(l) + "\n\n"
    ancien = ""
    try:
        ancien = open(chemin, encoding="utf-8").read()
    except OSError:
        ancien = "# Tests de la nuit du %s\n\nProduit par `scripts/tests/tout-lancer.py` (unité `media-tests-nuit`). Plus récent en haut.\n\n" % time.strftime("%d/%m/%Y", time.localtime(debut))
    tete, _, reste = ancien.partition("## Passage")
    ecrire_atomique(chemin, tete + texte + ("## Passage" + reste if reste else ""), 0o644)
    return chemin


def lancer(hebdo):
    os.makedirs(ETAT, mode=0o755, exist_ok=True)
    os.makedirs(TRAVAIL, mode=0o700, exist_ok=True)
    verrou = open(os.path.join(ETAT, ".verrou"), "w")
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("un passage est déjà en cours : rien lancé")
        return 2
    try:
        precedent = json.load(open(os.path.join(ETAT, "dernier.json"), encoding="utf-8"))
    except (OSError, ValueError):
        precedent = None
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "HOME", "TERM")}
    env.setdefault("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")
    env["HOME"] = TRAVAIL                  # /root est masqué par ProtectHome= dans l'unité
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if not hebdo:
        env["ASSISTANT_SOCK"] = "/nonexistent/media-tests-nuit/relais.sock"     # aucun appel au modèle local
    debut = time.time()
    res = []
    for nom, cmd, delai, prive, mode in selection(hebdo):
        r = lancer_serie(nom, cmd, delai, prive, env)
        res.append(r)
        print("%-24s %s (%.0f s)" % (nom, "verte" if r["ok"] else ("ROUGE : délai dépassé" if r["depasse"] else "ROUGE : code %s" % r["code"]), r["duree"]), flush=True)
    rouges = [r["nom"] for r in res if not r["ok"]]
    resume = "%d séries, %d vertes, %d rouges" % (len(res), len(res) - len(rouges), len(rouges))
    print(resume + ((" : " + ", ".join(rouges)) if rouges else ""))
    vals = secrets_reels()
    chemin = rapport(res, debut, hebdo, vals)
    print("rapport : " + chemin)
    etat = {"quand": int(debut), "quand_fr": maintenant_fr(debut), "hebdo": hebdo, "total": len(res), "vertes": len(res) - len(rouges),
            "rouges": rouges, "rapport": os.path.relpath(chemin, PILE), "duree": round(time.time() - debut),
            "series": [{k: r[k] for k in ("nom", "ok", "code", "depasse", "duree")} for r in res]}
    ecrire_atomique(os.path.join(ETAT, "dernier.json"), json.dumps(etat, ensure_ascii=False, indent=1) + "\n", 0o644)
    # notification : rouge, ou retour au vert après un rouge ; rien quand tout va bien
    avant_rouge = bool(precedent and precedent.get("rouges"))
    try:
        import lib_commun, nuit_calme
        sujet = nuit_calme.sujet()         # heures calmes : pas de téléphone la nuit, le bilan du matin reprend le message
        if rouges:
            lib_commun.ntfy("Tests de la nuit : %d rouge(s)" % len(rouges), resume + " : " + ", ".join(rouges) + ". Détail : " + etat["rapport"],
                            categorie="probleme", priorite=3, topic=sujet)
        elif avant_rouge:
            lib_commun.ntfy("Tests de la nuit : retour au vert", resume + " (rouges au passage précédent : " + ", ".join(precedent["rouges"]) + ")",
                            categorie="repare", topic=sujet)
    except Exception as e:                # la notification ne doit jamais masquer le résultat
        print("notification impossible : %s" % type(e).__name__)
    return 3 if rouges else 0


def main(a):
    hebdo = "--hebdo" in a
    if "--simuler" in a:
        return simuler(hebdo)
    if "--lancer" in a:
        return lancer(hebdo)
    print("usage : tout-lancer.py --simuler | --lancer [--hebdo]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
