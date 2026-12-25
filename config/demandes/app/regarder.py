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
    if t:
        return t + (" · " + v["langues"] if v.get("langues") else "")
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
                       "taille_go": go(v.get("taille")), "taille_txt": go_txt(go(v.get("taille"))), "etat": "Sur le disque" if disque else etat_lien(lien),
                       "disque": disque, "resume": resume(v, tmdb), "tier": v.get("tier") or 0, "lien_mort": (not disque) and (lien or {}).get("etat") in ("a-renouveler", "introuvable")})
    # pwa-suite-20261224 : « ce que ta chaîne en fait » (fiche image de la station), sous la ligne Image ; une phrase, sans jargon inutile
    hc = mod("homecinema")
    try:
        fi = ((hc.donnees() or {}).get("images") or {}).get(str(tmdb)) if hc else None
    except Exception:
        fi = None
    if fi and fi.get("chaine"):
        ph = re.sub(r"^Ta chaîne\s*:\s*", "", fi["chaine"])
        for l in lignes:
            l["chaine"] = ph[:1].upper() + ph[1:]
    lignes.sort(key=lambda x: (x["lien_mort"], -x["tier"], not x["disque"]))
    autre = autre_edition(c, lignes)

    ex = existante(tmdb, lignes[0] if lignes else None)
    for e in ex.get("lignes") or []:
        lignes.append(e)
    if autre:
        lignes.append(autre)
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
                    "autre": dict(cote(au), cle=au["cle"], gagne=au.get("gagne") or "", perd=au.get("perd") or "", raison=au.get("raison") or "") if au else None,
                    "decide": f["cle"] in deja or bool(au and au["cle"] in deja)})
    return {"ok": True, "genere": d.get("genere"), "films": out}


def decider(cle, decision, profil):
    if not CLE_CHOIX.match(str(cle or "")) or decision not in ("prendre", "garder"):
        return False, "Choix inconnu."
    f = next((x for x in (_json(A_CHOISIR) or {}).get("films") or [] if isinstance(x, dict) and (x.get("cle") == cle or (
        decision == "prendre" and isinstance(x.get("autre"), dict) and x["autre"].get("cle") == cle))), None)   # « prendre l'autre » : autre.cle
    if not f:
        return False, "Ce film n'attend plus de choix."
    os.makedirs(DECISIONS, exist_ok=True)
    tmp = os.path.join(os.path.dirname(DECISIONS), ".decision-%s.tmp" % cle)
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"cle": cle, "tmdb": f.get("tmdb"), "decision": decision, "profil": profil or "", "quand": int(time.time())}, fh)
    os.chmod(tmp, 0o644)
    os.replace(tmp, os.path.join(DECISIONS, cle + ".json"))
    return True, ("C'est noté : la station prendra cette version aux heures creuses ; l'actuelle ira dans la corbeille (30 jours)." if decision == "prendre"
                  else "C'est noté : tu gardes ta version actuelle.")


def route_choix(h, meth, chemin):
    if chemin not in ("/w/a-choisir", "/w/a-choisir/decision"):
        return False
    if not h.exiger_web():
        return True
    if h.profil_impose() == "enfants":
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
            ok, m = decider(c.get("cle"), c.get("decision"), qui)
        except OSError:
            ok, m = False, "Choix non enregistré : réessaie dans un moment."
        h.envoyer(200 if ok else 400, {"ok": ok, "message": m})
        return True
    h.envoyer(405, {"erreur": "méthode"})
    return True
