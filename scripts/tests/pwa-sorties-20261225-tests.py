#!/usr/bin/env python3
"""pwa-suite-20261224 (lot 2, 25/12) : onglet « Sorties » (demande expresse de jmorin), d'après plan/maquettes-interface-20261225/calendrier.html.
sorties_cal.py (GET /w/sorties, GET /w/sorties/agenda.ics, lecture seule de /data/fonctions/calendrier.json) et sorties.js.
Essai HORS LIGNE : données temporaires (dont des données abîmées), faux gestionnaire ; aucune requête, aucune écriture hors du dossier temporaire.
Usage : python3 -I pwa-sorties-20261225-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, sys, tempfile

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


D = tempfile.mkdtemp(prefix="pwa-sorties-")
os.environ["FONCTIONS_DOSSIER"] = D
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
import sorties_cal as S


class H:
    def __init__(self, chemin, enf=False):
        self.path, self.command, self.enf, self.rep = chemin, "GET", enf, None
        self.headers = {}

    def exiger_web(self):
        return True

    def profil_impose(self):
        return "enfants" if self.enf else None

    def envoyer(self, code, corps, type_="application/json", *a):
        self.rep = (code, corps, type_)


CAL = {"genere": "25/12/2026", "maj": 1798200000, "legende_prenable": "Légende.",
       "titres": {"film-1": {"genre": "movie", "tmdb": 1, "titre": "Un film", "annee": 2026, "affiche": "https://image.tmdb.org/t/p/w342/a.jpg", "enfants": True,
                             "etat": {"code": "version_provisoire", "libelle": "Version provisoire"}, "dates": [{"libelle": "En salle en France", "date": "2026-12-30", "sens": "Salle."}, "texte"],
                             "raisons": {"parent": "Dans ta liste", "camille": "Pour Camille"}, "actions": {"demander": True, "prevenir_video": True, "prevenir_deja": ["parent"], "ma_liste": {"parent": True}}},
                  "serie-2": {"genre": "tv", "tmdb": 2, "titre": "Une série", "enfants": False, "etat": "texte", "dates": "texte", "affiche": "http://pas-sur.example/a.jpg",
                              "actions": {"demander": "oui"}},
                  "film-3": {"titre": None}, "film-4": "texte",
                  "film-5": {"genre": "movie", "tmdb": 5, "titre": "Inconnu", "etat": {"code": "inconnu", "libelle": "Date inconnue"}}},
       "evenements": [{"id": 1, "cle": "film-1", "date": "2026-12-30", "libelle": "En salle"}, {"id": 2, "cle": "serie-2", "date": "2026-12-31", "libelle": None},
                      {"id": 3, "cle": "film-3", "date": "2026-12-31"}, {"id": 4, "cle": "film-1", "date": "31/12/2026"}, "texte", {"id": 5, "cle": "film-5", "date": "2026-11-30"}],
       "vues": {"tout": {"sections": [{"id": "passe", "libelle": "Ces 30 derniers jours", "jours": [{"date": "2026-11-30", "libelle": "Lundi", "evenements": [5]}]},
                                      {"id": "cette_semaine", "libelle": "Cette semaine", "jours": [{"date": "2026-12-30", "evenements": [1, 2, 3, 4, 99]}, "texte"]}, None]},
                "pour_toi_parent": {"sections": "texte"}, "tout_enfants": {"sections": [{"id": "cette_semaine", "libelle": None, "jours": [{"evenements": [1, 2]}]}]},
                "pour_toi_enfants": None}}
r = S.pour_profil(CAL, "parent", False)
verifier("données abîmées : réponse lisible (titres sans titre, d'un autre type, événements à date fausse : sautés)",
         r["ok"] and sorted(r["titres"]) == ["film-1", "film-5", "serie-2"] and sorted(r["evenements"]) == ["1", "2", "5"])
verifier("état d'un autre type -> état vide ; dates d'un autre type -> aucune ; affiche non https écartée", r["titres"]["serie-2"]["etat"] == {"code": "", "libelle": "", "detail": ""}
         and r["titres"]["serie-2"]["dates"] == [] and r["titres"]["serie-2"]["affiche"] == "")
verifier("états non dessinés (version provisoire, inconnu) : libellé fourni gardé", r["titres"]["film-1"]["etat"]["libelle"] == "Version provisoire" and r["titres"]["film-5"]["etat"]["libelle"] == "Date inconnue")
verifier("vue « Tout » : section passée gardée, sections et jours abîmés sautés", [s["id"] for s in r["vues"]["tout"]["sections"]] == ["passe", "cette_semaine"]
         and r["vues"]["tout"]["sections"][1]["jours"][0]["evenements"] == ["1", "2"])
verifier("vue « Pour toi » d'un autre type -> vide, sans erreur", r["vues"]["pour_toi"]["nb"] == 0 and r["vues"]["pour_toi"]["sections"] == [])
verifier("raison du seul profil ; actions : « oui » en texte ne vaut pas vrai", r["titres"]["film-1"]["raison"] == "Dans ta liste" and r["titres"]["serie-2"]["actions"]["demander"] is False
         and r["titres"]["film-1"]["actions"]["prevenu"] is True and r["titres"]["film-1"]["actions"]["ma_liste"] is True)
e = S.pour_profil(CAL, "enfants", True)
verifier("Enfants : titres marqués enfants seulement, ni Demander ni Me prévenir, vue tout_enfants", sorted(e["titres"]) == ["film-1"] and e["enfant"] is True
         and e["titres"]["film-1"]["actions"]["demander"] is False and e["titres"]["film-1"]["actions"]["prevenir"] is False and e["vues"]["tout"]["nb"] == 1
         and e["vues"]["tout"]["sections"][0]["libelle"] == "Plus tard")
verifier("fichier absent ou d'un autre type : « pas encore prêt », sans erreur", S.pour_profil(None, "parent", False)["ok"] is False and S.pour_profil({"titres": [], "vues": {}}, "parent", False)["ok"] is False)
with open(os.path.join(D, "calendrier.json"), "w", encoding="utf-8") as f:
    json.dump(CAL, f)
with open(os.path.join(D, "calendrier-pour-toi.ics"), "w", encoding="utf-8") as f:
    f.write("BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n")
h = H("/w/sorties")
S.route(h, "GET", "/w/sorties")
verifier("GET /w/sorties : 200 et JSON", h.rep[0] == 200 and h.rep[1]["ok"] is True)
h = H("/w/sorties/agenda.ics")
S.route(h, "GET", "/w/sorties/agenda.ics")
verifier("agenda du titulaire servi en text/calendar", h.rep[0] == 200 and h.rep[2] == "text/calendar" and h.rep[1].startswith(b"BEGIN:VCALENDAR"))
h = H("/w/sorties/agenda.ics", enf=True)
S.route(h, "GET", "/w/sorties/agenda.ics")
verifier("profil Enfants : pas d'agenda (404)", h.rep[0] == 404)
verifier("un autre profil n'obtient jamais l'agenda du titulaire", S.ics("camille", False) is None)
with open(os.path.join(D, "calendrier.json"), "w", encoding="utf-8") as f:
    f.write("{illisible")
S._MEMO.clear()
h = H("/w/sorties")
S.route(h, "GET", "/w/sorties")
verifier("calendrier illisible : réponse neutre", h.rep[0] == 200 and h.rep[1]["ok"] is False)
shutil.rmtree(D, ignore_errors=True)

js, pg, sv = lire("sorties.js"), lire("page.html"), lire("serveur.py")
verifier("page : sorties.js chargé, routes et statique branchés", '<script src="/sorties.js?v=1"></script>' in pg and 'STATIQUES["/sorties.js"]' in sv and "sorties_cal.route(self" in sv)
verifier("Pour toi / Tout, Films / Séries, Agenda / Mois", all(x in js for x in ('data-so-qui="toi"', 'data-so-qui="tout"', 'data-so-gen="film"', 'data-so-gen="serie"', 'data-so-vue="agenda"', 'data-so-vue="mois"')))
verifier("état en mots ; pastille absente sans libellé ; raison du profil", 'if(!e.libelle)return "";' in js and "t.raison?`<span class=\"pt\">" in js)
verifier("Enfants presque vide : une phrase simple", "Peu de sorties pour les enfants en ce moment" in js and "n<=10" in js)
verifier("abonnement (webcal) et fichier d'agenda ; séance de la semaine dans Sorties ; « Bientôt › Tout voir » y mène",
         'lienPage(false,"/w/sorties/agenda.ics").replace(/^http:/,"webcal:")' in js and 'href="/w/seance"' in js and "[data-plus=\"bientot\"]" in js and "#menu-plus #seance{display:none!important}" in js)
verifier("mois : marque pleine = te concerne, contour = autre sortie ; ligne de 84 px ; cibles de 44 px", ".so-jr .mq i.a{" in js and "min-height:84px" in js and ".so-puce{min-height:44px" in js)
sans = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
verifier("aucun nom d'outil à l'écran, aucune adresse tierce en dur", not re.search(r"Kodi|Radarr|Sonarr|Bazarr|AllDebrid|Ombi|débrideur|https?://", sans))
NV = {"sept_jours": {"jours": [{"date": 1, "titres": [{"genre": "movie", "tmdb": 7, "titre": "Arrivé", "quoi": "film", "quand": 5, "enfants": True},
                                                    {"genre": "tv", "tmdb": 8, "titre": "Monté", "quoi": "montee", "quand": 9, "affiche": "http://x"},
                                                    {"titre": "sans tmdb"}, "texte"]}, "texte"]}}
n = S.nouveau(NV, False)
verifier("Nouveau chez toi : arrivées et montées séparées, titres abîmés sautés, affiche non https écartée",
         [x["tmdb"] for x in n["arrives"]] == [7] and n["nb_montees"] == 1 and n["montees"][0]["affiche"] == "" and S.nouveau("texte", False)["nb_arrives"] == 0)
verifier("Nouveau chez toi : Enfants, titres marqués enfants seulement", S.nouveau(NV, True)["nb_montees"] == 0 and S.nouveau(NV, True)["nb_arrives"] == 1)
CAL["titres"]["film-1"]["pour_toi"] = {"parent": "Demandé, attendu le 28.", "camille": 3}
CAL["vues"]["tout"]["nb_cette_semaine"] = "neuf"
r = S.pour_profil(CAL, "parent", False)
verifier("phrase « pour toi » du profil ; compteur d'un autre type -> nul", r["titres"]["film-1"]["pour_toi"] == "Demandé, attendu le 28." and r["vues"]["tout"]["nb_cette_semaine"] is None
         and "pour_toi" not in S.pour_profil(CAL, "camille", False)["titres"]["film-1"])
verifier("page : « Nouveau chez toi » en tête, montées regroupées dépliables, dégradé sans image", "${peu}${nouveauH()}${corps}" in js and "titres améliorés cette semaine" in js
         and 'class="so-aff so-deg"' in js and "<details class=\"so-mt\">" in js)
# corbeille de la médiathèque : 14 jours depuis le 25/12 (accord de jmorin), une seule constante côté serveur (corbeille.py)
import corbeille, importlib
verifier("corbeille : 14 jours, lus par notes.py (dates « jusqu'au… »)", corbeille.JOURS == 14 and "JOURS_CORBEILLE = corbeille.JOURS" in lire("notes.py"))
mauvais = []
for n in os.listdir(APP):
    if n.endswith((".py", ".js", ".html")) and n != "corbeille.py":
        for i, l in enumerate(lire(n).split("\n"), 1):
            if re.search("corbeille", l, re.I) and re.search(r"\b(30|60) (jours|j)\b", l) and "Trident" not in l:
                mauvais.append("%s:%d" % (n, i))
verifier("aucun texte ne promet 30 ou 60 jours de corbeille (hors corbeille des doublons du Trident) %s" % mauvais[:5], not mauvais)
verifier("textes du serveur branchés sur la constante", all("corbeille.phrase()" in lire(n) or "corbeille.JOURS" in lire(n) for n in ("biblio.py", "regarder.py", "versions.py", "assistant.py", "retro.py")))
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
