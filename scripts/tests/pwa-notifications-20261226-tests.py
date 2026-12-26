#!/usr/bin/env python3
"""pwa-suite-20261224, lot Notifications (26/12) : centre (/w/notifications), gestes « lu », « Cette nuit » (/w/nuit), adresse et essai du module push.
Essai HORS LIGNE : dossier temporaire, faux gestionnaire ; aucune requête, aucun abonnement, aucun envoi.
Usage : python3 -I pwa-notifications-20261226-tests.py [DOSSIER_APP]"""
import json, os, shutil, sys, tempfile, time, types

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


D = tempfile.mkdtemp(prefix="pwa-notifs-")
NO, NU = D + "/intelligence/notifications", D + "/intelligence/decisions/nuits"
for x in (NO + "/preferences", NU, D + "/fonctions"):
    os.makedirs(x)
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=D + "/fonctions", DEMANDES_HOTES_SUPP="exemple:8484,exemple.essai.ts.net:8484")
sys.path.insert(0, APP)
sys.dont_write_bytecode = True


def ecrire(ch, d):
    with open(ch, "w", encoding="utf-8") as h:
        h.write(d if isinstance(d, str) else json.dumps(d))


class Foyer(types.ModuleType):
    pid = "parent"

    def qui(self):
        return self.pid

    def enfant(self, p):
        return p == "enfants"


FO = Foyer("foyer")
sys.modules["foyer"] = FO


class H:
    def __init__(self, chemin, corps=None, essai=False, entete=True, web=True, impose=None):
        self.path, self.corps, self.web, self.impose, self.rep = chemin, corps, web, impose, None
        self.headers = {"Content-Type": "application/json"}
        if entete:
            self.headers["X-Requested-With"] = "demandes"
        if essai:
            self.headers["X-Essai-Navigateur"] = "1"

    def exiger_web(self):
        if not self.web:
            self.rep = (401, {})
        return self.web

    def profil_impose(self):
        return self.impose

    def origine_ok(self):
        return True

    def corps_json(self, brut=False):
        return self.corps

    def envoyer(self, code, d, *a, **k):
        self.rep = (code, d)


import notifs, push, une  # noqa: E402


def appel(ch, corps=None, **k):
    h = H(ch, corps, **k)
    pris = notifs.route(h, "GET" if corps is None else "POST", ch.split("?")[0])
    return h.rep if pris else None


def gestes():
    try:
        return sorted(os.listdir(NO + "/decisions"))
    except OSError:
        return []


T = time.localtime()
MIDI = time.mktime((T.tm_year, T.tm_mon, T.tm_mday, 12, 0, 0, 0, 0, -1))
PASSE = min(MIDI, time.time() - 5)   # avant midi, « midi » serait dans le futur et « tout lu » ne le couvrirait pas


def e(i, ty="arrivee", quand=None, **k):
    return dict({"id": "id-%03d" % i, "type": ty, "titre": "Titre %d" % i, "phrase": "« Titre %d » : S01E02 arrivé." % i, "genre": "tv", "tmdb": i, "quand": quand or PASSE, "lu": False, "lien": "#fiche/tv/%d" % i}, **k)


try:
    # ---- tolérance
    r = appel("/w/notifications")
    verifier("journal absent : liste vide, 200", r[0] == 200 and r[1]["groupes"] == [] and r[1]["non_lus"] == 0, r)
    for mauvais in ("", "[]", "3", '{"elements": 4}', '{"elements": [1, null, {"id": 5}, {"id": "abcd", "quand": "hier", "titre": "x"}]}', '{"elements": [{"id": "abcd", "quand": true, "titre": "x"}]}'):
        ecrire(NO + "/parent.json", mauvais)
        r = appel("/w/notifications")
        verifier("journal abîmé (%s) : liste vide" % mauvais[:24], r[0] == 200 and r[1]["total"] == 0, r)
    # ---- regroupement, mots, pages
    L = [e(i) for i in range(5)] + [e(10, "sortie"), e(11, "probleme", grave=True, genre=None, tmdb=None, lien="javascript:alert(1)"), e(12, "inconnu"), e(13, "montee", MIDI - 86400)] + [e(100 + i, "episode" if i % 2 else "date", MIDI - 86400 * (3 + i)) for i in range(30)]
    ecrire(NO + "/parent.json", {"profil": "parent", "genere": time.time() - 60, "elements": L})
    r = appel("/w/notifications")[1]
    j = r["groupes"][0]
    g = [x for x in j["items"] if x.get("groupe")]
    verifier("jours en toutes lettres", [x["jour"] for x in r["groupes"]][:2] == ["Aujourd'hui", "Hier"], [x["jour"] for x in r["groupes"]])
    verifier("5 arrivées le même jour : une ligne dépliable", len(g) == 1 and g[0]["titre"] == "5 arrivées chez toi" and len(g[0]["items"]) == 5, g)
    x = [x for x in j["items"] if x["id"] == "id-010"][0]
    verifier("phrase sans titre répété, S1 · É2", x["phrase"] == "S1 · É2 arrivé.", x)
    p_ = [x for x in j["items"] if x["type"] == "probleme"][0]
    verifier("lien d'un autre genre jamais transmis", p_["lien"] == "" and p_["grave"] is True, p_)
    verifier("type inconnu rangé en info", any(x["type"] == "info" for x in j["items"]))
    verifier("pages de 20 lignes", sum(len(k["items"]) for k in r["groupes"]) == 20 and r["suite"] == 20, r["suite"])
    ids, dep = [], 0
    while dep is not None:
        q = appel("/w/notifications?depuis=%d" % dep)[1]
        ids += [y["id"] for k in q["groupes"] for z in k["items"] for y in (z.get("items") or [z])]
        dep = q["suite"]
    verifier("toutes les pages : chaque élément une seule fois", len(ids) == len(set(ids)) == len(L), len(ids))
    verifier("paramètre aberrant : première page", appel("/w/notifications?depuis=-3")[1]["suite"] == 20 and appel("/w/notifications?depuis=zz")[1]["suite"] == 20)
    ecrire(NO + "/preferences/parent.json", {"types": {"sortie": False, "probleme": False}})
    r = appel("/w/notifications")[1]
    ty = {x["type"] for k in r["groupes"] for x in k["items"]}
    verifier("type coupé retiré, panne grave gardée", "sortie" not in ty and "probleme" in ty, ty)
    os.rename(NO + "/preferences/parent.json", NO + "/preferences/parent.json.vu")
    # ---- lot ensemble2 : proposition « À voir ensemble », visible même quand le profil a coupé les informations
    ecrire(NO + "/parent.json", {"profil": "parent", "genere": time.time() - 60, "elements": L + [e(200, "ensemble", titre="Le Film", phrase="Camille te propose « Le Film » à voir ensemble.", genre="movie", tmdb=70, lien="#fiche/movie/70")]})
    ecrire(NO + "/preferences/parent.json", {"types": {"info": False}})
    r = appel("/w/notifications")[1]
    pr = [y for k in r["groupes"] for z in k["items"] for y in (z.get("items") or [z]) if y["id"] == "id-200"]
    verifier("proposition à voir ensemble : affichée avec son type, son lien et sa phrase, même infos coupées", [(x["type"], x["lien"], x["phrase"]) for x in pr] == [("ensemble", "#fiche/movie/70", "Camille te propose « Le Film » à voir ensemble.")], pr)
    ty = {y["type"] for k in r["groupes"] for z in k["items"] for y in (z.get("items") or [z])}
    verifier("… les types inconnus restent rangés en info, donc coupés avec elles", "info" not in ty, ty)
    verifier("type inconnu de la page (icône) : repli sur celle des informations, aucun fichier servi changé", 'ICO[x.type]||"info"' in open(os.path.join(APP, "notifs.js"), encoding="utf-8").read())
    os.rename(NO + "/preferences/parent.json", NO + "/preferences/parent.json.vu2")
    ecrire(NO + "/parent.json", {"profil": "parent", "genere": time.time() - 60, "elements": L})
    # ---- gestes
    n0 = appel("/w/notifications")[1]["non_lus"]
    r = appel("/w/notifications/lu", {"ids": ["id-010", "../x", 4]})
    f = gestes()
    d = json.load(open(NO + "/decisions/" + f[0]))
    verifier("« lu » : un fichier, identifiants filtrés, date en nombre", len(f) == 1 and d["ids"] == ["id-010"] and d["action"] == "lu" and d["profil"] == "parent" and isinstance(d["quand"], int), d)
    verifier("« lu » visible tout de suite", r[1]["non_lus"] == n0 - 1, r)
    r = appel("/w/notifications/lu", {"ids": ["id-010"], "lu": False})
    verifier("« non lu » : visible tout de suite", r[1]["non_lus"] in (n0, n0 - 1) and len(gestes()) == 2, r)
    r = appel("/w/notifications/lu", {"tout": True})
    verifier("« tout lu »", r[1]["non_lus"] == 0 and any(json.load(open(NO + "/decisions/" + x)).get("action") == "tout_lu" for x in gestes()), r)
    n = len(gestes())
    verifier("essai de navigateur : rien n'est écrit", appel("/w/notifications/lu", {"tout": True}, essai=True)[1]["simule"] and len(gestes()) == n)
    verifier("sans l'en-tête de la page : refusé", appel("/w/notifications/lu", {"tout": True}, entete=False)[0] == 403 and len(gestes()) == n)
    verifier("corps abîmé : 400, rien d'écrit", all(appel("/w/notifications/lu", c)[0] == 400 for c in ([], "x", {}, {"ids": 3}, {"ids": [None]}, {"tout": 1})) and len(gestes()) == n)
    verifier("sans accès : 401", appel("/w/notifications", web=False)[0] == 401)
    FO.pid = "camille"
    verifier("autre profil : ses propres données", appel("/w/notifications")[1]["total"] == 0)
    FO.pid = "../../x"
    verifier("nom de profil aberrant : aucun chemin construit", appel("/w/notifications")[0] == 200)
    FO.pid = "parent"
    # ---- nuit
    verifier("aucune nuit : vide", appel("/w/nuit")[1] == {"ok": True, "nuit": None, "nuits": []}, appel("/w/nuit"))
    ecrire(NU + "/index.json", {"nuits": [{"nuit": "2026-12-25", "close": False, "resume_court": "en cours"}, {"nuit": "2026-12-24", "close": True, "resume_court": "2 films"}, {"nuit": "../x"}, 4]})
    dec = {"quand": 1, "cle": "film-12", "titre": "Dune (2021)", "effet": "ameliore", "pourquoi": "Amélioré parce que."}
    ecrire(NU + "/2026-12-24.json", {"close": True, "resume": {"phrase": "2 films améliorés.", "faits": [{"texte": "2 films améliorés"}, 3]}, "plafond": None, "decisions": [dec, dec, dict(dec, cle="serie-s-8", titre="?"), dict(dec, effet="mystere", cle="film-13"), None]})
    r = appel("/w/nuit")[1]
    verifier("dernière nuit close par défaut", r["nuit"]["nuit"] == "2026-12-24" and r["nuit"]["libelle"] == "Nuit du jeudi 24 décembre" and len(r["nuits"]) == 2, r)
    verifier("décisions groupées, sans doublon ni titre inconnu", [(k["titre"], [x["titre"] for x in k["items"]]) for k in r["nuit"]["groupes"]] == [("Amélioré", ["Dune"]), ("Autres", ["Dune"])], r["nuit"]["groupes"])
    verifier("date aberrante : pas de nuit, 200", all(appel("/w/nuit?date=" + x)[1]["nuit"] is None for x in ("../../etat", "2026-13-99", "2020-01-01")))
    for m in ("[]", "4", '{"resume": 3, "decisions": {"a": 1}, "plafond": []}'):
        ecrire(NU + "/2026-12-24.json", m)
        verifier("nuit abîmée (%s) : 200" % m[:12], appel("/w/nuit?date=2026-12-24")[0] == 200)
    verifier("profil Enfants : aucune nuit", appel("/w/nuit", impose="enfants")[1]["nuits"] == [])
    # ---- push : adresse, essai
    verifier("adresse sécurisée tirée des noms admis", push.etat("parent", False, "")["adresse"] == "https://exemple.essai.ts.net:8484")
    h = H("/w/push/essai", {"appareil": "abcd"}, essai=True)
    push.route(h, "POST", "/w/push/essai")
    verifier("push : un essai de navigateur n'enregistre rien", h.rep[1]["ok"] is False and not os.path.exists(D + "/push"), h.rep)
    h = H("/w/push/preferences", {"types": {"nuit": False}}, essai=True)
    push.route(h, "POST", "/w/push/preferences")
    verifier("push : réglages intacts pendant un essai", not os.path.exists(NO + "/preferences/parent.json"))
    # ---- la une : jour calendaire
    verifier("« Arrivé hier » dès le lendemain", une.arrive_txt(MIDI - 14 * 3600, MIDI - 2 * 3600) == "Arrivé hier", une.arrive_txt(MIDI - 14 * 3600, MIDI - 2 * 3600))
    verifier("« Arrivé cette nuit », « aujourd'hui »", (une.arrive_txt(MIDI - 9 * 3600, MIDI), une.arrive_txt(MIDI - 3600, MIDI)) == ("Arrivé cette nuit", "Arrivé aujourd'hui"))
    # ---- branchement
    P = lambda n: open(os.path.join(APP, n), encoding="utf-8").read()
    s, h_, w = P("serveur.py"), P("page.html"), P("sw.js")
    verifier("serveur : modules et scripts branchés", all(x in s for x in ("import notifs", "import push", '"/notifs.js"', '"/push.js"')) and s.count("notifs.route(") == 2 and s.count("push.route(") == 2)
    verifier("page : scripts chargés", "/notifs.js" in h_ and "/push.js" in h_)
    verifier("service worker : réception et toucher d'une notification", 'addEventListener("push"' in w and 'addEventListener("notificationclick"' in w)
    verifier("permission demandée sans attente avant", "function activer(bloc){\n  const cle=ETAT&&ETAT.cle;if(!cle)return;\n  Notification.requestPermission()" in P("push.js"))
    # ---- adresse ouverte par une notification : la fiche dans la page, jamais un outil ni une adresse de la maison
    import re
    m = re.search(r"def lien_fiche\(.*?\n    return [^\n]+\n", s, re.S)
    g = {"re": re, "PUBLIC": "https://poste.exemple:8484"}
    exec(m.group(0) if m else "lien_fiche = lambda *a: ''", g)
    f = g["lien_fiche"]
    verifier("« Disponible » ouvre la fiche du titre", (f("movie", 27205), f("tv", "1399"), f("movie", None), f("tv", "1/../x")) ==
             ("https://poste.exemple:8484/#fiche/movie/27205", "https://poste.exemple:8484/#fiche/tv/1399", "https://poste.exemple:8484/", "https://poste.exemple:8484/"))
    verifier("aucun outil d'administration dans les liens", "PUBLIC_ARR" not in s and not re.search(r"10\.0\.0\.238:(7878|8989|9696|6767)", s))
    aj = w[w.index('addEventListener("push"'):]
    verifier("notification push : adresse relative à l'application", not re.search(r"https?://", aj) and "10.0.0" not in aj, aj[:200])
finally:
    shutil.rmtree(D, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
