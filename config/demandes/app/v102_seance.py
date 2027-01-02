# -*- coding: utf-8 -*-
"""v102_seance : « Préparer la séance » et « Lancer la séance » (v1.0.2, lot sante-seance). Module de media-demandes (stdlib seule).
Logique des modules copiés dans v102/ (identiques à scripts/lot_seance/, essai de copie) ; ici seulement la colle avec la page.
  GET  /w/seance/preparer?type=movie&tmdb=N   LECTURE SEULE : liste de contrôle, heure de fin, bandes-annonces choisies, plan. Rien n'est envoyé à la TV ni à la box
                                              (l'état de la TV est lu dans etat.json ; la box est interrogée par la lecture seule Player.GetActivePlayers).
  POST /w/seance/lancer {type, tmdb, confirme: true}   geste explicite. Étapes par les fonctions existantes : tvlg.deposer (allumer, extinction), telecommande.lancer (lecture).
  GET  /w/seance/suivi                        état de l'attente « film atteint »
L'extinction n'est posée que lorsque le film est atteint (Player.GetItem = le film) : un fil d'arrière-plan UNIQUE, borné (ATTENTE_MAX_S, SONDE_S),
daemon, dont l'état est écrit dans <tv-lg>/seance-suivi.json : après un redémarrage il reprend s'il est encore dans sa fenêtre, sinon il est abandonné (dit,
et l'extinction n'est alors PAS posée). « lancer » n'est jamais rejoué (étapes faites écrites dans l'état, et film déjà en lecture = déjà lancé).
Profil Enfants, invité ou inconnu : refus. Aucun émoji, aucun texte technique dans les messages."""
import importlib.util, json, os, sys, threading, time, urllib.parse

ICI = os.path.dirname(os.path.abspath(__file__))
ATTENTE_MAX_S = 75 * 60        # bandes-annonces + intro + carton : bien moins ; au-delà on n'éteint pas à l'aveugle
SONDE_S = 15
SANS_LECTURE_MAX = 8           # sondes consécutives sans aucune lecture (après la grâce) : la séance a été arrêtée
GRACE_S = 90
ALLUMAGE_MAX_S = 40
_V = threading.Lock()
_LANCE = threading.Lock()       # un seul lancement à la fois (garde atomique)
OCCUPE = "Un lancement est déjà en cours ou la télé lit déjà quelque chose."
_FIL = {"t": None}
DEPS = {}                      # injection pour les essais : dormir, maintenant, etc.


def _m(nom):
    return sys.modules.get(nom)


_CHARGE = threading.RLock()


def _mod(nom, fichier):
    """Chargement sous verrou, module publié APRÈS exec_module : deux requêtes au premier chargement ne voient jamais un module à moitié chargé."""
    with _CHARGE:
        if nom not in sys.modules:
            sp = importlib.util.spec_from_file_location(nom, os.path.join(ICI, "v102", fichier))
            m = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(m)
            sys.modules[nom] = m
        return sys.modules[nom]


def libs():
    """Modules copiés (preparer, sequence, bandes_annonces), chargés une fois ; la racine de seance_fin.py est celle de la copie."""
    prof = _mod("seance_profil", "profil.py")
    prep = _mod("v102_preparer", "preparer.py")
    prep.FIN_PY = os.path.join(ICI, "v102", "seance_fin.py")
    seq = _mod("v102_sequence", "sequence.py")
    ban = _mod("v102_bandes", "bandes_annonces.py")
    return prof, prep, seq, ban


AGE_TV_MAX = 300      # comme preparer.AGE_TV_MAX : un état plus vieux ne prouve rien


def tv_pour_plan():
    """État de la TV pour seq.construire : None s'il a plus de 300 s ou n'a pas d'âge (sinon « allumer » serait sauté sur une TV peut-être éteinte)."""
    tvl = _m("tvlg")
    try:
        e = tvl.lire_etat() if tvl else None
    except Exception:  # noqa: BLE001
        return None
    a = e.get("age") if isinstance(e, dict) else None
    return e if isinstance(a, (int, float)) and not isinstance(a, bool) and 0 <= a <= AGE_TV_MAX else None


def suivi_fichier():
    t = _m("tvlg")
    return os.path.join(t.DIR if t else "/data/tv-lg", "seance-suivi.json")


# ------------------------------------------------------------------ profil
def adultes():
    f = _m("foyer")
    try:
        return [p["id"] for p in f.liste() if not p.get("enfant") and p["id"] != "enfants"] if f else []
    except Exception:  # noqa: BLE001
        return []


def profil_de(h):
    fe = _m("filtre_enfants")
    try:
        if (fe.actif(h) if fe else h.profil_impose() == "enfants"):
            return None
    except Exception:  # noqa: BLE001
        return None
    f = _m("foyer")
    p = f.qui() if f else None
    if f and (getattr(f.COURANT, "invite_perime", False) or str(p or "").startswith("inv-")):
        return None          # invité (actif, expiré, en attente ou inconnu) : jamais de séance (refus conservé, v102-foyer)
    return p or "parent"


# ------------------------------------------------------------------ données (toutes en lecture seule)
def film_arr(tmdb):
    o = _m("options")
    try:
        return o.arr_titre("movie", int(tmdb)) if o else None
    except Exception:  # noqa: BLE001
        return None


def sonde_fichier(t):
    f = (t or {}).get("movieFile") or {}
    chemin = f.get("path") or (os.path.join(t.get("path") or "", f.get("relativePath") or "") if f.get("relativePath") else "")
    if not t or not t.get("hasFile") or not chemin:
        return None
    if os.path.isfile(chemin):
        present = True
    elif chemin.startswith("/data/library/"):
        present = False
    else:
        return None                    # chemin hors de ce que le conteneur voit : non mesuré, jamais « introuvable »
    lisible = os.access(chemin, os.R_OK) if present else None
    compat = None
    vl = _m("versions_lib")
    try:
        mi = f.get("mediaInfo") or {}
        q = (f.get("quality") or {}).get("quality") or {}
        nom = " ".join(x for x in (f.get("sceneName"), f.get("relativePath")) if x)
        compat = vl.compat_box(vl.analyser(nom, f.get("size") or 0, (t.get("runtime") or 0))) if vl and nom else None
    except Exception:  # noqa: BLE001
        compat = None
    return {"present": present, "lisible": lisible, "compat": compat}


def duree_s(t):
    r = (t or {}).get("runtime")
    return r * 60 if isinstance(r, (int, float)) and not isinstance(r, bool) and 0 < r < 1000 else None


def lire_json(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def bandes_choisies(ban, film, profil, ad, t):
    s = _m("seance")
    racine = s.RACINE if s else "/data/library/seance"
    try:
        man = s.manifeste() if s else {}
        cand = ban.candidats_station(racine)
    except Exception:  # noqa: BLE001
        return {"bandes": [], "repli": False, "raisons": {}, "ecartees": {}}, {}
    ml = lire_json(os.path.join(os.path.dirname(os.environ.get("DEMANDES_ETAT", "/data/etat.db")), "ma-liste.json"))
    suivi = (ml.get(profil) if isinstance(ml, dict) else None) or []
    ctx = {"hebdo": [x for x in (man.get("items") or []) if x.get("present")], "liste_suivi": suivi if isinstance(suivi, list) else [], "age_public": 18}   # séance entre adultes
    f = dict(film, genres=[g for g in (t or {}).get("genres") or [] if isinstance(g, str)])
    try:
        return ban.choisir(f, cand, ctx, 4, None, ad), man
    except Exception:  # noqa: BLE001
        return {"bandes": [], "repli": False, "raisons": {}, "ecartees": {}}, man


def preparation(type_, tmdb, profil, maintenant=None):
    """-> dict de la feuille « Préparer la séance » (lecture seule)."""
    prof, prep, seq, ban = libs()
    ad = adultes()
    if not prof.profil_adulte(profil, ad):
        return {"ok": False, "autorise": False, "message": "La séance est réservée aux profils adultes."}
    if type_ != "movie" or not str(tmdb).isdigit():
        return {"ok": False, "autorise": False, "message": "La séance se prépare pour un film de la médiathèque."}
    t = film_arr(tmdb)
    film = {"type": "movie", "tmdb": int(tmdb), "profil": profil}
    tvl = _m("tvlg")
    choix, man = bandes_choisies(ban, film, profil, ad, t)
    bandes = choix.get("bandes") or []
    sondes = {"box": lambda: (lambda l: {"joignable": l is not None, "lecture": l})(tvl.lecture_en_cours() if tvl else None),
              "tv": lambda: tvl.lire_etat() if tvl else None,
              "fichier": lambda: sonde_fichier(t),
              "duree": lambda: duree_s(t)}
    p = prep.preparer(film, sondes, maintenant, bandes, None, man, ad, None, 0)
    plan = seq.construire(film, tv_pour_plan(), p, duree_s(t), 10, ad, 0)
    fin = next((x["phrase"] for x in p["lignes"] if x["id"] == "fin"), "")
    return {"ok": True, "autorise": bool(plan.get("autorise")), "titre": (t or {}).get("title") or "", "verdict": p["verdict"], "resume": p["resume"],
            "lignes": [{"id": x["id"], "etat": x["etat"], "phrase": x["phrase"]} for x in p["lignes"]], "fin": fin,
            "bandes": [{"titre": str(x.get("titre") or ""), "resolution": str(x.get("resolution") or ""), "raisons": (choix.get("raisons") or {}).get(ban.ident(x), [])} for x in bandes],
            "bandes_repli": bool(choix.get("repli")),
            "plan": {"raison": plan.get("raison"), "avertissement": plan.get("avertissement"),
                     "etapes": [{"id": e["id"], "titre": e["titre"], "a_faire": e.get("a_faire", True), "facultatif": bool(e.get("facultatif")), "attend_le_film": e.get("condition") == "film_atteint",
                                 "repli_note": e.get("repli_note")} for e in plan.get("etapes") or []]},
            "geste": seq.GESTE, "suivi": etat_suivi()}


# ------------------------------------------------------------------ exécution
def film_atteint(tmdb, titre=""):
    """Vrai si Player.GetItem est le film (identifiant tmdb, ou à défaut titre identique) : pas le carton, pas une bande-annonce."""
    t = _m("telecommande")
    try:
        it = ((t.kodi("Player.GetItem", {"playerid": t._joueur(), "properties": ["title", "uniqueid", "year"]}) or {}).get("item") or {}) if t and t._joueur() is not None else {}
    except Exception:  # noqa: BLE001
        return False
    if not it or it.get("type") not in ("movie", "unknown", "video", ""):
        return False
    u = (it.get("uniqueid") or {}).get("tmdb")
    if u is not None:
        return str(u) == str(tmdb)
    return bool(titre) and str(it.get("title") or it.get("label") or "").strip().lower() == str(titre).strip().lower() and it.get("type") == "movie"


def executeurs_par_etape(film, titre, annee, profil):
    """executer() choisit par TYPE d'étape : allumer et extinction sont tous deux « ticket_tvlg » ; on les distingue par l'identifiant."""
    tvl, tel = _m("tvlg"), _m("telecommande")
    dormir = DEPS.get("dormir", time.sleep)

    def allumer(e):
        tvl.deposer(**e["ticket"])
        fin = time.time() + DEPS.get("allumage_max", ALLUMAGE_MAX_S)
        while time.time() < fin:                      # la box se réveille avec la TV : on attend qu'elle réponde
            if tvl.lecture_en_cours() is not None:
                return True
            dormir(3)
        return False

    def extinction(e):
        r = tvl.attendre(tvl.deposer(**e["ticket"]), 10)
        return bool(r and (r.get("action") or {}).get("ok"))

    def ticket(e):
        if not tvl:
            return False
        return allumer(e) if e["id"] == "allumer" else extinction(e)

    def lancer(e):
        r = tel.lancer({"type": "movie", "tmdb": film["tmdb"], "titre": titre, "annee": annee}, {}, profil, False) if tel else {"ok": False}
        return bool(r.get("ok"))
    return {"ticket_tvlg": ticket, "lecture_box": lancer}


def conditions(film, titre):
    tvl = _m("tvlg")
    return {"film_atteint": lambda: film_atteint(film["tmdb"], titre),
            "film_joue": lambda: film_atteint(film["tmdb"], titre),
            "tv_allumee_sur_hdmi4_sans_lecture": lambda: False}      # profil d'image : commande de la station, non branchée ici (étape facultative ignorée)


def etat_suivi():
    d = lire_json(suivi_fichier())
    if not isinstance(d, dict):
        return {"etat": "aucun"}
    return {k: d.get(k) for k in ("etat", "message", "debut", "film") if k in d}


def ecrire_suivi(d):
    f = suivi_fichier()
    os.makedirs(os.path.dirname(f), exist_ok=True)
    tmp = f + ".tmp"
    with open(tmp, "w", encoding="utf-8") as h:
        json.dump(d, h)
    os.replace(tmp, f)


def _deja(res, avant=()):
    return sorted({i for i, s in (res.get("faites") or []) if s in ("ok", "deja")} | set(avant))


def _poursuivre(etat):
    """Corps du fil : attend « film atteint » (borné), puis exécute UNE fois le reste avec deja=[étapes faites]."""
    _, _, seq, _ = libs()
    film, plan, ad = etat["film"], etat["plan"], adultes()
    titre, annee, profil = etat.get("titre") or "", etat.get("annee") or "", film["profil"]
    dormir, maintenant = DEPS.get("dormir", time.sleep), DEPS.get("maintenant", time.time)
    c = conditions(film, titre)
    sans = 0
    try:
        while True:
            t = maintenant()
            if t - etat["debut"] > ATTENTE_MAX_S:
                etat.update(etat="abandon", message="Le film n'a pas été atteint dans le temps prévu : la télé n'a PAS été programmée pour s'éteindre.")
                break
            if c["film_atteint"]():
                r = seq.executer(plan, {"confirme": True}, executeurs_par_etape(film, titre, annee, profil), c, deja=etat["faites"], adultes=ad)
                etat["faites"] = _deja(r, etat["faites"])
                if r.get("extinction_programmee"):
                    etat.update(etat="termine", message="Le film est atteint : la télé s'éteindra à la fin de la lecture.")
                else:
                    etat.update(etat="echec", message="Le film est atteint, mais l'extinction n'a pas pu être programmée : éteins la télé toi-même.")
                break
            tvl = _m("tvlg")
            lit = tvl.lecture_en_cours() if tvl else None
            sans = sans + 1 if (lit is False and t - etat["debut"] > GRACE_S) else 0
            if sans >= SANS_LECTURE_MAX:
                etat.update(etat="abandon", message="La lecture s'est arrêtée avant le film : la télé n'a PAS été programmée pour s'éteindre.")
                break
            dormir(SONDE_S)
    except Exception as x:  # noqa: BLE001
        etat.update(etat="echec", message="Suivi interrompu (%s) : la télé n'a pas été programmée pour s'éteindre." % type(x).__name__)
    try:
        ecrire_suivi(etat)
    except OSError:
        pass
    with _V:
        _FIL["t"] = None


def demarrer_fil(etat):
    """Un seul fil à la fois ; daemon ; None si un autre tourne."""
    with _V:
        if _FIL["t"] is not None and _FIL["t"].is_alive():
            return None
        th = threading.Thread(target=_poursuivre, args=(etat,), name="v102-seance-suivi", daemon=True)
        _FIL["t"] = th
    ecrire_suivi(etat)
    th.start()
    return th


def reprendre():
    """Au démarrage : reprend l'attente si elle est encore dans sa fenêtre, sinon l'abandonne (dit). « lancer » n'est jamais rejoué (étapes faites écrites)."""
    try:
        libs()        # chargement au démarrage, avant toute requête
    except Exception:  # noqa: BLE001
        pass
    d = lire_json(suivi_fichier())
    if not isinstance(d, dict) or d.get("etat") != "attente":
        return None
    if time.time() - (d.get("debut") or 0) > ATTENTE_MAX_S or not isinstance(d.get("plan"), dict) or not isinstance(d.get("film"), dict):
        d.update(etat="abandon", message="Redémarrage du service hors de la fenêtre d'attente : la télé n'a PAS été programmée pour s'éteindre.")
        try:
            ecrire_suivi(d)
        except OSError:
            pass
        return None
    return demarrer_fil(d)


def lancer_seance(type_, tmdb, profil, geste):
    prof, prep, seq, ban = libs()
    ad = adultes()
    if not prof.profil_adulte(profil, ad):
        return {"ok": False, "message": "La séance est réservée aux profils adultes."}
    if not isinstance(geste, dict) or geste.get("confirme") is not True:
        return {"ok": False, "message": "Confirme d'abord : « %s »." % seq.GESTE}
    if not _LANCE.acquire(blocking=False):
        return {"ok": False, "message": OCCUPE}
    try:
        return _lancer(type_, tmdb, profil, prof, seq)
    finally:
        _LANCE.release()


def _lancer(type_, tmdb, profil, prof, seq):
    ad = adultes()
    if _FIL["t"] is not None and _FIL["t"].is_alive():
        return {"ok": False, "message": OCCUPE}
    tvl0 = _m("tvlg")
    t0 = film_arr(tmdb)
    try:
        lit = tvl0.lecture_en_cours() if tvl0 else None
    except Exception:  # noqa: BLE001
        lit = None
    if lit is True and not film_atteint(tmdb, (t0 or {}).get("title") or ""):
        return {"ok": False, "message": OCCUPE}
    p = preparation(type_, tmdb, profil)
    if not p.get("ok") or not p.get("autorise"):
        return {"ok": False, "message": p.get("resume") or p.get("message") or "Séance non autorisée."}
    t = film_arr(tmdb)
    film = {"type": "movie", "tmdb": int(tmdb), "profil": profil}
    tvl = _m("tvlg")
    prepar = {"verdict": p["verdict"], "resume": p["resume"]}
    plan = seq.construire(film, tv_pour_plan(), prepar, duree_s(t), 10, ad, 0)
    titre, annee = (t or {}).get("title") or "", str((t or {}).get("year") or "")
    c = conditions(film, titre)
    r = seq.executer(plan, {"confirme": True}, executeurs_par_etape(film, titre, annee, profil), c, deja=[], adultes=ad)
    msg = r.get("message") if r.get("ok") or "l'étape" in str(r.get("message")) else None
    out = {"ok": bool(r.get("ok")), "message": msg or "La séance n'a pas pu démarrer.", "extinction_programmee": bool(r.get("extinction_programmee")), "suivi": "aucun"}
    if r.get("ok") and r.get("en_attente"):
        etat = {"etat": "attente", "debut": int(time.time()), "film": film, "plan": plan, "faites": _deja(r), "titre": titre, "annee": annee,
                "message": "En attente du film pour programmer l'extinction."}
        demarrer_fil(etat)
        out["suivi"] = "attente"
        out["message"] = ("Séance lancée. L'extinction de la télé sera programmée quand le film commence ; "
                          "si ce message ne change pas ou annonce un abandon, éteins la télé toi-même.")
    return out


# ------------------------------------------------------------------ routes
def route(h, meth, chemin):
    if chemin not in ("/w/seance/preparer", "/w/seance/lancer", "/w/seance/suivi"):
        return False
    if not h.exiger_web():
        return True
    profil = profil_de(h)
    if profil is None:
        h.envoyer(403, {"ok": False, "message": "La séance est réservée aux profils adultes."})
        return True
    try:
        if chemin == "/w/seance/suivi" and meth == "GET":
            h.envoyer(200, dict(etat_suivi(), ok=True))
        elif chemin == "/w/seance/preparer" and meth == "GET":
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query)
            h.envoyer(200, preparation((q.get("type") or [""])[0], (q.get("tmdb") or [""])[0], profil))
        elif chemin == "/w/seance/lancer" and meth == "POST":
            tv = _m("tv")
            if not (tv and tv.csrf_ok(h)):
                h.envoyer(403, {"ok": False, "message": "requête refusée"})
                return True
            c = h.corps_json() or {}
            h.envoyer(200, lancer_seance(str(c.get("type") or ""), str(c.get("tmdb") or ""), profil, {"confirme": c.get("confirme") is True}))
        else:
            h.envoyer(405, {"ok": False, "message": "méthode"})
    except Exception as x:  # noqa: BLE001
        t = _m("telecommande")
        try:
            t.log("v102_seance %s : %s" % (chemin, type(x).__name__))
        except Exception:  # noqa: BLE001
            pass
        h.envoyer(502, {"ok": False, "message": "service indisponible pour l'instant"})
    return True
