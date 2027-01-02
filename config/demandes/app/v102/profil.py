# -*- coding: utf-8 -*-
"""profil.py : garde « profil adulte » commune à preparer, sequence et bandes_annonces (v1.0.2). Aucun nom de profil réel dans le code.
Un profil ne passe que s'il est CONNU comme adulte par l'appelant (liste « adultes ») : profil absent, inconnu, « Enfants », « enfant », « invité »… = refus."""
import unicodedata

MARQUES = ("enfant", "invite", "kid", "child", "junior")


def norm(s):
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().strip().lower()


def marque_enfant(s):
    return any(m in norm(s) for m in MARQUES)


def profil_adulte(profil, adultes):
    if not isinstance(profil, str) or not norm(profil):
        return False
    if isinstance(adultes, str):
        adultes = [adultes]
    if marque_enfant(profil):
        return False
    try:
        connus = {norm(a) for a in adultes or [] if isinstance(a, str) and norm(a) and not marque_enfant(a)}
    except TypeError:
        return False
    return norm(profil) in connus
