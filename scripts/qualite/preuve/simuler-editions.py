#!/usr/bin/env python3
"""Simulation B-6 « éditions » (home-cinema-v2-20261224 ; décisions de jmorin du 24/12 : IMAX de préférence ; version longue, version cinéma
proposée), SANS AUCUNE RECHERCHE : Radarr (GET /movie), config/qualite/etat.db (lecture seule), fiche image, liste PUBLIQUE des éditions IMAX
(config/home-cinema/imax-reference.json, sources citées), et noms de releases déjà vus lors des recherches passées (journaux sur disque :
audit.log, remplacements-langue/journal.jsonl, tentatives, épreuve).

Groupes : « déjà dans l'édition voulue » ; « même palier possible (remplacement au rythme normal de nuit si la règle est active) » ;
« seulement à un palier inférieur, streaming (à garder EN PLUS : option coupée, coût en Go) » ; « à choisir » (IMAX contre longue).
Usage : python3 -I simuler-editions.py --simuler [--sortie DOSSIER]"""
import json, os, re, sqlite3, statistics, sys, unicodedata
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI)); sys.path.insert(0, ICI)
PILE = '/srv/media-stack'
REF_IMAX = PILE + '/config/home-cinema/imax-reference.json'
TIER_WEB_IMAX = 60.5          # Disney+ IMAX Enhanced : WEB-DL 2160p Dolby Vision (tier_fichier : WEB DV 60 + 0,5)


def norm(t):
    t = unicodedata.normalize('NFKD', t or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', t).strip()


def noms_vus(Q):
    """{titre normalisé ou id: [noms de release vus]} depuis les journaux déjà sur disque."""
    vus = {}
    try:
        for l in open(Q.DONNEES + '/audit.log', errors='replace'):
            m = re.search(r'PROPOSITION(?: \[LANGUE\])? (.+?) \((\d{4})\) : .* (\S+)$', l.strip())
            if m:
                vus.setdefault(('titre', norm(m.group(1)), int(m.group(2))), []).append(m.group(3))
    except OSError:
        pass
    try:
        for l in open(Q.DONNEES + '/remplacements-langue/journal.jsonl', errors='replace'):
            try:
                j = json.loads(l)
            except ValueError:
                continue
            if str(j.get('cle', '')).startswith('film:'):
                txt = json.dumps(j, ensure_ascii=False)
                vus.setdefault(('id', int(j['cle'].split(':')[1])), []).extend(re.findall(r'"([^"\s]+\.(?:2160p|1080p|720p)[^"\s]*)"', txt))
    except OSError:
        pass
    return vus


def principal():
    if '--simuler' not in sys.argv:
        print(__doc__); sys.exit(2)
    import qualite_lib as Q
    import importlib.util
    s = importlib.util.spec_from_file_location('sim', os.path.join(ICI, 'simuler-regles-v2.py')); S = importlib.util.module_from_spec(s); s.loader.exec_module(S)
    sortie = sys.argv[sys.argv.index('--sortie') + 1] if '--sortie' in sys.argv else PILE + '/plan/home-cinema-v2-20261224'
    avant = S.empreintes()
    ref = json.load(open(REF_IMAX))
    imax_ref = {(norm(t), a) for t, a in ref['films']}
    films = Q.Arr('radarr')('GET', '/movie')
    db = sqlite3.connect(f'file:{Q.DB}?mode=ro', uri=True, timeout=30); db.row_factory = sqlite3.Row
    vus = noms_vus(Q)
    web = [(m['movieFile']['size'] / 1e9) / (Q.duree_s(m['movieFile']['mediaInfo'].get('runTime')) / 60) for m in films
           if m.get('hasFile') and m['movieFile']['quality']['quality']['name'] == 'WEBDL-2160p' and Q.duree_s((m['movieFile'].get('mediaInfo') or {}).get('runTime')) > 1200]
    taux_web = statistics.median(web) if web else 0.175
    Q.REGLES_V2_FORCE['b6_editions'] = 'actif'
    G = {k: [] for k in ('imax_deja', 'imax_faux', 'imax_meme_palier', 'imax_streaming', 'longue_deja', 'longue_meme_palier', 'longue_inferieur', 'a_choisir', 'autre')}
    for m in films:
        if not m.get('hasFile') or not m.get('movieFile'):
            continue
        e = S.etat(Q, db, m)
        if not e:
            continue
        mf = m['movieFile']; minutes = Q.duree_s((mf.get('mediaInfo') or {}).get('runTime')) / 60
        lib = f"{m['title']} ({m.get('year')})"
        x = {'id': m['id'], 'titre': lib, 'edition': e['edition'], 'possede': Q.libelle_etat(e), 'tier': e['tier'], 'taille_go': round(mf['size'] / 1e9, 1)}
        ed = e['edition'].split(':')[0]
        en_ref = (norm(m.get('originalTitle')), m.get('year')) in imax_ref or (norm(m.get('title')), m.get('year')) in imax_ref
        if ed.startswith('imax'):
            (G['imax_faux'] if e.get('faux_imax') else G['imax_deja']).append(dict(x, cadre=e.get('cadre')))
        elif en_ref and ed == 'cinema':
            if TIER_WEB_IMAX >= e['tier']:
                G['imax_meme_palier'].append(x)
            else:
                G['imax_streaming'].append(dict(x, go_en_plus=round(taux_web * minutes, 1) if minutes else None))
        elif en_ref and ed == 'longue':
            G['a_choisir'].append(dict(x, motif='possédé en version longue, une édition IMAX existe'))
        if ed == 'longue':
            G['longue_deja'].append(x)
        elif ed == 'autre':
            G['autre'].append(x)
        # version longue connue (nom déjà vu lors d'une recherche passée) pour un film possédé en version cinéma
        if ed == 'cinema':
            noms = vus.get(('id', m['id']), []) + vus.get(('titre', norm(m.get('title')), m.get('year')), [])
            longues = sorted({n for n in noms if Q.edition(n) == 'longue'})
            for n in longues[:1]:
                t = Q.tier_release({'title': n, 'quality': {'quality': {'name': ('Remux-' if re.search(r'remux', n, re.I) else 'WEBDL-' if re.search(r'web', n, re.I) else 'Bluray-') + ('2160p' if '2160p' in n else '1080p'), 'resolution': 2160 if '2160p' in n else 1080}}})[0]
                (G['longue_meme_palier'] if t >= e['tier'] else G['longue_inferieur']).append(dict(x, vu=n, tier_vu=t))
    Q.REGLES_V2_FORCE.clear()
    doc = {'genere': Q.horodatage(), 'marqueur': 'home-cinema-v2-20261224', 'taux_web_2160p_go_min': round(taux_web, 3), 'groupes': G,
           'sources_imax': ref['sources'], 'files_inchangees': S.empreintes() == avant}
    os.makedirs(sortie, exist_ok=True)
    json.dump(doc, open(sortie + '/EDITIONS.json', 'w'), ensure_ascii=False, indent=1)
    lig = lambda l, extra='': [f"- {x['titre']} [{x['id']}] : {x['edition']}, {x['possede']}" + (f" ; {extra.format(**x)}" if extra else '') for x in sorted(l, key=lambda x: x['titre'])] or ['- aucun']
    go = sum(x.get('go_en_plus') or 0 for x in G['imax_streaming'])
    L = [f"# Simulation B-6 éditions ({doc['genere']})", '',
         '> `simuler-editions.py --simuler` : aucune recherche ; liste IMAX publique (`config/home-cinema/imax-reference.json`, Disney+ IMAX Enhanced, '
         'hd-report au 02/09/2026 + communiqué Disney+ du 08/11/2021) ; versions longues : noms déjà vus lors des recherches passées (journaux).', '',
         f"## IMAX : déjà en IMAX ({len(G['imax_deja'])})", *lig(G['imax_deja'], 'cadre mesuré {cadre}'), '',
         f"## IMAX annoncé mais cadre 2.39 mesuré, faux IMAX ({len(G['imax_faux'])})", *lig(G['imax_faux']), '',
         f"## IMAX au même palier possible : remplacement au rythme normal de nuit si la règle est active ({len(G['imax_meme_palier'])})", *lig(G['imax_meme_palier']), '',
         f"## IMAX seulement en streaming, à garder EN PLUS du remux (option coupée) : {len(G['imax_streaming'])} films, ≈ {go:.0f} Go "
         f"(WEB-DL 2160p à {taux_web:.3f} Go/min, médiane de la médiathèque)", *lig(G['imax_streaming'], '≈ {go_en_plus} Go en plus'), '',
         f"## Version longue : déjà possédée ({len(G['longue_deja'])}) — la version cinéma reste à proposer dans « Choisir la version »", *lig(G['longue_deja']), '',
         f"## Version longue connue au même palier ou au-dessus ({len(G['longue_meme_palier'])})", *lig(G['longue_meme_palier'], 'vue : `{vu}`'), '',
         f"## Version longue connue seulement à un palier inférieur, jamais en remplacement ({len(G['longue_inferieur'])})", *lig(G['longue_inferieur'], 'vue : `{vu}`'), '',
         f"## À choisir par jmorin : IMAX contre version longue ({len(G['a_choisir'])})", *lig(G['a_choisir'], '{motif}'), '',
         f"## Cas à part (TV / censurée, fan edit, noir et blanc), jamais traités comme longs ({len(G['autre'])})", *lig(G['autre']), '',
         f"Files : {'inchangées' if doc['files_inchangees'] else 'CHANGÉES pendant la simulation'}."]
    open(sortie + '/EDITIONS.md', 'w').write('\n'.join(L) + '\n')
    print({k: len(v) for k, v in G.items()}, 'Go streaming', round(go), 'files inchangées', doc['files_inchangees'])


if __name__ == '__main__':
    principal()
