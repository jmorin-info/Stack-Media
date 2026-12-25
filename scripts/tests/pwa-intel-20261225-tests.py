#!/usr/bin/env python3
"""pwa-suite-20261224 (lot 2, intelligence de la station sur la page) : essais HORS LIGNE de intelligence.py.
Données fabriquées dans un dossier temporaire (INTELLIGENCE_DONNEES) ; aucun réseau, aucun service.
Cas : phrases de décision sans jargon (jamais de nom de release, de service ni d'indexeur), « Pourquoi cette version », journal sans doublon,
vraie raison des propositions, « La suite est prête » par profil, phrases de la station, fichiers absents ou illisibles (rien), recherche locale.
Usage : python3 -I pwa-intel-20261225-tests.py [DOSSIER_APP]"""
import importlib, json, os, re, sys, tempfile

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
TMP = tempfile.mkdtemp(prefix="pwa-intel-")
os.environ["INTELLIGENCE_DONNEES"] = TMP
sys.path.insert(0, APP)
OK = KO = 0
JARGON = re.compile(r"C411|TorrentLeech|Prowlarr|Sonarr|Radarr|Bazarr|AllDebrid|débrideur|indexeur|palier|motif|priorité|\w+\.\w+\.\w+\.\w+|\.json|règle :")


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def ecrire(rel, d):
    p = os.path.join(TMP, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(d if isinstance(d, str) else json.dumps(d, ensure_ascii=False))
    os.utime(p, (os.path.getmtime(p) + 1,) * 2)


I = importlib.import_module("intelligence")
T = 1798155094
LIGNES = [
    {"quand": T, "quoi": "remplace", "pourquoi": "SDTV  (und) → Film.Exemple.2015.MULTI.VF2.2160p.UHD.BLURAY.REMUX.HDR.DTS.HD.MA.5.1.HEVC-tlub (eng+fre, C411)", "regle": "langue de la maison"},
    {"quand": T - 10, "quoi": "attente", "pourquoi": "en file (motif langue-inconnue, priorité 2)", "regle": "file des remux"},
    {"quand": T - 20, "quoi": "au_mieux", "pourquoi": "aucune version meilleure trouvée chez les indexeurs", "regle": "audit de qualité (palier actuel 5.1)"},
    {"quand": T - 30, "quoi": "prise", "pourquoi": "envoi au débrideur : langue-nuit"},
    {"quand": T - 40, "quoi": "refus", "pourquoi": "envoi au débrideur : refus S17 : temporaire : prise differee abandonnee par Sonarr au RSS de 16:33 (23/12)"},
    {"quand": T - 50, "quoi": "report", "pourquoi": "une meilleure version existe mais n'est pas dans le cache du débrideur"},
    {"quand": T - 60, "quoi": "mesure", "pourquoi": "version lue chez le débrideur avant la prise", "mesure": "3840x2160, 7830 s, DV 8 ; TrueHD Atmos 7.1, AC-3 5.1"},
    {"quand": T - 70, "quoi": "existe_mieux", "pourquoi": "meilleure version réellement présente : Remux-2160p DV P8 TrueHD Atmos, VO, C411"},
    {"quand": T - 80, "quoi": "prepare", "pourquoi": "recherche des sous-titres français de S01E09 (Bazarr)"},
    {"quand": T - 90, "quoi": "attente", "pourquoi": "remplacé (remplacements-langue 20261223) : 1080p WEB -> 1080p Remux (C411, 31.5 Go) : pistes réelles eng+fre"},
    {"quand": T - 100, "quoi": "inconnu", "pourquoi": "quelque chose via Prowlarr (C411) : Film.2020.1080p.WEB.x264-GRP"},
]
ph = [I.phrase(l) for l in LIGNES]
verifier("toutes les phrases sans jargon (release, service, indexeur, palier, motif)", all(p and not JARGON.search(p) for p in ph))
verifier("remplacement : avant → après en clair", ph[0].startswith("Remplacée le ") and "SD → 4K · Remux · HDR10 · DTS-HD MA · VF + VO" in ph[0])
verifier("attente : motif dit en clair", "langue de ta version n'est pas connue" in ph[1])
verifier("refus : nouvel essai plus tard", "nouvel essai plus tard" in ph[4])
verifier("mesure avant prise : 4K · Dolby Vision · TrueHD Atmos", "4K · Dolby Vision · TrueHD Atmos" in ph[6])
verifier("attente puis remplacée : 1080p · WEB vers 1080p · Remux", "de 1080p · WEB vers 1080p · Remux" in ph[9])
verifier("ligne inconnue : nettoyée (nom de release remplacé par sa qualité)", "1080p · WEB" in ph[10] and "Prowlarr" not in ph[10])
verifier("journal : ligne complète seule (recent.json) lue aussi",
         "SD → 4K" in I.phrase({"quand": T, "quoi": "remplace", "ligne": "02/01 00:31 Remplacé : SDTV  (und) → Film.Exemple.2015.MULTI.VF2.2160p.UHD.BLURAY.REMUX.HDR.DTS.HD.MA.5.1.HEVC-tlub (eng+fre, C411) ; règle : langue de la maison (vague 1)"}))

# ---------------------------------------------------------------- pourquoi
verifier("aucun fichier : pas de réponse (rien affiché)", I.pourquoi("movie", 1)["reponse"] is None)
ecrire("decisions/titres/film-4242.json", {"cle": "film-4242", "titre": "Film exemple", "reponse": "Remplacé (C411)…", "lignes": LIGNES + [dict(LIGNES[3])]})
p = I.pourquoi("movie", 4242)
verifier("pourquoi : la plus récente d'abord, refaite (pas la phrase brute)", p["reponse"] == ph[0])
verifier("pourquoi : historique sans doublon, 7 au plus", 0 < len(p["historique"]) <= 7 and len({x["texte"] for x in p["historique"]}) == len(p["historique"]))
verifier("série : clé serie-<tmdb>", I.pourquoi("tv", 4242)["reponse"] is None)
ecrire("decisions/titres/film-2.json", "{pas du json")
verifier("fichier illisible : rien", I.pourquoi("movie", 2)["reponse"] is None)

# ---------------------------------------------------------------- journal
ecrire("decisions/recent.json", {"maj": T, "lignes": [
    {"cle": "film-4242", "titre": "Film exemple", "quand": T, "quoi": "remplace", "ligne": "02/01 00:31 Remplacé : SDTV  (und) → Film.Exemple.2015.MULTI.VF2.2160p.UHD.BLURAY.REMUX.HDR.DTS.HD.MA.5.1.HEVC-tlub (eng+fre, C411) ; règle : x"},
    {"cle": "film-4242", "titre": "Film exemple", "quand": T - 1, "quoi": "remplace", "ligne": "02/01 00:31 Remplacé : SDTV  (und) → Film.Exemple.2015.MULTI.VF2.2160p.UHD.BLURAY.REMUX.HDR.DTS.HD.MA.5.1.HEVC-tlub (eng+fre, C411) ; règle : x"},
    {"cle": "station-plafond", "titre": "Plafond de nuit", "quand": T, "quoi": "report", "ligne": "02/01 00:32 Reporté : remplacements-langue"},
    {"cle": "film-9", "titre": "?", "quand": T, "quoi": "prise", "ligne": "25/12 Pris : envoi au débrideur"}]})
j = I.journal()["lignes"]
verifier("journal : titres seulement (pas la station), sans doublon ni titre inconnu", len(j) == 1 and j[0]["titre"] == "Film exemple" and not JARGON.search(j[0]["texte"]))

# ---------------------------------------------------------------- raisons, suite, station
ecrire("usage/scores-parent.json", {"pour_toi": [{"cle": "film-412656", "raison": "Parce que tu as aimé « Spider-Man » (avec Tom Holland)."}],
                                    "bibliotheque": [{"cle": "serie-5", "raison": "Tu regardes souvent des séries policières."}]})
r = I.raisons("parent")
verifier("vraie raison : film et série, par (type, tmdb)", r.get(("movie", 412656), "").startswith("Parce que tu as aimé") and ("tv", 5) in r)
verifier("profil inconnu ou nom bizarre : rien", I.raisons("../x") == {} and I.raisons("autre") == {})
ecrire("anticiper/suite.json", {"series": [
    {"tmdb": 4243, "titre": "Série un", "profil": "parent", "suivant": {"episode": "S01E04", "pret": True}},
    {"tmdb": 4244, "titre": "Série deux", "profil": "parent", "suivant": {"episode": "S01E09", "pret": False, "manques": ["sous-titres"]}},
    {"tmdb": 4245, "titre": "Autre", "profil": "p2", "suivant": {"episode": "S02E03", "pret": True}}]})
s = I.suite("parent", lambda t: "https://img/%d.jpg" % t)["items"]
verifier("la suite est prête : seulement l'épisode prêt du profil", len(s) == 1 and s[0]["episode"] == "S01E04" and s[0]["texte"] == "Épisode 4 prêt, saison 1"
         and s[0]["poster"].endswith("4243.jpg"))
verifier("autre profil : sa propre suite", [x["titre"] for x in I.suite("p2")["items"]] == ["Autre"])
verifier("profil Enfants sans suite : rien", I.suite("enfants")["items"] == [])
verifier("station sans fichiers : rien", I.etat()["superviseur"] is None and I.etat()["espace"] is None)
ecrire("superviseur.json", {"quand": T, "ligne_bilan": None, "resume": {"graves": 1, "a_voir": 2},
                            "constats": [{"gravite": "grave", "titre": "File bloquée (C411)"}, {"gravite": "info", "titre": "x"}]})
ecrire("anticiper/espace.json", {"projection": [{"date": "2026-12-24", "wd_libre_go": 2943}, {"date": "2027-02-22", "wd_libre_go": 2746}], "rythme_go_nuit": 28.2})
e = I.etat()
verifier("station : points graves et à voir dits en clair", e["superviseur"] == "Surveillance de la station : 1 point grave et 2 points à voir.")
verifier("station : constats sans nom d'indexeur, info exclue", [c["titre"] for c in e["constats"]] == ["File bloquée"])
verifier("place disque : projection en une phrase", e["espace"] == "Place libre : 2\u202f943 Go aujourd'hui, environ 2\u202f746 Go le 22 février.")

# ---------------------------------------------------------------- recherche locale
verifier("recherche : sans index, rien", I.recherche("la suite de Dune", "parent") is None)
ecrire("recherche/index.json", {"entrees": {
    "film-1": {"id": "film-1", "type": "film", "titre": "Dune", "annee": 2021, "ou": "mediatheque", "tmdb": 1, "saga": "Dune", "saga_id": 9, "enfants": False, "texte": "dune desert"},
    "film-2": {"id": "film-2", "type": "film", "titre": "Dune : Deuxième partie", "annee": 2024, "ou": "mediatheque", "tmdb": 2, "saga": "Dune", "saga_id": 9, "enfants": False, "texte": "dune desert"}},
    "alias": {"dune": ["film-1"]}, "personnes": {}, "sagas": {"9": ["film-1", "film-2"]}, "synonymes": {}})
ecrire("recherche/reponses-parent.json", {"la_suite": {}})
r = I.recherche("la suite de Dune", "parent")
verifier("recherche : « la suite de Dune » -> Deuxième partie", bool(r) and r.get("intention") == "suite" and r["items"] and r["items"][0]["titre"].startswith("Dune : Deuxième"))
verifier("recherche : une demande ordinaire reste aux règles (sans force)", I.recherche("un film drôle", "parent") is None)

# ---------------------------------------------------------------- page
js = open(os.path.join(APP, "intel.js"), encoding="utf-8").read()
vj = open(os.path.join(APP, "vitrine.js"), encoding="utf-8").read()
verifier("page : rayon « La suite est prête » rangé après « Reprendre »", '"s-reprendre","s-suite"' in vj and "if(!it.length){if(s)s.remove();return}" in js)
verifier("page : « Pourquoi cette version » dans « Plus d'options », rien sans réponse", "#d-plus-opt .d-corps" in js and "if(!d||!d.ok||!d.reponse)return" in js)
verifier("page : rien d'outil sur l'accueil hors le rayon (journal et station dans Réglages)", "dialog.d-reglages[open]" in js)

print("intel : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
