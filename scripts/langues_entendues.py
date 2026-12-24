#!/usr/bin/env python3
"""Langues ENTENDUES des pistes audio (chantier bazarr-etiquettes-20261223) : lecture du fichier d'état unique.

Le fichier est écrit par scripts/ecoute-langues.py (minuterie media-ecoute-langues, hebdomadaire) et lu par :
  - scripts/bazarr-profil-audio.py (profil Bazarr) ;
  - scripts/qualite/remplacements-langue.py (sonde des fichiers locaux : piste non étiquetée) ;
  - scripts/pistes-audio.py --calculer (table « pistes-table » des pistes attendues).
Règle de prudence : une langue entendue ne remplace l'étiquette d'une piste que si la confiance de l'écoute est HAUTE
(au moins 3 extraits parlés et au moins 3 sur 4 d'accord) ET que le fichier n'a pas changé depuis l'écoute (même taille) ;
sinon l'appelant garde son comportement d'avant (étiquette, ou son écoute à lui).

Format (JSON) : {"version": 1, "maj": "...", "fichiers": {"/data/trident/...": {"taille": octets, "type": "film|episode", "id_arr": n,
  "titre": "...", "quand": "...", "source": "ecoute-auto|audit-20261222|audit-20261223", "pistes": [{"n": 0, "etiquette": "und",
  "titre": "", "langue": "fre"|null, "accord": "4/4", "confiance": "haute|moyenne|basse", "extraits": [...]}]}}}
Chemins vus des conteneurs (/data/trident/films, /data/trident/series, /data/library), comme dans Radarr / Sonarr.
Aucun accès réseau ; un fichier absent ou illisible vaut « rien d'entendu »."""
import json
import os

ETAT = '/srv/media-stack/sauvegardes/ecoute-langues/langues-entendues.json'
# Codes de langue du service vocal (ISO 639-1) -> codes des étiquettes Radarr / Sonarr / Kodi (ISO 639-2/B)
ISO2 = {'fr': 'fre', 'en': 'eng', 'ja': 'jpn', 'de': 'ger', 'es': 'spa', 'it': 'ita', 'cs': 'cze', 'ru': 'rus', 'pt': 'por',
        'nl': 'dut', 'zh': 'chi', 'ko': 'kor', 'sv': 'swe', 'da': 'dan', 'no': 'nor', 'nn': 'nor', 'fi': 'fin', 'pl': 'pol',
        'tr': 'tur', 'ar': 'ara', 'he': 'heb', 'hi': 'hin', 'th': 'tha', 'el': 'gre', 'hu': 'hun', 'ro': 'rum', 'uk': 'ukr',
        'is': 'ice', 'la': 'lat', 'ca': 'cat'}
NON_ETIQUETEE = {'', 'und', 'unk', 'unknown', 'mul', 'mis', 'zxx', 'none'}
_FR = {'fre', 'fra', 'fr', 'french'}


def code3(lg):
    """'fr' / 'fra' / 'French' -> 'fre' ; '' / None -> ''."""
    lg = (lg or '').strip().lower()
    if lg in _FR:
        return 'fre'
    return ISO2.get(lg, {'english': 'eng', 'japanese': 'jpn', 'german': 'ger', 'deu': 'ger', 'spanish': 'spa'}.get(lg, lg))


def confiance(n, tot):
    """Confiance d'une écoute : n extraits d'accord sur tot extraits parlés."""
    if tot >= 3 and n * 4 >= tot * 3:
        return 'haute'
    if tot >= 2 and n * 3 >= tot * 2:
        return 'moyenne'
    return 'basse'


def charger(chemin=None):
    """chemin du fichier (vu des conteneurs) -> entrée ; {} si l'état est absent ou illisible."""
    try:
        with open(chemin or ETAT, encoding='utf-8') as f:
            d = json.load(f)
        return d.get('fichiers') or {} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def entree(etat, chemin, taille=None):
    """Entrée d'écoute du fichier, si elle existe et que le fichier n'a pas changé (taille identique quand elle est connue)."""
    e = (etat or {}).get(chemin)
    if not e:
        return None
    if taille and e.get('taille') and int(taille) != int(e['taille']):
        return None
    return e


def pistes_hautes(etat, chemin, taille=None):
    """{n° de piste audio -> langue entendue (code 3 lettres)} pour les pistes écoutées avec une confiance HAUTE."""
    e = entree(etat, chemin, taille)
    if not e:
        return {}
    return {int(p['n']): code3(p['langue']) for p in e.get('pistes') or []
            if p.get('langue') and p.get('confiance') == 'haute'}


def langues_fichier(etat, chemin, taille=None):
    """Ensemble des langues entendues du fichier SI TOUTES ses pistes (hors commentaires) ont une écoute de confiance haute ;
    None sinon (l'appelant garde alors les étiquettes)."""
    e = entree(etat, chemin, taille)
    if not e:
        return None
    ps = [p for p in e.get('pistes') or [] if not p.get('ignoree')]
    if not ps or any(not p.get('langue') or p.get('confiance') != 'haute' for p in ps):
        return None
    return {code3(p['langue']) for p in ps}


def etiquette_fausse(p):
    """Piste écoutée (confiance haute) dont l'étiquette est absente ('absente') ou contredite ('fausse') ; None si elle est juste."""
    if p.get('confiance') != 'haute' or not p.get('langue') or p.get('ignoree'):
        return None
    et = code3(p.get('etiquette'))
    if et in NON_ETIQUETEE:
        return 'absente'
    return None if et == code3(p['langue']) else 'fausse'
