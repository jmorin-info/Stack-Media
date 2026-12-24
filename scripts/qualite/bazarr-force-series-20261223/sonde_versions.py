#!/usr/bin/env python3
"""Un sous-titre FRANÇAIS existe-t-il ailleurs pour les vrais manques ? (chantier bazarr-force-series-20261223, 23/12/2026)

Pour chaque vrai manque (VO sans ST FR que Bazarr ne trouve pas), cherche une AUTRE version de la même saison qui porterait des
sous-titres français intégrés, utilisable par « Choisir la version » ou par les remplacements de langue :
  1. recherche interactive Sonarr (GET /release : rien n'est pris ni téléchargé ; Sonarr en lecture seule), budget des indexeurs
     vérifié avant chaque recherche (qualite_lib.budget_requetes, plafond des tâches de fond) ; saison entière, sauf pour un animé
     (un seul épisode : Sonarr cherche une saison d'animé épisode par épisode, ~140 requêtes par indexeur pour une saison de 30) ;
  2. garde les versions dont le nom annonce des ST FR (VOSTFR, SUBFRENCH, STFR) ou une MULTi (VF + VO : ST FR souvent présents) ;
  3. cache du débrideur lu par l'empreinte (qualite_lib.en_cache_alldebrid : le magnet ajouté par son hash seul est retiré aussitôt ;
     un magnet déjà au compte est lu, jamais retiré) ;
  4. pour les 2 premières versions en cache : ffprobe d'UN épisode lu chez le débrideur par media-stream (?hash=, rien n'est
     téléchargé sur le disque), conteneur jetable sans privilège, pour lister les pistes audio et de sous-titres.
RIEN n'est remplacé, pris ni écrit dans Sonarr / Radarr / Bazarr. Aucune requête vers la box.
Modes : --simuler (défaut sûr : liste les cibles et le budget, aucune recherche) | --appliquer (fait les recherches et sondes)
Résultat : /var/lib/autre-service/sauvegardes/bazarr-force-series-20261223/sonde-versions.json"""
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, '/srv/media-stack/scripts/qualite')
sys.dont_write_bytecode = True
import qualite_lib as Q  # noqa: E402

SONARR = 'http://127.0.0.1:8989/api/v3'
STREAM = 'http://127.0.0.1:8481/stream'
SORTIE = '/var/lib/autre-service/sauvegardes/bazarr-force-series-20261223/sonde-versions.json'
# (nom, id Sonarr, saison, épisode visé pour la sonde, langue d'origine attendue)
CIBLES = (('High School Musical: The Musical: The Series S01', 17, 1, 1),
          ('Scooby-Doo, Where Are You! S01', 36, 1, 1),
          ('Dr House S07', 10, 7, 1),
          ("L'Attaque des Titans S04 (E29-E30)", 23, 4, 29),
          ('Boruto S01', 7, 1, 1),
          ('Naruto Shippuden S01', 91, 1, 1),
          ('Naruto Shippuden S22', 91, 22, None))
ST_FR = re.compile(r'(?i)\b(vostfr|subfrench|st[ .-]?fr|vost)\b')
MULTI = re.compile(r'(?i)\b(multi|multi[ .-]?vf[f2iq]?)\b')
FFPROBE = 'read -r U; ffprobe -v error -show_entries stream=index,codec_type,codec_name:stream_tags=language,title:format=duration -of json "$U"'


def cle(n):
    with open('/srv/media-stack/secrets/apps.env', encoding='utf-8') as f:
        for l in f:
            if l.startswith(n + '='):
                return l.split('=', 1)[1].strip()
    sys.exit(f'{n} absent')


def sonarr(chemin, delai=120):
    req = urllib.request.Request(SONARR + chemin, headers={'X-Api-Key': cle('SONARR_API_KEY')})
    with urllib.request.urlopen(req, timeout=delai) as r:
        return json.load(r)


def lien(tmdb, h, s, e):
    tok = next(l.split('=', 1)[1].strip() for l in open('/srv/media-stack/secrets/stream.env') if l.startswith('STREAM_API_TOKEN='))
    q = {'type': 'episode', 'tmdb': tmdb, 'hash': h, 'kind': 'episode', 's': s, 'e': e or 1}
    req = urllib.request.Request(STREAM + '?' + urllib.parse.urlencode(q), headers={'Authorization': 'Bearer ' + tok})
    with urllib.request.urlopen(req, timeout=240) as r:
        d = json.load(r)
    return d['url'], d.get('fichier', '')


def ffprobe(url):
    base = ['docker', 'run', '--rm', '-i', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--read-only', '--tmpfs', '/tmp:size=16m',
            '--user', '65534:65534', '--memory', '256m', '--cpus', '1', '--dns', '1.1.1.1', '--dns', '1.0.0.1',
            '--entrypoint', 'sh', Q.IMAGE_SONDE, '-c', FFPROBE]
    p = subprocess.run(base, input=url + '\n', capture_output=True, text=True, timeout=240)
    d = json.loads(p.stdout or '{}')
    out = {'audio': [], 'sous_titres': []}
    for x in d.get('streams') or []:
        t = {a.lower(): b for a, b in (x.get('tags') or {}).items()}
        desc = f"{t.get('language') or 'und'}{(' « ' + t['title'] + ' »') if t.get('title') else ''} ({x.get('codec_name')})"
        if x.get('codec_type') == 'audio':
            out['audio'].append(desc)
        elif x.get('codec_type') == 'subtitle':
            out['sous_titres'].append(desc)
    return out


def main():
    mode = (sys.argv[1:] or ['--simuler'])[0]
    if mode not in ('--simuler', '--appliquer'):
        sys.exit('modes : --simuler | --appliquer')
    res = {'quand': time.strftime('%Y-%m-%d %H:%M:%S'), 'cibles': {}}
    for nom, sid, saison, ep in CIBLES:
        ok, detail = Q.budget_requetes(cout=6, fond=True)
        print(f'{nom} : budget des indexeurs {detail}', flush=True)
        if mode != '--appliquer':
            continue
        r = res['cibles'][nom] = {'budget': detail}
        if not ok:
            r['resultat'] = 'non cherché (budget des indexeurs)'
            print('  non cherché : budget', flush=True)
            continue
        serie = sonarr(f'/series/{sid}')
        # sondes-cout-20261223 : coût RÉEL (un épisode d'animé coûte bien plus que 6 requêtes), revérifié avant de chercher
        ok, detail = Q.budget_requetes(cout=max(6, Q.cout_recherche_sonarr(serie, saison=saison, episode=serie.get('seriesType') == 'anime')), fond=True)
        if not ok:
            r['resultat'] = 'non cherché (budget des indexeurs, coût réel)'
            print('  non cherché : budget (coût réel) ' + str(detail), flush=True)
            continue
        try:
            if serie.get('seriesType') == 'anime':
                # animé : Sonarr cherche une saison épisode par épisode (S04 de L'Attaque des Titans : ~140 requêtes par indexeur le
                # 23/12) -> un seul épisode cherché (celui de la sonde, ou le 1er)
                eid = next(x['id'] for x in sonarr(f'/episode?seriesId={sid}&seasonNumber={saison}')
                           if x.get('episodeNumber') == (ep or 1))
                rel = sonarr(f'/release?episodeId={eid}', delai=600)
            else:
                rel = sonarr(f'/release?seriesId={sid}&seasonNumber={saison}', delai=600)
        except Exception as e:  # noqa: BLE001
            r['resultat'] = f'recherche en échec ({type(e).__name__})'
            print('  ', r['resultat'], flush=True)
            continue
        cands = []
        for x in rel:
            t = x.get('title') or ''
            if ST_FR.search(t) or MULTI.search(t):
                cands.append({'titre': t, 'hash': (x.get('infoHash') or '').lower(), 'taille_go': round((x.get('size') or 0) / 1e9, 1),
                              'indexeur': x.get('indexer'), 'st_fr_annonce': bool(ST_FR.search(t)), 'pack': bool(x.get('fullSeason'))})
        r['versions_lues'] = len(rel)
        r['candidates'] = len(cands)
        cands.sort(key=lambda c: (not c['st_fr_annonce'], not c['pack']))
        vus, sondes = set(), 0
        r['detail'] = []
        for c in cands:
            if not c['hash'] or c['hash'] in vus or len(r['detail']) >= 8:
                continue
            vus.add(c['hash'])
            c['en_cache'] = Q.en_cache_alldebrid(c['hash'])
            if c['en_cache'] and sondes < 2:
                sondes += 1
                try:
                    url, fichier = lien(serie.get('tmdbId'), c['hash'], saison, ep)
                    c['fichier_sonde'] = fichier
                    c['pistes'] = ffprobe(url)
                except Exception as e:  # noqa: BLE001
                    c['pistes'] = f'sonde impossible ({type(e).__name__})'
            r['detail'].append(c)
            print(f"  {'CACHE' if c['en_cache'] else 'hors cache' if c['en_cache'] is False else 'cache ?'} | {c['titre']} | "
                  f"{c['taille_go']} Go | {c.get('pistes', '')}", flush=True)
        if not cands:
            print(f'  {len(rel)} version(s) lue(s), aucune n\'annonce de ST FR ni de MULTi', flush=True)
        time.sleep(20)
    if mode == '--appliquer':
        json.dump(res, open(SORTIE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('résultat :', SORTIE)
    else:
        print('[simulation] aucune recherche lancée')


if __name__ == '__main__':
    main()
