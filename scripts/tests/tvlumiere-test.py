#!/usr/bin/env python3
"""Essai hors ligne de config/demandes/app/tvlumiere.py (atmos-tv-20270102) : routes /api/tv/lumiere-atmos et /api/tv/atmos, sur des données
d'exemple fabriquées dans un dossier temporaire (contrat de lumiere_atmos_contrat.py). Aucun service, aucun film réel.
usage : MEDIA_STACK_RACINE=<arbre> python3 -I scripts/tests/tvlumiere-test.py"""
import json, os, sys, tempfile
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
R = tempfile.mkdtemp(prefix='tvlumiere-')
os.environ['LUMIERE_ATMOS_RACINE'] = R
sys.path.insert(0, PILE + '/config/demandes/app')
import tvlumiere as T

echecs = []
def ok(c, n):
    print(('ok    ' if c else 'ECHEC ') + n)
    if not c: echecs.append(n)

def ecrire(p, b):
    os.makedirs(os.path.dirname(R + p), exist_ok=True); open(R + p, 'wb' if isinstance(b, bytes) else 'w').write(b)

# film 100 : courbe 2 h (7200 s) + sons 3 objets sur 60 s ; film 200 : courbe seule ; film 300 : rien
pointe = [None if i < 5 else (1000 if i == 4000 else 200 + i % 7) for i in range(7200)]
ecrire('/lumiere/r1-f1.json', json.dumps({'v': 1, 'pas_s': 1, 'debut_s': 0, 'pointe': pointe, 'moyenne': [None if p is None else p // 4 for p in pointe], 'pointe_max': 1000, 'moyenne_film': 52.4}))
ecrire('/atmos/r1-f1/index.json', json.dumps({'v': 1, 'par_s': 10, 'tranche_s': 30, 'objets': 3, 'tranches': 2, 'debut_s': 0, 'duree_s': 60}))
def objet(x, y, z): return bytes([x, y, z])
rel = objet(10, 20, 200) + objet(240, 200, 10) + objet(255, 255, 255)        # relevé : haut-gauche-écran, droite-fond-bas, muet
ecrire('/atmos/r1-f1/0000.bin', rel * 300)
ecrire('/atmos/r1-f1/0001.bin', (objet(10, 20, 20) + objet(255, 255, 255) + objet(255, 255, 255)) * 300)
ecrire('/lumiere/r2-f2.json', json.dumps({'v': 1, 'pas_s': 1, 'debut_s': 0, 'pointe': [300] * 100, 'moyenne': [80] * 100}))
films = {'a': {'id': 'r1-f1', 'tmdb_id': 100, 'titre': 'Film A', 'lumiere': {'points': 7200}, 'atmos': {'objets': 3}},
         'b': {'id': 'r2-f2', 'tmdb_id': 200, 'titre': 'Film B', 'lumiere': {'points': 100}, 'atmos': None},
         'c': {'id': 'r3-f3', 'tmdb_id': 300, 'titre': 'Film C', 'lumiere': None, 'atmos': None}}
ecrire('/index.json', json.dumps({'version': 1, 'films': films}))


class H:
    def __init__(s, path, jeton=True): s.path, s.jeton, s.rep = path, jeton, None
    def autorise_api(s): return s.jeton
    def envoyer(s, code, d, *a): s.rep = (code, d)

def appel(url, jeton=True, meth='GET'):
    h = H(url, jeton)
    r = T.route(h, meth, url.split('?')[0])
    return r, h.rep

r, rep = appel('/api/tv/lumiere-atmos?tmdb=100')
ok(r and rep[0] == 200, 'film A : 200')
d = rep[1]
l, a = d['lumiere'], d['atmos']
ok(l['pointe_max'] == 1000 and l['moyenne_film'] == 52 and l['plus_claire'] == {'t': 4000, 'pointe': 1000}, 'niveaux et moment le plus clair')
ok(len(l['parts']) == 8 and l['parts'][0]['t'] == 0 and l['parts'][1]['t'] == 900, 'huit parties')
ok(len(l['pointe']) == 720 and l['pas_s'] == 10 and l['pointe'][0] == 206 and l['pointe'][400] == 1000, 'courbe par 10 s (secondes sans mesure ignorées)')
ok(a == {'objets': 3, 'duree_s': 60, 'tranche_s': 30}, 'atmos : résumé')
ok(len(json.dumps(d)) < 20000, 'réponse courte (%d o)' % len(json.dumps(d)))
r, rep = appel('/api/tv/lumiere-atmos?tmdb=200')
ok(rep[0] == 200 and rep[1]['atmos'] is None and rep[1]['lumiere'], 'film B : courbe seule, atmos null')
r, rep = appel('/api/tv/lumiere-atmos?tmdb=300'); ok(rep[0] == 404, 'film non calculé : 404')
r, rep = appel('/api/tv/lumiere-atmos?tmdb=999'); ok(rep[0] == 404, 'film inconnu : 404')
r, rep = appel('/api/tv/atmos?tmdb=100&t=5')
ok(rep[0] == 200 and rep[1]['t0'] == 0 and len(rep[1]['par_seconde']) == 30 and rep[1]['par_seconde'][0] == [2, 1, 1, 1, 1, 1], 'sons tranche 0 : ' + str(rep[1]['par_seconde'][:1]))
r, rep = appel('/api/tv/atmos?tmdb=100&t=40'); ok(rep[0] == 200 and rep[1]['t0'] == 30 and rep[1]['par_seconde'][0] == [1, 0, 1, 0, 1, 0], 'sons tranche 1')
r, rep = appel('/api/tv/atmos?tmdb=100&t=61'); ok(rep[0] == 400, 't hors du film : 400')
r, rep = appel('/api/tv/atmos?tmdb=200&t=1'); ok(rep[0] == 404, 'film sans sons : 404')
ok(appel('/api/tv/lumiere-atmos?tmdb=100', jeton=False)[1][0] == 401, 'sans jeton : 401')
for u in ('/api/tv/lumiere-atmos?tmdb=1&chemin=/etc/passwd', '/api/tv/lumiere-atmos?tmdb=../x', '/api/tv/lumiere-atmos?tmdb=1&tmdb=2', '/api/tv/lumiere-atmos', '/api/tv/atmos?tmdb=100&t=-1', '/api/tv/atmos?tmdb=100'):
    ok(appel(u)[1][0] == 400, 'refus 400 : ' + u)
ok(appel('/api/tv/lumiere-atmos?tmdb=100', meth='POST')[0] is False and appel('/api/autre')[0] is False, 'autres routes et méthodes non prises')
# fichier illisible : 404 et jamais d'exception
ecrire('/lumiere/r2-f2.json', '{pas du json'); ok(appel('/api/tv/lumiere-atmos?tmdb=200')[1][0] == 404, 'courbe illisible : 404')
# lien symbolique refusé
os.remove(R + '/lumiere/r2-f2.json'); os.symlink('/etc/hostname', R + '/lumiere/r2-f2.json'); ok(appel('/api/tv/lumiere-atmos?tmdb=200')[1][0] == 404, 'lien symbolique : 404')
# la copie du contrat est identique à celle de scripts/qualite
ok(open(PILE + '/config/demandes/app/lumiere_atmos_contrat.py').read() == open(PILE + '/scripts/qualite/lumiere_atmos_contrat.py').read(), 'contrat : copie identique')
# branchement dans le serveur
s = open(PILE + '/config/demandes/app/serveur.py').read()
ok('import tvlumiere' in s and 'tvlumiere.route(self, "GET", chemin)' in s, 'serveur.py : route branchée')
print('\n' + ('TOUS LES ESSAIS PASSENT' if not echecs else 'ECHECS : %d' % len(echecs)))
sys.exit(1 if echecs else 0)
