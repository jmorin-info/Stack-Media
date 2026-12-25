#!/usr/bin/env python3
"""reglages-dv-box.py : résumé des réglages Dolby Vision de la box, lu dans une SAUVEGARDE déjà prise sur la station (chantier
chaine-image-20261225, P-7 ; détection du build P-6). AUCUNE requête vers la box ni vers la TV : seule l'archive locale est lue.

  Lit dans l'archive box-AAAAMMJJ-HHMMSS.tar.zst (scripts/sauvegarde-box.sh) : storage/.kodi/userdata/profiles/home/guisettings.xml
  (profil « home », celui de jmorin), seulement les clés coreelec.amlogic.dolbyvision.*, videoplayer.convertdovi et allowedhdrformats ;
  les empreintes de dovi.ko (flash et storage/.config) et dovi5.ko. Aucun autre contenu de l'archive n'est lu ni recopié (elle contient
  des secrets : mots de passe SMB, phrase Wi-Fi, clés SSH).
  Écrit pour la page : config/demandes/data/home-cinema/reglages-dv.json (644, media), daté, avec la mention « relevé du JJ/MM ».
  Compare au profil de la chaîne (config/home-cinema/chaine-decodage.json, clé « image ») : chaque écart est dit (une remise à zéro
  après une mise à jour se voit ainsi). Avec --build (passé par sauvegarde-box.sh, lu dans /etc/os-release de la box au moment de la
  sauvegarde), écrit aussi box-….build.json à côté de l'archive (600) et des conseils adaptés au build (P-6).

usage : python3 -I reglages-dv-box.py --simuler   [--archive A] [--build VERSION]   affiche le résumé ; n'écrit rien
        python3 -I reglages-dv-box.py --appliquer [--archive A] [--build VERSION]   écrit le résumé (et box-….build.json si --build)
        python3 -I reglages-dv-box.py --retour                                      supprime le résumé (copie dans les sauvegardes du chantier)
Archive par défaut : la plus récente de /srv/media/library/.sauvegardes-box puis /var/lib/media-sauvegardes/box.
"""
import datetime, glob, hashlib, json, os, re, shutil, subprocess, sys, tarfile, tempfile, time

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
DESTS = [d for d in os.environ.get("REGLAGES_DV_ARCHIVES", "/srv/media/library/.sauvegardes-box:/var/lib/media-sauvegardes/box").split(":") if d]
SORTIE = os.environ.get("REGLAGES_DV_SORTIE", PILE + "/config/demandes/data/home-cinema/reglages-dv.json")
PROFIL = os.environ.get("REGLAGES_DV_PROFIL", PILE + "/config/home-cinema/chaine-decodage.json")
SAUVEGARDES = "/var/lib/autre-service/sauvegardes/chaine-image-20261225"
GUI = "storage/.kodi/userdata/profiles/home/guisettings.xml"
MODULES = {"flash/dovi.ko": "dovi.ko (flash)", "storage/.config/dovi.ko": "dovi.ko (storage/.config)", "storage/.config/dovi5.ko": "dovi5.ko"}
MEDIA_UID, MEDIA_GID = 985, 966
RE_ARCHIVE = re.compile(r"^box-(\d{8})-(\d{6})\.tar\.zst$")
RE_REGLAGE = re.compile(r'<setting id="(coreelec\.amlogic\.dolbyvision\.[a-z0-9.]+|videoplayer\.(?:convertdovi|allowedhdrformats))"[^>]*>([^<]{0,40})</setting>')

OFF_ON = {"true": "oui", "false": "non"}
VS10 = {"0": "Dolby Vision", "5": "Off"}
# (clé, libellé, traduction des valeurs connues, clé du profil P-2 et valeur attendue en clair)
LIGNES = [
    ("coreelec.amlogic.dolbyvision.mode", "Mode Dolby Vision", {"1": "à la demande"}, None),
    ("coreelec.amlogic.dolbyvision.type", "Type Dolby Vision", {"0": "Display Led (TV-led : la TV calcule l'image)"}, ("mode_dv", "TV-led", "0")),
    ("coreelec.amlogic.dolbyvision.video.processor", "Processeur vidéo de la box", {"0": "Off"}, None),
    ("videoplayer.convertdovi", "Conversion P7 → P8 (jetterait la FEL)", {"0": "Off"}, ("convertdovi", False, "0")),
    ("coreelec.amlogic.dolbyvision.cmv40.append", "Ajout CM v4.0 à la volée", {"0": "Off"}, ("cmv40_append", "Off", "0")),
    ("coreelec.amlogic.dolbyvision.hdr10plus.convert", "HDR10+ → Dolby Vision", OFF_ON, ("hdr10plus_convert", False, "false")),
    ("coreelec.amlogic.dolbyvision.vs10.sdr8", "VS10 SDR 8 bits", VS10, ("vs10", "Off", "5")),
    ("coreelec.amlogic.dolbyvision.vs10.sdr10", "VS10 SDR 10 bits", VS10, ("vs10", "Off", "5")),
    ("coreelec.amlogic.dolbyvision.vs10.hdr10", "VS10 HDR10", VS10, ("vs10", "Off", "5")),
    ("coreelec.amlogic.dolbyvision.vs10.hdr10plus", "VS10 HDR10+", VS10, ("vs10", "Off", "5")),
    ("coreelec.amlogic.dolbyvision.vs10.hdrhlg", "VS10 HLG", VS10, ("vs10", "Off", "5")),
    ("coreelec.amlogic.dolbyvision.vs10.dv", "VS10 Dolby Vision", VS10, None),
    ("coreelec.amlogic.dolbyvision.vsvdb.inject", "Injection VSVDB (à ne jamais activer sur le C4)", OFF_ON, ("vsvdb_injection", False, "false")),
    ("coreelec.amlogic.dolbyvision.std.source.metadata.level5", "Cadre L5 de la source (TV-led)", OFF_ON, ("level5_source", True, "true")),
    ("coreelec.amlogic.dolbyvision.dual.priority", "Priorité double couche DV / HDR10+", {"0": "Dolby Vision"}, None),
]


def archives():
    out = []
    for d in DESTS:
        out += [p for p in glob.glob(os.path.join(d, "box-*.tar.zst")) if RE_ARCHIVE.match(os.path.basename(p))]
    return sorted(out, key=lambda p: os.path.basename(p))


def lire_archive(chemin):
    """-> ({clé: valeur} du profil home, {module: sha256}). Flux zstd -> tar, lecture des seuls membres utiles."""
    reglages, modules = {}, {}
    p = subprocess.Popen(["zstd", "-dcq", chemin], stdout=subprocess.PIPE)
    try:
        with tarfile.open(fileobj=p.stdout, mode="r|") as t:
            for m in t:
                if not m.isfile() or (m.name != GUI and m.name not in MODULES):
                    continue
                f = t.extractfile(m)
                if m.name == GUI:
                    reglages = dict(RE_REGLAGE.findall(f.read(4_000_000).decode("utf-8", "replace")))
                else:
                    modules[MODULES[m.name]] = hashlib.sha256(f.read()).hexdigest()
    finally:
        p.stdout.close(); p.wait()
    return reglages, modules


def date_archive(chemin):
    m = RE_ARCHIVE.match(os.path.basename(chemin))
    return datetime.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")


def nom_build(version):
    """« 21.3-Omega_avdvplus_R10_20260905215525 » -> « avdvplus R10 » ; officiel, p3i, cpm reconnus ; sinon la version brute."""
    v = version or ""
    for motif, nom in ((r"avdvplus_R(\d+)", "avdvplus R%s"), (r"\.A(\d+)(?:-HEVC)?\b", "cpm A%s"), (r"(?i)p3i|pannal", "p3i (pannal)")):
        m = re.search(motif, v)
        if m:
            return nom % m.group(1) if "%s" in nom else nom
    m = re.match(r"^(\d+\.\d+(?:\.\d+)?)-(\w+?)(?:_|$)", v)
    return ("CoreELEC officiel %s" % m.group(1)) if m else (v[:60] or None)


def conseils_build(build, prevu="avdvplus R10"):
    """P-6 : conseils adaptés au build relevé (texte simple, pour la fiche « À ton retour »)."""
    b = build or ""
    if not b:
        return ["Build de la box inconnu : le relever (os-release) à la prochaine sauvegarde."]
    c = []
    if b != prevu:
        c.append("La box n'est plus en %s mais en %s : refaire tout le relevé des réglages Dolby Vision (R-2) et l'essai FEL (E1)." % (prevu, b))
    if b.startswith("avdvplus"):
        c.append("Après une mise à jour d'avdvplus, les réglages Dolby Vision repartent par défaut (« DV as VS10 Only ») : remettre le type "
                 "sur Display Led (K-15), VS10 Off, ajout CM v4.0 à la valeur décidée.")
        c.append("Options propres à avdvplus disponibles : ajout CM v4.0 (Off / Auto / On) et HDR10+ → Dolby Vision, à essayer à l'œil seulement.")
    elif b.startswith("CoreELEC officiel"):
        c.append("Build officielle : pas d'ajout CM v4.0 ni de dovi5.ko d'avdvplus ; la lecture de la FEL est à revérifier à l'écran (E1).")
    elif b.startswith("p3i"):
        c.append("Build p3i : FEL à revérifier (tickets FEL n° 159 et n° 154 ouverts au 13/12) ; dovi5.ko repris d'avdvplus.")
    elif b.startswith("cpm"):
        c.append("Build cpm : base plus ancienne et non maintenue (A15 limitée au HEVC) ; revenir en avdvplus R10 est conseillé.")
    c.append("Ni player-led (DV-LL) ni injection VSVDB sur la LG C4 (K-16).")
    return c


def resumer(reglages, modules, profil, quand, archive, build=None, build_source=None):
    img = (profil or {}).get("image") or {}
    lignes, ecarts = [], []
    for cle, lib, trad, attendu in LIGNES:
        brut = reglages.get(cle)
        val = None if brut is None else trad.get(brut, "valeur %s (sens à lire à l'écran de la box)" % brut)
        l = {"cle": cle.replace("coreelec.amlogic.dolbyvision.", ""), "libelle": lib, "valeur": val if val is not None else "absent",
             "brut": brut}
        if attendu and brut is not None and brut != attendu[2]:
            l["ecart"] = "le profil de la chaîne attend %s" % ({True: "oui", False: "non"}.get(attendu[1], attendu[1]))
            ecarts.append("%s : %s (profil : %s)" % (lib, val, {True: "oui", False: "non"}.get(attendu[1], attendu[1])))
        lignes.append(l)
    for nom, h in (img.get("modules") or {}).items():
        if nom in modules and not modules[nom].startswith(h):
            ecarts.append("%s : empreinte différente de celle de la R10" % nom)
    ddmm = quand.strftime("%d/%m")
    court = []
    g = lambda k: reglages.get("coreelec.amlogic.dolbyvision." + k)
    court.append("TV-led" if g("type") == "0" else "type %s" % g("type"))
    court.append("VS10 coupé" if all(g("vs10." + x) == "5" for x in ("sdr8", "sdr10", "hdr10", "hdrhlg")) else "VS10 actif sur au moins un format")
    court.append("ajout CM v4.0 coupé" if g("cmv40.append") == "0" else "ajout CM v4.0 actif")
    court.append("HDR10+ → DV coupé" if g("hdr10plus.convert") == "false" else "HDR10+ → DV actif")
    court.append("injection VSVDB coupée" if g("vsvdb.inject") == "false" else "injection VSVDB ACTIVE")
    build = build or img.get("build")
    return {
        "genere": datetime.datetime.now().isoformat(timespec="seconds"),
        "releve_du": quand.strftime("%Y-%m-%d"),
        "mention": "relevé du %s" % ddmm,
        "source": "sauvegarde de la box du %s (%s), profil « home » ; la box n'a pas été interrogée" % (quand.strftime("%d/%m/%Y %H:%M"), os.path.basename(archive)),
        "build": build,
        "build_source": build_source or ("profil de la chaîne (relevé du %s)" % ddmm if build else None),
        "lignee": img.get("lignee"),
        "phrase": "Réglages Dolby Vision de la box (relevé du %s) : %s." % (ddmm, ", ".join(court)),
        "reglages": lignes,
        "modules": {k: v[:16] for k, v in sorted(modules.items())},
        "ecarts": ecarts,
        "conforme": not ecarts,
        "conseils": conseils_build(build),
        "lisez_moi": "Écrit par scripts/reglages-dv-box.py (chaine-image-20261225, P-7) à partir de la dernière sauvegarde de la box présente sur la "
                     "station ; jamais par une requête à la box. Affichage seulement. « ecarts » : différences avec le profil de la chaîne "
                     "(config/home-cinema/chaine-decodage.json, clé image).",
    }


def ecrire(p, obj, mode=0o644, media=True):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s." % os.path.basename(p), dir=os.path.dirname(p))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, mode)
    if media and os.geteuid() == 0:
        try:
            os.chown(tmp, MEDIA_UID, MEDIA_GID)
        except OSError:
            pass
    os.replace(tmp, p)


def main(a):
    def opt(nom):
        return a[a.index(nom) + 1] if nom in a and a.index(nom) + 1 < len(a) else None
    if "--retour" in a:
        if os.path.exists(SORTIE):
            os.makedirs(SAUVEGARDES, exist_ok=True)
            shutil.copy2(SORTIE, "%s/reglages-dv-%s.json" % (SAUVEGARDES, time.strftime("%Y%m%d-%H%M%S")))
            os.remove(SORTIE)
        print("résumé supprimé (copie dans %s)" % SAUVEGARDES)
        return 0
    if not ("--simuler" in a or "--appliquer" in a):
        print("usage : voir l'en-tête du script (--simuler, --appliquer, --retour)", file=sys.stderr)
        return 2
    arch = opt("--archive") or (archives() or [None])[-1]
    if not arch or not os.path.exists(arch) or not RE_ARCHIVE.match(os.path.basename(arch)):
        print("aucune sauvegarde de la box lisible", file=sys.stderr)
        return 1
    try:
        profil = json.load(open(PROFIL, encoding="utf-8"))
    except (OSError, ValueError):
        profil = {}
    reglages, modules = lire_archive(arch)
    if not reglages:
        print("réglages Dolby Vision introuvables dans %s" % os.path.basename(arch), file=sys.stderr)
        return 1
    version = opt("--build")
    build = nom_build(version) if version else None
    r = resumer(reglages, modules, profil, date_archive(arch), arch, build, "os-release de la box au moment de la sauvegarde" if build else None)
    if "--appliquer" in a:
        ecrire(SORTIE, r)
        if version:
            ecrire(arch[:-len(".tar.zst")] + ".build.json", {"version": version, "build": build, "modules": r["modules"],
                                                              "date": r["releve_du"]}, 0o600, media=False)
        print("écrit : %s" % SORTIE)
    print(r["phrase"])
    for e in r["ecarts"]:
        print("ÉCART : " + e)
    if "--simuler" in a:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
