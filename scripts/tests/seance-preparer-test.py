#!/usr/bin/env python3
"""Essais hors ligne de scripts/lot_seance/ (profil, preparer, sequence, bandes_annonces) : données fabriquées, aucune TV, aucune box, aucun nom de profil réel.
usage : python3 -I scripts/tests/seance-preparer-test.py   (code 0 = tout passe ; racine déduite de l'emplacement du fichier)"""
import importlib.util, json, math, os, sys, tempfile, time
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")); sys.dont_write_bytecode = True
def charge(n):
    sp = importlib.util.spec_from_file_location(n, R + "/scripts/lot_seance/%s.py" % n); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
PR, P, S, B = charge("profil"), charge("preparer"), charge("sequence"), charge("bandes_annonces")
n = 0
def ok(c, m):
    global n
    n += 1
    if not c: sys.exit("ÉCHEC : " + m)
def cons(f, tv=None, preparation=None, *a, **k):
    """construire avec une liste de contrôle « pret » par défaut ; preparation=0 : sans liste de contrôle."""
    return S.construire(f, tv, {"verdict": "pret"} if preparation is None else (None if preparation == 0 else preparation), *a, **k)
def etat(r, i): return next(x["etat"] for x in r["lignes"] if x["id"] == i)
def phrase(r, i): return next(x["phrase"] for x in r["lignes"] if x["id"] == i)
T0 = time.mktime((2027, 1, 2, 20, 0, 0, 0, 0, -1))
AD = ["adulte1", "adulte2"]
film = {"type": "movie", "tmdb": 11, "profil": "adulte1"}
bon = {"box": lambda: {"joignable": True, "lecture": False}, "tv": lambda: {"etat": "allumee", "sur_la_box": True, "appairee": True, "age": 20},
       "fichier": lambda f: {"present": True, "lisible": True, "compat": {"niveau": "ok", "court": "Lu parfaitement par la box"}},
       "audio": lambda: {"codec": "DTS:X", "format": {"tv_relaie": True, "barre_decode": True, "vu_afficheur": True}},
       "sous_titres": lambda: {"fr": True, "cale": True}, "duree": lambda: 7200}
def prep(f=film, s=bon, **k): return P.preparer(f, s, T0, adultes=k.pop("adultes", AD), **k)
# --- 1 garde profil
for mauvais in ("Enfants", "enfant", "ENFANTS ", "invité", "invite", "Enfänts", None, "", "inconnu", 5):
    ok(not PR.profil_adulte(mauvais, AD), "profil refusé : %r" % (mauvais,))
ok(PR.profil_adulte("Adulte1", AD) and PR.profil_adulte(" adulte2 ", AD), "profil adulte connu (casse, espaces)")
ok(not PR.profil_adulte("adulte1", None) and not PR.profil_adulte("adulte1", []) and not PR.profil_adulte("enfants", ["enfants"]), "sans liste d'adultes = refus, un adulte « enfants » ne passe pas")
r = prep(dict(film, profil="invité"))
ok(etat(r, "profil") == "non" and r["verdict"] == "pas_pret" and not r["pret"], "preparer : invité refusé")
ok(etat(P.preparer({"type": "movie", "tmdb": 11}, bon, T0, adultes=AD), "profil") == "non", "preparer : profil absent refusé")
ok(etat(prep(adultes=None), "profil") == "non", "preparer : sans liste d'adultes refusé")
for mauvais in ("Enfants", "enfant", "invité", None, "inconnu"):
    pl = cons(dict(film, profil=mauvais), adultes=AD)
    ok(not pl["autorise"] and pl["etapes"] == [], "sequence : profil %r refusé" % (mauvais,))
ok(not cons(film)["autorise"], "sequence : sans liste d'adultes refusé")
FE = {"type": "movie", "tmdb": 11, "titre": "Alpha", "genres": ["Action"], "profil": "Enfants"}
cand_e = [{"cle": "movie:%d" % i, "type": "movie", "tmdb_id": i, "titre": "t%d" % i, "genres": ["Action"], "present": True, "chemin_smb": "smb://s/%d" % i} for i in (21, 22, 23)]
ok(B.choisir(FE, cand_e, {"age_public": 30}, 4, 1, AD)["bandes"] == [] and len(B.choisir(dict(FE, profil="adulte1"), cand_e, {"age_public": 30}, 4, 1, AD)["bandes"]) == 3, "bandes : Enfants = 0 bande, adulte = 3")
# --- preparer (sondes, honnêteté)
r = prep(bandes=[{"duree_s": 120}] * 3)
ok(r["pret"] and r["verdict"] == "pret" and r["resume"] == "Prêt, avec 1 point à regarder.", "tout ok sauf la barre : %s" % r["resume"])
ok(etat(r, "barre") == "non_mesure", "la barre n'est jamais « ok »")
ok(all(set(x) == {"id", "etat", "phrase"} and x["phrase"] for x in r["lignes"]), "forme des lignes")
ok("Fin vers 22 h 07" in phrase(r, "fin") and "3 bandes-annonces" in phrase(r, "fin"), "heure de fin : " + phrase(r, "fin"))   # 5 + 360 + 7200 s
r = prep(s={})
ok(all(etat(r, i) == "non_mesure" for i in ("box", "tv", "fichier", "audio", "sous_titres", "calage", "fin")), "sans sonde : non mesuré")
def plante(): raise OSError("réseau")
ok(etat(prep(s=dict(bon, box=plante)), "box") == "non_mesure", "sonde qui plante")
appels = []
def type_err(): appels.append(1); raise TypeError("interne")
ok(etat(prep(s=dict(bon, box=type_err)), "box") == "non_mesure" and len(appels) == 1, "sonde TypeError appelée une seule fois : %d" % len(appels))
ok(etat(prep(s=dict(bon, tv=lambda: {"etat": "allumee", "age": 9999})), "tv") == "non_mesure", "TV vieille")
ok(etat(prep(s=dict(bon, tv=lambda: {"etat": "allumee", "age": float("nan")})), "tv") == "non_mesure", "TV NaN")
ok(etat(prep(s=dict(bon, tv=lambda: {"etat": "allumee", "sur_la_box": True, "t": T0 - 10})), "tv") == "ok", "etat.json brut (t)")
ok(etat(prep(s=dict(bon, tv=lambda: {"etat": "allumee", "sur_la_box": True, "t": T0 - 4000})), "tv") == "non_mesure", "etat.json brut vieux")
ok(etat(prep(s=dict(bon, duree=lambda: float("nan"))), "fin") == "non_mesure", "durée NaN")
ok(etat(prep(s=dict(bon, tv=lambda: {"etat": "veille", "age": 5})), "tv") == "attention", "TV en veille")
r = prep(s=dict(bon, box=lambda: {"joignable": False}))
ok(not r["pret"] and etat(r, "box") == "non" and r["resume"].startswith("Pas prêt"), "box absente")
ok(etat(prep(s=dict(bon, box=lambda: {"joignable": True, "lecture": True})), "box") == "attention", "box occupée")
ok(etat(prep(s=dict(bon, fichier=lambda: {"present": False})), "fichier") == "non", "fichier absent")
ok(etat(prep(s=dict(bon, fichier=lambda: {"present": True, "lisible": True, "compat": {"niveau": "non", "court": "Pas lisible par la box"}})), "fichier") == "non", "AV1")
ok(etat(prep(s=dict(bon, audio=lambda: {"codec": "DTS:X", "format": {"tv_relaie": True, "barre_decode": "a_verifier"}})), "audio") == "attention", "audio à vérifier")
ok(etat(prep(s=dict(bon, audio=lambda: {"codec": "X", "format": {"tv_relaie": True, "barre_decode": False}})), "audio") == "non", "barre ne décode pas")
ok(etat(prep(s=dict(bon, sous_titres=lambda: {"fr": True})), "calage") == "non_mesure", "calage inconnu")
ok(etat(prep(s=dict(bon, sous_titres=lambda: {"fr": True, "cale": False})), "calage") == "attention", "mal calés")
ok(etat(prep(s=dict(bon, sous_titres=lambda: {"fr": False})), "sous_titres") == "attention", "pas de fr")
# --- 10 « prêt » interdit si box, TV ou fichier non mesuré ; note info gardée
for k in ("box", "tv", "fichier"):
    r = prep(s={x: y for x, y in bon.items() if x != k})
    ok(r["verdict"] == "a_verifier" and not r["pret"] and r["resume"].startswith("À vérifier") and "Prêt" not in r["resume"], "%s non mesuré -> à vérifier : %s" % (k, r["resume"]))
ok(prep(s={x: y for x, y in bon.items() if x not in ("audio", "sous_titres")})["verdict"] == "pret", "audio et sous-titres non mesurés : pas bloquant")
inf = {"niveau": "info", "notes": ["Débit élevé (55 Mb/s) : démarrage un peu plus lent en streaming"], "court": "Lu par la box (détail ci-dessous)"}
ok("Débit élevé" in phrase(prep(s=dict(bon, fichier=lambda: {"present": True, "lisible": True, "compat": inf})), "fichier") and etat(prep(s=dict(bon, fichier=lambda: {"present": True, "lisible": True, "compat": inf})), "fichier") == "ok", "note de compatibilité info gardée")
# --- 9 heure de fin : intro, annonce, ouverture seulement s'il y a des bandes, reprise
def fin(**k): return phrase(prep(**k), "fin")
ok("22 h 00" in fin(), "sans bande ni intro : 20:00 + film 2 h = Fin vers 22 h 00 : " + fin())
ok("22 h 02" in fin(bandes=[{"duree_s": 60}]) or "22 h 03" in fin(bandes=[{"duree_s": 60}]), "ouverture comptée avec une bande : " + fin(bandes=[{"duree_s": 60}]))
sans, avec = fin(intro="intro_dtsx"), fin()
ok("22 h 00" in avec and "22 h 01" in sans and "l'intro" in sans, "annonce 6 s + intro DTS:X 50 s comptées (sans bande : pas d'ouverture) : " + sans)
ok("21 h 00" in fin(reprise=3600), "reprise à 1 h : fin une heure plus tôt : " + fin(reprise=3600))
ok("reprise à 60 min" in fin(reprise=3600), "la reprise est dite")
for mauvaise in (7200, 9000, -1, float("nan"), "x"):
    ok(etat(prep(reprise=mauvaise), "fin") == "non_mesure", "reprise %r : heure de fin non mesurée" % (mauvaise,))
# --- sequence : plan, gardes
pl = cons(film, {"etat": "veille"}, duree_s=7200, adultes=AD)
ok(pl["autorise"] and [e["id"] for e in pl["etapes"]] == ["allumer", "profil_image", "lancer", "programmer_extinction"], "étapes")
ok(pl["etapes"][0]["ticket"] == {"cmd": "allumer", "attendre": True} and pl["etapes"][0]["a_faire"], "ticket allumer")
ok(pl["etapes"][3]["ticket"] == {"cmd": "programmer", "fin_lecture": True} and pl["etapes"][3]["condition"] == "film_atteint" and pl["etapes"][3]["apres"] == ["lancer"], "extinction à film atteint")
ok(pl["etapes"][3]["repli"] == {"cmd": "programmer", "minutes": 130}, "repli minutes")
# --- 3 repli borné à 240 minutes
long_ = cons(film, duree_s=235 * 60, adultes=AD)["etapes"][3]
ok(long_["repli"] is None and "240" in long_["repli_note"], "film de 235 min + marge : pas de repli, dit : %s" % long_["repli_note"])
ok(cons(film, duree_s=230 * 60, adultes=AD)["etapes"][3]["repli"] == {"cmd": "programmer", "minutes": 240}, "230 min + 10 = 240 : repli permis")
ok(cons(film, adultes=AD)["etapes"][3]["repli"] is None and cons(film, duree_s=float("nan"), adultes=AD)["etapes"][3]["repli_note"], "durée inconnue ou NaN : pas de repli")
ok(not cons(film, {"etat": "allumee"}, adultes=AD)["etapes"][0]["a_faire"], "TV déjà allumée")
ok(not cons(dict(film, type="episode"), adultes=AD)["autorise"], "épisode refusé")
ok(not cons(film, preparation={"verdict": "pas_pret", "resume": "Pas prêt : box"}, adultes=AD)["autorise"], "préparation pas prête")
pa = cons(film, preparation={"verdict": "a_verifier", "resume": "À vérifier : box"}, adultes=AD)
ok(pa["autorise"] and pa["avertissement"] == "À vérifier : box", "à vérifier : permis mais averti")
# --- finition 1 : verdict en liste blanche
for v in (None, "", "inconnu", "pas_pret", "PRET", True, ["pret"]):
    ok(not cons(film, None, {"verdict": v}, adultes=AD)["autorise"], "verdict %r refusé" % (v,))
ok(not cons(film, None, 0, adultes=AD)["autorise"] and not cons(film, None, {"pret": True}, adultes=AD)["autorise"] and not cons(film, None, "pret", adultes=AD)["autorise"], "liste de contrôle absente ou sans verdict = refus")
ok(cons(film, None, {"verdict": "pret"}, adultes=AD)["autorise"] and cons(film, None, {"verdict": "a_verifier"}, adultes=AD)["autorise"], "pret et a_verifier passent")
# --- finition 5 : repli et reprise
rp = cons(film, duree_s=7200, reprise_s=3600, adultes=AD)["etapes"][3]
ok(rp["repli"] == {"cmd": "programmer", "minutes": 70}, "repli avec reprise à 1 h : 60 min restantes + 10 : %s" % rp["repli"])
ok(cons(film, duree_s=7201, reprise_s=1, adultes=AD)["etapes"][3]["repli"]["minutes"] == 130, "arrondi vers le haut : 7200 s restantes + marge")
ok(cons(film, duree_s=7230, adultes=AD)["etapes"][3]["repli"]["minutes"] == 131, "jamais avant la fin (121 min + 10)")
for mauvais in (7200, 9000, -5, float("nan"), "x", True):
    rp = cons(film, duree_s=7200, reprise_s=mauvais, adultes=AD)["etapes"][3]
    ok(rp["repli"] is None and rp["repli_note"], "reprise %r : pas de repli, dit" % (mauvais,))
ok(cons(film, duree_s=15000, reprise_s=3000, adultes=AD)["etapes"][3]["repli"] == {"cmd": "programmer", "minutes": 210}, "reprise rend le repli possible")
# --- executer : geste, exécuteurs, profil
ok("Geste" in S.executer(pl, adultes=AD)["message"], "sans geste")
ok("non branchée" in S.executer(pl, {"confirme": True}, adultes=AD)["message"], "sans exécuteurs")
ok(S.executer(pl, {"confirme": "oui"}, {"x": 1}, adultes=AD)["ok"] is False, "geste non booléen")
ok(S.executer(pl, {"confirme": True}, {"x": 1})["ok"] is False, "sans liste d'adultes")
ok(not S.executer(dict(pl, profil="Enfants"), {"confirme": True}, {"ticket_tvlg": lambda e: True}, adultes=AD)["ok"], "Enfants à l'exécution")
# --- 2 condition
vu = []
ex = {"ticket_tvlg": lambda e: vu.append(e["id"]) or True, "lecture_box": lambda e: vu.append(e["id"]) or True, "commande_station": lambda e: vu.append(e["id"]) or True}
r = S.executer(pl, {"confirme": True}, ex, adultes=AD)
ok(r["termine"] is False and r["extinction_programmee"] is False and "PAS ENCORE" in r["message"], "sans condition : ni terminé ni extinction programmée, dit")
ok(r["ok"] and vu == ["allumer", "lancer"] and r["en_attente"] == ["programmer_extinction"] and ("profil_image", "ignoree") in r["faites"], "sans condition injectée : extinction en attente, profil ignoré : %s %s" % (vu, r))
del vu[:]
r = S.executer(pl, {"confirme": True}, ex, {"film_atteint": lambda: False}, adultes=AD)
ok("programmer_extinction" not in vu and r["en_attente"] == ["programmer_extinction"], "condition fausse : l'extinction ne part pas")
del vu[:]
r = S.executer(pl, {"confirme": True}, ex, {"film_atteint": plante}, adultes=AD)
ok("programmer_extinction" not in vu, "condition qui plante = fausse")
del vu[:]
r = S.executer(pl, {"confirme": True}, ex, {"film_atteint": lambda: True, "tv_allumee_sur_hdmi4_sans_lecture": lambda: True}, adultes=AD)
ok(vu == ["allumer", "profil_image", "lancer", "programmer_extinction"] and not r["en_attente"], "conditions vraies : tout part dans l'ordre : %s" % vu)
ok(r["termine"] and r["extinction_programmee"], "tout fait : terminé et extinction programmée")
del vu[:]
r = S.executer(pl, {"confirme": True}, ex, {"film_atteint": lambda: True, "film_joue": lambda: True}, adultes=AD)
ok("lancer" not in vu and "programmer_extinction" in vu and ("lancer", "deja") in r["faites"] and r["extinction_programmee"], "le film joue déjà : « lancer » jamais rejoué, même sans deja : %s" % vu)
del vu[:]
r = S.executer(pl, {"confirme": True}, ex, {"film_atteint": lambda: True, "film_joue": plante}, adultes=AD)
ok("lancer" in vu, "état de lecture muet : lancer part (première exécution)")
del vu[:]
r = S.executer(pl, {"confirme": True}, ex, {"film_atteint": lambda: True}, deja=["allumer", "lancer"], adultes=AD)
ok(vu == ["programmer_extinction"], "reprise : seule l'extinction part : %s" % vu)
def sans_lancer(e): return False if e["id"] == "lancer" else True
ok(S.executer(pl, {"confirme": True}, {"ticket_tvlg": lambda e: True, "lecture_box": lambda e: False}, {"film_atteint": lambda: True}, adultes=AD)["ok"] is False, "échec du lancement : arrêt")
pd = dict(pl, etapes=[dict(e, a_faire=True) for e in pl["etapes"]])
pd["etapes"][2] = dict(pd["etapes"][2], condition="x")          # « lancer » en attente : l'extinction qui dépend de lui attend aussi
del vu[:]
r = S.executer(pd, {"confirme": True}, ex, {"film_atteint": lambda: True}, adultes=AD)
ok(r["en_attente"] == ["lancer", "programmer_extinction"] and "programmer_extinction" not in vu, "dépendance : pas d'extinction si « lancer » n'a pas eu lieu")
# --- bandes-annonces
def c(cle, tmdb, titre, genres, **k):
    return dict({"cle": cle, "type": "movie", "tmdb_id": tmdb, "titre": titre, "genres": genres, "present": True, "chemin_smb": "smb://s/%s.mkv" % tmdb, "hdr": "SDR", "score": 40}, **k)
F = {"type": "movie", "tmdb": 11, "titre": "Alpha", "genres": ["Science-Fiction", "Action"], "saga": 5, "profil": "adulte1"}
pool = [c("movie:11", 11, "Alpha", ["Science-Fiction"]), c("movie:12", 12, "Alpha 2", ["Science-Fiction"], saga=5),
        c("movie:13", 13, "Comédie", ["Comédie"]), c("movie:14", 14, "Action", ["Action"], hdr="HDR10"), c("movie:15", 15, "SF ancienne", ["Science-Fiction"]),
        c("movie:16", 16, "Horreur", ["Horreur"]), c("movie:17", 17, "Absente", ["Action"], present=False), c("movie:18", 18, "Suivie", ["Drame"]),
        c("movie:19", 19, "Gore SF", ["Science-Fiction", "Horreur"])]
ctx = {"liste_suivi": ["movie:18"], "recentes": ["movie:15"], "gouts": {"genres": {"Action": 60}}, "hebdo": pool[2:4], "age_public": 18}
def ch(*a, **k): return B.choisir(*a, adultes=AD, **k)
def ids(r): return [x["tmdb_id"] for x in r["bandes"]]
r = ch(F, pool, ctx, 4, graine=1)
ok(r["ecartees"].get("movie:15") == "vue récemment" and 11 not in ids(r) and 15 not in ids(r) and 17 not in ids(r), "film lancé, récente, absente exclus : %s" % ids(r))
ok(2 <= len(ids(r)) <= 4 and not r["repli"] and 12 in ids(r), "2 à 4, saga retenue : %s" % ids(r))
ok(ids(r) == ids(ch(F, pool, ctx, 4, graine=1)), "graine fixe reproductible")
ok(all(r["raisons"][k] for k in r["raisons"]), "raisons données")
ok(r["bandes"][-1].get("hdr") != "SDR" or all(b.get("hdr") == "SDR" for b in r["bandes"]), "SDR d'abord")
ok(18 in ids(ch(F, pool, ctx, 4, graine=2)), "liste de suivi retenue")
e = ch(F, pool, dict(ctx, age_public=12), 4, graine=1)
ok(16 not in ids(e) and 19 not in ids(e) and e["ecartees"]["movie:16"].startswith("pas adaptée"), "genres sensibles écartés à 12 ans")
ok(B.age_ok({"genres": ["Horreur"], "age_min": 12}, 12) and not B.age_ok({"genres": [], "age_min": 16}, 12) and not B.age_ok({"genres": []}, 8), "règles d'âge")
# 5 âge inconnu : prudent
for inconnu in (None, float("nan"), "?"):
    e = ch(F, pool, dict(ctx, age_public=inconnu), 6, graine=1)
    ok(16 not in ids(e) and 19 not in ids(e), "âge inconnu %r : genres sensibles écartés : %s" % (inconnu, ids(e)))
x20 = ch(F, pool + [c("movie:20", 20, "x", ["Science-Fiction", "Horreur"], age_min=12)], dict(ctx, age_public=None), 6, graine=1)
ok(16 not in ids(x20) and 20 in ids(x20), "âge inconnu : une bande 12+ déclarée passe, la sensible sans âge non")
# 4 repli filtré comme le reste
heb = [c("movie:11", 11, "Alpha", ["Science-Fiction"]), c("movie:30", 30, "Récente", ["Drame"]), c("movie:31", 31, "Gore", ["Horreur"]),
       c("movie:32", 32, "Absente", ["Drame"], present=False), c("movie:33", 33, "Bonne", ["Drame"]), c("movie:34", 34, "Sans chemin", ["Drame"], chemin_smb="")]
rp = ch(F, pool[:1], dict(ctx, recentes=["movie:30"], hebdo=heb, age_public=None), 4, graine=1)
ok(rp["repli"] and ids(rp) == [33], "repli : film lancé, récente, âge, absente, sans chemin filtrés : %s" % ids(rp))
ok(ch(F, [], dict(ctx, hebdo=[heb[2]], age_public=None), 4, graine=1)["bandes"] == [], "zéro bande plutôt qu'une bande inadaptée")
# 7 identifiants : type:tmdb
serie = c("tv:11", 11, "Série onze", ["Science-Fiction"], type="tv")
ok(11 in ids(ch(F, pool + [serie], ctx, 6, graine=1)), "la série 11 n'est pas le film 11")
ok(not B.est_le_film(serie, F) and B.est_le_film(pool[0], F), "est_le_film compare type:tmdb")
e = ch(F, pool + [serie], dict(ctx, recentes=["movie:11"]), 6, graine=1)
ok(any(x["type"] == "tv" for x in e["bandes"]), "récente movie:11 n'écarte pas tv:11")
ok(B.cles({"type": "movie", "tmdb_id": 7}) == {"movie:7"} and "7" not in B.cles({"type": "tv", "tmdb_id": 7, "cle": "tv:7"}), "pas d'identifiant nu")
# 8 film sans genre
F0 = {"type": "movie", "tmdb": 99, "titre": "Sans genre", "genres": [], "profil": "adulte1"}
r0 = ch(F0, pool, dict(ctx, hebdo=[]), 4, graine=1)
ok(not r0["repli"] and len(ids(r0)) == 4 and 18 in ids(r0), "film sans genre : candidates classées (liste) avant repli : %s" % ids(r0))
# finition 3 : film sensible, bandes valides non assorties plutôt que zéro
FH = {"type": "movie", "tmdb": 77, "titre": "Frayeur", "genres": ["Horreur"], "profil": "adulte1"}
calmes = [c("movie:4%d" % i, 40 + i, "Calme %d" % i, ["Drame"]) for i in range(3)]
rh = ch(FH, calmes, dict(ctx, hebdo=[], age_public=18), 4, graine=1)
ok(len(ids(rh)) == 3 and not rh["repli"], "film d'horreur, bandes non assorties : proposées plutôt que zéro : %s" % ids(rh))
ok(ch(FH, calmes, dict(ctx, hebdo=[calmes[0]], age_public=18), 4, graine=1)["repli"], "repli hebdomadaire valable préféré")
ok(ch(FH, [], dict(ctx, hebdo=[], age_public=18), 4, graine=1)["bandes"] == [], "rien de valable : zéro")
# 6 nombre : 1 à 6
ok(len(ch(F, pool, ctx, 99, graine=1)["bandes"]) <= 6 and len(ch(F0, pool, dict(ctx, hebdo=[]), 99, graine=1)["bandes"]) == 6, "plafond 6 (réglage de l'add-on)")
ok(len(ch(F0, pool, dict(ctx, hebdo=[]), 5, graine=1)["bandes"]) == 5, "5 bandes si demandé")
ok(len(ch(F0, pool, dict(ctx, hebdo=[]), 0, graine=1)["bandes"]) == 1 and len(ch(F0, pool, dict(ctx, hebdo=[]), None, graine=1)["bandes"]) == 4, "plancher 1, défaut 4")
# présence : `existe` injectée
sans_present = [dict(x, present=None) for x in pool]
ok(ch(F, sans_present, dict(ctx, hebdo=[]), 4, graine=1)["bandes"] == [] or ch(F, sans_present, dict(ctx, hebdo=[]), 4, graine=1)["repli"], "présence non vérifiée = absente")
ok(len(ids(ch(F, sans_present, dict(ctx, existe=lambda x: True), 4, graine=1))) >= 2, "présence vérifiée par la fonction injectée")
# données au format réel
rr = ch(F, pool, {"liste_suivi": [{"type": "movie", "tmdb": 18}], "gouts": {"genres": [["Action", 16], ["Drame", 16]], "sagas": 15}, "hebdo": [], "age_public": 18}, 4, graine=3)
ok(18 in ids(rr), "ma-liste au format réel")
with tempfile.TemporaryDirectory(prefix="seance-ess-") as T:
    for sem, its in (("2026-S51", ["a", "b"]), ("2026-S52", ["b", "c"])):
        os.makedirs(T + "/" + sem)
        json.dump({"items": [{"cle": "movie:" + i, "type": "movie", "tmdb_id": 1, "titre": i, "fichier": i + ".mkv", "chemin_smb": "smb://x/" + i} for i in its]}, open(T + "/%s/seance.json" % sem, "w"))
        for i in its[:1] if sem == "2026-S51" else its: open(T + "/%s/%s.mkv" % (sem, i), "w").close()
    open(T + "/2026-S50", "w").close()
    cs = B.candidats_station(T)
    ok(sorted(x["cle"] for x in cs) == ["movie:a", "movie:b", "movie:c"], "candidats : une fois chacun, fichier présent seulement : %s" % [x["cle"] for x in cs])
    ok(B.candidats_station(T + "/absent") == [], "dossier absent")
print("OK : %d vérifications" % n)
