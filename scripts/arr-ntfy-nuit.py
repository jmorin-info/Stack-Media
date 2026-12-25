#!/usr/bin/env python3
"""arr-ntfy-nuit.py : heures calmes pour les connexions ntfy de Sonarr, de Radarr et de Prowlarr (chantier nuit-suites-20261223 ;
Prowlarr ajouté le 25/12/2026, liens-tailscale-20261225 : il publiait encore sur le téléphone, la règle « applis » le prévoyait déjà).

Sonarr et Radarr publient eux-mêmes sur ntfy (Paramètres > Connexions > « ntfy » : Manual Interaction, Health Issue, Upgrade,
Application Update). Ils n'ont pas d'heures calmes : ce script règle le SUJET de ces connexions d'après scripts/nuit_calme.py :
  - heures calmes (23:00 -> 07:30) : sujet « media-nuit » (pas d'abonnement sur le téléphone ; le bilan du matin les reprend) ;
  - en journée, ou si les heures calmes sont coupées (config/nuit-calme.off) : sujet habituel (NTFY_TOPIC, « media »).
Rien d'autre n'est modifié dans la connexion (événements, priorité, étiquettes, lien, jeton : le jeton reste masqué « ******** »
dans l'API et Sonarr / Radarr gardent celui qu'ils ont). Enregistrement avec forceSave=true : aucune notification d'essai.
Idempotent : n'écrit que si le sujet diffère. Lancé par media-arr-ntfy-nuit.timer (toutes les 30 min, dont 23:00 et 07:30 :
une bascule manquée se rattrape au passage suivant).

  --simuler    affiche le sujet actuel et le sujet voulu pour chaque connexion ; n'écrit rien
  --appliquer  règle le sujet voulu (journal court sur la sortie standard)
  --retour     remet le sujet habituel partout (à faire après avoir arrêté la minuterie)
Réseau : 127.0.0.1 seulement (Sonarr 8989, Radarr 7878, Prowlarr 9696). Aucune requête vers ntfy, la box ou Internet.
"""
import json, os, sys, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc   # noqa: E402
import nuit_calme         # noqa: E402

APPS = (("Sonarr", 8989, "SONARR_API_KEY"), ("Radarr", 7878, "RADARR_API_KEY"), ("Prowlarr", 9696, "PROWLARR_API_KEY"))
VERSION_API = {9696: "v1"}   # les autres : v3


def api(port, cle, chemin, methode="GET", corps=None):
    r = urllib.request.Request("http://127.0.0.1:%d/api/%s/%s" % (port, VERSION_API.get(port, "v3"), chemin), method=methode,
                               data=json.dumps(corps).encode() if corps is not None else None,
                               headers={"X-Api-Key": lc.env(cle), "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=20))


def connexions(port, cle, habituel):
    """Connexions ntfy de la pile (serveur ntfy du réseau media-net, sujet habituel ou de nuit)."""
    out = []
    for n in api(port, cle, "notification"):
        if n.get("implementation") != "Ntfy":
            continue
        f = {x["name"]: x for x in n.get("fields", [])}
        sujets = (f.get("topics") or {}).get("value") or []
        if "ntfy" in str((f.get("serverUrl") or {}).get("value", "")) and set(sujets) <= {habituel, nuit_calme.SUJET_NUIT} and sujets:
            out.append((n, f["topics"]))
    return out


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : arr-ntfy-nuit.py --simuler | --appliquer | --retour", file=sys.stderr)
        return 2
    habituel = lc.env("NTFY_TOPIC", "media")
    # notifs-20261223 : politique des notifications (lib_commun.POLITIQUE, règle « applis » : bilan de jour comme de nuit) -> sujet hors téléphone
    # toute la journée ; politique coupée (config/notifs-politique.off) : heures calmes seules, comme avant.
    voulu = habituel if a[0] == "--retour" else (lc.sujet_externe("applis") or nuit_calme.sujet(urgent=False) or habituel)
    erreurs = 0
    for nom, port, cle in APPS:
        try:
            for n, champ in connexions(port, cle, habituel):
                actuel = list(champ.get("value") or [])
                if actuel == [voulu]:
                    print("%s « %s » : sujet %s (inchangé)" % (nom, n["name"], voulu))
                    continue
                if a[0] == "--simuler":
                    print("%s « %s » : sujet %s -> %s (simulation, rien d'écrit)" % (nom, n["name"], ",".join(actuel), voulu))
                    continue
                champ["value"] = [voulu]
                r = api(port, cle, "notification/%d?forceSave=true" % n["id"], "PUT", n)
                apres = next((x.get("value") for x in r.get("fields", []) if x["name"] == "topics"), None)
                ok = apres == [voulu]
                erreurs += 0 if ok else 1
                print("%s « %s » : sujet %s -> %s%s" % (nom, n["name"], ",".join(actuel), voulu, "" if ok else " : ÉCHEC (relu %s)" % apres))
        except Exception as e:
            erreurs += 1
            print("%s : illisible (%s)" % (nom, type(e).__name__), file=sys.stderr)
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
