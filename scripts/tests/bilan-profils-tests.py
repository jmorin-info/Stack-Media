#!/usr/bin/env python3
"""bilan-profils-tests.py (chantier bilan-profils-20261224) : bilan du matin et notifications par profil du foyer, hors ligne.

Couvre : à qui revient un titre (demandeur, série en cours, liste, repli sur l'administrateur) ; le bilan de chaque profil adulte (l'essentiel
en tête, « Ce soir », ligne Foyer, santé et points réservés à l'administrateur, 10 lignes au plus, aucun mot d'outil) ; rien pour un profil
enfant ; les points déjà signalés (mémoire) ; le défaut du 24/12 (« budgets des indexeurs » dit « À regarder ») ; une source absente ne casse
rien ; le plan d'envoi (sujet commun gardé tant que personne n'a changé d'abonnement, interrupteur) ; « Ta semaine » (dimanche) ;
« Disponible » adressé au demandeur (nuit_calme.sujet_demande) ; « nouvel épisode » adressé (lib_commun.ntfy, faux serveur ntfy local) ;
les pannes qui restent sur le sujet commun ; et le rejeu des journées réelles des 22, 23 et 24/12/2026 figées dans
plan/tests/bilan-profils-20261224/ (absentes d'une copie publique : ces vérifications sont alors sautées).
Aucun envoi réel, aucune lecture de la station : faux serveur ntfy local, dossier temporaire, faux jeton.
Lancer : python3 -I scripts/tests/bilan-profils-tests.py
"""
import base64, copy, datetime, http.server, importlib.util, json, os, re, sys, tempfile, threading, time, urllib.parse

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
PILE = os.path.dirname(SCRIPTS)
sys.path.insert(0, SCRIPTS)
for v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "BILAN_PROFILS", "BILAN_PROFILS_ETAT", "FOYER_DEMANDES_PAR"):
    os.environ.pop(v, None)
tmp = tempfile.mkdtemp(prefix="bilan-profils-")
os.environ["BILAN_MATIN_ETAT"] = tmp + "/etat"
import lib_commun as lc   # noqa: E402
import nuit_calme as nc   # noqa: E402

N, ECHECS = [0], []


def verifier(nom, ok):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom)
    if not ok:
        ECHECS.append(nom)


sys.argv = [os.path.join(SCRIPTS, "bilan-matin.py")]      # la garde des essais regarde sys.argv[0]
spec = importlib.util.spec_from_file_location("bilan_matin", SCRIPTS + "/bilan-matin.py")
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)
# hors ligne : toute lecture de la station par le bilan serait une erreur du test
B.collecter = None
lc.foyer_lire = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("lecture de la page interdite dans ce test"))
OUTILS = re.compile(r"Radarr|Sonarr|Bazarr|Prowlarr|AllDebrid|Kodi|systemd|\.service|journalctl|python|ntfy|/srv/|/var/|plan/|scripts/|media-|--\w", re.I)
ETAT = {"actif": True, "commun": "media", "admin": "parent",
        "profils": {"parent": {"sujet": "media-parent", "abonne": False}, "camille": {"sujet": "media-camille", "abonne": False}}}
SUJETS = {"media-parent": "parent", "media-camille": "camille"}

# ------------------------------------------------------------------ 1. à qui revient un titre
FOYER = {"profils": [{"id": "parent", "nom": "Parent", "enfant": False}, {"id": "camille", "nom": "Camille", "enfant": False},
                     {"id": "enfants", "nom": "Enfants", "enfant": True}],
         "demandes": [{"type": "movie", "tmdb": 10, "titre": "Premier Contact", "annee": 2016, "par": None},
                      {"type": "movie", "tmdb": 11, "titre": "Le Mariage de mon meilleur ami", "annee": 1997, "par": "camille"},
                      {"type": "movie", "tmdb": 12, "titre": "Loulou", "annee": 2013, "par": "enfants"},
                      {"type": "tv", "tmdb": 90001, "titre": "Série exemple", "annee": 2005, "par": None},
                      {"type": "tv", "tmdb": 20, "titre": "Nocturne", "annee": 2026, "par": None},
                      {"type": "tv", "tmdb": 21, "titre": "Harry Potter", "annee": 2026, "par": None}],
         "suivis": {"parent": {"reprendre": [{"type": "tv", "tmdb": 20, "titre": "Nocturne"}],
                               "liste": [{"type": "tv", "tmdb": 21, "titre": "Harry Potter", "date": "2026-12-25", "code": "encours"},
                                         {"type": "tv", "tmdb": 30, "titre": "Aquaman (2026)", "date": "2026-12-24", "code": "bientot"}]},
                    "camille": {"reprendre": [{"type": "tv", "tmdb": 90001, "titre": "Série exemple"}], "liste": []}}, "erreurs": []}
D = lc.foyer_destinataires
verifier("demande sans demandeur connu (d'avant les profils) -> l'administrateur", D(FOYER, "movie", 10) == ["parent"])
verifier("demande faite par Camille -> Camille seule", D(FOYER, "movie", 11) == ["camille"])
verifier("demande d'un profil enfant -> l'administrateur (aucun bilan pour un enfant)", D(FOYER, "movie", 12) == ["parent"])
verifier("série en cours chez Camille (demandée avant les profils) -> Camille, pas Parent", D(FOYER, "tv", 90001) == ["camille"])
verifier("série reconnue par son nom quand le TMDb manque", D(FOYER, "tv", None, "Série exemple (2005)") == ["camille"])
verifier("titre que personne ne suit ni n'a demandé -> personne (ligne Foyer seulement)", D(FOYER, "tv", 999, "Lost") == [])
verifier("foyer illisible -> personne, sans erreur", D(None, "tv", 90001) == [] and D({}, "movie", 10) == [])

# ------------------------------------------------------------------ 2. bilan de chaque profil (faits fabriqués : jeudi 24/12 07:30)
FIN = datetime.datetime(2026, 12, 24, 7, 30).timestamp()
T = lambda h: FIN - 86400 + h * 3600


def faits(**k):
    d = {"debut": FIN - 86400, "fin": FIN, "erreurs": [], "memoire": {},
         "messages": [{"time": T(3), "topic": "media", "title": "Disponible", "message": "Premier Contact (2016) est disponible. Tu peux le regarder sur la TV ou sur ton téléphone. Rien à faire.", "tags": ["white_check_mark"]},
                      {"time": T(4), "topic": "media-camille", "title": "Disponible", "message": "Un film inconnu (2001) est disponible.", "tags": []},
                      {"time": T(5), "topic": "media-nuit", "title": "Santé des fichiers : 11 nouveaux", "message": "Sous-titres FR manquants : 11", "tags": ["à voir"]},
                      {"time": T(6), "topic": "media", "title": "La séance de la semaine est prête", "message": "• Dune", "tags": []},
                      {"time": T(0.01), "topic": "media", "title": "Bilan du matin : 1 point à regarder", "message": "Arrivé : …", "tags": []}],
         "arr": {"films": [(1, "Arrival"), (2, "My Best Friend's Wedding"), (3, "Un film de la nuit")], "films_ameliores": [(7, "Dune")],
                 "episodes": {(5, 23, "Série exemple"): {501}, (6, 1, "Nocturne"): {601, 602}, (8, 4, "Lost"): set(range(800, 820))},
                 "episodes_ameliores": {(9, 2, "Game of Thrones"): {7, 8}},
                 "tmdb": {"movie": {1: 10, 2: 11, 3: 99}, "tv": {5: 90001, 6: 20, 8: 4607}}, "numeros": {5: [(23, 7)], 6: [(1, 9), (1, 10)]}},
         "langue": {"faits": [], "annules": [], "a_part": [], "tuile": {}},
         "calendrier": [{"type": "tv", "tmdb": 21, "titre": "Harry Potter", "quand": FIN + 6.5 * 3600, "s": 1, "e": 1},
                        {"type": "tv", "tmdb": 21, "titre": "Harry Potter", "quand": FIN + 7.5 * 3600, "s": 1, "e": 2},
                        {"type": "tv", "tmdb": 90001, "titre": "Série exemple", "quand": FIN + 3 * 86400, "s": 23, "e": 8},
                        {"type": "tv", "tmdb": 4607, "titre": "Lost", "quand": FIN + 5 * 3600, "s": 4, "e": 14}],
         "foyer": copy.deepcopy(FOYER),
         "sante": {"tests": (18, 0, []), "sauvegarde_age_h": 3.0, "test_sauvegarde": "ok", "restaurations": [(FIN - 3600, True)],
                   "pool": (26, 9000.0), "trident": (95, 1143.0), "unites_ko": [], "disques_veille": None, "preuve": None, "garde_espace": None,
                   "controle": {"controles": [{"nom": "Conteneurs", "ok": True, "detail": "19 en marche", "grave": True},
                                              {"nom": "Budgets des indexeurs (24 h)", "ok": False, "grave": True, "detail": "pire heure : C411 302 req"}]}}}
    d.update(k)
    return d


bj = B.composer_profil(faits(), "parent", "parent", SUJETS)
bh = B.composer_profil(faits(), "camille", "parent", SUJETS)
print("--- Parent ---\n%s\n%s\n--- Camille ---\n%s\n%s\n---" % (bj["titre"], bj["texte"], bh["titre"], bh["texte"]))
tj, th = bj["texte"], bh["texte"]
verifier("Parent : la première ligne dit l'essentiel (« 2 nouveautés pour toi, rien à faire. »)", tj.splitlines()[0] == "2 nouveautés pour toi, rien à faire.")
verifier("Parent : sa demande d'avant les profils est à lui ; la demande de Camille ne l'est pas", "Ta demande est arrivée : Premier Contact (2016)." in tj and "Mariage" not in tj.split("Foyer")[0])
verifier("Parent : nouveaux épisodes de la série qu'il a en cours, pas ceux de Série exemple", "Nouveaux épisodes de tes séries : Nocturne (saison 1, épisodes 9 et 10)." in tj and "Série exemple" not in tj.split("Foyer")[0])
verifier("Parent : « Ce soir » (épisodes attendus de sa liste, sortie prévue, séance de la semaine)",
         "Ce soir : Harry Potter (saison 1, épisodes 1 et 2, attendu vers 14 h) ; Aquaman (sortie prévue aujourd'hui) ; la séance de la semaine est prête." in tj)
verifier("« Ce soir » ne dit pas un épisode que personne ne suit (Lost)", "Lost (saison" not in tj and "Lost (saison" not in th)
verifier("Camille : 3 nouveautés (ses deux demandes, son épisode), rien à faire", th.splitlines()[0] == "3 nouveautés pour toi, rien à faire." and bh["titre"] == "Bilan du matin : 3 nouveautés pour toi")
verifier("Camille : sa demande (nom de la page) et le « Disponible » publié sur son sujet", "Tes demandes sont arrivées : Un film inconnu (2001) et Le Mariage de mon meilleur ami." in th)
verifier("Camille : un seul nouvel épisode, dit simplement", "Nouvel épisode : Série exemple (saison 23, épisode 7)." in th)
verifier("Camille : ni santé, ni point à regarder, ni point sans urgence", not re.search(r"Santé|À regarder|À voir|Déjà signalé|Aussi|fichiers à vérifier|quota", th))
verifier("Camille : la séance de la semaine dans « Ce soir », pas l'épisode de Parent", "Ce soir : la séance de la semaine est prête." in th)
verifier("ligne Foyer courte, pour les deux, sans redire ce qui est déjà dit au profil",
         re.search(r"Foyer : 3 films( \([^)]*\))? et 23 épisodes( \([^)]*\))? arrivés", tj) and re.search(r"Foyer : 3 films( \([^)]*\))? et 23 épisodes( \([^)]*\))? arrivés", th) and "1 film et 2 épisodes remplacés par une meilleure version" in th
         and "Nocturne" not in tj.split("Foyer : ")[1].splitlines()[0])
verifier("administrateur : santé en une ligne quand tout va bien", "Santé : tout va bien (tests, sauvegarde, disques)." in tj)
verifier("défaut du 24/12 corrigé : « budgets des indexeurs » n'est plus « À regarder » (dit une fois, sans urgence, en mots simples)",
         "À regarder" not in tj and "recherches automatiques ont dépassé leur quota hier (rien à faire)" in tj and "budgets" not in tj.lower() and bj["categorie"] == "nuit")
verifier("même correction dans le bilan unique (interrupteur) : pas d'action pour un contrôle non urgent", "budgets" not in B.composer(faits())["texte"].lower())
verifier("le bilan de la veille n'est jamais repris dans celui du jour", "Bilan du matin" not in tj and lc.ligne_bilan("Bilan du matin : 1 point à regarder", "x") is None)
verifier("lignes sans intérêt supprimées (compte des messages, conteneurs, avancement technique)", not re.search(r"repris ici|conteneurs|prouvés au mieux|VF \+ VO|pool \d", tj))
for nom, b in (("Parent", bj), ("Camille", bh)):
    verifier("%s : 10 lignes au plus, aucun mot d'outil, aucun émoji" % nom, len(b["texte"].splitlines()) <= 10 and not OUTILS.search(b["texte"] + b["titre"])
             and not any(ord(c) >= 0x2190 and c not in "…•" for c in b["texte"] + b["titre"]))
verifier("titres reconnus par la politique : sur le téléphone, sans son", all(lc.regle_de(b["titre"])[0] == "bilan" and lc.regle_de(b["titre"])[2] == "discret" for b in (bj, bh)))
verifier("chiffres du jour gardés pour « Ta semaine »", bh["chiffres"] == {"nouveautes": 3, "demandes": 2, "episodes": 1, "foyer_films": 3, "foyer_episodes": 23})

# « Me prévenir » : le début d'une série de sa liste
f2 = faits()
f2["arr"]["episodes"][(40, 1, "Harry Potter")] = {4001, 4002}
f2["arr"]["tmdb"]["tv"][40] = 21
f2["arr"]["numeros"][40] = [(1, 1), (1, 2)]
f2["calendrier"] = []
t2 = B.composer_profil(f2, "parent", "parent", SUJETS)["texte"]
verifier("« Me prévenir » : le début d'une série de sa liste est dit à part", "Tu voulais être prévenu : Harry Potter (le début de la série), c'est arrivé." in t2)

# ------------------------------------------------------------------ 3. points à regarder, mémoire des points déjà dits
f3 = faits(sante=dict(faits()["sante"], tests=(18, 2, ["vus", "notes"])))
b1 = B.composer_profil(f3, "parent", "parent", SUJETS)
verifier("un vrai point : titre « 1 point à regarder », l'action juste après la phrase d'ouverture, bouton vers la page d'accueil",
         b1["titre"] == "Bilan du matin : 1 point à regarder" and b1["texte"].splitlines()[1].startswith("À regarder : tests en rouge")
         and b1["texte"].splitlines()[0] == "2 nouveautés pour toi, 1 point à regarder." and b1["lien"] == lc.HOMEPAGE_PUBLIC and b1["categorie"] == "avoir")
verifier("Camille ne reçoit pas le point de l'administrateur", "tests" not in B.composer_profil(f3, "camille", "parent", SUJETS)["texte"])
f3b = dict(f3, fin=FIN + 86400, debut=FIN, memoire=b1["memoire"])
b2 = B.composer_profil(f3b, "parent", "parent", SUJETS)
verifier("le même point le lendemain : plus « À regarder », une ligne « Déjà signalé … (depuis le 24/12) », titre sans point",
         "À regarder" not in b2["texte"] and "Déjà signalé, rien de neuf : " in b2["texte"] and "(depuis le 24/12)" in b2["texte"] and "point à regarder" not in b2["titre"])
verifier("les points sans urgence déjà dits la veille ne sont pas redits en « À voir »", "À voir sans urgence" not in b2["texte"])
mem = b2["memoire"]
for i in range(2, 8):
    bx = B.composer_profil(dict(f3, fin=FIN + i * 86400, debut=FIN + (i - 1) * 86400, memoire=mem), "parent", "parent", SUJETS)
    mem = bx["memoire"]
verifier("rappel une fois par semaine : le 8e jour le point est redit normalement", "À regarder : tests en rouge" in bx["texte"])
b3 = B.composer_profil(dict(f3, fin=FIN + 3 * 86400, debut=FIN + 2 * 86400, memoire=b1["memoire"]), "parent", "parent", SUJETS)
verifier("un point qui revient après une interruption est redit comme neuf", "À regarder : tests en rouge" in b3["texte"])
f4 = faits(sante=dict(faits()["sante"], trident=None))
u1 = B.composer_profil(f4, "parent", "parent", SUJETS)
u2 = B.composer_profil(dict(f4, fin=FIN + 86400, debut=FIN, memoire=u1["memoire"]), "parent", "parent", SUJETS)
verifier("une urgence (disque absent) est dite chaque jour tant qu'elle dure", all("À regarder : le Trident n'est pas monté" in u["texte"] and "Trident absent" in u["texte"] for u in (u1, u2)))

# ------------------------------------------------------------------ 4. une source absente ne casse pas le bilan
for cle in ("messages", "arr", "langue", "sante", "calendrier", "foyer"):
    try:
        f = faits(**{cle: None, "erreurs": ["%s : URLError" % cle]})
        x = {p: B.composer_profil(f, p, "parent", SUJETS) for p in ("parent", "camille")}
        ok = all(b["texte"] and len(b["texte"].splitlines()) <= 10 for b in x.values()) and "Lecture incomplète" in x["parent"]["texte"] and "Lecture" not in x["camille"]["texte"]
    except Exception as e:
        ok = False
        print("   exception :", type(e).__name__, e)
    verifier("source absente (%s) : bilans composés, dit à l'administrateur seulement" % cle, ok)
vide = {"debut": FIN - 86400, "fin": FIN, "erreurs": ["tout : x"], "messages": None, "arr": None, "langue": None, "sante": None, "calendrier": None, "foyer": None}
try:
    bv = B.composer_profil(vide, "parent", "parent", SUJETS)
    ok = bv["texte"].splitlines()[0].startswith("Rien de neuf") and "illisible" in bv["texte"]
except Exception as e:
    ok = False
    print("   exception :", type(e).__name__, e)
verifier("toutes les sources absentes : un bilan quand même, qui le dit", ok)
verifier("foyer illisible : un seul profil (l'administrateur), qui garde les demandes arrivées",
         [p["id"] for p in B.adultes(faits(foyer=None), ETAT)] == ["parent"] and "Premier Contact (2016)" in B.composer_profil(faits(foyer=None), "parent", "parent", SUJETS)["texte"])
gros = faits()
gros["messages"] += [{"time": T(7), "topic": "media-nuit", "title": "Sur le disque : Série %d" % i, "message": "3 épisode(s) rapatrié(s)", "tags": []} for i in range(4)]
gros["messages"] += [{"time": T(8), "topic": "media-nuit", "title": "Sonarr - Manual Interaction", "message": "Lost - 4x14 - x", "tags": []}]
gros["sante"] = dict(gros["sante"], tests=(18, 2, ["vus"]), sauvegarde_age_h=50, trident=(99, 20.0), unites_ko=["media-sauvegarde.service"],
                     disques_veille={"incidents": [("trident", ["lecture seule"], T(2), None)], "quarantaines": [], "tendance": {}, "libre": {}})
bg = B.composer_profil(gros, "parent", "parent", SUJETS)
print("--- journée chargée ---\n" + bg["texte"] + "\n---")
verifier("journée chargée : 10 lignes au plus, l'action et les nouveautés gardées", len(bg["texte"].splitlines()) == 10 and "À regarder : " in bg["texte"].splitlines()[1]
         and "Ta demande est arrivée" in bg["texte"] and "(et 3 autres points)" in bg["texte"])

# ------------------------------------------------------------------ 5. plan d'envoi, interrupteur, dimanche
plan = B.plan_envoi(faits(), ETAT)
# ia-autour-20261225 : une seule publication par adulte (avant : l'administrateur non abonné avait aussi son sujet, mot pour mot)
verifier("personne n'a changé d'abonnement : le sujet commun garde le bilan de l'administrateur (une seule fois), chaque autre adulte a le sien sur son sujet",
         [(x["profil"], x["sujet"]) for x in plan] == [("parent", None), ("camille", "media-camille")])
verifier("aucun bilan pour le profil Enfants", "enfants" not in [x["profil"] for x in plan])
e2 = copy.deepcopy(ETAT)
e2["profils"]["parent"]["abonne"] = True
verifier("administrateur déclaré abonné : son bilan quitte le sujet commun (pas de doublon)",
         [(x["profil"], x["sujet"]) for x in B.plan_envoi(faits(), e2)] == [("parent", "media-parent"), ("camille", "media-camille")])
e3 = {"actif": True, "admin": "parent", "profils": {"parent": {"sujet": "media-parent", "abonne": False}}}
verifier("profil adulte sans sujet déclaré : pas d'envoi pour lui, le reste inchangé", [(x["profil"], x["sujet"]) for x in B.plan_envoi(faits(), e3)] == [("parent", None)])   # ia-autour-20261225 : une seule fois
dim = B.plan_envoi(dict(faits(), fin=FIN + 3 * 86400, debut=FIN + 2 * 86400), ETAT, {"camille": [{"nouveautes": 2, "demandes": 1, "episodes": 6, "foyer_films": 5, "foyer_episodes": 15}]})
sem = [x for x in dim if x["sorte"] == "semaine" and x["profil"] == "camille"]
print("--- Ta semaine (Camille) ---\n%s\n%s\n---" % (sem[0]["bilan"]["titre"], sem[0]["bilan"]["texte"]) if sem else "pas de bilan de la semaine")
verifier("dimanche : un bilan de la semaine par profil, en plus du bilan du matin", len([x for x in dim if x["sorte"] == "semaine"]) == 2 and len(sem) == 1)   # ia-autour-20261225 : un par adulte (3 avant : doublon de l'administrateur)
verifier("« Ta semaine » : trois chiffres additionnés et la semaine suivante",
         bool(sem) and sem[0]["bilan"]["texte"].splitlines()[0] == "Cette semaine : 5 nouveautés pour toi, 7 nouveaux épisodes de tes séries, 8 films et 38 épisodes pour tout le foyer."
         and sem[0]["bilan"]["titre"] == "Ta semaine : 5 nouveautés pour toi" and "Semaine prochaine : " in sem[0]["bilan"]["texte"]
         and lc.regle_de(sem[0]["bilan"]["titre"])[2] == "discret" and len(sem[0]["bilan"]["texte"].splitlines()) <= 3)
verifier("un autre jour : pas de bilan de la semaine", not [x for x in plan if x["sorte"] == "semaine"])
verifier("« Semaine prochaine » : ce qui est attendu pour ce profil", "Série exemple (dim. 27)" in B.composer_semaine(faits(), "camille", bh, [])["texte"])

# état et interrupteur (nuit_calme)
etat_f, inter, par = tmp + "/bilan-profils.json", tmp + "/bilan-profils.off", tmp + "/demandes-par.jsonl"
nc.ETATS_PROFILS, nc.INTERRUPTEUR_PROFILS, nc.DEMANDES_PAR = [etat_f], inter, [par]
verifier("état absent : pas de sujets par profil (bilan unique, comme avant)", nc.profils_notifs() is None and nc.sujet_profil("camille") is None)
e4 = copy.deepcopy(ETAT)
e4["profils"]["camille"]["abonne"] = True
e4["profils"]["pirate"] = {"sujet": "media-nuit", "abonne": True}
e4["profils"]["autre"] = {"sujet": "ailleurs", "abonne": True}
json.dump(e4, open(etat_f, "w"))
verifier("état lu ; sujets réservés ou mal formés refusés", set(nc.profils_notifs()["profils"]) == {"parent", "camille"})
verifier("sujet d'un profil : seulement s'il est déclaré abonné (sinon sujet commun)", nc.sujet_profil("camille") == "media-camille" and nc.sujet_profil("parent") is None
         and nc.sujet_profil("parent", meme_non_abonne=True) == "media-parent" and nc.sujet_profil("enfants") is None and nc.sujet_profil(None) is None)
open(par, "w").write('{"t":1,"type":"movie","tmdb":11,"profil":"parent","titre":"x"}\nligne abîmée\n{"t":2,"type":"movie","tmdb":11,"profil":"camille","titre":"x"}\n'
                     '{"t":3,"type":"movie","tmdb":13,"profil":"parent","titre":"y"}\n{"t":4,"type":"tv","tmdb":14,"profil":"enfants","titre":"z"}\n')
JOUR, NUIT = datetime.datetime(2026, 12, 25, 14, 0), datetime.datetime(2026, 12, 25, 2, 0)
verifier("demandeur lu dans « demandé par » (la dernière demande l'emporte, ligne abîmée ignorée)", nc.demandeur("movie", 11) == "camille" and nc.demandeur("movie", 99) is None and nc.demandeur("x", "y") is None)
verifier("« Disponible » d'une demande de Camille, le jour : son sujet sonne (pas le sujet commun)", nc.sujet_demande("Disponible", "movie", 11, JOUR) == "media-camille")
verifier("« Disponible » d'une demande de Parent, pas encore déclaré abonné : sujet commun, comme avant", nc.sujet_demande("Disponible", "movie", 13, JOUR) is None)
verifier("demandeur inconnu ou profil enfant : repli sur le sujet commun", nc.sujet_demande("Disponible", "movie", 99, JOUR) is None and nc.sujet_demande("Disponible", "tv", 14, JOUR) is None
         and nc.sujet_demande("Disponible", None, None, JOUR) is None)
verifier("la nuit : « Disponible » attend le bilan du matin, quel que soit le demandeur", nc.sujet_demande("Disponible", "movie", 11, NUIT) == nc.SUJET_NUIT)
verifier("« Version choisie » ne sonne nulle part, même pour un profil abonné", nc.sujet_demande("Version choisie", "movie", 11, JOUR) == nc.SUJET_NUIT)
verifier("profil donné par la page : pris tel quel", nc.sujet_demande("Disponible", maintenant=JOUR, profil="camille") == "media-camille")
verifier("appel d'avant (sujet_page) inchangé", nc.sujet_page("Disponible", JOUR) is None and nc.sujet_page("Disponible", NUIT) == nc.SUJET_NUIT)
open(inter, "w").close()
verifier("interrupteur posé : plus aucun sujet par profil (bilan unique, notifications communes)", nc.profils_notifs() is None and nc.sujet_demande("Disponible", "movie", 11, JOUR) is None)
os.remove(inter)
json.dump(dict(e4, actif=False), open(etat_f, "w"))
verifier("« actif » faux dans l'état : même effet que l'interrupteur", nc.profils_notifs() is None)
json.dump(e4, open(etat_f, "w"))

# ------------------------------------------------------------------ 6. faux serveur ntfy : « nouvel épisode » adressé, pannes sur le sujet commun
MSG = []


def dec(v):
    g = re.match(r"=\?UTF-8\?B\?(.*)\?=$", v or "")
    return base64.b64decode(g.group(1)).decode() if g else (v or "")


class H(http.server.BaseHTTPRequestHandler):
    def do_POST(s):
        corps = s.rfile.read(int(s.headers.get("Content-Length") or 0))
        parts = [p for p in urllib.parse.urlparse(s.path).path.split("/") if p]
        if not parts:
            j = json.loads(corps)
            m = {"topic": j["topic"], "title": j.get("title", ""), "message": j.get("message", ""), "priority": j.get("priority", 3), "tags": j.get("tags") or []}
            seq = j.get("sequence_id")
        else:
            m = {"topic": parts[0], "title": dec(s.headers.get("Title")), "message": corps.decode(), "priority": int(s.headers.get("Priority") or 3),
                 "tags": [x for x in dec(s.headers.get("Tags")).split(",") if x]}
            seq = parts[1] if len(parts) > 1 else None
        m.update(event="message", time=int(time.time()), id="m%d" % len(MSG), sequence_id=seq or "m%d" % len(MSG))
        MSG.append(m)
        s.send_response(200); s.end_headers(); s.wfile.write(b"{}")

    def do_GET(s):
        u = urllib.parse.urlparse(s.path)
        sujets = u.path.strip("/").split("/")[0].split(",")
        depuis = urllib.parse.parse_qs(u.query).get("since", ["all"])[0]
        unite = {"s": 1, "m": 60, "h": 3600}.get(depuis[-1:])
        t0 = time.time() - int(depuis[:-1]) * unite if unite else (0 if depuis == "all" else int(depuis))
        out = [m for m in MSG if m["topic"] in sujets and m["time"] >= t0 - 1]
        s.send_response(200); s.end_headers(); s.wfile.write("".join(json.dumps(m) + "\n" for m in out).encode())

    def log_message(s, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
lc.FICHIERS_ENV = []
os.environ.update(NTFY_TOKEN="jeton-factice", NTFY_TOPIC="media", NOTIFS_POLITIQUE="force")
lc.NTFY_URL = "http://127.0.0.1:%d/" % srv.server_address[1]
lc.heures_calmes_maintenant = lambda maintenant=None: False
lectures = []
lc.foyer_lire = lambda *a, **k: lectures.append(1) or copy.deepcopy(FOYER)


def envoyer(*a, **k):
    n = len(MSG)
    ok = lc.ntfy(*a, **k)
    return ok, MSG[n:]


ok, m = envoyer("Nouvel épisode : Série exemple S23E07", "Série exemple S23E07 est disponible dans Kodi (1 h après sa sortie).", 3, ["tv"], categorie="ajout", fiche=("tv", 90001))
verifier("nouvel épisode d'une série de Camille (abonnée) : son sujet sonne, pas le sujet commun ; texte simple",
         ok and [(x["topic"], x["priority"]) for x in m] == [("media-camille", 3)] and m[0]["title"] == "Série exemple : nouvel épisode" and "Kodi" not in m[0]["message"])
ok, m = envoyer("Nouvel épisode : Série exemple S23E07", "Série exemple S23E07 est disponible dans Kodi (2 h après sa sortie).", 3, ["tv"], categorie="ajout", fiche=("tv", 90001))
verifier("même épisode une 2e fois : aucune nouvelle sonnerie sur son sujet", ok and m == [])
envoyer("Nouvel épisode : Série exemple S23E08", "x", 3, ["tv"], categorie="ajout", fiche=("tv", 90001))
g = [x for x in MSG if x["topic"] == "media-camille" and x["title"].startswith("Série exemple")]
verifier("épisodes regroupés dans son sujet (une notification mise à jour, sans nouveau son)", len({x["sequence_id"] for x in g}) == 1 and g[-1]["title"] == "Série exemple : 2 épisodes disponibles" and g[-1]["priority"] == 2)
ok, m = envoyer("Nouvel épisode : Nocturne S01E10", "Nocturne S01E10 est disponible dans Kodi.", 3, ["tv"], categorie="ajout", fiche=("tv", 20))
verifier("série de Parent, pas encore déclaré abonné : sujet commun, comme avant", ok and [x["topic"] for x in m] == ["media"] and m[0]["priority"] == 3)
ok, m = envoyer("Nouvel épisode : Lost S04E14", "Lost S04E14 est disponible dans Kodi.", 3, ["tv"], categorie="ajout", fiche=("tv", 4607))
verifier("série que personne ne suit : repli sur le sujet commun", ok and [x["topic"] for x in m] == ["media"])
FOYER["suivis"]["parent"]["reprendre"].append({"type": "tv", "tmdb": 90001, "titre": "Série exemple"})
ok, m = envoyer("Nouvel épisode : Série exemple S23E09", "x", 3, ["tv"], categorie="ajout", fiche=("tv", 90001))
verifier("série suivie par deux profils : chacun est prévenu (Camille sur son sujet, Parent sur le sujet commun)", ok and sorted(x["topic"] for x in m) == ["media", "media-camille"])
FOYER["suivis"]["parent"]["reprendre"].pop()
ok, m = envoyer("Problème : échec de media-stack.service", "L'unité a échoué.", priorite=4, categorie="probleme")
verifier("une vraie panne sonne toujours sur le sujet commun (jamais adressée, jamais perdue)", m and [x["topic"] for x in m] == ["media"] and m[0]["priority"] >= 4)
ok, m = envoyer("Disque Trident : disque absent (débranché ou hors tension)", "Alerte.", priorite=5, categorie="probleme", regrouper=False)
verifier("alerte de disque : sujet commun, priorité 5, inchangée", m and m[0]["topic"] == "media" and m[0]["priority"] == 5)
lc.foyer_lire = lambda *a, **k: (_ for _ in ()).throw(OSError("page arrêtée"))
ok, m = envoyer("Nouvel épisode : Série exemple S24E01", "x", 3, ["tv"], categorie="ajout", fiche=("tv", 90001))
verifier("page des profils injoignable : la notification part quand même, sur le sujet commun", ok and [x["topic"] for x in m] == ["media"])
lc.foyer_lire = lambda *a, **k: lectures.append(1) or copy.deepcopy(FOYER)
lc.heures_calmes_maintenant = lambda maintenant=None: True
ok, m = envoyer("Nouvel épisode : Série exemple S24E02", "x", 3, ["tv"], categorie="ajout", fiche=("tv", 90001))
verifier("la nuit (23:00-07:30) : rien ne sonne chez personne, l'épisode attend le bilan", ok and [x["topic"] for x in m] == [lc.SUJET_BILAN])
ok, m = envoyer("Problème : échec de media-stack.service", "L'unité a échoué.", priorite=4, categorie="probleme")
verifier("la nuit : une vraie panne sonne quand même", m and m[0]["topic"] == "media" and m[0]["priority"] >= 4)
lc.heures_calmes_maintenant = lambda maintenant=None: False
ok, m = envoyer("Bilan du matin : 2 nouveautés pour toi", "2 nouveautés pour toi, rien à faire.", categorie="nuit", regrouper=False, _sujet_tel="media-camille")
verifier("bilan d'un profil : sur son sujet, sans son (priorité 2)", ok and [(x["topic"], x["priority"]) for x in m] == [("media-camille", 2)])
ok, m = envoyer("Ta semaine : 4 nouveautés pour toi", "Cette semaine : …", categorie="nuit", regrouper=False, _sujet_tel="media-camille")
verifier("« Ta semaine » : sur son sujet, sans son", ok and [(x["topic"], x["priority"]) for x in m] == [("media-camille", 2)])
ok, m = envoyer("[essai] Bilan du matin : 2 nouveautés pour toi", "x", categorie="nuit", regrouper=False, _sujet_tel="media-camille")
verifier("essai : toujours le canal d'essai, jamais le sujet d'un profil", ok and [x["topic"] for x in m] == [lc.SUJET_ESSAI])
n0 = len(lectures)
json.dump(ETAT, open(etat_f, "w"))
ok, m = envoyer("Nouvel épisode : Série exemple S24E03", "x", 3, ["tv"], categorie="ajout", fiche=("tv", 90001))
verifier("personne n'est déclaré abonné : sujet commun, et aucune lecture de la page (aucun coût)", [x["topic"] for x in m] == ["media"] and len(lectures) == n0)
open(inter, "w").close()
json.dump(e4, open(etat_f, "w"))
ok, m = envoyer("Nouvel épisode : Série exemple S24E04", "x", 3, ["tv"], categorie="ajout", fiche=("tv", 90001))
verifier("interrupteur posé : tout redevient commun", [x["topic"] for x in m] == ["media"])
os.remove(inter)

# envoi complet du bilan par le script (faux serveur) : sujets, historique, mémoire, un seul bilan par jour
os.environ["NOTIFS_POLITIQUE"] = "force"
B.collecter = lambda debut, fin, maintenant=None, sans=(): dict(faits(), memoire=B.memoire_lire())
B.fenetre = lambda nuit=None, maintenant=None: (FIN - 86400, FIN)
json.dump(ETAT, open(etat_f, "w"))
n = len(MSG)
code = B.main(["--envoyer"])
env = MSG[n:]
# ia-autour-20261225 : 2 messages (avant 3 : le bilan de Parent partait aussi, mot pour mot, sur son sujet auquel il n'est pas abonné)
verifier("envoi réel simulé : 2 messages (Parent sur le sujet commun seulement, Camille sur le sien), tous sans son",
         code == 0 and sorted(x["topic"] for x in env) == ["media", "media-camille"] and all(x["priority"] == 2 for x in env))
verifier("le bilan de Parent n'est publié qu'une fois ; celui de Camille est le sien",
         len([x for x in env if x["topic"] != "media-camille"]) == 1 and "Série exemple" in next(x["message"] for x in env if x["topic"] == "media-camille"))
h = [json.loads(l) for l in open(tmp + "/etat/historique.jsonl", encoding="utf-8")]
verifier("historique : un passage, le détail par profil, les chiffres du jour", len(h) == 1 and h[0]["envoye"] and len(h[0]["profils"]) == 2 and h[0]["profils"][-1]["chiffres"]["episodes"] == 1
         and "### camille, sujet media-camille" in open(tmp + "/etat/historique.md", encoding="utf-8").read())
verifier("mémoire des points écrite après un envoi réussi", os.path.exists(tmp + "/etat/points.json") and any("quota" in k for k in json.load(open(tmp + "/etat/points.json"))))
n = len(MSG)
B.deja_envoye_aujourdhui = lambda maintenant: True
verifier("un seul bilan par jour : un deuxième passage n'envoie rien", B.main(["--envoyer"]) == 0 and len(MSG) == n)
B.deja_envoye_aujourdhui = lambda maintenant: False
open(inter, "w").close()
n = len(MSG)
code = B.main(["--envoyer"])
verifier("interrupteur posé : UN bilan, sur le sujet commun, au format d'avant", code == 0 and [x["topic"] for x in MSG[n:]] == ["media"] and MSG[-1]["message"].startswith("Arrivé : "))
os.remove(inter)
n = len(MSG)
code = B.main(["--simuler"])
verifier("simulation : rien envoyé", code == 0 and len(MSG) == n)
srv.shutdown()

# ------------------------------------------------------------------ 7. journées réelles des 22, 23 et 24/12/2026 (figées)
JEUX = os.path.join(PILE, "plan", "tests", "bilan-profils-20261224")
if not os.path.exists(JEUX + "/attendu.json"):
    print("(journées réelles figées absentes de %s : rejeu sauté)" % JEUX)
else:
    attendu, memoire = json.load(open(JEUX + "/attendu.json", encoding="utf-8")), {}
    for jour in ("20261222", "20261223", "20261224"):
        d = B.defiger(json.load(open("%s/jeu-%s.json" % (JEUX, jour), encoding="utf-8")))
        d["memoire"] = memoire
        ps = B.adultes(d, ETAT)
        verifier("%s : deux bilans (Parent, Camille), aucun pour Enfants" % jour, [p["id"] for p in ps] == ["parent", "camille"])
        for p in ps:
            b = B.composer_profil(d, p["id"], "parent", SUJETS)
            if b.get("memoire") is not None:
                memoire = b["memoire"]
            a = attendu[jour][p["id"]]
            if (b["titre"], b["texte"]) != (a["titre"], a["texte"]):
                print("   obtenu :\n%s\n%s\n   attendu :\n%s\n%s" % (b["titre"], b["texte"], a["titre"], a["texte"]))
            verifier("%s, %s : texte exact du rejeu (« %s »)" % (jour, p["nom"], a["titre"]), (b["titre"], b["texte"]) == (a["titre"], a["texte"]))
            verifier("%s, %s : 10 lignes au plus, phrase d'ouverture, aucun mot d'outil" % (jour, p["nom"]),
                     len(b["texte"].splitlines()) <= 10 and re.match(r"^(\d+ nouveautés? pour toi|Rien de neuf)", b["texte"]) is not None and not OUTILS.search(b["texte"] + b["titre"]))
            if p["id"] != "parent":
                verifier("%s, %s : ni santé ni point technique" % (jour, p["nom"]), not re.search(r"Santé|À regarder|À voir|Déjà signalé|Aussi", b["texte"]))
        if jour == "20261224":
            bj = B.composer_profil(dict(d, memoire={}), "parent", "parent", SUJETS)
            verifier("24/12 réel : plus de « À regarder : contrôle de la nuit : budgets des indexeurs »", "À regarder" not in bj["texte"] and "budgets" not in bj["texte"].lower()
                     and bj["titre"] == "Bilan du matin : 2 nouveautés pour toi")

print("\n=> %d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
for e in ECHECS:
    print("   ÉCHEC :", e)
sys.exit(1 if ECHECS else 0)
