# -*- coding: utf-8 -*-
"""notifs : centre de notifications et « Cette nuit », côté page (pwa-suite-20261224, lot Notifications ; stdlib seule).
La station écrit le journal (contrat plan/ia-autour-20261225/NOTIFICATIONS-DONNEES.md, JOURNAL-NUIT.md) ; la page LIT et n'écrit que les gestes
« lu » : un fichier par geste sous /data/intelligence/notifications/decisions/. Rien n'est jamais effacé, rien n'est envoyé.
  GET  /w/notifications?depuis=<n>  -> {ok, non_lus, total, groupes[{jour, items[…]}], suite (n suivant)|null}
  POST /w/notifications/lu          {ids[], lu: true|false} ou {tout: true} -> {ok, non_lus, nouveaux}
                                    {ouvert: true} : le centre vient d'être ouvert (la pastille repart de zéro, les « non lus » restent)
La pastille compte « nouveaux » : ce qui est apparu depuis la dernière ouverture du centre (tous appareils du profil), plus les pannes graves non
closes. Mémoire de l'ouverture : /data/profils/notifs-ouvert-<profil>.json (écrit par la page seule ; « lu » n'en dépend pas).
  GET  /w/nuit?date=AAAA-MM-JJ      -> {ok, nuit{…}|null, nuits[{nuit, libelle, texte}]}   (adultes seulement)
Regroupement : par jour ; plus de 3 éléments du même type le même jour = une ligne dépliable. Lecture tolérante : fichier absent, abîmé ou d'un
autre type = liste vide, jamais une erreur. Toutes les dates sont des nombres."""
import json, os, re, secrets, sys, time, urllib.parse

import images_loc

RACINE = os.path.dirname(os.environ.get("DEMANDES_ETAT", "/data/etat.db"))
NOTIFS = os.path.join(RACINE, "intelligence", "notifications")
NUITS = os.path.join(RACINE, "intelligence", "decisions", "nuits")
PROFIL_OK = re.compile(r"[a-z][a-z0-9-]{1,23}")
ID_OK = re.compile(r"[A-Za-z0-9_-]{3,60}")
LIEN_OK = re.compile(r"#(fiche/(movie|tv)/\d{1,9}|nuit/\d{4}-\d\d-\d\d|notifications)")
TYPES = ("sortie", "episode", "arrivee", "montee", "probleme", "info", "date", "annonce", "nuit", "ensemble", "pas_pret")   # « ensemble » : proposition « À voir ensemble » (lot ensemble2)
PLURIEL = {"sortie": "sorties", "episode": "nouveaux épisodes", "arrivee": "arrivées chez toi", "montee": "meilleures versions", "date": "dates changées",
           "annonce": "annonces", "probleme": "problèmes", "info": "nouvelles", "nuit": "nuits", "ensemble": "propositions à voir ensemble",
           "pas_pret": "soirs pas prêts"}   # vague 3, lot 15
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
PAR_PAGE = 20


def d_(x):
    return x if isinstance(x, dict) else {}


def l_(x):
    return x if isinstance(x, list) else []


def t_(x):
    return x.strip() if isinstance(x, str) else ""


def n_(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) < 1e12 else None


def lire(*ch):
    try:
        with open(os.path.join(*ch), encoding="utf-8") as f:
            return d_(json.load(f))
    except (OSError, ValueError, RecursionError):
        return {}


# ---------------------------------------------------------------- mots [pur]
def jour_txt(t, maintenant):
    a, b = time.localtime(t), time.localtime(maintenant)
    mid = lambda x: time.mktime((x.tm_year, x.tm_mon, x.tm_mday, 12, 0, 0, 0, 0, -1))
    n = round((mid(b) - mid(a)) / 86400)
    if n <= 0:
        return "Aujourd'hui"
    if n == 1:
        return "Hier"
    return "%s %s %s" % (JOURS[a.tm_wday].capitalize(), "1er" if a.tm_mday == 1 else a.tm_mday, MOIS[a.tm_mon - 1])


ESSAI = re.compile(r"^\s*\[ESSAI\]|\(EmailTest\)")   # vague3-audit : notification d'essai de la station (« ignorer ») : pas dans le centre de la page


def mots(p):
    """vague3-audit : pas d'anglais ni de nom de logiciel dans l'annonce d'une nouvelle version du système de la box."""
    p = re.sub(r"\bNouvelle release CoreELEC(?: [\w.-]+)? : Release ([\w.-]+)", r"Nouvelle version du système de la box : \1", p)
    return re.sub(r"\b[Rr]elease\b", "version", p)


NOMS_FILES = (("qualite-audit", "le contrôle de qualité"), ("intelligence-suite", "la préparation des suites"), ("qualite-inventaire", "l'inventaire de qualité"),
              ("la file des remux", "la file des copies intégrales du disque"), ("file-remux", "la file des copies intégrales du disque"))


def mots_nuit(p):
    """vague3-audit : la ligne du plafond de la nuit nomme des files de la station par leur nom interne (« qualite-audit », « intelligence-suite »)."""
    for a, b in NOMS_FILES:
        p = re.sub(r"(?<![\w-])%s(?![\w-])" % re.escape(a), b, p)
    return p


def phrase(e):
    """La phrase sans le titre répété, « S01E02 » dit « S1 · É2 »."""
    p, ti = t_(e.get("phrase")), t_(e.get("titre"))
    if ti:
        p = re.sub(r"^«\s*%s\s*»\s*:?\s*" % re.escape(ti), "", p)
    p = re.sub(r"\bS0*(\d+)E0*(\d+)\b", r"S\1 · É\2", p).replace(" ….", "…")
    p = re.sub(r"\s*\(https?://[^\s)]*\)", "", p)                                                   # audit 26/12 : pas d'adresse brute à l'écran
    p = re.sub(r"\s*\(?https?://[^\s)]*\)?|\s*\((?:h|ht|htt|https?)$", "", p)                      # vague 3 lot 12 : adresse nue, ou coupée en fin de phrase
    p = re.sub(r"\s*Ouvre la page Santé \(bouton Ouvrir\) pour le détail\.?", "", p)              # ce bouton n'existe que dans la notification du téléphone
    p = mots(p)
    return p[:1].upper() + p[1:]


def titre(e):
    """Le titre sans parenthèse d'adresse, même coupée en route (« … Release T5a (ht »)."""
    return mots(re.sub(r"\s*\((?:h|ht|htt|https?|https?:\S*)$|\s*\(https?://[^\s)]*\)", "", t_(e.get("titre")))) or "Médiathèque"


# ---------------------------------------------------------------- « lu »
def gestes(profil, depuis):
    """Gestes écrits par la page et pas encore repris par la station (le journal est recalculé quelques secondes après)."""
    d = os.path.join(NOTIFS, "decisions")
    out = []
    try:
        noms = [x for x in os.listdir(d) if x.endswith(".json")]
    except OSError:
        return []
    for n in noms:
        try:
            if os.stat(os.path.join(d, n)).st_mtime < depuis - 5:
                continue
        except OSError:
            continue
        g = lire(d, n)
        if g.get("profil") == profil and n_(g.get("quand")):
            out.append(g)
    return sorted(out, key=lambda g: g["quand"])


def appliquer(elements, G):
    for g in G:
        a, ids = g.get("action"), {x for x in l_(g.get("ids")) if isinstance(x, str)}
        for e in elements:
            if a == "tout_lu" and (n_(e.get("quand")) or 0) <= (n_(g.get("avant")) or 0) or a == "lu" and e.get("id") in ids:
                e["lu"] = True
            elif a == "non_lu" and e.get("id") in ids:
                e["lu"] = False
    return elements


def par_defaut(profil):
    """Vague 3, lot 13 (constat 4) : types coupés par défaut, seulement quand le profil n'a pas de fichier de préférences.
    Titulaire : rien ; second adulte : « nuit » (résumé de la station) ; enfant : « nuit » et « montee » (meilleures versions)."""
    f_ = sys.modules.get("foyer")
    try:
        enf = bool(f_.enfant(profil)) if f_ else profil == "enfants"
    except Exception:
        enf = profil == "enfants"
    if profil == "parent":
        return {}
    return {"nuit": False, "montee": False} if enf else {"nuit": False}


def elements(profil):
    """Éléments affichables du profil (types coupés retirés, sauf une panne grave), du plus récent au plus ancien."""
    j = lire(NOTIFS, profil + ".json")
    pref = lire(NOTIFS, "preferences", profil + ".json")
    types = d_(pref.get("types")) if pref else par_defaut(profil)
    L = []
    for e in l_(j.get("elements")):
        e = dict(d_(e))
        ty = e.get("type") if e.get("type") in TYPES else "info"
        if not ID_OK.fullmatch(t_(e.get("id"))) or not n_(e.get("quand")) or not (t_(e.get("titre")) or t_(e.get("phrase"))):
            continue
        if ESSAI.search(t_(e.get("titre"))) or ESSAI.search(t_(e.get("phrase"))):
            continue
        if types.get(ty) is False and e.get("grave") is not True:
            continue
        if e.get("fel") is True and profil != "parent":     # lot E (30/12) : l'alerte « vrai FEL » est pour Parent seul (garde de la page aussi)
            continue
        e["type"], e["lu"] = ty, e.get("lu") is True
        L.append(e)
    L.sort(key=lambda e: -e["quand"])
    return appliquer(L, gestes(profil, n_(j.get("genere")) or 0))


def ligne(e):
    g, tm = e.get("genre"), e.get("tmdb")
    aff = ""
    if g in ("movie", "tv") and isinstance(tm, int) and not isinstance(tm, bool):
        aff = images_loc.affiche(g, tm, grande=False) or (t_(e.get("affiche")) if t_(e.get("affiche")).startswith("https://") else "")
    li = t_(e.get("lien"))
    ti, ph = titre(e), phrase(e)
    if ph.rstrip(". ") and re.sub(r"^Alerte : ", "", ti).rstrip(". ") == ph.rstrip(". "):   # vague3-audit : la phrase redisait le titre mot pour mot
        ph = ""
    return {"id": e["id"], "type": e["type"], "titre": ti, "phrase": ph, "court": t_(e.get("resume_court")), "affiche": aff,
            "quand": int(e["quand"]), "lu": e["lu"], "lien": li if LIEN_OK.fullmatch(li) else "", "grave": e.get("grave") is True and e.get("clos") is not True,
            "clos": e.get("clos") is True, "retabli": e.get("retabli") is True}


def grouper(L, maintenant):
    """Par jour ; plus de 3 du même type le même jour : une ligne à déplier (à la place de la plus récente)."""
    jours, idx = [], {}
    for e in L:
        a = time.localtime(e["quand"])
        k = (a.tm_year, a.tm_yday)
        if k not in idx:
            idx[k] = {"jour": jour_txt(e["quand"], maintenant), "items": []}
            jours.append(idx[k])
        idx[k]["items"].append(ligne(e))
    for j in jours:
        n = {}
        for x in j["items"]:
            n[x["type"]] = n.get(x["type"], 0) + 1
        out, tas = [], {}
        for x in j["items"]:
            if n[x["type"]] <= 3 or x["type"] == "probleme":
                out.append(x)
            elif x["type"] in tas:
                tas[x["type"]]["items"].append(x)
            else:
                tas[x["type"]] = {"groupe": x["type"], "type": x["type"], "items": [x], "quand": x["quand"]}
                out.append(tas[x["type"]])
        for g in tas.values():
            noms = list(dict.fromkeys(x["titre"] for x in g["items"]))
            g.update(id="g-%s-%d" % (g["type"], g["quand"]), titre="%d %s" % (len(g["items"]), PLURIEL[g["type"]]), lu=all(x["lu"] for x in g["items"]),
                     phrase=", ".join(noms[:3]) + (" et %d autre%s" % (len(noms) - 3, "s" if len(noms) > 4 else "") if len(noms) > 3 else ""),
                     affiche=next((x["affiche"] for x in g["items"] if x["affiche"]), ""))
        j["items"] = out
    return jours


def page(profil, depuis=0, maintenant=None):
    L = elements(profil)
    jours, n, out, suite = grouper(L, maintenant or time.time()), 0, [], None
    for j in jours:                      # pages coupées entre deux lignes : un jour peut continuer à la page suivante
        its = []
        for x in j["items"]:
            if depuis <= n < depuis + PAR_PAGE:
                its.append(x)
            n += 1
        if its:
            out.append({"jour": j["jour"], "items": its})
    if n > depuis + PAR_PAGE:
        suite = depuis + PAR_PAGE
    return {"ok": True, "non_lus": sum(not e["lu"] for e in L), "nouveaux": nouveaux(profil, L), "total": len(L), "groupes": out, "suite": suite}


def _fichier_ouvert(profil):
    return os.path.join(RACINE, "profils", "notifs-ouvert-%s.json" % profil)


def nouveaux(profil, L):
    """Identifiants, et non dates : un élément calculé après l'ouverture mais daté d'avant reste nouveau."""
    connus = {x for x in l_(lire(_fichier_ouvert(profil)).get("ids")) if isinstance(x, str)}
    return sum(1 for e in L if e.get("grave") is True and e.get("clos") is not True or not e["lu"] and e["id"] not in connus)


def ouvrir(profil, maintenant=None):
    p = _fichier_ouvert(profil)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = "%s.%s.tmp" % (p, secrets.token_hex(4))
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"profil": profil, "quand": int(maintenant or time.time()), "ids": [e["id"] for e in elements(profil)]}, f, ensure_ascii=False)
    os.replace(tmp, p)
    return True


def noter(profil, c, maintenant=None):
    if c.get("ouvert") is True:
        return ouvrir(profil, maintenant)
    t = int(maintenant or time.time())
    if c.get("tout") is True:
        g = {"profil": profil, "action": "tout_lu", "avant": t, "quand": t}
    else:
        ids = [x for x in l_(c.get("ids")) if isinstance(x, str) and ID_OK.fullmatch(x)][:200]
        if not ids:
            return False
        g = {"profil": profil, "action": "non_lu" if c.get("lu") is False else "lu", "ids": ids, "quand": t}
    d = os.path.join(NOTIFS, "decisions")
    os.makedirs(d, exist_ok=True)
    nom = os.path.join(d, "%d-%s" % (int(time.time() * 1000), secrets.token_hex(4)))
    with open(nom + ".tmp", "w", encoding="utf-8") as f:
        json.dump(g, f, ensure_ascii=False)
    os.replace(nom + ".tmp", nom + ".json")
    return True


# ---------------------------------------------------------------- « Cette nuit »
EFFETS = (("a_toi", "À toi de choisir"), ("ameliore", "Amélioré"), ("sur_disque", "Rangé sur le disque"), ("demande", "Demandé"), ("sous_titres_trouves", "Sous-titres trouvés"),
          ("sous_titres", "Sous-titres demandés"), ("choix", "Ton choix appliqué"), ("laisse", "Laissé tel quel"))


def nuit_txt(d):
    try:
        t = time.strptime(d, "%Y-%m-%d")
    except ValueError:
        return d
    return "Nuit du %s %s %s" % (JOURS[t.tm_wday], "1er" if t.tm_mday == 1 else t.tm_mday, MOIS[t.tm_mon - 1])


def nuit(date=""):
    ix = [d_(x) for x in l_(lire(NUITS, "index.json").get("nuits"))]
    ix = [x for x in ix if re.fullmatch(r"\d{4}-\d\d-\d\d", t_(x.get("nuit")))]
    noms = [x["nuit"] for x in ix]
    if not date:
        date = next((x["nuit"] for x in ix if x.get("close") is True), noms[0] if noms else "")
    r = {"ok": True, "nuit": None, "nuits": [{"nuit": x["nuit"], "libelle": nuit_txt(x["nuit"]), "texte": t_(x.get("resume_court")), "ouverte": x.get("close") is not True} for x in ix[:30]]}
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", date) or not os.path.exists(os.path.join(NUITS, date + ".json")):
        return r
    d = lire(NUITS, date + ".json")
    res, tas, vus = d_(d.get("resume")), {}, set()
    for x in l_(d.get("decisions")):
        x = d_(x)
        ef, cle, ti = t_(x.get("effet")), t_(x.get("cle")), t_(x.get("titre"))
        m = re.fullmatch(r"(film|serie)-(\d{1,9})", cle)
        if x.get("retire") is True:                     # choix déjà réglé depuis : plus « À toi de choisir »
            continue
        if len(ti) < 2 or (ef, cle) in vus:             # titre inconnu de la station (« ? ») : compté dans la phrase, pas de ligne vide
            continue
        vus.add((ef, cle))
        g = ("movie" if m.group(1) == "film" else "tv") if m else ""
        tas.setdefault(ef, []).append({"type": g, "tmdb": int(m.group(2)) if m else 0, "titre": re.sub(r"\bS0*(\d+)E0*(\d+)\b", r"S\1 · É\2", re.sub(r"\s*\(\d{4}\)(?= S\d|$)", "", ti)),   # vague3-audit : « S01E01 » dit « S1 · É1 »
                                        "pourquoi": t_(x.get("pourquoi")),
                                       "affiche": images_loc.affiche(g, int(m.group(2)), grande=False) if m else ""})
    connus = {k for k, _ in EFFETS}
    r["nuit"] = {"nuit": date, "libelle": nuit_txt(date), "ouverte": d.get("close") is not True, "phrase": t_(res.get("phrase")) or "Nuit calme.",
                 "faits": [t_(d_(x).get("texte")) for x in l_(res.get("faits")) if t_(d_(x).get("texte"))], "laisses": [t_(d_(x).get("texte")) for x in l_(res.get("laisses")) if t_(d_(x).get("texte"))],
                 "plafond": mots_nuit(t_(d_(d.get("plafond")).get("ligne"))),
                 "groupes": [{"titre": n, "effet": k, "items": tas[k][:60]} for k, n in EFFETS if tas.get(k)] + [{"titre": "Autres", "effet": "autre", "items": sum((v for k, v in tas.items() if k not in connus), [])[:60]}] * any(k not in connus for k in tas)}
    return r


# ---------------------------------------------------------------- route
def _qui(h):
    f_ = sys.modules.get("foyer")
    p = t_(f_.qui() if f_ else "") or "parent"
    F = sys.modules.get("filtre_enfants")      # même règle que le filtre commun : « ?profil=enfants » compte aussi
    enf = h.profil_impose() == "enfants" or bool(f_ and f_.enfant(p)) or bool(F and F.actif(h))
    if enf and p == "parent":
        p = "enfants"
    return (p if PROFIL_OK.fullmatch(p) else "parent"), enf


def route(h, meth, chemin):
    if chemin not in ("/w/notifications", "/w/notifications/lu", "/w/nuit"):
        return False
    if (meth == "POST") != (chemin == "/w/notifications/lu") or meth not in ("GET", "POST"):
        return False
    if not h.exiger_web():
        return True
    p, enf = _qui(h)
    if meth == "POST":
        if not (h.headers.get("X-Requested-With") == "demandes" and "json" in (h.headers.get("Content-Type") or "") and h.origine_ok()):
            h.envoyer(403, {"ok": False, "message": "Cette demande n'a pas été comprise."})
            return True
        c = d_(h.corps_json())
        if h.headers.get("X-Essai-Navigateur") == "1":
            h.envoyer(200, {"ok": True, "simule": True, "non_lus": page(p)["non_lus"]})
            return True
        try:
            bon = noter(p, c)
        except OSError:
            h.envoyer(200, {"ok": False, "message": "Pas enregistré pour l'instant. Réessaie dans un moment."})
            return True
        r = page(p)
        h.envoyer(200 if bon else 400, {"ok": bon, "non_lus": r["non_lus"], "nouveaux": r["nouveaux"]} if bon else {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(h.path).query))
    if chemin == "/w/nuit":
        h.envoyer(200, {"ok": True, "nuit": None, "nuits": []} if enf else nuit(q.get("date", "")))
        return True
    dep = q.get("depuis", "0")
    h.envoyer(200, page(p, int(dep) if dep.isdigit() and len(dep) < 6 else 0))
    return True
