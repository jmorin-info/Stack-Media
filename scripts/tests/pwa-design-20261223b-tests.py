#!/usr/bin/env python3
"""pwa-design-20261223b : essais hors réseau des fonctions ajoutées à la page « Mes demandes » (design.js), sans navigateur ni serveur.
Les fonctions marquées « [pur] » sont extraites de design.js et exécutées par node (celui de Playwright) avec de petites doublures :
  1. Pour toi : regroupement en rangées (3 titres ou plus par raison, 5 rangées au plus), « Encore pour toi », sorties ni suivies ni déjà chez toi,
     titres écartés par « Pas intéressé » retirés, états vide.
  2. Recherches récentes : la plus récente en tête, doublons ignorés (accents, casse), 8 au plus, trop court ignoré.
  3. Filtres de la recherche : Films / Séries / Chez toi / Époque.
  4. Suivi de la demande : 5 étapes, étape courante, échec, introuvable, « Et ensuite ? ».
  5. Ligne « Version chez toi » : Dolby Vision / Atmos en clair, langue prévue seulement si le titre n'est pas encore chez toi.
  6. Contrôles statiques : aucun emoji, aucune adresse externe, route d'écriture unique (/w/vus/masquer), cache du service worker,
     raccourcis du manifeste, cibles tactiles de 44 px, rangée « Pour toi » cachée au profil Enfants (bouton « Mes notes »).
Aucune requête réseau. usage : python3 -I scripts/tests/pwa-design-20261223b-tests.py"""
import glob, json, os, re, subprocess, sys

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
APP = PILE + "/config/demandes/app"
ok = ko = 0


def verifier(nom, cond, detail=""):
    global ok, ko
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else " : " + str(detail)[:300]), flush=True)
    ok, ko = ok + bool(cond), ko + (not cond)


SRC = open(APP + "/design.js", encoding="utf-8").read()


def fonction(nom):
    m = re.search(r"^function %s\(" % nom, SRC, re.M)
    if not m:
        return ""
    i = SRC.index("{", m.end()); n = 0
    for j in range(i, len(SRC)):
        n += SRC[j] == "{"; n -= SRC[j] == "}"
        if n == 0:
            return SRC[m.start():j + 1]
    return ""


def ligne(prefixe):
    m = re.search(r"^%s.*$" % re.escape(prefixe), SRC, re.M)
    return m.group(0) if m else ""


NODE = (glob.glob(PILE + "/outils/venv-playwright/lib/python3*/site-packages/playwright/driver/node") or ["node"])[0]
PURES = ["motsVersion", "groupesPT", "ajouterRecente", "passeRF", "suiviColis", "libelleEtat"]
CODE = {n: fonction(n) for n in PURES}
for n in PURES:
    verifier("design.js contient la fonction %s" % n, CODE[n])
for n in PURES[:5]:
    verifier("%s est marquée [pur] (sans effet de bord)" % n, re.search(r"/\* \[pur\][^\n]*\n(?:[^\n]*\n)?function %s\(" % n, SRC), n)

JS = "\n".join([
    'const esc=s=>String(s??"").replace(/[&<>"\']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",\'"\':"&quot;","\'":"&#39;"}[c]));',
    'const ico=n=>`<svg class="ic"><use href="#i-${n}"/></svg>`;',
    'function dur(s){return s<90?s+" s":s<5400?Math.round(s/60)+" min":Math.floor(s/3600)+" h "+String(Math.floor(s%3600/60)).padStart(2,"0")}',
    ligne("const nrm="), ligne("const MOTS_V="), ligne("const AVENIR="),
    "\n".join(CODE.values()),
    r"""
const R={};
// 1. Pour toi
const reco=(id,pq,type)=>({type:type||"movie",tmdb:id,titre:"T"+id,pourquoi:pq});
const D={recommandes:[reco(1,"Parce que tu as adoré « A »"),reco(2,"Parce que tu as adoré « A »"),reco(3,"Parce que tu as adoré « A »"),
  reco(4,"Parce que tu as regardé « B »"),reco(5,"Parce que tu as regardé « B »"),reco(6,"Drame · Action"),
  reco(7,"Saga « Dune »"),reco(8,"Saga « Dune »"),reco(9,"Saga « Dune »")],
  sorties:[{type:"tv",tmdb:20,pourquoi:"Bientôt"},{type:"tv",tmdb:21,suivi:true},{type:"movie",tmdb:22,statut:{code:"bib"}},{type:"movie",tmdb:23,statut:{code:"encours"}}]};
R.pt=groupesPT(D,new Set()).map(g=>({titre:g.titre,ids:g.items.map(x=>x.tmdb),raison:g.raison}));
R.ptNon=groupesPT(D,new Set(["movie:1"])).map(g=>({titre:g.titre,ids:g.items.map(x=>x.tmdb)}));
const many={recommandes:[]};for(let k=0;k<7;k++)for(let i=0;i<3;i++)many.recommandes.push(reco(100+k*10+i,"Parce que tu as vu « K"+k+" »"));
R.ptMax=groupesPT(many,new Set()).map(g=>g.titre);
R.ptVide=groupesPT({recommandes:[],sorties:[]},new Set());
R.ptNul=groupesPT(null,null);
R.ptSeul=groupesPT({recommandes:[reco(1,"Drame")]},null).map(g=>g.titre);
// 2. recherches récentes
let l=[];["dune","Matrix","Dûne","x","  alien  ","a1","a2","a3","a4","a5","a6"].forEach(v=>{l=ajouterRecente(l,v)});
R.rec=l;
// 3. filtres
const F=(type,chez,epoque)=>({type,chez,epoque});
const T=[{type:"movie",code:"bib",annee:"2025"},{type:"tv",code:"",annee:"2012"},{type:"movie",code:"",annee:"1999"},{type:"movie",code:"partiel",annee:""}];
R.rf={tout:T.map(t=>passeRF(t,F("all",false,""),2026)),films:T.map(t=>passeRF(t,F("movie",false,""),2026)),
  chez:T.map(t=>passeRF(t,F("all",true,""),2026)),recent:T.map(t=>passeRF(t,F("all",false,"recent"),2026)),
  e2010:T.map(t=>passeRF(t,F("all",false,"2010"),2026)),avant:T.map(t=>passeRF(t,F("all",false,"avant"),2026))};
// 4. suivi
const etat=h=>{const m=[...h.matchAll(/<li class="([^"]+)"(?: aria-current="step")?>/g)].map(x=>x[1]);return {cl:m,cur:(h.match(/aria-current/g)||[]).length,ensuite:/Et ensuite/.test(h)}};
R.s={dl:etat(suiviColis({code:"telechargement",progres:42,vitesse:38.5,reste_s:540,demande_le:"22/12"},"")),
  dlTxt:suiviColis({code:"telechargement",progres:42,vitesse:38.5,reste_s:540},""),
  ok:etat(suiviColis({code:"disponible"},"")),echec:etat(suiviColis({code:"echec"},"")),
  intr:suiviColis({code:"introuvable",raison:"x"},"Aucune version en français pour l'instant."),
  rech:etat(suiviColis({code:"recherche"},""))};
// 5. version
R.v={chez:motsVersion(["4K","HDR10","Atmos"],["Dans ta médiathèque · VF","Langue prévue : VO + sous-titres FR"]),
  pas:motsVersion(["4K","DV"],["Version disponible","Langue prévue : VF"]),
  vide:motsVersion([],["x"]),dedoub:motsVersion(["DV","Dolby Vision","DV FEL"],[])};
console.log(JSON.stringify(R));
"""])
p = subprocess.run([NODE, "-e", JS], capture_output=True, text=True, timeout=60)
verifier("les fonctions s'exécutent sous node", p.returncode == 0, p.stderr)
R = json.loads(p.stdout) if p.returncode == 0 else {}
if R:
    pt = R["pt"]
    verifier("Pour toi : une rangée par raison partagée par 3 titres", [g["titre"] for g in pt][:2] == ["Parce que tu as adoré « A »", "Dans la saga « Dune »"], pt)
    verifier("Pour toi : les raisons partagées par moins de 3 titres vont dans « Encore pour toi », raison sous l'affiche",
             pt[2]["titre"] == "Encore pour toi" and sorted(pt[2]["ids"]) == [4, 5, 6] and pt[2]["raison"] is True, pt)
    verifier("Pour toi : sorties ni suivies ni déjà chez toi ou demandées", pt[-1]["titre"] == "Bientôt, d'après tes goûts" and pt[-1]["ids"] == [20], pt[-1])
    verifier("Pas intéressé : le titre écarté disparaît (et sa rangée passe sous 3)", all(1 not in g["ids"] for g in R["ptNon"])
             and "Parce que tu as adoré « A »" not in [g["titre"] for g in R["ptNon"]], R["ptNon"])
    verifier("Pour toi : 5 rangées par raison au plus, puis « Encore pour toi »", len(R["ptMax"]) == 6 and R["ptMax"][-1] == "Encore pour toi", R["ptMax"])
    verifier("Pour toi : rien à montrer -> aucune rangée (état vide de la vue)", R["ptVide"] == [] and R["ptNul"] == [], (R["ptVide"], R["ptNul"]))
    verifier("Pour toi : sans rangée par raison, le titre est « Choisis pour toi »", R["ptSeul"] == ["Choisis pour toi"], R["ptSeul"])
    verifier("Recherches récentes : plus récente en tête, 8 au plus, doublon « Dûne » remplacé, trop court ignoré, espaces retirés",
             R["rec"][0] == "a6" and len(R["rec"]) == 8 and "x" not in R["rec"] and "alien" in R["rec"]
             and sum(1 for v in R["rec"] if v.lower().replace("û", "u") == "dune") <= 1, R["rec"])
    rf = R["rf"]
    verifier("Filtres : Tout", rf["tout"] == [True, True, True, True], rf)
    verifier("Filtres : Films", rf["films"] == [True, False, True, True], rf)
    verifier("Filtres : Chez toi (médiathèque ou en partie)", rf["chez"] == [True, False, False, True], rf)
    verifier("Filtres : époques (récent, depuis 2010, avant 2000 ; année inconnue écartée)",
             rf["recent"] == [True, False, False, False] and rf["e2010"] == [True, True, False, False] and rf["avant"] == [False, False, True, False], rf)
    s = R["s"]
    verifier("Suivi : téléchargement = 3 étapes faites, la 4e en cours, une seule étape courante",
             s["dl"]["cl"] == ["fait", "fait", "fait", "en", "avenir"] and s["dl"]["cur"] == 1, s["dl"])
    verifier("Suivi : avancement, débit et temps restant affichés une fois", s["dlTxt"].count("42 %") == 1 and "38.5 Mo/s" in s["dlTxt"] and "reste 9 min" in s["dlTxt"]
             and "Prêt vers" in s["dlTxt"], s["dlTxt"][:300])
    verifier("Suivi : disponible = tout fait", s["ok"]["cl"] == ["fait"] * 5, s["ok"])
    verifier("Suivi : échec marqué sur l'étape Téléchargement", s["echec"]["cl"][3] == "en mauvais", s["echec"])
    verifier("Suivi : introuvable dit « Pas encore trouvée » et reprend l'explication", "Pas encore trouvée" in s["intr"] and "Aucune version en fran" in s["intr"], s["intr"][:300])
    verifier("Suivi : recherche donne un « Et ensuite ? »", s["rech"]["ensuite"] and s["rech"]["cl"][1] == "en", s["rech"])
    v = R["v"]
    verifier("Version chez toi : Dolby Atmos en clair, langue réelle (pas la langue prévue)", v["chez"] == {"chez": True, "texte": "4K · HDR10 · Dolby Atmos · VF"}, v["chez"])
    verifier("Version pas encore chez toi : langue prévue marquée (prévue)", v["pas"] == {"chez": False, "texte": "4K · Dolby Vision · VF (prévue)"}, v["pas"])
    verifier("Version : rien sans badge, Dolby Vision une seule fois", v["vide"] is None and v["dedoub"]["texte"] == "Dolby Vision", v)

# ---------------------------------------------------------------- 6. contrôles statiques
bloc = SRC[SRC.find("pwa-design-20261223b"):]
EMOJI = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF\uFE0F]")
verifier("aucun emoji dans design.js", not EMOJI.search(SRC), EMOJI.findall(SRC)[:5])
verifier("aucune adresse externe ajoutée (pas de CDN ni de police distante)", not re.search(r"https?://(?!www\.w3\.org)", bloc), re.findall(r"https?://[^\s\"'`]+", bloc)[:3])
ecr = set(re.findall(r'ecrire\("([^"]+)"', bloc))
verifier("seule écriture ajoutée : /w/vus/masquer (« Pas intéressé », annulable)", ecr == {"/w/vus/masquer"}, ecr)
verifier("« Pas intéressé » écrit dans la liste « suggestions » (même table que « Ne plus proposer »)", 'ou:"suggestions"' in bloc and "retirer:true" in bloc)
verifier("cible « Pas intéressé » de 44 px au moins", re.search(r"\.d-pasint\{[^}]*width:36px", bloc) and ".d-pasint::after{content:\"\";position:absolute;inset:-4px}" in bloc, "36 px + 4 px de chaque côté attendus")
verifier("profil Enfants : pas de bouton « Mes notes et titres écartés »", 'enfants()?"":`<button type="button" data-d-pt-notes>' in bloc)
verifier("flèches des rangées cachées sur écran tactile", "html body .d-rang>button.d-fl{display:none}" in SRC)
SW = open(APP + "/sw.js", encoding="utf-8").read()
verifier("cache du service worker incrémenté (demandes-v24 ou plus)", (lambda m: m and int(m.group(1)) >= 24)(re.search(r'CACHE\s*=\s*"demandes-v(\d+)"', SW)), SW[:200])
PAGE = open(APP + "/page.html", encoding="utf-8").read()
verifier("page.html charge design.js en v=15 ou plus", (lambda m: m and int(m.group(1)) >= 15)(re.search(r"/design\.js\?v=(\d+)", PAGE)))
MAN = json.load(open(APP + "/manifest.webmanifest", encoding="utf-8"))
urls = [s.get("url") for s in MAN.get("shortcuts", [])]
verifier("raccourcis de l'icône : Rechercher (#chercher) et Pour toi (#pour-toi)", "/#chercher" in urls and "/#pour-toi" in urls, urls)
verifier("la page ouvre #chercher et #pour-toi au démarrage", '(location.hash||"")==="#chercher"' in bloc and '(location.hash||"")==="#pour-toi"' in bloc)
# lot F (audit produit du 23/12) : fiche à un bouton principal, Plus d'options, feuille de confirmation, une seule aide, vocabulaire
OPTS = open(APP + "/options.js", encoding="utf-8").read()
MOB = open(APP + "/mobile.js", encoding="utf-8").read()
TVJ = open(APP + "/tv.js", encoding="utf-8").read()
VUS = open(APP + "/vus.js", encoding="utf-8").read()
SRV = open(APP + "/serveur.py", encoding="utf-8").read()
verifier("lot F : bouton principal par état (Demander / Me prévenir / Reprendre / Lire / À venir)", all(x in SRC for x in (
    'prBouton(z,"plus","Demander"', 'prBouton(z,"bell","Me prévenir"', '"Reprendre":"Lire"} S${p.s} É${p.e} sur la TV', 'prBouton(z,"tv","Lire sur la TV"', "<b>À venir</b>")))
verifier("lot F : « Demander la série » d'un geste, « Seulement la saison N » gardé", "Demander la série (${S.length} saisons)" in SRC and "Seulement la saison" in SRC)
verifier("lot F : la série demandée passe par la route existante /w/action (une demande par saison, pas de nouvelle route)",
         'fetch("/w/action"' in SRC and 'action:"telecharger",type:"tv"' in SRC and not re.search(r'fetch\("/w/(?!action|vus/masquer|pour-toi)', bloc))
verifier("lot F : « Plus d'options » (Garder, version, provenance) et « Sur cet appareil » au-delà de 900 px", 'id="d-plus-opt"' in SRC or 'p.id="d-plus-opt"' in SRC)
verifier("lot F : feuille de confirmation de la page (options.js et page.html)", "window.confirmerFeuille=confirmerFeuille" in SRC and "if(!confirm(" not in OPTS
         and 'if(a==="demander"&&!confirm(' not in PAGE)
verifier("lot F : état de la fiche lu par design.js (options.js, vus.js)", "window.optFiche=()=>OPT" in OPTS and "window.vusFiche=()=>FI" in VUS)
verifier("lot F : un seul « Regarder » sur le téléphone, l'autre façon dans le repli", "const reg=dir?bIci:bVlc;" in MOB and "bAutre" in MOB)
verifier("lot F : une seule aide (« Comment faire… »), plus de A = AllDebrid", "A = AllDebrid" not in TVJ and 'window.ouvrirAide("pas")' in TVJ)
verifier("lot F : notification « Version choisie » (plus « Téléchargement lancé » émis par la page)", 'ntfy_regroupe("Version choisie"' in SRV and 'ntfy_regroupe("Téléchargement lancé"' not in SRV)
verifier("lot F : suivi en 5 étapes, « Récupération » au lieu de « Téléchargement »", '{t:"Récupération"' in SRC)
verifier("lot F : titres d'essai (ZZ Essai) retirés du Bilan à l'affichage", "bilanSansEssai" in SRC)
# politique des notifications (notifs-20261223, § 6) : ntfy_regroupe et ntfy_gouts extraits de serveur.py et exécutés avec des doublures
import ast, importlib.util, datetime, threading, secrets as _secrets, time as _time
_arbre = ast.parse(SRV)
_src = {n.name: ast.get_source_segment(SRV, n) for n in _arbre.body if isinstance(n, ast.FunctionDef) and n.name in ("ntfy_regroupe", "ntfy_gouts")}
_spec = importlib.util.spec_from_file_location("nuit_calme_essai", PILE + "/scripts/nuit_calme.py")
NC = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(NC)
NC.INTERRUPTEUR = "/nonexistent/nuit-calme.off"; NC.INTERRUPTEUR_POLITIQUE = "/nonexistent/notifs-politique.off"
ENVOIS = []


def _monde(heure):
    nc = type("NC", (), {})()
    quand = datetime.datetime(2026, 12, 23, heure, 0)
    nc.sujet = lambda urgent=False, maintenant=None: NC.sujet(urgent, quand)
    nc.sujet_page = lambda sorte, maintenant=None: NC.sujet_page(sorte, quand)
    g = {"time": _time, "threading": threading, "secrets": _secrets, "RAFALE_S": 300, "_RAFALES": {}, "_RAFALE_VERROU": threading.Lock(),
         "nuit_calme": nc, "ntfy": lambda *a, **k: ENVOIS.append((a, k))}
    for n in ("ntfy_regroupe", "ntfy_gouts"):
        exec(_src[n], g)
    return g


def _envoi(g, *a):
    ENVOIS.clear(); g["ntfy_regroupe"](*a); return ENVOIS[-1]


jour, nuit = _monde(14), _monde(2)
a, k = _envoi(jour, "Disponible", "movie", 1, "Dune", "", ["x"])
verifier("notifs : « Disponible » le jour sonne (sujet du téléphone) et dit « Rien à faire »",
         k.get("topic") is None and a[1] == "Dune est disponible. Tu peux le regarder sur la TV ou sur ton téléphone. Rien à faire.", (a, k))
a, k = _envoi(nuit, "Disponible", "movie", 2, "Dune", "", ["x"])
verifier("notifs : « Disponible » la nuit va au sujet du bilan (media-nuit)", k.get("topic") == NC.SUJET_NUIT, k)
a, k = _envoi(jour, "Version choisie", "movie", 3, "Dune", "2160p", ["x"])
verifier("notifs : « Version choisie » ne sonne plus, même le jour (journal repris par le bilan)", k.get("topic") == NC.SUJET_NUIT, k)
ENVOIS.clear(); jour["ntfy_gouts"]("5 sorties pour toi cette semaine", "…", ["popcorn"], "", None, 3, "")
verifier("notifs : « N sorties pour toi » en priorité 2 (sans son)", ENVOIS and ENVOIS[-1][0][5] == 2, ENVOIS)
ENVOIS.clear(); nuit["ntfy_gouts"]("Ajouté pour toi", "…", ["sparkles"], clic="/")
verifier("notifs : messages du moteur de goûts la nuit vers media-nuit", ENVOIS and ENVOIS[-1][0][8] == NC.SUJET_NUIT, ENVOIS)
verifier("notifs : bouton « Protéger du ménage » (plus « Garder » dans la notification ni sa page)",
         '"label": "Protéger du ménage"' in SRV and '"label": "Garder"' not in SRV and '"Garder ou supprimer ?"' not in SRV)
verifier("notifs : gouts.py passe par ntfy_gouts", '"ntfy": ntfy_gouts' in SRV)
CONTRASTE = subprocess.run([sys.executable, "-I", PILE + "/scripts/design-20261222-contrastes.py"], capture_output=True, text=True, timeout=120)
verifier("contrastes des deux thèmes conformes (design-20261222-contrastes.py)", CONTRASTE.returncode == 0, (CONTRASTE.stdout + CONTRASTE.stderr)[-300:])

print("pwa-design-20261223b : %d ok, %d échec(s)" % (ok, ko))
sys.exit(1 if ko else 0)
