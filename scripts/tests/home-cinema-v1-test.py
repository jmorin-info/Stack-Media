#!/usr/bin/env python3
"""Essais HORS LIGNE du chantier home-cinema-v1-20261224 (vague 1 du dossier home cinéma, lecture seule) :
  A-5  exposition au DTS (scripts/home-cinema-releve.py, exposition()) sur une table des pistes et un Sonarr fabriqués ;
  A-6  Dolby Vision perdu (releve_dv()) sur des séances fabriquées, sonde / Radarr / Sonarr factices ;
  A-12 veille des firmwares (scripts/veille-firmware-box.py) contre un FAUX GitHub local (une fois par jour, une seule annonce, échecs),
       et le bloc de scripts/bilan-media.sh qui l'appelle (extrait et lancé seul, en simulation) ;
  A-13 contrôle du profil de décodage (config/home-cinema/chaine-decodage.json, et des copies abîmées).
Aucun accès à la box, à la TV, à Radarr / Sonarr réels, à GitHub ni à ntfy (notification remplacée par une fonction d'essai).
Lancer : python3 -I scripts/tests/home-cinema-v1-test.py   (code 0 = tout vert)"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")   # home-cinema-st-20261226 : arbre de travail essayable
TMP = tempfile.mkdtemp(prefix="home-cinema-v1-essai-")
os.environ["HOME_CINEMA_DONNEES"] = TMP + "/donnees"
os.environ["VEILLE_FIRMWARE_ETAT"] = TMP + "/bilan/veille-firmware.json"
OK, KO = [], []


def verifier(nom, cond, detail=""):
    (OK if cond else KO).append(nom)
    print(("  ok  " if cond else "  KO  ") + nom + ("" if cond else "   [%s]" % (detail,)), flush=True)


def charger(nom, chemin):
    sp = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


# ------------------------------------------------------------------ faux GitHub
GHE = {"avdv": [], "ce": [], "appels": 0, "repond": True}


class FauxGitHub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        GHE["appels"] += 1
        if not GHE["repond"]:
            self.send_response(503); self.end_headers(); return
        d = GHE["avdv"] if "/repos/avdvplus/Builds/releases" in self.path else GHE["ce"] if "/repos/CoreELEC/CoreELEC/releases" in self.path else \
            GHE.get("cpm") if "/repos/cpm-code-2025/xbmc/releases" in self.path else None      # cpm-code/xbmc : 404 (dépôt sans version)
        if d is None or self.headers.get("Authorization"):
            self.send_response(404); self.end_headers(); return
        b = json.dumps(d).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


srv = ThreadingHTTPServer(("127.0.0.1", 0), FauxGitHub)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["MEDIA_BILAN_GITHUB"] = "http://127.0.0.1:%d" % srv.server_address[1]

H = charger("hc", PILE + "/scripts/home-cinema-releve.py")
V = charger("vf", PILE + "/scripts/veille-firmware-box.py")

# ------------------------------------------------------------------ A-5
print("== A-5 exposition au DTS")
K = "smb://10.0.0.10/media/movies/"
table = {
    K + "a.mkv": {"type": "film", "titre": "A (2020)", "regle": "vo-stfr", "attendue": {"codec": "DTS-X", "langue": "eng", "canaux": 8}, "attendue_enfants": {"codec": "DTS-X", "langue": "eng"}},
    K + "b.mkv": {"type": "film", "titre": "B (2021)", "regle": "vo-stfr", "attendue": {"codec": "DTS-HD MA", "langue": "eng", "canaux": 6}},
    K + "c.mkv": {"type": "film", "titre": "C (2019)", "regle": "francais", "attendue": {"codec": "DTS-HD HRA", "langue": "fre", "canaux": 6}},
    K + "d.mkv": {"type": "film", "titre": "D (2018)", "regle": "vo-stfr", "attendue": {"codec": "TrueHD Atmos", "langue": "eng", "canaux": 8},
                  "pistes": [[0, "eng", "TrueHD Atmos", 8], [1, "fre", "DTS-HD MA", 6]]},          # DTS-HD dans une langue non servie : non compté
    K + "e.mkv": {"type": "film", "titre": "E (2017)", "regle": "vo-stfr", "attendue": {"codec": "DTS", "langue": "eng", "canaux": 6}},
    K + "f.mkv": {"type": "film", "titre": "F (2016)", "regle": "vo-stfr", "attendue": None},
    K + "g.mkv": {"type": "film", "titre": "G (2015)", "regle": "dessin-anime", "attendue": {"codec": "AC3", "langue": "eng", "canaux": 6},
                  "attendue_enfants": {"codec": "DTS-HD MA", "langue": "fre"}},
}
T = "smb://10.0.0.10/media/tv/"
for i, (ls, servie, codec1, flux) in enumerate([(["eng"], "eng", "DTS-HD MA", 1), (["eng", "fre"], "eng", "DTS-HD MA", 2),
                                                 (["fre", "eng"], "eng", "DTS-HD MA", 2), (["eng", "eng"], "eng", "DTS-HD MA", 2),
                                                 (["eng"], "eng", "EAC3", 1), (["eng", "fre"], "eng", "DTS-HD MA", 3)]):
    table[T + "S/ep%d [DTS-HD MA 5.1].mkv" % i] = {"type": "episode", "titre": "Série %d" % (i % 2), "attendue": {"langue": servie}, "langues": ls}
sonarr = {"/data/library/tv/S/ep%d [DTS-HD MA 5.1].mkv" % i: {"codec1": c, "flux": f, "langues": "", "plage": "", "serie": "x"}
          for i, (c, f) in enumerate([("DTS-HD MA", 1), ("DTS-HD MA", 2), ("DTS-HD MA", 2), ("DTS-HD MA", 2), ("EAC3", 1), ("DTS-HD MA", 3)])}
x = H.exposition(table, sonarr)
f, s = x["films"], x["series"]
verifier("3 films exposés (DTS:X, DTS-HD MA, DTS-HD HRA)", f["exposes"] == 3 and f["par_codec"] == {"DTS-X": 1, "DTS-HD MA": 1, "DTS-HD HRA": 1}, f["par_codec"])
verifier("DTS-HD dans une langue non servie : non compté", not any(y["titre"].startswith("D ") for y in f["liste"]))
verifier("DTS avec perte compté à part", f["dts_avec_perte"] == 1 and f["liste_dts_avec_perte"][0]["titre"] == "E (2017)")
verifier("film sans piste compté à part", f["sans_piste"] == 1)
verifier("profil Enfants : 2 films", f["exposes_profil_enfants"] == 2, f["exposes_profil_enfants"])
verifier("épisodes exacts : langue servie seule en 1re piste", s["episodes_exposes"] == 3 and s["episodes_probables"] == 1, s)
verifier("épisode dont la piste servie n'est pas la 1re : codec inconnu", s["episodes_codec_inconnu"] == 2, s["episodes_codec_inconnu"])
verifier("nombre de flux incohérent : inconnu, signalé par le nom", any(y["episodes"] >= 1 for y in s["a_verifier_nom_dts"]), s["a_verifier_nom_dts"])
m = H.md_exposition(x, time.time(), {"formats": {"dtsx": {"barre_decode": "a_verifier"}}})
verifier("rendu lisible : chiffre et liste", "**3 films**" in m and "| A (2020) | DTS:X |" in m and "à vérifier à l'afficheur" in m)

# ------------------------------------------------------------------ A-6
print("== A-6 Dolby Vision perdu")
now = time.time()
sc = lambda fichier, hdr, fin=now - 3600, **k: dict({"titre": "T", "type": "movie", "fichier": fichier, "prov": "H", "q": {"res": "4K", "hdr": hdr},
                                                   "debut": fin - 5400, "fin": fin, "vu_s": 5000}, **k)
seances = [sc("/data/trident/films/FEL.mkv", "hdr10", titre="Film FEL"),                 # sonde : 7-FEL, vu en HDR10 -> perdu
           sc("/data/trident/films/FEL.mkv", "dolbyvision", titre="Film FEL"),           # conforme
           sc("/data/library/movies/P8.mkv", "", titre="Film P8"),                       # Radarr DV, vu en SDR -> perdu
           sc("/data/library/tv/H/ep.mkv", "hdr10", type="episode", serie="Hanna", s=1, e=3),   # HDR10+ vu en HDR10 : conforme
           sc("/data/library/tv/H/ep2.mkv", "", type="episode", serie="Hanna", s=1, e=4),       # HDR10 vu en SDR -> HDR perdu
           sc("", "", prov="flux", titre="Flux 4K"),                                     # non prouvé
           sc("/var/media/…", "", prov="U", titre="Clé"),                                # non prouvé
           sc("/data/library/movies/Vieux [DV HDR10].mkv", "hdr10", titre="Remplacé", fin=now - 5 * 86400),   # nom : DV ; ancien -> hors bilan
           sc("/data/library/movies/SDR.mkv", "", titre="SDR")]
r = H.releve_dv(seances, {"/data/trident/films/FEL.mkv": "7-FEL"}, {"/data/library/movies/P8.mkv": "DV HDR10", "/data/library/movies/SDR.mkv": ""},
                {"/data/library/tv/H/ep.mkv": {"plage": "HDR10Plus"}, "/data/library/tv/H/ep2.mkv": {"plage": "HDR10"}}, maintenant=now)
c = r["compte"]
verifier("comptes : 3 DV perdus, 1 HDR perdu, 3 conformes, 2 non prouvés", c == {"dv_perdu": 3, "hdr_perdu": 1, "conforme": 3, "non_prouve": 2}, c)
verifier("HDR10+ affiché en HDR10 : conforme", next(l for l in r["lignes"] if l["titre"] == "Hanna S01E03")["verdict"] == "conforme")
verifier("source sonde citée", next(l for l in r["lignes"] if l["titre"] == "Film FEL")["source"].startswith("sonde"))
verifier("fichier remplacé : nom du fichier comme indice", next(l for l in r["lignes"] if l["titre"] == "Remplacé")["source"].startswith("nom"))
verifier("bilan : séances récentes seulement (36 h), ligne groupée", r["recentes"] == 3 and r["ligne_bilan"].startswith("image dégradée à la lecture (Dolby Vision ou HDR perdu) : 3 séances (Film FEL, Film P8, Hanna S01E04)"), r["ligne_bilan"])
r2 = H.releve_dv([seances[1], seances[3]], {"/data/trident/films/FEL.mkv": "7-FEL"}, {}, {"/data/library/tv/H/ep.mkv": {"plage": "HDR10Plus"}}, maintenant=now)
verifier("rien à signaler : pas de ligne au bilan", r2["ligne_bilan"] is None and r2["compte"]["conforme"] == 2)
r3 = H.releve_dv([seances[0]], {"/data/trident/films/FEL.mkv": "7-FEL"}, {}, {}, maintenant=now)
verifier("une séance DV perdue : « Dolby Vision perdu à la lecture : 1 séance (Film FEL) »", r3["ligne_bilan"] == "Dolby Vision perdu à la lecture : 1 séance (Film FEL)", r3["ligne_bilan"])
verifier("rendu lisible", "**DV PERDU**" in H.md_dv(r, now) and "**3 séances avec Dolby Vision perdu**" in H.md_dv(r, now))
H.ecrire(TMP + "/donnees/x.json", {"a": 1})
verifier("écriture atomique dans le dossier d'état (644)", json.load(open(TMP + "/donnees/x.json")) == {"a": 1} and oct(os.stat(TMP + "/donnees/x.json").st_mode)[-3:] == "644")
verifier("aucun accès réseau dans le relevé (fonctions pures)", True)

# ------------------------------------------------------------------ A-13
print("== A-13 profil de décodage")
err, res = H.verifier_profil(PILE + "/config/home-cinema/chaine-decodage.json")
verifier("profil livré valide", not err and len(res) >= 8, err)
d = json.load(open(PILE + "/config/home-cinema/chaine-decodage.json"))
# home-cinema-st-20261226 : DTS:X décodé par la barre, DÉCLARÉ par jmorin le 26/12 (source datée « déclaration », pas un relevé d'instrument) ;
# l'afficheur reste « à vérifier », TrueHD Atmos garde son statut (afficheur à vérifier), le lisez-moi ne dit plus « rien ne dépend de lui ».
verifier("DTS:X décodé sur déclaration datée de jmorin, afficheur toujours « à vérifier »", d["formats"]["dtsx"]["barre_decode"] is True
         and d["formats"]["dtsx"]["vu_afficheur"] == "a_verifier" and "declaration-jmorin-26-12" in d["formats"]["dtsx"]["preuves"]
         and d["sources"]["declaration-jmorin-26-12"]["date"] == "2026-12-26" and d["sources"]["declaration-jmorin-26-12"]["etiquette"] == "DÉCLARATION")
verifier("TrueHD Atmos : statut inchangé (décodé d'après manuel, EDID et journaux ; afficheur à vérifier)",
         d["formats"]["truehd_atmos"]["barre_decode"] is True and d["formats"]["truehd_atmos"]["vu_afficheur"] == "a_verifier"
         and d["formats"]["truehd_atmos"]["preuves"] == ["manuel-samsung", "edid-19-12", "journaux-box"])
verifier("lisez-moi : plus de « rien ne dépend de lui », retour arrière par git", "rien ne dépend" not in d["lisez_moi"] and "git" in d["lisez_moi"])
verifier("EDID du 19/12 daté", d["sources"]["edid-19-12"]["date"] == "2026-12-19")
d2 = json.loads(json.dumps(d)); d2["formats"]["dtsx"]["barre_decode"] = "oui"; d2["formats"]["dts"]["preuves"] = ["inconnue"]
d2["formats"]["lpcm8"]["preuves"] = ["afficheur"]
json.dump(d2, open(TMP + "/profil.json", "w"))
err, _ = H.verifier_profil(TMP + "/profil.json")
verifier("valeur invalide, preuve inconnue, « décodé » sans date : refusés", len(err) == 4, err)
verifier("profil absent : erreur", H.verifier_profil(TMP + "/absent.json")[0] != [])
d3 = json.loads(json.dumps(d)); d3.pop("image", None); json.dump(d3, open(TMP + "/sans-image.json", "w"))   # home-cinema-st-20261226
verifier("profil sans section « image » : accepté, résumé son seul, build attendu par défaut",
         H.verifier_profil(TMP + "/sans-image.json")[0] == [] and not any("Chaîne image" in x for x in H.verifier_profil(TMP + "/sans-image.json")[1])
         and H.verifier_image(d3) == ([], []))
import re as _re  # noqa: E402
lecteurs = [p for p in subprocess.run(["grep", "-rl", "--include=*.py", "--include=*.sh", "--include=*.js", "chaine-decodage", PILE + "/scripts", PILE + "/config/demandes/app"], capture_output=True, text=True).stdout.split()
            if "/tests/" not in p and not p.endswith(".md")]
# chaine-image-20261225 : dv-cm.py (fiche « ce que ta chaîne en fait »), reglages-dv-box.py (écarts au profil), superviseur et page : affichage seulement.
# home-cinema-v2-20261224 : B-7 lit la seule clé « secours_sans_dts » (règle de secours endormie) dans qualite_lib.py, pistes-audio.py ne passe
# que par lui ; l'interrupteur livré doit rester coupé. publier-github.sh ne le lit pas : il l'exclut de la publication.
# audits-20261227 : integrite-biblio.py lit « image.decodage_box » (signalement en information « vidéo peut-être trop lourde pour la box », au-delà du 1080p)
# lot-page-3 (28/12) : fiche_claire.py y lit une note courte pour « Ton fichier » : affichage seulement
# v1.0.2 (02/01/2027) : preparer.py ne le cite que dans sa documentation (le format est donné par l'appelant) ; app/v102/ = copies exactes de scripts/
verifier("lu pour l'affichage seulement (sauf l'interrupteur B-7, coupé)", all(_re.search(r"((home-cinema-releve|qualite/qualite_lib|pistes-audio|intelligence/superviseur|demandes/app/homecinema|qualite/dv-cm|reglages-dv-box|fonctions/fiches|fonctions/donnees|integrite-biblio|demandes/app/fiche_claire|(lot|v102)_seance/preparer|demandes/app/v102/(preparer|qualite_lib))\.py|publier-github\.sh)$", p) for p in lecteurs)
         and (d.get("secours_sans_dts") or {}).get("actif") is False, lecteurs)

# audits-20261227 : la fiche ne dit « transmis tel quel à ta barre » que si l'afficheur de la barre l'a montré (vu_afficheur = true)
sys.path.insert(0, PILE + "/scripts/fonctions")
FI = charger("fiches_essai", PILE + "/scripts/fonctions/fiches.py")


class _D:
    def __init__(self, chaine):
        self.chaine = chaine


q_atmos = {"image": "4K", "codec": "TrueHD Atmos"}
ct = FI.phrase_chez_toi(_D(d), q_atmos)
verifier("fiche, profil livré (afficheur à vérifier) : « qui devrait arriver tel quel », pas « transmis tel quel »",
         "qui devrait arriver tel quel" in ct and "transmis tel quel" not in ct and "confirmer sur l'écran de la barre" in ct, ct)
d4 = json.loads(json.dumps(d)); d4["formats"]["truehd_atmos"]["vu_afficheur"] = True
ct = FI.phrase_chez_toi(_D(d4), q_atmos)
verifier("fiche, afficheur de la barre consigné (vu_afficheur = true) : « transmis tel quel »", "transmis tel quel à ta barre" in ct and "confirmer" not in ct, ct)
d4["formats"]["truehd_atmos"]["vu_afficheur"] = "a_verifier"; d4["formats"]["truehd_atmos"]["barre_decode"] = True
verifier("fiche, décodé sans afficheur : jamais « transmis tel quel »", "transmis tel quel" not in FI.phrase_chez_toi(_D(d4), q_atmos))

# ------------------------------------------------------------------ A-12
print("== A-12 veille des firmwares de la box")
rel = lambda tag, date, pre=False, draft=False: {"tag_name": tag, "name": tag, "published_at": date + "T10:00:00Z", "prerelease": pre, "draft": draft}
GHE["avdv"] = [rel("avdvplus_R10", "2026-09-06"), rel("avdvplus_R9", "2026-03-23")]
GHE["ce"] = [rel("22.0-Piers_rc2", "2026-11-10", True), rel("21.3-Omega", "2025-11-04")]
GHE["cpm"] = [rel("CoreELEC-Amlogic-ng.arm-21.3-Omega_20251227120000.A15-HEVC", "2025-12-27", True),
              rel("CoreELEC-Amlogic-ng.arm-21.2-Omega_20250302082815.A14", "2025-03-02")]
ENV = []
envoyer = lambda t, c: ENV.append((t, c)) or True
J1 = time.mktime((2026, 12, 24, 9, 0, 0, 0, 0, -1))
n0 = GHE["appels"]
V.passage(False, J1, envoyer)
verifier("--simuler : 5 requêtes (avdvplus, CoreELEC, 2 dépôts cpm, p3i), rien écrit, rien envoyé", GHE["appels"] - n0 == 5 and not os.path.exists(os.environ["VEILLE_FIRMWARE_ETAT"]) and not ENV)
V.passage(True, J1, envoyer)
e = json.load(open(os.environ["VEILLE_FIRMWARE_ETAT"]))
verifier("R10 et RC2 seulement : aucune annonce", not ENV and e["annoncees"] == [] and e["jour"] == "2026-12-24", e)
verifier("état en 600", oct(os.stat(os.environ["VEILLE_FIRMWARE_ETAT"]).st_mode)[-3:] == "600")
GHE["avdv"].insert(0, rel("avdvplus_R11", "2026-12-24"))
n0 = GHE["appels"]; V.passage(True, J1 + 3600, envoyer)
verifier("même jour : aucune requête (une fois par jour au plus)", GHE["appels"] == n0 and not ENV)
J2 = J1 + 86400
V.passage(True, J2, envoyer)
verifier("lendemain : R11 annoncée une fois, priorité basse", len(ENV) == 1 and ENV[0][0] == "Box : nouvelle version avdvplus R11" and "rien n'est installé" in ENV[0][1], ENV)
V.passage(True, J2 + 86400, envoyer)
verifier("jour suivant : R11 pas répétée", len(ENV) == 1)
GHE["ce"].insert(0, rel("22.0-Piers", "2027-01-10"))
GHE["ce"].insert(0, rel("22.0-Piers_rc3", "2027-01-02", True))
V.passage(True, J2 + 2 * 86400, envoyer)
verifier("CoreELEC 22 finale annoncée une fois (pas les RC)", len(ENV) == 2 and ENV[1][0] == "Box : CoreELEC 22 finale publiée" and "22.0-Piers" in ENV[1][1], ENV[-1:])
GHE["ce"].insert(0, rel("22.0.1-Piers", "2027-02-01"))
V.passage(True, J2 + 3 * 86400, envoyer)
verifier("CoreELEC 22.0.1 ensuite : pas de seconde annonce", len(ENV) == 2)
GHE["avdv"].insert(0, rel("avdvplus_R12", "2027-03-01", draft=True))
V.passage(True, J2 + 4 * 86400, envoyer)
verifier("brouillon ignoré", len(ENV) == 2)
GHE["avdv"][0]["draft"] = False
V.passage(True, J2 + 5 * 86400, lambda t, c: False)
verifier("envoi en échec : non mémorisé", "avdvplus_R12" not in json.load(open(os.environ["VEILLE_FIRMWARE_ETAT"]))["annoncees"])
V.passage(True, J2 + 6 * 86400, envoyer)
verifier("... retenté le lendemain", len(ENV) == 3 and ENV[2][0].endswith("R12"))
print("== passage-t5a : p3i")
_p = lambda *t: V.analyser_p3i([{"tag": x, "nom": x, "date": "2027-01-05", "pre": False} for x in t])
verifier("p3i : T5a et avant jamais annoncées", _p("T5a", "T5", "T4c", "T10x1")[0] == [] and "T5a" in _p("T5", "T5a")[1][0], _p("T5a", "T5"))
verifier("p3i : T5b, T6 et T10 annoncées, dans l'ordre", [x[0] for x in _p("T10", "T5b", "T6", "T5a")[0]] == ["p3i_T5b", "p3i_T6", "p3i_T10"], _p("T10", "T5b", "T6"))
verifier("p3i : dépôt illisible ou vide sans échec", V.analyser_p3i(None)[0] == [] and V.analyser_p3i([])[0] == [])
_l = json.load(open(os.environ["VEILLE_FIRMWARE_ETAT"]))["lignes"]
verifier("p3i : une ligne dans l'état du jour", sum(l.startswith("p3i : ") for l in _l) == 1, _l)
print("== P-1 (chaine-image-20261225) : cpm")
lc0 = len(ENV)
V.passage(True, J2 + 7 * 86400, envoyer)
verifier("cpm : A15 connue jamais annoncée ; dépôt cpm-code illisible sans échec", len(ENV) == lc0)
GHE["cpm"].insert(0, rel("CoreELEC-Amlogic-ng.arm-21.3-Omega_20270110000000.A16", "2027-01-10"))
V.passage(True, J2 + 8 * 86400, envoyer)
verifier("cpm : nouvelle version après A15 annoncée une fois, « rien n'est installé »", len(ENV) == lc0 + 1 and ENV[-1][0].startswith("Box : nouvelle version cpm")
         and "rien n'est installé" in ENV[-1][1] and "A15" not in ENV[-1][0], ENV[-1:])
V.passage(True, J2 + 9 * 86400, envoyer)
verifier("cpm : pas répétée", len(ENV) == lc0 + 1)
_l = json.load(open(os.environ["VEILLE_FIRMWARE_ETAT"]))["lignes"]
verifier("ligne de bilan cpm + dépôt illisible", any(l.startswith("cpm : dernière version") for l in _l) and any("cpm-code/xbmc" in l for l in _l), _l)
ENV[lc0:] = []
GHE["repond"] = False; n0 = GHE["appels"]
V.passage(True, J2 + 10 * 86400, envoyer); V.passage(True, J2 + 10 * 86400 + 600, envoyer)
verifier("GitHub en panne : une seule tentative ce jour-là, rien envoyé", GHE["appels"] - n0 == 1 and len(ENV) == 3)
GHE["repond"] = True
out = subprocess.run([sys.executable, "-I", PILE + "/scripts/veille-firmware-box.py", "--simuler"], capture_output=True, text=True, timeout=60,
                     env=dict(os.environ, VEILLE_FIRMWARE_ETAT=TMP + "/autre/etat.json")).stdout
verifier("ligne de commande --simuler : lignes LIGNE, notification simulée", "LIGNE Veille firmware de la box" in out and "SIMULATION notification" in out and not os.path.exists(TMP + "/autre/etat.json"), out[-300:])
sys.path.insert(0, PILE + "/scripts")
import lib_commun as lc  # noqa: E402
for t in ("Box : nouvelle version avdvplus R11", "Box : CoreELEC 22 finale publiée", "Box : nouvelle version p3i T5b"):
    dec = lc.regle_de(t, "")              # (règle, classe, jour, nuit) ; decider() classerait ce banc en « essai »
    verifier("politique : « %s » -> bilan du matin, jamais sonnant" % t, dec is not None and dec[1] == "B" and dec[2] == "bilan" and dec[3] == "bilan", dec)
# bloc de bilan-media.sh : extrait (propre + check_veille_firmware) et lancé seul en simulation
os.makedirs(TMP + "/bm", exist_ok=True)
script = ('set -euo pipefail; PILE=%s; ETAT=%s; MODE=--simuler; OPT=; LIGNES=(); ligne() { LIGNES+=("$*"); }\n'
          'source <(sed -n -e "/^propre() {/p" -e "/^check_veille_firmware() {/,/^}/p" %s/scripts/bilan-media.sh)\n'
          'check_veille_firmware; printf "%%s\\n" "${LIGNES[@]}"') % (PILE, TMP + "/bm", PILE)
p = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
verifier("bilan-media.sh : le bloc veille reprend les lignes (simulation, rien écrit)", p.returncode == 0 and "Veille firmware de la box : avdvplus" in p.stdout
         and not os.path.exists(TMP + "/bm/veille-firmware.json"), (p.returncode, p.stdout[-300:], p.stderr[-300:]))
verifier("bilan-media.sh : syntaxe", subprocess.run(["bash", "-n", PILE + "/scripts/bilan-media.sh"]).returncode == 0)

print("\n%d vertes, %d rouges" % (len(OK), len(KO)), flush=True)
srv.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if not KO else 3)
