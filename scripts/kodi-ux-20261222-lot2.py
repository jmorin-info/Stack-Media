#!/usr/bin/env python3
"""Lot 2 du 22/12/2026 (VAGUE-UX § 5, n° 20 et 21), box AM6B+. Réutilise les gardes de kodi-vague-20261222.py.
  --appliquer   n° 20 : hub Films « Sagas » -> « Sagas (suites) » (1101submenu.json), rangée « Collection du jour » -> « Sélection du jour » (homewidgets.json) ;
                n° 21 : script.infos.techniques 1.0.1 (« — » -> « inconnu », « profil non lu » raccourci).
                Gardes : aucune lecture ET IdleTime(120), KODI-VERROU, copie datée box + station, buildtemplate puis UN ReloadSkin à l'écran au repos (kodi-ecran-repos.py).
  --retour TS   remet les fichiers de la copie TS (box /storage/backup-claude-TS-vague2212, station sauvegardes/vague-20261222/TS)
Jamais de Clean, CEC, /flash, profil ; aucune lecture de fb0 (captures par kodi-capture-fb.sh seulement)."""
import sys, os, json, time, importlib.util
spec = importlib.util.spec_from_file_location('v', '/srv/media-stack/scripts/kodi-vague-20261222.py'); v = importlib.util.module_from_spec(spec); spec.loader.exec_module(v)
N = v.N; KIT = v.KIT; SUB = N + '/skinvariables-shortcut-1101submenu.json'; HW = N + '/skinvariables-shortcut-homewidgets.json'
def appliquer():
    if os.path.exists(v.V): raise SystemExit('KODI-VERROU présent : arrêt')
    v.attendre(); fd = os.open(v.V, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, ('lot2-ux-20261222 pid %d\n' % os.getpid()).encode()); os.close(fd)
    try:
        v.sauver(7, [SUB, HW, v.AD + '/script.infos.techniques'])
        sub = v.lire(SUB).decode(); assert sub.count('"label": "Sagas"') == 1, 'ancre « Sagas » introuvable'
        v.push(SUB, sub.replace('"label": "Sagas"', '"label": "Sagas (suites)"').encode()); v.log('1101submenu : Sagas (suites)')
        hw = open(KIT + '/design-v3/accueil/skinvariables-shortcut-homewidgets.json', 'rb').read(); json.loads(hw)
        assert v.lire(HW).decode().replace('Collection du jour', 'Sélection du jour') == hw.decode(), 'homewidgets de la box différent du kit v3 : arrêt'
        v.push(HW, hw); v.log('homewidgets : Sélection du jour')
        v.addon('script.infos.techniques', 7)
        v.maj_addons(['script.infos.techniques'])
        if v.repos():
            v.ssh('kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)" >/dev/null 2>&1'); v.action(); time.sleep(40)
            v.attendre(); v.repos()
            v.ssh('kodi-send --action="ReloadSkin()" >/dev/null 2>&1'); v.action(); v.log('ReloadSkin unique demandé'); time.sleep(25)
        else: v.log('écran jamais au repos : buildtemplate / ReloadSkin NON faits')
        v.log('retour arrière : %s --retour %s' % (sys.argv[0], v.TS))
    finally:
        try: os.remove(v.V)
        except OSError: pass
def retour(ts):
    d = '/storage/backup-claude-%s-vague2212' % ts
    v.attendre(); open(v.V, 'x').write('lot2-ux retour\n')
    try:
        v.ssh('rm -rf %s/script.infos.techniques; cd / && tar xf %s/avant-lot7.tar' % (v.AD, d)); v.action()
        v.ssh('kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1'); time.sleep(3)
        if v.repos(): v.ssh('kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)" >/dev/null 2>&1'); time.sleep(40); v.ssh('kodi-send --action="ReloadSkin()" >/dev/null 2>&1')
    finally: os.remove(v.V)
if __name__ == '__main__':
    m = sys.argv[1] if len(sys.argv) > 1 else ''
    if m == '--appliquer': appliquer()
    elif m == '--retour': retour(sys.argv[2])
    else: print(__doc__); sys.exit(2)
