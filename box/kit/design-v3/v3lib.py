# -*- coding: utf-8 -*-
"""Bibliothèque commune des patchs « design v3 » (22/12/2026) d'Arctic Fuse 3 : modifications à marqueur V3-*, idempotentes, réversibles à l'octet près.
Chaque patch-v3-*.py déclare FICHIERS = {nom_de_fichier: [edition, ...]} puis appelle lancer(FICHIERS).
Usage d'un patch : patch-v3-X.py appliquer|retour|verifier DOSSIER   (DOSSIER = dossier 1080i du skin, ou une copie locale)
 - appliquer : rejoue chaque édition ; déjà appliquée = rien ; ancre introuvable = ARRÊT sans rien écrire (code 2)
 - retour    : rend chaque fichier à son état d'avant (octet pour octet)
 - verifier  : affiche present / absent / partiel ; code 0 seulement si tout est présent
Toutes les écritures se font après calcul COMPLET et contrôle XML bien formé de tous les fichiers touchés ; aucun fichier hors DOSSIER n'est lu ni écrit."""
import os, sys, xml.dom.minidom


def lire(p):
    with open(p, encoding='utf-8', newline='') as f: return f.read()


def ecrire(p, s):
    with open(p, 'w', encoding='utf-8', newline='') as f: f.write(s)


class Ancre(Exception):
    pass


class Rempl:
    """Remplacement exact avant -> apres (apres contient le marqueur). Ancre unique exigée."""
    def __init__(self, nom, avant, apres): self.nom, self.avant, self.apres = nom, avant, apres
    def present(self, t): return self.apres in t
    def appliquer(self, t):
        if self.apres in t: return t
        n = t.count(self.avant)
        if n != 1: raise Ancre('%s : ancre trouvée %d fois (1 attendue)' % (self.nom, n))
        return t.replace(self.avant, self.apres)
    def retour(self, t): return t.replace(self.apres, self.avant)


class Bloc:
    """Remplacements limités au bloc <include name="NOM"> ... </include> (jusqu'à la fermeture au même retrait).
    paires = [(avant, apres, nombre_attendu)] ; le retour fait les remplacements inverses DANS le bloc."""
    def __init__(self, nom, bloc, paires, marqueur_debut=None):
        self.nom, self.bloc, self.paires, self.m = nom, bloc, paires, marqueur_debut
    def _borne(self, t):
        i = t.find('<include name="%s">' % self.bloc)
        if i < 0: raise Ancre('%s : bloc %s introuvable' % (self.nom, self.bloc))
        j = t.index('\n    </include>', i)
        return i, j
    def present(self, t):
        try: i, j = self._borne(t)
        except Ancre: return False
        b = t[i:j]
        return all(ap in b for _, ap, _ in self.paires) and self.m in b
    def appliquer(self, t):
        i, j = self._borne(t); b = t[i:j]
        if self.m in b: return t
        for av, ap, n in self.paires:
            if b.count(av) != n: raise Ancre('%s : %r trouvé %d fois dans %s (%d attendu)' % (self.nom, av[:50], b.count(av), self.bloc, n))
            b = b.replace(av, ap)
        b = b.replace('<include name="%s">' % self.bloc, '<include name="%s"> %s' % (self.bloc, self.m), 1)
        return t[:i] + b + t[j:]
    def retour(self, t):
        try: i, j = self._borne(t)
        except Ancre: return t
        b = t[i:j]
        if self.m not in b: return t
        b = b.replace('<include name="%s"> %s' % (self.bloc, self.m), '<include name="%s">' % self.bloc, 1)
        for av, ap, n in self.paires: b = b.replace(ap, av)
        return t[:i] + b + t[j:]


class Perso:
    """Édition à fonctions : appliquer(t), retour(t), present(t)."""
    def __init__(self, nom, f_app, f_ret, f_pre): self.nom, self._a, self._r, self._p = nom, f_app, f_ret, f_pre
    def present(self, t): return self._p(t)
    def appliquer(self, t): return t if self._p(t) else self._a(t)
    def retour(self, t): return self._r(t)


def lancer(fichiers, argv=None):
    argv = argv or sys.argv
    if len(argv) != 3 or argv[1] not in ('appliquer', 'retour', 'verifier'):
        sys.exit('usage : %s appliquer|retour|verifier DOSSIER_1080i' % argv[0])
    mode, dossier = argv[1], argv[2]
    nouveaux, etat = {}, []
    try:
        for f, edits in fichiers.items():
            p = os.path.join(dossier, f)
            t = lire(p)
            if mode == 'verifier':
                etat += [e.present(t) for e in edits]; continue
            for e in (edits if mode == 'appliquer' else reversed(edits)):
                t = e.appliquer(t) if mode == 'appliquer' else e.retour(t)
            nouveaux[f] = (p, t)
    except (Ancre, OSError, ValueError) as e:
        print('ARRET :', e, '-> rien n\'a été écrit'); sys.exit(2)
    if mode == 'verifier':
        print('present' if all(etat) else ('absent' if not any(etat) else 'partiel')); sys.exit(0 if all(etat) else 1)
    for f, (p, t) in nouveaux.items():
        try: xml.dom.minidom.parseString(t.encode('utf-8'))
        except Exception as e: print('ARRET : XML mal formé dans', f, ':', e, '-> rien n\'a été écrit'); sys.exit(2)
    for f, (p, t) in nouveaux.items():
        if lire(p) != t: ecrire(p, t)
    print(mode, 'OK (XML bien formés :', ', '.join(nouveaux) + ')')


import base64, re


class Region:
    """Remplace une région [i, j) par du neuf, en gardant l'original en base64 dans un commentaire (retour exact).
    localiser(t) -> (i, j) ; nouveau : str ou fonction(orig) -> str ; marq : par ex. 'V3-LIGNE-A'.
    Résultat : <!-- marq:debut ORIG:b64:ORIG -->NOUVEAU<!-- marq:fin -->"""
    def __init__(self, nom, localiser, nouveau, marq):
        self.nom, self.loc, self.nouveau, self.m = nom, localiser, nouveau, marq
        self.d, self.f = '<!-- %s:debut ORIG:' % marq, '<!-- %s:fin -->' % marq
    def present(self, t): return self.d in t and self.f in t
    def appliquer(self, t):
        if self.present(t): return t
        i, j = self.loc(t)
        orig = t[i:j]
        neuf = self.nouveau(orig) if callable(self.nouveau) else self.nouveau
        b64 = base64.b64encode(orig.encode('utf-8')).decode('ascii')
        return t[:i] + self.d + b64 + ':ORIG -->' + neuf + self.f + t[j:]
    def retour(self, t):
        if not self.present(t): return t
        i = t.index(self.d); k = t.index(':ORIG -->', i)
        orig = base64.b64decode(t[i + len(self.d):k]).decode('utf-8')
        j = t.index(self.f, k) + len(self.f)
        return t[:i] + orig + t[j:]


def entre(t, debut, fin, apres=0, inclure_debut=True):
    """Indices (i, j) de la première occurrence de `debut` (après `apres`) jusqu'à la première `fin` suivante (exclue)."""
    i = t.find(debut, apres)
    if i < 0: raise Ancre('introuvable : %r' % debut[:60])
    j = t.find(fin, i + len(debut))
    if j < 0: raise Ancre('fin introuvable : %r' % fin[:60])
    return (i if inclure_debut else i + len(debut)), j


def unique(t, motif):
    if t.count(motif) != 1: raise Ancre('%r trouvé %d fois (1 attendue)' % (motif[:60], t.count(motif)))
    return t.index(motif)
