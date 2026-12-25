#!/usr/bin/env python3
"""File « du pire au meilleur » (audit-expert-integration-20261224, constat 3 du relecteur ; rappel d'échelle de l'audit : 436 films en 480p,
348 films au son servi MP3 stéréo : le premier gain réel à l'écran et à l'oreille).

Aucune recherche : la liste est faite avec ce qui est déjà sur disque (Radarr GET /movie, table des pistes, table audit de etat.db en lecture
seule, noms de releases déjà vus dans les journaux, relevés versions-reelles). Les films retenus entrent dans la file existante
config/qualite/file-remux.json (motif « pire », priorité 2 : après les langues et fichiers défectueux (1), AVANT les montées de qualité (4)
et les montées remux -> remux (8)) ; ils y passent donc par tout ce qui existe déjà : 12 examens par passage de 03:10, budget de fond des
indexeurs, 3 remplacements par nuit, plafond commun config/plafond-nuit.json (classe « defaut », servie avant les montées), garde d'espace,
lecture chez le débrideur avant la prise (c5) et garde du son (c1). Rien n'est retiré de la file existante.

Ordre (gain réel) : 1) image SD (480p / 576p) : d'abord ceux dont une meilleure version est CONNUE, puis les autres ; 2) son servi MP3 /
WMA stéréo (image déjà HD) : d'abord les connus. Les films de la file remplacements-langue et de son-animation sont laissés à leur file.

Usage : python3 -I file-pire.py --simuler | --appliquer [--max N] | --retour
  --retour : retire de file-remux.json les entrées de motif « pire » encore en attente (les remplacements faits se défont un par un :
             qualite-audit.py --retour N)."""
import collections, glob, importlib.util, json, os, re, sqlite3, sys
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI); sys.path.insert(0, ICI + '/preuve')
import qualite_lib as Q

PILE = '/srv/media-stack'
SORTIE = PILE + '/plan/audit-expert-integration-20261224'
FILE = Q.DONNEES + '/file-remux.json'
PRIO = 2
SON_PIRE = {'mp3', 'wma'}


def module(nom, chemin):
    s = importlib.util.spec_from_file_location(nom, chemin); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m


def construire():
    S = module('sim', ICI + '/preuve/simuler-regles-v2.py')
    SE = module('sed', ICI + '/preuve/simuler-editions.py')
    X = module('sae', ICI + '/preuve/simuler-audit-expert.py')
    films = [f for f in Q.Arr('radarr')('GET', '/movie') if f.get('hasFile') and f.get('movieFile')]
    db = sqlite3.connect(f'file:{Q.DB}?mode=ro', uri=True, timeout=30); db.row_factory = sqlite3.Row
    pistes = Q._charger_source('pistes', Q.PISTES_AUDIO)
    noms = collections.defaultdict(set)
    titre_idx = {(SE.norm(f['title']), f.get('year')): f['id'] for f in films}
    for k, v in SE.noms_vus(Q).items():
        fid = k[1] if k[0] == 'id' else titre_idx.get((k[1], k[2]))
        if fid: noms[fid].update(v)
    for r in db.execute('SELECT film_id, meilleur FROM audit WHERE meilleur IS NOT NULL'):
        try: noms[r['film_id']].add(json.loads(r['meilleur'])['titre'])
        except (ValueError, KeyError, TypeError): pass
    for p in glob.glob(Q.DONNEES + '/versions-reelles/2*/film-*.json'):
        try:
            d = json.load(open(p))
            noms[d['film']].update(x['titre'] for x in d.get('releases', []) if x.get('utilisable') and x.get('qualite') not in ('CAM', 'TELESYNC', 'TELECINE'))
        except (OSError, ValueError, KeyError):
            pass
    ailleurs = set()
    for chemin, cle in ((Q.DONNEES + '/remplacements-langue/plan.json', 'titres'), (Q.DONNEES + '/file-son-animation.json', 'films')):
        try:
            for x in json.load(open(chemin)).get(cle) or []:
                if 'id' in x: ailleurs.add(x['id'])
                elif str(x.get('cle', '')).startswith('film:'): ailleurs.add(int(x['cle'].split(':')[1]))
        except (OSError, ValueError):
            pass
    lignes = []
    for f in films:
        e = S.etat(Q, db, f)
        if not e:
            continue
        pv = pistes.get('/'.join(f['movieFile']['path'].split('/')[-2:])) or {}
        att = pv.get('attendue') or {}
        son_pire = (att.get('famille') or '').lower() in SON_PIRE and (att.get('canaux') or 0) <= 2
        sd = e['res'] < 700
        if not (sd or son_pire):
            continue
        mieux, meilleur = [], None
        Q.REGLES_V2_FORCE.clear()
        for nom in noms.get(f['id'], ()):
            rel = X.release_de_nom(nom)
            v, _ = X.juger(Q, f, e, rel, True)
            if v == 'remplace':
                t = Q.tier_release(rel)[0]
                mieux.append((t, nom))
        Q.REGLES_V2_FORCE.clear()
        if mieux:
            meilleur = max(mieux)
        groupe = 1 if sd else 2
        lignes.append({'id': f['id'], 'tmdb': f.get('tmdbId'), 'titre': f['title'], 'annee': f.get('year'), 'res': e['res'], 'qualite': e['qualite'],
                       'son': att.get('codec') or '?', 'canaux': att.get('canaux'), 'groupe': groupe, 'connu': bool(mieux),
                       'meilleur_connu': meilleur[1] if meilleur else None, 'tier_connu': meilleur[0] if meilleur else None,
                       'ailleurs': f['id'] in ailleurs, 'popularite': (f.get('popularity') or 0)})
    # gain réel : SD d'abord ; à l'intérieur, une meilleure version CONNUE d'abord (plus grand palier connu), puis les autres par popularité
    bt = Q.bientot('file-pire')                     # intelligence-20261224 : à groupe égal, ce qui sera regardé bientôt passe d'abord
    lignes.sort(key=lambda x: (x['groupe'], Q.rang_bientot(bt, x['id'], 'film-%s' % x.get('tmdb')), 0 if x['connu'] else 1, -(x['tier_connu'] or 0), -x['popularite'], x['titre']))
    return lignes


def ecrire_rapport(lignes, deja):
    os.makedirs(SORTIE, exist_ok=True)
    c = collections.Counter((x['groupe'], x['connu'], x['ailleurs']) for x in lignes)
    sd = [x for x in lignes if x['groupe'] == 1]; son = [x for x in lignes if x['groupe'] == 2]
    L = ['# File « du pire au meilleur » : liste chiffrée (sans aucune recherche)', '',
         f"- Films en SD (480p / 576p) : **{len(sd)}**, dont {sum(x['connu'] for x in sd)} avec une meilleure version CONNUE (recherches passées, relevés)",
         f"- Films HD au son servi MP3 / WMA stéréo : **{len(son)}**, dont {sum(x['connu'] for x in son)} avec une meilleure version connue",
         f"- Laissés à remplacements-langue / son-animation : {sum(x['ailleurs'] for x in lignes)}",
         f"- Déjà dans file-remux.json : {len(deja)} (priorité abaissée à {PRIO} si plus basse)", '',
         'Les autres n\'ont jamais été cherchés ou rien de mieux n\'a été vu : la file les cherchera au rythme existant (12 examens par passage).', '',
         '| Rang | Film | Actuel | Son servi | Meilleure version connue |', '|---|---|---|---|---|']
    for i, x in enumerate([x for x in lignes if not x['ailleurs']][:120], 1):
        L.append(f"| {i} | {x['titre']} ({x['annee']}) | {x['qualite']} | {x['son']} {x['canaux'] or ''} | {(x['meilleur_connu'] or '—')[:80]} |")
    open(SORTIE + '/FILE-PIRE.md', 'w').write('\n'.join(L) + '\n')
    json.dump(lignes, open(SORTIE + '/FILE-PIRE.json', 'w'), ensure_ascii=False, indent=1)
    print('\n'.join(L[:8]))


def main():
    a = sys.argv[1:]
    if not ({'--simuler', '--appliquer', '--retour'} & set(a)):
        print(__doc__); sys.exit(2)
    FR = module('file_remux', ICI + '/file-remux.py')
    if '--retour' in a:
        d = FR.charger()
        avant = len(d['films'])
        d['films'] = [x for x in d['films'] if not (x.get('motif') == 'pire' and x.get('etat') == 'attente')]
        FR.ecrire(d) if hasattr(FR, 'ecrire') else json.dump(d, open(FILE, 'w'), ensure_ascii=False, indent=1)
        print(f'{avant - len(d["films"])} entrée(s) « pire » retirées')
        return
    lignes = construire()
    d = FR.charger()
    presents = {x['id']: x for x in d['films']}
    deja = [x for x in lignes if x['id'] in presents]
    ecrire_rapport(lignes, deja)
    if '--appliquer' not in a:
        return
    nmax = int(a[a.index('--max') + 1]) if '--max' in a else 10 ** 6
    nouveaux = [x['id'] for x in lignes if not x['ailleurs'] and x['id'] not in presents][:nmax]
    for x in deja:
        e = presents[x['id']]
        if e.get('etat') == 'attente' and e.get('prio', 5) > PRIO:
            e['prio'] = PRIO
    FR.ecrire(d) if hasattr(FR, 'ecrire') else None
    if nouveaux:
        FR.ajouter(nouveaux, 'pire', PRIO)
    print(f'{len(nouveaux)} film(s) ajouté(s) à file-remux.json (motif pire, priorité {PRIO})')


if __name__ == '__main__':
    main()
