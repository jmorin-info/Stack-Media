#!/usr/bin/env python3
"""Essais HORS LIGNE de la génération de configuration du kit box (aucune box, aucun réseau) : python3 -I tests/tests-hors-ligne.py
Couvre : lecture de l'EDID (formats du noyau Amlogic), questionnaire et réglages par branchement (cas Samsung HW-Q990C),
assemblage de la configuration (secrets manquants), arbre généré (sources, mots de passe, profils, liens, pas de trace de la maison),
comparaison « à la Kodi » des XML, modèles sans donnée personnelle."""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest
import xml.etree.ElementTree as ET

ICI = os.path.dirname(os.path.abspath(__file__))
KITBOX = os.path.dirname(ICI)
DEPOT = os.path.dirname(os.path.dirname(KITBOX))
KIT = os.path.join(DEPOT, "plan/am6b/kit")          # dépôt d'origine ; copie publique : box/kit
if not os.path.isdir(KIT):
    KIT = os.path.join(DEPOT, "box/kit")
spec = importlib.util.spec_from_file_location("kit_box", os.path.join(KITBOX, "outils", "kit_box.py"))
kb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kb)

AUD_BARRE = "CodingType MaxChannels SamplingFreq SampleSize\nPCM, 8 ch, 32/44.1/48/88.2/96/176.4/192 kHz, size 16/20/24 bit\nAC-3, 8 ch, 32/44.1/48 kHz\nDolby Digital+, 8 ch, 44.1/48 kHz\nDTS, 8 ch, 48 kHz\nDTS-HD, 8 ch, 48/96/192 kHz\nMAT, 8 ch, 48/192 kHz\n"
AUD_EARC_SANS_DTSHD = "CodingType MaxChannels SamplingFreq SampleSize\nPCM, 2 ch, 32/44.1/48 kHz, size 16/20/24 bit\nAC-3, 6 ch, 32/44.1/48 kHz\nDolby Digital+, 8 ch, 44.1/48 kHz\nDTS, 6 ch, 48 kHz\nMAT, 8 ch, 48 kHz\n"
DV_OK = "DolbyVision RX support list:\n    2160p30hz: 1\n    2160p60hz: 1\n    DV_RGB_444_8BIT\n    LL_YCbCr_422_12BIT\n"


def edid(**f):
    d = tempfile.mkdtemp()
    for k, v in f.items():
        open(os.path.join(d, k), "w").write(v)
    return d


class Edid(unittest.TestCase):
    def test_tv_dv_barre(self):
        e = kb.analyser_edid(edid(hpd_state="1", disp_cap="1080p60hz\n2160p24hz\n2160p60hz*\n", dv_cap=DV_OK,
                                  hdr_cap="HDR10Plus Supported: 0\n SMPTE ST 2084: 1\n Hybrid Log-Gamma: 1\n", aud_cap=AUD_BARRE))
        self.assertTrue(e["branche"] and e["4k"] and e["dv"] and e["dv_tvled"] and e["hdr10"])
        self.assertFalse(e["hdr10plus"])
        self.assertTrue(e["audio"]["truehd"] and e["audio"]["dtshd"])
        self.assertEqual(e["audio"]["pcm_canaux"], 8)
        d, pq = kb.defauts_edid(e)
        self.assertEqual(d["TV_HDR"], "dv")

    def test_sans_dv(self):
        e = kb.analyser_edid(edid(hpd_state="1", disp_cap="2160p60hz\n", dv_cap="The Rx don't support DolbyVision\n",
                                  hdr_cap="HDR10Plus Supported: 1\n SMPTE ST 2084: 1\n", aud_cap=AUD_EARC_SANS_DTSHD))
        self.assertFalse(e["dv"])
        self.assertTrue(e["hdr10plus"])
        self.assertFalse(e["audio"]["dtshd"])
        d, pq = kb.defauts_edid(e)
        self.assertEqual(d["TV_HDR"], "hdr10plus")
        self.assertIn("DTS-HD", pq["SON_BRANCHEMENT"])

    def test_tv_eteinte(self):
        e = kb.analyser_edid(edid(hpd_state="0"))
        self.assertFalse(e["branche"])
        self.assertIsNone(e["dv"])
        d, _ = kb.defauts_edid(e)
        self.assertEqual((d["TV_4K"], d["TV_HDR"], d["SON_BRANCHEMENT"]), ("oui", "hdr10", "tv-earc"))   # valeurs sûres par défaut

    def test_maison_env(self):
        d, _ = kb.defauts_edid({}, {"PREFERENCE_LANGUE": "vf", "QUALITE_MAX": "1080p"})
        self.assertEqual((d["LANGUE_AUDIO"], d["TV_4K"]), ("French", "non"))


def rep(**k):
    d, _ = kb.defauts_edid({})
    d.update(k)
    return d


class Reglages(unittest.TestCase):
    def test_barre_hdmi_sans_perte(self):
        g, ex = kb.reglages_materiel(rep(SON_BRANCHEMENT="barre-hdmi", TV_HDR="hdr10plus"), {})
        self.assertTrue(g["audiooutput.passthrough"] and g["audiooutput.truehdpassthrough"] and g["audiooutput.dtshdpassthrough"])
        self.assertEqual(g["audiooutput.channels"], 10)
        self.assertFalse(g["audiooutput.ac3transcode"])
        self.assertTrue(any("4:2:2" in x for x in ex))
        self.assertNotIn("coreelec.amlogic.dolbyvision.mode", g)

    def test_earc_tv_sans_dtshd(self):
        e = kb.analyser_edid(edid(aud_cap=AUD_EARC_SANS_DTSHD))
        g, ex = kb.reglages_materiel(rep(SON_BRANCHEMENT="tv-earc"), e)
        self.assertTrue(g["audiooutput.truehdpassthrough"])
        self.assertFalse(g["audiooutput.dtshdpassthrough"])
        self.assertTrue(any("PCM multicanal" in x for x in ex))
        self.assertTrue(any("eARC" in x for x in ex))

    def test_arc_simple(self):
        g, _ = kb.reglages_materiel(rep(SON_BRANCHEMENT="tv-arc"), {})
        self.assertFalse(g["audiooutput.truehdpassthrough"] or g["audiooutput.dtshdpassthrough"])
        self.assertTrue(g["audiooutput.ac3transcode"])
        self.assertEqual(g["audiooutput.channels"], 8)

    def test_tv_seule(self):
        g, _ = kb.reglages_materiel(rep(SON_BRANCHEMENT="tv-seule"), {})
        self.assertFalse(g["audiooutput.passthrough"])
        self.assertEqual(g["audiooutput.channels"], 1)

    def test_dv_tvled_et_avertissement_barre(self):
        g, ex = kb.reglages_materiel(rep(TV_HDR="dv", SON_BRANCHEMENT="barre-hdmi"), {})
        self.assertEqual((g["coreelec.amlogic.dolbyvision.mode"], g["coreelec.amlogic.dolbyvision.type"]), (1, 0))
        self.assertTrue(any("Dolby Vision n'est pas garanti" in x for x in ex))
        self.assertFalse(any(k.startswith("coreelec.amlogic.dolbyvision.vsvdb") for k in g))   # jamais la charge VSVDB d'un autre téléviseur

    def test_liste_blanche(self):
        g, _ = kb.reglages_materiel(rep(), {})
        modes = [m for m in g["videoscreen.whitelist"].split(",") if m]
        self.assertEqual(len(modes), 16)
        self.assertIn("0384002160023.97602pstd", modes)
        self.assertIn("0192001080060.00000pstd", modes)
        g, _ = kb.reglages_materiel(rep(TV_4K="non"), {})
        self.assertEqual(g["videoscreen.screenmode"], "0192001080060.00000pstd")
        self.assertEqual(len([m for m in g["videoscreen.whitelist"].split(",") if m]), 8)

    def test_chaque_choix_explique(self):
        for son in ("tv-earc", "barre-hdmi", "tv-arc", "tv-seule"):
            for hdr in ("dv", "hdr10plus", "hdr10", "sdr"):
                g, ex = kb.reglages_materiel(rep(SON_BRANCHEMENT=son, TV_HDR=hdr), {})
                self.assertGreaterEqual(len(ex), 4, (son, hdr))


class Generation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = tempfile.mkdtemp()
        sd = os.path.join(cls.w, "secrets")
        os.makedirs(sd)
        open(os.path.join(sd, "demandes.env"), "w").write("KODI_USER=kodi\nKODI_PASSWORD=MdpWebTest\nDEMANDES_API_TOKEN=JetonTest\n")
        open(os.path.join(sd, "samba_kodi_password"), "w").write("Smb&Mdp/Test\n")
        open(os.path.join(cls.w, "maison.env"), "w").write('SERVEUR_IP=192.168.1.20\nBOX_IP=192.168.1.30\n')
        open(os.path.join(cls.w, "box.env"), "w").write('KODI_PROFIL_PRINCIPAL=Salon\n')
        open(os.path.join(cls.w, "materiel.env"), "w").write("SON_BRANCHEMENT=barre-hdmi\nTELECOMMANDE=ugoos-ur02\nRESEAU=cable\nPROFIL_ENFANTS=oui\n")
        g, _ = kb.reglages_materiel(rep(SON_BRANCHEMENT="barre-hdmi"), {})
        json.dump(g, open(os.path.join(cls.w, "rm.json"), "w"))
        env = dict(os.environ, KB_MAISON=os.path.join(cls.w, "maison.env"), KB_BOX=os.path.join(cls.w, "box.env"), KB_SECRETS_DIR=sd,
                   KB_MATERIEL=os.path.join(cls.w, "materiel.env"), KB_REGLMAT=os.path.join(cls.w, "rm.json"), KB_KIT=KIT)
        k = [sys.executable, "-I", os.path.join(KITBOX, "outils", "kit_box.py")]
        cls.conf = subprocess.run(k + ["conf", os.path.join(cls.w, "conf.json")], env=env, capture_output=True, text=True)
        cls.gen = subprocess.run(k + ["generer", os.path.join(cls.w, "conf.json"), os.path.join(cls.w, "arbre")], capture_output=True, text=True)
        cls.U = os.path.join(cls.w, "arbre/storage/.kodi/userdata")
        sd2 = os.path.join(cls.w, "secrets-vides")
        os.makedirs(sd2)
        env2 = dict(env, KB_SECRETS_DIR=sd2)
        cls.conf_ko = subprocess.run(k + ["conf", os.path.join(cls.w, "conf2.json")], env=env2, capture_output=True, text=True)

    def test_conf_et_secrets(self):
        self.assertEqual(self.conf.returncode, 0, self.conf.stderr)
        for s in ("MdpWebTest", "JetonTest", "Smb&Mdp"):
            self.assertNotIn(s, self.conf.stdout + self.conf.stderr + self.gen.stdout + self.gen.stderr)
        self.assertEqual(oct(os.stat(os.path.join(self.w, "conf.json")).st_mode & 0o777), "0o600")
        self.assertEqual(open(os.path.join(self.w, "conf.json.auth")).read(), "kodi:MdpWebTest")
        self.assertIn("ATTENTION", self.conf.stdout)            # jetons du streaming, Radarr… absents : signalés, pas bloquants

    def test_secrets_obligatoires(self):
        self.assertNotEqual(self.conf_ko.returncode, 0)
        self.assertIn("KODI_WEB_MDP", self.conf_ko.stderr)
        self.assertIn("SMB_MDP", self.conf_ko.stderr)

    def test_sources_et_mots_de_passe(self):
        self.assertEqual(self.gen.returncode, 0, self.gen.stderr)
        src = open(os.path.join(self.U, "profiles/home/sources.xml")).read()
        self.assertIn("smb://192.168.1.20/media/movies/", src)
        self.assertNotIn("Smb", src)
        pw = os.path.join(self.U, "profiles/home/passwords.xml")
        self.assertEqual(oct(os.stat(pw).st_mode & 0o777), "0o600")
        to = ET.parse(pw).getroot().find("path").findtext("to")
        self.assertEqual(to, "smb://kodi:Smb%26Mdp%2FTest@192.168.1.20/media/")   # caractères spéciaux encodés

    def test_profils(self):
        r = ET.parse(os.path.join(self.U, "profiles.xml")).getroot()
        noms = [p.findtext("name") for p in r.findall("profile")]
        self.assertEqual(noms, ["Master user", "Salon", "Enfants"])
        self.assertEqual(r.findtext("lastloaded"), "1")
        e = os.path.join(self.U, "profiles/enfants")
        self.assertEqual(os.readlink(os.path.join(e, "Database")), "../home/Database")
        g = {s.get("id"): s.text for s in ET.parse(os.path.join(e, "guisettings.xml")).getroot().iter("setting")}
        self.assertEqual((g["locale.audiolanguage"], g["filelists.allowfiledeletion"]), ("French", "false"))

    def test_reglages_kodi(self):
        g = {s.get("id"): s.text for s in ET.parse(os.path.join(self.U, "profiles/home/guisettings.xml")).getroot().iter("setting")}
        self.assertEqual(g["lookandfeel.skin"], "skin.arctic.fuse.3")
        self.assertEqual(g["services.webserverpassword"], "MdpWebTest")
        self.assertEqual(g["audiooutput.dtshdpassthrough"], "true")
        self.assertEqual(oct(os.stat(os.path.join(self.U, "profiles/home/guisettings.xml")).st_mode & 0o777), "0o600")

    def test_telecommande_et_services(self):
        cfg = os.path.join(self.w, "arbre/storage/.config")
        self.assertTrue(open(os.path.join(cfg, "remote.conf")).read().startswith("#"))
        self.assertEqual(os.readlink(os.path.join(cfg, "system.d/multi-user.target.wants/usb-bibliotheque.service")), "../usb-bibliotheque.service")
        self.assertFalse(os.path.exists(os.path.join(cfg, "wifi-watch.sh")))   # câble : pas de wifi-watch
        usb = open(os.path.join(cfg, "usb-bibliotheque/usb-bibliotheque.py")).read()
        self.assertIn("smb://192.168.1.20/media/movies/", usb)

    def test_qui_regarde(self):
        """profils-box-20261224 : touche F7 (keymap à part, profil maître) et entrée en tête du menu d'alimentation, une seule fois."""
        km = os.path.join(self.w, "arbre/storage/.kodi/userdata/keymaps/zz-qui-regarde.xml")
        self.assertEqual(ET.parse(km).getroot().findtext("./global/keyboard/f7"), "RunScript(service.qui.regarde)")
        for p in ("home", "enfants"):
            mf = os.path.join(self.w, "arbre/storage/.kodi/userdata/profiles", p,
                              "addon_data/script.skinvariables/nodes/skin.arctic.fuse.3/skinvariables-shortcut-powermenu.json")
            menu = json.load(open(mf, encoding="utf-8"))
            self.assertEqual(menu[0]["path"], "RunScript(service.qui.regarde)", p)
            self.assertEqual(sum(1 for x in menu if x.get("path") == "RunScript(service.qui.regarde)"), 1, p)
        liste = open(os.path.join(KITBOX, "manifeste", "addons-maison.txt"), encoding="utf-8").read()
        self.assertIn("service.qui.regarde|service.qui.regarde", liste)

    def test_qui_regarde_desactive(self):
        """kit-suite-20261224 : QUI_REGARDE=non dans box.env (KB_SANS=QUI_REGARDE) : ni touche F7, ni entrée de menu, ni add-on, ni patch d'en-tête."""
        k = [sys.executable, "-I", os.path.join(KITBOX, "outils", "kit_box.py")]
        arbre = os.path.join(self.w, "arbre-sans-qui")
        r = subprocess.run(k + ["generer", os.path.join(self.w, "conf.json"), arbre], capture_output=True, text=True,
                           env=dict(os.environ, KB_SANS="QUI_REGARDE"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(arbre, "storage/.kodi/userdata/keymaps/zz-qui-regarde.xml")))
        for p in ("home", "enfants"):
            mf = os.path.join(arbre, "storage/.kodi/userdata/profiles", p,
                              "addon_data/script.skinvariables/nodes/skin.arctic.fuse.3/skinvariables-shortcut-powermenu.json")
            if os.path.isfile(mf):
                self.assertNotIn("service.qui.regarde", open(mf, encoding="utf-8").read(), p)
        ch = [e for e in kb.lire_chaine(os.path.join(KITBOX, "manifeste", "chaine-skin.txt")) if e["opt"]]
        self.assertEqual([(e["nom"], e["opt"]) for e in ch], [("qui-regarde-entete", "QUI_REGARDE")])
        liste = open(os.path.join(KITBOX, "manifeste", "addons-maison.txt"), encoding="utf-8").read()
        self.assertIn("service.qui.regarde|service.qui.regarde|opt:QUI_REGARDE", liste)
        os.environ["KB_SANS"] = "QUI_REGARDE"
        try:
            self.assertFalse(kb.option_active("QUI_REGARDE"))
        finally:
            del os.environ["KB_SANS"]
        self.assertTrue(kb.option_active("QUI_REGARDE"))

    def test_aucune_trace_de_la_maison(self):
        """Ni adresse du réseau de la maison, ni nom du Wi-Fi, ni identifiant du serveur web de la référence dans ce qui est généré
        (hors le nom interne du profil principal des add-ons maison et des scripts, connu et documenté : INVENTAIRE § 8).
        Motifs : « 10.0.0. » + motifs privés de manifeste/motifs-prives.txt (dépôt d'origine seulement : non publié)."""
        import re
        motifs = [re.compile(r"10\.0\.0\.")] + [re.compile(m, re.I) for m, admis in kb.lire_motifs_prives() if not admis]
        for d, _, fs in os.walk(os.path.join(self.w, "arbre")):
            for f in fs:
                p = os.path.join(d, f)
                if os.path.islink(p):
                    continue
                t = open(p, encoding="utf-8", errors="replace").read()
                for motif in motifs:
                    self.assertIsNone(motif.search(t), (p, motif.pattern))

    def test_aligner(self):
        a = os.path.join(self.w, "al/a")
        b = os.path.join(self.w, "al/b")
        os.makedirs(a); os.makedirs(b)
        open(os.path.join(a, "g.xml"), "w").write('<settings version="2"><setting id="y">2</setting><setting id="x">1</setting></settings>')
        open(os.path.join(b, "g.xml"), "w").write('<?xml version="1.0" encoding="UTF-8"?>\n<settings version="2">\n  <setting id="x" default="true">1</setting>\n  <setting id="y">2</setting>\n</settings>\n')
        open(os.path.join(a, "h.xml"), "w").write('<a><b>1</b></a>')
        open(os.path.join(b, "h.xml"), "w").write('<a><b>2</b></a>')
        kb.cmd_aligner(a, b)
        self.assertEqual(open(os.path.join(a, "g.xml")).read(), open(os.path.join(b, "g.xml")).read())   # équivalent : octets de la box
        self.assertEqual(open(os.path.join(a, "h.xml")).read(), "<a><b>1</b></a>")                          # différent : version du kit


class Modeles(unittest.TestCase):
    def test_modeles_sans_trace(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(KITBOX, "outils", "kit_box.py"), "scanner", os.path.join(KITBOX, "modeles")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_modeles_sans_secret(self):
        for d, _, fs in os.walk(os.path.join(KITBOX, "modeles", "profils")):
            for f in fs:
                if f.endswith(".xml"):
                    for s in ET.parse(os.path.join(d, f)).getroot().iter("setting"):
                        if kb.CLES_SECRETES.search(s.get("id") or ""):
                            self.assertEqual((s.text or "").strip(), "", (f, s.get("id")))

    def test_verrou_complet(self):
        lock = kb.lire_lock(os.path.join(KITBOX, "manifeste", "addons-tiers.lock"))
        ids = {e["id"] for e in lock}
        for x in ("skin.arctic.fuse.3", "plugin.video.themoviedb.helper", "script.skinvariables", "service.upnext", "screensaver.arctic.mirage"):
            self.assertIn(x, ids)
        for e in lock:
            self.assertRegex(e["empreinte"], r"^[0-9a-f]{64}$")
            self.assertTrue(e["url"].startswith("https://"), e["id"])
        self.assertEqual(next(e for e in lock if e["id"] == "skin.arctic.fuse.3")["version"], "3.7.5")


class AdressesMaison10(unittest.TestCase):
    """Audit H6 (23/12/2026) : maison en 10.0.0.x, adresses qui tombent sur les valeurs de référence (serveur .10, secours .21)."""
    def test_une_passe(self):
        t = 'srv="10.0.0.10" alt=10.0.0.10 sec="10.0.0.21" sec2=10.0.0.21 autre=10.0.0.100 x=110.0.0.10'
        out, n = kb.remplacer_references(t, "10.0.0.21", "10.0.0.10")   # serveur et secours ÉCHANGÉS : piège de l'enchaînement
        self.assertEqual(out, 'srv="10.0.0.21" alt=10.0.0.21 sec="10.0.0.10" sec2=10.0.0.10 autre=10.0.0.100 x=110.0.0.10')
        self.assertEqual(n, 4)
        out, _ = kb.remplacer_references("a=10.0.0.21", "10.0.0.50")
        self.assertEqual(out, "a=192.0.2.21")   # pas de box de secours : adresse jamais joignable, pas un appareil de la maison

    def test_preparer_addons_reseau_10(self):
        with tempfile.TemporaryDirectory() as d:
            kit = os.path.join(d, "kit"); a = os.path.join(kit, "plugin.essai")
            os.makedirs(os.path.join(a, "resources"))
            open(os.path.join(a, "addon.xml"), "w").write('<?xml version="1.0"?><addon id="plugin.essai" version="1.0.0" name="e" provider-name="e"></addon>')
            open(os.path.join(a, "resources", "settings.xml"), "w").write("<default>http://10.0.0.10:8480</default><default>10.0.0.21</default>")
            liste = os.path.join(d, "liste.txt"); open(liste, "w").write("plugin.essai|plugin.essai\n")
            sortie = os.path.join(d, "sortie")
            kb.cmd_maison_preparer(kit, liste, sortie, "10.0.0.21", "10.0.0.10")
            self.assertEqual(open(os.path.join(sortie, "plugin.essai", "resources", "settings.xml")).read(),
                             "<default>http://10.0.0.21:8480</default><default>10.0.0.10</default>")
            kb.cmd_maison_preparer(kit, liste, sortie)   # copie déjà posée par le kit serveur : aucun remplacement
            self.assertEqual(open(os.path.join(sortie, "plugin.essai", "resources", "settings.xml")).read(),
                             "<default>http://10.0.0.10:8480</default><default>10.0.0.21</default>")


if __name__ == "__main__":
    unittest.main(verbosity=2)
