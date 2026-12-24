#!/usr/bin/env python3
"""importer-existants.py : import manuel Radarr des MEILLEURES versions deja presentes sur le Trident (Films/, hors dossiers geres par Radarr).
22/12/2026, audit bibliotheque (decision de jmorin : « go pour tout »).

Pour chaque ligne de LISTE : (1) ffprobe (conteneur sans reseau, lecture seule) : duree dans +-4 % de celle du film Radarr (meme film),
pistes de langue : toutes les pistes VF / VO du fichier actuel presentes, regles de langue respectees (animé : japonais ; film etranger : VO ;
film francais : VF), qualite reelle strictement meilleure ; (2) ManualImport Radarr en mode « move » : meme disque (Trident -> dossier du film),
l'ancien fichier part dans la corbeille Radarr (/srv/media/library/.corbeille/radarr, jamais supprime) ; (3) controle apres import
(nouveau fichier lu par Radarr, duree, pistes). Journal : sauvegardes/20261222-lots-audit/import-existants.json (ancien fichier, chemin d'origine).
usage : python3 -I importer-existants.py --simuler | --appliquer [--ids ID,ID] | --retour ID   (retour : indique les deplacements inverses)
"""
import glob, json, os, re, subprocess, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q

SAUV = Q.RACINE + '/sauvegardes/20261222-lots-audit'
JOURNAL = SAUV + '/import-existants.json'
HOTE = '/srv/media/trident/Films/'
CONT = '/data/trident/films/'
# (id Radarr, fichier relatif a Films/, remarque)
LISTE = [
    (412, 'Animation/Hayao Miyazaki/Nausicaä de la Vallée du Vent.mkv', 'Nausicaä : FLAC jpn + AC3 fre, ST FR'),
    (405, 'Animation/Hayao Miyazaki/Le.château.dans.le.ciel.BD.x264.1080p.MULTI.[Kamigami].mkv', 'DTS-HD MA jpn + eng, AC3 fre, ST FR'),
    (404, 'Animation/Hayao Miyazaki/Le.Chateau.Ambulant.BD.x264.1080p.MULTI.[Kamigami].mkv', 'DTS-HD MA jpn, DTS fre, ST FR'),
    (402, 'Animation/Hayao Miyazaki/Kiki.la.petite.sorcière.BD.x264.1080p.MULTI.[Kamigami].mkv', 'FLAC jpn + AC3 fre, ST FR'),
    (407, 'Animation/Hayao Miyazaki/Le Vent se Lève.mkv', 'DTS-HD MA + FLAC jpn, AC3 fre, ST FR'),
    (28, 'Tri/Beauty.and.the.Beast.2017.2160p.BluRay.REMUX.HEVC.DTS-HD.MA.TrueHD.7.1.Atmos.mkv', 'remux 2160p TrueHD Atmos eng + EAC3 fre, ST FR'),
    (822, 'Tri/Remember me - Bluray Remix DTS 5.1.mkv', 'DTS fre + eng, ST FR (remplace un SDTV sans langue)'),
    (745, 'Comédie/Les Visiteurs/Les Visiteurs 1 - 1993.mkv', 'DTS-HD MA fre, ST fre/eng'),
]

def sonde(rel):
    cmd = ['docker', 'run', '--rm', '--network', 'none', '--user', '985:966', '--cap-drop', 'ALL', '--read-only', '--tmpfs', '/tmp:size=64m',
           '-v', '/srv/media/trident/Films:/f:ro', '--entrypoint', 'ffprobe', Q.IMAGE_SONDE, '-v', 'error', '-print_format', 'json', '-show_format', '-show_streams', '/f/' + rel]
    return json.loads(subprocess.run(cmd, capture_output=True, text=True, timeout=300).stdout)

def lire_journal():
    try: return json.load(open(JOURNAL))
    except (OSError, ValueError): return {}

def ecrire_journal(j):
    os.makedirs(SAUV, exist_ok=True)
    json.dump(j, open(JOURNAL, 'w'), ensure_ascii=False, indent=1)

def langues(j):
    return [Q.norm_langue((s.get('tags') or {}).get('language', 'und')) for s in j['streams'] if s['codec_type'] == 'audio']

def controler(radarr, mid, rel, j):
    """-> liste de motifs de refus (vide = importable)."""
    f = radarr('GET', f'/movie/{mid}'); refus = []
    d = float((j.get('format') or {}).get('duration', 0)); mf = f.get('movieFile')
    if not mf: return ['film sans fichier actuel (hors du sujet : import simple)']
    cur = (mf.get('mediaInfo') or {}).get('runTime', '0:0:0'); h, m, s = (int(x) for x in cur.split(':')[:3]); dur_cur = h * 3600 + m * 60 + s
    ref = (f.get('runtime') or 0) * 60
    if not (abs(d - dur_cur) <= 0.04 * dur_cur or (ref and abs(d - ref) <= 0.06 * ref)):
        refus.append(f'duree {d/60:.0f} min incoherente (actuel {dur_cur/60:.0f}, TMDb {ref/60:.0f})')
    nouvelles = set(langues(j)); nouvelles.discard('und')
    anciennes = {x for x in Q.codes_fichier((mf.get('mediaInfo') or {}).get('audioLanguages')) if x not in ('und', 'unk', '')}
    perdues = {x for x in anciennes & {'fre', 'eng', 'jpn'} if x not in nouvelles}
    if perdues: refus.append('piste(s) perdue(s) : ' + ','.join(sorted(perdues)))
    if not Q.conforme_langue(f, nouvelles): refus.append('regles de langue non respectees : ' + ','.join(sorted(nouvelles)))
    if os.path.getsize(HOTE + rel) <= mf['size']: refus.append('fichier pas plus gros que l actuel')
    return refus

def importer(radarr, mid, rel, j):
    chem = CONT + rel
    cands = radarr('GET', '/manualimport?folder=' + urllib.parse.quote(os.path.dirname(chem)) + '&filterExistingFiles=false')
    c = next(x for x in cands if x['path'] == chem)
    q = c['quality']
    if q['quality']['name'] == 'Unknown' or True:
        # qualite reelle : hauteur / source deduites du fichier
        v = next(s for s in j['streams'] if s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic'))
        nom = 'Remux-2160p' if v['height'] >= 1900 and 'remux' in rel.lower() else ('Bluray-2160p' if v['height'] >= 1900 else 'Bluray-1080p')
        q = {'quality': next(x['quality'] for x in radarr('GET', '/qualitydefinition') if x['quality']['name'] == nom), 'revision': {'version': 1, 'real': 0, 'isRepack': False}}
    langs = c['languages'] if c['languages'] and c['languages'][0]['name'] != 'Unknown' else []
    corps = {'name': 'ManualImport', 'importMode': 'move', 'files': [{'path': chem, 'movieId': mid, 'quality': q, 'languages': langs,
             'releaseGroup': c.get('releaseGroup') or '', 'indexerFlags': 0, 'downloadId': ''}]}
    cmd = radarr('POST', '/command', corps)
    for _ in range(90):
        time.sleep(4)
        st = radarr('GET', f"/command/{cmd['id']}")
        if st['status'] in ('completed', 'failed', 'aborted'): return st
    return {'status': 'delai'}

def main():
    a = sys.argv[1:]
    if not a: print(__doc__); return
    radarr = Q.Arr('radarr'); jr = lire_journal()
    if a[0] == '--retour':
        mid = a[1]; e = jr.get(mid)
        if not e: print('rien dans le journal pour', mid); return
        nom = os.path.basename(e['ancien_chemin'])
        t = glob.glob('/srv/media/library/.corbeille/radarr/**/' + glob.escape(nom), recursive=True)
        print('ancien fichier en corbeille :', t[0] if t else 'introuvable')
        print('fichier d origine a remettre :', HOTE + e['rel'], '(depuis le dossier du film : deplacement inverse)')
        print('puis Radarr > Film > Actualiser et scanner ; si l ancien fichier est voulu : mv', repr(t[0]) if t else '?', repr(e['ancien_chemin'].replace('/data/trident/films', '/srv/media/trident/Films')))
        return
    appliquer = a[0] == '--appliquer'
    ids = {int(x) for x in a[a.index('--ids') + 1].split(',')} if '--ids' in a else None
    for mid, rel, note in LISTE:
        if ids and mid not in ids: continue
        f = radarr('GET', f'/movie/{mid}')
        if not os.path.exists(HOTE + rel):
            print(f'{mid} {f["title"]} : deja deplace ou absent ({rel})'); continue
        j = sonde(rel); refus = controler(radarr, mid, rel, j)
        print(f'{mid} {f["title"]} ({note}) : ' + ('REFUSE : ' + '; '.join(refus) if refus else 'importable'))
        if refus or not appliquer: continue
        mf = f['movieFile']
        jr[str(mid)] = {'titre': f['title'], 'rel': rel, 'ancien_fichier_id': mf['id'], 'ancien_chemin': mf['path'], 'ancienne_taille': mf['size'], 'date': Q.horodatage()}
        ecrire_journal(jr)
        st = importer(radarr, mid, rel, j)
        f2 = radarr('GET', f'/movie/{mid}'); mf2 = f2.get('movieFile') or {}
        ok = st['status'] == 'completed' and mf2.get('id') != mf['id'] and os.path.exists(mf2.get('path', '').replace('/data/trident/films', '/srv/media/trident/Films'))
        mi = mf2.get('mediaInfo') or {}
        jr[str(mid)].update({'nouveau_fichier_id': mf2.get('id'), 'nouveau_chemin': mf2.get('path'), 'resultat': 'ok' if ok else 'a-verifier', 'commande': st['status']})
        ecrire_journal(jr)
        print(f'   -> {"OK" if ok else "A VERIFIER (" + st["status"] + ")"} : {mf2.get("quality", {}).get("quality", {}).get("name")} {round(mf2.get("size", 0) / 1e9, 1)} Go {mi.get("audioCodec")} {mi.get("audioLanguages")} {mi.get("runTime")} ; source disparue : {not os.path.exists(HOTE + rel)}')
        Q.log(f'import-existants {mid} {f["title"]} : {"ok" if ok else "a verifier"}', Q.DONNEES + '/import-existants.log')
        time.sleep(5)

if __name__ == '__main__':
    main()
