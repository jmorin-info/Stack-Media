#!/usr/bin/env python3
"""Contrôle de nuit (audit-expert-integration-20261224, constat 6 du relecteur) : « rien ne rouvre de recherche tant que les listes ne sont
pas rendues ». Pour chaque règle de la vague 2 active (config/qualite/regles-v2.json, sinon valeurs du code), les films possédés dont le rang
(palier, son) change quand on coupe cette règle doivent TOUS figurer dans la liste rendue à jmorin dans plan/. Sinon : échec (code 1).

Listes reconnues : plan/home-cinema-v2-20261224/SIMULATION.json (« regles » : b1 à b4, films par id) ;
plan/audit-expert-integration-20261224/SIMULATION-LOT1.json (lot 1 : aucun rang ne doit changer, « rangs_changes » vide) ;
plan/regles-v2-listes/<regle>.json (liste d'ids, pour toute autre règle).
Lecture seule : Radarr GET /movie, etat.db en lecture seule. Usage : python3 -I controle-listes-regles.py --verifier"""
import importlib.util, json, os, sqlite3, sys
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI)); sys.path.insert(0, ICI)
PILE = '/srv/media-stack'


def listes():
    out = {}
    try:
        for r, lst in json.load(open(PILE + '/plan/home-cinema-v2-20261224/SIMULATION.json'))['regles'].items():
            out[r] = {x['id'] for x in lst}
    except (OSError, ValueError, KeyError):
        pass
    try:
        d = json.load(open(PILE + '/plan/audit-expert-integration-20261224/SIMULATION-LOT1.json'))
        for r in ('c1_son_garde', 'c1_son_controle_apres', 'c2_edition_ordre', 'c2_remux_devant_imax_streaming', 'c3_dv_selon_master',
                  'c4_noms_son', 'c5_mesure_avant_prise'):
            out[r] = set()                      # le lot 1 ne change aucun rang possédé (simulation : rangs_changes vide)
        if d.get('rangs_changes'):
            print('ATTENTION : la simulation du lot 1 elle-même liste des rangs changés')
    except (OSError, ValueError):
        pass
    d = PILE + '/plan/regles-v2-listes'
    for f in (os.listdir(d) if os.path.isdir(d) else []):
        if f.endswith('.json'):
            try:
                out[f[:-5]] = set(json.load(open(os.path.join(d, f))))
            except (OSError, ValueError):
                pass
    return out


def principal():
    if '--verifier' not in sys.argv:
        print(__doc__); sys.exit(2)
    import qualite_lib as Q
    s = importlib.util.spec_from_file_location('sim', os.path.join(ICI, 'simuler-regles-v2.py')); S = importlib.util.module_from_spec(s); s.loader.exec_module(S)
    films = [f for f in Q.Arr('radarr')('GET', '/movie') if f.get('hasFile') and f.get('movieFile')]
    db = sqlite3.connect(f'file:{Q.DB}?mode=ro', uri=True, timeout=30); db.row_factory = sqlite3.Row
    actives = [r for r in Q.REGLES_V2_DEFAUT if Q.regle_v2(r) == 'actif']
    L = listes()
    defauts = []
    base = {}
    Q.REGLES_V2_FORCE.clear()
    for f in films:
        e = S.etat(Q, db, f)
        if e: base[f['id']] = (e['tier'], e['audio'])
    for r in actives:
        Q.REGLES_V2_FORCE.clear(); Q.REGLES_V2_FORCE[r] = 'coupe'
        touches = set()
        for f in films:
            if f['id'] not in base: continue
            e = S.etat(Q, db, f)
            if e and (e['tier'], e['audio']) != base[f['id']]:
                touches.add(f['id'])
        Q.REGLES_V2_FORCE.clear()
        if not touches:
            continue
        hors = touches - L.get(r, set())
        print(f'{r} : {len(touches)} rang(s) changé(s), {len(hors)} hors de la liste rendue')
        if hors:
            defauts.append(f'{r} : {len(hors)} film(s) au rang changé sans liste dans plan/ (ids {sorted(hors)[:10]})')
    for d in defauts:
        print('DÉFAUT', d)
    print(f'listes des règles : {len(actives)} règle(s) active(s) contrôlée(s) sur {len(base)} films, {len(defauts)} défaut(s)')
    sys.exit(1 if defauts else 0)


if __name__ == '__main__':
    principal()
