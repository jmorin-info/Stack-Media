#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""seance-demos.py : collection de bandes-démo (Dolby / DTS / THX / IMAX / Trinnov) de la « Séance de la semaine » (19/12/2026).

Exécuté par scripts/seance-demos.sh dans un conteneur jetable (image media-trailers:actuel : python + ffprobe ; utilisateur media,
racine en lecture seule, SANS réseau). Les fichiers déposés sont des DONNÉES NON FIABLES : jamais exécutés, seulement lus par ffprobe.

Dépôt : /srv/media/library/seance/clips/demos/   (smb://10.0.0.10/media/seance/clips/demos/, hors sources Kodi)
  - accepté : .mkv .m2ts .mts .ts .mp4 .m4v .mov, vidéo réelle (ffprobe), durée 5 s à 20 min, plafond global 40 Go ;
  - refusé (déplacé dans demos/.refuses/ avec la raison) : autre extension, fichier illisible, sans vidéo, AV1 (non décodé par le S922X), trop gros ;
Catalogue : demos/catalogue.json (titre, marque, vidéo/HDR/DV, pistes audio réelles, Atmos/DTS:X, durée, taille, provenance, sha256).
Provenance : fichier facultatif demos/provenance.json {"<nom de fichier>": "url ou source"} (rempli par jmorin au dépôt).
Rôles d'intro (juste avant un film) : le clip le plus court (20 à 120 s) de chaque famille devient, par lien symbolique relatif dans clips/ :
  intro-dv-atmos.<ext> (Dolby Vision + Atmos), intro-atmos.<ext> (TrueHD/E-AC3 Atmos), intro-dtsx.<ext> (DTS:X).
  Un vrai fichier intro-*.ext déposé par jmorin n'est JAMAIS remplacé ; un rôle peut être imposé dans demos/roles.json {"intro-atmos": "<fichier>"}.
Modes : --simuler | --appliquer | --retour (retire les liens posés par ce script et le catalogue ; les fichiers déposés restent)."""
import hashlib, json, os, re, shutil, subprocess, sys, time

CLIPS = "/clips"
DEMOS = os.path.join(CLIPS, "demos")
SMB = os.environ.get("SEANCE_SMB", "smb://10.0.0.10/media/seance") + "/clips"
PLAFOND = int(float(os.environ.get("DEMOS_PLAFOND_GO", "40")) * 1024 ** 3)
EXT = (".mkv", ".m2ts", ".mts", ".ts", ".mp4", ".m4v", ".mov")
MARQUES = [("dolby", "Dolby"), ("dts", "DTS"), ("thx", "THX"), ("imax", "IMAX"), ("trinnov", "Trinnov"), ("auro", "Auro-3D")]
ROLES = ("intro-dv-atmos", "intro-atmos", "intro-dtsx")


def log(m):
    print(time.strftime("%H:%M:%S ") + m, flush=True)


def lire(f, d):
    try:
        with open(f, encoding="utf-8") as h:
            return json.load(h)
    except (OSError, ValueError):
        return d


def sonder(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=format_name,duration,size,bit_rate:stream=index,codec_type,codec_name,profile,width,height,pix_fmt,color_transfer,"
                        "channels,channel_layout,sample_rate:stream_side_data=side_data_type,dv_profile,dv_bl_signal_compatibility_id:stream_tags=language,title",
                        "-of", "json", p], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise ValueError("ffprobe : fichier illisible")
    return json.loads(r.stdout or "{}")


def analyser(p):
    d = sonder(p)
    st = d.get("streams") or []
    vids = [s for s in st if s.get("codec_type") == "video" and s.get("codec_name") not in ("mjpeg", "png")]
    auds = [s for s in st if s.get("codec_type") == "audio"]
    if not vids:
        raise ValueError("aucune piste vidéo")
    v = vids[0]
    if (v.get("codec_name") or "").lower() == "av1":
        raise ValueError("vidéo AV1 : non décodée en matériel par le S922X")
    dur = float((d.get("format") or {}).get("duration") or 0)
    if not 5 <= dur <= 1200:
        raise ValueError("durée hors limites (%.0f s)" % dur)
    dv = next((sd for sd in v.get("side_data_list") or [] if "DOVI" in (sd.get("side_data_type") or "").upper()), None)
    tr = v.get("color_transfer") or ""
    hdr = "Dolby Vision" if dv else ("HDR10" if tr == "smpte2084" else "HLG" if tr == "arib-std-b67" else "SDR")
    pistes = []
    for a in auds:
        prof = a.get("profile") or ""
        nom = (a.get("codec_name") or "").lower()
        atmos = "atmos" in prof.lower() or ("joc" in prof.lower())
        dtsx = nom == "dts" and bool(re.search(r"dts:x|dts-x|dtsx", prof, re.I))
        pistes.append({"codec": nom, "profil": prof, "canaux": a.get("channels"), "disposition": a.get("channel_layout"),
                       "langue": (a.get("tags") or {}).get("language"), "atmos": atmos, "dtsx": dtsx})
    w, h = int(v.get("width") or 0), int(v.get("height") or 0)
    return {"conteneur": (d.get("format") or {}).get("format_name"), "video": v.get("codec_name"), "largeur": w, "hauteur": h,
            "resolution": "2160p" if w >= 3800 or h >= 2100 else "1080p" if w >= 1900 or h >= 1000 else "%dp" % h,
            "hdr": hdr, "dv_profil": (dv or {}).get("dv_profile"), "pix_fmt": v.get("pix_fmt"), "duree_s": round(dur, 1),
            "pistes_audio": pistes, "atmos": any(x["atmos"] for x in pistes), "dtsx": any(x["dtsx"] for x in pistes),
            "sans_perte": any(x["codec"] in ("truehd", "mlp") or (x["codec"] == "dts" and "MA" in (x["profil"] or "")) for x in pistes)}


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def titre_marque(nom):
    base = re.sub(r"\(www\.[^)]*\)|[_.]+", " ", os.path.splitext(nom)[0])
    base = re.sub(r"\s+", " ", base.replace("-", " ")).strip()
    marque = next((m for k, m in MARQUES if k in nom.lower()), "Autre")
    return base.title(), marque


def refuser(p, raison, simuler):
    log("REFUS %s : %s" % (os.path.basename(p), raison))
    if simuler:
        return
    r = os.path.join(DEMOS, ".refuses")
    os.makedirs(r, exist_ok=True)
    shutil.move(p, os.path.join(r, os.path.basename(p)))
    with open(os.path.join(r, "raisons.txt"), "a", encoding="utf-8") as f:
        f.write("%s\t%s\t%s\n" % (time.strftime("%F %T"), os.path.basename(p), raison))


def main(mode):
    simuler = mode == "--simuler"
    if mode == "--retour":
        poses = lire(os.path.join(DEMOS, ".liens-poses.json"), [])
        for n in poses:
            p = os.path.join(CLIPS, n)
            if os.path.islink(p):
                os.remove(p); log("lien retiré : %s" % n)
        for f in ("catalogue.json", ".liens-poses.json"):
            if os.path.exists(os.path.join(DEMOS, f)):
                os.remove(os.path.join(DEMOS, f))
        log("retour fait : les fichiers déposés dans demos/ sont conservés")
        return 0
    if not os.path.isdir(DEMOS):
        log("dossier demos/ absent : rien à cataloguer"); return 0
    prov = lire(os.path.join(DEMOS, "provenance.json"), {})
    ancien = {x["fichier"]: x for x in lire(os.path.join(DEMOS, "catalogue.json"), {}).get("clips", [])}
    cat, total = [], 0
    for nom in sorted(os.listdir(DEMOS)):
        p = os.path.join(DEMOS, nom)
        if nom.startswith(".") or nom in ("catalogue.json", "provenance.json", "roles.json", "LISEZMOI.txt") or os.path.isdir(p):
            continue
        if os.path.islink(p):
            refuser(p, "lien symbolique refusé", simuler); continue
        if not nom.lower().endswith(EXT):
            refuser(p, "extension non acceptée", simuler); continue
        taille = os.path.getsize(p)
        if total + taille > PLAFOND:
            refuser(p, "plafond global de %d Go atteint" % (PLAFOND // 1024 ** 3), simuler); continue
        try:
            info = analyser(p)
        except (ValueError, subprocess.TimeoutExpired) as e:
            refuser(p, str(e), simuler); continue
        a = ancien.get(nom)
        empreinte = a["sha256"] if a and a.get("taille") == taille and a.get("mtime") == int(os.path.getmtime(p)) else sha256(p)
        titre, marque = titre_marque(nom)
        total += taille
        cat.append(dict(info, fichier=nom, titre=titre, marque=marque, taille=taille, mtime=int(os.path.getmtime(p)), sha256=empreinte,
                        provenance=prov.get(nom, "déposé à la main (provenance non renseignée)"), chemin_smb="%s/demos/%s" % (SMB, nom)))
        log("ok %-60s %s %s %s %s%s%s %.0f s %.0f Mo" % (nom[:60], marque, info["resolution"], info["hdr"], "/".join(x["codec"] for x in info["pistes_audio"]),
                                                     " Atmos" if info["atmos"] else "", " DTS:X" if info["dtsx"] else "", info["duree_s"], taille / 1e6))
    # rôles d'intro
    impose = lire(os.path.join(DEMOS, "roles.json"), {})
    roles = {}
    for role, test in (("intro-dv-atmos", lambda x: x["hdr"] == "Dolby Vision" and x["atmos"]), ("intro-atmos", lambda x: x["atmos"]), ("intro-dtsx", lambda x: x["dtsx"])):
        if role in impose and not impose[role]:
            continue                                   # rôle volontairement vide (repli : intro suivante de l'ordre)
        if impose.get(role) and any(x["fichier"] == impose[role] for x in cat):
            roles[role] = impose[role]; continue
        # vraies bandes-démo d'abord (pas les mires, contrôles de canaux, échantillons de test), puis la plus courte
        essai = lambda x: bool(re.search(r"(?i)check|canaux|channel|sample|test|mire|niveau|couleur|hybride|hdr10plus|emulator", x["fichier"]))
        c = sorted([x for x in cat if test(x) and 20 <= x["duree_s"] <= 120], key=lambda x: (essai(x), x["duree_s"], -x["hauteur"]))
        if c:
            roles[role] = c[0]["fichier"]
    poses = lire(os.path.join(DEMOS, ".liens-poses.json"), [])
    nouveaux = []
    for role in ROLES:
        existants = [n for n in os.listdir(CLIPS) if os.path.splitext(n)[0] == role]
        vrais = [n for n in existants if not os.path.islink(os.path.join(CLIPS, n))]
        if vrais:
            log("rôle %s : fichier de jmorin conservé (%s)" % (role, vrais[0])); continue
        f = roles.get(role)
        for n in existants:                                    # anciens liens de ce script (vers demos/ seulement)
            ch = os.path.join(CLIPS, n)
            if not simuler and os.path.islink(ch) and (n in poses or os.readlink(ch).startswith("demos/")):
                os.remove(ch)
        if not f:
            log("rôle %s : aucun clip convenable (intro neutre en repli)" % role); continue
        lien = role + os.path.splitext(f)[1].lower()
        log("rôle %s -> demos/%s" % (role, f))
        if not simuler:
            chem = os.path.join(CLIPS, lien)
            if os.path.islink(chem):                           # M-20 : on ne retire qu'un lien qui pointe vers demos/ (journal perdu ou non)
                if os.readlink(chem).startswith("demos/"):
                    os.remove(chem)
                else:
                    log("rôle %s : lien étranger conservé (%s)" % (role, lien)); continue
            elif os.path.exists(chem):
                log("rôle %s : fichier de jmorin conservé (%s)" % (role, lien)); continue
            os.symlink(os.path.join("demos", f), chem)
            nouveaux.append(lien)
    for x in cat:
        x["roles"] = [r for r, f in roles.items() if f == x["fichier"]]
    essentiel = sorted({f for f in roles.values()})
    doc = {"version": 1, "maj": time.strftime("%FT%T"), "nb": len(cat), "total_octets": total, "plafond_octets": PLAFOND,
           "essentiel": essentiel, "essentiel_octets": sum(x["taille"] for x in cat if x["fichier"] in essentiel), "roles": roles, "clips": cat}
    log("%d clip(s), %.2f Go ; essentiel (intros) : %d fichier(s), %.2f Go" % (len(cat), total / 1024 ** 3, len(essentiel), doc["essentiel_octets"] / 1024 ** 3))
    if simuler:
        log("SIMULATION : rien n'est écrit"); return 0
    t = os.path.join(DEMOS, "catalogue.json.tmp")
    with open(t, "w", encoding="utf-8") as h:
        json.dump(doc, h, ensure_ascii=False, indent=1)
    os.chmod(t, 0o644)
    os.replace(t, os.path.join(DEMOS, "catalogue.json"))
    with open(os.path.join(DEMOS, ".liens-poses.json"), "w", encoding="utf-8") as h:
        json.dump(sorted(set([p for p in poses if os.path.islink(os.path.join(CLIPS, p))] + nouveaux)), h)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer", "--retour"):
        sys.exit("usage : seance-demos.py --simuler | --appliquer | --retour")
    sys.exit(main(sys.argv[1]))
