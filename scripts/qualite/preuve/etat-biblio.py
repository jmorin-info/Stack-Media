#!/usr/bin/env python3
"""État de toute la bibliothèque face à « la meilleure version » (qualite-preuve-20261223), SANS aucune recherche d'indexeur.

Chaque film est rangé dans une classe :
  prouvé au mieux      épreuve de bout en bout (epreuve.py) de moins de 30 jours : rien de meilleur en cache
  sommet absolu        rien ne peut exister au-dessus : remux 2160p Dolby Vision FEL MESURÉ + son TrueHD Atmos / DTS:X + langue conforme
  présumé au mieux     audit hebdomadaire « à jour » (meilleure version disponible déjà là) et fichier inchangé depuis
  plafonné (cache)     audit : des versions meilleures existent mais aucune n'est en cache chez le débrideur
  améliorable connu    audit : une version meilleure en cache est connue (« meilleure » ou « gain de langue ») : file des remplacements
  inconnu              jamais examiné par l'audit (ou fichier changé depuis)
Séries : pas d'audit par saison ; seules les saisons éprouvées sont classées, le reste « inconnu » (compté en saisons).

Usage : python3 -I etat-biblio.py --simuler   (affiche, écrit config/qualite/preuve/biblio-etat.{json,md} ; lecture seule de Radarr, Sonarr, etat.db)"""
import collections, json, os, sqlite3, sys, time
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
import qualite_lib as Q   # noqa: E402
sys.path.insert(0, ICI)
from epreuve import etat_cache   # noqa: E402

SORTIE = '/srv/media-stack/config/qualite/preuve'
# revue-semaine-20261224 : le rythme n'est plus « 5 / 7 jours » (revue du 18/12) mais celui de la décision D1 du 24/12 :
# qualite_lib.rythme()['par_nuit'] (3) remplacements par nuit, soit 21 sur 7 jours (même valeur que --max-remplacements de media-qualite-audit).
PLAFOND_SEMAINE = 7 * int(Q.rythme().get('par_nuit', 3))


def epreuves():
    try:
        c = sqlite3.connect(f'file:{SORTIE}/verite.db?mode=ro', uri=True, timeout=10)
        r = c.execute("SELECT cle, verdict FROM epreuve e WHERE date = (SELECT max(date) FROM epreuve WHERE cle = e.cle) AND date >= date('now','-30 days')").fetchall()
        c.close()
        return dict(r)
    except sqlite3.Error:
        return {}


def principal():
    if '--simuler' not in sys.argv:
        print(__doc__); sys.exit(2)
    R, S = Q.Arr('radarr'), Q.Arr('sonarr')
    db = Q.base()
    audit = {r[0]: r for r in db.execute('SELECT film_id, derniere_recherche, rang_actuel, meilleur, verdict FROM audit')}
    ep = epreuves()
    classes, exemples = collections.Counter(), collections.defaultdict(list)
    for m in R('GET', '/movie'):
        if not m.get('hasFile'):
            continue
        e = etat_cache(db, m)
        if not e:
            continue
        cle = f"film:{m['id']}"
        a = audit.get(m['id'])
        v = ep.get(cle, '')
        if v.startswith('au mieux'):
            k = 'prouvé au mieux'
        elif v.startswith('améliorable'):
            k = 'améliorable connu'
        elif e['tier'] >= 100 and e['audio'] >= 5 and Q.code_langue((m.get('originalLanguage') or {}).get('name')) in (e.get('langues') or set()):
            k = 'sommet absolu'
        elif a and abs((a[2] or 0) - (e['tier'] + e['audio'] / 10)) < 0.01:   # rang_actuel = tier + audio / 10 (qualite-audit.py)
            k = {'a jour': 'présumé au mieux', 'aucune meilleure en cache': 'plafonné (cache)'}.get(a[4], 'améliorable connu')
        else:
            k = 'inconnu'
        classes[k] += 1
        if len(exemples[k]) < 5:
            exemples[k].append(f"{m['title']} ({m.get('year')})")
    saisons = collections.Counter()
    for s in S('GET', '/series'):
        for sn in s.get('seasons', []):
            if sn['seasonNumber'] < 1 or not (sn.get('statistics') or {}).get('episodeFileCount'):
                continue
            v = ep.get(f"serie:{s['id']}:{sn['seasonNumber']}", '')
            saisons['prouvé au mieux' if v.startswith('au mieux') else 'améliorable connu' if v.startswith('améliorable') else 'inconnu'] += 1
    total = sum(classes.values())
    ameliorable = classes['améliorable connu']
    res = {'date': Q.horodatage(), 'films': dict(classes), 'films_total': total, 'saisons': dict(saisons), 'exemples': exemples,
           'semaines_au_plafond': round(ameliorable / PLAFOND_SEMAINE, 1)}
    os.makedirs(SORTIE, exist_ok=True)
    json.dump(res, open(SORTIE + '/biblio-etat.json', 'w'), ensure_ascii=False, indent=1)
    ordre = ('prouvé au mieux', 'sommet absolu', 'présumé au mieux', 'plafonné (cache)', 'améliorable connu', 'inconnu')
    md = [f'# État de la bibliothèque ({res["date"]}) : {total} films avec fichier', '', '| classe | films | exemples |', '|---|---|---|']
    md += [f'| {k} | {classes[k]} | {", ".join(exemples[k][:3])} |' for k in ordre]
    md += ['', f'Saisons de séries : {dict(saisons)}', '',
           f'Au rythme du plafond ({PLAFOND_SEMAINE} remplacements / 7 jours), les {ameliorable} films améliorables connus demandent environ '
           f'{res["semaines_au_plafond"]} semaines.']
    open(SORTIE + '/biblio-etat.md', 'w').write('\n'.join(md) + '\n')
    print('\n'.join(md))


if __name__ == '__main__':
    principal()
