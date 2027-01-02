# -*- coding: utf-8 -*-
"""code_profil : code optionnel pour les profils adultes (lot code-profil-20270102, demande du propriétaire du 02/01/2027 ; stdlib seule).

OPTION DÉSACTIVÉE PAR DÉFAUT. Tant qu'elle n'est pas activée (fichier data/profils/codes-profil.json absent, ou « option » différent de true),
aucune fonction de ce module ne refuse rien et ne demande de code : POST /w/profil se comporte exactement comme avant.

Quand elle est activée par le propriétaire (POST /w/profil/code, action « activer », depuis un profil adulte) :
  - un profil adulte qui a un code ne s'ouvre (choisi depuis Enfants ou depuis un autre adulte) qu'avec le bon code ;
  - le profil Enfants n'a jamais de code ;
  - le code n'est JAMAIS stocké en clair : scrypt avec sel aléatoire (hashlib.scrypt) ; seul le hachage part sur le disque ;
  - limite : 5 essais mauvais par profil, puis 60 s d'attente (compteur en mémoire du processus, remis à zéro au redémarrage).

Routes :
  POST /w/profil/code  {action, profil?, code?, code_actuel?}   (profil adulte seulement ; corps JSON, X-Requested-With: demandes)
    - activer                     : ouvre l'option (sans code)
    - desactiver                  : ferme l'option ; demande un code actuel si un profil en a un
    - definir  {profil, code}     : code de 4 à 8 chiffres ; option ouverte requise ; code_actuel exigé si le profil en a déjà un
    - effacer  {profil}           : retire le code du profil ; code_actuel exigé si le profil en a un
  Aucune réponse ne contient de code ni de hachage.

Appelé par serveur.py : verifier_entree(profil_cible, code) dans route_profil (avant d'ouvrir le profil) et route(h, meth, chemin) dans do_POST."""
import hashlib, hmac, os, re, threading, time

import foyer

FICHIER = "codes-profil.json"
SCRYPT = {"n": 16384, "r": 8, "p": 1}
MAXMEM = 64 * 1024 * 1024
ESSAIS_MAX = 5
ATTENTE_S = 60
CODE_FORME = re.compile(r"^[0-9]{4,8}$")
VERROU = threading.RLock()
_ESSAIS = {}          # clé (« profil:<id> » ou « option ») -> {"n": échecs depuis la dernière attente, "jusque": instant de fin d'attente}


def _etat():
    """Contenu du fichier d'option ; {} tant qu'il n'existe pas (option désactivée)."""
    return foyer._lire(FICHIER, {})


def actif():
    return _etat().get("option") is True


def code_requis(pid):
    """Vrai seulement si l'option est activée, que pid est un profil adulte connu et qu'un code lui est attaché."""
    d = _etat()
    return d.get("option") is True and isinstance(d.get("profils"), dict) and pid in d["profils"] and foyer.connu(pid) and not foyer.enfant(pid)


def _hacher(code, sel, params=SCRYPT):
    return hashlib.scrypt(code.encode("utf-8"), salt=sel, n=params["n"], r=params["r"], p=params["p"], dklen=32, maxmem=MAXMEM).hex()


def _entree(code):
    sel = os.urandom(16)
    return dict(SCRYPT, algo="scrypt", sel=sel.hex(), hash=_hacher(code, sel))


def _verifie(entree, code):
    try:
        if not isinstance(code, str) or not CODE_FORME.match(code):
            return False
        sel = bytes.fromhex(entree["sel"])
        h = _hacher(code, sel, {"n": int(entree["n"]), "r": int(entree["r"]), "p": int(entree["p"])})
        return hmac.compare_digest(h, str(entree.get("hash") or ""))
    except (KeyError, ValueError, TypeError):
        return False


def _attente(cle):
    """Secondes restantes d'attente pour cette clé (0 = on peut essayer)."""
    with VERROU:
        e = _ESSAIS.get(cle)
        if e and e["jusque"] > time.time():
            return int(e["jusque"] - time.time()) + 1
        return 0


def _echec(cle):
    """Compte un mauvais essai ; -> essais restants avant l'attente (0 = attente lancée)."""
    with VERROU:
        e = _ESSAIS.setdefault(cle, {"n": 0, "jusque": 0})
        e["n"] += 1
        if e["n"] >= ESSAIS_MAX:
            e["jusque"] = time.time() + ATTENTE_S
            e["n"] = 0
            return 0
        return ESSAIS_MAX - e["n"]


def _reussite(cle):
    with VERROU:
        _ESSAIS.pop(cle, None)


def _refus_attente(s):
    return 429, {"ok": False, "code_requis": True, "attente": s, "message": "Trop d'essais. Réessayez dans %d s." % s}


def _code_actuel(cle, entrees, code):
    """Vérifie code contre une ou plusieurs entrées (liste). -> None si bon, sinon (code HTTP, corps) sans code ni hachage."""
    s = _attente(cle)
    if s:
        return _refus_attente(s)
    if any(_verifie(e, code) for e in entrees):
        _reussite(cle)
        return None
    restants = _echec(cle)
    if restants:
        return 403, {"ok": False, "code_requis": True, "message": "Code incorrect (%d essai(s) restant(s))." % restants}
    return 429, {"ok": False, "code_requis": True, "attente": ATTENTE_S, "message": "Code incorrect : trop d'essais, réessayez dans %d s." % ATTENTE_S}


def verifier_entree(pid, code):
    """Appelé par route_profil avant d'ouvrir le profil pid (identifiant du profil demandé, avant le passage au filtre).
    None = on continue comme avant (option désactivée, profil sans code, ou bon code). Sinon (code HTTP, corps) à renvoyer."""
    if not code_requis(pid):
        return None
    nom = (foyer.trouver(pid) or {}).get("nom") or pid
    cle = "profil:" + pid
    if not isinstance(code, str) or not code.strip():
        s = _attente(cle)
        if s:
            return _refus_attente(s)
        return 403, {"ok": False, "code_requis": True, "message": "Code demandé pour « %s »." % nom}
    entree = _etat()["profils"][pid]
    return _code_actuel(cle, [entree], code.strip())


def _ecrire(d):
    with VERROU:
        foyer._ecrire(FICHIER, d)


def _exige_code_actuel(cle, entrees, c):
    return _code_actuel(cle, entrees, str(c.get("code_actuel") or "").strip()) if entrees else None


def route(h, meth, chemin):
    """GET /w/profil/code (état : option, identifiants des profils qui ont un code ; jamais de code) et POST /w/profil/code (réglages).
    -> True si traité. Tout autre chemin ou méthode : False (les routes suivantes s'appliquent, comme avant)."""
    if chemin != "/w/profil/code" or meth not in ("GET", "POST"):
        return False
    if not h.exiger_web():
        return True
    if meth == "POST" and (h.headers.get("X-Requested-With") != "demandes" or "json" not in (h.headers.get("Content-Type") or "") or not h.origine_ok()):
        h.envoyer(403, {"ok": False, "message": "requête refusée"})
        return True
    if h.profil_impose() == "enfants" or foyer.enfant(foyer.qui() or ""):
        h.envoyer(403, {"ok": False, "message": "Réservé aux profils adultes."})
        return True
    if meth == "GET":
        d = _etat()
        prof = d.get("profils") if isinstance(d.get("profils"), dict) else {}
        h.envoyer(200, {"ok": True, "option": d.get("option") is True, "avec": sorted(prof)})
        return True
    c = h.corps_json() or {}
    a = c.get("action")
    with VERROU:
        d = _etat()
        profils = dict(d.get("profils") or {}) if isinstance(d.get("profils"), dict) else {}
        if a == "activer":
            _ecrire({"option": True, "profils": profils})
            h.envoyer(200, {"ok": True, "option": True, "message": "Codes par profil : activés."})
            return True
        if a == "desactiver":
            refus = _exige_code_actuel("option", list(profils.values()), c)
            if refus:
                h.envoyer(*refus)
                return True
            _ecrire({"option": False, "profils": profils})
            h.envoyer(200, {"ok": True, "option": False, "message": "Codes par profil : désactivés (les codes restent rangés, hachés)."})
            return True
        pid = str(c.get("profil") or "")
        if a not in ("definir", "effacer") or not foyer.connu(pid) or foyer.enfant(pid):
            h.envoyer(400, {"ok": False, "message": "Action inconnue, ou profil adulte attendu."})
            return True
        nom = (foyer.trouver(pid) or {}).get("nom") or pid
        cle = "profil:" + pid
        if a == "definir":
            if d.get("option") is not True:
                h.envoyer(409, {"ok": False, "message": "Activez d'abord les codes par profil."})
                return True
            code = str(c.get("code") or "").strip()
            if not CODE_FORME.match(code):
                h.envoyer(400, {"ok": False, "message": "Le code fait de 4 à 8 chiffres."})
                return True
            refus = _exige_code_actuel(cle, [profils[pid]] if pid in profils else [], c)
            if refus:
                h.envoyer(*refus)
                return True
            profils[pid] = _entree(code)
            _ecrire({"option": True, "profils": profils})
            h.envoyer(200, {"ok": True, "message": "Code défini pour « %s »." % nom})
            return True
        # effacer
        if pid not in profils:
            h.envoyer(200, {"ok": True, "message": "Aucun code pour « %s »." % nom})
            return True
        refus = _exige_code_actuel(cle, [profils[pid]], c)
        if refus:
            h.envoyer(*refus)
            return True
        del profils[pid]
        _ecrire({"option": d.get("option") is True, "profils": profils})
        h.envoyer(200, {"ok": True, "message": "Code retiré pour « %s »." % nom})
        return True
