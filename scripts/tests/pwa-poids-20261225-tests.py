#!/usr/bin/env python3
"""pwa-suite-20261224 (lot 4, poids à l'ouverture) : garde-fous HORS LIGNE (lecture des fichiers, aucun réseau).
- Ce qui n'est pas la vitrine (Bilan, récap, assistant, ARTE, « À ton retour ») est marqué data-plus-tard et sort du premier paquet ;
- le serveur en fait un second fichier (/paquet_suite.js), chargé après l'ouverture, même ordre, et servi comme le premier (hors ligne : cache) ;
- aucun script de la vitrine n'est différé ; le rayon « Ma liste » ne relit plus la liste (un seul appel).
Usage : python3 -I pwa-poids-20261225-tests.py [DOSSIER_APP]"""
import os, re, sys

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


p, s, v, sw = lire("page.html"), lire("serveur.py"), lire("vitrine.js"), lire("sw.js")
plus_tard = re.findall(r'<script data-plus-tard src="/([a-z_]+\.js)\?v=', p)
verifier("différés : Bilan, récap, assistant, ARTE, À ton retour (dans cet ordre)", plus_tard[:5] == ["retro.js", "recap.js", "assistant.js", "arte.js", "retour.js"])
normaux = re.findall(r'<script src="/([a-z_]+\.js)\?v=', p)
verifier("la vitrine reste dans le premier paquet (design, affiche, tv, tvlg, options, regarder, vitrine, intel)",
         all(x in normaux for x in ("design.js", "affiche.js", "tv.js", "tvlg.js", "options.js", "regarder.js", "vitrine.js", "intel.js")))
verifier("aucun script n'est à la fois normal et différé", not set(plus_tard) & set(normaux))
ms = list(re.finditer(r'<script src="/([a-z_]+\.js)\?v=[^"]*"></script>', p))
ms = [m for m in ms if m.group(1) != "profils.js"]
entre = p[ms[0].start():ms[-1].end()]
verifier("le premier paquet reste d'un seul tenant (seulement des balises et des commentaires entre)",
         not re.sub(r'<script src="/[a-z_]+\.js\?v=[^"]*"></script>|<!--.*?-->|\s+', "", entre, flags=re.S))
verifier("serveur : second paquet construit, chargé après « load », servi depuis la mémoire",
         '<script data-plus-tard src=' in s and 'addEventListener("load"' in s and 'chemin == "/paquet_suite.js"' in s and "def paquet_suite" in s)
verifier("hors ligne : les .js de la page passent par le cache du service worker", "/\\.(js|png|webmanifest)$/" in sw)
verifier("« Ma liste » : un seul appel (la liste de la page sert au rayon)", "/w/ma-liste" not in v and "window.rendreListe=function" in v)
print("poids : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
