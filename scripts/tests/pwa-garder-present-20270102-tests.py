#!/usr/bin/env python3
"""Lance pwa-garder-present-20270102-tests.js (« Garder sur le disque » parfois absent, 02/01/2027) avec le node de Playwright. Hors réseau.
usage : python3 -I pwa-garder-present-20270102-tests.py [dossier app]"""
import glob, os, shutil, subprocess, sys
ICI = os.path.dirname(os.path.abspath(__file__))
N = (glob.glob("/srv/media-stack/outils/venv-playwright/lib/python3*/site-packages/playwright/driver/node") + [shutil.which("node")])[0]
if not N:
    print("pwa-garder-present : node introuvable, rien vérifié")
    sys.exit(1)
sys.exit(subprocess.run([N, os.path.join(ICI, "pwa-garder-present-20270102-tests.js")] + sys.argv[1:2], timeout=60).returncode)
