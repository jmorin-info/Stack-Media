#!/usr/bin/env python3
"""Essai hors ligne : versions_lib.recommander et compat_box avec NaN / infini. Usage : python3 -I scripts/tests/versions-lib-nan-test.py"""
import os, sys
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(R, "config", "demandes", "app"))
sys.dont_write_bytecode = True
import versions_lib as VL
nan = float("nan")
a, b = {"id": "a", "cache": "local", "tier": 100, "score": nan}, {"id": "b", "cache": "local", "tier": 100, "score": 5, "taille": 1}
ko = 0
r1, r2 = VL.recommander([a, b]), VL.recommander([b, a])
print(("  ok  " if r1 == r2 == "b" else "  ÉCHEC  ") + "recommander : NaN sans effet sur le choix", (r1, r2)); ko += not (r1 == r2 == "b")
try:
    ok = VL.compat_box({"debit": float("inf")})["niveau"] == "ok" and VL.compat_box({"debit": nan})["niveau"] == "ok"
except Exception as e:
    ok = False
print(("  ok  " if ok else "  ÉCHEC  ") + "compat_box : débit infini ou NaN = non mesuré"); ko += not ok
sys.exit(1 if ko else 0)
