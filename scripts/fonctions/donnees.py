# -*- coding: utf-8 -*-
"""donnees.py : chargement unique des données de la pile pour les fonctions (chantier fonctions-20261225). Lecture seule, aucun réseau.

Sources : releve.json (Radarr/Sonarr relus en local par releve.py), data/collections/collections.json, data/pistes-audio.json,
data/qualite/{mediatheque-filtres,series-releve,versions-reelles}.json, data/gouts.db (fiches de la base de films déjà en cache),
data/sorties/monde.json et config/sorties-monde/{cache-dates,parutions-par-titre}.json (dates par pays, parutions), data/ma-liste.json,
data/intelligence/usage/scores-<profil>.json, data/intelligence/anticiper/{suite,espace}.json, data/liens/etat.json."""
import json, os, re

import fonctions_commun as F


def _fiches():
    out = {}
    try:
        c = F.sqlite_ro(os.path.join(F.DATA, "gouts.db"))
        for r in c.execute("select cle, json from fiche"):
            try:
                out[r["cle"]] = json.loads(r["json"])
            except ValueError:
                pass
        c.close()
    except Exception:
        pass
    return out


def _ignores():
    out = {}
    try:
        c = F.sqlite_ro(os.path.join(F.DATA, "gouts.db"))
        for r in c.execute("select profil, cle from ignore"):
            out.setdefault(r["profil"], set()).add(r["cle"])
        c.close()
    except Exception:
        pass
    return out


def _notes():
    out = {}
    try:
        c = F.sqlite_ro(os.path.join(F.DATA, "notes.db"))
        for r in c.execute("select profil, genre, tmdb, etoiles from notes"):
            out[(r["profil"], r["genre"], int(r["tmdb"] or 0))] = r["etoiles"]
        c.close()
    except Exception:
        pass
    return out


class Donnees:
    def __init__(self):
        self.auj = F.aujourdhui()
        self.releve = F.lire_json(F.RELEVE, {}) or {}
        rad = self.releve.get("radarr") or {}
        son = self.releve.get("sonarr") or {}
        self.radarr = {int(f["tmdb"]): f for f in rad.get("films") or [] if f.get("tmdb")}
        self.collections_radarr = rad.get("collections") or []
        # coherence-20261225 (constat 1.6) : une série sans identifiant TMDb chez Sonarr n'est plus écartée en silence (F.completer_ids)
        series = F.completer_ids(son.get("series") or [])
        self.series = {s["id"]: s for s in series}
        self.series_tmdb = {int(s["tmdb"]): s for s in series if s.get("tmdb")}
        self.series_signalees = [{"titre": s.get("titre"), "tvdb": s.get("tvdb"), "tmdb": s["tmdb"] if (s.get("tmdb") or 0) > 0 else None,
                                  "episodes": s.get("episodes_fichiers"), "etat": s.get("id_source") or "ecartee"}
                                 for s in series if s.get("episodes_fichiers") and (s.get("id_source") or not s.get("tmdb"))]
        self.calendrier = son.get("calendrier") or []
        self.saisons = son.get("saisons") or {}
        col = F.lire_json(os.path.join(F.DATA, "collections/collections.json"), {}) or {}
        self.col = {int(k): v for k, v in (col.get("films") or {}).items()}
        self.groupes = col.get("collections") or []
        self.fiches = _fiches()
        self.ignores = _ignores()
        self.notes = _notes()
        self.profils = F.profils()
        self.adultes = [p for p in self.profils if not p.get("enfant")]
        self.enfant = next((p for p in self.profils if p.get("enfant")), None)
        self.vus = F.Vus()
        self.EX = F.exclusions()
        self.titres_tele = {int(x["tmdb"]): x.get("titre") for x in (F.lire_json(os.path.join(F.DATA, "biblio-releve.json"), {}) or {}).get("series") or []
                            if str(x.get("tmdb") or "").isdigit()}
        self.sagas_cache = {f["saga"]["id"]: f["saga"].get("nom") for f in self.fiches.values() if isinstance(f.get("saga"), dict) and f["saga"].get("id")}
        self.ma_liste = F.lire_json(os.path.join(F.DATA, "ma-liste.json"), {}) or {}
        self.monde = {int(f["tmdb"]): f for f in (F.lire_json(os.path.join(F.DATA, "sorties/monde.json"), {}) or {}).get("films") or [] if f.get("tmdb")}
        self.cache_dates = {int(k): v for k, v in (F.lire_json(os.path.join(F.SORTIES_MONDE, "cache-dates.json"), {}) or {}).items() if str(k).isdigit()}
        # ia-autour-20261225 (dates) : veille des dates (scripts/sorties/dates-veille.py) : LA seule estimation de la date en vidéo, la
        # confiance et les reports. Dates en epoch (nombres). Fichier absent ou illisible : {} et le calendrier fait comme avant.
        _dv = (F.lire_json(os.path.join(F.DATA, "sorties/dates.json"), {}) or {})
        self.dates_veille = _dv.get("titres") if isinstance(_dv, dict) and isinstance(_dv.get("titres"), dict) else {}
        # point 3 du 25/12 (nuit) : suites des sagas possédées et saisons à venir connues de la veille (annonces.py)
        self.a_venir_connu = _dv.get("a_venir_connu") if isinstance(_dv, dict) and isinstance(_dv.get("a_venir_connu"), list) else []
        self.parutions = F.lire_json(os.path.join(F.SORTIES_MONDE, "parutions-par-titre.json"), {}) or {}
        self.filtres = (F.lire_json(os.path.join(F.DATA, "qualite/mediatheque-filtres.json"), {}) or {}).get("films") or {}
        self.series_releve = (F.lire_json(os.path.join(F.DATA, "qualite/series-releve.json"), {}) or {}).get("series") or {}
        self.pistes = F.lire_json(os.path.join(F.DATA, "pistes-audio.json"), {}) or {}
        self.pistes_film, self.nom_film = {}, {}
        for k, v in self.pistes.items():
            m = re.search(r"\{tmdb-(\d+)\}", k)
            if m and isinstance(v, dict) and v.get("type") == "film":
                self.pistes_film[int(m.group(1))] = v
                self.nom_film[int(m.group(1))] = os.path.basename(k)
        self.scores = {}
        for p in self.profils:
            s = F.lire_json(os.path.join(F.DATA, "intelligence/usage/scores-%s.json" % p["id"]), {}) or {}
            self.scores[p["id"]] = {(x.get("cle") or ""): x for x in s.get("bibliotheque") or []}
        self.gouts = F.lire_json(os.path.join(F.DATA, "intelligence/usage/gouts.json"), {}) or {}
        self.suite = F.lire_json(os.path.join(F.DATA, "intelligence/anticiper/suite.json"), {}) or {}
        self.espace = F.lire_json(os.path.join(F.DATA, "intelligence/anticiper/espace.json"), {}) or {}
        self.liens = F.lire_json(os.path.join(F.DATA, "liens/etat.json"), {}) or {}
        self.demandes_par, self.prevenir = {}, {}
        for x in F.lire_jsonl(os.path.join(F.DATA, "profils/demandes-par.jsonl")):
            k = (x.get("type"), str(x.get("tmdb")))
            if x.get("sorte") == "prevenir":
                self.prevenir.setdefault(k, set()).add(x.get("profil"))
            else:
                self.demandes_par.setdefault(k, set()).add(x.get("profil"))
        self.roles = {int(k): v for k, v in (F.lire_json(os.path.join(F.ETAT, "roles.json"), {}) or {}).items() if str(k).isdigit()}
        self.chaine = F.lire_json(os.path.join(F.RACINE, "config/home-cinema/chaine-decodage.json"), {}) or {}
        self.noms_sagas = {g["id"]: g["titre"] for g in self.groupes if g.get("groupe") == "sagas"}

    # ---------------------------------------------------------------- films
    def possede_film(self, tmdb):
        f = self.radarr.get(int(tmdb))
        return bool(f and f.get("fichier")) if self.radarr else int(tmdb) in self.col

    def film(self, tmdb):
        """Carte unifiée d'un film : collections (possédés), sinon Radarr, sinon fiche en cache."""
        tmdb = int(tmdb)
        c, r, fi = self.col.get(tmdb) or {}, self.radarr.get(tmdb) or {}, self.fiches.get("movie:%d" % tmdb) or {}
        cd, mo = self.cache_dates.get(tmdb) or {}, self.monde.get(tmdb) or {}
        titre = c.get("t") or fi.get("titre") or r.get("titre") or cd.get("titre") or mo.get("titre")
        genres = F.genres_fr(c.get("g") or fi.get("genres") or r.get("genres") or cd.get("genres") or mo.get("genres"))   # chantiers-fond-20261225
        cert = c.get("cert") or fi.get("certification") or r.get("cert") or self.certif(tmdb)
        langue = c.get("l") or fi.get("langue") or {"English": "en", "French": "fr", "Japanese": "ja"}.get(r.get("langue") or "", "")
        return {"tmdb": tmdb, "titre": titre, "annee": c.get("a") or fi.get("annee") or r.get("annee") or cd.get("annee") or mo.get("annee"),
                "duree_min": c.get("d") or r.get("duree") or fi.get("duree") or None, "genres": genres[:3], "cert": cert or None,
                "affiche": F.affiche(c.get("p") or fi.get("poster") or r.get("affiche")), "note": c.get("note") or fi.get("note"),
                "votes": c.get("votes") or fi.get("votes") or 0, "langue": langue, "sortie": c.get("sortie") or fi.get("sortie"),
                "ajout": c.get("ajout") or r.get("ajoute"), "realisateurs": c.get("r") or fi.get("realisateurs") or [],
                "acteurs": c.get("ac") or fi.get("acteurs") or [],
                "saga": (c.get("s") or fi.get("saga")) if isinstance(c.get("s") or fi.get("saga"), dict) else None,
                "possede": self.possede_film(tmdb),
                "enfants": F.pour_enfants("movie", tmdb, titre, genres, cert, langue, self.EX)}

    def certif(self, tmdb):
        """Classification d'un film à venir : française d'abord, sinon américaine (dates par pays et sorties mondiales déjà relevées)."""
        for src in ((self.cache_dates.get(int(tmdb)) or {}).get("certification"), (self.monde.get(int(tmdb)) or {}).get("certification")):
            if isinstance(src, dict) and (src.get("fr") or src.get("us")):
                return src.get("fr") or src.get("us")
        return None

    def qualite_film(self, tmdb):
        """(palier image, palier son, remux, libellé) d'après le fichier mesuré ; None si rien n'est connu."""
        c = self.col.get(int(tmdb))
        q = (c or {}).get("q") or {}
        p = self.pistes_film.get(int(tmdb)) or {}
        if not q and not p:
            return None
        h = F.hauteur_de(q.get("qn")) or (2160 if q.get("k4") else 0)
        hdr = bool(q.get("hdr")) and q.get("hdr") != "SDR"
        dv = bool(q.get("dv"))
        nom = self.nom_film.get(int(tmdb)) or ""
        if not h and nom:          # repli : qualité écrite dans le nom du fichier par Radarr ([Bluray-1080p][DV HDR10]…)
            h = F.hauteur_de(nom) or (480 if re.search(r"\[(SDTV|DVD[^\]]*)\]", nom) else 0)
            dv = dv or bool(re.search(r"\[[^\]]*\bDV\b[^\]]*\]", nom))
            hdr = hdr or bool(re.search(r"\[[^\]]*HDR[^\]]*\]", nom))
        if not h:                  # chantiers-fond-20261225 : définition mesurée par Radarr (mediaInfo) quand sa qualité est « Unknown »
            h = F.hauteur_de_resolution((self.radarr.get(int(tmdb)) or {}).get("res"))
        pi = F.palier_image(h, dv, hdr)
        a = p.get("attendue") or {}
        ps = F.palier_son(a.get("codec"), a.get("canaux")) if a.get("codec") else (
            5 if q.get("thd_atmos") or q.get("dtsx") else 3 if q.get("atmos") else 0)
        remux = bool(q.get("remux")) or "[Remux-" in (self.nom_film.get(int(tmdb)) or "")
        return {"image": pi, "son": ps, "remux": remux, "libelle": F.libelle_qualite(pi, ps, remux), "codec": a.get("codec"),
                "dv": q.get("dv") or ("?" if dv else None), "hdr": hdr}

    def dates_film(self, tmdb):
        """Toutes les dates connues d'un film : {salle_monde, salle_us, salle_fr, numerique_monde, numerique_us, numerique_fr,
        physique_monde, physique_us, physique_fr} ({date, pays_nom} pour « monde »), d'après les dates par pays déjà relevées,
        puis la fiche en cache, puis Radarr."""
        tmdb = int(tmdb)
        out = {}
        cd = (self.cache_dates.get(tmdb) or {}).get("par_pays") or {}
        noms = {"US": "États-Unis", "FR": "France", "GB": "Royaume-Uni", "CA": "Canada", "AU": "Australie", "DE": "Allemagne", "JP": "Japon",
                "KR": "Corée du Sud", "IT": "Italie", "ES": "Espagne", "BR": "Brésil", "NZ": "Nouvelle-Zélande", "NL": "Pays-Bas", "BE": "Belgique",
                "MX": "Mexique", "CN": "Chine", "IN": "Inde", "CH": "Suisse", "SE": "Suède", "DK": "Danemark", "NO": "Norvège", "IE": "Irlande"}
        terr_us = {"AS", "GU", "MP", "PR", "UM", "VI"}
        for typ in ("salle", "numerique", "physique", "tv"):
            best = None
            for pays, d in cd.items():
                if pays in terr_us:
                    continue
                for x in d.get(typ) or []:
                    if not best or x < best[0]:
                        best = (x, pays)
                if pays == "US" and d.get(typ):
                    out[typ + "_us"] = min(d[typ])
                if pays == "FR" and d.get(typ):
                    out[typ + "_fr"] = min(d[typ])
            if best:
                out[typ + "_monde"] = {"date": best[0], "pays_nom": noms.get(best[1], best[1])}
        m = self.monde.get(tmdb) or {}
        for typ in ("salle", "numerique", "physique", "tv"):
            if not out.get(typ + "_monde") and isinstance(m.get(typ), dict) and m[typ].get("date"):
                out[typ + "_monde"] = {"date": m[typ]["date"], "pays_nom": m[typ].get("pays_nom")}
            for z in ("us", "fr"):
                if not out.get("%s_%s" % (typ, z)) and (m.get(z) or {}).get(typ):
                    out["%s_%s" % (typ, z)] = m[z][typ]
        fi = self.fiches.get("movie:%d" % tmdb) or {}
        if not out.get("salle_monde") and fi.get("cin_monde"):
            out["salle_monde"] = {"date": fi["cin_monde"], "pays_nom": None}
        if not out.get("salle_fr") and fi.get("cin_fr"):
            out["salle_fr"] = fi["cin_fr"]
        if not out.get("numerique_monde") and fi.get("vid_monde"):
            out["numerique_monde"] = {"date": fi["vid_monde"], "pays_nom": None}
        if not out.get("numerique_fr") and fi.get("vid_fr"):
            out["numerique_fr"] = fi["vid_fr"]
        r = self.radarr.get(tmdb) or {}
        for typ in ("salle", "numerique", "physique"):
            if not out.get(typ + "_monde") and r.get(typ):
                out[typ + "_monde"] = {"date": r[typ], "pays_nom": None}
        return out

    def meilleure_parution(self, genre, tmdb):
        reg = self.parutions.get("%s-%s" % ("film" if genre == "movie" else "serie", tmdb)) or {}
        l = [p for p in reg.get("parutions") or [] if isinstance(p, dict)]
        return max((p.get("palier") or 0 for p in l), default=None) if l else None

    def dans_ma_liste(self, pid, genre, tmdb):
        return any(x.get("type") == genre and str(x.get("tmdb")) == str(tmdb) for x in self.ma_liste.get(pid) or [])

    # ---------------------------------------------------------------- séries
    def serie(self, tmdb):
        tmdb = int(tmdb)
        s = self.series_tmdb.get(tmdb) or {}
        fi = self.fiches.get("tv:%d" % tmdb) or {}
        # titre français : fiche en cache, puis la télé, puis Sonarr ; l'année n'est pas collée au titre (elle a son champ)
        titre = F.sans_annee(fi.get("titre") or self.titres_tele.get(tmdb) or s.get("titre"), s.get("annee") or fi.get("annee"))
        genres = F.genres_fr(fi.get("genres") or s.get("genres"))
        cert = s.get("cert") or fi.get("certification")
        langue = fi.get("langue") or {"English": "en", "French": "fr", "Japanese": "ja"}.get(s.get("langue") or "", "")
        return {"tmdb": tmdb, "titre": titre, "annee": s.get("annee") or fi.get("annee"), "duree_min": s.get("duree") or None,
                "genres": genres[:3], "cert": cert, "affiche": F.affiche(fi.get("poster") or s.get("affiche")), "reseau": s.get("reseau"),
                "realisateurs": fi.get("realisateurs") or [], "acteurs": fi.get("acteurs") or [], "note": fi.get("note"),
                "possede": bool(s.get("episodes_fichiers")), "suivie": bool(s.get("suivi")),
                "enfants": F.pour_enfants("tv", tmdb, titre, genres, cert, langue, self.EX)}
