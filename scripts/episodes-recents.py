#!/usr/bin/env python3
"""Nouveaux épisodes des séries suivies : rattrapage léger et notification à l'arrivée (19/12/2026, demande de jmorin).

Le RSS de Sonarr (C411, TorrentLeech) prend normalement l'épisode dans les minutes qui suivent sa sortie. Ce script couvre les trous :
release absente du RSS, première release hors cache AllDebrid (liste noire 48 h de hors-cache.py), RSS d'un indexeur coupé par le
quota de prises (V1-12), panne d'un indexeur.

Périmètre : séries Sonarr surveillées de la bibliothèque AllDebrid (/data/library/tv ; le Trident en « Local » n'est pas concerné),
épisodes surveillés, diffusés depuis moins de 7 jours, sans fichier et absents de la file.
Recherche ciblée (EpisodeSearch) d'un épisode à +1 h, +3 h, +6 h, +12 h après la diffusion, puis une fois par 24 h jusqu'à 7 jours.
Garde-fous : 3 recherches par passage, 12 par 24 h au total ; budget Prowlarr « fond » (qualite_lib.budget_requetes, 150 req/h) ;
rien si les deux indexeurs privés ont leur RSS coupé par le quota (le reste du quota est gardé pour les demandes de jmorin).
Notifications ntfy (sujet media) : à l'arrivée du fichier (une fois) ; et une seule alerte si l'épisode manque encore 24 h après.

usage : episodes-recents.py --simuler | --appliquer | --etat      (timer media-episodes-recents, toutes les 30 min)
État : config/episodes-recents/etat.json. Retour arrière : systemctl disable --now media-episodes-recents.timer (rien d'autre à défaire).
"""
import datetime, json, os, sys
sys.path.insert(0, '/srv/media-stack/scripts/qualite')
sys.path.insert(0, '/srv/media-stack/scripts/trident')
import qualite_lib as q
from api import call

DOSSIER = '/srv/media-stack/config/episodes-recents'
ETAT = DOSSIER + '/etat.json'
HORS_CACHE = '/srv/media-stack/config/hors-cache/etat.json'
PALIERS_H = [1, 3, 6, 12]
PAR_PASSE, PAR_JOUR, FENETRE_J = 3, 12, 7
maint = datetime.datetime.now(datetime.timezone.utc)


def iso(d): return d.strftime('%Y-%m-%dT%H:%M:%SZ')
def lire(d): return datetime.datetime.fromisoformat(d.replace('Z', '+00:00'))


def charger():
    try:
        return json.load(open(ETAT, encoding='utf-8'))
    except (OSError, ValueError):
        return {'episodes': {}, 'recherches': []}


def due(ep_etat, diffusion):
    faites = [lire(x) for x in ep_etat.get('recherches', [])]
    age_h = (maint - diffusion).total_seconds() / 3600
    paliers = [p for p in PALIERS_H if p <= age_h] + list(range(24, int(age_h) + 1, 24))
    if not paliers: return False
    dernier_palier = diffusion + datetime.timedelta(hours=max(paliers))
    return not any(f >= dernier_palier for f in faites)


def rss_coupe_partout():
    try:
        p = json.load(open(HORS_CACHE, encoding='utf-8')).get('pauses') or {}
    except (OSError, ValueError):
        return False
    return 'C411' in p and 'TorrentLeech' in p


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    assert mode in ('--simuler', '--appliquer', '--etat'), 'usage : --simuler | --appliquer | --etat'
    e = charger()
    if mode == '--etat':
        print(json.dumps(e, ensure_ascii=False, indent=1)); return
    simu = mode == '--simuler'
    file_ids = {r.get('episodeId') for r in call('sonarr', 'GET', '/queue', params={'pageSize': 200}).get('records', [])}
    suivis = {}
    for s in call('sonarr', 'GET', '/series'):
        if not s['monitored'] or not s['path'].startswith('/data/library/'): continue
        for ep in call('sonarr', 'GET', '/episode', params={'seriesId': s['id']}):
            a = ep.get('airDateUtc')
            if not a or not ep['monitored'] or ep['seasonNumber'] == 0: continue
            d = lire(a)
            if maint - datetime.timedelta(days=FENETRE_J) <= d <= maint:
                suivis[str(ep['id'])] = (s, ep, d)
    # 1. arrivées et retards (notifications)
    for k, (s, ep, d) in suivis.items():
        nom = '%s S%02dE%02d' % (s['title'], ep['seasonNumber'], ep['episodeNumber'])
        st = e['episodes'].setdefault(k, {'nom': nom, 'diffusion': iso(d), 'recherches': []})
        if ep['hasFile'] and not e.get('initialise'):
            st['arrive'] = st['deja_present'] = iso(maint)      # déjà là au premier passage : pas de notification rétroactive
            continue
        if ep['hasFile'] and not st.get('arrive'):
            st['arrive'] = iso(maint)
            delai = (maint - d).total_seconds() / 3600
            print('arrivé :', nom, '(%.1f h après la diffusion)' % delai)
            if not simu:
                q.ntfy('Nouvel épisode : ' + nom, '%s est disponible dans Kodi (%.0f h après sa sortie).' % (nom, max(delai, 0)), 3, 'tv', categorie='ajout', **q.options_titre(s, 'tv'))
        elif not ep['hasFile'] and not st.get('alerte') and (maint - d) > datetime.timedelta(hours=24) and int(k) not in file_ids:
            st['alerte'] = iso(maint)
            print('en retard :', nom)
            if not simu:
                q.ntfy('Épisode pas encore trouvé : ' + nom, nom + " est sorti il y a plus de 24 h et n'est pas encore pris "
                       '(aucune release en cache AllDebrid). Nouvel essai automatique chaque jour pendant 7 jours.', 3, 'hourglass', categorie='probleme', **q.options_titre(s, 'tv'))
    e.setdefault('initialise', iso(maint))
    # 2. rattrapage ciblé
    e['recherches'] = [x for x in e.get('recherches', []) if maint - lire(x) < datetime.timedelta(hours=24)]
    lancees = 0
    for k, (s, ep, d) in sorted(suivis.items(), key=lambda x: x[1][2]):
        st = e['episodes'][k]
        if ep['hasFile'] or int(k) in file_ids or not due(st, d): continue
        if lancees >= PAR_PASSE or len(e['recherches']) >= PAR_JOUR:
            print('plafond de recherches atteint'); break
        if rss_coupe_partout():
            print('RSS coupé sur C411 et TorrentLeech (quota) : pas de recherche'); break
        ok, detail = q.budget_requetes(max(6, q.cout_recherche_sonarr(s, saison=ep['seasonNumber'], episode=True)), fond=True)   # anime-20261223 : cout reel (anime ~10-17)
        if not ok:
            print('budget indexeurs insuffisant :', detail); break
        print(('(simulation) ' if simu else '') + 'recherche :', st['nom'], '|', detail)
        if not simu:
            call('sonarr', 'POST', '/command', {'name': 'EpisodeSearch', 'episodeIds': [ep['id']]})
            st['recherches'].append(iso(maint)); e['recherches'].append(iso(maint))
        lancees += 1
    # ménage : épisodes sortis de la fenêtre
    for k in [k for k, v in e['episodes'].items() if maint - lire(v['diffusion']) > datetime.timedelta(days=FENETRE_J + 2)]:
        del e['episodes'][k]
    if not simu:
        os.makedirs(DOSSIER, exist_ok=True)
        tmp = ETAT + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:   # REVUE-CODE M-23 : fichier fermé avant le remplacement
            json.dump(e, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, ETAT)
    print('%d épisode(s) suivi(s), %d recherche(s) lancée(s), %d sur 24 h' % (len(suivis), lancees, len(e['recherches'])))


main()
