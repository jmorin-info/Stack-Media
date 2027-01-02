# -*- coding: utf-8 -*-
"""v102_assistant : colle du lot assistant v1.0.2 (stdlib seule). Intentions « pourquoi », « diagnostic » et « rapport », sans aucun appel au modèle.
Les modules v102/commun, actions, diagnostic, pourquoi, rapport sont des copies identiques de scripts/assistant_plus/ (un essai le vérifie).
Règles : diagnostic et rapport pour les ADULTES seulement (liste blanche : profils non enfants et non invités) ; toute autre personne reçoit UNE phrase fixe,
sans chercher le titre ni lire un relevé. Les gestes sont des CONSEILS en texte : aucune route d'exécution, aucune action envoyée à un service.
Textes issus de données : neutralisés par commun.donnee / masquer ; la page les affiche par textContent."""
import os, re, sys, time

APP = os.path.dirname(os.path.abspath(__file__))
if APP + "/v102" not in sys.path:
    sys.path.append(APP + "/v102")      # à la fin : un module de la page de même nom garde la priorité
import commun as C
import diagnostic as DI
import pourquoi as PO
import rapport as RA

DATA = os.path.dirname(os.environ.get("DEMANDES_ETAT", "/data/etat.db"))
RELEVE = os.path.join(DATA, "assistant", "releve.json")
LIENS = os.path.join(DATA, "liens", "etat.json")
SANTE = os.path.join(DATA, "fonctions", "sante.json")
PHRASE_FIXE = PO.SANS_RIEN["phrase"]
NON_ADULTE = "Je ne peux pas répondre à cette question depuis ce profil."
VIEUX_RELEVE_S = 3 * 3600

TITRE = re.compile(r"pourquoi\s+(?:est[- ]ce (?:que|qu['’])\s*)?(?:le film\s+|la s[ée]rie\s+|l['’]\s*|le\s+|la\s+|les\s+)?(.+?)\s+(?:n['’]\s*est\s+(?:pas|plus)|est\s+(?:indisponible|introuvable)|n['’]\s*a\s+pas|ne\s+(?:se\s+)?(?:lit|joue|charge|marche)|n['’]\s*est\b)", re.I)


# règles de repli (texte normalisé : minuscules, sans accents ni apostrophes), testées avant la recherche. Une VRAIE formulation est exigée, de bout en bout
# (phrase entière) : « un film sur une erreur judiciaire », « un film avec une panne de courant » ou « pourquoi pas un film drôle ce soir » restent des recherches.
POLI = re.compile(r"\b(?:s il (?:te|vous) plait|stp|svp|merci)\b|[?!.,]")
RAPPORT = re.compile(r"^(?:(?:donne|fais|fait|genere|prepare|envoie|montre|affiche)(?: moi)? )?(?:le |un |mon |ton )?rapport (?:technique|de sante)(?: de la mediatheque| de la station| du jour| complet)?$")
POURQUOI = re.compile(r"^(?:dis moi |dites moi )?pourquoi (?:est ce que |est ce qu |le film |la serie |l |le |la |les )?.{2,60}? (?:"
                      r"n est (?:pas|plus) (?:disponible|dispo|trouvable|dans (?:ma|la) mediatheque|a regarder)|est (?:indisponible|introuvable)|"
                      r"ne (?:se )?(?:lit|lance|joue|charge|marche|demarre) (?:pas|plus)|n apparait (?:pas|plus)|n est pas (?:encore )?(?:arrive|telecharge|importe)|"
                      r"n a pas (?:ete )?(?:arrive|telecharge|importe|trouve))(?: sur la tele| chez moi| dans la mediatheque| ici)?$")
DIAGNOSTIC = re.compile(r"^(?:dis moi |alors |dites moi )?qu est ce qui ne va pas(?: dans la mediatheque| sur la station| avec la mediatheque| en ce moment| aujourd hui| ici)?$"
                        r"|^qu est ce qui (?:ne marche pas|cloche|plante)(?: dans la mediatheque| sur la station| en ce moment| aujourd hui)?$"
                        r"|^(?:(?:fais|fait|lance|donne|donnes)(?: moi)? )?(?:un |le )?diagnostic(?: technique| de la mediatheque| de la station| complet| du systeme)?$"
                        r"|^(?:est ce qu il y a |est ce que il y a |y a t il |il y a )(?:une |des |un )?(?:panne|pannes|erreur|erreurs|probleme|problemes)(?: quelque part| en ce moment| sur la station| dans la mediatheque)?$")


def intention(texte, norm_texte):
    """-> ("rapport"|"pourquoi"|"diagnostic", titre_reference) ou None. Ordre : rapport, pourquoi, diagnostic. Phrase entière seulement."""
    t = re.sub(r"\s+", " ", POLI.sub(" ", norm_texte)).strip()
    if RAPPORT.match(t):
        return "rapport", ""
    if POURQUOI.match(t):
        m = TITRE.search(texte or "")
        return "pourquoi", (m.group(1).strip(" ?.!\"'«»") if m else "")[:80]
    if DIAGNOSTIC.match(t):
        return "diagnostic", ""
    return None


def adultes():
    """Liste blanche : profils du foyer ni enfants ni invités (jamais « parent » écrit en dur)."""
    import foyer
    return [p["id"] for p in foyer.liste() if not p.get("enfant") and not p.get("invite")]


def profil_reel(profil):
    """La page envoie le filtre (parent / enfants) ; le profil réel vient de la requête (X-Profil). Enfants l'emporte toujours."""
    import foyer
    if profil == "enfants":
        return "enfants"
    return foyer.qui() or profil


def est_adulte(profil):
    try:
        return profil_reel(profil) in adultes()
    except Exception:
        return False


def noms_a_masquer():
    """Prénoms et noms des profils du foyer : écrits dans aucun rapport, jamais dans le code."""
    import foyer
    out = []
    for p in foyer.liste():
        out += [p.get("id"), p.get("nom")]
    return [x for x in out if isinstance(x, str) and len(x) > 2]


def releve():
    d = C.lire_json(RELEVE)
    return d if isinstance(d, dict) else None


def faits_titre(c, enfants_ok, dispo, now=None):
    """Faits DÉJÀ STOCKÉS pour un titre (aucune requête) : file et fichier (Radarr / Sonarr en cache), disponibilité en cache, lien, disque."""
    now = now if now is not None else time.time()
    g, tm = c["type"], int(c["tmdb"])
    f = {"enfants_ok": bool(enfants_ok)}
    try:
        t = next((x for x in dispo.titres_arr(g) if x.get("tmdbId") == tm), None)
    except Exception:
        t = None
    if t:
        stats = t.get("statistics") or {}
        a_fichier = bool(t.get("hasFile")) if g == "movie" else (stats.get("episodeFileCount") or 0) > 0
        ch = ((t.get("movieFile") or {}).get("path") if g == "movie" else None) or t.get("path")
        ch = ch if isinstance(ch, str) and ch.startswith("/") else None
        racine = "/" + "/".join(ch.split("/")[1:3]) if ch else None
        f["fichier"] = {"attendu": a_fichier, "present": (os.path.exists(ch) if racine and os.path.isdir(racine) else None) if ch else None, "chemin": ch}
        loc = dispo.local(g, tm)
        if loc and loc.get("code") == "encours" and loc.get("sous"):
            f["arr"] = {"code": loc["sous"], "texte": loc.get("texte") or "", "maj": now}
    try:
        s = dispo.statut_cache(g, tm)
    except Exception:
        s = None
    if isinstance(s, dict) and s.get("code"):
        f["dispo"] = dict(s, verifie=s.get("verifie") or s.get("maj") or now)
    f.update(PO.faits_depuis_donnees(tm, LIENS, RELEVE, now))
    return f


def repondre_pourquoi(ref, profil, trouver, enfants_ok, dispo):
    """-> {message, items?}. Profil non adulte : phrase fixe SANS chercher le titre (aucune fuite d'existence)."""
    reel, ad = profil_reel(profil), adultes()
    if reel not in ad:
        return {"message": PO.pourquoi("", None, reel, ad)["phrase"]}
    if not ref:
        return {"message": "Dis-moi de quel titre il s'agit, par exemple : « pourquoi Dune n'est pas disponible ? »."}
    c = trouver(ref)
    if not c:
        return {"message": PO.pourquoi(ref, None, reel, ad)["phrase"], "titre_inconnu": True}
    try:
        ok = enfants_ok(c)
    except Exception:
        ok = False
    r = PO.pourquoi(c["titre"], faits_titre(c, ok, dispo), reel, ad)
    out = {"message": r["phrase"]}
    if r.get("suite"):
        out["conseil"] = C.donnee(r["suite"], 200)
    return out


def cause_connue(c, profil, enfants_ok, dispo):
    """Phrase de cause pour un titre DÉJÀ trouvé (adultes seulement), ou None si la cause est inconnue ou si le profil n'est pas adulte."""
    reel, ad = profil_reel(profil), adultes()
    if reel not in ad:
        return None
    try:
        ok = enfants_ok(c)
    except Exception:
        ok = False
    r = PO.pourquoi(c["titre"], faits_titre(c, ok, dispo), reel, ad)
    return None if r.get("certitude") == "inconnue" else r["phrase"]


def repondre_diagnostic(profil, maintenant=None):
    reel, ad = profil_reel(profil), adultes()
    if reel not in ad:
        return {"message": NON_ADULTE}
    now = maintenant if maintenant is not None else time.time()
    R = releve()
    if not R or not C.frais(R.get("quand") or R.get("maj"), now, VIEUX_RELEVE_S):
        return {"message": "Le relevé technique n'est pas à jour : état non mesuré."}
    noms = noms_a_masquer()
    d = DI.diagnostiquer(R.get("bilan"), R.get("erreurs"), R.get("etats"), now, noms)
    t = DI.phrase(d, noms).split("\n")
    return {"message": t[0], "lignes": t[1:], "mesure": bool(d["mesure"])}


def repondre_rapport(profil, maintenant=None):
    reel, ad = profil_reel(profil), adultes()
    if reel not in ad:
        return {"message": NON_ADULTE}
    now = maintenant if maintenant is not None else time.time()
    R = releve()
    if not R or not C.frais(R.get("quand") or R.get("maj"), now, VIEUX_RELEVE_S):
        return {"message": "Le relevé technique n'est pas à jour : rapport non mesuré."}
    sante = C.lire_json(SANTE)
    txt = RA.rapport(R.get("bilan"), R.get("erreurs"), sante, R.get("etats"), now, noms_a_masquer())
    return {"message": "Voici le rapport technique de la médiathèque.", "rapport": txt}
