#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Réglages d'Arctic Fuse 3 / Kodi du design v3 (22/12/2026). À LANCER PAR L'AGENT QUI A LE DROIT D'ÉCRIRE SUR LA BOX.
  --simuler            rien n'est écrit : affiche l'état actuel (JSON-RPC XBMC.GetInfoBooleans, lecture seule) et ce qui serait changé
  --appliquer          Skin.SetBool(InfoLine.movie.EnableYear), Skin.SetBool(InfoLine.tvshow.EnableYear) (année au lieu de la date complète sur la ligne d'infos),
                       Skin.Reset(InfoLine.movie.DisableDuration) (durée affichée pour les films) ; état d'avant gardé dans sauvegardes/design-v3/reglages-avant.json (première fois seulement)
  --retour             rétablit l'état d'avant (SetBool / Reset selon la copie)
  --veille             Settings.SetSettingValue screensaver.mode = screensaver.arctic.mirage (si l'add-on est installé et activé ; sinon refus clair) ; ancienne valeur gardée
  --veille-retour      screensaver.mode = valeur gardée (screensaver.xbmc.builtin.black au 22/12)
Garde : cible CoreELEC, aucune lecture, aucune entrée récente (IdleTime 120 s). Aucun redémarrage, aucun ReloadSkin (les réglages de skin s'appliquent à chaud, sans recharger)."""
import json, os, subprocess, sys
P = '/srv/media-stack'; RSSH = P + '/outils/box/kodi-rssh.sh'; RPC = P + '/outils/box/kodi-rpc.py'
SAUV = P + '/sauvegardes/design-v3'; ETAT = SAUV + '/reglages-avant.json'
REGLAGES = [('InfoLine.movie.EnableYear', True), ('InfoLine.tvshow.EnableYear', True), ('InfoLine.movie.DisableDuration', False)]


def ssh(c): return subprocess.run([RSSH, c], capture_output=True, text=True, timeout=60)
def rpc(m, p='{}'): return json.loads(subprocess.run(['python3', '-I', RPC, m, p], capture_output=True, text=True, timeout=25).stdout)


def lire_etat():
    r = rpc('XBMC.GetInfoBooleans', json.dumps({'booleans': ['Skin.HasSetting(%s)' % k for k, _ in REGLAGES]}))['result']
    return {k: bool(r['Skin.HasSetting(%s)' % k]) for k, _ in REGLAGES}


def libre():
    assert b'CoreELEC' in ssh('grep -i coreelec /etc/os-release').stdout.encode(), 'pas CoreELEC'
    assert rpc('Player.GetActivePlayers')['result'] == [], 'lecture en cours'
    assert rpc('XBMC.GetInfoBooleans', json.dumps({'booleans': ['System.IdleTime(120)']}))['result']['System.IdleTime(120)'], 'entrée récente (inactif moins de 120 s)'


def poser(k, v): return 'Skin.SetBool(%s)' % k if v else 'Skin.Reset(%s)' % k


mode = sys.argv[1] if len(sys.argv) > 1 else '--simuler'
if mode == '--simuler':
    e = lire_etat()
    for k, v in REGLAGES: print('%-34s actuel=%-5s voulu=%-5s %s' % (k, e[k], v, '' if e[k] == v else '<- changerait'))
    print('screensaver.mode :', rpc('Settings.GetSettingValue', '{"setting":"screensaver.mode"}')['result']['value'])
elif mode in ('--appliquer', '--retour'):
    libre(); e = lire_etat(); os.makedirs(SAUV, exist_ok=True)
    if mode == '--appliquer':
        if not os.path.exists(ETAT): json.dump(e, open(ETAT, 'w'), indent=1)       # première fois seulement : c'est LA référence du retour
        cibles = dict(REGLAGES)
    else:
        cibles = json.load(open(ETAT))
    acts = [poser(k, v) for k, v in cibles.items() if e.get(k) != v]
    for a in acts: print(a, ssh('kodi-send --action="%s"' % a).returncode)
    print('lu après :', lire_etat(), '(références :', cibles, ')')
elif mode in ('--veille', '--veille-retour'):
    libre()
    gard = SAUV + '/veille-avant.json'; os.makedirs(SAUV, exist_ok=True)
    cour = rpc('Settings.GetSettingValue', '{"setting":"screensaver.mode"}')['result']['value']
    if mode == '--veille':
        det = rpc('Addons.GetAddonDetails', '{"addonid":"screensaver.arctic.mirage","properties":["enabled","version"]}')
        a = det.get('result', {}).get('addon')
        if not a or not a.get('enabled'): sys.exit('add-on screensaver.arctic.mirage absent ou désactivé : l\'installer d\'abord (LISEZMOI § 6), rien n\'est changé')
        if not os.path.exists(gard): json.dump({'screensaver.mode': cour}, open(gard, 'w'))
        voulu = 'screensaver.arctic.mirage'
    else:
        voulu = json.load(open(gard))['screensaver.mode']
    print('screensaver.mode :', cour, '->', voulu); print(rpc('Settings.SetSettingValue', json.dumps({'setting': 'screensaver.mode', 'value': voulu})))
else: sys.exit('usage : --simuler | --appliquer | --retour | --veille | --veille-retour')
