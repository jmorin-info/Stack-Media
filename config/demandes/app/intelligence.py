"""pwa-suite-20261224 (lot 2) : ce que l'intelligence de la station sait, dit en mots simples sur la page.

Source : /data/intelligence/ (écrit par scripts/intelligence/*, format dans plan/INTELLIGENCE-20261224.md § 3). Lecture seule, aucune
requête vers un service, aucun indexeur. Fichier absent ou illisible : rien n'est montré.

GET /w/intel/pourquoi?type=movie|tv&tmdb=N -> {"ok", "reponse": phrase, "historique": [{"quand", "texte"}]}   « Pourquoi cette version »
GET /w/intel/journal                       -> {"ok", "lignes": [{"quand", "titre", "texte"}]}               Journal des décisions (Admin)
GET /w/intel/suite                         -> {"ok", "items": [{type, tmdb, titre, episode, poster, texte}]} « La suite est prête »
GET /w/intel/etat                          -> {"ok", "superviseur": phrase|None, "espace": phrase|None, ...}  Admin
Profil Enfants : rien (sauf la suite, filtrée sur son profil).
Les phrases sont refaites ici à partir des champs (quoi, pourquoi, mesure) : jamais de nom de release, de service ni d'indexeur à l'écran.
"""
import json, os, re, sys, threading, time

DOSSIER = os.environ.get("INTELLIGENCE_DONNEES", "/data/intelligence")
_C = {}
_V = threading.Lock()


def mod(n):
    return sys.modules.get(n)


def lire(rel):
    """JSON relu seulement quand le fichier change (date) ; None si absent ou illisible."""
    p = os.path.join(DOSSIER, rel)
    try:
        m = os.stat(p).st_mtime
    except OSError:
        return None
    with _V:
        c = _C.get(p)
        if c and c[0] == m:
            return c[1]
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    with _V:
        _C[p] = (m, d)
    return d


# ---------------------------------------------------------------- mots simples [pures]
MASQUER = re.compile(r"\s*\((?:[^()]*\b(?:C411|TorrentLeech|Prowlarr|YGG|indexeurs?|Sonarr|Radarr|Bazarr|AllDebrid|Decypharr)\b[^()]*)\)", re.I)
NOMS = re.compile(r"\b(?:C411|TorrentLeech|Prowlarr|YGG\w*|Sonarr|Radarr|Bazarr|AllDebrid|Decypharr)\b", re.I)
RELEASE = re.compile(r"\b[\w'-]+(?:\.[\w'+-]+){3,}\b")


def qualite(nom):
    """« 4K · Remux · Dolby Vision · TrueHD Atmos · VF + VO » d'après un nom de release ou un libellé de qualité ; "" si rien de lisible."""
    s = str(nom or "")
    n = s.upper().replace("_", ".")
    out = []
    if re.search(r"2160P|\bUHD\b|3840X2160|\b4K\b", n):
        out.append("4K")
    elif re.search(r"1080P|1920X1080", n):
        out.append("1080p")
    elif "720P" in n:
        out.append("720p")
    elif re.search(r"480P|576P|\bSDTV\b|\bSD\b|\bDVDRIP\b", n):
        out.append("SD")
    if "REMUX" in n:
        out.append("Remux")
    elif re.search(r"BLU-?RAY|BDRIP|\bBD\b", n):
        out.append("Blu-ray")
    elif re.search(r"\bWEB", n):
        out.append("WEB")
    elif "HDTV" in n:
        out.append("TV")
    if re.search(r"\bDV\b|DOLBY.?VISION|\bDOVI\b", n):
        out.append("Dolby Vision")
    elif re.search(r"HDR10\+|HDR10PLUS", n):
        out.append("HDR10+")
    elif "HDR" in n:
        out.append("HDR10")
    if re.search(r"TRUEHD", n):
        out.append("TrueHD Atmos" if "ATMOS" in n else "TrueHD")
    elif re.search(r"DTS[.:-]?X\b", n):
        out.append("DTS:X")
    elif re.search(r"DTS[.-]?HD[.-]?MA|DTS-HDMA|DTS\.HDMA", n):
        out.append("DTS-HD MA")
    elif re.search(r"\bDTS\b", n):
        out.append("DTS")
    elif re.search(r"\bE-?AC-?3\b|\bDDP|DD\+|DOLBY.DIGITAL.PLUS", n):
        out.append("Dolby Digital Plus" + (" Atmos" if "ATMOS" in n else ""))
    elif re.search(r"\bAC-?3\b|\bDD5|\bDD2|DOLBY.DIGITAL", n):
        out.append("Dolby Digital")
    vl = sys.modules.get("versions_lib")
    n_l = vl.partie_etiquettes(n) if vl else n   # lot F (A2) : la langue se lit après le titre et l'année
    if re.search(r"\bMULTI\b|\bVF2\b|\bVFI\b|\bVFQ\b|ENG\+FRE|FRE\+ENG", n_l):
        out.append("VF + VO")
    elif re.search(r"\bVOSTFR\b", n_l):
        out.append("VO sous-titrée")
    elif re.search(r"\bVFF\b|\bVOF\b|\bTRUEFRENCH\b|\bFRENCH\b|\(FRE\)", n_l):
        out.append("VF")
    return " · ".join(out)


def nettoyer(t):
    t = MASQUER.sub("", str(t or ""))
    t = RELEASE.sub(lambda m: qualite(m.group(0)) or "une autre version", t)
    t = NOMS.sub("", t)
    t = re.sub(r"\bdébrideur\b", "fournisseur", t)
    t = re.sub(r"\s*;\s*règle\s*:.*$", "", t)
    t = re.sub(r"\s*\(\s*\)", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ;,")
    return t


MOTIFS = {"pire": "ta version fait partie des moins bonnes : elle passera dans la file des améliorations",
          "qualite": "une meilleure qualité sera cherchée",
          "langue-inconnue": "la langue de ta version n'est pas connue : elle sera vérifiée",
          "langue": "il manque une langue (VF ou VO) : une version complète sera cherchée",
          "integrite-audio": "le son de ta version est à vérifier",
          "integrite": "ta version est à vérifier"}


def jour(q):
    try:
        return time.strftime("%d/%m", time.localtime(int(q)))
    except (TypeError, ValueError, OverflowError):
        return ""


def phrase(l):
    """Une ligne de décision -> une phrase sans jargon (datée)."""
    quoi, pq, mes = l.get("quoi") or "", str(l.get("pourquoi") or ""), str(l.get("mesure") or "")
    if not pq and l.get("ligne"):   # decisions/recent.json : seule la ligne complète « 25/12 00:31 Remplacé : … ; règle : … »
        pq = re.sub(r"\s*;\s*règle\s*:.*$", "", re.sub(r"^\d\d/\d\d \d\d:\d\d [^:]*:\s*", "", str(l["ligne"])))
    j = jour(l.get("quand"))
    le = (" le " + j) if j else ""
    if quoi == "remplace" or pq.startswith("remplacé"):
        m = re.search(r"(?:\)\s*:\s*)?([^:]*?)\s*(?:→|->)\s*([^(]+)", pq)
        av, ap = (qualite(m.group(1)), qualite(m.group(2))) if m else ("", "")
        if quoi != "remplace":
            return "En attente%s, puis remplacée : %s%s." % (le, ("de " + av + " ") if av else "", ("vers " + ap) if ap else "par une meilleure version")
        return "Remplacée%s : %s%s." % (le, (av + " → ") if av else "", ap or "une meilleure version")
    if quoi == "attente":
        m = re.search(r"motif ([\w-]+)", pq + " " + str(l.get("regle") or ""))
        if m and m.group(1) in MOTIFS:
            return "En attente%s : %s." % (le, MOTIFS[m.group(1)])
        if "langue" in pq:
            return "En attente%s : %s." % (le, MOTIFS["langue"])
        return "En attente%s d'une amélioration." % le
    if quoi == "au_mieux":
        return "Vérifiée%s : rien de mieux n'existait, ta version est gardée." % le
    if quoi == "prise":
        return "Une nouvelle version a été demandée%s." % le
    if quoi == "refus":
        return "Essai%s sans succès (version indisponible pour l'instant) : nouvel essai plus tard." % le
    if quoi == "report":
        return "Reporté%s : une meilleure version existe, mais elle n'est pas prête à être prise tout de suite." % le
    if quoi == "mesure":
        q = qualite(mes)
        return "Vérifiée%s avant d'être prise%s." % (le, (" : " + q) if q else "")
    if quoi == "existe_mieux":
        q = qualite(pq.split(":", 1)[-1])
        return "Une meilleure version existe%s%s : voir « Versions et qualité »." % (le and " (relevé du " + j + ")", (" : " + q) if q else "")
    if quoi == "a_choisir":
        return "C'est à toi de choisir%s : %s" % (le, nettoyer(pq))
    if quoi == "prepare":
        return "Préparé%s : %s." % (le, nettoyer(re.sub(r"\s*\([^)]*\)", "", pq)))
    t = nettoyer(pq or l.get("ligne") or "")
    return ("%s%s." % (t[:1].upper() + t[1:], le)) if t else ""


# ---------------------------------------------------------------- vues
def pourquoi(genre, tmdb):
    cle = "%s-%d" % ("film" if genre == "movie" else "serie", tmdb)
    d = lire("decisions/titres/%s.json" % cle)
    if not isinstance(d, dict) or not d.get("lignes"):
        return {"ok": True, "reponse": None, "historique": []}
    lignes = sorted([l for l in d["lignes"] if isinstance(l, dict)], key=lambda l: -(l.get("quand") or 0))
    hist, vus = [], set()
    for l in lignes:
        p = phrase(l)
        if p and p not in vus:
            vus.add(p)
            hist.append({"quand": l.get("quand"), "texte": p})
        if len(hist) >= 8:
            break
    return {"ok": True, "reponse": hist[0]["texte"] if hist else None, "historique": hist[1:]}


def journal(n=40):
    d = lire("decisions/recent.json")
    if not isinstance(d, dict):
        return {"ok": True, "lignes": []}
    out, vus = [], set()
    for l in sorted(d.get("lignes") or [], key=lambda l: -(l.get("quand") or 0)):
        if not str(l.get("cle") or "").startswith(("film-", "serie-")):
            continue
        p, t = phrase(l), str(l.get("titre") or "").strip()
        if p and t and t != "?" and (t, p) not in vus:
            vus.add((t, p))
            out.append({"quand": l.get("quand"), "titre": t, "texte": p})
        if len(out) >= n:
            break
    return {"ok": True, "lignes": out, "maj": d.get("maj")}


def raisons(profil):
    """{(type, tmdb): raison} des propositions, d'après usage/scores-<profil>.json (la vraie raison du score)."""
    if not re.match(r"^[a-z0-9-]{1,24}$", str(profil or "")):
        return {}
    d = lire("usage/scores-%s.json" % profil)
    out = {}
    if isinstance(d, dict):
        for x in (d.get("pour_toi") or []) + (d.get("bibliotheque") or []):
            cle, r = str(x.get("cle") or ""), x.get("raison")
            m = re.match(r"^(film|serie)-(\d+)$", cle)
            if m and r and (("movie" if m.group(1) == "film" else "tv"), int(m.group(2))) not in out:
                out[("movie" if m.group(1) == "film" else "tv", int(m.group(2)))] = nettoyer(r)
    return out


def _suite_commune(profil, poster):
    """pwa-verif-20261226 : les épisodes suivants prêts de la donnée commune (accueil.reprises), gestes récents compris ; None sans calcul de la station."""
    A, V = mod("accueil"), mod("vues")
    if not A or not V or not isinstance(A.d_(A.lire("reprises.json").get("profils")).get(profil), list) or V.de(profil) is None:
        return None
    f_ = mod("foyer")
    return {"ok": True, "maj": A.n_(A.lire("reprises.json").get("maj")), "items": [
        {"type": "tv", "tmdb": x["tmdb"], "titre": x["titre"], "episode": "S%02dE%02d" % (x["s"], x["e"]), "s": x["s"], "e": x["e"],
         "texte": x["phrase"].rstrip(".") if x["non_vus"] else "Épisode %d prêt, saison %d" % (x["e"], x["s"]), "poster": (poster(x["tmdb"]) if poster else "") or x["poster"]}
        for x in A.reprises(profil, profil == "enfants" or bool(f_ and f_.enfant(profil))) if x["suite"] and x["pret"] and x["s"] is not None]}


def suite(profil, poster=None):
    try:
        r = _suite_commune(profil, poster)
        if r is not None:
            return r
    except Exception:
        pass
    d = lire("anticiper/suite.json")
    if not isinstance(d, dict):
        return {"ok": True, "items": []}
    out = []
    for s in d.get("series") or []:
        su = s.get("suivant") or {}
        if s.get("profil") != profil or not su.get("pret") or not su.get("episode") or not s.get("tmdb"):
            continue
        m = re.match(r"S(\d+)E(\d+)", su["episode"])
        out.append({"type": "tv", "tmdb": int(s["tmdb"]), "titre": s.get("titre") or "", "episode": su["episode"],
                    "s": int(m.group(1)) if m else None, "e": int(m.group(2)) if m else None,
                    "texte": "Épisode %s prêt%s" % (("%d" % int(m.group(2))) if m else su["episode"], (", saison %d" % int(m.group(1))) if m else ""),
                    "poster": (poster(int(s["tmdb"])) if poster else "") or ""})
    return {"ok": True, "items": out, "maj": d.get("maj")}


MOIS_FR = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")


def etat():
    s = lire("superviseur.json")
    e = lire("anticiper/espace.json")
    out = {"ok": True, "superviseur": None, "espace": None, "constats": []}
    pb = sys.modules["accueil"].d_(sys.modules["accueil"].lire("espace.json")) if "accueil" in sys.modules else {}
    pb = (pb.get("phrases") if isinstance(pb.get("phrases"), dict) else {}).get("point_bas")      # phrase de la station, point bas compris
    if isinstance(s, dict):
        r = s.get("resume") or {}
        g, v = r.get("graves") or 0, r.get("a_voir") or 0
        out["superviseur"] = (      # lot Cohérence : toujours la phrase de la page ; la ligne du bilan porte des réglages en langage de machine
            "Surveillance de la station : rien d'anormal (%s)." % ("passage du " + time.strftime("%d/%m à %H:%M", time.localtime(s["quand"])) if s.get("quand") else "dernier passage")
            if not (g or v) else "Surveillance de la station : %s%s%s." % ("%d point%s grave%s" % (g, "s" * (g > 1), "s" * (g > 1)) if g else "",
                                                                             " et " if g and v else "", "%d point%s à voir" % (v, "s" * (v > 1)) if v else ""))
        out["constats"] = [{"gravite": c.get("gravite"), "titre": nettoyer(c.get("titre"))} for c in (s.get("constats") or [])
                           if c.get("gravite") in ("grave", "a_voir")][:6]
    if isinstance(e, dict):
        pr = [p for p in e.get("projection") or [] if isinstance(p, dict)]
        if e.get("ligne_bilan") and len(pr) < 2:
            out["espace"] = nettoyer(e["ligne_bilan"])
        else:
            if pr:
                a, z = pr[0], pr[-1]
                try:
                    go = lambda p: format(int(p["wd_libre_go"]), ",").replace(",", "\u202f")
                    le = lambda p: "le %s %s" % ("1er" if str(p["date"])[8:10] == "01" else int(str(p["date"])[8:10]), MOIS_FR[int(str(p["date"])[5:7]) - 1])
                    b = min(pr, key=lambda p: p["wd_libre_go"])          # lot Cohérence (2.9) : le point bas est dit s'il est plus bas qu'aujourd'hui et qu'à la fin
                    bas = " d'abord %s Go %s, puis" % (go(b), le(b)) if b["wd_libre_go"] < min(a["wd_libre_go"], z["wd_libre_go"]) - 20 else ""
                    out["espace"] = "Place libre : %s Go aujourd'hui,%s environ %s Go %s." % (go(a), bas, go(z), le(z))
                except Exception:
                    out["espace"] = None
    if isinstance(pb, str) and pb.strip():
        out["espace"] = pb.strip()
    return out


# ---------------------------------------------------------------- recherche locale (recherche_lib, sans modèle)
INTENTIONS_LOCALES = ("suite", "documentaire", "personne", "saga")


def recherche(texte, profil, force=False):
    """-> réponse de recherche_lib ou None. Sans force : seulement les intentions que les règles de l'assistant ne savent pas traiter."""
    try:
        import recherche_lib as RL
    except ImportError:
        return None
    index = lire("recherche/index.json")
    if not isinstance(index, dict):
        return None
    try:
        c = RL.comprendre(texte, index)
        if not force and c.get("intention") not in INTENTIONS_LOCALES:
            return None
        rep = lire("recherche/reponses-%s.json" % profil) if re.match(r"^[a-z0-9-]{1,24}$", str(profil or "")) else None
        r = RL.repondre(texte, profil, index, rep if isinstance(rep, dict) else {})
    except Exception:
        return None
    if not isinstance(r, dict) or not r.get("items"):
        return r if isinstance(r, dict) and r.get("phrase") else None
    return r


# ---------------------------------------------------------------- route
def _enfants(h):
    fe = sys.modules.get("filtre_enfants")      # pwa-verif-20261226 : cookie, identifiant, en-tête X-Profil ou ?profil=
    return fe.actif(h) if fe else h.profil_impose() == "enfants"


def route(h, meth, chemin):
    if not chemin.startswith("/w/intel/"):
        return False
    if meth != "GET":
        return False
    if not h.exiger_web():
        return True
    import urllib.parse as u
    q = dict(u.parse_qsl(u.urlsplit(h.path).query))
    enfants = _enfants(h)
    f_ = mod("foyer")
    try:
        qui = (f_.qui() if f_ else None) or "parent"
        if enfants and not (f_ and f_.enfant(qui)):
            qui = "enfants"
    except Exception:
        qui = "parent"
    try:
        if chemin == "/w/intel/suite":
            P = mod("portail")

            def poster(tmdb):
                try:
                    t = next((x for x in P.CTX["dispo"].titres_arr("tv") if x.get("tmdbId") == tmdb), None)
                    return P._affiche_arr(t) if t else ""
                except Exception:
                    return ""
            h.envoyer(200, suite(qui, poster if P else None))
            return True
        if enfants:
            h.envoyer(200, {"ok": False})
            return True
        if chemin == "/w/intel/pourquoi":
            if q.get("type") not in ("movie", "tv") or not str(q.get("tmdb", "")).isdigit():
                h.envoyer(400, {"ok": False})
                return True
            h.envoyer(200, pourquoi(q["type"], int(q["tmdb"])))
            return True
        if chemin == "/w/intel/journal":
            h.envoyer(200, journal())
            return True
        if chemin == "/w/intel/etat":
            h.envoyer(200, etat())
            return True
    except Exception as e:
        h.envoyer(200, {"ok": False, "message": type(e).__name__})
        return True
    h.envoyer(404, {"ok": False})
    return True
