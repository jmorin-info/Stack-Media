#!/usr/bin/env python3
"""tickets-maj-20261225 : forme des tickets d'amélioration lus par la page (config/demandes/data/ameliorations/*.json). Hors ligne.
Le 25/12, un « maj » écrit en TEXTE a fait répondre 500 à la page pendant 1 h 36. Vérifie : le validateur refuse un nombre en texte,
un booléen, un champ obligatoire absent, une date hors plage ; l'écriture sûre met « maj » en nombre et n'écrit rien d'invalide ;
ameliorer.ecrire_ticket n'écrit pas un ticket invalide ; et tous les tickets présents sur la station sont valides (lecture seule)."""
import glob, importlib.util, json, os, sys, tempfile
sys.path.insert(0, '/srv/media-stack/scripts/qualite')
import qualite_lib as Q
ok = ko = 0
def verif(nom, c):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', nom)

bon = {'genre': 'tv', 'id': 91, 'saison': None, 'etat': 'termine', 'message': 'x', 'debut': 1798126861, 'maj': 1798198272, 'faits': []}
verif('ticket correct : valide', Q.valider_ticket(bon) == [])
verif('maj en texte : refusé', any(e.startswith('maj') for e in Q.valider_ticket(dict(bon, maj='1798198272'))))
verif('debut en texte : refusé', any(e.startswith('debut') for e in Q.valider_ticket(dict(bon, debut='1798126861'))))
verif('booléen pour un nombre : refusé', Q.valider_ticket(dict(bon, id=True)) != [])
verif('champ obligatoire absent : refusé', Q.valider_ticket({k: v for k, v in bon.items() if k != 'faits'}) != [])
verif('date en millisecondes : refusée', Q.valider_ticket(dict(bon, maj=1798198272000)) != [])
verif('saison entière acceptée', Q.valider_ticket(dict(bon, saison=5)) == [])
verif('saison en texte : refusée', Q.valider_ticket(dict(bon, saison='5')) != [])
verif('genre inconnu : refusé', Q.valider_ticket(dict(bon, genre='serie')) != [])

T = tempfile.mkdtemp()
p = T + '/tv-91.json'
Q.ecrire_ticket_amelioration(dict(bon, maj='texte'), p, uid=os.getuid(), gid=os.getgid())
d = json.load(open(p))
verif('écriture sûre : maj réécrit en nombre', isinstance(d['maj'], int) and Q.valider_ticket(d) == [])
try:
    Q.ecrire_ticket_amelioration(dict(bon, debut='1798126861'), T + '/tv-1.json', uid=os.getuid(), gid=os.getgid()); refuse = False
except ValueError:
    refuse = True
verif('écriture sûre : ticket invalide non écrit', refuse and not os.path.exists(T + '/tv-1.json'))

s = importlib.util.spec_from_file_location('am', '/srv/media-stack/scripts/qualite/ameliorer.py')
A = importlib.util.module_from_spec(s)
try:
    s.loader.exec_module(A)
    A.TICKETS, A.UID, A.GID = T, os.getuid(), os.getgid()
    A.ecrire_ticket(dict(bon, id=7, debut='1798126861'))
    verif('ameliorer.ecrire_ticket : invalide non écrit', not os.path.exists(T + '/tv-7.json'))
    A.ecrire_ticket(dict(bon, id=8))
    verif('ameliorer.ecrire_ticket : valide écrit, maj en nombre', isinstance(json.load(open(T + '/tv-8.json'))['maj'], int))
except SystemExit:
    verif('ameliorer importable', False)

reels = glob.glob('/srv/media-stack/config/demandes/data/ameliorations/*.json')
mauvais = []
for f in reels:
    try:
        e = Q.valider_ticket(json.load(open(f)))
    except (OSError, ValueError) as x:
        e = ['illisible : %s' % type(x).__name__]
    if e:
        mauvais.append((os.path.basename(f), e))
for m in mauvais:
    print('  ticket invalide :', m)
verif('tickets de la station : tous valides (%d)' % len(reels), not mauvais)
print(f'tickets-forme : {ok} vérifications, {ko} échec(s)')
sys.exit(1 if ko else 0)
