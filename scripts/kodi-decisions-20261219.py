#!/usr/bin/env python3
"""Décisions de jmorin du 19/12/2026 côté Kodi (A-FAIRE-BOX-REGISTRE.md, ajout de 12:55) : retraits ciblés de fiches d'épisodes, actualisation Arrow, scan ciblé Pokémon.
usage : kodi-decisions-20261219.py --simuler | --appliquer     JAMAIS VideoLibrary.Clean ; aucun fichier supprimé ; état vu/reprise vérifié (tous à 0 : abandon sinon).
--appliquer : CoreELEC, aucune lecture, 120 s d'inactivité, KODI-VERROU ; copie à chaud de la base vidéo du profil home + advancedsettings sur la box."""
import base64, json, os, subprocess, sys, time, urllib.request
PILE = '/srv/media-stack'
V = PILE + '/KODI-VERROU'
def env(f):
    d = {}
    for l in open(f'{PILE}/secrets/{f}', encoding='utf-8'):
        if '=' in l and not l.startswith('#'):
            k, v = l.rstrip('\n').split('=', 1); d[k] = v
    return d
A, M = env('apps.env'), env('media.env'); H = M['COREELEC_HOST']
AUTH = base64.b64encode(f"{A['KODI_WEB_USER']}:{A['KODI_WEB_PASSWORD']}".encode()).decode()
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); import lib_commun as lc
def rpc(m, p=None, t=60):
    return lc.kodi_rpc(m, p, timeout=t)      # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire, erreurs claires
def ssh(cmd):
    t = '/dev/shm/kodi-decisions'; os.makedirs(t, mode=0o700, exist_ok=True)
    open(t + '/pw', 'w').write(M['COREELEC_PASSWORD']); os.chmod(t + '/pw', 0o600)
    open(t + '/ap', 'w').write(f'#!/bin/sh\ncat {t}/pw\n'); os.chmod(t + '/ap', 0o700)
    try:
        r = subprocess.run(['ssh', '-o', 'ConnectTimeout=8', '-o', f'UserKnownHostsFile={PILE}/config/kodi-ssh/known_hosts', '-o', 'PubkeyAuthentication=no', '-o', 'NumberOfPasswordPrompts=1', '-o', 'LogLevel=ERROR', f'root@{H}', cmd],
                           env=dict(os.environ, SSH_ASKPASS=t + '/ap', SSH_ASKPASS_REQUIRE='force'), capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
        return r.stdout
    finally:
        for f in ('pw', 'ap'):
            try: os.remove(f'{t}/{f}')
            except OSError: pass
PROPS = ['file', 'playcount', 'resume', 'lastplayed', 'showtitle', 'season', 'episode', 'streamdetails']
def ep(i):
    try: return rpc('VideoLibrary.GetEpisodeDetails', {'episodeid': i, 'properties': PROPS})['episodedetails']
    except RuntimeError: return None      # fiche déjà retirée (par le nettoyage ciblé de la station)
# (id, morceau attendu dans le chemin) : garde-fou, le retrait n'a lieu que si le chemin correspond
RETRAITS = [(33, "Saison 4/Arrow.S04E08"), (34, "Saison 6/Arrow.S06E08.Crise.sur.Terre-X.2"), (36, "Saison 6/Arrow.S06E08.Crise.sur.Terre-X.3"), (37, "Saison 6/Arrow.S06E08.Crise.sur.Terre-X.4"),
            (38, "Saison 7/Arrow.S07E09.Elseworlds.2"), (39, "Saison 7/Arrow.S07E09.Elseworlds.3"),
            (2197, "Pokémon Saison 2 FR/Pokémon 03x2"),
            (3548, "Nouveau nom/The Institute (2025)/Season 02/The Institute S02E01"), (3549, "S02E02"), (3550, "S02E03"), (3551, "S02E04"), (3552, "S02E05")]
TOUS = list(RETRAITS)
GARDES = {2311: "Season 03/Pokémon (1997) - S03E02", **{i: "/Season 02/The Institute (2025)" for i in range(2467, 2472)}}
def main(mode):
    if rpc('Player.GetActivePlayers'): sys.exit('lecture en cours : rien fait')
    if not rpc('XBMC.GetInfoBooleans', {'booleans': ['System.IdleTime(120)']})['System.IdleTime(120)']: sys.exit('activité récente : rien fait')
    if 'CoreELEC' not in ssh('hostname'): sys.exit('cible non CoreELEC')
    global RETRAITS
    RETRAITS = [(i, b) for i, b in RETRAITS if ep(i)]
    print('déjà absentes :', [i for i, _ in globals()['TOUS'] if i not in dict(RETRAITS)])
    for i, bout in RETRAITS:
        e = ep(i); assert bout in e['file'], (i, e['file']); assert e['playcount'] == 0 and e['resume']['position'] == 0 and not e['lastplayed'], f'état à reporter pour {i}'
    for i, bout in GARDES.items():
        assert bout in ep(i)['file'], (i, 'fiche à garder introuvable')
    print('gardes ok :', len(RETRAITS), 'fiches à retirer (état vu/reprise : tous à 0), fiches à garder présentes')
    if mode == '--simuler': return
    TS = time.strftime('%Y%m%d-%H%M%S'); B = f'/storage/backup-claude-{TS}-decisions'
    fd = os.open(V, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, f'kodi-decisions pid {os.getpid()} {time.strftime("%F %T")}\n'.encode()); os.close(fd)
    try:
        print(ssh(f'mkdir -p {B} && cp -p /storage/.kodi/userdata/profiles/home/Database/MyVideos131.db {B}/ && cp -p /storage/.kodi/userdata/advancedsettings.xml {B}/ && ls {B}'))
        etat = {i: {k: ep(i)[k] for k in ('file', 'streamdetails')} for i, _ in RETRAITS}
        os.makedirs(f'{PILE}/sauvegardes/kodi-decisions', exist_ok=True); json.dump(etat, open(f'{PILE}/sauvegardes/kodi-decisions/avant-{TS}.json', 'w'), ensure_ascii=False)
        # Arrow S06E08 / S07E09 : actualisées à 13:02 (RefreshEpisode : nouveaux ids 7344 / 7345, durées 2543 s / 2552 s = 2es parties) ; plus rien à faire ici
        for i, _ in RETRAITS:
            rpc('VideoLibrary.RemoveEpisode', {'episodeid': i}); print('retiré', i)
        rpc('VideoLibrary.Scan', {'directory': 'smb://10.0.0.10/trident/series/Pokémon/Season 02/', 'showdialogs': False}); print('scan ciblé Pokémon Season 02 demandé')
        # L'Institut USB : exclusion du dossier au prochain démarrage de Kodi (advancedsettings, rien d'écrit sur l'USB)
        xml = ssh('cat /storage/.kodi/userdata/advancedsettings.xml')
        if 'The Institute \\(2025\\)' not in xml:
            nouv = xml.replace('    <excludetvshowsfromscan action="append">\n', '    <excludetvshowsfromscan action="append">\n      <regexp>/var/media/Nouveau nom/The Institute \\(2025\\)/</regexp>\n', 1)
            assert nouv != xml
            t = '/dev/shm/adv.xml'; open(t, 'w', encoding='utf-8').write(nouv)
            print('advancedsettings : exclusion posée' if _ecrire(t) else 'advancedsettings : échec')
    finally:
        os.remove(V)
def _ecrire(t):
    d = '/dev/shm/kodi-decisions'; os.makedirs(d, mode=0o700, exist_ok=True)
    open(d + '/pw', 'w').write(M['COREELEC_PASSWORD']); os.chmod(d + '/pw', 0o600)
    open(d + '/ap', 'w').write(f'#!/bin/sh\ncat {d}/pw\n'); os.chmod(d + '/ap', 0o700)
    try:
        r = subprocess.run(['ssh', '-o', f'UserKnownHostsFile={PILE}/config/kodi-ssh/known_hosts', '-o', 'PubkeyAuthentication=no', '-o', 'LogLevel=ERROR', f'root@{H}', 'cat > /storage/.kodi/userdata/advancedsettings.xml.claude-new && mv -f /storage/.kodi/userdata/advancedsettings.xml.claude-new /storage/.kodi/userdata/advancedsettings.xml'],
                           env=dict(os.environ, SSH_ASKPASS=d + '/ap', SSH_ASKPASS_REQUIRE='force'), stdin=open(t, 'rb'), capture_output=True, timeout=60)
        return r.returncode == 0
    finally:
        for f in ('pw', 'ap'):
            try: os.remove(f'{d}/{f}')
            except OSError: pass
        os.remove(t)
if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in ('--simuler', '--appliquer'): sys.exit(__doc__)
    main(sys.argv[1])
