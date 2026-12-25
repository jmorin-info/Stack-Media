#!/usr/bin/env python3
"""garder-vf-series.py (qualite-lot-20261225 ; accord de jmorin, premier cas : un animé en 4:3) : une série prend une AUTRE
version (ici le DVD 4:3 en japonais, servi en ligne par des LIENS vers le débrideur) en GARDANT la version française actuelle À CÔTÉ.

Conception (modèle des films, garder-les-deux.py) :
  - Sonarr suit la nouvelle version (principale) ; l'ancienne est DÉPLACÉE (renommage sur le même disque : ni copie, ni suppression, ni
    corbeille) avec ses fichiers d'accompagnement (.nfo, .nfo.avant, -thumb.jpg, .srt) dans un dossier VOISIN hors du dossier suivi par
    Sonarr :  <dossier de la série> - Version VF/Season NN/<noms inchangés>.
  - ordre, par épisode : empreinte sha256 de la VF ; journal écrit ; déplacement de la VF ; lien posé ; puis, pour le lot : RescanSeries
    (Sonarr constate le fichier parti : rien ne part dans sa corbeille), ManualImport du lien (un épisode par fichier).
  - seuls les épisodes PROUVÉS (fichier --preuves : épisode N du DVD = épisode N de Sonarr, mesuré image par image) sont traités.
  - contrôle : Sonarr voit le lien, la sonde lit le fichier (4:3 réel, progressif, japonais), la VF déplacée a la MÊME empreinte,
    aucun autre épisode de la série n'a changé de fichier.
Pourquoi ce dossier voisin n'est repris par aucune file (relu dans le code le 25/12) : remplacements-langue (série 96 dans
SERIES_EXCLUES), series-montee, repli-series, rapatrier, versions-prendre, dv-cm ne partent que des chemins de Sonarr ; liens-veille,
secours-index, controle-liens-debrid ne regardent que les liens ; integrite-biblio ne fait que lire ; les doublons du Trident
(trident/doublons-liste.py + doublons-auto.py) ne mettent en corbeille, pour les séries, que des copies au sha256 IDENTIQUE : la VF et le
DVD sont deux encodages différents (tailles différentes : jamais comparés). Le dossier voisin est créé au propriétaire du dossier de la
série (controle-nuit). Ne jamais l'ajouter dans Sonarr (« Library Import »).

Usage :
  garder-vf-series.py --simuler   --preuves FICHIER [--episodes 1,2,3|tous] [--json SORTIE]
  garder-vf-series.py --appliquer --preuves FICHIER --episodes 1,2,3     (exige une simulation identique de moins de 24 h)
  garder-vf-series.py --retour [--episodes 1,2,3|tous] [--simuler]       (retire le lien de Sonarr, remet la VF à son chemin EXACT, rescan)
  garder-vf-series.py --verifier [--sonde]                               (VF présentes et intactes, Sonarr sur le lien)
  garder-vf-series.py --etat
Les numéros d'--episodes sont des numéros ABSOLUS. Registre : config/qualite/garder-vf-series.json (+ copie sous SAUVE)."""
import hashlib, json, os, re, sys, time, urllib.parse
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)

RACINE = os.environ.get('GVS_RACINE', '/srv/media-stack')
REGISTRE = os.environ.get('GVS_REGISTRE', RACINE + '/config/qualite/garder-vf-series.json')
SAUVE = os.environ.get('GVS_SAUVE', '/var/lib/autre-service/sauvegardes/garder-vf-series')
DEBRID_HOTE, DEBRID_CONT = '/srv/media/debrid/alldebrid/__all__', '/mnt/debrid/alldebrid/__all__'
LIENS_HOTE = os.environ.get('GVS_LIENS', '/srv/media/library/.decypharr-symlinks/sonarr/garder-vf-series')
LIENS_CONT = '/data/library/.decypharr-symlinks/sonarr/garder-vf-series'
HOTE = (('/data/trident/series', '/srv/media/trident/Séries'), ('/data/library', '/srv/media/library'), ('/mnt/debrid', '/srv/media/debrid'))
SUFFIXE = ' - Version VF'
VIDEO = re.compile(r'\.(mkv|mp4|avi|m4v|ts)$', re.I)


# ---------------------------------------------------------------- fonctions pures (essai : scripts/tests/garder-vf-series-test.py)
def hote(p):
    for c, h in HOTE:
        if p == c or p.startswith(c + '/'):
            return h + p[len(c):]
    return p


def voisin(chemin_hote_vf, dossier_serie_hote):
    """…/Naruto VF/Season 01/x.mkv -> …/Naruto VF - Version VF/Season 01/x.mkv (même disque, noms inchangés)."""
    d = dossier_serie_hote.rstrip('/')
    if not chemin_hote_vf.startswith(d + '/'):
        raise ValueError('fichier hors du dossier de la série : %s' % chemin_hote_vf)
    return d + SUFFIXE + chemin_hote_vf[len(d):]


def accompagnants(noms, nom_video):
    """Fichiers d'accompagnement d'une vidéo dans la liste `noms` du même dossier : même début de nom suivi de « . » ou « - » (.nfo,
    .nfo.avant, -thumb.jpg, .fr.srt). Jamais une autre vidéo."""
    tige = os.path.splitext(nom_video)[0]
    return sorted(n for n in noms if n != nom_video and n.startswith(tige) and n[len(tige):len(tige) + 1] in ('.', '-')
                  and not VIDEO.search(n))


def lire_episodes(texte):
    if not texte or texte == 'tous':
        return None
    out = set()
    for x in texte.split(','):
        a, _, b = x.strip().partition('-')
        out.update(range(int(a), int(b or a) + 1))
    return out


def plan(serie, episodes, fichiers, preuves, listage, existe, meme_disque, choisis=None):
    """Plan par épisode prouvé. listage(dossier) -> noms ; existe(chemin) -> bool ; meme_disque(a, b) -> bool.
    -> liste de lignes {abs, eid, code, decision, vf: {...} | None, dvd: {...}, motif}."""
    par_abs = {e.get('absoluteEpisodeNumber'): e for e in episodes}
    dossier = hote(serie['path'])
    out = []
    for p in sorted(preuves.get('episodes') or [], key=lambda x: x['abs']):
        n = p['abs']
        if choisis is not None and n not in choisis:
            continue
        e = par_abs.get(n)
        l = {'abs': n, 'eid': e and e['id'], 'code': e and 'S%02dE%02d' % (e['seasonNumber'], e['episodeNumber']), 'vf': None,
             'dvd': {'fichier': p.get('dvd'), 'hote': '%s/%s/%s' % (DEBRID_HOTE, preuves['pack'], p.get('dvd')),
                     'lien': '%s/%s/%s' % (LIENS_HOTE, preuves['pack'], p.get('dvd')),
                     'cible': '%s/%s/%s' % (DEBRID_CONT, preuves['pack'], p.get('dvd'))}}
        out.append(l)
        if not p.get('prouve'):
            l.update(decision='laissé', motif='correspondance non prouvée : %s' % (p.get('motif') or '?')); continue
        if not e:
            l.update(decision='laissé', motif='épisode absent de Sonarr'); continue
        if not existe(l['dvd']['hote']):
            l.update(decision='laissé', motif='fichier du DVD absent du montage du débrideur'); continue
        f = fichiers.get(e.get('episodeFileId')) if e.get('hasFile') else None
        if f and f['path'].startswith(LIENS_CONT) or (f and preuves['pack'] in (f.get('sceneName') or '') + f['path']):
            l.update(decision='laissé', motif='déjà sur le DVD'); continue
        if f:
            src = hote(f['path'])
            dst = voisin(src, dossier)
            d, nom = os.path.split(src)
            acc = accompagnants(listage(d), nom)
            l['vf'] = {'id': f['id'], 'chemin': f['path'], 'source': src, 'dest': dst, 'taille': f.get('size'),
                       'accompagnants': [[d + '/' + a, os.path.dirname(dst) + '/' + a] for a in acc]}
            if any(existe(b) for a, b in [[src, dst]] + l['vf']['accompagnants']):
                l.update(decision='refusé', motif='destination déjà occupée dans le dossier voisin'); continue
            if not meme_disque(src, dossier):
                l.update(decision='refusé', motif='pas le même disque : il faudrait copier'); continue
        l.update(decision='prendre', motif='DVD prouvé ; VF %s' % ('déplacée à côté' if f else 'absente (rien à garder)'))
    return out


# ---------------------------------------------------------------- outils
def L(m):
    print(time.strftime('%Y-%m-%d %H:%M:%S ') + m, flush=True)


def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 22), b''):
            h.update(b)
    return h.hexdigest()


def charger_registre():
    try:
        return json.load(open(REGISTRE))
    except (OSError, ValueError):
        return {'episodes': {}}


def sauver_registre(r):
    os.makedirs(os.path.dirname(REGISTRE), exist_ok=True)
    os.makedirs(SAUVE, exist_ok=True)
    for chemin in (REGISTRE, SAUVE + '/registre.json'):
        json.dump(r, open(chemin + '.tmp', 'w'), ensure_ascii=False, indent=1)
        os.replace(chemin + '.tmp', chemin)


def attendre(sonarr, cid, delai=900):
    t0 = time.time()
    while time.time() - t0 < delai:
        c = sonarr('GET', '/command/%d' % cid)
        if c.get('status') in ('completed', 'failed', 'aborted'):
            return c.get('status')
        time.sleep(3)
    return 'délai dépassé'


SONDE = r'''
F="$1"
ffprobe -v error -show_entries stream=index,codec_type,codec_name,width,height,sample_aspect_ratio,display_aspect_ratio,field_order:stream_tags=language:format=duration -of json "$F" || { echo ERREUR; exit 0; }
echo "=====IDET"
timeout 120 ffmpeg -hide_banner -ss 600 -i "$F" -map 0:v:0 -frames:v 400 -vf idet -an -sn -f null - 2>&1 | grep 'Multi frame detection' | tail -1
'''


def sonder(chemin_conteneur):
    import qualite_lib as Q
    out = Q._docker_sonde(SONDE, chemin_conteneur, 400).stdout
    try:
        pj = json.loads(out.split('=====IDET')[0])
    except ValueError:
        return {'erreur': 'illisible'}
    v = next((s for s in pj.get('streams') or [] if s.get('codec_type') == 'video'), {})
    m = re.search(r'TFF:\s*(\d+)\s*BFF:\s*(\d+)\s*Progressive:\s*(\d+)', out.split('=====IDET')[-1])
    return {'w': v.get('width'), 'h': v.get('height'), 'dar': v.get('display_aspect_ratio'), 'champs': v.get('field_order'),
            'idet': [int(x) for x in m.groups()] if m else None, 'duree': float((pj.get('format') or {}).get('duration') or 0),
            'audio': [(s.get('tags') or {}).get('language') for s in pj.get('streams') or [] if s.get('codec_type') == 'audio']}


def image_ok(s):
    """4:3 réel (rapport d'affichage, ou 4:3 calculé) et progressif (champs « progressive », ou idet : progressif très majoritaire)."""
    if not s or s.get('erreur'):
        return False, 'illisible'
    dar = s.get('dar') or ''
    a, _, b = dar.partition(':')
    r = (int(a) / int(b)) if a.isdigit() and b.isdigit() and int(b) else (s['w'] / s['h'] if s.get('h') else 0)
    quatre_tiers = abs(r - 4 / 3) < 0.03
    i = s.get('idet') or [0, 0, 0]
    progressif = s.get('champs') in ('progressive', None, '') and (sum(i) == 0 or i[2] >= 0.9 * sum(i))
    motifs = ([] if quatre_tiers else ['image %s (%s)' % (dar, r)]) + ([] if progressif else ['entrelacé (%s, idet %s)' % (s.get('champs'), i)])
    return not motifs, '; '.join(motifs) or '4:3 progressif'


# ---------------------------------------------------------------- modes
def charger_plan(sonarr, preuves, choisis):
    serie = sonarr('GET', '/series/%d' % preuves['serie'])
    eps = sonarr('GET', '/episode?seriesId=%d' % serie['id'])
    fs = {f['id']: f for f in sonarr('GET', '/episodefile?seriesId=%d' % serie['id'])}
    dossier = hote(serie['path'])
    lignes = plan(serie, eps, fs, preuves, lambda d: os.listdir(d), os.path.lexists,
                  lambda a, b: os.stat(a).st_dev == os.stat(b).st_dev, choisis)
    return serie, dossier, lignes


def afficher(lignes):
    for l in lignes:
        L('  %3s %-7s %-8s %s' % (l['abs'], l['code'] or '?', l['decision'].upper(), l['motif']))
        if l['decision'] == 'prendre':
            if l['vf']:
                L('        VF   %s' % l['vf']['source'])
                L('          -> %s' % l['vf']['dest'])
                for a, b in l['vf']['accompagnants']:
                    L('          +  %s' % os.path.basename(a))
            L('        DVD  lien %s -> %s (rangé par Sonarr dans le dossier de la série)' % (os.path.basename(l['dvd']['lien']), l['dvd']['cible']))
    c = {}
    for l in lignes:
        c[l['decision']] = c.get(l['decision'], 0) + 1
    L('bilan : %s' % ', '.join('%s %d' % kv for kv in sorted(c.items())))


def resume(lignes):
    return [(l['abs'], l['decision'], (l['vf'] or {}).get('source'), (l['vf'] or {}).get('dest'), l['dvd']['fichier']) for l in lignes]


def appliquer(sonarr, preuves, serie, dossier, lignes):
    import qualite_lib as Q
    a_faire = [l for l in lignes if l['decision'] == 'prendre']
    if not a_faire:
        L('rien à prendre'); return 0
    reg = charger_registre()
    st = os.stat(dossier)
    avant = {e['id']: e.get('episodeFileId') for e in sonarr('GET', '/episode?seriesId=%d' % serie['id'])}
    # 1. empreintes et journal AVANT tout geste
    for l in a_faire:
        if l['vf']:
            l['vf']['sha256_avant'] = sha256(l['vf']['source'])
        reg['episodes'][str(l['abs'])] = {'date': time.strftime('%F %T'), 'serie': serie['id'], 'eid': l['eid'], 'code': l['code'],
                                          'pack': preuves['pack'], 'vf': l['vf'], 'dvd': l['dvd'], 'etat': 'en cours'}
    sauver_registre(reg)
    # 2. liens posés, puis Sonarr doit les reconnaître AVANT que la VF ne bouge (sinon arrêt, rien déplacé)
    os.makedirs(LIENS_HOTE + '/' + preuves['pack'], exist_ok=True)
    stl = os.stat(os.path.dirname(LIENS_HOTE))
    for d in (LIENS_HOTE, LIENS_HOTE + '/' + preuves['pack']):
        os.chown(d, stl.st_uid, stl.st_gid)
    for l in a_faire:
        if not os.path.lexists(l['dvd']['lien']):
            os.symlink(l['dvd']['cible'], l['dvd']['lien'])
            os.lchown(l['dvd']['lien'], stl.st_uid, stl.st_gid)
    dossier_liens = LIENS_CONT + '/' + preuves['pack']
    # sans seriesId : avec lui, Sonarr ignore le dossier et renvoie les fichiers de la série
    proposes = {i['path']: i for i in sonarr('GET', '/manualimport?folder=%s&filterExistingFiles=false'
                                             % urllib.parse.quote(dossier_liens), delai=600) or []}
    files = []
    for l in a_faire:
        chemin = dossier_liens + '/' + l['dvd']['fichier']
        i = proposes.get(chemin)
        if not i or not i.get('quality'):
            for x in a_faire:
                if os.path.islink(x['dvd']['lien']):
                    os.unlink(x['dvd']['lien'])
            reg['episodes'] = {k: v for k, v in reg['episodes'].items() if v.get('etat') != 'en cours'}
            sauver_registre(reg)
            L('Sonarr ne reconnaît pas %s : arrêt, liens retirés, rien déplacé' % chemin); return 4
        files.append({'path': chemin, 'seriesId': serie['id'], 'episodeIds': [l['eid']], 'quality': i['quality'],
                      'languages': i.get('languages') or [], 'releaseGroup': 'JySzE', 'indexerFlags': 0, 'releaseType': 'singleEpisode'})
    # 3. VF déplacée à côté (renommage sur le même disque)
    for l in a_faire:
        if l['vf']:
            for d in (dossier + SUFFIXE, os.path.dirname(l['vf']['dest'])):
                if not os.path.isdir(d):
                    os.mkdir(d, 0o750); os.chown(d, st.st_uid, st.st_gid)
            for a, b in [[l['vf']['source'], l['vf']['dest']]] + l['vf']['accompagnants']:
                if os.path.lexists(b):
                    raise SystemExit('destination occupée, arrêt : %s' % b)
                os.rename(a, b)
            L('  %s : VF déplacée à côté' % l['code'])
    # 4. Sonarr constate le départ de la VF (rien en corbeille), puis importe les liens
    L('rescan de la série : %s' % attendre(sonarr, sonarr('POST', '/command', {'name': 'RescanSeries', 'seriesId': serie['id']})['id']))
    c = sonarr('POST', '/command', {'name': 'ManualImport', 'importMode': 'move', 'files': files})
    L('import demandé à Sonarr (%d liens) : %s' % (len(files), attendre(sonarr, c['id'])))
    # 5. contrôle
    ecarts = controler(sonarr, serie, a_faire, avant, reg)
    sauver_registre(reg)
    try:
        Q.plafond_noter('garder-vf-series', 'episode', 0, preuves['pack'], 'manuel')
    except Exception:
        pass
    for e in ecarts:
        L('  ÉCART : ' + e)
    L('contrôle : %s' % ('aucun écart' if not ecarts else '%d écart(s) : s\'arrêter là' % len(ecarts)))
    return 5 if ecarts else 0


def controler(sonarr, serie, lignes, avant, reg):
    ecarts, vises = [], {l['eid'] for l in lignes}
    for l in lignes:
        r = reg['episodes'][str(l['abs'])]
        e = sonarr('GET', '/episode/%d' % l['eid'])
        if not e.get('hasFile'):
            r['etat'] = 'non importé'; ecarts.append('%s non importé' % l['code']); continue
        f = sonarr('GET', '/episodefile/%d' % e['episodeFileId'])
        h = hote(f['path'])
        r.update(nouveau_id=f['id'], nouveau_chemin=f['path'])
        if not os.path.islink(h) or os.readlink(h) != l['dvd']['cible']:
            r['etat'] = 'importé, pas le lien attendu'; ecarts.append('%s : %s n\'est pas le lien du DVD' % (l['code'], f['path'])); continue
        s = sonder(f['path']); ok, motif = image_ok(s)
        r['sonde'] = s
        if not ok:
            ecarts.append('%s : %s' % (l['code'], motif))
        if 'jpn' not in (s.get('audio') or []):
            ecarts.append('%s : pas de japonais (%s)' % (l['code'], s.get('audio')))
        if l['vf']:
            r['vf']['sha256_apres'] = sha256(l['vf']['dest']) if os.path.isfile(l['vf']['dest']) else None
            if r['vf']['sha256_apres'] != l['vf']['sha256_avant']:
                ecarts.append('%s : VF déplacée ABSENTE ou modifiée' % l['code'])
        r['etat'] = 'pris (DVD), VF à côté' if l['vf'] else 'pris (DVD)'
    apres = {e['id']: e.get('episodeFileId') for e in sonarr('GET', '/episode?seriesId=%d' % serie['id'])}
    autres = [i for i, fid in avant.items() if i not in vises and apres.get(i) != fid]
    if autres:
        ecarts.append('%d autre(s) épisode(s) ont changé de fichier : %s' % (len(autres), autres[:10]))
    return ecarts


def retour(sonarr, choisis, simuler):
    reg = charger_registre()
    vises = [(int(k), v) for k, v in reg['episodes'].items() if choisis is None or int(k) in choisis]
    sids = set()
    for n, r in sorted(vises, reverse=True):
        e = sonarr('GET', '/episode/%d' % r['eid'])
        sur_lien = e.get('hasFile') and e.get('episodeFileId') == r.get('nouveau_id')
        vf = r.get('vf')
        occupe = vf and os.path.lexists(vf['source'])
        L('  %s (%d) : %s%s%s' % (r['code'], n, 'fichier du DVD retiré de Sonarr ; ' if sur_lien else '',
                                  ('VF remise à %s' % vf['source']) if vf and not occupe else ('emplacement d\'origine OCCUPÉ, VF laissée à côté' if vf else 'pas de VF'),
                                  '  [simulation]' if simuler else ''))
        if simuler:
            continue
        if sur_lien:
            sonarr('DELETE', '/episodefile/%d' % r['nouveau_id'])
        if os.path.islink(r['dvd']['lien']):
            os.unlink(r['dvd']['lien'])
        if vf and not occupe:
            for a, b in [[vf['source'], vf['dest']]] + vf['accompagnants']:
                if os.path.lexists(b) and not os.path.lexists(a):
                    os.rename(b, a)
            r['etat'] = 'retour fait'
        sids.add(r['serie'])
    if not simuler:
        for sid in sids:
            L('rescan de la série %d : %s' % (sid, attendre(sonarr, sonarr('POST', '/command', {'name': 'RescanSeries', 'seriesId': sid})['id'])))
        reg['episodes'] = {k: v for k, v in reg['episodes'].items() if v.get('etat') != 'retour fait'}
        sauver_registre(reg)
    return 0


def verifier(sonarr, sonde):
    reg = charger_registre()
    ko = 0
    for k, r in sorted(reg['episodes'].items(), key=lambda kv: int(kv[0])):
        vf = r.get('vf')
        okvf = (not vf) or (os.path.isfile(vf['dest']) and os.path.getsize(vf['dest']) == vf.get('taille'))
        e = sonarr('GET', '/episode/%d' % r['eid'])
        oklien = e.get('episodeFileId') == r.get('nouveau_id') and os.path.islink(hote(r.get('nouveau_chemin') or ''))
        s = image_ok(sonder(r['nouveau_chemin']))[1] if sonde and oklien else ''
        ko += not (okvf and oklien)
        L('  %s (%s) : VF %s ; Sonarr %s %s' % (r['code'], k, 'présente' if okvf else 'ABSENTE', 'sur le lien du DVD' if oklien else 'AILLEURS', s))
    L('vérification : %d écart(s)' % ko)
    return 1 if ko else 0


def main(a):
    mode = [x for x in ('--simuler', '--appliquer', '--retour', '--verifier', '--etat') if x in a]
    if not mode:
        print('modes : --simuler | --appliquer | --retour [--simuler] | --verifier [--sonde] | --etat (voir l\'en-tête du script)'); return 2
    import qualite_lib as Q
    sonarr = Q.Arr('sonarr')
    choisis = lire_episodes(a[a.index('--episodes') + 1]) if '--episodes' in a else None
    if '--etat' in mode:
        for k, r in sorted(charger_registre()['episodes'].items(), key=lambda kv: int(kv[0])):
            L('  %s (%s) : %s' % (r['code'], k, r.get('etat')))
        return 0
    if '--retour' in mode:
        return retour(sonarr, choisis, '--simuler' in a)
    if '--verifier' in mode:
        return verifier(sonarr, '--sonde' in a)
    preuves = json.load(open(a[a.index('--preuves') + 1]))
    serie, dossier, lignes = charger_plan(sonarr, preuves, choisis)
    afficher(lignes)
    os.makedirs(SAUVE, exist_ok=True)
    fp = '%s/simulation-%d.json' % (SAUVE, serie['id'])
    if '--simuler' in mode:
        json.dump({'date': time.time(), 'choisis': sorted(choisis) if choisis else None, 'resume': resume(lignes)}, open(fp, 'w'), ensure_ascii=False, indent=1)
        if '--json' in a:
            json.dump(lignes, open(a[a.index('--json') + 1], 'w'), ensure_ascii=False, indent=1)
        L('simulation seulement : rien n\'a été déplacé ni importé')
        return 0
    if choisis is None:
        L('--appliquer exige --episodes (petits lots)'); return 2
    try:
        s = json.load(open(fp))
    except (OSError, ValueError):
        L('aucune simulation : lancer --simuler d\'abord'); return 3
    if time.time() - s['date'] > 86400 or [list(x) for x in resume(lignes)] != s['resume'] or s.get('choisis') != sorted(choisis):
        L('la simulation a plus de 24 h ou ne correspond plus (mêmes --episodes) : relancer --simuler'); return 3
    return appliquer(sonarr, preuves, serie, dossier, lignes)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
