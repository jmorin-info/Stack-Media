import sys,json,time,datetime,os
sys.path.insert(0,'/srv/media-stack/scripts/trident')
from api import call
S='/tmp/claude-0/-root/27bacbb2-54b0-4c01-9c6a-7175aff0e3f4/scratchpad/'
def log(s): open(S+'anim_grab.log','a').write(datetime.datetime.now().strftime('%H:%M:%S ')+s+'\n')
rel=json.load(open(S+'anim_rel.json'))
state=json.load(open(S+'anim_state.json')) if os.path.exists(S+'anim_state.json') else {}
def save(): json.dump(state,open(S+'anim_state.json','w'))
def grabs():
    h=call("radarr","GET","/history",params={"pageSize":200,"sortKey":"date","sortDirection":"descending","eventType":1})
    lim=(datetime.datetime.utcnow()-datetime.timedelta(minutes=62)).strftime('%Y-%m-%dT%H:%M')
    c={}
    for x in h["records"]:
        if x["date"]>lim: i=x["data"].get("indexer","?"); c[i]=c.get(i,0)+1
    return c
fin=time.time()+8*3600
while time.time()<fin:
    try:
        pre=json.load(open(S+'anim_pre.json'))
        for mid,s in list(state.items()):
            m=call("radarr","GET",f"/movie/{mid}")
            if not m["hasFile"]: log(f"ALERTE PERTE {mid} {m['title']}"); sys.exit(2)
            if not s.get("ok") and m["movieFile"]["id"]!=s["fid0"]:
                s["ok"]=True; mf=m["movieFile"]
                log(f"IMPORTE {mid} {m['title']} -> {mf['quality']['quality']['name']} {mf.get('mediaInfo',{}).get('audioLanguages')} {mf['path'].split('/')[-1][:70]}")
            elif not s.get("ok") and time.time()-s["t0"]>3600 and not s.get("warn"):
                s["warn"]=True; log(f"NON IMPORTE apres 1 h {mid} {m['title']}")
        save()
        pend=[k for k,v in pre.items() if v.get("ok") and k not in state]
        busy=[k for k,s in state.items() if not s.get("ok") and not s.get("warn")]
        if not pend and not busy: log("FIN"); break
        q=call("radarr","GET","/queue")["totalRecords"]
        g=grabs()
        if pend and len(busy)<2 and q<=2:
            k=pend[0]; p=pre[k]; x=rel[k][p["idx"]]; ix=x["indexer"]
            if g.get(ix,0)<=8:
                m=call("radarr","GET",f"/movie/{k}")
                body={"guid":x["guid"],"indexerId":x["indexerId"]}
                try: m2=dict(m,qualityProfileId=p["profile"],monitored=True); call("radarr","PUT",f"/movie/{k}",m2)
                except Exception as e: log(f"PUT KO {k} {e!r}"[:200]); time.sleep(300); continue
                try: call("radarr","POST","/release",body,timeout=120); ok=True
                except Exception as e:
                    ok=False; log(f"grab direct KO {k} ({repr(e)[:60]}), nouvelle recherche")
                    try:
                        for y in call("radarr","GET","/release",params={"movieId":k},timeout=240):
                            if y.get("infoHash")==x["hash"]: call("radarr","POST","/release",{"guid":y["guid"],"indexerId":y["indexerId"]},timeout=120); ok=True; break
                    except Exception as e2: log(f"re-grab KO {k} {repr(e2)[:80]}")
                if ok:
                    state[k]={"t0":time.time(),"fid0":m["movieFile"]["id"],"title":m["title"]}; save()
                    log(f"GRAB {k} {m['title']} profil {p['profile']} <- {x['title'][:70]} ({ix}, grabs/h {g})")
                else:
                    m["monitored"]=m["monitored"]; call("radarr","PUT",f"/movie/{k}",m); state[k]={"t0":time.time(),"fid0":m["movieFile"]["id"],"ok":True,"echec":True,"title":m["title"]}; save()
            else: log(f"attente fenetre {ix} grabs/h={g} restant={len(pend)}")
        else: log(f"attente: file={q} busy={len(busy)} grabs/h={g} restant={len(pend)}")
    except SystemExit: raise
    except Exception as e: log("erreur "+repr(e)[:200])
    time.sleep(150)
log("arret")
