#!/usr/bin/env python3
"""series-montee.py : montee de qualite des SERIES, progressive et bornee (22/12/2026, decision de jmorin : « go pour tout »).

Trois usages, tous par le mecanisme existant (ameliorer.traiter_serie : packs de saison UNIQUE, release en cache AllDebrid, langues
conformes, aucune piste VF/VO perdue, ancien fichier en corbeille Sonarr, Q.corbeille_jours() : 14 j) :
  --recentes   saisons recentes surveillees dont les episodes ne l'etaient pas (House of the Dragon S3, The Last of Us S2, Black Mirror S7,
               The Terror S3) : profil « 2160p Remux/WEB VO (series recentes) » (HotD, TLoU) ou « 1080p VO (series SD, montee progressive) »,
               episodes de CETTE saison surveilles, recherche etalee (une serie par passage, budget de fond).
  --episodes   episodes illisibles / tronques (DBZ S05E26, Naruto Shippuden S13E10, cas réel de deux épisodes) : ancien fichier mis a la
               corbeille Sonarr (jamais supprime), puis UNE recherche ciblee de l'episode (release en cache, langues conformes).
  --appliquer  passage nocturne : au plus N series SD (defaut 2) de la liste, dans l'ordre, sous 3 gardes : budget de fond <= 150 req/h,
               <= 2 series « en cours » (envoyees, pas encore importees), espace Trident (croissance estimee + reserve 350 Go).
  --ajouter-local  (qualite-decisions-20261224, accord de jmorin du 24/12) : series du profil « Local » en 720p ou melangees, ajoutees a CETTE
               file (meme plafond de 2 series par nuit, meme reserve Trident, 1080p au plus) ; seules les saisons sous 1080p sont visees (les
               autres sont notees « faites » dans le ticket : aucune recherche) ; animes japonais toujours ecartes. --simuler (liste, cout) | --appliquer.
  --retour-serie ID  remet le profil d'avant a UNE serie, la retire de la file et liste ses anciens fichiers dans la corbeille Sonarr
               (lecture seule sans --appliquer).
usage : python3 -I series-montee.py --nuit (minuterie) | --etat | --liste | --simuler [--n N] | --appliquer [--n N] | --recentes [--simuler] | --episodes [--simuler] | --retour
        python3 -I series-montee.py --ajouter-local --simuler|--appliquer | --retour-serie ID [--appliquer]
Etat : config/qualite/series-montee.json. Retour : --retour remet le profil « Local (sans mise a niveau) » aux series passees par ce script
(les fichiers deja remplaces restent ; ancien fichier : corbeille Sonarr /srv/media/library/.corbeille/sonarr).
"""
import collections, fcntl, glob, json, os, re, shutil, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
import image_origine as IO
import choix_manuel
import ameliorer as A
try:                                                             # ia-autour-20261225 : la décision est DITE (journal de nuit), jamais devinée
    sys.path.append('/srv/media-stack/scripts/intelligence'); import journal_ecrire as JE
except Exception:                                                # le journal ne doit jamais empêcher la tâche de tourner
    class JE:
        decision = staticmethod(lambda *a, **k: False)

ETAT = Q.DONNEES + '/series-montee.json'
JOURNAL = Q.DONNEES + '/series-montee.log'
P_RECENT, P_1080, P_LOCAL = '2160p Remux/WEB VO (séries récentes)', '1080p VO (séries SD, montée progressive)', 'Local (sans mise à niveau)'
RESERVE_TRIDENT = max(350e9, Q.seuil_arret_trident_go() * 1e9)          # espace libre minimal conserve sur le Trident apres croissance estimee
GO_PAR_EPISODE_1080 = 1.4e9      # estimation d'un episode 1080p (pack de saison WEB/Bluray)
GO_MAX_EPISODE = 3.5e9          # un pack de saison depassant 3,5 Go par episode (remux, encodage lourd) est ecarte pour les series SD
EN_COURS_MAX = 2
RECENTES = {18: (3, P_RECENT, 210e9), 54: (2, P_RECENT, 185e9), 6: (7, P_1080, 15e9), 63: (3, P_1080, 15e9)}     # id Sonarr : (saison, profil, Go estimes de la saison)
# socle-20261224 : jamais en dessous du seuil d'arrêt commun (config/seuils-espace.json, 300 Go) ; avant : 200 Go en dur
RESERVE_RECENTE = max(200e9, Q.seuil_arret_trident_go() * 1e9)          # espace Trident libre conserve apres une saison recente (remux 2160p : ~26 Go par episode)
EPISODES = [('Dragon Ball Z', 5, 26), ('Naruto Shippuden', 13, 10), ('Breaking Bad', 4, 8), ('Breaking Bad', 4, 9)]
ORDRE_PRIORITAIRE = ['Breaking Bad', 'Game of Thrones', 'Lost', 'House', 'Castle (2009)', 'Stargate Atlantis', 'Teen Wolf', 'Lucifer', 'The Last Man on Earth',
                     'The Good Doctor', 'Orange Is the New Black', 'Stranger Things', 'The 100', 'Mr. Robot']

ORIGINE_LOCAL = 'local-20261224'      # qualite-decisions-20261224 : entrees ajoutees par --ajouter-local
CORBEILLE_SONARR = '/srv/media/library/.corbeille/sonarr'
GO_PAR_MIN_1080 = 0.0676              # mesure du 24/12 : mediane de 580 episodes 1080p encode / WEB de la bibliotheque (Go par minute)
ALLEGEE = re.compile(r'(?i)(\bhd[ ._-]?light\b|\b4k[ ._-]?light\b|\bmhd\b|\bmini[ ._-]?hd\b|\bhdlite\b)')   # jamais de version allegee

def L(m): Q.log(m, JOURNAL)

def dire(sid, titre, etat, msg, saison=None, abime=False):
    """ia-autour-20261225 : décision dite au journal de nuit ; ne lève jamais, ne change aucune règle. « refuse » (choix de jmorin) : rien à dire."""
    bas = (msg or '').lower()
    d = {'envoye': ('demande', 'entretien', 'le fichier était abîmé') if abime else ('demande', 'qualite', 'une meilleure version existait'),
         'termine': ('ameliore', 'qualite', 'une meilleure version existait'), 'espace': ('laisse', 'place', 'il ne restait pas assez de place sur les disques'),
         'aucune': ('laisse', 'pas_pret', "aucune version meilleure n'était prête") if re.search('rien de mieux prêt|en cache', bas) else ('laisse', 'pas_mieux', "aucune version meilleure n'a été trouvée"),
         'quota': ('laisse', 'plafond', 'le nombre prévu pour la nuit était atteint') if 'plafond' in bas else ('laisse', 'budget', 'le nombre de recherches permises était atteint') if re.search('budget|limite|créneau', bas)
         else ('laisse', 'echec', "la recherche n'a pas abouti"), 'echec': ('laisse', 'echec', "l'essai n'a pas abouti")}.get(etat)
    if d: JE.decision('qualite/series', *d, 'serie-s%s' % sid, titre=titre, saison=saison, classe='defaut' if abime else None, detail=msg)

def charger():
    try: return json.load(open(ETAT))
    except (OSError, ValueError): return {'series': [], 'recentes': {}, 'episodes': {}}

def ecrire(d):
    tmp = ETAT + '.tmp'; json.dump(d, open(tmp, 'w'), ensure_ascii=False, indent=1); os.replace(tmp, ETAT)

def profils_ids(sonarr): return {p['name']: p['id'] for p in sonarr('GET', '/qualityprofile')}

def liste_sd(sonarr):
    """Series dont >= 80 % des episodes avec fichier sont en SD (< 720p), hors animes japonais traites par media-anime (profil Anime)."""
    out = []
    for s in sonarr('GET', '/series'):
        st = s['statistics']
        if not st.get('episodeFileCount'): continue
        fichiers = sonarr('GET', f"/episodefile?seriesId={s['id']}")
        sd = sum(1 for f in fichiers if (f['quality']['quality'].get('resolution') or 0) < 720)
        if sd / max(1, len(fichiers)) >= 0.8 and len(fichiers) >= 8:
            out.append({'id': s['id'], 'titre': s['title'], 'n_sd': sd, 'anime': A.est_anime_ja(s), 'taille': st['sizeOnDisk'], 'etat': 'attente', 'ticket': None})
    prio = {t: i for i, t in enumerate(ORDRE_PRIORITAIRE)}
    out.sort(key=lambda x: (x['anime'], prio.get(x['titre'], 99), -x['n_sd']))
    return out

def espace_trident():
    return shutil.disk_usage('/srv/media/trident').free

def est_croissance(x): return max(0, x['n_sd'] * GO_PAR_EPISODE_1080 - x['taille'])

def installer_profil_wrapper(kind):
    """preparer_serie du mecanisme existant pose « WEB-DL 1080p/2160p VO » : on le remplace par nos profils (qui autorisent le remux)."""
    orig = A.preparer_serie
    def prep(sonarr, s, profil_vo):
        if kind == 'recent': profil_vo = P_RECENT if profil_vo.startswith('WEB-DL 2160p') else P_1080
        else: profil_vo = P_1080
        return orig(sonarr, s, profil_vo)
    A.preparer_serie = prep
    if kind == 'sd':                       # series SD : jamais de 2160p (disque), 1080p au mieux
        o = A.candidats_serie
        def filtre(s, num, rel, e):
            n_eps = max(1, e['n'] + e['manquants']); out = []
            for c in o(s, num, rel, e):
                q = c['rel']['quality']['quality']
                if (q.get('resolution') or 0) > 1080 or 'remux' in q['name'].lower() or re.search(r'remux', c['rel']['title'], re.I): continue     # 1080p encode / WEB seulement : le Trident n'a pas la place de remux
                if c['rel'].get('size') and c['rel']['size'] / n_eps > GO_MAX_EPISODE: continue
                # qualite-decisions-20261224 : jamais de version allegee (par le nom, en plus du format Radarr/Sonarr) ; dessin anime
                # occidental (genre Animation, VO ni francaise ni japonaise) : MULTi exige (VF + VO)
                if ALLEGEE.search(c['rel']['title']): continue
                orig = Q.code_langue((s.get('originalLanguage') or {}).get('name'))
                if 'Animation' in (s.get('genres') or []) and orig not in ('fre', 'jpn') and not A.est_anime_ja(s) \
                        and not ({'fre', orig} <= Q.langues_candidat(c['rel'])[0] or re.search(r'\bMULTI', c['rel']['title'], re.I)): continue
                out.append(c)
            return out
        A.candidats_serie = filtre
    return orig

def traiter(sonarr, radarr, prowlarr, db, entree, simuler, kind):
    t = entree.get('ticket') or A.nouveau_ticket('tv', entree['id'])
    t['origine'] = 'series-montee'        # socle-suite-20261224 (constat 6) : plafond commun de la nuit (montée de qualité, lu par ameliorer.traiter_serie)
    if kind == 'recent' and entree.get('saison'): t['saison'] = entree['saison']
    etat, msg = A.traiter_serie(radarr, sonarr, prowlarr, db, t, simuler, complement=A.est_anime_ja(sonarr('GET', f"/series/{entree['id']}")), fond=True)
    return t, etat, msg

def recentes(simuler):
    sonarr, radarr, prowlarr = Q.Arr('sonarr'), Q.Arr('radarr'), A.Prowlarr(); db = A.init_db(); d = charger()
    ids = profils_ids(sonarr)
    for sid, (saison, pnom, _) in RECENTES.items():
        s = sonarr('GET', f'/series/{sid}'); eps = [e for e in sonarr('GET', f'/episode?seriesId={sid}') if e['seasonNumber'] == saison]
        # 22/12/2026 (repli-series-20261222) : « garder mon choix » (choix_manuel) : saison ou episode garde = jamais resurveille
        gardes = choix_manuel.lire()
        if choix_manuel.saison_protegee(sid, saison, gardes) and ('tv:%d:%d' % (sid, saison)) in gardes:
            L(f"{s['title']} S{saison:02d} : « garder mon choix » sur la saison : rien n'est change"); continue
        a_surveiller = [e for e in eps if not e['monitored'] and ('tv:%d:%d:%d' % (sid, saison, e['episodeNumber'])) not in gardes]
        L(f"{'SIM ' if simuler else ''}{s['title']} S{saison:02d} : profil {s['qualityProfileId']} -> {ids[pnom]} ({pnom}), {len(a_surveiller)}/{len(eps)} episodes a surveiller")
        if simuler: continue
        rec = d['recentes'].setdefault(str(sid), {'titre': s['title'], 'saison': saison, 'profil_avant': s['qualityProfileId'], 'monitored_eps_avant': [e['id'] for e in eps if e['monitored']]})
        s['qualityProfileId'] = ids[pnom]; s['monitored'] = True
        for se in s['seasons']:
            if se['seasonNumber'] == saison: se['monitored'] = True
        sonarr('PUT', f'/series/{sid}', s)
        if a_surveiller: sonarr('PUT', '/episode/monitor', {'episodeIds': [e['id'] for e in a_surveiller], 'monitored': True})
        ecrire(d)
    print('profils et surveillance poses' if not simuler else '[simulation]')

def plafond_avant_recherche(titre, classe=None):
    """erreurs-optimisation-20261225 : le plafond de nuit est contrôlé AVANT toute requête aux indexeurs (cas réel :
    9 requêtes pour deux saisons, puis refus). Nuit pleine -> aucune recherche. Contrôle pur (taille 0 : rien
    n'est compté) ; le contrôle avec la taille réelle reste fait par ameliorer.traiter_serie avant l'envoi."""
    return Q.plafond_autoriser('series-montee', 'saison', 0, classe, titre=titre)


def recherche_recente(simuler, sid):
    """Une recherche (traiter_serie sur la saison) pour la serie recente `sid` : appele passage par passage (etale)."""
    sonarr, radarr, prowlarr = Q.Arr('sonarr'), Q.Arr('radarr'), A.Prowlarr(); db = A.init_db(); d = charger()
    saison, _, estime = RECENTES[sid]; rec = d['recentes'][str(sid)]
    if espace_trident() - estime < RESERVE_RECENTE:
        L(f"{rec['titre']} S{saison:02d} : espace Trident insuffisant ({espace_trident()/1e9:.0f} Go libres, +{estime/1e9:.0f} estimes) : reporte"); return 'espace', 'espace'
    if not simuler:
        okc, rc = plafond_avant_recherche('%s S%02d' % (rec['titre'], saison), (rec.get('ticket') or {}).get('classe'))
        if not okc:
            dire(sid, rec['titre'], 'quota', rc, saison)
            L(f"recente {rec['titre']} S{saison:02d} : {rc} : aucune recherche, reporte"); return 'quota', rc
    entree = {'id': sid, 'saison': saison, 'ticket': rec.get('ticket')}
    installer_profil_wrapper('recent')
    t, etat, msg = traiter(sonarr, radarr, prowlarr, db, entree, simuler, 'recent')
    L(f"recente {rec['titre']} S{saison:02d} : {etat} : {msg}")
    if not simuler:
        rec.update(etat=etat, message=msg, ticket=t, dernier=Q.horodatage())
        dire(sid, rec['titre'], etat, msg, saison)
        if etat == 'envoye': t['etat'], t['message'] = etat, msg; A.ecrire_ticket(t)
        ecrire(d)
    return etat, msg

def episodes(simuler):
    sonarr = Q.Arr('sonarr'); d = charger(); series = {s['title']: s for s in sonarr('GET', '/series')}
    for titre, sai, num in EPISODES:
        s = series[titre]; cle = f"{s['id']}-S{sai:02d}E{num:02d}"
        eps = [e for e in sonarr('GET', f"/episode?seriesId={s['id']}") if e['seasonNumber'] == sai and e['episodeNumber'] == num]
        if not eps: L(f'{titre} S{sai}E{num} : episode introuvable'); continue
        e = eps[0]
        if cle in d['episodes'] and d['episodes'][cle].get('etat') in ('envoye', 'termine'): continue
        L(f"{'SIM ' if simuler else ''}{titre} S{sai:02d}E{num:02d} (episode {e['id']}, fichier {e.get('episodeFileId')}) : fichier defectueux -> recherche ciblee ; l'ancien fichier reste en place jusqu'a l'import controle du remplacant")
        if simuler: continue
        okc, rc = Q.plafond_autoriser('series-montee', 'saison', 0, 'defaut', titre='%s S%02d' % (titre, sai))   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
        if not okc: L(f'{titre} S{sai:02d}E{num:02d} : {rc} : reporte'); break
        ep = d['episodes'].setdefault(cle, {'titre': titre, 'episode_id': e['id'], 'fichier_id': e.get('episodeFileId')})
        # erreurs-optimisation-20261225 : JAMAIS de mise en corbeille avant l'import du remplaçant (cas réel : deux épisodes
        # retirés sans remplaçant). L'ancien fichier part en corbeille par Sonarr AU MOMENT de l'import (remplaçant)
        # ou par l'import manuel de suivre_episodes(), jamais avant.
        if e.get('episodeFileId'):
            f = sonarr('GET', f"/episodefile/{e['episodeFileId']}"); ep['ancien_chemin'] = f['path']; ep['ancienne_taille'] = f['size']
        ecrire(d)
        if not e['monitored']: sonarr('PUT', '/episode/monitor', {'episodeIds': [e['id']], 'monitored': True})
        ok, det = Q.budget_requetes(max(6, Q.cout_recherche_sonarr(s, saison=sai, episode=True)), fond=True)   # anime-20261223 : cout reel
        if not ok: ep['etat'] = 'attente'; L(f'budget de fond depasse ({det}) : recherche reportee'); ecrire(d); continue
        A.pause_recherche()
        rel = sonarr('GET', f"/release?episodeId={e['id']}", delai=600)
        choix = None
        orig = Q.code_langue((s.get('originalLanguage') or {}).get('name'))
        cands = []
        for r in rel or []:
            if r.get('protocol') != 'torrent' or not r.get('infoHash') or r.get('fullSeason'): continue
            if any('Unknown Series' in x or 'smaller than' in x or 'larger than' in x for x in r.get('rejections', [])): continue
            if r['quality']['quality']['name'] in ('Unknown', 'BR-DISK', 'Raw-HD', 'DVD-R', 'HDTV-2160p'): continue
            if Q.proscrite(r, s.get('runtime')): continue   # image-origine-20261225 : allégée prouvée par le débit
            if IO.refus_nom(r.get('title'), s.get('id'), e.get('absoluteEpisodeNumber')): continue   # image-origine-20261225
            if not A.langue_ok_serie(s, {'fre', orig} if A.est_anime_ja(s) else {orig}, r)[0]: continue
            cands.append(r)
        cands.sort(key=lambda r: (r['quality']['quality'].get('resolution', 0), r.get('customFormatScore', 0), r.get('seeders', 0)), reverse=True)
        for r in cands[:6]:
            if Q.en_cache_alldebrid(r['infoHash'].lower()): choix = r; break
        if not choix:
            ep.update(etat='aucune', message='aucune release conforme en cache : nouvel essai plus tard'); L(f"  {titre} S{sai:02d}E{num:02d} : {ep['message']}"); dire(s['id'], titre, 'aucune', ep['message'], sai, True); ecrire(d); continue
        ok, g = A.quota_ok(Q.Arr('radarr'), sonarr, choix['indexer'])
        if not ok: ep.update(etat='attente', message=f'creneau indexeur ({g} grabs/h)'); ecrire(d); continue
        try: sonarr('POST', '/release', choix); ep.update(etat='envoye', release=choix['title'][:90], date=Q.horodatage(), message='envoye', hash=choix['infoHash'].upper()); Q.plafond_noter('series-montee', 'saison', choix.get('size', 0), '%s S%02d' % (titre, sai), 'defaut')
        except Exception as ex: ep.update(etat='attente', message='envoi en echec ' + type(ex).__name__)
        L(f"  {titre} S{sai:02d}E{num:02d} : {ep['etat']} {ep.get('release', '')}")
        dire(s['id'], titre, 'envoye' if ep['etat'] == 'envoye' else 'echec', ep.get('message'), sai, True)
        ecrire(d); time.sleep(30)

def suivre_episodes(sonarr, d, simuler=False, mesurer=None):
    """erreurs-optimisation-20261225 : suivi d'un épisode défectueux envoyé. Le remplaçant est importé par Sonarr (l'ancien part en
    corbeille À l'import) ; si Sonarr bloque l'import (« pas une montée » : même qualité que le fichier abîmé), import manuel du seul
    épisode visé. Puis mesure du nouveau fichier : lisible -> « termine » ; illisible -> « alerte » (l'ancien est en corbeille Q.corbeille_jours() jours)."""
    import pistes_mesure as P
    mesurer = mesurer or P.mesurer
    for cle, ep in d['episodes'].items():
        if ep.get('etat') not in ('envoye', 'import') or not ep.get('hash'):
            continue
        sid = int(cle.split('-')[0])
        q = [x for x in (sonarr('GET', '/queue?pageSize=500') or {}).get('records', []) if (x.get('downloadId') or '').upper() == ep['hash']]
        if q:
            x = q[0]
            if (x.get('trackedDownloadState') or '').lower() in ('importblocked', 'importpending') and not ep.get('import_manuel') and not simuler:
                items = sonarr('GET', '/manualimport?downloadId=%s&seriesId=%d&filterExistingFiles=false' % (ep['hash'], sid)) or []
                files = [{'path': i['path'], 'seriesId': sid, 'episodeIds': [ep['episode_id']], 'quality': i.get('quality'), 'languages': i.get('languages') or [],
                          'releaseGroup': i.get('releaseGroup') or '', 'downloadId': ep['hash'], 'indexerFlags': i.get('indexerFlags') or 0,
                          'releaseType': 'singleEpisode'}
                         for i in items if ep['episode_id'] in [e_['id'] for e_ in (i.get('episodes') or [])]]
                if files:
                    sonarr('POST', '/command', {'name': 'ManualImport', 'importMode': 'auto', 'files': files[:1]})
                    ep.update(etat='import', import_manuel=True, message='import du remplaçant (l\'ancien fichier part en corbeille à ce moment-là)')
            continue
        e = sonarr('GET', '/episode/%d' % ep['episode_id'])
        if not e.get('hasFile') or e.get('episodeFileId') == ep.get('fichier_id'):
            continue                                   # pas encore importé : rien n'a été retiré
        f = sonarr('GET', '/episodefile/%d' % e['episodeFileId'])
        m = mesurer(f['path'], 25)
        lisible = bool(m and not m.get('erreur') and m.get('video'))
        ep.update(etat='termine' if lisible else 'alerte', nouveau_fichier=f['id'], mesure='lisible' if lisible else 'illisible : ' + str((m or {}).get('erreur'))[:80],
                  message='remplaçant importé et lu' if lisible else 'remplaçant importé mais illisible : l\'ancien est en %s' % Q.corbeille_texte())
    return d


ESSAIS_MAX = 3      # series-nouveautes-20261225 (A6) : une série en échec est reprise au plus 3 fois (packs déjà essayés jamais renvoyés : tentatives)


def suivre_fin(x, tj):
    """A6 : la série prend l'état ET la phrase du ticket de suivi (plus d'« Envoyé » sur une série en échec) ; un échec devient « nouvel
    essai » (état attente) tant que ESSAIS_MAX n'est pas atteint."""
    msg = tj.get('message') or ''
    if tj['etat'] == 'termine':
        x['etat'], x['message'] = 'termine', msg
    else:
        x['essais'] = int(x.get('essais') or 0) + 1
        if x['essais'] < ESSAIS_MAX:
            x['etat'], x['message'] = 'attente', 'Échec, nouvel essai (%d sur %d) : %s' % (x['essais'] + 1, ESSAIS_MAX, msg)
        else:
            x['etat'], x['message'] = 'echec', 'Échec après %d essais : %s' % (x['essais'], msg)
    if isinstance(x.get('ticket'), dict):
        x['ticket'].update(etat=tj['etat'], message=msg)
    return x


def en_cours(sonarr, d):
    return [x for x in d['series'] if x['etat'] == 'envoye']

def appliquer(simuler, n):
    sonarr, radarr, prowlarr = Q.Arr('sonarr'), Q.Arr('radarr'), A.Prowlarr(); db = A.init_db(); d = charger()
    if not d['series']: d['series'] = liste_sd(sonarr); ecrire(d); L(f"liste construite : {len(d['series'])} series")
    # suivi : une serie « envoyee » devient « terminee » quand le ticket de suivi l'est (media-ameliorer l'ecrit)
    finis = []
    for x in en_cours(sonarr, d):
        tk = os.path.join(A.TICKETS, f"tv-{x['id']}.json")
        for f in sorted(os.listdir(A.TICKETS)) if os.path.isdir(A.TICKETS) else []:
            tj = A.lire_ticket(os.path.join(A.TICKETS, f))
            if tj and tj.get('genre') == 'tv' and str(tj.get('id')) == str(x['id']) and tj.get('etat') in ('termine', 'echec'):
                suivre_fin(x, tj); finis.append((x['id'], x['titre'], tj['etat'], tj.get('message')))
    if not simuler:
        if A.tickets_actifs() and len(A.tickets_actifs()) > 3: L('trop de tickets actifs : report'); return
    ecrire(d) if not simuler else None
    for f in finis if not simuler else ():
        dire(*f)
    faits = 0
    installer_profil_wrapper('sd')
    if not simuler and not any(x['etat'] in ('attente', 'espace', 'quota') for x in d['series']):
        Q.plafond_rendre('series-montee')         # option A : aucune série à monter cette nuit : la part garantie revient aux autres
    for x in d['series']:
        if faits >= n: break
        if x['etat'] == 'aucune' and str(x.get('message', '')).startswith('Rien de mieux prêt') and \
                time.time() - time.mktime(time.strptime(x.get('dernier', '2000-01-01 00:00:00'), '%Y-%m-%d %H:%M:%S')) >= A.DELAI_REESSAI_J * 86400:
            x['etat'] = 'attente'                 # series-nouveautes-20261225 (A8) : « nouvel essai le … » tenu
        if x['etat'] not in ('attente', 'espace', 'quota'): continue
        if len(en_cours(sonarr, d)) >= EN_COURS_MAX and not simuler: L('deja 2 series en cours : arret du passage'); break
        libre = espace_trident(); croiss = est_croissance(x)
        if libre - croiss < RESERVE_TRIDENT:
            if not simuler and x['etat'] != 'espace': dire(x['id'], x['titre'], 'espace', f"{libre/1e9:.0f} Go libres, +{croiss/1e9:.0f} Go estimes")     # dit une fois, pas chaque nuit
            x['etat'] = 'espace'; x['message'] = f"espace Trident insuffisant ({libre/1e9:.0f} Go libres, +{croiss/1e9:.0f} Go estimes, reserve {RESERVE_TRIDENT/1e9:.0f})"
            L(f"{x['titre']} : {x['message']}"); continue
        if not simuler:
            okc, rc = plafond_avant_recherche(x['titre'], (x.get('ticket') or {}).get('classe'))
            if not okc: dire(x['id'], x['titre'], 'quota', rc); L(f"{x['titre']} : {rc} : aucune recherche, arret du passage"); break
        ok, det = Q.budget_requetes(12, fond=True)
        if not ok: L(f'budget de fond depasse ({det}) : arret'); break
        t, etat, msg = traiter(sonarr, radarr, prowlarr, db, x, simuler, 'sd')
        L(f"{'SIM ' if simuler else ''}{x['titre']} : {etat} : {msg}")
        faits += 1
        if simuler: continue
        x['ticket'] = t; x['message'] = msg; x['dernier'] = Q.horodatage()
        dire(x['id'], x['titre'], etat, msg)
        if etat == 'envoye': x['etat'] = 'envoye'; t['etat'], t['message'] = etat, msg; A.ecrire_ticket(t)
        elif etat == 'aucune': x['etat'] = 'aucune'
        elif etat in ('refuse',): x['etat'] = 'refuse'
        else: x['etat'] = 'quota'
        ecrire(d)
        if etat == 'quota': break

def nuit():
    """Passage nocturne : episodes defectueux en attente, UNE recherche de saison recente, puis N series SD."""
    d = charger()
    try:
        suivre_episodes(Q.Arr('sonarr'), d); ecrire(d)       # erreurs-optimisation-20261225 : import contrôlé des remplaçants envoyés
    except Exception as ex:
        L(f'suivi des episodes : {type(ex).__name__}')
    if any(e.get('etat') in ('attente', None) or (e.get('etat') == 'aucune' and time.time() - time.mktime(time.strptime(e.get('date', Q.horodatage()), '%Y-%m-%d %H:%M:%S')) > 7 * 86400) for e in d['episodes'].values()):
        for k, e in d['episodes'].items():
            if e.get('etat') in ('attente', 'aucune'): e['etat'] = 'attente'
        ecrire(d); episodes(False)
    for sid in RECENTES:
        r = d['recentes'].get(str(sid), {})
        if r.get('etat') in ('envoye', 'termine'): continue
        if r.get('etat') in ('aucune', 'espace') and time.time() - time.mktime(time.strptime(r.get('dernier', '2000-01-01 00:00:00'), '%Y-%m-%d %H:%M:%S')) < 3 * 86400: continue
        recherche_recente(False, sid); break
    appliquer(False, 2)

def retour():
    sonarr = Q.Arr('sonarr'); ids = profils_ids(sonarr); d = charger(); n = 0
    for x in d['series']:
        if x.get('etat') in ('envoye', 'termine') or x.get('ticket'):
            s = sonarr('GET', f"/series/{x['id']}"); s['qualityProfileId'] = ids[P_LOCAL]; sonarr('PUT', f"/series/{x['id']}", s); n += 1
    for sid, r in d['recentes'].items():
        s = sonarr('GET', f'/series/{sid}'); s['qualityProfileId'] = r['profil_avant']; sonarr('PUT', f'/series/{sid}', s); n += 1
    print(n, 'series remises sur leur profil d avant')

def etat():
    d = charger(); c = collections.Counter(x['etat'] for x in d['series'])
    print('series SD :', dict(c), '| espace Trident libre', round(espace_trident() / 1e9), 'Go')
    for x in d['series'][:60]: print(f"  {x['id']:>3} {x['titre'][:34]:<34} {x['n_sd']:>4} ep SD {x['taille']/1e9:6.1f} Go {x['etat']:<8} {x.get('message', '')[:80]}")
    for k, r in d['recentes'].items(): print('  recente', r['titre'], 'S%02d' % r['saison'], r.get('etat', 'profil pose'), r.get('message', '')[:80])
    for k, r in d['episodes'].items(): print('  episode', k, r['titre'], r.get('etat'), r.get('message', '')[:60])

def liste_local(sonarr, deja):
    """qualite-decisions-20261224 : series du profil « Local » ayant des episodes sous 1080p, absentes de la file. -> (entrees, ecartees)"""
    ids = profils_ids(sonarr); out, ecartees = [], []
    for s in sonarr('GET', '/series'):
        if s['qualityProfileId'] != ids[P_LOCAL] or s['id'] in deja or not s['statistics'].get('episodeFileCount'): continue
        fic = {f['id']: f for f in sonarr('GET', f"/episodefile?seriesId={s['id']}")}
        par = collections.defaultdict(list)
        for e in sonarr('GET', f"/episode?seriesId={s['id']}"):
            if e['seasonNumber'] > 0 and e.get('episodeFileId') in fic: par[e['seasonNumber']].append(fic[e['episodeFileId']])
        visees = sorted(n for n, l in par.items() if any((f['quality']['quality'].get('resolution') or 0) < 1080 for f in l))
        if not visees: continue
        if A.est_anime_ja(s) or s.get('seriesType') == 'anime':
            ecartees.append((s['id'], s['title'], 'animé japonais : jamais dans cette montée')); continue
        if not re.match(r'^/data/(trident/series|library/tv)/', s.get('path', '')):
            ecartees.append((s['id'], s['title'], 'hors de la bibliothèque')); continue
        fl = [f for n in visees for f in par[n]]
        actuel = sum(f['size'] for f in fl)
        minutes = sum(Q.duree_s((f.get('mediaInfo') or {}).get('runTime')) / 60 or s.get('runtime') or 40 for f in fl)
        sd = sum(1 for f in fl if (f['quality']['quality'].get('resolution') or 0) < 720)
        t = A.nouveau_ticket('tv', s['id']); t['faits'] = sorted(n for n in par if n not in visees)     # saisons deja en 1080p : aucune recherche
        out.append({'id': s['id'], 'titre': s['title'], 'n_sd': len(fl), 'anime': False, 'taille': actuel, 'taille_serie': s['statistics'].get('sizeOnDisk', 0),
                    'etat': 'attente', 'ticket': t, 'origine': ORIGINE_LOCAL, 'saisons_visees': visees, 'profil_avant': s['qualityProfileId'],
                    'estime_apres': minutes * GO_PAR_MIN_1080 * 1e9, 'part_sd': sd / len(fl), 'chemin': s.get('path')})
    out.sort(key=lambda x: (-x['part_sd'], x['estime_apres'] - x['taille']))     # SD d'abord, puis la croissance la plus faible
    return out, ecartees

def ajouter_local(simuler):
    sonarr = Q.Arr('sonarr'); d = charger()
    out, ecartees = liste_local(sonarr, {x['id'] for x in d['series']})
    tot = 0
    for i, x in enumerate(out, 1):
        cr = max(0, x['estime_apres'] - x['taille']); tot += cr
        print(f"{i:>2} {x['id']:>3} {x['titre'][:32]:<32} saisons {','.join(map(str, x['saisons_visees'])):<14} {x['n_sd']:>3} ep. {x['taille']/1e9:6.1f} Go -> ~{x['estime_apres']/1e9:6.1f} Go (+{cr/1e9:.0f})"
              + ('  [dossier lie au pool WD]' if os.path.islink(x['chemin'].replace('/data/trident/series', '/srv/media/trident/Séries')) else ''))
    for i_, t_, r_ in ecartees: print(f"   ecartee {i_:>3} {t_} : {r_}")
    print(f"{len(out)} series a ajouter ; croissance estimee {tot/1e9:+.0f} Go (1080p encode/WEB, {GO_PAR_MIN_1080} Go/min) ; espace Trident libre {espace_trident()/1e9:.0f} Go")
    if simuler: print('[simulation] rien ecrit'); return
    pos = next((i for i, x in enumerate(d['series']) if x.get('anime')), len(d['series']))      # avant les animes, apres les series deja en file
    d['series'][pos:pos] = out; ecrire(d)
    L(f"ajout de {len(out)} series du profil Local (qualite-decisions-20261224) en position {pos + 1} ; ecartees : {', '.join(t for _, t, _ in ecartees) or 'aucune'}")
    print(f"ajoutees en position {pos + 1} a {pos + len(out)} sur {len(d['series'])}")

def retour_serie(sid, appliquer):
    sonarr = Q.Arr('sonarr'); d = charger(); ids = profils_ids(sonarr)
    x = next((e for e in d['series'] if e['id'] == sid), None)
    if not x: print('serie absente de la file'); return
    s = sonarr('GET', f'/series/{sid}'); dossier = os.path.basename(s['path'])
    print(f"{x['titre']} : etat {x['etat']}, profil {s['qualityProfileId']} -> {x.get('profil_avant', ids[P_LOCAL])} (Local)")
    corb = os.path.join(CORBEILLE_SONARR, dossier)
    anciens = sorted(glob.glob(os.path.join(glob.escape(corb), '**', '*.*'), recursive=True)) if os.path.isdir(corb) else []
    vid = [f for f in anciens if re.search(r'\.(mkv|mp4|avi|m4v|ts)$', f, re.I)]
    print(f"anciens fichiers dans la corbeille Sonarr ({corb}) : {len(vid)} video(s)")
    for f in vid[:60]: print('  ', f)
    if vid: print(f"pour les remettre : supprimer d'abord les nouveaux episodes dans Sonarr (ils vont a la corbeille), puis deplacer ces fichiers vers {s['path'].replace('/data/trident/series', '/srv/media/trident/Séries').replace('/data/library', '/srv/media/library')} et Sonarr > Actualiser")
    if not appliquer: print('(lecture seule : ajouter --appliquer pour remettre le profil et retirer la serie de la file)'); return
    s['qualityProfileId'] = x.get('profil_avant', ids[P_LOCAL]); sonarr('PUT', f'/series/{sid}', s)
    x['etat'] = 'retire'; x['message'] = 'retour du %s (--retour-serie)' % time.strftime('%d/%m %H:%M'); ecrire(d)
    L(f"retour-serie {sid} {x['titre']} : profil remis, retiree de la file"); print('fait')

def main():
    a = sys.argv[1:]
    if not a: print(__doc__); return
    try: os.nice(10)
    except OSError: pass
    if a[0] == '--etat': etat(); return
    if a[0] == '--liste':
        for x in liste_sd(Q.Arr('sonarr')): print(x['id'], x['titre'], x['n_sd'], 'anime' if x['anime'] else '', f"+{est_croissance(x)/1e9:.0f} Go")
        return
    if a[0] == '--retour': retour(); return
    os.makedirs(Q.DONNEES, exist_ok=True)
    lock = open(A.VERROU, 'w')
    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError: print('un autre traitement est en cours'); return
    simuler = '--simuler' in a
    n = int(a[a.index('--n') + 1]) if '--n' in a else 2
    if a[0] == '--ajouter-local' and a[1:] in (['--simuler'], ['--appliquer']): ajouter_local(simuler)
    elif a[0] == '--retour-serie' and len(a) in (2, 3) and a[1].isdigit() and a[2:] in ([], ['--appliquer']): retour_serie(int(a[1]), '--appliquer' in a)
    elif a[0] in ('--ajouter-local', '--retour-serie'): print(__doc__)
    elif a[0] == '--recentes': recentes(simuler)
    elif a[0] == '--recherche-recente': recherche_recente(simuler, int(a[1]))
    elif a[0] == '--episodes': episodes(simuler)
    elif a[0] == '--nuit': nuit()
    elif a[0] in ('--simuler', '--appliquer'): appliquer(a[0] == '--simuler', n)

if __name__ == '__main__':
    main()
