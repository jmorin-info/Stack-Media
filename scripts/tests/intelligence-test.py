#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Essais hors ligne du chantier intelligence-20261224 (scripts/intelligence/) : superviseur, journal des décisions, anticipation, usage,
recherche. Tout tourne sur une FAUSSE pile dans un dossier temporaire (INTEL_RACINE) : aucun réseau, aucun systemd (INTEL_SANS_SYSTEMD),
aucune écriture hors du dossier temporaire ; les données de la fausse pile ne doivent pas changer (empreintes avant / après).
Lancer : python3 -I scripts/tests/intelligence-test.py  (code 0 = tout vert)."""
import datetime, hashlib, importlib.util, io, json, os, shutil, sqlite3, sys, tempfile, time, contextlib

PILE = "/srv/media-stack"
TMP = tempfile.mkdtemp(prefix="intel-essai-")
R = os.path.join(TMP, "pile")
MAINTENANT = datetime.datetime(2026, 12, 25, 7, 14).timestamp()
os.environ.update(INTEL_RACINE=R, INTEL_SORTIE=os.path.join(TMP, "sortie"), INTEL_ETAT=os.path.join(TMP, "etat"), INTEL_SANS_SYSTEMD="1",
                  INTEL_SANS_CHOWN="1", INTEL_MAINTENANT=str(MAINTENANT), INTEL_POOL=os.path.join(TMP, "pool"), INTEL_TRIDENT=os.path.join(TMP, "trident"),
                  PLAFOND_NUIT_ETAT=os.path.join(TMP, "plafond-etat.json"), PLAFOND_NUIT_CONFIG=os.path.join(R, "config/plafond-nuit.json"))
OK, KO = [0], []


def verifier(cond, nom):
    if cond:
        OK[0] += 1
    else:
        KO.append(nom)
        print("ÉCHEC :", nom)


def ecrire(rel, d):
    p = os.path.join(R, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(d if isinstance(d, str) else json.dumps(d, ensure_ascii=False))
    return p


def base(rel, schema, lignes):
    p = os.path.join(R, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    c = sqlite3.connect(p)
    for s in schema:
        c.execute(s)
    for sql, v in lignes:
        c.execute(sql, v)
    c.commit()
    c.close()


def date(j, h=20, m=0):
    return datetime.datetime(2026, 12, j, h, m).timestamp()


# ------------------------------------------------------------------------------------------------ fausse pile
for d in ("scripts", "scripts/qualite"):
    os.makedirs(os.path.join(R, d), exist_ok=True)
for f in ("plafond_nuit.py", "seuils_espace.py"):
    os.symlink(os.path.join(PILE, "scripts", f), os.path.join(R, "scripts", f))
os.symlink(os.path.join(PILE, "scripts/qualite/qualite_lib.py"), os.path.join(R, "scripts/qualite/qualite_lib.py"))
ecrire("config/plafond-nuit.json", {"films": 8, "saisons": 3, "go": 400, "reserve": {"manuel": {"films": 1, "saisons": 1, "go": 60}, "defaut": {"films": 2, "saisons": 1, "go": 80}}})
ecrire("config/seuils-espace.json", json.load(open(os.path.join(PILE, "config/seuils-espace.json"))))
REGLES = {"c1_son_garde": "actif", "c2_edition_ordre": "actif", "c3_dv_selon_master": "actif", "c4_noms_son": "actif", "b6_garde_edition": "actif"}
ecrire("config/qualite/regles-v2.json", REGLES)
ecrire("config/arte/reglages.json", {"auto": {"actif": False}, "menage": {"actif": False}})
ecrire("config/demandes/data/gouts-reglages.json", {"auto_demande": False})
ecrire("config/bilan-profils.json", {"actif": True, "profils": {"parent": {"abonne": False}}})
ecrire("config/home-cinema/chaine-decodage.json", {"secours_sans_dts": {"actif": False}})
ecrire("config/demandes/data/profils/profils.json", {"profils": [{"id": "parent", "nom": "Parent", "enfant": False}, {"id": "camille", "nom": "Camille", "enfant": False},
                                                                 {"id": "enfants", "nom": "Enfants", "enfant": True}]})
ecrire("config/demandes/data/profils/regles.json", {"regles": [{"genre": "tv", "tmdb": 90001, "vers": "camille"}]})
ecrire("scripts/tests/tout-lancer.py", "SERIES = [\n" + "\n".join('    ("serie-%d", [PY, "-I", TESTS + "/serie-%d-test.py"], 60, True, "nuit"),' % (i, i) for i in range(40)) + "\n]\n")
ecrire("scripts/tests/oubliee-test.py", "# série hors du lanceur\n")
ecrire("plan/ESSAI-20261224.md", "- Première nuit le 25/12 à 03:20 : à lire dans le bilan.\n- Premier bilan le 30/12 à 07:30.\n")
ecrire("config/intelligence/synonymes.json", json.load(open(os.path.join(PILE, "config/intelligence/synonymes.json"))))
# médiathèque : deux films de Nolan (un noté 5, l'autre non vu), un film familial, un film d'horreur, une saga (1 possédé, 1 ailleurs)
COL = {"1": {"t": "Inception", "to": "Inception", "a": 2010, "d": 148, "g": ["Action", "Science-Fiction"], "l": "en", "r": ["Christopher Nolan"], "ac": ["Leonardo DiCaprio"], "note": 8.4},
       "2": {"t": "Tenet", "to": "Tenet", "a": 2020, "d": 150, "g": ["Action", "Science-Fiction"], "l": "en", "r": ["Christopher Nolan"], "ac": ["John David Washington"], "note": 7.2},
       "3": {"t": "Le Roi lion", "to": "The Lion King", "a": 1994, "d": 88, "g": ["Animation", "Familial"], "l": "en", "r": ["Roger Allers"], "ac": [], "note": 8.2},
       "4": {"t": "Saw", "to": "Saw", "a": 2004, "d": 103, "g": ["Horreur", "Thriller"], "l": "en", "r": ["James Wan"], "ac": [], "note": 7.4},
       "5": {"t": "Dune", "to": "Dune", "a": 2021, "d": 155, "g": ["Science-Fiction"], "l": "en", "r": ["Denis Villeneuve"], "ac": [], "note": 7.8, "s": {"id": 77, "nom": "Dune Collection"}}}
ecrire("config/demandes/data/collections/collections.json", {"films": COL})
ecrire("config/demandes/data/biblio-releve.json", {"films": [{"tmdb": "5", "titre": "Dune", "vu": 1, "der": "2026-12-20", "min": 155}],
                                                     "series": [{"id": 10, "tmdb": "500", "titre": "Nocturne", "vus": 2, "total": 4, "der": "2026-12-22", "genres": ["Drame"]}],
                                                     "episodes": [{"s": 10, "vu": 1, "der": "2026-12-22", "se": 1, "ep": 1}, {"s": 10, "vu": 1, "der": "2026-12-22", "se": 1, "ep": 2}]})
ecrire("config/demandes/data/ma-liste.json", {"parent": [{"type": "movie", "tmdb": 2, "ajoute": date(20)}]})
ecrire("config/demandes/data/enfants-exclusions.json", {"movie": {}, "tv": {}, "motifs": []})
ecrire("config/demandes/data/visionnage/journal-2026.jsonl", "\n".join(json.dumps(x) for x in [
    {"titre": "Ep", "type": "episode", "tmdb_serie": 500, "s": 1, "e": 2, "debut": date(22, 21), "fin": date(22, 22), "vu_s": 2700, "duree": 2800, "termine": True},
    {"titre": "Ep", "type": "episode", "tmdb_serie": 500, "s": 1, "e": 1, "debut": date(21, 21), "fin": date(21, 22), "vu_s": 2700, "duree": 2800, "termine": True},
    {"titre": "ZZ Essai", "type": "episode", "tmdb_serie": 999, "s": 1, "e": 1, "debut": date(21, 3), "fin": date(21, 4), "vu_s": 10, "duree": 2800, "termine": True}]) + "\n")
base("config/demandes/data/notes.db", ["create table notes (profil, genre, tmdb, etoiles, titre, annee, quand, source, kodi_val, kodi_etat)"],
     [("insert into notes values (?,?,?,?,?,?,?,?,?,?)", ("parent", "movie", 1, 5, "Inception", 2010, date(20), "page", None, None))])
FICHE_SUITE = {"titre": "Dune : Deuxième partie", "sortie": "2024-02-28", "annee": 2024, "genres": ["Science-Fiction"], "saga": {"id": 77, "nom": "Dune - Saga"},
               "realisateurs": ["Denis Villeneuve"], "langue": "en"}
FICHE_A_VENIR = {"titre": "Film Futur", "sortie": "2027-02-01", "annee": 2027, "genres": ["Action"], "realisateurs": ["Christopher Nolan"], "langue": "en"}
base("config/demandes/data/gouts.db", ["create table fiche (cle text primary key, maj, json)", "create table ignore (profil, cle, quand)",
                                       "create table resultat (profil, maj, json)"],
     [("insert into fiche values (?,?,?)", ("movie:6", 0, json.dumps(FICHE_SUITE))), ("insert into fiche values (?,?,?)", ("movie:7", 0, json.dumps(FICHE_A_VENIR))),
      ("insert into fiche values (?,?,?)", ("tv:500", 0, json.dumps({"titre": "Nocturne", "episodes": [["2027-01-10", 2, 1]]})))])
base("config/demandes/data/dispo.db", ["create table verif (cle text primary key, maj, ok, json)"],
     [("insert into verif values (?,?,?,?)", ("movie:6", date(24), 1, json.dumps({"ok": True, "indexeur": "C411", "release": "Dune.Part.Two.2160p"})))])
POOL = os.path.join(TMP, "pool")
EPS = {}
for e in (1, 2, 3, 4):
    p = os.path.join(POOL, "tv/Nocturne/Season 01/Nocturne - S01E%02d [WEBDL-1080p].mkv" % e)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(b"x")
    EPS[e] = p
open(os.path.join(POOL, "tv/Nocturne/Season 01/Nocturne - S01E03 [WEBDL-1080p].fr.srt"), "w").write("1\n")
base("config/demandes/data/reperes.db", ["create table r (chemin, smb, genre, serie, titre, tvdb, tmdb, saison, episode, episodes, sonarr_serie, sonarr_ep, radarr, kodi, duree, etat, json)"],
     [("insert into r (chemin, genre, serie, titre, tmdb, saison, episode, sonarr_serie) values (?,?,?,?,?,?,?,?)", (EPS[e], "ep", "sonarr:9", "Nocturne", 500, 1, e, 9)) for e in EPS]
     + [("insert into r (chemin, genre, titre, tmdb, radarr) values (?,?,?,?,?)", ("/x/Tenet.mkv", "film", "Tenet", 2, 20))])
ecrire("config/demandes/data/pistes-audio.json", {"smb://h/Nocturne - S01E03 [WEBDL-1080p].mkv": {"type": "episode", "regle": "vo-stfr", "vo": "eng", "langues": ["eng"]},
                                                  "smb://h/Nocturne - S01E04 [WEBDL-1080p].mkv": {"type": "episode", "regle": "vo-stfr", "vo": "eng", "langues": ["eng"]}})
ecrire("config/demandes/data/integrite/rapport.json", {"problemes": []})
ecrire("config/demandes/data/liens/etat.json", {"titres": {}, "historique": []})
os.makedirs(os.path.join(POOL, ".corbeille/radarr"), exist_ok=True)
for j, taille in ((20, 3), (21, 2), (22, 4)):
    p = os.path.join(POOL, ".corbeille/radarr/f%d.mkv" % j)
    with open(p, "wb") as f:
        f.truncate(taille * 1000)
    os.utime(p, (date(j), date(j)))
# traces des files
base("config/qualite/etat.db", ["create table remplacements (id, film_id, titre, date, statut, ancien_fichier_id, ancien_chemin, ancien_rang, ancien_langues, ancien_dv, "
                                "release, release_rang, attendu_dv, profil_avant, monitored_avant, profil_pose, indexeur, nouveau_fichier_id, nouveau_dv, detail, fin)",
                                "create table audit (film_id, derniere_recherche, rang_actuel, meilleur, verdict)", "create table tentatives (film_id, release, date, resultat)"],
     [("insert into remplacements (film_id, titre, date, statut, ancien_chemin, ancien_rang, release, release_rang, indexeur, detail, fin) values (?,?,?,?,?,?,?,?,?,?,?)",
       (20, "Tenet", "2026-12-24 23:10:00", "ok", "/x/Tenet (2020) [Bluray-1080p][DTS 5.1].mkv", 30, "Tenet.2160p.REMUX", 90, "C411", "attendu aucun, reel aucun", "2026-12-24 23:20:00")),
      ("insert into audit values (?,?,?,?,?)", (21, "2026-12-19 01:00:00", 30, "{}", "a jour"))])
ecrire("config/qualite/ameliorer.log", "\n".join(["2026-12-24 22:2%d:00 ticket tv:9 « Nocturne » : envoye -> envoye : Envoyé : S01 480p -> 1080p" % i for i in range(3)]) + "\n")
ecrire("config/qualite/file-remux.json", {"films": [{"id": 20, "titre": "Tenet", "motif": "sans-perte", "ajoute": "2026-12-19 12:00:00", "etat": "aucune",
                                                       "message": "Seul remux en cache = Extended : écarté", "dernier_examen": date(23), "prio": 8}]})
ecrire("sauvegardes/pistes-audio/observations.jsonl", "\n".join(json.dumps(x) for x in [
    {"fichier": "/m/A.mkv", "titre": "A", "regle": "vo-stfr", "attendue": {"langue": "eng"}, "choisie": {"langue": "fre"}, "bascule": True},
    {"fichier": "/m/A.mkv", "titre": "A", "regle": "vo-stfr", "attendue": {"langue": "eng"}, "choisie": {"langue": "fre"}, "bascule": True},
    {"fichier": "/m/B.mkv", "titre": "B", "regle": "vo-stfr", "attendue": {"langue": "eng"}, "choisie": {"langue": "fre"}, "bascule": True},
    {"fichier": "/var/media/.TEST-STREAM/C.mkv", "titre": "C", "regle": "vo-stfr", "attendue": {"langue": "eng"}, "choisie": {"langue": "fre"}, "bascule": True}]) + "\n")
ecrire("config/demandes/data/arte/catalogue.json", {"programmes": {"1-A": {"titre": "Le retour des baleines à bosse", "resume": "Les baleines reviennent au Canada.", "duree_s": 3000, "theme": "nature"},
                                                                   "2-A": {"titre": "Rome antique", "resume": "Histoire de l'empire.", "duree_s": 3000, "theme": "histoire"}}})


def empreinte():
    h = hashlib.sha1()
    for d, _, fs in sorted(os.walk(R)):
        for f in sorted(fs):
            p = os.path.join(d, f)
            if os.path.islink(p):
                continue
            h.update(p.encode())
            h.update(open(p, "rb").read())
    return h.hexdigest()


def charger(nom, fichier):
    sp = importlib.util.spec_from_file_location(nom, os.path.join(PILE, "scripts/intelligence", fichier))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


sys.path.insert(0, os.path.join(PILE, "scripts/intelligence"))
sys.dont_write_bytecode = True
AVANT = empreinte()
silence = contextlib.redirect_stdout(io.StringIO())

# ------------------------------------------------------------------------------------------------ superviseur
SV = charger("superviseur", "superviseur.py")
with silence:
    r = SV.executer(False)
ids = {c["id"]: c for c in r["constats"]}
verifier(not os.path.exists(os.path.join(TMP, "sortie/superviseur.json")), "superviseur --simuler n'écrit rien")
verifier("plafond-non-compte:films" in ids, "plafond : remplacement de la nuit non compté repéré (recomptage indépendant)")
verifier("tests-hors-lanceur" in ids and "oubliee-test.py" in ids["tests-hors-lanceur"]["detail"], "série de tests hors du lanceur repérée")
verifier(not [c for c in r["constats"] if c["gravite"] == "grave"], "pile propre : aucun constat grave")
verifier(any("ESSAI-20261224" in e["fichier"] for e in r["promesses"]["dues_24h"]), "promesse datée arrivée à échéance relevée")
verifier(any("30/12" in e["texte"] for e in r["promesses"]["a_venir_7j"]) and not any("30/12" in e["texte"] for e in r["promesses"]["dues_24h"]), "promesse future rangée « à venir »")
with silence:
    r1 = SV.executer(True)
verifier(os.path.exists(os.path.join(TMP, "sortie/superviseur.json")), "superviseur --appliquer écrit sa sortie")
verifier(r1["ligne_bilan"] and r1["ligne_bilan"].startswith("Superviseur : ") and r1["ligne_bilan"].count(".") >= 1, "une phrase au bilan au premier passage")
with silence:
    r2 = SV.executer(True)
verifier(r2["ligne_bilan"] is None, "deuxième passage identique : silence (rien de nouveau)")
ecrire("config/arte/reglages.json", {"auto": {"actif": True}, "menage": {"actif": False}})
with silence:
    r3 = SV.executer(True)
verifier(r3["ligne_bilan"] and "réglage changé" in r3["ligne_bilan"] and "arte.auto" in r3["ligne_bilan"], "interrupteur changé : dit une fois")
with silence:
    r3b = SV.executer(True)
verifier(r3b["ligne_bilan"] is None, "interrupteur changé : pas redit le lendemain")
ecrire("config/plafond-nuit.json", '{"films": 8, "sais')
with silence:
    r4 = SV.executer(True)
verifier(any(c["id"] == "reglage-illisible:config/plafond-nuit.json" and c["gravite"] == "grave" for c in r4["constats"]), "réglage illisible = grave")
verifier(r4["ligne_bilan"] and "illisible" in r4["ligne_bilan"] and "cause probable" in r4["ligne_bilan"], "phrase avec la cause probable et l'action")
with silence:
    r4b = SV.executer(True)
verifier(r4b["ligne_bilan"] and "illisible" in r4b["ligne_bilan"], "une urgence est redite chaque jour")
ecrire("config/plafond-nuit.json", {"films": 8, "saisons": 3, "go": 400, "reserve": {"manuel": {"films": 1, "saisons": 1, "go": 60}, "defaut": {"films": 2, "saisons": 1, "go": 80}}})
ecrire("config/qualite/regles-v2.json", dict(REGLES, c1_son_garde="coupe"))
with silence:
    r5 = SV.executer(False)
verifier(any(c["id"] == "protections-eteintes" for c in r5["constats"]), "protection de qualité éteinte = grave")
ecrire("config/qualite/regles-v2.json", REGLES)
ecrire("config/qualite/regles-v2-etat.json", {"quand": int(MAINTENANT - 3600), "cause": "FileNotFoundError", "ligne_bilan": "Règles de qualité : fichier illisible"})
os.makedirs(os.path.join(R, "scripts/tests"), exist_ok=True)
ecrire("scripts/tests/fautif-test.py", "import os\nos.environ['QUALITE_" + "REGLES_V2'] = '/tmp/x'\n")   # coupé : ce fichier-ci ne doit pas être pris pour le fautif
with silence:
    r6 = SV.executer(False)
fa = [c for c in r6["constats"] if c["id"] == "regles-fausse-alerte"]
verifier(fa and "fautif-test.py" in fa[0]["cause"], "fausse alerte « règles illisibles » expliquée, essai fautif nommé")
os.remove(os.path.join(R, "config/qualite/regles-v2-etat.json"))
ecrire("config/seuils-espace.json", {"pool": {"arret_facultatif_go": 500, "arret_remplacements_go": 600, "garde_office_go": 500, "arret_essentiel_go": 300, "alerte_libre_pct": 16}})
with silence:
    r7 = SV.executer(False)
verifier(any(c["id"] == "seuils-ordre" for c in r7["constats"]), "échelle d'espace dans le désordre repérée")
ecrire("config/seuils-espace.json", json.load(open(os.path.join(PILE, "config/seuils-espace.json"))))
ecrire("scripts/tests/tout-lancer.py", "")
with silence:
    r8 = SV.executer(False)
verifier(any(c["id"] == "lanceur-vide" and c["gravite"] == "grave" for c in r8["constats"]), "lanceur de nuit vidé = grave")
ecrire("scripts/tests/tout-lancer.py", "SERIES = [\n" + "\n".join('    ("serie-%d", [PY, "-I", TESTS + "/serie-%d-test.py"], 60, True, "nuit"),' % (i, i) for i in range(40)) + "\n]\n")
verifier(SV.court("abc (détail) ; suite", 90) == "abc", "phrase : cause courte sans parenthèse")

# ------------------------------------------------------------------------------------------------ journal des décisions
JD = charger("journal_decisions", "journal-decisions.py")
with silence:
    T = JD.calculer()
verifier("film-2" in T, "décision rangée sous le TMDb (Radarr 20 -> TMDb 2 par les repères)")
verifier(T.get("film-2", {}).get("reponse", "").startswith("Remplacé le 24/12"), "« pourquoi » : remplacé, avec la date")
verifier(len([l for l in T.get("serie-500", {}).get("lignes", []) if l["source"] == "ameliorer.log"]) == 1, "tickets répétés regroupés en une ligne")
with silence:
    JD.ecrire(T)
verifier(os.path.exists(os.path.join(TMP, "sortie/decisions/titres/film-2.json")), "un fichier par titre")
idx = json.load(open(os.path.join(TMP, "sortie/decisions/index.json")))
verifier(idx["noms"].get("tenet") == ["film-2"], "index par titre normalisé")
verifier(all(isinstance(v, int) for v in idx["sources"].values() if not str(v).startswith("erreur")) and not any(str(v).startswith("erreur") for v in idx["sources"].values()),
         "toutes les sources relues sans erreur")

# ------------------------------------------------------------------------------------------------ usage (goûts, habitudes, lecture)
US = charger("usage", "usage.py")
U = US.calculer()
bib = {x["titre"]: x for x in U["scores"]["parent"]["bibliotheque"]}
verifier("Tenet" in bib and "même réalisateur : Christopher Nolan" in (bib["Tenet"]["raison"] or ""), "score expliqué : même réalisateur qu'un film noté 5")
verifier("Inception" not in bib, "un film déjà noté n'est pas reproposé")
verifier(bib.get("Tenet", {}).get("score", 0) > bib.get("Saw", {}).get("score", 0), "le film du réalisateur aimé passe devant")
verifier(all(x["score"] <= 99 for x in bib.values()), "scores bornés")
verifier(U["gouts"]["enfants"]["signaux"] == 0 and U["scores"]["enfants"]["bibliotheque"] == [], "Enfants : aucun goût emprunté aux adultes")
verifier(U["gouts"]["camille"]["signaux"] == 0, "Camille : ses goûts ne viennent que de ses signaux")
verifier(len(U["lecture"]["propositions"]) == 1 and U["lecture"]["observations_reelles"] == 3, "préférence de lecture : 3 choix à la main sur 2 titres -> 1 proposition, essais écartés")
verifier(U["habitudes"]["profils"]["parent"]["seances"] == 2, "habitudes : séances d'essai écartées")

# ------------------------------------------------------------------------------------------------ anticiper
os.makedirs(os.path.join(TMP, "sortie/usage"), exist_ok=True)
AN = charger("anticiper", "anticiper.py")
A = AN.calculer()
se = A["suite"]["series"]
verifier(se and se[0]["titre"] == "Nocturne" and se[0]["suivant"]["episode"] == "S01E03", "épisode suivant trouvé")
verifier(se and se[0]["suivant"]["pret"] is True, "épisode suivant prêt (fichier, VO, sous-titres français présents)")
sg = A["suite"]["sagas"]
verifier(sg and sg[0]["suivant"] == "Dune : Deuxième partie" and sg[0]["disponibilite"]["etat"] == "trouvee", "suite de saga : disponibilité selon ce qui a été trouvé chez les indexeurs")
so = {x["titre"]: x for x in A["sorties"]["titres"]}
verifier("Film Futur" in so and so["Film Futur"]["disponibilite"]["etat"] == "non_verifiee", "sortie à venir : jamais « disponible » sur la seule date")
verifier(A["espace"]["corbeille"]["fichiers"] == 3 and A["espace"]["projection"], "projection de place calculée")
os.remove(os.path.join(POOL, "tv/Nocturne/Season 01/Nocturne - S01E03 [WEBDL-1080p].fr.srt"))
A2 = AN.calculer()
verifier(not A2["suite"]["series"][0]["suivant"]["pret"] and any("sous-titres" in m for m in A2["suite"]["series"][0]["suivant"]["manques"]),
         "sous-titres absents : épisode pas prêt, proposition")
verifier(A2["suite"]["propositions"] and "voie existante" in A2["suite"]["propositions"][0], "proposition qui nomme la voie existante (rien de fait)")

# ------------------------------------------------------------------------------------------------ recherche
RE = charger("recherche", "recherche.py")
import recherche_lib as RL  # noqa: E402
I = RE.construire()
rep = RE.reponses(I, "parent")
verifier(RL.comprendre("la suite de Dune", I)["intention"] == "suite", "« la suite de … » compris")
r_ = RL.repondre("la suite de Dune", "parent", I, rep)
verifier(r_["items"] and r_["items"][0]["titre"] == "Dune : Deuxième partie", "la suite d'un film de saga (même saga par identifiant, noms différents)")
r_ = RL.repondre("un documentaire sur les baleines", "parent", I, rep)
verifier(r_["intention"] == "documentaire" and r_["items"] and "baleines" in r_["items"][0]["titre"], "documentaire par sujet (ARTE)")
verifier(RL.comprendre("un film court pour ce soir", I)["intention"] == "ce_soir_court", "« film court pour ce soir » compris")
verifier(RL.comprendre("un Nolan", I) == {"intention": "personne", "personne": "christopher nolan"}, "« un Nolan » -> la personne")
r_ = RL.repondre("le prochain épisode de Nocturne", "parent", I, rep)
verifier(r_["intention"] == "suite", "« le prochain épisode de … » compris")
r_ = RL.repondre("un film avec Leonardo DiCaprio", "enfants", I, RE.reponses(I, "enfants"))
verifier(not r_["items"], "profil Enfants : rien d'inadapté, même par une personne")
r_ = RL.repondre("Le Roi lion", "enfants", I, RE.reponses(I, "enfants"))
verifier(r_["items"] and r_["items"][0]["titre"] == "Le Roi lion", "profil Enfants : titre adapté trouvé")

# ------------------------------------------------------------------------------------------------ préparer la suite (doublure des voies existantes)
PS = charger("preparer_suite", "preparer-suite.py")


class Doublure:
    def __init__(self, budget=True, espace=True, plafond=True, sous_titres=False):
        self.b, self.e, self.p, self.st = budget, espace, plafond, sous_titres
        self.sonarr, self.bazarr, self.reserve, self.plafond_note = [], [], [], []

    def series(self):
        return [{"id": 9, "tmdbId": 500, "title": "Nocturne", "seriesType": "anime", "path": "/data/library/tv/Nocturne"},
                {"id": 8, "tmdbId": 600, "title": "Hanna", "seriesType": "standard", "path": "/data/trident/series/Hanna"}]

    def episodes(self, sid):
        if sid == 8:
            return [{"id": 81, "seasonNumber": 1, "episodeNumber": 8, "hasFile": True, "airDateUtc": "2019-03-01T00:00:00Z"},
                    {"id": 82, "seasonNumber": 2, "episodeNumber": 1, "hasFile": False, "airDateUtc": "2020-07-03T04:00:00Z"},
                    {"id": 83, "seasonNumber": 2, "episodeNumber": 2, "hasFile": False, "airDateUtc": "2020-07-03T04:00:00Z"}]
        return [{"id": 90 + e, "seasonNumber": 1, "episodeNumber": e, "hasFile": True, "airDateUtc": "2026-01-0%dT00:00:00Z" % e,
                 "episodeFile": {"path": "/data/library/tv/Nocturne/Season 01/Nocturne - S01E%02d.mkv" % e}} for e in (1, 2, 3)]

    def file_attente(self):
        return set()

    def cout(self, serie, saison):
        return 14 if serie.get("seriesType") == "anime" else 6

    def budget(self, cout):
        return self.b, "10+%d/150 req/h" % cout

    def reserver(self, cout, motif):
        self.reserve.append(cout)

    def chercher_episode(self, eid):
        self.sonarr.append(eid)

    def plafond(self, appliquer, titre):
        return self.p, "" if self.p else "plafond commun de la nuit : 3 saison(s) sur 2 (classe qualite)"

    def noter_plafond(self, titre):
        self.plafond_note.append(titre)

    def espace(self, chemin):
        return self.e, "Trident : 2500 Go libres" if self.e else "WD : 590 Go libres, arrêt à 800 Go"

    def bazarr_episode(self, eid):
        return {"subtitles": [{"code2": "fr", "forced": False, "path": "/x.srt"}] if self.st else []}

    def chercher_soustitres(self, sid, eid):
        self.bazarr.append(eid)


ecrire("config/demandes/data/visionnage/etat.json", {"lecture": {"en_cours": False, "maj": int(MAINTENANT)}})
ecrire("config/demandes/data/liens/etat.json", {"maj": int(MAINTENANT), "titres": {}})
SUITE_ESSAI = {"maj": int(MAINTENANT), "series": [
    {"cle": "serie-600", "tmdb": 600, "titre": "Hanna", "profil": "parent", "dernier_vu": "S01E08", "dernier_vu_le": "22/12", "suivant": {"episode": None, "pret": False, "manques": []}},
    {"cle": "serie-500", "tmdb": 500, "titre": "Nocturne", "profil": "parent", "dernier_vu": "S01E02", "dernier_vu_le": "22/12",
     "suivant": {"episode": "S01E03", "pret": False, "manques": ["sous-titres français absents (fichier externe)"], "lien": False}},
    {"cle": "serie-700", "tmdb": 700, "titre": "Ancienne", "profil": "parent", "dernier_vu": "S01E01", "dernier_vu_le": "01/09", "suivant": {"episode": None}}],
    "sagas": [{"saga": "Bad Boys", "vu": "Bad Boys for Life", "suivant": "Bad Boys : Ride or Die", "possede": False, "disponibilite": {"texte": "trouvée"}}]}
os.makedirs(os.path.join(TMP, "sortie/anticiper"), exist_ok=True)
json.dump(SUITE_ESSAI, open(os.path.join(TMP, "sortie/anticiper/suite.json"), "w"))
D = Doublure()
r = PS.executer(False, D)
verifier([(d["titre"], d["voie"], d["episode"]) for d in r["demandes"]] == [("Hanna", "sonarr", "S02E01"), ("Nocturne", "bazarr", "S01E03")],
         "préparer : épisode suivant absent (Sonarr) et sous-titres de l'épisode suivant (Bazarr), rien d'autre")
verifier(not D.sonarr and not D.bazarr and not os.path.exists(os.path.join(TMP, "etat/preparer-suite.json")), "préparer --simuler : aucune demande, rien d'écrit")
verifier(r["propositions"] and "proposition seulement" in r["propositions"][0], "film de saga non demandé : proposition seulement")
r = PS.executer(True, D)
verifier(D.sonarr == [82] and D.bazarr == [93] and D.reserve == [6] and D.plafond_note == ["Hanna S02"], "préparer : recherche d'ÉPISODE seule, budget réservé, plafond noté")
r = PS.executer(True, D)
verifier(not r["demandes"] and D.sonarr == [82] and all("24 h" in x["raison"] for x in r["refus"]), "une demande par série et par 24 h")
journal = [json.loads(l) for l in open(os.path.join(TMP, "etat/preparer-suite.jsonl"))]
verifier(len(journal) == 2 and all(j["resultat"] == "demande" for j in journal), "chaque demande écrite au journal (refus « 24 h » non répétés)")
with silence:
    JD.L.clear()
    T2 = JD.calculer()
verifier(any(l["source"] == "preparer-suite" for l in T2.get("serie-600", {}).get("lignes", [])), "le journal des décisions dit pourquoi l'épisode a été demandé")
os.remove(os.path.join(TMP, "etat/preparer-suite.json"))
for nom, D2, attendu in (("budget", Doublure(budget=False), "req/h"), ("espace", Doublure(espace=False), "arrêt"), ("plafond", Doublure(plafond=False), "plafond commun")):
    r = PS.executer(True, D2)
    verifier(not D2.sonarr and any(attendu in x["raison"] for x in r["refus"]), "garde %s : pas de recherche, refus motivé" % nom)
    os.remove(os.path.join(TMP, "etat/preparer-suite.json"))
D3 = Doublure(sous_titres=True)
r = PS.executer(False, D3)
verifier(not [d for d in r["demandes"] if d["voie"] == "bazarr"], "sous-titres déjà là pour Bazarr : rien demandé")
ecrire("config/demandes/data/visionnage/etat.json", {"lecture": {"en_cours": True, "maj": int(MAINTENANT)}})
D4 = Doublure()
r = PS.executer(True, D4)
verifier(r["garde_lecture"] and not D4.sonarr and not D4.bazarr, "rien pendant une lecture")
ecrire("config/demandes/data/visionnage/etat.json", {"lecture": {"en_cours": False, "maj": int(MAINTENANT)}})
os.remove(os.path.join(R, "config/demandes/data/visionnage/etat.json"))
os.remove(os.path.join(R, "config/demandes/data/liens/etat.json"))
ecrire("config/demandes/data/liens/etat.json", {"titres": {}, "historique": []})

# ------------------------------------------------------------------------------------------------ rien de la fausse pile n'a changé (hors fichiers modifiés par l'essai lui-même)
ecrire("config/arte/reglages.json", {"auto": {"actif": False}, "menage": {"actif": False}})
os.remove(os.path.join(R, "scripts/tests/fautif-test.py"))
open(os.path.join(POOL, "tv/Nocturne/Season 01/Nocturne - S01E03 [WEBDL-1080p].fr.srt"), "w").write("1\n")
verifier(empreinte() == AVANT, "aucune donnée de la pile modifiée par les scripts")
verifier(not os.path.exists(os.path.join(PILE, "config/demandes/data/intelligence/ESSAI")), "aucune écriture dans la vraie pile")

shutil.rmtree(TMP, ignore_errors=True)
print("intelligence : %d vérifications, %d échec(s)" % (OK[0] + len(KO), len(KO)))
sys.exit(1 if KO else 0)
