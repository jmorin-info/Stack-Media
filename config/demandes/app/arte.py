"""pwa-suite-20261224 : rubrique « Documentaires ARTE » de la page (contrat : plan/ARTE-20261224.md § 6 et § 13.3).

La page LIT les fichiers tenus par la station (/data/arte/ : catalogue.json, propositions.json, telechargements.json, introuvables.json,
images/) et DÉPOSE des demandes, un fichier JSON par demande dans /data/arte/demandes/ (nom temporaire hors du dossier, puis renommage).
Elle n'écrit rien d'autre et ne contacte jamais ARTE ni un indexeur : les images viennent de /data/arte/images/.
  GET  /w/arte                    -> rayons du profil courant, file, bibliothèque, introuvables, ce qui attend un choix
  GET  /w/arte/image/<id>.jpg     -> image locale d'un programme
  POST /w/arte/demande            -> {action, id?, hash?, titre?, annee?} ; le profil est celui de la page (foyer), jamais le corps
Profil Enfants : refusé (profils_exclus du contrat).
"""
import json, os, re, sys, time, secrets

DOSSIER = os.environ.get("ARTE_DONNEES", "/data/arte")
ID_PROG = re.compile(r"^(\d{6}-\d{3}-[A-Z]|RC-\d{6})$")
ID_IND = re.compile(r"^IND-[A-Za-z0-9_-]{1,40}$")
HASH = re.compile(r"^[A-Fa-f0-9]{32,64}$")
ACTIONS = {"telecharger", "annuler", "aime", "pas-pour-moi", "retirer-avis", "prendre", "chercher"}
ETATS = {None: "", "en-file": "Dans la file", "en-cours": "Téléchargement en cours", "attente": "En attente", "telecharge": "Dans ta médiathèque",
         "echec": "Échec après 3 essais", "refuse": "Refusé", "choix": "À choisir", "a-chercher": "Recherche cette nuit", "trouve": "Versions trouvées",
         "developpe": "Série : épisodes ajoutés à la file"}
_C = {}


def mod(n):
    return sys.modules.get(n)


def lire(nom):
    p = os.path.join(DOSSIER, nom)
    try:
        m = os.stat(p).st_mtime
    except OSError:
        return None
    c = _C.get(p)
    if c and c[0] == m:
        return c[1]
    try:
        with open(p, encoding="utf-8") as f:
            v = json.load(f)
    except (OSError, ValueError):
        return c[1] if c else None
    _C[p] = (m, v)
    return v


def jours_restants(fin, maintenant=None):
    if not fin:
        return None
    try:
        import datetime
        d = datetime.datetime.fromisoformat(str(fin).replace("Z", "+00:00"))
        return int((d.timestamp() - (maintenant or time.time())) // 86400)
    except (ValueError, TypeError):
        return None


def date_fr(fin):
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", str(fin or ""))
    return "%s/%s/%s" % (m.group(3), m.group(2), m.group(1)) if m else ""


def carte(prog, extra=None):
    """Entrée du catalogue -> ce que la page affiche (aucune URL d'ARTE : image locale seulement)."""
    if not prog:
        return None
    lg = prog.get("langues") or {}
    serie = (prog.get("serie") or {}).get("titre") if isinstance(prog.get("serie"), dict) else prog.get("serie")
    j = jours_restants(prog.get("fin"))
    c = {"id": prog.get("id"), "type": prog.get("type"), "titre": prog.get("titre") or "", "serie": serie or "",
         "sous_titre": prog.get("sous_titre") or "", "resume": prog.get("resume_long") or prog.get("resume") or "", "accroche": prog.get("accroche") or "",
         "duree": prog.get("duree_texte") or "", "theme": prog.get("theme") or "", "langues": lg.get("texte") or "",
         "annee": prog.get("annee"), "image": ("/w/arte/image/%s.jpg" % prog["id"]) if prog.get("image_locale") else "",
         "fin": date_fr(prog.get("fin")), "jours": j, "bientot_fini": j is not None and 0 <= j < 21,
         "episode": prog.get("episode") or None}
    if extra:
        c.update(extra)
    return c


def vue(profil, maintenant=None):
    cat = lire("catalogue.json") or {}
    pro = lire("propositions.json") or {}
    tel = lire("telechargements.json") or {}
    ind = lire("introuvables.json") or {}
    progs = cat.get("programmes") or {}
    P = (pro.get("profils") or {}).get(profil) or {}
    file_ = [x for x in tel.get("file") or [] if x.get("etat") != "annule"]
    etat_file = {x.get("id"): x for x in file_}
    rayons = []
    noms = pro.get("rayons") or {"nouveautes": "Nouveautés", "bientot": "Bientôt indisponibles", "pour_toi": "Pour toi"}
    for cle in ("pour_toi", "nouveautes", "bientot"):
        items = []
        for x in P.get(cle) or []:
            f = etat_file.get(x.get("id"))
            c = carte(progs.get(x.get("id")), {"raisons": x.get("raisons") or [], "etat": (f or {}).get("etat") or x.get("etat")})
            if c:
                c["etat_txt"] = ETATS.get(c["etat"], "")
                items.append(c)
        rayons.append({"cle": cle, "nom": noms.get(cle, cle), "items": items})
    choix, file_out = [], []
    for x in file_:
        c = carte(progs.get(x.get("id"))) or {"id": x.get("id"), "titre": x.get("titre") or "", "image": ""}
        c.update(etat=x.get("etat"), etat_txt=ETATS.get(x.get("etat"), x.get("etat") or ""), progression=x.get("progression"),
                 source=x.get("source") or "", raison_source=x.get("raison_source") or "", decision=x.get("decision") or "",
                 erreur=x.get("erreur") or "", profil=x.get("profil") or "")
        if x.get("etat") == "choix":
            c["autres"] = [{"hash": a.get("hash"), "titre": a.get("titre") or "", "qualite": a.get("qualite") or "", "gain": a.get("gain") or "",
                            "duree": ("%d min" % round(a["duree_s"] / 60)) if a.get("duree_s") else "",
                            "duree_arte": ("%d min" % round(a["duree_arte_s"] / 60)) if a.get("duree_arte_s") else "",
                            "taille": ("%.1f Go" % (a["taille"] / 1e9)).replace(".", ",") if a.get("taille") else ""}
                           for a in x.get("autre_montage") or [] if a.get("hash")]
            choix.append(c)
        else:
            file_out.append(c)
    biblio = []
    for b in tel.get("bibliotheque") or []:
        c = carte(progs.get(b.get("id"))) or {"id": b.get("id"), "titre": b.get("titre") or "", "image": "", "resume": b.get("resume") or ""}
        if not c.get("image") and b.get("image_locale"):
            c["image"] = "/w/arte/image/%s.jpg" % b["id"]
        c.update(titre=b.get("titre") or c.get("titre"), serie=b.get("serie") or c.get("serie") or "", source=b.get("source") or "arte",
                 qualite=b.get("qualite") or "", raison_source=b.get("raison_source") or "", garde=b.get("garde") or "",
                 decision=b.get("decision") or "", taille=("%.1f Go" % (b["taille"] / 1e9)).replace(".", ",") if b.get("taille") else "",
                 fin=date_fr(b.get("fin_droits")) or c.get("fin", ""), etat="telecharge", etat_txt="Dans ta médiathèque")
        biblio.append(c)
    introuvables = []
    for d in ind.get("demandes") or []:
        if d.get("profil") not in (None, "", profil) or d.get("etat") == "annule":
            continue
        introuvables.append({"id": d.get("id"), "titre": d.get("titre") or "", "annee": d.get("annee"), "etat": d.get("etat"),
                             "etat_txt": ETATS.get(d.get("etat"), d.get("etat") or ""), "raison_source": d.get("raison_source") or "",
                             "erreur": d.get("erreur") or "", "progression": d.get("progression"), "qualite": d.get("qualite") or "",
                             "versions": [{"hash": v.get("hash"), "titre": v.get("titre") or "", "qualite": v.get("qualite") or "",
                                           "langue": v.get("langue") or "", "taille": ("%.1f Go" % (v["taille"] / 1e9)).replace(".", ",") if v.get("taille") else "",
                                           "duree": ("%d min" % round(v["duree_s"] / 60)) if v.get("duree_s") else ""}
                                          for v in d.get("versions") or [] if v.get("hash")]})
    return {"ok": True, "disponible": bool(progs), "catalogue_du": date_fr(cat.get("genere")), "gouts": (P.get("gouts") or {}).get("origine") or "",
            "rayons": rayons, "choix": choix, "file": file_out, "bibliotheque": biblio, "introuvables": introuvables,
            "attente": tel.get("attente") or "", "place": {"utilise_go": tel.get("utilise_go"), "plafond_go": tel.get("plafond_go")}}


def valider(c):
    """Corps de la page -> demande du contrat (sans le profil), ou (None, message)."""
    a = c.get("action")
    if a not in ACTIONS:
        return None, "Action inconnue."
    if a == "chercher":
        t = str(c.get("titre") or "").strip()
        if not 2 <= len(t) <= 120:
            return None, "Titre de 2 à 120 caractères."
        d = {"action": a, "titre": t}
        an = str(c.get("annee") or "").strip()
        if an:
            if not re.fullmatch(r"(18|19|20)\d\d", an):
                return None, "Année sur quatre chiffres."
            d["annee"] = int(an)
        return d, ""
    i = str(c.get("id") or "")
    if not (ID_PROG.match(i) or (a in ("prendre", "annuler") and ID_IND.match(i))):
        return None, "Programme inconnu."
    d = {"action": a, "id": i}
    if a == "prendre":
        h = str(c.get("hash") or "")
        if not HASH.match(h):
            return None, "Version inconnue."
        d["hash"] = h
    return d, ""


def deposer(d, profil):
    d = dict(d, profil=profil)
    corps = json.dumps(d, ensure_ascii=False)
    if len(corps.encode()) >= 4096:
        return False
    nom = "page-%d-%s" % (int(time.time()), secrets.token_hex(4))
    tmp = os.path.join(DOSSIER, "demande-%s.tmp" % nom)
    os.makedirs(os.path.join(DOSSIER, "demandes"), exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(corps)
    os.chmod(tmp, 0o644)
    os.replace(tmp, os.path.join(DOSSIER, "demandes", nom + ".json"))
    return True


MESSAGES = {"telecharger": "Ajouté à la file : téléchargement aux heures creuses.", "annuler": "Annulé.", "aime": "Noté : tu aimes. Il sera gardé.",
            "pas-pour-moi": "Noté : il ne te sera plus proposé.", "retirer-avis": "Avis retiré.", "prendre": "C'est noté : cette version sera prise.",
            "chercher": "Recherche cette nuit (4 au plus par nuit). Rien n'est pris sans ton choix."}


def profil_courant(h):
    if h.profil_impose() == "enfants":
        return None
    f = mod("foyer")
    p = None
    try:
        p = f.qui() if f else None
        if f and p and f.enfant(p):
            return None
    except Exception:
        pass
    return p or "parent"


def route(h, meth, chemin):
    if not (chemin == "/w/arte" or chemin == "/w/arte/demande" or chemin.startswith("/w/arte/image/")):
        return False
    if not h.exiger_web():
        return True
    pid = profil_courant(h)
    if chemin.startswith("/w/arte/image/"):
        m = re.fullmatch(r"/w/arte/image/(\d{6}-\d{3}-[A-Z]|RC-\d{6})\.jpg", chemin)
        p = os.path.join(DOSSIER, "images", m.group(1) + ".jpg") if m else ""
        if meth != "GET" or not m or not os.path.isfile(p):
            h.envoyer(404, {"erreur": "image"})
            return True
        with open(p, "rb") as f:
            h.envoyer(200, f.read(), "image/jpeg", "private, max-age=86400")
        return True
    if pid is None:
        h.envoyer(200, {"ok": False, "enfants": True, "message": "Documentaires ARTE : profils adultes."})
        return True
    if chemin == "/w/arte" and meth == "GET":
        try:
            h.envoyer(200, vue(pid))
        except Exception as e:
            h.envoyer(200, {"ok": False, "message": "Rubrique ARTE illisible pour l'instant (%s)." % type(e).__name__})
        return True
    if chemin == "/w/arte/demande" and meth == "POST":
        if not (h.headers.get("X-Requested-With") == "demandes" and "json" in h.headers.get("Content-Type", "") and h.origine_ok()):
            h.envoyer(403, {"ok": False, "message": "requête refusée"})
            return True
        d, err = valider(h.corps_json() or {})
        if not d:
            h.envoyer(400, {"ok": False, "message": err})
            return True
        try:
            ok = deposer(d, pid)
        except OSError:
            ok = False
        h.envoyer(200, {"ok": ok, "message": MESSAGES[d["action"]] if ok else "Demande non déposée : réessaie dans un moment."})
        return True
    h.envoyer(405, {"erreur": "méthode"})
    return True
