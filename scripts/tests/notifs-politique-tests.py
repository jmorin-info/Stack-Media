#!/usr/bin/env python3
"""notifs-politique-tests.py (chantier notifs-20261223) : politique des notifications de lib_commun, hors ligne.

Couvre : la table POLITIQUE (classement des familles relevées du 17 au 23/12), la preuve qu'une vraie panne de chaque famille rendue silencieuse
sonne toujours, la garde des essais, le dédoublonnage par objet (un épisode = une notification), le regroupement d'une saison, les textes simples
(aucun nom d'outil, aucune ligne de commande), la coupure (config/notifs-politique.off) qui rend l'ancien comportement, la page (nuit_calme.sujet_page),
Sonarr / Radarr (sujet_externe) et le bilan du matin (10 lignes au plus).
Aucun envoi réel : faux serveur ntfy local (port libre sur 127.0.0.1), racine temporaire, faux jeton.
Lancer : python3 -I scripts/tests/notifs-politique-tests.py
"""
import base64, datetime, http.server, importlib.util, json, os, re, sys, tempfile, threading, time, urllib.parse

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
sys.path.insert(0, SCRIPTS)
os.environ.pop("NOTIFS_POLITIQUE", None)
os.environ.pop("NTFY_ESSAI", None)
import lib_commun as lc   # noqa: E402
import nuit_calme as nc   # noqa: E402

N, ECHECS = [0], []


def verifier(nom, ok):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom)
    if not ok:
        ECHECS.append(nom)


JOUR = datetime.datetime(2026, 12, 23, 14, 0)
NUIT = datetime.datetime(2026, 12, 23, 2, 0)
OUTILS = re.compile(r"Radarr|Sonarr|Bazarr|Prowlarr|AllDebrid|Kodi|systemd|\.service|journalctl|python|/srv/|/var/|plan/|scripts/|--\w", re.I)
# Le module se croit lancé depuis la pile (la garde des essais regarde sys.argv[0]) ; les cas d'essai le changent explicitement.
sys.argv = [os.path.join(SCRIPTS, "controle-nuit.py")]


def mode(titre, texte="", quand=JOUR, prio=None, urgent=None):
    return lc.decider(titre, texte, prio, maintenant=quand, urgent=urgent)["mode"]


# ------------------------------------------------------------------ 1. table
for regle in lc.POLITIQUE:
    re.compile(regle[1])
verifier("table : %d règles, motifs valides, modes connus" % len(lc.POLITIQUE),
         all(r[4] in ("sonne", "discret", "bilan", "journal", "appelant", "selon-lignes", "selon-controles") and r[3] in "ABC" for r in lc.POLITIQUE))
pol = {r[0]: (r[4], r[5]) for r in lc.POLITIQUE}
verifier("page : nuit_calme.PAGE concorde avec lib_commun.POLITIQUE (Disponible, Téléchargement lancé)",
         nc.PAGE["Disponible"] == pol["disponible"] and nc.PAGE["Téléchargement lancé"] == pol["telechargement-lance"])

# Familles relevées dans le cache ntfy du 17 au 23/12 (titres et textes réels, abrégés) -> (mode de jour, mode de nuit)
FAMILLES = [
    ("Téléchargement lancé", "12 12 12 (2026) : S01E08 (WEBDL-2160p)", "journal", "journal"),
    ("Disponible", "Premier Contact (2016) est disponible.", "sonne", "bilan"),
    ("Nouvel épisode : 12 12 12 S01E08", "12 12 12 S01E08 est disponible dans Kodi (0 h après sa sortie).", "sonne", "bilan"),
    ("Version mobile prête", "Breaking Bad S01E01 : 2,2 Go, disponible 7 jours.", "sonne", "bilan"),
    ("Problème : échec de media-reperes.service", "L'unité media-reperes.service a échoué. Détail : journalctl -u media-reperes.service", "bilan", "bilan"),
    ("Échec : restauration-essai", "L'unité a échoué", "bilan", "bilan"),
    ("Écran noir de la box", "Écran noir confirmé sur l'Accueil : réaffichage…", "journal", "journal"),
    ("Écran noir résolu", "Résolu par : ReloadSkin.", "journal", "journal"),
    ("Interface de la box", "270 erreurs kodi.log en 24 h", "journal", "journal"),
    ("Kodi : rattrapage", "7 import(s) Arr absent(s) de Kodi", "journal", "journal"),
    ("Nouvelle version : binwiederhier/ntfy v2.39.0", "Nouvelle étiquette…", "journal", "journal"),
    ("ghcr.io/cleanuparr/cleanuparr:2.11.4 is available", "Docker tag…", "journal", "journal"),
    ("Image republiée : linuxserver/bazarr 1.6.3", "…", "journal", "journal"),
    ("Recréation des conteneurs : fait", "Les 19 conteneurs…", "journal", "journal"),
    ("KODI-VERROU périmé retiré", "Verrou…", "journal", "journal"),
    ("Contrôle V1-13 (72 h)", "…", "journal", "journal"),
    ("Fausse alerte : pwa-garde", "…", "journal", "journal"),
    ("Tests de la nuit : retour au vert", "18 séries, 18 vertes", "journal", "journal"),
    ("Tests de la nuit : 1 rouge", "17 séries, 16 vertes, 1 rouges : kodi-faux-hote.", "bilan", "bilan"),
    ("Meilleure qualité : Fast & Furious 7", "Passé de 2160p Bluray HDR à 2160p Remux DV", "bilan", "bilan"),
    ("Remux : Fast & Furious 7", "Envoyé : …", "bilan", "bilan"),
    ("Remplacement à vérifier", "Fast & Furious 7 (2015) : pistes perdues : ita,spa. Retour : python3 -I scripts/qualite/qualite-audit.py --retour 11", "bilan", "bilan"),
    ("Remplacements de langue : nuit du 22/12", "Nuit du 22/12 : 2 remplacé(s)", "bilan", "bilan"),
    ("Santé des fichiers : 114 nouveaux", "Sous-titres peut-être désynchronisés : 64, Fichier tronqué : 35", "bilan", "bilan"),
    ("The Furies : version de repli", "Aucune version conforme…", "bilan", "bilan"),
    ("Sur le disque : Nocturne", "9 épisode(s) rapatrié(s)", "bilan", "bilan"),
    ("Retour au streaming : film:1096", "…", "journal", "journal"),
    ("La séance de la semaine est prête", "• Dune…", "bilan", "bilan"),
    ("5 sorties pour toi cette semaine", "• 12 12 12…", "bilan", "bilan"),
    ("Résumé de la semaine 52", "Ajouts…", "bilan", "bilan"),
    ("Sonarr - Manual Interaction", "Game of Thrones - 2x01x02 - The North Remembers", "bilan", "bilan"),
    ("Médiathèque : demande de enfants, Big Buck Bunny", "enfants a demandé…", "bilan", "bilan"),
    ("Alerte : AllDebrid expire dans 5 j (28/12/2026)", "- AllDebrid expire dans 5 j (28/12/2026)", "journal", "journal"),
    ("Alerte pile media : 1 point(s)", "- Test disque sde interrompu en phase badblocks (journalctl -u media-test-sde)", "journal", "journal"),
    ("Alerte pile media : 1 point(s)", "- Box AM6B+ : 6 plantages de Kodi en 7 jours (kodi_crashlog_* sur la box)", "bilan", "bilan"),
    ("Contrôle de la nuit : 1 point à voir", "• Unités systemd media-* : media-restauration-essai.service", "bilan", "bilan"),
    ("Contrôle de la nuit : 1 point(s) à voir", "• Budgets des indexeurs (24 h) : pire heure…", "bilan", "bilan"),
    ("Bilan media 20/12/2026 10:00 : 2 probleme(s)", "A TRAITER : …", "bilan", "bilan"),
    ("Bilan du matin : rien à faire", "Arrivé : …", "discret", "discret"),
    ("Usure SSD : seuil depasse", "Usure SSD sur parent : /dev/nvme0n1 : reserve 100 % (seuil 101)", "sonne", "sonne"),
    ("Disque Trident : disque absent (débranché ou hors tension)", "…", "appelant", "appelant"),
    ("Titre jamais vu", "texte", "appelant", "appelant"),
]
mal = [(t, mode(t, x), mode(t, x, NUIT)) for t, x, j, n in FAMILLES if (mode(t, x), mode(t, x, NUIT)) != (j, n)]
verifier("classement des %d familles relevées du 17 au 23/12 (jour et nuit)%s" % (len(FAMILLES), (" : " + repr(mal)) if mal else ""), not mal)

# ------------------------------------------------------------------ 2. une vraie panne de chaque famille rendue silencieuse sonne toujours
PREUVES = [   # (famille rendue silencieuse, titre de la vraie panne correspondante, texte)
    ("échecs d'unités (bilan)", "Problème : échec de media-stack.service", "L'unité media-stack.service a échoué"),
    ("échecs d'unités (bilan)", "Échec : sauvegarde", "L'unité media-sauvegarde.service a échoué"),
    ("échecs d'unités (bilan)", "Échec : isolement", "…"),
    ("recréation des conteneurs (journal)", "media.slice : ÉCHEC, retour incomplet", "Conteneurs non sains même après retour arrière"),
    ("écran noir réparé tout seul (journal)", "Écran noir persistant", "Écran noir confirmé depuis ~6 min"),
    ("écran noir réparé tout seul (journal)", "Écran noir : pas de nouveau redémarrage", "Encore noir"),
    ("alertes du matin silencieuses", "Alerte : AllDebrid : premium inactif (expire)", "- AllDebrid : premium inactif (expire)"),
    ("alertes du matin silencieuses", "Alerte : 2 points à voir", "- AllDebrid expire dans 5 j (28/12/2026)\n- Pool presque plein : 4 % libres (1 To)"),
    ("alertes du matin silencieuses", "Alerte : Box AM6B+ injoignable depuis 3 h", "- Box AM6B+ injoignable depuis 3 h"),
    ("alertes du matin silencieuses", "Alerte : un point inconnu", "- Quelque chose de jamais vu"),
    ("contrôle de la nuit sans panne (bilan)", "Contrôle de la nuit : 2 points à voir", "• Unités systemd media-* : x\n• Espace pool : 99 % utilisé"),
    ("contrôle de la nuit sans panne (bilan)", "Contrôle de la nuit : 1 point à voir", "• Montage AllDebrid : absent ou illisible"),
    ("contrôle de la nuit sans panne (bilan)", "Contrôle de la nuit : 1 point à voir", "• Nom de contrôle inconnu : x"),
    ("tests de la nuit, qualité, fichiers, box (bilan)", "Contrôle de la nuit : 1 point à voir", "• Box Kodi joignable : injoignable"),
    ("tests de la nuit, qualité, fichiers, box (bilan)", "Disque Trident : disque absent (débranché ou hors tension)", "…"),
    ("certificat bientôt périmé (bilan)", "Certificat HTTPS de la maison", "le certificat de la page a expiré le 20/12"),
]
for fam, t, x in PREUVES:
    for quand, nom in ((JOUR, "jour"), (NUIT, "nuit")):
        m = mode(t, x, quand, prio=5 if t.startswith("Disque") else 4)
        ok = m == "sonne" or (m == "appelant" and t.startswith("Disque"))
        verifier("panne qui sonne (%s, %s) : %s" % (fam, nom, t), ok)
verifier("urgent=True : sonne toujours, même pour une famille silencieuse", mode("Échec : reperes", "x", NUIT, urgent=True) == "sonne")

# ------------------------------------------------------------------ 3. garde des essais
verifier("essai : titre « [essai] »", mode("[essai] Disponible", "x") == "essai")
verifier("essai : « [essai pwa-qualite] »", mode("[essai pwa-qualite] Disponible", "x") == "essai")
verifier("essai : « Essai final », « Test V1-09 », « Alerte de test »", all(mode(t) == "essai" for t in ("Essai final", "Test V1-09 : x", "Alerte de test (pile media)")))
sys.argv = [os.path.join(SCRIPTS, "controle-nuit.py"), "--simuler"]
verifier("essai : script lancé avec --simuler", mode("Échec : stack") == "essai")
sys.argv = ["/tmp/bac/controle-nuit.py"]
open("/tmp/.notifs-essai-argv", "w").close()
sys.argv = ["/tmp/.notifs-essai-argv"]
verifier("essai : script hors de /srv/media-stack/scripts (bac d'essai)", mode("Échec : stack") == "essai")
sys.argv = [os.path.join(SCRIPTS, "tests", "notifs-politique-tests.py")]
verifier("essai : banc de scripts/tests/", mode("Échec : stack") == "essai")
os.remove("/tmp/.notifs-essai-argv")
sys.argv = ["-c"]
verifier("python -c (media-notifier.sh, media-slice.sh) : pas un essai", mode("Échec : stack") == "sonne")
sys.argv = [os.path.join(SCRIPTS, "controle-nuit.py")]
os.environ["NTFY_ESSAI"] = "1"
verifier("essai : NTFY_ESSAI=1", mode("Échec : stack") == "essai")
os.environ.pop("NTFY_ESSAI")
verifier("politique active pour le vrai serveur seulement", lc.politique_active("http://127.0.0.1:2586") and lc.politique_active(None)
         and not lc.politique_active("http://127.0.0.1:9/"))

# ------------------------------------------------------------------ 4. textes simples
A = [("Nouvel épisode : 12 12 12 S01E08", "12 12 12 S01E08 est disponible dans Kodi (0 h après sa sortie)."),
     ("Version mobile prête", "Space Goofs S01E02 : 0.0 Go, disponible 7 jours."),
     ("Version mobile prête", "Breaking Bad S01E01 : 2,2 Go, disponible 7 jours."),
     ("Problème : échec de media-stack.service", "L'unité media-stack.service a échoué. Détail : journalctl -u media-stack.service -n 50 --no-pager"),
     ("Échec : sauvegarde", "L'unité media-sauvegarde.service a échoué. Détail : journalctl -u media-sauvegarde.service"),
     ("Échec : isolement", "…"), ("media.slice : ÉCHEC, retour incomplet", "Journal : /var/lib/x/journal.log"),
     ("Écran noir persistant", "ReloadSkin non lancé"), ("Usure SSD : seuil depasse", "/dev/nvme0n1 : reserve 100 % (seuil 101)"),
     ("Certificat HTTPS de la maison", "le certificat a expiré"),
     ("Contrôle de la nuit : 2 points à voir", "• Montage AllDebrid : absent\n• Santé Radarr : Indexer unavailable"),
     ("Alerte : 2 points à voir", "- AllDebrid : premium inactif (expire)\n- Disque Trident : 30 Go libres (< 50 Go)")]
textes = []
for t, x in A:
    regle = lc.regle_de(t, x)[0]
    t2, x2 = lc.reformuler(regle, t, x)
    textes.append((t, t2, x2))
    verifier("texte simple (%s) : sans nom d'outil ni commande, une action ou « Rien à faire »" % t,
             (t2, x2) != (t, x) and not OUTILS.search(t2 + " " + x2) and re.search(r"Rien à faire|Ouvre|Éteins|prévois|redémarre|réessaie", x2, re.I))
verifier("version allégée : pas de « 0.0 Go »", "0.0" not in textes[1][2] and "0,0" not in textes[1][2])
verifier("aucun « télécharg » dans les textes qui sonnent (mot réservé au téléphone)", not any("élécharg" in a + b for _, a, b in textes))
B = [(t, x) for t, x, j, n in FAMILLES if j == "bilan"]
lignes = [lc.ligne_bilan(t, x) for t, x in B]
verifier("lignes du bilan (classe B) : sans nom d'outil ni commande%s" % [l for l in lignes if l and OUTILS.search(l)], not any(l and OUTILS.search(l) for l in lignes))
verifier("remplacement à vérifier : langues en clair", "italien, espagnol" in (lc.ligne_bilan(*B[[t for t, _ in B].index("Remplacement à vérifier")]) or ""))

# ------------------------------------------------------------------ 5. faux serveur ntfy : sujets, priorités, dédoublonnage, regroupement
MSG = []


def dec(v):
    g = re.match(r"=\?UTF-8\?B\?(.*)\?=$", v or "")
    return base64.b64decode(g.group(1)).decode() if g else (v or "")


class H(http.server.BaseHTTPRequestHandler):
    def do_POST(s):
        corps = s.rfile.read(int(s.headers.get("Content-Length") or 0))
        parts = [p for p in urllib.parse.urlparse(s.path).path.split("/") if p]
        if not parts:
            j = json.loads(corps)
            m = {"topic": j["topic"], "title": j.get("title", ""), "message": j.get("message", ""), "priority": j.get("priority", 3), "tags": j.get("tags") or []}
            seq = j.get("sequence_id")
        else:
            m = {"topic": parts[0], "title": dec(s.headers.get("Title")), "message": corps.decode(), "priority": int(s.headers.get("Priority") or 3),
                 "tags": [x for x in dec(s.headers.get("Tags")).split(",") if x]}
            seq = parts[1] if len(parts) > 1 else None
        m.update(event="message", time=int(time.time()), id="m%d" % len(MSG), sequence_id=seq or "m%d" % len(MSG))
        MSG.append(m)
        s.send_response(200); s.end_headers(); s.wfile.write(b"{}")

    def do_GET(s):
        u = urllib.parse.urlparse(s.path)
        sujets = u.path.strip("/").split("/")[0].split(",")
        q = urllib.parse.parse_qs(u.query)
        depuis = q.get("since", ["all"])[0]
        unite = {"s": 1, "m": 60, "h": 3600}.get(depuis[-1:])
        t0 = time.time() - int(depuis[:-1]) * unite if unite else (0 if depuis == "all" else int(depuis))
        out = [m for m in MSG if m["topic"] in sujets and m["time"] >= t0 - 1]
        s.send_response(200); s.end_headers(); s.wfile.write("".join(json.dumps(m) + "\n" for m in out).encode())

    def log_message(s, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp(prefix="notifs-politique-")
lc.FICHIERS_ENV = []
os.environ.update(NTFY_TOKEN="jeton-factice", NTFY_TOPIC="media", NOTIFS_POLITIQUE="force")
lc.NTFY_URL = "http://127.0.0.1:%d/" % srv.server_address[1]
reel = lc.heures_calmes_maintenant
lc.heures_calmes_maintenant = lambda maintenant=None: False


def envoyer(*a, **k):
    n = len(MSG)
    ok = lc.ntfy(*a, **k)
    return ok, MSG[n:]


ok, m = envoyer("Problème : échec de media-reperes.service", "L'unité a échoué.", priorite=4, categorie="probleme")
verifier("jour : échec d'une unité -> sujet du bilan (pas le téléphone)", ok and [x["topic"] for x in m] == [lc.SUJET_BILAN])
ok, m = envoyer("Problème : échec de media-stack.service", "L'unité a échoué.", priorite=4, categorie="probleme")
verifier("jour : panne de la pile -> téléphone, priorité 4, texte simple", m and m[0]["topic"] == "media" and m[0]["priority"] >= 4
         and m[0]["title"] == "La médiathèque ne démarre pas" and not OUTILS.search(m[0]["message"]))
ok, m = envoyer("Disque Trident : disque absent (débranché ou hors tension)", "Alerte.", priorite=5, categorie="probleme", regrouper=False)
verifier("garde des disques : alerte URGENTE inchangée (téléphone, priorité 5, texte d'origine)",
         m and m[0]["topic"] == "media" and m[0]["priority"] == 5 and m[0]["title"].startswith("Disque Trident"))
ok, m = envoyer("Nouvel épisode : 12 12 12 S01E08", "12 12 12 S01E08 est disponible dans Kodi (0 h après sa sortie).", 3, ["tv"], categorie="ajout",
                fiche=("tv", 123))
verifier("jour : nouvel épisode -> téléphone, avec le son (priorité 3), titre simple, bouton vers la fiche",
         m and m[0]["topic"] == "media" and m[0]["priority"] == 3 and m[0]["title"] == "12 12 12 : nouvel épisode" and "Kodi" not in m[0]["message"])
ok, m = envoyer("Nouvel épisode : 12 12 12 S01E08", "12 12 12 S01E08 est disponible dans Kodi (2 h après sa sortie).", 3, ["tv"], categorie="ajout")
verifier("même épisode une 2e fois : aucune nouvelle notification", ok and m == [])
MSG.append({"event": "message", "time": int(time.time()), "id": "page1", "sequence_id": "dem-1", "topic": "media", "title": "Disponible",
            "message": "12 12 12 (2026) est disponible (S01E09).", "priority": 3, "tags": ["white_check_mark"]})
ok, m = envoyer("Nouvel épisode : 12 12 12 S01E09", "12 12 12 S01E09 est disponible dans Kodi (0 h après sa sortie).", 3, ["tv"], categorie="ajout")
verifier("épisode déjà annoncé « Disponible » par la page : pas de deuxième sonnerie", ok and m == [])
envoyer("Nouvel épisode : Lost S01E01", "Lost S01E01 est disponible dans Kodi.", 3, ["tv"], categorie="ajout")
envoyer("Nouvel épisode : Lost S01E02", "Lost S01E02 est disponible dans Kodi.", 3, ["tv"], categorie="ajout")
ok, m = envoyer("Nouvel épisode : Lost S01E03", "Lost S01E03 est disponible dans Kodi.", 3, ["tv"], categorie="ajout")
lost = [x for x in MSG if x["title"].startswith("Lost")]
verifier("une saison qui arrive = UNE notification mise à jour (« Lost : 3 épisodes disponibles »), mises à jour sans son",
         len({x["sequence_id"] for x in lost}) == 1 and lost[-1]["title"] == "Lost : 3 épisodes disponibles" and lost[-1]["priority"] == 2
         and lost[0]["priority"] == 3 and "épisodes 1, 2 et 3" in lost[-1]["message"])
ok, m = envoyer("Version mobile prête", "Breaking Bad S01E01 : 2,2 Go, disponible 7 jours.", categorie="ajout", ouvrir="https://x/m.mp4", regrouper=False)
verifier("version allégée demandée : téléphone, avec le son", m and m[0]["topic"] == "media" and m[0]["priority"] == 3)
ok, m = envoyer("Bilan du matin : rien à faire", "Arrivé : …", categorie="nuit", regrouper=False)
verifier("bilan du matin : sur le téléphone sans son (priorité 2)", m and m[0]["topic"] == "media" and m[0]["priority"] == 2)
ok, m = envoyer("[essai] Disponible", "x", categorie="ajout")
verifier("essai : canal muet, jamais le sujet réel", m and m[0]["topic"] == lc.SUJET_ESSAI)
ok, m = envoyer("Tests de la nuit : 1 rouge", "x", topic="autre-sujet")
verifier("sujet imposé par l'appelant : respecté", m and m[0]["topic"] == "autre-sujet")
ok, m = envoyer("Titre é", "msg", priorite=4, tags=["a"], clic="http://x")
verifier("titre absent de la table : ancien format inchangé (JSON, priorité de l'appelant)", m and m[0]["topic"] == "media" and m[0]["priority"] == 4)
lc.heures_calmes_maintenant = lambda maintenant=None: True
ok, m = envoyer("Nouvel épisode : Dune S01E01", "Dune S01E01 est disponible dans Kodi.", 3, ["tv"], categorie="ajout")
verifier("nuit : nouvel épisode -> bilan du matin", m and m[0]["topic"] == lc.SUJET_BILAN)
ok, m = envoyer("Problème : échec de media-stack.service", "x", priorite=4, categorie="probleme")
verifier("nuit : panne de la pile -> téléphone", m and m[0]["topic"] == "media")
lc.heures_calmes_maintenant = lambda maintenant=None: False

# coupure : comportement d'avant, à l'identique (même requête que sans la politique)
open(os.path.join(tmp, "politique.off"), "w").close()
os.environ["NOTIFS_POLITIQUE"] = "0"
ok, m = envoyer("Problème : échec de media-reperes.service", "L'unité a échoué. Détail : journalctl", priorite=4, categorie="probleme", regrouper=False)
verifier("coupure (NOTIFS_POLITIQUE=0) : échec d'unité sur le téléphone comme avant (priorité 4, texte d'origine)",
         m and m[0]["topic"] == "media" and m[0]["priority"] == 4 and "journalctl" in m[0]["message"] and m[0]["title"] == "Échec : reperes")
verifier("coupure : page et Sonarr / Radarr comme avant", nc.sujet_page("Téléchargement lancé", JOUR) is None and lc.sujet_externe("applis", JOUR) is None)
os.environ["NOTIFS_POLITIQUE"] = "force"
srv.shutdown()

# ------------------------------------------------------------------ 6. page, Sonarr / Radarr, séance
os.environ.pop("NOTIFS_POLITIQUE")
nc.INTERRUPTEUR_POLITIQUE = os.path.join(tmp, "absent.off")
lc.heures_calmes_maintenant = reel
verifier("page : « Disponible » de jour -> téléphone", nc.sujet_page("Disponible", JOUR) is None)
verifier("page : « Disponible » la nuit -> bilan", nc.sujet_page("Disponible", NUIT) == nc.SUJET_NUIT)
verifier("page : « Version choisie » (nouveau nom, pwa-design-20261223b) -> hors téléphone", nc.sujet_page("Version choisie", JOUR) == nc.SUJET_NUIT
         and mode("Version choisie", "x") == "journal")
verifier("page : « Téléchargement lancé » jour et nuit -> hors téléphone", nc.sujet_page("Téléchargement lancé", JOUR) == nc.SUJET_NUIT
         and nc.sujet_page("Téléchargement lancé", NUIT) == nc.SUJET_NUIT)
verifier("page : sorte inconnue = sujet() d'avant", nc.sujet_page("Supprimé", JOUR) == nc.sujet(False, JOUR) and nc.sujet_page("Supprimé", NUIT) == nc.sujet(False, NUIT))
nc.INTERRUPTEUR_POLITIQUE = os.path.join(tmp, "politique.off")
verifier("page : coupure -> exactement sujet() d'avant", nc.sujet_page("Téléchargement lancé", JOUR) is None and nc.sujet_page("Disponible", NUIT) == nc.SUJET_NUIT)
verifier("Sonarr / Radarr et séance : hors téléphone de jour comme de nuit",
         lc.sujet_externe("applis", JOUR) == lc.SUJET_BILAN and lc.sujet_externe("applis", NUIT) == lc.SUJET_BILAN and lc.sujet_externe("hebdo", JOUR) == lc.SUJET_BILAN)

# ------------------------------------------------------------------ 7. bilan du matin : 10 lignes au plus, sans nom d'outil
spec = importlib.util.spec_from_file_location("bilan_matin", os.path.join(SCRIPTS, "bilan-matin.py"))
bm = importlib.util.module_from_spec(spec); spec.loader.exec_module(bm)
t0 = datetime.datetime(2026, 12, 22, 7, 30).timestamp()
msgs = [{"time": t0 + 3600 * h, "title": t, "message": x, "tags": [], "topic": lc.SUJET_BILAN} for h, (t, x, j, n) in enumerate(FAMILLES) if j in ("bilan", "journal")]
d = {"debut": t0, "fin": t0 + 86400, "erreurs": [], "messages": msgs,
     "arr": {"films": [(1, "Dune")], "films_ameliores": [], "episodes": {(5, 1, "Lost"): {1, 2}}, "episodes_ameliores": {}},
     "langue": {"faits": [{"cle": "film:7", "titre": "X", "statut": "fait"}], "annules": [{"titre": "The Innocent S01", "message": "durée"}], "a_part": [], "tuile": {}},
     "sante": {"tests": (18, 1, ["vus"]), "sauvegarde_age_h": 3.0, "test_sauvegarde": "ok", "restaurations": [], "pool": (25, 9000.0), "trident": (95, 1062.0),
               "controle": {"controles": [{"nom": "Conteneurs", "ok": True, "detail": "19 en marche", "grave": True}]}, "unites_ko": []}}
b = bm.composer(d)
print("--- bilan d'une journée chargée ---\n" + b["texte"] + "\n---")
verifier("bilan : 10 lignes au plus", len(b["texte"].splitlines()) <= 10)
verifier("bilan : aucun nom d'outil ni commande", not OUTILS.search(b["texte"]))
verifier("bilan : les messages silencieux du jour sont repris (compte)", re.search(r"\(\d+ messages? de la (nuit|journée)", b["texte"]) is not None)
verifier("bilan : fenêtre de 24 h (depuis le bilan de la veille)", bm.fenetre("20261224")[0] == datetime.datetime(2026, 12, 23, 7, 30).timestamp())

# environnement-20261225 (audit F8) : refus 429 du relais public comptés au contrôle de nuit (texte fabriqué, aucun appel à docker)
import importlib.util as _iu
_sp = _iu.spec_from_file_location("controle_nuit_429", os.path.join(SCRIPTS, "controle-nuit.py"))
cn = _iu.module_from_spec(_sp); _sp.loader.exec_module(cn)
_l = "2026/12/23 21:08:09 WARN Unable to publish poll request, the upstream server responded with HTTP 429 Too Many Requests; you may\n"
verifier("contrôle : aucun refus 429 -> ok", cn.notifications_refusees("INFO rien\n") == 0 and cn.R[-1]["ok"] and not cn.R[-1]["grave"])
verifier("contrôle : refus 429 sous le seuil -> ok, comptés", cn.notifications_refusees(_l * cn.SEUIL_429) == cn.SEUIL_429 and cn.R[-1]["ok"])
verifier("contrôle : refus 429 au-delà du seuil -> à voir (jamais une anomalie)",
         cn.notifications_refusees(_l * (cn.SEUIL_429 + 1)) == cn.SEUIL_429 + 1 and not cn.R[-1]["ok"] and not cn.R[-1]["grave"])

print("=> %d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
