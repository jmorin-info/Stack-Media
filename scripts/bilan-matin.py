#!/usr/bin/env python3
"""bilan-matin.py : le bilan du matin, après le contrôle de 06:25 (media-bilan-matin.timer, 07:30), qui résume les dernières 24 h en langage
simple (chantier bilan-matin-20261223), désormais UN BILAN PAR PROFIL ADULTE du foyer (chantier bilan-profils-20261224).

  --simuler [--nuit AAAAMMJJ] [--profil ID] [--unique] [--dimanche] [--figer FICHIER | --jeu FICHIER]
                                affiche, pour chaque envoi prévu, le sujet, le titre, la priorité, le lien et le texte ; n'envoie rien.
                                --nuit = rejoue le matin donné ; --unique = le bilan unique d'avant ; --dimanche = avec « Ta semaine » ;
                                --figer = écrit les faits lus dans FICHIER (jeu d'essai) ; --jeu = rejoue un jeu figé, sans rien lire
  --envoyer [--essai] [--forcer]  envoie sur ntfy et l'inscrit dans l'historique. --essai : titre préfixé « [essai] » (canal d'essai) ;
                                sans --forcer, un seul bilan par jour (un second envoi le même jour est refusé, code 0)

Par profil (bilan-profils-20261224) : chaque profil adulte reçoit le sien sur son sujet ntfy (media-<profil>, état config/bilan-profils.json
posé par scripts/bilan-profils.py --appliquer) : l'essentiel en une phrase, ce qui est arrivé pour lui, « Ce soir », une ligne « Foyer » ;
la santé et les points à regarder ne vont qu'à l'administrateur. Le sujet commun garde le bilan de l'administrateur tant que celui-ci n'est
pas déclaré abonné à son sujet. Rien pour un profil enfant. Dimanche : en plus, « Ta semaine » (trois chiffres, semaine suivante).
Retour au bilan unique ci-dessous, tel quel : fichier config/bilan-profils.off (scripts/bilan-profils.py --retour).

Ce qu'il dit (lecture seule partout) : ce qui est arrivé dans la médiathèque (historique Radarr / Sonarr), les demandes satisfaites, les copies
sur le disque, les remplacements de langue de la nuit et leur avancement, les versions de repli, ce qui a échoué et s'est annulé tout seul,
une ligne de santé (tests, sauvegarde, essai de restauration, espace du Trident et du pool, conteneurs), puis « Rien à faire » ou
« À regarder : … » (une seule action, la plus importante). Il reprend aussi les notifications non urgentes de la nuit, que les scripts
posent sur le sujet « media-nuit » pendant les heures calmes (scripts/nuit_calme.py).
Catégorie (table lib_commun.FAMILLES, famille « rapports ») : « rapport » (priorité 2) si tout va bien, « à voir » (3) s'il y a quelque chose à regarder.
Jamais : aucune requête vers la box, aucune action sur les applis, aucun secret affiché. Historique : /var/lib/media-bilan-matin/historique.md.
"""
import concurrent.futures, datetime, glob, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc   # noqa: E402
import nuit_calme         # noqa: E402

ETAT = os.environ.get("BILAN_MATIN_ETAT", "/var/lib/media-bilan-matin")
HEURE_BILAN = nuit_calme.FIN_CALME          # 07:30 (même réglage que la fin des heures calmes et que media-bilan-matin.timer)
DEBUT_NUIT = "21:00"                        # la « nuit » commence la veille à 21:00
import seuils_espace      # noqa: E402  socle-20261224 (constat 5) : seuils d'espace partagés (config/seuils-espace.json)
_SEUILS = seuils_espace.lire()
SEUIL_POOL_LIBRE_PC = _SEUILS["pool"]["alerte_libre_pct"]       # 10 (inchangé)
SEUIL_TRIDENT_GO = _SEUILS["trident"]["arret_go"]               # « À regarder » : les tâches qui écrivent sur le Trident sont arrêtées (300 ; avant : 50, jamais atteint)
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
    "kodi-fonds": "les fonds d'écran Kodi", "ameliorer": "les meilleures versions",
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
    base = [lc.env("NTFY_TOPIC", "media"), nuit_calme.SUJET_NUIT]
    # bilan-profils-20261224 : un « Disponible » adressé sonne sur le sujet d'un profil : ces sujets sont relus aussi (repli sur les deux
    # sujets d'avant si le droit de lecture manque) ; le bilan ne se relit jamais lui-même (celui de la veille est dans la fenêtre).
    etat = nuit_calme.profils_notifs() or {}
    perso = sorted({p["sujet"] for p in (etat.get("profils") or {}).values()})
    for sujets in ([base + perso] if perso else []) + [base]:
        r = urllib.request.Request("%s/%s/json?poll=1&since=%d" % (NTFY_LOCAL, ",".join(sujets), int(debut)), headers={"Authorization": "Bearer " + jeton})
        try:
            lignes = urllib.request.urlopen(r, timeout=15).read().decode("utf-8", "replace").splitlines()
            break
        except urllib.error.HTTPError:
            if sujets == base:
                raise
    suites = {}
    for l in lignes:
        try:
            m = json.loads(l)
        except ValueError:
            continue
        if m.get("event") == "message" and m.get("time", 0) <= fin and "[essai]" not in (m.get("title") or "") \
                and not re.match(r"^(Bilan du matin|Ta semaine)\b", m.get("title") or ""):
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
    out = {"films": [], "films_ameliores": [], "episodes": {}, "episodes_ameliores": {},
           "tmdb": {"movie": {}, "tv": {}}, "numeros": {}}   # bilan-profils-20261224 : id Radarr / Sonarr -> TMDb ; série -> [(saison, épisode)] arrivés

    def get(port, cle, chemin):
        r = urllib.request.Request("http://127.0.0.1:%d/api/v3/%s" % (port, chemin), headers={"X-Api-Key": lc.env(cle)})
        return json.load(urllib.request.urlopen(r, timeout=60))

    fin_iso = utc(fin)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:      # bilan-profils-20261224 : les deux historiques en même temps
        hr = ex.submit(get, 7878, "RADARR_API_KEY", "history/since?includeMovie=true&date=" + urllib.parse.quote(iso))
        hs = ex.submit(get, 8989, "SONARR_API_KEY", "history/since?includeSeries=true&includeEpisode=true&date=" + urllib.parse.quote(iso))
        hr, hs = hr.result(), hs.result()
    h = [x for x in hr if x.get("date", "") <= fin_iso]
    remplaces = {x.get("movieId") for x in h if x.get("eventType") == "movieFileDeleted"}
    for x in h:
        if x.get("eventType") == "downloadFolderImported":
            t = (x.get("movie") or {}).get("title") or "?"
            out["tmdb"]["movie"][x.get("movieId")] = (x.get("movie") or {}).get("tmdbId") or 0
            (out["films_ameliores"] if x.get("movieId") in remplaces else out["films"]).append((x.get("movieId"), t))
    h = [x for x in hs if x.get("date", "") <= fin_iso]
    remplaces = {x.get("episodeId") for x in h if x.get("eventType") == "episodeFileDeleted"}
    for x in h:
        if x.get("eventType") == "downloadFolderImported":
            s = (x.get("series") or {}).get("title") or "?"
            cle = (x.get("seriesId"), (x.get("episode") or {}).get("seasonNumber"), s)
            d = out["episodes_ameliores"] if x.get("episodeId") in remplaces else out["episodes"]
            d.setdefault(cle, set()).add(x.get("episodeId"))
            out["tmdb"]["tv"][x.get("seriesId")] = (x.get("series") or {}).get("tmdbId") or 0
            if d is out["episodes"]:
                n = (cle[1], (x.get("episode") or {}).get("episodeNumber"))
                if n not in out["numeros"].setdefault(x.get("seriesId"), []):
                    out["numeros"][x.get("seriesId")].append(n)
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
    ry = lire_json(PILE + "/config/qualite/rythme-etat.json") or {}          # qualite-decisions-20261224 : garde d'espace des remplacements
    bl = ry.get("dernier_blocage") or {}
    s["garde_espace"] = bl if bl and bl.get("quand", 0) >= debut else None
    lv = (lire_json(PILE + "/config/demandes/data/liens/etat.json") or {}).get("bilan") or {}   # socle-suite-20261224 (C) : liens AllDebrid
    s["liens_veille"] = lv.get("ligne") if lv.get("ligne") and maintenant - (lv.get("quand") or 0) < 3 * 3600 else None
    try:                                                                     # socle-suite-20261224 (constat 6) : plafond commun de la nuit
        import plafond_nuit
        s["plafond_nuit"] = plafond_nuit.ligne_bilan(maintenant - 3600)       # la nuit qui finit à 12:00 (le bilan part à 07:30)
    except Exception:
        s["plafond_nuit"] = None
    try:                                                                     # box-absence-20261224 : pause, reprise, appareil inconnu (une ligne chacun, une fois)
        import importlib.util
        sp = importlib.util.spec_from_file_location("box_absence", os.path.join(os.path.dirname(os.path.abspath(__file__)), "box-absence.py"))
        ba = importlib.util.module_from_spec(sp); sp.loader.exec_module(ba)
        s["box_absence"] = ba.ligne_bilan(debut)
    except Exception:
        s["box_absence"] = []
    try:
        ko = subprocess.run(["systemctl", "list-units", "media-*", "--state=failed", "--no-legend", "--plain"], capture_output=True, text=True, timeout=20).stdout
        s["unites_ko"] = [l.split()[0] for l in ko.splitlines() if l.strip()]
    except Exception:
        s["unites_ko"] = []
    hc = lire_json(PILE + "/config/demandes/data/home-cinema/dv-perdu.json") or {}   # home-cinema-v1-20261224 : Dolby Vision perdu à la lecture
    s["dv_perdu"] = hc.get("ligne_bilan") if hc and maintenant - (hc.get("quand") or 0) < 30 * 3600 else None
    rq = lire_json(PILE + "/config/qualite/regles-v2-etat.json") or {}   # audit-expert-integration-20261224 : règles de qualité illisibles
    s["regles_qualite"] = rq.get("ligne_bilan") if rq and maintenant - (rq.get("quand") or 0) < 30 * 3600 else None
    sv = lire_json(PILE + "/config/demandes/data/intelligence/superviseur.json") or {}   # intelligence-20261224 : phrase du superviseur
    s["superviseur"] = sv.get("ligne_bilan") if sv and maintenant - (sv.get("quand") or 0) < 20 * 3600 else None
    sa = lire_json(PILE + "/config/qualite/son-animation/bilan.json") or {}   # son-animation-20261224 : « Son amélioré : … » (même format que dv_perdu)
    s["son_animation"] = sa.get("ligne_bilan") if sa and maintenant - (sa.get("quand") or 0) < 30 * 3600 else None
    s["erreurs_unites"] = erreurs_unites(maintenant)          # environnement-20261225 : échecs des unités media-* non corrigés ni attendus
    sm = lire_json("/var/lib/media-sonarr-memoire/etat.json") or {}   # environnement-20261225 : recréation de Sonarr de la nuit (faite ou reportée)
    s["sonarr_memoire"] = sm.get("ligne_bilan") if sm and maintenant - (sm.get("quand") or 0) < 20 * 3600 else None
    rt = lire_json(ETAT + "/rattrapage.json") or {}          # socle-20261224 : échéances, versions d'images, sous-titres (scripts/bilan-rattrapage.py)
    s["rattrapage"] = rt.get("lignes") if rt and maintenant - (rt.get("quand") or 0) < 20 * 3600 else None
    return s


def erreurs_unites(maintenant, fichier="/var/lib/media-erreurs/erreurs.json"):
    """environnement-20261225 : la ligne_bilan de scripts/journal-erreurs-unites.py, SEULEMENT si une tâche a échoué dans les 24 h sans être
    corrigée ni attendue (statut « non corrigé ») ; None sinon (échecs expliqués, essais, rien) ou si le journal a plus de 30 h."""
    j = lire_json(fichier) or {}
    if not j or maintenant - (j.get("quand") or 0) > 30 * 3600:
        return None
    nc = [g for g in j.get("groupes") or [] if g.get("classe") == "tache" and g.get("statut") == "non corrigé"
          and (g.get("dernier") or 0) >= maintenant - 86400]
    return j.get("ligne_bilan") if nc and j.get("ligne_bilan") else None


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


def calendrier(fin, jours=8):
    """bilan-profils-20261224 : ce qui est attendu à partir de la veille du bilan (épisodes surveillés de Sonarr, sorties vidéo de Radarr),
    pour « Ce soir » et « Semaine prochaine ». [{"type", "tmdb", "titre", "quand" (epoch), "s", "e"}], trié. Lecture seule (GET)."""
    utc = lambda e: datetime.datetime.fromtimestamp(e, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    epoch = lambda iso: datetime.datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp()
    bornes = "start=%s&end=%s&unmonitored=false" % (utc(fin - 86400), utc(fin + jours * 86400))

    def get(port, cle, chemin):
        r = urllib.request.Request("http://127.0.0.1:%d/api/v3/%s" % (port, chemin), headers={"X-Api-Key": lc.env(cle)})
        return json.load(urllib.request.urlopen(r, timeout=30))

    out = []
    for e in get(8989, "SONARR_API_KEY", "calendar?includeSeries=true&" + bornes):
        if e.get("airDateUtc") and e.get("seasonNumber") and not e.get("hasFile"):   # environnement-20261225 : déjà arrivé = pas « Ce soir » (Harry Potter, 25/12)
            out.append({"type": "tv", "tmdb": (e.get("series") or {}).get("tmdbId") or 0, "titre": (e.get("series") or {}).get("title") or "?",
                        "quand": epoch(e["airDateUtc"]), "s": e.get("seasonNumber"), "e": e.get("episodeNumber")})
    for f in get(7878, "RADARR_API_KEY", "calendar?" + bornes):
        sortie = min((f[k] for k in ("digitalRelease", "physicalRelease") if f.get(k)), default=None)
        if sortie and not f.get("hasFile"):
            out.append({"type": "movie", "tmdb": f.get("tmdbId") or 0, "titre": f.get("title") or "?", "quand": epoch(sortie) + 12 * 3600, "s": None, "e": None})
    return sorted((x for x in out if fin - 86400 <= x["quand"] <= fin + jours * 86400), key=lambda x: x["quand"])


def memoire_lire():
    """Points déjà dits les jours précédents : {clé: {"premier": "AAAA-MM-JJ", "dernier": …, "n": jours de suite}} (points.json)."""
    return lire_json(ETAT + "/points.json") or {}


SOURCES = ("messages", "arr", "langue", "sante", "calendrier", "foyer")   # ordre d'affichage des lectures manquantes


def collecter(debut, fin, maintenant=None, sans=()):
    """Faits de la fenêtre. Chaque source est lue à part, en parallèle (bilan-profils-20261224) : une source absente ou lente vaut None et
    est notée dans "erreurs", jamais d'exception ; "durees" = secondes par source. `sans` : sources à ne pas lire."""
    maintenant = maintenant or time.time()
    d = {"debut": debut, "fin": fin, "erreurs": [], "durees": {}}
    lectures = {"messages": lambda: ntfy_messages(debut, fin), "arr": lambda: arr_historique(debut, fin),
                "langue": lambda: remplacements_langue(debut, fin), "sante": lambda: sante(debut, maintenant),
                "calendrier": lambda: calendrier(fin), "foyer": lambda: lc.foyer_lire(timeout=8)}

    def lire(cle):
        t = time.time()
        try:
            return cle, lectures[cle](), None, time.time() - t
        except Exception as e:
            return cle, None, type(e).__name__, time.time() - t

    cles = [c for c in SOURCES if c not in sans]
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(cles) or 1) as ex:
        for cle, v, err, duree in ex.map(lire, cles):
            d[cle], d["durees"][cle] = v, round(duree, 2)
            if err:
                d["erreurs"].append("%s : %s" % (cle, err))
    for c in sans:
        d[c] = None
    d["memoire"] = memoire_lire()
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
    avoir += [x for x in s.get("rattrapage") or [] if x not in avoir]   # socle-20261224 (constat 12) : vu de jour, hors de la fenêtre de la nuit
    pos_avoir = len(L)
    if avoir:
        L.append("À voir sans urgence : %s." % liste_courte(avoir, 3))

    pv = s.get("preuve")                 # qualite-preuve-20261223 : une ligne, seulement après un passage de la nuit
    if pv:
        nv = pv.get("nouveaux") or []
        L.append("Meilleure version : %d titres sur %d prouvés au mieux ; écarts de la semaine : %d%s." % (
            pv.get("prouves", 0), pv.get("total", 0), pv.get("ecarts_semaine", 0), (" (nouveau : %s)" % liste_courte(nv, 2)) if nv else ""))
    if s.get("liens_veille"):            # socle-suite-20261224 (C) : « 2 liens renouvelés, 1 film introuvable », seulement s'il y a quelque chose
        L.append("Liens AllDebrid (24 h) : %s." % s["liens_veille"])
    if s.get("plafond_nuit"):            # socle-suite-20261224 (constat 6) : « Cette nuit : N remplacements, X Go » (+ plafond atteint)
        L.append(s["plafond_nuit"] + ".")
    for l in s.get("box_absence") or []:  # box-absence-20261224
        L.append(l)
    ge = s.get("garde_espace")           # qualite-decisions-20261224 : une ligne, aucune notification à part
    if ge:
        L.append("Remplacements « meilleure version » suspendus cette nuit : %s n'avait que %d Go libres (seuil %d Go)." % (
            "le disque WD (corbeille des anciennes versions)" if ge.get("disque") == "pool" else "le Trident", ge.get("libre_go", 0), ge.get("seuil_go", 300)))

    # 4. santé, en une ligne
    sant, action, calmes = [], [], []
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
    c = s.get("controle")
    if c:
        cont = next((x for x in c.get("controles", []) if x.get("nom") == "Conteneurs"), None)
        if cont:
            n = re.search(r"(\d+) en marche", cont.get("detail") or "")
            sant.append(("%s conteneurs en marche" % n.group(1)) if cont.get("ok") and n else "conteneurs : à voir")
            if not cont.get("ok"):
                action.append((0, "des conteneurs ne sont pas sains", "accueil"))
        graves = [x for x in c.get("controles", []) if not x.get("ok") and x.get("grave") and x.get("nom") not in ("Conteneurs", "Unités systemd media-*")]
        # bilan-profils-20261224 : un contrôle « non urgent » de la politique (budgets des indexeurs, cohérence…) n'est pas une action :
        # le 24/12 un dépassement de la veille, déjà traité, était dit « À regarder ». Il est dit une fois, sans urgence (bilan par profil).
        calmes = [x for x in graves if re.search(lc.CONTROLES_NON_URGENTS, (x.get("nom") or "").lower())]
        graves = [x for x in graves if x not in calmes]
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
    return {"titre": titre, "texte": "\n".join(L), "categorie": categorie, "lien": lien, "action": action[0][1] if action else None,
            # bilan-profils-20261224 : pièces reprises telles quelles par composer_profil()
            "pieces": {"sant": sant, "actions": action, "avoir": avoir, "manuels": act_manuels, "copies": copies, "replis": replis,
                       "annules": annules, "demandes": demandes, "calmes": [x.get("nom") or "?" for x in calmes],
                       "incidents": [l for l in L if l.startswith("Disque ")], "garde": [l for l in L if l.startswith("Remplacements « meilleure version » suspendus")]}}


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


# ------------------------------------------------------------------------------------------------ bilan par profil (bilan-profils-20261224)
# Un bilan par profil adulte (pur : testé hors ligne sur les journées réelles figées). Ordre : l'essentiel en une phrase, ce qui est
# arrivé POUR LUI (demandes, « Me prévenir », nouveaux épisodes de ses séries), « Ce soir », une ligne « Foyer » ; pour l'administrateur
# seulement : santé (une ligne, les anomalies seules), points sans urgence, action. 10 lignes au plus. Rien pour un profil enfant.
ADMIN_DEFAUT = "parent"
MAXI = 10
JOURS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
MOIS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
SANTE_NORMALE = (r"^(tests OK|sauvegarde OK|essai de restauration OK|essai de restauration en échec à \S+ puis réussi à \S+"
                 r"|Trident \d+ % \(\d+ Go libres\)|pool \d+ %|\d+ conteneurs en marche|réparé depuis : .*)$")
SEUIL_TRIDENT_DIT_GO = _SEUILS["trident"]["alerte_go"]           # dit dans la santé dès 400 Go libres, avant les arrêts (avant : 300)
CONTROLES_PHRASES = ((r"budgets des indexeurs", "les recherches automatiques ont dépassé leur quota hier (rien à faire)"),
                     (r".", "un contrôle de cohérence de la nuit est à revoir au retour"))


def et(noms, n=3):
    """« A, B et C » ; au-delà de n : « A, B et 2 autres »."""
    v = list(dict.fromkeys(x for x in noms if x))
    if len(v) > n:
        return "%s et %d autre%s" % (", ".join(v[:n - 1]), len(v) - n + 1, "s" if len(v) - n + 1 > 1 else "")
    return ", ".join(v[:-1]) + (" et " if len(v) > 1 else "") + (v[-1] if v else "")


def jour_fr(epoch, avec_mois=True):
    t = time.localtime(epoch)
    return "%s %d%s" % (JOURS[t.tm_wday], t.tm_mday, (" " + MOIS[t.tm_mon - 1]) if avec_mois else "")


def adultes(d, etat=None):
    """Profils adultes dans l'ordre du foyer (administrateur d'abord) ; foyer illisible : l'administrateur seul."""
    admin = (etat or {}).get("admin") or ADMIN_DEFAUT
    ps = [p for p in ((d.get("foyer") or {}).get("profils") or []) if not p.get("enfant")] or [{"id": admin, "nom": admin.capitalize()}]
    return sorted(ps, key=lambda p: p["id"] != admin)


def cle_point(texte):
    return re.sub(r"\d+", "#", (texte or "").lower())[:90]


def pour_profil(d, pid, admin=ADMIN_DEFAUT, sujets=None):
    """Ce qui concerne UN profil dans la fenêtre : {"demandes": [noms], "prevenus": [noms], "episodes": [(nom, n, numéros)], "ce_soir": [textes],
    "prochains": [(epoch, nom)]}. sujets : {sujet ntfy: profil} (un « Disponible » publié sur le sujet d'un profil est à lui)."""
    foyer, arr = d.get("foyer"), d.get("arr") or {}
    M = deplier(d.get("messages") or [])
    tm = arr.get("tmdb") or {"movie": {}, "tv": {}}
    connus = ((foyer or {}).get("demandes") or []) + [x for sv in ((foyer or {}).get("suivis") or {}).values() for c in ("reprendre", "liste") for x in sv.get(c) or []]

    def fiche(genre, tmdb=0, titre=None):
        """Entrée connue de la page pour ce titre (nom français, TMDb), d'après le TMDb sinon le nom."""
        ct = lc._cle_titre(titre)
        return next((x for x in connus if x.get("type") == genre and ((tmdb and x.get("tmdb") == tmdb) or (not tmdb and ct and lc._cle_titre(x.get("titre")) == ct))), None)

    def a_lui(genre, tmdb=0, titre=None, defaut=False):
        """Le titre concerne-t-il ce profil ? Foyer illisible, ou titre demandé par un inconnu (`defaut`) : l'administrateur."""
        if not foyer:
            return defaut and pid == admin
        qui = lc.foyer_destinataires(foyer, genre, tmdb, titre, admin)
        return pid in qui or (not qui and defaut and pid == admin)

    liste = ((foyer or {}).get("suivis") or {}).get(pid, {}).get("liste") or []
    dans_liste = lambda genre, tmdb: bool(tmdb) and any(x.get("type") == genre and x.get("tmdb") == tmdb for x in liste)
    demandes, prevenus, episodes, vus = [], [], {}, set()
    # 1. « Disponible » de la page : films -> demandes satisfaites ; séries -> épisodes
    for m in M:
        if (m.get("title") or "") != "Disponible":
            continue
        txt = (m.get("message") or "").strip()
        nom = re.sub(r"( est disponible\b| : \d+ envois).*$", "", txt, flags=re.S).strip()
        eps = [(int(a), int(b)) for a, b in re.findall(r"S(\d+)E(\d+)", txt)]
        genre = "tv" if eps else "movie"
        f = fiche(genre, 0, nom) or {}
        a_qui = (sujets or {}).get(m.get("topic"))
        if (a_qui == pid) if a_qui else a_lui(genre, f.get("tmdb") or 0, nom, defaut=True):
            if genre == "movie":
                if (f.get("tmdb") or nom.lower()) not in vus:
                    vus.add(f.get("tmdb") or nom.lower())
                    vus.add(lc._cle_titre(nom) if f else None)
                    (prevenus if dans_liste("movie", f.get("tmdb")) else demandes).append(nom)
            else:
                e = episodes.setdefault(f.get("tmdb") or lc._cle_titre(nom), {"nom": re.sub(r"\s*\(\d{4}\)$", "", nom), "eps": set(), "n": 0})
                e["eps"] |= set(eps)
    # 2. films arrivés (historique) qui sont des demandes de la page
    for mid, titre in arr.get("films") or []:
        tmdb = tm["movie"].get(mid) or tm["movie"].get(str(mid)) or 0
        f = fiche("movie", tmdb, titre)
        if f and (f.get("tmdb") or lc._cle_titre(f["titre"])) not in vus and lc._cle_titre(f["titre"]) not in vus and a_lui("movie", f.get("tmdb") or 0, f["titre"], defaut=True):
            vus.add(f.get("tmdb") or lc._cle_titre(f["titre"]))
            (prevenus if dans_liste("movie", f.get("tmdb")) else demandes).append(f["titre"])
    # 3. nouveaux épisodes des séries qu'il suit (en cours, dans sa liste, demandées)
    for (sid, saison, titre), ids in (arr.get("episodes") or {}).items():
        tmdb = tm["tv"].get(sid) or tm["tv"].get(str(sid)) or 0
        if not a_lui("tv", tmdb, titre):
            continue
        f = fiche("tv", tmdb, titre) or {}
        e = episodes.setdefault(tmdb or lc._cle_titre(titre), {"nom": re.sub(r"\s*\(\d{4}\)$", "", f.get("titre") or titre), "eps": set(), "n": 0})
        e["n"] += len(ids)
        e["eps"] |= {tuple(x) for x in (arr.get("numeros") or {}).get(sid) or (arr.get("numeros") or {}).get(str(sid)) or [] if x[0] == saison and x[1] is not None}
    for cle, e in list(episodes.items()):
        e["n"] = max(e["n"], len(e["eps"]))
        if (1, 1) in e["eps"] and dans_liste("tv", cle if isinstance(cle, int) else 0):     # début d'une série de sa liste : « tu voulais être prévenu »
            prevenus.append("%s (%s)" % (e["nom"], "le début de la série" if e["n"] > 1 else "le premier épisode"))
            del episodes[cle]
    # 4. ce soir et les jours suivants (calendrier des épisodes surveillés, sorties vidéo, dates de sa liste)
    fin = d["fin"]
    t = datetime.datetime.fromtimestamp(fin)
    demain6 = (t.replace(hour=6, minute=0, second=0, microsecond=0) + datetime.timedelta(days=1)).timestamp()
    arrives = lambda x: any(x.get("tmdb") == (tm["tv"].get(sid) or tm["tv"].get(str(sid))) and [x["s"], x["e"]] in [list(n) for n in nums]
                            for sid, nums in ((arr.get("numeros") or {}).items()))
    soir, prochains, deja = {}, [], set()
    for x in d.get("calendrier") or []:
        if not a_lui(x["type"], x.get("tmdb") or 0, x.get("titre"), defaut=False):
            continue
        nom = re.sub(r"\s*\(\d{4}\)$", "", (fiche(x["type"], x.get("tmdb") or 0, x.get("titre")) or x).get("titre") or "?")
        if (fin <= x["quand"] < demain6) or (x["type"] == "tv" and d["debut"] <= x["quand"] < fin and d.get("arr") is not None and not arrives(x)):
            g = soir.setdefault((x["type"], x.get("tmdb") or nom), {"nom": nom, "type": x["type"], "eps": {}, "quand": x["quand"]})
            if x["type"] == "tv":
                g["eps"].setdefault(x["s"], []).append(x["e"])
            deja.add((x["type"], x.get("tmdb")))
        elif demain6 <= x["quand"] < fin + 8 * 86400 and (x["type"], x.get("tmdb")) not in {(a, b) for _, _, a, b in prochains}:
            prochains.append((x["quand"], nom, x["type"], x.get("tmdb")))
    ce_soir = []
    for g in sorted(soir.values(), key=lambda g: g["quand"]):
        if g["type"] == "tv":
            h = time.localtime(g["quand"])
            ce_soir.append("%s (%s%s)" % (g["nom"], lc._eps_texte(g["eps"]), ", attendu vers %d h" % h.tm_hour if g["quand"] >= fin else ", attendu d'un moment à l'autre"))
        else:
            ce_soir.append("%s (sortie vidéo aujourd'hui)" % g["nom"])
    for x in liste:                                    # dates de « Ma liste » / « Me prévenir » que le calendrier ne connaît pas encore
        try:
            q = time.mktime(time.strptime(x.get("date") or "", "%Y-%m-%d")) + 12 * 3600
        except ValueError:
            continue
        if x.get("code") != "bientot" or (x["type"], x.get("tmdb")) in deja | {(a, b) for _, _, a, b in prochains}:
            continue
        nom = re.sub(r"\s*\(\d{4}\)$", "", x.get("titre") or "?")
        if fin - 43200 <= q < demain6:
            ce_soir.append("%s (sortie prévue aujourd'hui)" % nom)
        elif demain6 <= q < fin + 8 * 86400:
            prochains.append((q, nom, x["type"], x.get("tmdb")))
    if any(re.match(r"^La séance de la semaine", m.get("title") or "") for m in M):
        ce_soir.append("la séance de la semaine est prête")
    return {"demandes": demandes, "prevenus": prevenus,
            "episodes": [(e["nom"], e["n"], sorted(e["eps"])) for e in sorted(episodes.values(), key=lambda e: -e["n"])],
            "ce_soir": ce_soir, "prochains": sorted(prochains)}


def ligne_foyer(d, perso):
    """Une ligne courte pour tout le foyer (arrivées et meilleures versions, sans redire ce qui est déjà dit au profil)."""
    arr = d.get("arr")
    if arr is None:
        return "Foyer : liste des arrivées illisible ce matin.", (0, 0)
    films = [t for _, t in arr["films"]]
    nb_ep = sum(len(v) for v in arr["episodes"].values())
    dits = {lc._cle_titre(x) for x in perso["demandes"] + perso["prevenus"]} | {lc._cle_titre(n) for n, _, _ in perso["episodes"]}
    noms_f = [x for x in films if lc._cle_titre(x) not in dits]       # coherence-20261225 : une parenthèse par sorte (jamais une série parmi les films)
    noms_s = [k[2] for k, v in sorted(arr["episodes"].items(), key=lambda kv: -len(kv[1])) if lc._cle_titre(k[2]) not in dits]
    parts = []
    arrive = " et ".join(x for x in (pluriel(len(films), "film") + (" (%s)" % liste_courte(noms_f, 2) if noms_f else "") if films else "",
                                     pluriel(nb_ep, "épisode") + (" (%s)" % liste_courte(noms_s, 2) if noms_s else "") if nb_ep else "") if x)
    if arrive:
        parts.append("%s arrivé%s" % (arrive, "s" if len(films) + nb_ep > 1 else ""))
    nfa, nea = len(arr.get("films_ameliores") or []), sum(len(v) for v in (arr.get("episodes_ameliores") or {}).values())
    mieux = " et ".join(x for x in (pluriel(nfa, "film") if nfa else "", pluriel(nea, "épisode") if nea else "") if x)
    if mieux:
        parts.append("%s remplacé%s par une meilleure version" % (mieux, "s" if nfa + nea > 1 else ""))
    return ("Foyer : " + " ; ".join(parts) + ".") if parts else "", (len(films), nb_ep)


def ranger_avoir(avoir):
    """coherence-20261225 : « À voir sans urgence » dans l'ordre utile, regroupé. D'abord ce qui a changé (ou devait changer) des fichiers
    cette nuit : promesses non tenues, nouvelles versions à vérifier, prises refusées (une ligne par sorte, les titres ensemble) ; puis la
    phrase du superviseur, « Paru cette nuit », le reste."""
    promesses, verifs, refus, autres = [], [], [], []
    for x in [y.rstrip(" .") for y in avoir]:
        m = re.match(r"^Promesse non tenue : (.+?) \(\d{4}\) : ", x) or re.match(r"^Promesse non tenue : (.+?) : ", x)
        if m:
            promesses.append(m.group(1)); continue
        m = re.match(r"^(.+?) : prise refusée avant le remplacement", x)
        if m:
            refus.append(m.group(1)); continue
        if re.match(r"^.+? : (nouvelle version à vérifier|la nouvelle version a perdu des langues)", x):
            verifs.append(x); continue
        autres.append(x)
    out = []
    if promesses:
        out.append("%s non tenue%s, remis en tête de la file des remux : %s" % ("Promesses" if len(promesses) > 1 else "Promesse",
                                                                               "s" if len(promesses) > 1 else "", et(promesses, 4)))
    out += verifs
    if refus:
        out.append("%s avant le remplacement (rien n'a changé, carte%s à revoir) : %s" % (
            "Prises refusées" if len(refus) > 1 else "Prise refusée", "s" if len(refus) > 1 else "", et(refus, 4)))
    rang = lambda x: 0 if re.match(r"^Superviseur\b", x) else (1 if re.match(r"^Paru cette nuit\b", x) else 2)
    return out + sorted(autres, key=rang)


def partie_admin(d, hier, aujourdhui):
    """Lignes réservées à l'administrateur : (lignes pondérées, nombre d'actions montrées, lien, mémoire des points mise à jour, action).
    Mémoire : un point sans urgence déjà dit la veille n'est plus « à regarder » ni « à voir » : il passe en « Déjà signalé (depuis le …) »
    et n'est redit normalement qu'une fois par semaine. Les urgences (disque, conteneurs, sauvegarde, tâche en échec) sont toujours dites."""
    b = composer(d)
    pc, mem, nouv = b["pieces"], d.get("memoire") or {}, {}
    anomalies = [x for x in pc["sant"] if not re.match(SANTE_NORMALE, x)]
    tr = (d.get("sante") or {}).get("trident")
    if tr and tr[1] < SEUIL_TRIDENT_DIT_GO and not any("Trident" in a for a in anomalies):
        anomalies.append("Trident : %d Go libres" % tr[1])
    L = [(l, 1) for l in pc["incidents"]]
    if d.get("sante") is None:
        L.append(("Santé : état de la station illisible ce matin.", 2))
    elif anomalies:
        L.append(("Santé : %s ; le reste va bien." % ", ".join(anomalies), 2))
    else:
        L.append(("Santé : tout va bien (tests, sauvegarde, disques).", 6))
    manuels = " ; ".join(pc["manuels"])
    actions = [(r, t) for r, t, _ in sorted(pc["actions"], key=lambda a: a[0]) if r <= 4]
    calmes = [next(ph for motif, ph in CONTROLES_PHRASES if re.search(motif, n.lower())) for n in pc["calmes"]]
    avoir = list(dict.fromkeys(pc["avoir"] + pc["manuels"] + calmes + [t for r, t, _ in pc["actions"] if r > 4 and t != manuels]))
    avoir = [x for x in avoir if not re.match(r"^la séance de la semaine", x)]          # dite dans « Ce soir »
    if (d.get("sante") or {}).get("dv_perdu"):                                          # home-cinema-v1-20261224
        avoir.append(d["sante"]["dv_perdu"])
    if (d.get("sante") or {}).get("regles_qualite"):                                    # audit-expert-integration-20261224
        avoir.append(d["sante"]["regles_qualite"])
    if (d.get("sante") or {}).get("superviseur"):                                       # intelligence-20261224
        avoir.append(d["sante"]["superviseur"])
    if (d.get("sante") or {}).get("son_animation"):                                     # son-animation-20261224
        avoir.append(d["sante"]["son_animation"])
    if (d.get("sante") or {}).get("erreurs_unites"):                                    # environnement-20261225
        avoir.append(d["sante"]["erreurs_unites"])
    if (d.get("sante") or {}).get("sonarr_memoire"):                                    # environnement-20261225
        avoir.append(d["sante"]["sonarr_memoire"])
    avoir += [x for x in (d.get("sante") or {}).get("rattrapage") or [] if x not in avoir]   # socle-20261224 (constat 12)
    avoir = ranger_avoir(avoir)                                                         # coherence-20261225 : ordre et regroupement
    if (d.get("sante") or {}).get("plafond_nuit"):                                      # coherence-20261225 : ligne du plafond (perdue au bilan par profil)
        L.append((d["sante"]["plafond_nuit"] + ".", 3))

    def connu(texte, urgent=False):
        """(déjà signalé ?, depuis) et note le point dans la mémoire du jour."""
        k, m = cle_point(texte), mem.get(cle_point(texte))
        if m and m.get("dernier") == aujourdhui:           # deuxième passage le même jour (--forcer) : même réponse qu'au premier
            nouv[k] = dict(m)
            return (m.get("n", 1) > 1 and not urgent and m.get("n", 1) % 7 != 1), m["premier"]
        suite = bool(m) and m.get("dernier") == hier
        n = (m.get("n", 1) + 1) if suite else 1
        nouv[k] = {"premier": m["premier"] if suite else aujourdhui, "dernier": aujourdhui, "n": n}
        return (suite and not urgent and n % 7 != 1), nouv[k]["premier"]

    montrees, vues, deja = [], [], []
    for r, t in actions:
        c, depuis = connu(t, urgent=r <= 2)
        (deja if c else montrees).append((t, depuis))
    for t in avoir:
        c, depuis = connu(t)
        (deja if c else vues).append((t, depuis))
    if vues:
        L.append(("À voir sans urgence : %s." % " ; ".join([t for t, _ in vues[:5]] + (["%d autres" % (len(vues) - 5)] if len(vues) > 5 else [])), 4))
    # versions de repli et remplacements annulés tout seuls : machinerie sans action possible, plus dits (le détail reste dans la page)
    aussi = ([liste_courte(pc["copies"], 2)] if pc["copies"] else []) + (["remplacements suspendus cette nuit (Trident presque plein)"] if pc["garde"] else [])
    if aussi:
        L.append(("Aussi : %s." % " ; ".join(aussi), 7))
    if d.get("erreurs"):
        noms = {"messages": "notifications", "arr": "arrivées", "langue": "remplacements", "sante": "santé", "calendrier": "calendrier", "foyer": "profils"}
        L.append(("(Lecture incomplète : %s.)" % ", ".join(noms.get(e.split(" : ")[0], e.split(" : ")[0]) for e in d["erreurs"]), 5))
    if deja:
        d0 = min(x[1] for x in deja)
        L.append(("Déjà signalé, rien de neuf : %s (depuis le %s/%s)." % (liste_courte([t for t, _ in deja], 2), d0[8:10], d0[5:7]), 8))
    if montrees:
        L.append(("À regarder : %s%s." % (montrees[0][0], " (et %s)" % pluriel(len(montrees) - 1, "autre point", "autres points") if len(montrees) > 1 else ""), 0))
    return L, len(montrees), (lc.HOMEPAGE_PUBLIC if montrees else lc.PWA_PUBLIC + "/"), nouv, (montrees[0][0] if montrees else None)


def composer_profil(d, pid, admin=ADMIN_DEFAUT, sujets=None, commun=False):
    """Bilan d'un profil adulte -> {"titre", "texte", "categorie", "lien", "action", "chiffres", "memoire"}. Pur.
    commun=True : même bilan pour le sujet commun (personne n'a encore changé d'abonnement)."""
    p = pour_profil(d, pid, admin, sujets)
    est_admin = pid == admin
    L = []
    if p["demandes"]:
        L.append(("%s : %s." % ("Ta demande est arrivée" if len(p["demandes"]) == 1 else "Tes demandes sont arrivées", et(p["demandes"])), 1))
    if p["prevenus"]:
        L.append(("Tu voulais être prévenu : %s, c'est arrivé." % et(p["prevenus"]), 1))
    if p["episodes"]:
        def un(nom, n, eps):
            return "%s (%s)" % (nom, lc._eps_texte({s: [e for s2, e in eps if s2 == s] for s in {s for s, _ in eps}}) if eps and n <= 3 else pluriel(n, "épisode"))
        L.append(("%s : %s." % ("Nouvel épisode" if sum(n for _, n, _ in p["episodes"]) == 1 else "Nouveaux épisodes de tes séries", et([un(*e) for e in p["episodes"]])), 1))
    if p["ce_soir"]:
        L.append(("Ce soir : %s." % " ; ".join(p["ce_soir"][:3]), 2))
    foyer, (nf, ne) = ligne_foyer(d, p)
    if foyer:
        L.append((foyer, 3))
    nouveautes = len(p["demandes"]) + len(p["prevenus"]) + len(p["episodes"])
    n_act, lien, memoire, action = 0, lc.PWA_PUBLIC + "/", None, None
    if est_admin:
        t = datetime.datetime.fromtimestamp(d["fin"])
        la, n_act, lien, memoire, action = partie_admin(d, (t - datetime.timedelta(days=1)).strftime("%Y-%m-%d"), t.strftime("%Y-%m-%d"))
        L += la
    neuf = ("%s pour toi" % pluriel(nouveautes, "nouveauté")) if nouveautes else ("Rien de neuf pour toi" if foyer and (nf or ne) else "Rien de neuf cette nuit")
    suite = pluriel(n_act, "point") + " à regarder" if n_act else "rien à faire"
    L.sort(key=lambda x: x[1] if x[1] else -1)          # l'action passe en tête, juste après la phrase d'ouverture
    while len(L) > MAXI - 1:                            # 10 lignes au plus : la moins importante part d'abord
        L.remove(max(L, key=lambda x: x[1]))
    titre = "Bilan du matin : %s" % ((suite if n_act else neuf[0].lower() + neuf[1:]))
    return {"titre": titre, "texte": "\n".join(["%s, %s." % (neuf, suite)] + [l for l, _ in L]),
            "categorie": "avoir" if n_act else "nuit", "lien": lien, "action": action, "memoire": memoire,
            "chiffres": {"nouveautes": nouveautes, "demandes": len(p["demandes"]) + len(p["prevenus"]), "episodes": sum(n for _, n, _ in p["episodes"]),
                         "foyer_films": nf, "foyer_episodes": ne},
            "prochains": [(q, nom) for q, nom, _, _ in p["prochains"]]}


def composer_semaine(d, pid, bilan, anciens):
    """Bilan de la semaine (dimanche), court : trois chiffres (nouveautés pour toi, épisodes de tes séries, arrivées du foyer) et ce qui est
    attendu la semaine suivante. anciens : chiffres de ce profil dans les bilans des 6 jours précédents (historique). Pur."""
    jours = [bilan["chiffres"]] + [c for c in anciens if c]
    tot = {k: sum(int(c.get(k) or 0) for c in jours) for k in ("nouveautes", "demandes", "episodes", "foyer_films", "foyer_episodes")}
    foyer = " et ".join(x for x in (pluriel(tot["foyer_films"], "film") if tot["foyer_films"] else "", pluriel(tot["foyer_episodes"], "épisode") if tot["foyer_episodes"] else "") if x)
    L = ["Cette semaine : %s pour toi, %s de tes séries, %s pour tout le foyer." % (
        pluriel(tot["nouveautes"], "nouveauté") if tot["nouveautes"] else "aucune nouveauté",
        pluriel(tot["episodes"], "nouvel épisode", "nouveaux épisodes") if tot["episodes"] else "aucun nouvel épisode", foyer or "rien de nouveau")]
    pro = ["%s (%s)" % (nom, jour_fr(q, False)) for q, nom in bilan.get("prochains") or []]
    L.append("Semaine prochaine : %s." % (et(pro, 4) if pro else "rien d'annoncé pour toi"))
    if len(jours) < 7:
        L.append("(Compté sur %s : ce bilan par personne est tout récent.)" % pluriel(len(jours), "jour"))
    return {"titre": "Ta semaine : %s pour toi" % (pluriel(tot["nouveautes"], "nouveauté") if tot["nouveautes"] else "rien de neuf"), "texte": "\n".join(L), "categorie": "nuit",
            "lien": lc.PWA_PUBLIC + "/", "action": None, "chiffres": tot}


def plan_envoi(d, etat, anciens=None, dimanche=None):
    """Liste des bilans à publier : [{"profil", "sujet" (None = sujet commun), "bilan", "sorte": "matin" | "semaine"}].
    Chaque profil adulte qui a un sujet reçoit le sien sur son sujet (abonné ou pas encore) ; le sujet commun garde le bilan de
    l'administrateur tant que celui-ci n'est pas déclaré abonné à son sujet (aucune perte pendant la bascule)."""
    admin = etat.get("admin") or ADMIN_DEFAUT
    sujets = {p["sujet"]: pid for pid, p in etat["profils"].items()}
    dimanche = datetime.datetime.fromtimestamp(d["fin"]).weekday() == 6 if dimanche is None else dimanche
    out = []
    for p in adultes(d, etat):
        b = composer_profil(d, p["id"], admin, sujets)
        # ia-autour-20261225 : UNE publication par adulte. L'administrateur non abonné à son sujet a son bilan sur le sujet commun SEULEMENT
        # (avant : aussi sur son sujet, mot pour mot ; le jour où il s'y abonnait, il l'aurait reçu deux fois). Abonné : sur son sujet seulement.
        if p["id"] == admin and not etat["profils"].get(admin, {}).get("abonne"):
            cibles = [None]
        else:
            cibles = [nuit_calme.sujet_profil(p["id"], etat, meme_non_abonne=True)] if p["id"] in etat["profils"] else []
        for sujet in cibles:
            out.append({"profil": p["id"], "sujet": sujet, "bilan": b, "sorte": "matin"})
            if dimanche:
                out.append({"profil": p["id"], "sujet": sujet, "sorte": "semaine",
                            "bilan": composer_semaine(d, p["id"], b, (anciens or {}).get(p["id"]) or [])})
    return out


# -- jeux figés (essais hors ligne : rejouer une vraie journée sans rien lire)
def figer(d):
    """Faits -> objet JSON (clés et ensembles de l'historique aplatis ; messages réduits à ce que le bilan lit)."""
    x = dict(d)
    if d.get("arr"):
        a = d["arr"]
        x["arr"] = dict(a, episodes=[[k[0], k[1], k[2], sorted(v)] for k, v in a["episodes"].items()],
                        episodes_ameliores=[[k[0], k[1], k[2], sorted(v)] for k, v in a["episodes_ameliores"].items()])
    x["messages"] = None if d.get("messages") is None else [
        {k: (m.get(k)[:600] if k == "message" and m.get(k) else m.get(k)) for k in ("time", "topic", "title", "message", "tags", "sequence_id", "priority", "id")}
        for m in d["messages"]]
    return x


def defiger(x):
    d = dict(x)
    if x.get("arr"):
        a = x["arr"]
        d["arr"] = dict(a, episodes={(k[0], k[1], k[2]): set(k[3]) for k in a["episodes"]},
                        episodes_ameliores={(k[0], k[1], k[2]): set(k[3]) for k in a["episodes_ameliores"]},
                        tmdb={g: {int(k): v for k, v in (a.get("tmdb") or {}).get(g, {}).items()} for g in ("movie", "tv")},
                        numeros={int(k): [tuple(n) for n in v] for k, v in (a.get("numeros") or {}).items()})
    return d


# ------------------------------------------------------------------------------------------------ historique
def historique(b, envoye, maintenant, profils=None):
    os.makedirs(ETAT, mode=0o700, exist_ok=True)
    e = {"quand": int(maintenant), "date": time.strftime("%Y-%m-%d %H:%M", time.localtime(maintenant)), "titre": b["titre"],
         "texte": b["texte"], "categorie": b["categorie"], "envoye": envoye}
    if profils:                          # bilan-profils-20261224 : un bilan par profil (texte, sujet, chiffres du jour pour « Ta semaine »)
        e["profils"] = profils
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
        for q in x.get("profils") or []:
            if q.get("texte") != x["texte"] or q.get("sorte") == "semaine":
                md += ["### %s, %s : %s%s" % (q.get("profil"), "sujet " + q["sujet"] if q.get("sujet") else "sujet commun", q.get("titre"),
                                              "" if q.get("envoye") else " (non envoyé)"), "", q.get("texte") or "", ""]
    open(ETAT + "/historique.md.tmp", "w", encoding="utf-8").write("\n".join(md))
    os.replace(ETAT + "/historique.md.tmp", ETAT + "/historique.md")


def deja_envoye_aujourdhui(maintenant):
    j = time.strftime("%Y-%m-%d", time.localtime(maintenant))
    try:
        return any(json.loads(l).get("envoye") and json.loads(l).get("date", "").startswith(j) and "[essai]" not in json.loads(l).get("titre", "")
                   for l in open(ETAT + "/historique.jsonl", encoding="utf-8"))
    except (OSError, ValueError):
        return False


def anciens_chiffres(maintenant, jours=6):
    """{profil: [chiffres du bilan du matin]} des `jours` jours précédents (un bilan par jour, hors essais), pour « Ta semaine »."""
    out, vus = {}, set()
    try:
        lignes = [json.loads(l) for l in open(ETAT + "/historique.jsonl", encoding="utf-8") if l.strip()]
    except (OSError, ValueError):
        return out
    auj = time.strftime("%Y-%m-%d", time.localtime(maintenant))
    for x in reversed(lignes):
        j = x.get("date", "")[:10]
        if "[essai]" in x.get("titre", "") or not x.get("envoye") or j >= auj or maintenant - x.get("quand", 0) > (jours + 0.5) * 86400:
            continue
        for q in x.get("profils") or []:
            if q.get("sorte") == "matin" and q.get("chiffres") and (j, q.get("profil")) not in vus:
                vus.add((j, q.get("profil")))
                out.setdefault(q["profil"], []).append(q["chiffres"])
    return out


def afficher(b, sujet=None, profil=None):
    if profil:
        print("=== Profil : %s -> %s" % (profil, "sujet " + sujet if sujet else "sujet commun (%s)" % lc.env("NTFY_TOPIC", "media")))
    print("Titre : %s\nCatégorie : %s (priorité %d)\nBouton Ouvrir : %s\n---\n%s\n---" % (
        b["titre"], b["categorie"], 2 if not lc.politique_coupee() else lc.CATEGORIES[b["categorie"]][2], b["lien"], b["texte"]))   # notifs-20261223 : bilan discret (priorité 2)


def main(a):
    if not a or a[0] not in ("--simuler", "--envoyer"):
        print("usage : bilan-matin.py --simuler [--nuit AAAAMMJJ] [--profil ID] [--unique] [--dimanche] [--figer FICHIER | --jeu FICHIER]"
              " | --envoyer [--essai] [--forcer] [--dimanche]", file=sys.stderr)
        return 2
    val = lambda o: a[a.index(o) + 1] if o in a and a.index(o) + 1 < len(a) else None
    nuit = val("--nuit")
    maintenant = time.time()
    if val("--jeu"):                     # journée figée (essais hors ligne) : rien n'est lu sur la station
        d = defiger(json.load(open(val("--jeu"), encoding="utf-8")))
        debut, fin = d["debut"], d["fin"]
    else:
        debut, fin = fenetre(nuit)
        d = collecter(debut, fin, maintenant)
    if val("--figer") and a[0] == "--simuler":
        with open(val("--figer"), "w", encoding="utf-8") as f:
            json.dump(figer(d), f, ensure_ascii=False, indent=1)
    print("Fenêtre : %s -> %s" % (time.strftime("%d/%m %H:%M", time.localtime(debut)), time.strftime("%d/%m %H:%M", time.localtime(fin))))
    if d.get("durees"):
        print("Lecture : %s" % ", ".join("%s %.2f s" % (k, v) for k, v in d["durees"].items()))
    # bilan-profils-20261224 : un bilan par profil adulte ; interrupteur (config/bilan-profils.off), état absent ou --unique : le bilan unique d'avant
    etat = None if "--unique" in a else nuit_calme.profils_notifs()
    if not etat:
        b = composer(d)
        if "--essai" in a:
            b["titre"] = "[essai] " + b["titre"]
        afficher(b)
        if a[0] == "--simuler":
            print("(simulation : rien envoyé, rien écrit ; bilan unique : pas de sujets par profil)")
            return 0
        if "--essai" not in a and "--forcer" not in a and deja_envoye_aujourdhui(maintenant):
            print("bilan déjà envoyé aujourd'hui : rien de plus (--forcer pour renvoyer)")
            return 0
        ok = lc.ntfy(b["titre"], b["texte"], categorie=b["categorie"], ouvrir=b["lien"], regrouper=False)
        historique(b, ok, maintenant)
        print("ntfy :", "envoyé" if ok else "ÉCHEC de l'envoi")
        return 0 if ok else 1
    plan = plan_envoi(d, etat, anciens_chiffres(maintenant), True if "--dimanche" in a else None)
    if val("--profil"):
        plan = [x for x in plan if x["profil"] == val("--profil")]
    for x in plan:
        if "--essai" in a and not x["bilan"]["titre"].startswith("[essai] "):      # le même bilan peut partir sur deux sujets
            x["bilan"]["titre"] = "[essai] " + x["bilan"]["titre"]
        afficher(x["bilan"], x["sujet"], x["profil"])
    if a[0] == "--simuler":
        print("(simulation : rien envoyé, rien écrit)")
        return 0
    if "--essai" not in a and "--forcer" not in a and deja_envoye_aujourdhui(maintenant):
        print("bilan déjà envoyé aujourd'hui : rien de plus (--forcer pour renvoyer)")
        return 0
    admin, faits_, principal = etat.get("admin") or ADMIN_DEFAUT, [], None
    for x in plan:
        b = x["bilan"]
        ok = lc.ntfy(b["titre"], b["texte"], categorie=b["categorie"], ouvrir=b["lien"], regrouper=False, _sujet_tel=x["sujet"])
        print("ntfy (%s, %s, %s) : %s" % (x["profil"], x["sorte"], x["sujet"] or "sujet commun", "envoyé" if ok else "ÉCHEC de l'envoi"))
        faits_.append({"profil": x["profil"], "sujet": x["sujet"], "sorte": x["sorte"], "titre": b["titre"], "texte": b["texte"], "envoye": ok,
                       "chiffres": b.get("chiffres")})
        if x["profil"] == admin and x["sorte"] == "matin" and (principal is None or ok):
            principal = (b, ok)
    if principal is None:                # pas d'administrateur lisible : le premier bilan fait foi
        principal = (plan[0]["bilan"], faits_[0]["envoye"]) if plan else (composer(d), False)
    historique(principal[0], principal[1], maintenant, faits_)
    if "--essai" not in a and principal[0].get("memoire") is not None and principal[1]:
        with open(ETAT + "/points.json.tmp", "w", encoding="utf-8") as f:
            json.dump(principal[0]["memoire"], f, ensure_ascii=False, indent=1)
        os.replace(ETAT + "/points.json.tmp", ETAT + "/points.json")
    return 0 if principal[1] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
