#!/usr/bin/env python3
"""Vérité du fichier (qualite-preuve-20261223) : ce que le NOM d'une release annonce, comparé à ce que le FICHIER contient.

Lecture seule, priorité basse : ffprobe (flux, débit, profils audio : TrueHD + Atmos, DD+ + Atmos/JOC, DTS-HD MA + DTS:X) et dovi_tool
(RPU : profil Dolby Vision et couche d'amélioration FEL / MEL) dans le conteneur de sonde SANS réseau de qualite_lib (mêmes garde-fous :
lecture seule, --cap-drop ALL, 1 cœur, poids disque 10), lecture PARTIELLE (en-têtes + 120 images + 1 image pour le HDR10+) : sur un lien du
débrideur, quelques dizaines de Mo au plus. Rien n'est écrit dans Radarr / Sonarr.

Usage :
  python3 -I verite-fichier.py --simuler [--n 60] [--graine 20261223]   échantillon réparti (films 4K / 1080p / débrideur / séries / animés)
  python3 -I verite-fichier.py --nuit [--n 4]                           quelques fichiers au hasard (épreuve permanente), sans relire les déjà lus
  python3 -I verite-fichier.py --fichier radarr:ID | sonarr:EPISODEFILEID   un fichier (contrôle après arrivée)
Sorties : config/qualite/preuve/verite.db (table verite), verite-dernier.md."""
import datetime, json, os, random, re, sqlite3, subprocess, sys
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.dirname(ICI))
import qualite_lib as Q          # noqa: E402
import reference as REF          # noqa: E402
import importlib.util            # noqa: E402
_spec = importlib.util.spec_from_file_location('dvcm', os.path.join(os.path.dirname(ICI), 'dv-cm.py'))
DVCM = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(DVCM)   # dv-cm-20261224 : fiche image, signalements, image media-dovi:2

SORTIE = '/srv/media-stack/config/qualite/preuve'
DB = SORTIE + '/verite.db'

SCRIPT = r'''
F="$1"
ffprobe -v error -show_entries format=bit_rate,duration,size:stream=index,codec_type,codec_name,profile,channels,channel_layout,width,height,pix_fmt,color_primaries,color_transfer,bit_rate:stream_tags=language,title,BPS,BPS-eng:stream_side_data_list -of json "$F" > /tmp/p.json 2>/tmp/p.err || { echo "ERREUR lecture"; head -c 200 /tmp/p.err; exit 0; }
cat /tmp/p.json
echo "=====MEDIAINFO"
command -v mediainfo >/dev/null 2>&1 && timeout 120 mediainfo --ParseSpeed=0 --Output=JSON "$F" 2>/dev/null | tr -d '\n'
echo
echo "=====HDR10P"
# dv-cm-20261224 (A-15) : HDR10+ cherché sur 3 x 8 images (10, 40, 70 % du film) au lieu des 2 premières
D=$(sed -n 's/.*"duration": *"\([0-9]*\).*/\1/p' /tmp/p.json | head -1); D=${D:-0}
if [ "$D" -gt 600 ]; then P="$((D/10)) $((D*4/10)) $((D*7/10))"; else P="0"; fi
N=0; T=0
for SS in $P; do
  c=$(timeout 60 ffprobe -v error -read_intervals "${SS}%+#8" -select_streams v:0 -show_frames -show_entries frame=side_data_list -of compact "$F" 2>/dev/null | grep -c "2094-40")
  N=$((N+${c:-0})); T=$((T+8))
done
echo "HDR10P $N $T"
echo "=====RPU"
if grep -q dv_profile /tmp/p.json; then
for SS in 300 60 0; do
  rm -f /tmp/rpu.bin
  ffmpeg -v error -ss $SS -i "$F" -map 0:v:0 -c:v copy -bsf:v hevc_mp4toannexb -frames:v 120 -f hevc - 2>/dev/null | dovi_tool extract-rpu -i - -o /tmp/rpu.bin >/dev/null 2>&1
  [ -s /tmp/rpu.bin ] && break
done
[ -s /tmp/rpu.bin ] && dovi_tool info -i /tmp/rpu.bin --summary 2>&1 | head -14
fi
'''


def docker_sonde(chemin, delai=300):
    cmd = ['nice', '-n', '19', 'ionice', '-c', '3', 'docker', 'run', '--rm', '--network', 'none', '--user', f'{Q.PUID}:{Q.PGID}',
           '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--read-only', '--tmpfs', '/tmp:size=64m', '--memory', '768m',
           '--cpus', '1', '--cpu-shares', '64', '--blkio-weight', '10', '-v', f'{Q.DOVI_TOOL}:/usr/local/bin/dovi_tool:ro',
           '-v', '/srv/media/library:/data/library:ro,rslave', '-v', '/srv/media/debrid:/mnt/debrid:ro,rslave',
           '-v', '/srv/media/trident/Films:/data/trident/films:ro', '-v', '/srv/media/trident/Séries:/data/trident/series:ro',
           '--entrypoint', 'sh', DVCM.image_sonde(), '-c', SCRIPT, 'sh', chemin]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=delai)


def lire_fichier(chemin):
    """-> dict réel : res, hdr, dv ('aucun'|'5'|'7-FEL'|'7-MEL'|'7-?'|'8'), hdr10plus, debit (Mbit/s), audio [(codec, profil, canaux, langue, titre)],
    langues audio, langues sous-titres, erreur."""
    r = {'erreur': None}
    try:
        p = docker_sonde(chemin)
    except subprocess.TimeoutExpired:
        return {'erreur': 'délai'}
    s = p.stdout
    if s.startswith('ERREUR') or '=====HDR10P' not in s:
        return {'erreur': (s.strip() or p.stderr.strip())[:200] or 'sortie vide'}
    avant, _, reste = s.partition('=====HDR10P')
    entete, _, mi_txt = avant.partition('=====MEDIAINFO')
    hp, _, rpu = reste.partition('=====RPU')
    try:
        j = json.loads(entete)
    except ValueError:
        return {'erreur': 'ffprobe illisible'}
    try:
        mi = json.loads(mi_txt.strip()) if mi_txt.strip() else {}
    except ValueError:
        mi = {}
    flux = j.get('streams') or []
    v = next((x for x in flux if x.get('codec_type') == 'video' and x.get('codec_name') not in ('mjpeg', 'png')), {})
    l, h = int(v.get('width') or 0), int(v.get('height') or 0)
    r['res'] = 2160 if (l >= 3000 or h >= 2000) else 1080 if (l >= 1700 or h >= 1000) else 720 if (l >= 1100 or h >= 700) else 480
    r['codec_video'] = v.get('codec_name')
    ct = v.get('color_transfer', '')
    r['hdr'] = 'HDR10' if ct == 'smpte2084' else ('HLG' if ct == 'arib-std-b67' else 'SDR')
    dv = [x for x in (v.get('side_data_list') or []) if 'dv_profile' in x]
    if not dv:
        r['dv'] = 'aucun'
    else:
        prof = int(dv[0]['dv_profile'])
        if prof == 7:
            m = re.search(r'Profile:\s*7\s*\((FEL|MEL)\)', rpu)
            r['dv'] = '7-' + m.group(1) if m else '7-?'
        else:
            r['dv'] = str(prof)
        r['dv_bl_compat'] = dv[0].get('dv_bl_signal_compatibility_id')
    # dv-cm-20261224 (A-2, A-14, A-15) : fiche image (bits, primaires, master, MaxCLL/FALL, débit vidéo, encodeur, sous-titres et
    # drapeau forcé) ; HDR10+ : 3 x 8 images, ou MediaInfo (SMPTE ST 2094 App 4)
    vid = dict(v); vid['tags'] = (v.get('tags') or {})
    fiche = DVCM.analyser_fiche({'streams': [vid]}, mi, hp)
    r['image'] = {k: x for k, x in fiche.items() if k not in ('audio',)}
    r['hdr10plus'] = bool(fiche.get('hdr10plus'))
    fmt = j.get('format') or {}
    try:
        r['debit'] = round(int(fmt.get('bit_rate') or 0) / 1e6, 1)
    except ValueError:
        r['debit'] = 0
    au, la, st = [], [], []
    for x in flux:
        tags = {k.lower(): v for k, v in (x.get('tags') or {}).items()}
        if x.get('codec_type') == 'audio':
            titre = (tags.get('title') or '')
            au.append([x.get('codec_name'), x.get('profile') or '', x.get('channels') or 0, Q.norm_langue(tags.get('language')), titre[:40]])
            if not re.search(r'comment|audiodesc|description', titre, re.I):
                la.append(Q.norm_langue(tags.get('language')))
        elif x.get('codec_type') == 'subtitle':
            st.append(Q.norm_langue(tags.get('language')))
    r['audio'] = au
    r['langues'] = sorted(set(la))
    r['sous_titres'] = sorted(set(st))
    return r


def classe_son_reelle(audio):
    """(classe, fin) du meilleur flux audio réel, même échelle que reference.son()."""
    best = (0, 0)
    for codec, prof, can, lang, titre in audio:
        c, p = (codec or '').lower(), (prof or '').lower()
        if c == 'truehd':
            v = (4, 9) if 'atmos' in p else (3, 7)
        elif c == 'dts' and ('dts:x' in p or 'dts-x' in p):
            v = (4, 8)
        elif c == 'dts' and 'ma' in p:
            v = (3, 6)
        elif c in ('flac', 'pcm_s16le', 'pcm_s24le', 'pcm_bluray', 'alac'):
            v = (3, 5)
        elif c == 'eac3':
            v = (2, 4) if 'atmos' in p else (1, 3)
        elif c == 'dts':
            v = (1, 3)
        elif c == 'ac3':
            v = (1, 2)
        elif c:
            v = (1, 1)
        else:
            v = (0, 0)
        best = max(best, v)
    return best


def annonce_exploitable(nom):
    return bool(re.search(r'\b(2160p|1080p|720p|remux|web-?dl|webrip|bluray|hdtv)\b', nom, re.I))


def comparer(nom, type_titre, reel):
    """Liste des promesses non tenues (mensonges) et des surprises (mieux que promis)."""
    a = REF.analyser(nom, type_titre)
    n = nom.replace('_', '.')
    mens, bonus = [], []
    # image
    if REF.R_DV.search(n) or (REF.R_FEL.search(n) and REF.R_P7.search(n)):
        if reel['dv'] == 'aucun':
            mens.append('DV annoncé, absent')
        elif REF.R_FEL.search(n) and reel['dv'] != '7-FEL':
            mens.append(f"FEL annoncé, réel {reel['dv']}")
        elif REF.R_MEL.search(n) and reel['dv'] not in ('7-MEL', '7-FEL'):
            mens.append(f"MEL annoncé, réel {reel['dv']}")
        elif REF.R_P7.search(n) and not reel['dv'].startswith('7'):
            mens.append(f"P7 annoncé, réel {reel['dv']}")
        elif REF.R_P8.search(n) and reel['dv'] not in ('8',) and not reel['dv'].startswith('7'):
            mens.append(f"P8 annoncé, réel {reel['dv']}")
        elif REF.R_P5.search(n) and reel['dv'] != '5':
            (bonus if reel['dv'] in ('8', '7-FEL', '7-MEL', '7-?') else mens).append(f"P5 annoncé, réel {reel['dv']}")
        if REF.R_FEL.search(n) is None and reel['dv'] == '7-FEL':
            bonus.append('FEL non annoncé')
    elif reel.get('dv') not in ('aucun', None):
        bonus.append(f"DV non annoncé ({reel['dv']})")
    if REF.R_HDRP.search(n) and not reel.get('hdr10plus'):
        mens.append('HDR10+ annoncé, absent')
    if REF.R_HDR.search(n) and reel.get('hdr') == 'SDR' and reel.get('dv') in ('aucun', '5'):
        mens.append('HDR annoncé, image SDR')
    if a['res'] and reel.get('res') and reel['res'] < a['res']:
        mens.append(f"{a['res']}p annoncé, réel {reel['res']}p")
    # son
    s_ann, s_reel = a['son'], classe_son_reelle(reel.get('audio') or [])
    if s_ann[0] and s_reel[0] and s_reel < s_ann:
        if s_ann[0] == 4 and s_reel[0] < 4:
            mens.append('objets (Atmos / DTS:X) annoncés, absents')
        elif s_ann[0] >= 3 and s_reel[0] < 3:
            mens.append('son sans perte annoncé, réel avec perte')
        elif s_ann[0] == 2 and s_reel[0] < 2:
            mens.append('DD+ Atmos annoncé, sans Atmos')
        elif s_reel[1] < s_ann[1] and s_reel[0] == s_ann[0]:
            pass                                    # même classe, codec différent : pas un mensonge sur la qualité
    m7 = re.search(r'\b7[ ._]1\b', n)
    if m7 and reel.get('audio') and max(x[2] for x in reel['audio']) < 8:
        mens.append('7.1 annoncé, moins de 8 canaux')
    # langues
    langs = set(reel.get('langues') or []) - {'und'}
    if REF.R_MULTI.search(n) and len(langs) < 2 and 'und' not in (reel.get('langues') or []):
        mens.append(f"MULTi annoncé, pistes {'/'.join(sorted(langs)) or '?'}")
    if REF.R_VF.search(n) and not REF.R_VOSTFR.search(n) and langs and 'fre' not in langs:
        mens.append('VF annoncée, absente')
    if REF.R_VOSTFR.search(n) and 'fre' not in (reel.get('sous_titres') or []):
        mens.append('VOSTFR annoncée, sous-titres FR absents (peut-être externes)')
    return a, mens, bonus


def type_de(objet):
    g = {x.lower() for x in objet.get('genres', [])}
    o = Q.code_langue((objet.get('originalLanguage') or {}).get('name'))
    if 'animation' in g or 'anime' in g:
        return 'anime' if o == 'jpn' else ('fr' if o == 'fre' else 'dessin')
    return 'fr' if o == 'fre' else 'vo'


def base():
    os.makedirs(SORTIE, exist_ok=True)
    c = sqlite3.connect(DB, timeout=60)
    c.execute('''CREATE TABLE IF NOT EXISTS verite(cle TEXT PRIMARY KEY, service TEXT, objet_id INTEGER, titre TEXT, strate TEXT, nom TEXT,
                 groupe TEXT, provenance TEXT, annonce TEXT, reel TEXT, mensonges TEXT, bonus TEXT, date TEXT)''')
    return c


def candidats_echantillon(n, graine):
    rnd = random.Random(graine)
    R, S = Q.Arr('radarr'), Q.Arr('sonarr')
    films = [m for m in R('GET', '/movie') if m.get('hasFile') and m.get('movieFile')]
    def nom_film(m):
        # Seul le nom d'ORIGINE de la release (sceneName) est une promesse : le nom de fichier renommé par Radarr/Sonarr est fabriqué
        # à partir de mediaInfo (donc du fichier lui-même) et ne peut pas « mentir ».
        return m['movieFile'].get('sceneName') or ''
    def strate_film(m):
        f = m['movieFile']; mi = f.get('mediaInfo') or {}
        res = Q.classe_resolution(mi.get('resolution'), f['quality']['quality']['name'])
        if '/data/library/' in f.get('path', ''): return 'film-debrideur'
        if type_de(m) == 'anime': return 'anime'
        return 'film-4k' if res == 2160 else ('film-1080p' if res == 1080 else 'film-autre')
    strates = {}
    for m in films:
        if annonce_exploitable(nom_film(m)):
            strates.setdefault(strate_film(m), []).append(('radarr', m, None))
    series = S('GET', '/series')
    for s in series:
        try:
            efs = S('GET', f"/episodefile?seriesId={s['id']}")
        except Exception:
            continue
        efs = [e for e in efs if annonce_exploitable(e.get('sceneName') or '')]
        if not efs:
            continue
        e = rnd.choice(efs)
        st = 'anime' if (type_de(s) == 'anime' or s.get('seriesType') == 'anime') else ('serie-debrideur' if '/data/library/' in e.get('path', '') else 'serie')
        strates.setdefault(st, []).append(('sonarr', s, e))
    quotas = {'film-4k': 40, 'film-1080p': 15, 'film-debrideur': 13, 'serie': 20, 'serie-debrideur': 10, 'anime': 10, 'film-autre': 4}
    choix = []
    for st, q in quotas.items():
        l = strates.get(st, [])
        # 4K : tous (peu de noms d'origine) ; séries : un épisode par série
        if st == 'film-4k':
            prom = [x for x in l if re.search(r'\b(fel|mel|dv|dovi|atmos|dts[ ._-]?x|hdr10\+|hdr10plus)\b', nom_film(x[1]), re.I)]
            rnd.shuffle(prom); autres = [x for x in l if x not in prom]; rnd.shuffle(autres)
            l = prom[:q * 2 // 3] + autres
        else:
            l = l[:]; rnd.shuffle(l)
        choix += [(st, x) for x in l[:q]]
    return choix[:n] if n else choix


def traiter(db, st, item, nuit=False):
    service, obj, ef = item
    if service == 'radarr':
        f = obj['movieFile']; nom = f.get('sceneName') or ''; chemin = f['path']
        cle = f"radarr:{f['id']}:{f['size']}"; oid = obj['id']
    else:
        f = ef; nom = f.get('sceneName') or ''; chemin = f['path']
        cle = f"sonarr:{f['id']}:{f['size']}"; oid = obj['id']
    if nuit and db.execute('SELECT 1 FROM verite WHERE cle=?', (cle,)).fetchone():
        return None
    reel = lire_fichier(chemin)
    if reel.get('erreur'):
        a, mens, bonus = REF.analyser(nom, type_de(obj)), [], []
    else:
        a, mens, bonus = comparer(nom, type_de(obj), reel)
        # dv-cm-20261224 (A-7) : « faux remux » et image douteuse, SIGNALÉS à part (pas comptés comme mensonges : l'épreuve est inchangée)
        dvm = {'profil': None if reel.get('dv') not in ('aucun', None) else 'aucun'}
        reel['signalements'] = DVCM.signalements(dict(reel.get('image') or {}, audio=[]), dvm, nom or f.get('relativePath') or '') if reel.get('image') else []
    prov = 'débrideur' if '/data/library/' in chemin else 'Trident'
    g = REF.groupe(nom) or '?'
    db.execute('INSERT OR REPLACE INTO verite VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
               (cle, service, oid, obj.get('title'), st, nom, g, prov, a['libelle'], json.dumps(reel, ensure_ascii=False),
                json.dumps(mens, ensure_ascii=False), json.dumps(bonus, ensure_ascii=False), Q.horodatage()))
    db.commit()
    return {'cle': cle, 'titre': obj.get('title'), 'strate': st, 'nom': nom, 'groupe': g, 'reel': reel, 'mensonges': mens, 'bonus': bonus}


def rapport(db):
    lignes = db.execute('SELECT * FROM verite ORDER BY strate, titre').fetchall()
    cols = [d[0] for d in db.execute('SELECT * FROM verite LIMIT 0').description]
    L = [dict(zip(cols, x)) for x in lignes]
    lus = [x for x in L if not json.loads(x['reel']).get('erreur')]
    menteurs = [x for x in lus if json.loads(x['mensonges'])]
    out = [f"# Vérité du fichier : {len(menteurs)} noms mensongers sur {len(lus)} fichiers lus ({100 * len(menteurs) / max(1, len(lus)):.0f} %)", '',
           f"Généré le {Q.horodatage()} par `scripts/qualite/preuve/verite-fichier.py` ({len(L) - len(lus)} fichier(s) illisible(s)).", '']
    par_g = {}
    for x in lus:
        g = x['groupe'] or '?'
        par_g.setdefault(g, [0, 0]); par_g[g][0] += 1; par_g[g][1] += bool(json.loads(x['mensonges']))
    par_s = {}
    for x in lus:
        par_s.setdefault(x['strate'], [0, 0]); par_s[x['strate']][0] += 1; par_s[x['strate']][1] += bool(json.loads(x['mensonges']))
    types = {}
    for x in menteurs:
        for m in json.loads(x['mensonges']):
            k = re.sub(r', réel .*| \(.*|, pistes .*', '', m)
            types[k] = types.get(k, 0) + 1
    out += ['## Par strate', '', '| strate | lus | mensongers |', '|---|---|---|'] + \
           [f'| {k} | {v[0]} | {v[1]} |' for k, v in sorted(par_s.items())] + ['']
    out += ['## Par nature de promesse non tenue', '', '| promesse | fichiers |', '|---|---|'] + \
           [f'| {k} | {v} |' for k, v in sorted(types.items(), key=lambda t: -t[1])] + ['']
    out += ['## Par groupe de release (groupes vus au moins 2 fois, puis les autres)', '', '| groupe | lus | mensongers |', '|---|---|---|'] + \
           [f'| {k} | {v[0]} | {v[1]} |' for k, v in sorted(par_g.items(), key=lambda t: (-t[1][0], t[0])) if v[0] >= 2] + \
           [f"| autres ({sum(1 for v in par_g.values() if v[0] < 2)} groupes) | {sum(v[0] for v in par_g.values() if v[0] < 2)} | {sum(v[1] for v in par_g.values() if v[0] < 2)} |", '']
    sig = [(x['titre'], x['nom'], y) for x in lus for y in (json.loads(x['reel']).get('signalements') or []) if y.get('gravite') != 'info']
    out += ['## Signalements (dv-cm-20261224, affichage seulement : faux remux, image douteuse ; non comptés comme mensonges)', '',
            f'{len(sig)} signalement(s).', ''] + [f"- {t} : {y['texte']} (`{n[:70]}`)" for t, n, y in sig] + ['']
    out += ['## Détail', '', '| strate | titre | nom (annonce) | réel | promesses non tenues | mieux que promis |', '|---|---|---|---|---|---|']
    for x in L:
        r = json.loads(x['reel'])
        if r.get('erreur'):
            reel = 'illisible : ' + r['erreur'][:60]
        else:
            sc = classe_son_reelle(r.get('audio') or [])
            best_a = max(r.get('audio') or [['', '', 0, '', '']], key=lambda a: (classe_son_reelle([a]), a[2]))
            reel = (f"{r['res']}p {('DV ' + r['dv']) if r['dv'] != 'aucun' else r['hdr']}{' HDR10+' if r.get('hdr10plus') else ''} "
                    f"{r.get('debit', 0)} Mb/s ; {best_a[0]} {best_a[1]} {best_a[2]}ch ; {'/'.join(r.get('langues') or [])}")
        out.append(f"| {x['strate']} | {x['titre']} | `{x['nom'][:90]}` | {reel} | {'; '.join(json.loads(x['mensonges']))} | {'; '.join(json.loads(x['bonus']))} |")
    with open(SORTIE + '/verite-dernier.md', 'w') as f:
        f.write('\n'.join(out) + '\n')
    return len(lus), len(menteurs)


def principal():
    a = sys.argv
    if not any(x in a for x in ('--simuler', '--nuit', '--fichier')):
        print(__doc__); sys.exit(2)
    db = base()
    if '--fichier' in a:
        service, ident = a[a.index('--fichier') + 1].split(':')
        api = Q.Arr(service)
        if service == 'radarr':
            m = api('GET', f'/movie/{int(ident)}'); res = traiter(db, 'controle', ('radarr', m, None))
        else:
            ef = api('GET', f'/episodefile/{int(ident)}'); s = api('GET', f"/series/{ef['seriesId']}"); res = traiter(db, 'controle', ('sonarr', s, ef))
        print(json.dumps(res, ensure_ascii=False, indent=1)); rapport(db); return
    n = int(a[a.index('--n') + 1]) if '--n' in a else (4 if '--nuit' in a else 65)
    graine = int(a[a.index('--graine') + 1]) if '--graine' in a else (int(datetime.date.today().strftime('%Y%m%d')) if '--nuit' in a else 20261223)
    choix = candidats_echantillon(0 if '--nuit' in a else n, graine)
    if '--nuit' in a:
        random.Random(graine).shuffle(choix)
    faits = 0
    for st, item in choix:
        if faits >= n:
            break
        try:
            r = traiter(db, st, item, nuit='--nuit' in a)
        except Exception as e:
            print('erreur', type(e).__name__, str(e)[:120]); continue
        if r is None:
            continue
        faits += 1
        print(f"{faits:3d} [{st}] {r['titre'][:40]} | {r['nom'][:70]} | {'; '.join(r['mensonges']) or 'tenu'}", flush=True)
    lus, menteurs = rapport(db)
    print(f'{menteurs} noms mensongers sur {lus} fichiers lus')


if __name__ == '__main__':
    principal()
