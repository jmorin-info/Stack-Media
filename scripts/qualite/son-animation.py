#!/usr/bin/env python3
"""Son des films d'animation (chantier son-animation-20261224 ; accord de jmorin du 24/12 : « juge le son des films d'animations etc si besoin »).

But : pour les films d'animation dont la piste servie au foyer est avec perte alors qu'une meilleure piste existe dans le fichier (règle B-1 de
home-cinema-v2 : le profil Enfants entend la VF, souvent en DD 5.1 ou DTS avec perte, quand la VO est en TrueHD / DTS-HD MA), trouver une
version au moins aussi bonne en image, de la même édition, MULTi (VF + VO), dont la piste FRANÇAISE est sans perte (TrueHD, DTS-HD MA,
PCM, FLAC) ou au moins nettement meilleure (DD+ Atmos contre DD 5.1), sans rien perdre : ni VO, ni définition, ni Dolby Vision / HDR, ni
sous-titres français intégrés, ni durée (même montage). Jamais de version allégée, jamais de réencodage.

Mécanique : celle de remplacements-langue.py, importée telle quelle (lecture chez le débrideur, prise de LA release, import, corbeille de
qualite_lib.corbeille_jours() : 14 jours, retour par film). Ordre strict :
  1. une recherche Radarr PAR FILM (jamais par lot), au budget de fond des indexeurs (qualite_lib.budget_requetes : 150/h, 100/h de 17 h à 23 h) ;
  2. candidats : qualite_lib.candidats (refus, garde d'édition), MULTi VF + VO, palier d'image au moins égal ; ordonnés par les INDICES du
     nom (VFF / VF2 / TRUEFRENCH + TrueHD / DTS-HD MA, groupes connus, taille d'un remux à deux pistes sans perte) ;
  3. rien si le cache du débrideur n'a pas la version ; sinon la version est LUE chez le débrideur (ffprobe : codec et profil de chaque
     piste, langues, définition, sous-titres, durée) et n'est prise que si elle est PROUVÉE meilleure sur la piste française servie ;
  4. après l'import, le fichier arrivé est mesuré à nouveau (mêmes contrôles + palier d'image de Radarr + lien + ancien fichier dans la
     corbeille) ; s'il n'est pas prouvé meilleur : retour automatique (nouvelle version à la corbeille, ancienne remise) ;
  5. deux arrivées écartées de suite = pause automatique (--reprendre après contrôle) ; un film sans version prouvée meilleure est noté
     « pas mieux trouvé » et n'est pas recherché de nouveau avant 90 jours.
Garde d'espace : 300 Go libres sur le Trident ET sur le pool. 2 films remplacés par nuit au plus (en plus des autres files), 6 recherches au plus.
Animés japonais (films Ghibli, accord du 24/12) : en fin de file ; VF meilleure pour le profil Enfants SANS RIEN PERDRE sur la VO japonaise
(piste de jmorin : même rang de codec ou mieux), ni sur l'image, les sous-titres français ou l'édition. Séries d'animés : mesure seule.

usage :
  son-animation.py --preparer (--simuler | --appliquer)    liste, ordre, coût estimé en Go, nombre de nuits ; données sur disque, aucune recherche
  son-animation.py --simuler                              ce que ferait la prochaine nuit (ordre, gardes) ; aucune recherche, rien n'est écrit
  son-animation.py --appliquer --nuit [--films N] [--ids film:ID,...]   passage réel (minuterie : fenêtre 03:20-03:50 pour une prise, fin 04:00)
  son-animation.py --etat | --reprendre | --retour film:ID [--appliquer]
  son-animation.py --mesure-series                        « etc » : séries d'animation et animés, mesure seule (rien en file)
Données : config/qualite/file-son-animation.json (file) ; config/qualite/son-animation/ (état, journal, nuits, bilan.json pour le bilan du matin)."""
import datetime, importlib.util, json, os, re, sys, time

RACINE = '/srv/media-stack'
sys.path.insert(0, RACINE + '/scripts/qualite')
sys.dont_write_bytecode = True
import qualite_lib as Q          # noqa: E402

DONNEES = os.environ.get('SA_DONNEES', Q.DONNEES + '/son-animation')
os.environ['RL_DONNEES'] = DONNEES                      # le module importé écrit son état, son journal et ses nuits ICI, jamais chez lui
FILE = os.environ.get('SA_FILE', Q.DONNEES + '/file-son-animation.json')
_s = importlib.util.spec_from_file_location('rl_son', RACINE + '/scripts/qualite/remplacements-langue.py')
RL = importlib.util.module_from_spec(_s)
_s.loader.exec_module(RL)
A, CM, V = RL.A, RL.CM, RL.V

BILAN = DONNEES + '/bilan.json'
SCRIPT = 'python3 -I /srv/media-stack/scripts/qualite/son-animation.py'
PLAN_MD = RACINE + '/plan/son-animation-20261224/SIMULATION.md'
PISTES = RACINE + '/config/demandes/data/pistes-audio.json'
RELEVE = RACINE + '/config/demandes/data/biblio-releve.json'
VISIONNAGE = RACINE + '/config/demandes/data/visionnage/journal-2026.jsonl'
ENFANTS_EXCL = RACINE + '/config/demandes/data/enfants-exclusions.json'

FILMS_PAR_NUIT = 2
RECHERCHES_MAX = 6
SONDES_MAX = 4                                  # versions lues chez le débrideur par film
COUT_FILM = 2
RETENTE_J = 90
ESPACE_MIN_GO = max(300, Q.seuil_arret_trident_go())   # seuil d'arrêt commun (config/seuils-espace.json), jamais moins de 300
ECHECS_ARRET = 2
FENETRE = ((3, 20), (3, 50), (4, 0))
SERVICES_PRIORITAIRES = ('media-qualite-audit.service', 'media-greys-saisons.service', 'media-slice-nuit.service', 'media-remplacements-langue.service',
                         'media-remux-file.service', 'media-series-montee.service',
                         # calendrier du 24/12 : integrite (01:15, jusqu'à 4 h 25) et rapatriement partagent le débrideur et le Trident : on attend
                         'media-integrite.service', 'media-rapatriement.service', 'media-trident-hebdo.service')
TAUX_REMUX = {2160: 0.50, 1080: 0.21}           # Go/min d'un remux d'animation (estimation du coût, médianes de la médiathèque arrondies)
PISTE_SP_GO_MIN = 0.02                          # une piste française sans perte de plus (~3 Mbit/s de plus qu'un DD 5.1)
GROUPES_VF_SANS_PERTE = ('ROMKENT', 'Freek911', 'QTZ', 'HDForever', 'HDF', 'Tonyk', 'FtLi', 'BDHD', 'GHT', 'Choco', 'DREAMCATCHER', 'FRATERNiTY', 'MARBLECAKE')
RX_VF = r'(VFF|VF2|VFQ|VFI|TRUEFRENCH|FRENCH|VF)'
RX_SP = r'(TRUEHD|DTS[ ._-]?HD[ ._-]?MA|DTS[ ._-]?X|LPCM|PCM|FLAC)'

# remplacements-langue, réglé pour ce chantier : fenêtre, aucun marquage de file-remux (un retour ne doit jamais remettre un film en
# « attente » dans une autre file : il relancerait une recherche)
RL.FENETRE_DEBUT, RL.FENETRE_PRISE, RL.FENETRE_FIN = FENETRE
RL.file_remux_marquer = lambda *a, **k: None
RL.SCRIPT = SCRIPT
RL.ECHECS_ARRET = ECHECS_ARRET
RL.LOG = DONNEES + '/son-animation.log'
L = RL.L


# ------------------------------------------------------------------------------------------------ pistes : rang mesuré
def libelle_piste(codec, profil):
    """Codec + profil ffprobe -> libellé de la table des pistes (TrueHD Atmos, DTS-X, DTS-HD MA, EAC3 Atmos...)."""
    c, p = (codec or '').lower(), (profil or '').lower()
    if c == 'truehd':
        return 'TrueHD Atmos' if 'atmos' in p else 'TrueHD'
    if c in ('dts', 'dca'):
        return 'DTS-X' if 'dts:x' in p or 'dts-x' in p else 'DTS-HD MA' if 'dts-hd ma' in p else 'DTS-HD HRA' if 'hra' in p else 'DTS'
    if c == 'eac3':
        return 'EAC3 Atmos' if 'atmos' in p else 'EAC3'
    if c.startswith('pcm_'):
        return 'PCM'
    return {'ac3': 'AC3', 'flac': 'FLAC', 'aac': 'AAC', 'opus': 'Opus', 'mp3': 'MP3'}.get(c, codec or '?')


def rang_piste(lib):
    return Q.rang_audio([lib])


def meilleure_piste(sonde, langue):
    """(rang, libellé, canaux) de la meilleure piste de cette langue (commentaires et audiodescription exclus) ; (0, None, 0) si absente."""
    best = (0, None, 0)
    for x in (sonde or {}).get('pistes') or []:
        t = (x.get('titre') or '').lower()
        if x.get('langue') != langue or re.search(r'comment|audiodesc|description|\bad\b', t):
            continue
        lib = libelle_piste(x.get('codec'), x.get('profil'))
        r = (rang_piste(lib), lib, x.get('canaux') or 0)
        if r[:1] + (r[2],) > best[:1] + (best[2],):
            best = r
    return best


def juger(avant, apres, vo, duree_off=0):
    """La version `apres` est-elle PROUVÉE meilleure sur la piste française servie, sans rien perdre ? -> (ok, problèmes, résumé).
    avant / apres : sondes {'h','w','duree','pistes':[{langue,codec,profil,canaux,titre}],'st':[langues des sous-titres],'tier'?}."""
    pb = []
    if not apres or apres.get('erreur'):
        return False, ['illisible (%s)' % ((apres or {}).get('erreur') or 'aucune réponse')], ''
    vf_av, vf_ap = meilleure_piste(avant, 'fre'), meilleure_piste(apres, 'fre')
    vo_av, vo_ap = meilleure_piste(avant, vo), meilleure_piste(apres, vo)
    if not vf_ap[1]:
        pb.append('aucune piste française')
    elif not (vf_ap[0] > vf_av[0] and vf_ap[0] >= 2):
        pb.append('VF pas meilleure (%s contre %s)' % (vf_ap[1], vf_av[1]))
    elif vf_ap[0] == vf_av[0] + 1 and vf_ap[0] < 3 and vf_ap[2] < vf_av[2]:
        pb.append('VF : moins de canaux (%s %s contre %s %s)' % (vf_ap[1], vf_ap[2], vf_av[1], vf_av[2]))
    if vo != 'fre':
        if not vo_ap[1]:
            pb.append('VO (%s) absente' % vo)
        elif vo_ap[0] < vo_av[0]:
            pb.append('VO moins bonne (%s contre %s)' % (vo_ap[1], vo_av[1]))
    res_av = Q.classe_resolution('%dx%d' % (avant.get('w') or 0, avant.get('h') or 0))
    res_ap = Q.classe_resolution('%dx%d' % (apres.get('w') or 0, apres.get('h') or 0))
    if res_ap < res_av:
        pb.append('définition %dp au lieu de %dp' % (res_ap, res_av))
    if avant.get('tier') is not None and apres.get('tier') is not None and apres['tier'] < avant['tier']:
        pb.append('image moins bonne (palier %s contre %s)' % (apres['tier'], avant['tier']))
    if 'fre' in (avant.get('st') or []) and 'fre' not in (apres.get('st') or []):
        pb.append('sous-titres français intégrés perdus')
    ok_d, rem = RL.controle_duree(apres.get('duree') or 0, avant.get('duree') or 0, duree_off)
    if not ok_d:
        pb.append(rem + ' (autre montage ?)')
    resume = 'VF %s -> %s ; VO %s -> %s' % (vf_av[1], vf_ap[1], vo_av[1], vo_ap[1])
    return not pb, pb, resume


FFPROBE = ('read -r U; timeout 200 ffprobe -v error -show_entries stream=index,codec_type,codec_name,profile,width,height,channels'
           ':stream_tags=language,title:format=duration -of json "$U"')


def sonder(source, reseau):
    """ffprobe (conteneur de sonde, sans réseau pour un fichier local) -> sonde {'h','w','duree','pistes','st'}. Langue non étiquetée :
    écoute 30 s par le service vocal local (comme remplacements-langue)."""
    try:
        p = RL._docker(FFPROBE, source + '\n', reseau, () if reseau else RL.MONTAGES_LOCAUX, 260)
        d = json.loads(p.stdout)
    except Exception as e:
        return {'erreur': 'ffprobe sans réponse (%s)' % type(e).__name__}
    flux = d.get('streams') or []
    v = next((x for x in flux if x.get('codec_type') == 'video' and (x.get('height') or 0) > 0), {})
    out = {'h': v.get('height') or 0, 'w': v.get('width') or 0, 'duree': int(float((d.get('format') or {}).get('duration') or 0)), 'pistes': [], 'st': []}
    k = -1
    for x in flux:
        tags = {a.lower(): b for a, b in (x.get('tags') or {}).items()}
        lg = Q.norm_langue(tags.get('language'))
        if x.get('codec_type') == 'subtitle':
            out['st'].append(lg)
        if x.get('codec_type') != 'audio':
            continue
        k += 1
        if lg in ('und', 'unk', 'mul', 'mis', 'zxx', ''):
            lg = RL.deja_entendue(source, k, reseau) or RL.ecouter(source, k, out['duree'], reseau) or 'und'
        out['pistes'].append({'n': k, 'langue': lg, 'codec': x.get('codec_name'), 'profil': x.get('profile'), 'canaux': x.get('channels'),
                              'titre': tags.get('title') or ''})
    out['st'] = sorted(set(out['st']))
    if not flux:
        out['erreur'] = 'aucun flux lisible'
    return out


# ------------------------------------------------------------------------------------------------ indices du nom
def indice_nom(titre, taille, minutes, res):
    """Indices FIABLES du nom d'une release MULTi (le nom ne dit le codec que d'une piste) -> (score, raisons). Ne sert qu'à ORDONNER les
    versions à lire chez le débrideur : la décision est toujours prise sur les pistes mesurées."""
    t, s, why = titre or '', 0, []
    if re.search(RX_VF + r'[ ._-]+' + RX_SP, t, re.I) or re.search(RX_SP + r'[^-]{0,25}[ ._-]' + RX_VF + r'\b', t, re.I) and len(re.findall(RX_SP, t, re.I)) >= 2:
        s += 3; why.append('VF sans perte écrite dans le nom')
    elif len(re.findall(RX_SP, t, re.I)) >= 2:
        s += 2; why.append('deux pistes sans perte annoncées')
    if re.search(r'\b(VFF|VF2|TRUEFRENCH)\b', t, re.I):
        s += 1; why.append('VF de France annoncée')
    g = (re.search(r'-([A-Za-z0-9]+)$', t) or [None, ''])[1]
    if g and any(g.lower() == x.lower() for x in GROUPES_VF_SANS_PERTE):
        s += 1; why.append('groupe ' + g)
    if minutes and re.search(r'remux', t, re.I):
        attendu = TAUX_REMUX.get(2160 if res >= 2160 else 1080) * minutes
        if (taille or 0) / 1e9 >= 0.9 * attendu:
            s += 1; why.append('taille d\'un remux complet')
    return s, why


# ------------------------------------------------------------------------------------------------ liste (données sur disque)
def _lire(p, d):
    try:
        return json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError):
        return d


def visionnages():
    """{tmdb: (nombre de lectures, dernière date)} : relevé de la bibliothèque Kodi déjà sur disque + journal de visionnage."""
    out = {}
    for f in (_lire(RELEVE, {}) or {}).get('films', []):
        try:
            out[int(f['tmdb'])] = (int(f.get('vu') or 0), f.get('der') or '')
        except (KeyError, ValueError, TypeError):
            pass
    try:
        for l in open(VISIONNAGE, encoding='utf-8'):
            try:
                j = json.loads(l)
            except ValueError:
                continue
            if j.get('tmdb') and j.get('type') == 'film':
                n, d = out.get(int(j['tmdb']), (0, ''))
                out[int(j['tmdb'])] = (n + 1, max(d, time.strftime('%Y-%m-%d', time.localtime(j.get('fin') or 0))))
    except OSError:
        pass
    return out


def pour_enfants(film, excl):
    if str(film.get('tmdbId')) in (excl.get('movie') or {}):
        return False
    t = (film.get('title') or '').lower()
    return not any(m in t for m in excl.get('motifs') or [])


def construire(films=None):
    """Liste des films d'animation dont le son servi (B-1) est en dessous de la meilleure piste du fichier. Aucune recherche."""
    films = films if films is not None else Q.Arr('radarr')('GET', '/movie')
    vus, excl = visionnages(), _lire(ENFANTS_EXCL, {})
    out = []
    for f in films:
        mf = f.get('movieFile') if f.get('hasFile') else None
        if not mf or 'Animation' not in (f.get('genres') or []):
            continue
        v = Q.entree_pistes(mf.get('path'))
        servi = Q.audio_servi(v)
        if not v or servi is None:
            continue
        pistes = v.get('pistes') or []
        meilleure = max((Q.rang_audio([p[2]]) for p in pistes), default=0)
        if servi >= meilleure:
            continue
        vo = v.get('vo') or 'und'
        vf = max((Q.rang_audio([p[2]]) for p in pistes if p[1] == 'fre'), default=0)
        vf_lib = max(((Q.rang_audio([p[2]]), p[2]) for p in pistes if p[1] == 'fre'), default=(0, None))[1]
        vo_lib = max(((Q.rang_audio([p[2]]), p[2]) for p in pistes if p[1] == vo), default=(0, None))[1]
        mi = mf.get('mediaInfo') or {}
        minutes = Q.duree_s(mi.get('runTime')) / 60 or (f.get('runtime') or 0)
        res = Q.classe_resolution(mi.get('resolution') or '')
        q = mf['quality']['quality']['name']
        taux = TAUX_REMUX.get(2160 if res >= 2160 else 1080)
        est = max(mf['size'] / 1e9 + PISTE_SP_GO_MIN * minutes, taux * minutes) if 'remux' not in q.lower() else mf['size'] / 1e9 + PISTE_SP_GO_MIN * minutes
        n_vus, der = vus.get(f.get('tmdbId'), (0, ''))
        if vo == 'fre':
            groupe, motif = 'vf-originale', 'film d\'origine française : la VF est la VO (hors de cette file)'
        elif vf == 0:
            groupe, motif = 'sans-vf', 'aucune piste française dans le fichier (relève de la file des langues)'
        elif vf >= 3:
            groupe, motif = 'vf-sans-perte', 'VF déjà sans perte : l\'écart est sur la VO (hors de cette file)'
        else:
            groupe, motif = 'a-chercher', ''
        out.append({'cle': 'film:%d' % f['id'], 'id': f['id'], 'tmdb': f.get('tmdbId'), 'titre': '%s (%s)' % (f['title'], f.get('year')),
                    'qualite': q, 'res': res, 'taille_go': round(mf['size'] / 1e9, 1), 'minutes': round(minutes), 'vo': vo,
                    'vf': vf_lib, 'vf_rang': vf, 'vo_piste': vo_lib, 'meilleure_rang': meilleure, 'servi_rang': servi, 'ecart': meilleure - vf,
                    'vus': n_vus, 'derniere_lecture': der, 'enfants': pour_enfants(f, excl), 'groupe': groupe, 'motif': motif,
                    'estimation_go': round(est, 1), 'anime': vo == 'jpn'})
    # priorité : les plus regardés, puis ceux du profil Enfants, puis l'écart de qualité, puis la dernière lecture
    # (les compteurs de lecture de Kodi ne sont relevés que depuis le 13/12 : la dernière lecture départage aussi)
    # accord de jmorin (24/12, « ok pour tout ») : les animés japonais (Ghibli) entrent dans la file APRÈS les autres films : VF meilleure
    # pour le profil Enfants, sans rien perdre sur la VO japonaise (piste de jmorin : même rang de codec ou mieux, contrôlé par juger)
    bt = Q.bientot('son-animation')                 # intelligence-20261224 : à groupe égal, ce qui sera regardé bientôt passe d'abord
    out.sort(key=lambda x: (x['groupe'] != 'a-chercher', x['anime'], Q.rang_bientot(bt, x['id'], 'film-%s' % x['tmdb']), -x['vus'],
                            x['derniere_lecture'] == '', not x['enfants'], -x['ecart'], x['titre']))
    for i, x in enumerate(out):
        x['rang'] = i
    return out


def preparer(appliquer):
    liste = construire()
    a = [x for x in liste if x['groupe'] == 'a-chercher']
    go = sum(x['estimation_go'] for x in a)
    nuits = -(-len(a) // FILMS_PAR_NUIT)
    from collections import Counter
    c = Counter(x['groupe'] for x in liste)
    L_ = ['# Son des films d\'animation : simulation (%s)' % Q.horodatage(), '',
          '> `son-animation.py --preparer --simuler` : données sur disque (table des pistes, relevé Kodi, journal de visionnage), aucune recherche.',
          '> Films d\'animation dont la piste servie au foyer (B-1 : la pire des deux profils, Parent VO et Enfants VF) est en dessous de la meilleure',
          '> piste du fichier : %d. Groupes : %s.' % (len(liste), ', '.join('%s %d' % kv for kv in sorted(c.items()))), '',
          '## À chercher : %d films, ordre de passage (%d par nuit au plus : %d nuits au plus)' % (len(a), FILMS_PAR_NUIT, nuits), '',
          'Volume estimé si TOUS trouvaient une version prouvée meilleure : ≈ %.0f Go (remux MULTi à deux pistes sans perte ; lien vers le débrideur,'
          ' l\'ancien fichier reste %d jours dans la corbeille). En pratique, une partie sera « pas mieux trouvé » (aucune VF sans perte publiée).' % (go, Q.corbeille_jours()), '',
          '| # | Film | Fichier | VF servie (Enfants) | VO (Parent) | Lectures | Enfants | ≈ Go |', '|---|---|---|---|---|---|---|---|']
    for i, x in enumerate(a, 1):
        L_.append('| %d | %s | %s | %s | %s | %d | %s | %.0f |' % (i, x['titre'], x['qualite'], x['vf'], x['vo_piste'], x['vus'], 'oui' if x['enfants'] else 'non', x['estimation_go']))
    for g, nom in (('vf-sans-perte', 'VF déjà sans perte (l\'écart est ailleurs) : hors file'), ('sans-vf', 'Sans piste française : hors file (file des langues)'),
                   ('vf-originale', 'Origine française : hors file')):
        l = [x for x in liste if x['groupe'] == g]
        if l:
            L_ += ['', '## %s (%d)' % (nom, len(l)), ''] + ['- %s : %s, VF %s, VO %s' % (x['titre'], x['qualite'], x['vf'], x['vo_piste']) for x in l]
    os.makedirs(os.path.dirname(PLAN_MD), exist_ok=True)
    texte = '\n'.join(L_) + '\n'
    print(texte)
    if appliquer:
        open(PLAN_MD, 'w').write(texte)
        RL.ecrire_json(FILE, {'cree': Q.horodatage(), 'marqueur': 'son-animation-20261224', 'par_nuit': FILMS_PAR_NUIT, 'films': liste})
        print('file écrite :', FILE, len(a), 'films à chercher sur', len(liste))
    return liste


# ------------------------------------------------------------------------------------------------ examen d'un film (UNE recherche)
def etat_avant(db, film):
    e = RL.etat_film_actuel(db, film)
    if not e:
        return None, None
    s = sonder(film['movieFile']['path'], False)
    s['tier'] = e['tier']
    return e, s


def examiner(radarr, db, p, sim=False):
    """-> dict(statut, message, ...) ; statut : pret | pas-mieux | exclu | attente | deja."""
    i = p['id']
    film = radarr('GET', '/movie/%d' % i)
    if CM.film_protege(i):
        return {'statut': 'exclu', 'message': '« garder mon choix » : version choisie à la main'}
    if not film.get('hasFile'):
        return {'statut': 'exclu', 'message': 'aucun fichier'}
    vo = p.get('vo') or Q.code_langue((film.get('originalLanguage') or {}).get('name'))
    if vo == 'fre':
        return {'statut': 'exclu', 'message': 'film d\'origine française : pas de recherche de VF'}
    e, s_av = etat_avant(db, film)
    if not e or s_av.get('erreur'):
        return {'statut': 'attente', 'message': 'fichier actuel illisible (%s)' % (s_av or {}).get('erreur')}
    vf_av = meilleure_piste(s_av, 'fre')
    if vf_av[0] >= 3:
        return {'statut': 'deja', 'message': 'VF déjà sans perte (%s)' % vf_av[1]}
    A.pause_recherche()
    rel = radarr('GET', '/release?movieId=%d' % i, delai=300)          # UNE recherche, pour CE film
    if not rel:
        return {'statut': 'attente', 'message': 'aucune réponse des indexeurs'}
    cands = []
    for c in Q.candidats(film, e, rel):
        r = c['rel']
        langs, _ = Q.langues_candidat(r)
        if not {'fre', vo} <= langs:
            continue
        if Q.passage_edition(e.get('edition', 'cinema'), Q.edition_fine(r['title'])) != 'meme':
            continue
        if c['tier'] < e['tier']:
            continue
        sc, why = indice_nom(r['title'], r.get('size'), e.get('duree', 0) / 60, r['quality']['quality'].get('resolution', 0))
        cands.append((sc, c['tier'], r.get('size') or 0, c, why))
    cands.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
    tentes = {r[0] for r in db.execute('SELECT release FROM tentatives WHERE film_id=?', (i,))}
    avant = {'qualite': e['qualite'], 'res': e['res'], 'langues': sorted(e['langues']), 'taille': e['taille'], 'fichier_id': e['fichier_id'],
             'chemin': e['chemin'], 'tier': e['tier'], 'duree': e['duree'], 'officielle': (film.get('runtime') or 0) * 60, 'sonde': s_av}
    base = {'titre': film['title'], 'tmdb': film.get('tmdbId'), 'avant': avant, 'voulues': sorted({'fre', vo}), 'vo': vo, 'nb_releases': len(rel),
            'nb_candidats': len(cands)}
    refus, lues = [], 0
    for sc, tier, taille, c, why in cands:
        r = c['rel']
        h = (r.get('infoHash') or '').lower()
        if not h or h in tentes:
            continue
        if lues >= SONDES_MAX:
            break
        cache = Q.en_cache_alldebrid(h)
        if not cache:
            refus.append((r['title'], 'pas en cache chez le débrideur' if cache is False else 'cache indéterminé'))
            continue
        lues += 1
        try:
            url, fichier, t_ = RL.lire_chez_debrideur('movie', film['tmdbId'], h)
        except Exception as ex:
            refus.append((r['title'], 'illisible chez le débrideur (%s)' % type(ex).__name__))
            continue
        s = sonder(url, True)
        s['tier'] = tier
        ok, pb, resume = juger(s_av, s, vo, avant['officielle'])
        if not ok:
            refus.append((r['title'], 'lu chez le débrideur : ' + ' ; '.join(pb)))
            if not sim:
                db.execute('INSERT INTO tentatives VALUES (?,?,?,?)', (i, h, Q.horodatage(), 'son-animation-refus ' + pb[0][:60])); db.commit()
            continue
        q = r['quality']['quality']
        return dict(base, statut='pret', release=r, hash=h, sonde=s, indices=why, refus=refus,
                    apres={'qualite': q['name'], 'res': q.get('resolution'), 'tier': tier, 'langues': sorted({x['langue'] for x in s['pistes']}),
                           'release': r['title'], 'indexeur': r['indexer'].split(' ')[0], 'taille': r.get('size')},
                    message='%s : %s (%s, %.1f Go ; indices : %s)' % (resume, r['title'][:90], r['indexer'].split(' ')[0], (r.get('size') or 0) / 1e9,
                                                                    ', '.join(why) or 'aucun'))
    if any('indéterminé' in m for _, m in refus):
        return dict(base, statut='attente', refus=refus, message='cache du débrideur indéterminé : nouvel essai')
    return dict(base, statut='pas-mieux', refus=refus,
                message='pas mieux trouvé (%d releases, %d candidates MULTi de même édition et d\'image au moins égale, %d lues%s)' % (
                    len(rel), len(cands), lues, (' ; ' + refus[0][1][:120]) if refus else ''))


# ------------------------------------------------------------------------------------------------ prise, arrivée, vérification
def prendre(radarr, db, p, ex, mes_prises):
    r = ex['release']
    ok, raison = RL.prises_ok(radarr, Q.Arr('sonarr'), r['indexer'], mes_prises)
    if not ok:
        return None, 'quota de prises : ' + raison
    okc, raisonc = Q.plafond_autoriser('son-animation', 'film', r.get('size', 0))   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
    if not okc:
        return None, raisonc
    db.execute('INSERT INTO tentatives VALUES (?,?,?,?)', (p['id'], ex['hash'], Q.horodatage(), 'son-animation')); db.commit()
    ex['t_prise'] = time.time()
    try:
        okp, msg = V.prise(radarr, {'genre': 'movie', 'arr_id': p['id'], 'guid': r['guid'], 'indexerId': r['indexerId'], 'hash': ex['hash'],
                                    'release': r['title'], 's': None, 'episode_ids': None})
    except Exception as e:
        return False, 'prise en échec (%s) : ancienne version intacte' % type(e).__name__
    if not okp:
        return False, msg + ' : ancienne version intacte'
    mes_prises.append((time.time(), r['indexer'].split(' ')[0]))
    L('    prise envoyée : %s' % r['title'][:100])
    Q.plafond_noter('son-animation', 'film', r.get('size', 0), p.get('titre', ''))   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
    return True, msg


def verifier_arrivee(db, radarr, p, ex, nouveaux):
    """Mesure du fichier ARRIVÉ : contrôles de remplacements-langue (lien, pistes, durée, ancienne version dans la corbeille) + jugement du son
    + palier d'image recalculé par qualite_lib sur le fichier importé. -> (problèmes, détail, corbeille)."""
    pb, det, corb = RL.verifier_apres('movie', ex, nouveaux)
    s = sonder(nouveaux[0]['path'], False)
    film = radarr('GET', '/movie/%d' % p['id'])
    e2 = Q.etat_film(db, film) if film.get('hasFile') else None
    s['tier'] = e2['tier'] if e2 else None
    ok, pb2, resume = juger(ex['avant']['sonde'], s, ex['vo'], ex['avant'].get('officielle', 0))
    det.append({'mesure': resume, 'pistes': s.get('pistes'), 'st': s.get('st'), 'tier': s.get('tier')})
    return pb + pb2, det, corb


def remplacer(radarr, db, p, ex, nuit):
    ok, msg, nouveaux = RL.attendre_import(radarr, 'movie', p['id'], ex, nuit)
    if ok is None:
        return 'suivi', msg, None
    if not ok:
        return 'echec', msg, None
    pb, det, corb = verifier_arrivee(db, radarr, p, ex, nouveaux)
    entree = {'cle': p['cle'], 'nuit': ex['nuit'], 'date': Q.horodatage(), 'titre': ex['titre'], 'vague': 0, 'genre': 'movie', 'tmdb': ex.get('tmdb'),
              'avant': {k: v for k, v in ex['avant'].items() if k != 'sonde'},
              'apres': dict(ex['apres'], fichiers=[{'id': f['id'], 'chemin': f['path']} for f in nouveaux], hash=ex['hash']),
              'verification': det, 'corbeille': corb, 'retour': '%s --retour %s --appliquer' % (SCRIPT, p['cle']), 'statut': 'fait'}
    if pb:
        entree.update(statut='echec-verif', problemes=pb)
        RL.journal_ajouter(entree)
        L('    ARRIVÉE ÉCARTÉE : %s : retour automatique (nouvelle version à la corbeille, ancienne remise)' % '; '.join(pb)[:200])
        try:
            RL.retour_entree(entree, True)
        except Exception as e:
            L('    retour automatique en échec (%s) : à faire à la main : %s' % (type(e).__name__, entree['retour']))
        return 'echec-verif', 'arrivée écartée : ' + '; '.join(pb)[:180], entree
    RL.journal_ajouter(entree)
    return 'fait', ex['message'], entree


# ------------------------------------------------------------------------------------------------ gardes, passage
def _garde_pool():
    try:
        Q._plafond()                      # met scripts/ dans le chemin
        import seuils_espace
        return seuils_espace.garde_remplacements() == 'pool'
    except Exception:
        return False


def espace_ok(ecrire=True):
    """300 Go libres sur le Trident (rapatriement) ET sur le pool (corbeille, liens). -> (ok, détail)."""
    # socle-suite-20261224 : la nouvelle version arrive en lien (0 octet), l'ancienne part dans la corbeille du POOL : garde sur le pool seul
    # (seuils-espace.json, pool.arret_remplacements_go) ; interrupteur remplacements.garde = « trident » : règle d'avant (Trident ET pool)
    ok_p, libre_p, seuil_p = Q.garde_espace_remplacement('son-animation', ecrire)
    if _garde_pool():
        return ok_p, 'pool %.0f Go libres (minimum %.0f) ; le Trident n\'est pas sollicité' % (libre_p, seuil_p)
    ok_t, libre_t, _ = Q.garde_espace_trident('son-animation', ecrire)
    try:
        st = os.statvfs('/srv/media/library')
        libre_p = st.f_bavail * st.f_frsize / 1e9 if os.path.ismount('/srv/media/library') else -1
    except OSError:
        libre_p = -1
    return ok_t and libre_p >= ESPACE_MIN_GO, 'Trident %.0f Go, pool %.0f Go libres (minimum %d)' % (libre_t, libre_p, ESPACE_MIN_GO)


def conditions(radarr, nuit, mes_prises):
    if nuit and not RL.dans_fenetre(prise=True):
        return 'hors fenêtre de nuit'
    for u in SERVICES_PRIORITAIRES:
        if RL.subprocess.run(['systemctl', 'is-active', '--quiet', u]).returncode == 0:
            return u + ' en cours'
    if A.tickets_actifs():
        return 'une demande « meilleure qualité » de jmorin est en cours'
    try:
        if any(t.get('action') == 'prendre' for t in V.actifs()):
            return 'un changement de version choisi à la main est en cours'
    except Exception:
        pass
    ok, detail = Q.budget_requetes(COUT_FILM, fond=True)
    if not ok:
        return 'budget des indexeurs (%s)' % detail
    try:
        if len(radarr('GET', '/queue?pageSize=50')['records']) > 6:
            return 'file Radarr chargée'
    except Exception:
        return 'Radarr injoignable'
    return RL.prises_libres(radarr, Q.Arr('sonarr'), mes_prises)


def charger_file():
    d = RL.lire_json(FILE, None)
    if not d:
        sys.exit('file absente : --preparer --appliquer')
    return d['films']


def a_traiter(liste, etat, ids=None):
    out = []
    for p in liste:
        if ids is not None:
            if p['cle'] in ids:
                out.append(p)
            continue
        if p['groupe'] != 'a-chercher':
            continue
        e = etat['titres'].get(p['cle'], {})
        st = e.get('statut', 'attente')
        if st == 'attente' or (st == 'pas-mieux' and time.time() - e.get('quand', 0) > RETENTE_J * 86400):
            out.append(p)
    return out


def passage(appliquer, nuit, n_films, ids=None):
    liste = charger_file()
    etat = RL.charger_etat()
    if appliquer and etat.get('arret'):
        L('PAUSE AUTOMATIQUE depuis %s (%s) : rien n\'est fait ; après contrôle : --reprendre' % (etat['arret']['quand'], etat['arret']['raison']))
        ecrire_bilan([], etat)
        return 0
    if nuit and not RL.dans_fenetre():
        L('hors fenêtre de nuit : rien')
        return 0
    file_ = a_traiter(liste, etat, ids)
    if not appliquer:
        print('Prochaine nuit (simulation, aucune recherche) : %d film(s) au plus parmi %d en attente :' % (n_films, len(file_)))
        for p in file_[:RECHERCHES_MAX]:
            print('  %s %s : VF %s, VO %s, %d lecture(s)%s' % (p['cle'], p['titre'], p['vf'], p['vo_piste'], p['vus'], ', Enfants' if p['enfants'] else ''))
        print('Pause automatique : %s ; espace : %s' % ((etat.get('arret') or {}).get('raison') or 'non', espace_ok(False)[1]))
        return 0
    radarr = Q.Arr('radarr')
    db = A.init_db()
    nid = RL.nuit_id()
    bilan = {'nuit': nid, 'debut': Q.horodatage(), 'faits': [], 'pas_mieux': [], 'ecartes': [], 'echecs': []}
    mes_prises, verrou, faits, recherches = [], RL.Verrou(), [], 0
    try:
        for p in file_:
            if len(faits) >= n_films or recherches >= RECHERCHES_MAX:
                break
            while True:
                raison = conditions(radarr, nuit, mes_prises)
                if not raison or not (nuit and RL.dans_fenetre() and any(m in raison for m in RL.PASSAGERES)):
                    break
                L('  attente 5 min : %s' % raison)
                time.sleep(300)
            if raison:
                raise RL.Arret(raison)
            ok_e, det_e = espace_ok()
            if not ok_e:
                raise RL.Arret('garde d\'espace : ' + det_e)
            if not verrou.prendre():
                raise RL.Arret('verrou commun des traitements de qualité occupé depuis 10 min')
            try:
                ex = examiner(radarr, db, p)
                ex['nuit'] = nid
                recherches += 1
                L('  %s %s : %s : %s' % (p['cle'], p['titre'], ex['statut'], ex['message'][:220]))
                for t_, m_ in ex.get('refus', [])[:4]:
                    L('      écartée : %s : %s' % (t_[:80], m_[:140]))
                rec = {'cle': p['cle'], 'titre': p['titre'], 'statut': ex['statut'], 'message': ex['message'][:300]}
                if ex['statut'] != 'pret':
                    etat['titres'][p['cle']] = {'statut': ex['statut'], 'message': ex['message'][:300], 'quand': int(time.time())}
                    bilan['pas_mieux' if ex['statut'] == 'pas-mieux' else 'ecartes'].append(rec)
                    if ex['statut'] in ('pas-mieux', 'attente'):       # ia-autour-20261225 : la décision est DITE (journal de nuit)
                        RL.dire(p, ex, 'laisse', *(('pas_mieux', "aucun meilleur son n'a été trouvé") if ex['statut'] == 'pas-mieux' else
                                                   ('echec', "la recherche n'a pas abouti")), source='qualite/son')
                    RL.ecrire_json(RL.ETAT, etat)
                    continue
                okp, msgp = prendre(radarr, db, p, ex, mes_prises)
            finally:
                verrou.rendre()
            if okp is None:
                RL.dire(p, ex, 'laisse', *RL.raison_prise(msgp), msgp, 'qualite/son')
                raise RL.Arret(msgp)
            if not okp:
                etat['titres'][p['cle']] = {'statut': 'echec', 'message': msgp[:300], 'quand': int(time.time())}
                bilan['echecs'].append(dict(rec, message=msgp))
                RL.dire(p, ex, 'laisse', 'echec', "l'envoi n'a pas abouti", msgp, 'qualite/son')
                RL.ecrire_json(RL.ETAT, etat)
                continue
            st, msg, entree = remplacer(radarr, db, p, ex, nuit)
            L('    -> %s : %s' % (st, msg[:200]))
            RL.dire(p, ex, *(('ameliore', 'qualite', 'un meilleur son existait') if st == 'fait' else ('demande', 'qualite', 'un meilleur son existait') if st == 'suivi' else
                             ('laisse', 'echec', "la nouvelle version n'est pas arrivée ou n'était pas meilleure")), msg, 'qualite/son')
            etat['titres'][p['cle']] = {'statut': {'fait': 'fait', 'echec-verif': 'pas-mieux', 'suivi': 'suivi'}.get(st, 'echec'),
                                        'message': msg[:300], 'quand': int(time.time())}
            if st == 'fait':
                etat['echecs_suite'] = 0
                faits.append(p['titre'])
                bilan['faits'].append(dict(rec, statut='fait', message=msg[:300]))
            elif st == 'echec-verif':
                bilan['ecartes'].append(dict(rec, statut='ecartee', message=msg[:300]))
                if RL.compter_echec(etat, p['titre']):
                    RL.ecrire_json(RL.ETAT, etat)
                    raise RL.Arret('PAUSE AUTOMATIQUE : ' + etat['arret']['raison'] + ' (les indices du nom ne valent rien ?)')
            else:
                bilan['echecs'].append(dict(rec, statut=st, message=msg[:300]))
            RL.ecrire_json(RL.ETAT, etat)
    except RL.Arret as a:
        L('arrêt du passage : %s' % a)
        bilan['arret'] = str(a)
    finally:
        verrou.rendre()
    bilan['fin'] = Q.horodatage()
    os.makedirs(RL.NUITS, exist_ok=True)
    nb = RL.lire_json(RL.NUITS + '/%s.json' % nid, {'passages': []})
    nb['passages'].append(bilan)
    RL.ecrire_json(RL.NUITS + '/%s.json' % nid, nb)
    ecrire_bilan(bilan['faits'], RL.charger_etat(), bilan)
    return 0


def ecrire_bilan(faits, etat, bilan=None):
    """Ligne pour le bilan du matin (même forme que home-cinema/dv-perdu.json : « ligne_bilan » + « quand ») ; aucune notification."""
    n = len(faits)
    ligne = ('Son amélioré : %d film%s (%s)' % (n, 's' if n > 1 else '', ', '.join(f['titre'] for f in faits)) if n else None)
    if etat.get('arret'):
        ligne = (ligne + ' ; ' if ligne else '') + 'son des dessins animés en pause (%s)' % etat['arret']['raison'][:80]
    RL.ecrire_json(BILAN, {'quand': int(time.time()), 'ligne_bilan': ligne, 'nuit': (bilan or {}).get('nuit'),
                           'faits': n, 'pas_mieux': len((bilan or {}).get('pas_mieux', [])), 'ecartes': len((bilan or {}).get('ecartes', []))})
    os.chmod(BILAN, 0o644)


# ------------------------------------------------------------------------------------------------ « etc » : séries (mesure seule)
def mesure_series():
    """Séries d'animation et animés : piste servie (Enfants : VF ; Parent : VO ; animés : VO japonaise) contre meilleure piste, d'après Sonarr
    (mediaInfo : codec de la PREMIÈRE piste seulement, donc mesure approchée). Rien n'est mis en file, aucune recherche."""
    s = Q.Arr('sonarr')
    out = []
    for se in s('GET', '/series'):
        if not (se.get('statistics') or {}).get('episodeFileCount'):
            continue
        anime = se.get('seriesType') == 'anime'
        if not (anime or 'Animation' in (se.get('genres') or []) or 'Anime' in (se.get('genres') or [])):
            continue
        vo = Q.code_langue((se.get('originalLanguage') or {}).get('name'))
        fic = s('GET', '/episodefile?seriesId=%d' % se['id'])
        codecs, langues, avec_perte = {}, set(), 0
        for f in fic:
            mi = f.get('mediaInfo') or {}
            c = mi.get('audioCodec') or '?'
            codecs[c] = codecs.get(c, 0) + 1
            ls = [Q.norm_langue(x) for x in (mi.get('audioLanguages') or '').split('/') if x.strip()]
            langues |= set(ls)
            avec_perte += Q.rang_audio([c]) < 3
        servie = 'jpn' if anime or vo == 'jpn' else 'fre'
        out.append({'serie': se['title'], 'type': 'animé japonais' if servie == 'jpn' else 'animation', 'episodes': len(fic), 'servie': servie,
                    'langue_servie_presente': servie in langues, 'codecs': codecs, 'avec_perte': avec_perte})
    out.sort(key=lambda x: (x['type'], -x['avec_perte']))
    tot = sum(x['episodes'] for x in out)
    perte = sum(x['avec_perte'] for x in out)
    print('Séries d\'animation et animés : %d séries, %d épisodes, %d dont la première piste est avec perte (mesure approchée : Sonarr ne donne'
          ' que le codec de la première piste).' % (len(out), tot, perte))
    for x in out:
        print('  %-40s %-15s %4d ép. servie %s%s ; codecs %s' % (x['serie'][:40], x['type'], x['episodes'], x['servie'],
                                                               '' if x['langue_servie_presente'] else ' (ABSENTE)', x['codecs']))
    return out


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ('--preparer', '--simuler', '--appliquer', '--etat', '--retour', '--reprendre', '--mesure-series'):
        sys.exit(__doc__)
    try:
        os.nice(10)
    except OSError:
        pass
    if a[0] == '--preparer':
        preparer('--appliquer' in a)
        return 0
    if a[0] == '--mesure-series':
        mesure_series()
        return 0
    if a[0] == '--etat':
        e = RL.charger_etat()
        from collections import Counter
        print('états :', dict(Counter(x.get('statut') for x in e['titres'].values())), '; pause :', (e.get('arret') or {}).get('raison') or 'non')
        for k, v in sorted(e['titres'].items()):
            print('  %-10s %-10s %s' % (k, v.get('statut'), v.get('message', '')[:160]))
        return 0
    if a[0] == '--reprendre':
        e = RL.charger_etat()
        print('pause levée (était : %s)' % (e.get('arret') or {}).get('raison'))
        e['arret'], e['echecs_suite'] = None, 0
        RL.ecrire_json(RL.ETAT, e)
        return 0
    if a[0] == '--retour':
        if len(a) < 2 or not a[1].startswith('film:'):
            sys.exit('--retour film:ID [--appliquer]')
        return RL.retour(a[1], '--appliquer' in a)
    n = int(a[a.index('--films') + 1]) if '--films' in a else FILMS_PAR_NUIT
    ids = set(a[a.index('--ids') + 1].split(',')) if '--ids' in a else None
    return passage(a[0] == '--appliquer', '--nuit' in a, min(n, FILMS_PAR_NUIT), ids)


if __name__ == '__main__':
    sys.exit(main())
