# -*- coding: utf-8 -*-
"""dates_lib : fonctions PURES de la veille des dates de sortie (chantier ia-autour-20261225, dates). Aucun réseau, aucun fichier.

  - epoch d'un jour (midi UTC : le même jour à Paris et aux États-Unis) : toute date écrite pour la page est un NOMBRE ;
  - règle d'estimation « salle -> vidéo » MESURÉE sur les films de la médiathèque (dates de Radarr), avec son intervalle et son essai rejoué ;
  - niveau de confiance d'une date d'après ses sources (deux sources indépendantes d'accord, une seule, estimée, constatée) ;
  - dates de remplissage (1er janvier, 31 décembre) ;
  - changements de date entre deux passages (repoussé, avancé, annoncé, retiré) ;
  - lecture d'une fiche de la seconde source des séries et d'une réponse de la seconde source des films.
Contrat des champs : plan/ia-autour-20261225/dates/CONTRAT.md."""
import datetime, statistics

MOIS = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
PAYS = {'US': 'États-Unis', 'FR': 'France', 'GB': 'Royaume-Uni', 'NZ': 'Nouvelle-Zélande', 'AU': 'Australie', 'CA': 'Canada', 'DE': 'Allemagne',
        'JP': 'Japon', 'KR': 'Corée du Sud', 'IT': 'Italie', 'ES': 'Espagne', 'NL': 'Pays-Bas', 'BE': 'Belgique', 'IE': 'Irlande', 'BR': 'Brésil',
        'MX': 'Mexique', 'CN': 'Chine', 'IN': 'Inde', 'SE': 'Suède', 'DK': 'Danemark', 'NO': 'Norvège', 'CH': 'Suisse'}
TERRITOIRES_US = {'AS', 'GU', 'MP', 'PR', 'UM', 'VI'}
# marchés où une sortie vidéo donne vraiment une version de bonne qualité (même liste que la page) : ailleurs le pays est dit « mineur »
MARCHES = {'US', 'GB', 'CA', 'AU', 'DE', 'FR', 'NL', 'IT', 'ES', 'JP', 'KR', 'BE', 'NZ', 'IE'}
# sources d'une même ORIGINE : Radarr tient ses dates de la même base de films que le portail ; leur accord ne fait pas « deux sources »
ORIGINE = {'base-films': 'base-films', 'radarr': 'base-films', 'sonarr': 'base-series', 'tvmaze': 'tvmaze', 'wikidata': 'wikidata'}
FAMILLES = {'Disney': ('walt disney', 'marvel', 'pixar', 'lucasfilm', '20th century', 'searchlight'),
            'Universal': ('universal', 'illumination', 'dreamworks', 'focus features', 'blumhouse', 'working title'),
            'Warner': ('warner', 'new line', 'legendary'), 'Paramount': ('paramount', 'skydance'),
            'Sony': ('columbia', 'sony', 'tristar', 'screen gems'), 'Lionsgate': ('lionsgate', 'summit')}
DEPUIS = 2021            # fenêtres d'exploitation d'après 2020 : les films d'avant ne disent rien du délai d'aujourd'hui
DIRECT_JOURS = 7         # salle et vidéo à 7 jours ou moins : sortie directe en vidéo, hors de la règle
ECART_MAX = 200
SEGMENT_MIN = 8          # une famille de studios n'a sa propre règle qu'à partir de 8 films mesurés
RESTANTS_MIN = 5
TOLERANCE_JOURS = 1      # deux sources « d'accord » : à un jour près (fuseaux horaires)


def jour(v):
    try:
        return datetime.date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def ep(d):
    """Jour (date ou AAAA-MM-JJ) -> epoch de midi UTC (entier), ou None."""
    d = d if isinstance(d, datetime.date) else jour(d)
    return int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=datetime.timezone.utc).timestamp()) if d else None


def de_ep(t):
    """Epoch -> jour (UTC), ou None."""
    try:
        return datetime.datetime.fromtimestamp(int(t), datetime.timezone.utc).date() if t is not None else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def date_fr(d, auj=None):
    d = d if isinstance(d, datetime.date) else jour(d)
    if not d:
        return ''
    a = auj or datetime.date.today()
    return '%s %s' % ('1er' if d.day == 1 else d.day, MOIS[d.month]) + (' %d' % d.year if d.year != a.year else '')


def remplissage(d):
    """1er janvier ou 31 décembre : souvent une date posée faute de mieux."""
    d = d if isinstance(d, datetime.date) else jour(d)
    return bool(d) and (d.month, d.day) in ((1, 1), (12, 31))


def famille(studio):
    s = (studio or '').lower()
    for nom, motifs in FAMILLES.items():
        if any(m in s for m in motifs):
            return nom
    return 'autre'


def centile(l, x):
    l = sorted(l)
    return l[min(len(l) - 1, max(0, round(x * (len(l) - 1))))]


def resume(l):
    return {'n': len(l), 'mediane': int(statistics.median(l)), 'p10': centile(l, .1), 'p90': centile(l, .9), 'ecarts': sorted(l)} if l else None


# ------------------------------------------------------------------------------------------------ règle mesurée
def regle(films, auj=None, depuis=DEPUIS):
    """Règle « salle -> vidéo » mesurée sur les films de Radarr (inCinemas, digitalRelease, physicalRelease) sortis en salle depuis `depuis`.
    -> {depuis, n, directs, global, familles{nom: résumé}, physique, num_vers_physique, rejoue{...}}. Un résumé = {n, mediane, p10, p90, ecarts}."""
    a = auj or datetime.date.today()
    lignes, directs, phys, num_phys = [], 0, [], []
    for f in films or []:
        c, n, p = jour(f.get('inCinemas')), jour(f.get('digitalRelease')), jour(f.get('physicalRelease'))
        if not c or c.year < depuis or c >= a:
            continue
        if n and n < a:
            e = (n - c).days
            if e <= DIRECT_JOURS:
                directs += 1
            elif e <= ECART_MAX:
                lignes.append((e, famille(f.get('studio'))))
                if p and -30 <= (p - n).days <= ECART_MAX:
                    num_phys.append((p - n).days)
        if p and p < a and DIRECT_JOURS < (p - c).days <= 2 * ECART_MAX:
            phys.append((p - c).days)
    tous = [e for e, _ in lignes]
    fam = {}
    for nom in sorted({x for _, x in lignes}):
        l = [e for e, x in lignes if x == nom]
        if len(l) >= SEGMENT_MIN and nom != 'autre':
            fam[nom] = resume(l)
    r = {'depuis': depuis, 'n': len(tous), 'directs': directs, 'global': resume(tous), 'familles': fam,
         'physique': resume(phys), 'num_vers_physique': resume(num_phys)}
    r['rejoue'] = rejouer(lignes)
    return r


def rejouer(lignes):
    """Essai rejoué sur le passé : chaque film est estimé avec la règle calculée SANS lui. Compare la règle mesurée à « salle + 60 jours »."""
    if len(lignes) < 10:
        return None

    def bilan(err):
        return {'erreur_mediane_jours': int(statistics.median(err)), 'a_14_jours_pct': round(100 * sum(e <= 14 for e in err) / len(err)),
                'a_30_jours_pct': round(100 * sum(e <= 30 for e in err) / len(err))}
    err, err60, dans = [], [], 0
    for i, (e, f) in enumerate(lignes):
        autres = lignes[:i] + lignes[i + 1:]
        seg = [x for x, g in autres if g == f]
        seg = seg if (len(seg) >= SEGMENT_MIN and f != 'autre') else [x for x, _ in autres]
        err.append(abs(e - statistics.median(seg))); err60.append(abs(e - 60))
        dans += centile(seg, .1) <= e <= centile(seg, .9)
    return {'n': len(lignes), 'regle_mesuree': bilan(err), 'salle_plus_60': bilan(err60), 'dans_la_fourchette_pct': round(100 * dans / len(lignes))}


def estimer(base, fam, r, auj=None):
    """Date de vidéo estimée d'un film sorti (ou à sortir) en salle le `base`. Tient compte du temps déjà écoulé : seuls comptent les films
    mesurés qui n'étaient pas encore en vidéo après autant de jours. -> {t, t_min, t_max, n, segment, mediane_jours} ou None (délai dépassé
    ou trop peu de mesures : on ne sait pas, on ne dit rien)."""
    a = auj or datetime.date.today()
    base = base if isinstance(base, datetime.date) else jour(base)
    if not base or not r or not r.get('global'):
        return None
    ecoule = (a - base).days
    for nom, seg in ((fam, (r.get('familles') or {}).get(fam)), ('tous', r['global'])):
        if not seg:
            continue
        restants = [e for e in seg['ecarts'] if e > ecoule]
        if len(restants) >= RESTANTS_MIN:
            med = int(statistics.median(restants))
            j = lambda n: base + datetime.timedelta(days=n)
            return {'t': ep(j(med)), 't_min': ep(max(j(centile(restants, .1)), a)), 't_max': ep(j(centile(restants, .9))),
                    'n': len(restants), 'segment': nom, 'mediane_jours': med}
    return None


# ------------------------------------------------------------------------------------------------ confiance
def confiance(avis):
    """avis = [(source, jour)] pour UNE date (un type, une zone). -> (jour retenu, {confiance, sources[], desaccord, ecart_jours}).
    « confirmee » : deux sources d'origines différentes d'accord à un jour près ; sinon « une_source ». La date retenue est celle de la
    première source de la liste (ordre de préférence de l'appelant)."""
    avis = [(s, d if isinstance(d, datetime.date) else jour(d)) for s, d in avis or []]
    avis = [(s, d) for s, d in avis if d]
    if not avis:
        return None, None
    s0, d0 = avis[0]
    accord = [s for s, d in avis if abs((d - d0).days) <= TOLERANCE_JOURS]
    contre = [(s, d) for s, d in avis if abs((d - d0).days) > TOLERANCE_JOURS]
    origines = {ORIGINE.get(s, s) for s in accord}
    return d0, {'confiance': 'confirmee' if len(origines) >= 2 else 'une_source', 'sources': accord,
                'desaccord': [{'source': s, 't': ep(d), 'jours': (d - d0).days} for s, d in contre] or None}


def dates_film(par_pays, radarr=None, autre=None):
    """Toutes les dates d'un film, par type et par zone. par_pays = {pays: {type: [AAAA-MM-JJ]}} (base de films) ; radarr = film Radarr ;
    autre = {(type, zone): jour} d'une seconde source indépendante. -> [{type, zone, pays, pays_nom, t, confiance, sources, desaccord,
    douteuse, pays_mineur}] triée par date. Zones : monde (première date, territoires rattachés aux États-Unis écartés), us, fr."""
    par_pays, autre = par_pays or {}, autre or {}
    rd = {'salle': jour((radarr or {}).get('inCinemas')), 'numerique': jour((radarr or {}).get('digitalRelease')),
          'physique': jour((radarr or {}).get('physicalRelease'))}
    out = []
    for typ in ('salle', 'numerique', 'physique', 'tv'):
        cand = sorted((jour(d), p) for p, ty in par_pays.items() if p not in TERRITOIRES_US for d in ty.get(typ) or [] if jour(d))
        zones = {'monde': cand[0] if cand else None}
        for z, code in (('us', 'US'), ('fr', 'FR')):
            l = [c for c in cand if c[1] == code]
            zones[z] = l[0] if l else None
        for z, c in zones.items():
            avis = [('base-films', c[0])] if c else []
            if z == 'monde' and rd.get(typ):
                avis.append(('radarr', rd[typ]))
            if autre.get((typ, z)):
                avis.append(('wikidata', autre[(typ, z)]))
            d, conf = confiance(avis)
            if not d:
                continue
            pays = c[1] if c else None
            x = dict({'type': typ, 'zone': z, 'pays': pays, 'pays_nom': PAYS.get(pays, pays) if pays else None, 't': ep(d)}, **conf)
            x['douteuse'] = remplissage(d) and conf['confiance'] != 'confirmee'
            x['pays_mineur'] = bool(z == 'monde' and typ in ('numerique', 'physique') and pays and pays not in MARCHES)
            out.append(x)
    out.sort(key=lambda x: (x['t'], x['type'], x['zone']))
    return out


def video(dates, radarr, r, auj=None, constat=None):
    """LA date en vidéo d'un film (une seule, pour la fiche et le calendrier) : première sortie numérique ou physique dans le monde quand
    elle est annoncée (dates douteuses écartées) ; sinon estimée par la règle mesurée, avec sa fourchette ; sinon inconnue.
    constat = epoch de la première parution réellement vue par la veille (ou None). -> dict (voir CONTRAT.md)."""
    a = auj or datetime.date.today()
    ann = [x for x in dates if x['zone'] == 'monde' and x['type'] in ('numerique', 'physique') and not x['douteuse']]
    salles = [x for x in dates if x['type'] == 'salle' and not x['douteuse']]
    premiere = min((x['t'] for x in salles), default=None)
    if premiere is not None:                       # une « vidéo » plus de 30 jours avant la salle : date d'une autre édition, écartée
        ann = [x for x in ann if x['t'] >= premiere - 30 * 86400]
    if ann:
        x = min(ann, key=lambda x: x['t'])
        d = de_ep(x['t'])
        niveau = 'constatee' if (constat and d <= a) else x['confiance']
        return {'t': x['t'], 'type': x['type'], 'pays': x['pays'], 'pays_nom': x['pays_nom'], 'confiance': niveau, 'estimee': False,
                't_min': None, 't_max': None, 'sources': x['sources'], 'pays_mineur': x['pays_mineur'], 't_constat': constat,
                'passee': d <= a, 'libelle': ('En vidéo depuis le %s' if d <= a else 'En vidéo le %s') % date_fr(d, a)}
    if constat:
        return {'t': int(constat), 'type': 'numerique', 'pays': None, 'pays_nom': None, 'confiance': 'constatee', 'estimee': False, 't_min': None,
                't_max': None, 'sources': ['constat'], 'pays_mineur': False, 't_constat': int(constat), 'passee': True,
                'libelle': 'Paru en vidéo (vu le %s), sans date annoncée' % date_fr(de_ep(constat), a)}
    us = [x for x in salles if x['zone'] == 'us']
    base = min(us or [x for x in salles if x['zone'] == 'monde'] or salles, key=lambda x: x['t'], default=None)
    e = estimer(de_ep(base['t']), famille((radarr or {}).get('studio')), r, a) if base else None
    if not e:
        return {'t': None, 'type': None, 'pays': None, 'pays_nom': None, 'confiance': 'inconnue', 'estimee': False, 't_min': None, 't_max': None,
                'sources': [], 'pays_mineur': False, 't_constat': None, 'passee': False,
                'libelle': 'Sortie en vidéo pas encore annoncée' + ('' if base else ' (pas de date de salle non plus)')}
    ou = 'aux États-Unis' if base['zone'] == 'us' else ('en France' if base['zone'] == 'fr' else 'dans le monde')
    return {'t': e['t'], 'type': 'numerique', 'pays': None, 'pays_nom': None, 'confiance': 'estimee', 'estimee': True, 't_min': e['t_min'],
            't_max': e['t_max'], 'sources': [], 'pays_mineur': False, 't_constat': None, 'passee': False,
            'base': {'t': base['t'], 'zone': base['zone']}, 'regle': {'segment': e['segment'], 'n': e['n'], 'mediane_jours': e['mediane_jours']},
            'libelle': 'En vidéo vers le %s (date estimée, entre le %s et le %s)' % (date_fr(de_ep(e['t']), a), date_fr(de_ep(e['t_min']), a),
                                                                                     date_fr(de_ep(e['t_max']), a)),
            'explication': 'Aucune date annoncée. Estimation : %d jours après la sortie en salle %s, délai médian mesuré sur %d films de ta '
                           'médiathèque sortis depuis %d.' % (e['mediane_jours'], ou, e['n'], r.get('depuis') or DEPUIS)}


# ------------------------------------------------------------------------------------------------ changements de date
def cles_suivies(dates, vid=None):
    """{« type|zone »: epoch} des dates dont on suit les changements (les dates estimées ne sont pas suivies : elles bougent seules)."""
    out = {'%s|%s' % (x['type'], x['zone']): x['t'] for x in dates if x['type'] in ('salle', 'numerique', 'physique')}
    return out


def changements(avant, apres, cle, maintenant, auj=None, titre=None):
    """Compare deux relevés {champ: epoch} d'un même titre. -> liste de changements. Un champ jamais vu (avant None pour TOUT le titre) n'est
    pas un changement : c'est le premier relevé. Les dates anciennes (avant et après à plus de 30 jours dans le passé) sont ignorées."""
    if avant is None:
        return []
    a = auj or datetime.date.today()
    lim = ep(a) - 30 * 86400
    LIB = {'salle': 'Sortie en salle', 'numerique': 'Sortie numérique', 'physique': 'Sortie en Blu-ray', 'prochain': 'Prochain épisode',
           'saison': 'Début de la saison'}
    OU = {'monde': '', 'us': ' aux États-Unis', 'fr': ' en France'}
    out = []
    for champ in sorted(set(avant) | set(apres)):
        x, y = avant.get(champ), apres.get(champ)
        if x == y or max(x or 0, y or 0) < lim:
            continue
        if x is not None and y is not None and abs(y - x) < 86400:
            continue
        typ, zone = (champ.split('|') + [''])[:2]
        quoi = LIB.get(typ, typ) + OU.get(zone, '')
        masc = typ in ('prochain', 'saison')              # « Prochain épisode repoussé », « Sortie numérique repoussée »
        acc = '' if masc else 'e'
        if x is None:
            sens, lib = 'annonce', '%s annoncé%s : le %s' % (quoi, acc, date_fr(de_ep(y), a))
        elif y is None:
            sens, lib = 'retire', '%s : la date du %s a été retirée' % (quoi, date_fr(de_ep(x), a))
        else:
            sens = 'repousse' if y > x else 'avance'
            lib = '%s %s%s au %s (au lieu du %s)' % (quoi, 'repoussé' if y > x else 'avancé', acc, date_fr(de_ep(y), a), date_fr(de_ep(x), a))
        out.append({'t_constat': int(maintenant), 'cle': cle, 'titre': titre, 'champ': champ, 'avant': x, 'apres': y, 'sens': sens,
                    'jours': round((y - x) / 86400) if x is not None and y is not None else None, 'libelle': lib})
    return out


def repousse(chg, maintenant, jours=45):
    """Le changement à dire sur la carte (« Repoussé au… ») : le plus récent report ou avancée de moins de `jours` jours, la vidéo d'abord."""
    l = [c for c in chg or [] if c.get('sens') in ('repousse', 'avance') and maintenant - c['t_constat'] <= jours * 86400]
    if not l:
        return None
    rang = lambda c: (0 if c['champ'].split('|')[0] in ('numerique', 'physique') else 1, {'monde': 0, 'us': 1, 'fr': 2}.get(c['champ'].split('|')[-1], 3), -c['t_constat'])
    c = min(l, key=rang)
    a = de_ep(maintenant)
    court = '%s au %s' % ('Repoussé' if c['sens'] == 'repousse' else 'Avancé', date_fr(de_ep(c['apres']), a))
    return {'sens': c['sens'], 'champ': c['champ'], 'avant': c['avant'], 'apres': c['apres'], 'jours': c['jours'], 't_constat': c['t_constat'],
            'libelle': court, 'detail': c['libelle']}


# ------------------------------------------------------------------------------------------------ séries
def instant(v):
    """Horodatage ISO (avec fuseau ou Z) -> epoch entier, ou None."""
    try:
        d = datetime.datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return int((d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)).timestamp())
    except (TypeError, ValueError):
        return None


def lire_tvmaze(x):
    """Fiche d'une série de la seconde source (avec prochain et dernier épisode) -> {id, statut, prochain{t, s, e}|None, dernier{t, s, e}|None}."""
    def epi(e):
        t = instant((e or {}).get('airstamp')) or ep((e or {}).get('airdate'))
        return {'t': t, 's': e.get('season'), 'e': e.get('number')} if e and t else None
    emb = (x or {}).get('_embedded') or {}
    return {'id': (x or {}).get('id'), 'statut': (x or {}).get('status'), 'prochain': epi(emb.get('nextepisode')), 'dernier': epi(emb.get('previousepisode'))}


STATUT_FR = {'continuing': 'en cours', 'upcoming': 'à venir', 'ended': 'terminée', 'deleted': 'retirée',
             'Running': 'en cours', 'Ended': 'terminée', 'To Be Determined': 'suite incertaine', 'In Development': 'en préparation'}


def serie(s, tv=None, auj=None):
    """Fiche d'une série de Sonarr (+ fiche de la seconde source) -> {statut, statut_libelle, statut_source2, saisons_connues, derniere_saison,
    prochain{t, s, confiance, sources, desaccord}|None, saison_a_venir{s, t}|None, statuts_d_accord}."""
    a = auj or datetime.date.today()
    saisons = [x for x in s.get('seasons') or [] if x.get('seasonNumber')]
    connues = [x['seasonNumber'] for x in saisons if (x.get('statistics') or {}).get('totalEpisodeCount')]
    t1 = instant(s.get('nextAiring'))
    s_next = next((x['seasonNumber'] for x in saisons if (x.get('statistics') or {}).get('nextAiring') == s.get('nextAiring')), None) if t1 else None
    tvp = (tv or {}).get('prochain') or {}
    t2 = tvp.get('t')
    proch = None
    if t1 or t2:
        _, conf = confiance(([('sonarr', de_ep(t1))] if t1 else []) + ([('tvmaze', de_ep(t2))] if t2 else []))
        meme = bool(t1 and t2 and abs(t1 - t2) <= 2 * 86400)
        proch = dict({'t': t1 or t2, 's': s_next if t1 else tvp.get('s'), 'e': tvp.get('e') if (meme or not t1) else None}, **conf)
    # saison à venir : diffusion future connue de Sonarr, ou (dates des épisodes fournies par l'appelant dans s['_saisons']) début dans le
    # futur, ou saison sans aucune date placée après la dernière saison diffusée. Une vieille saison absente n'est PAS « à venir ».
    avenir, dates_s = None, s.get('_saisons') or {}
    maintenant = ep(a)
    diffusees = [x['seasonNumber'] for x in saisons if (x.get('statistics') or {}).get('previousAiring') or (x.get('statistics') or {}).get('episodeFileCount')
                 or ((dates_s.get(str(x['seasonNumber'])) or {}).get('debut') or maintenant) < maintenant]
    for x in sorted(saisons, key=lambda x: x['seasonNumber']):
        st, n = x.get('statistics') or {}, x['seasonNumber']
        if st.get('episodeFileCount') or st.get('previousAiring'):
            continue
        ds = dates_s.get(str(n))
        if st.get('nextAiring'):
            avenir = {'s': n, 't': instant(st['nextAiring'])}
        elif ds and ds.get('debut') and ds['debut'] >= maintenant:
            avenir = {'s': n, 't': int(ds['debut'])}
        elif ds and not ds.get('debut') and st.get('totalEpisodeCount') and n > max(diffusees or [0]):
            avenir = {'s': n, 't': None}
        if avenir:
            break
    st2 = (tv or {}).get('statut')
    en_cours = lambda v: v in ('continuing', 'upcoming', 'Running', 'In Development', 'To Be Determined')
    return {'statut': s.get('status'), 'statut_libelle': STATUT_FR.get(s.get('status'), s.get('status')), 'statut_source2': st2,
            'statut_source2_libelle': STATUT_FR.get(st2, st2) if st2 else None,
            'statuts_d_accord': None if not st2 else en_cours(s.get('status')) == en_cours(st2),
            'saisons_connues': len(connues), 'derniere_saison': max(connues) if connues else None, 'prochain': proch, 'saison_a_venir': avenir}


# ------------------------------------------------------------------------------------------------ « vient d'être annoncé »
def suites_connues(collections, annee):
    """{clé « saga-<id> »: {nom, films{tmdb: {titre, annee, statut}}}} : films PAS possédés, à venir (année courante ou plus, ou sans année),
    des sagas dont au moins un film est possédé (collections de Radarr, sans aucune requête)."""
    out = {}
    for c in collections or []:
        ms = c.get('movies') or []
        if not any(m.get('isExisting') for m in ms):
            continue
        f = {str(m['tmdbId']): {'titre': m.get('title'), 'annee': m.get('year') or None, 'statut': m.get('status')}
             for m in ms if m.get('tmdbId') and not m.get('isExisting') and not m.get('isExcluded') and (not m.get('year') or m['year'] >= annee)}
        if f:
            out['saga-%s' % c.get('tmdbId')] = {'nom': c.get('title'), 'films': f}
    return out


def annonces(avant, apres_sagas, apres_series, maintenant):
    """Compare l'état connu (avant = {sagas, series} ou None) à l'état relevé. -> liste d'annonces {t_constat, sorte, cle, titre, libelle, ...}.
    Premier passage (avant None) : rien n'est « annoncé », tout est seulement noté. Rien n'est demandé : ce sont des propositions."""
    if not avant:
        return []
    out = []
    for cle, s in apres_sagas.items():
        connus = ((avant.get('sagas') or {}).get(cle) or {}).get('films')
        for tmdb, f in s['films'].items():
            if connus is None or tmdb not in connus:
                out.append({'t_constat': int(maintenant), 'sorte': 'suite', 'cle': 'film-%s' % tmdb, 'genre': 'movie', 'tmdb': int(tmdb),
                            'titre': f['titre'], 'saga': s['nom'], 'annee': f['annee'],
                            'libelle': 'Nouveau film annoncé dans « %s » : %s%s' % (s['nom'], f['titre'], ' (%d)' % f['annee'] if f['annee'] else '')})
    for cle, s in apres_series.items():
        x = (avant.get('series') or {}).get(cle)
        if x is None:
            continue
        base = {'t_constat': int(maintenant), 'cle': cle, 'genre': 'tv', 'tmdb': s.get('tmdb'), 'titre': s.get('titre')}
        if (s.get('derniere_saison') or 0) > (x.get('derniere_saison') or 0):
            out.append(dict(base, sorte='saison', saison=s['derniere_saison'], libelle='Saison %d annoncée' % s['derniere_saison']))
        fin = lambda v: v in ('ended', 'Ended')
        if fin(x.get('statut')) and not fin(s.get('statut')):
            out.append(dict(base, sorte='reprise', libelle='La série reprend'))
        elif not fin(x.get('statut')) and fin(s.get('statut')):
            out.append(dict(base, sorte='terminee', libelle='La série est terminée'))
        if x.get('statut_source2') and s.get('statut_source2') and x['statut_source2'] != s['statut_source2']:
            avt, apr = fin(x['statut_source2']), fin(s['statut_source2'])
            if avt != apr and not any(o['cle'] == cle and o['sorte'] in ('reprise', 'terminee') for o in out):
                out.append(dict(base, sorte='terminee' if apr else 'reprise', libelle='La série est terminée' if apr else 'La série reprend'))
    return out


# ------------------------------------------------------------------------------------------------ seconde source des films (prête, pas en service)
def wikidata_requete(tmdbs):
    """Requête SPARQL (une seule pour tous les films) : dates de publication par pays et par format, d'après l'identifiant de base de films."""
    v = ' '.join('"%d"' % int(t) for t in tmdbs)
    return ('SELECT ?tmdb ?date ?pays ?format WHERE { VALUES ?tmdb { %s } ?film wdt:P4947 ?tmdb . ?film p:P577 ?s . ?s ps:P577 ?date . '
            'OPTIONAL { ?s pq:P291 ?lieu . ?lieu wdt:P297 ?pays } OPTIONAL { ?s pq:P437 ?f . BIND(STRAFTER(STR(?f), "entity/") AS ?format) } }' % v)


def wikidata_lire(doc):
    """Réponse SPARQL -> {tmdb: {(type, zone): jour}} (zones us, fr ; seules les dates sans format, donc de salle, sont lues)."""
    out = {}
    for b in ((doc or {}).get('results') or {}).get('bindings') or []:
        try:
            t, d = int(b['tmdb']['value']), jour(b['date']['value'])
        except (KeyError, ValueError):
            continue
        z = {'US': 'us', 'FR': 'fr'}.get((b.get('pays') or {}).get('value'))
        typ = 'salle' if 'format' not in b else None      # une date avec un format (vidéo, disque) n'est pas lue : correspondances non vérifiées
        if d and z and typ:
            k = out.setdefault(t, {})
            if (typ, z) not in k or d < k[(typ, z)]:
                k[(typ, z)] = d
    return out
