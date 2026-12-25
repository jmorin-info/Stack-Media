#!/usr/bin/env python3
"""pwa-suite-20261224 (lot 3, mouvement) : garde-fous HORS LIGNE (lecture des fichiers de la page, aucun navigateur, aucun réseau).
Les essais de comportement (feuille au doigt, fermeture animée, fondu de la une, transition affiche → fiche, CLS) sont faits au navigateur
par la sonde du chantier et par scripts/pwa-avant-livrer.sh ; ici on vérifie que les garde-fous restent en place.
Usage : python3 -I pwa-mouvement-20261225-tests.py [DOSSIER_APP]"""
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


d, p, v, r = lire("design.js"), lire("page.html"), lire("vitrine.js"), lire("retour.js")
verifier("jetons de la revue posés (120/200/320/480 ms, quatre courbes, --t et --t-l en alias)",
         "--m-vite:120ms;--m-base:200ms;--m-ample:320ms;--m-lent:480ms" in d and "--c-ressort:" in d and "--t:var(--m-vite);--t-l:var(--m-base)" in d)
verifier("retour tactile : écouteur passif (Safari iOS) et appui sans délai", 'addEventListener("touchstart",()=>{},{passive:true})' in d and "transform:scale(.97);transition-duration:0s" in d)
verifier("« réduire les animations » : animations et transitions coupées", re.search(r"prefers-reduced-motion: reduce\)\{\s*\*,\*::before,\*::after\{animation-duration:\.01ms", d) is not None)
verifier("fermeture animée : immédiate si « réduire les animations », page cachée ou fermeture par le geste",
         "moins()" in d and "document.hidden" in d and "dl._dSansAnim" in d)
verifier("fermeture animée : « open » faux pendant la sortie (if(!x.open)x.showModal() rouvre)", "get(){return this._dSort?false:po.get.call(this)}" in d)
verifier("rouvrir pendant la sortie annule la fermeture (feuille() et showModal)", d.count("clearTimeout(dl._dSort)") + d.count("clearTimeout(this._dSort)") >= 2)
verifier("feuille au doigt : seuil d'un tiers et vitesse", "dy>h/3||v>.5" in d and "touchmove" in d)
verifier("feuille au doigt : le contenu défile tant qu'il n'est pas en haut", "sc.scrollTop>0" in d)
verifier("une : fondu 480 ms et segments de progression 9 s", "d-une-anc" in d and "animation:d-seg 9s linear" in d)
verifier("affiche → fiche : transition de vue seulement si prise en charge, sinon ouverture habituelle",
         'typeof document.startViewTransition==="function"' in d and "return of.apply(this,arguments)" in d)
verifier("n° 9 : rien n'est peint avant le style (garde de 2,5 s au plus)", 'id="d-pre"' in p and "2500" in p and 'getElementById("d-pre")' in d)
verifier("n° 9 : rangement de l'accueil avant la peinture (micro-tâche, pas de minuterie)", "if(!occupe)ranger()}).observe(acc" in v)
verifier("n° 9 : « À ton retour » posée directement à sa place", "acc.appendChild(c)}" in r)
print("mouvement : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
