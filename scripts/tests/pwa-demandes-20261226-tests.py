#!/usr/bin/env python3
"""pwa-suite-20261224, lot Demandes (26/12) : vue « Demandes » en groupes (demandes.js), frise d'étapes, dates en français, série incomplète rangée
avec les arrivés, titre latin déjà connu à la place d'un titre non latin (portail.vue), filtre Enfants gardé, gestes existants gardés.
Essai HORS LIGNE : demandes.js est exécuté par node avec une page factice ; portail.vue avec de fausses données ; aucune requête, aucune écriture.
Usage : python3 -I pwa-demandes-20261226-tests.py [DOSSIER_APP]"""
import json, os, re, subprocess, sys, tempfile, types

A = [a for a in sys.argv[1:] if not a.startswith("--")]
APP = os.path.abspath(A[0] if A else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:400]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


JS = lire("demandes.js")
NODE = r"""
const fs=require("fs"),vm=require("vm");
const vrai=Date,ICI=new vrai(2026,11,25,21,0,0).getTime();
class D extends vrai{constructor(...a){a.length?super(...a):super(ICI)}static now(){return ICI}}
const rien=()=>({textContent:"",appendChild(){},style:{setProperty(){}}});
const doc={querySelector:()=>null,querySelectorAll:()=>[],addEventListener(){},createElement:rien,head:rien(),documentElement:rien()};
const C=new Map(),appels=[];
const ctx={document:doc,Date:D,innerWidth:390,addEventListener(){},console,CSS:{escape:x=>x},VUE:{demandes:[]},dur:s=>Math.round(s/60)+" min",
  urlOk:u=>typeof u==="string"&&/^(https:|\/w\/)/.test(u)?u:"",garder:o=>{const k=o.type+":"+o.tmdb+"|"+o.section;C.set(k,o);return k},remplir:(...a)=>appels.push(a[0])};
ctx.window=ctx;vm.createContext(ctx);vm.runInContext(fs.readFileSync(process.argv[2],"utf8"),ctx);
const X=ctx.dmEssai,q=JSON.parse(fs.readFileSync(0,"utf8")),r={};
r.groupes=q.un.map(d=>X.groupe(d));r.phrases=q.un.map(d=>X.phrase(d,X.groupe(d)));r.frises=q.un.map(d=>X.frise(d,X.groupe(d)));
const G=X.ranger(q.liste);r.ordre=G.avenir.map(d=>d.titre);r.nb=Object.fromEntries(Object.entries(G).map(([k,v])=>[k,v.length]));
r.html=X.html(q.liste);r.vide=X.html([]);r.abime=q.abime.map(L=>{try{return typeof X.html(L)}catch(e){return "ERREUR "+e.message}});
ctx.VUE.demandes=q.liste;r.resume=ctx.dmResume();ctx.VUE.demandes=[];r.resumeVide=ctx.dmResume();ctx.VUE=null;r.resumeNul=ctx.dmResume();
ctx.remplir("recents","",0,"");ctx.VUE={demandes:[]};ctx.remplir("encours","",0,"");r.appels=appels;
r.beaucoup=X.html(Array.from({length:20},(_,i)=>({type:"movie",tmdb:i+1,titre:"T"+i,code:"disponible",section:"recents"})));
console.log(JSON.stringify(r));
"""


def d(code, **k):
    x = {"type": "movie", "id": 1, "tmdb": 10, "titre": "Titre", "annee": 2026, "code": code, "etat": "", "progres": 0, "etape": 0, "section": "encours", "sortie_fr": "", "demande_le": "25 déc."}
    x.update(k)
    return x


UN = [d("telechargement", etat="Téléchargement 42 %", progres=42, etape=2, reste_s=1080),
      d("partiel", type="tv", etat="Partiel : 4 saisons introuvables · 400/472 épisodes disponibles", progres=84, etape=3, section="recents"),
      d("introuvable", etat="Au cinéma (sortie vidéo le 29/12/2026)", section="bientot", statut="cinema", a_venir=True, sortie="2026-12-29"),
      d("introuvable", etat="Au cinéma (sortie vidéo : date inconnue)", section="bientot", statut="cinema", a_venir=True, sortie_fr="15 mars 2027"),
      d("introuvable", type="tv", etat="Pas encore sorti (le 13/01/2027)", section="bientot", statut="bientot", a_venir=True),
      d("introuvable", etat="Pas encore trouvé"), d("echec", etape=2), d("disponible", progres=100, etape=3, section="recents"),
      d("attente", etape=1), d("nouveau_code", etape=2), d("introuvable", etat="Au cinéma (sortie vidéo : date inconnue)", section="bientot", statut="cinema"),
      d("echec", etape=2, amelioration=True), d("introuvable", etat="Au cinéma", section="bientot", statut="cinema", sortie="2026-12-01")]
LISTE = [dict(x, tmdb=i, titre="T%d" % i) for i, x in enumerate(UN)] + [d("introuvable", tmdb=99, titre='<img src=x onerror="1">', section="encours")]
ABIME = [None, {}, "x", [None, 3, "a", [], {}], [{"code": None, "titre": None, "etapes": 3, "progres": "abc", "poster": 5, "etat": {}, "sortie": 12, "sortie_fr": [], "reste_s": "z", "type": 4}],
         [d("telechargement", progres=None, reste_s=None)], [d("introuvable", section="bientot", sortie="2026-99-99", sortie_fr="32 foo")]]
with tempfile.NamedTemporaryFile("w", suffix=".cjs", encoding="utf-8") as f:
    f.write(NODE)
    f.flush()
    p = subprocess.run(["node", f.name, os.path.join(APP, "demandes.js")], input=json.dumps({"un": UN, "liste": LISTE, "abime": ABIME}), capture_output=True, text=True, timeout=60)
verifier("demandes.js s'exécute", p.returncode == 0, p.stderr[-400:])
if p.returncode:
    sys.exit(1)
R = json.loads(p.stdout)
P = [x["t"] for x in R["phrases"]]
verifier("groupes d'après l'état", R["groupes"] == ["route", "arrives", "avenir", "avenir", "avenir", "cherche", "souci", "arrives", "route", "route", "avenir", "souci", "avenir"], R["groupes"])
verifier("série incomplète mais regardable : avec les arrivés, jamais en route", R["groupes"][1] == "arrives" and P[1] == "400 épisodes sur 472" and "déjà regardable" in R["phrases"][1]["s"], R["phrases"][1])
verifier("dates en français : annoncée, estimée, premier épisode, inconnue, dépassée", (P[2], P[3], P[4], P[10], P[12]) == ("En vidéo le 29 décembre", "En vidéo vers mars 2027", "Premier épisode le 13 janvier 2027", "Au cinéma, date de sortie en vidéo inconnue", "Au cinéma, sortie en vidéo attendue"), P)
verifier("« dans 4 jours » pour une date proche annoncée", R["phrases"][2]["s"] == "dans 4 jours" and R["phrases"][3]["s"] == "", R["phrases"][2])
verifier("à venir : du plus proche au plus lointain, sans date à la fin", R["ordre"] == ["T12", "T2", "T4", "T3", "T10"], R["ordre"])
e = [[x["e"] for x in F] for F in R["frises"]]
verifier("frise : étape courante, faites, souci, partielle", e[0] == ["fait", "fait", "ici", ""] and R["frises"][0][2]["p"] == 42 and e[5] == ["fait", "ici", "", ""] and e[6][2] == "souci" and e[1][3] == "part" and R["frises"][1][3]["p"] == 84 and e[7] == ["fait"] * 4, e)
verifier("frise : « Sortie » remplace « Recherche » pour un titre à venir", R["frises"][2][1]["n"] == "Sortie" and R["frises"][5][1]["n"] == "Recherche")
H = R["html"]
verifier("compteurs des groupes", R["nb"] == {"souci": 2, "route": 3, "avenir": 5, "cherche": 2, "arrives": 2} and re.search(r'En route<span class="n">3</span></h3>', H), R["nb"])
verifier("toucher une carte ouvre la fiche existante", H.count('data-a="fiche"') == len(LISTE))
verifier("suivi existant (Relancer, Annuler) là où il était : souci, en route, pas trouvé ; aucun geste ajouté", H.count("data-dem-ouvrir=") == 7 and set(re.findall(r'data-a="(\w+)"', H)) == {"fiche"})
dj = lire("design.js")
verifier("feuille de suivi inchangée : Relancer et Annuler", 'data-a="relancer" data-k="${k}">${ico("rotate-cw")} Relancer la recherche' in dj and "Annuler la demande</button>" in dj and 'closest("[data-dem-ouvrir]")' in dj)
verifier("texte des données échappé", "<img src=x" not in H and "&lt;img src=x" in H)
verifier("état vide", "Aucune demande pour l'instant" in R["vide"] and "dm-g" not in R["vide"])
verifier("données abîmées : jamais d'erreur", R["abime"] == ["string"] * len(ABIME), R["abime"])
verifier("arrivés : 6 puis « Afficher les 14 autres »", R["beaucoup"].count('class="dm-c ') == 6 and "Afficher les 14 autres" in R["beaucoup"])
verifier("rappel de l'accueil : « en route » ne compte que ce qui l'est", R["resume"]["t"] == "3 demandes en route" and "5 à venir" in R["resume"]["s"] and R["resumeVide"]["t"] == R["resumeNul"]["t"] == "Tes demandes", R["resume"])
verifier("les autres rayons de la page ne changent pas", R["appels"] == ["recents"], R["appels"])

ecran = re.sub(r"/\*.*?\*/|\s//[^\n]*", "", JS, flags=re.S)
verifier("aucun nom d'outil, aucun émoji, aucune adresse, aucune requête", not re.search(r"Kodi|Radarr|Sonarr|Prowlarr|AllDebrid|Ombi|d[ée]brideur|indexeur|https?://|fetch\(|XMLHttp|[\U0001F000-\U0001FAFF\u2600-\u27BF]", ecran))
verifier("cibles d'au moins 44 px", ".puce{flex:none;min-height:44px" in JS and "width:44px;height:44px;min-width:44px;min-height:44px" in JS and "min-height:48px" in JS)
sprites = set(re.findall(r'symbol id="i-([a-z0-9-]+)"', "".join(lire(n) for n in sorted(os.listdir(APP)) if n.endswith((".js", ".html")))))
verifier("icônes du sprite existant", all(i in sprites for i in re.findall(r'I\("([a-z0-9-]+)"\)', JS)))
pg, sw, nj, sv = lire("page.html"), lire("sw.js"), lire("navigation.js"), lire("serveur.py")
verifier("branchements : page (après navigation.js), serveur, cache", 0 < pg.find('<script src="/navigation.js') < pg.find('<script src="/demandes.js?v=') and 'STATIQUES["/demandes.js"]' in sv
         and int(re.search(r'const CACHE = "demandes-v(\d+)"', sw).group(1)) >= 73)
verifier("navigation : le rappel lit demandes.js, l'ancien état vide est retiré", "window.dmResume" in nj and "window.dmRappel=rappel" in nj and "dm-vide" not in nj)

# ---- portail.vue : titre latin déjà connu, date de tri, filtre Enfants
sys.dont_write_bytecode = True
sys.path.insert(0, APP)
import portail
T = portail.titre_latin
verifier("titre non latin : nom latin connu, année retirée", T("アクアマン", 2026, "アクアマン", "Aquaman (2026)") == "Aquaman")
verifier("sans nom latin connu : titre laissé", T("アクアマン", 2026, None, "水", 4) == "アクアマン")
verifier("titres latins, accentués ou en chiffres : inchangés", [T(x, 2026, "Autre") for x in ("Dune", "L’Âge", "12 12 12", "", "Pokémon ポケモン")] == ["Dune", "L’Âge", "12 12 12", "", "Pokémon ポケモン"])
META = {"tv:341934": {"titre": "アクアマン", "titre_orig": "Aquaman (2026)"}}
base = {"etat": "Pas encore trouvé", "progres": 0, "etape": 0, "ajoute": 1798154775, "code": "introuvable"}
DEM = [dict(base, type="tv", id=1, tmdb=341934, titre="アクアマン", annee=2026), dict(base, type="movie", id=2, tmdb=5, titre="Film à venir", annee=2026)]
portail.CTX.update(dispo=types.SimpleNamespace(titres_arr=lambda g: [{"id": 2, "isAvailable": False, "inCinemas": "2026-01-02", "digitalRelease": "2999-12-29"}] if g == "movie" else [{"id": 1, "title": "Aquaman (2026)", "originalTitle": "アクアマン"}],
                                               lire=lambda t, c, ttl: META.get(c), statut_cache=lambda g, t: None), demandes=lambda: DEM, arr=lambda *a: [])
V = {x["tmdb"]: x for x in portail.vue("parent")["demandes"]}
verifier("portail.vue : « Aquaman » affiché, titre d'origine gardé, liste commune intacte", V[341934]["titre"] == "Aquaman" and V[341934]["titre_orig"] == "アクアマン" and DEM[0]["titre"] == "アクアマン", V[341934])
verifier("portail.vue : date de tri", V[5]["section"] == "bientot" and V[5].get("sortie") == "2999-12-29" and "sortie" not in DEM[1], V[5])
vus = []
portail.pour_enfants, portail.exclu, portail.ok_enfants = (lambda *a: True), (lambda g, t, *n: vus.append(n) or "アクアマン" in n), (lambda *a: True)
verifier("profil Enfants : exclusion décidée sur le titre d'origine, avant le changement", [x["tmdb"] for x in portail.vue("enfants")["demandes"]] == [5] and vus[0][0] == "アクアマン", vus)
portail.CTX["dispo"].lire = lambda *a: 1 / 0
verifier("base locale illisible : la liste reste servie", len(portail.vue("parent")["demandes"]) == 2)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
