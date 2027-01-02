#!/usr/bin/env python3
"""v102 page, invités : garde unique en LISTE BLANCHE en tête de do_POST, rejouée par le VRAI serveur.py (faux Radarr, Sonarr, Ombi, Kodi ; réseau privé).
Pour chaque profil inv-… (actif adulte, actif « enfants », expiré, en attente, inconnu) et CHAQUE route citée dans l'application (POST), plus toutes les actions de
/w/action et les autres méthodes HTTP : seule la liste blanche passe ; le reste = 403 « Ce profil ne peut pas modifier la médiathèque. » sans aucune écriture
(Radarr/Sonarr, Kodi, données). Adulte et Enfants : mêmes réponses qu'avant la correction (serveur de la révision BASE, comparé route par route).
usage : python3 scripts/tests/v102-page-invites-test.py [--app <dossier>]   (réseau privé : unshare relancé tout seul)"""
import importlib.util, json, os, re, shutil, subprocess, sys, tempfile, threading, time, hmac, hashlib
ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
BASE = "987f67c"        # révision AVANT la garde unique (fusion du 02/01/2027) : référence pour « rien ne change pour un adulte ni pour Enfants »
src = open(os.path.join(ICI, "pwa-routes-tests.py"), encoding="utf-8").read().split("\ndef main():")[0]
g = {"__file__": os.path.abspath(__file__), "__name__": "harnais"}
exec(compile(src, "harnais", "exec"), g)        # harnais des routes : faux services, serveur isolé, requêtes (se relance seul dans un réseau privé)
req, verif = g["req"], g["verif"]
MSG = "Ce profil ne peut pas modifier la médiathèque."
FILM = {"id": 1, "title": "Film Fictif", "tmdbId": 438631, "year": 2021, "hasFile": True, "monitored": True, "added": "2026-01-01T00:00:00Z", "path": "/data/library/movies/Film Fictif",
        "movieFile": {"id": 5, "path": "/data/library/movies/Film Fictif/f.mkv", "relativePath": "f.mkv", "size": 1000}, "statistics": {}, "genres": ["Animation"], "images": []}
SERIE = {"id": 2, "title": "Serie Fictive", "tmdbId": 1396, "tvdbId": 77, "year": 2020, "monitored": True, "added": "2026-01-01T00:00:00Z", "path": "/data/library/tv/Serie",
         "statistics": {"episodeFileCount": 2, "episodeCount": 2}, "seasons": [], "genres": ["Animation"], "images": []}
ECRITURES = []          # (méthode, chemin) reçus par les faux Radarr/Sonarr/Ombi/Prowlarr qui ne sont pas des lectures
KODI_LECTURE = ("VideoLibrary.Get", "Player.Get", "Application.Get", "JSONRPC", "Files.Get", "GUI.Get", "System.Get", "Favourites.Get", "Profiles.Get", "XBMC.Get")


class Faux2(g["BaseHTTPRequestHandler"]):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def rep(self, code, corps):
        b = json.dumps(corps).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def reponse(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n: self.rfile.read(n)
        p = g["urllib"].parse.urlsplit(self.path).path.rstrip("/")
        if self.command != "GET":
            ECRITURES.append((self.command, p))
        if p.endswith("/queue"): return self.rep(200, {"records": [], "totalRecords": 0})
        if p.endswith("/queue/details"): return self.rep(200, [])
        if p.endswith("/movie"): return self.rep(200, [FILM])
        if p.endswith("/movie/1"): return self.rep(200, FILM)
        if p.endswith("/series"): return self.rep(200, [SERIE])
        if p.endswith("/series/2"): return self.rep(200, SERIE)
        if p.endswith("/system/status"): return self.rep(200, {"version": "0"})
        return self.rep(200, [] if self.command == "GET" else {})
    do_GET = do_POST = do_PUT = do_DELETE = reponse


def chemins_app(app):
    """Toutes les routes /w, /a, /api citées dans l'application."""
    t = "".join(open(os.path.join(app, f), encoding="utf-8").read() for f in sorted(os.listdir(app)) if f.endswith(".py"))
    out = sorted(set(re.findall(r'"(/(?:w|a|api)/[A-Za-z0-9_./-]+)"', t)))
    return [p + "x" if p.endswith("/") else p for p in out if not p.startswith("/api/v")]


CORPS = {"action": "supprimer", "type": "movie", "tmdb": 438631, "id": 1, "profil": "parent", "niveau": "adore", "cmd": "section", "section": "films", "texte": "x",
         "confirme": True, "travail": "0" * 32, "saison": 1, "episode": 1, "s": 1, "e": 1}
ACTIONS = ["demander", "prevenir", "ignorer", "liste_ajouter", "liste_retirer", "liste_auto", "relancer", "annuler", "supprimer", "garder", "ameliorer", "telecharger",
           "menage_garder", "menage_supprimer", "menage_reglage", "pause_reprendre", "pause_arreter", "lire", "pause", "volume", "inconnue"]


def instantane(D):
    out = {}
    for r, _, fs in os.walk(os.path.join(D, "data")):
        for f in fs:
            if f.endswith((".lock", ".log")): continue
            p = os.path.join(r, f)
            try: st = os.stat(p); out[p] = (st.st_size, st.st_mtime_ns)
            except OSError: pass
    return out


def ecrit_kodi(etat, debut):
    return [m for m, _ in etat["appels"][debut:] if not m.startswith(KODI_LECTURE)]


def simple(st, txt):
    try:
        d = json.loads(txt)
        return (st, d.get("ok"), d.get("refuse"), str(d.get("message") or d.get("erreur") or "")[:70]) if isinstance(d, dict) else (st, type(d).__name__)
    except ValueError:
        return (st, txt[:40])


def jeu_de_requetes(app):
    R = []
    for p in chemins_app(app):
        R.append(("POST", p, CORPS))
    for a in ACTIONS:
        R.append(("POST", "/w/action", dict(CORPS, action=a)))
    for a in ("lire", "pause", "reprendre", "stop", "avancer", "reculer", "audio", "soustitres", "etat", "inconnue"):
        R.append(("POST", "/w/tv", {"action": a, "type": "movie", "tmdb": 438631}))
    for c in ("haut", "ok", "pause", "stop", "volume_plus", "volume_moins", "muet", "audio", "soustitres", "suivant", "passer_intro", "section", "aller", "bascule", "texte", "inconnue"):
        R.append(("POST", "/w/tv/rc", {"cmd": c, "section": "films", "texte": "x"}))
    for m in ("PUT", "DELETE", "PATCH", "OPTIONS"):
        R.append((m, "/w/action", CORPS))
    R.append(("POST", "/a/garder/abc.def", CORPS)); R.append(("POST", "/webhook/radarr", CORPS))
    return R


def cookie_enfants():
    return {"Cookie": "dprofil=enfants." + hmac.new(g["SECRET"].encode(), b"profil|enfants", hashlib.sha256).hexdigest()[:32], "X-Profil": "enfants"}


def passe_liste_blanche(etat_inv, m, p, c):
    """Ce que la garde laisse passer (= pas la réponse 403 de la garde) pour un invité."""
    if p == "/w/profil": return True
    if etat_inv != "actif" or m != "POST": return False
    if p in ("/w/seance/preparer", "/w/seance/lancer"): return True
    if p == "/w/tv": return c.get("action") in ("lire", "pause", "reprendre", "stop", "avancer", "reculer", "audio", "soustitres", "etat")
    if p == "/w/tv/rc": return c.get("cmd") in ("haut", "bas", "gauche", "droite", "ok", "retour", "accueil", "menu", "infos", "pause", "reprendre", "stop", "avancer", "reculer",
                                                "volume_plus", "volume_moins", "muet", "audio", "soustitres", "suivant", "passer_intro")
    return False


def session(app, essais_invites=True, reference=None):
    """Lance le serveur `app`, rejoue tout ; -> (tableau route/profil, réponses adulte et Enfants)."""
    g["ARGS"].app = app
    g["D"] = tempfile.mkdtemp(prefix="v102-invites-")
    g["MODE"]["arr"] = "ok"
    srv = g["Serveur"](kodi=True)
    tab, rep_ref = {}, {}
    try:
        R = jeu_de_requetes(app)
        ent = {"parent": {"X-Profil": "parent"}, "sans": {}, "enfants": cookie_enfants()}
        for nom, h in ent.items():
            for m, p, c in R:
                st, txt, _ = req(m, p, corps=c, entetes=dict(h), delai=40)
                rep_ref[(nom, m, p, json.dumps(c, sort_keys=True))] = simple(st, txt)
        if not essais_invites:
            return tab, rep_ref
        ids = {}
        for nom, corps in (("actif", {"nom": "A", "heures": 3}), ("actif_enfants", {"nom": "E", "heures": 3, "filtre": "enfants"}), ("expire", {"nom": "X", "heures": 0.0008})):
            st, txt, _ = req("POST", "/w/foyer/invites", corps=corps, entetes={"X-Profil": "parent"})
            verif("création d'un invité %s par un adulte" % nom, st == 200 and json.loads(txt).get("ok"), txt[:200])
            ids[nom] = json.loads(txt)["id"]
        chemin_inv = os.path.join(g["D"], "data", "profils", "invites.json")
        d = json.load(open(chemin_inv)); d["profils"].append({"id": "inv-attente", "nom": "P", "cree": time.time() + 3600, "fin": time.time() + 7200, "filtre": "parent"})
        json.dump(d, open(chemin_inv, "w"))
        ids["attente"], ids["inconnu"] = "inv-attente", "inv-zzzz9"
        time.sleep(4)
        st, txt, _ = req("GET", "/w/foyer/invites", entetes={"X-Profil": "parent"})
        actifs = [x["id"] for x in json.loads(txt)["invites"]]
        verif("l'invité expiré n'est plus dans la liste, les deux actifs y sont", ids["expire"] not in actifs and ids["actif"] in actifs and ids["actif_enfants"] in actifs, actifs)
        for nom, ident in ids.items():
            etat = "actif" if nom.startswith("actif") else nom
            h = {"X-Profil": ident}
            bloques = passes = 0
            for m, p, c in R:
                a, n0, k0 = instantane(g["D"]), len(ECRITURES), len(g["KODI"]["appels"])
                st, txt, _ = req(m, p, corps=c, entetes=dict(h), delai=40)
                tab[(nom, m, p, json.dumps(c, sort_keys=True))] = simple(st, txt)
                if passe_liste_blanche(etat, m, p, c):
                    passes += 1
                    verif("%s : %s %s %s passe la garde (liste blanche)" % (nom, m, p, c.get("action") or c.get("cmd") or ""), MSG not in txt, txt[:120])
                else:
                    bloques += 1
                    ecr = ECRITURES[n0:]; kw = ecrit_kodi(g["KODI"], k0); chg = [os.path.basename(k) for k, v in instantane(g["D"]).items() if a.get(k) != v]
                    ok = (st == 403 and MSG in txt) if m in ("POST",) else st in (403, 501, 405, 400)
                    if not ok or ecr or kw or chg:
                        verif("%s : %s %s %s refusé sans écriture" % (nom, m, p, c.get("action") or c.get("cmd") or ""), False, "%s %s | arr %s kodi %s données %s" % (st, txt[:100], ecr, kw, chg))
            verif("%s : %d routes refusées, %d passent (liste blanche), aucune écriture" % (nom, bloques, passes), True)
        # effets réels de la liste blanche pour un invité actif
        k0 = len(g["KODI"]["appels"]); req("POST", "/w/tv/rc", corps={"cmd": "volume_plus"}, entetes={"X-Profil": ids["actif"]})
        verif("invité actif : volume_plus atteint bien la télé", "Application.SetVolume" in ecrit_kodi(g["KODI"], k0), ecrit_kodi(g["KODI"], k0))
        k0 = len(g["KODI"]["appels"]); req("POST", "/w/tv/rc", corps={"cmd": "section", "section": "films"}, entetes={"X-Profil": ids["actif"]})
        verif("invité actif : « section » (navigation de la box) refusée, rien envoyé", not ecrit_kodi(g["KODI"], k0))
        st, txt, _ = req("POST", "/w/seance/lancer", corps={"type": "movie", "tmdb": 438631}, entetes={"X-Profil": ids["actif"]})
        verif("séance : le refus des invités du module est conservé", MSG not in txt and "adultes" in txt, txt[:150])
        st, txt, _ = req("POST", "/w/foyer/invites", corps={"nom": "Z", "heures": 1}, entetes={"X-Profil": ids["actif"]})
        verif("un invité ne crée pas d'invité", st == 403 and MSG in txt, txt[:120])
        st, txt, _ = req("POST", "/w/foyer/invites", corps={"nom": "Z", "heures": 1}, entetes=cookie_enfants())
        verif("Enfants ne crée pas d'invité", st == 403, txt[:120])
        # GET qui écrit
        for nom, ident in ids.items():
            a = instantane(g["D"]); st, txt, _ = req("GET", "/w/mobile/verifier?type=movie&tmdb=1", entetes={"X-Profil": ident})
            verif("%s : GET qui écrit (/w/mobile/verifier) refusé, rien d'écrit" % nom, st == 403 and a == instantane(g["D"]), (st, txt[:100]))
        # filtre Enfants imposé (invité expiré, en attente, inconnu, actif « enfants »)
        for nom in ("expire", "attente", "inconnu"):
            st, txt, _ = req("GET", "/w/profil", entetes={"X-Profil": ids[nom]})
            verif("%s : filtre Enfants imposé (GET /w/profil)" % nom, '"enfants"' in txt and "libre" not in txt, txt)
            st, txt, _ = req("GET", "/w/bilan?profil=parent", entetes={"X-Profil": ids[nom]})
            verif("%s : le catalogue d'un adulte n'est pas servi (bilan refusé ou vide)" % nom, st >= 400 or '"absent": true' in txt or '"absent":true' in txt, txt[:150])
        st, txt, _ = req("GET", "/w/profil", entetes={"X-Profil": ids["actif"]})
        verif("invité actif adulte : profil « libre » comme un adulte (filtre du titulaire)", "libre" in txt, txt)
        # deux créations dans la même seconde : identifiants uniques
        res = []
        ths = [threading.Thread(target=lambda: res.append(req("POST", "/w/foyer/invites", corps={"nom": "Couple", "heures": 1}, entetes={"X-Profil": "parent"}))) for _ in range(12)]
        [t.start() for t in ths]; [t.join(30) for t in ths]
        nouveaux = [json.loads(t)["id"] for s, t, _ in res if s == 200]
        verif("12 créations simultanées : 12 identifiants distincts, aucune refusée", len(nouveaux) == 12 == len(set(nouveaux)), [(s, t[:80]) for s, t, _ in res if s != 200])
        j = srv.lire_journal()
        verif("journal du serveur : aucune trace Python", "Traceback" not in j, j[j.find("Traceback"):j.find("Traceback") + 800])
    finally:
        srv.arreter()
    return tab, rep_ref


def main():
    faux = None
    g["Faux"] = Faux2
    faux = g["demarrer_faux"]()
    ksrv, ketat = importlib.util.module_from_spec(sp := importlib.util.spec_from_file_location("fk", os.path.join(ICI, "faux-kodi-telecommande.py"))), None
    sp.loader.exec_module(ksrv)
    _, etat = ksrv.demarrer(g["PORT_KODI"]); g["KODI"] = etat
    app = g["ARGS"].app
    tab, ref_nouveau = session(app)
    # tableau final route / profil (résumé)
    print("\nTableau final (statut le plus fréquent par profil ; « passe » = la garde laisse passer) :")
    for nom in ("actif", "actif_enfants", "expire", "attente", "inconnu"):
        L = [v for k, v in tab.items() if k[0] == nom]
        print("  invité %-14s : %d requêtes, %d × 403 garde, %d laissées passer" % (nom, len(L), sum(1 for v in L if v[0] == 403 and v[-1] == MSG), sum(1 for v in L if v[-1] != MSG)))
    # adulte et Enfants : mêmes réponses que la révision BASE
    tmp = tempfile.mkdtemp(prefix="v102-base-")
    try:
        subprocess.run("git -C %s archive %s config/demandes/app | tar -x -C %s" % (PILE, BASE, tmp), shell=True, check=True, capture_output=True)
        _, ref_base = session(os.path.join(tmp, "config", "demandes", "app"), essais_invites=False)
        diff = [(k, ref_base[k], ref_nouveau[k]) for k in ref_base if ref_base[k] != ref_nouveau.get(k)]
        verif("adulte, sans en-tête et Enfants : %d réponses identiques à la révision %s sur %d requêtes d'écriture" % (len(ref_base) - len(diff), BASE, len(ref_base)), not diff,
              "; ".join("%s -> %s / %s" % (k[:3], a, b) for k, a, b in diff[:6]))
    except subprocess.CalledProcessError:
        print("révision de référence %s introuvable : comparaison adulte et Enfants NON vérifiée" % BASE)
    shutil.rmtree(tmp, ignore_errors=True)
    print("\n%d vérifications, %d échec(s)%s" % (g["OK"] + g["KO"], g["KO"], (" : " + " | ".join(g["ECHECS"][:12])) if g["KO"] else ""))
    return 1 if g["KO"] else 0


if __name__ == "__main__":
    sys.exit(main())
