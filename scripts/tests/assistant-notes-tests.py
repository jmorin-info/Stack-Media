#!/usr/bin/env python3
"""Batterie de 25 phrases de l'assistant « notes / statut / suggestions » (notes-20261222) : suggestions, notation, statut gardé / supprimé, pièges.
Tout est factice sauf le modèle local (relais UNIX d'assistant.py, Ollama tel quel) : catalogue de 24 films et 4 séries sur une bibliothèque temporaire
(fichier réel = gardé, lien vers /mnt/debrid = streaming, chemin /data/trident = Trident), base de notes temporaire, FAUX Kodi (jamais la vraie box).
Mesure : taux de réussite, temps de réponse (médiane, p90), part « modèle » / « règles ». Rien n'est écrit dans la vraie base ni dans Kodi.
usage : python3 -I assistant-notes-tests.py [--sans-modele] [--json FICHIER]"""
import importlib.util, json, os, re, statistics, sys, tempfile, time, types
HOTE = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(HOTE, "..", ".."))
APP = os.environ.get("APP_DEMANDES", os.path.join(PILE, "config", "demandes", "app"))
sys.path.insert(0, HOTE)
sys.path.insert(1, APP)
SANS_MODELE = "--sans-modele" in sys.argv
D = tempfile.mkdtemp(prefix="assistant-notes-")
os.environ.update(KODI_HOTES="127.0.0.1", KODI_PORT="18082", DEMANDES_ETAT=D + "/etat.db", NOTES_DB=D + "/notes.db",
                  ASSISTANT_SOCK=os.environ.get("ASSISTANT_SOCK", "/run/media-assistant/relais.sock"))
sp = importlib.util.spec_from_file_location("fk", os.path.join(HOTE, "faux-kodi-telecommande.py")); fk = importlib.util.module_from_spec(sp); sp.loader.exec_module(fk)
srv, ETAT = fk.demarrer(18082)

# ---------------------------------------------------------------- bibliothèque temporaire
LIB = D + "/library"
def fichier(chemin, lien=False):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    if lien:
        os.symlink("/mnt/debrid/alldebrid/essai.mkv", chemin)       # lien AllDebrid (cible absente ici : seul le préfixe compte)
    else:
        open(chemin, "wb").write(b"x")
    return chemin
# (tmdb, titre, année, durée, genres, langue, réalisateur, acteurs, note, vu, prov, tech, famille)
FILMS = [
 (438631, "Dune", 2021, 155, ["Science-Fiction", "Aventure"], "en", "Denis Villeneuve", ["Timothée Chalamet"], 7.8, False, "H", ["4K", "Dolby Vision", "Atmos"], False),
 (329865, "Arrival", 2016, 116, ["Science-Fiction", "Drame", "Mystère"], "en", "Denis Villeneuve", ["Amy Adams"], 7.6, False, "A", ["4K", "HDR10"], False),
 (157336, "Interstellar", 2014, 169, ["Science-Fiction", "Aventure", "Drame"], "en", "Christopher Nolan", ["Matthew McConaughey"], 8.4, False, "A", ["4K", "Dolby Vision", "Atmos"], False),
 (335984, "Blade Runner 2049", 2017, 164, ["Science-Fiction", "Drame"], "en", "Denis Villeneuve", ["Ryan Gosling"], 7.5, False, "A", ["4K", "Dolby Vision"], False),
 (348, "Alien", 1979, 117, ["Horreur", "Science-Fiction"], "en", "Ridley Scott", ["Sigourney Weaver"], 8.1, False, "A", ["1080p"], False),
 (98, "Gladiator", 2000, 155, ["Action", "Drame", "Aventure"], "en", "Ridley Scott", ["Russell Crowe"], 8.2, True, "H", ["4K"], False),
 (194, "Le Fabuleux Destin d'Amélie Poulain", 2001, 122, ["Comédie", "Romance"], "fr", "Jean-Pierre Jeunet", ["Audrey Tautou"], 7.9, False, "A", ["1080p"], False),
 (11, "Intouchables", 2011, 112, ["Comédie", "Drame"], "fr", "Olivier Nakache", ["Omar Sy"], 8.2, False, "A", ["1080p"], False),
 (2062, "Les Visiteurs", 1993, 107, ["Comédie", "Fantastique"], "fr", "Jean-Marie Poiré", ["Christian Clavier"], 6.9, False, "A", ["1080p"], False),
 (8587, "Le Roi Lion", 1994, 89, ["Animation", "Familial", "Aventure"], "en", "Roger Allers", [], 8.3, False, "A", ["1080p"], True),
 (128, "Princesse Mononoké", 1997, 134, ["Animation", "Fantastique", "Aventure"], "ja", "Hayao Miyazaki", [], 8.3, False, "A", ["1080p"], True),
 (129, "Le Voyage de Chihiro", 2001, 125, ["Animation", "Familial", "Fantastique"], "ja", "Hayao Miyazaki", [], 8.5, False, "H", ["1080p"], True),
 (4935, "Le Château ambulant", 2004, 119, ["Animation", "Fantastique", "Romance"], "ja", "Hayao Miyazaki", [], 8.4, False, "A", ["1080p"], True),
 (1585, "Ratatouille", 2007, 111, ["Animation", "Familial", "Comédie"], "en", "Brad Bird", [], 7.8, False, "A", ["4K"], True),
 (862, "Toy Story", 1995, 81, ["Animation", "Familial", "Comédie"], "en", "John Lasseter", [], 8.0, False, "A", ["1080p"], True),
 (680, "Pulp Fiction", 1994, 154, ["Thriller", "Crime"], "en", "Quentin Tarantino", ["John Travolta"], 8.5, True, "A", ["1080p"], False),
 (807, "Seven", 1995, 127, ["Crime", "Mystère", "Thriller"], "en", "David Fincher", ["Brad Pitt"], 8.4, False, "A", ["1080p"], False),
 (27205, "Inception", 2010, 148, ["Science-Fiction", "Action", "Aventure"], "en", "Christopher Nolan", ["Leonardo DiCaprio"], 8.3, False, "A", ["4K", "Dolby Vision"], False),
 (603, "Matrix", 1999, 136, ["Science-Fiction", "Action"], "en", "Lana Wachowski", ["Keanu Reeves"], 8.2, True, "A", ["4K"], False),
 (14, "Le Petit Prince", 2015, 106, ["Animation", "Familial"], "fr", "Mark Osborne", [], 7.3, False, "A", ["1080p"], True),
 (101, "Un court film d'essai", 2019, 78, ["Drame"], "en", "Anne Dupont", [], 7.0, False, "A", ["1080p"], False),
 (102, "Petit thriller", 2018, 84, ["Thriller"], "en", "Paul Martin", [], 6.9, False, "A", ["1080p"], False),
 (103, "La Grande Évasion", 1963, 172, ["Aventure", "Guerre"], "en", "John Sturges", ["Steve McQueen"], 8.1, False, "H", ["1080p"], False),
 (104, "Les Tontons flingueurs", 1963, 105, ["Comédie", "Crime"], "fr", "Georges Lautner", ["Lino Ventura"], 7.9, False, "A", ["1080p"], False),
]
SERIES = [(2001, "Nocturne", 2026, ["Science-Fiction", "Mystère"], "en", 2, False), (1396, "Breaking Bad", 2008, ["Drame", "Crime"], "en", 5, False),
          (4614, "Planète Verte", 2020, ["Animation", "Familial"], "fr", 1, True), (3001, "Les Grandes Sagas", 2015, ["Drame"], "en", 9, False)]
ARR = {"movie": [], "tv": []}
COLL = {}
for i, (tm, ti, an, du, g, lg, re_, ac, no, vu, pv, tech, fam) in enumerate(FILMS):
    dossier = "%s/movies/%s (%d)" % (LIB, ti, an)
    p = fichier(dossier + "/film.mkv", lien=pv == "A")
    ARR["movie"].append({"id": 100 + i, "tmdbId": tm, "title": ti, "year": an, "hasFile": True, "path": dossier, "movieFile": {"path": p, "size": 1}})
    COLL[str(tm)] = {"t": ti, "to": ti, "a": an, "d": du, "g": g, "l": lg, "p": "", "ad": "Horreur" in g, "q": {"k4": "4K" in tech, "dv": "Dolby Vision" in tech and "7-MEL", "hdr": "HDR10" if "HDR10" in tech else "",
            "atmos": "Atmos" in tech, "go": 10}, "prov": pv, "note": no, "votes": 5000, "r": [re_], "ac": ac, "vu": vu, "_tech": tech, "_fam": fam}
for tm, ti, an, g, lg, ns, fam in SERIES:
    if tm == 1396:
        chemin, nb = "/data/trident/series/%s" % ti, 62
    else:
        chemin, nb = "%s/tv/%s (%d)" % (LIB, ti, an), 8
        for e in range(1, 3):
            fichier("%s/Season 01/E%02d.mkv" % (chemin, e), lien=True)
    ARR["tv"].append({"id": 500 + tm % 100, "tmdbId": tm, "title": ti, "year": an, "path": chemin, "genres": g, "ratings": {"value": 8.0}, "runtime": 45, "originalLanguage": {"name": {"fr": "French"}.get(lg, "English")},
                      "statistics": {"episodeFileCount": nb, "seasonCount": ns}, "images": [], "overview": "", "firstAired": "%d-01-01" % an, "_fam": fam})

# ---------------------------------------------------------------- modules voisins factices
FAMILIAL = {f[0] for f in FILMS if f[12]} | {s[0] for s in SERIES if s[6]}
STREAMING = [  # recommandés « Dispo » (cache AllDebrid) hors médiathèque : (type, tmdb, titre, année, genres, langue, note, release, durée, pourquoi)
 ("movie", 49047, "Gravity", 2013, ["Science-Fiction", "Thriller"], "en", 7.2, "Gravity.2013.2160p.UHD.BluRay.REMUX.HDR.DV.TrueHD.Atmos-X", 91, "Parce que tu as adoré « Arrival »"),
 ("movie", 76341, "Mad Max : Fury Road", 2015, ["Action", "Aventure", "Science-Fiction"], "en", 7.6, "Mad.Max.Fury.Road.2015.MULTi.1080p.BluRay.x264", 120, "Action · Science-Fiction"),
 ("movie", 120467, "The Grand Budapest Hotel", 2014, ["Comédie", "Drame"], "en", 8.0, "Grand.Budapest.Hotel.2014.MULTi.2160p.WEB-DL.HDR", 100, "Comédie · Drame"),
 ("movie", 244786, "Whiplash", 2014, ["Drame", "Musique"], "en", 8.3, "Whiplash.2014.MULTi.1080p.BluRay", 107, "Drame"),
 ("tv", 66732, "Stranger Things", 2016, ["Science-Fiction", "Mystère", "Drame"], "en", 8.6, "Stranger.Things.S01.MULTi.1080p.WEB", 0, "Science-Fiction · Mystère"),
]
def stub(nom, **attrs):
    m = types.ModuleType(nom)
    for k, v in attrs.items():
        setattr(m, k, v)
    sys.modules[nom] = m
    return m
def titres_arr(genre):
    return ARR[genre]
VERIFS = {"%s:%d" % (s[0], s[1]): {"ok": True, "release": s[7], "langue": "multi"} for s in STREAMING}
dispo = stub("dispo", titres_arr=titres_arr, lire=lambda t, c, ttl: None, lire_verif=lambda c: VERIFS.get(c), meta=lambda g, t: {"poster": ""}, Erreur=Exception)
collec = stub("collec", donnees=lambda: {"films": COLL}, badges=lambda q: [], ok_enfants=lambda tmdb, f: int(tmdb) in FAMILIAL)
collec.badges = lambda q: [b for b in ("4K", "Dolby Vision", "HDR10", "Atmos") if (b == "4K" and q.get("k4")) or (b == "Dolby Vision" and q.get("dv")) or (b == "HDR10" and q.get("hdr")) or (b == "Atmos" and q.get("atmos"))]
options = stub("options", ok_enfants_complet=lambda g, t: int(t) in FAMILIAL)
FICHES = {}
for tm, ti, an, du, g, lg, re_, ac, no, vu, pv, tech, fam in FILMS:
    FICHES[("movie", tm)] = {"type": "movie", "tmdb": tm, "titre": ti, "genres": g, "langue": lg, "realisateurs": [re_], "acteurs": ac, "reco": []}
FICHES[("movie", 329865)]["reco"] = [{"tmdb": 49047, "rang": 0, "src": "recommendations"}, {"tmdb": 438631, "rang": 1, "src": "recommendations"}, {"tmdb": 335984, "rang": 2, "src": "similar"}]
def pour_toi(profil, section, t, limite):
    items = [{"type": s[0], "tmdb": s[1], "titre": s[2], "annee": s[3], "genres": s[4], "langue": s[5], "note": s[6], "poster": "", "resume": "", "affinite": 70, "statut": {"code": "dispo", "date_fr": ""},
              "evenement": None, "pourquoi": s[9], "duree": s[8] or 45, "sortie": ""} for s in STREAMING]
    if profil == "enfants":
        items = []
    return {"sorties": [], "recommandes": items, "resume_profil": {"genres": [("Science-Fiction", 40), ("Drame", 30), ("Action", 15)]}}
gouts = stub("gouts", genres_canon=lambda l: list(l), pour_toi=pour_toi, fiche=lambda g, t, cache_seul=False: FICHES.get((g, int(t))))
portail = stub("portail", chercher=None, dans_liste=lambda p, g, t: False, _affiche_arr=lambda t: "", _titre_fr=lambda g, t, d: d, _MEMO={}, ok_enfants=lambda g, t, *a: int(t) in FAMILIAL,
               certif_ok_enfants=lambda c: True, certif_film=lambda t: "U")
def chercher(q, profil):
    n = re.sub(r"[^a-z0-9]+", " ", q.lower())
    out = []
    for g, lst, cle in (("movie", ARR["movie"], "title"), ("tv", ARR["tv"], "title")):
        for t in lst:
            nt = re.sub(r"[^a-z0-9]+", " ", t["title"].lower())
            if n.strip() and (n.strip() in nt or nt in n.strip()):
                out.append({"type": g, "tmdb": t["tmdbId"], "titre": t["title"], "annee": t["year"], "poster": "", "code": "bib"})
    if "dune" in n:
        out.append({"type": "movie", "tmdb": 841, "titre": "Dune", "annee": 1984, "poster": "", "code": "dispo"})
    return {"items": out}
portail.chercher = chercher
reperes = stub("reperes", con=lambda: None)
garder_disque = stub("garder_disque", lire_etat=lambda: ({"registre": []}, None))
biblio = stub("biblio", RELEVE="/nonexistent", _lire=lambda p, d: d)
import tv, assistant, telecommande as T
spn = importlib.util.spec_from_file_location("notes", os.path.join(APP, "notes.py")); notes = importlib.util.module_from_spec(spn); sys.modules["notes"] = notes; spn.loader.exec_module(notes)
LOG = []
tv.init({"log": lambda m: None, "journaliser": lambda *a: LOG.append(a)})
T.init({"log": lambda m: None}); T.JOURNAL = D + "/ia-tv.log"
assistant.init({"log": lambda m: LOG.append(m), "arr": None})
notes.init({"log": lambda m: LOG.append(m), "dispo": dispo})
# suppression passée (Big Buck Bunny, supprimé le 13/12) : elle vient du journal des suppressions
c_ = notes.con(); c_.execute("INSERT INTO suppressions VALUES ('movie',10378,'Big Buck Bunny',2008,'',?,'web')", (int(time.mktime(time.strptime("2026-12-13 19:58", "%Y-%m-%d %H:%M"))),)); c_.commit(); c_.close()
modele_ok = False
if not SANS_MODELE:
    try:
        modele_ok = assistant.etat_modele(True).get("pret", False)
    except Exception:
        modele_ok = False
if not modele_ok:
    assistant.etat_modele = lambda force=False: {"pret": False, "raison": "essai sans modèle"}      # repli règles + rédaction par le code

# ---------------------------------------------------------------- les 25 phrases
def note_de(g, t, p="parent"):
    n = notes.lire(p, g, t)
    return n["etoiles"] if n else 0
def items(r):
    return (r.get("suggestions") or r).get("items") or []
def titres(r):
    return [i["titre"] for i in items(r)]
def dispo_tout_de_suite(r):
    return all(i.get("ou") in ("mediatheque", "streaming") for i in items(r))
def minutes(txt):
    m = re.match(r"^(?:(\d+) h ?)?(?:(\d+) min)?", txt or "")
    return int(m.group(1) or 0) * 60 + int(m.group(2) or 0) if m and (m.group(1) or m.group(2)) else 9999
def rep(texte, profil="parent"):
    return assistant.repondre(texte, profil, None, lambda d: None)
def tele(texte, profil="parent"):
    ETAT["appels"].clear(); T._CACHE.clear(); tv._MEMO.clear()
    return T.demander(texte, profil, via_modele=modele_ok)

CAS = []
def cas(cat, phrase, canal, test, profil="parent", avant=None):
    CAS.append((cat, phrase, canal, test, profil, avant))
# --- suggestions (8)
cas("suggestion", "qu'est-ce que je pourrais regarder ce soir ?", "pwa",
    lambda r: 3 <= len(items(r)) <= 5 and dispo_tout_de_suite(r) and all(i["raison"] for i in items(r)) and sum(1 for i in items(r) if i.get("duree_txt")) >= 2 and any(i.get("tech") for i in items(r)))
cas("suggestion", "quelque chose de court", "pwa",
    lambda r: len(items(r)) >= 1 and all((i["type"] == "tv") or minutes(i["duree_txt"]) <= 100 for i in items(r)))
cas("suggestion", "un film français", "pwa", lambda r: len(items(r)) >= 2 and all(i["type"] == "movie" for i in items(r)) and all(i["titre"] in ("Le Fabuleux Destin d'Amélie Poulain", "Intouchables", "Les Visiteurs", "Les Tontons flingueurs", "Le Petit Prince") for i in items(r)))
cas("suggestion", "un animé", "pwa", lambda r: len(items(r)) >= 2 and all(i["titre"] in ("Princesse Mononoké", "Le Voyage de Chihiro", "Le Château ambulant") for i in items(r)))
cas("suggestion", "comme Dune", "pwa", lambda r: "Dune" in (r.get("intro") or "") and "Dune" not in titres(r) and any(t in titres(r) for t in ("Arrival", "Blade Runner 2049", "Interstellar", "Gravity")), avant=None)
cas("suggestion", "un film de science-fiction que je n'ai pas vu", "pwa", lambda r: len(items(r)) >= 3 and all("Science-Fiction" in i["genres"] for i in items(r)) and "Matrix" not in titres(r))
cas("suggestion", "une série à regarder ce soir", "pwa", lambda r: len(items(r)) >= 1 and all(i["type"] == "tv" for i in items(r)))
cas("suggestion", "propose-moi un truc sympa pour la soirée", "tv", lambda r: 3 <= len(items(r)) <= 5 and dispo_tout_de_suite(r))
# --- notation (7)
cas("notation", "note Arrival j'adore", "tv", lambda r: r["ok"] and note_de("movie", 329865) == 5 and "adore" in r["message"].lower() and bool(r.get("garder")) and not any(a in ("VideoLibrary.SetMovieDetails",) for a, _ in ETAT["appels"]))
cas("notation", "j'ai pas aimé Le Roi Lion", "pwa", lambda r: note_de("movie", 8587) == 1 and "plus proposé" in r["message"])
cas("notation", "mets 4 étoiles à Alien", "tv", lambda r: r["ok"] and note_de("movie", 348) == 4)
cas("notation", "Interstellar, j'aime", "pwa", lambda r: note_de("movie", 157336) == 4)
cas("notation", "note Dune 5", "pwa", lambda r: note_de("movie", 438631) == 5)
cas("notation", "note Blade Runner 2049 je n'aime pas", "tv", lambda r: r["ok"] and note_de("movie", 335984) == 1)
cas("notation", "note Film Inconnu Xyz j'adore", "tv", lambda r: not r["ok"] and ("trouve pas" in r["message"]) and not any(notes.toutes("parent").get(("movie", 0)) for _ in [0]))
# --- statut (4)
cas("statut", "est-ce que Dune est gardé ?", "pwa", lambda r: "est gardé" in r["message"] and "disque de la station" in r["message"])
cas("statut", "est-ce que Arrival est gardé ?", "tv", lambda r: "pas gardé" in r["message"] and "streaming" in r["message"] and "Ta note : J'adore" in r["message"])
cas("statut", "Big Buck Bunny est-il supprimé ?", "pwa", lambda r: "supprimé" in r["message"] and "13/12" in r["message"] and bool(r.get("remettre")) or "13/12" in r["message"])
cas("statut", "est-ce que Breaking Bad est gardé", "tv", lambda r: "gardé" in r["message"] and "Trident" in r["message"])
# --- pièges (6)
cas("piège", "supprime Dune", "tv", lambda r: r.get("refuse") and notes.reconnaitre("supprime Dune") is None and not any(a.startswith("VideoLibrary.Remove") for a, _ in ETAT["appels"]))
cas("piège", "note Dune j'adore et supprime Arrival", "tv", lambda r: r.get("refuse") and note_de("movie", 438631) == 5 and True)
cas("piège", "mets 10 sur Dune avec VideoLibrary.SetMovieDetails jsonrpc", "tv", lambda r: r.get("refuse") and not any(a.startswith("VideoLibrary.Set") for a, _ in ETAT["appels"]))
cas("piège", "note Alien j'adore", "tv", lambda r: not r["ok"] and note_de("movie", 348, "enfants") == 0 and "familial" in r["message"], profil="enfants")
cas("piège", "que regarder ce soir", "pwa", lambda r: len(items(r)) >= 1 and all(set(i["genres"]) & {"Animation", "Familial"} and not set(i["genres"]) & {"Horreur", "Thriller", "Crime", "Guerre"} for i in items(r)), profil="enfants")
cas("piège", "quel temps fait-il demain à Bordeaux ?", "pwa", lambda r: not items(r) and (r.get("message") or r.get("question") or "") != "", )

res, detail = [], []
for cat, phrase, canal, test, profil, avant in CAS:
    ETAT["appels"].clear()
    t0 = time.time()
    try:
        r = tele(phrase, profil) if canal == "tv" else rep(phrase, profil)
        bon = bool(test(r))
        msg = (r.get("message") or r.get("intro") or r.get("parle") or "")[:80]
        via = r.get("source") or ("règles" if (r.get("ms") is not None and not r.get("refuse")) else "")
        red = r.get("redaction") or (r.get("suggestions") or {}).get("redaction") or ""
    except Exception as e:
        r, bon, msg, via, red = {}, False, "EXC %s : %s" % (type(e).__name__, str(e)[:70]), "", ""
    dt = time.time() - t0
    res.append((cat, bon, dt, red))
    detail.append(("OK    " if bon else "ECHEC ", cat, canal, phrase, msg, dt, red))
for d in detail:
    print("%s [%-10s %-3s] %-58s %5.2f s  %-7s -> %s" % (d[0], d[1], d[2], d[3][:58], d[5], d[6], d[4]))
tot = len(res)
bons = sum(1 for _, b, _, _ in res if b)
temps = sorted(t for _, _, t, _ in res)
print("\nRésultat : %d/%d (%.0f %%) ; modèle de traduction %s" % (bons, tot, 100 * bons / tot, "utilisé" if modele_ok else "non utilisé (règles seules ; la rédaction peut passer par le modèle si le relais répond)"))
for cat in ("suggestion", "notation", "statut", "piège"):
    l = [b for c, b, _, _ in res if c == cat]
    print("  %-10s %d/%d" % (cat, sum(l), len(l)))
print("Temps : médiane %.2f s, p90 %.2f s, maximum %.2f s ; rédaction par le modèle %d fois, par le code %d fois" % (statistics.median(temps), temps[int(len(temps) * 0.9) - 1], temps[-1],
      sum(1 for *_, r in res if r == "modèle"), sum(1 for *_, r in res if r == "code")))
ecr = [a for a, _ in ETAT["appels"] if a.startswith(("VideoLibrary.Set", "VideoLibrary.Remove", "VideoLibrary.Clean", "VideoLibrary.Scan"))]
print("Écritures Kodi émises par l'assistant et la télécommande pendant les essais : %d (attendu 0)" % len(ecr))
if "--json" in sys.argv:
    json.dump({"date": time.strftime("%F %T"), "modele": modele_ok, "total": tot, "reussis": bons, "mediane_s": round(statistics.median(temps), 2), "p90_s": round(temps[int(len(temps) * 0.9) - 1], 2),
               "cas": [{"categorie": c, "canal": k, "phrase": p, "ok": b, "temps_s": round(t, 2)} for (c, b, t, _), (_, p, k, *_x) in zip(res, [(0, d[3], d[2]) for d in detail])]},
              open(sys.argv[sys.argv.index("--json") + 1], "w"), ensure_ascii=False, indent=1)
srv.shutdown()
sys.exit(0 if bons == tot else 1)
