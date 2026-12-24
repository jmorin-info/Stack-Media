#!/usr/bin/env python3
"""arte_gouts.py (chantier arte-20261224) : propositions « Documentaires ARTE » par profil, sans réseau.

Ce que la pile sait déjà (LECTURE SEULE, jamais écrit ici) :
  - config/demandes/data/gouts.db, table resultat : profil.genres du moteur « Pour toi » (genres TMDB pondérés par ce qui a été vu / demandé) ;
  - config/demandes/data/notes.db, table notes : notes des profils (5 étoiles = « J'adore »), genres lus dans gouts.db (table fiche) ;
  - config/demandes/data/profils/profils.json : profils du foyer (un profil « enfant » est exclu par défaut).
Ce que la rubrique apprend elle-même : config/arte/gouts.json (« J'aime » / « Pas pour moi » envoyés par la page, téléchargements demandés).
Trois rayons par profil : « Nouveautés » (arrivés sur ARTE depuis 14 jours), « Bientôt indisponibles » (fin des droits dans 21 jours au plus),
« Pour toi » (classement simple, raisons en clair). Format : plan/ARTE-20261224.md § 6.
"""
import datetime, json, os, sqlite3

import arte_lib as A

DATA = os.environ.get('ARTE_DATA_PAGE', A.PILE + '/config/demandes/data')

# genres TMDB (libellés français du moteur « Pour toi ») -> thèmes ARTE
GENRES_THEMES = {
    'Histoire': {'histoire': 1.0}, 'Guerre': {'histoire': .6, 'geopolitique': .4}, 'Western': {'histoire': .5},
    'Guerre & Politique': {'geopolitique': .7, 'histoire': .3}, 'War & Politics': {'geopolitique': .7, 'histoire': .3},
    'Documentaire': {'histoire': .2, 'sciences': .2, 'nature': .2, 'societe': .2, 'geopolitique': .2, 'arts': .2},
    'Science-Fiction': {'sciences': .7}, 'Science-Fiction & Fantastique': {'sciences': .5, 'arts': .2},
    'Mystère': {'sciences': .3}, 'Aventure': {'nature': .6}, 'Action & Aventure': {'nature': .4, 'geopolitique': .2},
    'Familial': {'nature': .3}, 'Drame': {'societe': .5}, 'Crime': {'societe': .4, 'geopolitique': .2},
    'Thriller': {'geopolitique': .4}, 'Action': {'geopolitique': .2, 'nature': .1}, 'Musique': {'arts': 1.0},
    'Animation': {'arts': .2}, 'Fantastique': {'arts': .2}, 'Romance': {'societe': .3}, 'Comédie': {'societe': .2},
    'Actualités': {'geopolitique': .8}, 'Téléfilm': {'societe': .1}, 'Talk': {'societe': .3}, 'Reality': {'societe': .3},
}
NOUVEAU_JOURS, BIENTOT_JOURS, TAILLE_RAYON = 14, 21, 24


def _ro(chemin):
    return sqlite3.connect('file:%s?mode=ro' % chemin, uri=True, timeout=5)


def profils(exclus=('enfants',)):
    p = A.lire_json(DATA + '/profils/profils.json', {}) or {}
    res = []
    for x in p.get('profils') or []:
        if x.get('id') in exclus or (x.get('enfant') and 'enfants' in exclus):
            continue
        res.append({'id': x['id'], 'nom': x.get('nom') or x['id']})
    return res or [{'id': 'parent', 'nom': 'Parent'}]


def themes_du_profil(pid, gouts_arte):
    """{theme: poids} et une phrase d'origine. Rien de connu -> poids égaux (sélection générale)."""
    poids = {t: 0.0 for t in A.THEMES}
    sources = []
    try:
        c = _ro(DATA + '/gouts.db')
        r = c.execute('select json from resultat where profil=?', (pid,)).fetchone()
        genres = (json.loads(r[0]).get('profil') or {}).get('genres') or [] if r else []
        for g, w in genres:
            for t, k in GENRES_THEMES.get(g, {}).items():
                poids[t] += float(w) * k
        if genres:
            sources.append('genres de « Pour toi »')
        # « J'adore » (5 étoiles) : genres des titres notés, poids fort
        try:
            n = _ro(DATA + '/notes.db')
            adores = n.execute('select genre, tmdb from notes where profil=? and etoiles>=5', (pid,)).fetchall()
            n.close()
        except sqlite3.Error:
            adores = []
        nb = 0
        for genre, tmdb in adores:
            f = c.execute('select json from fiche where cle=?', ('%s:%s' % (genre, tmdb),)).fetchone()
            if not f:
                continue
            for g in json.loads(f[0]).get('genres') or []:
                for t, k in GENRES_THEMES.get(g, {}).items():
                    poids[t] += 3 * k
            nb += 1
        if nb:
            sources.append('%d titre(s) « J\'adore »' % nb)
        c.close()
    except (sqlite3.Error, ValueError, TypeError):
        pass
    ga = (gouts_arte.get(pid) or {})
    for t, n in (ga.get('themes') or {}).items():
        if t in poids:
            poids[t] += 8 * n
    if ga.get('themes'):
        sources.append('documentaires ARTE aimés ou demandés')
    m = max(poids.values())
    if m <= 0:
        return {t: 0.5 for t in A.THEMES}, 'sélection générale (pas encore de goûts connus)'
    # plancher : aucun thème n'est écarté (0,25 au moins), les goûts connus montent jusqu'à 1
    return {t: round(.25 + .75 * v / m, 3) for t, v in poids.items()}, ', '.join(sources)


def jours_avant(iso, now):
    d = A.lire_date(iso)
    return None if d is None else (d - now).total_seconds() / 86400


def score(e, poids, now, etat_local):
    """(score 0-100, raisons)."""
    raisons = []
    th = e.get('themes') or [e.get('theme')]
    aff = sum(poids.get(t, 0) * (1 if i == 0 else .5) for i, t in enumerate(th[:2])) / (1.5 if len(th) > 1 else 1)
    s = 55 * min(aff, 1)
    if aff >= .6:
        raisons.append('Tu aimes : ' + A.THEMES_LIBELLES.get(th[0], th[0]).lower())
    lg = e.get('langues') or {}
    if not lg.get('connues'):
        s += 6                      # versions pas annoncées dans la liste : vérifiées au téléchargement
    elif lg.get('vf'):
        s += 10
        raisons.append('En VF')
    elif lg.get('vostf'):
        s += 4
        raisons.append('VO sous-titrée')
    d = e.get('duree_s') or 0
    if 2400 <= d <= 7200:
        s += 8
    elif d and d < 1500:
        s -= 5
    debut = jours_avant(e.get('debut'), now)
    if debut is not None and -NOUVEAU_JOURS <= debut <= 0:
        s += 7
        raisons.append('Nouveau sur ARTE')
    fin = jours_avant(e.get('fin'), now)
    if fin is not None and 0 <= fin <= BIENTOT_JOURS:
        s += 5
        raisons.append('Plus que %d jour(s)' % max(1, int(fin)))
    if e.get('telechargeable_app') is True:
        s += 5
    elif e.get('telechargeable_app') is False:
        s -= 10                     # ARTE ne le propose pas au téléchargement dans son appli
    if e.get('type') == 'serie':
        s -= 3
    return round(max(0, min(100, s))), raisons[:3]


def calculer(catalogue, gouts_arte, etats, regl, now=None):
    """etats : {id: 'en-file'|'en-cours'|'telecharge'|'echec'} ; retourne l'objet propositions.json."""
    now = now or A.maintenant()
    progs = catalogue.get('programmes') or {}
    sortie = {'version': 1, 'marqueur': A.MARQUEUR, 'genere': A.iso(now), 'catalogue_du': catalogue.get('genere'),
              'profils_exclus': regl.get('profils_exclus') or [], 'rayons': {
                  'nouveautes': 'Nouveautés', 'bientot': 'Bientôt indisponibles', 'pour_toi': 'Pour toi'}, 'profils': {}}
    for p in profils(tuple(regl.get('profils_exclus') or ())):
        pid = p['id']
        ga = gouts_arte.get(pid) or {}
        refuses = set(ga.get('pas_pour_moi') or [])
        poids, origine = themes_du_profil(pid, gouts_arte)
        notes = []
        for e in progs.values():
            if e['id'] in refuses or (e.get('age') or 0) >= 16:
                continue
            sc, r = score(e, poids, now, etats.get(e['id']))
            notes.append((sc, e, r))
        notes.sort(key=lambda x: (-x[0], x[1].get('titre') or ''))
        nouveautes = sorted((x for x in notes if (jours_avant(x[1].get('debut'), now) or -999) >= -NOUVEAU_JOURS),
                            key=lambda x: (x[1].get('debut') or ''), reverse=True)
        bientot = sorted((x for x in notes if 0 <= (jours_avant(x[1].get('fin'), now) if x[1].get('fin') else -1) <= BIENTOT_JOURS),
                         key=lambda x: (-(x[0] >= 50), x[1].get('fin') or ''))
        pour_toi = [x for x in notes if etats.get(x[1]['id']) not in ('telecharge', 'en-file', 'en-cours')]

        def lot(xs):
            return [{'id': e['id'], 'score': sc, 'raisons': r, 'etat': etats.get(e['id'])} for sc, e, r in xs[:TAILLE_RAYON]]
        sortie['profils'][pid] = {'nom': p['nom'], 'gouts': {'themes': poids, 'origine': origine},
                                  'nouveautes': lot(nouveautes), 'bientot': lot(bientot), 'pour_toi': lot(pour_toi)}
    return sortie


def meilleurs(propositions, profil, n, etats):
    """Pour le mode automatique : les n premiers de « Pour toi » pas encore pris, hors séries entières."""
    ids = []
    for x in ((propositions.get('profils') or {}).get(profil) or {}).get('pour_toi') or []:
        if etats.get(x['id']) or x['id'].startswith('RC-'):
            continue
        ids.append(x['id'])
        if len(ids) >= n:
            break
    return ids
