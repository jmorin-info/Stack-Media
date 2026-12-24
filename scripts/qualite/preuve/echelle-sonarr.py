#!/usr/bin/env python3
"""Échelle lexicographique pour les profils Sonarr faits à la main (qualite-preuve-20261223).

Recyclarr gère les profils Sonarr 7, 8, 12 (et 9 animé) ; les profils 13 « 2160p Remux/WEB VO (séries récentes) » et 14 « 1080p VO (séries SD,
montée progressive) » ont été créés à la main et ne sont pas synchronisés. Ce script leur recopie les scores des formats personnalisés du
profil géré correspondant (13 <- 7, 14 <- 8 ; leurs qualités et leur seuil de qualité ne changent pas), passe leur score « jusqu'à » à 200000,
et porte à -1 000 000 le format local « Multi-Season Pack (hors Recyclarr) » (-10000 ne suffit plus face aux bonus de la nouvelle échelle) sur
tous les profils où il vaut -10000. À relancer après chaque synchronisation Recyclarr qui change l'échelle (idempotent).

Usage : --simuler | --appliquer | --retour   (copie d'avant : /var/lib/autre-service/sauvegardes/qualite-preuve-20261223/sonarr-profils-avant-echelle.json)"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import qualite_lib as Q          # noqa: E402

SAUVE = '/var/lib/autre-service/sauvegardes/qualite-preuve-20261223/sonarr-profils-avant-echelle.json'
COPIES = {13: 7, 14: 8}
MULTI = 'Multi-Season Pack (hors Recyclarr)'


def plan(S):
    profils = {p['id']: p for p in S('GET', '/qualityprofile')}
    cf = {c['id']: c['name'] for c in S('GET', '/customformat')}
    modifs = []
    for cible, source in COPIES.items():
        if cible not in profils or source not in profils:
            continue
        src = {f['format']: f['score'] for f in profils[source]['formatItems']}
        p = json.loads(json.dumps(profils[cible]))
        n = 0
        for f in p['formatItems']:
            if cf.get(f['format']) == MULTI:
                continue
            if f['format'] in src and f['score'] != src[f['format']]:
                f['score'] = src[f['format']]; n += 1
        if p.get('cutoffFormatScore') != 200000:
            p['cutoffFormatScore'] = 200000; n += 1
        if n:
            modifs.append((p, f'profil {cible} « {p["name"]} » : {n} score(s) recopié(s) du profil {source}'))
    for pid, p0 in profils.items():
        p = next((m[0] for m in modifs if m[0]['id'] == pid), None) or json.loads(json.dumps(p0))
        n = 0
        for f in p['formatItems']:
            if cf.get(f['format']) == MULTI and f['score'] == -10000:
                f['score'] = -1000000; n += 1
        if n:
            if not any(m[0]['id'] == pid for m in modifs):
                modifs.append((p, f'profil {pid} « {p["name"]} » : {MULTI} -10000 -> -1000000'))
            else:
                modifs = [(m[0], m[1] + f' ; {MULTI} -> -1000000') if m[0]['id'] == pid else m for m in modifs]
    return profils, modifs


def principal():
    S = Q.Arr('sonarr')
    if '--retour' in sys.argv:
        avant = json.load(open(SAUVE))
        for p in avant:
            print('retour du profil', p['id'], p['name'])
            if '--appliquer' in sys.argv or '--simuler' not in sys.argv:
                S('PUT', f"/qualityprofile/{p['id']}", p)
        return
    if not any(a in sys.argv for a in ('--simuler', '--appliquer')):
        print(__doc__); sys.exit(2)
    profils, modifs = plan(S)
    for p, txt in modifs:
        print(txt)
    if not modifs:
        print('rien à faire (déjà aligné)')
    if '--appliquer' in sys.argv and modifs:
        if not os.path.exists(SAUVE):
            json.dump([profils[p['id']] for p, _ in modifs], open(SAUVE, 'w'), indent=1)
        for p, _ in modifs:
            S('PUT', f"/qualityprofile/{p['id']}", p)
        print('appliqué ; retour : --retour')


if __name__ == '__main__':
    principal()
