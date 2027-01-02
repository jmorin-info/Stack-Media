#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""journal-decisions.py : le journal des décisions de la station, en clair, consultable par titre (intelligence-20261224, partie C-8).

Pour chaque remplacement, prise, refus, mise « à choisir », report ou « déjà au mieux », UNE ligne lisible : quoi, pourquoi, quelle règle,
quelle mesure. Il ne décide rien : il RELIT les traces que les files écrivent déjà (lecture seule) et les range par titre.

Sources relues (aucune n'est modifiée) :
  config/qualite/etat.db            remplacements (meilleure version), examens de l'audit (verdict), tentatives d'envoi
  config/qualite/remplacements-langue/journal.jsonl et etat.json      remplacements de langue
  config/qualite/file-remux.json, file-son-animation.json, series-montee.json, repli-series.json, anime-etat.json
  config/qualite/ameliorer.log      tickets (changements d'état seulement, les répétitions sont regroupées)
  config/qualite/rythme-etat.json, plafond-nuit-etat.json             garde d'espace et plafond de nuit (reports)
  config/qualite/mesure-avant-prise/mesures.jsonl                     mesures chez le débrideur avant une prise
  config/demandes/data/qualite/a-choisir.json et decisions/           mises « à choisir » et choix de jmorin
  config/demandes/data/liens/etat.json                                liens AllDebrid (mort, relance, renouvelé, introuvable)
  config/qualite/versions-reelles/page.json                           versions réellement présentes chez les indexeurs
Correspondance des identifiants Radarr / Sonarr vers TMDb : base des repères (data/reperes.db), lecture seule.

Sorties (lues par la page, jamais écrites par elle) : config/demandes/data/intelligence/decisions/
  index.json            {maj, forme, nb_titres, nb_lignes, sources{nom: n|erreur}, titres{cle: {titre, n, derniere{quand, quoi, ligne}, quoi{type: n}}},
                         noms{titre_normalisé: [cle]}}
  titres/<cle>.json     {cle, titre, maj, reponse (« pourquoi » en une phrase), lignes[{quand, quoi, ligne, pourquoi, regle, mesure, source}]}
                        cle = film-<tmdb> | serie-<tmdb> (repli : film-r<radarr> / serie-s<sonarr> si le TMDb est inconnu)
  recent.json           les 200 dernières décisions, toutes sources, du plus récent au plus ancien
  nuits/<date>.json     une nuit (12:00 -> 12:00), 30 gardées : décisions avec leur « pourquoi », mesures à part, résumé en phrases (journal_nuit.py)

usage : journal-decisions.py --simuler | --appliquer | --retour | --pourquoi "titre"
"""
import collections, glob, json, os, re, shutil, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intel_commun as C  # noqa: E402

Q = os.path.join(C.RACINE, "config/qualite")
DOSSIER = os.path.join(C.SORTIE, "decisions")
QUOI = {"remplace": "Remplacé", "prise": "Pris", "refus": "Refusé", "a_choisir": "À choisir", "report": "Reporté",
        "au_mieux": "Déjà au meilleur niveau connu", "introuvable": "Introuvable", "attente": "En attente", "choix": "Choix de jmorin",
        "mesure": "Mesuré", "lien": "Lien", "existe_mieux": "Mieux existe", "prepare": "Suite préparée", "sous_titres": "Sous-titres trouvés", "sur_disque": "Gardé sur le disque"}
L = []          # lignes : dict(cle, titre, quand, quoi, ligne, pourquoi, regle, mesure, source)
SRC = {}


def ajouter(cle, titre, quand, quoi, pourquoi="", regle="", mesure="", source=""):
    if not cle or not quand:
        return
    t = "%s %s" % (C.jour_fr(quand, True), QUOI.get(quoi, quoi))
    corps = " ; ".join(x for x in (pourquoi, ("règle : " + regle) if regle else "", ("mesure : " + mesure) if mesure else "") if x)
    L.append({"cle": cle, "titre": titre or "?", "quand": int(quand), "quoi": quoi, "ligne": "%s : %s" % (t, corps) if corps else t,
              "pourquoi": pourquoi, "regle": regle, "mesure": mesure, "source": source})


# ------------------------------------------------------------------------------------------------ identifiants
class Ids:
    def __init__(self):
        self.radarr, self.sonarr, self.noms = {}, {}, {}
        try:
            c = C.sqlite_ro(os.path.join(C.DATA, "reperes.db"))
            for r in c.execute("select genre, radarr, sonarr_serie, tmdb, titre, serie from r where tmdb is not null"):
                if r["genre"] == "film" and r["radarr"]:
                    self.radarr[int(r["radarr"])] = (int(r["tmdb"]), r["titre"])
                elif r["genre"] == "ep" and r["sonarr_serie"]:
                    self.sonarr[int(r["sonarr_serie"])] = (int(r["tmdb"]), r["serie"])
            c.close()
        except Exception:
            pass

    def film(self, radarr=None, tmdb=None):
        if tmdb:
            return "film-%d" % int(tmdb)
        if radarr and int(radarr) in self.radarr:
            return "film-%d" % self.radarr[int(radarr)][0]
        return "film-r%d" % int(radarr) if radarr else None

    def serie(self, sonarr=None, tmdb=None):
        if tmdb:
            return "serie-%d" % int(tmdb)
        if sonarr and int(sonarr) in self.sonarr:
            return "serie-%d" % self.sonarr[int(sonarr)][0]
        return "serie-s%d" % int(sonarr) if sonarr else None


def _chemin_court(ch):
    m = re.search(r"\[([^\]]+)\]\[([^\]]+)\]", os.path.basename(ch or ""))
    return "%s %s" % (m.group(1), m.group(2)) if m else os.path.basename(ch or "")[:60]


# ------------------------------------------------------------------------------------------------ sources
def src_etat_db(I):
    c = C.sqlite_ro(os.path.join(Q, "etat.db"))
    n = 0
    for r in c.execute("select * from remplacements"):
        cle = I.film(radarr=r["film_id"])
        q = C.epoch(r["fin"] or r["date"])
        mes = []
        if r["detail"]:
            mes.append(r["detail"])
        if r["nouveau_dv"] and r["nouveau_dv"] != "aucun":
            mes.append("Dolby Vision lu : %s" % r["nouveau_dv"])
        ajouter(cle, r["titre"], q, "remplace",
                "%s → %s (%s)" % (_chemin_court(r["ancien_chemin"]), r["release"], r["indexeur"] or "?"),
                "meilleure version : palier %s → %s" % (r["ancien_rang"], r["release_rang"]), " ; ".join(mes), "etat.db/remplacements")
        n += 1
    sens = {"a jour": ("au_mieux", "aucune version meilleure trouvée chez les indexeurs"),
            "aucune meilleure en cache": ("report", "une meilleure version existe mais n'est pas dans le cache du débrideur"),
            "gain de langue": ("attente", "une version meilleure pour la langue existe, confiée à la file des langues"),
            "meilleure": ("attente", "une version meilleure existe, en file")}
    for r in c.execute("select * from audit"):
        try:
            m = json.loads(r["meilleur"] or "{}")
        except ValueError:
            m = {}
        quoi, txt = sens.get(r["verdict"], ("attente", r["verdict"] or ""))
        if m.get("titre") and quoi != "au_mieux":
            txt += " : %s (palier %s, motif %s)" % (m["titre"], m.get("tier"), m.get("motif"))
        ajouter(I.film(radarr=r["film_id"]), None, C.epoch(r["derniere_recherche"]), quoi, txt,
                "audit de qualité (palier actuel %s)" % r["rang_actuel"], "", "etat.db/audit")
        n += 1
    for r in c.execute("select * from tentatives"):
        res = r["resultat"] or ""
        quoi = "refus" if res.startswith("refus") else "prise"
        ajouter(I.film(radarr=r["film_id"]) if not res.startswith(("serie", "refus S")) else I.serie(sonarr=r["film_id"]), None, C.epoch(r["date"]),
                quoi, "envoi au débrideur : %s" % res, "", "", "etat.db/tentatives")
        n += 1
    c.close()
    return n


def src_langue(I):
    n = 0
    for x in C.lire_jsonl(os.path.join(Q, "remplacements-langue/journal.jsonl")):
        av, ap = x.get("avant") or {}, x.get("apres") or {}
        cle = I.film(tmdb=x.get("tmdb")) if x.get("genre") == "movie" else I.serie(tmdb=x.get("tmdb"))
        ajouter(cle, x.get("titre"), C.epoch(x.get("date")), "remplace",
                "%s %s (%s) → %s (%s, %s)" % (av.get("qualite", "?"), "", "+".join(av.get("langues") or []) or "?",
                                              ap.get("release") or ap.get("qualite", "?"), "+".join(ap.get("langues") or []) or "?", ap.get("indexeur") or "?"),
                "langue de la maison (vague %s)" % x.get("vague"), "", "remplacements-langue/journal")
        n += 1
    et = C.lire_json(os.path.join(Q, "remplacements-langue/etat.json"), {}) or {}
    for k, v in (et.get("titres") or {}).items():
        if v.get("statut") == "fait":
            continue            # déjà dans le journal
        g, _, i = k.partition(":")
        cle = I.film(radarr=i) if g == "film" else I.serie(sonarr=i.split(":")[0])
        ajouter(cle, None, v.get("quand"), "report" if v.get("statut") != "a_part" else "a_choisir", v.get("message") or v.get("statut"),
                "langue de la maison", "", "remplacements-langue/etat")
        n += 1
    return n


def src_file_remux(I):
    n = 0
    f = C.lire_json(os.path.join(Q, "file-remux.json"), {}) or {}
    for x in f.get("films") or []:
        etat = x.get("etat")
        if etat == "attente" and not x.get("dernier_examen"):
            q = C.epoch(x.get("ajoute"))
            ajouter(I.film(radarr=x.get("id")), x.get("titre"), q, "attente", "en file (motif %s, priorité %s)" % (x.get("motif"), x.get("prio")),
                    "file des remux", "", "file-remux.json")
        else:
            q = x.get("dernier_examen") or C.epoch(x.get("ajoute"))
            quoi = {"aucune": "report", "envoye": "prise", "attente": "attente", "langue-nuit": "attente"}.get(etat, "attente")
            ajouter(I.film(radarr=x.get("id")), x.get("titre"), q, quoi, x.get("message") or "examiné : %s" % etat,
                    "file des remux (motif %s, priorité %s)" % (x.get("motif"), x.get("prio")), "", "file-remux.json")
        n += 1
    return n


def src_son_animation(I):
    n = 0
    f = C.lire_json(os.path.join(Q, "file-son-animation.json"), {}) or {}
    q0 = C.epoch(f.get("cree"))
    for x in f.get("films") or []:
        txt = "son servi en VF : %s (rang %s) ; meilleur son de la VO : %s (rang %s)" % (x.get("vf"), x.get("servi_rang"), x.get("vo_piste"), x.get("meilleure_rang"))
        ajouter(I.film(tmdb=x.get("tmdb"), radarr=x.get("id")), x.get("titre"), q0, "attente" if x.get("groupe") == "a-chercher" else "au_mieux",
                txt + ((" ; " + x["motif"]) if x.get("motif") else ""), "son des films d'animation (groupe %s)" % x.get("groupe"), "", "file-son-animation.json")
        n += 1
    return n


def src_series(I):
    n = 0
    sm = C.lire_json(os.path.join(Q, "series-montee.json"), {}) or {}
    for x in sm.get("series") or []:
        t = x.get("ticket") or {}
        if not t:
            continue
        quoi = {"envoye": "prise", "aucune": "report", "termine": "prise"}.get(t.get("etat"), "attente")
        ajouter(I.serie(sonarr=x.get("id")), x.get("titre"), t.get("debut"), quoi, t.get("message") or t.get("etat"),
                "montée des séries (%d épisodes en SD)" % (x.get("n_sd") or 0), "", "series-montee.json")
        n += 1
    for x in (sm.get("recentes") or {}).values():
        t = x.get("ticket") or {}
        ajouter(I.serie(sonarr=t.get("id")), x.get("titre"), t.get("debut"), "prise" if x.get("etat") == "envoye" else "attente",
                x.get("message"), "saison récente", "", "series-montee.json")
        n += 1
    rs = C.lire_json(os.path.join(Q, "repli-series.json"), {}) or {}
    for x in (rs.get("episodes") or {}).values():
        p = x.get("pris") or {}
        if p:
            ajouter(I.serie(sonarr=x.get("sid")), x.get("serie"), C.epoch(p.get("date")), "prise",
                    "S%02dE%02d : %s (%s)" % (int(x.get("s") or 0), int(x.get("e") or 0), p.get("release"), p.get("qualite")),
                    "repli d'épisode (niveau %s)" % p.get("niveau"), "", "repli-series.json")
            n += 1
    an = C.lire_json(os.path.join(Q, "anime-etat.json"), {}) or {}
    for sid, x in (an.get("series") or {}).items():
        ajouter(I.serie(sonarr=sid), x.get("titre"), C.epoch(x.get("dernier")), {"aucune": "au_mieux", "envoye": "prise"}.get(x.get("etat"), "attente"),
                x.get("message"), "animés (nom anglais, Nyaa)", "", "anime-etat.json")
        n += 1
    return n


TICKET = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) ticket (tv|movie|film):(\d+) « (.+?) » : (\S+) -> (\S+) : (.*)$")


def src_ameliorer(I):
    n, vus = 0, {}
    try:
        lignes = open(os.path.join(Q, "ameliorer.log"), encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return 0
    for l in lignes:
        m = TICKET.match(l)
        if not m:
            continue
        d, g, i, titre, a, b, msg = m.groups()
        k = (g, i)
        if vus.get(k) == (b, msg):
            continue            # répétition (« envoye -> envoye » toutes les 3 minutes) : une seule ligne
        vus[k] = (b, msg)
        cle = I.serie(sonarr=i) if g == "tv" else I.film(radarr=i)
        quoi = {"envoye": "prise", "aucune": "report", "refus": "refus", "fait": "remplace", "termine": "remplace"}.get(b, "attente")
        ajouter(cle, titre, C.epoch(d), quoi, msg, "demande « meilleure qualité » (ticket %s → %s)" % (a, b), "", "ameliorer.log")
        n += 1
    return n


def src_gardes(I):
    n = 0
    ry = C.lire_json(os.path.join(Q, "rythme-etat.json"), {}) or {}
    bl = ry.get("dernier_blocage") or ({"quand": ry.get("quand"), "bloque": ry.get("bloque"), "appelant": ry.get("appelant"),
                                         "libre_go": ry.get("libre_go"), "seuil_go": ry.get("seuil_go")} if ry.get("bloque") else None)
    if bl and bl.get("quand"):
        ajouter("station-espace", "Garde d'espace", bl["quand"], "report", "%s arrêté : %s Go libres pour un seuil de %s Go" % (bl.get("appelant"), bl.get("libre_go"), bl.get("seuil_go")),
                "échelle d'espace (config/seuils-espace.json)", "", "rythme-etat.json")
        n += 1
    pn = C.lire_json(os.path.join(Q, "plafond-nuit-etat.json"), {}) or {}
    for r in pn.get("refus") or []:
        ajouter("station-plafond", "Plafond de nuit", r.get("quand"), "report", "%s (%s) : %s" % (r.get("file"), r.get("genre"), r.get("raison")),
                "plafond commun de la nuit (config/plafond-nuit.json)", "", "plafond-nuit-etat.json")
        n += 1
    return n


def src_mesures(I):
    n = 0
    for x in C.lire_jsonl(os.path.join(Q, "mesure-avant-prise/mesures.jsonl"), 500):
        m = x.get("mesure") or {}
        pistes = ", ".join((p.get("titre") or p.get("codec") or "")[:40] for p in (m.get("pistes") or [])[:3])
        dv = m.get("dv") or m.get("dovi") or ""
        ajouter(I.film(tmdb=x.get("tmdb")), None, C.epoch(x.get("date")), "mesure",
                "version lue chez le débrideur avant la prise", "mesure avant prise (c5)",
                "%sx%s, %s s%s ; %s" % (m.get("w"), m.get("h"), m.get("duree"), (", DV " + str(dv)) if dv else "", pistes), "mesure-avant-prise")
        n += 1
    return n


def src_a_choisir(I):
    n = 0
    a = C.lire_json(os.path.join(C.DATA, "qualite/a-choisir.json"), {}) or {}
    q0 = C.epoch(a.get("genere"))
    for x in a.get("films") or []:
        ajouter(I.film(tmdb=x.get("tmdb")), x.get("titre"), q0, "a_choisir",
                "%s contre %s. %s %s" % ((x.get("possede") or {}).get("texte"), (x.get("candidate") or {}).get("texte"), x.get("gagne") or "", x.get("perd") or ""),
                "protections de l'audit d'expert : jamais automatique quand on perd quelque chose", x.get("raison") or "", "a-choisir.json")
        n += 1
    for f in glob.glob(os.path.join(C.DATA, "qualite/decisions/*.json")):
        d = C.lire_json(f, {}) or {}
        if d.get("tmdb"):
            ajouter(I.film(tmdb=d["tmdb"]), None, d.get("quand") or os.path.getmtime(f), "choix",
                    {"prendre": "jmorin a choisi de prendre l'autre version", "garder": "jmorin a choisi de garder sa version"}.get(d.get("decision"), str(d.get("decision"))),
                    "choix dans la page (profil %s)" % d.get("profil"), "", "qualite/decisions")
            n += 1
    return n


def src_liens(I):
    n = 0
    l = C.lire_json(os.path.join(C.DATA, "liens/etat.json"), {}) or {}
    T = l.get("titres") or {}
    for h in l.get("historique") or []:
        x = T.get(h.get("cle")) or {}
        cle = I.film(radarr=x.get("radarr_id"), tmdb=x.get("tmdb")) if x.get("type") == "film" else I.serie(sonarr=x.get("sonarr_id"), tmdb=x.get("tmdb"))
        ajouter(cle, h.get("titre"), h.get("quand"), "introuvable" if h.get("quoi") == "introuvable" else ("prise" if h.get("quoi") in ("relance", "renouvele") else "lien"),
                "lien AllDebrid %s : %s" % ({"mort": "mort", "relance": "relancé", "renouvele": "renouvelé", "introuvable": "sans remplaçant"}.get(h.get("quoi"), h.get("quoi")), h.get("message") or ""),
                "veille des liens (deux passages avant de déclarer mort ; jamais une version moindre)", "", "liens/etat.json")
        n += 1
    return n


def src_versions_reelles(I):
    n = 0
    p = C.lire_json(os.path.join(Q, "versions-reelles/page.json"), {}) or {}
    for tmdb, x in (p.get("films") or {}).items():
        m = x.get("meilleure") or {}
        if x.get("possede") is False:          # series-nouveautes-20261225 (C3) : un film sans fichier n'a pas de « ta version »
            at = x.get("attente") or {}
            ajouter(I.film(tmdb=tmdb), None, C.epoch(x.get("releve")), "attente",
                    (x.get("situation") or ("Pas encore de version acceptable" if not m else "Une version acceptable existe")) + (" : " + at["phrase"] if at.get("phrase") else ""),
                    "relevé des versions réelles (film demandé, pas encore chez toi)", "", "versions-reelles/page.json")
        elif x.get("mieux_que_possede"):
            ajouter(I.film(tmdb=tmdb), None, C.epoch(x.get("releve")), "existe_mieux", "meilleure version réellement présente : %s" % m.get("texte"),
                    "relevé des versions réelles (pas le calendrier)", "chez %s" % C.et(x.get("mieux_ou") or []), "versions-reelles/page.json")
        else:
            ajouter(I.film(tmdb=tmdb), None, C.epoch(x.get("releve")), "au_mieux", ("Déjà au meilleur niveau connu (meilleure vue : %s)" % m["texte"]) if m.get("texte") else "rien de mieux trouvé pour l'instant",
                    "relevé des versions réelles", "", "versions-reelles/page.json")
        n += 1
    return n


def src_preparer(I):
    """Demandes de preparer-suite.py (épisode suivant, sous-titres de l'épisode suivant) et refus de ses gardes."""
    n = 0
    for d in C.lire_jsonl(os.path.join(C.ETAT, "preparer-suite.jsonl"), 3000):
        if d.get("resultat") == "demande_jmorin":         # demande de jmorin passée par la voie normale de la page (accord explicite)
            ajouter(d.get("cle"), d.get("titre"), d.get("quand"), "prise", d.get("quoi", ""), "demande de jmorin (voie normale de la page, profil parent)",
                    d.get("detail", ""), "preparer-suite")
        elif d.get("resultat") == "demande":
            ajouter(d.get("cle"), d.get("titre"), d.get("quand"), "prepare", d.get("quoi", ""), "suite de ce qu'on regarde (accord de jmorin, 24/12)",
                    d.get("detail", ""), "preparer-suite")
        else:
            ajouter(d.get("cle"), d.get("titre"), d.get("quand"), "report", "%s %s non demandé : %s" % (d.get("voie"), d.get("episode"), d.get("raison")),
                    "gardes de la préparation (budget, plafond, espace, 3 par passage)", "", "preparer-suite")
        n += 1
    return n


def src_saison_suivante(I):
    """Demandes, refus et annulations de saison_suivante.py (saison suivante d'une série suivie, demandée seule sous plafond)."""
    n = 0
    for d in C.lire_jsonl(os.path.join(C.ETAT, "saison-suivante.jsonl"), 2000):
        quoi = {"demande": "prise", "refus": "report", "annule": "choix"}.get(d.get("resultat"))
        if quoi:
            ajouter(d.get("cle"), d.get("titre"), d.get("quand"), quoi, d.get("pourquoi") or "",
                    "saison suivante d'une série suivie (accord de jmorin, 25/12 ; 1 par nuit, 3 par semaine, plafond commun)", "", "saison-suivante")
            n += 1
    return n


def src_dites(I):
    """Décisions DITES par leur source (journal_ecrire.decision) : effet, raison et pourquoi écrits, rien à deviner."""
    import journal_ecrire
    quoi = {"ameliore": "remplace", "demande": "prise", "laisse": "refus", "a_toi": "a_choisir", "choix": "choix", "sous_titres": "prepare",
            "sous_titres_trouves": "sous_titres", "sur_disque": "sur_disque"}
    n = 0
    for d in journal_ecrire.lire():
        avant = len(L)
        g = re.fullmatch(r"(film-r|serie-s)(\d+)", d["cle"])         # clé de repli (numéro Radarr / Sonarr) : même titre que la décision devinée
        cle = d["cle"] if not g else I.film(radarr=g.group(2)) if g.group(1) == "film-r" else I.serie(sonarr=g.group(2))
        ajouter(cle, d.get("titre"), d.get("quand"), quoi[d["effet"]], d.get("pourquoi") or "", d.get("detail") or "",
                ("%s Go" % d["go"]) if d.get("go") else "", d.get("source") or "dites")
        if len(L) > avant:
            L[-1]["dit"] = {k: d[k] for k in ("effet", "raison", "pourquoi", "raison_dite", "go", "classe", "disque", "saison", "episode", "langue") if k in d}
            n += 1
    return n


SOURCES = [("dites", src_dites), ("saison suivante", src_saison_suivante), ("préparation de la suite", src_preparer), ("qualité (etat.db)", src_etat_db), ("langue", src_langue), ("file des remux", src_file_remux), ("son d'animation", src_son_animation),
           ("séries", src_series), ("tickets", src_ameliorer), ("gardes", src_gardes), ("mesures", src_mesures), ("à choisir", src_a_choisir),
           ("liens", src_liens), ("versions réelles", src_versions_reelles)]


# ------------------------------------------------------------------------------------------------ « pourquoi » en une phrase
def reponse(lignes):
    """Phrase qui répond à « pourquoi ce titre est-il (ou n'est-il pas) remplacé ? » à partir de la dernière décision qui compte."""
    if not lignes:
        return None
    ordre = ["choix", "remplace", "a_choisir", "prise", "introuvable", "refus", "report", "existe_mieux", "au_mieux", "attente", "mesure", "lien", "prepare"]
    der = lignes[0]
    for q in ordre:
        x = next((l for l in lignes if l["quoi"] == q and l["quand"] >= der["quand"] - 3 * 86400), None)
        if x:
            debut = {"choix": "Tu as tranché", "remplace": "Remplacé", "a_choisir": "Pas remplacé d'office : c'est à toi de choisir",
                     "prise": "Une nouvelle version a été demandée", "introuvable": "Aucun remplaçant trouvé", "refus": "La prise a été refusée",
                     "report": "Reporté", "existe_mieux": "Une meilleure version existe", "au_mieux": "Pas remplacé : ta version est au meilleur niveau connu",
                     "attente": "En attente dans une file", "mesure": "Version mesurée", "lien": "Lien suivi",
                     "prepare": "Suite préparée (épisode suivant de ce que tu regardes)"}[q]
            return "%s le %s : %s." % (debut, C.jour_fr(x["quand"]), (x["pourquoi"] or x["regle"]).rstrip("."))
    return None


def calculer():
    del L[:]
    SRC.clear()
    I = Ids()
    for nom, f in SOURCES:
        try:
            SRC[nom] = f(I)
        except Exception as e:
            SRC[nom] = "erreur %s" % type(e).__name__
    noms = {}
    for l in L:                     # titre manquant : celui d'une autre ligne du même titre, sinon les repères
        if l["titre"] and l["titre"] != "?":
            noms.setdefault(l["cle"], l["titre"])
    for k, (tm, t) in I.radarr.items():
        noms.setdefault("film-%d" % tm, t)
    for k, (tm, t) in I.sonarr.items():
        noms.setdefault("serie-%d" % tm, t)
    par = collections.defaultdict(list)
    for l in L:
        l["titre"] = noms.get(l["cle"], l["titre"])
        par[l["cle"]].append(l)
    titres = {}
    for cle, ls in par.items():
        ls.sort(key=lambda x: -x["quand"])
        titres[cle] = {"titre": ls[0]["titre"], "n": len(ls), "derniere": {k: ls[0][k] for k in ("quand", "quoi", "ligne")},
                       "quoi": dict(collections.Counter(x["quoi"] for x in ls)), "reponse": reponse(ls), "lignes": ls}
    return titres


def ecrire(titres):
    t = int(C.maintenant())
    os.makedirs(os.path.join(DOSSIER, "titres"), exist_ok=True)
    index = {"maj": t, "forme": "titres{cle: {titre, n, derniere{quand, quoi, ligne}, quoi{type: n}, reponse}} ; détail : titres/<cle>.json",
             "nb_titres": len(titres), "nb_lignes": len(L), "sources": SRC, "types": QUOI, "titres": {}, "noms": {}}
    garder = set()
    for cle, x in titres.items():
        index["titres"][cle] = {k: x[k] for k in ("titre", "n", "derniere", "quoi", "reponse")}
        index["noms"].setdefault(C.norm(x["titre"]), []).append(cle)
        f = os.path.join(DOSSIER, "titres", cle + ".json")
        garder.add(os.path.basename(f))
        lignes = [{k: l[k] for k in ("quand", "quoi", "ligne", "pourquoi", "regle", "mesure", "source")} for l in x["lignes"][:300]]
        nouveau = {"cle": cle, "titre": x["titre"], "reponse": x["reponse"], "lignes": lignes}
        anc = C.lire_json(f, {}) or {}
        anc.pop("maj", None)
        if anc != nouveau:                       # n'écrit que ce qui change (moins d'écritures sur le SSD)
            nouveau["maj"] = t
            C.ecrire_json(f, dict(nouveau, maj=t), indent=None)
    for f in glob.glob(os.path.join(DOSSIER, "titres", "*.json")):
        if os.path.basename(f) not in garder:
            os.remove(f)                          # nos propres fichiers seulement (titre disparu de toutes les sources)
    C.ecrire_json(os.path.join(DOSSIER, "index.json"), index, indent=None)
    rec = sorted(L, key=lambda x: -x["quand"])[:200]
    C.ecrire_json(os.path.join(DOSSIER, "recent.json"), {"maj": t, "lignes": [{k: l[k] for k in ("cle", "titre", "quand", "quoi", "ligne")} for l in rec]}, indent=None)
    try:                                           # ia-autour-20261225 : journal par nuit, 30 jours (decisions/nuits/), avec le « pourquoi » en clair
        import journal_nuit
        liste = C.lire_json(os.path.join(C.DATA, "qualite/a-choisir.json"), None)
        lisible = isinstance(liste, dict) and isinstance(liste.get("films"), list)
        encore = {l["cle"] for l in L if l.get("source") == journal_nuit.SOURCE_CHOIX} if lisible else None
        nuits = journal_nuit.mettre_a_jour(L, DOSSIER, t, a_choisir=encore)
        print("nuits : %d ; dernière : %s" % (len(nuits), nuits[max(nuits)] if nuits else "—"))
    except Exception as e:
        print("journal par nuit non écrit : %s" % type(e).__name__, file=sys.stderr)


def pourquoi(texte):
    idx = C.lire_json(os.path.join(DOSSIER, "index.json"), None)
    titres = idx["titres"] if idx else {k: v for k, v in calculer().items()}
    n = C.norm(texte)
    trouves = [(k, v) for k, v in titres.items() if n and n in C.norm(v["titre"])]
    if not trouves:
        print("aucune décision connue pour « %s »" % texte)
        return 1
    for k, v in trouves[:5]:
        print("%s (%s) : %s" % (v["titre"], k, v.get("reponse") or "—"))
        det = C.lire_json(os.path.join(DOSSIER, "titres", k + ".json"), None) if idx else {"lignes": v["lignes"]}
        for l in (det or {}).get("lignes", [])[:8]:
            print("   ", l["ligne"][:220])
    return 0


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour", "--pourquoi"):
        print("usage : journal-decisions.py --simuler | --appliquer | --retour | --pourquoi \"titre\"", file=sys.stderr)
        return 2
    if a[0] == "--pourquoi":
        return pourquoi(" ".join(a[1:]))
    if a[0] == "--retour":
        dest = "/var/lib/autre-service/sauvegardes/intelligence-20261224/retour/decisions-%s" % time.strftime("%Y%m%d-%H%M%S")
        if os.path.isdir(DOSSIER):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(DOSSIER, dest)
            print("mis de côté dans", dest)
        return 0
    titres = calculer()
    print("%d décisions pour %d titres ; sources : %s" % (len(L), len(titres), ", ".join("%s %s" % kv for kv in SRC.items())))
    print("types :", dict(collections.Counter(l["quoi"] for l in L)))
    if a[0] == "--appliquer":
        ecrire(titres)
        print("écrit :", DOSSIER)
    else:
        for l in sorted(L, key=lambda x: -x["quand"])[:8]:
            print("  ", l["titre"], "|", l["ligne"][:170])
        print("(simulation : rien écrit)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
