#!/usr/bin/env python3
"""Simulation des règles de la vague 2 (home-cinema-v2-20261224) sur TOUTE la médiathèque de films, à partir des données DÉJÀ sur disque :
Radarr (GET /movie seulement : fichiers, mediaInfo), config/qualite/etat.db (OUVERTE EN LECTURE SEULE : sonde Dolby Vision, table audit),
table des pistes (config/demandes/data/pistes-audio.json), fiche image (config/qualite/fiche-image.json), base de l'épreuve (lecture seule).
AUCUNE recherche d'indexeur, aucune écriture dans Radarr ni dans une file ; aucun fichier vidéo lu.

Pour chaque règle allumée seule (les autres à leur valeur livrée) : titres dont le classement (tier, son), l'étiquette ou l'état
« à améliorer » changerait. « État à améliorer » : la classe de etat-biblio.py (présumé au mieux / plafonné / améliorable connu / sommet
absolu) dépend du rang enregistré par l'audit (tier + son / 10) : un rang changé renvoie le film en « inconnu », donc à une NOUVELLE
recherche de l'audit du vendredi. Coût en place : estimation si chaque titre touché était remplacé par un remux de même résolution
(au moins 1080p), aux taux médians de la médiathèque (remux 2160p 0,468 Go/min, remux 1080p 0,210 Go/min, mesurés le 24/12).

Usage : python3 -I simuler-regles-v2.py --simuler [--sortie DOSSIER]   (défaut : plan/home-cinema-v2-20261224 ; écrit SIMULATION.md et .json)"""
import collections, hashlib, json, os, sqlite3, sys
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI)); sys.path.insert(0, ICI)

PILE = '/srv/media-stack'
FILES = ['file-remux.json', 'series-montee.json', 'repli-series.json', 'repli.json', 'remplacements-langue/plan.json', 'remplacements-langue/etat.json']
TAUX = {2160: 0.468, 1080: 0.210}
REGLES = ('b1_son_servi', 'b2_faux_remux', 'b3_hdr_douteux', 'b4_seuil_remux_4k')


def etat(Q, db, film):
    """Q.etat_film SANS nouvelle sonde : le Dolby Vision est lu dans la table sonde quand il y est déjà (sonder=True ne relit alors aucun
    fichier : sonder_si_besoin rend la ligne existante) ; sinon sonder=False (DV « ? »). Base ouverte en lecture seule."""
    mf = film.get('movieFile') or {}
    deja = False
    if 'DV' in ((mf.get('mediaInfo') or {}).get('videoDynamicRangeType') or ''):
        r = db.execute('SELECT erreur FROM sonde WHERE fichier_id=? AND taille=?', (mf.get('id'), mf.get('size'))).fetchone()
        deja = bool(r) and not r[0]
    return Q.etat_film(db, film, sonder=deja)


def changements(Q, db, film):
    """{règle: {'tier': (avant, après), 'audio': (avant, après), 'etiquettes': '+x'}} pour chaque règle qui change quelque chose. Pure (sources de Q)."""
    out = {}
    Q.REGLES_V2_FORCE.clear()
    base = etat(Q, db, film)
    if not base:
        return out
    tags0 = Q.etiquettes_voulues(base)
    for r in REGLES:
        ancien = Q.SEUIL_REMUX[2160]
        try:
            Q.REGLES_V2_FORCE.clear(); Q.REGLES_V2_FORCE[r] = 'actif'
            if r == 'b4_seuil_remux_4k':
                Q.SEUIL_REMUX[2160] = 40.0
            e = etat(Q, db, film)
            tags = Q.etiquettes_voulues(e)
        finally:
            Q.SEUIL_REMUX[2160] = ancien; Q.REGLES_V2_FORCE.clear()
        d = {}
        for k in ('tier', 'audio', 'qualite'):
            if e[k] != base[k]:
                d[k] = (base[k], e[k])
        if tags != tags0:
            d['etiquettes'] = ' '.join(['+' + t for t in sorted(tags - tags0)] + ['-' + t for t in sorted(tags0 - tags)])
        if d:
            out[r] = d
    return out


def classe_audit(Q, film, e, ligne):
    """Classe d'etat-biblio (sans l'épreuve) pour un état donné."""
    if e['tier'] >= 100 and e['audio'] >= 5 and Q.code_langue((film.get('originalLanguage') or {}).get('name')) in (e.get('langues') or set()):
        return 'sommet absolu'
    if ligne and abs((ligne[0] or 0) - (e['tier'] + e['audio'] / 10)) < 0.01:
        return {'a jour': 'présumé au mieux', 'aucune meilleure en cache': 'plafonné (cache)'}.get(ligne[1], 'améliorable connu')
    return 'inconnu'


def empreintes():
    out = {}
    for f in FILES:
        try:
            out[f] = hashlib.sha256(open(f'{PILE}/config/qualite/{f}', 'rb').read()).hexdigest()
        except OSError:
            out[f] = None
    return out


def principal():
    if '--simuler' not in sys.argv:
        print(__doc__); sys.exit(2)
    import qualite_lib as Q
    sortie = sys.argv[sys.argv.index('--sortie') + 1] if '--sortie' in sys.argv else PILE + '/plan/home-cinema-v2-20261224'
    avant = empreintes()
    films = Q.Arr('radarr')('GET', '/movie')
    db = sqlite3.connect(f'file:{Q.DB}?mode=ro', uri=True, timeout=30); db.row_factory = sqlite3.Row
    audit = {r[0]: (r[1], r[2]) for r in db.execute('SELECT film_id, rang_actuel, verdict FROM audit')}
    res = {r: [] for r in REGLES}
    editions, b4_corrigee = [], []
    for m in films:
        if not m.get('hasFile') or not m.get('movieFile'):
            continue
        ch = changements(Q, db, m)
        e0 = etat(Q, db, m)
        if not e0:
            continue
        if e0.get('edition') not in (None, 'cinema'):
            editions.append({'titre': f"{m['title']} ({m.get('year')})", 'id': m['id'], 'edition': e0['edition']})
        mf = m['movieFile']; mi = mf.get('mediaInfo') or {}
        q = mf['quality']['quality']['name']
        if e0['res'] == 2160 and q != 'Unknown' and 'remux' not in q.lower() and Q.classe_resolution('', q) != 2160 \
                and 40.0 <= Q.debit_mbits(mf.get('size'), mi.get('runTime')) < 45.0:
            b4_corrigee.append(f"{m['title']} ({m.get('year')}) : {q} -> Remux-2160p")
        for r, d in ch.items():
            Q.REGLES_V2_FORCE.clear(); Q.REGLES_V2_FORCE[r] = 'actif'
            if r == 'b4_seuil_remux_4k':
                Q.SEUIL_REMUX[2160] = 40.0
            try:
                e1 = etat(Q, db, m)
            finally:
                Q.SEUIL_REMUX[2160] = 45.0; Q.REGLES_V2_FORCE.clear()
            c0, c1 = classe_audit(Q, m, e0, audit.get(m['id'])), classe_audit(Q, m, e1, audit.get(m['id']))
            minutes = Q.duree_s(mi.get('runTime')) / 60
            cible = max(e0['res'], 1080)
            go = max(0.0, TAUX.get(cible, 0.210) * minutes - (mf.get('size') or 0) / 1e9) if minutes else None
            genres = {g.lower() for g in m.get('genres', [])}
            res[r].append({'id': m['id'], 'titre': f"{m['title']} ({m.get('year')})", 'changement': {k: list(v) if isinstance(v, tuple) else v for k, v in d.items()},
                           'classe_avant': c0, 'classe_apres': c1, 'recherche_rouverte': c0 != 'inconnu' and c1 == 'inconnu',
                           'animation': 'animation' in genres or 'anime' in genres, 'res': e0['res'], 'go_estimes': round(go, 1) if go is not None else None,
                           'taille_go': round((mf.get('size') or 0) / 1e9, 1)})
    apres = empreintes()
    os.makedirs(sortie, exist_ok=True)
    doc = {'genere': Q.horodatage(), 'marqueur': 'home-cinema-v2-20261224', 'films_lus': sum(1 for m in films if m.get('hasFile')),
           'regles': res, 'editions_possedees': editions, 'b4_qualite_corrigee': b4_corrigee,
           'files_inchangees': avant == apres, 'files_empreintes': apres}
    json.dump(doc, open(sortie + '/SIMULATION.json.tmp', 'w'), ensure_ascii=False, indent=1)
    os.replace(sortie + '/SIMULATION.json.tmp', sortie + '/SIMULATION.json')
    noms = {'b1_son_servi': 'B-1 son jugé sur la piste servie', 'b2_faux_remux': 'B-2 faux remux mesuré', 'b3_hdr_douteux': 'B-3 HDR 8 bits / Rec.709',
            'b4_seuil_remux_4k': 'B-4 seuil remux 2160p à 40 Mb/s'}
    L = [f"# Simulation des règles de la vague 2 ({doc['genere']})", '',
         f"> `scripts/qualite/preuve/simuler-regles-v2.py --simuler` : {doc['films_lus']} films, données déjà sur disque, aucune recherche, rien écrit ailleurs qu'ici. "
         f"Files (file-remux, series-montee, repli, remplacements-langue) : {'**inchangées**' if doc['files_inchangees'] else '**CHANGÉES pendant la simulation (autre tâche ?)**'}.", '']
    for r in REGLES:
        lst = res[r]
        rouv = [x for x in lst if x['recherche_rouverte']]
        go = sum(x['go_estimes'] or 0 for x in lst)
        L += [f"## {noms[r]} : {len(lst)} titres touchés", '',
              f"- recherche rouverte à l'audit du vendredi (rang changé d'un film déjà examiné) : **{len(rouv)}** ; animation : {sum(1 for x in lst if x['animation'])}",
              f"- coût en place si chacun était remplacé par un remux de même résolution (≥ 1080p) : **≈ {go:.0f} Go** (estimation)", '']
        if lst:
            L += ['| film | changement | classe avant -> après | Go estimés |', '|---|---|---|---|']
            for x in sorted(lst, key=lambda x: x['titre']):
                ch = ' ; '.join(f"{k} {v[0]} -> {v[1]}" if isinstance(v, list) else f'{k} {v}' for k, v in x['changement'].items())
                L.append(f"| {x['titre']} [{x['id']}] | {ch} | {x['classe_avant']} -> {x['classe_apres']} | {x['go_estimes']} |")
            L.append('')
    L += ['## B-4, qualité corrigée dans Radarr (arr-donnees-justes.py)', '', f"{len(b4_corrigee)} fichier(s) : " + ('; '.join(b4_corrigee) or 'aucun'), '',
          f"## Garde B-6 : films possédés dans une édition particulière ({len(editions)})", '',
          'La garde (active) empêche de les remplacer par une autre édition ; elle ne peut que retirer des candidats.', '',
          '; '.join(f"{x['titre']} [{x['edition']}]" for x in sorted(editions, key=lambda x: x['titre'])) or 'aucun', '']
    open(sortie + '/SIMULATION.md', 'w').write('\n'.join(L) + '\n')
    print('\n'.join(L[:3])); print({r: len(v) for r, v in res.items()}, 'éditions', len(editions), 'b4 corrigées', len(b4_corrigee), 'files inchangées', doc['files_inchangees'])


if __name__ == '__main__':
    principal()
