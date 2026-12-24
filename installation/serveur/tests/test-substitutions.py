#!/usr/bin/env python3
"""Essais hors ligne des remplacements d'adresses du kit (audit H6 du 23/12/2026).

Une maison dont le réseau est en 10.0.0.x a des adresses qui ressemblent aux valeurs d'exemple de la copie publique
(serveur 10.0.0.10, box 10.0.0.20 / .21, TV 10.0.0.30, passerelle 10.0.0.1). Avant la correction, les remplacements
s'enchaînaient et l'adresse du serveur pouvait devenir celle de la box.

  python3 -I tests/test-substitutions.py            essais unitaires (adapter) + pose réelle d'une source factice (kit.py poser)
  python3 -I tests/test-substitutions.py SOURCE     idem, puis pose de la copie publique SOURCE (dossier de publier-github.sh)
                                                    dans un dossier temporaire, avec un réseau 10.0.0.x, et contrôle du résultat
Aucun accès réseau, rien n'est écrit hors d'un dossier temporaire.
"""
import importlib.util, json, os, re, subprocess, sys, tempfile, unittest

ICI = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.join(os.path.dirname(ICI), "kit.py")
spec = importlib.util.spec_from_file_location("kit", KIT)
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)

# maison « piège » : toutes les adresses tombent sur les valeurs d'exemple de la copie publique
MAISON = dict(reseau_local="10.0.0.0/24", nom_public="10.0.0.20", serveur_ip="10.0.0.20", box_ip="10.0.0.50", box_ip_secours="10.0.0.21",
              tv_ip="10.0.0.10", passerelle="10.0.0.1", iface="eno1", fuseau="Europe/Paris", reseau_docker="172.31.90.0/24",
              media_uid=985, media_gid=966)


def regler(**k):
    kit.P = dict(MAISON, **k)


class Substitutions(unittest.TestCase):
    def setUp(self):
        regler()

    def test_reseau_10_0_0_sans_melange(self):
        src = ("SERVEUR=10.0.0.10\nBOX=10.0.0.20\nBOX2=10.0.0.21\nTV=10.0.0.30\nGW=10.0.0.1\nBC=10.0.0.255\nNET=10.0.0.0/24\n"
               "URL=http://10.0.0.10:8480/\nSMB=smb://10.0.0.10/media/\nAUTRE=10.0.0.123\nIFACE=enp4s0\n")
        out = kit.adapter("scripts/exemple.py", src)
        attendu = ("SERVEUR=10.0.0.20\nBOX=10.0.0.50\nBOX2=10.0.0.21\nTV=10.0.0.10\nGW=10.0.0.1\nBC=10.0.0.255\nNET=10.0.0.0/24\n"
                   "URL=http://10.0.0.20:8480/\nSMB=smb://10.0.0.20/media/\nAUTRE=10.0.0.123\nIFACE=eno1\n")
        self.assertEqual(out, attendu)

    def test_ancien_comportement_aurait_echoue(self):
        # preuve que le cas est réel : l'enchaînement règle par règle donne « serveur = box »
        t = "SERVEUR=10.0.0.10\n"
        for motif, rempl in kit.substitutions():
            t = motif.sub(rempl, t)
        self.assertEqual(t, "SERVEUR=10.0.0.50\n")
        self.assertEqual(kit.adapter("scripts/x.py", "SERVEUR=10.0.0.10\n"), "SERVEUR=10.0.0.20\n")

    def test_permutation_complete(self):
        # serveur et box échangés par rapport à la copie publique : chaque adresse doit aller à sa place
        regler(serveur_ip="10.0.0.20", nom_public="10.0.0.20", box_ip="10.0.0.10", box_ip_secours="10.0.0.30", tv_ip="10.0.0.21")
        out = kit.adapter("scripts/x.py", "s=10.0.0.10 b=10.0.0.20 b2=10.0.0.21 tv=10.0.0.30")
        self.assertEqual(out, "s=10.0.0.20 b=10.0.0.10 b2=10.0.0.30 tv=10.0.0.21")

    def test_pas_de_box_adresse_neutre(self):
        regler(box_ip="", box_ip_secours="", tv_ip="")
        out = kit.adapter("scripts/x.py", "b=10.0.0.20 b2=10.0.0.21 tv=10.0.0.30 s=10.0.0.10")
        self.assertEqual(out, "b=192.0.2.20 b2=192.0.2.21 tv=192.0.2.30 s=10.0.0.20")

    def test_nom_tailscale_et_ports(self):
        regler(nom_public="serveur.maison")
        out = kit.adapter("scripts/x.py", "a=https://station.exemple.ts.net:8484/ b=http://station.exemple.ts.net:3010 c=station.exemple.ts.net")
        self.assertEqual(out, "a=https://serveur.maison:8484/ b=http://serveur.maison:3010 c=serveur.maison")

    def test_reseau_docker_et_contexte(self):
        regler(reseau_docker="172.31.77.0/24")
        out = kit.adapter("scripts/x.py", "hosts allow = 10.0.0.0/24 172.31.90.1 ; 110.0.0.10 ; 10.0.0.100 ; v10.0.0.1x")
        self.assertEqual(out, "hosts allow = 10.0.0.0/24 172.31.77.1 ; 110.0.0.10 ; 10.0.0.100 ; v10.0.0.1x")

    def test_unites_chemins_optionnels(self):
        out = kit.adapter("scripts/media-x.service.d/durcissement.conf", "[Service]\nInaccessiblePaths=/opt/a -/opt/b\nIPAddressAllow=10.0.0.10\n")
        self.assertEqual(out, "[Service]\nInaccessiblePaths=-/opt/a -/opt/b\nIPAddressAllow=10.0.0.20\n")

    def test_bancs_essai_intacts(self):
        self.assertEqual(kit.adapter("scripts/tests/banc.py", "10.0.0.10"), "10.0.0.10")


class PoseReelle(unittest.TestCase):
    """kit.py poser (la vraie étape d'installation des fichiers) sur une source factice, maison en 10.0.0.x."""
    def test_pose(self):
        with tempfile.TemporaryDirectory() as d:
            src, pile, etat = (os.path.join(d, x) for x in ("source", "pile", "etat"))
            for x in (src + "/scripts", src + "/config/homepage", pile, etat):
                os.makedirs(x)
            open(src + "/scripts/lib.py", "w").write("SERVEUR = '10.0.0.10'\nBOX = '10.0.0.20'\n")
            open(src + "/config/homepage/services.yaml", "w").write("href: http://10.0.0.10:7878\nkodi: http://10.0.0.20:8080\n")
            open(etat + "/liste.txt", "w").write("scripts/lib.py\nconfig/homepage/services.yaml\n")
            p = dict(MAISON, pile=pile, etat=etat)
            open(etat + "/p.json", "w").write(json.dumps(p))
            r = subprocess.run([sys.executable, "-I", KIT, "poser", etat + "/p.json", src, etat + "/liste.txt"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(open(pile + "/scripts/lib.py").read(), "SERVEUR = '10.0.0.20'\nBOX = '10.0.0.50'\n")
            self.assertEqual(open(pile + "/config/homepage/services.yaml").read(), "href: http://10.0.0.20:7878\nkodi: http://10.0.0.50:8080\n")


def pose_copie_publique(source):
    """Pose la copie publique entière dans un dossier temporaire (maison en 10.0.0.x) et vérifie qu'aucun fichier posé ne vise
    la box là où la copie publique visait le serveur (comptage ligne à ligne des valeurs d'exemple)."""
    with tempfile.TemporaryDirectory() as d:
        pile, etat = d + "/pile", d + "/etat"
        os.makedirs(pile); os.makedirs(etat)
        liste = subprocess.run(["git", "-C", source, "ls-files"], capture_output=True, text=True).stdout
        if not liste.strip():
            liste = "\n".join(os.path.relpath(os.path.join(r, f), source) for r, _, fs in os.walk(source) if "/.git" not in r for f in fs)
        open(etat + "/liste.txt", "w").write(liste)
        open(etat + "/p.json", "w").write(json.dumps(dict(MAISON, pile=pile, etat=etat)))
        r = subprocess.run([sys.executable, "-I", KIT, "poser", etat + "/p.json", source, etat + "/liste.txt"], capture_output=True, text=True)
        print(r.stdout.strip())
        if r.returncode:
            print(r.stderr[-800:]); return 1
        ecarts = verifies = 0
        motif = re.compile(r"(?<![\d.])10\.0\.0\.(10|20|21|30)(?![\d])")
        for rel in liste.split():
            a, b = os.path.join(source, rel), os.path.join(pile, rel)
            if rel.startswith(("scripts/tests/", "secrets/", ".git/")) or not os.path.isfile(b):
                continue
            try:
                la, lb = open(a, encoding="utf-8").read().splitlines(), open(b, encoding="utf-8").read().splitlines()
            except (UnicodeDecodeError, OSError):
                continue
            if len(la) != len(lb):
                continue
            for x, y in zip(la, lb):
                ax = [m.group(1) for m in motif.finditer(x)]
                if not ax:
                    continue
                verifies += 1
                voulu = {"10": "10.0.0.20", "20": "10.0.0.50", "21": "10.0.0.21", "30": "10.0.0.10"}
                if [voulu[v] for v in ax] != [m.group(0) for m in motif.finditer(y)][:len(ax)] and \
                        sorted(voulu[v] for v in ax) != sorted(re.findall(r"(?<![\d.])10\.0\.0\.\d+(?![\d])", y))[:len(ax)]:
                    ecarts += 1
                    if ecarts <= 5:
                        print("  ÉCART %s : %r -> %r" % (rel, x.strip()[:90], y.strip()[:90]))
        print("copie publique posée (maison 10.0.0.x) : %d lignes à adresse d'exemple contrôlées, %d écart(s)" % (verifies, ecarts))
        return 1 if ecarts or not verifies else 0


if __name__ == "__main__":
    source = sys.argv[1] if len(sys.argv) > 1 else None
    r = unittest.main(argv=[sys.argv[0]], exit=False, verbosity=1).result
    rc = 0 if r.wasSuccessful() else 1
    if source:
        rc |= pose_copie_publique(source)
    sys.exit(rc)
