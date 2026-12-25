#!/usr/bin/env python3
"""reprises-indexeur-20261225 : lecture du NOM d'une version (qualite_lib) : versions allégées toujours écartées (même sans le format Radarr),
« French » / « Fr » du titre d'un film jamais pris pour une piste française, FRENCH.SUBS = sous-titres seulement, MUET sans langue exigée,
départage des MULTi par le doublage (VF2 > VFF > VF > VFQ) seulement à qualité égale. Hors ligne, aucune requête."""
import os, sys
sys.path.insert(0, '/srv/media-stack/scripts/qualite')
import qualite_lib as Q
ok = ko = 0
def v(n, c, info=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', n, info)
for t in ('Dune.Part.Two.2024.MULTi.VFF.2160p.4KLight.DV.HDR10.BluRay.DDP.7.1.x265-GRP', 'Dune.2024.MULTi.1080p.BluRay.HDLight.AC3.x265-GRP',
          'Dune.2024.MULTi.1080p.mHD.x264-GRP', 'Dune 2024 MULTi 1080p HD Light x264-GRP', 'Dune.2024.FHDLight.MULTi-GRP', 'Dune.2024.miniHD.x264-GRP',
          'Dune.2024.720p.HDLite.x264-GRP'):
    v('allégée reconnue : ' + t, Q.est_allegee(t))
for t in ('Lightyear 2022 MULTi 2160p UHD BluRay x265-SESKAPiLE', 'Doctor.Strange.2016.MULTI.VFF.1080p.BluRay.x265-STARLIGHTER',
          'Twilight.2008.MULTi.1080p.BluRay-GRP', 'Thor Ragnarok 2017 HYBRiD 2160p BluRay REMUX HEVC DV TrueHD Atmos 7 1-Flights'):
    v('pas allégée : ' + t, not Q.est_allegee(t))
v('proscrite par le nom sans format Radarr', Q.proscrite({'title': 'Dune.2024.MULTi.1080p.HDLight-GRP', 'customFormats': []}) == 'version allégée (nom)')
v('proscrite par format Radarr', Q.proscrite({'title': 'X', 'customFormats': [{'name': 'LQ'}]}).startswith('format proscrit'))
for t, vf in (('The.French.Dispatch.2021.1080p.BluRay.x264-GRP', False), ('The French Connection 1971 2160p UHD BluRay REMUX-GRP', False),
              ('Fr.Dispatch.2021.1080p.BluRay-GRP', False), ('French.Kiss.1995.1080p.WEB-DL-GRP', False), ('Le.French.Dispatch.2021.FRENCH.1080p.WEB-GRP', True),
              ('French.Kiss.1995.MULTi.VFF.1080p.BluRay-GRP', True), ('Blade.Runner.2049.2017.MULTi.VF2.2160p-GRP', True), ('Film.2020.FRENCH.SUBS.1080p.WEB-GRP', False)):
    v('VF lue après le titre : %s -> %s' % (t, vf), Q.etiquettes_nom(t)['vf'] is vf, Q.etiquettes_nom(t))
r = {'title': 'Film.2020.FRENCH.SUBS.1080p.WEB-GRP', 'languages': [{'name': 'French'}]}
v('FRENCH.SUBS : Radarr dit French, la station retient sous-titres seulement', Q.langues_candidat(r)[0] == set() and Q.etiquettes_nom(r['title'])['st_fr_seuls'])
film = {'originalLanguage': {'name': 'English'}, 'genres': []}
v('FRENCH.SUBS compte comme VOSTFR dans la préférence', Q.preference_langue(film, dict(r, languages=[{'name': 'English'}])) == 2)
muet = {'originalLanguage': {'name': 'German'}, 'genres': []}
v('MUET : aucune langue exigée', Q.langue_ok(muet, set(), {'title': 'Metropolis.1927.MUET.1080p.BluRay-GRP', 'languages': [{'name': 'Unknown'}]})[0])
v('doublage : VF2 > VFF > VF > VFQ', [Q.rang_doublage('X.2020.MULTi.%s.1080p-G' % d) for d in ('VF2', 'VFF', 'TRUEFRENCH')] == [3, 2, 2]
  and Q.rang_doublage('X.2020.MULTi.1080p-G') == 1 and Q.rang_doublage('X.2020.MULTi.VFQ.1080p-G') == 0 and Q.rang_doublage('X.2020.1080p-G') is None)
v('reprise : REPACK2 lu', Q.etiquettes_nom('Film.2019.MULTi.1080p.WEB.REPACK2-GRP')['reprise'] == 2)
# candidats : à qualité égale, le doublage départage ; jamais avant l'image ou le son
Q.regle_v2 = lambda k: 'coupe'
def rel(t, q='Remux-2160p', res=2160, langs=('French', 'English')):
    return {'title': t, 'protocol': 'torrent', 'infoHash': 'a' * 40, 'quality': {'quality': {'name': q, 'resolution': res}}, 'customFormats': [],
            'languages': [{'name': l} for l in langs], 'rejections': [], 'size': 60e9, 'customFormatScore': 0, 'seeders': 1}
f = {'id': 1, 'tmdbId': 1, 'originalLanguage': {'name': 'English'}, 'genres': []}
etat = {'langues': set(), 'tier': 0, 'audio': 0, 'chemin': ''}
c = Q.candidats(f, etat, [rel('Dune.2024.MULTi.VFQ.2160p.BluRay.REMUX.DV.TrueHD.Atmos.7.1-G'), rel('Dune.2024.MULTi.VFF.2160p.BluRay.REMUX.DV.TrueHD.Atmos.7.1-G'),
                          rel('Dune.2024.MULTi.VF2.2160p.BluRay.REMUX.DV.TrueHD.Atmos.7.1-G'), rel('Dune.2024.MULTi.VFF.2160p.4KLight.DV-G', 'Bluray-2160p')])
v('candidats : allégée écartée, VF2 > VFF > VFQ à qualité égale', [x['rel']['title'].split('.')[3] for x in c] == ['VF2', 'VFF', 'VFQ'], [x['rel']['title'] for x in c])
c = Q.candidats(f, etat, [rel('Dune.2024.MULTi.VF2.1080p.BluRay.REMUX.TrueHD.Atmos.7.1-G', 'Remux-1080p', 1080), rel('Dune.2024.MULTi.VFQ.2160p.BluRay.REMUX.DV.TrueHD.Atmos.7.1-G')])
v('candidats : le doublage ne passe jamais avant l\'image', c[0]['rel']['title'].startswith('Dune.2024.MULTi.VFQ.2160p'))
print('etiquettes-nom : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
