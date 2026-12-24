#!/usr/bin/env python3
"""series-montee.py : montee de qualite des SERIES, progressive et bornee (22/12/2026, decision de jmorin : « go pour tout »).

Trois usages, tous par le mecanisme existant (ameliorer.traiter_serie : packs de saison UNIQUE, release en cache AllDebrid, langues
conformes, aucune piste VF/VO perdue, ancien fichier en corbeille Sonarr 60 j) :
  --recentes   saisons recentes surveillees dont les episodes ne l'etaient pas (House of the Dragon S3, The Last of Us S2, Black Mirror S7,
               The Terror S3) : profil « 2160p Remux/WEB VO (series recentes) » (HotD, TLoU) ou « 1080p VO (series SD, montee progressive) »,
               episodes de CETTE saison surveilles, recherche etalee (une serie par passage, budget de fond).
  --episodes   episodes illisibles / tronques (DBZ S05E26, Naruto Shippuden S13E10, Breaking Bad S04E08 et E09) : ancien fichier mis a la
               corbeille Sonarr (jamais supprime), puis UNE recherche ciblee de l'episode (release en cache, langues conformes).
  --appliquer  passage nocturne : au plus N series SD (defaut 2) de la liste, dans l'ordre, sous 3 gardes : budget de fond <= 150 req/h,
               <= 2 series « en cours » (envoyees, pas encore importees), espace Trident (croissance estimee + reserve 350 Go).
usage : python3 -I series-montee.py --nuit (minuterie) | --etat | --liste | --simuler [--n N] | --appliquer [--n N] | --recentes [--simuler] | --episodes [--simuler] | --retour
Etat : config/qualite/series-montee.json. Retour : --retour remet le profil « Local (sans mise a niveau) » aux series passees par ce script
(les fichiers deja remplaces restent ; ancien fichier : corbeille Sonarr /srv/media/library/.corbeille/sonarr).
"""
import collections, fcntl, json, os, re, shutil, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
import choix_manuel
import ameliorer as A

ETAT = Q.DONNEES + '/series-montee.json'
JOURNAL = Q.DONNEES + '/series-montee.log'
P_RECENT, P_1080, P_LOCAL = '2160p Remux/WEB VO (séries récentes)', '1080p VO (séries SD, montée progressive)', 'Local (sans mise à niveau)'
RESERVE_TRIDENT = 350e9          # espace libre minimal conserve sur le Trident apres croissance estimee
GO_PAR_EPISODE_1080 = 1.4e9      # estimation d'un episode 1080p (pack de saison WEB/Bluray)
GO_MAX_EPISODE = 3.5e9          # un pack de saison depassant 3,5 Go par episode (remux, encodage lourd) est ecarte pour les series SD
EN_COURS_MAX = 2
RECENTES = {18: (3, P_RECENT, 210e9), 54: (2, P_RECENT, 185e9), 6: (7, P_1080, 15e9), 63: (3, P_1080, 15e9)}     # id Sonarr : (saison, profil, Go estimes de la saison)
RESERVE_RECENTE = 200e9          # espace Trident libre conserve apres une saison recente (remux 2160p : ~26 Go par episode)
EPISODES = [('Dragon Ball Z', 5, 26), ('Naruto Shippuden', 13, 10), ('Breaking Bad', 4, 8), ('Breaking Bad', 4, 9)]
ORDRE_PRIORITAIRE = ['Breaking Bad', 'Game of Thrones', 'Lost', 'House', 'Castle (2009)', 'Stargate Atlantis', 'Teen Wolf', 'Lucifer', 'The Last Man on Earth',
                     'The Good Doctor', 'Orange Is the New Black', 'Stranger Things', 'The 100', 'Mr. Robot']

def L(m): Q.log(m, JOURNAL)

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
                out.append(c)
            return out
        A.candidats_serie = filtre
    return orig

def traiter(sonarr, radarr, prowlarr, db, entree, simuler, kind):
    t = entree.get('ticket') or A.nouveau_ticket('tv', entree['id'])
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

def recherche_recente(simuler, sid):
    """Une recherche (traiter_serie sur la saison) pour la serie recente `sid` : appele passage par passage (etale)."""
    sonarr, radarr, prowlarr = Q.Arr('sonarr'), Q.Arr('radarr'), A.Prowlarr(); db = A.init_db(); d = charger()
    saison, _, estime = RECENTES[sid]; rec = d['recentes'][str(sid)]
    if espace_trident() - estime < RESERVE_RECENTE:
        L(f"{rec['titre']} S{saison:02d} : espace Trident insuffisant ({espace_trident()/1e9:.0f} Go libres, +{estime/1e9:.0f} estimes) : reporte"); return 'espace', 'espace'
    entree = {'id': sid, 'saison': saison, 'ticket': rec.get('ticket')}
    installer_profil_wrapper('recent')
    t, etat, msg = traiter(sonarr, radarr, prowlarr, db, entree, simuler, 'recent')
    L(f"recente {rec['titre']} S{saison:02d} : {etat} : {msg}")
    if not simuler:
        rec.update(etat=etat, message=msg, ticket=t, dernier=Q.horodatage())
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
        L(f"{'SIM ' if simuler else ''}{titre} S{sai:02d}E{num:02d} (episode {e['id']}, fichier {e.get('episodeFileId')}) : fichier defectueux -> corbeille Sonarr puis recherche ciblee")
        if simuler: continue
        ep = d['episodes'].setdefault(cle, {'titre': titre, 'episode_id': e['id'], 'fichier_id': e.get('episodeFileId')})
        if e.get('episodeFileId'):
            f = sonarr('GET', f"/episodefile/{e['episodeFileId']}"); ep['ancien_chemin'] = f['path']; ep['ancienne_taille'] = f['size']
            sonarr('DELETE', f"/episodefile/{e['episodeFileId']}")             # Sonarr : fichier vers la corbeille (recycleBin) : jamais supprime
            ep['mis_en_corbeille'] = Q.horodatage()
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
            if any(c['name'] in Q.PROSCRITS for c in r.get('customFormats', [])): continue
            if not A.langue_ok_serie(s, {'fre', orig} if A.est_anime_ja(s) else {orig}, r)[0]: continue
            cands.append(r)
        cands.sort(key=lambda r: (r['quality']['quality'].get('resolution', 0), r.get('customFormatScore', 0), r.get('seeders', 0)), reverse=True)
        for r in cands[:6]:
            if Q.en_cache_alldebrid(r['infoHash'].lower()): choix = r; break
        if not choix:
            ep.update(etat='aucune', message='aucune release conforme en cache : nouvel essai plus tard'); L(f"  {titre} S{sai:02d}E{num:02d} : {ep['message']}"); ecrire(d); continue
        ok, g = A.quota_ok(Q.Arr('radarr'), sonarr, choix['indexer'])
        if not ok: ep.update(etat='attente', message=f'creneau indexeur ({g} grabs/h)'); ecrire(d); continue
        try: sonarr('POST', '/release', choix); ep.update(etat='envoye', release=choix['title'][:90], date=Q.horodatage(), message='envoye')
        except Exception as ex: ep.update(etat='attente', message='envoi en echec ' + type(ex).__name__)
        L(f"  {titre} S{sai:02d}E{num:02d} : {ep['etat']} {ep.get('release', '')}")
        ecrire(d); time.sleep(30)

def en_cours(sonarr, d):
    return [x for x in d['series'] if x['etat'] == 'envoye']

def appliquer(simuler, n):
    sonarr, radarr, prowlarr = Q.Arr('sonarr'), Q.Arr('radarr'), A.Prowlarr(); db = A.init_db(); d = charger()
    if not d['series']: d['series'] = liste_sd(sonarr); ecrire(d); L(f"liste construite : {len(d['series'])} series")
    # suivi : une serie « envoyee » devient « terminee » quand le ticket de suivi l'est (media-ameliorer l'ecrit)
    for x in en_cours(sonarr, d):
        tk = os.path.join(A.TICKETS, f"tv-{x['id']}.json")
        for f in sorted(os.listdir(A.TICKETS)) if os.path.isdir(A.TICKETS) else []:
            tj = A.lire_ticket(os.path.join(A.TICKETS, f))
            if tj and tj.get('genre') == 'tv' and str(tj.get('id')) == str(x['id']) and tj.get('etat') in ('termine', 'echec'): x['etat'] = 'termine' if tj['etat'] == 'termine' else 'echec'
    if not simuler:
        if A.tickets_actifs() and len(A.tickets_actifs()) > 3: L('trop de tickets actifs : report'); return
    ecrire(d) if not simuler else None
    faits = 0
    installer_profil_wrapper('sd')
    for x in d['series']:
        if faits >= n: break
        if x['etat'] not in ('attente', 'espace', 'quota'): continue
        if len(en_cours(sonarr, d)) >= EN_COURS_MAX and not simuler: L('deja 2 series en cours : arret du passage'); break
        libre = espace_trident(); croiss = est_croissance(x)
        if libre - croiss < RESERVE_TRIDENT:
            x['etat'] = 'espace'; x['message'] = f"espace Trident insuffisant ({libre/1e9:.0f} Go libres, +{croiss/1e9:.0f} Go estimes, reserve {RESERVE_TRIDENT/1e9:.0f})"
            L(f"{x['titre']} : {x['message']}"); continue
        ok, det = Q.budget_requetes(12, fond=True)
        if not ok: L(f'budget de fond depasse ({det}) : arret'); break
        t, etat, msg = traiter(sonarr, radarr, prowlarr, db, x, simuler, 'sd')
        L(f"{'SIM ' if simuler else ''}{x['titre']} : {etat} : {msg}")
        faits += 1
        if simuler: continue
        x['ticket'] = t; x['message'] = msg; x['dernier'] = Q.horodatage()
        if etat == 'envoye': x['etat'] = 'envoye'; t['etat'], t['message'] = etat, msg; A.ecrire_ticket(t)
        elif etat == 'aucune': x['etat'] = 'aucune'
        elif etat in ('refuse',): x['etat'] = 'refuse'
        else: x['etat'] = 'quota'
        ecrire(d)
        if etat == 'quota': break

def nuit():
    """Passage nocturne : episodes defectueux en attente, UNE recherche de saison recente, puis N series SD."""
    d = charger()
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
    if a[0] == '--recentes': recentes(simuler)
    elif a[0] == '--recherche-recente': recherche_recente(simuler, int(a[1]))
    elif a[0] == '--episodes': episodes(simuler)
    elif a[0] == '--nuit': nuit()
    elif a[0] in ('--simuler', '--appliquer'): appliquer(a[0] == '--simuler', n)

if __name__ == '__main__':
    main()
