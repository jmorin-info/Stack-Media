#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""notifications.py (ia-autour-20261225, amélioration 4) : centre de notifications, CÔTÉ DONNÉES. Rien n'est envoyé.

Un journal par profil de ce qui mérite d'être dit, 30 jours, contrat : plan/ia-autour-20261225/NOTIFICATIONS-DONNEES.md.
Sources (lecture seule) :
  - fonctions/nouveau.json      : arrivées chez toi (film, saison), nouveaux épisodes, montées de qualité (REGROUPÉES : une ligne par jour) ;
  - fonctions/calendrier.json   : vue « pour toi » de chaque profil, section « passé » (sorties en vidéo, en salle, nouvelles saisons, épisodes
                                  diffusés des séries suivies ; « Me prévenir » et Ma liste y sont déjà) ;
  - fonctions/fiches/index.json : « entame » par profil (séries que le profil regarde) ;
  - le journal des envois (cache du serveur ntfy, SQLite en lecture seule) : pannes qui empêchent de regarder (classe A de lib_commun.POLITIQUE) ;
  - fonctions/ensemble.json     : « À voir ensemble » (lot ensemble2 du 26/12) : une proposition sans réponse donne au profil qui doit répondre
                                  (« attend ») un élément discret de type « ensemble » (« Camille te propose … », lien vers la fiche), un seul par
                                  proposition ; il disparaît dès la réponse (oui, pas ce soir) ou le retrait. Jamais pour le profil Enfants ;
                                  ne sonne jamais (envoi « aucun » : ni immédiat ni résumé, quelles que soient les préférences et l'heure) ;
  - fonctions/reprises.json, ce-soir.json, pret.json (vague 3, lot 15, 26/12) : « Pas prêt pour ce soir ». Au premier calcul après 18:30, pour
                                  chaque profil adulte : les 3 premiers titres de Reprendre et les 3 premiers de Ce soir (profil seul) dont la
                                  vérification dit « pas prêt » donnent UN élément (« Pour ce soir : X S1 · É4 n'a pas encore ses sous-titres
                                  français. »), ou rien ; un seul par soir et par profil (état : ETAT_PAS_PRET). Informe seulement : aucune
                                  action, aucune recherche ; le lien ouvre la fiche. Les 7 premiers jours (à partir du premier élément) :
                                  sonne le soir même, une fois (décision de jmorin du 28/12, qui remplace « au résumé seulement » du 26/12 :
                                  le résumé de 07:30 tombait le lendemain, où « ce soir » est faux) ; à partir de 22:00, pendant les heures
                                  calmes ou un autre jour : cloche seulement (envoi « aucun »). Ensuite réglable comme les autres types.
  - fonctions/fel.json (lot E, 30/12/2026) : « X existe maintenant en vrai FEL » pour un film suivi qui vient d'entrer au catalogue public
                                  des disques FEL ; type « annonce », profil Parent seulement, lien vers la fiche ; information, jamais une version.
État « lu » : décisions écrites par la page, un fichier par geste, dans notifications/decisions/ (la plus récente gagne).
Préférences par profil (types affichés, types qui sonneraient, heures calmes) : notifications/preferences/<profil>.json, écrites par la page.
Simulation de l'envoi : a-envoyer-<profil>.json = éléments non lus qui sonneraient et qui sont nouveaux depuis le passage précédent.
Modes : --simuler (calcule, affiche, n'écrit rien) | --appliquer | --retour (met les sorties de côté).
Essais : scripts/tests/notifications-centre-test.py (hors ligne)."""
import datetime, hashlib, json, os, re, sqlite3, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intel_commun as ic

DOSSIER = os.path.join(ic.SORTIE, "notifications")
DECISIONS = os.path.join(DOSSIER, "decisions")
PREFERENCES = os.path.join(DOSSIER, "preferences")
ETAT_VUS = os.path.join(ic.ETAT, "notifications-annonces.json")
NTFY_CACHE = os.environ.get("NOTIFS_NTFY_CACHE", os.path.join(ic.RACINE, "config/ntfy/cache.db"))
DISQUES_ETAT = os.environ.get("NOTIFS_DISQUES_ETAT", "/var/lib/media-disques")
JOURS, MAX_ELEMENTS, GARDE_DECISIONS_J = 30, 200, 40
FENETRE_ENVOI_S = 86400
TYPES = ("sortie", "episode", "arrivee", "montee", "probleme", "info", "date", "annonce", "nuit", "ensemble", "pas_pret")
PREF_DEFAUT = {"types": {"sortie": True, "episode": True, "arrivee": True, "montee": True, "probleme": True, "info": False, "date": True, "annonce": True, "nuit": True,
                         "ensemble": True, "pas_pret": True},
               "calme": {"debut": "23:00", "fin": "07:30"},
               "sonner": {"sortie": True, "episode": True, "arrivee": False, "montee": False, "probleme": True, "info": False, "date": False, "annonce": False, "nuit": False,
                          "ensemble": True, "pas_pret": False},   # finitions 26/12 : « Choisir ensemble » sonne (vote de ce soir) ; les propositions gardent l'envoi « aucun »
               "resume": {"actif": True, "heure": "07:30"}}
DEMANDES_PAR = os.path.join(ic.DATA, "profils/demandes-par.jsonl")
DATES = os.path.join(ic.DATA, "sorties/dates.json")
ENSEMBLE = os.path.join(ic.DATA, "fonctions/ensemble.json")
FEL = os.path.join(ic.DATA, "fonctions/fel.json")          # lot E (30/12/2026) : vrai FEL, information seulement (scripts/fonctions/fel.py)
FEL_PROFILS = ("parent",)                                  # décision du 30/12 : l'alerte FEL est pour Parent seul ; jamais pour Enfants
SILENCIEUX = ("ensemble",)        # types qui ne sonnent jamais, même au résumé (envoi « aucun ») : seulement dans le centre
ETAT_PAS_PRET = os.path.join(ic.ETAT, "notifications-pas-pret.json")
PAS_PRET_HEURE = (18, 30)          # premier calcul à partir de 18:30 (minuterie : :07, :22, :37, :52 -> 18:37)
PAS_PRET_ESSAI_J = 7               # décision de jmorin (26/12) : 7 jours d'essai, puis réglable comme les autres types
PAS_PRET_FIN_SOIR = (22, 0)        # 28/12 (jmorin) : pendant l'essai, sonne le soir même ; jamais à partir de 22:00
PAS_PRET_PAR_SOURCE = 3
CAL_SORTIES = {"numerique_fr", "numerique_monde", "physique_fr", "physique_monde", "salle_fr", "salle_monde", "nouvelle_saison", "fin_saison"}


def est_panne(titre, message):
    """Vrai si la politique des notifications (lib_commun.POLITIQUE) en ferait une sonnerie « panne » (classe A, hors arrivées)."""
    try:
        sys.path.insert(0, os.path.join(ic.RACINE, "scripts"))
        import lib_commun as lc
    except Exception:
        return False
    if re.search(r"\[essai|^(essai|test)\b", titre or "", re.I):
        return False
    r = lc.regle_de(titre, message)
    if not r or r[1] != "A" or r[0] in ("nouvel-episode", "disponible", "version-allegee"):
        return False
    mode = r[2]
    if mode == "selon-lignes":
        mode = lc.mode_alerte(message)
    elif mode == "selon-controles":
        mode = "sonne" if lc.controles_urgents(message) or not re.search(r"^•", message or "", re.M) else "bilan"
    return mode in ("sonne", "appelant")


def est_grave(titre, message, priorite):
    """Panne qui empêche de regarder : passe même si le profil a coupé le type (contrat de l'envoi, champ « grave »)."""
    return (priorite or 0) >= 5 or bool(re.match(r"(échec : (stack|isolement)|écran noir persistant)", (titre or "").strip(), re.I))


def couper(texte, maxi=200):
    """coherence-20261225 (constat 2.1) : au plus `maxi` caractères, coupé à la fin d'une phrase ; à défaut à la fin d'un mot, avec « … »."""
    t = " ".join((texte or "").split())
    if len(t) <= maxi:
        return t
    fins = [m.end() for m in re.finditer(r"[.!?](?=\s+[A-ZÀ-ÖØ-Þ«])", t[:maxi + 2]) if m.end() <= maxi]
    if fins:
        return t[:fins[-1]]
    return re.sub(r"[\s,;:(«]+$", "", t[:maxi - 1].rsplit(" ", 1)[0]) + "…"


def heure_fr(t):
    return time.strftime("%d/%m à %H h %M", time.localtime(t))


DISQUES = {"trident": ("disque Trident", r"^disque trident\b"), "pool": ("disque principal", r"^disque pool\b")}
SANS_ECRITURE = "n'accepte plus d'écriture"


def mots_simples(titre, message, quand):
    """(titre, phrase, phrase pour les autres adultes|None, disque|None) d'une panne, sans mot de technicien."""
    disque = next((k for k, (_, m) in DISQUES.items() if re.match(m, titre or "", re.I)), None)
    if disque:
        nom = DISQUES[disque][0]
        if re.search(r"lecture seule", titre + " " + message, re.I):
            return ("%s : écriture bloquée" % (nom[0].upper() + nom[1:]), "Le %s %s depuis le %s. Tes titres se lisent toujours, mais les ajouts sont en pause. "
                    "Ne débranche pas le disque." % (nom, SANS_ECRITURE, heure_fr(quand)), None, disque)
        return ("%s : en panne" % (nom[0].upper() + nom[1:]), "Le %s ne répond plus correctement depuis le %s. Des titres peuvent ne plus se lire. "
                "Ne débranche pas le disque." % (nom, heure_fr(quand)), "Un disque ne répond plus depuis le %s : des titres peuvent ne pas se lire. "
                "Parent est prévenu." % heure_fr(quand), disque)
    try:
        sys.path.insert(0, os.path.join(ic.RACINE, "scripts"))
        import lib_commun as lc
        titre, message = lc.simplifier(titre), lc.simplifier(message)
    except Exception:
        pass
    return couper(titre, 80), couper(message), "La médiathèque a un souci depuis le %s : des titres peuvent ne pas se lire. Parent est prévenu." % heure_fr(quand), None


def retabli_le(disque, quand, envois, maintenant):
    """Epoch du rétablissement d'un disque, ou None (constat 2.2). Preuves, dans l'ordre : le message « revenu » de la veille des disques ;
    sinon l'état tenu par cette veille : « ok » depuis une date postérieure à l'alerte, relevé de moins d'une heure, écritures reprises
    (pas de fichier quarantaine-<disque>)."""
    if os.path.exists(os.path.join(DISQUES_ETAT, "quarantaine-" + disque)):
        return None
    e = (ic.lire_json(os.path.join(DISQUES_ETAT, "etat.json"), {}) or {}).get(disque) or {}
    if e.get("etat") != "ok" or maintenant - (e.get("vu") or 0) > 3600:
        return None
    dates = [q for q, t in envois if q >= quand and re.match(DISQUES[disque][1] + r".*\brevenu", t, re.I)]
    if (e.get("depuis") or 0) >= quand:
        dates.append(e["depuis"])
    return int(min(dates)) if dates else None


def ident(typ, cle, quand):
    jour = time.strftime("%Y-%m-%d", time.localtime(quand))
    return "n-" + hashlib.sha1(("%s|%s|%s" % (typ, cle, jour)).encode()).hexdigest()[:10]


def minuit(t):
    l = time.localtime(t)
    return int(time.mktime((l.tm_year, l.tm_mon, l.tm_mday, 0, 0, 0, 0, 0, -1)))


def preferences(pid, brut=None):
    p = brut if brut is not None else (ic.lire_json(os.path.join(PREFERENCES, "%s.json" % pid), {}) or {})
    out = {k: dict(v) for k, v in PREF_DEFAUT.items()}
    rs = p.get("resume") if isinstance(p.get("resume"), dict) else {}
    if isinstance(rs.get("actif"), bool):
        out["resume"]["actif"] = rs["actif"]
    if isinstance(rs.get("heure"), str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", rs["heure"]):
        out["resume"]["heure"] = rs["heure"]
    for k in ("types", "sonner"):
        for t, v in ((p.get(k) or {}) if isinstance(p.get(k), dict) else {}).items():
            if t in TYPES and isinstance(v, bool):
                out[k][t] = v
    c = p.get("calme") if isinstance(p.get("calme"), dict) else {}
    for k in ("debut", "fin"):
        if isinstance(c.get(k), str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", c[k]):
            out["calme"][k] = c[k]
    return out


def calme(pref, quand):
    l = time.localtime(quand)
    m = l.tm_hour * 60 + l.tm_min
    d, f = (int(x[:2]) * 60 + int(x[3:]) for x in (pref["calme"]["debut"], pref["calme"]["fin"]))
    return (m >= d or m < f) if d > f else (d <= m < f)


def propositions(pid, ensemble, limite):
    """Fonction pure : éléments « ensemble » du profil pid d'après fonctions/ensemble.json : une proposition sans réponse qui l'attend.
    Lecture tolérante (fichier absent, abîmé, titre mal formé : rien). Clé propre à la proposition (titre + epoch de la proposition) : un seul
    élément par proposition, le même d'un calcul à l'autre ; une nouvelle proposition après un « pas ce soir » en donne un nouveau."""
    out = []
    E = ensemble if isinstance(ensemble, dict) else {}
    for t in E.get("titres") if isinstance(E.get("titres"), list) else []:
        if not isinstance(t, dict) or t.get("etat") != "propose" or t.get("attend") != pid:
            continue
        g, tm, q = t.get("genre"), t.get("tmdb"), t.get("propose_t")
        if g not in ("movie", "tv") or not isinstance(tm, int) or isinstance(tm, bool) or not 0 < tm < 10 ** 9 \
                or not isinstance(q, (int, float)) or isinstance(q, bool) or q != q or q < limite or q > 1e12:
            continue
        par = t.get("propose_par") if isinstance(t.get("propose_par"), dict) else {}
        nom = par.get("nom") if isinstance(par.get("nom"), str) and par.get("nom").strip() else "L'autre adulte"
        ti = t.get("titre") if isinstance(t.get("titre"), str) and t.get("titre").strip() else ""
        quoi = ("« %s »" % ti if ti else "un titre") if g == "movie" else ("la série « %s »" % ti if ti else "une série")
        out.append({"type": "ensemble", "titre": ti or "À voir ensemble", "cle": "ensemble-%s-%d-%d" % ("film" if g == "movie" else "serie", tm, int(q)),
                    "genre": g, "tmdb": tm, "affiche": t.get("affiche") if isinstance(t.get("affiche"), str) else None, "quand": int(q),
                    "phrase": "%s te propose %s à voir ensemble." % (nom.strip(), quoi), "lien": "#fiche/%s/%d" % (g, tm)})
    return out


def _raison_pas_prete(p):
    """Phrase courte « n'a pas encore ses sous-titres français » d'après les contrôles de pret.json (ok False), ou None (rien de clair)."""
    ko = [c for c in (p.get("controles") if isinstance(p.get("controles"), list) else []) if isinstance(c, dict) and c.get("ok") is False]
    quoi = {c.get("quoi"): str(c.get("texte") or "") for c in ko}
    if "sous_titres" in quoi:
        return "n'a pas encore ses sous-titres français"
    if "lien" in quoi:
        return "a son lien de streaming à revoir"
    if "son" in quoi:
        return "n'a pas de piste en version originale" if "originale" in quoi["son"] else "n'a pas de piste en français" if "fran" in quoi["son"] else "a un souci de son"
    if "fichier" in quoi:
        return "n'a pas encore son fichier"
    return "n'est pas encore prêt" if ko else None


def _se_txt(ep):
    m = re.fullmatch(r"S(\d+)E(\d+)", ep or "")
    return " S%d · É%d" % (int(m.group(1)), int(m.group(2))) if m else ""


def pas_prets(pid, reprises, ce_soir, pret):
    """Fonction pure : titres du profil qui ne sont pas prêts pour ce soir -> [{genre, tmdb, titre, episode, raison}] (au plus 6, sans doublon).
    Les 3 premiers de Reprendre (reprendre, suite) puis les 3 premiers de Ce soir (groupe du profil seul, rangs 1 à 3, créneaux dans l'ordre).
    Un titre sans vérification (absent de pret.json) n'est jamais dit « pas prêt ». Lecture tolérante."""
    T = (pret or {}).get("titres") if isinstance((pret or {}).get("titres"), dict) else {}
    out, vus = [], set()

    def essayer(genre, tmdb, titre, ep, cle):
        if genre not in ("movie", "tv") or not isinstance(tmdb, int) or isinstance(tmdb, bool) or (genre, tmdb) in vus:
            return
        p = T.get(cle) if cle else None
        if not isinstance(p, dict) or p.get("pret") is not False:
            return
        r = _raison_pas_prete(p)
        if r:
            vus.add((genre, tmdb))
            out.append({"genre": genre, "tmdb": tmdb, "titre": str(titre or "").strip(), "episode": ep if genre == "tv" else None, "raison": r})
    R = ((reprises or {}).get("profils") or {}).get(pid)
    R = [c for c in (R if isinstance(R, list) else []) if isinstance(c, dict) and c.get("type") in ("reprendre", "suite")][:PAS_PRET_PAR_SOURCE]
    for c in R:
        g = c.get("genre") if c.get("genre") in ("movie", "tv") else None
        ep = c.get("episode") if isinstance(c.get("episode"), str) else None
        essayer(g, c.get("tmdb"), c.get("titre"), ep, ("film-%s" % c.get("tmdb")) if g == "movie" else ("serie-%s:%s" % (c.get("tmdb"), ep) if ep else None))
    P = (ce_soir or {}).get("propositions") if isinstance((ce_soir or {}).get("propositions"), dict) else {}
    seul = next((g for g in P.values() if isinstance(g, dict) and g.get("profils") == [pid] and not g.get("enfants")), None)
    vus_cs, cs = set(), []
    for L in ((seul or {}).get("creneaux") or {}).values() if isinstance((seul or {}).get("creneaux"), dict) else []:
        for x in L if isinstance(L, list) else []:
            if isinstance(x, dict) and isinstance(x.get("rang"), int) and x["rang"] <= PAS_PRET_PAR_SOURCE and (x.get("genre"), x.get("tmdb")) not in vus_cs:
                vus_cs.add((x.get("genre"), x.get("tmdb")))
                cs.append(x)
    cs.sort(key=lambda x: x["rang"])
    for x in cs[:PAS_PRET_PAR_SOURCE]:
        essayer(x.get("genre"), x.get("tmdb"), x.get("titre"), x.get("episode") if isinstance(x.get("episode"), str) else None, x.get("pret_cle"))
    return out


def element_pas_pret(titres, jour, maintenant):
    """Un élément « pas_pret » pour la liste titres (pas_prets), ou None s'il n'y a rien à dire."""
    if not titres:
        return None
    a = titres[0]
    nom = (a["titre"] or "Un titre") + _se_txt(a["episode"])
    phrase = "Pour ce soir : %s %s." % (nom, a["raison"])
    if len(titres) > 1:
        n = len(titres) - 1
        phrase += " %d autre%s titre%s %s pas prêt%s non plus." % (n, "s" * (n > 1), "s" * (n > 1), "ne sont" if n > 1 else "n'est", "s" * (n > 1))
    return {"type": "pas_pret", "titre": "Pas prêt pour ce soir", "cle": "pas-pret-%s" % jour, "genre": a["genre"], "tmdb": a["tmdb"], "quand": int(maintenant),
            "phrase": couper(phrase), "lien": "#fiche/%s/%d" % (a["genre"], a["tmdb"])}


def soirs_pas_pret(etat, profils, reprises, ce_soir, pret, maintenant):
    """Fonction pure -> (nouvel état, {pid: [éléments]}). Un seul calcul par soir et par profil adulte (à partir de PAS_PRET_HEURE), même vide ;
    les éléments des 30 derniers jours restent dans le centre. « essai » = dans les PAS_PRET_ESSAI_J jours qui suivent le tout premier élément."""
    e = etat if isinstance(etat, dict) else {}
    debut = e.get("debut") if isinstance(e.get("debut"), (int, float)) and not isinstance(e.get("debut"), bool) else None
    par = {k: dict(v) for k, v in (e.get("profils") or {}).items() if isinstance(v, dict)} if isinstance(e.get("profils"), dict) else {}
    l = time.localtime(maintenant)
    jour = time.strftime("%Y-%m-%d", l)
    soir = (l.tm_hour, l.tm_min) >= PAS_PRET_HEURE
    garde = time.strftime("%Y-%m-%d", time.localtime(maintenant - JOURS * 86400))
    out = {}
    for p in profils:
        pid = p["id"]
        if p.get("enfant"):
            continue
        S = {j: x for j, x in par.get(pid, {}).items() if j >= garde}
        if soir and jour not in S:
            S[jour] = element_pas_pret(pas_prets(pid, reprises, ce_soir, pret), jour, maintenant)
            if S[jour] and debut is None:
                debut = int(maintenant)
        par[pid] = S
        out[pid] = [dict(x, essai=bool(debut is not None and x["quand"] < debut + PAS_PRET_ESSAI_J * 86400)) for j, x in sorted(S.items()) if isinstance(x, dict)]
    return {"debut": debut, "profils": par}, out


def pas_pret_a_temps(quand, maintenant):
    """Vrai si un « Pas prêt pour ce soir » calculé à « quand » peut encore sonner à « maintenant » : même soirée (même jour, à partir de
    PAS_PRET_HEURE) et avant PAS_PRET_FIN_SOIR."""
    if not isinstance(quand, (int, float)) or isinstance(quand, bool):
        return False
    q, m = time.localtime(quand), time.localtime(maintenant)
    return (q.tm_year, q.tm_yday) == (m.tm_year, m.tm_yday) and (q.tm_hour, q.tm_min) >= PAS_PRET_HEURE \
        and (m.tm_hour, m.tm_min) < PAS_PRET_FIN_SOIR and quand <= maintenant + 60


def elements_fel(pid, enfant, fel, suivis, titres_cal, fiches, limite):
    """[pur] Lot E (30/12/2026) : « X existe maintenant en vrai FEL » pour un film SUIVI par le profil (Ma liste, Me prévenir, demandé, entamé
    ou vu) qui vient d'apparaître dans le catalogue public des disques FEL (fel.json « entrees » : jamais à la première lecture du catalogue).
    Information seulement : type « annonce » (ne sonne pas par défaut), lien vers la FICHE du film et rien d'autre ; ni version, ni recherche,
    ni bouton. Profil Parent seulement ; jamais pour Enfants. Un film sans titre connu de la station est sauté (rien d'inventé)."""
    if enfant or pid not in FEL_PROFILS or not isinstance(fel, dict):
        return []
    films = fel.get("films") if isinstance(fel.get("films"), dict) else {}
    ent = fel.get("entrees") if isinstance(fel.get("entrees"), dict) else {}
    noms = {x.get("cle"): x for x in (fiches or {}).get("titres") or [] if isinstance(x, dict)}
    out = []
    for k, q in ent.items():
        if not str(k).isdigit() or not isinstance(q, (int, float)) or isinstance(q, bool) or q < limite:
            continue
        cle = "film-%d" % int(k)
        if cle not in suivis:
            continue
        t = titres_cal.get(cle) or noms.get(cle) or {}
        titre = t.get("titre") if isinstance(t.get("titre"), str) else ""
        if not titre.strip():
            continue
        d = films.get(k) if isinstance(films.get(k), str) else ""
        quand = ""
        m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", d or "")
        if m:
            mois = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
            quand = " (disque du %s %s %s)" % ("1er" if int(m.group(3)) == 1 else int(m.group(3)), mois[int(m.group(2)) - 1], m.group(1))
        out.append({"type": "annonce", "titre": titre.strip(), "cle": cle + "-fel", "genre": "movie", "tmdb": int(k), "affiche": t.get("affiche"),
                    "quand": int(q), "fel": True,
                    "phrase": "« %s » existe maintenant en vrai FEL%s. Information seulement." % (titre.strip(), quand),
                    "lien": "#fiche/movie/%d" % int(k)})
    return out


def elements_profil(pid, enfant, nouveau, cal, fiches, pannes, maintenant, dates=None, demandes=None, nuits=None, ensemble=None, pas_pret=None, fel=None):
    """Fonction pure : éléments (avant « lu ») d'un profil, regroupés, plus récent d'abord.
    dates : sorties/dates.json (changements de date, annonces) ; demandes : {profil: {cle: "demander"|"prevenir"}} (profils/demandes-par.jsonl) ;
    ensemble : fonctions/ensemble.json (propositions « À voir ensemble » qui attendent la réponse du profil ; jamais pour Enfants)."""
    limite = maintenant - JOURS * 86400
    entame = {x["cle"] for x in (fiches or {}).get("titres") or [] if ((x.get("entame") or {}).get(pid) or (x.get("vu") or {}).get(pid))}
    out, montees, lus = [], {}, set()
    a_moi = (demandes or {}).get(pid) or {}
    titres_cal = (cal or {}).get("titres") or {}
    suivis = set(entame) | set(a_moi) | {k for k, t in titres_cal.items() if ((t.get("actions") or {}).get("ma_liste") or {}).get(pid)
                                         or pid in ((t.get("actions") or {}).get("prevenir_deja") or [])}
    for j in (((nouveau or {}).get("sept_jours") or {}).get("jours") or []) + (((nouveau or {}).get("trente_jours") or {}).get("jours") or []):
        for t in j.get("titres") or []:
            q = t.get("quand") or j.get("date") or 0
            if q < limite or (enfant and not t.get("enfants")) or (t.get("cle"), q, t.get("quoi")) in lus:
                continue
            lus.add((t.get("cle"), q, t.get("quoi")))      # sept_jours et trente_jours se recouvrent
            base = {"titre": t.get("titre") or "", "cle": t.get("cle"), "genre": t.get("genre"), "tmdb": t.get("tmdb"), "affiche": t.get("affiche"),
                    "quand": int(q), "lien": "#fiche/%s/%s" % (t.get("genre"), t.get("tmdb")) if t.get("tmdb") else ""}
            if t.get("quoi") == "montee":
                montees.setdefault(minuit(q), []).append(base)
            elif t.get("quoi") == "episode":       # série que le profil regarde : « épisode » ; sinon c'est une arrivée chez toi
                out.append(dict(base, type="episode" if t.get("cle") in entame else "arrivee", phrase=t.get("phrase") or ""))
            else:
                out.append(dict(base, type="arrivee", phrase=t.get("phrase") or ""))
            if out and out[-1]["cle"] == t.get("cle") and out[-1]["type"] == "arrivee" and t.get("cle") in a_moi:
                out[-1]["pour_toi"] = a_moi[t.get("cle")]          # demandé / « Me prévenir » par ce profil : envoi immédiat
    for jour, L in montees.items():
        L.sort(key=lambda x: -x["quand"])
        noms = [x["titre"] for x in L[:3]]
        phrase = ("%d titres ont une meilleure version : %s%s." % (len(L), ", ".join(noms), " …" if len(L) > 3 else "")) if len(L) > 1 \
            else "« %s » a une meilleure version." % L[0]["titre"]
        out.append({"type": "montee", "titre": "Meilleures versions" if len(L) > 1 else L[0]["titre"], "cle": "montees-%d" % jour, "quand": L[0]["quand"],
                    "phrase": phrase, "nombre": len(L), "lien": "" if len(L) > 1 else L[0]["lien"]})
    vue = ((cal or {}).get("vues") or {}).get("pour_toi_" + pid) or {}
    ev = (cal or {}).get("evenements") or []
    titres = (cal or {}).get("titres") or {}
    for s in vue.get("sections") or []:
        if s.get("id") != "passe":
            continue
        for jr in s.get("jours") or []:
            for i in jr.get("evenements") or []:
                if not isinstance(i, int) or i >= len(ev):
                    continue
                e = ev[i]
                q = ic.epoch(e.get("date")) if e.get("date") else None
                if q and len(str(e.get("date"))) == 10:
                    q += 9 * 3600                     # date sans heure : annoncée à 09:00 (pas en pleine nuit)
                if not q or q < limite or q > maintenant:
                    continue
                t = titres.get(e.get("cle")) or {}
                if enfant and not t.get("enfants"):
                    continue
                typ = "episode" if e.get("type") == "episode" else "sortie" if e.get("type") in CAL_SORTIES else "info"
                if typ == "episode" and any(x["type"] == "episode" and x["cle"] == e.get("cle") and minuit(x["quand"]) == minuit(q) for x in out):
                    continue                          # déjà dit par l'arrivée chez toi du même jour
                out.append({"type": typ, "titre": t.get("titre") or "", "cle": e.get("cle"), "genre": t.get("genre"), "tmdb": t.get("tmdb"),
                            "affiche": t.get("affiche"), "quand": int(q), "phrase": e.get("phrase") or e.get("libelle") or "",
                            "lien": "#fiche/%s/%s" % (t.get("genre"), t.get("tmdb")) if t.get("tmdb") else ""})
    for cle, t in (((dates or {}).get("titres") or {}).items()):     # « repoussé au… » : seulement les titres suivis par le profil
        rp = t.get("repousse")
        if not rp or cle not in suivis or not rp.get("t_constat") or rp["t_constat"] < limite or (enfant and not (titres_cal.get(cle) or {}).get("enfants")):
            continue
        out.append({"type": "date", "titre": t.get("titre") or "", "cle": cle, "genre": t.get("genre"), "tmdb": t.get("tmdb"), "quand": int(rp["t_constat"]),
                    "phrase": rp.get("detail") or rp.get("libelle") or "", "lien": "#fiche/%s/%s" % (t.get("genre"), t.get("tmdb")) if t.get("tmdb") else ""})
    for a in ((dates or {}).get("annonces") or []):                 # « vient d'être annoncé » : suites de sagas possédées, saisons
        if not a.get("t_constat") or a["t_constat"] < limite or (enfant and not (titres_cal.get(a.get("cle")) or {}).get("enfants")):
            continue
        if a.get("sorte") in ("saison", "reprise", "terminee", "date") and a.get("cle") not in suivis:
            continue
        out.append({"type": "annonce", "titre": a.get("titre") or "", "cle": a.get("cle"), "genre": a.get("genre"), "tmdb": a.get("tmdb"), "quand": int(a["t_constat"]),
                    "phrase": a.get("libelle") or "", "lien": "#fiche/%s/%s" % (a.get("genre"), a.get("tmdb")) if a.get("tmdb") else ""})
    out.extend(elements_fel(pid, enfant, fel, suivis, titres_cal, fiches, limite))      # lot E (30/12) : vrai FEL, Parent seulement
    if not enfant:
        out.extend(propositions(pid, ensemble, limite))
        out.extend(dict(x) for x in (pas_pret or {}).get(pid) or [] if x.get("quand", 0) >= limite)      # vague 3, lot 15 : « Pas prêt pour ce soir »
        out.extend(dict(x) for x in nuits or [] if x.get("quand", 0) >= limite)      # « Cette nuit » : résumé de la nuit, au résumé du matin (jamais une sonnerie)
        for p in pannes or []:
            if p["quand"] < limite:
                continue
            cle, clos = "probleme-" + re.sub(r"[^a-z0-9]+", "-", ic.norm(p.get("titre_envoi") or p["titre"]))[:40], p.get("clos_le")
            if pid != "parent":                        # le détail technique est pour Parent ; les autres : ce que ça change, tant que ça dure
                if p.get("phrase_autres") and not clos:
                    out.append({"type": "probleme", "titre": "Souci technique", "cle": cle, "quand": int(p["quand"]), "phrase": p["phrase_autres"], "lien": "",
                                "grave": bool(p.get("grave"))})
                continue
            x = {"type": "probleme", "titre": p["titre"], "cle": cle, "quand": int(p["quand"]), "phrase": p["phrase"], "lien": "", "grave": bool(p.get("grave")) and not clos}
            if clos:
                x.update(clos=True, clos_le=int(clos), phrase="Réglé le %s. %s" % (heure_fr(clos), p["phrase_close"]))
                out.append({"type": "probleme", "titre": p["titre_retabli"], "cle": cle + "-retabli", "quand": int(clos), "phrase": p["phrase_retabli"], "lien": "",
                            "grave": False, "retabli": True})
            out.append(x)
    vus, uniques = set(), []
    for x in sorted(out, key=lambda x: -x["quand"]):
        x["id"] = ident(x["type"], x.get("cle"), x["quand"])
        if x["id"] in vus:
            continue
        vus.add(x["id"])
        x.setdefault("nombre", 1)
        uniques.append(x)
    return uniques[:MAX_ELEMENTS]


def appliquer_decisions(elements, decisions, pid):
    """État « lu » : la décision la plus récente gagne ; « tout_lu » couvre les éléments dont quand <= avant."""
    etat = {}
    tout_lu = 0
    for d in sorted((d for d in decisions if d.get("profil") == pid), key=lambda d: d.get("quand") or 0):
        if d.get("action") == "tout_lu":
            tout_lu = max(tout_lu, int(d.get("avant") or d.get("quand") or 0))
            etat = {k: v for k, v in etat.items() if v[1] > tout_lu}
        elif d.get("action") in ("lu", "non_lu"):
            for i in d.get("ids") or []:
                etat[i] = (d["action"] == "lu", d.get("quand") or 0)
    for x in elements:
        e = etat.get(x["id"])
        x["lu"] = True if x.get("clos") else e[0] if e else x["quand"] <= tout_lu        # une alerte close n'attend plus rien
    return elements


def calculer(profils, nouveau, cal, fiches, pannes, decisions, prefs, maintenant, deja_annonces=None, dates=None, demandes=None, nuits=None, ensemble=None,
             pas_pret=None, fel=None):
    """Fonction pure -> {pid: journal}, {pid: a_envoyer}."""
    journaux, envois = {}, {}
    for p in profils:
        pid, enfant = p["id"], bool(p.get("enfant"))
        pref = preferences(pid, (prefs or {}).get(pid, {}))
        els = appliquer_decisions(elements_profil(pid, enfant, nouveau, cal, fiches, pannes, maintenant, dates, demandes, nuits, ensemble, pas_pret, fel), decisions, pid)
        for x in els:
            # envoi : « immediat » (sonnerait), « resume » (résumé du jour) ou « aucun » (type coupé) ; décision du 25/12 : une arrivée
            # demandée par le profil ou « Me prévenir » part tout de suite, les autres arrivées, les montées, dates et annonces au résumé.
            montre = pref["types"].get(x["type"], True) or x.get("grave")
            imm = x["type"] != "montee" and not x.get("clos") and not x.get("retabli") and (bool(pref["sonner"].get(x["type"])) or bool(x.get("pour_toi")) or bool(x.get("grave")))
            x["sonnerait"] = bool(montre and imm and not x["lu"] and (x["type"] == "probleme" or not calme(pref, x["quand"])))
            x["envoi"] = "aucun" if not montre else "immediat" if x["sonnerait"] else "resume"
            if x["type"] in SILENCIEUX:          # dans le centre seulement : ni sonnerie ni résumé, quelles que soient les préférences
                x["sonnerait"], x["envoi"] = False, "aucun"
            if x["type"] == "pas_pret" and x.get("essai"):      # vague 3, lot 15, revu le 28/12 (jmorin) : 7 premiers jours, sonne le soir même
                x["sonnerait"] = bool(montre and not x["lu"] and pas_pret_a_temps(x["quand"], maintenant) and not calme(pref, maintenant))
                x["envoi"] = "immediat" if x["sonnerait"] else "aucun"      # trop tard pour ce soir : cloche seulement, jamais au résumé
        visibles = [x for x in els if pref["types"].get(x["type"], x["type"] not in TYPES) or x.get("grave")]
        journaux[pid] = {"profil": pid, "genere": int(maintenant), "non_lus": sum(1 for x in visibles if not x["lu"]), "elements": els,
                         "types_masques": sorted(t for t, v in pref["types"].items() if not v)}
        deja = set((deja_annonces or {}).get(pid) or [])
        recent = maintenant - FENETRE_ENVOI_S          # l'envoi ne pousserait que le neuf (jamais 30 jours d'historique au premier passage)
        envois[pid] = {"profil": pid, "genere": int(maintenant), "simulation": True,
                       "elements": [{k: x.get(k) for k in ("id", "type", "titre", "phrase", "quand", "lien", "grave")} for x in visibles if x["sonnerait"] and x["id"] not in deja and x["quand"] >= recent]}
    return journaux, envois


def lire_pannes(maintenant):
    """Pannes (classe A, hors arrivées) du journal des envois : cache ntfy, SQLite en lecture seule. Jamais d'exception."""
    try:
        c = sqlite3.connect("file:%s?mode=ro" % NTFY_CACHE, uri=True, timeout=5)
        try:
            rows = c.execute("select time, title, message, priority from messages where time >= ? and topic not in ('media-essai')",
                             (int(maintenant - JOURS * 86400),)).fetchall()
        finally:
            c.close()
    except sqlite3.Error:
        return []
    out = []
    envois = [(q, t.strip()) for q, t, _, _ in rows if t]
    for q, t, m, pr in rows:
        if t and est_panne(t.strip(), m or ""):
            t = t.strip()
            if any(re.match(motif + r".*\brevenu", t, re.I) for _, motif in DISQUES.values()):
                continue                                # « revenu » clôt l'alerte, ce n'est pas une panne
            titre, phrase, autres, disque = mots_simples(t, m or "", q)
            p = {"quand": q, "titre": titre, "titre_envoi": t[:80], "phrase": phrase, "phrase_autres": autres if est_grave(t, m, pr) else None, "grave": est_grave(t, m, pr)}
            fin = retabli_le(disque, q, envois, maintenant) if disque else None
            if fin:
                nom = DISQUES[disque][0]
                p.update(clos_le=fin, titre_retabli="%s : rétabli" % (nom[0].upper() + nom[1:]),
                         phrase_retabli="Le %s fonctionne de nouveau normalement depuis le %s. Rien à faire." % (nom, heure_fr(fin)),
                         phrase_close="Le %s %s depuis le %s." % (nom, "n'acceptait plus d'écriture" if SANS_ECRITURE in phrase else "ne répondait plus correctement", heure_fr(q)))
            out.append(p)
    return out


def lire_demandes():
    """profils/demandes-par.jsonl (écrit par la page) -> {profil: {cle: "demander"|"prevenir"}}."""
    out = {}
    try:
        with open(DEMANDES_PAR, encoding="utf-8") as f:
            for l in f:
                try:
                    x = json.loads(l)
                    out.setdefault(x["profil"], {})["%s-%d" % ("film" if x["type"] == "movie" else "serie", int(x["tmdb"]))] = x.get("sorte") or "demander"
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return out


def lire_decisions():
    out = []
    try:
        noms = sorted(os.listdir(DECISIONS))
    except OSError:
        return out
    for n in noms:
        if n.endswith(".json"):
            d = ic.lire_json(os.path.join(DECISIONS, n))
            if isinstance(d, dict):
                d["_fichier"] = n
                out.append(d)
    return out


def lire_nuits(maintenant):
    """Résumés des nuits (decisions/nuits/index.json, écrit par journal_nuit.py) -> éléments « nuit » ; [] si absent."""
    try:
        import journal_nuit
        return journal_nuit.element_matin(ic.lire_json(os.path.join(ic.SORTIE, "decisions/nuits/index.json"), {}) or {}, maintenant)
    except Exception:
        return []


def main(a):
    mode = a[0] if a else "--simuler"
    if mode not in ("--simuler", "--appliquer", "--retour"):
        print("modes : --simuler | --appliquer | --retour", file=sys.stderr)
        return 2
    if mode == "--retour":
        if os.path.isdir(DOSSIER):
            for n in os.listdir(DOSSIER):
                if n.endswith(".json"):
                    os.replace(os.path.join(DOSSIER, n), os.path.join(DOSSIER, n + ".retour-%d" % int(time.time())))
        print("journaux mis de côté (décisions et préférences de la page gardées)")
        return 0
    t = ic.maintenant()
    profils = ic.profils()
    data = ic.DATA
    nouveau = ic.lire_json(os.path.join(data, "fonctions/nouveau.json"), {})
    cal = ic.lire_json(os.path.join(data, "fonctions/calendrier.json"), {})
    fiches = ic.lire_json(os.path.join(data, "fonctions/fiches/index.json"), {})
    decisions = lire_decisions()
    prefs = {p["id"]: ic.lire_json(os.path.join(PREFERENCES, "%s.json" % p["id"]), {}) or {} for p in profils}
    deja = ic.lire_json(ETAT_VUS, {}) or {}
    etat_pp, pas_pret = soirs_pas_pret(ic.lire_json(ETAT_PAS_PRET, {}) or {}, profils, ic.lire_json(os.path.join(data, "fonctions/reprises.json"), {}) or {},
                                       ic.lire_json(os.path.join(data, "fonctions/ce-soir.json"), {}) or {}, ic.lire_json(os.path.join(data, "fonctions/pret.json"), {}) or {}, t)
    journaux, envois = calculer(profils, nouveau, cal, fiches, lire_pannes(t), decisions, prefs, t, deja, ic.lire_json(DATES, {}) or {}, lire_demandes(), lire_nuits(t),
                                ic.lire_json(ENSEMBLE, {}) or {}, pas_pret, ic.lire_json(FEL, {}) or {})
    for pid, j in journaux.items():
        par = {}
        for x in j["elements"]:
            par[x["type"]] = par.get(x["type"], 0) + 1
        print("%s : %d éléments (%s), %d non lus ; l'envoi en simulation en pousserait %d" % (
            pid, len(j["elements"]), ", ".join("%s %d" % kv for kv in sorted(par.items())), j["non_lus"], len(envois[pid]["elements"])))
    if mode == "--simuler":
        print("(simulation : rien écrit, rien envoyé)")
        return 0
    for pid in journaux:
        ic.ecrire_json(os.path.join(DOSSIER, "%s.json" % pid), journaux[pid])
        ic.ecrire_json(os.path.join(DOSSIER, "a-envoyer-%s.json" % pid), envois[pid])
    ic.ecrire_json(os.path.join(DOSSIER, "index.json"), {"genere": int(t), "profils": sorted(journaux), "contrat": "plan/ia-autour-20261225/NOTIFICATIONS-DONNEES.md"})
    for d in (DECISIONS, PREFERENCES):                 # dossiers où la page écrit (compte media)
        if not os.path.isdir(d):
            os.makedirs(d, mode=0o755)
            ic._chown_media(d)
    ic.ecrire_json(ETAT_PAS_PRET, etat_pp)            # vague 3, lot 15 : un seul « pas prêt » par soir et par profil
    ic.ecrire_json(ETAT_VUS, {pid: sorted(set((deja.get(pid) or [])[-2000:]) | {x["id"] for x in envois[pid]["elements"]}) for pid in journaux})
    for d in lire_decisions():                         # décisions de plus de 40 jours rangées (jamais effacées par la page)
        if (d.get("quand") or t) < t - GARDE_DECISIONS_J * 86400:
            os.makedirs(os.path.join(DECISIONS, "anciennes"), exist_ok=True)
            os.replace(os.path.join(DECISIONS, d["_fichier"]), os.path.join(DECISIONS, "anciennes", d["_fichier"]))
    print("écrit : %s" % DOSSIER)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
