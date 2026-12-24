#!/usr/bin/env python3
"""Essais hors ligne de « prêt à recevoir un film » (kit.py pret_a_recevoir, audit produit C37 du 23/12/2026).

L'auto-contrôle distingue « installé » de « prêt » : clé du débrideur acceptée sur un compte payant, au moins un indexeur
qui répond, une recherche d'essai qui renvoie des résultats. Ici, AllDebrid et Prowlarr sont remplacés par des doublures.

  python3 -I tests/test-pret.py
Aucun accès réseau.
"""
import importlib.util, io, json, os, unittest, urllib.error

ICI = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("kit", os.path.join(os.path.dirname(ICI), "kit.py"))
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)
kit.P = {"serveur_ip": "192.0.2.10"}


def doublure(debrideur, indexeurs, tests, resultats):
    """debrideur : dict renvoyé par AllDebrid, ou ("http", code, dict) pour une erreur HTTP, ou une exception."""
    def http(url, methode="GET", corps=None, entetes=None, delai=60, forme=None, contexte=None):
        if "alldebrid" in url:
            if isinstance(debrideur, Exception):
                raise debrideur
            if isinstance(debrideur, tuple):
                raise urllib.error.HTTPError(url, debrideur[1], "x", {}, io.BytesIO(json.dumps(debrideur[2]).encode()))
            return 200, debrideur
        if url.endswith("/indexer"):
            return 200, indexeurs
        if url.endswith("/indexer/testall"):
            assert methode == "POST"
            return 200, tests
        if "/search?" in url:
            return 200, resultats
        raise AssertionError(url)
    kit.http = http


PREMIUM = {"status": "success", "data": {"user": {"isPremium": True}}}
UN_INDEXEUR = [{"id": 1, "enable": True}]


class Pret(unittest.TestCase):
    def manque(self, m=None):
        return kit.pret_a_recevoir({"PROWLARR_API_KEY": "x"}, {"ALLDEBRID_API_KEY": "x"} if m is None else m)

    def test_pret(self):
        doublure(PREMIUM, UN_INDEXEUR, [{"id": 1, "isValid": True}], [{"title": "a"}])
        self.assertEqual(self.manque(), [])

    def test_sans_cle(self):
        doublure(PREMIUM, UN_INDEXEUR, [{"id": 1, "isValid": True}], [{"title": "a"}])
        m = self.manque({})
        self.assertEqual(len(m), 1); self.assertIn("compte PAYANT", m[0])

    def test_cle_refusee_http(self):
        doublure(("http", 401, {"status": "error", "error": {"code": "AUTH_BAD_APIKEY"}}), UN_INDEXEUR, [{"id": 1, "isValid": True}], [{"t": 1}])
        m = self.manque(); self.assertIn("refuse la clé (AUTH_BAD_APIKEY)", m[0])

    def test_cle_bloquee(self):
        doublure({"status": "error", "error": {"code": "AUTH_BLOCKED"}}, UN_INDEXEUR, [{"id": 1, "isValid": True}], [{"t": 1}])
        self.assertIn("courriel", self.manque()[0])

    def test_compte_gratuit(self):
        doublure({"status": "success", "data": {"user": {"isPremium": False}}}, UN_INDEXEUR, [{"id": 1, "isValid": True}], [{"t": 1}])
        self.assertIn("pas payant", self.manque()[0])

    def test_debrideur_injoignable(self):
        doublure(OSError("x"), UN_INDEXEUR, [{"id": 1, "isValid": True}], [{"t": 1}])
        self.assertIn("injoignable", self.manque()[0])

    def test_aucun_indexeur(self):
        doublure(PREMIUM, [{"id": 1, "enable": False}], [], [])
        m = self.manque(); self.assertEqual(len(m), 1); self.assertIn("aucun indexeur", m[0]); self.assertIn("Avant de commencer", m[0])

    def test_indexeur_muet(self):
        doublure(PREMIUM, UN_INDEXEUR, [{"id": 1, "isValid": False}], [{"t": 1}])
        self.assertIn("ne répond au test", self.manque()[0])

    def test_recherche_vide(self):
        doublure(PREMIUM, UN_INDEXEUR, [{"id": 1, "isValid": True}], [])
        self.assertIn("ne renvoie rien", self.manque()[0])


if __name__ == "__main__":
    unittest.main(verbosity=1)
