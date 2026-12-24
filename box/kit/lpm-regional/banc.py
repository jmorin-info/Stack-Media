import sys, importlib, json
sys.path[:0]=[sys.argv[1], '/dev/shm/kbox/lpm/stubs', '/dev/shm/kbox/lpm']
import prefutils
P=prefutils.LangPrefMan_Player if hasattr(prefutils,'LangPrefMan_Player') else [getattr(prefutils,n) for n in dir(prefutils) if 'Player' in n and n!='Player'][0]
def sub(i,lang,name="",forced=False): return {"index":i,"language":lang,"name":name,"isforced":forced,"isdefault":False,"isimpaired":False}
NOC=[sub(0,"eng","Forced",True),sub(1,"eng"),sub(2,"eng","SDH")]+[sub(3+k,l) for k,l in enumerate(["ara","bul","chi","chi","cze","dan","ger","gre","spa","spa","est","fin"])]
NOC+= [sub(15,"fre","Canadian"),sub(16,"fre"),sub(17,"heb")]
cas={
 "Nocturne S01E08, Kodi a pris Canadian": (NOC, 15),
 "Nocturne S01E08, rien de choisi": (NOC, 0),
 "Seulement Canadian": ([sub(0,"eng"),sub(1,"fre","Canadian")], 1),
 "fre France puis Canadian": ([sub(0,"fre"),sub(1,"fre","Canadian")], 0),
 "fre forcés + fre complet": ([sub(0,"fre","Forced",True),sub(1,"fre","")], 0),
}
S=prefutils.settings
for m in ("readSettings","readPrefs","readCustomPrefs"):
    getattr(S,m,lambda:None)()
for nom,(subs,cur) in cas.items():
    p=P.__new__(P)
    p.selected_audio_stream={"language":"eng","index":0,"name":""}; p.audiostreams=[p.selected_audio_stream]
    p.subtitles=[dict(s) for s in subs]; p.selected_sub=[s for s in subs if s["index"]==cur][0]; p.selected_sub_enabled=True
    p.getSelectedSubtitleIndex=lambda c=cur: c; p.genres_and_tags=set(); p.audio_changed=False; p.getDetails=lambda: None; p.LPM_initial_run_done=False
    r=p.evalCondSubPrefs(prefutils.settings.custom_condsub)
    nm={s["index"]:(s["language"],s["name"]) for s in subs}
    print("%-40s -> %s %s"%(nom, r, nm.get(r,"")))
