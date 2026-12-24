#!/usr/bin/env python3
"""Alimente la file « remux » (file-remux.py) avec la file priorisee de l'audit du 22/12/2026
(plan/AUDIT-BIBLIOTHEQUE-20261222-file.tsv) et les fichiers defectueux. N'ecrit QUE config/qualite/file-remux.json (sauvegarde datee faite avant) :
aucune recherche, aucun remplacement ; les plafonds (5 / 7 j, part de la file 3 / 7 j) et le budget de fond (<= 150 req/h) s'appliquent au
moment du passage nocturne (03:10). Ordre : prio 1 (P1 langue + fichiers tronques), 2 (P2), 3 (P3 langue inconnue, plus gros gains d'abord), 4 (P4 qualite).
usage : python3 -I file-priorisee-20261222.py --simuler | --appliquer
"""
import csv, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
import file_remux_mod as F          # charge file-remux.py (nom avec tiret)

TSV = Q.RACINE + '/plan/AUDIT-BIBLIOTHEQUE-20261222-file.tsv'
DEJA_IMPORTES = {412, 405, 404, 402, 407, 28, 822, 745}          # versions du disque importees le 22/12 (importer-existants.py)
DEFECTUEUX = {1052: 'tronque', 760: 'integrite-duree'}            # V pour Vendetta (1 h 17 / 2 h 12), Men, Women & Children (coupe ?)
MOTIF = {'P1': 'langue', 'P2': 'langue', 'P3': 'langue-inconnue', 'P4': 'qualite'}
PRIO = {'P1': 1, 'P2': 2, 'P3': 3, 'P4': 4}

def main(appliquer):
    d = F.charger(); par_id = {e['id']: e for e in d['films']}; radarr = Q.Arr('radarr'); ajoutes = []
    for i, m in DEFECTUEUX.items():
        if i in par_id:
            par_id[i].update(prio=1, motif=m, etat='attente', dernier_examen=0, message='defectueux (audit 22/12) : remplacement demande'); continue
        ajoutes.append((i, m, 1))
    for r in csv.DictReader(open(TSV), delimiter='\t'):
        i = int(r['id_radarr']); p = r['priorite']
        if i in DEJA_IMPORTES or i in DEFECTUEUX: continue
        if i in par_id:
            if par_id[i]['etat'] in ('attente', 'aucune'): par_id[i]['prio'] = min(par_id[i].get('prio', 9), PRIO[p])
            continue
        ajoutes.append((i, MOTIF[p], PRIO[p]))
    print(f'{len(d["films"])} films deja dans la file ; {len(ajoutes)} a ajouter')
    from collections import Counter
    print('par priorite :', dict(Counter(p for _, _, p in ajoutes)))
    for it in d['films']:                                        # entrees deja la
        if it['etat'] != 'attente': it.setdefault('prio', 8)       # « aucune » / « envoye » : repasse apres tout le reste
        elif it.get('motif') == 'integrite-audio' and 'prio' not in it: it['prio'] = 1
        elif it.get('motif') == 'sans-perte' and 'prio' not in it: it['prio'] = 4
        elif it.get('motif') == 'integrite-duree' and 'prio' not in it: it['prio'] = 1
    if not appliquer: print('[simulation] rien ecrit'); return
    for i, m, p in ajoutes:
        f = radarr('GET', f'/movie/{i}')
        d['films'].append({'id': i, 'titre': f['title'], 'motif': m, 'ajoute': Q.horodatage(), 'etat': 'attente', 'message': '', 'dernier_examen': 0, 'prio': p})
    F.ecrire(d); print('file ecrite :', len(d['films']), 'films')

if __name__ == '__main__':
    main('--appliquer' in sys.argv)
