#!/usr/bin/env python3
"""Fiches périmées du disque USB « Nouveau nom » (box AM6B+) : report de l'état vu / point de reprise vers la fiche à jour, puis retrait ciblé.
Constat du 19/12/2026 (kodi.log 18:32 et 18:57) : « Process directory '…/Dark.Matter.2024.S02E06….mkv/' does not exist » (5 dossiers Dark Matter S02E06-E10)
et « Open - Error, could not open file …S02E07…mkv ». Après le renommage du 13/12 (NOUVEAU-NOM-RENOMMAGE.md), la base garde pour chaque épisode :
  - la fiche à jour (idShow = 88 « Dark Matter », chemin « Dark Matter (2024)/Season 02/Dark Matter S02Exx.mkv ») : état vu et reprise VIDES ;
  - une ancienne ligne « episode » d'orpheline (idShow = -1, saison/épisode -1) sur l'ancien chemin à la racine de l'USB, qui porte l'état vu (14-15/11) et,
    pour E06, un point de reprise (1858,6 s / 2857,8 s). Ces lignes sont INVISIBLES par JSON-RPC (episode_view = jointure avec tvshow).
Ce script : 1) reporte playcount / lastplayed / reprise sur la fiche à jour (SetEpisodeDetails, seulement si la fiche à jour est vierge) ;
2) tente VideoLibrary.RemoveEpisode sur les anciennes lignes dont le fichier n'existe plus sur l'USB (liste lue à la box) ; JAMAIS VideoLibrary.Clean,
aucun fichier supprimé. E07 (fichier racine ENCORE présent : lien physique de la fiche à jour, même inode) et « the.institute…s02e05 » (doublon voulu) : état reporté
pour E07, aucune ligne retirée. usage : kodi-usb-fiches.py --simuler | --appliquer     (--appliquer : voir garde-fous ; KODI_VERROU_PROPRIO=1 si l'appelant tient déjà KODI-VERROU)
Garde-fous : CoreELEC vérifié, aucune lecture, System.IdleTime(600), KODI-VERROU, copie à chaud de la base vidéo (box + station), relecture."""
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
def ssh(cmd, stdin=None):
    t = '/dev/shm/kodi-usb-fiches'; os.makedirs(t, mode=0o700, exist_ok=True)
    open(t + '/pw', 'w').write(M['COREELEC_PASSWORD']); os.chmod(t + '/pw', 0o600)
    open(t + '/ap', 'w').write(f'#!/bin/sh\ncat {t}/pw\n'); os.chmod(t + '/ap', 0o700)
    try:
        r = subprocess.run(['ssh', '-o', 'ConnectTimeout=8', '-o', f'UserKnownHostsFile={PILE}/config/kodi-ssh/known_hosts', '-o', 'PubkeyAuthentication=no', '-o', 'NumberOfPasswordPrompts=1', '-o', 'LogLevel=ERROR', f'root@{H}', cmd],
                           env=dict(os.environ, SSH_ASKPASS=t + '/ap', SSH_ASKPASS_REQUIRE='force'), capture_output=True, text=True, timeout=120, input=stdin, stdin=None if stdin else subprocess.DEVNULL)
        return r.stdout
    finally:
        for f in ('pw', 'ap'):
            try: os.remove(f'{t}/{f}')
            except OSError: pass
DB = '/storage/.kodi/userdata/profiles/home/Database/MyVideos131.db'
USB = '/var/media/Nouveau nom/'
SQL = """.separator |
select o.idEpisode, o.idFile, p.strPath||f.strFilename, ifnull(f.playCount,0), ifnull(f.lastPlayed,''), ifnull(b.timeInSeconds,0), ifnull(b.totalTimeInSeconds,0)
from episode o join files f on f.idFile=o.idFile join path p on p.idPath=f.idPath left join bookmark b on b.idFile=f.idFile and b.type=1
where o.idShow=-1 and p.strPath='/var/media/Nouveau nom/' and f.strFilename like 'Dark.Matter.2024.S02E%' order by o.idFile, o.idEpisode;
"""
def main(mode):
    if 'CoreELEC' not in ssh('hostname'): sys.exit('cible non CoreELEC')
    lignes = [l.split('|') for l in ssh(f'sqlite3 -readonly {DB}', SQL).splitlines() if l]
    par_fichier = {}
    for ide, idf, chemin, pc, lp, pos, tot in lignes:
        d = par_fichier.setdefault(chemin, dict(idfile=idf, ids=[], pc=int(pc), lp=lp, pos=float(pos), tot=float(tot)))
        d['ids'].append(int(ide))
    # fiches à jour : mêmes saison/épisode, série « Dark Matter » 2024 du chemin « Nouveau nom/Dark Matter (2024)/ »
    maj = {e['episode']: e for e in rpc('VideoLibrary.GetEpisodes', {'properties': ['file', 'playcount', 'resume', 'lastplayed', 'season', 'episode']}, 120)['episodes']
           if e['file'].startswith(USB + 'Dark Matter (2024)/Season 02/')}
    ls = set(ssh(f'ls -1 "{USB}"').splitlines())
    plan = []
    for chemin, d in sorted(par_fichier.items()):
        nom = chemin[len(USB):]; ep = int(nom.split('.S02E')[1][:2])
        e = maj.get(ep)
        if e is None: print(f'E{ep:02d} : pas de fiche à jour : rien'); continue
        existe = nom in ls
        vierge = e['playcount'] == 0 and not e['lastplayed'] and e['resume']['position'] == 0
        action_etat = d['pc'] > 0 and vierge
        retrait = (not existe)
        print(f"E{ep:02d} : ancien chemin {'PRÉSENT' if existe else 'absent'} ({len(d['ids'])} ligne(s) idShow=-1), fiche à jour {e['episodeid']} {'vierge' if vierge else 'DÉJÀ RENSEIGNÉE'} ; "
              f"état à reporter : vu={d['pc']} {d['lp']} reprise={d['pos']:.1f}/{d['tot']:.1f} ; retrait des lignes : {'oui' if retrait else 'NON (fichier présent)'}")
        plan.append((ep, e['episodeid'], d, action_etat, retrait))
    if mode == '--simuler': return
    if rpc('Player.GetActivePlayers'): sys.exit('lecture en cours : rien fait')
    IM = int(os.environ.get('KODI_IDLE_MIN', '600')) if os.environ.get('KODI_VERROU_PROPRIO') == '1' else 600   # 120 seulement pour le lot durable, juste après ses propres écritures
    if not rpc('XBMC.GetInfoBooleans', {'booleans': [f'System.IdleTime({IM})']})[f'System.IdleTime({IM})']: sys.exit('activité récente (moins de %d s) : rien fait' % IM)
    propre = os.environ.get('KODI_VERROU_PROPRIO') == '1'
    TS = time.strftime('%Y%m%d-%H%M%S'); B = f'/storage/backup-claude-{TS}-usb-fiches'; ST = f'{PILE}/sauvegardes/usb-fiches/{TS}'
    if not propre:
        fd = os.open(V, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, f'kodi-usb-fiches pid {os.getpid()} {time.strftime("%F %T")}\n'.encode()); os.close(fd)
    try:
        os.makedirs(ST, exist_ok=True)
        print(ssh(f'mkdir -p {B} && sqlite3 -readonly {DB} ".backup {B}/MyVideos131.db" && ls -la {B}'))
        open(ST + '/avant.json', 'w').write(json.dumps([dict(ep=ep, nouvelle=i, ancien=d, retrait=r) for ep, i, d, a, r in plan], ensure_ascii=False, indent=1))
        for ep, i, d, a, r in plan:
            if a:
                p = {'episodeid': i, 'playcount': d['pc']}
                if d['lp']: p['lastplayed'] = d['lp']
                if d['pos'] > 0 and d['tot'] > 0: p['resume'] = {'position': d['pos'], 'total': d['tot']}
                rpc('VideoLibrary.SetEpisodeDetails', p); print(f'E{ep:02d} : état reporté sur la fiche {i}')
        for ep, i, d, a, r in plan:
            if not r: continue
            for ide in d['ids']:
                try: rpc('VideoLibrary.RemoveEpisode', {'episodeid': ide}); print(f'E{ep:02d} : ligne {ide} retirée')
                except RuntimeError as x: print(f'E{ep:02d} : ligne {ide} NON retirée (JSON-RPC : {x})')
        for ep, i, d, a, r in plan:
            e = rpc('VideoLibrary.GetEpisodeDetails', {'episodeid': i, 'properties': ['playcount', 'lastplayed', 'resume', 'file']})['episodedetails']
            print(f"contrôle E{ep:02d} : {e['playcount']} {e['lastplayed']} {e['resume']}")
    finally:
        if not propre:
            try: os.remove(V)
            except OSError: pass
if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in ('--simuler', '--appliquer'): sys.exit(__doc__.split('usage :')[1].split('\n')[0])
    main(sys.argv[1])
