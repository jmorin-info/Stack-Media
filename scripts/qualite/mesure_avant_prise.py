#!/usr/bin/env python3
"""Mesure d'une version CHEZ LE DÉBRIDEUR avant de la prendre (audit-expert-integration-20261224, lot 2 ; interrupteur c5_mesure_avant_prise).

Même voie que remplacements-langue.py et son-animation.py : URL de lecture de CETTE release par media-stream (?hash=, cache vérifié),
puis lecture partielle dans le conteneur de sonde (réseau seulement vers le débrideur) : ffprobe (durée, pistes réelles, profil Dolby Vision,
cadence, débit), dovi_tool sur 120 images (FEL ou MEL), cropdetect sur 3 x 24 images (cadre). Aucune recherche d'indexeur, rien n'est pris.

Utilisé par ameliorer.py (donc file-remux.py) et qualite-audit.py quand c5_mesure_avant_prise = actif.
Essai en lecture seule sur des cas réels : python3 -I mesure_avant_prise.py --lire TMDB HASH [--duree-possede S]
"""
import importlib.util, json, os, re, subprocess, sys
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import qualite_lib as Q

DOSSIER = Q.DONNEES + '/mesure-avant-prise'
JOURNAL = DOSSIER + '/mesures.jsonl'

SCRIPT = r'''read -r U
timeout 200 ffprobe -v error -show_entries stream=index,codec_type,codec_name,profile,width,height,channels,r_frame_rate,color_transfer:stream_side_data:stream_tags=language,title:format=duration,bit_rate -of json "$U" > /tmp/p.json 2>/tmp/p.err || { echo "ERREUR"; head -c 200 /tmp/p.err; exit 0; }
cat /tmp/p.json
echo "=====RPU"
rm -f /tmp/rpu.bin
timeout 120 ffmpeg -v error -ss 300 -i "$U" -map 0:v:0 -c:v copy -bsf:v hevc_mp4toannexb -frames:v 120 -f hevc - 2>/dev/null | dovi_tool extract-rpu -i - -o /tmp/rpu.bin >/dev/null 2>&1
[ -s /tmp/rpu.bin ] && dovi_tool info -i /tmp/rpu.bin --summary 2>&1 | head -12
echo "=====CADRE"
for SS in 900 2700 4500; do
  timeout 90 ffmpeg -v info -ss $SS -i "$U" -map 0:v:0 -vf cropdetect=limit=0.1:round=2:reset=0 -frames:v 24 -f null - 2>&1 | grep -o 'crop=[0-9]*:[0-9]*:[0-9]*:[0-9]*' | tail -1
done
'''


def analyser(sortie):
    """Sortie du script de sonde -> mesure {duree, w, h, cadence, debit_video, dv, hdr, pistes, cadres} (pure, testée hors ligne)."""
    if not sortie or sortie.startswith('ERREUR'):
        return {'erreur': (sortie or 'aucune sortie').strip()[:200]}
    entete, _, reste = sortie.partition('=====RPU')
    rpu, _, cadre = reste.partition('=====CADRE')
    try:
        d = json.loads(entete)
    except ValueError:
        return {'erreur': 'ffprobe illisible'}
    flux = d.get('streams') or []
    v = next((x for x in flux if x.get('codec_type') == 'video' and (x.get('height') or 0) > 0), {})
    m = {'w': v.get('width') or 0, 'h': v.get('height') or 0, 'duree': int(float((d.get('format') or {}).get('duration') or 0)), 'pistes': []}
    try:
        a, b = (v.get('r_frame_rate') or '0/1').split('/')
        m['cadence'] = round(int(a) / int(b), 3) if int(b) else 0
    except ValueError:
        m['cadence'] = 0
    ct = v.get('color_transfer', '')
    m['hdr'] = 'HDR10' if ct == 'smpte2084' else ('HLG' if ct == 'arib-std-b67' else 'SDR')
    dv = [x for x in (v.get('side_data_list') or []) if 'dv_profile' in x]
    if not dv:
        m['dv'] = 'aucun'
    else:
        prof = int(dv[0]['dv_profile'])
        if prof == 7:
            r = re.search(r'Profile:\s*7\s*\((FEL|MEL)\)', rpu)
            m['dv'] = '7-' + r.group(1) if r else '7-?'
        else:
            m['dv'] = str(prof) if prof in (5, 8) else f'autre:{prof}'
    m['sous_titres'] = sorted({Q.norm_langue({k.lower(): val for k, val in (x.get('tags') or {}).items()}.get('language'))
                               for x in flux if x.get('codec_type') == 'subtitle'})      # coherence-20261225 : pour dire une perte de ST FR
    for x in flux:
        if x.get('codec_type') != 'audio':
            continue
        tags = {k.lower(): val for k, val in (x.get('tags') or {}).items()}
        titre = (tags.get('title') or '').lower()
        if 'comment' in titre or 'audiodesc' in titre:
            continue
        m['pistes'].append({'codec': x.get('codec_name'), 'profil': x.get('profile') or '', 'canaux': x.get('channels') or 0,
                            'langue': Q.norm_langue(tags.get('language')), 'titre': tags.get('title') or ''})
    debit_total = int((d.get('format') or {}).get('bit_rate') or 0) / 1e6
    m['debit_video'] = round(max(0.0, debit_total - 1.5 * len(m['pistes'])), 1)     # pistes audio : ~1,5 Mb/s chacune au plus (borne prudente)
    m['cadres'] = []
    for c in re.findall(r'crop=(\d+):(\d+):\d+:\d+', cadre):
        w, h = int(c[0]), int(c[1])
        if w and h:
            m['cadres'].append(round(w / h, 2))
    return m


def _rl():
    os.environ.setdefault('RL_DONNEES', DOSSIER)
    os.makedirs(DOSSIER, exist_ok=True)
    s = importlib.util.spec_from_file_location('rl_mesure', ICI + '/remplacements-langue.py')
    rl = importlib.util.module_from_spec(s)
    s.loader.exec_module(rl)
    return rl


def mesurer(tmdb, info_hash):
    """Mesure de la release `info_hash` du film `tmdb` chez le débrideur. Jamais d'exception : {'erreur': ...} si indisponible."""
    try:
        rl = _rl()
        url, fichier, taille = rl.lire_chez_debrideur('movie', tmdb, info_hash)
    except Exception as e:
        return {'erreur': 'indisponible chez le débrideur (%s)' % type(e).__name__}
    base = ['docker', 'run', '--rm', '-i', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--read-only', '--tmpfs', '/tmp:size=64m',
            '--user', f'{Q.PUID}:{Q.PGID}', '--memory', '768m', '--cpus', '1', '--cpu-shares', '64', '--blkio-weight', '10',
            '--dns', '1.1.1.1', '--dns', '1.0.0.1', '-v', f'{Q.DOVI_TOOL}:/usr/local/bin/dovi_tool:ro', '--entrypoint', 'sh', Q.IMAGE_SONDE, '-c', SCRIPT]
    try:
        p = subprocess.run(base, input=url + '\n', capture_output=True, text=True, timeout=900)
    except subprocess.TimeoutExpired:
        return {'erreur': 'délai de lecture dépassé'}
    m = analyser(p.stdout)
    m['fichier'] = fichier; m['taille'] = taille
    try:
        with open(JOURNAL, 'a') as j:
            j.write(json.dumps({'date': Q.horodatage(), 'tmdb': tmdb, 'hash': info_hash, 'mesure': m}, ensure_ascii=False) + '\n')
    except OSError:
        pass
    return m


def confirmer(film, c, etat):
    """Lot 2 : la version en cache est mesurée avant la prise. -> (garder, c mesuré, motif). Interrupteur coupé : (True, c, '') sans rien lire."""
    if Q.regle_v2('c5_mesure_avant_prise') != 'actif':
        return True, c, ''
    m = mesurer(film['tmdbId'], c['rel']['infoHash'])
    mi = ((film.get('movieFile') or {}).get('mediaInfo') or {})
    v, motif, cm = Q.juger_mesure(film, c, m, etat, Q.duree_s(mi.get('runTime')))
    return v == 'remplace', cm, motif or ''


def principal():
    a = sys.argv[1:]
    if '--lire' not in a:
        print(__doc__); sys.exit(2)
    i = a.index('--lire')
    m = mesurer(int(a[i + 1]), a[i + 2])
    print(json.dumps(m, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    principal()
