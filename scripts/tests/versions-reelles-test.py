#!/usr/bin/env python3
"""Tests HORS LIGNE de scripts/qualite/versions-reelles.py (versions-reelles-20261224) : analyse et classement des releases par indexeur,
groupes IMAX / versions longues refaits sur le constat, gardes de budget, et lecture seule (aucune prise). Aucun réseau ; dossier temporaire."""
import importlib.util, json, os, re, sys, tempfile

TMP = tempfile.mkdtemp(prefix='versions-reelles-test-')
os.environ['VR_DONNEES'] = TMP
PILE = '/srv/media-stack'
s = importlib.util.spec_from_file_location('vr', PILE + '/scripts/qualite/versions-reelles.py')
VR = importlib.util.module_from_spec(s)
s.loader.exec_module(VR)
Q = VR.Q
VR.CONSTAT = TMP + '/CONSTAT.md'
OK, KO = 0, []


def verifier(lib, cond, detail=''):
    global OK
    if cond:
        OK += 1; print('  ok  ', lib)
    else:
        KO.append(lib); print('  ÉCHEC', lib, detail)


FILM = {'id': 1, 'tmdbId': 100, 'title': 'Titre', 'originalLanguage': {'name': 'English'}, 'genres': ['Action']}


def rel(titre, idx, q='Remux-2160p', res=2160, langs=('English',), taille=60e9, h=None):
    return {'title': titre, 'indexer': idx + ' (Prowlarr)', 'size': taille, 'protocol': 'torrent', 'infoHash': h or ('%040x' % abs(hash(titre + idx))),
            'quality': {'quality': {'name': q, 'resolution': res}}, 'languages': [{'name': l} for l in langs], 'seeders': 10, 'customFormats': [],
            'rejections': [], 'tmdbId': 100}


R = [rel('Titre.2019.2160p.UHD.BluRay.REMUX.DV.HDR.TrueHD.Atmos.7.1-FRAMESTOR', 'TorrentLeech'),
     rel('Titre.2019.MULTi.VFF.2160p.UHD.BluRay.REMUX.HDR.DTS-HD.MA.5.1-ROMKENT', 'C411', langs=('French', 'English')),
     rel('Titre.2019.IMAX.2160p.DSNP.WEB-DL.DV.HDR.DDP5.1.Atmos.H.265-FLUX', 'TorrentLeech', q='WEBDL-2160p', taille=20e9),
     rel('Titre.2019.MULTi.IMAX.2160p.DSNP.WEB-DL.DDP5.1.H.265-QTZ', 'C411', q='WEBDL-2160p', langs=('French', 'English'), taille=18e9),
     rel('Titre.2019.1080p.BluRay.x264-SPARKS', 'Nyaa.si', q='Bluray-1080p', res=1080, taille=10e9),
     rel('Titre.2019.2160p.WEB-DL.AV1.Opus-LQ', 'Nyaa.si', q='WEBDL-2160p', taille=4e9)]
R[5]['customFormats'] = [{'name': 'AV1'}]
A_ = [VR.analyser(FILM, r) for r in R]
verifier('indexeur d\'origine gardé, sans « (Prowlarr) »', [x['indexeur'] for x in A_[:2]] == ['TorrentLeech', 'C411'])
verifier('IMAX reconnu au nom', A_[2]['imax'] and A_[3]['imax'] and not A_[0]['imax'])
verifier('français reconnu (MULTi VFF)', A_[1]['francais'] and A_[3]['francais'] and not A_[0]['francais'])
verifier('version proscrite (AV1) jamais utilisable', not A_[5]['utilisable'])
verifier('CAM / TELESYNC : n\'existent pas « vraiment »', not VR.analyser(FILM, rel('Titre.2026.TS.x264', 'TorrentLeech', q='TELESYNC', res=1080))['utilisable'])
sans_hash = rel('Titre.2019.2160p.UHD.BluRay.REMUX.DV.HDR.TrueHD.Atmos.7.1-X', 'TorrentLeech'); sans_hash['infoHash'] = None
x = VR.analyser(FILM, sans_hash)
verifier('indexeur qui ne publie pas le hash : la version existe quand même', x['utilisable'] and not x['hash'])
S = VR.resumer(FILM, A_, {'tier': 70.0, 'audio': 3, 'edition': 'cinema', 'qualite': 'Remux-2160p'})
verifier('meilleure en tout : le remux DV TrueHD Atmos (TorrentLeech)', S['meilleure']['indexeur'] == 'TorrentLeech' and S['meilleure']['qualite'] == 'Remux-2160p', S['meilleure'])
verifier('meilleure française : le remux MULTi (C411)', S['meilleure_fr']['indexeur'] == 'C411')
verifier('IMAX seulement en WEB : pas d\'IMAX au palier disque', S['meilleure_imax'] and not S['meilleure_imax_disque'])
verifier('qui a le français / l\'IMAX', S['indexeurs_avec_fr'] == ['C411'] and S['indexeurs_avec_imax'] == ['C411', 'TorrentLeech'])
verifier('mieux que le possédé (remux HDR10 DTS-HD MA) : oui, chez TorrentLeech', S['mieux_existe'] and 'TorrentLeech' in S['mieux_ou'], S.get('mieux_ou'))
verifier('meilleure par indexeur', set(S['par_indexeur']) == {'TorrentLeech', 'C411', 'Nyaa.si'})
S2 = VR.resumer(FILM, A_, {'tier': 100.0, 'audio': 6, 'edition': 'cinema', 'qualite': 'Remux-2160p'})
verifier('possédé au sommet : rien de mieux', not S2['mieux_existe'] and S2['mieux_ou'] == [])

# cache : lu pour les meilleures seulement, jamais plus de CACHE_MAX
LUS = []
Q.en_cache_alldebrid = lambda h: (LUS.append(h) or (h == S['meilleure']['hash']))
n = VR.lire_cache(S)
verifier('cache lu pour les meilleures seulement (au plus 4)', 1 <= n <= VR.CACHE_MAX and len(LUS) == n)
verifier('présent chez l\'indexeur mais absent du cache : non prenable', S['meilleure']['en_cache'] is True and S['meilleure_fr']['en_cache'] is False)

# constat : groupes refaits sur le relevé
VR.EDITIONS = TMP + '/editions.json'
json.dump({'groupes': {'imax_streaming': [{'id': 1}, {'id': 2}], 'imax_deja': [{'id': 3}], 'longue_meme_palier': [{'id': 4}]}}, open(VR.EDITIONS, 'w'))
vide = VR.resumer(FILM, [], None)
disque = VR.resumer(FILM, [VR.analyser(FILM, rel('Titre.2019.IMAX.2160p.UHD.BluRay.REMUX.HDR.TrueHD.Atmos-X', 'C411'))], None)
idx = {'1': {'quand': 1, 'date': 'd', 'tmdb': 100, 'titre': 'A', 'groupe': 'imax-imax_streaming', 'cout': 2, 'resume': S},
       '2': {'quand': 1, 'date': 'd', 'tmdb': 200, 'titre': 'B', 'groupe': 'imax-imax_streaming', 'cout': 2, 'resume': vide},
       '3': {'quand': 1, 'date': 'd', 'tmdb': 300, 'titre': 'C', 'groupe': 'imax-imax_deja', 'cout': 3, 'resume': disque},
       '4': {'quand': 1, 'date': 'd', 'tmdb': 400, 'titre': 'D', 'groupe': 'longue-vue', 'cout': 2, 'resume': vide}}
json.dump(idx, open(VR.INDEX, 'w'))
G = VR.constat()
verifier('IMAX : streaming seul / disque trouvé / introuvable', [t for t, _ in G['imax_streaming']] == ['A'] and [t for t, _ in G['imax_disque']] == ['C']
         and [t for t, _ in G['imax_introuvable']] == ['B'], G)
verifier('version longue vue autrefois mais introuvable aujourd\'hui', [t for t, _ in G['longue_introuvable']] == ['D'])
P = json.load(open(VR.PAGE))
verifier('fichier pour la page : par tmdb, meilleure version, prenable, IMAX', P['films']['100']['meilleure']['prenable'] is True and P['films']['100']['imax']
         and P['films']['100']['mieux_que_possede'] is True, P['films'].get('100'))
verifier('CONSTAT.md écrit (tableau par film)', '| A |' in open(VR.CONSTAT).read())

# gardes du budget
Q.budget_requetes = lambda cout, fond=True: (False, '99+2/100 req/h')
verifier('budget commun dépassé : pas de recherche', 'budget' in (VR.obstacle({}, 2) or ''))
Q.budget_requetes = lambda cout, fond=True: (True, 'ok')
import time
plein = {str(i): {'quand': time.time() - 60, 'cout': 2} for i in range(20)}
verifier('plafond propre du relevé (40 req/h) : pas de recherche', 'plafond propre' in (VR.obstacle(plein, 2) or ''))
verifier('sinon, rien n\'empêche', VR.obstacle({}, 2) is None or 'en cours' in VR.obstacle({}, 2))
verifier('coût mesuré utilisé dès qu\'il existe', VR.cout_mesure({'1': {'cout': 5}, '2': {'cout': 5}, '3': {'cout': 5}}) == 6)
verifier('films relevés il y a moins de 30 jours : pas relevés de nouveau',
         [x['id'] for x in VR.a_relever([{'id': 1}, {'id': 2}], {'1': {'quand': time.time()}}, 5)] == [2])

src = open(PILE + '/scripts/qualite/versions-reelles.py').read()
verifier('lecture seule : aucune prise, aucun POST / PUT / DELETE, aucune commande', not re.search(r"'(POST|PUT|DELETE)'|/command|V\.prise|grab", src))
verifier('aucune requête vers la box ni la TV', '10.0.0.20' not in src and 'jsonrpc' not in src.lower())
verifier('indexeurs jamais nommés en dur dans le code', not re.search(r"'(C411|TorrentLeech|Nyaa)", src))

print(f'\n{OK} vérifications vertes, {len(KO)} rouge(s)')
sys.exit(1 if KO else 0)
