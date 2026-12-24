#!/usr/bin/env python3
"""Tests unitaires simples de scripts/lib_commun.py (aucun accès réseau externe, aucun vrai secret : racine temporaire, faux serveurs locaux).
Lancer : python3 -I scripts/tests/test_lib_commun.py"""
import http.server, json, os, sys, tempfile, threading, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import lib_commun as lc


class Serveur:
    """Faux serveur HTTP local : enregistre les requêtes reçues et répond `reponse`."""
    def __init__(self, reponse=b"{}"):
        recu = self.recu = []
        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(s):
                n = int(s.headers.get("Content-Length", 0))
                recu.append((s.path, dict(s.headers), s.rfile.read(n)))
                s.send_response(200); s.send_header("Content-Type", "application/json"); s.end_headers(); s.wfile.write(reponse)
            def log_message(s, *a): pass
        self.srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.hote = "127.0.0.1:%d" % self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
    def fermer(self): self.srv.shutdown()


class FauxKodi:
    """Faux Kodi JSON-RPC : `reponses` = {méthode: result | ("erreur", message) | ("http", code)} ; enregistre les méthodes reçues."""
    def __init__(self, reponses):
        self.methodes = []
        me = self
        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(s):
                req = json.loads(s.rfile.read(int(s.headers.get("Content-Length", 0))))
                me.methodes.append(req["method"])
                r = reponses.get(req["method"], {})
                if isinstance(r, tuple) and r[0] == "http":
                    s.send_response(r[1]); s.end_headers(); return
                rep = {"jsonrpc": "2.0", "id": req["id"]}
                if isinstance(r, tuple) and r[0] == "erreur":
                    rep["error"] = {"code": -32601, "message": r[1]}
                else:
                    rep["result"] = r
                s.send_response(200); s.send_header("Content-Type", "application/json"); s.end_headers(); s.wfile.write(json.dumps(rep).encode())
            def log_message(s, *a): pass
        self.srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.hote = "127.0.0.1:%d" % self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
    def fermer(self): self.srv.shutdown()


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        os.makedirs(self.d.name + "/secrets")
        self.ancien = (lc.SECRETS, lc.RACINE)
        lc.RACINE = self.d.name; lc.SECRETS = self.d.name + "/secrets"
        self.ecrire("apps.env", '# commentaire\n\nNTFY_TOKEN="tok-test"\nNTFY_TOPIC=sujet\nKODI_WEB_USER=u\nKODI_WEB_PASSWORD=p\nVIDE=\nSANS_EGAL\n')
        self.ecrire("media.env", "COREELEC_HOST=1.2.3.4\r\nNTFY_TOPIC=autre\r\n")
    def tearDown(self):
        lc.SECRETS, lc.RACINE = self.ancien; self.d.cleanup()
    def ecrire(self, nom, texte):
        open(os.path.join(self.d.name, "secrets", nom), "w", newline="").write(texte)

    def test_lire_env(self):
        e = lc.lire_env("apps.env")
        self.assertEqual(e["NTFY_TOKEN"], "tok-test")        # guillemets retirés
        self.assertNotIn("SANS_EGAL", e); self.assertNotIn("# commentaire", e)
        self.assertEqual(lc.lire_env("media.env")["COREELEC_HOST"], "1.2.3.4")   # fin de ligne Windows retirée
        self.assertEqual(lc.lire_env("absent.env"), {})
        self.assertEqual(lc.lire_env(self.d.name + "/secrets/apps.env")["NTFY_TOPIC"], "sujet")   # chemin absolu

    def test_env_priorite_et_defaut(self):
        self.assertEqual(lc.env("NTFY_TOPIC"), "sujet")      # apps.env avant media.env
        self.assertEqual(lc.env("COREELEC_HOST"), "1.2.3.4")
        self.assertEqual(lc.env("VIDE", "def"), "def")
        self.assertEqual(lc.env("INCONNUE", "x"), "x")
        os.environ["LIB_COMMUN_TEST"] = "venv"
        self.assertEqual(lc.env("LIB_COMMUN_TEST"), "venv"); del os.environ["LIB_COMMUN_TEST"]

    def test_journal(self):
        f = self.d.name + "/sous/dossier/j.log"
        l = lc.journal("bonjour", f, afficher=False)
        self.assertRegex(l, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d bonjour$")
        lc.journal("deux", f, afficher=False)
        self.assertEqual(open(f).read().splitlines()[1][20:], "deux")

    def test_ntfy(self):
        s = Serveur()
        try:
            self.assertTrue(lc.ntfy("Titre é", "msg", priorite=4, tags=["a"], clic="http://x", url="http://" + s.hote + "/"))
            chemin, ent, corps = s.recu[0]
            c = json.loads(corps)
            self.assertEqual((c["topic"], c["title"], c["priority"], c["tags"], c["click"]), ("sujet", "Titre é", 4, ["a"], "http://x"))
            self.assertEqual(ent["Authorization"], "Bearer tok-test")
        finally:
            s.fermer()
        self.assertFalse(lc.ntfy("t", "m", url="http://127.0.0.1:9/", timeout=2))   # injoignable : False, pas d'exception
        self.ecrire("apps.env", "NTFY_TOPIC=x\n")
        self.assertFalse(lc.ntfy("t", "m"))                                          # sans jeton : False

    def test_ntfy_categorie(self):
        """22/12/2026 : émoji + priorité par catégorie, bouton Ouvrir, affiche TMDb ; la lecture des messages récents est impossible ici (faux serveur) : publication simple."""
        s = Serveur()
        try:
            self.assertTrue(lc.ntfy("Dune", "ajouté", categorie="ajout", fiche=("movie", 438631), affiche="/abc.jpg", url="http://" + s.hote + "/"))
            chemin, ent, corps = s.recu[0]
            self.assertTrue(chemin.startswith("/sujet/ajout-"))
            self.assertEqual(ent["Priority"], "2")
            self.assertIn("Ouvrir", ent["Actions"]); self.assertIn("#fiche/movie/438631", ent["Click"]); self.assertTrue(ent["Icon"].endswith("/abc.jpg"))
            self.assertTrue(lc.ntfy("Disque plein", "x", categorie="probleme", priorite=3, url="http://" + s.hote + "/"))
            self.assertEqual(s.recu[1][1]["Priority"], "4")
        finally:
            s.fermer()
        self.assertEqual(lc.deviner_categorie("Écran noir résolu"), "repare")
        self.assertIsNone(lc.deviner_categorie("Autre chose", priorite=3))

    def test_rpc(self):
        s = Serveur(b'{"jsonrpc":"2.0","id":1,"result":[]}')
        try:
            self.assertEqual(lc.rpc("Player.GetActivePlayers", hote=s.hote), [])
            corps = json.loads(s.recu[0][2])
            self.assertEqual((corps["method"], corps["params"]), ("Player.GetActivePlayers", {}))
            self.assertTrue(s.recu[0][1]["Authorization"].startswith("Basic "))
            os.environ["KODI_RPC_HOTE"] = s.hote
            self.assertEqual(lc.kodi_hote(), s.hote); self.assertEqual(lc.rpc("X", {"a": 1}, brut=True)["id"], 1)
        finally:
            os.environ.pop("KODI_RPC_HOTE", None); s.fermer()
        self.assertEqual(lc.kodi_hote(), "1.2.3.4:8080")

    def test_kodi_rpc(self):
        k = FauxKodi({"Player.GetActivePlayers": [], "Files.GetDirectory": {"files": [1]}, "VideoLibrary.GetMovies": ("erreur", "Invalid params.")})
        try:
            self.assertEqual(lc.kodi_rpc("Player.GetActivePlayers", hote=k.hote), [])
            self.assertEqual(lc.kodi_rpc("Files.GetDirectory", {"directory": "x"}, hote=k.hote), {"files": [1]})
            with self.assertRaises(lc.KodiErreur) as c:
                lc.kodi_rpc("VideoLibrary.GetMovies", hote=k.hote)
            self.assertIn("Invalid params", str(c.exception)); self.assertNotIn("Basic", str(c.exception))
            self.assertIn("error", lc.kodi_rpc("VideoLibrary.GetMovies", hote=k.hote, brut=True))
            os.environ["KODI_RPC_HOTE"] = k.hote
            self.assertEqual(lc.kodi_rpc("Player.GetActivePlayers"), [])
        finally:
            os.environ.pop("KODI_RPC_HOTE", None); k.fermer()

    def test_kodi_rpc_liste_noire(self):
        k = FauxKodi({})
        try:
            for m in ("VideoLibrary.Clean", "videolibrary.clean", "Profiles.LoadProfile", "System.Shutdown", "System.Reboot", "System.Suspend", "System.Hibernate"):
                with self.assertRaises(lc.KodiErreur, msg=m):
                    lc.kodi_rpc(m, hote=k.hote)
            self.assertEqual(k.methodes, [])                                   # refusé AVANT tout envoi
            with self.assertRaises(lc.KodiErreur):
                lc.kodi_rpc("VideoLibrary.Clean", hote=k.hote, autorise_systeme=True)   # Clean : jamais, même avec l'autorisation
            lc.kodi_rpc("System.Suspend", hote=k.hote, autorise_systeme=True)           # System.* : seulement avec l'autorisation explicite
            self.assertEqual(k.methodes, ["System.Suspend"])
        finally:
            k.fermer()

    def test_kodi_rpc_erreurs_reseau(self):
        with self.assertRaises(lc.KodiInjoignable) as c:
            lc.kodi_rpc("Player.GetActivePlayers", hote="127.0.0.1:9", timeout=2)
        self.assertIsInstance(c.exception, OSError); self.assertIn("injoignable", str(c.exception))
        k = FauxKodi({"A.B": ("http", 401), "C.D": ("http", 500)})
        try:
            with self.assertRaises(lc.KodiErreur) as c:
                lc.kodi_rpc("A.B", hote=k.hote)
            self.assertIn("identifiants", str(c.exception)); self.assertNotIn("Basic", str(c.exception))
            with self.assertRaises(lc.KodiInjoignable):
                lc.kodi_rpc("C.D", hote=k.hote)
        finally:
            k.fermer()
        self.ecrire("apps.env", "KODI_WEB_USER=u\n")
        with self.assertRaises(lc.KodiErreur) as c:
            lc.kodi_rpc("X.Y", hote="127.0.0.1:9")
        self.assertIn("absents", str(c.exception))

    def test_kodi_rpc_repli_et_hotes(self):
        self.assertEqual(lc.kodi_hotes(), ["1.2.3.4:8080", "10.0.0.21:8080"])
        k = FauxKodi({"Player.GetActivePlayers": []})
        ancien = lc.kodi_hotes
        lc.kodi_hotes = lambda: ["127.0.0.1:9", k.hote]       # première adresse morte : repli sur la seconde
        try:
            self.assertEqual(lc.kodi_rpc("Player.GetActivePlayers", timeout=2), [])
            self.assertEqual(lc._kodi_etat["bon"], k.hote)
        finally:
            lc.kodi_hotes = ancien; lc._kodi_etat["bon"] = None; k.fermer()

    def test_kodi_libre(self):
        cle = "System.IdleTime(120)"
        cas = [({"Player.GetActivePlayers": [], "XBMC.GetInfoBooleans": {cle: True}}, True),
               ({"Player.GetActivePlayers": [{"playerid": 1, "type": "video"}], "XBMC.GetInfoBooleans": {cle: True}}, False),   # lecture (ou pause) : occupée
               ({"Player.GetActivePlayers": [], "XBMC.GetInfoBooleans": {cle: False}}, False),                                 # activité récente
               ({"Player.GetActivePlayers": [], "XBMC.GetInfoBooleans": ("erreur", "boom")}, False)]
        for rep, attendu in cas:
            k = FauxKodi(rep)
            try:
                self.assertEqual(lc.kodi_libre(120, hote=k.hote), attendu, rep)
            finally:
                k.fermer()
        self.assertFalse(lc.kodi_libre(120, hote="127.0.0.1:9", timeout=2))   # injoignable : pas libre


if __name__ == "__main__":
    unittest.main(verbosity=1)
