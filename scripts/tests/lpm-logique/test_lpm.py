"""Test unitaire hors Kodi de la logique Language Preference Manager 1.1.0 avec les réglages réels de la box."""
import sys, types, json, re, xml.etree.ElementTree as ET
import os
HERE = os.path.dirname(os.path.abspath(__file__))
cfg = {e.get('id'): (e.text or '') for e in ET.parse(HERE + '/settings.xml').getroot()}
for s in ET.parse(HERE + '/defaults.xml').getroot().iter('setting'):
    d = s.find('default')
    cfg.setdefault(s.get('id'), d.text if d is not None and d.text else '')
LOG = []
xbmc = types.ModuleType('xbmc')
xbmc.LOGERROR, xbmc.LOGINFO, xbmc.LOGDEBUG = 4, 1, 0
xbmc.log = lambda m, l=1: LOG.append(m)
xbmc.sleep = lambda ms: None
class Monitor:
    def __init__(s, *a): pass
    def abortRequested(s): return False
    def waitForAbort(s, t=0): return False
class Player:
    def __init__(s, *a): pass
xbmc.Monitor, xbmc.Player = Monitor, Player
STATE = {}
xbmc.executeJSONRPC = lambda q: json.dumps({'result': [{'playerid': 1}]}) if 'GetActivePlayers' in q else (
    json.dumps({'result': {'item': {'genre': STATE['genre'], 'tag': []}}}) if 'GetItem' in q else json.dumps({'result': {
    'currentaudiostream': STATE['audio'][STATE['aidx']], 'currentsubtitle': STATE['subs'][STATE['sidx']] if STATE['subs'] else {},
    'subtitleenabled': STATE['enabled'], 'audiostreams': STATE['audio'], 'subtitles': STATE['subs']}}))
xa = types.ModuleType('xbmcaddon')
class Addon:
    def __init__(s, *a): pass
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
sys.path.insert(0, HERE + '/lib'); sys.path.insert(0, HERE)
import prefutils
prefutils.settings.readSettings()

def audio(i, lang, name='', default=False, orig=False):
    return dict(index=i, language=lang, name=name, isdefault=default, isoriginal=orig, isimpaired=False, channels=6, codec='ac3', bitrate=0, samplerate=48000)
def sub(i, lang, name='', forced=False, default=False):
    return dict(index=i, language=lang, name=name, isdefault=default, isforced=forced, isimpaired=False)

def run(titre, audios, subs, aidx=0, sidx=0, enabled=False, genre=('Adventure',), attendu=None):
    STATE.update(audio=audios, subs=subs, aidx=aidx, sidx=sidx, enabled=enabled, genre=list(genre))
    LOG.clear()
    p = prefutils.LangPrefMan_Player.__new__(prefutils.LangPrefMan_Player)
    p.LPM_initial_run_done = False; p.selected_sub_enabled = False; p.subtitlesActivated = False; p.ignore_audio_change_index_list = []
    calls = []
    p.isPlayingVideo = lambda: True
    p.getPlayingFile = lambda: 'x.mkv'
    p.getTime = lambda: 5
    p.getPlayingItem = lambda: None
    def setA(i): calls.append(('audio', i)); STATE['aidx'] = i
    def setS(i): calls.append(('sub', i)); STATE['sidx'] = i
    def show(b): calls.append(('show', b)); STATE['enabled'] = b
    p.setAudioStream, p.setSubtitleStream, p.showSubtitles = setA, setS, show
    p.onAVStarted()
    a = STATE['aidx']; s = STATE['sidx']; en = STATE['enabled']
    res = (audios[a]['language'], (subs[s]['language'], subs[s]['isforced']) if (en and subs) else None)
    ok = res == attendu
    print(('OK  ' if ok else 'ECHEC'), titre, '->', res, '| appels', calls)
    return ok

j_subs = [sub(0, 'eng', 'English'), sub(1, 'eng', 'English (SDH)')] + [sub(i, l, n) for i, (l, n) in enumerate([('ara','Arabic'),('bul','Bulgarian'),('chi','Chinese'),('chi','Chinese'),('chi','Chinese'),('hrv','Croatian'),('cze','Czech'),('dan','Danish'),('dut','Dutch'),('est','Estonian'),('fin','Finnish'),('fre','French')], start=2)]
ok = True
J_A = [audio(0, 'eng', 'TrueHD Atmos 7.1', True), audio(1, 'eng', 'AC-3 5.1')]
# 1. Jumanji tel que lu par ffprobe : Kodi a présélectionné le sous-titre FR (sidx 13) mais désactivé
ok &= run('Jumanji (fre idx 13, preselectionne, desactive)', J_A, j_subs, sidx=13, attendu=('eng', ('fre', False)))
ok &= run('Jumanji (sous-titre 0 selectionne, desactive)', J_A, j_subs, sidx=0, attendu=('eng', ('fre', False)))
ok &= run('Jumanji (sous-titres actifs sur EN a tort)', J_A, j_subs, sidx=0, enabled=True, attendu=('eng', ('fre', False)))
# 2. (Kodi normalise « fra » en « fre » : CSelectionStreams::Update -> ConvertToISO6392B ; le cas n'existe pas dans l'API JSON)
# 3. LIMITE CONNUE : piste FR sans code langue (nom « French ») -> LPM la traite comme « und » et prend l'EN
ok &= run('LIMITE : FR sans code langue (nom French)', J_A, [sub(0, 'eng', 'English'), sub(1, '', 'French')], attendu=('eng', ('eng', False)))
# 4. FR forcé seul + EN complet => EN
ok &= run('FR force seul + EN', J_A, [sub(0, 'fre', 'Forced', True), sub(1, 'eng', 'English')], attendu=('eng', ('eng', False)))
# 5. FR forcé + FR complet => FR complet
ok &= run('FR force + FR complet', J_A, [sub(0, 'fre', 'Forced', True), sub(1, 'fre', 'French'), sub(2, 'eng', 'English')], attendu=('eng', ('fre', False)))
# 6. audio seulement FR, FR forcés
ok &= run('VF seule + FR forces', [audio(0, 'fre', 'VF', True)], [sub(0, 'fre', 'Forced', True), sub(1, 'eng', 'English')], attendu=('fre', ('fre', True)))
ok &= run('VF seule + EN', [audio(0, 'fre', 'VF', True)], [sub(0, 'eng', 'English')], enabled=True, attendu=('fre', None))
# 7. MULTi VF par defaut + VO eng
ok &= run('MULTi (VF defaut, VO eng) + FR/EN', [audio(0, 'fre', 'VFF', True), audio(1, 'eng', 'VO')], [sub(0, 'fre', 'French'), sub(1, 'eng', 'English')], attendu=('eng', ('fre', False)))
# 8. aucun sous-titre dans la liste (course : flux pas encore enumeres) -> LPM coupe et ne reevalue plus
ok &= run('liste de sous-titres vide au moment de l\'evaluation', J_A, [], attendu=('eng', None))
print('TOUT OK' if ok else 'ECHEC GLOBAL'); sys.exit(0 if ok else 1)
