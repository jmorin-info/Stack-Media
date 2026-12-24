import json,sys,time,urllib.request,os
e={}
for l in open('/srv/media-stack/secrets/apps.env'):
    if '=' in l and not l.startswith('#'): k,v=l.strip().split('=',1); e[k]=v
key=[v for k,v in e.items() if k.startswith('RADARR') and 'KEY' in k][0]
def lookup(tmdb):
    r=urllib.request.Request('http://10.0.0.10:7878/api/v3/movie/lookup/tmdb?tmdbId=%d'%tmdb,headers={'X-Api-Key':key})
    t=json.load(urllib.request.urlopen(r,timeout=30))
    img={i['coverType']:i.get('remoteUrl','') for i in t['images']}
    f=lambda u,w: u.replace('/original/',w) if u else ''
    return dict(titre=t['title'],annee=t['year'],poster=f(img.get('poster'),'/w500/'),fanart=f(img.get('fanart'),'/w780/'),resume=(t.get('overview') or '')[:300])
F='/srv/media-stack/config/demandes/data/simulation.json'
def ecrire(l):
    open(F+'.tmp','w').write(json.dumps(l)); os.chmod(F+'.tmp',0o644); os.chown(F+'.tmp',os.stat('/srv/media-stack/config/demandes/data').st_uid,os.stat('/srv/media-stack/config/demandes/data').st_gid); os.replace(F+'.tmp',F)
if __name__=='__main__':
    a=sys.argv[1]
    if a=='fin':
        os.path.exists(F) and os.remove(F); print('simulation supprimée')
    else:
        bbb=dict(type='movie',id=99001,tmdb=10378,**lookup(10378))
        tos=dict(type='movie',id=99002,tmdb=133701,**lookup(133701))
        print(bbb['titre'],tos['titre'])
        if a=='etat1':   # BBB 45 %, ToS recherche
            ecrire([dict(bbb,code='telechargement',progres=45,reste_s=180,vitesse=12.3),dict(tos,code='recherche')])
        if a=='etat2':
            ecrire([dict(bbb,code='telechargement',progres=72,reste_s=75,vitesse=14.0),dict(tos,code='attente')])
        if a=='pret':    # BBB fini ; ToS passe disponible (dans la bibliothèque Kodi)
            ecrire([dict(bbb,code='telechargement',progres=97,reste_s=9,vitesse=14.0),dict(tos,code='disponible',progres=100,etat='Disponible')])
        if a=='run':     # BBB progresse tout seul de 5 à 95 % en ~4 min, ToS : recherche puis attente
            for p in range(5,100,5):
                ecrire([dict(bbb,code='telechargement',progres=p,reste_s=int((100-p)*4),vitesse=14.0),dict(tos,code='attente' if p>20 else 'recherche')]); time.sleep(12)
