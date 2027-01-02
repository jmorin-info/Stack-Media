#!/usr/bin/env python3
"""v102 lot foyer : permissions, invités, limite d'âge des séries. Hors ligne, données fabriquées en dossier temporaire."""
import importlib.util, os, re, sys, tempfile
PILE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))      # racine déduite de l'emplacement du fichier
sys.path.insert(0, PILE + "/scripts/lot_foyer")
import permissions as P, invites as I, age_series as A
ok = ko = 0
def verif(nom, c, info=""):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print("ÉCHEC", nom, info)
T = tempfile.mkdtemp()
# permissions : comportement actuel
for a in P.ACTIONS:
    verif("adulte " + a, P.autorise("parent", a))
    verif("second adulte " + a, P.autorise("marie", a, enfants=("lea",)))
verif("enfants demander", P.autorise("enfants", "demander"))
verif("enfants tv", P.autorise("enfants", "lancer_tv"))
for a in ("garder_disque", "regler", "voir_sante"):
    verif("enfants " + a, not P.autorise("enfants", a))
    verif("profil enfant " + a, not P.autorise("lea", a, enfants=("lea",)))
verif("action inconnue", not P.autorise("parent", "supprimer"))
verif("profil inconnu", not P.autorise("zz", "demander", connus={"parent"}))
verif("surcharge", P.autorise("enfants", "garder_disque", surcharges={"enfants": {"garder_disque": True}}))
verif("invité réduit", P.autorise("inv-x", "lancer_tv", invites={"inv-x"}) and not P.autorise("inv-x", "demander", invites={"inv-x"})
      and not P.autorise("inv-x", "regler", invites={"inv-x"}))
# invités
d, t0 = T + "/inv", 1000000.0
verif("creer", I.creer(d, "inv-amis", "Amis", t0 + 3600, t0)[0])
verif("doublon", not I.creer(d, "inv-amis", "Amis", t0 + 3600, t0)[0])
verif("passé", not I.creer(d, "inv-bb", "B", t0 - 1, t0)[0])
verif("trop long", not I.creer(d, "inv-cc", "C", t0 + 40 * 86400, t0)[0])
verif("NaN", not I.creer(d, "inv-nn", "N", float("nan"), t0)[0])
verif("id sans préfixe", not I.creer(d, "marie2", "J", t0 + 60, t0)[0])
verif("actif", I.est_invite(d, "inv-amis", t0 + 10) and "inv-amis" in I.actifs(d, t0 + 10))
verif("aucune influence", not I.influence(d, "inv-amis", t0 + 10) and I.influence(d, "parent", t0 + 10))
verif("expiré sans archivage", not I.est_invite(d, "inv-amis", t0 + 3600))
verif("rien archivé trop tôt", I.archiver_expires(d, t0 + 10) == [])
verif("archivé", I.archiver_expires(d, t0 + 3601) == ["inv-amis"])
verif("archivage idempotent", I.archiver_expires(d, t0 + 9999) == [])
verif("jamais supprimé", [x["id"] for x in I.archives(d)] == ["inv-amis"] and "archive_le" in I.archives(d)[0])
verif("archivé pas réutilisable", not I.creer(d, "inv-amis", "A", t0 + 9999999 - 7 * 86400, t0 + 4000)[0])
verif("archivé sans influence", not I.influence(d, "inv-amis", t0 + 5000))
# âge des séries
for v, att in (("TV-Y", True), ("TV-G", True), ("TV-PG", True), ("TV-14", False), ("TV-MA", False), ("12", True), ("16", False), ("18", False),
               ("fr:12", True), ("fr:16", False), ("us:R", False), ("", True), (None, True), ("   ", True), ("fr:", True), (5, False)):
    verif("serie %r" % (v,), A.serie_ok_enfants(v) is att)
verif("0+ accepté", A.serie_ok_enfants("0+") and A.serie_ok_enfants("fr:0+"))
# vraies formes : relevé de la station (sonarr.series[].cert) et relais ; relevé de la BOX sans champ cert
N = 1700000000
stat = {"radarr": {"films": []}, "sonarr_quand": N - 3600, "sonarr": {"series": [{"id": 1, "tmdb": 11, "cert": "TV-MA"}, {"id": 2, "tmdb": 12, "cert": "TV-Y7"},
        {"id": 3, "tmdb": 13, "cert": None}, {"id": 4, "tmdb": 14, "cert": "0+"}, {"id": 5, "tmdb": 15, "cert": "16"}]}}
relais = {"maj": N - 3600, "series": [{"tmdb": x["tmdb"], "cert": x["cert"]} for x in stat["sonarr"]["series"]]}
box = {"maj": N - 3600, "series": [{"id": 1, "tmdb": 11, "titre": "t", "der": None, "genres": [], "total": 3, "vus": 0}]}
for nom, src in (("station", stat), ("relais", relais)):
    verif("%s ok" % nom, A.source_ok(src, N)[0])
    verif("%s TV-MA refusée" % nom, A.decision(src, 11, N) == (False, "classification 'TV-MA'"))
    verif("%s TV-Y7" % nom, A.decision(src, "12", N)[0])
    verif("%s sans cert = inconnue acceptée" % nom, A.decision(src, 13, N)[0])
    verif("%s 0+" % nom, A.decision(src, 14, N)[0])
    verif("%s 16 refusée" % nom, not A.decision(src, 15, N)[0])
    verif("%s série absente acceptée" % nom, A.decision(src, 999, N) == (True, "série absente du relevé : inconnue"))
    verif("%s tmdb vide/non numérique refusé" % nom, all(A.decision(src, t, N) == (False, "identifiant de série invalide") for t in (None, "", "abc", 0, -3, True)))
verif("relevé de la box = source cassée", A.decision(box, 11, N) == (False, "champ cert absent de toutes les fiches"))
verif("absent/illisible refusé", A.decision(None, 1, N) == (False, "source absente ou illisible") and A.decision({"series": "x"}, 1, N)[1] == "source absente ou illisible"
      and A.decision([], 1, N)[1] == "source absente ou illisible")
verif("vide", A.decision({"series": [], "maj": N}, 1, N) == (False, "source vide"))
vieux, vieux_s = dict(relais, maj=N - 40 * 3600), dict(stat, sonarr_quand=N - 40 * 3600)
verif("vieux (40 h) : série jamais classée ou absente refusée, non mesuré", A.decision(vieux, 13, N)[0] is False and A.decision(vieux, 13, N)[1].startswith("non mesuré")
      and A.decision(vieux_s, 13, N)[0] is False and A.decision(vieux, 999, N)[0] is False)
verif("vieux (40 h) : dernière classification gardée, refus comme accord", A.decision(vieux, 11, N)[0] is False and A.decision(vieux, 12, N)[0] is True
      and A.decision(vieux, 12, N)[1].startswith(A.PREFIXE_GARDEE) and A.decision(vieux_s, 15, N)[0] is False and A.decision(vieux_s, 14, N)[0] is True)
verif("vieux de 13 j : encore gardée", A.decision(dict(relais, maj=N - 13 * 86400), 12, N)[0] is True)
verif("plus de 14 j : tout refusé", A.decision(dict(relais, maj=N - 15 * 86400), 12, N) == (False, "source trop vieille") and A.decision(dict(stat, sonarr_quand=N - 30 * 86400), 12, N)[0] is False)
verif("vieux ET cassé : refus de la source", A.decision(dict(box, maj=N - 40 * 3600), 11, N)[0] is False and A.decision(dict(relais, maj=N - 40 * 3600, series=[]), 12, N)[0] is False)
verif("vieux : tmdb invalide refusé", A.decision(vieux, "abc", N) == (False, "identifiant de série invalide"))
verif("sans date refusé", A.decision({"series": relais["series"]}, 13, N) == (False, "source sans date") and A.decision(dict(relais, maj="hier"), 13, N)[1] == "source sans date"
      and A.decision(dict(relais, maj=float("nan")), 13, N)[1] == "source sans date")
verif("futur refusé", A.decision(dict(relais, maj=N + 99999), 13, N) == (False, "source datée du futur"))
verif("horloge absente refusée", A.decision(relais, 13, None)[0] is False)
verif("cert_de_serie", A.cert_de_serie(stat, "11") == "TV-MA" and A.cert_de_serie({}, 5) is None)
sans_tmdb = {"maj": N, "series": [{"tmdb": None, "cert": "TV-MA"}] + relais["series"]}
verif("cert_de_serie tmdb vide", all(A.cert_de_serie(sans_tmdb, t) is None for t in (None, "None", "", "abc", 0)))
# mêmes listes que portail.py
src = open(PILE + "/config/demandes/app/portail.py", encoding="utf-8").read()
m = re.search(r"^CERTIF_FR_OK, CERTIF_US_OK = (\{[^}]*\}), (\{[^}]*\})", src, re.M)
verif("listes = portail", bool(m) and eval(m.group(1)) == A.CERTIF_FR_OK and eval(m.group(2)) == A.CERTIF_US_OK)
m = re.search(r"^CERTIF_US = CERTIF_US_OK \| (\{[^}]*\})", src, re.M)
verif("CERTIF_US = portail", bool(m) and A.CERTIF_US == A.CERTIF_US_OK | eval(m.group(1)))
# 1 : inv-… hors registre = aucun droit
for a in P.ACTIONS:
    verif("inv- absent sans droit " + a, not P.autorise("inv-x", a) and not P.autorise("inv-x", a, invites={"inv-y"}, enfants=("inv-x",)))
verif("inv- classe", P.classe("inv-x") is None and P.classe("inv-x", invites={"inv-x"}) == "invite")
# 2 : registre abîmé, Infinity, horloge en avance, futur, illisible conservé, registre non JSON jamais réécrit
import json
d2 = T + "/abime"; os.makedirs(d2)
bruts = [{"id": "inv-ok", "nom": "o", "cree": t0, "fin": t0 + 100}, {"id": "inv-sansfin", "cree": t0}, {"id": "inv-txt", "cree": t0, "fin": "demain"},
         "pas un dict", 42, None, {"id": 7, "cree": t0, "fin": t0 + 100}, {"id": "inv-inf", "cree": t0, "fin": float("inf")},
         {"id": "inv-futur", "cree": t0 + 5000, "fin": t0 + 9000}, {"id": "inv-2099", "cree": t0, "fin": t0 + 86400 * 365 * 70}, {"id": "inv-nan", "cree": float("nan"), "fin": t0 + 9}]
json.dump({"version": 1, "profils": bruts, "archives": ["x", 3]}, open(d2 + "/invites.json", "w"))
try:
    act = I.actifs(d2, t0 + 10); plante = False
except Exception as e:
    act = {}; plante = True
verif("seuls les invités sains sont actifs (le 2099 est plafonné à 30 j)", not plante and set(act) == {"inv-ok", "inv-2099"}, set(act))
verif("fin infinie = expirée", not I.est_invite(d2, "inv-inf", t0 + 10))
verif("fin bornée à création + 30 j", I.est_invite(d2, "inv-2099", t0 + 29 * 86400))
verif("2099 plafonné", not I.est_invite(d2, "inv-2099", t0 + 31 * 86400))
verif("création dans le futur = inactive", not I.est_invite(d2, "inv-futur", t0 + 10) and not I.influence(d2, "inv-futur", t0 + 10))
av = I.archiver_expires(d2, t0 + 10)
r = json.load(open(d2 + "/invites.json"))
verif("archivage sans plantage, rien perdu", [x["id"] for x in r["profils"]] == ["inv-ok", "inv-futur", "inv-2099"] and len(r["archives"]) == 2 + len(bruts) - 3
      and {"illisible": "pas un dict", "archive_le": t0 + 10} in r["archives"] and {"illisible": 42, "archive_le": t0 + 10} in r["archives"], len(r["archives"]))
verif("doublon avec entrée illisible ok", I.creer(d2, "inv-nouveau", "N", t0 + 50, t0)[0])
d3 = T + "/casse"; os.makedirs(d3); open(d3 + "/invites.json", "w").write("{pas du json")
verif("registre non JSON : rien d'actif, création refusée, fichier intact", I.actifs(d3, t0) == {} and not I.creer(d3, "inv-zz", "Z", t0 + 9, t0)[0]
      and I.archiver_expires(d3, t0 + 9999) == [] and open(d3 + "/invites.json").read() == "{pas du json")
d4 = T + "/futurclock"; I.creer(d4, "inv-hh", "H", t0 + 86400 * 20, t0)
verif("horloge en avance à la création : fin plafonnée", I.creer(d4, "inv-mm", "M", t0 + 86400 * 31, t0)[0] is False and not I.creer(d4, "inv-pp", "P", float("inf"), t0)[0]
      and not I.creer(d4, "inv-qq", "Q", t0 + 9, float("nan"))[0])
# 5 : verrou + temporaire unique : 8 processus créent chacun un invité, aucun n'est perdu
import subprocess
d5 = T + "/verrou"
code = "import sys; sys.path.insert(0, %r); import invites as I; print(I.creer(%r, 'inv-p' + sys.argv[1], 'P', %r + 999, %r)[0])" % (PILE + "/scripts/lot_foyer", d5, t0, t0)
ps = [subprocess.Popen([sys.executable, "-I", "-c", code, str(i)], stdout=subprocess.PIPE, text=True) for i in range(8)]
verif("8 créations simultanées", all(p.communicate()[0].strip() == "True" for p in ps) and len(json.load(open(d5 + "/invites.json"))["profils"]) == 8)
verif("aucun temporaire laissé", not [f for f in os.listdir(d5) if f.endswith(".tmp")], os.listdir(d5))
# A : recul d'horloge
d6 = T + "/recul"; I.creer(d6, "inv-recul", "R", t0 + 86400, t0)
verif("actif à l'heure", I.est_invite(d6, "inv-recul", t0 + 10))
verif("horloge reculée de 2 h : inactif, PAS archivé", not I.est_invite(d6, "inv-recul", t0 - 7200) and I.archiver_expires(d6, t0 - 7200) == []
      and [x["id"] for x in json.load(open(d6 + "/invites.json"))["profils"]] == ["inv-recul"] and I.archives(d6) == [])
verif("horloge juste : redevient actif", I.est_invite(d6, "inv-recul", t0 + 20))
verif("recul de plus de 24 h = illisible, archivé", I.archiver_expires(d6, t0 - 90000) == ["inv-recul"] and I.archives(d6)[0]["archive_le"] == t0 - 90000)
d7 = T + "/recul2"; I.creer(d7, "inv-rec2", "R", t0 + 100, t0)
verif("fin plafonnée passée pendant l'attente : archivé", I.archiver_expires(d7, t0 + 200) == ["inv-rec2"])
# D : écriture ratée = aucun temporaire
d8 = T + "/ecritureratee"; os.makedirs(d8)
try:
    I._ecrire(d8, {"x": {1, 2}}); leve = False
except TypeError:
    leve = True
verif("écriture ratée : exception et aucun temporaire", leve and os.listdir(d8) == [], os.listdir(d8))
# B : « cert » null partout = source cassée, forme station et forme relais
nulle_s = {"sonarr_quand": N - 60, "sonarr": {"series": [{"id": i, "tmdb": 100 + i, "cert": None} for i in range(5)] + [{"id": 9, "tmdb": 9, "cert": ""}]}}
nulle_r = {"maj": N - 60, "series": [{"tmdb": 100 + i, "cert": None} for i in range(5)]}
for nom, src in (("station", nulle_s), ("relais", nulle_r)):
    verif("cert null partout refusé (%s)" % nom, A.decision(src, 100, N) == (False, "aucune classification non vide dans le relevé") and not A.source_ok(src, N)[0])
verif("une seule classification suffit", A.source_ok(dict(nulle_r, series=nulle_r["series"] + [{"tmdb": 1, "cert": "TV-14"}]), N)[0])
# C : le relais de releve.py, vraie fonction
import importlib.util, io, contextlib
os.environ["FONCTIONS_SORTIE"] = T + "/sortie"
sp = importlib.util.spec_from_file_location("releve", PILE + "/scripts/fonctions/releve.py"); R = importlib.util.module_from_spec(sp); sys.path.insert(0, PILE + "/scripts/fonctions")
sp.loader.exec_module(R)
R.F.SORTIE = T + "/sortie"; R.F._chown = lambda *a, **k: None
out = {"sonarr_quand": N, "sonarr_erreur": None, "sonarr": {"series": [{"tmdb": 5, "cert": "TV-14", "titre": "t"}, {"tmdb": 6, "cert": None}]}}
with contextlib.redirect_stdout(io.StringIO()):
    r_ok = R.relais_classifications(out)
ecrit = json.load(open(T + "/sortie/classifications-series.json"))
verif("relais écrit", r_ok and ecrit == {"maj": N, "series": [{"tmdb": 5, "cert": "TV-14"}, {"tmdb": 6, "cert": None}]}, ecrit)
verif("relais lisible par decision", A.decision(ecrit, 5, N + 60) == (False, "classification 'TV-14'"))
open(T + "/fichier", "w").write("x"); R.F.SORTIE = T + "/fichier"        # le dossier de sortie est un fichier : l'écriture échoue
err = io.StringIO()
try:
    with contextlib.redirect_stderr(err):
        r_ko = R.relais_classifications(out); leve = False
except Exception:
    leve = True
verif("relais en échec : pas d'exception, False, dit sur stderr", not leve and r_ko is False and "échec" in err.getvalue(), err.getvalue())
verif("relais sans séries ou Sonarr en erreur : rien écrit", not R.relais_classifications({"sonarr": {"series": []}}) and not R.relais_classifications(dict(out, sonarr_erreur="X")))
print("%d ok, %d échec(s)" % (ok, ko)); sys.exit(1 if ko else 0)
