#!/usr/bin/env python3
"""Essai : correctif/meilleure-version-visible-20261230 (« Choisir la version » : versions refusées par le seul profil Radarr/Sonarr).

Signalement du propriétaire (30/12) : pour certains films ou séries, on ne pouvait plus choisir une meilleure version. Cause : depuis le lot II (25df112,
25/12), versions.js écartait (« Écartée », aucune action) toute version portant un rejet Radarr/Sonarr, y compris le simple verdict du profil
(« Existing file … does not allow upgrades », « meets cutoff », « not wanted in profile »). Or tous les titres du Trident sont sous le profil
« Local (sans mise à niveau) » : Radarr/Sonarr rejettent alors CHAQUE release, et versions-prendre.py sait pourtant les importer à la main.

Sans navigateur : les fonctions ecartee() et pq() sont extraites de versions.js et exécutées par node. Racine : MEDIA_STACK_RACINE (défaut /srv/media-stack).
Usage : MEDIA_STACK_RACINE=<worktree> python3 scripts/tests/meilleure-version-visible-20261230-tests.py"""
import json, os, re, subprocess, sys

R = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
APP = os.path.join(R, "config/demandes/app")
vj = open(os.path.join(APP, "versions.js"), encoding="utf-8").read()
vl = open(os.path.join(APP, "versions_lib.py"), encoding="utf-8").read()
echecs = []


def verifier(nom, ok):
    print(("ok    " if ok else "ECHEC ") + nom)
    if not ok:
        echecs.append(nom)


# bloc des règles d'écartement : du commentaire « choix 4 » jusqu'aux familles (lot II, n° 8)
m = re.search(r"/\* lot II \(maquette, choix 4\).*?(?=/\* lot II \(n° 8\))", vj, re.S)
verifier("bloc ecartee()/pq() retrouvé dans versions.js", bool(m))
if not m:
    sys.exit(1)

ACT = {"id": "a", "actuelle": True, "tier": 5, "cache": "local"}
CAS = {
    "profil_sans_maj": {"id": "1", "tier": 7, "cache": "oui", "source": "remux", "rejets": ["Pas meilleure que la tienne."]},
    "hors_profil": {"id": "2", "tier": 6, "cache": "oui", "source": "web", "rejets": ["Pas dans la qualité voulue."]},
    "deja_essayee": {"id": "3", "tier": 7, "cache": "oui", "source": "remux", "rejets": ["Déjà essayée, elle n'a pas marché."]},
    "mixte": {"id": "4", "tier": 7, "cache": "oui", "source": "remux", "rejets": ["Pas meilleure que la tienne.", "Trop grosse pour la maison."]},
    "allegee": {"id": "5", "tier": 1, "cache": "oui", "source": "light", "rejets": []},
    "langue_hors": {"id": "6", "tier": 7, "cache": "oui", "source": "remux", "langue_niveau": "hors", "rejets": ["Pas meilleure que la tienne."]},
    "box_non": {"id": "7", "tier": 7, "cache": "oui", "source": "remux", "compat": {"niveau": "non"}, "rejets": []},
    "propre": {"id": "8", "tier": 7, "cache": "oui", "source": "remux", "rejets": []},
}
js = "const VU={donnees:{versions:%s}};\n%s\nconst C=%s;const o={};for(const k in C)o[k]={e:ecartee(C[k]),p:pq(C[k])};" \
     "o.actuelle={e:ecartee(%s)};console.log(JSON.stringify(o));" % (
         json.dumps([ACT] + list(CAS.values()), ensure_ascii=False), m.group(0), json.dumps(CAS, ensure_ascii=False), json.dumps(ACT))
p = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
verifier("node exécute le bloc (%s)" % (p.stderr.strip()[:200] or "sans erreur"), p.returncode == 0)
if p.returncode:
    sys.exit(1)
r = json.loads(p.stdout)

# le correctif : verdict du profil seul -> version proposée (actions disponibles), raison honnête
verifier("profil sans mise à niveau (Trident, palier atteint) : version NON écartée", r["profil_sans_maj"]["e"] is False)
verifier("qualité hors profil : version NON écartée", r["hors_profil"]["e"] is False)
verifier("profil sans mise à niveau, meilleure que la tienne : la raison ne dit plus « Pas meilleure que la tienne »",
         "Pas meilleure" not in r["profil_sans_maj"]["p"])
# ce qui doit rester écarté (règles voulues)
verifier("déjà essayée (blocklist) : toujours écartée", r["deja_essayee"]["e"] is True)
verifier("profil + trop grosse : toujours écartée, raison « Trop grosse »", r["mixte"]["e"] is True and "Trop grosse" in r["mixte"]["p"])
verifier("version allégée : toujours écartée", r["allegee"]["e"] is True)
verifier("hors des règles de langue : toujours écartée", r["langue_hors"]["e"] is True)
verifier("illisible par la box : toujours écartée", r["box_non"]["e"] is True)
verifier("version sans rejet : proposée", r["propre"]["e"] is False)
verifier("ta version : jamais écartée", r["actuelle"]["e"] is False)

# les deux libellés filtrés existent bien dans versions_lib.REJETS_FR (sinon le filtre ne servirait à rien)
for lib in ("Pas meilleure que la tienne.", "Pas dans la qualité voulue."):
    verifier("libellé « %s » présent dans versions_lib.REJETS_FR" % lib, ('"%s"' % lib) in vl)
# message clair dans le détail, et rien d'autre de touché (ni sw.js ni ?v=)
verifier("détail : phrase « ton choix prime » pour une version refusée par le seul profil", "ton choix prime" in vj and "rejetProfil(v)" in vj)
verifier("lot II préservé : version écartée = aucune action", "}else if(ecartee(v)){" in vj)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)
