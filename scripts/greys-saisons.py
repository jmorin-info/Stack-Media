#!/usr/bin/env python3
"""B2-16 (19/12/2026) : recherche par saison (packs complets seulement, 1 prise par passage depuis la revue I-4), en douceur, des saisons manquantes de Grey's Anatomy (Sonarr id 79, profil « WEB-DL 1080p VO »).
usage : greys-saisons.py --simuler | --appliquer [--max N]   (N saisons au plus par passage, 3 par défaut)
Garde-fous : budget de requêtes Prowlarr (qualite_lib.budget_requetes, part « fond » 150/h) ; au plus 5 prises Sonarr dans l'heure
(seuil de coupure RSS de V1-12) ; 60 s entre deux recherches ; seules les saisons surveillées SANS aucun fichier sont cherchées.
Lancé à la main ou par une minuterie transitoire (systemd-run) ; rien à défaire : les saisons importées se gèrent dans Sonarr."""
import sys, os, time, datetime, json, sqlite3, urllib.error
sys.path.insert(0, "/srv/media-stack/scripts/qualite")
sys.path.insert(0, "/srv/media-stack/scripts/trident")
import qualite_lib as q
from api import call

SERIE = 79
mode = sys.argv[1] if len(sys.argv) > 1 else ""
assert mode in ("--simuler", "--appliquer"), "usage : --simuler | --appliquer [--max N]"
maxi = int(sys.argv[sys.argv.index("--max") + 1]) if "--max" in sys.argv else 3

eps = call("sonarr", "GET", "/episode", params={"seriesId": SERIE})
saisons = sorted({e["seasonNumber"] for e in eps if e["seasonNumber"] > 0 and e["monitored"]})
vides = [s for s in saisons if not any(e.get("hasFile") for e in eps if e["seasonNumber"] == s)]
print("saisons sans fichier :", vides)


def prises_derniere_heure():
    h = call("sonarr", "GET", "/history", params={"pageSize": 100, "sortKey": "date", "sortDirection": "descending", "eventType": 1})
    lim = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=62)).strftime("%Y-%m-%dT%H:%M")
    return len({x.get("downloadId") or x["id"] for x in h["records"] if x["date"] > lim})   # une prise de pack = une ligne par épisode


def garde_quota():
    """19/12 10:00 : une recherche de saison sans pack a pris 10 épisodes isolés sur TorrentLeech (limite Prowlarr 10/h) :
    TorrentLeech « indisponible » dans Sonarr et RSS coupé par hors-cache. Désormais : rien si un RSS est coupé par le quota,
    ni si un indexeur privé a déjà 2 prises dans l'heure (lecture seule de prowlarr.db)."""
    try:
        if (json.load(open("/srv/media-stack/config/hors-cache/etat.json")).get("pauses") or {}): return False, "RSS coupé par hors-cache"
    except (OSError, ValueError):
        return False, "état hors-cache illisible"
    con = sqlite3.connect("file:/srv/media-stack/config/prowlarr/prowlarr.db?mode=ro", uri=True, timeout=10)
    try:
        n = con.execute("SELECT IndexerId, count(*) FROM History WHERE EventType = 1 AND Date > strftime('%Y-%m-%d %H:%M:%S', 'now', '-60 minutes') GROUP BY 1").fetchall()
    finally:
        con.close()
    pire = max([c for i, c in n if i in (1, 2)] or [0])
    return pire < 2, f"prises Prowlarr/h (privés) : {pire}"


# REVUE-CODE I-4 (registre-20261219) : une SeasonSearch pouvait prendre un pack ET des épisodes isolés (10 prises TorrentLeech en 40 s le 19/12).
# Désormais : recherche interactive GET /release (aucune prise), on ne garde que les packs de saison complets acceptés par Sonarr,
# et AU PLUS UNE prise par passage (POST /release du meilleur pack, dans l'ordre de préférence de Sonarr).
faites = 0
for s in vides[:maxi]:
    ok, detail = q.budget_requetes(10, fond=True)
    p = prises_derniere_heure()
    ok2, d2 = garde_quota()
    detail += " ; " + d2
    if not ok or not ok2 or p >= 3:
        print(f"arrêt : budget {detail}, prises Sonarr dans l'heure {p}"); break
    print(f"recherche interactive S{s:02d} ({detail}, prises {p})")
    rels = call("sonarr", "GET", "/release", params={"seriesId": SERIE, "seasonNumber": s}, timeout=300) or []
    packs = [r for r in rels if r.get("fullSeason") and r.get("seasonNumber") == s and r.get("approved") and not r.get("rejected")
             and r.get("downloadAllowed", True)]
    print(f"  {len(rels)} release(s), {len(packs)} pack(s) de saison complet(s) accepté(s)")
    if not packs:
        time.sleep(60)
        continue
    # 22/12 : un pack « hors cache AllDebrid » fait répondre 500 à Sonarr (decypharr : torrent_not_cached) ;
    # ce n'est pas une panne : on essaie le pack suivant (2 essais au plus) puis on passe sans erreur.
    for choix in packs[:2]:
        print(f"  {'(simulation) ' if mode == '--simuler' else ''}prise : {choix.get('title')} [{choix.get('indexer')}]")
        if mode != "--appliquer":
            break
        try:
            call("sonarr", "POST", "/release", {"guid": choix["guid"], "indexerId": choix["indexerId"]})
            faites += 1
            break
        except urllib.error.HTTPError as e:
            print(f"  refusé par Sonarr/Decypharr (HTTP {e.code}, probablement hors cache AllDebrid) : suivant")
    break                      # une seule prise par passage
print(f"{faites} prise(s)")
