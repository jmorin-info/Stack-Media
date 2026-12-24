#!/usr/bin/env python3
"""mobile_flux.py : « Regarder ici » sur le téléphone = remux à la volée en HLS fMP4 (pwa-20261222, lot 4).

Conteneur media-mobile-flux (image media-dovi:1, CPU seulement, cpus 4 = quota 400 %, nice 10 ; AUCUN accès GPU : pas de /dev/dri, pas de VAAPI/ROCm,
aucun encodeur matériel). Reçoit les ordres de media-demandes seulement (jeton MOBILE_TOKEN, en-tête X-Mobile-Token), jamais d'accès direct d'un client.

 - vidéo COPIÉE (HEVC ou H.264, sans transcodage) ; audio converti en AAC stéréo ; sous-titres choisis selon les règles de langue de la maison, en WebVTT ;
 - Dolby Vision : la couche DV est retirée (NAL 62/63), l'image reste en HDR10 ou SDR selon l'iPhone ;
 - UN SEUL flux à la fois ; arrêt automatique après 120 s sans requête du lecteur ; ffmpeg est mis en pause (SIGSTOP) quand il a préparé plus de
   AVANCE_S secondes d'avance sur le lecteur (ni disque rempli, ni lecture inutile du cloud) puis repris ;
 - fichier lu en flux par ffmpeg (aucune copie intégrale du fichier source) ; segments écrits dans /work, effacés à l'arrêt.
Routes : POST /sonde, POST /demarrer, POST /arreter, GET /hls/<id>/<fichier>, GET /etat, GET /health."""
import hmac, json, os, re, shutil, signal, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mobile_lib as ml

E = os.environ
TOKEN = E.get("MOBILE_TOKEN", "")
TRAVAIL = "/work"
SANS_REQUETE_S = int(E.get("MOBILE_SANS_REQUETE_S", "600"))   # pwa-flux-20261223 : 120 -> 600 s (lecteur en pause 2 min : flux arrêté avant ; 10 min comme VLC)
AVANCE_S = int(E.get("MOBILE_AVANCE_S", "600"))
if len(TOKEN) < 32:
    sys.exit("MOBILE_TOKEN absent ou trop court : arrêt")

VERROU = threading.Lock()
FLUX = {}            # un seul : {"id", "proc", "dossier", "derniere", "chemin", "demande_seg", "pause", "debut"}
SONDES = {}          # cache : (chemin, taille, mtime) -> (instant, sonde)
SONDE_TTL = 86400


def log(m):
    print(time.strftime("%H:%M:%S ") + m, flush=True)


def sonde_cache(chemin):
    st = os.stat(chemin)
    k = (chemin, st.st_size, int(st.st_mtime))
    v = SONDES.get(k)
    if v and time.time() - v[0] < SONDE_TTL:
        return v[1]
    s = ml.sonde(chemin)
    for x in [x for x, (t, _) in SONDES.items() if time.time() - t > SONDE_TTL]:
        SONDES.pop(x, None)
    SONDES[k] = (time.time(), s)
    return s


def hevc_sans_entete(v):
    """pwa-flux-20261223 : HEVC dont l'en-tête (hvcC) ne contient pas VPS/SPS/PPS (23 octets = en-tête vide, fréquent en WEB-DL) :
    recopié en « hvc1 » (seule étiquette acceptée par l'iPhone en HLS), le flux n'est pas décodable -> « Regarder ici » non proposé, VLC lit l'original."""
    return bool(v) and v.get("codec_name") == "hevc" and int(v.get("extradata_size") or 0) <= 23


def analyser(chemin, langue_orig):
    r = ml.chemin_sur(chemin)
    info = sonde_cache(r)
    flux = info.get("streams") or []
    v = ml.video_principale(flux)
    ok, raison, note = ml.lisible_hls(v)
    if ok and hevc_sans_entete(v):   # pwa-flux-20261223
        ok, raison, note = False, "HEVC sans paramètres dans l'en-tête (Safari affiche une image noire)", ""
    # sous-titre externe : dossier de l'entrée de bibliothèque (le lien symbolique), pas celui du cloud
    dossier = os.path.dirname(chemin if not chemin.startswith("/data/trident/") else chemin.replace("/data/trident/", "/mnt/trident/", 1))
    pistes = ml.choisir_pistes(flux, langue_orig, dossier, os.path.basename(chemin))
    a = pistes["audio"]
    if ok and a is None:
        ok, raison = False, "aucune piste audio"
    d = ml.duree_s(info)
    taille = int((info.get("format") or {}).get("size") or 0)
    debit = int(float((info.get("format") or {}).get("bit_rate") or 0))
    return {"reel": r, "info": info, "flux": flux, "video": v, "lisible": ok, "raison": raison, "note": note, "pistes": pistes, "duree": d,
            "taille": taille, "debit": debit, "hdr": bool(v and ml.est_hdr(v)), "dv": ml.dv_profil(v) if v else None}


def resume(an):
    v, p = an["video"] or {}, an["pistes"]
    return {"lisible": an["lisible"], "raison": an["raison"], "note": an["note"], "duree_s": int(an["duree"]), "debit_bps": an["debit"],
            "video": "%s %sx%s%s" % (v.get("codec_name"), v.get("width"), v.get("height"), " HDR" if an["hdr"] else ""),
            "dv_profil": an["dv"], "audio": (p["audio"] or {}).get("tags", {}).get("title") if p["audio"] else None,
            "audio_langue": ((p["audio"] or {}).get("tags") or {}).get("language"), "choix": p["explication"],
            "sous_titres": bool(p["sous_titre"] or p["sous_titre_externe"])}


def arreter(raison="arrêt"):
    with VERROU:
        f = FLUX.pop("courant", None)
    if not f:
        return False
    try:
        if f["proc"].poll() is None:
            f["proc"].send_signal(signal.SIGCONT)
            f["proc"].terminate()
            try:
                f["proc"].wait(10)
            except subprocess.TimeoutExpired:
                f["proc"].kill()
    except OSError:
        pass
    shutil.rmtree(f["dossier"], ignore_errors=True)
    log("flux %s arrêté (%s)" % (f["id"], raison))
    return True


def commande(an, dossier):
    v, p = an["video"], an["pistes"]
    flux = an["flux"]
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-i", an["reel"]]
    sub_ext = p["sous_titre_externe"]
    if sub_ext:
        cmd += ["-i", sub_ext]
    cmd += ["-map", "0:%d" % v["index"], "-map", "0:%d" % p["audio"]["index"]]
    avec_st = bool(p["sous_titre"] or sub_ext)
    if p["sous_titre"]:
        cmd += ["-map", "0:%d" % p["sous_titre"]["index"]]
    elif sub_ext:
        cmd += ["-map", "1:0"]
    cmd += ["-c:v", "copy"]
    if v.get("codec_name") == "hevc":
        cmd += ["-tag:v", "hvc1"]
        if an["dv"]:      # couche Dolby Vision retirée : image HDR10 (ou SDR), jamais de couleurs fausses
            cmd += ["-bsf:v", "filter_units=remove_types=62|63"]
    cmd += ["-c:a", "aac", "-ac", "2", "-b:a", "192k", "-map_metadata", "-1", "-map_chapters", "-1"]
    if avec_st:
        cmd += ["-c:s", "webvtt", "-metadata:s:s:0", "language=fra" if (p["sous_titre"] is None or ml._lang(p["sous_titre"]) in ml.FR) else "language=eng",
                "-metadata:s:s:0", "title=" + ("Français" if (p["sous_titre"] is None or ml._lang(p["sous_titre"]) in ml.FR) else "English")]
    vsm = "v:0,a:0,s:0,sgroup:subs" if avec_st else "v:0,a:0"
    cmd += ["-f", "hls", "-hls_time", "6", "-hls_playlist_type", "event", "-hls_segment_type", "fmp4", "-hls_flags", "independent_segments",
            "-hls_fmp4_init_filename", "init.mp4", "-master_pl_name", "master.m3u8", "-var_stream_map", vsm,
            "-hls_segment_filename", os.path.join(dossier, "s%v_%05d.m4s"), os.path.join(dossier, "p%v.m3u8")]
    return cmd


def demarrer(chemin, langue_orig, titre=""):
    with VERROU:
        f = FLUX.get("courant")
        if f and f["proc"].poll() is None and time.time() - f["derniere"] < 20 and f["chemin"] != chemin:
            return {"ok": False, "message": "Un autre flux est déjà en cours (un seul à la fois) : réessaie dans une minute."}
    an = analyser(chemin, langue_orig)
    if not an["lisible"]:
        return {"ok": False, "message": "Format non lisible ici : " + an["raison"], "details": resume(an)}
    arreter("remplacé")
    ident = os.urandom(16).hex()
    dossier = os.path.join(TRAVAIL, ident)
    os.makedirs(dossier, mode=0o700)
    cmd = commande(an, dossier)
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    with VERROU:
        FLUX["courant"] = {"id": ident, "proc": proc, "dossier": dossier, "derniere": time.time(), "chemin": chemin, "demande_seg": 0, "pause": False,
                           "debut": time.time(), "titre": titre[:80], "master": master_infos(an)}
    log("flux %s démarré (%s) : %s" % (ident, resume(an)["choix"], os.path.basename(chemin)[:80]))
    # attend la première playlist (jusqu'à 90 s : ouverture d'un fichier AllDebrid distant)
    t0 = time.time()
    while time.time() - t0 < 90:
        if os.path.exists(os.path.join(dossier, "p0.m3u8")) and any(x.startswith("s0_") for x in os.listdir(dossier)):
            break
        if proc.poll() is not None:
            err = (proc.stderr.read() or b"").decode("utf-8", "replace")[-300:]
            arreter("échec ffmpeg")
            log("ffmpeg a échoué : " + err.replace("\n", " "))
            return {"ok": False, "message": "La préparation de la lecture a échoué (fichier illisible)."}
        time.sleep(0.4)
    return {"ok": True, "id": ident, "details": resume(an), "master": "master.m3u8"}


def master_infos(an):
    """Éléments que ffmpeg omet dans master.m3u8 en copie HEVC (CODECS, VIDEO-RANGE, débit réel) et noms lisibles des sous-titres."""
    v, p = an["video"], an["pistes"]
    codec = None
    if v.get("codec_name") == "hevc":
        prof = 2 if (v.get("pix_fmt") or "").endswith("10le") or "10" in str(v.get("profile") or "") else 1
        codec = "hvc1.%d.%d.L%d.B0" % (prof, 4 if prof == 2 else 6, int(v.get("level") or 153))
    rng = {"smpte2084": "PQ", "arib-std-b67": "HLG"}.get(v.get("color_transfer") or "", "SDR")
    fr = None
    try:
        a, b = (v.get("avg_frame_rate") or "0/1").split("/")
        fr = round(int(a) / int(b), 3) if int(b) else None
    except (ValueError, ZeroDivisionError):
        pass
    fr_st = p["sous_titre"]
    nom = "Français" if (fr_st is None or ml._lang(fr_st) in ml.FR) else "English"
    return {"codec": codec, "range": rng, "bw": int(an["debit"] or 8_000_000) + 200_000, "fps": fr, "st": nom, "lang": "fr" if nom == "Français" else "en"}


def reecrire_master(data, mi):
    s = data.decode("utf-8", "replace")
    s = re.sub(r'NAME="subtitle_0"', 'NAME="%s",LANGUAGE="%s",AUTOSELECT=YES' % (mi["st"], mi["lang"]), s)

    def stream_inf(m):
        l = m.group(0)
        l = re.sub(r"BANDWIDTH=\d+", "BANDWIDTH=%d" % mi["bw"], l, count=1)
        l = re.sub(r",AVERAGE-BANDWIDTH=\d+", "", l)
        if mi["codec"] and "CODECS=" not in l:
            cod = ',CODECS="%s,mp4a.40.2"' % mi["codec"]
            l = l.replace(",RESOLUTION", cod + ",RESOLUTION", 1) if ",RESOLUTION" in l else l + cod
        if "VIDEO-RANGE" not in l:
            l += ",VIDEO-RANGE=%s" % mi["range"]
        if mi["fps"] and "FRAME-RATE" not in l:
            l += ",FRAME-RATE=%s" % mi["fps"]
        return l
    return re.sub(r"#EXT-X-STREAM-INF:[^\n]*", stream_inf, s).encode()


def surveiller():
    while True:
        time.sleep(3)
        with VERROU:
            f = FLUX.get("courant")
        if not f:
            continue
        if time.time() - f["derniere"] > SANS_REQUETE_S:
            arreter("plus aucune requête du lecteur depuis %d s" % SANS_REQUETE_S)
            continue
        p = f["proc"]
        if p.poll() is not None:
            continue          # terminé (fin du film) : les segments restent servis jusqu'à l'inactivité
        try:
            fait = len([x for x in os.listdir(f["dossier"]) if x.startswith("s0_") and x.endswith(".m4s")])
        except OSError:
            continue
        avance = fait - f["demande_seg"]
        seuil = AVANCE_S // 6
        try:
            if avance > seuil and not f["pause"]:
                p.send_signal(signal.SIGSTOP)
                f["pause"] = True
            elif avance < seuil // 2 and f["pause"]:
                p.send_signal(signal.SIGCONT)
                f["pause"] = False
        except OSError:
            pass


TYPES = {".m3u8": "application/vnd.apple.mpegurl", ".m4s": "video/iso.segment", ".mp4": "video/mp4", ".vtt": "text/vtt"}


class H(BaseHTTPRequestHandler):
    server_version = "media-mobile-flux"
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *a):
        pass

    def rep(self, code, corps, type_="application/json", extra=None):
        b = corps if isinstance(corps, bytes) else json.dumps(corps, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        try:
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass        # le lecteur a fermé la connexion (changement de segment, arrêt)

    def autorise(self):
        return hmac.compare_digest((self.headers.get("X-Mobile-Token") or "").encode(), TOKEN.encode())

    def corps(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > 8192:
            raise ValueError
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        if self.path == "/health":
            return self.rep(200, {"ok": True})
        if not self.autorise():
            return self.rep(401, {"ok": False})
        if self.path == "/etat":
            f = FLUX.get("courant")
            return self.rep(200, {"actif": bool(f and f["proc"].poll() is None), "id": f and f["id"], "depuis_s": f and int(time.time() - f["debut"]),
                                  "inactif_s": f and int(time.time() - f["derniere"]), "pause": f and f["pause"]})
        m = re.fullmatch(r"/hls/([0-9a-f]{32})/([A-Za-z0-9_.]{1,60})", self.path.split("?")[0])
        if not m:
            return self.rep(404, {"ok": False})
        ident, nom = m.groups()
        f = FLUX.get("courant")
        if not f or f["id"] != ident:
            return self.rep(404, {"ok": False, "message": "flux terminé"})
        f["derniere"] = time.time()
        ext = os.path.splitext(nom)[1]
        if ext not in TYPES:
            return self.rep(404, {"ok": False})
        ms = re.match(r"s0_(\d+)\.m4s$", nom)
        if ms:
            f["demande_seg"] = max(f["demande_seg"], int(ms.group(1)))
        chemin = os.path.join(f["dossier"], nom)
        t0 = time.time()
        while not os.path.isfile(chemin) and time.time() - t0 < 40 and f["proc"].poll() is None:
            if f["pause"]:
                try:
                    f["proc"].send_signal(signal.SIGCONT)
                    f["pause"] = False
                except OSError:
                    pass
            time.sleep(0.25)
        if not os.path.isfile(chemin):
            return self.rep(404, {"ok": False})
        if ext in (".m4s", ".vtt"):          # segment en cours d'écriture : attendre qu'il soit stable
            for _ in range(20):
                a = os.path.getsize(chemin)
                time.sleep(0.15)
                if a == os.path.getsize(chemin) and (a > 0 or ext == ".vtt"):
                    break
        with open(chemin, "rb") as fh:
            data = fh.read()
        if nom == "master.m3u8" and f.get("master"):
            data = reecrire_master(data, f["master"])
        if ext == ".m3u8" and b"#EXT-X-START" not in data:   # pwa-flux-20261223 : liste « event » : sans cette ligne Safari peut commencer près de la fin préparée
            data = data.replace(b"#EXTM3U\n", b"#EXTM3U\n#EXT-X-START:TIME-OFFSET=0,PRECISE=YES\n", 1)
        self.rep(200, data, TYPES[ext])

    def do_POST(self):
        if not self.autorise():
            return self.rep(401, {"ok": False})
        try:
            c = self.corps()
            if self.path == "/sonde":
                an = analyser(c.get("chemin"), c.get("langue"))
                return self.rep(200, {"ok": True, "details": resume(an)})
            if self.path == "/demarrer":
                return self.rep(200, demarrer(c.get("chemin"), c.get("langue"), str(c.get("titre") or "")))
            if self.path == "/arreter":   # pwa-flux-20261223 : avec « id », n'arrête que CE flux (un arrêt en retard ne coupe plus le flux relancé)
                ident = c.get("id")
                if ident is not None:
                    f = FLUX.get("courant")
                    if not f or f["id"] != ident:
                        log("arrêt demandé pour un flux qui n'est plus en cours : ignoré")
                        return self.rep(200, {"ok": True, "arrete": False})
                return self.rep(200, {"ok": True, "arrete": arreter("demande")})
        except ml.Refus as e:
            return self.rep(200, {"ok": False, "message": "Refusé : %s" % e})
        except subprocess.TimeoutExpired:
            return self.rep(200, {"ok": False, "message": "Le fichier ne répond pas (délai dépassé)."})
        except (ValueError, KeyError, TypeError):
            return self.rep(400, {"ok": False})
        except Exception as e:
            log("erreur : %r" % (e,))
            return self.rep(500, {"ok": False})
        return self.rep(404, {"ok": False})


def main():
    os.makedirs(TRAVAIL, exist_ok=True)
    for d in os.listdir(TRAVAIL):          # restes d'un arrêt brutal
        shutil.rmtree(os.path.join(TRAVAIL, d), ignore_errors=True)
    threading.Thread(target=surveiller, daemon=True).start()
    s = ThreadingHTTPServer(("0.0.0.0", 8080), H)
    s.daemon_threads = True
    signal.signal(signal.SIGTERM, lambda *a: (arreter("arrêt du service"), os._exit(0)))
    log("media-mobile-flux prêt (CPU seulement)")
    s.serve_forever()


if __name__ == "__main__":
    main()
