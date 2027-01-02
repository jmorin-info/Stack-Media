#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validation STATIQUE de service.qui.regarde et des fichiers voisins (profils-box-20261224), sans box ni Kodi.
Contrôles : addon.xml (identifiant, version, points d'extension, fichiers cités), settings.xml et chaînes de langue (libellés
présents en français), fenêtre XML bien formée (textures présentes, identifiants attendus par fenetre.py, polices d'Arctic Fuse 3),
keymap bien formé (touche -> RunScript), compilation Python avec la grammaire de Python 3.11 (celui de Kodi 21 sous CoreELEC 21),
imports avec des bouchons des modules xbmc*, aucun émoji, aucune trace privée (adresses 10.0.0.x, prénoms, noms internes).
Option : QR_AF3=<dossier skin.arctic.fuse.3 3.7.5> compare les polices à la vraie liste du skin.
usage : python3 -I verifier-statique.py   (code 0 = tout est conforme)"""
import ast
import importlib
import os
import re
import sys
sys.dont_write_bytecode = True   # aucun __pycache__ dans le kit (il serait copié sur la box)
import xml.etree.ElementTree as ET

ICI = os.path.dirname(os.path.abspath(__file__))
QR = os.path.dirname(ICI)
KIT = os.path.dirname(QR)
ADDON = os.path.join(KIT, "service.qui.regarde")
FENETRE_XML = os.path.join(ADDON, "resources/skins/default/1080i/script-qui-regarde.xml")
MEDIA = os.path.join(ADDON, "resources/skins/default/media")
# polices d'Arctic Fuse 3 3.7.5 (1080i/Includes_Font.xml) utilisables par une fenêtre d'add-on
POLICES_AF3 = {"font_huge_bold", "font_head_bold", "font_midi_bold", "font_main_bold", "font_mini_bold", "font_tiny_bold",
               "font_huge", "font_head", "font_midi", "font_main", "font_mini", "font_tiny", "font_hint"}
# motifs privés : adresses 10.0.0.x, plus ceux du dépôt d'origine (installation/box/manifeste/motifs-prives.txt, jamais publié)
# et les noms donnés par QR_NOMS_PRIVES (liste séparée par des virgules, au moment du lancement : jamais écrits ici)
PRIVE = [r"\b10\.0\.0\.\d+"]
_MP = os.path.join(os.path.dirname(os.path.dirname(KIT)), "..", "installation", "box", "manifeste", "motifs-prives.txt")
if os.path.isfile(_MP):
    PRIVE += [l.strip().lstrip("~") for l in open(_MP, encoding="utf-8") if l.strip() and not l.startswith("#")]
PRIVE += [r"\b%s\b" % re.escape(n.strip()) for n in os.environ.get("QR_NOMS_PRIVES", "").split(",") if n.strip()]
EMOJI = re.compile("[\U0001F000-\U0001FFFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
ERREURS = []


def ok(m):
    print("  [OK] " + m)


def ko(m):
    print("  [KO] " + m)
    ERREURS.append(m)


def verif(cond, m):
    (ok if cond else ko)(m)


def fichiers(racine):
    for d, ds, fs in os.walk(racine):
        ds[:] = [x for x in ds if x != "__pycache__"]
        for f in fs:
            yield os.path.join(d, f)


print("== addon.xml")
a = ET.parse(os.path.join(ADDON, "addon.xml")).getroot()
verif(a.get("id") == "service.qui.regarde" == os.path.basename(ADDON), "identifiant = nom du dossier (service.qui.regarde)")
verif(re.fullmatch(r"\d+\.\d+\.\d+", a.get("version") or "") is not None, "version %s" % a.get("version"))
imp = {i.get("addon"): i.get("version") for i in a.iter("import")}
verif(imp.get("xbmc.python") == "3.0.0" and len(imp) == 1, "une seule dépendance : xbmc.python 3.0.0 (aucune bibliothèque externe)")
ext = {e.get("point"): e for e in a.iter("extension")}
verif(ext.get("xbmc.service") is not None and ext["xbmc.service"].get("start") == "login", "service démarré à la connexion du profil")
for p in ("xbmc.service", "xbmc.python.script"):
    lib = ext[p].get("library")
    verif(os.path.isfile(os.path.join(ADDON, lib)), "%s : %s présent" % (p, lib))
verif(os.path.isfile(os.path.join(ADDON, a.find(".//assets/icon").text)), "icône présente")
verif(a.find(".//summary[@lang='fr_FR']") is not None, "résumé en français")

print("== réglages et langues")
s = ET.parse(os.path.join(ADDON, "resources/settings.xml")).getroot()
libelles = {x.get(k) for x in s.iter() for k in ("label", "help") if x.get(k)} | {h.text for h in s.iter("heading")}
for lang in ("fr_fr", "en_gb"):
    po = open(os.path.join(ADDON, "resources/language/resource.language.%s/strings.po" % lang), encoding="utf-8").read()
    ids = set(re.findall(r'msgctxt "#(\d+)"', po))
    verif(libelles <= ids, "%s : les %d libellés des réglages existent" % (lang, len(libelles)))
    if lang == "fr_fr":
        vides = re.findall(r'msgctxt "#\d+"\nmsgid "[^"]*"\nmsgstr ""', po)
        verif(not vides, "fr_fr : toutes les chaînes sont traduites")
verif({x.get("id") for x in s.iter("setting")} == {"auto", "delai_auto", "adresse"}, "réglages : auto, delai_auto, adresse (aucun jeton)")

print("== fenêtre")
w = ET.parse(FENETRE_XML).getroot()
verif(w.tag == "window" and w.get("type") == "dialog", "fenêtre de type dialog")
ids = {c.get("id") for c in w.iter("control") if c.get("id")}
sys.path[:0] = [os.path.join(ICI, "bouchons"), os.path.join(ADDON, "resources", "lib"), ADDON]
os.environ.setdefault("QR_ADDON", ADDON)
import fenetre as F   # noqa: E402  (avec les bouchons)
attendus = {str(x) for x in (F.LISTE, F.FOND, F.PANNEAU, F.TITRE, F.SOUS_TITRE, F.PIED)}
verif(attendus <= ids, "identifiants attendus par fenetre.py présents (%s)" % ", ".join(sorted(attendus)))
verif(w.findtext("defaultcontrol") == str(F.LISTE), "focus initial sur la liste")
textures = {t.text for t in w.iter("texture") if t.text and not t.text.startswith("$INFO[")} | {t.get("diffuse") for t in w.iter("texture") if t.get("diffuse")}
manquantes = [t for t in textures if not os.path.isfile(os.path.join(MEDIA, t))]
verif(not manquantes, "textures présentes dans media/ (%d) %s" % (len(textures), manquantes or ""))
polices = {f.text for f in w.iter("font")}
af3 = os.environ.get("QR_AF3")
if af3:
    t = open(os.path.join(af3, "1080i/Includes_Font.xml"), encoding="utf-8").read()
    reelles = set(re.findall(r"<name>([^<]+)</name>", t))
    verif(polices <= reelles, "polices présentes dans le vrai Arctic Fuse 3 (%s)" % ", ".join(sorted(polices)))
else:
    verif(polices <= POLICES_AF3, "polices d'Arctic Fuse 3 (%s)" % ", ".join(sorted(polices)))
lst = next(c for c in w.iter("control") if c.get("id") == str(F.LISTE))
verif(lst.find("itemlayout").get("height") == str(F.LIGNE_H) == lst.find("focusedlayout").get("height"), "hauteur de ligne = %d (fenetre.py)" % F.LIGNE_H)
couleurs = {t.get("colordiffuse") for t in w.iter("texture")} | {t.text for t in w.iter("textcolor")}
verif("FFD4A54A" in couleurs and "FF15100A" in couleurs, "focus laiton #D4A54A, texte #15100A sur le laiton (direction de design)")
verif(not [x for x in w.iter("control") if x.get("type") in ("button", "radiobutton") and x.findtext("label") and "$" not in x.findtext("label")],
      "aucun bouton à libellé figé hors liste")

print("== keymap et fichiers voisins")
k = ET.parse(os.path.join(QR, "zz-qui-regarde.xml")).getroot()
touches = [(e.tag, (e.text or "").strip()) for e in k.findall("./global/keyboard/*")]
verif(touches == [("f7", "RunScript(service.qui.regarde)")], "keymap : F7 = RunScript(service.qui.regarde), section globale, clavier")
import json  # noqa: E402
m = json.load(open(os.path.join(QR, "menu-alimentation-entree.json"), encoding="utf-8"))
verif(m.get("path") == "RunScript(service.qui.regarde)" and m.get("guid"), "entrée du menu d'alimentation (JSON)")

print("== Python")
pys = [f for f in fichiers(ADDON) if f.endswith(".py")] + [os.path.join(QR, "patch-entete-qui-regarde.py")]
for f in pys:
    try:
        ast.parse(open(f, encoding="utf-8").read(), f, feature_version=(3, 11))
        compile(open(f, encoding="utf-8").read(), f, "exec")
        ok("compile (grammaire Python 3.11) : %s" % os.path.relpath(f, KIT))
    except SyntaxError as e:
        ko("%s : %s" % (f, e))
for mod in ("quiregarde", "fenetre", "service", "default"):
    try:
        importlib.import_module(mod)
        ok("import avec bouchons : %s" % mod)
    except Exception as e:
        ko("import %s : %r" % (mod, e))
interdits = re.compile(r"^\s*(import|from)\s+(requests|urllib3|six|simplejson|xbmcplugin)\b", re.M)
verif(not any(interdits.search(open(f, encoding="utf-8").read()) for f in pys), "aucune dépendance externe (bibliothèque standard + xbmc*)")
verif(not any(re.search(r"LoadProfile|System\.ProfileName|Profiles\.LoadProfile", open(f, encoding="utf-8").read()) for f in pys),
      "aucun changement de profil Kodi (LoadProfile absent)")

print("== contenu")
textes = [f for f in list(fichiers(ADDON)) + list(fichiers(QR)) if f.endswith((".py", ".xml", ".po", ".json", ".txt", ".md", ".html", ".css"))]
emo = [os.path.relpath(f, KIT) for f in textes if EMOJI.search(open(f, encoding="utf-8").read())]
verif(not emo, "aucun émoji %s" % (emo or ""))
for motif in PRIVE:
    r = re.compile(motif, re.I)
    trouve = [os.path.relpath(f, KIT) for f in textes if r.search(open(f, encoding="utf-8").read())]
    verif(not trouve, "aucune trace privée « %s » %s" % (motif, trouve or ""))
crlf = [os.path.relpath(f, KIT) for f in textes if b"\r\n" in open(f, "rb").read()]
verif(not crlf, "fins de ligne LF")

print()
print("VALIDATION STATIQUE : %s" % ("CONFORME" if not ERREURS else "%d ÉCART(S)" % len(ERREURS)))
sys.exit(1 if ERREURS else 0)
