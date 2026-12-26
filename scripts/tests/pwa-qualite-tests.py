#!/usr/bin/env python3
"""pwa-qualite-20261223 : essais hors réseau de deux branchements de la page « Mes demandes » sur les règles communes de la station.
1. Heures calmes (scripts/nuit_calme.py) pour « Téléchargement lancé » / « Disponible » (serveur.py, ntfy_regroupe) : le code est extrait
   de serveur.py et exécuté avec un ntfy factice (aucun envoi réel) ; en journée rien ne change, la nuit le sujet media-nuit, interrupteur respecté.
2. Budget commun des indexeurs (qualite_lib.budget_requetes via config/demandes/data/hote-etat.json) dans la file de dispo.py : une vérification
   de fond attend quand le budget est épuisé, périmé ou illisible ; une vérification demandée par jmorin (fiche ouverte) n'est jamais freinée.
Aucune requête réseau : dispo.rafraichir est remplacé par un enregistreur. usage : python3 -I scripts/tests/pwa-qualite-tests.py"""
import datetime, json, os, re, secrets, subprocess, sys, tempfile, threading, time

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
APP = PILE + "/config/demandes/app"
sys.path.insert(0, PILE + "/scripts")
import nuit_calme   # noqa: E402

ok = ko = 0


def verifier(nom, cond, detail=""):
    global ok, ko
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else " : " + str(detail)[:200]), flush=True)
    ok, ko = ok + bool(cond), ko + (not cond)


# ---------------------------------------------------------------- 1. heures calmes
src = open(APP + "/serveur.py", encoding="utf-8").read()
m = re.search(r"^RAFALE_S = .*?(?=^def actions_disponible)", src, re.S | re.M)
verifier("ntfy_regroupe trouvé dans serveur.py", m)
verifier("serveur.py importe nuit_calme depuis /opt/media-lib (pas de copie de la règle)", "import nuit_calme" in src and "/opt/media-lib" in src
         and "def heures_calmes" not in src)
ENVOIS = []


def faux_ntfy(titre, message, genre_tags, poster="", actions=None, priorite=3, clic="", suite="", topic=None):
    ENVOIS.append({"titre": titre, "topic": topic, "suite": suite})


HEURE = [datetime.datetime(2026, 12, 23, 12, 0)]
TMP = tempfile.mkdtemp(prefix="pwa-qualite-")
INTER = TMP + "/nuit-calme.off"


class Calme:      # le vrai module, à une heure choisie et avec un interrupteur d'essai
    SUJET_NUIT = nuit_calme.SUJET_NUIT

    @staticmethod
    def sujet(urgent=False):
        ancien = nuit_calme.INTERRUPTEUR
        nuit_calme.INTERRUPTEUR = INTER
        try:
            return nuit_calme.sujet(urgent=urgent, maintenant=HEURE[0])
        finally:
            nuit_calme.INTERRUPTEUR = ancien


horloge = [1000.0]
G = {"ntfy": faux_ntfy, "time": type("T", (), {"time": staticmethod(lambda: horloge[0])}), "threading": threading, "secrets": secrets, "nuit_calme": Calme}
exec(m.group(0), G)
os.environ.pop("NUIT_CALME", None)

G["ntfy_regroupe"]("Disponible", "movie", 1, "Dune (2021)", "4K", ["x"])
verifier("journée (12:00) : sujet habituel", ENVOIS[-1]["topic"] is None and not ENVOIS[-1]["suite"].endswith("-nuit"), ENVOIS[-1])
for h, attendu in ((datetime.datetime(2026, 12, 23, 23, 30), "media-nuit"), (datetime.datetime(2026, 12, 24, 3, 10), "media-nuit"),
                   (datetime.datetime(2026, 12, 24, 7, 29), "media-nuit"), (datetime.datetime(2026, 12, 24, 7, 30), None),
                   (datetime.datetime(2026, 12, 23, 22, 59), None)):
    HEURE[0] = h
    horloge[0] += 400     # nouvelle suite
    G["ntfy_regroupe"]("Téléchargement lancé", "tv", 2, "Hanna", "S01E01", ["x"])
    verifier("%s : sujet %s" % (h.strftime("%H:%M"), attendu or "habituel"), ENVOIS[-1]["topic"] == attendu, ENVOIS[-1])
HEURE[0] = datetime.datetime(2026, 12, 24, 2, 0)
horloge[0] += 400
G["ntfy_regroupe"]("Disponible", "tv", 3, "Naruto", "S01E01", ["x"])
G["ntfy_regroupe"]("Disponible", "tv", 3, "Naruto", "S01E02", ["x"])
verifier("nuit : la rafale reste une seule suite (mise à jour, pas doublée)", ENVOIS[-1]["suite"] == ENVOIS[-2]["suite"] and ENVOIS[-1]["suite"].endswith("-nuit"))
open(INTER, "w").close()
horloge[0] += 400
G["ntfy_regroupe"]("Disponible", "movie", 4, "Alien", "", ["x"])
verifier("interrupteur posé : sujet habituel même la nuit", ENVOIS[-1]["topic"] is None, ENVOIS[-1])
os.remove(INTER)
G["nuit_calme"] = None
horloge[0] += 400
G["ntfy_regroupe"]("Disponible", "movie", 5, "Alien", "", ["x"])
verifier("module absent (conteneur sans montage) : sujet habituel", ENVOIS[-1]["topic"] is None)

# import réel de serveur.py (sans réseau) : le module est trouvé et lit l'interrupteur recopié dans /data
os.environ.update(DEMANDES_SECRET="s" * 40, DEMANDES_API_TOKEN="t" * 40, DEMANDES_WEBHOOK_PASSWORD="w" * 20, MEDIA_WEB_USER="u", MEDIA_WEB_PASSWORD="p")
sys.path.insert(0, APP)
r = subprocess.run([sys.executable, "-I", "-c", "import sys,os;sys.path[:0]=[%r,%r];os.environ.update(%r);import serveur;"
                    "print(serveur.nuit_calme.__name__, serveur.nuit_calme.INTERRUPTEUR)" % (PILE + "/scripts", APP, {k: os.environ[k] for k in
                    ("DEMANDES_SECRET", "DEMANDES_API_TOKEN", "DEMANDES_WEBHOOK_PASSWORD", "MEDIA_WEB_USER", "MEDIA_WEB_PASSWORD")})],
                   capture_output=True, text=True, timeout=120, cwd=TMP)
verifier("serveur.py : nuit_calme importé, interrupteur /data/nuit-calme.off", r.stdout.strip().endswith("nuit_calme /data/nuit-calme.off"), r.stdout[-200:] + r.stderr[-300:])
verifier("bilan du matin : le sujet de nuit est bien celui qu'il relit", "nuit_calme.SUJET_NUIT" in open(PILE + "/scripts/bilan-matin.py", encoding="utf-8").read())

# ---------------------------------------------------------------- 2. budget des indexeurs dans dispo.py
import dispo   # noqa: E402
ETAT = TMP + "/hote-etat.json"
dispo.HOTE_ETAT = ETAT


def poser(ok_, age=0):
    json.dump({"maj": time.time() - age, "budget_fond_ok": ok_, "budget_detail": "essai"}, open(ETAT, "w"))
    dispo._BUDGET["t"] = 0


dispo.log = lambda m: None
if os.path.exists(ETAT):
    os.remove(ETAT)
dispo._BUDGET["t"] = 0
verifier("état absent : fond en attente", dispo.budget_fond_ok() is False)
poser(True)
verifier("budget disponible : fond autorisé", dispo.budget_fond_ok() is True)
poser(False)
verifier("budget épuisé : fond en attente", dispo.budget_fond_ok() is False)
poser(True, age=900)
verifier("état périmé (15 min) : fond en attente", dispo.budget_fond_ok() is False)
open(ETAT, "w").write("{illisible")
dispo._BUDGET["t"] = 0
verifier("état illisible : fond en attente", dispo.budget_fond_ok() is False)

FAITS = []
dispo.rafraichir = lambda g, t, a=False, f=False: FAITS.append((g, t, time.time()))
poser(False)
threading.Thread(target=dispo.travailleur, daemon=True).start()
ev_fond = dispo.demander("movie", 900001, 9)
ev_fond2 = dispo.demander("tv", 900002, 9)
time.sleep(0.3)
t0 = time.time()
ev_jm = dispo.demander("movie", 900003, 1)        # fiche ouverte par jmorin
ev_jm.wait(8)
verifier("budget épuisé : la vérification de jmorin passe quand même", ev_jm.is_set() and any(t == 900003 for _, t, _ in FAITS),
         FAITS)
verifier("… sans attendre la file de fond (moins de 6 s)", ev_jm.is_set() and (FAITS and [x for x in FAITS if x[1] == 900003][0][2] - t0 < 6))
ev_tv = dispo.demander("movie", 900004, 6)        # liste de la TV (/api/dispo/lot)
ev_tv.wait(8)
verifier("budget épuisé : la vérification demandée par la TV passe", ev_tv.is_set())
time.sleep(1)
verifier("budget épuisé : aucune vérification de fond faite", not any(t in (900001, 900002) for _, t, _ in FAITS), FAITS)
poser(True)
ev_fond.wait(15)
ev_fond2.wait(15)
verifier("budget revenu : les vérifications de fond reprennent", ev_fond.is_set() and ev_fond2.is_set(), FAITS)

# ---------------------------------------------------------------- 3. publieur de la station (simulation, lecture seule)
r = subprocess.run([sys.executable, "-I", PILE + "/scripts/demandes-hote-etat.py", "--simuler"], capture_output=True, text=True, timeout=60)
try:
    e = json.loads(r.stdout.splitlines()[0])
    verifier("demandes-hote-etat.py --simuler : budget lu par qualite_lib", "budget_fond_ok" in e and "req/h" in e.get("budget_detail", ""), e)
except Exception as ex:
    verifier("demandes-hote-etat.py --simuler lisible", False, "%s %s" % (ex, (r.stdout + r.stderr)[-300:]))

# ---------------------------------------------------------------- 4. essais de navigateur : aucune recherche d'indexeur lancée
r = subprocess.run([sys.executable, "-I", "-c", "import sys,os;sys.path[:0]=[%r,%r];os.environ.update(%r);import serveur,dispo\n"
                    "F=[];NV=[]\ndispo.demander=lambda *a,**k:F.append(a)\n"
                    "dispo.meta=lambda g,t:{};dispo.local=lambda g,t:None;dispo.doit_chercher=lambda g,m:True;dispo.lire_verif=lambda c:None\n"
                    "dispo.composer=lambda *a:{};dispo.noter_vu=lambda c:NV.append(c)\n"
                    "dispo._ESSAI.oui=True\n"
                    "try:\n dispo.statut('movie',999999991,attendre=5)\nexcept Exception as e:print('ERR',type(e).__name__)\n"
                    "print('FILE',len(F),'VU',len(NV))\n"
                    "dispo._ESSAI.oui=False\n"
                    "try:\n dispo.statut('movie',999999992)\nexcept Exception as e:print('ERR',type(e).__name__)\n"
                    "print('HORS',len(F),'VU',len(NV))" % (PILE + "/scripts", APP, {k: os.environ[k] for k in
                    ("DEMANDES_SECRET", "DEMANDES_API_TOKEN", "DEMANDES_WEBHOOK_PASSWORD", "MEDIA_WEB_USER", "MEDIA_WEB_PASSWORD")})],
                   capture_output=True, text=True, timeout=120, cwd=TMP)
verifier("essai de navigateur (X-Essai-Navigateur) : aucune vérification d'indexeur mise en file, pas de « vu récemment »", "FILE 0 VU 0" in r.stdout, r.stdout[-300:] + r.stderr[-300:])
verifier("hors essai : la vérification est bien mise en file (témoin)", "HORS 1 VU 1" in r.stdout, r.stdout[-300:] + r.stderr[-300:])
verifier("serveur.py pose l'indicateur d'essai pour GET, HEAD et POST", src.count('dispo._ESSAI.oui = self.headers.get("X-Essai-Navigateur") == "1"') == 3)

# ---------------------------------------------------------------- 5. page : défauts corrigés le 23/12 (un contrôle par défaut)
D = open(APP + "/design.js", encoding="utf-8").read()
V = open(APP + "/vus.js", encoding="utf-8").read()
M = open(APP + "/mobile.js", encoding="utf-8").read()
verifier("vocabulaire : plus de « version mobile » dans les textes de la page", "version mobile" not in M + D + V
         and "version mobile" not in open(APP + "/page.html", encoding="utf-8").read())
verifier("aide « Télécharger un épisode » : l'original en pleine qualité, pas de version préparée", "pleine qualité" in D and "La version mobile est préparée" not in D)
verifier("Mes notes (recherche et aide) : ouverture sans entrée d'historique", D.count("window.ouvrirMesNotes()") >= 2)
verifier("Mes notes : l'ancre est remise après le retour de la pile (plus de réouverture au retour)", "history.state&&history.state.dCouche" in V)
verifier("fond figé sous une feuille ouverte (écrans tactiles)", "html:has(dialog[open]:modal){overflow:hidden}" in D and "overscroll-behavior:contain" in D)
verifier("Gardés › « Détail par saison » : 44 px", ".nt-saisons>summary{min-height:44px" in D)
verifier("images : petite version proposée (TMDb w342, TheTVDB _t) avec repli", "w342" in D and "_t${m[2]} 360w" in D and 'addEventListener("error"' in D)
verifier("images : affiches « original » des Sagas aussi proposées en w342 / w500 / w780", "(w500|original)" in D and "780w" in D)
verifier("Plus › Mes notes : Mes notes s'ouvre après le retrait de l'entrée de « Plus »", 'addEventListener("popstate",apres)' in V)
# outil des essais : un lien de fichier n'est jamais suivi, les téléchargements sont refusés, seules les lectures Kodi passent la preuve
sys.path.insert(0, PILE + "/scripts")
import pwa_essai_commun as PEC   # noqa: E402
src_pec = open(PILE + "/scripts/pwa_essai_commun.py", encoding="utf-8").read()
verifier("essais : téléchargements refusés et liens de fichier arrêtés dans la page", "accept_downloads=False" in src_pec and "__liensArretes" in src_pec)
verifier("essais : lectures Kodi reconnues (GetMovies, GetActivePlayers), commandes refusées (PlayPause, ShowNotification, RemoveMovie)",
         all(PEC.LECTURE_KODI.match(m) for m in ("VideoLibrary.GetMovies", "VideoLibrary.GetTVShows", "Player.GetActivePlayers"))
         and not any(PEC.LECTURE_KODI.match(m) for m in ("Player.PlayPause", "GUI.ShowNotification", "VideoLibrary.RemoveMovie", "Input.Home", "Player.Open")))
# pile d'historique : deux couches fermées d'un coup -> UN seul retour de deux entrées (navigateur simulé qui, comme Safari,
# fusionne deux history.back() lancés de suite ; Chromium les enchaîne)
NODE = next((x for x in sorted(__import__("glob").glob(PILE + "/outils/venv-playwright/lib/python3*/site-packages/playwright/driver/node"))), "node")
bloc = re.search(r"/\* pwa-qualite-20261223 : plusieurs couches.*?(?=\{const orig=HTMLDialogElement)", D, re.S)
verifier("pile d'historique trouvée dans design.js", bloc)
if bloc:
    js = r"""
let ENTREES=[{u:"/#accueil",s:null}],I=0,EN_COURS=null;const ECOUTE=[];const T=[];
const location={get href(){return ENTREES[I].u}};
const history={get state(){return ENTREES[I].s},pushState(s,_,u){ENTREES=ENTREES.slice(0,I+1);ENTREES.push({u,s});I++},
  go(n){if(EN_COURS===null)EN_COURS=n;T.push(()=>{const d=EN_COURS;EN_COURS=null;if(d===null)return;I=Math.max(0,I+d);ECOUTE.forEach(f=>f())})},
  back(){this.go(-1)}};
const window={addEventListener:(t,f)=>{if(t==="popstate")ECOUTE.push(f)}};
function setTimeout(f,ms){T.push(f);return T.length}function clearTimeout(){}
function tourner(){let k=0;while(T.length&&k++<200)T.shift()()}
""" + bloc.group(0) + r"""
const fiche={fermer(){}},menu={fermer(){}};
pousser(fiche);tourner();pousser(menu);tourner();
const avant=ENTREES.length;
retirer(menu);retirer(fiche);tourner();
console.log(JSON.stringify({index:I,entrees:avant,retours:RETOURS}));
"""
    f = TMP + "/pile.js"
    open(f, "w").write(js)
    r = subprocess.run([NODE, f], capture_output=True, text=True, timeout=30)
    try:
        e = json.loads(r.stdout.strip().splitlines()[-1])
        verifier("deux couches fermées d'un coup : retour à l'entrée d'origine (aucune entrée orpheline)", e["index"] == 0 and e["retours"] == 0, e)
    except Exception as ex:
        verifier("essai de la pile d'historique", False, "%s %s" % (ex, (r.stdout + r.stderr)[-300:]))

print("\n%d ok, %d échec(s)" % (ok, ko))
sys.exit(1 if ko else 0)
