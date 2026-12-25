#!/usr/bin/env python3
"""doublons-liens-test.py (liens-tailscale-20261225) : doublons-liste.py ne compte jamais un lien symbolique comme un fichier du Trident.
Dossier fictif temporaire ; seules les fonctions scan(), partiel(), sha_complet() et groupes_exacts() du vrai script sont chargées
(jamais main() : ni Radarr, ni Sonarr, ni le vrai disque)."""
import ast, collections, hashlib, json, os, sys, tempfile, time

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "trident", "doublons-liste.py")
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = OK + bool(cond), KO + (not cond)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond else " : %s" % (detail,)))


with tempfile.TemporaryDirectory(prefix="doublons-liens-") as t:
    tri, pool = t + "/trident", t + "/pool"
    for d in (tri + "/Films/A", tri + "/Films/B", tri + "/Séries/C", pool):
        os.makedirs(d)

    def ecrire(p, octet):
        with open(p, "wb") as f:
            f.write(octet * 4096)

    ecrire(tri + "/Films/A/vrai.mkv", b"a")
    ecrire(tri + "/Films/B/copie.mkv", b"a")                                     # vraie copie : doublon
    os.symlink(tri + "/Films/A/vrai.mkv", tri + "/Films/B/lien-interne.mkv")     # lien vers un fichier du disque
    ecrire(tri + "/Films/A/unique.mkv", b"b")
    ecrire(pool + "/unique.mkv", b"b")
    os.symlink(pool + "/unique.mkv", tri + "/Films/B/lien-pool.mkv")             # lien vers un autre disque : même contenu qu'« unique »
    os.symlink(pool + "/absent.mkv", tri + "/Séries/C/lien-casse.mkv")
    os.symlink(pool, tri + "/Séries/dossier-lie")
    voulues = {"scan", "partiel", "sha_complet", "groupes_exacts"}
    arbre = ast.parse(open(SCRIPT, encoding="utf-8").read())
    arbre.body = [n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name in voulues]
    g = {"os": os, "R": tri, "CACHE": t + "/cache.jsonl", "collections": collections, "hashlib": hashlib, "json": json, "time": time}
    exec(compile(arbre, SCRIPT, "exec"), g)
    avant = sorted(os.path.join(r, x) for r, d, f in os.walk(t) for x in d + f)
    fich = g["scan"](["Films", "Séries"], mini=1)
    noms = sorted(os.path.basename(x[0]) for x in fich)
    verifier("seuls les vrais fichiers sont relevés (liens interne, vers le pool, cassé et dossier lié ignorés)", noms == ["copie.mkv", "unique.mkv", "vrai.mkv"], noms)
    conf, _, _, nonconf = g["groupes_exacts"](fich, {}, True)
    groupes = [sorted(os.path.basename(x[0]) for x in m) for _, m in conf]
    verifier("la vraie copie reste un doublon", groupes == [["copie.mkv", "vrai.mkv"]] and not nonconf, groupes)
    apres = sorted(os.path.join(r, x) for r, d, f in os.walk(t) for x in d + f)
    verifier("rien supprimé ni déplacé (seul le cache d'empreintes est écrit)", set(apres) - set(avant) <= {t + "/cache.jsonl"} and set(avant) <= set(apres))
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
