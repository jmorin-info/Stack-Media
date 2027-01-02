# -*- coding: utf-8 -*-
"""heures_enfants : heures permises et minuterie douce du profil Enfants (vague 2, idée C, 26/12/2026 ; stdlib seule).
Décision ferme de jmorin : JAMAIS de code ni de mot de passe. C'est un RAPPEL visible, pas un verrou : la page Enfants affiche
« C'est fini pour aujourd'hui » à la place des boutons Lire, et les routes de lecture de la page refusent poliment (réponse en mots).
Rien n'est envoyé à la box : aucune commande d'arrêt, aucun changement de profil ; la télécommande de la box reste utilisable.
  GET  /w/enfants/heures -> {ok, permis, raison ""|"tot"|"tard"|"fini", titre, message, bascule (époque du prochain changement, ou 0),
                             plage {actif, debut "HH:MM", fin "HH:MM"}, encore {actif, fini, dernier}, adulte}
  POST /w/enfants/heures (profil adulte) {action: plage, actif, debut, fin} | {action: encore} | {action: rendre}
Données : /data/profils/enfants-heures.json (un seul fichier, écrit en entier). Simulé (rien d'écrit) sous l'en-tête X-Essai-Navigateur.
« Encore un épisode puis c'est fini » : si une lecture Enfants a été lancée depuis la page il y a moins de EN_COURS_S, c'est l'épisode en cours :
il est le dernier (c'est fini tout de suite à l'écran, la télé continue de le lire) ; sinon la prochaine lecture lancée sera la dernière.
Le « fini » vaut jusqu'au lendemain matin (début de la plage, ou minuit sans plage) ; « Lui rendre la télé » l'annule.
Finitions du 26/12 (lecture lancée HORS de la page : télécommande, menus de la box) : l'état de lecture que la station relève DÉJÀ est relu,
sans aucune requête vers la box : visionnage/etat.json (journal de visionnage, chaque minute : séance ouverte, profil de la box) et, en
complément, le dernier état de la box gardé en mémoire par tv.py (rempli quand la page affiche la télécommande ; jamais appelé d'ici).
Une séance du profil Enfants ouverte au moment de « Encore un épisode » est l'épisode en cours (dernier) ; une séance Enfants vue APRÈS,
alors que « le prochain lancé » était attendu, est ce dernier épisode : le « fini » est noté (rien n'est écrit sous X-Essai-Navigateur)."""
import datetime, json, os, re, sys, threading, time

E = os.environ
FICHIER = os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "profils", "enfants-heures.json")
VERROU = threading.RLock()
EN_COURS_S = 45 * 60                 # une lecture lancée il y a moins de 45 min est « l'épisode en cours »
DEFAUT = {"plage": {"actif": False, "debut": "08:00", "fin": "20:00"}, "encore": None, "lectures": []}
HM = re.compile(r"^([01]\d|2[0-3]):([03]0)$")
ROUTE = "/w/enfants/heures"
VISIONNAGE = E.get("VISIONNAGE_ETAT", os.path.join(os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db")), "visionnage", "etat.json"))
SEANCE_FRAICHE_S = 6 * 60            # relevé de la station plus vieux : la séance n'est plus « en cours » (trou de 5 min du journal + marge)


def _min(hm):
    m = HM.match(hm or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def heure_txt(hm):
    """« 08:00 » -> « 8 h » ; « 20:30 » -> « 20 h 30 »."""
    m = _min(hm)
    return "" if m is None else ("%d h" % (m // 60)) if m % 60 == 0 else "%d h %02d" % (m // 60, m % 60)


def _propre(d):
    d = d if isinstance(d, dict) else {}
    p = d.get("plage") if isinstance(d.get("plage"), dict) else {}
    deb, fin = (p.get("debut") if _min(p.get("debut")) is not None else "08:00"), (p.get("fin") if _min(p.get("fin")) is not None else "20:00")
    if _min(deb) >= _min(fin):
        deb, fin = "08:00", "20:00"
    e = d.get("encore") if isinstance(d.get("encore"), dict) else None
    if e and not (isinstance(e.get("jour"), str) and isinstance(e.get("depuis"), (int, float))):
        e = None
    L = [t for t in (d.get("lectures") or []) if isinstance(t, (int, float)) and not isinstance(t, bool)][-20:]
    return {"plage": {"actif": p.get("actif") is True, "debut": deb, "fin": fin}, "encore": e, "lectures": L}


def lire():
    try:
        with open(FICHIER, encoding="utf-8") as f:
            return _propre(json.load(f))
    except (OSError, ValueError, RecursionError):
        return _propre(None)


def _ecrire(d):
    os.makedirs(os.path.dirname(FICHIER), exist_ok=True)
    tmp = FICHIER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, FICHIER)


def _jour(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def _a(t, hm, jours=0):
    """Époque de l'heure hm (« HH:MM ») le jour de t (+ jours), heure locale."""
    d = datetime.datetime.fromtimestamp(t).replace(hour=0, minute=0, second=0, microsecond=0) + datetime.timedelta(days=jours)
    m = _min(hm) or 0
    return int((d + datetime.timedelta(minutes=m)).timestamp())


def etat(d, maintenant):
    """[pur] état vu par la page Enfants à l'instant « maintenant ». d : données propres (lire())."""
    p, e = d["plage"], d["encore"]
    m = time.localtime(maintenant)
    hm = m.tm_hour * 60 + m.tm_min
    deb, fin = _min(p["debut"]), _min(p["fin"])
    out = {"ok": True, "permis": True, "raison": "", "titre": "", "message": "", "bascule": 0, "plage": dict(p),
           "encore": {"actif": False, "fini": False, "dernier": False}}
    lendemain = _a(maintenant, p["debut"], 1) if p["actif"] else _a(maintenant, "00:00", 1)
    if e and e.get("jour") == _jour(maintenant):
        fini = bool(e.get("fini"))
        out["encore"] = {"actif": True, "fini": fini, "dernier": not fini}
        if fini:
            out.update(permis=False, raison="fini", titre="C'est fini pour aujourd'hui",
                       message="La télé revient demain%s." % (" à " + heure_txt(p["debut"]) if p["actif"] else ""), bascule=lendemain)
            return out
    if p["actif"]:
        if hm < deb:
            out.update(permis=False, raison="tot", titre="C'est encore un peu tôt", message="La télé commence à %s." % heure_txt(p["debut"]), bascule=_a(maintenant, p["debut"]))
        elif hm >= fin:
            out.update(permis=False, raison="tard", titre="C'est fini pour aujourd'hui", message="La télé revient demain à %s." % heure_txt(p["debut"]), bascule=lendemain)
        else:
            out["bascule"] = _a(maintenant, p["fin"])
    if out["permis"] and out["encore"]["dernier"]:
        out["message"] = "Encore un épisode, puis c'est fini pour aujourd'hui."
        out["bascule"] = min(x for x in (out["bascule"], lendemain) if x)
    return out


def vue(maintenant=None, adulte=False, ecrire=True, seance=None):
    t = time.time() if maintenant is None else maintenant
    d = lire()
    if d["encore"] and not d["encore"].get("fini") and suivre_box(d, t, seance):     # lecture lancée hors de la page : c'était le dernier épisode
        if ecrire:
            with VERROU:
                d2 = lire()
                if d2["encore"] and not d2["encore"].get("fini") and d2["encore"].get("depuis") == d["encore"]["depuis"]:
                    d2["encore"].update(fini=d["encore"]["fini"], par="box")
                    try:
                        _ecrire(d2)
                    except OSError:
                        pass
    v = etat(d, t)
    v["adulte"] = bool(adulte)
    return v


def refus(maintenant=None):
    """-> None (lecture permise) ou la réponse polie d'une route de lecture."""
    v = vue(maintenant)
    if v["permis"]:
        return None
    return {"ok": False, "refuse": True, "heures": True, "message": "%s. %s" % (v["titre"], v["message"]), "titre": v["titre"], "detail": v["message"]}


def _enfant_box(nom, debut):
    """Vrai si une séance de la box appartient au profil Enfants : profil de la box nommé « enfant… », ou profil de la TV choisi dans la page."""
    if "enfant" in str(nom or "").lower():
        return True
    f = sys.modules.get("foyer")
    if not f or not debut:
        return False
    try:
        pid, defaut = f.actif_a(debut, f.historique(), [])
        return not defaut and bool(f.enfant(pid))
    except Exception:
        return False


def seance_box(maintenant=None):
    """[lecture seule, aucune requête vers la box] Séance Enfants en cours sur la box d'après ce que la station relève déjà, ou None.
    -> {"debut", "dernier", "source"}."""
    t = time.time() if maintenant is None else maintenant
    try:
        with open(VISIONNAGE, encoding="utf-8") as f:
            v = json.load(f)
    except (OSError, ValueError, RecursionError):
        v = None
    if isinstance(v, dict):
        lec, s = v.get("lecture") if isinstance(v.get("lecture"), dict) else {}, v.get("session") if isinstance(v.get("session"), dict) else None
        nb = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0
        if s and lec.get("en_cours") is True and 0 <= t - nb(s.get("dernier")) <= SEANCE_FRAICHE_S and nb(s.get("debut")):
            d = s.get("d") if isinstance(s.get("d"), dict) else {}
            if d.get("type") in ("episode", "movie", "autre") and _enfant_box(d.get("profil"), nb(s["debut"])):
                return {"debut": int(nb(s["debut"])), "dernier": int(nb(s["dernier"])), "source": "journal"}
    tv = sys.modules.get("tv")                # dernier état gardé par tv.py (/w/tv/etat) : lu en mémoire, jamais rafraîchi d'ici
    try:
        m = getattr(tv, "_ETAT", None) if tv else None
        e, quand = (m.get("v"), m.get("t") or 0) if isinstance(m, dict) else (None, 0)
        if isinstance(e, dict) and isinstance(e.get("lecture"), dict) and 0 <= t - quand <= 120 and "enfant" in str(e.get("profil_kodi") or "").lower():
            pos = e["lecture"].get("position")
            pos = pos if isinstance(pos, int) and not isinstance(pos, bool) and pos >= 0 else 0
            return {"debut": int(quand - pos), "dernier": int(quand), "source": "tv"}
    except Exception:
        pass
    return None


def suivre_box(d, maintenant, seance=None):
    """[pur si seance est donnée] « Le prochain lancé sera le dernier » et une séance Enfants a été vue sur la box après le geste :
    c'est ce dernier épisode. -> True si d a été changé (encore.fini posé)."""
    e = d.get("encore")
    if not e or e.get("jour") != _jour(maintenant) or e.get("fini"):
        return False
    s = seance_box(maintenant) if seance is None else seance
    if not s or s["dernier"] < e["depuis"]:
        return False
    e["fini"] = int(max(e["depuis"], min(s["debut"], maintenant))) or int(maintenant)
    e["par"] = "box"
    return True


def lecture_lancee(maintenant=None):
    """Une lecture Enfants vient de partir (page) : retenue ; si « encore un épisode » attendait, c'était le dernier."""
    t = time.time() if maintenant is None else maintenant
    with VERROU:
        d = lire()
        d["lectures"] = (d["lectures"] + [int(t)])[-20:]
        e = d["encore"]
        if e and e.get("jour") == _jour(t) and not e.get("fini"):
            e["fini"] = int(t)
        try:
            _ecrire(d)
        except OSError:
            pass


def modifier(c, maintenant=None, simuler=False):
    """-> (code, réponse). Profil adulte seulement (vérifié par la route)."""
    t = time.time() if maintenant is None else maintenant
    a = c.get("action")
    with VERROU:
        d = lire()
        if a == "plage":
            deb, fin = c.get("debut", d["plage"]["debut"]), c.get("fin", d["plage"]["fin"])
            if _min(deb) is None or _min(fin) is None or _min(deb) >= _min(fin):
                return 400, {"ok": False, "message": "Choisis une heure de début avant l'heure de fin."}
            d["plage"] = {"actif": c.get("actif", d["plage"]["actif"]) is True, "debut": deb, "fin": fin}
            m = ("Télé permise de %s à %s." % (heure_txt(deb), heure_txt(fin))) if d["plage"]["actif"] else "Plus d'heures limitées : la télé est permise à toute heure."
        elif a == "encore":
            recente = any(t - x < EN_COURS_S for x in d["lectures"] if x <= t) or bool(seance_box(t))   # lancé de la page, ou en cours sur la box
            d["encore"] = {"jour": _jour(t), "depuis": int(t), "fini": int(t) if recente else 0}
            m = "L'épisode en cours est le dernier : ensuite, c'est fini pour aujourd'hui." if recente else "Encore un épisode : le prochain lancé sera le dernier."
        elif a == "rendre":
            d["encore"] = None
            m = "C'est reparti : la télé est de nouveau permise aujourd'hui%s." % (" dans les heures choisies" if d["plage"]["actif"] else "")
        else:
            return 400, {"ok": False, "message": "Cette demande n'a pas été comprise."}
        if not simuler:
            _ecrire(d)
        v = etat(_propre(d), t)
        v["adulte"] = True
        return 200, dict({"ok": True, "message": m, "vue": v}, **({"simule": True} if simuler else {}))


def enfant_courant():
    """Vrai si la requête en cours vient d'un profil enfant (profil de données posé par serveur.py)."""
    f = sys.modules.get("foyer")
    try:
        q = f.qui() if f else None
        return bool(q and f.enfant(q))
    except Exception:
        return False


def garde(h, chemin):
    """Avant mobile.route : « Sur ce téléphone » du profil Enfants hors des heures -> réponse en mots. -> True si traité."""
    if chemin != "/w/mobile/info":
        return False
    fe = sys.modules.get("filtre_enfants")
    try:
        if not (fe.actif(h) if fe else enfant_courant()):
            return False
        r = refus()
    except Exception:
        return False
    if not r:
        return False
    if h.exiger_web():
        h.envoyer(200, r)
    return True


def route(h, meth, chemin):
    if chemin != ROUTE or meth not in ("GET", "POST"):
        return False
    if not h.exiger_web():
        return True
    fe = sys.modules.get("filtre_enfants")
    enf = fe.actif(h) if fe else enfant_courant()
    if meth == "GET":
        try:
            h.envoyer(200, vue(adulte=not enf, ecrire=h.headers.get("X-Essai-Navigateur") != "1"))
        except Exception as e:
            print("heures_enfants : %s" % type(e).__name__, flush=True)
            h.envoyer(200, {"ok": True, "permis": True, "raison": "", "titre": "", "message": "", "bascule": 0, "plage": dict(DEFAUT["plage"]),
                            "encore": {"actif": False, "fini": False, "dernier": False}, "adulte": not enf})
        return True
    if not (h.headers.get("X-Requested-With") == "demandes" and "json" in (h.headers.get("Content-Type") or "") and h.origine_ok()):
        h.envoyer(403, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    fv = sys.modules.get("v102_foyer")      # v102-foyer : permissions.autorise « regler » (garde ajoutée, aucune retirée)
    if enf or (fv and not fv.permis(h, "regler")):
        h.envoyer(403, {"ok": False, "message": "Ce réglage se fait depuis le profil d'un adulte."})
        return True
    try:
        code, r = modifier(h.corps_json() or {}, simuler=h.headers.get("X-Essai-Navigateur") == "1")
    except OSError:
        code, r = 200, {"ok": False, "message": "Pas enregistré pour l'instant. Réessaie dans un moment."}
    h.envoyer(code, r)
    return True
