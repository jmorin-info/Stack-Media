#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Photo de profil (02/01/2027) : photos_profil.py par la vraie route de foyer.py (dossier temporaire, fausse requête), puis avatars.js sous node. Hors ligne."""
import base64, glob, json, os, struct, subprocess, sys, tempfile, types
RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); APP = RACINE + "/config/demandes/app"
T = tempfile.mkdtemp(prefix="photo-profil-"); os.environ["DEMANDES_ETAT"] = T + "/etat.db"; sys.path.insert(0, APP); sys.dont_write_bytecode = True
import foyer, photos_profil as PP
ok = ko = 0
def v(nom, c, d=""):
    global ok, ko
    ok += bool(c); ko += not c; print(("  ok  " if c else "  ÉCHEC  ") + nom + ("" if c else " : " + str(d)[:300]))
seg = lambda m, b: b"\xff" + bytes([m]) + struct.pack(">H", len(b) + 2) + b
def jpeg(w=320, h=320, extra=b"", corps=b"\x11" * 400):
    return b"\xff\xd8" + seg(0xE0, b"JFIF\0\1\1\0\0\1\0\1\0\0") + extra + seg(0xDB, b"\0" * 65) + seg(0xC0, struct.pack(">BHHB", 8, h, w, 1) + b"\1\x11\0") + seg(0xDA, b"\1\1\0\0\x3f\0") + corps + b"\xff\xd9"
url = lambda b: PP.PREFIXE + base64.b64encode(b).decode()
class H:
    def __init__(s, path, corps=None, impose=None, ent=None):
        s.path, s.c, s.imp, s.r = path, corps, impose, None
        s.headers = dict({"Content-Type": "application/json", "X-Requested-With": "demandes"}, **(ent or {})); s.client_address = ("127.0.0.1", 1)
    def exiger_web(s): return True
    def origine_ok(s): return True
    def profil_impose(s): return s.imp
    def corps_json(s, brut=False, maxi=65536):
        if len(json.dumps(s.c)) > maxi: raise ValueError("longueur")
        return s.c
    def envoyer(s, code, corps, type_="application/json", cache=None): s.r = (code, corps, type_, cache)
def req(meth, path, corps=None, qui="parent", **k):
    h = H(path, corps, **k); foyer.COURANT.qui = qui; foyer.COURANT.invite_perime = False
    assert foyer.route(h, meth, path.split("?")[0]) is True; return h.r
vue = lambda pid: next(p for p in foyer.vue_publique()["profils"] if p["id"] == pid)
P = "/w/profils/photo"
v("au départ : pas de photo, l'initiale", vue("parent")["photo"] == "" and req("GET", P + "?id=parent")[0] == 404)
r = req("POST", P, {"id": "parent", "photo": url(jpeg(extra=seg(0xE1, b"Exif\0\0GPS 48.85,2.35") + seg(0xFE, b"commentaire")))})
v("un adulte pose une photo", r[0] == 200 and r[1]["ok"] and len(r[1]["photo"]) == 10, r)
g = req("GET", P + "?id=parent&v=" + vue("parent")["photo"])
v("elle est rendue en JPEG, gardée longtemps à la bonne empreinte, jamais en cache partagé", g[0] == 200 and g[2] == "image/jpeg" and "immutable" in g[3] and "private" in g[3], g[2:])
v("lieu et commentaire retirés, image intacte", b"Exif" not in g[1] and b"commentaire" not in g[1] and g[1] == jpeg(), len(g[1]))
v("ancienne empreinte : pas de cache long", req("GET", P + "?id=parent&v=0000000000")[3] == "no-cache")
v("un profil enfant reçoit aussi sa photo, posée par un adulte", req("POST", P, {"id": "enfants", "photo": url(jpeg(200, 200))})[0] == 200 and vue("enfants")["photo"])
avant = vue("parent")["photo"]
for nom, x in (("PNG déguisé", PP.PREFIXE + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 99).decode()), ("SVG", "data:image/svg+xml;base64,PHN2Zz4="), ("base64 abîmé", PP.PREFIXE + "@@@"), ("trop grand", url(jpeg(4000, 4000))),
               ("trop petit", url(jpeg(8, 8))), ("trop lourd", url(jpeg(corps=b"\x11" * 160000))), ("coupé", url(jpeg()[:200])), ("page HTML", url(b"\xff\xd8<script>alert(1)</script>\xff\xd9")), ("nombre", 12), ("absent", None)):
    c = req("POST", P, {"id": "parent", "photo": x}); v("refusé : " + nom, c[0] == 400 and not c[1]["ok"] and vue("parent")["photo"] == avant, c)
for i in ("../../etc/passwd", "parent/../x", "", None, ["parent"]): v("identifiant refusé : %r" % (i,), req("POST", P, {"id": i, "photo": url(jpeg())})[0] in (400, 404))
v("profil inconnu : 404", req("POST", P, {"id": "personne", "photo": url(jpeg())})[0] == 404 and req("GET", P + "?id=../profils")[0] == 404)
v("refusé depuis Enfants (cookie, puis profil)", req("POST", P, {"id": "parent", "photo": ""}, impose="enfants")[0] == 403 and req("POST", P, {"id": "parent", "photo": ""}, qui="enfants")[0] == 403 and vue("parent")["photo"] == avant)
v("refusé sans l'en-tête de la page", req("POST", P, {"id": "parent", "photo": ""}, ent={"X-Requested-With": ""})[0] == 403)
import v102_foyer
h = H(P, {}, ent={"X-Profil": "inv-abc"}); v("refusé à un invité, d'office", v102_foyer.garde_invite(h) is True and h.r[0] == 403)
foyer.modifier({"action": "modifier", "id": "parent", "couleur": "prune"}); v("changer la couleur garde la photo", vue("parent")["photo"] == avant)
t = req("GET", "/api/tv/profil"); tv = {p["id"]: p["photo"] for p in t[1]["profils"]}; v("la TV reçoit pour chaque profil la même empreinte que la page", t[0] == 200 and tv["parent"] == avant != "" and all(vue(k)["photo"] == x for k, x in tv.items()), tv)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(APP)), "..", "plan/am6b/kit/service.qui.regarde/resources/lib")); import quiregarde as QR
c = req("POST", "/api/tv/profil", {"profil": "enfants", "par": "box"}, ent={"X-Requested-With": ""}); g = req("GET", "/api/tv/profil")
v("choix fait sur la TV : même réponse que la lecture, comprise par l'add-on de la box", c[0] == 200 and c[1] == g[1] and (QR.nettoyer(c[1]) or {}).get("profil") == "enfants", str(c)[:300])
r = req("POST", P, {"id": "parent", "photo": ""}); v("retour à l'initiale : photo et fichier retirés", r[0] == 200 and vue("parent")["photo"] == "" and not os.path.exists(T + "/profils/photos/parent.jpg") and req("GET", P + "?id=parent")[0] == 404)
v("aucun fichier temporaire laissé", not glob.glob(T + "/profils/**/*.tmp", recursive=True))
sv, pg = open(APP + "/serveur.py", encoding="utf-8").read(), open(APP + "/page.html", encoding="utf-8").read()
v("script servi, une fois dans la page", sv.count('STATIQUES["/avatars.js"]') == 1 and pg.count("/avatars.js?v=") == 1)
node = (glob.glob("/srv/media-stack/outils/venv-playwright/lib/python3*/site-packages/playwright/driver/node") or ["node"])[0]
n = subprocess.run([node, os.path.abspath(__file__)[:-3] + ".js", APP], capture_output=True, text=True, timeout=60); print(n.stdout, n.stderr[-600:], end=""); v("avatars.js et profils.js (node)", n.returncode == 0)
print("pwa-photo-profil : %d ok, %d échec(s)" % (ok, ko)); sys.exit(1 if ko else 0)
