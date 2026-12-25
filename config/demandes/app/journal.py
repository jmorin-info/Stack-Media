"""pwa-suite-20261224 : remontée des erreurs JavaScript de la page vers le journal de la station (accord du coordinateur, 24/12).

POST /w/journal-erreur  {message, source, ligne, colonne, pile, page, appareil}
- stocké LOCALEMENT seulement : une ligne dans /data/erreurs-page.jsonl (tourne à 1 Mo, une génération gardée) + une ligne dans le journal
  du conteneur (« erreur page : … ») ; rien n'est envoyé à l'extérieur ;
- aucune donnée personnelle : ni adresse IP, ni profil, ni cookie ; l'appareil est résumé par la page (« iPhone · iOS 18.2 · Safari · page installée ») ;
- débit limité : 30 erreurs par 10 minutes pour toute la station, les doublons (même message et même endroit) comptés au lieu d'être réécrits.
"""
import json, os, re, threading, time

FICHIER = os.environ.get("ERREURS_PAGE", "/data/erreurs-page.jsonl")
MAX_OCTETS = 1_000_000
FENETRE, PLAFOND = 600, 30
_V = threading.Lock()
_ENV = []
_VUS = {}
LOG = [print]


def propre(x, n):
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", str(x or ""))[:n]
    s = re.sub(r"https?://[^/\s]+", "", s)                       # pas d'hôte (adresse de la maison ou de Tailscale) dans le journal
    s = re.sub(r"([?&](?:jeton|token|t|k|cle|key)=)[^&\s]+", r"\1…", s, flags=re.I)
    return s


def noter(c, maintenant=None):
    t = maintenant or time.time()
    e = {"quand": int(t), "message": propre(c.get("message"), 300), "source": propre(c.get("source"), 200),
         "ligne": int(c["ligne"]) if str(c.get("ligne", "")).isdigit() else None,
         "colonne": int(c["colonne"]) if str(c.get("colonne", "")).isdigit() else None,
         "pile": propre(c.get("pile"), 800), "page": propre(c.get("page"), 120), "appareil": propre(c.get("appareil"), 80)}
    if not e["message"]:
        return False, "vide"
    cle = (e["message"], e["source"], e["ligne"])
    with _V:
        while _ENV and t - _ENV[0] > FENETRE:
            _ENV.pop(0)
        if cle in _VUS and t - _VUS[cle][0] < FENETRE:
            _VUS[cle][1] += 1
            return True, "doublon"
        if len(_ENV) >= PLAFOND:
            return False, "plafond"
        _ENV.append(t)
        _VUS[cle] = [t, 1]
        for k in [k for k, v in _VUS.items() if t - v[0] > FENETRE]:
            del _VUS[k]
        try:
            if os.path.exists(FICHIER) and os.path.getsize(FICHIER) > MAX_OCTETS:
                os.replace(FICHIER, FICHIER + ".1")
            with open(FICHIER, "a", encoding="utf-8") as f:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        except OSError:
            pass
    LOG[0]("erreur page : %s (%s:%s) · %s · %s" % (e["message"][:160], e["source"][-60:], e["ligne"], e["page"], e["appareil"]))
    return True, "noté"


def route(h, meth, chemin):
    if chemin != "/w/journal-erreur":
        return False
    if meth != "POST":
        h.envoyer(405, {"erreur": "méthode"})
        return True
    if not h.exiger_web():
        return True
    if not (h.headers.get("X-Requested-With") == "demandes" and "json" in h.headers.get("Content-Type", "") and h.origine_ok()):
        h.envoyer(403, {"ok": False})
        return True
    c = h.corps_json() or {}
    ok, _ = noter(c if isinstance(c, dict) else {})
    h.envoyer(200, {"ok": ok})
    return True
