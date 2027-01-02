# -*- coding: utf-8 -*-
"""preparer.py : liste de contrôle EN LECTURE SEULE avant la séance (v1.0.2, lot seance-preparer). Bibliothèque standard seule.

preparer(film, sondes, maintenant, bandes, desc, manifeste, adultes, intro, reprise) -> {"lignes": [...], "pret": bool, "resume": texte}
Chaque ligne : {"id", "etat", "phrase"} ; etat = ok | attention | non | non_mesure (libellés dans ETATS).
Les sondes sont des fonctions (film) ou () passées dans le dictionnaire « sondes » : rien ne touche le réseau ici, l'appelant les branche
(BRANCHEMENT.md). Sonde absente, qui plante, qui renvoie None, donnée vieille ou NaN = « non mesuré », jamais une bonne nouvelle.
  box          -> {"joignable": bool, "lecture": bool|None}
  tv           -> contenu de etat.json de tv-lg.py (etat, appairee, sur_la_box, age en secondes)
  fichier      -> {"present": bool, "lisible": bool|None, "compat": sortie de versions_lib.compat_box | None}
  audio        -> {"codec": "DTS:X", "format": entrée « formats » de config/home-cinema/chaine-decodage.json | None}
  sous_titres  -> {"fr": bool|None, "grave": bool, "cale": bool|None}
  duree        -> durée du film en secondes (nombre) ou {"duree_s": n}
Aucune commande n'est envoyée, aucun état n'est changé."""
import importlib.util
import inspect
import math
import os
import time

ETATS = {"ok": "ok", "attention": "attention", "non": "non", "non_mesure": "non mesuré"}
AGE_TV_MAX = 300          # un état de TV plus vieux que 5 minutes ne prouve plus rien
ICI = os.path.dirname(os.path.abspath(__file__))
FIN_PY = os.environ.get("SEANCE_FIN_PY", os.path.join(ICI, "..", "..", "plan", "am6b", "kit", "service.seance.cinema", "resources", "lib", "seance_fin.py"))
_FIN = []
_PROFIL = []


def profil_mod():
    if not _PROFIL:
        sp = importlib.util.spec_from_file_location("seance_profil", os.path.join(ICI, "profil.py"))
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        _PROFIL.append(m)
    return _PROFIL[0]


def seance_fin():
    """Module de l'add-on (calcul de l'heure de fin), chargé depuis le dépôt : un seul calcul pour le carton et pour la page."""
    if not _FIN:
        sp = importlib.util.spec_from_file_location("seance_fin", FIN_PY)
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        _FIN.append(m)
    return _FIN[0]


def ligne(id_, etat, phrase):
    return {"id": id_, "etat": etat, "phrase": phrase}


def nm(id_, phrase):
    return ligne(id_, "non_mesure", phrase)


def sonder(sondes, nom, film):
    """Résultat de la sonde, ou None si absente, en échec ou vide. Une seule exécution : l'arité se lit par inspect (une sonde qui lève TypeError n'est pas rappelée)."""
    f = (sondes or {}).get(nom)
    if not callable(f):
        return None
    try:
        try:
            ps = inspect.signature(f).parameters.values()
            avec = any(p.kind in (p.VAR_POSITIONAL, p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD) for p in ps)
        except (TypeError, ValueError):
            avec = True
        return f(film) if avec else f()
    except Exception:  # noqa: BLE001  une sonde qui plante = non mesuré
        return None


def dico(r):
    return r if isinstance(r, dict) else None


def vrai(v):
    return v if isinstance(v, bool) else None


def l_profil(film, adultes):
    if not profil_mod().profil_adulte(film.get("profil"), adultes):
        return ligne("profil", "non", "Pas de séance : le profil n'est pas un profil adulte connu (Enfants, invité ou profil inconnu).")
    return ligne("profil", "ok", "Profil adulte : la séance est permise.")


def l_box(b):
    if b is None or vrai(b.get("joignable")) is None:
        return nm("box", "La box n'a pas répondu à la mesure : on ne sait pas si elle est joignable.")
    if not b["joignable"]:
        return ligne("box", "non", "La box ne répond pas : allume-la ou vérifie le réseau avant de lancer.")
    lit = vrai(b.get("lecture"))
    if lit is None:
        return ligne("box", "attention", "La box répond, mais on ne sait pas si une lecture est en cours.")
    if lit:
        return ligne("box", "attention", "La box répond, mais une lecture est en cours : la séance la remplacerait.")
    return ligne("box", "ok", "La box répond et elle est libre.")


def l_tv(t, maintenant):
    if not t or not t.get("etat") or t.get("etat") == "inconnu":
        return nm("tv", "L'état de la télé n'est pas connu (la station ne l'a pas encore publié).")
    age = t.get("age")
    if age is None and isinstance(t.get("t"), (int, float)) and not isinstance(t.get("t"), bool):
        age = maintenant - t["t"]        # etat.json brut (tvlg.lire_etat ajoute « age », pas tv-lg.py)
    if isinstance(age, bool) or not isinstance(age, (int, float)) or math.isnan(age) or age < 0 or age > AGE_TV_MAX:
        return nm("tv", "L'état de la télé est trop ancien pour être cru.")
    if t.get("appairee") is False:
        return ligne("tv", "attention", "La télé n'est pas appairée : impossible de l'allumer ou de l'éteindre d'ici.")
    e = t["etat"]
    if e == "injoignable":
        return ligne("tv", "attention", "La télé ne répond pas (éteinte ou hors réseau) : il faudra l'allumer (une vingtaine de secondes).")
    if e in ("veille", "ecran_coupe"):
        return ligne("tv", "attention", "La télé est en veille ou l'écran coupé : il faudra l'allumer.")
    if e == "allumee" and t.get("sur_la_box") is False:
        return ligne("tv", "attention", "La télé est allumée mais pas sur l'entrée de la box (HDMI 4).")
    if e == "allumee" and t.get("sur_la_box") is True:
        return ligne("tv", "ok", "La télé est allumée sur l'entrée de la box.")
    return ligne("tv", "attention", "La télé est allumée, l'entrée active n'est pas connue.")


def l_fichier(f):
    if f is None or vrai(f.get("present")) is None:
        return nm("fichier", "On n'a pas pu vérifier que le fichier du film est là.")
    if not f["present"]:
        return ligne("fichier", "non", "Le fichier du film est introuvable.")
    if vrai(f.get("lisible")) is False:
        return ligne("fichier", "non", "Le fichier du film est là mais illisible.")
    compat = f.get("compat")
    note = ((compat or {}).get("notes") or [None])[0] if isinstance(compat, dict) else None
    if isinstance(compat, dict) and compat.get("niveau") in ("non", "attention"):
        return ligne("fichier", compat["niveau"], (compat.get("court") or "Lecture délicate sur la box") + (" : " + note if note else "") + ".")
    if vrai(f.get("lisible")) is None:
        return ligne("fichier", "attention", "Le fichier est présent ; sa lecture n'a pas été testée.")
    if not isinstance(compat, dict):
        return ligne("fichier", "ok", "Le fichier est présent et lisible ; sa compatibilité avec la box n'est pas connue.")
    if compat.get("niveau") == "info" and note:
        return ligne("fichier", "ok", "Le fichier est présent et lisible ; à savoir : %s." % note)
    return ligne("fichier", "ok", "Le fichier est présent, lisible et lu sans souci par la box.")


def l_audio(a):
    """Ce que les DONNÉES disent de la chaîne son. Jamais « la barre est bien réglée » : on ne la voit pas."""
    if a is None or not a.get("codec"):
        return nm("audio", "Le son du fichier n'est pas connu : impossible de le rapprocher de la chaîne.")
    fmt, codec = a.get("format"), a["codec"]
    if not isinstance(fmt, dict):
        return nm("audio", "%s : ce format n'est pas dans le profil de la chaîne, rien à comparer." % codec)
    if fmt.get("tv_relaie") is False or fmt.get("barre_decode") is False:
        return ligne("audio", "non", "%s : d'après le profil de la chaîne, la %s ne le transmet ou ne le décode pas." % (codec, "télé" if fmt.get("tv_relaie") is False else "barre"))
    if fmt.get("tv_relaie") is True and fmt.get("barre_decode") is True:
        if fmt.get("vu_afficheur") is True:
            return ligne("audio", "ok", "%s : la télé le relaie et la barre le décode d'après les essais (vu sur son afficheur)." % codec)
        return ligne("audio", "attention", "%s : la télé le relaie et la barre le décode d'après les essais, jamais vu sur l'afficheur de la barre." % codec)
    return ligne("audio", "attention", "%s : la télé ou la barre n'a pas encore été vérifiée pour ce format." % codec)


def l_barre():
    return nm("barre", "La barre Samsung ne se pilote pas d'ici et rien ne dit si elle est allumée ni sur quelle entrée : regarde-la toi-même (entrée eARC).")


def l_sous_titres(s):
    inconnu = (nm("sous_titres", "On ne sait pas si des sous-titres français existent."), nm("calage", "Calage des sous-titres non mesuré."))
    if s is None:
        return inconnu
    if s.get("grave") is True:
        return ligne("sous_titres", "ok", "Le français est gravé dans l'image : pas de sous-titres à charger."), ligne("calage", "ok", "Rien à caler : le texte est dans l'image.")
    fr = vrai(s.get("fr"))
    if fr is None:
        return inconnu
    if not fr:
        return ligne("sous_titres", "attention", "Pas de sous-titres français pour ce fichier."), nm("calage", "Pas de sous-titres à caler.")
    c = vrai(s.get("cale"))
    if c is None:
        cal = nm("calage", "Les sous-titres français sont là, leur calage n'a pas été mesuré.")
    else:
        cal = ligne("calage", "ok" if c else "attention", "Les sous-titres français sont calés sur la parole." if c else "Les sous-titres français ne sont pas encore calés : décalage possible.")
    return ligne("sous_titres", "ok", "Des sous-titres français sont présents."), cal


def desc_seance(bandes, intro, ouverture=True):
    """Même ordre que seance_liste.composer : [ouverture si bandes] + bandes + [annonce + intro Dolby/DTS | intro neutre] + film."""
    d = [{"genre": "ouverture"}] if bandes and ouverture else []
    d += [{"genre": "bande", "x": x} for x in bandes or []]
    if intro:
        if intro != "intro_neutre":
            d.append({"genre": "annonce"})
        d.append({"genre": "intro", "clip": intro})
    return d + [{"genre": "film"}]


def l_fin(duree, maintenant, bandes, desc, manifeste, intro, reprise):
    if isinstance(duree, dict):
        duree = duree.get("duree_s")
    f = seance_fin()
    d = f.nombre(duree)          # 0 si absente, négative, NaN ou absurde
    if not d:
        return nm("fin", "La durée du film n'est pas connue : pas d'heure de fin calculée.")
    if reprise not in (None, 0):
        r = f.nombre(reprise)
        if not r or r >= d:
            return nm("fin", "La reprise n'est pas exploitable (absente de la durée du film, nulle ou au-delà de la fin) : pas d'heure de fin calculée.")
        reprise = r
    else:
        reprise = 0
    if desc is None:
        desc = desc_seance(bandes, intro)
    haut, _ = f.textes(maintenant, 0, desc, manifeste or {}, d, reprise)
    n = sum(1 for x in desc if x.get("genre") == "bande")
    plus = " et l'intro" if any(x.get("genre") == "intro" for x in desc) else ""
    return ligne("fin", "ok", "%s, avec %s%s%s." % (haut, ("%d bande%s-annonce%s" % (n, "s" if n > 1 else "", "s" if n > 1 else "")) if n else "aucune bande-annonce", plus,
                                                     ", reprise à %d min" % (reprise // 60) if reprise else ""))


def preparer(film, sondes=None, maintenant=None, bandes=None, desc=None, manifeste=None, adultes=None, intro=None, reprise=0):
    """intro : nom du clip d'intro prévu (intro_dv_atmos, intro_atmos, intro_dtsx, intro_neutre) ou None ; reprise : position de reprise en secondes.
    verdict : pret | a_verifier (box, télé ou fichier non mesuré) | pas_pret (un « non »). `pret` n'est vrai que pour « pret »."""
    film = film or {}
    t = time.time() if maintenant is None else maintenant
    sous, cale = l_sous_titres(dico(sonder(sondes, "sous_titres", film)))
    lignes = [l_profil(film, adultes), l_box(dico(sonder(sondes, "box", film))), l_tv(dico(sonder(sondes, "tv", film)), t), l_fichier(dico(sonder(sondes, "fichier", film))),
              l_audio(dico(sonder(sondes, "audio", film))), l_barre(), sous, cale, l_fin(sonder(sondes, "duree", film), t, bandes, desc, manifeste, intro, reprise)]
    non = [x for x in lignes if x["etat"] == "non"]
    essentiel = [x for x in lignes if x["id"] in ("box", "tv", "fichier") and x["etat"] == "non_mesure"]
    att = [x for x in lignes if x["etat"] in ("attention", "non_mesure")]
    if non:
        verdict, resume = "pas_pret", "Pas prêt : %s" % non[0]["phrase"]
    elif essentiel:
        verdict, resume = "a_verifier", "À vérifier avant de lancer : %s" % essentiel[0]["phrase"]
    else:
        verdict = "pret"
        resume = "Prêt, avec %d point%s à regarder." % (len(att), "s" if len(att) > 1 else "") if att else "Tout est prêt."
    return {"lignes": lignes, "pret": verdict == "pret", "verdict": verdict, "resume": resume, "mesure_le": int(t)}
