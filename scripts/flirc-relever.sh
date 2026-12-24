#!/usr/bin/env bash
# flirc-relever.sh : relève, pendant 60 s (ou $1 s), les touches envoyées par la Flirc Skip 1s à la box (LECTURE SEULE de /dev/input/eventN, sans « grab » :
# Kodi continue de recevoir les touches, donc à lancer Kodi à l'accueil, hors lecture : jmorin appuie une fois sur chaque touche, dans l'ordre qu'il dit à voix haute).
# Affiche chaque appui : heure, code Linux, nom (KEY_*), valeur (1 appui, 0 relâché, 2 répétition). Ne modifie rien. Secrets jamais affichés.
# usage : scripts/flirc-relever.sh [secondes]
set -euo pipefail
P=/srv/media-stack; D=${1:-60}; [[ $D =~ ^[0-9]+$ ]] || { echo "usage : $0 [secondes]" >&2; exit 2; }
TAB=$(grep -oE '#define (KEY|BTN)_[A-Z0-9_]+[[:space:]]+(0x[0-9a-fA-F]+|[0-9]+)' /usr/include/linux/input-event-codes.h | awk '{print $2":"$3}' | tr '\n' ' ')
timeout $((D + 30)) "$P/outils/box/kodi-rssh.sh" "TAB='$TAB' D=$D python3 -I -c '
import os,struct,time,glob,sys
tab={}
for t in os.environ[\"TAB\"].split():
    n,v=t.split(\":\"); tab.setdefault(int(v,0),n)
dev=None
for b in open(\"/proc/bus/input/devices\").read().split(\"\n\n\"):
    if \"flirc\" in b.lower():
        for h in b.split():
            if h.startswith(\"event\"): dev=\"/dev/input/\"+h
if not dev: sys.exit(\"Flirc introuvable dans /proc/bus/input/devices\")
print(\"lecture de\",dev,\"pendant\",os.environ[\"D\"],\"s : appuyer sur les touches\",flush=True)
fd=os.open(dev,os.O_RDONLY|os.O_NONBLOCK); fin=time.time()+int(os.environ[\"D\"])
while time.time()<fin:
    try: d=os.read(fd,24*16)
    except BlockingIOError: time.sleep(0.02); continue
    for i in range(0,len(d)-23,24):
        s,u,t,c,v=struct.unpack(\"qqHHi\",d[i:i+24])
        if t==1: print(time.strftime(\"%T\"),\"code\",c,tab.get(c,\"?\"),\"valeur\",v,flush=True)
print(\"fin du relevé\")
'" </dev/null
