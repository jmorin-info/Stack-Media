#!/usr/bin/env python3
"""ecoute-langues.py : écoute des pistes audio dont l'étiquette de langue n'est pas fiable (chantier bazarr-etiquettes-20261223).

Pourquoi : beaucoup de fichiers du Trident ont des pistes sans langue (« und », .avi) ou mal étiquetées (VF marquée « eng ») ; Bazarr,
Kodi et le chantier de remplacement se trompent alors de langue. L'audit du 22/12 avait « écouté » ces pistes une fois ; cette étape
rend l'écoute durable : chaque semaine (minuterie media-ecoute-langues), elle écoute les fichiers pas encore écoutés et range le
résultat dans UN fichier d'état (scripts/langues_entendues.py, ETAT) lu par bazarr-profil-audio.py, remplacements-langue.py et
pistes-audio.py. Aucun fichier vidéo n'est modifié (lecture seule) ; rien n'est écrit dans Radarr, Sonarr ni Bazarr.

Fichiers écoutés : fichiers RÉELS (Trident, fichiers de /data/library qui ne sont pas des liens vers le débrideur : rien n'est lu
par le réseau) dont une piste audio est sans étiquette (und / vide), ou dont l'étiquette contredit le nom de la version (VFF, FRENCH,
TRUEFRENCH sans piste « fre » ; VOSTFR avec seulement « fre ») ou la langue d'origine française (production française sans piste « fre »).
Ordre : fichiers ajoutés depuis 8 jours, puis titres dont Bazarr réclame un ST FR complet sous le profil 2 (faux manquants
probables), puis les autres du plus récent au plus ancien ; budget de temps par passage (--max-minutes, 150 par défaut), la suite
au passage suivant. Un fichier déjà écouté (même taille) n'est pas réécouté, sauf s'il ne vient que de l'audit du 22/12 (un seul
extrait : confiance basse).

Méthode (comme l'écoute renforcée du 23/12, scripts/qualite/langues-suite-20261223/ecoute.py) : toutes les pistes (sauf commentaires
et audiodescription) ; extraits de 25 s pris dans des passages de DIALOGUE : horodatages des sous-titres .srt rangés à côté de la
vidéo (4 extraits, un par quart du film entre 8 % et 92 %, là où les répliques sont les plus denses ; 4 de plus si moins de 3 parlent) ;
sans .srt, jusqu'à 8 positions réparties, arrêt dès 4 extraits parlés. Les sous-titres intégrés ne sont pas lus (il faudrait lire
tout le fichier). Extraction : conteneur jetable media-dovi:1 SANS réseau, médias en lecture seule, --cpus 1, ionice -c3 nice -n19.
Reconnaissance : service vocal LOCAL (127.0.0.1:8181, faster-whisper small, version CPU, utilisé tel quel) ; rien ne sort de la machine.
Confiance d'une piste (langues_entendues.confiance) : haute = au moins 3 extraits parlés dont au moins 3 sur 4 d'accord.

Modes : --simuler (défaut sûr : liste ce qui serait écouté, n'écoute rien, n'écrit rien) | --appliquer | --retour (remet le fichier
d'état d'avant le dernier --appliquer ; copies langues-entendues.avant-*.json, 8 gardées).
Options : --max-minutes N ; --max-fichiers N ; --titre MOT (seulement les titres contenant MOT) ; --importer-audit (reprend une fois
les écoutes de l'audit : plan/AUDIT-LANGUES-20261223-ecoute.json, confiance selon l'accord des extraits ; plan/AUDIT-LANGUES-20261222-
ecoute.tsv, un extrait : confiance basse) ; --sans-ecoute (avec --importer-audit : importe seulement).
Codes de sortie : 0 (y compris « rien à écouter ») ; 1 = panne (service vocal, Docker, Radarr / Sonarr injoignables) -> alerte OnFailure.
Lancer avec python3 -I."""
import ast, csv, fcntl, glob, json, os, re, shutil, sqlite3, subprocess, sys, time, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import langues_entendues as LE   # noqa: E402

PILE = '/srv/media-stack'
DOSSIER = os.path.dirname(LE.ETAT)
TMP = DOSSIER + '/tmp'                       # extraits audio (chemin réel de l'hôte : vu par dockerd)
VERROU = DOSSIER + '/.verrou'
JOURNAL = DOSSIER + '/ecoute-langues.log'
RADARR = 'http://127.0.0.1:7878/api/v3'
SONARR = 'http://127.0.0.1:8989/api/v3'
VOIX = 'http://127.0.0.1:8181/v1/audio/transcriptions'
MODELE = 'Systran/faster-whisper-small'
BAZARR_DB = 'file:%s/config/bazarr/db/bazarr.db?mode=ro' % PILE
IMAGE = 'media-dovi:1'
UID, GID = 985, 966                          # utilisateur media (comme remplacements-langue.py)
HOTE = (('/data/trident/films', '/srv/media/trident/Films'), ('/data/trident/series', '/srv/media/trident/Séries'),
        ('/data/library', '/srv/media/library'))
MONTAGES = ('/srv/media/trident/Films:/data/trident/films:ro', '/srv/media/trident/Séries:/data/trident/series:ro',
            '/srv/media/library:/data/library:ro,rslave')
DEBRIDEUR = '/srv/media/debrid'
FENETRE = 25
N_EXTRAITS = 4
METHODE = 2      # 2 (23/12 10:00) : repli sur des positions réparties quand les .srt ne tombent pas sur des dialogues (sous-titres décalés)
GARDER_COPIES = 8
AUDIT_23 = PILE + '/plan/AUDIT-LANGUES-20261223-ecoute.json'
AUDIT_22 = PILE + '/plan/AUDIT-LANGUES-20261222-ecoute.tsv'
RE_FR = re.compile(r'(?i)(?<![a-z])(true)?french(?![a-z])|(?<![a-z])vf[fqi2]?(?![a-z])')
RE_VOST = re.compile(r'(?i)(?<![a-z])vostfr(?![a-z])')


def log(msg):
    ligne = time.strftime('%Y-%m-%d %H:%M:%S ') + msg
    print(ligne, flush=True)
    try:
        with open(JOURNAL, 'a', encoding='utf-8') as f:
            f.write(ligne + '\n')
    except OSError:
        pass


# ------------------------------------------------------------------------------------------------ choix des fichiers
def vers_hote(p):
    for c, h in HOTE:
        if p == c or p.startswith(c + '/'):
            return h + p[len(c):]
    return None


def fichier_reel(p):
    """Vrai si le chemin (vu des conteneurs) est un fichier réel local, pas un lien vers le débrideur."""
    h = vers_hote(p)
    if not h or os.path.islink(h):
        return False
    return not os.path.realpath(h).startswith(DEBRIDEUR + '/')


def motif_ecoute(langues, nom, original_fr=False):
    """Raison d'écouter un fichier (None si ses étiquettes sont fiables).
    langues : « eng/fre » de Radarr / Sonarr (mediaInfo.audioLanguages) ; nom : nom de la version (sceneName ou fichier)."""
    toks = [t.strip() for t in (langues or '').split('/')]
    if not langues or any(t.lower() in LE.NON_ETIQUETEE for t in toks):
        return 'piste sans étiquette'
    codes = {LE.code3(t) for t in toks}
    if original_fr and 'fre' not in codes:
        return 'production française sans piste « fre »'
    nom = nom or ''
    if RE_FR.search(nom) and 'fre' not in codes:
        return 'nom de version en français, aucune piste « fre »'
    if RE_VOST.search(nom) and codes == {'fre'}:
        return 'nom de version VOSTFR, pistes toutes « fre »'
    return None


def arr(base, cle_nom, chemin):
    req = urllib.request.Request(base + chemin, headers={'X-Api-Key': cle(cle_nom)})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def cle(nom):
    with open(PILE + '/secrets/apps.env', encoding='utf-8') as f:
        for ligne in f:
            if ligne.startswith(nom + '='):
                return ligne.split('=', 1)[1].strip()
    raise SystemExit('ERREUR : %s absent de secrets/apps.env' % nom)


def fr_complet_reclame():
    """(films, séries) dont Bazarr réclame un ST FR complet sous le profil 2 (lecture seule de sa base) ; ensembles vides si illisible."""
    for uri in (BAZARR_DB, BAZARR_DB + '&immutable=1'):      # bac à sable systemd (base en lecture seule) : lecture « immuable »
        try:
            return _fr_complet(uri)
        except (sqlite3.Error, ValueError, SyntaxError):
            continue
    return set(), set()


def _fr_complet(uri):
    db = sqlite3.connect(uri, uri=True)
    films = {r[0] for r in db.execute("select radarrId, missing_subtitles from table_movies where profileId=2")
             if 'fr' in ast.literal_eval(r[1] or '[]')}
    series = {r[0] for r in db.execute("select e.sonarrSeriesId, e.missing_subtitles from table_episodes e join table_shows s "
                                       "using(sonarrSeriesId) where s.profileId=2") if 'fr' in ast.literal_eval(r[1] or '[]')}
    return films, series


def lister(api=arr):
    """Tous les fichiers connus de Radarr / Sonarr : [{chemin, taille, type, id_arr, titre, langues, nom, original_fr, ajout}]."""
    out = []
    for m in api(RADARR, 'RADARR_API_KEY', '/movie'):
        f = m.get('movieFile') if m.get('hasFile') else None
        if not f:
            continue
        out.append({'chemin': f['path'], 'taille': f.get('size'), 'type': 'film', 'id_arr': m['id'], 'titre': '%s (%s)' % (m['title'], m.get('year')),
                    'langues': (f.get('mediaInfo') or {}).get('audioLanguages') or '', 'nom': f.get('sceneName') or os.path.basename(f['path']),
                    'original_fr': ((m.get('originalLanguage') or {}).get('name') or '').lower() == 'french', 'ajout': f.get('dateAdded') or ''})
    for s in api(SONARR, 'SONARR_API_KEY', '/series'):
        if not (s.get('statistics') or {}).get('episodeFileCount'):
            continue
        ofr = ((s.get('originalLanguage') or {}).get('name') or '').lower() == 'french'
        for e in api(SONARR, 'SONARR_API_KEY', '/episodefile?seriesId=%d' % s['id']):
            out.append({'chemin': e['path'], 'taille': e.get('size'), 'type': 'episode', 'id_arr': s['id'], 'id_fichier': e['id'],
                        'titre': '%s %s' % (s['title'], (re.search(r'S\d+E\d+', os.path.basename(e['path'])) or re.search('.*', 'S%02d' % e.get('seasonNumber', 0))).group(0)),
                        'langues': (e.get('mediaInfo') or {}).get('audioLanguages') or '', 'nom': e.get('sceneName') or os.path.basename(e['path']),
                        'original_fr': ofr, 'ajout': e.get('dateAdded') or ''})
    return out


def candidats(fichiers, etat, prio_films=frozenset(), prio_series=frozenset(), maintenant=None, reel=fichier_reel):
    """Fichiers à écouter, dans l'ordre : récents (8 j), faux manquants de Bazarr, puis du plus récent au plus ancien."""
    maintenant = maintenant or time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime())
    limite = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(time.mktime(time.strptime(maintenant[:19], '%Y-%m-%dT%H:%M:%S')) - 8 * 86400))
    out = []
    for f in fichiers:
        motif = motif_ecoute(f['langues'], f['nom'], f['original_fr'])
        if not motif:
            continue
        e = LE.entree(etat, f['chemin'], f.get('taille'))
        if e and e.get('source') != 'audit-20261222' and (e.get('methode', 1) >= METHODE or e.get('source') != 'ecoute-auto'
                                                          or all(p.get('confiance') == 'haute' or p.get('ignoree') for p in e.get('pistes') or [])):
            continue      # déjà écouté (même taille) ; réécouté seulement si l'écoute vient du 22/12 (un extrait) ou d'une méthode plus ancienne peu sûre
        if not reel(f['chemin']):
            continue
        prio = 0 if f['ajout'] >= limite else (1 if (f['type'] == 'film' and f['id_arr'] in prio_films)
                                                    or (f['type'] == 'episode' and f['id_arr'] in prio_series) else 2)
        out.append(dict(f, motif=motif, prio=prio))
    out.sort(key=lambda f: (f['prio'], [-ord(c) for c in f['ajout']], f['chemin']))
    return out


# ------------------------------------------------------------------------------------------------ écoute
def docker(cmd, entree, delai=300):
    base = ['docker', 'run', '--rm', '-i', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--read-only', '--tmpfs', '/tmp:size=32m',
            '--user', '%d:%d' % (UID, GID), '--memory', '512m', '--cpus', '1', '--cpu-shares', '64', '--blkio-weight', '10', '--network', 'none',
            '-v', TMP + ':/out']
    for m in MONTAGES:
        base += ['-v', m]
    return subprocess.run(base + ['--entrypoint', 'sh', IMAGE, '-c', cmd], input=entree, capture_output=True, text=True, timeout=delai)


def sonde(chemin):
    p = docker('read -r U; ionice -c3 nice -n19 ffprobe -v error -show_entries stream=index,codec_type,codec_name,channels:'
               'stream_tags=language,title:format=duration -of json "$U"', chemin + '\n', 240)
    if p.returncode != 0:
        raise RuntimeError('ffprobe : ' + (p.stderr or '').strip()[:200])
    return json.loads(p.stdout or '{}')


def temps_srt(texte):
    return [int(h) * 3600 + int(m) * 60 + int(s) + int(ms[:3].ljust(3, '0')) / 1000
            for h, m, s, ms in re.findall(r'(\d+):(\d\d):(\d\d)[,.](\d+)\s*-->', texte)]


def instants_srt(chemin):
    """Horodatages des répliques des .srt rangés à côté de la vidéo (lecture locale, petits fichiers)."""
    h = vers_hote(chemin)
    base = os.path.basename(os.path.splitext(h)[0])
    d = os.path.dirname(h)
    t = []
    try:
        voisins = os.listdir(d)
    except OSError:
        return t
    for n in voisins:
        if n.startswith(base + '.') and n.lower().endswith('.srt'):
            try:
                with open(os.path.join(d, n), 'rb') as f:
                    t += temps_srt(f.read(4 * 1024 * 1024).decode('utf-8', 'replace'))
            except OSError:
                pass
    return sorted(t)


def fenetres(instants, duree, n=N_EXTRAITS):
    """n positions de FENETRE s, une par zone de [8 %, 92 %] de la durée, là où les répliques sont les plus denses ;
    sans assez de repères : 8 positions réparties (le 2e élément le dit)."""
    a, b = duree * 0.08, duree * 0.92
    if len([t for t in instants if a <= t <= b]) < 4 * n:
        return [int(a + (b - a) * (i + 0.5) / 8) for i in range(8)], 'reparties'
    out = []
    z = (b - a) / n
    for i in range(n):
        za, zb = a + i * z, a + (i + 1) * z - FENETRE
        best, bt, t0 = -1, za, za
        while t0 <= zb:
            c = sum(1 for t in instants if t0 <= t < t0 + FENETRE)
            if c > best:
                best, bt = c, t0
            t0 += 5
        out.append(int(bt))
    return out, 'dialogues'


def transcrire(wav):
    """Réponse JSON du service vocal ; lève une exception si le service ne répond pas."""
    p = subprocess.run(['nice', '-n19', 'curl', '-sS', '-f', '-m', '240', VOIX, '-F', 'file=@' + wav, '-F', 'model=' + MODELE,
                        '-F', 'response_format=verbose_json'], capture_output=True, text=True, timeout=260)
    if p.returncode != 0:
        raise RuntimeError('service vocal : ' + (p.stderr or '').strip()[:200])
    return json.loads(p.stdout)


def extrait(chemin, k, pos, ecrire=transcrire):
    nom = 'x%d-%d-%d.wav' % (os.getpid(), k, pos)
    f = os.path.join(TMP, nom)
    try:
        docker('read -r U; ionice -c3 nice -n19 timeout 150 ffmpeg -nostdin -v error -ss %d -i "$U" -map 0:a:%d -t %d -ac 1 -ar 16000 -y /out/%s'
               % (pos, k, FENETRE, nom), chemin + '\n', 200)
    except subprocess.TimeoutExpired:
        return {'pos': pos, 'langue': None, 'erreur': 'extraction trop longue'}
    try:
        if not os.path.exists(f) or os.path.getsize(f) < 50000:
            return {'pos': pos, 'langue': None, 'erreur': 'extrait vide'}
        d = ecrire(f)
    finally:
        try:
            os.unlink(f)
        except OSError:
            pass
    return lire_reponse(pos, d)


def lire_reponse(pos, d):
    """Extrait parlé si au moins 25 caractères reconnus et probabilité moyenne de silence < 0,6 (règle du 23/12)."""
    segs = d.get('segments') or []
    nsp = (sum(s.get('no_speech_prob', 1) for s in segs) / len(segs)) if segs else 1
    txt = (d.get('text') or '').strip()
    parole = len(txt) >= 25 and nsp < 0.6
    return {'pos': pos, 'langue': LE.code3(d.get('language')) if parole else None, 'brute': d.get('language'),
            'no_speech': round(nsp, 2), 'texte': txt[:60]}


def verdict(ex):
    v = [e['langue'] for e in ex if e.get('langue')]
    if not v:
        return None, 0, 0
    m = max(sorted(set(v)), key=v.count)
    return m, v.count(m), len(v)


def ecouter_piste(chemin, k, positions, origine, ecouter=extrait, secours=()):
    """secours : positions réparties essayées si les passages de dialogue des .srt ne donnent pas 3 extraits parlés (.srt décalé)."""
    ex = []
    if origine == 'dialogues':
        ex = [ecouter(chemin, k, p) for p in positions]
        if verdict(ex)[2] < 3:
            ex += [ecouter(chemin, k, p + 37) for p in positions]
    reste = positions if origine != 'dialogues' else (secours if verdict(ex)[2] < 3 else ())
    for p in reste:
        if verdict(ex)[2] >= N_EXTRAITS:
            break
        ex.append(ecouter(chemin, k, p))
    lg, n, tot = verdict(ex)
    return {'langue': lg, 'accord': '%d/%d' % (n, tot), 'confiance': LE.confiance(n, tot) if lg else 'basse', 'extraits': ex}


def traiter(f, ecouter=extrait, sonder=sonde, reperes=instants_srt):
    info = sonder(f['chemin'])
    duree = float((info.get('format') or {}).get('duration') or 0)
    positions, origine = fenetres(reperes(f['chemin']), duree)
    secours = fenetres([], duree)[0]
    pistes, k = [], -1
    for s in info.get('streams') or []:
        if s.get('codec_type') != 'audio':
            continue
        k += 1
        tags = {a.lower(): b for a, b in (s.get('tags') or {}).items()}
        titre = tags.get('title') or ''
        p = {'n': k, 'etiquette': tags.get('language') or 'und', 'titre': titre, 'codec': s.get('codec_name'), 'canaux': s.get('channels')}
        if re.search(r'(?i)comment|audiodesc|description|\bAD\b', titre):
            p.update(ignoree='commentaire ou audiodescription', langue=None, confiance=None)
        elif duree < 60:
            p.update(langue=None, accord='0/0', confiance='basse', extraits=[])
        else:
            p.update(ecouter_piste(f['chemin'], k, positions, origine, ecouter, secours))
        pistes.append(p)
    return {'taille': f.get('taille'), 'type': f['type'], 'id_arr': f['id_arr'], 'titre': f['titre'], 'motif': f.get('motif'),
            'duree_min': round(duree / 60, 1), 'positions': origine, 'methode': METHODE, 'quand': time.strftime('%Y-%m-%d %H:%M:%S'), 'source': 'ecoute-auto',
            'pistes': pistes}


# ------------------------------------------------------------------------------------------------ état
def lire_doc():
    try:
        with open(LE.ETAT, encoding='utf-8') as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get('fichiers'), dict):
            return d
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        raise SystemExit('ERREUR : fichier d\'état illisible (%s) : rien n\'est écrasé ; voir --retour' % e)
    return {'version': 1, 'fichiers': {}}


def ecrire_doc(doc):
    doc['maj'] = time.strftime('%Y-%m-%d %H:%M:%S')
    tmp = LE.ETAT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=0)
    os.chmod(tmp, 0o644)
    os.replace(tmp, LE.ETAT)


def horodatage():
    t = time.time()
    return time.strftime('%Y%m%d-%H%M%S', time.localtime(t)) + '-%06d' % int((t % 1) * 1e6)   # tri sûr, même dans la même seconde


def copie_avant():
    if not os.path.exists(LE.ETAT):
        open(os.path.join(DOSSIER, 'langues-entendues.avant-%s.vide' % horodatage()), 'w').close()
    else:
        shutil.copy2(LE.ETAT, os.path.join(DOSSIER, 'langues-entendues.avant-%s.json' % horodatage()))
    copies = sorted(glob.glob(os.path.join(DOSSIER, 'langues-entendues.avant-*')), key=lambda c: os.path.splitext(c)[0])
    for c in copies[:-GARDER_COPIES]:
        os.unlink(c)


def retour():
    copies = sorted(glob.glob(os.path.join(DOSSIER, 'langues-entendues.avant-*')), key=lambda c: os.path.splitext(c)[0])
    if not copies:
        print('aucune copie : rien à remettre')
        return 0
    c = copies[-1]
    if c.endswith('.vide'):
        if os.path.exists(LE.ETAT):
            os.unlink(LE.ETAT)
        print('état d\'avant : aucun fichier d\'état ; fichier supprimé')
    else:
        shutil.copy2(c, LE.ETAT)
        print('état remis depuis ' + os.path.basename(c))
    os.unlink(c)
    return 0


def importer_audit(doc, stat=os.path.getsize):
    """Reprend les écoutes de l'audit (une fois : un fichier déjà présent n'est pas remplacé). -> nombre d'entrées ajoutées."""
    fichiers, n = doc['fichiers'], 0

    def taille(ch):
        h = vers_hote(ch)
        try:
            return stat(h) if h else None
        except OSError:
            return None
    try:
        a23 = json.load(open(AUDIT_23, encoding='utf-8'))
    except (OSError, ValueError):
        a23 = {}
    for r in a23.values():
        ch = r.get('chemin')
        if not ch or ch in fichiers or r.get('erreur'):
            continue
        typ, _, i = (r.get('cle') or '').partition(':')
        pistes = []
        for p in r.get('pistes') or []:
            m = re.match(r'(\d+)/(\d+)', p.get('accord') or '')
            nn, tot = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
            pistes.append({'n': p['n'], 'etiquette': p.get('etiquette') or 'und', 'titre': p.get('titre') or '', 'codec': p.get('codec'),
                           'langue': LE.code3(p.get('langue')) or None, 'accord': p.get('accord'),
                           'confiance': LE.confiance(nn, tot) if p.get('langue') else 'basse'})
        fichiers[ch] = {'taille': taille(ch), 'type': 'film' if typ == 'film' else 'episode', 'id_arr': int(re.sub(r'\D.*', '', i) or 0) if i[:1].isdigit() else None,
                        'titre': r.get('libelle'), 'quand': r.get('quand') or '2026-12-23', 'source': 'audit-20261223', 'pistes': pistes}
        n += 1
    try:
        with open(AUDIT_22, encoding='utf-8') as f:
            lignes = list(csv.DictReader(f, delimiter='\t'))
    except OSError:
        lignes = []
    par_fichier = {}
    for x in lignes:
        if x.get('chemin'):
            par_fichier.setdefault(x['chemin'], []).append(x)
    for ch, xs in par_fichier.items():
        if ch in fichiers:
            continue
        fichiers[ch] = {'taille': taille(ch), 'type': 'film' if xs[0]['type'] == 'film' else 'episode', 'id_arr': int(xs[0]['id_arr'] or 0),
                        'titre': xs[0]['titre'], 'quand': '2026-12-22', 'source': 'audit-20261222',
                        'pistes': [{'n': int(x['piste']), 'etiquette': 'und', 'langue': LE.code3(x['langue_entendue']) or None,
                                    'accord': '1/1' if x['langue_entendue'] else '0/0', 'confiance': 'basse'} for x in xs]}
        n += 1
    return n


# ------------------------------------------------------------------------------------------------ programme
def service_vocal_ok():
    try:
        with urllib.request.urlopen(VOIX.rsplit('/v1/', 1)[0] + '/health', timeout=20) as r:
            return r.status == 200
    except OSError:
        return False


def main(argv):
    modes = [a for a in argv if a in ('--simuler', '--appliquer', '--retour')]
    if len(modes) > 1:
        sys.exit('usage : ecoute-langues.py --simuler | --appliquer | --retour [--max-minutes N] [--max-fichiers N] [--titre MOT] '
                 '[--importer-audit] [--sans-ecoute]')
    mode = modes[0] if modes else '--simuler'

    def opt(nom, defaut=None):
        return argv[argv.index(nom) + 1] if nom in argv and argv.index(nom) + 1 < len(argv) else defaut
    max_min = float(opt('--max-minutes', 150))
    max_f = int(opt('--max-fichiers', 0) or 0)
    titre = (opt('--titre') or '').lower()

    os.makedirs(DOSSIER, mode=0o755, exist_ok=True)
    if mode != '--simuler':                       # la simulation n'écrit rien : elle peut tourner pendant un passage
        verrou = open(VERROU, 'w')
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            log('un autre passage est en cours : rien fait')
            return 0
    if mode == '--retour':
        return retour()

    doc = lire_doc()
    if '--importer-audit' in argv:
        if mode == '--appliquer':
            copie_avant()
            n = importer_audit(doc)
            ecrire_doc(doc)
            log('audit repris : %d fichier(s) ajouté(s) à l\'état' % n)
        else:
            n = importer_audit(json.loads(json.dumps(doc)))
            print('[simulation] l\'audit ajouterait %d fichier(s) à l\'état' % n)
        if '--sans-ecoute' in argv:
            return 0

    fichiers = None
    for essai in (1, 2):
        try:
            fichiers = lister()
            break
        except (OSError, ValueError) as e:
            if essai == 1:
                log('Radarr / Sonarr sans réponse (%s) : nouvel essai dans 60 s' % type(e).__name__)
                time.sleep(60)
    if fichiers is None:
        log('ERREUR : Radarr / Sonarr injoignables')
        return 1
    pf, ps = fr_complet_reclame()
    liste = candidats(fichiers, doc['fichiers'], pf, ps)
    if titre:
        liste = [f for f in liste if titre in f['titre'].lower() or titre in f['chemin'].lower()]
    if max_f:
        liste = liste[:max_f]
    print('%d fichier(s) à écouter (récents : %d ; faux manquants Bazarr : %d ; autres : %d)'
          % (len(liste), *(sum(1 for f in liste if f['prio'] == p) for p in (0, 1, 2))))
    if mode == '--simuler':
        for f in liste[:30]:
            print('  [%d] %s : %s (%s)' % (f['prio'], f['titre'], os.path.basename(f['chemin'])[:70], f['motif']))
        if len(liste) > 30:
            print('  ... et %d autres' % (len(liste) - 30))
        print('[simulation] rien n\'a été écouté ni écrit')
        return 0
    if not liste:
        log('rien à écouter')
        return 0
    if not service_vocal_ok():
        log('ERREUR : service vocal local (127.0.0.1:8181) injoignable')
        return 1
    os.makedirs(TMP, exist_ok=True)
    os.chown(TMP, UID, GID)
    copie_avant()
    debut, faits, pannes = time.time(), 0, 0
    for f in liste:
        if time.time() - debut > max_min * 60:
            log('budget de %d min atteint : %d fichier(s) restent pour le prochain passage' % (max_min, len(liste) - faits))
            break
        try:
            r = traiter(f)
            pannes = 0
        except (RuntimeError, ValueError, subprocess.TimeoutExpired, OSError) as e:
            pannes += 1
            log('  échec %s : %s' % (f['titre'], e))
            if pannes >= 5:
                log('ERREUR : 5 échecs de suite (Docker ou service vocal en panne ?) : arrêt')
                ecrire_doc(doc)
                return 1
            continue
        doc['fichiers'][f['chemin']] = r
        ecrire_doc(doc)
        faits += 1
        log('  %s | %s | %s' % (f['titre'], os.path.basename(f['chemin'])[:60],
                                ' ; '.join('a%d[%s] %s %s %s' % (p['n'], p['etiquette'], p.get('langue'), p.get('accord', '-'), p.get('confiance'))
                                           for p in r['pistes'])))
    log('passage fini : %d fichier(s) écouté(s) en %d min' % (faits, (time.time() - debut) / 60))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
