#!/usr/bin/env python3
"""v102 page, chantier foyer-assistant : limite d'âge des séries, permissions, invités temporaires, « vus » par profil (gouts), assistant (pourquoi,
diagnostic, rapport). Hors ligne, données fabriquées en dossier temporaire, aucun appel au modèle. Lancé tel quel : python3 scripts/tests/v102-page-foyer-assistant-test.py"""
import filecmp, json, os, sys, tempfile, time
PILE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = PILE + "/config/demandes/app"
T = tempfile.mkdtemp(prefix="v102fa-")
os.makedirs(T + "/data/fonctions/vus"); os.makedirs(T + "/data/profils")
os.environ.update(DEMANDES_ETAT=T + "/data/etat.db", GOUTS_ETAT=T + "/data/gouts.db", GOUTS_REGLAGES=T + "/data/gouts-reglages.json")
sys.path.insert(0, APP)
ok = ko = 0
def verif(nom, c, info=""):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print("ÉCHEC", nom, info)
def ecrire(chemin, d):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f: json.dump(d, f)

# ---- 0. copies identiques aux originaux
for n in ("permissions", "invites", "age_series"):
    verif("copie " + n, filecmp.cmp(PILE + "/scripts/lot_foyer/%s.py" % n, APP + "/v102_%s.py" % n, shallow=False))
for n in ("commun", "actions", "diagnostic", "pourquoi", "rapport"):
    verif("copie " + n, filecmp.cmp(PILE + "/scripts/assistant_plus/%s.py" % n, APP + "/v102/%s.py" % n, shallow=False))

import foyer, v102_foyer as FV, portail, filtre_enfants as FE, gouts
verif("foyer dans le dossier d'essai", foyer.DOSSIER == T + "/data/profils")
now = time.time()

# ---- 1. limite d'âge des séries (le filtre de genre reste en plus)
portail.exclu = lambda *a, **k: False
INFO = {"adulte": False, "genres": ["Animation"], "langue": "en"}
portail.info_enfants = lambda g, t: INFO
portail.pour_enfants = lambda genres, certif="", langue="": "Animation" in genres
REL = T + "/data/fonctions/classifications-series.json"
def releve(maj, series): ecrire(REL, {"maj": maj, "series": series})
S = [{"tmdb": 11, "cert": "TV-MA"}, {"tmdb": 12, "cert": "TV-Y7"}, {"tmdb": 13, "cert": None}, {"tmdb": 15, "cert": "16"}]
import accueil
accueil._MEMO.clear()
verif("relevé absent : série refusée (non mesuré)", portail.ok_enfants("tv", 12) is False and FV.serie_ok(12, now)[0] is False)
verif("relevé absent : un film n'est pas touché", portail.ok_enfants("movie", 12) is True)
releve(now - 3600, S)
verif("TV-MA refusée", portail.ok_enfants("tv", 11) is False)
verif("16 refusée", portail.ok_enfants("tv", 15) is False)
verif("TV-Y7 acceptée", portail.ok_enfants("tv", 12) is True)
verif("sans classification : acceptée", portail.ok_enfants("tv", 13) is True)
verif("série absente du relevé : acceptée", portail.ok_enfants("tv", 99) is True)
INFO = {"adulte": False, "genres": ["Horreur"], "langue": "en"}
verif("le filtre de genre reste : TV-Y7 mais genre refusé", portail.ok_enfants("tv", 12) is False)
INFO = {"adulte": False, "genres": ["Animation"], "langue": "en"}
releve(now - 40 * 3600, S); accueil._MEMO.clear()
verif("relevé vieux (40 h) : dernière classification gardée (TV-Y7 oui, TV-MA non), série jamais classée refusée",
      portail.ok_enfants("tv", 12) is True and portail.ok_enfants("tv", 11) is False and portail.ok_enfants("tv", 13) is False and portail.ok_enfants("tv", 99) is False, FV.serie_ok(12))
verif("relevé vieux : état « ancien » ; message clair seulement quand tout est refusé", FV.etat_source() == "ancien")
releve(now - 15 * 86400, S); accueil._MEMO.clear()
verif("relevé de 15 jours : tout refusé (cassé)", FV.etat_source() == "cassee" and portail.ok_enfants("tv", 12) is False)
releve(now - 40 * 3600, S); accueil._MEMO.clear()
ecrire(REL, ["illisible"]); accueil._MEMO.clear()
verif("relevé abîmé : refus", portail.ok_enfants("tv", 12) is False)
releve(now - 3600, [{"tmdb": 12, "cert": None}, {"tmdb": 11, "cert": ""}]); accueil._MEMO.clear()
verif("aucune classification non vide : refus", portail.ok_enfants("tv", 12) is False)

# mémoires du filtre commun : un refus « non mesuré » ne reste pas quand le relevé arrive
os.remove(REL); accueil._MEMO.clear(); FE._AGE.update(sig=None, t=0); FE._MEMO.clear(); FE._ENF.clear()
verif("filtre commun : série refusée sans relevé", FE.refuse("tv", 12) is True)
releve(now - 60, S); accueil._MEMO.clear(); FE._AGE["t"] = 0
verif("filtre commun : relevé apparu, série acceptée sans attendre 6 h", FE.refuse("tv", 12) is False)
verif("filtre commun : TV-MA refusée", FE.refuse("tv", 11) is True)

# ---- 2. invités et permissions
class Ent(dict):
    def get(self, k, d=None): return dict.get(self, k, d)
class H:
    def __init__(s, profil=None, enfant=False, corps=None, meth="POST"):
        s.headers = Ent({"X-Profil": profil or "", "Content-Type": "application/json", "X-Requested-With": "demandes"}); s.enf = enfant
        s.path = "/w/foyer/invites"; s.client_address = ("10.0.0.5", 1); s.rep = None; s.c = corps or {}
    def profil_impose(s): return "enfants" if s.enf else None
    def exiger_web(s): return True
    def origine_ok(s): return True
    def corps_json(s): return s.c
    def envoyer(s, code, d): s.rep = (code, d)
def requete(profil=None, **k):
    h = H(profil, **k); foyer.debut_requete(h, h.profil_impose()); return h
foyer.registre(); foyer.initialiser(); foyer._CACHE["t"] = 0
h = requete("parent", corps={"nom": "Amis", "heures": 2})
verif("adulte crée un invité", foyer.route(h, "POST", "/w/foyer/invites") and h.rep[0] == 200 and h.rep[1]["ok"], h.rep)
iid = h.rep[1]["id"]
h = requete("parent", meth="GET"); foyer.route(h, "GET", "/w/foyer/invites")
verif("l'invité se voit (liste adulte)", h.rep[0] == 200 and [x["id"] for x in h.rep[1]["invites"]] == [iid] and 0 < h.rep[1]["invites"][0]["reste_s"] <= 7200, h.rep)
verif("l'invité est un profil connu, non enfant, non supprimable", foyer.connu(iid) and not foyer.enfant(iid) and foyer.vue_publique()["profils"][-1]["supprimable"] is False)
verif("aucun goût pour l'invité", iid not in foyer.GOUTS and "parent" in foyer.GOUTS and foyer.cle_gouts(iid) == "parent")
h = requete(iid, corps={"nom": "X", "heures": 1}); foyer.route(h, "POST", "/w/foyer/invites")
verif("un invité ne crée pas d'invité", h.rep[0] == 403, h.rep)
h = requete("enfants", enfant=True, corps={"nom": "X", "heures": 1}); foyer.route(h, "POST", "/w/foyer/invites")
verif("Enfants ne crée pas d'invité", h.rep[0] == 403, h.rep)
h = requete("enfants", enfant=True); foyer.route(h, "GET", "/w/foyer/invites")
verif("Enfants ne voit pas la liste", h.rep[0] == 403, h.rep)
h = requete("parent", corps={"nom": "X", "heures": 24 * 40}); foyer.route(h, "POST", "/w/foyer/invites")
verif("durée trop longue refusée", h.rep[0] == 400, h.rep)
h = requete("parent", corps={"nom": "X", "heures": "abc"}); foyer.route(h, "POST", "/w/foyer/invites")
verif("durée illisible refusée", h.rep[0] == 400, h.rep)
hi = requete(iid)
verif("invité : peut lancer la télé", FV.permis(hi, "lancer_tv") and FV.permis_profil("parent", "lancer_tv"))
verif("invité : ni demander, ni régler, ni garder, ni santé", not any(FV.permis(hi, a) for a in ("demander", "regler", "garder_disque", "voir_sante")))
verif("permis_profil suit le profil de la requête (invité : télé oui, régler non)", FV.permis_profil("parent", "lancer_tv") and not FV.permis_profil("parent", "regler"))
hj = requete("parent"); verif("adulte : tout comme avant", all(FV.permis(hj, a) for a in ("demander", "lancer_tv", "regler", "garder_disque", "voir_sante")))
he = requete(None, enfant=True)
verif("Enfants : comme avant (demander et télé oui, le reste non)", FV.permis(he, "demander") and FV.permis(he, "lancer_tv") and not any(FV.permis(he, a) for a in ("regler", "garder_disque", "voir_sante")))
hn = requete(None); verif("sans profil : titulaire, comme avant", all(FV.permis(hn, a) for a in FV.PERM.ACTIONS))
verif("aucun appel d'invité dans marquer", foyer.marquer(iid, "movie", 5, "episode", "vu") is None and not os.path.exists(T + "/data/profils/vus-%s.json" % iid))
# expiration seule : sans aucun appel d'archivage, l'invité n'est plus actif une fois la fin passée
fin = foyer.invites_actifs()[iid]["fin"]
foyer._INV["t"] = 0; real = time.time; time.time = lambda: fin + 5
try:
    verif("expiré : plus dans la liste", iid not in foyer.invites_actifs() and not foyer.connu(iid))
    h = requete(iid)
    verif("expiré : le navigateur qui l'envoie encore n'a aucun droit (jamais promu adulte)", not FV.permis(h, "lancer_tv") and not FV.permis(h, "demander"))
    foyer._INV.update(t=0, arch=0); foyer.invites_actifs()
    arch = json.load(open(T + "/data/profils/invites.json"))
    verif("expiré : archivé, jamais supprimé", [x["id"] for x in arch["archives"]] == [iid] and arch["profils"] == [])
finally:
    time.time = real
h = requete("parent"); verif("après l'expiration un adulte a toujours ses droits", FV.permis(h, "regler"))

# routes : gardes ajoutées, aucune retirée
import tv, heures_enfants
hi = requete(iid2 := "inv-inconnu")      # profil « inv- » jamais créé : aucun droit
verif("invité inconnu : aucun droit", not FV.permis(hi, "lancer_tv"))
requete(None)
r = tv.lire("movie", 5, profil="parent")
verif("tv.lire sans profil reste comme avant (pas de refus de permission)", "ne peut pas lancer" not in str(r.get("message", "")), r)
foyer.COURANT.qui = "inv-inconnu"; foyer.COURANT.invite_perime = True
r = tv.lire("movie", 5, profil="parent")
verif("tv.lire : profil sans droit refusé avant tout appel à la télé", r.get("refuse") is True and "ne peut pas lancer" in r["message"], r)
foyer.COURANT.qui = None; foyer.COURANT.invite_perime = False
class HD(H):
    def __init__(s, *a, **k): super().__init__(*a, **k); s.headers["X-Essai-Navigateur"] = "1"
h = HD(iid2 and "parent"); h.path = "/w/heures-enfants"; foyer.debut_requete(h, None)
h = requete("parent"); h.path = "/w/heures-enfants"
def route_he(h):
    for n in ("route",):
        return getattr(heures_enfants, n)(h, "POST", "/w/heures-enfants")
try:
    route_he(h)
    verif("heures : adulte passe la garde « regler » (pas de 403 de permission)", not (h.rep and h.rep[0] == 403 and "adulte" in h.rep[1].get("message", "")), h.rep)
except Exception as e:
    verif("heures : route appelable", False, e)
h = requete("parent"); h.path = "/w/sante"
avant = {"ok": True, "pret": True, "lignes": [1]}
verif("santé : adulte reçoit la réponse entière", FE.filtrer(h, dict(avant)) == avant)
foyer.COURANT.invite_perime = True
h2 = H(None); h2.path = "/w/sante"
verif("santé : invité sans droit reçoit la réponse vide", FE.filtrer(h2, dict(avant)) == FE.VIDES["/w/sante"])
foyer.COURANT.invite_perime = False

# ---- 3. « vus » par profil (gouts) : jamais l'union pour tous
V = T + "/data/fonctions/vus/%s.json"
ecrire(V % "parent", {"films": [{"tmdb": 1}], "series": [{"tmdb": 2, "vus": 3}, {"tmdb": 3, "vus": 0}], "entames": [{"genre": "tv", "tmdb": 4}, {"genre": "movie", "tmdb": 5}]})
ecrire(V % "marie", {"films": [], "series": [{"tmdb": 6, "vus": 1}], "entames": [{"genre": "tv", "tmdb": 7}]})
ecrire(V % "enfants", {"films": [], "series": [], "entames": []})
verif("vus_communs (verbe « regardé ») : seulement le vraiment vu", gouts.vus_communs("parent") == {"movie:1", "tv:2"}, gouts.vus_communs("parent"))
verif("vus_communs + entamées : série entamée ajoutée, pas les films entamés ni les séries à 0 épisode", gouts.vus_communs("parent", entames=True) == {"movie:1", "tv:2", "tv:4"})
verif("vus_communs : second adulte", gouts.vus_communs("marie") == {"tv:6"} and gouts.vus_communs("marie", entames=True) == {"tv:6", "tv:7"})
verif("vus_communs : fichier absent = None", gouts.vus_communs("zz") is None)
kodi = {"movie:1", "movie:9", "tv:50"}
v, m = gouts.vus_profil("parent", kodi, True)
verif("principal : Kodi + ses vus, rien de perdu", m and v == kodi | {"tv:2", "tv:4"}, v)
v, m = gouts.vus_profil("marie", kodi, False)
verif("autre profil : ses vus seulement, PAS ceux de Kodi", m and v == {"tv:6", "tv:7"} and "movie:9" not in v, v)
v, m = gouts.vus_profil("enfants", kodi, False)
verif("Enfants sans rien de vu : rien n'est exclu à cause de Kodi", m and v == set(), v)
v, m = gouts.vus_profil("zz", kodi, False)
verif("vus non mesurés : repli sur Kodi, signalé (mesure=False)", v == kodi and m is False)
verif("l'invité n'entre pas dans le calcul", iid not in tuple(foyer.GOUTS))
src = open(APP + "/gouts.py", encoding="utf-8").read()
verif("calculer utilise les vus du profil", "deja_vu = cle in vus_pp[p] and not suivie" in src and "all(cle in vus_pp[p] for p in PROFILS)" in src)


# ---- 4. assistant : pourquoi, diagnostic, rapport (aucun modèle)
import assistant, v102_assistant as VA
def interdit(*a, **k): raise AssertionError("appel au modèle")
for nom in ("relais", "traduire", "repondre_criteres", "reponse_locale"):
    if hasattr(assistant, nom): setattr(assistant, nom, interdit)
verif("intentions dans la liste", all(x in assistant.INTENTIONS for x in ("pourquoi", "diagnostic", "rapport")))
for t, att in (("Pourquoi Dune n'est pas disponible ?", "pourquoi"), ("pourquoi Dune est indisponible", "pourquoi"), ("qu'est-ce qui ne va pas ?", "diagnostic"),
               ("fais un diagnostic", "diagnostic"), ("il y a une erreur ?", "diagnostic"), ("rapport technique", "rapport"), ("un rapport de santé", "rapport"),
               ("un film comme Dune", None), ("que regarder ce soir", None), ("pourquoi pas un film drôle ce soir ?", None)):
    v = VA.intention(t, assistant.norm(t))
    verif("intention %r" % t, (v[0] if v else None) == att, v)
RECHERCHES = ["pourquoi pas un film drôle ce soir ?", "un film avec une panne de courant", "un film sur une erreur judiciaire", "un film sur un rapport technique",
    "un film sur un diagnostic médical", "une série où tout va mal", "un film d'horreur pas trop violent", "un thriller avec une erreur de casting",
    "pourquoi pas une comédie ce soir", "pourquoi pas un dessin animé", "un documentaire sur les pannes d'électricité", "un film comme Dune", "que regarder ce soir ?",
    "un film sur un rapport de police", "le rapport Tenet", "une série sur un diagnostic", "film sur une panne d'ascenseur", "un film où un ordinateur tombe en panne",
    "qu'est-ce qui ne va pas avec ce film ?", "pourquoi ce film est si long", "pourquoi les films de Nolan sont sombres", "un film sur un problème de conscience",
    "un drame sur une erreur médicale", "je veux un film qui ne va pas me faire peur", "Rapport minoritaire", "Panne de courant film", "un film avec un rapport de force",
    "l'erreur est humaine film", "un film dans l'esprit de Zodiac", "des séries françaises récentes"]
VRAIES = [("Pourquoi Dune n'est pas disponible ?", "pourquoi"), ("pourquoi Dune est indisponible", "pourquoi"), ("Pourquoi Alien est introuvable ?", "pourquoi"),
    ("pourquoi le film Heat ne se lit pas", "pourquoi"), ("Pourquoi la série Hanna n'est plus disponible", "pourquoi"), ("dis-moi pourquoi Dune n'est pas disponible", "pourquoi"),
    ("pourquoi Tenet ne se lance pas ?", "pourquoi"), ("qu'est-ce qui ne va pas ?", "diagnostic"), ("Qu'est-ce qui ne va pas sur la station ?", "diagnostic"),
    ("qu'est-ce qui ne va pas dans la médiathèque", "diagnostic"), ("fais un diagnostic", "diagnostic"), ("donne-moi un diagnostic technique", "diagnostic"),
    ("diagnostic", "diagnostic"), ("y a-t-il une panne ?", "diagnostic"), ("il y a une erreur ?", "diagnostic"), ("est-ce qu'il y a un problème en ce moment", "diagnostic"),
    ("donne-moi le rapport technique", "rapport"), ("rapport technique", "rapport"), ("le rapport de santé", "rapport"), ("fais-moi un rapport technique s'il te plaît", "rapport")]
for t in RECHERCHES:
    verif("reste une recherche : %r" % t, VA.intention(t, assistant.norm(t)) is None, VA.intention(t, assistant.norm(t)))
for t, att in VRAIES:
    v = VA.intention(t, assistant.norm(t))
    verif("vraie formulation : %r" % t, v is not None and v[0] == att, v)
verif("au moins 40 phrases essayées des deux côtés", len(RECHERCHES) + len(VRAIES) >= 40 and len(RECHERCHES) >= 20 and len(VRAIES) >= 15)
verif("titre extrait", VA.intention("Pourquoi Dune n'est pas disponible ?", "pourquoi dune n est pas disponible")[1] == "Dune")
verif("règles de repli : regles() reconnaît", assistant.regles("pourquoi Dune n'est pas disponible ?")["intention"] == "pourquoi"
      and assistant.regles("rapport technique")["intention"] == "rapport" and assistant.regles("qu'est-ce qui ne va pas")["intention"] == "diagnostic")
APPELS_T = []
def trouver(ref, type_pref="tous"):
    APPELS_T.append(ref); return {"type": "movie", "tmdb": 77, "titre": "Titre Fictif", "ou": "autre", "genres": [], "ad": False}
assistant.trouver_titre = trouver
absent = T + "/absent.mkv"
class Dispo:
    rec = {"tmdbId": 77, "hasFile": True, "movieFile": {"path": absent}, "statistics": {}}
    def titres_arr(self, g): return [self.rec]
    def local(self, g, t): return None
    def statut_cache(self, g, t): return None
D = Dispo(); orig_mod = assistant.mod
assistant.mod = lambda n: D if n == "dispo" else orig_mod(n)
assistant.ok_enfants_cand = lambda c: False
emis = []
def rep(texte, profil="parent", qui=None):
    APPELS_T.clear(); foyer.COURANT.qui = qui; foyer.COURANT.invite_perime = False
    return assistant.repondre(texte, profil, {}, emis.append)
r = rep("Pourquoi Titre Fictif n'est pas disponible ?")
verif("pourquoi adulte : cause établie, titre cherché", APPELS_T == ["Titre Fictif"] and r["message"] and "Titre Fictif" in r["message"] and r["message"] != VA.PHRASE_FIXE and not r["action"], r)
D.rec = {"tmdbId": 77, "hasFile": True, "movieFile": {"path": absent}, "statistics": {}}
FIXE = VA.PHRASE_FIXE
for nom, args in (("Enfants", ("enfants", None)), ("invité", ("parent", iid)), ("profil inconnu", ("parent", "inconnu-zz"))):
    r = rep("Pourquoi Titre Fictif n'est pas disponible ?", *args)
    verif("pourquoi %s : phrase fixe, titre non cherché" % nom, r["message"] == FIXE and APPELS_T == [] and not r["items"] and not r["action"], (r["message"], APPELS_T))
r1 = rep("Pourquoi Titre Fictif n'est pas disponible ?", "enfants"); r2 = rep("Pourquoi Zzz Rien n'est pas disponible ?", "enfants")
verif("Enfants : même réponse titre connu ou non (aucune fuite d'existence)", r1["message"] == r2["message"])
# relevé expurgé fabriqué
REL_A = T + "/data/assistant/releve.json"
foyer.modifier({"action": "creer", "nom": "Zorbaxe", "enfant": False}); foyer._CACHE["t"] = 0
bilan = {"quand": now - 60, "lignes": [{"id": "taches", "titre": "Tâches", "etat": "rouge", "phrase": "Une tâche a échoué pour Zorbaxe", "releve": now - 60, "details": ["media-collections.service : en échec"]},
                                       {"id": "disques", "titre": "Disques", "etat": "vert", "phrase": "Tout va bien", "releve": now - 60, "details": []}]}
erreurs = {"quand": now - 60, "groupes": [{"unite": "media-collections.service", "classe": "tache", "fois": 2, "premier": now - 1000, "dernier": now - 100, "statut": "non corrigé", "cause": "délai dépassé"}], "echecs": [{}, {}]}
ecrire(REL_A, {"quand": int(now), "bilan": bilan, "erreurs": erreurs})
r = rep("qu'est-ce qui ne va pas ?")
txt = json.dumps(r, ensure_ascii=False)
verif("diagnostic adulte : points, cause, gestes en texte", "point(s) à voir" in r["message"] and "délai dépassé" in txt and "Geste" in txt and not r["action"], r["message"])
verif("diagnostic : aucun prénom de profil", "Zorbaxe" not in txt, txt[:300])
verif("diagnostic : aucune action d'exécution dans la réponse", r["action"] is None and "execute" not in txt and not r.get("remettre"))
for nom, args in (("Enfants", ("enfants", None)), ("invité", ("parent", iid))):
    r = rep("qu'est-ce qui ne va pas ?", *args)
    verif("diagnostic %s : phrase fixe, rien de technique" % nom, r["message"] == VA.NON_ADULTE and not r.get("lignes") and not r["items"], r)
    r = rep("rapport technique", *args)
    verif("rapport %s : phrase fixe" % nom, r["message"] == VA.NON_ADULTE and "rapport" not in r, r)
r = rep("rapport technique")
verif("rapport adulte : Markdown masqué", r.get("rapport", "").startswith("# Rapport technique") and "Zorbaxe" not in r["rapport"] and "Geste conseillé" in r["rapport"] and "délai dépassé" in r["rapport"], r.get("rapport", "")[:200])
os.remove(REL_A)
r = rep("qu'est-ce qui ne va pas ?"); r2 = rep("rapport technique")
verif("relevé absent : non mesuré, jamais une bonne nouvelle", "non mesuré" in r["message"] and "non mesuré" in r2["message"] and "rapport" not in r2, (r, r2))
ecrire(REL_A, {"quand": int(now) - 5 * 3600, "bilan": bilan, "erreurs": erreurs})
verif("relevé vieux (5 h) : non mesuré", "non mesuré" in rep("qu'est-ce qui ne va pas ?")["message"])
ecrire(REL_A, {"quand": int(now), "bilan": {"quand": now - 9 * 3600, "lignes": bilan["lignes"]}, "erreurs": erreurs})
verif("bilan vieux : ne dit pas que tout va bien", "bonne" not in rep("diagnostic")["message"] and "non mesuré" in rep("diagnostic")["message"])
verif("aucune route d'exécution créée", "/w/assistant/executer" not in open(APP + "/assistant.py", encoding="utf-8").read() and not hasattr(VA, "executer"))
js = open(APP + "/assistant_plus.js", encoding="utf-8").read()
verif("JS : textContent seulement", "innerHTML" not in js and "textContent" in js)
assistant.mod = orig_mod

print("foyer : %d ok, %d échec(s)" % (ok, ko))
sys.exit(1 if ko else 0)
