#!/usr/bin/env python3
"""pistes-langue-20261226 : essais hors ligne de scripts/pistes-langue-corriger.py dans un dossier temporaire.
Vidéo de 3 s fabriquée par ffmpeg (conteneur media-dovi:1, sans réseau), puis mkvmerge : deux pistes de sous-titres « und » (« French » et
« English »). Couvre : simulation sans écriture, application (seule la langue de la piste visée change, journal complet), idempotence, retour,
refus (lien symbolique, lien dur, non-mkv, uid inconnu, codec ou nom inattendu, langue de départ différente, fichier ouvert par un processus).
Les gardes externes (Kodi, disques-veille) sont neutralisées par PISTES_LANGUE_ESSAI=1. Usage : python3 -I pistes-langue-corriger-test.py"""
import json, os, shutil, subprocess, sys, tempfile, time

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pistes-langue-corriger.py")
T = tempfile.mkdtemp(prefix="pistes-langue-essai-")
os.chmod(T, 0o755)
J = T + "/journal"
ok = ko = 0


def v(nom, c, info=""):
    global ok, ko
    if c:
        ok += 1
    else:
        ko += 1
        print("ÉCHEC", nom, info)


def lancer(mode, cibles):
    open(T + "/cibles.json", "w").write(json.dumps(cibles))
    env = dict(os.environ, PISTES_LANGUE_DIR=J, PISTES_LANGUE_ESSAI="1")
    r = subprocess.run([sys.executable, SCRIPT, mode, "--cibles", T + "/cibles.json"], capture_output=True, text=True, env=env, timeout=300)
    return r.returncode, r.stdout + r.stderr


def sonde(p):
    return json.loads(subprocess.run(["mkvmerge", "-J", p], capture_output=True, text=True).stdout)


def piste(p, nom):
    for t in sonde(p)["tracks"]:
        if t["properties"].get("track_name") == nom:
            return t
    raise KeyError(nom)


def journal():
    if not os.path.exists(J + "/journal.jsonl"):
        return []
    return [json.loads(l) for l in open(J + "/journal.jsonl")]


def fabriquer():
    m = T + "/modele"
    os.makedirs(m)
    os.chmod(m, 0o777)
    open(m + "/fr.srt", "w").write("1\n00:00:00,500 --> 00:00:02,000\nBonjour, je suis là.\n")
    open(m + "/en.srt", "w").write("1\n00:00:00,500 --> 00:00:02,000\nHello, I am here.\n")
    subprocess.run(["docker", "run", "--rm", "--network", "none", "-v", m + ":/m", "--entrypoint", "ffmpeg", "media-dovi:1", "-v", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc2=s=320x240:r=24:d=3", "-f", "lavfi", "-i", "anoisesrc=d=3:a=0.1",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "/m/av.mkv"], check=True, timeout=180)
    subprocess.run(["mkvmerge", "-q", "-o", m + "/essai.mkv", m + "/av.mkv",
                    "--language", "0:und", "--track-name", "0:French", m + "/fr.srt",
                    "--language", "0:und", "--track-name", "0:English", m + "/en.srt"], check=True)
    return m + "/essai.mkv"


def copie(modele, nom):
    p = T + "/" + nom
    shutil.copyfile(modele, p)
    return p


def cible(p, uid, codec="SubRip/SRT", nom="French", titre="essai"):
    return {"titre": titre, "fichier": p, "uid": uid, "codec": codec, "nom": nom}


def essais():
    modele = fabriquer()
    uid_fr = piste(modele, "French")["properties"]["uid"]
    uid_en = piste(modele, "English")["properties"]["uid"]
    src = open(SCRIPT).read()
    # le script n'écrit dans une vidéo que par « mkvpropedit … --edit track:<n> --set language=… »
    v("une seule commande d'écriture vidéo", src.count('"mkvpropedit"') == 1 and '"--set", "language=%s"' in src and "ffmpeg" not in src
      and "mkvmerge\", \"-o" not in src and "os.remove" not in src and "unlink" not in src and "rename" not in src)

    # 1. simulation : rien d'écrit
    a = copie(modele, "a.mkv")
    st = os.stat(a)
    c, out = lancer("--simuler", [cible(a, uid_fr)])
    v("simuler code 0", c == 0, out)
    v("simuler affiche la commande", "mkvpropedit" in out and "track:3" in out and "language=fre" in out, out)
    st2 = os.stat(a)
    v("simuler n'écrit pas la vidéo", (st.st_size, st.st_mtime_ns) == (st2.st_size, st2.st_mtime_ns))
    v("simuler n'écrit pas de journal", journal() == [])
    v("simuler : langue inchangée", piste(a, "French")["properties"]["language"] == "und")

    # 2. application
    avant = sonde(a)
    c, out = lancer("--appliquer", [cible(a, uid_fr)])
    v("appliquer code 0", c == 0, out)
    apres = sonde(a)
    fr, en = piste(a, "French")["properties"], piste(a, "English")["properties"]
    v("appliquer : français étiqueté fre", fr["language"] == "fre", fr)
    v("appliquer : autre piste intacte", en["language"] == "und" and en == next(t for t in avant["tracks"] if t["properties"].get("uid") == uid_en)["properties"])
    v("appliquer : conteneur intact", avant["container"] == apres["container"])
    v("appliquer : mêmes pistes", [(t["id"], t["codec"], t["properties"].get("uid")) for t in avant["tracks"]] ==
      [(t["id"], t["codec"], t["properties"].get("uid")) for t in apres["tracks"]])
    v("appliquer : taille quasi inchangée", abs(os.path.getsize(a) - st.st_size) <= 1024 * 1024)
    jr = journal()
    v("journal avant + après", [e["etape"] for e in jr] == ["avant", "apres"], jr)
    e = jr[-1] if jr else {}
    v("journal complet", all(k in e for k in ("fichier", "piste", "ancienne_langue", "nouvelle_langue", "taille_avant", "mtime_avant",
                                               "taille_apres", "mtime_apres")) and e.get("ok") is True and e.get("ancienne_langue") == "und"
      and e.get("nouvelle_langue") == "fre" and e.get("piste") == 3 and e.get("taille_avant") == st.st_size and e.get("mtime_avant") == st.st_mtime, e)
    v("journal : commande exacte", jr and jr[0].get("commande") == ["mkvpropedit", a, "--edit", "track:3", "--set", "language=fre"], jr[:1])

    # 3. idempotence : deuxième passage refusé, rien écrit
    st3 = os.stat(a)
    c, out = lancer("--appliquer", [cible(a, uid_fr)])
    v("deuxième passage refusé", c == 1 and "REFUSÉ" in out and "langue actuelle 'fre'" in out, out)
    v("deuxième passage : pas d'écriture", os.stat(a).st_mtime_ns == st3.st_mtime_ns and len(journal()) == 2)

    # 4. retour
    c, out = lancer("--retour", [cible(a, uid_fr)])
    v("retour code 0", c == 0, out)
    v("retour : und remis", piste(a, "French")["properties"]["language"] == "und")
    v("retour journalisé", [x["action"] for x in journal()][-2:] == ["retour", "retour"] and journal()[-1].get("ok") is True)
    c, out = lancer("--retour", [cible(a, uid_fr)])
    v("second retour : rien à remettre", c == 0 and "rien à remettre" in out, out)

    # 5. refus
    n0 = len(journal())
    b = copie(modele, "b.mkv")
    os.symlink(b, T + "/lien.mkv")
    c, out = lancer("--appliquer", [cible(T + "/lien.mkv", uid_fr)])
    v("lien symbolique refusé", c == 1 and "lien symbolique" in out, out)
    os.link(b, T + "/dur.mkv")
    c, out = lancer("--appliquer", [cible(b, uid_fr)])
    v("lien dur multiple refusé", c == 1 and "liens durs" in out, out)
    os.unlink(T + "/dur.mkv")
    shutil.copyfile(modele, T + "/x.mp4")
    c, out = lancer("--appliquer", [cible(T + "/x.mp4", uid_fr)])
    v("non-mkv refusé", c == 1 and "pas un .mkv" in out, out)
    c, out = lancer("--appliquer", [cible(b, 12345)])
    v("uid inconnu refusé", c == 1 and "introuvable" in out, out)
    c, out = lancer("--appliquer", [cible(b, uid_fr, codec="HDMV PGS")])
    v("codec inattendu refusé", c == 1 and "codec" in out, out)
    c, out = lancer("--appliquer", [cible(b, uid_fr, nom="English")])
    v("nom inattendu refusé", c == 1 and "nom" in out, out)
    c, out = lancer("--appliquer", [cible(T + "/absent.mkv", uid_fr)])
    v("fichier absent refusé", c == 1 and "absent" in out, out)
    os.makedirs(T + "/vrai")
    shutil.copyfile(modele, T + "/vrai/c.mkv")
    os.symlink(T + "/vrai", T + "/dossierlien")
    c, out = lancer("--appliquer", [cible(T + "/dossierlien/c.mkv", uid_fr)])
    v("dossier lien refusé", c == 1 and "dossier du chemin" in out, out)
    f = open(b, "rb")
    c, out = lancer("--appliquer", [cible(b, uid_fr)])
    f.close()
    v("fichier ouvert refusé", c == 1 and "ouvert par" in out, out)
    v("refus : aucune vidéo modifiée", piste(b, "French")["properties"]["language"] == "und" and piste(T + "/vrai/c.mkv", "French")["properties"]["language"] == "und")
    v("refus : rien au journal sauf l'ouverture refusée avant écriture", len(journal()) == n0, journal()[n0:])

    # 6. plusieurs cibles : une refusée n'empêche pas les autres, code 1
    d = copie(modele, "d.mkv")
    c, out = lancer("--appliquer", [cible(T + "/lien.mkv", uid_fr, titre="mauvais"), cible(d, uid_fr, titre="bon")])
    v("lot partiel : code 1", c == 1 and "bilan appliquer : 1/2" in out, out)
    v("lot partiel : la bonne cible est faite", piste(d, "French")["properties"]["language"] == "fre")

    # 7. sans mode : usage, code 2, rien écrit
    r = subprocess.run([sys.executable, SCRIPT], capture_output=True, text=True, env=dict(os.environ, PISTES_LANGUE_DIR=J + "-x"))
    v("sans mode : code 2", r.returncode == 2 and not os.path.exists(J + "-x"))

    # 8. cibles réelles : 8 cibles, toutes .mkv sous le Trident, aucune sous debrid ni library
    sys.path.insert(0, os.path.dirname(SCRIPT))
    import importlib.util
    spec = importlib.util.spec_from_file_location("plc", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    v("8 cibles réelles", len(mod.CIBLES) == 8 and len({x["uid"] for x in mod.CIBLES}) == 8)
    v("cibles réelles locales", all(x["fichier"].startswith("/srv/media/trident/") and x["fichier"].endswith(".mkv") for x in mod.CIBLES))
    v("Grey's Anatomy absent des cibles", not any("Grey" in x["fichier"] for x in mod.CIBLES))


try:
    essais()
finally:
    shutil.rmtree(T, ignore_errors=True)
print("%d essais réussis, %d en échec" % (ok, ko))
sys.exit(1 if ko else 0)
