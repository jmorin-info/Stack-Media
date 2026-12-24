#!/usr/bin/env python3
"""Pack de sons d'interface « maison » pour Kodi (19/12/2026, demande de jmorin : sons modernes, épurés, agréables ; pas le clic de base).
Fabrique, par SYNTHÈSE (aucun son copié d'un produit commercial), deux add-ons au format resource.uisounds.* de Kodi :
  resource.uisounds.maison.discret  (par défaut)    resource.uisounds.maison.present  (un peu plus présent, +4 dB, attaques un peu plus nettes)
Commutation : Paramètres > Interface > Sons > « Sons de navigation » (lookandfeel.soundskin), ou Settings.SetSettingValue.
Principes : 48 kHz 16 bits mono ; sinus purs et partiels doux (pas de bruit) ; attaque en cosinus surélevé (2 à 6 ms) et extinction
exponentielle, fondu final : aucun clic ; 8 ms de silence en tête (la sortie PCM 2.0 hors lecture ne mange pas la première note) ;
navigation très faible (fatigue nulle en défilement rapide), sélection plus présente, retour en glissando descendant, notification en
deux notes, erreur grave et courte, menu contextuel ouverture/fermeture. Niveaux mesurés et écrits dans niveaux.txt.
usage : python3 -I fabriquer.py DOSSIER_SORTIE   (crée DOSSIER/resource.uisounds.maison.discret et .present)
"""
import math, os, struct, sys, wave

TAUX = 48000
SILENCE_TETE = 0.008


def env(n_att, n_tot, decroit):
    """Enveloppe : attaque cosinus surélevé, puis exponentielle ; 4 ms de fondu final."""
    e = []
    fin = int(0.004 * TAUX)
    for i in range(n_tot):
        a = 0.5 - 0.5 * math.cos(math.pi * i / n_att) if i < n_att else 1.0
        d = math.exp(-max(0, i - n_att) / (decroit * TAUX))
        f = 1.0 if i < n_tot - fin else (n_tot - i) / fin
        e.append(a * d * f)
    return e


def ton(freqs, duree, att_ms, decroit, poids=None, glisse=None):
    n = int(duree * TAUX)
    e = env(max(1, int(att_ms / 1000 * TAUX)), n, decroit)
    poids = poids or [1.0] * len(freqs)
    out, ph = [], [0.0] * len(freqs)
    for i in range(n):
        t = i / n
        v = 0.0
        for k, f in enumerate(freqs):
            fr = f * (1 + (glisse - 1) * t) if glisse else f
            ph[k] += 2 * math.pi * fr / TAUX
            v += poids[k] * math.sin(ph[k])
        out.append(v * e[i] / sum(poids))
    return out


def suite(*morceaux, ecart=0.0):
    out = []
    for m in morceaux:
        if out and ecart:
            out += [0.0] * int(ecart * TAUX)
        out += m
    return out


def mixer(a, b, decalage):
    d = int(decalage * TAUX)
    n = max(len(a), d + len(b))
    out = [0.0] * n
    for i, v in enumerate(a):
        out[i] += v
    for i, v in enumerate(b):
        out[d + i] += v
    return out


def niveau(sig, dbfs_crete):
    m = max(abs(x) for x in sig) or 1.0
    g = 10 ** (dbfs_crete / 20) / m
    return [x * g for x in sig]


def ecrire(chemin, sig):
    sig = [0.0] * int(SILENCE_TETE * TAUX) + sig
    with wave.open(chemin, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(TAUX)
        w.writeframes(b''.join(struct.pack('<h', int(max(-1, min(1, x)) * 32767)) for x in sig))
    crete = 20 * math.log10(max(abs(x) for x in sig) or 1e-9)
    rms = 20 * math.log10(math.sqrt(sum(x * x for x in sig) / len(sig)) or 1e-9)
    return crete, rms, len(sig) / TAUX


SONS = {   # nom : (fabrique, crête dBFS variante discrète)
    'cursor.wav':  (lambda p: ton([2400, 4800], 0.030, 1.5 if p else 2.5, 0.006, [1.0, 0.15]), -34),          # tic presque imperceptible
    'click.wav':   (lambda p: mixer(ton([880, 1760], 0.110, 2 if p else 4, 0.030, [1.0, 0.25]),
                                    ton([1320], 0.090, 3, 0.025), 0.012), -22),                                   # sélection : petit « plip » doux
    'back.wav':    (lambda p: ton([740, 1480], 0.090, 3 if p else 5, 0.040, [1.0, 0.2], glisse=0.72), -24),     # retour : glissando descendant
    'menu-in.wav': (lambda p: ton([660, 1320], 0.080, 3 if p else 5, 0.040, [1.0, 0.2], glisse=1.25), -27),     # menu contextuel : ouverture
    'menu-out.wav': (lambda p: ton([830, 1660], 0.070, 3 if p else 5, 0.035, [1.0, 0.2], glisse=0.8), -29),     # menu contextuel : fermeture
    'notify.wav':  (lambda p: mixer(ton([1318.5, 2637], 0.150, 4, 0.06, [1.0, 0.2]), ton([1975.5, 3951], 0.150, 4, 0.07, [1.0, 0.15]), 0.075), -22),
    'out.wav':     (lambda p: ton([1046.5], 0.060, 4, 0.025), -30),                                            # fin de notification
    'error.wav':   (lambda p: suite(ton([196, 392], 0.060, 3, 0.03, [1.0, 0.3]), ton([174.6, 349.2], 0.070, 3, 0.035, [1.0, 0.3]), ecart=0.025), -22),
    'startup.wav': (lambda p: mixer(mixer(ton([523.25], 0.55, 30, 0.25), ton([659.25], 0.5, 30, 0.25), 0.05), ton([783.99, 1567.98], 0.45, 30, 0.22, [1.0, 0.2]), 0.10), -26),
}

SOUNDS_XML = '''<?xml version="1.0" encoding="UTF-8"?>
<!-- Pack « maison » (synthèse, 19/12/2026) : navigation très douce, sélection, retour, menu contextuel, notification, erreur, démarrage. -->
<sounds>
  <actions>
    <action><name>left</name><file>cursor.wav</file></action>
    <action><name>right</name><file>cursor.wav</file></action>
    <action><name>up</name><file>cursor.wav</file></action>
    <action><name>down</name><file>cursor.wav</file></action>
    <action><name>select</name><file>click.wav</file></action>
    <action><name>parentdir</name><file>back.wav</file></action>
    <action><name>previousmenu</name><file>back.wav</file></action>
    <action><name>back</name><file>back.wav</file></action>
    <action><name>error</name><file>error.wav</file></action>
  </actions>
  <windows>
    <window><name>notification</name><activate>notify.wav</activate><deactivate>out.wav</deactivate></window>
    <window><name>contextmenu</name><activate>menu-in.wav</activate><deactivate>menu-out.wav</deactivate></window>
    <window><name>startup</name><activate>startup.wav</activate></window>
  </windows>
</sounds>
'''

ADDON_XML = '''<?xml version="1.0" encoding="UTF-8"?>
<addon id="resource.uisounds.maison.%(v)s" version="1.0.0" name="Sons maison (%(nom)s)" provider-name="jmorin">
  <requires>
    <import addon="kodi.resource" version="1.0.0"/>
  </requires>
  <extension point="kodi.resource.uisounds"/>
  <extension point="kodi.addon.metadata">
    <summary lang="fr_FR">Sons d'interface doux et discrets (%(nom)s)</summary>
    <summary lang="en_GB">Soft, discreet UI sounds (%(nom)s)</summary>
    <description lang="fr_FR">Sons fabriqués par synthèse pour la box : navigation presque imperceptible, sélection, retour, menu, notification, erreur.</description>
    <platform>all</platform>
    <license>CC0-1.0</license>
  </extension>
</addon>
'''


def main(dest):
    rapport = []
    for v, nom, gain, present in (('discret', 'discret', 0.0, False), ('present', 'un peu plus présent', 4.0, True)):
        d = os.path.join(dest, 'resource.uisounds.maison.' + v)
        os.makedirs(os.path.join(d, 'resources'), exist_ok=True)
        open(os.path.join(d, 'addon.xml'), 'w', encoding='utf-8').write(ADDON_XML % {'v': v, 'nom': nom})
        open(os.path.join(d, 'resources', 'sounds.xml'), 'w', encoding='utf-8').write(SOUNDS_XML)
        for f, (fab, crete) in SONS.items():
            c, r, t = ecrire(os.path.join(d, 'resources', f), niveau(fab(present), crete + gain))
            rapport.append('%-8s %-13s crête %6.1f dBFS  RMS %6.1f dBFS  %4d ms' % (v, f, c, r, round(t * 1000)))
    open(os.path.join(dest, 'niveaux.txt'), 'w').write('\n'.join(rapport) + '\n')
    print('\n'.join(rapport))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__)))
