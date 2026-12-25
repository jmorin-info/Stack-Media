#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""preparer-suite.py : prépare la suite de ce qu'on regarde, par les voies existantes et leurs gardes (intelligence-20261224, A-1 mis en service).

Accord de jmorin (« tout automatiser », « ok pour tout », relayé le 24/12 au soir) pour ce qui AJOUTE sans rien remplacer :
  1. épisode suivant d'une série EN COURS (épisode vu depuis moins de 30 jours), déjà diffusé, sans fichier, hors file d'attente
     -> recherche Sonarr d'ÉPISODE (EpisodeSearch), jamais de saison (animé ou non) ;
  2. épisode suivant présent mais sans sous-titres français -> recherche Bazarr de cet épisode (fr, non forcé, non malentendant),
     sauf si media-bazarr-prio l'a cherché depuis moins de 24 h ;
  3. épisode suivant qui est un lien vers le débrideur -> vérifié : la cible existe dans le montage (métadonnées seulement) et la veille des
     liens (liens-veille.py) suit sa saison et la dit « pret » ; sinon c'est dit (la veille relance d'elle-même, rien n'est demandé ici).
Gardes, toutes vérifiées avant CHAQUE demande : rien pendant une lecture (état du journal de visionnage) ; budget des indexeurs
(qualite_lib.budget_requetes, fond : 150/h, 100/h de 17 h à 23 h, coût réel d'une recherche d'épisode, réservation le temps qu'elle tourne) ;
plafond commun de la nuit (plafond_nuit, classe « qualite », la moins prioritaire) ; échelle d'espace (seuils_espace : arrêt « facultatif »
du WD, arrêt du Trident) ; au plus 3 demandes par passage et une par série et par 24 h. Rien n'est supprimé, remplacé ni déplacé : un
épisode qui a déjà un fichier n'est jamais recherché. Chaque demande (et chaque refus de garde) est écrite dans
/var/lib/media-intelligence/preparer-suite.jsonl, relu par le journal des décisions (« pourquoi ? » de la page).
Restent en PROPOSITION (listées, jamais demandées) : tout film, suite de saga comprise, qu'il n'a ni demandé ni mis dans Ma liste, et tout
ce qui remplacerait un fichier.

usage : preparer-suite.py --simuler | --appliquer | --etat | --retour        (minuterie media-preparer-suite : 06:20 et 16:20)
"""
import datetime, json, os, re, sys, time, urllib.error, urllib.parse

sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import intel_commun as C  # noqa: E402

PILE = "/srv/media-stack"
ETAT = os.path.join(C.ETAT, "preparer-suite.json")
JOURNAL = os.path.join(C.ETAT, "preparer-suite.jsonl")
SORTIE = os.path.join(C.SORTIE, "anticiper/preparer.json")
PAR_PASSE, SILENCE_S, EN_COURS_J = 3, 24 * 3600, 30
FILE = "intelligence-suite"
GO_EPISODE = 3                                  # estimation pour le plafond commun (un épisode, quelques Go)
LIB = os.environ.get("INTEL_POOL", "/srv/media/library")
TRIDENT = os.environ.get("INTEL_TRIDENT", "/srv/media/trident")
VISION = os.path.join(C.DATA, "visionnage/etat.json")
LIENS = os.path.join(C.DATA, "liens/etat.json")
BAZARR_PRIO = "/var/lib/media-bazarr-prio/etat.json"


class Voies:
    """Accès aux voies existantes (Sonarr, Bazarr, budget, plafond, seuils). Remplacé par une doublure dans les essais."""

    def __init__(self):
        sys.path.insert(0, PILE + "/scripts/qualite")
        sys.path.insert(0, PILE + "/scripts/trident")
        sys.path.insert(0, PILE + "/scripts")
        import qualite_lib, plafond_nuit, seuils_espace  # noqa: E401
        from api import call
        self.q, self.p, self.s, self.call = qualite_lib, plafond_nuit, seuils_espace, call

    def series(self):
        return self.call("sonarr", "GET", "/series")

    def episodes(self, sid):
        return self.call("sonarr", "GET", "/episode", params={"seriesId": sid})

    def file_attente(self):
        return {r.get("episodeId") for r in (self.call("sonarr", "GET", "/queue", params={"pageSize": 500}) or {}).get("records", [])}

    def cout(self, serie, saison):
        return max(6, self.q.cout_recherche_sonarr(serie, saison=saison, episode=True))

    def budget(self, cout):
        return self.q.budget_requetes(cout, fond=True)

    def reserver(self, cout, motif):
        return self.q.reserver_requetes(cout, motif)

    def chercher_episode(self, eid):
        self.call("sonarr", "POST", "/command", {"name": "EpisodeSearch", "episodeIds": [eid]})

    def plafond(self, appliquer, titre):
        if appliquer:
            return self.p.autoriser(FILE, "episode", go=GO_EPISODE, classe="qualite", titre=titre)   # coherence-20261225 (13) : un épisode, pas une saison
        e, lim = self.p.etat_nuit(), self.p.limites("qualite")
        ok = e["go"] + GO_EPISODE <= lim["go"]
        return ok, "" if ok else "plafond commun de la nuit : %.0f Go sur %.0f (classe qualite)" % (e["go"], lim["go"])

    def noter_plafond(self, titre):
        self.p.noter(FILE, "episode", go=GO_EPISODE, titre=titre, classe="qualite")

    def espace(self, chemin_serie):
        trident = chemin_serie.startswith("/data/trident")
        base = TRIDENT if trident else LIB
        try:
            st = os.statvfs(base)
            libre = st.f_bavail * st.f_frsize / 1e9
        except OSError:
            return False, "espace illisible (%s)" % base
        arret = self.s.trident_arret_go() if trident else self.s.pool_arret_go("qualite")
        ok = libre - GO_EPISODE > arret
        return ok, "%s : %.0f Go libres, arrêt à %.0f Go" % ("Trident" if trident else "WD", libre, arret)

    def bazarr_episode(self, eid):
        d = self.call("bazarr", "GET", "/episodes", params={"episodeid[]": eid}) or {}
        return (d.get("data") or [None])[0]

    def chercher_soustitres(self, sid, eid):
        q = urllib.parse.urlencode({"seriesid": sid, "episodeid": eid, "language": "fr", "forced": "False", "hi": "False"})
        try:
            self.call("bazarr", "PATCH", "/episodes/subtitles?" + q, timeout=120)
        except TimeoutError:
            pass                                      # Bazarr poursuit la recherche en tâche de fond


def lecture_en_cours():
    e = (C.lire_json(VISION, {}) or {}).get("lecture") or {}
    if not e:
        return False, "état de lecture inconnu"
    vieux = C.maintenant() - (e.get("maj") or 0) > 600
    if e.get("en_cours"):
        return True, "lecture en cours" + (" (état de plus de 10 min : prudence)" if vieux else "")
    return False, ""


def date_vu(txt):
    m = re.match(r"(\d\d)/(\d\d)", txt or "")
    if not m:
        return None
    n = datetime.datetime.fromtimestamp(C.maintenant())
    d = datetime.datetime(n.year, int(m.group(2)), int(m.group(1)))
    if d > n + datetime.timedelta(days=1):
        d = d.replace(year=n.year - 1)
    return d.timestamp()


def code(se, ep):
    return "S%02dE%02d" % (se, ep)


def suivant_sonarr(eps, dernier):
    m = re.match(r"S(\d+)E(\d+)", dernier or "")
    if not m:
        return None
    pos = (int(m.group(1)), int(m.group(2)))
    apres = sorted((e for e in eps if e.get("seasonNumber", 0) > 0 and (e["seasonNumber"], e["episodeNumber"]) > pos),
                   key=lambda e: (e["seasonNumber"], e["episodeNumber"]))
    return apres[0] if apres else None


def lien_verifie(serie, ep, liens):
    """(ok, texte) pour un épisode-lien : cible présente (métadonnées) et saison suivie « pret » par la veille des liens."""
    fichier = (ep.get("episodeFile") or {}).get("path") or ""
    hote = fichier.replace("/data/library/", LIB.rstrip("/") + "/", 1)
    if os.path.islink(hote) and not os.path.exists(hote):
        return False, "lien mort (cible absente du montage)"
    dossier = os.path.basename((serie.get("path") or "").rstrip("/"))
    cle = "saison:%s:S%02d" % (dossier, ep["seasonNumber"])
    t = (liens.get("titres") or {}).get(cle)
    if not t:
        return False, "saison pas encore suivie par la veille des liens"
    age = C.maintenant() - (liens.get("maj") or 0)
    if age > 3 * 3600:
        return False, "veille des liens pas passée depuis %d h" % (age // 3600)
    if t.get("etat") not in ("pret", "renouvele"):
        return False, "veille des liens : %s (elle relance d'elle-même)" % t.get("etat")
    return True, "lien vérifié par la veille des liens (%s)" % t.get("etat")


def executer(appliquer, voies=None):
    t = C.maintenant()
    etat = C.lire_json(ETAT, {}) or {}
    demandes = [d for d in etat.get("demandes", []) if t - d.get("quand", 0) < SILENCE_S]
    suite = C.lire_json(os.path.join(C.SORTIE, "anticiper/suite.json"), {}) or {}
    res = {"quand": int(t), "mode": "appliquer" if appliquer else "simuler", "demandes": [], "refus": [], "verifies": [], "a_dire": [],
           "propositions": [], "garde_lecture": None}
    for s in suite.get("sagas") or []:                # films : toujours une proposition
        if not s.get("possede"):
            res["propositions"].append("film « %s » (suite de « %s ») : %s — proposition seulement (film non demandé)" % (
                s.get("suivant"), s.get("vu"), (s.get("disponibilite") or {}).get("texte") or "disponibilité non vérifiée"))
    if t - (suite.get("maj") or 0) > 26 * 3600:
        res["a_dire"].append("suite.json trop ancien : rien préparé")
        return res
    lect, pourquoi = lecture_en_cours()
    if lect:
        res["garde_lecture"] = pourquoi
        return res
    voies = voies or Voies()
    par_tmdb = {s.get("tmdbId"): s for s in voies.series()}
    attente = voies.file_attente()
    liens = C.lire_json(LIENS, {}) or {}
    bprio = (C.lire_json(BAZARR_PRIO, {}) or {}).get("ep") or {}
    faites = 0
    for x in suite.get("series") or []:
        vu = date_vu(x.get("dernier_vu_le"))
        if not vu or t - vu > EN_COURS_J * 86400:
            continue
        serie = par_tmdb.get(x.get("tmdb"))
        if not serie:
            continue
        ep = suivant_sonarr(voies.episodes(serie["id"]), x.get("dernier_vu"))
        if not ep:
            continue
        nom = "%s %s" % (x["titre"], code(ep["seasonNumber"], ep["episodeNumber"]))
        cle = "serie-%s" % x["tmdb"]
        base = {"quand": int(t), "cle": cle, "titre": x["titre"], "episode": code(ep["seasonNumber"], ep["episodeNumber"])}
        deja = any(d["cle"] == cle for d in demandes)
        diffuse = ep.get("airDateUtc") and C.epoch(ep["airDateUtc"]) and C.epoch(ep["airDateUtc"]) < t
        if not ep.get("hasFile"):
            if not diffuse or ep["id"] in attente:
                continue
            if deja:
                res["refus"].append(dict(base, voie="sonarr", raison="déjà demandé depuis moins de 24 h"))
                continue
            if faites >= PAR_PASSE:
                res["refus"].append(dict(base, voie="sonarr", raison="3 demandes par passage atteintes"))
                continue
            cout = voies.cout(serie, ep["seasonNumber"])
            for garde in (lambda: voies.budget(cout), lambda: voies.espace(serie.get("path") or ""), lambda: voies.plafond(appliquer, "%s S%02d" % (x["titre"], ep["seasonNumber"]))):
                ok, detail = garde()
                if not ok:
                    res["refus"].append(dict(base, voie="sonarr", raison=detail))
                    break
            else:
                d = dict(base, voie="sonarr", quoi="recherche de l'épisode %s (Sonarr, épisode seul)" % base["episode"],
                         detail="épisode suivant de %s, diffusé le %s, sans fichier ; budget : %s" % (x["titre"], time.strftime("%d/%m/%Y", time.localtime(C.epoch(ep["airDateUtc"]))), voies.budget(cout)[1]),
                         anime=serie.get("seriesType") == "anime")
                if appliquer:
                    voies.reserver(cout, "preparer-suite " + nom)
                    voies.chercher_episode(ep["id"])
                    voies.noter_plafond("%s S%02d" % (x["titre"], ep["seasonNumber"]))
                    demandes.append(d)
                res["demandes"].append(d)
                faites += 1
            continue
        manques = (x.get("suivant") or {}).get("manques") or []
        if any("sous-titres" in m for m in manques) and (x.get("suivant") or {}).get("episode") == base["episode"]:
            b = bprio.get(str(ep["id"]))
            if deja:
                res["refus"].append(dict(base, voie="bazarr", raison="déjà demandé depuis moins de 24 h"))
            elif b and C.maintenant() - (b.get("t") or 0) < SILENCE_S:
                res["refus"].append(dict(base, voie="bazarr", raison="cherché par media-bazarr-prio le %s (%s)" % (b.get("date"), b.get("res"))))
            elif faites >= PAR_PASSE:
                res["refus"].append(dict(base, voie="bazarr", raison="3 demandes par passage atteintes"))
            else:
                be = voies.bazarr_episode(ep["id"])
                if not be:
                    res["refus"].append(dict(base, voie="bazarr", raison="épisode inconnu de Bazarr"))
                elif any(s.get("code2") == "fr" and not s.get("forced") and s.get("path") for s in be.get("subtitles") or []):
                    res["verifies"].append(dict(base, texte="sous-titres français déjà présents pour Bazarr"))
                else:
                    d = dict(base, voie="bazarr", quoi="recherche des sous-titres français de %s (Bazarr)" % base["episode"],
                             detail="épisode suivant de %s : sous-titres français absents" % x["titre"])
                    if appliquer:
                        voies.chercher_soustitres(serie["id"], ep["id"])
                        demandes.append(d)
                    res["demandes"].append(d)
                    faites += 1
        if (x.get("suivant") or {}).get("lien") and (x.get("suivant") or {}).get("episode") == base["episode"]:
            ok, texte = lien_verifie(serie, ep, liens)
            (res["verifies"] if ok else res["a_dire"]).append(dict(base, texte=texte) if ok else "%s : %s" % (nom, texte))
    if appliquer:
        C.ecrire_json(ETAT, {"demandes": demandes}, indent=1)
        lignes = [dict(d, source="preparer-suite", resultat="demande") for d in res["demandes"]] + \
                 [dict(r, source="preparer-suite", resultat="refus") for r in res["refus"] if "24 h" not in r["raison"]]
        if lignes:
            C.ajouter_jsonl(JOURNAL, lignes)
        C.ecrire_json(SORTIE, res)
    return res


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--etat", "--retour"):
        print("usage : preparer-suite.py --simuler | --appliquer | --etat | --retour", file=sys.stderr)
        return 2
    if a[0] == "--etat":
        print(json.dumps(C.lire_json(ETAT, {}), ensure_ascii=False, indent=1))
        return 0
    if a[0] == "--retour":
        for f in (ETAT, SORTIE):
            if os.path.exists(f):
                os.remove(f)
        print("état retiré (le journal des demandes est gardé : %s)" % JOURNAL)
        return 0
    r = executer(a[0] == "--appliquer")
    pre = "" if a[0] == "--appliquer" else "(simulation) "
    if r["garde_lecture"]:
        print("rien : " + r["garde_lecture"])
    for d in r["demandes"]:
        print(pre + "DEMANDE :", d["titre"], d["episode"], "|", d["quoi"], "|", d["detail"])
    for x in r["refus"]:
        print("refus :", x["titre"], x["episode"], "|", x["voie"], "|", x["raison"])
    for x in r["verifies"]:
        print("vérifié :", x["titre"], x["episode"], "|", x["texte"])
    for x in r["a_dire"]:
        print("à dire :", x)
    for x in r["propositions"]:
        print("PROPOSITION :", x)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
