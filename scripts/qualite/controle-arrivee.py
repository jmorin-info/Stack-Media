#!/usr/bin/env python3
"""controle-arrivee.py (coherence-20261225) : contrôle APRÈS arrivée des prises qui ne sont pas passées par la mesure avant prise
(demandes de la page, Radarr / Sonarr en direct, tout import dont la release n'est pas dans config/qualite/mesure-avant-prise/mesures.jsonl).

Pour chaque import récent : ce que le NOM promettait (Dolby Vision et son profil, Atmos, TrueHD, DTS-HD / DTS:X, résolution) contre la
MESURE du fichier arrivé (pistes_mesure.py : TOUTES les pistes vidéo, RPU compris, et TOUTES les pistes son, VO d'abord).
  - promesse tenue : noté dans l'état, rien d'autre ;
  - promesse manquante : une ligne au bilan (« Promesse non tenue : … », classe B) et, pour un film, mise en TÊTE de la file des remux
    (config/qualite/file-remux.json, prio 0, état « attente ») : la recherche s'y fait sous le budget des indexeurs, avec mesure avant prise ;
  - mesure impossible : JAMAIS « ok » ; nouvel essai au passage suivant, au 3e échec une ligne « Remplacement à vérifier » au bilan.
Rien n'est supprimé ni remplacé ici ; aucune requête d'indexeur ; lecture des fichiers en lecture seule (conteneur sans réseau).
Ne tourne jamais de 03:00 à 04:59 (passages de nuit de la file des remux et des versions à choisir).

usage : python3 -I controle-arrivee.py --simuler | --appliquer [--heures N] [--max N]
        python3 -I controle-arrivee.py --retour      (remet file-remux.json d'avant le dernier passage appliqué)
"""
import subprocess
import datetime, fcntl, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
import pistes_mesure as P
import image_origine as IO

ETAT = Q.DONNEES + '/controle-arrivee.json'
JOURNAL = Q.DONNEES + '/controle-arrivee.log'
FILE_REMUX = P.FILE_REMUX
VERROU = P.VERROU
MAP_JOURNAL = Q.DONNEES + '/mesure-avant-prise/mesures.jsonl'
ESSAIS_MAX = 3
HEURES_INTERDITES = (3, 4)
A_VERIFIER = ('dv', 'atmos', 'truehd', 'dtshd', 'dtsx', 'dtsma', 'vf2')   # lexique-equipes-20261225 : + DTS-HD MA, VF2


def L(m):
    Q.log(m, JOURNAL)


def charger(chemin, defaut):
    try:
        return json.load(open(chemin))
    except (OSError, ValueError):
        return defaut


def ecrire(chemin, obj):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)


def hashes_mesures(chemin=None):
    chemin = chemin or MAP_JOURNAL
    out = set()
    try:
        for ligne in open(chemin):
            try:
                h = (json.loads(ligne).get('hash') or '').lower()
            except ValueError:
                continue
            if h:
                out.add(h)
    except OSError:
        pass
    return out


def a_controler(promesse):
    """Seules les promesses que la mesure peut trancher déclenchent une lecture (DV, son objet / sans perte, 4K)."""
    return any(promesse.get(k) for k in A_VERIFIER) or promesse.get('res') == 2160


def ligne_ecarts(titre, ecarts, film, clos=None):
    if clos:
        titre = '%s : le remplacement n° %d avait été clos « ok » à tort' % (titre, clos)
    suite = ' ; remis en tête de la file des remux (recherche sous budget, mesure avant prise ; rien supprimé)' if film else \
            ' (épisode : pas de file des remux pour les séries ; rien supprimé)'
    return '%s : %s%s' % (titre, ' ; '.join(ecarts), suite)


def juger(nom, mesure, vo):
    """-> ('ok' | 'ecart' | 'a-mesurer', écarts, résumé). Une mesure absente ou en erreur ne conclut JAMAIS « ok »."""
    if not mesure or mesure.get('erreur') or not mesure.get('video'):
        return 'a-mesurer', [], 'mesure impossible : ' + str((mesure or {}).get('erreur') or 'aucune piste vidéo lue')[:120]
    ecarts = P.comparer(P.promesses(nom), mesure, vo)
    dv, prof = P.dolby_vision(mesure)
    s = P.son_vo(mesure, vo)
    v0 = mesure['video'][0]
    resume = '%dx%d, DV %s%s, son VO %s' % (v0['w'], v0['h'], {'principal': 'lu', 'separe': 'piste séparée', 'aucun': 'absent'}[dv],
                                         (' ' + prof) if prof else '', s['libelle'] if s else '?')
    return ('ecart' if ecarts else 'ok'), ecarts, resume


def juger_image(verdict, ecarts, resume, m, orig):
    """image-origine-20261225 (règle de jmorin du 25/12) : animés et dessins animés : l'image doit être au format d'ORIGINE de l'œuvre
    (config/qualite/animes-format-origine.json). Recadrée, étirée ou avec bandes incrustées -> écart ; mesure impossible -> rien conclu."""
    v, phrase = IO.verdict(m, orig)
    resume = '%s, image d\'origine : %s' % (resume, v.replace('etabli', 'établi').replace('recadree', 'recadrée').replace('etiree', 'étirée'))
    if v in ('recadree', 'etiree', 'bandes'):
        return 'ecart', ecarts + ['image : ' + phrase], resume
    return verdict, ecarts, resume


def mesurer_image(chemin):
    return IO.mesurer(chemin)


def clos_a_tort(imp, fid, est_film, db):
    """N° du remplacement de ce fichier clos « ok » (sans mesure, avant coherence-20261225), ou None."""
    if not est_film:
        return None
    r = db.execute("SELECT id FROM remplacements WHERE film_id=? AND nouveau_fichier_id=? AND statut='ok' ORDER BY id DESC", (imp['id'], fid)).fetchone()
    return r[0] if r else None


def imports_radarr(radarr, depuis):
    out = []
    for r in radarr('GET', '/history/since?date=%s&eventType=3' % depuis) or []:
        if r.get('movieId'):
            out.append({'service': 'radarr', 'id': r['movieId'], 'nom': r.get('sourceTitle') or '', 'hash': (r.get('downloadId') or '').lower(),
                        'chemin': (r.get('data') or {}).get('importedPath') or '', 'date': r.get('date')})
    return out


def imports_sonarr(sonarr, depuis):
    out = []
    for r in sonarr('GET', '/history/since?date=%s&eventType=3' % depuis) or []:
        if r.get('episodeId'):
            out.append({'service': 'sonarr', 'id': r['episodeId'], 'serie': r.get('seriesId'), 'nom': r.get('sourceTitle') or '',
                        'hash': (r.get('downloadId') or '').lower(), 'chemin': (r.get('data') or {}).get('importedPath') or '', 'date': r.get('date')})
    return out


def fichier_actuel(arr, imp, cache):
    """(chemin, fichier_id, titre, vo, duree_min, film?) du fichier en place, ou None s'il a été remplacé depuis l'import."""
    if imp['service'] == 'radarr':
        f = arr['radarr']('GET', '/movie/%d' % imp['id'])
        mf = f.get('movieFile') or {}
        if not f.get('hasFile') or os.path.basename(mf.get('path', '')) != os.path.basename(imp['chemin']):
            return None
        vo = Q.code_langue((f.get('originalLanguage') or {}).get('name'))
        return mf['path'], mf['id'], '%s (%s)' % (f['title'], f.get('year')), vo, f.get('runtime'), True
    ep = arr['sonarr']('GET', '/episode/%d' % imp['id'])
    if not ep.get('hasFile') or not ep.get('episodeFileId'):
        return None
    ef = arr['sonarr']('GET', '/episodefile/%d' % ep['episodeFileId'])
    if os.path.basename(ef.get('path', '')) != os.path.basename(imp['chemin']):
        return None
    if imp['serie'] not in cache:
        cache[imp['serie']] = arr['sonarr']('GET', '/series/%d' % imp['serie'])
    s = cache[imp['serie']]
    vo = Q.code_langue((s.get('originalLanguage') or {}).get('name'))
    return ef['path'], ef['id'], '%s S%02dE%02d' % (s.get('title'), ep.get('seasonNumber', 0), ep.get('episodeNumber', 0)), vo, s.get('runtime'), False


def passage(simuler, heures=30, maxi=12, arr=None, mesurer=None, notifier=None, maintenant=None, db=None):
    t = maintenant or datetime.datetime.now()
    if t.hour in HEURES_INTERDITES and not os.environ.get('CONTROLE_ARRIVEE_TOUTE_HEURE'):
        print('03:00-04:59 : passages de nuit, rien'); return {}
    arr = arr or {'radarr': Q.Arr('radarr'), 'sonarr': Q.Arr('sonarr')}
    mesurer = mesurer or P.mesurer
    notifier = notifier or Q.ntfy
    etat = charger(ETAT, {'vus': {}, 'paquets': {}})
    etat.setdefault('vus', {}); etat.setdefault('paquets', {})
    depuis = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=heures)).strftime('%Y-%m-%dT%H:%M:%SZ')
    mesures_map = hashes_mesures()
    imps = []
    for svc, f in (('radarr', imports_radarr), ('sonarr', imports_sonarr)):
        try:
            imps += f(arr[svc], depuis)
        except Exception as ex:
            L('%s : historique illisible (%s)' % (svc, type(ex).__name__))
    bilan = {'controles': 0, 'ok': 0, 'ecarts': 0, 'a_mesurer': 0, 'mesures_avant_prise': 0, 'remplaces': 0, 'sans_promesse': 0}
    cache, lus = {}, 0
    db = db if db is not None else Q.base()
    for imp in sorted(imps, key=lambda x: x.get('date') or '', reverse=True):      # les plus récents d'abord (passage plafonné)
        if imp['hash'] and imp['hash'] in mesures_map:
            bilan['mesures_avant_prise'] += 1; continue
        prom = P.promesses(imp['nom'])
        try:
            fa = fichier_actuel(arr, imp, cache)
        except Exception as ex:
            L('%s %s : fiche illisible (%s)' % (imp['service'], imp['id'], type(ex).__name__)); continue
        if fa is None:
            bilan['remplaces'] += 1; continue
        chemin, fid, titre, vo, duree, est_film = fa
        cle = '%s:%s' % (imp['service'], fid)
        vu = etat['vus'].get(cle) or {}
        if vu.get('verdict') in ('ok', 'ecart', 'sans-promesse', 'abandon'):
            continue
        regle_image = imp['service'] == 'sonarr' and IO.origine(imp.get('serie')).get('format') in IO.RAPPORTS   # image-origine-20261225
        if not a_controler(prom) and not regle_image:
            bilan['sans_promesse'] += 1
            if not simuler:
                etat['vus'][cle] = {'titre': titre, 'nom': imp['nom'], 'verdict': 'sans-promesse', 'date': Q.horodatage()}
            continue
        paquet = imp['hash'] and etat['paquets'].get(imp['hash'])      # saison en paquet : une mesure pour le paquet (même nom, même promesse)
        if paquet and imp['service'] == 'sonarr':
            verdict, ecarts, resume = paquet['verdict'], paquet['ecarts'], paquet['resume'] + ' (mesure du paquet)'
        else:
            if lus >= maxi:
                continue
            lus += 1
            m = mesurer(chemin, duree)
            verdict, ecarts, resume = juger(imp['nom'], m, vo)
            if regle_image and verdict != 'a-mesurer':
                verdict, ecarts, resume = juger_image(verdict, ecarts, resume, mesurer_image(chemin), IO.origine(imp.get('serie')))
            if imp['service'] == 'sonarr' and imp['hash'] and verdict != 'a-mesurer' and not simuler:
                etat['paquets'][imp['hash']] = {'verdict': verdict, 'ecarts': ecarts, 'resume': resume, 'date': Q.horodatage()}
        bilan['controles'] += 1
        L('%s %s : %s ; %s%s' % (cle, titre, verdict, resume, (' ; ' + ' ; '.join(ecarts)) if ecarts else '') + (' [simulation]' if simuler else ''))
        print('%-8s %-45s %s%s' % (verdict, titre[:45], resume, (' | ' + ' ; '.join(ecarts)) if ecarts else ''))
        entree = {'titre': titre, 'nom': imp['nom'], 'verdict': verdict, 'resume': resume, 'ecarts': ecarts, 'date': Q.horodatage(),
                  'essais': (vu.get('essais') or 0) + (verdict == 'a-mesurer')}
        if verdict == 'ok':
            bilan['ok'] += 1
        elif verdict == 'a-mesurer':
            bilan['a_mesurer'] += 1
            if entree['essais'] >= ESSAIS_MAX:
                entree['verdict'] = 'abandon'
                if not simuler:
                    notifier('Remplacement à vérifier : ' + titre, '%s : arrivé mais illisible pour la mesure après %d essais (%s). '
                             'Rien conclu, rien supprimé.' % (titre, ESSAIS_MAX, resume), 3, 'mag', categorie='probleme')
        else:
            bilan['ecarts'] += 1
            clos = clos_a_tort(imp, fid, est_film, db)
            texte = ligne_ecarts(titre, ecarts, est_film, clos)
            if est_film:
                if not P.en_tete_file_remux(imp['id'], titre, '; '.join(ecarts), simuler, origine='controle-arrivee'):
                    L('%s : file des remux tenue par un autre traitement : réessai au passage suivant' % cle)
                    continue                                   # rien noté : tout est refait au passage suivant
                entree['file_remux'] = 'tete'
            if clos:
                entree['remplacement_corrige'] = clos
                if not simuler:
                    db.execute("UPDATE remplacements SET statut='ALERTE', detail=COALESCE(detail,'') || ? WHERE id=?",
                               (' | corrigé %s (controle-arrivee) : clos « ok » à tort, %s' % (Q.horodatage(), '; '.join(ecarts)), clos)); db.commit()
            if not simuler:
                notifier('Promesse non tenue : ' + titre, texte, 3, 'mag', categorie='probleme', **(Q.options_film_id(imp['id']) if est_film else {}))
        if not simuler:
            etat['vus'][cle] = entree
    if not simuler:
        etat['dernier_passage'] = Q.horodatage()
        ecrire(ETAT, etat)
    L('passage %s : %s' % ('simulé' if simuler else 'appliqué', json.dumps(bilan, ensure_ascii=False)))
    print(json.dumps(bilan, ensure_ascii=False))
    return bilan


def retour():
    s = P.SAUVE_FILE
    if not os.path.exists(s):
        print('rien à remettre'); return
    lock = open(VERROU, 'a'); fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        ecrire(FILE_REMUX, charger(s, {'films': []}))
        print('file-remux.json remis tel qu\'avant le dernier passage appliqué')
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)


def main():
    a = sys.argv[1:]
    def opt(n, d):
        return int(a[a.index(n) + 1]) if n in a else d
    if '--retour' in a:
        retour(); return
    if '--appliquer' in a:
        try:
            os.nice(15)
        except OSError:
            pass
        passage(False, opt('--heures', 30), opt('--max', 12))
        try:                                       # lexique-equipes-20261225 : pastilles d'équipe recalculées (affichage seulement)
            subprocess.run([sys.executable, '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'equipes-publier.py'), '--appliquer'],
                           capture_output=True, timeout=120)
            for fic, scr in (('series-releve.json', 'series-releve.py'),           # series-nouveautes-20261225 (A1, A2) : relevé par saison
                             ('mediatheque-filtres.json', 'mediatheque-filtres.py')):   # maquettes du 25/12 : filtres, dates des demandes
                sr = Q.RACINE + '/config/demandes/data/qualite/' + fic
                if not os.path.exists(sr) or time.time() - os.path.getmtime(sr) > 6 * 3600:
                    subprocess.run([sys.executable, '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), scr), '--appliquer'],
                                   capture_output=True, timeout=900)
            no = Q.DONNEES + '/noms-origine.json'
            if not os.path.exists(no) or time.time() - os.path.getmtime(no) > 20 * 3600:     # une fois par jour suffit
                subprocess.run([sys.executable, '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'noms-origine.py'), '--appliquer'],
                               capture_output=True, timeout=900)     # nom d'origine et équipe de chaque fichier importé
        except Exception:
            pass
        return
    if '--simuler' in a:
        passage(True, opt('--heures', 30), opt('--max', 12)); return
    print('modes : --simuler | --appliquer [--heures N] [--max N] | --retour')
    sys.exit(2)


if __name__ == '__main__':
    main()
