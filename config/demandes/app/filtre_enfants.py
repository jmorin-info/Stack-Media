# -*- coding: utf-8 -*-
"""filtre_enfants : filtre COMMUN du profil Enfants, posé à la sortie de toute réponse JSON d'un GET /w/* (pwa-suite-20261224, lot Cohérence ; stdlib seule).
Avant, chaque module filtrait (ou oubliait : /w/demandes, /w/medias/index, /w/serie/saisons, /w/foyer/semaine, /w/intel/journal). Une seule règle :
  1. liste d'exclusion manuelle (portail.exclu) : jamais ;
  2. titre de la médiathèque : sans la marque « enfants » de sa fiche (fonctions/fiches/index.json), jamais ; avec elle, la règle 3 s'applique aussi
     (parcours-20261227 : la marque suit les genres de Radarr/Sonarr, la fiche ceux de TMDb ; 3 titres sur 302 étaient proposés puis refusés) ;
  3. titre d'ailleurs : règles de la fiche (options.ok_enfants_complet), gardées en mémoire ; dans le doute, retiré.
garde(h, chemin)  : une demande SUR un titre refusé (?type=&tmdb=) s'arrête avant le module.
filtrer(h, corps) : les titres refusés sont retirés des listes, des tables et des champs. Rien n'est écrit."""
import re, sys, threading, time, urllib.parse

import accueil

MESSAGE = "Ce titre n'est pas dans le profil Enfants."
GENRES = {"movie": "movie", "film": "movie", "films": "movie", "tv": "tv", "serie": "tv", "series": "tv", "show": "tv", "episode": "tv", "saison": "tv", "season": "tv"}
CLE = re.compile(r"(movie|film|tv|serie)[-:|]([1-9]\d{0,8})(?![\d])")
VIDES = {"/w/foyer/semaine": {"ok": True, "semaine": "", "profils": {}}, "/w/foyer/suivis": {"ok": True, "profils": {}}, "/w/intel/journal": {"ok": True, "lignes": []},
         "/w/sante": {"ok": True, "pret": False, "lignes": []},
         "/w/chaine": {"ok": True, "etapes": []},      # chaine-page-20261228 : même règle que /w/sante (l'onglet Bilan n'existe pas pour les enfants)
         "/w/mobile/diagnostic": {"ok": True, "derniers": [], "dernier_echec": None, "bilan_24h": {}},      # pwa-verif-20261226 : titres sans numéro, non filtrables
         "/w/mes-disques": {"ok": False, "refuse": True, "message": "Cet écran est réservé aux adultes."},      # lot « Mes disques » : la route refuse aussi elle-même
         "/w/retour": {"ok": False, "disponible": False}, "/w/a-choisir": {"ok": False, "films": [], "message": "Réservé aux profils adultes."},
         "/w/ensemble": {"ok": False, "message": "Réservé aux profils adultes."}}
# type absent : ces routes ne parlent que d'une série, ou que d'un film
SEUL = {"/w/serie/saisons": "tv", "/w/serie/episodes": "tv", "/w/serie/fr": "tv", "/w/serie/prochains": "tv", "/w/mobile/saison": "tv", "/w/meme-saga": "movie"}
_MEMO, _V, _IDX = {}, threading.Lock(), {"src": None, "v": {}}


def actif(h):
    """Vrai si la réponse part vers un profil enfant (cookie, identifiant, en-tête X-Profil ou ?profil=)."""
    try:
        if h.profil_impose() == "enfants":
            return True
        f = sys.modules.get("foyer")
        if f and getattr(f.COURANT, "invite_perime", False):
            return True          # v102-foyer : invité expiré, en attente ou inconnu : le filtre Enfants reste imposé
        p = f.qui() if f else None
        if p and f.enfant(p):
            return True
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).get("profil", [""])[0]
        return q == "enfants" or bool(f and q and f.connu(q) and f.enfant(q))
    except Exception:
        return True


def _marques():
    d = accueil.lire("fiches/index.json")
    with _V:
        if _IDX["src"] is not d:
            v = {}
            for x in accueil.index_titres():
                m = CLE.fullmatch(str(x.get("cle") or ""))
                if m:
                    v[(GENRES[m.group(1)], int(m.group(2)))] = x.get("enfants") is True
            _IDX.update(src=d, v=v)
        return _IDX["v"]


def _regle(genre, tmdb):
    """Règle de la fiche -> True si le titre est refusé."""
    o = sys.modules.get("options")
    return not (o.ok_enfants_complet(genre, tmdb) if o else sys.modules["portail"].ok_enfants(genre, tmdb))


# Titres marqués « enfants » : verdicts calculés par UN fil à part, tous ensemble. Une réponse n'attend jamais Ombi titre par titre : au plus ATTENTE
# secondes en tout au premier passage. Verdict inconnu ou en échec : refusé. Un verdict périmé sert encore pendant qu'il est refait.
OK_TTL, REFUS_TTL, ATTENTE = 6 * 3600, 600, 1.5
_ENF, _FILE, _COND, _FIL = {}, {}, threading.Condition(), {"vivant": False, "debut": 0.0}
_AGE = {"sig": None}


def _travail():
    while True:
        with _COND:
            if not _FILE:
                _FIL["vivant"] = False
                _COND.notify_all()
                return
            k = next(iter(_FILE))
        try:
            r = _regle(*k)
        except Exception:
            r = True
        with _COND:
            _ENF[k] = (time.time(), r)
            _FILE.pop(k, None)
            _COND.notify_all()


def _verdict(k, marques, attendre=True):
    t = time.time()
    with _COND:
        c = _ENF.get(k)
        if c and t - c[0] <= (REFUS_TTL if c[1] else OK_TTL):
            return c[1]
        for x, m in marques.items():      # le même passage prépare tous les titres marqués
            e = _ENF.get(x)
            if m and (not e or t - e[0] > (REFUS_TTL if e[1] else OK_TTL)):
                _FILE[x] = 1
        if not _FIL["vivant"]:
            _FIL.update(vivant=True, debut=time.monotonic())
            threading.Thread(target=_travail, daemon=True, name="filtre-enfants").start()
        if c or not attendre:
            return c[1] if c else True
        _COND.wait_for(lambda: k in _ENF or not _FIL["vivant"], max(0.0, _FIL["debut"] + ATTENTE - time.monotonic()))
        c = _ENF.get(k)
        return c[1] if c else True


def prechauffer():
    """Une fois par démarrage, à la première réponse d'un adulte : les verdicts se préparent à part ; cette réponse n'attend rien."""
    if _FIL.get("prechauffe"):
        return
    _FIL["prechauffe"] = True

    def f():
        try:
            M = _marques()
            k = next((x for x, m in M.items() if m), None)
            if k:
                _verdict(k, M, False)
        except Exception as e:
            print("filtre_enfants (préparation) : %s" % type(e).__name__, flush=True)
    threading.Thread(target=f, daemon=True, name="filtre-enfants-debut").start()


def _age_sync():
    """v102-foyer : la limite d'âge des séries vient d'un relevé ; quand il apparaît, vieillit ou se renouvelle, les verdicts gardés en mémoire
    (dont un refus « non mesuré ») sont vidés, pour ne pas garder un refus périmé 10 min à 6 h."""
    if time.time() - _AGE.get("t", 0) < 5:
        return
    _AGE["t"] = time.time()
    try:
        import v102_foyer
        s = v102_foyer.signature_age()
    except Exception:
        return
    avant, _AGE["sig"] = _AGE["sig"], s
    if avant is not None and avant != s:         # première observation : rien de périmé à vider
        with _V:
            _MEMO.clear()
        with _COND:
            _ENF.clear()


def refuse(genre, tmdb, *titres, attendre=True):
    """attendre=False : écran d'un adulte (« Ce soir », groupe avec les enfants) : jamais d'attente, un verdict inconnu vaut refus."""
    P = sys.modules.get("portail")
    if genre == "tv":
        _age_sync()
    if not P or P.exclu(genre, tmdb, *[t for t in titres if isinstance(t, str)]):
        return True
    M = _marques()
    m = M.get((genre, tmdb))
    if m is not None:
        return not m or _verdict((genre, tmdb), M, attendre)
    k, c = (genre, tmdb), _MEMO.get((genre, tmdb))
    if c and time.time() - c[0] < 21600:
        return c[1]
    try:
        r = _regle(genre, tmdb)
    except Exception:
        return True
    if len(_MEMO) > 4000:
        _MEMO.clear()
    _MEMO[k] = (time.time(), r)
    return r


def _nombre(x):
    if isinstance(x, bool):
        return 0
    if isinstance(x, int):
        return x if 0 < x < 10 ** 9 else 0
    return int(x) if isinstance(x, str) and re.fullmatch(r"[1-9]\d{0,8}", x) else 0


def identite(x, defaut=None):
    """(genre, tmdb) du titre que décrit ce dictionnaire ; (genre, 0) si c'est un titre sans numéro ; None si ce n'est pas un titre."""
    for c in ("cle", "id", "key"):
        m = CLE.match(x[c]) if isinstance(x.get(c), str) else None
        if m:
            return GENRES[m.group(1)], int(m.group(2))
    g = next((GENRES[x[c].lower()] for c in ("type", "genre", "media_type", "sorte") if isinstance(x.get(c), str) and x[c].lower() in GENRES), None)
    for c in ("tmdb_serie", "serie_tmdb"):
        if _nombre(x.get(c)):
            return "tv", _nombre(x[c])
    t = _nombre(x.get("tmdb")) or _nombre(x.get("tmdbId"))
    if t:
        return g or defaut or ("tv" if x.get("saison") is not None or x.get("saisons") is not None else "movie"), t
    if g and isinstance(x.get("titre"), str) and x["titre"].strip() and ("tmdb" in x or "tmdbId" in x):
        return g, 0
    return None


def _mauvais(x, defaut=None):
    if isinstance(x, str):
        m = CLE.fullmatch(x)
        return bool(m) and refuse(GENRES[m.group(1)], int(m.group(2)))
    if not isinstance(x, dict):
        return False
    i = identite(x, defaut)
    return bool(i) and (not i[1] or refuse(i[0], i[1], x.get("titre"), x.get("titre_orig")))


def nettoyer(x, defaut=None, n=0):
    if n > 14:
        return None
    if isinstance(x, list):
        return [nettoyer(y, defaut, n + 1) for y in x if not _mauvais(y, defaut)]
    if isinstance(x, dict):
        r = {}
        for k, y in x.items():
            if isinstance(k, str) and CLE.match(k) and _mauvais(CLE.match(k).group(0)):
                continue
            if k == "ranger_force":  # bouton-ranger-20270102 : décision du propriétaire seulement
                continue
            if k == "trident":      # trident-textes-20261229 : jamais pour le profil Enfants (fusion avec la copie du Trident : affaire d'adultes)
                continue
            r[k] = None if isinstance(y, dict) and _mauvais(y, defaut) else nettoyer(y, defaut, n + 1)
        return r
    return x


MESSAGE_SERIES = "Les séries sont en pause pour l'instant : le contrôle de l'âge n'est pas à jour. Demande à un adulte."


def _refus(genre, tmdb):
    m = MESSAGE
    try:      # v102-foyer : si TOUTES les séries sont refusées faute de relevé des âges, le dire clairement
        import v102_foyer
        if genre == "tv" and v102_foyer.etat_source() == "cassee":
            m = MESSAGE_SERIES
    except Exception:
        pass
    return {"ok": False, "refuse": True, "type": genre, "tmdb": tmdb, "erreur": m, "message": m}


def garde(h, chemin):
    """Avant tout module : -> True si la demande portait sur un titre refusé (réponse envoyée)."""
    if not chemin.startswith("/w/"):
        return False
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}
    t, g = _nombre(q.get("tmdb")), GENRES.get((q.get("type") or q.get("genre") or "").lower()) or SEUL.get(chemin)
    if not t or not actif(h) or not (refuse(g, t) if g else refuse("movie", t) and refuse("tv", t)):
        return False
    if h.exiger_web():
        h.envoyer(200, _refus(g or "movie", t))
    return True


def filtrer(h, corps):
    chemin = h.path.split("?")[0]
    if not chemin.startswith("/w/") or not isinstance(corps, (dict, list)):
        return corps
    if chemin in ("/w/sante", "/w/chaine") and not actif(h):      # v102-foyer : permissions.autorise « voir_sante » (un invité ne voit pas le bilan)
        try:
            import v102_foyer
            if not v102_foyer.permis(h, "voir_sante"):
                return VIDES[chemin]
        except Exception:
            pass
    if not actif(h):
        prechauffer()
        return corps
    if chemin in VIDES:
        return VIDES[chemin]
    if isinstance(corps, dict) and corps.get("refuse") is True:
        return corps
    d = SEUL.get(chemin)
    if _mauvais(corps, d):
        i = identite(corps, d)
        return _refus(*i)
    return nettoyer(corps, d)
