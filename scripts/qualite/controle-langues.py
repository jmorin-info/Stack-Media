#!/usr/bin/env python3
"""Controle de conformite aux REGLES DE LANGUE de jmorin (22/12/2026), sur toute la mediatheque (Radarr + Sonarr + Bazarr, lecture seule).

Regles : prise de vues reelles etrangere = VO + sous-titres FR, sinon sous-titres EN, sinon VF ; films et series francais = VF ;
         anime japonais = piste japonaise + sous-titres FR ; dessin anime occidental = MULTi (VF + VO).
Classement : langue d'origine et genres TMDb vus par Radarr / Sonarr (Radarr ne donne pas les pays : la langue d'origine en tient lieu).
Pistes : mediaInfo de Radarr / Sonarr (pas de ffprobe ici). Sous-titres FR complets : flux internes non forces (mediaInfo), ou Bazarr (externes / integres).
Verdicts : conforme, vo-manquante, anime-sans-japonais, animation-sans-vf, francais-sans-vf, st-fr-manquants, langue-inconnue (non verifiable).
Aucune ecriture dans Radarr / Sonarr / Bazarr / Kodi sauf les modes --bazarr et --file (voir ci-dessous). Aucun secret affiche.

usage : python3 -I controle-langues.py --simuler                 chiffres a l'ecran, rien d'ecrit
        python3 -I controle-langues.py --rapport [--sortie F.md]  ecrit le rapport Markdown + TSV (+ etat des defauts connus)
        python3 -I controle-langues.py --hebdo                    pour la minuterie : etat + TSV dans /var/lib/media-langues, ntfy court SI nouveaux defauts
        python3 -I controle-langues.py --file [--appliquer]       films « VF seule » / « anime sans japonais » vers la file de remplacements
                                                                   (config/qualite/file-remux.json, prio 1, motif langue ; copie datee faite avant)
        python3 -I controle-langues.py --bazarr N [--appliquer]   recherche Bazarr de sous-titres FR de N films / episodes au plus (N <= 30, 20 s d'ecart)
Episodes : seulement ceux des series NON suivies par media-bazarr-prio (bazarr-prioritaires.py), 10 par saison au plus ; films d'abord.
"""
import collections, csv, datetime, json, os, shutil, sys, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q

RACINE = Q.RACINE
ETAT_DIR = '/var/lib/media-langues'
ETAT = ETAT_DIR + '/etat.json'
ETAT_BAZARR = ETAT_DIR + '/etat-bazarr.json'   # separe : le mode --bazarr dure 10 min et ne doit pas ecraser l'etat du controle hebdo
FILE_REMUX = Q.DONNEES + '/file-remux.json'
BAZARR = 'http://127.0.0.1:6767/api'
PAUSE_BAZARR, PLAFOND_BAZARR = 20, 30

# nom de langue (Radarr / Sonarr) -> code ISO 639-2/B comme dans mediaInfo
LANG = {'English': 'eng', 'French': 'fre', 'Japanese': 'jpn', 'German': 'ger', 'Spanish': 'spa', 'Chinese': 'chi', 'Italian': 'ita',
        'Danish': 'dan', 'Russian': 'rus', 'Norwegian': 'nor', 'Korean': 'kor', 'Swedish': 'swe', 'Dutch': 'dut', 'Turkish': 'tur',
        'Finnish': 'fin', 'Polish': 'pol', 'Hebrew': 'heb', 'Czech': 'cze', 'Arabic': 'ara', 'Romanian': 'rum', 'Portuguese': 'por',
        'Hungarian': 'hun', 'Greek': 'gre', 'Hindi': 'hin', 'Thai': 'tha', 'Ukrainian': 'ukr', 'Icelandic': 'ice', 'Catalan': 'cat'}
ALIAS = {'fra': 'fre', 'french': 'fre', 'fr': 'fre', 'english': 'eng', 'en': 'eng', 'zho': 'chi', 'deu': 'ger', 'ces': 'cze', 'nld': 'dut',
         'ron': 'rum', 'ell': 'gre', 'isl': 'ice', 'japanese': 'jpn', 'ja': 'jpn', 'unknown': 'und', 'zxx': 'und', 'mis': 'und', '': 'und'}
CATS = ['reel-etranger', 'francais', 'anime-japonais', 'animation-occidentale']
VERDICTS = ['vo-manquante', 'anime-sans-japonais', 'animation-sans-vf', 'francais-sans-vf', 'st-fr-manquants', 'langue-inconnue']
# gravite : 1 = regle de langue violee, 2 = serieux, 3 = confort (repli possible), 4 = non verifiable
GRAVITE = {'anime-sans-japonais': 1, 'animation-sans-vf': 1, 'vo-manquante': 1, 'francais-sans-vf': 2, 'st-fr-manquants': 2, 'langue-inconnue': 4}


def norm(c):
    c = (c or '').strip().lower()
    return ALIAS.get(c, c)


def pistes(mi):
    """(liste ordonnee de langues audio normalisees, {codes des sous-titres}, {sous-titres FR non forces internes ?})"""
    if not mi:
        return [], set(), None
    flux = mi.get('audioStreams')
    if flux:
        audio = [norm(f.get('language')) for f in flux]
    else:
        audio = [norm(x) for x in (mi.get('audioLanguages') or '').split('/')]
    subs = {norm(x) for x in (mi.get('subtitles') or '').replace(',', '/').split('/') if x.strip()}
    fr_interne = None
    sf = mi.get('subtitleStreams')
    if sf is not None:
        fr_interne = any(norm(s.get('language')) == 'fre' and 'forc' not in (s.get('title') or '').lower() and not s.get('forced') for s in sf)
    return [a for a in audio if a != ''] or [], subs, fr_interne


def classer(lang, genres, serie_type=None):
    g = {x.lower() for x in (genres or [])}
    anim = 'animation' in g or 'anime' in g or serie_type == 'anime'
    if lang == 'jpn' and anim:
        return 'anime-japonais'
    if lang == 'fre':
        return 'francais'
    if anim:
        return 'animation-occidentale'
    return 'reel-etranger'


def juger(cat, vo, audio, fr_st, en_st):
    """-> (verdict, detail, gravite). audio : langues normalisees (sans doublon utile), vo : code de la langue d'origine ou ''."""
    a = set(audio)
    connu = a - {'und'}
    if not connu:
        return 'langue-inconnue', 'piste sans langue', 4
    inc = ' (+ piste sans langue)' if 'und' in a else ''
    if cat == 'francais':
        if 'fre' in connu:
            return 'conforme', '', 0
        return 'francais-sans-vf', 'pistes ' + '/'.join(sorted(connu)) + ' sans VF', 2
    if cat == 'anime-japonais':
        if 'jpn' not in connu and 'und' not in a:
            return 'anime-sans-japonais', 'pistes ' + '/'.join(sorted(connu)), 1
        if 'jpn' not in connu:
            return 'langue-inconnue', 'piste japonaise non confirmee' + inc, 4
        if fr_st:
            return 'conforme', '', 0
        return 'st-fr-manquants', 'jpn present, pas de ST FR' + (' (VF presente : repli)' if 'fre' in connu else ''), 3 if 'fre' in connu else 2
    if cat == 'animation-occidentale':
        if 'fre' not in connu:
            return 'animation-sans-vf', 'pistes ' + '/'.join(sorted(connu)) + ' : pas de VF', 1
        if connu == {'fre'}:
            return ('langue-inconnue', 'VF + piste sans langue (VO possible)', 4) if 'und' in a else ('vo-manquante', 'VF seule (MULTi attendu)', 2)
        return 'conforme', '', 0
    # reel-etranger
    vo_ok = (vo in connu) if vo else bool(connu - {'fre'})
    if not vo_ok:
        if 'und' in a:
            return 'langue-inconnue', 'VO non confirmee' + inc, 4
        return 'vo-manquante', 'pistes ' + '/'.join(sorted(connu)) + (' (VF seule)' if connu == {'fre'} else ''), 1
    if fr_st:
        return 'conforme', '', 0
    if en_st:
        return 'st-fr-manquants', 'VO + ST EN seulement (repli admis par la regle)', 3
    if 'fre' in connu:
        return 'st-fr-manquants', 'VO + VF, aucun ST (repli VF admis par la regle)', 3
    return 'st-fr-manquants', 'VO seule, aucun ST FR ni EN', 2


def fr_bazarr(subs):
    return any(s.get('code2') == 'fr' and not s.get('forced') for s in subs or [])


def en_bazarr(subs):
    return any(s.get('code2') == 'en' for s in subs or [])


def bazarr_get(chemin, params=None):
    q = ('?' + urllib.parse.urlencode(params, doseq=True)) if params else ''
    r = urllib.request.Request(BAZARR + chemin + q, headers={'X-API-KEY': Q.env('BAZARR_API_KEY')})
    return json.loads(urllib.request.urlopen(r, timeout=300).read())


def collecter():
    radarr, sonarr = Q.Arr('radarr'), Q.Arr('sonarr')
    profils_r = {p['id']: p for p in radarr('GET', '/qualityprofile')}
    profils_s = {p['id']: p for p in sonarr('GET', '/qualityprofile')}
    try:
        file_remux = {e['id']: e for e in json.load(open(FILE_REMUX)).get('films', [])}
    except (OSError, ValueError):
        file_remux = {}
    bm = {x['radarrId']: x for x in bazarr_get('/movies', {'start': 0, 'length': -1})['data']}
    items = []
    for m in radarr('GET', '/movie'):
        mf = m.get('movieFile')
        if not mf:
            continue
        audio, subs_mi, fr_int = pistes(mf.get('mediaInfo'))
        b = bm.get(m['id'], {})
        bs = b.get('subtitles') or []
        fr = fr_bazarr(bs) or (fr_int if fr_int is not None else 'fre' in subs_mi)
        en = en_bazarr(bs) or 'eng' in subs_mi
        vo = LANG.get((m.get('originalLanguage') or {}).get('name'), '')
        cat = classer(vo, m.get('genres'))
        v, det, g = juger(cat, vo, audio, fr, en)
        p = profils_r.get(m.get('qualityProfileId'), {})
        items.append(dict(type='film', id=m['id'], titre='%s (%s)' % (m['title'], m.get('year')), cat=cat, vo=vo or '?', audio='/'.join(audio) or '-',
                          fr_st=fr, en_st=en, verdict=v, detail=det, gravite=g, profil=p.get('name', '?'), mise_a_niveau=bool(p.get('upgradeAllowed')),
                          surveille=bool(m.get('monitored')), bazarr_profil=b.get('profileId'), bazarr_surveille=b.get('monitored'),
                          file=file_remux.get(m['id'], {}).get('etat'), chemin=mf.get('path', '')))
    series = sonarr('GET', '/series')
    for s in series:
        efs = sonarr('GET', '/episodefile?seriesId=%d' % s['id'])
        if not efs:
            continue
        bz = {}
        try:
            for e in bazarr_get('/episodes', {'seriesid[]': [s['id']]})['data']:
                bz[(e['season'], e['episode'])] = e
        except Exception:
            pass
        eps = {e['id']: e for e in sonarr('GET', '/episode?seriesId=%d&includeEpisodeFile=false' % s['id']) if e.get('episodeFileId')}
        vo = LANG.get((s.get('originalLanguage') or {}).get('name'), '')
        cat = classer(vo, s.get('genres'), s.get('seriesType'))
        p = profils_s.get(s.get('qualityProfileId'), {})
        par_saison = collections.defaultdict(list)
        for e in eps.values():
            ef = next((f for f in efs if f['id'] == e['episodeFileId']), None)
            if not ef:
                continue
            audio, subs_mi, fr_int = pistes(ef.get('mediaInfo'))
            b = bz.get((e['seasonNumber'], e['episodeNumber']), {})
            bs = b.get('subtitles') or []
            fr = fr_bazarr(bs) or 'fre' in subs_mi
            en = en_bazarr(bs) or 'eng' in subs_mi
            v, det, g = juger(cat, vo, audio, fr, en)
            par_saison[e['seasonNumber']].append((v, det, g, e['episodeNumber'], '/'.join(audio) or '-', fr, en, b.get('sonarrEpisodeId') or e['id'], e['seasonNumber']))
        for sn, lst in sorted(par_saison.items()):
            n = len(lst)
            cpt = collections.Counter(x[0] for x in lst)
            defauts = [(c, k) for k, c in cpt.items() if k != 'conforme']
            if defauts and max(defauts)[0] * 2 >= n:
                v = max(defauts)[1]
            else:
                v = 'conforme'
            ex = next((x for x in lst if x[0] == v), lst[0])
            reste = n - cpt['conforme']
            det = '%d/%d ep. : %s' % (cpt[v], n, ex[1]) if v != 'conforme' else ('%d/%d ep. a corriger (%s)' % (reste, n, ', '.join('%s %d' % (k, c) for k, c in cpt.items() if k != 'conforme')) if reste else '')
            audios = collections.Counter(x[4] for x in lst).most_common(2)
            items.append(dict(type='saison', id=s['id'], titre='%s S%02d' % (s['title'], sn), cat=cat, vo=vo or '?', audio=' ; '.join('%s x%d' % a for a in audios),
                              fr_st=sum(1 for x in lst if x[5]) == n, en_st=sum(1 for x in lst if x[6]) == n, verdict=v, detail=det,
                              gravite=GRAVITE.get(v, 0), profil=p.get('name', '?'), mise_a_niveau=bool(p.get('upgradeAllowed')),
                              surveille=bool(s.get('monitored')), bazarr_profil=None, bazarr_surveille=None, file=None, chemin=s.get('path', ''),
                              partiel=(v == 'conforme' and bool(reste)), n=n, serie=s['title'], sans_fr=[(x[7], 'S%02dE%02d' % (sn, x[3])) for x in lst if x[0] == 'st-fr-manquants'], ep_ok=cpt['conforme'], ep_inconnus=cpt['langue-inconnue']))
    return items


def correction(x):
    v = x['verdict']
    if v == 'conforme':
        return 'episodes isoles a revoir (recherche ST FR Bazarr)' if x.get('partiel') else ''
    if v == 'langue-inconnue':
        return 'verifier au lecteur / ffprobe ciblé ; MULTi en cache = remplacement (file prio 3)' if x['type'] == 'film' else 'verifier un episode par ffprobe'
    if v in ('vo-manquante', 'anime-sans-japonais', 'animation-sans-vf', 'francais-sans-vf'):
        if x['type'] == 'film':
            etat = {'attente': 'deja en file (en attente)', 'aucune': 'file : aucune meilleure release trouvee (retente tous les 7 j)', 'envoye': 'deja envoye'}.get(x.get('file'), 'a ajouter a la file de remplacements (--file)')
            prof = 'profil actuel « %s » (la file pose elle-meme le profil cible et le remet en cas d\'echec)' % x['profil']
            return '%s ; %s' % (prof, etat)
        return 'profil « %s » (mise a niveau %s) : recherche de saison MULTi / VOSTFR via Sonarr, decision de jmorin (pas de file pour les series)' % (x['profil'], 'permise' if x['mise_a_niveau'] else 'NON permise')
    if v == 'st-fr-manquants':
        bz = ''
        if x['type'] == 'film':
            bz = 'profil Bazarr %s%s ; ' % (x['bazarr_profil'], ' (forces seulement : ne cherche pas de FR complet)' if x['bazarr_profil'] == 3 else '')
        return bz + 'recherche Bazarr ST FR' + (' (--bazarr)' if x['type'] == 'film' else ' (media-bazarr-prio si serie suivie)')
    return ''


def stats(items):
    t = collections.OrderedDict()
    for cat in CATS:
        for typ in ('film', 'saison'):
            sel = [x for x in items if x['cat'] == cat and x['type'] == typ]
            if sel:
                c = collections.Counter(x['verdict'] for x in sel)
                t[(cat, typ)] = (len(sel), c)
    return t


def cles_defauts(items):
    return sorted('%s:%s:%s:%s' % (x['type'], x['id'], x['titre'] if x['type'] == 'saison' else '', x['verdict']) for x in items if x['verdict'] not in ('conforme', 'langue-inconnue'))


def taux(items):
    verif = [x for x in items if x['verdict'] != 'langue-inconnue']
    ok = [x for x in verif if x['verdict'] == 'conforme']
    return len(items), len(verif), len(ok)


def ecrire_tsv(items, chemin):
    with open(chemin, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, delimiter='\t')
        w.writerow(['gravite', 'verdict', 'type', 'id', 'titre', 'categorie', 'vo', 'pistes_audio', 'st_fr', 'st_en', 'detail', 'profil', 'mise_a_niveau', 'surveille', 'file_remplacements', 'correction'])
        for x in sorted(items, key=lambda x: (x['gravite'] or 9, x['verdict'], x['titre'])):
            if x['verdict'] != 'conforme' or x.get('partiel'):
                w.writerow([x['gravite'], x['verdict'], x['type'], x['id'], x['titre'], x['cat'], x['vo'], x['audio'], int(bool(x['fr_st'])), int(bool(x['en_st'])),
                            x['detail'], x['profil'], int(x['mise_a_niveau']), int(x['surveille']), x.get('file') or '', correction(x)])


def resume_texte(items):
    n, verif, ok = taux(items)
    films = [x for x in items if x['type'] == 'film']; sais = [x for x in items if x['type'] == 'saison']
    def pct(a, b): return '%.1f %%' % (100.0 * a / b) if b else 'n/a'
    lignes = ['%d elements (%d films, %d saisons) ; verifiables %d ; conformes %d (%s des verifiables, %s du total)' % (n, len(films), len(sais), verif, ok, pct(ok, verif), pct(ok, n))]
    c = collections.Counter(x['verdict'] for x in items)
    lignes.append(', '.join('%s %d' % (k, v) for k, v in c.most_common()))
    return lignes


def rapport_md(items, date):
    n, verif, ok = taux(items)
    def pct(a, b): return '%.1f %%' % (100.0 * a / b) if b else 'n/a'
    films = [x for x in items if x['type'] == 'film']; sais = [x for x in items if x['type'] == 'saison']
    o = ['# Controle de conformite aux regles de langue (%s)' % date, '',
         'Genere par `scripts/qualite/controle-langues.py --rapport` (lecture seule : Radarr, Sonarr, Bazarr ; ni Kodi ni ffprobe). Detail machine : `plan/AUDIT-LANGUES-%s.tsv`.' % date.replace('-', ''), '',
         '## 1. Taux de conformite', '',
         '| Ensemble | Elements | Verifiables | Conformes | Taux (verifiables) | Taux (total) |', '|---|---|---|---|---|---|']
    for nom, sel in (('Films', films), ('Saisons de series', sais), ('Total', items)):
        a, b, c = taux(sel)
        o.append('| %s | %d | %d | %d | %s | %s |' % (nom, a, b, c, pct(c, b), pct(c, a)))
    o += ['', '« Verifiable » = au moins une piste audio dont la langue est etiquetee. Une saison est jugee sur la majorite (>= 50 %) de ses episodes ; `partiel` = saison conforme mais avec des episodes isoles en defaut.', '',
          '## 2. Chiffres par categorie', '',
          '| Categorie | Type | Total | Conformes | vo-manquante | anime-sans-japonais | animation-sans-vf | francais-sans-vf | st-fr-manquants | langue-inconnue |', '|---|---|---|---|---|---|---|---|---|---|']
    for (cat, typ), (tot, c) in stats(items).items():
        o.append('| %s | %s | %d | %d | %s |' % (cat, typ, tot, c['conforme'], ' | '.join(str(c[k]) for k in VERDICTS)))
    part = [x for x in sais if x.get('partiel')]
    o += ['', 'Saisons conformes avec episodes isoles a revoir : %d.' % len(part), '']
    gl = {1: 'regle de langue violee', 2: 'serieux', 3: 'confort (repli admis par la regle)', 4: 'non verifiable'}
    o += ['## 3. Defauts par gravite', '']
    for g in (1, 2, 3):
        sel = [x for x in items if x['gravite'] == g and x['verdict'] not in ('conforme',)]
        if not sel:
            continue
        o += ['### Gravite %d : %s (%d)' % (g, gl[g], len(sel)), '']
        for v in VERDICTS:
            s2 = sorted([x for x in sel if x['verdict'] == v], key=lambda x: (x['cat'], x['titre']))
            if not s2:
                continue
            o += ['**%s** (%d)' % (v, len(s2)), '', '| Type | Id | Titre | Cat. | VO | Audio | ST FR | Detail | Correction possible |', '|---|---|---|---|---|---|---|---|---|']
            for x in s2[:120]:
                o.append('| %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (x['type'], x['id'], x['titre'].replace('|', '/'), x['cat'], x['vo'], x['audio'], 'oui' if x['fr_st'] else 'non', x['detail'], correction(x)))
            if len(s2) > 120:
                o.append('| ... | | %d autres : voir le TSV | | | | | | |' % (len(s2) - 120))
            o.append('')
    inc = [x for x in items if x['verdict'] == 'langue-inconnue']
    o += ['### Non verifiables : langue inconnue (%d)' % len(inc), '',
          'Pistes sans etiquette de langue (surtout des .avi 480p) : liste complete dans le TSV (gravite 4). Rien ne dit qu\'elles soient fautives ; les plus gros gains sont deja dans la file de remplacements (motif `langue-inconnue`, prio 3).', '']
    return '\n'.join(o)


def sauvegarde_file():
    d = RACINE + '/sauvegardes/langues-20261222'
    os.makedirs(d, exist_ok=True)
    cible = '%s/file-remux-%s.json' % (d, datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
    shutil.copy2(FILE_REMUX, cible)
    return cible


def verdict_audit(i):
    """Verdict de la derniere enquete de qualite-audit pour ce film (« a jour » = aucune meilleure release en cache), lecture seule."""
    try:
        import sqlite3
        db = sqlite3.connect('file:%s?mode=ro' % Q.DB, uri=True)
        r = db.execute('SELECT verdict FROM audit WHERE film_id=?', (i,)).fetchone()
        return r[0] if r else None
    except Exception:
        return None


def mode_file(items, appliquer):
    """Ajoute a la file de remplacements existante (le mecanisme pose lui-meme le bon profil et le remet en cas d'echec : le profil actuel n'est pas un obstacle).
    prio 1 : jamais examine ou gain de langue connu ; prio 2 : l'enquete du dernier audit n'avait trouve aucune meilleure release (« a jour »)."""
    import file_remux_mod as F
    d = F.charger(); vus = {e['id']: e for e in d['films']}
    cand = [x for x in items if x['type'] == 'film' and x['verdict'] in ('vo-manquante', 'anime-sans-japonais', 'animation-sans-vf') and x['gravite'] <= 2]
    ajout = [x for x in cand if x['id'] not in vus]
    print('%d films en defaut de langue : %d deja en file, %d a ajouter' % (len(cand), len(cand) - len(ajout), len(ajout)))
    for x in ajout:
        x['_prio'] = 2 if (verdict_audit(x['id']) or '').startswith('a jour') else 1
        print('  + %s [%d] %s (prio %d, profil « %s »)' % (x['titre'], x['id'], x['verdict'], x['_prio'], x['profil']))
    if not appliquer:
        print('[simulation] rien ecrit'); return
    if not ajout:
        return
    print('copie avant :', sauvegarde_file())
    for x in ajout:
        d['films'].append({'id': x['id'], 'titre': x['titre'].rsplit(' (', 1)[0], 'motif': 'langue', 'ajoute': Q.horodatage(), 'etat': 'attente',
                           'message': 'controle-langues : %s' % x['verdict'], 'dernier_examen': 0, 'prio': x['_prio']})
    F.ecrire(d)
    print('file ecrite :', len(d['films']), 'films (passage de 03:10 : 3 remplacements par nuit au plus (config/qualite/rythme.json), sous le plafond commun de la nuit config/plafond-nuit.json : 8 films, 3 saisons, 400 Go)')


def series_suivies():
    """Titres deja pris en charge par media-bazarr-prio (series en cours de visionnage) : on ne les double pas."""
    try:
        d = json.load(open('/var/lib/media-bazarr-prio/etat.json'))
        return {v[2] for v in d.get('ancres', {}).values()} | {v.get('serie') for v in d.get('ep', {}).values()}
    except (OSError, ValueError):
        return set()


def mode_bazarr(items, n, appliquer):
    n = min(n, PLAFOND_BAZARR)
    try:
        cherche = json.load(open(ETAT_BAZARR))
    except (OSError, ValueError):
        cherche = {}
    maintenant = time.time()
    suivies = series_suivies()
    cand = []
    for x in sorted(items, key=lambda x: (x['gravite'] or 9, x['id'])):
        if x['verdict'] != 'st-fr-manquants' or x['type'] != 'film' or x['bazarr_profil'] not in (1, 2):
            continue
        if maintenant - cherche.get('f%d' % x['id'], 0) > 14 * 86400:
            cand.append(('film', x['id'], None, x['titre']))
    for x in items:
        if x['type'] == 'saison' and x.get('sans_fr') and x['serie'] not in suivies:
            for eid, code in x['sans_fr'][:10]:                     # 10 episodes au plus par saison et par passage
                if maintenant - cherche.get('e%d' % eid, 0) > 14 * 86400:
                    cand.append(('episode', eid, x['id'], '%s %s' % (x['serie'], code)))
    print('%d candidats (films puis episodes de series non suivies par media-bazarr-prio, pas cherches depuis 14 j) ; %d a chercher' % (len(cand), min(n, len(cand))))
    for i, (typ, ident, sid, nom) in enumerate(cand[:n]):
        print('  %s %s' % (typ, nom))
        if not appliquer:
            continue
        debut = time.time()
        if typ == 'film':
            q = urllib.parse.urlencode({'radarrid': ident, 'language': 'fr', 'forced': 'False', 'hi': 'False'}); chemin = '/movies/subtitles?'
        else:
            q = urllib.parse.urlencode({'seriesid': sid, 'episodeid': ident, 'language': 'fr', 'forced': 'False', 'hi': 'False'}); chemin = '/episodes/subtitles?'
        r = urllib.request.Request(BAZARR + chemin + q, method='PATCH', headers={'X-API-KEY': Q.env('BAZARR_API_KEY')})
        try:
            urllib.request.urlopen(r, timeout=600).read(); res = 'ok'
        except Exception as ex:
            res = type(ex).__name__
        cherche[('f' if typ == 'film' else 'e') + str(ident)] = time.time()
        print('    ->', res, flush=True)
        os.makedirs(ETAT_DIR, exist_ok=True)
        json.dump(cherche, open(ETAT_BAZARR, 'w'), indent=1)
        if i < min(n, len(cand)) - 1:
            time.sleep(max(0, PAUSE_BAZARR - (time.time() - debut)))
    if not appliquer:
        print('[simulation] aucune recherche lancee')


def mode_hebdo(items):
    os.makedirs(ETAT_DIR, exist_ok=True)
    try:
        ancien = json.load(open(ETAT))
    except (OSError, ValueError):
        ancien = {}
    cles = cles_defauts(items)
    connu = set(ancien.get('defauts', []))
    nouveaux = [c for c in cles if c not in connu]
    ecrire_tsv(items, ETAT_DIR + '/controle-langues.tsv')
    ancien.update(defauts=cles, date=Q.horodatage(), resume=resume_texte(items))
    json.dump(ancien, open(ETAT, 'w'), indent=1)
    print('\n'.join(resume_texte(items)))
    print('%d defauts, dont %d nouveaux depuis le dernier controle' % (len(cles), len(nouveaux)))
    if nouveaux and connu:
        grave = sum(1 for c in nouveaux if c.split(':')[-1] in ('vo-manquante', 'anime-sans-japonais', 'animation-sans-vf'))
        Q.ntfy('Langues : %d nouveau(x) defaut(s)' % len(nouveaux), '%d regle(s) de langue violee(s), %d a revoir. Detail : %s/controle-langues.tsv' % (grave, len(nouveaux) - grave, ETAT_DIR), 3, 'speech_balloon')
    elif nouveaux and not connu:
        print('premier controle : etat de reference memorise, pas de notification')


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ('--simuler', '--rapport', '--hebdo', '--file', '--bazarr'):
        print(__doc__); return
    items = collecter()
    mode = a[0]
    if mode == '--simuler':
        print('\n'.join(resume_texte(items)))
        for (cat, typ), (tot, c) in stats(items).items():
            print('%-22s %-7s %4d  %s' % (cat, typ, tot, dict(c)))
    elif mode == '--rapport':
        date = datetime.date.today().isoformat()
        sortie = a[a.index('--sortie') + 1] if '--sortie' in a else '%s/plan/AUDIT-LANGUES-%s.md' % (RACINE, date.replace('-', ''))
        open(sortie, 'w', encoding='utf-8').write(rapport_md(items, date))
        ecrire_tsv(items, sortie[:-3] + '.tsv')
        print('ecrit :', sortie, 'et .tsv')
        print('\n'.join(resume_texte(items)))
    elif mode == '--hebdo':
        mode_hebdo(items)
    elif mode == '--file':
        mode_file(items, '--appliquer' in a)
    elif mode == '--bazarr':
        mode_bazarr(items, int(a[1]) if len(a) > 1 and a[1].isdigit() else 30, '--appliquer' in a)


if __name__ == '__main__':
    main()
