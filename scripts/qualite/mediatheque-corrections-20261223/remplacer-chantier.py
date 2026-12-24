#!/usr/bin/env python3
"""Remplacement par le chantier remplacements-langue (sans le modifier) de saisons précises, de jour (chantier mediatheque-corrections-20261223 ;
accord de jmorin : « ok go pour les trois »).

Appelle remplacements-langue.py passage() tel quel (conditions, budget des indexeurs, prises/h, verrou commun, « garder mon choix »,
cache, lecture chez le débrideur + ffprobe, prise, import, vérification après import, journal, état, tuile). Seule adaptation, pour une
saison SANS FICHIER (The Innocent 2021 S01 : ses 8 anciens fichiers étaient The Innocents 2018, rangés le 23/12 sous leur propre fiche) :
  - état « avant » = les anciens fichiers relevés avant le déplacement (qualité, définition, langues : la nouvelle version ne doit rien
    perdre par rapport à eux), durée de référence = durée OFFICIELLE seule (l'ancienne durée était celle d'une autre série) ;
  - rien n'est attendu dans la corbeille (aucun ancien fichier n'est remplacé) : la vérification après import ne cherche pas d'ancien
    fichier (sinon elle retrouverait les copies de la nuit du 23/12 et un « --retour » remettrait de mauvais fichiers).
usage : remplacer-chantier.py --simuler | --appliquer  --ids serie:ID:S[,serie:ID:S]"""
import importlib.util, json, sys
sys.dont_write_bytecode = True
_s = importlib.util.spec_from_file_location('rl', '/srv/media-stack/scripts/qualite/remplacements-langue.py')
RL = importlib.util.module_from_spec(_s); _s.loader.exec_module(RL)
A, Q = RL.A, RL.Q
AVANT = '/var/lib/autre-service/sauvegardes/mediatheque-corrections-20261223/avant/sonarr-serie%d.json'
VIDES = {(52, 1)}

_etat = RL.etat_saison_actuel
def etat_saison_actuel(sonarr, s, num):
    et = _etat(sonarr, s, num)
    if et or (s['id'], num) not in VIDES:
        return et
    d = json.load(open(AVANT % s['id']))
    off = {e['id']: (e.get('runtime') or 0) * 60 for e in sonarr('GET', '/episode?seriesId=%d' % s['id']) if e['seasonNumber'] == num}
    eps = {e['episodeFileId']: e for e in d['episodes'] if e['seasonNumber'] == num and e.get('episodeFileId')}
    fichiers, res, src, tiers, langs = [], [], [], [], set()
    for f in d['episodefile']:
        e = eps[f['id']]; q = f['quality']['quality']; mi = f.get('mediaInfo') or {}
        res.append(Q.classe_resolution(mi.get('resolution'), q['name']) or RL.classe_res(q.get('resolution')))
        src.append(RL.rang_source(q['name'])); tiers.append(A.tier_ep(q['name'], q.get('resolution'), mi))
        langs |= Q.codes_fichier(mi.get('audioLanguages'))
        fichiers.append({'episode_id': e['id'], 'e': e['episodeNumber'], 'fichier_id': -f['id'], 'chemin': f['path'], 'nom': '',
                         'taille': 0, 'duree': 0, 'qualite': q['name'], 'officielle': off.get(e['id'], 0)})
    print('  saison vide : état « avant » relevé avant déplacement (%d fichiers, %dp, langues %s), durée officielle seule' % (len(fichiers), min(res), '+'.join(sorted(langs))))
    return {'res': min(res), 'src': min(src), 'tier': min(tiers), 'langues': langs, 'fichiers': fichiers, 'episodes': sorted(off),
            'libelle': A.lib_q(d['episodefile'][0]['quality']['quality']['name'], d['episodefile'][0]['quality']['quality'].get('resolution')),
            'locales': langs, 'min': min(tiers), 'max': max(tiers), 'manquants': 0}
RL.etat_saison_actuel = etat_saison_actuel

_verif = RL.verifier_apres
def verifier_apres(genre, ex, nouveaux):
    if any(x['fichier_id'] < 0 for x in ex['avant']['fichiers']):
        ex['restants'] = ex['avant']['fichiers']          # aucun ancien fichier remplacé : rien à chercher dans la corbeille
    return _verif(genre, ex, nouveaux)
RL.verifier_apres = verifier_apres

if __name__ == '__main__':
    a = sys.argv[1:]
    if len(a) != 3 or a[0] not in ('--simuler', '--appliquer') or a[1] != '--ids':
        sys.exit(__doc__)
    ids = set(a[2].split(','))
    assert all(x.startswith('serie:') for x in ids)
    sys.exit(RL.passage(a[0] == '--appliquer', False, 0, len(ids), ids) or 0)
