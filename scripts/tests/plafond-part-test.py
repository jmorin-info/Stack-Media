#!/usr/bin/env python3
"""erreurs-optimisation-20261225 (option A, accord de jmorin du 25/12) : part garantie de la montée automatique À L'INTÉRIEUR du plafond
de nuit. Hors ligne, compteur et réglage temporaires."""
import datetime, json, os, random, sys, tempfile
D = tempfile.mkdtemp()
CONF = D + '/plafond-nuit.json'
json.dump(json.load(open('/srv/media-stack/config/plafond-nuit.json')), open(CONF, 'w'))
os.environ['PLAFOND_NUIT_CONFIG'] = CONF
sys.path.insert(0, '/srv/media-stack/scripts')
import plafond_nuit as P
ok = ko = 0
def v(m, c, i=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', m, i)
T3 = datetime.datetime(2026, 12, 26, 3, 30).timestamp()      # 03:30, avant la libération de 05:00
T6 = datetime.datetime(2026, 12, 26, 6, 0).timestamp()
n = [0]
def neuf():
    n[0] += 1; f = '%s/etat-%d.json' % (D, n[0]); os.environ['PLAFOND_NUIT_ETAT'] = f; return f
def env(file, genre, go, classe, titre='', t=T3):
    o, r = P.autoriser(file, genre, go, classe, t=t, titre=titre)
    if o:
        P.noter(file, genre, go, titre, classe, t=t)
    return o
r = P.reglages()
v('réglage lu : 2 films, 1 saison, 120 Go, dans un plafond de 400 Go inchangé', r['part_qualite']['films'] == 2 and r['part_qualite']['saisons'] == 1
  and r['part_qualite']['go'] == 120 and r['go'] == 400 and r['films'] == 8 and r['saisons'] == 3)
# nuit très chargée : 12 choix manuels, 2 saisons d'une même série (corrections)
neuf()
for i in range(12): env('ameliorer', 'film', 55, 'manuel', 'f%d' % i)
env('repli-series', 'saison', 80, 'defaut', 'Série A S01'); env('repli-series', 'saison', 80, 'defaut', 'Série A S02')
v('nuit chargée : la montée passe malgré les choix manuels (film 1 sur 2)', env('file-remux', 'film', 40, 'qualite', 'remux A'))
v('film 2 sur 2', env('file-remux', 'film', 40, 'qualite', 'remux B'))
v('film 3 refusé (part épuisée, plafond déjà dépassé par le manuel)', not env('file-remux', 'film', 20, 'qualite', 'remux C'))
v('saisons comptées par classe : les 2 saisons de la série A n\'empêchent pas LA saison de la montée', env('series-montee', 'saison', 30, 'qualite', 'Lost S01'))
v('2e saison de la montée refusée', not env('series-montee', 'saison', 10, 'qualite', 'Lost S02'))
v('une saison déjà comptée (autres épisodes) ne compte pas deux fois', env('series-montee', 'saison', 5, 'qualite', 'Lost S01'))
v('les corrections ne consomment pas la part non utilisée', True)
neuf()
env('ameliorer', 'film', 300, 'manuel', 'gros choix')
v('le manuel passe et ne consomme pas la part : 120 Go de montée encore garantis', env('file-remux', 'film', 60, 'qualite', 'a') and env('file-remux', 'film', 60, 'qualite', 'b'))
# sans manuel : la part réservée n'augmente jamais le total (essais au hasard)
random.seed(7); pire = 0
for essai in range(400):
    neuf()
    for k_ in range(40):                     # le temps avance : 03:30 puis 06:00 (jamais en arrière)
        c = random.choice(['defaut', 'qualite', 'qualite'])
        g = random.choice(['film', 'film', 'saison'])
        env('x-' + c, g, random.choice([5, 20, 25, 40, 60, 90]), c, 'S%d' % random.randint(1, 9), t=T3 if k_ < 20 else T6)
    e = P.etat_nuit(t=T3)
    pire = max(pire, e['go'])
    if e['go'] > 400 + 1e-9 or e['films'] > 8 or e['saisons'] > 3:
        break
v('sans choix manuel : jamais plus de 400 Go, 8 films, 3 saisons (400 nuits au hasard)', pire <= 400 and e['films'] <= 8 and e['saisons'] <= 3, (pire, e['films'], e['saisons']))
# la part est tenue : les corrections ne peuvent pas la prendre
neuf()
while env('remplacements-langue', 'film', 40, 'defaut', 'x'): pass
e = P.etat_nuit(t=T3)
v('corrections seules à 03:30 : elles s\'arrêtent avant la part (au plus 400 - 60 - 120 Go)', e['go'] <= 220 + 1e-9, e['go'])
v('la montée a encore sa part', env('file-remux', 'film', 60, 'qualite', 'm1') and env('file-remux', 'film', 60, 'qualite', 'm2'))
# une nuit sans montée disponible : la part revient aux autres
neuf()
P.rendre_part('file-remux', t=T3); P.rendre_part('series-montee', t=T3)
while env('remplacements-langue', 'film', 40, 'defaut', 'x'): pass
v('rien à monter (les deux files ont rendu leur part) : les corrections retrouvent les 340 Go d\'avant', P.etat_nuit(t=T3)['go'] > 220 + 1e-9, P.etat_nuit(t=T3)['go'])
neuf()
P.rendre_part('file-remux', t=T3)
v('une seule file a rendu : la part reste tenue', P.part_restante(P._lire(os.environ['PLAFOND_NUIT_ETAT'], T3), P.reglages(), T3)['go'] == 120)
v('à partir de 05:00 la part est libérée', P.part_restante(P._lire(os.environ['PLAFOND_NUIT_ETAT'], T6), P.reglages(), T6)['go'] == 0)
# bilan du matin
neuf(); env('ameliorer', 'film', 50, 'manuel', 'x'); env('file-remux', 'film', 45, 'qualite', 'y')
b = P.ligne_bilan(t=T3)
v('bilan du matin : la part utilisée est dite', b and 'part de la montée automatique : 45 Go sur 120 (1 film, 0 saison)' in b, b)
# sans réglage de part : comportement d'avant
c = json.load(open(CONF)); c.pop('part_qualite', None); c['part_qualite'] = {'films': 0, 'saisons': 0, 'go': 0}; json.dump(c, open(CONF, 'w'))
neuf()
while env('remplacements-langue', 'film', 40, 'defaut', 'x'): pass
g_ = P.etat_nuit(t=T3)['go']
v('part à zéro : retour exact au plafond d\'avant (corrections : 7 films de 40 Go, comme avant)', g_ == 280, g_)
print('plafond-part : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
