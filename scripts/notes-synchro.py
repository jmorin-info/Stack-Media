#!/usr/bin/env python3
"""notes-synchro.py : synchro des notes entre la base de la station (config/demandes/data/notes.db) et le champ natif « userrating » de Kodi
(chantier notes-20261222, demande de jmorin du 22/12/2026). Minuteur media-notes-synchro.timer (toutes les 15 min).

LECTURE (Kodi -> station) : VideoLibrary.GetMovies et GetTVShows, propriétés uniqueid et userrating SEULES. Une note posée sur la télé (menu contextuel
  « Note personnelle » de Kodi, ou « Noter » du menu maison) est importée (source « TV »). Une note remise à 0 sur la télé est retirée de la station.
ÉCRITURE (station -> Kodi) : seulement les notes posées dans la page / l'assistant (état « a_ecrire », profil Parent), par
  VideoLibrary.SetMovieDetails / SetTVShowDetails avec le SEUL champ userrating (valeur = 2 x étoiles). Jamais playcount, lastplayed, resume ni autre champ.
  Écriture UNIQUEMENT si la box est libre : aucune lecture (pause comprise) ET System.IdleTime(120) ; sinon la note reste en file (rien n'est perdu).
  Après chaque écriture : relecture du userrating (GetMovieDetails / GetTVShowDetails) pour vérifier.
Garde-fous : une requête par seconde au plus (KODI_RPC_PAUSE_S=1) ; rien du tout si une lecture est en cours ; box éteinte = sortie silencieuse ;
  au plus 10 écritures par passage ; aucun scan, aucun Clean (lib_commun les refuse aussi) ; aucune commande vers le profil Enfants (notes Enfants = station seule).
usage : notes-synchro.py --simuler   lit Kodi, dit ce qui serait importé / écrit, n'écrit rien (ni base ni Kodi)
        notes-synchro.py --appliquer un passage (minuteur)
        notes-synchro.py --etat      notes en file, dernières notes
        notes-synchro.py --retour    arrête et désactive le minuteur (les notes restent dans la base)
Variables d'essai : NOTES_DB (autre base), NOTES_SYNCHRO_HOTE (« ip:port » d'un FAUX Kodi : jamais la vraie box)."""
import importlib.util, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("KODI_RPC_PAUSE_S", "1")
import lib_commun as lc

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
APP = PILE + "/config/demandes/app"
os.environ.setdefault("NOTES_DB", PILE + "/config/demandes/data/notes.db")
HOTE = os.environ.get("NOTES_SYNCHRO_HOTE") or None
MAX_ECRITURES = 10
spec = importlib.util.spec_from_file_location("notes", APP + "/notes.py")
notes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(notes)


JOURNAL = os.path.dirname(os.environ["NOTES_DB"]) + "/notes-synchro.log"     # trace (le journal systemd est réduit aux avertissements par media-.service.d)


def log(m):
    ligne = "%s %s" % (time.strftime("%F %T"), m)
    print(ligne, flush=True)
    try:
        if os.path.exists(JOURNAL) and os.path.getsize(JOURNAL) > 200_000:
            os.replace(JOURNAL, JOURNAL + ".1")
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(ligne + "\n")
    except OSError:
        pass


def rpc(m, p=None):
    return lc.kodi_rpc(m, p, timeout=20, hote=HOTE)


def lire_kodi():
    """-> ({(movie|tv, tmdb): (id, userrating, titre, année)}) ; 2 requêtes de lecture."""
    out = {}
    for genre, meth, cle, idc in (("movie", "VideoLibrary.GetMovies", "movies", "movieid"), ("tv", "VideoLibrary.GetTVShows", "tvshows", "tvshowid")):
        for x in (rpc(meth, {"properties": ["uniqueid", "userrating", "title", "year"]}) or {}).get(cle) or []:
            t = str((x.get("uniqueid") or {}).get("tmdb") or "")
            if t.isdigit():
                out[(genre, int(t))] = (x.get(idc), int(x.get("userrating") or 0), x.get("title") or x.get("label") or "", x.get("year") or None)
    return out


def passe(appliquer):
    try:
        if rpc("Player.GetActivePlayers"):
            log("lecture en cours sur la box : rien lu, rien écrit")
            return 0
    except (OSError, lc.KodiErreur) as e:
        log("box injoignable (%s) : rien à faire" % type(e).__name__)
        return 0
    kodi = lire_kodi()
    con = notes.con()
    try:
        lignes = con.execute("SELECT genre, tmdb, etoiles, titre, kodi_val, kodi_etat, source FROM notes WHERE profil='parent'").fetchall()
        station = {(g, t): (e, ti, kv, ke, src) for g, t, e, ti, kv, ke, src in lignes}
        importees, maj, file_, retirees = [], [], [], []
        for (g, t), (kid, v, kti, kan) in kodi.items():
            s = station.get((g, t))
            if s and s[3] in ("a_ecrire", "absent"):
                continue                                                    # la note de la station est plus récente : elle sera écrite
            if v > 0:
                e = notes.etoiles_depuis_kodi(v)
                if not s or s[0] == 0:
                    importees.append((g, t, e, v))
                elif s[2] != v:
                    (importees if e != s[0] else maj).append((g, t, e, v))
                elif s[3] != "synchro":
                    maj.append((g, t, e, v))
            elif s and s[0] > 0 and (s[2] or 0) > 0 and s[3] == "synchro":
                retirees.append((g, t))                                     # remise à 0 sur la télé
        for (g, t), (e, ti, kv, ke, src) in station.items():
            if ke in ("a_ecrire", "absent") and e > 0:
                if (g, t) not in kodi:
                    maj.append((g, t, None, None))                          # titre absent de la médiathèque Kodi : reste « absent », réessayé plus tard
                elif kodi[(g, t)][1] == notes.kodi_depuis_etoiles(e):
                    maj.append((g, t, e, kodi[(g, t)][1]))                  # déjà la bonne valeur dans Kodi : rien à écrire
                else:
                    file_.append((g, t, e, kodi[(g, t)][0]))
            elif ke in ("a_ecrire", "absent") and e == 0 and (g, t) in kodi and kodi[(g, t)][1] > 0:
                file_.append((g, t, 0, kodi[(g, t)][0]))                    # note retirée dans la page : on remet userrating à 0
        log("Kodi : %d titre(s) lus ; à importer %d, à mettre à jour %d, à retirer %d, à écrire dans Kodi %d" % (len(kodi), len(importees), len(maj), len(retirees), len(file_)))
        if not appliquer:
            for g, t, e, v in importees:
                log("  importerait %s:%d -> %d étoile(s) (userrating %d)" % (g, t, e, v))
            for g, t, e, kid in file_:
                log("  écrirait userrating=%d sur %s:%d (id Kodi %s), si la box est libre" % (notes.kodi_depuis_etoiles(e), g, t, kid))
            return 0
        now = int(time.time())
        for g, t, e, v in importees:
            notes.noter("parent", g, t, etoiles=e, titre=kodi[(g, t)][2], annee=kodi[(g, t)][3], source="TV", kodi_val=v, kodi_etat="synchro")
            log("note importée de la télé : %s:%d = %d étoile(s)" % (g, t, e))
        for g, t in retirees:
            notes.noter("parent", g, t, etoiles=0, source="TV", kodi_val=0, kodi_etat="synchro")
            log("note retirée sur la télé : %s:%d" % (g, t))
        for g, t, e, v in maj:
            if e is None:
                con.execute("UPDATE notes SET kodi_etat='absent' WHERE profil='parent' AND genre=? AND tmdb=? AND kodi_etat='a_ecrire'", (g, t))
            else:
                con.execute("UPDATE notes SET kodi_val=?, kodi_etat='synchro' WHERE profil='parent' AND genre=? AND tmdb=?", (v, g, t))
        con.commit()
        if file_:
            if not lc.kodi_libre(120, hote=HOTE):
                log("box occupée (lecture ou activité < 120 s) : %d note(s) restent en file" % len(file_))
                return 0
            for g, t, e, kid in file_[:MAX_ECRITURES]:
                v = notes.kodi_depuis_etoiles(e)
                if g == "movie":
                    rpc("VideoLibrary.SetMovieDetails", {"movieid": int(kid), "userrating": v})         # le SEUL champ écrit
                    rel = (rpc("VideoLibrary.GetMovieDetails", {"movieid": int(kid), "properties": ["userrating"]}) or {}).get("moviedetails") or {}
                else:
                    rpc("VideoLibrary.SetTVShowDetails", {"tvshowid": int(kid), "userrating": v})
                    rel = (rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": int(kid), "properties": ["userrating"]}) or {}).get("tvshowdetails") or {}
                ok = int(rel.get("userrating") or 0) == v
                con.execute("UPDATE notes SET kodi_val=?, kodi_etat=? WHERE profil='parent' AND genre=? AND tmdb=?", (v if ok else None, "synchro" if ok else "a_ecrire", g, t))
                con.commit()
                log("userrating=%d écrit sur %s:%d : %s" % (v, g, t, "vérifié" if ok else "NON confirmé, reste en file"))
        return 0
    finally:
        con.close()
        for suf in ("", "-journal"):
            try:
                os.chown(notes.DB + suf, 985, 966)       # utilisateur « media » : le conteneur doit pouvoir réécrire la base
            except OSError:
                pass


def etat():
    con = notes.con()
    try:
        for r in con.execute("SELECT profil, genre, tmdb, etoiles, titre, source, kodi_etat, kodi_val FROM notes ORDER BY quand DESC LIMIT 15"):
            print(r)
        print("en file :", len(notes.en_attente_kodi()))
    finally:
        con.close()


def retour():
    os.system("systemctl disable --now media-notes-synchro.timer")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--simuler"]:
        sys.exit(passe(False))
    if a == ["--appliquer"]:
        sys.exit(passe(True))
    if a == ["--etat"]:
        etat()
    elif a == ["--retour"]:
        retour()
    else:
        print(__doc__)
        sys.exit(2)
