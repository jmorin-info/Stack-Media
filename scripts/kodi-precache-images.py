#!/usr/bin/env python3
"""Pré-cache des images Kodi (affiche, fanart, clearlogo, paysage) des films et séries de l'AM6B+.

Principe : pour chaque illustration de la bibliothèque absente de Textures13.db, on demande à Kodi
sa route web /image/<image://...> : Kodi télécharge, redimensionne et met en cache l'image (le même
travail que lorsqu'on fait défiler une rangée). Aucun fichier de la box n'est écrit par ce script.

Garde-fous : 1 requête à la fois, pause entre deux requêtes, arrêt/pause si
  - KODI-VERROU : le script le prend par lots de 20 images (création exclusive) et le relâche entre deux lots,
    pour laisser passer les autres agents ; s'il est tenu, attente ;
  - une lecture est en cours (Player.GetActivePlayers) -> attente ;
  - Kodi injoignable (box en veille, redémarrage) -> attente ;
  - octets cumulés ajoutés au cache > --max-go (défaut 3 Go) -> arrêt (Kodi ne donne pas l'espace libre de /storage :
    le contrôle de l'espace libre, > 5 Go exigés, se fait à part, par SSH).
Idempotent : relancer ne refait que ce qui manque. Identifiants : lus dans secrets/apps.env (jamais affichés).

  kodi-precache-images.py --simuler            compte ce qui manque
  kodi-precache-images.py --appliquer [--pause 0.4] [--max N]
Lancer à basse priorité :  nice -n 19 ionice -c3 kodi-precache-images.py --appliquer
"""
import argparse, base64, json, os, sys, time, urllib.parse as up, urllib.request, urllib.error, re

PILE = "/srv/media-stack"
VERROU = PILE + "/KODI-VERROU"
ORDRE = [("tvshow", "poster"), ("tvshow", "fanart"), ("tvshow", "clearlogo"), ("movie", "poster"),
         ("movie", "clearlogo"), ("movie", "fanart"), ("tvshow", "landscape"), ("movie", "landscape")]


def secret(cle):
    for l in open(PILE + "/secrets/apps.env"):
        if l.startswith(cle + "="):
            return l.split("=", 1)[1].strip()
    sys.exit("secret manquant : " + cle)


def hote():
    for l in open(PILE + "/secrets/media.env"):
        if l.startswith("COREELEC_HOST="):
            return l.split("=", 1)[1].strip()
    sys.exit("COREELEC_HOST manquant")


def secours():
    """COREELEC_HOST_SECOURS (media.env), facultatif et vide par défaut : aucun identifiant n'est envoyé à une adresse non configurée."""
    try:
        for l in open(PILE + "/secrets/media.env"):
            if l.startswith("COREELEC_HOST_SECOURS="):
                return l.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


HOTES = list(dict.fromkeys(h for h in (os.environ.get("KODI_HOTE"), hote(), secours()) if h))   # adresse de la box (COREELEC_HOST), puis secours si configuré
HOST = HOTES[0]
AUTH = "Basic " + base64.b64encode((secret("KODI_WEB_USER") + ":" + secret("KODI_WEB_PASSWORD")).encode()).decode()


import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); import lib_commun as lc
def rpc(m, p=None, t=120):
    return lc.kodi_rpc(m, p, timeout=t, hote=HOST, brut=True)      # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire, erreurs claires


def joignable():
    """Ping JSON-RPC ; bascule sur l'adresse de secours (COREELEC_HOST_SECOURS) si elle est configurée."""
    global HOST
    for h in [HOST] + [x for x in HOTES if x != HOST]:
        HOST = h
        try:
            rpc("JSONRPC.Ping", t=6)
            return True
        except Exception:
            continue
    HOST = HOTES[0]
    return False


MARQUE = "agent precache-images"
LOT = 20            # images par lot : le verrou est pris puis relâché à chaque lot


def conditions_ok():
    """Kodi joignable et aucune lecture en cours."""
    if not joignable():
        return "Kodi injoignable"
    try:
        if rpc("Player.GetActivePlayers", t=10).get("result"):
            return "lecture en cours"
    except Exception:
        return "Kodi injoignable"
    return None


IGNORER_VERROU = False


def prendre_verrou():
    """Prend KODI-VERROU (création exclusive) puis vérifie les conditions ; attend sinon."""
    annonce = False
    while True:
        raison = conditions_ok()
        if raison is None:
            if IGNORER_VERROU:
                return
            try:
                fd = os.open(VERROU, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                os.write(fd, f"{MARQUE} {time.strftime('%Y-%m-%dT%H:%M:%S')} (pré-cache des images, lot de {LOT})\n".encode()); os.close(fd)
                return
            except FileExistsError:
                raison = "verrou Kodi tenu par un autre agent"
        if not annonce:
            print(time.strftime("%H:%M:%S"), "attente :", raison, flush=True); annonce = True
        time.sleep(0.5 if raison.startswith("verrou") else 20)


def lacher_verrou():
    try:
        if open(VERROU).read().startswith(MARQUE):
            os.remove(VERROU)
    except FileNotFoundError:
        pass


def a_faire():
    tex = rpc("Textures.GetTextures", {"properties": ["url"]}, t=300)["result"].get("textures", [])
    have = {up.unquote(t["url"][len("image://"):].rstrip("/")) if t["url"].startswith("image://") else t["url"] for t in tex}
    out = []
    for typ, cle, props in (("tvshow", "tvshows", "VideoLibrary.GetTVShows"), ("movie", "movies", "VideoLibrary.GetMovies")):
        L = rpc(props, {"properties": ["art"]}, t=300)["result"].get(cle, [])
        for x in L:
            for k, a in x.get("art", {}).items():
                if (typ, k) not in ORDRE or not a.startswith("image://"):
                    continue
                if up.unquote(a[len("image://"):].rstrip("/")) not in have:
                    out.append((ORDRE.index((typ, k)), typ, k, a, x["label"]))
    out.sort(key=lambda e: e[0])
    return out


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--simuler", action="store_true"); g.add_argument("--appliquer", action="store_true")
    ap.add_argument("--pause", type=float, default=0.4)
    ap.add_argument("--max", type=int, default=0)
    ap.add_argument("--ignorer-verrou", action="store_true", help="ne pas prendre KODI-VERROU (autorisé par jmorin : le pré-cache n'écrit aucun fichier de Kodi ; il attend toujours la fin des lectures)")
    ap.add_argument("--max-go", type=float, default=3)
    a = ap.parse_args()
    global IGNORER_VERROU
    IGNORER_VERROU = a.ignorer_verrou
    if not joignable():
        sys.exit("Kodi injoignable sur " + HOST)
    todo = a_faire()
    par = {}
    for _, t, k, _, _ in todo:
        par[(t, k)] = par.get((t, k), 0) + 1
    print("à mettre en cache :", len(todo), {f"{t}/{k}": n for (t, k), n in par.items()})
    if a.simuler:
        return
    if a.max:
        todo = todo[:a.max]
    ok = err = 0; t0 = time.time(); octets = 0
    import atexit; atexit.register(lacher_verrou)
    for i, (_, typ, k, art, label) in enumerate(todo, 1):
        if (i - 1) % LOT == 0:
            lacher_verrou(); time.sleep(2); prendre_verrou()
        if octets > a.max_go * 1024 ** 3:
            print("ARRÊT : plafond de", a.max_go, "Go lus atteint", flush=True); break
        url = f"http://{HOST}:8080/image/" + up.quote(art, safe="")
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": AUTH}), timeout=150)
            octets += len(r.read()); ok += 1
        except urllib.error.HTTPError as e:
            err += 1; print(f"  HTTP {e.code} {typ}/{k} {label}", flush=True)
        except Exception as e:
            err += 1; print(f"  échec {typ}/{k} {label} : {type(e).__name__}", flush=True)
        if i % 25 == 0:
            print(f"{time.strftime('%H:%M:%S')} {i}/{len(todo)} ok={ok} err={err} {octets // 1048576} Mo lus, {int(time.time() - t0)} s", flush=True)
        time.sleep(a.pause)
    lacher_verrou()
    print(f"terminé : ok={ok} err={err} en {int(time.time() - t0)} s ; relancer --simuler pour le reste", flush=True)


if __name__ == "__main__":
    main()
