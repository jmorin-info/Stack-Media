#!/usr/bin/env python3
"""Essai : amelioration/ameliorer-format-20270102 (choix de format de « Chercher une meilleure qualité », 02/01/2027).
Hors ligne : faux Radarr / Sonarr en mémoire, dossiers temporaires, aucune écriture dans la médiathèque, aucune prise, aucun réseau.
  1. ticket sans champ « format » et « original » : même décision que l'ancien comportement (mêmes messages) ;
  2. « 2160p » et « 1080p » restreignent la sélection à cette résolution (simulation) ;
  3. une résolution plus basse que celle possédée n'est prise que si le choix la demande ;
  4. format inconnu : refus, rien n'est cherché ;
  5. sans fichier, un choix de format ne lance rien ;
  6. serveur : ticket porte le champ « format » (absent = original) ; valeur inconnue refusée (400) ; aucun ticket écrit.
Usage : MEDIA_STACK_RACINE=<worktree> python3 -I scripts/tests/ameliorer-format-20270102-tests.py"""
import importlib.util, json, os, sqlite3, sys, tempfile, unittest.mock as mock

R = os.environ.get("MEDIA_STACK_RACINE") or os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
D = tempfile.mkdtemp(prefix="ameliorer-format-")
os.environ["QUALITE_DONNEES"] = D
# valeurs factices, jamais réelles : serveur.py refuse un démarrage sans elles
for _k, _v in (("DEMANDES_SECRET", "s" * 40), ("DEMANDES_API_TOKEN", "t" * 40), ("DEMANDES_WEBHOOK_PASSWORD", "w" * 20),
               ("MEDIA_WEB_USER", "essai"), ("MEDIA_WEB_PASSWORD", "essai-local")):
    os.environ.setdefault(_k, _v)
os.environ["DEMANDES_ETAT"] = os.path.join(D, "etat.db")
sys.path.insert(0, os.path.join(R, "scripts", "qualite"))
spec = importlib.util.spec_from_file_location("ameliorer_essai", os.path.join(R, "scripts", "qualite", "ameliorer.py"))
A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)
Q = A.Q
Q.DONNEES = D; Q.DB = D + "/etat.db"
A.TICKETS = D + "/tickets"; A.JOURNAL = D + "/ameliorer.log"; A.VERROU = D + "/ameliorer.lock"
A.pause_recherche = lambda: None
A.CM.film_protege = lambda i: False
Q.en_cache_alldebrid = lambda h: True
Q.budget_requetes = lambda n, fond=False: (True, None)
Q.ntfy = lambda *a, **k: None

OK, KO = 0, []
def verifier(nom, cond, detail=""):
    global OK
    if cond:
        OK += 1; print("  ok   ", nom)
    else:
        KO.append(nom); print("  ECHEC", nom, str(detail)[:300])


def rel(titre, q, res, taille=20e9, langs=("English",)):
    return {"title": titre, "indexer": "TorrentLeech (Prowlarr)", "size": taille, "protocol": "torrent",
            "infoHash": "%040x" % abs(hash(titre)), "quality": {"quality": {"name": q, "resolution": res}},
            "languages": [{"name": l} for l in langs], "seeders": 10, "customFormats": [], "rejections": [], "tmdbId": 100}

RELEASES = [
    rel("Film.2019.2160p.UHD.BluRay.REMUX.HDR.TrueHD.Atmos-X", "Remux-2160p", 2160, 60e9),
    rel("Film.2019.2160p.WEB-DL.HDR.DDP5.1-Y", "WEBDL-2160p", 2160, 12e9),
    rel("Film.2019.1080p.BluRay.REMUX.DTS-HD.MA.5.1-Z", "Remux-1080p", 1080, 30e9),
    rel("Film.2019.1080p.BluRay.x264-W", "Bluray-1080p", 1080, 10e9),
    rel("Film.2019.720p.BluRay.x264-V", "Bluray-720p", 720, 5e9),
]
FILM = {"id": 7, "tmdbId": 100, "title": "Film", "path": "/data/library/movies/Film (2019)", "hasFile": True,
        "originalLanguage": {"name": "English"}, "qualityProfileId": 4, "monitored": True}
ETAT_1080 = {"fichier_id": 55, "chemin": "/data/library/movies/Film (2019)/Film.mkv", "tier": 40.0, "audio": 1, "dv": "aucun", "hdr": "SDR",
             "res": 1080, "qualite": "Bluray-1080p", "langues": {"eng"}, "edition": "cinema", "allegee": False, "taille": 10e9}
ETAT_2160 = dict(ETAT_1080, res=2160, tier=80.0, audio=3, qualite="Remux-2160p", chemin="/data/library/movies/Film (2019)/Film2160.mkv")
ETAT_2160_SON = dict(ETAT_2160, audio=6)       # son servi (Atmos / DTS:X) : une descente en 1080p le perdrait
APPELS = []

def radarr_faux(etat_rels):
    def f(methode, chemin, corps=None, delai=120):
        if methode != "GET":
            APPELS.append((methode, chemin)); return {}
        if chemin.startswith("/movie/"): return dict(FILM)
        if chemin.startswith("/release"): return list(etat_rels)
        raise AssertionError("appel inattendu %s %s" % (methode, chemin))
    return f

def db_vide():
    c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE tentatives(film_id INTEGER, release TEXT, date TEXT, resultat TEXT)")
    return c

def passage(etat, ticket_extra, rels=RELEASES):
    """Exécute traiter_film en simulation avec un etat donné ; -> (etat_ticket, message)."""
    Q.etat_film = lambda db, film, sonder=True: dict(etat)
    t = {"genre": "movie", "id": 7, "etat": "demande", "faits": [], "debut": 0, "maj": 0}
    t.update(ticket_extra)
    return A.traiter_film(radarr_faux(rels), None, db_vide(), t, True), t

def apres(t):
    return t.get("apres_attendu")

print("1. sans champ « format » / « original » : comportement inchange")
(e_abs, m_abs), t_abs = passage(ETAT_1080, {})
(e_org, m_org), t_org = passage(ETAT_1080, {"format": "original"})
verifier("absent et original : même état", e_abs == e_org, (e_abs, e_org))
verifier("absent et original : même message", m_abs == m_org, (m_abs, m_org))
verifier("1080p possédé : la meilleure release (2160p remux) est choisie", "2160" in (apres(t_abs) or ""), apres(t_abs))

print("2. « 2160p » et « 1080p » restreignent la sélection")
(e4, m4), t4 = passage(ETAT_1080, {"format": "2160p"})
verifier("2160p : la release choisie est en 2160p", "2160" in (apres(t4) or "") and "1080" not in (apres(t4) or ""), (apres(t4), m4))
(e1, m1), t1 = passage(ETAT_1080, {"format": "1080p"})
verifier("1080p sur 1080p possédé : jamais 2160p", "2160" not in (apres(t1) or "") and "2160" not in m1, (apres(t1), m1))
verifier("1080p sur 1080p possédé : le remux 1080p strictement meilleur est choisi", apres(t1) and "1080" in apres(t1) and "Remux" in apres(t1), (apres(t1), m1))
(e_rien, m_rien), _ = passage(ETAT_1080, {"format": "2160p"}, rels=[RELEASES[2], RELEASES[3], RELEASES[4]])
verifier("2160p sans aucune release 2160p : rien n'est pris", e_rien == "aucune" and "2160p" in m_rien and "rien ne change" in m_rien, (e_rien, m_rien))

print("3. résolution plus basse que le possédé : seulement si le choix la demande")
(e_d, m_d), t_d = passage(ETAT_2160, {"format": "1080p"})
verifier("2160p possédé + 1080p demandé : une release 1080p est prise", "1080" in (apres(t_d) or "") and "2160" not in (apres(t_d) or ""), (apres(t_d), m_d))
(e_sans, m_sans), t_sans = passage(ETAT_2160, {})
(e_son, m_son), t_son = passage(ETAT_2160_SON, {"format": "1080p"})
verifier("2160p au son riche + 1080p demandé : le son servi n'est pas perdu (aucune 1080p prise)", "1080" not in (apres(t_son) or "") and e_son == "aucune", (apres(t_son), m_son))
verifier("2160p possédé + original : rien de plus bas n'est pris", "1080" not in (apres(t_sans) or "") and "1080" not in m_sans, (apres(t_sans), m_sans))
verifier("2160p possédé + original : « Déjà la meilleure version » (comportement inchangé)", "Déjà la meilleure" in m_sans, m_sans)

print("4. format inconnu : refusé, rien cherché")
appels_avant = len(APPELS)
(e_x, m_x), _ = passage(ETAT_1080, {"format": "720p"})
verifier("720p : refus", e_x == "refuse" and "inconnu" in m_x, (e_x, m_x))
verifier("720p : aucun appel d'écriture", len(APPELS) == appels_avant)

print("5. sans fichier : un choix de format ne lance rien")
Q.etat_film = lambda db, film, sonder=True: None
APPELS.clear()
t5 = {"genre": "movie", "id": 7, "etat": "demande", "faits": [], "debut": 0, "maj": 0, "format": "1080p"}
e5, m5 = A.traiter_film(radarr_faux(RELEASES), None, db_vide(), t5, False)
verifier("sans fichier + 1080p : rien n'est lancé (aucune écriture)", e5 == "aucune" and not APPELS, (e5, m5, APPELS))

print("6. serveur : champ « format » au ticket, valeur inconnue refusée")
spec2 = importlib.util.spec_from_file_location("serveur_essai", os.path.join(R, "config", "demandes", "app", "serveur.py"))
S = importlib.util.module_from_spec(spec2)
sys.path.insert(0, os.path.join(R, "config", "demandes", "app"))
spec2.loader.exec_module(S)
S.AMEL = D + "/ameliorations"
S.journaliser = lambda *a, **k: None
S.amel_lire = lambda: {}
TITRE = {"id": 7, "title": "Film", "path": "/data/library/movies/Film (2019)"}
S.titre_par_id = lambda genre, i: dict(TITRE)
S.trouver = lambda *a, **k: dict(TITRE)
S.libelle = lambda t: t.get("title", "?")

class Rep:
    def __init__(self): self.sortie = []
    def envoyer(self, code, corps): self.sortie.append((code, corps))
def action(corps):
    h = Rep()
    for cls in [getattr(S, n) for n in dir(S) if isinstance(getattr(S, n), type) and hasattr(getattr(S, n), "action_web")]:
        cls.action_web(h, corps)
        break
    return h.sortie[-1]

def lire_ticket(nom):
    return json.load(open(os.path.join(S.AMEL, nom)))

code, corps = action({"type": "movie", "action": "ameliorer", "id": 7, "format": "1080p"})
verifier("serveur : 1080p accepté (200)", code == 200 and corps.get("ok"), (code, corps))
t_srv = lire_ticket("movie-7.json")
verifier("serveur : le ticket porte format=1080p", t_srv.get("format") == "1080p", t_srv)
verifier("serveur : le ticket est lisible par la page (valider_ticket)", Q.valider_ticket(t_srv) == [], Q.valider_ticket(t_srv))
os.remove(os.path.join(S.AMEL, "movie-7.json"))

code, corps = action({"type": "movie", "action": "ameliorer", "id": 7})
t_srv = lire_ticket("movie-7.json")
verifier("serveur : sans champ (ancienne page) : format=original", code == 200 and t_srv.get("format") == "original", (code, t_srv))
os.remove(os.path.join(S.AMEL, "movie-7.json"))

code, corps = action({"type": "movie", "action": "ameliorer", "id": 7, "format": "720p"})
verifier("serveur : valeur inconnue refusée (400)", code == 400 and corps.get("ok") is False, (code, corps))
verifier("serveur : valeur inconnue : aucun ticket écrit", not os.path.exists(os.path.join(S.AMEL, "movie-7.json")))

print("8. séries : descente de résolution saison par saison (faux Sonarr)")
SERIE = {"id": 9, "title": "Serie", "path": "/data/library/tv/Serie", "seriesType": "standard", "originalLanguage": {"name": "English"}, "runtime": 45}
def fichier(fid, q, res, audio):
    return {"id": fid, "quality": {"quality": {"name": q, "resolution": res}}, "size": 3e9,
            "mediaInfo": {"resolution": "3840x2160" if res >= 2160 else "1920x1080", "audioStreams": [{"codec": a} for a in audio],
                          "audioLanguages": "English", "subtitles": "French", "videoDynamicRangeType": ""}}
def episodes(fichiers):
    return [{"seasonNumber": 1, "episodeNumber": i + 1, "episodeFileId": fid, "monitored": True, "airDateUtc": "2020-01-0%dT00:00:00Z" % (i + 1)}
            for i, fid in enumerate(fichiers)]
def pack(titre, q, res, n=1):
    return {"title": titre, "indexer": "TorrentLeech (Prowlarr)", "size": 12e9, "protocol": "torrent", "infoHash": "%040x" % abs(hash(titre)),
            "quality": {"quality": {"name": q, "resolution": res}}, "languages": [{"name": "English"}], "seeders": 10, "customFormats": [],
            "rejections": [], "fullSeason": True, "seasonNumber": n, "seriesId": 9}
def unitaire(titre, q, res):
    r = pack(titre, q, res); r["fullSeason"] = False; r["episodeNumbers"] = [1]; return r
def lancer_serie(fichiers, releases, fmt=None):
    def sonarr(methode, chemin, corps=None, delai=120):
        if chemin.startswith("/series/"): return dict(SERIE)
        if chemin.startswith("/episode?"): return episodes([f["id"] for f in fichiers])
        if chemin.startswith("/episodefile?"): return list(fichiers)
        if chemin.startswith("/release?"): return list(releases)
        if chemin.startswith("/queue"): return {"records": []}
        raise AssertionError("appel Sonarr inattendu %s %s" % (methode, chemin))
    t = {"genre": "tv", "id": 9, "saison": None, "etat": "demande", "faits": [], "debut": 0, "maj": 0}
    if fmt: t["format"] = fmt
    return A.traiter_serie(None, sonarr, None, db_vide(), t, True), t
A.quota_ok = lambda *a, **k: (True, 0)
A.IO.origine = lambda i, *a, **k: {}
A.CM.saison_protegee = lambda sid, n: False
Q.reserver_requetes = lambda *a, **k: None
Q.liberer_requetes = lambda *a, **k: None
Q.cout_recherche_sonarr = lambda s, nb, n: 1
FICH_2160_EAC3 = [fichier(101, "WEBDL-2160p", 2160, ["EAC3"]), fichier(102, "WEBDL-2160p", 2160, ["EAC3"]), fichier(103, "WEBDL-2160p", 2160, ["EAC3"])]
FICH_2160_ATMOS = [fichier(201, "Bluray-2160p", 2160, ["TrueHD"]), fichier(202, "Bluray-2160p", 2160, ["TrueHD"]), fichier(203, "Bluray-2160p", 2160, ["TrueHD"])]
PACK_1080_EAC3 = pack("Serie.S01.1080p.WEB-DL.EAC3-X", "WEBDL-1080p", 1080)
PACK_1080_AAC = pack("Serie.S01.1080p.BluRay.AAC-Y", "Bluray-1080p", 1080)
PACK_2160_EAC3 = pack("Serie.S01.2160p.WEB-DL.EAC3-Z", "WEBDL-2160p", 2160)

(e_s1, m_s1), t_s1 = lancer_serie(FICH_2160_EAC3, [PACK_1080_EAC3], "1080p")
pris1 = t_s1.get("faits_detail") or []
verifier("descente acceptée : pack 1080p complet pris sur une saison en 2160p", e_s1 == "simule" and len(pris1) == 1 and "1080p" in pris1[0]["apres"], (e_s1, m_s1, pris1))
(e_s2, m_s2), t_s2 = lancer_serie(FICH_2160_ATMOS, [PACK_1080_AAC], "1080p")
verifier("descente refusée pour le son : Atmos servi, pack 1080p AAC : saison inchangée et dit", not t_s2.get("faits_detail") and "perdrait le son" in m_s2, (e_s2, m_s2))
(e_s3, m_s3), t_s3 = lancer_serie(FICH_2160_EAC3, [unitaire("Serie.S01E01.1080p.WEB-DL.EAC3-U", "WEBDL-1080p", 1080), PACK_2160_EAC3], "1080p")
verifier("saison incomplète en 1080p (épisodes seuls, pas de pack) : saison inchangée et dit", not t_s3.get("faits_detail") and "aucune saison complète en 1080p" in m_s3, (e_s3, m_s3))
(e_s4, m_s4), t_s4 = lancer_serie(FICH_2160_EAC3, [PACK_1080_EAC3])
verifier("sans format : aucune descente (comportement d'origine)", not t_s4.get("faits_detail") and "1080" not in m_s4, (e_s4, m_s4))
(e_s5, m_s5), t_s5 = lancer_serie([fichier(301, "WEBDL-1080p", 1080, ["EAC3"]), fichier(302, "WEBDL-1080p", 1080, ["EAC3"]), fichier(303, "WEBDL-1080p", 1080, ["EAC3"])], [PACK_2160_EAC3], "2160p")
verifier("montée par format 2160p sur saison en 1080p : le pack 2160p est pris", e_s5 == "simule" and any("2160p" in p["apres"] for p in t_s5.get("faits_detail") or []), (e_s5, m_s5))

print("7. page : trois choix dans la confirmation, champ « format » envoyé ; page.html et sw.js intouchés")
APP = os.path.join(R, "config", "demandes", "app")
JS = open(os.path.join(APP, "options.js"), encoding="utf-8").read()
verifier("options.js : trois choix (original, 2160p, 1080p)", all(x in JS for x in ('["original",', '["2160p",', '["1080p",')))
verifier("options.js : le choix part avec la demande (format:f)", 'action({action:"ameliorer",type:o.type,id:+o.id,format:f}' in JS)
verifier("options.js : « original » coché par défaut", 'i===0?"checked":""' in JS)
verifier("page.html : aucun changement (?v= et sw.js inchangés)", "choisirFormat" not in open(os.path.join(APP, "page.html"), encoding="utf-8").read())

print()
print("%d vérification(s) ok, %d échec(s)" % (OK, len(KO)))
sys.exit(1 if KO else 0)
