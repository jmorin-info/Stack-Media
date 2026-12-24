#!/usr/bin/env python3
"""Seconde démonstration de la séance pour jmorin (19/12/2026). PRÉPARÉE, NE PAS LANCER sans le signal de l'orchestrateur (jmorin devant la TV).
  --preparer   lecture seule : relève l'état du film (John Wick : Chapitre 4, DV P7 FEL + TrueHD Atmos, jamais lu) et de etat.json -> demo-etat-avant.json (ici)
  --lancer     arme la séance (« rejouer ») puis lance le film par action=film : [ouverture][4 bandes-annonces 2160p][carton annonce][intro Dolby Element DV+Atmos][film]
               (refuse si lecture en cours, si quelqu'un navigue depuis moins de 120 s, ou si le film a un point de reprise) ; prend KODI-VERROU le temps du lancement
  --restaurer  film remis jamais lu (playcount 0, reprise 0, lastplayed vide), liste vidée, etat.json d'avant remis (séance de la semaine redevenue « due » si elle l'était)
Rien n'est écrit pendant --preparer. Aucun secret ici : les identifiants sont lus dans secrets/ à l'exécution."""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib.util
sp = importlib.util.spec_from_file_location('krpc', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kodi-rpc.py')); K = importlib.util.module_from_spec(sp); sp.loader.exec_module(K)
RSSH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kodi-rssh.sh')
AVANT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'demo-etat-avant.json')
VERROU = '/srv/media-stack/KODI-VERROU'
ETAT = '/storage/.kodi/userdata/profiles/home/addon_data/service.seance.cinema/etat.json'
TITRE = 'John Wick : Chapitre 4'


def film():
    r = K.rpc('VideoLibrary.GetMovies', {'filter': {'field': 'title', 'operator': 'is', 'value': TITRE}, 'properties': ['playcount', 'resume', 'lastplayed', 'file']})['result']['movies']
    if len(r) != 1:
        sys.exit('film introuvable ou ambigu')
    return r[0]


def box(cmd, entree=None):
    return subprocess.run([RSSH, cmd], input=entree, capture_output=True, text=True, timeout=30).stdout


def libre():
    if K.rpc('Player.GetActivePlayers')['result']:
        sys.exit('lecture en cours : rien fait')
    if not K.rpc('XBMC.GetInfoBooleans', {'booleans': ['System.IdleTime(120)']})['result']['System.IdleTime(120)']:
        sys.exit('quelqu un navigue depuis moins de 120 s : rien fait')


m = sys.argv[1] if len(sys.argv) > 1 else ''
if m == '--preparer':
    f = film()
    e = box('cat %s 2>/dev/null || echo {}' % ETAT)
    json.dump({'film': {k: f[k] for k in ('movieid', 'playcount', 'resume', 'lastplayed')}, 'etat_json': e}, open(AVANT, 'w'), ensure_ascii=False, indent=1)
    print('film', f['movieid'], 'playcount', f['playcount'], 'reprise', f['resume'], 'lastplayed', repr(f['lastplayed']))
    print('etat.json de la séance :', e.strip()[:200]); print('état relevé dans', AVANT)
elif m == '--lancer':
    libre(); f = film()
    if f['resume']['position'] > 0:
        sys.exit('le film a un point de reprise : démonstration annulée')
    if not os.path.exists(AVANT):
        sys.exit('lancer --preparer d abord')
    fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, ('demo-seance pid %d %s\n' % (os.getpid(), time.strftime('%F %T'))).encode()); os.close(fd)
    try:
        box('kodi-send --action="RunPlugin(plugin://service.seance.cinema/?action=rejouer)" >/dev/null')
        time.sleep(2)
        box('kodi-send --action="RunPlugin(plugin://service.seance.cinema/?action=film&movieid=%d)"  >/dev/null' % f['movieid'])
        print('séance lancée pour', TITRE)
    finally:
        os.remove(VERROU)
elif m == '--restaurer':
    # M-17 (REVUE-CODE 19/12) : l'id n'est plus pris en dur. Film retrouvé PAR TITRE (id relevé à --preparer comparé, écart signalé) ;
    # la lecture n'est arrêtée que si c'est la démonstration (le film ou un clip de la séance), jamais une autre lecture.
    a = json.load(open(AVANT)); f = film(); mid = f['movieid']
    if mid != a['film'].get('movieid'):
        print('NB : movieid relevé %s, movieid actuel (recherche par titre) %s : le second est utilisé' % (a['film'].get('movieid'), mid))
    if K.rpc('Player.GetActivePlayers')['result']:
        cour = (K.rpc('Player.GetItem', {'playerid': 1, 'properties': ['file']}).get('result') or {}).get('item', {}).get('file') or ''
        if cour == f['file'] or '/seance/' in cour or 'service.seance.cinema' in cour:
            K.rpc('Player.Stop', {'playerid': 1})
        else:
            print('une autre lecture est en cours (%s) : non arrêtée, restauration annulée' % cour[-60:]); sys.exit(1)
    K.rpc('Playlist.Clear', {'playlistid': 1})
    K.rpc('VideoLibrary.SetMovieDetails', {'movieid': mid, 'playcount': a['film']['playcount'], 'resume': {'position': 0, 'total': 0}, 'lastplayed': a['film']['lastplayed']})
    box('cat > %s' % ETAT, a['etat_json'])
    f = film(); print('restauré :', {k: f[k] for k in ('playcount', 'resume', 'lastplayed')})
else:
    sys.exit(__doc__)
