#!/usr/bin/env python3
"""v2-kodi-tests.py addons|accueil|recherche : tests en LECTURE SEULE de la vague V2 (Files.GetDirectory, temps par rangée). Ne pas lancer pendant une lecture."""
import json,sys,base64,re,urllib.request
env={}
for l in open('/srv/media-stack/secrets/apps.env'):
    l=l.strip()
    if '=' in l and not l.startswith('#'):
        k,v=l.split('=',1); env[k]=v.strip().strip('"').strip("'")
auth=base64.b64encode(f"{env['KODI_WEB_USER']}:{env['KODI_WEB_PASSWORD']}".encode()).decode()
def call(m,p=None):
    req=json.dumps({"jsonrpc":"2.0","id":1,"method":m,"params":p or {}}).encode()
    r=urllib.request.Request("http://10.0.0.20:8080/jsonrpc",data=req,headers={"Content-Type":"application/json","Authorization":"Basic "+auth})
    return json.load(urllib.request.urlopen(r,timeout=10))
import time,urllib.parse as up
def gd(path,props=("title",)):
    t=time.time()
    r=call("Files.GetDirectory",{"directory":path,"media":"video","properties":list(props)})
    return time.time()-t, r
def ligne(nom,path,props=("title",)):
    d,r=gd(path,props)
    if "error" in r: print("%-28s ERREUR %s (%.2fs)"%(nom,r["error"].get("message"),d)); return []
    f=r["result"].get("files") or []
    print("%-28s %3d éléments en %.2f s : %s"%(nom,len(f),d,", ".join((x.get("label") or "")[:22] for x in f[:5])))
    return f
P=lambda q: up.quote(q,safe="")
cp=lambda x: {k.lower():v for k,v in (x.get("customproperties") or {}).items()}   # JSON-RPC renvoie les propriétés en minuscules
which=sys.argv[1] if len(sys.argv)>1 else "addons"
if which=="addons":
    ligne("Reprendre et À suivre","plugin://plugin.video.mes.demandes/?action=reprendre",("title","showtitle","tagline","resume"))
    f=ligne("Nouveaux épisodes","plugin://plugin.video.mes.demandes/?action=nouveaux",("title","showtitle","tagline","art"))
    print("   séries distinctes :",len({x.get("showtitle") for x in f}), "| sans vignette :",sum(1 for x in f if not (x.get("art") or {}).get("landscape") and not (x.get("art") or {}).get("thumb")))
    ligne("Disponibles maintenant","plugin://plugin.video.mes.suggestions/?action=liste&source=disponibles")
    hw=json.load(open("/srv/media-stack/plan/am6b/kit/v2-accueil/skinvariables-shortcut-homewidgets.json"))
    pop=[x["path"] for x in hw if x["label"]=="Populaires en France"][0]
    for i in (1,2):
        f=ligne("Populaires (enveloppe) #%d"%i,pop,("title","customproperties"))
    try: print("   badges :",[ (x["label"][:18],cp(x).get("dispolabel")) for x in f if cp(x).get("dispolabel")][:6], "| avec badge :", sum(1 for x in f if cp(x).get("dispolabel")), "/", len(f))
    except Exception as e: print("   customproperties indisponible",e)
    fav=call("Favourites.GetFavourites",{"properties":["path","windowparameter"]})["result"].get("favourites") or []
    f=ligne("Ma liste (plugin)","plugin://plugin.video.mes.suggestions/?action=maliste",("title","plot","customproperties"))
    print("   favoris :",len(fav),"| avec résumé :",sum(1 for x in f if x.get("plot")))
    ligne("Tuiles hub séries","plugin://plugin.video.mes.suggestions/?action=tuiles&hub=series")
elif which=="accueil":
    for x in json.load(open("/srv/media-stack/plan/am6b/kit/v2-accueil/skinvariables-shortcut-homewidgets.json")):
        p=re.sub(r"\$INFO\[Window\(Home\)\.Property\([A-Za-z.]+\)\]","",x["path"])
        ligne(x["label"][:28],p)
elif which=="recherche":
    ligne("autocomplétion grey's ana","plugin://plugin.program.autocompletion?info=autocomplete&&id=grey's ana")
    ligne("autocomplétion stranger","plugin://plugin.program.autocompletion?info=autocomplete&&id=stranger thi")
