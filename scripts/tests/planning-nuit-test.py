#!/usr/bin/env python3
"""Essai HORS LIGNE du planning de nuit (planning-nuit-20261228) : verrou commun /run/media-nuit-gpu.lock et horaires décalés.

Lit les fichiers .service et .timer du dépôt (scripts/), jamais ceux de /etc/systemd/system ; aucune unité lancée, aucun réseau.
Vérifie :
  - chaque tâche GPU ou gros lecteur passe par « flock -o --verbose -w N -E 75 /run/media-nuit-gpu.lock », crée le fichier hors bac à
    sable (ExecStartPre=+touch), compte 75 comme un passage sauté (SuccessExitStatus) et garde au moins 10 min de travail après l'attente ;
  - les horaires décalés (tests 00:30, dv-cm 04:35 jusqu'à 05:15, trailarr-kodi 04:27, sauvegarde GitHub 05:10) ;
  - aucune paire de tâches verrouillées ne part à la même minute ; son-animation obtient le verrou avant la fin de sa fenêtre de prise (03:32 ; départ 03:02 depuis
    coherence-calendrier-20261229, la fenêtre est relue dans scripts/qualite/son-animation.py) ;
  - st-suite-20261228 : la traduction (01:30) ne prend plus rien après son heure limite (HEURE_LIMITE de st-traduire-nuit.py, ou
    « --jusqua » de l'unité) ; cette limite, plus le temps laissé à l'élément en cours, tombe avant la fin de l'attente de CHAQUE tâche
    suivante (départ de HORAIRES_ATTENDUS + « flock -w ») : OCR, synchro Bazarr, remux, son, skin, DV ne sont plus sautés à cause d'elle ;
    durées réelles de /var/lib/media-durees et de l'état de la traduction relues pour information quand elles sont lisibles ;
  - bilan-juste-20261229 : le rapport de couverture des sous-titres part après le bilan des traductions (07:05) et finit avant le bilan
    du matin (07:30), qui le lit ; il reste hors du verrou commun (lecture seule, 10 à 26 s) ;
  - pistes-nuit-20261229 : le lot des pistes par défaut (05:25) part après la dernière prise de dv-cm (05:15), renonce au verrou avant le
    départ de la garde de la page (05:45) et, verrou obtenu au dernier moment, finit avant que celle-ci renonce ;
  - la copie GitHub et l'essai de restauration attendent la fin de sauvegarder-configs.sh (/run/lock/media-sauvegarde.lock) ;
  - le comportement réel de flock(1) sur un verrou temporaire : exclusion, code 75 à l'expiration, verrou rendu à la fin.
Lancer : python3 -I scripts/tests/planning-nuit-test.py   (code 0 = tout vert)"""
import os, re, shutil, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(ICI, ".."))
VERROU = "/run/media-nuit-gpu.lock"
VERROUILLEES = ["media-st-traduire", "media-st-ocr", "media-bazarr-synchro-lot", "media-remux-file", "media-son-animation",
                "media-dv-cm", "media-tests-nuit", "media-pwa-garde", "media-st-calage", "media-skin-suivi",
                "media-st-ocr-jour", "media-st-suspects", "media-pistes-defaut-lot", "media-st-traduire-jour"]   # srt-suspects-20261228 : 06:40, après le calage ; chaine-langues-20261228 : OCR de jour, même verrou (attente courte : une tâche lourde tourne = passage sauté)
# horaires installés hors de ce chantier (drop-ins .timer.d du dépôt) : bazarr-synchro-lot 02:50 (20-horaire-20261222.conf)
HORAIRES_ATTENDUS = {"media-tests-nuit": ["00:30"], "media-dv-cm": ["04:35"], "media-trailarr-kodi": ["04:27", "14:00", "21:30"],
                     "media-sauvegarde-github": ["05:10"], "media-st-traduire": ["01:30"], "media-st-ocr": ["03:35"],
                     "media-remux-file": ["03:10"], "media-son-animation": ["03:02"], "media-pwa-garde": ["05:45"], "media-skin-suivi": ["04:15"], "media-st-calage": ["06:20"], "media-st-suspects": ["06:40"],
                     "media-st-ocr-jour": ["08:40", "10:40", "12:40", "14:40", "16:40"],
                     "media-pistes-defaut-lot": ["05:25"],
                     "media-st-traduire-jour": ["10:05", "12:05", "14:05"]}   # pistes-nuit-20261229 : entre dv-cm et pwa-garde ; st-debit-20261229 : traduction de jour ; toutes deux installées le 29/12/2026 (minuteries-finitions-20261229)
ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (str(detail)[:400],)), flush=True)


def lire(nom):
    with open(os.path.join(SCRIPTS, nom), encoding="utf-8") as f:
        return f.read()


def cles(texte, cle):
    return [l.split("=", 1)[1] for l in texte.splitlines() if l.startswith(cle + "=")]


def duree_s(v):
    v = v.strip()
    if v.isdigit():
        return int(v)
    total = 0
    for n, u in re.findall(r"(\d+)\s*(h|min|s)", v):
        total += int(n) * {"h": 3600, "min": 60, "s": 1}[u]
    return total


def heures(timer):
    hs = []
    for v in cles(lire(timer + ".timer"), "OnCalendar"):
        m = re.search(r"(\d{2}):(\d{2})(?::\d{2})?$", v.strip())
        if m:
            hs.append("%s:%s" % m.groups())
    return hs


def minutes(hm):
    h, m = hm.split(":")
    return int(h) * 60 + int(m)


# 1. verrou commun dans chaque service
attentes = {}
for u in VERROUILLEES:
    s = lire(u + ".service")
    ex = cles(s, "ExecStart")
    m = re.match(r"/usr/bin/flock -o --verbose -w (\d+) -E 75 " + re.escape(VERROU) + r" (/\S+)", ex[0] if ex else "")
    verifier("%s : un seul ExecStart, sous flock du verrou commun" % u, len(ex) == 1 and m is not None, ex)
    if not m:
        continue
    w = int(m.group(1)); attentes[u] = w
    verifier("%s : programme lancé par chemin absolu existant" % u, os.path.exists(m.group(2)), m.group(2))
    verifier("%s : fichier du verrou créé hors bac à sable" % u, "+/usr/bin/touch " + VERROU in cles(s, "ExecStartPre"))
    succes = " ".join(cles(s, "SuccessExitStatus")).split()
    verifier("%s : code 75 (verrou non obtenu) = passage sauté" % u, "75" in succes, succes)
    to = duree_s(cles(s, "TimeoutStartSec")[-1])
    verifier("%s : TimeoutStartSec (%d s) >= attente (%d s) + 10 min" % (u, to, w), to >= w + 600)
    verifier("%s : priorité basse gardée" % u, any(int(n) >= 10 for n in cles(s, "Nice")) and "idle" in cles(s, "IOSchedulingClass"))

# 2. horaires
for t, att in HORAIRES_ATTENDUS.items():
    verifier("%s.timer : %s" % (t, ", ".join(att)), sorted(heures(t)) == sorted(att), heures(t))
verifier("dv-cm : aucun titre commencé après 05:15 (avant si-bench du dimanche 05:30)",
         "--jusqua 05:15" in cles(lire("media-dv-cm.service"), "ExecStart")[0])

departs = {}
for u in VERROUILLEES:
    hs = heures(u)
    dd = os.path.join(SCRIPTS, u + ".timer.d")       # un drop-in « OnCalendar= » puis une valeur remplace l'horaire du .timer
    for d in sorted(os.listdir(dd)) if os.path.isdir(dd) else []:
        with open(os.path.join(dd, d), encoding="utf-8") as f:
            v = [x for x in cles(f.read(), "OnCalendar") if x.strip()]
        if v:
            hs = [re.search(r"(\d{2}:\d{2})", x).group(1) for x in v]
    departs[u] = [h for h in hs if minutes(h) < 8 * 60]
# chaine-langues-20261228 : l'OCR de jour ne part jamais la nuit (01:00-07:00 : media-st-ocr) ni en soirée (17:00-23:00), n'attend presque
# pas le verrou (il ne doit pas faire la queue derrière une tâche de nuit) et ne modifie pas l'unité de nuit
hj = heures("media-st-ocr-jour")
verifier("st-ocr-jour : passages entre 08:00 et 17:00 seulement", hj and all(8 * 60 <= minutes(h) < 17 * 60 for h in hj), hj)
verifier("st-ocr-jour : attente du verrou d'une minute au plus", attentes.get("media-st-ocr-jour", 9999) <= 60, attentes.get("media-st-ocr-jour"))
exj, exn = cles(lire("media-st-ocr-jour.service"), "ExecStart")[0], cles(lire("media-st-ocr.service"), "ExecStart")[0]
verifier("st-ocr-jour : même script que la nuit, sans --nuit (ni fenêtre ni plafond de nuit), avec une limite par passage",
         "/srv/media-stack/scripts/st-ocr-pgs.py --appliquer --tout --modes complet,forcee" in exj and "--nuit" not in exj and "--limite " in exj, exj)
verifier("st-ocr (nuit) : inchangé (--nuit --plafond-nuit 4, attente 2400 s)", exn.endswith("--nuit --plafond-nuit 4") and "-w 2400 " in exn, exn)
verifier("st-ocr-jour : codes 2 (passage en cours), 3 (box) et 4 (station chargée) = arrêt normal",
         {"2", "3", "4"} <= set(" ".join(cles(lire("media-st-ocr-jour.service"), "SuccessExitStatus")).split()))
# st-debit-20261229 : la traduction de jour ne part ni la nuit ni en soirée, n'attend presque pas le verrou, garde un plafond borné par
# passage, ne part pas dans la demi-heure qui suit un départ de l'OCR de jour (il tient le verrou une heure) et laisse l'unité de nuit telle quelle
tj = heures("media-st-traduire-jour")
verifier("st-traduire-jour : quelques passages (2 à 4), entre 10:00 et 17:00 seulement", 2 <= len(tj) <= 4 and all(10 * 60 <= minutes(h) < 17 * 60 for h in tj), tj)
verifier("st-traduire-jour : attente du verrou d'une minute au plus", attentes.get("media-st-traduire-jour", 9999) <= 60, attentes.get("media-st-traduire-jour"))
extj = cles(lire("media-st-traduire-jour.service"), "ExecStart")[0]
plafond = re.search(r" --n (\d+)\b", extj)
verifier("st-traduire-jour : même script que la nuit, --appliquer --hors-nuit --jour, plafond par passage de 1 à 6",
         "/srv/media-stack/scripts/st-traduire-nuit.py --appliquer --hors-nuit --jour" in extj and plafond is not None and 1 <= int(plafond.group(1)) <= 6, extj)
verifier("st-traduire-jour : aucun départ entre un départ de l'OCR de jour et 75 min après (verrou tenu), 30 min au moins avant le suivant",
         all(not (minutes(o) - 30 < minutes(h) < minutes(o) + 75) for h in tj for o in hj), (tj, hj))
verifier("st-traduire-jour : alerte en cas d'échec ; garde d'origine gardée (sautée si l'unité n'est pas dans le dépôt de main)",
         "media-notifier-echec@%n.service" in cles(lire("media-st-traduire-jour.service"), "OnFailure")
         and "/srv/media-stack/scripts/media-st-traduire-jour.service" in cles(lire("media-st-traduire-jour.service"), "ConditionPathExists"))
socle = lambda u: [l for l in lire(u + ".service.d/40-socle-durcissement-20261228.conf").splitlines() if l and not l.startswith("#")]
verifier("st-traduire-jour : même durcissement que media-st-traduire", socle("media-st-traduire-jour") == socle("media-st-traduire") and len(socle("media-st-traduire")) > 5)
verifier("st-traduire (nuit) : unité inchangée (ni --hors-nuit ni --jour, attente 1800 s)",
         "--jour" not in cles(lire("media-st-traduire.service"), "ExecStart")[0] and "--hors-nuit" not in cles(lire("media-st-traduire.service"), "ExecStart")[0]
         and attentes.get("media-st-traduire") == 1800)
verifier("bazarr-synchro-lot : horaire du drop-in (02:50) relu", departs.get("media-bazarr-synchro-lot") == ["02:50"], departs.get("media-bazarr-synchro-lot"))
vus = {}
for u, hs in departs.items():
    for h in hs:
        vus.setdefault(h, []).append(u)
doubles = {h: us for h, us in vus.items() if len(us) > 1}
verifier("aucune paire de tâches verrouillées à la même minute", not doubles, doubles)
fin_attente = minutes(departs["media-son-animation"][0]) + attentes.get("media-son-animation", 0) // 60
# coherence-calendrier-20261229 : la fenêtre est celle du code (FENETRE de son-animation.py), et elle commence à l'heure de la minuterie
mf = re.search(r"^FENETRE = \(\((\d+), (\d+)\), \((\d+), (\d+)\), \((\d+), (\d+)\)\)", lire("qualite/son-animation.py"), re.M)
fen = [int(x) for x in mf.groups()] if mf else []
verifier("son-animation : fenêtre du code lue, début = heure de la minuterie", bool(fen) and fen[0] * 60 + fen[1] == minutes(departs["media-son-animation"][0]), (fen, departs["media-son-animation"]))
fin_prise = fen[2] * 60 + fen[3] if fen else 0
verifier("son-animation : attente du verrou finie avant la fin de sa fenêtre de prise (%02d:%02d)" % divmod(fin_prise, 60), fin_attente <= fin_prise, fin_attente)
verifier("son-animation : fenêtre entre deux filets horaires de rapatriement (*:35) : prise finie avant 03:35", fen[:2] > [2, 35] and fin_prise < minutes("03:35"), fen)

# pistes-nuit-20261229 : le lot des pistes par défaut se glisse entre dv-cm (plus aucun titre commencé après 05:15) et la garde de la page
# (05:45). Il renonce au verrou avant 05:45 (jamais deux tâches en attente à la fois sur ce créneau) ; verrou obtenu à la dernière seconde,
# son délai total (TimeoutStartSec, attente comprise) finit avant que la garde de la page renonce : elle n'est jamais sautée à cause de lui.
lot, sl = "media-pistes-defaut-lot", lire("media-pistes-defaut-lot.service")
jusqua = re.search(r"--jusqua (\d{2}:\d{2})", cles(lire("media-dv-cm.service"), "ExecStart")[0]).group(1)
dl = minutes(departs[lot][0])
verifier("pistes-defaut-lot : départ (%s) après la dernière prise de dv-cm (%s)" % (departs[lot][0], jusqua), dl > minutes(jusqua))
verifier("pistes-defaut-lot : renonce au verrou avant le départ de pwa-garde (05:45)", dl + attentes[lot] / 60 <= minutes(departs["media-pwa-garde"][0]) - 2,
         (dl, attentes.get(lot)))
verifier("pistes-defaut-lot : délai total fini avant que pwa-garde renonce au verrou",
         dl + 2 + duree_s(cles(sl, "TimeoutStartSec")[-1]) / 60 <= minutes(departs["media-pwa-garde"][0]) + attentes["media-pwa-garde"] / 60)
verifier("pistes-defaut-lot : départ étalé de 2 min au plus", duree_s(cles(lire(lot + ".timer"), "RandomizedDelaySec")[0]) <= 120)
exl = cles(sl, "ExecStart")[0]
verifier("pistes-defaut-lot : --appliquer --nuit, lot borné réglable (40 par défaut), --exiger-st-fr, jamais --debrid ni --fichier",
         exl.endswith("pistes-defaut-corriger.py --appliquer --nuit --limite ${PISTES_LOT_N} --exiger-st-fr") and "Environment=PISTES_LOT_N=40" in sl, exl)
verifier("pistes-defaut-lot : codes 75 (verrou) et 3 (la box lit) = passage sauté ; 1 et 2 restent des échecs",
         set(" ".join(cles(sl, "SuccessExitStatus")).split()) == {"75", "3"})

# 2 bis. st-suite-20261228 : budget de temps de la traduction sous le verrou commun. Passé son heure limite elle ne prend plus rien ;
# l'élément en cours finit (DUREE_ELEMENT_MAX_MIN comptées) ; le verrou doit être rendu avant que la première tâche suivante renonce.
src = lire("st-traduire-nuit.py")
cst = lambda nom: (re.search(r"^%s = \"?([0-9:]+)\"?" % nom, src, re.M) or [None, None])[1]
ex_t = cles(lire("media-st-traduire.service"), "ExecStart")[0]
m = re.search(r"--jusqua (\d{2}:\d{2})", ex_t)
limite = m.group(1) if m else cst("HEURE_LIMITE")
verifier("st-traduire : heure limite de prise réglée (%s)" % limite, bool(limite) and re.match(r"^\d{2}:\d{2}$", limite or "") is not None, limite)
if limite:
    element, marge_film = int(cst("DUREE_ELEMENT_MAX_MIN") or 0), int(cst("MARGE_FILM_LIMITE_MIN") or 0)
    SUIVANTES = ["media-st-ocr", "media-bazarr-synchro-lot", "media-remux-file", "media-son-animation", "media-skin-suivi", "media-dv-cm"]
    echeances = {u: minutes(departs[u][0]) + attentes[u] // 60 for u in SUIVANTES if departs.get(u) and u in attentes}
    verifier("st-traduire : les six tâches suivantes du verrou ont un départ et une attente connus", len(echeances) == len(SUIVANTES), echeances)
    premiere = min(echeances, key=echeances.get) if echeances else None
    hhmm = lambda v: "%02d:%02d" % divmod(v, 60)
    print("  info  fin d'attente du verrou : " + ", ".join("%s %s" % (u[6:], hhmm(v)) for u, v in sorted(echeances.items(), key=lambda x: x[1])))
    # nuit-reordre-20261230 : st-ocr à 03:35 ; (ne dépend plus de l'heure de st-ocr)
    verifier("st-traduire : la première tâche du verrou à renoncer est connue et la limite lui laisse l'élément en cours (%s, %s)" % ((premiere or "?")[6:], hhmm(echeances[premiere]) if premiere else "?"),
             premiere is not None and minutes(limite) + element <= echeances[premiere], (premiere, echeances.get(premiere)))
    verifier("st-traduire : temps laissé à l'élément en cours d'au moins 15 min, film compté 15 min de plus au moins", element >= 15 and marge_film >= 15,
             (element, marge_film))
    for u, v in sorted(echeances.items(), key=lambda x: x[1]):
        verifier("st-traduire : limite %s + %d min <= fin d'attente de %s (%s)" % (limite, element, u[6:], hhmm(v)), minutes(limite) + element <= v)
    depart_t = minutes(HORAIRES_ATTENDUS["media-st-traduire"][0])
    verifier("st-traduire : au moins 45 min de prise après son départ (%s -> %s)" % (HORAIRES_ATTENDUS["media-st-traduire"][0], limite),
             minutes(limite) - depart_t >= 45, minutes(limite) - depart_t)
    verifier("st-traduire : la limite reste dans sa nuit (après le départ, avant 06:30)", depart_t < minutes(limite) <= minutes("06:30"))
    # durées réelles (lecture seule, pour information : absentes ou illisibles dans le bac à sable des essais, rien n'est jugé)
    try:
        import glob, json
        nuits = []
        for f in sorted(glob.glob("/var/lib/media-durees/*.jsonl"))[-2:]:
            with open(f, encoding="utf-8") as fh:
                for l in fh:
                    if '"st-traduire"' in l:
                        d = json.loads(l)
                        if d.get("tache") == "st-traduire":
                            nuits.append(int(d.get("duree") or 0))
        with open("/var/lib/media-st-traduire/etat.json", encoding="utf-8") as fh:
            unes = [int(x["duree_s"]) for x in json.load(fh).get("faits") or [] if x.get("duree_s")]
        print("  info  durées réelles : %d passage(s) de traduction relevé(s) (le plus long %d s) ; %d élément(s) mesuré(s) (le plus long %d s, "
              "pour %d s comptées)" % (len(nuits), max(nuits or [0]), len(unes), max(unes or [0]), element * 60))
    except Exception as e:
        print("  info  durées réelles non lues (%s)" % type(e).__name__)

# 3. sauvegardes : attente de sauvegarder-configs.sh
for u in ("media-sauvegarde-github", "media-config-restauration"):
    pre = cles(lire(u + ".service"), "ExecStartPre")
    verifier("%s : attend /run/lock/media-sauvegarde.lock sans échouer" % u,
             any(p.startswith("-/usr/bin/flock -w ") and "/run/lock/media-sauvegarde.lock" in p for p in pre), pre)
verifier("sauvegarder-configs.sh tient bien /run/lock/media-sauvegarde.lock",
         "/run/lock/media-sauvegarde.lock" in lire("sauvegarder-configs.sh"))
s = lire("media-config-restauration.service")
verifier("config-restauration : TimeoutStartSec couvre 30 min d'attente + 15 min", duree_s(cles(s, "TimeoutStartSec")[-1]) >= 2700)

# 3 bis. bilan-juste-20261229 : le rapport de couverture des sous-titres (st-couverture.py) est lu par le bilan du matin. Il doit partir
# après le bilan des traductions (07:05, délai aléatoire compris) et finir avant le bilan du matin (07:30), avec une large marge sur sa
# durée mesurée (10 à 26 s). Lecture seule et légère : il ne prend pas le verrou commun de nuit (il ne ferait qu'attendre derrière le
# calage ou les suspects de 06:20 / 06:40 et arriverait après le bilan).
COUV_BUDGET_S = 300              # durée comptée pour le rapport (mesurée : 10 à 26 s)
tc, sc = lire("media-st-couverture.timer"), lire("media-st-couverture.service")
h_couv, h_bilan, h_trad = heures("media-st-couverture"), heures("media-bilan-matin"), heures("media-st-traduire-bilan")
alea = lambda t: max([duree_s(v) for v in cles(t, "RandomizedDelaySec")] or [0])
precision = lambda t: max([duree_s(v) for v in cles(t, "AccuracySec")] or [60])       # précision par défaut de systemd : 1 min
verifier("st-couverture, bilan du matin, bilan des traductions : un seul départ chacun", [len(h_couv), len(h_bilan), len(h_trad)] == [1, 1, 1],
         (h_couv, h_bilan, h_trad))
if h_couv and h_bilan and h_trad:
    fin_couv = minutes(h_couv[0]) * 60 + alea(tc) + precision(tc) + COUV_BUDGET_S
    verifier("st-couverture (%s) : finie avant le bilan du matin (%s), 5 min comptées, délai aléatoire et précision compris" % (h_couv[0], h_bilan[0]),
             fin_couv <= minutes(h_bilan[0]) * 60, "%02d:%02d:%02d" % (fin_couv // 3600, fin_couv // 60 % 60, fin_couv % 60))
    tt = lire("media-st-traduire-bilan.timer")
    verifier("st-couverture : part après le dernier départ possible du bilan des traductions (%s + délai aléatoire + précision)" % h_trad[0],
             minutes(h_couv[0]) * 60 >= minutes(h_trad[0]) * 60 + alea(tt) + precision(tt), (h_couv, h_trad, alea(tt)))
    verifier("bilan du matin : départ à l'heure dite, sans délai aléatoire", alea(lire("media-bilan-matin.timer")) == 0)
verifier("st-couverture : hors du verrou commun de nuit (ni flock, ni liste des tâches verrouillées)",
         "flock" not in sc and VERROU not in sc and "media-st-couverture" not in VERROUILLEES, cles(sc, "ExecStart"))
verifier("st-couverture : délai maximal de l'unité au moins égal aux 5 min comptées", duree_s((cles(sc, "TimeoutStartSec") or ["0"])[-1]) >= COUV_BUDGET_S)
verifier("st-couverture : aucun départ à la minute d'une tâche verrouillée", not (set(h_couv) & set(vus)), sorted(set(h_couv) & set(vus)))
try:                             # durées réelles (lecture seule, pour information : illisibles dans le bac à sable des essais, rien n'est jugé)
    import glob as _glob, json as _json
    durees = []
    for f in sorted(_glob.glob("/var/lib/media-durees/*.jsonl"))[-2:]:
        with open(f, encoding="utf-8") as fh:
            durees += [int(_json.loads(l).get("duree") or 0) for l in fh if '"st-couverture"' in l]
    print("  info  st-couverture : %d passage(s) relevé(s), le plus long %d s (pour %d s comptées)" % (len(durees), max(durees or [0]), COUV_BUDGET_S))
except Exception as e:
    print("  info  st-couverture : durées réelles non lues (%s)" % type(e).__name__)

# 4. comportement réel de flock(1) (verrou temporaire, jamais /run/media-nuit-gpu.lock)
FLOCK = shutil.which("flock")
verifier("flock(1) présent", FLOCK is not None)
if FLOCK:
    T = tempfile.mkdtemp(prefix="planning-nuit-")
    v = os.path.join(T, "verrou.lock")
    try:
        p = subprocess.Popen([FLOCK, "-o", "-w", "5", "-E", "75", v, "sleep", "3"])
        time.sleep(0.5)
        r = subprocess.run([FLOCK, "-o", "--verbose", "-w", "1", "-E", "75", v, "true"], capture_output=True, text=True)
        verifier("verrou tenu : la seconde tâche sort en 75 après l'attente", r.returncode == 75, (r.returncode, r.stderr))
        p.wait(timeout=10)
        r = subprocess.run([FLOCK, "-o", "-w", "1", "-E", "75", v, "sh", "-c", "exit 4"], capture_output=True, text=True)
        verifier("verrou rendu à la fin ; code de la tâche transmis tel quel (4)", r.returncode == 4, r.returncode)
        os.chmod(T, 0o555)   # dossier en lecture seule : le fichier existant reste verrouillable (cas ProtectSystem=strict)
        r = subprocess.run([FLOCK, "-o", "-w", "1", "-E", "75", v, "true"], capture_output=True, text=True)
        verifier("fichier existant, dossier en lecture seule : verrou obtenu", r.returncode == 0 or os.geteuid() == 0, (r.returncode, r.stderr))
    finally:
        os.chmod(T, 0o755)
        shutil.rmtree(T, ignore_errors=True)

print("planning-nuit : %d ok, %d KO" % (ok, ko))
sys.exit(1 if ko else 0)
