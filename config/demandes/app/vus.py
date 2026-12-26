# -*- coding: utf-8 -*-
"""vus : état « vu / en cours / non vu » des films et épisodes dans la page, actions « Marquer vu / non vu / Reprendre du début », vue « Mes notes »,
masque « Retirer de Reprendre », liste et « Remettre » des titres « Ne plus proposer » (chantier pwa-vus-20261222, demande de jmorin du 22/12/2026). Module de media-demandes (stdlib seule).

SOURCE DE VÉRITÉ de l'état vu : la bibliothèque Kodi de la box. Ce module la LIT (JSON-RPC, lecture seule, CTX["kodi"]) pour afficher l'état
et N'ÉCRIT JAMAIS sur la box : une action de jmorin est mise en FILE dans /data/vus.db ; la station l'applique par scripts/vus-appliquer.py
(lib_commun.kodi_rpc, unité media-vus.path déclenchée par /data/vus-signal + minuterie media-vus.timer chaque minute), seulement quand la box
est libre (aucune lecture, pause comprise ; KODI-VERROU libre). Tant qu'elle n'est pas appliquée, la page l'affiche « en attente ».
Écritures faites par la station : VideoLibrary.SetEpisodeDetails / SetMovieDetails avec playcount, lastplayed, resume SEULEMENT.
« Annuler » : action encore en file = retirée ; déjà appliquée = remise de l'état d'avant (relevé par la station au moment d'écrire).

Profil Enfants : aucune route de l'état vu (403, y compris par URL directe ou cookie Enfants) ; « Mes notes » ne montre que les notes du profil.
Routes (identifiants web ; écritures : mêmes contrôles anti-CSRF que /w/noter) :
  GET  /vus.js
  GET  /w/vus/etat?type=&tmdb=          état vu du film ou de la série (épisodes, prochain épisode, actions en attente, phrase « ménage »)
  POST /w/vus/marquer {type,tmdb,portee:episode|saison|serie|film,saison?,episode?,action:vu|nonvu|debut,titre?}
  POST /w/vus/annuler {id}
  GET  /w/vus/notes                     toutes les notes du profil (vue « Mes notes »)
  GET  /w/vus/masques                   titres retirés de Reprendre (vus.db) et « Ne plus proposer » (table ignore de gouts.py) du profil
  POST /w/vus/masquer {type,tmdb,ou:reprendre|suggestions,retirer?,titre?}   suggestions = même table que « Ne plus proposer »"""
import datetime, json, os, sqlite3, sys, threading, time, urllib.parse

E = os.environ
CTX = {}
DATA = os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db"))
DB = E.get("VUS_DB", os.path.join(DATA, "vus.db"))
SIGNAL = E.get("VUS_SIGNAL", os.path.join(DATA, "vus-signal"))
APP = os.path.dirname(os.path.abspath(__file__))
PORTEES = ("episode", "saison", "serie", "film")
ACTIONS = ("vu", "nonvu", "debut")
LIB_ACTION = {"vu": "marqué vu", "nonvu": "marqué non vu", "debut": "repris du début", "restaurer": "remis comme avant"}
VERROU = threading.RLock()
_MEMO = {}


def init(ctx):
    CTX.update(ctx)
    con().close()


def log(m):
    try:
        CTX["log"]("vus : " + m)
    except Exception:
        pass


def mod(nom):
    return sys.modules.get(nom)


def memo(cle, duree, f):
    c = _MEMO.get(cle)
    if c and time.time() - c[0] < duree:
        return c[1]
    v = f()
    _MEMO[cle] = (time.time(), v)
    return v


# ---------------------------------------------------------------- base (file d'actions, masques)
def con():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.execute("PRAGMA busy_timeout=10000")
    c.execute("CREATE TABLE IF NOT EXISTS actions (id INTEGER PRIMARY KEY AUTOINCREMENT, quand INTEGER, genre TEXT, tmdb INTEGER, portee TEXT, saison INTEGER, "
              "episode INTEGER, action TEXT, titre TEXT, etat TEXT, message TEXT, avant TEXT, fait_quand INTEGER, ref INTEGER, origine TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS masques (profil TEXT, ou TEXT, genre TEXT, tmdb INTEGER, titre TEXT, quand INTEGER, PRIMARY KEY (profil, ou, genre, tmdb))")
    return c


def signaler():
    """Réveille la station (unité media-vus.path). Ne lève jamais."""
    try:
        with open(SIGNAL, "w") as f:
            f.write(str(time.time()))
    except OSError as e:
        log("signal non écrit : %s" % type(e).__name__)


def ajouter(genre, tmdb, portee, action, saison=None, episode=None, titre="", ref=None, origine="PWA"):
    """Met une action en file. Une action en attente sur la MÊME cible est remplacée (le dernier choix l'emporte). -> id."""
    if genre not in ("movie", "tv") or portee not in PORTEES or (action not in ACTIONS and action != "restaurer"):
        raise ValueError("requête invalide")
    if (genre == "movie") != (portee == "film"):
        raise ValueError("portée incohérente")
    if portee in ("saison", "episode") and saison is None or portee == "episode" and episode is None:
        raise ValueError("saison ou épisode manquant")
    with VERROU:
        c = con()
        try:
            if action != "restaurer":
                c.execute("UPDATE actions SET etat='remplacee', message='Remplacée par un choix plus récent' WHERE etat='attente' AND genre=? AND tmdb=? AND portee=? "
                          "AND IFNULL(saison,-1)=IFNULL(?,-1) AND IFNULL(episode,-1)=IFNULL(?,-1) AND action!='restaurer'", (genre, int(tmdb), portee, saison, episode))
            cur = c.execute("INSERT INTO actions (quand, genre, tmdb, portee, saison, episode, action, titre, etat, message, ref, origine) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (int(time.time()), genre, int(tmdb), portee, saison, episode, action, str(titre or "")[:120], "attente", "En attente de la télé", ref, origine))
            c.commit()
            i = cur.lastrowid
        finally:
            c.close()
    _MEMO.clear()
    if mod("series_tele"):
        mod("series_tele").oublier()
    signaler()
    return i


def lire_action(i):
    c = con()
    try:
        c.row_factory = sqlite3.Row
        r = c.execute("SELECT * FROM actions WHERE id=?", (int(i),)).fetchone()
        return dict(r) if r else None
    finally:
        c.close()


def annuler(i):
    """-> (ok, message, id de l'action de remise éventuelle)."""
    a = lire_action(i)
    if not a:
        return False, "Action introuvable.", None
    if a["action"] == "restaurer":
        return False, "Déjà annulée.", None
    with VERROU:
        c = con()
        try:
            n = c.execute("UPDATE actions SET etat='annulee', message='Annulée avant d''être appliquée' WHERE id=? AND etat='attente' "
                          "AND IFNULL(avant,'{}')='{}'", (a["id"],)).rowcount
            if not n and a["etat"] == "attente":         # appliquée EN PARTIE (lecture démarrée entre deux écritures) : on arrête la suite et on remet l'avant
                c.execute("UPDATE actions SET etat='annulee', message='Annulée en cours d''application', fait_quand=? WHERE id=? AND etat='attente'",
                          (int(time.time()), a["id"]))
                a["etat"], a["fait_quand"] = "faite", int(time.time())
            c.commit()
        finally:
            c.close()
    _MEMO.clear()
    if n:
        return True, "Annulé : rien n'a été changé sur la télé.", None
    if a["etat"] == "faite":
        if time.time() - (a["fait_quand"] or 0) > 3600:
            return False, "Trop ancien pour être annulé ici : refais l'action inverse.", None
        r = ajouter(a["genre"], a["tmdb"], a["portee"], "restaurer", a["saison"], a["episode"], a["titre"], ref=a["id"])
        return True, "Annulé : l'état d'avant sera remis sur la télé.", r
    return False, "Rien à annuler.", None


def en_attente(genre=None, tmdb=None):
    c = con()
    try:
        c.row_factory = sqlite3.Row
        q, p = "SELECT * FROM actions WHERE etat='attente'", ()
        if genre:
            q, p = q + " AND genre=? AND tmdb=?", (genre, int(tmdb))
        return [dict(r) for r in c.execute(q + " ORDER BY id", p)]
    finally:
        c.close()


def recentes(genre, tmdb, secondes=120):
    """Actions terminées (faite / echec) depuis peu : la page les annonce une fois."""
    c = con()
    try:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute("SELECT * FROM actions WHERE genre=? AND tmdb=? AND etat IN ('faite','echec') AND fait_quand>? ORDER BY id",
                                           (genre, int(tmdb), int(time.time()) - secondes))]
    finally:
        c.close()


# ---------------------------------------------------------------- masques (Retirer de Reprendre, Pas pour moi)
def masques(profil):
    c = con()
    try:
        return [{"ou": o, "type": g, "tmdb": t, "titre": ti, "quand": q} for o, g, t, ti, q in
                c.execute("SELECT ou, genre, tmdb, titre, quand FROM masques WHERE profil=? ORDER BY quand DESC", (profil,))]
    finally:
        c.close()


def ignores_suggestions(profil):
    """Titres « Ne plus proposer » (table ignore de gouts.py, bouton existant des suggestions) -> [{type, tmdb, titre, quand}]."""
    g = mod("gouts")
    if not g:
        return []
    with g.VERROU, g.db() as c:
        lignes = c.execute("SELECT cle, quand FROM ignore WHERE profil=? ORDER BY quand DESC", (profil,)).fetchall()
    out = []
    for cle, q in lignes:
        genre, _, t = cle.partition(":")
        if genre in ("movie", "tv") and t.isdigit():
            ti = ""
            try:
                ti = mod("notes")._titre_connu(genre, int(t)) or ""
            except Exception:
                pass
            out.append({"ou": "suggestions", "type": genre, "tmdb": int(t), "titre": ti or "Titre %s" % t, "quand": q})
    return out


def masquer(profil, ou, genre, tmdb, titre="", retirer=False):
    if ou not in ("reprendre", "suggestions") or genre not in ("movie", "tv"):
        raise ValueError("requête invalide")
    if ou == "suggestions":                     # même table que le bouton « Ne plus proposer » des suggestions (gouts.py) : un seul masque
        g = mod("gouts")
        if retirer:
            with g.VERROU, g.db() as c:
                c.execute("DELETE FROM ignore WHERE profil=? AND cle=?", (profil, "%s:%d" % (genre, int(tmdb))))
        else:
            g.ignorer(profil, genre, int(tmdb))
        g._SERVI.clear()
        return
    with VERROU:
        c = con()
        try:
            if retirer:
                c.execute("DELETE FROM masques WHERE profil=? AND ou=? AND genre=? AND tmdb=?", (profil, ou, genre, int(tmdb)))
            else:
                c.execute("INSERT OR REPLACE INTO masques VALUES (?,?,?,?,?,?)", (profil, ou, genre, int(tmdb), str(titre or "")[:120], int(time.time())))
            c.commit()
        finally:
            c.close()


# ---------------------------------------------------------------- lecture de Kodi (lecture seule)
def _kodi(m, p=None):
    return CTX["kodi"](m, p) or {}


def _ids(genre):
    """{tmdb: id Kodi} (5 min)."""
    def f():
        if genre == "movie":
            r = _kodi("VideoLibrary.GetMovies", {"properties": ["uniqueid"]}).get("movies") or []
            return {int(x["uniqueid"]["tmdb"]): x["movieid"] for x in r if str((x.get("uniqueid") or {}).get("tmdb") or "").isdigit()}
        r = _kodi("VideoLibrary.GetTVShows", {"properties": ["uniqueid"]}).get("tvshows") or []
        return {int(x["uniqueid"]["tmdb"]): x["tvshowid"] for x in r if str((x.get("uniqueid") or {}).get("tmdb") or "").isdigit()}
    return memo("ids:" + genre, 300, f)


def _jour(lp):
    lp = str(lp or "")
    return "%s/%s" % (lp[8:10], lp[5:7]) if len(lp) >= 10 and lp[:4].isdigit() else ""


def etat_item(x):
    """playcount / resume Kodi -> {etat: vu|encours|nonvu, pct, vu_le, deja_vu}."""
    r = x.get("resume") or {}
    pos, tot = float(r.get("position") or 0), float(r.get("total") or 0)
    pc = int(x.get("playcount") or 0)
    if pos > 0 and tot > 0:
        return {"etat": "encours", "pct": max(1, min(99, int(100 * pos / tot))), "reste_min": max(1, int((tot - pos) / 60)), "deja_vu": pc > 0,
                "vu_le": _jour(x.get("lastplayed"))}
    if pc > 0:
        return {"etat": "vu", "lu": str(x.get("lastplayed") or "")[:10], "pct": 100, "vu_le": _jour(x.get("lastplayed")), "fois": pc}
    return {"etat": "nonvu", "pct": 0}


def prochain(eps):
    """Même règle que « Reprendre » (portail._reprendre) : épisode entamé le plus récent, sinon le premier non vu après le dernier vu ; saison 0 ignorée."""
    tous = sorted((e for e in eps if e.get("season")), key=lambda e: (e["season"], e["episode"]))
    enc = [e for e in tous if float((e.get("resume") or {}).get("position") or 0) > 0]
    if enc:
        e = max(enc, key=lambda e: e.get("lastplayed") or "")
        return {"s": e["season"], "e": e["episode"], "titre": e.get("title") or "", "pct": etat_item(e).get("pct", 0), "entame": True}
    dernier = max((i for i, e in enumerate(tous) if e.get("playcount")), default=-1)
    n = [e for e in tous[dernier + 1:] if not e.get("playcount")][:1]
    if n:
        return {"s": n[0]["season"], "e": n[0]["episode"], "titre": n[0].get("title") or "", "pct": 0, "entame": False}
    return None


def _cible(a, s, e):
    """L'action en attente `a` vise-t-elle l'épisode (s, e) ?"""
    return a["portee"] == "serie" or (a["portee"] == "saison" and a["saison"] == s) or (a["portee"] == "episode" and a["saison"] == s and a["episode"] == e)


def phrase_menage(genre, tmdb):
    """Ce que « marquer vu » change pour le ménage (proposition « Vu, à supprimer ? » du Bilan, toujours manuelle)."""
    b = mod("biblio")
    try:
        R, c = b.reglages(), b.choix()
    except Exception:
        R, c = {"jours_film": 30, "jours_serie": 30}, {"garder": {}}
    protege = ("%s:%d" % (genre, int(tmdb))) in (c.get("garder") or {})
    try:
        st = mod("notes").statut(genre, int(tmdb), "parent") if mod("notes") else {}
        protege = protege or bool(st.get("marque_garde"))
    except Exception:
        pass
    if protege:
        return "Rien n'est supprimé : ce titre est protégé du ménage, il ne sera jamais proposé à la suppression."
    if genre == "movie":
        return ("Rien n'est supprimé. Marqué vu, ce film pourra être PROPOSÉ dans « Vu, à supprimer ? » (Bilan) dans %d jours ; "
                "il ne part jamais sans ton appui et ta confirmation." % int(R.get("jours_film") or 30))
    return ("Rien n'est supprimé. Une série terminée et entièrement vue pourra être PROPOSÉE dans « Vu, à supprimer ? » (Bilan) %d jours après ; "
            "rien ne part sans ton appui et ta confirmation." % int(R.get("jours_serie") or 30))


def etat(genre, tmdb):
    tmdb = int(tmdb)
    att = en_attente(genre, tmdb)
    fin = recentes(genre, tmdb)
    out = {"ok": True, "type": genre, "tmdb": tmdb, "kodi": True, "connu": False, "attente": [_resume_action(a) for a in att],
           "terminees": [_resume_action(a) for a in fin], "menage": phrase_menage(genre, tmdb)}
    L = mod("series_tele")
    if genre == "tv" and L and L.est(tmdb):   # lot Télé (26/12) : série sans TMDb ; télé éteinte : dernier état relevé
        eps, vif = L.episodes(tmdb)
        out.update(kodi=vif, connu=bool(eps), menage="Rien n'est supprimé : cette série n'est jamais proposée à la suppression.")
        return _etat_serie(out, eps, att) if eps else dict(out, message="Cette série n'est plus dans la bibliothèque de la télé : rien à marquer.")
    try:
        ids = _ids(genre)
    except Exception as e:
        out.update(kodi=False, message="La télé est éteinte ou injoignable : l'état vu s'affichera à son retour. Une action reste en attente jusque-là.")
        log("lecture Kodi : %s" % type(e).__name__)
        return out
    kid = ids.get(tmdb)
    if not kid:
        out["message"] = "Ce titre n'est pas (encore) dans la bibliothèque de la télé : rien à marquer."
        return out
    out["connu"] = True
    try:
        if genre == "movie":
            d = (_kodi("VideoLibrary.GetMovieDetails", {"movieid": kid, "properties": ["playcount", "resume", "lastplayed"]}).get("moviedetails") or {})
            f = etat_item(d)
            a = [x for x in att if x["portee"] == "film"]
            if a:
                f["attente"] = a[-1]["action"]
            out["film"] = f
            return out
        sig = "%d:%d" % (len(att), max([x["fait_quand"] or 0 for x in fin] or [0]))      # une action appliquée = relecture immédiate
        eps = memo("eps:%d:%s" % (kid, sig), 8, lambda: _kodi("VideoLibrary.GetEpisodes", {"tvshowid": kid, "properties": ["season", "episode", "playcount", "resume", "lastplayed", "title"]})
                   .get("episodes") or [])
    except Exception as e:
        out.update(kodi=False, message="La télé ne répond pas : l'état vu s'affichera à son retour.")
        log("lecture Kodi (détail) : %s" % type(e).__name__)
        return out
    return _etat_serie(out, eps, att)


def _etat_serie(out, eps, att):
    par = {}
    for e in eps:
        s = int(e.get("season") or 0)
        x = etat_item(e)
        x["titre"] = e.get("title") or ""
        for a in att:
            if _cible(a, s, int(e.get("episode") or 0)):
                x["attente"] = a["action"]
        par.setdefault(str(s), {})[str(int(e.get("episode") or 0))] = x
    out["saisons"] = {s: {"vus": sum(1 for x in v.values() if x["etat"] == "vu" or x.get("deja_vu")), "total": len(v), "episodes": v} for s, v in par.items()}   # même compte que la série (playcount)
    reg = [e for e in eps if int(e.get("season") or 0) > 0]
    out["serie"] = {"vus": sum(1 for e in reg if e.get("playcount")), "total": len(reg), "prochain": prochain(eps)}
    return out


def _resume_action(a):
    q = {"episode": "S%02dE%02d" % (a["saison"] or 0, a["episode"] or 0), "saison": "saison %s" % a["saison"], "serie": "toute la série", "film": "le film"}[a["portee"]]
    return {"id": a["id"], "action": a["action"], "portee": a["portee"], "saison": a["saison"], "episode": a["episode"], "quoi": q,
            "libelle": "%s : %s" % (q[0].upper() + q[1:], LIB_ACTION.get(a["action"], a["action"])), "etat": a["etat"], "message": a["message"] or ""}


# ---------------------------------------------------------------- Mes notes
def mes_notes(profil):
    N = mod("notes")
    out = []
    for (g, t), n in sorted(N.toutes(profil).items(), key=lambda kv: -kv[1]["quand"]):
        try:
            arr = N._arr_titre(g, t)
            c = N._carte(g, t, n["titre"] or (arr or {}).get("title") or "?", n["annee"] or (arr or {}).get("year"), arr)
        except Exception:
            c = {"type": g, "tmdb": t, "titre": n["titre"] or "?", "annee": n["annee"], "poster": ""}
        c.update(etoiles=n["etoiles"], niveau=N.niveau_de(n["etoiles"]), libelle=N.libelle(n["etoiles"]), quand=n["quand"],
                 jour=datetime.date.fromtimestamp(n["quand"]).strftime("%d/%m"))
        out.append(c)
    return out


# ---------------------------------------------------------------- routes
def _csrf_ok(h):
    return h.headers.get("X-Requested-With") == "demandes" and "json" in h.headers.get("Content-Type", "") and h.origine_ok()


def _qs(h):
    return urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query)


def _profil(h, c=None):
    """Profil Enfants si le serveur l'impose (cookie signé, identifiant enfants) OU si la page le demande.
    pwa-suite-20261224 : puis profil de données (titulaire, second adulte…) d'après l'en-tête X-Profil (foyer.py)."""
    f = mod("foyer")
    if h.profil_impose() == "enfants":
        return f.donnees("enfants") if f else "enfants"
    p = (c or {}).get("profil") if c is not None else (_qs(h).get("profil") or [""])[0]
    p = "enfants" if p == "enfants" else "parent"
    return f.donnees(p) if f else p


def _enf(profil):
    f = mod("foyer")
    return profil == "enfants" or bool(f and f.enfant(profil))


def etat_profil(profil, genre, tmdb):
    """pwa-suite-20261224 : état vu d'un profil autre que Parent. La box n'a qu'un profil Kodi (celui de Parent, avec tout l'historique) :
    pour les autres, vu / en cours = séances de la TV qui leur sont attribuées (profil actif de la TV) + leurs marques faites dans la page.
    La structure (épisodes de la bibliothèque de la télé) vient de Kodi, les compteurs sont refaits."""
    out = etat(genre, tmdb)
    f = mod("foyer")
    if not f:
        return out
    r = f.regle_pour(genre, tmdb)   # pwa-suite-20261224 : titre attribué à un autre profil par une règle (ex. une série passée à un autre adulte)
    proprio = f.proprietaire_defaut(genre, tmdb) if r else "parent"
    if profil == "parent" and proprio == "parent":
        return out
    V = f.vus_profil(profil)
    if profil == proprio:   # l'état « vu » de Kodi (profil Kodi unique) revient au propriétaire du titre ; ses séances et marques par-dessus
        base = {}
        if genre == "movie" and "film" in out:
            base["movie:%d" % tmdb] = out["film"].get("etat")
        for s_, v_ in (out.get("saisons") or {}).items():
            for e_, x_ in v_["episodes"].items():
                base["tv:%d:%d:%d" % (tmdb, int(s_), int(e_))] = ("encours", x_.get("pct", 0)) if x_.get("etat") == "encours" else x_.get("etat")
        V = dict({k: v for k, v in base.items() if v in ("vu",) or isinstance(v, tuple)}, **V)
    def item(k, ancien):
        v = V.get(k)
        x = {k_: ancien[k_] for k_ in ("titre", "attente") if k_ in ancien}
        if v == "vu":
            x.update(etat="vu", pct=100)
        elif isinstance(v, (tuple, list)):
            x.update(etat="encours", pct=v[1])
        else:
            x.update(etat="nonvu", pct=0)
        return x
    out["profil"] = profil
    if genre == "movie" and "film" in out:
        out["film"] = item("movie:%d" % tmdb, out["film"])
    if out.get("saisons"):
        tous = []
        for s, v in out["saisons"].items():
            eps = {e: item("tv:%d:%d:%d" % (tmdb, int(s), int(e)), x) for e, x in v["episodes"].items()}
            out["saisons"][s] = {"vus": sum(1 for x in eps.values() if x["etat"] == "vu"), "total": len(eps), "episodes": eps}
            tous += [(int(s), int(e), x) for e, x in eps.items() if int(s) > 0]
        tous.sort(key=lambda t: (t[0], t[1]))
        enc = [t for t in tous if t[2]["etat"] == "encours"]
        der = max((i for i, t in enumerate(tous) if t[2]["etat"] == "vu"), default=-1)
        nxt = enc[-1:] or [t for t in tous[der + 1:] if t[2]["etat"] != "vu"][:1]
        pro = {"s": nxt[0][0], "e": nxt[0][1], "titre": nxt[0][2].get("titre", ""), "pct": nxt[0][2].get("pct", 0), "entame": nxt[0][2]["etat"] == "encours"} if nxt and (der >= 0 or enc) else None
        out["serie"] = {"vus": sum(1 for t in tous if t[2]["etat"] == "vu"), "total": len(tous), "prochain": pro}
    return out


def _num(v):
    return int(v) if str(v if v is not None else "").isdigit() and 0 <= int(v) < 10 ** 9 else None


ROUTES = ("/w/vus/etat", "/w/vus/marquer", "/w/vus/annuler", "/w/vus/notes", "/w/vus/masques", "/w/vus/masquer")
REFUS_ENFANTS = {"ok": False, "refuse": True, "message": "Profil Enfants : l'état vu n'est pas accessible."}


def route(h, meth, chemin):
    if meth == "GET" and chemin == "/vus.js":
        with open(os.path.join(APP, "vus.js"), "rb") as f:
            h.envoyer(200, f.read(), "text/javascript")
        return True
    if chemin not in ROUTES:
        return False
    if not h.exiger_web():
        return True
    try:
        if meth == "GET":
            q = _qs(h)
            profil = _profil(h)
            if chemin == "/w/vus/notes":
                h.envoyer(200, {"ok": True, "profil": profil, "items": mes_notes(profil)})
            elif chemin == "/w/vus/masques":
                try:
                    sug = ignores_suggestions(profil)
                except Exception as x:
                    log("ignorés : %s" % type(x).__name__)
                    sug = []
                h.envoyer(200, {"ok": True, "items": masques(profil), "suggestions": sug})
            elif chemin == "/w/vus/etat":
                if _enf(profil):
                    h.envoyer(403, REFUS_ENFANTS)
                    return True
                g, t = (q.get("type") or [""])[0], _num((q.get("tmdb") or [""])[0])
                if g not in ("movie", "tv") or not t:
                    h.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
                    return True
                x, V = etat_profil(profil, g, t), mod("vues")
                h.envoyer(200, V.fiche(x, g, t, profil) if V else x)      # lot Cohérence : même donnée « vu » que les autres écrans ; pwa-suite-20261224 : état du profil
            else:
                h.envoyer(405, {"erreur": "méthode"})
            return True
        if meth != "POST":
            h.envoyer(405, {"erreur": "méthode"})
            return True
        if not _csrf_ok(h):
            h.envoyer(403, {"ok": False, "message": "requête refusée"})
            return True
        c = h.corps_json() or {}
        profil = _profil(h, c)
        if chemin == "/w/vus/masquer":
            g, t = c.get("type"), _num(c.get("tmdb"))
            if g not in ("movie", "tv") or not t or c.get("ou") not in ("reprendre", "suggestions"):
                h.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
                return True
            masquer(profil, c["ou"], g, t, c.get("titre") or "", bool(c.get("retirer")))
            if c["ou"] == "suggestions" and mod("gestes") and h.headers.get("X-Essai-Navigateur") != "1":     # lot Goûts : « Pas intéressé » est aussi un geste de goût
                try:
                    mod("gestes").noter(profil, {"sorte": "titre", "cle": "%s-%d" % ("film" if g == "movie" else "serie", t), "nom": c.get("titre"),
                                                 "geste": "annuler" if c.get("retirer") else "pas_pour_moi"}, masque=False)
                except Exception:
                    pass
            try:
                mod("portail")._MEMO.clear()
            except Exception:
                pass
            lib = "Reprendre" if c["ou"] == "reprendre" else "tes suggestions"
            h.envoyer(200, {"ok": True, "message": ("Remis dans %s." if c.get("retirer") else "Retiré de %s (rien n'est supprimé).") % lib})
            return True
        if _enf(profil):
            h.envoyer(403, REFUS_ENFANTS)
            return True
        if profil != "parent" and chemin == "/w/vus/marquer":
            # pwa-suite-20261224 : un autre profil que Parent marque pour lui seul, dans data/profils (rien n'est envoyé à la box)
            g, t, por, act = c.get("type"), _num(c.get("tmdb")), c.get("portee"), c.get("action")
            if g not in ("movie", "tv") or not t or por not in PORTEES or act not in ("vu", "nonvu"):
                h.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
                return True
            eps = []
            if g == "tv" and por in ("saison", "serie"):
                e0 = etat(g, t)
                eps = [(int(s), int(e)) for s, v in (e0.get("saisons") or {}).items() for e in v["episodes"] if int(s) > 0]
            mod("foyer").marquer(profil, g, t, por, act, _num(c.get("saison")), _num(c.get("episode")), eps)
            h.envoyer(200, {"ok": True, "attente": False, "message": "Marqué %s pour ce profil." % ("vu" if act == "vu" else "non vu")})
            return True
        if chemin == "/w/vus/annuler":
            i = _num(c.get("id"))
            ok, m, r = annuler(i) if i else (False, "requête invalide", None)
            h.envoyer(200, {"ok": ok, "message": m, "id": r})
            return True
        g, t, por, act = c.get("type"), _num(c.get("tmdb")), c.get("portee"), c.get("action")
        s, e = _num(c.get("saison")), _num(c.get("episode"))
        if g not in ("movie", "tv") or not t or por not in PORTEES or act not in ACTIONS:
            h.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
            return True
        try:
            i = ajouter(g, t, por, act, s, e, c.get("titre") or "")
        except ValueError as x:
            h.envoyer(400, {"ok": False, "message": str(x)})
            return True
        a = _resume_action(lire_action(i))
        h.envoyer(200, {"ok": True, "id": i, "attente": True, "action": a,
                        "message": "%s. Envoi à la télé dès qu'elle est libre (jamais pendant une lecture)." % a["libelle"]})
    except Exception as x:
        log("%s : %s" % (chemin, type(x).__name__))
        h.envoyer(502, {"ok": False, "message": "service indisponible pour l'instant"})
    return True
