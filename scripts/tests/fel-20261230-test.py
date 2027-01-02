#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lot E (30/12/2026) : vrai FEL, en INFORMATION seulement. Essais HORS LIGNE : aucun appel réseau (urlopen remplacé par une panne qui
compte les appels), catalogue fabriqué dans un dossier temporaire (FEL_SOURCE), titres inventés.
Vérifie : digest (repris de Moonlight) ; une lecture par jour, la nuit ; catalogue trop court ou illisible = ancienne liste gardée ; pas
d'alerte à la première lecture ; fel.json ; jalon de la fiche ; calendrier ; saga ; ligne « Ton fichier » ; alerte du centre pour un film
suivi, Parent seulement, sans lien vers une version ni bouton Demander ; rien pour Enfants ; aucune minuterie nouvelle.
Usage : python3 -I fel-20261230-test.py"""
import gzip, json, os, re, sys, tempfile, time, types, urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
TMP = tempfile.mkdtemp(prefix="fel-essai-")
os.environ.update(FONCTIONS_ETAT=os.path.join(TMP, "etat"), FONCTIONS_SORTIE=os.path.join(TMP, "sortie"), FONCTIONS_RACINE=TMP,
                  FONCTIONS_DOSSIER=os.path.join(TMP, "sortie"), DEMANDES_ETAT=os.path.join(TMP, "etat.db"), FEL_SOURCE=os.path.join(TMP, "catalogue.json"),
                  SORTIES_FOND="0")
os.makedirs(os.environ["FONCTIONS_ETAT"])
os.makedirs(os.environ["FONCTIONS_SORTIE"])
RESEAU = []


def _pas_de_reseau(*a, **k):
    RESEAU.append(a[0] if a else "?")
    raise OSError("réseau interdit dans les essais")


urllib.request.urlopen = _pas_de_reseau
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(*ch):
    with open(os.path.join(PILE, *ch), encoding="utf-8") as f:
        return f.read()


sys.path.insert(0, os.path.join(PILE, "scripts", "fonctions"))
import fel  # noqa: E402

# ---------------------------------------------------------------- digest (Moonlight tools/test_fel.py, adapté)
row = lambda i, d="2018-05-22", **k: dict({"tmdb_id": str(i), "bluray_release_date": d, "media_type": "movie", "fel_confirmed": True}, **k)
BASE = [row(i) for i in range(1000, 1600)]
G = fel.digest(BASE + [row(603), row(603, "2017-01-03"), row(7, ""), row(8, fel_confirmed=False), row(99999, media_type="tv"), {"x": 1}, "n", row("abc")])
verifier("digest : plus ancienne édition gardée", G.get("movie:603") == "2017-01-03")
verifier("digest : date inconnue = chaîne vide", G.get("movie:7") == "")
verifier("digest : fel_confirmed faux écarté", "movie:8" not in G)
verifier("digest : série rangée à part, lignes abîmées sautées", G.get("tv:99999") == "2018-05-22" and "movie:99999" not in G and len(G) == 603)
verifier("digest : autre chose qu'une liste = rien", fel.digest({"autre": "forme"}) == {})
verifier("ligne : « Vrai FEL : disque du 22 mai 2018 » et sans date", fel.ligne("2018-05-22") == "Vrai FEL : disque du 22 mai 2018" and fel.ligne("") == "Existe en vrai FEL"
         and fel.ligne("2020-03-01") == "Vrai FEL : disque du 1er mars 2020")


def catalogue(rows, gz=True):
    b = json.dumps(rows).encode()
    with open(os.environ["FEL_SOURCE"], "wb") as f:
        f.write(gzip.compress(b) if gz else b)


DAY = 86400
NUIT = time.mktime((2026, 12, 30, 3, 0, 0, 0, 0, -1))
JOUR = time.mktime((2026, 12, 30, 14, 0, 0, 0, 0, -1))
catalogue(BASE + [row(42001, "2019-04-02")])
st, msg = fel.relever(JOUR)
verifier("hors de la nuit : rien n'est lu", not st and "nuit" in msg and not os.path.exists(fel.CATALOGUE))
st, msg = fel.relever(NUIT)
verifier("première lecture : catalogue gardé (%s)" % msg, len(st.get("films") or {}) == 601)
verifier("première lecture : aucune fausse nouveauté", st.get("entrees") == {})
catalogue(BASE + [row(42001, "2019-04-02"), row(42002, "2026-12-08")])
st2, msg = fel.relever(NUIT + 3600 * 2)
verifier("une seule lecture par jour", st2 == st and "moins d'un jour" in msg)
st3, msg = fel.relever(NUIT + DAY)
verifier("lecture suivante : le titre apparu est noté avec l'heure", st3["entrees"] == {"movie:42002": int(NUIT + DAY)})
garde = dict(st3)
catalogue([row(1), row(2)])
st4, msg = fel.relever(NUIT + 2 * DAY)
verifier("catalogue trop court : ancienne liste gardée", st4["films"] == garde["films"] and st4["entrees"] == garde["entrees"] and "refusé" in msg)
with open(os.environ["FEL_SOURCE"], "wb") as f:
    f.write(b"<html>page changee</html>")
st5, msg = fel.relever(NUIT + 3 * DAY)
verifier("catalogue illisible : ancienne liste gardée", st5["films"] == garde["films"] and "refusé" in msg)
catalogue({"autre": "forme"}, gz=False)
st6, _ = fel.relever(NUIT + 4 * DAY)
verifier("catalogue d'une autre forme : ancienne liste gardée", st6["films"] == garde["films"])
verifier("pas d'insistance après un échec (une heure)", fel.relever(NUIT + 4 * DAY + 60)[1].startswith("catalogue lu il y a"))
os.environ["FEL_RESEAU"] = "0"
_src = os.environ.pop("FEL_SOURCE")
verifier("FEL_RESEAU=0 : aucune lecture", "coupée" in fel.relever(NUIT + 9 * DAY)[1])
os.environ["FEL_SOURCE"] = _src
os.environ.pop("FEL_RESEAU")
J = fel.calculer()
verifier("fel.json : films seulement, clés TMDb en texte", J["films"].get("42002") == "2026-12-08" and "99999" not in J["films"] and J["nb"] == 602)
verifier("fel.json : entrées des films", J["entrees"] == {"42002": int(NUIT + DAY)})
verifier("fel.json : aucun lien ni mot de version", not re.search(r"https?://|magnet|torrent|Demander|release", json.dumps(J, ensure_ascii=False), re.I))
verifier("--appliquer écrit fel.json sans réseau", fel.main(["--appliquer"]) == 0 and os.path.exists(os.path.join(os.environ["FONCTIONS_SORTIE"], "fel.json")))

# ---------------------------------------------------------------- page : sorties (jalon de la fiche), calendrier, saga, « Ton fichier »
APP = os.path.join(PILE, "config", "demandes", "app")
sys.path.insert(0, APP)
foyer = types.ModuleType("foyer")
foyer.enfant = lambda p: p == "enfants"
foyer.qui = lambda: None
sys.modules["foyer"] = foyer
import sorties  # noqa: E402


class Dispo:
    class Erreur(Exception):
        pass

    def lire(self, *a):
        return None

    def ombi(self, *a):
        RESEAU.append("ombi")
        return {}

    def statut_cache(self, *a):
        return None


sorties.CTX.update(dispo=Dispo(), log=lambda m: None)
T = sorties.fel_table()
verifier("page : table lue depuis /data/fonctions/fel.json", T.get("42002") == "2026-12-08")
verifier("page : rien pour Enfants", sorties.fel_date(42002, "enfants") is None and sorties.fel_date(42002, "parent") == "2026-12-08")
jl = sorties.jalons("movie", 42002, True, "parent")
jf = [x for x in jl["jalons"] if x["cle"] == "fel"]
verifier("fiche : jalon « Existe en vrai FEL » à la date du disque", len(jf) == 1 and jf[0]["date"] == "2026-12-08" and "vrai FEL" in jf[0]["quoi"])
verifier("fiche : le jalon ne dit ni version ni Demander", not re.search(r"Demander|WEB|remux|http|disponible", jf[0]["quoi"]))
verifier("fiche : Enfants sans jalon FEL", not [x for x in sorties.jalons("movie", 42002, True, "enfants")["jalons"] if x["cle"] == "fel"])
verifier("fiche : film hors catalogue sans jalon FEL", not [x for x in sorties.jalons("movie", 555, True, "parent")["jalons"] if x["cle"] == "fel"])
verifier("fiche : aucune lecture en ligne (cache seul)", "ombi" not in RESEAU)

import sorties_cal  # noqa: E402
CAL = {"titres": {"film-42002": {"genre": "movie", "tmdb": 42002, "titre": "Le Phare Inventé", "enfants": True, "dates": []},
                  "film-555": {"genre": "movie", "tmdb": 555, "titre": "Hors Catalogue", "enfants": True, "dates": []}},
       "vues": {}, "evenements": []}
r = sorties_cal.pour_profil(CAL, "parent", False, fel=T)
x = r["titres"]["film-42002"]
verifier("calendrier : mention et ligne de date « Vrai FEL (disque) »", x.get("fel") == "Vrai FEL : disque du 8 décembre 2026"
         and {"libelle": "Vrai FEL (disque)", "date": "2026-12-08", "sens": ""} in x["dates"])
verifier("calendrier : film hors catalogue sans mention", "fel" not in r["titres"]["film-555"])
re_ = sorties_cal.pour_profil(CAL, "enfants", True, fel=T)
verifier("calendrier : Enfants sans mention même si la table est passée", "fel" not in re_["titres"]["film-42002"] and not re_["titres"]["film-42002"]["dates"])
verifier("calendrier : les actions restent celles d'avant (rien d'ajouté)", set(x["actions"]) == {"demander", "deja_demande", "prevenir", "prevenu", "ma_liste"})

import saga_etat  # noqa: E402
S = {"nom": "Saga Inventée", "univers": False, "ordre_sortie": [42001, 42002],
     "volets": {"42001": {"tmdb": 42001, "titre": "Premier Volet Inventé", "annee": 2001, "possede": True, "enfants": True},
                "42002": {"tmdb": 42002, "titre": "Second Volet Inventé", "annee": 2004, "possede": False, "enfants": True}}}
a = saga_etat.composer(S, "parent", False, fel=T)
verifier("saga : mention sur les deux volets au catalogue", [f.get("fel") for f in a["films"]] == ["Vrai FEL : disque du 2 avril 2019", "Vrai FEL : disque du 8 décembre 2026"])
e = saga_etat.composer(S, "enfants", True, fel=T)
verifier("saga : Enfants sans mention", not any("fel" in f for f in e["films"]))
verifier("saga : sans table, rien (comme avant)", not any("fel" in f for f in saga_etat.composer(S, "parent", False)["films"]))

import fiche_claire  # noqa: E402
lf = fiche_claire.ligne_fel("2019-04-02")
verifier("Ton fichier : ligne d'information « Vrai FEL »", lf["cle"] == "fel" and lf["valeur"] == "disque du 2 avril 2019" and "Information seulement" in lf["note"])
verifier("Ton fichier : rien hors catalogue, rien pour Enfants", fiche_claire.ligne_fel(None) is None and fiche_claire.fel_de(42001, False) is None
         and fiche_claire.fel_de(42001, True) == "2019-04-02")

# ---------------------------------------------------------------- centre de notifications (station)
sys.path.insert(0, os.path.join(PILE, "scripts", "intelligence"))
import notifications as N  # noqa: E402
MAINT = NUIT + 2 * DAY
cal = {"titres": {"film-42002": {"titre": "Le Phare Inventé", "genre": "movie", "tmdb": 42002, "actions": {"ma_liste": {"parent": True}}}}, "vues": {}, "evenements": []}
profils = [{"id": "parent"}, {"id": "marie"}, {"id": "enfants", "enfant": True}]
cal_h = {"titres": {"film-42002": dict(cal["titres"]["film-42002"], actions={"ma_liste": {"parent": True, "marie": True}})}, "vues": {}, "evenements": []}
jx, ev = N.calculer(profils, {}, cal_h, {}, [], [], {}, MAINT, fel=J)
fj = [x for x in jx["parent"]["elements"] if x.get("fel")]
verifier("alerte : film suivi entré au catalogue -> une ligne pour Parent", len(fj) == 1 and fj[0]["phrase"].startswith("« Le Phare Inventé » existe maintenant en vrai FEL"))
verifier("alerte : lien vers la fiche seulement", fj and fj[0]["lien"] == "#fiche/movie/42002")
verifier("alerte : ni adresse, ni Demander, ni version", fj and not re.search(r"https?://|Demander|WEB|remux|disponible|AllDebrid", fj[0]["phrase"]))
verifier("alerte : type « annonce », ne sonne pas par défaut", fj and fj[0]["type"] == "annonce" and fj[0]["envoi"] != "immediat")
verifier("alerte : second adulte qui suit le film : rien (Parent seulement)", not [x for x in jx["marie"]["elements"] if x.get("fel")])
verifier("alerte : Enfants : rien", not [x for x in jx["enfants"]["elements"] if x.get("fel")])
jx2, _ = N.calculer(profils[:1], {}, {"titres": {"film-42002": {"titre": "Le Phare Inventé"}}, "vues": {}, "evenements": []}, {}, [], [], {}, MAINT, fel=J)
verifier("alerte : film non suivi : rien", not [x for x in jx2["parent"]["elements"] if x.get("fel")])
jx3, _ = N.calculer(profils[:1], {}, cal, {}, [], [], {}, MAINT, fel=fel.calculer(st))
verifier("alerte : rien à la première lecture du catalogue", not [x for x in jx3["parent"]["elements"] if x.get("fel")])
jx4, _ = N.calculer(profils[:1], {}, cal, {}, [], [], {}, MAINT + 40 * DAY, fel=J)
verifier("alerte : plus après 30 jours", not [x for x in jx4["parent"]["elements"] if x.get("fel")])

# page : garde du centre (notifs.py)
import notifs  # noqa: E402
os.makedirs(os.path.join(notifs.NOTIFS), exist_ok=True)
for pid in ("parent", "marie"):
    with open(os.path.join(notifs.NOTIFS, pid + ".json"), "w", encoding="utf-8") as f:
        json.dump({"genere": int(MAINT), "elements": [dict(fj[0], id="abc123", quand=int(MAINT))]}, f)
verifier("centre de la page : Parent voit l'alerte", len(notifs.elements("parent")) == 1)
verifier("centre de la page : un autre profil ne la voit jamais", notifs.elements("marie") == [])

# ---------------------------------------------------------------- lecture du code
f = lire("scripts", "fonctions", "fel.py")
verifier("fel.py : en-tête SPDX GPL-2.0-or-later et origine (Moonlight, Skolven, commit)", "SPDX-License-Identifier: GPL-2.0-or-later" in f and "Moonlight" in f and "Skolven" in f and "95dacb0" in f)
verifier("fel.py : ne touche ni Radarr, ni indexeur, ni débrideur", not re.search(r"7878|8989|prowlarr|alldebrid|decypharr|/api/v3", f, re.I))
u = lire("scripts", "fonctions", "media-episodes-fr.service")
verifier("relevé : dans le passage existant, toléré en panne, avant les épisodes", re.search(r"ExecStart=-/usr/bin/python3 -I \S+/fel\.py --relever\n(?:#.*\n|ExecStart=-.*\n)*ExecStart=\S+ -I \S+/episodes_fr\.py", u) is not None)
verifier("aucune minuterie nouvelle", not [n for n in os.listdir(os.path.join(PILE, "scripts", "fonctions")) if "fel" in n and n.endswith((".timer", ".service"))])
verifier("calcul : fel.json écrit par le passage existant (fonctions.py)", '"fel"' in lire("scripts", "fonctions", "fonctions.py") and 'sorties["fel.json"]' in lire("scripts", "fonctions", "fonctions.py"))
c = lire("config", "demandes", "app", "collec.js")
verifier("collec.js : mention FEL affichée sans lien, jamais pour Enfants", 'o.fel&&profil!=="enfants"' in c and not re.search(r"coll-fel[^`]*<a ", c))
verifier("aucun appel réseau pendant les essais", not RESEAU)
print("fel (lot E) : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
