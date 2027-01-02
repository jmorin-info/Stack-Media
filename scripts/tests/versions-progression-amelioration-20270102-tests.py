#!/usr/bin/env python3
"""Essai hors ligne : progression de « Chercher une meilleure qualité » sur la fiche d'un film (02/01/2027).
options.py joint tele["amelioration"] (état du ticket, via demandes()) ; options.js l'affiche sous le bouton (bouton désactivé en cours).
Usage : MEDIA_STACK_RACINE=<worktree> python3 -I scripts/tests/versions-progression-amelioration-20270102-tests.py"""
import os, re, subprocess, sys
R = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
APP = os.path.join(R, "config/demandes/app")
oj = open(os.path.join(APP, "options.js"), encoding="utf-8").read()
op = open(os.path.join(APP, "options.py"), encoding="utf-8").read()
echecs = []
def verifier(n, ok):
    print(("ok    " if ok else "ECHEC ") + n)
    if not ok: echecs.append(n)
verifier("options.py joint tele['amelioration']", 'tele["amelioration"]' in op and '"en_cours"' in op)
verifier("options.js : fonction ameliorationEtat et bouton désactivé en cours", "function ameliorationEtat" in oj and 'amelioration.en_cours?" disabled"' in oj)
# rendu réel de la carte par node
m = re.search(r"function ameliorationEtat.*?\n\}\n", oj, re.S); c = re.search(r"function carteTele\(o,T,code\)\{.*?\n  if\(T\.en_cours\)", oj, re.S)
verifier("fonctions extraites", bool(m and c))
if not (m and c): sys.exit(1)
corps = c.group(0).rsplit("\n  if(T.en_cours)", 1)[0] + "\n}"
def rendre(T):
    js = ("const esc=s=>String(s??''),ic=()=>'',pvBadge=()=>'',audioTxt=()=>'';%s\n%s\nconsole.log(carteTele({id:1},%s,''))" % (m.group(0), corps, T))
    p = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    return p.stdout if p.returncode == 0 else "ERR " + p.stderr[:300]
base = '{present:true,fichier:{qualite:"x"},ameliorer:true%s}'
h = rendre(base % ",amelioration:{etat:'Recherche en cours',code:'recherche',progres:40,en_cours:true}")
verifier("en cours : bouton désactivé, texte et barre à 40 %", "disabled" in h and "Recherche en cours" in h and "width:40%" in h)
h = rendre(base % ",amelioration:{etat:'Échec',code:'echec',progres:0,en_cours:false}")
verifier("échec : texte, bouton actif, pas de barre", "Échec" in h and "disabled" not in h and "barre" not in h)
h = rendre(base % "")
verifier("sans ticket : ni texte ni barre, bouton actif", "data-o-amel" not in h and "barre" not in h and "disabled" not in h and 'data-o="ameliorer"' in h)
print("\n%d échec(s)" % len(echecs)); sys.exit(1 if echecs else 0)
