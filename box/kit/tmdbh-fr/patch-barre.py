#!/usr/bin/env python3
"""TMDBH-BARRE (22/12/2026) : masque la boîte de progression « Construction des lecteurs… 25 / 50 / 75 % » de TMDb Helper à chaque lecture
(aucun réglage ne la désactive : c'est un DialogProgressBG construit par la propriété p_dialog de lib/player/dialog/player.py).
La propriété renvoie un objet muet (update/close/with, attribut closing) : la logique de lecture est inchangée, seule la barre disparaît.
usage : patch-barre.py appliquer|retour|verifier PLAYER.py   (copie locale du fichier de la box ; retour = octet pour octet)"""
import ast, sys
M = '# TMDBH-BARRE'
AV = "        return ProgressDialogPersistant('TMDbHelper', f'{get_localized(32374)}...', total=4)\n"
AP = ("        " + M + " : barre de progression masquée (objet muet)\n"
      "        class _Muet(object):\n"
      "            closing = False\n"
      "            def update(self, *a, **k): return None\n"
      "            def close(self): return None\n"
      "            def __enter__(self): return self\n"
      "            def __exit__(self, *a): return None\n"
      "        return _Muet()\n")
mode, f = sys.argv[1:3]
s = open(f, encoding='utf-8').read()
if mode == 'verifier':
    print('present' if M in s else 'absent'); sys.exit(0)
if mode == 'appliquer' and M not in s:
    assert s.count(AV) == 1, 'ancre p_dialog introuvable : rien fait'; s = s.replace(AV, AP)
elif mode == 'retour':
    s = s.replace(AP, AV)
ast.parse(s); open(f, 'w', encoding='utf-8').write(s); print(mode, 'OK')
