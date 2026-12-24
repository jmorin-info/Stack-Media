#!/usr/bin/env python3
"""Construit l'arbre du profil Kodi « Enfants » (dossier ./arbre) à partir d'une copie du profil home.
Usage : construire.py DOSSIER_COPIE_HOME   (contient guisettings.xml et addon_data/... tels que sur la box)
Aucun secret n'est copié : la clé OMDb et les lecteurs « Demander » de TMDb Helper sont retirés.
Sont reliés (liens symboliques posés à l'installation) : Database, Thumbnails, sources.xml, passwords.xml -> profil home."""
import json, os, re, shutil, sys, copy
src = sys.argv[1]; ici = os.path.dirname(os.path.abspath(__file__)); out = os.path.join(ici, "arbre")
shutil.rmtree(out, ignore_errors=True)
def ecrire(rel, txt, mode=0o644):
    p = os.path.join(out, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(txt); os.chmod(p, mode)

# ---- listes intelligentes (genres Animation / Famille, sans classement R / NC-17 / 16+)
GENRES = ["Animation", "Family", "Famille", "Familial", "Kids", "Children"]
def vals(g): return "".join(f"<value>{x}</value>" for x in g)
SANS_F = ["R", "NC-17", "Rated 16", "Rated 18"]
SANS_S = ["TV-MA", "TV-14", "Rated 18", "Rated 16", "FR-18", "FR-16", "16", "Rated TV-MA"]
def xsp(typ, nom, extra, limite, tri, sens, sans):
    r = f'    <rule field="genre" operator="is">{vals(GENRES)}</rule>\n'
    r += "".join(f'    <rule field="mpaarating" operator="isnot"><value>{m}</value></rule>\n' for m in sans)
    r += extra
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>\n<smartplaylist type="{typ}">\n    <name>{nom}</name>\n'
            f'    <match>all</match>\n{r}    <limit>{limite}</limit>\n    <order direction="{sens}">{tri}</order>\n</smartplaylist>\n')
PL = "playlists/video/"
ecrire(PL + "kit-enfants-reprendre.xsp", xsp("movies", "Enfants : reprendre", '    <rule field="inprogress" operator="true"/>\n', 20, "lastplayed", "descending", SANS_F))
ecrire(PL + "kit-enfants-nouveautes.xsp", xsp("movies", "Enfants : nouveautés", "", 40, "dateadded", "descending", SANS_F))
ecrire(PL + "kit-enfants-a-voir.xsp", xsp("movies", "Enfants : à voir", '    <rule field="playcount" operator="is"><value>0</value></rule>\n', 40, "random", "ascending", SANS_F))
ecrire(PL + "kit-enfants-films.xsp", xsp("movies", "Enfants : tous les films", "", 1000, "sorttitle", "ascending", SANS_F))
ecrire(PL + "kit-enfants-series.xsp", xsp("tvshows", "Enfants : séries", "", 1000, "sorttitle", "ascending", SANS_S))
ecrire(PL + "kit-enfants-episodes.xsp", xsp("episodes", "Enfants : épisodes à reprendre", '    <rule field="inprogress" operator="true"/>\n', 20, "lastplayed", "descending", SANS_S))

# ---- réglages Kodi : VF, sans sous-titres, pas de suppression de fichiers
g = open(os.path.join(src, "guisettings.xml"), encoding="utf-8").read()
def setv(txt, sid, val):
    n = re.subn(r'(<setting id="%s"[^>]*>)[^<]*(</setting>)' % re.escape(sid), lambda m: m.group(1).replace(' default="true"', "") + val + m.group(2), txt)
    if n[1] == 0: sys.exit("réglage introuvable : " + sid)
    return n[0]
for sid, v in [("locale.audiolanguage", "French"), ("locale.subtitlelanguage", "none"), ("videoplayer.preferdefaultflag", "true"),
               ("filelists.allowfiledeletion", "false"), ("subtitles.languages", "French")]:
    g = setv(g, sid, v)
ecrire("guisettings.xml", g, 0o600)

# ---- Language Preference Manager : audio français, aucun sous-titre
l = open(os.path.join(src, "addon_data/service.languagepreferencemanager/settings.xml"), encoding="utf-8").read()
for sid, v in [("CustomAudio", "fre&gt;eng"), ("enableAudioOriginalPreflist", "false"), ("enableCondSub", "false"), ("enableSub", "false")]:
    l = setv(l, sid, v)
ecrire("addon_data/service.languagepreferencemanager/settings.xml", l)
shutil.copy(os.path.join(src, "addon_data/service.upnext/settings.xml"), os.path.join(out, "addon_data/service.upnext/settings.xml")) if os.path.exists(os.path.join(src, "addon_data/service.upnext/settings.xml")) and os.makedirs(os.path.join(out, "addon_data/service.upnext"), exist_ok=True) is None else None

# ---- TMDb Helper : aucun lecteur « Demander », aucune clé
t = open(os.path.join(src, "addon_data/plugin.video.themoviedb.helper/settings.xml"), encoding="utf-8").read()
t = "\n".join(x for x in t.split("\n") if not re.search(r'id="(default_player_\w+|omdb_apikey|\w*apikey\w*|\w*token\w*)"', x))
ecrire("addon_data/plugin.video.themoviedb.helper/settings.xml", t, 0o600)

# ---- Skin : réglages (Spotlight filtré) et rangées
s = open(os.path.join(src, "addon_data/skin.arctic.fuse.3/settings.xml"), encoding="utf-8").read()
def setstr(txt, sid, val):
    return re.sub(r'(<setting id="%s" type="string">)[^<]*(</setting>)' % re.escape(sid), lambda m: m.group(1) + val + m.group(2), txt, flags=re.I)
s = setstr(s, "HomeSwitcher.Home.Spotlight.Path", "special://profile/playlists/video/kit-enfants-nouveautes.xsp")
s = setstr(s, "HomeSwitcher.1101.Spotlight.Path", "special://profile/playlists/video/kit-enfants-nouveautes.xsp")
s = setstr(s, "HomeSwitcher.1102.Spotlight.Path", "special://profile/playlists/video/kit-enfants-series.xsp")
s = setstr(s, "HomeSwitcher.home.Spotlight.Label", "Pour toi")
s = setstr(s, "HomeSwitcher.1101.Spotlight.Label", "Nouveautés")
ecrire("addon_data/skin.arctic.fuse.3/settings.xml", s)

N = "addon_data/script.skinvariables/nodes/skin.arctic.fuse.3/"
def rang(label, path, style, guid): return {"label": label, "icon": "", "path": path, "target": "videos", "guid": guid, "widget_style": style}
P = "special://profile/playlists/video/"
widgets_home = [
    rang("Reprendre", P + "kit-enfants-reprendre.xsp", "Landscape", "guid-enf-0001"),
    rang("Nouveautés", P + "kit-enfants-nouveautes.xsp", "Poster", "guid-enf-0002"),
    rang("À voir ce soir", P + "kit-enfants-a-voir.xsp", "Poster", "guid-enf-0003"),
    rang("Séries", P + "kit-enfants-series.xsp", "Poster", "guid-enf-0004"),
    rang("Tous les films", P + "kit-enfants-films.xsp", "Poster", "guid-enf-0005"),
]
ecrire(N + "skinvariables-shortcut-homewidgets.json", json.dumps(widgets_home, ensure_ascii=False, indent=2))
ecrire(N + "skinvariables-shortcut-1101widgets.json", json.dumps([widgets_home[0], widgets_home[1], widgets_home[2], widgets_home[4]], ensure_ascii=False, indent=2))
ecrire(N + "skinvariables-shortcut-1102widgets.json", json.dumps([rang("Reprendre", P + "kit-enfants-episodes.xsp", "Landscape", "guid-enf-0011"), widgets_home[3]], ensure_ascii=False, indent=2))
ecrire(N + "skinvariables-shortcut-1101submenu.json", json.dumps([{"label": "Tous les films", "path": P + "kit-enfants-films.xsp", "target": "videos", "guid": "guid-enf-0021"}], ensure_ascii=False, indent=2))
ecrire(N + "skinvariables-shortcut-1102submenu.json", json.dumps([{"label": "Toutes les séries", "path": P + "kit-enfants-series.xsp", "target": "videos", "guid": "guid-enf-0022"}], ensure_ascii=False, indent=2))
hubs = json.load(open(os.path.join(src, N + "skinvariables-shortcut-hubs.json"), encoding="utf-8"))
ecrire(N + "skinvariables-shortcut-hubs.json", json.dumps([h for h in hubs if h["label"] in ("Films", "Séries")], ensure_ascii=False, indent=2))
sm = json.load(open(os.path.join(src, N + "skinvariables-shortcut-homesubmenu.json"), encoding="utf-8"))
ecrire(N + "skinvariables-shortcut-homesubmenu.json", json.dumps(sm[:1], ensure_ascii=False, indent=2))
sw = json.load(open(os.path.join(src, N + "skinvariables-shortcut-searchwidgets.json"), encoding="utf-8"))
ecrire(N + "skinvariables-shortcut-searchwidgets.json", json.dumps([w for w in sw if "TMDb" not in w["label"]], ensure_ascii=False, indent=2))
for f in ("powermenu", "ratingsmovies", "ratingstvshows", "ratingsepisodes"):
    shutil.copy(os.path.join(src, N + f"skinvariables-shortcut-{f}.json"), os.path.join(out, N + f"skinvariables-shortcut-{f}.json"))
print("arbre construit :", out)
