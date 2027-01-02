#!/usr/bin/env python3
"""Essais hors ligne du lot controle-sante (v102) : historique des changements d'état, incidents, note de santé, derive-config.py.
Données fabriquées dans un dossier temporaire ; aucun service, aucun docker. Code 0 si tout passe, 1 sinon."""
import importlib.util, json, os, subprocess, sys, tempfile, shutil

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="controle-sante-test-")
os.environ["BILAN_SANTE_DOSSIER"] = TMP + "/b"
ECHECS, N = [], [0]


def verifier(nom, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom)
    if not cond:
        ECHECS.append(nom)


def charger(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, SCRIPTS + "/" + fichier)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


bs, dc = charger("bilan_sante", "bilan-sante.py"), charger("derive_config", "derive-config.py")
M = 1_800_000_000
L = lambda i, e, r=M: bs.ligne(i, "Titre " + i, e, "phrase " + i, r)

# --- historique
F = TMP + "/etats.jsonl"
verifier("premier passage tout vert : rien d'écrit", bs.enregistrer_etats(F, [L("a", "vert"), L("b", "vert")], M) == [] and not os.path.exists(F))
n = bs.enregistrer_etats(F, [L("a", "orange"), L("b", "vert")], M + 900)
verifier("vert -> orange : un changement noté", [(c["id"], c["de"], c["vers"]) for c in n] == [("a", None, "orange")])
verifier("même état au passage suivant : rien de plus", bs.enregistrer_etats(F, [L("a", "orange"), L("b", "vert")], M + 1800) == [] and len(open(F).readlines()) == 1)
bs.enregistrer_etats(F, [L("a", "rouge"), L("b", "vert")], M + 2700)
bs.enregistrer_etats(F, [L("a", "vert"), L("b", "vert")], M + 2700 + 3600)
inc = bs.incidents(bs.lire_jsonl(F), M + 2700 + 3600 + 60)
verifier("incident : un seul, au pire état, durée et retour à la normale",
         len(inc) == 1 and inc[0]["pire"] == "rouge" and inc[0]["duree_s"] == 2700 + 3600 - 900 and inc[0]["fin"] == M + 6300)
verifier("incident en cours : fin vide, durée jusqu'à maintenant",
         bs.incidents([{"t": M, "id": "z", "titre": "Z", "de": None, "vers": "orange"}], M + 600)[0]["fin"] is None)
verifier("texte : durée et retour à la normale affichés", "retour à la normale" in "\n".join(bs.texte_incidents(inc, M + 7000)))
with open(F, "a") as f:
    f.write('{"t": 1800009999, "id": "c", "vers": "oran')
n = bs.enregistrer_etats(F, [L("c", "rouge")], M + 20000)
lus = bs.lire_jsonl(F)
verifier("ligne tronquée : ignorée, l'ajout suivant reste lisible", [c["id"] for c in n] == ["c"] and lus[-1]["id"] == "c" and open(F).read().endswith("\n"))
vieux = TMP + "/vieux.jsonl"
open(vieux, "w").write(json.dumps({"t": M - 100 * 86400, "id": "x", "titre": "X", "de": "vert", "vers": "vert"}) + "\n" +
                       json.dumps({"t": M - 95 * 86400, "id": "y", "titre": "Y", "de": "vert", "vers": "orange"}) + "\n")
bs.enregistrer_etats(vieux, [L("y", "orange")], M)
verifier("plus de 90 jours : retiré, sauf incident encore en cours", [e["id"] for e in bs.lire_jsonl(vieux)] == ["y"])

# --- note
verifier("tout vert et frais : 100", bs.notes([L("a", "vert"), L("b", "vert")], M)["globale"] == 100)
for nom, r in (("absent (0)", 0), ("None", None), ("NaN", float("nan")), ("futur", M + 99999)):
    verifier("relevé %s : jamais 100" % nom, bs.notes([L("a", "vert", r)], M)["composants"]["a"] < 100)
verifier("relevé de 2 jours : au plus 80", bs.notes([L("a", "vert", M - 2 * 86400)], M)["composants"]["a"] == 80)
verifier("relevé de 10 jours : au plus 50", bs.notes([L("a", "vert", M - 10 * 86400)], M)["composants"]["a"] == 50)
n = bs.notes([L("v%d" % i, "vert") for i in range(20)] + [L("r", "rouge")], M)
verifier("un rouge parmi 21 lignes : globale plafonnée à 40, raison donnée", n["globale"] == 40 and any("plafonnée" in r for r in n["raisons"]))
verifier("orange : 60, raison affichée", bs.notes([L("o", "orange")], M)["composants"]["o"] == 60 and bs.notes([L("o", "orange")], M)["raisons"])
verifier("aucune ligne : non mesuré", bs.notes([], M)["globale"] is None)
verifier("texte du bilan : note affichée", "Note de santé : 100/100" in bs.texte([L("a", "vert")], M))

# --- derive-config
ETC, DEP, PILE = TMP + "/etc", TMP + "/depot", TMP + "/pile"
for d in (ETC + "/media-a.service.d", DEP + "/scripts/sous", DEP + "/scripts/media-a.service.d", PILE):
    os.makedirs(d)
ecr = lambda p, t: open(p, "w").write(t)
ecr(ETC + "/media-a.service", "A"); ecr(DEP + "/scripts/media-a.service", "A")
ecr(ETC + "/media-b.timer", "B-posé"); ecr(DEP + "/scripts/sous/media-b.timer", "B-dépôt")
ecr(ETC + "/media-c.service", "C")
ecr(ETC + "/media-a.service.d/x.conf", "X"); ecr(DEP + "/scripts/media-a.service.d/x.conf", "X")
ecr(ETC + "/media-a.service.d/y.conf", "Y")
ecr(ETC + "/autre.service", "hors périmètre")
e = dc.comparer_unites(dc.unites_posees(ETC), dc.unites_depot(DEP), {("unite", "media-c.service"): "motif essai"})
obj = {x["objet"]: x for x in e}
verifier("unités : identique = pas d'écart, contenu différent signalé", "media-a.service" not in obj and "media-b.timer" in obj)
verifier("unités : absente du dépôt signalée, exception connue motivée", obj["media-c.service"]["connu"] == "motif essai")
verifier("drop-in absent du dépôt signalé, identique ignoré", "media-a.service.d/y.conf" in obj and "media-a.service.d/x.conf" not in obj)
verifier("hors périmètre (pas media-*) ignoré", "autre.service" not in obj)
verifier("constaté / attendu renseignés", all(x["constate"] and x["attendu"] for x in e))

compose = {"name": "media", "services": {
    "r": {"container_name": "media-r", "image": "img/r:1", "ports": ["${LAN_IP}:80:80", "127.0.0.1:81:80"], "environment": {"CLE": "secretvaleur"},
          "volumes": ["./conf:/config", {"type": "bind", "source": "${LIB}", "target": "/data"}]},
    "s": {"container_name": "media-s", "image": "img/s:1"}}}
att, non = dc.attendus(compose, {"LAN_IP": "10.1.1.1", "LIB": "/pool"}, "/p")
S = {"image": "img/s:1", "ports": set(), "binds": set(), "volumes": set()}


def reel(**k):
    base = {"image": "img/r:1", "ports": {"10.1.1.1:80->80/tcp", "127.0.0.1:81->80/tcp"}, "binds": {("/p/conf", "/config"), ("/pool", "/data")}, "volumes": set()}
    base.update(k)
    return base


verifier("conteneurs conformes : aucun écart", dc.comparer_conteneurs(att, {"media-r": reel(), "media-s": S}) == [])
e = dc.comparer_conteneurs(att, {"media-r": reel(image="img/r:2", ports={"0.0.0.0:80->80/tcp"}, binds={("/p/conf", "/config"), ("/x", "/autre")})})
o = [x["objet"] for x in e]
verifier("image, ports et montages en écart + conteneur absent", "media-r : image" in o and "media-r : ports" in o and "media-r : montages" in o and "media-s" in o)
verifier("conteneur inconnu du compose signalé", any(x["objet"] == "media-z" for x in dc.comparer_conteneurs(att, {"media-z": reel()})))
verifier("secret de compose (/run/secrets) non compté en trop",
         not dc.comparer_conteneurs(att, {"media-r": reel(binds={("/p/conf", "/config"), ("/pool", "/data"), ("/s", "/run/secrets/k")}), "media-s": S}))
_, non = dc.attendus({"services": {"q": {"container_name": "media-q", "image": "i", "ports": ["${INCONNU}:1:1"]}}}, {}, "/p")
verifier("variable non résolue : non mesuré, pas conforme", non)
j = {"Name": "/media-r", "Config": {"Image": "img/r:1", "Env": ["CLE=secretvaleur"]}, "HostConfig": {"PortBindings": {"80/tcp": [{"HostIp": "", "HostPort": "80"}]}}, "Mounts": []}
verifier("inspect : la valeur d'environnement n'est jamais extraite", "secretvaleur" not in json.dumps(dc.constate_conteneur(j), default=sorted))

# fichiers suivis : petit dépôt git fabriqué
g = lambda *a: subprocess.run(("git", "-C", PILE) + a, capture_output=True, check=True)
g("init", "-q"); ecr(PILE + "/a.txt", "1"); ecr(PILE + "/b.txt", "1"); g("add", "."); g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
verifier("arbre propre : aucun fichier modifié", dc.fichiers_modifies(PILE) == [])
os.utime(PILE + "/b.txt", (1, 1))
verifier("simple changement de date : pas un écart", dc.fichiers_modifies(PILE) == [])
ecr(PILE + "/a.txt", "2"); ecr(PILE + "/nouveau.txt", "?")
m = dc.fichiers_modifies(PILE)
verifier("fichier suivi modifié signalé, fichier non suivi ignoré", [x["objet"] for x in m] == ["a.txt"])
r = dc.controler(pile=PILE, depot=DEP, etc=ETC, conteneurs={}, modifies=m)
verifier("controler : écarts + non mesuré (pas de compose.yaml) jamais conforme", r["ecarts"] and r["non_mesures"])
li = dc.ligne_bilan({"ecarts": [], "non_mesures": [], "comptes": {}}, bs.ligne, M)
verifier("ligne bilan : aucun écart et tout mesuré = vert", li["etat"] == "vert" and li["id"] == "derive")
verifier("ligne bilan : écart inconnu = orange", dc.ligne_bilan(r, bs.ligne, M)["etat"] == "orange")
verifier("ligne bilan : écart connu seul = vert", dc.ligne_bilan({"ecarts": [dc.ecart("fichier", "f", "m", "a", "motif")], "non_mesures": [], "comptes": {}}, bs.ligne, M)["etat"] == "vert")
verifier("ligne bilan : mesure impossible = orange", dc.ligne_bilan({"ecarts": [], "non_mesures": ["docker injoignable"], "comptes": {}}, bs.ligne, M)["etat"] == "orange")

# --- ajouts de la revue : quarantaine, mises à jour en attente, rappel hebdomadaire
H = 3600
retour = {"etat": "ok", "depuis": M - 2 * H}
q = bs.juger_trident(True, 2e12, 4e12, retour, True, True, {}, None, M, posee=M - 10 * H)
verifier("quarantaine, disque revenu depuis 2 h : orange, âge en clair", q["etat"] == "orange" and "10 h" in q["phrase"] and "Trident" in q["phrase"])
q = bs.juger_trident(True, 2e12, 4e12, {"etat": "ok", "depuis": M - 7 * H}, True, True, {}, None, M, posee=M - 9 * H)
verifier("quarantaine, disque revenu depuis 7 h (seuil 6 h) : rouge", q["etat"] == "rouge")
bs.QUARANTAINE_ROUGE_S = 12 * H
verifier("seuil réglable : 12 h -> encore orange à 7 h", bs.juger_trident(True, 2e12, 4e12, {"etat": "ok", "depuis": M - 7 * H}, True, True, {}, None, M, posee=M - 9 * H)["etat"] == "orange")
bs.QUARANTAINE_ROUGE_S = 6 * H
verifier("quarantaine + incident en cours : rouge comme avant", bs.juger_trident(True, 2e12, 4e12, {"etat": "incident"}, True, True, {}, None, M)["etat"] == "rouge")
verifier("quarantaine sans état de veille : rouge (non mesuré, prudent)", bs.juger_trident(True, 2e12, 4e12, None, True, True, {}, None, M)["etat"] == "rouge")
verifier("quarantaine du pool : même règle", bs.juger_pool(True, 2e12, 4e12, retour, True, {}, M, posee=M - 3 * H)["etat"] == "orange")
verifier("sans quarantaine : inchangé (vert)", bs.juger_trident(True, 2e12, 4e12, {"etat": "ok", "depuis": M - H, "vu": M}, False, True, {}, None, M)["etat"] == "vert")

verifier("mises à jour : 2 en attente, phrase avec le nombre, verdict intact", (lambda l: l["etat"] == "vert" and "2 mises à jour attendent ton accord" in l["phrase"])(bs.juger_maj_images([("a", "1"), ("b", "2")], M - H, M)))
verifier("mises à jour : aucune en attente", "Aucune" in bs.juger_maj_images([], M - H, M)["phrase"])
verifier("mises à jour : relevé absent / vieux = orange non mesuré", bs.juger_maj_images(None, None, M)["etat"] == "orange" and bs.juger_maj_images([], M - 5 * 86400, M)["etat"] == "orange")
dossier_mi = TMP + "/mi"
os.makedirs(dossier_mi)
bs.MAJ_IMAGES = dossier_mi
verifier("mises à jour : dossier vide = non mesuré", bs.sonde_maj_images(M)["etat"] == "orange")
ecr_ = lambda f, d: open(dossier_mi + "/" + f, "w").write(json.dumps(d))
ecr_("candidats.json", {"radarr": {"quand": M - 60, "correctifs": [], "majeure": {"version": "9", "empreinte": "e", "notes": "n", "dit": "d"}}})
ecr_("etat.json", {"accords": {"radarr": {"version": "9"}}})
verifier("mises à jour : version déjà accordée non comptée", "Aucune" in bs.sonde_maj_images(M)["phrase"])
ecr_("etat.json", {"accords": {}})
verifier("mises à jour : lecture réelle des deux fichiers (1 en attente)", "1 mise à jour attend ton accord" in bs.sonde_maj_images(M)["phrase"])

c = bs.juger_cle(False, False, True, M)
v = bs.juger_cle(True, False, True, M)
verifier("clé sans copie hors station : ligne orange affichée mais verdict inchangé", c["etat"] == "orange" and bs.resume([c, v])[0] == "vert" and bs.resume([c])[1] == "Tout va bien")
verifier("autre ligne orange : le verdict change toujours", bs.resume([c, L("o", "orange")])[0] == "orange")
verifier("clé sans copie : la note de la ligne reste plafonnée (60)", bs.notes([c], M)["composants"]["cle"] == 60)
dus, rp = bs.rappels_dus([c], {}, M)
verifier("rappel : dû au premier passage", [x["id"] for x in dus] == ["cle"])
envois = []
rp = bs.notifier_rappels(dus, rp, M, envoyer=lambda *a, **k: envois.append(a) or True)
verifier("rappel : envoyé une fois, date notée", len(envois) == 1 and rp["cle"] == M)
verifier("rappel : rien avant 7 jours", bs.rappels_dus([c], {"rappels": rp}, M + 6 * 86400)[0] == [] and len(bs.rappels_dus([c], {"rappels": rp}, M + 7 * 86400)[0]) == 1)
verifier("rappel : envoi raté = nouvel essai, ligne redevenue verte = oubliée",
         bs.notifier_rappels(dus, {}, M, envoyer=lambda *a, **k: False) == {} and bs.rappels_dus([v], {"rappels": rp}, M + 9 * 86400) == ([], {}))

# --- relecture : robustesse
import fcntl
# 1. main ne tombe pas sur un historique, des rappels ou un etat.json abîmés
bs.bilan = lambda *a, **k: [bs.ligne("a", "Titre a", "orange", "p", M)]
avant_e, avant_r = bs.enregistrer_etats, bs.rappels_dus
def _boum(*a, **k):
    raise OSError("essai")
bs.enregistrer_etats, bs.rappels_dus = _boum, _boum
os.makedirs(bs.DOSSIER, exist_ok=True)
open(bs.DOSSIER + "/etat.json", "w").write("[1, 2]")
code = bs.main(["--appliquer", "--sans-notification"])
e_ = bs.lire_json(bs.DOSSIER + "/etat.json")
verifier("main : historique et rappels en erreur + etat.json abîmé : le bilan se fait, etat.json réécrit", code == 0 and isinstance(e_, dict) and "rouges" in e_ and os.path.exists(bs.DOSSIER + "/www/bilan.json"))
bs.enregistrer_etats, bs.rappels_dus = avant_e, avant_r

# 2. ligne disparue
F2 = TMP + "/disparue.jsonl"
bs.enregistrer_etats(F2, [L("a", "rouge"), L("b", "vert")], M)
n = bs.enregistrer_etats(F2, [L("b", "vert")], M + 900)
verifier("ligne rouge disparue : « plus suivi » noté (pas vert)", [(c["id"], c["vers"]) for c in n] == [("a", "plus-suivi")])
i_ = bs.incidents(bs.lire_jsonl(F2), M + 1000)[0]
verifier("incident clos « plus suivi » : fin renseignée, annoncé comme pas une guérison", i_["fin"] == M + 900 and i_["plus_suivi"] and "pas une guérison" in "\n".join(bs.texte_incidents([i_], M + 1000)))
verifier("plus suivi : pas de nouvelle entrée aux passages suivants", bs.enregistrer_etats(F2, [L("b", "vert")], M + 1800) == [])
n = bs.enregistrer_etats(F2, [L("a", "vert"), L("b", "vert")], M + 2700)
verifier("la ligne revient verte : rien à noter", n == [])
F3 = TMP + "/plante.jsonl"
bs.enregistrer_etats(F3, [L("a", "orange")], M)
bs.enregistrer_etats(F3, [L("erreur-x", "orange")], M + 900)
verifier("sonde plantée (erreur-…) : aucune ligne close \"plus suivi\"", all(c["vers"] != "plus-suivi" for c in bs.lire_jsonl(F3)))
verifier("sonde plantée : incident toujours en cours", bs.incidents(bs.lire_jsonl(F3), M + 2000)[0]["fin"] is None)

# 3. horloge qui recule
F4 = TMP + "/horloge.jsonl"
open(F4, "w").write(json.dumps({"t": M + 5000, "id": "a", "titre": "A", "de": "vert", "vers": "orange"}) + "\n" +
                    json.dumps({"t": M, "id": "a", "titre": "A", "de": "orange", "vers": "rouge"}) + "\n")
verifier("horloge reculée : dernier état selon l'ordre du fichier", bs.derniers_etats(bs.entrees_valides(bs.lire_jsonl(F4)))["a"] == "rouge")
bs.enregistrer_etats(F4, [L("a", "rouge")], M + 100)
verifier("horloge reculée : aucune nouvelle entrée à chaque passage", len(open(F4).readlines()) == 2)

# 7. verrou
fv = open(TMP + "/verrou.jsonl.lock", "w")
fcntl.flock(fv, fcntl.LOCK_EX)
try:
    bs.enregistrer_etats(TMP + "/verrou.jsonl", [L("a", "rouge")], M, delai=0.3)
    occupe = False
except OSError:
    occupe = True
verifier("historique verrouillé par un autre passage : erreur rapide, rien d'écrit", occupe and not os.path.exists(TMP + "/verrou.jsonl"))
fv.close()

# 6. rappel : ligne absente d'un passage
c = bs.juger_cle(False, False, True, M)
verifier("rappel : ligne absente ce passage, horodatage gardé", bs.rappels_dus([], {"rappels": {"cle": M}}, M + 900)[1] == {"cle": M})
verifier("rappel : état etat.json illisible (texte) toléré", bs.rappels_dus([c], {"rappels": "x"}, M)[0] != [])

# 9. quarantaine : depuis le plus récent
q = bs.juger_trident(True, 2e12, 4e12, {"etat": "ok", "depuis": M - 10 * H}, True, True, {}, None, M, posee=M - 1 * H)
verifier("quarantaine posée il y a 1 h, disque revenu il y a 10 h : compté depuis le plus récent (orange)", q["etat"] == "orange")

# 4 et 5. derive-config
ecr(PILE + "/c.txt", "contenu assez long pour que git y voie un renommage\n" * 20)
g("add", "c.txt"); g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c")
g("mv", "c.txt", "d.txt")
verifier("git diff sans détection de renommage : ancien et nouveau nom", sorted(x["objet"] for x in dc.fichiers_modifies(PILE)) == ["a.txt", "c.txt", "d.txt"])
att2, _ = dc.attendus({"name": "media", "services": {"p": {"container_name": "media-p", "image": "i", "profiles": ["x"]}, "q": {"container_name": "media-q", "image": "i"},
                                                      "r": {"container_name": "media-r2", "image": "i"}}}, {}, "/p")
e = dc.comparer_conteneurs(att2, {}, {("conteneur", "media-r2"): "arrêt voulu (essai)"}, arretes={"media-q"})
o = {x["objet"]: x for x in e}
verifier("conteneur : profil non lancé ignoré, arrêté distingué d'absent", "media-p" not in o and o["media-q"]["constate"].startswith("arrêté") and o["media-r2"]["constate"].startswith("absent"))
verifier("conteneur : arrêt voulu déclaré dans EXCEPTIONS = connu", o["media-r2"]["connu"] == "arrêt voulu (essai)" and o["media-q"]["connu"] is None)

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
