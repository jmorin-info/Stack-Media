# Génère les textures de la barre de téléchargement (une image par pas de 5 %) dans plugin.video.mes.demandes/resources/barre/.
# Station (Pillow) : python3 skin-demandes/generer-barres.py ; les fichiers sont versionnés avec l'add-on (21 PNG de quelques centaines d'octets).
# Chaque image : piste translucide + remplissage opaque, en blanc : le skin la teinte (bleu, vert, orange, rouge) par colordiffuse.
import os
from PIL import Image, ImageDraw
L, H, R = 400, 12, 6          # taille native ; étirée par le skin sur la largeur de l'affiche
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "plugin.video.mes.demandes", "resources", "barre")
os.makedirs(OUT, exist_ok=True)
S = 4                          # suréchantillonnage pour des bords lissés
for p in range(0, 101, 5):
    im = Image.new("RGBA", (L * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, L * S - 1, H * S - 1), radius=R * S, fill=(255, 255, 255, 90))
    w = int((L * S) * p / 100)
    if w > 0:
        fond = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ImageDraw.Draw(fond).rounded_rectangle((0, 0, max(w, 2 * R * S) - 1, H * S - 1), radius=R * S, fill=(255, 255, 255, 255))
        im = Image.alpha_composite(im, fond)
    im.resize((L, H), Image.LANCZOS).save(os.path.join(OUT, "p%03d.png" % p), optimize=True)
print("21 textures dans", os.path.normpath(OUT))
