#!/usr/bin/env python3
"""bazarr-synchro.py : active la synchronisation automatique des sous-titres de Bazarr (collections-20261219, demande de jmorin :
« regarde ce que Bazarr sait déjà faire en synchronisation automatique et active/paramètre-le plutôt que de réinventer »).

Ce que fait Bazarr (réglages « Subtitles > Automatic subtitles synchronization ») : après chaque téléchargement d'un sous-titre dont le
score est SOUS le seuil (séries 90, films 80), il le recale sur l'audio du film (ffsubsync, recherche « golden section »), décalage
maximal 60 s ; on l'autorise aussi à corriger la cadence (25 / 23,976 i/s), cause classique des sous-titres qui dérivent.
Coût : ffsubsync lit la piste audio du fichier (pour un lien AllDebrid, c'est un flux réseau) ; seuls les sous-titres peu sûrs (score
sous le seuil) sont recalés, donc rarement. Les sous-titres déjà présents ne sont pas touchés : le contrôle d'intégrité de nuit signale
ceux qui semblent décalés, la synchro se lance alors à la main dans Bazarr (bouton « Synchroniser » du sous-titre).

usage : python3 -I bazarr-synchro.py --simuler | --appliquer | --retour
  --appliquer : copie datée de config.yaml (600) + valeurs d'avant (sans secret) dans sauvegardes/collections-20261219/, puis
                POST /api/system/settings (formulaire « settings-subsync-* », comme l'interface), puis relecture de contrôle.
  --retour    : remet les valeurs d'avant (dernier fichier bazarr-subsync-avant-*.json)."""
import glob, json, os, shutil, sys, time, urllib.parse, urllib.request

PILE = "/srv/media-stack"
SAUV = PILE + "/sauvegardes/collections-20261219"
URL = "http://127.0.0.1:6767/api/system/settings"
CIBLE = {"use_subsync": True, "use_subsync_threshold": True, "subsync_threshold": 90, "use_subsync_movie_threshold": True,
         "subsync_movie_threshold": 80, "max_offset_seconds": 60, "gss": True, "no_fix_framerate": False}


def cle_api():
    for l in open(PILE + "/secrets/apps.env", encoding="utf-8"):
        if l.startswith("BAZARR_API_KEY="):
            return l.split("=", 1)[1].strip().strip('"')
    raise SystemExit("clé Bazarr absente de secrets/apps.env")


def lire():
    req = urllib.request.Request(URL, headers={"X-API-KEY": cle_api()})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get("subsync") or {}


def ecrire(valeurs):
    corps = urllib.parse.urlencode({"settings-subsync-%s" % k: ("true" if v is True else "false" if v is False else str(v)) for k, v in valeurs.items()}).encode()
    req = urllib.request.Request(URL, corps, {"X-API-KEY": cle_api(), "Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status


def ecarts(actuel, cible):
    return {k: (actuel.get(k), v) for k, v in cible.items() if actuel.get(k) != v}


def main(a):
    if "--simuler" in a:
        e = ecarts(lire(), CIBLE)
        print("à changer :" if e else "déjà conforme", json.dumps({k: {"avant": x, "apres": y} for k, (x, y) in e.items()}, ensure_ascii=False))
        return 0
    if "--appliquer" in a:
        actuel = lire()
        e = ecarts(actuel, CIBLE)
        if not e:
            print("déjà conforme : rien à faire")
            return 0
        os.makedirs(SAUV, exist_ok=True)
        ts = time.strftime("%Y%m%d-%H%M%S")
        dest = "%s/bazarr-config.yaml.avant-%s" % (SAUV, ts)
        shutil.copy2(PILE + "/config/bazarr/config/config.yaml", dest)
        os.chmod(dest, 0o600)
        with open("%s/bazarr-subsync-avant-%s.json" % (SAUV, ts), "w", encoding="utf-8") as f:
            json.dump({k: actuel.get(k) for k in CIBLE}, f, ensure_ascii=False, indent=1)
        print("POST réglages :", ecrire(CIBLE))
        reste = ecarts(lire(), CIBLE)
        print("contrôle :", "OK, synchronisation automatique active" if not reste else "ÉCART %r" % reste)
        print("retour : python3 -I %s --retour" % os.path.abspath(__file__))
        return 0 if not reste else 1
    if "--retour" in a:
        f = sorted(glob.glob(SAUV + "/bazarr-subsync-avant-*.json"))
        if not f:
            print("aucune sauvegarde d'avant")
            return 1
        avant = json.load(open(f[-1], encoding="utf-8"))
        print("POST réglages d'avant (%s) :" % os.path.basename(f[-1]), ecrire({k: v for k, v in avant.items() if v is not None}))
        print("contrôle :", "OK" if not ecarts(lire(), {k: v for k, v in avant.items() if v is not None}) else "ÉCART")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
