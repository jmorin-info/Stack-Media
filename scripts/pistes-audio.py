#!/usr/bin/env python3
"""V3-06 phase 1 (19/12/2026) : table des pistes audio attendues, calculée sur la station, et OBSERVATION des choix de LPM.
SPEC-PRODUIT § 3.6 (B2-01, B2-25, B3-12). LPM reste le moteur : rien n'est changé sur la box (lecture JSON-RPC seule).

Règles (par fichier) :
  animé (animation japonaise, ou série Sonarr « anime ») : japonais (+ ST FR) ; repli : français
  dessin animé (autre animation)                         : profil Parent (home) : VO (anglais) + ST FR, repli VF — règle de jmorin
                                                           « MULTi, lecture par défaut en anglais + sous-titres français », comme LPM home
                                                           (animation : jpn > eng > fre) ; profil Enfants : VF, repli VO (audit audio du 19/12)
  Champs « attendue_enfants » / « langues_enfants » : piste attendue quand le profil Kodi actif est un profil Enfants.
  film d'origine française                               : VF
  prise de vues réelles                                  : VO (+ ST FR) ; repli : VF (liste « VF seule »)
  À langue égale, meilleur codec : TrueHD Atmos > DTS:X > TrueHD > DTS-HD MA > E-AC3 JOC (Atmos) > reste (puis canaux).
  « VO en Atmos disponible » : la piste attendue n'est pas en Atmos alors qu'une piste VO l'est.

usage : python3 -I pistes-audio.py --calculer   table -> config/demandes/data/pistes-audio.json (sous DEMANDES-VERROU) ; films : pistes
                                                 réelles Radarr (mediaInfo.audioStreams) ; épisodes : langues Sonarr (sans codec par piste)
        python3 -I pistes-audio.py --observer   (minuteur, chaque minute) si une lecture est en cours : piste choisie par LPM comparée
                                                 à la table ; une ligne par lecture et par changement de piste dans
                                                 sauvegardes/pistes-audio/observations.jsonl (« bascule » si la piste change en cours de lecture)
        python3 -I pistes-audio.py --rapport    synthèse des observations (écarts, bascules) ; base de la décision de phase 2
        python3 -I pistes-audio.py --titre MOT  affiche la ligne de table des films dont le titre contient MOT
Langue ENTENDUE (23/12/2026, chantier bazarr-etiquettes-20261223) : --calculer lit le fichier d'état de l'écoute
(scripts/langues_entendues.py) ; une piste sans étiquette ou à l'étiquette contredite prend la langue entendue si la confiance de
l'écoute est haute et que le fichier n'a pas changé (même taille) ; sinon l'étiquette est gardée. Champ « entendues » : n° des pistes concernées.
Phase 2 (correction unique par le service stream.alldebrid, réglage « correction ») : NON activée ; seulement après observation
et validation sur 10 titres. Retour arrière : systemctl disable --now media-pistes-observation.timer (aucun réglage de la box à défaire).
"""
import base64, json, os, sys, time, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'qualite'))
import qualite_lib as Q
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
import langues_entendues as LE

PILE = '/srv/media-stack'
TABLE = PILE + '/config/demandes/data/pistes-audio.json'
DVERROU = PILE + '/DEMANDES-VERROU'
OBS = PILE + '/sauvegardes/pistes-audio'
STATION = '10.0.0.10'
ARR_KODI = [('/data/library/movies/', f'smb://{STATION}/media/movies/'), ('/data/library/tv/', f'smb://{STATION}/media/tv/'),
            ('/data/trident/films/', f'smb://{STATION}/trident/films/'), ('/data/trident/series/', f'smb://{STATION}/trident/series/')]
RANG = {'TrueHD Atmos': 6, 'DTS-X': 5, 'TrueHD': 4, 'DTS-HD MA': 3, 'EAC3 Atmos': 2}
# home-cinema-v2-20261224, B-7 endormie : si la barre ne décode plus le DTS (config/home-cinema/chaine-decodage.json, secours_sans_dts.actif,
# lu par qualite_lib.secours_sans_dts ; coupé), le DTS:X perd ses objets (décodé en PCM par la box) : TrueHD passe devant, à langue égale.
RANG_SANS_DTS = {'TrueHD Atmos': 6, 'TrueHD': 4, 'DTS-X': 3, 'DTS-HD MA': 3, 'EAC3 Atmos': 2}


def rangs():
    return RANG_SANS_DTS if Q.secours_sans_dts() else RANG
FAMILLE = {'TrueHD Atmos': 'truehd', 'TrueHD': 'truehd', 'DTS-X': 'dtshd_ma', 'DTS-HD MA': 'dtshd_ma', 'DTS-HD HRA': 'dtshd_hra',
           'DTS': 'dca', 'DTS-ES': 'dca', 'EAC3': 'eac3', 'EAC3 Atmos': 'eac3', 'AC3': 'ac3', 'AAC': 'aac', 'HE-AAC': 'aac',
           'FLAC': 'flac', 'MP3': 'mp3', 'Opus': 'opus', 'Vorbis': 'vorbis', 'PCM': 'pcm', 'WMA': 'wmav2'}
LANG = {'fra': 'fre', 'fr': 'fre', 'french': 'fre', 'en': 'eng', 'english': 'eng', 'ja': 'jpn', 'japanese': 'jpn', 'ger': 'ger', 'deu': 'ger'}
ISO1_2 = {'English': 'eng', 'French': 'fre', 'Japanese': 'jpn', 'German': 'ger', 'Spanish': 'spa', 'Chinese': 'chi', 'Italian': 'ita',
          'Danish': 'dan', 'Russian': 'rus', 'Norwegian': 'nor', 'Korean': 'kor', 'Swedish': 'swe', 'Dutch': 'dut', 'Turkish': 'tur',
          'Finnish': 'fin', 'Polish': 'pol', 'Hebrew': 'heb', 'Czech': 'cze', 'Arabic': 'ara', 'Romanian': 'rum', 'Portuguese': 'por',
          'Hindi': 'hin', 'Thai': 'tha', 'Icelandic': 'ice', 'Greek': 'gre', 'Hungarian': 'hun', 'Ukrainian': 'ukr'}


def norm(l):
    l = (l or '').strip().lower()
    return LANG.get(l, l)


def vers_kodi(p):
    for a, k in ARR_KODI:
        if p.startswith(a): return k + p[len(a):]
    return None


def regle(anim, japonais, vo):
    if anim and japonais: return 'anime', ['jpn', 'fre']
    if anim: return 'dessin-anime', [vo, 'fre'] if vo != 'fre' else ['fre']   # AUDIT-AUDIO 19/12 : VO + ST FR en profil Parent
    if vo == 'fre': return 'francais', ['fre']
    return 'vo-stfr', [vo, 'fre']


def choisir(pistes, langues):
    """pistes : [(index, langue, codec, canaux)] -> (piste retenue, langue servie)"""
    R = rangs()
    for l in langues:
        c = [p for p in pistes if p[1] == l]
        if c:
            return max(c, key=lambda p: (R.get(p[2], 0), p[3] or 0, -p[0])), l
    und = [p for p in pistes if p[1] in ('und', '')]   # langue non étiquetée : on ne peut juger que le codec
    if und and len(und) == len(pistes):
        return max(und, key=lambda p: (R.get(p[2], 0), p[3] or 0, -p[0])), 'und'
    return None, None


def corriger(langues, hautes):
    """Langues des pistes (dans l'ordre) corrigées par l'écoute (n° de piste -> langue entendue, confiance haute)."""
    return [norm(hautes[i]) if i in hautes else l for i, l in enumerate(langues)]


def calculer(etat=None):
    table = {}
    etat = LE.charger() if etat is None else etat
    for f in Q.Arr('radarr')('GET', '/movie'):
        mf = f.get('movieFile') if f.get('hasFile') else None
        k = mf and vers_kodi(mf['path'])
        if not k: continue
        mi = mf.get('mediaInfo') or {}
        hautes = LE.pistes_hautes(etat, mf['path'], mf.get('size'))
        pistes = [(i, norm(hautes.get(i) or a.get('language')), a.get('codec', ''), a.get('channels')) for i, a in enumerate(mi.get('audioStreams') or [])
                  if 'comment' not in (a.get('title') or '').lower()]
        vo = ISO1_2.get((f.get('originalLanguage') or {}).get('name'), 'und')
        anim = 'Animation' in (f.get('genres') or [])
        nom, langues = regle(anim, vo == 'jpn', vo)
        p, servie = choisir(pistes, langues)
        vo_atmos = any(x[1] == vo and 'Atmos' in x[2] for x in pistes)
        meilleure_vo, _ = choisir(pistes, [vo])
        l_enf = ['fre', vo] if anim else langues          # profil Enfants : VF d'abord pour toute l'animation
        p_enf, _ = choisir(pistes, l_enf)
        table[k] = {'type': 'film', 'titre': f"{f['title']} ({f.get('year')})", 'regle': nom, 'vo': vo, 'langues_voulues': langues,
                    'attendue': p and {'index': p[0], 'langue': p[1], 'codec': p[2], 'famille': FAMILLE.get(p[2], p[2].lower()), 'canaux': p[3]},
                    'repli': bool(servie and servie != langues[0]),
                    'meilleure_vo': meilleure_vo and {'index': meilleure_vo[0], 'codec': meilleure_vo[2], 'famille': FAMILLE.get(meilleure_vo[2], '')},
                    'vo_atmos_disponible': bool(p and vo_atmos and 'Atmos' not in p[2]),
                    'langues_enfants': l_enf,
                    'attendue_enfants': p_enf and {'index': p_enf[0], 'langue': p_enf[1], 'codec': p_enf[2], 'famille': FAMILLE.get(p_enf[2], p_enf[2].lower()), 'canaux': p_enf[3]},
                    'pistes': [list(x) for x in pistes]}
        if hautes:
            table[k]['entendues'] = sorted(hautes)
    sonarr = Q.Arr('sonarr')
    for s in sonarr('GET', '/series'):
        if not (s.get('statistics') or {}).get('episodeFileCount'): continue
        vo = ISO1_2.get((s.get('originalLanguage') or {}).get('name'), 'und')
        anim = s.get('seriesType') == 'anime' or 'Animation' in (s.get('genres') or []) or 'Anime' in (s.get('genres') or [])
        nom, langues = regle(anim, s.get('seriesType') == 'anime' or vo == 'jpn', vo)
        for ef in sonarr('GET', f"/episodefile?seriesId={s['id']}"):
            k = vers_kodi(ef['path'])
            if not k: continue
            mi = ef.get('mediaInfo') or {}
            hautes = LE.pistes_hautes(etat, ef['path'], ef.get('size'))
            ls = corriger([norm(x) for x in (mi.get('audioLanguages') or '').split('/')], hautes)
            ls = [x for x in ls if x.strip()] if not hautes else [x or 'und' for x in ls]
            servie = next((l for l in langues if l in ls), None)
            l_enf = ['fre', vo] if anim else langues
            servie_e = next((l for l in l_enf if l in ls), None)
            table[k] = {'type': 'episode', 'titre': s['title'], 'regle': nom, 'vo': vo, 'langues_voulues': langues,
                        'attendue': servie and {'langue': servie}, 'repli': bool(servie and servie != langues[0]), 'langues': ls,
                        'langues_enfants': l_enf, 'attendue_enfants': servie_e and {'langue': servie_e}}
            if hautes:
                table[k]['entendues'] = sorted(hautes)
    return table


def prendre_dverrou():
    for _ in range(30):
        try:
            fd = os.open(DVERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            os.write(fd, f'pistes-audio V3-06 pid {os.getpid()} {time.strftime("%F %T")}\n'.encode()); os.close(fd); return True
        except FileExistsError:
            time.sleep(10)
    return False


def sec(cle, fichier):
    for l in open(f'{PILE}/secrets/{fichier}', encoding='utf-8'):
        if l.startswith(cle + '='): return l.split('=', 1)[1].strip()


def rpc(methode, params=None):
    return lc.kodi_rpc(methode, params, timeout=15)      # lib_commun (22/12/2026)


def observer():
    try:
        joueurs = rpc('Player.GetActivePlayers')
    except Exception:
        return 0   # box éteinte ou injoignable : rien à observer
    v = [j for j in joueurs if j.get('type') == 'video']
    if not v: return 0
    pid = v[0]['playerid']
    item = rpc('Player.GetItem', {'playerid': pid, 'properties': ['file']})['item']
    pr = rpc('Player.GetProperties', {'playerid': pid, 'properties': ['currentaudiostream', 'audiostreams', 'time', 'speed']})
    cur = pr.get('currentaudiostream') or {}
    f = item.get('file') or ''
    os.makedirs(OBS, exist_ok=True)
    etat_f = OBS + '/derniere.json'
    try: dern = json.load(open(etat_f))
    except Exception: dern = {}
    cle = [f, cur.get('index'), norm(cur.get('language')), cur.get('codec')]
    if dern.get('cle') == cle:
        json.dump({'cle': cle, 't': time.time()}, open(etat_f, 'w')); return 0
    t = json.load(open(TABLE)).get(f) if os.path.exists(TABLE) else None
    try:
        enf = 'enfant' in str((rpc('Profiles.GetCurrentProfile') or {}).get('label') or '').lower()
    except Exception:
        enf = False
    att = ((t or {}).get('attendue_enfants') if enf else None) or (t or {}).get('attendue') or {}   # AUDIT-AUDIO 19/12 : piste selon le profil Kodi
    ecart = None
    if t and att:
        if att.get('langue') != 'und' and norm(cur.get('language')) != att.get('langue'): ecart = 'langue'
        elif t['type'] == 'film' and att.get('famille') and (cur.get('codec') or '').lower() != att['famille']: ecart = 'codec'
    ligne = {'date': time.strftime('%F %T'), 'fichier': f, 'titre': (t or {}).get('titre') or item.get('label'),
             'choisie': {'index': cur.get('index'), 'langue': norm(cur.get('language')), 'codec': cur.get('codec'), 'canaux': cur.get('channels'),
                         'nom': cur.get('name')},
             'attendue': att or None, 'regle': (t or {}).get('regle'), 'ecart': ecart if t else 'hors-table',
             'bascule': dern.get('cle', [None])[0] == f and time.time() - dern.get('t', 0) < 180, 'vo_atmos_disponible': (t or {}).get('vo_atmos_disponible', False),
             'position': pr.get('time')}
    with open(OBS + '/observations.jsonl', 'a', encoding='utf-8') as o:
        o.write(json.dumps(ligne, ensure_ascii=False) + '\n')
    json.dump({'cle': cle, 't': time.time()}, open(etat_f, 'w'))
    return 0


def rapport():
    try: L = [json.loads(l) for l in open(OBS + '/observations.jsonl', encoding='utf-8')]
    except FileNotFoundError: L = []
    from collections import Counter
    print(f'{len(L)} observations ; écarts : {dict(Counter(x["ecart"] for x in L))} ; bascules : {sum(1 for x in L if x["bascule"])}')
    for x in L[-15:]:
        print(f"  {x['date']} {x['titre'][:40]:40} choisie {x['choisie']['langue']}/{x['choisie']['codec']} "
              f"attendue {(x['attendue'] or {}).get('langue')}/{(x['attendue'] or {}).get('codec', '-')} écart={x['ecart']}{' BASCULE' if x['bascule'] else ''}")
    return 0


def main(a):
    if not a or a[0] not in ('--calculer', '--observer', '--rapport', '--titre'):
        print(__doc__); return 2
    if a[0] == '--observer': return observer()
    if a[0] == '--rapport': return rapport()
    if a[0] == '--titre':
        t = json.load(open(TABLE))
        for k, v in t.items():
            if v['type'] == 'film' and a[1].lower() in v['titre'].lower(): print(json.dumps(v, ensure_ascii=False, indent=1))
        return 0
    table = calculer()
    from collections import Counter
    films = [v for v in table.values() if v['type'] == 'film']
    print(f"{len(films)} films, {len(table) - len(films)} épisodes ; règles films : {dict(Counter(v['regle'] for v in films))}")
    print(f"films en repli (langue voulue absente) : {sum(1 for v in films if v['repli'])} ; sans piste : {sum(1 for v in films if not v['attendue'])} ; "
          f"« VO en Atmos disponible » : {sum(1 for v in films if v['vo_atmos_disponible'])}")
    print(f"films où la 1re piste de la langue voulue n'est pas la meilleure (cas B2-25) : "
          f"{sum(1 for v in films if v['attendue'] and min((p[0] for p in v['pistes'] if p[1] == v['attendue']['langue']), default=-1) != v['attendue']['index'])}")
    if not prendre_dverrou():
        # REPAR-V3 (19/12) : verrou tenu par un autre chantier = situation normale, pas un échec (évite OnFailure/ntfy) ; la table de la veille reste en place
        print('DEMANDES-VERROU tenu par un autre chantier depuis 5 min : table non écrite (celle de la veille reste valable)'); return 0
    try:
        tmp = TABLE + '.tmp'
        json.dump(table, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False)
        st = os.stat(os.path.dirname(TABLE)); os.chown(tmp, st.st_uid, st.st_gid); os.chmod(tmp, 0o644)
        os.replace(tmp, TABLE)
        print(f'table écrite : {TABLE} ({os.path.getsize(TABLE) // 1024} Ko)')
    finally:
        if open(DVERROU).read().startswith('pistes-audio V3-06'): os.remove(DVERROU)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
