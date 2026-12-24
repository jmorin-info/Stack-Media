#!/usr/bin/env python3
"""design-20261222 D8/D9 : planches de captures (un écran, quatre largeurs côte à côte) à partir des captures de design-20261222-rapide.py.
Usage : /opt/autre-service/venv/bin/python scripts/design-20261222-planches.py <dossier-sombre> <prefixe-sombre> <dossier-clair> <prefixe-clair> <sortie>
Lecture seule des PNG ; écrit des JPEG dans <sortie>."""
import glob, os, re, sys
from PIL import Image, ImageDraw

SOMBRE, PS, CLAIR, PC, OUT = sys.argv[1:6]
ECRANS = ["accueil", "fiche-film", "serie-saison", "recherche-dune", "telecommande", "reglages"]
LARG = [390, 820, 1180, 1440]
H = 760   # hauteur d'une vignette
os.makedirs(OUT, exist_ok=True)


def trouve(dossier, pre, mo, lg, ecran):
    for f in sorted(glob.glob(f"{dossier}/{pre}{mo}-{lg}-*.png")):
        if re.search(rf"-\d\d-{re.escape(ecran)}\.png$", f):
            return f
    return None


faites = []
for theme, dossier, pre in (("sombre", SOMBRE, PS), ("clair", CLAIR, PC)):
    for mo in ("chromium", "webkit"):
        for ecran in ECRANS:
            vign = []
            for lg in LARG:
                f = trouve(dossier, pre, mo, lg, ecran)
                if not f:
                    continue
                im = Image.open(f).convert("RGB")
                im = im.resize((max(1, round(im.width * H / im.height)), H))
                vign.append((lg, im))
            if not vign:
                continue
            fond = (244, 241, 234) if theme == "clair" else (24, 24, 27)
            W = sum(v.width for _, v in vign) + 24 * (len(vign) + 1)
            P = Image.new("RGB", (W, H + 64), fond)
            d = ImageDraw.Draw(P)
            x = 24
            for lg, v in vign:
                P.paste(v, (x, 48))
                d.text((x, 18), f"{lg} px", fill=(212, 165, 74) if theme == "sombre" else (122, 87, 16))
                x += v.width + 24
            d.text((W - 360, 18), f"{ecran} · {theme} · {mo}", fill=(160, 160, 160))
            nom = f"{OUT}/{ecran}-{theme}-{mo}.jpg"
            P.save(nom, quality=78)
            faites.append(nom)
print(len(faites), "planches dans", OUT)
