#!/usr/bin/env python3
"""liens-20261226 : liens vers un autre port (catalogue complet 3579, santé 3010, page en HTTPS, agenda) selon l'adresse par laquelle la page est ouverte.
Les fonctions sont lues dans page.html et exécutées par node pour les 5 origines ; hors ligne, aucune requête. Nom d'exemple : le vrai n'est jamais écrit ici.
Usage : python3 -I pwa-liens-20261226-tests.py [DOSSIER_APP]"""
import glob, json, os, re, shutil, subprocess, sys

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


P, S = lire("page.html"), lire("serveur.py")
N = "poste.exemple.ts.net"
bloc = re.search(r"const NOM_DISTANT=.*?(?=\$\(\"#ombi\"\)\.href)", P, re.S)
verifier("les fonctions communes sont dans la page", bool(bloc))
node = shutil.which("node") or next(iter(glob.glob(os.path.join(ICI, "../../outils/venv-playwright/lib/python3*/site-packages/playwright/driver/node"))), "")
# (origine, service attendu, page HTTPS attendue, agenda attendu)
CAS = [("http://10.0.0.10:8480", "http://10.0.0.10:%s/", "https://10.0.0.10:8484/", "webcal://10.0.0.10:8480/w/sorties/agenda.ics"),
       ("https://10.0.0.10:8484", "http://10.0.0.10:%s/", "https://10.0.0.10:8484/", "webcal://10.0.0.10:8480/w/sorties/agenda.ics"),
       ("https://media.maison:8484", "http://media.maison:%s/", "https://media.maison:8484/", "webcal://media.maison:8480/w/sorties/agenda.ics"),
       ("http://poste:8480", "https://" + N + ":%s/", "https://" + N + ":8484/", "webcal://" + N + ":8480/w/sorties/agenda.ics"),
       ("https://" + N + ":8484", "https://" + N + ":%s/", "https://" + N + ":8484/", "webcal://" + N + ":8480/w/sorties/agenda.ics")]
if bloc and node:
    js = """const C=%s;const R=C.map(([o,nom])=>{const location=new URL(o),document={querySelector:()=>({content:nom})};
      return new Function("location","document",%s+';return [lienService(3579),lienService(3010),lienPage(true),lienPage(false,"/w/sorties/agenda.ics").replace(/^http:/,"webcal:")]')(location,document)});
      console.log(JSON.stringify(R))""" % (json.dumps([[c[0], N] for c in CAS] + [["https://" + N + ":8484", ""], ["http://10.0.0.10:8480", ""]]), json.dumps(bloc.group(0)))
    p = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=30)
    try:
        R = json.loads(p.stdout)
    except ValueError:
        R = []
    verifier("exécution par node", len(R) == len(CAS) + 2, p.stderr)
    for c, r in zip(CAS, R):
        verifier("depuis %s" % c[0], r == [c[1] % 3579, c[1] % 3010, c[2], c[3]], r)
    if len(R) > len(CAS):
        verifier("nom non fourni par le serveur : l'adresse ouverte sert", R[-2][0] == "https://" + N + ":3579/" and R[-1][0] == "http://10.0.0.10:3579/", R[-2:])
else:
    verifier("node disponible", bool(node))
# aucun autre lien bâti à la main
mauvais = []
for f in sorted(os.listdir(APP)):
    if f.endswith((".js", ".html")):
        for i, l in enumerate(lire(f).split("\n"), 1):
            if re.search(r"location\.protocol\s*\+|\$\{location\.protocol\}|\$\{(esc\()?location\.host\b|\$\{location\.hostname\}:|location\.hostname\s*\+\s*[\"']:", l):
                mauvais.append("%s:%d" % (f, i))
verifier("aucun lien bâti sur le protocole ou l'hôte de la page ailleurs", not mauvais, mauvais)
verifier("aucun nom Tailscale réel dans la page", not re.search(r"\.tail[0-9a-f]+\.ts\.net", "".join(lire(f) for f in os.listdir(APP) if f.endswith((".js", ".html", ".py")))))
m = re.search(r"def nom_distant\(.*?\n    return \"\"\n", S, re.S)
verifier("le serveur remplit le nom", bool(m) and "page.replace('<meta name=\"nom-distant\"" in S and '<meta name="nom-distant" content="">' in P)
if m:
    g = {"re": re, "E": {}}
    exec(m.group(0), g)
    f = g["nom_distant"]
    verifier("nom lu dans les hôtes admis, jamais autre chose", f("poste:8484, %s:8484,x" % N.upper()) == N and f("") == "" and f('a"><script>.ts.net:8484') == "" and f("poste:8480") == "", f("poste:8484,%s:8484" % N))
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
