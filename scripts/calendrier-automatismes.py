#!/usr/bin/env python3
"""calendrier-automatismes.py : carte réelle des minuteries media-* (chantier bilan-matin-20261223). LECTURE SEULE de systemd, du journal et de prowlarr.db.

  --simuler     affiche le calendrier généré (tableaux Markdown) ; n'écrit rien
  --appliquer   régénère la partie automatique de plan/CALENDRIER-AUTOMATISMES-20261223.md (entre les repères AUTO) et la référence
                des collisions /var/lib/media-calendrier/reference.json (collisions connues et acceptées à cette date)
  --verifier    compare les collisions d'aujourd'hui à la référence ; affiche « NOUVELLE : … » pour chaque collision nouvelle ; n'écrit rien.
                Option --json : une ligne JSON {"nouvelles": [...], "total": N, "reference": "date"} (lue par controle-nuit.py, « à voir »).
                Code 0 dans tous les cas (sauf erreur de lancement : 2).

Ce qu'il mesure : pour chaque minuterie media-*, l'horaire (OnCalendar ou intervalle), l'aléa, le délai maximal et l'alerte d'échec du service,
la durée des derniers passages (journal : lignes « Consumed … over X wall clock » et paires Starting/Finished ; dernier passage par systemctl),
les ressources partagées (table RESSOURCES ci-dessous, relevée dans le code des scripts le 23/12/2026), puis les collisions d'une semaine type :
deux tâches qui se recouvrent ET partagent une ressource (indexeurs, débrideur, box Kodi, disque Trident, CPU des tâches lourdes, verrous).
Jamais : aucune unité démarrée ou modifiée, aucune requête réseau hors de la station (ni la box, ni Internet).
"""
import datetime, glob, json, os, re, sqlite3, statistics, subprocess, sys, time

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
PLAN = PILE + "/plan/CALENDRIER-AUTOMATISMES-20261223.md"
ETAT = os.environ.get("CALENDRIER_ETAT", "/var/lib/media-calendrier")
REF = ETAT + "/reference.json"
DEB, FIN = "<!-- >>> AUTO calendrier-automatismes.py -->", "<!-- <<< AUTO calendrier-automatismes.py -->"
JOURS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]
JOURS_SD = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}

# Ressources partagées, relevées dans le code (23/12/2026). indexeurs = recherches Prowlarr (budget qualite_lib.budget_requetes) ;
# debrideur = lecture/copie de fichiers chez le débrideur (montage ou API) ; box = requêtes vers la box Kodi ; trident = disque Trident ;
# cpu = calcul lourd (seulement compté entre deux tâches de plus de 10 min) ; verrou-qualite = config/qualite/ameliorer.lock (flock) ;
# KODI-VERROU / DEMANDES-VERROU = fichiers verrous à la racine de la pile ; conteneurs = arrête, recrée ou copie à chaud les conteneurs.
RESSOURCES = {
    "remplacements-langue": "indexeurs debrideur verrou-qualite trident",
    "son-animation": "indexeurs debrideur verrou-qualite trident",                 # son-animation-20261224 : même mécanique que remplacements-langue
    "qualite-a-choisir": "debrideur",                                               # audit-expert-integration-20261224 : mesures des versions à choisir, tickets de prise
    "bazarr-films-vo": "",                                                           # coherence-20261225 : 15 recherches Bazarr (fournisseurs sur Internet), lecture des fiches Radarr / Bazarr
    "qualite-controle-arrivee": "debrideur",                                         # coherence-20261225 : lecture de 24-48 images par fichier arrivé (conteneur de sonde) ; écrit file-remux.json sous le verrou commun (non bloquant : réessai)
    "qualite-retour-son": "trident",                                                # audit-expert-integration-20261224 : remet l'ancienne version (son perdu) depuis la corbeille
    "versions-reelles": "indexeurs debrideur",                                        # versions-reelles-20261224 : relevé en lecture seule (recherches + cache)
    "repli-series": "indexeurs verrou-qualite", "repli-demandes": "indexeurs verrou-qualite", "ameliorer": "indexeurs verrou-qualite",
    "anime": "indexeurs verrou-qualite", "series-montee": "indexeurs verrou-qualite", "remux-file": "indexeurs verrou-qualite",
    "greys-saisons": "indexeurs", "episodes-recents": "indexeurs", "qualite-audit": "indexeurs cpu", "qualite-inventaire": "cpu trident",
    "integrite": "cpu trident debrideur", "reperes": "cpu-fond", "reperes-nouveaux": "cpu-fond", "bazarr-synchro-lot": "cpu",
    "rapatriement": "debrideur trident KODI-VERROU", "secours-index": "debrideur", "hors-cache": "debrideur",
    "sauvegarde": "cpu conteneurs", "config-restauration": "cpu", "restauration-essai": "cpu conteneurs", "tests-nuit": "cpu",
    "trident-hebdo": "trident box KODI-VERROU", "trident-kodi": "trident box KODI-VERROU", "trident-corbeille": "trident",
    "kodi-nettoyage": "box KODI-VERROU", "kodi-fonds": "box KODI-VERROU", "trailarr-kodi": "box KODI-VERROU", "kodi-biblio": "box KODI-VERROU",
    "kodi-rattrapage": "box DEMANDES-VERROU", "pistes-table": "DEMANDES-VERROU", "pistes-observation": "box", "journal-visionnage": "box",
    "vus": "box KODI-VERROU", "ecran-noir": "box KODI-VERROU", "controle-interface": "box", "box-sauvegarde": "box KODI-VERROU",
    "box-telemetrie": "box", "seance": "box", "tv-veille": "tv", "controle-nuit": "", "bilan-matin": "", "ecoute-langues": "cpu debrideur trident",
    "qualite-preuve": "indexeurs debrideur",   # qualite-preuve-20261223 : 2 recherches interactives, vérification de cache, 4 lectures partielles
    "dv-cm": "debrideur trident",   # dv-cm-20261224 : lectures partielles (3 x 48 images) des fichiers DV / HDR / 4K, 1 hybride local lu en entier, gardes de lecture et de transfert
    "sorties-monde": "",       # sorties-monde-20261224 : dates par pays via le portail de demandes (aucune requête d'indexeur)
    "veille-nouveautes": "flux-indexeurs",   # sorties-monde-20261224 : 1 requête de flux par indexeur et par passage (3 toutes les 30 min), comptées dans le budget commun ; recherche Radarr seulement pour un film suivi dont une bonne version en cache vient de paraître
    "arte-catalogue": "",   # arte-20261224 : ~110 requêtes vers arte.tv une fois par jour (Internet seulement, aucune ressource de la pile)
    "arte-file": "",        # arte-20261224 : téléchargements ARTE (Internet, écriture sur le pool WD) ; s'efface d'elle-même devant toute lecture ou tout transfert (gardes de dv-cm)
}
PARTAGEES = ("indexeurs", "debrideur", "box", "trident", "verrou-qualite", "KODI-VERROU", "DEMANDES-VERROU", "conteneurs")
SEUIL_LOURD_S = 600            # une tâche est « lourde » (collision CPU possible) au-delà de 10 min
SEUIL_BREF_S = 60             # tâche de moins d'une minute (mesurée) : jamais comptée dans une collision
DUREE_INCONNUE_S = 300         # durée retenue quand aucun passage n'est mesuré (signalé « non mesurée »)


def sh(*a, delai=60):
    try:
        return subprocess.run(a, capture_output=True, text=True, timeout=delai).stdout
    except Exception:
        return ""


def court(u):
    return re.sub(r"^media-|\.(service|timer)$", "", u)


def secondes(txt):
    """« 1h 8min 20.384s » / « 41min 13.5s » / « 850ms » -> secondes."""
    s = 0.0
    for n, u in re.findall(r"([\d.]+)\s*(d|h|min|ms|us|s)\b", txt or ""):
        s += float(n) * {"d": 86400, "h": 3600, "min": 60, "s": 1, "ms": 0.001, "us": 1e-6}[u]
    return s


def usec(v):
    v = (v or "").strip()
    if v in ("", "infinity"):
        return None
    return secondes(v) if not v.isdigit() else int(v) / 1e6


# ------------------------------------------------------------------------------------------------ relevé systemd
def minuteries():
    noms = sorted(set(re.findall(r"(media-[\w@.-]+?\.timer)", sh("systemctl", "list-timers", "--all", "--plain", "--no-legend"))))
    out = []
    for t in noms:
        p = {}
        for l in sh("systemctl", "show", t, "-p", "Unit", "-p", "TimersCalendar", "-p", "TimersMonotonic",
                    "-p", "RandomizedDelayUSec", "-p", "Persistent", "-p", "LastTriggerUSec").splitlines():
            if "=" in l:                                   # TimersCalendar / TimersMonotonic : une ligne par entrée
                k, v = l.split("=", 1)
                p[k] = (p[k] + " " + v) if k in p else v
        s = p.get("Unit", t.replace(".timer", ".service"))
        q = dict(l.split("=", 1) for l in sh("systemctl", "show", s, "-p", "TimeoutStartUSec", "-p", "RuntimeMaxUSec", "-p", "OnFailure",
                                             "-p", "Type", "-p", "ExecMainStartTimestamp", "-p", "ExecMainExitTimestamp", "-p", "Result",
                                             "-p", "Conflicts", "-p", "Nice", "-p", "IOSchedulingClass").splitlines() if "=" in l)
        cal = re.findall(r"OnCalendar=([^;]+?)\s*;", p.get("TimersCalendar", ""))
        mono = re.findall(r"(OnUnitActiveUSec|OnUnitInactiveUSec|OnBootUSec)=([^;]+?)\s*;", p.get("TimersMonotonic", ""))
        intervalle = next((secondes(v) for k, v in mono if k != "OnBootUSec"), None)
        out.append({"timer": t, "service": s, "nom": court(t), "calendrier": [c.strip() for c in cal], "intervalle_s": intervalle,
                    "alea_s": usec(p.get("RandomizedDelayUSec")) or 0, "persistent": p.get("Persistent") == "yes",
                    "dernier_declenchement": p.get("LastTriggerUSec", ""), "delai_max_s": usec(q.get("TimeoutStartUSec")),
                    "duree_max_s": usec(q.get("RuntimeMaxUSec")), "alerte": "media-notifier-echec" in q.get("OnFailure", ""),
                    "type": q.get("Type", ""), "resultat": q.get("Result", ""), "conflits": q.get("Conflicts", ""),
                    "debut": q.get("ExecMainStartTimestamp", ""), "fin": q.get("ExecMainExitTimestamp", ""),
                    "ressources": RESSOURCES.get(court(t), "").split()})
    return out + [dict(h) for h in HORS_SYSTEMD]


# Automatismes hors systemd (relevés dans le code, 23/12/2026) : ils comptent dans les collisions comme une minuterie.
HORS_SYSTEMD = [
    {"timer": "(page Mes demandes, dispo.py)", "service": "dispo-nuit", "nom": "dispo-nuit (hors systemd)", "calendrier": ["*-*-* 03:10:00"],
     "intervalle_s": None, "alea_s": 0, "persistent": False, "dernier_declenchement": "", "delai_max_s": None, "duree_max_s": None,
     "alerte": True, "type": "", "resultat": "", "conflits": "", "debut": "", "fin": "", "ressources": ["indexeurs"],
     "duree_fixe_s": 10 * 3600},   # passe de nuit des vérifications de disponibilité : ~60 req/h sur C411 de 03:10 à ~13:00 (prowlarr.db, 7 jours)
]


def ts(txt):
    """« Wed 2026-12-23 08:15:02 CET » -> epoch (None si vide)."""
    m = re.search(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", txt or "")
    return time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")) if m else None


def durees_journal(jours=9):
    """{service: [(debut_epoch, duree_s, echec)]} d'après le journal de systemd (PID 1)."""
    brut = sh("journalctl", "--since", "-%dd" % jours, "--no-pager", "-o", "short-unix", "_PID=1", "-g",
              r"media-[a-z0-9@-]+\.service", delai=180)
    runs, ouverts = {}, {}
    for l in brut.splitlines():
        m = re.match(r"([\d.]+) \S+ systemd\[1\]: (.*)", l)
        if not m:
            continue
        t, msg = float(m.group(1)), m.group(2)
        c = re.match(r"(media-[\w@-]+\.service): Consumed .* over (.+?) wall clock", msg)
        if c:
            d = secondes(c.group(2))
            runs.setdefault(c.group(1), {})[round(t - d)] = (t - d, d, False)
            ouverts.pop(c.group(1), None)
            continue
        s = re.match(r"Starting (media-[\w@-]+\.service)", msg)
        if s:
            ouverts[s.group(1)] = t
            continue
        f = re.match(r"(?:Finished (media-[\w@-]+\.service)|(media-[\w@-]+\.service): (?:Deactivated successfully|Failed with result))", msg)
        if f:
            u = f.group(1) or f.group(2)
            if u in ouverts:
                d0 = ouverts.pop(u)
                runs.setdefault(u, {}).setdefault(round(d0), (d0, t - d0, "Failed" in msg))
    return {u: sorted(v.values()) for u, v in runs.items()}


# ------------------------------------------------------------------------------------------------ calendrier d'une semaine type
def occurrences(spec, lundi):
    """Débuts (epoch) d'une spécification OnCalendar sur la semaine qui commence `lundi` (datetime). Formes de la pile ; sinon systemd-analyze."""
    m = re.match(r"^(?:([A-Za-z,.]+) )?(\*|\d{4})-(\*|\d\d)-(\*|\d\d) (\S+?):(\S+?):(\d\d)$", spec.strip())
    res = []
    if m and m.group(2) == "*" and m.group(3) == "*" and m.group(4) == "*":
        jours = range(7)
        if m.group(1):
            jours = []
            for j in m.group(1).split(","):          # qualite-preuve-20261223 : systemd écrit « Mon..Thu,Sat,Sun » (plages de jours)
                if ".." in j and all(x in JOURS_SD for x in j.split("..")):
                    d0, d1 = (JOURS_SD[x] for x in j.split("..")); jours += list(range(d0, d1 + 1))
                elif j in JOURS_SD:
                    jours.append(JOURS_SD[j])
        def champ(v, maxi):
            if v == "*":
                return list(range(maxi))
            vals = []
            for part in v.split(","):
                if ".." in part:
                    a, b = part.split(".."); vals += list(range(int(a), int(b) + 1))
                elif "/" in part:
                    a, b = part.split("/"); vals += list(range(int(a), maxi, int(b)))
                else:
                    vals.append(int(part))
            return vals
        for j in jours:
            for h in champ(m.group(5), 24):
                for mi in champ(m.group(6), 60):
                    res.append((lundi + datetime.timedelta(days=j, hours=h, minutes=mi)).timestamp())
        return sorted(res)
    fin = lundi + datetime.timedelta(days=7)
    out = sh("systemd-analyze", "calendar", "--iterations=200", "--base-time=" + (lundi - datetime.timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S"), spec)
    for d in re.findall(r"(?:Next elapse|Iteration #\d+): \w+ (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", out):
        e = time.mktime(time.strptime(d, "%Y-%m-%d %H:%M:%S"))
        if e < fin.timestamp():
            res.append(e)
    return res


def duree_type(m, runs, frequente=False):
    """(durée retenue, médiane, max, n, mesurée ?) : maximum des 7 derniers passages (prudent), médiane pour une tâche fréquente
    (plus de 14 passages par semaine : un long passage isolé, comme une grosse copie, ne se répète pas à chaque heure)."""
    if m.get("duree_fixe_s"):
        return m["duree_fixe_s"], m["duree_fixe_s"], m["duree_fixe_s"], 0, True
    r = [d for _, d, _ in runs.get(m["service"], [])][-7:]
    if not r:
        a, b = ts(m["debut"]), ts(m["fin"])
        if a and b and b >= a:
            r = [b - a]
    if not r:
        return DUREE_INCONNUE_S, None, None, 0, False
    return (statistics.median(r) if frequente else max(r)), statistics.median(r), max(r), len(r), True


def hm(s):
    s = int(round(s or 0))
    if s < 60:
        return "%d s" % s
    if s < 3600:
        return "%d min" % round(s / 60)
    return "%d h %02d" % (s // 3600, (s % 3600) // 60)


def semaine_type():
    auj = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    lundi = auj - datetime.timedelta(days=auj.weekday()) + datetime.timedelta(days=7)   # la semaine prochaine (dates fixes échues exclues)
    return lundi


# ------------------------------------------------------------------------------------------------ collisions
def collisions(M, runs, lundi):
    occ = []
    for m in M:
        if not m["calendrier"]:
            continue
        toutes = [t for spec in m["calendrier"] for t in occurrences(spec, lundi)]
        d, _, _, _, mesure = duree_type(m, runs, frequente=len(toutes) > 14)
        if mesure and d < SEUIL_BREF_S:                 # passage de moins d'une minute : un recouvrement ne gêne personne
            continue
        for t0 in toutes:
            occ.append((t0, t0 + d + m["alea_s"], m, mesure))
    occ.sort(key=lambda x: x[0])
    vues, res = set(), []
    for i, (a0, a1, ma, mesa) in enumerate(occ):
        for b0, b1, mb, mesb in occ[i + 1:]:
            if b0 >= a1:
                break
            if ma["nom"] == mb["nom"]:
                continue
            ra, rb = set(ma["ressources"]), set(mb["ressources"])
            communes = sorted((ra & rb) & set(PARTAGEES))
            if "cpu" in ra and "cpu" in rb and min(a1 - a0, b1 - b0) >= SEUIL_LOURD_S:
                communes.append("cpu")
            if not communes:
                continue
            cle = "%s+%s:%s" % (ma["nom"], mb["nom"], ",".join(communes))
            jour = JOURS[datetime.datetime.fromtimestamp(a0).weekday()]
            if cle in vues:
                for r in res:
                    if r["cle"] == cle and jour not in r["jours"]:
                        r["jours"].append(jour)
                continue
            vues.add(cle)
            nature = "se bloquent par verrou (l'une est reportée)" if set(communes) & {"verrou-qualite", "KODI-VERROU", "DEMANDES-VERROU"} else \
                     "budget des indexeurs partagé" if "indexeurs" in communes else "partage " + ", ".join(communes)
            res.append({"cle": cle, "a": ma["nom"], "b": mb["nom"], "ressources": communes, "nature": nature,
                        "debut": datetime.datetime.fromtimestamp(b0).strftime("%H:%M"), "jours": [jour],
                        "recouvrement_s": int(min(a1, b1) - b0), "estimee": not (mesa and mesb)})
    for r in res:
        r["jours"] = "tous" if len(r["jours"]) == 7 else ", ".join(r["jours"])
    return res


def fenetres(M, runs, lundi):
    """Fenêtres protégées (sauvegarde 04:30, recréation des conteneurs si elle est programmée) traversées par une tâche longue."""
    prot = [m for m in M if m["nom"] in ("sauvegarde", "slice-nuit")]
    out = []
    for p in prot:
        for spec in p["calendrier"]:
            for t0 in occurrences(spec, lundi)[:1]:
                for m in M:
                    if m is p or not m["calendrier"] or "cpu-fond" in m["ressources"] or m.get("duree_fixe_s"):
                        continue
                    d = duree_type(m, runs)[0] + m["alea_s"]
                    for spec2 in m["calendrier"]:
                        for s0 in occurrences(spec2, lundi):
                            if s0 < t0 < s0 + d and d >= 1800:
                                out.append("%s (%s, jusqu'à %s) traverse %s %s" % (m["nom"], datetime.datetime.fromtimestamp(s0).strftime("%a %H:%M"),
                                                                                 hm(d), p["nom"], datetime.datetime.fromtimestamp(t0).strftime("%H:%M")))
                                break
    return sorted(set(out))


# ------------------------------------------------------------------------------------------------ indexeurs : requêtes par heure
def budget_indexeurs(jours=7):
    """Par heure locale de la journée : moyenne et pire heure de requêtes (pire indexeur privé), et heures au-delà de 150 sur la période."""
    try:
        sys.path.insert(0, PILE + "/scripts/qualite")
        import qualite_lib as Q
        con = sqlite3.connect("file:%s?mode=ro" % Q.PROWLARR_DB, uri=True, timeout=10)
        rows = con.execute("SELECT IndexerId, strftime('%Y-%m-%d %H', Date, 'localtime'), count(*) FROM History WHERE EventType IN (2, 3) "
                           "AND Date > strftime('%Y-%m-%d %H:%M:%S', 'now', ?) GROUP BY 1, 2", ("-%d days" % jours,)).fetchall()
        con.close()
        lim = Q.INDEXEURS_LIMITES
        fond = Q.BUDGET_FOND
    except Exception as e:
        return {"erreur": type(e).__name__}
    pire = {}
    for i, h, n in rows:
        if i in lim:
            pire[h] = max(pire.get(h, 0), n)
    par_heure = {}
    for h, n in pire.items():
        par_heure.setdefault(int(h[-2:]), []).append(n)
    return {"par_heure": {k: (round(statistics.mean(v)), max(v)) for k, v in sorted(par_heure.items())},
            "depassements": sorted((h, n) for h, n in pire.items() if n > fond), "fond": fond}


# ------------------------------------------------------------------------------------------------ constats
def constats(M, runs):
    maintenant = time.time()
    c = {"minute": [], "vieux": [], "sans_delai": [], "sans_alerte": [], "echues": [], "echec": []}
    for m in M:
        if m.get("duree_fixe_s"):                      # hors systemd : rien à constater ici
            continue
        if m["intervalle_s"] and m["intervalle_s"] <= 60:
            c["minute"].append(m["nom"])
        if m["type"] == "oneshot" and m["delai_max_s"] is None and m["duree_max_s"] is None:
            c["sans_delai"].append(m["nom"])
        if not m["alerte"]:
            c["sans_alerte"].append(m["nom"])
        if m["resultat"] not in ("success", ""):
            c["echec"].append("%s (%s)" % (m["nom"], m["resultat"]))
        dates = [s for s in m["calendrier"] if re.match(r"^\d{4}-\d\d-\d\d", s)]
        if dates and len(dates) == len(m["calendrier"]):
            c["echues"].append("%s (dernière date %s)" % (m["nom"], max(dates)[:16]))
            continue
        # dernier passage trop ancien : plus de 2 fois l'écart attendu (+ 1 h)
        dern = ts(m["dernier_declenchement"])
        if m["calendrier"]:
            lundi = semaine_type()
            # automatismes-20261226 : deux semaines, sinon une tâche du mercredi et du jeudi paraît attendue tous les jours
            o = sorted({t for s in m["calendrier"] for n in (14, 7) for t in occurrences(s, lundi - datetime.timedelta(days=n))})
            ecart = max([b - a for a, b in zip(o, o[1:])] + [7 * 86400 if len(o) <= 1 else 0])
        else:
            ecart = m["intervalle_s"] or 0
        try:
            pose = os.path.getmtime("/etc/systemd/system/" + m["timer"])
        except OSError:
            pose = 0
        depuis = dern if dern is not None else pose
        if ecart and maintenant - depuis > 2 * ecart + 3600:
            c["vieux"].append("%s (dernier : %s ; attendu tous les %s)" % (m["nom"], (m["dernier_declenchement"][4:20] if dern else "jamais"), hm(ecart)))
    return c


# ------------------------------------------------------------------------------------------------ rendu
def rendu(M, runs, C, F, B, constat):
    lundi = semaine_type()
    L = ["_Généré le %s par `scripts/calendrier-automatismes.py --appliquer` (journal des %d derniers jours, semaine type du %s)._" % (
        time.strftime("%d/%m/%Y %H:%M"), 9, lundi.strftime("%d/%m")), ""]
    # nuit type et semaine : occurrences quotidiennes et hebdomadaires triées par heure (les horaires « toutes les heures » sont à part)
    lignes = []
    for m in M:
        for spec in m["calendrier"]:
            o = occurrences(spec, lundi)
            if not o or len(o) > 14:
                continue
            jours = sorted({datetime.datetime.fromtimestamp(t).weekday() for t in o})
            heures = sorted({datetime.datetime.fromtimestamp(t).strftime("%H:%M") for t in o})
            for h in heures:
                lignes.append((h, "tous les jours" if len(jours) == 7 else ", ".join(JOURS[j] for j in jours), m))
    lignes.sort(key=lambda x: (x[0] if x[0] >= "12:00" else "~" + x[0]))   # la nuit commence à midi : 12:00 -> 11:59 le lendemain
    L += ["### Nuit type et semaine (heure de début, de midi à midi)", "",
          "| Début | Jours | Tâche | Durée (médiane / max, n) | Aléa | Délai max | Alerte | Ressources |", "|---|---|---|---|---|---|---|---|"]
    for h, j, m in lignes:
        d, med, mx, n, mes = duree_type(m, runs)
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (h, j, m["nom"], ("%s / %s (%d)" % (hm(med), hm(mx), n)) if mes else "non mesurée",
                 hm(m["alea_s"]) if m["alea_s"] else "—", hm(m["delai_max_s"]) if m["delai_max_s"] else "aucun",
                 "oui" if m["alerte"] else "**non**", " ".join(m["ressources"]) or "—"))
    L += ["", "### Tâches à intervalle ou horaires (toutes les heures ou plus souvent)", "",
          "| Tâche | Rythme | Durée (médiane / max, n) | Délai max | Ressources |", "|---|---|---|---|---|"]
    for m in M:
        rythme = None
        if m["intervalle_s"]:
            rythme = "toutes les %s" % hm(m["intervalle_s"])
        else:
            o = [t for s in m["calendrier"] for t in occurrences(s, lundi)]
            if len(o) > 14:
                rythme = ", ".join(m["calendrier"])
        if rythme:
            d, med, mx, n, mes = duree_type(m, runs)
            L.append("| %s | %s | %s | %s | %s |" % (m["nom"], rythme, ("%s / %s (%d)" % (hm(med), hm(mx), n)) if mes else "non mesurée",
                                                      hm(m["delai_max_s"]) if m["delai_max_s"] else "aucun", " ".join(m["ressources"]) or "—"))
    L += ["", "### Collisions de la semaine type (%d)" % len(C), "",
          "Deux tâches qui se recouvrent (durée retenue = maximum des derniers passages + aléa) et partagent une ressource.", "",
          "| Début du recouvrement | Jours | Tâches | Nature | Recouvrement | Durée |", "|---|---|---|---|---|---|"]
    for r in sorted(C, key=lambda r: (r["debut"] if r["debut"] >= "12:00" else "~" + r["debut"])):
        L.append("| %s | %s | %s + %s | %s | %s | %s |" % (r["debut"], r["jours"], r["a"], r["b"], r["nature"], hm(r["recouvrement_s"]),
                                                          "estimée" if r["estimee"] else "mesurée"))
    L += ["", "### Fenêtres protégées traversées", ""] + (["- " + f for f in F] or ["- aucune"])
    L += ["", "### Indexeurs : requêtes par heure (pire indexeur privé, 7 jours, heure locale)", ""]
    if "erreur" in B:
        L.append("- lecture de prowlarr.db impossible (%s)" % B["erreur"])
    else:
        L += ["| Heure | " + " | ".join("%02d" % h for h in range(24)) + " |", "|---|" + "---|" * 24,
              "| moyenne | " + " | ".join(str(B["par_heure"].get(h, (0, 0))[0]) for h in range(24)) + " |",
              "| pire | " + " | ".join(str(B["par_heure"].get(h, (0, 0))[1]) for h in range(24)) + " |", "",
              "Heures au-delà du budget de fond (%d/h) : %s" % (B["fond"], ", ".join("%s h (%d)" % (h[5:], n) for h, n in B["depassements"]) or "aucune")]
    L += ["", "### Constats automatiques", "",
          "- À la minute : " + (", ".join(constat["minute"]) or "aucune"),
          "- Dernier passage trop ancien : " + ("; ".join(constat["vieux"]) or "aucune"),
          "- Sans délai maximal (oneshot) : " + (", ".join(constat["sans_delai"]) or "aucune"),
          "- Sans alerte d'échec : " + (", ".join(constat["sans_alerte"]) or "aucune"),
          "- Minuteries à dates fixes : " + (", ".join(constat["echues"]) or "aucune"),
          "- Dernier résultat autre que succès : " + (", ".join(constat["echec"]) or "aucun"), ""]
    return "\n".join(L)


def calculer():
    M = minuteries()
    runs = durees_journal()
    lundi = semaine_type()
    C = collisions(M, runs, lundi)
    return M, runs, C, fenetres(M, runs, lundi), budget_indexeurs(), constats(M, runs)


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--verifier"):
        print("usage : calendrier-automatismes.py --simuler | --appliquer | --verifier [--json]", file=sys.stderr)
        return 2
    if a[0] == "--verifier":
        M = minuteries()
        try:
            ref = json.load(open(REF, encoding="utf-8"))
        except (OSError, ValueError):
            ref = None
        runs = {s: [(0, d, False)] for s, d in ((ref or {}).get("durees") or {}).items()}   # durées de la référence : pas de lecture du journal
        C = collisions(M, runs, semaine_type())
        connues = set((ref or {}).get("collisions") or [])
        nouvelles = [r for r in C if r["cle"] not in connues] if ref else []
        if "--json" in a:
            print(json.dumps({"nouvelles": ["%s + %s (%s, %s, %s)" % (r["a"], r["b"], r["debut"], r["jours"], ", ".join(r["ressources"]))
                                            for r in nouvelles], "total": len(C), "reference": (ref or {}).get("date") or None,
                              "retards": constats(M, runs)["vieux"]}, ensure_ascii=False))   # automatismes-20261226 : minuterie qui ne se déclenche plus
        else:
            for r in nouvelles:
                print("NOUVELLE : %s + %s à %s (%s) : %s" % (r["a"], r["b"], r["debut"], r["jours"], r["nature"]))
            print("%d collision(s), %d nouvelle(s) ; référence du %s" % (len(C), len(nouvelles), (ref or {}).get("date", "— (absente : lancer --appliquer)")))
        return 0
    M, runs, C, F, B, K = calculer()
    texte = rendu(M, runs, C, F, B, K)
    if a[0] == "--simuler":
        print(texte)
        print("(simulation : rien écrit)")
        return 0
    try:
        s = open(PLAN, encoding="utf-8").read()
    except OSError:
        s = "# Calendrier des automatismes\n\n"
    bloc = DEB + "\n" + texte + "\n" + FIN
    s = s[:s.index(DEB)] + bloc + s[s.index(FIN) + len(FIN):] if DEB in s and FIN in s else s.rstrip("\n") + "\n\n" + bloc + "\n"
    open(PLAN + ".tmp", "w", encoding="utf-8").write(s)
    os.replace(PLAN + ".tmp", PLAN)
    os.makedirs(ETAT, mode=0o755, exist_ok=True)
    lundi = semaine_type()
    durees = {}
    for m in M:                                        # durée telle que comptée dans les collisions (médiane pour une tâche fréquente)
        frequente = len([t for spec in m["calendrier"] for t in occurrences(spec, lundi)]) > 14
        d = duree_type(m, runs, frequente)
        if d[4] and not m.get("duree_fixe_s"):
            durees[m["service"]] = d[0]
    json.dump({"date": time.strftime("%Y-%m-%d %H:%M"), "collisions": sorted(r["cle"] for r in C), "durees": durees},
              open(REF + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(REF + ".tmp", REF)
    print("calendrier régénéré : %s ; référence : %d collision(s) -> %s" % (PLAN, len(C), REF))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
