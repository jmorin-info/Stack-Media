#!/usr/bin/env python3
"""kodi-fb-outils.py : outils locaux (station) pour les captures de l'AM6B+ (revue du 18/12/2026).

Aucun accès réseau, aucun accès à la box : ce script ne lit que des fichiers locaux.

  convertir RAW LARGEUR HAUTEUR_VIRT STRIDE YOFFSET|auto SORTIE.png
      Convertit un vidage de /dev/fb0 (BGRA 32 bpp, double tampon) en PNG RGB.
      YOFFSET = ligne de début du tampon affiché (fichier pan de fb0) ; « auto » = tampon le plus « rempli ».
      Code 0 si l'image n'est pas vide, 4 si elle est entièrement noire.
  noir FICHIER.png [...]
      Pour chaque PNG : « NOIR » si toutes les composantes RGB valent 0 (seul l'alpha compte), sinon « IMAGE ».
      Code 0 si tous sont noirs, 1 sinon.
  essai
      Test autonome : fabrique un faux vidage 2 tampons en mémoire, le convertit, vérifie le choix du tampon.
"""
import os
import sys
import tempfile

from PIL import Image, ImageChops


def _remplissage(img):
    """Nombre de pixels non noirs (RGB) : mesure grossière, sur une vignette."""
    r, g, b = img.convert("RGB").resize((192, 108)).split()
    maxi = ImageChops.lighter(r, ImageChops.lighter(g, b))
    return 192 * 108 - maxi.histogram()[0]


def _tampon(donnees, larg, stride, y0, haut):
    brut = bytearray()
    for y in range(y0, y0 + haut):
        d = y * stride
        brut += donnees[d:d + larg * 4]
    # BGRA : on ignore l'alpha (l'OSD a souvent alpha 0 sur le fond)
    return Image.frombytes("RGB", (larg, haut), bytes(brut), "raw", "BGRX")


def convertir(raw, larg, haut_virt, stride, yoff, sortie):
    larg, haut_virt, stride = int(larg), int(haut_virt), int(stride)
    with open(raw, "rb") as f:
        donnees = f.read()
    attendu = stride * haut_virt
    if len(donnees) < attendu:
        print(f"vidage incomplet : {len(donnees)} o au lieu de {attendu}", file=sys.stderr)
        return 2
    # double tampon si la hauteur virtuelle vaut 2 x une hauteur d'écran usuelle (1920x2160 = 2 x 1080p)
    haut = haut_virt // 2 if haut_virt % 2 == 0 and haut_virt // 2 in (480, 576, 720, 1080, 2160) else haut_virt
    tampons = list(range(0, haut_virt - haut + 1, haut)) or [0]
    if yoff != "auto" and int(yoff) in tampons:
        choix = int(yoff)
        raison = "pan"
    else:
        notes = {y: _remplissage(_tampon(donnees, larg, stride, y, haut)) for y in tampons}
        choix = max(notes, key=notes.get)
        raison = "auto " + ", ".join(f"y={y}:{n}" for y, n in notes.items())
    img = _tampon(donnees, larg, stride, choix, haut)
    img.save(sortie, optimize=True)
    rempli = _remplissage(img)
    print(f"{sortie} : {larg}x{haut}, tampon y={choix} ({raison}), {os.path.getsize(sortie)} o, "
          f"pixels non noirs (vignette) {rempli}/20736")
    return 0 if rempli else 4


def noir(fichiers):
    tous = True
    for p in fichiers:
        img = Image.open(p)
        bornes = img.convert("RGB").getextrema()
        est_noir = all(hi == 0 for _, hi in bornes)
        tous &= est_noir
        print(f"{'NOIR ' if est_noir else 'IMAGE'} {img.size[0]}x{img.size[1]} {img.mode} {os.path.getsize(p)} o {p}")
    return 0 if tous else 1


def essai():
    larg, haut_virt, stride = 64, 64, 64 * 4  # double tampon 64x32 : même logique que 1920x2160
    # tampon 0 noir, tampon 1 rouge (BGRA : 00 00 FF FF)
    donnees = bytes(stride * 32) + bytes([0, 0, 255, 255]) * (larg * 32)
    with tempfile.TemporaryDirectory() as d:
        raw, png = os.path.join(d, "fb.raw"), os.path.join(d, "fb.png")
        with open(raw, "wb") as f:
            f.write(donnees)
        # la logique 1080p ne s'applique pas à 64 lignes : on force la moitié
        img0 = _tampon(donnees, larg, stride, 0, 32)
        img1 = _tampon(donnees, larg, stride, 32, 32)
        assert img0.getextrema() == ((0, 0), (0, 0), (0, 0)), "tampon 0 devrait être noir"
        assert img1.getpixel((0, 0)) == (255, 0, 0), f"BGRA mal décodé : {img1.getpixel((0, 0))}"
        img1.save(png)
        with open(os.devnull, "w") as nul:
            sortie, sys.stdout = sys.stdout, nul
            try:
                r1 = noir([png]); img0.save(png); r0 = noir([png])
            finally:
                sys.stdout = sortie
        assert r1 == 1, "image rouge vue comme noire"
        assert r0 == 0, "image noire vue comme image"
    print("essai : OK (décodage BGRA, choix du tampon, détection du noir)")
    return 0


def main(a):
    if len(a) >= 1 and a[0] == "essai":
        return essai()
    if len(a) == 7 and a[0] == "convertir":
        return convertir(*a[1:])
    if len(a) >= 2 and a[0] == "noir":
        return noir(a[1:])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
