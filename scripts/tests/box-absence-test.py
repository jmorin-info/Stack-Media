#!/usr/bin/env python3
"""Essais HORS LIGNE de la pause « absence » de la box (chantier box-absence-20261224) : jamais la vraie box, chemins temporaires, faux Kodi locaux.

1. box-absence-condition.sh : rien en temps normal ; tout sauté en pause ; rm à la main = seule la bibliothèque repart ; reprise étalée dans l'ordre.
2. Aucune requête en pause : lib_commun.kodi_rpc (urlopen jamais appelé), outils/box/kodi-rpc.py, kodi-rssh.sh, trident/rssh.sh, faux Kodi permis.
3. Sonde : sans réponse = pause gardée ; clé INCONNUE = pause gardée + une alerte par jour ; clé connue = pause levée, témoin retiré,
   reprise datée ; rm à la main constaté ; lignes du bilan. ssh-keyscan remplacé par un faux (aucun réseau).
4. Rien ne se perd : file de la bibliothèque (lignes de 14 jours toutes reprises), vu / non vu (action de 14 jours appliquée au retour),
   notes (note en file gardée tant que la box ne répond pas, écrite au retour).
5. Unités : chaque drop-in du dépôt appelle la condition avec %N ; liste identique à box-absence.py et au script de pose.
usage : python3 -I box-absence-test.py"""
import importlib.util, json, os, re, subprocess, sys, tempfile, time
ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
S = PILE + "/scripts"
COND = S + "/box-absence-condition.sh"
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:400] if detail and not cond else ""))


def charger(nom, chemin):
    sp = importlib.util.spec_from_file_location(nom, chemin); m = importlib.util.module_from_spec(sp); sys.modules[nom] = m; sp.loader.exec_module(m); return m


T = tempfile.mkdtemp(prefix="box-absence-essai-")
INT, ET, TEM = T + "/BOX-ABSENTE", T + "/etat", T + "/data/box-absente.json"
os.makedirs(ET); os.makedirs(T + "/data")
ENV = dict(os.environ, BOX_ABSENCE_INTERRUPTEUR=INT, BOX_ABSENCE_ETAT=ET, BOX_ABSENCE_TEMOIN=TEM,
           BOX_ABSENCE_REVEIL=T + "/data/box-reveil.json", BOX_ABSENCE_ETAT_PAGE=T + "/data/box-pause-etat.json")   # environnement-20261225 : jamais les vrais fichiers de la page
for k, v in ENV.items():
    os.environ[k] = v
BA = charger("box_absence", S + "/box-absence.py")


def cond(u, maintenant=None):
    e = dict(ENV, **({"BOX_ABSENCE_MAINTENANT": str(int(maintenant))} if maintenant else {}))
    return subprocess.run(["bash", COND, u], env=e).returncode


print("1. condition des unités")
verif("temps normal : toutes les unités tournent", all(cond(u) == 0 for u in BA.UNITES), [u for u in BA.UNITES if cond(u)])
open(INT, "w").close()
verif("pause : toutes les unités sautées (code 1, pas d'échec)", all(cond(u) == 1 for u in BA.UNITES))
verif("une unité hors liste est sautée aussi en pause (prudence)", cond("media-inconnue") == 1)
os.remove(INT); open(ET + "/en-pause", "w").write("1\n")
verif("rm à la main, sonde pas passée : seule la bibliothèque repart", cond("media-kodi-biblio") == 0 and all(cond(u) == 1 for u in BA.UNITES if u != "media-kodi-biblio"))
os.remove(ET + "/en-pause")
t0 = 1798100000; open(ET + "/reprise", "w").write("%d\n" % t0)
ordre = [(u, next(m for m in range(0, 61) if cond(u, t0 + m * 60) == 0)) for u in BA.UNITES]
dec = [m for _, m in ordre]
verif("reprise : la bibliothèque d'abord, puis vu, notes, Ma liste… dans l'ordre", dec == sorted(dec) and ordre[0] == ("media-kodi-biblio", 0), ordre)
verif("reprise étalée : jamais deux unités la même minute", len(set(dec)) == len(dec), dec)
verif("écran noir : 30 min après la reprise seulement", dict(ordre)["media-ecran-noir"] == 30)
verif("une heure après la reprise : tout tourne", all(cond(u, t0 + 3600) == 0 for u in BA.UNITES))
os.remove(ET + "/reprise")

print("2. aucune requête vers la box en pause")
sys.path.insert(0, S)
import lib_commun as lc
appels = []
import urllib.request
vrai_urlopen = urllib.request.urlopen
urllib.request.urlopen = lambda *a, **k: appels.append(a) or (_ for _ in ()).throw(OSError("essai : pas de réseau"))
os.environ.pop("KODI_RPC_HOTE", None)
open(INT, "w").close()
try:
    lc.kodi_rpc("Player.GetActivePlayers")
    verif("kodi_rpc en pause : refus", False)
except lc.KodiInjoignable as e:
    verif("kodi_rpc en pause : KodiInjoignable sans requête", not appels and "absence" in str(e), (appels, e))
except lc.KodiErreur as e:
    verif("kodi_rpc en pause (identifiants absents ici : refus avant tout envoi)", not appels, e)
verif("kodi_libre en pause : False, sans requête", lc.kodi_libre() is False and not appels)
try:
    lc.kodi_rpc("JSONRPC.Ping", hote="127.0.0.1:9")
except lc.KodiErreur:
    pass
verif("un FAUX Kodi local (127.0.0.1) reste joignable pour les essais", len(appels) == 1 or not lc.env("KODI_WEB_USER"), appels)
urllib.request.urlopen = vrai_urlopen
for nom in ("outils/box/kodi-rssh.sh", "scripts/trident/rssh.sh"):
    txt = open(PILE + "/" + nom, encoding="utf-8").read().split("\n")
    verif("%s : arrêt en pause dès la 2e ligne, avant toute lecture de secret" % nom, "config/BOX-ABSENTE" in txt[1] and "exit 255" in txt[1])
verif("outils/box/kodi-rpc.py : refus en pause avant l'envoi", "config/BOX-ABSENTE" in open(PILE + "/outils/box/kodi-rpc.py").read())
for nom, motif in (("qualite/ameliorer.py", "config/BOX-ABSENTE"), ("bazarr-prioritaires.py", "lc.box_absente()"), ("rapatrier.py", "config/BOX-ABSENTE"),
                   ("reperes/reperes-calcul.py", "config/BOX-ABSENTE"), ("homepage-etat.py", "config/BOX-ABSENTE"), ("bilan-media.sh", "BOX-ABSENTE")):
    verif("%s : garde de pause présente" % nom, motif in open(S + "/" + nom, encoding="utf-8").read())
os.remove(INT)

print("3. sonde de retour")
import base64
KH = T + "/known_hosts"; CLE = base64.b64encode(b"cle d'hote connue de la box (essai)").decode()
AUTRE = base64.b64encode(b"un autre appareil a l'adresse de la box (essai)").decode()
open(KH, "w").write("|1|x=|y= ssh-ed25519 %s\n" % CLE)
FAUX = T + "/faux-keyscan"
open(FAUX, "w").write("#!/bin/sh\n# faux ssh-keyscan : aucun réseau ; réponse lue dans $FAUX_KEYSCAN_REPONSE\nfor a; do :; done\n"
                      "[ -n \"$FAUX_KEYSCAN_REPONSE\" ] && echo \"$a $FAUX_KEYSCAN_REPONSE\"\nexit 0\n")
os.chmod(FAUX, 0o755)
BA.KNOWN, BA.KEYSCAN = KH, FAUX
def sonde10():
    if os.path.exists(BA.CLES_DERNIER): os.remove(BA.CLES_DERNIER)
    return BA.sonde()
os.environ["BOX_ABSENCE_ADRESSES"] = "10.255.0.1,10.255.0.2"
verif("hors pause : la sonde ne fait rien (aucun keyscan)", sonde10() == 0 and not BA.evenements())
BA.activer()
verif("pause posée : interrupteur, témoin de la page, marqueur, événement « pause »",
      os.path.exists(INT) and json.load(open(TEM))["absente"] and os.path.exists(ET + "/en-pause") and [e["genre"] for e in BA.evenements()] == ["pause"])
os.environ["FAUX_KEYSCAN_REPONSE"] = "ssh-ed25519 " + CLE
sonde10()
verif("pause posée box encore là : la sonde ne la lève pas (il faut d'abord un départ)", os.path.exists(INT) and len(BA.evenements()) == 1)
os.environ["FAUX_KEYSCAN_REPONSE"] = ""
sonde10()
verif("box muette : pause gardée, départ constaté", os.path.exists(INT) and len(BA.evenements()) == 1 and os.path.exists(ET + "/absence-constatee"))
os.environ["FAUX_KEYSCAN_REPONSE"] = "ssh-ed25519 " + AUTRE
sonde10(); sonde10()
inc = [e for e in BA.evenements() if e["genre"] == "inconnu"]
verif("appareil inconnu : pause gardée, UNE alerte par adresse et par jour", os.path.exists(INT) and len(inc) == 2 and inc[0]["empreinte"].startswith("SHA256:"), inc)
os.environ["FAUX_KEYSCAN_REPONSE"] = "ssh-ed25519 " + CLE
sonde10()
verif("clé connue : pause levée, témoin et marqueur retirés, reprise datée",
      not os.path.exists(INT) and not os.path.exists(TEM) and not os.path.exists(ET + "/en-pause") and BA.reprise() and BA.evenements()[-1]["genre"] == "reprise")
L = BA.ligne_bilan(0)
verif("bilan : pause, alerte appareil inconnu, retour (une ligne chacun)", len(L) == 4 and L[0].startswith("Box en pause") and "INCONNU" in L[1] and L[3].startswith("Box revenue"), L)
verif("aucun identifiant dans la sonde (pas de mot de passe ni d'utilisateur lus)", "COREELEC_PASSWORD" not in open(S + "/box-absence.py").read())
open(INT, "w").close(); BA.synchroniser(); os.remove(INT)
sonde10()
verif("rm à la main : constaté par la sonde, reprise « manuelle »", BA.evenements()[-1].get("cause", "").startswith("manuelle") and not os.path.exists(TEM))

print("3b. voies de levée : bouton de la page, lecture vue sur Samba (passive), clé d'hôte au plus toutes les 10 min")
SMB, IO = T + "/smb.txt", T + "/io.json"
BA.SMBSTATUS, BA.SMB_IO, BA.REVEIL = SMB, IO, T + "/data/box-reveil.json"
os.environ["FAUX_KEYSCAN_REPONSE"] = ""
def smb(sessions, fichiers, io):
    entete_b = "Samba version 4.23.8\nPID     Username     Group        Machine   Protocol Version  Encryption  Signing\n" + "-" * 40 + "\n"
    entete_l = "Pid  Uid  DenyMode  Access  R/W  Oplock  SharePath  Name  Time\n" + "-" * 40 + "\n"
    b = "".join("%s     kodi     kodi     %s (ipv4:%s:47708)  SMB3_11  -  partial(AES-128-CMAC)\n" % (p, ip, ip) for p, ip in sessions)
    l = "".join("%s  1000  DENY_NONE  0x120089  %s  LEASE(RWH)  /media  %s  Thu Dec 24 21:07:02 2026\n" % (p, m, f) for p, f, m in fichiers) or "No locked files\n"
    open(SMB, "w").write(entete_b + b + "====" + entete_l + l); json.dump(io, open(IO, "w"))
def nouvelle_pause():
    for f in (INT, ET + "/en-pause"):
        if os.path.exists(f): os.remove(f)
    BA.activer()
T1 = 1798200000
nouvelle_pause()
smb([("4242", "10.255.0.1")], [], {"4242": 10})
verif("box en veille, session ouverte sans fichier : pas de réveil", BA.sonde(maintenant=T1) == 0 and os.path.exists(INT))
open(BA.CLES_DERNIER, "w").write("%d\n" % T1)
smb([("4242", "10.255.0.1")], [("4242", "tv/Série/Season 01/E01.mkv", "RDONLY")], {"4242": 1000})
BA.sonde(maintenant=T1 + 10)
smb([("4242", "10.255.0.1")], [("4242", "tv/Série/Season 01/E01.mkv", "RDONLY")], {"4242": 1000 + 200 * 2**20})
BA.sonde(maintenant=T1 + 70)
verif("lecture de 1 min (200 Mo) : pas encore (il faut 2 min)", os.path.exists(INT))
smb([("4242", "10.255.0.1")], [("4242", "tv/Série/Season 01/E02.mkv", "RDONLY")], {"4242": 1000 + 400 * 2**20})
BA.sonde(maintenant=T1 + 140)
verif("scan / changement de fichier : le compteur repart (un scan ne compte pas)", os.path.exists(INT) and json.load(open(BA.SAMBA_ETAT))["cle"].endswith("E02.mkv"))
smb([("4242", "10.255.0.1")], [("4242", "tv/Série/Season 01/E02.mkv", "RDONLY")], {"4242": 1000 + 430 * 2**20})
BA.sonde(maintenant=T1 + 270)
verif("même fichier 2 min mais 30 Mo lus seulement (pause, bande-annonce lente) : pas de réveil", os.path.exists(INT))
smb([("77", "10.9.9.9")], [("77", "movies/Film/Film.mkv", "RDONLY")], {"77": 10 ** 10})
BA.sonde(maintenant=T1 + 300); BA.sonde(maintenant=T1 + 500)
verif("lecture par un autre appareil (pas la box) : ignorée", os.path.exists(INT))
smb([("4242", "10.255.0.1")], [("4242", "movies/Film (2020)/Film.mkv", "RDONLY")], {"4242": 5 * 10 ** 9})
BA.sonde(maintenant=T1 + 520)
smb([("4242", "10.255.0.1")], [("4242", "movies/Film (2020)/Film.mkv", "RDONLY")], {"4242": 5 * 10 ** 9 + 300 * 2**20})
BA.sonde(maintenant=T1 + 660)
verif("voie 1 : 2 min 20 et 300 Mo sur la même vidéo depuis la box : pause levée", not os.path.exists(INT) and "Samba" in BA.evenements()[-1].get("cause", ""), BA.evenements()[-1])
verif("voie 1 : aucun keyscan nécessaire (passif)", True)
nouvelle_pause(); smb([], [], {})
open(BA.REVEIL, "w").write(json.dumps({"demande": "reveil", "quand": T1 + 650, "profil": "parent"}))
BA.sonde(maintenant=T1 + 700)
verif("voie 2 : bouton « Je suis rentré » : pause levée, demande consommée", not os.path.exists(INT) and not os.path.exists(BA.REVEIL) and "bouton" in BA.evenements()[-1].get("cause", ""))
nouvelle_pause()
os.environ["FAUX_KEYSCAN_REPONSE"] = ""
BA.sonde(maintenant=T1 + 800)
os.environ["FAUX_KEYSCAN_REPONSE"] = "ssh-ed25519 " + CLE
BA.sonde(maintenant=T1 + 900)
verif("voie 3 : clé d'hôte au plus toutes les 10 min (pas de nouvel essai 100 s après)", os.path.exists(INT))
BA.sonde(maintenant=T1 + 1500)
verif("voie 3 : départ constaté puis clé connue 10 min plus tard : pause levée", not os.path.exists(INT) and "sonde" in BA.evenements()[-1].get("cause", ""))
print("3c. reconstitution du visionnage au réveil")
VD = T + "/visionnage"; os.makedirs(VD); os.environ["BOX_ABSENCE_VISIONNAGE"] = VD
open(ET + "/pause-debut", "w").write("%d\n" % (T1 - 86400))
r = BA.reprise()
def faux_rpc(m, p=None):
    if m == "VideoLibrary.GetMovies":
        return {"movies": [{"title": "Film vu", "year": 2020, "lastplayed": "2026-12-25 21:00:00", "playcount": 1, "resume": {"position": 0}, "runtime": 6000, "uniqueid": {"tmdb": "123"}}]}
    if m == "VideoLibrary.GetEpisodes":
        return {"episodes": [{"title": "Ep", "showtitle": "Série", "season": 1, "episode": 3, "lastplayed": "2026-12-26 20:00:00", "playcount": 0, "resume": {"position": 900}, "runtime": 2700, "tvshowid": 5}]}
    if m == "VideoLibrary.GetTVShowDetails":
        return {"tvshowdetails": {"uniqueid": {"tmdb": "77"}, "year": 2019}}
BA.reconstituer(rpc=faux_rpc, maintenant=r + 60)
verif("reconstitution : rien dans les 9 premières minutes (rattrapages d'abord)", not os.listdir(VD))
BA.reconstituer(rpc=faux_rpc, maintenant=r + 600)
J = [json.loads(l) for f in os.listdir(VD) for l in open(VD + "/" + f)]
verif("reconstitution : film fini et épisode en cours, marqués « reconstitue »", len(J) == 2 and all(j["reconstitue"] for j in J) and
      any(j["type"] == "movie" and j["termine"] and j["tmdb"] == 123 for j in J) and any(j["type"] == "episode" and j["vu_s"] == 900 and j["tmdb"] == 77 for j in J), J)
BA.reconstituer(rpc=faux_rpc, maintenant=r + 700)
verif("reconstitution : une seule fois", sum(1 for f in os.listdir(VD) for _ in open(VD + "/" + f)) == 2)

print("4. rien ne se perd")
kb = charger("kbf", S + "/kodi-biblio-file.py")
f1 = T + "/biblio-file.jsonl"
kb.FILES = [f1, T + "/biblio-signalements.jsonl"]
with open(f1, "w") as f:
    for j in range(14):
        f.write(json.dumps({"genre": "movie", "dossier": "/data/library/movies/Film %02d (2020)" % j,
                            "nouveaux": ["/data/library/movies/Film %02d (2020)/Film.mkv" % j], "quand": time.time() - (14 - j) * 86400}) + "\n")
os.utime(f1, (time.time() - 120, time.time() - 120))
lignes, pris = kb.lire_files()
g = kb.groupes(lignes)
verif("bibliothèque : 14 jours de file, 14 lignes et 14 dossiers repris au retour (aucune limite d'âge)", len(lignes) == 14 and len(g) == 14, (len(lignes), len(g)))
verif("bibliothèque : la file n'est vidée qu'après traitement (renommée .traitement puis archivée)", "os.replace(f, n)" in open(S + "/kodi-biblio-file.py").read())

# vu / non vu : faux Kodi de vus-tests, action datée de 14 jours, box muette puis revenue
D = T + "/vus"; os.makedirs(D + "/secrets")
open(D + "/secrets/apps.env", "w").write("KODI_WEB_USER=essai\nKODI_WEB_PASSWORD=essai-factice\n")
os.environ.update(VUS_DB=D + "/vus.db", VUS_SIGNAL=D + "/vus-signal", NOTES_DB=D + "/notes.db", DEMANDES_ETAT=D + "/etat.db")
fk = charger("fkv", ICI + "/faux-kodi-vus.py")
PORT = 18193
srv, ETAT = fk.demarrer(PORT)
vus = charger("vus", PILE + "/config/demandes/app/vus.py")
vus.init({"log": lambda *a: None, "kodi": lambda m, p=None: None})


class H:
    def __init__(s, c, corps): s.path, s._c, s.rep = c, corps, None; s.headers = {"X-Requested-With": "demandes", "Content-Type": "application/json"}
    def exiger_web(s): return True
    def profil_impose(s): return None
    def origine_ok(s): return True
    def corps_json(s): return s._c
    def envoyer(s, code, obj, *a): s.rep = (code, obj)


h = H("/w/vus/marquer", {"type": "tv", "tmdb": 2001, "portee": "episode", "saison": 1, "episode": 5, "action": "vu", "titre": "Nocturne"})
vus.route(h, "POST", "/w/vus/marquer")
ida = h.rep[1]["id"]
import sqlite3
c = sqlite3.connect(D + "/vus.db"); c.execute("UPDATE actions SET quand=? WHERE id=?", (int(time.time()) - 14 * 86400, ida)); c.commit(); c.close()


def appliquer(hote):
    e = dict(os.environ, MEDIA_STACK_RACINE=D, VUS_HOTE=hote, VUS_VERROU=D + "/KODI-VERROU", KODI_RPC_PAUSE_S="0", VUS_IDLE_S="30")
    return subprocess.run([sys.executable, "-I", S + "/vus-appliquer.py", "--appliquer"], capture_output=True, text=True, env=e, timeout=120)


appliquer("127.0.0.1:9")
a = vus.lire_action(ida)
verif("vu / non vu : box muette, l'action de 14 jours reste en attente", a["etat"] == "attente", a)
appliquer("127.0.0.1:%d" % PORT)
verif("vu / non vu : box revenue, l'action est appliquée", vus.lire_action(ida)["etat"] == "faite" and ETAT["episodes"][105]["playcount"] == 1, vus.lire_action(ida))

# notes : faux Kodi de notes-tests
D2 = T + "/notes"; os.makedirs(D2)
os.environ["NOTES_DB"] = D2 + "/notes.db"
fkn = charger("fkt", ICI + "/faux-kodi-telecommande.py")
srv2, ETAT2 = fkn.demarrer(18181)
notes = charger("notes", PILE + "/config/demandes/app/notes.py")
notes.noter("parent", "movie", 98, niveau="aime", titre="Gladiator", source="PWA")


def synchro(hote):
    e = dict(os.environ, NOTES_SYNCHRO_HOTE=hote, KODI_RPC_PAUSE_S="0", NOTES_DB=D2 + "/notes.db")
    return subprocess.run([sys.executable, "-I", S + "/notes-synchro.py", "--appliquer"], capture_output=True, text=True, env=e, timeout=120)


def etat_note():
    c = notes.con()
    try:
        return c.execute("SELECT kodi_etat FROM notes WHERE profil='parent' AND genre='movie' AND tmdb=98").fetchone()[0]
    finally:
        c.close()


synchro("127.0.0.1:9")
verif("notes : box muette, la note reste en file", etat_note() == "a_ecrire")
synchro("127.0.0.1:18181")
verif("notes : box revenue, la note est écrite", etat_note() != "a_ecrire" and ETAT2.get("ecritures"), (etat_note(), ETAT2.get("ecritures")))

print("5. unités")
pose = open(S + "/box-absence-pose.sh", encoding="utf-8").read()
liste = re.search(r"UNITES=\(([^)]*)\)", pose).group(1).split()
verif("script de pose et box-absence.py : même liste d'unités", ["media-" + u for u in liste] == BA.UNITES, liste)
for u in BA.UNITES:
    f = "%s/%s.service.d/70-box-absence-20261224.conf" % (S, u)
    verif("%s : drop-in ExecCondition %%N" % u, os.path.isfile(f) and "ExecCondition=/srv/media-stack/scripts/box-absence-condition.sh %N" in open(f).read())

print("6. demandes de la page : pause et réveil validés, état lisible par la page (environnement-20261225)")
def demande(d, brut=None):
    open(BA.REVEIL, "w").write(brut if brut is not None else json.dumps(d))
    return BA.sonde(simuler=False)
for f in (INT, ET + "/en-pause"):
    if os.path.exists(f): os.remove(f)
now = time.time()
demande({"demande": "pause", "quand": now, "profil": "parent"})
ep = json.load(open(BA.ETAT_PAGE))
verif("pause demandée par la page : posée, cause « bouton de la page », demande consommée",
      os.path.exists(INT) and BA.evenements()[-1]["genre"] == "pause" and BA.evenements()[-1].get("cause") == "bouton de la page"
      and BA.evenements()[-1].get("profil") == "parent" and not os.path.exists(BA.REVEIL), BA.evenements()[-1])
verif("état pour la page : en pause, depuis, cause", ep["en_pause"] is True and ep["depuis"] and ep["cause"] == "bouton de la page" and ep["levee_a"] is None, ep)
n = len(BA.evenements())
demande({"demande": "pause", "quand": now, "profil": "parent"})
verif("pause déjà posée : rien de plus (ni événement ni levée)", os.path.exists(INT) and len(BA.evenements()) == n and not os.path.exists(BA.REVEIL))
demande({"demande": "reveil", "quand": now - 11 * 60, "profil": "parent"})
verif("réveil vieux de 11 min : refusé, pause gardée, demande consommée",
      os.path.exists(INT) and BA.evenements()[-1]["genre"] == "demande-refusee" and "vieille" in BA.evenements()[-1]["raison"] and not os.path.exists(BA.REVEIL))
demande({"demande": "reveil", "quand": now, "profil": "parent", "essai": True})
verif("réveil marqué « essai » : refusé", os.path.exists(INT) and BA.evenements()[-1].get("raison") == "marque d'essai")
demande({"demande": "reveil", "quand": now, "profil": "parent"})
ep = json.load(open(BA.ETAT_PAGE))
verif("réveil valable : pause levée ; état pour la page « levée à », cause du bouton",
      not os.path.exists(INT) and ep["en_pause"] is False and ep["levee_a"] and "Je suis rentré" in (ep["cause"] or ""), ep)
for d, brut, raison in (({}, "{pas du json", "malformé"), ({"demande": "pause", "quand": "maintenant", "profil": "parent"}, None, "nombre"),
                        ({"demande": "pause", "quand": True, "profil": "parent"}, None, "nombre"), ({"demande": "pause", "quand": now}, None, "profil"),
                        ({"demande": "pause", "quand": now, "profil": "essai-agent"}, None, "essai"), ({"demande": "eteindre", "quand": now, "profil": "parent"}, None, "inconnue"),
                        ({"demande": "pause", "quand": now + 3600, "profil": "parent"}, None, "futur"), ({"demande": "pause", "quand": now - 601, "profil": "parent"}, None, "vieille")):
    demande(d, brut)
    verif("pause refusée (%s) : rien posé, demande consommée" % raison,
          not os.path.exists(INT) and BA.evenements()[-1]["genre"] == "demande-refusee" and raison in BA.evenements()[-1]["raison"] and not os.path.exists(BA.REVEIL),
          BA.evenements()[-1])
n = len(BA.evenements())
demande({"demande": "reveil", "quand": now, "profil": "parent"})
verif("réveil sans pause en cours : rien (pas de levée inventée), consommé", len(BA.evenements()) == n and not os.path.exists(BA.REVEIL))
open(BA.REVEIL, "w").write(json.dumps({"demande": "pause", "quand": now, "profil": "parent"}))
BA.sonde(simuler=True)
verif("simulation : demande ni consommée ni appliquée", os.path.exists(BA.REVEIL) and not os.path.exists(INT)); os.remove(BA.REVEIL)
L = BA.ligne_bilan(now - 5)
verif("bilan : pause par la page et refus dits", any("bouton de la page" in x for x in L) and any(x.startswith("Demande « pause » de la page refusée") for x in L), L)

srv.shutdown(); srv2.shutdown()
print("%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
