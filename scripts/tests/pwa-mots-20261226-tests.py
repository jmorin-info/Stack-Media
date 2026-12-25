#!/usr/bin/env python3
"""pwa-suite-20261224, lot « erreurs et mots » (26/12) : aucune erreur interne ni nom d'outil à l'écran (ECARTS-2.md G1 à G14, V1 à V3),
restes du lot V (B1 à B3, B5 à B7, C1, C4, C5), correctifs prêts intégrés (heures calmes, réveil, moteur de critères, dates).
Essai HORS LIGNE : lecture du code de l'application et exécution des fonctions pures ; aucune requête, aucune écriture.
Usage : python3 -I pwa-mots-20261226-tests.py [DOSSIER_APP]"""
import filecmp, glob, json, os, re, sys

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


# mots qui ne doivent jamais arriver à l'écran (charte) ; « release » et « HTTP » en mot entier
INTERDITS = re.compile(r"Kodi|Radarr|Sonarr|Bazarr|Prowlarr|AllDebrid|\bOmbi\b|d[ée]brideur|indexeur|\brelease\b|\bHTTP \d|liste noire|Erreur interne|"
                       r"[A-Za-z]+(Error|Exception)\b|/api/", re.I)

print("1. serveur.py : une erreur interne devient un code de cause et une phrase")
src = lire("serveur.py")
bloc = src[src.index("class Erreur(Exception):"):src.index("class CorpsInvalide")]
JOURNAL = []
NS = {"re": re, "log": JOURNAL.append}
exec(compile(bloc, "serveur.erreurs", "exec"), NS)
Erreur, CAUSES, cause_de, dire, reponse, propre = (NS[k] for k in ("Erreur", "CAUSES", "cause_de", "dire_erreur", "reponse_erreur", "propre_sortie"))
verifier("les six causes de la maquette (station, tv, lien, demande, releve, delai) ont une phrase", all(CAUSES.get(k) for k in ("station", "tv", "lien", "demande", "releve", "delai")))
verifier("aucune phrase de cause ne porte un mot interdit", not any(INTERDITS.search(v) for v in CAUSES.values()))
CAS = [("HTTP 500 sur POST /api/v3/command", "station"), ("service injoignable ([Errno 111] Connection refused)", "station"),
       ("réponse illisible sur GET /api/v3/movie (JSONDecodeError)", "station"), ("Kodi injoignable (box en pause d'absence)", "tv_absente"),
       ("Kodi injoignable (timed out)", "tv"), ("Kodi : Invalid params.", "tv"), ("AllDebrid : MAGNET_INVALID", "lien"), ("Débrideur injoignable (ConnectionError)", "lien"),
       ("épisode inconnu de Sonarr", "station"), ("TimeoutError", "delai"), ("HTTP 404 (api.themoviedb.org)", "station")]
for texte, attendu in CAS:
    JOURNAL.clear()
    r = reponse(Erreur(texte), "essai")
    verifier("« %s » -> cause %s, phrase sans mot interdit, détail au journal" % (texte[:44], attendu),
             r.get("cause") == attendu and r["ok"] is False and not INTERDITS.search(r["message"]) and texte not in r["message"] and any(texte in l for l in JOURNAL), r)
r = reponse(Erreur("HTTP 500 sur POST /api/v3/series", "demande"))
verifier("la cause donnée à la levée prime sur le texte", r.get("cause") == "demande" and r["message"] == CAUSES["demande"])
r = reponse(Erreur("Ce titre n'est pas dans la médiathèque."))
verifier("une phrase de la maison passe telle quelle, sans cause", r == {"ok": False, "message": "Ce titre n'est pas dans la médiathèque."})
r = reponse(Erreur("film 12 introuvable"), "", "station", "erreur")
verifier("clé « erreur » et cause par défaut", r.get("erreur") == CAUSES["station"] and r.get("cause") == "station")
verifier("filet des réponses : un message technique d'échec est remplacé", propre({"ok": False, "message": "Échec : HTTP 503 sur GET /api/v3/queue"}) ==
         {"ok": False, "message": CAUSES["station"], "cause": "station"})
verifier("filet des réponses : « erreur » technique remplacée", propre({"erreur": "Kodi injoignable (None)"}).get("erreur") == CAUSES["tv"])
ok_ = {"ok": True, "message": "Lien copié : https://exemple.invalid/x"}
verifier("filet des réponses : une réussite, une liste, un texte ne sont pas touchés", propre(ok_) is ok_ and propre([1]) == [1] and propre("x") == "x" and propre(None) is None)
verifier("filet des réponses : types inattendus tolérés (message nul, nombre, liste)", propre({"ok": False, "message": None}) == {"ok": False, "message": None}
         and propre({"ok": False, "message": 3, "erreur": ["x"]}) == {"ok": False, "message": 3, "erreur": ["x"]})
verifier("le filet est posé sur toutes les réponses JSON (envoyer)", "corps = propre_sortie(masque.masquer(corps))" in src)
verifier("plus de « Erreur : %s » ni de « Erreur interne » envoyés", '"Erreur : %s"' not in src and '"Erreur interne"' not in src and '"erreur interne"' not in src)
verifier("http() et kodi() lèvent avec une cause", src.count(', "station")') >= 2 and '"tv_absente")' in src and 'derniere, "tv")' in src)

print("2. ce que les routes renvoient pour affichage : aucun mot interdit")


def chaines_py(nom):
    """Littéraux de texte d'un module qui partent vers l'écran : valeur d'une clé message / erreur / texte / phrase / libelle / source / methode, ou second membre de « ok, msg = »."""
    import ast
    out = []
    arbre = ast.parse(lire(nom))

    def textes(n):
        return [x.value for x in ast.walk(n) if isinstance(x, ast.Constant) and isinstance(x.value, str)]
    for n in ast.walk(arbre):
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value in ("message", "erreur", "texte", "phrase", "libelle", "source", "methode", "detail", "pourquoi", "note"):
                    out += textes(v)
        elif isinstance(n, ast.Assign) and isinstance(n.value, ast.Tuple) and len(n.value.elts) == 2 and isinstance(n.value.elts[0], ast.Constant) \
                and isinstance(n.value.elts[0].value, bool):
            out += textes(n.value.elts[1])
        elif isinstance(n, ast.Return) and isinstance(n.value, ast.Tuple) and len(n.value.elts) == 2 and isinstance(n.value.elts[0], ast.Constant) \
                and isinstance(n.value.elts[0].value, bool):
            out += textes(n.value.elts[1])
    return out


# « source » sert aussi de code interne (radarr, sonarr, prowlarr…) : un mot seul en minuscules n'est pas un texte d'écran
TOLERES = re.compile(r"^[a-z_:+-]{1,24}$")
for nom in ("serveur.py", "versions.py", "options.py", "portail.py", "biblio.py", "gouts.py", "collec.py", "retro.py", "mobile.py", "tv.py", "vus.py", "notes.py", "regarder.py",
            "sorties_cal.py", "mediatheque.py"):
    fautes = [t for t in chaines_py(nom) if INTERDITS.search(t) and not TOLERES.match(t)]
    verifier("%s : aucun texte d'écran avec un mot interdit" % nom, not fautes, fautes[:3])
vl = lire("versions_lib.py")
m = re.search(r"REJETS_FR = \[(.*?)\]\n", vl, re.S)
rej = re.findall(r'", "([^"]+)"\)', m.group(1)) if m else []
verifier("versions_lib : %d raisons d'écart en phrases simples (majuscule, point, aucun jargon)" % len(rej),
         len(rej) >= 10 and all(t[0].isupper() and t.endswith(".") and not re.search(r"profil|score|indexeur|liste noire|cache|sources", t, re.I) for t in rej), rej)
v = lire("versions.py")
verifier("versions.py (G2, G3, G5) : phrases fixes", all(x in v for x in ("La recherche n'a pas abouti. Réessaie dans quelques minutes.", "Le service de lecture ne répond pas.",
         "Impossible de vérifier cette version pour l'instant.", "Cette version ne peut pas être surveillée.", "Recherche reportée à plus tard dans la soirée : elle partira toute seule.")))
verifier("versions.py : plus de nom d'exception dans un message", not re.search(r'"message": "[^"]*%s[^"]*" % \(?(ex|type\(ex\))', v))

print("3. page et scripts : textes d'écran")
JS = {os.path.basename(f): open(f, encoding="utf-8").read() for f in glob.glob(os.path.join(APP, "*.js"))}
page = lire("page.html")


def sans_commentaires(t):
    t = re.sub(r"/\*.*?\*/", "", t, flags=re.S)
    return re.sub(r"(^|[^:\"'`\\])//[^\n]*", r"\1", t)


MOTS_JS = re.compile(r"\b(Kodi|Radarr|Sonarr|Bazarr|Prowlarr|AllDebrid|TMDb|Wikidata)\b|d[ée]brideur|\bindexeur\b(?!\")")
for nom, t in sorted(list(JS.items()) + [("page.html", re.sub(r"<!--.*?-->", "", page, flags=re.S))]):
    if nom in ("criteres.js", "sw.js"):
        continue
    f = []
    for l in sans_commentaires(t).split("\n"):
        for m_ in MOTS_JS.finditer(l):
            avant, apres = l[max(0, m_.start() - 30):m_.start()], l[m_.end():m_.end() + 12]
            if re.search(r"(replace\(|test\(|/)[^)]*$", avant) or re.search(r"^[^\s\"'`<]*[|/\\)]", apres) or re.search(r"[|(/\\]$", avant):   # expression régulière qui RETIRE le mot
                continue
            f.append(l[max(0, m_.start() - 40):m_.end() + 20])
    verifier("%s : aucun nom d'outil dans un texte" % nom, not f, f[:2])
verifier("G6, G7 (Bilan) : plus de lettres « A » / « H » pour coder un état, mots à la place",
         'class="prov ' not in page and "En streaming" in page and "Sur le disque" in page and "corbeille de la médiathèque" in page)
verifier("G14 : le détail d'un épisode n'affiche plus le nom brut du fichier", "f.release" not in JS["options.js"])
verifier("G13 : demande bloquée dite sans nom d'outil", "préviens l'administrateur" in JS["design.js"])
verifier("filet nomPropre : « Kodi » devient « la box »", 'replace(/\\bKodi\\b/g,"la box")' in JS["design.js"])

print("4. V1 à V3 : premier passage sans données")
tv = JS["tv.js"]
verifier("V1 : l'aide ne s'ouvre plus d'office (plus de minuteur d'ouverture)", "setTimeout(()=>window.ouvrirAide" not in tv and "Première fois ici ?" in tv)
verifier("V1 : la ligne d'aide n'est proposée qu'avec des données", 'document.body.classList.contains("sans-donnees"))return' in tv and tv.index('await j("/w/nouveautes")') < tv.index("Première fois ici ?"))
verifier("V2 : sans aucune donnée, le bandeau s'efface devant le message unique", "body.sans-donnees #hors{display:none!important}" in page
         and 'if(!VUE_TXT)document.body.classList.add("sans-donnees")' in page and 'classList.remove("sans-donnees")' in page)
verifier("V3 : ni titre de rayon ni « Tout voir » sans données", "body.sans-donnees main section:not(#d-une)" in page)
verifier("cible du bandeau d'aide : 44 px", "#aide-bandeau button{min-height:44px;min-width:44px}" in tv)

print("5. restes du lot V (« Versions et qualité »)")
rg = JS["regarder.js"]
verifier("B1 : fiche à cinq lignes pour chaque autre version", all(x in rg for x in ("<dt>Image</dt>", "<dt>Son</dt>", "<dt>Langues</dt>", "<dt>Montage</dt>", "<dt>Poids</dt>")) and "function cinq(x)" in rg
         and "<dt>Version</dt><dd>${esc(x.texte)}" not in rg)
verifier("B2 : familles avec conclusion dès deux autres versions", "ailF.length>1" in rg and 'class="rg-fam"' in rg and "conclusion(L)" in rg)
verifier("B3 : lignes repliées, une seule ouverte", 'class="rg-rep" aria-expanded="false" aria-controls=' in rg and "reps.forEach(x=>ouvrirRep(x,false))" in rg)
verifier("B5 : onglets en tête, « Lire cette version » en bouton de 44 px", 'role="tablist"' in rg and 'role="tabpanel"' in rg and "Autre version : " in rg
         and re.search(r"\.rg-lire\{[^}]*min-height:44px", rg) is not None)
verifier("B6 : poids, durée, emplacement dans un pied de 12 px ; « Garder sur le disque » dans le pied de la carte",
         re.search(r"\.rg-pied12\{[^}]*font-size:12px", rg) is not None and "<dt>Taille</dt>" not in rg and "pied:garderHTML(def,g,L)+nePlus" in rg)
verifier("B7 : pastilles seulement quand la donnée existe", "opt.releve?`<span class=\"rg-pst\">Relevée le" in rg and "x.source_sure===true" in rg)
verifier("B8 : « Rien à décider pour l'instant. » toujours dit", rg.count("Rien à décider pour l'instant.") >= 2)
verifier("C1, C4 dans les DEUX feuilles : aucune bordure, surface seule", "#rg-feuille .rg-v,#rg-feuille .rg-ff-c,#rg-choix .rg-v,#rg-choix .rg-ff-c,#rg-choix .rg-cl{border:0!important;background:var(--s2)}" in rg)
verifier("C5 dans les DEUX feuilles : fermeture sans disque", "#rg-feuille .d-feuille-t .fermer{background:transparent!important}" in rg and "#rg-choix .d-feuille-t .fermer{background:transparent!important}" in rg)
verifier("plus de tiret pour une valeur manquante, plus de nom de fichier dans « Tout le détail »", '"—"' not in rg and "rg-nom\">${esc(x.nom)}" not in rg)

print("6. correctifs prêts intégrés")
so = lire("sorties.py")
verifier("heures calmes : _ntfy() de sorties.py choisit son sujet (plus de sonnerie la nuit)", "def _sujet_ntfy(sorte):" in so and "topic=topic" in so)
verifier("serveur.py : aucun réveil relayé pour les sujets sans téléphone", '{"X-UnifiedPush": "1"} if corps["topic"] in ("media-nuit", "media-essai")' in src)
verifier("moteur de critères embarqué et importé par l'assistant", os.path.exists(os.path.join(APP, "criteres.py")) and "import criteres as CRIT" in lire("assistant.py"))
ref = os.path.join(ICI, "..", "intelligence", "criteres.py")
import subprocess
try:      # la référence est la version COMMITÉE (l'outil de pose n'embarque jamais un fichier en cours de modification)
    commite = subprocess.run(["git", "-C", os.path.join(ICI, "..", ".."), "show", "HEAD:scripts/intelligence/criteres.py"], capture_output=True, timeout=20).stdout
except Exception:
    commite = b""
with open(os.path.join(APP, "criteres.py"), "rb") as f_:
    copie_ = f_.read()
verifier("criteres.py de la page identique à scripts/intelligence/criteres.py, version commitée ou fichier (sinon : reposer, l'outil de pose le recopie)",
         copie_ == commite or (os.path.exists(ref) and filecmp.cmp(ref, os.path.join(APP, "criteres.py"), shallow=False)))
verifier("barre de recherche : phrase comprise servie par le moteur, puis pastilles « J'ai compris »", "def chercher_phrase(q, profil):" in lire("portail.py")
         and "J'ai compris" in page and "r.bloquant" in page and "J'ai compris" in JS["assistant.js"] and "Je n'ai pas compris" in JS["assistant.js"])
verifier("dates : estimation unique lue dans dates.json, « date estimée » et « Repoussé » à l'écran", "def veille():" in so and "(date estimée" in so
         and "function repousse(t)" in JS["sorties.js"] and "date estimée" in JS["sorties.js"] and '"repousse"' in lire("sorties_cal.py"))

print("\n%d vérification(s) réussie(s), %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
