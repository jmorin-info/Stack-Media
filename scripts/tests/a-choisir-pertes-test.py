#!/usr/bin/env python3
"""coherence-20261225 : toutes les pertes mesurées sur la carte (édition IMAX / longue, VF, autres langues, ST FR, Dolby Vision, son de la VO)
et confirmation explicite des pertes graves (b6). Cas types : Thor Ragnarok (VF perdue), Spider-Man Far From Home et
No Way Home (IMAX perdu). Hors ligne : faits reconstitués d'après des mesures ; aucune requête."""
import importlib.util, json, os, sys, tempfile
T = tempfile.mkdtemp()
os.environ.update(ACH_ETAT=T + '/etat', ACH_PAGE=T + '/page', ACH_TICKETS=T + '/tickets', ACH_CORBEILLE=T + '/corbeille', ACH_SANS_SYSTEMCTL='1')
R = '/srv/media-stack/scripts/qualite'
sys.path.insert(0, R)
s = importlib.util.spec_from_file_location('ach', R + '/a-choisir.py'); A = importlib.util.module_from_spec(s); s.loader.exec_module(A)
Q = A.Q
ok = ko = 0
def verif(nom, c, info=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', nom, info)

TABLE = {}
Q.entree_pistes = lambda chemin: TABLE.get(chemin)
def film(fid, tmdb, titre, nom, audio, st, dvr='HDR10'):
    p = '/data/library/films/%s/%s' % (titre, nom)
    TABLE[p] = {'vo': 'eng', 'pistes': [[i, l, c, ch] for i, (l, c, ch) in enumerate(audio)]}
    return {'id': fid, 'tmdbId': tmdb, 'title': titre, 'year': 2019, 'originalLanguage': {'name': 'English'}, 'monitored': True,
            'movieFile': {'id': 1, 'size': 1, 'path': p, 'relativePath': nom, 'sceneName': '', 'edition': '',
                          'mediaInfo': {'audioLanguages': '/'.join(l for l, _, _ in audio), 'subtitles': st, 'videoDynamicRangeType': dvr}}}
def piste(l, codec, profil, ch): return {'langue': l, 'codec': codec, 'profil': profil, 'canaux': ch}

# --- Thor : WEB 1080p VF AC3 + VO DTS -> remux 4K DV VOSTFR (anglais seulement)
thor = film(291, 284053, 'Thor Ragnarok', 'Thor Ragnarok (2017) {tmdb-284053} [WEBDL-1080p][AC3 5.1][x264].mkv',
            [('fre', 'AC3', 6), ('eng', 'DTS', 6)], 'fre/eng', 'SDR')
m_thor = {'h': 2160, 'dv': '8', 'hdr': 'HDR10', 'fichier': 'Thor.Ragnarok.2017.VOSTFR.2160p.Hybrid.UHD.BluRay.REMUX.DV.HDR.TRUEHD.ATMOS.7.1.HEVC-FraMeSToR.mkv',
          'pistes': [piste('eng', 'truehd', 'Dolby TrueHD + Dolby Atmos', 8), piste('eng', 'ac3', '', 6), piste('eng', 'ac3', '', 2)],
          'sous_titres': ['eng', 'fre', 'ger']}
pt = A.pertes(A.faits_possede(thor, {'dv': None}), A.faits_candidate(m_thor))
verif('Thor : VF perdue, grave', ('vf', True) in [(k, g) for k, _, g in pt], pt)
verif('Thor : ni IMAX ni ST FR perdus', not [k for k, _, _ in pt if k.startswith('edition') or k == 'st-fr'], pt)
verif('Thor : confirmation demandée', 'VF' in A.confirmation(pt))

# --- Far From Home : IMAX WEB HDR10 -> remux Blu-ray DV 7 MEL (non IMAX)
ffh = film(244, 429617, 'Spider-Man Far From Home', 'Spider-Man Far From Home (2019) {tmdb-429617} {edition-IMAX} [BCORE][WEBDL-2160p][HDR10][DTS-HD MA 5.1][x265].mkv',
           [('fre', 'DTS-HD MA', 6), ('eng', 'TrueHD Atmos', 8), ('eng', 'DTS-HD MA', 8)], 'fre/fre/eng')
m_ffh = {'h': 2160, 'dv': '7-MEL', 'hdr': 'HDR10', 'fichier': 'Spider.Man.Far.From.Home.2019.MULTI.VFF.2160p.UHD.BLURAY.REMUX.DV.HDR10.TrueHD.7.1.Atmos.HEVC-BEO.mkv',
         'pistes': [piste('fre', 'dts', 'DTS-HD MA', 6), piste('eng', 'truehd', 'Dolby TrueHD + Dolby Atmos', 8), piste('eng', 'ac3', '', 6)],
         'sous_titres': ['fre', 'fre', 'eng']}
pf = A.pertes(A.faits_possede(ffh, {'dv': None}), A.faits_candidate(m_ffh))
verif('FFH : édition IMAX perdue, grave', ('edition-imax', True) in [(k, g) for k, _, g in pf], pf)
verif('FFH : ni VF ni son VO perdus', not [k for k, _, _ in pf if k in ('vf', 'son-vo')], pf)
verif('FFH : IMAX confirmée par la mesure du cadre -> pas de perte',
      not [k for k, _, _ in A.pertes(A.faits_possede(ffh, {}), A.faits_candidate(dict(m_ffh, cadres12=[1.9, 1.9, 2.39, 2.39, 1.9, 2.39, 1.9, 2.39, 2.39, 1.9, 2.39, 2.39])))
           if k.startswith('edition')])

# --- No Way Home : IMAX WEB DV P8 -> remux DV 7 MEL : IMAX perdu, Dolby Vision gardé
nwh = film(246, 634649, 'Spider-Man No Way Home', 'Spider-Man No Way Home (2021) {tmdb-634649} {edition-IMAX} [WEBDL-2160p][DV HDR10][DTS-HD MA 5.1][x265].mkv',
           [('fre', 'DTS-HD MA', 6), ('eng', 'TrueHD Atmos', 8)], 'fre/eng', 'DV HDR10')
m_nwh = dict(m_ffh, fichier='Spider.Man.No.Way.Home.2021.MULTI.VFF.2160p.UHD.BLURAY.REMUX.DV.HDR10.TrueHD.7.1.Atmos.HEVC-Obi.mkv',
             pistes=[piste('fre', 'dts', 'DTS-HD MA', 6), piste('fre', 'ac3', '', 6), piste('eng', 'truehd', 'Dolby TrueHD + Dolby Atmos', 8)])
pn = A.pertes(A.faits_possede(nwh, {'dv': '8'}), A.faits_candidate(m_nwh))
verif('NWH : IMAX perdu', 'edition-imax' in [k for k, _, _ in pn], pn)
verif('NWH : DV gardé', 'dv' not in [k for k, _, _ in pn], pn)

# --- autres pertes : langues, ST FR, DV, son de la VO, version longue
po = A.faits_possede(film(1, 1, 'X', 'X (2000) {edition-Extended} [Remux-2160p].mkv', [('eng', 'TrueHD Atmos', 8), ('fre', 'DTS', 6), ('ger', 'DTS', 6)], 'fre/eng'), {'dv': '8'})
pc = A.pertes(po, A.faits_candidate({'dv': 'aucun', 'fichier': 'X.2000.MULTI.2160p.WEB.mkv', 'sous_titres': ['eng'],
                                     'pistes': [piste('eng', 'eac3', '', 6), piste('fre', 'eac3', '', 6)]}))
ks = {k: g for k, _, g in pc}
verif('longue perdue (grave)', ks.get('edition-longue') is True, pc)
verif('allemand perdu', 'langues' in ks); verif('ST FR perdus', 'st-fr' in ks); verif('DV perdu', 'dv' in ks)
verif('son VO perdu (grave)', ks.get('son-vo') is True, pc)
verif('ST non mesurés : rien affirmé', 'st-fr' not in [k for k, _, _ in A.pertes(po, A.faits_candidate({'pistes': [piste('eng', 'truehd', 'Dolby TrueHD + Dolby Atmos', 8)], 'fichier': 'X Extended'}))])
txt = A.fusionner_perd('Rien de mesuré en moins.', pt)
verif('phrase perd : VF dite', txt.startswith('Tu perds ') and 'VF' in txt, txt)
verif('phrase perd : pas de doublon d\'édition', A.fusionner_perd("Tu perds peut-être l'édition IMAX (annoncée).", pf).count('IMAX') == 1)

# --- carte remux (cas FFH) : l'IMAX lu dans le nom du fichier est dit perdu
e = {'res': 2160, 'dv': None, 'hdr': 'HDR10', 'tier': 80, 'audio': 6, 'taille': 79e9, 'edition': ''}
rel = {'title': m_ffh['fichier'][:-4], 'size': 60e9, 'guid': 'g', 'indexerId': 3, 'indexer': 'C411'}
carte, interne = A.carte_remux(ffh, e, rel, m_ffh, {'audio': 6, 'tier': 90}, 'remux', '429617-a5b3a61bf3dd7a52', 'a5b3')
verif('carte remux : perd dit IMAX', 'IMAX' in carte['perd'], carte['perd'])
verif('carte remux : confirmation', 'IMAX' in carte.get('confirmer', '') and interne['pertes_graves'] == ['edition-imax'])

# --- décision : première « prendre » -> à confirmer ; seconde -> en attente, confirmée
os.makedirs(A.DECISIONS); os.makedirs(A.ETAT)
cle = '429617-a5b3a61bf3dd7a52'
json.dump({cle: interne}, open(A.CONNUES, 'w'))
json.dump({'genere': 'x', 'films': [carte]}, open(A.LISTE, 'w'))
def deposer(extra=None):
    open(os.path.join(A.DECISIONS, cle + '.json'), 'w').write(json.dumps(dict({'cle': cle, 'tmdb': 429617, 'decision': 'prendre', 'profil': 'parent'}, **(extra or {}))))
deposer(); A.decisions()
pr = json.load(open(A.PRISES))
verif('1re prise : à confirmer, rien en attente', pr[cle]['etat'] == 'a-confirmer', pr[cle])
li = json.load(open(A.LISTE))
verif('carte gardée, marquée à confirmer', li['films'] and li['films'][0].get('a_confirmer'))
verif('à confirmer : proposable (la carte revient)', A.proposable(cle))
deposer(); A.decisions()
pr = json.load(open(A.PRISES))
verif('2e prise : en attente, confirmée', pr[cle]['etat'] == 'attente' and pr[cle].get('confirme_perte'), pr[cle])
os.remove(A.PRISES)
deposer({'confirme_perte': True}); A.decisions()
verif('confirmation explicite de la page : en attente d\'un coup', json.load(open(A.PRISES))[cle]['etat'] == 'attente')

# --- fichier sans VO (Ted, Taken 2, Blanche-Neige) : la mesure avant prise ne refuse plus (rien à perdre)
TABLE['/t/ted.avi'] = {'vo': 'eng', 'pistes': [[0, 'fre', 'MP3', 2]]}
okv, ph = A.verifier_vo({'originalLanguage': {'name': 'English'}, 'movieFile': {'path': '/t/ted.avi'}},
                        {'pistes': [piste('fre', 'flac', '', 6), piste('eng', 'dts', 'DTS-HD MA', 6)]})
verif('sans VO possédée : accepté, phrase de gain', okv and "n'a pas la version originale" in ph, ph)

# --- retours depuis la page : liste (gagne / perd du retour), décision « revenir » contrôlée
import time as _t
os.makedirs(A.TICKETS, exist_ok=True); os.makedirs(T + '/corbeille/Thor Ragnarok (2017)')
ancien_nom = 'Thor Ragnarok (2017) {tmdb-284053} [WEBDL-1080p][AC3 5.1][x264].mkv'
open(T + '/corbeille/Thor Ragnarok (2017)/' + ancien_nom, 'w').write('x')
tk = '20261225-041043-ach06e3'
json.dump({'id': tk, 'action': 'prendre', 'genre': 'movie', 'etat': 'fini', 'tmdb': 284053, 'arr_id': 291, 'titre': 'Thor : Ragnarok',
           'release': m_thor['fichier'][:-4], 'maj': int(_t.time()) - 3600, 'actuelles': [{'nom': ancien_nom}]}, open(A.TICKETS + '/' + tk + '.json', 'w'))
json.dump({'id': '20261101-040000-achold', 'action': 'prendre', 'genre': 'movie', 'etat': 'fini', 'tmdb': 1, 'arr_id': 1, 'maj': int(_t.time()) - 40 * 86400,
           'actuelles': [{'nom': 'vieux.mkv'}]}, open(A.TICKETS + '/20261101-040000-achold.json', 'w'))
P = A.module('pm', A.ICI + '/pistes_mesure.py')
def faux_mesurer(chemin, duree=None):
    if 'corbeille' in chemin:
        return {'erreur': None, 'video': [{'w': 1920, 'h': 1080, 'transfert': 'bt709', 'dv_conf': None, 'rpu': None}],
                'audio': [{'langue': 'fre', 'codec': 'ac3', 'profil': '', 'canaux': 6, 'titre': ''}, {'langue': 'eng', 'codec': 'dts', 'profil': 'DTS', 'canaux': 6, 'titre': ''}], 'sous_titres': []}
    return {'erreur': None, 'video': [{'w': 3840, 'h': 2160, 'transfert': 'smpte2084', 'dv_conf': 8, 'rpu': {'profil': '8', 'couche': None}}],
            'audio': [{'langue': 'eng', 'codec': 'truehd', 'profil': 'Dolby TrueHD + Dolby Atmos', 'canaux': 8, 'titre': ''}], 'sous_titres': ['fre']}
P.mesurer = faux_mesurer
_mod = A.module
A.module = lambda nom, chemin: P if nom == 'pm' else _mod(nom, chemin)
radarr = lambda meth, chemin, *a, **k: {'movieFile': {'path': '/data/library/films/Thor/nouveau.mkv'}, 'originalLanguage': {'name': 'English'}, 'runtime': 130}
r = A.retours(radarr)
verif('retours : seulement les moins de 30 jours', [x['ticket'] for x in r] == [tk], r)
x = r[0] if r else {}
verif('retour Thor possible', x.get('possible') is True)
verif('retour Thor : retrouve la VF', 'la VF' in x.get('gagne', ''), x.get('gagne'))
verif('retour Thor : perd la 4K / DV / Atmos', '4K' in x.get('perd', '') or '2160' in x.get('perd', ''), x.get('perd'))
verif('retours.json écrit pour la page', json.load(open(A.RETOURS))['films'][0]['ticket'] == tk)
def dec(d):
    open(os.path.join(A.DECISIONS, d['cle'] + '.json'), 'w').write(json.dumps(d))
dec({'cle': '284053-retour', 'tmdb': 284053, 'decision': 'revenir', 'ticket': tk, 'profil': 'parent'}); A.decisions()
j = open(A.JOURNAL).read()
verif('revenir : accepté et journalisé', '284053-retour : revenir' in j and 'retour demandé' in j, j[-300:])
dec({'cle': '284053-retour', 'tmdb': 999, 'decision': 'revenir', 'ticket': tk}); A.decisions()
verif('revenir : film différent refusé', 'film différent' in open(A.JOURNAL).read())
os.remove(T + '/corbeille/Thor Ragnarok (2017)/' + ancien_nom)
dec({'cle': '284053-retour', 'tmdb': 284053, 'decision': 'revenir', 'ticket': tk}); A.decisions()
verif('revenir : ancien plus en corbeille -> refusé', "plus dans la corbeille" in open(A.JOURNAL).read().splitlines()[-1])
verif('dv « aucun » de l\'état : pas de Dolby Vision possédé', A.faits_possede(thor, {'dv': 'aucun'})['dv'] is False)
print('a-choisir-pertes : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
