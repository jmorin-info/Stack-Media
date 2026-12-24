#!/usr/bin/env python3
"""Simulation du LOT 1 de l'audit expert (audit-expert-integration-20261224), SANS AUCUNE RECHERCHE : Radarr (GET /movie seulement),
config/qualite/etat.db OUVERTE EN LECTURE SEULE (sonde, table audit : propositions enregistrées, remplacements en cours), table des pistes,
fiche image, noms de releases déjà vus (journaux, relevés versions-reelles). Rien n'est écrit dans Radarr ni dans une file.

1. Les rangs des 1 076 films possédés (palier, son, état « à améliorer ») ne doivent pas bouger : un rang changé rouvrirait une recherche.
2. Pour chaque nom de release connu, verdict AVANT (interrupteurs du lot 1 en mesure) et APRÈS (actifs) : remplacé / à choisir / non.
3. Files en cours : films concernés et ce qui change pour eux.

Usage : python3 -I simuler-audit-expert.py --simuler [--sortie DOSSIER]   (défaut : plan/audit-expert-integration-20261224)"""
import collections, glob, json, os, re, sqlite3, sys
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI)); sys.path.insert(0, ICI)
PILE = '/srv/media-stack'
LOT1 = ('c1_son_garde', 'c2_edition_ordre', 'c3_dv_selon_master', 'c4_noms_son')


def release_de_nom(nom):
    """Release Radarr reconstituée depuis un nom (qualité et résolution lues dans le nom)."""
    n = nom.replace('_', '.')
    res = 2160 if re.search(r'(?i)\b(2160p|4k|uhd)\b', n) else 1080 if re.search(r'(?i)\b1080[pi]\b', n) else 720 if re.search(r'(?i)\b720p\b', n) else 480
    if re.search(r'(?i)\bremux\b', n): q = f'Remux-{res}p'
    elif re.search(r'(?i)\bweb[ ._-]?rip\b', n): q = f'WEBRip-{res}p'
    elif re.search(r'(?i)\b(web[ ._-]?dl|webdl|web|dsnp|amzn|nf|atvp|hmax)\b', n): q = f'WEBDL-{res}p'
    elif re.search(r'(?i)\b(bluray|blu-ray|bdrip)\b', n): q = f'Bluray-{res}p'
    else: q = f'WEBDL-{res}p'
    return {'title': nom, 'protocol': 'torrent', 'infoHash': 'x' * 40, 'quality': {'quality': {'name': q, 'resolution': res}},
            'languages': [], 'customFormats': [], 'rejections': [], 'customFormatScore': 0, 'seeders': 1, 'size': 0}


def juger(Q, film, e, rel, actif):
    Q.REGLES_V2_FORCE.clear()
    for r in LOT1:
        Q.REGLES_V2_FORCE[r] = 'actif' if actif else 'mesure'
    e2 = dict(e, edition=Q.edition_fine(' '.join(x for x in ((film['movieFile'].get('relativePath')), film['movieFile'].get('sceneName'), film['movieFile'].get('edition')) if x)))
    ed_av, ed = e2['edition'], Q.edition_fine(rel['title'])
    p = Q.passage_edition(ed_av, ed)
    if actif:
        p = Q.passage_edition_v2(ed_av, ed, rel['quality']['quality']['name'], 'web' in (e2.get('qualite') or '').lower())
    m6 = Q.regle_v2('b6_editions')
    if p == 'a-choisir':
        return 'a-choisir', f'édition {ed_av} -> {ed}'
    if p != 'meme' and not (p == 'montee' and m6 == 'actif'):
        return 'non', 'autre édition'
    tier, dv = Q.tier_release(rel)
    c = {'rel': rel, 'tier': tier, 'dv': dv, 'audio': Q.rang_audio_release(rel['title']), 'gain_edition': 0}
    if Q.regle_v2('b1_son_servi') == 'actif':
        c['audio'] = Q.audio_servi_release(film, rel, c['audio'])
    if p == 'montee' and m6 == 'actif' and tier >= e2['tier'] and c['audio'] >= e2['audio']:
        c['gain_edition'] = 1
    v, m = Q.verdict_remplacement(c, e2)
    return v, m


def principal():
    if '--simuler' not in sys.argv:
        print(__doc__); sys.exit(2)
    import qualite_lib as Q
    import importlib.util
    s = importlib.util.spec_from_file_location('sim', os.path.join(ICI, 'simuler-regles-v2.py')); S = importlib.util.module_from_spec(s); s.loader.exec_module(S)
    s = importlib.util.spec_from_file_location('sed', os.path.join(ICI, 'simuler-editions.py')); SE = importlib.util.module_from_spec(s); s.loader.exec_module(SE)
    sortie = sys.argv[sys.argv.index('--sortie') + 1] if '--sortie' in sys.argv else PILE + '/plan/audit-expert-integration-20261224'
    avant_files = S.empreintes()
    films = [f for f in Q.Arr('radarr')('GET', '/movie') if f.get('hasFile') and f.get('movieFile')]
    db = sqlite3.connect(f'file:{Q.DB}?mode=ro', uri=True, timeout=30); db.row_factory = sqlite3.Row
    # 1. rangs
    rangs_changes, editions_changees, etats = [], [], {}
    for f in films:
        Q.REGLES_V2_FORCE.clear(); [Q.REGLES_V2_FORCE.__setitem__(r, 'mesure') for r in LOT1]
        a = S.etat(Q, db, f)
        Q.REGLES_V2_FORCE.clear(); [Q.REGLES_V2_FORCE.__setitem__(r, 'actif') for r in LOT1]
        b = S.etat(Q, db, f)
        if not a: continue
        etats[f['id']] = (f, a)
        if (a['tier'], a['audio']) != (b['tier'], b['audio']):
            rangs_changes.append((f['title'], (a['tier'], a['audio']), (b['tier'], b['audio'])))
        if a['edition'] != b['edition']:
            editions_changees.append((f['title'], f.get('year'), a['edition'], b['edition']))
    # 2. noms connus
    noms = collections.defaultdict(set)
    vus = SE.noms_vus(Q)
    titre_idx = {(SE.norm(f['title']), f.get('year')): f['id'] for f in films}
    for k, v in vus.items():
        fid = k[1] if k[0] == 'id' else titre_idx.get((k[1], k[2]))
        if fid: noms[fid].update(v)
    origine = collections.defaultdict(set)
    for r in db.execute('SELECT film_id, meilleur, verdict FROM audit WHERE meilleur IS NOT NULL'):
        try:
            t = json.loads(r['meilleur'])['titre']; noms[r['film_id']].add(t); origine[(r['film_id'], t)].add('audit (proposition enregistrée)')
        except (ValueError, KeyError, TypeError):
            pass
    for r in db.execute("SELECT film_id, release FROM remplacements WHERE statut='grabbed'"):
        noms[r['film_id']].add(r['release']); origine[(r['film_id'], r['release'])].add('remplacement en cours')
    for p in glob.glob(PILE + '/config/qualite/versions-reelles/2*/film-*.json'):
        try:
            d = json.load(open(p))
        except (OSError, ValueError):
            continue
        for x in d.get('releases', []):
            if x.get('utilisable') and x.get('qualite') not in ('CAM', 'TELESYNC', 'TELECINE', 'WORKPRINT'):
                noms[d['film']].add(x['titre']); origine[(d['film'], x['titre'])].add('relevé versions-reelles')
    transitions = collections.Counter(); details = []
    films_perdus = {}
    for fid, ns in noms.items():
        if fid not in etats: continue
        f, e = etats[fid]
        av_ok = ap_ok = False; motifs = []
        for nom in ns:
            rel = release_de_nom(nom)
            va, _ = juger(Q, f, e, rel, False)
            vb, mb = juger(Q, f, e, rel, True)
            transitions[(va, vb)] += 1
            av_ok |= va == 'remplace'; ap_ok |= vb == 'remplace'
            if va == 'remplace' and vb != 'remplace':
                motifs.append((nom, vb, mb, sorted(origine.get((fid, nom), {'journaux'}))))
            if va != 'remplace' and vb == 'remplace':
                details.append(('NOUVEAU', f['title'], nom))
        if av_ok and not ap_ok:
            films_perdus[fid] = (f['title'], f.get('year'), Q.libelle_etat(e), motifs)
        elif motifs:
            films_perdus.setdefault(fid, (f['title'], f.get('year'), Q.libelle_etat(e) + ' (une autre version reste prenable)', motifs))
    Q.REGLES_V2_FORCE.clear()
    # 3. files
    def ids(fichier, cle='films'):
        try:
            d = json.load(open(PILE + '/config/qualite/' + fichier))
        except (OSError, ValueError):
            return set()
        lst = d.get(cle) if isinstance(d, dict) else d
        out = set()
        for x in lst or []:
            if isinstance(x, dict):
                if 'id' in x: out.add(x['id'])
                elif str(x.get('cle', '')).startswith('film:'): out.add(int(x['cle'].split(':')[1]))
        return out
    files = {'file-remux': ids('file-remux.json'), 'remplacements-langue (plan)': ids('remplacements-langue/plan.json', 'titres'),
             'son-animation': ids('file-son-animation.json'), 'remplacements en cours (grabbed)': {r[0] for r in db.execute("SELECT film_id FROM remplacements WHERE statut='grabbed'")}}
    par_file = {k: sorted(films_perdus[i][0] for i in v if i in films_perdus) for k, v in files.items()}
    nouveaux = [d for d in details if d[0] == 'NOUVEAU']
    apres_files = S.empreintes()
    # sortie
    os.makedirs(sortie, exist_ok=True)
    res = {'films': len(etats), 'rangs_changes': rangs_changes, 'editions_changees': editions_changees, 'transitions': {f'{a}->{b}': n for (a, b), n in transitions.items()},
           'films_dont_un_remplacement_disparait': {str(k): v for k, v in films_perdus.items()}, 'par_file': par_file, 'nouveaux_remplacements': nouveaux,
           'files_intactes': avant_files == apres_files, 'noms_examines': sum(len(v) for v in noms.values()), 'films_avec_noms': len(noms)}
    json.dump(res, open(sortie + '/SIMULATION-LOT1.json', 'w'), ensure_ascii=False, indent=1)
    L = [f'# Simulation du lot 1 (audit expert) : {len(etats)} films possédés', '',
         f'Sans recherche : Radarr GET, etat.db en lecture seule, {res["noms_examines"]} noms de releases déjà connus pour {len(noms)} films.', '',
         f'- Rangs possédés changés (rouvriraient une recherche) : **{len(rangs_changes)}**',
         f'- Éditions possédées relues (montages ajoutés, protection seulement) : {len(editions_changees)}',
         f'- Nouveaux remplacements créés par le lot 1 : **{len(nouveaux)}**',
         f'- Files intactes (empreintes avant / après) : {res["files_intactes"]}', '', '## Verdicts par nom (avant -> après)', '']
    L += [f'- {k} : {v}' for k, v in sorted(res['transitions'].items())]
    L += ['', '## Films dont un remplacement prévu disparaît ou passe « à choisir »', '', '| Film | Fichier actuel | Version | Après | Motif | Vu dans |', '|---|---|---|---|---|---|']
    for fid, (t, y, lib, ms) in sorted(films_perdus.items(), key=lambda x: x[1][0]):
        for nom, vb, mb, ori in ms:
            L.append(f'| {t} ({y}) | {lib} | {nom[:80]} | {vb} | {mb or ""} | {", ".join(ori)} |')
    L += ['', '## Par file', '']
    for k, v in par_file.items():
        L.append(f'- {k} ({len(files[k])} films) : {len(v)} touché(s)' + (' : ' + ', '.join(v) if v else ''))
    if editions_changees:
        L += ['', '## Éditions relues', ''] + [f'- {t} ({y}) : {a} -> {b}' for t, y, a, b in editions_changees]
    if rangs_changes:
        L += ['', '## RANGS CHANGÉS (à corriger avant activation)', ''] + [f'- {t} : {a} -> {b}' for t, a, b in rangs_changes]
    open(sortie + '/SIMULATION-LOT1.md', 'w').write('\n'.join(L) + '\n')
    print('\n'.join(L[:14]))


if __name__ == '__main__':
    principal()
