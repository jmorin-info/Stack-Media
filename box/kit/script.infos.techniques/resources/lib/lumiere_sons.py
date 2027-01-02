# -*- coding: utf-8 -*-
"""« Lumière du film » (Dolby Vision) et « Sons dans la pièce » (Atmos) calculés la nuit par la station (atmos-tv-20270102).
LECTURE SEULE : deux routes de la station (GET /api/tv/lumiere-atmos une fois par film, GET /api/tv/atmos une fois par tranche de 30 s), même
jeton que la fiche qualité. Rien n'est calculé sur la box. Film pas encore calculé, profil Enfants, station muette : rien n'est affiché
(texte vide, et la page « Lumière et sons » n'est pas proposée). Les textes sont faits ici, purs et essayés hors Kodi."""
import json
import time
import urllib.parse
import urllib.request

DELAI = 3
REESSAI_S = 30


def nits(v):
    return "%s nits" % format(int(v), ",").replace(",", " ") if isinstance(v, (int, float)) else "inconnu"


def duree(t):
    t = int(max(0, t))
    return "%d h %02d" % (t // 3600, t % 3600 // 60)


def courante(serie, debut, pas, t):
    """Valeur de la série au temps t (secondes du film), ou None."""
    try:
        i = int((t - debut) // pas)
        return serie[i] if 0 <= i < len(serie) else None
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def texte_lumiere(r, profil_dv, t):
    """r = réponse « lumiere » de la station ; profil_dv = texte du profil lu dans la base qualité (ou '')."""
    if not r:
        return ""
    l = ["Dolby Vision : " + profil_dv if profil_dv else "Dolby Vision : profil non lu",
         "Pointe du film : " + nits(r.get("pointe_max")), "Moyenne du film : " + nits(r.get("moyenne_film"))]
    if r.get("plus_claire"):
        l.append("Moment le plus clair : %s (%s)" % (duree(r["plus_claire"]["t"]), nits(r["plus_claire"]["pointe"])))
    p = courante(r.get("pointe") or [], r.get("debut_s") or 0, r.get("pas_s") or 10, t)
    m = courante(r.get("moyenne") or [], r.get("debut_s") or 0, r.get("pas_s") or 10, t)
    l.append("Maintenant : pointe %s, moyenne %s" % (nits(p), nits(m)) if p is not None or m is not None else "Maintenant : pas de mesure ici")
    if r.get("parts"):
        l.append("")
        l.append("Par huitième du film (moyenne, pointe) :")
        for k, q in enumerate(r["parts"], 1):
            l.append("%d/8  dès %s : %s, %s" % (k, duree(q["t"]), nits(q["moyenne"]), nits(q["pointe"])))
    return "\n".join(l)


def texte_sons(a, sec):
    """a = réponse « atmos » (objets, duree_s) ; sec = [actifs, hauts, gauche, droite, écran, fond] de la seconde courante ou None."""
    if not a:
        return ""
    l = ["Objets sonores : jusqu'à %d à la fois" % a["objets"]]
    if sec and len(sec) == 6:
        act, haut, g, d, e, f = sec
        l.append("Maintenant : %d objet%s actif%s" % (act, "s" if act > 1 else "", "s" if act > 1 else ""))
        l.append("  en hauteur : %d" % haut)
        l.append("  à gauche : %d · à droite : %d" % (g, d))
        l.append("  vers l'écran : %d · vers le fond : %d" % (e, f))
    else:
        l.append("Maintenant : pas de mesure ici")
    return "\n".join(l)


class LumiereSons:
    """Un par ouverture du panneau. Le rafraîchissement appelle maj(...) à chaque passe ; les routes ne sont interrogées qu'au besoin."""

    def __init__(self, station):
        self.station = station          # fonction () -> (url, jeton) ; ("", "") si non réglée
        self.cle = None
        self.r = None                   # réponse lumiere-atmos, ou None
        self.tranche = None             # (t0, par_seconde)
        self.echec = 0.0

    def _get(self, chemin, q):
        url, jeton = self.station()
        if not (url and jeton):
            return None
        req = urllib.request.Request(url + chemin + "?" + urllib.parse.urlencode(q), headers={"Authorization": "Bearer " + jeton})
        try:
            with urllib.request.urlopen(req, timeout=DELAI) as rep:
                d = json.loads(rep.read().decode("utf-8", "replace") or "{}")
            return d if isinstance(d, dict) else None
        except Exception:
            return None

    def maj(self, tmdb, enfants, profil_dv, t):
        """-> {"lumiere": texte, "sons": texte, "dispo": "1"|""}. Vide tant que rien n'est calculé pour ce film."""
        vide = {"lumiere": "", "sons": "", "dispo": ""}
        if enfants or not tmdb:
            return vide
        if self.cle != tmdb:
            self.cle, self.r, self.tranche, self.echec = tmdb, None, None, 0.0
        if self.r is None and time.time() - self.echec >= REESSAI_S:
            d = self._get("/api/tv/lumiere-atmos", {"tmdb": tmdb})
            if d and (d.get("lumiere") or d.get("atmos")):
                self.r = d
            else:
                self.echec = time.time()      # 404 (pas calculé) ou station muette : on ne redemande pas avant 30 s
        if not self.r:
            return vide
        sec = None
        if self.r.get("atmos"):
            ti = int(t)
            if not self.tranche or not (self.tranche[0] <= ti < self.tranche[0] + len(self.tranche[1])):
                d = self._get("/api/tv/atmos", {"tmdb": tmdb, "t": ti})
                self.tranche = (int(d["t0"]), d["par_seconde"]) if d and isinstance(d.get("par_seconde"), list) and "t0" in d else None
            if self.tranche and self.tranche[0] <= ti < self.tranche[0] + len(self.tranche[1]):
                sec = self.tranche[1][ti - self.tranche[0]]
        return {"lumiere": texte_lumiere(self.r.get("lumiere"), profil_dv, t), "sons": texte_sons(self.r.get("atmos"), sec), "dispo": "1"}
