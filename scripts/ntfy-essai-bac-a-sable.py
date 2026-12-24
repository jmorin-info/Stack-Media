#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ntfy-essai-bac-a-sable.py (22/12/2026, homepage-ntfy-20261222, 2e passe) : essais de lib_commun.ntfy contre un serveur ntfy JETABLE.

Lance un conteneur ntfy temporaire (même image épinglée que media-ntfy, réseau de l'hôte, écoute 127.0.0.1:28997 seulement, sans authentification,
sans relais), un faux relais amont sur 127.0.0.1:28998, puis vérifie : familles et titres harmonisés, priorités, liens Tailscale, regroupement
des rafales, remplacement par clé (« Écran noir » puis « résolu »), doublons, ancien format inchangé ; et, sur un second ntfy jetable relié au faux
relais, que seul un identifiant (aucun titre, aucun texte) part vers l'amont. Rien n'est envoyé au vrai serveur ni sur le sujet de jmorin.
Racine temporaire avec un faux jeton (MEDIA_STACK_RACINE) : aucun vrai secret n'est lu.
Usage : python3 -I scripts/ntfy-essai-bac-a-sable.py --lancer      (code 0 si tout passe ; les conteneurs essai-ntfy-* sont retirés à la fin)
"""
import http.server, json, os, subprocess, sys, tempfile, threading, time, urllib.request

IMAGE = "binwiederhier/ntfy:v2.38.4@sha256:921f9adcb8687d2e72904519b572f7dafdcba51fc37984d0df5466c88ec15559"
PORT, PORT_RELAIS, PORT_AMONT = 28997, 28996, 28998
ICI = os.path.dirname(os.path.abspath(__file__))


def conteneur(nom, port, amont=None):
    subprocess.run(["docker", "rm", "-f", nom], capture_output=True)
    env = ["-e", "NTFY_LISTEN_HTTP=127.0.0.1:%d" % port, "-e", "NTFY_BASE_URL=https://essai.invalid:%d" % port, "-e", "NTFY_CACHE_FILE=/tmp/c.db"]
    if amont:
        env += ["-e", "NTFY_UPSTREAM_BASE_URL=" + amont]
    subprocess.run(["docker", "run", "-d", "--rm", "--name", nom, "--network", "host", *env, IMAGE, "serve"], check=True, capture_output=True)
    for _ in range(40):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/v1/health" % port, timeout=1); return
        except OSError:
            time.sleep(0.25)
    raise SystemExit("ntfy jetable injoignable")


def suites(port, sujet="essai"):
    d = {}
    for l in urllib.request.urlopen("http://127.0.0.1:%d/%s/json?poll=1&since=all" % (port, sujet), timeout=5).read().decode().splitlines():
        m = json.loads(l); d[m.get("sequence_id") or m["id"]] = m
    return sorted(d.values(), key=lambda m: m["time"])


def main():
    if "--lancer" not in sys.argv:
        print(__doc__); return 2
    racine = tempfile.mkdtemp(prefix="ntfy-essai-")
    os.makedirs(racine + "/secrets")
    open(racine + "/secrets/apps.env", "w").write("NTFY_TOKEN=tk_faux_essai\nNTFY_TOPIC=essai\n")
    os.environ["MEDIA_STACK_RACINE"] = racine
    sys.path.insert(0, ICI)
    import lib_commun as lc
    recu = []

    class Amont(http.server.BaseHTTPRequestHandler):
        def do_POST(s):
            recu.append((s.path, dict(s.headers), s.rfile.read(int(s.headers.get("Content-Length", 0)))))
            s.send_response(200); s.end_headers(); s.wfile.write(b"{}")
        do_PUT = do_POST
        def log_message(s, *a): pass
    srv = http.server.HTTPServer(("127.0.0.1", PORT_AMONT), Amont)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    echecs = []
    verif = lambda nom, cond: (print(("ok    " if cond else "ECHEC ") + nom), None if cond else echecs.append(nom))
    try:
        conteneur("essai-ntfy-lib", PORT)
        U = "http://127.0.0.1:%d/" % PORT
        lc.ntfy("Écran noir de la box", "Écran noir confirmé sur l'Accueil.", 4, url=U, cle="ecran-noir")
        lc.ntfy("Écran noir résolu", "Résolu par : ReloadSkin.", 3, url=U, cle="ecran-noir")
        lc.ntfy("Problème : échec de media-reperes.service", "L'unité a échoué.", 4, url=U)
        lc.ntfy("Problème : échec de media-bazarr-profils.service", "L'unité a échoué.", 4, url=U)
        lc.ntfy("Santé des fichiers : 3 nouveaux", "Durée incohérente : 1", 3, clic="http://10.0.0.10:8480/#bilan", categorie="probleme", url=U)
        lc.ntfy("Santé des fichiers : 3 nouveaux", "Durée incohérente : 1", 3, clic="http://10.0.0.10:8480/#bilan", categorie="probleme", url=U)
        lc.ntfy("Meilleure qualité : Tears of Steel", "Déjà la meilleure version disponible : rien ne change.", 3, url=U)
        lc.ntfy("Titre é", "ancien format", priorite=4, tags=["a"], url=U)
        m = suites(PORT)
        par_titre = {x.get("title"): x for x in m}
        e = par_titre.get("Écran noir résolu") or {}
        verif("écran noir : un seul message, remplacé par « résolu », priorité 2, étiquette box",
              "Écran noir de la box" not in par_titre and e.get("priority") == 2 and "box" in e.get("tags", []) and "remplace" in e.get("message", ""))
        g = par_titre.get("2 problèmes") or {}
        verif("deux échecs rapprochés : une synthèse « 2 problèmes », titres « Échec : reperes »",
              g.get("priority") == 4 and "• Échec : reperes" in g.get("message", "") and "• Échec : bazarr-profils" in g.get("message", ""))
        s = par_titre.get("Santé des fichiers : 3 nouveaux") or {}
        verif("santé des fichiers : « à voir » (3), lien Tailscale #bilan, doublon ignoré",
              s.get("priority") == 3 and s.get("click", "").startswith(lc.PWA_PUBLIC) and s.get("click", "").endswith("#bilan")
              and sum(x.get("title") == "Santé des fichiers : 3 nouveaux" for x in m) == 1)
        t = par_titre.get("Meilleure qualité : Tears of Steel") or {}
        verif("« rien ne change » : observation, priorité 1", t.get("priority") == 1 and "observation" in t.get("tags", []))
        a = par_titre.get("Titre é") or {}
        verif("titre inconnu : ancien format (priorité de l'appelant, étiquettes de l'appelant)", a.get("priority") == 4 and a.get("tags") == ["a"])
        verif("aucune adresse 10.0.0.x dans les liens", not any("10.0.0." in (x.get("click") or "") for x in m))
        verif("titre harmonisé (pluriel)", lc.titre_propre("Langues : 3 nouveau(x) defaut(s)") == "Langues : 3 nouveaux défauts"
              and lc.titre_propre("Alerte pile media : 1 point(s)") == "Alerte pile média : 1 point")
        print("\nMessages obtenus (dernière version de chaque suite) :")
        for x in m:
            print("  [%s] %-38s | %s | %s" % (x.get("priority", 3), x.get("title"), ",".join(x.get("tags", [])), (x.get("message") or "").replace("\n", " / ")[:70]))
        conteneur("essai-ntfy-relais", PORT_RELAIS, "http://127.0.0.1:%d" % PORT_AMONT)
        req = urllib.request.Request("http://127.0.0.1:%d/media" % PORT_RELAIS, "Corps PRIVE-XYZ".encode(), {"Title": "Titre PRIVE-XYZ"})
        urllib.request.urlopen(req, timeout=5).read(); time.sleep(2)
        brut = repr(recu)
        verif("relais amont : un seul appel, corps vide, ni titre ni texte (identifiant X-Poll-Id seulement)",
              len(recu) == 1 and recu[0][2] == b"" and "PRIVE-XYZ" not in brut and "X-Poll-Id" in recu[0][1])
    finally:
        for n in ("essai-ntfy-lib", "essai-ntfy-relais"):
            subprocess.run(["docker", "rm", "-f", n], capture_output=True)
        srv.shutdown()
    print("\n%s" % ("tous les essais passent" if not echecs else "%d échec(s)" % len(echecs)))
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main())
