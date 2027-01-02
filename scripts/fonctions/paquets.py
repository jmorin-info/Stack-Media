#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-2.0-or-later
# Repris de Moonlight (Skolven), plugin.video.moonlight/resources/lib/lum/worlds.py, commit 95dacb0 (version 4.4.0) :
# slim() tel quel (lignes seulement recoupées), liste PACKS et règle de relecture de refresh() (une fois par semaine, 12 lectures par
# passage, 404 = rien) sans kodi.* ni TMDb. Reprise acceptée par l'auteur le 30/12/2026, crédits et mention GPL gardés.
"""paquets.py : ordres de visionnage des univers étendus (films ET séries), source « paquets » de sagas.py (lot F, 30/12/2026).

Les ordres viennent du projet libre jellyfin-doomsday (GPL-3) : lus en ligne une fois par semaine, la nuit (00:00-07:00), par le relevé
réseau qui précède le calcul des fonctions (media-episodes-fr.service, Wants= du passage media-fonctions-calcul ; aucune minuterie
nouvelle). Donnée GPL-3 : jamais dans git ni dans la publication (cache /var/lib/media-fonctions/paquets.json).
Chaque titre est désigné par son identifiant TMDb (type film ou série, saisons, plage d'épisodes) : sagas.py rapproche par cet identifiant,
sans rapprochement par titre. Aucun appel à TMDb : les titres français et les affiches viennent des caches déjà tenus par la station.
Garde-fou : un paquet illisible ou d'une autre forme (slim() -> None) garde l'ancienne version ; une panne réseau arrête le passage.

usage : paquets.py --simuler              dit l'état du cache ; aucun réseau, n'écrit rien
        paquets.py --relever [--forcer]   relit les paquets de plus d'une semaine (12 au plus par passage ; la nuit seulement, sauf --forcer)
        paquets.py --retour               met le cache de côté (sauvegardes) : sagas.py retrouve ses univers d'avant
Variables : PAQUETS_SOURCE (dossier <paquet>.json qui remplace le réseau, essais), PAQUETS_RESEAU=0 (aucune lecture en ligne),
            FONCTIONS_PAQUETS=0 (sagas.py n'utilise plus les paquets : retour arrière sans rien effacer), FONCTIONS_ETAT."""
import json, os, shutil, sys, time, urllib.error, urllib.request

sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.abspath(__file__))
if ICI not in sys.path:
    sys.path.insert(0, ICI)
import fonctions_commun as F  # noqa: E402

BASE = "https://raw.githubusercontent.com/tjklint/jellyfin-doomsday/HEAD/packs/%s.json"
PACKS = ("mcu", "starwars", "xmen", "dceu", "james-bond", "middle-earth", "harry-potter", "jurassic-park", "fast-and-furious", "mission-impossible",
         "john-wick", "transformers", "alien-predator", "indiana-jones", "matrix", "hunger-games", "monsterverse", "mad-max", "startrek", "stargate",
         "blade-runner", "breaking-bad", "the-boys", "conjuring", "rocky", "evil-dead", "final-destination", "unbreakable", "doctor-who", "arrowverse",
         "dcau", "battlestar-galactica", "avatar-last-airbender")
CACHE = os.path.join(F.ETAT, "paquets.json")
WEEK, STEP = 7 * 86400, 12
LEAST = 3                    # titres présents (films ou séries) pour qu'un univers NOUVEAU mérite sa place
TAILLE_MAX = 4 << 20
SAUVEGARDES = os.environ.get("FONCTIONS_SAUVEGARDES", "/var/lib/autre-service/sauvegardes/fonctions-20261225")


class Absent(Exception):
    """Le paquet n'existe pas (404) : rien, sans erreur."""


def slim(d):
    """Ne garde que l'utile d'un ordre de visionnage. None s'il n'a pas la forme attendue (Moonlight, tel quel)."""
    try:
        nodes = {n['key']: {'type': 'tv' if n['type'] == 'tv' else 'movie', 'id': int(n['tmdb']), 'title': str(n['title']), 'year': int(n['year']),
                            'seasons': [int(s) for s in n.get('seasons') or []],
                            'range': [n['episodeRange'].get('from') or 1, n['episodeRange'].get('to') or 9999] if n.get('episodeRange') else None}
                 for n in d['nodes']}
        routes = [{'id': str(k), 'name': str(v['name']), 'keys': [x for x in v['keys'] if x in nodes]} for k, v in d['routes'].items()]
        routes = [r for r in routes if r['keys']]
        return {'name': str(d['name']), 'pop': int(d.get('popularity') or 0), 'nodes': nodes, 'routes': routes} if routes else None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def nuit(maint):
    return 0 <= time.localtime(maint).tm_hour < 7


def lire_paquet(pid):
    """JSON brut d'un paquet. Absent si 404 ; OSError / ValueError sinon. PAQUETS_SOURCE remplace le réseau (essais)."""
    src = os.environ.get("PAQUETS_SOURCE")
    if src:
        p = os.path.join(src, pid + ".json")
        if not os.path.exists(p):
            raise Absent(pid)
        with open(p, "rb") as f:
            return json.loads(f.read(TAILLE_MAX).decode("utf-8"))
    try:
        r = urllib.request.Request(BASE % pid, headers={"User-Agent": "media-fonctions"})
        with urllib.request.urlopen(r, timeout=12) as f:
            return json.loads(f.read(TAILLE_MAX).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise Absent(pid)
        raise


def relever(maint=None, forcer=False, ecrire=True):
    """Relit au plus STEP paquets de plus d'une semaine. -> (cache, message). Une panne arrête le passage, le reste est gardé."""
    maint = maint or time.time()
    memo = F.lire_json(CACHE, {}) or {}
    memo = memo if isinstance(memo, dict) else {}
    at = dict(memo.get("at") or {}) if isinstance(memo.get("at"), dict) else {}
    packs = dict(memo.get("paquets") or {}) if isinstance(memo.get("paquets"), dict) else {}
    if os.environ.get("PAQUETS_RESEAU", "1") == "0" and not os.environ.get("PAQUETS_SOURCE"):
        return memo, "lecture en ligne coupée (PAQUETS_RESEAU=0)"
    if not forcer and not nuit(maint):
        return memo, "hors de la nuit (00:00-07:00), rien à faire"
    n, lus, gardes, panne = 0, 0, 0, ""
    for p in PACKS:
        if maint - (at.get(p) or 0) <= WEEK:
            continue
        if n >= STEP:
            break
        n += 1
        try:
            got = slim(lire_paquet(p))
        except Absent:
            got = None
        except (urllib.error.URLError, OSError, ValueError) as e:
            panne = type(e).__name__
            break
        at[p] = int(maint)
        if got:
            packs[p], lus = got, lus + 1
        elif p in packs:
            gardes += 1                     # forme changée : l'ancienne version reste
    neuf = {"at": at, "paquets": packs}
    if n and ecrire:
        F.ecrire_json(CACHE, neuf)
    return neuf, "%d paquet(s) demandés, %d lus, %d gardés tels quels%s" % (n, lus, gardes, ", panne : %s" % panne if panne else "")


def charger():
    """{paquet: forme de slim()} depuis le cache ; {} si FONCTIONS_PAQUETS=0 ou si rien n'a encore été lu. Formes abîmées écartées."""
    if os.environ.get("FONCTIONS_PAQUETS", "1") == "0":
        return {}
    memo = F.lire_json(CACHE, {}) or {}
    P = memo.get("paquets") if isinstance(memo, dict) and isinstance(memo.get("paquets"), dict) else {}
    return {k: v for k, v in P.items() if k in PACKS and isinstance(v, dict) and isinstance(v.get("nodes"), dict) and isinstance(v.get("routes"), list)}


def main(a):
    mode = a[0] if a else ""
    if mode not in ("--simuler", "--relever", "--retour"):
        print("usage : paquets.py --simuler | --relever [--forcer] | --retour", file=sys.stderr)
        return 2
    if mode == "--retour":
        if os.path.exists(CACHE):
            dest = os.path.join(SAUVEGARDES, "retour-paquets", time.strftime("%Y%m%d-%H%M%S"))
            os.makedirs(dest, exist_ok=True)
            shutil.move(CACHE, os.path.join(dest, os.path.basename(CACHE)))
            print("mis de côté :", CACHE, "->", dest)
        return 0
    if mode == "--simuler":
        P = charger()
        print("cache : %d paquet(s) sur %d ; réseau : %s" % (len(P), len(PACKS), "coupé" if os.environ.get("PAQUETS_RESEAU", "1") == "0" else "la nuit, une fois par semaine"))
        return 0
    _, msg = relever(forcer="--forcer" in a)
    print("paquets : " + msg)
    return 0                           # une panne n'empêche jamais le calcul qui suit


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
