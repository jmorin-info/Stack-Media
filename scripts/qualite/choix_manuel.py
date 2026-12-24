#!/usr/bin/env python3
"""choix_manuel : « garder mon choix » (pwa-versions-20261222). Liste des titres dont jmorin a CHOISI la version à la main
(page « Mes demandes » ou Kodi, vue « Choisir la version ») : les automatismes de meilleure qualité ne les remplacent plus.
Fichier : config/demandes/data/versions/choix.json, écrit par le conteneur media-demandes (versions.py), clés :
  movie:<id Radarr>  ·  tv:<id Sonarr>:<saison>  ·  tv:<id Sonarr>:<saison>:<épisode>
Utilisé par qualite-audit.py (phase d'enquête) et ameliorer.py (traiter_film, traiter_serie : file remux, montée des séries, animés,
« Chercher une meilleure qualité »). Fichier absent ou illisible : rien n'est protégé (comportement d'avant)."""
import json, os

FICHIER = '/srv/media-stack/config/demandes/data/versions/choix.json'


def lire():
    try:
        with open(FICHIER) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def film_protege(film_id, d=None):
    return ('movie:%d' % int(film_id)) in (lire() if d is None else d)


def saison_protegee(serie_id, saison, d=None):
    """Vrai si la saison, ou au moins un de ses épisodes, porte « garder mon choix » (un pack de saison remplacerait l'épisode choisi)."""
    d = lire() if d is None else d
    p = 'tv:%d:%d' % (int(serie_id), int(saison))
    return any(k == p or k.startswith(p + ':') for k in d)


if __name__ == '__main__':
    for k, v in sorted(lire().items()):
        print(k, '·', v.get('titre', ''), '· depuis', v.get('depuis', ''))
