#!/usr/bin/env python3
"""bilan-matin.py : UNE notification par jour, après le contrôle de 06:25 (media-bilan-matin.timer, 07:30), qui résume la nuit en langage simple
(chantier bilan-matin-20261223).

  --simuler [--nuit AAAAMMJJ]   affiche le titre, la priorité, le lien et le texte ; n'envoie rien, n'écrit rien. --nuit = rejoue le matin donné
                                (fenêtre de la veille 21:00 à ce matin-là, heure du bilan) ; sans --nuit : la nuit qui vient de finir
  --envoyer [--essai] [--forcer]  envoie sur ntfy (sujet habituel) et l'inscrit dans l'historique. --essai : titre préfixé « [essai] » ;
                                sans --forcer, un seul bilan par jour (un second envoi le même jour est refusé, code 0)

Ce qu'il dit (lecture seule partout) : ce qui est arrivé dans la médiathèque (historique Radarr / Sonarr), les demandes satisfaites, les copies
sur le disque, les remplacements de langue de la nuit et leur avancement, les versions de repli, ce qui a échoué et s'est annulé tout seul,
une ligne de santé (tests, sauvegarde, essai de restauration, espace du Trident et du pool, conteneurs), puis « Rien à faire » ou
« À regarder : … » (une seule action, la plus importante). Il reprend aussi les notifications non urgentes de la nuit, que les scripts
posent sur le sujet « media-nuit » pendant les heures calmes (scripts/nuit_calme.py).
Catégorie (table lib_commun.FAMILLES, famille « rapports ») : « rapport » (priorité 2) si tout va bien, « à voir » (3) s'il y a quelque chose à regarder.
Jamais : aucune requête vers la box, aucune action sur les applis, aucun secret affiché. Historique : /var/lib/media-bilan-matin/historique.md.
"""
import datetime, glob, json, os, re, subprocess, sys, time, urllib.parse, urllib.request

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc   # noqa: E402
import nuit_calme         # noqa: E402

ETAT = os.environ.get("BILAN_MATIN_ETAT", "/var/lib/media-bilan-matin")
HEURE_BILAN = nuit_calme.FIN_CALME          # 07:30 (même réglage que la fin des heures calmes et que media-bilan-matin.timer)
DEBUT_NUIT = "21:00"                        # la « nuit » commence la veille à 21:00
SEUIL_POOL_LIBRE_PC = 10
SEUIL_TRIDENT_GO = 50
NTFY_LOCAL = "http://127.0.0.1:2586"

# Noms simples des tâches (jamais de nom d'unité ni de script dans le texte envoyé)
NOMS_SIMPLES = {
    "restauration-essai": "l'essai de restauration", "config-restauration": "le test de la sauvegarde", "sauvegarde": "la sauvegarde",
    "tests-nuit": "les tests", "remplacements-langue": "les remplacements de langue", "integrite": "le contrôle des fichiers",
    "rapatriement": "la copie sur le disque", "rapatriement-surveiller": "le suivi des copies sur le disque", "greys-saisons": "Grey's Anatomy",
    "reperes": "les repères des génériques", "reperes-nouveaux": "les repères des génériques", "kodi-nettoyage": "le nettoyage de Kodi",
    "trident-corbeille": "la corbeille du Trident", "trident-kodi": "la file Kodi du Trident", "trident-hebdo": "le tri du Trident",
    "anime": "la recherche des animés", "series-montee": "la montée en qualité des séries", "remux-file": "la file des remux",
    "repli-series": "le repli des séries", "repli-demandes": "le repli des films", "bazarr-synchro-lot": "la synchro des sous-titres",
    "bazarr-profils": "les profils de sous-titres", "episodes-recents": "les nouveaux épisodes", "controle-nuit": "le contrôle de la nuit",
    "controle-interface": "le contrôle de la box", "kodi-rattrapage": "le rattrapage Kodi", "pistes-table": "la table des pistes audio",
    "kodi-fonds": "les fonds d'écran Kodi", "mobile-worker": "les versions téléphone", "ameliorer": "les meilleures versions",
    "slice-nuit": "la recréation des conteneurs", "stack": "la pile média",
}


def nom_simple(unite):
    u = re.sub(r"^(media-)|(\.service)$", "", (unite or "").strip())
    return NOMS_SIMPLES.get(u, "une tâche automatique")


def lire_json(f):
    try:
        return json.load(open(f, encoding="utf-8"))
    except (OSError, ValueError):
        return None


def hm(epoch):
    return time.strftime("%H:%M", time.localtime(epoch))


def pluriel(n, mot, mots=None):
    return "%d %s" % (n, mot if n == 1 else (mots or mot + "s"))


def liste_courte(noms, n=3):
    noms = [x for x in noms if x]
    vus = []
    for x in noms:
        if x not in vus:
            vus.append(x)
    return ", ".join(vus[:n]) + (" et %d autre%s" % (len(vus) - n, "s" if len(vus) - n > 1 else "") if len(vus) > n else "")


# ------------------------------------------------------------------------------------------------ fenêtre
def fenetre(nuit=None, maintenant=None):
    """(début, fin) en epoch. nuit = « AAAAMMJJ » du matin rejoué ; sinon la nuit qui vient de finir (fin = maintenant)."""
    hb, mb = map(int, HEURE_BILAN.split(":"))
    hd, md = map(int, (DEBUT_NUIT if lc.politique_coupee() else HEURE_BILAN).split(":"))   # notifs-20261223 : 24 h (la journée est silencieuse)
    if nuit:
        matin = datetime.datetime.strptime(nuit, "%Y%m%d")
        fin = matin.replace(hour=hb, minute=mb)
    else:
        fin = matin = maintenant or datetime.datetime.now()
    debut = (matin - datetime.timedelta(days=1)).replace(hour=hd, minute=md, second=0, microsecond=0)
    return debut.timestamp(), fin.timestamp()


# ------------------------------------------------------------------------------------------------ collecte (lecture seule)
def ntfy_messages(debut, fin):
    """Messages des sujets habituel et media-nuit dans la fenêtre (dernière version de chaque suite)."""
    jeton = lc.env("NTFY_TOKEN")
    sujets = ",".join([lc.env("NTFY_TOPIC", "media"), nuit_calme.SUJET_NUIT])
    r = urllib.request.Request("%s/%s/json?poll=1&since=%d" % (NTFY_LOCAL, sujets, int(debut)), headers={"Authorization": "Bearer " + jeton})
    suites = {}
    for l in urllib.request.urlopen(r, timeout=15).read().decode("utf-8", "replace").splitlines():
        try:
            m = json.loads(l)
        except ValueError:
            continue
        if m.get("event") == "message" and m.get("time", 0) <= fin and "[essai]" not in (m.get("title") or ""):
            suites[m.get("sequence_id") or m["id"]] = m
    return sorted(suites.values(), key=lambda m: m["time"])


def deplier(messages):
    """Un message regroupé par lib_commun (« N points à voir ») redevient une ligne par message d'origine (« • Titre : texte »)."""
    out = []
    for m in messages:
        if set(m.get("tags") or []) & set(lc.GROUPE):     # message regroupé : une ligne « • Titre : texte » par message d'origine
            for l in (m.get("message") or "").splitlines():
                g = re.match(r"^• (.+?) : (.*)$", l)
                if g:
                    out.append(dict(m, title=g.group(1), message=g.group(2), tags=[t for t in m.get("tags") or [] if t not in lc.GROUPE]))
        else:
            out.append(m)
    return out


def arr_historique(debut, fin):
    """Arrivées et meilleures versions d'après l'historique Radarr / Sonarr (API GET, clés lues sans affichage)."""
    utc = lambda e: datetime.datetime.fromtimestamp(e, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    iso = utc(debut)
    out = {"films": [], "films_ameliores": [], "episodes": {}, "episodes_ameliores": {}}

    def get(port, cle, chemin):
        r = urllib.request.Request("http://127.0.0.1:%d/api/v3/%s" % (port, chemin), headers={"X-Api-Key": lc.env(cle)})
        return json.load(urllib.request.urlopen(r, timeout=60))

    fin_iso = utc(fin)
    h = [x for x in get(7878, "RADARR_API_KEY", "history/since?includeMovie=true&date=" + urllib.parse.quote(iso)) if x.get("date", "") <= fin_iso]
    remplaces = {x.get("movieId") for x in h if x.get("eventType") == "movieFileDeleted"}
    for x in h:
        if x.get("eventType") == "downloadFolderImported":
            t = (x.get("movie") or {}).get("title") or "?"
            (out["films_ameliores"] if x.get("movieId") in remplaces else out["films"]).append((x.get("movieId"), t))
    h = [x for x in get(8989, "SONARR_API_KEY", "history/since?includeSeries=true&includeEpisode=true&date=" + urllib.parse.quote(iso))
         if x.get("date", "") <= fin_iso]
    remplaces = {x.get("episodeId") for x in h if x.get("eventType") == "episodeFileDeleted"}
    for x in h:
        if x.get("eventType") == "downloadFolderImported":
            s = (x.get("series") or {}).get("title") or "?"
            cle = (x.get("seriesId"), (x.get("episode") or {}).get("seasonNumber"), s)
            d = out["episodes_ameliores"] if x.get("episodeId") in remplaces else out["episodes"]
            d.setdefault(cle, set()).add(x.get("episodeId"))
    return out


def remplacements_langue(debut, fin):
    """Remplacements des passages commencés dans la fenêtre (fichiers de nuit de la veille et du jour) et avancement (tuile)."""
    faits, annules, a_part = [], [], []
    passages = []
    for j in sorted({time.strftime("%Y%m%d", time.localtime(t)) for t in (debut, fin)}):
        passages += (lire_json(PILE + "/config/qualite/remplacements-langue/nuits/%s.json" % j) or {}).get("passages", [])
    for p in passages:
        try:
            t = time.mktime(time.strptime(p.get("debut", ""), "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            continue
        if p.get("simulation") or not debut <= t <= fin:
            continue
        faits += [f for f in p.get("faits", []) if f.get("statut") == "fait"]
        annules += p.get("echecs", [])
        a_part += p.get("a_part", [])
    tuile = lire_json(PILE + "/config/qualite/remplacements-langue/tuile.json") or {}
    return {"faits": faits, "annules": annules, "a_part": a_part, "tuile": tuile}


def raison_courte(message):
    m = (message or "").lower()
    if "durée" in m or "duree" in m:
        return "durée des épisodes différente"
    if "piste" in m or "langue" in m or "audio" in m:
        return "langue attendue absente"
    if "cache" in m:
        return "plus disponible chez le débrideur"
    if "import" in m:
        return "import non terminé"
    return re.sub(r"\s+", " ", message or "raison non précisée")[:50]


def restaurations(debut):
    """Essais de restauration depuis `debut` : [(epoch, ok)] (rapports de l'essai complet du mercredi et du test quotidien)."""
    res = []
    for d in sorted(glob.glob("/var/lib/media-restauration-essai/2*")):
        try:
            t = time.mktime(time.strptime(os.path.basename(d), "%Y%m%d-%H%M%S"))
        except ValueError:
            continue
        if t < debut:
            continue
        try:
            v = [l for l in open(d + "/rapport.txt", encoding="utf-8", errors="replace") if "VERDICT" in l]
        except OSError:
            v = []
        if v:
            h = re.match(r"\[(\d\d):(\d\d):(\d\d)", v[-1])
            if h:   # heure de la fin (même jour, ou le lendemain si l'essai a passé minuit)
                f = datetime.datetime.fromtimestamp(t).replace(hour=int(h.group(1)), minute=int(h.group(2)), second=int(h.group(3))).timestamp()
                t = f if f >= t else f + 86400
            res.append((t, "VERDICT : OK" in v[-1]))
    return res


def sante(debut, maintenant):
    s = {}
    t = lire_json("/var/lib/media-tests-nuit/dernier.json") or {}
    s["tests"] = None if not t or maintenant - t.get("quand", 0) > 30 * 3600 else (t.get("total", 0), len(t.get("rouges") or []), t.get("rouges") or [])
    a = sorted(f for f in glob.glob("/var/lib/media-sauvegardes/media-config-*.tar.zst*") if not f.endswith(".sha256"))
    s["sauvegarde_age_h"] = None if not a else (maintenant - os.path.getmtime(a[-1])) / 3600
    etat = (open("/var/lib/media-bilan/config-restauration.etat", encoding="utf-8").read() if os.path.exists("/var/lib/media-bilan/config-restauration.etat") else "")
    verdict = " ".join(etat.split()[1:4]).upper()
    s["test_sauvegarde"] = "echec" if verdict.startswith("ECHEC") else ("ok" if verdict.startswith("OK") else None)
    s["restaurations"] = restaurations(debut)
    for nom, chemin in (("pool", "/srv/media/library"), ("trident", "/srv/media/trident")):
        try:
            if nom == "trident" and not os.path.ismount(chemin):
                raise OSError
            st = os.statvfs(chemin)
            s[nom] = (round(100 - st.f_bavail * 100 / st.f_blocks), st.f_bavail * st.f_frsize / 1e9)
        except (OSError, ZeroDivisionError):
            s[nom] = None
    # fiabilite-disques-20261223 : incidents et quarantaines de la veille des disques, dernier relevé d'espace (tendance)
    s["disques_veille"] = disques_veille(debut)
    c = lire_json("/var/lib/media-controle/dernier.json") or {}
    s["controle"] = c if c and maintenant - c.get("quand", 0) < 20 * 3600 else None
    pv = lire_json("/var/lib/media-qualite-preuve/dernier.json") or {}          # qualite-preuve-20261223 : preuve « meilleure version »
    s["preuve"] = pv if pv and maintenant - pv.get("quand", 0) < 20 * 3600 else None
    try:
        ko = subprocess.run(["systemctl", "list-units", "media-*", "--state=failed", "--no-legend", "--plain"], capture_output=True, text=True, timeout=20).stdout
        s["unites_ko"] = [l.split()[0] for l in ko.splitlines() if l.strip()]
    except Exception:
        s["unites_ko"] = []
    return s


def collecter(debut, fin, maintenant=None):
    maintenant = maintenant or time.time()
def disques_veille(debut, dossier="/var/lib/media-disques"):
    """fiabilite-disques-20261223 : {"incidents": [(disque, raisons, debut, fin)], "quarantaines": [...], "tendance": {disque: (Go/j, j300, j0)},
    "libre": {disque: octets}} d'après scripts/disques-veille.py (état, quarantaine-*, releves.jsonl). Lecture seule ; None si la veille n'existe pas."""
    e = lire_json(dossier + "/etat.json")
    if e is None:
        return None
    r = {"incidents": [], "quarantaines": sorted(os.path.basename(f)[12:] for f in glob.glob(dossier + "/quarantaine-*")), "tendance": {}, "libre": {}}
    for cle, x in e.items():
        for i in (x.get("incidents") or []):
            if (i.get("fin") or 9e18) >= debut:
                r["incidents"].append((cle, i.get("raisons") or [], i.get("debut"), i.get("fin")))
    try:
        dernier = json.loads(open(dossier + "/releves.jsonl", encoding="utf-8").read().splitlines()[-1])
        r["tendance"] = {k: v for k, v in (dernier.get("tendance") or {}).items() if v}
        r["libre"] = {k: (dernier.get(k) or {}).get("libre") for k in ("trident", "pool")}
    except (OSError, ValueError, IndexError):
        pass
    return r


    d = {"debut": debut, "fin": fin, "erreurs": []}
    for cle, f in (("messages", lambda: ntfy_messages(debut, fin)), ("arr", lambda: arr_historique(debut, fin)),
                   ("langue", lambda: remplacements_langue(debut, fin)), ("sante", lambda: sante(debut, maintenant))):
        try:
            d[cle] = f()
        except Exception as e:
            d[cle] = None
            d["erreurs"].append("%s : %s" % (cle, type(e).__name__))
    return d


# ------------------------------------------------------------------------------------------------ composition (pure : testée hors ligne)
def composer(d):
    """-> {"titre", "texte", "categorie", "lien", "action"} d'après les faits collectés. Aucune entrée/sortie ici."""
    L, M = [], deplier(d.get("messages") or [])
    arr, lg, s = d.get("arr"), d.get("langue") or {}, d.get("sante") or {}

    # 1. arrivées
    copies = []
    for m in M:
        t = m.get("title") or ""
        if t.startswith("Sur le disque"):
            n = re.search(r"(\d+) épisode\(s\) rapatrié", m.get("message") or "")
            nom = re.sub(r"\s*\(\d{4}\)$", "", t.split(":", 1)[1].strip())
            de = "d'" if nom[:1].lower() in "aeiouyéèêàh" else "de "
            copies.append("%s %s%s copiés sur le disque" % (pluriel(int(n.group(1)), "épisode"), de, nom) if n else "%s copié sur le disque" % nom)
    demandes = [re.sub(r" est disponible\b.*$", "", (m.get("message") or "").strip(), flags=re.S) for m in M if (m.get("title") or "") == "Disponible"]   # notifs-20261223 : texte simple de la page
    if arr is not None:
        films = [t for _, t in arr["films"]]
        nb_ep = sum(len(v) for v in arr["episodes"].values())
        series = [k[2] for k, v in sorted(arr["episodes"].items(), key=lambda kv: -len(kv[1]))]
        parts = []
        if films:
            parts.append("%s (%s)" % (pluriel(len(films), "film"), liste_courte(films, 2)))
        if nb_ep:
            parts.append("%s (%s)" % (pluriel(nb_ep, "épisode"), liste_courte(series, 2)))
        L.append("Arrivé : " + (" et ".join(parts) if parts else "rien de nouveau") + ".")
    else:
        L.append("Arrivé : liste des arrivées illisible ce matin.")   # notifs-20261223 : sans nom d'outil
    if demandes:
        L.append("Demandes satisfaites : %d (%s)." % (len(demandes), liste_courte(demandes, 2)))
    if copies:
        L.append(liste_courte(copies, 2)[0].upper() + liste_courte(copies, 2)[1:] + ".")

    # 2. meilleures versions : remplacements de langue + autres améliorations + replis
    faits = lg.get("faits") or []
    nf = sum(1 for f in faits if str(f.get("cle", "")).startswith("film:"))
    ns = len(faits) - nf
    tu = lg.get("tuile") or {}
    if faits:
        av = "films %s, saisons %s" % (tu.get("v1", "?").replace(" ", ""), tu.get("v2", "?").replace(" ", "")) if tu else ""
        L.append("VF + VO : %s remplacés%s." % (" et ".join(x for x in (pluriel(nf, "film") if nf else "", pluriel(ns, "saison") if ns else "") if x),
                                                 (" (" + av.replace("/", " / ") + ")") if av else ""))
    if arr is not None:
        saisons_langue = {tuple(int(x) for x in str(f.get("cle"))[6:].split(":")) for f in faits if str(f.get("cle", "")).startswith("serie:")}
        films_langue = {int(str(f.get("cle"))[5:]) for f in faits if str(f.get("cle", "")).startswith("film:")}
        fa = [t for i, t in arr["films_ameliores"] if i not in films_langue]
        ea = {k: v for k, v in arr["episodes_ameliores"].items() if (k[0], k[1]) not in saisons_langue}
        nea = sum(len(v) for v in ea.values())
        parts = ([pluriel(len(fa), "film")] if fa else []) + ([pluriel(nea, "épisode")] if nea else [])
        if parts:
            noms = fa + [k[2] for k, v in sorted(ea.items(), key=lambda kv: -len(kv[1]))]
            L.append("Meilleures versions : %s (%s)." % (" et ".join(parts), liste_courte(noms, 2)))
    replis = []
    for m in M:
        t = m.get("title") or ""
        if "version de repli" in t or (m.get("message") or "").startswith("version de repli"):
            replis.append(re.sub(r"\s*(\(\d+ episodes?\))?\s*(:\s*version de repli.*)?$", "", t))
    if replis:
        L.append("Versions de repli prises : %d (%s)." % (len(replis), liste_courte(replis, 2)))

    # 3. échecs annulés tout seuls
    refaits = {f.get("titre") for f in faits}           # annulé puis refait plus tard dans la fenêtre : on ne le dit plus annulé
    annules = ["%s (%s)" % (a.get("titre", "?"), raison_courte(a.get("message"))) for a in (lg.get("annules") or []) if a.get("titre") not in refaits]
    for m in M:
        t = (m.get("title") or "")
        if re.search(r"échec, retour fait" if not lc.politique_coupee() else r"échec, retour fait|Remplacement à vérifier", t):   # notifs-20261223
            annules.append("%s (%s)" % (t.split(":")[0], raison_courte(m.get("message"))))
    if annules:
        L.append("Annulé tout seul : %s." % liste_courte(annules, 2))
    avoir = [re.split(r" : |\s*\(", m.get("title") or "")[0] for m in M
             if set(m.get("tags") or []) & {"à voir", "avoir"} and "version de repli" not in (m.get("title") or "") + (m.get("message") or "")[:20]
             and not re.search(r"Remplacement à vérifier", m.get("title") or "")]
    if not lc.politique_coupee():        # notifs-20261223 : messages rendus silencieux (classe B) en une ligne simple chacun, sans nom d'outil
        dernier = {lc.regle_de(m.get("title"), m.get("message"))[0]: i for i, m in enumerate(M) if lc.regle_de(m.get("title"), m.get("message"))}
        avoir = list(dict.fromkeys(x for x in (lc.ligne_bilan(m.get("title"), m.get("message")) for i, m in enumerate(M)
                                               if (lc.regle_de(m.get("title"), m.get("message")) or ("", ""))[1] == "B"
                                               and not (lc.regle_de(m.get("title"), m.get("message"))[0] == "fichiers" and dernier["fichiers"] != i)) if x))
    # Sonarr / Radarr publient eux-mêmes (connexion ntfy, sujet media-nuit la nuit : scripts/arr-ntfy-nuit.py, nuit-suites-20261223) :
    # « Manual Interaction » = un téléchargement fini que Sonarr / Radarr n'importent pas sans décision -> à regarder ;
    # « Health Issue » -> à voir sans urgence.
    manuels = {}
    for m in M:
        g = re.match(r"^(Sonarr|Radarr) - (Manual Interaction|Health Issue)", m.get("title") or "")
        if g and g.group(2) == "Manual Interaction":
            manuels.setdefault(g.group(1), []).append(re.split(r" - | \[", (m.get("message") or "?").strip())[0])
        elif g and lc.politique_coupee():
            avoir.append("alerte de santé de " + g.group(1))
    # Diun (annonces de nouvelles versions d'images) : contrôle à 10:00 depuis le 23/12 ; s'il en part une la nuit, elle est dite ici
    versions = [re.sub(r"^.*/", "", (m.get("title") or "")[len("Nouvelle version : "):]) for m in M if (m.get("title") or "").startswith("Nouvelle version : ")]
    if versions and lc.politique_coupee():   # notifs-20261223 : mises à jour d'images = machinerie, jamais sur le téléphone (comptées en fin de bilan)
        avoir.append("%s (%s)" % ("nouvelle version d'image" if len(versions) == 1 else "nouvelles versions d'images", liste_courte(versions, 3)))
    act_manuels = ["%s à importer à la main dans %s (%s)" % (pluriel(len(n), "téléchargement"), app, liste_courte(list(dict.fromkeys(n)), 2))
                   for app, n in sorted(manuels.items())]
    if not lc.politique_coupee():        # notifs-20261223 : même fait, sans nom d'outil ni « téléchargement » (mot réservé au téléphone)
        act_manuels = ["%s : %s bloquée%s avant la médiathèque, à trancher à ton retour" % (
            liste_courte(list(dict.fromkeys(n)), 2), pluriel(len(n), "arrivée"), "s" if len(n) > 1 else "") for app, n in sorted(manuels.items())]
    pos_avoir = len(L)
    if avoir:
        L.append("À voir sans urgence : %s." % liste_courte(avoir, 3))

    pv = s.get("preuve")                 # qualite-preuve-20261223 : une ligne, seulement après un passage de la nuit
    if pv:
        nv = pv.get("nouveaux") or []
        L.append("Meilleure version : %d titres sur %d prouvés au mieux ; écarts de la semaine : %d%s." % (
            pv.get("prouves", 0), pv.get("total", 0), pv.get("ecarts_semaine", 0), (" (nouveau : %s)" % liste_courte(nv, 2)) if nv else ""))

    # 4. santé, en une ligne
    sant, action = [], []
    tests = s.get("tests")
    if tests:
        total, rouges, noms = tests
        sant.append("tests %d/%d" % (total - rouges, total) if rouges else "tests OK")
        if rouges:
            action.append((4, "tests en rouge (%s)" % liste_courte(noms, 2), "accueil"))
    else:
        sant.append("tests : pas de passage")
        action.append((4, "les tests de la nuit n'ont pas tourné", "accueil"))
    age = s.get("sauvegarde_age_h")
    if age is None or age > 30:
        sant.append("sauvegarde manquante")
        action.append((1, "pas de sauvegarde depuis %s" % ("toujours" if age is None else "%d h" % age), "accueil"))
    else:
        sant.append("sauvegarde OK" + (" (test en échec)" if s.get("test_sauvegarde") == "echec" else ""))
        if s.get("test_sauvegarde") == "echec":
            action.append((3, "le test de la sauvegarde a échoué", "accueil"))
    rs = s.get("restaurations") or []
    if rs:
        ko = [t for t, ok in rs if not ok]
        if ko and rs[-1][1]:
            sant.append("essai de restauration en échec à %s puis réussi à %s" % (hm(ko[0]), hm(rs[-1][0])))
        elif ko:
            sant.append("essai de restauration en échec à %s" % hm(ko[-1]))
            action.append((3, "l'essai de restauration a échoué", "accueil"))
        else:
            sant.append("essai de restauration OK")
    tr, po = s.get("trident"), s.get("pool")
    disques = []
    if tr:
        disques.append("Trident %d %% (%d Go libres)" % (tr[0], tr[1]))
        if tr[1] < SEUIL_TRIDENT_GO:
            action.append((0, "le Trident est presque plein (%d Go libres)" % tr[1], "accueil"))
    else:
        disques.append("Trident absent")
        action.append((2, "le Trident n'est pas monté", "accueil"))
    if po:
        disques.append("pool %d %%" % po[0])
        if 100 - po[0] < SEUIL_POOL_LIBRE_PC:
            action.append((0, "le pool est presque plein (%d %%)" % po[0], "accueil"))
    sant += disques
    c = s.get("controle")
    if c:
        cont = next((x for x in c.get("controles", []) if x.get("nom") == "Conteneurs"), None)
        if cont:
            n = re.search(r"(\d+) en marche", cont.get("detail") or "")
            sant.append(("%s conteneurs en marche" % n.group(1)) if cont.get("ok") and n else "conteneurs : à voir")
            if not cont.get("ok"):
                action.append((0, "des conteneurs ne sont pas sains", "accueil"))
    dv = s.get("disques_veille")         # fiabilite-disques-20261223 : veille des disques
    if dv:
        noms = {"trident": "Trident", "pool": "pool"}
        for cle, raisons, t0, t1 in dv["incidents"]:
            L.append("Disque %s : incident %s%s (%s)." % (noms.get(cle, cle), "depuis " + hm(t0) if not t1 else "de " + hm(t0) + " à " + hm(t1),
                                                          "" if t1 else ", toujours en cours", "; ".join(raisons[:2]) or "?"))
        for cle in dv["quarantaines"]:
            action.append((0, "écritures suspendues sur le %s depuis un incident : contrôle du disque puis disques-veille.py --acquitter %s" % (noms.get(cle, cle), cle), "accueil"))
        t = dv["tendance"].get("trident")
        if t and t[1] is not None:
            sant.append("Trident saturé dans ~%d j (%+.0f Go/j)" % (t[2], t[0]))
            if t[1] < 14:
                action.append((1, "le Trident passera sous 300 Go libres dans ~%d jours" % t[1], "accueil"))
        graves = [x for x in c.get("controles", []) if not x.get("ok") and x.get("grave") and x.get("nom") not in ("Conteneurs", "Unités systemd media-*")]
        if graves:
            action.append((1, "contrôle de la nuit : %s" % graves[0].get("nom", "?").lower(), "accueil"))
    else:
        sant.append("contrôle de la nuit absent")
        action.append((4, "le contrôle de la nuit n'a pas tourné", "accueil"))
    ko = [u for u in (s.get("unites_ko") or [])]
    if ko:
        action.append((2, "%s en échec" % liste_courte([nom_simple(u) for u in ko], 2), "accueil"))
    # échecs de la nuit déjà réparés (rapportés pour mémoire, sans action)
    echecs_nuit = sorted({nom_simple(re.sub(r"^.*(échec de |Échec : )", "", m.get("title") or "")) for m in M
                          if re.match(r"^(Problème : échec de|Échec :)", m.get("title") or "")} - {nom_simple(u) for u in ko} - {"l'essai de restauration"})
    if echecs_nuit:
        sant.append("réparé depuis : " + liste_courte(echecs_nuit, 2))
    lt = (lg.get("tuile") or {})
    if lt.get("arret"):
        action.append((3, "remplacements de langue arrêtés", "accueil"))
    elif lg.get("a_part"):
        action.append((5, "%s à trancher dans les remplacements de langue" % pluriel(len(lg["a_part"]), "titre"), "accueil"))
    L.append("Santé : " + ", ".join(sant) + ".")
    if d.get("erreurs"):
        L.append("(Lecture incomplète : %s.)" % ", ".join(e.split(" : ")[0] for e in d["erreurs"]))

    if act_manuels:
        action.append((5, " ; ".join(act_manuels), "accueil"))

    # 5. une action au plus
    action.sort(key=lambda a: a[0])
    if act_manuels and action[0][1] != " ; ".join(act_manuels):     # une action plus urgente passe devant : les imports restent dits
        if avoir:
            L[pos_avoir] = L[pos_avoir][:-1] + " ; " + " ; ".join(act_manuels) + "."
        else:
            L.insert(pos_avoir, "À voir sans urgence : %s." % " ; ".join(act_manuels))
    nuit_msgs = [m for m in (d.get("messages") or []) if m.get("topic") == nuit_calme.SUJET_NUIT]
    if action:
        L.append("À regarder : %s." % action[0][1])
        titre, categorie, lien = "Bilan du matin : 1 point à regarder", "avoir", lc.HOMEPAGE_PUBLIC
    else:
        L.append("Rien à faire.")
        titre, categorie, lien = "Bilan du matin : rien à faire", "nuit", lc.PWA_PUBLIC + "/"
    if nuit_msgs and not lc.politique_coupee():   # notifs-20261223 : la journée aussi est silencieuse (fenêtre de 24 h)
        nuit = [m for m in nuit_msgs if nuit_calme.heures_calmes(datetime.datetime.fromtimestamp(m.get("time") or 0))]
        parts = ([pluriel(len(nuit), "message") + " de la nuit"] if nuit else []) + (
            ["%s de la journée" % (len(nuit_msgs) - len(nuit)) if nuit else pluriel(len(nuit_msgs), "message") + " de la journée"] if len(nuit_msgs) > len(nuit) else [])
        L.append("(%s repris ici.)" % " et ".join(parts))
    elif nuit_msgs:
        L.append("(%s de la nuit repris ici.)" % pluriel(len(nuit_msgs), "message"))
    if not lc.politique_coupee():        # notifs-20261223 : 10 lignes au plus ; le détail reste derrière « Ouvrir »
        L = resserrer(L)
    return {"titre": titre, "texte": "\n".join(L), "categorie": categorie, "lien": lien, "action": action[0][1] if action else None}


def resserrer(L, maxi=10):
    """notifs-20261223 : au-delà de `maxi` lignes, les lignes secondaires (copies, langues, replis, annulés, preuve…) deviennent UNE ligne « Aussi : … »."""
    if len(L) <= maxi:
        return L
    fixes = ("Arrivé", "Demandes satisfaites", "À voir", "Santé", "À regarder", "Rien à faire", "(")
    rang = lambda l: next((i for i, p in enumerate(("copié", "Versions de repli", "Annulé", "Meilleure version :", "VF + VO", "Meilleures versions")) if p in l), 9)
    sec = sorted((i for i, l in enumerate(L) if not l.startswith(fixes)), key=lambda i: rang(L[i]))[:len(L) - maxi + 1]
    sec.sort()
    if len(sec) < 2:
        return L[:maxi]
    aussi = "Aussi : " + " ; ".join(L[i].rstrip(".") for i in sec)
    aussi = (aussi[:237].rsplit(" ", 1)[0] + " …") if len(aussi) > 240 else aussi + "."
    out = [aussi if i == sec[0] else l for i, l in enumerate(L) if i == sec[0] or i not in sec]
    return out[:maxi]


# ------------------------------------------------------------------------------------------------ historique
def historique(b, envoye, maintenant):
    os.makedirs(ETAT, mode=0o700, exist_ok=True)
    e = {"quand": int(maintenant), "date": time.strftime("%Y-%m-%d %H:%M", time.localtime(maintenant)), "titre": b["titre"],
         "texte": b["texte"], "categorie": b["categorie"], "envoye": envoye}
    with open(ETAT + "/historique.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(e, ensure_ascii=False) + "\n")
    lignes = []
    for l in open(ETAT + "/historique.jsonl", encoding="utf-8"):
        try:
            lignes.append(json.loads(l))
        except ValueError:
            pass
    md = ["# Bilans du matin (les plus récents d'abord ; 90 derniers)", ""]
    for x in reversed(lignes[-90:]):
        md += ["## %s : %s%s" % (x["date"], x["titre"], "" if x.get("envoye") else " (non envoyé)"), "", x["texte"], ""]
    open(ETAT + "/historique.md.tmp", "w", encoding="utf-8").write("\n".join(md))
    os.replace(ETAT + "/historique.md.tmp", ETAT + "/historique.md")


def deja_envoye_aujourdhui(maintenant):
    j = time.strftime("%Y-%m-%d", time.localtime(maintenant))
    try:
        return any(json.loads(l).get("envoye") and json.loads(l).get("date", "").startswith(j) and "[essai]" not in json.loads(l).get("titre", "")
                   for l in open(ETAT + "/historique.jsonl", encoding="utf-8"))
    except (OSError, ValueError):
        return False


def main(a):
    if not a or a[0] not in ("--simuler", "--envoyer"):
        print("usage : bilan-matin.py --simuler [--nuit AAAAMMJJ] | --envoyer [--essai] [--forcer]", file=sys.stderr)
        return 2
    nuit = a[a.index("--nuit") + 1] if "--nuit" in a else None
    maintenant = time.time()
    debut, fin = fenetre(nuit)
    b = composer(collecter(debut, fin, maintenant))
    if "--essai" in a:
        b["titre"] = "[essai] " + b["titre"]
    print("Fenêtre : %s -> %s" % (time.strftime("%d/%m %H:%M", time.localtime(debut)), time.strftime("%d/%m %H:%M", time.localtime(fin))))
    print("Titre : %s\nCatégorie : %s (priorité %d)\nBouton Ouvrir : %s\n---\n%s\n---" % (
        b["titre"], b["categorie"], 2 if not lc.politique_coupee() else lc.CATEGORIES[b["categorie"]][2], b["lien"], b["texte"]))   # notifs-20261223 : bilan discret (priorité 2)
    if a[0] == "--simuler":
        print("(simulation : rien envoyé, rien écrit)")
        return 0
    if "--essai" not in a and "--forcer" not in a and deja_envoye_aujourdhui(maintenant):
        print("bilan déjà envoyé aujourd'hui : rien de plus (--forcer pour renvoyer)")
        return 0
    ok = lc.ntfy(b["titre"], b["texte"], categorie=b["categorie"], ouvrir=b["lien"], regrouper=False)
    historique(b, ok, maintenant)
    print("ntfy :", "envoyé" if ok else "ÉCHEC de l'envoi")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
