# -*- coding: utf-8 -*-
"""Bibliothèque des patchs « design TV » (design-tv-20261222) d'Arctic Fuse 3 : reprend v3lib (kit/design-v3) : marqueurs DTV-*, idempotents,
réversibles à l'octet près, XML contrôlé avant toute écriture.
Deux façons d'appeler un patch :
  patch-tv-X.py appliquer|retour|verifier DOSSIER_1080i            (scripts/design-tv-20261222.py, simulation)
  patch-tv-X.py appliquer|retour|verifier FICHIER [FICHIER2 ...]    (scripts/af3-patchs.sh : copies locales, dans l'ordre de FICHIERS)"""
import os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'design-v3'))
from v3lib import Ancre, Bloc, Perso, Rempl, lancer as _lancer_dossier  # noqa: F401  (réexportés pour les patchs)


def lancer(fichiers):
    a = sys.argv
    if len(a) >= 3 and not os.path.isdir(a[2]):
        noms = list(fichiers)
        if len(a) - 2 != len(noms): sys.exit('usage : %s appliquer|retour|verifier %s' % (a[0], ' '.join(noms)))
        d = tempfile.mkdtemp(prefix='dtv-', dir='/dev/shm' if os.path.isdir('/dev/shm') else None)
        try:
            for n, f in zip(noms, a[2:]): shutil.copyfile(f, os.path.join(d, n))
            try: _lancer_dossier(fichiers, [a[0], a[1], d])
            except SystemExit as e:
                if e.code not in (None, 0): raise
            if a[1] != 'verifier':
                for n, f in zip(noms, a[2:]):
                    t = open(os.path.join(d, n), 'rb').read()
                    if open(f, 'rb').read() != t: open(f, 'wb').write(t)
        finally: shutil.rmtree(d, ignore_errors=True)
        return
    _lancer_dossier(fichiers)
