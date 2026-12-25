#!/usr/bin/env python3
"""adresses-tailscale-test.py (liens-tailscale-20261225) : règles de controle-nuit.adresses_tailscale(), hors ligne (faux « tailscale »,
fausses réponses). Le vrai passage, sur les vraies adresses, est fait chaque nuit par media-controle-nuit (cette série n'a pas de réseau)."""
import importlib.util, json, os, sys

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("controle_nuit_ts", os.path.join(SCRIPTS, "controle-nuit.py"))
cn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cn)
sys.path.insert(0, SCRIPTS)
import lib_commun as lc
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = OK + bool(cond), KO + (not cond)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond else " : %s" % (detail,)))


def passe(etat="Running", ports=("8484", "3010", "2586", "7878"), reponses=None, code=0, service="active", http=("8480",), chemins=None):
    """-> (résultat noté, adresses sondées)."""
    vus = []
    serve = {"TCP": {**{p: {"HTTPS": True} for p in ports}, **{p: {"HTTP": True} for p in http}},
             "Web": {"st.exemple.ts.net:" + p: {"Handlers": (chemins or {}).get(p, {"/": {}})} for p in list(ports) + list(http)}}

    def ts(*a):
        if code:
            return code, ""
        return 0, {"status": json.dumps({"BackendState": etat}) if etat else "", "ip": "100.64.0.1\n", "serve": json.dumps(serve)}[a[0]]

    def sonder(schema, hote, port, ip, chemin):
        vus.append((schema, hote, port, ip, chemin))
        r = (reponses or {}).get(port, 200)
        return r.pop(0) if isinstance(r, list) else r
    cn.R.clear()
    cn.adresses_tailscale(tailscale=ts, sonder=sonder, service=lambda: service, attente=0)
    assert len(cn.R) == 1, cn.R
    return cn.R[0], vus


r, v = passe()
verifier("tout répond : ok, une sonde par adresse", r["ok"] and len(v) == 5 and "5 adresses" in r["detail"], (r, v))
verifier("HTTPS partout, HTTP seulement où il est servi en HTTP ; adresse prise dans « tailscale ip »",
         {x[0] for x in v if x[2] != "8480"} == {"https"} and [x[0] for x in v if x[2] == "8480"] == ["http"] and {x[3] for x in v} == {"100.64.0.1"})
r, _ = passe(reponses={"7878": 302, "3010": 401})
verifier("redirection ou accès refusé : le service est là", r["ok"], r)
r, _ = passe(reponses={"7878": 502, "2586": 0})
verifier("502 et silence : anomalie, ports nommés dans l'ordre", not r["ok"] and r["grave"] and "2586, 7878" in r["detail"], r)
r, v = passe(reponses={"7878": [502, 200]})
verifier("raté puis réussi (service qui redémarre) : pas d'alerte", r["ok"] and len(v) == 6, r)
r, _ = passe(ports=("3010", "2586"))
verifier("page plus servie par Tailscale : anomalie qui le dit", not r["ok"] and "la page (port 8484)" in r["detail"], r)
r, _ = passe(ports=(), http=())
verifier("plus aucune adresse servie : anomalie", not r["ok"] and r["grave"], r)
r, v = passe(chemins={"7878": {"/dossier": {}}})
verifier("adresse servie sous un chemin : ce chemin est sondé", ("https", "st.exemple.ts.net", "7878", "100.64.0.1", "/dossier") in v)
for nom, kw in (("« tailscale down »", {"etat": "Stopped"}), ("service arrêté", {"etat": None, "service": "inactive"}), ("Tailscale non installé", {"code": 127})):
    r, v = passe(**kw)
    verifier("%s : aucune alerte, aucune sonde" % nom, r["ok"] and not v, r)
for nom, kw in (("compte à reconnecter", {"etat": "NeedsLogin"}), ("service en échec", {"etat": None, "service": "failed"})):
    r, v = passe(**kw)
    verifier("%s : anomalie (pas un arrêt voulu)" % nom, not r["ok"] and r["grave"] and not v, r)
m = "• %s : sans réponse : port 8484" % r["nom"]
verifier("compté comme un vrai problème par la politique des notifications", lc.controles_urgents(m) == [r["nom"]])
import re
verifier("phrase simple prévue", "hors de la maison" in next(p for motif, p in lc.CONTROLES_SIMPLES if re.search(motif, r["nom"].lower())))
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
