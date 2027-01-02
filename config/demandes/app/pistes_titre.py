# -*- coding: utf-8 -*-
"""pistes_titre : « Langue et sous-titres » retenus PAR TITRE (film ou série possédés), appliqués au lancement sur la TV (v1.0.2, choix-par-titre, 02/01/2027).
Module de media-demandes (stdlib seule), chargé par serveur.py (lignes d'accroche : plan/CHOIX-PAR-TITRE.md).

Routes (identifiants web ; POST : mêmes contrôles anti-CSRF que /w/tv) :
  GET  /w/pistes-titre?type=movie|tv&tmdb=N          -> {ok, reglage: {audio, st} | null}   (profil Enfants : {ok, refuse: true})
  POST /w/pistes-titre {type, tmdb, audio, st}         -> enregistre ; audio : "" (Automatique) ou une langue ; st : "" (Automatique), "off" (Aucun) ou une langue ;
                                                          les deux vides = le réglage du titre est effacé
  POST /w/pistes-titre/appliquer {type, tmdb}          -> APRÈS un lancement sur la TV : choisit la piste audio et les sous-titres retenus, par
                                                          telecommande.appliquer_pistes (le chemin existant) ; piste absente du fichier = rien, sans erreur
Donnée : <dossier de DEMANDES_ETAT>/pistes-titre.json ({"v":1,"titres":{"movie:603":{"audio":"en","st":"fr","t":epoch}}}), 3000 titres au plus (les plus
anciens partent), 512 Ko au plus ; écriture atomique (fichier voisin puis os.replace) sous verrou de fil ET verrou de fichier (deux processus).
Entrées validées : liste fermée de langues, numéro TMDb entier, corps de 1 Ko au plus. Profil Enfants : écriture refusée, rien de lu ni appliqué.
Fichier absent, abîmé, trop gros ou mal formé : « aucun réglage » (comportement automatique d'aujourd'hui) ; à la prochaine écriture il est remplacé
(l'ancien est gardé à côté sous le nom .abime). Aucun appel réseau, aucun service système."""
import fcntl, json, os, sys, threading, time

E = os.environ
LANGUES = ("fr", "en", "ja", "ko", "es", "it", "de")          # celles que telecommande.appliquer_pistes sait reconnaître
MAX_TITRES, MAX_OCTETS, MAX_CORPS = 3000, 512 * 1024, 1024
_V = threading.Lock()
APPLIQUER = None                                              # essais : remplace telecommande.appliquer_pistes


def fichier():
    return E.get("PISTES_TITRE_FICHIER") or os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "pistes-titre.json")


def cle(genre, tmdb):
    """(type, tmdb) -> « movie:603 » ou None si l'entrée n'est pas valide."""
    if genre not in ("movie", "tv") or isinstance(tmdb, bool):
        return None
    try:
        n = int(tmdb) if not isinstance(tmdb, float) else (int(tmdb) if tmdb == int(tmdb) else 0)
    except (TypeError, ValueError, OverflowError):
        return None
    return "%s:%d" % (genre, n) if 0 < n < 10 ** 9 else None


def valider(audio, st):
    """-> (audio|None, st|None) ou None si une valeur n'est pas permise. « » et None = Automatique."""
    a = None if audio in (None, "", "auto") else audio
    s = None if st in (None, "", "auto") else st
    if a is not None and a not in LANGUES:
        return None
    if s is not None and s not in LANGUES + ("off",):
        return None
    return a, s


def _lire(info=None):
    """Titres enregistrés ; {} si le fichier manque ou n'est pas sain. info (dict) : reçoit abime=True si le fichier existe mais n'est pas sain
    (revue-code-20270102 : un fichier sain mais vide n'est plus pris pour abîmé, et ne remplace plus la vraie copie .abime)."""
    try:
        if os.path.getsize(fichier()) > MAX_OCTETS:
            raise ValueError("trop gros")
        with open(fichier(), encoding="utf-8") as f:
            d = json.load(f, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        if info is not None:
            info["abime"] = True
        return {}
    t = d.get("titres") if isinstance(d, dict) else None
    if not isinstance(t, dict):
        if info is not None:
            info["abime"] = True
        return {}
    out = {}
    for k, v in t.items():
        if not isinstance(k, str) or not isinstance(v, dict):
            continue
        g, _, n = k.partition(":")
        if cle(g, n) != k:
            continue
        r = valider(v.get("audio"), v.get("st"))
        if r and (r[0] or r[1]):
            out[k] = {"audio": r[0], "st": r[1], "t": v["t"] if isinstance(v.get("t"), (int, float)) and not isinstance(v.get("t"), bool) else 0}
    return out


def reglage(genre, tmdb):
    """-> {audio, st} ou None (Automatique)."""
    k = cle(genre, tmdb)
    x = _lire().get(k) if k else None
    return {"audio": x["audio"], "st": x["st"]} if x else None


def ecrire(genre, tmdb, audio, st, maintenant=None):
    """Pose (ou efface) le réglage d'un titre. -> (code, réponse)."""
    k, v = cle(genre, tmdb), valider(audio, st)
    if not k or v is None:
        return 400, {"ok": False, "message": "Ce choix n'a pas été compris."}
    p = fichier()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with _V, open(p + ".verrou", "a") as vf:
        fcntl.flock(vf, fcntl.LOCK_EX)
        try:
            info = {}
            t = _lire(info)
            if info.get("abime"):                             # fichier abîmé : gardé à côté, repart de zéro
                try:
                    os.replace(p, p + ".abime")
                except OSError:
                    pass
            if v[0] or v[1]:
                t[k] = {"audio": v[0], "st": v[1], "t": int(maintenant or time.time())}
                for vieux in sorted(t, key=lambda x: t[x]["t"])[:max(0, len(t) - MAX_TITRES)]:
                    del t[vieux]
            else:
                t.pop(k, None)
            tmp = "%s.tmp%d" % (p, os.getpid())
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"v": 1, "_lisez_moi": "Langue et sous-titres retenus par titre (page). Lu au lancement sur la TV ; rien d'autre.", "titres": t},
                          f, ensure_ascii=False, indent=0)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, p)
        finally:
            fcntl.flock(vf, fcntl.LOCK_UN)
    return 200, {"ok": True, "reglage": {"audio": v[0], "st": v[1]} if (v[0] or v[1]) else None,
                 "message": "C'est retenu pour ce titre." if (v[0] or v[1]) else "Retour au choix automatique."}


def appliquer(genre, tmdb, delai=10):
    """Après un lancement : applique le réglage du titre. Jamais d'erreur : piste absente, box muette, module absent = rien de fait."""
    r = reglage(genre, tmdb)
    if not r:
        return {"ok": True, "applique": False}
    f = APPLIQUER or getattr(sys.modules.get("telecommande"), "appliquer_pistes", None)
    if f is None:
        return {"ok": True, "applique": False}
    try:
        ta, ts = f(r["audio"], r["st"], delai)
    except Exception:  # noqa: BLE001 : la lecture est lancée, le réglage est un plus
        return {"ok": True, "applique": False}
    dit = " et ".join(x for x in (ta, ts) if x)
    return {"ok": True, "applique": bool(dit), "message": ("Réglé pour ce titre : %s." % dit) if dit else ""}


# ---------------------------------------------------------------- routes
def _enfants(h):
    fe = sys.modules.get("filtre_enfants")
    try:
        return bool(fe.actif(h)) if fe else h.profil_impose() == "enfants"
    except Exception:  # noqa: BLE001 : dans le doute, refusé
        return True


def _csrf(h):
    return h.headers.get("X-Requested-With") == "demandes" and "json" in (h.headers.get("Content-Type") or "") and h.origine_ok()


def route(h, meth, chemin):
    if chemin not in ("/w/pistes-titre", "/w/pistes-titre/appliquer"):
        return False
    if not h.exiger_web():
        return True
    if meth == "GET" and chemin == "/w/pistes-titre":
        if _enfants(h):
            h.envoyer(200, {"ok": True, "refuse": True, "reglage": None})
            return True
        import urllib.parse
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}
        k = cle(q.get("type"), q.get("tmdb"))
        if not k:
            h.envoyer(400, {"ok": False, "message": "Ce titre n'a pas été compris."})
        else:
            g, _, n = k.partition(":")
            h.envoyer(200, {"ok": True, "reglage": reglage(g, int(n))})
        return True
    if meth != "POST":
        h.envoyer(405, {"ok": False, "message": "méthode"})
        return True
    if not _csrf(h):
        h.envoyer(403, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    if _enfants(h):
        h.envoyer(403, {"ok": False, "refuse": True, "message": "Ce réglage est réservé aux adultes."})
        return True
    try:
        c = h.corps_json(maxi=MAX_CORPS) or {}
    except Exception:  # noqa: BLE001
        h.envoyer(400, {"ok": False, "message": "Ce choix n'a pas été compris."})
        return True
    if not isinstance(c, dict):
        h.envoyer(400, {"ok": False, "message": "Ce choix n'a pas été compris."})
        return True
    if chemin == "/w/pistes-titre/appliquer":
        k = cle(c.get("type"), c.get("tmdb"))
        if not k:
            h.envoyer(400, {"ok": False, "message": "Ce titre n'a pas été compris."})
        else:
            g, _, n = k.partition(":")
            h.envoyer(200, appliquer(g, int(n)))
        return True
    try:
        code, rep = ecrire(c.get("type"), c.get("tmdb"), c.get("audio"), c.get("st"))
    except OSError:
        code, rep = 200, {"ok": False, "message": "Pas enregistré pour l'instant. Réessaie dans un moment."}
    h.envoyer(code, rep)
    return True
