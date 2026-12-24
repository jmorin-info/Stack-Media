#!/usr/bin/env python3
"""patch-tmdbh.py verifier|appliquer|retour RACINE : correctif TMDBH-FR (20/12/2026) de plugin.video.themoviedb.helper 6.22.8.
RACINE = dossier de l'add-on (ou copie locale de son arbre resources/tmdbhelper/lib/...). Pose le module addon/fr_format.py (copie de fr_format.py du kit)
et 3 insertions à marqueur « TMDBH-FR » : monitor/common.py (propriétés de fenêtre), items/listitem.py (propriétés des rangées),
monitor/listitemfinaliser.py (notes et récompenses). Idempotent ; « retour » rend les fichiers d'origine à l'octet près (remplacement inverse) et retire le module.
Sortie de « verifier » : « present » ou « absent » (une ligne par élément), code 0."""
import os, sys, shutil
KIT = os.path.dirname(os.path.abspath(__file__))
LIB = 'resources/tmdbhelper/lib'
IMP = ("try: from tmdbhelper.lib.addon.fr_format import %s as _fr  # TMDBH-FR\n"
       "%sexcept Exception: _fr = lambda %s: %s  # TMDBH-FR\n")
def imp(ind, nom, args, ret): return ind + IMP % (nom, ind, args, ret)
PATCHS = [
    ('monitor/common.py',
     "    def set_property(self, key, value):\n        key = f'{self.property_prefix}.{key}'\n",
     "    def set_property(self, key, value):\n" + imp('        ', 'fr_val', 'k, v', 'v').replace('_fr = lambda k, v: v', '_fr = lambda k, v: v') + "        value = _fr(key, value)  # TMDBH-FR\n        key = f'{self.property_prefix}.{key}'\n"),
    ('items/listitem.py',
     "        listitem.setProperties({k: f'{v}' for k, v in self.infoproperties.items() if v not in (None, '')})\n",
     imp('        ', 'fr_dict', 'd', 'd') + "        listitem.setProperties({k: f'{v}' for k, v in _fr(self.infoproperties).items() if v not in (None, '')})  # TMDBH-FR\n"),
    ('monitor/listitemfinaliser.py',
     "            self.listitem.setProperties(ratings)\n",
     imp('            ', 'fr_dict', 'd', 'd') + "            self.listitem.setProperties(_fr(ratings))  # TMDBH-FR\n"),
]
MOD = 'addon/fr_format.py'
def lire(p):
    with open(p, encoding='utf-8') as f: return f.read()
def main():
    mode, racine = sys.argv[1], sys.argv[2]
    base = racine if os.path.isdir(os.path.join(racine, 'resources')) else racine
    L = os.path.join(base, LIB)
    etat = []
    for f, ancien, nouveau in PATCHS:
        p = os.path.join(L, f); t = lire(p)
        if mode == 'appliquer' and nouveau not in t:
            assert t.count(ancien) == 1, '%s : point d\'insertion introuvable (version de TMDb Helper changée ?)' % f
            open(p, 'w', encoding='utf-8').write(t.replace(ancien, nouveau)); t = lire(p)
        elif mode == 'retour' and nouveau in t:
            open(p, 'w', encoding='utf-8').write(t.replace(nouveau, ancien)); t = lire(p)
        etat.append('%s : %s' % (f, 'present' if nouveau in t else 'absent'))
    pm = os.path.join(L, MOD)
    if mode == 'appliquer': shutil.copyfile(os.path.join(KIT, 'fr_format.py'), pm)
    elif mode == 'retour' and os.path.exists(pm): os.remove(pm)
    ok = os.path.exists(pm) and lire(pm) == lire(os.path.join(KIT, 'fr_format.py'))
    etat.append('%s : %s' % (MOD, 'present' if ok else 'absent'))
    print(' | '.join(etat))
main()
