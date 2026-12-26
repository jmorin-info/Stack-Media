# -*- coding: utf-8 -*-
"""tvlg : alimentation de la TV LG OLED77C4 depuis la page « Mes demandes » (pwa-tvlg-20261222). Module de media-demandes (stdlib seule).

PRINCIPE : ce module ne parle JAMAIS à la TV. Il DÉPOSE une demande (ticket JSON dans /data/tv-lg/demandes/) et LIT l'état publié par
scripts/tv-lg.py sur la station (/data/tv-lg/etat.json). L'unité media-tv-lg.path de la station exécute la demande par le réseau
(webOS pour éteindre, Wake-on-LAN pour allumer : un paquet de diffusion ne sort pas d'un conteneur ponté). La clé d'appairage reste sur la station.

Routes (identifiants web ; POST : mêmes contrôles anti-CSRF que /w/tv) :
  GET  /tvlg.js                    module client (bouton d'alimentation de la télécommande, « Lire sur la TV » qui propose d'allumer)
  GET  /w/tv/lg[?frais=1]          état : allumee | ecran_coupe | veille | injoignable ; appairee ; sur_la_box ; programme ; veille_auto
  POST /w/tv/lg {cmd, ...}         cmd : eteindre [forcer] | allumer | programmer {minutes | fin_lecture} | annuler-programme
                                   | reglage {veille_auto, veille_minutes} (profil Parent seulement)
Garde : « éteindre » pendant une lecture (pause comprise) demande une confirmation (réponse {confirmer: true}) ; la station revérifie.
Profil Enfants : allumer, éteindre, programmer oui (c'est une télécommande) ; réglage du filet de sécurité non."""
import json, os, re, secrets, sys, threading, time

E = os.environ
APP = os.path.dirname(os.path.abspath(__file__))
DIR = E.get("TVLG_DIR", os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "tv-lg"))
CMDS = ("eteindre", "allumer", "programmer", "annuler-programme", "reglage")
NON_APPAIREE = ("La TV n'est pas encore appairée : TV allumée, lancer « tv-lg.py appairer » sur la station "
                "et accepter la demande à l'écran avec la télécommande de la TV.")
_V = threading.Lock()
_DER = {"etat": 0.0, "cmd": 0.0}


def mod(nom):
    import sys
    return sys.modules.get(nom)


def lire_etat():
    try:
        with open(os.path.join(DIR, "etat.json"), encoding="utf-8") as f:
            e = json.load(f)
        e["age"] = max(0, int(time.time() - float(e.get("t") or 0)))
        return e
    except (OSError, ValueError):
        return {"etat": "inconnu", "age": None, "message": "état de la TV pas encore publié par la station"}


def deposer(cmd, **kw):
    """Écrit le ticket de façon atomique (fichier temporaire hors du dossier surveillé, puis renommage). -> identifiant."""
    rep = os.path.join(DIR, "demandes")
    os.makedirs(rep, exist_ok=True)
    ident = secrets.token_hex(4)
    t = {"cmd": cmd, "id": ident, "t": int(time.time())}
    t.update({k: v for k, v in kw.items() if v not in (None, "")})
    tmp = os.path.join(DIR, ".ticket-" + ident)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(t, f)
    os.replace(tmp, os.path.join(rep, "%d-%s.json" % (int(time.time() * 1000), ident)))
    return ident


def attendre(ident, delai):
    fin = time.time() + delai
    while time.time() < fin:
        e = lire_etat()
        if (e.get("action") or {}).get("id") == ident:
            return e
        time.sleep(0.3)
    return None


def rafraichir(delai=4.5):
    """Demande un état neuf à la station si le dernier a plus de 15 s (au plus une demande toutes les 15 s)."""
    e = lire_etat()
    if e.get("age") is not None and e["age"] < 15:
        return e
    with _V:
        if time.time() - _DER["etat"] < 15:
            return e
        _DER["etat"] = time.time()
    t0 = time.time()
    deposer("etat")
    fin = t0 + delai
    while time.time() < fin:
        n = lire_etat()
        if n.get("t") and float(n["t"]) >= t0 - 1:
            return n
        time.sleep(0.3)
    return lire_etat()


def lecture_en_cours():
    """True / False / None (box injoignable). Lecture seule, par la liste fermée de telecommande.py."""
    t = mod("telecommande")
    try:
        return bool(t.kodi("Player.GetActivePlayers", delai=3)) if t else None
    except Exception:  # noqa: BLE001
        return None


def vue(e):
    """Réponse pour la page : pas de champ technique inutile."""
    garde = ("etat", "appairee", "sur_la_box", "entree", "programme", "veille_auto", "veille_minutes", "age", "eteinte_volontairement", "message")
    v = {k: e.get(k) for k in garde if k in e}
    v["ok"] = True
    return v


def commande(c, profil="parent"):
    cmd = c.get("cmd")
    if cmd not in CMDS:
        return {"ok": False, "message": "commande inconnue"}
    if cmd == "reglage":
        if profil == "enfants":
            return {"ok": False, "message": "Profil Enfants : ce réglage n'est pas permis."}
        r = {"veille_auto": bool(c.get("veille_auto"))}
        try:
            r["veille_minutes"] = max(10, min(240, int(c.get("veille_minutes") or 30)))
        except (TypeError, ValueError):
            r["veille_minutes"] = 30
        tmp = os.path.join(DIR, ".reglages.json")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(r, f)
        os.replace(tmp, os.path.join(DIR, "reglages.json"))
        return {"ok": True, "message": ("La TV s'éteindra toute seule après %d min sans rien regarder." % r["veille_minutes"]) if r["veille_auto"]
                else "La TV ne s'éteindra plus toute seule.", "veille_auto": r["veille_auto"], "veille_minutes": r["veille_minutes"]}
    with _V:
        if time.time() - _DER["cmd"] < 2:
            return {"ok": False, "message": "Un instant : la demande précédente est en cours."}
        _DER["cmd"] = time.time()
    e = lire_etat()
    if cmd == "eteindre":
        if e.get("appairee") is False:
            return {"ok": False, "non_appairee": True, "message": NON_APPAIREE}
        forcer = bool(c.get("forcer"))
        if not forcer:
            lit = lecture_en_cours()
            if lit:
                return {"ok": False, "confirmer": True, "message": "Une lecture est en cours sur la télé. Éteindre la TV quand même ? (la lecture continue sur la box)"}
            if lit is None:
                return {"ok": False, "confirmer": True, "message": "La box ne répond pas : impossible de savoir si une lecture est en cours. Éteindre la TV quand même ?"}
        r = attendre(deposer("eteindre", forcer=forcer, origine="page"), 14)
    elif cmd == "allumer":
        ident = deposer("allumer", attendre=True)
        return {"ok": True, "attente": True, "id": ident, "message": "Allumage demandé : la TV répond d'habitude en 10 à 20 secondes."}
    elif cmd == "programmer":
        if c.get("fin_lecture"):
            r = attendre(deposer("programmer", fin_lecture=True), 8)
        else:
            try:
                m = max(1, min(240, int(c.get("minutes"))))
            except (TypeError, ValueError):
                return {"ok": False, "message": "Durée invalide."}
            r = attendre(deposer("programmer", minutes=m), 8)
    else:
        r = attendre(deposer("annuler-programme"), 8)
    if not r:
        return {"ok": False, "message": "La station n'a pas répondu à temps : réessaie dans un instant."}
    a = r.get("action") or {}
    out = vue(r)
    out.update(ok=bool(a.get("ok")), message=_message(a))
    if a.get("code") == 4:
        out["non_appairee"] = True
        out["message"] = NON_APPAIREE
    return out


def _message(a):
    code, cmd = a.get("code"), a.get("cmd")
    if code == 0:
        return {"eteindre": "La TV s'éteint.", "programmer": a.get("message") or "C'est programmé.", "annuler-programme": "Extinction programmée annulée."}.get(cmd, a.get("message") or "C'est fait.")
    if code == 3:
        return "La TV ne répond pas : elle est sans doute déjà éteinte."
    if code == 5:
        return "Une lecture est en cours (ou la box ne répond pas) : rien n'a été éteint."
    return "La TV a refusé : " + str(a.get("message") or "erreur")[:120]


# ---------------------------------------------------------------- assistant de la télécommande (phrases)
def regle(t):
    """t = texte normalisé (telecommande.norm). -> actions brutes ou None. « éteins la télé », « allume la tv », « … quand même »."""
    tv = r"(?:la |le )?(?:tele|tv|tele du salon|television|televiseur|ecran)"
    if re.fullmatch(r"(?:peux tu |tu peux )?(?:eteins?|eteindre|ferme|coupe|arrete|mets? en veille|met en veille)\s+" + tv + r"(?: en veille)?(?: quand meme| maintenant| stp| s il te plait)*", t) \
            or re.fullmatch(r"(?:mets?|met) " + tv + r" en veille(?: quand meme)?", t):
        return [{"action": "tv_alimentation", "etat": "eteindre", "forcer": "quand meme" in t}]
    if re.fullmatch(r"(?:peux tu |tu peux )?(?:allume|allumer|rallume|rallumer|demarre|reveille)\s+" + tv + r"(?: stp| s il te plait)?", t):
        return [{"action": "tv_alimentation", "etat": "allumer"}]
    return None


def assistant(etat, forcer=False):
    if etat == "allumer":
        r = commande({"cmd": "allumer"})
        return {"ok": r.get("ok", False), "message": "J'allume la télé : une vingtaine de secondes." if r.get("ok") else r.get("message")}
    r = commande({"cmd": "eteindre", "forcer": forcer})
    if r.get("confirmer"):
        return {"ok": False, "message": "Une lecture est en cours : dis « éteins la télé quand même », ou touche Éteindre en haut de la télécommande."}
    return {"ok": r.get("ok", False), "message": r.get("message")}


# ---------------------------------------------------------------- routes
def route(h, meth, chemin):
    """-> True si traité."""
    if chemin == "/tvlg.js" and meth == "GET":
        with open(os.path.join(APP, "tvlg.js"), "rb") as f:
            h.envoyer(200, f.read(), "text/javascript")
        return True
    if chemin != "/w/tv/lg":
        return False
    if not h.exiger_web():
        return True
    tv = mod("tv")
    try:
        if meth == "GET":
            frais = "frais=1" in (h.path.split("?", 1) + [""])[1]
            h.envoyer(200, vue(rafraichir() if frais else lire_etat()))
            return True
        if meth != "POST" or not (tv and tv.csrf_ok(h)):
            h.envoyer(403 if meth == "POST" else 405, {"ok": False, "message": "requête refusée"})
            return True
        c = h.corps_json() or {}
        fe = sys.modules.get("filtre_enfants")      # pwa-verif-20261226 : en-tête X-Profil compris
        profil = "enfants" if (c.get("profil") == "enfants" or (fe.actif(h) if fe else h.profil_impose() == "enfants")) else "parent"
        h.envoyer(200, commande(c, profil))
    except Exception as e:  # noqa: BLE001
        CTX_LOG("tvlg %s : %s" % (chemin, type(e).__name__))
        h.envoyer(502, {"ok": False, "message": "service indisponible pour l'instant"})
    return True


def CTX_LOG(m):
    t = mod("telecommande")
    try:
        t.log(m) if t else None
    except Exception:  # noqa: BLE001
        pass
