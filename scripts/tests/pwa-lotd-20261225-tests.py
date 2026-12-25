#!/usr/bin/env python3
"""pwa-suite-20261224 (lot D) : essais.
1. SÉCURITÉ : jamais un paramètre de clé non masqué (apikey=, api_key=, passkey=, key=, token=) dans un fichier écrit par la page ni dans une
   réponse : masque.py (hors ligne), versions._ecrire_json et le ticket « prendre » (dossier temporaire), puis LECTURE de tous les fichiers
   de données de la page (/srv/media-stack/config/demandes/data) et des réponses de la page en service (accueil, versions, À choisir).
   Aucune valeur n'est jamais affichée : seulement le chemin et le nombre.
2. « Tu perds : … » (pertes.py) : édition IMAX, piste française, autres langues, champ manquant dit ; cartes « À choisir » et confirmation ;
   feuille « Choisir la version » ; « Revenir à ma version d'avant » (ticket de retour, décision « revenir » écrite dans un dossier temporaire).
Usage : python3 -I pwa-lotd-20261225-tests.py [DOSSIER_APP]"""
import importlib, json, os, re, sys, tempfile, time, urllib.request

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
TMP = tempfile.mkdtemp(prefix="pwa-lotd-")
os.environ["DEMANDES_ETAT"] = os.path.join(TMP, "etat.db")
os.environ["A_CHOISIR"] = os.path.join(TMP, "a-choisir.json")
os.environ["A_CHOISIR_DECISIONS"] = os.path.join(TMP, "decisions")
os.environ["PISTES_AUDIO"] = os.path.join(TMP, "pistes-audio.json")
os.environ["A_CHOISIR_RETOURS"] = os.path.join(TMP, "retours.json")
sys.path.insert(0, APP)
OK = KO = 0
FAUX = "0123456789abcdef0123456789abcdef"          # fausse clé fabriquée pour l'essai


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


M = importlib.import_module("masque")
g = "https://exemple.invalid/api?t=get&id=42&apikey=" + FAUX
verifier("masque : la valeur de clé devient {secret:?}", M.chaine(g) == "https://exemple.invalid/api?t=get&id=42&apikey={secret:?}")
verifier("masque : passkey, token, api_key aussi ; un repère déjà posé reste", all(not M.contient_cle(M.chaine(u)) for u in (
    "x?passkey=" + FAUX, "x?a=1&token=" + FAUX, "x?api_key=" + FAUX)) and M.chaine("x?apikey={secret:C411_API_KEY}") == "x?apikey={secret:C411_API_KEY}")
verifier("masque : structures imbriquées, le reste intact", M.masquer({"a": [g, {"b": g}], "n": 3, "t": "S.W.A.T."}) == {
    "a": [M.chaine(g), {"b": M.chaine(g)}], "n": 3, "t": "S.W.A.T."})
verifier("contient_cle : détecte une clé en clair, pas un repère", M.contient_cle(g) and not M.contient_cle(M.chaine(g)))

for m in ("son_lib", "versions_lib"):
    importlib.import_module(m)
VS = importlib.import_module("versions")
os.makedirs(VS.FILE, exist_ok=True)
VS._ecrire_json(os.path.join(TMP, "t.json"), {"guid": g, "l": [g]})
with open(os.path.join(TMP, "t.json")) as f:
    brut = f.read()
verifier("versions._ecrire_json : aucun fichier écrit avec une clé en clair", not M.contient_cle(brut) and "{secret:?}" in brut)
src = lire("versions.py")
verifier("ticket « prendre » : guid écrit masqué (vers la ligne 697) et nom de l'indexeur gardé pour la station",
         '"guid": masque.chaine(p["guid"])' in src and '"indexeur": v.get("indexeur")' in src)
t = VS.deposer({"action": "prendre", "cle": "movie:1", "guid": g, "indexeur": "C411"})
with open(os.path.join(VS.FILE, t["id"] + ".json")) as f:
    verifier("deposer() : le ticket sur le disque ne contient pas la clé", not M.contient_cle(f.read()))
verifier("serveur : toute réponse JSON passe par le masque", re.search(r"corps = propre_sortie\(masque\.masquer\(corps\)\)", lire("serveur.py")))   # c0b988e : le masque est suivi du nettoyage des mots techniques

# --- lecture des données de la page (fichiers réels) et des réponses en service ----------------------------------------------
DATA = "/srv/media-stack/config/demandes/data"
if os.path.isdir(DATA):
    mauvais = []
    for r, _, fs in os.walk(DATA):
        for f in fs:
            p = os.path.join(r, f)
            try:
                if os.path.getsize(p) > 30e6:
                    continue
                with open(p, encoding="utf-8", errors="ignore") as fh:
                    if M.contient_cle(fh.read()):
                        mauvais.append(os.path.relpath(p, DATA))
            except OSError:
                pass
    verifier("fichiers de données : aucune clé en clair%s" % ((" (" + ", ".join(mauvais[:5]) + ")") if mauvais else ""), not mauvais)
ROUTES = ["/w/vue?profil=parent", "/w/vitrine", "/w/une", "/w/a-choisir", "/w/vient-de-sortir", "/w/regarder/versions?type=movie&tmdb=634649",
          "/w/regarder/versions?type=movie&tmdb=284053", "/w/intel/journal", "/w/retour"]
try:
    urllib.request.urlopen("http://127.0.0.1:8480/w/une", timeout=30).read()
    vivant = True
except Exception:
    vivant = False
if vivant:
    for r in ROUTES:
        try:
            req = urllib.request.Request("http://127.0.0.1:8480" + r, headers={"X-Requested-With": "demandes", "Cookie": "profil=parent"})
            b = urllib.request.urlopen(req, timeout=90).read().decode("utf-8", "ignore")
        except Exception as e:
            print("  (route %s illisible : %s)" % (r, str(e)[:60]))
            continue
        verifier("réponse %s : aucune clé en clair" % r, not M.contient_cle(b))
else:
    print("  (page injoignable : lecture des réponses sautée)")

# --- « Tu perds : … » --------------------------------------------------------------------------------------------------------
P = importlib.import_module("pertes")
x = P.carte({"edition": "IMAX"}, {"edition": "Remux du disque"}, "Rien de mesuré en moins.")
verifier("IMAX possédée, remux sans IMAX : « Tu perds : l'édition IMAX » même si la station dit « rien de mesuré »", "Tu perds : l'édition IMAX" in x["ligne"])
x = P.carte({"pistes": [[0, "fre", "DTS-HD MA", 5.1], [1, "eng", "TrueHD Atmos", 7.1]]}, {"pistes": [[0, "eng", "TrueHD Atmos", 7.1]]}, "Rien de mesuré en moins.")
verifier("VF possédée, candidate en VOSTFR : « la piste française »", x["elements"] == ["la piste française"] and x["complet"])
x = P.carte({"langues": ["fre", "eng", "ger"]}, {"langues": ["fre", "eng"]}, "Rien de mesuré en moins.")
verifier("une langue de moins : « des pistes d'autres langues (allemande) »", "des pistes d'autres langues (allemande)" in x["ligne"])
x = P.carte({}, {}, "")
verifier("champ « perd » et comparaison des pistes absents : dit, jamais une ligne vide", not x["complet"] and "Pas encore comparé par la station" in x["ligne"])
x = P.carte({}, {}, "Tu perds le son (DTS-HD MA 5.1 devient AC-3 5.1, mesuré) et peut-être l'édition IMAX (annoncée dans les noms, pas mesurée).",
            pistes={"perdues": []})
verifier("phrase de la station découpée en une ligne lisible", x["ligne"].startswith("Tu perds : le son (DTS-HD MA 5.1 devient AC-3 5.1, mesuré), peut-être l'édition IMAX"))
v = P.versions({"edition": "IMAX", "langues_audio": ["fre", "vo"], "audio_rang": 3}, {"edition": "", "langues_audio": ["vo"], "vf": False, "vostfr": True, "audio_rang": 6})
verifier("feuille des versions : remux VOSTFR face à une IMAX en VF : édition IMAX et piste française", v["elements"][:2] == ["l'édition IMAX", "la piste française"])
R = importlib.import_module("regarder")
with open(os.environ["A_CHOISIR"], "w", encoding="utf-8") as f:
    json.dump({"films": [{"cle": "634649-abcdef", "tmdb": 634649, "titre": "Essai", "possede": {"edition": "IMAX"}, "candidate": {"edition": "Remux"},
                          "gagne": "Tu gagnes une meilleure image.", "perd": "Rien de mesuré en moins.",
                          "autre": {"cle": "634649-fedcba", "edition": "IMAX", "perd": ""}},
                         {"cle": "1-aaaa", "tmdb": 1, "titre": "Essai 2", "possede": {}, "candidate": {}, "perd": "Tu perds la VF et l'édition IMAX.", "pertes": ["vf", "edition"],
                          "confirmer": "Tu perds la VF.", "a_confirmer": True, "a_revoir": "Fichier sans version originale."}]}, f)
a = R.a_choisir()
c0 = a["films"][0]
verifier("À choisir : la carte porte la ligne de perte (défaut et autre), les manques sont listés", "l'édition IMAX" in c0["perte"]["ligne"]
         and "Pas encore comparé" in c0["autre"]["perte"]["ligne"] and "634649-abcdef" in a["manques"])
js = lire("regarder.js")
c1 = a["films"][1]
verifier("carte complète de la station : « Tu perds : la VF, l'édition IMAX », rien de « non comparé », états passés", c1["perte"]["ligne"] == "Tu perds : la VF, l'édition IMAX."
         and c1["a_confirmer"] and c1["a_revoir"] == "Fichier sans version originale." and c1["pertes"] == ["vf", "edition"])
verifier("cartes : ligne « Tu perds » toujours affichée, la confirmation commence par elle", "const pl=v=>" in js and "${pl(x)}" in js and "${pl(x.autre)}" in js
         and '(b.dataset.perd||"Ce que tu perdrais n\'est pas indiqué par la station.")' in js)
verifier("versions.js : la confirmation de « Prendre » commence par la perte", "v.perte&&v.perte.ligne?v.perte.ligne" in lire("versions.js"))
# retour : retours.json de la station (fabriqué), puis décision « revenir » dans un dossier temporaire
tid = "20261225-040940-ach5ebc"
with open(os.environ["A_CHOISIR_RETOURS"], "w", encoding="utf-8") as f:
    json.dump({"films": [{"ticket": tid, "tmdb": 634649, "cle": "634649-retour", "remplace_le": "25/12/2026", "jusqu_au": "24/01/2027", "possible": True,
                          "gagne": "Tu retrouves l'édition IMAX.", "perd": "Tu perds le Dolby Vision.", "texte": {"nouveau": "4K · DV", "ancien": "4K · HDR10"}}]}, f)
rt = R.retour(634649)
verifier("retour : proposé avec la date limite, ce qu'il fait gagner et perdre (phrases de la station)", rt["possible"] and rt["jusque"] == "possible jusqu'au 24/01/2027"
         and rt["gagne"] == "Tu retrouves l'édition IMAX." and rt["perte"]["ligne"] == "Tu perds le Dolby Vision.")
verifier("retour : rien pour un film absent de retours.json", R.retour(284053) == {"possible": False})
ok, _ = R.decider("634649-retour", "revenir", "parent", tid)
with open(os.path.join(os.environ["A_CHOISIR_DECISIONS"], "634649-retour.json")) as f:
    d = json.load(f)
verifier("retour : decisions/<tmdb>-retour.json {decision revenir, ticket, profil, quand} ; la page n'exécute rien",
         ok and d["decision"] == "revenir" and d["ticket"] == tid and d["cle"] == "634649-retour" and d["tmdb"] == 634649 and "quand" in d)
verifier("retour : ticket différent ou film sans retour refusé", not R.decider("634649-retour", "revenir", "parent", "20200101-000000-abc")[0]
         and not R.decider("284053-retour", "revenir", "parent")[0])
ok, _ = R.decider("634649-abcdef", "prendre", "parent", None, True)
with open(os.path.join(os.environ["A_CHOISIR_DECISIONS"], "634649-abcdef.json")) as f:
    verifier("prendre après la feuille « Tu perds » : confirme_perte transmis", ok and json.load(f).get("confirme_perte") is True)
verifier("cartes : état « à confirmer » et phrase « à revoir » de la station affichés ; confirme_perte envoyé", "À confirmer : " in js and "v.a_revoir" in js
         and 'confirme_perte:b.dataset.choix==="prendre"' in js)
verifier("retour : bouton dans « Versions et qualité » avec gains et pertes", 'data-choix="revenir"' in js and "Revenir à ma version d'avant" in js)
print(f"lot D : {OK} ok, {KO} échec(s)")
sys.exit(1 if KO else 0)
