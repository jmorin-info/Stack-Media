import sys,json,base64,urllib.request
def env(f):
    d={}
    for l in open('/srv/media-stack/secrets/'+f):
        if '=' in l and not l.startswith('#'):
            k,v=l.rstrip('\n').split('=',1); d[k]=v
    return d
E=env('apps.env')
def rpc(m,p=None,t=15):
    b=json.dumps({"jsonrpc":"2.0","id":1,"method":m,"params":p or {}}).encode()
    r=urllib.request.Request("http://10.0.0.20:8080/jsonrpc",b,{"Content-Type":"application/json","Authorization":"Basic "+base64.b64encode((E['KODI_WEB_USER']+':'+E['KODI_WEB_PASSWORD']).encode()).decode()})
    return json.load(urllib.request.urlopen(r,timeout=t))
if __name__=="__main__":
    m=sys.argv[1]; p=json.loads(sys.argv[2]) if len(sys.argv)>2 else {}
    print(json.dumps(rpc(m,p),ensure_ascii=False)[:3000])
