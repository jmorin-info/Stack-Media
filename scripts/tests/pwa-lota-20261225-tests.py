#!/usr/bin/env python3
"""pwa-suite-20261224 (lot A) : fiche d'une série complète (serie.py, serie.js) et essais sans recherche (/w/regarder, /w/options, /w/versions).
Essai HORS LIGNE : fonctions pures et doubles ; aucune requête. Usage : python3 -I pwa-lota-20261225-tests.py [DOSSIER_APP]"""
import importlib, json, os, re, sys, tempfile, threading, types

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
TMP = tempfile.mkdtemp(prefix="pwa-lota-")
os.environ["SERIES_RELEVE"] = os.path.join(TMP, "series-releve.json")
os.environ["DEMANDES_ETAT"] = os.path.join(TMP, "etat.db")
sys.path.insert(0, APP)
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


def ep(e, etat="au_niveau", image="1080p WEB", son="DD+ 5.1", langues=("eng", "fre"), go=2.0):
    return {"e": e, "etat": etat, "image": image if etat in ("au_niveau", "dessous") else None, "son": son if etat in ("au_niveau", "dessous") else None,
            "langues": list(langues) if etat in ("au_niveau", "dessous") else [], "st_fr": True, "taille_go": go if etat in ("au_niveau", "dessous") else 0}


def sa(n, eps, **kw):
    pres = [e for e in eps if e["etat"] in ("au_niveau", "dessous")]
    d = {"saison": n, "episodes": eps, "nb": len(eps), "presents": len(pres), "image": pres[0]["image"] if pres else None,
         "son": pres[0]["son"] if pres else None, "langues": ["eng", "fre"] if pres else [], "reperes": [], "repere": None}
    if pres:
        d.update(st_fr=len(pres), image_pire=pres[-1]["image"], langues_partielles=[])
    d.update(kw)
    return d


S = importlib.import_module("serie")
RELEVE = {"genere": "2026-12-25T10:34:35", "series": {"7": {"id": 7, "tvdb": 700, "titre": "Fargo", "annee": 2014, "saisons": [
    sa(0, [ep(1)]),
    sa(1, [ep(i) for i in range(1, 11)]),
    sa(2, [ep(i, image="1080p WEB") for i in range(1, 7)] + [ep(i, "dessous", image="720p WEB") for i in range(7, 11)], repere="Mélangée"),
    sa(3, [ep(i) for i in range(1, 8)] + [ep(i, "absent_non_suivi") for i in range(8, 12)]),
    sa(4, [ep(i, "absent_non_suivi") for i in range(1, 11)]),
    sa(5, [ep(i) for i in range(1, 7)] + [ep(i, "a_venir") for i in range(7, 11)]),
    sa(6, [ep(i, image="480p TV", son="Autre 2", langues=()) for i in range(1, 9)], repere="En dessous du reste")]}}}
with open(os.environ["SERIES_RELEVE"], "w", encoding="utf-8") as f:
    json.dump(RELEVE, f)

v = S.vue_releve(RELEVE["series"]["7"])
P = {s["n"]: s for s in v["saisons"]}
verifier("saison 0 (spéciaux) ignorée ; six saisons", sorted(P) == [1, 2, 3, 4, 5, 6])
verifier("compteur juste : épisodes chez toi sur épisodes diffusés (hors à venir, hors spéciaux)",
         v["total"]["presents"] == 10 + 10 + 7 + 0 + 6 + 8 and v["total"]["diffuses"] == 10 + 10 + 11 + 10 + 6 + 8 and v["total"]["chez_toi"] == 5)
verifier("saison complète et homogène : aucun repère, bande pleine", P[1]["repere"] is None and P[1]["bande"] == "H" * 10 and P[1]["l2"].startswith("1080p · Dolby Digital Plus 5.1"))
verifier("Mélangée : phrase par épisodes, bande pleine puis atténuée", P[2]["repere"] == "Mélangée" and P[2]["bande"] == "H" * 6 + "B" * 4
         and P[2]["phrase"].startswith("Épisodes 1 à 6 en 1080p") and "1080p pour 6, 720p pour 4" in P[2]["l2"])
verifier("Incomplète : « Manquent les épisodes 8 à 11 », bouton de recherche", P[3]["repere"] == "Incomplète" and P[3]["phrase"].startswith("Manquent les épisodes 8 à 11")
         and P[3]["chercher"] == 4 and P[3]["bande"].endswith("MMMM"))
verifier("Absente : « Demander la saison », pas de fiche technique", P[4]["repere"] == "Absente" and P[4]["demander"] and not P[4].get("ft") and P[4]["bande"] == "M" * 10)
verifier("En cours : épisodes à venir dits, pas comptés comme manquants", P[5]["repere"] == "En cours" and P[5]["manquants"] == 0 and P[5]["bande"].endswith("AAAA")
         and not P[5].get("chercher"))
verifier("En dessous du reste (relevé ou calculé sur la série) ; SD stéréo dit en mots", P[6]["repere"] == "En dessous du reste" and P[6]["l2"].startswith("SD · stéréo") and P[6]["phrase"].endswith("la meilleure est en 1080p."))
ft = dict((x[0], x) for x in P[1]["ft"])
verifier("fiche technique : Image, Son, Langues, Sous-titres, Taille", list(ft) == ["Image", "Son", "Langues", "Sous-titres", "Taille"]
         and ft["Taille"][1] == "20 Go" and "10 épisodes · 2 Go par épisode" == ft["Taille"][2] and ft["Langues"][1].startswith("Français et VO (anglais)"))
verifier("textes : langues et son en mots", S.langues_txt([]) == "langue non étiquetée" and S.langues_txt(["fre"]) == "français seulement"
         and S.son_txt("TrueHD Atmos 7.1") == "TrueHD Atmos 7.1 · sans perte" and S.son_txt("Autre 1") == "mono" and S.plages([1, 2, 3, 5, 7, 8]) == "1 à 3, 5, 7 et 8")
tout = json.dumps(v, ensure_ascii=False)
verifier("aucun nom d'outil ni de fournisseur dans ce qui part à l'écran", not re.search(r"Sonarr|Radarr|débrideur|AllDebrid|Prowlarr|indexeur|C411|TorrentLeech", tout, re.I))
# épisode suivant
verifier("suivant : après le dernier épisode fini, le suivant chez toi", S.suivant(v["saisons"], [(1, 3, True), (1, 4, True)]) == {"s": 1, "e": 5, "entame": False, "pret": True, "a_venir": False})
verifier("suivant : épisode entamé = Reprendre le même", S.suivant(v["saisons"], [(2, 5, False)])["e"] == 5 and S.suivant(v["saisons"], [(2, 5, False)])["entame"])
sv = S.suivant(v["saisons"], [(3, 7, True)])
verifier("suivant : épisode pas chez toi -> « Pas encore là »", sv["s"] == 3 and sv["e"] == 8 and not sv["pret"])
verifier("suivant : rien de regardé -> rien", S.suivant(v["saisons"], []) is None)
# vue complète avec doublures (Sonarr en mémoire, journal)
S.CTX["dispo"] = types.SimpleNamespace(titres_arr=lambda g: [{"id": 7, "tmdbId": 60622, "tvdbId": 700}, {"id": 99, "tmdbId": 1, "tvdbId": 700}])
sys.modules["retro"] = types.SimpleNamespace(evenements=lambda: ([{"type": "episode", "serie_tmdb": 60622, "qui": "parent", "se": (2, 3), "termine": True,
                                                                   "debut": 100, "date": None},
                                                                  {"type": "episode", "serie_tmdb": 60622, "qui": "camille", "se": (5, 1), "termine": True,
                                                                   "debut": 200, "date": None}], None))
r = S.vue(60622, "parent")
verifier("vue : série trouvée par l'identifiant, suivant S2 É4 du journal de Parent, avec sa qualité",
         r["ok"] and r["suivant"]["s"] == 2 and r["suivant"]["e"] == 4 and r["suivant"]["qualite"].startswith("1080p · Dolby Digital Plus") and r["releve"] == "2026-12-25 10:34")
verifier("vue : le journal d'un autre profil n'est pas mélangé", S.vue(60622, "camille")["suivant"]["s"] == 5 and S.vue(60622, "camille")["suivant"]["e"] == 2)
verifier("vue : repli par l'identifiant TVDB", S.vue(1, "parent")["ok"])
verifier("vue : série inconnue -> message, pas d'erreur", S.vue(424242, "parent")["ok"] is False)
os.rename(os.environ["SERIES_RELEVE"], os.environ["SERIES_RELEVE"] + ".x")
verifier("relevé absent -> rien (message)", S.vue(60622, "parent")["ok"] is False)
os.rename(os.environ["SERIES_RELEVE"] + ".x", os.environ["SERIES_RELEVE"])
# page
js = lire("serie.js")
verifier("page : bande à quatre formes, repère en mots, compteur « sur … chez toi »", all(x in js for x in ('class="se-bande"', "Pas chez toi", "chez toi", "se-sr")))
verifier("page : un seul bouton laiton (pas de second si la fiche en a déjà un)", "#d-principal .d-pr-bt" in js and js.count("class=\"se-lire\"") == 1)
verifier("page : demande d'une saison par la route habituelle, après confirmation", "/w/action" in js and "confirmerFeuille" in js and '"telecharger"' in js)
verifier("page : profil Enfants sans bouton de demande", "!enf()&&s.demander" in js and "!enf()&&s.chercher" in js)
verifier("page : chargée (balise et service)", "/serie.js?v=" in lire("page.html") and 'STATIQUES["/serie.js"]' in lire("serveur.py") and "serie.route(self, \"GET\"" in lire("serveur.py"))
verifier("aucun émoji dans serie.js", not re.search("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\uFE0F]", js))
# essais sans recherche
OP = importlib.import_module("options")
D = types.SimpleNamespace(_ESSAI=threading.local())
OP.CTX.update(dispo=D, log=lambda m: None, Erreur=Exception)
appels = []
OP.regarder = lambda *a, **k: appels.append(a) or {"ok": True}
OP.options = lambda *a, **k: appels.append(("options",) + a) or {}


class H:
    def __init__(self, path):
        self.path, self.r = path, None

    def exiger_web(self):
        return True

    def autorise_api(self):
        return True

    def envoyer(self, code, d):
        self.r = (code, d)


D._ESSAI.oui = True
h = H("/w/regarder?type=movie&tmdb=438631")
OP.route(h, "GET", "/w/regarder")
verifier("essai : /w/regarder ne joint pas le service de streaming (réponse simulée)", not appels and h.r[1].get("essai"))
h = H("/w/options?type=tv&tmdb=1399&verifier=1")
OP.route(h, "GET", "/w/options")
verifier("essai : /w/options sans vérification d'indexeur", appels and appels[-1][-1] is False)
D._ESSAI.oui = False
appels.clear()
OP.route(H("/w/regarder?type=movie&tmdb=438631"), "GET", "/w/regarder")
verifier("hors essai : /w/regarder inchangé", len(appels) == 1)
vp = lire("versions.py")
verifier("essai : /w/versions ne lance ni recherche ni recherche étalée", re.search(r'getattr\(getattr\(d_, "_ESSAI", None\), "oui", False\):[^\n]*\n\s+voulu = False', vp) is not None)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
