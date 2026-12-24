# -*- coding: utf-8 -*-
"""Essai WebKit (Playwright, WebKitGTK) du lot 4 : lecture d'une VERSION MOBILE (MP4 H.264) servie avec Range par media-demandes.
WebKit sous Linux n'a pas de lecteur HLS natif (canPlayType HLS = vide) : le flux HLS est vérifié par ffprobe / ffmpeg (décodage complet de 25 s).
usage : outils/venv-playwright/bin/python scripts/pwa-lot4-webkit.py <chemin /w/mobile/m/<id>/<nom>.mp4>"""
import json, sys
from playwright.sync_api import sync_playwright
chemin = sys.argv[1]
with sync_playwright() as p:
    b = p.webkit.launch(executable_path="/root/.cache/ms-playwright/webkit-2388/pw_run.sh")
    pg = b.new_page(viewport={"width": 390, "height": 844})
    pg.goto("http://127.0.0.1:8480/health", timeout=15000)
    pg.set_content('<video id=v muted playsinline preload=auto></video>')
    r = pg.evaluate("""async (u) => {const v=document.getElementById('v');v.src=u;
      const att=(e)=>new Promise(r=>v.addEventListener(e,()=>r(e),{once:true}));
      const out={};
      out.evt=await Promise.race([att('canplay'),att('error'),new Promise(r=>setTimeout(()=>r('delai'),20000))]);
      out.erreur=v.error?v.error.code:null;out.duree=v.duration;out.w=v.videoWidth;out.h=v.videoHeight;
      try{await v.play()}catch(e){out.play=String(e)}
      await new Promise(r=>setTimeout(r,3000));out.t=v.currentTime;v.currentTime=200;await new Promise(r=>setTimeout(r,2000));out.apres_saut=v.currentTime;return out}""", "http://127.0.0.1:8480" + chemin)
    print(json.dumps(r))
    b.close()
