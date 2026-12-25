"""image-cadrage (image-origine-20261225) : compare le cadrage de deux fichiers du même épisode : cherche, dans le fichier B, l'image qui correspond le mieux à une image de A,
en essayant plusieurs zooms centrés (1.0 = même cadrage ; > 1 = B montre PLUS que A ; < 1 = B montre MOINS, donc recadré)."""
import subprocess, sys, numpy as np
W, H = 192, 108
def raw(chemin, ss, duree=None, fps=None, w=W, h=H):
    vf = ('fps=%s,' % fps if fps else '') + 'scale=%d:%d,format=gray' % (w, h)
    cmd = ['docker', 'run', '--rm', '--network', 'none', '--user', '985:966', '--read-only', '--tmpfs', '/tmp:size=16m', '--memory', '512m',
           '-v', '/srv/media/debrid:/mnt/debrid:ro,rslave', '-v', '/srv/media/trident/Séries:/data/trident/series:ro', '--entrypoint', 'ffmpeg',
           'media-dovi:1', '-v', 'error', '-ss', str(ss), '-i', chemin] + (['-t', str(duree)] if duree else ['-frames:v', '1']) + ['-map', '0:v:0', '-vf', vf, '-f', 'rawvideo', '-']
    b = subprocess.run(cmd, capture_output=True, timeout=600).stdout
    return np.frombuffer(b, np.uint8).reshape(-1, h, w).astype(np.float32)
def zoom(img, z):
    # agrandit (z>1) ou réduit (z<1) autour du centre, sortie W x H
    h, w = img.shape; ys = (np.arange(H) - H / 2 + .5) / z + h / 2 - .5; xs = (np.arange(W) - W / 2 + .5) / z + w / 2 - .5
    ys = np.clip(np.round(ys).astype(int), 0, h - 1); xs = np.clip(np.round(xs).astype(int), 0, w - 1)
    return img[np.ix_(ys, xs)]
def ecart(a, b):
    a = (a - a.mean()) / (a.std() + 1e-6); b = (b - b.mean()) / (b.std() + 1e-6); return float(np.mean((a - b) ** 2))
def comparer(A, B, t, fen=90):
    """-> [(t_A, t_B, meilleur zoom de B, écart, écart à zoom 1.0)] ; écart < 0.3 = même image retrouvée."""
    res = []
    for tt in (t, t + 120, t + 240):
        a = raw(A, tt)
        if not len(a) or a[0].std() < 8: continue
        a = a[0]
        bs = raw(B, max(0, tt - fen), 2 * fen, 4)
        if not len(bs): continue
        i = int(np.argmin([ecart(a, b) for b in bs])); b = bs[i]
        zs = [0.75, 0.85, 0.9, 0.95, 1.0, 1.05, 1.1, 1.2, 1.33]
        e = [ecart(a, zoom(b, z)) for z in zs]
        res.append((tt, round(max(0, tt - fen) + i / 4, 2), zs[int(np.argmin(e))], round(min(e), 3), round(e[4], 3)))
    return res


def conclure(res):
    """-> 'meme' (même cadrage), 'moins' (B montre moins : recadré), 'plus' (B montre plus), 'non etabli' (image non retrouvée)."""
    bons = [r for r in res if r[3] < 0.3]
    if not bons: return 'non etabli'
    z = sorted(r[2] for r in bons)[len(bons) // 2]
    return 'meme' if 0.95 <= z <= 1.05 else ('moins' if z < 0.95 else 'plus')


if __name__ == '__main__':
    if len(sys.argv) < 4: print(__doc__); sys.exit(2)
    r = comparer(sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4] if len(sys.argv) > 4 else 90))
    for x in r: print('A t=%s  B t=%s  meilleur zoom de B=%s  écart=%s (zoom 1.0 : %s)' % x)
    print('conclusion :', conclure(r))
