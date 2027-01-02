#!/usr/bin/env python3
"""« Chercher une meilleure qualite » (Kodi, page web « Mes demandes ») + recherche complementaire des ANIMES japonais (14/12/2026).

Modes
  --cycle                       traite les tickets deposes par le service media-demandes (config/demandes/data/ameliorations/*.json) :
                                recherche -> envoi de la meilleure release conforme -> suivi -> notification (ntfy + toast Kodi hors lecture)
  --simuler film:ID | serie:ID[:SAISON]   idem sans RIEN ecrire (ni profil, ni grab) : affiche la decision
  --demander film:ID | serie:ID[:SAISON]  depose un ticket (comme le fait le service) puis traite
  --anime [--simuler]           recherche complementaire pour toutes les series d'animation japonaise au profil « Anime… » :
                                titres anglais / japonais romanise / francais par Prowlarr (C411 : Sonarr n'y cherche que par identifiant)
  --etat                        liste les tickets

Garde-fous (identiques a l'audit hebdomadaire des films) : release STRICTEMENT meilleure ET conforme aux langues (aucune piste VF/VO locale
perdue ; film francais = VF ; dessin anime = MULTi ; anime = japonais) ET en cache AllDebrid ; ancien fichier -> corbeille Radarr/Sonarr (Q.corbeille_jours() : 14 jours) ;
<= 7 grabs/h/indexeur prives (C411, TorrentLeech) tous services confondus (limite 9, pilote inclus) ; 1 recherche toutes les 25 s ;
packs multi-saisons refuses ; verrou fichier (un seul traitement a la fois).
"""
import base64, collections, datetime, fcntl, glob, http.client, json, os, re, socket, sqlite3, sys, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
import image_origine as IO
import choix_manuel as CM   # pwa-versions-20261222
try:                                                             # ia-autour-20261225 : la décision est DITE (journal de nuit), jamais devinée
    sys.path.append('/srv/media-stack/scripts/intelligence'); import journal_ecrire as JE
except Exception:                                                # le journal ne doit jamais empêcher la tâche de tourner
    class JE:
        decision = staticmethod(lambda *a, **k: False)

TICKETS = Q.RACINE + '/config/demandes/data/ameliorations'
JOURNAL = Q.DONNEES + '/ameliorer.log'
VERROU = Q.DONNEES + '/ameliorer.lock'
VERROU_ANIME = Q.DONNEES + '/ameliorer-anime.lock'   # vague1-20261226 : un seul passage --anime à la fois (le verrou commun est relâché pendant ses attentes)
DERNIERE_RECHERCHE = Q.DONNEES + '/ameliorer.derniere-recherche'
PAUSE_RECHERCHE = 25
SAISON_ANIME_MAX = 26               # 18/12/2026 : au-dela, pas de /release Sonarr sur une serie anime (1 recherche par episode)
COUT_ANIME_MAX = 120                # 18/12/2026 : cout cumule max (requetes estimees) des /release Sonarr pour UNE serie anime par passage
INDEXEURS_PRIVES = ('C411', 'TorrentLeech')
SEUIL_GRABS = 7                    # total (Radarr + Sonarr) par indexeur prive ; avec le pilote VF actif : 4
UID, GID = 985, 966                # media:media (le service media-demandes lit les tickets)
ACTIFS = ('demande', 'quota', 'envoye')
PROFIL_ANIME_S = 'Anime VO (MULTi/VOSTFR)'
PROFIL_ANIMATION_S = 'Animation MULTi'

def L(m): Q.log(m, JOURNAL)

# ----------------------------------------------------------------------------- outils communs
class Prowlarr:
    def __init__(self):
        self.cle = ''
        for l in open(Q.RACINE + '/secrets/prowlarr.env'):
            if l.startswith('PROWLARR__AUTH__APIKEY='): self.cle = l.rstrip('\n').split('=', 1)[1]
    def __call__(self, chemin, delai=120):
        req = urllib.request.Request('http://127.0.0.1:9696/api/v1/' + chemin, headers={'X-Api-Key': self.cle})
        with urllib.request.urlopen(req, timeout=delai) as r:
            return json.loads(r.read() or b'null')

def pause_recherche():
    """1 recherche d'indexeur toutes les 25 s, tous traitements confondus (fichier horodate)."""
    try: ecart = time.time() - os.path.getmtime(DERNIERE_RECHERCHE)
    except OSError: ecart = 1e9
    if ecart < PAUSE_RECHERCHE: time.sleep(PAUSE_RECHERCHE - ecart)
    open(DERNIERE_RECHERCHE, 'w').close()

def grabs_h(radarr, sonarr):
    """Grabs de la derniere heure par indexeur, Radarr + Sonarr (un pack de saison = 1 grab, pas 1 par episode)."""
    lim = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=62)).strftime('%Y-%m-%dT%H:%M')
    c = collections.defaultdict(set)
    for api in (radarr, sonarr):
        h = api('GET', '/history?pageSize=300&sortKey=date&sortDirection=descending&eventType=1')
        for x in h['records']:
            if x['date'] > lim:
                c[x['data'].get('indexer', '?')].add(x.get('downloadId') or x['sourceTitle'])
    return {k: len(v) for k, v in c.items()}

def quota_ok(radarr, sonarr, indexeur):
    nom = (indexeur or '').split(' ')[0]
    if nom not in INDEXEURS_PRIVES: return True, 0
    try: g = sum(v for k, v in grabs_h(radarr, sonarr).items() if k.split(' ')[0] == nom)
    except Exception: return False, 99       # historique illisible (Radarr/Sonarr occupe) : on attend plutot que de risquer un depassement
    seuil = 4 if Q.pilote_actif() else SEUIL_GRABS
    return g <= seuil, g

def limite_prowlarr(ex):
    """Vrai si l'erreur est la limite de grabs configuree dans Prowlarr (429 relayee par Radarr/Sonarr en 4xx/5xx)."""
    try: corps = ex.read()[:600].decode('utf-8', 'replace') if hasattr(ex, 'read') else str(ex)
    except Exception: corps = ''
    return getattr(ex, 'code', 0) == 429 or 'Grab Limit' in corps or 'grab limit' in corps.lower() or '429' in corps

def indexeurs_indisponibles(api):
    """Noms des indexeurs PRIVES que Radarr/Sonarr ont suspendus (limite de grabs 429, echecs) : une recherche sans eux ne prouve rien."""
    noms = set()
    try:
        for h in api('GET', '/health'):
            if h.get('source', '').startswith('IndexerStatus') or 'Indexer' in h.get('source', ''):
                noms |= {n for n in INDEXEURS_PRIVES if n in h.get('message', '')}
    except Exception:
        pass
    return noms

def profils(api):
    return {p['name']: p['id'] for p in api('GET', '/qualityprofile')}

def id_tag_anime(api):
    for t in api('GET', '/tag'):
        if t['label'] == 'anime': return t['id']
    return api('POST', '/tag', {'label': 'anime'})['id']

def est_anime_ja(t):
    g = {x.lower() for x in t.get('genres', [])}
    return bool(g & {'animation', 'anime'}) and ((t.get('originalLanguage') or {}).get('name') or '').lower() == 'japanese'

def est_dessin_anime(t):
    g = {x.lower() for x in t.get('genres', [])}
    o = ((t.get('originalLanguage') or {}).get('name') or '').lower()
    return bool(g & {'animation', 'anime'}) and o not in ('japanese', 'french', '')

def toast_kodi(titre, message):
    """Notification a l'ecran, JAMAIS pendant une lecture (en cas de doute : rien). Aucune ecriture dans la bibliotheque Kodi."""
    e = {}
    for l in open(Q.RACINE + '/secrets/apps.env'):
        if '=' in l and not l.startswith('#'):
            k, v = l.rstrip('\n').split('=', 1); e[k] = v
    auth = 'Basic ' + base64.b64encode((e.get('KODI_WEB_USER', '') + ':' + e.get('KODI_WEB_PASSWORD', '')).encode()).decode()
    def rpc(h, m, p=None):
        r = urllib.request.Request(f'http://{h}:8080/jsonrpc', data=json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': m, 'params': p or {}}).encode(),
                                   headers={'Content-Type': 'application/json', 'Authorization': auth})
        return json.load(urllib.request.urlopen(r, timeout=8)).get('result')
    if os.path.exists(Q.RACINE + '/config/BOX-ABSENTE'):   # box-absence-20261224 : box en pause d'absence, aucun toast (ntfy inchangé)
        return False
    for h in ('10.0.0.20', '10.0.0.21'):
        try:
            if rpc(h, 'Player.GetActivePlayers'): return False
            rpc(h, 'GUI.ShowNotification', {'title': titre, 'message': message, 'displaytime': 8000})
            return True
        except Exception:
            continue
    return False

def notifier(titre, message, prio=3, tags='sparkles', toast=True):
    Q.ntfy(titre, message, prio, tags)
    if toast:
        try: toast_kodi(titre, message)
        except Exception: pass

# ----------------------------------------------------------------------------- tickets
def lire_ticket(f):
    try: return json.load(open(f))
    except (OSError, ValueError): return None

def ecrire_ticket(t):
    os.makedirs(TICKETS, exist_ok=True)
    t['maj'] = int(time.time())
    err = Q.valider_ticket(t)                     # tickets-maj-20261225 : jamais un ticket que la page ne saurait pas lire
    if err:
        print('ticket %s-%s invalide, non écrit : %s' % (t.get('genre'), t.get('id'), ' ; '.join(err))); return
    f = f"{TICKETS}/{t['genre']}-{t['id']}.json"
    tmp = f + '.tmp'
    with open(tmp, 'w') as h: json.dump(t, h, ensure_ascii=False)
    os.chmod(tmp, 0o640); os.chown(tmp, UID, GID); os.replace(tmp, f)

def nouveau_ticket(genre, id_, saison=None):
    return {'genre': genre, 'id': int(id_), 'saison': saison, 'etat': 'demande', 'message': 'Recherche d\'une meilleure qualité…', 'debut': int(time.time()), 'faits': []}

def tickets_actifs():
    out = []
    for f in sorted(glob.glob(TICKETS + '/*.json')):
        t = lire_ticket(f)
        if t and t.get('etat') in ACTIFS: out.append(t)
    return out

# ----------------------------------------------------------------------------- libelles
def lib_q(qnom, res, dv='aucun', hdr='SDR'):
    """'Bluray-1080p Remux' -> '1080p Remux' ; WEBDL-2160p + DV -> '2160p WEB DV'."""
    q = qnom or ''
    m = re.search(r'(\d{3,4})p', q)
    r = f"{res}p" if res else (m.group(1) + 'p' if m else q)
    if 'remux' in q.lower(): r += ' Remux'
    elif q.lower().startswith('web'): r += ' WEB'
    elif q.lower().startswith('bluray'): r += ' Bluray'
    elif q.lower().startswith('hdtv'): r += ' HDTV'
    if dv not in ('aucun', '?', None, ''): r += ' DV'
    elif hdr in ('HDR10', 'HLG'): r += ' HDR'
    return r

def lib_film(e):
    return lib_q(e['qualite'], e['res'], e['dv'], e['hdr'])

# ----------------------------------------------------------------------------- choix de format (page « Mes demandes », ticket « format »)
# Absent ou « original » = comportement d'origine (meilleure version, strictement meilleure). « 2160p » / « 1080p » restreint la recherche
# et la sélection à cette résolution ; les autres règles (langues, jamais allégée ni réencodage, budget, plafond) restent.
FORMATS = {'2160p': 2160, '1080p': 1080}

def format_demande(t):
    """-> (hauteur ou None pour « original », erreur ou None)."""
    f = t.get('format') or 'original'
    if f == 'original': return None, None
    if f in FORMATS: return FORMATS[f], None
    return None, f'format demandé inconnu ({f})'

def hauteur_release(c):
    return int((c['rel'].get('quality') or {}).get('quality', {}).get('resolution') or 0)

def accepte_format(c, etat, hauteur):
    """Sans format (None) : strictement meilleur, comme avant. Avec un format : même résolution que demandée ; une résolution plus basse
    n'est prise QUE si le choix la demande explicitement, et jamais au prix du son servi (même garde que verdict_remplacement)."""
    if hauteur is None or hauteur >= int(etat.get('res') or 0):
        return Q.meilleur_que(c, etat)
    p = Q.perte_son(etat.get('audio'), c.get('audio'))
    return not (p and not Q.exception_son(c, etat))

# ----------------------------------------------------------------------------- FILMS (Radarr)
def traiter_film(radarr, sonarr, db, t, simuler):
    """-> (etat_ticket, message). Modifie t (avant, ancien_fichier_id, remplacement...)."""
    film = radarr('GET', f"/movie/{t['id']}")
    t['titre'] = film['title']
    hauteur, err_format = format_demande(t)
    if err_format:
        return 'refuse', f"« {film['title']} » : {err_format} : rien à faire."
    if CM.film_protege(film['id']):   # pwa-versions-20261222 : version choisie à la main (« garder mon choix ») : jamais remplacée ici
        return 'refuse', f"« {film['title']} » : tu as choisi cette version et demandé de la garder (« Choisir la version ») : rien n'est remplacé."
    if not re.match(r'^/data/(trident/films|library/movies)/', film.get('path', '')):
        return 'refuse', f"« {film['title']} » est hors de la bibliothèque (disque USB de la box ?) : rien à faire."
    etat = Q.etat_film(db, film)
    if etat is None:                       # pas de fichier : simple recherche sous le bon profil
        if hauteur:                        # choix de format : la recherche normale de Radarr ne le respecte pas ; rien n'est lancé
            return 'aucune', f"Pas de fichier pour l'instant : la recherche en {hauteur}p n'est pas lancée ici (rien n'a été envoyé)."
        if not simuler:
            prof = Q.profil_cible(film, {'quality': {'quality': {'name': 'Remux-2160p'}}})
            if est_anime_ja(film): prof = profils(radarr).get('Anime VO', prof)
            film['qualityProfileId'] = prof; film['monitored'] = True
            radarr('PUT', f"/movie/{film['id']}", film)
            radarr('POST', '/command', {'name': 'MoviesSearch', 'movieIds': [film['id']]})
        t['avant'] = 'sans fichier'; t['ancien_fichier_id'] = None
        return ('simule', 'SIMULATION : pas de fichier, recherche normale.') if simuler else ('envoye', 'Recherche lancée (aucun fichier pour l\'instant).')
    t['avant'] = lib_film(etat); t['ancien_fichier_id'] = etat['fichier_id']
    ok, d = Q.budget_requetes(4, fond=False)          # 18/12/2026 (indexeurs-debit) : jamais au-dela de 270 req/h/indexeur
    if not ok:
        L(f"  budget requetes depasse ({d}) : « {film['title']} » reporte")
        return 'quota', "Budget de recherches des indexeurs atteint : nouvel essai automatique."
    pause_recherche()
    rel = radarr('GET', f"/release?movieId={film['id']}", delai=300)
    if not rel:
        return 'quota', "Indexeurs indisponibles pour l'instant (limite de grabs atteinte ?) : nouvel essai automatique."
    cands = Q.candidats(film, etat, rel)
    orig = Q.code_langue((film.get('originalLanguage') or {}).get('name'))
    sans_langue = Q.candidats(film, dict(etat, langues={orig}), rel)
    if hauteur:
        cands = [c for c in cands if hauteur_release(c) == hauteur]
        sans_langue = [c for c in sans_langue if hauteur_release(c) == hauteur]
    meilleur, essais, indet = None, 0, False
    pas_prets, mesure_ratee = 0, ''          # vague1-20261226 : version meilleure vue mais pas en cache, ou mesure impossible : jamais « déjà la meilleure »
    for c in cands:
        if not accepte_format(c, etat, hauteur): continue     # audit-expert-integration-20261224 : un « à choisir » (son perdu...) n'arrête plus l'examen
        h = c['rel']['infoHash']
        if db.execute('SELECT 1 FROM tentatives WHERE film_id=? AND release=?', (film['id'], h)).fetchone(): continue
        essais += 1
        if essais > 6: break
        cache = Q.en_cache_alldebrid(h)
        if cache and simuler:
            meilleur = c; break                        # vague1-20261226 : --simuler n'écrit rien : ni mesure (journal, débrideur), ni tentative
        if cache:
            import mesure_avant_prise as MAP           # audit-expert-integration-20261224, lot 2 (c5_mesure_avant_prise) : mesurée avant la prise
            garder, c, motif = MAP.confirmer(film, c, etat)
            if not garder:
                L(f"  {film['title']} : {c['rel']['title'][:80]} écartée après mesure ({motif})")
                if motif.startswith('mesure impossible'):         # indisponible ou illisible : retentée plus tard ; écartée sur mesure : notée
                    mesure_ratee = mesure_ratee or motif
                else:
                    db.execute('INSERT OR IGNORE INTO tentatives VALUES (?,?,?,?)', (film['id'], h, Q.horodatage(), 'mesure : ' + motif[:60])); db.commit()
                continue
            meilleur = c; break
        indet = indet or cache is None
        pas_prets += cache is False
    if not meilleur:
        susp = indexeurs_indisponibles(radarr)
        if susp or indet:
            return 'quota', ("Indexeur suspendu (" + ', '.join(sorted(susp)) + ") : nouvel essai automatique." if susp else "Cache AllDebrid indéterminé : nouvel essai automatique.")
        if sans_langue and accepte_format(sans_langue[0], etat, hauteur) and not (cands and accepte_format(cands[0], etat, hauteur)):
            c = sans_langue[0]; qq = c['rel']['quality']['quality']
            return 'aucune', f"Une version meilleure existe ({lib_q(qq['name'], qq.get('resolution'), c['dv'])}) mais elle n'a pas toutes les pistes de langue actuelles : fichier conservé."
        ach = [(c, v[1]) for c in cands for v in [Q.verdict_remplacement(c, etat)] if v[0] == 'a-choisir']   # audit-expert-integration-20261224
        for c_, m_ in ([] if simuler else ach[:5]):                    # vague1-20261226 : rien de noté en simulation
            Q.noter_a_choisir(film, c_['rel'], m_)                     # proposée à jmorin dans la page (a-choisir.py), jamais prise ici
        for x in ([] if simuler else list(Q.DERNIERS_A_CHOISIR)[:5]):
            Q.noter_a_choisir(film, x.get('rel'), x['motif'])
        if ach:
            c, motif = ach[0]; qq = c['rel']['quality']['quality']
            return 'aucune', f"Une version est à choisir ({lib_q(qq['name'], qq.get('resolution'), c['dv'])}) : {motif} ; rien n'est pris automatiquement."
        if etat.get('allegee'):            # erreurs-optimisation-20261225 (F2) : une allégée n'est jamais « la meilleure »
            return 'aucune', f"Ta version est un encodage allégé ({t['avant']}) : rien de complet prêt tout de suite, nouvel essai le {date_reessai()}."
        if mesure_ratee or pas_prets:      # vague1-20261226 : même phrase datée que les séries (A8) ; relance_due la reprend au bout de 7 jours
            raison = (f"{pas_prets} version(s) meilleure(s) vue(s), pas prête(s)" if pas_prets else '') + \
                     (' ; ' if pas_prets and mesure_ratee else '') + (f"version meilleure non mesurée : {mesure_ratee[:90]}" if mesure_ratee else '')
            return 'aucune', f"{RIEN_DE_PRET % date_reessai()} ({t['avant']} ; {raison})"
        if hauteur:
            return 'aucune', f"Aucune version en {hauteur}p à prendre pour remplacer « {t['avant']} » : rien ne change."
        return 'aucune', f"Déjà la meilleure version disponible ({t['avant']}) : rien ne change."
    c = meilleur; r = c['rel']; qq = r['quality']['quality']
    t['apres_attendu'] = lib_q(qq['name'], qq.get('resolution'), c['dv'])
    profil = Q.profil_cible(film, r)
    if simuler:
        return 'simule', f"SIMULATION : {t['avant']} -> {t['apres_attendu']} ({r['indexer'].split(' ')[0]}) {r['title'][:80]} ; profil posé {profil} ; ancien fichier en {Q.corbeille_texte()} ; mesure avant prise non faite (simulation)."
    ok, g = quota_ok(radarr, sonarr, r['indexer'])
    if not ok:
        return 'quota', f"Attente d'un créneau : limite des indexeurs ({g} grabs/h sur {r['indexer'].split(' ')[0]})."
    okc, rc = Q.plafond_autoriser(t.get('origine') or 'ameliorer', 'film', r.get('size', 0), t.get('classe'))   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
    if not okc:
        JE.decision('qualite/ameliorer', 'laisse', 'plafond_go' if ' Go' in rc else 'plafond', 'la place ou le nombre prévus pour la nuit étaient atteints',
                    'film-%s' % film.get('tmdbId'), titre=film.get('title'), go=round(r.get('size', 0) / 1e9, 1), classe=t.get('classe'), detail=rc)
        return 'quota', rc[:1].upper() + rc[1:] + ' : nouvel essai plus tard.'
    avant = (film['qualityProfileId'], int(film['monitored']))
    film['qualityProfileId'] = profil; film['monitored'] = True
    radarr('PUT', f"/movie/{film['id']}", film)
    def revenir():
        f2 = radarr('GET', f"/movie/{film['id']}"); f2['qualityProfileId'] = avant[0]; f2['monitored'] = bool(avant[1]); radarr('PUT', f"/movie/{film['id']}", f2)
    try:
        pause_recherche()
        frais = [x for x in radarr('GET', f"/release?movieId={film['id']}", delai=300) if x.get('infoHash') == r['infoHash']]
        if not frais: revenir(); return 'echec', 'La release a disparu des indexeurs.'
        if frais[0]['rejected']: revenir(); return 'echec', 'Refusée par Radarr : ' + '; '.join(frais[0]['rejections'])[:140]
        db.execute('INSERT INTO tentatives VALUES (?,?,?,?)', (film['id'], r['infoHash'], Q.horodatage(), 'envoyee'))
        radarr('POST', '/release', frais[0])
        JE.decision('qualite/ameliorer', 'demande', 'demande' if t.get('classe') == 'manuel' else 'qualite',
                    "tu l'avais demandé" if t.get('classe') == 'manuel' else 'une meilleure version existait', 'film-%s' % film.get('tmdbId'),
                    titre=film.get('title'), go=round(frais[0].get('size', 0) / 1e9, 1), classe=t.get('classe'), detail=(r.get('title') or '')[:200])
        Q.plafond_noter(t.get('origine') or 'ameliorer', 'film', frais[0].get('size', 0), film.get('title', ''), t.get('classe'))   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
        cur = db.execute('''INSERT INTO remplacements(film_id,titre,date,statut,ancien_fichier_id,ancien_chemin,ancien_rang,ancien_langues,ancien_dv,release,release_rang,attendu_dv,
                      profil_avant,monitored_avant,profil_pose,indexeur) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (film['id'], film['title'], Q.horodatage(), 'grabbed', etat['fichier_id'], etat['chemin'], etat['tier'], '/'.join(sorted(etat['langues'])), etat['dv'],
             r['title'], c['tier'], c['dv'], avant[0], avant[1], profil, r['indexer']))
        db.commit(); t['remplacement'] = cur.lastrowid
    except Exception as ex:
        revenir()
        if limite_prowlarr(ex):
            db.execute('DELETE FROM tentatives WHERE film_id=? AND release=?', (film['id'], r['infoHash'])); db.commit()
            return 'quota', "Limite de grabs de l'indexeur atteinte (Prowlarr) : nouvel essai automatique."
        return 'echec', 'Erreur à l\'envoi : ' + type(ex).__name__
    return 'envoye', f"Envoyé : {t['avant']} -> {t['apres_attendu']} (profil {profil}, {r['indexer'].split(' ')[0]})."

def suivre_film(radarr, db, t):
    film = radarr('GET', f"/movie/{t['id']}")
    if film.get('hasFile') and film['movieFile']['id'] != t.get('ancien_fichier_id'):
        apres = lib_film(Q.etat_film(db, film))
        return 'termine', (f"Passé de {t['avant']} à {apres}" if t.get('avant') != 'sans fichier' else f"Disponible ({apres})")
    if time.time() - t['debut'] > 36 * 3600:
        return 'echec', 'Aucun import après 36 h (le contrôle des remplacements remet le profil d\'avant).'
    return 'envoye', t.get('message', '')

# ----------------------------------------------------------------------------- SERIES (Sonarr)
def tier_ep(qnom, res, mi):
    dr = (mi or {}).get('videoDynamicRangeType', '') or ''
    return Q.tier_fichier(res or 0, qnom, '8' if 'DV' in dr else 'aucun', 'HDR10' if 'HDR' in dr else 'SDR')

def etat_saison(sonarr, s, num, eps=None, fichiers=None):
    eps = eps if eps is not None else sonarr('GET', f"/episode?seriesId={s['id']}")
    fichiers = fichiers if fichiers is not None else {f['id']: f for f in sonarr('GET', f"/episodefile?seriesId={s['id']}")}
    aujourd = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d')
    tiers, locales, ids, manquants, labels, sans_st_fr = [], set(), set(), 0, [], 0
    inconnus, tiers_eps, a_venir = 0, [], 0
    hauteurs, audios = [], []            # descente de format (02/01) : résolution et son servi des fichiers de la saison
    for e in eps:
        if e['seasonNumber'] != num: continue
        if (e.get('airDateUtc') or '9')[:10] >= aujourd: a_venir += 1
        if e.get('episodeFileId') and e['episodeFileId'] in fichiers:
            f = fichiers[e['episodeFileId']]; q = f['quality']['quality']
            tiers.append(tier_ep(q['name'], q.get('resolution'), f.get('mediaInfo')))
            tiers_eps.append(tiers[-1])
            mi_f = f.get('mediaInfo') or {}
            hauteurs.append(Q.classe_resolution(mi_f.get('resolution'), q['name']))
            flux_f = mi_f.get('audioStreams') or []
            audios.append(Q.rang_audio([a.get('codec', '') for a in flux_f if 'comment' not in (a.get('title', '') or '').lower()]) if flux_f else Q.rang_audio([mi_f.get('audioCodec', '')]))
            locales |= Q.codes_fichier((f.get('mediaInfo') or {}).get('audioLanguages')); ids.add(f['id'])
            hmi = str((f.get('mediaInfo') or {}).get('resolution') or '')
            labels.append((tiers[-1], ('SD %sp (mesuré)' % hmi.split('x')[-1]) if q['name'] == 'Unknown' and 'x' in hmi else lib_q(q['name'], q.get('resolution'))))
            inconnus += (q['name'] == 'Unknown' and not ((f.get('mediaInfo') or {}).get('resolution')))   # series-nouveautes-20261225 (A8)
            if 'fre' not in Q.codes_fichier((f.get('mediaInfo') or {}).get('subtitles')): sans_st_fr += 1
        elif e.get('monitored', True) and (e.get('airDateUtc') or '9')[:10] < aujourd:
            manquants += 1
    return {'min': min(tiers) if tiers else -1.0, 'max': max(tiers) if tiers else -1.0, 'n': len(tiers), 'manquants': manquants, 'locales': locales, 'ids': ids,
            'libelle': min(labels)[1] if labels else 'aucun fichier', 'sans_st_fr': sans_st_fr, 'inconnus': inconnus,
            'tiers': tiers_eps, 'finie': a_venir == 0,
            'nb_eps': sum(1 for e in eps if e['seasonNumber'] == num),
            'res_max': max(hauteurs) if hauteurs else 0, 'audio_max': max(audios) if audios else 0}

def langue_ok_serie(s, locales, r):
    orig = Q.code_langue((s.get('originalLanguage') or {}).get('name'))
    cand, inconnu = Q.langues_candidat(r)
    if inconnu or not cand: cand = cand | {orig}
    titre = r['title']
    if re.search(r'\b(VOSTFR|SUBFRENCH|MULTI\w*)\b', titre, re.I) and orig != 'fre': cand = cand | {orig}
    multi = 'fre' in cand and len(cand) >= 2
    if orig == 'fre' and 'fre' not in cand: return False, 'série française : VF absente'
    connues = {x for x in locales if x not in ('und', 'unk', '')}
    if not connues and orig != 'fre' and not multi and orig not in cand: return False, 'langues locales inconnues : MULTi ou VO exigée'
    if 'fre' in locales and 'fre' not in cand: return False, 'perd la piste française locale'
    if orig != 'fre' and orig in locales and orig not in cand: return False, 'perd la piste VO locale'
    if est_anime_ja(s) and 'jpn' not in cand: return False, 'anime : japonais absent'
    if est_dessin_anime(s) and not multi: return False, 'dessin animé : MULTi seulement'
    return True, ''

RX_MULTI_SAISON = re.compile(r'(\bS\d{1,2}\s?[-–~+&]\s?S?\d{1,2}\b|\bSeasons?\s?\d{1,2}\s?[-–~+&]\s?\d{1,2}\b|\bSaisons?\s?\d{1,2}\s?[-–~+&]\s?\d{1,2}\b|\b(complete|integrale|intégrale|collection)\b)', re.I)
# anime-20261223 : plage EXPLICITE de saisons seulement (« Complete », « Intégrale » d'UNE saison sont jugés par /parse de Sonarr)
RX_PLAGE_SAISONS = re.compile(r'(\bS\d{1,2}\s?[-–~+&]\s?S?\d{1,2}\b|\bSeasons?\s?\d{1,2}\s?[-–~+&]\s?\d{1,2}\b|\bSaisons?\s?\d{1,2}\s?[-–~+&]\s?\d{1,2}\b)', re.I)
# sous-titres francais annonces par le nom (C411 : VOSTFR, MULTi = VF + VO sous-titree) ; jmorin : anime = audio japonais + ST francais
RX_ST_FR = re.compile(r'\b(VOSTFR|SUBFRENCH|STFR|FRENCH[ ._-]?SUBS?|MULTI(?:[ ._-]?VF[FIQ2]?)?)\b', re.I)
INDEXEURS_ANIME = ('C411', 'TorrentLeech', 'Nyaa.si')   # recherche texte Prowlarr : coût EXACT, 1 requête par nom, par page et par indexeur
PAGES_MAX = 3                                            # 100 résultats par page ; page suivante seulement si la précédente est pleine

class BudgetAtteint(Exception):
    pass

_ENVOIS = []             # (instant, indexeur) des envois de ce processus : une prise differee n'est pas encore dans l'historique de Sonarr

def noter_envoi(ix): _ENVOIS.append((time.time(), ix))

def envois_recents(ix): return sum(1 for t0, i in _ENVOIS if i == ix and time.time() - t0 < 62 * 60)

_PROW_PASSAGE = {}       # resultats Prowlarr d'un passage, par serie : une attente (budget, quota de prises) ne refait pas les requetes

def st_fr_release(titre):
    return bool(RX_ST_FR.search(titre or ''))

def candidats_serie(s, num, releases, etat_s):
    """Packs de saison UNIQUE, torrents, rattaches a la serie, langues conformes ; tries du meilleur au moins bon."""
    sortie = []
    for r in releases:
        if r.get('protocol') != 'torrent' or not r.get('infoHash'): continue
        if not r.get('fullSeason') or r.get('seasonNumber') != num: continue
        if r.get('seriesId') and r['seriesId'] != s['id']: continue
        if RX_MULTI_SAISON.search(r['title']) or any('Multi-Season' in c['name'] for c in r.get('customFormats', [])): continue
        if any(('smaller than' in x or 'larger than' in x) for x in r.get('rejections', [])): continue
        if Q.proscrite(r, (s.get('runtime') or 0) * len(etat_s.get('ids') or [])): continue   # image-origine-20261225 : allégée prouvée par le débit
        if IO.refus_nom(r.get('title'), s.get('id')): continue   # image-origine-20261225 : œuvre 4:3, sortie recadrée ou retouchée annoncée
        qn = r['quality']['quality']['name']
        if qn in ('Unknown', 'BR-DISK', 'Raw-HD', 'DVD-R', 'HDTV-2160p'): continue
        if not langue_ok_serie(s, etat_s['locales'], r)[0]: continue
        dv = Q.dv_annonce(r['title']); dv = '8' if dv == 'dv?' else dv
        hdr = 'HDR10' if Q.RX_HDR.search(r['title']) else 'SDR'
        sortie.append({'rel': r, 'tier': Q.tier_fichier(r['quality']['quality'].get('resolution', 0), qn, dv, hdr), 'dv': dv, 'score': r.get('customFormatScore', 0), 'push': False})
    o43 = IO.origine(s.get('id')).get('format') == '4:3'      # image-origine-20261225 : œuvre 4:3 : la source disque non retouchée AVANT la résolution
    sortie.sort(key=lambda c: ((IO.rang_source(c['rel']['title']) if o43 else 0), c['tier'], c['score'], c['rel'].get('seeders', 0)), reverse=True)
    return sortie

def noms_recherche(s):
    """Titre anglais, romanisation japonaise, titre francais : titre de la serie + titres alternatifs (scene/TheXEM) sans numero de saison + dossier local."""
    noms = [s['title']]
    for a in s.get('alternateTitles', []):
        if a.get('sceneSeasonNumber', -1) in (-1, None) and a.get('seasonNumber', -1) in (-1, None):
            noms.append(a['title'])
    noms.append(os.path.basename(s.get('path', '')))
    vus, out = set(), []
    for n in noms:
        n = re.sub(r'\s*\(\d{4}\)\s*$', '', n).strip()
        cle = re.sub(r'[^a-z0-9]', '', n.lower())
        if n and cle not in vus and not re.search(r'\bS\d\b|season', n, re.I):
            vus.add(cle); out.append(n)
    return out[:6]

def hash_de(x):
    if x.get('infoHash'): return x['infoHash'].lower()
    m = re.search(r'btih:([0-9a-fA-F]{40})', x.get('magnetUrl') or x.get('downloadUrl') or '')
    return m.group(1).lower() if m else None

def saison_couverte(pe, p, s, nums, etats):
    """anime-20261223 : -> numero de saison si la release couvre UNE saison entiere : pack « Sxx » (fullSeason) ou lot en numerotation absolue
    (« 054-071 ») dont les episodes reconnus par Sonarr sont tous de cette saison et la couvrent toute ; None sinon (episode isole, plusieurs saisons)."""
    if pe.get('isMultiSeason'): return None
    if pe.get('fullSeason'):
        return pe.get('seasonNumber') if pe.get('seasonNumber') in nums else None
    eps = p.get('episodes') or []
    sais = {e.get('seasonNumber') for e in eps}
    if len(eps) >= 2 and len(sais) == 1:
        n = sais.pop()
        if n in nums and len({e.get('id') for e in eps}) >= etats[n].get('nb_eps', 10 ** 6): return n
    return None

def candidats_prowlarr(sonarr, prowlarr, s, nums, indexeurs, etats, tentes, fond=True, multi=None):
    """Recherche TEXTE (noms anglais / japonais / francais) sur les indexeurs donnes ; chaque titre est analyse par Sonarr (/parse) ; -> {saison: [candidats 'push']}.
    anime-20261223 : budget commun verifie avant CHAQUE requete (cout exact : 1 par page et par indexeur ; BudgetAtteint sinon) ; pages suivantes si la page est pleine ;
    lots en numerotation absolue d'une saison acceptes ; packs multi-saisons notes dans `multi` (jamais pris : Decypharr skip_multi_season)."""
    out = collections.defaultdict(list); vus = set(); ids = {i['name'].split(' ')[0]: i for i in prowlarr('indexer')}
    for nom in noms_recherche(s):
        for ix in indexeurs:
            if ix not in ids: continue
            res, page = [], 0
            while page < PAGES_MAX:
                ok, d = Q.budget_requetes(1, fond)
                if not ok: raise BudgetAtteint(d)
                pause_recherche()
                try: lot = prowlarr('search?query=' + urllib.parse.quote(nom) + '&type=search&limit=100&offset=%d&indexerIds=%d' % (100 * page, ids[ix]['id']), delai=90) or []
                except Exception as e:
                    L(f"  prowlarr {ix} « {nom} » : echec {type(e).__name__}"); break
                res += lot; page += 1
                if len(lot) < 100: break
            L(f"  prowlarr {ix} « {nom} » : {len(res)} resultats ({page} requete(s))")
            for x in res:
                h = hash_de(x)
                if not h or h in vus or h in tentes: continue
                vus.add(h)
                if re.search(r'\bS\d{1,2}E\d{1,3}\b', x['title'], re.I) or not re.search(r'\b(S\d{1,2}|Season|Saison|\d{2,4}\s?[-–~]\s?\d{2,4}|Batch|Complete|Int[eé]grale)\b', x['title'], re.I): continue
                try: p = sonarr('GET', '/parse?title=' + urllib.parse.quote(x['title']))
                except Exception: continue
                pe, se = p.get('parsedEpisodeInfo') or {}, p.get('series') or {}
                if se.get('id') != s['id']: continue
                if RX_PLAGE_SAISONS.search(x['title']) or pe.get('isMultiSeason') or len({e.get('seasonNumber') for e in (p.get('episodes') or [])}) > 1:
                    if multi is not None: multi.append({'titre': x['title'], 'hash': h, 'indexeur': ix, 'taille': x.get('size') or 0, 'st_fr': st_fr_release(x['title'])})
                    continue
                num = saison_couverte(pe, p, s, nums, etats)
                if num is None: continue
                url = lien_sans_cle(h, x['title'])    # erreurs-optimisation-20261225 (F4) : jamais l'adresse Prowlarr (clé en clair dans le journal de Sonarr)
                r = {'title': x['title'], 'infoHash': h, 'protocol': 'torrent', 'indexer': (x.get('indexer') or ix) + ' (Prowlarr)', 'seeders': x.get('seeders', 0),
                     'languages': p.get('languages', []), 'quality': p.get('quality') or pe.get('quality') or {'quality': {'name': 'Unknown', 'resolution': 0}},
                     'customFormats': p.get('customFormats', []), 'customFormatScore': p.get('customFormatScore', 0), 'rejections': [], 'seasonNumber': num, 'size': x.get('size') or 0,
                     'fullSeason': True, 'seriesId': s['id'],
                     '_push': {'title': x['title'], 'downloadUrl': url, 'protocol': 'torrent', 'indexer': (x.get('indexer') or ix) + ' (Prowlarr)',
                               'publishDate': x.get('publishDate') or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}}
                qn = r['quality']['quality']['name']
                if qn in ('Unknown', 'BR-DISK', 'Raw-HD', 'DVD-R', 'HDTV-2160p') or Q.proscrite(r, (s.get('runtime') or 0) * len(etats[num].get('ids') or [])) or IO.refus_nom(x['title'], s.get('id')): continue
                if not langue_ok_serie(s, etats[num]['locales'], r)[0]: continue
                dv = Q.dv_annonce(x['title']); dv = '8' if dv == 'dv?' else dv
                tier = Q.tier_fichier(r['quality']['quality'].get('resolution', 0), qn, dv, 'HDR10' if Q.RX_HDR.search(x['title']) else 'SDR')
                out[num].append({'rel': r, 'tier': tier, 'dv': dv, 'score': r['customFormatScore'], 'push': True, 'st_fr': st_fr_release(x['title'])})
    return out

def lien_sans_cle(h, titre):
    """erreurs-optimisation-20261225 (F4) : lien poussé à Sonarr = aimant construit sur le seul hash (ni clé de Prowlarr, ni passkey de
    tracker : Sonarr écrit le lien dans son journal « Release pushed »). Suffit au débrideur : on ne pousse qu'une version déjà en cache."""
    return 'magnet:?xt=urn:btih:%s&dn=%s' % (h.lower(), urllib.parse.quote(titre or '', safe=''))


def pousser_release(sonarr, s, n, r):
    """anime-20261223 : POST /release/push d'un pack trouve par Prowlarr. Sonarr juge une release poussee comme une release du RSS : la regle
    « One or more episodes is not monitored » la refuse si les episodes passes ne sont pas surveilles (series du Trident : « episodes futurs
    seulement »). Les episodes de LA saison sont surveilles le temps de la decision (~1 s) puis remis exactement comme avant (finally).
    -> ('approuvee' | 'differee' | 'refusee', [raisons de refus completes])."""
    a_surveiller = [e['id'] for e in sonarr('GET', f"/episode?seriesId={s['id']}") if e['seasonNumber'] == n and not e['monitored']]
    if a_surveiller: sonarr('PUT', '/episode/monitor', {'episodeIds': a_surveiller, 'monitored': True})
    try:
        corps = dict(r['_push'])
        if re.search(r'apikey|passkey|https?://', json.dumps(corps), re.I):      # F4 : garde, jamais de clé dans ce que Sonarr journalise
            corps['downloadUrl'] = lien_sans_cle(r.get('infoHash') or '', corps.get('title'))
        corps['magnetUrl'] = corps['downloadUrl']
        res = sonarr('POST', '/release/push', corps)
    finally:
        if a_surveiller: sonarr('PUT', '/episode/monitor', {'episodeIds': a_surveiller, 'monitored': False})
    lst = [x for x in (res if isinstance(res, list) else [res]) if x]
    if any(x.get('approved') for x in lst): return 'approuvee', []
    raisons = [str(j) for x in lst for j in (x.get('rejections') or [])] or ['raison non donnee']
    # refus TEMPORAIRE (ex. « Indexer C411 is blocked till … ») : l'appelant attend et repousse (voir traiter_serie)
    if any(x.get('temporarilyRejected') for x in lst): return 'differee', raisons
    return 'refusee', raisons

def preparer_serie(sonarr, s, profil_vo):
    """Profil adapte (jamais « Local » apres un envoi), type Anime + etiquette « anime » pour les animes japonais. Modifie et enregistre s."""
    noms = profils(sonarr)
    cible = PROFIL_ANIME_S if est_anime_ja(s) else (PROFIL_ANIMATION_S if est_dessin_anime(s) else profil_vo)
    if cible not in noms: raise RuntimeError('profil introuvable : ' + cible)
    s['qualityProfileId'] = noms[cible]; s['monitored'] = True
    if est_anime_ja(s):
        s['seriesType'] = 'anime'
        tag = id_tag_anime(sonarr)
        s['tags'] = sorted(set(s.get('tags', [])) | {tag})
    sonarr('PUT', f"/series/{s['id']}", s)
    return cible

# series-nouveautes-20261225 (A8) : ne plus dire « déjà au mieux » quand on ne sait pas. Trois phrases, et seulement trois :
DEJA_MEILLEUR = 'Déjà au meilleur niveau connu'
RIEN_DE_PRET = 'Rien de mieux prêt tout de suite : nouvel essai le %s'
QUALITE_INCONNUE = 'Qualité de ton fichier inconnue : mesure à faire'
DELAI_REESSAI_J = 7


def date_reessai(maintenant=None, jours=DELAI_REESSAI_J):
    d = (maintenant or datetime.datetime.now()) + datetime.timedelta(days=jours)
    return '%s %d %s' % (('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')[d.weekday()], d.day,
                         ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')[d.month - 1])


def phrase_sans_prise(e, cands, essais, maintenant=None):
    """Saison sans prise -> une des trois phrases. « Meilleur niveau connu » seulement si la qualité locale est connue ET qu'au moins une
    version a été vue sans être meilleure ; une version meilleure vue mais pas en cache (ou rien vu du tout) -> nouvel essai daté."""
    if e.get('inconnus') and e['inconnus'] * 2 >= max(e.get('n') or 0, 1):
        return '%s (%d épisode(s) sur %d)' % (QUALITE_INCONNUE, e['inconnus'], e.get('n') or 0)
    meilleurs = [c for c in cands if c['tier'] > e['min'] and c['tier'] >= e['max']]   # jamais sous le meilleur épisode possédé
    if not cands or meilleurs:
        return '%s (%s ; %s)' % (RIEN_DE_PRET % date_reessai(maintenant), e['libelle'],
                                 'aucune version trouvée' if not cands else '%d version(s) meilleure(s) vue(s), pas prête(s)' % len(meilleurs))
    return '%s (%s ; %d version(s) vue(s), aucune meilleure)' % (DEJA_MEILLEUR, e['libelle'], len(cands))


def relance_due(t, maintenant=None):
    """A8 : un ticket « Rien de mieux prêt tout de suite » repart après DELAI_REESSAI_J jours (la date dite dans le ticket est tenue)."""
    return (t.get('etat') == 'aucune' and str(t.get('message', '')).startswith('Rien de mieux prêt')
            and (maintenant or time.time()) - t.get('maj', 0) >= DELAI_REESSAI_J * 86400)


def relancer_sans_prise(maxi=2):
    n = 0
    for f in sorted(glob.glob(TICKETS + '/*.json')):
        t = lire_ticket(f)
        if t and relance_due(t) and n < maxi:
            t['etat'], t['message'], t['faits'] = 'demande', 'Nouvel essai prévu : recherche d\'une meilleure qualité…', []
            ecrire_ticket(t); n += 1
    return n


def apporte_vf(c, e):
    """Le pack apporte une piste française absente des fichiers (langue manquante) ?"""
    if 'fre' in (e.get('locales') or set()):
        return False
    cand, _ = Q.langues_candidat(c['rel'])
    return 'fre' in cand


def regle_pack(e, tier, langue_manquante=False):
    """series-nouveautes-20261225 (A4, A7), règle écrite pack ou épisodes -> (pris ?, raison) :
    1. jamais sous le meilleur épisode possédé (un pack remplace TOUTE la saison : cas réel de deux épisodes) ;
    2. aucun pack sans gain d'image, sauf langue manquante (et alors le ticket le dit) ;
    3. pack si la saison est finie et qu'au moins la moitié de ses épisodes possédés est à améliorer (ou s'il manque des épisodes) ;
       sinon épisode par épisode (le pack ne sert pas à remplacer une saison presque déjà bonne)."""
    if tier < e['max']:
        return False, 'sous le meilleur épisode possédé'
    a_ameliorer = sum(1 for x in e.get('tiers') or [] if x < tier)
    if not a_ameliorer and not e.get('manquants'):
        if langue_manquante:
            return True, 'pris pour le français, pas de gain d\'image'
        return False, 'aucun gain'
    if not e.get('finie', True):
        return False, 'épisode par épisode : saison en cours de diffusion'
    n = len(e.get('tiers') or [])
    if e.get('manquants') or a_ameliorer * 2 >= n:
        return True, ''
    return False, 'épisode par épisode : %d épisode(s) sur %d à améliorer, moins de la moitié' % (a_ameliorer, n)


def tete_sans_prise(notes):
    """Phrase de tête du ticket : la moins rassurante l'emporte (inconnue, puis pas prête, puis meilleur connu)."""
    txt = ' '.join(notes)
    if QUALITE_INCONNUE in txt:
        return QUALITE_INCONNUE + ' :'
    if 'Rien de mieux prêt' in txt or 'rien de mieux en cache' in txt or 'recherche en échec' in txt or 'envoi en échec' in txt:
        return 'Rien de mieux prêt tout de suite :'
    return DEJA_MEILLEUR + ' : rien ne change.' if txt else DEJA_MEILLEUR + ' : rien ne change.'


def traiter_serie(radarr, sonarr, prowlarr, db, t, simuler, complement=False, fond=False):
    """Pour chaque saison concernee : meilleure release conforme, strictement meilleure et en cache -> envoi. -> (etat_ticket, message)."""
    s = sonarr('GET', f"/series/{t['id']}")
    t['titre'] = s['title']
    if not re.match(r'^/data/(trident/series|library/tv)/', s.get('path', '')):
        return 'refuse', f"« {s['title']} » est hors de la bibliothèque (disque USB de la box ?) : rien à faire."
    hauteur_s, err_format = format_demande(t)
    if err_format:
        return 'refuse', f"« {s['title']} » : {err_format} : rien à faire."
    eps = sonarr('GET', f"/episode?seriesId={s['id']}"); fichiers = {f['id']: f for f in sonarr('GET', f"/episodefile?seriesId={s['id']}")}
    saisons = sorted({e['seasonNumber'] for e in eps if e['seasonNumber'] > 0})
    if t.get('saison'): saisons = [t['saison']]
    etats = {n: etat_saison(sonarr, s, n, eps, fichiers) for n in saisons}
    cibles = [n for n in saisons if n not in t.get('faits', []) and (etats[n]['n'] or etats[n]['manquants'])]
    proteges = [n for n in cibles if CM.saison_protegee(s['id'], n)]   # pwa-versions-20261222 : « garder mon choix » (saison ou épisode choisi)
    if proteges:
        L(f"« {s['title']} » : saison(s) {proteges} gardée(s) par choix manuel : non touchée(s)")
        cibles = [n for n in cibles if n not in proteges]
    anime = s.get('seriesType') == 'anime' or est_anime_ja(s)
    if complement:
        # anime-20261223 : une saison sans sous-titres francais est aussi une cible (jmorin : anime = audio japonais + ST francais)
        cibles = [n for n in cibles if etats[n]['min'] < 25 or etats[n]['manquants'] or (anime and etats[n]['sans_st_fr'] * 2 > etats[n]['n'])]
    if not cibles:
        return 'aucune', 'Déjà au meilleur niveau connu : rien ne change.'
    tentes = {r[0] for r in db.execute("SELECT release FROM tentatives WHERE film_id=? AND resultat LIKE 'serie%'", (-s['id'],))}
    pris, notes, sup_pistes = list(t.get('faits_detail', [])), [], []
    fond = fond or simuler                     # une simulation ne consomme jamais la reserve interactive
    prow, multi = {}, []
    # anime-20261223 : pour un anime, AUCUNE recherche Sonarr (/release?seasonNumber = une recherche par episode : ~215 requetes par indexeur
    # pour Naruto Shippuden S02, poursuivie par Sonarr apres le delai). Recherche texte Prowlarr seulement : cout exact, compte avant chaque requete.
    if anime and not simuler:          # une saison deja en file (pack envoye, pas encore importe) n'est jamais reprise
        en_file = {q.get('seasonNumber') for q in sonarr('GET', '/queue?pageSize=500')['records'] if q.get('seriesId') == s['id']}
        cibles = [n for n in cibles if n not in en_file]
        if not cibles: return 'aucune', 'Saisons concernées déjà en cours de téléchargement.'
    if (complement or anime) and prowlarr:
        cle = (s['id'], fond)
        try:
            deja = _PROW_PASSAGE.get(cle)
            if deja and time.time() - deja[0] < 3 * 3600 and set(cibles) <= deja[1]:      # nouvel essai du meme passage : 0 requete
                prow, multi = deja[2], []
            else:
                prow = candidats_prowlarr(sonarr, prowlarr, s, set(cibles), INDEXEURS_ANIME if anime else ('C411',), etats, tentes, fond, multi)
                _PROW_PASSAGE[cle] = (time.time(), set(cibles), prow)
        except BudgetAtteint as b:
            L(f"  budget requetes atteint ({b}) : « {s['title']} » reporte (reprise au passage suivant)")
            t['faits_detail'] = pris
            return 'quota', "Budget de recherches des indexeurs atteint : nouvel essai automatique."
        except Exception as e: L(f"  prowlarr (texte) en echec : {type(e).__name__}")
        for m in sorted(multi, key=lambda m: -m['taille'])[:3]:
            L(f"  pack multi-saisons vu (non pris : Decypharr refuse les packs multi-saisons) : {m['indexeur']} {m['titre'][:90]}{' [ST FR annoncés]' if m['st_fr'] else ''}")
    for n in cibles:
        e = etats[n]
        veut_st_fr = anime and e['sans_st_fr'] * 2 > e['n']      # la majorite des episodes sans ST FR (L'Attaque des Titans S04 : 2/30 -> non : Bazarr / autre chantier)
        if anime:
            rel = []
            if not prow.get(n):
                notes.append(f"S{n:02d} : aucun pack d'une saison trouvé ({', '.join(INDEXEURS_ANIME) if prowlarr else 'Prowlarr indisponible'})"); continue
        else:
            # anime-20261223 : cout reel (titres alternatifs compris) et reservation le temps de la recherche
            cout = Q.cout_recherche_sonarr(s, e['nb_eps'], n)
            ok, d = Q.budget_requetes(cout, fond)
            if not ok:
                L(f"  budget requetes depasse ({d}) : « {s['title']} » S{n:02d} reporte")
                t['faits_detail'] = pris
                return 'quota', "Budget de recherches des indexeurs atteint : nouvel essai automatique."
            rid = Q.reserver_requetes(cout, f"ameliorer {s['title'][:40]} S{n:02d}")
            pause_recherche()
            try: rel = sonarr('GET', f"/release?seriesId={s['id']}&seasonNumber={n}", delai=600)
            except Exception: notes.append(f'S{n:02d} : recherche en échec'); continue      # reservation gardee : Sonarr continue peut-etre
            Q.liberer_requetes(rid)
        if not rel and not prow.get(n):
            t['faits_detail'] = pris
            return 'quota', "Indexeurs indisponibles pour l'instant (limite de grabs atteinte ?) : nouvel essai automatique."
        cands = candidats_serie(s, n, rel, e) + prow.get(n, [])
        # choix de format (ticket « format ») : même résolution seulement ; une résolution plus basse que celle de la saison (descente)
        # n'est prise que par une SAISON COMPLÈTE (pack), sans perte du son servi, et la saison entière change ou rien ne change
        descente = bool(hauteur_s) and e['n'] > 0 and hauteur_s < e['res_max']
        if hauteur_s: cands = [c for c in cands if hauteur_release(c) == hauteur_s]
        for c in cands: c.setdefault('st_fr', st_fr_release(c['rel']['title']))
        if anime and e['sans_st_fr'] < e['n']: cands = [c for c in cands if c['st_fr']]      # ne jamais perdre les ST francais deja presents
        o43 = IO.origine(s.get('id')).get('format') == '4:3'      # image-origine-20261225 : format d'origine avant la résolution
        cands.sort(key=lambda c: ((c['st_fr'] if veut_st_fr else 0), (IO.rang_source(c['rel']['title']) if o43 else 0), c['tier'], c['score'], c['rel'].get('seeders', 0)), reverse=True)
        son_refus = []
        def admissible(c):
            if descente:   # descente explicitement demandée : pack complet à la résolution demandée, son servi gardé (saison par saison)
                p_ = Q.perte_son(e['audio_max'], Q.rang_audio_release(c["rel"]["title"]))
                if p_ and not Q.exception_son(dict(c, audio=Q.rang_audio_release(c['rel']['title'])), {'audio': e['audio_max'], 'dv': 'aucun', 'qualite': ''}):
                    son_refus.append(c['rel']['title'][:70]); return False
                return True
            if anime:      # jamais en dessous du meilleur episode actuel ; gain de qualite OU apport des ST francais
                return c['tier'] >= e['max'] and (c['tier'] > e['min'] or (veut_st_fr and c['st_fr']) or e['manquants'] > 0)
            ok_, raison_ = regle_pack(e, c['tier'], apporte_vf(c, e))     # series-nouveautes-20261225 (A4, A7) : règle écrite pack ou épisodes
            if ok_ and raison_: c['raison_pack'] = raison_
            elif not ok_: refus_regle.append(raison_)
            return ok_
        refus_regle = []
        choisi, essais, indet, poussees, refus = None, 0, False, 0, []
        for c in cands:
            if not admissible(c):
                continue                    # A7 : une version de même niveau qui apporte le français peut suivre (les essais ne comptent que l'admissible)
            h = c['rel']['infoHash'].lower()
            if h in tentes: continue
            essais += 1
            if essais > 6: break
            cache = Q.en_cache_alldebrid(h)
            if not cache:
                indet = indet or cache is None; continue
            r = c['rel']; qq = r['quality']['quality']
            apres = lib_q(qq['name'], qq.get('resolution'), c['dv']) + (' + ST FR' if veut_st_fr and c['st_fr'] else '')
            ok, g = quota_ok(radarr, sonarr, r['indexer'])
            ixn = r['indexer'].split(' ')[0]
            g += envois_recents(ixn)        # prises differees par Sonarr ou pas encore dans son historique
            if ixn in INDEXEURS_PRIVES and g > (4 if Q.pilote_actif() else SEUIL_GRABS): ok = False
            if not ok:
                t['faits_detail'] = pris
                return 'quota', f"Attente d'un créneau : limite des indexeurs ({g} grabs/h sur {r['indexer'].split(' ')[0]})."
            if simuler:
                choisi = c; break
            okc, rc = Q.plafond_autoriser(t.get('origine') or 'ameliorer', 'saison', r.get('size', 0), t.get('classe'), titre='%s S%02d' % (s.get('title', ''), n))   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
            if not okc:
                t['faits_detail'] = pris
                return 'quota', rc[:1].upper() + rc[1:] + ' : nouvel essai plus tard.'
            preparer_serie(sonarr, s, 'WEB-DL 2160p VO' if qq.get('resolution', 0) >= 2000 else 'WEB-DL 1080p VO')
            try:
                ligne = db.execute('INSERT INTO tentatives VALUES (?,?,?,?)', (-s['id'], h, Q.horodatage(), f'serie S{n}')).lastrowid
                if c['push']:
                    poussees += 1
                    verdict, raisons = pousser_release(sonarr, s, n, r)
                    if verdict == 'differee':
                        # refus TEMPORAIRE (indexeur suspendu par Sonarr) : la release « en attente » chez Sonarr est rejugee au RSS suivant
                        # comme une release du RSS, episodes de nouveau non surveilles -> abandonnee (constate le 23/12 a 16:33). Donc : attente
                        # et nouvel essai dans le meme passage (resultats Prowlarr gardes : 0 requete), jamais de « prise differee ».
                        db.execute("UPDATE tentatives SET resultat=? WHERE rowid=?", (('refus S%d : temporaire : ' % n + raisons[0])[:300], ligne)); db.commit()
                        L(f"  S{n:02d} refus temporaire de Sonarr : {' | '.join(raisons)} : nouvel essai plus tard")
                        t['faits_detail'] = pris
                        return 'quota', "Indexeur suspendu par Sonarr : nouvel essai automatique."
                    elif verdict != 'approuvee':
                        # anime-20261223 : raison COMPLETE au journal ; la tentative ne bloque plus (resultat « refus… » : retentee plus tard)
                        db.execute("UPDATE tentatives SET resultat=? WHERE rowid=?", (('refus S%d : ' % n + ' | '.join(raisons))[:400], ligne)); db.commit()
                        L(f"  S{n:02d} refusée par Sonarr : {r['title'][:90]} : {' | '.join(raisons)}")
                        refus.append(raisons[0][:70])
                        if poussees >= 3: break
                        continue
                else:
                    sonarr('POST', '/release', r)
            except Exception as ex:
                if limite_prowlarr(ex):
                    db.execute("DELETE FROM tentatives WHERE film_id=? AND release=?", (-s['id'], h)); db.commit()
                    t['faits_detail'] = pris
                    return 'quota', "Limite de grabs de l'indexeur atteinte (Prowlarr) : nouvel essai automatique."
                notes.append(f"S{n:02d} : envoi en échec ({type(ex).__name__})"); db.commit(); break
            db.commit(); choisi = c; noter_envoi(r['indexer'].split(' ')[0])
            Q.plafond_noter(t.get('origine') or 'ameliorer', 'saison', r.get('size', 0), '%s S%02d' % (s.get('title', ''), n), t.get('classe'))   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
            break
        if not choisi:
            if refus:
                notes.append(f"S{n:02d} : refusée par Sonarr ({refus[0]})"); continue
            if descente:   # la saison ne change pas, et c'est dit : jamais une saison à moitié dans deux résolutions
                if son_refus:
                    notes.append(f"S{n:02d} : saison inchangée : la version en {hauteur_s}p perdrait le son servi ({son_refus[0]})")
                else:
                    notes.append(f"S{n:02d} : saison inchangée : aucune saison complète en {hauteur_s}p prête ({e['nb_eps']} épisode(s) sans version {hauteur_s}p)")
                continue
            if refus_regle and any(r_.startswith('épisode par épisode') for r_ in refus_regle) and not anime:
                notes.append(f"S{n:02d} : pas de pack : {next(r_ for r_ in refus_regle if r_.startswith('épisode par épisode'))}"); continue
            susp = indexeurs_indisponibles(sonarr)
            if (susp or indet) and not simuler:
                t['faits_detail'] = pris
                return 'quota', ("Indexeur suspendu (" + ', '.join(sorted(susp)) + ") : nouvel essai automatique." if susp else "Cache AllDebrid indéterminé : nouvel essai automatique.")
            sans = candidats_serie(s, n, rel, dict(e, locales={Q.code_langue((s.get('originalLanguage') or {}).get('name'))}))
            if any(c['tier'] > e['min'] for c in sans) and not any(c['tier'] > e['min'] for c in cands): sup_pistes.append(f"S{n:02d}")
            if anime:
                notes.append(f"S{n:02d} : rien de mieux en cache ({e['libelle']}{', sans ST FR' if veut_st_fr else ''} ; {len(cands)} pack(s) vu(s))"); continue
            notes.append(f"S{n:02d} : " + phrase_sans_prise(e, cands, essais)); continue
        r = choisi['rel']; qq = r['quality']['quality']
        apres = lib_q(qq['name'], qq.get('resolution'), choisi['dv']) + (' + ST FR' if veut_st_fr and choisi['st_fr'] else '')
        if simuler:
            notes.append(f"S{n:02d} : SIMULATION {e['libelle']} -> {apres} ({r['indexer'].split(' ')[0]}{', texte' if choisi['push'] else ''}) {r['title'][:70]}")
            pris.append({'saison': n, 'avant': e['libelle'], 'apres': apres, 'simule': True}); continue
        if choisi.get('raison_pack'): apres += ' (' + choisi['raison_pack'] + ')'
        pris.append({'saison': n, 'avant': e['libelle'], 'apres': apres, 'tier_avant': e['min'], 'sans_st_fr_avant': e['sans_st_fr'], 'indexeur': r['indexer'], 'titre': r['title'][:90]})
        t.setdefault('faits', []).append(n)
        L(f"  S{n:02d} envoye : {e['libelle']} -> {apres} ({r['indexer'].split(' ')[0]}) {r['title'][:80]}")
        time.sleep(30)
    t['faits_detail'] = pris
    if any(not p.get('simule') for p in pris):
        return 'envoye', 'Envoyé : ' + ' ; '.join(f"S{p['saison']:02d} {p['avant']} -> {p['apres']}" for p in pris if not p.get('simule'))
    if pris:
        return 'simule', ' ; '.join(notes)
    if sup_pistes:
        return 'aucune', f"Une version meilleure existe pour {', '.join(sup_pistes)} mais sans toutes les pistes de langue actuelles : fichiers conservés."
    return 'aucune', (tete_sans_prise(notes) + ' ' + ' ; '.join(notes))[:240]

def suivre_serie(sonarr, t):
    s = sonarr('GET', f"/series/{t['id']}")
    file_ = [q for q in sonarr('GET', '/queue?pageSize=500')['records'] if q.get('seriesId') == t['id']]
    en_file = {q.get('seasonNumber') for q in file_}
    eps = sonarr('GET', f"/episode?seriesId={s['id']}"); fichiers = {f['id']: f for f in sonarr('GET', f"/episodefile?seriesId={s['id']}")}
    termines, restants = [], []
    for p in t.get('faits_detail', []):
        if p.get('simule'): continue
        e = etat_saison(sonarr, s, p['saison'], eps, fichiers)
        (termines if ((e['min'] > p['tier_avant'] or e.get('sans_st_fr', 0) < p.get('sans_st_fr_avant', 0)) and p['saison'] not in en_file) else restants).append((p, e))
    if termines and not restants:
        if len(termines) == 1:
            p, e = termines[0]
            return 'termine', f"Passé de {p['avant']} à {e['libelle']}" + (f" (saison {p['saison']})" if t.get('saison') else '')
        return 'termine', f"{len(termines)} saisons améliorées : {termines[0][0]['avant']} -> {termines[0][1]['libelle']}"
    if not file_:                                   # coherence-20261225 (constat 8) : état honnête au lieu d'« Envoyé » pendant 12 h
        v = verdict_envois(sonarr, t)
        if v:
            return 'echec', v
    if time.time() - t['debut'] > 12 * 3600 and not file_:
        return 'echec', 'Aucun import après 12 h : voir Sonarr (Activité).'
    return 'envoye', t.get('message', '')

ECHECS_SERIE_MAX = 3            # prises marquées en échec depuis l'envoi (débrideur : pack pas en cache) : on arrête là
DELAI_SANS_PRISE_S = 1800       # 30 min après l'envoi sans aucune prise ni file : Sonarr n'a rien pris


def sort_des_prises(historique, debut):
    """series-nouveautes-20261225 (A6) : sort de chaque PRISE faite depuis `debut` (epoch), suivie par son downloadId dans l'historique Sonarr.
    -> {'importees', 'echouees', 'en_cours', 'faux_echecs'} (nombres de prises). Une prise marquée en échec dont un épisode a quand même été
    importé (même downloadId) n'est PAS un échec : c'est un faux échec, ignoré. Pure."""
    import datetime as _dt
    def ts(x):
        try:
            return _dt.datetime.fromisoformat(str(x.get('date')).replace('Z', '+00:00')).timestamp()
        except ValueError:
            return 0
    ev = {}
    for x in historique or []:
        did, typ = x.get('downloadId'), str(x.get('eventType'))
        if not did:
            continue
        e = ev.setdefault(did, set())
        if typ in ('grabbed', '1') and ts(x) >= debut - 60:
            e.add('pris')
        elif typ in ('downloadFolderImported', '3'):
            e.add('importe')
        elif typ in ('downloadFailed', '4'):
            e.add('echec')
    prises = {d: e for d, e in ev.items() if 'pris' in e}
    return {'importees': sum(1 for e in prises.values() if 'importe' in e),
            'echouees': sum(1 for e in prises.values() if 'echec' in e and 'importe' not in e),
            'en_cours': sum(1 for e in prises.values() if not ({'importe', 'echec'} & e)),
            'faux_echecs': sum(1 for e in prises.values() if {'echec', 'importe'} <= e)}


def verdict_envois(sonarr, t, maintenant=None):
    """Ticket série sans rien en file : -> message d'échec ou None. A6 : lu PRISE PAR PRISE (downloadId) ; un vrai échec (aucun import pour
    cette prise) est dit dès que plus rien n'est en cours, dans l'heure ; un faux échec (épisode importé) est ignoré."""
    debut = t.get('debut') or 0
    maintenant = maintenant or time.time()
    try:
        h = sonarr('GET', f"/history/series?seriesId={t['id']}") or []
    except Exception:
        return None
    s = sort_des_prises(h, debut)
    if s['echouees'] and not s['en_cours']:
        if s['importees']:
            return (f"{s['importees']} prise(s) importée(s), {s['echouees']} en échec (en général : version absente du cache du débrideur) : "
                    "échec partiel, nouvel essai des saisons restantes par la file habituelle, une saison à la fois.")
        return (f"{s['echouees']} prise(s) en échec, aucune importée (en général : version absente du cache du débrideur) : "
                "échec, nouvel essai par la file habituelle, une saison à la fois, sous le budget des indexeurs.")
    if maintenant - debut > DELAI_SANS_PRISE_S and not (s['importees'] or s['echouees'] or s['en_cours']):
        return "Sonarr n'a rien pris depuis l'envoi (aucune prise, rien en file) : demande close, rien n'a changé."
    return None

# ----------------------------------------------------------------------------- erreurs de Radarr / Sonarr pendant un cycle
# vague1-20261226 : avant, toute erreur d'un ticket de plus d'une heure le fermait en échec (« Erreur interne »), même un 500 ou un délai
# pendant un redémarrage de Radarr (ameliorer.log, 15/12 00:29-00:33). Désormais : erreur passagère -> nouvel essai espacé (5, 10, 20, 40 min,
# plafond 1 h), noté dans le ticket (champs ajoutés : erreurs, erreurs_suite, reessai_erreur, raison_echec) ; au 6e échec consécutif :
# échec « Abandon après 6 essais » ; erreur définitive (404, 400, erreur de logique) -> échec tout de suite. Un nouvel essai repasse par
# traiter_* / suivre_* : budget des indexeurs, quota de prises et plafond de la nuit vérifiés comme d'habitude.
ERREUR_ESSAIS_MAX = 6
ERREUR_DELAI_BASE = 300          # s ; doublé à chaque échec consécutif
ERREUR_DELAI_MAX = 3600
ERREUR_HISTORIQUE_MAX = 10       # dernières erreurs gardées dans le ticket


def classer_erreur(ex):
    """-> 'passagere' (délai, connexion refusée ou coupée, réponse tronquée, HTTP 5xx, 408, 425, 429, erreur système, base occupée) ou 'definitive' (autre 4xx : introuvable,
    invalide, refusé ; erreur de logique)."""
    code = getattr(ex, 'code', None)
    if isinstance(ex, urllib.error.HTTPError) or (isinstance(code, int) and 400 <= code < 600):
        return 'passagere' if isinstance(code, int) and (code >= 500 or code in (408, 425, 429)) else 'definitive'
    if isinstance(ex, (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError, http.client.HTTPException, json.JSONDecodeError,
                       OSError, sqlite3.OperationalError)):   # OSError : SSL coupé en lecture, disque ou montage lent ; base occupée : bornés à 6 essais
        return 'passagere'
    return 'definitive'


def nom_erreur(ex):
    code = getattr(ex, 'code', None)
    return type(ex).__name__ + (' %s' % code if isinstance(code, int) else '')


def noter_erreur(t, ex, maintenant=None):
    """Erreur levée pendant le traitement du ticket t. Modifie t (compteur, historique daté, heure du nouvel essai).
    -> None si un nouvel essai est prévu, sinon (etat, message) final."""
    maintenant = int(maintenant or time.time())
    classe, quoi = classer_erreur(ex), nom_erreur(ex)
    n = int(t.get('erreurs_suite') or 0) + 1
    t['erreurs_suite'] = n
    t['erreurs'] = (list(t.get('erreurs') or []) + [{'date': Q.horodatage(), 'essai': n, 'classe': classe, 'erreur': quoi}])[-ERREUR_HISTORIQUE_MAX:]
    service = 'Radarr' if t.get('genre') == 'movie' else 'Sonarr'
    if classe == 'definitive':
        t.pop('reessai_erreur', None); t['raison_echec'] = 'erreur définitive'
        return 'echec', f"Erreur définitive ({quoi}{' : introuvable dans ' + service if getattr(ex, 'code', None) == 404 else ''}) : demande close, voir ameliorer.log."
    if n >= ERREUR_ESSAIS_MAX:
        t.pop('reessai_erreur', None); t['raison_echec'] = f'abandon après {n} essais'
        return 'echec', f"Abandon après {n} essais : {service} en erreur passagère répétée ({quoi}) ; demande close, à relancer plus tard."
    t['reessai_erreur'] = maintenant + min(ERREUR_DELAI_BASE * 2 ** (n - 1), ERREUR_DELAI_MAX)
    if t.get('etat') in ('demande', 'quota'):      # un ticket « envoye » garde son message (suivre_* le reprend tel quel)
        t['message'] = (f"{service} ne répond pas ({quoi}, essai {n}/{ERREUR_ESSAIS_MAX}) : nouvel essai vers "
                        f"{datetime.datetime.fromtimestamp(t['reessai_erreur']).strftime('%H:%M')}.")
    return None

# ----------------------------------------------------------------------------- cycle
def init_db():
    db = Q.base()
    db.execute('CREATE TABLE IF NOT EXISTS tentatives(film_id INTEGER, release TEXT, date TEXT, resultat TEXT)')
    return db

def cycle():
    radarr, sonarr, prowlarr = Q.Arr('radarr'), Q.Arr('sonarr'), Prowlarr(); db = init_db()
    for t in tickets_actifs():
        genre, avant_etat = t['genre'], t['etat']
        if avant_etat == 'quota' and time.time() < t.get('retry', 0): continue       # nouvel essai espace de 10 min (pas de recherche ni de test de cache a chaque cycle)
        if time.time() < t.get('reessai_erreur', 0): continue                         # vague1-20261226 : erreur passagère, nouvel essai espacé
        erreurs_avant = t.get('erreurs_suite') or 0
        try:
            if t['etat'] in ('demande', 'quota'):
                if genre == 'movie': etat, msg = traiter_film(radarr, sonarr, db, t, False)
                else: etat, msg = traiter_serie(radarr, sonarr, prowlarr, db, t, False, complement=est_anime_ja(sonarr('GET', f"/series/{t['id']}")))
            else:
                etat, msg = (suivre_film(radarr, db, t) if genre == 'movie' else suivre_serie(sonarr, t))
        except Exception as ex:
            import traceback
            L(f"ticket {genre}:{t['id']} : erreur {type(ex).__name__} {str(ex)[:100]} " + ' <- '.join(f"{os.path.basename(f.filename)}:{f.lineno}" for f in traceback.extract_tb(ex.__traceback__) if 'ameliorer' in f.filename or 'qualite_lib' in f.filename) + (' ' + ex.url.split('?')[0].split('/api')[-1] if hasattr(ex, 'url') else ''))
            fin = noter_erreur(t, ex)                  # vague1-20261226 : passagère -> nouvel essai borné ; définitive ou 6e essai -> échec
            if fin is None:
                L(f"ticket {genre}:{t['id']} : erreur {classer_erreur(ex)} {t['erreurs_suite']}/{ERREUR_ESSAIS_MAX} : nouvel essai à "
                  f"{datetime.datetime.fromtimestamp(t['reessai_erreur']).strftime('%H:%M')}")
                ecrire_ticket(t); continue
            etat, msg = fin
        else:
            if erreurs_avant:                          # vague1-20261226 : passage réussi : compteur remis à zéro (historique gardé)
                t['erreurs_suite'] = 0; t.pop('reessai_erreur', None)
        change = (etat != avant_etat or msg != t.get('message') or (erreurs_avant and not t.get('erreurs_suite')))
        if etat == 'quota': t['retry'] = int(time.time()) + 600; change = True
        if etat == 'quota' and time.time() - t['debut'] > 6 * 3600:
            etat, msg = 'echec', 'Indexeurs indisponibles pendant plus de 6 h : demande abandonnée (relancer plus tard).'; change = True
        t['etat'], t['message'] = etat, msg
        if change or avant_etat != 'envoye': ecrire_ticket(t)      # pas d'ecriture inutile (le .path systemd relance le cycle a chaque ecriture)
        if etat != avant_etat or (etat == 'envoye' and change): L(f"ticket {genre}:{t['id']} « {t.get('titre')} » : {avant_etat} -> {etat} : {msg}")   # coherence-20261225 : plus une ligne toutes les 3 min
        if etat == 'termine': notifier('Meilleure qualité : ' + t['titre'], msg, 3, 'sparkles')
        elif etat in ('aucune', 'echec', 'refuse') and avant_etat != etat: notifier('Meilleure qualité : ' + (t.get('titre') or ''), msg, 3, 'information_source')

def lancer_ticket(spec, simuler):
    m = re.fullmatch(r'(film|serie):(\d+)(?::(\d+))?', spec)
    if not m: sys.exit('format : film:ID ou serie:ID[:SAISON]')
    genre = 'movie' if m.group(1) == 'film' else 'tv'
    t = nouveau_ticket(genre, m.group(2), int(m.group(3)) if m.group(3) else None)
    radarr, sonarr, prowlarr = Q.Arr('radarr'), Q.Arr('sonarr'), Prowlarr(); db = init_db()
    if genre == 'movie': etat, msg = traiter_film(radarr, sonarr, db, t, simuler)
    else: etat, msg = traiter_serie(radarr, sonarr, prowlarr, db, t, simuler, complement=est_anime_ja(sonarr('GET', f"/series/{t['id']}")))
    t['etat'], t['message'] = etat, msg
    print(f"{etat} : {msg}")
    if not simuler: ecrire_ticket(t)

# ----------------------------------------------------------------------------- anime : recherche complementaire quotidienne
ETAT_ANIME = Q.DONNEES + '/anime-etat.json'
ATTENTE_BUDGET = 300                 # s entre deux lectures du budget quand il est pris
DUREE_MAX_PASSAGE = 2.5 * 3600       # au-dela : report au passage suivant (TimeoutStartSec=3h)

def lire_etat_anime():
    try: return json.load(open(ETAT_ANIME))
    except (OSError, ValueError): return {'series': {}}

def ecrire_etat_anime(d):
    tmp = ETAT_ANIME + '.tmp'
    with open(tmp, 'w') as h: json.dump(d, h, ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT_ANIME)

def anime(simuler, attendre=True, verrou=None):
    """anime-20261223 : series dans l'ordre du passage le plus ancien (reprise la ou le passage precedent s'est arrete) ; budget pris -> attente
    (5 min) dans la limite de 2 h 30, puis report : la serie non faite passe en tete au passage suivant. Jamais au-dela du budget de fond."""
    radarr, sonarr, prowlarr = Q.Arr('radarr'), Q.Arr('sonarr'), Prowlarr(); db = init_db()
    noms_profils = {p['id']: p['name'] for p in sonarr('GET', '/qualityprofile')}
    lignes, debut, d = [], time.time(), lire_etat_anime()
    suivies = [s for s in sonarr('GET', '/series') if est_anime_ja(s) and s.get('monitored') and noms_profils.get(s['qualityProfileId'], '').startswith('Anime')]
    suivies.sort(key=lambda s: d['series'].get(str(s['id']), {}).get('dernier', ''))
    try:
        bloques = json.load(open(Q.DONNEES + '/anime-packs-bloques.json')).get('series') or {}
    except (OSError, ValueError):
        bloques = {}
    for s in suivies:
        if str(s['id']) in bloques:      # erreurs-optimisation-20261225 : packs non importables (numérotation) : plus de pack poussé
            L(f"anime « {s['title']} » : packs non importables ({bloques[str(s['id'])].get('pourquoi', '')[:80]}) : ignorée"); continue
        if simuler and any(q.get('seriesId') == s['id'] for q in sonarr('GET', '/queue?pageSize=500')['records']): continue
        if s['seriesType'] != 'anime' and not simuler:
            s['seriesType'] = 'anime'; sonarr('PUT', f"/series/{s['id']}", s); L(f"« {s['title']} » : type de série -> anime")
        while True:
            t = nouveau_ticket('tv', s['id']); t['titre'] = s['title']; t['origine'] = 'ameliorer-anime'   # socle-suite-20261224 (constat 6) : plafond commun de la nuit : complément, classe « qualite »
            etat, msg = traiter_serie(radarr, sonarr, prowlarr, db, t, simuler, complement=True, fond=True)
            if etat != 'quota' or not attendre or time.time() - debut > DUREE_MAX_PASSAGE: break
            L(f"  « {s['title']} » : {msg} : attente {ATTENTE_BUDGET // 60} min")
            if verrou: fcntl.flock(verrou, fcntl.LOCK_UN)       # vague1-20261226 : verrou commun relâché pendant l'attente (tickets manuels servis)
            try:
                time.sleep(ATTENTE_BUDGET)
            finally:
                if verrou: fcntl.flock(verrou, fcntl.LOCK_EX)   # repris (attente bloquante) avant toute recherche
        L(f"anime « {s['title']} » : {etat} : {msg}")
        if etat == 'quota':
            L(f"passage arrete : « {s['title']} » et la suite reprendront au prochain passage")
            break
        if not simuler:
            d['series'][str(s['id'])] = {'titre': s['title'], 'dernier': Q.horodatage(), 'etat': etat, 'message': msg[:300]}
            ecrire_etat_anime(d)
        if etat == 'envoye':
            lignes.append(f"{s['title']} : {msg[9:]}")
            t['etat'], t['message'] = 'envoye', msg
            ecrire_ticket(t)               # suivi : rangee « En cours de telechargement » + notification a l'import
    if lignes and not simuler:
        Q.ntfy('Animés : saisons envoyées', '\n'.join(lignes)[:600], 3, 'tv')

def etat():
    for f in sorted(glob.glob(TICKETS + '/*.json')):
        x = lire_ticket(f)
        if x: print(f"{x['genre']}:{x['id']} {x.get('titre')} saison={x.get('saison')} {x['etat']} : {x.get('message')}")

def main():
    a = sys.argv[1:]
    if not a or a[0] not in ('--cycle', '--simuler', '--demander', '--anime', '--etat'): print(__doc__); return
    if a[0] == '--etat': etat(); return
    try: os.nice(10)
    except OSError: pass
    os.makedirs(Q.DONNEES, exist_ok=True)
    lock = open(VERROU, 'w')
    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('un autre traitement est en cours'); L(f"{a[0]} : un autre traitement est en cours (ameliorer.lock) : sauté"); return   # vague1-20261226 : visible au journal
    if a[0] == '--cycle':
        relancer_sans_prise()                     # series-nouveautes-20261225 (A8) : « nouvel essai le … » tenu
        if tickets_actifs(): cycle()
    elif a[0] == '--simuler' and len(a) > 1 and a[1] != '--anime': lancer_ticket(a[1], True)
    elif a[0] == '--demander' and len(a) > 1: lancer_ticket(a[1], False)
    elif a[0] == '--anime':
        seul = open(VERROU_ANIME, 'w')                # vague1-20261226 : un seul passage --anime à la fois, même verrou commun relâché
        try: fcntl.flock(seul, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            L('--anime : un autre passage anime est en cours : sauté'); return
        anime('--simuler' in a, attendre=not ('--simuler' in a or '--sans-attente' in a), verrou=lock)

if __name__ == '__main__':
    main()
