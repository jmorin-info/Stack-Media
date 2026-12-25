#!/usr/bin/env python3
"""series-nouveautes-20261225 (A1, A2) : relevé de qualité PAR SAISON pour la page (« Séries » : agrégat par saison, état de chaque épisode).
Lecture seule de Sonarr (séries, épisodes, fichiers) ; aucune requête d'indexeur.
Sortie : config/demandes/data/qualite/series-releve.json. Usage : series-releve.py --simuler | --appliquer
Repères d'une saison (« reperes », le premier est le principal) :
  Absente             : aucun fichier pour une saison déjà diffusée ;
  Incomplète          : des épisodes diffusés et suivis manquent ;
  En dessous du reste : l'image de la saison est sous le niveau habituel de la série (médiane des saisons) ;
  Mélangée            : des épisodes de niveaux d'image différents dans la même saison.
État d'un épisode : au_niveau (au niveau le plus courant de sa saison), dessous, absent (diffusé, pas de fichier), a_venir."""
import collections, datetime, json, os, re, statistics, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
SORTIE = os.environ.get('SR_SORTIE', Q.RACINE + '/config/demandes/data/qualite/series-releve.json')
SON = ((r'truehd.*atmos|atmos.*truehd', 'TrueHD Atmos', 6), (r'dts[- ]?x', 'DTS:X', 5), (r'truehd', 'TrueHD', 4), (r'dts[- ]?hd ma|dts-hd ma|flac|pcm', 'Sans perte', 4),
       (r'eac3.*atmos|ddp.*atmos', 'DD+ Atmos', 3), (r'eac3|ddp|e-ac-3', 'DD+', 2), (r'dts', 'DTS', 2), (r'ac3|ac-3', 'Dolby Digital', 1), (r'.', 'Autre', 0))


def image(f):
    """-> (rang, libellé) d'un fichier d'épisode : hauteur mesurée d'abord (« Unknown » de Sonarr n'empêche pas de savoir)."""
    q = f['quality']['quality']; mi = f.get('mediaInfo') or {}
    r = str(mi.get('resolution') or '')
    h = int(r.split('x')[-1]) if re.match(r'^\d+x\d+$', r) else (q.get('resolution') or 0)
    dr = mi.get('videoDynamicRangeType') or ''
    rang = Q.tier_fichier(h, q['name'], '8' if 'DV' in dr else 'aucun', 'HDR10' if 'HDR' in dr else 'SDR')
    nom = q['name']
    src = 'Remux' if 'Remux' in nom else 'Blu-ray' if nom.startswith('Bluray') else 'WEB' if nom.startswith('WEB') else 'TV' if nom.startswith(('HDTV', 'SDTV')) else 'DVD' if nom == 'DVD' else ''
    lib = ('%dp' % h if h else 'inconnue') + (' ' + src if src else '') + (' Dolby Vision' if 'DV' in dr else ' HDR' if 'HDR' in dr else '')
    return rang, lib, bool(h)


def son(f):
    mi = f.get('mediaInfo') or {}
    t = ('%s %s' % (mi.get('audioCodec') or '', mi.get('audioAdditionalFeatures') or '')).lower()
    for rx, lib, rang in SON:
        if re.search(rx, t):
            return rang, ('%s %s' % (lib, mi.get('audioChannels') or '')).strip()
    return 0, 'inconnu'


# chantiers-fond-20261225 : le relevé ne lisait que les pistes INTÉGRÉES vues par Sonarr ; il lit aussi les sous-titres français EXTERNES
# posés à côté du fichier (Bazarr, recalage) et les langues ENTENDUES par ecoute-langues.py (pistes « und » écoutées, confiance haute/moyenne).
_DOSSIERS = {}
_ENTENDUES = None
RX_ST_FR = re.compile(r'\.(fr|fre|fra)(\.(sdh|hi|cc))?\.(srt|ass|ssa|sub|sup)$', re.I)


def hote(p):
    return p.replace('/data/trident/series/', '/srv/media/trident/Séries/', 1).replace('/data/library/', '/srv/media/library/', 1)


def st_fr_externe(chemin, lister=None):
    """Un sous-titre français complet (pas « forced ») posé à côté du fichier : « <nom de la vidéo>.fr.srt » et variantes."""
    h = hote(chemin or '')
    d, base = os.path.dirname(h), os.path.splitext(os.path.basename(h))[0]
    if d not in _DOSSIERS:
        try:
            _DOSSIERS[d] = (lister or os.listdir)(d)
        except OSError:
            _DOSSIERS[d] = []
    return any(x.startswith(base + '.') and RX_ST_FR.search(x) and 'forced' not in x.lower() for x in _DOSSIERS[d])


def entendues(chemin):
    global _ENTENDUES
    if _ENTENDUES is None:
        try:
            sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            import langues_entendues as LE
            _ENTENDUES = (json.load(open(LE.ETAT)) or {}).get('fichiers') or {}
        except Exception:
            _ENTENDUES = {}
    e = _ENTENDUES.get(chemin) or {}
    return sorted({x.get('langue') for x in e.get('pistes') or [] if x.get('confiance') in ('haute', 'moyenne') and x.get('langue')})


def episode(e, f, aujourd):
    if not f:
        return {'e': e['episodeNumber'], 'etat': 'a_venir' if (e.get('airDateUtc') or '9')[:10] >= aujourd else ('absent' if e.get('monitored', True) else 'absent_non_suivi')}
    ri, li, mesure = image(f); rs, ls = son(f); mi = f.get('mediaInfo') or {}
    return {'e': e['episodeNumber'], 'etat': 'present', 'rang': ri, 'image': li, 'image_mesuree': mesure, 'son': ls, 'rang_son': rs,
            'langues': sorted((Q.codes_fichier(mi.get('audioLanguages')) - {'und', ''}) | set(entendues(f.get('path')))),
            'langues_entendues': entendues(f.get('path')),
            'st_fr': 'fre' in Q.codes_fichier(mi.get('subtitles')) or st_fr_externe(f.get('path')),
            'st_fr_externe': st_fr_externe(f.get('path')), 'taille_go': round(f.get('size', 0) / 1e9, 2)}


def saison(num, eps, aujourd):
    pres = [x for x in eps if 'rang' in x]
    out = {'saison': num, 'episodes': eps, 'nb': len(eps), 'presents': len(pres),
           'absents': sum(1 for x in eps if x['etat'] == 'absent'), 'a_venir': sum(1 for x in eps if x['etat'] == 'a_venir')}
    if not pres:
        out.update(image=None, son=None, langues=[], reperes=['Absente'] if out['absents'] else [], rang=None)
        return out
    courant = collections.Counter(x['rang'] for x in pres).most_common(1)[0][0]
    for x in pres:
        x['etat'] = 'au_niveau' if x['rang'] >= courant else 'dessous'
    lib = collections.Counter(x['image'] for x in pres if x['rang'] == courant).most_common(1)[0][0]
    out.update(rang=courant, image=lib, image_pire=min(pres, key=lambda x: x['rang'])['image'],
               son=collections.Counter(x['son'] for x in pres).most_common(1)[0][0],
               langues=sorted(set.intersection(*[set(x['langues']) for x in pres])) if pres else [],
               langues_partielles=sorted(set().union(*[set(x['langues']) for x in pres]) - set.intersection(*[set(x['langues']) for x in pres])),
               st_fr=sum(1 for x in pres if x['st_fr']), inconnue=sum(1 for x in pres if not x['image_mesuree']),
               dessous=sum(1 for x in pres if x['etat'] == 'dessous'))
    rep = []
    if out['absents']:
        rep.append('Incomplète')
    if out['dessous']:
        rep.append('Mélangée')
    out['reperes'] = rep
    return out


def serie(s, eps, fichiers, aujourd):
    par = collections.defaultdict(list)
    for e in sorted(eps, key=lambda e: (e['seasonNumber'], e['episodeNumber'])):
        if e['seasonNumber'] > 0:
            par[e['seasonNumber']].append(episode(e, fichiers.get(e.get('episodeFileId')), aujourd))
    ss = [saison(n, l, aujourd) for n, l in sorted(par.items())]
    rangs = [x['rang'] for x in ss if x['rang'] is not None]
    if len(rangs) >= 2:
        med = statistics.median_low(rangs)
        for x in ss:
            if x['rang'] is not None and x['rang'] < med:
                x['reperes'].insert(1 if 'Incomplète' in x['reperes'] else 0, 'En dessous du reste')
    for x in ss:
        x['repere'] = x['reperes'][0] if x['reperes'] else None
    return {'id': s['id'], 'tvdb': s.get('tvdbId'), 'titre': s['title'], 'annee': s.get('year'), 'saisons': ss}


def calculer(sonarr, maintenant=None):
    aujourd = (maintenant or datetime.datetime.now(datetime.timezone.utc)).strftime('%Y-%m-%d')
    out = {'genere': time.strftime('%Y-%m-%dT%H:%M:%S'), 'reperes': ['Absente', 'Incomplète', 'En dessous du reste', 'Mélangée'],
           'etats_episode': ['au_niveau', 'dessous', 'absent', 'absent_non_suivi', 'a_venir'], 'series': {}}
    for s in sonarr('GET', '/series'):
        eps = sonarr('GET', '/episode?seriesId=%d' % s['id']) or []
        fs = {f['id']: f for f in sonarr('GET', '/episodefile?seriesId=%d' % s['id']) or []}
        out['series'][str(s['id'])] = serie(s, eps, fs, aujourd)
    return out


def main(a):
    if not ({'--simuler', '--appliquer'} & set(a)):
        print(__doc__); return 2
    out = calculer(Q.Arr('sonarr'))
    c = collections.Counter(x['repere'] for s in out['series'].values() for x in s['saisons'])
    print('%d séries, %d saisons ; repères : %s' % (len(out['series']), sum(c.values()), dict(c)))
    if '--appliquer' in a:
        os.makedirs(os.path.dirname(SORTIE), exist_ok=True)
        tmp = SORTIE + '.tmp'
        json.dump(out, open(tmp, 'w'), ensure_ascii=False, separators=(',', ':'))
        os.chmod(tmp, 0o644); os.replace(tmp, SORTIE)
        print('écrit : %s (%d Ko)' % (SORTIE, os.path.getsize(SORTIE) // 1024))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
