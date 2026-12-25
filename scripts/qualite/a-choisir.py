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

Usage : python3 -I a-choisir.py --simuler | --passage [--max-mesures N] | --decisions | --etat | --annuler <clé>|tout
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
    return cle not in garde and (cle not in prises or prises[cle].get('etat') == 'a-revoir')


PROFIL_SANS_MAJ = 10          # profil Radarr « Local (sans mise à niveau) » : aucune file ne remplace ces films


def carte_remux(film, e, rel, m, cm, motif, cle, h):
    """Carte d'un remux du disque prenable (mesuré chez le débrideur) -> (entrée de la liste, interne)."""
    mf = film['movieFile']
    pv = Q.entree_pistes(mf['path']) or {}
    son_p, son_c = e.get('audio'), cm['audio']
    p_im, c_im = texte_image(e['res'], e['dv'], e['hdr']), texte_image(m.get('h') or 0, m.get('dv'), m.get('hdr'))
    p_son, c_son = texte_son(son_p, ((pv.get('attendue') or {}).get('codec')) or ''), texte_son(son_c)
    p_ed = texte_edition(e.get('edition'))
    fp = {'im': p_im, 'tier': e['tier'], 'son': p_son, 'son_rang': son_p, 'ed': p_ed, 'ed_etat': '', 'master': None}
    fc = {'im': c_im, 'tier': cm['tier'], 'son': c_son, 'son_rang': son_c, 'ed': '', 'ed_etat': '', 'hybride': False, 'cadre_txt': ''}
    gagne, perd = phrases(fp, fc)
    taille = m.get('taille') or rel['size'] or 0
    entree = {'cle': cle, 'tmdb': film['tmdbId'], 'titre': film['title'], 'annee': film.get('year'),
              'possede': {'texte': f'{p_im}, son {p_son}', 'image': p_im, 'son': p_son, 'edition': p_ed, 'taille_go': round(e['taille'] / 1e9)},
              'candidate': {'texte': f'{c_im}, son {c_son} (mesuré)', 'image': c_im, 'son': c_son, 'edition': 'remux du disque',
                            'taille_go': round(taille / 1e9), 'debit_mbits': m.get('debit_video')},
              'gagne': gagne, 'perd': perd, 'raison': raison_claire(motif)}
    interne = {'film_id': film['id'], 'hash': h, 'guid': rel.get('guid'), 'indexer_id': rel.get('indexerId'), 'release': rel['title'],
               'indexeur': rel.get('indexer'), 'taille': taille, 'res': m.get('h') or 0, 'tier': cm['tier']}
    return entree, interne


def construire(radarr, max_mesures):
    S = module('sim', ICI + '/preuve/simuler-regles-v2.py')
    X = module('sae', ICI + '/preuve/simuler-audit-expert.py')
    MAP = module('map', ICI + '/mesure_avant_prise.py')
    db = sqlite3.connect(f'file:{Q.DB}?mode=ro', uri=True, timeout=30); db.row_factory = sqlite3.Row
    garde = lire(GARDE, {}); prises = lire(PRISES, {})
    mesures = lire(MESURES, {})
    lus = 0
    films_out, connues, normaux = [], {}, {}
    en_cours = {int(v.get('tmdb') or 0) for v in prises.values() if v.get('etat') in ('attente', 'envoye')}   # une prise par film à la fois
    for fid, versions in sources().items():
        try:
            film = radarr('GET', f'/movie/{fid}')
        except Exception:
            continue
        if film.get('tmdbId') in en_cours:
            continue
        e = S.etat(Q, db, film) if film.get('hasFile') else None
        if not e:
            continue
        mi = (film['movieFile'].get('mediaInfo') or {})
        duree = Q.duree_s(mi.get('runTime'))
        meilleure = None
        remux = []                                      # coherence-20261225 (constat 1) : remux du disque « remplace », gardés pour la carte
        for h, x in versions.items():
            cle = f"{film['tmdbId']}-{h[:16]}"
            if not proposable(cle, garde, prises):
                continue
            rel = release(x)
            v0, motif0 = X.juger(Q, film, e, rel, True)
            Q.REGLES_V2_FORCE.clear()
            if v0 == 'remplace' and 'remux' in str(x.get('qualite') or '').lower():
                remux.append((Q.tier_release(rel)[0], h, x, rel))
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
                                    'taille_go': round((m.get('taille') or rel['size'] or 0) / 1e9), 'debit_mbits': m.get('debit_video')},
                      'gagne': gagne, 'perd': perd, 'raison': raison_claire(motif)}
            rv = (prises.get(cle) or {})
            if rv.get('etat') == 'a-revoir' and rv.get('revoir'):        # prise refusée par la mesure avant la prise : la carte revient, dite telle quelle
                entree['perd'] = 'Tu perds ' + rv['revoir'] + (' ; ' + perd[len('Tu perds '):] if perd.startswith('Tu perds ') else '.')
                entree['raison'] = RAISON_REVOIR
            interne = {'film_id': fid, 'hash': h, 'guid': rel.get('guid'), 'indexer_id': rel.get('indexerId'), 'release': rel['title'],
                       'indexeur': rel.get('indexer'), 'taille': m.get('taille') or rel['size'], 'res': m.get('h') or 0, 'tier': cm['tier']}
            if not meilleure or cm['tier'] > meilleure[2]['tier']:
                meilleure = (entree, interne, cm)
        sans_file = film.get('qualityProfileId') == PROFIL_SANS_MAJ or not film.get('monitored')
        rx = None
        if remux and (meilleure or sans_file):
            for _, h, x, rel in sorted(remux, key=lambda r: -r[0])[:2]:        # le meilleur remux prenable (deux essais au plus)
                cle = f"{film['tmdbId']}-{h[:16]}"
                m = mesures.get(h)
                if not m or time.time() - m.get('_t', 0) > MESURE_VALIDE_S:
                    if lus >= max_mesures or SIMULER:
                        continue
                    m = MAP.mesurer(film['tmdbId'], h); m['_t'] = time.time(); mesures[h] = m; lus += 1
                if m.get('erreur'):
                    continue
                tier, dv = Q.tier_release(rel)
                c = {'rel': rel, 'tier': tier, 'dv': dv, 'audio': Q.rang_audio_release(rel['title']), 'gain_edition': 0}
                v, motif, cm = Q.juger_mesure(film, c, m, e, duree)
                if v == 'non':
                    continue
                rx = carte_remux(film, e, rel, m, cm, motif, cle, h)
                break
        if rx and meilleure:                            # les deux face à face : remux par défaut, IMAX (ou autre) de streaming proposé
            card, autre = rx[0], meilleure[0]
            card['defaut'] = 'remux'
            card['autre'] = dict(autre['candidate'], cle=autre['cle'], gagne=autre['gagne'], perd=autre['perd'], raison=autre['raison'])
            d1, d2 = card['candidate'].get('debit_mbits'), card['autre'].get('debit_mbits')
            propre = card['autre'].get('edition') or 'sa version propre'
            card['face_a_face'] = {
                'defaut': 'Remux du disque : image et son du disque' + (f', {d1:.0f} Mb/s' if d1 else '') + ' (choix par défaut).',
                'autre': f"{autre['candidate'].get('image')} : {propre}" + (f', {d2:.0f} Mb/s' if d2 else '')
                         + (f', environ {d1 / d2:.0f} fois moins de débit que le remux' if d1 and d2 and d1 / d2 >= 1.5 else '') + '.'}
            card['raison'] = ("Le remux du disque est le choix par défaut (image et son du disque, débit le plus haut). "
                              "L'autre version est proposée à côté pour ce qu'elle a en propre ; tu choisis l'une ou l'autre, ou tu gardes ton fichier.")
            soeurs = [card['cle'], autre['cle']]
            films_out.append(card)
            connues[card['cle']] = dict(rx[1], soeurs=soeurs); connues[autre['cle']] = dict(meilleure[1], soeurs=soeurs)
        elif rx and sans_file:                          # film « sans mise à niveau » : aucune file ne prendra ce remux seule
            card = rx[0]
            card['defaut'] = 'remux'
            card['raison'] = ("Ce film est réglé « sans mise à niveau » : aucune file ne prendra ce remux toute seule. "
                              "Il est proposé ici ; rien n'est pris sans ton choix.")
            films_out.append(card); connues[card['cle']] = dict(rx[1], soeurs=[card['cle']])
        elif meilleure:
            films_out.append(meilleure[0]); connues[meilleure[0]['cle']] = meilleure[1]
    ecrire(MESURES, mesures)
    films_out.sort(key=lambda x: (x['titre']))
    return films_out, connues, lus, normaux


# ------------------------------------------------------------------------------------------------ décisions
def ranger(p, sous):
    """Range une décision hors de decisions/*.json (le chemin surveillé) : traitees/ ou ignorees/. Si le déplacement échoue, le fichier est
    renommé sur place en .json.non-range : il ne correspond plus au motif surveillé, donc le service ne repart jamais en boucle."""
    if SIMULER:
        return
    try:
        d = os.path.join(DECISIONS, sous); os.makedirs(d, exist_ok=True)
        os.replace(p, os.path.join(d, time.strftime('%Y%m%d-%H%M%S-') + os.path.basename(p)))
    except OSError as e:
        L(f'{os.path.basename(p)} : rangement impossible ({type(e).__name__}) : renommé en .non-range')
        try:
            os.replace(p, p + '.non-range')
        except OSError:
            pass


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
            for k in (connues[cle].get('soeurs') or [cle]):         # garder mon fichier : aucune des versions de la carte n'est reproposée
                garde[k] = {'quand': d.get('quand') or Q.horodatage(), 'profil': d.get('profil')}
            L(f'{cle} : garder (la même version ne sera plus proposée)')
        else:
            avant = prises.get(cle) or {}
            prises[cle] = dict(connues[cle], cle=cle, tmdb=int(cle.split('-')[0]), profil=d.get('profil'), demande=d.get('quand') or Q.horodatage(),
                               etat='attente', message='prise aux heures creuses (02:00-06:00), sous le plafond de la nuit',
                               accepte_perte_vo=avant.get('etat') == 'a-revoir')   # repris en connaissance de cause sur la carte « à revoir »
            L(f'{cle} : prendre (en attente des heures creuses)')
        liste['films'] = [x for x in liste.get('films', []) if cle not in (x.get('cle'), (x.get('autre') or {}).get('cle'))]
        ranger(p, 'traitees'); faits += 1
    if faits:
        ecrire(GARDE, garde); ecrire(PRISES, prises); ecrire(LISTE, dict(liste, genere=datetime.datetime.now().isoformat(timespec='seconds')))
    return faits


LIB_RANG = {6: 'TrueHD Atmos (sans perte, avec objets)', 5: 'DTS:X (sans perte, avec objets)', 4: 'TrueHD (sans perte)', 3: 'sans perte',
            2: 'Dolby Digital Plus Atmos (avec perte)', 1: 'son compressé (avec perte)', 0: 'son inconnu'}
RAISON_REVOIR = ("La lecture faite juste avant la prise a montré que la version originale serait moins bonne que la tienne : "
                 "rien n'a été remplacé. Si tu la prends quand même, elle le sera.")


def verifier_vo(film, m):
    """Mesure avant la prise : la piste en VERSION ORIGINALE mesurée chez le débrideur ne doit pas être d'un rang inférieur à celle du fichier
    possédé (table des pistes). -> (ok, phrase). Son du fichier possédé inconnu : à revoir (rien n'est pris à l'aveugle)."""
    vo = Q.code_langue((film.get('originalLanguage') or {}).get('name'))
    e = Q.entree_pistes((film.get('movieFile') or {}).get('path')) or {}
    vo = e.get('vo') or vo
    poss = [Q.rang_audio([x[2] or '']) for x in e.get('pistes') or [] if len(x) > 2 and x[1] == vo]
    if not poss:
        return False, "le son en version originale de ton fichier n'est pas connu : comparaison impossible"
    p_vo = max(poss)
    mes = [Q.rang_piste(x) for x in m.get('pistes') or [] if Q.norm_langue(x.get('langue')) == vo]
    if not mes:
        mes = [Q.rang_piste(x) for x in m.get('pistes') or [] if Q.norm_langue(x.get('langue')) in ('und', '', None)]
    if not mes:
        return False, 'la version originale (%s) serait absente de la nouvelle version (mesuré)' % vo
    c_vo = max(mes)
    perte = (p_vo >= 3 and c_vo < 3) or (p_vo in (6, 5, 2) and c_vo not in (6, 5, 2)) or (c_vo < p_vo and bool(Q.perte_son(p_vo, c_vo)))
    if perte:
        return False, 'la version originale passerait de %s à %s (mesuré)' % (LIB_RANG.get(p_vo, p_vo), LIB_RANG.get(c_vo, c_vo))
    return True, 'version originale : %s, comme ton fichier ou mieux (mesuré)' % LIB_RANG.get(c_vo, c_vo)


def prendre(radarr, maintenant=None):
    """Prises en attente, aux heures creuses seulement : plafond commun (classe manuel), nouvelle mesure, ticket de « Choisir la version »."""
    h = (maintenant or datetime.datetime.now()).hour
    prises = lire(PRISES, {})
    att = sorted((p for p in prises.values() if p.get('etat') == 'attente'), key=lambda p: (p.get('classe') or 'manuel') != 'manuel')   # demandes de jmorin d'abord
    if not att or not (HEURES_CREUSES[0] <= h < HEURES_CREUSES[1]):
        return 0
    MAP = module('map', ICI + '/mesure_avant_prise.py')
    n = 0
    for p in att:
        ok, msg = Q.plafond_autoriser('a-choisir', 'film', (p.get('taille') or 0) / 1e9, p.get('classe') or 'manuel', p.get('release', ''))
        if not ok:
            p['message'] = 'plafond de la nuit : ' + msg; continue
        m = MAP.mesurer(p['tmdb'], p['hash'])
        if m.get('erreur'):
            p['message'] = "mesure avant la prise impossible (%s) : rien n'est pris, nouvel essai la nuit suivante" % str(m['erreur'])[:80]; continue
        film = radarr('GET', f"/movie/{p['film_id']}")
        ok_vo, phrase = verifier_vo(film, m)
        if not ok_vo and not p.get('accepte_perte_vo'):
            p.update(etat='a-revoir', revoir=phrase, message="prise refusée par la mesure avant la prise : " + phrase + " ; rien n'a été remplacé")
            L(f"{p['cle']} : à revoir : {phrase}")
            if not SIMULER:
                Q.ntfy('Remplacement à vérifier : %s (prise refusée, version originale moins bonne)' % film.get('title'),
                       "%s : %s. Rien n'a été remplacé ; la carte est de nouveau dans « À choisir »." % (film.get('title'), phrase), 2)
            continue
        mf = film.get('movieFile') or {}
        p['ancien_chemin'], p['ancien_fichier_id'] = mf.get('path'), mf.get('id')     # pour le contrôle du son après arrivée
        p['ancien_dv'] = None
        try:
            S = module('sim', ICI + '/preuve/simuler-regles-v2.py')
            db = sqlite3.connect(f'file:{Q.DB}?mode=ro', uri=True, timeout=30); db.row_factory = sqlite3.Row
            p['ancien_dv'] = (S.etat(Q, db, film) or {}).get('dv')
        except Exception:
            pass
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


def controler(radarr, maintenant=None):
    """Contrôle APRÈS ARRIVÉE, comme tout remplacement (audit-expert, E1 / c1_son_controle_apres) : quand le ticket est fini, le son du nouveau
    fichier est comparé à celui d'avant et au son promis (Q.controle_son_apres). Problème + règle active : retour arrière automatique par
    versions-prendre.py --retour (nouvelle version à la corbeille, ancienne remise) ; règle en mesure : alerte seulement."""
    prises = lire(PRISES, {})
    n = 0
    for k, p in prises.items():
        if p.get('etat') != 'envoye' or not p.get('ticket'):
            continue
        t = lire(os.path.join(TICKETS, p['ticket'] + '.json'), {})
        if t.get('etat') in ('echec', 'refuse', 'annule'):
            p.update(etat='echec', message='ticket %s : %s' % (t.get('etat'), (t.get('message') or '')[:160])); n += 1; continue
        if t.get('etat') not in ('fini', 'alerte'):
            continue
        film = radarr('GET', f"/movie/{p['film_id']}")
        S = module('sim', ICI + '/preuve/simuler-regles-v2.py')
        db = sqlite3.connect(f'file:{Q.DB}?mode=ro', uri=True, timeout=30); db.row_factory = sqlite3.Row
        e = S.etat(Q, db, film) if film.get('hasFile') else None
        if not e or (film.get('movieFile') or {}).get('id') == p.get('ancien_fichier_id'):
            continue
        r = {'ancien_chemin': p.get('ancien_chemin'), 'release': p.get('release'), 'ancien_dv': p.get('ancien_dv')}
        pb = Q.controle_son_apres(r, e) if Q.regle_v2('c1_son_controle_apres') != 'coupe' else None
        retour = f"python3 -I {Q.RACINE}/scripts/versions-prendre.py --retour {p['ticket']} --appliquer"
        if pb and Q.regle_v2('c1_son_controle_apres') == 'actif' and not SIMULER:
            rr = subprocess.run(['python3', '-I', Q.RACINE + '/scripts/versions-prendre.py', '--retour', p['ticket'], '--appliquer'],
                                capture_output=True, text=True, timeout=1800)
            p.update(etat='retour' if rr.returncode == 0 else 'alerte', controle=pb,
                     message=('son après arrivée : %s ; retour fait (ancienne version remise)' % pb) if rr.returncode == 0
                     else ('son après arrivée : %s ; retour impossible, à faire : %s' % (pb, retour)))
            Q.ntfy('Remplacement à vérifier : %s' % film['title'], '%s : %s' % (film['title'], p['message']), 2)
        elif pb:
            p.update(etat='alerte', controle=pb, message='son après arrivée : %s ; retour possible : %s' % (pb, retour))
        else:
            p.update(etat='fini', controle='son contrôlé après arrivée : rien de perdu', message='en place et contrôlée ; retour possible 30 jours : ' + retour)
        L(f"{k} : {p['message']}"); n += 1
    if n:
        ecrire(PRISES, prises)
    return n


def annuler(quoi):
    """--annuler <clé> | tout : retire de prises.json les prises EN ATTENTE (rien n'a encore été demandé à Radarr) ; la version redevient proposable."""
    prises = lire(PRISES, {})
    cles = [k for k, p in prises.items() if p.get('etat') == 'attente' and (quoi == 'tout' or k == quoi)]
    for k in cles:
        L(f'{k} : prise annulée avant envoi ({prises[k].get("release")})')
        del prises[k]
    ecrire(PRISES, prises)
    print(f'{len(cles)} prise(s) annulée(s)' + ('' if cles or quoi == 'tout' else ' : clé inconnue ou déjà envoyée (après envoi : versions-prendre.py --retour <ticket> --appliquer)'))
    return len(cles)


def main():
    global SIMULER
    a = sys.argv[1:]
    if not ({'--simuler', '--passage', '--decisions', '--etat', '--annuler'} & set(a)):
        print(__doc__); sys.exit(2)
    if '--etat' in a:
        print(json.dumps({'liste': len(lire(LISTE, {}).get('films', [])), 'garde': len(lire(GARDE, {})),
                          'prises': {k: v.get('etat') for k, v in lire(PRISES, {}).items()}}, ensure_ascii=False, indent=1)); return
    SIMULER = '--simuler' in a
    if '--annuler' in a:
        annuler(a[a.index('--annuler') + 1]); return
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
    controler(radarr)


if __name__ == '__main__':
    main()
