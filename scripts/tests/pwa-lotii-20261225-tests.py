#!/usr/bin/env python3
"""pwa-suite-20261224 (lot II, étude inspiration-c411-20261225) : refonte des feuilles de versions.
n° 2 fiche technique (Image, Son, Langues, Sous-titres, Taille et débit ; nom d'origine replié, sans nom d'indexeur) ; n° 8 familles (copie
intégrale du disque, disque recompressé, streaming ; allégées comptées, non proposées) ; n° 10 « Pourquoi pas celle-ci ».
Ce qui vient d'être fait reste : Tu perds, confirmation, Revenir, Garder les deux, chaîne d'image. Essai HORS LIGNE (node pour le JS).
Usage : python3 -I pwa-lotii-20261225-tests.py [DOSSIER_APP]"""
import importlib, json, os, re, subprocess, sys, tempfile

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
TMP = tempfile.mkdtemp(prefix="pwa-lotii-")
os.environ["DEMANDES_ETAT"] = os.path.join(TMP, "etat.db")
os.environ["VERSIONS_REELLES"] = os.path.join(TMP, "reelles.json")
sys.path.insert(0, APP)
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


rj, vj = lire("regarder.js") + lire("regarder_feuille.js"), lire("versions.js")   # 28/12 : la feuille « Versions et qualité » est dans regarder_feuille.js (second paquet)
i = rj.index("function carte(x,opt){")   # c0b988e : la carte reçoit ses options (relevé, pied)
c = rj[i:rj.index("\n}\n", i)]
ordre = [c.index("<dt>%s</dt>" % k) for k in ("Image", "Son", "Langues", "Sous-titres", "Montage")] + [c.index("const pied=[x.taille_txt")]      # ECARTS B6 : le poids est passé dans le pied
verifier("Versions et qualité : fiche technique dans l'ordre Image, Son, Langues, Sous-titres, Montage, puis le poids en pied", ordre == sorted(ordre))
verifier("Versions et qualité : codec replié sous « Tout le détail », nom d'origine jamais affiché", 0 < c.index("Tout le détail") < c.index("<dt>Codec</dt>") < c.index("</details>") and "x.nom" not in c)
verifier("ce qui vient d'être fait reste (Tu perds, Revenir, Garder les deux, chaîne d'image, versions gardées)", all(x in rj for x in (
    "const pl=v=>", 'data-choix="revenir"', 'data-choix="garder_les_deux"', "<dt>Chez toi</dt>", "data-rg-gardee")))
with open(os.environ["VERSIONS_REELLES"], "w") as f:
    json.dump({"films": {"1": {"mieux_ou": ["IndexeurEssai"], "meilleure": {"indexeurs": ["AutreIdx"]}}}}, f)
importlib.import_module("versions_lib"), importlib.import_module("son_lib")
R = importlib.import_module("regarder")
n = R.nom_sur("Film.2019.2160p.REMUX-EQUIPE [IndexeurEssai] (AutreIdx)")
verifier("nom d'origine : jamais un nom d'indexeur", "IndexeurEssai" not in n and "AutreIdx" not in n and n.startswith("Film.2019"))
d = vj[vj.index('<div class="d-groupe-t">Fiche technique</div>'):]
ordre = [d.index('kv("%s"' % k) for k in ("Image", "Son", "Langues", "Sous-titres", "Taille et débit")]
verifier("Choisir la version : même ordre ; nom d'origine replié", ordre == sorted(ordre) and d.index("Tout le détail") < d.index("vx-nom"))
verifier("aucun vocabulaire de partage dans la feuille", not re.search(r"(?i)\.torrent|seeders|kv\(\"Sources\"", vj))
verifier("confirmation de « Prendre » avec la perte : gardée", "v.perte&&v.perte.ligne?v.perte.ligne" in vj)
# familles et « pourquoi pas » : exécution dans node (aucune requête)
i0, i1 = vj.index("/* lot II (n° 10)"), vj.index("function ligne(v){")
code = "const E=s=>String(s==null?'':s);let VU={donnees:{versions:[{id:'a',actuelle:true,tier:90}]}};const ligne=v=>'['+v.id+']';\n" + vj[i0:i1] + """
const L=[{id:'r1',source:'remux',tier:95,recommandee:true},{id:'r2',source:'remux',tier:90,edition:'IMAX'},{id:'b1',source:'bluray',tier:80},
 {id:'w1',source:'web',tier:85,cache:'non'},{id:'l1',source:'light',tier:60},{id:'l2',source:'light',tier:50},{id:'v1',source:'web',tier:70,vostfr:true,vf:false,langue_niveau:'hors'}];
process.stdout.write(JSON.stringify({h:groupes(L),p:L.map(pq)}));"""
r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
o = json.loads(r.stdout or "{}")
h, p = o.get("h", ""), o.get("p", [])
verifier("familles : disque, recompressé, streaming, dans cet ordre", 0 <= h.find("Copie intégrale du disque") < h.find("Disque recompressé") < h.find("Streaming"))
verifier("meilleure de chaque famille visible, les autres repliées, montage en sous-titre", "[r1]" in h and "1 autre" in h and "IMAX" in h)
verifier("allégées comptées en une ligne, jamais listées", "2 versions allégées non proposées" in h and "[l1]" not in h and "[l2]" not in h)
verifier("« Pourquoi pas celle-ci » : une phrase par cas", p[0] == "" and p[1] == "Pourquoi pas celle-ci : Au même niveau que ta version." and p[3].startswith("Pourquoi pas celle-ci : Pas prête")
         and "pas de piste française" in p[6] and p[4].startswith("Pourquoi pas celle-ci : Version allégée"))
# maquette « Versions et qualité » (plan/maquettes-versions-20261225) et choix de l'orchestrateur
r0 = rj[rj.index("function rendre(c,o,v,g){"):rj.index("function actions(")]
verifier("verdict en tête (20 px), « Ta version » avant la conseillée, « Voir la version conseillée »", "rg-verdict" in r0 and "font-size:20px" in rj
         and r0.index("pos.map(x=>carte(x,") < r0.index("h+=principale") < r0.index("rg-conseillee") and "Voir la version conseillée" in r0 and "aria-live" in r0)
verifier("statuts en mots : Conseillée, Possible, Autre montage, Écartée", all(x in rj + vj for x in ("Conseillée", '"Possible"', '"Autre montage"', "Écartée")))
verifier("confirmation : « Prendre quand même ? », la perte une seule fois", 'confirmerFeuille("Prendre quand même ?"' in rj)
verifier("« Garder les deux » en laiton quand la perte est une édition ou la VF", "cons(x)?deux(x):\"\"" in rj.replace('""', '\\"\\"') or 'c_?\' class="rg-prim"\'' in rj)
verifier("version écartée : aucune action, la raison seulement", "}else if(ecartee(v)){" in vj)
verifier("grand écran : 960 px, deux colonnes", "width:960px" in rj and "grid-template-columns:340px 1fr" in rj)
verifier("étape « En route vers chez toi »", "En route vers chez toi" in lire("serveur.py") and "Envoi AllDebrid" not in lire("serveur.py"))
verifier("filtres : seulement ceux qui ont des valeurs, ta version toujours visible, mémorisés dans l'adresse",
         "AF[k](v)" in vj and "v.actuelle||Object.keys(AF).every" in vj and 'q.set("vx"' in vj)
verifier("plateforme d'origine en clair, date exacte de parution", '"de "+v.service' in vj and "{date}" in lire("lexique_textes.js"))
# pastille d'équipe : fichier absent -> rien ; fiable -> mots + nombre ; « inconnu » -> rien
os.environ["EQUIPES"] = os.path.join(TMP, "equipes.json")
importlib.reload(R)
verifier("équipe : rien sans fichier", R.equipe("Film.2019.2160p.REMUX-EQUIPE") is None)
with open(os.environ["EQUIPES"], "w") as f:
    json.dump({"equipes": [{"nom": "EQUIPE", "note": "fiable", "titres_verifies": 9}, {"nom": "AUTRE", "note": "à vérifier", "explication": "VF annoncée absente", "titres_verifies": 3},
                           {"nom": "INC", "note": "inconnu"}]}, f)
verifier("équipe fiable : mot et nombre de titres", R.equipe("Film.2019.2160p.REMUX-EQUIPE") == {"k": "fiable", "n": 9})
e = R.equipe("Film.2019.1080p.WEB-AUTRE") or {}
verifier("équipe à vérifier : ambre avec la phrase de l'écart ; inconnue : rien", e.get("k") == "a_verifier" and e.get("explication") == "VF annoncée absente"
         and R.equipe("Film.2019.1080p.WEB-INC") is None and "rg-eq-amb" in rj)
verifier("la pastille ne remplace jamais la ligne Image", c.index("${fiche5(f)}") < c.index("eqp(x)") < c.index("<dt>Image</dt>") < c.rindex("eqp(x)"))   # c0b988e : deux formes de carte (repliée, à toi), la fiche avant la pastille dans chacune
# étude source-indexeur § 4 : MULTi départagés par le doublage ; sigles reconnus ; plateforme lue après le titre
V = importlib.import_module("versions_lib")
D = importlib.import_module("dispo")
rel = [{"title": t, "size": 2e10, "infoHash": str(i) * 40} for i, t in enumerate(["Film.2021.MULTi.VFQ.2160p.WEB.DV-EQ", "Film.2021.MULTi.VFF.2160p.WEB.DV-EQ", "Film.2021.MULTi.VF2.2160p.WEB.DV-EQ"])]
verifier("MULTi départagés par le doublage : VF2, puis VFF, puis VFQ", [x["nom"].split(".")[3] for x in D.candidats(rel, {"titre": "Film", "annee": 2021}, "movie", 1, 1)] == ["VF2", "VFF", "VFQ"])
verifier("FRENCH.SUBS et FANSUB = sous-titres, pas une VF", D.langue_release("Film.2021.FRENCH.SUBS.1080p.WEB-EQ") == "vostfr" and V.langues_nom("Film.2021.FANSUB.1080p-EQ")["vostfr"])
verifier("VOQ, VOF, VFB reconnus ; MUET = film muet", V.langues_nom("Film.2021.VOQ.1080p-EQ")["vf_type"] == "VOQ" and V.langues_nom("Film.2021.MULTi.VFB.1080p-EQ")["vf_type"] == "VFB"
         and V.langues_txt(V.langues_nom("Film.1927.MUET.1080p-EQ")) == "Film muet")
verifier("plateforme lue après le titre (« Now You See Me » n'est pas Now)", V.analyser("Now.You.See.Me.2013.1080p.AMZN.WEB-EQ")["service"] == "Amazon")
print(f"lot II : {OK} ok, {KO} échec(s)")
sys.exit(1 if KO else 0)
