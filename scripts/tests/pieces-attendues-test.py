#!/usr/bin/env python3
"""Liste des « pièces attendues » de la sauvegarde rendue paramétrable (kit-publication-20261223) : essais HORS LIGNE.

Couvre scripts/sauvegarder-configs.sh --verifier ARCHIVE et scripts/config-restauration-test.py (liste PIECES) :
  1. sans fichier de liste (cas de la station d'origine) : la liste écrite dans les scripts s'applique, à l'identique ;
  2. avec MEDIA_PIECES_ATTENDUES (liste d'une autre maison) : seule cette liste est contrôlée, pièce manquante signalée.
Rien n'est lu ni écrit dans la vraie pile : archive factice en clair (.tar.zst) dans un dossier temporaire ; aucune clé, aucun secret.
usage : python3 -I scripts/tests/pieces-attendues-test.py
"""
import importlib.util, os, shutil, sqlite3, subprocess, sys, tempfile

PILE = "/srv/media-stack"
SCRIPT = os.path.join(PILE, "scripts/sauvegarder-configs.sh")
RESTAU = os.path.join(PILE, "scripts/config-restauration-test.py")
DEFAUT = os.path.join(PILE, "plan/pieces-attendues.txt")
NOK = 0


def ok(cond, msg):
    global NOK
    print(("  [OK] " if cond else "  [KO] ") + msg)
    NOK += 0 if cond else 1


def archive(w, fichiers):
    """Archive factice media-config-*.tar.zst (en clair) : compose.yaml, radarr.db (SQLite valide) et les fichiers demandés."""
    r = os.path.join(w, "racine")
    shutil.rmtree(r, ignore_errors=True)
    for rel in ["srv/media-stack/compose.yaml"] + fichiers:
        os.makedirs(os.path.dirname(os.path.join(r, rel)), exist_ok=True)
        open(os.path.join(r, rel), "w").write("x" * 64 + "\n")
    db = os.path.join(r, "srv/media-stack/config/radarr/radarr.db")
    os.makedirs(os.path.dirname(db), exist_ok=True)
    c = sqlite3.connect(db); c.execute("create table t (a)"); c.execute("insert into t values (1)"); c.commit(); c.close()
    a = os.path.join(w, "media-config-20261223-120000.tar.zst")
    subprocess.run("tar -C %s -cf - srv | zstd -q -o %s -f" % (r, a), shell=True, check=True)
    return a


def verifier(a, env_liste=None):
    env = {k: v for k, v in os.environ.items() if k != "MEDIA_PIECES_ATTENDUES"}
    if env_liste:
        env["MEDIA_PIECES_ATTENDUES"] = env_liste
    return subprocess.run(["bash", SCRIPT, "--verifier", a], env=env, capture_output=True, text=True)


def pieces_restauration(env_liste=None):
    if env_liste:
        os.environ["MEDIA_PIECES_ATTENDUES"] = env_liste
    else:
        os.environ.pop("MEDIA_PIECES_ATTENDUES", None)
    spec = importlib.util.spec_from_file_location("cfg_restau", RESTAU)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)   # main() n'est lancé que sous __main__
    return m


def main():
    if os.path.exists(DEFAUT):
        print("ce test suppose l'absence de %s (cas de la station d'origine) : rien n'est lancé" % DEFAUT); return 2
    w = tempfile.mkdtemp(prefix="pieces-attendues-")
    try:
        print("### 1. station d'origine : aucune liste fournie, la liste écrite dans les scripts s'applique")
        a = archive(w, ["srv/media-stack/config/reperes/reperes.db"])
        r = verifier(a)
        ok(r.returncode != 0, "verifier : archive factice refusée (pièces de la station absentes), code %d" % r.returncode)
        for p in ("srv/media-stack/config/demandes/data/gouts.db", "usr/local/lib/media-assistant/media-assistant-relais.py",
                  "etc/systemd/journald.conf.d/91-ssd-ram.conf", "srv/media-stack/scripts/garde-devnull.sh"):
            ok("pièce attendue absente : %s" % p in r.stderr, "verifier : liste d'origine appliquée (%s)" % p)
        ok("pièce attendue absente : srv/media-stack/config/reperes/reperes.db" not in r.stderr, "verifier : pièce présente non signalée")
        ok(r.stderr.count("pièce attendue absente") == 18, "verifier : 18 pièces de la liste d'origine signalées sur 19 (%d)" % r.stderr.count("pièce attendue absente"))
        m = pieces_restauration(); P = m.PIECES
        ok((m.PLANCHER_ARCHIVE, m.BASES_MIN, len(m.BASES_NON_VIDES)) == (20 * 1024 * 1024, 20, 5),
           "config-restauration-test : seuils de la station inchangés (archive 20 Mio, 20 bases, 5 bases non vides)")
        ok(len(P) == 51 and P[0] == ("srv/media-stack/config/reperes/reperes.db", 1_000_000) and ("etc/logrotate.d/media-pile", 50) in P,
           "config-restauration-test : liste d'origine (%d pièces, tailles mini)" % len(P))

        print("### 2. autre maison : liste lue dans MEDIA_PIECES_ATTENDUES")
        liste = os.path.join(w, "pieces.txt")
        open(liste, "w").write("# liste d'une maison installée par le kit\nsrv/media-stack/compose.yaml 10\n\nsrv/media-stack/config/demandes/data/etat.db 4096\n")
        r = verifier(a, liste)
        ok(r.returncode != 0 and r.stderr.count("pièce attendue absente") == 1
           and "pièce attendue absente : srv/media-stack/config/demandes/data/etat.db" in r.stderr, "verifier : seule la pièce manquante de la liste est signalée")
        a2 = archive(w, ["srv/media-stack/config/demandes/data/etat.db"])
        r = verifier(a2, liste)
        ok(r.returncode == 0 and "pièce attendue absente" not in r.stderr, "verifier : archive conforme à la liste de la maison acceptée (code %d)" % r.returncode)
        m = pieces_restauration(liste); P = m.PIECES
        ok((m.PLANCHER_ARCHIVE, m.BASES_MIN, sorted(m.BASES_NON_VIDES)) == (512 * 1024, 5, ["radarr/radarr.db", "sonarr/sonarr.db"]),
           "config-restauration-test : seuils d'une maison neuve (archive 512 Kio, 5 bases, Radarr et Sonarr non vides)")
        ok(P == [("srv/media-stack/compose.yaml", 10), ("srv/media-stack/config/demandes/data/etat.db", 4096)], "config-restauration-test : liste de la maison (%s)" % P)
    finally:
        shutil.rmtree(w, ignore_errors=True)
        os.environ.pop("MEDIA_PIECES_ATTENDUES", None)
    print("RÉSULTAT : %s" % ("tout est vert" if not NOK else "%d échec(s)" % NOK))
    return 1 if NOK else 0


if __name__ == "__main__":
    sys.exit(main())
