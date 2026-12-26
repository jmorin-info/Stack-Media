#!/usr/bin/env python3
"""assistant-mesures-test.py (ia-autour-20261225, amélioration 2) : mesures de l'assistant, hors ligne.

Faux dossier Docker (journal json du conteneur media-demandes, rotation comprise), faux compteurs du relais, dossiers temporaires :
  - le collecteur compte règles / local / modèle, replis, « rien trouvé », temps médian et 95e centile ;
  - un second passage ne recompte pas les mêmes lignes (curseur) ;
  - aucune autre ligne du journal (texte possible) n'est recopiée ;
  - le relais : journal borné (3 fichiers au plus), compteur du jour (ok, refus, délai, démarrage à froid), dates en nombre.
Aucun réseau, aucun service, aucun modèle."""
import importlib.util, json, os, shutil, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = (OK + 1, KO) if cond else (OK, KO + 1)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else " : %s" % detail))


T = tempfile.mkdtemp(prefix="assistant-mesures-")
try:
    os.environ.update(INTEL_RACINE=T, INTEL_SORTIE=T + "/sortie", INTEL_ETAT=T + "/etat", INTEL_SANS_CHOWN="1",
                      ASSISTANT_DOCKER_CONTENEURS=T + "/docker", ASSISTANT_MESURES_RELAIS=T + "/relais/compteurs.json", ASSISTANT_MESURES=T + "/relais")
    os.makedirs(T + "/docker/abc")
    os.makedirs(T + "/docker/autre")
    os.makedirs(T + "/relais")
    json.dump({"Name": "/media-demandes"}, open(T + "/docker/abc/config.v2.json", "w"))
    json.dump({"Name": "/media-radarr"}, open(T + "/docker/autre/config.v2.json", "w"))
    J = lambda s: json.dumps({"log": s + "\n", "stream": "stdout", "time": "2026-12-25T10:00:00Z"}) + "\n"
    open(T + "/docker/abc/abc-json.log.1", "w").write(
        J("2026-12-25 09:00:00 assistant : intention=recherche source=regles redaction=- n=5 0.2 s")
        + J("2026-12-25 09:01:00 assistant : traduction : repli (le modèle est pris)")
        + J("2026-12-25 09:01:01 assistant : intention=recherche source=regles redaction=- n=0 0.3 s repli"))
    open(T + "/docker/abc/abc-json.log", "w").write(
        J("2026-12-25 10:00:00 assistant : intention=similaire source=modèle redaction=modèle n=4 6.6 s")
        + J("2026-12-25 10:05:00 assistant : intention=recherche source=local n=3 0.1 s")
        + J("2026-12-25 10:06:00 dispo : un film avec Tom Cruise")
        + J("2026-12-25 10:07:00 assistant : intention=ce_soir source=modèle redaction=- n=2 4.0 s")
        + J("2026-12-25 10:08:00 assistant : intention=recherche source=criteres redaction=code n=5 0.1 s"))
    open(T + "/docker/autre/autre-json.log", "w").write(J("2026-12-25 10:00:00 assistant : intention=x source=regles redaction=- n=1 9.0 s"))
    spec = importlib.util.spec_from_file_location("rel", os.path.join(SCRIPTS, "media-assistant-relais.py"))
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    R.compter("ok", 2.5, 0.1)
    R.compter("ok", 5.7, 4.0)
    R.compter("refus", raison="GPU occupé")
    R.compter("delai")
    R.compter("chauffe")
    c = json.load(open(T + "/relais/compteurs.json"))
    j = next(iter(c["jours"].values()))
    verifier("relais : compteur du jour (2 ok, 1 refus, 1 délai, 1 à froid, 1 préchauffage)",
             (j["appels"], j["ok"], j["refus"], j["delais"], j["froids"], j["chauffes"]) == (4, 2, {"GPU occupé": 1}, 1, 1, 1), j)
    verifier("relais : clé du jour = epoch de minuit (nombre)", all(k.isdigit() for k in c["jours"]) and isinstance(c["maj"], int))
    # le relais date son compteur du jour réel ; le reste de l'essai joue le 25/12/2026 : même jour pour les deux (rouge dès le 26/12 sinon)
    c["jours"] = {str(int(time.mktime((2026, 12, 25, 0, 0, 0, 0, 0, -1)))): j}
    json.dump(c, open(T + "/relais/compteurs.json", "w"))
    R.JOURNAL_MAX = 300
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        for i in range(60):
            R.log("ok : %d" % i)
    fs = sorted(f for f in os.listdir(T + "/relais") if f.startswith("relais.log"))
    verifier("relais : journal borné (3 fichiers au plus, rotation)", fs == ["relais.log", "relais.log.1", "relais.log.2"], fs)
    spec = importlib.util.spec_from_file_location("am", os.path.join(SCRIPTS, "intelligence", "assistant_mesures.py"))
    M = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.join(SCRIPTS, "intelligence"))
    spec.loader.exec_module(M)
    os.environ["INTEL_MAINTENANT"] = str(time.mktime((2026, 12, 25, 18, 0, 0, 0, 0, -1)))
    verifier("collecteur : passage réel", M.main(["--appliquer"]) == 0)
    s = json.load(open(T + "/sortie/assistant/mesures.json"))
    jour25 = lambda x: next(j for j in x["jours"] if j["date"] == "2026-12-25")
    d = jour25(s)
    verifier("6 demandes de la page (le journal d'un autre conteneur est ignoré)", d["demandes"] == 6, d)
    verifier("par source : règles 2, critères 1, local 1, modèle 2", d["par_source"] == {"regles": 2, "criteres": 1, "local": 1, "modele": 2}, d["par_source"])
    verifier("parts en % : 33 / 17 / 17 / 33", d["part_pct"] == {"regles": 33, "criteres": 17, "local": 17, "modele": 33}, d["part_pct"])
    verifier("1 repli, 1 « rien trouvé »", d["replis"] == 1 and d["rien_trouve"] == 1, d)
    verifier("temps médian et 95e centile des demandes", d["duree_demande_s"]["mediane"] == 0.25 and 5.0 < d["duree_demande_s"]["p95"] <= 6.6, d["duree_demande_s"])
    verifier("modèle : chiffres du relais repris (appels, médiane, à froid, refus, délais)",
             (d["modele"]["appels"], d["modele"]["froids"], d["modele"]["refus_total"], d["modele"]["delais_depasses"]) == (4, 1, 1, 1)
             and d["modele"]["mediane_s"] == 4.1, d["modele"])
    brut = open(T + "/etat/assistant-demandes.jsonl").read()
    verifier("aucun texte recopié (ni « Tom Cruise », ni « repli (le modèle »)", "Tom" not in brut and "le modèle est pris" not in brut and "Tom" not in json.dumps(s))
    verifier("dates en nombre dans la sortie", isinstance(d["jour"], int) and isinstance(s["genere"], int))
    M.main(["--appliquer"])
    s2 = json.load(open(T + "/sortie/assistant/mesures.json"))
    verifier("second passage : rien n'est compté deux fois (curseur)", jour25(s2)["demandes"] == 6, jour25(s2)["demandes"])
    open(T + "/docker/abc/abc-json.log", "a").write(J("2026-12-25 11:00:00 assistant : intention=recherche source=regles redaction=- n=2 0.2 s"))
    M.main(["--appliquer"])
    verifier("ligne nouvelle : comptée une fois", jour25(json.load(open(T + "/sortie/assistant/mesures.json")))["demandes"] == 7)
    verifier("simulation : n'écrit rien", M.main(["--simuler"]) == 0)
finally:
    shutil.rmtree(T, ignore_errors=True)
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
