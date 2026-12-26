#!/usr/bin/env python3
"""push_lib : notifications de l'application sur le téléphone (push-20261225, amélioration n° 5 de plan/ia-autour-20261225).
Bibliothèque seule : aucune action à l'import, aucun envoi sans appel explicite de passe(..., envoyer=True).

Ce que fait ce module :
  - chiffrement de la charge utile selon la norme des notifications web (RFC 8291, aes128gcm de la RFC 8188) et signature de l'expéditeur
    (VAPID, RFC 8292), avec la seule bibliothèque `cryptography` déjà présente sur la station ; l'envoi HTTP est fait avec urllib ;
  - magasin des abonnements : un fichier par profil et par appareil, écrit par la page, relu et nettoyé ici ;
  - politique : réglages par type et heures calmes du profil (fichier de préférences du centre de notifications), file d'attente,
    regroupement (un résumé plutôt qu'une rafale), priorités (un problème passe, une meilleure version attend le résumé), résumé du jour ;
  - nettoyage des abonnements morts (réponse 404 ou 410 du service de notification), reprises sur 429 / 5xx ;
  - journal sans contenu personnel (ni titre, ni phrase, ni nom de profil, ni adresse d'envoi).

Seule sortie vers l'extérieur : le point de notification donné par l'abonnement du navigateur, et seulement s'il appartient à la liste
HOTES_ADMIS (service de notifications d'Apple). Rien n'est envoyé tant qu'aucun abonnement n'existe.
Contrat des fichiers : plan/ia-autour-20261225/push/CONTRAT.md. Toutes les dates sont des nombres (epoch, secondes)."""
import base64, hashlib, json, os, re, struct, time, urllib.error, urllib.parse, urllib.request

E = os.environ
PILE = E.get("MEDIA_STACK_RACINE", "/srv/media-stack")
DONNEES = E.get("PUSH_DONNEES", PILE + "/config/demandes/data/push")                       # écrit par la page (abonnements, essais)
NOTIFS = E.get("PUSH_NOTIFS", PILE + "/config/demandes/data/intelligence/notifications")   # journal du centre (lu seulement)
PROFILS = E.get("PUSH_PROFILS", PILE + "/config/demandes/data/profils/profils.json")
ETAT = E.get("PUSH_ETAT", "/var/lib/media-push")                                            # file, curseurs, journal
SECRET = E.get("PUSH_SECRET", PILE + "/secrets/push-vapid.json")

TYPES = ("sortie", "episode", "arrivee", "montee", "probleme", "info", "date", "annonce", "nuit")
PREFS_DEFAUT = {"types": {"sortie": True, "episode": True, "arrivee": True, "montee": True, "probleme": True, "info": False, "date": True, "annonce": True, "nuit": True},
                "calme": {"debut": "23:00", "fin": "07:30"},
                "sonner": {"sortie": True, "episode": True, "arrivee": False, "montee": False, "probleme": True, "info": False, "date": False, "annonce": False, "nuit": False},
                "resume": {"actif": True, "heure": "07:30"}}       # « resume » : ajout de ce chantier au contrat des préférences
HOTES_ADMIS = (re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)*\.push\.apple\.com$"),)
INTERVALLE_S = 300        # pas plus d'un envoi par profil toutes les 5 min (hors problème)
RAFALE = 3                # au-delà de 3 éléments en attente : un seul message qui les résume
PERIME_S = 86400          # un élément du journal vieux de plus d'un jour n'est plus poussé
RESUME_GARDE_S = 2 * 86400
VUS_GARDE_S = 40 * 86400
ESSAIS_MAX = 5
DUREE_VIE = {"probleme": 6 * 3600}          # TTL chez le service de notification ; défaut 12 h
TAILLE_FIXE = 1200        # toute charge utile est complétée à cette taille : la longueur du message ne dit rien de son contenu
TITRE_MAX, PHRASE_MAX = 60, 160
NOMS = {"sortie": ("sortie", "sorties"), "episode": ("nouvel épisode", "nouveaux épisodes"), "arrivee": ("arrivée", "arrivées"),
        "montee": ("meilleure version", "meilleures versions"), "probleme": ("problème", "problèmes"), "info": ("information", "informations"),
        "date": ("date repoussée", "dates repoussées"), "annonce": ("annonce", "annonces")}
AU_RESUME = ("montee", "date", "annonce", "nuit")     # jamais poussés seuls, quel que soit le réglage ou le conseil du centre


# ---------------------------------------------------------------- petits outils
def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def b64d(s):
    s = str(s).strip().replace("+", "-").replace("/", "_")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def lire_json(chemin, defaut=None):
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        return d if defaut is None or isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError):
        return defaut


def ecrire_json(chemin, d, mode=0o600):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = "%s.tmp%d" % (chemin, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, mode)
    os.replace(tmp, chemin)


def empreinte(texte, n=16):
    return hashlib.sha256(texte.encode()).hexdigest()[:n]


def _minutes(hhmm, defaut):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(hhmm or "").strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return defaut
    return int(m.group(1)) * 60 + int(m.group(2))


def minute_du_jour(t):
    lt = time.localtime(t)
    return lt.tm_hour * 60 + lt.tm_min


def minuit(t):
    lt = time.localtime(t)
    return int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)))


# ---------------------------------------------------------------- chiffrement (RFC 8291) et signature (RFC 8292)
def _crypto():
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return hashes, serialization, ec, utils, AESGCM, HKDF


def cle_privee(brut32):
    _, _, ec, _, _, _ = _crypto()
    return ec.derive_private_key(int.from_bytes(brut32, "big"), ec.SECP256R1())


def cle_publique_brute(privee):
    _, ser, _, _, _, _ = _crypto()
    return privee.public_key().public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint)


def nouvelle_cle():
    """-> (privée brute 32 octets, publique brute 65 octets)."""
    _, _, ec, _, _, _ = _crypto()
    k = ec.generate_private_key(ec.SECP256R1())
    return k.private_numbers().private_value.to_bytes(32, "big"), cle_publique_brute(k)


def _hkdf(sel, ikm, info, n):
    hashes, _, _, _, _, HKDF = _crypto()
    return HKDF(algorithm=hashes.SHA256(), length=n, salt=sel, info=info).derive(ikm)


def chiffrer(clair, p256dh, auth, sel=None, ephemere=None, taille=None):
    """Corps HTTP chiffré (Content-Encoding: aes128gcm) pour un abonnement (p256dh : clé publique du navigateur, 65 octets ; auth : 16 octets).
    sel et ephemere (clé privée brute de l'expéditeur pour CE message) ne se fixent que pour rejouer le vecteur de la RFC 8291.
    taille : longueur à laquelle le clair est complété (octets nuls après le délimiteur) ; None = pas de remplissage."""
    _, _, ec, _, AESGCM, _ = _crypto()
    if len(p256dh) != 65 or p256dh[0] != 4 or len(auth) != 16:
        raise ValueError("clés d'abonnement invalides")
    ua = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), p256dh)
    priv = cle_privee(ephemere) if ephemere else ec.generate_private_key(ec.SECP256R1())
    pub = cle_publique_brute(priv)
    sel = sel or os.urandom(16)
    secret = priv.exchange(ec.ECDH(), ua)
    ikm = _hkdf(auth, secret, b"WebPush: info\x00" + p256dh + pub, 32)
    cek = _hkdf(sel, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(sel, ikm, b"Content-Encoding: nonce\x00", 12)
    bourre = b"\x00" * max(0, (taille or 0) - len(clair))
    if len(clair) + len(bourre) + 17 > 4096 - 86:
        raise ValueError("charge utile trop longue")
    chiffre = AESGCM(cek).encrypt(nonce, clair + b"\x02" + bourre, None)
    return sel + struct.pack("!IB", 4096, len(pub)) + pub + chiffre


def dechiffrer(corps, privee_ua, auth):
    """Côté navigateur (essais seulement) : rend le clair d'un corps aes128gcm."""
    _, _, ec, _, AESGCM, _ = _crypto()
    sel, (rs, n) = corps[:16], struct.unpack("!IB", corps[16:21])
    pub = corps[21:21 + n]
    priv = cle_privee(privee_ua)
    secret = priv.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub))
    ikm = _hkdf(auth, secret, b"WebPush: info\x00" + cle_publique_brute(priv) + pub, 32)
    cek = _hkdf(sel, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(sel, ikm, b"Content-Encoding: nonce\x00", 12)
    clair = AESGCM(cek).decrypt(nonce, corps[21 + n:], None).rstrip(b"\x00")
    if clair[-1:] != b"\x02":
        raise ValueError("délimiteur absent")
    return clair[:-1]


def vapid(endpoint, privee_brute, contact, maintenant, duree=12 * 3600):
    """En-tête Authorization (RFC 8292) : « vapid t=<jeton signé ES256>, k=<clé publique> ». aud = origine du point de notification."""
    hashes, _, ec, utils, _, _ = _crypto()
    u = urllib.parse.urlsplit(endpoint)
    priv = cle_privee(privee_brute)
    tete = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    corps = b64u(json.dumps({"aud": "%s://%s" % (u.scheme, u.netloc), "exp": int(maintenant) + int(duree), "sub": contact},
                            separators=(",", ":")).encode())
    r, s = utils.decode_dss_signature(priv.sign(("%s.%s" % (tete, corps)).encode(), ec.ECDSA(hashes.SHA256())))
    jeton = "%s.%s.%s" % (tete, corps, b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big")))
    return "vapid t=%s, k=%s" % (jeton, b64u(cle_publique_brute(priv)))


def vapid_verifier(entete, publique_brute):
    """Essais : vérifie la signature d'un en-tête vapid avec la clé publique ; -> revendications (dict) ou lève."""
    hashes, _, ec, utils, _, _ = _crypto()
    m = re.fullmatch(r"vapid t=([\w-]+)\.([\w-]+)\.([\w-]+), k=([\w-]+)", entete)
    sig = b64d(m.group(3))
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), publique_brute)
    pub.verify(utils.encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")),
               ("%s.%s" % (m.group(1), m.group(2))).encode(), ec.ECDSA(hashes.SHA256()))
    if b64d(m.group(4)) != publique_brute:
        raise ValueError("clé publique de l'en-tête différente")
    return json.loads(b64d(m.group(2)))


def lire_secret(chemin=None):
    """-> {"privee": octets, "publique": octets, "contact": str} ou None. Ne s'affiche jamais."""
    d = lire_json(chemin or SECRET, {})
    try:
        priv = b64d(d["privee"])
        return {"privee": priv, "publique": cle_publique_brute(cle_privee(priv)), "contact": str(d.get("contact") or "")}
    except (KeyError, ValueError, TypeError):
        return None


# ---------------------------------------------------------------- profils et préférences
def profils(chemin=None):
    """-> {identifiant: {"enfant": bool}} d'après le registre de la page."""
    d = lire_json(chemin or PROFILS, {})
    return {str(p.get("id")): {"enfant": bool(p.get("enfant"))} for p in d.get("profils") or [] if isinstance(p, dict) and p.get("id")}


def preferences(profil, dossier=None):
    """Préférences du profil (contrat NOTIFICATIONS-DONNEES § 4), complétées par les défauts ; fichier absent ou abîmé : défauts."""
    d = lire_json(os.path.join(dossier or NOTIFS, "preferences", profil + ".json"), {})
    p = {}
    for bloc, defaut in PREFS_DEFAUT.items():
        lu = d.get(bloc) if isinstance(d.get(bloc), dict) else {}
        p[bloc] = {k: (lu[k] if type(lu.get(k)) is type(v) else v) for k, v in defaut.items()}
    return p


def heures_calmes(prefs, t):
    d, f = _minutes(prefs["calme"]["debut"], 23 * 60), _minutes(prefs["calme"]["fin"], 7 * 60 + 30)
    if d == f:
        return False
    m = minute_du_jour(t)
    return (m >= d or m < f) if d > f else (d <= m < f)


def decider(element, prefs, t):
    """Que faire d'un élément du journal pour l'envoi : « pousser » (tout de suite), « resume » (attend le résumé du jour) ou « rien ».
    Le conseil du centre (champ « envoi » : immediat, resume, aucun) est lu d'abord ; s'il manque, la règle d'ici s'applique : arrivée
    demandée ou « Me prévenir » (pour_toi) = tout de suite, autre arrivée = résumé, le reste selon « sonner ».
    Garde-fous appliqués dans tous les cas, au moment de l'envoi : un problème grave passe toujours ; un problème passe aussi la nuit ;
    meilleure version, date repoussée et annonce attendent toujours le résumé ; pendant les heures calmes tout le reste attend le résumé."""
    typ = element.get("type") if element.get("type") in TYPES else "info"
    if typ == "probleme" and element.get("grave") is True:
        return "pousser"
    conseil = element.get("envoi") if element.get("envoi") in ("immediat", "resume", "aucun") else None
    if conseil == "aucun" or (conseil is None and not prefs["types"].get(typ, False)):
        return "rien"
    if conseil is None:
        if typ == "arrivee" and element.get("pour_toi") in ("demander", "prevenir"):
            conseil = "immediat"
        else:
            conseil = "immediat" if prefs["sonner"].get(typ, False) else "resume"
    if typ in AU_RESUME or conseil == "resume":
        return "resume"
    if typ != "probleme" and heures_calmes(prefs, t):
        return "resume"
    return "pousser"


# ---------------------------------------------------------------- magasin des abonnements
def hote_admis(hote, en_plus=()):
    hote = (hote or "").lower()
    return any(r.fullmatch(hote) for r in HOTES_ADMIS) or hote in en_plus


def abonnement_valide(d, registre, en_plus=()):
    """-> (vrai, "") ou (faux, raison). Refuse : profil inconnu ou enfant, point de notification hors HTTPS ou hors liste, clés mal formées."""
    if not isinstance(d, dict):
        return False, "illisible"
    p = registre.get(str(d.get("profil")))
    if not p:
        return False, "profil inconnu"
    if p["enfant"]:
        return False, "profil enfant"
    try:
        u = urllib.parse.urlsplit(str(d.get("endpoint") or ""))
        if u.scheme != "https" or u.username or u.password or u.port not in (None, 443) or not hote_admis(u.hostname, en_plus):
            return False, "point de notification non admis"
        cles = d.get("cles") or {}
        chiffrer(b"x", b64d(cles.get("p256dh", "")), b64d(cles.get("auth", "")))
    except Exception:
        return False, "clés invalides"
    o = urllib.parse.urlsplit(str(d.get("origine") or ""))
    if o.scheme != "https" or not o.netloc:
        return False, "origine non HTTPS"
    return True, ""


def abonnements(dossier=None, registre=None, en_plus=()):
    """-> ({profil: [abonnement…]}, [(chemin, raison)] refusés). Un fichier par appareil : abonnements/<profil>/<appareil>.json."""
    base = os.path.join(dossier or DONNEES, "abonnements")
    registre = profils() if registre is None else registre
    bons, refuses = {}, []
    try:
        dossiers = sorted(os.listdir(base))
    except OSError:
        return bons, refuses
    for pid in dossiers:
        try:
            noms = sorted(n for n in os.listdir(os.path.join(base, pid)) if n.endswith(".json"))
        except OSError:
            continue
        for n in noms:
            ch = os.path.join(base, pid, n)
            d = lire_json(ch, {})
            ok, raison = abonnement_valide(d, registre, en_plus)
            if ok and d.get("profil") != pid:
                ok, raison = False, "profil différent du dossier"
            if ok:
                bons.setdefault(pid, []).append(dict(d, _chemin=ch, appareil=n[:-5]))
            else:
                refuses.append((ch, raison))
    return bons, refuses


def retirer_abonnement(ab):
    try:
        os.remove(ab["_chemin"])
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- messages
def _court(texte, n):
    texte = re.sub(r"\s+", " ", str(texte or "")).strip()
    return texte if len(texte) <= n else texte[:n - 1].rstrip() + "…"


def compter(elements):
    """« 2 arrivées, 3 nouveaux épisodes » : par type, dans l'ordre de TYPES ; un groupe compte pour son « nombre »."""
    n = {}
    for e in elements:
        typ = e.get("type") if e.get("type") in TYPES else "info"
        if typ == "nuit":                      # « Cette nuit » n'est pas compté : sa phrase ouvre le résumé (voir message)
            continue
        k = e.get("nombre")
        n[typ] = n.get(typ, 0) + (k if isinstance(k, int) and k > 0 else 1)
    ordre = ("probleme", "arrivee", "episode", "sortie", "date", "annonce", "montee", "info")
    return ", ".join("%d %s" % (n[t], NOMS[t][n[t] > 1]) for t in ordre if t in n)


def message(sorte, elements):
    """Message à pousser : {"type", "titre", "phrase", "cle", "lien", "nombre"}. sorte : « seul », « groupe », « resume », « essai »."""
    if sorte == "essai":
        return {"type": "info", "titre": "Médiathèque", "phrase": "Les notifications sont actives sur cet appareil.", "cle": "essai", "lien": "", "nombre": 1}
    if sorte == "seul":
        e = elements[0]
        return {"type": e.get("type") if e.get("type") in TYPES else "info", "titre": _court(e.get("titre") or "Médiathèque", TITRE_MAX),
                "phrase": _court(e.get("phrase"), PHRASE_MAX), "cle": str(e.get("cle") or ""), "lien": str(e.get("lien") or ""), "nombre": 1}
    detail = compter(elements)
    if sorte == "resume":
        nuits = sorted((e for e in elements if e.get("type") == "nuit"), key=lambda e: e.get("quand") or 0)
        if nuits:                              # « Cette nuit » et le résumé du jour : UNE seule notification, la phrase de la nuit d'abord
            court = nuits[-1].get("resume_court")              # phrase courte du centre (80 caractères au plus) d'abord ; sinon la longue, coupée
            phrase = _court(court if isinstance(court, str) and court.strip() else nuits[-1].get("phrase"), PHRASE_MAX - (len(detail) + 10 if detail else 0))
            phrase = phrase if phrase.endswith("…") else phrase.rstrip(".") + "."      # coupée : les points de suspension le disent
            return {"type": "resume", "titre": "Cette nuit", "phrase": _court(phrase + (" Aussi : %s." % detail if detail else ""), PHRASE_MAX), "cle": "resume",
                    "lien": "#notifications" if detail else str(nuits[-1].get("lien") or "#notifications"), "nombre": len(elements)}
        return {"type": "resume", "titre": "Ton résumé du jour", "phrase": _court(detail[:1].upper() + detail[1:] + ".", PHRASE_MAX), "cle": "resume",
                "lien": "#notifications", "nombre": len(elements)}
    types = {e.get("type") for e in elements}
    return {"type": "probleme" if types == {"probleme"} else "groupe", "titre": "Médiathèque",
            "phrase": _court("Du nouveau chez toi : %s." % detail, PHRASE_MAX), "cle": "groupe", "lien": "#notifications", "nombre": len(elements)}


def charge_utile(msg, origine, pastille=None):
    """JSON envoyé (chiffré) : titre court, phrase, identifiant du titre, adresse à ouvrir dans l'application, pastille. Rien d'autre.
    Forme « déclarative » (clé web_push 8030) : un iPhone récent l'affiche seul ; sinon le service worker de la page lit les mêmes champs."""
    lien = msg.get("lien") or ""
    n = {"title": msg["titre"], "body": msg["phrase"], "navigate": origine.rstrip("/") + "/" + (lien if lien.startswith("#") else ""),
         "lang": "fr", "tag": empreinte("%s|%s" % (msg["type"], msg["cle"]), 12), "data": {"id": msg["cle"], "k": msg["type"]}}
    if isinstance(pastille, int) and pastille >= 0:
        n["app_badge"] = str(pastille)
    return json.dumps({"web_push": 8030, "notification": n}, ensure_ascii=False, separators=(",", ":")).encode()


def pastille_de(journal, ouvert):
    """Nombre sur l'icône : comme la cloche de la page (notifs.nouveaux), ce qui est apparu depuis la dernière ouverture du centre, plus les pannes
    graves non closes. Centre jamais ouvert, ou journal sans liste : le total des non lus."""
    n = journal.get("non_lus") if isinstance(journal.get("non_lus"), int) else None
    ids, liste = lire_json(ouvert, {}), journal.get("elements")
    ids = ids.get("ids") if isinstance(ids, dict) else None
    if not isinstance(ids, list) or not isinstance(liste, list):
        return n
    return sum(1 for e in liste if isinstance(e, dict) and ((e.get("grave") is True and e.get("clos") is not True) or (e.get("lu") is not True and e.get("id") not in ids)))


def requete(ab, msg, secret, maintenant, pastille=None):
    """-> (adresse, en-têtes, corps chiffré) pour un abonnement. Le « Topic » remplace, chez le service de notification, un message du
    même titre pas encore remis (résumé plutôt que rafale) ; c'est une empreinte, pas un texte."""
    cles = ab["cles"]
    corps = chiffrer(charge_utile(msg, ab["origine"], pastille), b64d(cles["p256dh"]), b64d(cles["auth"]), taille=TAILLE_FIXE)
    ttl = DUREE_VIE.get(msg["type"], 12 * 3600)
    return ab["endpoint"], {"Authorization": vapid(ab["endpoint"], secret["privee"], secret["contact"], maintenant), "Content-Encoding": "aes128gcm",
                            "Content-Type": "application/octet-stream", "TTL": str(ttl), "Urgency": "high" if msg["type"] == "probleme" else "normal",
                            "Topic": b64u(hashlib.sha256(("%s|%s" % (msg["type"], msg["cle"])).encode()).digest())[:32]}, corps


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def transport_reel(adresse, entetes, corps, delai=15):
    """POST vers le point de notification : -> (code HTTP, valeur de Retry-After ou ""). 0 = pas de réponse. Aucune redirection suivie, aucun mandataire."""
    ouvreur = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SansRedirection())
    req = urllib.request.Request(adresse, data=corps, headers=entetes, method="POST")
    try:
        with ouvreur.open(req, timeout=delai) as r:
            return r.status, r.headers.get("Retry-After") or ""
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Retry-After") or ""
    except (OSError, ValueError):
        return 0, ""


# ---------------------------------------------------------------- état, journal
def lire_etat(dossier=None):
    d = lire_json(os.path.join(dossier or ETAT, "etat.json"), {})
    d.setdefault("profils", {})
    d.setdefault("reessais", [])
    return d


def journaliser(ligne, dossier=None):
    """Journal de l'envoi : heure, empreinte du profil et de l'appareil, type, nombre, code, taille. Jamais de titre, de phrase ni d'adresse."""
    ch = os.path.join(dossier or ETAT, "journal.jsonl")
    os.makedirs(os.path.dirname(ch), exist_ok=True)
    fd = os.open(ch, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(json.dumps(ligne, ensure_ascii=False, separators=(",", ":")) + "\n")


def _delai_reprise(essais, retry_after):
    try:
        ra = int(retry_after)
    except (TypeError, ValueError):
        ra = 0
    return max(60 * 2 ** essais, min(ra, 3600))


# ---------------------------------------------------------------- la passe
def trier(profil, journal, prefs, ep, maintenant):
    """Range les éléments nouveaux du journal du profil dans ep["attente"] (à pousser) ou ep["resume"]. -> liste (élément, décision) pour l'affichage.
    Jamais poussé : ce qui date d'avant l'activation (ep["depuis"]), ce qui a plus d'un jour, ce qui est déjà lu dans l'application."""
    vus, sorties = ep.setdefault("vus", {}), []
    for e in reversed((journal or {}).get("elements") or []):
        if not isinstance(e, dict) or not e.get("id") or e["id"] in vus:
            continue
        quand = e.get("quand") if isinstance(e.get("quand"), (int, float)) else 0
        if quand <= ep.get("depuis", maintenant):
            d = "avant l'activation"
        elif quand < maintenant - PERIME_S:
            d = "trop ancien"
        elif e.get("lu") is True:
            d = "déjà lu"
        else:
            d = decider(e, prefs, maintenant)
        vus[e["id"]] = int(maintenant)
        garde = {k: e.get(k) for k in ("id", "type", "titre", "phrase", "resume_court", "cle", "lien", "quand", "nombre") if e.get(k) is not None}
        if d == "pousser":
            ep.setdefault("attente", []).append(garde)
        elif d == "resume" and prefs["resume"]["actif"]:
            ep.setdefault("resume", []).append(garde)
        elif d == "resume":
            d = "rien (résumé coupé)"
        sorties.append((e, d))
    for k in [k for k, t in vus.items() if t < maintenant - VUS_GARDE_S]:
        del vus[k]
    return sorties


def _dedoublonner(elements):
    par = {}
    for e in elements:
        par[(e.get("type"), e.get("cle") or e.get("id"))] = e
    return list(par.values())


def composer(profil, prefs, ep, maintenant):
    """Décide des messages à pousser MAINTENANT pour ce profil d'après sa file ; met la file à jour. -> [message…]."""
    messages = []
    attente = _dedoublonner(ep.get("attente") or [])
    problemes = [e for e in attente if e.get("type") == "probleme"]
    autres = [e for e in attente if e.get("type") != "probleme"]
    if problemes:
        messages += [message("seul", [e]) for e in problemes] if len(problemes) <= RAFALE else [message("groupe", problemes)]
    if autres and heures_calmes(prefs, maintenant):                      # mis en file avant le début des heures calmes : au résumé
        if prefs["resume"]["actif"]:
            ep.setdefault("resume", []).extend(autres)
        autres = []
    if autres and maintenant - ep.get("dernier_envoi", 0) >= INTERVALLE_S:
        messages += [message("seul", [e]) for e in autres] if len(autres) <= RAFALE else [message("groupe", autres)]
        ep["dernier_envoi"] = int(maintenant)
        autres = []
    ep["attente"] = autres
    ep["resume"] = [e for e in _dedoublonner(ep.get("resume") or []) if (e.get("quand") or 0) >= maintenant - RESUME_GARDE_S]
    heure = minuit(maintenant) + 60 * _minutes(prefs["resume"]["heure"], 7 * 60 + 30)
    if prefs["resume"]["actif"] and maintenant >= heure > ep.get("dernier_resume", 0) and not heures_calmes(prefs, maintenant):
        if ep["resume"]:
            messages.append(message("resume", ep["resume"]))
        ep["resume"], ep["dernier_resume"] = [], int(maintenant)
    return messages


def passe(maintenant=None, envoyer=False, transport=None, secret=None, dossiers=None, en_plus=(), sortie=None):
    """Une passe complète. envoyer=False : rien n'est envoyé ni écrit (simulation) ; le compte rendu dit ce qui partirait.
    dossiers : {"donnees", "notifs", "profils", "etat"} pour les essais. -> compte rendu (dict)."""
    maintenant = int(maintenant or time.time())
    D = dict({"donnees": DONNEES, "notifs": NOTIFS, "profils": PROFILS, "etat": ETAT}, **(dossiers or {}))
    dire = sortie or (lambda *_: None)
    registre = profils(D["profils"])
    abos, refuses = abonnements(D["donnees"], registre, en_plus)
    etat = lire_etat(D["etat"])
    cr = {"quand": maintenant, "profils": {}, "refuses": len(refuses), "envois": [], "retires": 0, "reessais": 0, "arret": os.path.exists(os.path.join(D["etat"], "push.off"))}
    for ch, raison in refuses:
        dire("abonnement écarté (%s) : %s" % (raison, os.path.basename(ch)))
    dossier_essais = os.path.join(D["donnees"], "essais")
    try:
        demandes = sorted(n for n in os.listdir(dossier_essais) if n.endswith(".json"))
    except OSError:
        demandes = []
    if cr["arret"]:
        dire("interrupteur posé (push.off) : rien ne part")
        for n in demandes if envoyer else []:                             # les demandes d'essai ne s'accumulent pas pendant l'arrêt
            try:
                os.remove(os.path.join(dossier_essais, n))
            except OSError:
                pass
        return cr
    secret = secret or (lire_secret() if abos else None)
    a_faire = []                                                          # (profil, abonnement, message, essais déjà faits, pastille)
    for pid in sorted(abos):
        prefs = preferences(pid, D["notifs"])
        ep = etat["profils"].setdefault(pid, {"depuis": maintenant})
        journal = lire_json(os.path.join(D["notifs"], pid + ".json"), {})
        tri = trier(pid, journal, prefs, ep, maintenant)
        msgs = composer(pid, prefs, ep, maintenant)
        pastille = pastille_de(journal, os.path.join(os.path.dirname(D["profils"]), "notifs-ouvert-%s.json" % pid))
        cr["profils"][pid] = {"appareils": len(abos[pid]), "nouveaux": [(e.get("id"), e.get("type"), d) for e, d in tri], "messages": msgs,
                              "en_attente": len(ep.get("attente") or []), "au_resume": len(ep.get("resume") or [])}
        for e, d in tri:
            dire("%s : %s « %s » -> %s" % (pid, e.get("type"), _court(e.get("titre") or e.get("phrase"), 40), d))
        for m in msgs:
            dire("%s : PARTIRAIT vers %d appareil(s) [%s] %s | %s" % (pid, len(abos[pid]), m["type"], m["titre"], m["phrase"]))
            a_faire += [(pid, ab, m, 0, pastille) for ab in abos[pid]]
    # essais demandés depuis la page (bouton « Envoyer un essai ») : un fichier par demande, retiré une fois traité
    for n in demandes:
        d = lire_json(os.path.join(dossier_essais, n), {})
        cibles = [ab for ab in abos.get(str(d.get("profil")), []) if ab["appareil"] == d.get("appareil")]
        frais = isinstance(d.get("quand"), (int, float)) and maintenant - 600 <= d["quand"] <= maintenant + 60
        for ab in cibles if frais else []:
            dire("%s : PARTIRAIT (essai demandé depuis l'application) vers 1 appareil" % d.get("profil"))
            a_faire.append((d["profil"], ab, message("essai", []), 0, None))
        if envoyer:
            try:
                os.remove(os.path.join(dossier_essais, n))
            except OSError:
                pass
    # reprises dues
    restent = []
    for r in etat["reessais"]:
        ab = next((a for a in abos.get(r.get("profil"), []) if a["appareil"] == r.get("appareil")), None)
        if not ab or r.get("expire", 0) < maintenant:
            continue
        if r.get("prochain", 0) > maintenant:
            restent.append(r)
            continue
        a_faire.append((r["profil"], ab, r["message"], r.get("essais", 1), None))
    etat["reessais"] = restent
    if not envoyer:
        for pid, ab, m, essais, pastille in a_faire:
            cr["envois"].append({"profil": pid, "appareil": ab["appareil"], "message": m, "clair": charge_utile(m, ab["origine"], pastille).decode()})
        return cr
    transport = transport or transport_reel
    morts = set()
    for pid, ab, m, essais, pastille in a_faire:
        if ab["_chemin"] in morts:
            continue
        if not secret:
            dire("clé d'envoi absente : rien ne part (scripts/push/push-cles.py --appliquer)")
            cr["sans_cle"] = True
            break
        adresse, entetes, corps = requete(ab, m, secret, maintenant, pastille)
        code, apres = transport(adresse, entetes, corps)
        suite = "remis"
        if code in (404, 410):
            suite = "abonnement retiré"
            morts.add(ab["_chemin"])
            cr["retires"] += retirer_abonnement(ab)
        elif code in (0, 429) or code >= 500:
            if essais + 1 < ESSAIS_MAX:
                suite = "à reprendre"
                etat["reessais"].append({"profil": pid, "appareil": ab["appareil"], "message": m, "essais": essais + 1,
                                         "prochain": maintenant + _delai_reprise(essais, apres), "expire": maintenant + DUREE_VIE.get(m["type"], 12 * 3600)})
                cr["reessais"] += 1
            else:
                suite = "abandonné"
        elif not 200 <= code < 300:
            suite = "refusé"
            if code == 403:
                etat["refus_cle"] = maintenant
        cr["envois"].append({"profil": pid, "appareil": ab["appareil"], "type": m["type"], "code": code, "suite": suite})
        journaliser({"t": maintenant, "p": empreinte("profil|" + pid, 8), "a": ab["appareil"][:8], "k": m["type"], "n": m.get("nombre", 1),
                     "code": code, "o": len(corps), "e": essais + 1, "suite": suite}, D["etat"])
    etat["reessais"] = [r for r in etat["reessais"] if not any(a["_chemin"] in morts and a["appareil"] == r["appareil"] for a in abos.get(r["profil"], []))]
    for pid in [p for p in etat["profils"] if p not in abos]:              # plus aucun appareil : file et curseur oubliés (réactivation = nouveau départ)
        del etat["profils"][pid]
    etat["derniere_passe"] = maintenant
    ecrire_json(os.path.join(D["etat"], "etat.json"), etat)
    return cr
