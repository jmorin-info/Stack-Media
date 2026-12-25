#!/usr/bin/env python3
"""Essais hors ligne du chantier kit-suite-20261224 (profils du foyer, profil de décodage de la chaîne son, unités de la semaine, ntfy).

  python3 -I tests/test-kit-suite.py            essais sur les fichiers du dépôt (dernier commit) et sur des sources factices
  python3 -I tests/test-kit-suite.py SOURCE     idem, plus les adaptations jouées sur la copie publique SOURCE (dossier de publier-github.sh)

Aucun accès réseau, aucune requête vers la page, la box ni la TV ; rien n'est écrit hors d'un dossier temporaire.
"""
import ast, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, unittest

ICI = os.path.dirname(os.path.abspath(__file__))
SERVEUR = os.path.dirname(ICI)
DEPOT = os.path.dirname(os.path.dirname(SERVEUR))
spec = importlib.util.spec_from_file_location("kit", os.path.join(SERVEUR, "kit.py"))
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)
SOURCE_PUBLIQUE = sys.argv.pop(1) if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]) else None

MAISON = dict(reseau_local="192.168.1.0/24", nom_public="192.168.1.20", serveur_ip="192.168.1.20", box_ip="192.168.1.50", box_ip_secours="",
              tv_ip="", passerelle="192.168.1.1", iface="eth0", fuseau="Europe/Paris", reseau_docker="172.31.90.0/24", media_uid=985, media_gid=966,
              kit=SERVEUR, etat="/var/lib/media-kit")


def regler(**k):
    kit.P = dict(MAISON, **k)


def depot(rel):
    """Contenu du fichier au dernier commit (ce que publie publier-github.sh), sinon le fichier du dossier."""
    r = subprocess.run(["git", "-C", DEPOT, "show", "HEAD:" + rel], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else open(os.path.join(DEPOT, rel), encoding="utf-8").read()


def principal_depot():
    """Identifiant du profil principal dans le dépôt (PROTEGES de foyer.py) : le prénom du titulaire dans le dépôt d'origine,
    « parent » dans la copie publique (publier-github.sh le remplace)."""
    return re.search(r'^PROTEGES = \("([a-z][a-z0-9-]*)",\)', depot("config/demandes/app/foyer.py"), re.M).group(1)


def public(texte):
    """Ce que fait publier-github.sh au prénom du titulaire : identifiant du profil principal -> parent (trois casses)."""
    p = principal_depot()
    for de, vers in ((p, "parent"), (p.capitalize(), "Parent"), (p.upper(), "PARENT")):
        texte = re.sub(r"\b%s\b" % re.escape(de), vers, texte)
    return texte


def socle(texte):
    m = re.search(r"^SOCLE = (\[.*?\])", texte, re.M | re.S)
    return ast.literal_eval(m.group(1).replace("False", "False").replace("True", "True"))


class Foyer(unittest.TestCase):
    def setUp(self):
        regler(foyer_adultes="Élodie, Sam ,Jean-Marc")

    def test_socle_depot_et_public(self):
        for nom, src, principal in (("dépôt", depot("config/demandes/app/foyer.py"), principal_depot()),
                                    ("public", public(depot("config/demandes/app/foyer.py")), "parent")):
            out = kit.adapter("config/demandes/app/foyer.py", src)
            ast.parse(out)
            s = socle(out)
            self.assertEqual([p["nom"] for p in s], ["Élodie", "Sam", "Jean-Marc", "Enfants"], nom)
            self.assertEqual([p["id"] for p in s], [principal, "sam", "jean-marc", "enfants"], nom)
            self.assertEqual([p["enfant"] for p in s], [False, False, False, True], nom)
            self.assertTrue(all(p["couleur"] in kit.COULEURS_FOYER for p in s), nom)
            self.assertEqual(len({p["couleur"] for p in s}), 4, nom)
            self.assertIn('PROTEGES = ("%s",)' % principal, out, nom)

    def test_defaut_un_parent(self):
        regler(foyer_adultes="")
        s = socle(kit.adapter("config/demandes/app/foyer.py", public(depot("config/demandes/app/foyer.py"))))
        self.assertEqual([(p["id"], p["nom"]) for p in s], [("parent", "Parent"), ("enfants", "Enfants")])

    def test_collision_identifiants(self):
        regler(foyer_adultes="Parent,Enfants,Léa,Lea")
        s = kit.profils_foyer("parent")
        ids = [p["id"] for p in s]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[0], "parent")
        self.assertTrue(all(re.match(r"^[a-z][a-z0-9-]{1,23}$", i) for i in ids), ids)

    def test_profils_js(self):
        src = public(depot("config/demandes/app/profils.js"))
        out = kit.adapter("config/demandes/app/profils.js", src)
        d = re.search(r"const DEF=(\[.*?\]);", out, re.S).group(1)
        self.assertIn('id:"parent",nom:"Élodie"', d)
        self.assertIn('supprimable:false', d.split("},{")[0])
        self.assertEqual(re.findall(r'nom:"([^"]*)"', d), ["Élodie", "Sam", "Jean-Marc", "Enfants"])   # aucun autre prénom
        self.assertEqual(out.count("const DEF=["), 1)
        if shutil.which("node"):
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
                f.write(out)
            r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
            os.unlink(f.name)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_structure_changee_refusee(self):
        with self.assertRaises(RuntimeError):
            kit.adapter("config/demandes/app/foyer.py", "PROFILS = []\nPROTEGES = ('x',)\n")
        with self.assertRaises(RuntimeError):
            kit.adapter("config/demandes/app/profils.js", "const AUTRE=[];")

    def test_bilan_profils(self):
        out = kit.adapter("scripts/bilan-profils.py", public(depot("scripts/bilan-profils.py")))
        ast.parse(out)
        self.assertRegex(out, r'(?m)^SAUVEGARDE = "/var/lib/media-kit/sauvegardes/bilan-profils"')
        self.assertRegex(out, r'(?m)^COMPTE_SCRIPTS = "media"')
        self.assertRegex(out, r'(?m)^ADMIN = "parent"')

    def test_reattribuer(self):
        out = kit.adapter("scripts/profils-reattribuer.py", public(depot("scripts/profils-reattribuer.py")))
        ast.parse(out)
        self.assertIn('A.add_argument("--sauvegardes", default="/var/lib/media-kit/sauvegardes/profils")', out)
        self.assertIn('A.add_argument("--de", default="parent")', out)

    def test_sujets_ntfy(self):
        with tempfile.TemporaryDirectory() as t:
            kit.PILE = t
            os.makedirs(t + "/config/demandes/app")
            open(t + "/config/demandes/app/foyer.py", "w").write(kit.adapter("config/demandes/app/foyer.py", public(depot("config/demandes/app/foyer.py"))))
            self.assertEqual(kit.sujets_profils(), ["media-parent", "media-sam", "media-jean-marc"])
            os.makedirs(t + "/config/demandes/data/profils")
            json.dump({"profils": [{"id": "parent"}, {"id": "mamie", "enfant": False}, {"id": "lou", "enfant": True}, {"id": "../x"}]},
                      open(t + "/config/demandes/data/profils/profils.json", "w"))
            self.assertEqual(kit.sujets_profils(), ["media-parent", "media-sam", "media-jean-marc", "media-mamie"])
            # droits ntfy : chaque sujet du foyer en écriture pour les scripts, en lecture pour le téléphone (faux ntfy, rien d'exécuté)
            os.makedirs(t + "/secrets")
            open(t + "/secrets/apps.env", "w").write("NTFY_TOPIC=media\nNTFY_USER=media\nNTFY_PASSWORD=x\nNTFY_TEL_USER=telephone\nNTFY_TEL_PASSWORD=y\nNTFY_TOKEN=tk_abc\n")
            kit.SECRETS = t + "/secrets"
            appels = []

            class R:
                returncode, stdout, stderr = 0, "user media (role: user)\nuser telephone (role: user)\ntk_abc", ""

            vrai = kit.ntfy_cli
            kit.ntfy_cli = lambda *a, **k: (appels.append(a), R())[1]
            try:
                kit.cmd_ntfy()
            finally:
                kit.ntfy_cli = vrai
            acces = {a[1:] for a in appels if a[0] == "access"}
            for s in ("media", "media-nuit", "media-parent", "media-sam", "media-jean-marc", "media-mamie"):
                self.assertIn(("media", s, "rw"), acces)
                self.assertIn(("telephone", s, "ro"), acces)
            self.assertFalse(any("lou" in s for _, s, _ in acces))


class Chaine(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.src, self.pile = self.t + "/src", self.t + "/pile"
        os.makedirs(self.src + "/config/home-cinema"); os.makedirs(self.pile); os.makedirs(self.t + "/etat")
        open(self.src + "/" + kit.CHAINE, "w").write(depot(kit.CHAINE))   # profil de la maison d'origine
        open(self.t + "/liste", "w").write(kit.CHAINE + "\n")
        kit.PILE = self.pile

    def tearDown(self):
        shutil.rmtree(self.t)

    def poser(self, **k):
        regler(etat=self.t + "/etat", **k)
        kit.cmd_poser(self.src, self.t + "/liste")
        return json.load(open(self.pile + "/" + kit.CHAINE, encoding="utf-8"))

    def verifier_profil(self, chemin):
        sp = importlib.util.spec_from_file_location("hc", os.path.join(DEPOT, "scripts", "home-cinema-releve.py"))
        hc = importlib.util.module_from_spec(sp); sp.loader.exec_module(hc)
        return hc.verifier_profil(chemin)

    def test_modele_neutre_puis_garde(self):
        d = self.poser()
        self.assertEqual(d["chaine"], {"lecteur": "", "tv": "", "barre": ""})
        texte = json.dumps(d)
        for prive in ("OLED77", "Q930B", "LG ", "plan/home-cinema"):
            self.assertNotIn(prive, texte)
        self.assertEqual(self.verifier_profil(self.pile + "/" + kit.CHAINE)[0], [])
        # la maison complète son fichier : une nouvelle pose ne le remplace pas
        d["formats"]["ddp"]["vu_afficheur"] = True
        json.dump(d, open(self.pile + "/" + kit.CHAINE, "w"))
        d2 = self.poser()
        self.assertIs(d2["formats"]["ddp"]["vu_afficheur"], True)
        # cases vides renseignées plus tard dans maison.env : seules ces cases sont remplies
        d3 = self.poser(chaine_tv="Téléviseur X", chaine_lecteur="")
        self.assertEqual(d3["chaine"]["tv"], "Téléviseur X")
        self.assertIs(d3["formats"]["ddp"]["vu_afficheur"], True)
        d4 = self.poser(chaine_tv="Autre")
        self.assertEqual(d4["chaine"]["tv"], "Téléviseur X")

    def test_exemple_q990c_pi(self):
        d = self.poser(chaine_lecteur="Ugoos AM6B+ (CoreELEC)", chaine_barre="Samsung HW-Q990C", chaine_tv="")
        self.assertEqual(d["chaine"]["barre"], "Samsung HW-Q990C")
        self.assertIs(d["formats"]["truehd_atmos"]["barre_decode"], True)
        self.assertIs(d["formats"]["dtsx"]["barre_decode"], True)
        self.assertEqual({f["tv_relaie"] for f in d["formats"].values()}, {"a_verifier"})
        self.assertEqual(self.verifier_profil(self.pile + "/" + kit.CHAINE)[0], [])

    def test_barre_declaree_apres_coup(self):
        self.poser()
        d = self.poser(chaine_barre="HW-Q990C")
        self.assertIs(d["formats"]["dtshd_ma"]["barre_decode"], True)

    def test_modeles_valides(self):
        for f in ("chaine-decodage.modele.json", "chaine-decodage.exemple-hw-q990c.json"):
            self.assertEqual(self.verifier_profil(os.path.join(SERVEUR, "modeles", f))[0], [], f)


class Unites(unittest.TestCase):
    INSTALLATEUR = {"media-stack.service", "media.slice"}   # posées par installer.sh lui-même

    def connues(self):
        k = set(kit.ESSENTIEL) | set(kit.COMPLET) | set(kit.PROPRES_STATION) | self.INSTALLATEUR
        k |= {u.rsplit(".", 1)[0] + ".service" for u in k if u.endswith((".timer", ".path"))}
        return k

    def test_chaque_unite_du_depot_classee(self):
        suivies = subprocess.run(["git", "-C", DEPOT, "ls-files", "scripts"], capture_output=True, text=True).stdout.split()
        unites = {os.path.basename(f) for f in suivies if re.match(r"^scripts/media[-.][^/]*\.(service|timer|path|slice)$", f)}
        self.assertTrue(unites)
        # unités rangées dans un sous-dossier (scripts/sorties/, scripts/sante-fichiers/unites/…) : le kit ne les pose pas, elles doivent être classées
        rangees = {os.path.basename(f) for f in suivies if re.match(r"^scripts/.+/media[-.][^/]*\.(service|timer|path|slice)$", f)
                   and not f.startswith("scripts/archives/")}   # archives : unités échues, jamais publiées
        oubliees = sorted((unites | rangees) - self.connues())
        self.assertEqual(oubliees, [], "unités du dépôt ni posées par le kit ni marquées « propres à la station » (kit.py PROPRES_STATION)")
        for u in kit.COMPLET:
            self.assertIn(u, unites, "COMPLET cite une unité absente du dépôt")
        self.assertFalse(set(kit.COMPLET) & set(kit.PROPRES_STATION))

    def test_unites_posees_sur_cette_station(self):
        if not os.path.isfile("/etc/systemd/system/media-stack.service") or not os.path.isdir(os.path.join(DEPOT, "plan")):
            self.skipTest("pas la station d'origine")
        posees = {f for f in os.listdir("/etc/systemd/system") if re.match(r"^media[-.].*\.(service|timer|path|slice)$", f)}
        self.assertEqual(sorted(posees - self.connues()), [])

    def test_home_cinema_avec_box(self):
        regler(minuteries="complet", profil="complet", disque_local="non", tv_lg="non")
        kit.services_actifs = lambda: set()
        self.assertIn("media-home-cinema.timer", kit.voulues())
        regler(minuteries="complet", profil="complet", disque_local="non", tv_lg="non", box_ip="")
        self.assertNotIn("media-home-cinema.timer", kit.voulues())

    def test_uid_home_cinema(self):
        regler(media_uid=1001, media_gid=1002)
        out = kit.adapter("scripts/home-cinema-releve.py", depot("scripts/home-cinema-releve.py"))
        self.assertIn("MEDIA_UID, MEDIA_GID = 1001, 1002", out)


@unittest.skipUnless(SOURCE_PUBLIQUE, "copie publique non fournie")
class CopiePublique(unittest.TestCase):
    def test_adaptations_sur_la_copie(self):
        regler(foyer_adultes="Alex,Sam")
        for rel in kit.ADAPTATIONS_MAISON:
            out = kit.adapter(rel, open(os.path.join(SOURCE_PUBLIQUE, rel), encoding="utf-8").read())
            if rel.endswith(".py"):
                ast.parse(out)
        s = socle(kit.adapter("config/demandes/app/foyer.py", open(os.path.join(SOURCE_PUBLIQUE, "config/demandes/app/foyer.py"), encoding="utf-8").read()))
        self.assertEqual([(p["id"], p["nom"]) for p in s], [("parent", "Alex"), ("sam", "Sam"), ("enfants", "Enfants")])
        for f in ("chaine-decodage.modele.json", "chaine-decodage.exemple-hw-q990c.json"):
            self.assertTrue(os.path.isfile(os.path.join(SOURCE_PUBLIQUE, "installation/serveur/modeles", f)), f)


if __name__ == "__main__":
    unittest.main(verbosity=1, warnings="ignore")
