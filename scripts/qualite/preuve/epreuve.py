#!/usr/bin/env python3
"""Épreuve de bout en bout (qualite-preuve-20261223) : pour un titre, la MEILLEURE version réellement disponible en cache, établie
indépendamment (toutes les releases de la recherche interactive de Radarr / Sonarr, donc de tous les indexeurs branchés, classées par la
référence de jmorin, reference.py ; règle des guides « jamais de piste VF ou VO locale perdue » ; présence en cache AllDebrid vérifiée par
le hash seul, magnet de test supprimé aussitôt, jamais ceux du compte), comparée à :
  a) ce que le système a pris (fichier actuel, qualité RÉELLE : mediaInfo + Dolby Vision lu par dovi_tool quand il est connu) ;
  b) ce que le système prendrait aujourd'hui : la décision de Radarr / Sonarr (première release acceptée, dans l'ordre qu'ils renvoient)
     et celle des scripts de remplacement (qualite_lib.candidats + meilleur_que), sans rien prendre.
Chaque écart reçoit sa cause (profil « Local » jamais réévalué, plafond du profil, rejet par le profil et motif, mal classée, hors cache,
cache non vérifiable (TorrentLeech sans infohash), langue, rien de mieux).

BUDGET : avant chaque recherche, compteur réel de Prowlarr (Q.budget_requetes, plafond de fond 150/h, 100/h de 17:00 à 23:00) et
réservation du coût (Q.reserver_requetes / liberer_requetes ; Sonarr : Q.cout_recherche_sonarr) ; jamais de recherche de SAISON d'un
animé (un épisode seulement) ; pause entre deux recherches. Rien n'est téléchargé, rien n'est écrit dans Radarr / Sonarr.

Usage :
  python3 -I epreuve.py --simuler [--titres film:ID,serie:ID:SAISON,...] [--pause 60]   (défaut : la liste des 20 de l'épreuve du 23/12)
  python3 -I epreuve.py --nuit [--n 2]          deux titres tirés au hasard (épreuve permanente), dans le budget
  python3 -I epreuve.py --rapport               regénère config/qualite/preuve/epreuve-dernier.md depuis la base
Base : config/qualite/preuve/verite.db (table epreuve)."""
import datetime, json, os, random, re, sqlite3, sys, time
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.dirname(ICI))
import qualite_lib as Q          # noqa: E402
import reference as REF          # noqa: E402

SORTIE = '/srv/media-stack/config/qualite/preuve'
DB = SORTIE + '/verite.db'
JOURNAL = SORTIE + '/epreuve.log'
COUT_FILM = 4                      # mesuré le 23/12 : C411 par identifiant + TorrentLeech par texte (titre, titre original)
MAX_CACHE = 8                      # vérifications de cache par titre au plus
ECHANTILLON_20 = ['film:927', 'film:1106', 'film:786', 'film:705', 'film:713', 'film:613', 'film:261', 'film:110', 'film:26', 'film:745',
                  'film:849', 'film:404', 'film:704', 'film:969', 'serie:18:1', 'serie:54:1', 'serie:26:1', 'serie:1:1', 'serie:23:1', 'serie:69:1']
ORDRE_DIM = ('refus', 'résolution', 'remux', 'image', 'source', 'son (classe)', 'langue', 'son (fin)')


def L(m):
    Q.log(m, JOURNAL)


def base():
    os.makedirs(SORTIE, exist_ok=True)
    c = sqlite3.connect(DB, timeout=60)
    c.execute('''CREATE TABLE IF NOT EXISTS epreuve(cle TEXT, date TEXT, titre TEXT, type TEXT, possede TEXT, meilleure TEXT, radarr_prendrait TEXT,
                 audit_prendrait TEXT, verdict TEXT, cause TEXT, detail TEXT, PRIMARY KEY(cle, date))''')
    return c


def type_titre(obj):
    g = {x.lower() for x in obj.get('genres', [])}
    o = Q.code_langue((obj.get('originalLanguage') or {}).get('name'))
    if 'animation' in g or 'anime' in g or obj.get('seriesType') == 'anime':
        return 'anime' if o == 'jpn' else ('fr' if o == 'fre' else 'dessin')
    return 'fr' if o == 'fre' else 'vo'


# ---------------------------------------------------------------- qualité RÉELLE d'un fichier, sur l'échelle de la référence
def cle_fichier(f, typ, dv_lu=None):
    """f : movieFile / episodeFile de Radarr/Sonarr. -> (clé comparable à reference.analyser()['cle'][:8], libellé)."""
    mi = f.get('mediaInfo') or {}
    q = (f.get('quality') or {}).get('quality', {}).get('name', '') or ''
    res = Q.classe_resolution(mi.get('resolution'), q)
    remux = 'remux' in q.lower() or Q.debit_mbits(f.get('size'), mi.get('runTime')) >= Q.SEUIL_REMUX.get(res, 999)
    dr = (mi.get('videoDynamicRangeType') or '')
    if dv_lu and dv_lu not in ('?', 'aucun'):
        img = {'7-FEL': '7-FEL', '7-MEL': '7-MEL', '7-?': '7-?', '8': '8', '5': '5'}.get(dv_lu, '8')
    elif 'DV' in dr:
        img = '8' if ('HDR' in dr) else '5'
    elif 'HDR' in dr or 'HLG' in dr or 'PQ' in dr:
        img = 'HDR10'
    else:
        img = 'SDR'
    ql = q.lower()
    fine = 5 if remux else (4 if ql.startswith('bluray') else 3 if 'webdl' in ql else 2 if 'webrip' in ql else 1 if 'tv' in ql else 0)
    codecs = ' '.join(filter(None, [mi.get('audioCodec') or ''] + [str(a.get('codec', '')) for a in (mi.get('audioStreams') or [])]))
    a = codecs.lower().replace('dts-x', 'dts:x')
    if 'truehd' in a and 'atmos' in a: son = (4, 9)
    elif 'dts:x' in a or 'dts x' in a: son = (4, 8)
    elif 'truehd' in a: son = (3, 7)
    elif 'dts-hd ma' in a or 'dts-hd' in a and 'hra' not in a: son = (3, 6)
    elif 'flac' in a or 'pcm' in a: son = (3, 5)
    elif ('eac3' in a or 'e-ac-3' in a) and 'atmos' in a: son = (2, 4)
    elif a.strip(): son = REF.son(a.replace(' ', '.'))
    else: son = (0, 0)
    if son == (0, 0) and a.strip():
        son = (1, 1)
    if f.get('sceneName'):
        # Sonarr ne donne souvent que le codec de la PREMIÈRE piste (la VF) : le nom d'origine, tenu dans 76 fichiers sur 76 lus le 23/12,
        # complète le son réel (jamais à la baisse).
        son = max(son, REF.son(f['sceneName']))
    langs = Q.codes_fichier(mi.get('audioLanguages'))
    connues = {x for x in langs if x not in ('und', 'unk', '')}
    if typ == 'fr':
        l_rang = 1 if ('fre' in connues or not connues) else 0
    elif 'fre' in connues and len(connues) >= 2:
        l_rang = 3
    elif connues and connues != {'fre'}:
        l_rang = 2
    elif connues == {'fre'}:
        l_rang = 1
    else:
        l_rang = 2                     # langue inconnue : supposée VO (mieux que rien)
    cle = (1, res, 1 if remux else 0, REF.IMAGE[img], fine, son[0], l_rang, son[1])
    lib = f"{res}p {'remux' if remux else q} {REF.LIBELLE_IMAGE[REF.IMAGE[img]]} son{son[0]}.{son[1]} {'/'.join(sorted(connues)) or '?'}"
    return cle, lib


def dv_lu(fichier_id, taille):
    try:
        c = sqlite3.connect(f'file:{Q.DB}?mode=ro', uri=True, timeout=10)
        r = c.execute('SELECT dv FROM sonde WHERE fichier_id=? AND taille=? AND (erreur IS NULL OR erreur="")', (fichier_id, taille)).fetchone()
        c.close()
        return r[0] if r else None
    except Exception:
        return None


def etat_cache(db, film):
    """Q.etat_film sans nouvelle sonde : le Dolby Vision est repris de la table sonde (déjà lu par dovi_tool) s'il y est."""
    e = Q.etat_film(db, film, sonder=False)
    if e and e['dv'] == '?':
        r = db.execute('SELECT dv, hdr FROM sonde WHERE fichier_id=? AND taille=? AND (erreur IS NULL OR erreur="")', (e['fichier_id'], e['taille'])).fetchone()
        if r:
            e['dv'] = r[0]; e['hdr'] = r[1] if r[1] and r[1] != '?' else e['hdr']
            e['tier'] = Q.tier_fichier(e['res'], e['qualite'], e['dv'], e['hdr'])
    return e


def sonde_reelle(service, fid):
    """Lecture réelle du fichier possédé (verite-fichier.py --fichier : ffprobe + dovi_tool, réseau coupé, priorité basse, lecture partielle).
    Radarr / Sonarr ne donnent que le codec de la PREMIÈRE piste (souvent la VF) : sans cette lecture, un remux TrueHD Atmos passe pour de l'AC3.
    -> (dv, (classe, fin) du son) ou None."""
    import subprocess
    try:
        p = subprocess.run(['/usr/bin/nice', '-n', '15', '/usr/bin/python3', '-I', os.path.join(ICI, 'verite-fichier.py'), '--fichier', f'{service}:{fid}'],
                           capture_output=True, text=True, timeout=900)
        t = p.stdout
        d = json.loads(t[t.index('{'):t.rindex('}') + 1])
        r = d.get('reel'); r = json.loads(r) if isinstance(r, str) else r
        if not r or r.get('erreur'):
            return None
        vf = _verite()
        return r.get('dv') or 'aucun', vf.classe_son_reelle(r.get('audio') or [])
    except Exception:
        return None


def _verite():
    import importlib.util
    sp = importlib.util.spec_from_file_location('verite_fichier', os.path.join(ICI, 'verite-fichier.py'))
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    return m


def avec_sonde(cle_lib, sonde):
    """Remplace l'image et le son de la clé (tirés des métadonnées) par ceux lus dans le fichier."""
    cle, lib = cle_lib
    if not sonde or len(cle) < 8:
        return cle_lib
    dv, son = sonde
    img = {'7-FEL': '7-FEL', '7-MEL': '7-MEL', '8': '8', '5': '5'}.get(dv)
    i = REF.IMAGE[img] if img else cle[3]
    cle = cle[:3] + (i,) + cle[4:5] + (son[0],) + cle[6:7] + (son[1],)
    lib = lib.replace(REF.LIBELLE_IMAGE[cle_lib[0][3]], REF.LIBELLE_IMAGE[i], 1)
    return cle, re.sub(r'son\d\.\d', f'son{son[0]}.{son[1]}', lib) + ' [lu]'


def premiere_diff(a, b):
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return ORDRE_DIM[i] if i < len(ORDRE_DIM) else '?'
    return None


# ---------------------------------------------------------------- recherche dans le budget
def attendre_budget(cout, motif, delai_max=3600):
    t0 = time.time()
    while True:
        ok, detail = Q.budget_requetes(cout, fond=True)
        if ok:
            return Q.reserver_requetes(cout, motif), detail
        if time.time() - t0 > delai_max:
            return None, detail
        L(f'budget : {detail} : attente 5 min ({motif})')
        time.sleep(300)


def chercher(api, chemin, cout, motif):
    avant = Q.requetes_derniere_heure() or {}
    rid, detail = attendre_budget(cout, motif)
    if rid is None and not detail.startswith('prowlarr'):
        return None, f'budget insuffisant ({detail})', 0
    L(f'recherche {motif} (coût déclaré {cout}) ; budget avant : {detail}')
    try:
        rel = api('GET', chemin, delai=600)
    except Exception as e:
        rel = None
        detail = f'échec de la recherche : {type(e).__name__}'
    finally:
        time.sleep(3)
        Q.liberer_requetes(rid)
    apres = Q.requetes_derniere_heure() or {}
    reel = max([apres.get(k, 0) - avant.get(k, 0) for k in apres] or [0])
    return rel, detail, reel


# ---------------------------------------------------------------- une épreuve
def classer(releases, obj, locales, typ, pack=False):
    out = []
    for r in releases:
        if r.get('protocol') != 'torrent':
            continue
        if pack and not r.get('fullSeason'):
            continue
        if any('Unable to identify' in x or 'Unknown Series' in x or 'Unknown Movie' in x for x in (r.get('rejections') or [])):
            continue                                   # release non rattachable au titre (pack d'une série complète mal nommé, autre œuvre)
        if (r.get('quality') or {}).get('quality', {}).get('name', '') in ('Unknown', ''):
            continue                                   # qualité illisible : jamais « meilleure » sur une supposition
        if not pack and r.get('mappedMovieId') and r['mappedMovieId'] != obj.get('id'):
            continue
        langs = [l['name'] for l in r.get('languages') or []]
        a = REF.analyser(r['title'], typ, langs, r.get('size') or 0)
        ok_l, motif_l = Q.langue_ok(obj, locales, r)
        out.append({'r': r, 'a': a, 'cle': a['cle'], 'langue_ok': ok_l, 'motif_langue': motif_l,
                    'indexeur': re.sub(r'\s*\(Prowlarr\)', '', r.get('indexer') or '?'), 'hash': (r.get('infoHash') or '').lower()})
    out.sort(key=lambda c: c['cle'], reverse=True)
    return out


def epreuve_titre(cible, db, pause=0):
    R, S = Q.Arr('radarr'), Q.Arr('sonarr')
    parts = cible.split(':')
    if parts[0] == 'film':
        obj = R('GET', f'/movie/{int(parts[1])}'); api = R; typ = type_titre(obj)
        f = obj.get('movieFile') if obj.get('hasFile') else None
        possede = cle_fichier(f, typ, dv_lu(f['id'], f['size'])) if f else ((0,), 'aucun fichier')
        if f:
            possede = avec_sonde(possede, sonde_reelle('radarr', obj['id']))
        locales = Q.codes_fichier((f or {}).get('mediaInfo', {}).get('audioLanguages')) if f else set()
        rel, budget, reel = chercher(R, f"/release?movieId={obj['id']}", COUT_FILM, f"film {obj['title']}")
        titre = f"{obj['title']} ({obj.get('year')})"; pack = False
        profil = obj.get('qualityProfileId')
    else:
        sid, saison = int(parts[1]), int(parts[2])
        obj = S('GET', f'/series/{sid}'); api = S; typ = type_titre(obj)
        efs = [e for e in S('GET', f'/episodefile?seriesId={sid}') if e.get('seasonNumber') == saison]
        eps = [e for e in S('GET', f'/episode?seriesId={sid}&seasonNumber={saison}') if e.get('seasonNumber') == saison]
        if efs:
            cles = [(cle_fichier(e, typ), e) for e in efs]
            (possede, pire) = min(cles, key=lambda c: c[0][0])          # le maillon faible de la saison
            possede = avec_sonde(possede, sonde_reelle('sonarr', pire['id']))
            possede = (possede[0], possede[1] + f' (pire des {len(efs)} épisodes)')
        else:
            possede = ((0,), 'aucun fichier')
        locales = set().union(*[Q.codes_fichier((e.get('mediaInfo') or {}).get('audioLanguages')) for e in efs]) if efs else set()
        titre = f"{obj['title']} S{saison:02d}"; profil = obj.get('qualityProfileId')
        if obj.get('seriesType') == 'anime':
            # jamais de recherche de saison d'un animé : UN épisode (le premier de la saison), coût réel déclaré
            ep = next((e for e in sorted(eps, key=lambda e: e['episodeNumber']) if e['episodeNumber'] >= 1), None)
            cout = Q.cout_recherche_sonarr(obj, 1, saison, episode=True)
            rel, budget, reel = chercher(S, f"/release?episodeId={ep['id']}", cout, f'animé {titre}E{ep["episodeNumber"]:02d} (épisode seul)')
            pack = False
            titre += f" (épisode {ep['episodeNumber']} : pas de recherche de saison d'un animé)"
            # comparer à l'épisode possédé correspondant
            efe = next((e for e in efs if e['id'] == ep.get('episodeFileId')), None)
            if efe:
                possede = avec_sonde(cle_fichier(efe, typ), sonde_reelle('sonarr', efe['id']))
        else:
            cout = Q.cout_recherche_sonarr(obj, len(eps), saison)
            rel, budget, reel = chercher(S, f'/release?seriesId={sid}&seasonNumber={saison}', cout, f'série {titre}')
            pack = True
    res = {'cle': cible, 'titre': titre, 'type': typ, 'profil': profil, 'possede': possede[1], 'cout_reel': reel, 'budget': budget}
    if rel is None:
        res.update(verdict='non éprouvé', cause=budget)
        return res
    tous = classer(rel, obj, locales, typ, pack=pack)
    # Décision de Radarr / Sonarr : première release acceptée dans l'ordre renvoyé (aucune prise)
    ordre_arr = [r for r in rel if r.get('protocol') == 'torrent' and (not pack or r.get('fullSeason'))]
    accept = [r for r in ordre_arr if not r.get('rejected')]
    arr_choix = accept[0] if accept else None
    # Décision des scripts de remplacement (films) : qualite_lib.candidats + meilleur_que
    audit_choix = None
    if parts[0] == 'film' and obj.get('hasFile'):
        try:
            etat = etat_cache(Q.base(), obj)
            cands = [c for c in Q.candidats(obj, etat, rel) if Q.meilleur_que(c, etat)]
            audit_choix = cands[0]['rel'] if cands else None
        except Exception as e:
            L(f'audit non simulé : {type(e).__name__}')
    # Meilleure version EN CACHE (référence, règle de langue « aucune piste locale perdue »)
    verif, meilleure, au_dessus_inverifiable, au_dessus_hors_cache = 0, None, [], []
    for c in tous:
        if c['a']['refus'] or not c['langue_ok']:
            continue
        cmp = c['cle'][:8]
        if len(possede[0]) > 3 and possede[0][3] == REF.IMAGE['7-MEL'] and cmp[3] == REF.IMAGE['7-?']:
            cmp = cmp[:3] + (REF.IMAGE['7-MEL'],) + cmp[4:]     # « P7 non précisé » ne prouve aucun gain sur un MEL mesuré (même règle que meilleur_que)
            c['cle'] = cmp + tuple(c['cle'][8:])
        if possede[0] and cmp <= possede[0][:8]:
            break                                   # plus rien de meilleur que le fichier actuel
        if not c['hash']:
            au_dessus_inverifiable.append(c); continue
        if verif >= MAX_CACHE:
            break
        verif += 1
        en = Q.en_cache_alldebrid(c['hash'])
        time.sleep(1.5)
        c['cache'] = en
        if en:
            meilleure = c; break
        au_dessus_hors_cache.append(c)
    # verdict et cause
    def lib(r):
        if not r:
            return '—'
        a = REF.analyser(r['title'], typ, [l['name'] for l in r.get('languages') or []], r.get('size') or 0)
        return f"{a['libelle']} [{re.sub(r'\\s*\\(Prowlarr\\)', '', r.get('indexer') or '?')}] `{r['title'][:100]}`"
    res.update(meilleure=lib(meilleure['r']) if meilleure else '—', radarr=lib(arr_choix), audit=lib(audit_choix) if parts[0] == 'film' else '(séries : pas de remplacement automatique de saison par l’audit)',
               n_releases=len(rel), n_verifs=verif, inverifiables=len(au_dessus_inverifiable), hors_cache=len(au_dessus_hors_cache))
    causes = []
    if meilleure is None:
        res['verdict'] = 'au mieux (rien de mieux en cache)'
        if au_dessus_inverifiable:
            res['verdict'] = 'au mieux parmi le vérifiable'
            causes.append(f"{len(au_dessus_inverifiable)} release(s) meilleure(s) sur TorrentLeech sans infohash : cache non vérifiable sans prise du .torrent "
                          f"(ex. {au_dessus_inverifiable[0]['a']['libelle']})")
        if au_dessus_hors_cache:
            causes.append(f"{len(au_dessus_hors_cache)} release(s) meilleure(s) existent mais HORS cache (ex. {au_dessus_hors_cache[0]['a']['libelle']})")
    else:
        dim = premiere_diff(meilleure['cle'], possede[0] + (0,) * 8)
        res['verdict'] = f'améliorable ({dim})'
        r = meilleure['r']
        if (api is R and profil == 10) or (api is S and profil == 11):
            causes.append('profil « Local (sans mise à niveau) » : Radarr/Sonarr ne réévaluent jamais ce titre ; seule une tâche de qualité ou un ticket le fait')
        if r.get('rejected'):
            causes.append('rejetée par le profil : ' + '; '.join(x for x in (r.get('rejections') or [])[:3]))
        elif arr_choix is not None and arr_choix.get('guid') != r.get('guid'):
            ca = REF.analyser(arr_choix['title'], typ, [l['name'] for l in arr_choix.get('languages') or []], arr_choix.get('size') or 0)
            if ca['cle'] < meilleure['cle']:
                causes.append(f"Radarr/Sonarr classent devant une release moins bonne ({premiere_diff(meilleure['cle'], ca['cle'])})"
                              + (' qui est hors cache ou non vérifiée' if not arr_choix.get('infoHash') else ''))
        if parts[0] == 'film':
            if audit_choix is None:
                causes.append("les scripts de remplacement ne la retiennent pas (pas « strictement meilleure » selon qualite_lib, ou langue)")
            elif audit_choix.get('infoHash', '').lower() == meilleure['hash']:
                causes.append('les scripts de remplacement la prendraient : file d’attente (plafond de 5 remplacements / 7 jours, audit du vendredi)')
            else:
                causes.append('les scripts de remplacement prendraient une autre release : ' + lib(audit_choix)[:120])
        else:
            causes.append('séries : montée par series-montee (profil 13/14) ou ticket « Chercher une meilleure qualité »')
    res['cause'] = ' ; '.join(causes) if causes else ''
    db.execute('INSERT OR REPLACE INTO epreuve VALUES (?,?,?,?,?,?,?,?,?,?,?)',
               (cible, Q.horodatage(), titre, typ, possede[1], res.get('meilleure'), res.get('radarr'), res.get('audit'), res['verdict'], res['cause'],
                json.dumps({k: v for k, v in res.items() if k in ('profil', 'n_releases', 'n_verifs', 'inverifiables', 'hors_cache', 'cout_reel', 'budget')}, ensure_ascii=False)))
    db.commit()
    return res


def rapport(db):
    lignes = db.execute('SELECT * FROM epreuve e WHERE date = (SELECT max(date) FROM epreuve WHERE cle = e.cle) ORDER BY cle').fetchall()
    au_mieux = sum(1 for x in lignes if x[8].startswith('au mieux'))
    out = [f'# Épreuve de bout en bout : {au_mieux} titres sur {len(lignes)} au mieux de ce qui existe en cache', '',
           f'Généré le {Q.horodatage()} par `scripts/qualite/preuve/epreuve.py`. Aucune prise : recherche interactive seule, cache vérifié par le hash.', '',
           '| titre | possédé (réel) | meilleure version en cache | Radarr/Sonarr prendraient | scripts de remplacement prendraient | verdict | cause |',
           '|---|---|---|---|---|---|---|']
    for x in lignes:
        out.append(f'| {x[2]} | {x[4]} | {x[5]} | {x[6]} | {x[7]} | {x[8]} | {x[9]} |')
    with open(SORTIE + '/epreuve-dernier.md', 'w') as f:
        f.write('\n'.join(out) + '\n')
    return au_mieux, len(lignes)


def principal():
    a = sys.argv
    db = base()
    if '--rapport' in a:
        print(rapport(db)); return
    if not any(x in a for x in ('--simuler', '--nuit')):
        print(__doc__); sys.exit(2)
    pause = int(a[a.index('--pause') + 1]) if '--pause' in a else 60
    if '--titres' in a:
        cibles = a[a.index('--titres') + 1].split(',')
    elif '--nuit' in a:
        n = int(a[a.index('--n') + 1]) if '--n' in a else 2
        rnd = random.Random(int(datetime.date.today().strftime('%Y%m%d')))
        films = [m for m in Q.Arr('radarr')('GET', '/movie') if m.get('hasFile')]
        cibles = [f"film:{m['id']}" for m in rnd.sample(films, min(n, len(films)))]
    else:
        cibles = ECHANTILLON_20
    if '--reprendre' in a:
        faits = {r[0] for r in db.execute("SELECT cle FROM epreuve WHERE date >= date('now', '-2 days') AND verdict != 'non éprouvé'")}
        cibles = [c for c in cibles if c not in faits]
    for i, c in enumerate(cibles):
        try:
            r = epreuve_titre(c, db)
            L(f"{r['titre']} : {r['verdict']} | possédé {r['possede']} | meilleure {r.get('meilleure', '—')[:120]} | coût réel {r.get('cout_reel')} | {r.get('cause', '')[:200]}")
        except Exception as e:
            L(f'{c} : erreur {type(e).__name__} {str(e)[:160]}')
        rapport(db)
        if i < len(cibles) - 1:
            time.sleep(pause)
    print(rapport(db))


if __name__ == '__main__':
    principal()
