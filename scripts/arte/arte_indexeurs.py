#!/usr/bin/env python3
"""arte_indexeurs.py (chantier arte-mixte-20261224) : source « mixte » des documentaires ARTE.

Pour un documentaire demandé, on regarde AUSSI ce que les indexeurs branchés dans Prowlarr proposent, par la voie économe de la pile :
  - indexeurs lus dans Prowlarr (activés, torrent, privés), jamais nommés en dur ;
  - UNE recherche texte par titre et par indexeur (catégories films et séries), jamais de recherche de saison ; budget commun lu AVANT
    chaque requête (qualite_lib.budget_requetes : fond 150/h, 100/h de 17 h à 23 h) et 25 s au moins entre deux recherches de la pile
    (même horodatage que ameliorer.py) ;
  - identification SÛRE : titre (nom de la release = titre ARTE, ou série + numéro d'épisode), année à ±1 si le nom en porte une,
    durée mesurée à ±3 % de celle annoncée par ARTE ; en cas de doute, la version du site est gardée ;
  - jamais de version allégée (HDLight, 4KLight, mHD…), rien sous 1080p ;
  - lecture des pistes RÉELLES avant la prise (ffprobe sur le lien débridé, conteneur jetable), seulement pour une version déjà en cache
    chez le débrideur (aucun téléchargement côté débrideur) ;
  - la version de l'indexeur n'est préférée que si elle est réellement meilleure (définition, HDR, débit vidéo x1,5, son 5.1 ou sans perte
    contre l'AAC stéréo 128 kb/s du site) ET en français (VF pour un programme qui a une VF ; VF ou VOSTFR sinon).
Comparaison : fonction comparer() ; prise : arte-telecharger.py (copie du fichier débridé, débit limité, reprise ; plafond commun de nuit
config/plafond-nuit.json ; garde d'espace du WD config/seuils-espace.json).
"""
import json, os, re, subprocess, sys, time, unicodedata, urllib.parse, urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import arte_lib as A          # noqa: E402

QUALITE = os.environ.get('ARTE_QUALITE_LIB', A.PILE + '/scripts/qualite')
PROWLARR = os.environ.get('ARTE_PROWLARR', 'http://127.0.0.1:9696/api/v1')
AD = 'https://api.alldebrid.com'
DERNIERE_RECHERCHE = os.environ.get('ARTE_DERNIERE_RECHERCHE', A.PILE + '/config/qualite/ameliorer.derniere-recherche')
PAUSE_RECHERCHE = 25
CATEGORIES = (2000, 5000)                 # films, séries (Newznab) : les documentaires y sont rangés
SONDES_MAX = 2                            # versions lues chez le débrideur par titre
RX_LEGER = re.compile(r'(HD|4K)[ ._-]?LIGHT|\bmHD\b|\bLIGHT\b|\bLD\b|\bCAM\b|\bTS\b|\bTELESYNC\b', re.I)
RX_FR = re.compile(r'\b(MULTI|MULTi|TRUEFRENCH|FRENCH|VFF|VFQ|VF2|VFI|VOF|VF|VOSTFR|SUBFRENCH|FR)\b', re.I)
# efficacité de compression rapportée au HEVC (le site sert du HEVC) : un débit H.264 compte pour 60 % (simulation du 24/12 : un HDTV H.264
# de 5 Mb/s n'est pas « nettement meilleur » qu'un HEVC de 2,8 Mb/s)
EFFICACITE = {'hevc': 1.0, 'h265': 1.0, 'av1': 1.2, 'vp9': 0.9, 'h264': 0.6, 'avc': 0.6, 'mpeg2video': 0.35, 'vc1': 0.55}
RX_VOSTFR = re.compile(r'\b(VOSTFR|SUBFRENCH)\b', re.I)
RX_COUPE = re.compile(r'\b((19|20)\d{2}|S\d{1,2}E\d{1,3}|S\d{1,2}|E\d{1,3}|2160p|1080p|1080i|720p|576p|480p|4K|UHD|MULTI|TRUEFRENCH|FRENCH|VFF|VFQ|'
                      r'VOSTFR|WEB|WEBRIP|WEB-DL|WEBDL|HDTV|BLURAY|BDRIP|REMUX|DOC|DOCU)\b', re.I)
MOTS_VIDES = {'le', 'la', 'les', 'l', 'de', 'des', 'du', 'd', 'et', 'un', 'une', 'the', 'a', 'of', 'and'}


class BudgetAtteint(Exception):
    pass


def _q():
    sys.path.insert(0, QUALITE)
    import qualite_lib as Q
    return Q


# ------------------------------------------------------------------------------------------------ accès (remplaçables dans les tests)
def prowlarr(chemin, delai=90):
    req = urllib.request.Request(PROWLARR + '/' + chemin, headers={'X-Api-Key': _q().env('PROWLARR_API_KEY')})
    with urllib.request.urlopen(req, timeout=delai) as r:
        return json.load(r)


def ad(chemin, donnees=None):
    """API AllDebrid (clé lue dans les secrets de la pile, jamais affichée)."""
    corps = urllib.parse.urlencode(list((donnees or {}).items()) + [('agent', 'media-stack-arte')], doseq=True).encode()
    req = urllib.request.Request(AD + chemin, method='POST', data=corps, headers={'Authorization': 'Bearer ' + _q().env('ALLDEBRID_API_KEY')})
    with urllib.request.urlopen(req, timeout=40) as r:
        d = json.load(r)
    if d.get('status') != 'success':
        raise RuntimeError('AllDebrid : %s' % ((d.get('error') or {}).get('code') or 'réponse inattendue'))
    return d.get('data') or {}


def budget(cout=1):
    return _q().budget_requetes(cout, fond=True)


def pause_recherche():
    try:
        ecart = time.time() - os.path.getmtime(DERNIERE_RECHERCHE)
    except OSError:
        ecart = 1e9
    if ecart < PAUSE_RECHERCHE:
        time.sleep(PAUSE_RECHERCHE - ecart)
    try:
        open(DERNIERE_RECHERCHE, 'a').close()
        os.utime(DERNIERE_RECHERCHE)
    except OSError:
        pass


def indexeurs(appel=None):
    appel = appel or prowlarr
    return [{'id': i['id'], 'nom': i.get('name')} for i in appel('indexer')
            if i.get('enable') and i.get('protocol') == 'torrent' and i.get('privacy') == 'private']


# ------------------------------------------------------------------------------------------------ noms
def norm(s):
    s = unicodedata.normalize('NFKD', (s or '').replace('’', "'")).encode('ascii', 'ignore').decode().lower()
    return ' '.join(w for w in re.split(r'[^a-z0-9]+', s) if w)


def mots(s):
    return [w for w in norm(s).split() if w not in MOTS_VIDES]


def titre_recherche(e):
    """Texte de la recherche : la série pour un épisode, sinon le titre sans « (1/7) » ; la partie avant « - » si le titre est long."""
    t = (e.get('serie') or {}).get('titre') if e.get('type') == 'episode' and e.get('serie') else e.get('titre')
    t = re.sub(r'\s*\(\d+\s*/\s*\d+\)\s*$', '', t or '')
    t = re.sub(r'\s*\(\d{4}\s*-\s*\d{4}\)\s*$', '', t)
    return norm(t)


def titre_release(nom):
    """Partie « titre » d'un nom de release (avant l'année, la saison, la définition, la langue…)."""
    n = re.sub(r'[._]+', ' ', nom)
    m = RX_COUPE.search(n)
    return norm(n[:m.start()] if m else n)


def resolution(nom):
    n = nom.lower()
    return 2160 if re.search(r'2160p|\b4k\b|uhd', n) else 1080 if '1080' in n else 720 if '720p' in n else 576 if re.search(r'576p|dvdrip|pal', n) else 480 if '480p' in n else 0


def souple(s):
    """Clé de comparaison des titres : mots vides et lettres isolées retirés, « s » final ignoré (Jodorowsky's = Jodorowskys)."""
    return ' '.join(re.sub(r's$', '', w) for w in mots(s) if len(w) > 1)


def identifier(e, nom):
    """(sûr, raison) : la release est-elle CE documentaire ? Durée vérifiée plus tard (sonde)."""
    attendu = titre_recherche(e)
    if not attendu:
        return False, 'titre ARTE vide'
    tr = titre_release(nom)
    if souple(tr) != souple(attendu):
        return False, 'titre différent (« %s »)' % tr
    ans = [int(x) for x in re.findall(r'(?<!\d)((?:19|20)\d{2})(?!\d)', re.sub(r'[._]', ' ', nom))]
    if ans and e.get('annee') and all(abs(a - int(e['annee'])) > 1 for a in ans):
        return False, 'année différente (%s pour %s)' % (ans[0], e['annee'])
    if e.get('type') == 'episode':
        ep = e.get('episode') or {}
        n, s = int(ep.get('numero') or 0), int(ep.get('saison') or 1)
        m = re.search(r'\bS(\d{1,2})E(\d{1,3})\b', nom, re.I) or re.search(r'\b()E(?:P|pisode)?[ ._-]?(\d{1,3})\b', nom, re.I)
        if not m or int(m.group(2)) != n or (m.group(1) and int(m.group(1)) != s):
            return False, 'numéro d\'épisode absent ou différent'
    elif re.search(r'\bS\d{1,2}(E\d{1,3})?\b', nom, re.I):
        return False, 'release de série pour un unitaire'
    return True, 'titre%s concordant' % (' et année' if ans else '')


def indices(nom, taille, duree_s):
    """Indices tirés du nom (avant toute lecture) : définition, HDR, son annoncé, débit global."""
    n = nom.upper()
    son = 4 if re.search(r'TRUEHD|DTS[ ._-]?HD|FLAC|LPCM|\bPCM\b', n) else 3 if re.search(r'DDP?5[ ._]?1|EAC3|E-AC-3|AC3|DTS|5[ ._]1|7[ ._]1|ATMOS', n) else 1
    return {'res': resolution(nom), 'hdr': bool(re.search(r'\bHDR|\bDV\b|DOVI|DOLBY[ ._]?VISION', n)), 'son': son,
            'debit_mbits': round(taille * 8 / duree_s / 1e6, 2) if taille and duree_s else None,
            'leger': bool(RX_LEGER.search(nom)), 'fr': bool(RX_FR.search(nom)), 'vostfr': bool(RX_VOSTFR.search(nom))}


# ------------------------------------------------------------------------------------------------ recherche
def chercher(e, journal=print, appel=None, budget_fn=None, pause=None, liste_indexeurs=None):
    """Une recherche texte par indexeur, budget lu avant chaque requête. -> (candidats [dict], requêtes)."""
    appel = appel or prowlarr
    budget_fn = budget_fn or budget
    pause = pause or pause_recherche
    q = titre_recherche(e)
    ixs = liste_indexeurs if liste_indexeurs is not None else indexeurs(appel)
    res, n = [], 0
    for ix in ixs:
        ok, d = budget_fn(1)
        if not ok:
            raise BudgetAtteint(d)
        pause()
        cats = ''.join('&categories=%d' % c for c in CATEGORIES)
        try:
            lot = appel('search?query=%s&type=search&limit=100&offset=0&indexerIds=%d%s' % (urllib.parse.quote(q), ix['id'], cats)) or []
        except Exception as ex:
            journal('indexeur n°%s : échec %s' % (ix['id'], type(ex).__name__))
            n += 1
            continue
        n += 1
        for x in lot:
            h = (x.get('infoHash') or '').lower()
            if not h:
                m = re.search(r'btih:([0-9a-fA-F]{40})', x.get('magnetUrl') or x.get('downloadUrl') or '')
                h = m.group(1).lower() if m else ''
            if not h or x.get('protocol', 'torrent') != 'torrent':
                continue
            res.append({'titre': x.get('title') or '', 'hash': h, 'taille': x.get('size') or 0, 'sources': x.get('seeders') or 0,
                        'indexeur': x.get('indexer') or ix.get('nom'), 'indexeur_id': ix['id']})
    vus, uniques = set(), []
    for c in res:
        if c['hash'] not in vus:
            vus.add(c['hash'])
            uniques.append(c)
    journal('« %s » : %d résultat(s) chez %d indexeur(s), %d requête(s)' % (q, len(uniques), len(ixs), n))
    return uniques, n


def preselection(e, cands, ref):
    """Candidats sûrs par le nom ET qui POURRAIENT être meilleurs que la version du site ; classés. ref = qualité du site."""
    duree = e.get('duree_s') or ref.get('duree_s') or 0
    out, ecartes = [], []
    for c in cands:
        sur, raison = identifier(e, c['titre'])
        ind = indices(c['titre'], c['taille'], duree)
        c = dict(c, identification=raison, indices=ind)
        if not sur:
            ecartes.append(dict(c, ecarte=raison))
            continue
        if ind['leger']:
            ecartes.append(dict(c, ecarte='version allégée'))
            continue
        if not ind['fr']:
            ecartes.append(dict(c, ecarte='pas de français annoncé'))
            continue
        if ind['res'] and ind['res'] < (ref.get('hauteur') or 1080):
            ecartes.append(dict(c, ecarte='définition inférieure (%dp)' % ind['res']))
            continue
        peut = (ind['res'] or 0) > (ref.get('hauteur') or 1080) or ind['hdr'] or ind['son'] >= 3 or \
            (ind['debit_mbits'] or 0) >= 1.5 * (ref.get('debit_mbits') or 2.6)
        if not peut:
            ecartes.append(dict(c, ecarte='rien qui annonce mieux que le site'))
            continue
        out.append(c)
    out.sort(key=lambda c: (c['indices']['res'], c['indices']['hdr'], c['indices']['son'], c['indices']['debit_mbits'] or 0, c['sources']), reverse=True)
    return out, ecartes


# ------------------------------------------------------------------------------------------------ débrideur et sonde
def debrider(h, appel=None):
    """Magnet par son hash seul. -> {pret, id, notre, url, fichier, taille} ; une version non en cache est retirée aussitôt (jamais
    téléchargée côté débrideur). Un magnet déjà présent au compte (ceux de la pile) est lu, jamais supprimé."""
    appel = appel or ad
    deja = {(m.get('hash') or '').lower(): m for m in (appel('/v4.1/magnet/status').get('magnets') or [])}
    if h in deja:
        mid, notre, pret = deja[h]['id'], False, deja[h].get('statusCode') == 4
    else:
        r = (appel('/v4/magnet/upload', {'magnets[]': [h]}).get('magnets') or [{}])[0]
        if r.get('error') or not r.get('id'):
            return {'pret': False}
        mid, notre, pret = r['id'], True, bool(r.get('ready'))
        if not pret:
            retirer(mid, appel)
            return {'pret': False}
    if not pret:
        return {'pret': False}
    ms = appel('/v4/magnet/files', {'id[]': [mid]}).get('magnets') or [{}]

    def plat(noeuds, ch=''):
        for x in noeuds or []:
            if 'e' in x:
                yield from plat(x['e'], ch + x.get('n', '') + '/')
            else:
                yield {'nom': x.get('n', ''), 'chemin': ch + x.get('n', ''), 'taille': x.get('s') or 0, 'lien': x.get('l')}
    vids = [f for f in plat(ms[0].get('files')) if re.search(r'\.(mkv|mp4|m2ts|ts|avi)$', f['nom'], re.I) and f['lien']
            and not re.search(r'\b(sample|trailer|extras?|bonus)\b', f['chemin'], re.I)]
    if not vids:
        if notre:
            retirer(mid, appel)
        return {'pret': False, 'raison': 'aucune vidéo dans la version'}
    f = max(vids, key=lambda f: f['taille'])
    u = appel('/v4/link/unlock', {'link': f['lien']})
    return {'pret': True, 'id': mid, 'notre': notre, 'url': u.get('link'), 'fichier': u.get('filename') or f['nom'],
            'taille': u.get('filesize') or f['taille'], 'lien': f['lien'], 'nb_videos': len(vids)}


def retirer(mid, appel=None):
    try:
        (appel or ad)('/v4/magnet/delete', {'id': mid})
    except Exception:
        pass


FFPROBE = ('read -r U; timeout 120 ffprobe -v error -show_entries stream=index,codec_type,codec_name,profile,width,height,channels,bit_rate,'
           'color_transfer:stream_tags=language,title,BPS:format=duration,size,bit_rate -of json "$U"')


def sonder(url, image=None):
    """ffprobe du lien débridé dans un conteneur jetable (réseau Internet seulement, lecture seule). -> dict JSON ffprobe."""
    cmd = ['docker', 'run', '--rm', '-i', '--network', 'bridge', '--dns', '1.1.1.1', '--user', '%d:%d' % (A.UID, A.GID), '--read-only',
           '--tmpfs', '/tmp:size=16m', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges:true', '--cpus', '1', '--memory', '256m',
           '--log-driver', 'none', '--entrypoint', 'sh', image or os.environ.get('ARTE_IMAGE', 'media-arte:actuel'), '-c', FFPROBE]
    r = subprocess.run(cmd, input=url + '\n', capture_output=True, text=True, timeout=180)
    return json.loads(r.stdout or '{}')


RANG_AUDIO = {'truehd': 4, 'mlp': 4, 'flac': 4, 'pcm_s16le': 4, 'pcm_s24le': 4, 'pcm_bluray': 4, 'alac': 4}


def rang_audio(codec, profil, canaux):
    c = (codec or '').lower()
    if c in RANG_AUDIO or (c == 'dts' and re.search(r'MA|HD', profil or '')):
        return 4
    if (canaux or 0) >= 6:
        return 3
    if c in ('eac3', 'ac3', 'dts') or (canaux or 0) > 2:
        return 2
    return 1


def mesurer(ffj):
    flux = ffj.get('streams') or []
    fmt = ffj.get('format') or {}
    v = next((x for x in flux if x.get('codec_type') == 'video' and (x.get('height') or 0) > 0), {})
    duree = float(fmt.get('duration') or 0)
    audios, subs = [], []
    for x in flux:
        tags = {k.lower(): v_ for k, v_ in (x.get('tags') or {}).items()}
        lg = (tags.get('language') or 'und').lower()
        lg = {'fra': 'fr', 'fre': 'fr', 'fr': 'fr', 'eng': 'en', 'en': 'en', 'ger': 'de', 'deu': 'de'}.get(lg, lg)
        titre = (tags.get('title') or '')
        if x.get('codec_type') == 'audio':
            br = x.get('bit_rate') or tags.get('bps')
            audios.append({'langue': lg, 'codec': x.get('codec_name'), 'profil': x.get('profile'), 'canaux': x.get('channels'),
                           'kbits': round(int(br) / 1000) if str(br or '').isdigit() else None, 'titre': titre,
                           'rang': rang_audio(x.get('codec_name'), x.get('profile'), x.get('channels')),
                           'ad': bool(re.search(r'audiodesc|description|\bAD\b', titre, re.I))})
        elif x.get('codec_type') == 'subtitle':
            subs.append({'langue': lg, 'codec': x.get('codec_name'), 'titre': titre})
    total = float(fmt.get('bit_rate') or 0) / 1e6 if str(fmt.get('bit_rate') or '').isdigit() else 0
    vbr = v.get('bit_rate') or (v.get('tags') or {}).get('BPS')
    video_mbits = int(vbr) / 1e6 if str(vbr or '').isdigit() else max(0.0, total - sum((a['kbits'] or 0) for a in audios) / 1000)
    return {'hauteur': v.get('height') or 0, 'largeur': v.get('width') or 0, 'codec': v.get('codec_name'),
            'hdr': (v.get('color_transfer') or '') in ('smpte2084', 'arib-std-b67'), 'duree_s': round(duree, 1),
            'video_mbits': round(video_mbits, 2), 'audio': audios, 'sous_titres': subs}


def qualite_site(choix):
    """Qualité de la version du site (choix de arte-telecharger.choisir_formats)."""
    v = choix['video']
    return {'hauteur': v.get('hauteur') or 1080, 'video_mbits': round((v.get('debit_k') or 2400) / 1000, 2), 'hdr': False,
            'son': 'AAC stéréo 128 kb/s', 'rang_son': 1, 'duree_s': choix.get('duree_s'), 'decision': choix.get('decision'),
            'debit_mbits': round(((v.get('debit_k') or 2400) + 128) / 1000, 2), 'codec': v.get('codec')}


def comparer(e, ref, m, vf_existe, ignorer_duree=False):
    """(meilleure: bool, phrase) : version mesurée m de l'indexeur contre la version du site ref. ignorer_duree : pour signaler un AUTRE
    montage meilleur (jamais pris d'office)."""
    attendu = e.get('duree_s') or ref.get('duree_s') or 0
    if not ignorer_duree and (not m.get('duree_s') or not attendu or abs(m['duree_s'] - attendu) > 0.03 * attendu):
        return False, 'durée %s s pour %s s annoncées par ARTE (±3 %%) : identification douteuse, version du site gardée' % (m.get('duree_s'), attendu)
    fr = [a for a in m['audio'] if a['langue'] == 'fr' and not a['ad']]
    st_fr = [s for s in m['sous_titres'] if s['langue'] == 'fr']
    if vf_existe and not fr:
        return False, 'pas de piste française lue (le programme existe en VF) : version du site gardée'
    if not fr and not st_fr:
        return False, 'ni VF ni sous-titres français lus : version du site gardée'
    if m['hauteur'] < ref['hauteur']:
        return False, 'définition inférieure (%dp) : version du site gardée' % m['hauteur']
    son = max((a['rang'] for a in fr), default=max((a['rang'] for a in m['audio']), default=0))
    gains = []
    if m['hauteur'] > ref['hauteur']:
        gains.append('%dp au lieu de %dp' % (m['hauteur'], ref['hauteur']))
    if m['hdr']:
        gains.append('HDR')
    eq = m['video_mbits'] * EFFICACITE.get((m.get('codec') or '').lower(), 0.6)
    eq_ref = ref['video_mbits'] * EFFICACITE.get('hevc' if (ref.get('codec') or 'hev').startswith('hev') else 'h264', 1.0)
    if eq >= 1.5 * eq_ref:
        gains.append('image %.1f Mb/s %s au lieu de %.1f' % (m['video_mbits'], (m.get('codec') or '').upper(), ref['video_mbits']))
    if son > ref['rang_son']:
        a = max(fr or m['audio'], key=lambda a: a['rang'])
        gains.append('son %s %s canaux au lieu d\'AAC stéréo' % ((a['codec'] or '').upper(), a['canaux']))
    if son < ref['rang_son']:
        return False, 'son moins bon que le site : version du site gardée'
    if not gains:
        return False, 'pas mieux que le site (même définition, débit et son comparables) : version du site gardée'
    langue = 'VF' if fr else 'VOSTFR'
    if ignorer_duree:
        return True, 'autre montage meilleur (%d min contre %d sur ARTE) : %s, en %s' % (
            round((m.get('duree_s') or 0) / 60), round(attendu / 60), ', '.join(gains), langue)
    return True, 'version d\'un indexeur choisie : %s, en %s, durée conforme' % (', '.join(gains), langue)


def phrase_qualite(m):
    fr = [a for a in m.get('audio') or [] if a['langue'] == 'fr'] or m.get('audio') or []
    a = max(fr, key=lambda a: a['rang']) if fr else {}
    return '%dp%s %s %.1f Mb/s, son %s %s canaux%s' % (m.get('hauteur') or 0, ' HDR' if m.get('hdr') else '', (m.get('codec') or '').upper(),
                                                        m.get('video_mbits') or 0, (a.get('codec') or '?').upper(), a.get('canaux') or '?',
                                                        ' (VF)' if a.get('langue') == 'fr' else '')


def examiner(e, ref, vf_existe, journal=print, appel_prowlarr=None, appel_ad=None, sonde=None, budget_fn=None, pause=None,
             liste_indexeurs=None):
    """Recherche + présélection + lecture des pistes des 2 meilleurs candidats en cache. -> rapport (dict) avec 'retenu' ou None."""
    sonde = sonde or sonder
    rapport = {'recherche': titre_recherche(e), 'requetes': 0, 'resultats': 0, 'preselection': [], 'sondes': [], 'retenu': None,
               'raison': None}
    try:
        cands, n = chercher(e, journal, appel_prowlarr, budget_fn, pause, liste_indexeurs)
    except BudgetAtteint as b:
        rapport['raison'] = 'budget des indexeurs atteint (%s) : version du site' % b
        return rapport
    rapport['requetes'], rapport['resultats'] = n, len(cands)
    pre, ecartes = preselection(e, cands, ref)
    rapport['ecartes'] = [{'titre': c['titre'], 'raison': c['ecarte']} for c in ecartes[:15]]
    rapport['preselection'] = [{'titre': c['titre'], 'taille': c['taille'], 'indices': c['indices']} for c in pre[:8]]
    for c in pre:
        if len(rapport['sondes']) >= SONDES_MAX:
            break
        try:
            d = debrider(c['hash'], appel_ad)
        except Exception as ex:
            rapport['sondes'].append({'titre': c['titre'], 'resultat': 'débrideur : %s' % type(ex).__name__})
            continue
        if not d.get('pret'):
            rapport['sondes'].append({'titre': c['titre'], 'resultat': 'pas en cache chez le débrideur'})
            continue
        try:
            m = mesurer(sonde(d['url']))
        except Exception as ex:
            m = {'duree_s': 0, 'audio': [], 'sous_titres': [], 'hauteur': 0, 'erreur': type(ex).__name__}
        meilleure, raison = comparer(e, ref, m, vf_existe)
        s = {'titre': c['titre'], 'mesure': m, 'meilleure': meilleure, 'raison': raison, 'taille': d.get('taille'),
             'qualite': phrase_qualite(m) if m.get('hauteur') else None}
        rapport['sondes'].append(s)
        if not meilleure and raison.startswith('durée') and m.get('duree_s') and comparer(e, ref, m, vf_existe, True)[0]:
            rapport.setdefault('autres_montages', []).append({'titre': c['titre'], 'qualite': s['qualite'], 'duree_s': m['duree_s'],
                                                              'duree_arte_s': e.get('duree_s'), 'hash': c['hash'], 'taille': d.get('taille'),
                                                              'gain': comparer(e, ref, m, vf_existe, True)[1]})
        if meilleure:
            rapport['retenu'] = dict(s, hash=c['hash'], indexeur=c['indexeur'], magnet=d['id'], notre=d['notre'], fichier=d.get('fichier'))
            rapport['raison'] = raison
            break
        if d.get('notre'):
            retirer(d['id'], appel_ad)
    if not rapport['retenu'] and not rapport['raison']:
        rapport['raison'] = (rapport['sondes'][-1]['raison'] if rapport['sondes'] and rapport['sondes'][-1].get('raison') else
                             'aucune version d\'indexeur sûre et meilleure : version du site') if pre else \
            ('aucune version d\'indexeur sûre et potentiellement meilleure (%d résultat(s)) : version du site' % len(cands))
    return rapport


def rechercher_titre(texte, annee=None, journal=print, appel=None, budget_fn=None, pause=None, liste_indexeurs=None):
    """Rayon « Introuvables sur ARTE » : recherche par titre libre (une par indexeur). Résultats identifiés par le titre (et l'année si
    donnée), en français, non allégés, 1080p au moins, classés ; rien n'est lu ni pris ici."""
    e = {'titre': texte, 'type': 'unitaire', 'annee': annee}
    cands, n = chercher(e, journal, appel, budget_fn, pause, liste_indexeurs)
    out = []
    for c in cands:
        sur, raison = identifier(e, c['titre'])
        ind = indices(c['titre'], c['taille'], 0)
        if not sur or ind['leger'] or not ind['fr'] or (ind['res'] and ind['res'] < 1080):
            continue
        out.append({'hash': c['hash'], 'titre': c['titre'], 'taille': c['taille'], 'sources': c['sources'], 'res': ind['res'], 'hdr': ind['hdr'],
                    'son': ind['son'], 'vostfr': ind['vostfr']})
    out.sort(key=lambda c: (c['res'], c['hdr'], c['son'], c['taille']), reverse=True)
    return out[:10], n
