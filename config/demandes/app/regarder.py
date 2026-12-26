"""pwa-suite-20261224 : « Regarder » et « Versions et qualité » d'un film (demande de jmorin du 24/12 au soir).

GET /w/regarder/versions?type=movie&tmdb=N  (auth web, lecture seule, aucune requête d'indexeur)
  -> {"resume": phrase de la version lue par défaut, "versions": [une ligne par version réellement possible], "lien": état du lien de
      streaming (veille du socle), "existante": meilleure version existante chez les indexeurs (relevé de l'agent de qualité), "place": …}
Sources (toutes déjà tenues par d'autres) : fichiers de Radarr (versions.cible : mediaInfo réel), /data/liens/etat.json (socle : lien à
renouveler, renouvelé, introuvable, proposition « Garder sur le disque »), /data/qualite/versions-reelles.json (copie du relevé
config/qualite/versions-reelles/page.json, si elle est posée), /w/garder-local/etat (place). Rien n'est classé ici : l'ordre est celui de
versions_lib (score de la maison, repris de qualite_lib), la version lue par défaut est la meilleure possédée (le remux avant un IMAX de
streaming, décision de jmorin du 24/12).
"""
import json, os, re, sys, time
try:   # pwa-suite-20261224 : délai de la corbeille (14 jours), lu à un seul endroit (corbeille.py)
    import corbeille
except ImportError:   # module chargé par son chemin (essais) : corbeille.py est à côté
    import importlib.util as _iu, os as _os
    _sp = _iu.spec_from_file_location("corbeille", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "corbeille.py"))
    corbeille = _iu.module_from_spec(_sp)
    _sp.loader.exec_module(corbeille)
import pertes   # pwa-suite-20261224 (lot D) : « Tu perds : … »

LIENS = os.environ.get("LIENS_ETAT", "/data/liens/etat.json")
REELLES = os.environ.get("VERSIONS_REELLES", "/data/qualite/versions-reelles.json")
_C = {}


def mod(n):
    return sys.modules.get(n)


def _json(chemin):
    try:
        m = os.stat(chemin).st_mtime
    except OSError:
        return None
    c = _C.get(chemin)
    if c and c[0] == m:
        return c[1]
    try:
        with open(chemin, encoding="utf-8") as f:
            v = json.load(f)
    except (OSError, ValueError):
        return None
    _C[chemin] = (m, v)
    return v


# ---------------------------------------------------------------- phrases [pures]
SANS_PERTE = re.compile(r"TrueHD|DTS-HD MA|DTS-X|DTS:X|FLAC|PCM|LPCM", re.I)


LONGUES = ("Version longue", "Director's Cut", "Final Cut", "Non censurée")


def edition(v):
    """Libellé clair de l'édition du fichier (note B-6 : « Version longue (Extended) », « Director's Cut », « IMAX », « Version cinéma »)."""
    e = v.get("edition") or ""
    n = (v.get("nom") or "").lower()
    if e == "Version longue":
        m = re.search(r"extended|ultimate|uncut", n)
        return "Version longue (%s)" % m.group(0).capitalize() if m else e
    if e == "Non censurée":
        return "Version longue (Unrated)"
    return {"Cinéma": "Version cinéma"}.get(e, e)


def image(v):
    """« 4K · Dolby Vision FEL · Remux » (faits du fichier : mediaInfo et nom)."""
    src = {"Remux": "copie intégrale du disque", "WEB": "streaming", "WEBRip": "streaming", "Light": "encodage léger", "TV": "télévision"}.get(
        v.get("source_txt") or "", v.get("source_txt") or "")
    return " · ".join(x for x in (v.get("res_txt"), v.get("hdr_txt") if v.get("hdr_txt") != "SDR" else "", src) if x)


def son(v, tmdb=None):
    # pwa-suite-20261224 (cohérence, constat 2) : la piste réellement servie (pistes-audio.json, son_lib), plus la première piste de Radarr
    sl = mod("son_lib")
    t = sl.texte(tmdb) if sl and tmdb else ""
    if t:   # audit E3 : la langue dite est celle des pistes mesurées, jamais une devinette contraire
        lg = sl.langues(tmdb) if hasattr(sl, "langues") else ""
        return t + (" · " + lg if lg else "")
    a = (v.get("audio") or "").replace("DTS-X", "DTS:X")
    ok = bool(SANS_PERTE.search(a))
    spatial = "Atmos" in a or "DTS:X" in a
    morceaux = [(a + (" " + v["canaux"] if v.get("canaux") and not spatial else "")) if a else "",
                "sans perte" if ok else ("compressé" if a else ""), v.get("langues") or ""]
    return " · ".join(x for x in morceaux if x)


def go(octets):
    return round((octets or 0) / 1e9, 1)


def go_txt(g):
    return ("%s Go" % ("%.1f" % g).replace(".", ",").replace(",0", "")) if g else ""


def resume(v, tmdb=None):
    """« 4K · Dolby Vision FEL · son Atmos · 62 Go » : la ligne sous « Regarder »."""
    a = (v.get("audio") or "").replace("DTS-X", "DTS:X")
    sl = mod("son_lib")
    s = (sl.court(tmdb) if sl and tmdb else "") or ("son Atmos" if "Atmos" in a else "son DTS:X" if "DTS:X" in a else ("son " + a.split()[0]) if a else "")
    return " · ".join(x for x in (v.get("res_txt"), v.get("hdr_txt") if v.get("hdr_txt") != "SDR" else "", s, go_txt(go(v.get("taille")))) if x)


def phrase_releve(t):
    """Nom de version d'un relevé (« IMAX 2160p WEB-DL DV DDP Atmos ») -> mots de la page (« 4K · Dolby Vision · streaming · son Atmos »)."""
    n = " " + (t or "") + " "
    im = "4K" if re.search(r"2160p|\b4K\b|UHD", n, re.I) else "1080p" if "1080p" in n else ""
    h = ("Dolby Vision FEL" if re.search(r"\bFEL\b", n) else "Dolby Vision") if re.search(r"\bDV\b|DoVi|Dolby.?Vision", n, re.I) else \
        "HDR10+" if re.search(r"HDR10\+|HDR10P", n, re.I) else "HDR10" if re.search(r"\bHDR", n, re.I) else ""
    src = "copie intégrale du disque" if re.search(r"REMUX", n, re.I) else "Blu-ray" if re.search(r"BluRay|BDRip", n, re.I) else \
        "streaming" if re.search(r"WEB", n, re.I) else ""
    a = "Atmos" if "Atmos" in n else "DTS:X" if re.search(r"DTS[-:. ]?X", n) else ""
    so = ("TrueHD " + a if re.search(r"TrueHD", n, re.I) else ("son " + a) if a else "son sans perte" if re.search(r"DTS-HD|TrueHD|FLAC", n, re.I) else "").strip()
    lg = "VF + VO" if re.search(r"MULTI", n, re.I) else "VF" if re.search(r"\bFRENCH\b|\bVFF\b|\bTRUEFRENCH\b", n, re.I) else ""
    return " · ".join(x for x in (im, h, src, so, lg) if x) or "version relevée"


def etat_lien(e):
    return {"pret": "En streaming (prête)", "renouvele": "En streaming (lien renouvelé)", "a-renouveler": "En streaming (lien à renouveler)",
            "introuvable": "Lien perdu, recherche en cours"}.get((e or {}).get("etat"), "En streaming (prête)")


# ---------------------------------------------------------------- vue
def vue(tmdb):
    vs = mod("versions")
    V = mod("versions_lib")
    c = vs.cible("movie", tmdb)
    if not c.get("arr_id"):
        return {"ok": True, "dans_mediatheque": False, "versions": [], "existante": existante(tmdb, None)}
    liens = ((_json(LIENS) or {}).get("titres") or {})
    lien = liens.get("film:%d" % c["arr_id"])
    lignes = []
    for v in c["actuelles"]:
        disque = v.get("provenance") == "H"
        lignes.append({"id": v.get("id"), "possedee": True, "image": image(v), "son": son(v, tmdb), "edition": edition(v),
                       "vf_type": v.get("vf_type") or "", "vf": v.get("vf"), "vostfr": v.get("vostfr"),   # lot I : doublage en clair
                       # lot II (n° 2) : fiche technique, toujours le même ordre (Image, Son, Langues, Sous-titres, Taille et débit) ; détail replié
                       "son_seul": son(dict(v, langues=""), tmdb).split(" · VF seule")[0].split(" · VF + VO")[0].split(" · VO (")[0],
                       "langues": (mod("son_lib").langues(tmdb) if mod("son_lib") else "") or v.get("langues") or "", "sous_titres": v.get("sous_titres_txt") or "",
                       "codec": " ".join(str(x) for x in (v.get("codec"), ("%s bits" % v["bits"]) if v.get("bits") else "") if x),
                       "nom": nom_sur(v.get("nom") or ""), "taille_o": v.get("taille") or 0, "equipe": equipe(v.get("nom") or ""),
                       "taille_go": go(v.get("taille")), "taille_txt": go_txt(go(v.get("taille"))), "etat": "Sur le disque" if disque else etat_lien(lien),
                       "ajoute": str(v.get("ajoute") or "")[:19].replace("T", " "),
                       "allegee": v.get("source") == "light" or bool(getattr(mod("versions_lib"), "est_allegee", lambda n: False)(v.get("nom") or "")),   # audit F2/E8
                       "disque": disque, "resume": resume(v, tmdb), "tier": v.get("tier") or 0, "lien_mort": (not disque) and (lien or {}).get("etat") in ("a-renouveler", "introuvable")})
    # pwa-suite-20261224 : « ce que ta chaîne en fait » (fiche image de la station), sous la ligne Image ; une phrase, sans jargon inutile
    hc = mod("homecinema")
    try:
        fi = ((hc.donnees() or {}).get("images") or {}).get(str(tmdb)) if hc else None
    except Exception:
        fi = None
    ctf = chez_toi_fonctions(tmdb)
    if ctf or (fi and fi.get("chaine")):
        ph = re.sub(r"^Ta chaîne\s*:\s*", "", (fi or {}).get("chaine") or "")
        for l in lignes:   # lot V (ECARTS A1) : une phrase de résultat ; le détail technique va sous « Tout le détail »
            l["chaine"] = ctf or chez_toi(fi, l.get("son_seul") or l.get("son") or "")
            if ph:
                l["chaine_detail"] = ph[:1].upper() + ph[1:]
    if fi and fi.get("son_vo"):   # piste VO nommée par la fiche image : seulement quand le film n'est pas mesuré par pistes-audio (son_lib)
        for l in lignes:
            if l["disque"] and not str(l.get("son") or "").startswith(("VO :", "VF :")):
                l["son"] = "VO : %s" % fi["son_vo"]
    # pwa-suite-20261224 (cohérence, constat 18) : durée du fichier possédé ; édition par la mesure quand le nom est muet
    la, cine = duree_fichier(c), int(c.get("duree") or 0)
    if la and len(lignes) == 1:
        lignes[0]["duree_txt"] = hm(la)
        if lignes[0].get("taille_o"):
            lignes[0]["debit_txt"] = "environ %d Mb/s" % round(lignes[0]["taille_o"] * 8 / (la * 60) / 1e6)
        if not lignes[0]["edition"] and cine and la >= cine + 12:
            lignes[0]["edition"] = "Version longue (d'après la durée : %s au lieu de %s)" % (hm(la), hm(cine))
        elif lignes[0]["edition"].startswith(("Version longue", "Director's Cut", "Final Cut")) and cine and abs(la - cine) < 5:
            lignes[0]["edition"] += " · durée %s, celle de la version cinéma : à vérifier" % hm(la)
    lignes.sort(key=lambda x: (x["lien_mort"], -x["tier"], not x["disque"]))
    autre = autre_edition(c, lignes)

    ex = existante(tmdb, lignes[0] if lignes else None)
    for e in ex.get("lignes") or []:
        lignes.append(e)
    if autre:
        lignes.append(autre)
    if lignes and lignes[0].get("possedee"):
        # audit E2 : le sceau ne se pose que sur preuve : relevé connu, postérieur à l'arrivée du fichier, rien de mieux ; jamais sur une allégée
        p0 = lignes[0]
        recent = bool(ex.get("connue") and ex.get("releve") and (not p0.get("ajoute") or str(ex["releve"])[:19] >= p0["ajoute"]))
        p0["meilleure"] = bool(recent and not p0.get("allegee") and not any(x.get("mieux") for x in lignes[1:]))
        p0["defaut"] = True
        if p0.get("allegee"):   # audit E8 / F2 : une allégée possédée le dit, jamais « la meilleure »
            p0["ecart"] = "Version allégée : une meilleure est recherchée."
    for x in lignes:
        x.pop("ajoute", None)
    for x in lignes:
        x.pop("tier", None)
        x.pop("taille_o", None)
    li = None
    if lien:
        li = {k: lien.get(k) for k in ("etat", "message", "renouvele_le", "depuis")}
        p = lien.get("proposition") or {}
        if p:
            li["proposition"] = {k: p.get(k) for k in ("disque", "besoin_go", "reste_apres_go", "possible", "texte", "cle_garder")}
    return {"ok": True, "dans_mediatheque": True, "titre": c.get("nom"), "arr_id": c["arr_id"], "versions": lignes, "lien": li,
            "resume": lignes[0]["resume"] if lignes and lignes[0].get("possedee") else "", "existante": {k: v for k, v in ex.items() if k != "lignes"},
            "retour": retour(tmdb), "gardees": gardees_vue(tmdb, c, lignes), "choix": choix_du_film(tmdb)}


def _duree_txt(s):
    s = int(s or 0)
    return "" if not s else ("%d h %02d" % (s // 3600, s % 3600 // 60)) if s >= 3600 else "%d min" % (s // 60)


def gardees_vue(tmdb, c, lignes):
    """Lot E : versions gardées à côté (versions-gardees.json) : image, son, durée de chacune. Durée : mesurée par la sonde du téléphone si
    elle l'a déjà lue, sinon celle du fichier principal (Radarr) dite « durée du film » ; jamais inventée pour une édition différente."""
    g, vs, mob = mod("gardees"), mod("versions"), mod("mobile")
    L = g.pour(tmdb) if g else []
    if not L:
        return []
    V = mod("versions_lib")
    out = []
    for x in L:
        nom = os.path.basename(x["fichier"])
        taille = int(float(x.get("taille_go") or 0) * 1e9)
        a = V.analyser(nom, taille, c.get("duree") or 0, [], {})
        a["titre_court"] = a.get("titre_court") or V.titre_court(a)
        v = vs.enrichir(a, c, nom) if vs else {}
        v.update(edition=a.get("edition") or "", langues="")   # nom de fichier de la médiathèque : les langues n'y sont pas écrites, jamais devinées
        lg = "avec piste française" if str(x.get("version") or "").upper() == "VF" else ""
        mes = None
        try:
            with mob._LOCK:
                mes = next((s[1] for k, s in mob._SONDES.items() if k[0] == x["fichier"]), None)
        except Exception:
            mes = None
        d = (mes or {}).get("duree_s")
        out.append({"id": x["id"], "ident": g.ident(x, tmdb), "taille_go": x.get("taille_go"), "libelle": x.get("libelle") or "Autre version", "version": x.get("version") or "",
                    "image": image(v), "son": " · ".join(y for y in (son(v, None) or "non indiqué dans le nom du fichier", lg) if y), "edition": edition(dict(v, nom=nom)),
                    "taille_txt": go_txt(go(taille)), "duree_txt": _duree_txt(d) if d else ("durée du film : " + _duree_txt((c.get("duree") or 0) * 60) if c.get("duree") else ""),
                    "duree_mesuree": bool(d), "depuis": str(x.get("depuis") or "")[:10]})
    return out


# ---------------------------------------------------------------- lot D : « Revenir à ma version d'avant » (film remplacé depuis moins de 30 jours)
# Source : /data/qualite/retours.json de la station (ticket, date limite, ce que le retour fait gagner / perdre, mesuré). Fichier absent : rien.
RETOURS = os.environ.get("A_CHOISIR_RETOURS", "/data/qualite/retours.json")


def entree_retour(tmdb):
    for x in (_json(RETOURS) or {}).get("films") or []:
        if isinstance(x, dict) and str(x.get("tmdb")) == str(tmdb) and x.get("possible") and x.get("cle") == "%s-retour" % tmdb \
                and re.match(r"^[0-9]{8}-[0-9]{6}-[a-z0-9]{3,12}$", str(x.get("ticket") or "")):
            return x
    return None


def retour(tmdb, c=None):
    try:
        x = entree_retour(int(tmdb))
    except (TypeError, ValueError):
        x = None
    if not x:
        y = next((y for y in (_json(RETOURS) or {}).get("films") or [] if isinstance(y, dict) and str(y.get("tmdb")) == str(tmdb)
                  and not y.get("possible") and "gardée à côté" in str(y.get("message") or "")), None)
        if y:   # lot E (station 2d23f96) : « ton ancienne version est gardée à côté : les deux sont là » ; pas de bouton « Revenir »
            return {"possible": False, "deux": True, "message": str(y["message"])[:200]}
        return {"possible": False}
    cle = x["cle"]
    demande = os.path.exists(os.path.join(DECISIONS, cle + ".json"))
    t = x.get("texte") if isinstance(x.get("texte"), dict) else {}
    perd = x.get("perd") or ""
    return {"possible": True, "cle": cle, "ticket": x["ticket"], "demande": demande,
            "texte": "Remplacée le %s. Ta version d'avant%s est gardée dans la corbeille." % (
                x.get("remplace_le") or "?", (" (" + t["ancien"] + ")") if t.get("ancien") else ""),
            "actuelle": t.get("nouveau") or "", "jusque": "possible jusqu'au %s" % (x.get("jusqu_au") or "?"),
            "gagne": x.get("gagne") or "",
            "perte": {"elements": [] if not perd or perd.lower().startswith("rien") else [perd],
                      "ligne": perd or "Ce que le retour ferait perdre n'est pas indiqué par la station."}}


EQUIPES = os.environ.get("EQUIPES", "/data/qualite/equipes.json")


def equipe(nom):
    """Lot II (accord de jmorin du 25/12) : pastille d'équipe d'après equipes.json de l'agent de qualité ; rien si le fichier manque,
    rien pour « inconnu ». « fiable » = tient ce que son nom annonce (jamais « meilleure qualité »)."""
    d = _json(EQUIPES)
    if not d or not nom:
        return None
    g = (mod("versions_lib").analyser(nom) or {}).get("groupe") or ""
    if not g:
        return None
    L = d.get("equipes", d) if isinstance(d, dict) else d
    if isinstance(L, dict):
        L = [dict(x, nom=x.get("nom") or k) for k, x in L.items() if isinstance(x, dict)]
    e = next((x for x in L or [] if isinstance(x, dict) and str(x.get("nom") or "").lower() == g.lower()), None)
    if not e:
        return None
    import unicodedata
    note = "".join(ch for ch in unicodedata.normalize("NFD", str(e.get("note") or "").lower()) if not unicodedata.combining(ch)).replace(" ", "_").replace("-", "_")
    n = e.get("titres_verifies", e.get("nombre", e.get("n", e.get("titres"))))
    n = n if isinstance(n, int) and n > 0 else None
    if note in ("fiable",):
        return {"k": "fiable", "n": n}
    if note in ("a_verifier", "averifier", "douteuse", "ecart"):
        return {"k": "a_verifier", "n": n, "explication": str(e.get("explication") or "")[:300]}
    return None


def choix_du_film(tmdb):
    """Lot II (maquette « Versions et qualité ») : la carte « à choisir » de ce film, pour la montrer dans la feuille (Tu gagnes / Tu perds, trois actions)."""
    try:
        return next((x for x in a_choisir().get("films") or [] if str(x.get("tmdb")) == str(tmdb) and not x.get("decide")), None)
    except Exception:
        return None


def nom_sur(n):
    """Nom d'origine (replié sous « Tout le détail ») : jamais un nom d'indexeur (ceux que nomment les relevés de la station sont retirés)."""
    noms = set()
    for x in ((_json(REELLES) or {}).get("films") or {}).values():
        if isinstance(x, dict):
            noms.update(str(i) for i in (x.get("mieux_ou") or []) + ((x.get("meilleure") or {}).get("indexeurs") or []) if i)
    for i in noms:
        n = re.sub(r"(?i)[\s._\-\[(]*\b%s\b[\])]*" % re.escape(i), "", n)
    return n[:200]


def duree_fichier(c):
    try:
        mi = ((c.get("titre") or {}).get("movieFile") or {}).get("mediaInfo") or {}
        h, m, s_ = [int(float(x)) for x in str(mi.get("runTime") or "").split(":")]
        return h * 60 + m + (1 if s_ >= 30 else 0)
    except (ValueError, TypeError, AttributeError):
        return 0


def hm(minutes):
    return "%d h %02d" % divmod(int(minutes), 60) if minutes >= 60 else "%d min" % minutes


def autre_edition(c, lignes):
    """Film possédé en version longue : la version cinéma proposée à part, avec sa durée (rien n'est téléchargé d'office).
    Film possédé en version cinéma ou IMAX : rien ici (la règle B-6 prend déjà l'IMAX ou la longue au même palier ; « à choisir » sinon)."""
    p = next((x for x in lignes if x.get("defaut")), lignes[0] if lignes else None)
    if not p or not p.get("edition", "").startswith(("Version longue", "Director's Cut", "Final Cut")):
        return None
    cine = int(c.get("duree") or 0)
    la = duree_fichier(c)
    if not cine:
        return None
    return {"possedee": False, "mieux": False, "edition": "Version cinéma", "image": "", "son": "",
            "texte": "Durée %s%s" % (hm(cine), (" (la tienne : %s)" % hm(la)) if la and abs(la - cine) >= 3 else ""),
            "etat": "Proposée : rien n'est téléchargé sans ton choix (« Choisir la version »)", "autre_edition": True}


DETAIL = os.environ.get("VERSIONS_REELLES_DETAIL", "/data/qualite/versions-reelles-detail.json")


def existante(tmdb, possedee):
    """Relevé des versions réellement présentes chez les indexeurs (agent de qualité). Rien si le relevé n'est pas posé."""
    d = _json(REELLES)
    x = ((d or {}).get("films") or {}).get(str(tmdb))
    if not x:
        return {"connue": False}
    out = {"connue": True, "releve": x.get("releve"), "lignes": []}
    m = x.get("meilleure") or {}
    # audit E6 : « une meilleure existe » seulement si le relevé est postérieur à l'arrivée du fichier et si le gain est nommé
    aj = (possedee or {}).get("ajoute") or ""
    perime = bool(aj and str(x.get("releve") or "")[:19] < aj)
    if perime:
        out["connue"] = False
    det = ((_json(DETAIL) or {}).get("films") or {}).get(str(tmdb)) or {}
    gain = next((v.get("ecart") for v in det.get("versions") or [] if v.get("proposable") and v.get("ecart")
                 and any(c_ == "mieux" for c_ in (v.get("comparaison") or {}).values())), "")
    if possedee and not gain and phrase_releve(m.get("texte") or "") and phrase_releve(m.get("texte") or "") == (possedee.get("resume") or ""):
        gain = ""
    if m.get("texte") and x.get("mieux_que_possede") and not perime and (gain or not possedee):
        pr = m.get("prenable")
        out["lignes"].append({"possedee": False, "mieux": True, "texte": phrase_releve(m["texte"]), "image": "", "son": "", "edition": "IMAX" if m.get("imax") else "",
                              "etat": "Une meilleure existe, prenable" if pr else "Existe, pas encore prenable" if pr is False else "Existe (disponibilité à vérifier)",
                              "prenable": pr, "gain": gain, "ecart": ("Tu gagnes : " + gain) if gain else ""})
    im = x.get("imax") or {}
    if im.get("texte") and not im.get("disque"):
        ecart = ""
        if possedee and possedee.get("disque") and re.search(r"WEB", im["texte"], re.I):
            ecart = "IMAX (streaming) : image plus haute, son et débit inférieurs au disque"
        out["lignes"].append({"possedee": False, "mieux": False, "texte": phrase_releve(im["texte"]), "edition": "IMAX", "image": "", "son": "",
                              "etat": "Existe, prenable" if im.get("prenable") else "Existe, pas encore prenable", "prenable": im.get("prenable"),
                              "ecart": ecart})
    fr = (x.get("meilleure_fr") or {}).get("texte")
    out["meilleure_fr"] = phrase_releve(fr) if fr else None
    return out


def lien_public(lien):
    if not lien:
        return None
    li = {k: lien.get(k) for k in ("etat", "message", "renouvele_le", "depuis")}
    p = lien.get("proposition") or {}
    if p:
        li["proposition"] = {k: p.get(k) for k in ("disque", "besoin_go", "reste_apres_go", "possible", "texte", "cle_garder")}
    return li


def vue_saison(tmdb, saison):
    """pwa-suite-20261224 (lot 1) : état du lien de streaming d'une saison (clé « saison:<dossier>:Snn » de la veille des liens)."""
    liens = ((_json(LIENS) or {}).get("titres") or {})
    e = next((v for k, v in liens.items() if k.startswith("saison:") and v.get("tmdb") == tmdb and v.get("saison") == saison), None)
    return {"ok": True, "saison": saison, "lien": lien_public(e),
            "episodes_morts": (e or {}).get("episodes_morts") or 0, "episodes": (e or {}).get("episodes") or 0}


FONCTIONS = os.environ.get("FONCTIONS_DIR", "/data/fonctions")


def chez_toi_fonctions(tmdb):
    """Lot V : phrase « chez toi » préparée par l'agent des fonctions (fiches/film-<tmdb>.json, qualite.chez_toi), sans le « Chez toi : » de tête.
    Fichier absent ou illisible : rien (la phrase calculée ici sert alors)."""
    try:
        with open(os.path.join(FONCTIONS, "fiches", "film-%d.json" % int(tmdb)), encoding="utf-8") as f:
            q = (json.load(f) or {}).get("qualite")
        t = re.sub(r"^Chez toi\s*:\s*", "", str((q or {}).get("chez_toi") or "") if isinstance(q, dict) else "").strip()
        return (t[:1].upper() + t[1:]) if t else ""
    except Exception:
        return ""


def chez_toi(fi, son):
    """[pure] lot V (ECARTS A1) : ce que la TV et la barre en font, en UNE phrase (« Ta TV l'affiche en Dolby Vision, ta barre joue l'Atmos. »)."""
    im = (fi or {}).get("image") or {}
    hdr = str(im.get("hdr_format") or (fi or {}).get("court") or "")
    tv = ("Ta TV l'affiche en Dolby Vision" if re.search(r"Dolby Vision|\bDV\b", hdr) else "Ta TV l'affiche en HDR10" if re.search(r"HDR|2086", hdr) else "")
    s = str(son or "")
    barre = ("ta barre joue l'Atmos" if "Atmos" in s else "ta barre reçoit le DTS tel quel" if re.search(r"DTS", s) else "")
    if tv and barre:
        return tv + ", " + barre + "."
    if tv or barre:
        x = tv or barre
        return x[:1].upper() + x[1:] + "."
    return ""


def route(h, meth, chemin):
    if chemin != "/w/regarder/versions" or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    if h.profil_impose() == "enfants":
        h.envoyer(200, {"ok": False, "message": "Réservé aux profils adultes."})
        return True
    import urllib.parse as u
    q = dict(u.parse_qsl(u.urlsplit(h.path).query))
    if q.get("type") == "tv" and str(q.get("tmdb", "")).isdigit() and str(q.get("saison", "")).isdigit():
        h.envoyer(200, vue_saison(int(q["tmdb"]), int(q["saison"])))
        return True
    if q.get("type") != "movie" or not str(q.get("tmdb", "")).isdigit():
        h.envoyer(400, {"ok": False, "message": "type=movie&tmdb=<identifiant>"})
        return True
    try:
        h.envoyer(200, vue(int(q["tmdb"])))
    except Exception as e:
        h.envoyer(200, {"ok": False, "message": "Versions illisibles pour l'instant (%s)." % type(e).__name__})
    return True


# ---------------------------------------------------------------- « À choisir » (audit d'expert du 24/12 : remplacements qui demandent l'avis de jmorin)
# Lecture : /data/qualite/a-choisir.json, écrit par la station (forme proposée au coordinateur le 24/12) :
#   {"genere": iso, "films": [{"cle": "<tmdb>-<court identifiant de la version candidate>", "tmdb", "titre", "annee",
#     "possede": {"texte", "image", "son", "edition", "taille_go"}, "candidate": {idem},
#     "gagne": "phrase", "perd": "phrase", "raison": "phrase (règle de l'audit)"}]}
# Décision : un fichier par choix dans /data/qualite/decisions/<cle>.json (nom temporaire hors du dossier, puis renommage) :
#   {"cle", "tmdb", "decision": "prendre" | "garder", "profil", "quand": epoch}. La station l'applique (ou non) et retire le film de a-choisir.json.
A_CHOISIR = os.environ.get("A_CHOISIR", "/data/qualite/a-choisir.json")
DECISIONS = os.environ.get("A_CHOISIR_DECISIONS", "/data/qualite/decisions")
CLE_CHOIX = re.compile(r"^\d{1,9}-[A-Za-z0-9_.-]{1,64}$")


def garder_deux(x, possede):
    """Lot E (station 2d23f96) : {possible, version, libelle, explication} + la place prise (taille de ta version, qui reste à côté)."""
    g = x.get("garder_les_deux")
    if not isinstance(g, dict) or not g.get("possible"):
        return None
    t = (possede or {}).get("taille_go")
    place = ("Prend %s Go de plus sur le disque : ta version actuelle (%s Go) reste à côté de la nouvelle." % (
        str(t).replace(".", ","), str(t).replace(".", ",")) if isinstance(t, (int, float)) and t > 0 else "Ta version actuelle reste à côté de la nouvelle : sa place sur le disque reste prise.")
    return {"possible": True, "version": str(g.get("version") or "")[:40], "libelle": str(g.get("libelle") or "Garder les deux")[:60],
            "explication": str(g.get("explication") or "")[:300], "place": place}


def etats(x):
    """Contrat station (d1c9cac) : pertes mesurées, phrase à confirmer, carte « à confirmer » / « à revoir » (phrase dite telle quelle)."""
    return {"garder_les_deux": garder_deux(x, x.get("possede")), "pertes": [str(k) for k in x.get("pertes")] if isinstance(x.get("pertes"), list) else None,
            "confirmer": str(x.get("confirmer") or ""), "a_confirmer": bool(x.get("a_confirmer")), "a_revoir": str(x.get("a_revoir") or "")}


_MANQUES = {}   # lot D : cartes dont la station n'a pas fourni la comparaison (dit dans /w/a-choisir « manques », pour l'agent de qualité)


def a_choisir():
    d = _json(A_CHOISIR) or {}
    deja = set()
    try:
        deja = {f[:-5] for f in os.listdir(DECISIONS) if f.endswith(".json")}
    except OSError:
        pass
    out = []
    for f in d.get("films") or []:
        if not isinstance(f, dict) or not CLE_CHOIX.match(str(f.get("cle") or "")):
            continue
        cote = lambda x: {k: (x or {}).get(k) or "" for k in ("texte", "image", "son", "edition", "taille_go", "debit_mbits")}
        au = f.get("autre") if isinstance(f.get("autre"), dict) and CLE_CHOIX.match(str((f.get("autre") or {}).get("cle") or "")) else None
        out.append({"cle": f["cle"], "tmdb": f.get("tmdb"), "titre": f.get("titre") or "", "annee": f.get("annee"),
                    "possede": cote(f.get("possede")), "candidate": cote(f.get("candidate")),
                    "gagne": f.get("gagne") or "", "perd": f.get("perd") or "", "raison": f.get("raison") or "",
                    # pwa-suite-20261224 : face à face (remux par défaut, l'autre édition à côté avec son débit)
                    "defaut": f.get("defaut") or "", "face_a_face": f.get("face_a_face") if isinstance(f.get("face_a_face"), dict) else None,
                    "autre": dict(cote(au), cle=au["cle"], gagne=au.get("gagne") or "", perd=au.get("perd") or "", raison=au.get("raison") or "",
                                  **dict(etats(au), garder_les_deux=garder_deux(au, f.get("possede")))) if au else None,
                    **etats(f),
                    "decide": f["cle"] in deja or bool(au and au["cle"] in deja)})
        # pwa-suite-20261224 (lot D) : ce qui est PERDU, en une ligne, avant tout « Prendre » (édition IMAX, piste française, autres langues…)
        out[-1]["perte"] = pertes.carte(f.get("possede"), f.get("candidate"), f.get("perd"), f.get("tmdb"), f.get("pistes"), f.get("pertes"))
        if au:
            out[-1]["autre"]["perte"] = pertes.carte(f.get("possede"), au, au.get("perd"), f.get("tmdb"), au.get("pistes"), au.get("pertes"))
        manque = out[-1]["perte"]["manque"] + ((out[-1]["autre"] or {}).get("perte") or {}).get("manque", [])
        if manque:
            _MANQUES[f["cle"]] = sorted(set(manque))
    r = {"ok": True, "genere": d.get("genere"), "films": out}
    manques = {k: v for k, v in _MANQUES.items() if any(x["cle"] == k for x in out)}
    if manques:
        r["manques"] = manques   # lot D : comparaison absente côté station (dit, pour l'agent de qualité)
    return r


def revenir(cle, profil, ticket=None):
    """Décision « revenir » (lot D) : decisions/<tmdb>-retour.json ; la station contrôle, exécute et notifie. La page n'exécute rien."""
    m = re.match(r"^(\d{1,9})-retour$", str(cle or ""))
    if not m:
        return False, "Choix inconnu."
    x = entree_retour(int(m.group(1)))
    if not x or (ticket and ticket != x["ticket"]):
        return False, "Ce retour n'est plus possible (délai passé, ou déjà fait)."
    os.makedirs(DECISIONS, exist_ok=True)
    tmp = os.path.join(os.path.dirname(DECISIONS), ".decision-%s.tmp" % cle)
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"cle": cle, "tmdb": int(m.group(1)), "decision": "revenir", "ticket": x["ticket"], "profil": profil or "", "quand": int(time.time())}, fh)
    os.chmod(tmp, 0o644)
    os.replace(tmp, os.path.join(DECISIONS, cle + ".json"))
    return True, "C'est noté : la station remet ta version d'avant et te prévient ; l'actuelle ira dans la corbeille (" + corbeille.phrase() + ")."


def decider(cle, decision, profil, ticket=None, confirme_perte=False):
    if decision == "revenir":
        return revenir(cle, profil, ticket)
    if not CLE_CHOIX.match(str(cle or "")) or decision not in ("prendre", "garder", "garder_les_deux"):
        return False, "Choix inconnu."
    f = next((x for x in (_json(A_CHOISIR) or {}).get("films") or [] if isinstance(x, dict) and (x.get("cle") == cle or (
        decision in ("prendre", "garder_les_deux") and isinstance(x.get("autre"), dict) and x["autre"].get("cle") == cle))), None)   # « prendre l'autre » : autre.cle
    if not f:
        return False, "Ce film n'attend plus de choix."
    if decision == "garder_les_deux":   # lot E : seulement si la station l'a proposé pour cette version-là
        cible_ = f if f.get("cle") == cle else f.get("autre") or {}
        if not (isinstance(cible_.get("garder_les_deux"), dict) and cible_["garder_les_deux"].get("possible")):
            return False, "« Garder les deux » n'est pas possible pour cette version."
    os.makedirs(DECISIONS, exist_ok=True)
    tmp = os.path.join(os.path.dirname(DECISIONS), ".decision-%s.tmp" % cle)
    with open(tmp, "w", encoding="utf-8") as fh:
        d = {"cle": cle, "tmdb": f.get("tmdb"), "decision": decision, "profil": profil or "", "quand": int(time.time())}
        if decision == "prendre" and confirme_perte:
            d["confirme_perte"] = True   # lot D : la feuille « Tu perds : … » a été lue et acceptée (contrat station d1c9cac)
        json.dump(d, fh)
    os.chmod(tmp, 0o644)
    os.replace(tmp, os.path.join(DECISIONS, cle + ".json"))
    return True, ("C'est noté : la station prendra cette version aux heures creuses ; l'actuelle ira dans la corbeille (" + corbeille.phrase() + ")." if decision == "prendre"
                  else "C'est noté : la station prend la nouvelle version et garde ta version actuelle à côté ; les deux seront là." if decision == "garder_les_deux"
                  else "C'est noté : tu gardes ta version actuelle.")


def _enfants(h):
    fe = sys.modules.get("filtre_enfants")      # pwa-verif-20261226 : cookie, identifiant, en-tête X-Profil ou ?profil=
    return fe.actif(h) if fe else h.profil_impose() == "enfants"


def route_choix(h, meth, chemin):
    if chemin not in ("/w/a-choisir", "/w/a-choisir/decision"):
        return False
    if not h.exiger_web():
        return True
    if _enfants(h):
        h.envoyer(200, {"ok": False, "films": [], "message": "Réservé aux profils adultes."})
        return True
    if chemin == "/w/a-choisir" and meth == "GET":
        h.envoyer(200, a_choisir())
        return True
    if chemin == "/w/a-choisir/decision" and meth == "POST":
        if not (h.headers.get("X-Requested-With") == "demandes" and "json" in h.headers.get("Content-Type", "") and h.origine_ok()):
            h.envoyer(403, {"ok": False, "message": "requête refusée"})
            return True
        c = h.corps_json() or {}
        f_ = mod("foyer")
        qui = ""
        try:
            qui = f_.qui() if f_ else ""
        except Exception:
            pass
        try:
            ok, m = decider(c.get("cle"), c.get("decision"), qui, str(c.get("ticket") or "") or None, c.get("confirme_perte") is True)
        except OSError:
            ok, m = False, "Choix non enregistré : réessaie dans un moment."
        h.envoyer(200 if ok else 400, {"ok": ok, "message": m})
        return True
    h.envoyer(405, {"erreur": "méthode"})
    return True
