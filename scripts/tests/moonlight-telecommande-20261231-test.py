#!/usr/bin/env python3
"""Essais du lot moonlight-telecommande-20261231, sans box ni réseau :
  barre de position (aller), détail et format des pistes, rechargement calme de « Mes demandes », mémoire de « Ton avis ? » abîmée, page (node).
usage : python3 -I scripts/tests/moonlight-telecommande-20261231-test.py   (code 0 = tout passe)"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, types
sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.abspath(__file__)); R = os.path.abspath(os.path.join(ICI, "..", ".."))
APP, KIT = os.path.join(R, "config", "demandes", "app"), os.path.join(R, "plan", "am6b", "kit")
TMP = tempfile.mkdtemp(prefix="moonlight-tele-"); FI = TMP + "/fiche-image.json"
os.environ.update(FICHE_IMAGE=FI, DATA=TMP)
sys.path.insert(0, APP); n = ko = 0


def ok(nom, c, detail=None):
    global n, ko
    n += 1
    if not c:
        ko += 1; print("  ÉCHEC  %s%s" % (nom, "" if detail is None else " : %r" % (detail,)))


# ---------------------------------------------------------------- serveur
import fiche_claire, telecommande as T
APPELS, BOX = [], {"pid": 1, "total": 7200}
def rpc(m, p=None, d=4):
    APPELS.append((m, p))
    return {"totaltime": {"hours": BOX["total"] // 3600, "minutes": BOX["total"] % 3600 // 60, "seconds": BOX["total"] % 60}} if m == "Player.GetProperties" else {}
tv = types.ModuleType("tv"); tv._ETAT = {"t": 9}; tv.rpc = rpc; tv.lecteur = lambda: (BOX["pid"], "video"); tv.Injoignable = type("Injoignable", (Exception,), {})
tv.sec = lambda t: (t or {}).get("hours", 0) * 3600 + (t or {}).get("minutes", 0) * 60 + (t or {}).get("seconds", 0)
sys.modules["tv"] = tv; T.CTX["log"] = lambda m: None
sauts = lambda: [p["value"] for m, p in APPELS if m == "Player.Seek"]
def aller(**k): APPELS.clear(); return T.commande_rc(dict(cmd="aller", **k))
r = aller(position=3725, duree=7200)
ok("aller à 1:02:05", r["ok"] and sauts() == [{"time": {"hours": 1, "minutes": 2, "seconds": 5, "milliseconds": 0}}], (r, sauts()))
for mauvais in (None, True, "60", 60.5, -1, [60], {"a": 1}, float("nan"), 7201, 10 ** 12):
    ok("position refusée : %r" % (mauvais,), not aller(position=mauvais)["ok"] and not sauts(), sauts())
ok("durée d'un autre film : rien ne bouge", not aller(position=60, duree=5000)["ok"] and not sauts())
ok("durée invalide refusée", not aller(position=60, duree="7200")["ok"] and not sauts())
ok("bout de la barre : le film n'est pas terminé", aller(position=7200, duree=7200)["position"] == 7195)
BOX["total"] = 0; ok("direct sans durée : refus", not aller(position=60)["ok"] and not sauts())
BOX.update(total=7200, pid=None); ok("rien en lecture : refus", not aller(position=60)["ok"] and not sauts()); BOX["pid"] = 1

p = T.piste({"index": 1, "language": "fra", "name": "VFF", "codec": "truehd_atmos", "channels": 8}, "audio", 1)
ok("piste audio T5a", p["libelle"] == "Français · TrueHD Atmos 7.1" and p["detail"] == "Piste 2 · VFF", p)
ok("DTS:X et DD+ Atmos", "DTS:X 7.1" in T.piste({"codec": "dtshd_ma_x_imax", "channels": 8}, "audio", 0)["libelle"] and "DD+ Atmos 5.1" in T.piste({"codec": "eac3_ddp_atmos", "channels": 6}, "audio", 0)["libelle"])
ok("pastilles T5a", T._qualite({}, {"codec": "truehd_atmos", "channels": 8}) == ["Atmos", "7.1"] and T._qualite({}, {"codec": "dtshd_ma_x", "channels": 8}) == ["DTS:X", "7.1"])
ok("pastilles R10 inchangées", T._qualite({}, {"codec": "truehd", "channels": 6, "name": "x"}) == ["TrueHD", "5.1"] and T._qualite({}, {"codec": "eac3", "channels": 6}) == ["DD+", "5.1"])
for nom in ("Le.Film.2020.srt", "/media/x/Film", "C:\\x", "fre", "fr-FR", "Français", ""):
    ok("nom sans intérêt ou nom de fichier caché : %r" % nom, T.piste({"language": "fre", "name": nom}, "st", 0)["detail"] == "Piste 1", T.piste({"language": "fre", "name": nom}, "st", 0))
ok("commentaire et Canada", "commentaire" in T.piste({"language": "eng", "name": "Commentary by X", "codec": "ac3"}, "audio", 0)["libelle"] and "Canada" in T.piste({"language": "fre", "name": "VFQ", "codec": "ac3"}, "audio", 0)["libelle"])
ok("drapeaux de Kodi", "forcés" in T.piste({"language": "fre", "isforced": True}, "st", 0)["libelle"] and "malentendants" in T.piste({"language": "fre", "isimpaired": True}, "st", 0)["libelle"])
S = lambda f, l, t="": {"format": f, "langue": l, "titre": t}; K = lambda l, t="": {"language": l, "name": t}
F = [S("PGS (image)", "fr-fr", "Full"), S("SRT (texte)", "eng", "SDH")]
ok("formats dans l'ordre", T.formats_st(F, [K("fre"), K("eng")]) == ["PGS", "SRT"])
ok("fichier à part en dernier", T.formats_st(F, [K("fre"), K("eng"), K("fre")]) == ["PGS", "SRT", "à part"])
ok("fichier à part en premier", T.formats_st(F, [K("fre"), K("fre"), K("eng")]) == ["à part", "PGS", "SRT"])
G = [S("PGS (image)", "fre"), S("PGS (image)", "fre")]
ok("ambigu : aucun format", T.formats_st(G, [K("fre")] * 3) == [""] * 3)
ok("les noms lèvent le doute", T.formats_st([S("PGS (image)", "fre", "Full")], [K("fre"), K("fre", "Full")]) == ["à part", "PGS"])
ok("langues différentes : aucun format", T.formats_st(F, [K("eng"), K("fre")]) == ["", ""])
ok("moins de pistes que le fichier : aucun format", T.formats_st(F, [K("fre")]) == [""] and T.formats_st([], [K("fre")]) == [""] and T.formats_st(F, []) == [])
ok("codes de langue équivalents", all(T._code_st(a) == T._code_st(b) for a, b in (("fra", "fr-fr"), ("el", "gre"), ("tha", "th"), ("zh-hant", "chi"), ("nb", "nor"), ("msa", "ms"), ("hin", "hi"), ("tel", "te"))),
   [(a, T._code_st(a)) for a in ("fra", "el", "tha", "zh-hant", "nb", "msa", "tel")])
json.dump({"titres": {"radarr:1:2": {"chemin": "/data/trident/films/A/Un.mkv", "image": {"sous_titres": F}}, "a": {"chemin": "/x/Deux.mkv", "image": {"sous_titres": F}},
                      "b": {"chemin": "/y/Deux.mkv", "image": {"sous_titres": G}}, "c": None}}, open(FI, "w"))
ok("fiche image retrouvée par nom de fichier", T.st_connus("smb://10.0.0.1/trident/films/A/Un.mkv") == F)
ok("deux fichiers du même nom, ou inconnu : rien", T.st_connus("smb://h/Deux.mkv") == [] == T.st_connus("smb://h/Non.mkv") == T.st_connus(None))
e = {"lecture": {"titre": "X", "audio_pistes": [{"index": 0, "libelle": "Français", "detail": "Piste 1 · X adulte"}], "st_pistes": []}}
enf = T.lecture_enfants(e)
ok("Enfants, titre caché : le nom des pistes aussi, cache intact", "detail" not in enf["lecture"]["audio_pistes"][0] and "detail" in e["lecture"]["audio_pistes"][0], enf)

# ---------------------------------------------------------------- box : rechargement calme
W = types.SimpleNamespace(conds={}, dossier="plugin://liste/", faits=[], tours=0, au_tour=lambda t: None)
x = types.ModuleType("xbmc")
class Monitor:
    def abortRequested(self): return False
    def waitForAbort(self, s): W.tours += 1; H[0] += s; W.au_tour(W.tours); return False
x.Monitor = Monitor; x.getInfoLabel = lambda i: W.dossier; x.executebuiltin = W.faits.append; x.log = lambda *a: None
x.LOGWARNING = x.LOGINFO = 1; x.getCondVisibility = lambda c: W.conds["calme" if "IsUpdating" in c else "ouverte"]
xa, xg, xv = types.ModuleType("xbmcaddon"), types.ModuleType("xbmcgui"), types.ModuleType("xbmcvfs")
xa.Addon = lambda *a: types.SimpleNamespace(getSetting=lambda k: "", getAddonInfo=lambda k: ""); xv.translatePath = lambda c: c
sys.modules.update(xbmc=x, xbmcaddon=xa, xbmcgui=xg, xbmcvfs=xv)
sp = importlib.util.spec_from_file_location("demandes_api", KIT + "/plugin.video.mes.demandes/demandes_api.py"); A = importlib.util.module_from_spec(sp); sp.loader.exec_module(A)
H = [0.0]; A.time = types.SimpleNamespace(time=lambda: H[0])
def rech(ouverte=True, calme=True, dossier="plugin://liste/", tour=lambda t: None, liste="plugin://liste/"):
    W.conds.update(ouverte=ouverte, calme=calme); W.dossier, W.tours, W.au_tour = dossier, 0, tour; W.faits.clear()
    return A.recharger(liste), list(W.faits)
ok("liste au repos : un seul rechargement", rech() == (True, ["Container.Refresh"]))
ok("vidéo lancée ou fenêtre quittée : rien", rech(ouverte=False) == (False, []))
ok("autre liste ouverte : rien", rech(dossier="plugin://autre/") == (False, []) and rech(liste="") == (False, []))
ok("Kodi recharge déjà sans fin : on renonce", rech(calme=False) == (False, []) and W.tours <= 41, W.tours)
ok("Kodi recharge puis se calme : on attend, puis un seul", rech(calme=False, tour=lambda t: W.conds.update(calme=t >= 5)) == (True, ["Container.Refresh"]) and W.tours >= 7, W.tours)
ok("film lancé pendant l'attente : rien", rech(calme=False, tour=lambda t: W.conds.update(ouverte=t < 3, calme=t >= 3)) == (False, []))
for f in ("main.py", "contexte.py"):
    s = open(KIT + "/plugin.video.mes.demandes/" + f, encoding="utf-8").read()
    ok("%s : plus de rechargement direct" % f, "Container.Refresh" not in s and "recharger(liste)" in s)

# ---------------------------------------------------------------- box : mémoire des notes
sys.path.insert(0, KIT + "/service.reperes.saut/resources/lib")
src = open(KIT + "/service.reperes.saut/resources/lib/note_fin.py", encoding="utf-8").read()
import ast, coupure
N = {"json": json, "os": os, "xbmcvfs": xv, "coupure": coupure, "FICHIER": TMP + "/n/notes.json"}
exec(compile(ast.Module([d for d in ast.parse(src).body if isinstance(d, ast.FunctionDef) and d.name in ("_lire", "_ecrire")], []), "note_fin", "exec"), N)
VIDE = {"posees": {}, "file": []}; NF = N["FICHIER"]
ok("pas de fichier : vide, rien de créé", N["_lire"]() == VIDE and not os.path.exists(TMP + "/n"))
N["_ecrire"]({"posees": {"1": 2}, "file": [{"tmdb": 1}]}); ok("écrit puis relu", N["_lire"]()["file"] == [{"tmdb": 1}] and os.listdir(TMP + "/n") == ["notes.json"])
for abime in (b'{"posees": {"1"', b"", b"\0" * 40, b"[1]", b"\xff\xfe\x80"):
    open(NF, "wb").write(abime); r = N["_lire"]()
    ok("mémoire abîmée %r : mise de côté" % abime[:12], r == VIDE and not os.path.exists(NF) and open(NF + ".abime", "rb").read() == abime)
os.remove(NF + ".abime") ; os.mkdir(NF)
try:
    N["_ecrire"](VIDE); leve = False
except OSError:
    leve = True
ok("écriture impossible : dite, pas avalée", leve)

# ---------------------------------------------------------------- page
rc = open(os.path.join(APP, "remote.js"), encoding="utf-8").read()
ok("en-tête : état de la box sous le titre, les deux boutons tiennent sur un téléphone", all(x in rc for x in (
    "#rc .rc-haut{display:grid;grid-template-columns:minmax(0,1fr)", "#rc .rc-lien{grid-area:2/1", "#rc .fermer{position:static;grid-row:1/3}")))
if shutil.which("node"):
    j = subprocess.run(["node", ICI + "/moonlight-telecommande-20261231/essais.js", APP], capture_output=True, text=True, timeout=100)
    ok("page (node)", j.returncode == 0, (j.stdout + j.stderr)[-1500:])
else:
    print("  sauté : node absent, essais de la page non faits")
shutil.rmtree(TMP, ignore_errors=True)
print("moonlight-telecommande : %d contrôles, %d échec(s)" % (n, ko)); sys.exit(1 if ko else 0)
