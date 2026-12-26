#!/usr/bin/env python3
"""pwa-suite-20261224, lot Épisode et santé (26/12) : fiche d'un épisode (/w/serie/episodes, serie.py + serie.js) et « Santé de la médiathèque »
(/w/sante, sante.py + sante.js). Essai HORS LIGNE sur un dossier temporaire ; aucune requête, aucune donnée réelle.
Usage : python3 -I pwa-episode-sante-20261226-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, subprocess, sys, tempfile, types

A = [a for a in sys.argv[1:] if not a.startswith("--")]
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(A[0] if A else os.path.join(RACINE, "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:400]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire_app(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


D = tempfile.mkdtemp(prefix="pwa-episode-sante-")
F = D + "/fonctions"
os.makedirs(F + "/fiches")
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=F, SERIES_RELEVE=D + "/releve.json")
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
T = [1_700_000_000]


def ecrire(ch, d, brut=False):
    with open(ch, "w", encoding="utf-8") as h:
        h.write(d if brut else json.dumps(d))
    T[0] += 10
    os.utime(ch, (T[0], T[0]))   # une date différente à chaque écriture : le fichier est relu


try:
    ecrire(F + "/fiches/index.json", {"titres": [{"cle": "serie-9", "titre": "W", "enfants": False}, {"cle": "serie-8", "titre": "E", "enfants": True}]})
    import filtre_enfants as FE, sante, serie
    sys.modules["portail"] = types.SimpleNamespace(exclu=lambda g, t, *n: False, ok_enfants=lambda g, t: False)

    class H:
        def __init__(s, chemin, enfant=False, web=True):
            s.path, s.enfant, s.web, s.rep = chemin, enfant, web, None

        def profil_impose(s):
            return "enfants" if s.enfant else "parent"

        def exiger_web(s):
            return s.web

        def envoyer(s, code, corps, *a):
            s.rep = (code, FE.filtrer(s, corps))

    def get(mod, ch, **k):
        """Comme serveur.do_GET : la garde commune, puis le module."""
        h = H(ch, **k)
        c = ch.split("?")[0]
        if not FE.garde(h, c):
            assert mod.route(h, "GET", c) is True
        return h.rep

    # ---------------------------------------------------------------- épisodes
    E1 = {"e": 1, "etat": "au_niveau", "image": "2160p WEB Dolby Vision", "image_mesuree": True, "son": "DD+ Atmos 5.1", "langues": ["eng", "fre"], "langues_entendues": [], "st_fr": True,
          "st_fr_externe": False, "taille_go": 12.1}
    ft = lambda e: {t: (a, b) for t, a, b in serie.fiche_episode(e)["ft"]}
    f = ft(E1)
    verifier("épisode : les cinq lignes, dans l'ordre", [x[0] for x in serie.fiche_episode(E1)["ft"]] == ["Image", "Son", "Langues", "Sous-titres", "Taille"])
    verifier("épisode : mots de la page", f == {"Image": ("4K · Dolby Vision", "Streaming (WEB)"), "Son": ("Dolby Digital Plus Atmos 5.1", ""), "Langues": ("Français et VO (anglais)", ""),
                                               "Sous-titres": ("Français", "Dans le fichier"), "Taille": ("12,1 Go", "")}, f)
    f = ft(dict(E1, etat="dessous", image="720p Blu-ray", image_mesuree=False, son="Autre 2", langues=["fre"], langues_entendues=["fre"], st_fr_externe=True, taille_go=0.14))
    verifier("épisode : en dessous, non mesuré, écouté, sous-titres à part", f["Image"] == ("720p", "Blu-ray recompressé · En dessous du reste de la saison · D'après le nom du fichier")
             and f["Son"][0] == "Stéréo" and f["Langues"] == ("Français seulement", "Vérifié à l'écoute : français") and f["Sous-titres"][1] == "Dans un fichier à part" and f["Taille"][0] == "140 Mo", f)
    verifier("épisode : toutes les langues sont dites", ft(dict(E1, langues=["eng", "fre", "ger", "ita"]))["Langues"] == ("Français et VO (anglais, allemand)", "Aussi : italien"))
    x = serie.fiche_episode(dict(E1, langues=[], st_fr=False))
    verifier("épisode : langue inconnue signalée comme telle", x["langues_connues"] is False and ["Langues", "Langue non étiquetée", ""] in x["ft"] and ["Sous-titres", "Pas de sous-titres français", ""] in x["ft"], x)
    verifier("épisode absent, à venir ou illisible : pas de fiche", all(serie.fiche_episode(x) is None for x in ({"e": 1, "etat": "absent"}, {"e": 1, "etat": "absent_non_suivi"}, {"e": 1, "etat": "a_venir"}, {}, None, 3)))
    verifier("épisode : champs manquants ou d'un autre type", [t[0] for t in serie.fiche_episode({"e": 1, "etat": "au_niveau", "langues": "x", "taille_go": "y", "st_fr": None, "son": 3})["ft"]] in
             (["Image", "Son", "Langues"], ["Image", "Langues"]))
    verifier("image 4K large (bandes noires retirées) : 4K, comme la ligne de l'épisode", [serie.image_txt(x)[0] for x in ("1608p Remux", "1746p WEB Dolby Vision", "1080p WEB", "1072p", "718p TV")] ==
             ["4K", "4K · Dolby Vision", "1080p", "1080p", "720p"])
    REL = {"genere": "2026-12-25T20:10:14", "series": {"1": {"titre": "W", "tvdb": 5, "saisons": [{"saison": 1, "episodes": [E1, {"e": 2, "etat": "absent"}, "abîmé", {"e": "x"}]}]}, "2": {"titre": "E", "saisons": []}}}
    ecrire(D + "/releve.json", REL)
    serie.CTX["dispo"] = types.SimpleNamespace(titres_arr=lambda g: [{"id": 1, "tmdbId": 9}, {"id": 2, "tmdbId": 8}])
    c, r = get(serie, "/w/serie/episodes?tmdb=9&saison=1")
    verifier("route : les épisodes présents seulement", c == 200 and r["ok"] and list(r["episodes"]) == ["1"] and r["saison"] == 1 and r["releve"] == "2026-12-25 20:10", r)
    verifier("route : saison ou série inconnue, réponse claire", [get(serie, "/w/serie/episodes?tmdb=%s" % q)[1]["ok"] for q in ("9&saison=7", "777&saison=1")] == [False, False])
    verifier("route : paramètres refusés (400)", [get(serie, "/w/serie/episodes?" + q)[0] for q in ("", "tmdb=9", "tmdb=9&saison=x", "tmdb=x&saison=1")] == [400] * 4)
    verifier("route : identifiants exigés", get(serie, "/w/serie/episodes?tmdb=9&saison=1", web=False) is None)
    h = H("/w/serie/episodes?tmdb=9&saison=1")
    verifier("route : lecture seule", serie.route(h, "POST", "/w/serie/episodes") is False and h.rep is None)
    r = get(serie, "/w/serie/episodes?tmdb=9&saison=1", enfant=True)[1]
    verifier("Enfants : série refusée, aucune donnée", r.get("refuse") is True and "episodes" not in r and FE.SEUL.get("/w/serie/episodes") == "tv", r)
    verifier("Enfants : une série permise passe", not get(serie, "/w/serie/episodes?tmdb=8&saison=1", enfant=True)[1].get("refuse"))
    for m in ([], {"series": []}, 3, None, {"series": {"1": {"saisons": 4}}}, {"series": {"1": 7}}):
        ecrire(D + "/releve.json", m)
        c, r = get(serie, "/w/serie/episodes?tmdb=9&saison=1")
        verifier("relevé abîmé %s : jamais d'erreur" % json.dumps(m)[:40], c == 200 and r["ok"] is False and r["message"], r)
    for b in ("", "{"):
        ecrire(D + "/releve.json", b, True)
        verifier("relevé illisible %r" % b, get(serie, "/w/serie/episodes?tmdb=9&saison=1")[1]["ok"] is False)

    # ---------------------------------------------------------------- santé
    r = get(sante, "/w/sante")
    verifier("santé : fichier absent", r == (200, {"ok": True, "pret": False, "lignes": [], "message": "Pas encore de relevé."}), r)
    REP = [{"palier": 6, "libelle": "4K", "n": 110, "part": 10.2}, {"palier": 1, "libelle": "SD", "n": 0, "part": 0}, {"libelle": 4}, None]
    S = {"maj": 1798231228, "forme": "x", "lignes": [{"id": "place", "titre": "Place", "etat": "bon", "phrase": "Disque : 2 343 Go libres sur 5 998 le 4 janvier 2027 (2747 sur 4274).", "action": None, "part": 0.391,
         "part_libelle": "part libre", "tendance": {"points": 1.5, "sens": "hausse", "phrase": "+1,5 point depuis le 18 décembre."}}, {"titre": "Films", "etat": "nouveau", "phrase": "ok", "part": 7}, {"titre": "sans phrase"}, 5],
         "films": {"total": 1079, "image": REP, "son": REP}, "episodes": {"total": 4442, "image": REP, "son": "x"}, "semaine": {"phrases": ["9 films.", 3, " "]}, "attente": [{"phrase": "x"}], "tendance": {"phrases": ["Stable."]}}
    ecrire(F + "/sante.json", S)
    c, r = get(sante, "/w/sante?profil=parent")
    verifier("santé : lignes, état connu ou « inconnu », part bornée", r["pret"] and [(x["etat"], x["part"]) for x in r["lignes"]] == [("bon", 0.391), ("inconnu", 1)] and r["lignes"][0]["tendance"].startswith("+1,5"), r)
    verifier("santé : nombres lisibles, l'année n'est pas touchée", r["lignes"][0]["phrase"] == "Disque\u00a0: 2\u202f343\u00a0Go libres sur 5\u202f998 le 4 janvier 2027 (2\u202f747 sur 4\u202f274).", r["lignes"][0]["phrase"])
    verifier("santé : répartitions sans ligne vide", r["films"] == {"total": 1079, "image": [{"libelle": "4K", "n": 110, "part": 10.2}], "son": [{"libelle": "4K", "n": 110, "part": 10.2}]} and r["episodes"]["son"] == [], r["films"])
    verifier("santé : semaine et tendance ; la file d'attente n'est pas envoyée", r["semaine"] == ["9 films."] and r["tendance"] == ["Stable."] and "attente" not in r, r)
    r = get(sante, "/w/sante", enfant=True)[1]
    verifier("santé : vide pour Enfants", r == {"ok": True, "pret": False, "lignes": []}, r)
    verifier("santé : identifiants exigés, lecture seule", get(sante, "/w/sante", web=False) is None and sante.route(H("/w/sante"), "POST", "/w/sante") is False)
    for m in ([], 3, None, "x", {}, {"lignes": {}}, {"lignes": [[]], "films": 3, "episodes": []}, {"lignes": "x", "semaine": 4, "tendance": []}):
        ecrire(F + "/sante.json", m)
        c, r = get(sante, "/w/sante")
        verifier("santé abîmée %s : jamais d'erreur" % json.dumps(m)[:44], c == 200 and r["ok"] and r["pret"] is False and r["message"], r)
    for b in ("", "{\"lignes\": [", "[" * 5000):
        ecrire(F + "/sante.json", b, True)
        verifier("santé illisible (%d signes)" % len(b), get(sante, "/w/sante")[1]["pret"] is False)
    for champ in ("maj", "films", "episodes", "semaine", "tendance"):
        for v in (None, [], "x", {"phrases": 3, "image": 4, "total": "x"}, True):
            ecrire(F + "/sante.json", dict(S, **{champ: v}))
            c, r = get(sante, "/w/sante")
            if not (c == 200 and r["pret"] and json.dumps(r)):
                verifier("santé : champ %s = %r" % (champ, v), False, r)
    verifier("santé : un champ d'un autre type n'emporte pas le reste", True)

    # ---------------------------------------------------------------- branchement et page
    s, p, sw = lire_app("serveur.py"), lire_app("page.html"), lire_app("sw.js")
    verifier("serveur : import, route, fichier servi", re.search(r"^import sante\b", s, re.M) and 'sante.route(self, "GET", chemin)' in s and 'STATIQUES["/sante.js"]' in s)
    verifier("page : sante.js après retro.js", 0 < p.index("/retro.js?v=") < p.index("/sante.js?v="))
    verifier("cache de la page : version 73 ou plus", int(re.search(r'CACHE = "demandes-v(\d+)', sw).group(1)) >= 73)
    js, sj, oj = lire_app("sante.js"), lire_app("serie.js"), lire_app("options.js")
    verifier("section avant « Santé des fichiers », entrée sous « Plus »", 'getElementById("s-sante-f")' in js and 'dataset.mv="sante"' in js and "Santé de la médiathèque" in js)
    verifier("Enfants : ni section, ni entrée, ni requête", "body.enfants #s-sante-m,body.enfants #menu-plus" in js and "if(enf())return;const n=++seq" in js)
    verifier("fiche d'épisode : la ligne « Audio » n'est pas redite", 'class="ep-aud"' in oj and ".ep-aud" in sj and '"/w/serie/episodes' in sj.replace("`", '"'))
    ui = "".join(re.findall(r">[^<>{}$]+<|\"[^\"]*\"", js))
    verifier("aucun émoji, aucun nom d'outil, aucune action", not re.search(r"[\U0001F000-\U0001FAFF\u2600-\u27BF]", js + lire_app("sante.py")) and not re.search(r"sonarr|radarr|kodi|alldebrid|prowlarr|/w/action|POST|chercher mieux", ui, re.I))
    spr = "".join(lire_app(n) for n in os.listdir(APP) if n.endswith((".js", ".html")))
    verifier("icônes du sprite existant", all('id="i-%s"' % i in spr for i in ("circle-check", "info", "list-checks")))
    if shutil.which("node"):
        for n in ("sante.js", "serie.js", "options.js", "sw.js"):
            q = subprocess.run(["node", "--check", os.path.join(APP, n)], capture_output=True, text=True)
            verifier("syntaxe de " + n, q.returncode == 0, q.stderr[-300:])
finally:
    shutil.rmtree(D, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
