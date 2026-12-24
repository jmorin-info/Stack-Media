#!/usr/bin/env python3
"""test-images.py : essais hors ligne du téléchargement des images (kit.py images), avec des doublures de Docker et de Docker Hub.

    python3 -I tests/test-images.py        (aucun accès réseau, aucun appel à Docker)

Vérifie : registres de secours officiels essayés AVANT Docker Hub ; images seulement sur Docker Hub tirées en dernier ;
refus 429 -> miroir, puis attente annoncée et reprise ; échec final avec le conseil « docker login » ; disque plein et heure
fausse expliqués ; reprise (une image présente n'est jamais retéléchargée) ; surcharge image: dans compose.maison.yaml.
"""
import contextlib, importlib.util, io, json, os, sys, tempfile

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("kit", os.path.join(ICI, "kit.py"))
kit = importlib.util.module_from_spec(spec); spec.loader.exec_module(kit)

COMPOSE = """services:
  ntfy:
    image: binwiederhier/ntfy:v2.38.4@sha256:aaaa
  diun:
    image: crazymax/diun:4.34.0@sha256:bbbb
  radarr:
    image: lscr.io/linuxserver/radarr:7.0.3@sha256:cccc
  demandes:
    image: python:3.13.11-alpine3.23@sha256:dddd
  porte:
    image: python:3.13.11-alpine3.23@sha256:dddd
  trailers:
    image: media-trailers:actuel
networks:
  media-net: {}
"""
echecs = 0


def verifier(cond, msg):
    global echecs
    print(("   OK   " if cond else "   ÉCHEC ") + msg)
    if not cond:
        echecs += 1


class Doublure:
    """Docker et Docker Hub imités : présent = images déjà là ; regle(ref) -> (ok, classe)"""
    def __init__(self, presentes=(), regle=None, quota=(100, 100, 21600)):
        self.presentes, self.regle, self.quota, self.tirages, self.attentes = set(presentes), regle, quota, [], []

    def sh(self, *cmd, **kw):
        class R: pass
        r = R(); r.stdout = r.stderr = ""
        if cmd[:3] == ("docker", "image", "inspect"):
            r.returncode = 0 if cmd[3] in self.presentes else 1
        elif cmd[:3] == ("docker", "compose", "-p") and "config" in cmd:
            r.returncode = 0; r.stdout = "ntfy\ndiun\nradarr\ndemandes\nporte\n"   # trailers : hors profil
        else:
            r.returncode = 0
        return r

    def tirer(self, ref, delai=0):
        self.tirages.append(ref)
        bon, classe = self.regle(ref) if self.regle else (True, "")
        if bon:
            self.presentes.add(ref)
        return bon, classe, "" if bon else "erreur simulée (%s)" % classe


def lancer(d, attente_max=3600):
    w = tempfile.mkdtemp()
    open(os.path.join(w, "compose.yaml"), "w").write(COMPOSE)
    kit.P = {"etat": w, "pile": w}; kit.PILE = w
    kit.sh, kit.tirer, kit.quota_hub = d.sh, d.tirer, (lambda: d.quota)
    kit.ATTENTE_HUB_MAX, kit.ATTENTE_HUB_PAS = attente_max, 300
    kit.time.sleep = lambda s: d.attentes.append(s)
    sortie, code = io.StringIO(), None
    with contextlib.redirect_stdout(sortie):
        try:
            kit.cmd_images()
        except SystemExit as e:
            code = str(e)
    src = json.load(open(os.path.join(w, "images-sources.json"))) if os.path.exists(os.path.join(w, "images-sources.json")) else {}
    return sortie.getvalue(), code, src, w


hub = lambda r: kit.decomposer(r)[0] == "docker.io"
print("1. secours officiels d'abord, Docker Hub seulement pour ntfy, et en dernier")
d = Doublure()
out, code, src, _ = lancer(d)
verifier(code is None, "réussite")
verifier([r for r in d.tirages if hub(r)] == ["binwiederhier/ntfy:v2.38.4@sha256:aaaa"], "un seul tirage sur Docker Hub (ntfy) : %s" % [r for r in d.tirages if hub(r)])
verifier(d.tirages[-1].startswith("binwiederhier/ntfy"), "ntfy (Docker Hub seulement) tiré en dernier")
verifier(src["crazymax/diun:4.34.0@sha256:bbbb"] == "ghcr.io/crazy-max/diun:4.34.0@sha256:bbbb", "diun pris sur ghcr.io à la même empreinte")
verifier(src["python:3.13.11-alpine3.23@sha256:dddd"].startswith("public.ecr.aws/docker/library/python:"), "python pris sur public.ecr.aws")
verifier(not any("media-trailers" in r for r in d.tirages), "image locale (media-*) jamais tirée")
verifier("dont 1 tirage(s) sur Docker Hub" in out, "résumé annoncé")

print("2. reprise : rien n'est retéléchargé")
d2 = Doublure(presentes=d.presentes)
out, code, src2, _ = lancer(d2)
verifier(not d2.tirages and "déjà présentes" in out, "aucun tirage, message « déjà présentes »")

print("3. Docker Hub refuse (429) : miroir mirror.gcr.io à la même empreinte")
d = Doublure(regle=lambda r: (False, "limite") if hub(r) else (True, ""))
out, code, src, _ = lancer(d)
verifier(code is None and src["binwiederhier/ntfy:v2.38.4@sha256:aaaa"].startswith("mirror.gcr.io/binwiederhier/ntfy"), "ntfy pris sur le miroir")
verifier(not d.attentes, "aucune attente nécessaire")

print("4. tout refuse puis Docker Hub revient : attente ANNONCÉE puis reprise")
n = {"essais": 0}
def regle4(r):
    if hub(r) or r.startswith("mirror.gcr.io"):
        n["essais"] += 1
        return (n["essais"] > 4, "limite")
    return True, ""
d = Doublure(regle=regle4)
out, code, src, _ = lancer(d)
verifier(code is None, "réussite après attente")
verifier(len(d.attentes) >= 1 and all(a <= 300 for a in d.attentes), "attentes de 5 min au plus (%s)" % d.attentes)
verifier("PAUSE" in out and "Nouvel essai automatique à" in out and "Ce n'est PAS une panne" in out, "pause expliquée en clair")

print("5. refus pendant plus d'une heure : arrêt avec la marche à suivre")
d = Doublure(regle=lambda r: (False, "limite") if (hub(r) or r.startswith("mirror.gcr.io")) else (True, ""))
out, code, src, _ = lancer(d, attente_max=900)
verifier(code is not None and "docker login" in code and "Rien n'est perdu" in code, "message final : %s" % (code or "")[:90])
verifier(sum(d.attentes) == 900, "attente totale bornée (%d s)" % sum(d.attentes))
verifier(src.get("crazymax/diun:4.34.0@sha256:bbbb", "").startswith("ghcr.io"), "les images déjà tirées sont gardées (diun)")

print("6. disque plein et heure fausse : message qui dit quoi faire")
for classe, mot in (("disque", "disque est plein"), ("heure", "l'heure du serveur est fausse"), ("dns", "DNS")):
    d = Doublure(regle=lambda r, c=classe: (False, c))
    out, code, src, _ = lancer(d)
    verifier(code is not None and mot in code, "%s : %s" % (classe, (code or "")[:80]))

print("7. classement des erreurs réelles de docker pull")
for texte, attendu in (("Error response from daemon: toomanyrequests: You have reached your pull rate limit.", "limite"),
                       ("write /var/lib/docker/tmp/x: no space left on device", "disque"),
                       ("tls: failed to verify certificate: x509: certificate has expired or is not yet valid", "heure"),
                       ("dial tcp: lookup ghcr.io on 127.0.0.53:53: server misbehaving", "dns"),
                       ("manifest unknown: manifest unknown", "absente"),
                       ("net/http: TLS handshake timeout", "reseau")):
    verifier(kit.classer_erreur(texte) == attendu, "%s -> %s" % (texte[:50], attendu))

print("8. compose.maison.yaml : image du registre de secours pour chaque service concerné")
d = Doublure(); out, code, src, w = lancer(d)
lignes = "\n".join(kit.surcharges_images())
verifier("  demandes:\n    image: public.ecr.aws/docker/library/python:3.13.11-alpine3.23@sha256:dddd" in lignes
         and "  porte:\n    image: public.ecr.aws/docker/library/python:3.13.11-alpine3.23@sha256:dddd" in lignes,
         "demandes et porte (même image python) surchargés tous les deux, empreinte gardée")
verifier("  ntfy:" not in lignes, "ntfy (pris sur Docker Hub) non surchargé")
verifier("  radarr:" not in lignes, "radarr (lscr.io, pas Docker Hub) non surchargé")

print("\n%s" % ("TOUT EST VERT" if not echecs else "%d ÉCHEC(S)" % echecs))
sys.exit(1 if echecs else 0)
