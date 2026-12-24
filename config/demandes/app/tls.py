# -*- coding: utf-8 -*-
"""tls : HTTPS de la page « Mes demandes » dans la pile média (19/12/2026, chantier assistant-20261219).
Pourquoi : le micro, la reconnaissance vocale et le service worker exigent un « contexte sécurisé » ; http://10.0.0.10:8480 n'en est pas un
(seul localhost l'est). Ce module ouvre le port 8443 du conteneur (publié en 8484 sur 10.0.0.10 et 127.0.0.1 UNIQUEMENT) avec le MÊME gestionnaire que
le port HTTP : mêmes règles d'accès, MÊME absence de mot de passe depuis le réseau de la maison (l'adresse du client vient de la connexion TCP),
profil Enfants inchangé. Le HTTP (8480) est conservé tel quel pour la box Kodi et les liens ntfy.
Certificat : signé par l'autorité locale de la maison (secrets/tls/, clé de l'autorité en 600 root, JAMAIS montée dans le conteneur ; seul le certificat
serveur, sa clé et le certificat public de l'autorité sont montés en lecture seule). Aucun mot de passe : rien d'authentifiant n'est ajouté.
Fichier absent ou illisible : le HTTPS ne démarre pas, le HTTP continue de fonctionner."""
import os, socket, ssl, threading
from http.server import ThreadingHTTPServer

CRT = os.environ.get("TLS_CRT", "/tls/demandes.crt")
KEY = os.environ.get("TLS_KEY", "/tls/demandes.key")
PORT = int(os.environ.get("TLS_PORT", "8443"))


class Serveur(ThreadingHTTPServer):
    daemon_threads = True

    def get_request(self):
        s, a = super().get_request()
        s.settimeout(30)
        # la poignée de main TLS se fait dans le fil de la requête (do_handshake_on_connect=False) : un client lent ne bloque pas les autres
        return self.contexte.wrap_socket(s, server_side=True, do_handshake_on_connect=False), a

    def handle_error(self, request, client_address):
        pass            # poignées de main refusées (téléphone qui ne connaît pas encore l'autorité) : sans bruit dans le journal


def demarrer(H, log):
    if not (os.path.exists(CRT) and os.path.exists(KEY)):
        log("HTTPS : certificat absent, port %d non ouvert" % PORT)
        return None
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(CRT, KEY)
        s = Serveur(("0.0.0.0", PORT), H)
        s.contexte = ctx
    except (OSError, ssl.SSLError) as e:
        log("HTTPS : démarrage impossible (%s)" % type(e).__name__)
        return None
    threading.Thread(target=s.serve_forever, daemon=True, name="https").start()
    log("HTTPS prêt (port %d dans le conteneur, 8484 sur la station)" % PORT)
    return s
