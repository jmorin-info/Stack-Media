#!/usr/bin/env python3
"""Tests hors ligne de la rubrique « Documentaires ARTE » (chantier arte-20261224). Aucun réseau (catalogue figé), aucun Docker
(faux outil scripts/tests/arte/faux-outil.py), aucune garde réelle, tout dans un dossier temporaire ; mkvmerge réel (remux de mini.mkv).
Sortie : « => N vérifications, M échec(s) » ; code 0 si tout est vert, 1 sinon."""
import importlib.util, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time
import xml.etree.ElementTree as ET

ICI = os.path.dirname(os.path.abspath(__file__))
ARTE = os.path.normpath(os.path.join(ICI, '..', 'arte'))
FIXE = os.path.join(ICI, 'arte')
TMP = tempfile.mkdtemp(prefix='arte-test-')
os.environ.update({
    'ARTE_DONNEES': TMP + '/data/arte', 'ARTE_CONFIG': TMP + '/config-arte', 'ARTE_BIBLIO': TMP + '/biblio/documentaires-arte',
    'ARTE_TRAVAIL': TMP + '/biblio/.arte-travail', 'ARTE_SAUVE': TMP + '/sauve', 'ARTE_DATA_PAGE': TMP + '/data',
    'ARTE_PILE': TMP + '/pile', 'ARTE_SANS_GARDES': '1', 'ARTE_FAUX_OUTIL': FIXE + '/faux-outil.py', 'ARTE_HORS_LIGNE': FIXE + '/fige',
    'ARTE_PAUSE': '0', 'ARTE_PAUSE_IMAGE': '0', 'FAUX_TRACE': TMP + '/trace.jsonl'})
os.environ.pop('ARTE_FIGER', None)
sys.path.insert(0, ARTE)
import arte_lib as A          # noqa: E402
import arte_gouts as G        # noqa: E402


def charger(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, os.path.join(ARTE, fichier))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


C = charger('arte_catalogue', 'arte-catalogue.py')
T = charger('arte_telecharger', 'arte-telecharger.py')
N, ECHECS = 0, []


def ok(cond, quoi):
    global N
    N += 1
    if not cond:
        ECHECS.append(quoi)
        print('ÉCHEC : ' + quoi)


def silence(*a, **k):
    pass


# ------------------------------------------------------------------------------------------------ données de la pile (profils, goûts, notes)
def preparer_pile():
    d = TMP + '/data'
    os.makedirs(d + '/profils', exist_ok=True)
    os.makedirs(TMP + '/pile/config/demandes/data/profils', exist_ok=True)
    profils = {'version': 1, 'profils': [{'id': 'p1', 'nom': 'Un', 'enfant': False}, {'id': 'p2', 'nom': 'Deux', 'enfant': False},
                                          {'id': 'enfants', 'nom': 'Enfants', 'enfant': True}]}
    for f in (d + '/profils/profils.json', TMP + '/pile/config/demandes/data/profils/profils.json'):
        json.dump(profils, open(f, 'w'))
    g = sqlite3.connect(d + '/gouts.db')
    g.execute('create table resultat (profil TEXT PRIMARY KEY, maj INTEGER, json TEXT)')
    g.execute('create table fiche (cle TEXT PRIMARY KEY, maj INTEGER, json TEXT)')
    g.execute('insert into resultat values (?,?,?)', ('p1', 0, json.dumps({'profil': {'genres': [['Histoire', 20], ['Guerre', 10]]}})))
    g.execute('insert into fiche values (?,?,?)', ('movie:1', 0, json.dumps({'genres': ['Documentaire', 'Histoire']})))
    g.commit()
    g.close()
    n = sqlite3.connect(d + '/notes.db')
    n.execute('create table notes (profil TEXT, genre TEXT, tmdb INTEGER, etoiles INTEGER, titre TEXT, annee INTEGER, quand INTEGER, source TEXT, '
              'kodi_val INTEGER, kodi_etat TEXT, PRIMARY KEY (profil, genre, tmdb))')
    n.execute("insert into notes values ('p1','movie',1,5,'x',2000,0,'page',null,null)")
    n.commit()
    n.close()
    os.makedirs(TMP + '/config-arte', exist_ok=True)
    json.dump({'marge_libre_go': 0, 'mixte': {'actif': False}}, open(TMP + '/config-arte/reglages.json', 'w'))   # /tmp des tests est petit ;
    # source mixte coupée pour les tests d'avant (arte-20261224) ; test_mixte la rallume avec de faux indexeurs


# ------------------------------------------------------------------------------------------------ 1. fonctions pures
def test_pures():
    it = {'programId': '123456-000-A', 'kind': {'code': 'SHOW'}, 'genre': {'id': 1}, 'title': 'Les pharaons', 'duration': 3000,
          'availability': {'start': '2026-12-20T04:00:00Z', 'end': '2027-01-05T04:00:00Z', 'hasVideoStreams': True},
          'audioVersions': [{'code': 'VF'}, {'code': 'STM'}], 'offlineAvailability': True, 'mainImage': {'url': 'https://x/img/__SIZE__'},
          'shortDescription': '<p>Une civilisation</p>'}
    e = A.entree_de_teaser(it, 'HIS', 'Les plus récentes', 'v')
    ok(e and e['type'] == 'unitaire' and e['theme'] == 'histoire', 'teaser unitaire, thème de la page Histoire')
    ok(e['image'] == 'https://x/img/400x225' and e['image_grande'] == 'https://x/img/1920x1080', 'taille des vignettes')
    ok(e['langues']['vf'] and e['langues']['stm'] and e['langues']['connues'], 'langues annoncées')
    ok(e['resume'] == 'Une civilisation', 'balises HTML retirées du résumé')
    ok(A.entree_de_teaser(dict(it, genre={'id': 4}), 'HIS', '', 'v') is None, 'magazine (genre 4) écarté')
    ok(A.entree_de_teaser(dict(it, kind={'code': 'BONUS'}), 'HIS', '', 'v') is None, 'bonus écarté')
    ok(A.entree_de_teaser(dict(it, availability={'hasVideoStreams': False}), 'HIS', '', 'v') is None, 'programme pas encore en ligne écarté')
    ep = A.entree_de_teaser(dict(it, episodeInfo={'season': 2, 'episode': 4, 'totalEpisodes': 6}), 'DOR', 'Regards sur le monde', 'v')
    ok(ep['type'] == 'episode' and ep['episode']['saison'] == 2 and ep['theme'] == 'geopolitique', 'épisode et thème de la rangée')
    ok(A.themes_par_mots("Un peintre et son musée")[0] == 'arts', 'thème par mots : arts')
    ok(A.theme_de_zone('DEC', 'Animaux') == 'nature' and A.theme_de_zone('CPO', 'x') == 'arts', 'thème de zone par défaut de la page')
    ok(A.propre('A/B: "C"?') == 'A - B - C', 'nom de fichier sans caractères interdits')
    ok(A.chemins_kodi({'type': 'unitaire', 'titre': 'Les pharaons', 'annee': 2024}) == ('Films/Les pharaons (2024)', 'Les pharaons (2024)', 'film'),
       'chemin Kodi d\'un unitaire')
    c = A.chemins_kodi({'type': 'episode', 'titre': 'La guerre (1/7)', 'serie': {'titre': 'La guerre'}, 'episode': {'saison': None, 'numero': 1}})
    ok(c == ('Séries/La guerre/Saison 01', 'La guerre - S01E01 - Épisode 1', 'episode'), 'chemin Kodi d\'un épisode « (1/7) »: %s' % (c,))
    c = A.chemins_kodi({'type': 'episode', 'titre': 'GEO Reportage', 'sous_titre': 'Islande', 'serie': {'titre': 'GEO Reportage'},
                        'episode': {'saison': 3, 'numero': 12}})
    ok(c[1] == 'GEO Reportage - S03E12 - Islande', 'titre d\'épisode pris dans le sous-titre')
    srt, n = A.vtt_vers_srt('WEBVTT\n\nNOTE x\n\n1\n00:01.000 --> 00:02.500 align:start\n<i>Salut</i> &amp; toi\n\n00:00:03.000 --> 00:00:04.000\n\n')
    ok(n == 1 and '00:00:01,000 --> 00:00:02,500' in srt and 'Salut & toi' in srt, 'WebVTT -> SRT (horodatage court, balises, cue vide)')
    for x in (A.nfo_film({'titre': 'A & B', 'annee': 2020, 'theme': 'histoire', 'id': '1'}, 60),
              A.nfo_episode({'titre': 'E', 'serie': {'titre': 'S'}, 'episode': {'saison': 1, 'numero': 2}, 'id': '2'}, 60),
              A.nfo_serie('S <1>', 'RC-1', 'r', 2020)):
        ok(ET.fromstring(x.split('?>', 1)[1]) is not None, 'fiche .nfo bien formée')
    ok(A.dans_plages(['00:30-07:30'], __import__('datetime').datetime(2026, 1, 1, 3, 0)) and
       not A.dans_plages(['00:30-07:30'], __import__('datetime').datetime(2026, 1, 1, 20, 0)) and
       A.dans_plages(['23:00-02:00'], __import__('datetime').datetime(2026, 1, 1, 1, 0)), 'heures creuses (dont plage à cheval sur minuit)')


# ------------------------------------------------------------------------------------------------ 2. gardes (mêmes règles que dv-cm)
def test_gardes():
    os.environ.pop('ARTE_SANS_GARDES')
    try:
        compteurs = {'101': [0, 0], '102': [0, 5_000_000]}
        lire = lambda p: compteurs[str(p)].pop(0)
        r = A.lecture_en_cours(('a', 'b'), intervalle=1, lire=lire, pid_de=lambda c: {'a': '101', 'b': '102'}[c])
        ok(r and 'b' in r, 'lecture en cours détectée (5 Mo/s)')
        compteurs = {'101': [0, 100_000]}
        ok(A.lecture_en_cours(('a',), intervalle=1, lire=lambda p: compteurs[str(p)].pop(0), pid_de=lambda c: '101') is None,
           'faible débit : pas de lecture')
        ok(A.lecture_en_cours(('a',), intervalle=0, pid_de=lambda c: '') is None, 'conteneur absent ignoré')
        ok(A.transfert_en_cours(actif=lambda u: u == 'media-rapatriement') == 'transfert en cours (media-rapatriement)', 'transfert détecté')
        ok(A.transfert_en_cours(actif=lambda u: False) is None, 'aucun transfert')
    finally:
        os.environ['ARTE_SANS_GARDES'] = '1'
    regl = A.reglages()
    ok(T.gardes(dict(regl, plages=['00:00-00:01'] if time.strftime('%H:%M') > '00:01' else ['12:00-12:01'])) .startswith('hors des heures'),
       'hors heures creuses : la file attend')
    ok(T.gardes(dict(regl, plages=[]), maintenant_force=True) is None, '--maintenant passe outre les heures creuses (gardes neutralisées)')
    os.makedirs(A.BIBLIO, exist_ok=True)
    open(A.BIBLIO + '/gros', 'wb').write(b'x' * 1000)
    r, u, l = T.place(dict(regl, plafond_go=1e-7))
    ok(r and r.startswith('plafond'), 'plafond du dossier respecté')
    r, u, l = T.place(dict(regl, marge_libre_go=1e9))
    ok(r and r.startswith('place du disque'), 'marge du disque respectée')
    os.remove(A.BIBLIO + '/gros')


# ------------------------------------------------------------------------------------------------ 3. catalogue figé et propositions
def test_catalogue():
    r = subprocess.run([sys.executable, '-I', ARTE + '/arte-catalogue.py', '--simuler', '--hors-ligne', FIXE + '/fige'],
                       capture_output=True, text=True, env=os.environ, timeout=120)
    ok(r.returncode == 0 and 'simulation' in r.stdout, 'catalogue --simuler sur le catalogue figé : %s' % r.stderr[-200:])
    ok(not os.path.exists(A.DONNEES + '/catalogue.json'), '--simuler n\'écrit rien')
    r = subprocess.run([sys.executable, '-I', ARTE + '/arte-catalogue.py', '--appliquer', '--hors-ligne', FIXE + '/fige'],
                       capture_output=True, text=True, env=os.environ, timeout=120)
    ok(r.returncode == 0, 'catalogue --appliquer (figé) : %s' % (r.stdout + r.stderr)[-300:])
    cat = A.lire_json(A.DONNEES + '/catalogue.json', {})
    progs = cat.get('programmes') or {}
    ok(len(progs) >= 40, 'catalogue figé : %d documentaires' % len(progs))
    ok(all(e['theme'] in A.THEMES for e in progs.values()), 'chaque documentaire a un des six thèmes')
    ok(all(e['type'] in ('unitaire', 'episode', 'serie') for e in progs.values()), 'type unitaire / épisode / série')
    ok(all(k in e for e in progs.values() for k in ('titre', 'resume', 'duree_s', 'fin', 'langues', 'image', 'telechargeable_app')),
       'champs du contrat présents')
    ok(all((e.get('duree_s') or 0) >= 900 for e in progs.values() if e['type'] != 'serie'), 'extraits de moins de 15 min écartés')
    ok(os.stat(A.DONNEES + '/catalogue.json').st_mode & 0o644 == 0o644, 'catalogue lisible par la page')
    p = A.lire_json(A.DONNEES + '/propositions.json', {})
    ok(set(p.get('profils') or {}) == {'p1', 'p2'}, 'propositions : profil Enfants exclu par défaut')
    pr = p['profils']['p1']
    ok(pr['gouts']['themes']['histoire'] == 1.0 and 'J\'adore' in pr['gouts']['origine'], 'goûts : Histoire en tête pour p1 (genres + J\'adore)')
    ok(all(v >= .25 for v in pr['gouts']['themes'].values()), 'plancher : aucun thème écarté')
    ok(all(set(x) >= {'id', 'score', 'raisons'} for r_ in ('nouveautes', 'bientot', 'pour_toi') for x in pr[r_]), 'format des rayons')
    now = A.maintenant()
    ok(all(0 <= (A.lire_date(progs[x['id']]['fin']) - now).days <= 21 for x in pr['bientot']), 'rayon « Bientôt indisponibles » : fin dans 21 j')
    ok(all((now - A.lire_date(progs[x['id']]['debut'])).days <= 14 for x in pr['nouveautes']), 'rayon « Nouveautés » : arrivés depuis 14 j')
    top = [progs[x['id']]['theme'] for x in pr['pour_toi'][:5]]
    ok(top.count('histoire') >= 3, 'Pour toi de p1 : surtout de l\'histoire (%s)' % top)
    # fusion : un programme expiré disparaît, vu_le est gardé
    anciens = {'X': {'id': 'X', 'fin': '2000-01-01T00:00:00Z', 'vu_le': 'a'}, 'Y': dict(next(iter(progs.values())), id='Y', vu_le='ancien',
               revu_le=A.iso())}
    f = C.fusionner(anciens, {}, now)
    ok('X' not in f and f.get('Y', {}).get('hors_listes'), 'fusion : expiré retiré, absent des listes gardé 14 jours')
    # pas pour moi
    g = {'p1': {'pas_pour_moi': [pr['pour_toi'][0]['id']]}}
    p2 = G.calculer(cat, g, {}, A.reglages())
    ok(pr['pour_toi'][0]['id'] not in [x['id'] for x in p2['profils']['p1']['pour_toi']], '« Pas pour moi » retiré des propositions')
    p3 = G.calculer(cat, {}, {pr['pour_toi'][0]['id']: 'telecharge'}, A.reglages())
    ok(pr['pour_toi'][0]['id'] not in [x['id'] for x in p3['profils']['p1']['pour_toi']], 'déjà téléchargé : retiré de « Pour toi »')
    p4 = G.calculer(cat, {}, {}, dict(A.reglages(), profils_exclus=[]))
    ok('enfants' in p4['profils'], 'profil Enfants possible si on le retire des exclus')


# ------------------------------------------------------------------------------------------------ 4. choix des pistes
def test_formats():
    info = json.load(open(FIXE + '/info-vf.json'))
    regl = A.reglages()
    c = T.choisir_formats(info, regl)
    ok(c['decision'] == 'VF' and c['audio']['version'] == 'VF' and 'confort' not in c['audio']['id'], 'VF prise (ni confort audio ni audiodescription)')
    ok(c['video']['hauteur'] == 1080 and c['video']['codec'].startswith('hev'), '1080p, HEVC préféré (classé devant par ARTE)')
    ok(T.choisir_formats(info, dict(regl, codec_prefere='avc'))['video']['codec'].startswith('avc'), 'réglage AVC respecté')
    st = {s['cle']: s for s in c['sous_titres']}
    ok(set(st) == {'fr-forced', 'fr-acc'} and st['fr-forced']['force'] and st['fr-forced']['defaut'] and not st['fr-acc']['defaut'],
       'VF : sous-titres français gardés, forcés par défaut')
    vo = json.loads(json.dumps(info))
    vo['formats'] = [f for f in vo['formats'] if '_aud_VF-' not in (f.get('url') or '') and 'VFAUD' not in (f.get('url') or '')]
    vo['subtitles']['fr'] = [{'ext': 'vtt'}]
    c = T.choisir_formats(vo, regl)
    ok(c['decision'] == 'VO sous-titrée français' and c['audio']['version'].startswith('VO'), 'sans VF : VO')
    ok([s['cle'] for s in c['sous_titres'] if s['defaut']] == ['fr'], 'sans VF : sous-titres français complets par défaut')
    sans = json.loads(json.dumps(vo))
    sans['subtitles'] = {'en': [{}]}
    ok(T.choisir_formats(sans, regl).get('refus'), 'ni VF ni sous-titres français : refusé')
    ok(T.choisir_formats({'formats': []}, regl).get('refus'), 'aucune vidéo : refusé')


# ------------------------------------------------------------------------------------------------ 5. demandes de la page
def test_demandes():
    os.makedirs(T.DEMANDES, exist_ok=True)
    cat = A.lire_json(A.DONNEES + '/catalogue.json', {})
    un = next(pid for pid, e in cat['programmes'].items() if e['type'] == 'unitaire')
    ecrire = lambda nom, d: open(os.path.join(T.DEMANDES, nom), 'w').write(d if isinstance(d, str) else json.dumps(d))
    ecrire('a.json', {'action': 'telecharger', 'id': un, 'profil': 'p1'})
    ecrire('b.json', {'action': 'aime', 'id': un, 'profil': 'p2'})
    ecrire('c.json', {'action': 'telecharger', 'id': '../../etc/passwd', 'profil': 'p1'})
    ecrire('d.json', {'action': 'supprimer', 'id': un, 'profil': 'p1'})
    ecrire('e.json', {'action': 'telecharger', 'id': un, 'profil': 'inconnu'})
    ecrire('f.json', 'pas du json')
    ecrire('g.json.tmp', {'action': 'telecharger', 'id': un})
    ecrire('h.json', {'action': 'telecharger', 'id': un, 'profil': 'p1'})
    n = T.relever(False, silence)
    ok(n == 7 and len(os.listdir(T.DEMANDES)) == 8, '--simuler des demandes : rien déplacé')
    T.relever(True, silence)
    f = T.lire_file()
    ok([x['id'] for x in f['elements']] == [un], 'une seule mise en file (doublon ignoré, identifiants invalides refusés)')
    rejetees = [x for x in os.listdir(T.TRAITEES) if x.endswith('.rejetee')]
    ok(len(rejetees) == 4, 'demandes invalides mises de côté avec la raison (%d)' % len(rejetees))
    ok(os.listdir(T.DEMANDES) == ['g.json.tmp'], 'fichier .tmp (en cours d\'écriture par la page) laissé')
    g = A.lire_json(T.GOUTS, {})
    ok(un in g['p2']['aime'] and g['p2']['themes'], '« J\'aime » enregistré avec son thème')
    ecrire('i.json', {'action': 'pas-pour-moi', 'id': un, 'profil': 'p2'})
    ecrire('j.json', {'action': 'annuler', 'id': un, 'profil': 'p1'})
    T.relever(True, silence)
    g = A.lire_json(T.GOUTS, {})
    ok(un in g['p2']['pas_pour_moi'] and un not in g['p2']['aime'], '« Pas pour moi » remplace « J\'aime »')
    ok(T.element(T.lire_file(), un)['etat'] == 'annule', 'annulation d\'un élément en file')
    os.remove(os.path.join(T.DEMANDES, 'g.json.tmp'))


# ------------------------------------------------------------------------------------------------ 6. téléchargement de bout en bout (faux outil, vrai mkvmerge)
def test_telechargement():
    if not shutil.which('mkvmerge'):
        ok(False, 'mkvmerge absent')
        return
    regl = A.reglages()
    pid = '127455-004-A'                                   # page « programme » figée (épisode d'une collection)
    T.modifier_file(lambda f: T.ajouter(f, pid, 'p1', 'essai'))
    os.environ['FAUX_COUPURES'] = '1'                          # première tentative coupée : reprise au deuxième essai
    code = T.passage(regl, 2, True, silence)
    x = T.element(T.lire_file(), pid)
    ok(x['etat'] == 'telecharge', 'téléchargement après une coupure : %s %s' % (x['etat'], x.get('erreur')))
    ok(code == 0, 'une coupure reprise n\'est pas un échec (pas d\'alerte)')
    ok(x.get('essais') == 1, 'un essai raté compté')
    trace = [json.loads(l) for l in open(TMP + '/trace.jsonl')]
    dl = [t for t in trace if t[0] == 'yt-dlp' and '-J' not in t[2]]
    ok(len(dl) == 2 and all('--continue' in t[2] and '--limit-rate' in t[2] and '-N' in t[2] for t in dl), 'reprise (--continue), débit limité, 1 fragment à la fois')
    ok(all('--merge-output-format' in t[2] and '--recode-video' not in t[2] and '-x' not in t[2] for t in dl), 'aucun réencodage demandé')
    ff = [t for t in trace if t[0] == 'ffmpeg']
    ok(len(ff) == 3, 'lisibilité vérifiée au début, au milieu et à la fin')
    chemin = os.path.join(A.BIBLIO, x['chemin'])
    ok(os.path.exists(chemin) and chemin.startswith(A.BIBLIO + '/Séries/'), 'épisode rangé sous Séries/ : %s' % x['chemin'])
    d = os.path.dirname(chemin)
    base = os.path.basename(chemin)[:-4]
    ok(os.path.exists(os.path.join(d, base + '.nfo')) and os.path.exists(os.path.join(os.path.dirname(d), 'tvshow.nfo')), 'fiches Kodi épisode et série')
    ok(os.path.exists(os.path.join(d, base + '-thumb.jpg')) and os.path.exists(os.path.join(os.path.dirname(d), 'poster.jpg')), 'images Kodi')
    j = json.loads(subprocess.run(['mkvmerge', '-J', chemin], capture_output=True, text=True).stdout)
    types = [t['type'] for t in j['tracks']]
    ok(types == ['video', 'audio', 'subtitles', 'subtitles'], 'pistes : vidéo, audio, 2 sous-titres (%s)' % types)
    a = j['tracks'][1]['properties']
    ok(a.get('language_ietf') == 'fr' and a.get('default_track'), 'audio VF par défaut')
    s = [t['properties'] for t in j['tracks'] if t['type'] == 'subtitles']
    ok(s[0].get('forced_track') and s[0].get('default_track') and not s[1].get('default_track'), 'sous-titres forcés par défaut, SDH non')
    ok(j['tracks'][0]['codec'].startswith('AVC'), 'vidéo d\'origine recopiée telle quelle (codec inchangé)')
    ok(not os.path.exists(os.path.join(A.TRAVAIL, pid)), 'dossier de travail nettoyé')
    e = A.lire_json(T.ETAT_PAGE, {})
    ok(e['bibliotheque'] and e['bibliotheque'][0]['id'] == pid and e['bibliotheque'][0]['chemin'].startswith('documentaires-arte/'),
       'telechargements.json : documentaire listé pour la page')
    ok(e['menage']['actif'] is False and 'rien n\'est supprimé' in e['menage']['regle_proposee'], 'ménage proposé, jamais actif')
    # lecture imparfaite : refusée et rien posé
    pid2 = '131575-000-A'
    os.environ['FAUX_COUPURES'] = '0'
    os.environ['FAUX_FFMPEG_ERREUR'] = '1'
    cache = A.lire_json(A.CONFIG + '/fiches-cache.json', {})
    cache[pid2] = {'annee': 2025, 'lu_le': A.iso()}
    A.ecrire_json(A.CONFIG + '/fiches-cache.json', cache)
    cat = A.lire_json(A.DONNEES + '/catalogue.json', {})
    cat['programmes'][pid2] = {'id': pid2, 'type': 'unitaire', 'titre': 'Essai', 'fin': '2099-01-01T00:00:00Z', 'langues': {}, 'theme': 'histoire',
                               'telechargeable_app': True}
    A.ecrire_json(A.DONNEES + '/catalogue.json', cat)
    T.modifier_file(lambda f: T.ajouter(f, pid2, 'p1', 'essai'))
    code = T.passage(regl, 1, True, silence)
    x2 = T.element(T.lire_file(), pid2)
    ok(x2['etat'] == 'echec' and 'lecture imparfaite' in (x2.get('erreur') or ''), 'décodage en erreur : échec après 3 essais (%s)' % x2['etat'])
    ok(code == 1, 'échec définitif : code 1 (alerte OnFailure)')
    ok(not os.path.exists(os.path.join(A.BIBLIO, 'Films', 'Essai (2025)')), 'rien posé dans la médiathèque après un échec')
    os.environ['FAUX_FFMPEG_ERREUR'] = '0'
    # refus : ARTE ne le propose pas au téléchargement dans son appli
    cat['programmes'][pid2]['telechargeable_app'] = False
    A.ecrire_json(A.DONNEES + '/catalogue.json', cat)
    T.modifier_file(lambda f: T.ajouter(f, pid2, 'p1', 'essai'))
    T.passage(regl, 1, True, silence)
    ok(T.element(T.lire_file(), pid2)['etat'] == 'refuse', 'programme non téléchargeable dans l\'appli ARTE : refusé')
    # hors heures creuses : rien ne bouge
    cat['programmes'][pid2]['telechargeable_app'] = True
    A.ecrire_json(A.DONNEES + '/catalogue.json', cat)
    T.modifier_file(lambda f: T.ajouter(f, pid2, 'p1', 'essai'))
    n_avant = len(open(TMP + '/trace.jsonl').readlines())
    T.passage(dict(regl, plages=[]), 1, False, silence)
    ok(T.element(T.lire_file(), pid2)['etat'] == 'en-file' and len(open(TMP + '/trace.jsonl').readlines()) == n_avant,
       'hors heures creuses : aucun appel à l\'outil')
    T.modifier_file(lambda f: T.element(f, pid2).update(etat='annule'))


# ------------------------------------------------------------------------------------------------ 6 bis. source mixte (arte-mixte-20261224)
import arte_indexeurs as I    # noqa: E402

FAUX = {'recherches': [], 'supprimes': [], 'notes': [], 'prets': set(), 'releases': {}, 'sondes': {}, 'budget': (True, 'essai')}


def faux_prowlarr(chemin, delai=90):
    if chemin == 'indexer':
        return [{'id': 1, 'name': 'IdxA', 'enable': True, 'protocol': 'torrent', 'privacy': 'private'},
                {'id': 2, 'name': 'IdxB', 'enable': True, 'protocol': 'torrent', 'privacy': 'private'},
                {'id': 3, 'name': 'Public', 'enable': True, 'protocol': 'torrent', 'privacy': 'public'},
                {'id': 4, 'name': 'Coupe', 'enable': False, 'protocol': 'torrent', 'privacy': 'private'}]
    FAUX['recherches'].append(chemin)
    import urllib.parse as up
    q = up.parse_qs(chemin.split('?', 1)[1])
    ix = int(q['indexerIds'][0])
    return [dict(r, indexer='Idx%d' % ix) for r in FAUX['releases'].get(q['query'][0], []) if ix == 1]


def faux_ad(chemin, d=None):
    if chemin == '/v4.1/magnet/status':
        return {'magnets': []}
    if chemin == '/v4/magnet/upload':
        h = d['magnets[]'][0]
        FAUX.setdefault('ids', {})['m-' + h[:4]] = h
        return {'magnets': [{'id': 'm-' + h[:4], 'hash': h, 'ready': h in FAUX['prets']}]}
    if chemin == '/v4/magnet/files':
        h = FAUX['ids'][d['id[]'][0]]
        return {'magnets': [{'files': [{'n': 'Sample.mkv', 's': 5, 'l': 'https://x/s'}, {'n': 'video-%s.mkv' % h, 's': 0, 'l': 'https://x/' + h}]}]}
    if chemin == '/v4/link/unlock':
        return {'link': d['link'] + '?jeton=secret', 'filename': os.path.basename(d['link']) + '.mkv', 'filesize': 0}
    if chemin == '/v4/magnet/delete':
        FAUX['supprimes'].append(d['id'])
        return {}
    raise AssertionError(chemin)


def ffprobe(h, audio, langue='fre', duree='12.02', vbr='12000000', sous_titres=('fre',)):
    s = [{'codec_type': 'video', 'codec_name': 'h264', 'height': h, 'width': h * 16 // 9, 'bit_rate': vbr}]
    s += [{'codec_type': 'audio', 'codec_name': c, 'profile': p, 'channels': ch, 'tags': {'language': langue}} for c, p, ch in audio]
    s += [{'codec_type': 'subtitle', 'codec_name': 'subrip', 'tags': {'language': lg}} for lg in sous_titres]
    return {'streams': s, 'format': {'duration': duree}}


class FauxQ:
    autorise = (True, '')
    espace = (True, 900.0, 500.0)

    def plafond_autoriser(self, *a, **k):
        return self.autorise

    def garde_espace_remplacement(self, *a, **k):
        return self.espace

    def plafond_noter(self, *a, **k):
        FAUX['notes'].append((a, k))


def test_marge_wd():
    # seuils-espace (cf5c4d8) : ARTE est « facultatif », marge = seuils_espace.pool_arret_go("qualite") sauf réglage explicite
    sys.path.insert(0, os.path.dirname(ARTE))
    import seuils_espace
    ok(A.REGLAGES_DEFAUT['marge_libre_go'] is None, 'marge du WD : pas de valeur propre à ARTE par défaut')
    ok(A.marge_go({'marge_libre_go': None}) == float(seuils_espace.pool_arret_go('qualite')), 'marge du WD lue sur l\'échelle commune (%s Go)'
       % A.marge_go({}))
    ok(A.marge_go({'marge_libre_go': 0}) == 0, 'réglage explicite gardé (essais)')
    libre = (A.libre_octets(os.path.dirname(A.BIBLIO)) or 0) / 1e9
    r, _, _ = T.place({'plafond_go': 10 ** 6, 'marge_libre_go': libre + 1})
    ok(r and 'place du disque' in r, 'sous la marge : la file attend (%s)' % r)


def test_mixte():
    fq = FauxQ()
    I._q = lambda: fq
    I.prowlarr, I.ad = faux_prowlarr, faux_ad
    I.sonder = lambda url, image=None: FAUX['sondes'][url.split('/')[-1].split('?')[0]]
    I.budget = lambda cout=1: FAUX['budget']
    I.PAUSE_RECHERCHE, I.DERNIERE_RECHERCHE = 0, TMP + '/derniere-recherche'
    # --- fonctions pures : identification et mesure
    e = {'titre': 'Le Grand Essai', 'annee': 2020, 'type': 'unitaire', 'duree_s': 12}
    ok(I.identifier(e, 'Le.Grand.Essai.2020.MULTi.1080p.BluRay.x264-G')[0], 'identification : titre et année concordants')
    ok(not I.identifier(e, 'Le.Grand.Essai.Retour.2020.MULTi.1080p')[0], 'identification : autre titre refusé')
    ok(not I.identifier(e, 'Le.Grand.Essai.2014.MULTi.1080p')[0], 'identification : autre année refusée')
    ok(not I.identifier(e, 'Le.Grand.Essai.S01E01.FRENCH.1080p')[0], 'identification : épisode de série pour un unitaire refusé')
    ep = {'titre': 'x', 'type': 'episode', 'serie': {'titre': 'La Guerre de Sécession (1861-1865)'}, 'episode': {'saison': 1, 'numero': 2}}
    ok(I.titre_recherche(ep) == 'la guerre de secession', 'épisode : recherche par le nom de la série (sans les dates)')
    ok(I.identifier(ep, 'La.Guerre.De.Secession.S01E02.FRENCH.1080p')[0] and not I.identifier(ep, 'La.Guerre.De.Secession.S01E03.FRENCH.1080p')[0],
       'épisode : numéro d\'épisode vérifié')
    ok(I.indices('X.2020.FRENCH.1080p.HDLight.x264', 1, 1)['leger'] and I.indices('X.MULTi.2160p.DV.HDR.TrueHD', 1, 1)['son'] == 4,
       'indices du nom : version allégée, son sans perte, HDR')
    ref = {'hauteur': 1080, 'video_mbits': 2.4, 'rang_son': 1, 'duree_s': 12}
    m = I.mesurer(ffprobe(1080, [('dts', 'DTS-HD MA', 6)]))
    ok(I.comparer(e, ref, m, True)[0], 'comparaison : DTS-HD MA 5.1 en VF et 12 Mb/s = meilleure')
    ok(not I.comparer(e, ref, I.mesurer(ffprobe(1080, [('aac', 'LC', 2)], vbr='2500000')), True)[0], 'comparaison : même qualité = site gardé')
    ok(not I.comparer(e, dict(ref, video_mbits=2.8, codec='hev1'), I.mesurer(ffprobe(1080, [('aac', 'LC', 2)], vbr='5000000')), True)[0],
       'comparaison : H.264 5 Mb/s contre HEVC 2,8 Mb/s = pas nettement meilleur (cas réel de la simulation)')
    ok(I.identifier({'titre': '"Dune" de Jodorowsky', 'type': 'unitaire'}, 'Dune.De.Jodorowsky.2013.DOC.VOF.1080p')[0]
       and I.identifier({'titre': "Jodorowsky's Dune", 'type': 'unitaire'}, 'Jodorowskys.Dune.2013.VFF.1080p')[0]
       and I.indices('X.2022.DOC.VOF.1080p.WEB', 1, 1)['fr'], 'titres souples (apostrophes) ; VOF reconnue comme français')
    ok(I.comparer(e, ref, I.mesurer(ffprobe(2160, [('eac3', '', 6)], duree='14.0')), True, True)[0]
       and not I.comparer(e, ref, I.mesurer(ffprobe(2160, [('eac3', '', 6)], duree='14.0')), True)[0], 'autre montage meilleur : signalé, pas pris')
    ok(not I.comparer(e, ref, I.mesurer(ffprobe(1080, [('dts', 'DTS-HD MA', 6)], duree='13.0')), True)[0], 'comparaison : durée hors ±3 % = site')
    ok(not I.comparer(e, ref, I.mesurer(ffprobe(2160, [('truehd', '', 8)], langue='eng')), True)[0],
       'comparaison : 4K sans VF alors que le programme a une VF = site')
    ok(I.comparer(e, ref, I.mesurer(ffprobe(2160, [('truehd', '', 8)], langue='eng')), False)[0],
       'comparaison : 4K VOSTFR pour un programme sans VF = meilleure')
    ok(not I.comparer(e, ref, I.mesurer(ffprobe(2160, [('truehd', '', 8)], langue='eng', sous_titres=())), False)[0],
       'comparaison : ni VF ni sous-titres français = site')
    # --- budget commun : lu avant chaque requête, aucune requête s'il est atteint
    FAUX['budget'] = (False, '100+1/100')
    try:
        I.chercher(e, silence)
        ok(False, 'budget atteint : exception attendue')
    except I.BudgetAtteint:
        ok(FAUX['recherches'] == [], 'budget atteint : aucune requête envoyée')
    FAUX['budget'] = (True, 'essai')
    # --- de bout en bout : la version de l'indexeur est meilleure
    pid = '133254-000-A'
    a, b, c = 'a' * 40, 'b' * 40, 'c' * 40
    FAUX['releases']['le grand essai'] = [
        {'title': 'Le.Grand.Essai.2020.MULTi.1080p.BluRay.DTS-HD.MA.5.1.x264-GRP', 'infoHash': a, 'size': 8e9, 'seeders': 5},
        {'title': 'Le.Grand.Essai.2020.FRENCH.1080p.HDLight.x264', 'infoHash': 'd' * 40, 'size': 2e9},
        {'title': 'Le.Grand.Essai.2020.MULTi.2160p.WEB.H265-X', 'infoHash': b, 'size': 20e9},
        {'title': 'Un.Autre.Essai.2020.MULTi.2160p', 'infoHash': 'e' * 40, 'size': 20e9}]
    FAUX['prets'] = {a, c}
    FAUX['sondes'][a] = ffprobe(1080, [('dts', 'DTS-HD MA', 6), ('dts', 'DTS-HD MA', 6)])
    cat = A.lire_json(A.DONNEES + '/catalogue.json', {})
    cache = A.lire_json(A.CONFIG + '/fiches-cache.json', {})
    for p_, t_, an in ((pid, 'Le Grand Essai', 2020), ('133255-000-A', 'Doc Pareil', 2021), ('133256-000-A', 'Doc Budget', 2021)):
        cat['programmes'][p_] = {'id': p_, 'type': 'unitaire', 'titre': t_, 'annee': an, 'duree_s': 12, 'fin': '2099-01-01T00:00:00Z',
                                 'langues': {'vf': True}, 'theme': 'histoire', 'telechargeable_app': True}
        cache[p_] = {'annee': an, 'lu_le': A.iso()}
    A.ecrire_json(A.DONNEES + '/catalogue.json', cat)
    A.ecrire_json(A.CONFIG + '/fiches-cache.json', cache)
    regl = dict(A.reglages(), mixte={'actif': True, 'ecart_duree': .03, 'sondes_max': 2})
    T.modifier_file(lambda f: T.ajouter(f, pid, 'p1', 'page'))
    n_trace = len(open(TMP + '/trace.jsonl').readlines())
    T.passage(regl, 1, True, silence)
    x = T.element(T.lire_file(), pid)
    ok(x['etat'] == 'telecharge' and x.get('source') == 'indexeur', 'version d\'indexeur prise : %s %s %s' % (x['etat'], x.get('source'), x.get('erreur')))
    ok(len(FAUX['recherches']) == 2 and all('query=le%20grand%20essai' in r and 'categories=2000' in r for r in FAUX['recherches']),
       'une recherche texte par indexeur privé activé (2), catégories films et séries')
    ok(not any(re.search(r'season|S\d\d', r, re.I) for r in FAUX['recherches']), 'jamais de recherche de saison')
    ok('m-bbbb' in FAUX['supprimes'], 'version pas en cache chez le débrideur : retirée aussitôt du compte')
    ok('m-aaaa' in FAUX['supprimes'], 'copie faite : le magnet ajouté pour l\'occasion quitte le compte')
    ok('DTS' in (x.get('raison_source') or '') and 'VF' in x['raison_source'], 'raison du choix en une phrase : %s' % x.get('raison_source'))
    ok(len(FAUX['notes']) == 1, 'plafond commun de la nuit : prise notée')
    tr = [json.loads(l) for l in open(TMP + '/trace.jsonl').readlines()[n_trace:]]
    ok([t[0] for t in tr if t[0] in ('curl', 'yt-dlp') and '-J' not in t[2]] == ['curl'], 'copie par le lien débridé, aucun téléchargement ARTE')
    ok(not any('jeton' in json.dumps(t) for t in tr), 'le lien débridé n\'apparaît dans aucune ligne de commande')
    chemin = os.path.join(A.BIBLIO, x['chemin'])
    j = json.loads(subprocess.run(['mkvmerge', '-J', chemin], capture_output=True, text=True).stdout)
    ok(x['chemin'] == 'Films/Le Grand Essai (2020)/Le Grand Essai (2020).mkv' and j['tracks'][1]['properties'].get('language') == 'fre',
       'rangé au nom Kodi, piste française relue à l\'arrivée')
    ep_ = A.lire_json(T.ETAT_PAGE, {})
    b_ = next(b for b in ep_['bibliotheque'] if b['id'] == pid)
    ok(b_['source'] == 'indexeur' and b_['qualite'] and b_['raison_source'], 'telechargements.json : source, qualité réelle, raison')
    # --- même qualité que le site : version du site
    FAUX['releases']['doc pareil'] = [{'title': 'Doc.Pareil.2021.FRENCH.1080p.WEB.H264-ARTE', 'infoHash': 'f' * 40, 'size': 1.2e9}]
    T.modifier_file(lambda f: T.ajouter(f, '133255-000-A', 'p1', 'page'))
    T.passage(regl, 1, True, silence)
    x = T.element(T.lire_file(), '133255-000-A')
    ok(x['etat'] == 'telecharge' and x['source'] == 'arte' and 'site' in x['raison_source'], 'rien de mieux : version du site (%s)' % x.get('raison_source'))
    # --- budget atteint : ni recherche ni téléchargement, élément gardé en file
    FAUX['budget'] = (False, 'plein')
    nr = len(FAUX['recherches'])
    T.modifier_file(lambda f: T.ajouter(f, '133256-000-A', 'p1', 'page'))
    T.passage(regl, 1, True, silence)
    x = T.element(T.lire_file(), '133256-000-A')
    ok(x['etat'] == 'en-file' and not x.get('source') and len(FAUX['recherches']) == nr, 'budget atteint : différé, rien pris (%s)' % x['etat'])
    T.modifier_file(lambda f: T.element(f, '133256-000-A').update(etat='annule'))
    FAUX['budget'] = (True, 'essai')
    # --- plafond commun de la nuit atteint, puis garde d'espace du WD : attente, rien copié
    T.modifier_file(lambda f: f['elements'].remove(T.element(f, pid)))
    shutil.rmtree(os.path.join(A.BIBLIO, 'Films', 'Le Grand Essai (2020)'))
    FAUX['notes'].clear()
    for champ, val, quoi in (('autorise', (False, 'plafond films atteint'), 'plafond commun'), ('espace', (False, 400.0, 500.0), 'garde d\'espace')):
        setattr(fq, champ, val)
        T.modifier_file(lambda f: T.ajouter(f, pid, 'p1', 'page'))
        T.passage(regl, 1, True, silence)
        x = T.element(T.lire_file(), pid)
        ok(x['etat'] == 'attente' and x['source'] == 'indexeur' and not os.path.exists(os.path.join(A.BIBLIO, 'Films', 'Le Grand Essai (2020)')),
           '%s : en attente, rien copié (%s)' % (quoi, x.get('erreur')))
        setattr(fq, champ, FauxQ.__dict__[champ])
    nr = len(FAUX['recherches'])
    T.passage(regl, 1, True, silence)
    x = T.element(T.lire_file(), pid)
    ok(x['etat'] == 'telecharge' and len(FAUX['recherches']) == nr, 'reprise sans nouvelle recherche (comparaison gardée)')
    # --- autre montage nettement meilleur (durée différente) : jamais pris d'office, jmorin choisit
    pm, g4 = '133257-000-A', '4' * 40
    cat = A.lire_json(A.DONNEES + '/catalogue.json', {})
    cat['programmes'][pm] = dict(cat['programmes'][pid], id=pm, titre='Le Long Montage', duree_s=13)
    A.ecrire_json(A.DONNEES + '/catalogue.json', cat)
    cache = A.lire_json(A.CONFIG + '/fiches-cache.json', {})
    cache[pm] = {'annee': 2020, 'lu_le': A.iso()}
    A.ecrire_json(A.CONFIG + '/fiches-cache.json', cache)
    FAUX['releases']['le long montage'] = [{'title': 'Le.Long.Montage.2020.MULTi.VFF.2160p.WEB.DV.EAC3.5.1.H265-FW', 'infoHash': g4, 'size': 9e9}]
    FAUX['prets'].add(g4)
    FAUX['sondes'][g4] = ffprobe(2160, [('eac3', '', 6)])
    T.modifier_file(lambda f: T.ajouter(f, pm, 'p1', 'page'))
    T.passage(regl, 1, True, silence)
    x = T.element(T.lire_file(), pm)
    ok(x['etat'] == 'choix' and x['autre_montage'][0]['hash'] == g4 and not os.path.exists(os.path.join(A.BIBLIO, 'Films', 'Le Long Montage (2020)')),
       'autre montage meilleur : en attente du choix de jmorin, rien pris (%s)' % x['etat'])
    ecrire = lambda nom, d: open(os.path.join(T.DEMANDES, nom), 'w').write(json.dumps(d))
    ecrire('o.json', {'action': 'prendre', 'id': pm, 'hash': g4, 'profil': 'p1'})
    T.passage(regl, 1, True, silence)
    x = T.element(T.lire_file(), pm)
    ok(x['etat'] == 'telecharge' and x['source'] == 'indexeur' and 'autre montage' in x['raison_source'],
       'autre montage pris après le choix, durée vérifiée sur celle du montage (%s %s)' % (x['etat'], x.get('erreur')))
    T.modifier_file(lambda f: T.ajouter(f, '133255-000-A', 'p1', 'page') and None)
    T.modifier_file(lambda f: T.element(f, '133255-000-A').update(etat='choix', source='arte', autre_montage=[{'hash': g4}]))
    ecrire('p.json', {'action': 'telecharger', 'id': '133255-000-A', 'profil': 'p1'})
    T.relever(True, silence)
    x = T.element(T.lire_file(), '133255-000-A')
    ok(x['etat'] == 'en-file' and x['source'] == 'arte' and x.get('choix_fait'), '« garder la version ARTE » depuis la page')
    T.modifier_file(lambda f: T.element(f, '133255-000-A').update(etat='telecharge'))
    # --- « Introuvables sur ARTE »
    FAUX['releases']['vieux documentaire'] = [
        {'title': 'Vieux.Documentaire.2010.MULTi.1080p.BluRay.AC3.5.1.x264-G', 'infoHash': c, 'size': 6e9},
        {'title': 'Vieux.Documentaire.2010.VOSTFR.720p.WEB', 'infoHash': '1' * 40, 'size': 1e9}]
    FAUX['sondes'][c] = ffprobe(1080, [('ac3', '', 6)])
    ecrire = lambda nom, d: open(os.path.join(T.DEMANDES, nom), 'w').write(json.dumps(d))
    ecrire('k.json', {'action': 'chercher', 'titre': 'Vieux Documentaire', 'annee': 2010, 'profil': 'p1'})
    ecrire('l.json', {'action': 'chercher', 'titre': 'x' * 300, 'profil': 'p1'})
    T.relever(True, silence)
    iid = T.id_introuvable('Vieux Documentaire', 2010)
    x = T.element(T.lire_file(), iid)
    ok(x and x['etat'] == 'a-chercher', 'demande « Introuvables » relevée (titre trop long refusé)')
    T.passage(regl, 1, True, silence)
    x = T.element(T.lire_file(), iid)
    ok(x['etat'] == 'trouve' and len(x['versions']) == 1 and x['versions'][0]['hash'] == c, 'introuvable : versions lues, à choisir (%s)' % x['etat'])
    intr = A.lire_json(T.INTROUVABLES, {})
    ok(intr['demandes'][0]['id'] == iid and intr['demandes'][0]['versions'][0]['qualite'], 'introuvables.json pour la page')
    ok(not os.path.exists(os.path.join(A.BIBLIO, 'Films', 'Vieux Documentaire (2010)')), 'rien pris sans le choix de jmorin')
    ecrire('m.json', {'action': 'prendre', 'id': iid, 'hash': c, 'profil': 'p1'})
    T.passage(regl, 1, True, silence)
    x = T.element(T.lire_file(), iid)
    ok(x['etat'] == 'telecharge' and os.path.exists(os.path.join(A.BIBLIO, x['chemin'])), 'introuvable pris après le choix (%s %s)' % (x['etat'], x.get('erreur')))
    T.modifier_file(lambda f: f.__setitem__('introuvables_nuit', dict(T.nuit_introuvables(), prises=2)))
    T.modifier_file(lambda f: T.element(f, iid).update(etat='en-file'))
    T.passage(regl, 1, True, silence)
    ok(T.element(T.lire_file(), iid)['etat'] == 'en-file', 'au plus 2 prises « Introuvables » par nuit')
    T.modifier_file(lambda f: T.element(f, iid).update(etat='telecharge'))
    ok(regl['introuvables']['auto'] is False, 'mode automatique des introuvables COUPÉ')
    # jamais d'écrasement : un introuvable du même nom qu'un fichier rangé est refusé
    ecrire('n.json', {'action': 'chercher', 'titre': 'Le Grand Essai', 'annee': 2020, 'profil': 'p1'})
    T.relever(True, silence)
    i2 = T.id_introuvable('Le Grand Essai', 2020)
    T.modifier_file(lambda f: T.element(f, i2).update(etat='en-file', choix_hash=a, versions=[{'hash': a, 'titre': 'x', 'taille': 0,
                                                                                                'qualite': 'q', 'duree_s': 12.0}]))
    T.modifier_file(lambda f: f.__setitem__('introuvables_nuit', dict(T.nuit_introuvables(), prises=0)))
    taille_avant = os.path.getsize(os.path.join(A.BIBLIO, 'Films', 'Le Grand Essai (2020)', 'Le Grand Essai (2020).mkv'))
    T.passage(regl, 1, True, silence)
    y = T.element(T.lire_file(), i2)
    ok(y['etat'] == 'refuse' and 'déjà' in y['erreur'] and os.path.getsize(os.path.join(A.BIBLIO, 'Films', 'Le Grand Essai (2020)',
       'Le Grand Essai (2020).mkv')) == taille_avant, 'jamais d\'écrasement d\'un fichier rangé (%s)' % y.get('erreur'))
    # --- rétention mixte : « aime » ou « Ma liste » gardés ; le reste proposé à la fin des droits, jamais supprimé
    g = A.lire_json(T.GOUTS, {})
    g.setdefault('p1', {}).setdefault('aime', []).append('133255-000-A')
    A.ecrire_json(T.GOUTS, g)
    os.makedirs(TMP + '/pile/config/demandes/data', exist_ok=True)
    json.dump({'p1': [{'type': 'arte', 'id': pid}]}, open(TMP + '/pile/config/demandes/data/ma-liste.json', 'w'))
    T.modifier_file(lambda f: [y.update(fin_droits='2020-01-01T00:00:00Z') for y in f['elements'] if y['etat'] == 'telecharge'])
    T.ecrire_etat_page(regl)
    ep_ = A.lire_json(T.ETAT_PAGE, {})
    cand = {c_['id'] for c_ in ep_['menage']['candidats']}
    ok(pid not in cand and '133255-000-A' not in cand and '127455-004-A' in cand, 'rétention mixte : gardés « aime » / « Ma liste » (%s)' % cand)
    ok(ep_['menage']['actif'] is False and os.path.exists(os.path.join(A.BIBLIO, 'Séries')), 'ménage proposé seulement : rien supprimé')


# ------------------------------------------------------------------------------------------------ 7. mode automatique
def test_auto():
    regl = A.reglages()
    ok(regl['auto']['actif'] is False, 'mode automatique COUPÉ par défaut')
    avant = len(T.lire_file()['elements'])
    ok(T.mode_auto(regl, silence) == 0 and len(T.lire_file()['elements']) == avant, 'coupé : rien mis en file')
    jour = ['lun', 'mar', 'mer', 'jeu', 'ven', 'sam', 'dim'][time.localtime().tm_wday]
    r = dict(regl, auto={'actif': True, 'jour': jour, 'n': 2, 'profil': 'p1'})
    n = T.mode_auto(r, silence)
    ok(n == 2, 'actif le bon jour : les 2 mieux classés mis en file (%d)' % n)
    ok(T.mode_auto(r, silence) == 0, 'une seule fois par semaine')
    autre = ['lun', 'mar', 'mer', 'jeu', 'ven', 'sam', 'dim'][(time.localtime().tm_wday + 1) % 7]
    T.modifier_file(lambda f: f['auto'].clear())
    ok(T.mode_auto(dict(r, auto=dict(r['auto'], jour=autre)), silence) == 0, 'pas le bon jour : rien')


# ------------------------------------------------------------------------------------------------ 8. retour arrière (simulation seulement)
def test_retour():
    r = subprocess.run([sys.executable, '-I', ARTE + '/arte-telecharger.py', '--retour'], capture_output=True, text=True, env=os.environ, timeout=60)
    ok(r.returncode == 0 and 'LAISSÉS EN PLACE' in r.stdout and 'simulation' in r.stdout, 'retour (simulation) : rien fait, documentaires gardés')
    ok(os.path.exists(A.CONFIG + '/file.json'), 'retour simulé : la file est toujours là')
    r = subprocess.run([sys.executable, '-I', ARTE + '/arte-catalogue.py', '--retour'], capture_output=True, text=True, env=os.environ, timeout=60)
    ok(r.returncode == 0 and os.path.exists(A.DONNEES + '/catalogue.json'), 'retour du catalogue (simulation) : rien fait')
    r = subprocess.run([sys.executable, '-I', ARTE + '/arte-telecharger.py'], capture_output=True, text=True, env=os.environ, timeout=60)
    ok(r.returncode == 2, 'sans argument : usage, code 2, rien fait')


if __name__ == '__main__':
    try:
        preparer_pile()
        for t in (test_pures, test_gardes, test_catalogue, test_formats, test_demandes, test_telechargement, test_marge_wd, test_mixte, test_auto,
                  test_retour):
            try:
                t()
            except Exception as e:                     # une série qui casse compte comme un échec, les suivantes tournent
                import traceback
                traceback.print_exc()
                ok(False, '%s : exception %s' % (t.__name__, e))
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print('=> %d vérifications, %d échec(s)' % (N, len(ECHECS)))
    sys.exit(1 if ECHECS else 0)
