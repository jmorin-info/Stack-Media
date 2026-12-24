#!/usr/bin/env python3
"""pwa-icones.py : sprite d'icônes Lucide (ISC) de la PWA media-demandes (pwa-20261222, lot 4).

Lit les SVG du paquet npm `lucide-static` (déjà dépaqueté : `npm pack lucide-static@1.95.0 && tar xzf lucide-static-1.95.0.tgz`) et remplace, dans
config/demandes/app/page.html, le bloc entre les marqueurs  <!--ICONES-->  et  <!--/ICONES-->  par un sprite <svg><symbol id="i-NOM">…</symbol></svg>.
Aucun écrasement ailleurs ; sauvegarde « .avant-icones » à côté si absente.
  python3 -I scripts/pwa-icones.py --simuler  <dossier_package>     (liste les icônes, vérifie qu'elles existent)
  python3 -I scripts/pwa-icones.py --appliquer <dossier_package>
Retour arrière : sauvegardes/mobile-20261222/app/page.html (copie d'avant le lot 4)."""
import os, re, sys

NOMS = """mic tv play pause square skip-forward x check download circle-arrow-up bell hard-drive hourglass star arrow-left external-link
chevron-up chevron-down chevron-left chevron-right minus plus volume-1 volume-2 smartphone monitor-play trash-2 loader-circle house
calendar-days bookmark chart-no-axes-column search circle-check clapperboard file-down film info rotate-ccw rotate-cw captions
hard-drive-download keyboard folder-down circle-play circle-x triangle-alert eye circle-help layout-grid""".split()
PAGE = "/srv/media-stack/config/demandes/app/page.html"


def symbole(dossier, nom):
    t = open(os.path.join(dossier, "icons", nom + ".svg"), encoding="utf-8").read()
    m = re.search(r"<svg[^>]*>(.*)</svg>", t, re.S)
    interieur = re.sub(r"\s+", " ", m.group(1)).strip()
    return '<symbol id="i-%s" viewBox="0 0 24 24">%s</symbol>' % (nom, interieur)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1 or not ({"--simuler", "--appliquer"} & set(sys.argv)):
        print("usage : --simuler|--appliquer <dossier du paquet lucide-static>")
        return 2
    dossier = args[0]
    manque = [n for n in NOMS if not os.path.isfile(os.path.join(dossier, "icons", n + ".svg"))]
    if manque:
        print("icônes absentes du paquet :", " ".join(manque))
        return 1
    sprite = ('<!--ICONES--><svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">'
              + "".join(symbole(dossier, n) for n in NOMS) + "</svg><!--/ICONES-->")
    print("%d icônes, %d octets" % (len(NOMS), len(sprite)))
    if "--simuler" in sys.argv:
        return 0
    t = open(PAGE, encoding="utf-8").read()
    if "<!--ICONES-->" in t:
        t = re.sub(r"<!--ICONES-->.*?<!--/ICONES-->", lambda m: sprite, t, flags=re.S)
    else:
        t = t.replace("<body>", "<body>\n" + sprite, 1) if "<body>" in t else t
    if not os.path.exists("/srv/media-stack/sauvegardes/mobile-20261222/page.html.avant-icones"):
        open("/srv/media-stack/sauvegardes/mobile-20261222/page.html.avant-icones", "w", encoding="utf-8").write(open(PAGE, encoding="utf-8").read())
    open(PAGE, "w", encoding="utf-8").write(t)
    print("page.html mise à jour")
    return 0


if __name__ == "__main__":
    sys.exit(main())
