# Exécuté SUR LA BOX : python3 -I - appliquer|retour|etat < rangee-demandes.py
# Ajoute (ou retire) la rangée d'accueil « En cours de téléchargement » en tête de skinvariables-shortcut-homewidgets.json (Arctic Fuse 3).
# Le chemin porte « reload=<propriété Home Demandes.Reload> » : le service de l'add-on change cette valeur quand l'affichage change,
# Kodi relit alors la rangée. Rangée vide = masquée par le skin.
import json, os, sys
F = "/storage/.kodi/userdata/profiles/home/addon_data/script.skinvariables/nodes/skin.arctic.fuse.3/skinvariables-shortcut-homewidgets.json"
GUID = "guid-demandes-encours"
ENTREE = {"label": "En cours de téléchargement", "icon": "",
          "path": "plugin://plugin.video.mes.demandes/?action=widget&reload=$INFO[Window(Home).Property(Demandes.Reload)]",
          "target": "videos", "guid": GUID, "widget_style": "Poster"}
w = json.load(open(F, encoding="utf-8"))
present = any(x.get("guid") == GUID for x in w)
if sys.argv[1] == "appliquer" and not present:
    w.insert(0, ENTREE)
elif sys.argv[1] == "retour" and present:
    w = [x for x in w if x.get("guid") != GUID]
elif sys.argv[1] == "etat":
    print("rangée :", "présente" if present else "absente", "| position", [x.get("guid") for x in w].index(GUID) if present else "-")
    sys.exit(0)
else:
    print("rien à faire (%s)" % ("déjà présente" if present else "déjà absente"))
    sys.exit(0)
json.dump(w, open(F + ".tmp", "w", encoding="utf-8"), indent=4, ensure_ascii=False)
os.replace(F + ".tmp", F)
print("rangée :", sys.argv[1])
