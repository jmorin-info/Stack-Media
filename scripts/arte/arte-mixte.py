#!/usr/bin/env python3
"""arte-mixte.py (chantier arte-mixte-20261224) : source « mixte » des documentaires ARTE et rayon « Introuvables sur ARTE ».

Pour un documentaire : la version du site ARTE (1080p, AAC stéréo 128 kb/s) est la version par défaut ; la version d'un indexeur (Prowlarr)
n'est prise que si elle est MESURÉE meilleure et en français, et identifiée sûrement (titre, année, durée ±3 %, épisode) — sinon le site.
Moteur : arte_indexeurs.py ; prise : arte-telecharger.py (champ « source » de chaque élément de la file).

Usage :
  arte-mixte.py --simuler [--n 10] [--ids ID,ID]   comparaison RÉELLE des deux sources sur n titres du catalogue (rayon « Pour toi » de
                                                   parent par défaut) : ce que chaque source offre, pistes lues, coût en requêtes ;
                                                   rien n'est pris ; rapport : config/arte/mixte-simulation.json
  arte-mixte.py --etat                              réglages mixtes, rayon « Introuvables », dernière simulation (lecture seule)
Les demandes « Introuvables sur ARTE » (recherche par titre) arrivent par la page (plan/ARTE-20261224.md § 6.4) et sont relevées par
arte-telecharger.py --relever ; la recherche elle-même a lieu au passage de nuit (budget commun).
"""
import importlib.util, json, os, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import arte_lib as A          # noqa: E402
import arte_indexeurs as I    # noqa: E402

RAPPORT = A.CONFIG + '/mixte-simulation.json'


def _telecharger():
    s = importlib.util.spec_from_file_location('arte_tel', os.path.join(ICI, 'arte-telecharger.py'))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def titres_defaut(n):
    try:
        p = json.load(open(A.DONNEES + '/propositions.json'))['profils']['parent']['pour_toi']
        ids = [x['id'] if isinstance(x, dict) else x for x in p]
    except (OSError, ValueError, KeyError):
        ids = []
    return ids[:n]


def simuler(n, ids):
    T = _telecharger()
    cat = (json.load(open(A.DONNEES + '/catalogue.json')).get('programmes') or {})
    ids = ids or titres_defaut(n)
    regl = A.reglages()
    ixs = I.indexeurs()
    print('Indexeurs lus dans Prowlarr (privés, activés) : %s' % ', '.join(i['nom'] for i in ixs))
    sortie = {'marqueur': 'arte-mixte-20261224', 'date': A.iso(), 'indexeurs': [i['nom'] for i in ixs], 'titres': []}
    total = 0
    for pid in ids[:n]:
        e = dict(cat.get(pid) or {})
        if not e:
            print('%s : absent du catalogue' % pid)
            continue
        e['id'] = pid
        print('\n== %s « %s » (%s, %s min)' % (pid, e.get('titre'), e.get('annee'), round((e.get('duree_s') or 0) / 60)))
        try:
            choix = T.choisir_formats(T.infos_ytdlp(pid), regl)
        except Exception as ex:
            choix = {'refus': 'site : %s' % ex}
        if choix.get('refus'):
            ref = {'hauteur': 1080, 'video_mbits': 2.4, 'rang_son': 1, 'duree_s': e.get('duree_s'), 'son': 'AAC stéréo 128 kb/s'}
            print('  site : %s' % choix['refus'])
        else:
            ref = I.qualite_site(choix)
            print('  site : %dp %s %.1f Mb/s, %s, %s' % (ref['hauteur'], ref['codec'], ref['video_mbits'], ref['son'], ref['decision']))
        vf = bool((e.get('langues') or {}).get('vf'))
        r = I.examiner(e, ref, vf, journal=lambda m: print('  ' + m), liste_indexeurs=ixs)
        total += r['requetes']
        for s in r['sondes']:
            print('  lu : %s -> %s' % (s['titre'], s.get('qualite') or s.get('resultat')))
            if s.get('raison'):
                print('       %s' % s['raison'])
        if r.get('retenu') and r['retenu'].get('notre'):
            I.retirer(r['retenu']['magnet'])                  # simulation : rien n'est gardé au compte du débrideur
        print('  => %s' % r['raison'])
        sortie['titres'].append({'id': pid, 'titre': e.get('titre'), 'annee': e.get('annee'), 'duree_s': e.get('duree_s'), 'site': ref,
                                 'site_refus': choix.get('refus'), 'indexeurs': {k: v for k, v in r.items() if k != 'retenu'},
                                 'retenu': ({k: v for k, v in r['retenu'].items() if k not in ('hash', 'magnet')} if r.get('retenu') else None),
                                 'hash_retenu': r['retenu']['hash'] if r.get('retenu') else None})
        if 'budget' in (r.get('raison') or ''):
            print('budget commun atteint : simulation arrêtée')
            break
    sortie['requetes'] = total
    A.ecrire_json(RAPPORT, sortie)
    print('\nCoût total : %d requête(s) d\'indexeur pour %d titre(s). Rapport : %s' % (total, len(sortie['titres']), RAPPORT))
    return 0


def etat():
    regl = A.reglages()
    print('Réglages mixtes : %s' % json.dumps(regl.get('mixte'), ensure_ascii=False))
    try:
        intr = json.load(open(A.DONNEES + '/introuvables.json'))
        print('Rayon « Introuvables sur ARTE » : %d demande(s)' % len(intr.get('demandes') or []))
    except (OSError, ValueError):
        print('Rayon « Introuvables sur ARTE » : vide')
    try:
        s = json.load(open(RAPPORT))
        print('Dernière simulation : %s, %d titre(s), %d requête(s), %d version(s) d\'indexeur meilleure(s)'
              % (s['date'], len(s['titres']), s['requetes'], sum(1 for t in s['titres'] if t.get('retenu'))))
    except (OSError, ValueError, KeyError):
        print('Aucune simulation.')
    return 0


def main(a):
    if '--simuler' in a:
        n = int(a[a.index('--n') + 1]) if '--n' in a else 10
        ids = a[a.index('--ids') + 1].split(',') if '--ids' in a else None
        return simuler(n, ids)
    if '--etat' in a:
        return etat()
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
