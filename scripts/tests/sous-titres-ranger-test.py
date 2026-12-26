#!/usr/bin/env python3
"""Essais hors ligne de scripts/sous-titres-ranger.py (audit langues du 26/12/2026). Tout se passe dans un dossier temporaire :
fausses vidéos (fichiers vides), sous-titres écrits ici, journal temporaire. Aucune vraie médiathèque n'est touchée.
Sortie : « => N vérifications, M échec(s) » ; code 0 si tout est vert, 1 sinon."""
import importlib.util, json, os, shutil, subprocess, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.normpath(os.path.join(ICI, '..', 'sous-titres-ranger.py'))
TMP = tempfile.mkdtemp(prefix='st-ranger-test-')
os.environ['SOUS_TITRES_RANGER_JOURNAL'] = os.path.join(TMP, 'journal', 'journal.jsonl')
spec = importlib.util.spec_from_file_location('ranger', SCRIPT)
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)

FR = ''.join('%d\n00:00:%02d,000 --> 00:00:%02d,500\nJe ne sais pas si tu es là, mais nous sommes avec elle dans la maison de ton père.\n\n'
             % (i, i % 60, i % 60) for i in range(1, 60))
EN = ''.join('%d\n00:00:%02d,000 --> 00:00:%02d,500\nI do not know if you are there, but we have to be with her in the house of your father.\n\n'
             % (i, i % 60, i % 60) for i in range(1, 60))
N = E = 0


def ok(cond, quoi):
    global N, E
    N += 1
    if not cond:
        E += 1
        print('ÉCHEC : ' + quoi)


def ecrire(chemin, texte=''):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, 'w', encoding='utf-8') as f:
        f.write(texte)


def lancer(*a):
    return subprocess.run([sys.executable, '-I', SCRIPT] + list(a), capture_output=True, text=True,
                          env=dict(os.environ))


try:
    # 1. film : .hi.srt sans langue (français) ; .srt nu (anglais, non demandé) ; .fr.srt déjà conforme
    f = os.path.join(TMP, 'Films', 'Film (2001) {tmdb-1}')
    ecrire(f + '/Film (2001) {tmdb-1} [Bluray-1080p].mkv')
    ecrire(f + '/Film (2001) {tmdb-1} [Bluray-1080p].hi.srt', FR)
    ecrire(f + '/Film (2001) {tmdb-1} [Bluray-1080p].srt', EN)
    p, r = R.propositions(f)
    ok(len(p) == 1 and p[0]['vers'].endswith('[Bluray-1080p].fr.hi.srt') and p[0]['cas'] == 'sans-langue', 'hi.srt français -> .fr.hi.srt : %r' % p)
    p_en, _ = R.propositions(f, ('fr', 'en'))
    ok(any(x['vers'].endswith('[Bluray-1080p].en.srt') for x in p_en), 'anglais renommé seulement avec --langues fr,en')
    # 2. épisode : .1.hi.srt et .2.hi.srt français -> le n° reste un nom libre, pas de collision
    s = os.path.join(TMP, 'Séries', 'Serie', 'Season 01')
    ecrire(s + '/Serie - S01E01 - Pilote [WEBDL].mkv')
    ecrire(s + '/Serie - S01E02 - Suite [WEBDL].mkv')
    ecrire(s + '/Serie - S01E01 - Pilote [WEBDL].1.hi.srt', FR)
    ecrire(s + '/Serie - S01E01 - Pilote [WEBDL].2.hi.srt', FR)
    # 3. ancien nom de vidéo (remplacée), même SxxEyy
    ecrire(s + '/Serie - S01E02 - Suite [HDTV]-GRP.fr.srt', FR)
    # 4. langue mal écrite « .french. » ; et « .fr.srt » dont le texte est anglais : laissé
    ecrire(s + '/Serie - S01E02 - Suite [WEBDL].french.forced.srt', FR)
    ecrire(s + '/Serie - S01E01 - Pilote [WEBDL].fre.srt', EN)
    p, r = R.propositions(s)
    cibles = sorted(os.path.basename(x['vers']) for x in p)
    ok('Serie - S01E01 - Pilote [WEBDL].1.fr.hi.srt' in cibles and 'Serie - S01E01 - Pilote [WEBDL].2.fr.hi.srt' in cibles, 'n° gardés : %r' % cibles)
    ok('Serie - S01E02 - Suite [WEBDL].fr.srt' in cibles, 'ancien nom rattaché par SxxEyy : %r' % cibles)
    ok('Serie - S01E02 - Suite [WEBDL].fr.forced.srt' in cibles, '.french.forced -> .fr.forced : %r' % cibles)
    ok(any('texte en en' in x['raison'] for x in r), 'nom français mais texte anglais : laissé (%r)' % r)
    # 5. cible déjà présente : laissé, rien d'écrasé
    c = os.path.join(TMP, 'Films', 'Autre (1999)')
    ecrire(c + '/Autre (1999).mkv')
    ecrire(c + '/Autre (1999).hi.srt', FR)
    ecrire(c + '/Autre (1999).fr.hi.srt', FR)
    p, r = R.propositions(c)
    ok(not p and any('existe déjà' in x['raison'] for x in r), 'cible existante : laissé')
    # 6. dossier sans vidéo : rien
    ecrire(os.path.join(TMP, 'Films', 'Vide', 'x.hi.srt'), FR)
    p, r = R.propositions(os.path.join(TMP, 'Films', 'Vide'))
    ok(not p, 'dossier sans vidéo : rien proposé')
    # 7. simulation : rien ne bouge ; appliquer puis retour : état initial retrouvé
    avant = sorted(os.path.relpath(os.path.join(d, x), TMP) for d, _, fs in os.walk(TMP) for x in fs if 'journal' not in d)
    sim = lancer('--simuler', '--racine', os.path.join(TMP, 'Films'), '--racine', os.path.join(TMP, 'Séries'))
    apres_sim = sorted(os.path.relpath(os.path.join(d, x), TMP) for d, _, fs in os.walk(TMP) for x in fs if 'journal' not in d)
    ok(sim.returncode == 0 and avant == apres_sim and not os.path.exists(os.environ['SOUS_TITRES_RANGER_JOURNAL']), 'simulation sans effet')
    ok('=> 5 renommage(s)' in sim.stdout, 'simulation : 5 propositions (%s)' % sim.stdout.strip().splitlines()[-2:])
    ap = lancer('--appliquer', '--racine', os.path.join(TMP, 'Films'), '--racine', os.path.join(TMP, 'Séries'))
    ok(ap.returncode == 0 and os.path.exists(s + '/Serie - S01E02 - Suite [WEBDL].fr.srt'), 'appliquer renomme')
    j = [json.loads(l) for l in open(os.environ['SOUS_TITRES_RANGER_JOURNAL'], encoding='utf-8')]
    ok(len(j) == 5 and all(x.get('sha256') for x in j), 'journal : une ligne par renommage, avec empreinte')
    re_ = lancer('--retour')
    apres = sorted(os.path.relpath(os.path.join(d, x), TMP) for d, _, fs in os.walk(TMP) for x in fs if 'journal' not in d)
    ok(re_.returncode == 0 and apres == avant, 'retour : état initial retrouvé (%s)' % re_.stdout.strip())
    re2 = lancer('--retour')
    ok('0 renommage' in re2.stdout or 'rien' in re2.stdout, 'second retour : rien à défaire (%s)' % re2.stdout.strip())
    # 8. sans mode : usage, code 2, rien fait
    ok(lancer().returncode == 2, 'sans mode : code 2')
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print('=> %d vérifications, %d échec(s)' % (N, E))
sys.exit(1 if E else 0)
