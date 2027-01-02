#!/usr/bin/env python3
"""Pose de l'écran « Sagas » de « Mes demandes » 1.7.5 sur la box AM6B+ (28/12/2026), sur le modèle de seance-fin-box.py et bilan-box.py.
  --simuler      LECTURE SEULE : état de la box, fichiers qui changeraient, et la station répond-elle à /api/sagas-box ?
  --appliquer    copie datée (box et station), dépôt fichier par fichier, relecture par somme, rechargement de l'add-on
  --retour TS    remet les fichiers de la copie TS, retire ceux qui étaient nouveaux et les réponses gardées par l'écran
  --verifier     code 0 si la box a exactement les fichiers du kit
De plugin.video.mes.demandes, seulement les cinq fichiers de FICHIERS. Aucun fichier du skin, aucun autre add-on, aucun ReloadSkin, aucun redémarrage
de Kodi. Un fichier de la box qui n'est ni l'ancien connu ni le nouveau = modifié ailleurs : arrêt sans rien écrire.
Gardes : route de la station en service, CoreELEC, aucune lecture, personne à la télécommande depuis 2 min, KODI-VERROU (prise atomique)."""
import hashlib, json, os, subprocess, sys, tarfile, time, urllib.error, urllib.request
ICI = os.path.dirname(os.path.abspath(__file__)); KIT = os.path.join(os.path.dirname(ICI), "plan", "am6b", "kit")
PILE = "/srv/media-stack"; VERROU = PILE + "/KODI-VERROU"; RSSH = PILE + "/outils/box/kodi-rssh.sh"
AD = "/storage/.kodi/addons"; UD = "/storage/.kodi/userdata"; BOX = "/storage/backup-claude-%s-sagas"; ST = PILE + "/sauvegardes/sagas-box/%s"
DE = "plugin.video.mes.demandes"; ROUTE = "http://127.0.0.1:8480/api/sagas-box"
FICHIERS = ("mes_sagas.py", "mes_collections.py", "vitrine.py", "main.py", "addon.xml")
ANCIENS = {          # sommes de la 1.7.4 (kit de main cdf00c5, posée sur la box le 27/12)
    DE + "/addon.xml": ("8d2f12a7e62c20b2bb8ad8974234301f81abb32593e8b9b813607817e5bceb1c",),
    DE + "/main.py": ("59297636150f8f4d743fc3d68583d6311639ebdf74c661068e94ede8a805c157",),
    DE + "/mes_collections.py": ("0b854ab524221126f7108675bf3f9d4fe45aaba8743e322eb98b15c29f74dd10",),
    DE + "/vitrine.py": ("9c6c6554e09aa8ca7291ec55d3c35f523ad3850d25e0199ab3afade6ee606dd8",),
}


def rssh(cmd, entree=None):
    r = subprocess.run([RSSH, cmd], input=entree if entree is not None else b"", capture_output=True, timeout=120)
    if r.returncode:
        raise SystemExit("box : échec (%d) %s" % (r.returncode, r.stderr.decode("utf-8", "replace").strip()[-200:]))
    return r.stdout


def rpc(m, p=None):
    sys.path.insert(0, PILE + "/scripts")
    import lib_commun as lc
    return lc.kodi_rpc(m, p, timeout=15)


def somme(b):
    return hashlib.sha256(b).hexdigest()


def kit():
    """-> {chemin relatif à addons/: contenu}"""
    k = {"%s/%s" % (DE, f): open(os.path.join(KIT, DE, f), "rb").read() for f in FICHIERS}
    if b'version="1.7.5"' not in k[DE + "/addon.xml"]:      # le kit du dépôt a avancé (1.7.6 : main.py demande un demandes_api.py que cet outil ne pose pas)
        with tarfile.open(os.path.join(ICI, "tests", "donnees", "mes-demandes-175", "kit-175.tar.gz"), "r:gz") as t:
            k = {f: t.extractfile(f).read() for f in k}
    return k


def route_prete():
    """-> "" si la station sert les sagas, sinon la raison."""
    try:
        with urllib.request.urlopen(ROUTE, timeout=10) as r:
            d = json.load(r)
        return "" if isinstance(d, dict) and d.get("ok") is True and isinstance(d.get("sagas"), list) else "réponse inattendue"
    except urllib.error.HTTPError as e:
        return "route absente" if e.code == 404 else "erreur HTTP %d" % e.code
    except (OSError, ValueError) as e:
        return "page injoignable (%s)" % type(e).__name__


def comparer(K):
    """-> (à écrire, dont nouveaux, modifiés ailleurs)"""
    if b'\nID="coreelec"' not in rssh("cat /etc/os-release"):
        raise SystemExit("la cible n'est pas la box CoreELEC : arrêt")
    r = rssh("cd %s && for f in %s; do if [ -f $f ]; then sha256sum $f; else echo absent $f; fi; done" % (AD, " ".join(sorted(K)))).decode()
    box = {l.split()[1]: l.split()[0] for l in r.splitlines() if l.strip()}
    if set(box) != set(K):
        raise SystemExit("relevé incomplet de la box : arrêt")
    a = [f for f in sorted(K) if box[f] != somme(K[f])]
    return a, [f for f in a if box[f] == "absent"], [f for f in a if box[f] != "absent" and box[f] not in ANCIENS.get(f, ())]


def libre():
    if rpc("Player.GetActivePlayers") != []:
        raise SystemExit("lecture en cours (ou lecteur illisible) : rien fait")
    if not rpc("XBMC.GetInfoBooleans", {"booleans": ["System.IdleTime(120)"]})["System.IdleTime(120)"]:
        raise SystemExit("quelqu'un utilise la télécommande : rien fait, réessayer dans 2 minutes")


def recharger():
    rssh('kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1; sleep 5')
    for a in (DE,):
        rpc("Addons.SetAddonEnabled", {"addonid": a, "enabled": False}); time.sleep(1)
        rpc("Addons.SetAddonEnabled", {"addonid": a, "enabled": True}); time.sleep(1)
        d = rpc("Addons.GetAddonDetails", {"addonid": a, "properties": ["version", "enabled"]})["addon"]
        print("%s %s %s" % (a, d["version"], "activé" if d["enabled"] else "DÉSACTIVÉ : à réactiver"))
        if not d["enabled"]:
            raise SystemExit("add-on resté désactivé : %s" % a)


class Verrou:
    def __enter__(self):
        try:
            fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise SystemExit("KODI-VERROU tenu par une autre tâche : rien fait")
        os.write(fd, ("sagas-box %d %s\n" % (os.getpid(), time.strftime("%F %T"))).encode()); os.close(fd)

    def __exit__(self, *a):
        os.remove(VERROU)


def poser(f, data):
    c = "%s/%s" % (AD, f)
    rssh("mkdir -p %s && cat > %s.claude-new && chmod 644 %s.claude-new && mv -f %s.claude-new %s" % (os.path.dirname(c), c, c, c, c), data)
    if rssh("sha256sum " + c).split()[0].decode() != somme(data):
        raise RuntimeError("relecture différente : " + f)


def restaurer(ts):
    b, s = BOX % ts, ST % ts
    j = json.load(open(s + "/journal.json", encoding="utf-8"))
    t = open(s + "/avant.tar", "rb").read()
    rssh("tar -C %s -xf -" % AD, t)
    if j["nouveaux"]:
        rssh("cd %s && rm -f %s" % (AD, " ".join(j["nouveaux"])))
    rssh("rm -rf %s/%s/__pycache__; rm -f %s/addon_data/%s/collections/sagas-*.json %s/profiles/*/addon_data/%s/collections/sagas-*.json" % (AD, DE, UD, DE, UD, DE))
    r = dict(reversed(l.split()) for l in rssh("cd %s && sha256sum %s" % (AD, " ".join(sorted(j["avant"])))).decode().splitlines())
    if r != j["avant"]:
        raise SystemExit("retour incomplet : comparer avec %s et %s" % (s, b))


def main(a):
    mode = a[0] if a else ""
    if mode not in ("--simuler", "--appliquer", "--retour", "--verifier") or len(a) != (2 if mode == "--retour" else 1):
        print(__doc__); return 2
    if mode == "--retour":
        ts = a[1]
        if not (ts.replace("-", "").isdigit() and os.path.isfile(ST % ts + "/journal.json")):
            raise SystemExit("copie introuvable : " + ST % ts)
        libre()
        with Verrou():
            restaurer(ts); recharger()
        print("retour fait"); return 0
    K = kit(); ecrire, nouveaux, ailleurs = comparer(K)
    for f in ecrire:
        print("%-9s %s" % ("nouveau" if f in nouveaux else "AILLEURS" if f in ailleurs else "modifié", f))
    print("%d fichier(s) à écrire, %d déjà conforme(s)" % (len(ecrire), len(K) - len(ecrire)))
    if mode == "--verifier":
        return 1 if ecrire else 0
    if ailleurs:
        print("AILLEURS = la box a une version inconnue de ce script : à comparer avant toute pose"); return 1
    manque = route_prete()
    print("station : /api/sagas-box " + (manque or "répond"))
    if mode == "--simuler" or not ecrire:
        print("simulation : rien n'est écrit" if ecrire else "déjà posé"); return 0
    if manque:
        raise SystemExit("sans cette route l'écran resterait l'ancienne liste : mettre d'abord la page « Mes demandes » à jour. Rien fait")
    libre()
    with Verrou():
        ts = time.strftime("%Y%m%d-%H%M%S"); s = ST % ts; b = BOX % ts
        os.makedirs(s, mode=0o700)
        anciens = [f for f in ecrire if f not in nouveaux]
        t = rssh("mkdir -p %s && cd %s && tar cf %s/avant.tar %s && cat %s/avant.tar" % (b, AD, b, " ".join(anciens), b))
        avant = dict(reversed(l.split()) for l in rssh("cd %s && sha256sum %s" % (AD, " ".join(anciens))).decode().splitlines())
        open(s + "/avant.tar", "wb").write(t)
        json.dump({"ts": ts, "nouveaux": nouveaux, "avant": avant}, open(s + "/journal.json", "w"), indent=1)
        print("copie : %s (box), %s (station)" % (b, s))
        try:
            for f in sorted(ecrire, key=lambda f: f.endswith("addon.xml")):      # addon.xml en dernier
                poser(f, K[f])
            rssh("rm -rf %s/%s/__pycache__" % (AD, DE))
            recharger()
        except BaseException as e:
            print("ÉCHEC (%s) : remise en place" % e); restaurer(ts); recharger(); return 1
    print("posé. Retour : %s --retour %s" % (os.path.abspath(__file__), ts)); return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
