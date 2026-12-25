#!/usr/bin/env python3
"""recaler-sous-titres.py (recalage-parties-20261225) : recale un fichier de sous-titres PARTIE PAR PARTIE sur une autre version du même
épisode, quand le décalage est constant dans chaque partie et change à une coupure (coupure centrale, génériques, plan ajouté ou retiré).

Principe : les sous-titres sont minutés sur une version SOURCE (dont on a la piste audio) ; on les veut sur une version CIBLE.
  1. énergie de la piste audio (trames de 10 ms) des deux versions ;
  2. décalage local par fenêtres glissantes (corrélation normalisée, 30 s tous les 15 s) ;
  3. parties = suites de fenêtres au même décalage (à 0,08 s près) ; points isolés écartés ; décalage de chaque partie affiné sur la partie
     entière (au centième) ; coupure placée à la seconde près entre deux parties (score cumulé des deux décalages) ;
  4. chaque réplique prend le décalage de la partie où elle commence ;
  5. contrôle de sortie INDÉPENDANT de la détection : fenêtres de 10 s tous les 5 s, décalage réel mesuré autour du décalage appliqué ;
     répliques comptées avant/après (aucune perdue, dupliquée, ni nouveau chevauchement) ; répliques hors parole (détection de parole
     webrtcvad de l'image Bazarr) avant/après ; aucune réplique dans la zone d'incertitude d'une coupure.
  Verdict « propre » seulement si tous les écarts mesurés sont sous 0,3 s et tous les contrôles passent ; sinon RIEN n'est écrit.
Version 2 (recalage-v2-20261225), sur les deux causes de refus mesurées sur Shippuden 1-53 :
  - réplique sur une coupure : milieu des deux décalages quand ils diffèrent de moins de 0,3 s (erreur bornée par la moitié de l'écart) ;
    sinon énergie nettement meilleure d'un côté, ou énergie ET détection de parole d'accord avec marge ; sinon refus, comme avant ;
    fin d'une réplique qui déborde sur la suivante à cause d'un passage retiré : fin ramenée avant la suivante (jamais le début) ;
  - fichier double (deux épisodes dans une vidéo) : --source-audio et --sous-titres répétés, un par épisode dans l'ordre ; découpe
    LOGIQUE (épisodes source mis bout à bout, chacun cherché dans tout le fichier cible), un seul .srt écrit à côté ; la vidéo n'est pas touchée.
  Même seuil (0,3 s), même contrôle indépendant réplique par réplique, même refus en cas de doute.

Outils déjà sur la station : ffmpeg et webrtcvad de l'image Bazarr (conteneur jetable SANS réseau, fichiers montés en lecture seule),
numpy sur l'hôte. Aucune dépendance nouvelle. ffsubsync (Bazarr) ne sait appliquer qu'un décalage par fichier : il n'est pas utilisé ici.

usage :
  recaler-sous-titres.py --simuler   --source-audio S --cible C --sous-titres F [--json R]
  recaler-sous-titres.py --simuler   --source-audio S1 S2 --cible C --sous-titres F1 F2      (fichier double)
  recaler-sous-titres.py --appliquer --source-audio S --cible C --sous-titres F --sortie O [--json R]
  recaler-sous-titres.py --retour    --sortie O | --lot NOM   (--lot : tout ce que --appliquer --lot NOM a posé)
S et C : fichier vidéo ou .wav (16 kHz mono). --appliquer n'écrase jamais : O ne doit pas exister ; écrit O seulement si « propre » et le
note au journal (/var/lib/autre-service/sauvegardes/recaler-sous-titres/journal.jsonl). --retour déplace O (s'il est au journal et inchangé)
dans le dossier de sauvegarde. Aucun réseau."""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, wave

import numpy as np

IMAGE = os.environ.get('RECALER_IMAGE', 'lscr.io/linuxserver/bazarr:1.6.2')
SAUV = os.environ.get('RECALER_SAUV', '/var/lib/autre-service/sauvegardes/recaler-sous-titres')
TRAVAIL = os.environ.get('RECALER_TRAVAIL', '/var/tmp/recaler-sous-titres')
TRAME = 0.01                  # s par trame d'énergie
SEUIL = 0.3                   # écart maximal accepté (s)
TOL_PARTIE = 0.08             # deux fenêtres sont dans la même partie si leurs décalages diffèrent de moins de 0,08 s
Q_MIN = 0.5                   # corrélation minimale d'une fenêtre fiable
HORS_PAROLE_MARGE = 3.0       # points de pourcentage tolérés au-delà de la source


# ------------------------------------------------------------------------------------------------ signal
def enveloppe(x, taux=16000):
    n = int(taux * TRAME)
    f = x[:len(x) // n * n].astype(np.float32).reshape(-1, n)
    e = np.log1p((f ** 2).mean(1))
    return (e - e.mean()) / (e.std() + 1e-9)


def correlation(a, b):
    """Corrélation normalisée de a (court) glissé sur b. -> tableau de len(b)-len(a)+1 valeurs."""
    m, n = len(a), len(b)
    if m < 10 or n < m:
        return np.zeros(0)
    a = (a - a.mean()) / (a.std() + 1e-9)
    t = 1 << int(np.ceil(np.log2(n + m)))
    num = np.fft.irfft(np.fft.rfft(b, t) * np.conj(np.fft.rfft(a, t)), t)[:n - m + 1]
    c1 = np.concatenate([[0], np.cumsum(b)]); c2 = np.concatenate([[0], np.cumsum(b * b)])
    s = c1[m:] - c1[:-m]; s2 = c2[m:] - c2[:-m]
    sd = np.sqrt(np.maximum(s2 / m - (s / m) ** 2, 1e-12))
    return num / (m * sd)


def decalage_local(es, et, t, fen, centre, rech):
    """Décalage d (s) tel que t_cible = t_source + d, pour la fenêtre source [t, t+fen], cherché dans centre ± rech. -> (d, q)."""
    i0, i1 = int(round(t / TRAME)), int(round((t + fen) / TRAME))
    a = es[i0:i1]
    lo = max(0, int(round((t + centre - rech) / TRAME)))
    hi = min(len(et), int(round((t + fen + centre + rech) / TRAME)))
    if len(a) < (i1 - i0) * 0.9 or hi - lo < len(a):
        return None, 0.0
    c = correlation(a, et[lo:hi])
    if not len(c):
        return None, 0.0
    k = int(c.argmax())
    fin = 0.0
    if 0 < k < len(c) - 1:                       # interpolation parabolique : précision sous la trame
        y0, y1, y2 = c[k - 1], c[k], c[k + 1]
        den = y0 - 2 * y1 + y2
        fin = 0.5 * (y0 - y2) / den if den else 0.0
    return round((lo + k + fin) * TRAME - t, 3), float(c[k])


def points(es, et, fen=30.0, pas=15.0, rech=120.0, centre=None):
    """centre(t) : décalage autour duquel chercher (0 par défaut ; source faite de plusieurs épisodes : décalage grossier de l'épisode)."""
    dur = len(es) * TRAME
    return [(t, *decalage_local(es, et, t, fen, centre(t) if centre else 0.0, rech)) for t in np.arange(0.0, max(0.0, dur - fen) + 1e-9, pas)]


def centres_episodes(es, et, bornes, fen=30.0):
    """Source = plusieurs épisodes mis bout à bout (bornes : [(début, fin)] en s) ; cible = UN fichier qui les contient tous (fichier double).
    Décalage grossier de chaque épisode : trois fenêtres (25, 50, 75 %) cherchées dans TOUTE la cible ; médiane des fenêtres fiables
    (corrélation >= Q_MIN) ; None si aucune n'est fiable (l'épisode n'aura alors aucune partie et le contrôle refusera)."""
    out = []
    for b0, b1 in bornes:
        ds = []
        for f in (0.25, 0.5, 0.75):
            t = b0 + (b1 - b0 - fen) * f
            d, q = decalage_local(es, et, t, fen, len(et) * TRAME / 2 - t, len(et) * TRAME)
            if d is not None and q >= Q_MIN:
                ds.append(d)
        out.append(float(np.median(ds)) if ds else None)
    return out


def parties(pts, tol=TOL_PARTIE, qmin=Q_MIN, min_pts=2):
    """Fenêtres fiables consécutives au même décalage -> [{debut, fin, d, n}] (temps source)."""
    groupes = []
    for t, d, q in pts:
        if d is None or q < qmin:
            continue
        if groupes and abs(d - np.median(groupes[-1]['ds'])) <= tol:
            groupes[-1]['ts'].append(t); groupes[-1]['ds'].append(d)
        else:
            groupes.append({'ts': [t], 'ds': [d]})
    groupes = [g for g in groupes if len(g['ts']) >= min_pts]          # points isolés : génériques, musique répétée
    fus = []
    for g in groupes:                                                  # même décalage séparé par des points écartés : une seule partie
        if fus and abs(np.median(fus[-1]['ds']) - np.median(g['ds'])) <= tol:
            fus[-1]['ts'] += g['ts']; fus[-1]['ds'] += g['ds']
        else:
            fus.append(g)
    return [{'debut': g['ts'][0], 'fin': g['ts'][-1], 'd': float(np.median(g['ds'])), 'n': len(g['ts'])} for g in fus]


def affiner(es, et, p, fen):
    """Décalage de la partie mesuré sur toute sa longueur (au centième)."""
    lg = p['fin'] + fen - p['debut']
    d, q = decalage_local(es, et, p['debut'], lg, p['d'], 1.0)
    return (d, q) if d is not None else (p['d'], 0.0)


def similitude(es, et, t, d, fen=2.0):
    i0, i1 = int(t / TRAME), int((t + fen) / TRAME)
    j0 = int(round((t + d) / TRAME))
    a, b = es[i0:i1], et[j0:j0 + (i1 - i0)]
    if len(a) < 20 or len(b) != len(a) or j0 < 0:
        return 0.0
    a = a - a.mean(); b = b - b.mean()
    return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-9))


def coupure(es, et, p1, p2, fen, pas=0.5):
    """Instant (source) du changement de décalage entre deux parties : maximise le score cumulé ; -> (c, incertitude)."""
    t0, t1 = p1['fin'], p2['debut'] + fen
    ts = np.arange(t0, t1, pas)
    if len(ts) < 2:
        return (t0 + t1) / 2, (t1 - t0) / 2
    s1 = np.array([similitude(es, et, t, p1['d']) for t in ts]); s2 = np.array([similitude(es, et, t, p2['d']) for t in ts])
    score = np.array([s1[:k].sum() + s2[k:].sum() for k in range(len(ts) + 1)])
    k = int(score.argmax())
    proche = [i for i in range(len(score)) if score[i] >= score[k] - 0.5]          # zone d'égalité : incertitude
    c = float(ts[min(k, len(ts) - 1)] if k < len(ts) else t1)
    inc = max(1.0, (max(proche) - min(proche)) * pas / 2 + pas)
    return c, inc


def carte(es, et, fen=30.0, pas=15.0, rech=120.0, bornes=None):
    """-> {parties:[{debut, fin, d, q}], coupures:[{t, incertitude}], points}. bornes : épisodes mis bout à bout (fichier double)."""
    centre = None
    if bornes and len(bornes) > 1:
        cs = centres_episodes(es, et, bornes, fen)
        def centre(t):
            for (b0, b1), c in zip(bornes, cs):
                if b0 <= t < b1:
                    return c if c is not None else 1e9          # épisode introuvable dans la cible : aucune fenêtre (refus)
            return cs[-1] if cs[-1] is not None else 1e9
    pts = points(es, et, fen, pas, rech, centre)
    ps = parties(pts)
    for p in ps:
        p['d'], p['q'] = affiner(es, et, p, fen)
    cps = []
    for a, b in zip(ps, ps[1:]):
        c, inc = coupure(es, et, a, b, fen)
        cps.append({'t': round(c, 2), 'incertitude': round(inc, 2), 'avant': a['d'], 'apres': b['d']})
    return {'parties': ps, 'coupures': cps, 'points': [(float(t), d, round(q, 2)) for t, d, q in pts]}


def decalage_a(c, t):
    """Décalage appliqué à l'instant source t."""
    if not c['parties']:
        return None
    d = c['parties'][0]['d']
    for k in c['coupures']:
        if t >= k['t']:
            d = k['apres']
    return d


# ------------------------------------------------------------------------------------------------ sous-titres (SRT et ASS, sans bibliothèque)
RX_SRT = re.compile(r'(\d+):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{3})')
RX_ASS_T = re.compile(r'^(\d+):(\d{2}):(\d{2})\.(\d{2})$')


def _srt_t(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def _srt_f(t):
    t = max(0.0, t); ms = int(round(t * 1000))
    return '%02d:%02d:%02d,%03d' % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def _ass_f(t):
    t = max(0.0, t); cs = int(round(t * 100))
    return '%d:%02d:%02d.%02d' % (cs // 360000, cs // 6000 % 60, cs // 100 % 60, cs % 100)


def lire_st(texte, fmt):
    """-> liste de répliques {i (ligne), debut, fin, texte} ; fmt 'srt' ou 'ass'."""
    out = []
    lignes = texte.split('\n')
    if fmt == 'srt':
        for i, l in enumerate(lignes):
            m = RX_SRT.search(l)
            if m:
                g = m.groups()
                txt = []
                for l2 in lignes[i + 1:]:
                    if not l2.strip():
                        break
                    txt.append(l2.strip())
                out.append({'i': i, 'debut': _srt_t(*g[:4]), 'fin': _srt_t(*g[4:]), 'texte': '\n'.join(txt)})
    else:
        for i, l in enumerate(lignes):
            if l.startswith('Dialogue:'):
                a = l.split(',', 9)
                m1, m2 = RX_ASS_T.match(a[1].strip()), RX_ASS_T.match(a[2].strip())
                if m1 and m2 and len(a) == 10:
                    out.append({'i': i, 'debut': _srt_t(*m1.groups()[:3], int(m1.group(4)) * 10),
                                'fin': _srt_t(*m2.groups()[:3], int(m2.group(4)) * 10), 'texte': a[9]})
    return out


def parlees(r):
    return [x for x in r if re.sub(r'\{[^}]*\}|<[^>]*>|\\N', '', x['texte']).strip()]


def ecrire_st(texte, fmt, nouvelles):
    """Réécrit les temps des répliques (même liste, même ordre) dans le texte d'origine ; le reste est gardé tel quel."""
    lignes = texte.split('\n')
    for r in nouvelles:
        l = lignes[r['i']]
        if fmt == 'srt':
            lignes[r['i']] = RX_SRT.sub(_srt_f(r['debut']) + ' --> ' + _srt_f(r['fin']), l, count=1)
        else:
            a = l.split(',', 9)
            a[1], a[2] = _ass_f(r['debut']), _ass_f(r['fin'])
            lignes[r['i']] = ','.join(a)
    return '\n'.join(lignes)


def format_de(chemin, texte):
    return 'ass' if chemin.lower().endswith(('.ass', '.ssa')) or '[Script Info]' in texte[:2000] else 'srt'


def accord_parole(vs, vc, t, d, lg, pas=0.03):
    """Accord (0..1) entre la parole détectée dans la SOURCE sur [t, t+lg] et dans la CIBLE sur [t+d, t+d+lg] (trames de 30 ms) ;
    None si une des deux détections manque ou si la source n'a ni parole ni silence sur le passage (rien à comparer)."""
    if vs is None or vc is None or not len(vs) or not len(vc):
        return None
    a0, n = int(round(t / pas)), max(1, int(round(lg / pas)))
    b0 = int(round((t + d) / pas))
    if a0 < 0 or b0 < 0 or a0 + n > len(vs) or b0 + n > len(vc):
        return None
    a, b = vs[a0:a0 + n].astype(float), vc[b0:b0 + n].astype(float)
    if a.mean() in (0.0, 1.0):
        return None
    return float((a == b).mean())


def recaler(repliques, c, es=None, et=None, vad_s=None, vad_c=None):
    """Chaque réplique prend le décalage de la partie où elle commence. Une réplique dans la zone d'incertitude d'une coupure :
      - si les deux décalages diffèrent de moins de SEUIL (0,3 s), elle prend leur milieu : l'erreur est au plus la moitié de l'écart,
        quel que soit le bon côté (« zone : resolue », motif « ecart-faible ») ;
      - sinon elle est jugée sur son propre son (début de la réplique, ± 0,5 s) aux deux décalages : (a) énergie nettement meilleure d'un
        côté (écart >= 0,15) -> ce côté ; (b) sinon, énergie ET détection de parole (source contre cible) d'accord sur le même côté, chacune
        avec une marge (0,05 et 0,15), et accord de parole >= 0,7 du côté choisi -> ce côté (« resolue », motif « energie+parole ») ;
        sinon « zone : douteuse » (le contrôle refuse alors l'épisode).
    Ensuite, quand une coupure RETIRE du contenu, la fin d'une réplique d'avant la coupure peut déborder sur la première réplique d'après :
    sa fin (jamais son début) est ramenée juste avant celle-ci (« fin_ajustee ») ; si elle devient plus courte que 0,5 s, rien n'est
    ajusté et le contrôle refuse (nouveau chevauchement)."""
    if not c['parties']:
        return [dict(r) for r in repliques]
    out = []
    for r in repliques:
        d = decalage_a(c, r['debut'])
        z = motif = None
        for k in c['coupures']:
            if abs(r['debut'] - k['t']) <= k['incertitude'] or (r['debut'] < k['t'] < r['fin']):
                z = 'douteuse'
                if abs(k['avant'] - k['apres']) < SEUIL:
                    d, z, motif = (k['avant'] + k['apres']) / 2.0, 'resolue', 'ecart-faible'
                    continue
                if es is not None:
                    t0 = max(0.0, r['debut'] - 0.5)
                    lg = max(2.0, min(r['fin'] - r['debut'], 3.0) + 1.0)
                    s1, s2 = similitude(es, et, t0, k['avant'], lg), similitude(es, et, t0, k['apres'], lg)
                    if max(s1, s2) >= Q_MIN and abs(s1 - s2) >= 0.15:
                        d, z, motif = (k['avant'] if s1 > s2 else k['apres']), 'resolue', 'energie'
                        continue
                    v1, v2 = accord_parole(vad_s, vad_c, t0, k['avant'], lg), accord_parole(vad_s, vad_c, t0, k['apres'], lg)
                    if v1 is not None and v2 is not None and abs(s1 - s2) >= 0.05 and abs(v1 - v2) >= 0.15 \
                            and (s1 > s2) == (v1 > v2) and max(v1, v2) >= 0.7:
                        d, z, motif = (k['avant'] if s1 > s2 else k['apres']), 'resolue', 'energie+parole'
        x = dict(r, debut=r['debut'] + d, fin=r['fin'] + d, d=d)
        if z:
            x['zone'] = z
            if motif:
                x['zone_motif'] = motif
        out.append(x)
    ordre = sorted(range(len(out)), key=lambda k: repliques[k]['debut'])
    for a, b in zip(ordre, ordre[1:]):
        x, y = out[a], out[b]
        avant_chev = repliques[b]['debut'] < repliques[a]['fin'] - 0.01
        if not avant_chev and abs(x['d'] - y['d']) >= 0.01 and y['debut'] < x['fin'] - 0.01 and y['debut'] - 0.02 - x['debut'] >= 0.5:
            x['fin'] = y['debut'] - 0.02; x['fin_ajustee'] = True
    for x in out:
        x.pop('d', None)
    return out


def chevauchements(r):
    s = sorted(r, key=lambda x: x['debut'])
    return sum(1 for a, b in zip(s, s[1:]) if b['debut'] < a['fin'] - 0.01)


def hors_parole(r, vad, pas=0.03, seuil=0.1):
    """Part (%) des répliques parlées dont moins de 10 % de la durée contient de la parole détectée."""
    p = parlees(r)
    if not p or vad is None or not len(vad):
        return None
    n = 0
    for x in p:
        a, b = int(x['debut'] / pas), max(int(x['debut'] / pas) + 1, int(x['fin'] / pas))
        seg = vad[max(0, a):max(0, b)]
        if not len(seg) or seg.mean() < seuil:
            n += 1
    return round(100.0 * n / len(p), 1)


# ------------------------------------------------------------------------------------------------ contrôle et verdict
def controler(es, et, c, avant, apres, vad_s=None, vad_c=None, fen=10.0, pas=5.0, rech=8.0):
    """Contrôle de la SORTIE, indépendant de la détection : décalage réel mesuré par fenêtres de 10 s tous les 5 s (recherche ± 8 s),
    comparé, réplique par réplique, au déplacement réellement appliqué à cette réplique. -> dict avec 'propre' et les motifs."""
    motifs = []
    fenetres = []
    dur = len(es) * TRAME
    for t in (np.arange(0.0, max(0.0, dur - fen) + 1e-9, pas) if c['parties'] else []):
        if any(k['t'] - k['incertitude'] - fen < t < k['t'] + k['incertitude'] for k in c['coupures']):
            continue                                                    # fenêtre à cheval sur une coupure : ses répliques sont vues ci-dessous
        d, q = decalage_local(es, et, t, fen, decalage_a(c, t), rech)
        if d is not None and q >= Q_MIN:
            fenetres.append((float(t), d))
    if not c['parties']:
        motifs.append('aucune partie reconnue (versions trop différentes)')
    pa = [(x, y) for x, y in zip(avant, apres) if x in parlees(avant)] if len(apres) == len(avant) else []
    ecarts = []
    for x, y in pa:
        vrais = [d for t, d in fenetres if t <= x['debut'] < t + fen]
        if vrais:
            ecarts.append((round(x['debut'], 1), round((y['debut'] - x['debut']) - float(np.median(vrais)), 3)))
    if not ecarts:
        motifs.append('aucune réplique contrôlable')
    hors = [e for e in ecarts if abs(e[1]) >= SEUIL]
    if hors:
        motifs.append('%d réplique(s) au-delà de %.1f s (max %.2f s)' % (len(hors), SEUIL, max(abs(e[1]) for e in hors)))
    couverture = round(100.0 * len(ecarts) / max(1, len(parlees(avant))), 1)
    if couverture < 90:
        motifs.append('contrôle trop clairsemé (%.0f %% des répliques couvertes)' % couverture)
    dur = len(es) * TRAME
    zone = [r for r in parlees(apres) if r.get('zone') == 'douteuse'] if len(apres) == len(avant) else []
    if any(r.get('zone') is None and any(abs(x['debut'] - k['t']) <= k['incertitude'] for k in c['coupures'])
           for x, r in zip(parlees(avant), parlees(apres))) if len(apres) == len(avant) else False:
        zone.append('non jugée')
    if zone:
        motifs.append('%d réplique(s) sur une coupure sans décalage sûr' % len(zone))
    if len(apres) != len(avant) or [r['texte'] for r in apres] != [r['texte'] for r in avant]:
        motifs.append('répliques perdues ou dupliquées')
    ch0, ch1 = chevauchements(avant), chevauchements(apres)
    if ch1 > ch0:
        motifs.append('%d nouveau(x) chevauchement(s)' % (ch1 - ch0))
    hp0, hp1 = hors_parole(avant, vad_s), hors_parole(apres, vad_c)
    if hp0 is not None and hp1 is not None and hp1 > hp0 + HORS_PAROLE_MARGE:
        motifs.append('répliques hors parole : %.1f %% (source %.1f %%)' % (hp1, hp0))
    def pos(frac):
        if not ecarts:
            return None
        t0 = frac * dur
        proches = [e[1] for e in ecarts if abs(e[0] - t0) <= 60] or [min(ecarts, key=lambda e: abs(e[0] - t0))[1]]
        return max(proches, key=abs)
    return {'propre': not motifs, 'motifs': motifs, 'ecart_debut_s': pos(0.1), 'ecart_milieu_s': pos(0.5), 'ecart_fin_s': pos(0.9),
            'ecart_max_s': max((abs(e[1]) for e in ecarts), default=None), 'fenetres': len(fenetres), 'repliques_controlees': len(ecarts), 'couverture_pct': couverture,
            'repliques': len(avant), 'chevauchements_avant': ch0, 'chevauchements_apres': ch1,
            'hors_parole_source_pct': hp0, 'hors_parole_apres_pct': hp1}


# ------------------------------------------------------------------------------------------------ audio et parole (conteneur sans réseau)
def _docker(args, montages, sortie_binaire=False, delai=1800):
    cmd = ['docker', 'run', '--rm', '--network', 'none', '--log-driver', 'none', '--read-only', '--tmpfs', '/tmp:size=64m',
           '--security-opt', 'no-new-privileges:true', '--memory', '1g']
    for h, c, ro in montages:
        cmd += ['-v', '%s:%s%s' % (h, c, ':ro' if ro else '')]
    r = subprocess.run(cmd + args, capture_output=True, timeout=delai)
    if r.returncode:
        raise RuntimeError('conteneur : code %d' % r.returncode)
    return r.stdout


def audio_wav(chemin, travail):
    """Fichier vidéo -> .wav 16 kHz mono (piste japonaise si elle est marquée, sinon la première) dans le dossier de travail."""
    if chemin.lower().endswith('.wav'):
        return chemin
    sortie = os.path.join(travail, hashlib.sha1(chemin.encode()).hexdigest()[:12] + '.wav')
    if os.path.exists(sortie):
        return sortie
    for carte_a in ('0:a:m:language:jpn', '0:a:0'):
        try:
            _docker(['--entrypoint', 'ffmpeg', IMAGE, '-nostdin', '-v', 'error', '-y', '-i', '/in', '-map', carte_a, '-ac', '1', '-ar', '16000',
                     '/w/' + os.path.basename(sortie)], [(os.path.abspath(chemin), '/in', True), (travail, '/w', False)])
            if os.path.getsize(sortie) > 1000:
                return sortie
        except (RuntimeError, OSError):
            continue
    raise RuntimeError('audio illisible')


VAD_PY = ("import sys,wave,webrtcvad\nw=wave.open('/a.wav');x=w.readframes(w.getnframes());v=webrtcvad.Vad(2);n=960\n"
          "sys.stdout.write(''.join('1' if v.is_speech(x[i:i+n],16000) else '0' for i in range(0,len(x)-n,n)))")


def parole(wav):
    """Détection de parole (webrtcvad de l'image Bazarr), trames de 30 ms -> tableau 0/1 ; None si indisponible."""
    try:
        out = _docker(['-e', 'PYTHONPATH=/app/bazarr/bin/libs', '--entrypoint', '/lsiopy/bin/python3', IMAGE, '-c', VAD_PY],
                      [(os.path.abspath(wav), '/a.wav', True)])
        return np.frombuffer(out, dtype=np.uint8) - ord('0')
    except (RuntimeError, OSError, subprocess.TimeoutExpired):
        return None


def lire_wav(p):
    w = wave.open(p)
    return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


# ------------------------------------------------------------------------------------------------ chaîne complète
def srt_de(repliques):
    """SRT neuf à partir de répliques (fichier double : plusieurs sous-titres mis bout à bout). Balises ASS retirées, \\N -> saut de ligne."""
    out = []
    for n, r in enumerate(repliques, 1):
        t = re.sub(r'\{[^}]*\}', '', r['texte']).replace('\\N', '\n').replace('\\n', '\n').strip()
        out.append('%d\n%s --> %s\n%s\n' % (n, _srt_f(r['debut']), _srt_f(r['fin']), t))
    return '\n'.join(out)


def analyser(source_audio, cible, sous_titres, travail=TRAVAIL):
    """source_audio et sous_titres : un chemin, ou des listes de même longueur (fichier double : un sous-titre par épisode, dans l'ordre ;
    les épisodes sont mis bout à bout côté source, la cible est le fichier unique qui les contient ; la vidéo n'est jamais touchée)."""
    os.makedirs(travail, exist_ok=True)
    sources = source_audio if isinstance(source_audio, (list, tuple)) else [source_audio]
    sts = sous_titres if isinstance(sous_titres, (list, tuple)) else [sous_titres]
    if len(sources) != len(sts):
        raise ValueError('autant de sources audio que de sous-titres')
    wc = audio_wav(cible, travail)
    if len(sources) == 1:
        ws = audio_wav(sources[0], travail)
        xs = lire_wav(ws)
        texte = open(sts[0], encoding='utf-8-sig', errors='replace').read()
        fmt = format_de(sts[0], texte)
        avant = lire_st(texte, fmt)
        bornes = None
    else:
        morceaux, avant, bornes, t0 = [], [], [], 0.0
        for k, (sa, sf) in enumerate(zip(sources, sts)):
            x = lire_wav(audio_wav(sa, travail))
            x = x[:len(x) // 160 * 160]                                  # durée entière en trames de 10 ms : bornes exactes
            morceaux.append(x)
            tx = open(sf, encoding='utf-8-sig', errors='replace').read()
            for r in lire_st(tx, format_de(sf, tx)):
                avant.append(dict(r, i=len(avant), debut=r['debut'] + t0, fin=r['fin'] + t0, episode=k + 1))
            bornes.append((t0, t0 + len(x) / 16000.0)); t0 += len(x) / 16000.0
        xs = np.concatenate(morceaux)
        ws = os.path.join(travail, hashlib.sha1('|'.join(sources).encode()).hexdigest()[:12] + '-bout-a-bout.wav')
        w = wave.open(ws, 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(xs.astype(np.int16).tobytes()); w.close()
        fmt = 'srt'
    es, et = enveloppe(xs), enveloppe(lire_wav(wc))
    c = carte(es, et, bornes=bornes)
    vs, vc = parole(ws), parole(wc)
    apres = recaler(avant, c, es, et, vs, vc) if c['parties'] else avant
    ctl = controler(es, et, c, avant, apres, vs, vc)
    rapport = {'parties': [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in p.items()} for p in c['parties']],
               'coupures': c['coupures'], 'controle': ctl, 'format': fmt, 'episodes': len(sources),
               'zones': {m: sum(1 for r in apres if r.get('zone_motif') == m) for m in ('ecart-faible', 'energie', 'energie+parole')},
               'fins_ajustees': sum(1 for r in apres if r.get('fin_ajustee'))}
    if not ctl['propre']:
        return rapport, None
    return rapport, (ecrire_st(texte, fmt, apres) if len(sources) == 1 else srt_de(apres))


def journal(entree):
    os.makedirs(SAUV, exist_ok=True)
    with open(os.path.join(SAUV, 'journal.jsonl'), 'a', encoding='utf-8') as f:
        f.write(json.dumps(entree, ensure_ascii=False) + '\n')


def retour(sortie):
    p = os.path.join(SAUV, 'journal.jsonl')
    ent = [json.loads(l) for l in open(p, encoding='utf-8')] if os.path.exists(p) else []
    e = next((x for x in reversed(ent) if x.get('sortie') == sortie and x.get('action') == 'ecrit'), None)
    if not e:
        print('retour : %s absent du journal, rien fait' % sortie); return 3
    if not os.path.exists(sortie):
        print('retour : déjà retiré'); return 0
    if hashlib.sha256(open(sortie, 'rb').read()).hexdigest() != e['sha256']:
        print('retour : fichier modifié depuis l\'écriture, rien fait'); return 4
    dest = os.path.join(SAUV, 'retires', time.strftime('%Y%m%d-%H%M%S') + '-' + os.path.basename(sortie))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.move(sortie, dest)
    journal({'date': time.strftime('%Y-%m-%dT%H:%M:%S'), 'action': 'retire', 'sortie': sortie, 'copie': dest})
    print('retour : retiré (copie %s)' % dest); return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='Recalage de sous-titres partie par partie (voir l\'en-tête).')
    m = ap.add_mutually_exclusive_group(required=True)
    m.add_argument('--simuler', action='store_true'); m.add_argument('--appliquer', action='store_true'); m.add_argument('--retour', action='store_true')
    ap.add_argument('--source-audio', nargs='+'); ap.add_argument('--cible'); ap.add_argument('--sous-titres', nargs='+'); ap.add_argument('--sortie')
    ap.add_argument('--json'); ap.add_argument('--travail', default=TRAVAIL); ap.add_argument('--lot')
    a = ap.parse_args(argv)
    if a.retour:
        if a.lot:                                                      # tout ce qu'un lot a posé, et seulement cela
            p = os.path.join(SAUV, 'journal.jsonl')
            ent = [json.loads(l) for l in open(p, encoding='utf-8')] if os.path.exists(p) else []
            sorties = sorted({x['sortie'] for x in ent if x.get('lot') == a.lot and x.get('action') == 'ecrit'})
            codes = [retour(x) for x in sorties]
            print('lot %s : %d fichier(s) au journal, %d retiré(s)' % (a.lot, len(sorties), codes.count(0)))
            return 0 if all(c == 0 for c in codes) else 4
        if not a.sortie:
            ap.error('--retour demande --sortie ou --lot')
        return retour(a.sortie)
    if not (a.source_audio and a.cible and a.sous_titres):
        ap.error('--source-audio, --cible et --sous-titres sont requis')
    if a.appliquer and (not a.sortie or os.path.exists(a.sortie)):
        print('refus : --sortie absente ou déjà existante (jamais d\'écrasement)'); return 2
    if len(a.source_audio) != len(a.sous_titres):
        ap.error('autant de --source-audio que de --sous-titres (fichier double : un par épisode, dans l\'ordre)')
    if len(a.source_audio) > 1 and a.sortie and not a.sortie.lower().endswith('.srt'):
        ap.error('fichier double : la sortie est un .srt')
    rapport, texte = analyser(a.source_audio if len(a.source_audio) > 1 else a.source_audio[0], a.cible,
                              a.sous_titres if len(a.sous_titres) > 1 else a.sous_titres[0], a.travail)
    if a.json:
        with open(a.json, 'w', encoding='utf-8') as f:
            json.dump(rapport, f, ensure_ascii=False, indent=1)
    ctl = rapport['controle']
    print('%s : %d partie(s), %d coupure(s) ; écart début %s s, milieu %s s, fin %s s, max %s s ; hors parole %s %% (source %s %%)%s' % (
        'PROPRE' if ctl['propre'] else 'REFUSÉ', len(rapport['parties']), len(rapport['coupures']), ctl['ecart_debut_s'], ctl['ecart_milieu_s'],
        ctl['ecart_fin_s'], ctl['ecart_max_s'], ctl['hors_parole_apres_pct'], ctl['hors_parole_source_pct'],
        '' if ctl['propre'] else ' ; ' + ' ; '.join(ctl['motifs'])))
    if not ctl['propre']:
        return 1
    if a.appliquer:
        tmp = a.sortie + '.tmp-recaler'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(texte)
        st = os.stat(os.path.dirname(os.path.abspath(a.sortie)))          # propriétaire du dossier (comme les fichiers voisins), lecture pour tous
        os.chown(tmp, st.st_uid, st.st_gid); os.chmod(tmp, 0o644)
        os.replace(tmp, a.sortie)
        journal({'date': time.strftime('%Y-%m-%dT%H:%M:%S'), 'action': 'ecrit', 'lot': a.lot, 'sortie': a.sortie, 'sous_titres': a.sous_titres,
                 'cible': a.cible, 'sha256': hashlib.sha256(texte.encode('utf-8')).hexdigest(), 'parties': rapport['parties']})
        print('écrit : %s' % a.sortie)
    return 0


if __name__ == '__main__':
    sys.exit(main())
