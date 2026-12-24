#!/usr/bin/env python3
"""Sous-titres externes des 6 films « remplacés » sans VO (pilote VF) restés dans la corbeille Radarr :
copie (jamais de déplacement) des .srt de l'ancien dossier vers le dossier actuel du film, renommés sur le nom du fichier actuel.
Préparé le 18/12/2026, NON APPLIQUÉ (contre-expertise : correction non jugée sûre d'office ; écrit sur le Trident).
Aucun fichier vidéo n'est copié, déplacé ni supprimé. Un .srt de même nom déjà présent n'est jamais écrasé.
usage : python3 -I srt-depuis-corbeille.py --simuler | --appliquer | --retour
  --retour : supprime uniquement les .srt listés dans plan/trident/remplacement-vf-etat/srt-copies.json (copiés par --appliquer)."""
import json, os, shutil, sys, urllib.request
CORB = '/srv/media/library/.corbeille/radarr'
JOURNAL = '/srv/media-stack/plan/trident/remplacement-vf-etat/srt-copies.json'
FILMS = {606: 'Annabelle Comes Home (2019) {tmdb-521029}', 640: 'Ruby Red (2013) {tmdb-175774}',
         639: 'Sapphire Blue (2014) {tmdb-279229}', 641: 'Emerald Green (2016) {tmdb-337556}',
         553: 'The First Great Train Robbery (1978) {tmdb-11583}', 579: 'I Am Dragon (2015) {tmdb-370964}'}
def _env(k, f='/srv/media-stack/secrets/apps.env'):
    for l in open(f):
        if l.startswith(k + '='): return l.split('=', 1)[1].strip().strip('"').strip("'")
def api(p):
    r = urllib.request.Request('http://127.0.0.1:7878/api/v3' + p, headers={'X-Api-Key': _env('RADARR_API_KEY')})
    return json.load(urllib.request.urlopen(r, timeout=60))
def hote(p): return p.replace('/data/trident', '/srv/media/trident', 1)
def main(a):
    if '--retour' in a:
        for d in json.load(open(JOURNAL)):
            if os.path.isfile(d) and d.endswith('.srt'): os.remove(d); print('supprimé', d)
        return
    if not ({'--simuler', '--appliquer'} & set(a)): sys.exit(__doc__)
    ok = '--appliquer' in a; faits = []
    for mid, dossier in FILMS.items():
        m = api(f'/movie/{mid}'); mf = m.get('movieFile') or {}
        src = os.path.join(CORB, dossier)
        if not mf or not os.path.isdir(src): print(mid, 'pas de fichier actuel ou dossier corbeille absent'); continue
        base = os.path.splitext(os.path.basename(mf['relativePath']))[0]
        dest_dir = hote(m['path'])
        for f in sorted(os.listdir(src)):
            if not f.endswith('.srt'): continue
            suffixe = f[f.rfind('].') + 1:] if '].' in f else '.' + '.'.join(f.split('.')[-2:])   # .en.srt, .fr.srt, .en.hi.srt
            dest = os.path.join(dest_dir, base + suffixe)
            if os.path.exists(dest): print(mid, 'existe déjà, laissé :', dest); continue
            print(('COPIE ' if ok else 'SIMULATION ') + os.path.join(src, f), '->', dest)
            if ok: shutil.copy2(os.path.join(src, f), dest); faits.append(dest)
    if ok:
        json.dump(faits, open(JOURNAL, 'w'), ensure_ascii=False, indent=1); print(len(faits), 'copie(s) ; journal', JOURNAL)
if __name__ == '__main__': main(sys.argv[1:])
