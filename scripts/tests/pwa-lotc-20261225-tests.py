#!/usr/bin/env python3
"""pwa-suite-20261224 (lot C de la revue design) : essais.
1. Jamais un nom de fichier (« Titre.2021.MULTi.2160p.WEB… ») dans une réponse destinée à l'écran :
   - hors ligne : monde.nom_de_fichier() et « Vient de sortir » (monde.nouveautes) sur des données fabriquées ;
   - en service (si la page répond sur 127.0.0.1:8480) : LECTURE de toutes les routes de l'accueil ; échoue si une chaîne à points
     de type nom de fichier apparaît (hors adresses, clés techniques et liens).
2. Lot C : places de chargement, états vides, échelle typographique (12, 14, 16, 20, 28, 40), fiche, grand écran, une recadrée,
   « Pour le voyage » avec le .srt français, aucun nom d'indexeur à l'écran.
Usage : python3 -I pwa-lotc-20261225-tests.py [DOSSIER_APP]"""
import importlib, json, os, re, sys, tempfile, urllib.request

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
TMP = tempfile.mkdtemp(prefix="pwa-lotc-")
os.environ["SORTIES_DONNEES"] = TMP
sys.path.insert(0, APP)
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


M = importlib.import_module("monde")
NOMS = ["Black.Widow.2021.MULTi.VFF.AD.2160p.WEB.DV.HDR10Plus.EAC3.5.1.H265-BYOR", "Lost.S01E02.1080p.BluRay.x264-GRP", "Dune.Part.Two.2024.REMUX"]
PROPRES = ["S.W.A.T.", "Black Widow", "M.A.S.H.", "Mr. & Mrs. Smith", "Spider-Man : Brand New Day", "std.source.metadata.level5"]
verifier("nom de fichier reconnu (3 exemples)", all(M.nom_de_fichier(x) for x in NOMS))
verifier("titres propres jamais pris pour un nom de fichier (S.W.A.T., M.A.S.H.…)", not any(M.nom_de_fichier(x) for x in PROPRES))
with open(os.path.join(TMP, "nouveautes.json"), "w", encoding="utf-8") as f:
    json.dump({"elements": [{"cle": "a", "genre": "movie", "tmdb": 1, "titre": "Black Widow", "paru": NOMS[0]},
                            {"cle": "b", "genre": "movie", "tmdb": 2, "titre": NOMS[1]},
                            {"cle": "c", "genre": "movie", "tmdb": 3, "titre": "S.W.A.T.", "paru": "12/12"}]}, f)
n = M.nouveautes()
verifier("Vient de sortir : « paru » brut retiré, titre gardé", n and n[0]["titre"] == "Black Widow" and not n[0]["paru"])
verifier("Vient de sortir : une entrée dont le titre est un nom de fichier n'est pas montrée", all(x["titre"] != NOMS[1] for x in n))
verifier("Vient de sortir : un titre à points légitime et sa date restent", any(x["titre"] == "S.W.A.T." and x["paru"] == "12/12" for x in n))

# --- en service : lecture des routes de l'accueil -----------------------------------------------------------------------------
ROUTES = ["/w/vue?profil=parent", "/w/vitrine", "/w/une", "/w/vient-de-sortir", "/w/a-choisir", "/w/retour", "/w/intel/suite", "/w/intel/etat",
          "/w/intel/journal", "/w/arte", "/w/ma-liste", "/w/top-maison", "/w/calendrier"]
TECH = re.compile(r"(^|\.)(cle|id|lien|url|srt|image|poster|fanart|logo|video|chemin|fichier|nom_fichier|src|k|type)(\[\])?$")


def chaines(o, ch, out):
    if isinstance(o, dict):
        for k, v in o.items():
            chaines(v, ch + "." + str(k), out)
    elif isinstance(o, list):
        for v in o:
            chaines(v, ch + "[]", out)
    elif isinstance(o, str) and not TECH.search(ch) and not re.match(r"^(https?:|/|data:)", o):
        for mot in re.split(r"[\s«»()\[\],;:!?]+", o):
            if M.nom_de_fichier(mot.strip(". ")):
                out.append((ch, mot[:80]))


try:
    urllib.request.urlopen("http://127.0.0.1:8480/w/une", timeout=30).read()
    vivant = True
except Exception:
    vivant = False
if vivant:
    for r in ROUTES:
        try:
            req = urllib.request.Request("http://127.0.0.1:8480" + r, headers={"X-Requested-With": "demandes", "Cookie": "profil=parent"})
            d = json.load(urllib.request.urlopen(req, timeout=60))
        except Exception as e:
            print("  (route %s illisible : %s)" % (r, str(e)[:60]))
            continue
        out = []
        chaines(d, "", out)
        verifier("écran : aucun nom de fichier dans %s%s" % (r, (" : " + "; ".join("%s=%s" % x for x in out[:2])) if out else ""), not out)
else:
    print("  (page injoignable : lecture des routes de l'accueil sautée)")

# --- lot C --------------------------------------------------------------------------------------------------------------------
d, vj, mj, mp, vx = lire("design.js"), lire("voyage.js"), lire("mobile.js"), lire("mobile.py"), lire("versions.js")
verifier("n° 12 : places de chargement à la place de « Chargement… » et des roulettes", "function places(" in d and ".m-sq.carte{height:132px" in d and 'svg.ic:has(use[href="#i-loader-circle"]){display:none}' in d)
verifier("n° 12 : accueil sans réponse : état d'erreur calme au lieu d'une place qui respire sans fin", "Pas de connexion à la maison" in d and "window.echecChargement=function" in d)
verifier("n° 13 : états vides soignés (Ma liste, recherche, erreur)", all(x in d for x in ("Ta liste est vide", "function videSoigne(", ".m-vide>b{font-size:20px", "p.vide.injoignable")))
verifier("n° 10-11 : fondu des images depuis une teinte stable tirée du titre", "const teinte=" in d and ".tuile .vis[data-m-t]{background-color:hsl(var(--m-h,40) 22% 13%)" in d)
verifier("n° 3 : une sur téléphone : image large recadrée 4:5, affiche en repli", 'une.classList.toggle("d-une-large",!pc&&!!fond)' in d and "#d-une.d-une-large .d-une-img img{object-fit:cover;object-position:50% 20%}" in d)
verifier("n° 18 : « Version et pistes » ouvre la feuille « Versions et qualité »", "/^Version et pistes/" in d and '#f-corps .rg-entree' in d)
verifier("n° 20 : grand écran : largeur maximale et rails plus riches", "main{max-width:1680px;margin-inline:auto}" in d and "grid-auto-columns:216px" in d)
ECH = {12, 14, 16, 20, 28, 40}
hors = []
for nfi in sorted(os.listdir(APP)):
    if nfi.endswith(".js") or nfi == "page.html":
        for m in re.finditer(r"font-size:\s*([\d]*\.?[\d]+)(rem|px)(?![\w-])", lire(nfi)):
            px = float(m.group(1)) * (16 if m.group(2) == "rem" else 1)
            if 9 <= px <= 48 and round(px, 2) not in ECH:
                hors.append("%s:%s" % (nfi, m.group(0)))
verifier("n° 17 : toutes les tailles de texte sur l'échelle 12/14/16/20/28/40%s" % (" (" + ", ".join(hors[:4]) + ")" if hors else ""), not hors)
verifier("n° 17 : chiffres alignés sur les méta et compteurs", '[id^="c-"]{font-variant-numeric:tabular-nums}' in d)
verifier("voyage : .srt français de même nom quand la règle veut des sous-titres", "window.mobileSrt=" in mj and "d.st_fr_voulus" in mj and '".fr.srt"' in mj and "window.mobileSrt(d)" in vj and "def _srt_voyage" in mp)
verifier("feuille des versions : jamais le nom d'un indexeur", "v.indexeur" not in vx and "indexeur" not in re.sub(r"/\*.*?\*/", "", vx, flags=re.S).replace('source==="indexeur"', "").lower().replace("cette source", ""))
print(f"lot C : {OK} ok, {KO} échec(s)")
sys.exit(1 if KO else 0)
