#!/usr/bin/env python3
"""Écran de chargement du skin (Arctic Fuse 3) : diaporama de fonds tirés de la médiathèque, renouvelé à chaque passage.

Le skin affiche au démarrage, à la place de sa scène d'origine, les images du dossier désigné par le réglage
Skin.String(Startup.ImageFolder) (multiimage aléatoire, 5 s par image). Ce script choisit des titres de la bibliothèque Kodi
(ajouts récents, mieux notés en 4K HDR, séries en cours, vus récemment), télécharge leur fond, le recadre en 1920x1080 et
dépose le jeu sur la box, en local (affichage immédiat, même avant le Wi-Fi). Un jeu par profil : « home » et « enfants »
(animation et familial seulement). Aucune image d'horreur.

  kodi-fonds-demarrage.py --simuler            choisit et liste, ne télécharge rien, n'écrit rien
  kodi-fonds-demarrage.py --appliquer          dépose le jeu sur la box et règle le dossier du skin s'il est vide
  kodi-fonds-demarrage.py --retour             remet la scène d'origine du skin (les images restent sur la box)
Options : --nombre N (défaut 28 pour home, 16 pour enfants), --profil home|enfants|tous (défaut tous),
          --forcer (renouvelle même si c'est déjà fait aujourd'hui).
Rattrapage (19/12) : la minuterie repasse dans la journée ; un profil déjà renouvelé aujourd'hui est sauté, si bien qu'un passage
reporté (verrou tenu, lecture en cours, box éteinte) est rejoué au passage suivant au lieu d'attendre le lendemain.
Profil non ouvert : son réglage de skin est écrit directement dans profiles/<profil>/addon_data/skin.arctic.fuse.3/settings.xml
(Kodi ne relit ce fichier qu'à l'ouverture du profil), seulement si la valeur est vide ou déjà la nôtre.

Garde-fous : KODI-VERROU respecté (et pris pendant l'écriture), box injoignable = report sans erreur, jeu remplacé d'un seul
coup (dossier préparé à côté puis échangé), moins de 8 images valides = rien n'est changé. Aucun secret affiché ni passé en argument."""
import base64, hashlib, io, json, os, random, shutil, subprocess, sys, tempfile, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
PILE = "/srv/media-stack"; VERROU = PILE + "/KODI-VERROU"
RACINE_BOX = "/storage/.kodi/userdata/fonds-demarrage"
ETAT = PILE + "/config/fonds-demarrage"
REGLAGE = "Startup.ImageFolder"
MINIMUM = 8
EXCLUS = {"horreur", "horror"}
ENFANTS = {"animation", "familial", "family", "kids", "enfants"}
ADULTES = {"horreur", "horror", "thriller", "crime", "guerre", "war", "érotique"}


def log(m):
    print(m, flush=True)


def env(f, k, defaut=None):
    try:
        for l in open(f"{PILE}/secrets/{f}"):
            if l.startswith(k + "="):
                return l.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        pass
    if defaut is None:
        sys.exit("secret manquant : " + k)
    return defaut


HOTE = env("media.env", "COREELEC_HOST")


def rpc(methode, params=None, delai=60):
    return lc.kodi_rpc(methode, params, timeout=delai)      # lib_commun (22/12/2026) : repli CPL, liste noire, erreurs claires


def ssh(args, entree=None, delai=120, binaire="ssh"):
    """SSH/SCP vers la box : le mot de passe est lu dans les secrets par un script SSH_ASKPASS éphémère (jamais en argument)."""
    fd, ask = tempfile.mkstemp(prefix="askpass.", dir="/dev/shm")
    try:
        os.write(fd, b"#!/bin/sh\ngrep -m1 '^COREELEC_PASSWORD=' " + f"{PILE}/secrets/media.env".encode() + b" | cut -d= -f2- | tr -d \"\\\"'\"\n")
        os.close(fd); os.chmod(ask, 0o700)
        e = dict(os.environ, SSH_ASKPASS=ask, SSH_ASKPASS_REQUIRE="force", DISPLAY="none:0")
        # environnement-20261225 : clé d'hôte de la box lue dans config/kodi-ssh/known_hosts (comme outils/box/kodi-rssh.sh) ; le bac à sable
        # de l'unité (ProtectHome=yes, durcissement du 24/12) masque /root/.ssh : « No ED25519 host key is known » le 25/12 à 17:19.
        opts = ["-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={PILE}/config/kodi-ssh/known_hosts", "-o", "ConnectTimeout=8", "-o", "PubkeyAuthentication=no", "-o", "NumberOfPasswordPrompts=1",
                "-o", "PreferredAuthentications=password,keyboard-interactive"]
        return subprocess.run(["setsid", "-w", binaire] + opts + args, env=e, input=entree, capture_output=True, timeout=delai)
    finally:
        try:
            os.unlink(ask)
        except OSError:
            pass


STATION = env("media.env", "STATION_IP", "10.0.0.10")
LOCAUX = [(f"smb://{STATION}/media/", "/srv/media/library/"), (f"smb://{STATION}/trident/films/", "/srv/media/trident/Films/"),
          (f"smb://{STATION}/trident/series/", "/srv/media/trident/Séries/")]


def url_image(art):
    """image://https%3a%2f%2f.../ -> https://... ; image://smb%3a%2f%2f<station>/... -> fichier de la station. Rien d'autre n'est accepté."""
    if not art:
        return None
    u = art
    if u.startswith("image://"):
        u = urllib.parse.unquote(u[len("image://"):].rstrip("/"))
    if u.startswith("https://"):
        return u
    for pref, racine in LOCAUX:
        if u.startswith(pref):
            f = os.path.normpath(racine + u[len(pref):])
            return f if f.startswith(racine) and os.path.isfile(f) else None
    return None


def genres(x):
    return {g.strip().lower() for g in (x.get("genre") or [])}


def est_4k_hdr(x):
    for v in (x.get("streamdetails") or {}).get("video") or []:
        if (v.get("height") or 0) >= 1600 and (v.get("hdrtype") or ""):
            return True
    return False


def choisir(profil, nombre, graine):
    films = rpc("VideoLibrary.GetMovies", {"properties": ["title", "art", "genre", "rating", "votes", "dateadded", "lastplayed", "streamdetails", "year"]}, 180).get("movies", [])
    series = rpc("VideoLibrary.GetTVShows", {"properties": ["title", "art", "genre", "rating", "dateadded", "lastplayed", "watchedepisodes", "episode", "year"]}, 120).get("tvshows", [])
    cand = []
    for typ, lst in (("film", films), ("série", series)):
        for x in lst:
            u = url_image((x.get("art") or {}).get("fanart"))
            g = genres(x)
            if not u or g & EXCLUS:
                continue
            if profil == "enfants" and (not g & ENFANTS or g & ADULTES):
                continue
            cand.append(dict(x, _type=typ, _url=u, _4k=typ == "film" and est_4k_hdr(x),
                             _encours=typ == "série" and 0 < (x.get("watchedepisodes") or 0) < (x.get("episode") or 0)))
    rnd = random.Random(graine)
    paniers = [   # (nom, part du jeu, liste triée)
        ("ajouts récents", 0.35, sorted(cand, key=lambda x: x.get("dateadded") or "", reverse=True)[:40]),
        ("mieux notés en 4K HDR", 0.25, sorted([x for x in cand if x["_4k"] and (x.get("rating") or 0) >= 7.3], key=lambda x: x.get("rating") or 0, reverse=True)[:60]),
        ("séries en cours", 0.20, sorted([x for x in cand if x["_encours"]], key=lambda x: x.get("lastplayed") or "", reverse=True)[:20]),
        ("vus récemment", 0.20, sorted([x for x in cand if x.get("lastplayed")], key=lambda x: x["lastplayed"], reverse=True)[:30]),
    ]
    choix, vus = [], set()
    for nom, part, lst in paniers:
        quota = max(2, round(nombre * part))
        tirage = lst[:max(3, quota // 2)] + rnd.sample(lst[max(3, quota // 2):], k=min(len(lst[max(3, quota // 2):]), quota))
        n = 0
        for x in tirage:
            if x["_url"] in vus or n >= quota:
                continue
            vus.add(x["_url"]); n += 1
            choix.append(dict(x, _panier=nom))
    reste = [x for x in sorted(cand, key=lambda x: x.get("rating") or 0, reverse=True) if x["_url"] not in vus]
    for x in reste[:max(0, nombre - len(choix))]:   # bibliothèque trop petite pour les paniers (profil enfants) : compléter par les mieux notés
        vus.add(x["_url"]); choix.append(dict(x, _panier="mieux notés"))
    return choix[:nombre], len(cand)


def preparer(choix, dossier):
    """Télécharge et recadre en 1920x1080 ; -> nombre d'images valides."""
    from PIL import Image
    ok = 0
    for x in choix:
        try:
            if x["_url"].startswith("/"):
                with open(x["_url"], "rb") as h:
                    brut = h.read(40_000_000)
            else:
                r = urllib.request.Request(x["_url"], headers={"User-Agent": "Mozilla/5.0"})
                brut = urllib.request.urlopen(r, timeout=30).read(40_000_000)
            im = Image.open(io.BytesIO(brut)).convert("RGB")
            if im.width < 1280 or im.height < 720:
                log(f"  ignoré (trop petit, {im.width}x{im.height}) : {x['title']}")
                continue
            ech = max(1920 / im.width, 1080 / im.height)
            im = im.resize((round(im.width * ech), round(im.height * ech)), Image.LANCZOS)
            g, h = (im.width - 1920) // 2, (im.height - 1080) // 2
            im = im.crop((g, h, g + 1920, h + 1080))
            nom = hashlib.sha1(x["_url"].encode()).hexdigest()[:16] + ".jpg"
            im.save(os.path.join(dossier, nom), "JPEG", quality=88, optimize=True, progressive=False)
            x["_fichier"] = nom; ok += 1
        except Exception as e:
            log(f"  ignoré ({type(e).__name__}) : {x['title']}")
    return ok


def deposer(profil, dossier, choix):
    dest, neuf, vieux = f"{RACINE_BOX}/{profil}", f"{RACINE_BOX}/.{profil}.neuf", f"{RACINE_BOX}/.{profil}.vieux"
    r = ssh([f"root@{HOTE}", f"mkdir -p {RACINE_BOX} && rm -rf {neuf} {vieux} && mkdir {neuf} && df -m /storage | tail -1"])
    if r.returncode:
        raise RuntimeError("préparation du dossier sur la box : " + r.stderr.decode(errors="replace")[-200:])
    libre = int(r.stdout.decode().split()[3])
    if libre < 500:
        raise RuntimeError(f"moins de 500 Mo libres sur /storage ({libre} Mo)")
    fichiers = [os.path.join(dossier, x["_fichier"]) for x in choix if x.get("_fichier")]
    r = ssh(["-q"] + fichiers + [f"root@{HOTE}:{neuf}/"], binaire="scp", delai=600)
    if r.returncode:
        raise RuntimeError("copie vers la box : " + r.stderr.decode(errors="replace")[-200:])
    r = ssh([f"root@{HOTE}", f"n=$(ls {neuf} | wc -l); [ \"$n\" -eq {len(fichiers)} ] || exit 3; "
             f"[ -d {dest} ] && mv {dest} {vieux}; mv {neuf} {dest} && rm -rf {vieux}; ls {dest} | wc -l; du -sm {dest} | cut -f1"])
    if r.returncode:
        raise RuntimeError("échange du dossier sur la box (code %d)" % r.returncode)
    n, mo = r.stdout.decode().split()[:2]
    return int(n), int(mo)


REGLAGES_SKIN = "/storage/.kodi/userdata/profiles/%s/addon_data/skin.arctic.fuse.3/settings.xml"


def deja_fait(profil):
    try:
        return time.strftime("%Y-%m-%d", time.localtime(json.load(open(f"{ETAT}/{profil}.json"))["maj"])) == time.strftime("%Y-%m-%d")
    except (OSError, ValueError, KeyError):
        return False


def regler_fichier(profil, valeur):
    """Profil NON ouvert : écrit Startup.ImageFolder dans son settings.xml de skin, par remplacement atomique sur la box.
    -> 'fait' | 'deja' | 'personnalise' | 'absent' | 'echec'. Une copie .avant-fonds est gardée une fois."""
    f = REGLAGES_SKIN % profil
    r = ssh([f"root@{HOTE}", f"cat '{f}'"])
    if r.returncode:
        return "absent"
    texte = r.stdout.decode("utf-8")
    import re as _re
    m = _re.search(r'(<setting id="startup\.imagefolder" type="string")(?: */>|>([^<]*)</setting>)', texte)
    if not m:
        return "absent"
    courant = (m.group(2) or "").strip()
    if courant == valeur:
        return "deja"
    if courant:
        return "personnalise"
    neuf = texte[:m.start()] + f'{m.group(1)}>{valeur}</setting>' + texte[m.end():]
    try:
        ET_ = __import__("xml.etree.ElementTree", fromlist=["x"])
        ET_.fromstring(neuf.encode("utf-8"))
    except Exception:
        return "echec"
    r = ssh([f"root@{HOTE}", f"[ -e '{f}.avant-fonds' ] || cp -p '{f}' '{f}.avant-fonds'; cat > '{f}.neuf' && mv '{f}.neuf' '{f}' && grep -c 'startup.imagefolder\" type=\"string\">{valeur}<' '{f}'"],
            entree=neuf.encode("utf-8"))
    return "fait" if r.returncode == 0 and r.stdout.decode().strip() == "1" else "echec"


def profil_actif():
    return (rpc("Profiles.GetCurrentProfile") or {}).get("label", "")


def regler(profil, valeur):
    """Règle (ou vide, valeur = '') le dossier d'images de démarrage du skin pour le profil ACTIF. -> True si fait."""
    cmd = f"Skin.SetString({REGLAGE},{valeur})" if valeur else f"Skin.Reset({REGLAGE})"
    r = ssh([f"root@{HOTE}", f"kodi-send --action='{cmd}' >/dev/null"])
    return r.returncode == 0


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : kodi-fonds-demarrage.py (--simuler|--appliquer|--retour) [--nombre N] [--profil home|enfants|tous]", file=sys.stderr)
        return 2
    mode = a[0]
    def opt(nom, defaut):
        return a[a.index(nom) + 1] if nom in a and a.index(nom) + 1 < len(a) else defaut
    profils = ["home", "enfants"] if opt("--profil", "tous") == "tous" else [opt("--profil", "tous")]
    if any(p not in ("home", "enfants") for p in profils):
        print("profil inconnu", file=sys.stderr); return 2
    forcer = "--forcer" in a
    if mode == "--appliquer" and not forcer:
        profils = [p for p in profils if not deja_fait(p)]
        if not profils:
            log("déjà renouvelé aujourd'hui pour tous les profils : rien à faire"); return 0
    if mode != "--simuler" and os.path.exists(VERROU):
        log("KODI-VERROU présent : reporté au prochain passage"); return 0
    try:
        rpc("JSONRPC.Ping", delai=8)
        actif = profil_actif()
    except Exception as e:
        log(f"Kodi injoignable ({type(e).__name__}) : reporté"); return 0
    if mode != "--simuler" and rpc("Player.GetActivePlayers"):
        log("lecture en cours : rien n'est envoyé à la box, reporté au prochain passage"); return 0
    if mode == "--retour":
        ok = regler(actif, "")
        log(f"profil actif « {actif} » : scène d'origine du skin {'remise' if ok else 'NON remise (kodi-send en échec)'} ; images laissées dans {RACINE_BOX}")
        return 0 if ok else 1
    graine = time.strftime("%Y-%j")          # tirage stable dans la journée, différent chaque jour
    code = 0
    for p in profils:
        nombre = int(opt("--nombre", "28" if p == "home" else "16"))
        choix, total = choisir(p, nombre, graine + p)
        log(f"[{p}] {total} titres candidats, {len(choix)} retenus")
        for x in choix:
            log(f"   {x['_panier']:22} {x['_type']:5} {x['title']} ({x.get('year') or '?'})")
        if mode == "--simuler":
            continue
        if len(choix) < MINIMUM:
            log(f"[{p}] moins de {MINIMUM} titres : rien n'est changé"); continue
        with tempfile.TemporaryDirectory(prefix="fonds.", dir="/dev/shm") as d:
            n = preparer(choix, d)
            if n < MINIMUM:
                log(f"[{p}] seulement {n} images valides : rien n'est changé"); code = 1; continue
            open(VERROU, "w").write("kodi-fonds-demarrage %s\n" % time.strftime("%F %T"))
            try:
                nb, mo = deposer(p, d, choix)
            finally:
                try:
                    os.unlink(VERROU)
                except OSError:
                    pass
        log(f"[{p}] {nb} images déposées dans {RACINE_BOX}/{p} ({mo} Mo)")
        os.makedirs(ETAT, exist_ok=True)
        json.dump({"maj": int(time.time()), "titres": [{"titre": x["title"], "panier": x["_panier"], "fichier": x.get("_fichier")} for x in choix]},
                  open(f"{ETAT}/{p}.json", "w"), ensure_ascii=False, indent=1)
        # réglage du skin : seulement pour le profil actif, et seulement s'il est vide ou déjà le nôtre (un choix manuel de jmorin est respecté)
        if actif.lower() == p or (p == "home" and actif.lower() not in ("enfants",)):
            courant = (rpc("XBMC.GetInfoLabels", {"labels": [f"Skin.String({REGLAGE})"]}) or {}).get(f"Skin.String({REGLAGE})", "")
            voulu = f"{RACINE_BOX}/{p}/"
            if courant == voulu:
                log(f"[{p}] réglage du skin déjà en place")
            elif courant:
                log(f"[{p}] réglage du skin laissé tel quel (déjà personnalisé : {courant})")
            else:
                log(f"[{p}] réglage du skin : {'fait' if regler(actif, voulu) else 'ÉCHEC (kodi-send)'}")
        else:
            res = regler_fichier(p, f"{RACINE_BOX}/{p}/")
            log(f"[{p}] profil non ouvert, réglage écrit dans son fichier de skin : " + {
                "fait": "fait (pris en compte à l'ouverture du profil)", "deja": "déjà en place",
                "personnalise": "laissé tel quel (déjà personnalisé)", "absent": "réglage introuvable, rien n'est écrit",
                "echec": "ÉCHEC (fichier laissé intact)"}[res])
            if res == "echec":
                code = 1
    return code


if __name__ == "__main__":
    sys.exit(main())
