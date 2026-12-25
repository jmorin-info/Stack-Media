#!/usr/bin/env python3
"""series-nouveautes-20261225 : A8 (trois phrases au lieu de « déjà au mieux »), A4 / A7 (règle pack ou épisodes). Hors ligne."""
import datetime, os, sys, tempfile
os.environ.setdefault('QUALITE_DONNEES', tempfile.mkdtemp())
sys.path.insert(0, '/srv/media-stack/scripts/qualite')
import ameliorer as A
ok = ko = 0
def v(m, c, i=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', m, i)
D = datetime.datetime(2026, 12, 24, 4, 12)
house = {'min': 5.0, 'max': 5.0, 'n': 22, 'manquants': 0, 'libelle': 'SD 320p (mesuré)', 'inconnus': 0, 'tiers': [5.0] * 22, 'finie': True}
p = A.phrase_sans_prise(house, [], 0, D)
v('House : rien trouvé -> « Rien de mieux prêt tout de suite : nouvel essai le jeudi 31 décembre »', p.startswith('Rien de mieux prêt tout de suite : nouvel essai le jeudi 31 décembre'), p)
v('jamais « déjà au mieux » quand rien n\'a été trouvé', 'au mieux' not in p and 'meilleur niveau' not in p)
inc = dict(house, inconnus=22)
v('qualité inconnue -> « Qualité de ton fichier inconnue : mesure à faire »', A.phrase_sans_prise(inc, [{'tier': 9}], 1, D).startswith('Qualité de ton fichier inconnue : mesure à faire'))
v('versions vues, aucune meilleure -> « Déjà au meilleur niveau connu »', A.phrase_sans_prise(house, [{'tier': 5.0}, {'tier': 4}], 2, D).startswith('Déjà au meilleur niveau connu'))
v('meilleure vue mais pas prête -> nouvel essai daté', A.phrase_sans_prise(house, [{'tier': 9}], 1, D).startswith('Rien de mieux prêt'))
bb = {'min': 9.0, 'max': 12.0, 'n': 13, 'manquants': 0, 'libelle': 'WEB-DL 1080p', 'tiers': [9.0] * 11 + [12.0, 12.0], 'finie': True}
v('meilleure que le pire mais sous le meilleur possédé : pas « meilleure vue »', A.phrase_sans_prise(bb, [{'tier': 10}], 0, D).startswith('Déjà au meilleur niveau connu'))
v('tête : la moins rassurante l\'emporte', A.tete_sans_prise(['S01 : Déjà au meilleur niveau connu (x)', 'S02 : Rien de mieux prêt tout de suite : nouvel essai le …']).startswith('Rien de mieux prêt'))
v('tête : tout au meilleur niveau', A.tete_sans_prise(['S01 : Déjà au meilleur niveau connu (x)']) == 'Déjà au meilleur niveau connu : rien ne change.')
v('relance due après 7 jours seulement', A.relance_due({'etat': 'aucune', 'message': 'Rien de mieux prêt tout de suite : …', 'maj': 0}, 8 * 86400)
  and not A.relance_due({'etat': 'aucune', 'message': 'Rien de mieux prêt tout de suite : …', 'maj': 0}, 6 * 86400)
  and not A.relance_due({'etat': 'aucune', 'message': 'Déjà au meilleur niveau connu : rien ne change.', 'maj': 0}, 30 * 86400))
# A4 / A7
v('série en Blu-ray : pack 1080p WEB sous le Blu-ray possédé : refusé', A.regle_pack(bb, 10.0) == (False, 'sous le meilleur épisode possédé'))
v('pack au niveau du meilleur, 11 sur 13 à améliorer : pris', A.regle_pack(bb, 12.0) == (True, ''))
peu = dict(bb, tiers=[9.0] * 3 + [12.0] * 10)
r = A.regle_pack(peu, 12.0)
v('3 sur 13 à améliorer : épisode par épisode', not r[0] and r[1].startswith('épisode par épisode : 3 épisode(s) sur 13'), r)
egal = dict(bb, min=12.0, tiers=[12.0] * 13)
v('aucun gain : pas de pack', A.regle_pack(egal, 12.0) == (False, 'aucun gain'))
v('aucun gain mais français manquant : pris et dit', A.regle_pack(egal, 12.0, True) == (True, "pris pour le français, pas de gain d'image"))
v('saison en cours : épisode par épisode', A.regle_pack(dict(bb, finie=False), 12.0)[1] == 'épisode par épisode : saison en cours de diffusion')
v('épisodes manquants : pack admis', A.regle_pack(dict(peu, manquants=2), 12.0) == (True, ''))
# A1 / A2 : relevé par saison
import importlib.util
sp = importlib.util.spec_from_file_location('sr', '/srv/media-stack/scripts/qualite/series-releve.py'); SR = importlib.util.module_from_spec(sp); sp.loader.exec_module(SR)
def fic(i, q, res, langues='English/French', st='French'):
    return {'id': i, 'size': 2e9, 'quality': {'quality': {'name': q, 'resolution': 0}}, 'mediaInfo': {'resolution': res, 'audioCodec': 'EAC3', 'audioChannels': 5.1, 'audioLanguages': langues, 'subtitles': st}}
eps = [{'seasonNumber': 1, 'episodeNumber': i, 'episodeFileId': i, 'airDateUtc': '2010-01-01', 'monitored': True} for i in (1, 2, 3)] + \
      [{'seasonNumber': 1, 'episodeNumber': 4, 'episodeFileId': 0, 'airDateUtc': '2010-01-01', 'monitored': True}] + \
      [{'seasonNumber': 2, 'episodeNumber': i, 'episodeFileId': 10 + i, 'airDateUtc': '2011-01-01', 'monitored': True} for i in (1, 2)] + \
      [{'seasonNumber': 3, 'episodeNumber': i, 'episodeFileId': 20 + i, 'airDateUtc': '2012-01-01', 'monitored': True} for i in (1, 2)] + \
      [{'seasonNumber': 4, 'episodeNumber': 1, 'episodeFileId': 0, 'airDateUtc': '2013-01-01', 'monitored': True}] + \
      [{'seasonNumber': 5, 'episodeNumber': 1, 'episodeFileId': 0, 'airDateUtc': '2099-01-01', 'monitored': True}]
fs = {1: fic(1, 'WEBDL-1080p', '1920x1080'), 2: fic(2, 'WEBDL-1080p', '1920x1080'), 3: fic(3, 'SDTV', '624x352'),
      11: fic(11, 'WEBDL-1080p', '1920x1080'), 12: fic(12, 'WEBDL-1080p', '1920x1080'), 21: fic(21, 'Unknown', '624x352'), 22: fic(22, 'Unknown', '624x352')}
r = SR.serie({'id': 1, 'title': 'X'}, eps, fs, '2026-12-25')
S = {x['saison']: x for x in r['saisons']}
v('saison 1 : épisode manquant -> Incomplète, et Mélangée', S[1]['reperes'] == ['Incomplète', 'Mélangée'], S[1]['reperes'])
v('saison 1 : états par épisode', [x['etat'] for x in S[1]['episodes']] == ['au_niveau', 'au_niveau', 'dessous', 'absent'])
v('saison 3 (352p, « Unknown » mesuré) : En dessous du reste', S[3]['repere'] == 'En dessous du reste' and S[3]['image'] == '352p', S[3])
v('saison 4 : Absente', S[4]['repere'] == 'Absente')
v('saison 5 à venir : aucun repère', S[5]['repere'] is None and S[5]['episodes'][0]['etat'] == 'a_venir')
v('saison 2 : au niveau, langues et ST FR', S[2]['repere'] is None and S[2]['langues'] == ['eng', 'fre'] and S[2]['st_fr'] == 2)
print('series-regles : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
