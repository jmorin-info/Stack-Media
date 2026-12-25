#!/usr/bin/env python3
"""image_origine (image-origine-20261225) : règle de jmorin du 25/12 pour les animés et dessins animés : le FORMAT D'IMAGE D'ORIGINE
passe avant la résolution (« vraie image 4:3 »). Mesure du format réel d'un fichier (rapport d'affichage, bandes noires incrustées,
étirement) et verdict par rapport au format d'origine de l'œuvre (config/qualite/animes-format-origine.json).

Verdicts (champ « image d'origine » de la fiche) :
  conforme    image active au format d'origine (des bandes latérales autour d'un 4:3 dans un cadre 16:9 sont acceptées : l'image est entière)
  recadree    origine 4:3, image active 16:9 : le haut et le bas ont été coupés (ou l'image étirée : sans référence 4:3 du même épisode,
              les deux ne se distinguent pas ; dit « recadrée ou étirée »)
  etiree      pixels non carrés incohérents avec l'affichage (rapport d'affichage différent de l'image stockée sans raison)
  bandes      image entourée de bandes sur les quatre côtés (« fenêtre »), ou bandes haut/bas incrustées dans un fichier 16:9 d'origine 16:9
  non etabli  format d'origine inconnu, ou mesure impossible
Rien n'est écrit, aucun réseau (conteneur de sonde sans réseau, lecture seule)."""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_D = os.environ.get('QUALITE_DONNEES') or '/srv/media-stack/config/qualite'
REGLES = _D + '/animes-format-origine.json'
RAPPORTS = {'4:3': 4 / 3, '16:9': 16 / 9}
TOL = 0.06                      # 6 % : arrondis d'encodage (1920x1072, 848x472, 720x404) sans changer de format

SCRIPT = r'''
F="$1"
ffprobe -v error -select_streams v:0 -show_entries stream=width,height,sample_aspect_ratio,display_aspect_ratio:format=duration,bit_rate -of json "$F" || { echo ERREUR; exit 0; }
D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$F" | cut -d. -f1)
for P in 20 40 60 80; do
  S=$(( ${D:-600} * P / 100 ))
  echo "=====POS $S"
  timeout 60 ffmpeg -hide_banner -ss $S -i "$F" -map 0:v:0 -t 4 -vf cropdetect=limit=24:round=2:reset=0 -an -sn -f null - 2>&1 | grep -o 'crop=[0-9:]*' | tail -1
done
echo "=====FIN"
'''


def regles(chemin=None):
    try:
        return json.load(open(chemin or REGLES)).get('series') or []
    except (OSError, ValueError):
        return []


def origine(sonarr_id, absolu=None, r=None):
    """-> {format, certitude, source} pour l'épisode (numéro absolu ; None = première plage) ; « non établi » si rien."""
    for s in (r if r is not None else regles()):
        if s.get('sonarr_id') == sonarr_id:
            for p in s.get('plages') or []:
                if absolu is None or p['de'] <= absolu <= p['a']:
                    return {'format': p['format'], 'certitude': p.get('certitude'), 'source': p.get('source')}
    return {'format': 'non établi', 'certitude': 'non établi', 'source': 'série absente de animes-format-origine.json'}


def _ratio(t):
    if not t or t in ('0:1', 'N/A'):
        return None
    a, _, b = t.partition(':')
    try:
        return float(a) / float(b) if float(b) else None
    except ValueError:
        return None


def analyser(sortie):
    """Sortie du conteneur -> {w, h, sar, dar, debit, duree, actif:(w,h)|None, crops:[...]}."""
    s = sortie or ''
    if s.startswith('ERREUR') or '=====FIN' not in s:
        return {'erreur': s.strip()[:200] or 'sortie vide'}
    try:
        j = json.loads(s.split('=====POS')[0])
    except ValueError:
        return {'erreur': 'ffprobe illisible'}
    v = (j.get('streams') or [{}])[0]
    f = j.get('format') or {}
    crops = [tuple(map(int, c)) for c in re.findall(r'crop=(\d+):(\d+):(\d+):(\d+)', s)]
    # zone active : la PLUS GRANDE zone vue (une scène sombre donne une zone plus petite ; les bandes incrustées sont sur toutes)
    actif = max(crops, key=lambda c: c[0] * c[1])[:2] if crops else None
    return {'w': int(v.get('width') or 0), 'h': int(v.get('height') or 0), 'sar': v.get('sample_aspect_ratio'), 'dar': v.get('display_aspect_ratio'),
            'debit': int(f.get('bit_rate') or 0), 'duree': float(f.get('duration') or 0), 'actif': actif, 'crops': crops}


def proche(r, cible):
    return r is not None and abs(r - cible) / cible <= TOL


def verdict(m, orig):
    """-> (verdict, phrase). m = analyser(...) ; orig = origine(...)."""
    if not m or m.get('erreur') or not m.get('w'):
        return 'non etabli', 'mesure impossible'
    sar = _ratio(m.get('sar')) or 1.0
    w, h = m['w'], m['h']
    aw, ah = m.get('actif') or (w, h)
    stocke = w / h
    affiche = stocke * sar
    dar = _ratio(m.get('dar'))
    if dar and abs(dar - affiche) / affiche > TOL:
        return 'etiree', 'rapport d\'affichage %s incohérent avec l\'image stockée %dx%d (pixels %s)' % (m.get('dar'), w, h, m.get('sar'))
    actif = (aw / ah) * sar if ah else affiche
    bandes_hb, bandes_lat = ah < h * 0.97, aw < w * 0.97
    f = orig.get('format')
    if f not in RAPPORTS:
        return 'non etabli', 'format d\'origine non établi ; image mesurée %s' % ('%.2f:1' % actif)
    cible = RAPPORTS[f]
    if bandes_hb and bandes_lat:
        return 'bandes', 'image en fenêtre (bandes sur les quatre côtés), zone utile %dx%d' % (aw, ah)
    if bandes_hb and f in ('16:9', '4:3'):
        return 'bandes', 'bandes noires incrustées en haut et en bas (zone utile %dx%d, %.2f:1)' % (aw, ah, actif)
    if proche(actif, cible):
        if f == '16:9' and bandes_hb:
            return 'bandes', 'bandes noires incrustées en haut et en bas'
        return 'conforme', 'image %s au format d\'origine%s' % (f, ' (bandes latérales autour du 4:3, image entière)' if bandes_lat else '')
    if f == '4:3' and proche(actif, RAPPORTS['16:9']):
        return 'recadree', 'origine 4:3, image 16:9 : recadrée ou étirée'
    if f == '16:9' and proche(actif, RAPPORTS['4:3']):
        return 'recadree', 'origine 16:9, image 4:3 : côtés coupés (recadrage plein écran)'
    return 'non etabli', 'image %.2f:1 pour une origine %s' % (actif, f)


RX_RECADRE = re.compile(r'(?:^|[ ._\-\[(])(?:16x9|16[ ._]9|widescreen|ws|upscal\w*|ai[ ._-]?upscal\w*|remaster(?:ed|isé|isée)?|remastered)(?:$|[ ._\-\])])', re.I)


def refus_nom(titre, sonarr_id, absolu=None):
    """Classement et refus AVANT prise (le format réel ne se mesure qu'après) : pour une œuvre d'origine 4:3, une sortie dont le nom annonce
    un 16:9, un « remaster » ou un agrandissement est refusée (recadrage, lissage ou agrandissement probables). -> motif ou None."""
    if origine(sonarr_id, absolu).get('format') != '4:3':
        return None
    m = RX_RECADRE.search(titre or '')
    return ('origine 4:3 : sortie annoncée « %s » (recadrée ou retouchée probable)' % m.group(0).strip(' ._-[]()')) if m else None


def rang_source(titre):
    """Préférence aux sources disque non retouchées pour une œuvre 4:3 : Blu-ray (2), puis DVD remux / DVD (1), puis le reste (0)."""
    t = (titre or '').lower()
    if re.search(r'blu[ ._-]?ray|bdremux|bdrip', t): return 2
    if re.search(r'dvd', t): return 1
    return 0


def mesurer(chemin_conteneur):
    import qualite_lib as Q
    try:
        return analyser(Q._docker_sonde(SCRIPT, chemin_conteneur, 420).stdout)
    except Exception as e:
        return {'erreur': type(e).__name__}


if __name__ == '__main__':
    # lecture seule : image_origine.py <sonarr_id> <numéro absolu> <chemin vu par Sonarr>...
    if len(sys.argv) < 4:
        print(__doc__); sys.exit(2)
    o = origine(int(sys.argv[1]), int(sys.argv[2]))
    for c in sys.argv[3:]:
        m = mesurer(c); print(json.dumps({'chemin': c[-80:], 'mesure': {k: v for k, v in m.items() if k != 'crops'}, 'verdict': verdict(m, o)}, ensure_ascii=False))
