#!/usr/bin/env python3
"""pistes_mesure.py (coherence-20261225, contrôle après arrivée) : mesure de TOUTES les pistes d'un fichier et comparaison aux promesses
de son nom. Utilisé par controle-arrivee.py ; fonctions pures testées hors ligne (scripts/tests/controle-arrivee-test.py).

  - TOUTES les pistes vidéo : enregistrement Dolby Vision (ffprobe) ET RPU lu par dovi_tool sur 48 images, pour chaque piste HEVC.
    Un Dolby Vision qui n'est que dans une 2e piste vidéo (remux « double piste ») est dit tel quel : « Dolby Vision dans une piste
    séparée, lu comme HDR10 par la box » (Kodi ne lit qu'une piste vidéo).
  - TOUTES les pistes son, la VO d'abord (langue d'origine du film ; à défaut, la langue non française la plus présente).
Aucune écriture, aucun réseau : conteneur de sonde de qualite_lib (lecture seule, --network none)."""
import json, re

SCRIPT = r'''
F="$1"; POS="${2:-0}"
ffprobe -v error -show_entries stream=index,codec_type,codec_name,profile,width,height,color_transfer,channels:stream_tags=language,title:stream_side_data=dv_profile,dv_bl_signal_compatibility_id,el_present_flag:format=duration,size -of json "$F" > /tmp/p.json 2>/tmp/p.err || { echo "ERREUR lecture"; head -c 200 /tmp/p.err; exit 0; }
cat /tmp/p.json
for I in $(ffprobe -v error -select_streams v -show_entries stream=index,codec_name -of csv=p=0 "$F" | sed -n 's/^\([0-9]*\),hevc$/\1/p'); do
  echo "=====RPU $I"
  rm -f /tmp/s.hevc /tmp/r.bin
  timeout 120 ffmpeg -v quiet -ss "$POS" -i "$F" -map 0:$I -c copy -bsf:v hevc_mp4toannexb -frames:v 48 -f hevc /tmp/s.hevc
  dovi_tool extract-rpu /tmp/s.hevc -o /tmp/r.bin >/dev/null 2>&1 && dovi_tool info -s -i /tmp/r.bin 2>&1 | head -12 || echo "SANS RPU"
done
echo "=====FIN"
'''

LIB_SON = {6: 'TrueHD Atmos', 5: 'DTS:X', 4: 'TrueHD', 3: 'sans perte', 2: 'DD+ Atmos', 1: 'compressé'}


def analyser(sortie):
    """Sortie du conteneur -> {erreur, duree, taille, video: [...], audio: [...]} ; video[i] = {index, w, h, transfert, dv_conf, rpu}."""
    s = sortie or ''
    if s.startswith('ERREUR') or '=====FIN' not in s:
        return {'erreur': (s.strip()[:200] or 'sortie vide')}
    tete, _, reste = s.partition('=====RPU') if '=====RPU' in s else s.partition('=====FIN')
    try:
        d = json.loads(tete)
    except ValueError:
        return {'erreur': 'ffprobe illisible'}
    rpu = {}
    for bloc in re.split(r'=====RPU ', '=====RPU ' + reste)[1:] if '=====RPU' in s else []:
        i, _, txt = bloc.partition('\n')
        txt = txt.split('=====FIN')[0]
        p = re.search(r'Profile:\s*(\d+)(?:\s*\((FEL|MEL)\))?', txt)
        cm = re.search(r'CM v([\d.]+)', txt)
        rpu[int(i.strip() or -1)] = {'profil': p.group(1), 'couche': p.group(2), 'cm': cm.group(1) if cm else None} if p else None
    video, audio, sous_titres = [], [], []
    for x in d.get('streams') or []:
        tags = {k.lower(): v for k, v in (x.get('tags') or {}).items()}
        if x.get('codec_type') == 'video' and x.get('codec_name') not in ('mjpeg', 'png'):
            conf = [y for y in (x.get('side_data_list') or []) if 'dv_profile' in y]
            video.append({'index': x.get('index'), 'w': int(x.get('width') or 0), 'h': int(x.get('height') or 0), 'codec': x.get('codec_name'),
                          'transfert': x.get('color_transfer'), 'dv_conf': conf[0].get('dv_profile') if conf else None,
                          'rpu': rpu.get(x.get('index'))})
        elif x.get('codec_type') == 'subtitle':
            sous_titres.append((tags.get('language') or 'und').lower())
        elif x.get('codec_type') == 'audio':
            audio.append({'codec': x.get('codec_name'), 'profil': x.get('profile') or '', 'canaux': int(x.get('channels') or 0),
                          'langue': (tags.get('language') or 'und').lower(), 'titre': tags.get('title') or ''})
    f = d.get('format') or {}
    return {'erreur': None, 'duree': float(f.get('duration') or 0), 'taille': int(f.get('size') or 0), 'video': video, 'audio': audio, 'sous_titres': sous_titres}


def dolby_vision(m):
    """-> (etat, profil) : 'principal' (lu par la box), 'separe' (seulement dans une autre piste vidéo), 'aucun'."""
    v = m.get('video') or []
    if not v:
        return 'aucun', None
    p = v[0]
    if p.get('dv_conf') or p.get('rpu'):
        r = p.get('rpu') or {}
        return 'principal', (r.get('profil') or str(p.get('dv_conf'))) + (('-' + r['couche']) if r.get('couche') else '')
    for x in v[1:]:
        if x.get('rpu') or x.get('dv_conf'):
            r = x.get('rpu') or {}
            return 'separe', (r.get('profil') or str(x.get('dv_conf'))) + (('-' + r['couche']) if r.get('couche') else '')
    return 'aucun', None


def rang_piste(a):
    t = ('%s %s' % (a.get('codec') or '', a.get('profil') or '')).lower()
    if 'truehd' in t and 'atmos' in t: return 6
    if 'dts' in t and ('dts:x' in t or 'dts-x' in t or '+ dts:x' in t): return 5
    if 'truehd' in t: return 4
    if ('dts' in t and ('hd ma' in t or 'dts-hd ma' in t)) or a.get('codec') in ('flac', 'pcm_s24le', 'pcm_s16le', 'alac'): return 3
    if a.get('codec') == 'eac3' and 'atmos' in t: return 2
    return 1


NORM = {'fra': 'fre', 'fr': 'fre', 'french': 'fre', 'en': 'eng', 'english': 'eng', 'ja': 'jpn', 'japanese': 'jpn'}


def son_vo(m, vo=None):
    """-> {'langue', 'rang', 'libelle'} de la meilleure piste en VO (langue d'origine ; à défaut la non française la plus présente)."""
    a = m.get('audio') or []
    if not a:
        return None
    langs = [NORM.get(x['langue'], x['langue']) for x in a]
    if not vo or vo not in langs:
        autres = [l for l in langs if l not in ('fre', 'und')]
        vo = max(set(autres), key=autres.count) if autres else langs[0]
    cands = [x for x, l in zip(a, langs) if l == vo] or a
    b = max(cands, key=rang_piste)
    can = {8: '7.1', 6: '5.1', 2: '2.0', 1: '1.0'}.get(b['canaux'], str(b['canaux']))
    return {'langue': vo, 'rang': rang_piste(b), 'libelle': '%s %s (%s)' % (LIB_SON[rang_piste(b)] if rang_piste(b) > 1 else (b['codec'] or '?').upper(), can, vo)}


def promesses(nom):
    """Ce que le nom d'une release promet."""
    t = re.sub(r'[\s_]+', '.', nom or '').upper()
    p = {}
    if re.search(r'(^|[.\-\[(])(DV|DOVI|DOLBY\.?VISION)([.\-\])]|$)', t):
        p['dv'] = True
        m = re.search(r'\b(FEL|MEL)\b|\bP(7|8|5)\b', t.replace('.', ' '))
        if m:
            p['dv_detail'] = m.group(1) or m.group(2)
    if 'ATMOS' in t: p['atmos'] = True
    if 'TRUEHD' in t: p['truehd'] = True
    if re.search(r'DTS[.\-]?X\b|DTS[.:]X', t): p['dtsx'] = True
    elif re.search(r'DTS[.\-]?HD', t):
        p['dtshd'] = True
        if re.search(r'DTS[.\-]?HD[.\-]?MA\b', t):
            p['dtsma'] = True                    # lexique-equipes-20261225 : « DTS-HD MA » (sans perte), pas seulement « DTS-HD »
    if re.search(r'(^|[.\-\[(])VF2([.\-\])]|$)', t):
        p['vf2'] = True                          # lexique-equipes-20261225 : VF2 = deux doublages français (France et Québec)
    r = re.search(r'\b(2160|1080|720)P\b', t.replace('.', ' '))
    if r: p['res'] = int(r.group(1))
    if 'REMUX' in t: p['remux'] = True
    return p


def comparer(p, m, vo=None):
    """Promesses du nom contre la mesure -> liste d'écarts en mots simples (vide = tout est là). Le son se juge sur TOUTES les pistes."""
    e = []
    v = m.get('video') or []
    etat, prof = dolby_vision(m)
    if p.get('dv') and etat == 'aucun':
        e.append('Dolby Vision annoncé, absent du fichier (mesuré)')
    elif p.get('dv') and etat == 'separe':
        e.append('Dolby Vision dans une piste séparée (profil %s), lu comme HDR10 par la box' % prof)
    elif p.get('dv_detail') in ('FEL', 'MEL') and prof and not prof.endswith(p['dv_detail']):
        e.append('Dolby Vision %s annoncé, %s mesuré' % (p['dv_detail'], prof))
    rangs = [rang_piste(a) for a in m.get('audio') or []]
    codecs = ' '.join(('%s %s' % (a['codec'], a['profil'])).lower() for a in m.get('audio') or [])
    if p.get('atmos') and 'atmos' not in codecs:
        e.append('Atmos annoncé, aucune piste Atmos')
    if p.get('truehd') and 'truehd' not in codecs:
        e.append('TrueHD annoncé, aucune piste TrueHD')
    if p.get('dtsx') and not any(r == 5 for r in rangs):
        e.append('DTS:X annoncé, aucune piste DTS:X')
    if p.get('dtshd') and not ('dts' in codecs and ('hd ma' in codecs or 'hd hra' in codecs or 'dts-hd' in codecs)):
        e.append('DTS-HD annoncé, aucune piste DTS-HD')
    if p.get('dtsma') and 'dts' in codecs and not re.search(r'hd[ .\-]?ma\b|dts-hd ma', codecs):
        autres = sorted({a['profil'] or a['codec'] for a in m.get('audio') or [] if 'dts' in (a['codec'] or '').lower()})
        e.append('DTS-HD MA annoncé, autre son mesuré (%s)' % ', '.join(autres)[:60])
    if p.get('vf2'):
        fr = [a for a in m.get('audio') or [] if (a.get('langue') or '').lower() in ('fre', 'fra', 'fr', 'french')]
        if len(fr) < 2:
            e.append('VF2 annoncé, %d piste française mesurée' % len(fr) if len(fr) <= 1 else '')
    if p.get('res') and v and v[0]['h'] and v[0]['w'] < {2160: 3000, 1080: 1700, 720: 1200}[p['res']]:
        e.append('%dp annoncé, image de %dx%d' % (p['res'], v[0]['w'], v[0]['h']))
    return e


def mesurer(chemin_conteneur, duree_min=None):
    """Mesure d'un fichier de la médiathèque (chemin vu par Radarr / Sonarr) : conteneur de sonde sans réseau, lecture seule.
    Position de lecture : 10 minutes (le début peut n'être que des logos sans RPU)."""
    import subprocess, qualite_lib as Q
    pos = 600 if not duree_min or duree_min > 20 else 60
    try:
        p = Q._docker_sonde(SCRIPT.replace('${2:-0}', str(pos)), chemin_conteneur, 420)
    except subprocess.TimeoutExpired:
        return {'erreur': 'délai de lecture dépassé'}
    return analyser(p.stdout)


# ---------------------------------------------------------------- file des remux : mise en tête (contrôle après arrivée, contrôle des remplacements)
import fcntl, os
_D = os.environ.get('QUALITE_DONNEES') or '/srv/media-stack/config/qualite'
FILE_REMUX = _D + '/file-remux.json'
VERROU = _D + '/ameliorer.lock'            # même verrou que ameliorer / file-remux (écriture de file-remux.json)
SAUVE_FILE = _D + '/controle-arrivee/file-remux.avant.json'
_SAUVE_FAITE = False


def _charger(chemin, defaut):
    try:
        return json.load(open(chemin))
    except (OSError, ValueError):
        return defaut


def _ecrire(chemin, obj):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)


def en_tete_file_remux(film_id, titre, motif_texte, simuler, origine, maintenant=None):
    """Film en tête de la file des remux (prio 0, état attente). Verrou commun ; un verrou tenu = réessai au passage suivant (False)."""
    if simuler:
        return True
    os.makedirs(os.path.dirname(FILE_REMUX), exist_ok=True)
    lock = open(VERROU, 'a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    try:
        d = _charger(FILE_REMUX, {'films': []})
        global _SAUVE_FAITE
        if not _SAUVE_FAITE:                           # copie d'avant, une fois par passage (--retour)
            os.makedirs(os.path.dirname(SAUVE_FILE), exist_ok=True)
            _ecrire(SAUVE_FILE, d)
            _SAUVE_FAITE = True
        quand = maintenant or __import__('qualite_lib').horodatage()
        e = next((x for x in d['films'] if x.get('id') == film_id), None)
        if e is None:
            d['films'].append({'id': film_id, 'titre': titre, 'motif': 'qualite', 'ajoute': quand, 'etat': 'attente',
                               'message': 'promesse non tenue : ' + motif_texte, 'dernier_examen': 0, 'prio': 0, 'origine': origine})
        else:
            e.setdefault('avant_controle_arrivee', [e.get('motif'), e.get('etat'), e.get('prio')])
            e.update({'motif': 'qualite', 'etat': 'attente', 'prio': 0, 'dernier_examen': 0, 'message': 'promesse non tenue : ' + motif_texte,
                      'origine': origine, 'remis': quand})
        _ecrire(FILE_REMUX, d)
        return True
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()
