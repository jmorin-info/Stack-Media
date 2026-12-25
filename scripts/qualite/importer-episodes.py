#!/usr/bin/env python3
"""importer-episodes (lost-s05-20261225) : import manuel d'épisodes précis d'un pack déjà dans le cache du débrideur, quand Sonarr refuse
l'import automatique (cas de Lost S05 : le fichier actuel est un fichier DOUBLE « S05E16-E17 » et le pack a deux fichiers séparés :
« Episode file on disk contains more episodes than this file contains »). Les fichiers des épisodes demandés sont importés ENSEMBLE
(une seule commande) : le fichier double part dans la corbeille Sonarr (qualite_lib.corbeille_jours() : 14 jours) au moment de l'import, pas avant.
Comme pour un import normal, Sonarr range un LIEN vers le fichier du débrideur (rien à télécharger).

Usage :
  importer-episodes.py --simuler   --serie ID --pack NOM --episodes 5x16,5x17 [--langues fre,eng]
  importer-episodes.py --appliquer --serie ID --pack NOM --episodes 5x16,5x17 [--langues fre,eng]
  importer-episodes.py --retour    --serie ID --pack NOM
"""
import importlib.util, json, os, re, shutil, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_s = importlib.util.spec_from_file_location('ranger_absolu', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ranger-absolu.py'))
R = importlib.util.module_from_spec(_s); _s.loader.exec_module(R)
LIENS_HOTE = '/srv/media/library/.decypharr-symlinks/sonarr/importer-episodes'
LIENS_CONT = '/data/library/.decypharr-symlinks/sonarr/importer-episodes'


def cle_journal(sid, pack):
    return '%s/journal-episodes-%d-%s.json' % (R.SAUVE, sid, re.sub(r'[^\w.-]', '_', pack))


def episode_du_nom(nom):
    m = re.search(r'S(\d{1,2})E(\d{1,3})', nom, re.I)
    return (int(m.group(1)), int(m.group(2))) if m else None


def plan(sonarr, sid, pack, voulus, langues):
    serie = sonarr('GET', '/series/%d' % sid)
    eps = {(e['seasonNumber'], e['episodeNumber']): e for e in sonarr('GET', '/episode?seriesId=%d' % sid)}
    fs = {f['id']: f for f in sonarr('GET', '/episodefile?seriesId=%d' % sid)}
    vu = {os.path.basename(i['path']): i for i in sonarr('GET', '/manualimport?folder=%s&filterExistingFiles=false' % urllib.parse.quote(R.DEBRID_CONT + '/' + pack), delai=600) or []}
    lignes = []
    for f in sorted(os.listdir(R.DEBRID_HOTE + '/' + pack)):
        se = episode_du_nom(f)
        if not se or se not in voulus or not f.lower().endswith(R.VIDEO):
            continue
        e = eps[se]
        ef = fs.get(e.get('episodeFileId')) if e.get('hasFile') else None
        n = R.mkv_json('%s/%s/%s' % (R.DEBRID_HOTE, pack, f))
        a = R.mkv_json(R.hote(ef['path'])) if ef else None
        motifs = []
        if n.get('erreur'): motifs.append('fichier illisible')
        for lg in langues:
            if lg not in n.get('audio', []): motifs.append('pas de son %s' % lg)
        if a and n.get('h', 0) < a.get('h', 0): motifs.append('image plus petite')
        i = vu.get(f) or {}
        lignes.append({'fichier': f, 'episode_id': e['id'], 'episode': 'S%02dE%02d' % se, 'taille': os.path.getsize('%s/%s/%s' % (R.DEBRID_HOTE, pack, f)),
                       'actuel': ef and {'id': ef['id'], 'chemin': ef['path'], 'taille': ef['size'], 'qualite': ef['quality']['quality']['name'],
                                         'episodes_du_fichier': sorted('S%02dE%02d' % k for k, x in eps.items() if x.get('episodeFileId') == ef['id']),
                                         'corbeille': R.corbeille_de(ef['path'], serie['path'])},
                       'nouveau': {k: n.get(k) for k in ('w', 'h', 'audio', 'st', 'duree')}, 'decision': 'refus' if motifs else 'importer', 'motifs': motifs,
                       'sonarr_refus': [x.get('reason') for x in i.get('rejections') or []], '_quality': i.get('quality'), '_languages': i.get('languages')})
    manquants = sorted(set(voulus) - {episode_du_nom(l['fichier']) for l in lignes})
    return lignes, manquants


def main(a):
    mode = [x for x in ('--simuler', '--appliquer', '--retour') if x in a]
    if len(mode) != 1 or '--serie' not in a or '--pack' not in a:
        print(__doc__); return 2
    import qualite_lib as Q
    mode, sid, pack = mode[0], int(a[a.index('--serie') + 1]), a[a.index('--pack') + 1]
    sonarr = Q.Arr('sonarr')
    os.makedirs(R.SAUVE, exist_ok=True)
    if mode == '--retour':
        j = cle_journal(sid, pack)
        if not os.path.exists(j):
            print('rien à remettre'); return 0
        jr = json.load(open(j))
        anciens = {x['ancien_chemin']: x for x in jr if x.get('ancien_chemin')}
        for ch, x in anciens.items():
            if not os.path.isfile(x['corbeille']):
                print('ancien fichier absent de la corbeille (%s) : retour annulé' % x['corbeille']); return 3
        for x in jr:
            e = sonarr('GET', '/episode/%d' % x['episode_id'])
            if e.get('hasFile') and e.get('episodeFileId') == x.get('nouveau_id'):
                sonarr('DELETE', '/episodefile/%d' % x['nouveau_id'])
        for ch, x in anciens.items():
            dest = R.hote(ch)
            if os.path.exists(dest):
                print('emplacement occupé : %s' % dest); continue
            shutil.copy2(x['corbeille'], dest + '.retour')
            st = os.stat(os.path.dirname(dest)); os.chown(dest + '.retour', st.st_uid, st.st_gid); os.replace(dest + '.retour', dest)
            print('ancien fichier remis : %s (la corbeille garde son exemplaire)' % dest)
        sonarr('POST', '/command', {'name': 'RescanSeries', 'seriesId': sid})
        return 0
    voulus = {tuple(map(int, x.split('x'))) for x in a[a.index('--episodes') + 1].split(',')}
    langues = a[a.index('--langues') + 1].split(',') if '--langues' in a else []
    lignes, manquants = plan(sonarr, sid, pack, voulus, langues)
    for l in lignes:
        ac = l['actuel'] or {}
        print('%s : %s ; actuel %s (%s, %d Mo, fichier pour %s) -> corbeille %d j : %s ; nouveau %sx%s son %s ; Sonarr : %s'
              % (l['episode'], l['decision'].upper() + (' (' + ', '.join(l['motifs']) + ')' if l['motifs'] else ''), os.path.basename(ac.get('chemin', '-'))[:60],
                 ac.get('qualite'), (ac.get('taille') or 0) // 10**6, ', '.join(ac.get('episodes_du_fichier') or []), __import__('qualite_lib').corbeille_jours(), ac.get('corbeille'),
                 l['nouveau']['w'], l['nouveau']['h'], l['nouveau']['audio'], '; '.join(l['sonarr_refus']) or 'accepté'))
    if manquants:
        print('épisodes absents du pack : %s' % manquants)
    # un fichier double ne part que si TOUS ses épisodes sont remplacés dans la même commande
    for l in lignes:
        couverts = {x['episode'] for x in lignes if x['decision'] == 'importer'}
        if l['actuel'] and not set(l['actuel']['episodes_du_fichier']) <= couverts:
            print('REFUS : le fichier actuel couvre aussi %s, non remplacé(s) ici' % sorted(set(l['actuel']['episodes_du_fichier']) - couverts)); return 3
    if mode == '--simuler' or manquants or any(l['decision'] != 'importer' for l in lignes):
        print('simulation seulement : rien importé' if mode == '--simuler' else 'refus : rien importé'); return 0 if mode == '--simuler' else 3
    go = sum(l['taille'] for l in lignes)
    okp, rp = Q.plafond_autoriser('importer-episodes', 'episode', go, 'manuel', titre=pack)
    if not okp:
        print('plafond de nuit : %s : rien importé' % rp); return 4
    dossier = '%s/%s' % (LIENS_HOTE, pack)
    os.makedirs(dossier, exist_ok=True)
    st = os.stat(os.path.dirname(LIENS_HOTE)); os.chown(LIENS_HOTE, st.st_uid, st.st_gid); os.chown(dossier, st.st_uid, st.st_gid)
    files, journal = [], []
    for l in lignes:
        lien = dossier + '/' + l['fichier']
        if not os.path.lexists(lien):
            os.symlink('%s/%s/%s' % (R.DEBRID_CONT, pack, l['fichier']), lien); os.lchown(lien, st.st_uid, st.st_gid)
        files.append({'path': '%s/%s/%s' % (LIENS_CONT, pack, l['fichier']), 'seriesId': sid, 'episodeIds': [l['episode_id']], 'quality': l['_quality'],
                      'languages': l['_languages'] or [], 'releaseGroup': (re.search(r'-(\w+)$', pack) or [None, ''])[1], 'indexerFlags': 0, 'releaseType': 'singleEpisode'})
        ac = l['actuel'] or {}
        journal.append({'episode_id': l['episode_id'], 'episode': l['episode'], 'ancien_id': ac.get('id'), 'ancien_chemin': ac.get('chemin'), 'corbeille': ac.get('corbeille')})
    j = cle_journal(sid, pack)
    json.dump(journal, open(j, 'w'), ensure_ascii=False, indent=1)
    avant = {e['id']: e.get('episodeFileId') for e in sonarr('GET', '/episode?seriesId=%d' % sid)}
    c = sonarr('POST', '/command', {'name': 'ManualImport', 'importMode': 'move', 'files': files})
    print('import demandé (%d fichiers) : %s' % (len(files), R.attendre(sonarr, c['id'])))
    Q.plafond_noter('importer-episodes', 'episode', go, pack, 'manuel')
    import pistes_mesure as P
    ecarts, vises = [], {x['episode_id'] for x in journal}
    for x in journal:
        e = sonarr('GET', '/episode/%d' % x['episode_id'])
        if not e.get('hasFile') or e.get('episodeFileId') == x.get('ancien_id'):
            ecarts.append('%s non importé' % x['episode']); continue
        f = sonarr('GET', '/episodefile/%d' % e['episodeFileId'])
        m = P.mesurer(f['path'], 40)
        lg = sorted({y.get('langue') for y in m.get('audio') or []})
        x.update(nouveau_id=f['id'], nouveau_chemin=f['path'], audio=lg, sous_titres=m.get('sous_titres'), image=[(v['w'], v['h']) for v in m.get('video') or []])
        if m.get('erreur') or not m.get('video'): ecarts.append('%s illisible' % x['episode'])
        for l2 in langues:
            if l2 not in lg: ecarts.append('%s : pas de son %s' % (x['episode'], l2))
        if x.get('corbeille') and not os.path.isfile(x['corbeille']): ecarts.append('%s : ancien fichier non trouvé en corbeille' % x['episode'])
    apres = {e['id']: e.get('episodeFileId') for e in sonarr('GET', '/episode?seriesId=%d' % sid)}
    autres = [i for i, fid in avant.items() if i not in vises and apres.get(i) != fid]
    if autres: ecarts.append('autres épisodes changés : %s' % autres[:10])
    json.dump(journal, open(j, 'w'), ensure_ascii=False, indent=1)
    for x in journal:
        print('  %s : %s, son %s, sous-titres %s' % (x['episode'], x.get('image'), x.get('audio'), x.get('sous_titres')))
    for e in ecarts:
        print('  ÉCART : ' + e)
    print('contrôle : %s' % ('aucun écart' if not ecarts else 'écart(s)'))
    return 5 if ecarts else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
