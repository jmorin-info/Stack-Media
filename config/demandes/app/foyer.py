# -*- coding: utf-8 -*-
"""foyer : profils du foyer (titulaire, second adulte, Enfants…) et « profil actif de la TV » (24/12/2026, chantier pwa-suite-20261224).
Module de media-demandes (stdlib seule), chargé par serveur.py. Contrat complet, exemples et retour arrière : plan/PROFILS-20261224.md.

DEUX NOTIONS, à ne pas confondre :
  - le FILTRE (ancien paramètre « profil » des routes, inchangé) : « parent » (catalogue entier) ou « enfants » (contenus familiaux, actions
    sensibles refusées ; imposé par le cookie signé dprofil) ; un profil marqué « enfant » utilise toujours le filtre « enfants » ;
  - le PROFIL DE DONNÉES (« qui regarde ») : identifiant du profil, envoyé par la page dans l'en-tête X-Profil ; il sert de clé aux
    données personnelles (notes, Ma liste, Pour toi, « Pas intéressé », demandes, Bilan). Absent ou incohérent avec le filtre (un navigateur
    verrouillé en Enfants qui se dirait adulte) : le profil de données = le filtre, exactement comme avant ce chantier.
Données : /data/profils/profils.json (liste des profils, archives) ; /data/profils/tv.json (profil actif de la TV) ;
/data/profils/tv-historique.jsonl (chaque changement, pour attribuer les séances de la TV) ; /data/profils/demandes-par.jsonl.
« Parent » reprend toutes les données d'avant (elles étaient déjà rangées sous « parent ») : aucune donnée n'est déplacée ni réécrite.
Aucune requête vers la box : le profil Kodi n'est jamais changé ici."""
import json, os, re, sys, threading, time, unicodedata

import v102_invites      # v102-foyer : invités temporaires (copie de scripts/lot_foyer/invites.py)

E = os.environ
DOSSIER = os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "profils")
VERROU = threading.RLock()
COURANT = threading.local()          # profil de données de la requête en cours (posé par serveur.py, lu par les modules)
COULEURS = {"laiton": "#D4A54A", "bleu": "#2B4A7A", "prune": "#6E4A6B", "sauge": "#4F7A5A", "cuivre": "#9A5B3C", "ardoise": "#4A5A6E"}
SOCLE = [{"id": "parent", "nom": "Parent", "couleur": "laiton", "enfant": False},
         {"id": "enfants", "nom": "Enfants", "couleur": "bleu", "enfant": True}]
PROTEGES = ("parent",)               # ne peut pas être supprimé (décision de jmorin)
# pwa-suite-20261224 : le second adulte n'est plus écrit dans le code (il partirait sur GitHub) ; il vit dans le registre
# data/profils/profils.json (créé le 24/12, conservé tel quel). Une installation neuve part du titulaire et du profil Enfants.
MAX_PROFILS = 8
TV_RETOUR_H = float(E.get("FOYER_TV_RETOUR_H", "6"))   # sans activité de la TV pendant ce délai, la TV revient à « Parent »
ID_OK = re.compile(r"^[a-z][a-z0-9-]{1,23}$")


def chemin(nom):
    return os.path.join(DOSSIER, nom)


def _ecrire(nom, d):
    os.makedirs(DOSSIER, exist_ok=True)
    tmp = chemin(nom) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin(nom))


def _lire(nom, defaut):
    try:
        with open(chemin(nom), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError):
        return defaut


# ---------------------------------------------------------------- registre
def initialiser():
    """Migration IDEMPOTENTE : crée le registre s'il manque (socle : titulaire, second adulte, Enfants), ajoute un profil du socle absent sans toucher aux
    autres ; ne réécrit rien si tout est déjà là. -> True si le fichier a été écrit."""
    with VERROU:
        d = _lire("profils.json", {})
        if not isinstance(d.get("profils"), list):
            d = {"version": 1, "cree": int(time.time()), "profils": [], "archives": []}
        ids = {p.get("id") for p in d["profils"]} | {p.get("id") for p in d.get("archives") or []}
        ajout = [dict(p, cree=int(time.time())) for p in SOCLE if p["id"] not in ids]
        if not ajout and os.path.exists(chemin("profils.json")):
            return False
        d["profils"] = d["profils"] + ajout
        d.setdefault("archives", [])
        _ecrire("profils.json", d)
        return True


_CACHE = {"t": 0, "d": None}


def registre():
    if time.time() - _CACHE["t"] > 2 or _CACHE["d"] is None:
        d = _lire("profils.json", {})
        if not isinstance(d.get("profils"), list) or not d["profils"]:
            d = {"profils": [dict(p) for p in SOCLE], "archives": []}
        _CACHE.update(t=time.time(), d=d)
    return _CACHE["d"]


_INV = {"t": 0.0, "v": {}, "arch": 0.0}


def invites_actifs():
    """v102-foyer : {id: fiche} des invités vivants (relu toutes les 2 s) ; l'archivage des expirés se fait au plus une fois par minute. Illisible : aucun invité."""
    t = time.time()
    if t - _INV["t"] > 2:
        try:
            if t - _INV["arch"] > 60:
                _INV["arch"] = t
                v102_invites.archiver_expires(DOSSIER, t)
            _INV["v"] = v102_invites.actifs(DOSSIER, t)
        except Exception:
            _INV["v"] = {}
        _INV["t"] = t
    return {k: v for k, v in _INV["v"].items() if v102_invites._vivant(v, t)}       # expiré entre deux relectures : déjà sorti


def profils_invites():
    return [{"id": i, "nom": x.get("nom") or "Invité", "couleur": "ardoise", "enfant": x.get("filtre") == "enfants", "invite": True, "fin": x.get("fin")}
            for i, x in invites_actifs().items()]


def liste():
    return [p for p in registre()["profils"] if p.get("id")] + profils_invites()


def trouver(pid):
    return next((p for p in liste() if p["id"] == pid), None)


def connu(pid):
    return trouver(pid) is not None


def enfant(pid):
    p = trouver(pid)
    return bool(p and p.get("enfant")) or pid == "enfants"


def filtre(pid):
    """Filtre de catalogue d'un profil : « enfants » ou « parent »."""
    return "enfants" if enfant(pid) else "parent"


class _Tous:
    """Ensemble VIVANT des identifiants (remplace les tuples figés ("parent", "enfants") des modules) : `in`, boucle, len."""
    def __init__(self, f=None):
        self.f = f

    def _ids(self):
        return [p["id"] for p in liste() if self.f is None or self.f(p)]

    def __iter__(self):
        return iter(self._ids())

    def __contains__(self, x):
        return x in self._ids()

    def __len__(self):
        return len(self._ids())


TOUS = _Tous()
# goûts (Pour toi) : un calcul par profil adulte, plus « enfants » ; un autre profil marqué enfant partage les suggestions d'« enfants »
GOUTS = _Tous(lambda p: not p.get("invite") and (not p.get("enfant") or p["id"] == "enfants"))      # un invité n'entre jamais dans les goûts


def cle_gouts(pid):
    if str(pid).startswith("inv-"):
        return "enfants" if enfant(pid) else "parent"      # un invité lit les suggestions du titulaire ou d'Enfants, sans jamais avoir les siennes
    return "enfants" if enfant(pid) else (pid if connu(pid) else "parent")


def slug(nom):
    s = unicodedata.normalize("NFD", nom).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:20] or "profil"
    if not s[0].isalpha():
        s = "p-" + s
    ids = {p.get("id") for p in registre()["profils"]} | {p.get("id") for p in registre().get("archives") or []}
    base, n = s, 2
    while s in ids:
        s = "%s-%d" % (base, n)
        n += 1
    return s


def nom_ok(nom):
    nom = re.sub(r"\s+", " ", str(nom or "")).strip()
    if not 1 <= len(nom) <= 20 or re.search(r"[<>\"\\]", nom):
        return None
    return nom


def modifier(c):
    """POST /w/profils : {action: creer|modifier|supprimer, id?, nom?, couleur?, enfant?} -> (code HTTP, réponse)."""
    a = c.get("action")
    c = {k: v for k, v in c.items() if k == "enfant" or isinstance(v, str)}     # valeurs mal typées ignorées (essais de robustesse)
    with VERROU:
        d = json.loads(json.dumps(registre()))
        if a == "creer":
            nom = nom_ok(c.get("nom"))
            if not nom:
                return 400, {"ok": False, "message": "Nom invalide (1 à 20 caractères)."}
            if len(d["profils"]) >= MAX_PROFILS:
                return 409, {"ok": False, "message": "%d profils au plus." % MAX_PROFILS}
            if any(p["nom"].lower() == nom.lower() for p in d["profils"]):
                return 409, {"ok": False, "message": "Un profil porte déjà ce nom."}
            coul = c.get("couleur") if c.get("couleur") in COULEURS else "ardoise"
            p = {"id": slug(nom), "nom": nom, "couleur": coul, "enfant": bool(c.get("enfant")), "cree": int(time.time())}
            d["profils"].append(p)
            _ecrire("profils.json", d)
            _CACHE["t"] = 0
            return 200, {"ok": True, "profil": p, "message": "Profil « %s » créé." % nom}
        p = next((x for x in d["profils"] if x["id"] == c.get("id")), None)
        if not p:
            return 404, {"ok": False, "message": "Profil inconnu."}
        if a == "modifier":
            if "nom" in c:
                nom = nom_ok(c.get("nom"))
                if not nom:
                    return 400, {"ok": False, "message": "Nom invalide (1 à 20 caractères)."}
                if any(x is not p and x["nom"].lower() == nom.lower() for x in d["profils"]):
                    return 409, {"ok": False, "message": "Un profil porte déjà ce nom."}
                p["nom"] = nom
            if "couleur" in c:
                if c["couleur"] not in COULEURS:
                    return 400, {"ok": False, "message": "Couleur inconnue."}
                p["couleur"] = c["couleur"]
            if "enfant" in c:
                if p["id"] in ("parent", "enfants"):
                    return 409, {"ok": False, "message": "Ce réglage est fixe pour « %s »." % p["nom"]}
                p["enfant"] = bool(c["enfant"])
            _ecrire("profils.json", d)
            _CACHE["t"] = 0
            return 200, {"ok": True, "profil": p, "message": "Profil « %s » modifié." % p["nom"]}
        if a == "supprimer":
            if p["id"] in PROTEGES:
                return 409, {"ok": False, "message": "Le profil « %s » ne peut pas être supprimé." % p["nom"]}
            d["profils"] = [x for x in d["profils"] if x is not p]
            d.setdefault("archives", []).append(dict(p, archive=int(time.time())))   # données gardées sous son identifiant (jamais réutilisé)
            _ecrire("profils.json", d)
            _CACHE["t"] = 0
            if tv_etat().get("profil") == p["id"]:
                tv_choisir("parent", "suppression")
            return 200, {"ok": True, "message": "Profil « %s » supprimé ; ses données sont archivées, rien n'est effacé." % p["nom"]}
    return 400, {"ok": False, "message": "Action inconnue."}


# ---------------------------------------------------------------- profil de données de la requête
BOX = tuple(x.strip() for x in E.get("FOYER_BOX_IP", "10.0.0.20").split(",") if x.strip())


def debut_requete(h, filtre_impose=None):
    """Appelé au début de chaque requête : retient l'en-tête X-Profil s'il est cohérent avec le filtre imposé (cookie Enfants).
    Retour de l'agent de la box (24/12) : une requête /api/* venant de la BOX (FOYER_BOX_IP) sans X-Profil prend le profil actif de la TV ;
    si ce profil est enfant, le filtre Enfants est imposé à la requête (api_enfant). Les autres clients de /api/* (scripts de la station)
    restent sur Parent sans X-Profil, comme avant."""
    q = (h.headers.get("X-Profil") or "").strip().lower()[:24]
    api = (getattr(h, "path", "") or "").startswith("/api/") and not (h.path or "").startswith("/api/tv/profil")
    COURANT.invite_perime = False
    if not connu(q):
        COURANT.invite_perime = q.startswith("inv-")      # invité expiré : aucun droit (permis), jamais promu adulte
        q = None
        if api and (getattr(h, "client_address", None) or ("",))[0] in BOX:
            q = tv_vue_cache()["profil"]
    if q and filtre_impose == "enfants" and not enfant(q):
        q = None
    COURANT.qui = q
    COURANT.api_enfant = bool(api and q and enfant(q))


def api_enfant():
    """Requête /api/* d'un profil enfant (X-Profil ou profil actif de la TV pour la box) : le filtre Enfants s'impose."""
    return bool(getattr(COURANT, "api_enfant", False))


_TVC = {"t": 0, "v": None}


def tv_vue_cache():
    if _TVC["v"] is None or time.time() - _TVC["t"] > 5:
        _TVC.update(t=time.time(), v=tv_vue())
    return _TVC["v"]


def donnees(filtre_demande):
    """Profil de données pour un filtre « parent » / « enfants » déjà normalisé par un module.
    Le profil de l'en-tête n'est pris que s'il a le même filtre (un profil adulte ne lit pas avec le filtre Enfants, et inversement)."""
    q = getattr(COURANT, "qui", None)
    if q and filtre(q) == ("enfants" if filtre_demande == "enfants" else "parent"):
        return q
    return "enfants" if filtre_demande == "enfants" else (filtre_demande if connu(filtre_demande) else "parent")


def qui():
    return getattr(COURANT, "qui", None)


# ---------------------------------------------------------------- profil actif de la TV
def tv_etat():
    return _lire("tv.json", {})


def historique():
    out = []
    try:
        with open(chemin("tv-historique.jsonl"), encoding="utf-8") as f:
            for l in f:
                try:
                    x = json.loads(l)
                except ValueError:
                    continue
                if isinstance(x, dict) and x.get("t") and x.get("profil"):
                    out.append(x)
    except OSError:
        pass
    return sorted(out, key=lambda x: x["t"])


def tv_reponse():
    """Réponse de GET et de POST : LA MÊME (contrat de la box). 02/01/2027 : le POST n'avait pas la liste des profils, la TV croyait le choix refusé."""
    return dict(tv_vue(), ok=True, profils=[{"id": p["id"], "nom": p["nom"], "teinte": COULEURS.get(p.get("couleur"), "#4A5A6E"), "enfant": enfant(p["id"]),
                                             "photo": p.get("photo") or ""} for p in liste()])


def tv_choisir(pid, par="pwa", t=None):
    """Pose le profil actif de la TV. -> (code HTTP, réponse)."""
    if not connu(pid):
        return 404, {"ok": False, "message": "Profil inconnu.", "profils": [p["id"] for p in liste()]}
    par = re.sub(r"[^a-z0-9-]", "", str(par or "pwa").lower())[:20] or "pwa"
    t = int(t or time.time())
    with VERROU:
        avant = tv_etat()
        _TVC["v"] = None
        _ecrire("tv.json", {"profil": pid, "depuis": t, "par": par})
        os.makedirs(DOSSIER, exist_ok=True)
        with open(chemin("tv-historique.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": t, "profil": pid, "par": par, "avant": avant.get("profil")}, ensure_ascii=False) + "\n")
    return 200, tv_reponse()


def actif_a(t, changements, seances, retour_s=None):
    """[pur] Profil de la TV à l'instant t. changements : [{t, profil}] triés ; seances : [(debut, fin)] triées (journal de visionnage).
    Règle : le dernier profil choisi avant t reste actif tant que la TV n'est pas restée inactive plus de TV_RETOUR_H heures
    (l'inactivité se mesure depuis le choix ou depuis la fin de la dernière séance) ; ensuite, ou si personne n'a jamais choisi : « parent »."""
    R = (TV_RETOUR_H * 3600) if retour_s is None else retour_s
    c = None
    for x in changements:
        if x["t"] <= t:
            c = x
        else:
            break
    if not c:
        return "parent", True          # personne n'a encore choisi : règle par défaut (retour_auto vrai, contrat § 3.3)
    prec = c["t"]
    for deb, fin in seances:
        if deb < c["t"]:
            continue
        if deb >= t:
            break
        if deb - prec > R:
            return "parent", True
        prec = max(prec, fin or deb)
    if t - prec > R and t > prec:
        # une séance commencée avant t et pas encore finie à t compte comme activité
        return "parent", True
    return c["profil"], False


_J = {"t": 0, "v": []}


def journal():
    """Séances de la TV (journal de visionnage, lu par retro.journal : séances « ZZ Essai » et profils Kodi « enfant… » exclus), 30 s en cache."""
    if time.time() - _J["t"] > 30:
        try:
            import retro
            v = retro.journal()
        except Exception:
            v = []
        _J.update(t=time.time(), v=v)
    return _J["v"]


def _seances():
    return sorted((x["debut"], x.get("fin") or x["debut"]) for x in journal() if x.get("debut"))


# ---------------------------------------------------------------- règles d'attribution (pwa-suite-20261224, reprise 24/12 après-midi)
# data/profils/regles.json : {"regles": [{"genre": "tv", "tmdb": 90001, "titre": "Série exemple", "de": "parent", "vers": "<profil>",
#                                          "pose": <epoch>, "futur": true}]}
# Une séance de ce titre attribuée PAR DÉFAUT à « de » (personne n'avait choisi sur la TV, ou fenêtre de la box fermée seule « box-auto »)
# revient à « vers » ; avec futur=false, seulement les séances commencées avant « pose ». Un choix explicite sur la TV l'emporte toujours.
# Le relevé Kodi (part reconstituée) et l'état « vu » de Kodi pour ce titre suivent aussi la règle. Le journal brut n'est jamais réécrit.
_RG = {"m": None, "v": []}


def regles():
    try:
        m = os.path.getmtime(chemin("regles.json"))
    except OSError:
        return []
    if _RG["m"] != m:
        d = _lire("regles.json", {})
        _RG.update(m=m, v=[r for r in (d.get("regles") or []) if isinstance(r, dict) and r.get("genre") in ("movie", "tv") and r.get("vers")])
    return _RG["v"]


def regle_pour(genre, tmdb, R=None):
    try:
        t = int(tmdb or 0)
    except (TypeError, ValueError):
        return None
    for r in (regles() if R is None else R):
        if r.get("genre") == genre and int(r.get("tmdb") or 0) == t:
            return r
    return None


def proprietaire_defaut(genre, tmdb, R=None):
    """À qui revient ce qui n'a pas de séance attribuée (relevé Kodi, état vu de Kodi) : « vers » d'une règle venant de parent, sinon parent."""
    r = regle_pour(genre, tmdb, R)
    return r["vers"] if r and r.get("de", "parent") == "parent" else "parent"


def _par_defaut_a(t, ch):
    """Le dernier choix avant t est-il « par défaut » (fenêtre de la box fermée seule) ?"""
    c = None
    for x in ch:
        if x["t"] <= t:
            c = x
        else:
            break
    return bool(c and c.get("par") == "box-auto")


def attribuer_journal(J=None, changements=None, R=None):
    """[pur si J, changements et R sont donnés] -> liste des séances avec x["qui"] (profil attribué au début de la séance), règles comprises."""
    J = journal() if J is None else J
    ch = historique() if changements is None else changements
    R = regles() if R is None else R
    se = sorted((x["debut"], x.get("fin") or x["debut"]) for x in J if x.get("debut"))
    out = []
    for x in J:
        if not x.get("debut"):
            continue
        pid, defaut = actif_a(x["debut"], ch, se)
        if R and (defaut or _par_defaut_a(x["debut"], ch)):
            g, t = ("movie", x.get("tmdb")) if x.get("type") == "movie" else ("tv", x.get("tmdb_serie")) if x.get("type") == "episode" else (None, None)
            r = regle_pour(g, t, R) if g else None
            if r and pid == r.get("de", "parent") and (r.get("futur") or x["debut"] < (r.get("pose") or 0)):
                pid = r["vers"]
        out.append(dict(x, qui=pid))
    return out


def proprietaires(J=None, changements=None):
    """{("movie", tmdb) | ("tv", tmdb_serie): profil de la DERNIÈRE séance} : à qui appartient une reprise de la TV."""
    out = {}
    for x in sorted(attribuer_journal(J, changements), key=lambda x: x["debut"]):
        if x.get("type") == "movie" and x.get("tmdb"):
            out[("movie", int(x["tmdb"]))] = x["qui"]
        elif x.get("type") == "episode" and x.get("tmdb_serie"):
            out[("tv", int(x["tmdb_serie"]))] = x["qui"]
    return out


def reprise_visible(genre, tmdb, pid, props):
    """Une reprise de la TV est-elle montrée au profil pid ? Titre sans séance mesurée (historique d'avant) : à « parent »
    (et au filtre Enfants, comme avant). Sinon : au profil de la dernière séance."""
    q = props.get((genre, int(tmdb or 0)))
    if q is None:
        p = proprietaire_defaut(genre, tmdb)
        return pid == p or (p == "parent" and pid == "enfants")
    return q == pid


# ---------------------------------------------------------------- vus par profil (autre que Parent)
def marques(pid):
    return _lire("vus-%s.json" % pid, {})


def marquer(pid, genre, tmdb, portee, action, saison=None, episode=None, episodes=None):
    """Vu / non vu pour un profil autre que « parent » : rangé ici (data/profils/vus-<id>.json), JAMAIS envoyé à la box.
    episodes : [(s, e)] de la série (pour les portées saison / série)."""
    if not ID_OK.match(pid or "") or pid == "parent":
        raise ValueError("profil")
    if pid.startswith("inv-"):
        return          # v102-foyer : le geste d'un invité n'est gardé nulle part (il n'influence rien)
    with VERROU:
        m = marques(pid)
        val = "vu" if action == "vu" else "nonvu"
        if genre == "movie":
            m["movie:%d" % int(tmdb)] = val
        else:
            cibles = [(saison, episode)] if portee == "episode" else [(s, e) for s, e in (episodes or []) if portee == "serie" or s == saison]
            for s, e in cibles:
                m["tv:%d:%d:%d" % (int(tmdb), int(s), int(e))] = val
        _ecrire("vus-%s.json" % pid, m)


def vus_profil(pid, J=None, changements=None):
    """{cle: "vu"|("encours", pct)} d'après les séances de la TV attribuées à pid, puis ses marques (qui l'emportent)."""
    out = {}
    for x in sorted(attribuer_journal(J, changements), key=lambda x: x["debut"]):
        if x["qui"] != pid:
            continue
        if x.get("type") == "movie" and x.get("tmdb"):
            k = "movie:%d" % int(x["tmdb"])
        elif x.get("type") == "episode" and x.get("tmdb_serie") and x.get("s") is not None and x.get("e") is not None:
            k = "tv:%d:%d:%d" % (int(x["tmdb_serie"]), int(x["s"]), int(x["e"]))
        else:
            continue
        if x.get("termine"):
            out[k] = "vu"
        elif out.get(k) != "vu" and x.get("duree"):
            out[k] = ("encours", max(1, min(99, int(100 * (x.get("pos_fin") or 0) / x["duree"]))))
    if J is None:
        for k, v in marques(pid).items():
            out[k] = v if v == "vu" else None
    return {k: v for k, v in out.items() if v}


def tv_vue(maintenant=None):
    t = int(maintenant or time.time())
    e = tv_etat()
    pid, retour = actif_a(t, historique(), _seances())
    if not connu(pid):
        pid, retour = "parent", True
    p = trouver(pid) or {"id": "parent", "nom": "Parent"}
    return {"profil": pid, "nom": p.get("nom"), "enfant": enfant(pid), "choisi": e.get("profil"), "depuis": e.get("depuis"), "par": e.get("par"),
            "retour_auto": retour, "par_defaut": bool(retour or e.get("par") == "box-auto"), "retour_h": TV_RETOUR_H}


def attribuer(seance_debut, changements=None, seances=None):
    """Profil auquel revient une séance de la TV commencée à seance_debut (avant tout choix : « parent »)."""
    return actif_a(seance_debut, historique() if changements is None else changements, _seances() if seances is None else seances)[0]


# ---------------------------------------------------------------- « demandé par »
def noter_demande(genre, tmdb, pid, titre="", sorte="demander"):
    """sorte : « demander » ou « prevenir » (Me prévenir, noté par profil, distinct de Ma liste : bilan-profils-20261224 § 7.4)."""
    try:
        os.makedirs(DOSSIER, exist_ok=True)
        with open(chemin("demandes-par.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time()), "type": genre, "tmdb": int(tmdb), "profil": pid, "titre": str(titre)[:120], "sorte": sorte}, ensure_ascii=False) + "\n")
    except (OSError, TypeError, ValueError):
        pass


def prevenir_par():
    """-> {profil: [{"type", "tmdb", "titre", "t"}]} : les « Me prévenir » de chaque profil (le dernier par titre)."""
    out = {}
    try:
        with open(chemin("demandes-par.jsonl"), encoding="utf-8") as f:
            for l in f:
                try:
                    x = json.loads(l)
                    if x.get("sorte") == "prevenir":
                        out.setdefault(x["profil"], {})[(x["type"], int(x["tmdb"]))] = {"type": x["type"], "tmdb": int(x["tmdb"]), "titre": x.get("titre", ""), "t": x.get("t")}
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return {k: sorted(v.values(), key=lambda y: -(y.get("t") or 0)) for k, v in out.items()}


def semaine(cle=None):
    """Temps regardé par profil sur une semaine ISO (« 2026-W52 » ; défaut : la semaine en cours) : {profil: {minutes, episodes, films}}.
    Mesuré + reconstitué, comme le Bilan (« Ta semaine » du dimanche, bilan-profils-20261224 § 7.5)."""
    import datetime
    import retro
    if not cle:
        y, w, _ = datetime.date.today().isocalendar()
        cle = "%d-W%02d" % (y, w)
    m = re.fullmatch(r"(\d{4})-W(\d{2})", cle or "")
    if not m:
        raise ValueError("semaine")
    y, w = int(m.group(1)), int(m.group(2))
    out = {}
    for e in retro.evenements()[0]:
        iy, iw, _ = e["date"].isocalendar()
        if (iy, iw) != (y, w) or e.get("marque"):       # un marquage n'est pas une séance (contrat « vus »)
            continue
        q = e.get("qui") or "parent"
        c = out.setdefault(q, {"minutes": 0, "episodes": 0, "films": 0})
        c["minutes"] += round(e["min"])
        c["episodes"] += 1 if e["type"] == "episode" and e.get("compte", True) else 0
        c["films"] += 1 if e["type"] == "movie" and e.get("compte", True) else 0
    return {"semaine": cle, "profils": out}


def demandes_par():
    """-> {(type, tmdb): profil} (la dernière demande l'emporte)."""
    out = {}
    try:
        with open(chemin("demandes-par.jsonl"), encoding="utf-8") as f:
            for l in f:
                try:
                    x = json.loads(l)
                    out[(x["type"], int(x["tmdb"]))] = x["profil"]
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return out


def suivis(h, sem=None):
    """Pour chaque profil adulte : séries en cours (séances de la TV qui lui sont attribuées, 45 derniers jours), Ma liste, « Me prévenir »,
    demandes (avec l'identifiant du demandeur), temps de la semaine. Une seule lecture pour le bilan du matin."""
    import sys as _s
    srv, portail = _s.modules.get(type(h).__module__), _s.modules.get("portail")
    par = demandes_par()
    try:
        dem = [{"type": d.get("type"), "tmdb": d.get("tmdb"), "titre": d.get("titre"), "etat": d.get("etat"), "code": d.get("code"),
                "par_id": par.get((d.get("type"), int(d.get("tmdb") or 0)))} for d in (srv.demandes() if srv and hasattr(srv, "demandes") else [])]
    except Exception:
        dem = []
    prev = prevenir_par()
    limite = time.time() - 45 * 86400
    out = {}
    J = attribuer_journal()
    for p in liste():
        pid = p["id"]
        if enfant(pid):
            continue
        en_cours = {}
        for x in sorted(J, key=lambda x: x["debut"]):
            ts = x.get("tmdb_serie") or x.get("tmdb")      # séance d'épisode : « tmdb » est celui de la série
            if x.get("qui") == pid and x.get("type") == "episode" and str(ts or "").isdigit() and x["debut"] >= limite:
                en_cours[int(ts)] = {"tmdb": int(ts), "titre": x.get("serie"), "s": x.get("s"), "e": x.get("e"),
                                                  "termine": bool(x.get("termine")), "le": x["debut"]}
        liste_p = []
        if portail and hasattr(portail, "ma_liste"):
            avant = getattr(COURANT, "qui", None)
            try:
                COURANT.qui = pid
                liste_p = [{"type": c.get("type"), "tmdb": c.get("tmdb"), "titre": c.get("titre")} for c in (portail.ma_liste("parent") or {}).get("items", [])]
            except Exception:
                liste_p = []
            finally:
                COURANT.qui = avant
        out[pid] = {"nom": p["nom"], "series_en_cours": sorted(en_cours.values(), key=lambda y: -y["le"]), "ma_liste": liste_p,
                    "me_prevenir": prev.get(pid, []), "demandes": [d for d in dem if d["par_id"] == pid],
                    "semaine": (sem or {}).get("profils", {}).get(pid, {"minutes": 0, "episodes": 0, "films": 0})}
    return {"ok": True, "profils": out, "demandes_sans_demandeur": [d for d in dem if not d["par_id"]], "semaine": (sem or {}).get("semaine")}


def vue_publique():
    r = registre()
    return {"profils": [{"id": p["id"], "nom": p["nom"], "couleur": p.get("couleur", "ardoise"), "teinte": COULEURS.get(p.get("couleur"), COULEURS["ardoise"]),
                         "photo": p.get("photo") or "", "enfant": enfant(p["id"]), "supprimable": p["id"] not in PROTEGES and not p.get("invite"),
                         "invite": bool(p.get("invite")), "fin": p.get("fin")} for p in liste()],
            "couleurs": COULEURS, "tv": tv_vue(), "archives": len(r.get("archives") or [])}


# ---------------------------------------------------------------- routes
def route(h, meth, chemin_):
    """/w/profils (GET, POST) ; /w/tv/profil et /api/tv/profil (GET, POST). -> True si traité."""
    if chemin_ in ("/w/profils", "/w/profils/photo"):
        if not h.exiger_web():
            return True
        import photos_profil      # 02/01/2027 : photo de profil
        if meth == "GET" and chemin_ == "/w/profils/photo":
            return photos_profil.route(sys.modules[__name__], h, "GET")
        if meth == "GET":
            h.envoyer(200, vue_publique())
            return True
        if not _post_ok(h, strict=True):
            return True
        if h.profil_impose() == "enfants" or enfant(qui() or "") or not _permis(h, "regler"):
            h.envoyer(403, {"ok": False, "message": "Les profils se gèrent depuis un profil adulte."})
            return True
        if chemin_ == "/w/profils/photo":
            return photos_profil.route(sys.modules[__name__], h, "POST")
        code, r = modifier(h.corps_json() or {})
        h.envoyer(code, r)
        return True
    if chemin_ == "/w/foyer/invites":      # v102-foyer : invités temporaires (adultes seulement)
        if not h.exiger_web():
            return True
        if h.profil_impose() == "enfants" or enfant(qui() or "") or not _permis(h, "regler"):
            h.envoyer(403, {"ok": False, "message": "Les invités se gèrent depuis un profil adulte."})
            return True
        if meth == "GET":
            t = time.time()
            h.envoyer(200, {"ok": True, "invites": [{"id": i, "nom": x.get("nom"), "fin": x.get("fin"), "reste_s": max(0, int(x["fin"] - t)), "filtre": x.get("filtre")}
                                                  for i, x in invites_actifs().items()], "durees_h": list(_fv().DUREES_H)})
            return True
        if not _post_ok(h, strict=True):
            return True
        code, r = _fv().creer_invite(h.corps_json() or {})
        _INV["t"] = 0.0
        h.envoyer(code, r)
        return True
    if chemin_ in ("/w/foyer/suivis", "/w/foyer/semaine") and meth == "GET":   # bilan-profils-20261224 § 7.2 et 7.5 (lecture seule)
        if not h.exiger_web():
            return True
        if h.profil_impose() == "enfants":
            h.envoyer(403, {"ok": False, "message": "Réservé aux profils adultes."})
            return True
        import urllib.parse as _u
        q = dict(_u.parse_qsl(_u.urlsplit(h.path).query))
        try:
            sem = semaine(q.get("semaine"))
        except ValueError:
            h.envoyer(400, {"ok": False, "message": "semaine attendue : AAAA-Wnn"})
            return True
        if chemin_ == "/w/foyer/semaine":
            h.envoyer(200, dict(sem, ok=True))
            return True
        h.envoyer(200, suivis(h, sem))
        return True
    if chemin_ in ("/w/tv/profil", "/api/tv/profil"):
        if not h.exiger_web():      # même règle que la page : sans identifiant depuis le réseau de la maison (box comprise)
            return True
        if meth == "GET":
            h.envoyer(200, tv_reponse())
            return True
        if not _post_ok(h, strict=chemin_ == "/w/tv/profil"):
            return True
        c = h.corps_json() or {}
        if chemin_ == "/w/tv/profil" and ((qui() or "") in invites_actifs() or getattr(COURANT, "invite_perime", False)) and not _permis(h, "regler"):      # v102-foyer : un invité ne change pas le profil de la TV (Enfants et la box : comme avant)
            h.envoyer(403, {"ok": False, "message": "Le profil de la TV se change depuis un profil adulte."})
            return True
        if (h.profil_impose() == "enfants" or enfant(qui() or "")) and connu(str(c.get("profil") or "")) and not enfant(str(c.get("profil"))):
            # revue-code 29/12 (constat 11) : même règle que /w/profils ; depuis le profil Enfants, la TV ne repasse pas sur un adulte
            h.envoyer(403, {"ok": False, "message": "Le profil de la TV se change depuis un profil adulte."})
            return True
        code, r = tv_choisir(str(c.get("profil") or ""), c.get("par") or ("box" if chemin_.startswith("/api/") else "pwa"))
        h.envoyer(code, r)
        return True
    return False


def _fv():
    import v102_foyer
    return v102_foyer


def _permis(h, action):
    try:
        return _fv().permis(h, action)
    except Exception:
        return False


def _post_ok(h, strict):
    """Écriture : corps JSON obligatoire (un formulaire d'un autre site ne peut pas en envoyer sans pré-vérification) ; pour /w/*, en plus,
    X-Requested-With: demandes et Origin sur liste blanche (mêmes règles que les autres écritures de la page)."""
    if "json" not in (h.headers.get("Content-Type") or ""):
        h.envoyer(415, {"ok": False, "erreur": "corps JSON attendu (Content-Type: application/json)"})
        return False
    if not h.origine_ok() or (strict and h.headers.get("X-Requested-With") != "demandes"):
        h.envoyer(403, {"ok": False, "message": "requête refusée"})
        return False
    return True
