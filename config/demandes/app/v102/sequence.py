# -*- coding: utf-8 -*-
"""sequence.py : PLAN de la séance (v1.0.2, lot seance-preparer). Des DONNÉES seulement : construire() n'appelle ni la TV, ni la box, ni la station.

construire(film, tv, preparation, duree_s, marge_min, adultes, reprise_s) -> plan {"autorise", "raison", "etapes": [...], "execution": {...}}
Étapes, dans l'ordre (chaque étape : id, titre, type, ticket | commande, gardes, condition, apres, retour, facultatif, a_faire) :
  1 allumer            ticket tvlg {"cmd": "allumer", "attendre": True} ; gardes de tv-lg.py (A-16) conservées
  2 profil_image       commande station tv-lg-reglages.py --simuler puis --appliquer ; retour : --retour <relevé>. Sa garde refuse d'écrire pendant une
                       lecture : elle passe AVANT le lancement. Facultative, condition « tv_allumee_sur_hdmi4_sans_lecture » (fonction injectée).
  3 lancer             lecture du film sur la box (l'add-on ajoute carton + bandes-annonces + intro si la séance est due)
  4 programmer_extinction  ticket {"cmd": "programmer", "fin_lecture": True}, condition « film_atteint » (fonction injectée), après « lancer ».
                       Raison : tv-lg.py éteint dès que l'élément lu change ; armé au lancement, il éteindrait la télé à la fin du carton.
                       Repli : ticket en minutes (fin du film + marge) ; tv-lg.py borne à 240 min : au-delà, PAS de repli (dit dans « repli_note »).
Seul un profil adulte CONNU de l'appelant (« adultes ») passe ; Enfants, invité, absent ou inconnu = plan vide. L'exécution n'est PAS branchée : executer()
refuse sans geste explicite, sans exécuteurs et sans liste des profils adultes ; une étape à condition n'est exécutée que si la fonction injectée répond vrai
(sinon elle reste « en_attente », avec celles qui en dépendent) ; arrêt à la première étape en échec."""
import importlib.util
import math
import os

GESTE = "Lancer la séance"
VERDICTS_OK = ("pret", "a_verifier")
MAX_MINUTES = 240            # tv-lg.py : programmer(dans=...) borne à 240
ICI = os.path.dirname(os.path.abspath(__file__))
_PROFIL = []


def profil_mod():
    if not _PROFIL:
        sp = importlib.util.spec_from_file_location("seance_profil", os.path.join(ICI, "profil.py"))
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        _PROFIL.append(m)
    return _PROFIL[0]


def nombre(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and not math.isnan(v) and 0 < v < 86400 else 0


def etape(id_, titre, type_, **kw):
    e = {"id": id_, "titre": titre, "type": type_, "gardes": [], "condition": None, "apres": [], "retour": None, "facultatif": False, "a_faire": True}
    e.update(kw)
    return e


def construire(film, tv=None, preparation=None, duree_s=None, marge_min=10, adultes=None, reprise_s=0):
    film = film or {}
    base = {"film": {k: film.get(k) for k in ("type", "tmdb") if film.get(k) is not None}, "profil": film.get("profil"),
            "execution": {"branchee": False, "geste_requis": GESTE, "note": "Rien ne part sans geste explicite de l'utilisateur."}}
    if not profil_mod().profil_adulte(film.get("profil"), adultes):
        return dict(base, autorise=False, raison="Pas de séance : le profil n'est pas un profil adulte connu.", etapes=[])
    if film.get("type") != "movie" or not str(film.get("tmdb") or "").isdigit():
        return dict(base, autorise=False, raison="La séance ne se lance que pour un film de la médiathèque (pas un épisode ni une reprise).", etapes=[])
    verdict = preparation.get("verdict") if isinstance(preparation, dict) else None
    if verdict not in VERDICTS_OK:          # liste blanche : liste de contrôle absente, verdict inconnu ou « pas_pret » = refus
        return dict(base, autorise=False, raison=(preparation or {}).get("resume") if isinstance(preparation, dict) and verdict == "pas_pret" and preparation.get("resume")
                    else "La liste de contrôle n'a pas été faite ou son verdict n'est pas exploitable : pas de séance.", etapes=[])
    allumee = bool(tv) and tv.get("etat") == "allumee"
    reste_s = nombre(duree_s)
    if reste_s and reprise_s not in (None, 0):
        ok_rep = isinstance(reprise_s, (int, float)) and not isinstance(reprise_s, bool) and not math.isnan(reprise_s) and 0 < reprise_s < reste_s
        reste_s = reste_s - reprise_s if ok_rep else 0      # reprise invalide ou au-delà de la durée : on ne devine pas
    minutes = int(math.ceil(reste_s / 60.0)) + marge_min if reste_s else None      # arrondi vers le haut + marge : jamais avant la fin
    repli, note = None, None
    if minutes is None:
        note = "Durée restante inconnue (durée ou reprise non exploitable) : pas de repli en minutes."
    elif minutes > MAX_MINUTES:
        note = "Film trop long pour le repli en minutes (%d min, maximum %d) : pas de repli, seul « à la fin de la lecture » éteint la télé." % (minutes, MAX_MINUTES)
    else:
        repli = {"cmd": "programmer", "minutes": minutes}
    et = [
        etape("allumer", "Allumer la télé", "ticket_tvlg", ticket={"cmd": "allumer", "attendre": True}, a_faire=not allumee,
              gardes=["Nettoyage des pixels (A-16) : une demande explicite allume quand même, le message prévient",
                      "Jamais de CEC, de volume ni de changement d'entrée"]),
        etape("profil_image", "Régler le profil d'image (HDMI 4)", "commande_station", facultatif=True,
              commande={"simuler": ["tv-lg-reglages.py", "--simuler"], "appliquer": ["tv-lg-reglages.py", "--appliquer"]},
              condition="tv_allumee_sur_hdmi4_sans_lecture", retour="tv-lg-reglages.py --retour <relevé écrit par --appliquer>",
              gardes=["Refus si l'entrée active n'est pas HDMI 4, si l'écran n'est pas allumé ou si une lecture est en cours",
                      "Liste blanche de réglages ; jamais luminosité OLED, contraste, gamma, balance des blancs"]),
        etape("lancer", "Lancer le film (carton, bandes-annonces, film)", "lecture_box", film=base["film"],
              gardes=["Box libre (aucune lecture en cours)", "Profil adulte", "Une séance par semaine : l'add-on décide des bandes-annonces"]),
        etape("programmer_extinction", "Programmer l'extinction à la fin du film", "ticket_tvlg", ticket={"cmd": "programmer", "fin_lecture": True},
              condition="film_atteint", apres=["lancer"], repli=repli, repli_note=note, retour="ticket {\"cmd\": \"annuler-programme\"}",
              gardes=["La lecture en pause ne compte pas comme une fin", "La lecture est mise en pause avant d'éteindre", "Plafond de 5 h"]),
    ]
    plan = dict(base, autorise=True, raison=None, etapes=et, fin_extinction_min=minutes)
    if verdict == "a_verifier":
        plan["avertissement"] = (preparation or {}).get("resume")
    return plan


def executer(plan, geste=None, executeurs=None, conditions=None, deja=(), adultes=None):
    """Exécute le plan étape par étape. Refuse sans geste {"confirme": True}, sans exécuteurs {type_d_etape: fonction(etape) -> bool|{"ok"}},
    sans profil adulte connu (adultes). conditions : {nom: fonction() -> bool} ; deja : ids des étapes déjà faites (reprise d'un plan en attente).
    -> {"ok", "termine", "extinction_programmee", "message", "faites": [(id, ok|deja|ignoree)], "en_attente": [ids]}
    ok = aucun échec ; « termine » = plus rien en attente ; « extinction_programmee » = l'extinction est réellement posée. conditions["film_joue"] vrai = « lancer » jamais rejoué."""
    if not plan or not plan.get("autorise"):
        return {"ok": False, "message": (plan or {}).get("raison") or "Plan absent.", "faites": [], "en_attente": []}
    if not profil_mod().profil_adulte(plan.get("profil"), adultes):
        return {"ok": False, "message": "Pas de séance : le profil n'est pas un profil adulte connu.", "faites": [], "en_attente": []}
    if not isinstance(geste, dict) or geste.get("confirme") is not True:
        return {"ok": False, "message": "Geste de l'utilisateur requis (« %s »)." % GESTE, "faites": [], "en_attente": []}
    if not executeurs:
        return {"ok": False, "message": "Exécution non branchée.", "faites": [], "en_attente": []}
    faites, attente, statut = [], [], {}
    joue = (conditions or {}).get("film_joue")
    try:
        deja = set(deja) | ({"lancer"} if callable(joue) and joue() is True else set())      # le film joue déjà : « lancer » n'est jamais rejoué
    except Exception:  # noqa: BLE001
        deja = set(deja)
    for e in plan["etapes"]:
        i = e["id"]
        if i in deja or not e.get("a_faire", True):
            statut[i] = "deja"
            faites.append((i, "deja"))
            continue
        if any(statut.get(a) not in ("ok", "deja") for a in e.get("apres") or []):
            statut[i] = "attente"
            attente.append(i)
            continue
        c = e.get("condition")
        if c:
            fc = (conditions or {}).get(c)
            try:
                vrai = callable(fc) and fc() is True
            except Exception:  # noqa: BLE001
                vrai = False
            if not vrai:
                if e.get("facultatif"):
                    statut[i] = "ignoree"
                    faites.append((i, "ignoree"))
                else:
                    statut[i] = "attente"
                    attente.append(i)
                continue
        f = executeurs.get(e["type"])
        if not f:
            if e.get("facultatif"):
                statut[i] = "ignoree"
                faites.append((i, "ignoree"))
                continue
            return {"ok": False, "message": "Pas d'exécuteur pour « %s »." % i, "faites": faites, "en_attente": attente}
        try:
            r = f(e)
        except Exception as x:  # noqa: BLE001
            r = {"ok": False, "message": type(x).__name__}
        if not (r is True or (isinstance(r, dict) and r.get("ok") is True)):
            return {"ok": False, "message": "Arrêt à l'étape « %s »." % e["titre"], "faites": faites, "en_attente": attente}
        statut[i] = "ok"
        faites.append((i, "ok"))
    fait = {i for i, st in faites if st in ("ok", "deja")}
    ext = "programmer_extinction" in fait
    msg = "Séance lancée et extinction programmée." if not attente else \
        "Séance lancée ; PAS ENCORE d'extinction programmée : en attente de %s (à reprendre quand la condition est vraie)." % ", ".join(attente)
    return {"ok": True, "termine": not attente, "extinction_programmee": ext, "message": msg, "faites": faites, "en_attente": attente}
