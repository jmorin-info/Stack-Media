#!/usr/bin/env python3
"""design-20261222 D8 : contrastes des jetons de couleur des deux thèmes (WCAG 2.x). Lit les jetons dans config/demandes/app/design.js.
Seuils : texte et icônes 4,5:1 ; usage : python3 scripts/design-20261222-contrastes.py (code 1 si une paire est sous le seuil)."""
import os, re, sys

JS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "demandes", "app", "design.js")
src = open(JS, encoding="utf-8").read()


def jetons(bloc):
    return {k: v for k, v in re.findall(r"--([a-z0-9-]+):(#[0-9A-Fa-f]{6})\b", bloc)}


sombre = jetons(re.search(r":root,:root:root\{[^}]*\}", src).group(0))
sombre.update(jetons(re.search(r":root:root\{--sur-t1[^}]*\}", src).group(0)))
clair = dict(sombre)
clair.update(jetons(re.search(r'html\[data-theme="clair"\]:root:root\{[^}]*\}', src).group(0)))


def lum(h):
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


PAIRES = [("t1", f) for f in ("s0", "s1", "s2", "s3")] + [("t2", f) for f in ("s0", "s1", "s2")] + [("t3", f) for f in ("s0", "s1", "s2")] + \
         [("laiton", f) for f in ("s0", "s1", "s2")] + [("sur-laiton", "laiton-fond"), ("sur-t1", "t1"), ("bd-ok-txt", "bd-ok-fond"),
                                                         ("bd-laiton-txt", "bd-laiton-fond"), ("ok", "s1"), ("bad", "s1"), ("bad", "s2")]
ko = 0
for nom, J in (("sombre", sombre), ("clair", clair)):
    print("thème %s" % nom)
    for a, b in PAIRES:
        if a not in J or b not in J:
            continue
        r = ratio(J[a], J[b])
        bon = r >= 4.5
        ko += not bon
        print("  %s %-14s sur %-14s %5.2f:1 %s" % ("ok " if bon else "BAS", a, b, r, "" if bon else "(< 4,5)"))
print("Résultat : %d paire(s) sous 4,5:1" % ko)
sys.exit(1 if ko else 0)
