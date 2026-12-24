#!/usr/bin/env python3
"""Versions « à choisir » proposées à jmorin dans la page (audit-expert-integration-20261224, suite du lot 1).

Les protections du lot 1 ne prennent jamais d'office une version qui ferait perdre quelque chose (son servi, édition IMAX, Dolby Vision
non vérifié...) : elles la classent « à choisir ». Ce script :
  1. rassemble ces versions (passages de nuit : config/qualite/a-choisir/vus.jsonl ; relevés versions-reelles avec identifiant de cache) ;
  2. ne garde que ce qui peut VRAIMENT être pris : en cache chez le débrideur, LUE et MESURÉE (lot 2 : mesure_avant_prise) ; les faits montrés
     viennent de la mesure, pas du nom ;
  3. écrit config/demandes/data/qualite/a-choisir.json (644, atomique) pour la page ;
  4. lit les décisions de la page (config/demandes/data/qualite/decisions/<cle>.json) :
       « garder » : retenu durablement (la même candidate n'est plus reproposée) ;
       « prendre » : mis en attente, puis pris aux heures creuses (02:00-06:00) sous le plafond commun de la nuit (classe « manuel »),
                     après une nouvelle mesure, par le mécanisme de « Choisir la version » (ticket config/demandes/data/versions/file :
                     prise de CETTE version, import, ancienne version dans la corbeille de 30 jours, vérification après import,
                     retour arrière par film : python3 -I scripts/versions-prendre.py --retour <ticket> --appliquer) ;
     décision illisible ou de clé inconnue : ignorée, journalisée, rangée dans decisions/ignorees/, jamais exécutée.

Usage : python3 -I a-choisir.py --simuler | --passage [--max-mesures N] | --decisions | --etat
  --passage : décisions, liste (mesures : 8 au plus par passage, gardées 14 jours), prises en attente si heures creuses.
"""
import datetime, glob, importlib.util, json, os, re, sqlite3, subprocess, sys, time
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI); sys.path.insert(0, ICI + '/preuve')
import qualite_lib as Q

ETAT = os.environ.get('ACH_ETAT', Q.DONNEES + '/a-choisir')
PAGE = os.environ.get('ACH_PAGE', Q.RACINE + '/config/demandes/data/qualite')
TICKETS = os.environ.get('ACH_TICKETS', Q.RACINE + '/config/demandes/data/versions/file')
LISTE = PAGE + '/a-choisir.json'
DECISIONS = PAGE + '/decisions'
GARDE = ETAT + '/garde.json'
PRISES = ETAT + '/prises.json'
MESURES = ETAT + '/mesures.json'
CONNUES = ETAT + '/connues.json'
JOURNAL = ETAT + '/a-choisir.log'
RX_CLE = re.compile(r'^[0-9]+-[A-Za-z0-9_.-]{1,64}$')
MESURE_VALIDE_S = 14 * 86400
HEURES_CREUSES = (2, 6)
SIMULER = False


def L(m):
    print(m)
    try:
        os.makedirs(ETAT, exist_ok=True)
        with open(JOURNAL, 'a') as f:
            f.write(f'{Q.horodatage()} {m}\n')
    except OSError:
        pass


def lire(p, defaut):
    try:
        return json.load(open(p))
    except (OSError, ValueError):
        return defaut


def ecrire(p, d):
    if SIMULER:
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = os.path.join(os.path.dirname(p), '.' + os.path.basename(p) + '.tmp')
    with open(tmp, 'w') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


# ------------------------------------------------------------------------------------------------ phrases simples
def texte_image(res, dv, hdr):
    r = '4K' if res >= 1600 else '1080p' if res >= 1000 else '720p' if res >= 700 else 'SD'
    if dv and dv not in ('aucun', '?'):
        d = {'7-FEL': 'Dolby Vision complet (FEL)', '7-MEL': 'Dolby Vision (MEL)', '7-?': 'Dolby Vision du disque', '8': 'Dolby Vision', '5': 'Dolby Vision'}.get(dv, 'Dolby Vision')
    else:
        d = 'HDR10' if hdr in ('HDR10', 'HLG') else 'SDR'
    return f'{r} · {d}'


def texte_son(rang, codec=''):
    if rang is None:
        return 'inconnu'
    base = {6: 'TrueHD Atmos', 5: 'DTS:X', 4: 'TrueHD', 3: 'sans perte', 2: 'Dolby Digital Plus Atmos', 1: 'compressé', 0: 'inconnu'}[rang]
    if rang == 3 and codec:
        base = codec
    nature = ' sans perte' if rang >= 3 else (' avec perte' if rang >= 1 else '')
    return (base + nature).replace('sans perte sans perte', 'sans perte')


def texte_edition(ed):
    e = (ed or 'cinema').split(':')[0]
    return {'cinema': '', 'imax': 'IMAX', 'longue': 'version longue', 'imax+longue': 'IMAX, version longue', 'open-matte': 'image ouverte', 'autre': 'autre version'}.get(e, '')


RAISONS = [('son servi perdu', "Meilleure image, mais un son moins bon : la maison ne choisit pas à ta place."),
           ('hybride', "Le Dolby Vision de cette version a été ajouté après coup et n'a pas été vérifié ici."),
           ('P8 -> MEL', "Même image sur ta télé : changer n'apporterait rien de visible."),
           ('édition', "Ce n'est pas la même édition (IMAX ou montage) : à toi de choisir."),
           ('2160p SDR', "4K sans HDR contre ton Blu-ray : souvent un simple agrandissement."),
           ('durée', "La durée n'est pas la même : sans doute un autre montage."),
           ("piste d'origine", "Cette version n'a plus la piste son d'origine du film.")]


def raison_claire(motif):
    for k, t in RAISONS:
        if k.lower() in (motif or '').lower():
            return t
    return "Changer ferait gagner sur un point et perdre sur un autre : à toi de choisir."


def nits(x):
    return f"{int(x):,}".replace(',', '\u202f') + ' nits'


def texte_master(master):
    """Master du fichier POSSÉDÉ, mesuré dans le fichier : ce que le Dolby Vision peut apporter sur une C4 (≈ 1 000 nits de crête)."""
    if not master or not (master.get('mastering_max') or master.get('maxcll')):
        return "le master de ton fichier n'a pas pu être lu : gain inconnu"
    mm, cll = master.get('mastering_max') or 0, master.get('maxcll') or 0
    base = f"ton fichier est masterisé à {nits(mm)}" if mm else f"ton fichier monte à {nits(cll)}"
    if mm and cll:
        base += f", crête réelle {nits(cll)}"
    if mm >= 4000 or cll > 1000:
        return base + ' (mesuré) : gain réel possible sur ta C4'
    return base + ' (mesuré) : gain attendu faible sur ta C4'


def phrases(p, c):
    """Phrases « gagne / perd ». Règle : aucune phrase n'affirme un fait que la mesure contredit ou n'a pas confirmé.
    Fait mesuré -> « (mesuré) » ; fait lu seulement dans un nom -> « annoncé(e) ». p, c : faits du fichier possédé et de la candidate :
    im, tier, son, son_rang, ed, ed_etat ('mesuree' | 'annoncee' | 'contredite' | 'meme-mesuree' | ''), hybride, master (possédé)."""
    gagne, perd = [], []
    if c['hybride']:
        gagne.append(f"un Dolby Vision ajouté (mesuré : {c['im']}) ; {texte_master(p.get('master'))}")
        perd.append("l'image d'origine : ce Dolby Vision a été ajouté par un tiers à partir du streaming, non vérifié (risque de décalage "
                    "d'image) ; ton fichier actuel vient directement du disque")
    elif c['tier'] > p['tier']:
        gagne.append(f"une meilleure image ({c['im']}, mesuré)")
    elif c['tier'] < p['tier']:
        perd.append(f"l'image actuelle ({p['im']})")
    if c['son_rang'] is not None and p['son_rang'] is not None:
        if Q.perte_son(p['son_rang'], c['son_rang']):
            perd.append(f"le son ({p['son']} devient {c['son']}, mesuré)")
        elif c['son_rang'] > p['son_rang']:
            gagne.append(f"un meilleur son ({c['son']}, mesuré)")
    if c['ed_etat'] == 'meme-mesuree':
        gagne.append(f"rien sur l'édition : même édition {p['ed'] or 'cinéma'} (mesurée : même durée, même cadre)")
    else:
        if c['ed'] and c['ed'] != p['ed']:
            if c['ed_etat'] == 'mesuree':
                gagne.append(f"l'édition {c['ed']} (mesurée : l'image s'ouvre par moments)")
            elif c['ed_etat'] == 'contredite':
                gagne.append(f"peut-être pas l'édition {c['ed']} : annoncée dans le nom, non confirmée par la mesure du cadre ({c.get('cadre_txt')})")
            else:
                gagne.append(f"l'édition {c['ed']} annoncée dans le nom (pas mesurée)")
        if p['ed'] and p['ed'] != c['ed']:
            if c['ed_etat'] == 'contredite' or p.get('ed_etat') == 'mesuree':
                perd.append(f"l'édition {p['ed']} (mesurée sur ton fichier, absente de la candidate)")
            else:
                perd.append(f"peut-être l'édition {p['ed']} (annoncée dans les noms, pas mesurée)")
    g = ('Tu gagnes ' + ' et '.join(gagne) + '.') if gagne else 'Rien de mesuré en plus.'
    q = ('Tu perds ' + ' et '.join(perd) + '.') if perd else 'Rien de mesuré en moins.'
    return g.replace('Tu gagnes rien', 'Rien à gagner'), q


# ------------------------------------------------------------------------------------------------ mesure du cadre (12 positions) et du master
POSITIONS = 12
SCRIPT_CADRES_URL = r"""read -r U
for SS in %s; do
  timeout 60 ffmpeg -v info -ss $SS -i "$U" -map 0:v:0 -vf cropdetect=limit=0.1:round=2:reset=0 -frames:v 24 -f null - 2>&1 | grep -o 'crop=[0-9]*:[0-9]*:[0-9]*:[0-9]*' | tail -1
  echo "=====POS $SS"
done"""
SCRIPT_POSSEDE = r"""F="$1"
ffprobe -v error -select_streams v:0 -read_intervals "%%+#3" -show_frames -show_entries frame=side_data_list -of json "$F" 2>/dev/null
echo "=====CADRES"
for SS in %s; do
  timeout 60 ffmpeg -v info -ss $SS -i "$F" -map 0:v:0 -vf cropdetect=limit=0.1:round=2:reset=0 -frames:v 24 -f null - 2>&1 | grep -o 'crop=[0-9]*:[0-9]*:[0-9]*:[0-9]*' | tail -1
  echo "=====POS $SS"
done"""


def positions(duree):
    return [int(duree * (i + 0.5) / POSITIONS) for i in range(POSITIONS)] if duree else []


def lire_cadres(sortie):
    """Sortie « crop=...\n=====POS n » x 12 -> liste des rapports (None où rien n'a été lu). Pure, testée hors ligne."""
    out = []
    for bloc in (sortie or '').split('=====POS')[:-1]:
        r = re.findall(r'crop=(\d+):(\d+):\d+:\d+', bloc)
        w, h = (int(r[-1][0]), int(r[-1][1])) if r else (0, 0)
        out.append(round(w / h, 2) if w and h else None)
    return out


def lire_master(sortie):
    """Données de mastering (SEI) des premières images -> {mastering_max, maxcll} (nits)."""
    def frac(v):
        try:
            a, _, b = str(v).partition('/')
            return float(a) / float(b or 1)
        except (ValueError, ZeroDivisionError):
            return 0
    m = {}
    try:
        for fr in json.loads(sortie).get('frames') or []:
            for sd in fr.get('side_data_list') or []:
                if 'max_luminance' in sd and 'mastering_max' not in m:
                    m['mastering_max'] = round(frac(sd['max_luminance']))
                if 'max_content' in sd and 'maxcll' not in m:
                    m['maxcll'] = int(sd['max_content'])
    except (ValueError, AttributeError):
        pass
    return m


def cadres_candidate(MAP, tmdb, h, duree):
    try:
        url, _, _ = MAP._rl().lire_chez_debrideur('movie', tmdb, h)
    except Exception as e:
        return {'erreur': type(e).__name__}
    base = ['docker', 'run', '--rm', '-i', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--read-only', '--tmpfs', '/tmp:size=64m',
            '--user', f'{Q.PUID}:{Q.PGID}', '--memory', '768m', '--cpus', '1', '--cpu-shares', '64', '--blkio-weight', '10',
            '--dns', '1.1.1.1', '--dns', '1.0.0.1', '--entrypoint', 'sh', Q.IMAGE_SONDE, '-c', SCRIPT_CADRES_URL % ' '.join(map(str, positions(duree)))]
    try:
        p = subprocess.run(base, input=url + '\n', capture_output=True, text=True, timeout=1200)
    except subprocess.TimeoutExpired:
        return {'erreur': 'délai'}
    return {'cadres': lire_cadres(p.stdout)}


def mesure_possede(chemin, duree):
    """Fichier possédé (disque local, conteneur sans réseau, lecture seule) : master + cadre aux 12 positions."""
    try:
        p = Q._docker_sonde(SCRIPT_POSSEDE % ' '.join(map(str, positions(duree))), chemin, 1200)
    except Exception as e:
        return {'erreur': type(e).__name__}
    tete, _, reste = p.stdout.partition('=====CADRES')
    return {'master': lire_master(tete), 'cadres': lire_cadres(reste)}


def imax_mesure(cadres):
    """IMAX à cadre variable MESURÉ : au moins deux positions à ~1,90 (1,85-1,95) ET au moins deux à ≥ 2,30, dernière position (générique)
    ignorée. Plus strict que Q.cadre_variable : une scène sombre ou un générique isolé (1,62, 1,75...) ne fait pas une édition IMAX."""
    v = [x for x in (cadres or [])[:-1] if x]
    return sum(1 for x in v if 1.85 <= x <= 1.95) >= 2 and sum(1 for x in v if x >= 2.3) >= 2


def etat_edition(p_ed, c_ed, duree_p, duree_c, cad_p, cad_c):
    """-> (ed_etat candidate, ed_etat possédé). « meme-mesuree » : même durée (1 %) et même forme de cadre mesurée des deux côtés."""
    vp = [x for x in cad_p or [] if x]; vc = [x for x in cad_c or [] if x]
    p_mes = 'mesuree' if vp and imax_mesure(vp) else ''
    # même édition par la mesure : seulement quand c'est l'édition du fichier POSSÉDÉ qu'on craignait de perdre (la candidate qui ne fait
    # qu'« annoncer » une édition en plus reste une carte, avec ce que la mesure en dit)
    if p_ed and vp and vc and duree_p and duree_c and abs(duree_c - duree_p) / duree_p <= 0.01 and imax_mesure(vp) == imax_mesure(vc):
        return 'meme-mesuree', p_mes
    if 'IMAX' in (c_ed or '') and 'IMAX' not in (p_ed or ''):
        if not vc:
            return 'annoncee', p_mes
        return ('mesuree' if imax_mesure(vc) else 'contredite'), p_mes
    if 'IMAX' in (p_ed or '') and vc and not imax_mesure(vc):
        return 'contredite', p_mes
    return ('annoncee' if c_ed else ''), p_mes


def cadre_txt(cad):
    v = [x for x in cad or [] if x]
    if not v:
        return 'non lu'
    return (f'{min(v):.2f}'.replace('.', ',') + (f' à {max(v):.2f}'.replace('.', ',') if max(v) != min(v) else '') + f' aux {len(v)} points lus')


# ------------------------------------------------------------------------------------------------ candidates
def module(nom, chemin):
    s = importlib.util.spec_from_file_location(nom, chemin); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m


def release(x):
    return {'title': x['titre'], 'protocol': 'torrent', 'infoHash': x['hash'], 'guid': x.get('guid'), 'indexerId': x.get('indexer_id'),
            'indexer': x.get('indexeur') or '', 'size': x.get('taille') or int((x.get('taille_go') or 0) * 1e9),
            'quality': {'quality': {'name': x['qualite'], 'resolution': x.get('res') or 0}}, 'languages': [], 'customFormats': [], 'rejections': []}


def sources():
    """{film_id: {hash: entrée}} : vus pendant les passages, puis relevés versions-reelles (en cache, avec identifiant de cache)."""
    out = {}
    try:
        for l in open(ETAT + '/vus.jsonl'):
            try:
                x = json.loads(l)
                out.setdefault(x['film_id'], {})[x['hash']] = x
            except (ValueError, KeyError):
                pass
    except OSError:
        pass
    for p in sorted(glob.glob(Q.DONNEES + '/versions-reelles/2*/film-*.json')):
        d = lire(p, {})
        for x in d.get('releases', []):
            if x.get('utilisable') and x.get('hash') and x.get('en_cache'):
                out.setdefault(d['film'], {}).setdefault(x['hash'], dict(x, film_id=d['film'], tmdb=d.get('tmdb'), taille=int((x.get('taille_go') or 0) * 1e9)))
    return out


def proposable(cle, garde=None, prises=None):
    """Une candidate gardée (« garder ») ou déjà demandée (« prendre ») n'est plus reproposée ; une AUTRE candidate du même film peut l'être."""
    garde = lire(GARDE, {}) if garde is None else garde
    prises = lire(PRISES, {}) if prises is None else prises
    return cle not in garde and cle not in prises


def construire(radarr, max_mesures):
    S = module('sim', ICI + '/preuve/simuler-regles-v2.py')
    X = module('sae', ICI + '/preuve/simuler-audit-expert.py')
    MAP = module('map', ICI + '/mesure_avant_prise.py')
    db = sqlite3.connect(f'file:{Q.DB}?mode=ro', uri=True, timeout=30); db.row_factory = sqlite3.Row
    garde = lire(GARDE, {}); prises = lire(PRISES, {})
    mesures = lire(MESURES, {})
    lus = 0
    films_out, connues, normaux = [], {}, {}
    for fid, versions in sources().items():
        try:
            film = radarr('GET', f'/movie/{fid}')
        except Exception:
            continue
        e = S.etat(Q, db, film) if film.get('hasFile') else None
        if not e:
            continue
        mi = (film['movieFile'].get('mediaInfo') or {})
        duree = Q.duree_s(mi.get('runTime'))
        meilleure = None
        for h, x in versions.items():
            cle = f"{film['tmdbId']}-{h[:16]}"
            if not proposable(cle, garde, prises):
                continue
            rel = release(x)
            v0, motif0 = X.juger(Q, film, e, rel, True)
            Q.REGLES_V2_FORCE.clear()
            if v0 != 'a-choisir':
                continue
            m = mesures.get(h)
            if not m or time.time() - m.get('_t', 0) > MESURE_VALIDE_S:
                if lus >= max_mesures or SIMULER:
                    continue
                m = MAP.mesurer(film['tmdbId'], h); m['_t'] = time.time(); mesures[h] = m; lus += 1
            if m.get('erreur'):
                continue                                         # pas réellement prenable
            tier, dv = Q.tier_release(rel)
            c = {'rel': rel, 'tier': tier, 'dv': dv, 'audio': Q.rang_audio_release(rel['title']), 'gain_edition': 0}
            v, motif, cm = Q.juger_mesure(film, c, m, e, duree)
            edition = 'édition' in (motif0 or '')
            hybride = 'hybride' in (motif or '')
            if v == 'non' or (v == 'remplace' and not edition):
                continue                                         # sans gain, ou prise d'office par la file habituelle
            p_ed, c_ed = texte_edition(e.get('edition')), texte_edition(Q.edition_fine(rel['title']))
            mf = film['movieFile']
            cle_p = f"possede:{mf['id']}:{mf['size']}"
            mp = mesures.get(cle_p)
            if (edition or hybride) and not mp and not SIMULER and lus < max_mesures:
                mp = mesure_possede(mf['path'], duree); mesures[cle_p] = mp; lus += 1
            mp = mp or {}
            if edition and 'cadres12' not in m and not SIMULER and lus < max_mesures:
                r = cadres_candidate(MAP, film['tmdbId'], h, m.get('duree') or duree)
                if not r.get('erreur'):
                    m['cadres12'] = r['cadres']; lus += 1
            cad_c = m.get('cadres12') or []
            ed_c, ed_p = etat_edition(p_ed, c_ed, duree, m.get('duree'), mp.get('cadres'), cad_c) if edition else ('', '')
            if ed_c == 'meme-mesuree':
                v2, motif2, cm2 = Q.juger_mesure(film, c, m, dict(e, edition=Q.edition_fine(rel['title'])), duree)
                if v2 == 'remplace':                             # même édition par la mesure : remplacement normal (réponse 1 de jmorin)
                    normaux[cle] = {'film_id': fid, 'hash': h, 'guid': rel.get('guid'), 'indexer_id': rel.get('indexerId'), 'release': rel['title'],
                                    'indexeur': rel.get('indexer'), 'taille': m.get('taille') or rel['size'], 'res': m.get('h') or 0, 'tier': cm2['tier'],
                                    'motif': 'même édition prouvée par la mesure (durée et cadre) : ' + (motif2 or 'meilleure version')}
                    continue
                v, motif, cm = v2, motif2, cm2
                edition = False
            elif not edition:
                pass
            else:
                motif = motif0
            pv = Q.entree_pistes(mf['path']) or {}
            son_p = e.get('audio'); son_c = cm['audio']
            codec_p = ((pv.get('attendue') or {}).get('codec')) or ''
            p_im, c_im = texte_image(e['res'], e['dv'], e['hdr']), texte_image(m.get('h') or 0, m.get('dv'), m.get('hdr'))
            p_son, c_son = texte_son(son_p, codec_p), texte_son(son_c)
            fp = {'im': p_im, 'tier': e['tier'], 'son': p_son, 'son_rang': son_p, 'ed': p_ed, 'ed_etat': ed_p, 'master': mp.get('master')}
            fc = {'im': c_im, 'tier': cm['tier'], 'son': c_son, 'son_rang': son_c, 'ed': c_ed, 'ed_etat': ed_c, 'hybride': hybride, 'cadre_txt': cadre_txt(cad_c)}
            gagne, perd = phrases(fp, fc)
            ed_aff = {'mesuree': f'{c_ed} (mesurée)', 'contredite': f'{c_ed} annoncée, non confirmée par la mesure du cadre' if c_ed else '',
                      'annoncee': f'{c_ed} (annoncée)' if c_ed else '', 'meme-mesuree': f"{c_ed or p_ed} (même édition, mesurée)"}.get(ed_c, c_ed)
            entree = {'cle': cle, 'tmdb': film['tmdbId'], 'titre': film['title'], 'annee': film.get('year'),
                      'possede': {'texte': f'{p_im}, son {p_son}', 'image': p_im, 'son': p_son, 'edition': p_ed, 'taille_go': round(e['taille'] / 1e9)},
                      'candidate': {'texte': f'{c_im}, son {c_son} (mesuré)', 'image': c_im, 'son': c_son, 'edition': ed_aff,
                                    'taille_go': round((m.get('taille') or rel['size'] or 0) / 1e9)},
                      'gagne': gagne, 'perd': perd, 'raison': raison_claire(motif)}
            interne = {'film_id': fid, 'hash': h, 'guid': rel.get('guid'), 'indexer_id': rel.get('indexerId'), 'release': rel['title'],
                       'indexeur': rel.get('indexer'), 'taille': m.get('taille') or rel['size'], 'res': m.get('h') or 0, 'tier': cm['tier']}
            if not meilleure or cm['tier'] > meilleure[2]['tier']:
                meilleure = (entree, interne, cm)
        if meilleure:
            films_out.append(meilleure[0]); connues[meilleure[0]['cle']] = meilleure[1]
    ecrire(MESURES, mesures)
    films_out.sort(key=lambda x: (x['titre']))
    return films_out, connues, lus, normaux


# ------------------------------------------------------------------------------------------------ décisions
def ranger(p, sous):
    if SIMULER:
        return
    d = os.path.join(DECISIONS, sous); os.makedirs(d, exist_ok=True)
    os.replace(p, os.path.join(d, time.strftime('%Y%m%d-%H%M%S-') + os.path.basename(p)))


def decisions():
    connues = lire(CONNUES, {}); garde = lire(GARDE, {}); prises = lire(PRISES, {})
    liste = lire(LISTE, {'films': []})
    faits = 0
    for p in sorted(glob.glob(DECISIONS + '/*.json')):
        d = lire(p, None)
        cle = (d or {}).get('cle') if isinstance(d, dict) else None
        if not isinstance(d, dict) or not cle or not RX_CLE.match(str(cle)) or os.path.basename(p) != f'{cle}.json' \
                or d.get('decision') not in ('prendre', 'garder') or cle not in connues or str(d.get('tmdb')) != cle.split('-')[0]:
            L(f'décision ignorée (illisible ou clé inconnue) : {os.path.basename(p)}')
            ranger(p, 'ignorees'); continue
        if d['decision'] == 'garder':
            garde[cle] = {'quand': d.get('quand') or Q.horodatage(), 'profil': d.get('profil')}
            L(f'{cle} : garder (la même version ne sera plus proposée)')
        else:
            prises[cle] = dict(connues[cle], cle=cle, tmdb=int(cle.split('-')[0]), profil=d.get('profil'), demande=d.get('quand') or Q.horodatage(),
                               etat='attente', message='prise aux heures creuses (02:00-06:00), sous le plafond de la nuit')
            L(f'{cle} : prendre (en attente des heures creuses)')
        liste['films'] = [x for x in liste.get('films', []) if x.get('cle') != cle]
        ranger(p, 'traitees'); faits += 1
    if faits:
        ecrire(GARDE, garde); ecrire(PRISES, prises); ecrire(LISTE, dict(liste, genere=datetime.datetime.now().isoformat(timespec='seconds')))
    return faits


def prendre(radarr, maintenant=None):
    """Prises en attente, aux heures creuses seulement : plafond commun (classe manuel), nouvelle mesure, ticket de « Choisir la version »."""
    h = (maintenant or datetime.datetime.now()).hour
    prises = lire(PRISES, {})
    att = [p for p in prises.values() if p.get('etat') == 'attente']
    if not att or not (HEURES_CREUSES[0] <= h < HEURES_CREUSES[1]):
        return 0
    MAP = module('map', ICI + '/mesure_avant_prise.py')
    n = 0
    for p in att:
        ok, msg = Q.plafond_autoriser('a-choisir', 'film', p.get('taille') or 0, p.get('classe') or 'manuel', p.get('release', ''))
        if not ok:
            p['message'] = 'plafond de la nuit : ' + msg; continue
        m = MAP.mesurer(p['tmdb'], p['hash'])
        if m.get('erreur'):
            p['message'] = "plus disponible chez le débrideur pour l'instant : nouvel essai la nuit suivante"; continue
        film = radarr('GET', f"/movie/{p['film_id']}")
        mf = film.get('movieFile') or {}
        if not p.get('guid'):                                  # relevé sans identifiant Radarr : UNE recherche du film, dans le budget de fond
            okb, _ = Q.budget_requetes(4, fond=True)
            if not okb:
                p['message'] = 'budget des indexeurs atteint : nouvel essai la nuit suivante'; continue
            r = next((x for x in radarr('GET', f"/release?movieId={p['film_id']}", delai=300) if (x.get('infoHash') or '').lower() == p['hash']), None)
            if not r:
                p['message'] = "version plus proposée par l'indexeur"; p['etat'] = 'echec'; continue
            p['guid'], p['indexer_id'] = r['guid'], r['indexerId']
        t = {'id': time.strftime('%Y%m%d-%H%M%S') + '-ach' + p['hash'][:4], 'action': 'prendre', 'cle': f"movie:{p['tmdb']}", 'genre': 'movie',
             'tmdb': p['tmdb'], 'arr_id': p['film_id'], 'titre': film.get('title'), 'release': p['release'], 'guid': p['guid'],
             'indexerId': p['indexer_id'], 'hash': p['hash'], 'taille': p.get('taille') or 0, 'kind': 'film', 'indexeur': p.get('indexeur') or '',
             'attendu': {'res': p.get('res') or 0, 'langues': []}, 'titre_court': film.get('title'), 'garder': p.get('garder', True), 'confirme_disque': True,
             'source': 'a-choisir', 'profil': p.get('profil'), 'quand': int(time.time()), 'maj': int(time.time()), 'etat': 'demande',
             'actuelles': [{'fichier_id': mf.get('id'), 'provenance': None, 'taille': mf.get('size'), 'nom': mf.get('relativePath')}]}
        if SIMULER:
            L(f"(simulation) ticket {t['id']} pour {film.get('title')}"); continue
        os.makedirs(TICKETS, exist_ok=True)
        ecrire(os.path.join(TICKETS, t['id'] + '.json'), t)
        Q.plafond_noter('a-choisir', 'film', p.get('taille') or 0, film.get('title', ''), p.get('classe') or 'manuel')
        p.update(etat='envoye', ticket=t['id'], envoye=Q.horodatage(),
                 message=f"prise demandée ; retour : python3 -I scripts/versions-prendre.py --retour {t['id']} --appliquer")
        L(f"{p['cle']} : ticket {t['id']} déposé ({film.get('title')})"); n += 1
    ecrire(PRISES, prises)
    return n


def main():
    global SIMULER
    a = sys.argv[1:]
    if not ({'--simuler', '--passage', '--decisions', '--etat'} & set(a)):
        print(__doc__); sys.exit(2)
    if '--etat' in a:
        print(json.dumps({'liste': len(lire(LISTE, {}).get('films', [])), 'garde': len(lire(GARDE, {})),
                          'prises': {k: v.get('etat') for k, v in lire(PRISES, {}).items()}}, ensure_ascii=False, indent=1)); return
    SIMULER = '--simuler' in a
    if '--decisions' in a:
        decisions(); return
    radarr = Q.Arr('radarr')
    decisions()
    nuit = HEURES_CREUSES[0] <= datetime.datetime.now().hour < HEURES_CREUSES[1]
    films, connues, lus, normaux = construire(radarr, int(a[a.index('--max-mesures') + 1]) if '--max-mesures' in a else (0 if nuit else 8))   # la nuit : prises seulement
    ecrire(CONNUES, dict(lire(CONNUES, {}), **connues))
    if normaux:
        prises = lire(PRISES, {})
        for k, x in normaux.items():
            if k not in prises:
                prises[k] = dict(x, cle=k, tmdb=int(k.split('-')[0]), classe='qualite', garder=False, demande=Q.horodatage(), etat='attente',
                                 message='remplacement normal (même édition mesurée), pris aux heures creuses sous le plafond de la nuit')
                L(f"{k} : même édition prouvée par la mesure -> remplacement normal aux heures creuses ({x['release']})")
        ecrire(PRISES, prises)
    ecrire(LISTE, {'genere': datetime.datetime.now().isoformat(timespec='seconds'), 'films': films})
    L(f'liste : {len(films)} film(s) à choisir ({lus} mesure(s) chez le débrideur)')
    prendre(radarr)


if __name__ == '__main__':
    main()
