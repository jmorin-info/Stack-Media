#!/usr/bin/env python3
"""Remplacements de langue (chantier remplacements-langue-20261222 ; accord de jmorin : « ok go pour les trois vagues de remplacement »).

But : remplacer les versions en VF seule (ou sans la langue voulue) relevées par l'audit du 22/12 (plan/AUDIT-LANGUES-20261222.md) par des
versions VF + VO EN CACHE chez le débrideur, conformes aux règles de langue de jmorin, à raison de 10 films et 1 ou 2 saisons par nuit.
  vague 1 : 113 films adultes (classe C) dont une VF + VO était vue en cache ;
  vague 2 : saisons adultes en VF seule (classe A) : d'abord les 5 confirmées en cache, puis les autres (sondées une à une) ;
  vague 3 : enfants et animés, UNIQUEMENT par des VF + VO (jamais retirer la VF), d'abord les titres sans VF ; Naruto, Dragon Ball Z et Pokémon
            sont laissés pour plus tard ; la vague 4 (films adultes sans version connue) reste à la file existante (file-remux.py).

Mécanismes réutilisés (rien de neuf côté prise) : recherche interactive Radarr / Sonarr (/release), classement et règles de langue de
qualite_lib (candidats, langue_ok, tier), contrôle du cache par le seul hash (qualite_lib.en_cache_alldebrid), prise de LA release choisie
(POST /release guid + indexeur, comme versions-prendre.py), import manuel si Radarr / Sonarr la jugent « pas une mise à niveau » (profil
« Local »), quota de prises et budget des indexeurs (ameliorer.quota_ok / grabs_h, qualite_lib.requetes_derniere_heure), verrou commun des
traitements de qualité (ameliorer.lock), pause de 25 s entre recherches, « garder mon choix » (choix_manuel), file Kodi par événement
(kodi-biblio-file : retrait ciblé de l'ancienne fiche, report de l'état vu et de la reprise ; ce script n'écrit JAMAIS vers la box).

Sécurité des fichiers (ordre strict) :
  1. AVANT toute prise : la version retenue est lue chez le débrideur (media-stream, ?hash=) et sondée par ffprobe : définition, durée, pistes
     audio RÉELLES (la langue annoncée par le nom ne suffit pas ; une piste sans étiquette est écoutée 30 s par le service vocal local, comme
     l'audit) ; refus si une langue voulue manque ;
  2. prise, puis import : l'ancienne version n'est retirée qu'à l'import de la nouvelle, par Radarr / Sonarr eux-mêmes, dans leur corbeille
     (/srv/media/library/.corbeille, qualite_lib.corbeille_jours() : 14 jours) ;
  3. APRÈS import : lien valide (cible présente sous /srv/media/debrid), ffprobe du fichier importé (mêmes contrôles), ancien fichier bien
     présent dans la corbeille ; en cas d'échec : retour automatique (nouvelle version à la corbeille, ancienne remise) ;
  4. deux échecs de vérification de suite = arrêt automatique (plus aucune nuit tant que --reprendre n'a pas été lancé).
Jamais de suppression définitive. Jamais de dégradation de la définition ou de la source (un 2160p ne devient pas un 1080p, un Remux ne devient
pas un WEB) : une version qui ne coûte qu'un cran est listée à part (état « a-part »), jamais prise automatiquement.

usage :
  remplacements-langue.py --preparer (--simuler | --appliquer)     plan des trois vagues depuis le TSV de l'audit (rien d'autre)
  remplacements-langue.py --simuler [--films N] [--saisons N] [--ids film:ID,serie:ID:S]
                          recherche, cache, lecture chez le débrideur (ffprobe) : version retenue et pourquoi ; aucune prise, rien n'est écrit
  remplacements-langue.py --appliquer [--nuit] [--films N] [--saisons N] [--ids ...]
                          un passage réel ; --nuit = minuterie (fenêtre 00:15-02:40 pour une nouvelle prise, fin au plus tard 03:00)
  remplacements-langue.py --etat                                   avancement par vague, nuits, titres écartés, arrêt éventuel
  remplacements-langue.py --retour film:ID | serie:ID:S | nuit:AAAAMMJJ [--appliquer]
                          lecture seule sans --appliquer ; sinon nouvelle version à la corbeille, ancienne remise depuis la corbeille
  remplacements-langue.py --reprendre                              lève l'arrêt automatique (après contrôle à la main)
Journal : config/qualite/remplacements-langue/ (journal.jsonl = un remplacement par ligne avec sa commande de restauration ; nuits/ ;
remplacements-langue.log). Lancer avec python3 -I."""
import csv, datetime, fcntl, glob, importlib.util, json, os, re, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

RACINE = '/srv/media-stack'
sys.path.insert(0, RACINE + '/scripts/qualite')
sys.dont_write_bytecode = True
import qualite_lib as Q          # noqa: E402
import ameliorer as A            # noqa: E402
import choix_manuel as CM        # noqa: E402
sys.path.insert(0, RACINE + '/scripts')
import langues_entendues as LE   # noqa: E402  (langue entendue par l'étape d'écoute : bazarr-etiquettes-20261223)
try:                                                             # ia-autour-20261225 : la décision est DITE (journal de nuit), jamais devinée
    sys.path.append('/srv/media-stack/scripts/intelligence'); import journal_ecrire as JE
except Exception:                                                # le journal ne doit jamais empêcher la tâche de tourner
    class JE:
        decision = staticmethod(lambda *a, **k: False)

_s = importlib.util.spec_from_file_location('versions_prendre', RACINE + '/scripts/versions-prendre.py')
V = importlib.util.module_from_spec(_s)
_s.loader.exec_module(V)         # prise(), file_item(), fichiers_actuels(), norm(), actifs() : mécanisme de « Choisir la version »

DONNEES = os.environ.get('RL_DONNEES', Q.DONNEES + '/remplacements-langue')
PLAN = DONNEES + '/plan.json'
ETAT = DONNEES + '/etat.json'
JOURNAL = DONNEES + '/journal.jsonl'
LOG = DONNEES + '/remplacements-langue.log'
NUITS = DONNEES + '/nuits'
TMP = DONNEES + '/tmp'                    # extraits audio (chemin réel de l'hôte : vu aussi par dockerd, contrairement à PrivateTmp)
TUILE = DONNEES + '/tuile.json'
TSV = RACINE + '/plan/AUDIT-LANGUES-20261222-complet.tsv'
# Verdicts de l'écoute renforcée du 23/12 (titres « à vérifier » de l'audit) : conforme -> sort des vagues ; non-conforme -> y entre ;
# a-verifier -> reste écarté. Prime sur A_VERIFIER / INCONNUS_* ci-dessous (produit par scripts/qualite/langues-suite-20261223/verdicts.py).
VERIFS = RACINE + '/plan/AUDIT-LANGUES-20261223-verifications.tsv'
FILE_REMUX = Q.DONNEES + '/file-remux.json'
BIBLIO_FILE = RACINE + '/config/demandes/data/biblio-file.jsonl'
CORBEILLE = {'movie': '/srv/media/library/.corbeille/radarr', 'tv': '/srv/media/library/.corbeille/sonarr'}
HOTE = (('/data/trident/films', '/srv/media/trident/Films'), ('/data/trident/series', '/srv/media/trident/Séries'),
        ('/data/library', '/srv/media/library'), ('/mnt/debrid', '/srv/media/debrid'))
STREAM = 'http://127.0.0.1:8481/stream'
VOIX = 'http://127.0.0.1:8181/v1/audio/transcriptions'
SCRIPT = 'python3 -I /srv/media-stack/scripts/qualite/remplacements-langue.py'

FILMS_PAR_NUIT = 10
SAISONS_PAR_NUIT = 2
RECHERCHES_FILMS_MAX = 20                 # recherches de films par nuit (un titre sans version valable ne bloque pas la nuit)
RECHERCHES_SAISONS_MAX = 4
PLAFOND_REQ = 120                         # requêtes/h par indexeur privé : 30 de moins que le budget de fond (150) -> reste aux autres tâches
COUT_FILM, COUT_SAISON = 2, 6             # requêtes par indexeur (mesuré : 1 par recherche de film ; saison : marge)
PRISES_TOTAL_AVANT = 4                    # prises/h (Radarr + Sonarr) sur l'indexeur AVANT la nôtre : <= 4 (hors-cache coupe le RSS à 5)
MES_PRISES_H = 5
FENETRE_DEBUT, FENETRE_PRISE, FENETRE_FIN = (0, 15), (2, 40), (3, 0)
IMPORT_MAX_S = 45 * 60
RETENTE_J = 14                            # « aucune version valable » : nouvel examen après 14 jours
ECHECS_ARRET = 2
UID, GID = 985, 966
CUT = re.compile(r'\b(extended|unrated|director.?s|final cut|imax|theatrical|custom)\b', re.I)
W = {'fr': 'fre', 'en': 'eng', 'ja': 'jpn', 'de': 'ger', 'es': 'spa', 'it': 'ita', 'zh': 'chi', 'ko': 'kor', 'ru': 'rus', 'nl': 'dut', 'sv': 'swe',
     'da': 'dan', 'no': 'nor', 'nn': 'nor', 'pl': 'pol', 'pt': 'por', 'cs': 'cze', 'tr': 'tur', 'fi': 'fin', 'ar': 'ara', 'hi': 'hin', 'ro': 'rum'}

# Titres « à vérifier à la main » de l'audit (jamais remplacés ici) et exclusions explicites de jmorin
A_VERIFIER = {
    'serie:40:1': 'Stargate Origins S01 : piste allemande entendue (ni VO ni VF), à vérifier',
    'serie:89:1': 'Fragile S01 : production dite française, pistes anglaises (classe F)',
    'film:522': 'Bitcoin Big Bang : production dite française, piste anglaise (classe F)',
}
INCONNUS_FILMS = {35: 'Aladdin et le Roi des voleurs (1996)', 53: 'Fantasia (1940)', 531: 'Raymonda (1983)', 562: 'Le Septième Fils (2014)',
                  575: 'Whiplash (2014)', 612: "N'oublie jamais (2004)", 655: 'Lucy (2014)', 681: 'Exodus : Gods and Kings (2014)',
                  910: 'Crawl (2019)', 919: 'Oblivion (2013)', 931: 'Hacker (2015)', 977: 'Descendants (2015)', 981: 'La Belle au bois dormant (1959)',
                  985: 'Blanche-Neige et le chasseur (2012)'}
INCONNUES_SAISONS = {(58, 1): 'The OA S01', (65, 2): 'Fear the Walking Dead S02', (91, 13): 'Naruto Shippuden S13'}   # saisons de langue inconnue (audit)
SERIES_EXCLUES = {23: "L'Attaque des Titans : copie sur disque en cours", 96: 'Naruto (VF) : plus tard (jmorin)', 91: 'Naruto Shippuden : plus tard (jmorin)',
                  75: 'Dragon Ball Z (VF) : plus tard (jmorin)', 32: 'Pokémon (VF) : plus tard (jmorin)', 7: 'Boruto : animé, plus tard'}
FILMS_EXCLUS = {1096: 'Tears of Steel : fichier de test, aucune VF existante'}
SANS_VF = {'film:881', 'film:144', 'film:803', 'film:1027', 'film:62', 'film:390', 'serie:36:1'}   # 8 titres enfants sans VF (§ 3 de l'audit) ; Tears of Steel exclu

SIMULER = True


def L(m):
    ligne = time.strftime('%Y-%m-%d %H:%M:%S ') + m
    print(ligne, flush=True)
    if not SIMULER:
        os.makedirs(DONNEES, exist_ok=True)
        with open(LOG, 'a') as f:
            f.write(ligne + '\n')


def lire_json(p, defaut):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def ecrire_json(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def vers_hote(p):
    for c, h in HOTE:
        if p == c or p.startswith(c + '/'):
            return h + p[len(c):]
    return p


def vers_conteneur(p):
    for c, h in HOTE:
        if p == h or p.startswith(h + '/'):
            return c + p[len(h):]
    return p


# ------------------------------------------------------------------------------------------------ règles (fonctions pures, testées hors ligne)
RES = (480, 720, 1080, 2160)


def classe_res(r):
    r = int(r or 0)
    return 2160 if r >= 1800 else 1080 if r >= 1000 else 720 if r >= 700 else 480 if r > 0 else 0


def rang_source(qnom):
    """Source d'une qualité Radarr / Sonarr : Remux 5 > Bluray (encodage) 4 > WEB 3 > HDTV / DVD 2 > SDTV 1 > inconnue 0."""
    q = (qnom or '').lower()
    if 'remux' in q:
        return 5
    if q.startswith('bluray'):
        return 4
    if q.startswith('web'):
        return 3
    if q.startswith('hdtv') or q.startswith('dvd'):
        return 2
    if q.startswith('sdtv'):
        return 1
    return 0


def crans_perdus(res_av, src_av, tier_av, res_ap, src_ap, tier_ap):
    """(crans de définition perdus, crans de source perdus, image moins bonne à définition et source égales). Source inconnue avant : aucun cran."""
    ra, rb = classe_res(res_av), classe_res(res_ap)
    dr = (RES.index(ra) - RES.index(rb)) if ra in RES and rb in RES and rb < ra else 0
    ds = (src_av - src_ap) if src_av and src_ap < src_av else 0
    dt = dr == 0 and ds == 0 and tier_ap < tier_av
    return dr, ds, dt


def verdict_qualite(dr, ds, dt):
    """'ok' : rien de perdu ; 'un-cran' : un seul cran perdu (définition OU source OU image) -> liste à part ; 'non' : plus d'un cran."""
    n = dr + ds + (1 if dt else 0)
    return 'ok' if n == 0 else 'un-cran' if n == 1 else 'non'


def langues_voulues(objet):
    """Langues que la nouvelle version DOIT avoir (pistes réelles) : VF toujours (jamais retirée, enfants compris) + VO ; animé japonais : japonais."""
    orig = Q.code_langue((objet.get('originalLanguage') or {}).get('name'))
    if not orig or orig in ('fre', 'und', 'unk'):
        return None                       # production française ou langue d'origine inconnue : hors de ce chantier
    return {'fre', orig}


def langues_release(r):
    """Langues EXPLICITES annoncées par Radarr / Sonarr pour la release (« Unknown » / « Original » ne comptent pas)."""
    return Q.langues_candidat(r)[0]


def verifications():
    """cle -> ligne du fichier de verdicts (VERIFS) ; {} s'il est absent."""
    try:
        with open(VERIFS, encoding='utf-8') as f:
            return {x['cle']: x for x in csv.DictReader(f, delimiter='\t')}
    except OSError:
        return {}


def exclusion(cle, titre='', d_choix=None, verifs=None):
    """Raison d'écarter un titre (None si rien) : « garder mon choix », exclusions de jmorin, titres à vérifier à la main
    (sauf verdict de l'écoute du 23/12 : « conforme » écarte avec ce motif, « non-conforme » lève le « à vérifier »)."""
    d_choix = CM.lire() if d_choix is None else d_choix
    verifs = verifications() if verifs is None else verifs
    p = cle.split(':')
    v = verifs.get(cle)
    if v and v['verdict'] == 'conforme':
        return 'conforme', 'écoute du 23/12 : ' + v['motif']
    if v and v['verdict'] == 'a-verifier':
        return 'a-verifier', 'écoute du 23/12 : ' + v['motif']
    verifie = bool(v and v['verdict'] == 'non-conforme')
    if cle in A_VERIFIER and not verifie:
        return 'a-verifier', A_VERIFIER[cle]
    if p[0] == 'film':
        i = int(p[1])
        if CM.film_protege(i, d_choix):
            return 'garde', '« garder mon choix » : version choisie à la main'
        if i in INCONNUS_FILMS and not verifie:
            return 'a-verifier', 'langue inconnue (aucune parole dans les extraits de l\'audit)'
        if i in FILMS_EXCLUS:
            return 'exclu', FILMS_EXCLUS[i]
    else:
        sid, s = int(p[1]), int(p[2])
        if sid in SERIES_EXCLUES:
            return 'exclu', SERIES_EXCLUES[sid]
        if (sid, s) in INCONNUES_SAISONS and not verifie:
            return 'a-verifier', 'saison de langue inconnue (aucune parole dans les extraits de l\'audit)'
        if CM.saison_protegee(sid, s, d_choix):
            return 'garde', '« garder mon choix » : saison ou épisode choisi à la main'
    if p[0] == 'serie' and re.search(r'\b(naruto|dragon ball z|pok[eé]mon)\b', titre, re.I):
        return 'exclu', 'Naruto, Dragon Ball Z et Pokémon en VF : plus tard (jmorin)'
    return None


def dans_fenetre(t=None, prise=True):
    """Vrai si une nouvelle prise (prise=True) ou un suivi (prise=False) est permis à l'heure t (fenêtre de nuit)."""
    t = t or datetime.datetime.now()
    hm = (t.hour, t.minute)
    return FENETRE_DEBUT <= hm < (FENETRE_PRISE if prise else FENETRE_FIN)


def choisir(objet, etat_av, cands, voulues, actuel_cut=False):
    """Classe les candidats déjà triés du meilleur au moins bon. -> (valables, a_part, ecartes)
    etat_av : {'res', 'src', 'tier'} de la version actuelle ; cands : [{'rel','tier',...}] ; voulues : langues obligatoires."""
    valables, a_part, ecartes = [], [], []
    for c in cands:
        r = c['rel']
        t = r['title']
        langs = langues_release(r)
        if not voulues <= langs:
            ecartes.append((t, 'langues annoncées %s (il faut %s)' % ('+'.join(sorted(langs)) or '?', '+'.join(sorted(voulues))))); continue
        if CUT.search(t) and not actuel_cut:
            ecartes.append((t, 'autre montage (Extended, Director\'s, Custom…) : durée et reprises changeraient')); continue
        q = r['quality']['quality']
        dr, ds, dt = crans_perdus(etat_av['res'], etat_av['src'], etat_av['tier'], q.get('resolution', 0), rang_source(q['name']), c['tier'])
        v = verdict_qualite(dr, ds, dt)
        c = dict(c, crans=(dr, ds, dt))
        if v == 'ok':
            valables.append(c)
        elif v == 'un-cran':
            a_part.append(c)
        else:
            ecartes.append((t, 'perte de plus d\'un cran (définition %d, source %d)' % (dr, ds)))
    return valables, a_part, ecartes


def libelle_crans(c):
    dr, ds, dt = c['crans']
    return 'perd un cran de définition' if dr else 'perd un cran de source' if ds else 'image moins bonne (DV / HDR) à définition égale'


DUREE_TOL = 0.08                          # écart admis à une durée de référence (25 / 23,976 i/s = 4 %, génériques)
DUREE_TOL_OFF_S = 120                     # durée officielle (TMDb / TVDB) arrondie à la minute et souvent approximative : au moins 2 min


def controle_duree(duree, ancienne=0, officielle=0):
    """Durée de la nouvelle version comparée à DEUX références : l'ancien fichier du MÊME épisode (ou du film) et la durée officielle
    (TMDb / TVDB vue par Radarr / Sonarr). -> (ok, remarque). Admise si elle colle à l'une des deux : l'ancien fichier peut être lui-même
    faux (constat du 23/12 : l'ancienne « The Innocent » S01 était en réalité « The Innocents » 2018 ; la nouvelle collait aux durées officielles).
    Références de moins de 20 min ignorées (épisodes courts : écart relatif trop instable). Aucune référence : admise."""
    anc = ancienne if (ancienne or 0) >= 1200 else 0
    off = officielle if (officielle or 0) >= 1200 else 0
    if not duree or not (anc or off):
        return True, ''
    colle_anc = bool(anc) and abs(duree - anc) / anc <= DUREE_TOL
    colle_off = bool(off) and abs(duree - off) <= max(DUREE_TOL * off, DUREE_TOL_OFF_S)
    if colle_anc:
        return True, ''
    if colle_off:
        return True, ('ancien fichier hors durée officielle (%d min pour %d) : autre contenu ou autre montage, nouvelle version conforme'
                      % (anc // 60, off // 60)) if anc else ''
    ref = ['%d min (ancien fichier)' % (anc // 60)] if anc else []
    ref += ['%d min (officielle)' % (off // 60)] if off else []
    return False, 'durée %d min au lieu de %s' % (duree // 60, ' ou '.join(ref))


def verifier_sonde(s, voulues, res_min, duree_ref=0, duree_off=0):
    """Contrôle d'une sonde ffprobe {'h','w','duree','langues'} -> liste des problèmes (vide = conforme).
    duree_ref : durée de l'ancien fichier du même épisode ou du film ; duree_off : durée officielle (s) ; voir controle_duree."""
    pb = []
    if not s or s.get('erreur'):
        return ['illisible (%s)' % ((s or {}).get('erreur') or 'aucune réponse')]
    res = Q.classe_resolution('%dx%d' % (s.get('w') or 0, s.get('h') or 0))     # la largeur compte (image 2,39:1)
    if res_min and res < classe_res(res_min):
        pb.append('définition %dp au lieu de %dp' % (res, classe_res(res_min)))
    manque = voulues - set(s.get('langues') or [])
    if manque:
        pb.append('piste(s) %s absente(s) (pistes réelles : %s)' % ('+'.join(sorted(manque)), '+'.join(sorted(s.get('langues') or [])) or 'aucune'))
    ok, remarque = controle_duree(s.get('duree') or 0, duree_ref, duree_off)
    if not ok:
        pb.append(remarque)
    elif remarque:
        s['remarque_duree'] = remarque
    return pb


# ------------------------------------------------------------------------------------------------ sondes (ffprobe, écoute)
def _docker(cmd, entree='', reseau=False, montages=(), delai=300):
    base = ['docker', 'run', '--rm', '-i', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--read-only', '--tmpfs', '/tmp:size=32m',
            '--user', '%d:%d' % (UID, GID), '--memory', '512m', '--cpus', '1', '--cpu-shares', '64', '--blkio-weight', '10']
    base += ['--dns', '1.1.1.1', '--dns', '1.0.0.1'] if reseau else ['--network', 'none']
    for m in montages:
        base += ['-v', m]
    return subprocess.run(base + ['--entrypoint', 'sh', Q.IMAGE_SONDE, '-c', cmd], input=entree, capture_output=True, text=True, timeout=delai)


MONTAGES_LOCAUX = ('/srv/media/library:/data/library:ro,rslave', '/srv/media/debrid:/mnt/debrid:ro,rslave',
                   '/srv/media/trident/Films:/data/trident/films:ro', '/srv/media/trident/Séries:/data/trident/series:ro')
FFPROBE = 'ffprobe -v error -show_entries stream=index,codec_type,codec_name,width,height,channels:stream_tags=language,title:format=duration -of json "$U"'


def ecouter(source, idx_audio, duree, reseau):
    """Langue entendue sur 30 s de la piste audio n° idx_audio (méthode de l'audit : service vocal local, rien ne sort). None si inconnue."""
    os.makedirs(TMP, exist_ok=True)
    os.chown(TMP, UID, GID)
    nom = 'e%d-%d.wav' % (os.getpid(), idx_audio)
    for pos in (max(300, int(duree * 0.25)) if duree else 300, max(120, int(duree * 0.5)) if duree else 900):
        cmd = 'read -r U; timeout 150 ffmpeg -nostdin -v error -ss %d -i "$U" -map 0:a:%d -t 30 -ac 1 -ar 16000 -y /out/%s' % (pos, idx_audio, nom)
        try:
            _docker(cmd, source + '\n', reseau, (TMP + ':/out',) + (() if reseau else MONTAGES_LOCAUX), 200)
        except subprocess.TimeoutExpired:
            continue
        f = os.path.join(TMP, nom)
        if not os.path.exists(f) or os.path.getsize(f) < 100000:
            continue
        try:
            p = subprocess.run(['curl', '-s', '-m', '180', VOIX, '-F', 'file=@' + f, '-F', 'model=Systran/faster-whisper-small',
                                '-F', 'response_format=verbose_json'], capture_output=True, text=True, timeout=200)
            d = json.loads(p.stdout)
        except (ValueError, subprocess.TimeoutExpired):
            d = {}
        finally:
            try:
                os.unlink(f)
            except OSError:
                pass
        if d.get('language') and len((d.get('text') or '').strip()) >= 15:
            return W.get(d['language'], d['language'])
    return None


def deja_entendue(source, k, reseau, etat=None):
    """Langue de la piste k d'un fichier LOCAL déjà écoutée par l'étape d'écoute (confiance haute, fichier inchangé) ; None sinon
    (bazarr-etiquettes-20261223 : seule la lecture du fichier d'état est ajoutée ; sans réponse, l'écoute de ce script a lieu comme avant)."""
    if reseau:
        return None
    taille = None
    for c, h in HOTE:
        if source == c or source.startswith(c + '/'):
            try:
                taille = os.path.getsize(h + source[len(c):])
            except OSError:
                return None
    if taille is None:
        return None
    lg = LE.pistes_hautes(LE.charger() if etat is None else etat, source, taille).get(k)
    return W.get(lg, lg) if lg else None


def sonder(source, reseau):
    """source : URL débridée (reseau=True) ou chemin vu des conteneurs (/data/..., reseau=False). -> {'h','w','duree','langues','pistes','ecoute'}"""
    try:
        p = _docker('read -r U; ' + FFPROBE, source + '\n', reseau, () if reseau else MONTAGES_LOCAUX, 240)
        d = json.loads(p.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        return {'erreur': 'ffprobe sans réponse'}
    flux = d.get('streams') or []
    v = next((x for x in flux if x.get('codec_type') == 'video' and (x.get('height') or 0) > 0), {})
    duree = int(float((d.get('format') or {}).get('duration') or 0))
    out = {'h': v.get('height') or 0, 'w': v.get('width') or 0, 'duree': duree, 'pistes': [], 'ecoute': {}}
    langs = set()
    k = -1
    for x in flux:
        if x.get('codec_type') != 'audio':
            continue
        k += 1
        tags = {a.lower(): b for a, b in (x.get('tags') or {}).items()}
        titre = (tags.get('title') or '').lower()
        lg = Q.norm_langue(tags.get('language'))
        out['pistes'].append({'n': k, 'langue': lg, 'titre': tags.get('title') or '', 'codec': x.get('codec_name'), 'canaux': x.get('channels')})
        if 'comment' in titre or 'audiodesc' in titre or 'description' in titre:
            continue
        if lg in ('und', 'unk', 'mul', 'mis', 'zxx', ''):
            e = deja_entendue(source, k, reseau)
            e = e or ecouter(source, k, duree, reseau)
            out['ecoute'][k] = e
            lg = e or 'und'
        langs.add(lg)
    out['langues'] = sorted(langs)
    if not flux:
        out['erreur'] = 'aucun flux lisible'
    return out


def lire_chez_debrideur(genre, tmdb, h, s=0, e=0):
    """URL de lecture de CETTE release par media-stream (?hash=, cache vérifié). -> (url, fichier, taille) ; exception si indisponible."""
    tok = next(l.split('=', 1)[1].strip() for l in open(RACINE + '/secrets/stream.env') if l.startswith('STREAM_API_TOKEN='))
    q = {'type': 'movie' if genre == 'movie' else 'episode', 'tmdb': tmdb, 'hash': h, 'kind': 'film' if genre == 'movie' else 'episode'}
    if genre != 'movie':
        q.update(s=s, e=e or 1)
    req = urllib.request.Request(STREAM + '?' + urllib.parse.urlencode(q), headers={'Authorization': 'Bearer ' + tok})
    with urllib.request.urlopen(req, timeout=240) as r:
        d = json.load(r)
    return d['url'], d.get('fichier', ''), d.get('taille', 0)


# ------------------------------------------------------------------------------------------------ plan, état, journal
def preparer(appliquer):
    lignes = list(csv.DictReader(open(TSV, encoding='utf-8'), delimiter='\t'))
    verifs = verifications()
    deja = set()
    for x in lignes:
        m = re.search(r'S(\d+)$', x['titre'])
        deja.add('film:%s' % x['id_arr'] if x['type'] == 'film' else 'serie:%s:%d' % (x['id_arr'], int(m.group(1))) if m else '')
    # titres de langue inconnue confirmés non conformes par l'écoute du 23/12 : ajoutés au plan comme les lignes de l'audit
    lignes += [dict(v, verif='1') for c, v in verifs.items() if v['verdict'] == 'non-conforme' and c not in deja]
    plan = []
    for x in lignes:
        enf, cl, ty = x['enfants'] == '1', x['classe'], x['type']
        if cl in ('E', 'F', 'G'):
            continue                                     # sous-titres seulement, ou à vérifier à la main (F)
        if ty == 'film':
            cle = 'film:%s' % x['id_arr']
        else:
            m = re.search(r'S(\d+)$', x['titre'])
            if not m:
                continue
            cle = 'serie:%s:%d' % (x['id_arr'], int(m.group(1)))
        if not enf and cl == 'C':
            vague = 1 if x['cache_conforme'] == 'oui' or x.get('verif') else 4     # VF seule confirmée le 23/12 : vague 1 (cache sondé à l'examen)
        elif not enf and cl == 'A':
            vague = 2
        else:
            vague = 3
        if vague == 4:
            continue                                     # vague 4 : reste à la file existante (file-remux.py)
        conf = 0 if x['cache_conforme'] == 'oui' else 1 if x['cache_conforme'] in ('incertain', '?') else 2
        plan.append({'cle': cle, 'vague': vague, 'type': ty, 'titre': x['titre'], 'enfants': enf, 'classe': cl, 'cache_audit': x['cache_conforme'],
                     'cache_detail': x['cache_detail'][:160], 'taille_go': float(x['taille_go'] or 0), 'qualite': x['qualite'], 'pistes': x['pistes_audio'],
                     # saisons : les packs confirmés en cache passent d'abord (vague 2, puis Scooby-Doo S01 sans VF), puis les sondages
                     'ordre': ((0 if ty == 'saison' and conf == 0 and (vague == 2 or cle in SANS_VF) else vague), vague, 0 if cle in SANS_VF else 1, conf,
                               -float(x['taille_go'] or 0))})
    plan.sort(key=lambda p: p['ordre'])
    for i, p in enumerate(plan):
        p['rang'] = i
        del p['ordre']
    from collections import Counter
    c = Counter((p['vague'], p['type']) for p in plan)
    print('plan :', ', '.join('vague %d %s : %d' % (v, t, n) for (v, t), n in sorted(c.items())))
    ex = [(p['cle'], p['titre'], exclusion(p['cle'], p['titre'], {}, verifs)) for p in plan]
    for cle, t, e in ex:
        if e:
            print('  écarté %-14s %-45s %s : %s' % (cle, t[:45], e[0], e[1]))
    if appliquer:
        ecrire_json(PLAN, {'cree': time.strftime('%Y-%m-%d %H:%M:%S'), 'source': TSV, 'titres': plan})
        print('plan écrit :', PLAN, len(plan), 'titres')
    return plan


def charger_plan():
    p = lire_json(PLAN, None)
    if not p:
        sys.exit('plan absent : lancer --preparer --appliquer')
    return p['titres']


def charger_etat():
    return lire_json(ETAT, {'titres': {}, 'echecs_suite': 0, 'arret': None, 'nuits': {}})


def journal_ajouter(e):
    os.makedirs(DONNEES, exist_ok=True)
    with open(JOURNAL, 'a') as f:
        f.write(json.dumps(e, ensure_ascii=False) + '\n')


def journal():
    out = []
    try:
        for l in open(JOURNAL):
            try:
                out.append(json.loads(l))
            except ValueError:
                pass
    except OSError:
        pass
    return out


def file_remux_marquer(film_id, etat_nouveau, message):
    """La file de remplacements existante (file-remux.py) contient les films de la vague 1 : un film remplacé ici n'y est plus repris
    (état « langue-nuit »), et il y retourne en « attente » après un retour. Écrit sous le verrou commun (même verrou que file-remux.py)."""
    d = lire_json(FILE_REMUX, None)
    if not d:
        return
    for e in d.get('films', []):
        if e['id'] == film_id:
            if etat_nouveau == 'attente':
                e['etat'] = e.pop('etat_avant_langue', 'attente')
            else:
                e.setdefault('etat_avant_langue', e['etat'])
                e['etat'] = etat_nouveau
            e['message'] = message[:160]
    ecrire_json(FILE_REMUX, d)


def kodi_file(genre, tmdb, dossier, nouveaux, anciens):
    """Ligne pour la file Kodi par événement (kodi-biblio-file.py : retrait ciblé, scan du dossier, report de l'état vu). Rien vers la box ici."""
    ligne = {'t': int(time.time()), 'genre': genre, 'ev': 'RetourLangue', 'tmdb': tmdb, 'dossier': dossier, 'nouveaux': nouveaux, 'anciens': anciens, 'upgrade': True}
    neuf = not os.path.exists(BIBLIO_FILE)
    with open(BIBLIO_FILE, 'a', encoding='utf-8') as f:
        f.write(json.dumps(ligne, ensure_ascii=False) + '\n')
    if neuf:
        os.chown(BIBLIO_FILE, UID, GID)


def dans_corbeille(genre, nom, depuis=0):
    """Chemin de l'ancien fichier dans la corbeille Radarr / Sonarr (nom de fichier identique, le plus récent), ou None."""
    trouve = []
    racine, ext = os.path.splitext(nom)
    variante = re.compile(re.escape(racine) + r'(_\d+)?' + re.escape(ext) + '$')    # Radarr / Sonarr ajoutent « _2 » si le nom existe déjà
    for dp, _, fn in os.walk(CORBEILLE[genre]):
        if '/retours-langue' in dp:
            continue
        for x in fn:
            if x == nom or variante.match(x):
                p = os.path.join(dp, x)
                try:
                    trouve.append((os.lstat(p).st_mtime, p))
                except OSError:
                    pass
    trouve = [t for t in trouve if t[0] >= depuis - 300] or trouve
    return max(trouve)[1] if trouve else None


def lien_valide(chemin_conteneur):
    """Le fichier importé existe ; si c'est un lien (débrideur), sa cible existe vue de l'hôte."""
    h = vers_hote(chemin_conteneur)
    try:
        if os.path.islink(h):
            c = os.readlink(h)
            c = vers_hote(c) if os.path.isabs(c) else os.path.join(os.path.dirname(h), c)
            return os.path.exists(c), c
        return os.path.exists(h), h
    except OSError:
        return False, h


# ------------------------------------------------------------------------------------------------ conditions de passage
class Arret(Exception):
    pass


def conditions(radarr, sonarr, cout, prise=True, nuit=False):
    """None si l'on peut chercher / prendre maintenant, sinon la raison (on attend ou on s'arrête)."""
    if nuit and not dans_fenetre(prise=prise):
        return 'hors fenêtre de nuit'
    for u in ('media-qualite-audit.service', 'media-greys-saisons.service', 'media-slice-nuit.service'):
        if subprocess.run(['systemctl', 'is-active', '--quiet', u]).returncode == 0:
            return u + ' en cours'
    if A.tickets_actifs():
        return 'une demande « meilleure qualité » de jmorin est en cours (elle passe d\'abord)'
    try:
        if any(t.get('action') == 'prendre' for t in V.actifs()):
            return 'un changement de version choisi à la main est en cours'
    except Exception:
        pass
    c = Q.requetes_derniere_heure()
    if c is None:
        return 'base Prowlarr illisible'
    pire = max(c.values() or [0])
    if pire + cout > PLAFOND_REQ:
        return 'budget des indexeurs (%d+%d > %d req/h ; %s)' % (pire, cout, PLAFOND_REQ, ', '.join('%s %d' % kv for kv in sorted(c.items())))
    try:
        if len(radarr('GET', '/queue?pageSize=50')['records']) + len(sonarr('GET', '/queue?pageSize=50')['records']) > 6:
            return 'files Radarr / Sonarr chargées'
    except Exception:
        return 'Radarr / Sonarr injoignables'
    return None


def budget_simulation(cout):
    """La simulation fait de vraies recherches : elle respecte le même plafond de requêtes que la nuit."""
    c = Q.requetes_derniere_heure() or {}
    pire = max(c.values() or [0])
    return 'budget des indexeurs (%d+%d > %d req/h)' % (pire, cout, PLAFOND_REQ) if pire + cout > PLAFOND_REQ else None


PASSAGERES = ('budget', 'prise', 'files', 'en cours', 'demande', 'changement de version')


def prises_libres(radarr, sonarr, mes_prises):
    """Avant une recherche (pour ne pas la gaspiller) : chaque indexeur privé doit pouvoir encore accepter une prise."""
    for idx in A.INDEXEURS_PRIVES:
        ok, raison = prises_ok(radarr, sonarr, idx, mes_prises)
        if not ok:
            return 'prises : ' + raison
    return None


def prises_ok(radarr, sonarr, indexeur, mes_prises):
    nom = (indexeur or '').split(' ')[0]
    try:
        g = sum(v for k, v in A.grabs_h(radarr, sonarr).items() if k.split(' ')[0] == nom)
    except Exception:
        return False, 'historique des prises illisible'
    mien = sum(1 for t, i in mes_prises if i == nom and time.time() - t < 3600)
    if g > PRISES_TOTAL_AVANT or mien >= MES_PRISES_H:
        return False, '%s : %d prise(s) dans l\'heure (dont %d de ce chantier)' % (nom, g, mien)
    return True, ''


class Verrou:
    """Verrou commun des traitements de qualité (ameliorer.py, file-remux.py, repli-*.py), pris le temps d'une recherche + prise."""
    def __init__(self):
        self.f = None

    def prendre(self, attente=600):
        os.makedirs(Q.DONNEES, exist_ok=True)
        fin = time.time() + attente
        while True:
            self.f = open(A.VERROU, 'w')
            try:
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except BlockingIOError:
                self.f.close()
                self.f = None
                if time.time() > fin:
                    return False
                time.sleep(20)

    def rendre(self):
        if self.f:
            fcntl.flock(self.f, fcntl.LOCK_UN)
            self.f.close()
            self.f = None


# ------------------------------------------------------------------------------------------------ examen d'un titre
def etat_film_actuel(db, film):
    e = Q.etat_film(db, film)
    if not e:
        return None
    mi = (film.get('movieFile') or {}).get('mediaInfo') or {}
    e['src'] = rang_source(e['qualite'])
    e['duree'] = Q.duree_s(mi.get('runTime'))
    return e


def examiner_film(radarr, db, p, mes_prises, sim):
    """-> dict(statut, message, ...) ; statut : pret | aucune | a-part | exclu | erreur | attente. Fait la recherche, le cache, la lecture chez le débrideur."""
    i = int(p['cle'].split(':')[1])
    film = radarr('GET', '/movie/%d' % i)
    ex = exclusion(p['cle'], film.get('title', ''))
    if ex:
        return {'statut': ex[0], 'message': ex[1]}
    if not re.match(r'^/data/(trident/films|library/movies)/', film.get('path', '')):
        return {'statut': 'exclu', 'message': 'hors de la bibliothèque'}
    voulues = langues_voulues(film)
    if not voulues:
        return {'statut': 'exclu', 'message': 'langue d\'origine française ou inconnue'}
    etat = etat_film_actuel(db, film)
    if not etat:
        return {'statut': 'exclu', 'message': 'aucun fichier actuellement (rien à remplacer)'}
    if voulues <= {l for l in etat['langues'] if l not in ('und', 'unk')}:
        return {'statut': 'deja', 'message': 'déjà VF + VO (%s)' % '+'.join(sorted(etat['langues']))}
    A.pause_recherche()
    rel = radarr('GET', '/release?movieId=%d' % i, delai=300)
    if not rel:
        return {'statut': 'attente', 'message': 'aucune réponse des indexeurs (nouvel essai)'}
    cands = Q.candidats(film, etat, rel)
    actuel_cut = bool(CUT.search((film.get('movieFile') or {}).get('relativePath') or ''))
    valables, a_part, ecartes = choisir(film, etat, cands, voulues, actuel_cut)
    tentes = {r[0] for r in db.execute('SELECT release FROM tentatives WHERE film_id=?', (i,))}
    avant = {'qualite': etat['qualite'], 'res': etat['res'], 'langues': sorted(etat['langues']), 'taille': etat['taille'], 'fichier_id': etat['fichier_id'],
             'chemin': etat['chemin'], 'tier': etat['tier'], 'duree': etat['duree'], 'officielle': (film.get('runtime') or 0) * 60}
    base = {'titre': film['title'], 'tmdb': film.get('tmdbId'), 'avant': avant, 'voulues': sorted(voulues), 'nb_releases': len(rel), 'ecartes': ecartes[:6]}
    essais, refus = 0, []
    for c in valables:
        r = c['rel']
        h = r['infoHash'].lower()
        if h in tentes:
            continue
        essais += 1
        if essais > 6:
            break
        cache = Q.en_cache_alldebrid(h)
        if not cache:
            refus.append((r['title'], 'pas en cache' if cache is False else 'cache indéterminé'))
            continue
        try:
            url, fichier, taille = lire_chez_debrideur('movie', film['tmdbId'], h)
        except Exception as ex:
            refus.append((r['title'], 'illisible chez le débrideur (%s)' % type(ex).__name__))
            continue
        s = sonder(url, True)
        pb = verifier_sonde(s, voulues, max(etat['res'], r['quality']['quality'].get('resolution', 0)), etat['duree'], avant['officielle'])
        if pb:
            refus.append((r['title'], 'lu chez le débrideur : ' + ' ; '.join(pb)))
            if not sim:
                db.execute('INSERT INTO tentatives VALUES (?,?,?,?)', (i, h, Q.horodatage(), 'langue-refus ' + pb[0][:60])); db.commit()
            continue
        q = r['quality']['quality']
        return dict(base, statut='pret', release=r, hash=h, sonde=s, fichier=fichier, taille=taille, refus=refus,
                    apres={'qualite': q['name'], 'res': q.get('resolution'), 'tier': c['tier'], 'langues': s['langues'], 'release': r['title'],
                           'indexeur': r['indexer'].split(' ')[0], 'taille': r.get('size')},
                    message='%s -> %s (%s, %.1f Go) : pistes réelles %s%s' % (
                        A.lib_film(etat), A.lib_q(q['name'], q.get('resolution'), c['dv']), r['indexer'].split(' ')[0], (r.get('size') or 0) / 1e9,
                        '+'.join(s['langues']), (' (écoute : %s)' % s['ecoute']) if s['ecoute'] else ''))
    if a_part:
        for c in a_part[:3]:
            r = c['rel']
            if Q.en_cache_alldebrid(r['infoHash'].lower()):
                q = r['quality']['quality']
                return dict(base, statut='a-part', refus=refus, message='seule version VF + VO en cache : %s (%s) : %s ; à décider par jmorin' % (
                    r['title'][:90], A.lib_q(q['name'], q.get('resolution'), c['dv']), libelle_crans(c)))
    if refus and any('indéterminé' in x[1] for x in refus):
        return dict(base, statut='attente', refus=refus, message='cache du débrideur indéterminé : nouvel essai')
    raison = ('; '.join('%s : %s' % (t[:60], m) for t, m in refus[:3]) if refus else
              ('aucune release VF + VO de qualité au moins égale' + (' (%d écartées : %s)' % (len(ecartes), ecartes[0][1]) if ecartes else '')))
    return dict(base, statut='aucune', refus=refus, message=raison)


def etat_saison_actuel(sonarr, s, num):
    eps = [e for e in sonarr('GET', '/episode?seriesId=%d' % s['id']) if e['seasonNumber'] == num]
    fic = {f['id']: f for f in sonarr('GET', '/episodefile?seriesId=%d' % s['id'])}
    fichiers, res, src, langs = [], [], [], set()
    for e in eps:
        f = fic.get(e.get('episodeFileId'))
        if not f:
            continue
        q = f['quality']['quality']
        mi = f.get('mediaInfo') or {}
        r = Q.classe_resolution(mi.get('resolution'), q['name']) or classe_res(q.get('resolution'))
        res.append(r); src.append(rang_source(q['name'])); langs |= Q.codes_fichier(mi.get('audioLanguages'))
        fichiers.append({'episode_id': e['id'], 'e': e['episodeNumber'], 'fichier_id': f['id'], 'chemin': f['path'], 'nom': os.path.basename(f['path']),
                         'taille': f.get('size') or 0, 'duree': Q.duree_s(mi.get('runTime')), 'qualite': q['name'],
                         'officielle': (e.get('runtime') or 0) * 60})
    if not fichiers:
        return None
    et = A.etat_saison(sonarr, s, num)
    return {'res': min(res), 'src': min(src), 'tier': et['min'], 'langues': langs, 'fichiers': fichiers, 'episodes': [e['id'] for e in eps],
            'libelle': et['libelle'], 'locales': et['locales'], 'min': et['min'], 'max': et['max'], 'manquants': et['manquants']}


def examiner_saison(sonarr, db, p, sim):
    _, sid, num = p['cle'].split(':')
    sid, num = int(sid), int(num)
    s = sonarr('GET', '/series/%d' % sid)
    ex = exclusion(p['cle'], s.get('title', ''))
    if ex:
        return {'statut': ex[0], 'message': ex[1]}
    if not re.match(r'^/data/(trident/series|library/tv)/', s.get('path', '')):
        return {'statut': 'exclu', 'message': 'hors de la bibliothèque'}
    voulues = langues_voulues(s)
    if not voulues:
        return {'statut': 'exclu', 'message': 'langue d\'origine française ou inconnue'}
    if A.est_anime_ja(s):
        voulues = {'jpn', 'fre'}
    et = etat_saison_actuel(sonarr, s, num)
    if not et:
        return {'statut': 'exclu', 'message': 'aucun épisode présent'}
    nb = len(et['episodes'])
    if s.get('seriesType') == 'anime' and nb * 5 > 60:
        return {'statut': 'exclu', 'message': 'animé de %d épisodes : recherche Sonarr trop coûteuse pour les indexeurs (≈ %d requêtes), plus tard' % (nb, nb * 5)}
    # optimisation-20261223 : budget des indexeurs au coût RÉEL de cette recherche de saison (qualite_lib.cout_recherche_sonarr : titres
    # alternatifs ; animé = une recherche par épisode), et non au forfait COUT_SAISON (6) seul : 25 séries sur 85 coûtent 7 à 16 requêtes,
    # un animé de 12 épisodes 75 à 325. Les recherches Sonarr encore en cours (réservations) comptent ; celle-ci est réservée jusqu'à sa
    # réponse. Budget insuffisant : même statut « attente » qu'une recherche sans réponse (nouvel essai au passage suivant). Rien d'autre ne change.
    cout_reel = Q.cout_recherche_sonarr(s, nb, num)
    c_req = Q.requetes_derniere_heure()
    reserve = sum(int(r.get('cout', 0)) for r in Q.reservations_actives())
    if c_req is None or max(c_req.values() or [0]) + reserve + cout_reel > PLAFOND_REQ:
        return {'statut': 'attente', 'message': 'budget des indexeurs : recherche de saison estimée à %d requêtes (%s + %d réservées, plafond %d/h), reportée'
                % (cout_reel, 'base Prowlarr illisible' if c_req is None else max(c_req.values() or [0]), reserve, PLAFOND_REQ)}
    rid = Q.reserver_requetes(cout_reel, 'remplacements-langue %s S%02d' % ((s.get('title') or '')[:40], num))
    A.pause_recherche()
    try:
        rel = sonarr('GET', '/release?seriesId=%d&seasonNumber=%d' % (sid, num), delai=600)
    except Exception as ex:
        return {'statut': 'attente', 'message': 'recherche en échec (%s)' % type(ex).__name__}   # réservation gardée : Sonarr peut poursuivre (elle expire seule)
    Q.liberer_requetes(rid)
    if not rel:
        return {'statut': 'attente', 'message': 'aucune réponse des indexeurs (nouvel essai)'}
    cands = A.candidats_serie(s, num, rel, et)
    valables, a_part, ecartes = choisir(s, et, cands, voulues)
    tentes = {r[0] for r in db.execute("SELECT release FROM tentatives WHERE film_id=? AND resultat LIKE 'serie%'", (-sid,))}
    # durée de référence : celle du MÊME épisode (le 1er présent, celui que l'on lit chez le débrideur) et sa durée officielle, jamais la
    # médiane de la saison (constat du 23/12 : The Rain S02E01 dure 38 min, la médiane 43 min, le bon pack était refusé)
    premier = min(et['fichiers'], key=lambda f: f['e'])
    duree_ref, duree_off = premier['duree'], premier.get('officielle', 0)
    avant = {'qualite': et['libelle'], 'res': et['res'], 'langues': sorted(et['langues']), 'fichiers': et['fichiers'], 'tier': et['tier']}
    base = {'titre': '%s S%02d' % (s['title'], num), 'tmdb': s.get('tmdbId'), 'avant': avant, 'voulues': sorted(voulues), 'nb_releases': len(rel),
            'ecartes': ecartes[:6], 'episodes': et['episodes'], 'n_fichiers': len(et['fichiers'])}
    essais, refus = 0, []
    for c in valables:
        r = c['rel']
        h = r['infoHash'].lower()
        if h in tentes:
            continue
        essais += 1
        if essais > 4:
            break
        cache = Q.en_cache_alldebrid(h)
        if not cache:
            refus.append((r['title'], 'pas en cache' if cache is False else 'cache indéterminé'))
            continue
        try:
            url, fichier, taille = lire_chez_debrideur('tv', s['tmdbId'], h, num, premier['e'])
        except Exception as ex:
            refus.append((r['title'], 'illisible chez le débrideur (%s)' % type(ex).__name__))
            continue
        so = sonder(url, True)
        pb = verifier_sonde(so, voulues, max(et['res'], r['quality']['quality'].get('resolution', 0)), duree_ref, duree_off)
        if pb:
            refus.append((r['title'], 'lu chez le débrideur : ' + ' ; '.join(pb)))
            continue
        q = r['quality']['quality']
        return dict(base, statut='pret', release=r, hash=h, sonde=so, fichier=fichier, taille=taille, refus=refus, duree_ref=duree_ref,
                    apres={'qualite': q['name'], 'res': q.get('resolution'), 'tier': c['tier'], 'langues': so['langues'], 'release': r['title'],
                           'indexeur': r['indexer'].split(' ')[0], 'taille': r.get('size')},
                    message='%s -> %s (%s, pack de %.1f Go) : pistes réelles du 1er épisode %s' % (
                        et['libelle'], A.lib_q(q['name'], q.get('resolution'), c['dv']), r['indexer'].split(' ')[0], (r.get('size') or 0) / 1e9, '+'.join(so['langues'])))
    if a_part:
        for c in a_part[:2]:
            r = c['rel']
            if Q.en_cache_alldebrid(r['infoHash'].lower()):
                q = r['quality']['quality']
                return dict(base, statut='a-part', refus=refus, message='seul pack VF + VO en cache : %s (%s) : %s ; à décider par jmorin' % (
                    r['title'][:90], A.lib_q(q['name'], q.get('resolution'), c['dv']), libelle_crans(c)))
    if refus and any('indéterminé' in x[1] for x in refus):
        return dict(base, statut='attente', refus=refus, message='cache du débrideur indéterminé : nouvel essai')
    raison = ('; '.join('%s : %s' % (t[:60], m) for t, m in refus[:3]) if refus else
              ('aucun pack VF + VO de qualité au moins égale' + (' (%d écartés : %s)' % (len(ecartes), ecartes[0][1]) if ecartes else '')))
    return dict(base, statut='aucune', refus=refus, message=raison)


# ------------------------------------------------------------------------------------------------ prise, import, vérification
def import_manuel(arr, genre, arr_id, h, r, episodes):
    """Import manuel (même commande que versions-prendre.py) en donnant la qualité et les langues DE LA RELEASE (le nom vu par
    Radarr / Sonarr est celui du débrideur, qui ne les porte pas toujours : V1-13)."""
    dl = h.upper()
    if genre == 'movie':
        items = arr('GET', '/manualimport?downloadId=%s&movieId=%d&filterExistingFiles=false' % (dl, arr_id), delai=200)
        vids = [x for x in items if x.get('path') and re.search(r'\.(mkv|mp4|m2ts|avi|ts)$', x['path'], re.I) and not re.search(r'sample|trailer', x['path'], re.I)]
        vids = sorted(vids, key=lambda x: -(x.get('size') or 0))[:1]
        files = [{'path': x['path'], 'movieId': arr_id, 'quality': r['quality'], 'languages': r.get('languages') or x.get('languages') or [],
                  'releaseGroup': x.get('releaseGroup') or '', 'downloadId': dl, 'indexerFlags': x.get('indexerFlags') or 0} for x in vids]
    else:
        items = arr('GET', '/manualimport?downloadId=%s&seriesId=%d&filterExistingFiles=false' % (dl, arr_id), delai=200)
        voulus = set(episodes)
        files = []
        for x in items:
            ids = [e['id'] for e in (x.get('episodes') or [])]
            if not ids or not set(ids) <= voulus or re.search(r'sample', x.get('path', ''), re.I):
                continue
            files.append({'path': x['path'], 'seriesId': arr_id, 'episodeIds': ids, 'quality': r['quality'], 'languages': r.get('languages') or x.get('languages') or [],
                          'releaseGroup': x.get('releaseGroup') or '', 'downloadId': dl, 'indexerFlags': x.get('indexerFlags') or 0,
                          'releaseType': x.get('releaseType') or 'singleEpisode'})
    if not files:
        return False, 'aucun fichier importable dans le téléchargement'
    arr('POST', '/command', {'name': 'ManualImport', 'importMode': 'auto', 'files': files})
    return True, '%d fichier(s) importé(s) à la main' % len(files)


def nouveaux_fichiers(arr, genre, arr_id, avant, episodes=None):
    if genre == 'movie':
        f = arr('GET', '/movie/%d' % arr_id)
        mf = f.get('movieFile') or {}
        return [mf] if f.get('hasFile') and mf.get('id') != avant['fichier_id'] else []
    anciens = {x['fichier_id'] for x in avant['fichiers']}
    fic = {x['id']: x for x in arr('GET', '/episodefile?seriesId=%d' % arr_id)}
    eps = [e for e in arr('GET', '/episode?seriesId=%d' % arr_id) if e['id'] in set(episodes or [])]
    return [fic[e['episodeFileId']] for e in eps if e.get('episodeFileId') in fic and e['episodeFileId'] not in anciens]


def attendre_import(arr, genre, arr_id, ex, nuit):
    """Suit la file jusqu'à l'import (import manuel si bloqué). -> (ok, message, nouveaux fichiers)."""
    h, r = ex['hash'], ex['release']
    debut, manuel, vu_file = time.time(), False, False
    attendu = 1 if genre == 'movie' else ex['n_fichiers']
    while True:
        nouveaux = nouveaux_fichiers(arr, genre, arr_id, ex['avant'], ex.get('episodes'))
        items = V.file_item(arr, {'hash': h, 'genre': genre})
        if nouveaux and (len(nouveaux) >= attendu or (not items and time.time() - debut > 300)):
            return True, 'importé (%d fichier(s))' % len(nouveaux), nouveaux
        if items:
            vu_file = True
            x = items[0]
            etat_dl = (x.get('trackedDownloadState') or '').lower()
            textes = ' '.join(m for s in x.get('statusMessages') or [] for m in s.get('messages') or []).lower()
            if (x.get('status') or '').lower() == 'failed' or 'not cached' in textes or 'not_cached' in textes:
                return False, 'téléchargement refusé (%s) : ancienne version intacte' % (textes[:100] or x.get('status')), []
            if etat_dl in ('importblocked', 'importpending', 'importfailed') or (x.get('trackedDownloadStatus') or '').lower() == 'warning':
                if not manuel and (etat_dl == 'importblocked' or 'upgrade' in textes or 'manual import' in textes or 'existing' in textes or time.time() - debut > 240):
                    ok, m = import_manuel(arr, genre, arr_id, h, r, ex.get('episodes') or [])
                    L('    %s' % m)
                    manuel = ok
        elif vu_file and not nouveaux and time.time() - debut > 600:
            return False, 'sorti de la file sans import : ancienne version intacte', []
        if time.time() - debut > IMPORT_MAX_S or (nuit and not dans_fenetre(prise=False)):
            return None, 'import pas terminé (%d min) : suivi au prochain passage ; ancienne version intacte tant qu\'il n\'y a pas d\'import' % ((time.time() - debut) // 60), nouveaux
        time.sleep(20)


def verifier_apres(genre, ex, nouveaux):
    """Contrôle APRÈS import : lien valide, ffprobe (pistes réelles), durée, ancienne version dans la corbeille. -> (problèmes, détail)."""
    pb, det, corb = [], [], []
    voulues = set(ex['voulues'])
    if genre == 'movie':
        f = nouveaux[0]
        ok, cible = lien_valide(f['path'])
        if not ok:
            pb.append('lien cassé (%s)' % os.path.basename(cible))
        else:
            s = sonder(f['path'], False)
            pb += verifier_sonde(s, voulues, ex['apres']['res'] or ex['avant']['res'], ex['avant']['duree'], ex['avant'].get('officielle', 0))
            det.append({'fichier': f['path'], 'langues': s.get('langues'), 'h': s.get('h'), 'duree': s.get('duree'), 'ecoute': s.get('ecoute'),
                        'remarque': s.get('remarque_duree', '')})
        c = dans_corbeille('movie', os.path.basename(ex['avant']['chemin']), ex.get('t_prise', 0))
        if not c:
            pb.append('ancienne version introuvable dans la corbeille')
        corb.append({'avant': ex['avant']['chemin'], 'corbeille': c})
    else:
        par_e = {x['e']: x for x in ex['avant']['fichiers']}
        for i, f in enumerate(sorted(nouveaux, key=lambda x: x['path'])):
            ok, cible = lien_valide(f['path'])
            if not ok:
                pb.append('lien cassé : %s' % os.path.basename(f['path']))
                continue
            if i < 2 or i == len(nouveaux) - 1:          # ffprobe : 2 premiers et dernier épisode (les autres : lien + mediaInfo)
                s = sonder(f['path'], False)
                m = re.search(r'S\d+E(\d+)', os.path.basename(f['path']), re.I)
                a = par_e.get(int(m.group(1)), {}) if m else {}
                p2 = verifier_sonde(s, voulues, ex['apres']['res'] or ex['avant']['res'], a.get('duree', 0), a.get('officielle', 0))
                pb += ['%s : %s' % (os.path.basename(f['path'])[:50], x) for x in p2]
                det.append({'fichier': f['path'], 'langues': s.get('langues'), 'h': s.get('h'), 'duree': s.get('duree'), 'remarque': s.get('remarque_duree', '')})
            else:
                lg = Q.codes_fichier((f.get('mediaInfo') or {}).get('audioLanguages'))
                if lg and not lg & {'und'} and not voulues <= lg:
                    pb.append('%s : pistes %s' % (os.path.basename(f['path'])[:50], '+'.join(sorted(lg))))
        remplaces = {x['fichier_id'] for x in ex['avant']['fichiers']} - {x['fichier_id'] for x in ex.get('restants', [])}
        for a in ex['avant']['fichiers']:
            if a['fichier_id'] in remplaces:
                c = dans_corbeille('tv', a['nom'], ex.get('t_prise', 0))
                corb.append({'avant': a['chemin'], 'corbeille': c, 'fichier_id': a['fichier_id']})
                if not c and not os.path.exists(vers_hote(a['chemin'])):
                    pb.append('ancien épisode introuvable : %s' % a['nom'][:50])
    return pb, det, corb


def prendre(radarr, sonarr, db, p, ex, mes_prises):
    """Prise de LA release examinée (sous le verrou commun). -> (ok, message)."""
    genre = 'movie' if p['type'] == 'film' else 'tv'
    arr = radarr if genre == 'movie' else sonarr
    arr_id = int(p['cle'].split(':')[1])
    r = ex['release']
    ok, raison = prises_ok(radarr, sonarr, r['indexer'], mes_prises)
    if not ok:
        return None, 'quota de prises : ' + raison
    titre_pn = '' if genre == 'movie' else p.get('titre', '')
    okc, raisonc = Q.plafond_autoriser('remplacements-langue', 'film' if genre == 'movie' else 'saison', r.get('size', 0), titre=titre_pn)   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
    if not okc:
        return None, raisonc
    t = {'genre': genre, 'arr_id': arr_id, 'guid': r['guid'], 'indexerId': r['indexerId'], 'hash': ex['hash'], 'release': r['title'],
         's': int(p['cle'].split(':')[2]) if genre == 'tv' else None, 'episode_ids': ex.get('episodes')}
    if genre == 'movie':
        db.execute('INSERT INTO tentatives VALUES (?,?,?,?)', (arr_id, ex['hash'], Q.horodatage(), 'langue-nuit'))
    else:
        db.execute('INSERT INTO tentatives VALUES (?,?,?,?)', (-arr_id, ex['hash'], Q.horodatage(), 'serie S%s langue-nuit' % t['s']))
    db.commit()
    ex['t_prise'] = time.time()
    try:
        okp, msg = V.prise(arr, t)
    except Exception as e:
        return False, 'prise en échec (%s) : ancienne version intacte' % type(e).__name__
    if not okp:
        return False, msg + ' : ancienne version intacte'
    mes_prises.append((time.time(), r['indexer'].split(' ')[0]))
    L('    prise envoyée : %s (%s)' % (r['title'][:90], r['indexer'].split(' ')[0]))
    Q.plafond_noter('remplacements-langue', 'film' if genre == 'movie' else 'saison', r.get('size', 0), titre_pn or p.get('titre', ''))   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
    return True, msg


def remplacer(radarr, sonarr, db, p, ex, nuit):
    """Suivi de l'import et vérification d'un titre déjà pris. -> ('fait'|'echec-verif'|'echec'|'suivi', message, entrée)."""
    genre = 'movie' if p['type'] == 'film' else 'tv'
    arr = radarr if genre == 'movie' else sonarr
    arr_id = int(p['cle'].split(':')[1])
    ok, msg, nouveaux = attendre_import(arr, genre, arr_id, ex, nuit)
    if ok is None:
        return 'suivi', msg, None
    if not ok:
        return 'echec', msg, None
    pb, det, corb = verifier_apres(genre, ex, nouveaux)
    nuit_id = ex['nuit']
    entree = {'cle': p['cle'], 'nuit': nuit_id, 'date': Q.horodatage(), 'titre': ex['titre'], 'vague': p['vague'], 'genre': genre, 'tmdb': ex.get('tmdb'),
              'avant': ex['avant'], 'apres': dict(ex['apres'], fichiers=[{'id': f['id'], 'chemin': f['path']} for f in nouveaux], hash=ex['hash']),
              'verification': det, 'corbeille': corb, 'retour': '%s --retour %s --appliquer' % (SCRIPT, p['cle']), 'statut': 'fait'}
    if pb:
        entree['statut'] = 'echec-verif'
        entree['problemes'] = pb
        journal_ajouter(entree)
        L('    VÉRIFICATION EN ÉCHEC : %s : retour automatique' % '; '.join(pb)[:200])
        try:
            retour_entree(entree, True)
        except Exception as e:
            L('    retour automatique en échec (%s) : à faire à la main : %s' % (type(e).__name__, entree['retour']))
        return 'echec-verif', 'vérification en échec : ' + '; '.join(pb)[:180], entree
    journal_ajouter(entree)
    if genre == 'movie':
        file_remux_marquer(arr_id, 'langue-nuit', 'remplacé (remplacements-langue %s) : %s' % (nuit_id, ex['message']))
    return 'fait', ex['message'], entree


# ------------------------------------------------------------------------------------------------ retour
def retour_entree(e, appliquer):
    genre = e['genre']
    arr = Q.Arr('radarr' if genre == 'movie' else 'sonarr')
    arr_id = int(e['cle'].split(':')[1])
    print('Retour de « %s » (%s, nuit %s) : %s -> %s' % (e['titre'], e['cle'], e['nuit'], e['avant'].get('qualite'), e['apres'].get('qualite')))
    a_remettre = [c for c in e['corbeille'] if c.get('corbeille') and os.path.exists(c['corbeille'])]
    for c in e['corbeille']:
        print('  ancienne version : %s <- %s' % (vers_hote(c['avant']), c.get('corbeille') if c.get('corbeille') and os.path.exists(c['corbeille']) else 'PAS DANS LA CORBEILLE'))
    actuels = {}
    if genre == 'movie':
        f = arr('GET', '/movie/%d' % arr_id)
        if f.get('hasFile'):
            actuels[f['movieFile']['id']] = f['movieFile']['path']
    else:
        actuels = {x['id']: x['path'] for x in arr('GET', '/episodefile?seriesId=%d' % arr_id)}
    nouv = [(x['id'], x['chemin']) for x in e['apres']['fichiers'] if x['id'] in actuels]
    for i, ch in nouv:
        print('  nouvelle version à la corbeille : %s' % ch)
    if not appliquer:
        print('  (lecture seule : ajouter --appliquer)')
        return False
    if not a_remettre:
        print('  rien à remettre (ancienne version absente de la corbeille) : retour annulé, rien n\'a été touché')
        return False
    lot = time.strftime('%Y%m%d-%H%M%S')
    for i, ch in nouv:
        h = vers_hote(ch)
        if os.path.islink(h):
            # lien vers le débrideur : déplacé tel quel dans la corbeille (jamais par l'API : un déplacement entre disques suivrait le lien
            # et recopierait tout le film depuis le débrideur) ; Radarr / Sonarr constatent son absence à la nouvelle analyse
            dest = os.path.join(CORBEILLE[genre], 'retours-langue', lot, os.path.relpath(h, os.path.dirname(os.path.dirname(h)) if genre == 'movie' else
                                                                                         os.path.dirname(os.path.dirname(os.path.dirname(h)))))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(h, dest)
            print('  lien de la nouvelle version rangé : %s' % dest)
        else:
            arr('DELETE', ('/moviefile/%d' if genre == 'movie' else '/episodefile/%d') % i)
    if nouv:
        arr('POST', '/command', {'name': 'RescanMovie', 'movieId': arr_id} if genre == 'movie' else {'name': 'RescanSeries', 'seriesId': arr_id})
        time.sleep(15)
    remis = []
    for c in a_remettre:
        dest = vers_hote(c['avant'])
        if os.path.exists(dest):
            print('  déjà en place : %s' % dest)
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        st = os.lstat(c['corbeille'])
        shutil.move(c['corbeille'], dest)
        try:
            os.lchown(dest, st.st_uid, st.st_gid)
        except OSError:
            pass
        remis.append(c['avant'])
        print('  remis : %s' % dest)
        # fichiers annexes partis avec l'ancien (sous-titres .srt, .nfo) : même nom de base, même dossier de corbeille
        base = os.path.splitext(os.path.basename(c['corbeille']))[0]
        base = re.sub(r'_\d+$', '', base)
        for x in sorted(os.listdir(os.path.dirname(c['corbeille']))):
            if x.startswith(base + '.') and not os.path.exists(os.path.join(os.path.dirname(dest), x)):
                shutil.move(os.path.join(os.path.dirname(c['corbeille']), x), os.path.join(os.path.dirname(dest), x))
                try:        # un déplacement entre deux disques recopie le fichier au nom de root : le rendre à media (constat du 23/12, The Innocent)
                    os.lchown(os.path.join(os.path.dirname(dest), x), UID, GID)
                except OSError:
                    pass
                print('  remis (annexe) : %s' % x)
    arr('POST', '/command', {'name': 'RescanMovie', 'movieId': arr_id} if genre == 'movie' else {'name': 'RescanSeries', 'seriesId': arr_id})
    if genre == 'movie':
        dossier = arr('GET', '/movie/%d' % arr_id)['path']
    else:
        dossier = arr('GET', '/series/%d' % arr_id)['path']
    try:
        kodi_file(genre, e.get('tmdb'), dossier, remis, [ch for _, ch in nouv])
    except OSError as ex:
        print('  file Kodi non écrite (%s) : la fiche suivra au rattrapage' % type(ex).__name__)
    if genre == 'movie':
        file_remux_marquer(arr_id, 'attente', 'retour du remplacement de langue (%s)' % time.strftime('%d/%m'))
    e2 = dict(e, statut='annule' if e['statut'] == 'fait' else e['statut'], retour_fait=Q.horodatage())
    journal_ajouter({'cle': e['cle'], 'nuit': e['nuit'], 'date': Q.horodatage(), 'statut': 'retour', 'de': e['date']})
    et = charger_etat()
    et['titres'].setdefault(e['cle'], {}).update(statut='retour', message='retour fait le %s : ancienne version remise' % time.strftime('%d/%m %H:%M'))
    ecrire_json(ETAT, et)
    print('  retour fait')
    return e2


def retour(cible, appliquer):
    j = journal()
    retours = {(x['cle'], x['de']) for x in j if x.get('statut') == 'retour'}
    faits = [x for x in j if x.get('statut') == 'fait' and (x['cle'], x['date']) not in retours]
    if cible.startswith('nuit:'):
        lot = [x for x in faits if x['nuit'] == cible[5:]]
    else:
        lot = [x for x in faits if x['cle'] == cible][-1:]
    if not lot:
        sys.exit('aucun remplacement actif pour %s' % cible)
    for e in lot:
        retour_entree(e, appliquer)


# ------------------------------------------------------------------------------------------------ passage (simulation ou nuit)
def compter_echec(etat, titre):
    """Une vérification de plus en échec ; vrai (et arrêt noté dans l'état) à la ECHECS_ARRET-ième de suite. Un succès remet le compte à 0."""
    etat['echecs_suite'] = etat.get('echecs_suite', 0) + 1
    if etat['echecs_suite'] >= ECHECS_ARRET:
        etat['arret'] = {'quand': Q.horodatage(), 'raison': '%d vérifications en échec de suite (dernier : %s)' % (etat['echecs_suite'], titre)}
        return True
    return False


def nuit_id():
    t = datetime.datetime.now()
    return (t - datetime.timedelta(hours=12)).strftime('%Y%m%d') if t.hour < 12 else t.strftime('%Y%m%d')


def a_traiter(plan, etat, genre_type, ids=None):
    out = []
    for p in plan:
        if p['type'] != genre_type:
            continue
        if ids is not None:
            if p['cle'] in ids:
                out.append(p)
            continue
        e = etat['titres'].get(p['cle'], {})
        st = e.get('statut', 'attente')
        # « suivi » (import pas fini à 03:00) n'est jamais repris automatiquement : une 2e prise pourrait doubler la 1re ; listé par --etat
        # « à vérifier » : réexaminé à chaque nuit (l'exclusion est relue : un verdict « non-conforme » le fait entrer, sans recherche sinon)
        if st in ('attente', 'a-verifier') or (st == 'aucune' and time.time() - e.get('quand', 0) > RETENTE_J * 86400):
            out.append(p)
    return out


def dire(p, ex, effet, raison, pourquoi, detail='', source='qualite/langue'):
    """ia-autour-20261225 : décision dite au journal de nuit (aussi appelée par son-animation.py). Ne lève jamais, ne change aucune règle."""
    g, i = p['cle'].split(':')[:2]
    JE.decision(source, effet, raison, pourquoi, '%s-%s' % (g, ex['tmdb']) if ex.get('tmdb') else '%s-%s%s' % (g, 'r' if g == 'film' else 's', i),
                titre=ex.get('titre') or p.get('titre'), saison=int(p['cle'].split(':')[2]) if g == 'serie' else None,
                go=round(((ex.get('apres') or {}).get('taille') or 0) / 1e9, 1) or None, detail=str(detail or ex.get('message') or ''))


def raison_prise(msg):
    """Motif d'une prise non faite (okp None : plafond ou quota). -> (raison, pourquoi)."""
    if 'plafond' in msg:
        return ('plafond_go' if ' Go' in msg else 'plafond'), 'la place ou le nombre prévus pour la nuit étaient atteints'
    return 'budget', 'le nombre de prises permises était atteint'


def passage(appliquer, nuit, n_films, n_saisons, ids):
    global SIMULER
    SIMULER = not appliquer
    plan = charger_plan()
    etat = charger_etat()
    if appliquer and etat.get('arret'):
        L('ARRÊT AUTOMATIQUE en place depuis %s (%s) : rien n\'est fait ; après contrôle : --reprendre' % (etat['arret']['quand'], etat['arret']['raison']))
        return 0
    if nuit and not dans_fenetre():
        L('hors fenêtre de nuit (%02d:%02d-%02d:%02d) : rien' % (FENETRE_DEBUT + FENETRE_PRISE))
        return 0
    radarr, sonarr = Q.Arr('radarr'), Q.Arr('sonarr')
    db = A.init_db()
    nid = nuit_id()
    bilan = {'nuit': nid, 'debut': Q.horodatage(), 'faits': [], 'a_part': [], 'aucune': [], 'echecs': [], 'ecartes': [], 'simulation': not appliquer}
    mes_prises, verrou = [], Verrou()
    pdebut = time.time()

    def un(p, examiner, nb_ok, compteur):
        cle = p['cle']
        genre = 'movie' if p['type'] == 'film' else 'tv'
        cout = COUT_FILM if genre == 'movie' else COUT_SAISON
        while True:
            raison = conditions(radarr, sonarr, cout, True, nuit) if appliquer else budget_simulation(cout)
            if not raison and appliquer:
                raison = prises_libres(radarr, sonarr, mes_prises)
            if not raison:
                break
            # la nuit, une limite passagère (budget, prises de l'heure, files, autre traitement) fait attendre, sans dépasser la fenêtre
            if not (nuit and dans_fenetre() and any(m in raison for m in PASSAGERES)):
                raise Arret(raison)
            L('  attente 5 min : %s' % raison)
            time.sleep(300)
        if appliquer and not verrou.prendre():
            raise Arret('verrou commun des traitements de qualité occupé depuis 10 min')
        try:
            ex = examiner(p)
            ex['nuit'] = nid
            compteur[0] += 1
            st = ex['statut']
            L('  %s %s : %s : %s' % (cle, ex.get('titre') or p['titre'], st, ex['message'][:220]))
            for t_, m_ in ex.get('refus', [])[:4]:
                L('      écartée : %s : %s' % (t_[:80], m_[:120]))
            rec = {'cle': cle, 'titre': ex.get('titre') or p['titre'], 'vague': p['vague'], 'message': ex['message'], 'statut': st}
            if not appliquer:
                if st == 'pret':
                    rec['release'] = ex['release']['title']
                    nb_ok[0] += 1
                    bilan['faits'].append(rec)
                else:
                    bilan[{'a-part': 'a_part', 'aucune': 'aucune'}.get(st, 'ecartes')].append(rec)
                return
            if st != 'pret':
                etat['titres'][cle] = {'statut': st, 'message': ex['message'][:300], 'quand': int(time.time())}
                bilan[{'a-part': 'a_part', 'aucune': 'aucune', 'attente': 'ecartes'}.get(st, 'ecartes')].append(rec)
                if st in ('a-part', 'aucune', 'attente'):              # exclu, déjà conforme : pas une décision de la nuit
                    dire(p, ex, 'laisse', *(('a_toi', 'la seule version trouvée faisait perdre quelque chose') if st == 'a-part' else
                                            ('budget', 'le nombre de recherches permises était atteint') if 'budget' in ex['message'] else
                                            ('echec', "la recherche n'a pas abouti") if st == 'attente' else
                                            ('pas_pret', "la bonne version n'était pas disponible tout de suite") if 'pas en cache' in ex['message'] else
                                            ('introuvable', "aucune version avec les bonnes langues n'a été trouvée")))
                ecrire_json(ETAT, etat)
                return
            okp, msgp = prendre(radarr, sonarr, db, p, ex, mes_prises)
        finally:
            verrou.rendre()
        if okp is None:
            rec.update(statut='attente', message=msgp)
            dire(p, ex, 'laisse', *raison_prise(msgp), msgp)
            bilan['ecartes'].append(rec)
            raise Arret(msgp)
        if not okp:
            etat['titres'][cle] = {'statut': 'echec', 'message': msgp[:300], 'quand': int(time.time())}
            rec.update(statut='echec', message=msgp)
            dire(p, ex, 'laisse', 'echec', "l'envoi n'a pas abouti", msgp)
            bilan['echecs'].append(rec)
            ecrire_json(ETAT, etat)
            return
        st, msg, entree = remplacer(radarr, sonarr, db, p, ex, nuit)
        L('    -> %s : %s' % (st, msg[:200]))
        dire(p, ex, *(('ameliore', 'langue', 'il manquait une langue') if st == 'fait' else ('demande', 'langue', 'il manquait une langue') if st == 'suivi' else
                      ('laisse', 'echec', "la nouvelle version n'est pas arrivée ou n'était pas conforme")), msg)
        rec.update(statut=st, message=msg)
        etat['titres'][cle] = {'statut': {'fait': 'fait', 'echec-verif': 'echec-verif', 'suivi': 'suivi', 'attente': 'attente'}.get(st, 'echec'),
                               'message': msg[:300], 'quand': int(time.time())}
        if st == 'fait':
            nb_ok[0] += 1
            etat['echecs_suite'] = 0
            rec['avant'], rec['apres'] = ex['avant'].get('qualite'), entree['apres']['qualite']
            bilan['faits'].append(rec)
        elif st == 'echec-verif':
            bilan['echecs'].append(rec)
            if compter_echec(etat, rec['titre']):
                ecrire_json(ETAT, etat)
                raise Arret('ARRÊT AUTOMATIQUE : ' + etat['arret']['raison'])
        elif st == 'attente':
            bilan['ecartes'].append(rec)
            ecrire_json(ETAT, etat)
            raise Arret(msg)
        else:
            bilan['echecs'].append(rec)
        ecrire_json(ETAT, etat)

    code = 0
    try:
        sid = None if not ids else {x for x in ids if x.startswith('serie:')}
        fid = None if not ids else {x for x in ids if x.startswith('film:')}
        ok_s, n_s = [0], [0]
        for p in a_traiter(plan, etat, 'saison', sid):
            if ok_s[0] >= n_saisons or n_s[0] >= RECHERCHES_SAISONS_MAX:
                break
            un(p, lambda q: examiner_saison(sonarr, db, q, not appliquer), ok_s, n_s)
        ok_f, n_f = [0], [0]
        for p in a_traiter(plan, etat, 'film', fid):
            if ok_f[0] >= n_films or n_f[0] >= RECHERCHES_FILMS_MAX:
                break
            un(p, lambda q: examiner_film(radarr, db, q, mes_prises, not appliquer), ok_f, n_f)
    except Arret as a:
        L('arrêt du passage : %s' % a)
        bilan['arret'] = str(a)
        code = 3 if 'AUTOMATIQUE' in str(a) else 0
    finally:
        verrou.rendre()
    bilan['fin'] = Q.horodatage()
    bilan['duree_min'] = int((time.time() - pdebut) // 60)
    resume(bilan, plan, etat, appliquer)
    return code


def avancement(plan, etat):
    faits = {x['cle'] for x in journal() if x.get('statut') == 'fait'} - {x['cle'] for x in journal() if x.get('statut') == 'retour'}
    out = {}
    for v in (1, 2, 3):
        tot = [p for p in plan if p['vague'] == v]
        out[v] = (sum(1 for p in tot if p['cle'] in faits), len(tot))
    return out


def resume(bilan, plan, etat, appliquer):
    av = avancement(plan, etat)
    lignes = ['%s : %d remplacé(s)%s' % ('Simulation' if not appliquer else 'Nuit du %s/%s' % (bilan['nuit'][6:], bilan['nuit'][4:6]),
                                         len(bilan['faits']), ' (prêts)' if not appliquer else '')]
    for r in bilan['faits']:
        lignes.append('• %s : %s' % (r['titre'], r['message'][:150]))
    if bilan['a_part']:
        lignes.append('À part (un cran de qualité perdu, à décider) : ' + ', '.join(r['titre'] for r in bilan['a_part']))
    if bilan['echecs']:
        lignes.append('Échecs : ' + ', '.join('%s (%s)' % (r['titre'], r['message'][:60]) for r in bilan['echecs']))
    if bilan['aucune']:
        lignes.append('Sans version valable : %d' % len(bilan['aucune']))
    if bilan.get('arret'):
        lignes.append('Arrêt : ' + bilan['arret'])
    lignes.append('Remplacements de langue : %d / %d (vague 1), saisons %d / %d, enfants %d / %d' % (av[1] + av[2] + av[3]))
    texte = '\n'.join(lignes)
    print('\n' + texte)
    if not appliquer:
        return
    os.makedirs(NUITS, exist_ok=True)
    nb = lire_json(NUITS + '/%s.json' % bilan['nuit'], {'passages': []})
    nb['passages'].append(bilan)
    ecrire_json(NUITS + '/%s.json' % bilan['nuit'], nb)
    script_retour_nuit(bilan['nuit'])
    etat = charger_etat()
    etat.setdefault('nuits', {})[bilan['nuit']] = {'faits': len(bilan['faits']), 'echecs': len(bilan['echecs']), 'a_part': len(bilan['a_part'])}
    ecrire_json(ETAT, etat)
    ecrire_tuile(plan, etat, bilan)
    if bilan['faits'] or bilan['echecs'] or bilan.get('arret', '').startswith('ARRÊT'):
        grave = bool(bilan['echecs']) or bilan.get('arret', '').startswith('ARRÊT')
        Q.ntfy('Remplacements de langue : nuit du %s/%s' % (bilan['nuit'][6:], bilan['nuit'][4:6]), texte[:1500], 4 if grave else 3, 'sparkles',
               categorie='probleme' if grave else 'meilleure')


def ecrire_tuile(plan, etat, bilan=None):
    av = avancement(plan, etat)
    d = {'maj': time.strftime('%d/%m %H:%M'), 'v1': '%d / %d' % av[1], 'v2': '%d / %d' % av[2], 'v3': '%d / %d' % av[3],
         'ligne': 'Remplacements de langue : %d / %d' % av[1], 'arret': (etat.get('arret') or {}).get('raison'),
         'derniere_nuit': bilan['nuit'] if bilan else None, 'derniere_nuit_faits': len(bilan['faits']) if bilan else None,
         'a_part': sum(1 for x in etat['titres'].values() if x.get('statut') == 'a-part'),
         'echecs': sum(1 for x in etat['titres'].values() if x.get('statut') in ('echec-verif', 'echec'))}
    ecrire_json(TUILE, d)
    os.chmod(TUILE, 0o644)


def script_retour_nuit(nid):
    """Script shell de retour d'une nuit : une ligne par titre (lecture seule par défaut)."""
    lot = [x for x in journal() if x.get('statut') == 'fait' and x['nuit'] == nid]
    f = NUITS + '/retour-%s.sh' % nid
    with open(f, 'w') as h:
        h.write('#!/bin/bash\n# Retour des remplacements de langue de la nuit %s : --simuler (défaut, lecture seule) | --appliquer\n' % nid)
        h.write('set -euo pipefail\nMODE=${1:---simuler}\n[[ $MODE == --appliquer ]] && A=--appliquer || A=\n')
        for x in lot:
            h.write('# %s : %s -> %s\n%s --retour %s $A\n' % (x['titre'].replace('\n', ' '), x['avant'].get('qualite'), x['apres'].get('qualite'), SCRIPT, x['cle']))
    os.chmod(f, 0o750)


def etat_cmd():
    plan = charger_plan()
    etat = charger_etat()
    av = avancement(plan, etat)
    print('Remplacements de langue : %d / %d (vague 1 films) · vague 2 saisons %d / %d · vague 3 enfants %d / %d' % (av[1] + av[2] + av[3]))
    if etat.get('arret'):
        print('ARRÊT AUTOMATIQUE depuis %s : %s (lever : --reprendre)' % (etat['arret']['quand'], etat['arret']['raison']))
    from collections import Counter
    print('états :', dict(Counter(x.get('statut') for x in etat['titres'].values())))
    for st, nom in (('a-part', 'À part (un cran perdu, à décider)'), ('echec-verif', 'Vérification en échec (retour fait)'), ('echec', 'Échecs'),
                    ('suivi', 'Prise faite, import pas terminé à la fin de la nuit (à contrôler dans Radarr / Sonarr)'),
                    ('a-verifier', 'À vérifier à la main'), ('conforme', 'Conformes à l\'écoute du 23/12 (rien à remplacer)'),
                    ('garde', '« Garder mon choix »')):
        l = [(k, v) for k, v in etat['titres'].items() if v.get('statut') == st]
        if l:
            print('\n' + nom + ' :')
            for k, v in l:
                print('  %-14s %s' % (k, v.get('message', '')[:170]))
    print('\nNuits :', ', '.join('%s : %d fait(s)' % (k, v.get('faits', 0)) for k, v in sorted(etat.get('nuits', {}).items())) or 'aucune')


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ('--preparer', '--simuler', '--appliquer', '--etat', '--retour', '--reprendre'):
        sys.exit(__doc__)
    try:
        os.nice(10)
    except OSError:
        pass
    if a[0] == '--etat':
        return etat_cmd()
    if a[0] == '--preparer':
        global SIMULER
        SIMULER = '--appliquer' not in a
        preparer('--appliquer' in a)
        return 0
    if a[0] == '--reprendre':
        e = charger_etat()
        print('arrêt levé (était : %s)' % (e.get('arret') or {}).get('raison'))
        e['arret'] = None
        e['echecs_suite'] = 0
        ecrire_json(ETAT, e)
        return 0
    if a[0] == '--retour':
        if len(a) < 2:
            sys.exit('--retour film:ID | serie:ID:S | nuit:AAAAMMJJ [--appliquer]')
        return retour(a[1], '--appliquer' in a)
    n_f = int(a[a.index('--films') + 1]) if '--films' in a else FILMS_PAR_NUIT
    n_s = int(a[a.index('--saisons') + 1]) if '--saisons' in a else SAISONS_PAR_NUIT
    ids = set(a[a.index('--ids') + 1].split(',')) if '--ids' in a else None
    return passage(a[0] == '--appliquer', '--nuit' in a, n_f, n_s, ids)


if __name__ == '__main__':
    sys.exit(main() or 0)
