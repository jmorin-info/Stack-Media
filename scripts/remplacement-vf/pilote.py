import json,time,sys,urllib.request,datetime,os
S='/tmp/claude-0/-root/27bacbb2-54b0-4c01-9c6a-7175aff0e3f4/scratchpad/'
BK='/var/lib/autre-service/sauvegardes/media-remplacement-vf-20261214/'
key=[l.split('=',1)[1].strip().strip('"') for l in open('/srv/media-stack/secrets/apps.env') if l.startswith('RADARR_API_KEY=')][0]
R='http://127.0.0.1:7878/api/v3'
def api(m,p,d=None,t=180):
    q=urllib.request.Request(R+p,method=m,data=json.dumps(d).encode() if d is not None else None,headers={'X-Api-Key':key,'Content-Type':'application/json'})
    return json.load(urllib.request.urlopen(q,timeout=t))
def log(s):
    open(S+'pilote.log','a').write(datetime.datetime.now().strftime('%H:%M:%S ')+s+'\n')
cand=json.load(open(S+'cand2.json'))
w1=[r['id'] for r in json.load(open(S+'vague1.json'))]
done_ids=set(w1[:14])
order=[i for i in w1 if i not in done_ids]
rest=sorted([r for r in cand if not r['anim'] and not r['quality'].startswith('Remux') and r['id'] not in w1],key=lambda r:-r['votes'])
order+= [r['id'] for r in rest]
state={}  # id -> dict(t0, fid0)
if os.path.exists(S+'pilote.json'): state=json.load(open(S+'pilote.json'))
state={int(k):v for k,v in state.items()}
def save(): json.dump(state,open(S+'pilote.json','w'))
def grabs_last_hour():
    h=api('GET','/history?pageSize=200&sortKey=date&sortDirection=descending&eventType=1')
    lim=(datetime.datetime.utcnow()-datetime.timedelta(minutes=62)).strftime('%Y-%m-%dT%H:%M')
    c={}
    for x in h['records']:
        if x['date']>lim: c[x['data'].get('indexer','?')]=c.get(x['data'].get('indexer','?'),0)+1
    return c
fin=time.time()+10*3600
while time.time()<fin:
    try:
        # controle des pertes et progres
        for i,s in list(state.items()):
            m=api('GET',f'/movie/{i}')
            if not m.get('hasFile'):
                log(f'ALERTE PERTE {i} {m["title"]} sans fichier : arret'); sys.exit(2)
            if m['movieFile']['id']!=s['fid0'] and not s.get('ok'):
                s['ok']=True; log(f'remplace {i} {m["title"]} -> {m["movieFile"]["quality"]["quality"]["name"]} {m["movieFile"].get("mediaInfo",{}).get("audioLanguages")}')
        save()
        pend=[i for i in order if i not in state]
        enattente=[i for i,s in state.items() if not s.get('ok')]
        if not pend:
            if not enattente or time.time()-max(s['t0'] for s in state.values())>3*3600:
                log('FIN: liste epuisee'); break
        q=api('GET','/queue')['totalRecords']
        g=grabs_last_hour(); mx=max(g.values()) if g else 0
        cap=min(9-mx,4)
        if pend and cap>=1 and q<=2:
            batch=pend[:cap]; ids=[]
            for i in batch:
                m=api('GET',f'/movie/{i}')
                if not m['movieFile']['path'].startswith('/data/trident/') or m['qualityProfileId']!=10:
                    state[i]={'t0':time.time(),'fid0':m['movieFile']['id'],'ok':True,'skip':True}; log(f'saute {i} (deja traite)'); continue
                rel=api('GET',f'/release?movieId={i}')
                remux=any(x['quality']['quality']['name']=='Remux-2160p' for x in rel)
                m['qualityProfileId']=7 if remux else 8; m['monitored']=True
                api('PUT',f'/movie/{i}',m)
                state[i]={'t0':time.time(),'fid0':m['movieFile']['id'],'profil':m['qualityProfileId']}; ids.append(i)
                log(f'lance {i} {m["title"]} profil {m["qualityProfileId"]} (grabs/h {g})')
            if ids: api('POST','/command',{'name':'MoviesSearch','movieIds':ids})
            save()
        else:
            log(f'attente: file={q} grabs/h={g} restant={len(pend)} en cours={len(enattente)}')
    except SystemExit: raise
    except Exception as e:
        log('erreur '+repr(e)[:200])
    time.sleep(300)
log('pilote arrete')
