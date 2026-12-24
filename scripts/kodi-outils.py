#!/usr/bin/env python3
"""Outils du kit Kodi AM6B+ (appelés par kodi-appliquer.sh et kodi-activer-connexions.sh).

Lancer avec « python3 -I ». Aucun secret n'est jamais affiché : les secrets sont lus dans
/srv/media-stack/secrets/ (ou $KIT_SECRETS pour les tests) et ne passent jamais en argument.

Sous-commandes (toutes sans effet hors des fichiers/ports indiqués) :
  profil FICHIER_PROFILES_XML                 -> "dossier|nom|hasdatabases|hassources"
  sources ENTREE SORTIE                       -> sources.xml corrigé (movies/tv, source debrid retirée)
  passwords ENTREE SORTIE                     -> passwords.xml avec l'identifiant SMB du partage
  gui-lire GUISETTINGS ID                     -> valeur d'un réglage (jamais un mot de passe)
  gui-web ENTREE SORTIE                       -> repli : serveur web activé dans guisettings.xml (Kodi ARRÊTÉ)
  scrapers BASE REGL_FILMS REGL_SERIES (--simuler|--appliquer)
  kodi ACTION --http H:P [--tcp H:P] [--profil NOM] [--simuler]
       ACTION = ping-http | ping-tcp | attendre | web | reglages | controle | scan
  connexions (--simuler|--appliquer|--retour)  -> Radarr/Sonarr (connexion Kodi)
"""
import copy, datetime, glob, json, os, re, socket, sqlite3, sys, time, base64
import urllib.request, urllib.error, xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

PILE = "/srv/media-stack"
SECRETS = os.environ.get("KIT_SECRETS", PILE + "/secrets")
SAUVEGARDES = os.environ.get("KIT_SAUVEGARDES", PILE + "/sauvegardes")
STATION = os.environ.get("KIT_STATION_IP", "10.0.0.10")
PARTAGE = "media"
FILMS = f"smb://{STATION}/{PARTAGE}/movies/"
SERIES = f"smb://{STATION}/{PARTAGE}/tv/"
SCRAPER_FILMS = "metadata.themoviedb.org.python"
SCRAPER_SERIES = "metadata.tvshows.themoviedb.org.python"
ADDON_CASSE = "plugin.program.autocompletion"
# Anciennes propositions (films/series) et source cassée « nfs://https://…debrid.it »
A_RETIRER = [re.compile(r"debrid\.it", re.I), re.compile(r"^nfs://https?:", re.I),
             re.compile(rf"^smb://{re.escape(STATION)}/{PARTAGE}/(films|series)/?$", re.I)]


def masquer(u):
    """Retire identifiants et paramètres d'une URL avant affichage."""
    u = re.sub(r"(://)[^/@\s]+@", r"\1***@", u)
    return re.sub(r"\?\S*", "?***", u)


def log(m):
    print(m, flush=True)


def die(m, code=1):
    print("ERREUR : " + m, file=sys.stderr, flush=True)
    sys.exit(code)


def load_env(p):
    d = {}
    if os.path.isfile(p):
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                d[k] = v
    return d


def secrets():
    s = {**load_env(SECRETS + "/media.env"), **load_env(SECRETS + "/apps.env")}
    p = SECRETS + "/samba_kodi_password"
    if os.path.isfile(p):
        s["SAMBA_PASSWORD"] = open(p, encoding="utf-8").read().strip()
    return s


def exiger(s, *cles):
    manq = [k for k in cles if not s.get(k)]
    if manq:
        die("secrets manquants : " + ", ".join(manq))


def ecrire_xml(root, sortie):
    ET.indent(root, space="    ")
    data = ET.tostring(root, encoding="unicode")
    with open(sortie, "w", encoding="utf-8", newline="\n") as f:
        f.write('<?xml version="1.0" encoding="utf-8"?>\n' + data + "\n")


def lire_xml(chemin, racine):
    if chemin and os.path.isfile(chemin) and os.path.getsize(chemin) > 0:
        return ET.parse(chemin).getroot()
    return ET.Element(racine)


# ---------------------------------------------------------------- profils
def cmd_profil(fichier):
    """Profil chargé au démarrage (lastloaded = index dans la liste des <profile>)."""
    if not os.path.isfile(fichier):
        print(".|Master user|1|1")
        return
    root = ET.parse(fichier).getroot()
    profils = root.findall("profile")
    idx = int((root.findtext("lastloaded") or "0").strip() or 0)
    if root.findtext("useloginscreen", "false").strip().lower() == "true":
        log("AVERTISSEMENT : écran de connexion des profils actif (le profil doit être choisi à l'écran).")
    if not profils or idx >= len(profils):
        print(".|Master user|1|1")
        return
    p = profils[idx]
    d = (p.findtext("directory") or "").strip()
    for pref in ("special://masterprofile/", "special://masterprofile"):
        if d.startswith(pref):
            d = d[len(pref):]
    d = d.strip("/") or "."
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", d) or ".." in d.split("/"):
        die(f"dossier de profil inattendu : {d!r}")
    vrai = lambda t: "1" if (p.findtext(t, "true").strip().lower() == "true") else "0"
    nom = (p.findtext("name") or "?").replace("|", "/")
    print(f"{d}|{nom}|{vrai('hasdatabases') if d != '.' else '1'}|{vrai('hassources') if d != '.' else '1'}")


# ---------------------------------------------------------------- sources.xml
def cmd_sources(entree, sortie):
    root = lire_xml(entree, "sources")
    retirees = []
    for section in list(root):
        for src in list(section.findall("source")):
            chemins = [(p.text or "").strip() for p in src.findall("path")]
            if any(r.search(c) for c in chemins for r in A_RETIRER):
                retirees.append(f"{section.tag}: {src.findtext('name')} -> {', '.join(masquer(c) for c in chemins)}")
                section.remove(src)
    video = root.find("video")
    if video is None:
        video = ET.SubElement(root, "video")
    if video.find("default") is None:
        d = ET.Element("default", {"pathversion": "1"})
        video.insert(0, d)
    noms = {(s.findtext("name") or ""): [(p.text or "").strip() for p in s.findall("path")] for s in video.findall("source")}
    ajoutees = []
    for nom, chemin in (("Films", FILMS), ("Séries", SERIES)):
        if any(chemin in v for v in noms.values()):
            log(f"  source déjà présente : {chemin}")
            continue
        n = nom if nom not in noms else nom + " (station)"
        s = ET.SubElement(video, "source")
        ET.SubElement(s, "name").text = n
        ET.SubElement(s, "path", {"pathversion": "1"}).text = chemin
        ET.SubElement(s, "allowsharing").text = "true"
        ajoutees.append(f"{n} -> {chemin}")
    for src in root.iter("path"):
        if "@" in (src.text or ""):
            log("  AVERTISSEMENT : une source contient des identifiants dans son URL (non modifiée) : à retirer à la main.")
    ecrire_xml(root, sortie)
    for r in retirees:
        log(f"  source retirée : {r}")
    for a in ajoutees:
        log(f"  source ajoutée : {a}")
    if not retirees:
        log("  aucune source cassée trouvée")


# ---------------------------------------------------------------- mediasources.xml
def cmd_mediasources(entree, sortie):
    """Emplacements réseau mémorisés (Parcourir > Emplacements réseau) : retire l'entrée debrid cassée."""
    root = lire_xml(entree, "mediasources")
    retirees = 0
    for parent in list(root.iter()):
        for loc in list(parent.findall("location")):
            if any(r.search((loc.text or "").strip()) for r in A_RETIRER[:2]):
                parent.remove(loc)
                retirees += 1
                log(f"  emplacement réseau retiré : {masquer((loc.text or '').strip())}")
    ecrire_xml(root, sortie)
    if not retirees:
        log("  aucun emplacement réseau cassé")


# ---------------------------------------------------------------- passwords.xml
def cmd_passwords(entree, sortie):
    """Identifiants SMB dans passwords.xml du profil (seul fichier où Kodi les attend).
    Clé de recherche Kodi (CPasswordManager) : smb://hôte/partage, sans barre finale."""
    s = secrets()
    exiger(s, "SAMBA_USER", "SAMBA_PASSWORD")
    from urllib.parse import quote
    root = lire_xml(entree, "passwords")
    cle = f"smb://{STATION}/{PARTAGE}"
    for p in list(root.findall("path")):
        f = (p.findtext("from") or "").strip().rstrip("/")
        if f.lower() == cle.lower():
            root.remove(p)
            log(f"  entrée existante remplacée : {cle}")
    p = ET.SubElement(root, "path")
    ET.SubElement(p, "from", {"pathversion": "1"}).text = cle
    ET.SubElement(p, "to", {"pathversion": "1"}).text = (
        f"smb://{quote(s['SAMBA_USER'], safe='')}:{quote(s['SAMBA_PASSWORD'], safe='')}@{STATION}/{PARTAGE}/")
    ecrire_xml(root, sortie)
    os.chmod(sortie, 0o600)
    log(f"  identifiant SMB enregistré pour {cle} (utilisateur {s['SAMBA_USER']}, mot de passe masqué)")


# ---------------------------------------------------------------- guisettings.xml
def cmd_gui_lire(fichier, sid):
    if "password" in sid.lower():
        die("lecture d'un mot de passe refusée")
    if not os.path.isfile(fichier):
        print("")
        return
    for st in ET.parse(fichier).getroot().iter("setting"):
        if st.get("id") == sid:
            print((st.text or "").strip())
            return
    print("")


def cmd_gui_web(entree, sortie):
    """Repli quand JSON-RPC TCP (9090) est indisponible : édition À FROID (Kodi arrêté)."""
    s = secrets()
    exiger(s, "KODI_WEB_USER", "KODI_WEB_PASSWORD")
    root = lire_xml(entree, "settings")
    if root.get("version") is None:
        root.set("version", "2")
    vals = {"services.webserver": "true", "services.webserverport": "8080",
            "services.webserverauthentication": "true",
            "services.webserverusername": s["KODI_WEB_USER"], "services.webserverpassword": s["KODI_WEB_PASSWORD"]}
    existants = {st.get("id"): st for st in root.iter("setting")}
    for k, v in vals.items():
        st = existants.get(k)
        if st is None:
            st = ET.SubElement(root, "setting", {"id": k})
        st.attrib.pop("default", None)
        st.text = v
    ecrire_xml(root, sortie)
    os.chmod(sortie, 0o600)
    log("  guisettings.xml : serveur web activé (port 8080, identifiants KODI_WEB_* masqués)")


# ---------------------------------------------------------------- scrapers (base MyVideos)
SURCHARGES = {  # id -> valeur ; appliquée seulement si l'id existe et que la valeur est autorisée
    "language": "fr-FR", "searchlanguage": "fr-FR", "languageDetails": "fr-FR", "tmdbcertcountry": "fr",
    "fanarttv_language": "fr", "enable_fanarttv_artwork": "true", "enable_fanarttv": "true", "fanart": "true",
}


def reglages_scraper(chemin):
    """Construit strSettings à partir du settings.xml du scraper INSTALLÉ sur la box (ids et défauts réels)."""
    if not chemin or chemin == "-" or not os.path.isfile(chemin) or os.path.getsize(chemin) == 0:
        return None, []
    root = ET.parse(chemin).getroot()
    vals, opts, defauts = {}, {}, {}
    for st in root.iter("setting"):
        sid = st.get("id")
        if not sid or st.get("type") in ("action", "lsep", "sep"):
            continue
        d = st.find("default")
        v = (d.text or "") if d is not None else st.get("default", "")
        vals[sid] = defauts[sid] = v
        o = [(x.text or "").strip() for x in st.iter("option") if x.text]
        if not o and st.get("values"):
            o = st.get("values").split("|")
        opts[sid] = o
    appliques = []
    for sid, v in SURCHARGES.items():
        if sid in vals and (not opts[sid] or v in opts[sid]):
            vals[sid] = v
            appliques.append(f"{sid}={v}")
    corps = "".join(
        f'<setting id="{escape(k, {chr(34): "&quot;"})}"{" default=" + chr(34) + "true" + chr(34) if vals[k] == defauts[k] else ""}>'
        f"{escape(v)}</setting>" for k, v in vals.items())
    return f'<settings version="2">{corps}</settings>', appliques


def cmd_scrapers(base, regl_films, regl_series, mode):
    appliquer = mode == "--appliquer"
    if not os.path.isfile(base):
        die(f"base introuvable : {base}", 3)
    src = sqlite3.connect(base)
    if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        die("intégrité de la base KO : étape scrapers abandonnée", 3)
    db = src
    if not appliquer:
        db = sqlite3.connect(":memory:")
        src.backup(db)
    cols = [r[1] for r in db.execute("PRAGMA table_info(path)")]
    requis = {"strPath", "strContent", "strScraper", "scanRecursive", "useFolderNames", "strSettings", "noUpdate", "exclude"}
    if not requis <= set(cols):
        die(f"schéma de la table path inattendu ({', '.join(sorted(requis - set(cols)))} manquant) : étape abandonnée", 3)
    plan = [(FILMS, "movies", SCRAPER_FILMS, regl_films, 2147483647, 1),
            (SERIES, "tvshows", SCRAPER_SERIES, regl_series, 0, 0)]
    faits = 0
    for chemin, contenu, scraper, regl, recursif, dossiers in plan:
        xml, appliques = reglages_scraper(regl)
        if xml is None:
            log(f"  {contenu} : réglages du scraper {scraper} introuvables sur la box -> NON configuré (procédure manuelle)")
            continue
        row = db.execute("SELECT idPath, strContent, strScraper FROM path WHERE strPath=?", (chemin,)).fetchone()
        if row and row[1] and (row[1] != contenu or row[2] != scraper):
            log(f"  {contenu} : chemin déjà configuré autrement ({row[1]}/{row[2]}) -> laissé tel quel")
            continue
        valeurs = {"strContent": contenu, "strScraper": scraper, "scanRecursive": recursif,
                   "useFolderNames": dossiers, "strSettings": xml, "noUpdate": 0, "exclude": 0}
        if row:
            db.execute("UPDATE path SET " + ", ".join(f"{k}=?" for k in valeurs) + " WHERE idPath=?",
                       (*valeurs.values(), row[0]))
            action = "mis à jour"
        else:
            valeurs["strPath"] = chemin
            if "dateAdded" in cols:
                valeurs["dateAdded"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            db.execute(f"INSERT INTO path ({', '.join(valeurs)}) VALUES ({', '.join('?' * len(valeurs))})",
                       tuple(valeurs.values()))
            action = "créé"
        faits += 1
        log(f"  {'[simulation] ' if not appliquer else ''}{contenu} : {chemin} {action} -> {scraper} ({', '.join(appliques) or 'défauts'})")
    db.commit()
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        die("intégrité KO après modification", 3)
    log(f"  scrapers : {faits}/2 configuré(s){' (simulation sur une copie en mémoire)' if not appliquer else ''}")


# ---------------------------------------------------------------- JSON-RPC Kodi
class RpcErreur(Exception):
    pass


class Rpc:
    def __init__(self, http=None, tcp=None):
        self.http, self.tcp, self.n = http, tcp, 0
        s = secrets()
        self.auth = None
        if s.get("KODI_WEB_USER") and s.get("KODI_WEB_PASSWORD"):
            self.auth = base64.b64encode(f"{s['KODI_WEB_USER']}:{s['KODI_WEB_PASSWORD']}".encode()).decode()
        self._regl = None

    def call(self, methode, params=None, via="http", timeout=20, autoriser_web=False):
        # V1-07 (B1-03) : changer services.webserver* par JSON-RPC pendant que Kodi tourne redémarre le serveur web et a fait planter Kodi
        # (SIGABRT « MHD_stop_daemon() was called twice », 13/12). Interdit, sauf amorçage d'un serveur web encore INACTIF (action « web »).
        # Sinon : modifier guisettings.xml Kodi arrêté.
        if methode == "Settings.SetSettingValue" and str((params or {}).get("setting", "")).startswith("services.webserver") and not autoriser_web:
            raise RpcErreur("interdit : %s par JSON-RPC (B1-03) ; modifier guisettings.xml Kodi arrêté" % (params or {}).get("setting"))
        self.n += 1
        req = {"jsonrpc": "2.0", "id": self.n, "method": methode}
        if params is not None:
            req["params"] = params
        rep = self._http(req, timeout) if via == "http" else self._tcp(req, timeout)
        if "error" in rep:
            raise RpcErreur(f"{methode} : {rep['error'].get('message')} {json.dumps(rep['error'].get('data', ''))[:200]}")
        return rep.get("result")

    def _http(self, req, timeout):
        if not self.http:
            raise RpcErreur("pas d'adresse HTTP")
        h = {"Content-Type": "application/json"}
        if self.auth:
            h["Authorization"] = "Basic " + self.auth
        r = urllib.request.Request(f"http://{self.http}/jsonrpc", data=json.dumps(req).encode(), headers=h, method="POST")
        try:
            with urllib.request.urlopen(r, timeout=timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            raise RpcErreur(f"HTTP {e.code}" + (" (identifiants refusés)" if e.code == 401 else ""))
        except (urllib.error.URLError, OSError) as e:
            raise RpcErreur(f"HTTP injoignable ({getattr(e, 'reason', e)})")

    def _tcp(self, req, timeout):
        if not self.tcp:
            raise RpcErreur("pas d'adresse TCP")
        h, p = self.tcp.rsplit(":", 1)
        dec, buf = json.JSONDecoder(), ""
        try:
            with socket.create_connection((h, int(p)), timeout=timeout) as so:
                so.sendall(json.dumps(req).encode())
                fin = time.time() + timeout
                while time.time() < fin:
                    morceau = so.recv(65536)
                    if not morceau:
                        break
                    buf += morceau.decode("utf-8", "replace")
                    while buf.strip():
                        buf = buf.lstrip()
                        try:
                            obj, i = dec.raw_decode(buf)
                        except ValueError:
                            break
                        buf = buf[i:]
                        if isinstance(obj, dict) and obj.get("id") == req["id"]:
                            return obj  # les notifications (sans id) sont ignorées
        except OSError as e:
            raise RpcErreur(f"TCP injoignable ({e})")
        raise RpcErreur("TCP : pas de réponse")

    def reglage(self, sid):
        if self._regl is None:
            res = self.call("Settings.GetSettings", {"level": "expert"})
            self._regl = {s["id"]: s for s in res.get("settings", [])}
        return self._regl.get(sid)


def cible_option(st, motif, repli):
    """Valeur d'une option choisie par son libellé (localisé : on cherche un motif), sinon repli."""
    for o in st.get("options") or []:
        if re.search(motif, str(o.get("label", "")), re.I):
            return o["value"], o.get("label")
    vals = [o.get("value") for o in st.get("options") or []]
    if repli is not None and (not vals or repli in vals):
        return repli, f"repli {repli}"
    return None, None


REGLAGES = [  # (id, valeur fixe | (motif de libellé, repli))
    ("filecache.memorysize", 512),
    ("filecache.readfactor", (r"adapt", 1000)),
    ("smb.minprotocol", (r"3", 3)),
    ("videolibrary.updateonstartup", True),
    ("videolibrary.backgroundupdate", True),
    ("videolibrary.artworklevel", (r"max", None)),
]
CONTROLES_WEB = ["services.webserver", "services.webserverport", "services.webserverusername"]


def cmd_kodi(action, http, tcp, profil, simuler):
    rpc = Rpc(http=http, tcp=tcp)
    s = secrets()

    def ping(via):
        try:
            return rpc.call("JSONRPC.Ping", via=via, timeout=5) == "pong"
        except RpcErreur:
            return False

    if action == "ping-http":
        sys.exit(0 if ping("http") else 1)
    if action == "ping-tcp":
        sys.exit(0 if ping("tcp") else 1)
    if action == "attendre":  # attend que Kodi réponde (HTTP authentifié ou TCP local)
        for _ in range(60):
            if (http and ping("http")) or (tcp and ping("tcp")):
                time.sleep(3)  # laisser Kodi finir de charger le profil
                log("  Kodi répond")
                return
            time.sleep(2)
        die("Kodi ne répond pas après 120 s", 4)

    def verifier_profil(via):
        if not profil:
            return
        try:
            cur = rpc.call("Profiles.GetCurrentProfile", via=via) or {}
        except RpcErreur as e:
            log(f"  profil courant illisible ({e})")
            return
        if cur.get("label") != profil:
            die(f"profil chargé « {cur.get('label')} » au lieu de « {profil} » : réglages NON appliqués", 5)
        log(f"  profil chargé : {profil}")

    if action == "web":  # amorçage du serveur web par JSON-RPC TCP local (tunnel SSH)
        exiger(s, "KODI_WEB_USER", "KODI_WEB_PASSWORD")
        if ping("http"):
            log("  serveur web déjà actif avec les identifiants KODI_WEB_* : rien à faire")
            return
        verifier_profil("tcp")
        seq = [("services.webserverport", 8080), ("services.webserverusername", s["KODI_WEB_USER"]),
               ("services.webserverpassword", s["KODI_WEB_PASSWORD"]), ("services.webserverauthentication", True),
               ("services.webserver", True)]
        for sid, v in seq:
            aff = "<masqué>" if "password" in sid else v
            if simuler:
                log(f"  [simulation] Settings.SetSettingValue {sid} = {aff}")
                continue
            try:
                ok = rpc.call("Settings.SetSettingValue", {"setting": sid, "value": v}, via="tcp", autoriser_web=True)   # serveur web inactif (vérifié)
                log(f"  {sid} = {aff} : {'OK' if ok else 'refusé'}")
            except RpcErreur as e:
                if sid == "services.webserverauthentication":
                    log(f"  {sid} : absent de cette version (normal en Kodi 21)")
                else:
                    die(f"{sid} : {e}", 6)
        if simuler:
            return
        for _ in range(15):
            if ping("http"):
                log("  serveur web actif : JSON-RPC HTTP authentifié OK")
                return
            time.sleep(2)
        die("le serveur web ne répond pas en HTTP après activation", 6)

    if action == "reglages":
        verifier_profil("http")
        for sid, cible in REGLAGES:
            st = rpc.reglage(sid)
            if st is None:
                log(f"  {sid} : absent de cette version de Kodi -> ignoré")
                continue
            if isinstance(cible, tuple):
                val, lib = cible_option(st, *cible)
                if val is None:
                    log(f"  {sid} : aucune option correspondante -> ignoré (à régler dans l'interface)")
                    continue
            else:
                val, lib = cible, None
                vals = [o.get("value") for o in st.get("options") or []]
                if vals and val not in vals:
                    log(f"  {sid} : valeur {val} non proposée ({vals}) -> ignoré")
                    continue
            actuel = st.get("value")
            txt = f"{sid} : {actuel} -> {val}" + (f" ({lib})" if lib else "")
            if actuel == val:
                log(f"  {sid} : déjà {val}")
            elif simuler:
                log("  [simulation] " + txt)
            else:
                ok = rpc.call("Settings.SetSettingValue", {"setting": sid, "value": val})
                relu = rpc.call("Settings.GetSettingValue", {"setting": sid}).get("value")
                log(f"  {txt} : {'OK' if ok and relu == val else 'ÉCHEC (relu ' + str(relu) + ')'}")
        # add-on d'autocomplétion cassé
        try:
            det = rpc.call("Addons.GetAddonDetails", {"addonid": ADDON_CASSE, "properties": ["enabled", "version"]})
            ad = det.get("addon", {})
            if ad.get("enabled"):
                if simuler:
                    log(f"  [simulation] désactiver {ADDON_CASSE} {ad.get('version')}")
                else:
                    rpc.call("Addons.SetAddonEnabled", {"addonid": ADDON_CASSE, "enabled": False})
                    log(f"  {ADDON_CASSE} {ad.get('version')} : désactivé")
            else:
                log(f"  {ADDON_CASSE} : déjà désactivé")
        except RpcErreur as e:
            log(f"  {ADDON_CASSE} : inconnu de Kodi ({e}). Les erreurs viennent alors d'un appel du skin "
                "(recherche Arctic Fuse) : voir KIT-KODI.md")
        return

    if action == "controle":
        ok = True
        p = ping("http")
        log(f"  JSONRPC.Ping (HTTP authentifié) : {'pong' if p else 'ÉCHEC'}")
        if not p:
            die("contrôle KO : JSON-RPC HTTP indisponible", 7)
        verifier_profil("http")
        for sid in CONTROLES_WEB + [r[0] for r in REGLAGES]:
            try:
                log(f"  {sid} = {rpc.call('Settings.GetSettingValue', {'setting': sid}).get('value')}")
            except RpcErreur:
                log(f"  {sid} : illisible")
        srcs = rpc.call("Files.GetSources", {"media": "video"}).get("sources", [])
        for x in srcs:
            log(f"  source vidéo : {x.get('label')} -> {masquer(x.get('file', ''))}")
        chemins = [x.get("file", "") for x in srcs]
        for c in (FILMS, SERIES):
            if c not in chemins:
                ok = False
                log(f"  ÉCHEC : source {c} absente")
        if any(r.search(c) for c in chemins for r in A_RETIRER[:2]):
            ok = False
            log("  ÉCHEC : la source debrid cassée est toujours là")
        for c in (FILMS, SERIES):
            try:
                n = len(rpc.call("Files.GetDirectory", {"directory": c, "media": "video"}, timeout=30).get("files") or [])
                log(f"  lecture SMB {c} : OK ({n} élément(s))")
            except RpcErreur as e:
                ok = False
                log(f"  lecture SMB {c} : ÉCHEC ({e})")
        try:
            det = rpc.call("Addons.GetAddonDetails", {"addonid": ADDON_CASSE, "properties": ["enabled"]})
            log(f"  {ADDON_CASSE} activé : {det.get('addon', {}).get('enabled')}")
        except RpcErreur:
            log(f"  {ADDON_CASSE} : inconnu de Kodi")
        if not ok:
            die("contrôle KO (voir ci-dessus)", 7)
        log("  contrôle OK")
        return

    if action == "scan":
        if simuler:
            log("  [simulation] VideoLibrary.Scan (showdialogs=false)")
            return
        verrou = os.environ.get("KIT_VERROU", "/srv/media-stack/KODI-VERROU")   # KIT_VERROU : essais sur faux hôte seulement
        if os.path.exists(verrou):      # REVUE-CODE M-27 (registre-20261219)
            die("KODI-VERROU présent : scan refusé (" + open(verrou).read()[:60].strip() + ")", 3)
        if rpc.call("Player.GetActivePlayers"):
            die("lecture en cours sur la box : scan refusé (un scan complet pendant une lecture peut la saccader)", 3)
        rpc.call("VideoLibrary.Scan", {"showdialogs": False})
        log("  VideoLibrary.Scan lancé (analyse en arrière-plan sur la box)")
        return
    die(f"action inconnue : {action}", 2)


# ---------------------------------------------------------------- Radarr / Sonarr
DECLENCHEURS = {
    "radarr": ["onDownload", "onUpgrade", "onRename", "onMovieDelete", "onMovieFileDelete", "onMovieFileDeleteForUpgrade"],
    "sonarr": ["onDownload", "onUpgrade", "onRename", "onSeriesDelete", "onEpisodeFileDelete", "onEpisodeFileDeleteForUpgrade"],
}
NOM_ACTIF = "Kodi AM6B+"


class Arr:
    def __init__(self, nom, base, cle):
        self.nom, self.base, self.cle = nom, base, cle

    def req(self, methode, chemin, corps=None):
        data = json.dumps(corps).encode() if corps is not None else None
        r = urllib.request.Request(self.base + chemin, data=data, method=methode,
                                   headers={"X-Api-Key": self.cle, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=60) as resp:
                t = resp.read()
                return json.loads(t) if t else None
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")
            try:
                msg = "; ".join(x.get("errorMessage", "") for x in json.loads(msg))
            except Exception:
                msg = msg[:300]
            raise RpcErreur(f"{self.nom} {methode} {chemin} -> HTTP {e.code} : {msg}")


def cmd_connexions(mode):
    s = secrets()
    exiger(s, "RADARR_API_KEY", "SONARR_API_KEY", "KODI_WEB_USER", "KODI_WEB_PASSWORD")
    hote = os.environ.get("KIT_KODI_HOTE", s.get("COREELEC_HOST") or "10.0.0.20")
    port = int(os.environ.get("KIT_KODI_PORT", "8080"))
    apps = [("radarr", Arr("Radarr", os.environ.get("KIT_RADARR_URL", "http://127.0.0.1:7878/api/v3"), s["RADARR_API_KEY"])),
            ("sonarr", Arr("Sonarr", os.environ.get("KIT_SONARR_URL", "http://127.0.0.1:8989/api/v3"), s["SONARR_API_KEY"]))]
    if mode == "--retour":
        dossiers = sorted(glob.glob(SAUVEGARDES + "/*-kodi-connexions"))
        if not dossiers:
            die("aucune sauvegarde *-kodi-connexions")
        d = dossiers[-1]
        for kind, api in apps:
            f = f"{d}/{kind}.json"
            if os.path.isfile(f):
                o = json.load(open(f, encoding="utf-8"))
                api.req("PUT", f"/notification/{o['id']}?forceSave=true", o)
                log(f"OK {api.nom} : connexion Kodi restaurée depuis {d}")
        return
    horo = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    dsauv = f"{SAUVEGARDES}/{horo}-kodi-connexions"
    erreurs = 0
    for kind, api in apps:
        notifs = api.req("GET", "/notification") or []
        cible = next((n for n in notifs if n.get("implementation") == "Xbmc" and n.get("name", "").startswith("Kodi AM6B+")), None)
        if cible is None:
            log(f"{api.nom} : connexion « Kodi AM6B+ » absente -> lancer d'abord 10-relier.py --appliquer")
            erreurs += 1
            continue
        nv = copy.deepcopy(cible)
        nv["name"] = NOM_ACTIF
        actives = []
        for k in DECLENCHEURS[kind]:
            sup = nv.get("supports" + k[0].upper() + k[1:], True)
            if k in nv and sup:
                nv[k] = True
                actives.append(k)
        champs = {"host": hote, "port": port, "useSsl": False, "urlBase": "/jsonrpc",
                  "username": s["KODI_WEB_USER"], "password": s["KODI_WEB_PASSWORD"],
                  "updateLibrary": True, "cleanLibrary": False, "alwaysUpdate": True}   # Clean Library décoché (13/12) : voir kodi-nettoyage-cible.py
        for f in nv.get("fields", []):
            if f["name"] in champs:
                f["value"] = champs[f["name"]]
        avant = [k for k in DECLENCHEURS[kind] if cible.get(k)]
        log(f"{api.nom} : « {cible['name']} » -> « {NOM_ACTIF} » ; {hote}:{port}/jsonrpc ; "
            f"déclencheurs {avant or 'aucun'} -> {actives} ; mise à jour bibliothèque (Clean Library DÉCOCHÉ : nettoyage ciblé par media-kodi-nettoyage.timer), toujours mettre à jour")
        if mode == "--simuler":
            log(f"  [simulation] POST /notification/test puis PUT /notification/{cible['id']}")
            continue
        os.makedirs(dsauv, mode=0o700, exist_ok=True)
        with open(f"{dsauv}/{kind}.json", "w", encoding="utf-8") as fh:
            os.chmod(fh.name, 0o600)
            json.dump(cible, fh, ensure_ascii=False, indent=1)
        try:
            api.req("POST", "/notification/test", nv)
            log(f"  test {api.nom} -> Kodi : OK")
        except RpcErreur as e:
            log(f"  test {api.nom} -> Kodi : ÉCHEC ({e}) : connexion laissée inactive")
            erreurs += 1
            continue
        api.req("PUT", f"/notification/{cible['id']}", nv)
        relu = api.req("GET", f"/notification/{cible['id']}")
        ok = relu.get("name") == NOM_ACTIF and all(relu.get(k) for k in actives)
        log(f"  {api.nom} : connexion activée {'et relue OK' if ok else 'MAIS relecture différente'}")
        erreurs += 0 if ok else 1
    if mode == "--appliquer" and os.path.isdir(dsauv):
        log(f"Sauvegarde avant : {dsauv} (retour : kodi-activer-connexions.sh --retour)")
    if erreurs:
        die(f"{erreurs} problème(s) sur les connexions", 8)


# ---------------------------------------------------------------- main
def main(a):
    if not a:
        die("sous-commande manquante (voir l'en-tête du fichier)", 2)
    c = a[0]
    if c == "profil" and len(a) == 2:
        return cmd_profil(a[1])
    if c == "sources" and len(a) == 3:
        return cmd_sources(a[1], a[2])
    if c == "mediasources" and len(a) == 3:
        return cmd_mediasources(a[1], a[2])
    if c == "passwords" and len(a) == 3:
        return cmd_passwords(a[1], a[2])
    if c == "gui-lire" and len(a) == 3:
        return cmd_gui_lire(a[1], a[2])
    if c == "gui-web" and len(a) == 3:
        return cmd_gui_web(a[1], a[2])
    if c == "scrapers" and len(a) == 5 and a[4] in ("--simuler", "--appliquer"):
        return cmd_scrapers(*a[1:5])
    if c == "kodi" and len(a) >= 2:
        opts = {"--http": None, "--tcp": None, "--profil": None}
        sim, i = False, 2
        while i < len(a):
            if a[i] == "--simuler":
                sim, i = True, i + 1
            elif a[i] in opts and i + 1 < len(a):
                opts[a[i]], i = a[i + 1] or None, i + 2
            else:
                die(f"option inconnue : {a[i]}", 2)
        return cmd_kodi(a[1], opts["--http"], opts["--tcp"], opts["--profil"], sim)
    if c == "connexions" and len(a) == 2 and a[1] in ("--simuler", "--appliquer", "--retour"):
        return cmd_connexions(a[1])
    die("arguments invalides (voir l'en-tête du fichier)", 2)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except RpcErreur as e:
        die(str(e), 9)
