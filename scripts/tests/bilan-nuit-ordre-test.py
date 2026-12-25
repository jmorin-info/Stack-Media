#!/usr/bin/env python3
"""coherence-20261225 : bilan du matin, « À voir sans urgence » dans l'ordre utile et regroupé (ce qui a changé des fichiers cette nuit
d'abord, puis superviseur, « Paru cette nuit », le reste), ligne du plafond quand les choix manuels ont rempli la nuit, parenthèses de la
ligne Foyer (jamais une série parmi les films). Cas types. Hors ligne."""
import importlib.util, json, os, sys, tempfile, time
S = '/srv/media-stack/scripts'
sys.path.insert(0, S)
T = tempfile.mkdtemp()
os.environ['BILAN_MATIN_ETAT'] = T + '/etat'
s = importlib.util.spec_from_file_location('bm', S + '/bilan-matin.py'); B = importlib.util.module_from_spec(s); s.loader.exec_module(B)
import lib_commun as lc, plafond_nuit as PN
ok = ko = 0
def v(n, c, info=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', n, info)

# lignes telles que le bilan les reçoit (messages regroupés dépliés)
brut = [('Promesse non tenue', 'Film rouge : la suite (2024) : Film rouge : la suite (2024) : Dolby Vision dans une piste séparée (profil 7-MEL) ; remis en tête'),
        ('Promesse non tenue', 'F pour Exemple (2006) : F pour Exemple (2006) : le remplacement n° 17 avait été clos « ok » à tort ; remis en tête'),
        ('Remplacement à vérifier', 'Gris-Souris et le menuisier (pri… : Gris-Souris et le menuisier : le son'),
        ('Remplacement à vérifier', 'Route 2 (prise refusée, version o… : Route 2 : le son'),
        ('Remplacement à vérifier', "Tom (prise refusée, version origi… : Tom : le son")]
avoir = ['Animés : saisons envoyées'] + [lc.ligne_bilan(t, m) for t, m in brut] + \
        ['Paru cette nuit : Film trois, Film quatre', 'Superviseur : réglage changé : qualité.c2 : actif → coupe.',
         'Hacker : nouvelle version à vérifier']
r = B.ranger_avoir(avoir)
v('promesses regroupées en tête', r[0].startswith('Promesses non tenues') and 'Film rouge : la suite' in r[0] and 'F pour Exemple' in r[0], r[0])
v('à vérifier ensuite', r[1] == 'Hacker : nouvelle version à vérifier', r)
v('refus regroupés', r[2].startswith('Prises refusées avant le remplacement') and 'Route 2' in r[2] and 'Tom' in r[2] and 'Gris-Souris' in r[2], r[2])
v('superviseur puis paru cette nuit puis le reste', r[3].startswith('Superviseur') and r[4].startswith('Paru cette nuit') and r[5].startswith('Animés'), r)
v('rien de perdu', len(r) == 6)
v('aucune ligne vide « : nouvelle version »', not [x for x in r if x.startswith(' :')])

# plafond : choix manuels qui remplissent la nuit
now = time.time()
etat = {'nuit': PN.debut_nuit(now).strftime('%Y-%m-%d'), 'envois': [], 'refus': []}
for i in range(12):
    etat['envois'].append({'quand': now, 'file': 'a-choisir', 'classe': 'manuel', 'genre': 'film', 'go': 55, 'titre': 'F%d' % i})
etat['envois'].append({'quand': now, 'file': 'remplacements-langue', 'classe': 'defaut', 'genre': 'saison', 'go': 80, 'titre': 'Série exemple S07'})
for f, c in (('file-remux', 'qualite'), ('series-montee', 'qualite'), ('a-choisir', 'qualite')):
    etat['refus'].append({'quand': now, 'file': f, 'classe': c, 'genre': 'film', 'raison': 'plafond'})
p = T + '/plafond.json'; json.dump(etat, open(p, 'w'))
os.environ['PLAFOND_NUIT_ETAT'] = p
l = PN.ligne_bilan(now, p)
v('ligne du plafond : choix manuels', l and 'tes choix (12 films, 660 Go) remplissaient à eux seuls la nuit' in l, l)
v('ligne du plafond : reports nommés', l and 'la file des remux' in l and 'montées de qualité des séries' in l and 'reportés à la nuit prochaine' in l, l)
etat['envois'] = etat['envois'][:2]; json.dump(etat, open(p, 'w'))
l2 = PN.ligne_bilan(now, p)
v('peu de choix manuels : phrase habituelle', l2 and 'tes choix' not in l2 and 'plafond atteint' in l2, l2)

# Foyer : une parenthèse par sorte
d = {'arr': {'films': [(1, 'Film un'), (2, 'Film deux')], 'episodes': {(9, 'tv', 'Série exemple'): [1] * 32}, 'films_ameliores': [], 'episodes_ameliores': {}}}
perso = {'demandes': ['Film un', 'Film deux'], 'prevenus': [], 'episodes': []}
f, _ = B.ligne_foyer(d, perso)
v('Foyer : la série dans la parenthèse des épisodes', f.startswith('Foyer : 2 films et 32 épisodes (Série exemple) arrivés'), f)
print('bilan-nuit-ordre : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
