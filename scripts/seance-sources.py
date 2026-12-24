#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""seance-sources.py (19/12/2026) : sources HAUTE QUALITÉ de la « Séance de la semaine », avant YouTube.

Lit /srv/media/library/seance/.travail/candidats.json (écrit par seance-semaine.py --candidats, dans l'ordre des goûts), cherche chaque
film sur The Digital Theater (bandes-annonces prévues pour le home-cinéma : 4K HEVC 10 bits à haut débit, DTS-HD MA / TrueHD 5.1-7.1),
par l'API publique WordPress du site (pages « Titre (année) »), choisit la meilleure ligne du tableau (définition, nombre de canaux,
bande-annonce plutôt que teaser, la plus récente, son sans perte, HEVC 10 bits) et la télécharge par seance-wetransfer.js (navigateur
complet, comme un visiteur). UN téléchargement à la fois, pauses de 20 à 40 s, arrêt sur un défi anti-robot.
Les fichiers sont NON FIABLES : rangés dans .travail/sources/ (dossier neuf), jamais exécutés ; ffprobe dans le conteneur sans réseau
(seance-semaine.py --appliquer). Conditions du site relues le 19/12 : téléchargement d'une copie pour un usage personnel, non commercial.
Usage : seance-sources.py --simuler | --appliquer   (aucun secret utilisé)."""
import datetime, html, json, os, random, re, shutil, stat, subprocess, sys, tempfile, time, unicodedata, urllib.parse, urllib.request

RACINE = "/srv/media/library/seance"
TRAVAIL = os.path.join(RACINE, ".travail")
SOURCES = os.path.join(TRAVAIL, "sources")
# revue-pm I-1 : le script tourne sous l'utilisateur « media », confiné par systemd-run (seance-semaine.sh), avec ses copies sous /opt/media-navigateur/bin
JS = os.environ.get("SEANCE_JS", "/opt/media-navigateur/bin/seance-wetransfer.js")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
MAX_DL = int(os.environ.get("SEANCE_MAX_SOURCES", "7"))
PLAFOND = int(float(os.environ.get("SEANCE_SOURCES_GO", "10")) * 1024 ** 3)


# revue-pm I-1 : domaine STRICT (we.tl, wetransfer.com et ses sous-domaines exacts) ; « evilwetransfer.com » ou « wetransfer.com.evil.fr » sont refusés
RE_LIEN = re.compile(r"https://(?:we\.tl|(?:[a-z0-9-]+\.)*wetransfer\.com)/[^\s\"'<>]+", re.I)


def lien_ok(u):
    try:
        h = (urllib.parse.urlsplit(u).hostname or "").lower()
        port = urllib.parse.urlsplit(u).port
    except ValueError:
        return False
    return bool(RE_LIEN.fullmatch(u)) and port in (None, 443) and (h == "we.tl" or h == "wetransfer.com" or h.endswith(".wetransfer.com"))


def log(m):
    print(time.strftime("%H:%M:%S ") + m, flush=True)


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def wp(chemin):
    r = urllib.request.Request("https://thedigitaltheater.com/wp-json/wp/v2/" + chemin, headers=UA)
    return json.load(urllib.request.urlopen(r, timeout=30))


def page_dt(c):
    """Page « Titre (année) » du site pour ce titre, ou None."""
    annee = c.get("annee")
    for titre in [t for t in (c.get("titre_orig"), c.get("titre")) if t]:
        try:
            res = wp("pages?search=%s&per_page=10&_fields=id,link,title,content" % urllib.parse.quote(titre))
        except Exception as e:  # noqa
            log("   recherche The Digital Theater : %s" % type(e).__name__); return None
        time.sleep(2)
        for p in res:
            t = html.unescape(p["title"]["rendered"])
            m = re.match(r"(.*?)\s*\((\d{4})\)", t)
            if not m:
                continue
            if norm(m.group(1)) == norm(titre) and (not annee or abs(int(m.group(2)) - int(annee)) <= 1):
                return p
    return None


def lignes(p):
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", p["content"]["rendered"], re.S):
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", x))).strip() for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
        lien = next((u for u in re.findall(r"href=\"(https://[^\"]+)\"", tr) if lien_ok(html.unescape(u))), None)
        if len(cells) < 4 or not lien:
            continue
        nom, video, audio, fmt = cells[:4]
        m = re.search(r"(\d{3,4})\s*[×x]\s*(\d{3,4})", nom)
        larg = int(m.group(1)) if m else 0
        canaux = 8 if re.search(r"7\.1", audio) else 6 if re.search(r"5\.1", audio) else 2
        num = max([int(x) for x in re.findall(r"(?:Trailer|Teaser)\s*(\d+)", nom, re.I)] + [0])
        out.append({"nom": nom, "video": video, "audio": audio, "format": fmt, "lien": lien, "largeur": larg, "canaux": canaux,
                    "sans_perte": bool(re.search(r"DTS-HD|TrueHD|Atmos|PCM|LPCM", audio, re.I)), "hevc10": bool(re.search(r"HEVC.*10", video)),
                    "bande_annonce": not re.search(r"teaser|spot|clip|featurette", nom, re.I), "final": bool(re.search(r"final", nom, re.I)), "num": num,
                    "dv": bool(re.search(r"dolby vision|\bDV\b", nom + video, re.I)), "hdr": bool(re.search(r"HDR", nom + video))})
    return out


def meilleure(ls):
    ls = [x for x in ls if x["format"].upper() in ("MKV", "MP4") and x["largeur"] >= 1900]
    if not ls:
        return None
    return max(ls, key=lambda x: (x["largeur"] >= 3800, x["canaux"] >= 6, x["bande_annonce"], x["final"], x["num"], x["hdr"] or x["dv"], x["sans_perte"], x["hevc10"]))


def main(simuler):
    cands = json.load(open(os.path.join(TRAVAIL, "candidats.json"), encoding="utf-8")).get("candidats", [])
    os.makedirs(SOURCES, exist_ok=True)
    etat_f = os.path.join(TRAVAIL, "sources.json")
    etat = json.load(open(etat_f, encoding="utf-8")) if os.path.exists(etat_f) else {}
    total, n = sum(os.path.getsize(os.path.join(SOURCES, f)) for f in os.listdir(SOURCES)), 0
    for c in cands:
        if c["type"] != "movie":
            continue
        if n >= MAX_DL:
            break
        cle = c["cle"]
        if cle in etat and os.path.exists(os.path.join(SOURCES, etat[cle].get("fichier", "-"))):
            log("%s : source déjà présente (%s)" % (c["titre"], etat[cle]["fichier"])); n += 1; continue
        p = page_dt(c)
        if not p:
            log("%s : pas de page The Digital Theater" % c["titre"]); continue
        ls = lignes(p)
        b = meilleure(ls)
        if not b:
            log("%s : page %s sans ligne exploitable" % (c["titre"], p["link"])); continue
        log("%s : %s | %s | %s -> %s" % (c["titre"], b["nom"], b["video"], b["audio"], b["lien"]))
        if simuler:
            n += 1; continue
        if total > PLAFOND:
            log("plafond des sources atteint : arrêt"); break
        q = tempfile.mkdtemp(prefix=".q-", dir=SOURCES)   # revue-pm I-1 : dossier NEUF (0700, nom imprévisible) à chaque téléchargement
        try:
            r = subprocess.run(["node", JS, b["lien"], q], capture_output=True, text=True, timeout=3600)
        except subprocess.TimeoutExpired:
            log("   délai dépassé"); shutil.rmtree(q, ignore_errors=True); continue
        sortie = (r.stdout + r.stderr).strip().splitlines()
        if r.returncode == 4:
            log("   DÉFI ANTI-ROBOT sur WeTransfer : arrêt du site (jamais contourné)"); shutil.rmtree(q, ignore_errors=True); break
        fs = [f for f in os.listdir(q) if not f.startswith(".")]
        if r.returncode != 0 or not fs:
            log("   échec (%s)" % (sortie[-1][:160] if sortie else r.returncode)); shutil.rmtree(q, ignore_errors=True); time.sleep(10); continue
        f = fs[0]
        st = os.lstat(os.path.join(q, f))
        if not stat.S_ISREG(st.st_mode) or os.path.splitext(f)[1].lower() not in (".mkv", ".mp4", ".mov") or st.st_size < 20 * 1024 * 1024:
            log("   fichier reçu refusé (type, extension ou taille) : %s" % f[:60]); shutil.rmtree(q, ignore_errors=True); continue
        dest = re.sub(r"\W", "_", cle) + os.path.splitext(f)[1].lower()
        os.replace(os.path.join(q, f), os.path.join(SOURCES, dest))
        shutil.rmtree(q, ignore_errors=True)
        sz = os.path.getsize(os.path.join(SOURCES, dest)); total += sz; n += 1
        etat[cle] = {"fichier": dest, "nom_origine": f, "page": p["link"], "ligne": b, "telecharge_le": datetime.datetime.now().isoformat(timespec="seconds"),
                     "provenance": "The Digital Theater (%s), lien WeTransfer de la page" % p["link"]}
        json.dump(etat, open(etat_f, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        log("   reçu : %s (%.0f Mo)" % (dest, sz / 1e6))
        time.sleep(random.randint(20, 40))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer"):
        sys.exit("usage : seance-sources.py --simuler | --appliquer")
    sys.exit(main(sys.argv[1] == "--simuler"))
