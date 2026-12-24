#!/usr/bin/env python3
"""profils-reattribuer.py (pwa-suite-20261224) : rendre à un autre profil du foyer ce qu'un titre a « coûté » au profil par défaut.

La box n'a qu'un profil Kodi : tout ce qui a été regardé sans choisir de profil sur la TV est attribué à Parent. Cet outil pose une RÈGLE
d'attribution durable dans data/profils/regles.json (le journal de visionnage brut n'est jamais réécrit, rien n'est envoyé à la box) :
  - séances mesurées de ce titre attribuées PAR DÉFAUT à --de  ->  --vers (un choix explicite de profil sur la TV l'emporte toujours) ;
  - part reconstituée (relevé Kodi de nuit) et état « vu » de Kodi de ce titre  ->  --vers ;
  - « Reprendre » : la reprise du titre suit ;
  - avec futur (par défaut) : les PROCHAINES lectures de ce titre faites sans choix de profil vont aussi à --vers ; --sans-futur : seulement
    les séances commencées avant la pose de la règle.
Note du titre : --notes copier (défaut ; la note de --de reste, elle est aussi synchronisée avec Kodi), deplacer (retirée de --de : seulement
si --de n'est pas parent, sinon refus, car la synchro Kodi la réimporterait), laisser.
Ma liste : le titre est copié dans la liste de --vers s'il est dans celle de --de (il reste chez --de).

Usage :
  profils-reattribuer.py --simuler   --titre "Série exemple" --de parent --vers <profil>
  profils-reattribuer.py --appliquer --titre "Série exemple" --de parent --vers <profil>
  profils-reattribuer.py --retour    --titre "Série exemple"
Options : --tmdb N --genre tv|movie (au lieu de --titre) ; --sans-futur ; --notes copier|deplacer|laisser ; --data DOSSIER ; --app DOSSIER.
Idempotent : appliquer deux fois ne change rien de plus. Sauvegarde datée avant écriture sous /var/lib/autre-service/sauvegardes/pwa-suite-20261224/.
Le serveur relit la règle à chaque calcul (Bilan et récap : 2 min de cache au plus)."""
import argparse, datetime, json, os, re, shutil, sqlite3, sys, tarfile, time, unicodedata

A = argparse.ArgumentParser(add_help=False)
m = A.add_mutually_exclusive_group(required=True)
m.add_argument("--simuler", action="store_true"); m.add_argument("--appliquer", action="store_true"); m.add_argument("--retour", action="store_true")
A.add_argument("--titre"); A.add_argument("--tmdb", type=int); A.add_argument("--genre", choices=("tv", "movie"))
A.add_argument("--de", default="parent"); A.add_argument("--vers")
A.add_argument("--sans-futur", action="store_true"); A.add_argument("--notes", choices=("copier", "deplacer", "laisser"), default="copier")
A.add_argument("--data", default="/srv/media-stack/config/demandes/data"); A.add_argument("--app", default="/srv/media-stack/config/demandes/app")
A.add_argument("--sauvegardes", default="/var/lib/autre-service/sauvegardes/pwa-suite-20261224")
ARGS = A.parse_args()

os.environ["DEMANDES_ETAT"] = os.path.join(ARGS.data, "etat.db")
sys.path.insert(0, ARGS.app)
import foyer  # noqa: E402
import retro  # noqa: E402


class _Dispo:      # le calcul hors serveur n'a pas besoin de Radarr/Sonarr (titres pris dans le relevé et le journal)
    @staticmethod
    def titres_arr(genre):
        return []


retro.init({"dispo": _Dispo(), "log": lambda *a: None})
PROFILS = os.path.join(ARGS.data, "profils")
REGLES = os.path.join(PROFILS, "regles.json")


def plat(x):
    return re.sub(r"[^a-z0-9]+", "", unicodedata.normalize("NFD", str(x or "")).encode("ascii", "ignore").decode().lower())


def trouver_titre():
    """-> (genre, tmdb, titre) d'après --tmdb/--genre ou --titre (relevé Kodi, journal, notes)."""
    if ARGS.tmdb:
        return ARGS.genre or "tv", ARGS.tmdb, ARGS.titre or ""
    if not ARGS.titre:
        sys.exit("--titre ou --tmdb requis")
    cible, vus = plat(ARGS.titre), {}
    r = retro._lire(retro.RELEVE, {})
    for s in r.get("series") or []:
        if str(s.get("tmdb") or "").isdigit():
            vus.setdefault(("tv", int(s["tmdb"])), s.get("titre"))
    for f in r.get("films") or []:
        if str(f.get("tmdb") or "").isdigit():
            vus.setdefault(("movie", int(f["tmdb"])), f.get("titre"))
    for x in retro.journal():
        if x.get("type") == "episode" and x.get("tmdb_serie"):
            vus.setdefault(("tv", int(x["tmdb_serie"])), x.get("serie"))
        elif x.get("type") == "movie" and x.get("tmdb"):
            vus.setdefault(("movie", int(x["tmdb"])), x.get("titre"))
    tr = [(g, t, n) for (g, t), n in vus.items() if plat(n) == cible and (not ARGS.genre or g == ARGS.genre)]
    if len(tr) != 1:
        sys.exit("titre %r : %d correspondance(s) %s ; préciser --tmdb et --genre" % (ARGS.titre, len(tr), tr[:5]))
    return tr[0]


def lire_regles():
    try:
        with open(REGLES, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {"regles": []}
    except (OSError, ValueError):
        return {"regles": []}


def chiffres(R, genre, tmdb):
    """{profil: {"h": heures, "ep": épisodes, "h2026":…, "ep2026":…}} pour ce titre, avec les règles R (Foyer = somme)."""
    sauve = foyer.regles
    foyer.regles = lambda: R
    try:
        ev = retro.evenements()[0]
    finally:
        foyer.regles = sauve
    out = {}
    for e in ev:
        ok = (e["type"] == "episode" and genre == "tv" and int(e.get("serie_tmdb") or 0) == tmdb) or (e["type"] == "movie" and genre == "movie" and int(e.get("tmdb") or 0) == tmdb)
        if not ok:
            continue
        q = e.get("qui") or "parent"
        for k in (q, "Foyer"):
            c = out.setdefault(k, {"h": 0.0, "ep": 0, "h2026": 0.0, "ep2026": 0, "mesure_h": 0.0, "reconstitue_h": 0.0})
            c["h"] += e["min"] / 60; c["ep"] += 1
            c["mesure_h" if e["src"] == "mesure" else "reconstitue_h"] += e["min"] / 60
            if e["date"].year == 2026:
                c["h2026"] += e["min"] / 60; c["ep2026"] += 1
    return {k: {x: (round(v, 1) if isinstance(v, float) else v) for x, v in c.items()} for k, c in out.items()}


def montrer(titre, avant, apres, de, vers):
    print("%s : heures (épisodes), tout l'historique / 2026 ; mesuré + reconstitué" % titre)
    for k in (de, vers, "Foyer"):
        a, b = avant.get(k, {}), apres.get(k, {})
        f = lambda c: "%5.1f h (%3d)  2026 : %5.1f h (%3d)  [mesuré %.1f h + reconstitué %.1f h]" % (c.get("h", 0), c.get("ep", 0), c.get("h2026", 0), c.get("ep2026", 0), c.get("mesure_h", 0), c.get("reconstitue_h", 0))
        print("  %-9s avant %s" % (k, f(a)))
        print("  %-9s après %s" % ("", f(b)))


def sauvegarder(nom):
    d = os.path.join(ARGS.sauvegardes, "reattribuer-%s-%s" % (nom, time.strftime("%Y%m%d-%H%M%S")))
    os.makedirs(d, exist_ok=True)
    for f in ("profils/regles.json", "ma-liste.json"):
        p = os.path.join(ARGS.data, f)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(d, f.replace("/", "_")))
    src = sqlite3.connect(os.path.join(ARGS.data, "notes.db"))
    dst = sqlite3.connect(os.path.join(d, "notes.db"))
    src.backup(dst); dst.close(); src.close()
    return d


def ecrire_regles(d):
    os.makedirs(PROFILS, exist_ok=True)
    t = REGLES + ".tmp"
    with open(t, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(t, REGLES)


def notes(genre, tmdb, de, vers, mode, appliquer):
    """-> texte de ce qui est (ou serait) fait pour la note."""
    c = sqlite3.connect(os.path.join(ARGS.data, "notes.db"), timeout=10)
    try:
        r = c.execute("SELECT etoiles, titre, annee FROM notes WHERE profil=? AND genre=? AND tmdb=? AND etoiles>0", (de, genre, tmdb)).fetchone()
        v = c.execute("SELECT etoiles FROM notes WHERE profil=? AND genre=? AND tmdb=? AND etoiles>0", (vers, genre, tmdb)).fetchone()
        if not r:
            return "note : aucune chez %s" % de
        if mode == "laisser":
            return "note : %d étoile(s) chez %s, laissée" % (r[0], de)
        if mode == "deplacer" and de == "parent":
            return "note : déplacement refusé (la note de Parent est synchronisée avec Kodi et serait réimportée) ; utiliser --notes copier"
        if v:
            txt = "note : %s a déjà sa propre note (%d étoile(s)), rien copié" % (vers, v[0])
        else:
            txt = "note : %d étoile(s) de %s %s %s" % (r[0], de, "copiée vers" if mode == "copier" else "déplacée vers", vers)
            if appliquer:
                now = int(time.time())
                with c:
                    c.execute("INSERT OR REPLACE INTO notes VALUES (?,?,?,?,?,?,?,?,?,?)", (vers, genre, tmdb, r[0], r[1], r[2], now, "reattribution", None, ""))
                    c.execute("INSERT INTO notes_hist VALUES (?,?,?,?,?,?)", (now, vers, genre, tmdb, r[0], "reattribution"))
        if mode == "deplacer" and appliquer:
            with c:
                c.execute("DELETE FROM notes WHERE profil=? AND genre=? AND tmdb=?", (de, genre, tmdb))
        return txt
    finally:
        c.close()


def ma_liste(genre, tmdb, de, vers, appliquer):
    p = os.path.join(ARGS.data, "ma-liste.json")
    try:
        with open(p, encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError):
        return "Ma liste : illisible, rien fait"
    est = lambda x: isinstance(x, dict) and str(x.get("tmdb")) == str(tmdb) and (x.get("type") or x.get("genre") or genre) in (genre, "series" if genre == "tv" else "film")
    chez_de = [x for x in (m.get(de) or []) if est(x)]
    if not chez_de:
        return "Ma liste : le titre n'est pas dans la liste de %s, rien fait" % de
    if any(est(x) for x in (m.get(vers) or [])):
        return "Ma liste : déjà dans la liste de %s" % vers
    if appliquer:
        m.setdefault(vers, []).append(dict(chez_de[0], source=chez_de[0].get("source", "web")))
        t = p + ".tmp"
        with open(t, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False)
        os.replace(t, p)
    return "Ma liste : copié dans la liste de %s (reste chez %s)" % (vers, de)


def main():
    genre, tmdb, titre = trouver_titre()
    titre = titre or ARGS.titre or "%s:%d" % (genre, tmdb)
    D = lire_regles()
    R0 = [r for r in D.get("regles") or [] if isinstance(r, dict)]
    existante = next((r for r in R0 if r.get("genre") == genre and int(r.get("tmdb") or 0) == tmdb), None)
    if ARGS.retour:
        if not existante:
            print("aucune règle pour %s (%s:%d) : rien à faire" % (titre, genre, tmdb)); return
        R1 = [r for r in R0 if r is not existante]
        montrer(titre, chiffres(R0, genre, tmdb), chiffres(R1, genre, tmdb), existante.get("de", "parent"), existante["vers"], )
        d = sauvegarder("retour")
        c = sqlite3.connect(os.path.join(ARGS.data, "notes.db"), timeout=10)
        with c:
            n = c.execute("DELETE FROM notes WHERE profil=? AND genre=? AND tmdb=? AND source='reattribution'", (existante["vers"], genre, tmdb)).rowcount
        c.close()
        ecrire_regles(dict(D, regles=R1))
        print("règle retirée ; note copiée retirée : %d ; sauvegarde : %s" % (n, d))
        print("Ma liste : une copie éventuelle chez %s reste (à retirer dans la page si besoin)" % existante["vers"])
        return
    if not ARGS.vers or not foyer.connu(ARGS.vers) or not foyer.connu(ARGS.de) or ARGS.vers == ARGS.de:
        sys.exit("--de et --vers : deux profils existants et différents (%s)" % ", ".join(p["id"] for p in foyer.liste()))
    if foyer.enfant(ARGS.vers) != foyer.enfant(ARGS.de):
        sys.exit("refus : on ne déplace pas un titre entre un profil enfant et un profil adulte")
    regle = {"genre": genre, "tmdb": tmdb, "titre": titre, "de": ARGS.de, "vers": ARGS.vers, "futur": not ARGS.sans_futur,
             "pose": (existante or {}).get("pose") or int(time.time()), "par": "profils-reattribuer"}
    R1 = [r for r in R0 if r is not existante] + [regle]
    montrer(titre, chiffres(R0, genre, tmdb), chiffres(R1, genre, tmdb), ARGS.de, ARGS.vers)
    meme = existante and all(existante.get(k) == regle[k] for k in ("de", "vers", "futur"))
    print("règle :", json.dumps(regle, ensure_ascii=False), "(déjà en place)" if meme else "")
    if ARGS.simuler:
        print(notes(genre, tmdb, ARGS.de, ARGS.vers, ARGS.notes, False))
        print(ma_liste(genre, tmdb, ARGS.de, ARGS.vers, False))
        print("SIMULATION : rien écrit"); return
    d = sauvegarder("appliquer")
    if not meme:
        ecrire_regles(dict(D, regles=R1))
    print(notes(genre, tmdb, ARGS.de, ARGS.vers, ARGS.notes, True))
    print(ma_liste(genre, tmdb, ARGS.de, ARGS.vers, True))
    print("appliqué ; sauvegarde : %s" % d)
    print("retour : %s --retour --tmdb %d --genre %s" % (os.path.abspath(__file__), tmdb, genre))


if __name__ == "__main__":
    main()
