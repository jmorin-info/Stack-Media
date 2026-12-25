#!/usr/bin/env python3
"""garder-les-deux.py (chantier garder-les-deux-20261225) : garde l'ANCIENNE version d'un film À CÔTÉ de la nouvelle quand la nouvelle a fait
perdre une édition (IMAX, version longue) ou la VF. ADDITIF : rien n'est supprimé ni remplacé ; le fichier principal géré par Radarr n'est
jamais touché (ni lu en écriture, ni renommé). Conception : plan/GARDER-LES-DEUX-20261225.md.

Où : dossier VOISIN sur le pool (même système de fichiers que la corbeille Radarr : simple renommage, aucune copie) :
  /srv/media/library/movies/<dossier Radarr du film> - Version <IMAX|VF|longue>/  (fichier, .srt et .nfo d'origine, noms inchangés).
Radarr ne lit que le dossier de chaque film : ce dossier n'est ni rescanné, ni renommé, ni mis à la corbeille par une montée de qualité.

Usage : garder-les-deux.py --simuler | --appliquer  (--ticket <id> | --films 291,244,246) [--version IMAX|VF|longue]
        garder-les-deux.py --retour <id>|tout [--simuler]   remet les fichiers à leur chemin EXACT dans la corbeille Radarr
        garder-les-deux.py --verifier [--sonde]            présence, taille, principal inchangé (+ lecture des deux versions à la sonde)
        garder-les-deux.py --etat
Registre : config/qualite/garder-les-deux.json ; page : config/demandes/data/qualite/versions-gardees.json ; journal : config/qualite/garder-les-deux.log."""
import glob, importlib.util, json, os, re, shutil, sys, time
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import qualite_lib as Q

RACINE = os.environ.get('GLD_RACINE', Q.RACINE)
REGISTRE = os.environ.get('GLD_REGISTRE', RACINE + '/config/qualite/garder-les-deux.json')
PAGE = os.environ.get('GLD_PAGE', RACINE + '/config/demandes/data/qualite/versions-gardees.json')
JOURNAL = os.environ.get('GLD_JOURNAL', RACINE + '/config/qualite/garder-les-deux.log')
TICKETS = os.environ.get('GLD_TICKETS', RACINE + '/config/demandes/data/versions/file')
CORBEILLE = os.environ.get('GLD_CORBEILLE', '/srv/media/library/.corbeille/radarr')
FILMS_POOL = os.environ.get('GLD_FILMS', '/srv/media/library/movies')
HOTE = (('/data/trident/films', '/srv/media/trident/Films'), ('/data/library', '/srv/media/library'))
SAUV = os.environ.get('GLD_SAUV', '/var/lib/autre-service/sauvegardes/garder-les-deux-20261225')
RX_TICKET = re.compile(r'^[0-9]{8}-[0-9]{6}-[a-z0-9]{3,12}$')
VIDEO = re.compile(r'\.(mkv|mp4|m2ts|avi|m4v|ts)$', re.I)
LIBELLES = {'IMAX': 'Autre version : IMAX', 'VF': 'Version avec piste française', 'longue': 'Autre version : version longue'}
SIMULER = True


def L(m):
    ligne = time.strftime('%Y-%m-%d %H:%M:%S ') + m
    print(ligne, flush=True)
    if not SIMULER:
        try:
            with open(JOURNAL, 'a') as f:
                f.write(ligne + '\n')
        except OSError:
            pass


def lire(p, defaut):
    try:
        return json.load(open(p))
    except (OSError, ValueError):
        return defaut


def ecrire(p, d, mode=0o644):
    if SIMULER:
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, mode)
    os.replace(tmp, p)


def vers_hote(p):
    for c, h in HOTE:
        if p and (p == c or p.startswith(c + '/')):
            return h + p[len(c):]
    return p


def vers_conteneur(p):
    for c, h in HOTE:
        if p and (p == h or p.startswith(h + '/')):
            return c + p[len(h):]
    return p


def empreinte(p):
    """Empreinte du fichier PRINCIPAL sans l'ouvrir (lstat : un lien n'est pas suivi) : inode, taille, date, cible du lien."""
    try:
        s = os.lstat(p)
    except OSError:
        return None
    return {'ino': s.st_ino, 'taille': s.st_size, 'mtime': int(s.st_mtime), 'lien': os.readlink(p) if os.path.islink(p) else None}


def fiche_radarr(m):
    mf = m.get('movieFile') or {}
    return {'id': m.get('id'), 'path': m.get('path'), 'fichier_id': mf.get('id'), 'fichier': mf.get('relativePath'), 'taille': mf.get('size'),
            'monitored': m.get('monitored'), 'profil': m.get('qualityProfileId'), 'hasFile': m.get('hasFile')}


def version_de(t, mesures):
    """Ce que l'ANCIENNE version a en propre (mesuré, retours-mesures.json de a-choisir) : 'IMAX' | 'longue' | 'VF' | None."""
    m = (mesures or {}).get(t.get('id')) or {}
    if not m.get('ancien') or not m.get('nouveau'):
        return None
    a, n = m['ancien'], m['nouveau']
    if 'imax' in (a.get('edition') or '') and 'imax' not in (n.get('edition') or ''):
        return 'IMAX'
    if 'longue' in (a.get('edition') or '') and 'longue' not in (n.get('edition') or ''):
        return 'longue'
    if 'fre' in (a.get('langues') or []) and 'fre' not in (n.get('langues') or []) and a.get('vo') != 'fre':
        return 'VF'
    return None


def fichiers_anciens(t):
    """[(chemin dans la corbeille)] : la vidéo d'origine du ticket et ses fichiers de même nom (.srt, .nfo...)."""
    for a in t.get('actuelles') or []:
        nom = os.path.basename((a.get('nom') or '').strip())
        if not nom:
            continue
        for p in glob.glob(CORBEILLE + '/*/' + glob.escape(nom)):
            base = os.path.splitext(nom)[0]
            d = os.path.dirname(p)
            return [p] + sorted(os.path.join(d, f) for f in os.listdir(d) if f != nom and f.startswith(base + '.') and not VIDEO.search(f))
    return []


def libre_go(p):
    s = os.statvfs(p)
    return s.f_bavail * s.f_frsize / 1e9


def seuil_go():
    try:
        sys.path.insert(0, os.path.dirname(ICI))
        import seuils_espace
        return float(seuils_espace.pool_arret_go('qualite'))
    except Exception:
        return 800.0


def plan_pour(t, radarr, mesures, films_radarr, registre, version_demandee=None):
    """Plan (dict) ou refus (str) pour un ticket « Choisir la version » fini. version_demandee (IMAX | VF | longue) : celle de la carte
    « Garder les deux », quand les deux fichiers n'ont pas encore été mesurés ; la mesure, si elle existe, l'emporte."""
    if t.get('action') != 'prendre' or t.get('genre') != 'movie' or t.get('etat') != 'fini':
        return 'ticket non fini ou pas un film'
    if any(x.get('ticket') == t['id'] and x.get('etat') == 'en-place' for x in registre.values()):
        return 'déjà gardée à côté'
    ver = version_de(t, mesures) or (version_demandee if version_demandee in LIBELLES else None)
    if not ver:
        return "l'ancienne version n'a ni édition ni VF en propre (mesuré) : rien à garder"
    fs = fichiers_anciens(t)
    if not fs:
        return "l'ancien fichier n'est plus dans la corbeille"
    video = fs[0]
    if os.path.islink(video):
        return "l'ancienne version est un lien vers le débrideur : non pris en charge (v1, fichiers réels seulement)"
    m = radarr('GET', '/movie/%d' % t['arr_id'])
    dossier = '%s - Version %s' % (os.path.basename((m.get('path') or '').rstrip('/')), ver)
    cible = os.path.join(FILMS_POOL, dossier)
    if os.path.lexists(cible):
        return 'le dossier cible existe déjà : %s' % cible
    cc = vers_conteneur(cible).rstrip('/') + '/'
    for f in films_radarr:                           # aucun film de Radarr ne doit avoir ce chemin (ni un chemin parent ou enfant)
        p = (f.get('path') or '').rstrip('/') + '/'
        if p.startswith(cc) or cc.startswith(p):
            return 'le dossier cible touche le dossier Radarr de « %s »' % f.get('title')
    if os.stat(os.path.dirname(video)).st_dev != os.stat(FILMS_POOL).st_dev:
        return 'corbeille et dossier des films sur deux systèmes de fichiers : il faudrait copier (refusé)'
    taille = sum(os.lstat(x).st_size for x in fs)
    principal = vers_hote((m.get('movieFile') or {}).get('path'))
    return {'ticket': t['id'], 'tmdb': t.get('tmdb'), 'radarr_id': t['arr_id'], 'titre': t.get('titre'), 'version': ver,
            'libelle': LIBELLES[ver], 'dossier': cible, 'fichiers': [{'source': x, 'cible': os.path.join(cible, os.path.basename(x)),
                                                                     'taille': os.lstat(x).st_size, 'ino': os.lstat(x).st_ino} for x in fs],
            'taille': taille, 'principal': principal, 'principal_avant': empreinte(principal), 'radarr_avant': fiche_radarr(m)}


def appliquer_plan(p, radarr):
    """Renommages (même système de fichiers) ; contrôle du principal et de Radarr avant / après. -> (ok, message)."""
    src_dir = os.path.dirname(p['fichiers'][0]['source'])
    st = os.stat(src_dir)
    os.makedirs(p['dossier'])
    os.chown(p['dossier'], st.st_uid, st.st_gid)
    os.chmod(p['dossier'], 0o775)
    faits = []
    try:
        for f in p['fichiers']:
            if os.path.lexists(f['cible']):
                raise RuntimeError('cible déjà présente : %s' % f['cible'])
            os.rename(f['source'], f['cible'])
            faits.append(f)
    except Exception as e:
        for f in reversed(faits):                    # défait ce qui a été fait, au chemin exact
            os.rename(f['cible'], f['source'])
        os.rmdir(p['dossier'])
        return False, 'interrompu et défait (%s)' % e
    ok = all(os.lstat(f['cible']).st_size == f['taille'] and os.lstat(f['cible']).st_ino == f['ino'] for f in p['fichiers'])
    princ = empreinte(p['principal']) == p['principal_avant']
    rad = fiche_radarr(radarr('GET', '/movie/%d' % p['radarr_id'])) == p['radarr_avant']
    return (ok and princ and rad), 'fichiers %s, principal %s, Radarr %s' % ('en place' if ok else 'ÉCART', 'inchangé' if princ else 'CHANGÉ',
                                                                            'inchangé' if rad else 'CHANGÉ')


def publier_page(registre):
    films = {}
    for e in registre.values():
        if e.get('etat') != 'en-place':
            continue
        v = next((f for f in e['fichiers'] if VIDEO.search(f['cible'])), None)
        films.setdefault(str(e['tmdb']), []).append({'version': e['version'], 'libelle': e['libelle'], 'radarr_id': e['radarr_id'],
                                                     'titre': e['titre'], 'taille_go': round(e['taille'] / 1e9, 1), 'depuis': e['quand'],
                                                     'fichier': vers_conteneur(v['cible']) if v else None, 'id': e['id']})
    ecrire(PAGE, {'genere': time.strftime('%Y-%m-%dT%H:%M:%S'), 'films': films})


def tickets_choisis(args):
    out = []
    for f in sorted(glob.glob(TICKETS + '/*.json')):
        t = lire(f, None)
        if not isinstance(t, dict) or not RX_TICKET.match(str(t.get('id'))):
            continue
        if args.get('ticket') and t['id'] != args['ticket']:
            continue
        if args.get('films') and int(t.get('arr_id') or 0) not in args['films']:
            continue
        out.append(t)
    return out


def garder(args, radarr=None):
    radarr = radarr or Q.Arr('radarr')
    if args.get('ticket') and not args.get('version'):      # lancé par media-garder-les-deux@<ticket> : la version vient de la décision de la carte
        pr = lire(os.environ.get('GLD_PRISES', Q.DONNEES + '/a-choisir/prises.json'), {})
        args['version'] = next((x.get('garder_les_deux') for x in pr.values() if x.get('ticket') == args['ticket'] and x.get('garder_les_deux')), None)
    registre = lire(REGISTRE, {})
    mesures = lire(RACINE + '/config/qualite/a-choisir/retours-mesures.json', {})
    films_radarr = radarr('GET', '/movie')
    plans, n = [], 0
    for t in tickets_choisis(args):
        p = plan_pour(t, radarr, mesures, films_radarr, registre, args.get('version'))
        if isinstance(p, str):
            L('%s (%s) : rien : %s' % (t.get('titre'), t['id'], p)); continue
        plans.append(p)
    total = sum(p['taille'] for p in plans)
    libre, seuil = libre_go(FILMS_POOL), seuil_go()
    for p in plans:
        L('%s : garder « %s » à côté -> %s (%d fichier(s), %.1f Go, simple renommage sur le WD ; principal %s, non touché)' % (
            p['titre'], p['libelle'], p['dossier'], len(p['fichiers']), p['taille'] / 1e9, os.path.basename(p['principal'] or '?')))
    L('WD : %.0f Go libres ; ces %.1f Go ne seront plus purgés avec la corbeille (seuil d\'arrêt %.0f Go)' % (libre, total / 1e9, seuil))
    if plans and libre < seuil:                     # renommage : le libre ne bouge pas aujourd'hui ; sous le seuil, on ne garde rien de plus
        L('REFUS : le WD est déjà sous le seuil d\'arrêt des tâches facultatives'); return 1
    if SIMULER:
        L('(simulation : rien n\'a été déplacé)'); return 0
    os.makedirs(SAUV, mode=0o700, exist_ok=True)
    shutil.copy2(REGISTRE, SAUV + '/garder-les-deux.json.avant-' + time.strftime('%H%M%S')) if os.path.exists(REGISTRE) else None
    erreurs = 0
    for p in plans:
        ok, msg = appliquer_plan(p, radarr)
        id_ = '%s-%s' % (p['tmdb'], p['version'].lower())
        registre[id_] = dict(p, id=id_, quand=time.strftime('%Y-%m-%d %H:%M:%S'), etat='en-place' if ok else 'a-verifier', controle=msg)
        L('%s : %s : %s' % (p['titre'], 'fait' if ok else 'À VÉRIFIER', msg))
        erreurs += not ok
        if ok:
            Q.ntfy('Version choisie : %s (deux versions gardées)' % p['titre'],
                   "%s : la nouvelle version reste la principale ; ton ancienne (%s) est gardée à côté, rien n'a été supprimé. Retour : "
                   "python3 -I scripts/qualite/garder-les-deux.py --retour %s" % (p['titre'], p['libelle'].lower(), id_), 2)
        ecrire(REGISTRE, registre)
    publier_page(registre)
    try:
        radarr('POST', '/command', {'name': 'RescanMovie', 'movieIds': [p['radarr_id'] for p in plans]})
    except Exception:
        pass
    return 1 if erreurs else 0


def retour(quoi, radarr=None):
    radarr = radarr or Q.Arr('radarr')
    registre = lire(REGISTRE, {})
    ids = [k for k, e in registre.items() if e.get('etat') in ('en-place', 'a-verifier') and (quoi == 'tout' or k == quoi)]
    if not ids:
        L('retour : rien à défaire (%s)' % quoi); return 1
    for k in ids:
        e = registre[k]
        L('%s : retour de « %s » : %d fichier(s) remis à leur chemin exact dans la corbeille' % (e['titre'], e['libelle'], len(e['fichiers'])))
        if SIMULER:
            continue
        for f in e['fichiers']:
            if os.path.lexists(f['source']):
                L('  REFUS : %s existe déjà dans la corbeille' % f['source']); return 1
        for f in e['fichiers']:
            os.makedirs(os.path.dirname(f['source']), exist_ok=True)
            os.rename(f['cible'], f['source'])
        try:
            os.rmdir(e['dossier'])
        except OSError:
            L('  dossier %s laissé (pas vide)' % e['dossier'])
        e.update(etat='retire', retire=time.strftime('%Y-%m-%d %H:%M:%S'))
        ecrire(REGISTRE, registre)
    publier_page(registre)
    return 0


def verifier(sonde=False, radarr=None):
    radarr = radarr or Q.Arr('radarr')
    registre = lire(REGISTRE, {})
    P = None
    if sonde:
        s = importlib.util.spec_from_file_location('pm', ICI + '/pistes_mesure.py'); P = importlib.util.module_from_spec(s); s.loader.exec_module(P)
    ko = 0
    for k, e in registre.items():
        if e.get('etat') != 'en-place':
            continue
        manque = [f['cible'] for f in e['fichiers'] if not os.path.lexists(f['cible']) or os.lstat(f['cible']).st_size != f['taille']]
        m = radarr('GET', '/movie/%d' % e['radarr_id'])
        princ = vers_hote((m.get('movieFile') or {}).get('path'))
        lignes = ['%s : %s' % (e['titre'], e['libelle']), 'fichiers %s' % ('présents, même taille' if not manque else 'MANQUANTS : %s' % manque)]
        lignes.append('principal %s' % ('inchangé' if empreinte(princ) == e['principal_avant'] and princ == e['principal'] else 'a changé (montée de qualité ou retour : normal si voulu)'))
        if sonde and not manque:
            v = next(f['cible'] for f in e['fichiers'] if VIDEO.search(f['cible']))
            for nom, chemin in (('seconde', vers_conteneur(v)), ('principale', vers_conteneur(princ) if not os.path.islink(princ) else os.readlink(princ))):
                r = P.mesurer(chemin, 0)
                ok = not r.get('erreur') and r.get('video')
                lignes.append('%s %s' % (nom, ('lue : %dx%d, %d piste(s) son, %s' % (r['video'][0]['w'], r['video'][0]['h'], len(r.get('audio') or []),
                                                                           ', '.join(sorted({a['langue'] for a in r.get('audio') or []}))))
                                          if ok else 'ILLISIBLE (%s)' % r.get('erreur')))
                ko += not ok
        ko += bool(manque)
        L(' ; '.join(lignes))
    return 1 if ko else 0


def main(a):
    global SIMULER
    if '--etat' in a:
        print(json.dumps({k: {x: e.get(x) for x in ('titre', 'version', 'etat', 'dossier', 'quand')} for k, e in lire(REGISTRE, {}).items()},
                         ensure_ascii=False, indent=1)); return 0
    SIMULER = '--appliquer' not in a and not ('--retour' in a and '--simuler' not in a)
    if '--verifier' in a:
        SIMULER = False
        return verifier('--sonde' in a)
    if '--retour' in a:
        return retour(a[a.index('--retour') + 1])
    if not ({'--simuler', '--appliquer'} & set(a)):
        print(__doc__); return 2
    args = {}
    if '--ticket' in a:
        args['ticket'] = a[a.index('--ticket') + 1]
    if '--version' in a:
        args['version'] = a[a.index('--version') + 1]
    if '--films' in a:
        args['films'] = {int(x) for x in a[a.index('--films') + 1].split(',') if x.strip().isdigit()}
    if not ({'ticket', 'films'} & set(args)):
        print('préciser --ticket <id> ou --films <ids Radarr> (rien de global : b6_garder_les_deux reste « coupe »)'); return 2
    return garder(args)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
