#!/usr/bin/env python3
"""mobile_conv.py : « Version mobile » = conversion d'UN fichier en MP4 1080p H.264 (pwa-20261222, lot 4).

Lancé par scripts/mobile-worker.py dans un conteneur jetable (image media-dovi:1, sans réseau, CPU seulement : docker --cpus 8 = quota 800 %, nice 15 ;
aucun GPU, aucun VAAPI/ROCm). Un seul travail à la fois (le worker les enchaîne).
  python3 mobile_conv.py /mob/file/<id>.json [--limite SECONDES]
Entrée : ticket JSON {id, chemin (vu dans le conteneur), langue, titre, nom}. Sortie : /out/<id>.mp4 (faststart, AAC stéréo, sous-titres FR mov_text,
nom de fichier propre donné au téléchargement par media-demandes), état dans /mob/etat/<id>.json (progression lue par la PWA).
Source HDR (PQ/HLG) : réduite à 1080p PUIS convertie en SDR BT.709 (tone mapping « hable », CPU) pour des couleurs justes en H.264 8 bits."""
import json, os, re, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mobile_lib as ml

ETAT = "/mob/etat"


def ecrire_etat(ident, **kw):
    p = "%s/%s.json" % (ETAT, ident)
    try:
        d = json.load(open(p))
    except (OSError, ValueError):
        d = {}
    d.update(kw)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, p)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    limite = None
    if "--limite" in sys.argv:
        limite = int(sys.argv[sys.argv.index("--limite") + 1])
        args = [a for a in args if a != str(limite)]
    t = json.load(open(args[0]))
    ident = t["id"]
    if not re.fullmatch(r"[0-9a-f]{32}", ident):
        sys.exit(2)
    try:
        r = ml.chemin_sur(t["chemin"])
        info = ml.sonde(r)
        flux = info.get("streams") or []
        v = ml.video_principale(flux)
        if not v:
            raise ml.Refus("aucune piste vidéo")
        if ml.dv_profil(v) == 5:
            raise ml.Refus("Dolby Vision profil 5 : conversion impossible sans couleurs fausses")
        dossier = os.path.dirname(t["chemin"].replace("/data/trident/", "/mnt/trident/", 1))
        p = ml.choisir_pistes(flux, t.get("langue"), dossier, os.path.basename(t["chemin"]))
        if p["audio"] is None:
            raise ml.Refus("aucune piste audio")
        duree = ml.duree_s(info)
        if limite:
            duree = min(duree, limite)
        sortie = "/out/%s.mp4" % ident
        cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-progress", "pipe:1", "-nostats"]
        cmd += ["-i", r]
        ext = p["sous_titre_externe"]
        if ext:
            cmd += ["-i", ext]
        hdr = ml.est_hdr(v)
        h = int(v.get("height") or 1080)
        filtre = []
        if hdr:        # réduction d'abord (moins de pixels à convertir), puis tone mapping vers SDR BT.709
            if h > 1080:
                filtre.append("zscale=w=-2:h=1080:f=bicubic")
            filtre += ["zscale=t=linear:npl=100", "format=gbrpf32le", "zscale=p=bt709", "tonemap=tonemap=hable:desat=0",
                       "zscale=t=bt709:m=bt709:r=tv", "format=yuv420p"]
        else:
            if h > 1080:
                filtre.append("scale=-2:1080:flags=bicubic")
            filtre.append("format=yuv420p")
        cmd += ["-map", "0:%d" % v["index"], "-map", "0:%d" % p["audio"]["index"]]
        st = p["sous_titre"] if (p["sous_titre"] and p["sous_titre"].get("codec_name") in ml.SOUS_TEXTE) else None
        if st:
            cmd += ["-map", "0:%d" % st["index"]]
        elif ext:
            cmd += ["-map", "1:0"]
        anime = "anim" in (t.get("genre") or "")
        cmd += ["-vf", ",".join(filtre), "-c:v", "libx264", "-preset", "faster", "-crf", "23", "-profile:v", "high", "-level", "4.1",
                "-maxrate", "9M", "-bufsize", "18M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "2", "-b:a", "160k"]
        if st or ext:
            cmd += ["-c:s", "mov_text", "-metadata:s:s:0", "language=fra", "-metadata:s:s:0", "title=Français"]
        cmd += ["-map_metadata", "-1", "-map_chapters", "-1", "-metadata", "title=" + (t.get("nom") or "")[:120],
                "-metadata:s:a:0", "language=" + (((p["audio"].get("tags") or {}).get("language")) or "und"), "-movflags", "+faststart"]
        if limite:            # essais seulement (--limite) : durée de SORTIE, jamais de l'entrée (un -t d'entrée bloque le multiplexage des sous-titres épars)
            cmd += ["-t", str(limite)]
        cmd += ["-f", "mp4", sortie + ".part"]
        ecrire_etat(ident, etat="en_cours", pct=0, debut=int(time.time()), choix=p["explication"], hdr=hdr, duree_s=int(duree),
                    sous_titres=bool(st or ext), message="Conversion en cours")
        t0 = time.time()
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
        dernier = 0
        for ligne in proc.stdout:
            m = re.match(r"out_time_(?:us|ms)=(\d+)", ligne)
            if m and duree:
                pct = min(99.0, int(m.group(1)) / 1e6 / duree * 100)
                if time.time() - dernier > 3:
                    dernier = time.time()
                    ecoule = time.time() - t0
                    reste = ecoule * (100 - pct) / pct if pct > 1 else None
                    ecrire_etat(ident, pct=round(pct, 1), reste_s=int(reste) if reste else None)
        err = proc.stderr.read()
        if proc.wait() != 0:
            raise ml.Refus("conversion échouée : " + err.strip().splitlines()[-1][:160] if err.strip() else "conversion échouée")
        os.replace(sortie + ".part", sortie)
        ecrire_etat(ident, etat="pret", pct=100, taille=os.path.getsize(sortie), duree_conv_s=int(time.time() - t0), message="Prête")
    except ml.Refus as e:
        ecrire_etat(ident, etat="echec", message=str(e)[:200])
        sys.exit(1)
    except Exception as e:        # noqa
        ecrire_etat(ident, etat="echec", message="erreur : %s" % type(e).__name__)
        sys.exit(1)
    finally:
        try:
            os.unlink("/out/%s.mp4.part" % ident)
        except OSError:
            pass


if __name__ == "__main__":
    main()
