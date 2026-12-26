# -*- coding: utf-8 -*-
"""notes : notes personnelles (Je n'aime pas / J'aime / J'adore), statut « gardé / en streaming / supprimé » et page « Gardés / supprimés récemment »
(chantier notes-20261222, demande de jmorin du 22/12/2026). Module de media-demandes (stdlib seule), chargé par serveur.py.

NOTES : source de vérité = /data/notes.db (SQLite, un enregistrement par profil Parent / Enfants et par titre).
  - 3 niveaux à l'écran, convertis en étoiles 1 à 5 : Je n'aime pas = 1, J'aime = 4, J'adore = 5 (3 = « Moyen », reçu de la télé seulement).
  - Kodi (profil Parent SEULEMENT) : champ natif userrating, de 1 à 10 = 2 x étoiles (importé : étoiles = ceil(note / 2)).
  - Ce module N'APPELLE JAMAIS Kodi. La synchro (lecture des userrating de Kodi, écriture de userrating seul quand la box est libre) est faite par la station :
    scripts/notes-synchro.py (minuterie media-notes-synchro). Une note posée ici passe en « a_ecrire » ; la station l'écrit plus tard.
STATUT d'un titre (lecture seule, aucune suppression ici) : « Gardé » (fichier réel : disque de la station ou Trident), « En streaming (AllDebrid) » (lien),
  « Supprimé le JJ/MM » (journal des suppressions manuelles, avec « Le remettre »), « Demandé ». Aucune règle de suppression automatique d'un titre non regardé
  n'existe dans la pile (vérifié au 22/12/2026) : « Sera retiré le JJ/MM » n'est donc JAMAIS affiché (retrait_prevu() renvoie None).
Routes (identifiants web, mêmes contrôles anti-CSRF que /w/action ; jeton pour /api/*) :
  GET  /notes.js                      script de la page
  GET  /w/note?type=&tmdb=            {note, statut}
  POST /w/noter {type,tmdb,niveau|etoiles,titre?,annee?}   pose (ou retire, niveau "aucune") une note
  GET  /w/a-noter                     titres vus récemment et pas encore notés
  GET  /w/gardes-supprimes            page « Gardés / supprimés récemment »
  GET  /api/notes?profil=             notes du profil (jeton) ; POST /api/noter (jeton, depuis l'add-on Kodi) ; GET /api/statut?type=&tmdb= (jeton)
Profil Enfants : peut noter (ses notes restent à part, jamais envoyées à Kodi) ; ni « Garder », ni « Le remettre »."""
import datetime, json, math, os, re, sqlite3, sys, threading, time

E = os.environ
CTX = {}
DB = E.get("NOTES_DB", os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "notes.db"))
APP = os.path.dirname(os.path.abspath(__file__))
try:
    import foyer      # pwa-suite-20261224 : la liste des profils vient du registre du foyer (titulaire, second adulte, Enfants…)
    PROFILS = foyer.TOUS
except ImportError:       # essais hors ligne sans foyer.py
    foyer = None
    PROFILS = ("parent", "enfants")
NIVEAUX = {"aime_pas": 1, "aime": 4, "adore": 5, "aucune": 0}
LIBELLES = {1: "Je n'aime pas", 2: "Je n'aime pas", 3: "Moyen", 4: "J'aime", 5: "J'adore"}
SOURCES = ("PWA", "TV", "Assistant", "Kodi")
try:   # pwa-suite-20261224 : délai de la corbeille (14 jours), lu à un seul endroit (corbeille.py)
    import corbeille
except ImportError:   # module chargé par son chemin (essais) : corbeille.py est à côté
    import importlib.util as _iu, os as _os
    _sp = _iu.spec_from_file_location("corbeille", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "corbeille.py"))
    corbeille = _iu.module_from_spec(_sp)
    _sp.loader.exec_module(corbeille)
JOURS_CORBEILLE = corbeille.JOURS     # corbeille de la médiathèque : 14 jours depuis le 25/12 (30 avant ; corbeille.py, seul réglage)
VERROU = threading.RLock()
_MEMO = {}


def init(ctx):
    CTX.update(ctx)
    con().close()


def log(m):
    try:
        CTX["log"]("notes : " + m)
    except Exception:
        pass


def mod(nom):
    return sys.modules.get(nom)


# ---------------------------------------------------------------- base
def con():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.execute("PRAGMA busy_timeout=10000")
    c.execute("CREATE TABLE IF NOT EXISTS notes (profil TEXT, genre TEXT, tmdb INTEGER, etoiles INTEGER, titre TEXT, annee INTEGER, quand INTEGER, source TEXT, "
              "kodi_val INTEGER, kodi_etat TEXT, PRIMARY KEY (profil, genre, tmdb))")
    c.execute("CREATE TABLE IF NOT EXISTS notes_hist (quand INTEGER, profil TEXT, genre TEXT, tmdb INTEGER, etoiles INTEGER, source TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS suppressions (genre TEXT, tmdb INTEGER, titre TEXT, annee INTEGER, poster TEXT, quand INTEGER, source TEXT, "
              "PRIMARY KEY (genre, tmdb, quand))")
    return c


def etoiles_depuis_kodi(v):
    """userrating Kodi (1 à 10) -> étoiles (1 à 5)."""
    v = int(v or 0)
    return 0 if v <= 0 else min(5, (v + 1) // 2)


def kodi_depuis_etoiles(e):
    return max(0, min(10, 2 * int(e or 0)))


def libelle(e):
    return LIBELLES.get(int(e or 0), "")


def _etoiles(niveau=None, etoiles=None):
    if niveau is not None:
        if niveau not in NIVEAUX:
            raise ValueError("niveau inconnu")
        return NIVEAUX[niveau]
    try:
        e = int(etoiles)
    except (TypeError, ValueError):
        raise ValueError("note invalide")
    if not 0 <= e <= 5:
        raise ValueError("note hors limites")
    return e


# ---------------------------------------------------------------- notes
def noter(profil, genre, tmdb, niveau=None, etoiles=None, titre="", annee=None, source="PWA", kodi_val=None, kodi_etat=None):
    """Pose (étoiles 1-5) ou retire (0 / « aucune ») la note. -> dict de la note. Pour Parent, la note passe en « a_ecrire » (la station l'écrira dans Kodi)
    sauf si elle vient de Kodi (kodi_etat='synchro')."""
    if profil not in PROFILS or genre not in ("movie", "tv"):
        raise ValueError("requête invalide")
    tmdb = int(tmdb)
    e = _etoiles(niveau, etoiles)
    source = source if source in SOURCES else "PWA"
    titre = " ".join(str(titre or "").split())[:120]
    with VERROU:
        c = con()
        try:
            avant = c.execute("SELECT etoiles, titre, annee, kodi_val FROM notes WHERE profil=? AND genre=? AND tmdb=?", (profil, genre, tmdb)).fetchone()
            if avant and not titre:
                titre = avant[1] or ""
            if annee is None and avant:
                annee = avant[2]
            if not titre:
                titre = _titre_connu(genre, tmdb) or ""
            if kodi_etat is None:
                kodi_etat = "a_ecrire" if profil == "parent" else ""
            kv = kodi_val if kodi_val is not None else (avant[3] if avant else None)
            if e == 0 and not avant:
                return {"profil": profil, "type": genre, "tmdb": tmdb, "etoiles": 0, "niveau": "", "libelle": ""}
            c.execute("INSERT OR REPLACE INTO notes VALUES (?,?,?,?,?,?,?,?,?,?)", (profil, genre, tmdb, e, titre, annee, int(time.time()), source, kv, kodi_etat))
            c.execute("INSERT INTO notes_hist VALUES (?,?,?,?,?,?)", (int(time.time()), profil, genre, tmdb, e, source))
            c.commit()
        finally:
            c.close()
    _MEMO.clear()
    return {"profil": profil, "type": genre, "tmdb": tmdb, "etoiles": e, "niveau": niveau_de(e), "libelle": libelle(e), "titre": titre, "source": source}


def niveau_de(e):
    e = int(e or 0)
    return "" if e <= 0 else "aime_pas" if e <= 2 else "adore" if e >= 5 else "aime" if e == 4 else "moyen"


def _titre_connu(genre, tmdb):
    try:
        m = CTX["dispo"].lire("meta", "%s:%d" % (genre, tmdb), 0)
        return (m or {}).get("titre")
    except Exception:
        return None


def lire(profil, genre, tmdb):
    c = con()
    try:
        r = c.execute("SELECT etoiles, titre, annee, quand, source, kodi_etat FROM notes WHERE profil=? AND genre=? AND tmdb=? AND etoiles>0",
                      (profil, genre, int(tmdb))).fetchone()
    finally:
        c.close()
    if not r:
        return None
    return {"etoiles": r[0], "niveau": niveau_de(r[0]), "libelle": libelle(r[0]), "titre": r[1], "annee": r[2], "quand": r[3], "date": datetime.date.fromtimestamp(r[3]).strftime("%d/%m"),
            "source": r[4], "kodi_etat": r[5]}


def toutes(profil):
    """-> {(genre, tmdb): {etoiles, titre, annee, quand}} (notes > 0)."""
    def f():
        c = con()
        try:
            return {(g, t): {"etoiles": e, "titre": ti, "annee": a, "quand": q} for g, t, e, ti, a, q in
                    c.execute("SELECT genre, tmdb, etoiles, titre, annee, quand FROM notes WHERE profil=? AND etoiles>0", (profil,))}
        finally:
            c.close()
    c_ = _MEMO.get("toutes:" + profil)
    if c_ and time.time() - c_[0] < 15:
        return c_[1]
    v = f()
    _MEMO["toutes:" + profil] = (time.time(), v)
    return v


def rejetes(profil):
    """Clés « type:tmdb » à ne plus suggérer (Je n'aime pas, 1 ou 2 étoiles). Rien n'est supprimé : seulement masqué des suggestions."""
    return {"%s:%d" % k for k, v in toutes(profil).items() if v["etoiles"] <= 2}


def en_attente_kodi():
    c = con()
    try:
        return c.execute("SELECT genre, tmdb, etoiles, titre FROM notes WHERE profil='parent' AND kodi_etat='a_ecrire'").fetchall()
    finally:
        c.close()


# ---------------------------------------------------------------- goûts déduits des notes (assistant et « Pour toi »)
def _fiche_cache(genre, tmdb):
    g = mod("gouts")
    try:
        return g.fiche(genre, int(tmdb), cache_seul=True) if g else None
    except Exception:
        return None


def profil_notes(profil):
    """Agrège les titres notés : {'aimes': {genres, personnes, langues, pays, titres}, 'rejetes': {...}}. Les poids : 1 étoile = -1,5 ; 2 = -1 ; 3 = 0 ; 4 = +1 ; 5 = +2."""
    cle = "pn:" + profil
    c_ = _MEMO.get(cle)
    if c_ and time.time() - c_[0] < 60:
        return c_[1]
    P = {"genres": {}, "personnes": {}, "langues": {}, "pays": {}, "titres": []}
    poids = {1: -1.5, 2: -1.0, 3: 0.0, 4: 1.0, 5: 2.0}
    for (g, t), n in toutes(profil).items():
        w = poids.get(n["etoiles"], 0.0)
        f = _fiche_cache(g, t) or {}
        P["titres"].append({"type": g, "tmdb": t, "titre": n["titre"] or f.get("titre") or "", "etoiles": n["etoiles"], "w": w})
        if not w:
            continue
        for x in f.get("genres") or []:
            P["genres"][x] = P["genres"].get(x, 0) + w
        for x in (f.get("realisateurs") or []):
            P["personnes"][x] = P["personnes"].get(x, 0) + 1.5 * w
        for x in (f.get("acteurs") or [])[:5]:
            P["personnes"][x] = P["personnes"].get(x, 0) + 0.6 * w
        if f.get("langue"):
            P["langues"][f["langue"]] = P["langues"].get(f["langue"], 0) + w
        for x in f.get("pays") or []:
            P["pays"][x] = P["pays"].get(x, 0) + w
    _MEMO[cle] = (time.time(), P)
    return P


def affinite_notes(profil, genres=(), realisateurs=(), acteurs=(), langue="", pays=(), titre_ref=None):
    """-> (score entre -1 et +1, phrase « parce que tu as adoré X » ou ""). Score : genres, personnes, langue, pays des titres notés ; une note directe l'emporte."""
    P = profil_notes(profil)
    if not P["titres"]:
        return 0.0, ""
    s = 0.0
    for g in genres or []:
        s += 0.18 * max(-2.0, min(3.0, P["genres"].get(g, 0)))
    for p in list(realisateurs or []) + list(acteurs or [])[:5]:
        s += 0.12 * max(-3.0, min(3.0, P["personnes"].get(p, 0)))
    if langue:
        s += 0.06 * max(-3.0, min(3.0, P["langues"].get(langue, 0)))
    for p in pays or []:
        s += 0.05 * max(-3.0, min(3.0, P["pays"].get(p, 0)))
    return max(-1.0, min(1.0, s / 2.5)), ""


def parce_que(profil, genre, tmdb, genres=(), realisateurs=(), acteurs=(), langue=""):
    """Une ligne « Parce que tu as adoré Arrival » : le titre noté (4-5 étoiles) qui a le plus en commun avec le candidat (recommandation TMDb, réalisateur,
    acteurs, genres, langue). Fiches en cache seulement. "" si rien de net."""
    P = profil_notes(profil)
    meilleur, pm = None, 0.0
    for t in P["titres"]:
        if t["etoiles"] < 4 or (t["type"], t["tmdb"]) == (genre, int(tmdb)):
            continue
        f = _fiche_cache(t["type"], t["tmdb"]) or {}
        s = 0.0
        if int(tmdb) in {x.get("tmdb") for x in f.get("reco") or []}:
            s += 2.0
        if set(f.get("realisateurs") or []) & set(realisateurs or []):
            s += 1.5
        s += 0.5 * len(set(f.get("acteurs") or []) & set(acteurs or []))
        gi = set(f.get("genres") or []) & set(genres or [])
        s += 0.6 * len(gi) + (0.3 if langue and f.get("langue") == langue else 0)
        s *= 1.2 if t["etoiles"] == 5 else 1.0
        if s > pm:
            meilleur, pm = t, s
    if meilleur and pm >= 1.2 and meilleur["titre"]:
        return "Parce que tu as %s « %s »" % ("adoré" if meilleur["etoiles"] == 5 else "aimé", meilleur["titre"])
    return ""


# ---------------------------------------------------------------- suppressions (journal)
def enregistrer_suppression(genre, tmdb, titre, annee=None, poster="", source="web"):
    """Appelé après une suppression manuelle réussie (serveur.supprimer, biblio._supprimer). Ne lève jamais."""
    try:
        if not tmdb:
            return
        c = con()
        try:
            c.execute("INSERT OR REPLACE INTO suppressions VALUES (?,?,?,?,?,?,?)", (genre, int(tmdb), str(titre)[:120], annee, str(poster or "")[:300], int(time.time()), str(source)[:20]))
            c.commit()
        finally:
            c.close()
        _MEMO.clear()
    except Exception as e:
        log("suppression non journalisée : %s" % type(e).__name__)


def derniere_suppression(genre, tmdb):
    c = con()
    try:
        return c.execute("SELECT titre, annee, poster, quand, source FROM suppressions WHERE genre=? AND tmdb=? ORDER BY quand DESC LIMIT 1", (genre, int(tmdb))).fetchone()
    finally:
        c.close()


def suppression_par_titre(ref):
    """Dernière suppression dont le titre ressemble à `ref` (sans accents ni casse) -> dict ou None ; un titre revenu dans Radarr/Sonarr est ignoré."""
    import unicodedata
    def n(x):
        return re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFD", x or "").encode("ascii", "ignore").decode().lower()).strip()
    cible = n(ref)
    if len(cible) < 3:
        return None
    c = con()
    try:
        lignes = c.execute("SELECT genre, tmdb, titre, annee, poster, quand, source FROM suppressions ORDER BY quand DESC").fetchall()
    finally:
        c.close()
    for g, t, ti, an, po, q, src in lignes:
        if n(ti) == cible or cible in n(ti).split(" ") and len(cible) > 5:
            if _arr_titre(g, t):
                continue
            return {"type": g, "tmdb": t, "titre": ti, "annee": an, "poster": po, "quand": q, "source": src}
    return None


# ---------------------------------------------------------------- statut
def retrait_prevu(genre, t):
    """None, toujours : aucune règle de suppression automatique d'un titre non regardé n'existe (Cleanuparr ne traite que la file de téléchargement,
    Decypharr renouvelle des liens, media-kodi-nettoyage retire des FICHES Kodi dont le fichier a disparu, media-trident-corbeille purge des doublons déjà mis
    de côté). Ne pas inventer de date."""
    return None


def _arr_titre(genre, tmdb):
    d = mod("dispo")
    try:
        for t in d.titres_arr(genre):
            if str(t.get("tmdbId")) == str(tmdb):
                return t
    except Exception:
        pass
    return None


def provenance_titre(genre, t):
    """-> (n_streaming, n_disque, trident). Fichiers : lien vers /mnt/debrid = streaming ; fichier réel = disque ; Trident (chemin) = disque Trident."""
    cle = ("prov", genre, t.get("id"), (t.get("statistics") or {}).get("episodeFileCount"), (t.get("movieFile") or {}).get("size"))
    c_ = _MEMO.get(cle)
    if c_ and time.time() - c_[0] < 300:
        return c_[1]
    chemin = t.get("path") or ""
    trident = chemin.startswith("/data/trident/")
    a = h = 0
    if trident:
        h = 1 if genre == "movie" else max(1, (t.get("statistics") or {}).get("episodeFileCount") or 1)
    elif genre == "movie":
        p = (t.get("movieFile") or {}).get("path") or ""
        if p:
            try:
                if os.path.islink(p) and os.readlink(p).startswith("/mnt/debrid/"):
                    a = 1
                else:
                    h = 1
            except OSError:
                h = 1
    else:
        n = 0
        for rac, _, fs in os.walk(chemin or "/nonexistent"):
            for f in fs:
                if re.search(r"\.(mkv|mp4|avi|m2ts|ts|webm)$", f, re.I):
                    n += 1
                    try:
                        if os.path.islink(os.path.join(rac, f)) and os.readlink(os.path.join(rac, f)).startswith("/mnt/debrid/"):
                            a += 1
                        else:
                            h += 1
                    except OSError:
                        h += 1
                    if n >= 600:
                        break
            if n >= 600:
                break
    r = (a, h, trident)
    _MEMO[cle] = (time.time(), r)
    return r


def _jour(ts):
    return datetime.date.fromtimestamp(ts).strftime("%d/%m")


def _date_garde(genre, tmdb):
    g = mod("garder_disque")
    try:
        d, _ = g.lire_etat()
        for x in d.get("registre") or []:
            if (x.get("ids") or {}).get("tmdb_id") == int(tmdb) and x.get("etat") == "sur_le_disque":
                return str(x.get("date") or "")[:10]
    except Exception:
        pass
    return ""


def _marque_garde(genre, id_):
    try:
        return (genre, id_) in mod("__main__").gardes()
    except Exception:
        return False


def statut(genre, tmdb, profil="parent"):
    """-> {code, texte, detail, remettre, garder_possible, trident, date?}. code : garde | partiel | streaming | demande | supprime | absent."""
    tmdb = int(tmdb)
    s = {"type": genre, "tmdb": tmdb, "code": "absent", "texte": "", "detail": "", "remettre": False, "garder_possible": False, "trident": False,
         "retrait_prevu": None, "marque_garde": False}
    t = _arr_titre(genre, tmdb)
    avec_fichier = bool(t and (t.get("hasFile") if genre == "movie" else ((t.get("statistics") or {}).get("episodeFileCount") or 0) > 0))
    if t and avec_fichier:
        a, h, trident = provenance_titre(genre, t)
        s["trident"] = trident
        s["marque_garde"] = _marque_garde(genre, t["id"])
        if h and not a:
            s["code"], s["texte"] = "garde", "Gardé"
            s["detail"] = "Fichier sur le disque Trident : jamais supprimé automatiquement." if trident else "Fichier sur le disque de la station."
            d = _date_garde(genre, tmdb)
            if d:
                s["date"] = d
                s["detail"] += " Gardé depuis le %s/%s." % (d[8:10], d[5:7])
        elif h and a:
            s["code"], s["texte"] = "partiel", "Gardé en partie"
            s["detail"] = "%d épisode%s sur le disque, %d en streaming (AllDebrid)." % (h, "s" if h > 1 else "", a)
            s["garder_possible"] = profil == "parent"
        elif a:
            s["code"], s["texte"] = "streaming", "En streaming (AllDebrid)"
            s["detail"] = "Lu à la demande depuis AllDebrid ; rien n'est retiré automatiquement." + (" Tu l'as protégé du ménage : il n'est jamais proposé à la suppression." if s["marque_garde"] else "")
            s["garder_possible"] = profil == "parent"
        else:
            s["code"], s["texte"] = "demande", "Dans la médiathèque"
        s["retrait_prevu"] = retrait_prevu(genre, t)
        return s
    sup = derniere_suppression(genre, tmdb)
    if sup and not t:
        s["code"], s["texte"] = "supprime", "Supprimé le " + _jour(sup[3])
        fin = sup[3] + JOURS_CORBEILLE * 86400
        s["detail"] = ("Retiré de la médiathèque ; les fichiers restent en corbeille jusqu'au %s." % _jour(fin)) if time.time() < fin else "Retiré de la médiathèque."
        s["remettre"] = profil == "parent"
        s["date"] = datetime.date.fromtimestamp(sup[3]).isoformat()
        return s
    if t:
        s["code"], s["texte"], s["detail"] = "demande", "Demandé", "Dans Radarr/Sonarr, pas encore de fichier."
    return s


# ---------------------------------------------------------------- listes
def _poster(genre, tmdb, t=None):
    p = ""
    try:
        if t:
            p = mod("portail")._affiche_arr(t)
        if not p:
            p = (CTX["dispo"].lire("meta", "%s:%d" % (genre, tmdb), 0) or {}).get("poster") or ""
    except Exception:
        pass
    return p


def _carte(genre, tmdb, titre, annee, t=None):
    return {"type": genre, "tmdb": int(tmdb), "titre": titre, "annee": annee, "poster": _poster(genre, int(tmdb), t)}


def a_noter(profil, limite=12, jours=21):
    """Films et séries vus récemment par CE profil et pas encore notés : donnée commune « vu » (vues.de, data/fonctions/vus/<profil>.json, pwa-verif-20261226).
    Fichier absent : relevé Kodi de la nuit, pour le titulaire seulement (la télé ne sait pas qui regardait)."""
    cle = ("anoter", profil, limite, jours)
    c_ = _MEMO.get(cle)
    if c_ and time.time() - c_[0] < 60:
        return c_[1]
    notes = toutes(profil)
    V = r = None
    try:
        V = mod("vues").de(profil) if mod("vues") else None
        r = mod("biblio")._lire(mod("biblio").RELEVE, {}) if V is None and profil == "parent" else None
    except Exception:
        pass
    r = r or {}
    auj = datetime.date.today()
    out = []
    for g, L in (("movie", V["films"]), ("tv", V["series"])) if V else ():
        for t, x in L.items():
            q = x.get("quand")
            if isinstance(t, int) and isinstance(q, (int, float)) and q and (g, t) not in notes:
                d = datetime.date.fromtimestamp(q)
                if (auj - d).days <= jours:
                    out.append((d, g, t, x.get("titre") or _titre_connu(g, t), x.get("annee")))
    for x in r.get("films") or []:
        if not (str(x.get("tmdb")).isdigit() and x.get("vu") and x.get("der")):
            continue
        try:
            d = datetime.date.fromisoformat(x["der"])
        except ValueError:
            continue
        if (auj - d).days <= jours and ("movie", int(x["tmdb"])) not in notes:
            out.append((d, "movie", int(x["tmdb"]), x.get("titre"), x.get("annee")))
    for s in r.get("series") or []:
        if not (str(s.get("tmdb")).isdigit() and s.get("vus") and s.get("der")):
            continue
        try:
            d = datetime.date.fromisoformat(s["der"])
        except ValueError:
            continue
        if (auj - d).days <= jours and ("tv", int(s["tmdb"])) not in notes:
            out.append((d, "tv", int(s["tmdb"]), s.get("titre"), None))
    out.sort(key=lambda x: x[0], reverse=True)
    res = []
    for d, g, t, ti, an in out:
        if profil == "enfants":
            try:
                if not mod("options").ok_enfants_complet(g, t):
                    continue
            except Exception:
                continue
        arr = _arr_titre(g, t)
        c = _carte(g, t, (mod("portail")._titre_fr(g, t, ti or "?") if mod("portail") else ti), an or (arr or {}).get("year"), arr)
        c["vu_le"] = "%s/%s" % (d.isoformat()[8:10], d.isoformat()[5:7])
        res.append(c)
        if len(res) >= limite:
            break
    _MEMO[cle] = (time.time(), res)
    return res


def _series_gardees(d):
    """pwa-vlc-20261222 : {tmdb: {"saisons": {n: épisodes sur le disque}, "encours": n}} d'après l'état publié du rapatriement (lecture seule)."""
    out = {}
    for x in d.get("registre") or []:
        ids = x.get("ids") or {}
        if x.get("etat") == "sur_le_disque" and x.get("type") != "film" and ids.get("tmdb_id"):
            s = out.setdefault(int(ids["tmdb_id"]), {"saisons": {}, "encours": 0, "eps": set()})
            cle = (ids.get("saison"), ids.get("episode"), ids.get("sonarr_episode_id"))
            if cle not in s["eps"]:
                s["eps"].add(cle)
                n = int(ids.get("saison") or 0)
                s["saisons"][n] = s["saisons"].get(n, 0) + 1
    for x in (d.get("en_cours") or []) + (d.get("file") or []) + (d.get("attente") or []):
        tm = (x.get("ids") or {}).get("tmdb_id")
        if tm and str(x.get("cle") or "").startswith("episode:") and int(tm) in out:
            out[int(tm)]["encours"] += 1
        elif tm and str(x.get("cle") or "").startswith("episode:"):
            out.setdefault(int(tm), {"saisons": {}, "encours": 0, "eps": set()})["encours"] += 1
    return out


def _resume_serie(s, ta):
    """« 30 épisodes sur 89 · copie en cours (59 restants) » + détail par saison (épisodes gardés / avec fichier dans Sonarr)."""
    tot = {}
    for se in (ta or {}).get("seasons") or []:
        n = int(se.get("seasonNumber") or 0)
        if n:
            tot[n] = int((se.get("statistics") or {}).get("episodeFileCount") or 0)
    nb = sum((s.get("saisons") or {}).values())
    total = sum(tot.values()) or int(((ta or {}).get("statistics") or {}).get("episodeFileCount") or 0)
    r = "%d épisode%s sur %d sur le disque" % (nb, "s" if nb > 1 else "", total) if total else "%d épisode%s sur le disque" % (nb, "s" if nb > 1 else "")
    if s.get("encours"):
        r += " · copie en cours (%d en file)" % s["encours"]
    det = [{"n": n, "gardes": (s.get("saisons") or {}).get(n, 0), "total": tot.get(n, 0)}
           for n in sorted(set(tot) | set(s.get("saisons") or {})) if n and ((s.get("saisons") or {}).get(n) or tot.get(n))]
    return {"raison": r, "episodes": nb, "episodes_total": total, "en_cours": bool(s.get("encours")), "saisons": det}


def gardes_supprimes(profil="parent", jours=90):
    """Page « Gardés / supprimés récemment » : {gardes, supprimes, notes_recentes}."""
    out = {"gardes": [], "supprimes": [], "notes": [], "regle": "Aucun titre n'est retiré automatiquement : toute suppression est manuelle et refusée pour le Trident et les disques USB."}
    deja = set()
    try:
        d, _ = mod("garder_disque").lire_etat()
        series = _series_gardees(d)   # pwa-vlc-20261222 : une carte par série (avant : une carte par épisode copié, 30 cartes identiques)
        for x in sorted(d.get("registre") or [], key=lambda x: str(x.get("date") or ""), reverse=True):
            tm = (x.get("ids") or {}).get("tmdb_id")
            if x.get("etat") != "sur_le_disque" or not tm:
                continue
            g = "movie" if x.get("type") == "film" else "tv"
            if g == "tv":
                if (g, int(tm)) in deja:
                    continue
                ta = _arr_titre(g, tm)
                c = _carte(g, tm, (ta or {}).get("title") or x.get("titre") or "?", (ta or {}).get("year"), ta)
                c.update(_resume_serie(series.get(int(tm)) or {}, ta), date=str(x.get("date") or "")[:10],
                         jour=(str(x.get("date") or "")[8:10] + "/" + str(x.get("date") or "")[5:7]))
                out["gardes"].append(c)
                deja.add((g, int(tm)))
                continue
            ta = _arr_titre(g, tm)
            c = _carte(g, tm, (ta or {}).get("title") or x.get("titre") or "?", (ta or {}).get("year"), ta)
            c.update(date=str(x.get("date") or "")[:10], raison="Copié sur le disque de la station", jour=(str(x.get("date") or "")[8:10] + "/" + str(x.get("date") or "")[5:7]))
            out["gardes"].append(c)
            deja.add((g, int(tm)))
    except Exception as e:
        log("gardés : %s" % type(e).__name__)
    try:
        gardes_ntfy = []
        c = sqlite3.connect(os.path.join(os.path.dirname(DB), "etat.db"), timeout=5)
        try:
            gardes_ntfy = c.execute("SELECT genre, id, quand FROM gardes ORDER BY quand DESC LIMIT 30").fetchall()
        finally:
            c.close()
        for g, i, q in gardes_ntfy:
            t = next((x for x in mod("dispo").titres_arr(g) if x.get("id") == i), None)
            if not t or not t.get("tmdbId") or (g, int(t["tmdbId"])) in deja:
                continue
            c2 = _carte(g, t["tmdbId"], t.get("title") or "?", t.get("year"), t)
            c2.update(date=datetime.date.fromtimestamp(q).isoformat(), raison="Protégé du ménage (jamais proposé à la suppression)", jour=_jour(q))
            out["gardes"].append(c2)
    except Exception as e:
        log("gardés (marques) : %s" % type(e).__name__)
    out["gardes"] = out["gardes"][:30]
    c = con()
    try:
        lignes = c.execute("SELECT genre, tmdb, titre, annee, poster, quand, source FROM suppressions WHERE quand>? ORDER BY quand DESC", (int(time.time()) - jours * 86400,)).fetchall()
    finally:
        c.close()
    vus = set()
    for g, t, ti, an, po, q, src in lignes:
        if (g, t) in vus or _arr_titre(g, t):
            continue
        vus.add((g, t))
        fin = q + JOURS_CORBEILLE * 86400
        out["supprimes"].append({"type": g, "tmdb": t, "titre": ti, "annee": an, "poster": po or _poster(g, t), "jour": _jour(q), "date": datetime.date.fromtimestamp(q).isoformat(),
                                 "raison": ("Fichiers en corbeille jusqu'au %s" % _jour(fin)) if time.time() < fin else "Fichiers purgés de la corbeille",
                                 "remettre": profil == "parent"})
    for (g, t), n in sorted(toutes(profil).items(), key=lambda kv: -kv[1]["quand"])[:12]:
        c3 = _carte(g, t, n["titre"] or "?", n["annee"], _arr_titre(g, t))
        c3.update(etoiles=n["etoiles"], libelle=libelle(n["etoiles"]), niveau=niveau_de(n["etoiles"]), jour=_jour(n["quand"]))
        out["notes"].append(c3)
    return out


# ---------------------------------------------------------------- texte libre (assistant PWA et « Demander à la TV »)
def _norm(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().replace("'", " ").replace("’", " ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


_ART = r"(?:le film |la serie |un film |une serie )?"
_NIV = r"(j adore|je l adore|j ai adore|adore|j aime pas|je n aime pas|je naime pas|j ai pas aime|j ai deteste|j aime bien|j aime|je l aime|nul|bof|excellent|genial|\d(?: etoiles?)?(?: sur 5)?)"
_ETAT = r"(?:garde|gardee|supprime|supprimee|retire|retiree|en streaming|sur le disque|sur le trident)(?: ou (?:pas|garde|supprime|supprimee|gardee))?"


def reconnaitre(texte):
    r = _reconnaitre(texte)
    if r:
        t = _norm(texte)
        r["type"] = "film" if re.search(r"\b(?:le|un) film\b", t) else "serie" if re.search(r"\b(?:la|une) serie\b", t) else "indifferent"
    return r


def _reconnaitre(texte):
    """Phrase -> {"intention": "noter"|"statut", "titre": ..., "niveau"?: ..., "etoiles"?: ...} ou None.
    « note Arrival j'adore », « j'ai adoré Dune », « mets 4 étoiles à Alien », « est-ce que Dune est gardé ? », « Dune est-il supprimé ? »."""
    brut = " ".join((texte or "").split())
    t = _norm(brut)
    if not t or len(t) > 200:
        return None
    m = (re.match(r"^(?:est ce que |est ce qu |dis moi si |peux tu me dire si )?" + _ART + r"(.+?) (?:est |a ete )(?:il |elle )?(?:toujours |encore )?" + _ETAT + r"$", t)
         or re.match(r"^(?:est ce que |est ce qu )?(?:j ai |on a )(?:encore |toujours )?(?:garde|supprime) " + _ART + r"(.+)$", t)
         or re.match(r"^(?:quel est )?(?:le )?statut (?:de |du |d |des )" + _ART + r"(.+)$", t))
    if m and not re.search(r"\b(?:que|qui|quoi|comment|pourquoi)\b", m.group(1)):
        ti = _titre_brut(brut, m.group(1))
        return {"intention": "statut", "titre": ti} if ti else None
    ti = niv = et = None
    m = re.match(r"^(?:note|noter|mets|mets moi|donne|attribue)\s+(\d)(?: etoiles?)?(?: sur 5)?\s+(?:a |au |pour |sur )" + _ART + r"(.+)$", t)
    if m and 1 <= int(m.group(1)) <= 5:
        et, ti = int(m.group(1)), m.group(2)
    if ti is None:
        m = re.match(r"^(?:note|noter|mets|donne|attribue)\s+" + _ART + r"(.+?)\s*,?\s*(?:a |avec )?" + _NIV + r"$", t)
        if m:
            ti, niv, et = m.group(1), _niveau_mot(m.group(2)), _etoiles_mot(m.group(2))
    if ti is None:
        m = re.match(r"^(?:j ai |on a )(adore|aime|deteste)\s+" + _ART + r"(.+)$", t) or re.match(r"^(?:je n ai pas aime|j ai pas aime)\s+" + _ART + r"(.+)$", t)
        if m:
            mot = m.group(1) if m.lastindex == 2 else "pas aime"
            ti = m.group(m.lastindex)
            niv = {"adore": "adore", "aime": "aime", "deteste": "aime_pas", "pas aime": "aime_pas"}[mot]
    if ti is None:
        m = re.match(r"^" + _ART + r"(.{2,60}?)\s*,?\s*(?:c etait |c est )?" + _NIV + r"$", t)
        if m and not re.search(r"\b(?:que|qui|quoi|comment|pourquoi|quel|quelle)\b", m.group(1)) and len(m.group(1).split()) <= 8:
            ti, niv, et = m.group(1), _niveau_mot(m.group(2)), _etoiles_mot(m.group(2))
    if ti is None or (niv is None and et is None):
        return None
    ti = _titre_brut(brut, ti)
    if not ti or len(ti) < 2:
        return None
    r = {"intention": "noter", "titre": ti}
    if et is not None:
        r["etoiles"] = et
    if niv:
        r["niveau"] = niv
    return r


def _etoiles_mot(s):
    m = re.match(r"(\d)", s.strip())
    return int(m.group(1)) if m and 1 <= int(m.group(1)) <= 5 else None


def _niveau_mot(s):
    s = s.strip()
    if re.match(r"\d", s):
        return None
    if re.search(r"aime pas|naime pas|nul|bof|deteste", s):
        return "aime_pas"
    if re.search(r"adore|excellent|genial", s):
        return "adore"
    if re.search(r"aime", s):
        return "aime"
    return None


def _titre_brut(brut, norm_titre):
    """Retrouve dans la phrase d'origine la forme écrite du titre (majuscules, accents) à partir de sa forme normalisée."""
    mots = norm_titre.split()
    if not mots:
        return ""
    jetons = brut.replace("’", "'").replace("?", " ").replace("!", " ").split()
    n = len(mots)
    for i in range(len(jetons)):
        for j in range(i + 1, min(len(jetons), i + 14) + 1):
            seg = " ".join(jetons[i:j])
            if _norm(seg) == norm_titre:
                return seg.strip(" ,.;:\"«»")[:80]
    return norm_titre[:80]


def executer_note(profil, cand, niveau=None, etoiles=None, source="Assistant"):
    """Pose la note pour un candidat déjà résolu (type, tmdb, titre, annee). -> (message, dict note, suggestion Garder éventuelle)."""
    n = noter(profil, cand["type"], cand["tmdb"], niveau=niveau if etoiles is None else None, etoiles=etoiles, titre=cand.get("titre") or "", annee=cand.get("annee"), source=source)
    st = statut(cand["type"], cand["tmdb"], profil)
    nom = "%s%s" % (cand.get("titre") or n.get("titre"), (" (%s)" % cand["annee"]) if cand.get("annee") else "")
    msg = "C'est noté : « %s » : %s." % (nom, libelle(n["etoiles"]))
    sug = None
    if n["etoiles"] >= 5 and st["garder_possible"]:
        sug = {"type": cand["type"], "tmdb": cand["tmdb"], "titre": cand.get("titre"), "texte": "Tu veux le garder sur le disque ? C'est une proposition : rien n'est copié sans ton accord."}
        msg += " " + sug["texte"]
    elif n["etoiles"] <= 2:
        msg += " Il ne sera plus proposé dans les suggestions" + (" (rien n'est supprimé)." if st["code"] in ("streaming", "garde", "partiel") else ".")
    return msg, n, sug


def phrase_statut(cand, profil):
    st = statut(cand["type"], cand["tmdb"], profil)
    nom = cand.get("titre") or "Ce titre"
    note = lire(profil, cand["type"], cand["tmdb"])
    nt = (" Ta note : %s." % note["libelle"]) if note else ""
    if st["code"] == "garde":
        return "« %s » est gardé. %s%s" % (nom, st["detail"], nt), st
    if st["code"] == "partiel":
        return "« %s » est gardé en partie : %s%s" % (nom, st["detail"], nt), st
    if st["code"] == "streaming":
        return "« %s » n'est pas gardé : il est en streaming (AllDebrid). Aucune suppression automatique n'est prévue.%s" % (nom, nt), st
    if st["code"] == "supprime":
        return "« %s » a été supprimé (%s). %s%s" % (nom, st["texte"].lower().replace("supprimé", "le").replace("le le", "le"), st["detail"], nt), st
    if st["code"] == "demande":
        return "« %s » est demandé mais pas encore disponible.%s" % (nom, nt), st
    return "« %s » n'est pas dans ta médiathèque.%s" % (nom, nt), st


# ---------------------------------------------------------------- routes
def _csrf_ok(h):
    return h.headers.get("X-Requested-With") == "demandes" and "json" in h.headers.get("Content-Type", "") and h.origine_ok()


def _qs(h):
    import urllib.parse
    return urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query)


def _profil(h, c=None):
    if h.profil_impose() == "enfants":
        return foyer.donnees("enfants") if foyer else "enfants"
    p = (c or {}).get("profil") if c else (_qs(h).get("profil") or [""])[0]
    p = "enfants" if p == "enfants" else "parent"
    return foyer.donnees(p) if foyer else p      # pwa-suite-20261224 : notes du profil de données


def _num(v):
    return int(v) if str(v or "").isdigit() and 0 < int(v) < 10 ** 9 else 0


def route(h, meth, chemin):
    """-> True si traité."""
    if meth == "GET" and chemin == "/notes.js":
        with open(os.path.join(APP, "notes.js"), "rb") as f:
            h.envoyer(200, f.read(), "text/javascript")
        return True
    if chemin in ("/api/notes", "/api/noter", "/api/statut"):
        if not h.autorise_api():
            h.envoyer(401, {"erreur": "non autorisé"})
            return True
        if meth == "GET" and chemin == "/api/notes":
            p = (_qs(h).get("profil") or ["parent"])[0]
            if p not in PROFILS:
                h.envoyer(400, {"erreur": "profil inconnu"})
                return True
            h.envoyer(200, {"notes": [{"type": g, "tmdb": t, "etoiles": n["etoiles"], "titre": n["titre"]} for (g, t), n in toutes(p).items()]})
            return True
        if meth == "GET" and chemin == "/api/statut":
            q = _qs(h)
            g, t = (q.get("type") or [""])[0], _num((q.get("tmdb") or [""])[0])
            if g not in ("movie", "tv") or not t:
                h.envoyer(400, {"erreur": "requête invalide"})
                return True
            h.envoyer(200, statut(g, t, "parent"))
            return True
        if meth == "POST" and chemin == "/api/noter":
            c = h.corps_json() or {}
            return _poser(h, c, "parent", "Kodi" if c.get("source") == "Kodi" else "TV", kodi_deja=bool(c.get("kodi")))
        return False
    if chemin not in ("/w/note", "/w/noter", "/w/a-noter", "/w/gardes-supprimes"):
        return False
    if not h.exiger_web():
        return True
    try:
        if meth == "GET":
            q = _qs(h)
            profil = _profil(h)
            if chemin == "/w/note":
                g, t = (q.get("type") or [""])[0], _num((q.get("tmdb") or [""])[0])
                if g not in ("movie", "tv") or not t:
                    h.envoyer(400, {"erreur": "requête invalide"})
                    return True
                n = lire(profil, g, t)
                h.envoyer(200, {"note": n, "statut": statut(g, t, profil)})
            elif chemin == "/w/a-noter":
                h.envoyer(200, {"items": a_noter(profil)})
            elif chemin == "/w/gardes-supprimes":
                if profil == "enfants":      # 22/12/2026 : onglet masqué au profil Enfants -> réponse vide (comme garder_disque /etat)
                    h.envoyer(200, {"gardes": [], "supprimes": [], "notes": [], "regle": "", "message": "Profil Enfants : page réservée au profil Parent."})
                else:
                    h.envoyer(200, gardes_supprimes(profil))
            else:
                h.envoyer(405, {"erreur": "méthode"})
            return True
        if meth == "POST" and chemin == "/w/noter":
            if not _csrf_ok(h):
                h.envoyer(403, {"ok": False, "message": "requête refusée"})
                return True
            c = h.corps_json() or {}
            return _poser(h, c, _profil(h, c), "PWA")
        h.envoyer(405, {"erreur": "méthode"})
    except Exception as e:
        log("%s : %s" % (chemin, type(e).__name__))
        h.envoyer(502, {"ok": False, "message": "service indisponible pour l'instant"})
    return True


def _poser(h, c, profil, source, kodi_deja=False):
    g, t = c.get("type"), _num(c.get("tmdb"))
    if g not in ("movie", "tv") or not t:
        h.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    if profil == "enfants":
        try:
            if not mod("options").ok_enfants_complet(g, t):
                h.envoyer(200, {"ok": False, "refuse": True, "message": "Profil Enfants : ce titre n'est pas un titre familial."})
                return True
        except Exception:
            h.envoyer(200, {"ok": False, "refuse": True, "message": "Profil Enfants : titre non vérifiable."})
            return True
    try:
        if c.get("etoiles") is not None and c.get("niveau") is None:
            n = noter(profil, g, t, etoiles=c.get("etoiles"), titre=c.get("titre") or "", annee=c.get("annee"), source=source,
                      kodi_val=kodi_depuis_etoiles(c["etoiles"]) if kodi_deja else None, kodi_etat="synchro" if kodi_deja else None)
        else:
            niv = c.get("niveau")
            n = noter(profil, g, t, niveau=niv, titre=c.get("titre") or "", annee=c.get("annee"), source=source,
                      kodi_val=kodi_depuis_etoiles(NIVEAUX.get(niv)) if kodi_deja else None, kodi_etat="synchro" if kodi_deja else None)
    except ValueError as e:
        h.envoyer(400, {"ok": False, "message": str(e)})
        return True
    st = statut(g, t, profil)
    rep = {"ok": True, "note": n, "statut": st}
    if n["etoiles"] == 0:
        rep["message"] = "Note retirée."
    else:
        rep["message"] = "Noté : %s." % n["libelle"]
        if n["etoiles"] >= 5 and st["garder_possible"]:
            rep["proposer_garder"] = True
            rep["message"] += " Tu veux le garder sur le disque ?"
        if n["etoiles"] <= 2:
            rep["message"] += " Il ne sera plus proposé dans les suggestions."
    try:
        mod("portail")._MEMO.clear()
    except Exception:
        pass
    h.envoyer(200, rep)
    return True
