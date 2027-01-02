#!/usr/bin/env python3
"""Essai HORS Kodi de script.infos.techniques (faux xbmc / xbmcgui / xbmcaddon / xbmcvfs, faux /sys, fausse route station). Aucune box touchée.
usage : python3 -I scripts/tests/infos-techniques-test.py"""
import http.server, json, os, sys, tempfile, threading, time, types
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")   # essais-racine-20261227 : racine essayable (arbre de travail), défaut inchangé

KIT = PILE + '/plan/am6b/kit/script.infos.techniques'
R = tempfile.mkdtemp(prefix='it-racine-')
def ecrire(p, t):
    os.makedirs(os.path.dirname(R + p), exist_ok=True); open(R + p, 'w').write(t)
for p, t in {'/sys/class/display/mode': '2160p23hz\n', '/sys/class/amhdmitx/amhdmitx0/disp_mode': 'VIC:93', '/sys/class/amhdmitx/amhdmitx0/attr': ',422,12bit',
             '/sys/class/amhdmitx/amhdmitx0/hdmi_hdr_status': 'DolbyVision-Std', '/sys/class/amhdmitx/amhdmitx0/frac_rate_policy': '1',
             '/sys/class/amdolby_vision/dv_video_on': '1', '/sys/class/thermal/thermal_zone0/temp': '51500\n',
             '/sys/class/vdec/vdec_status': 'drop count : 3\n frame count : 5026\n', '/proc/loadavg': '1 1 1',
             '/proc/meminfo': 'MemTotal: 3890508 kB\nMemFree: 393652 kB\nMemAvailable: 1146412 kB\n',
             '/etc/os-release': 'NAME="CoreELEC"\nID="coreelec"\nVERSION="21.3-Omega_avdvplus_R10_20260905215525"\n',
             '/proc/stat': 'cpu  100 0 100 800 0 0 0\n',
             '/proc/net/dev': 'Inter-|a\n face |b\n  lo: 1 1 0 0 0 0 0 0 1 1\n wlan0: 1000000 10 0 0 0 0 0 0 5 5\n'}.items():
    ecrire(p, t)
os.environ['INFOS_TECH_RACINE'] = R

IL = {'Player.Filenameandpath': 'smb://10.0.0.10/trident/films/Cinderella (2015)/Cinderella (2015) [Remux-2160p][DV HDR10][TrueHD Atmos 7.1][HEVC]-X.mkv',
      'Player.Filename': 'Cinderella (2015) [Remux-2160p][DV HDR10][TrueHD Atmos 7.1][HEVC]-X.mkv', 'Player.Folderpath': 'smb://10.0.0.10/trident/films/Cinderella (2015)/',
      'Player.Process(videowidth)': '3840', 'Player.Process(videoheight)': '2160', 'VideoPlayer.VideoCodec': 'hevc', 'Player.Process(videodecoder)': 'am-h265',
      'Player.Process(pixformat)': 'yuv420p10', 'Player.Process(videofps)': '23.976', 'VideoPlayer.HdrType': 'dolbyvision', 'Player.Duration(secs)': '6600',
      'VideoPlayer.AudioCodec': 'truehd', 'VideoPlayer.AudioLanguage': 'eng', 'VideoPlayer.AudioChannels': '8', 'Player.CacheLevel': '42',
      'System.BuildVersion': '21.3 (21.3.0) Git:x', 'VideoPlayer.UniqueID(tmdb)': '100', 'Player.Time(secs)': '4005', 'System.ProfileName': 'home'}
RPC = {'Player.GetProperties': {'currentaudiostream': {'index': 0, 'name': 'TrueHD Atmos 7.1', 'codec': 'truehd', 'language': 'eng', 'channels': 8},
       'audiostreams': [{}, {}], 'subtitleenabled': True, 'currentsubtitle': {'index': 1, 'name': 'Français (PGS)', 'language': 'fre'}, 'subtitles': [{}, {}, {}],
       'currentvideostream': {'width': 3840, 'height': 2160, 'codec': 'hevc'}},
       'Settings.GetSettingValue': {'value': True}}
xbmc = types.ModuleType('xbmc'); xbmc.LOGINFO = xbmc.LOGWARNING = 1
xbmc.getInfoLabel = lambda l: IL.get(l, ''); xbmc.getCondVisibility = lambda e: e == 'Player.Passthrough'
xbmc.executeJSONRPC = lambda j: json.dumps({'result': RPC.get(json.loads(j)['method'], {})}); xbmc.log = lambda *a: None
class Mon:
    def abortRequested(self): return False
    def waitForAbort(self, t): time.sleep(min(t, .05)); return False
xbmc.Monitor = Mon
class Pl:
    def isPlayingVideo(self): return True
xbmc.Player = Pl
class Addon:
    def __init__(self, i=None): pass
    def getSetting(self, k): return {'service_url': 'http://127.0.0.1:18481', 'service_token': 'jeton-essai'}.get(k, '')
    def getAddonInfo(self, k): return KIT
xa = types.ModuleType('xbmcaddon'); xa.Addon = Addon
xv = types.ModuleType('xbmcvfs'); xv.Stat = lambda p: types.SimpleNamespace(st_size=lambda: 60365763562)
xg = types.ModuleType('xbmcgui'); xg.ACTION_PREVIOUS_MENU = 10; xg.ACTION_NAV_BACK = 92
class WXD:
    def __init__(self, *a, **k): self.p = {}; self.ferme = False
    def setProperty(self, k, v): self.p[k] = v
    def close(self): self.ferme = True
    def doModal(self):
        self.onInit(); time.sleep(0.6); self.onAction(types.SimpleNamespace(getId=lambda: 92)); self.onClose()
xg.WindowXMLDialog = WXD
for n, m in (('xbmc', xbmc), ('xbmcaddon', xa), ('xbmcvfs', xv), ('xbmcgui', xg)): sys.modules[n] = m
sys.path.insert(0, KIT + '/resources/lib')

class H(http.server.BaseHTTPRequestHandler):
    def log_message(*a): pass
    def do_GET(s):
        import urllib.parse as up
        bon = s.headers.get('Authorization') == 'Bearer jeton-essai'
        u = up.urlsplit(s.path); q = up.parse_qs(u.query); code = 200
        if bon and u.path == '/api/tv/lumiere-atmos':      # atmos-tv-20270102 : station factice (film 100 calculé, les autres non)
            SERVIS.append(s.path)
            if q.get('tmdb') == ['100']:
                corps = {'lumiere': {'pointe_max': 1000, 'moyenne_film': 52, 'debut_s': 0, 'duree_s': 7200, 'pas_s': 10, 'pointe': [200 + i for i in range(720)],
                                     'moyenne': [50] * 720, 'parts': [{'t': 900 * k, 'moyenne': 40 + k, 'pointe': 300 + k} for k in range(8)], 'plus_claire': {'t': 4000, 'pointe': 1000}},
                         'atmos': {'objets': 11, 'duree_s': 7200, 'tranche_s': 30}}
            else:
                code, corps = 404, {'erreur': 'pas encore calculé pour ce film'}
        elif bon and u.path == '/api/tv/atmos' and q.get('tmdb') == ['100']:
            SERVIS.append(s.path); t = int(q['t'][0]); k = t // 30 * 30
            corps = {'t0': k, 'par_seconde': [[7, 3, 2, 2, 4, 3]] * 30}
        else:
            ok = bon and s.path.startswith('/api/qualite/fiche?nom=Cinderella')
            corps = {'trouve': True, 'dv': '7-FEL', 'hdr': 'HDR10', 'hauteur': 2160, 'codec': 'hevc', 'taille_ok': True} if ok else {'trouve': False}
        s.send_response(code); s.end_headers()
        s.wfile.write(json.dumps(corps).encode())
SERVIS = []
srv = http.server.HTTPServer(('127.0.0.1', 18481), H); threading.Thread(target=srv.serve_forever, daemon=True).start()

import collecte
c = collecte.Collecteur(lancer_iw=lambda: 'Connected to 20:23\n\tfreq: 5240.0\n\tsignal: -64 dBm\n\ttx bitrate: 720.5 MBit/s\n')
c.passe(); time.sleep(0.5)
ecrire('/proc/net/dev', 'Inter-|a\n face |b\n  lo: 1 1 0 0 0 0 0 0 1 1\n wlan0: 3500000 10 0 0 0 0 0 0 5 5\n'); ecrire('/proc/stat', 'cpu  150 0 150 850 0 0 0\n')
cartes = c.passe()
for k, v in cartes.items(): print('=== ' + k); print(v)
tout = '\n'.join(cartes.values())
for attendu in ('3840x2160 (4K UHD)', 'HEVC (H.265)', 'profil 7 · FEL', 'BL + EL + RPU', 'Dolby Atmos', 'Dolby TrueHD', 'actif (flux envoyé tel quel)', 'bitstream Dolby TrueHD',
                'image (PGS / VobSub)', 'YCbCr 4:2:2', '12 bits', '2160p', '23,976 Hz', 'oui (DolbyVision-Std)', '3 sur 5026', '42 %', '-64 dBm', '720 Mbit/s', '52 °C', '67 %', 'H  (fichier sur disque)',
                '56,2 Go', 'CoreELEC 21.3-Omega', 'Kodi 21.3', 'Wi-Fi'):
    assert attendu in tout, 'manque : ' + attendu
assert 'Débit réseau' in tout and 'Mbit/s (wlan0)' in tout
# --- atmos-tv-20270102 : page « Lumière et sons »
for k in ('lumiere', 'sons'): assert cartes.get(k), 'page 2 vide : ' + k
assert cartes['lumiere_dispo'] == '1'
for attendu in ('profil 7 · FEL', 'Pointe du film : 1 000 nits', 'Moyenne du film : 52 nits', 'Moment le plus clair : 1 h 06 (1 000 nits)', 'Par huitième du film',
                '8/8  dès 1 h 45', 'Maintenant : pointe 600 nits', 'jusqu\'à 11 à la fois', '7 objets actifs', 'en hauteur : 3', 'à gauche : 2 · à droite : 2', 'vers l\'écran : 4 · vers le fond : 3'):
    assert attendu in cartes['lumiere'] + '\n' + cartes['sons'], 'manque : ' + attendu + '\n' + cartes['lumiere'] + cartes['sons']
n0 = len(SERVIS); c.passe(); assert len(SERVIS) == n0, 'aucune requête de plus dans la même tranche'
IL['Player.Time(secs)'] = '4040'; c.passe(); assert len(SERVIS) == n0 + 1, 'nouvelle tranche : une requête'
IL['VideoPlayer.UniqueID(tmdb)'] = '300'                      # film non calculé (404) : rien n'est affiché, et pas de redemande avant 30 s
c9 = collecte.Collecteur(); c9.passe(); r9 = c9.passe(); n1 = len(SERVIS)
assert r9['lumiere'] == '' and r9['sons'] == '' and r9['lumiere_dispo'] == '', 'film non calculé : rien'
c9.passe(); assert len(SERVIS) == n1 + 0 or len(SERVIS) == n1, 'pas de redemande'
IL['VideoPlayer.UniqueID(tmdb)'] = '100'; IL['System.ProfileName'] = 'Enfants'             # profil Enfants : jamais
ce = collecte.Collecteur(); n2 = len(SERVIS); re_ = ce.passe(); assert re_['lumiere'] == '' and re_['lumiere_dispo'] == '' and len(SERVIS) == n2, 'profil Enfants : rien, aucune requête'
IL['System.ProfileName'] = 'home'; IL['VideoPlayer.UniqueID(tmdb)'] = ''                    # tmdb inconnu : rien
assert collecte.Collecteur().passe()['lumiere'] == '', 'sans tmdb : rien'
IL['VideoPlayer.UniqueID(tmdb)'] = '100'; IL['Player.Time(secs)'] = '4005'
import lumiere_sons as LS
assert LS.texte_lumiere(None, '', 0) == '' and LS.texte_sons(None, None) == ''
assert 'pas de mesure ici' in LS.texte_sons({'objets': 3}, None)
# provenance / purs
assert collecte.provenance('plugin://plugin.video.stream.alldebrid/?x').startswith('A') and collecte.provenance('smb://h/a.mkv').startswith('H')
assert collecte.dv_decrire('8')[1].startswith('BL + RPU') and collecte.dv_decrire('') is None
# station muette : le panneau reste affichable
srv.shutdown(); c2 = collecte.Collecteur(); c2.passe(); time.sleep(5); assert 'station injoignable' in c2.fiche.get('etat', '') or c2.fiche.get('etat') == 'station injoignable', c2.fiche
c2.passe()
# fenêtre : ouverture, rafraîchissement, Retour ferme, fil arrêté
import fenetre
w = fenetre.Fenetre()
w.doModal(); w.fermer_fil()
assert w.ferme and 'it.lumiere' in w.p and 'it.video' in w.p and 'it.box' in w.p and not w._fil.is_alive(), 'fenêtre'
w2 = fenetre.Fenetre(); A = lambda i: types.SimpleNamespace(getId=lambda: i)
w2.onAction(A(7)); assert 'it.page' not in w2.p, 'rien à basculer sans calcul'
w2._derniere['lumiere_dispo'] = '1'; w2.onAction(A(7)); assert w2.p['it.page'] == '2'; w2.onAction(A(7)); assert w2.p['it.page'] == '1'
w2.onAction(A(92)); assert w2.ferme
print('\nTOUS LES ESSAIS PASSENT')
