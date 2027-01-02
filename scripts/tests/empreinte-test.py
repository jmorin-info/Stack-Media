#!/usr/bin/env python3
"""Essai de scripts/fichiers/empreinte.py : hors ligne, fichiers fabriqués en dossier temporaire."""
import importlib.util, os, sys, tempfile
RACINE = os.environ.get("MEDIA_STACK_RACINE", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
T = tempfile.mkdtemp()
os.environ["EMPREINTES_INDEX"] = T + "/idx.json"
s = importlib.util.spec_from_file_location("emp", RACINE + "/scripts/fichiers/empreinte.py"); E = importlib.util.module_from_spec(s); s.loader.exec_module(E)
ok = ko = 0
def verif(nom, c, info=""):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print("ÉCHEC", nom, info)
def ecrire(chemin, octets):
    os.makedirs(os.path.dirname(chemin), exist_ok=True); open(chemin, "wb").write(octets)

M = 1 << 20
gros = bytes(range(256)) * (5 * M // 256)
a = T + "/films/a.mkv"; ecrire(a, gros)
b = T + "/films/renomme/autre nom.mkv"; ecrire(b, gros)
verif("même contenu, autre nom : même clé", E.empreinte(a)["cle"] == E.empreinte(b)["cle"])
verif("marqué probable", E.empreinte(a)["probable"] is True and len(E.empreinte(a)["blocs"]) == 3 and E.empreinte(a)["statut"] == "ok")
c = T + "/films/c.mkv"; ecrire(c, gros[:2 * M] + b"X" + gros[2 * M + 1:])     # différence au MILIEU seulement (5 Mio : milieu = 2 Mio..3 Mio)
verif("octet du milieu changé : clé différente", E.empreinte(c)["cle"] != E.empreinte(a)["cle"])
d = T + "/films/d.mkv"; ecrire(d, gros[:1 * M + 5] + b"X" + gros[1 * M + 6:])  # différence hors des 3 blocs : indétectable (c'est le sens de « probable »)
verif("différence hors blocs : même clé, donc seulement probable", E.empreinte(d)["cle"] == E.empreinte(a)["cle"])
verif("taille différente : clé différente", E.empreinte(T + "/films/a.mkv")["cle"] != (lambda p: (ecrire(p, gros + b"y"), E.empreinte(p)["cle"])[1])(T + "/films/e.mkv"))
petit = T + "/films/petit.mkv"; ecrire(petit, b"abc" * 10)
verif("petit fichier lu en entier", E.empreinte(petit) and E.empreinte(petit)["taille"] == 30)
vide = T + "/films/vide.mkv"; ecrire(vide, b"")
verif("fichier vide : statut vide, sans clé", E.empreinte(vide)["statut"] == "vide" and "cle" not in E.empreinte(vide))
verif("absent : non mesuré", E.empreinte(T + "/rien.mkv") is None)
lien = T + "/films/lien.mkv"; os.symlink(a, lien)
verif("lien symbolique : jamais lu", E.empreinte(lien) is None)

# index atomique et retrouver un renommé
idx = E.lire_index()
verif("index absent : vide", idx["entrees"] == {})
r = E.passe(idx, [T + "/films"], False, None)
verif("simulation : plan sans lecture ni entrée", len(r["plan"]) == 7 and r["lus"] == [] and idx["entrees"] == {}, r)
verif("lien absent du plan", lien not in r["plan"])
r = E.passe(idx, [T + "/films"], True, lambda: None, pause=0, dormir=lambda s: None)
verif("appliquer : 7 enregistrés (le vide compris)", len(r["lus"]) == 7 and len(idx["entrees"]) == 7, r)
E.ecrire_index(idx)
verif("index relu à l'identique", E.lire_index() == idx and not [f for f in os.listdir(T) if ".tmp." in f])
r = E.passe(idx, [T + "/films"], True, lambda: None, pause=0, dormir=lambda s: None)
verif("rien de neuf : rien relu", r["lus"] == [])
os.rename(a, T + "/films/nouveau nom.mkv")
idx2 = E.lire_index()
verif("renommé retrouvé (probable)", any(x["ancien"] == a and b in x["nouveaux"] for x in E.renommes(idx2)), E.renommes(idx2))
verif("clé partagée listée", E.meme_fichier_probable(idx2, E.empreinte(b)["cle"], sauf=b) != [])

# gardes : la passe s'efface
idx3 = {"version": 1, "entrees": {}}
appels = []
def garde():
    appels.append(1)
    return "lecture en cours (media-samba)" if len(appels) > 2 else None
r = E.passe(idx3, [T + "/films"], True, garde, pause=0, dormir=lambda s: None)
verif("garde qui refuse : arrêt après 2 fichiers", len(r["lus"]) == 2 and r["arret"].startswith("lecture en cours"), r)
r = E.passe({"version": 1, "entrees": {}}, [T + "/films"], True, lambda: None, max_mo=6, pause=0, dormir=lambda s: None)
verif("plafond de lecture", len(r["lus"]) == 2 and r["arret"] == "plafond de lecture atteint", r)
t = [0]
r = E.passe({"version": 1, "entrees": {}}, [T + "/films"], True, lambda: None, jusqua=5, maintenant=lambda: t.__setitem__(0, t[0] + 2) or t[0], pause=0, dormir=lambda s: None)
verif("heure limite", r["arret"] == "heure limite passée" and len(r["lus"]) < 7, r)

# point 4 : vide enregistré avec taille et date, jamais relu ; la passe avance
verif("vide enregistré (taille, date, sans clé)", idx["entrees"][vide]["statut"] == "vide" and idx["entrees"][vide]["taille"] == 0 and idx["entrees"][vide]["cle"] is None and "mtime" in idx["entrees"][vide])
verif("vide non relancé au passage suivant", vide not in E.a_lire(idx, [T + "/films"], 50))
verif("deux fichiers sans clé ne sont pas « le même »", E.meme_fichier_probable(idx, None) == [] and not E.renommes({"entrees": {"/x/a": {"cle": None}, "/x/b": {"cle": None}}}, existe=lambda c: c == "/x/b"))
# illisible : enregistré aussi
vrai_open = open
def open_refuse(chemin, *a, **k):
    if str(chemin).endswith("secret.mkv"): raise PermissionError(chemin)
    return vrai_open(chemin, *a, **k)
sec = T + "/films/secret.mkv"; ecrire(sec, gros)
E.open = open_refuse
idx4 = {"version": 1, "entrees": {}}
E.passe(idx4, [T + "/films"], True, lambda: None, pause=0, dormir=lambda s: None)
verif("illisible enregistré avec son statut", idx4["entrees"][sec]["statut"] == "illisible" and idx4["entrees"][sec]["cle"] is None, idx4["entrees"].get(sec))
verif("illisible non relu", sec not in E.a_lire(idx4, [T + "/films"], 50))
# point 3 : taille ou date changées pendant la lecture -> rien enregistré
def open_change(chemin, *a, **k):
    f = vrai_open(chemin, *a, **k)
    if str(chemin).endswith("secret.mkv"):
        st = os.stat(chemin); os.utime(chemin, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    return f
E.open = open_change
idx5 = {"version": 1, "entrees": {}}
r = E.passe(idx5, [T + "/films"], True, lambda: None, pause=0, dormir=lambda s: None)
verif("fichier modifié pendant la lecture : non enregistré", sec not in idx5["entrees"] and sec in r["changes"], r)
del E.open
# point 5 : index abîmé mis de côté
abime = T + "/abime.json"; open(abime, "w").write("{pas du json")
verif("index abîmé : repart vide", E.lire_index(abime, ecriture=True) == {"version": 1, "entrees": {}})
cotes = [f for f in os.listdir(T) if f.startswith("abime.json.abime.")]
verif("index abîmé : mis de côté, contenu conservé, original retiré", len(cotes) == 1 and open(T + "/" + cotes[0]).read() == "{pas du json" and not os.path.exists(abime), cotes)
open(abime, "w").write('{"autre": 1}')
verif("forme inattendue : mis de côté aussi", E.lire_index(abime, ecriture=True)["entrees"] == {} and not os.path.exists(abime))
# lecture : l'index abîmé n'est PAS déplacé (simuler, renommés, retrouver) ; seulement avec ecriture=True
lect = T + "/lecture.json"; open(lect, "w").write("{pas du json")
verif("lecture : vide en mémoire, index laissé en place", E.lire_index(lect) == {"version": 1, "entrees": {}} and open(lect).read() == "{pas du json" and not [f for f in os.listdir(T) if f.startswith("lecture.json.abime")])
E.INDEX = lect
for args in (["--simuler", "--racine", T + "/films"], ["--renommes"], ["--retrouver", T + "/films/c.mkv"]):
    E.main(args)
verif("main en lecture ne touche pas l'index abîmé", open(lect).read() == "{pas du json" and not [f for f in os.listdir(T) if f.startswith("lecture.json.abime")])
E.lire_index(lect, ecriture=True)
verif("écriture : mis de côté", not os.path.exists(lect) and [f for f in os.listdir(T) if f.startswith("lecture.json.abime")])
# préfixe distant exact
verif("/mnt/debrid2 n'est pas distant", not E.est_distant("/mnt/debrid2/x.mkv") and E.est_distant("/mnt/debrid/x.mkv"))
# les gardes de dv-cm.py se chargent vraiment
verif("gardes de dv-cm.py chargées", callable(E.charger_gardes()))
print("empreinte-test : %d ok, %d échec(s)" % (ok, ko))
sys.exit(1 if ko else 0)
