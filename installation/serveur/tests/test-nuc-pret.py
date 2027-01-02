#!/usr/bin/env python3
"""Essais hors ligne de nuc-pret.py (contrôle de la machine cible) et des ajouts nuc-v102 de la migration.

  python3 -I tests/test-nuc-pret.py
Aucun accès réseau ; tout est fabriqué dans un dossier temporaire ; rien n'est lu sur la vraie machine hors de l'archive d'essai.
"""
import importlib.util, json, os, shutil, subprocess, tempfile, unittest

ICI = os.path.dirname(os.path.abspath(__file__))
SERVEUR = os.path.dirname(ICI)
DEPOT = os.path.dirname(os.path.dirname(SERVEUR))


def charger(nom, fichier):
    s = importlib.util.spec_from_file_location(nom, os.path.join(SERVEUR, fichier))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


np = charger("nuc_pret", "nuc-pret.py")
mig = charger("migration", "migration.py")

OS_UBUNTU = 'PRETTY_NAME="Ubuntu 26.04 LTS"\nID=ubuntu\nVERSION_ID="26.04"\n'
CPU = "".join("processor\t: %d\nmodel name\t: Intel(R) N100\n\n" % i for i in range(4))
MEM = "MemTotal:       16384000 kB\n"
PASSWD = "root:x:0:0:r:/root:/bin/bash\nsystemd-x:x:985:966:s:/:/usr/sbin/nologin\n"
GROUP = "root:x:0:\nsystemd-x:x:966:\n"
FSTAB = ("UUID=aaaa1111-0000-0000-0000-000000000001 /mnt/media/hdd-wd6t ext4 defaults 0 2\n"
         "UUID=0123456789ABCDEF /srv/media/trident ntfs3 uid=985 0 0\n"
         "/mnt/media/hdd-wd6t /srv/media/library fuse.mergerfs defaults 0 0\n"
         "UUID=ffff0000-0000-0000-0000-00000000000f / ext4 defaults 0 1\n")
CRYPT = "coffre UUID=cccc2222-0000-0000-0000-000000000002 none luks,noauto\n"
IP_OK = "2: enp1s0    inet 10.0.0.10/24 brd 10.0.0.255 scope global enp1s0\n3: docker0    inet 172.17.0.1/16 scope global docker0\n"
DPKG_OK = "".join("%s ii \n" % p for p in np.PAQUETS)
TS_OK = json.dumps({"BackendState": "Running", "Self": {"DNSName": "station.exemple.ts.net."}})
TD_OK = "Timezone=Europe/Paris\nNTPSynchronized=yes\nTimeUSec=Thu 2027-01-01 10:00:00 CET\n"
TCP = "  sl  local_address rem_address   st\n   0: 0100007F:0035 00000000:0000 0A x\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.ecrit = {}

    def f(self, nom, texte):
        p = os.path.join(self.d, nom)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh: fh.write(texte)
        return p

    def ctx(self, **kw):
        os.makedirs(os.path.join(self.d, "by-uuid"), exist_ok=True)
        os.makedirs(os.path.join(self.d, "net", "enp1s0"), exist_ok=True)
        cmds = {"ip": IP_OK, "dpkg-query": DPKG_OK, "docker": "2.40.0\n", "tailscale": TS_OK, "timedatectl": TD_OK}
        cmds.update(kw.pop("cmds", {}))
        c = np.contexte(os_release=self.f("os", OS_UBUNTU), cpuinfo=self.f("cpu", CPU), meminfo=self.f("mem", MEM),
                        passwd=self.f("passwd", PASSWD.replace("systemd-x:x:985:966", "systemd-x:x:900:900")), group=self.f("group", GROUP.replace("966", "900")),
                        tcp=[self.f("tcp", TCP)], by_uuid=os.path.join(self.d, "by-uuid"), filesystems=self.f("fs", "nodev\tsysfs\n\text4\n\tntfs3\n"),
                        racine=self.d, pile=os.path.join(self.d, "pile"), migration=os.path.join(self.d, "mig"), net=os.path.join(self.d, "net"),
                        usage=lambda p: shutil._ntuple_diskusage(10**12, 10**11, 9 * 10**11), cmd=lambda a, delai=0: cmds.get(a[0]), machine="x86_64", euid=0, modules=os.path.join(self.d, "mod"))
        c.update(kw)
        return c

    def opt(self, **kw):
        o = np.analyser_origine({"env": "LAN_IP=10.0.0.10\nPUID=985\nPGID=966\n", "fstab": FSTAB, "crypttab": CRYPT,
                                 "manifeste": "== redirections\n  https://station.exemple.ts.net:8484 (tailnet only)\n"})
        d = {"origine": o, "uuid": []}
        d.update(kw)
        return d

    def statuts(self, R):
        return {t: s for s, t, _, _ in R}


class Analyse(Base):
    def test_origine(self):
        o = self.opt()["origine"]
        self.assertEqual((o["lan_ip"], o["uid"], o["gid"], o["tailscale"]), ("10.0.0.10", 985, 966, "station.exemple.ts.net"))
        uuids = sorted(u for u, _, _, _ in o["disques"] if u)
        self.assertEqual(uuids, ["0123456789ABCDEF", "aaaa1111-0000-0000-0000-000000000001", "cccc2222-0000-0000-0000-000000000002"])  # pas la racine, pas le pool mergerfs

    def test_registre_ajoute_ses_uuid(self):
        reg = json.dumps({"disques": [{"id": "uuid:dddd3333-0000-0000-0000-000000000003", "montage": "/mnt/media/x", "systeme": "ext4"}, {"id": None}]})
        o = np.analyser_origine({"disques": reg, "env": ""})
        self.assertEqual([d[0] for d in o["disques"]], ["dddd3333-0000-0000-0000-000000000003"])


class Controles(Base):
    def test_tout_pret(self):
        c = self.ctx(passwd=self.f("pm", PASSWD.replace("systemd-x:x:985:966", "media:x:985:966")), group=self.f("gm", GROUP.replace("systemd-x", "media")))
        for u in ("aaaa1111-0000-0000-0000-000000000001", "0123456789abcdef", "cccc2222-0000-0000-0000-000000000002"):
            open(os.path.join(self.d, "by-uuid", u), "w").close()
        R = np.verifier(c, self.opt())
        mauvais = [r for r in R if r[0] != np.PRET]
        self.assertEqual(mauvais, [], mauvais)
        self.assertEqual(np.resume(R)[0], 0)

    def test_disques_absents_avant_et_jour_j(self):
        c = self.ctx()
        avant = self.statuts(np.verifier(c, self.opt()))
        self.assertEqual(avant["disque /srv/media/trident"], np.AFAIRE)
        jj = self.statuts(np.verifier(c, self.opt(jour_j=True)))
        self.assertEqual(jj["disque /srv/media/trident"], np.BLOQUANT)
        self.assertEqual(jj["adresse du serveur"], np.PRET)

    def test_adresse_absente(self):
        c = self.ctx(cmds={"ip": "2: enp1s0    inet 10.0.0.77/24 scope global enp1s0\n"})
        self.assertEqual(self.statuts(np.verifier(c, self.opt()))["adresse du serveur"], np.AFAIRE)
        self.assertEqual(self.statuts(np.verifier(c, self.opt(jour_j=True)))["adresse du serveur"], np.BLOQUANT)

    def test_ancienne_machine_refusee(self):
        c = self.ctx()
        os.makedirs(c["pile"])
        open(os.path.join(c["pile"], "compose.yaml"), "w").close()
        R = np.verifier(c, self.opt())
        self.assertEqual([r[0] for r in R], [np.BLOQUANT])
        os.makedirs(c["migration"])
        open(os.path.join(c["migration"], "pose-migration.txt"), "w").close()      # posée par migrer.sh : autorisé
        self.assertGreater(len(np.verifier(c, self.opt())), 5)

    def test_ports_pris(self):
        t = TCP + "   1: 00000000:1ED8 00000000:0000 0A x\n   2: 00000000:1ED9 00000000:0000 01 x\n"   # 7896 ? 0x1ED8 = 7896 : hors liste
        t += "   3: 00000000:1ECE 00000000:0000 0A x\n"                                                           # 0x1ECE = 7886 hors liste
        t += "   4: 00000000:%04X 00000000:0000 0A x\n" % 7878                                                   # Radarr
        c = self.ctx(tcp=[self.f("tcp2", t)])
        R = self.statuts(np.verifier(c, self.opt()))
        self.assertEqual(R["ports"], np.BLOQUANT)

    def test_ports_non_mesures(self):
        c = self.ctx(tcp=[os.path.join(self.d, "absent")])
        self.assertEqual(self.statuts(np.verifier(c, self.opt()))["ports"], np.AFAIRE)

    def test_numeros_pris_ou_faux(self):
        c = self.ctx(passwd=self.f("p2", PASSWD), group=self.f("g2", GROUP))
        self.assertEqual(self.statuts(np.verifier(c, self.opt()))["utilisateur media"], np.BLOQUANT)
        c = self.ctx(passwd=self.f("p3", PASSWD + "media:x:1000:1000::/:/bin/false\n"), group=self.f("g3", GROUP))
        self.assertEqual(self.statuts(np.verifier(c, self.opt()))["utilisateur media"], np.BLOQUANT)
        c = self.ctx(passwd=self.f("p4", PASSWD + "media:x:985:966::/:/bin/false\n"), group=self.f("g4", GROUP))
        self.assertEqual(self.statuts(np.verifier(c, self.opt()))["utilisateur media"], np.PRET)

    def test_mesure_impossible_jamais_prete(self):
        c = self.ctx(cmds={"ip": None, "dpkg-query": None, "tailscale": None, "timedatectl": None, "docker": None},
                     os_release=os.path.join(self.d, "x"), cpuinfo=os.path.join(self.d, "x"), meminfo=os.path.join(self.d, "x"),
                     passwd=os.path.join(self.d, "x"), filesystems=os.path.join(self.d, "x"), by_uuid=os.path.join(self.d, "x"))
        R = np.verifier(c, self.opt())
        for s, t, d, a in R:
            if t in ("architecture", "ports", "interface réseau", "place", "droits"):   # ports et architecture sont fournis par l'essai ; le reste n'est pas mesurable
                continue
            self.assertNotEqual(s, np.PRET, (t, d))

    def test_paquet_mergerfs_et_memoire_et_fuseau(self):
        dp = "".join("%s ii \n" % p for p in np.PAQUETS if p != "mergerfs")
        c = self.ctx(cmds={"dpkg-query": dp, "timedatectl": TD_OK.replace("Europe/Paris", "UTC")}, meminfo=self.f("m2", "MemTotal: 3000000 kB\n"))
        R = self.statuts(np.verifier(c, self.opt()))
        self.assertEqual((R["mergerfs"], R["horloge"], R["mémoire"]), (np.AFAIRE, np.AFAIRE, np.BLOQUANT))

    def test_ntfs3_et_distribution(self):
        c = self.ctx(filesystems=self.f("fs2", "nodev\tsysfs\n\text4\n"))
        self.assertEqual(self.statuts(np.verifier(c, self.opt()))["ntfs3"], np.BLOQUANT)
        os.makedirs(os.path.join(self.d, "mod", "kernel", "fs", "ntfs3"))
        open(os.path.join(self.d, "mod", "kernel", "fs", "ntfs3", "ntfs3.ko.zst"), "w").close()
        self.assertEqual(self.statuts(np.verifier(c, self.opt()))["ntfs3"], np.PRET)
        c = self.ctx(os_release=self.f("o2", 'PRETTY_NAME="Fedora"\nID=fedora\nVERSION_ID="40"\n'))
        self.assertEqual(self.statuts(np.verifier(c, self.opt()))["système"], np.BLOQUANT)

    def test_tailscale_autre_nom(self):
        ts = json.dumps({"BackendState": "Running", "Self": {"DNSName": "nuc.exemple.ts.net."}})
        R = np.verifier(self.ctx(cmds={"tailscale": ts}), self.opt())
        s = [r for r in R if r[1] == "Tailscale"][0]
        self.assertEqual(s[0], np.AFAIRE)
        self.assertIn("--nom-tailscale", s[3])


@unittest.skipUnless(shutil.which("gpg") and shutil.which("zstd") and shutil.which("tar"), "gpg, zstd ou tar absent")
class Archive(Base):
    def test_lecture_en_flux(self):
        rac = os.path.join(self.d, "src")
        for chemin, texte in (("srv/media-stack/.env", "LAN_IP=10.0.0.10\nPUID=985\nPGID=966\n"), ("etc/fstab", FSTAB), ("etc/crypttab", CRYPT),
                              ("srv/media-stack/MANIFESTE.txt", "x\n  media:985:966\n"), ("srv/media-stack/compose.yaml", "x")):
            self.f("src/" + chemin, texte)
        cle = self.f("cle", "phrase-d-essai\n")
        os.chmod(cle, 0o600)
        a = os.path.join(self.d, "media-config-20270101-000000.tar.zst.gpg")
        home = tempfile.mkdtemp(dir=self.d)
        os.chmod(home, 0o700)
        env = dict(os.environ, GNUPGHOME=home)
        cmd = "tar -C %s -cf - srv etc | zstd -q | gpg --batch --quiet --no-tty --pinentry-mode loopback --passphrase-file %s --symmetric --cipher-algo AES256 -o %s" % (rac, cle, a)
        subprocess.run(cmd, shell=True, check=True, env=env)
        p = np.lire_archive(a, cle)
        o = np.analyser_origine(p)
        self.assertEqual((o["lan_ip"], o["uid"], o["gid"], len([d for d in o["disques"] if d[0]])), ("10.0.0.10", 985, 966, 3))
        faux = self.f("fauxcle", "autre\n")
        with self.assertRaises(OSError):
            np.lire_archive(a, faux)


def region(fichier, nom):
    t = open(fichier, encoding="utf-8").read()
    a = t.index("# >>> " + nom)
    return t[a:t.index("# <<< " + nom, a)]


class FonctionsShell(unittest.TestCase):
    """Fonctions extraites de migrer.sh et de sauvegarder-configs.sh, lancées avec de FAUSSES commandes (ufw, ollama, tailscale, timeout)
    dans un PATH temporaire : ni le vrai pare-feu, ni le vrai Ollama, ni les scripts entiers ne sont exécutés."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.bin = os.path.join(self.d, "bin")
        os.makedirs(self.bin)
        self.journal = os.path.join(self.d, "appels.txt")
        self.fausse("ufw", 'for a in "$@"; do echo "$a"; done >> "$JOURNAL_FAUX"; echo "--" >> "$JOURNAL_FAUX"\n'
                           '[ -n "$FAUX_UFW_STATUS" ] && { printf "%s\\n" "$FAUX_UFW_STATUS"; exit 0; }\nexit ${FAUX_UFW_RC:-0}')
        self.fausse("ollama", 'echo "ollama $*" >> "$JOURNAL_FAUX"\necho "NAME ID SIZE"; echo "qwen4:35b-a3b abc 20GB"')
        self.fausse("timeout", 'echo "timeout $1 $2" >> "$JOURNAL_FAUX"; shift; exec "$@"')

    def fausse(self, nom, corps):
        p = os.path.join(self.bin, nom)
        with open(p, "w") as f:
            f.write("#!/bin/sh\n" + corps + "\n")
        os.chmod(p, 0o755)

    def bash(self, script, **env):
        e = dict(os.environ, PATH=self.bin + ":" + os.environ["PATH"], JOURNAL_FAUX=self.journal, **env)
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=e, timeout=60)

    def appels(self):
        return open(self.journal).read() if os.path.exists(self.journal) else ""

    HARNAIS = 'set -euo pipefail; ok() { echo "OK $*"; }; afaire() { echo "AFAIRE $*"; }\n'

    def fonctions_migrer(self):
        return self.HARNAIS + region(os.path.join(SERVEUR, "migrer.sh"), "nuc-v102-fonctions")

    def test_ufw_retrait_arguments_separes(self):
        tr = os.path.join(self.d, "ufw-posees.txt")
        open(tr, "w").write("172.31.90.240 172.31.90.1 port 11435\n")
        r = self.bash(self.fonctions_migrer() + 'ufw_retirer "%s"; echo FIN' % tr)
        self.assertEqual(r.returncode, 0, r.stderr)
        args = self.appels().split("\n")
        self.assertEqual(args[:12], ["--force", "delete", "allow", "in", "on", "br-media", "proto", "tcp", "from", "172.31.90.240", "to", "172.31.90.1"])
        self.assertEqual(args[12:14], ["port", "11435"])            # « 172.31.90.1 port 11435 » n'est PAS un seul argument
        self.assertIn("règle ufw retirée", r.stdout)
        self.assertFalse(os.path.exists(tr))                         # trace effacée parce que la commande a réussi

    def test_ufw_retrait_echec_garde_la_trace(self):
        tr = os.path.join(self.d, "ufw-posees.txt")
        open(tr, "w").write("172.31.90.240 172.31.90.1 port 11435\n172.31.90.241 172.31.90.1 port 11436\n")
        r = self.bash(self.fonctions_migrer() + 'ufw_retirer "%s"; echo FIN' % tr, FAUX_UFW_RC="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("NON retirée", r.stdout)
        self.assertIn("sudo ufw delete allow in on br-media proto tcp from 172.31.90.240 to 172.31.90.1 port 11435", r.stdout)
        self.assertNotIn("règle ufw retirée", r.stdout)
        self.assertEqual(open(tr).read().split("\n")[:2], ["172.31.90.240 172.31.90.1 port 11435", "172.31.90.241 172.31.90.1 port 11436"])
        self.assertIn("FIN", r.stdout)

    def test_tailscale_manifeste_absent_ne_tue_pas_le_script(self):
        r = self.bash(self.fonctions_migrer() + 'rappel_tailscale "%s/absent.txt" || true; echo APRES_RAPPEL' % self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("APRES_RAPPEL", r.stdout)
        self.assertIn("MANIFESTE.txt illisible", r.stdout)
        # manifeste sans section : rien affiché, pas d'échec non plus (pipefail actif)
        m = os.path.join(self.d, "M.txt")
        open(m, "w").write("== autre\n  x\n")
        r = self.bash(self.fonctions_migrer() + 'rappel_tailscale "%s"; echo APRES_RAPPEL' % m)
        self.assertIn("APRES_RAPPEL", r.stdout)

    def test_tailscale_port_et_443(self):
        m = os.path.join(self.d, "M.txt")
        open(m, "w").write("== redirections Tailscale\n  https://station.exemple.ts.net (tailnet only)\n  |-- / proxy http://127.0.0.1:8080\n"
                           "  https://station.exemple.ts.net:8484 (tailnet only)\n  |-- / proxy http://127.0.0.1:8480\n== utilisateur\n  media:985:966\n")
        r = self.bash(self.fonctions_migrer() + 'rappel_tailscale "%s"' % m)
        self.assertIn("tailscale serve --bg --https=443 http://127.0.0.1:8080", r.stdout)
        self.assertIn("tailscale serve --bg --https=8484 http://127.0.0.1:8480", r.stdout)

    def test_entete_modele_non_reconnu(self):
        ligne = [l for l in open(os.path.join(SERVEUR, "migrer.sh"), encoding="utf-8") if "MANIFESTE.txt\"; then afaire \"Ollama" in l][0]
        motif = ligne.split("grep -qs '")[1].split("'")[0]
        m = os.path.join(self.d, "M.txt")
        open(m, "w").write("== modèle local de l'assistant (Ollama, service autre-service)\n  Environment=ASSISTANT_MODELE=x\n")
        self.assertEqual(subprocess.run(["grep", "-qs", motif, m]).returncode, 1)
        open(m, "a").write("  modèle qwen4:35b-a3b\n")
        self.assertEqual(subprocess.run(["grep", "-qs", motif, m]).returncode, 0)

    def test_retour_ne_retire_que_le_dossier_pose_par_la_migration(self):
        t = open(os.path.join(SERVEUR, "migrer.sh"), encoding="utf-8").read()
        self.assertIn('grep -qx /usr/local/lib/media-lingarr-relais "$M/dossiers-poses.txt"', t)
        self.assertIn('RELAIS_AVAIT', t)

    def manifeste(self, conf, **env):
        script = "set -euo pipefail\n" + region(os.path.join(DEPOT, "scripts", "sauvegarder-configs.sh"), "nuc-v102-manifeste") + "\nmanifeste_nuc"
        return self.bash(script, MEDIA_SAUV_OLLAMA_CONF=conf, **env)

    def test_manifeste_liste_blanche_et_delais(self):
        conf = os.path.join(self.d, "ollama.service.d")
        os.makedirs(conf)
        with open(os.path.join(conf, "a.conf"), "w") as f:
            f.write('[Service]\nEnvironment="OLLAMA_HOST=127.0.0.1:11434"\nEnvironment="OLLAMA_MODELS=/srv/x/models"\nEnvironment="OLLAMA_KEEP_ALIVE=30m"\n'
                    'Environment="HIP_VISIBLE_DEVICES=-1"\nEnvironment="OLLAMA_API_TOKEN=jeton-secret"\nEnvironment="OLLAMA_INCONNUE=1"\nEnvironment=OLLAMA_NUM_PARALLEL=1\n')
        r = self.manifeste(conf, FAUX_UFW_STATUS="To Action From\n172.31.90.1 11435/tcp on br-media ALLOW 172.31.90.240\n22/tcp ALLOW Anywhere")
        self.assertEqual(r.returncode, 0, r.stderr)
        for bon in ("OLLAMA_HOST=127.0.0.1:11434", "OLLAMA_MODELS=/srv/x/models", "OLLAMA_KEEP_ALIVE=30m", "OLLAMA_NUM_PARALLEL=1"):
            self.assertIn(bon, r.stdout)
        for mauvais in ("HIP_VISIBLE", "jeton-secret", "OLLAMA_INCONNUE"):
            self.assertNotIn(mauvais, r.stdout)
        self.assertIn("  modèle qwen4:35b-a3b", r.stdout)
        self.assertIn("br-media", r.stdout)
        self.assertNotIn("22/tcp", r.stdout)
        a = self.appels()
        self.assertIn("timeout 10 ufw", a)
        self.assertIn("timeout 10 ollama", a)

    def test_manifeste_sans_ollama_ni_ufw(self):
        self.fausse("ollama", "exit 127")      # commande en échec (le vrai Ollama n'est jamais appelé : le PATH d'essai passe en premier)
        self.fausse("ufw", "exit 127")
        r = self.manifeste(os.path.join(self.d, "rien"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("modèle ", r.stdout)


class Migration(unittest.TestCase):
    def test_desactivees_expres(self):
        for n in ("media-lingarr-relais.service", "media-st-traduire.timer", "media-st-traduire-jour.timer", "media-ecoute-langues.timer"):
            self.assertIn(n, mig.DESACTIVEES_EXPRES)
        self.assertNotIn("media-st-traduire-bilan.timer", mig.DESACTIVEES_EXPRES)

    def test_scripts(self):
        for nom in ("migrer.sh", "../../scripts/sauvegarder-configs.sh"):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(SERVEUR, nom)]).returncode, 0, nom)
        sauv = open(os.path.join(DEPOT, "scripts", "sauvegarder-configs.sh"), encoding="utf-8").read()
        migr = open(os.path.join(SERVEUR, "migrer.sh"), encoding="utf-8").read()
        self.assertIn("/etc/udev/rules.d/99-media-*.rules", sauv)         # la règle 99-media-disques.rules était oubliée
        self.assertIn("/usr/local/lib/media-lingarr-relais/*", sauv)
        self.assertIn("99-media-*.rules", migr)
        self.assertIn("ufw allow in on br-media", migr)
        # les six modes existants sont toujours là
        for m in ("--preparer", "--simuler", "--a-blanc", "--appliquer", "--retour", "--empreinte", "--exporter-images", "--sommeil", "--reveil"):
            self.assertIn(m, migr)


if __name__ == "__main__":
    unittest.main(verbosity=1)
