#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kit_box.py : outils du kit BOX (installation/box/), exécutés sur le SERVEUR du foyer (bibliothèque standard Python 3 seule).

Appelé par installer-box.sh ; chaque sous-commande est courte, écrit en français, n'affiche jamais un secret.

  figer SPEC LOCK CACHE              (mainteneur) télécharge les add-ons de SPEC depuis leur source officielle, ajoute les dépendances
                                     manquantes d'après l'index officiel Kodi Omega, écrit LOCK (id|version|url|empreinte|origine|note)
  addons-preparer LOCK CACHE SORTIE [--hors-ligne]
                                     télécharge (ou reprend du cache) chaque add-on du LOCK, vérifie son empreinte, l'extrait dans SORTIE/<id>/
  skin-construire SKIN KIT CHAINE    joue la chaîne de patchs (manifeste/chaine-skin.txt) sur une copie locale d'Arctic Fuse 3 ; 0 = tout « présent »
  tiers-patcher ADDONS KIT           correctifs maison des add-ons tiers (TMDb Helper TMDBH-FR, Language Preference Manager, autocomplétion)
  maison-preparer KIT LISTE SORTIE [SERVEUR_IP]   copie les add-ons maison du kit (sans caches Python) dans SORTIE/<id>/ ;
                                     avec SERVEUR_IP : adresse du serveur de référence des valeurs par défaut remplacée par celle du foyer
  reglages-materiel MATERIEL.env EDID.json SORTIE.json   réglages Kodi qui découlent des réponses (avec explications)
  attendre URL AUTH [DELAI]          attend que Kodi réponde en JSON-RPC
  aligner ARBRE COPIE_BOX            reprend les octets de la box pour les XML déjà équivalents (relance sans effet)
  conf SORTIE                        assemble la configuration depuis maison.env, box.env et les secrets du serveur (variables KB_*)
  generer CONF SORTIE                construit l'arbre userdata/.config à déposer (CONF = fichier JSON écrit par installer-box.sh)
  guisettings-fusionner ENTREE SORTIE REGLAGES.json   fusion à froid de réglages Kodi dans un guisettings.xml
  activer URL AUTH LISTE             active par JSON-RPC les add-ons de LISTE encore inactifs
  addons-db DB LISTE ORIGINES [--verifier]  inscrit les add-ons (activés) et les règles « pas de mise à jour automatique » dans Addons33.db (Kodi arrêté)
  scrapers DB FILMS SERIES REGL_F REGL_S [--simuler]  table path de MyVideos*.db (TMDb en français), comme « Définir le contenu »
  edid DOSSIER                       lit les relevés /sys/class/amhdmitx/amhdmitx0 copiés dans DOSSIER -> propositions (JSON)
  questionnaire EDID.json SORTIE [--reponses F] [--maison F] [--non-interactif]   réglages qui dépendent du téléviseur et du son
  rpc URL AUTH METHODE [PARAMS_JSON]  appel JSON-RPC (AUTH = fichier « utilisateur:mot de passe », 600)
  controle URL AUTH ATTENDUS.json    auto-contrôle (add-ons actifs, skin, profils, sources joignables, bibliothèque qui se remplit)
  modeles-extraire ARCHIVE KIT SORTIE (mainteneur) tire d'une sauvegarde de la box de référence les modèles SANS donnée personnelle
  scanner DOSSIER                    cherche des données personnelles / secrets dans un dossier (code 1 si trouvé)
"""
import base64, datetime, hashlib, io, json, os, re, shutil, sqlite3, subprocess, sys, tarfile, tempfile, time, urllib.request, zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

ICI = os.path.dirname(os.path.abspath(__file__))
KITBOX = os.path.dirname(ICI)                         # installation/box
INDEX_KODI = "https://mirrors.kodi.tv/addons/omega/addons.xml.gz"
UA = {"User-Agent": "kit-box/1.0"}


def log(m=""):
    print(m, flush=True)


def die(m, code=1):
    print("ERREUR : " + m, file=sys.stderr, flush=True)
    sys.exit(code)


# ------------------------------------------------------------------------------------------------ fichiers env
def lire_env(chemin):
    """Fichier KEY=VALEUR (lignes # ignorées, guillemets simples ou doubles retirés)."""
    d = {}
    if not chemin or not os.path.isfile(chemin):
        return d
    for l in open(chemin, encoding="utf-8"):
        l = l.strip()
        if not l or l.startswith("#") or "=" not in l:
            continue
        k, v = l.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
            v = v[1:-1]
        d[k.strip()] = v
    return d


# ------------------------------------------------------------------------------------------------ empreintes
def empreinte_arbre(racine):
    """sha256 stable d'un dossier : liste triée « chemin relatif NUL sha256 » ; indépendante des dates et du format d'archive."""
    h = hashlib.sha256()
    for d, sd, fs in os.walk(racine):
        sd.sort()
        for f in sorted(fs):
            p = os.path.join(d, f)
            rel = os.path.relpath(p, racine).replace(os.sep, "/")
            if rel.split("/")[-1] == "__pycache__" or "/__pycache__/" in "/" + rel:
                continue
            fh = hashlib.sha256(open(p, "rb").read()).hexdigest()
            h.update(rel.encode() + b"\0" + fh.encode() + b"\n")
    return h.hexdigest()


def telecharger(url, dest):
    tmp = dest + ".part"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    os.replace(tmp, dest)


def extraire(archive, addon_id, sortie):
    """Extrait une archive officielle (zip du dépôt : dossier <id>/ ; tar.gz GitHub : dossier <depot>-<rev>/) vers sortie/<id>/.
    Les entrées cachées de premier niveau (.github, .gitignore) sont ignorées ; aucun chemin absolu ni « .. » accepté."""
    cible = os.path.join(sortie, addon_id)
    shutil.rmtree(cible, ignore_errors=True)
    tmp = tempfile.mkdtemp(prefix="kitbox-")
    try:
        if archive.endswith(".zip"):
            with zipfile.ZipFile(archive) as z:
                for n in z.namelist():
                    if n.startswith("/") or ".." in n.split("/"):
                        die("archive suspecte (%s) : %s" % (os.path.basename(archive), n))
                z.extractall(tmp)
        else:
            with tarfile.open(archive) as t:
                for m in t.getmembers():
                    if m.name.startswith("/") or ".." in m.name.split("/") or m.issym() or m.islnk() or m.isdev():
                        if m.issym() or m.islnk():
                            continue
                        die("archive suspecte (%s) : %s" % (os.path.basename(archive), m.name))
                t.extractall(tmp, members=[m for m in t.getmembers() if not (m.issym() or m.islnk())])
        hauts = [x for x in os.listdir(tmp) if not x.startswith(".")]
        if len(hauts) != 1:
            die("archive %s : un seul dossier attendu, trouvé %s" % (os.path.basename(archive), hauts))
        src = os.path.join(tmp, hauts[0])
        for x in os.listdir(src):
            if x.startswith("."):
                p = os.path.join(src, x)
                shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
        ax = os.path.join(src, "addon.xml")
        if not os.path.isfile(ax):
            die("archive %s : addon.xml absent" % os.path.basename(archive))
        r = ET.parse(ax).getroot()
        if r.get("id") != addon_id:
            die("archive %s : id %s, attendu %s" % (os.path.basename(archive), r.get("id"), addon_id))
        shutil.move(src, cible)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return cible


def lire_addon_xml(dossier):
    r = ET.parse(os.path.join(dossier, "addon.xml")).getroot()
    deps = [(i.get("addon"), i.get("version") or "", i.get("optional") == "true") for i in r.iter("import")]
    return r.get("id"), r.get("version"), deps


def vtuple(v):
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.+~-]", re.sub(r"[^0-9.+~-]", "", v or "0"))[:4])


# ------------------------------------------------------------------------------------------------ figer (mainteneur)
def lire_spec(chemin):
    out = []
    for l in open(chemin, encoding="utf-8"):
        l = l.rstrip("\n")
        if not l.strip() or l.lstrip().startswith("#"):
            continue
        p = (l.split("|") + ["", "", "", ""])[:4]
        out.append({"id": p[0].strip(), "version": p[1].strip(), "url": p[2].strip(), "note": p[3].strip()})
    return out


def lire_lock(chemin):
    out = []
    for l in open(chemin, encoding="utf-8"):
        if not l.strip() or l.startswith("#"):
            continue
        p = l.rstrip("\n").split("|")
        out.append({"id": p[0], "version": p[1], "url": p[2], "empreinte": p[3], "origine": p[4], "note": p[5] if len(p) > 5 else ""})
    return out


def nom_cache(e):
    ext = ".zip" if e["url"].endswith(".zip") else ".tar.gz"
    return "%s-%s%s" % (e["id"], e["version"], ext)


def origine_de(url):
    if "jurialmunkey" in url:
        return "repository.jurialmunkey"
    if "mirrors.kodi.tv" in url:
        return "repository.xbmc.org"
    return ""


def cmd_figer(spec, lock, cache):
    os.makedirs(cache, exist_ok=True)
    systeme = {l.strip() for l in open(os.path.join(KITBOX, "manifeste", "systeme-coreelec-21.txt")) if l.strip() and not l.startswith("#")}
    entrees = lire_spec(spec)
    connus = {e["id"]: e for e in entrees}
    log("index officiel Kodi Omega : %s" % INDEX_KODI)
    idx_gz = os.path.join(cache, "index-omega.xml.gz")
    telecharger(INDEX_KODI, idx_gz)
    import gzip
    idx = {a.get("id"): a for a in ET.fromstring(gzip.open(idx_gz).read()).findall("addon")}
    file_ = list(entrees)
    lignes = []
    tmp = tempfile.mkdtemp(prefix="kitbox-figer-")
    try:
        while file_:
            e = file_.pop(0)
            arc = os.path.join(cache, nom_cache(e))
            if not os.path.isfile(arc):
                log("  téléchargement : %s %s" % (e["id"], e["version"]))
                telecharger(e["url"], arc)
            d = extraire(arc, e["id"], tmp)
            aid, ver, deps = lire_addon_xml(d)
            if ver != e["version"]:
                die("%s : version %s dans addon.xml, %s attendue" % (aid, ver, e["version"]))
            emp = empreinte_arbre(d)
            lignes.append("|".join([e["id"], e["version"], e["url"], emp, origine_de(e["url"]), e["note"]]))
            for dep, dv, opt in deps:
                if opt or dep in systeme or dep.startswith("xbmc.") or dep.startswith("kodi."):
                    continue
                if dep in connus:
                    if dv and vtuple(connus[dep]["version"]) < vtuple(dv):
                        die("%s exige %s >= %s, le kit fige %s" % (aid, dep, dv, connus[dep]["version"]))
                    continue
                a = idx.get(dep)
                if a is None:
                    die("%s exige %s, absent de l'index officiel Kodi : à ajouter dans %s" % (aid, dep, spec))
                v = a.get("version")
                if dv and vtuple(v) < vtuple(dv):
                    die("%s exige %s >= %s, l'index officiel n'a que %s" % (aid, dep, dv, v))
                n = {"id": dep, "version": v, "url": "https://mirrors.kodi.tv/addons/omega/%s/%s-%s.zip" % (dep, dep, v),
                     "note": "dépendance de %s (index officiel)" % aid}
                connus[dep] = n
                file_.append(n)
                log("  dépendance ajoutée : %s %s (pour %s)" % (dep, v, aid))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    with open(lock, "w", encoding="utf-8") as f:
        f.write("# Généré par « kit_box.py figer » le %s à partir de %s. NE PAS ÉDITER À LA MAIN.\n" % (
            datetime.date.today().isoformat(), os.path.basename(spec)))
        f.write("# id|version|url officielle|empreinte de l'arbre extrait (sha256)|origine (dépôt Kodi)|note\n")
        f.write("\n".join(lignes) + "\n")
    log("verrou écrit : %s (%d add-ons)" % (lock, len(lignes)))


def cmd_addons_preparer(lock, cache, sortie, hors_ligne=False):
    os.makedirs(cache, exist_ok=True)
    os.makedirs(sortie, exist_ok=True)
    ko = 0
    for e in lire_lock(lock):
        arc = os.path.join(cache, nom_cache(e))
        if not os.path.isfile(arc):
            if hors_ligne:
                log("  ABSENT du cache (hors ligne) : %s %s" % (e["id"], e["version"]))
                ko += 1
                continue
            try:
                telecharger(e["url"], arc)
            except Exception as x:
                log("  ÉCHEC du téléchargement : %s %s (%s) : source officielle déplacée ? voir LISEZMOI, « Si ça échoue »" % (e["id"], e["version"], x))
                ko += 1
                continue
        d = extraire(arc, e["id"], sortie)
        emp = empreinte_arbre(d)
        if emp != e["empreinte"]:
            log("  EMPREINTE DIFFÉRENTE : %s %s (fichier du cache retiré ; rien n'est installé)" % (e["id"], e["version"]))
            os.remove(arc)
            shutil.rmtree(d, ignore_errors=True)
            ko += 1
            continue
        log("  ok : %s %s (%s)" % (e["id"], e["version"], e["origine"] or "source officielle"))
    if ko:
        die("%d add-on(s) tiers non vérifiés : arrêt avant toute écriture sur la box" % ko)


# ------------------------------------------------------------------------------------------------ skin
def option_active(nom):
    """kit-suite-20261224 : option de la box désactivée par box.env (installer-box.sh exporte KB_SANS = options à « non »)."""
    return nom not in [x.strip() for x in os.environ.get("KB_SANS", "").split(",") if x.strip()]


def lire_chaine(chemin):
    out = []
    for l in open(chemin, encoding="utf-8"):
        l = l.strip()
        if not l or l.startswith("#"):
            continue
        p = l.split("|")
        si = next((x[3:] for x in p[4:] if x.startswith("si:")), "")
        opt = next((x[4:] for x in p[4:] if x.startswith("opt:")), "")   # étape jouée seulement si l'option de box.env est active
        out.append({"nom": p[0], "type": p[1], "script": p[2], "fichiers": [x for x in (p[3] if len(p) > 3 else "").split(",") if x], "si": si, "opt": opt})
    return out


def cmd_skin_construire(skin, kit, chaine):
    """Joue la chaîne sur une copie locale (jamais sur la box). KIT = dossier du kit de la box (plan/am6b/kit du dépôt d'origine,
       box/kit de la copie publique) : les scripts y sont relatifs. Une étape « si:X » n'est jouée que si l'étape X l'a été. Types :
       fichiers : script appliquer|verifier FICHIER... (chemins du dossier 1080i)
       dossier  : script appliquer|verifier DOSSIER_1080i
       box      : script prévu pour tourner SUR la box (chemin /storage/... en dur) : joué ici sur une copie où le chemin est remplacé
       francais : traduction française complète du skin
       polices  : dépose les polices du dossier indiqué dans fonts/"""
    d = os.path.join(skin, "1080i")
    ko = 0
    sautees = set()
    for e in lire_chaine(chaine):
        if e["opt"] and not option_active(e["opt"]):
            log("  -- %-28s sautée (option %s=non dans box.env)" % (e["nom"], e["opt"]))
            sautees.add(e["nom"])
            continue
        if e["si"] and e["si"] in sautees:
            log("  -- %-28s sautée (dépend de « %s », sautée)" % (e["nom"], e["si"]))
            sautees.add(e["nom"])
            continue
        sc = os.path.join(kit, e["script"])
        if not os.path.exists(sc):
            log("  ÉCHEC %s : %s absent du kit" % (e["nom"], e["script"]))
            ko += 1
            continue
        if e["type"] == "polices":
            fonts = os.path.join(skin, "fonts")
            ttf = [f for f in sorted(os.listdir(sc)) if f.endswith(".ttf")]
            if not ttf:   # copie publique : polices fabriquées non publiées ; le skin garde ses polices d'origine (latin seulement)
                log("  -- %-28s sautée : aucune police dans %s (copie publique) ; noms japonais ou coréens en cases vides" % (e["nom"], e["script"]))
                sautees.add(e["nom"])
                continue
            for f in ttf:
                shutil.copyfile(os.path.join(sc, f), os.path.join(fonts, f))
            log("  ok %-28s polices déposées (%d)" % (e["nom"], len(ttf)))
            continue
        if e["type"] == "francais":
            fr = os.path.join(skin, "language", "resource.language.fr_fr", "strings.po")
            en = os.path.join(skin, "language", "resource.language.en_gb", "strings.po")
            subprocess.run([sys.executable, "-I", sc, "appliquer", fr, en], capture_output=True)
            r = subprocess.run([sys.executable, "-I", sc, "verifier", fr, en], capture_output=True, text=True)
            ok = r.returncode == 0
            log("  %s %-28s %s" % ("ok" if ok else "ÉCHEC", e["nom"], (r.stdout or r.stderr).strip().splitlines()[0][:90] if (r.stdout or r.stderr).strip() else ""))
            ko += 0 if ok else 1
            continue
        if e["type"] == "box":
            code = open(sc, encoding="utf-8").read().replace("/storage/.kodi/addons/skin.arctic.fuse.3/", skin.rstrip("/") + "/")
            tmp = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8")
            tmp.write(code)
            tmp.close()
            subprocess.run([sys.executable, "-I", tmp.name, "appliquer"], capture_output=True)
            r = subprocess.run([sys.executable, "-I", tmp.name, "etat"], capture_output=True, text=True)
            os.unlink(tmp.name)
            etat = " ".join(r.stdout.split())
            ok = "présent" in etat and "absent" not in etat
            log("  %s %-28s %s" % ("ok" if ok else "ÉCHEC", e["nom"], etat[:90]))
            ko += 0 if ok else 1
            continue
        args = [d] if e["type"] == "dossier" else [os.path.join(d, f) for f in e["fichiers"]]
        a = subprocess.run([sys.executable, "-I", sc, "appliquer"] + args, capture_output=True, text=True)
        v = subprocess.run([sys.executable, "-I", sc, "verifier"] + args, capture_output=True, text=True)
        etat = " ".join((v.stdout + v.stderr).split())
        ok = a.returncode == 0 and "present" in etat and "absent" not in etat and "partiel" not in etat
        log("  %s %-28s %s" % ("ok" if ok else "ÉCHEC", e["nom"], etat[:90] if ok else (etat + " | " + " ".join((a.stdout + a.stderr).split()))[:200]))
        ko += 0 if ok else 1
    # XML bien formés
    mauvais = []
    for f in sorted(os.listdir(d)):
        if f.endswith(".xml"):
            try:
                ET.parse(os.path.join(d, f))
            except ET.ParseError as x:
                mauvais.append("%s (%s)" % (f, x))
    if mauvais:
        log("  ÉCHEC XML mal formés : " + ", ".join(mauvais))
        ko += 1
    else:
        log("  ok XML : tous les fichiers de 1080i sont bien formés")
    if ko:
        die("%d étape(s) de la chaîne du skin en échec : le skin n'est PAS envoyé" % ko)
    log("skin construit : chaîne complète, tout est « présent »")


def cmd_tiers_patcher(addons, kit):
    ko = 0
    t = os.path.join(addons, "plugin.video.themoviedb.helper")
    if os.path.isdir(t):
        subprocess.run([sys.executable, "-I", os.path.join(kit, "tmdbh-fr", "patch-tmdbh.py"), "appliquer", t], capture_output=True)
        r = subprocess.run([sys.executable, "-I", os.path.join(kit, "tmdbh-fr", "patch-tmdbh.py"), "verifier", t], capture_output=True, text=True)
        ok = "absent" not in r.stdout and "present" in r.stdout
        log("  %s TMDb Helper en français (TMDBH-FR) : %s" % ("ok" if ok else "ÉCHEC", " ".join(r.stdout.split())[:120]))
        ko += 0 if ok else 1
    l = os.path.join(addons, "service.languagepreferencemanager")
    if os.path.isdir(l):
        v = ET.parse(os.path.join(l, "addon.xml")).getroot().get("version")
        if v == "1.1.0":
            shutil.copyfile(os.path.join(kit, "lpm-regional", "prefutils.py"), os.path.join(l, "resources", "lib", "prefutils.py"))
            n = open(os.path.join(l, "resources", "lib", "prefutils.py"), encoding="utf-8").read().count("FINITIONS-20261219")
            log("  %s Language Preference Manager : variante régionale après la variante de référence (%d marqueurs)" % ("ok" if n >= 2 else "ÉCHEC", n))
            ko += 0 if n >= 2 else 1
        else:
            log("  ÉCART Language Preference Manager %s : correctif écrit pour 1.1.0, NON posé" % v)
    a = os.path.join(addons, "script.module.autocompletion", "lib", "AutoCompletion.py")
    if os.path.isfile(a):
        s = open(a, encoding="utf-8").read()
        if "client=firefox" not in s:
            s = s.replace('json=t&client=serp"', 'json=t&client=firefox"  # FINITIONS-20261219 : serp renvoie du JSONP')
            open(a, "w", encoding="utf-8").write(s)
        ok = "client=firefox" in s
        log("  %s autocomplétion : fournisseur Google en JSON (client=firefox)" % ("ok" if ok else "ÉCHEC"))
        ko += 0 if ok else 1
    if ko:
        die("%d correctif(s) d'add-ons tiers en échec" % ko)


# adresses de référence dans les valeurs par défaut des add-ons maison (dépôt d'origine, ou copie publique) : serveur 10.0.0.10 (238),
# box de secours 10.0.0.21 (158). Remplacement en UNE passe par table (audit H6 du 23/12/2026) : dans une maison en 10.0.0.x,
# une adresse déjà écrite n'est jamais reprise par une autre règle.
ADRESSES_REFERENCE = re.compile(r"(?<![\d.])10\.0\.0\.(10|238|21|158)(?![\d])")
SERVEUR_REFERENCE = re.compile(r"(?<![\d.])10\.0\.0\.(?:10|238)(?![\d])")   # (gardé pour compatibilité)


def remplacer_references(texte, serveur, secours=None):
    table = {"10": serveur, "238": serveur, "21": secours or "192.0.2.21", "158": secours or "192.0.2.21"}
    return ADRESSES_REFERENCE.subn(lambda m: table[m.group(1)], texte)


def cmd_maison_preparer(kit, liste, sortie, serveur=None, secours=None):
    os.makedirs(sortie, exist_ok=True)
    for l in open(liste, encoding="utf-8"):
        l = l.strip()
        if not l or l.startswith("#"):
            continue
        aid, rel = l.split("|")[:2]
        opt = next((x[4:] for x in l.split("|")[2:] if x.startswith("opt:")), "")
        if opt and not option_active(opt):
            log("  -- %s : non posé (option %s=non dans box.env)" % (aid, opt))
            continue
        src = os.path.join(kit, rel)
        if not os.path.isfile(os.path.join(src, "addon.xml")):
            die("add-on maison absent du kit : %s (%s)" % (aid, src))
        cible = os.path.join(sortie, aid)
        shutil.rmtree(cible, ignore_errors=True)
        shutil.copytree(src, cible, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.avant*", "INSTALLATION.md"))
        n = 0
        if serveur:   # une valeur par défaut ne doit jamais viser une machine du réseau du foyer qui n'est pas son serveur
            for d, _, fs in os.walk(cible):
                for f in fs:
                    if not f.endswith((".py", ".xml", ".json", ".txt")):
                        continue
                    p = os.path.join(d, f)
                    t = open(p, encoding="utf-8").read()
                    t2, k = remplacer_references(t, serveur, secours)
                    if k:
                        open(p, "w", encoding="utf-8").write(t2); n += k
        _, v, _ = lire_addon_xml(cible)
        log("  ok : %s %s (kit maison)%s" % (aid, v, " ; %d valeur(s) par défaut vers le serveur du foyer" % n if n else ""))


# ------------------------------------------------------------------------------------------------ XML Kodi
def ecrire_xml(root, sortie, mode=0o644):
    ET.indent(root, space="    ")
    os.makedirs(os.path.dirname(sortie) or ".", exist_ok=True)
    with open(sortie, "w", encoding="utf-8", newline="\n") as f:
        f.write('<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n")
    os.chmod(sortie, mode)


def fusion_guisettings(entree, reglages):
    root = ET.parse(entree).getroot() if entree and os.path.isfile(entree) and os.path.getsize(entree) else ET.Element("settings", {"version": "2"})
    if root.get("version") is None:
        root.set("version", "2")
    ex = {s.get("id"): s for s in root.iter("setting")}
    for k, v in reglages.items():
        s = ex.get(k)
        if s is None:
            s = ET.SubElement(root, "setting", {"id": k})
        s.attrib.pop("default", None)
        s.text = "true" if v is True else "false" if v is False else str(v)
    return root


def cmd_guisettings_fusionner(entree, sortie, reglages_json):
    r = json.load(open(reglages_json, encoding="utf-8"))
    ecrire_xml(fusion_guisettings(entree, r), sortie, 0o600)
    log("  guisettings : %d réglage(s) posés" % len(r))


def settings_addon(valeurs, base=None):
    """settings.xml d'add-on (version 2) ; base = fichier modèle facultatif dont les autres valeurs sont gardées."""
    root = ET.parse(base).getroot() if base and os.path.isfile(base) else ET.Element("settings", {"version": "2"})
    ex = {s.get("id"): s for s in root.iter("setting")}
    for k, v in valeurs.items():
        s = ex.get(k)
        if s is None:
            s = ET.SubElement(root, "setting", {"id": k})
        s.attrib.pop("default", None)
        s.text = "true" if v is True else "false" if v is False else str(v)
    return root


# ------------------------------------------------------------------------------------------------ génération de l'arbre à déposer
def copier_propre(src, dst):
    """Copie un fichier du kit en retirant les commentaires XML (ils racontent l'historique de la maison de référence)."""
    if src.endswith((".xml", ".xsp")):
        t = open(src, encoding="utf-8").read()
        t = re.sub(r"[ \t]*<!--.*?-->[ \t]*\n?", "", t, flags=re.S)
        os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
        with open(dst, "w", encoding="utf-8") as f:
            f.write(t)
    else:
        shutil.copyfile(src, dst)

REGLAGES_COMMUNS = os.path.join(KITBOX, "manifeste", "reglages-communs.json")
MODELES = os.path.join(KITBOX, "modeles")


def url_smb(hote, partage, dossier=""):
    return "smb://%s/%s/%s" % (hote, partage, (dossier.strip("/") + "/") if dossier else "")


def cmd_generer(conf_json, sortie):
    """Construit SORTIE/storage/... (userdata de Kodi et .config de CoreELEC) à partir de CONF (JSON : maison, secrets, matériel, chemins)."""
    c = json.load(open(conf_json, encoding="utf-8"))
    m, s, mat = c["maison"], c["secrets"], c["materiel"]
    kit = c["kit"]
    U = os.path.join(sortie, "storage", ".kodi", "userdata")
    CFG = os.path.join(sortie, "storage", ".config")
    P = os.path.join(U, "profiles", "home")
    E = os.path.join(U, "profiles", "enfants")
    enfants = mat.get("PROFIL_ENFANTS", "oui") == "oui"
    serveur = m["SERVEUR_IP"]
    partage = m.get("SMB_PARTAGE", "media")
    films = url_smb(serveur, partage, m.get("SMB_DOSSIER_FILMS", "movies"))
    series = url_smb(serveur, partage, m.get("SMB_DOSSIER_SERIES", "tv"))
    os.makedirs(P, exist_ok=True)
    faits = []

    # 1. profils : maître + principal (« home ») + Enfants
    prof = ET.Element("profiles")
    ET.SubElement(prof, "lastloaded").text = "1"
    ET.SubElement(prof, "useloginscreen").text = "false"
    ET.SubElement(prof, "autologin").text = "-1"
    ET.SubElement(prof, "nextIdProfile").text = "3" if enfants else "2"
    def profil(i, nom, d, ecrit_sources):
        p = ET.SubElement(prof, "profile")
        for k, v in (("id", str(i)), ("name", nom)):
            ET.SubElement(p, k).text = v
        ET.SubElement(p, "directory", {"pathversion": "1"}).text = d
        ET.SubElement(p, "thumbnail", {"pathversion": "1"}).text = ""
        for k, v in (("hasdatabases", "true"), ("canwritedatabases", "true"), ("hassources", "true"),
                     ("canwritesources", "true" if ecrit_sources else "false"), ("lockaddonmanager", "false"), ("locksettings", "0"),
                     ("lockfiles", "false"), ("lockmusic", "false"), ("lockvideo", "false"), ("lockpictures", "false"),
                     ("lockprograms", "false"), ("lockgames", "false"), ("lockmode", "0"), ("lockcode", "" if i == 0 else "-")):
            ET.SubElement(p, k).text = v
    profil(0, "Master user", "special://masterprofile/", True)
    profil(1, m.get("KODI_PROFIL_PRINCIPAL") or "home", "profiles/home/", True)
    if enfants:
        profil(2, "Enfants", "profiles/enfants/", False)
    ecrire_xml(prof, os.path.join(U, "profiles.xml"))
    faits.append("profiles.xml : maître, « %s »%s" % (m.get("KODI_PROFIL_PRINCIPAL") or "home", ", « Enfants »" if enfants else ""))

    # 2. guisettings : communs + matériel + serveur web (secrets) ; fusion sur le fichier actuel de la box (deviceuuid, etc. gardés)
    communs = json.load(open(REGLAGES_COMMUNS, encoding="utf-8"))
    web = {"services.webserver": True, "services.webserverport": 8080, "services.webserverauthentication": True,
           "services.webserverusername": s["KODI_WEB_UTILISATEUR"], "services.webserverpassword": s["KODI_WEB_MDP"],
           "services.esenabled": True}
    hw = c["reglages_materiel"]
    base = communs["profils"]
    principal = dict(base, **communs["principal"], **hw, **web)
    for k, cle in (("locale.audiolanguage", "LANGUE_AUDIO"), ("locale.subtitlelanguage", "LANGUE_SOUS_TITRES")):
        if mat.get(cle):
            principal[k] = mat[cle]
    gui_box = c.get("guisettings_box", {})
    def poser_gui(entree, reglages, sortie_f):
        """Fusion à froid ; si la box a déjà toutes ces valeurs, son fichier est repris octet pour octet (rien à envoyer)."""
        if entree and os.path.isfile(entree) and os.path.getsize(entree):
            ex = {s.get("id"): (s.text or "") for s in ET.parse(entree).getroot().iter("setting")}
            norm = lambda v: "true" if v is True else "false" if v is False else str(v)
            if all(ex.get(k) == norm(v) for k, v in reglages.items()):
                os.makedirs(os.path.dirname(sortie_f), exist_ok=True)
                shutil.copyfile(entree, sortie_f)
                os.chmod(sortie_f, 0o600)
                return
        ecrire_xml(fusion_guisettings(entree, reglages), sortie_f, 0o600)
    poser_gui(gui_box.get("home"), principal, os.path.join(P, "guisettings.xml"))
    maitre = dict(communs["maitre"], **hw, **web)
    poser_gui(gui_box.get("maitre"), maitre, os.path.join(U, "guisettings.xml"))
    faits.append("guisettings : %d réglages communs, %d liés au matériel (profil principal et profil maître)" % (len(base) + len(communs["principal"]), len(hw)))
    if enfants:
        os.makedirs(E, exist_ok=True)
        ef = dict(base, **communs["enfants"], **hw, **web)
        poser_gui(gui_box.get("enfants"), ef, os.path.join(E, "guisettings.xml"))
        faits.append("guisettings du profil Enfants (VF, sans sous-titres, pas de suppression de fichiers)")

    # 3. sources, mots de passe SMB (passwords.xml, jamais dans sources.xml), advancedsettings
    src = ET.Element("sources")
    for sec in ("programs", "music", "pictures", "files", "games"):
        ET.SubElement(ET.SubElement(src, sec), "default", {"pathversion": "1"})
    video = ET.SubElement(src, "video")
    ET.SubElement(video, "default", {"pathversion": "1"})
    for nom, chemin in (("Films", films), ("Séries", series)):
        x = ET.SubElement(video, "source")
        ET.SubElement(x, "name").text = nom
        ET.SubElement(x, "path", {"pathversion": "1"}).text = chemin
        ET.SubElement(x, "allowsharing").text = "true"
    ecrire_xml(src, os.path.join(P, "sources.xml"))
    from urllib.parse import quote
    pw = ET.Element("passwords")
    x = ET.SubElement(pw, "path")
    ET.SubElement(x, "from", {"pathversion": "1"}).text = "smb://%s/%s" % (serveur, partage)
    ET.SubElement(x, "to", {"pathversion": "1"}).text = "smb://%s:%s@%s/%s/" % (
        quote(s["SMB_UTILISATEUR"], safe=""), quote(s["SMB_MDP"], safe=""), serveur, partage)
    ecrire_xml(pw, os.path.join(P, "passwords.xml"), 0o600)
    adv = open(os.path.join(MODELES, "advancedsettings.xml"), encoding="utf-8").read()
    os.makedirs(U, exist_ok=True)
    open(os.path.join(U, "advancedsettings.xml"), "w", encoding="utf-8").write(adv)
    faits.append("sources Films %s et Séries %s ; identifiant SMB dans passwords.xml (600) ; advancedsettings.xml" % (films, series))

    # 4. modèles de profils (réglages d'add-ons, nœuds SkinVariables) puis réglages calculés
    def copier_modele(nom, cible):
        src = os.path.join(MODELES, "profils", nom)
        if os.path.isdir(src):
            shutil.copytree(src, cible, dirs_exist_ok=True)
    copier_modele("principal", P)
    if enfants:
        copier_modele("enfants", E)
    jeton_d = s.get("DEMANDES_JETON", "")
    url_d = "http://%s:%s" % (serveur, m.get("PORT_DEMANDES") or "8480")
    url_s = "http://%s:%s" % (serveur, m.get("PORT_STREAMING") or "8481")
    def addon_reglages(prof_dir, aid, valeurs):
        f = os.path.join(prof_dir, "addon_data", aid, "settings.xml")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        ecrire_xml(settings_addon(valeurs, f), f, 0o600)
    for prof_dir in [P] + ([E] if enfants else []):
        addon_reglages(prof_dir, "plugin.video.mes.demandes", {"service_url": url_d, "service_token": jeton_d})
        addon_reglages(prof_dir, "plugin.video.stream.alldebrid", {"serveur_url": url_s, "jeton": s.get("STREAMING_JETON", ""),
                                                                    "secours_hote": serveur})
        if prof_dir == P:   # « Demander » (Radarr / Sonarr) : profil principal seulement, comme la référence
            addon_reglages(prof_dir, "script.demande.media", {
                "radarr_url": "http://%s:%s" % (serveur, m.get("PORT_RADARR") or "7878"), "radarr_key": s.get("RADARR_CLE", ""),
                "movie_profile": m.get("RADARR_PROFIL") or "2160p Remux VO", "movie_root": m.get("RADARR_RACINE") or "/data/library/movies",
                "sonarr_url": "http://%s:%s" % (serveur, m.get("PORT_SONARR") or "8989"), "sonarr_key": s.get("SONARR_CLE", ""),
                "tv_profile": m.get("SONARR_PROFIL") or "WEB-DL 2160p VO", "tv_root": m.get("SONARR_RACINE") or "/data/library/tv"})
        if s.get("OMDB_CLE"):
            addon_reglages(prof_dir, "plugin.video.themoviedb.helper", {"omdb_apikey": s["OMDB_CLE"]})
    ba = os.path.join(U, "addon_data", "plugin.video.bandes.annonces", "config.json")
    os.makedirs(os.path.dirname(ba), exist_ok=True)
    with open(ba, "w", encoding="utf-8") as f:
        json.dump({"url": "http://%s:%s" % (serveur, m.get("PORT_BANDES_ANNONCES") or "8485"), "token": s.get("BANDES_ANNONCES_JETON", "")}, f)
    os.chmod(ba, 0o600)
    faits.append("réglages des add-ons maison : service %s, streaming %s, bandes-annonces, Radarr/Sonarr (jetons non affichés)" % (url_d, url_s))
    for prof_dir in [P] + ([E] if enfants else []):   # lecteurs TMDb Helper (« Lire » par le streaming, « Demander » au profil principal)
        d = os.path.join(prof_dir, "addon_data", "plugin.video.themoviedb.helper", "players")
        os.makedirs(d, exist_ok=True)
        copier_propre(os.path.join(kit, "tmdbhelper-player-stream_alldebrid.json"), os.path.join(d, "stream_alldebrid.json"))
        if prof_dir == P:
            copier_propre(os.path.join(kit, "script.demande.media", "tmdbhelper-player-demande_media.json"), os.path.join(d, "demande_media.json"))
    pl = os.path.join(P, "playlists", "video")
    os.makedirs(pl, exist_ok=True)
    for dossier in ("playlists", "am6b-ux", "v2-accueil"):
        for f in sorted(os.listdir(os.path.join(kit, dossier))):
            if f.endswith(".xsp"):
                nom = f if (f.startswith("kit-") or f.startswith("usb-")) else "kit-" + f
                copier_propre(os.path.join(kit, dossier, f), os.path.join(pl, nom))
    dyn = os.path.join(P, "addon_data", "script.skinvariables", "nodes", "dynamic")
    os.makedirs(dyn, exist_ok=True)
    copier_propre(os.path.join(kit, "v2-accueil", "spotlight-recents.json"), os.path.join(dyn, "spotlight-recents.json"))
    if enfants:
        src_e = os.path.join(kit, "profil-enfants", "arbre", "playlists", "video")
        os.makedirs(os.path.join(E, "playlists", "video"), exist_ok=True)
        for f in sorted(os.listdir(src_e)):
            copier_propre(os.path.join(src_e, f), os.path.join(E, "playlists", "video", f))
    if enfants:   # le profil Enfants partage la bibliothèque, les sources et l'accès SMB du profil principal (comme la référence)
        for nom in ("Database", "sources.xml", "passwords.xml"):
            os.symlink("../home/" + nom, os.path.join(E, nom))
    if mat.get("LANGUE_AUDIO", "English") != "English":   # les règles du modèle (VO anglaise d'abord) contrediraient un choix VF / langue originale
        f = os.path.join(P, "addon_data", "service.languagepreferencemanager", "settings.xml")
        if os.path.isfile(f):
            ecrire_xml(settings_addon({"enableAudio": False}, f), f)
            faits.append("Language Preference Manager : règles audio « VO anglaise d'abord » coupées (choix %s)" % mat.get("LANGUE_AUDIO"))
    sv3 = os.path.join(U, "scripts-v3")
    os.makedirs(sv3, exist_ok=True)
    copier_propre(os.path.join(kit, "design-v3", "scripts-box", "spotlight-actions.py"), os.path.join(sv3, "spotlight-actions.py"))
    faits.append("listes intelligentes, nœud « À la une », boutons du Spotlight (scripts-v3)")

    # 5. touches : bouton marche neutralisé, épisode suivant, menu d'actions, touche rouge CEC ; télécommande Ugoos (remote.conf)
    km = os.path.join(U, "keymaps")
    os.makedirs(km, exist_ok=True)
    copier_propre(os.path.join(kit, "bouton-marche", "zz-bouton-marche-ignorer.xml"), os.path.join(km, "zz-bouton-marche-ignorer.xml"))
    copier_propre(os.path.join(kit, "episode-suivant", "zz-episode-suivant.xml"), os.path.join(km, "zz-episode-suivant.xml"))
    qui = m.get("QUI_REGARDE", "oui") != "non" and option_active("QUI_REGARDE")   # kit-suite-20261224 : option de box.env
    if qui:
        copier_propre(os.path.join(kit, "qui-regarde", "zz-qui-regarde.xml"), os.path.join(km, "zz-qui-regarde.xml"))   # profils-box-20261224 : F7
    pkm = os.path.join(P, "keymaps")
    os.makedirs(pkm, exist_ok=True)
    copier_propre(os.path.join(kit, "menu-actions", "zz-menu-actions.xml"), os.path.join(pkm, "zz-menu-actions.xml"))
    copier_propre(os.path.join(kit, "v2-accueil", "remote.xml"), os.path.join(pkm, "remote.xml"))
    tc = mat.get("TELECOMMANDE", "cec")
    os.makedirs(CFG, exist_ok=True)
    if tc.startswith("ugoos-"):
        shutil.copyfile(os.path.join(MODELES, "telecommandes", tc + ".conf"), os.path.join(CFG, "remote.conf"))
    faits.append("touches : bouton Marche neutralisé, épisode suivant, menu d'actions, touche rouge (CEC)%s%s" % (
        ", « Qui regarde ? » (F7)" if qui else "", " ; télécommande %s (remote.conf officiel CoreELEC)" % tc if tc.startswith("ugoos-") else ""))
    # profils-box-20261224 : « Qui regarde ? » en tête du menu d'alimentation de l'accueil (nœud SkinVariables des profils)
    entree = json.load(open(os.path.join(kit, "qui-regarde", "menu-alimentation-entree.json"), encoding="utf-8"))
    for prof_dir in ([P] + ([E] if enfants else [])) if qui else []:
        mf = os.path.join(prof_dir, "addon_data", "script.skinvariables", "nodes", "skin.arctic.fuse.3", "skinvariables-shortcut-powermenu.json")
        if os.path.isfile(mf):
            menu = json.load(open(mf, encoding="utf-8"))
            if isinstance(menu, list) and not any(isinstance(x, dict) and x.get("path") == entree["path"] for x in menu):
                with open(mf, "w", encoding="utf-8", newline="\n") as f:
                    json.dump([entree] + menu, f, ensure_ascii=False, indent=4)

    # 6. CEC (peripheral_data) : box toujours éveillée (référence) ou qui suit la TV
    cec = ET.parse(os.path.join(MODELES, "cec_CEC_Adapter.xml")).getroot()
    if mat.get("VEILLE_AVEC_TV", "non") == "oui":
        for st in cec.iter("setting"):
            if st.get("id") == "standby_pc_on_tv_standby":
                st.set("value", "13011")
    for d in [os.path.join(U, "peripheral_data"), os.path.join(P, "peripheral_data")] + ([os.path.join(E, "peripheral_data")] if enfants else []):
        ecrire_xml(cec, os.path.join(d, "cec_CEC_Adapter.xml"))
    faits.append("CEC : %s" % ("la box se met en veille avec la TV" if mat.get("VEILLE_AVEC_TV") == "oui" else "box toujours éveillée (comme la référence)"))

    # 7. services CoreELEC (.config)
    os.makedirs(os.path.join(CFG, "system.d", "kodi.service.d"), exist_ok=True)
    copier_propre(os.path.join(kit, "kodi-service", "v1-07-arret-propre.conf"), os.path.join(CFG, "system.d", "kodi.service.d", "v1-07-arret-propre.conf"))
    shutil.copyfile(os.path.join(MODELES, "config", "autostart.sh"), os.path.join(CFG, "autostart.sh"))
    os.chmod(os.path.join(CFG, "autostart.sh"), 0o755)
    os.makedirs(os.path.join(CFG, "sysctl.d"), exist_ok=True)
    shutil.copyfile(os.path.join(MODELES, "config", "90-panne.conf"), os.path.join(CFG, "sysctl.d", "90-panne.conf"))
    os.makedirs(os.path.join(sortie, "storage", ".cache", "services"), exist_ok=True)
    with open(os.path.join(sortie, "storage", ".cache", "services", "iptables.conf"), "w") as f:
        f.write('RULES="home"\n')
    usb = open(os.path.join(kit, "usb-bibliotheque", "usb-bibliotheque.py"), encoding="utf-8").read()
    # sources de référence du script (adresse du serveur d'origine, ou celle de la copie publique / de la pose) -> serveur du foyer
    usb, n = re.subn(r"^(REF_FILMS = )'[^']*'", lambda x: x.group(1) + repr(films), usb, count=1, flags=re.M)
    usb, n2 = re.subn(r"^(REF_SERIES = )'[^']*'", lambda x: x.group(1) + repr(series), usb, count=1, flags=re.M)
    if n + n2 != 2:
        die("usb-bibliotheque.py : REF_FILMS / REF_SERIES introuvables (le script de la box a changé : mettre à jour kit_box.py)")
    os.makedirs(os.path.join(CFG, "usb-bibliotheque"), exist_ok=True)
    with open(os.path.join(CFG, "usb-bibliotheque", "usb-bibliotheque.py"), "w", encoding="utf-8") as f:
        f.write(usb)
    os.chmod(os.path.join(CFG, "usb-bibliotheque", "usb-bibliotheque.py"), 0o755)
    copier_propre(os.path.join(kit, "usb-bibliotheque", "usb-bibliotheque.service"), os.path.join(CFG, "system.d", "usb-bibliotheque.service"))
    services = [("usb-bibliotheque.service", "multi-user.target.wants")]
    if mat.get("RESEAU") == "wifi" and m.get("WIFI_SSID"):
        ww = open(os.path.join(kit, "wifi-watch", "wifi-watch.sh"), encoding="utf-8").read()
        ww = re.sub(r"\$\{WW_SSID:-[^}]*\}", lambda _: "${WW_SSID:-%s}" % m["WIFI_SSID"], ww, count=1)   # réseau du foyer (pas celui d'origine)
        ww = "\n".join(l for l in ww.splitlines() if l.startswith("#!") or not l.lstrip().startswith("#")) + "\n"   # commentaires de la référence retirés
        with open(os.path.join(CFG, "wifi-watch.sh"), "w", encoding="utf-8") as f:
            f.write(ww)
        os.chmod(os.path.join(CFG, "wifi-watch.sh"), 0o755)
        copier_propre(os.path.join(kit, "wifi-watch", "wifi-watch.service"), os.path.join(CFG, "system.d", "wifi-watch.service"))
        services.append(("wifi-watch.service", "multi-user.target.wants"))
    if m.get("HDMI_GARDE", "non") == "oui":
        copier_propre(os.path.join(kit, "hdmi-garde", "hdmi-garde.py"), os.path.join(CFG, "hdmi-garde.py"))
        copier_propre(os.path.join(kit, "hdmi-garde", "hdmi-garde.service"), os.path.join(CFG, "system.d", "hdmi-garde.service"))
        services.append(("hdmi-garde.service", "kodi.service.wants"))
    for svc, cible in services:   # activation = lien symbolique, posé sur la box (pas de systemctl enable sous CoreELEC)
        d = os.path.join(CFG, "system.d", cible)
        os.makedirs(d, exist_ok=True)
        os.symlink("../" + svc, os.path.join(d, svc))
    faits.append("services : %s ; arrêt propre de Kodi, attente du réseau au démarrage, filet noyau, pare-feu « Réseau domestique »" % ", ".join(x for x, _ in services))
    with open(os.path.join(sortie, "generer.json"), "w") as f:
        json.dump({"services": [x for x, _ in services], "enfants": enfants, "films": films, "series": series}, f)
    for f in faits:
        log("  " + f)


# ------------------------------------------------------------------------------------------------ configuration (fichiers env -> JSON)
# Secrets générés par l'installation du serveur (SECRETS_DIR) : (clé du kit, [(fichier, variable), ...], obligatoire)
SOURCES_SECRETS = [
    ("KODI_WEB_UTILISATEUR", [("demandes.env", "KODI_USER"), ("apps.env", "KODI_WEB_USER")], True),
    ("KODI_WEB_MDP", [("demandes.env", "KODI_PASSWORD"), ("apps.env", "KODI_WEB_PASSWORD")], True),
    ("SMB_MDP", [("samba_kodi_password", None)], True),
    ("DEMANDES_JETON", [("demandes.env", "DEMANDES_API_TOKEN")], False),
    ("STREAMING_JETON", [("stream.env", "STREAM_API_TOKEN"), ("demandes.env", "STREAM_API_TOKEN")], False),
    ("BANDES_ANNONCES_JETON", [("trailers.env", "TRAILERS_TOKEN"), ("demandes.env", "TRAILERS_TOKEN")], False),
    ("RADARR_CLE", [("radarr.env", "RADARR__AUTH__APIKEY"), ("demandes.env", "RADARR_API_KEY")], False),
    ("SONARR_CLE", [("sonarr.env", "SONARR__AUTH__APIKEY"), ("demandes.env", "SONARR_API_KEY")], False),
]


def cmd_conf(sortie):
    """Assemble la configuration (JSON, 600) depuis les variables d'environnement KB_* posées par installer-box.sh ;
    écrit aussi SORTIE.auth (« utilisateur:mot de passe » du serveur web de Kodi, 600). N'affiche que des NOMS de secrets."""
    env = os.environ
    maison = lire_env(env.get("KB_MAISON"))
    maison.update({k: v for k, v in lire_env(env.get("KB_BOX")).items() if v != ""})
    sd = env.get("KB_SECRETS_DIR", "")
    secrets, manquants, absents = {}, [], []
    for cle, sources, oblig in SOURCES_SECRETS:
        val = ""
        for fichier, var in sources:
            f = os.path.join(sd, fichier)
            if not os.path.isfile(f):
                continue
            val = open(f, encoding="utf-8").read().strip() if var is None else lire_env(f).get(var, "")
            if val:
                break
        secrets[cle] = val
        if not val:
            (manquants if oblig else absents).append(cle)
    secrets["SMB_UTILISATEUR"] = maison.get("SMB_UTILISATEUR") or lire_env(os.path.join(sd, "apps.env")).get("SAMBA_USER") or "kodi"
    if not maison.get("SERVEUR_IP"):
        die("SERVEUR_IP vide dans maison.env : l'adresse du serveur est indispensable (sources de la box)")
    if manquants:
        die("secret(s) du serveur introuvable(s) dans %s : %s (installer d'abord le serveur, voir LISEZMOI)" % (sd, ", ".join(manquants)))
    if absents:
        log("  ATTENTION : secret(s) absent(s), fonctions correspondantes à régler plus tard : %s" % ", ".join(absents))
    if maison.get("SAMBA_PORT") and maison["SAMBA_PORT"] != "445":
        log("  ATTENTION : SAMBA_PORT=%s : Kodi joint le partage par le port 445 ; voir LISEZMOI (serveur Windows)" % maison["SAMBA_PORT"])
    gd = env.get("KB_GUI_DIR", "")
    c = {"maison": maison, "secrets": secrets, "materiel": lire_env(env.get("KB_MATERIEL")),
         "reglages_materiel": json.load(open(env["KB_REGLMAT"], encoding="utf-8")),
         "kit": env["KB_KIT"],
         "guisettings_box": {k: os.path.join(gd, k + ".xml") for k in ("home", "maitre", "enfants") if gd and os.path.isfile(os.path.join(gd, k + ".xml"))}}
    fd = os.open(sortie, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(c, f)
    fd = os.open(sortie + ".auth", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("%s:%s" % (secrets["KODI_WEB_UTILISATEUR"], secrets["KODI_WEB_MDP"]))
    log("  configuration assemblée : serveur %s ; secrets lus (noms) : %s" % (maison["SERVEUR_IP"], ", ".join(k for k, v in secrets.items() if v)))


def canon_xml(chemin):
    """Forme comparable d'un XML : espaces, ordre des attributs, attribut « default » et <lastdate> (que Kodi écrit lui-même) ignorés."""
    def c(e):
        a = tuple(sorted((k, v) for k, v in e.attrib.items() if k != "default"))
        return (e.tag, a, (e.text or "").strip(), tuple(sorted(c(x) for x in e if x.tag != "lastdate")))
    return c(ET.parse(chemin).getroot())


def cmd_aligner(arbre, copie_box):
    """Pour chaque XML généré dont la box a déjà une version ÉQUIVALENTE (Kodi réécrit ses fichiers à sa façon), reprend les octets de la
    box : la comparaison par empreinte ne signale alors que les vrais changements (relance sans effet = rien à poser)."""
    n = 0
    for d, _, fs in os.walk(arbre):
        for f in fs:
            g = os.path.join(d, f)
            if not f.endswith(".xml") or os.path.islink(g):
                continue
            b = os.path.join(copie_box, os.path.relpath(g, arbre))
            if not os.path.isfile(b) or os.path.islink(b):
                continue
            try:
                if canon_xml(g) == canon_xml(b):
                    mode = os.stat(g).st_mode & 0o777
                    shutil.copyfile(b, g)
                    os.chmod(g, mode)
                    n += 1
            except ET.ParseError:
                continue
    log("  %d fichier(s) déjà équivalent(s) sur la box" % n)


# ------------------------------------------------------------------------------------------------ Addons33.db
def cmd_addons_db(db, liste, origines_json, verifier=False):
    """Inscrit chaque add-on de LISTE (un id par ligne) comme installé et ACTIVÉ ; règle de gel pour ceux marqués « gel ».
    Kodi doit être arrêté. Sans cette inscription, Kodi 19+ désactive un add-on déposé à la main, et un skin désactivé fait revenir Estuary."""
    origines = json.load(open(origines_json, encoding="utf-8"))
    con = sqlite3.connect(db)
    if verifier:
        manque = []
        for l in open(liste, encoding="utf-8"):
            aid = l.strip()
            if not aid:
                continue
            row = con.execute("SELECT enabled FROM installed WHERE addonID=?", (aid,)).fetchone()
            if row is None or not row[0]:
                manque.append(aid)
            elif origines.get(aid, {}).get("gel") and not con.execute("SELECT 1 FROM update_rules WHERE addonID=? AND updateRule=1", (aid,)).fetchone():
                manque.append(aid + " (gel)")
        log("  Addons33.db : %s" % ("conforme" if not manque else "%d inscription(s) à faire : %s" % (len(manque), ", ".join(manque[:8]) + (" …" if len(manque) > 8 else ""))))
        sys.exit(10 if manque else 0)
    if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        die("Addons33.db : intégrité KO")
    cols = {r[1] for r in con.execute("PRAGMA table_info(installed)")}
    if not {"addonID", "enabled", "origin"} <= cols:
        die("Addons33.db : schéma inattendu (%s)" % ", ".join(sorted(cols)))
    maintenant = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    n_new = n_act = 0
    for l in open(liste, encoding="utf-8"):
        aid = l.strip()
        if not aid:
            continue
        o = origines.get(aid, {})
        row = con.execute("SELECT enabled FROM installed WHERE addonID=?", (aid,)).fetchone()
        if row is None:
            con.execute("INSERT INTO installed (addonID, enabled, installDate, lastUpdated, lastUsed, origin, disabledReason) VALUES (?,1,?,?,NULL,?,0)"
                        if "disabledReason" in cols else
                        "INSERT INTO installed (addonID, enabled, installDate, lastUpdated, lastUsed, origin) VALUES (?,1,?,?,NULL,?)",
                        (aid, maintenant, maintenant, o.get("origine", "")))
            n_new += 1
        elif not row[0]:
            con.execute("UPDATE installed SET enabled=1" + (", disabledReason=0" if "disabledReason" in cols else "") + " WHERE addonID=?", (aid,))
            n_act += 1
        if o.get("gel"):
            con.execute("INSERT OR IGNORE INTO update_rules (addonID, updateRule) VALUES (?,1)", (aid,))
    con.commit()
    if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        die("Addons33.db : intégrité KO après écriture")
    gel = con.execute("SELECT count(*) FROM update_rules WHERE updateRule=1").fetchone()[0]
    log("  Addons33.db : %d inscrit(s), %d réactivé(s), %d règle(s) de gel des mises à jour" % (n_new, n_act, gel))


# ------------------------------------------------------------------------------------------------ scrapers (repris de scripts/kodi-outils.py, paramétré)
SURCHARGES = {"language": "fr-FR", "searchlanguage": "fr-FR", "languageDetails": "fr-FR", "tmdbcertcountry": "fr",
              "fanarttv_language": "fr", "enable_fanarttv_artwork": "true", "enable_fanarttv": "true", "fanart": "true"}


def reglages_scraper(chemin):
    if not chemin or not os.path.isfile(chemin) or os.path.getsize(chemin) == 0:
        return None, []
    vals, opts, defauts = {}, {}, {}
    for st in ET.parse(chemin).getroot().iter("setting"):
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
    appl = []
    for sid, v in SURCHARGES.items():
        if sid in vals and (not opts[sid] or v in opts[sid]):
            vals[sid] = v
            appl.append("%s=%s" % (sid, v))
    corps = "".join('<setting id="%s"%s>%s</setting>' % (escape(k, {'"': "&quot;"}), ' default="true"' if vals[k] == defauts[k] else "", escape(v))
                    for k, v in vals.items())
    return '<settings version="2">%s</settings>' % corps, appl


def cmd_scrapers(base, films, series, regl_f, regl_s, simuler=False):
    src = sqlite3.connect(base)
    if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        die("intégrité de la base vidéo KO : étape abandonnée", 3)
    db = src
    if simuler:
        db = sqlite3.connect(":memory:")
        src.backup(db)
    cols = [r[1] for r in db.execute("PRAGMA table_info(path)")]
    if not {"strPath", "strContent", "strScraper", "scanRecursive", "useFolderNames", "strSettings", "noUpdate", "exclude"} <= set(cols):
        die("schéma de la table path inattendu : étape abandonnée (procédure manuelle du LISEZMOI)", 3)
    faits = 0
    for chemin, contenu, scraper, regl, rec, dossiers in ((films, "movies", "metadata.themoviedb.org.python", regl_f, 2147483647, 1),
                                                          (series, "tvshows", "metadata.tvshows.themoviedb.org.python", regl_s, 0, 0)):
        xml, appl = reglages_scraper(regl)
        if xml is None:
            log("  %s : réglages du scraper introuvables -> non configuré (procédure manuelle)" % contenu)
            continue
        row = db.execute("SELECT idPath, strContent, strScraper, strSettings FROM path WHERE strPath=?", (chemin,)).fetchone()
        if row and row[1] == contenu and row[2] == scraper and row[3] == xml:
            log("  %s : %s déjà configuré (%s)" % (contenu, chemin, scraper))
            continue
        if row and row[1] and (row[1] != contenu or row[2] != scraper):
            log("  %s : chemin déjà configuré autrement (%s/%s) -> laissé tel quel" % (contenu, row[1], row[2]))
            continue
        v = {"strContent": contenu, "strScraper": scraper, "scanRecursive": rec, "useFolderNames": dossiers, "strSettings": xml, "noUpdate": 0, "exclude": 0}
        if row:
            db.execute("UPDATE path SET " + ", ".join("%s=?" % k for k in v) + " WHERE idPath=?", (*v.values(), row[0]))
            act = "mis à jour"
        else:
            v["strPath"] = chemin
            if "dateAdded" in cols:
                v["dateAdded"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            db.execute("INSERT INTO path (%s) VALUES (%s)" % (", ".join(v), ", ".join("?" * len(v))), tuple(v.values()))
            act = "créé"
        faits += 1
        log("  %s%s : %s %s -> %s (%s)" % ("[simulation] " if simuler else "", contenu, chemin, act, scraper, ", ".join(appl) or "défauts"))
    db.commit()
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        die("intégrité KO après modification", 3)
    log("  scrapers : %d changement(s)%s" % (faits, " à faire" if simuler else ""))
    if simuler and faits:
        sys.exit(10)


# ------------------------------------------------------------------------------------------------ EDID et questionnaire
def lire(d, f):
    p = os.path.join(d, f)
    return open(p, encoding="utf-8", errors="replace").read() if os.path.isfile(p) else ""


def analyser_edid(d):
    """Lecture tolérante des fichiers de /sys/class/amhdmitx/amhdmitx0 (formats du noyau Amlogic 4.9). Tout ce qui n'est pas reconnu
    est rendu « inconnu » : le questionnaire demande alors."""
    r = {"branche": lire(d, "hpd_state").strip() == "1"}
    disp = [l.strip().rstrip("*") for l in lire(d, "disp_cap").splitlines() if l.strip()]
    r["modes"] = disp
    r["4k"] = any(x.startswith("2160p") or x.startswith("smpte") for x in disp) if disp else None
    r["4k60"] = "2160p60hz" in disp if disp else None
    hdr = lire(d, "hdr_cap")
    if hdr:
        def drapeau(motif):
            m = re.search(motif + r"\s*[:=]\s*(\d)", hdr, re.I)
            return None if m is None else m.group(1) == "1"
        r["hdr10"] = drapeau(r"SMPTE ST 2084")
        r["hlg"] = drapeau(r"Hybrid Log-Gamma")
        r["hdr10plus"] = drapeau(r"HDR10\s*Plus(?: Supported)?")
    else:
        r["hdr10"] = r["hlg"] = r["hdr10plus"] = None
    dv = lire(d, "dv_cap")
    if dv.strip():
        nodv = re.search(r"(not support|don'?t support|no dolby)", dv, re.I)
        r["dv"] = not nodv and ("DV_RGB_444_8BIT" in dv or "LL_" in dv or "DolbyVision" in dv.replace(" ", ""))
        r["dv_tvled"] = "DV_RGB_444_8BIT" in dv
        r["dv_lldv"] = "LL_YCbCr_422_12BIT" in dv or "LL_RGB_444_12BIT" in dv or "LL_RGB_444_10BIT" in dv
    else:
        r["dv"] = r["dv_tvled"] = r["dv_lldv"] = None
    aud = lire(d, "aud_cap")
    if aud.strip():
        a = aud.lower()
        r["audio"] = {"pcm_canaux": max([int(x) for x in re.findall(r"pcm[^\n]*?(\d)\s*ch", a)] or [2]),
                      "ac3": "ac-3" in a or "ac3" in a or "dolby digital" in a,
                      "eac3": "dolby digital+" in a or "e-ac3" in a or "eac3" in a or "dd+" in a,
                      "dts": "dts" in a, "dtshd": "dts-hd" in a or "dtshd" in a, "truehd": "mat" in a or "truehd" in a or "mlp" in a}
    else:
        r["audio"] = None
    return r


def cmd_edid(d):
    print(json.dumps(analyser_edid(d), ensure_ascii=False, indent=1))


QUESTIONS = [
    # (clé, question, choix {valeur: explication}, défaut calculé)
    ("TV_4K", "Le téléviseur est-il 4K (UHD) ?", {"oui": "interface en 3840x2160 à 60 Hz, films 4K à leur vraie cadence",
                                                 "non": "interface en 1920x1080 à 60 Hz"}),
    ("TV_HDR", "Quel HDR le téléviseur affiche-t-il ?", {
        "dv": "Dolby Vision (et HDR10) : la box envoie le Dolby Vision tel quel, la TV fait le réglage fin (« TV-led »)",
        "hdr10plus": "HDR10+ et HDR10, sans Dolby Vision (Samsung, Philips…) : la box envoie la couche HDR10 des films Dolby Vision",
        "hdr10": "HDR10 seul : même chose, sans métadonnées dynamiques",
        "sdr": "pas de HDR : la box ne doit pas envoyer de HDR (tone mapping vers SDR par la box)"}),
    ("SON_BRANCHEMENT", "Comment la box est-elle branchée pour le son ? (barre de son Samsung HW-Q990C : voir LISEZMOI, « Brancher »)", {
        "tv-earc": "box -> téléviseur, puis téléviseur -> barre par eARC (prise HDMI « eARC » de la TV) : image directe (Dolby Vision sûr) ; son sans perte SI la TV relaie le bitstream en eARC (TrueHD/Atmos presque toujours ; DTS-HD/DTS:X selon la marque)",
        "barre-hdmi": "box -> entrée HDMI IN de la barre -> téléviseur : son sans perte garanti (TrueHD/Atmos, DTS-HD MA/DTS:X) ; image limitée à 4K 60 Hz (HDMI 2.0), Dolby Vision non garanti",
        "tv-arc": "box -> téléviseur -> barre par ARC simple (TV sans eARC) : Dolby Digital, DD+ (Atmos) et DTS seulement ; à éviter si la barre a une entrée HDMI libre",
        "tv-seule": "haut-parleurs du téléviseur (pas de barre) : stéréo, la box décode tout"}),
    ("TELECOMMANDE", "Quelle télécommande sera utilisée ?", {
        "cec": "télécommande du téléviseur (HDMI-CEC) : rien à installer, touche rouge = menu",
        "ugoos-am6": "télécommande infrarouge Ugoos livrée avec la box (modèle « AM6 ») : remote.conf officiel CoreELEC",
        "ugoos-ur01": "télécommande Ugoos UR-01 : remote.conf officiel CoreELEC (partie infrarouge)",
        "ugoos-ur02": "télécommande Ugoos UR-02 : remote.conf officiel CoreELEC (partie infrarouge)",
        "flirc": "récepteur Flirc USB (comme la box de référence) : les touches se programment dans le logiciel Flirc, sur un ordinateur"}),
    ("RESEAU", "La box est-elle reliée par câble ou par Wi-Fi ?", {"cable": "câble Ethernet (conseillé pour les remux 4K)",
                                                                   "wifi": "Wi-Fi 5 GHz : surveillance de reconnexion après une coupure (wifi-watch)"}),
    ("VEILLE_AVEC_TV", "La box doit-elle se mettre en veille quand on éteint la TV ?", {
        "non": "box toujours éveillée (comme la référence) : nouveautés et bibliothèque à jour, Wi-Fi stable ; quelques watts en continu",
        "oui": "la box suit la TV (CEC) : économie, mais les nouveautés n'arrivent qu'au prochain démarrage de Kodi"}),
    ("PROFIL_ENFANTS", "Créer le profil « Enfants » ?", {"oui": "profil Enfants : films et séries familiaux, VF, sans sous-titres",
                                                        "non": "un seul profil"}),
    ("LANGUE_AUDIO", "Langue audio préférée ?", {"English": "VO anglaise d'abord (sous-titres français), comme la référence",
                                                 "French": "VF d'abord", "original": "langue originale du film"}),
    ("LANGUE_SOUS_TITRES", "Sous-titres par défaut ?", {"French": "français", "none": "aucun", "forced_only": "seulement les sous-titres forcés"}),
]


def defauts_edid(e, maison=None):
    maison = maison or {}
    dft = {"TV_4K": "oui", "TV_HDR": "hdr10", "SON_BRANCHEMENT": "tv-earc", "TELECOMMANDE": "cec", "RESEAU": "cable",
           "VEILLE_AVEC_TV": "non", "PROFIL_ENFANTS": "oui", "LANGUE_AUDIO": "English", "LANGUE_SOUS_TITRES": "French"}
    pourquoi = {}
    if maison.get("PREFERENCE_LANGUE") == "vf":
        dft["LANGUE_AUDIO"] = "French"; pourquoi["LANGUE_AUDIO"] = "PREFERENCE_LANGUE=vf dans maison.env"
    if maison.get("QUALITE_MAX") == "1080p":
        dft["TV_4K"] = "non"; pourquoi["TV_4K"] = "QUALITE_MAX=1080p dans maison.env"
    if e.get("4k") is False:
        dft["TV_4K"] = "non"; pourquoi["TV_4K"] = "aucun mode 2160p annoncé par l'écran"
    elif e.get("4k"):
        pourquoi["TV_4K"] = "l'écran annonce le 2160p"
    if e.get("dv"):
        dft["TV_HDR"] = "dv"; pourquoi["TV_HDR"] = "l'écran annonce le Dolby Vision (%s)" % ("TV-led" if e.get("dv_tvled") else "player-led seul")
    elif e.get("hdr10plus"):
        dft["TV_HDR"] = "hdr10plus"; pourquoi["TV_HDR"] = "l'écran annonce le HDR10+"
    elif e.get("hdr10"):
        dft["TV_HDR"] = "hdr10"; pourquoi["TV_HDR"] = "l'écran annonce le HDR10 (ST 2084)"
    elif e.get("hdr10") is False:
        dft["TV_HDR"] = "sdr"; pourquoi["TV_HDR"] = "l'écran n'annonce aucun HDR"
    a = e.get("audio")
    if a:
        if a.get("truehd") and a.get("dtshd"):
            pourquoi["SON_BRANCHEMENT"] = "l'appareil branché à la box annonce TrueHD et DTS-HD (barre en eARC ou barre entre box et TV)"
        elif a.get("truehd"):
            pourquoi["SON_BRANCHEMENT"] = "TrueHD annoncé mais pas DTS-HD : barre derrière un téléviseur en eARC qui ne relaie pas le DTS sans perte"
        elif not (a.get("eac3") or a.get("ac3")):
            dft["SON_BRANCHEMENT"] = "tv-seule"; pourquoi["SON_BRANCHEMENT"] = "aucun format compressé annoncé : son par la TV"
        else:
            dft["SON_BRANCHEMENT"] = "tv-arc"; pourquoi["SON_BRANCHEMENT"] = "seuls des formats avec perte sont annoncés (ARC ?) : vérifier le branchement"
    return dft, pourquoi


def reglages_materiel(rep, edid):
    """Réponses -> réglages Kodi / CoreELEC. Chaque choix est expliqué en une phrase. Retour : (réglages, explications).
    Ne touche JAMAIS aux réglages Dolby Vision propres à un téléviseur (VSVDB, luminances) : CoreELEC les lit dans l'EDID."""
    g, ex = {}, []
    quatrek = rep["TV_4K"] == "oui"
    g["videoscreen.screenmode"] = "0384002160060.00000pstd" if quatrek else "0192001080060.00000pstd"
    g["videoscreen.resolution"] = 43 if quatrek else 16
    taux = ["023.97602", "024.00000", "025.00000", "029.97003", "030.00000", "050.00000", "059.94006", "060.00000"]
    defs = (["0384002160", "0192001080"] if quatrek else ["0192001080"])
    g["videoscreen.whitelist"] = ",".join("%s%spstd" % (r, t) for r in defs for t in taux) + ","
    g["videoplayer.adjustrefreshrate"] = 2
    son = rep["SON_BRANCHEMENT"]
    g["videoscreen.delayrefreshchange"] = 20 if son in ("barre-hdmi", "tv-earc", "tv-arc") else 15
    ex.append("Interface en %s à 60 Hz (menus fluides) ; chaque film passe à sa cadence d'origine (23,976, 24, 25, 50 Hz…) grâce à la liste blanche de %d modes." % (
        "2160p" if quatrek else "1080p", len(defs) * len(taux)))
    ex.append("Pause de %.1f s au changement de fréquence : le temps que le téléviseur%s se cale, pour ne perdre ni le début de l'image ni celui du son." % (
        g["videoscreen.delayrefreshchange"] / 10, " et la barre de son" if son != "tv-seule" else ""))
    hdr = rep["TV_HDR"]
    if hdr == "dv":
        g.update({"coreelec.amlogic.dolbyvision.mode": 1, "coreelec.amlogic.dolbyvision.type": 0})
        ex.append("Dolby Vision « à la demande », piloté par le téléviseur (TV-led) : c'est la TV qui adapte l'image, comme sur la box de référence.")
        if son == "barre-hdmi":
            ex.append("ATTENTION : avec la barre entre la box et la TV, le Dolby Vision n'est pas garanti (un cas AM6B+ / HW-Q990C sans Dolby Vision est rapporté) : à vérifier avec un film Dolby Vision, sinon brancher la box sur la TV.")
    elif hdr in ("hdr10plus", "hdr10"):
        ex.append("Téléviseur sans Dolby Vision : les films Dolby Vision profil 7 ou 8 sont envoyés en HDR10 (leur image de base) ; les rares fichiers profil 5 (streaming) auront des couleurs fausses.")
        if hdr == "hdr10plus":
            ex.append("HDR10+ transmis tel quel au téléviseur (métadonnées dynamiques).")
    else:
        ex.append("Téléviseur sans HDR : CoreELEC convertit l'HDR en SDR (rien à régler).")
    if quatrek and son == "barre-hdmi":
        ex.append("Couleur en 4:2:2 ou 4:2:0 en 4K HDR (choix automatique de CoreELEC) : c'est ce que laisse passer l'entrée HDMI 2.0 de la barre (le 4:4:4 n'y passe qu'en 8 bits).")
    hdmi = "ALSA:hdmi:CARD=AMLAUGESOUND,DEV=0|AML-AUGESOUND"
    g["audiooutput.audiodevice"] = hdmi
    g["audiooutput.passthroughdevice"] = hdmi
    if son in ("tv-earc", "barre-hdmi"):
        a = (edid or {}).get("audio") or {}
        hd = son == "barre-hdmi" or a.get("truehd") is not False
        dtshd = son == "barre-hdmi" or a.get("dtshd") is not False
        g.update({"audiooutput.channels": 10, "audiooutput.passthrough": True, "audiooutput.ac3passthrough": True,
                  "audiooutput.eac3passthrough": True, "audiooutput.dtspassthrough": True,
                  "audiooutput.truehdpassthrough": hd, "audiooutput.dtshdpassthrough": dtshd, "audiooutput.ac3transcode": False})
        ex.append("Son « bitstream » (passthrough) : la barre décode elle-même Dolby Digital, Dolby Digital Plus (Atmos)%s%s, DTS ; la box n'y touche pas." % (
            ", TrueHD (Atmos)" if hd else "", ", DTS-HD MA (DTS:X)" if dtshd else ""))
        if son == "tv-earc" and not (hd and dtshd):
            ex.append("Le téléviseur n'annonce pas tous les formats sans perte en eARC : ceux qui manquent sont décodés par la box et envoyés en PCM multicanal (aucune perte, mais sans Atmos / DTS:X).")
        if son == "tv-earc":
            ex.append("Côté téléviseur : sortie son « eARC » et format audio numérique « Passthrough / Auto » (sinon la TV réduit tout en Dolby Digital).")
        ex.append("7.1 canaux déclarés : les pistes PCM (FLAC, AAC multicanal) arrivent à la barre sans réduction en stéréo.")
    elif son == "tv-arc":
        g.update({"audiooutput.channels": 8, "audiooutput.passthrough": True, "audiooutput.ac3passthrough": True, "audiooutput.eac3passthrough": True,
                  "audiooutput.dtspassthrough": True, "audiooutput.truehdpassthrough": False, "audiooutput.dtshdpassthrough": False,
                  "audiooutput.ac3transcode": True})
        ex.append("ARC simple : TrueHD et DTS-HD désactivés (l'ARC ne les transporte pas) ; les pistes sans perte sont décodées par la box puis réencodées en Dolby Digital 5.1 ; DD+ (Atmos) et DTS passent tels quels.")
    else:
        g.update({"audiooutput.channels": 1, "audiooutput.passthrough": False, "audiooutput.ac3transcode": False})
        ex.append("Haut-parleurs du téléviseur : la box décode tout et envoie de la stéréo.")
    return g, ex


def cmd_questionnaire(edid_json, sortie, reponses=None, non_interactif=False, maison=None):
    e = json.load(open(edid_json, encoding="utf-8")) if edid_json and os.path.isfile(edid_json) else {}
    dft, pourquoi = defauts_edid(e, lire_env(maison) if maison else {})
    deja = lire_env(reponses) if reponses else {}
    rep = {}
    for cle, q, choix in QUESTIONS:
        d = deja.get(cle, dft[cle])
        if d not in choix:
            die("réponse %s=%s invalide (choix : %s)" % (cle, d, ", ".join(choix)))
        if non_interactif or cle in deja:
            rep[cle] = d
            continue
        print("\n" + q)
        for i, (v, t) in enumerate(choix.items(), 1):
            print("  %d. %s%s : %s" % (i, v, " (proposé)" if v == d else "", t))
        if cle in pourquoi:
            print("  (détecté : %s)" % pourquoi[cle])
        while True:
            try:
                x = input("Votre choix [Entrée = %s] : " % d).strip()
            except EOFError:
                x = ""
            if not x:
                rep[cle] = d
                break
            if x.isdigit() and 1 <= int(x) <= len(choix):
                rep[cle] = list(choix)[int(x) - 1]
                break
            if x in choix:
                rep[cle] = x
                break
            print("  réponse non comprise")
    with open(sortie, "w", encoding="utf-8") as f:
        f.write("# Réponses au questionnaire matériel (%s). Modifiable à la main, puis relancer installer-box.sh --appliquer.\n" % datetime.datetime.now().strftime("%d/%m/%Y %H:%M"))
        for cle, q, choix in QUESTIONS:
            f.write("# %s\n%s=%s\n" % (q, cle, rep[cle]))
    g, ex = reglages_materiel(rep, e)
    log("\nChoix retenus :")
    for cle, q, choix in QUESTIONS:
        log("  %-20s %-12s %s%s" % (cle, rep[cle], choix[rep[cle]], (" (détecté : %s)" % pourquoi[cle]) if cle in pourquoi and rep[cle] == dft[cle] else ""))
    log("\nRéglages qui en découlent :")
    for x in ex:
        log("  - " + x)


def cmd_reglages_materiel(materiel_env, edid_json, sortie):
    rep = lire_env(materiel_env)
    dft, _ = defauts_edid({})
    for k in dft:
        rep.setdefault(k, dft[k])
    e = json.load(open(edid_json, encoding="utf-8")) if edid_json and os.path.isfile(edid_json) else {}
    g, ex = reglages_materiel(rep, e)
    json.dump(g, open(sortie, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    for x in ex:
        log("  - " + x)


# ------------------------------------------------------------------------------------------------ JSON-RPC et contrôle
def rpc(url, auth_fichier, methode, params=None, timeout=20):
    corps = json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/jsonrpc", data=corps, headers={"Content-Type": "application/json"})
    if auth_fichier:
        req.add_header("Authorization", "Basic " + base64.b64encode(open(auth_fichier, "rb").read().strip()).decode())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read())
    if "error" in d:
        raise RuntimeError("%s : %s" % (methode, d["error"].get("message")))
    return d.get("result")


def cmd_rpc(url, auth, methode, params=None):
    print(json.dumps(rpc(url, auth, methode, json.loads(params) if params else None), ensure_ascii=False))


def cmd_attendre(url, auth, delai=180):
    fin = time.time() + int(delai)
    while time.time() < fin:
        try:
            if rpc(url, auth, "JSONRPC.Ping", timeout=5) == "pong":
                log("  Kodi répond (JSON-RPC authentifié)")
                return
        except Exception:
            pass
        time.sleep(3)
    die("Kodi ne répond pas en JSON-RPC après %s s" % delai)


def cmd_activer(url, auth, liste):
    """Active par JSON-RPC chaque add-on de LISTE encore inactif (filet : l'inscription dans Addons33.db suffit d'ordinaire)."""
    n = ko = 0
    for l in open(liste, encoding="utf-8"):
        aid = l.strip()
        if not aid:
            continue
        try:
            d = (rpc(url, auth, "Addons.GetAddonDetails", {"addonid": aid, "properties": ["enabled"]}) or {}).get("addon", {})
        except Exception as x:
            log("  [KO] %s inconnu de Kodi (%s)" % (aid, x))
            ko += 1
            continue
        if not d.get("enabled"):
            rpc(url, auth, "Addons.SetAddonEnabled", {"addonid": aid, "enabled": True})
            n += 1
            log("  activé : %s" % aid)
    log("  add-ons : %d activé(s) par JSON-RPC, %d inconnu(s)" % (n, ko))
    sys.exit(1 if ko else 0)


def cmd_controle(url, auth, attendus_json):
    a = json.load(open(attendus_json, encoding="utf-8"))
    ko = 0
    def ok(c, t):
        nonlocal ko
        log("  %s %s" % ("[OK]" if c else "[KO]", t))
        ko += 0 if c else 1
    try:
        ok(rpc(url, auth, "JSONRPC.Ping") == "pong", "JSON-RPC authentifié : pong")
    except Exception as x:
        ok(False, "JSON-RPC injoignable (%s)" % x)
        die("auto-contrôle impossible")
    prof = (rpc(url, auth, "Profiles.GetCurrentProfile") or {}).get("label")
    ok(prof == a["profil"], "profil chargé : %s" % prof)
    profils = [p.get("label") for p in (rpc(url, auth, "Profiles.GetProfiles") or {}).get("profiles", [])]
    for p in a.get("profils", []):
        ok(p in profils, "profil « %s » présent" % p)
    skin = (rpc(url, auth, "Settings.GetSettingValue", {"setting": "lookandfeel.skin"}) or {}).get("value")
    ok(skin == "skin.arctic.fuse.3", "habillage actif : %s" % skin)
    actifs = {x["addonid"]: x for x in (rpc(url, auth, "Addons.GetAddons", {"properties": ["enabled", "version", "broken"]}) or {}).get("addons", [])}
    manq = [x for x in a["addons"] if x not in actifs]
    inact = [x for x in a["addons"] if x in actifs and not actifs[x].get("enabled")]
    casses = [x for x in a["addons"] if x in actifs and actifs[x].get("broken")]
    ok(not manq, "add-ons connus de Kodi : %d/%d%s" % (len(a["addons"]) - len(manq), len(a["addons"]), (" ; absents : " + ", ".join(manq)) if manq else ""))
    ok(not inact, "add-ons actifs%s" % ((" ; inactifs : " + ", ".join(inact)) if inact else ""))
    ok(not casses, "aucun add-on signalé cassé%s" % ((" : " + ", ".join(casses)) if casses else ""))
    srcs = {s["file"]: s["label"] for s in (rpc(url, auth, "Files.GetSources", {"media": "video"}) or {}).get("sources", [])}
    for chemin in a["sources"]:
        if chemin not in srcs:
            ok(False, "source %s absente" % chemin)
            continue
        try:
            n = len((rpc(url, auth, "Files.GetDirectory", {"directory": chemin, "media": "video"}, timeout=40) or {}).get("files") or [])
            ok(True, "source « %s » joignable (%d élément(s))" % (srcs[chemin], n))
        except Exception as x:
            ok(False, "source « %s » injoignable : %s (identifiant SMB, partage, pare-feu du serveur ?)" % (srcs[chemin], x))
    if a.get("scanner"):
        avant = (rpc(url, auth, "VideoLibrary.GetMovies", {"limits": {"start": 0, "end": 1}}) or {}).get("limits", {}).get("total", 0)
        avs = (rpc(url, auth, "VideoLibrary.GetTVShows", {"limits": {"start": 0, "end": 1}}) or {}).get("limits", {}).get("total", 0)
        rpc(url, auth, "VideoLibrary.Scan", {"showdialogs": False})
        log("  analyse de la bibliothèque lancée (films : %d, séries : %d avant)" % (avant, avs))
        fin = time.time() + int(a.get("attente_scan", 240))
        apres = avant
        apss = avs
        while time.time() < fin:
            time.sleep(10)
            apres = (rpc(url, auth, "VideoLibrary.GetMovies", {"limits": {"start": 0, "end": 1}}) or {}).get("limits", {}).get("total", 0)
            apss = (rpc(url, auth, "VideoLibrary.GetTVShows", {"limits": {"start": 0, "end": 1}}) or {}).get("limits", {}).get("total", 0)
            if apres > avant or apss > avs:
                break
        ok(apres + apss > 0, "bibliothèque : %d film(s), %d série(s) (avant : %d, %d)%s" % (
            apres, apss, avant, avs, "" if apres + apss > 0 else " : rien trouvé (partage vide, ou analyse encore en cours : regarder à l'écran)"))
    log("  bilan de l'auto-contrôle : %s" % ("tout est conforme" if not ko else "%d point(s) à revoir" % ko))
    sys.exit(1 if ko else 0)


# ------------------------------------------------------------------------------------------------ modèles (mainteneur)
CLES_SECRETES = re.compile(r"(apikey|api_key|token|password|passwd|secret|jeton|clientkey|_key$|^key$|client_id|lastlogin)", re.I)
# motifs génériques (adresses du réseau d'origine, adresses MAC) + motifs privés du dépôt d'origine, lus dans un fichier NON publié
MOTIFS_PRIVES = os.environ.get("KIT_BOX_MOTIFS_PRIVES") or os.path.join(KITBOX, "manifeste", "motifs-prives.txt")


def lire_motifs_prives(chemin=MOTIFS_PRIVES):
    """[(motif, admis_dans_l_arbre)] ; fichier absent (copie publique) : liste vide."""
    try:
        lignes = open(chemin, encoding="utf-8").read().splitlines()
    except OSError:
        return []
    return [(l.lstrip("~"), l.startswith("~")) for l in (x.strip() for x in lignes) if l and not l.startswith("#")]


INTERDITS = [re.compile(p, re.I) for p in [r"\b10\.0\.0\.\d+\b", r"\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b"] + [m for m, _ in lire_motifs_prives()]]


def nettoyer_settings(f):
    """Retire d'un settings.xml d'add-on les réglages secrets ou personnels (valeur vidée)."""
    r = ET.parse(f).getroot()
    retires = []
    for s in r.iter("setting"):
        sid = s.get("id") or ""
        if CLES_SECRETES.search(sid) or sid in ("startup.imagefolder", "startup.videopath"):
            if (s.text or "").strip():
                retires.append(sid)
            s.text = ""
            s.set("default", "true")
    ecrire_xml(r, f)
    return retires


def cmd_modeles_extraire(archive, kit, sortie):
    """Prend une sauvegarde de la box de référence (box-*.tar.zst de scripts/sauvegarde-box.sh), en tire SEULEMENT des réglages
    d'interface (réglages d'add-ons, nœuds SkinVariables), retire secrets et données personnelles, puis applique les lots posés
    après la date de l'archive (design v3, design TV, Up Next du 22/12)."""
    tmp = tempfile.mkdtemp(prefix="kitbox-modeles-")
    try:
        cmd = "zstd -dc %s | tar -x -C %s storage/.kodi/userdata/profiles" % (archive, tmp)
        subprocess.run(cmd, shell=True, check=True)
        base = os.path.join(tmp, "storage", ".kodi", "userdata", "profiles")
        garder = {
            "principal": ("home", ["skin.arctic.fuse.3/settings.xml", "service.upnext/settings.xml", "service.languagepreferencemanager/settings.xml",
                                   "metadata.themoviedb.org.python/settings.xml", "metadata.tvshows.themoviedb.org.python/settings.xml",
                                   "plugin.video.themoviedb.helper/settings.xml", "service.seance.cinema/settings.xml",
                                   "script.skinvariables/skin.arctic.fuse.3-viewtypes.json"]),
            "enfants": ("enfants", ["skin.arctic.fuse.3/settings.xml", "service.upnext/settings.xml", "service.languagepreferencemanager/settings.xml",
                                    "metadata.tvshows.themoviedb.org.python/settings.xml", "plugin.video.themoviedb.helper/settings.xml"]),
        }
        shutil.rmtree(os.path.join(sortie, "profils"), ignore_errors=True)
        for nom, (rep, fichiers) in garder.items():
            for f in fichiers:
                s = os.path.join(base, rep, "addon_data", f)
                if not os.path.isfile(s):
                    log("  (absent de l'archive : %s/%s)" % (rep, f))
                    continue
                c = os.path.join(sortie, "profils", nom, "addon_data", f)
                os.makedirs(os.path.dirname(c), exist_ok=True)
                shutil.copyfile(s, c)
                if f.endswith(".xml"):
                    r = nettoyer_settings(c)
                    if r:
                        log("  %s/%s : réglage(s) personnel(s) ou secret(s) vidé(s) : %s" % (nom, f, ", ".join(r)))
            nd = os.path.join(base, rep, "addon_data", "script.skinvariables", "nodes", "skin.arctic.fuse.3")
            if os.path.isdir(nd):
                c = os.path.join(sortie, "profils", nom, "addon_data", "script.skinvariables", "nodes", "skin.arctic.fuse.3")
                shutil.copytree(nd, c, dirs_exist_ok=True)
        # lots posés après l'archive du 19/12 (box de référence) :
        np_ = os.path.join(sortie, "profils", "principal", "addon_data", "script.skinvariables", "nodes", "skin.arctic.fuse.3")
        for f in sorted(os.listdir(os.path.join(kit, "design-tv", "json", "apres"))):           # design TV (22/12, 7 lots)
            shutil.copyfile(os.path.join(kit, "design-tv", "json", "apres", f), os.path.join(np_, f))
        log("  nœuds SkinVariables du design TV (22/12) : %s" % ", ".join(sorted(os.listdir(os.path.join(kit, "design-tv", "json", "apres")))))
        sk = os.path.join(sortie, "profils", "principal", "addon_data", "skin.arctic.fuse.3", "settings.xml")
        skin_reglages = {  # design v3 (reglages-skin-v3.py) et design TV (lots « reglages » et « fiche »), 22/12 ; Kodi range les noms en minuscules
            "infoline.movie.enableyear": "true", "infoline.tvshow.enableyear": "true", "infoline.movie.disableduration": "false",
            "footer.disablestudio": "true", "infotags.enableaudiocodec": "false", "infotags.enableaudiochannels": "false",
            "infoline.movie.disablestars": "true", "infoline.tvshow.disablestars": "true", "infoline.season.disablestars": "true",
            "infoline.episode.disablestars": "true", "ratings.enablecolor": "false",
            "dialoginfo.movies.item01": "Trailer", "dialoginfo.movies.item02": "UserRating", "dialoginfo.movies.item03": ""}
        r = ET.parse(sk).getroot()
        ex = {s.get("id"): s for s in r.iter("setting")}
        for k, v in skin_reglages.items():
            s = ex.get(k)
            if s is None:
                s = ET.SubElement(r, "setting", {"id": k, "type": "string" if k.startswith("dialoginfo") else "bool"})
            s.attrib.pop("default", None)
            s.text = v
        ecrire_xml(r, sk)
        log("  réglages du skin des lots design v3 et design TV : %d" % len(skin_reglages))
        for nom, valeurs in (("principal", {"includeWatched": "true", "enablePlaylist": "true", "autoPlayCreditsTime": "15"}),
                             ("enfants", {"includeWatched": "true", "enablePlaylist": "true"})):       # épisode suivant (22/12)
            f = os.path.join(sortie, "profils", nom, "addon_data", "service.upnext", "settings.xml")
            ecrire_xml(settings_addon(valeurs, f), f)
        log("  Up Next : revisionnage, listes de lecture, fenêtre au générique (épisode suivant du 22/12)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    n = cmd_scanner(os.path.join(sortie, "profils"), sortir=False)
    if n:
        die("%d trace(s) personnelle(s) restante(s) dans les modèles : à corriger avant livraison" % n)


def cmd_scanner(dossier, sortir=True):
    n = 0
    for d, _, fs in os.walk(dossier):
        if "__pycache__" in d or "/tests/" in d + "/":
            continue
        for f in fs:
            p = os.path.join(d, f)
            if f.endswith((".png", ".jpg", ".ttf", ".zip", ".gz", ".db", ".pyc", ".wav")):
                continue
            try:
                t = open(p, encoding="utf-8").read()
            except UnicodeDecodeError:
                continue
            for i, l in enumerate(t.splitlines(), 1):
                for r in INTERDITS:
                    if r.search(l):
                        log("  trace : %s:%d (%s)" % (os.path.relpath(p, dossier), i, r.pattern))
                        n += 1
    if sortir:
        log("  %d trace(s) trouvée(s)" % n)
        sys.exit(1 if n else 0)
    return n


# ------------------------------------------------------------------------------------------------ main
def main(a):
    if not a:
        print(__doc__)
        sys.exit(2)
    c, r = a[0], a[1:]
    hl = "--hors-ligne" in r
    r = [x for x in r if x != "--hors-ligne"]
    if c == "figer": cmd_figer(*r)
    elif c == "addons-preparer": cmd_addons_preparer(*r, hors_ligne=hl)
    elif c == "skin-construire": cmd_skin_construire(*r)
    elif c == "tiers-patcher": cmd_tiers_patcher(*r)
    elif c == "maison-preparer": cmd_maison_preparer(*r)
    elif c == "generer": cmd_generer(*r)
    elif c == "conf": cmd_conf(*r)
    elif c == "aligner": cmd_aligner(*r)
    elif c == "guisettings-fusionner": cmd_guisettings_fusionner(*r)
    elif c == "addons-db":
        v = "--verifier" in r
        cmd_addons_db(*[x for x in r if x != "--verifier"], verifier=v)
    elif c == "activer": cmd_activer(*r)
    elif c == "scrapers":
        sim = "--simuler" in r
        cmd_scrapers(*[x for x in r if x != "--simuler"], simuler=sim)
    elif c == "edid": cmd_edid(*r)
    elif c == "questionnaire":
        rep = r[r.index("--reponses") + 1] if "--reponses" in r else None
        ni = "--non-interactif" in r
        mai = r[r.index("--maison") + 1] if "--maison" in r else None
        cmd_questionnaire(r[0], r[1], rep, ni, mai)
    elif c == "reglages-materiel": cmd_reglages_materiel(*r)
    elif c == "rpc": cmd_rpc(*r)
    elif c == "attendre": cmd_attendre(*r)
    elif c == "controle": cmd_controle(*r)
    elif c == "modeles-extraire": cmd_modeles_extraire(*r)
    elif c == "scanner": cmd_scanner(*r)
    else:
        die("sous-commande inconnue : %s" % c, 2)


if __name__ == "__main__":
    main(sys.argv[1:])
