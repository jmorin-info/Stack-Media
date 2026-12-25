#!/usr/bin/env python3
"""pwa-suite-20261224 (lot 5) : essais HORS LIGNE de « Ma façon de regarder » (facon.py, facon.js, notes.js), de « Ton guide » (guide.js)
et du lot C de la revue design (n° 16 et 17). Dossier de profils temporaire ; aucun réseau, aucun service, aucune écriture réelle.
Usage : python3 -I pwa-lot5-20261225-tests.py [DOSSIER_APP]"""
import importlib, json, os, re, sys, tempfile

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
TMP = tempfile.mkdtemp(prefix="pwa-lot5-")
os.environ["DEMANDES_ETAT"] = os.path.join(TMP, "etat.db")
sys.path.insert(0, APP)
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


F = importlib.import_module("facon")
verifier("façon : dossier de profils temporaire", F.DOSSIER == os.path.join(TMP, "profils"))
d = F.lire("parent")
verifier("façon : par défaut streaming, qualité maximale dite, édition dite", d["garder"] == "streaming" and "meilleure" in d["qualite"] and "IMAX" in d["edition"])
verifier("façon : « favoris » enregistré pour un adulte", F.ecrire("parent", "favoris") and F.lire("parent")["garder"] == "favoris")
verifier("façon : un profil n'écrase pas l'autre", F.ecrire("autre", "streaming") and F.lire("parent")["garder"] == "favoris" and F.lire("autre")["garder"] == "streaming")
verifier("façon : profil Enfants refusé", F.ecrire("enfants", "favoris") is False and F.lire("enfants")["garder"] == "streaming")
verifier("façon : valeur inconnue refusée (aucune « version allégée » possible)", F.ecrire("parent", "allegee") is False and F.lire("parent")["garder"] == "favoris")
with open(os.path.join(F.DOSSIER, F.FICHIER), "w") as f:
    f.write("{abîmé")
verifier("façon : fichier illisible -> réglage par défaut, sans erreur", F.lire("parent")["garder"] == "streaming")

s, p, n, fj, g, dz = lire("serveur.py"), lire("page.html"), lire("notes.js"), lire("facon.js"), lire("guide.js"), lire("design.js")
verifier("serveur : routes GET et POST /w/facon, fichiers servis", s.count("facon.route(self,") == 2 and '"/facon.js"' in s and '"/guide.js"' in s)
verifier("page : façon et guide chargés après l'ouverture (second paquet)", re.search(r'data-plus-tard src="/facon\.js\?v=\d+"', p) and re.search(r'data-plus-tard src="/guide\.js\?v=\d+"', p))
verifier("POST façon : en-tête maison, JSON et origine exigés", "X-Requested-With\") == \"demandes\"" in lire("facon.py") and "origine_ok()" in lire("facon.py"))
verifier("notes : « favoris » garde un FILM adoré sans question, sinon la proposition reste",
         n.count("garderFavori(o)") == 3 and "o.type==='movie'&&window.faconFavoris" in n and 'o.type==="movie"&&window.faconFavoris' in n and "else suggestion(b,FICHE.d.statut)" in n)
verifier("façon.js : rien pour le profil Enfants ; échec d'enregistrement dit simplement", "enf()" in fj and "Réglage non enregistré" in fj)
verifier("guide : trois guides (enfant, adulte, titulaire), nom lu dans le registre", all(x in g for x in ("const ENFANT=", "const ADULTE=", "const TITULAIRE=", "profils-reg")))
noms = set()
try:
    with open("/srv/media-stack/config/demandes/data/profils/profils.json", encoding="utf-8") as f:
        noms = {x.get("nom", "") for x in json.load(f).get("profils", []) if x.get("id") not in ("parent", "enfants")}
except (OSError, ValueError):
    pass
verifier("aucun prénom du foyer écrit dans le guide ni la façon (hors titulaire)", not any(x and len(x) > 2 and (x in g or x in fj) for x in noms))
verifier("guide : aucun nom de service ni d'indexeur", not re.search(r"Radarr|Sonarr|Prowlarr|AllDebrid|C411|Kodi|indexeur", g + fj))
verifier("lot C n° 16 : coche et pouls joués au passage à « choisi » seulement", 'attributeFilter:["aria-pressed"],attributeOldValue:true' in dz and "button.liste.m-vient svg{animation:m-coche" in dz)
verifier("lot C n° 17 : chiffres alignés, titres équilibrés", "font-variant-numeric:tabular-nums" in dz and "text-wrap:balance" in dz)
verifier("réduire les animations : coche et pouls coupés", "button.liste.m-vient svg,.nt-rang button.m-vient svg{animation:none}" in dz)
vj, mj = lire("voyage.js"), lire("mobile.js")
verifier("voyage : trois films au plus, sur l'appareil, rien pour Enfants", "const MAX=3" in vj and "localStorage" in vj and "enf()" in vj)
verifier("voyage : toujours l'original (bouton de la fiche), jamais de version allégée", "window.mobileTelecharger" in vj and "window.mobileTelecharger=" in mj and not re.search(r"allég|mobile/convertir|/w/mobile/m/", re.sub(r"/\*.*?\*/", "", vj, flags=re.S)))
verifier("voyage : dit honnêtement que le téléphone ne télécharge pas seul la nuit", "ne peut pas les faire seul pendant la nuit" in vj)
verifier("voyage : aucune écriture vers la station", not re.search(r'method:"POST"|post\(', vj))
verifier("feuilles du lot 5 : classe propre (les modules de Réglages ne s'y greffent pas)", 'classList.add("d-aux")' in vj and 'classList.add("d-aux")' in g and 'dialog#d-reglages[open]' in fj)
print(f"lot 5 : {OK} ok, {KO} échec(s)")
sys.exit(1 if KO else 0)
