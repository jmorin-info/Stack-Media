#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tls-expiration.py (revue-pm M-8, 19/12/2026) : rappel ntfy quand le certificat HTTPS de la page 8484 ou l'autorité de la maison expire bientôt.
Certificat serveur : alerte à 60 jours (renouveler : scripts/tls-maison.sh --appliquer). Autorité : alerte à 180 jours. Lecture seule (aucune clé lue).
usage : tls-expiration.py [--simuler]   (minuterie media-tls-expiration.timer : chaque lundi 08:00 ; une alerte par semaine au plus tant que c'est vrai)"""
import datetime, subprocess, sys

sys.path.insert(0, "/srv/media-stack/scripts/qualite")
D = "/srv/media-stack/secrets/tls"
SEUILS = (("demandes.crt", 60, "certificat HTTPS de « Mes demandes » (8484) : scripts/tls-maison.sh --appliquer"),
          ("ca.crt", 180, "autorité de la maison : les téléphones devront réinstaller le certificat (/ca-maison.crt)"))


def main(simuler):
    alertes = []
    for f, jours, quoi in SEUILS:
        r = subprocess.run(["openssl", "x509", "-in", "%s/%s" % (D, f), "-noout", "-enddate"], capture_output=True, text=True)
        fin = datetime.datetime.strptime(r.stdout.strip().split("=", 1)[1], "%b %d %H:%M:%S %Y %Z") if r.returncode == 0 else None
        if not fin:
            alertes.append("%s illisible" % f); continue
        reste = (fin - datetime.datetime.now(datetime.UTC).replace(tzinfo=None)).days
        print("%s : expire le %s (%d jours)" % (f, fin.date(), reste))
        if reste < jours:
            alertes.append("%s expire dans %d jours (%s)" % (f, reste, quoi))
    if alertes and not simuler:
        import qualite_lib as Q
        Q.ntfy("Certificat HTTPS de la maison", " ; ".join(alertes), 3, "lock")
    print("alertes :", alertes or "aucune")
    return 0


sys.exit(main("--simuler" in sys.argv))
