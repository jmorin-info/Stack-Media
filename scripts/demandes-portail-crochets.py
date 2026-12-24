# Applique les crochets « portail » (page Mes demandes v2, 18/12/2026) à serveur.py. Idempotent. Usage : python3 patch_serveur.py <serveur.py>
# 4 crochets seulement (import, GET des routes portail.ROUTES et /w/ba/*, pré-traitement de POST /w/action, init) ; tout le reste est dans portail.py.
# Retour arrière : restaurer serveur.py depuis sauvegardes/portails-20261218/page_demandes/ (ou retirer les 4 blocs marqués « portail »).
import sys
p = sys.argv[1]
s = open(p, encoding="utf-8").read()
if "import portail" in s:
    print("déjà appliqué")
    sys.exit(0)


def rempl(avant, apres):
    global s
    if s.count(avant) != 1:
        sys.exit("motif introuvable ou multiple : %r" % avant[:80])
    s = s.replace(avant, apres)


rempl("import dispo   # disponibilité + suggestions (14/12/2026) : module voisin dispo.py\n",
      "import dispo   # disponibilité + suggestions (14/12/2026) : module voisin dispo.py\n"
      "import portail   # page « Mes demandes » v2 (18/12/2026) : routes /w/vue, /w/vitrine, /w/fiche, /w/chercher, /w/bande-annonce, /w/ba/*\n")
rempl("""            if chemin == "/w/demandes":
                if not self.exiger_web():
                    return
                return self.envoyer(200, {"demandes": demandes(), "maj": int(time.time())})
""", """            if chemin == "/w/demandes":
                if not self.exiger_web():
                    return
                return self.envoyer(200, {"demandes": demandes(), "maj": int(time.time())})
            if chemin in portail.ROUTES or chemin.startswith("/w/ba/"):   # page v2 (18/12/2026) : portail.py (auth web vérifiée dans portail.get)
                return portail.get(self, chemin, urllib.parse.urlsplit(self.path).query)
""")
rempl("""                return self.action_web(self.corps_json())
""", """                c = self.corps_json()
                r = portail.action(c)        # Demander / Me prévenir, garde-fous profil Enfants et anti-répétition de « Relancer »
                return self.envoyer(200, r) if r is not None else self.action_web(c)
""")
rempl("""                "file_attente": file_attente, "kodi": kodi})
""", """                "file_attente": file_attente, "kodi": kodi})
    portail.init({"log": log, "arr": arr, "Erreur": Erreur, "dispo": dispo, "demandes": demandes, "profils": profils, "journaliser": journaliser,
                  "API_TOKEN": API_TOKEN, "vider_cache": lambda: _CACHE.update(t=0)})
""")
open(p, "w", encoding="utf-8").write(s)
print("appliqué")
