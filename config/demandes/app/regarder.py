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


def edition(v):
    e = v.get("edition") or ""
    return {"Director's Cut": "Version du réalisateur", "Cinéma": "Version cinéma"}.get(e, e)


def image(v):
    """« 4K · Dolby Vision FEL · Remux » (faits du fichier : mediaInfo et nom)."""
    src = {"Remux": "copie intégrale du disque", "WEB": "streaming", "WEBRip": "streaming", "Light": "encodage léger", "TV": "télévision"}.get(
        v.get("source_txt") or "", v.get("source_txt") or "")
    return " · ".join(x for x in (v.get("res_txt"), v.get("hdr_txt") if v.get("hdr_txt") != "SDR" else "", src) if x)


def son(v):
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


def resume(v):
    """« 4K · Dolby Vision FEL · son Atmos · 62 Go » : la ligne sous « Regarder »."""
    a = (v.get("audio") or "").replace("DTS-X", "DTS:X")
    s = "son Atmos" if "Atmos" in a else "son DTS:X" if "DTS:X" in a else ("son " + a.split()[0]) if a else ""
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
        lignes.append({"id": v.get("id"), "possedee": True, "image": image(v), "son": son(v), "edition": edition(v),
                       "taille_go": go(v.get("taille")), "taille_txt": go_txt(go(v.get("taille"))), "etat": "Sur le disque" if disque else etat_lien(lien),
                       "disque": disque, "resume": resume(v), "tier": v.get("tier") or 0, "lien_mort": (not disque) and (lien or {}).get("etat") in ("a-renouveler", "introuvable")})
    lignes.sort(key=lambda x: (x["lien_mort"], -x["tier"], not x["disque"]))
    ex = existante(tmdb, lignes[0] if lignes else None)
    for e in ex.get("lignes") or []:
        lignes.append(e)
    if lignes and lignes[0].get("possedee"):
        lignes[0]["meilleure"] = not any(x.get("mieux") for x in lignes[1:])
        lignes[0]["defaut"] = True
    for x in lignes:
        x.pop("tier", None)
    li = None
    if lien:
        li = {k: lien.get(k) for k in ("etat", "message", "renouvele_le", "depuis")}
        p = lien.get("proposition") or {}
        if p:
            li["proposition"] = {k: p.get(k) for k in ("disque", "besoin_go", "reste_apres_go", "possible", "texte", "cle_garder")}
    return {"ok": True, "dans_mediatheque": True, "titre": c.get("nom"), "arr_id": c["arr_id"], "versions": lignes, "lien": li,
            "resume": lignes[0]["resume"] if lignes and lignes[0].get("possedee") else "", "existante": {k: v for k, v in ex.items() if k != "lignes"}}


def existante(tmdb, possedee):
    """Relevé des versions réellement présentes chez les indexeurs (agent de qualité). Rien si le relevé n'est pas posé."""
    d = _json(REELLES)
    x = ((d or {}).get("films") or {}).get(str(tmdb))
    if not x:
        return {"connue": False}
    out = {"connue": True, "releve": x.get("releve"), "lignes": []}
    m = x.get("meilleure") or {}
    if m.get("texte") and x.get("mieux_que_possede"):
        pr = m.get("prenable")
        out["lignes"].append({"possedee": False, "mieux": True, "texte": phrase_releve(m["texte"]), "image": "", "son": "", "edition": "IMAX" if m.get("imax") else "",
                              "etat": "Une meilleure existe, prenable" if pr else "Existe, pas encore prenable" if pr is False else "Existe (disponibilité à vérifier)",
                              "prenable": pr})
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
    if q.get("type") != "movie" or not str(q.get("tmdb", "")).isdigit():
        h.envoyer(400, {"ok": False, "message": "type=movie&tmdb=<identifiant>"})
        return True
    try:
        h.envoyer(200, vue(int(q["tmdb"])))
    except Exception as e:
        h.envoyer(200, {"ok": False, "message": "Versions illisibles pour l'instant (%s)." % type(e).__name__})
    return True
