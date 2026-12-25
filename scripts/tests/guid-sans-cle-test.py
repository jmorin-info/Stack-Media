#!/usr/bin/env python3
"""coherence-20261225 : la clé d'un indexeur n'est jamais écrite dans un fichier (guid masqué {secret:NOM}, reconstruit en mémoire à la prise).
Hors ligne : secrets factices dans un dossier temporaire ; Radarr simulé."""
import importlib.util, json, os, sys, tempfile, urllib.error
ICI = os.path.dirname(os.path.abspath(__file__)); RACINE = os.path.dirname(os.path.dirname(ICI))
sys.path.insert(0, RACINE + '/scripts'); sys.path.insert(0, RACINE + '/scripts/qualite')
import lib_commun as lc
import qualite_lib as Q
ok = ko = 0
def v(c, n):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC :', n)
tmp = tempfile.mkdtemp()
CLE = 'cleFACTICE0123456789abcdef'
open(tmp + '/media.env', 'w').write('C411_API_KEY=%s\nAUTRE=x\n' % CLE)
open(tmp + '/apps.env', 'w').write('RADARR_API_KEY=radarrFACTICE99\n')
lc.SECRETS = tmp
g = 'https://indexeur.exemple/api?t=get&id=90653476&apikey=' + CLE
m = Q.guid_masque(g)
v(CLE not in m, 'clé retirée'); v(m.endswith('apikey={secret:C411_API_KEY}'), 'nom de la clé gardé : ' + m)
v(Q.guid_masque(m) == m, 'masquage idempotent'); v(Q.guid_reel(m) == g, 'adresse reconstruite')
v(Q.guid_reel(g) == g, 'adresse sans repère inchangée')
inc = Q.guid_masque('https://x/api?t=get&id=1&apikey=inconnue12345')
v('inconnue12345' not in inc and '{secret:?}' in inc, 'clé inconnue retirée aussi'); v(Q.guid_reel(inc) is None, 'clé inconnue : pas de reconstruction')
v(Q.guid_reel(inc.replace('{secret:?}', '{secret:?}'), 'C411') == 'https://x/api?t=get&id=1&apikey=' + CLE, 'repère ? : clé retrouvée par le nom de l\'indexeur')
v(Q.guid_masque('a1b2c3') == 'a1b2c3' and Q.guid_masque(None) is None, 'guid sans clé inchangé')
v(Q.guid_masque('https://x/dl?id=1&passkey=%s&x=2' % CLE) == 'https://x/dl?id=1&passkey={secret:C411_API_KEY}&x=2', 'passkey au milieu')
# versions-prendre : prise avec adresse reconstruite, ticket écrit sans clé
sys.argv = ['versions-prendre.py', '--appliquer']
s = importlib.util.spec_from_file_location('vp', RACINE + '/scripts/versions-prendre.py'); V = importlib.util.module_from_spec(s); s.loader.exec_module(V)
V.FILE = tmp; V.L = lambda *a: None
appels = []
def arr(meth, chemin, corps=None, delai=0):
    appels.append((meth, chemin, corps)); return {}
t = {'id': 't1', 'guid': g, 'indexerId': 3, 'genre': 'movie', 'arr_id': 1, 'release': 'X'}
V.maj(t, 'demande')
txt = open(tmp + '/t1.json').read()
v(CLE not in txt, 'ticket écrit sans la clé'); v('{secret:C411_API_KEY}' in txt, 'ticket : repère du secret')
okp, msg = V.prise(arr, t)
v(okp and appels and appels[0][2]['guid'] == g, 'POST /release avec l\'adresse réelle (en mémoire)')
# release plus en mémoire : nouvelle recherche, retrouvée par l'adresse réelle, réécrite masquée
appels.clear(); n = {'c': 0}
def arr2(meth, chemin, corps=None, delai=0):
    appels.append((meth, chemin, corps))
    if meth == 'POST' and n['c'] == 0:
        n['c'] += 1; raise urllib.error.HTTPError('u', 404, 'x', {}, None)
    if meth == 'GET':
        return [{'guid': g, 'indexerId': 3, 'title': 'X'}]
    return {}
okp, msg = V.prise(arr2, t)
v(okp and 'nouvelle recherche' in msg, 'nouvelle recherche'); v(CLE not in t['guid'], 'guid réécrit masqué')
print('guid-sans-cle : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
