#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-2.0-or-later
# Repris de Moonlight (Skolven), plugin.video.moonlight/resources/lib/lum/fel.py, commit 95dacb0 (version 4.4.0) :
# digest() tel quel, refresh() sans kodi.* (devenu relever()), la règle de tell() (pas d'alerte à la première lecture) devenue « entrees ».
# Reprise acceptée par l'auteur le 30/12/2026, crédits et mention GPL gardés.
"""fel.py : films qui existent en VRAI Dolby Vision FEL (profil 7, couche complète), en INFORMATION seulement (lot E, 30/12/2026).

Règle stricte (30/12/2026) : aucune recherche, aucun choix, aucune prise de version ; ni lien ni bouton vers une version. Ce module ne lit
qu'un catalogue public et dit « ce film existe sur un disque FEL ». Rien n'est demandé à Radarr, à un indexeur ni au débrideur.

Source : catalogue public d'Appz4Fun (GitHub brut), vérifié sur les disques, relu au plus une fois par jour, la nuit (00:00-07:00), par le
relevé réseau qui précède le calcul des fonctions (media-episodes-fr.service, Wants= du passage media-fonctions-calcul ; aucune minuterie
nouvelle). Licence du catalogue non vérifiée : il reste HORS git et hors publication (cache /var/lib/media-fonctions, sortie data/fonctions/).
Garde-fou repris de Moonlight (LEAST) : un catalogue de moins de 500 titres, illisible ou d'une autre forme = l'ancienne liste est gardée.

Sorties :
  /var/lib/media-fonctions/fel-catalogue.json   {at, tried, films{"movie:<tmdb>": "AAAA-MM-JJ"|""}, entrees{"movie:<tmdb>": epoch}}
      entrees : titres APPARUS dans le catalogue depuis la lecture précédente (jamais à la première lecture), gardés 60 jours ;
  data/fonctions/fel.json (écrit par fonctions.py, passage existant, SANS réseau) : {genere, maj, nb, source, films{tmdb: date|""},
      entrees{tmdb: epoch}} ; films seulement. Lu par la page (fiche, calendrier, sagas) et par le centre de notifications (alerte « existe
      maintenant en vrai FEL » pour un film suivi, profil Parent seulement). Le profil Enfants ne voit rien.

usage : fel.py --simuler                 dit l'état du cache et ce que le relevé ferait ; aucun réseau, n'écrit rien
        fel.py --relever [--forcer]      relit le catalogue s'il a plus d'un jour (la nuit seulement, sauf --forcer)
        fel.py --appliquer               écrit data/fonctions/fel.json depuis le cache (aucun réseau ; fonctions.py le fait aussi)
        fel.py --retour                  met le cache et fel.json de côté (sauvegardes) ; la page n'affiche plus rien
Variables : FEL_SOURCE (fichier JSON qui remplace le réseau, essais), FEL_RESEAU=0 (aucune lecture en ligne), FONCTIONS_ETAT, FONCTIONS_SORTIE."""
import gzip, json, os, shutil, sys, time, urllib.error, urllib.request

sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.abspath(__file__))
if ICI not in sys.path:
    sys.path.insert(0, ICI)
import fonctions_commun as F  # noqa: E402

URL = "https://raw.githubusercontent.com/Appz4Fun/fel-dolby-vision-movies/HEAD/data/releases.json"
CATALOGUE = os.path.join(F.ETAT, "fel-catalogue.json")
SORTIE = "fel.json"
DAY = 86400
LEAST = 500                  # Moonlight : en dessous, la page a changé de forme : on garde l'ancienne liste
TAILLE_MAX = 20 << 20        # 20 Mo lus au plus
GARDE_ENTREES = 60 * DAY     # le centre de notifications regarde 30 jours
SAUVEGARDES = os.environ.get("FONCTIONS_SAUVEGARDES", "/var/lib/autre-service/sauvegardes/fonctions-20261225")
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")


def digest(rows):
    """{'movie:603': '2018-05-22'} : titres confirmés, avec la date du disque quand elle est connue (Moonlight, tel quel)."""
    out = {}
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and r.get('fel_confirmed') and str(r.get('tmdb_id') or '').isdigit():
            k = '%s:%s' % ('tv' if r.get('media_type') == 'tv' else 'movie', r['tmdb_id'])
            day = str(r.get('bluray_release_date') or '')[:10]
            out[k] = min(x for x in (out.get(k), day) if x) if out.get(k) or day else ''      # plusieurs éditions : la première compte
    return out


def ligne(day):
    """« Vrai FEL : disque du 22 mai 2018 », ou « Existe en vrai FEL » sans date (Moonlight line(), textes en clair)."""
    try:
        y, m, d = (int(x) for x in str(day or "").split("-"))
        return "Vrai FEL : disque du %s %s %d" % ("1er" if d == 1 else d, MOIS[m - 1], y)
    except (ValueError, IndexError):
        return "Existe en vrai FEL"


def nuit(maint):
    return 0 <= time.localtime(maint).tm_hour < 7


def lire_en_ligne():
    """Catalogue brut (liste) ; lève OSError / ValueError / EOFError en cas de panne. FEL_SOURCE remplace le réseau (essais)."""
    src = os.environ.get("FEL_SOURCE")
    if src:
        with open(src, "rb") as f:
            raw = f.read(TAILLE_MAX)
        enc = "gzip" if raw[:2] == b"\x1f\x8b" else ""
    else:
        r = urllib.request.Request(URL, headers={"Accept-Encoding": "gzip", "User-Agent": "media-fonctions"})
        with urllib.request.urlopen(r, timeout=30) as f:
            raw, enc = f.read(TAILLE_MAX), f.headers.get("Content-Encoding") or ""
    return json.loads((gzip.decompress(raw) if enc == "gzip" else raw).decode("utf-8"))


def fusion(old, films, maint):
    """[pur] Nouvel état du cache après une lecture réussie. Les titres apparus sont notés, sauf à la première lecture (Moonlight tell())."""
    avant = old.get("films") if isinstance(old.get("films"), dict) else {}
    ent = {k: v for k, v in (old.get("entrees") or {}).items() if isinstance(v, (int, float)) and maint - v < GARDE_ENTREES and k in films} \
        if isinstance(old.get("entrees"), dict) else {}
    if avant:
        for k in films:
            if k not in avant:
                ent[k] = int(maint)
    return {"at": int(maint), "tried": int(maint), "films": films, "entrees": ent}


def relever(maint=None, forcer=False, ecrire=True):
    """Relit le catalogue s'il a plus d'un jour (et pas d'échec depuis moins d'une heure). -> (état, message)."""
    maint = maint or time.time()
    old = F.lire_json(CATALOGUE, {}) or {}
    old = old if isinstance(old, dict) else {}
    if os.environ.get("FEL_RESEAU", "1") == "0" and not os.environ.get("FEL_SOURCE"):
        return old, "lecture en ligne coupée (FEL_RESEAU=0)"
    if not forcer and not nuit(maint):
        return old, "hors de la nuit (00:00-07:00), rien à faire"
    if maint - (old.get("at") or 0) < DAY or maint - (old.get("tried") or 0) < 3600:
        return old, "catalogue lu il y a moins d'un jour, rien à faire"
    try:
        films = digest(lire_en_ligne())
    except (urllib.error.URLError, OSError, EOFError, ValueError) as e:
        films, err = {}, "%s" % type(e).__name__
    else:
        err = ""
    if len(films) < LEAST:
        neuf = dict(old, tried=int(maint))
        msg = "catalogue refusé (%s) : ancienne liste gardée (%d titres)" % (err or "%d titres, forme changée ?" % len(films), len(old.get("films") or {}))
    else:
        neuf = fusion(old, films, maint)
        msg = "catalogue lu : %d titres, %d apparus" % (len(films), sum(1 for v in neuf["entrees"].values() if v == int(maint)))
    if ecrire:
        F.ecrire_json(CATALOGUE, neuf)
    return neuf, msg


def calculer(cat=None):
    """[pur si cat est donné] Cache -> contenu de data/fonctions/fel.json (films seulement, clés = identifiant TMDb en texte)."""
    cat = cat if isinstance(cat, dict) else (F.lire_json(CATALOGUE, {}) or {})
    films = cat.get("films") if isinstance(cat.get("films"), dict) else {}
    ent = cat.get("entrees") if isinstance(cat.get("entrees"), dict) else {}
    fm = {k[6:]: (v if isinstance(v, str) else "") for k, v in films.items() if isinstance(k, str) and k.startswith("movie:") and k[6:].isdigit()}
    at = int(cat.get("at") or 0)                 # date de la lecture, pas du calcul : le fichier ne change que si le catalogue change
    return {"genere": time.strftime("%Y-%m-%d %H:%M", time.localtime(at)) if at else "", "maj": at, "nb": len(fm),
            "source": "Catalogue public des disques Dolby Vision FEL (Appz4Fun), relu chaque nuit. Information seulement.",
            "forme": "films{tmdb: date du disque AAAA-MM-JJ|\"\"} ; entrees{tmdb: epoch} (titres apparus depuis la lecture précédente, 60 jours)",
            "films": fm, "entrees": {k[6:]: int(v) for k, v in ent.items() if isinstance(k, str) and k.startswith("movie:") and k[6:] in fm}}


def main(a):
    mode = a[0] if a else ""
    if mode not in ("--simuler", "--relever", "--appliquer", "--retour"):
        print("usage : fel.py --simuler | --relever [--forcer] | --appliquer | --retour", file=sys.stderr)
        return 2
    if mode == "--retour":
        dest = os.path.join(SAUVEGARDES, "retour-fel", time.strftime("%Y%m%d-%H%M%S"))
        for p in (CATALOGUE, os.path.join(F.SORTIE, SORTIE)):
            if os.path.exists(p):
                os.makedirs(dest, exist_ok=True)
                shutil.move(p, os.path.join(dest, os.path.basename(p)))
                print("mis de côté :", p, "->", dest)
        return 0
    if mode == "--simuler":
        c = F.lire_json(CATALOGUE, {}) or {}
        print("cache : %d titres, lu le %s ; réseau : %s" % (len(c.get("films") or {}), time.strftime("%d/%m %H:%M", time.localtime(c["at"])) if c.get("at") else "jamais",
                                                        "coupé" if os.environ.get("FEL_RESEAU", "1") == "0" else "la nuit seulement, une fois par jour"))
        return 0
    if mode == "--relever":
        _, msg = relever(forcer="--forcer" in a)
        print("fel : " + msg)
        return 0                       # une panne n'empêche jamais le calcul qui suit
    d = calculer()
    F.ecrire_json(os.path.join(F.SORTIE, SORTIE), d)
    print("fel : %d films écrits dans %s" % (d["nb"], SORTIE))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
