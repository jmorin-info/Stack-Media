#!/usr/bin/env python3
"""ranger-absolu (naruto-absolu-20261225) : range dans Sonarr un pack d'animé dont les fichiers sont nommés par NUMÉRO ABSOLU
(« 362-Titre.mkv », packs BMA de Naruto Shippuden découpés en saisons françaises). Sonarr refuse ces fichiers à l'import
automatique (« Single episode file contains all episodes in seasons ») : chaque fichier est rattaché ici à l'épisode Sonarr de même
numéro absolu, puis importé à la main (ManualImport, un épisode par fichier).

Rien n'est téléchargé : le pack est déjà dans le cache du débrideur ; comme pour un import normal, Sonarr range un LIEN vers le fichier
du débrideur. L'ancien fichier part dans la corbeille Sonarr (qualite_lib.corbeille_jours() : 14 jours) au moment de l'import, pas avant.

Un fichier n'est rangé que s'il respecte la règle des animés (piste japonaise + sous-titres français complets), que l'image n'est pas
plus petite que l'actuelle, que la durée correspond et qu'aucune piste japonaise ou française (son ou sous-titres) ne serait perdue.

Usage :
  ranger-absolu.py --simuler  --serie 91 (--pack NOM ... | --prefixe DEBUT_DU_NOM) [--json FICHIER]
  ranger-absolu.py --appliquer --serie 91 --pack NOM          (exige une simulation de moins de 24 h du même pack, identique)
  --absolus 84,85,89-96 (simuler et appliquer) : seuls ces numéros absolus du pack sont lus et rangés ; le reste du pack est ignoré
  ranger-absolu.py --retour   --serie 91 --pack NOM           (remet les anciens fichiers depuis la corbeille, retire les liens rangés)
"""
import json, os, re, subprocess, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DEBRID_HOTE = '/srv/media/debrid/alldebrid/__all__'
DEBRID_CONT = '/mnt/debrid/alldebrid/__all__'
LIENS_HOTE = '/srv/media/library/.decypharr-symlinks/sonarr/ranger-absolu'
LIENS_CONT = '/data/library/.decypharr-symlinks/sonarr/ranger-absolu'
CORBEILLE_HOTE = '/srv/media/library/.corbeille/sonarr'
SAUVE = os.environ.get('RANGER_ABSOLU_DONNEES') or '/var/lib/autre-service/sauvegardes/ranger-absolu'
ST_COMPLETS = 50          # sous-titres « complets » : au moins 50 répliques (un sous-titre forcé n'en a que quelques-unes)
VIDEO = ('.mkv', '.mp4', '.avi', '.m4v')


# ---------------------------------------------------------------- fonctions pures (testées hors ligne : scripts/tests/ranger-absolu-test.py)
def numero_absolu(nom):
    """« 362-La décision.mkv » -> 362 ; « 072 - Titre.mkv » -> 72 ; « Serie.E091.MULTi.1080p.mkv » -> 91 (E seul, jamais SxxEyy) ;
    « [Groupe] Serie - 110.mkv » -> 110 (numéro seul en fin de nom) ; sinon None (aucune devinette)."""
    m = re.match(r'^\s*(\d{1,4})\s*[-–_.]\s*\D', nom)
    if m:
        return int(m.group(1))
    m = re.search(r'(?:^|[.\s_])E(\d{2,4})[.\s_-]', nom)
    if m and not re.search(r'S\d{1,2}E\d', nom, re.I):
        return int(m.group(1))
    m = re.search(r'\s-\s(\d{1,4})(?:v\d)?\.(mkv|mp4|avi|m4v)$', nom, re.I)
    return int(m.group(1)) if m else None


def lire_absolus(texte):
    """« 84,85,89-96,103 » -> {84, 85, 89, ..., 96, 103} ; None si absent."""
    if not texte:
        return None
    out = set()
    for x in texte.split(','):
        a, _, b = x.strip().partition('-')
        out.update(range(int(a), int(b or a) + 1))
    return out


def groupe(pack):
    """Groupe de la version : « …x264-BMA » -> BMA ; « … - DragonMax » -> DragonMax ; sinon ''."""
    m = re.search(r'-\s*([A-Za-z0-9]+)\s*$', pack)
    return m.group(1) if m else ''


def hote(p):
    return (p.replace('/data/trident/series/', '/srv/media/trident/Séries/', 1).replace('/data/library/', '/srv/media/library/', 1)
             .replace(DEBRID_CONT + '/', DEBRID_HOTE + '/', 1))


def corbeille_de(chemin_cont, racine_serie_cont):
    """Où Sonarr met l'ancien fichier : <corbeille>/<dossier de la série>/<reste du chemin>."""
    parent = os.path.dirname(racine_serie_cont.rstrip('/'))
    return CORBEILLE_HOTE + '/' + os.path.relpath(chemin_cont, parent)


def lire_pistes(d):
    """Sortie de mkvmerge -J -> {h, w, audio:[langue], st:[(langue, nb répliques|None, nom)], duree}."""
    v, a, st = [], [], []
    for t in d.get('tracks') or []:
        p = t.get('properties') or {}
        lg = (p.get('language') or 'und').lower()
        if t.get('type') == 'video':
            w, _, h = (p.get('pixel_dimensions') or '0x0').partition('x')
            dw, _, dh = (p.get('display_dimensions') or '0x0').partition('x')
            v.append((int(w or 0), int(h or 0), int(dw or 0), int(dh or 0)))
        elif t.get('type') == 'audio':
            a.append(lg)
        elif t.get('type') == 'subtitles':
            n = p.get('tag_number_of_frames')
            st.append((lg, int(n) if n not in (None, '') else None, p.get('track_name') or ''))
    w, h, dw, dh = v[0] if v else (0, 0, 0, 0)
    dur = ((d.get('container') or {}).get('properties') or {}).get('duration')
    return {'w': w, 'h': h, 'dw': dw, 'dh': dh, 'audio': a, 'st': st, 'duree': round(dur / 1e9) if dur else None}


def fr_complets(m, externes=()):
    """Sous-titres français complets : piste interne d'au moins ST_COMPLETS répliques (nombre inconnu : accepté si le nom ne dit pas
    « forcé ») ou fichier externe .fr/.fre/.fra."""
    for lg, n, nom in m.get('st') or []:
        if lg in ('fre', 'fra', 'fr') and (n or 0) >= ST_COMPLETS:
            return True
        if lg in ('fre', 'fra', 'fr') and n is None and not re.search(r'forc', nom, re.I):
            return True
    return any(re.search(r'\.(fr|fre|fra)(\.forced)?\.(srt|ass|ssa|sub|sup)$', x, re.I) and 'forced' not in x.lower() for x in externes)


def decider(nouveau, actuel, externes_actuels=(), duree_attendue=None):
    """-> (decision, motifs, gains, pertes). decision : 'ranger' | 'refus'. Pertes bloquantes : japonais ou français (son, sous-titres)."""
    motifs, gains, pertes = [], [], []
    if not nouveau or nouveau.get('erreur'):
        return 'refus', ['fichier du pack illisible'], [], []
    if 'jpn' not in nouveau['audio']:
        motifs.append('pas de piste japonaise')
    if not fr_complets(nouveau):
        motifs.append('pas de sous-titres français complets')
    if duree_attendue and nouveau.get('duree') and abs(nouveau['duree'] - duree_attendue) > 0.25 * duree_attendue:
        motifs.append('durée %d min au lieu de %d' % (nouveau['duree'] // 60, duree_attendue // 60))
    a = actuel or {'w': 0, 'h': 0, 'audio': [], 'st': []}
    if nouveau['h'] < a['h']:
        motifs.append('image plus petite (%dp au lieu de %dp)' % (nouveau['h'], a['h']))
    elif nouveau['h'] > a['h']:
        gains.append('image %s -> %dx%d' % ('%dx%d' % (a['w'], a['h']) if a['h'] else 'absente', nouveau['w'], nouveau['h']))
    for lg in ('jpn', 'fre'):
        if lg in nouveau['audio'] and lg not in a['audio']:
            gains.append('son %s ajouté' % {'jpn': 'japonais', 'fre': 'français'}[lg])
    if fr_complets(nouveau) and not fr_complets(a, externes_actuels):
        gains.append('sous-titres français complets ajoutés')
    for lg in sorted(set(a['audio']) - set(nouveau['audio']) - {'und'}):
        pertes.append('son %s' % lg)
        if lg in ('jpn', 'fre'):
            motifs.append('perte du son %s' % lg)
    if fr_complets(a, externes_actuels) and not fr_complets(nouveau):
        pertes.append('sous-titres français')
    if any(not re.search(r'\.(fr|fre|fra)', x, re.I) for x in externes_actuels):
        pertes.append('sous-titres externes %s (supprimés avec l\'ancien fichier)' % ', '.join(sorted(externes_actuels))[:80])
    return ('refus' if motifs else 'ranger'), motifs, gains, pertes


# ---------------------------------------------------------------- lecture (station)
def mkv_json(chemin):
    try:
        p = subprocess.run(['mkvmerge', '-J', chemin], capture_output=True, text=True, timeout=180)
        return lire_pistes(json.loads(p.stdout))
    except Exception as e:
        return {'erreur': type(e).__name__}


def externes_de(chemin_hote):
    d, base = os.path.dirname(chemin_hote), os.path.splitext(os.path.basename(chemin_hote))[0]
    try:
        return sorted(f for f in os.listdir(d) if f.startswith(base) and f.lower().endswith(('.srt', '.ass', '.ssa', '.sub', '.idx', '.sup')))
    except OSError:
        return []


def plan_pack(sonarr, serie, pack, episodes, fichiers, absolus=None):
    racine = DEBRID_HOTE + '/' + pack
    if not os.path.isdir(racine):
        return {'pack': pack, 'erreur': 'pack absent du débrideur'}
    par_abs = {e['absoluteEpisodeNumber']: e for e in episodes if e.get('absoluteEpisodeNumber')}
    vu = {}
    try:
        for i in sonarr('GET', '/manualimport?folder=%s&filterExistingFiles=false' % urllib.parse.quote(DEBRID_CONT + '/' + pack), delai=600) or []:
            vu[os.path.basename(i['path'])] = i
    except Exception as e:
        vu = {'_erreur': str(type(e).__name__)}
    lignes = []
    for r, _, fs in os.walk(racine):
        for f in sorted(fs):
            if not f.lower().endswith(VIDEO):
                continue
            ch = os.path.join(r, f)
            n = numero_absolu(f)
            if absolus is not None and n not in absolus:
                continue                                  # --absolus : seuls les épisodes demandés sont lus et rangés
            e = par_abs.get(n)
            l = {'fichier': os.path.relpath(ch, racine), 'taille': os.path.getsize(ch), 'absolu': n}
            if not e:
                l.update(decision='refus', motifs=['numéro %s inconnu de Sonarr' % n])
                lignes.append(l); continue
            ef = fichiers.get(e.get('episodeFileId')) if e.get('hasFile') else None
            nouveau = mkv_json(ch)
            actuel = mkv_json(hote(ef['path'])) if ef else None
            ext = externes_de(hote(ef['path'])) if ef else []
            dec, motifs, gains, pertes = decider(nouveau, actuel, ext, (serie.get('runtime') or 0) * 60 or None)
            i = vu.get(f) or {}
            l.update(episode_id=e['id'], episode='S%02dE%02d' % (e['seasonNumber'], e['episodeNumber']), titre=e.get('title'),
                     actuel=({'id': ef['id'], 'chemin': ef['path'], 'taille': ef['size'], 'qualite': ef['quality']['quality']['name'],
                              'corbeille': corbeille_de(ef['path'], serie['path'])} if ef else None),
                     mesure_nouveau=nouveau, mesure_actuel=actuel, decision=dec, motifs=motifs, gains=gains, pertes=pertes,
                     sonarr_qualite=(i.get('quality') or {}).get('quality', {}).get('name'), sonarr_langues=[x['name'] for x in i.get('languages') or []],
                     sonarr_refus=[x.get('reason') for x in i.get('rejections') or []], _quality=i.get('quality'), _languages=i.get('languages'))
            lignes.append(l)
    image = controle_image(sid_de(serie), pack, lignes)
    if image['refus']:
        for l in lignes:
            if l['decision'] == 'ranger':
                l['decision'] = 'refus'; l['motifs'] = ['image : ' + image['refus']]
    return {'pack': pack, 'lignes': lignes, 'image': image}


def sid_de(serie):
    return serie.get('id')


def controle_image(sid, pack, lignes, mesurer=None, cadrer=None):
    """image-origine-20261225 (règle de jmorin du 25/12) : AVANT de ranger, le format d'image réel du pack est mesuré (rapport
    d'affichage, bandes incrustées, étirement) sur deux fichiers et comparé au format d'origine de l'œuvre ; puis le cadrage d'un épisode
    est comparé à celui du fichier actuel (même image retrouvée : même cadrage, ou le pack montre moins = recadré).
    -> {'mesures': [...], 'cadrage': ..., 'refus': motif|None}."""
    import image_origine as IO
    mesurer = mesurer or (lambda ch: IO.mesurer(ch))
    ok = [l for l in lignes if l.get('episode_id')]
    if not ok:
        return {'mesures': [], 'cadrage': None, 'refus': None}
    ech = [ok[0]] + ([ok[len(ok) // 2]] if len(ok) > 1 else [])
    mesures, refus = [], None
    for l in ech:
        orig = IO.origine(sid, l.get('absolu'))
        m = mesurer('%s/%s/%s' % (DEBRID_CONT, pack, l['fichier']))
        v, phrase = IO.verdict(m, orig)
        mesures.append({'fichier': l['fichier'], 'origine': orig['format'], 'w': m.get('w'), 'h': m.get('h'), 'dar': m.get('dar'), 'sar': m.get('sar'),
                        'actif': m.get('actif'), 'debit': m.get('debit'), 'verdict': v, 'phrase': phrase})
        if v != 'conforme' and not refus:
            refus = '%s (%s)' % (phrase, l['fichier'])
    for l in ok:                                                  # étirement fichier par fichier (taille d'affichage du conteneur)
        n = l.get('mesure_nouveau') or {}
        if n.get('dw') and n.get('w') and abs((n['dw'] / n['dh']) - (n['w'] / n['h'])) / (n['w'] / n['h']) > IO.TOL and not refus:
            refus = 'image étirée à l\'affichage (%dx%d affichée %dx%d) : %s' % (n['w'], n['h'], n['dw'], n['dh'], l['fichier'])
    cad = None
    ref = next((l for l in ok if (l.get('actuel') or {}).get('chemin') and (l.get('mesure_actuel') or {}).get('h')), None)
    if ref and not refus:
        import image_cadrage as IC
        cadrer = cadrer or (lambda a, b: IC.conclure(IC.comparer(a, b, 400, 90)))
        cad = cadrer(ref['actuel']['chemin'], '%s/%s/%s' % (DEBRID_CONT, pack, ref['fichier']))
        if cad == 'moins':
            refus = 'le pack montre moins d\'image que le fichier actuel (recadré) : %s' % ref['fichier']
    return {'mesures': mesures, 'cadrage': {'episode': ref and ref.get('episode'), 'conclusion': cad}, 'refus': refus}


def afficher(plans):
    tot = {'ranger': 0, 'refus': 0, 'octets': 0, 'corbeille': 0}
    for p in plans:
        print('== %s' % p['pack'])
        if p.get('erreur'):
            print('   ' + p['erreur']); continue
        im = p.get('image') or {}
        for m in im.get('mesures') or []:
            print('   image %s : %sx%s, affichage %s, zone utile %s, %.1f Mb/s, origine %s -> %s (%s)' % (
                m['fichier'][:28], m['w'], m['h'], m['dar'], m['actif'], (m['debit'] or 0) / 1e6, m['origine'], m['verdict'], m['phrase']))
        if im.get('cadrage'):
            print('   cadrage comparé au fichier actuel (%s) : %s' % (im['cadrage'].get('episode'), im['cadrage'].get('conclusion')))
        if im.get('refus'):
            print('   PACK REFUSÉ : ' + im['refus'])
        for l in p['lignes']:
            a = l.get('actuel') or {}
            print('  %-4s %-7s %-34s %s' % (l.get('absolu'), l.get('episode', '?'), (l.get('titre') or '')[:34], l['decision'].upper()))
            if l.get('episode_id'):
                print('       actuel : %s' % ('%s, %d Mo -> corbeille %d j : %s' % (a['qualite'], a['taille'] // 10**6, __import__('qualite_lib').corbeille_jours(), a['corbeille']) if a else 'aucun fichier'))
                print('       nouveau : %d Mo ; gains : %s ; pertes : %s%s' % (l['taille'] // 10**6, ', '.join(l['gains']) or '-', ', '.join(l['pertes']) or 'aucune',
                      ' ; refus : ' + ', '.join(l['motifs']) if l['motifs'] else ''))
            else:
                print('       refus : ' + ', '.join(l['motifs']))
            tot[l['decision']] += 1
            if l['decision'] == 'ranger':
                tot['octets'] += l['taille']; tot['corbeille'] += (a.get('taille') or 0)
    print('TOTAL : %d à ranger (%.1f Go de liens vers le débrideur, rien à télécharger), %d refusés ; %.1f Go d\'anciens fichiers en corbeille %d jours'
          % (tot['ranger'], tot['octets'] / 1e9, tot['refus'], tot['corbeille'] / 1e9, __import__('qualite_lib').corbeille_jours()))
    return tot


def sans_prives(plans):
    return [{**p, 'lignes': [{k: v for k, v in l.items() if not k.startswith('_')} for l in p.get('lignes', [])]} for p in plans]


def fichier_plan(serie_id, pack):
    return '%s/plan-%d-%s.json' % (SAUVE, serie_id, re.sub(r'[^\w.-]', '_', pack))


def attendre(sonarr, cid, delai=900):
    t0 = time.time()
    while time.time() - t0 < delai:
        c = sonarr('GET', '/command/%d' % cid)
        if c.get('status') in ('completed', 'failed', 'aborted', 'cancelled'):
            return c.get('status')
        time.sleep(10)
    return 'délai dépassé'


def main(a):
    mode = [x for x in ('--simuler', '--appliquer', '--retour') if x in a]
    if len(mode) != 1 or '--serie' not in a:
        print(__doc__); return 2
    import qualite_lib as Q
    mode, sid = mode[0], int(a[a.index('--serie') + 1])
    packs = [a[i + 1] for i, x in enumerate(a) if x == '--pack']
    if '--prefixe' in a:
        pre = a[a.index('--prefixe') + 1]
        packs += sorted(x for x in os.listdir(DEBRID_HOTE) if x.startswith(pre) and os.path.isdir(DEBRID_HOTE + '/' + x))
    if not packs:
        print('aucun pack'); return 2
    sonarr = Q.Arr('sonarr')
    serie = sonarr('GET', '/series/%d' % sid)
    os.makedirs(SAUVE, exist_ok=True)

    if mode == '--retour':
        for pack in packs:
            j = '%s/journal-%d-%s.json' % (SAUVE, sid, re.sub(r'[^\w.-]', '_', pack))
            if not os.path.exists(j):
                print('%s : rien à remettre (aucun journal)' % pack); continue
            for x in json.load(open(j)):
                e = sonarr('GET', '/episode/%d' % x['episode_id'])
                cb = x.get('corbeille')
                if not x.get('ancien_chemin'):
                    print('  %s : pas d\'ancien fichier, le lien rangé reste' % x['episode']); continue
                if not cb or not os.path.isfile(cb):
                    print('  %s : ancien fichier absent de la corbeille, retour annulé pour cet épisode' % x['episode']); continue
                dest = hote(x['ancien_chemin'])
                if e.get('hasFile') and e.get('episodeFileId') == x.get('nouveau_id'):
                    sonarr('DELETE', '/episodefile/%d' % x['nouveau_id'])
                if os.path.exists(dest):
                    print('  %s : emplacement d\'origine occupé, rien remis' % x['episode']); continue
                import shutil
                shutil.copy2(cb, dest + '.retour')
                st = os.stat(os.path.dirname(dest))
                os.chown(dest + '.retour', st.st_uid, st.st_gid)
                os.replace(dest + '.retour', dest)
                print('  %s : ancien fichier remis (la corbeille garde son exemplaire)' % x['episode'])
            sonarr('POST', '/command', {'name': 'RescanSeries', 'seriesId': sid})
        return 0

    absolus = lire_absolus(a[a.index('--absolus') + 1]) if '--absolus' in a else None
    plans = [plan_pack(sonarr, serie, p, sonarr('GET', '/episode?seriesId=%d' % sid), {f['id']: f for f in sonarr('GET', '/episodefile?seriesId=%d' % sid)},
                       absolus) for p in packs]
    if absolus is not None:
        trouves = {l.get('absolu') for p in plans for l in p.get('lignes', [])}
        if absolus - trouves:
            print('épisodes demandés absents du pack : %s' % sorted(absolus - trouves))
    afficher(plans)
    if mode == '--simuler':
        for p in plans:
            json.dump({'date': time.time(), 'plan': sans_prives([p])[0]}, open(fichier_plan(sid, p['pack']), 'w'), ensure_ascii=False, indent=1)
        if '--json' in a:
            json.dump(sans_prives(plans), open(a[a.index('--json') + 1], 'w'), ensure_ascii=False, indent=1)
        print('simulation seulement : rien n\'a été rangé ni déplacé')
        return 0

    # --appliquer : un pack à la fois, exige une simulation récente identique
    if len(plans) != 1:
        print('--appliquer : un seul pack à la fois'); return 2
    p = plans[0]
    try:
        ancien = json.load(open(fichier_plan(sid, p['pack'])))
    except (OSError, ValueError):
        print('aucune simulation de ce pack : lancer --simuler d\'abord'); return 3
    resume = lambda q: [(l.get('fichier'), l.get('episode_id'), l.get('decision')) for l in q.get('lignes', [])]
    if time.time() - ancien['date'] > 86400 or resume(ancien['plan']) != resume(p):
        print('la simulation a plus de 24 h ou ne correspond plus : relancer --simuler'); return 3
    a_ranger = [l for l in p['lignes'] if l['decision'] == 'ranger']
    if not a_ranger:
        print('rien à ranger'); return 0
    go = sum(l['taille'] for l in a_ranger)
    okp, rp = Q.plafond_autoriser('ranger-absolu', 'episode', go, 'manuel', titre=p['pack'])   # liens : comptés en Go seulement
    if not okp:
        print('plafond de nuit : %s : rien rangé' % rp); return 4
    dossier = '%s/%s' % (LIENS_HOTE, p['pack'])
    os.makedirs(dossier, exist_ok=True)
    st = os.stat(os.path.dirname(LIENS_HOTE))
    os.chown(LIENS_HOTE, st.st_uid, st.st_gid); os.chown(dossier, st.st_uid, st.st_gid)
    files, journal = [], []
    for l in a_ranger:
        nom = os.path.basename(l['fichier'])
        lien = dossier + '/' + nom
        if not os.path.lexists(lien):
            os.symlink('%s/%s/%s' % (DEBRID_CONT, p['pack'], l['fichier']), lien)
            os.lchown(lien, st.st_uid, st.st_gid)
        files.append({'path': '%s/%s/%s' % (LIENS_CONT, p['pack'], nom), 'seriesId': sid, 'episodeIds': [l['episode_id']],
                      'quality': l.get('_quality'), 'languages': l.get('_languages') or [], 'releaseGroup': 'BMA',
                      'indexerFlags': 0, 'releaseType': 'singleEpisode'})
        files[-1]['releaseGroup'] = groupe(p['pack'])
        a = l.get('actuel') or {}
        journal.append({'episode_id': l['episode_id'], 'episode': l['episode'], 'absolu': l['absolu'], 'ancien_id': a.get('id'),
                        'ancien_chemin': a.get('chemin'), 'corbeille': a.get('corbeille'), 'lien': lien})
    j = '%s/journal-%d-%s.json' % (SAUVE, sid, re.sub(r'[^\w.-]', '_', p['pack']))
    precedents = []                                                     # ranger-absolu-journal-20261225 : un 2e lot du même pack
    if os.path.exists(j):                                               # n'efface plus le journal du 1er (son retour restait possible)
        nouveaux = {x['episode_id'] for x in journal}
        precedents = [x for x in json.load(open(j)) if x.get('episode_id') not in nouveaux]
    json.dump(precedents + journal, open(j, 'w'), ensure_ascii=False, indent=1)   # écrit AVANT l'import : le retour sait quoi remettre
    avant = {e['id']: e.get('episodeFileId') for e in sonarr('GET', '/episode?seriesId=%d' % sid)}
    c = sonarr('POST', '/command', {'name': 'ManualImport', 'importMode': 'move', 'files': files})
    print('import demandé à Sonarr (%d fichiers) : %s' % (len(files), attendre(sonarr, c['id'])))
    Q.plafond_noter('ranger-absolu', 'episode', go, p['pack'], 'manuel')
    ecarts = controler(sonarr, sid, journal, avant)                    # ce lot seulement
    json.dump(precedents + journal, open(j, 'w'), ensure_ascii=False, indent=1)
    for x in journal:
        print('  %s (%s) : %s' % (x['episode'], x['absolu'], x['etat']))
    for e in ecarts:
        print('  ÉCART : ' + e)
    print('contrôle : %s' % ('aucun écart' if not ecarts else '%d écart(s) : s\'arrêter là' % len(ecarts)))
    return 5 if ecarts else 0


def controler(sonarr, sid, journal, avant, mesurer=None):
    """Contrôle après rangement : chaque épisode rangé se lit (sonde), a le japonais et des sous-titres français, son ancien fichier est
    en corbeille ; aucun autre épisode de la série n'a changé de fichier. -> liste d'écarts (vide = tout va bien)."""
    import pistes_mesure as P
    mesurer = mesurer or (lambda ch: P.mesurer(ch, 23))
    ecarts, vises = [], {x['episode_id'] for x in journal}
    for x in journal:
        e = sonarr('GET', '/episode/%d' % x['episode_id'])
        if not e.get('hasFile') or e.get('episodeFileId') == x.get('ancien_id'):
            x['etat'] = 'non importé'; ecarts.append('%s non importé' % x['episode']); continue
        f = sonarr('GET', '/episodefile/%d' % e['episodeFileId'])
        m = mesurer(f['path']) or {}
        langues = {a.get('langue') for a in m.get('audio') or []}
        st = set(m.get('sous_titres') or [])
        x.update(nouveau_id=f['id'], nouveau_chemin=f['path'], audio=sorted(langues), sous_titres=sorted(st),
                 corbeille_ok=(not x.get('ancien_chemin')) or (bool(x.get('corbeille')) and os.path.isfile(x['corbeille'])))
        if m.get('erreur') or not m.get('video'):
            x['etat'] = 'rangé mais illisible'; ecarts.append('%s illisible (%s)' % (x['episode'], m.get('erreur')))
        elif 'jpn' not in langues or not st & {'fre', 'fra', 'fr'}:
            x['etat'] = 'rangé, pistes manquantes'; ecarts.append('%s : japonais ou sous-titres français absents (%s / %s)' % (x['episode'], sorted(langues), sorted(st)))
        else:
            x['etat'] = 'rangé et lu (japonais, sous-titres français)'
        if not x['corbeille_ok']:
            ecarts.append('%s : ancien fichier non trouvé en corbeille (%s)' % (x['episode'], x.get('corbeille')))
    apres = {e['id']: e.get('episodeFileId') for e in sonarr('GET', '/episode?seriesId=%d' % sid)}
    autres = [i for i, fid in avant.items() if i not in vises and apres.get(i) != fid]
    if autres:
        ecarts.append('%d autre(s) épisode(s) ont changé de fichier : %s' % (len(autres), autres[:10]))
    return ecarts


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
