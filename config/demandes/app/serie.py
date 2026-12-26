# -*- coding: utf-8 -*-
"""serie : fiche d'une série, qualité par saison (pwa-suite-20261224, lot A ; maquette plan/maquettes-versions-20261225/fiche-serie.html).

Lecture seule, aucune requête vers un indexeur, la box ou la TV :
  - /data/qualite/series-releve.json (écrit par la station : une ligne par épisode, agrégat par saison, repères) ;
  - la liste des séries de Sonarr déjà en mémoire (dispo.titres_arr) pour passer du TMDb à la série du relevé ;
  - le journal de visionnage de la station (retro.evenements) pour l'épisode suivant quand la box ne le dit pas (pause, autre profil).
Routes : GET /w/serie/saisons?tmdb=N -> {ok, titre, saisons[], total{saisons, presents, diffuses}, suivant, releve} ;
  GET /w/serie/episodes?tmdb=N&saison=S -> {ok, tmdb, saison, episodes{"<e>": {ft[[terme, valeur, précision]], langues_connues}}, releve} (présents seulement).
Repères (un seul, en mots) : « Absente », « Incomplète », « En cours », « Mélangée », « En dessous du reste ». Saison 0 (spéciaux) ignorée."""
import json, os, re, sys, threading, time

RELEVE = os.environ.get("SERIES_RELEVE", "/data/qualite/series-releve.json")
CTX = {}
_MEMO = {"m": None, "d": None}
_VERROU = threading.Lock()

LANGUES = {"fre": "français", "fra": "français", "eng": "anglais", "jpn": "japonais", "spa": "espagnol", "ita": "italien", "ger": "allemand",
           "deu": "allemand", "kor": "coréen", "rus": "russe", "hin": "hindi", "dan": "danois", "swe": "suédois", "nor": "norvégien",
           "por": "portugais", "chi": "chinois", "zho": "chinois", "tam": "tamoul", "tel": "télougou", "nld": "néerlandais", "dut": "néerlandais"}
RANG = {"4K": 4, "1080p": 3, "720p": 2, "SD": 1}
SOURCES = {"WEB": "streaming (WEB)", "TV": "télévision", "DVD": "DVD", "Blu-ray": "Blu-ray recompressé", "Remux": "copie intégrale du disque (Remux)"}


def init(ctx):
    CTX.update(ctx or {})


def releve():
    """Relevé de la station, relu quand le fichier change ; absent ou illisible : None."""
    try:
        m = os.stat(RELEVE).st_mtime
    except OSError:
        return None
    with _VERROU:
        if _MEMO["m"] == m:
            return _MEMO["d"]
    try:
        with open(RELEVE, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict) or not isinstance(d.get("series"), dict):
            d = None
    except (OSError, ValueError):
        d = None
    with _VERROU:
        _MEMO.update(m=m, d=d)
    return d


# ---------------------------------------------------------------- textes [purs]
def image_txt(x):
    """« 480p TV » -> ('SD', 'télévision') ; « 2160p WEB Dolby Vision » -> ('4K · Dolby Vision', 'streaming (WEB)') ; None -> ('', '')."""
    s = str(x or "").strip()
    if not s:
        return "", ""
    m = re.match(r"(\d{3,4})p", s)
    h = int(m.group(1)) if m else 0   # 4K dès 1200 lignes : une image 4K large, sans ses bandes noires, fait 1608 à 1920 lignes (une 1080p n'en a jamais plus de 1088)
    res = "4K" if h >= 1200 else "1080p" if h >= 1000 else "720p" if h >= 700 else "SD" if h else ""
    if "Dolby Vision" in s:
        res += " · Dolby Vision"
    elif "HDR" in s:
        res += " · HDR"
    src = next((v for k, v in SOURCES.items() if re.search(r"\b%s\b" % re.escape(k), s)), "")
    return res.strip(" ·"), src


def palier(x):
    """Palier d'image en mots, pour comparer et regrouper (4K, 1080p, 720p, SD)."""
    return image_txt(x)[0].split(" · ")[0]


def son_txt(x):
    """« DD+ 5.1 » -> « Dolby Digital Plus 5.1 » ; « Autre 2 » -> « stéréo » ; « Sans perte 5.1 » -> « sans perte 5.1 »."""
    s = str(x or "").strip()
    if not s:
        return ""
    m = re.match(r"(.*?)\s*(\d(?:\.\d)?)$", s)
    nom, can = (m.group(1), m.group(2)) if m else (s, "")
    can_t = {"1": "mono", "2": "stéréo", "2.0": "stéréo"}.get(can, can)
    nom = {"DD+": "Dolby Digital Plus", "DD+ Atmos": "Dolby Digital Plus Atmos", "Autre": "", "Sans perte": "sans perte"}.get(nom, nom)
    return (nom + " " + can_t).strip() + (" · sans perte" if nom.startswith("TrueHD") else "")


def langues_txt(codes):
    """['eng', 'fre'] -> « français et VO (anglais) » ; ['fre'] -> « français seulement » ; [] -> « langue non étiquetée »."""
    c = [str(x) for x in (codes or []) if x]
    fr = any(x in ("fre", "fra") for x in c)
    vo = [LANGUES.get(x, x) for x in c if x not in ("fre", "fra")]
    vo = list(dict.fromkeys(vo))
    if fr and vo:
        return "français et VO (%s)" % ", ".join(vo[:2])
    if fr:
        return "français seulement"
    if vo:
        return "VO (%s), pas de français" % ", ".join(vo[:2])
    return "langue non étiquetée"


def plages(nums):
    """[1, 2, 3, 5, 7, 8] -> « 1 à 3, 5, 7 et 8 »."""
    n = sorted(set(int(x) for x in nums))
    morceaux, i = [], 0
    while i < len(n):
        j = i
        while j + 1 < len(n) and n[j + 1] == n[j] + 1:
            j += 1
        morceaux += [str(n[i])] if i == j else [str(n[i]), str(n[j])] if j == i + 1 else ["%d à %d" % (n[i], n[j])]
        i = j + 1
    if len(morceaux) > 1:
        return ", ".join(morceaux[:-1]) + " et " + morceaux[-1]
    return morceaux[0] if morceaux else ""


def go_txt(x):
    if x < 1:
        return "%d Mo" % max(1, round(x * 1000))
    return ("%.1f" % x).replace(".", ",").replace(",0", "") + " Go" if x < 1000 else ("%.2f" % (x / 1000)).replace(".", ",") + " To"


def ep_pluriel(n):
    return "%d épisode%s" % (n, "s" if n > 1 else "")


# ---------------------------------------------------------------- une saison [pure]
def saison(sa):
    """Agrégat du relevé -> carte de la page. Bande : H meilleure qualité de la saison, B en dessous, M pas chez toi, A pas encore diffusé."""
    eps = sorted(sa.get("episodes") or [], key=lambda e: e.get("e") or 0)
    presents = [e for e in eps if e.get("etat") in ("au_niveau", "dessous")]
    meilleur = max((RANG.get(palier(e.get("image")), 0) for e in presents), default=0)
    bande = "".join("A" if e.get("etat") == "a_venir" else "M" if str(e.get("etat", "")).startswith("absent") else
                    "B" if (e.get("etat") == "dessous" and not meilleur) or RANG.get(palier(e.get("image")), 0) < meilleur else "H" for e in eps)
    absents = [e["e"] for e in eps if str(e.get("etat", "")).startswith("absent")]
    a_venir = [e["e"] for e in eps if e.get("etat") == "a_venir"]
    diffuses = len(eps) - len(a_venir)
    n = int(sa.get("saison") or 0)
    out = {"n": n, "nb": len(eps), "diffuses": diffuses, "presents": len(presents), "manquants": len(absents), "a_venir": len(a_venir),
           "bande": bande, "episodes_presents": [e["e"] for e in presents]}
    if not presents:
        out.update(repere="Absente" if diffuses else "À venir", absente=True,
                   l2="Pas dans ta médiathèque" if diffuses else "Pas encore diffusée",
                   demander=bool(diffuses))
        return out
    # qualité : palier par épisode présent
    par_palier = {}
    for e in presents:
        par_palier.setdefault(palier(e.get("image")) or "inconnue", []).append(e["e"])
    img, src = image_txt(sa.get("image"))
    son = son_txt(sa.get("son"))
    lg = langues_txt(sa.get("langues"))
    if len(par_palier) > 1:
        tri = sorted(par_palier.items(), key=lambda kv: -len(kv[1]))
        l2 = ", ".join("%s pour %d" % (p if p != "inconnue" else "qualité inconnue", len(v)) for p, v in tri) + (" · " + lg if lg else "")
        melange = ", ".join("épisode%s %s en %s" % ("s" if len(v) > 1 else "", plages(v), p if p != "inconnue" else "qualité inconnue")
                            for p, v in sorted(par_palier.items(), key=lambda kv: min(kv[1])))
        melange = melange[0].upper() + melange[1:] + "."
    else:
        l2 = " · ".join(x for x in (img or "qualité inconnue", son, lg) if x)
        melange = ""
    out["l2"] = l2
    # repère : un seul, par ordre de priorité
    rep, phrase = None, ""
    if absents:
        rep = "Incomplète"
        phrase = ("Manquent les épisodes %s." if len(absents) > 1 else "Manque l'épisode %s.") % plages(absents)
    elif a_venir:
        rep = "En cours"
        phrase = "Saison en cours de diffusion : %s pas encore diffusé%s." % (ep_pluriel(len(a_venir)), "s" if len(a_venir) > 1 else "")
    elif sa.get("repere") == "Mélangée" or melange:
        rep = "Mélangée"
        phrase = melange or "Qualité différente selon les épisodes."
    elif sa.get("repere") == "En dessous du reste":
        rep = "En dessous du reste"
        phrase = "Qualité en dessous des autres saisons de la série."
    if rep in ("Incomplète", "En cours") and melange:
        phrase += " " + melange
    out.update(repere=rep, phrase=phrase, chercher=len(absents) if absents else 0)
    out["rang_max"] = meilleur
    # fiche technique
    pire = image_txt(sa.get("image_pire"))[0] if sa.get("image_pire") and sa.get("image_pire") != sa.get("image") else ""
    taille = sum(float(e.get("taille_go") or 0) for e in presents)
    stfr = sa.get("st_fr")
    img_ft = img or "Qualité inconnue"
    if len(par_palier) > 1:
        img_ft = ", ".join("%s pour %d" % (p if p != "inconnue" else "inconnue", len(v)) for p, v in sorted(par_palier.items(), key=lambda kv: -RANG.get(kv[0], 0)))
        pire = ""
    ft = [["Image", img_ft, ("Le moins bon : %s · " % pire if pire else "") + (src[0].upper() + src[1:] if src else "")],
          ["Son", son[0].upper() + son[1:] if son else "Non relevé", "Piste principale" if son else ""],
          ["Langues", lg[0].upper() + lg[1:], ("Pas sur tous les épisodes : %s" % ", ".join(LANGUES.get(x, x) for x in sa["langues_partielles"]))
           if sa.get("langues_partielles") else ""]]
    if isinstance(stfr, int):
        ft.append(["Sous-titres", ("Français dans le fichier : %d sur %d" % (stfr, len(presents))) if stfr else "Pas de sous-titres français dans le fichier",
                   "Ceux posés à côté du fichier ne sont pas comptés"])
    if taille:
        ft.append(["Taille", go_txt(taille), "%s · %s par épisode" % (ep_pluriel(len(presents)), go_txt(taille / len(presents)))])
    out["ft"] = ft
    return out


def vue_releve(serie):
    """Série du relevé -> {saisons, total} (saison 0 ignorée)."""
    S = [saison(sa) for sa in sorted(serie.get("saisons") or [], key=lambda x: x.get("saison") or 0) if (sa.get("saison") or 0) > 0]
    haut = max((s.get("rang_max") or 0 for s in S), default=0)
    nom = {v: k for k, v in RANG.items()}
    for s in S:   # « En dessous du reste » : la meilleure qualité de la saison est sous la meilleure de la série (le relevé ne le dit pas toujours)
        if s.get("presents") and s.get("repere") is None and 0 < (s.get("rang_max") or 0) < haut:
            s.update(repere="En dessous du reste", phrase="Qualité en dessous des autres saisons : la meilleure est en %s." % nom[haut])
        elif s.get("repere") == "En dessous du reste" and haut:
            s["phrase"] = "Qualité en dessous des autres saisons : la meilleure est en %s." % nom[haut]
        tot = {"saisons": len(S), "chez_toi": sum(1 for s in S if s["presents"]), "presents": sum(s["presents"] for s in S),
           "diffuses": sum(s["diffuses"] for s in S)}
    return {"saisons": S, "total": tot}


def suivant(S, vus):
    """[pur] S : saisons de vue_releve ; vus : liste de (s, e, termine) dans l'ordre du journal (le plus récent en dernier).
    -> {s, e, pret, entame} : l'épisode entamé, sinon celui d'après le dernier vu ; None si rien n'a été regardé."""
    if not vus:
        return None
    s, e, termine = vus[-1]
    if not termine:
        return {"s": s, "e": e, "entame": True, "pret": any(x["n"] == s and e in x["episodes_presents"] for x in S)}
    ordre = []
    for x in S:
        for i, c in enumerate(x["bande"]):
            ordre.append((x["n"], i + 1, c))
    apres = [t for t in ordre if (t[0], t[1]) > (s, e)]
    if not apres:
        return None
    t = apres[0]
    return {"s": t[0], "e": t[1], "entame": False, "pret": t[2] in "HB", "a_venir": t[2] == "A"}


# ---------------------------------------------------------------- un épisode [pur]
def _maj(t):
    return t[:1].upper() + t[1:]


def fiche_episode(e):
    """Ligne du relevé -> {ft, langues_connues} pour le détail d'un épisode présent ; None sinon (absent, à venir, ligne illisible)."""
    if not isinstance(e, dict) or e.get("etat") not in ("au_niveau", "dessous"):
        return None
    codes = lambda k: [x for x in e[k] if isinstance(x, str) and x] if isinstance(e.get(k), list) else []
    img, src = image_txt(e.get("image"))
    ft = [["Image", img or "Qualité inconnue", " · ".join(x for x in (_maj(src), "En dessous du reste de la saison" if e["etat"] == "dessous" else "",
                                                                 "D'après le nom du fichier" if img and e.get("image_mesuree") is False else "") if x)]]
    son = son_txt(e.get("son"))
    if son:
        ft.append(["Son", _maj(son), ""])
    lg, ent = codes("langues"), codes("langues_entendues")
    vo = list(dict.fromkeys(LANGUES.get(x, x) for x in lg or ent if x not in ("fre", "fra")))
    ft.append(["Langues", _maj(langues_txt(lg or ent)), " · ".join(x for x in (
        "Aussi : " + ", ".join(vo[2:]) if len(vo) > 2 else "",
        "Vérifié à l'écoute : " + ", ".join(dict.fromkeys(LANGUES.get(x, x) for x in ent)) if ent else "") if x)])
    fr, ext = e.get("st_fr"), e.get("st_fr_externe")
    if isinstance(fr, bool) or ext is True:
        ft.append(["Sous-titres", "Français" if fr or ext else "Pas de sous-titres français", "Dans un fichier à part" if ext is True else "Dans le fichier" if fr else ""])
    t = e.get("taille_go")
    if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0:
        ft.append(["Taille", go_txt(t), ""])
    return {"ft": ft, "langues_connues": bool(lg or ent)}


# ---------------------------------------------------------------- lecture
def _serie_du_releve(tmdb):
    L = sys.modules.get("series_tele")
    if L and L.est(tmdb):   # lot Télé (26/12) : série sans TMDb, relevé de la télé
        return L.pour_serie(tmdb)
    r = releve()
    if not r:
        return None, None
    d = CTX.get("dispo") or sys.modules.get("dispo")
    sonarr = None
    try:
        sonarr = next((x for x in d.titres_arr("tv") if x.get("tmdbId") == tmdb), None) if d else None
    except Exception:
        sonarr = None
    if not sonarr:
        return None, r
    s = r["series"].get(str(sonarr.get("id")))
    if not s:
        s = next((v for v in r["series"].values() if v.get("tvdb") and v.get("tvdb") == sonarr.get("tvdbId")), None)
    return s, r


def _vus(tmdb, profil):
    """Journal de la station : épisodes de cette série regardés par ce profil, du plus ancien au plus récent."""
    rt = sys.modules.get("retro")
    if not rt:
        return []
    try:
        ev = rt.evenements()[0]
    except Exception:
        return []
    l = [x for x in ev if x.get("type") == "episode" and x.get("serie_tmdb") == tmdb and (x.get("qui") or "parent") == profil
         and isinstance(x.get("se"), (tuple, list)) and all(isinstance(v, int) for v in x["se"])]
    l.sort(key=lambda x: (x.get("debut") or 0, x["se"]) if x.get("debut") else (time.mktime(x["date"].timetuple()), x["se"]))
    return [(x["se"][0], x["se"][1], bool(x.get("termine"))) for x in l if x["se"][0] > 0]


def vue(tmdb, profil="parent"):
    s, r = _serie_du_releve(tmdb)
    if not s:
        return {"ok": False, "message": "Qualité par saison pas encore relevée pour cette série." if r else "Relevé par saison indisponible."}
    v = vue_releve(s)
    V = sys.modules.get("vues")
    sv = V.suivant(tmdb, profil) if V else False      # lot Cohérence : l'épisode suivant de la donnée commune (contrat « vus »)
    if sv is False:
        sv = suivant(v["saisons"], _vus(tmdb, profil))
    if sv:
        sa = next((x for x in (s.get("saisons") or []) if x.get("saison") == sv["s"]), {})
        ep = next((x for x in sa.get("episodes") or [] if x.get("e") == sv["e"]), {})
        img = image_txt(ep.get("image"))[0]
        sv["qualite"] = " · ".join(x for x in (img, son_txt(ep.get("son")), langues_txt(ep.get("langues")) if ep.get("langues") else "") if x)
        sv["source"] = "journal"
    return {"ok": True, "tmdb": tmdb, "titre": s.get("titre"), "saisons": v["saisons"], "total": v["total"], "suivant": sv,
            "releve": str(r.get("genere") or "")[:16].replace("T", " ")}


def vue_episodes(tmdb, n):
    s, r = _serie_du_releve(tmdb)
    sa = next((x for x in (s or {}).get("saisons") or [] if isinstance(x, dict) and x.get("saison") == n), None)
    if not sa:
        return {"ok": False, "message": "Qualité par épisode pas encore relevée pour cette saison." if r else "Relevé par épisode indisponible."}
    f = {str(e["e"]): fiche_episode(e) for e in sa.get("episodes") or [] if isinstance(e, dict) and isinstance(e.get("e"), int)}
    return {"ok": True, "tmdb": tmdb, "saison": n, "episodes": {k: v for k, v in f.items() if v}, "releve": str(r.get("genere") or "")[:16].replace("T", " ")}


def route(h, meth, chemin):
    if chemin not in ("/w/serie/saisons", "/w/serie/episodes") or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    import urllib.parse as u
    q = dict(u.parse_qsl(u.urlsplit(h.path).query))
    if not str(q.get("tmdb", "")).isdigit():
        h.envoyer(400, {"ok": False, "message": "tmdb=<identifiant>"})
        return True
    if chemin == "/w/serie/episodes":
        if not re.fullmatch(r"\d{1,4}", str(q.get("saison", ""))):
            h.envoyer(400, {"ok": False, "message": "saison=<numéro>"})
            return True
        try:
            h.envoyer(200, vue_episodes(int(q["tmdb"]), int(q["saison"])))
        except Exception as e:
            h.envoyer(200, {"ok": False, "message": "Épisodes illisibles pour l'instant (%s)." % type(e).__name__})
        return True
    f_ = sys.modules.get("foyer")
    profil = (f_.qui() if f_ else None) or "parent"
    try:
        h.envoyer(200, vue(int(q["tmdb"]), profil))
    except Exception as e:
        h.envoyer(200, {"ok": False, "message": "Saisons illisibles pour l'instant (%s)." % type(e).__name__})
    return True
