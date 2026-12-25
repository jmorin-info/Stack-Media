#!/usr/bin/env python3
"""repli-demandes.py : films demandes et introuvables -> nouvelle recherche reguliere et REPLI PROGRESSIF
(22/12/2026, chantier demandes-introuvables-20261222, demande de jmorin : « mieux vaut une version correcte maintenant,
remplacee plus tard par une meilleure, que rien du tout »).

Constat : Radarr ne cherche un film qu'a l'ajout ; ensuite il n'ecoute que le RSS (nouvelles sorties). Une release ecartee
parce qu'elle n'etait pas en cache AllDebrid n'est donc jamais retentee quand elle y entre, et un film dont la seule version
en cache est « hors profil » (trop petite, groupe note LQ) reste « Introuvable » indefiniment.

Pour chaque film du pool AllDebrid surveille, sans fichier, sorti en video, pas dans la file, ajoute depuis au moins 6 h,
au plus une recherche toutes les 12 h (budget des indexeurs respecte) :
  niveau 0 (des 6 h)  : nouvelle recherche ; la meilleure release ACCEPTEE par le profil et en cache est prise.
  niveau 1 (des 24 h) : si aucune : la meilleure release EN CACHE (infohash verifie, aucune prise gaspillee) ecartee
                        seulement pour des raisons « de confort » : taille sous le minimum, groupe note LQ / FR LQ,
                        x265 en 1080p, qualite hors du profil (720p WEB, HDTV 1080p, remux), sources sans seeders,
                        liste noire « hors cache » levee de fait. Langues : regles strictes de jmorin (VO ou MULTi ou
                        VOSTFR ; film francais en VF ; anime avec japonais ; dessin anime en MULTi).
  niveau 2 (des 72 h) : idem, et le niveau suivant des regles de langue : VF seule acceptee pour un film etranger
                        (dernier recours de la regle), VO seule pour un dessin anime. Film francais : toujours la VF.
Jamais : CAM/TS/screener, SD (480p/576p, DVD), BR-DISK, 3D, extras, doublage micro, versions karaoke / noir et blanc,
upscale, HDR genere ; jamais une release absente du cache AllDebrid (telechargement par le debrideur uniquement).
Le film reste surveille avec son profil : Radarr (RSS) et l'audit hebdomadaire continuent de chercher une meilleure version,
et ce script la recherche aussi une fois par 24 h (SUIVI : seule une release acceptee par le profil, donc une vraie mise a
niveau, est alors prise ; le suivi s'arrete quand le fichier de repli a ete remplace). Notification ntfy a chaque version de repli.

Modes : --simuler [--films ID,ID [--niveau N]] (rien n'est pris) | --appliquer [--films ID,ID [--niveau N]] | --etat | --retour (arrete la
minuterie ; aucun fichier n'est supprime). Etat : config/qualite/repli.json ; journal : config/qualite/repli.log.
Aucun secret affiche (cles lues par qualite_lib). Lancer avec python3 -I.
"""
import datetime, fcntl, json, os, subprocess, sys, time, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import qualite_lib as Q
import ameliorer as A

ETAT = Q.DONNEES + '/repli.json'
JOURNAL = Q.DONNEES + '/repli.log'
RACINE_POOL = '/data/library/movies'
PROFIL_LOCAL = 10
DELAI_RECHERCHE_H = 6
INTERVALLE_H = 12
NIVEAU1_H = 24
NIVEAU2_H = 72
MAX_FILMS_PASSE = 4
MAX_PRISES_FILM = 2              # tentatives d'envoi par film et par passage
QUALITES_OK = {'HDTV-720p', 'WEBDL-720p', 'WEBRip-720p', 'Bluray-720p', 'HDTV-1080p', 'WEBDL-1080p', 'WEBRip-1080p', 'Bluray-1080p',
               'Remux-1080p', 'WEBDL-2160p', 'WEBRip-2160p', 'Bluray-2160p', 'Remux-2160p'}
PROSCRITS = {'3D', 'AV1', 'Black and White Editions', 'BR-DISK', 'Extras', 'Generated Dynamic HDR', 'Line/Mic Dubbed',
             'Sing-Along Versions', 'Upscaled', 'Anime Raws', 'Anime LQ Groups'}
# un score sous le minimum vient alors des seuls formats toleres (les PROSCRITS sont ecartes avant) : LQ, FR LQ, x265 HD, langue
REJETS_TOLERES = ('smaller than minimum', 'is not wanted in profile', "below Movie's profile minimum", 'Not enough seeders',
                  'Contains these ignored terms')


def log(m, ecrire=True):
    ligne = '%s %s' % (Q.horodatage(), m)
    print(ligne)
    if ecrire:
        with open(JOURNAL, 'a') as f:
            f.write(ligne + '\n')


def lire_etat():
    try:
        return json.load(open(ETAT))
    except (OSError, ValueError):
        return {}


def ecrire_etat(e):
    tmp = ETAT + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(e, f, indent=1, ensure_ascii=False)
    os.replace(tmp, ETAT)
    publier_pwa(e)


# design-20261222 : instantané minimal pour la page « Mes demandes » (badge « Version de repli : une meilleure est recherchée ») ;
# config/qualite n'est pas monté dans le conteneur media-demandes. Identifiants Radarr seulement, aucun secret. Échec sans effet.
SORTIE_PWA = Q.RACINE + '/config/demandes/data/repli-pwa.json'


def publier_pwa(e):
    try:
        films = {k: {'repli': True, 'depuis': (v.get('pris') or {}).get('date', '')} for k, v in e.items()
                 if (v.get('pris') or {}).get('groupe') == 'repli' and not v.get('remplacee')}
        tmp = SORTIE_PWA + '.tmp'
        with open(tmp, 'w') as f:
            json.dump({'maj': time.strftime('%Y-%m-%dT%H:%M:%S'), 'films': films}, f, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, SORTIE_PWA)
    except OSError:
        pass


def age_h(iso):
    try:
        t = datetime.datetime.strptime(iso[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return 0.0
    return (datetime.datetime.now(datetime.timezone.utc) - t).total_seconds() / 3600


def maintenant_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def films_cibles(radarr, ids=None, suivis=None):
    """Films sans fichier a chercher, plus les films SUIVIS (version de repli en place : on cherche la version conforme)."""
    file_ = radarr('GET', '/queue?pageSize=1000&includeUnknownMovieItems=false') or {}
    en_file = {q.get('movieId') for q in file_.get('records', [])}
    sortie = []
    for f in radarr('GET', '/movie') or []:
        if ids and f['id'] not in ids:
            continue
        suivi = (suivis or {}).get(f['id'])
        if suivi is not None and f.get('hasFile'):
            # la version de repli a-t-elle deja ete remplacee (autre fichier) ? alors le suivi s'arrete
            fid = (f.get('movieFile') or {}).get('id')
            if suivi and fid != suivi:
                continue
        elif f.get('hasFile'):
            continue
        if not f.get('monitored') or not f.get('isAvailable') or f['id'] in en_file:
            continue
        if f.get('qualityProfileId') == PROFIL_LOCAL or not (f.get('path') or '').startswith(RACINE_POOL + '/'):
            continue
        sortie.append(f)
    return sortie


def rang_langue(film, r, niveau):
    """(acceptable, rang) selon les regles de jmorin. rang : 2 MULTi/VOSTFR, 1 VO seule, 0 VF seule (dernier recours)."""
    orig = Q.code_langue((film.get('originalLanguage') or {}).get('name'))
    cand, inconnu = Q.langues_candidat(r)
    if inconnu or not cand:
        cand = cand | {orig}
    vostfr = 'VOSTFR' in r['title'].upper() or 'SUBFRENCH' in r['title'].upper()
    multi = 'fre' in cand and len(cand) >= 2
    rang = 2 if (multi or vostfr) else (1 if orig in cand else 0)
    ok, _ = Q.langue_ok(film, set(), r)          # niveau 1 : regles strictes (VO/MULTi ; VF pour un film francais...)
    if ok:
        return True, rang
    if niveau < 2:
        return False, rang
    if orig == 'fre':
        return 'fre' in cand, rang              # film francais : la VF, toujours
    return ('fre' in cand or orig in cand), rang  # niveau 2 : VF seule (ou VO seule d'un dessin anime) en dernier recours


def admissible(film, r, niveau):
    """Release utilisable en repli (hors verification du cache) -> (ok, motif)."""
    if r.get('protocol') != 'torrent':
        return False, 'pas un torrent'
    if (r.get('tmdbId') and r['tmdbId'] != film.get('tmdbId')) or (r.get('mappedMovieId') and r['mappedMovieId'] != film['id']):
        return False, 'autre film'
    if r['quality']['quality']['name'] not in QUALITES_OK:
        return False, 'qualite exclue (%s)' % r['quality']['quality']['name']
    noms = {c['name'] for c in r.get('customFormats', [])}
    if noms & PROSCRITS:
        return False, 'format proscrit (%s)' % ', '.join(sorted(noms & PROSCRITS))
    if Q.est_allegee(r.get('title') or '') or 'Version allegee (HDLight, 4KLight, mHD)' in noms:   # reprises-indexeur-20261225 : jamais, même en repli
        return False, 'version allégée'
    for x in r.get('rejections') or []:
        if not any(t in x for t in REJETS_TOLERES):
            return False, 'refus non tolere : %s' % x[:80]
        # seul profil de release « Must not contain » de Radarr : la liste noire « hors cache » (le cache est reverifie avant la prise)
        if 'Contains these ignored terms' in x and '/^' not in x:
            return False, 'terme ignore hors liste noire automatique'
    ok, _ = rang_langue(film, r, niveau)
    if not ok:
        return False, 'langue hors regles (niveau %d)' % niveau
    return True, ''


def cle_tri(film, r, niveau):
    tier, _ = Q.tier_release(r)
    return (tier, rang_langue(film, r, niveau)[1], Q.rang_audio_release(r['title']), r.get('customFormatScore', 0), r.get('seeders') or 0)


def hashs_connus():
    """titre de release -> infohash appris par hors-cache.py (TorrentLeech : lu dans les journaux de Decypharr)."""
    try:
        e = json.load(open(Q.RACINE + '/config/hors-cache/etat.json'))
        return {v['titre']: v['hash'] for v in (e.get('liste') or {}).values() if v.get('hash')}
    except (OSError, ValueError):
        return {}


def envoyer(radarr, sonarr, film, r, simuler):
    """True si la release est partie vers Decypharr."""
    ok, g = A.quota_ok(radarr, sonarr, r['indexer'])
    if not ok:
        log('  quota de prises atteint sur %s (%s/h) : nouvel essai au prochain passage' % (r['indexer'].split(' ')[0], g), not simuler)
        return None
    okc, rc = Q.plafond_autoriser('repli-demandes', 'film', r.get('size', 0))   # socle-suite-20261224 (constat 6) : plafond commun de la nuit (demande de jmorin : classe « manuel »)
    if not okc:
        log('  %s : nouvel essai au prochain passage' % rc, not simuler)
        return None
    if simuler:
        return True
    try:
        radarr('POST', '/release', r)
        Q.plafond_noter('repli-demandes', 'film', r.get('size', 0), film.get('title', ''))
        return True
    except urllib.error.HTTPError as ex:
        if A.limite_prowlarr(ex):
            log('  limite de prises Prowlarr : nouvel essai au prochain passage')
            return None
        log('  refus a l\'envoi (HTTP %s) : %s' % (ex.code, r['title'][:90]))
        return False


def traiter(radarr, sonarr, film, e, simuler, forcer=None):
    st = e.setdefault(str(film['id']), {'titre': film['title'], 'depuis': film.get('added', '')[:19] + 'Z'})
    age = age_h(film.get('added'))
    niveau = 2 if age >= NIVEAU2_H else 1 if age >= NIVEAU1_H else 0
    if forcer is not None:
        niveau = forcer                           # --niveau N avec --films : repli demande a la main
    A.pause_recherche()
    try:
        rel = radarr('GET', '/release?movieId=%d' % film['id'], delai=300) or []
    except Exception as ex:
        log('%s : recherche impossible (%s)' % (film['title'], type(ex).__name__), not simuler)
        return
    st['derniere_recherche'] = maintenant_iso()
    if film.get('hasFile'):
        niveau = -1                               # suivi d'une version de repli : seulement une version acceptee par le profil
        st.setdefault('pris', {})['fichier_id'] = (film.get('movieFile') or {}).get('id')
    st['niveau'] = niveau
    st['resultats'] = len(rel)
    tentees = set(st.get('tentees') or [])
    approuvees = [r for r in rel if not r.get('rejected') and r.get('protocol') == 'torrent']
    relachees = []
    if niveau >= 1:
        for r in rel:
            if r.get('rejected'):
                ok, _ = admissible(film, r, niveau)
                if ok:
                    relachees.append(r)
        relachees.sort(key=lambda r: cle_tri(film, r, niveau), reverse=True)
    essais = 0
    connus = hashs_connus()
    for groupe, liste in (('profil', approuvees), ('repli', relachees)):
        for r in liste:
            h = (r.get('infoHash') or connus.get(r['title']) or '').lower()
            if h and h in tentees:
                continue
            if groupe == 'repli' and not h:
                continue                          # repli : jamais sans infohash (on ne gaspille pas de prise a l'aveugle)
            cache = Q.en_cache_alldebrid(h) if h else None
            if cache is False:
                continue
            if groupe == 'repli' and cache is not True:
                continue
            if essais >= MAX_PRISES_FILM:
                break
            essais += 1
            fait = envoyer(radarr, sonarr, film, r, simuler)
            if fait is None:
                return
            if h:
                tentees.add(h)
            if fait:
                langues = '/'.join(l['name'] for l in r.get('languages') or [])
                taille = r.get('size', 0) / 1e9
                motif = 'profil' if groupe == 'profil' else 'repli niveau %d (%s)' % (niveau, '; '.join(r.get('rejections') or [])[:160])
                log('%s%s : PRISE %s [%s, %.1f Go, %s, score %s] -> %s' % ('[simulation] ' if simuler else '', film['title'], r['title'][:90],
                    r['quality']['quality']['name'], taille, langues, r.get('customFormatScore'), motif), not simuler)
                if not simuler and groupe == 'profil' and film.get('hasFile'):
                    st['remplacee'] = maintenant_iso()   # version conforme envoyee : fin du suivi apres l'import
                elif not simuler:
                    st['pris'] = {'date': maintenant_iso(), 'release': r['title'], 'groupe': groupe, 'niveau': niveau,
                                  'qualite': r['quality']['quality']['name'], 'langues': langues, 'motif': motif}
                    st['tentees'] = sorted(tentees)
                    if groupe == 'repli':
                        Q.ntfy('%s : version de repli' % film['title'],
                               'Aucune version conforme au profil en cache depuis %d h. Prise : %s %s (%s, %.1f Go). '
                               'Une meilleure version remplacera celle-ci automatiquement des qu\'elle sera disponible.'
                               % (int(age), r['quality']['quality']['name'], langues or '?', r.get('releaseGroup') or '?', taille),
                               3, 'arrow_down_small', **Q.options_titre(film))
                return
    st['tentees'] = sorted(tentees)
    raison = ('%d resultat(s), aucun en cache AllDebrid ou conforme' % len(rel)) if rel else 'aucun resultat chez les indexeurs'
    st['raison'] = raison
    log('%s%s : niveau %d, %s' % ('[simulation] ' if simuler else '', film['title'], niveau, raison), not simuler)


def passe(simuler, ids=None, forcer=None):
    radarr, sonarr = Q.Arr('radarr'), Q.Arr('sonarr')
    e = lire_etat()
    suivis = {int(k): (v.get('pris') or {}).get('fichier_id') for k, v in e.items()
              if (v.get('pris') or {}).get('groupe') == 'repli' and not v.get('remplacee')}
    films = films_cibles(radarr, ids, suivis)
    vus = {str(f['id']) for f in films}
    for k in [k for k in e if k not in vus and (not ids or int(k) in ids)]:
        if (e[k].get('pris') or {}).get('groupe') == 'repli' and not e[k].get('remplacee'):
            log('%s : version de repli remplacee ou titre retire : fin du suivi' % e[k].get('titre'), not simuler)
        del e[k]                                   # titre arrive (version conforme), retire ou plus surveille : on oublie
    films.sort(key=lambda f: (e.get(str(f['id'])) or {}).get('derniere_recherche') or '')
    traites = 0
    for f in films:
        st = e.get(str(f['id'])) or {}
        if not ids:
            if age_h(f.get('added')) < DELAI_RECHERCHE_H:
                continue
            if st.get('derniere_recherche') and age_h(st['derniere_recherche']) < (24 if f.get('hasFile') else INTERVALLE_H):
                continue
        if traites >= MAX_FILMS_PASSE:
            break
        ok, detail = Q.budget_requetes(3, fond=True)
        if not ok:
            log('budget des indexeurs atteint (%s) : suite au prochain passage' % detail, not simuler)
            break
        if A.indexeurs_indisponibles(radarr):
            log('indexeurs suspendus par Radarr : suite au prochain passage', not simuler)
            break
        traites += 1
        traiter(radarr, sonarr, f, e, simuler, forcer)
    if not simuler:
        ecrire_etat(e)


def afficher_etat():
    e = lire_etat()
    if not e:
        print('aucun film en attente de repli')
    for k, v in sorted(e.items(), key=lambda kv: kv[1].get('depuis', '')):
        print('%-5s %-40s depuis %s niveau %s, derniere recherche %s : %s%s' % (k, v.get('titre', '')[:40], v.get('depuis', '')[:10], v.get('niveau', '-'),
              (v.get('derniere_recherche') or '-')[:16], v.get('raison', ''), ('  PRIS : ' + v['pris']['release'][:70]) if v.get('pris') else ''))


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ('--simuler', '--appliquer', '--etat', '--retour'):
        print('modes : --simuler [--films ID,ID [--niveau N]] | --appliquer [--films ID,ID [--niveau N]] | --etat | --retour')
        return 2
    if a[0] == '--etat':
        afficher_etat(); return 0
    if a[0] == '--retour':
        subprocess.run(['systemctl', 'disable', '--now', 'media-repli-demandes.timer'], check=False)
        log('retour arriere : minuterie media-repli-demandes arretee (aucun fichier supprime ; les versions prises restent, '
            'Radarr les remplacera par une meilleure). Etat conserve : %s' % ETAT)
        return 0
    ids = None
    if '--films' in a:
        ids = {int(x) for x in a[a.index('--films') + 1].split(',') if x.strip()}
    os.makedirs(Q.DONNEES, exist_ok=True)
    verrou = open(A.VERROU, 'w')                   # meme verrou qu'ameliorer.py : un seul traitement d'indexeurs a la fois
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('un autre traitement est en cours'); return 0
    forcer = int(a[a.index('--niveau') + 1]) if ('--niveau' in a and ids) else None
    passe(a[0] == '--simuler', ids, forcer)
    return 0


if __name__ == '__main__':
    sys.exit(main())
