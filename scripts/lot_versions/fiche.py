# -*- coding: utf-8 -*-
"""fiche : adaptateur PUR d'une entrée de config/qualite/fiche-image.json (clé « service:id:taille ») vers la fiche de comparer.py.
Champs lus, vérifiés sur les vraies données (490 titres) : image.res, image.hdr_format, image.hdr10plus, image.transfert, image.debit_video (Mb/s),
image.codec, image.bits, image.audio[{format, canaux, langue}], image.sous_titres[{format, langue, force}], profil (« 7 » « 8.1 » « 5 » « aucun »),
couche (« FEL » « MEL » ou vide), duree_s, provenance (Trident | pool | débrideur), chemin (nom lu pour l'édition seulement).
Une valeur absente reste None : jamais de valeur par défaut qui passerait pour une mesure."""
import os
import re

import comparer as C

EMPLACEMENTS = {"trident": "disque", "pool": "station", "débrideur": "debrideur", "debrideur": "debrideur"}


def dv(profil, couche):
    p = str(profil or "").strip()
    if not p:
        return None
    if p == "aucun":
        return "aucun"
    if p.startswith("7"):
        return "7-" + couche if couche in ("FEL", "MEL") else "7-?"
    return p.split(".")[0] if p.split(".")[0] in ("5", "8") else "autre:" + p


def hdr(i):
    if i.get("hdr10plus") is True:
        return "HDR10+"
    t = str(i.get("transfert") or "").upper()
    return {"PQ": "HDR10", "HLG": "HLG", "SDR": "SDR"}.get(t)


RX_SOURCES = (("remux", re.compile(r"remux", re.I)), ("webrip", re.compile(r"web[ ._-]?rip", re.I)),
              ("bluray", re.compile(r"blu[ ._-]?ray|bdrip|brrip|(?<![a-z0-9])bd(?![a-z0-9])", re.I)),     # avant le mot « web » nu
              ("webdl", re.compile(r"web[ ._-]?dl", re.I)), ("webdl", re.compile(r"(?<![a-z0-9])web(?![a-z0-9])", re.I)))
NOMS_QUALITE = {"remux": "Remux", "bluray": "Bluray", "webdl": "WEBDL", "webrip": "WEBRip"}


def titre_du_nom(nom):
    """Titre d'un nom à la manière de Radarr (« Titre (2020) ... ») : ce qui précède l'année entre parenthèses ; None sinon."""
    m = re.match(r"^(.*?)\s*\(((?:19|20)\d\d)\)", os.path.basename(str(nom or "").replace("\\", "/")))
    return m.group(1).strip() or None if m else None


def source_depuis_nom(nom, titre=None):
    """remux | bluray | webdl | webrip lu dans le NOM DE FICHIER (jamais les dossiers) ; None si le nom ne le dit pas. Un mot du titre ne compte pas :
    le titre donné est retiré, sinon ce qui précède l'année est ignoré. Remux, webrip puis bluray avant le mot « web » nu."""
    t = C.sans_titre(nom, titre)
    t = t if titre else C.apres_annee(t)
    for k, rx in RX_SOURCES:
        if rx.search(t):
            return k
    return None


def qualite(source, hauteur):
    """Nom de qualité à la manière de Radarr (« Remux-2160p ») pour qualite_lib.tier_fichier ; None si la source ou la définition manque."""
    h = C.nombre(hauteur)
    return "%s-%dp" % (NOMS_QUALITE[source], 2160 if h >= 2000 else 1080 if h >= 1000 else 720 if h >= 700 else 480) if source in NOMS_QUALITE and h else None


def depuis_fiche_image(cle, x, libelle=None):
    """-> fiche. cle : « radarr:1000:61226312678 » (devient l'id). x : valeur de titres[cle]."""
    i = x.get("image") if isinstance(x, dict) and isinstance(x.get("image"), dict) else {}
    x = x if isinstance(x, dict) else {}
    taille = str(cle).rsplit(":", 1)[-1]
    nom = str(x.get("chemin") or x.get("nom_origine") or "")
    titre = titre_du_nom(x.get("chemin")) or titre_du_nom(x.get("nom_origine")) or x.get("titre")     # le titre du NOM (les mots du titre ne sont ni édition ni source)
    src = source_depuis_nom(x.get("chemin"), titre) or source_depuis_nom(x.get("nom_origine"), titre_du_nom(x.get("nom_origine")) or titre)
    return {"id": str(cle), "libelle": libelle, "nom": nom, "titre": titre, "source": src, "qualite": qualite(src, i.get("res")), "emplacement": EMPLACEMENTS.get(str(x.get("provenance") or "").lower()),
            "taille": int(taille) if taille.isdigit() else None, "duree_s": x.get("duree_s"), "debit": i.get("debit_video"), "hauteur": i.get("res"),
            "dv": dv(x.get("profil"), x.get("couche")), "hdr": hdr(i), "codec": {"hevc": "HEVC", "h264": "AVC", "avc": "AVC", "av1": "AV1"}.get(str(i.get("codec") or "").lower()) or None,
            "bits": i.get("bits"), "audio": i.get("audio") if isinstance(i.get("audio"), list) else None,
            "st": i.get("sous_titres") if isinstance(i.get("sous_titres"), list) else None}
