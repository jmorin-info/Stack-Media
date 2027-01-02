#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Essais HORS BOX de service.qui.regarde (profils-box-20261224) : aucune box, aucun Kodi.
- client contre un serveur FACTICE local (127.0.0.1, port libre) qui suit le contrat GET/POST /api/tv/profil : succès, 404 profil
  inconnu, 415 corps non JSON, 401 texte, station injoignable, délai dépassé, réponses mal formées ;
- règle d'ouverture automatique, couleurs, initiales, dernier état connu, propriétés de l'accueil ;
- déroulé complet de la fenêtre et du service avec des bouchons des modules xbmc* (tests/bouchons) ;
- journal : ni adresse, ni jeton, ni mot de passe.
Option : QR_STATION_REELLE=http://<serveur>:8480 ajoute UNE lecture (GET seulement) de la vraie route ; jamais de POST réel.
Usage : python3 -I essais_qui_regarde.py   (code de sortie 0 = tout est passé)"""
import http.server
import importlib
import json
import os
import shutil
import socket
import sys
sys.dont_write_bytecode = True   # aucun __pycache__ dans le kit (il serait copié sur la box)
import tempfile
import threading
import time
import unittest

ICI = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(os.path.dirname(os.path.dirname(ICI)), "service.qui.regarde")
RACINE = tempfile.mkdtemp(prefix="qr-essais.")
os.environ["QR_ADDON"], os.environ["QR_RACINE"] = ADDON, RACINE
sys.path[:0] = [os.path.join(ICI, "bouchons"), os.path.join(ADDON, "resources", "lib"), ADDON]
import xbmc, xbmcaddon, xbmcgui      # noqa: E402  (bouchons)
import quiregarde as Q               # noqa: E402
import fenetre as F                  # noqa: E402

PROFILS = [{"id": "alpha", "nom": "Alpha", "couleur": "laiton", "teinte": "#D4A54A", "enfant": False},
           {"id": "beta", "nom": "Béatrice", "couleur": "prune", "teinte": "#6E4A6B", "enfant": False},
           {"id": "petits", "nom": "Petits", "couleur": "bleu", "teinte": "#2B4A7A", "enfant": True}]


class Station:
    """Faux serveur de la page « Mes demandes » : mêmes formats et codes que plan/PROFILS-20261224.md § 3.3."""
    def __init__(self):
        self.tv = {"profil": None, "depuis": None, "par": None}
        self.retour_auto = False
        self.requetes = []          # (méthode, chemin, en-têtes, corps)
        self.lent = 0.0
        self.photos, self.image = {}, b"\xff\xd8essai\xff\xd9"      # 1.1.0 : {id: empreinte}
        self.mode = "normal"        # normal | 401 | 415 | texte | vide
        s = self
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass
            def _rep(self, code, obj, ct="application/json"):
                b = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
                self.send_response(code); self.send_header("Content-Type", ct); self.send_header("Content-Length", str(len(b)))
                try:
                    self.end_headers(); self.wfile.write(b)
                except (BrokenPipeError, ConnectionResetError):   # le client a abandonné (essai du délai) : normal
                    pass
            def do_GET(self):
                s.requetes.append(("GET", self.path, dict(self.headers), b""))
                if s.lent: time.sleep(s.lent)
                if self.path.startswith("/w/profils/photo?"):
                    return self._rep(200, s.image, "image/jpeg") if s.image else self._rep(404, {"ok": False})
                if self.path != "/api/tv/profil": return self._rep(404, {"erreur": "inconnu"})
                if s.mode == "401": return self._rep(401, b"Authentification requise", "text/plain; charset=utf-8")
                if s.mode == "texte": return self._rep(200, b"<html>portail</html>", "text/html")
                if s.mode == "vide": return self._rep(200, {"ok": True, "profil": "alpha", "profils": []})
                self._rep(200, s.vue())
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0); corps = self.rfile.read(n)
                s.requetes.append(("POST", self.path, dict(self.headers), corps))
                if s.lent: time.sleep(s.lent)
                if s.mode == "415" or "json" not in (self.headers.get("Content-Type") or ""):
                    return self._rep(415, {"ok": False, "erreur": "corps JSON attendu (Content-Type: application/json)"})
                if self.headers.get("Origin"): return self._rep(403, {"ok": False, "message": "requête refusée"})
                c = json.loads(corps or b"{}")
                if c.get("profil") not in [p["id"] for p in PROFILS]:
                    return self._rep(404, {"ok": False, "message": "Profil inconnu.", "profils": [p["id"] for p in PROFILS]})
                s.tv = {"profil": c["profil"], "depuis": int(time.time()), "par": c.get("par") or "box"}
                s.retour_auto = False
                self._rep(200, dict(s.vue(), ok=True))
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def vue(self):
        actif = "alpha" if (self.retour_auto or not self.tv["profil"]) else self.tv["profil"]
        nom = next(p["nom"] for p in PROFILS if p["id"] == actif)
        return {"ok": True, "profil": actif, "nom": nom, "enfant": actif == "petits", "choisi": self.tv["profil"],
                "depuis": self.tv["depuis"], "par": self.tv["par"], "retour_auto": self.retour_auto, "retour_h": 6.0,
                "profils": [{"id": p["id"], "nom": p["nom"], "teinte": p["teinte"], "enfant": p["enfant"], "photo": self.photos.get(p["id"], "")} for p in PROFILS]}

    def posts(self):
        return [json.loads(c) for m, _, _, c in self.requetes if m == "POST"]

    def fermer(self):
        self.srv.shutdown(); self.srv.server_close()


def port_ferme():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return "http://127.0.0.1:%d" % p


def remise_a_zero():
    Q._ETAT.update(muet_jusqua=0.0, origine_dite="")
    xbmc.JOURNAL.clear(); xbmc.BUILTINS.clear(); xbmcgui.NOTIFICATIONS.clear(); xbmcgui.OUVERTES.clear()
    xbmcgui.FENETRES.clear(); xbmcgui.SCENARIO["f"] = None
    xbmc.ETAT.update(lecture=False, abandon=False, conditions={"Window.IsActive(home)": True})
    xbmcaddon.REGLAGES.clear()
    shutil.rmtree(os.path.join(RACINE, "profile"), ignore_errors=True)


class Client(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.st = Station()

    @classmethod
    def tearDownClass(cls):
        cls.st.fermer()

    def setUp(self):
        remise_a_zero()
        self.st.tv = {"profil": None, "depuis": None, "par": None}; self.st.retour_auto = False
        self.st.mode, self.st.lent = "normal", 0.0; self.st.requetes.clear()

    def test_lecture_ok(self):
        e, code = Q.lire(self.st.base)
        self.assertEqual(code, 200)
        self.assertEqual([p["id"] for p in e["profils"]], ["alpha", "beta", "petits"])
        self.assertEqual((e["profil"], e["nom"], e["choisi"], e["retour_auto"]), ("alpha", "Alpha", None, False))
        self.assertTrue(e["profils"][2]["enfant"])
        h = self.st.requetes[0][2]
        self.assertNotIn("Authorization", h)                    # aucun jeton envoyé
        self.assertNotIn("Origin", h)

    def test_choix_ok(self):
        ok, e, code, msg = Q.choisir(self.st.base, "beta")
        self.assertTrue(ok); self.assertEqual(code, 200); self.assertEqual(e["profil"], "beta"); self.assertEqual(e["nom"], "Béatrice")
        m, chemin, h, corps = self.st.requetes[-1]
        self.assertEqual((m, chemin), ("POST", "/api/tv/profil"))
        self.assertEqual(json.loads(corps), {"profil": "beta", "par": "box"})
        self.assertIn("application/json", h.get("Content-Type"))
        self.assertNotIn("Authorization", h)

    def test_404_profil_inconnu(self):
        ok, e, code, msg = Q.choisir(self.st.base, "zorro")
        self.assertEqual((ok, e, code), (False, None, 404))
        self.assertIn("inconnu", msg)
        self.assertFalse(Q.station_muette())                     # la station répond : pas rendue muette

    def test_identifiant_invalide_pas_envoye(self):
        ok, _, code, _ = Q.choisir(self.st.base, "../Etc")
        self.assertEqual((ok, code), (False, 0))
        self.assertEqual(self.st.requetes, [])

    def test_415(self):
        self.st.mode = "415"
        ok, e, code, msg = Q.choisir(self.st.base, "beta")
        self.assertEqual((ok, code), (False, 415)); self.assertIn("415", msg)

    def test_client_envoie_toujours_du_json(self):
        """Le faux serveur répond 415 sans Content-Type JSON : le client ne le déclenche jamais."""
        for pid in ("alpha", "beta", "petits"):
            self.assertEqual(Q.choisir(self.st.base, pid)[2], 200)

    def test_401_texte(self):
        self.st.mode = "401"
        e, code = Q.lire(self.st.base)
        self.assertEqual((e, code), (None, 401))

    def test_reponses_mal_formees(self):
        for mode in ("texte", "vide"):
            self.st.mode = mode
            self.assertIsNone(Q.lire(self.st.base)[0], mode)
        self.assertIsNone(Q.nettoyer({"ok": True, "profil": "x", "profils": "pas une liste"}))
        e = Q.nettoyer({"ok": True, "profil": "ok-1", "profils": [
            {"id": "ok-1", "nom": "Un", "teinte": "rouge"}, {"id": "Mauvais", "nom": "X"}, {"id": "ok-2", "nom": ""},
            "texte", {"id": "ok-1", "nom": "Doublon"}, {"id": "ok-3", "nom": "N" * 50, "teinte": "#abcdef", "enfant": "oui"}]})
        self.assertEqual([p["id"] for p in e["profils"]], ["ok-1", "ok-3"])
        self.assertEqual(e["profils"][0]["teinte"], Q.TEINTE_DEFAUT)
        self.assertEqual(len(e["profils"][1]["nom"]), 20)
        self.assertFalse(e["profils"][1]["enfant"])               # seul le booléen true compte
        self.assertIsNone(Q.nettoyer({"ok": True, "profil": "absent", "profils": [{"id": "ok-1", "nom": "Un"}]}))
        many = [{"id": "p%02d" % i, "nom": "P%d" % i} for i in range(40)]
        self.assertEqual(len(Q.nettoyer({"ok": True, "profil": "p00", "profils": many})["profils"]), Q.MAX_PROFILS)

    def test_injoignable(self):
        base = port_ferme()
        t = time.time()
        e, code = Q.lire(base)
        self.assertEqual((e, code), (None, 0))
        self.assertLess(time.time() - t, 1.5)
        self.assertTrue(Q.station_muette())
        n1 = len([m for _, m in xbmc.JOURNAL if "injoignable" in m])
        Q.lire(base)                                              # 2e échec : pas de 2e ligne d'information
        n2 = len([m for _, m in xbmc.JOURNAL if "injoignable" in m])
        self.assertEqual((n1, n2), (1, 1))

    def test_delai_depasse(self):
        self.st.lent = 4.0
        t = time.time()
        e, code = Q.lire(self.st.base, delai=1.0)
        self.assertEqual((e, code), (None, 0))
        self.assertLess(time.time() - t, 2.0)
        t = time.time()
        e, code = Q.lire(self.st.base)                           # délai par défaut : 2 s
        self.assertLess(time.time() - t, 2.6)
        self.st.lent = 0.0

    def test_adresse(self):
        self.assertEqual(Q.adresse(), "")
        xbmcaddon.REGLAGES["plugin.video.mes.demandes"] = {"service_url": "http://exemple.invalid:8480/", "service_token": "SECRETJETON"}
        self.assertEqual(Q.adresse(), "http://exemple.invalid:8480")
        xbmcaddon.REGLAGES["service.qui.regarde"] = {"adresse": "http://autre.invalid:8480"}
        self.assertEqual(Q.adresse(), "http://autre.invalid:8480")
        xbmcaddon.REGLAGES.clear()
        f = os.path.join(RACINE, "masterprofile", "profiles/home/addon_data/plugin.video.mes.demandes/settings.xml")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w") as fh:
            fh.write('<settings version="2"><setting id="service_url">http://maison.invalid:8480</setting>'
                     '<setting id="service_token">SECRETJETON</setting></settings>')
        self.assertEqual(Q.adresse(), "http://maison.invalid:8480")
        os.remove(f)
        tout = " ".join(m for _, m in xbmc.JOURNAL)
        self.assertNotIn("invalid", tout); self.assertNotIn("SECRETJETON", tout)

    def test_regle_ouverture(self):
        e = {"retour_auto": False, "choisi": "beta", "par": "pwa"}
        n = 10_000_000
        self.assertEqual(Q.faut_ouvrir(e, n, 0, False)[0], False)                       # choix récent (PWA) : rien
        self.assertEqual(Q.faut_ouvrir(dict(e, retour_auto=True), n, 0, False)[0], True)  # expiré : proposé
        self.assertEqual(Q.faut_ouvrir(dict(e, choisi=None), n, 0, False)[0], True)      # jamais choisi : proposé
        self.assertEqual(Q.faut_ouvrir(dict(e, retour_auto=True), n, 0, True)[0], False)  # lecture : jamais
        self.assertEqual(Q.faut_ouvrir(dict(e, retour_auto=True), n, n - 60, False)[0], False)   # déjà proposé il y a 1 min
        self.assertEqual(Q.faut_ouvrir(dict(e, retour_auto=True), n, n - 3600, False)[0], True)
        self.assertEqual(Q.faut_ouvrir(dict(e, retour_auto=True), n, 0, False, auto_actif=False)[0], False)
        self.assertEqual(Q.faut_ouvrir(None, n, 0, False)[0], False)                    # station injoignable : rien

    def test_couleurs_initiales(self):
        self.assertEqual(Q.couleur_kodi("#d4a54a"), "FFD4A54A")
        self.assertEqual(Q.couleur_kodi("n'importe"), "FF4A5A6E")
        self.assertEqual(Q.couleur_initiale("#D4A54A"), "FF15100A")     # laiton : texte foncé (comme la page)
        self.assertEqual(Q.couleur_initiale("#6E4A6B"), "FFFFFFFF")
        self.assertEqual(Q.initiale(" élodie"), "É"); self.assertEqual(Q.initiale(""), "?")
        self.assertEqual(Q.bonjour("Béatrice"), "Bonjour Béatrice")

    def test_dernier_etat(self):
        e, _ = Q.lire(self.st.base)
        Q.garder(e)
        d = Q.dernier()
        self.assertEqual(d["profil"], "alpha"); self.assertIsInstance(d["lu"], int)
        p = Q.proprietes(d, joignable=False)
        self.assertEqual((p["Nom"], p["Initiale"], p["Teinte"], p["TexteInitiale"], p["Etat"]), ("Alpha", "A", "FFD4A54A", "FF15100A", "ancien"))
        self.assertEqual(Q.proprietes(None)["Nom"], "")


def scenario_choisir(index):
    def f(w):
        w.getControl(F.LISTE).selectItem(index)
        w.onAction(xbmcgui.Action(xbmcgui.ACTION_MOVE_DOWN))
        w.onClick(F.LISTE)
    return f


def scenario_retour(w):
    w.onAction(xbmcgui.Action(xbmcgui.ACTION_NAV_BACK))


def scenario_attendre(w):
    w._fil.join(5)


class Fenetre(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.st = Station()

    @classmethod
    def tearDownClass(cls):
        cls.st.fermer()

    def setUp(self):
        remise_a_zero()
        xbmc.ETAT["sommeil_max"] = 0.01
        self.st.tv = {"profil": None, "depuis": None, "par": None}; self.st.retour_auto = False
        self.st.mode, self.st.lent = "normal", 0.0; self.st.requetes.clear()
        xbmcaddon.REGLAGES["plugin.video.mes.demandes"] = {"service_url": self.st.base}

    def accueil(self, k):
        return xbmcgui.Window(10000).getProperty("QuiRegarde." + k)

    def test_choix_une_pression(self):
        xbmcgui.SCENARIO["f"] = scenario_choisir(1)
        F.ouvrir(ADDON)
        w = xbmcgui.OUVERTES[0]
        lst = w.getControl(F.LISTE)
        self.assertEqual([i.label for i in lst.items], ["Alpha", "Béatrice", "Petits"])
        self.assertEqual([i.getProperty("actif") for i in lst.items], ["1", "", ""])        # profil actif coché
        self.assertEqual([i.getProperty("initiale") for i in lst.items], ["A", "B", "P"])
        self.assertEqual(lst.items[1].getProperty("teinte"), "FF6E4A6B")
        self.assertEqual(lst.items[2].getProperty("enfant"), "1")
        self.assertEqual(w.focus, F.LISTE)
        self.assertEqual(lst.h, 3 * F.LIGNE_H)                                             # panneau à la taille de la liste
        self.assertEqual(self.st.posts(), [{"profil": "beta", "par": "box"}])
        self.assertIn(("Qui regarde ?", "Bonjour Béatrice"), xbmcgui.NOTIFICATIONS)
        self.assertEqual((self.accueil("Id"), self.accueil("Nom"), self.accueil("Etat")), ("beta", "Béatrice", "ok"))
        self.assertEqual(self.accueil("Ouvert"), "")                                        # verrou rendu

    def test_focus_sur_profil_actif(self):
        self.st.tv = {"profil": "petits", "depuis": int(time.time()), "par": "pwa"}
        xbmcgui.SCENARIO["f"] = scenario_retour
        F.ouvrir(ADDON)
        w = xbmcgui.OUVERTES[0]
        self.assertEqual(w.getControl(F.LISTE).sel, 2)
        self.assertEqual(w.getProperty("qr.sous_titre"), "Sur la TV en ce moment : Petits")
        self.assertEqual(self.st.posts(), [])                                               # Retour à la demande : rien d'envoyé

    def test_auto_sans_reponse_profil_par_defaut(self):
        self.st.retour_auto = True; self.st.tv = {"profil": "beta", "depuis": 1, "par": "box"}
        xbmcaddon.REGLAGES["service.qui.regarde"] = {"delai_auto": "5"}
        xbmcgui.SCENARIO["f"] = scenario_attendre
        F.ouvrir(ADDON, auto=True)
        w = xbmcgui.OUVERTES[0]
        self.assertTrue(w.expire)
        self.assertTrue(w.getProperty("qr.pied").startswith("Sans réponse : Alpha dans "), w.getProperty("qr.pied"))
        self.assertEqual(self.st.posts(), [{"profil": "alpha", "par": "box-auto"}])        # profil par défaut, noté « box-auto »
        self.assertEqual(xbmcgui.NOTIFICATIONS, [])                                         # rien d'intrusif

    def test_auto_retour_profil_par_defaut(self):
        self.st.retour_auto = True
        xbmcgui.SCENARIO["f"] = scenario_retour
        F.ouvrir(ADDON, auto=True)
        self.assertEqual(self.st.posts(), [{"profil": "alpha", "par": "box-auto"}])

    def test_auto_jamais_pendant_lecture(self):
        self.st.retour_auto = True
        xbmc.ETAT["lecture"] = True
        F.ouvrir(ADDON, auto=True)
        self.assertEqual(xbmcgui.OUVERTES, []); self.assertEqual(self.st.posts(), [])

    def test_station_injoignable_a_la_demande(self):
        xbmcaddon.REGLAGES["plugin.video.mes.demandes"] = {"service_url": port_ferme()}
        Q.garder(Q.nettoyer(dict(self.st.vue(), ok=True)))
        t = time.time()
        F.ouvrir(ADDON)
        self.assertLess(time.time() - t, 2.5)
        self.assertEqual(xbmcgui.OUVERTES, [])                                              # aucune fenêtre d'erreur
        self.assertEqual(xbmcgui.NOTIFICATIONS, [("Qui regarde ?", "Station injoignable : Alpha reste choisi")])

    def test_station_injoignable_auto_silencieux(self):
        xbmcaddon.REGLAGES["plugin.video.mes.demandes"] = {"service_url": port_ferme()}
        F.ouvrir(ADDON, auto=True)
        self.assertEqual((xbmcgui.OUVERTES, xbmcgui.NOTIFICATIONS), ([], []))

    def test_choix_refuse(self):
        def f(w):
            w.getControl(F.LISTE).items[1].setProperty("id", "zorro")   # profil supprimé entre-temps
            w.getControl(F.LISTE).selectItem(1); w.onClick(F.LISTE)
        xbmcgui.SCENARIO["f"] = f
        F.ouvrir(ADDON)
        self.assertEqual(xbmcgui.NOTIFICATIONS, [("Qui regarde ?", "Profil inconnu de la station.")])
        self.assertEqual(self.accueil("Id"), "alpha")                                       # dernier profil connu gardé

    def test_une_seule_fenetre(self):
        xbmcgui.Window(10000).setProperty("QuiRegarde.Ouvert", str(time.time()))
        F.ouvrir(ADDON)
        self.assertEqual(xbmcgui.OUVERTES, []); self.assertEqual(self.st.requetes, [])


class Service(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.st = Station()
        cls.S = importlib.import_module("service")

    @classmethod
    def tearDownClass(cls):
        cls.st.fermer()

    def setUp(self):
        remise_a_zero()
        self.st.tv = {"profil": None, "depuis": None, "par": None}; self.st.retour_auto = False
        self.st.mode, self.st.lent = "normal", 0.0; self.st.requetes.clear()
        xbmcaddon.REGLAGES["plugin.video.mes.demandes"] = {"service_url": self.st.base}
        self.mon = self.S.Moniteur()

    def test_demarrage_propose_si_personne_na_choisi(self):
        t = self.S.tour(self.mon, "demarrage", 0)
        self.assertGreater(t, 0)
        self.assertEqual(xbmc.BUILTINS, ["RunScript(service.qui.regarde,auto)"])
        self.assertEqual(xbmcgui.Window(10000).getProperty("QuiRegarde.Nom"), "Alpha")

    def test_reveil_apres_choix_recent_de_la_pwa(self):
        self.st.tv = {"profil": "beta", "depuis": int(time.time()), "par": "pwa"}
        self.S.tour(self.mon, "reveil", 0)
        self.assertEqual(xbmc.BUILTINS, [])                                                  # choix récent : pas de fenêtre
        self.assertEqual(xbmcgui.Window(10000).getProperty("QuiRegarde.Nom"), "Béatrice")    # l'accueil suit la PWA

    def test_reveil_choix_expire(self):
        self.st.tv = {"profil": "beta", "depuis": 1, "par": "box"}; self.st.retour_auto = True
        self.S.tour(self.mon, "reveil", 0)
        self.assertEqual(xbmc.BUILTINS, ["RunScript(service.qui.regarde,auto)"])

    def test_pas_pendant_lecture_ni_hors_accueil(self):
        self.st.retour_auto = True
        xbmc.ETAT["lecture"] = True
        self.S.tour(self.mon, "reveil", 0)
        xbmc.ETAT["lecture"] = False
        xbmc.ETAT["conditions"] = {"Window.IsActive(home)": True, "System.HasActiveModalDialog": True}
        self.S.tour(self.mon, "reveil", 0)
        xbmc.ETAT["conditions"] = {"Window.IsActive(home)": False}
        self.S.tour(self.mon, "demarrage", 0)
        self.assertEqual(xbmc.BUILTINS, [])

    def test_reglage_coupe(self):
        xbmcaddon.REGLAGES["service.qui.regarde"] = {"auto": "false"}
        self.S.tour(self.mon, "demarrage", 0)
        self.assertEqual(xbmc.BUILTINS, [])

    def test_rafraichissement_simple_n_ouvre_rien(self):
        self.S.tour(self.mon, None, 0)
        self.S.tour(self.mon, "rafraichir", 0)
        self.assertEqual(xbmc.BUILTINS, [])
        self.assertEqual(len(self.st.requetes), 2)

    def test_injoignable_garde_dernier_profil_et_se_tait(self):
        self.S.tour(self.mon, None, 0)                                                      # état connu
        xbmcaddon.REGLAGES["plugin.video.mes.demandes"] = {"service_url": port_ferme()}
        self.S.tour(self.mon, None, 0)
        w = xbmcgui.Window(10000)
        self.assertEqual((w.getProperty("QuiRegarde.Nom"), w.getProperty("QuiRegarde.Etat")), ("Alpha", "ancien"))
        n = len(xbmc.JOURNAL)
        self.S.tour(self.mon, None, 0)                                                      # muette : aucune requête, rien au journal
        self.assertEqual(len(xbmc.JOURNAL), n)

    def test_evenements(self):
        self.mon.onScreensaverDeactivated(); self.assertEqual(self.mon.evenement, "reveil")
        self.mon.onNotification("xbmc", "Player.OnStop", "{}"); self.assertEqual(self.mon.evenement, "reveil")   # pas écrasé
        self.mon.evenement = None
        self.mon.onNotification("xbmc", "Player.OnAVStart", "{}"); self.assertEqual(self.mon.evenement, "rafraichir")
        self.mon.onNotification("xbmc", "System.OnWake", "{}"); self.assertEqual(self.mon.evenement, "reveil")

    def test_boucle_principale(self):
        """main() : démarrage, une proposition, puis arrêt propre quand Kodi s'arrête."""
        xbmc.ETAT["sommeil_max"] = 0.0
        compte = {"n": 0}
        orig = xbmc.Monitor.waitForAbort
        def wfa(m, t=0):
            compte["n"] += 1
            if compte["n"] > 30:
                xbmc.ETAT["abandon"] = True
            return xbmc.ETAT["abandon"]
        xbmc.Monitor.waitForAbort = wfa
        try:
            self.S.main()
        finally:
            xbmc.Monitor.waitForAbort = orig
        self.assertIn("RunScript(service.qui.regarde,auto)", xbmc.BUILTINS)
        self.assertTrue(any("service arrêté" in m for _, m in xbmc.JOURNAL))


class Photos(unittest.TestCase):
    """1.1.0 : photo de profil."""
    def setUp(self):
        self.st = Station(); self.addCleanup(self.st.fermer); self.d = tempfile.mkdtemp(dir=RACINE); Q.reveiller()

    def etat(self):
        return Q.lire(self.st.base)[0]

    def demandes(self):
        return [c for _, c, _, _ in self.st.requetes if "photo" in c]

    def test_copie_une_fois_puis_remplace_puis_retire(self):
        self.st.photos = {"beta": "0123456789"}; e = self.etat(); b = e["profils"][1]
        self.assertEqual(Q.photo_locale(b, self.d), "")
        Q.copier_photos(self.st.base, e, self.d); Q.copier_photos(self.st.base, e, self.d)
        self.assertEqual(self.demandes(), ["/w/profils/photo?id=beta&v=0123456789"])
        self.assertEqual(open(Q.photo_locale(b, self.d), "rb").read(), self.st.image)
        self.assertEqual(Q.photo_locale(e["profils"][0], self.d), "")
        self.st.photos = {"beta": "abcdef0123"}; Q.copier_photos(self.st.base, self.etat(), self.d)
        self.assertEqual(os.listdir(self.d), ["beta-abcdef0123.jpg"])
        self.st.photos = {}; Q.copier_photos(self.st.base, self.etat(), self.d)
        self.assertEqual(os.listdir(self.d), [])

    def test_rien_de_douteux_et_station_jamais_muette(self):
        for image in (b"", b"<html>", b"\xff\xd8" + b"x" * Q.PHOTO_MAX + b"\xff\xd9"):
            self.st.photos, self.st.image = {"beta": "0123456789"}, image
            Q.copier_photos(self.st.base, self.etat(), self.d)
            self.assertEqual(os.listdir(self.d), [])
        self.assertFalse(Q.station_muette())
        for faux in ("../../etc", "0123456789/", 5, None, "0123456789\n"):
            self.st.photos = {"beta": faux}; self.assertEqual(self.etat()["profils"][1]["photo"], "", repr(faux))

    def test_station_lente_le_budget_est_tenu(self):
        self.st.photos = {"alpha": "0" * 10, "beta": "1" * 10, "petits": "2" * 10}; e = self.etat()
        vrai = Q.urllib.request.urlopen
        def lent(r, timeout): time.sleep(timeout); raise OSError("lent")
        Q.urllib.request.urlopen = lent
        try:
            t = time.time(); Q.copier_photos(self.st.base, e, self.d, budget=0.6)
        finally:
            Q.urllib.request.urlopen = vrai
        self.assertLess(time.time() - t, 1.0)

    def test_fenetre_et_accueil(self):
        self.st.photos = {"alpha": "0123456789"}; e = self.etat(); Q.copier_photos(self.st.base, e)
        self.assertTrue(Q.proprietes(e)["Photo"].endswith("alpha-0123456789.jpg"))
        self.st.photos = {}; self.assertEqual(Q.proprietes(self.etat())["Photo"], "")
        x = open(os.path.join(ADDON, "resources/skins/default/1080i/script-qui-regarde.xml"), encoding="utf-8").read()
        self.assertEqual(x.count("$INFO[ListItem.Property(photo)]"), 2)


class ZJournal(unittest.TestCase):
    def test_aucun_secret_ni_adresse(self):
        """Après tous les essais (classe lue en dernier) : le journal ne contient ni adresse, ni jeton, ni mot de passe."""
        self.assertGreater(len(xbmc.TOUT), 10)
        tout = "\n".join(m for _, m in xbmc.TOUT)
        for motif in ("127.0.0.1", "http://", "SECRET", "token", "jeton :", "password", "Bearer"):
            self.assertNotIn(motif, tout)


@unittest.skipUnless(os.environ.get("QR_STATION_REELLE"), "QR_STATION_REELLE non donné : pas de lecture de la vraie route")
class StationReelle(unittest.TestCase):
    def test_lecture_seule_de_la_vraie_route(self):
        """UNE requête GET sur la vraie route (aucune écriture : « qui utilise la TV » n'est pas changé)."""
        remise_a_zero()
        e, code = Q.lire(os.environ["QR_STATION_REELLE"])
        self.assertEqual(code, 200)
        self.assertIsNotNone(e, "réponse de la vraie route non reconnue par le client")
        self.assertIn(e["profil"], [p["id"] for p in e["profils"]])
        for p in e["profils"]:
            self.assertRegex(p["id"], Q.ID_RE.pattern); self.assertRegex(p["teinte"], Q.TEINTE_RE.pattern)
        ouvrir, raison = Q.faut_ouvrir(e, time.time(), 0, False)
        print("\n  vraie route : %d profil(s) [%s], en vigueur : %s, retour_auto=%s, choisi=%s ; la box %s (%s)"
              % (len(e["profils"]), ", ".join(p["id"] for p in e["profils"]), e["profil"], e["retour_auto"], e["choisi"],
                 "proposerait la fenêtre" if ouvrir else "ne proposerait rien", raison))


if __name__ == "__main__":
    try:
        r = unittest.main(verbosity=2, exit=False).result
    finally:
        shutil.rmtree(RACINE, ignore_errors=True)
    sys.exit(0 if r.wasSuccessful() else 1)
