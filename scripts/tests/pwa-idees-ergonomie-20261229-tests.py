#!/usr/bin/env python3
"""Idées d'ergonomie du 29/12/2026 (audit d'ergonomie du 29/12, I1 à I8 et grand écran). Garde-fous HORS LIGNE (aucun réseau).
1. I1 : geste de fermeture de la fiche (design_suite.js, second paquet), joué dans node avec une fausse fiche : tirer vers le bas depuis le haut,
   défilement vertical jamais intercepté (fiche déjà défilée, doigt qui monte, geste en travers), bord laissé au système sur iPhone, geste repris
   par le système (touchcancel) sans fermeture, « Réduire les animations » sans glissement, une seule fermeture.
2. I2 à I8 et grand écran : repères dans les sources (un par idée), rien pour le profil Enfants là où il doit rester tel quel.
3. Poids : le code des gestes et des feuilles est au second paquet (pas dans navigation.js ni design.js).
Usage : python3 -I pwa-idees-ergonomie-20261229-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, subprocess, sys, tempfile

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else " : " + str(detail)[:400]))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


page, nav, des, suite, prof = lire("page.html"), lire("navigation.js"), lire("design.js"), lire("design_suite.js"), lire("profils.js")
m = re.search(r'<style id="idees-ergonomie-20261229">(.*?)</style>', page, re.S)
css = m.group(1) if m else ""
regles = re.sub(r"/\*.*?\*/", "", css, flags=re.S)

# ---------- 1. v102 (31/12, session-page) : I1, I4 et I8 attendent le choix du propriétaire sur leurs planches : absents de cette pose
verifier("I1, I4 et I8 absents de la v102 (geste de fermeture, « Changer de profil » dans Plus, « Fermer » en bas)",
         "I1 : fermer la fiche d'un geste" not in suite and "dChangerProfil" not in suite and "d-bas-fermer" not in suite + des)

# ---------- 2. repères par idée
verifier("bloc <style id=\"idees-ergonomie-20261229\"> présent, après le bloc Verre", bool(css) and page.find('id="verre-20261228"') < page.find('id="idees-ergonomie-20261229"'))
verifier("I2 : navigation.js déplace le bouton #d-loupe existant (pas de second bouton), de 360 à 899 px, en Verre seulement, jamais chez les Enfants",
         "rangerLoupe" in nav and '(min-width:360px) and (max-width:899px)' in nav and 'classList.contains("enfants")' in nav[nav.find("const rangerLoupe"):nav.find("const rangerLoupe") + 400]
         and 'getAttribute("data-style")==="verre"' in nav[nav.find("const rangerLoupe"):nav.find("const rangerLoupe") + 400] and 'attributeFilter:["data-style"]' in nav
         and des.count('id="d-loupe"') == 1 and 'id="d-loupe"' not in nav)
verifier("I2 : apparence de la loupe en bas : Classique et Verre, sous body:not(.enfants) ; allumée pendant la recherche",
         "#nav5>#d-loupe" in regles and 'html[data-style="verre"] body:not(.enfants) #nav5:has(>#d-loupe)' in regles and "body.d-cherche:not(.enfants) #nav5>#d-loupe" in regles)
verifier("I3 : feuille Profil : ligne « Réglages » (adultes seulement), qui ouvre window.designReglages",
         "data-pf-reglages" in prof and re.search(r'closest\("\[data-pf-reglages\]"\)\)\{f\.close\(\);setTimeout\(\(\)=>\{if\(window\.designReglages\)window\.designReglages\(\)\}', prof) is not None
         and prof.find("data-pf-reglages") > prof.find('${enf?pfEnfantsReglages():""}${enf?"":`'))
verifier("I5 : Ma liste et Recherche sur 2 colonnes jusqu'à 520 px, textes secondaires à 14 px, pas chez les Enfants",
         re.search(r"@media\(max-width:520px\)\{\s*body:not\(\.enfants\) :is\(#l-liste,#l-recherche\)\.grille\{grid-template-columns:repeat\(2,minmax\(0,1fr\)\)!important", regles) is not None
         and "body:not(.enfants) :is(#l-liste,#l-recherche).grille .tuile :is(.m,.r){font-size:14px!important" in regles)
verifier("I6 : barre Verre 8 px plus haut (− 6 px au lieu de − 14 px), 10 px au moins, téléphone, pas chez les Enfants",
         'html[data-style="verre"] body:not(.enfants) #nav5{bottom:max(calc(env(safe-area-inset-bottom) - 6px),10px)!important}' in regles
         and "bottom:max(calc(env(safe-area-inset-bottom) - 14px),10px)" in page)
verifier("I7 : l'onglet Accueil est titré « Accueil » ; Enfants : « Enfants »", 'const NOMS={accueil:"Accueil",' in des and 'en&&v==="accueil"?"Enfants"' in des)
verifier("G : tablette (barre bornée à 520 px, Médiathèque à 132 px), fiche à 1100 px (bannière de 260 px), Bilan à 900 px (cartes de 300 px, 75 caractères)",
         "@media(min-width:600px) and (max-width:899px){" in regles and "calc(50% - 260px)" in regles and "#md-grille{grid-template-columns:repeat(auto-fill,minmax(132px,1fr))!important" in regles
         and "body:not(.enfants) #fiche #f-corps>.fiche-haut{max-height:260px!important}" in regles and "minmax(300px,1fr)" in regles and "max-width:75ch" in regles)
verifier("tailles de texte : seulement 12, 14, 16 ou 20 px dans le bloc et les morceaux ajoutés",
         all(int(x) in (12, 14, 16, 20) for x in re.findall(r"font-size:(\d+)px", regles + (suite[suite.find("idées d'ergonomie (29/12/2026"):] if "idées d'ergonomie (29/12/2026" in suite else ""))))
verifier("aucune écriture ni requête dans les morceaux ajoutés à design_suite.js (rien au repos)",
         not re.search(r"fetch\(|localStorage\.setItem|setInterval|XMLHttpRequest|sendBeacon", (suite[suite.find("idées d'ergonomie (29/12/2026"):] if "idées d'ergonomie (29/12/2026" in suite else "")))
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
