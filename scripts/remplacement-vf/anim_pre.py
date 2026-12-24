import sys,json,time,urllib.request,urllib.parse,subprocess,os
sys.path.insert(0,'/srv/media-stack/scripts/trident')
from api import call
import trident_lib as t
S='/tmp/claude-0/-root/27bacbb2-54b0-4c01-9c6a-7175aff0e3f4/scratchpad/'
key=t._env().get("ALLDEBRID_API_KEY","")
rel=json.load(open(S+'anim_rel.json')); pre=set(json.load(open(S+'ad_pre.json')))
PICKS={304:(8,[2,5]),312:(11,[0,2,3]),355:(8,[4,3]),359:(8,[0]),365:(8,[3]),366:(8,[0]),381:(11,[0,2,1]),383:(11,[1,2]),388:(8,[0,1]),431:(12,[0]),783:(8,[3]),830:(8,[2,1]),885:(8,[4,5,6]),945:(11,[3,2]),950:(8,[0,1]),968:(8,[0])}
def ad(path,data):
    rq=urllib.request.Request("https://api.alldebrid.com"+path+"?agent=media",data=urllib.parse.urlencode(data).encode(),headers={"Authorization":"Bearer "+key})
    return json.load(urllib.request.urlopen(rq,timeout=60))
def probe(name):
    d="/mnt/debrid/alldebrid/__all__/"+name
    r=subprocess.run(["docker","exec","media-radarr","sh","-c",f'ls -S "{d}" 2>/dev/null | head -1'],capture_output=True,text=True).stdout.strip()
    target=f"{d}/{r}" if r else d
    p=subprocess.run(["docker","exec","media-radarr","/app/radarr/bin/ffprobe","-v","error","-print_format","json","-show_streams","-show_format",target],capture_output=True,text=True)
    j=json.loads(p.stdout); st=j["streams"]
    return {"dur":round(float(j["format"]["duration"])/60,1),"audio":[(s.get("tags") or {}).get("language") for s in st if s["codec_type"]=="audio"],"h":[s.get("height") for s in st if s["codec_type"]=="video"][:1]}
res={}
if os.path.exists(S+'anim_pre.json'): res=json.load(open(S+'anim_pre.json'))
for mid,(prof,idxs) in PICKS.items():
    if str(mid) in res and res[str(mid)].get("ok"): continue
    mv=call("radarr","GET",f"/movie/{mid}"); rt=mv.get("runtime") or 0; orig=mv["originalLanguage"]["name"]
    for k in idxs:
        x=rel[str(mid)][k]; h=x["hash"]
        r=ad("/v4/magnet/upload",{"magnets[]":h})
        if r["status"]!="success": print(mid,k,"upload KO",r.get("error")); continue
        m=r["data"]["magnets"][0]; created=h not in pre
        if not m.get("ready"):
            print(mid,k,"non en cache"); 
            if created: ad("/v4/magnet/delete",{"id":m["id"]})
            continue
        time.sleep(3)
        try: pr=probe(m["name"])
        except Exception as e:
            time.sleep(20)
            try: pr=probe(m["name"])
            except Exception as e2: print(mid,k,"probe KO",m["name"],str(e2)[:80]); continue
        au=set(pr["audio"]); need={"fre"}
        okl="fre" in au and (("eng" in au) if orig=="English" else (("jpn" in au) if orig=="Japanese" else (("spa" in au) if orig=="Spanish" else len(au)>1)))
        okd=abs(pr["dur"]-rt)<=max(6,rt*0.1) if rt else True
        print(mid,k,mv["title"][:30],orig,"rt",rt,"|",m["name"][:50],pr,"langs",okl,"dur",okd,"créé" if created else "préexistant",flush=True)
        if okl and okd:
            res[str(mid)]={"ok":True,"idx":k,"profile":prof,"adid":m["id"],"name":m["name"],"created":created,"probe":pr}; break
        elif created: ad("/v4/magnet/delete",{"id":m["id"]})
    json.dump(res,open(S+'anim_pre.json','w'))
