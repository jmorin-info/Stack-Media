#!/usr/bin/env python3
"""pwa-suite-20261224, lot Défauts (26/12) : Bilan de chaque profil, état propre à chaque épisode des Sorties et regroupement par série, images
locales acceptées partout, « regardé à la télé » séparé de « marqué vu », pastille de la cloche, une à l'arrêt, « Aller à » de la recherche.
Essai HORS LIGNE sur un dossier temporaire ; aucune requête, aucune écriture hors de ce dossier.
Usage : python3 -I pwa-defauts-20261226-tests.py [DOSSIER_APP]"""
import datetime, glob, json, os, re, shutil, subprocess, sys, tempfile, time, types

A = [a for a in sys.argv[1:] if not a.startswith("--")]
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(A[0] if A else os.path.join(RACINE, "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:400]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


def ecrire(ch, d):
    os.makedirs(os.path.dirname(ch), exist_ok=True)
    with open(ch, "w", encoding="utf-8") as f:
        json.dump(d, f)


def noeud(js):
    """Exécute des fonctions prises dans la page ; None si Node n'est pas là."""
    n = shutil.which("node") or next(iter(glob.glob(os.path.join(RACINE, "outils/venv-playwright/lib/python3*/site-packages/playwright/driver/node"))), None)
    if not n:
        return None
    r = subprocess.run([n, "-e", js], capture_output=True, text=True, timeout=30)
    return json.loads(r.stdout) if r.returncode == 0 else {"erreur": r.stderr[-300:]}


def bloc(src, debut):
    """Texte d'une fonction de la page, de `debut` à l'accolade fermante en début de ligne."""
    i = src.index(debut)
    return src[i:src.index("\n}", i) + 2]


def essais(D):
    os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=D + "/fonctions")
    os.makedirs(D + "/fonctions")
    sys.path.insert(0, APP)
    sys.dont_write_bytecode = True
    import biblio, foyer, images_loc, notifs, retro, sorties_cal

    print("1 et 4. Bilan : chaque profil le sien, télé et marqués à part")
    j = datetime.date.today()
    E = lambda qui, typ, **k: dict({"src": "reconstitue", "date": j, "debut": time.time(), "fin": time.time(), "min": 0, "type": typ, "termine": True, "k4": False,
                                    "dv": False, "atmos": None, "qui": qui, "compte": True}, **k)
    ev = [E("parent", "movie", tmdb=1, titre="Marqué", marque=True), E("parent", "movie", tmdb=2, titre="Vu", min=100, src="mesure"),
          E("camille", "episode", serie="Série", serie_tmdb=3, se=[1, 1], titre="Série"), E("parent", "episode", serie="Autre", serie_tmdb=4, se=[1, 1], titre="Autre", marque=True)]
    tele, marque = retro.separer(ev)
    verifier("un film marqué à la main n'est pas « regardé à la télé »", marque(ev[0]) and not tele(ev[0]))
    verifier("un film suivi par la télé n'est pas « marqué »", tele(ev[1]) and not marque(ev[1]))
    verifier("l'épisode relevé par la télé est regardé", tele(ev[2]))
    vus = {}
    retro.evenements = lambda: (ev, None, {}, {}, {})
    src = lire("biblio.py")
    biblio.CTX["portail"] = types.SimpleNamespace(memo=lambda c, t, f: f())
    vrais = biblio.stats, biblio.series_pause, biblio.sante
    biblio.stats, biblio.series_pause, biblio.sante = (lambda qui: qui), (lambda: ([], [])), (lambda: {})
    foyer.COURANT.qui = "camille"
    verifier("Camille reçoit SES chiffres malgré ?profil=parent dans l'adresse", biblio.bilan("parent")["stats"] == "camille")
    foyer.COURANT.qui = "parent"
    verifier("Parent reçoit les siens", biblio.bilan("parent")["stats"] == "parent")
    verifier("profil Enfants : pas de Bilan", biblio.bilan("enfants") == {"absent": True})
    foyer.COURANT.qui = ""
    biblio.stats, biblio.series_pause, biblio.sante = vrais
    r = src[src.index("def stats("):]
    verifier("biblio.stats compte les marqués à part", "films_marques" in r and "episodes_marques" in r)
    rj = lire("retro.js")
    verifier("Bilan : trois rubriques distinctes", all(x in rj for x in ("Films regardés à la télé", "Séries regardées à la télé", "Marqués vus, sans temps compté")))
    h = noeud("""const esc=x=>String(x);const W=%s;const pl=(n,m)=>n+" "+m+(n>1?"s":""),compte=o=>[o&&+o.films?pl(+o.films,"film"):"",o&&+o.episodes?pl(+o.episodes,"épisode"):""].filter(Boolean).join(" et ");
      const vueTele=()=>W.tele,marques=()=>W.marques;%s;console.log(JSON.stringify(hero()))""" % (
        json.dumps({"heures": 0, "duree": "0 min", "tele": {"films": 0, "episodes": 1}, "marques": {"films": 5, "episodes": 0}, "jours_actifs": 1, "genres": []}),
        rj[rj.index("  function hero(){"):rj.index("  function rendreW(){")]))
    if h is not None:
        verifier("sans temps mesuré : « 1 épisode », jamais « 0 h » ni « 0 min »", isinstance(h, str) and "1 épisode" in h and "0 min" not in h and "0 h" not in h and "5 films marqués" in h, h)
    pg = lire("page.html")
    verifier("« Ton visionnage » : « Aucun temps mesuré » au lieu d'un graphique vide", "Aucun temps mesuré sur les 12 dernières semaines" in pg)
    verifier("dates du graphique non coupées", not re.search(r"\.barres-l span\{[^}]*overflow:hidden", pg))

    print("2. Sorties : l'état est celui de l'épisode")
    t = {"genre": "tv", "etat": {"code": "chez_toi", "libelle": "Chez toi"}, "saisons": {"1": {"episodes": [
        {"s": 1, "e": 1, "date": "2026-12-25", "chez_toi": True}, {"s": 1, "e": 2, "date": "2026-12-26", "chez_toi": False}, {"s": 1, "e": 3, "date": "2027-01-06", "chez_toi": False}]}}}
    f = lambda li, d, typ="episode", auj="2026-12-26": sorties_cal.episode({"libelle": li, "date": d, "type": typ}, t, auj)
    verifier("épisode présent : « Chez toi »", f("S01E01", "2026-12-25")["etat"]["libelle"] == "Chez toi")
    verifier("épisode à venir : sa propre date", f("S01E03", "2027-01-06")["etat"] == {"code": "a_venir", "libelle": "À venir le 6 janvier 2027", "detail": ""}, f("S01E03", "2027-01-06"))
    verifier("diffusé mais absent : « Diffusé »", f("S01E02", "2026-12-26", auj="2026-12-28")["etat"]["code"] == "diffuse")
    verifier("le jour même : « Aujourd'hui »", f("S01E02", "2026-12-26")["etat"]["libelle"] == "Aujourd'hui")
    verifier("« Saison 1, début » = l'épisode de ce jour-là", f("Saison 1, début", "2026-12-25", "nouvelle_saison")["e"] == 1)
    verifier("épisode inconnu et à venir : jamais « Chez toi »", f("S02E01", "2027-03-01")["etat"]["code"] == "a_venir")
    verifier("un film n'est pas touché", sorties_cal.episode({"libelle": "En salle", "date": "2027-01-01"}, {"genre": "movie"}, "2026-12-26") == {})
    verifier("données abîmées : pas d'exception", sorties_cal.episode({"libelle": None, "date": None}, {"genre": "tv", "saisons": [1]}, "2026-12-26") == {})

    print("9. Sorties : une ligne par série dans l'agenda")
    sj = lire("sorties.js")
    evs = [{"cle": "tv-1", "date": "2027-01-06", "s": 1, "e": n, "etat": {"code": "a_venir"}} for n in (1, 2, 3, 4)]
    evs += [{"cle": "tv-1", "date": "2027-01-%d" % d, "s": 1, "e": n, "fin": n == 6, "etat": {"code": "a_venir"}} for n, d in ((5, 13), (6, 20))]
    evs += [{"cle": "film-9", "date": "2027-01-06"}]
    js = "const D={evenements:%s,titres:{'tv-1':{},'film-9':{}}};" % json.dumps(evs)
    js += sj[sj.index("const epi="):sj.index("/* état en mots")] + bloc(sj, "function grouper(S)")
    js += """const S=[{id:"ce_mois_ci",libelle:"m",jours:[{ev:[0,1,2,3,6]},{ev:[4]}]},{id:"plus_tard",libelle:"p",jours:[{ev:[5]}]}];const g=grouper(S);
      D.evenements[0].etat={code:"chez_toi"};console.log(JSON.stringify({n:g.map(s=>s.lignes.length),ids:g[0].lignes[0].ids,suite:g[0].lignes[0].suite,a:numeros([0,1,2,3]),b:numeros([5]),c:numeros([0,1]),d:numeros([0,2]),e:etatDe([0,1,2,3]).etat.libelle}))"""
    r = noeud(js)
    if r is not None:
        verifier("même jour : « Saison 1 · Épisodes 1 à 4 »", r.get("a") == "Saison 1 · Épisodes 1 à 4", r)
        verifier("fin de saison dite", r.get("b") == "Saison 1 · Épisode 6, fin de saison", r)
        verifier("deux épisodes : « 1 et 2 » ; numéros non suivis : « 1 et 3 »", r.get("c", "").endswith("Épisodes 1 et 2") and r.get("d", "").endswith("Épisodes 1 et 3"), r)
        verifier("une seule ligne pour la série, la suite repliée, le film à part", r.get("n") == [2] and r.get("ids") == [0, 1, 2, 3] and r.get("suite") == [[4], [5]], r)
        verifier("états mêlés : « 1 sur 4 chez toi »", r.get("e") == "1 sur 4 chez toi", r)
    verifier("la vue Mois garde une ligne par événement", "liste.map(seule)" in sj)
    verifier("« et N autres » : bouton de 44 px qui dit son état", ".so-plus{" in sj and "min-height:44px" in bloc(sj, ".so-plus{display") and 'aria-expanded="${ouv}"' in sj)

    print("3 et 6. Images")
    for n in ("memesaga.js", "affiche.js", "design.js", "assistant.js", "notes.js", "vus.js"):
        verifier("%s : pas de contrôle « https seulement » sur une affiche" % n, not re.search(r"/\^https(\?)?:\\/\\//(i)?\.test\([\w.]*(poster|affiche|fanart|fond)", lire(n)))
    dj = lire("design.js")
    verifier("petite affiche TheTVDB : 360w", "340w" not in dj.replace("« 340w »", "") and "360w" in dj)
    images_loc.titre = lambda g, i: {"affiche_g": "/w/img/a.webp", "paysage": "/w/img/p.webp"}
    c = {"type": "movie", "tmdb": 1, "poster": "https://image.tmdb.org/t/p/w500/a.jpg", "fanart": "https://image.tmdb.org/t/p/original/b.jpg"}
    s = images_loc.localiser(c)
    verifier("localiser : fanart remplacé par l'image locale", s["fanart"] != c["fanart"] and s["fanart"].startswith("/w/img/"), s)
    verifier("localiser ne modifie pas l'objet reçu", c["fanart"].startswith("https://"))
    images_loc.titre = lambda g, i: None
    verifier("sans image locale : adresse d'origine", images_loc.localiser(c)["fanart"] == c["fanart"])

    print("5. Cloche")
    fic = D + "/intelligence/notifications/parent.json"
    N = lambda i, **k: dict({"id": "n-%010d" % i, "quand": int(time.time()) - i, "type": "arrivee", "titre": "T%d" % i, "phrase": "T%d est arrivé." % i, "cle": "film-%d" % i, "lien": "#notifications", "lu": False, "grave": False, "clos": False}, **k)
    ecrire(fic, {"elements": [N(i) for i in range(5)]})
    p = notifs.page("parent")
    verifier("avant la première ouverture : tout est nouveau", (p["nouveaux"], p["non_lus"]) == (5, 5), p)
    notifs.noter("parent", {"ouvert": True})
    p = notifs.page("parent")
    verifier("après ouverture : pastille à zéro, non lus gardés", (p["nouveaux"], p["non_lus"]) == (0, 5), p)
    ecrire(fic, {"elements": [N(i) for i in range(5)] + [N(9999)]})
    verifier("un élément arrivé ensuite, même daté d'avant, compte", notifs.page("parent")["nouveaux"] == 1)
    ecrire(fic, {"elements": [N(i) for i in range(5)] + [N(7, grave=True, lu=True)]})
    notifs.noter("parent", {"ouvert": True})
    verifier("une panne grave en cours compte toujours", notifs.page("parent")["nouveaux"] == 1)
    ecrire(fic, {"elements": [N(i) for i in range(5)] + [N(7, grave=True, lu=True, clos=True)]})
    verifier("une panne grave close ne compte plus", notifs.page("parent")["nouveaux"] == 0)
    ecrire(D + "/intelligence/notifications/camille.json", {"elements": [N(1)]})
    verifier("l'ouverture d'un profil ne touche pas l'autre", notifs.page("camille")["nouveaux"] == 1)

    print("7. Une à l'arrêt")
    verifier("la une ne tourne ni hors de l'accueil ni pendant la recherche", re.search(r"function uneArretee\(\)\{\s*return [^\n]*va\.hidden[^\n]*d-cherche", dj))

    print("8. « Aller à »")
    L = dj[dj.index("const FONCTIONS=["):]
    L = L[:L.index("\n];")].split("\n")[1:] + [x for x in dj.split("\n") if x.startswith("FONCTIONS.push(")]
    T = {m.group(1): bool(re.search(r"[,{]j:1", x)) for x in L for m in [re.search(r't:"([^"]+)"', x)] if m}
    verifier("Médiathèque, Sorties, Ma liste, Demandes, Notifications et Santé d'abord", list(T)[:6] == ["Médiathèque", "Sorties", "Ma liste", "Demandes", "Notifications", "Santé de la médiathèque"], list(T))
    verifier("plus d'onglet « Calendrier »", "Calendrier" not in T)
    for x in ("Médiathèque", "Ma liste", "Demandes", "Notifications", "Santé de la médiathèque", "Cette nuit", "Tes goûts", "Télécharger sur ce téléphone", "Demander un titre", "Gardés", "Bilan", "Pour toi"):
        verifier("absent du profil Enfants : " + x, T.get(x) is True, T.get(x))
    verifier("recherche fermée puis écran changé : pas de retour en arrière", "location.href!==couche.url){A_RECULER--" in dj)


with tempfile.TemporaryDirectory(prefix="pwa-defauts-") as D:
    essais(D)
print("\n%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
