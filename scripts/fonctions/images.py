#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""images.py : images en paysage pour la une et les reprises (chantier fonctions-20261225).

Aucune requête : seulement les images DÉJÀ présentes en local dans les caches de Radarr et Sonarr (MediaCover/<id>/fanart.jpg,
clearlogo.png), rattachées au tmdb par le relevé local (releve.json). Sorties, sous data/fonctions :
  images/<film|serie>-<tmdb>.webp        paysage, 1280 px de large au plus (WebP q 72)
  images/<film|serie>-<tmdb>-logo.webp   logo détouré s'il existe (600 px au plus, transparence gardée)
  images/<film|serie>-<tmdb>-affiche-185.webp, -affiche-342.webp   affiche (poster.jpg du cache local), deux largeurs (point 1 du 25/12 soir)
  images.json                            index {film-|serie-<tmdb>: {paysage|null, logo|null, logo_clair 0-1|null, affiche{petite, grande}|null,
                                         couleur_dominante, largeur, hauteur, octets}}
Ne refait une image que si la source a changé (date de la source gardée dans l'index). Les images des titres qui ne sont plus dans
Radarr / Sonarr sont retirées de l'index et leurs fichiers allégés effacés (ce sont nos fichiers dérivés, jamais la source).

usage : images.py --simuler | --appliquer | --retour
"""
import json, os, shutil, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fonctions_commun as F  # noqa: E402

LARGEUR, LARGEUR_LOGO, QUALITE = 1280, 600, 72
AFFICHES, QUALITE_AFFICHE = {"petite": 185, "grande": 342}, 78
SOURCES = {"film": os.path.join(F.RACINE, "config/radarr/MediaCover"), "serie": os.path.join(F.RACINE, "config/sonarr/MediaCover")}
DOSSIER = os.path.join(F.SORTIE, "images")
INDEX = os.path.join(F.SORTIE, "images.json")
URL = F.URL_IMAGES          # LE préfixe des images servies à la page (fonctions_commun.URL_IMAGES) : le seul à changer ; toutes les
                            # adresses de l'index sont remises sous F.URL_IMAGES en fin de boucle (F.url_image)
SAUVEGARDES = os.environ.get("FONCTIONS_SAUVEGARDES", "/var/lib/autre-service/sauvegardes/fonctions-20261225")


def couleur(im):
    """Couleur dominante (moyenne pondérée de la couleur la plus fréquente sur une vignette), en #rrggbb, assombrie si trop claire
    pour rester lisible sous un texte blanc."""
    p = im.convert("RGB").resize((48, 27)).quantize(colors=6)
    pal = p.getpalette()
    n, idx = max(p.getcolors(), key=lambda c: c[0])
    r, g, b = pal[idx * 3: idx * 3 + 3]
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    if lum > 110:
        k = 110 / lum
        r, g, b = int(r * k), int(g * k), int(b * k)
    return "#%02x%02x%02x" % (r, g, b)


def clarte_logo(lg):
    """Clarté moyenne (0 sombre à 1 clair) des pixels opaques d'un logo RGBA (alpha ≥ 128), luminance Rec. 709 sur une vignette ;
    None si le logo est presque entièrement transparent. Sert à savoir s'il se lit sur le voile noir de la une."""
    v = lg.convert("RGBA")
    v.thumbnail((240, 240))
    n = tot = 0
    for r, g, b, a in v.getdata():
        if a >= 128:
            n += 1
            tot += 0.2126 * r + 0.7152 * g + 0.0722 * b
    return round(tot / n / 255, 3) if n >= 20 else None


def ecrire_webp(im, chemin, largeur, **opt):
    from PIL import Image
    if im.width > largeur:
        im = im.resize((largeur, round(im.height * largeur / im.width)), Image.LANCZOS)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = "%s.tmp-%d" % (chemin, os.getpid())
    im.save(tmp, "WEBP", method=4, **opt)
    os.chmod(tmp, 0o644)
    F._chown(tmp)
    os.replace(tmp, chemin)
    return im.size, os.path.getsize(chemin)


def titres():
    """[(cle, id interne, genre)] d'après le relevé local."""
    r = F.lire_json(os.path.join(F.ETAT, "releve.json"), {}) or {}
    out = []
    for f in ((r.get("radarr") or {}).get("films") or []):
        if f.get("id") and f.get("tmdb"):
            out.append(("film-%d" % f["tmdb"], f["id"], "film"))
    for s in F.completer_ids((r.get("sonarr") or {}).get("series") or []):
        if s.get("id") and s.get("tmdb"):
            out.append((F.cle_serie(s["tmdb"]), s["id"], "serie"))
    return out


def main(a):
    mode = a[0] if a else ""
    if mode not in ("--simuler", "--appliquer", "--retour"):
        print("usage : images.py --simuler | --appliquer | --retour", file=sys.stderr)
        return 2
    if mode == "--retour":
        dest = os.path.join(SAUVEGARDES, "retour-images", time.strftime("%Y%m%d-%H%M%S"))
        os.makedirs(dest, exist_ok=True)
        for x in (DOSSIER, INDEX):
            if os.path.exists(x):
                shutil.move(x, dest)
        print("images mises de côté :", dest)
        return 0
    from PIL import Image
    t0 = time.time()
    ecrire = mode == "--appliquer"
    ancien = (F.lire_json(INDEX, {}) or {}).get("titres") or {}
    index, faits, sans, erreurs = {}, 0, [], 0
    aff_faites, sans_affiche, clartes = 0, [], 0
    for cle, iid, genre in titres():
        src = os.path.join(SOURCES[genre], str(iid), "fanart.jpg")
        logo_src = os.path.join(SOURCES[genre], str(iid), "clearlogo.png")
        aff_src = os.path.join(SOURCES[genre], str(iid), "poster.jpg")
        a_ = ancien.get(cle) or {}
        x = None
        if not os.path.isfile(src) or os.path.getsize(src) < 1024:
            sans.append(cle)
        else:
            m = int(os.path.getmtime(src))
            ml = int(os.path.getmtime(logo_src)) if os.path.isfile(logo_src) else None
            if a_.get("source_maj") == m and a_.get("logo_maj") == ml and os.path.isfile(os.path.join(DOSSIER, cle + ".webp")):
                x = {k: v for k, v in a_.items() if k not in ("affiche", "affiche_maj", "octets_affiche")}
            elif not ecrire:
                faits += 1
            else:
                try:
                    with Image.open(src) as im:
                        im = im.convert("RGB")
                        (w, h), o = ecrire_webp(im, os.path.join(DOSSIER, cle + ".webp"), LARGEUR, quality=QUALITE)
                        x = {"paysage": URL + cle + ".webp", "logo": None, "couleur_dominante": couleur(im), "largeur": w, "hauteur": h,
                             "octets": o, "source_maj": m, "logo_maj": ml}
                    if ml:
                        try:            # certains logos sont des SVG sous un nom en .png : pas de logo plutôt qu'une conversion hasardeuse
                            with Image.open(logo_src) as lg:
                                lg = lg.convert("RGBA")
                                _, ol = ecrire_webp(lg, os.path.join(DOSSIER, cle + "-logo.webp"), LARGEUR_LOGO, quality=85)
                                x["logo_clair"] = clarte_logo(lg)
                            x["logo"] = URL + cle + "-logo.webp"
                            x["octets_logo"] = ol
                        except Exception:
                            x["logo_illisible"] = True
                    faits += 1
                except Exception as e:  # image illisible : on passe
                    x = None
                    erreurs += 1
                    print("illisible :", cle, type(e).__name__, file=sys.stderr)
            # clarté du logo pour les entrées faites avant le 25/12 soir : relue sur le logo allégé (petit), sans refaire l'image
            if x is not None and x.get("logo") and "logo_clair" not in x and ecrire:
                try:
                    with Image.open(os.path.join(DOSSIER, cle + "-logo.webp")) as lg:
                        x["logo_clair"] = clarte_logo(lg)
                    clartes += 1
                except Exception:
                    x["logo_clair"] = None
        # affiche : poster.jpg du cache local, deux largeurs, refaite seulement si la source a changé
        aff = None
        if os.path.isfile(aff_src) and os.path.getsize(aff_src) >= 1024:
            ma = int(os.path.getmtime(aff_src))
            fichiers = {t: os.path.join(DOSSIER, "%s-affiche-%d.webp" % (cle, l)) for t, l in AFFICHES.items()}
            if a_.get("affiche_maj") == ma and a_.get("affiche") and all(os.path.isfile(f) for f in fichiers.values()):
                aff = {k: a_[k] for k in ("affiche", "affiche_maj", "octets_affiche") if k in a_}
            elif not ecrire:
                aff_faites += 1
            else:
                try:
                    with Image.open(aff_src) as im:
                        im.draft("RGB", (max(AFFICHES.values()), 10 ** 4))    # décodage JPEG réduit : bien plus rapide, assez grand
                        im = im.convert("RGB")
                        a2, oct_ = {}, {}
                        for t, l in AFFICHES.items():
                            (w, h), o = ecrire_webp(im, fichiers[t], l, quality=QUALITE_AFFICHE)
                            a2[t] = URL + os.path.basename(fichiers[t])
                            a2["largeur_" + t], a2["hauteur_" + t] = w, h
                            oct_[t] = o
                    aff = {"affiche": a2, "affiche_maj": ma, "octets_affiche": oct_}
                    aff_faites += 1
                except Exception as e:
                    erreurs += 1
                    print("affiche illisible :", cle, type(e).__name__, file=sys.stderr)
        if not aff and not (not ecrire and os.path.isfile(aff_src) and os.path.getsize(aff_src) >= 1024):
            sans_affiche.append(cle)
        if x is None and aff:
            x = {"paysage": None, "logo": None, "logo_clair": None, "couleur_dominante": None, "largeur": None, "hauteur": None, "octets": 0}
        if x is not None:
            x.setdefault("logo_clair", None)
            x.update(aff or {"affiche": None})
            # entrées gardées d'un passage précédent : adresses remises sous le préfixe courant (un seul préfixe à changer)
            for k in ("paysage", "logo"):
                if x.get(k):
                    x[k] = F.url_image(x[k])
            if x.get("affiche"):
                x["affiche"] = dict(x["affiche"], petite=F.url_image(x["affiche"].get("petite")), grande=F.url_image(x["affiche"].get("grande")))
            index[cle] = x
    if not ecrire:
        print("simulation : %d images à faire, %d affiches à faire, %d titres déjà dans l'index, %d titres sans image locale, %d sans affiche locale"
              % (faits, aff_faites, len(index), len(sans), len(sans_affiche)))
        return 0
    # fichiers dérivés devenus orphelins (titre retiré de Radarr / Sonarr)
    garder = {c + ".webp" for c, x in index.items() if x.get("paysage")} | {c + "-logo.webp" for c, x in index.items() if x.get("logo")}
    garder |= {"%s-affiche-%d.webp" % (c, l) for c, x in index.items() if x.get("affiche") for l in AFFICHES.values()}
    for n in os.listdir(DOSSIER) if os.path.isdir(DOSSIER) else []:
        if n.endswith(".webp") and n not in garder:
            os.remove(os.path.join(DOSSIER, n))
    tot = sum(x["octets"] + (x.get("octets_logo") or 0) + sum((x.get("octets_affiche") or {}).values()) for x in index.values())
    # fonctions-20261225 point 3 : titres du calendrier sans image en paysage (souvent pas encore dans Radarr / Sonarr : aucune image locale)
    cal = sorted(((F.lire_json(os.path.join(F.SORTIE, "calendrier.json"), {}) or {}).get("titres") or {}))
    cal_sans = [c for c in cal if not (index.get(c) or {}).get("paysage")]
    pay = [x["octets"] for x in index.values() if x.get("paysage")]
    ap = [x["octets_affiche"]["petite"] for x in index.values() if x.get("octets_affiche")]
    ag = [x["octets_affiche"]["grande"] for x in index.values() if x.get("octets_affiche")]
    lc = [x["logo_clair"] for x in index.values() if x.get("logo_clair") is not None]
    F.ecrire_json(INDEX, {
        "genere": F.date_courte(F.aujourdhui()), "maj": int(F.maintenant()),
        "forme": "titres{film-|serie-<tmdb>: {paysage (url)|null, logo (url)|null, logo_clair (0 sombre à 1 clair, pixels opaques)|null, "
                 "affiche{petite (url, 185 px), grande (url, 342 px), largeur_petite, hauteur_petite, largeur_grande, hauteur_grande}|null, "
                 "couleur_dominante #rrggbb|null, largeur, hauteur, octets}} (paysage null : titre qui n'a qu'une affiche) ; "
                 "sans_image[cle] = titres sans image de fond en local ; sans_affiche[cle] = titres sans affiche locale ; "
                 "calendrier{titres, avec_image, sans_image, sans_image_cles[]} (titres de calendrier.json)",
        "source": "images de fond déjà présentes dans les caches locaux de Radarr et Sonarr ; aucune requête",
        "mesure": {"titres": len(index), "octets_total": tot, "paysage_moyen_octets": int(sum(pay) / len(pay)) if pay else 0,
                   "paysage_max_octets": max(pay) if pay else 0, "logos": sum(1 for x in index.values() if x.get("logo")),
                   "affiches": len(ap), "affiche_petite_moyen_octets": int(sum(ap) / len(ap)) if ap else 0,
                   "affiche_grande_moyen_octets": int(sum(ag) / len(ag)) if ag else 0, "affiche_grande_max_octets": max(ag) if ag else 0,
                   "affiches_octets_total": sum(ap) + sum(ag), "logos_clairs": sum(1 for v in lc if v >= 0.5), "logos_sombres": sum(1 for v in lc if v < 0.5)},
        "calendrier": {"titres": len(cal), "avec_image": len(cal) - len(cal_sans), "sans_image": len(cal_sans), "sans_image_cles": cal_sans},
        "sans_image": sorted(sans), "sans_affiche": sorted(sans_affiche), "titres": index})
    print("images : %d paysages faits, %d affiches faites, %d clartés de logo relues, %d titres dans l'index, %d sans image locale, %d sans affiche "
          "locale, %d illisibles ; %.1f Mo en tout ; calendrier : %d titres sur %d sans image ; %.1f s"
          % (faits, aff_faites, clartes, len(index), len(sans), len(sans_affiche), erreurs, tot / 1e6, len(cal_sans), len(cal), time.time() - t0))
    return 1 if erreurs > 5 else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
