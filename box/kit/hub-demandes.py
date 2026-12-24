# Exécuté SUR LA BOX (python3 -I - appliquer|retour < hub-demandes.py) : active / désactive le hub 1103 « Mes demandes » d'Arctic Fuse 3.
import json, os, sys
N = "/storage/.kodi/userdata/profiles/home/addon_data/script.skinvariables/nodes/skin.arctic.fuse.3/"
F = N + "skinvariables-shortcut-hubs.json"
h = json.load(open(F))
for x in h:
    if x["window"] == "1103":
        if sys.argv[1] == "appliquer":
            x.update(label="Mes demandes", icon="special://skin/extras/icons/clipboard-list.png", path="ActivateWindow(1181)", disabled="")
        else:
            x.update(label="Personnalisation", icon="special://skin/extras/icons/shapes.png", path="", disabled="True")
json.dump(h, open(F, "w"), indent=4, ensure_ascii=False)
for nom, contenu in (("1103widgets", [{"label": "Mes demandes", "path": "plugin://plugin.video.mes.demandes/?action=liste", "target": "videos", "guid": "guid-demandes1", "widget_style": "Poster"}]),
                     ("1103submenu", [{"label": "Liste complète", "path": "plugin://plugin.video.mes.demandes/?action=liste", "target": "videos", "guid": "guid-demandes2"}])):
    p = N + "skinvariables-shortcut-%s.json" % nom
    if sys.argv[1] == "appliquer":
        json.dump(contenu, open(p, "w"), indent=4, ensure_ascii=False)
    elif os.path.exists(p):
        os.remove(p)
print("hub 1103 :", sys.argv[1])
