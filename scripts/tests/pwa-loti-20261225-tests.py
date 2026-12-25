#!/usr/bin/env python3
"""pwa-suite-20261224 (lot I, étude inspiration-c411-20261225) : lexique au toucher (n° 1), doublage en clair (n° 3), fiabilité en mots (n° 6).
Essai HORS LIGNE : lecture des fichiers de la page et fonctions pures ; aucune requête.
Usage : python3 -I pwa-loti-20261225-tests.py [DOSSIER_APP]"""
import importlib, json, os, re, subprocess, sys, tempfile

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
os.environ["DEMANDES_ETAT"] = os.path.join(tempfile.mkdtemp(prefix="pwa-loti-"), "etat.db")
sys.path.insert(0, APP)
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


# textes : un seul fichier, évalué par node (aucun réseau)
src = lire("lexique_textes.js")
out = subprocess.run(["node", "-e", "const window={};" + src + ";process.stdout.write(JSON.stringify({L:window.LEXIQUE,D:window.DOUBLAGE,F:window.FIABILITE,V:window.LEXIQUE_VARIANTES||{}}))"],
                     capture_output=True, text=True, timeout=30)
T = json.loads(out.stdout or "{}")
L, D, F = T.get("L") or {}, T.get("D") or {}, T.get("F") or {}
verifier("lexique vérifié : 66 mots en quatre familles, Remux et Dolby Vision sous leur nom de page", len(L) >= 66 and {v["g"] for v in L.values()} == {"langue", "image", "son", "origine"}
         and "Remux" in L and "Dolby Vision" in L and "REMUX" not in L and "DV" not in L)
verifier("VF2 et HYBRID sûrs (sans « En général »), CUSTOM prudent", L["CUSTOM"]["c"].startswith("En général") and not L["VF2"]["c"].startswith("En général")
         and not L["HYBRID"]["c"].startswith("En général"))
verifier("certitude dite seulement quand elle n'est pas « sûr »", "cert" not in L["VF2"] and L["CUSTOM"].get("cert") == "usage courant")
verifier("DTS:X : on n'écrit pas que la barre le joue", "à vérifier" in L["DTS:X"].get("toi", "") and "Ta barre de son le joue" not in L["DTS:X"].get("toi", ""))
verifier("variantes reliées à un mot existant ; « VF » seul n'est pas une variante (texte de la page)", all(k in L for k in T.get("V", {}).values()) and "VF" not in T.get("V", {}))
verifier("doublage en clair : France, Québec, les deux, FRENCH non deviné", D.get("VFF") == "Doublage de France" and D.get("VFQ") == "Doublage du Québec"
         and D.get("VF2") == "Les deux doublages, France et Québec" and D.get("VFI") == "Doublage international" and D.get("VF") == "Français")
verifier("fiabilité en mots, aucun vocabulaire de partage", F.get("prete") == "Prête tout de suite" and "{age}" in F.get("parue", "")
         and not re.search(r"(?i)seed|source|pair|ratio|torrent|tracker|leech", json.dumps(T, ensure_ascii=False)))
verifier("aucune version allégée proposée : le lexique le dit", "ne la prend pas" in L["HDLight"]["toi"])
# serveur : fiabilité, nombre de sources jamais envoyé
importlib.import_module("versions_lib")
VS = importlib.import_module("versions")
v = {"id": "x", "cache": "oui", "nom": "Film.2019.REPACK.MULTi.VFF.2160p", "age_j": 213, "seeders": 2}
p = VS.publique(v)
verifier("réponse : « seeders » retiré, « rare » à la place", "seeders" not in p and {"k": "rare"} not in p["fiab"][:0] and [f["k"] for f in p["fiab"]] == ["prete", "corrigee", "parue"])
verifier("âge en mots (7 mois)", p["fiab"][2]["age"] == "7 mois" and VS._age_txt(3) == "3 jours" and VS._age_txt(900) == "2 ans")
verifier("au plus trois pastilles ; « rare » sous le seuil", [f["k"] for f in VS.fiabilite({"seeders": 1, "age_j": 10})] == ["parue", "rare"])
verifier("version possédée : pas de pastille de disponibilité", VS.fiabilite({"actuelle": True, "cache": "oui", "age_j": 3, "seeders": 0}) == [])
verifier("doublage : vf_type transmis par enrichir()", '"vf_type": a["langues"].get("vf_type")' in lire("versions.py"))
verifier("versions.js : plus de ligne « Sources », doublage et pastilles", 'kv("Sources"' not in lire("versions.js") and "window.DOUBLAGE" in lire("versions.js")
         and "window.FIABILITE" in lire("versions.js"))
js = lire("lexique.js")
verifier("lexique au toucher : étiquette soulignée (bouton, 44 px), bulle de trois lignes", ".lx::after{content:\"\";position:absolute;inset:-14px -6px}" in js
         and "class=\"toi\"" in js and "window.LEXIQUE" in js)
verifier("lexique complet dans Plus › Aide", 'data-ao="lexique"' in js and "window.ouvrirAide=" in js)
verifier("chargés après l'affichage", 'data-plus-tard src="/lexique_textes.js' in lire("page.html") and 'data-plus-tard src="/lexique.js' in lire("page.html"))
print(f"lot I : {OK} ok, {KO} échec(s)")
sys.exit(1 if KO else 0)
