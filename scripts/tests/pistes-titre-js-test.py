#!/usr/bin/env python3
"""pistes-titre-js (v1.0.2, choix-par-titre) : lance pistes-titre-js-test.js sous node (faux DOM, faux réseau, rien de réel). Échec si node manque ou si un cas échoue."""
import glob, os, shutil, subprocess, sys

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(ICI, "..", "..", "config", "demandes", "app")
node = shutil.which("node") or next(iter(glob.glob(os.path.join(ICI, "../../outils/venv-playwright/lib/python3*/site-packages/playwright/driver/node"))), "")
if not node:
    print("ÉCHEC node introuvable")
    sys.exit(1)
p = subprocess.run([node, os.path.join(ICI, "pistes-titre-js-test.js"), os.path.join(APP, "pistes_titre.js")], capture_output=True, text=True, timeout=60)
print(p.stdout + p.stderr, end="")
sys.exit(p.returncode)
