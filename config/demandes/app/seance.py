# -*- coding: utf-8 -*-
"""seance : « Séance de la semaine » (19/12/2026), module de media-demandes (stdlib seule), branché par serveur.py.

La séance est composée chaque mercredi sur la station par scripts/seance-semaine.sh (minuterie media-seance.timer) dans
/srv/media/library/seance/ (vu ici en lecture seule sous /data/library/seance, et par la box en smb://10.0.0.10/media/seance/).
Routes :
  GET /api/seance                  manifeste JSON de la séance courante (jeton porteur, comme /api/demandes) ; chaque élément porte « present »
  GET /w/seance                    page web : lecture des bandes-annonces dans le navigateur, « + Ma liste » / « Me prévenir » (auth web)
  GET /w/seance.json               manifeste pour la page (auth web)
  GET /w/seance/v/<AAAA-Sxx>/<f>   fichier vidéo (auth web, Range géré) ; nom strictement contrôlé, aucun chemin libre
Aucune écriture : le module ne fait que lire le dossier de la séance."""
import json, os, re, sys, time

RACINE = os.environ.get("SEANCE_DIR", "/data/library/seance")
CTYPES = {".mp4": "video/mp4", ".webm": "video/webm", ".mkv": "video/x-matroska"}
SMB = os.environ.get("SEANCE_SMB", "smb://10.0.0.10/media/seance")
CLIPS = ("ouverture", "annonce", "intro-dv-atmos", "intro-atmos", "intro-dtsx", "intro-neutre")    # noms attendus dans seance/clips/ (extension libre)
EXT_CLIPS = (".mkv", ".mp4", ".m2ts", ".ts", ".webm", ".mov")


def clips():
    """Clips d'ouverture et d'intro présents dans seance/clips/ (relus à chaque appel : un clip déposé par jmorin compte tout de suite)."""
    out = {}
    try:
        noms = sorted(os.listdir(os.path.join(RACINE, "clips")))
    except OSError:
        return out
    for c in CLIPS:
        f = next((n for n in noms if os.path.splitext(n)[0].lower() == c and os.path.splitext(n)[1].lower() in EXT_CLIPS), None)
        if f:
            out[c.replace("-", "_")] = {"fichier": f, "chemin_smb": "%s/clips/%s" % (SMB, f), "taille": os.path.getsize(os.path.join(RACINE, "clips", f)),
                                         "maison": os.path.exists(os.path.join(RACINE, "clips", ".maison-%s.sha256" % c))}
    return out


def demos():
    """Catalogue des bandes-démo (clips/demos/catalogue.json, écrit par scripts/seance-demos.sh), allégé pour la box."""
    try:
        with open(os.path.join(RACINE, "clips", "demos", "catalogue.json"), encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        return []
    garde = ("fichier", "titre", "marque", "resolution", "hdr", "dv_profil", "atmos", "dtsx", "sans_perte", "duree_s", "taille", "pistes_audio",
             "chemin_smb", "roles", "sha256", "provenance")
    return [{k: x.get(k) for k in garde} for x in c.get("clips") or []]


def manifeste():
    try:
        with open(os.path.join(RACINE, "seance.json"), encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError):
        return {"semaine": None, "nb": 0, "items": [], "clips": clips(), "demos": demos(), "message": "aucune séance composée pour l'instant"}
    for x in m.get("items") or []:
        x["present"] = os.path.isfile(os.path.join(RACINE, m.get("semaine") or "", x.get("fichier") or "-"))
        x["url_web"] = "/w/seance/v/%s/%s" % (m.get("semaine"), x.get("fichier"))
    m["clips"] = clips()
    m["demos"] = demos()
    m["servi_le"] = int(time.time())
    return m


def _enfants(h):
    fe = sys.modules.get("filtre_enfants")      # pwa-verif-20261226 : cookie, identifiant, en-tête X-Profil ou ?profil=
    return fe.actif(h) if fe else h.profil_impose() == "enfants"


def get(h, chemin):
    """-> True si la route est traitée."""
    if chemin == "/api/seance":
        if not h.autorise_api():
            h.envoyer(401, {"erreur": "non autorisé"})
            return True
        h.envoyer(200, manifeste())
        return True
    if chemin in ("/w/seance", "/w/seance/", "/w/seance.json"):
        if not h.exiger_web():
            return True
        if chemin == "/w/seance.json":
            m = manifeste()
            if _enfants(h):   # REVUE-CODE M-9 (registre-20261219) : profil Enfants = titres familiaux seulement
                t = sys.modules.get("tv")
                m["items"] = [x for x in m.get("items") or [] if t and str(x.get("tmdb_id") or "").isdigit()
                              and t.titre_ok_enfants("movie" if x.get("type") == "movie" else "tv", int(x["tmdb_id"]))]
                m["nb"], m["ecartes"] = len(m["items"]), []
            h.envoyer(200, m)
        else:
            h.envoyer(200, PAGE, "text/html")
        return True
    m = re.fullmatch(r"/w/seance/v/(\d{4}-S\d\d)/(\d\d-[a-z0-9-]{1,60}\.(?:mp4|webm|mkv))", chemin)
    if m:
        if not h.exiger_web():
            return True
        if _enfants(h):      # revue-pm M-1 : le profil Enfants ne reçoit qu'un fichier dont le titre est familial (le manifeste était seul filtré)
            man = manifeste()
            it = next((x for x in man.get("items") or [] if man.get("semaine") == m.group(1) and x.get("fichier") == m.group(2)), None)
            t = sys.modules.get("tv")
            if not (it and t and str(it.get("tmdb_id") or "").isdigit() and t.titre_ok_enfants("movie" if it.get("type") == "movie" else "tv", int(it["tmdb_id"]))):
                h.envoyer(403, {"erreur": "profil Enfants : titre non familial"})
                return True
        servir(h, os.path.join(RACINE, m.group(1), m.group(2)))
        return True
    if chemin.startswith("/w/seance/"):
        h.envoyer(404, {"erreur": "inconnu"})
        return True
    return False


def servir(h, p):
    try:
        taille = os.path.getsize(p)
    except OSError:
        return h.envoyer(404, {"erreur": "fichier absent"})
    deb, fin, code = 0, taille - 1, 200
    mm = re.fullmatch(r"bytes=(\d*)-(\d*)", (h.headers.get("Range") or "").strip())
    if mm and (mm.group(1) or mm.group(2)):
        if mm.group(1):
            deb = int(mm.group(1))
            fin = int(mm.group(2)) if mm.group(2) else taille - 1
        else:
            deb = max(0, taille - int(mm.group(2)))
        fin = min(fin, taille - 1)
        if deb > fin:
            h.send_response(416)
            h.send_header("Content-Range", "bytes */%d" % taille)
            h.send_header("Content-Length", "0")
            h.end_headers()
            return
        code = 206
    h.send_response(code)
    h.send_header("Content-Type", CTYPES.get(os.path.splitext(p)[1], "application/octet-stream"))
    h.send_header("Accept-Ranges", "bytes")
    h.send_header("Content-Length", str(fin - deb + 1))
    h.send_header("Cache-Control", "private, max-age=3600")
    if code == 206:
        h.send_header("Content-Range", "bytes %d-%d/%d" % (deb, fin, taille))
    h.end_headers()
    if h.command == "HEAD":
        return
    try:
        with open(p, "rb") as f:
            f.seek(deb)
            reste = fin - deb + 1
            while reste > 0:
                b = f.read(min(262144, reste))
                if not b:
                    break
                h.wfile.write(b)
                reste -= len(b)
    except (BrokenPipeError, ConnectionResetError):
        pass


PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Séance de la semaine</title><link rel="icon" href="/icon-192.png">
<style>
:root{--bg:#0f1522;--card:#1a2335;--card2:#222d44;--txt:#eef1f7;--dim:#a9b3c7;--line:#2c3a56;--accent:#ffc400;--accent-txt:#141a26;--ok:#4cc38a;--bad:#ff7272}
@media(prefers-color-scheme:light){:root{--bg:#f3f5f9;--card:#fff;--card2:#eef2f8;--txt:#141a26;--dim:#4d586c;--line:#cfd7e4;--accent:#8a6500;--accent-txt:#fff;--ok:#137a4b;--bad:#b3261e}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font:16px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1100px;margin:0 auto;padding:12px 16px 40px}a{color:inherit}
header{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin:6px 0 12px}h1{font-size:1.3rem;margin:0}small{color:var(--dim)}
.ecran{background:#000;border-radius:12px;overflow:hidden;position:relative}video{width:100%;display:block;aspect-ratio:16/9;background:#000}
.barre{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0 16px}
button{font:inherit;border:1px solid var(--line);background:var(--card);color:var(--txt);border-radius:999px;padding:7px 14px;cursor:pointer;min-height:40px}
button.p{background:var(--accent);color:var(--accent-txt);border-color:var(--accent);font-weight:600}
#titre{font-weight:600;flex:1 1 220px}#msg{color:var(--dim);font-size:.9rem;min-height:1.2em}
ol{list-style:none;padding:0;margin:0;display:grid;gap:10px}
li{display:flex;gap:12px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:8px;cursor:pointer}
li.actif{border-color:var(--accent);background:var(--card2)}li img{width:64px;height:96px;object-fit:cover;border-radius:8px;flex:none;background:var(--card2)}
.t{font-weight:600}.s{color:var(--dim);font-size:.88rem}.b{display:inline-block;font-size:.75rem;font-weight:700;border:1px solid var(--line);border-radius:6px;padding:0 6px;margin-right:4px}
.b.k{border-color:var(--accent);color:var(--accent)}.vide{color:var(--dim)}
.ic{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round;vertical-align:-4px}
button,header a{min-height:44px}
</style></head><body><main>
<header><h1>Séance de la semaine</h1><small id="info">chargement…</small><a href="/" style="margin-left:auto"><svg class="ic" aria-hidden="true" viewBox="0 0 24 24"><path d="m12 19-7-7 7-7"/><path d="M19 12H5"/></svg> Mes demandes</a></header>
<div class="ecran"><video id="v" controls playsinline preload="metadata"></video></div>
<div class="barre"><span id="titre"></span>
<button id="suiv" class="p" type="button">Suivante <svg class="ic" aria-hidden="true" viewBox="0 0 24 24"><path d="m9 18 6-6-6-6"/></svg></button><button id="liste" type="button"><svg class="ic" aria-hidden="true" viewBox="0 0 24 24"><path d="M5 12h14"/><path d="M12 5v14"/></svg> Ma liste</button><button id="prev" type="button">Me prévenir</button></div>
<p id="msg" role="status"></p>
<ol id="l"></ol>
</main>
<script>
const $=s=>document.querySelector(s);let M=null,i=0;let P='parent';try{P=localStorage.getItem('profil')==='enfants'?'enfants':'parent'}catch(e){}
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function jouer(n,auto){if(!M||!M.items.length)return;i=(n+M.items.length)%M.items.length;const x=M.items[i];
 $('#v').src=x.url_web;$('#titre').textContent=(i+1)+'/'+M.items.length+' · '+x.titre+' — '+x.evenement;
 document.querySelectorAll('#l li').forEach((li,k)=>li.classList.toggle('actif',k===i));if(auto)$('#v').play().catch(()=>{});$('#msg').textContent='';}
async function act(a){const x=M&&M.items[i];if(!x)return;$('#msg').textContent='…';
 try{const r=await fetch('/w/action',{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'demandes'},
  body:JSON.stringify({action:a,type:x.type,tmdb:x.tmdb_id,profil:P})});const d=await r.json();$('#msg').textContent=d.message||(d.ok?'C\\'est noté.':'Échec.');}
 catch(e){$('#msg').textContent='Service injoignable.';}}
$('#suiv').onclick=()=>jouer(i+1,true);$('#liste').onclick=()=>act('liste_ajouter');$('#prev').onclick=()=>act('prevenir');
$('#v').addEventListener('ended',()=>{if(i<M.items.length-1)jouer(i+1,true);});
fetch('/w/seance.json?profil='+P).then(r=>r.json()).then(m=>{M=m;M.items=(m.items||[]).filter(x=>x.present);
 if(!M.items.length){$('#info').textContent=m.message||'aucune bande-annonce disponible';return;}
 $('#info').textContent='semaine '+m.semaine+' · '+M.items.length+' bandes-annonces · '+(m.nb_4k||0)+' en 4K';
 $('#l').innerHTML=M.items.map((x,k)=>'<li data-k="'+k+'"><img loading="lazy" alt="" src="'+esc(x.affiche||'')+'"><div><div class="t">'+esc(x.titre)+'</div><div class="s">'+esc(x.evenement)+
  '</div><div class="s"><span class="b'+(x.resolution==='2160p'?' k':'')+'">'+esc(x.resolution)+'</span><span class="b">'+esc(x.version)+'</span>'+(x.hdr&&x.hdr!=='SDR'?'<span class="b k">'+esc(x.hdr)+'</span>':'')+
  esc(Math.round(x.duree_s||0))+' s · '+esc(x.chaine||'')+'</div></div></li>').join('');
 document.querySelectorAll('#l li').forEach(li=>li.onclick=()=>jouer(+li.dataset.k,true));jouer(0,false);})
 .catch(()=>{$('#info').textContent='séance illisible';});
</script></body></html>"""
