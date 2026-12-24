#!/usr/bin/env python3
"""Essai hors Kodi du formatage français de TMDb Helper (kit/tmdbh-fr/fr_format.py) et du patch (aller-retour sur une copie). Usage : python3 -I scripts/tests/tmdbh-fr-test.py"""
import importlib.util, os, subprocess, sys, tempfile, shutil
K = '/srv/media-stack/plan/am6b/kit/tmdbh-fr'
s = importlib.util.spec_from_file_location('f', K + '/fr_format.py'); f = importlib.util.module_from_spec(s); s.loader.exec_module(f)
CAS = [(f.langues, 'English / Spanish', 'Anglais / Espagnol'), (f.langues, 'en, fr', 'Anglais, Français'), (f.langues, 'Anglais', 'Anglais'), (f.langues, 'Xyz / French', 'Xyz / Français'),
       (f.recompenses, '1 win & 4 nominations total', '1 victoire et 4 nominations'), (f.recompenses, '1 nomination total', '1 nomination'),
       (f.recompenses, 'Won 1 Oscar. 73 wins & 276 nominations total', '1 Oscar · 73 victoires et 276 nominations'), (f.recompenses, 'N/A', 'N/A'),
       (f.montant, '$2,533,083,000', '2,53 Md$'), (f.montant, '$225,000,000', '225 M$'), (f.montant, '$12,500,000', '12,5 M$'), (f.montant, '$0', '$0'), (f.montant, '2,53 Md$', '2,53 Md$'),
       (f.pays, 'Spain / United States of America', 'Espagne / États-Unis'), (f.pays, 'US', 'US')]
for fn, e, a in CAS:
    assert fn(e) == a, (fn.__name__, e, fn(e), a)
    assert fn(a) == a, ('idempotence', fn.__name__, a)
assert f.fr_val('Revenue', '$1,000,000,000') == '1 Md$' and f.fr_val('titre', 'English') == 'English' and f.fr_val('awards', None) is None
d = {'awards': '1 win total', 'x': 1}; assert f.fr_dict(d) == {'awards': '1 victoire', 'x': 1} and f.fr_dict({'x': 1}) == {'x': 1}
print('formatage :', len(CAS), 'cas, idempotence : ok')
if len(sys.argv) > 1:          # RACINE d'une copie de resources/ de TMDb Helper : aller-retour du patch
    t = tempfile.mkdtemp(); shutil.copytree(sys.argv[1] + '/resources', t + '/resources'); o = tempfile.mkdtemp(); shutil.copytree(t + '/resources', o + '/resources')
    p = lambda m: subprocess.run(['python3', '-I', K + '/patch-tmdbh.py', m, t], capture_output=True, text=True, check=True).stdout.strip()
    assert 'absent' in p('verifier'); p('appliquer'); assert 'absent' not in p('verifier'); p('appliquer'); p('retour')
    assert subprocess.run(['diff', '-r', t + '/resources', o + '/resources']).returncode == 0
    print('patch : appliquer / retour identique à l\'octet près : ok')
