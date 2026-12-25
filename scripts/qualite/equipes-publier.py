#!/usr/bin/env python3
"""lexique-equipes-20261225 : pastille d'équipe À L'AFFICHAGE (accord de jmorin du 25/12), jamais dans le classement.
Base : l'étude plan/lexique-equipes-20261225/equipes.json (mesures avant prise, fiche image, contrôles après arrivée jusqu'au 25/12), puis
chaque contrôle après arrivée (config/qualite/controle-arrivee.json, verdict « ok » ou « écart ») : un titre compte une fois par équipe.
Note : fiable = au moins 3 titres vérifiés, aucun écart ; à vérifier = au moins un écart ; inconnu sinon (non publié : rien n'est affiché).
Sortie pour la page : config/demandes/data/qualite/equipes.json, {"genere", "equipes": {nom: {note, explication, titres_verifies}}} et rien d'autre.
Usage : equipes-publier.py --simuler | --appliquer"""
import json, os, re, sys, time
PILE = '/srv/media-stack'
BASE = os.environ.get('EQ_BASE', PILE + '/plan/lexique-equipes-20261225/equipes.json')
CONTROLES = os.environ.get('EQ_CONTROLES', PILE + '/config/qualite/controle-arrivee.json')
SORTIE = os.environ.get('EQ_SORTIE', PILE + '/config/demandes/data/qualite/equipes.json')
SEUIL = 3


def lire(p, d):
    try:
        return json.load(open(p))
    except (OSError, ValueError):
        return d


def equipe_du_nom(nom):
    """Équipe = ce qui suit le dernier tiret du nom de version (sans extension ni crochets) ; None si absente."""
    n = re.sub(r'\.(mkv|mp4|avi|m2ts)$', '', (nom or '').strip(), flags=re.I)
    n = re.sub(r'\[[^\]]*\]$', '', n).strip()
    m = re.search(r'-([A-Za-z0-9][A-Za-z0-9_]{1,30})$', n)
    return m.group(1) if m else None


def titre_du_nom(nom):
    """Clé de titre : ce qui précède l'année (ou SxxEyy), en minuscules, sans ponctuation."""
    t = re.split(r'[ ._(\[-]((?:19|20)\d\d|S\d\d)(?:[ ._)\]-]|$)', nom or '', maxsplit=1)[0]
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9]+', ' ', t.lower())).strip()


def calculer(base, controles):
    eq = {}
    for nom, e in (base.get('equipes') or {}).items():
        eq[nom] = {t['titre']: list(t.get('ecarts') or []) for t in e.get('titres') or []}
    for v in (controles.get('vus') or {}).values():
        if v.get('verdict') not in ('ok', 'ecart'):
            continue
        g, t = equipe_du_nom(v.get('nom')), titre_du_nom(v.get('nom'))
        if not g or not t:
            continue
        cible = next((k for k in eq if k.lower() == g.lower()), g)
        d = eq.setdefault(cible, {})
        d[t] = sorted(set(d.get(t, [])) | set(v.get('ecarts') or [])) if v['verdict'] == 'ecart' else d.get(t, [])
    out = {}
    for nom, titres in eq.items():
        n, avec = len(titres), [(t, l) for t, l in titres.items() if l]
        if avec:
            e = re.sub(r'\s*\(mesuré\)', '', sorted(avec[0][1], key=len)[0]).rstrip('.')
            out[nom] = {'note': 'à vérifier', 'titres_verifies': n,
                        'explication': '%s, sur %s.' % (e, 'un titre' if len(avec) == 1 else '%d titres' % len(avec))}
        elif n >= SEUIL:
            out[nom] = {'note': 'fiable', 'titres_verifies': n, 'explication': '%d titres vérifiés chez toi, tous conformes à leur nom.' % n}
    return out


def main(a):
    if not ({'--simuler', '--appliquer'} & set(a)):
        print(__doc__); return 2
    out = calculer(lire(BASE, {}), lire(CONTROLES, {}))
    for k, v in sorted(out.items(), key=lambda x: (x[1]['note'], -x[1]['titres_verifies'])):
        print('%-12s %-11s %3d  %s' % (k, v['note'], v['titres_verifies'], v['explication']))
    if '--appliquer' in a:
        os.makedirs(os.path.dirname(SORTIE), exist_ok=True)
        tmp = SORTIE + '.tmp'
        json.dump({'genere': time.strftime('%Y-%m-%dT%H:%M:%S'), 'equipes': out}, open(tmp, 'w'), ensure_ascii=False, indent=1)
        os.chmod(tmp, 0o644); os.replace(tmp, SORTIE)
        print('écrit : %s (%d équipes)' % (SORTIE, len(out)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
