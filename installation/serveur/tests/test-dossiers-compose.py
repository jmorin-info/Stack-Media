#!/usr/bin/env python3
"""Toute source /srv/media/… de compose.yaml montée avec « create_host_path: false » doit être créée par installer.sh (e_stockage) : sinon, sur une
installation neuve, docker refuse de démarrer le conteneur. HORS LIGNE, lecture seule. usage : python3 -I test-dossiers-compose.py [RACINE]"""
import os, re, sys

RACINE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def lire(p):
    with open(os.path.join(RACINE, p), encoding="utf-8") as f:
        return f.read()


def sources(compose):
    """Chemins /srv/media/… des montages longs qui refusent la création du dossier."""
    out = set()
    lignes = [re.sub(r"\s#.*$", "", l) for l in compose.split("\n") if not l.lstrip().startswith("#")]
    for bloc in re.split(r"(?m)^\s*- ", "\n".join(lignes)):
        m = re.search(r'\bsource:\s*"?(/srv/media/[^",}\n]+?)"?\s*(?:[,}\n]|$)', bloc)
        if m and re.search(r"create_host_path:\s*false", bloc):
            out.add(m.group(1).rstrip("/"))
    return out


def crees(installeur):
    """Dossiers de $MEDIA créés par e_stockage."""
    corps = installeur[installeur.index("e_stockage() {"):]
    corps = corps[:corps.index("\n}")]
    out = set(re.findall(r'install -d[^\n]*"\$MEDIA/([\w./-]+)"', corps))
    for liste in re.findall(r"for d in ((?:[^;]|\\\n)+); do", corps):
        out |= {a or b for a, b in re.findall(r'"([^"]+)"|([^\s\\"]+)', liste)}
    return {"/srv/media/" + x for x in out}


attendus, faits = sources(lire("compose.yaml")), crees(lire("installation/serveur/installer.sh"))
manque = sorted(attendus - faits)
temoin = sources("  - type: bind   # x\n    source: /srv/media/temoin\n    target: /x\n    bind: { create_host_path: false }\n") == {"/srv/media/temoin"}
ok = bool(attendus) and not manque and temoin
print("sources obligatoires : %s" % ", ".join(sorted(attendus)))
print("OK : toutes créées par installer.sh" if ok else "ÉCHEC : jamais créées par installer.sh : %s" % (manque or "lecture de compose.yaml"))
sys.exit(0 if ok else 1)
