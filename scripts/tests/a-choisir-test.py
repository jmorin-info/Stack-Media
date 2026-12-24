#!/usr/bin/env python3
"""Tests hors ligne de a-choisir.py (audit-expert-integration-20261224) : décisions de la page (prendre -> file d'attente puis ticket aux heures
creuses sous le plafond ; garder -> plus reproposée ; clé inconnue ou illisible -> ignorée, jamais exécutée), phrases simples. Aucun réseau."""
import datetime, importlib.util, json, os, sys, tempfile
T = tempfile.mkdtemp()
os.environ.update(ACH_ETAT=T + '/etat', ACH_PAGE=T + '/page', ACH_TICKETS=T + '/tickets')
R = '/srv/media-stack/scripts/qualite'
sys.path.insert(0, R)
s = importlib.util.spec_from_file_location('ach', R + '/a-choisir.py'); A = importlib.util.module_from_spec(s); s.loader.exec_module(A)
Q = A.Q
ok = ko = 0
def verif(nom, c):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', nom)

os.makedirs(A.DECISIONS); os.makedirs(A.ETAT)
connues = {'157-aaaabbbbccccdddd': {'film_id': 7, 'hash': 'aaaabbbbccccdddd' + '0' * 24, 'guid': 'g1', 'indexer_id': 3, 'release': 'R1', 'taille': 50e9, 'res': 2160, 'tier': 100.0},
           '158-eeeeffff00001111': {'film_id': 8, 'hash': 'eeeeffff00001111' + '0' * 24, 'guid': 'g2', 'indexer_id': 3, 'release': 'R2', 'taille': 40e9, 'res': 2160, 'tier': 90.0}}
json.dump(connues, open(A.CONNUES, 'w'))
json.dump({'genere': 'x', 'films': [{'cle': k, 'tmdb': int(k.split('-')[0])} for k in connues]}, open(A.LISTE, 'w'))
def deposer(cle, dec, nom=None, brut=None):
    p = os.path.join(A.DECISIONS, (nom or cle) + '.json')
    open(p, 'w').write(brut if brut is not None else json.dumps({'cle': cle, 'tmdb': int(cle.split('-')[0]), 'decision': dec, 'profil': 'parent', 'quand': '2026-12-24T21:00:00'}))
deposer('157-aaaabbbbccccdddd', 'prendre')
deposer('158-eeeeffff00001111', 'garder')
deposer('999-inconnue', 'prendre')
deposer('x', '', nom='casse', brut='{ pas du json')
A.decisions()
pr = json.load(open(A.PRISES)); ga = json.load(open(A.GARDE)); li = json.load(open(A.LISTE))
verif('prendre -> en attente', pr.get('157-aaaabbbbccccdddd', {}).get('etat') == 'attente')
verif('garder -> retenu', '158-eeeeffff00001111' in ga)
verif('garder -> plus reproposé', not A.proposable('158-eeeeffff00001111') and not A.proposable('157-aaaabbbbccccdddd'))
verif('autre candidate du même film : proposable', A.proposable('158-0123456789abcdef'))
verif('les deux retirés de la liste', li['films'] == [])
verif('clé inconnue et illisible : ignorées, jamais exécutées', '999-inconnue' not in pr and len(os.listdir(A.DECISIONS + '/ignorees')) == 2)
verif('décisions rangées', not [f for f in os.listdir(A.DECISIONS) if f.endswith('.json')])
verif('liste en 644', oct(os.stat(A.LISTE).st_mode & 0o777) == '0o644')

# prise : jamais hors des heures creuses ; aux heures creuses : plafond (classe manuel), nouvelle mesure, ticket
appels = []
Q.plafond_autoriser = lambda f, g, go=0, classe=None, titre='': (appels.append(('plafond', f, classe)) or (True, ''))
Q.plafond_noter = lambda *a, **k: appels.append(('noter',) + a)
class FauxMAP:
    @staticmethod
    def mesurer(tmdb, h): appels.append(('mesure', tmdb)); return {'h': 2160, 'dv': '7-FEL'}
A.module = lambda nom, chemin: FauxMAP
radarr = lambda m, p, corps=None, **k: {'id': 7, 'title': 'Film', 'movieFile': {'id': 70, 'size': 1, 'relativePath': 'a.mkv'}}
verif('rien hors des heures creuses', A.prendre(radarr, datetime.datetime(2026, 12, 24, 21, 0)) == 0 and not os.path.exists(A.TICKETS))
verif('une prise aux heures creuses', A.prendre(radarr, datetime.datetime(2026, 12, 25, 3, 0)) == 1)
t = json.load(open(os.path.join(A.TICKETS, os.listdir(A.TICKETS)[0])))
verif('ticket de « Choisir la version » complet', t['action'] == 'prendre' and t['guid'] == 'g1' and t['hash'].startswith('aaaa') and t['etat'] == 'demande')
verif('plafond commun en classe manuel', ('plafond', 'a-choisir', 'manuel') in appels and ('mesure', 157) in appels)
verif('pas de seconde prise', A.prendre(radarr, datetime.datetime(2026, 12, 25, 3, 5)) == 0)

# phrases simples, sans nom de groupe ni d'outil
g, p = A.phrases({'im': '4K · Dolby Vision (MEL)', 'tier': 90, 'son': 'TrueHD Atmos sans perte', 'son_rang': 6, 'ed': '', 'ed_etat': '', 'master': None},
                 {'im': '4K · Dolby Vision complet (FEL)', 'tier': 100, 'son': 'sans perte', 'son_rang': 3, 'ed': '', 'ed_etat': '', 'hybride': False})
verif('phrases gagne / perd', g.startswith('Tu gagnes une meilleure image') and 'le son' in p)
verif('raison en clair', 'son moins bon' in A.raison_claire('son servi perdu : objets'))
# Règle : aucune phrase « gagne / perd » n'affirme un fait que la mesure contredit ou n'a pas confirmé (constats du coordinateur, 24/12)
# 1. Film exemple : version IMAX à cadre variable, candidate FEL même durée et même cadre variable -> même édition mesurée, rien de perdu
ec, ep = A.etat_edition('IMAX', '', 7814, 7814, [1.9, 2.39, 2.39, 1.9, 2.39, 2.17, 2.39, 1.9, 1.9, 1.9, 1.9, 0.92], [1.9, 2.39, 2.39, 1.9, 2.39, 2.17, 2.39, 1.9, 1.9, 1.9, 1.9, 0.92])
verif('Top Gun : même édition par la mesure', ec == 'meme-mesuree')
g, q = A.phrases({'im': '4K · HDR10', 'tier': 70, 'son': 'TrueHD Atmos sans perte', 'son_rang': 6, 'ed': 'IMAX', 'ed_etat': ep, 'master': None},
                 {'im': '4K · Dolby Vision complet (FEL)', 'tier': 100, 'son': 'TrueHD Atmos sans perte', 'son_rang': 6, 'ed': '', 'ed_etat': ec, 'hybride': False})
verif('Top Gun : aucune édition annoncée perdue', 'IMAX' not in q and q == 'Rien de mesuré en moins.' and 'même édition IMAX (mesurée' in g)
verif('édition possédée sans mesure du cadre : jamais « même édition »', A.etat_edition('IMAX', '', 7814, 7814, [], [2.39])[0] != 'meme-mesuree')
verif('durée différente : jamais « même édition »', A.etat_edition('IMAX', '', 7814, 8100, [1.9, 1.9, 2.39, 2.39, 0.9], [1.9, 1.9, 2.39, 2.39, 0.9])[0] != 'meme-mesuree')
# 2. hybride (Avengers...) : le Dolby Vision ajouté par un tiers est dit, et le master mesuré du fichier possédé est donné
g, q = A.phrases({'im': '4K · HDR10', 'tier': 70, 'son': 'TrueHD Atmos sans perte', 'son_rang': 6, 'ed': '', 'ed_etat': '', 'master': {'mastering_max': 1000, 'maxcll': 600}},
                 {'im': '4K · Dolby Vision', 'tier': 80, 'son': 'TrueHD Atmos sans perte', 'son_rang': 6, 'ed': '', 'ed_etat': '', 'hybride': True})
verif('hybride : risque dit dans « perd »', 'ajouté par un tiers à partir du streaming' in q and 'directement du disque' in q and 'Rien de mesuré en moins' not in q)
verif('hybride : master mesuré, gain faible à 1 000 nits', '1\u202f000 nits' in g and 'gain attendu faible' in g and 'meilleure image' not in g)
verif('hybride : 4 000 nits -> gain réel possible', 'gain réel possible' in A.texte_master({'mastering_max': 4000, 'maxcll': 1500}))
verif('hybride : master illisible dit tel quel', 'gain inconnu' in A.texte_master({}))
# 3. Captain Marvel / Thor : « IMAX » dans le nom, cadre 2,39 aux 12 points -> ni promis ni affirmé
ec, ep = A.etat_edition('', 'IMAX', 7438, 7420, [2.39] * 12, [2.39] * 12)
verif('IMAX annoncé, cadre constant : contredit', ec == 'contredite')
g, q = A.phrases({'im': '1080p · SDR', 'tier': 25, 'son': 'compressé avec perte', 'son_rang': 1, 'ed': '', 'ed_etat': ep, 'master': None},
                 {'im': '4K · Dolby Vision', 'tier': 60, 'son': 'TrueHD Atmos sans perte', 'son_rang': 6, 'ed': 'IMAX', 'ed_etat': ec, 'hybride': False,
                  'cadre_txt': A.cadre_txt([2.39] * 12)})
verif("IMAX non confirmé : jamais « l'édition IMAX » affirmée", "Tu gagnes l'édition IMAX" not in g and " et l'édition IMAX" not in g and 'non confirmée par la mesure du cadre' in g)
verif('IMAX à cadre variable mesuré : dit mesuré', A.etat_edition('', 'IMAX', 7438, 7420, [2.39] * 12, [1.9, 2.39, 2.39, 2.39, 2.39, 2.2, 1.9, 2.15, 1.9, 2.39, 2.39, 1.62])[0] == 'mesuree')
verif('IMAX sans mesure du cadre : seulement « annoncée »', 'annoncée dans le nom' in A.phrases(
    {'im': 'x', 'tier': 1, 'son': 'x', 'son_rang': 1, 'ed': '', 'ed_etat': '', 'master': None},
    {'im': 'x', 'tier': 1, 'son': 'x', 'son_rang': 1, 'ed': 'IMAX', 'ed_etat': 'annoncee', 'hybride': False})[0])
# lecture des sorties de sonde
verif('cadres lus aux 12 positions', A.lire_cadres('crop=3840:1608:0:276\n=====POS 1\n=====POS 2\ncrop=3840:2020:0:70\n=====POS 3\n') == [2.39, None, 1.9])
verif('master lu (SEI)', A.lire_master(json.dumps({'frames': [{'side_data_list': [{'max_luminance': '10000000/10000'}, {'max_content': 812}]}]}))
      == {'mastering_max': 1000, 'maxcll': 812})
verif('scène sombre ou générique isolés : pas une édition IMAX', not A.imax_mesure([2.39, 2.39, 2.39, 2.39, 2.39, 1.75, 2.39, 2.09, 2.39, 2.39, 2.39, 1.86]))
verif('hybride : 1 000 nits et crête réelle sans double parenthèse', A.texte_master({'mastering_max': 1000, 'maxcll': 717}).count('(') == 1)
print(f'a-choisir : {ok} vérifications, {ko} échec(s)')
sys.exit(1 if ko else 0)
