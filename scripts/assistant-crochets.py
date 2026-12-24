#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pose (idempotente) des crochets de l'assistant cinéma et du HTTPS dans serveur.py et page.html de media-demandes (assistant-20261219).
usage : python3 -I scripts/assistant-crochets.py --simuler|--appliquer|--retour [dossier_app]   (défaut : config/demandes/app)
À lancer SOUS DEMANDES-VERROU (d'autres chantiers modifient ces fichiers) ; --retour retire seulement les lignes marquées « assistant-20261219 »."""
import os, re, sys

APP = sys.argv[2] if len(sys.argv) > 2 else "/srv/media-stack/config/demandes/app"
M = "assistant-20261219"
CROCHETS = [   # (fichier, ancre (regex, ligne entière), position, texte ; indentation reprise de l'ancre)
    ("serveur.py", r"import tv\b.*", "apres",
     "import assistant   # « Demande à l'assistant » (%s) : /w/assistant, /w/assistant/etat, /api/assistant, /ca-maison.crt\n"
     "import tls   # HTTPS de la maison, port 8443 du conteneur publié en 8484 (%s) : même gestionnaire que le port HTTP" % (M, M)),
    ("serveur.py", r"def log\(m\):", "avant",
     "STATIQUES[\"/assistant.js\"] = (\"assistant.js\", \"text/javascript\")   # %s\n\n" % M),
    ("serveur.py", r"if tv\.route\(self, \"GET\", chemin\):.*", "avant",
     "if assistant.route(self, \"GET\", chemin):   # %s\n    return" % M),
    ("serveur.py", r"if tv\.route\(self, \"POST\", self\.path\.split\(\"\?\"\)\[0\]\):.*", "avant",
     "if assistant.route(self, \"POST\", self.path.split(\"?\")[0]):   # %s\n    return" % M),
    ("serveur.py", r"tv\.init\(.*", "apres",
     "assistant.init({\"log\": log, \"arr\": arr})   # %s\ntls.demarrer(H, log)   # %s : HTTPS (8484 sur la station ; certificat de l'autorité de la maison)" % (M, M)),
    ("page.html", r"<script src=\"/tv\.js.*", "apres",
     "<script src=\"/assistant.js?v=1\"></script><!-- %s : Demande à l'assistant (assistant.py), micro, actions TV confirmées -->" % M),
]


def poser(lignes, ancre, pos, texte):
    rx = re.compile(r"^(\s*)" + ancre + r"$")
    idx = [i for i, l in enumerate(lignes) if rx.match(l.rstrip("\n"))]
    if len(idx) != 1:
        raise SystemExit("ancre introuvable ou ambiguë (%d) : %s" % (len(idx), ancre))
    i = idx[0]
    ind = rx.match(lignes[i].rstrip("\n")).group(1)
    bloc = [ind + t + "\n" if t else "\n" for t in texte.split("\n")]
    return lignes[:i] + bloc + lignes[i:] if pos == "avant" else lignes[:i + 1] + bloc + lignes[i + 1:]


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("--simuler", "--appliquer", "--retour"):
        raise SystemExit(__doc__)
    for nom in ("serveur.py", "page.html"):
        p = os.path.join(APP, nom)
        lignes = open(p, encoding="utf-8").readlines()
        deja = any(M in l for l in lignes)
        if mode == "--retour":
            neuf = []
            sauter = False
            for l in lignes:
                if sauter:                     # « return » qui suit un crochet de route
                    sauter = False
                    if l.strip() == "return":
                        continue
                if M in l:
                    sauter = "assistant.route" in l
                    continue
                neuf.append(l)
        elif deja:
            print("%s : crochets déjà posés" % nom)
            continue
        else:
            neuf = lignes
            for f, a, pos, t in CROCHETS:
                if f == nom:
                    neuf = poser(neuf, a, pos, t)
        print("%s : %+d ligne(s)" % (nom, len(neuf) - len(lignes)))
        if mode != "--simuler" and neuf != lignes:
            tmp = p + ".tmp-assistant"
            open(tmp, "w", encoding="utf-8").writelines(neuf)
            os.chmod(tmp, 0o644)
            os.replace(tmp, p)


if __name__ == "__main__":
    main()
