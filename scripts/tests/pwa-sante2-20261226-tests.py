#!/usr/bin/env python3
"""pwa-suite-20261224, lot Santé 2 (26/12) : « Santé de la médiathèque », chiffres revérifiés et détail par carte.
Station (scripts/fonctions/sante.py) : classe d'image d'un épisode (image large 720p), origine d'une série (HD, définition standard 4:3, inconnue),
« à voir » seulement pour ce qui est améliorable, file d'amélioration comptée en films distincts, détail films / séries / langues.
Application (sante.py + sante.js) : lignes[].detail, GET /w/sante?detail=…, Enfants, lecture tolérante, aucune action, page sans émoji.
Essai HORS LIGNE sur un dossier temporaire ; aucune requête, aucune donnée réelle, rien n'est écrit ailleurs.
Usage : python3 -I pwa-sante2-20261226-tests.py [DOSSIER_APP] [DOSSIER_FONCTIONS]"""
import json, os, re, shutil, subprocess, sys, tempfile, types, datetime

A = [a for a in sys.argv[1:] if not a.startswith("--")]
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(A[0] if A else os.path.join(RACINE, "config", "demandes", "app"))
FON = os.path.abspath(A[1] if len(A) > 1 else os.path.join(RACINE, "scripts", "fonctions"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:500]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def ecrire(ch, d, brut=False):
    os.makedirs(os.path.dirname(ch), exist_ok=True)
    with open(ch, "w", encoding="utf-8") as h:
        h.write(d if brut else json.dumps(d, ensure_ascii=False))
    T[0] += 10
    os.utime(ch, (T[0], T[0]))


T = [1_700_000_000]
TMP = tempfile.mkdtemp(prefix="pwa-sante2-")
os.environ.update(FONCTIONS_RACINE=TMP + "/pile", FONCTIONS_SORTIE=TMP + "/sortie", FONCTIONS_ETAT=TMP + "/etat", FONCTIONS_SANS_CHOWN="1",
                  FONCTIONS_MAINTENANT=str(datetime.datetime(2026, 12, 26, 12, 0).timestamp()), DEMANDES_ETAT=TMP + "/app/etat.db",
                  SANTE_ST_VERIFIES=TMP + "/absent.json")
sys.dont_write_bytecode = True
try:
    # ================================================================ station
    sys.path.insert(0, FON)
    import fonctions_commun as F
    import sante as S
    sys.path.remove(FON)
    del sys.modules["sante"]

    verifier("épisode : hauteur de classe (image large 720p, 1080p large, DVD, 4K large)",
             [S.hauteur_episode(x) for x in ("544p TV", "576p TV", "582p TV", "640p WEB", "674p TV", "718p TV", "800p WEB", "1072p", "1608p Remux", "", None)] ==
             [544, 576, 720, 720, 720, 718, 1080, 1072, 1608, 0, 0])
    verifier("épisode : paliers qui en découlent", [F.palier_image(S.hauteur_episode(x)) for x in ("576p TV", "640p WEB", "800p WEB", "1746p WEB")] == [1, 2, 3, 4])
    P43 = [{"de": 1, "a": 53, "format": "4:3", "certitude": "sourcé"}, {"de": 54, "a": 500, "format": "16:9", "certitude": "sourcé"}]
    verifier("origine : série diffusée depuis 2009 -> HD", S.origine_episode(2014, "standard", 1, 1, None) == ("hd", None))
    verifier("origine : série ordinaire de 2004, saison 6 (2009 au plus tôt) -> HD ; saison 1 -> inconnue",
             S.origine_episode(2004, "standard", 6, 120, None) == ("hd", None) and S.origine_episode(2004, "standard", 1, 1, None) == ("inconnue", None))
    verifier("origine : animé de 2007 sans format connu -> inconnue (plusieurs saisons par an)", S.origine_episode(2007, "anime", 10, 200, None) == ("inconnue", None))
    verifier("origine : image 4:3 d'origine (source citée) -> définition standard", S.origine_episode(2007, "anime", 1, 12, P43) == ("sd", "sourcé"))
    verifier("origine : épisode hors de la plage 4:3 -> règle de l'année", S.origine_episode(2007, "anime", 4, 60, P43) == ("inconnue", None))
    verifier("origine : plage abîmée ignorée", S.origine_episode(2015, "anime", 1, 1, [{"de": "x"}, 3, {"format": "4:3"}]) == ("hd", None))
    ph = S.phrase_origines({"hd": 797, "sd": 937, "inconnue": 407})
    verifier("phrase : les trois origines, nombres lisibles", ph == " Parmi ceux en définition standard : 797 améliorables (séries diffusées en HD) ; 937 d'origine en définition "
             "standard (image 4:3) ; 407 d'origine inconnue.", ph)
    verifier("phrase : rien quand il n'y a pas de définition standard", S.phrase_origines({"hd": 0, "sd": 0, "inconnue": 0}) == "")
    base = {"ameliorables": 0, "sd_origine": 0, "inconnue": 0, "certitude": set(), "p720": 0, "annee": 2004}
    verifier("phrase de série : « rien de mieux n'existe » n'est jamais affirmé sans preuve",
             all("rien de mieux" not in S.phrase_serie(dict(base, **k)) for k in ({"sd_origine": 9, "certitude": {"sourcé"}}, {"inconnue": 3}, {"ameliorables": 2})))
    verifier("phrase de série : origine inconnue dite en clair", "Origine inconnue pour 3 épisodes" in S.phrase_serie(dict(base, inconnue=3)))

    # -- calcul complet sur une petite pile
    R = os.environ["FONCTIONS_RACINE"]
    ecrire(R + "/config/qualite/file-remux.json", {"films": [{"id": 1, "motif": "pire", "etat": "attente"}, {"id": 2, "motif": "langue", "etat": "attente"},
                                                           {"id": 3, "motif": "pire", "etat": "fait"}]})
    ecrire(R + "/config/qualite/file-son-animation.json", {"films": [{"tmdb": 11, "groupe": "a-chercher"}, {"tmdb": 13, "groupe": "a-chercher"}, {"tmdb": 12, "groupe": "autre"}]})
    ecrire(R + "/config/demandes/data/qualite/animes-format-origine.json", {"series": [{"sonarr_id": 3, "plages": [{"de": 1, "a": 99, "format": "4:3", "certitude": "déduit"}]}]})

    def ep(e, img, **k):
        return dict({"e": e, "etat": "au_niveau", "image": img, "son": "DD+ 5.1", "langues": ["eng", "fre"], "st_fr": True}, **k)

    SR = {"1": {"titre": "Récente", "annee": 2016, "saisons": [{"saison": 1, "episodes": [ep(1, "480p TV"), ep(2, "640p WEB"), ep(3, "1080p WEB"), {"e": 4, "etat": "absent"}]}]},
          "2": {"titre": "Vieille", "annee": 2001, "saisons": [{"saison": 1, "episodes": [ep(1, "480p DVD", st_fr=False)]}]},
          "3": {"titre": "Animé 4:3", "annee": 1990, "saisons": [{"saison": 1, "episodes": [ep(1, "480p DVD"), ep(2, "480p DVD")]}]},
          "4": {"titre": "Tout HD", "annee": 2020, "saisons": [{"saison": 1, "episodes": [ep(1, "2160p WEB Dolby Vision")]}]}}
    PISTES = {"a/Récente S01E01.mkv": {"type": "episode", "titre": "Récente", "regle": "vo-stfr", "vo": "eng"},
              "a/Vieille S01E01.mkv": {"type": "episode", "titre": "Vieille", "regle": "vo-stfr", "vo": "eng"}}
    QF = {10: {"image": 6, "son": 5, "remux": True}, 11: {"image": 3, "son": 2, "remux": False}, 12: {"image": 1, "son": 1, "remux": False}, 13: {"image": 5, "son": 4, "remux": True}}
    PF = {10: {"regle": "vo-stfr", "vo": "eng", "pistes": [[0, "eng", "TrueHD Atmos", 7.1]]}, 11: {"regle": "vo-stfr", "vo": "eng", "repli": True, "pistes": [[0, "fre", "AC3", 5.1]]},
          12: {"regle": "francais", "vo": "fre", "pistes": [[0, "fre", "AC3", 2]]}, 13: {"regle": "vo-stfr", "vo": "eng", "pistes": [[0, "eng", "DTS-HD MA", 5.1]]}}
    D = types.SimpleNamespace(
        auj=datetime.date(2026, 12, 26), radarr={t: {"id": t - 9, "titre": "Film %d" % t, "fichier": True} for t in QF}, col={},
        possede_film=lambda t: True, qualite_film=lambda t: dict(QF[t], libelle=""), pistes_film=PF,
        filtres={"10": {"sous_titres": ["fre"]}, "11": {"sous_titres": []}, "13": {"sous_titres": []}}, pistes=PISTES, series_releve=SR,
        series={1: {"tmdb": 101, "type": "standard"}, 2: {"tmdb": 102, "type": "standard"}, 3: {"tmdb": 103, "type": "anime"}, 4: {"tmdb": 104, "type": "standard"}},
        espace={}, liens={}, film=lambda t: {"titre": "Film %d" % t, "annee": 2000 + t})
    s = S.calculer(D)
    lg = {l["id"]: l for l in s["lignes"]}
    verifier("ordre des lignes inchangé", [l["id"] for l in s["lignes"]] == ["liens", "place", "films", "series", "langues"])
    verifier("file d'amélioration : films distincts (le film 11 est dans les deux files, le film 3 est fait)", "3 sont dans la file" in lg["films"]["phrase"], lg["films"]["phrase"])
    img = {r["palier"]: r["n"] for r in s["episodes"]["image"]}
    verifier("épisode 640p compté en HD 720p, pas en définition standard", img == {6: 1, 3: 1, 2: 1, 1: 4}, img)
    verifier("origines des épisodes en définition standard", s["episodes"]["sd_par_origine"] == {"hd": 1, "sd": 2, "inconnue": 1}, s["episodes"]["sd_par_origine"])
    verifier("« à voir » : un épisode SD d'une série diffusée en HD", lg["series"]["etat"] == "a_voir" and "1 améliorable (" in lg["series"]["phrase"], lg["series"]["phrase"])
    SR2 = {k: v for k, v in SR.items() if k != "1"}
    D.series_releve = SR2
    s2 = S.calculer(D)
    verifier("sans série améliorable : « tout va bien », même avec du SD d'origine ou inconnu",
             next(l for l in s2["lignes"] if l["id"] == "series")["etat"] == "bon" and s2["episodes"]["sd_par_origine"]["hd"] == 0)
    D.series_releve = SR
    verifier("chaque carte de qualité et de langues a son détail ; liens et place non",
             [(l["id"], l["detail"]) for l in s["lignes"]] == [("liens", False), ("place", False), ("films", True), ("series", True), ("langues", True)])
    df = s["detail"]["films"]
    verifier("détail films : ce qui manque, la file, les complets",
             {x["tmdb"]: (x["manque"], x["file"]) for x in df["films"]} == {11: (["pas en 4K", "son avec perte"], True), 12: (["pas en 4K", "son avec perte"], False)}
             and df["complets"] == 2 and df["total"] == 4 and df["file"] == 1, df)
    ds = {x["titre"]: x for x in s["detail"]["series"]["series"]}
    verifier("détail séries : comptes et groupe", (ds["Récente"]["sd"], ds["Récente"]["p720"], ds["Récente"]["hd"], ds["Récente"]["groupe"]) == (1, 1, 1, "hd")
             and ds["Vieille"]["groupe"] == "inconnue" and ds["Animé 4:3"]["groupe"] == "sd" and ds["Tout HD"]["groupe"] == "ok" and ds["Tout HD"]["k4"] == 1, ds)
    verifier("détail séries : les améliorables d'abord", [x["groupe"] for x in s["detail"]["series"]["series"]] == ["hd", "inconnue", "sd", "ok"])
    verifier("détail séries : origine 4:3 dite, sans promesse", ds["Animé 4:3"]["phrase"].startswith("Diffusée en définition standard (image 4:3 d'origine, déduite")
             and "rien de mieux" not in json.dumps(s["detail"], ensure_ascii=False))
    dl = s["detail"]["langues"]
    verifier("détail langues : films non conformes avec la cause relevée (audit des langues)",
             {x["tmdb"]: (x["cause"], x["ameliorable"]) for x in dl["films"]} == {11: ("vo_absente", False), 13: ("st_fr_manquant", True)}
             and "un sous-titre n'y changerait rien" in dl["films"][0]["raison"], dl["films"])
    verifier("détail langues : séries avec le nombre et la raison", dl["series"] == [{"tmdb": 102, "titre": "Vieille", "annee": 2001, "n": 1, "sur": 1,
             "raison": "1 sans sous-titre français", "ameliorable": True}], dl["series"])
    verifier("causes en phrases simples", [x["phrase"] for x in dl["causes"]["films"]] == ["1 film n'a pas de version originale dans le fichier (VF seule) : un sous-titre "
             "n'y changerait rien.", "1 film : sous-titre français manquant."] and s["films"]["vo"]["causes"] == {"vo_absente": 1, "langue_inconnue": 0, "st_fr_manquant": 1},
             dl["causes"])
    verifier("langues : « à voir » car un sous-titre manque", lg["langues"]["etat"] == "a_voir" and "1 film et 1 épisode" in lg["langues"]["phrase"], lg["langues"]["phrase"])
    PF13, PF[13] = PF[13], dict(PF[13], regle="francais")
    SRV = json.loads(json.dumps(SR))
    SRV["2"]["saisons"][0]["episodes"][0]["st_fr"] = True
    D.series_releve = SRV
    s3 = S.calculer(D)
    l3 = next(l for l in s3["lignes"] if l["id"] == "langues")
    verifier("langues : seuls des films en VF seule -> « tout va bien », dit en clair", l3["etat"] == "bon" and "un sous-titre n'y changerait rien" in l3["phrase"], l3)
    PF[13], D.series_releve = PF13, SR
    verifier("règle des langues inchangée (mêmes comptes)", (s["films"]["vo"]["regle_vo"], s["films"]["vo"]["conformes"], s["episodes"]["vo"]["regle_vo"], s["episodes"]["vo"]["conformes"]) ==
             (3, 1, 4, 3), (s["films"]["vo"], s["episodes"]["vo"]))
    verifier("aucune action ni recherche dans le détail", not re.search(r"chercher|améliorer|télécharg|prendre|\"action\"", json.dumps(s["detail"], ensure_ascii=False), re.I))
    verifier("historique : le point du jour garde sa forme", set(s["point"]) >= {"films", "films_4k", "episodes", "episodes_hd_pct", "attente_films"} and s["point"]["attente_films"] == 3)
    json.dumps(s)   # sérialisable (pas d'ensemble oublié)

    # ================================================================ application
    sys.path.insert(0, APP)
    import filtre_enfants as FE
    import sante as SA
    FD = TMP + "/app/fonctions"
    ecrire(FD + "/fiches/index.json", {"titres": []})
    sys.modules["portail"] = types.SimpleNamespace(exclu=lambda g, t, *n: False, ok_enfants=lambda g, t: False)

    class H:
        def __init__(s_, chemin, enfant=False, web=True):
            s_.path, s_.enfant, s_.web, s_.rep = chemin, enfant, web, None

        def profil_impose(s_):
            return "enfants" if s_.enfant else "parent"

        def exiger_web(s_):
            return s_.web

        def envoyer(s_, code, corps, *a):
            s_.rep = (code, FE.filtrer(s_, corps))

    def get(ch, **k):
        h = H(ch, **k)
        if not FE.garde(h, ch.split("?")[0]):
            assert SA.route(h, "GET", ch.split("?")[0]) is True
        return h.rep

    ecrire(FD + "/sante.json", json.loads(json.dumps(s)))
    c, r = get("/w/sante?profil=parent")
    verifier("app : lignes avec « detail », pas de détail dans la vue principale", c == 200 and [x["detail"] for x in r["lignes"]] == [False, False, True, True, True]
             and "detail" not in r and len(json.dumps(r)) < 8000, r)
    c, r = get("/w/sante?detail=films&profil=parent")
    verifier("app : détail films", c == 200 and r["pret"] and r["quoi"] == "films" and [x["tmdb"] for x in r["films"]] == [11, 12] and r["complets"] == 2 and r["file"] == 1, r)
    c, r = get("/w/sante?detail=series")
    verifier("app : détail séries, phrase lisible", c == 200 and [x["groupe"] for x in r["series"]] == ["hd", "inconnue", "sd", "ok"] and r["series"][0]["tmdb"] == 101, r)
    c, r = get("/w/sante?detail=langues")
    verifier("app : détail langues, causes et améliorables", c == 200 and len(r["films"]) == 2 and r["series"][0]["raison"] == "1 sans sous-titre français"
             and len(r["causes"]["films"]) == 2 and [x["ameliorable"] for x in r["films"]] == [False, True], r)
    verifier("app : détail inconnu refusé (400)", get("/w/sante?detail=x")[0] == 400 and get("/w/sante?detail=")[0] == 400)
    verifier("app : Enfants, rien (même chemin, même garde)", get("/w/sante?detail=films", enfant=True)[1] == {"ok": True, "pret": False, "lignes": []})
    verifier("app : identifiants exigés", get("/w/sante?detail=films", web=False) is None)
    verifier("app : lecture seule", SA.route(H("/w/sante?detail=films"), "POST", "/w/sante") is False)
    # ancien fichier (sans détail) : rien de touchable, le détail répond clairement
    vieux = json.loads(json.dumps(s))
    vieux.pop("detail")
    for l in vieux["lignes"]:
        l.pop("detail")
    ecrire(FD + "/sante.json", vieux)
    r = get("/w/sante")[1]
    verifier("app : fichier d'avant le lot, aucune carte touchable", r["pret"] and not any(x["detail"] for x in r["lignes"]))
    verifier("app : fichier d'avant le lot, détail « pas encore relevé »", all(get("/w/sante?detail=" + q)[1] == {"ok": True, "pret": False, "quoi": q, "message": SA.SANS_DETAIL}
                                                                               for q in ("films", "series", "langues")))
    # détail abîmé : jamais d'erreur
    for m in (None, 3, "x", [], {"films": 3, "series": "x", "langues": []}, {"films": {"films": [3, {"tmdb": "x"}, {"tmdb": 5, "titre": "T", "manque": "x", "annee": 99999}]},
                                                                        "series": {"series": [{"titre": "S", "sd": -4, "groupe": "zz", "tmdb": 1.5}, None]},
                                                                        "langues": {"films": [{"tmdb": 0, "titre": "x"}], "series": [{"titre": "y", "n": "z"}]}}):
        d = json.loads(json.dumps(s))
        d["detail"] = m
        ecrire(FD + "/sante.json", d)
        res = [get("/w/sante?detail=" + q) for q in ("films", "series", "langues")] + [get("/w/sante")]
        if not all(x[0] == 200 and x[1]["ok"] for x in res):
            verifier("détail abîmé %s" % json.dumps(m)[:60], False, res)
    r = get("/w/sante?detail=films")[1]
    verifier("détail abîmé : seules les lignes lisibles passent, bornées", r["films"] == [{"tmdb": 5, "titre": "T", "annee": None, "qualite": "", "manque": [], "file": False}], r)
    r = get("/w/sante?detail=series")[1]
    verifier("détail abîmé : nombres bornés, groupe connu, identifiant entier", r["series"][0]["sd"] == 0 and r["series"][0]["groupe"] == "ok" and r["series"][0]["tmdb"] is None, r)
    for b in ("", "{", "[" * 5000):
        ecrire(FD + "/sante.json", b, True)
        verifier("fichier illisible (%d signes) : détail « pas encore relevé »" % len(b), get("/w/sante?detail=films")[1]["pret"] is False)

    # ================================================================ page
    def lire_app(n):
        with open(os.path.join(APP, n), encoding="utf-8") as f:
            return f.read()
    js, pg, sw = lire_app("sante.js"), lire_app("page.html"), lire_app("sw.js")
    verifier("page : sante.js en version 2 ou plus, cache 78 ou plus", int(re.search(r"/sante\.js\?v=(\d+)", pg).group(1)) >= 2 and int(re.search(r'CACHE = "demandes-v(\d+)', sw).group(1)) >= 78)
    verifier("carte touchable seulement avec un détail, bouton « Voir le détail » de 44 px", 'x.detail===true' in js and 'class="sm-o"' in js and "min-height:44px" in js)
    verifier("un bloc n'est réécrit que si son contenu change", "const poser=(el,h)=>{if(el&&el._smH!==h)" in js and "C.innerHTML=" not in js and js.count("poser(") >= 6)
    verifier("un titre ouvre sa fiche (ouvrirFiche), aucun lien direct", "window.ouvrirFiche({type:g,tmdb:+id" in js and "href=\"/" not in js)
    ui = "".join(re.findall(r">[^<>{}$]+<|\"[^\"]*\"|`[^`]*`", js))
    verifier("aucun émoji, aucun nom d'outil, aucune action ni bouton d'amélioration",
             not re.search(r"[\U0001F000-\U0001FAFF\u2600-\u27BF]", js + lire_app("sante.py")) and not re.search(r"sonarr|radarr|kodi|alldebrid|prowlarr|/w/action|POST|chercher mieux|meilleure version|data-a=\"(versions|ameliorer)", ui, re.I)
             and not re.search(r">\s*(Améliorer|Chercher|Remplacer|Télécharger)", js))
    spr = "".join(lire_app(n) for n in os.listdir(APP) if n.endswith((".js", ".html")))
    verifier("icônes du sprite existant", all('id="i-%s"' % i in spr for i in ("circle-check", "info", "list-checks", "chevron-right")))
    verifier("accent laiton, pas de couleur vive ajoutée", "var(--laiton)" in js and not re.search(r"#(?:f00|ff0000|0f0|00ff00)\b", js, re.I))
    verifier("Enfants : ni feuille ni requête de détail", "if(enf()||!NOMS[q]" in js)
    if shutil.which("node"):
        for n in ("sante.js", "sw.js"):
            q = subprocess.run(["node", "--check", os.path.join(APP, n)], capture_output=True, text=True)
            verifier("syntaxe de " + n, q.returncode == 0, q.stderr[-300:])
finally:
    shutil.rmtree(TMP, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
