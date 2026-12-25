#!/usr/bin/env python3
"""Essai hors ligne de recaler-sous-titres.py (recalage-parties-20261225). Aucun conteneur, aucun réseau, aucun fichier de la médiathèque :
signaux d'énergie synthétiques. Vérifie : décalage unique retrouvé ; deux parties (coupure centrale avec plan ajouté) retrouvées, coupure
placée, répliques recalées partie par partie, verdict propre ; dérive continue (cadence) refusée ; réplique dans la zone de coupure
refusée ; répliques perdues ou chevauchées refusées ; v2 : coupure à faible écart (milieu), fin ajustée après un passage
retiré, fichier double (épisodes bout à bout, épisode absent refusé), accord de parole, SRT neuf ; lecture/écriture SRT et ASS sans rien changer d'autre que les temps ;
--appliquer n'écrase jamais ; --retour ne retire que ce qui est au journal et inchangé."""
import importlib.util, json, os, sys, tempfile
import numpy as np
T = tempfile.mkdtemp()
os.environ['RECALER_SAUV'] = T + '/sauv'
s = importlib.util.spec_from_file_location('rs', '/srv/media-stack/scripts/qualite/recaler-sous-titres.py')
RS = importlib.util.module_from_spec(s); s.loader.exec_module(RS)
ok = ko = 0
def verif(nom, c):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', nom)

rng = np.random.default_rng(7)
def signal(n):
    """énergie ressemblant à de la parole : rafales lissées."""
    x = rng.standard_normal(n)
    k = np.ones(15) / 15
    return np.convolve(x, k, 'same') * 3 + rng.standard_normal(n) * 0.2
F = 100   # trames par seconde
src = signal(1380 * F)
def rep(debuts, dur=2.0):
    return [{'i': k, 'debut': float(t), 'fin': float(t) + dur, 'texte': 'r%d' % k} for k, t in enumerate(debuts)]
debuts = list(np.arange(20, 1360, 7.3))

# 1. décalage unique de +1,25 s
cib = np.concatenate([signal(125), src])
c = RS.carte(src, cib)
verif('décalage unique : une partie', len(c['parties']) == 1 and abs(c['parties'][0]['d'] - 1.25) < 0.02)
av = rep(debuts); ap = RS.recaler(av, c)
ctl = RS.controler(src, cib, c, av, ap)
verif('décalage unique : propre', ctl['propre'] and ctl['ecart_max_s'] < 0.05)

# 2. coupure centrale : la cible commence 0,57 s plus tôt, puis a 3,37 s de plus (plan ajouté) à 543,6 s de la source
debut = src[57:]
cib2 = np.concatenate([debut[:int(543 * F)], signal(int(3.37 * F)), debut[int(543 * F):]])   # -0,57 puis +2,80
c2 = RS.carte(src, cib2)
ds = [round(p['d'], 2) for p in c2['parties']]
verif('deux parties retrouvées (-0,57 / +2,80)', len(ds) == 2 and abs(ds[0] + 0.57) < 0.02 and abs(ds[1] - 2.8) < 0.02)
verif('coupure placée à 543,6 s (± 2 s)', len(c2['coupures']) == 1 and abs(c2['coupures'][0]['t'] - 543.6) <= 2)
deb2 = [t for t in debuts if abs(t - 543.6) > 6]
av2 = rep(deb2); ap2 = RS.recaler(av2, c2)
verif('répliques recalées par partie', abs(ap2[0]['debut'] - av2[0]['debut'] + 0.57) < 0.02 and abs(ap2[-1]['debut'] - av2[-1]['debut'] - 2.8) < 0.02)
ctl2 = RS.controler(src, cib2, c2, av2, ap2)
verif('coupure centrale : propre, écart < 0,1 s', ctl2['propre'] and ctl2['ecart_max_s'] < 0.1)
uniq = RS.recaler(av2, {'parties': [{'d': -0.57}], 'coupures': []})
verif('un seul décalage (comme ffsubsync) : refusé', not RS.controler(src, cib2, c2, av2, uniq)['propre'])

# 3. réplique dans la zone d'incertitude de la coupure : refusé
av3 = rep(deb2 + [c2['coupures'][0]['t'] + 0.2]); av3.sort(key=lambda r: r['debut'])
for k, r in enumerate(av3): r['i'] = k
verif('réplique sur la coupure, non jugée : refusé', not RS.controler(src, cib2, c2, av3, RS.recaler(av3, c2))['propre'])
ap3 = RS.recaler(av3, c2, src, cib2)
z = [r for r in ap3 if r.get('zone')]
verif('réplique sur la coupure jugée sur son propre son : bon décalage', len(z) == 1 and z[0]['zone'] == 'resolue' and abs(z[0]['debut'] - (c2['coupures'][0]['t'] + 0.2) - 2.8) < 0.05)
verif('réplique sur la coupure jugée : propre', RS.controler(src, cib2, c2, av3, ap3)['propre'])
plat = np.concatenate([src[:int(530 * F)], np.zeros(int(30 * F)), src[int(560 * F):]])   # silence autour de la coupure : pas de son pour juger
c5 = RS.carte(plat, np.concatenate([plat[57:int(543 * F)], np.zeros(int(3.37 * F)), plat[int(543 * F):]]))
verif('réplique sur une coupure muette : refusé', not RS.controler(plat, np.concatenate([plat[57:int(543 * F)], np.zeros(int(3.37 * F)), plat[int(543 * F):]]), c5, av3, RS.recaler(av3, c5, plat, np.concatenate([plat[57:int(543 * F)], np.zeros(int(3.37 * F)), plat[int(543 * F):]])))['propre'])

# 4. dérive continue (cadence 25 -> 23,976) : les fenêtres ne tiennent pas un décalage constant -> refusé
idx = np.clip((np.arange(int(1380 * F * 1.0427)) / 1.0427).astype(int), 0, len(src) - 1)
cib4 = src[idx]
c4 = RS.carte(src, cib4)
av4 = rep(debuts)
verif('dérive continue : refusée', not RS.controler(src, cib4, c4, av4, RS.recaler(av4, c4))['propre'])

# 5. contrôles des répliques
perdu = ap[:-1]
verif('réplique perdue : refusé', 'répliques perdues ou dupliquées' in RS.controler(src, cib, c, av, perdu)['motifs'])
chev = [dict(r) for r in ap]; chev[3]['fin'] = chev[4]['debut'] + 1
verif('nouveau chevauchement : refusé', any('chevauchement' in m for m in RS.controler(src, cib, c, av, chev)['motifs']))
vad = np.zeros(int(1400 / 0.03), dtype=np.uint8)
verif('hors parole : 100 % sans parole détectée', RS.hors_parole(av, vad) == 100.0)

# 6. SRT et ASS : seuls les temps changent
srt = '1\n00:00:01,000 --> 00:00:02,500\n<i>Bonjour</i>\n\n2\n00:01:00,250 --> 00:01:03,000\nDeux\nlignes\n'
r = RS.lire_st(srt, 'srt')
verif('SRT lu', len(r) == 2 and r[1]['debut'] == 60.25 and r[1]['texte'] == 'Deux\nlignes')
nv = [dict(x, debut=x['debut'] + 1.5, fin=x['fin'] + 1.5) for x in r]
out = RS.ecrire_st(srt, 'srt', nv)
verif('SRT réécrit (temps seuls)', '00:00:02,500 --> 00:00:04,000' in out and '<i>Bonjour</i>' in out and out.count('\n') == srt.count('\n'))
ass = '[Script Info]\nTitle: x\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\nDialogue: 0,0:00:05.10,0:00:07.00,Default,,0,0,0,,{\\i1}Salut, toi{\\i0}\nComment: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,note\n'
ra = RS.lire_st(ass, 'ass')
verif('ASS lu (virgules du texte gardées)', len(ra) == 1 and ra[0]['debut'] == 5.1 and ra[0]['texte'] == '{\\i1}Salut, toi{\\i0}')
oa = RS.ecrire_st(ass, 'ass', [dict(ra[0], debut=4.53, fin=6.43)])
verif('ASS réécrit (temps seuls)', 'Dialogue: 0,0:00:04.53,0:00:06.43,Default,,0,0,0,,{\\i1}Salut, toi{\\i0}' in oa and 'Comment: 0,0:00:01.00' in oa)
verif('format reconnu', RS.format_de('x.srt', srt) == 'srt' and RS.format_de('x.txt', ass) == 'ass')

SEUIL_T = 0.3
def _erreur(f):
    try:
        f(); return False
    except SystemExit:
        return True

# 8. version 2 (recalage-v2-20261225)
# 8a. coupure à faible écart (0,2 s) : réplique dessus -> milieu des deux décalages, propre
cib8 = np.concatenate([src[:int(700 * F)], signal(20), src[int(700 * F):]])          # 0 puis +0,20
c8 = RS.carte(src, cib8)
av8 = rep(sorted([t for t in debuts if abs(t - 700) > 6] + [700.1])); [r.update(i=k) for k, r in enumerate(av8)]
ap8 = RS.recaler(av8, c8)
z8 = [r for r in ap8 if r.get('zone')]
verif('écart faible : réplique sur la coupure au milieu, résolue', len(c8['coupures']) == 1 and z8 and all(r['zone'] == 'resolue' and r.get('zone_motif') == 'ecart-faible' for r in z8)
      and all(abs(r['debut'] - 700.1 - 0.1) < 0.03 for r in z8 if abs(r['debut'] - 700.2) < 1))
ctl8 = RS.controler(src, cib8, c8, av8, ap8)
verif('écart faible : propre, sous 0,3 s', ctl8['propre'] and ctl8['ecart_max_s'] < SEUIL_T)
# 8b. passage retiré : la fin d'une réplique d'avant la coupure ne déborde plus sur la suivante (début intact)
cib9 = np.concatenate([src[:int(600 * F)], src[int(606 * F):]])                       # 6 s retirées à 600 s
c9 = RS.carte(src, cib9)
av9 = rep([t for t in debuts if t < 590] + [596.0, 607.5] + [t for t in debuts if t > 615]); [r.update(i=k) for k, r in enumerate(av9)]
av9[[r['debut'] for r in av9].index(596.0)]['fin'] = 603.0
ap9 = RS.recaler(av9, c9, src, cib9)
k9 = [r['debut'] for r in av9].index(596.0)
verif('passage retiré : fin ajustée, début intact', ap9[k9].get('fin_ajustee') and abs(ap9[k9]['debut'] - 596.0) < 0.05 and ap9[k9]['fin'] < ap9[k9 + 1]['debut'])
verif('passage retiré : aucun nouveau chevauchement', RS.chevauchements(ap9) <= RS.chevauchements(av9))
# 8c. fichier double : deux épisodes source bout à bout ; la cible a perdu la fin du 1er (90 s) et le début du 2e (100 s)
e1, e2 = signal(1300 * F), signal(1300 * F)
srcd = np.concatenate([e1, e2]); bornes = [(0.0, 1300.0), (1300.0, 2600.0)]
cibd = np.concatenate([signal(150), e1[:int(1210 * F)], e2[int(100 * F):]])          # +1,5 ; puis 1,5 - 90 - 100 = -188,5
cd = RS.carte(srcd, cibd, bornes=bornes)
dd = sorted({round(p['d'], 1) for p in cd['parties']})
verif('fichier double : chaque épisode retrouvé (+1,5 / -188,5)', any(abs(x - 1.5) < 0.05 for x in dd) and any(abs(x + 188.5) < 0.05 for x in dd))
verif('fichier double : sans les bornes, le 2e épisode est hors de portée', not any(abs(p['d'] + 188.5) < 0.05 for p in RS.carte(srcd, cibd)['parties']))
avd = rep([t for t in np.arange(20, 2580, 7.3) if not (1205 <= t <= 1405)]); [r.update(i=k) for k, r in enumerate(avd)]
apd = RS.recaler(avd, cd, srcd, cibd)
ctld = RS.controler(srcd, cibd, cd, avd, apd)
verif('fichier double : propre, sous 0,3 s', ctld['propre'] and ctld['ecart_max_s'] < SEUIL_T)
cibx = np.concatenate([signal(150), e1[:int(1210 * F)], signal(1200 * F)])           # 2e épisode absent du fichier
cx = RS.carte(srcd, cibx, bornes=bornes)
verif('fichier double : épisode absent de la cible -> refusé', not RS.controler(srcd, cibx, cx, avd, RS.recaler(avd, cx, srcd, cibx))['propre'])
# 8d. accord de parole et SRT neuf
vs = (np.convolve(rng.standard_normal(200), np.ones(5) / 5, 'same') > 0).astype(np.uint8); vc = np.concatenate([np.zeros(10, dtype=np.uint8), vs])
verif('accord de parole : bon décalage 1, mauvais moins', RS.accord_parole(vs, vc, 0.3, 0.3, 3.0) == 1.0 and RS.accord_parole(vs, vc, 0.3, 0.0, 3.0) < 0.9)
verif('accord de parole : rien à comparer -> None', RS.accord_parole(np.ones(100, dtype=np.uint8), vc, 0.0, 0.0, 1.0) is None and RS.accord_parole(None, vc, 0, 0, 1) is None)
sn = RS.srt_de([{'debut': 1.0, 'fin': 2.0, 'texte': '{\\i1}Un{\\i0}\\Ndeux'}, {'debut': 1301.5, 'fin': 1303.0, 'texte': 'Trois'}])
verif('SRT neuf (fichier double) : numéros, temps, balises retirées', sn.startswith('1\n00:00:01,000 --> 00:00:02,000\nUn\ndeux\n') and '2\n00:21:41,500 --> 00:21:43,000\nTrois' in sn)
verif('fichier double : nombre de sources et de sous-titres différent refusé', _erreur(lambda: RS.main(['--simuler', '--source-audio', 'a.wav', 'b.wav', '--cible', 'c.wav', '--sous-titres', 'a.srt'])))

# 7. --appliquer n'écrase jamais ; --retour
deja = T + '/deja.srt'; open(deja, 'w').write('x')
verif('--appliquer : sortie existante refusée', RS.main(['--appliquer', '--source-audio', 'a.wav', '--cible', 'b.wav', '--sous-titres', 'c.srt', '--sortie', deja]) == 2)
verif('--retour : absent du journal, rien fait', RS.retour(deja) == 3 and os.path.exists(deja))
import hashlib
RS.journal({'action': 'ecrit', 'sortie': deja, 'sha256': hashlib.sha256(b'x').hexdigest()})
verif('--retour : retiré et gardé en copie', RS.retour(deja) == 0 and not os.path.exists(deja) and os.listdir(T + '/sauv/retires'))
autre = T + '/autre.srt'; open(autre, 'w').write('y')
RS.journal({'action': 'ecrit', 'sortie': autre, 'sha256': hashlib.sha256(b'z').hexdigest()})
verif('--retour : fichier modifié depuis, rien fait', RS.retour(autre) == 4 and os.path.exists(autre))

lot1 = T + '/lot-a.srt'; open(lot1, 'w').write('a')
RS.journal({'action': 'ecrit', 'lot': 'L1', 'sortie': lot1, 'sha256': hashlib.sha256(b'a').hexdigest()})
garde = T + '/autre-lot.srt'; open(garde, 'w').write('b')
RS.journal({'action': 'ecrit', 'lot': 'L2', 'sortie': garde, 'sha256': hashlib.sha256(b'b').hexdigest()})
verif('--retour --lot : retire le lot, et seulement lui', RS.main(['--retour', '--lot', 'L1']) == 0 and not os.path.exists(lot1) and os.path.exists(garde))
print(f'recaler-sous-titres : {ok} vérifications, {ko} échec(s)')
sys.exit(1 if ko else 0)
