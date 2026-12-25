#!/usr/bin/env python3
"""pwa-suite-20261224 (lot V) : écarts de la feuille « Versions et qualité » (plan/maquettes-interface-20261225/ECARTS.md, A1 à A7, B8, C1 à C6, D1 à D3)
et aucun nom d'outil à l'écran (« Bazarr », « débrideur »). Essai HORS LIGNE : fonctions pures et lecture du code ; aucune requête.
Usage : python3 -I pwa-lotv-20261225-tests.py [DOSSIER_APP]"""
import ast, importlib, os, re, sys

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
sys.path.insert(0, APP)
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


def chaines(n):
    """Textes littéraux d'un module Python (hors docstrings et commentaires)."""
    t = ast.parse(lire(n))
    docs = set()
    for x in ast.walk(t):
        if isinstance(x, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and x.body and isinstance(x.body[0], ast.Expr):
            docs.add(x.body[0].value)
    return [x.value for x in ast.walk(t) if isinstance(x, ast.Constant) and isinstance(x.value, str) and x not in docs]


importlib.import_module("versions_lib"), importlib.import_module("son_lib")
R = importlib.import_module("regarder")
fi = {"image": {"hdr_format": "Dolby Vision / SMPTE ST 2086"}, "court": "DV P7 MEL · CM 2.9"}
verifier("A1 : « Chez toi » en une phrase de résultat", R.chez_toi(fi, "VO : TrueHD Atmos 7.1 · sans perte") == "Ta TV l'affiche en Dolby Vision, ta barre joue l'Atmos."
         and R.chez_toi({"image": {"hdr_format": "SMPTE ST 2086"}}, "DTS-HD MA 5.1") == "Ta TV l'affiche en HDR10, ta barre reçoit le DTS tel quel."
         and R.chez_toi({}, "") == "")
import json, tempfile
with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "fiches"))
    with open(os.path.join(d, "fiches", "film-7.json"), "w", encoding="utf-8") as f:
        json.dump({"qualite": {"chez_toi": "Chez toi : son décodé par la box puis envoyé à ta barre."}}, f)
    with open(os.path.join(d, "fiches", "film-8.json"), "w", encoding="utf-8") as f:
        f.write("{illisible")
    R.FONCTIONS = d
    verifier("A1 : phrase « chez toi » des fonctions reprise sans « Chez toi : » ; absente ou illisible : rien",
             R.chez_toi_fonctions(7) == "Son décodé par la box puis envoyé à ta barre." and R.chez_toi_fonctions(8) == "" and R.chez_toi_fonctions(9) == "")
rp = lire("regarder.py")
verifier("A1 : le jargon (couche, Content Mapping, mode TV-led) passe sous « Tout le détail »", 'l["chaine_detail"]' in rp and "chaine_detail" in lire("regarder.js")
         and "Chaîne d'image" in lire("regarder.js"))
ecran = [s for n in ("versions.py", "vlc.py", "regarder.py", "versions_lib.py", "serie.py") for s in chaines(n)]
verifier("A2 : aucun nom d'outil dans les textes du serveur (Bazarr, débrideur, Sonarr, Radarr)",
         not [s for s in ecran if re.search(r"Bazarr|débrideur|AllDebrid", s)])
js = {n: lire(n) for n in os.listdir(APP) if n.endswith(".js")}
sans_com = {n: re.sub(r"/\*.*?\*/", "", s, flags=re.S) for n, s in js.items()}
verifier("A2 : aucun « Bazarr » ni « débrideur » hors commentaires dans les scripts de la page",
         not [n for n, s in sans_com.items() if re.search(r"Bazarr|débrideur", s)])
rj = js["regarder.js"]
verifier("A3 : une version déjà gardée n'est pas redite « existe ailleurs » ; « relevé pas disponible » seulement sans aucune carte",
         "const ailF=ail.filter" in rj and "connue===false&&!ailF.length&&!ch&&!(v.gardees||[]).length" in rj and "Gardée à côté de ta meilleure version${x.depuis?`, depuis le" in rj)
verifier("A4 : verdict avec icône et saut vers la version", 'class="rg-vt">${IC(' in rj and '#rg-ail0' in rj)
verifier("A6, A7 : dates courtes en lettres, phrase avec majuscule et point", "const dateC=" in rj and "esc(dateC(v.existante.releve).replace(/\\.$/,\"\"))" in rj and "phr(v.retour.message" in rj)
verifier("B8 : « Rien à décider pour l'instant. »", "Rien à décider pour l'instant." in rj)
verifier("C1, C3, C4, C5, C6 : laiton retiré des cartes, surtitre en capitales, surfaces, fermer sans fond, chevron", ".rg-v.rg-def{border-color:transparent}" in rj
         and "#rg-feuille .rg-v,#rg-feuille .rg-ff-c,#rg-choix .rg-v,#rg-choix .rg-ff-c,#rg-choix .rg-cl{border:0!important;background:var(--s2)}" in rj and "text-transform:uppercase;letter-spacing:.06em" in rj
         and "#rg-feuille .d-feuille-t .fermer{background:transparent!important}" in rj and 'Tout le détail ${IC("chevron-down")}' in rj)
dj = js["design.js"]
verifier("C2, D2 : poignée de 44 px, trait --t3 à 70 %", ".d-poignee{display:block;width:100%;height:44px;min-height:44px;" in dj and "background:var(--t3);opacity:.7}" in dj)
verifier("D1 : focus sur le titre à l'ouverture", "h.tabIndex=-1" in dj and 'h3[tabindex="-1"]:focus{outline:none!important' in dj and "h.focus({preventScroll:true})" in dj)
lj = js["lexique.js"]
verifier("A5, D3 : mots évidents non soulignés, zone de 44 px de large au moins", 'const EVIDENTS=new Set(["SD","2.0","VO","5.1"' in lj and "width:max(44px,calc(100% + 12px))" in lj)
sv = lire("serveur.py")
verifier("tickets d'amélioration : heure en texte tolérée (/w/vue et /w/demandes ne tombent plus en 500)",
         'for k in ("maj", "debut"):' in sv and "d[k] = float(d[k])" in sv)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
