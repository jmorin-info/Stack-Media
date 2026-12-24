import sys
sys.path[:0]=[sys.argv[1], '/dev/shm/kbox/lpm/stubs', '/dev/shm/kbox/lpm']
import prefutils
S=prefutils.settings
for m in ("readSettings","readPrefs","readCustomPrefs"): getattr(S,m)()
P=prefutils.LangPrefMan_Player
def a(i,l,n,d=False): return {"index":i,"language":l,"name":n,"codec":"","channels":6,"isdefault":d,"isoriginal":False,"isimpaired":False}
def s(i,l,n="",f=False,d=False): return {"index":i,"language":l,"name":n,"isforced":f,"isdefault":d,"isimpaired":False}
cas={
 "Sea Fever (fre déf., eng ; ST fre)": ([a(0,"fre","",True),a(1,"eng","")],[s(0,"fre","French")], set()),
 "The Commuter (VFF Atmos déf., VO Atmos ; forcés/complets)": ([a(0,"fre","VFF Dolby TRUEHD ATMOS 7.1",True),a(1,"fre","VFF AC3 5.1"),a(2,"eng","VO Dolby TRUEHD ATMOS 7.1"),a(3,"eng","VO AC3 5.1")],
     [s(0,"fre","SRT Forcés",True,True),s(1,"fre","SRT Complets"),s(2,"fre","PGS Forcés"),s(3,"fre","PGS Complets"),s(4,"fre","PGS SDH"),s(5,"eng","PGS Complets")], set()),
 "Godzilla 2014 (fre, eng ; forcés, French)": ([a(0,"fre","French DTS",True),a(1,"eng","English DTS",True)],[s(0,"fre","Forced",True,True),s(1,"fre","French")], set()),
 "Témoin animation (genre Animation)": ([a(0,"fre","",True),a(1,"eng",""),a(2,"jpn","")],[s(0,"fre","")], {"animation"}),
}
for nom,(aud,subs,gt) in cas.items():
    p=P.__new__(P)
    p.audiostreams=aud; p.selected_audio_stream=[x for x in aud if x["isdefault"]][0]; p.subtitles=subs
    d=[x for x in subs if x["isdefault"]] or subs[:1]; p.selected_sub=d[0]; p.selected_sub_enabled=True
    p.genres_and_tags=gt; p.audio_changed=False; p.LPM_initial_run_done=False; p.getDetails=lambda: None
    p.getSelectedSubtitleIndex=lambda c=d[0]["index"]: c
    p.getSelectedAudioIndex=lambda c=p.selected_audio_stream["index"]: c
    p.getSelectedAudioLanguage=lambda c=p.selected_audio_stream["language"]: c
    ai=p.evalAudioPrefs(S.custom_audio)
    if ai>=0: p.selected_audio_stream=aud[ai]
    si=p.evalCondSubPrefs(S.custom_condsub)
    print("%-58s audio -> %s ; ST -> %s"%(nom, p.selected_audio_stream["language"]+" «"+p.selected_audio_stream["name"]+"»", (subs[si]["language"]+" «"+subs[si]["name"]+"»") if si>=0 else {-1:"coupés",-2:"aucune règle"}[si]))
