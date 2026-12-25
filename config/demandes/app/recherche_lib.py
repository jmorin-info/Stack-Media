# -*- coding: utf-8 -*-
"""recherche_lib : comprendre une demande naturelle SANS modèle de langage et y répondre avec l'index local (intelligence-20261224, D-10).

Bibliothèque PURE (stdlib, aucune entrée-sortie, aucun réseau) : on lui donne l'index (recherche/index.json) et les réponses toutes prêtes
(recherche/reponses-<profil>.json) déjà chargés. Pensée pour être copiée telle quelle dans la page (config/demandes/app/) par son agent.

  comprendre(texte, index)  -> {"intention": suite|documentaire|ce_soir_court|ce_soir_long|episode|personne|saga|sujet|titre|inconnu, ...}
  repondre(texte, profil, index, reponses, max_n=5) -> {"intention", "phrase", "items": [{id, titre, type, ou, raison, ...}], "comprise": {...}}

Intentions reconnues (règles et mesures, pas de boîte noire) :
  « la suite de Dune », « après Hanna », « le prochain épisode de Nocturne »   -> suite (série : épisode suivant prêt ou non ; film : suivant de la saga)
  « un documentaire sur l'espace », « docu sur la guerre », « un reportage sur les baleines » -> documentaire (ARTE + documentaires possédés)
  « un film court pour ce soir », « pas trop long », « moins d'1 h 30 »       -> ce_soir_court (films non vus de la médiathèque, durée, goûts)
  « un bon film long ce week-end », « un grand film »                          -> ce_soir_long
  « un épisode ce soir », « une série ce soir »                                -> episode (épisodes suivants prêts)
  « un film avec Tom Cruise », « un Nolan », « réalisé par Villeneuve »        -> personne
  « la saga Harry Potter », « tous les Mission impossible »                    -> saga (dans l'ordre, possédé ou non)
  « quelque chose sur Noël », « un film de guerre »                            -> sujet (titres, résumés, mots-clés, synonymes)
  sinon, un titre reconnu                                                       -> titre
"""
import re, unicodedata

MOTS_VIDES = {"un", "une", "des", "de", "du", "la", "le", "les", "l", "d", "sur", "pour", "ce", "soir", "moi", "me", "je", "veux", "voudrais",
              "j", "ai", "envie", "regarder", "voir", "quelque", "chose", "truc", "propose", "proposes", "trouve", "montre", "donne", "et", "a", "au",
              "aux", "en", "avec", "qui", "que", "quoi", "est", "il", "y", "bon", "bien", "petit", "petite", "film", "films", "serie", "series",
              "documentaire", "documentaires", "docu", "reportage", "s", "t", "on", "nous", "vous", "mon", "ma", "mes", "the", "of"}


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def mots(s):
    return [m for m in norm(s).split() if m not in MOTS_VIDES and len(m) > 1]


SUITE = re.compile(r"^(?:quelle est |c est quoi |donne moi |mets |lance |et )?(?:la |le |l )?(?:suite|prochain(?:e)?(?: episode| saison| film)?|episode suivant|saison suivante)"
                   r"(?: de| du| d| des)? (.+)$|^(?:et )?apres (.+)$")
DOCU = re.compile(r"(?:documentaire|documentaires|docu|docus|reportage)s?(?: (?:sur|a propos de|autour de|concernant|qui parle de|qui parlent de))? ?(.*)$")
COURT = re.compile(r"\bcourt\b|pas trop long|petit film|moins d (?:une|1) ?h|moins de (?:90|1 ?h ?30|une heure et demie)|rapide")
LONG = re.compile(r"\blong\b|grand film|week ?end|fresque|epique")
EPISODE = re.compile(r"\bepisode\b|\bune serie\b|serie ce soir|continuer ma serie|ma serie")
PERSONNE = re.compile(r"(?:avec|realise par|de|film de|un film de|joue par)\s+(.+)$")
SAGA = re.compile(r"(?:la saga|la serie des|tous les|toute la saga|les films)\s+(.+)$")


def _cherche_alias(ref, index):
    """Titre ou alias -> identifiants (exact, puis préfixe, puis inclusion)."""
    n = norm(ref)
    if not n:
        return []
    al = index.get("alias") or {}
    if n in al:
        return al[n]
    cands = [(len(k), v) for k, v in al.items() if k.startswith(n + " ") or (len(n) >= 4 and n in k)]
    cands.sort(key=lambda x: x[0])
    out = []
    for _, v in cands[:6]:
        out += [i for i in v if i not in out]
    return out


def _personne(ref, index):
    n = norm(ref)
    P = index.get("personnes") or {}
    if n in P:
        return n
    nom = [k for k in P if k.split()[-1:] == n.split()[-1:] and len(n) >= 4]      # « un Nolan » : le nom de famille suffit
    if len(n.split()) != 1:                                # pwa-suite-20261224 : « … de Gaulle », « … Potter » : un titre n'est pas un nom de famille
        return None
    nom.sort(key=lambda k: -len(P[k]))
    if len(nom) > 1 and len(P[nom[1]]) * 2 > len(P[nom[0]]):     # deux personnes de même nom aussi présentes : on ne devine pas
        return None
    return nom[0] if nom else None


def _genres(t, index):
    g = []
    for k, v in ((index.get("synonymes") or {}).get("genres") or {}).items():
        if (" " + norm(k) + " ") in (" " + t + " "):
            g += [x for x in v if x not in g]
    return g


def comprendre(texte, index):
    c = _comprendre(texte, index)
    g = _genres(norm(texte), index)
    if g and c["intention"] in ("ce_soir_court", "ce_soir_long"):
        c["genres"] = g
    return c


def _comprendre(texte, index):
    t = norm(texte)
    m = SUITE.search(t)
    if m:
        return {"intention": "suite", "reference": (m.group(1) or m.group(2) or "").strip()}
    m = DOCU.search(t)
    if m:
        return {"intention": "documentaire", "sujet": m.group(1).strip()}
    m = SAGA.search(t)
    if m and any((_entree(i, index) or {}).get("saga_id") for i in _cherche_alias(m.group(1), index)):
        return {"intention": "saga", "reference": m.group(1).strip()}
    if EPISODE.search(t):
        return {"intention": "episode"}
    if COURT.search(t):
        return {"intention": "ce_soir_court"}
    m = PERSONNE.search(t)
    if m and not (m.group(0).startswith("de ") and mots(t[:m.start()])):      # « la bataille de gaulle » n'est pas « un film de … »
        p = _personne(m.group(1), index)
        if p:
            return {"intention": "personne", "personne": p}
    seuls = mots(t)                                       # « un Nolan », « un Spielberg » : le nom de famille SEUL (panne du 25/12 : « harry potter saison 1 »)
    for w in seuls if len(seuls) == 1 else []:
        if len(w) >= 5 and any(k.split()[-1:] == [w] for k in index.get("personnes") or {}):
            p = _personne(w, index)
            if p and w not in (index.get("alias") or {}):
                return {"intention": "personne", "personne": p}
    if LONG.search(t):
        return {"intention": "ce_soir_long"}
    syn = (index.get("synonymes") or {}).get("sujets") or {}
    for w in mots(t):
        if w in syn:
            return {"intention": "sujet", "sujet": w}
    ids = _cherche_alias(texte, index)
    if ids:
        return {"intention": "titre", "ids": ids[:5]}
    if mots(t):
        return {"intention": "sujet", "sujet": " ".join(mots(t))}
    return {"intention": "inconnu"}


def _entree(i, index):
    return (index.get("entrees") or {}).get(i)


def _carte(e, raison=None, **extra):
    d = {"id": e.get("id"), "titre": e.get("titre"), "type": e.get("type"), "ou": e.get("ou"), "annee": e.get("annee"), "duree_min": e.get("duree_min"),
         "tmdb": e.get("tmdb"), "arte_id": e.get("arte_id"), "raison": raison}
    d.update(extra)
    return d


def _termes(sujet, index):
    """Mots de la demande (poids 3) et synonymes de leur sujet (poids 1)."""
    syn = (index.get("synonymes") or {}).get("sujets") or {}
    ts = {}
    for w in mots(sujet):
        ts[w] = 3
        if len(w) > 4 and w.endswith("s"):
            ts[w[:-1]] = 3                                  # pluriel simple : « baleines » -> « baleine »
        for k, v in syn.items():
            vn = [norm(x) for x in v]
            if w == k or w in vn or (len(w) > 4 and w.rstrip("s") in vn):
                ts.setdefault(k, 1)
                for x in vn:
                    ts.setdefault(x, 1)
    return ts


def _cherche_sujet(sujet, index, types=None, n=10):
    ts = _termes(sujet, index)
    if not ts:
        return []
    res = []
    for i, e in (index.get("entrees") or {}).items():
        if types and e.get("type") not in types:
            continue
        txt = " " + e.get("texte", "") + " "
        titre = " " + norm(e.get("titre")) + " "
        score = 0
        for w, p in ts.items():
            if " " + w + " " in txt:
                score += p * (2 if " " + w + " " in titre else 1)
        if score:
            res.append((score + (e.get("gout") or 0) / 50.0, e))
    res.sort(key=lambda x: -x[0])
    return [e for _, e in res[:n]]


def repondre(texte, profil, index, reponses, max_n=5):
    c = comprendre(texte, index)
    it = c["intention"]
    R = reponses or {}
    items, phrase = [], None
    if it == "suite":
        ids = _cherche_alias(c["reference"], index)
        su = R.get("la_suite") or {}
        for i in ids:
            if i in su:
                x = su[i]
                items = [x]
                phrase = x.get("phrase")
                break
        if not items and ids:
            e = _entree(ids[0], index)
            if e and e.get("saga_id"):
                ordre = (index.get("sagas") or {}).get(str(e["saga_id"])) or []
                apres = [j for j in ordre if (_entree(j, index) or {}).get("annee") and (_entree(j, index) or {}).get("annee") > (e.get("annee") or 0)]
                if apres:
                    s = _entree(apres[0], index)
                    items = [_carte(s, "suite de « %s » dans la saga %s" % (e["titre"], e["saga"]))]
                    phrase = "Après « %s » : « %s » (%s)%s." % (e["titre"], s["titre"], s.get("annee"), ", dans ta médiathèque" if s.get("ou") == "mediatheque" else "")
            if not items:
                phrase = "Je ne connais pas de suite à « %s »." % (e or {}).get("titre", c["reference"])
        if not ids:
            phrase = "Je ne trouve pas « %s » dans la médiathèque." % c["reference"]
    elif it == "documentaire":
        c["sujet"] = " ".join(mots(c["sujet"]))
        if c["sujet"]:
            L = _cherche_sujet(c["sujet"], index, types={"arte", "documentaire"}, n=max_n)
            items = [_carte(e, "parle de %s" % c["sujet"]) for e in L]
            phrase = ("%d documentaire%s sur %s." % (len(items), "s" if len(items) > 1 else "", c["sujet"])) if items else "Aucun documentaire sur %s pour l'instant." % c["sujet"]
        else:
            items = (R.get("documentaires") or [])[:max_n]
            phrase = "Des documentaires pour toi."
    elif it in ("ce_soir_court", "ce_soir_long", "episode"):
        cle = {"ce_soir_court": "ce_soir_court", "ce_soir_long": "ce_soir_long", "episode": "episodes_prets"}[it]
        items = R.get(cle) or []
        if c.get("genres"):
            items = [x for x in items if set(c["genres"]) & set((_entree(x.get("id"), index) or {}).get("genres") or [])]
        items = items[:max_n]
        phrase = {"ce_soir_court": "Des films courts pas encore vus, choisis selon tes goûts.", "ce_soir_long": "De grands films pas encore vus.",
                  "episode": "Les épisodes suivants prêts à lire."}[it] if items else "Rien de prêt pour cette demande."
    elif it == "personne":
        ids = (index.get("personnes") or {}).get(c["personne"]) or []
        L = sorted([_entree(i, index) for i in ids if _entree(i, index)], key=lambda e: (e.get("ou") != "mediatheque", -(e.get("gout") or 0)))
        items = [_carte(e, "avec ou par %s" % c["personne"].title()) for e in L[:max_n]]
        phrase = "%d titre%s avec %s." % (len(L), "s" if len(L) > 1 else "", c["personne"].title())
    elif it == "saga":
        ids = _cherche_alias(c["reference"], index)
        e = _entree(ids[0], index) if ids else None
        ordre = (index.get("sagas") or {}).get(str((e or {}).get("saga_id"))) or []
        items = [_carte(_entree(j, index), "dans l'ordre de sortie") for j in ordre if _entree(j, index)][:12]
        phrase = ("La saga %s : %d films, %d dans ta médiathèque." % (e.get("saga"), len(items), len([x for x in items if x["ou"] == "mediatheque"]))) if items else None
    elif it == "sujet":
        c["sujet"] = " ".join(mots(c["sujet"])) or c["sujet"]
        L = _cherche_sujet(c["sujet"], index, n=max_n)
        items = [_carte(e, "parle de %s" % c["sujet"]) for e in L]
        phrase = ("%d titre%s sur %s." % (len(items), "s" if len(items) > 1 else "", c["sujet"])) if items else None
    elif it == "titre":
        items = [_carte(_entree(i, index), {"mediatheque": "dans ta médiathèque", "arte": "sur ARTE", "ailleurs": "pas dans ta médiathèque"}.get(_entree(i, index).get("ou")))
                 for i in c["ids"] if _entree(i, index)][:max_n]
        phrase = ("« %s » : %s." % (items[0]["titre"], items[0]["raison"])) if items else None
    if profil == "enfants":
        avant = len(items)
        items = [x for x in items if (_entree(x.get("id"), index) or {}).get("enfants", False) or x.get("enfants") is True]
        if len(items) != avant:
            phrase = ("%d titre%s adapté%s au profil Enfants." % (len(items), "s" if len(items) > 1 else "", "s" if len(items) > 1 else "")) if items else \
                "Rien d'adapté au profil Enfants pour cette demande."
    return {"intention": it, "comprise": c, "phrase": phrase, "items": items}
