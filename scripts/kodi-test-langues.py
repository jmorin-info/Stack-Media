#!/usr/bin/env python3
"""Test de lecture des règles de langue (AM6B+ / Kodi 21 / Language Preference Manager).

NE LANCE RIEN par défaut. `--lancer` ouvre UNE lecture (JSON-RPC Player.Open) : à n'utiliser que quand jmorin
a donné son accord (la TV affichera le film).  Refuse de démarrer si une lecture est déjà active.
Attend jusqu'à --delai s (20 par défaut) que l'état se stabilise : LPM agit ~2 à 4 s APRÈS le début de la lecture,
donc une lecture des propriétés dans les 3 premières secondes montre à tort « sous-titres désactivés ».
Arrête la lecture (Player.Stop) puis affiche le verdict. Secrets lus dans secrets/apps.env et media.env, jamais affichés.
usage : kodi-test-langues.py [--movieid 1072] [--audio eng] [--soustitres fre|eng|aucun] [--delai 20] (--simuler | --lancer)
        kodi-test-langues.py --matrice [--cas 716:vo,538:vf,344:anime,1204:multi]

--matrice (18/12/2026) : LECTURE SEULE, aucune lecture lancée sur la box. Vérifie les quatre règles voulues :
  vo    prise de vues réelles en VO   -> audio anglais, sous-titres FR complets
  vf    film français                 -> audio français, aucun sous-titre complet (FR forcés tolérés)
  anime animé japonais                -> audio japonais, sous-titres FR complets
  multi dessin animé occidental MULTi -> audio anglais (défaut), sous-titres FR complets
Pour chaque cas : pistes du fichier telles que Kodi les a indexées (VideoLibrary.GetMovieDetails/streamdetails),
genres, réglages Kodi lus (Settings.GetSettingValue) et réglages réels de Language Preference Manager lus sur la box
(SSH, lecture seule : cat du settings.xml du profil home). Le choix de LPM est ensuite CALCULÉ hors Kodi avec le code
de LPM 1.1.0 du banc scripts/tests/lpm-logique (rien n'est joué). Limites : streamdetails ne donne ni le drapeau
« forcé » ni « défaut » ni « original » des pistes (supposés faux) ; Kodi peut ajouter des sous-titres externes.
Code retour : 0 si tous les cas sont conformes, 1 sinon, 2 si la box ou les réglages sont illisibles.
"""
import argparse, base64, json, os, re, subprocess, sys, tempfile, time, types, urllib.request, pathlib
import xml.etree.ElementTree as ET

SEC = pathlib.Path('/srv/media-stack/secrets')
def sec(nom, fichier):
    for l in (SEC / fichier).read_text().splitlines():
        if l.startswith(nom + '='): return l.split('=', 1)[1].strip()
    sys.exit(f'secret manquant : {nom} ({fichier})')

HOTE = sec('COREELEC_HOST', 'media.env')
AUTH = 'Basic ' + base64.b64encode(f"{sec('KODI_WEB_USER','apps.env')}:{sec('KODI_WEB_PASSWORD','apps.env')}".encode()).decode()
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); import lib_commun as lc
def rpc(methode, **params):
    return lc.kodi_rpc(methode, params, timeout=15)      # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire, erreurs claires

ap = argparse.ArgumentParser()
ap.add_argument('--movieid', type=int, default=1072)
ap.add_argument('--audio', default='eng')
ap.add_argument('--soustitres', default='fre', help='fre, eng ou aucun')
ap.add_argument('--delai', type=int, default=20)
ap.add_argument('--cas', default='716:vo,538:vf,344:anime,1204:multi', help='pour --matrice : movieid:regle,... (regle = vo, vf, anime, multi)')
g = ap.add_mutually_exclusive_group(required=True)
g.add_argument('--simuler', action='store_true'); g.add_argument('--lancer', action='store_true')
g.add_argument('--matrice', action='store_true', help='lecture seule : vérifie les quatre règles sans rien lancer')
a = ap.parse_args()

# ---------------------------------------------------------------- --matrice : lecture seule
BANC = pathlib.Path('/srv/media-stack/scripts/tests/lpm-logique')
LPM_XML = '/storage/.kodi/userdata/profiles/home/addon_data/service.languagepreferencemanager/settings.xml'
KNOWN_HOSTS = '/srv/media-stack/config/kodi-ssh/known_hosts'
REGLES = {  # règle -> (audio attendu, sous-titres attendus acceptés)
    'vo': ('eng', {('fre', False)}),
    'vf': ('fre', {None, ('fre', True)}),
    'anime': ('jpn', {('fre', False)}),
    'multi': ('eng', {('fre', False)}),
}
LIBELLES = {'vo': 'prise de vues réelles VO', 'vf': 'film français', 'anime': 'animé japonais', 'multi': 'dessin animé occidental MULTi'}

def lpm_reglages_box():
    """Lit (cat) le settings.xml de LPM sur la box ; mot de passe SSH par SSH_ASKPASS (fichier 600 en /dev/shm), jamais en argument."""
    with tempfile.TemporaryDirectory(dir='/dev/shm') as d:
        pf, ask = d + '/pw', d + '/ask'
        fd = os.open(pf, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, sec('COREELEC_PASSWORD', 'media.env').encode()); os.close(fd)
        fd = os.open(ask, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o700); os.write(fd, f'#!/bin/sh\ncat {pf}\n'.encode()); os.close(fd)
        cmd = ['ssh', '-o', 'ConnectTimeout=8', '-o', 'StrictHostKeyChecking=yes', '-o', f'UserKnownHostsFile={KNOWN_HOSTS}',
               '-o', 'PubkeyAuthentication=no', '-o', 'PreferredAuthentications=password,keyboard-interactive', '-o', 'NumberOfPasswordPrompts=1',
               '-o', 'LogLevel=ERROR', f'root@{HOTE}', f"grep -qi coreelec /etc/os-release && cat '{LPM_XML}'"]
        r = subprocess.run(cmd, capture_output=True, timeout=40, stdin=subprocess.DEVNULL,
                           env={**os.environ, 'SSH_ASKPASS': ask, 'SSH_ASKPASS_REQUIRE': 'force', 'DISPLAY': os.environ.get('DISPLAY', ':0')})
    if r.returncode != 0 or b'<settings' not in r.stdout:
        raise RuntimeError(f'lecture SSH impossible (code {r.returncode})')
    return {e.get('id'): (e.text or '') for e in ET.fromstring(r.stdout.decode('utf-8'))}

def lpm_charger(cfg):
    """Charge le code de LPM 1.1.0 du banc avec des modules xbmc simulés ; renvoie une fonction de calcul."""
    for s in ET.parse(BANC / 'defaults.xml').getroot().iter('setting'):
        dflt = s.find('default'); cfg.setdefault(s.get('id'), dflt.text if dflt is not None and dflt.text else '')
    etat = {}
    xbmc = types.ModuleType('xbmc'); xbmc.LOGERROR, xbmc.LOGINFO, xbmc.LOGDEBUG = 4, 1, 0
    xbmc.log = lambda m, l=1: None; xbmc.sleep = lambda ms: None
    class Monitor:
        def __init__(s, *x): pass
        def abortRequested(s): return False
        def waitForAbort(s, t=0): return False
    class Player:
        def __init__(s, *x): pass
    xbmc.Monitor, xbmc.Player = Monitor, Player
    def jsonrpc(q):
        if 'GetActivePlayers' in q: return json.dumps({'result': [{'playerid': 1}]})
        if 'GetItem' in q: return json.dumps({'result': {'item': {'genre': etat['genre'], 'tag': []}}})
        return json.dumps({'result': {'currentaudiostream': etat['audio'][etat['aidx']], 'currentsubtitle': etat['subs'][etat['sidx']] if etat['subs'] else {},
                                      'subtitleenabled': etat['enabled'], 'audiostreams': etat['audio'], 'subtitles': etat['subs']}})
    xbmc.executeJSONRPC = jsonrpc
    xa = types.ModuleType('xbmcaddon')
    class Addon:
        def __init__(s, *x): pass
        def getSetting(s, k): return cfg.get(k, '')
        def getLocalizedString(s, i): return ''
        def getAddonInfo(s, k): return ''
    xa.Addon = Addon
    for n, m in (('xbmc', xbmc), ('xbmcaddon', xa), ('xbmcvfs', types.ModuleType('xbmcvfs')), ('xbmcgui', types.ModuleType('xbmcgui'))):
        sys.modules[n] = m
    sys.modules['xbmcvfs'].translatePath = lambda p: '/tmp/' + re.sub(r'\W', '_', p)
    sys.modules['xbmcvfs'].exists = lambda p: False
    sys.modules['xbmcgui'].Dialog = type('Dialog', (), {})
    sys.modules['xbmcgui'].WindowXMLDialog = type('W', (), {})
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(BANC / 'lib')); sys.path.insert(0, str(BANC))
    import prefutils
    prefutils.settings.readSettings()
    def calculer(audios, subs, genre, aidx):
        etat.update(audio=audios, subs=subs, aidx=aidx, sidx=0, enabled=False, genre=list(genre))
        p = prefutils.LangPrefMan_Player.__new__(prefutils.LangPrefMan_Player)
        p.LPM_initial_run_done = False; p.selected_sub_enabled = False; p.subtitlesActivated = False; p.ignore_audio_change_index_list = []
        p.isPlayingVideo = lambda: True; p.getPlayingFile = lambda: 'x.mkv'; p.getTime = lambda: 5; p.getPlayingItem = lambda: None
        def setA(i): etat['aidx'] = i
        def setS(i): etat['sidx'] = i
        def show(b): etat['enabled'] = b
        p.setAudioStream, p.setSubtitleStream, p.showSubtitles = setA, setS, show
        p.onAVStarted()
        ai, si, en = etat['aidx'], etat['sidx'], etat['enabled']
        return audios[ai]['language'], ((subs[si]['language'], subs[si]['isforced']) if (en and subs) else None)
    return calculer

def matrice():
    try:
        cas = [(int(x.split(':')[0]), x.split(':')[1]) for x in a.cas.split(',') if x.strip()]
        assert all(r in REGLES for _, r in cas)
    except Exception:
        print('--cas invalide : movieid:regle,... avec regle parmi ' + ', '.join(REGLES)); return 2
    print('Mode matrice : lecture seule, aucune lecture lancée sur la box.')
    try:
        k = {s: rpc('Settings.GetSettingValue', setting=s)['value'] for s in ('locale.audiolanguage', 'locale.subtitlelanguage', 'videoplayer.preferdefaultflag')}
        actifs = rpc('Player.GetActivePlayers')
    except Exception as e:
        print(f'Kodi injoignable ({type(e).__name__}) : rien vérifié'); return 2
    print(f"Kodi : audio préféré={k['locale.audiolanguage']}, sous-titres={k['locale.subtitlelanguage']}, préférer la piste par défaut={k['videoplayer.preferdefaultflag']} | lectures actives : {len(actifs)} (information seule)")
    try:
        cfg = lpm_reglages_box(); source = 'box (lu à l\'instant)'
    except Exception as e:
        print(f'Réglages LPM illisibles sur la box : {e}'); return 2
    print(f"LPM ({source}) : actif={cfg.get('enabled')}, audio={cfg.get('CustomAudio') if cfg.get('enableAudio') == 'true' else 'désactivé'}, "
          f"original={cfg.get('AudioOriginalPreflist') if cfg.get('enableAudioOriginalPreflist') == 'true' else 'non'}, "
          f"sous-titres conditionnels={cfg.get('CustomCondSub') if cfg.get('enableCondSub') == 'true' else 'désactivés'}")
    calculer = lpm_charger(cfg)
    ko = 0
    for mid, regle in cas:
        att_a, att_s = REGLES[regle]
        try:
            d = rpc('VideoLibrary.GetMovieDetails', movieid=mid, properties=['title', 'genre', 'streamdetails'])['moviedetails']
        except Exception as e:
            print(f'ECHEC {LIBELLES[regle]} : film {mid} illisible ({e})'); ko += 1; continue
        sd = d.get('streamdetails') or {}
        la = [s.get('language') or '' for s in sd.get('audio', [])]; ls = [s.get('language') or '' for s in sd.get('subtitle', [])]
        audios = [dict(index=i, language=l, name='', isdefault=(i == 0), isoriginal=False, isimpaired=False, channels=6, codec='ac3', bitrate=0, samplerate=48000) for i, l in enumerate(la)]
        subs = [dict(index=i, language=l, name='', isdefault=False, isforced=False, isimpaired=False) for i, l in enumerate(ls)]
        manque = []
        if att_a not in la: manque.append(f'pas de piste audio {att_a}')
        if ('fre', False) in att_s and 'fre' not in ls: manque.append('pas de sous-titre fre')
        if not audios:
            print(f'ECHEC [{regle}] {d["title"]} ({mid}) : aucune piste audio indexée par Kodi'); ko += 1; continue
        aidx = next((i for i, l in enumerate(la) if l == 'eng'), 0)   # présélection de Kodi : locale.audiolanguage=English
        try:
            res = calculer(audios, subs, d.get('genre') or [], aidx)
        except Exception as e:
            print(f'ECHEC [{regle}] {d["title"]} ({mid}) : calcul LPM impossible ({type(e).__name__}: {e})'); ko += 1; continue
        ok = res[0] == att_a and res[1] in att_s and not manque
        ko += not ok
        st = 'aucun' if res[1] is None else f"{res[1][0]}{' (forcé)' if res[1][1] else ''}"
        print(f"{'OK   ' if ok else 'ECHEC'} [{regle}] {LIBELLES[regle]} : {d['title']} ({mid}) genres={','.join(d.get('genre') or [])} "
              f"pistes audio={'/'.join(la)} sous-titres={'/'.join(ls) or 'aucun'} -> LPM choisirait audio={res[0]}, sous-titres={st} "
              f"(attendu audio={att_a}){' ; fichier : ' + ', '.join(manque) if manque else ''}")
    print(f'VERDICT MATRICE : {len(cas) - ko}/{len(cas)} règle(s) conforme(s)')
    return 0 if ko == 0 else 1

if a.matrice:
    sys.exit(matrice())

actifs = rpc('Player.GetActivePlayers')
film = rpc('VideoLibrary.GetMovieDetails', movieid=a.movieid, properties=['title'])['moviedetails']['title']
print(f'film {a.movieid} : {film} | lectures actives : {len(actifs)} | attendu : audio {a.audio}, sous-titres {a.soustitres}')
if actifs: sys.exit('REFUS : une lecture est active (jmorin regarde peut-être la TV). Attendre.')
if a.simuler: sys.exit('simulation : rien lancé. Relancer avec --lancer après accord de jmorin.')

rpc('Player.Open', item={'movieid': a.movieid})
t0 = time.time(); etat = None; stable = None
try:
    while time.time() - t0 < a.delai:
        time.sleep(1)
        try:
            pl = rpc('Player.GetActivePlayers')
            if not pl: continue
            p = rpc('Player.GetProperties', playerid=pl[0]['playerid'], properties=['currentaudiostream', 'subtitleenabled', 'currentsubtitle', 'time'])
        except RuntimeError: continue
        etat = (p['currentaudiostream'].get('language'), p['subtitleenabled'], p['currentsubtitle'].get('language'), p['currentsubtitle'].get('isforced'))
        t = round(time.time() - t0, 1)
        print(f'  t+{t:>4}s audio={etat[0]} soustitres_actifs={etat[1]} langue_st={etat[2]} force={etat[3]}')
        ok_st = (not etat[1]) if a.soustitres == 'aucun' else (etat[1] and etat[2] == a.soustitres)
        if etat[0] == a.audio and ok_st:
            stable = t; time.sleep(2); break   # une 2e lecture 2 s plus tard confirme que l'état tient
finally:
    try: rpc('Player.Stop', playerid=(rpc('Player.GetActivePlayers') or [{'playerid': 1}])[0]['playerid'])
    except Exception as e: print('arrêt :', e)
print('VERDICT : CONFORME' + (f' (état atteint à t+{stable}s)' if stable else '') if stable else f'VERDICT : NON CONFORME, dernier état {etat}')
print('Journal : ssh box « grep "Language Preference Manager" /storage/.kodi/temp/kodi.log | tail -12 »')
sys.exit(0 if stable else 1)
