#!/usr/bin/env python3
"""sonde.py : lecture minimale d'un fichier vidéo pour les repères (intro, récap, générique de fin), reperes-20261219.

Exécuté DANS un conteneur jetable media-dovi:1 (ffmpeg/ffprobe Alpine) lancé par reperes_lib.py : réseau coupé, utilisateur media,
--cap-drop ALL, système de fichiers en lecture seule, bibliothèque montée en lecture seule. CPU seulement (aucun périphérique GPU
n'est monté). ffmpeg tourne sous « nice -n 19 ionice -c 3 ».
Aucune écriture : tout sort sur stdout (données) et sur la dernière ligne de stderr (JSON : octets lus mesurés, erreurs).

Commandes :
  info   F                          ffprobe : durée, débit, chapitres, flux (lit l'en-tête seulement)
  audio  F DEBUT DUREE DEBIT_MAX    PCM s16le mono 8000 Hz de [DEBUT, DEBUT+DUREE] ; DEBIT_MAX = plafond de lecture en octets/s (0 = aucun ; frein SIGSTOP/SIGCONT)
  images F W H PRECIS T1,T2,...     images gris W x H (rawvideo) à chaque instant ; PRECIS=0 : image clé la plus proche (rapide)
Octets lus = rchar de /proc/<pid>/io de ffmpeg relevé toutes les 50 ms (mesure par défaut de quelques Ko au plus)."""
import json, os, signal, subprocess, sys, threading, time

PRIO = ["nice", "-n", "19", "ionice", "-c", "3"]


def lancer(cmd, debit_max=0):
    """ffmpeg sous nice/ionice ; octets lus relevés toutes les 50 ms ; frein : si le débit moyen dépasse debit_max (octets/s),
    ffmpeg est suspendu (SIGSTOP) le temps de revenir sous le plafond, puis relancé (SIGCONT)."""
    p = subprocess.Popen(PRIO + cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    lu = [0]
    t0 = time.time()

    def suivre():
        # nice/ionice font exec : le pid reste celui de ffmpeg
        while p.poll() is None:
            try:
                with open("/proc/%d/io" % p.pid) as f:
                    for l in f:
                        if l.startswith("rchar"):
                            lu[0] = int(l.split()[1])
            except OSError:
                pass
            if debit_max > 0:
                attente = lu[0] / debit_max - (time.time() - t0)
                if attente > 0.05:
                    try:
                        os.kill(p.pid, signal.SIGSTOP)
                        time.sleep(min(attente, 2.0))
                    finally:
                        try:
                            os.kill(p.pid, signal.SIGCONT)
                        except OSError:
                            pass
            time.sleep(0.05)
    threading.Thread(target=suivre, daemon=True).start()
    err = []
    threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True).start()
    return p, lu, err


def info(f):
    r = subprocess.run(PRIO + ["ffprobe", "-v", "error", "-show_format", "-show_chapters", "-show_entries",
                               "stream=index,codec_type,codec_name,width,height,channels:stream_tags=language", "-of", "json", f],
                       capture_output=True, text=True, timeout=120)
    sys.stdout.write(r.stdout or "{}")
    sys.stderr.write("\n" + json.dumps({"octets": 0, "code": r.returncode, "erreur": (r.stderr or "")[-300:]}) + "\n")


def audio(f, debut, duree, debit_max):
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-threads", "2", "-ss", "%.3f" % debut, "-t", "%.3f" % duree, "-i", f, "-map", "0:a:0", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"]
    p, lu, err = lancer(cmd, debit_max)
    n = 0
    while True:
        b = p.stdout.read(65536)
        if not b:
            break
        sys.stdout.buffer.write(b)
        n += len(b)
    p.wait()
    time.sleep(0.06)
    sys.stderr.write("\n" + json.dumps({"octets": lu[0], "code": p.returncode, "pcm": n, "erreur": (err[0] if err else b"")[-300:].decode("utf-8", "replace")}) + "\n")


def images(f, w, h, precis, instants):
    total, ok = 0, []
    taille = w * h
    for t in instants:
        cmd = ["ffmpeg", "-nostdin", "-v", "error"]
        if not precis:
            cmd += ["-noaccurate_seek", "-skip_frame", "nokey"]
        cmd += ["-threads", "2", "-ss", "%.3f" % max(0.0, t), "-i", f, "-map", "0:v:0", "-frames:v", "1", "-filter_threads", "1",
                "-vf", "scale=%d:%d:flags=area,format=gray" % (w, h), "-f", "rawvideo", "-"]
        p, lu, err = lancer(cmd)
        b = p.stdout.read()
        p.wait()
        time.sleep(0.06)
        total += lu[0]
        if len(b) >= taille:
            sys.stdout.buffer.write(b[:taille])
            ok.append(1)
        else:
            sys.stdout.buffer.write(b"\0" * taille)
            ok.append(0)
            if err and err[0]:
                sys.stderr.write(err[0][-200:].decode("utf-8", "replace") + "\n")
    sys.stdout.flush()
    sys.stderr.write("\n" + json.dumps({"octets": total, "code": 0, "ok": ok}) + "\n")


def main(a):
    if a[0] == "info":
        return info(a[1])
    if a[0] == "audio":
        return audio(a[1], float(a[2]), float(a[3]), float(a[4]))
    if a[0] == "images":
        return images(a[1], int(a[2]), int(a[3]), a[4] == "1", [float(x) for x in a[5].split(",") if x])
    raise SystemExit("commande inconnue")


if __name__ == "__main__":
    main(sys.argv[1:])
