#!/usr/bin/env python3
"""Essai hors ligne (coherence-20261225, constat 4, part station) : fabrication des liens « Ouvrir dans VLC / Infuse » AVEC les sous-titres
français externes (paramètre `sub`), sans jamais toucher au fichier vidéo.

Ce qui est vérifié ici : la forme exacte proposée à l'agent de la page (fonctions JavaScript ci-dessous, exécutées par node), relue par
  - une copie fidèle de l'analyse de VLC iOS (Sources/Helpers/Network/URLHandler.swift, dépôt public videolan/vlc-ios : découpage sur « & »
    et « = », décodage seulement si « %3A%2F%2F » figure dans les 14 premiers caractères de la valeur) ;
  - un décodage de requête ordinaire (Infuse : « all querystring values should be url-safe or encoded », page publique Firecore).
Ce qui n'est PAS prouvable ici : ce que l'iPhone fait réellement (chargement du .srt, choix de la piste) ; à essayer sur le téléphone.
Aucun réseau ; node lancé sur un texte fixe."""
import re, subprocess, sys, urllib.parse

ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (detail,)))


# Forme proposée à la page (mobile.js) : `srt` = adresse absolue du .srt (absVlc(rep.srt)), ou "" s'il n'y en a pas.
JS = r'''
const vlcUrl=(a,srt)=>`vlc-x-callback://x-callback-url/stream?url=${encodeURIComponent(a)}`+(srt?`&sub=${encodeURIComponent(srt)}`:"");
const infuseUrl=(a,srt,nom)=>`infuse://x-callback-url/play?url=${encodeURIComponent(a)}`+(nom?`&filename=${encodeURIComponent(nom)}`:"")+(srt?`&sub=${encodeURIComponent(srt)}`:"");
const vlcDl=(a,nom)=>`vlc-x-callback://x-callback-url/download?url=${encodeURIComponent(a)}&filename=${encodeURIComponent(nom||"")}`;
const [a,s,n]=JSON.parse(process.argv[1]);
console.log(JSON.stringify({vlc:vlcUrl(a,s),infuse:infuseUrl(a,s,n),vlcSans:vlcUrl(a,""),dlV:vlcDl(a,n),dlS:s?vlcDl(s,n.replace(/\.[^.]+$/,"")+".fr.srt"):""}));
'''


def fabriquer(video, srt, nom):
    import json
    p = subprocess.run(["node", "-e", JS, json.dumps([video, srt, nom])], capture_output=True, text=True, timeout=20)
    return json.loads(p.stdout)


def vlc_valeur(v):
    """URLHandler.swift getURLForValue (copie fidèle)."""
    if "%3a%2f%2f" not in v[:14].lower():
        return v
    return urllib.parse.unquote(v)


def vlc_analyser(lien):
    """URLHandler.swift parseURL : clés url / sub / filename."""
    action = re.match(r"vlc-x-callback://x-callback-url/(\w+)\?", lien).group(1)
    out = {"action": action}
    for entree in lien.split("?", 1)[1].split("&"):
        c = entree.split("=")
        if len(c) < 2:
            continue
        cle, val = c[0], "=".join(c[1:])
        if cle in ("url", "sub"):
            out[cle] = vlc_valeur(val)
        elif cle == "filename":
            out[cle] = urllib.parse.unquote(val)
    return out


def infuse_analyser(lien):
    return {k: v for k, v in urllib.parse.parse_qsl(lien.split("?", 1)[1])}


JETON = "movie-1124-a1B2_c3D4e5.0123456789abcdef0123456789abcdef"
CAS = [
    ("http://10.0.0.10:8480/w/mobile/f/%s/Bad-Boys-Ride-or-Die.mkv" % JETON, "http://10.0.0.10:8480/w/mobile/st/%s/Bad-Boys-Ride-or-Die.fr.srt" % JETON,
     "Bad-Boys-Ride-or-Die.mkv", "maison (http 8480)"),
    ("https://media.exemple.ts.net/w/mobile/f/%s/L-Attaque-des-Titans-S01E01.mkv" % JETON, "https://media.exemple.ts.net/w/mobile/st/%s/L-Attaque-des-Titans-S01E01.fr.srt" % JETON,
     "L-Attaque-des-Titans-S01E01.mkv", "hors de la maison (https)"),
    ("https://media.exemple.ts.net/w/flux/abc123?t=9&x=1", "https://media.exemple.ts.net/w/mobile/st/%s/V-pour-Vendetta.fr.srt" % JETON,
     "V-pour-Vendetta.mkv", "lien de streaming du débrideur passé par la station (requête avec « & » et « = »)"),
]
for video, srt, nom, quoi in CAS:
    f = fabriquer(video, srt, nom)
    v = vlc_analyser(f["vlc"])
    verifier("VLC, %s : la vidéo revient intacte" % quoi, v.get("url") == video, v)
    verifier("VLC, %s : le .srt revient intact (paramètre sub)" % quoi, v.get("sub") == srt, v)
    i = infuse_analyser(f["infuse"])
    verifier("Infuse, %s : url, filename et sub intacts" % quoi, i.get("url") == video and i.get("sub") == srt and i.get("filename") == nom, i)
    verifier("VLC, %s : sans .srt, lien identique à celui d'aujourd'hui" % quoi, f["vlcSans"] == "vlc-x-callback://x-callback-url/stream?url=" + urllib.parse.quote(video, safe="-_.!~*'()"), f["vlcSans"])
    d = vlc_analyser(f["dlS"])
    verifier("VLC, %s : téléchargement du .srt sous le même nom de base que la vidéo" % quoi, d["action"] == "download" and d["url"] == srt
             and d["filename"] == nom.rsplit(".", 1)[0] + ".fr.srt", d)

# Le piège de VLC : une valeur NON encodée n'est pas décodée ; une valeur encodée l'est entièrement, une fois.
brut = "vlc-x-callback://x-callback-url/stream?url=http://h/w/flux/a?t=9&x=1&sub=http://h/s.srt"
v = vlc_analyser(brut)
verifier("contre-essai : sans encodage, « &x=1 » de la vidéo est perdu (d'où encodeURIComponent obligatoire)", v["url"] == "http://h/w/flux/a?t=9", v)
nom_double = "http://h/w/mobile/f/%s/L%%27Attaque%%20des%%20Titans.mkv" % JETON
v = vlc_analyser(fabriquer(nom_double, "", "x.mkv")["vlc"])
verifier("un nom contenant déjà %27 ou %20 arrive intact (VLC ne décode qu'une fois la valeur encodée)", v["url"] == nom_double, v)

print("liens-sous-titres : %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
