#!/usr/bin/python3 -I
# -*- coding: utf-8 -*-
"""ombi-theme-appliquer.py (22/12/2026) : pose scripts/ombi-theme.css comme « Custom CSS » d'Ombi par son API (clé lue dans la base d'Ombi, jamais affichée).
Ne change QUE le champ customCss de Paramètres > Personnalisation ; tous les autres réglages sont renvoyés tels quels.
  --simuler    compare le CSS en place et le fichier, n'écrit rien
  --appliquer  sauvegarde les réglages actuels (une seule fois : /var/lib/autre-service/sauvegardes/ombi-theme-20261222/customization-avant.json) puis pose le CSS
  --retour     remet le CSS d'avant (ombi-theme.css.avant du même dossier)"""
import json, sqlite3, sys, os, urllib.request

SAUV = "/var/lib/autre-service/sauvegardes/ombi-theme-20261222"
THEME = "/srv/media-stack/scripts/ombi-theme.css"


def cle():
    c = sqlite3.connect("file:/srv/media-stack/config/ombi/OmbiSettings.db?mode=ro", uri=True)
    return json.loads(c.execute("select Content from GlobalSettings where SettingsName='OmbiSettings'").fetchone()[0])["ApiKey"]


def api(methode, chemin, corps=None):
    r = urllib.request.Request("http://127.0.0.1:3579/api/v1/" + chemin, method=methode, data=None if corps is None else json.dumps(corps).encode(),
                               headers={"ApiKey": cle(), "Content-Type": "application/json", "Accept": "application/json"})
    t = urllib.request.urlopen(r, timeout=60).read()
    return json.loads(t) if t else None


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("--simuler", "--appliquer", "--retour"):
        sys.exit("usage : --simuler | --appliquer | --retour")
    cu = api("GET", "Settings/customization")
    if mode == "--retour":
        css = open(SAUV + "/ombi-theme.css.avant", encoding="utf-8").read()
    else:
        css = open(THEME, encoding="utf-8").read()
    print("CSS en place : %d caractères ; CSS visé : %d caractères ; %s" % (len(cu.get("customCss") or ""), len(css), "identiques" if (cu.get("customCss") or "") == css else "différents"))
    if mode == "--simuler" or (cu.get("customCss") or "") == css:
        return 0
    os.makedirs(SAUV, mode=0o700, exist_ok=True)
    if mode == "--appliquer" and not os.path.exists(SAUV + "/customization-avant.json"):
        json.dump(cu, open(SAUV + "/customization-avant.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.chmod(SAUV + "/customization-avant.json", 0o600)
    nouveau = dict(cu)
    nouveau["customCss"] = css
    api("POST", "Settings/customization", nouveau)
    ap = api("GET", "Settings/customization")
    diff = [k for k in set(cu) | set(ap) if cu.get(k) != ap.get(k)]
    print("champs modifiés : %s" % diff)
    return 0 if diff == ["customCss"] else 1


sys.exit(main())
