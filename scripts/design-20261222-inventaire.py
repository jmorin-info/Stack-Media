# -*- coding: utf-8 -*-
"""design-20261222 : inventaire des styles réellement rendus (rayons, tailles de texte, hauteurs de boutons, bordures, gris, couleurs d'accent)
sur l'accueil, la fiche Dune, la fiche Breaking Bad et la télécommande, 390x844 Chromium. Lecture seule, box simulée, POST simulés.
usage : outils/venv-playwright/bin/python scripts/design-20261222-inventaire.py <sortie.json> [--url http://127.0.0.1:8480/]"""
import json, sys, collections
from playwright.sync_api import sync_playwright
OUT = sys.argv[1]; URL = sys.argv[3] if len(sys.argv) > 3 and sys.argv[2] == "--url" else "http://127.0.0.1:8480/"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
JS = r"""(racine)=>{const R=document.querySelector(racine)||document.body,o={rayons:{},polices:{},boutons_h:{},bordures:0,elements:0,gris_texte:{},fonds:{},accent_remplis:[],textes_aide:0,pastilles:0,boutons:0,cartes_bordees:0};
const inc=(m,k)=>m[k]=(m[k]||0)+1;
R.querySelectorAll('*').forEach(e=>{const r=e.getBoundingClientRect();if(!r.width||!r.height||e.closest('svg'))return;const s=getComputedStyle(e);if(s.display==='none'||s.visibility==='hidden')return;o.elements++;
 if(parseFloat(s.borderTopLeftRadius)>0)inc(o.rayons,s.borderTopLeftRadius);
 const t=[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim());if(t){inc(o.polices,s.fontSize+' '+s.fontWeight);if(/^rgb/.test(s.color))inc(o.gris_texte,s.color)}
 const bw=['Top','Right','Bottom','Left'].filter(k=>parseFloat(s['border'+k+'Width'])>0&&s['border'+k+'Style']!=='none').length;if(bw===4){o.bordures++;if(r.width>200&&r.height>60)o.cartes_bordees++}
 if(s.backgroundColor!=='rgba(0, 0, 0, 0)')inc(o.fonds,s.backgroundColor);
 if(e.matches('button,a.bt,a[role=button],.bt a'))  {o.boutons++;inc(o.boutons_h,Math.round(r.height));if(/212, 165, 74/.test(s.backgroundColor))o.accent_remplis.push((e.getAttribute('aria-label')||e.textContent).trim().slice(0,40))}
 if(e.matches('.sous,.aide,.note,small,.detail,.explique')&&e.textContent.trim().length>40)o.textes_aide++;
 if(e.matches('.bd,.prov,.badge'))o.pastilles++;});
return o}"""
def faux(r):
    u, m = r.request.url, r.request.method
    if "/w/reprendre" in u: return r.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [], "kodi": False}))
    if m == "POST" or any(k in u for k in ("/w/tv", "/a/tv/", "/w/nouveautes", "/w/quota", "/w/assistant")):
        return r.fulfill(status=200, content_type="application/json", body="{}")
    return r.continue_()
res = {}
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1, user_agent=UA, is_mobile=True, has_touch=True, locale="fr-FR")
    c.add_init_script("try{localStorage.setItem('aide-vue','1');localStorage.setItem('nouveautes-vues','x');localStorage.setItem('vue','accueil')}catch(e){}")
    c.route("**/*", faux); pg = c.new_page()
    pg.goto(URL); pg.wait_for_selector("#l-pourtoi .tuile", timeout=40000); pg.wait_for_timeout(2500); res["accueil"] = pg.evaluate(JS, "body")
    for nom, ch, att in (("fiche-film", "movie/438631", "#tel-film .tete"), ("fiche-serie", "tv/1396", ".ep[data-eid]")):
        pg.goto(URL + "#fiche/" + ch); pg.wait_for_selector(att, timeout=40000); pg.wait_for_timeout(2500); res[nom] = pg.evaluate(JS, "#fiche"); pg.keyboard.press("Escape")
    pg.goto(URL); pg.wait_for_selector("#l-recents .tuile", timeout=40000); pg.wait_for_timeout(1000); pg.click("#tv-pastille"); pg.wait_for_timeout(1500); res["telecommande"] = pg.evaluate(JS, "#rc")
    b.close()
for k, v in res.items():
    for kk in ("rayons", "polices", "boutons_h", "gris_texte", "fonds"):
        v[kk] = dict(sorted(v[kk].items(), key=lambda x: -x[1]))
json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for k, v in res.items():
    print(f"== {k}: éléments {v['elements']}, boutons {v['boutons']}, bordures 4 côtés {v['bordures']} (cartes bordées {v['cartes_bordees']}), pastilles {v['pastilles']}, textes d'aide >40 car. {v['textes_aide']}")
    print("   rayons distincts", len(v["rayons"]), list(v["rayons"])[:14])
    print("   tailles/graisses de texte distinctes", len(v["polices"]), list(v["polices"])[:12])
    print("   hauteurs de boutons", v["boutons_h"])
    print("   couleurs de texte distinctes", len(v["gris_texte"]), " fonds distincts", len(v["fonds"]))
    print("   boutons laiton pleins", v["accent_remplis"])
