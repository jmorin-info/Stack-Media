#!/usr/bin/env python3
"""series-nouveautes-20261225 (A3) : séparer Blu-ray, WEB-DL et WEBRip dans les profils Sonarr 7, 8, 12, 14 (WEBRip < WEB-DL < Blu-ray,
chacun son rang) et autoriser « Bluray-1080p Remux » dans le profil 14. PRÉPARÉ, NON APPLIQUÉ (simulation chiffrée : seuils dépassés).
Usage : profils-sonarr-a3.py --simuler | --appliquer [--profils 7,8] | --retour <fichier de copie>
  Accord de jmorin du 25/12 : profils 7 et 8 seulement (« oui applique sur les profils 7 et 8 »).
  --appliquer : copie datée des profils (/var/lib/autre-service/sauvegardes/series-a3/), PUT des profils modifiés, relecture et contrôle.
  --retour    : remet les profils de la copie (PUT), contrôle."""
import json, os, sys, time, copy
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
PROFILS = (7, 8, 12, 14)
SAUV = '/var/lib/autre-service/sauvegardes/series-a3'
ORDRE = ('WEBRip', 'WEBDL', 'Bluray')


def separer(p, seuil='bas'):
    """Profil Sonarr -> profil modifié (pur). Chaque groupe « Bluray|WEB <res> » devient trois rangs (WEBRip < WEB-DL < Blu-ray) ;
    profil 14 : « Bluray-1080p Remux » autorisé, au-dessus du Blu-ray 1080p.
    Seuil (cutoff) : 'bas' (appliqué le 25/12) = le rang le plus bas de l'ancien groupe : tout fichier qui atteignait le seuil l'atteint
    encore, donc le RSS de Sonarr ne lance AUCUNE montée de lui-même (hors plafond de nuit) ; le classement sert seulement à ne jamais
    remplacer un Blu-ray par un WEB et à choisir le Blu-ray quand une prise a lieu. 'haut' = le Blu-ray (montées automatiques par le RSS)."""
    q = copy.deepcopy(p)
    items, cutoff = [], q['cutoff']
    for it in q['items']:
        if it.get('items') and it.get('name', '').startswith('Bluray|WEB'):
            membres = sorted(it['items'], key=lambda x: ORDRE.index(next(o for o in ORDRE if x['quality']['name'].startswith(o))))
            for m in membres:
                items.append({'quality': m['quality'], 'items': [], 'allowed': it['allowed']})
            if it.get('id') == cutoff:
                cutoff = membres[-1 if seuil == 'haut' else 0]['quality']['id']
        else:
            items.append(it)
    if q['id'] == 14:
        rem = next(i for i, x in enumerate(items) if not x.get('items') and x['quality']['name'] == 'Bluray-1080p Remux')
        x = items.pop(rem); x['allowed'] = True
        br = next(i for i, y in enumerate(items) if not y.get('items') and y['quality']['name'] == 'Bluray-1080p')
        items.insert(br + 1, x)
    q['items'], q['cutoff'] = items, cutoff
    return q


def rangs(p):
    r = {}
    for i, it in enumerate(p['items']):
        if not it.get('allowed'):
            continue
        for m in (it.get('items') or [it]):
            r[m['quality']['name']] = i
    return r


def main(a):
    s = Q.Arr('sonarr')
    if '--retour' in a:
        copie = json.load(open(a[a.index('--retour') + 1]))
        for p in copie:
            s('PUT', '/qualityprofile/%d' % p['id'], p)
            print('profil %d remis' % p['id'], 'OK' if s('GET', '/qualityprofile/%d' % p['id'])['items'] == p['items'] else 'ÉCART')
        return 0
    ids = tuple(int(x) for x in a[a.index('--profils') + 1].split(',')) if '--profils' in a else PROFILS
    if not set(ids) <= set(PROFILS):
        print('profils hors du périmètre A3 : %s' % sorted(set(ids) - set(PROFILS))); return 2
    avant = [s('GET', '/qualityprofile/%d' % i) for i in ids]
    for p in avant:
        n = separer(p)
        ra, rn = rangs(p), rangs(n)
        print('profil %d « %s » : Blu-ray 1080p %s WEB-DL 1080p ; remux 1080p %s' % (p['id'], p['name'],
              '>' if rn.get('Bluray-1080p', -1) > rn.get('WEBDL-1080p', -1) else '=', 'autorisé' if 'Bluray-1080p Remux' in rn else 'non'))
    if '--appliquer' not in a:
        print('(simulation : aucun profil modifié)'); return 0
    os.makedirs(SAUV, exist_ok=True)
    f = '%s/profils-%s.json' % (SAUV, time.strftime('%Y%m%d-%H%M%S'))
    json.dump(avant, open(f, 'w'), ensure_ascii=False, indent=1)
    for p in avant:
        s('PUT', '/qualityprofile/%d' % p['id'], separer(p))
    print('copie : %s ; retour : python3 -I %s --retour %s' % (f, os.path.abspath(__file__), f))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]) if {'--simuler', '--appliquer', '--retour'} & set(sys.argv) else 2)
