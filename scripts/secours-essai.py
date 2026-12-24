#!/usr/bin/env python3
"""MODE SECOURS : essai réel sur la box SANS éteindre le PC (20/12/2026).
« PC injoignable » est simulé côté box (adresse de test 192.0.2.1 pour la sonde, propriété de fenêtre qui expire seule au bout de 30 min), puis le bouton
Lecture de la fiche est appelé (RunPlugin ... action=secours_fiche) sur un titre LIBRE présent dans le compte AllDebrid (Tears of Steel, Blender) :
lecture directe HTTPS pendant ~12 s, arrêt, relevé (mode d'écran, codecs, délai de démarrage, point de reprise), puis l'état de la fiche (reprise, vu,
dernière lecture) est RESTAURÉ et le mode normal remis.
Garde-fous : unité media-lot-soir-20261220 inactive ; Player.GetActivePlayers vide ET System.IdleTime(600) (la box n'est pas utilisée) ; KODI-VERROU pris
pour toute la durée ; rien d'autre n'est modifié (ni profil, ni CEC, ni Clean).
usage : secours-essai.py --simuler | --appliquer [--titre "Tears of Steel"]"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request

PILE = '/srv/media-stack'; V = PILE + '/KODI-VERROU'; ID = 'plugin.video.stream.alldebrid'
sys.path.insert(0, PILE + '/scripts')
import verrous; verrous.sigterm()


def sec(k, f):
    for l in open(f'{PILE}/secrets/{f}', encoding='utf-8'):
        if l.startswith(k + '='):
            return l.split('=', 1)[1].strip().strip('"\'')


H = sec('COREELEC_HOST', 'media.env')
AUTH = 'Basic ' + base64.b64encode(f"{sec('KODI_WEB_USER', 'apps.env')}:{sec('KODI_WEB_PASSWORD', 'apps.env')}".encode()).decode()
LOG = []


def log(*a):
    l = time.strftime('%F %T ') + ' '.join(str(x) for x in a); LOG.append(l); print(l, flush=True)


import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); import lib_commun as lc
def rpc(m, p=None, delai=20):
    return lc.kodi_rpc(m, p, timeout=delai)      # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire, erreurs claires


def kodi_send(action):
    d = tempfile.mkdtemp(dir='/dev/shm'); os.chmod(d, 0o700)
    try:
        open(d + '/pw', 'w').write(sec('COREELEC_PASSWORD', 'media.env')); os.chmod(d + '/pw', 0o600)
        open(d + '/ap', 'w').write(f"#!/bin/sh\ncat '{d}/pw'\n"); os.chmod(d + '/ap', 0o700)
        env = dict(os.environ, SSH_ASKPASS=d + '/ap', SSH_ASKPASS_REQUIRE='force')
        subprocess.run(['ssh', '-o', 'ConnectTimeout=8', '-o', f'UserKnownHostsFile={PILE}/config/kodi-ssh/known_hosts', '-o', 'PubkeyAuthentication=no',
                        '-o', 'PreferredAuthentications=password,keyboard-interactive', '-o', 'NumberOfPasswordPrompts=1', '-o', 'LogLevel=ERROR',
                        f'root@{H}', f"kodi-send --action='{action}' >/dev/null 2>&1"], env=env, capture_output=True, timeout=30)
    finally:
        subprocess.run(['rm', '-rf', d])


def libre():
    try:
        return rpc('Player.GetActivePlayers') == [] and rpc('XBMC.GetInfoBooleans', {'booleans': ['System.IdleTime(600)']})['System.IdleTime(600)'] is True
    except Exception as e:
        log('box muette :', e); return False


def infos(*cles):
    return rpc('XBMC.GetInfoLabels', {'labels': list(cles)})


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    titre = sys.argv[sys.argv.index('--titre') + 1] if '--titre' in sys.argv else 'Tears of Steel'
    if mode not in ('--simuler', '--appliquer'):
        sys.exit(__doc__)
    if subprocess.run(['systemctl', 'is-active', '--quiet', 'media-lot-soir-20261220']).returncode == 0:
        sys.exit('media-lot-soir-20261220 actif : aucune écriture ni lecture de test')
    films = rpc('VideoLibrary.GetMovies', {'filter': {'field': 'title', 'operator': 'is', 'value': titre},
                                           'properties': ['file', 'resume', 'playcount', 'lastplayed', 'runtime']}).get('movies', [])
    if not films:
        sys.exit('titre absent de la bibliothèque : ' + titre)
    f = films[0]; avant = {k: f[k] for k in ('resume', 'playcount', 'lastplayed')}
    log('fiche', f['movieid'], f['file'].split('/')[-1][:70], 'avant =', avant)
    if not libre():
        sys.exit('box pas au repos (lecture en cours ou touche < 10 min) : report')
    if mode == '--simuler':
        print('(simulation : rien lancé)'); return 0
    if os.path.exists(V):
        sys.exit('KODI-VERROU tenu : ' + open(V).read().strip())
    fd = os.open(V, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, f'secours-essai pid {os.getpid()} {time.strftime("%F %T")}\n'.encode()); os.close(fd)
    rc = 1
    try:
        if not libre():
            sys.exit('box plus au repos après la pose du verrou')
        n0 = len(infos('System.BuildVersion'))
        kodi_send(f'RunPlugin(plugin://{ID}/?action=secours_test&hote=192.0.2.1)'); time.sleep(5)
        actif = infos('Window(Home).Property(secours.actif)')['Window(Home).Property(secours.actif)']
        log('secours.actif (PC simulé injoignable) =', repr(actif))
        t0 = time.time()
        kodi_send(f'RunPlugin(plugin://{ID}/?action=secours_fiche&dbtype=movie&dbid={f["movieid"]})')
        t_joueur = t_image = None
        while time.time() - t0 < 45:
            if rpc('Player.GetActivePlayers'):
                t_joueur = t_joueur or time.time() - t0
                p = rpc('Player.GetProperties', {'playerid': 1, 'properties': ['time']})
                if (p['time']['seconds'] > 0 or p['time']['milliseconds'] > 300) and t_image is None:
                    t_image = time.time() - t0
                    break
            time.sleep(0.25)
        log('délai : lecteur ouvert %s s ; image en lecture %s s (depuis la commande)' % (t_joueur and round(t_joueur, 1), t_image and round(t_image, 1)))
        if t_image is None:
            log('ÉCHEC : la lecture n\'a pas démarré')
        else:
            time.sleep(10)
            item = rpc('Player.GetItem', {'playerid': 1, 'properties': ['file', 'title']})['item']
            log('fichier lu :', item.get('file', '')[:8] + '… (hôte ' + item.get('file', '').split('/')[2].split('.')[-3:][0] + '…)' if item.get('file', '').startswith('http') else item.get('file'))
            i = infos('System.ScreenMode', 'VideoPlayer.VideoCodec', 'VideoPlayer.VideoResolution', 'VideoPlayer.AudioCodec', 'VideoPlayer.AudioChannels',
                      'Player.Process(video.fps)', 'Player.Process(audio.channels)', 'Player.Process(video.decoder)', 'Player.Process(video.source.hdr.type)')
            log('relevé :', json.dumps(i, ensure_ascii=False))
            pos = rpc('Player.GetProperties', {'playerid': 1, 'properties': ['time', 'totaltime']})
            log('position à l\'arrêt :', pos['time'], 'sur', pos['totaltime'])
            rpc('Player.Stop', {'playerid': 1})
            time.sleep(8)
            apres = rpc('VideoLibrary.GetMovieDetails', {'movieid': f['movieid'], 'properties': ['resume', 'playcount', 'lastplayed']})['moviedetails']
            log('fiche après l\'arrêt : reprise', apres['resume'], 'vu', apres['playcount'], 'dernière lecture', apres['lastplayed'])
            rc = 0 if apres['resume'].get('position', 0) >= 8 else 2
    finally:
        try:
            if rpc('Player.GetActivePlayers'):
                rpc('Player.Stop', {'playerid': 1}); time.sleep(5)
            rpc('VideoLibrary.SetMovieDetails', {'movieid': f['movieid'], 'resume': avant['resume'], 'playcount': avant['playcount'], 'lastplayed': avant['lastplayed']})
            r = rpc('VideoLibrary.GetMovieDetails', {'movieid': f['movieid'], 'properties': ['resume', 'playcount', 'lastplayed']})['moviedetails']
            log('fiche restaurée :', {k: r[k] for k in ('resume', 'playcount', 'lastplayed')}, 'identique à avant :', all(r[k] == avant[k] for k in avant))
            kodi_send(f'RunPlugin(plugin://{ID}/?action=secours_test)'); time.sleep(4)
            log('mode normal remis : secours.actif =', repr(infos('Window(Home).Property(secours.actif)')['Window(Home).Property(secours.actif)']))
        finally:
            try:
                os.remove(V)
            except OSError:
                pass
            open(PILE + '/plan/am6b/secours-essai-20261220.log', 'a', encoding='utf-8').write('\n'.join(LOG) + '\n')
    return rc


if __name__ == '__main__':
    sys.exit(main())
