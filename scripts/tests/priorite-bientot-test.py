#!/usr/bin/env python3
"""Banc de l'ordre « regardé bientôt » (intelligence-20261224, suite 1). Hors ligne : lit seulement des fichiers locaux.
Vérifie : fichier absent / périmé / interrupteur coupé -> ordre STRICTEMENT identique ; avec priorite.json : aucune inversion de classe
(seul l'ordre change à l'intérieur d'une même classe), même ensemble de titres, même nombre de titres examinés par passage (donc même
nombre de prises possibles par nuit : plafonds inchangés) ; sur la vraie file des remplacements et le vrai fichier de priorité s'ils existent."""
import json, os, sys, tempfile, time
sys.path.insert(0, '/srv/media-stack/scripts/qualite')
import qualite_lib as Q
ok = ko = 0
def verif(nom, c):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', nom)

def tri_remux(att, bt):
    return sorted(att, key=lambda e: (e.get('prio', 5), Q.rang_bientot(bt, e.get('id')), e.get('dernier_examen', 0)))
def tri_avant(att):
    return sorted(att, key=lambda e: (e.get('prio', 5), e.get('dernier_examen', 0)))
def inversions(liste, classe):
    c = [classe(x) for x in liste]
    return sum(1 for i in range(1, len(c)) if c[i] < c[i - 1])

att = [{'id': i, 'prio': p, 'dernier_examen': d} for i, p, d in [(1, 4, 10), (2, 2, 50), (3, 2, 5), (4, 4, 1), (5, 1, 99), (6, 2, 7)]]
P = {'maj': time.time(), 'ordre_par_file': {'file-remux': [4, 6, 999]}, 'titres': [{'cle': 'film-77'}, {'cle': 'serie-88'}]}
Q.BIENTOT_FORCE = P
bt = Q.bientot('file-remux')
apres = tri_remux(att, bt)
verif('classe d\'abord : aucune inversion de priorité', inversions(apres, lambda e: e['prio']) == 0)
verif('dans la classe 2, le titre « bientôt » passe en tête', [e['id'] for e in apres if e['prio'] == 2][0] == 6)
verif('dans la classe 4, le titre « bientôt » passe en tête', [e['id'] for e in apres if e['prio'] == 4][0] == 4)
verif('même ensemble de titres', sorted(e['id'] for e in apres) == sorted(e['id'] for e in att))
verif('rang par clé (film / série) après les identifiants de la file', Q.rang_bientot(bt, None, 'serie-88') == 3 + 1 and Q.rang_bientot(bt, 12345, 'x') == Q.BIENTOT_LOIN)

# absent, périmé, coupé : ordre d'avant à l'identique
Q.BIENTOT_FORCE = None
d = tempfile.mkdtemp()
Q.PRIORITE_BIENTOT, Q.REGLAGES_INTELLIGENCE = d + '/absent.json', d + '/reglages.json'
verif('fichier absent : ordre d\'avant', tri_remux(att, Q.bientot('file-remux')) == tri_avant(att))
json.dump(dict(P, maj=time.time() - 40 * 3600), open(d + '/p.json', 'w')); Q.PRIORITE_BIENTOT = d + '/p.json'
verif('fichier périmé (40 h) : ordre d\'avant', tri_remux(att, Q.bientot('file-remux')) == tri_avant(att))
json.dump(P, open(d + '/p.json', 'w'))
json.dump({'propositions': {'priorite_bientot_branchee': False}}, open(Q.REGLAGES_INTELLIGENCE, 'w'))
verif('interrupteur coupé : ordre d\'avant', tri_remux(att, Q.bientot('file-remux')) == tri_avant(att))
os.remove(Q.REGLAGES_INTELLIGENCE)
verif('frais et branché : ordre « bientôt »', tri_remux(att, Q.bientot('file-remux')) == apres)
open(d + '/p.json', 'w').write('{ illisible')
verif('fichier illisible : ordre d\'avant, sans erreur', tri_remux(att, Q.bientot('file-remux')) == tri_avant(att))

# sante-fichiers : tri stable, rien ne passe devant hors liste
Q.BIENTOT_FORCE = P
bt = Q.bientot('sante-fichiers')
lst = [('e:1', {'type': 'episode', 'tmdb': 5}, 0), ('m:2', {'type': 'movie', 'tmdb': 77}, 0), ('m:3', {'type': 'movie', 'tmdb': 9}, 0), ('e:4', {'type': 'episode', 'tmdb': 88}, 0)]
s = sorted(lst, key=lambda x: Q.rang_bientot(bt, None, ('film-%s' if x[1]['type'] == 'movie' else 'serie-%s') % x[1]['tmdb']))
verif('sante-fichiers : bientôt d\'abord, le reste dans l\'ordre d\'avant', [x[0] for x in s] == ['m:2', 'e:4', 'e:1', 'm:3'])

# vraie file et vrai fichier de priorité (lecture seule)
Q.BIENTOT_FORCE = None
Q.PRIORITE_BIENTOT = Q.RACINE + '/config/demandes/data/intelligence/anticiper/priorite.json'
Q.REGLAGES_INTELLIGENCE = d + '/aucun.json'
try:
    vraie = json.load(open(Q.DONNEES + '/file-remux.json'))['films']
    p = json.load(open(Q.PRIORITE_BIENTOT))
    Q.BIENTOT_FORCE = p
    bt = Q.bientot('file-remux')
    att = [e for e in vraie if e['etat'] in ('attente', 'aucune')]
    av, ap = tri_avant(att), tri_remux(att, bt)
    verif('vraie file : 0 inversion de classe', inversions(ap, lambda e: e.get('prio', 5)) == 0)
    verif('vraie file : même nombre par classe à chaque passage (12 examinés au plus)',
          [e.get('prio', 5) for e in av[:12]] == [e.get('prio', 5) for e in ap[:12]] and len(av) == len(ap))
    monte = [e['titre'] for e in ap[:12] if e not in av[:12]]
    print('vraie file : %d titres, %d « bientôt » dans la file ; entrent dans les 12 premiers : %s' % (len(ap), sum(1 for e in att if e['id'] in bt['ids']), ', '.join(monte[:5]) or 'aucun'))
except (OSError, ValueError, KeyError) as e:
    print('vraie file ou fichier de priorité absent (%s) : partie sautée' % type(e).__name__)
print(f'priorite-bientot : {ok} vérifications, {ko} échec(s)')
sys.exit(1 if ko else 0)
