#!/usr/bin/env python3
"""File « remux / piste sans perte » (19/12/2026, decision de jmorin : « ok pour tout le reste »).

Films 2160p sans piste audio sans perte (audit audio du 19/12) et films signales « piste audio manquante » / « duree incoherente »
par le controle d'integrite, a remplacer par une MEILLEURE version conforme, par le mecanisme existant (ameliorer.traiter_film : memes
regles de langue, release en cache AllDebrid, ancien fichier en corbeille Radarr). Differences, volontaires :
  - la release doit etre un REMUX avec piste SANS PERTE (TrueHD, DTS-HD MA, DTS:X) quand la file l'exige (motif « sans-perte ») ;
    pas de cut « Extended / Unrated / Director's » si le fichier actuel n'en est pas un (la duree changerait) ;
  - coherence-20261225 (accord de jmorin, 25/12) : 5 remux par nuit pour la file, 35 sur 7 jours, ne comptant que SES envois
    (journal file-remux-envois.jsonl), toujours sous le plafond commun de la nuit et la garde d'espace. Avant :
  - qualite-decisions-20261224 (decision D1 de jmorin, 24/12) : jusqu'a 3 remplacements par NUIT (qualite_lib.rythme() : par_nuit),
    partages avec l'audit du vendredi (meme table `remplacements`, nuit de 12:00 a 12:00), et jamais au-dela du plafond de 7 jours
    glissants de l'audit (lu dans media-qualite-audit.service.d : 21/7 j) ; garde d'espace : rien si le Trident a moins de 300 Go libres
    (qualite_lib.garde_espace_trident, seuil reglable dans config/qualite/rythme.json ; ligne dans le bilan du matin, pas de notification) ;
    et toujours sous le plafond commun de la nuit (config/plafond-nuit.json : 8 films, 3 saisons, 400 Go, toutes files confondues) ;
    avant le 24/12 : UN film par passage, 3 par 7 jours pour la file ;
  - budget des indexeurs de FOND : <= 150 req/h par indexeur (qualite_lib.budget_requetes(fond=True)) ; 1 recherche toutes les 25 s ;
    grabs/h <= 7 par indexeur ; rien pendant l'audit hebdomadaire ; verrou commun avec ameliorer.py.
Aucune suppression : l'ancien fichier va dans la corbeille Radarr (qualite_lib.corbeille_jours() : 14 jours) ; retour d'un remplacement : qualite-audit.py --retour N.

usage : python3 -I file-remux.py --etat
        python3 -I file-remux.py --ajouter ID[,ID...] [--motif sans-perte|integrite-audio|integrite-duree|tronque|allegee|langue|langue-inconnue|qualite] [--prio N]
            (22/12/2026 : prio 1 langue P1 et fichiers defectueux, 3 langue inconnue P3, 4 gain de qualite P4 ; « tronque » accepte une version de meme niveau ;
             un passage examine jusqu'a MAX_EXAMENS films, s'arrete au premier remplacement envoye, plafonds inchanges)
        python3 -I file-remux.py --simuler [--n N | --ids ID,ID]   examine N films en attente (defaut 2) ou ceux indiques, n'ecrit rien
        python3 -I file-remux.py --appliquer           un passage (minuterie media-remux-file.timer, 03:10)
        python3 -I file-remux.py --retour              arrete la minuterie, met la file de cote (les remplacements deja faits restent : qualite-audit.py --retour N)
"""
import datetime, fcntl, glob, json, os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
import ameliorer as A
try:                                                             # ia-autour-20261225 : la décision est DITE (journal de nuit), jamais devinée
    sys.path.append('/srv/media-stack/scripts/intelligence'); import journal_ecrire as JE
except Exception:                                                # le journal ne doit jamais empêcher la tâche de tourner
    class JE:
        decision = staticmethod(lambda *a, **k: False)

FILE = Q.DONNEES + '/file-remux.json'
PART_PROPRE = 35                     # coherence-20261225 (accord de jmorin, 25/12) : 5 par nuit x 7 (avant : 21) ; ne compte que les envois de la file
PAR_NUIT_FILE = 5                    # coherence-20261225 : 5 remux par nuit pour la file, ses PROPRES envois seulement (l'audit et les autres files ne
                                     # comptent plus) ; toujours sous le plafond commun (config/plafond-nuit.json : 8 films, 400 Go) et la garde d'espace
ENVOIS = Q.DONNEES + '/file-remux-envois.jsonl'   # journal des envois de la file (la table `remplacements` perd la marque « file-remux » à la clôture)
MAX_EXAMENS = 12                     # examens (1 recherche chacun, 25 s d'ecart) par passage (avant : 6 ; jusqu'a 3 envois par nuit desormais)
RETENTE_J = 7                        # « aucune meilleure version » : nouvel examen apres 7 jours
CUT = re.compile(r'\b(extended|unrated|director.?s|final cut|imax|theatrical)\b', re.I)
# qualite-decisions-20261224 : « jamais de version allegee » aussi par le nom (en plus du format Radarr « Version allegee » de PROSCRITS)
ALLEGEE = re.compile(r'(?i)(\bhd[ ._-]?light\b|\b4k[ ._-]?light\b|\bmhd\b|\bmini[ ._-]?hd\b|\bhdlite\b)')
SANS_PERTE_MIN = 3                   # rang audio : DTS-HD MA 3, TrueHD 4, DTS:X 5, TrueHD Atmos 6

def L(m): Q.log(m, Q.DONNEES + '/file-remux.log')

def plafond_audit():
    for f in glob.glob('/etc/systemd/system/media-qualite-audit.service.d/*.conf'):
        m = re.findall(r'--max-remplacements\s+(\d+)', open(f).read())
        if m: return int(m[-1])
    return 30

def charger():
    try: return json.load(open(FILE))
    except (OSError, ValueError): return {'films': []}

def ecrire(d):
    os.makedirs(Q.DONNEES, exist_ok=True)
    tmp = FILE + '.tmp'
    json.dump(d, open(tmp, 'w'), ensure_ascii=False, indent=1); os.replace(tmp, FILE)

def envois_propres(depuis):
    """Nombre d'envois de la FILE depuis `depuis` (datetime). Journal amorcé depuis file-remux.json (champ « envoye ») au premier appel."""
    if not os.path.exists(ENVOIS):
        try:
            lignes = [json.dumps({'date': e['envoye'], 'id': e['id'], 'amorce': True}) for e in charger()['films'] if e.get('envoye')]
            with open(ENVOIS, 'a') as f:
                f.write(''.join(x + '\n' for x in lignes))
        except OSError:
            pass
    lim = depuis.strftime('%Y-%m-%d %H:%M:%S'); n = 0
    try:
        for l in open(ENVOIS):
            try:
                n += json.loads(l).get('date', '') >= lim
            except ValueError:
                continue
    except OSError:
        pass
    return n

def noter_envoi(film_id, remplacement):
    with open(ENVOIS, 'a') as f:
        f.write(json.dumps({'date': Q.horodatage(), 'id': film_id, 'remplacement': remplacement}) + '\n')

def propres_nuit():
    return envois_propres(Q.debut_nuit())

def propres_7j():
    return envois_propres(Q.maintenant() - datetime.timedelta(days=7))

def remplacements_7j(db, propres=False):
    lim = (Q.maintenant() - datetime.timedelta(days=7)).strftime('%Y-%m-%d %H:%M:%S')
    sql = "SELECT COUNT(*) FROM remplacements WHERE date>? AND statut NOT IN ('annule','refuse')" + (" AND detail LIKE '%file-remux%'" if propres else '')
    return db.execute(sql, (lim,)).fetchone()[0]

def prochaine_place(db):
    """Date/heure a partir de laquelle un remplacement redevient possible (plafond audit et part propre)."""
    lim7 = datetime.timedelta(days=7)
    def attente(sql, cap):
        dates = sorted(datetime.datetime.strptime(r[0], '%Y-%m-%d %H:%M:%S') for r in db.execute(sql))
        dates = [d for d in dates if d + lim7 > datetime.datetime.now()]
        return None if len(dates) < cap else dates[len(dates) - cap] + lim7
    a = attente("SELECT date FROM remplacements WHERE statut NOT IN ('annule','refuse')", plafond_audit())
    b = attente("SELECT date FROM remplacements WHERE statut NOT IN ('annule','refuse') AND detail LIKE '%file-remux%'", PART_PROPRE)
    c = [x for x in (a, b) if x]
    return max(c) if c else None

def filtre_candidats(exiger_sans_perte, actuel_cut, gain_lang=False):
    original = Q.candidats
    def f(film, etat, releases):
        out = []
        for c in original(film, etat, releases):
            t = c['rel']['title']
            if ALLEGEE.search(t) or Q.est_allegee(t): continue      # erreurs-optimisation-20261225 (F2) : « BluRay Light » aussi
            if CUT.search(t) and not (actuel_cut or CUT.search(etat.get('chemin', ''))): continue
            if exiger_sans_perte and (c['audio'] < SANS_PERTE_MIN or 'remux' not in c['rel']['quality']['quality']['name'].lower()
                                      and not re.search(r'remux', t, re.I)): continue
            if gain_lang and not Q.gain_langue(film, etat['langues'], c['rel']): continue      # « piste manquante » : la release doit apporter la piste
            out.append(c)
        return out
    return f

def examiner(radarr, sonarr, db, e, simuler):
    t = A.nouveau_ticket('movie', e['id'])
    t['origine'] = 'file-remux'           # socle-suite-20261224 (constat 6) : plafond commun de la nuit : corrections de défauts avant les montées
    t['classe'] = 'defaut' if e.get('motif') in ('tronque', 'allegee', 'integrite-audio', 'langue', 'pire') else 'qualite'   # audit-expert-integration-20261224 : « pire » (SD, MP3 stéréo) servi avant les montées
    film = radarr('GET', f"/movie/{e['id']}")
    exiger = e['motif'] == 'sans-perte'
    original, original_mq = Q.candidats, Q.meilleur_que
    Q.candidats = filtre_candidats(exiger, bool(CUT.search(((film.get('movieFile') or {}).get('relativePath')) or '')), e['motif'] in ('integrite-audio', 'langue'))
    # qualite-decisions-20261224 : « allegee » (version allegee possedee, decision D8) : une version COMPLETE de meme niveau (ou mieux) suffit
    if e['motif'] in ('tronque', 'allegee'):   # fichier tronque / illisible : une version de MEME niveau (ou mieux) est acceptee, jamais une moins bonne
        Q.meilleur_que = lambda c, etat: c['tier'] >= etat['tier']
    try: etat, msg = A.traiter_film(radarr, sonarr, db, t, simuler)
    finally: Q.candidats, Q.meilleur_que = original, original_mq
    return t, etat, msg

def etat_cmd():
    d = charger(); db = A.init_db()
    print(f"plafond audit {plafond_audit()}/7 j : {remplacements_7j(db)} en cours de fenetre ; part de la file {PART_PROPRE} : {remplacements_7j(db, True)} ; prochaine place : {prochaine_place(db) or 'maintenant'}")
    ok, libre, seuil = Q.garde_espace_remplacement('file-remux --etat', ecrire=False)
    print(f"file : {propres_nuit()}/{PAR_NUIT_FILE} envois cette nuit, {propres_7j()}/{PART_PROPRE} sur 7 jours ; toutes files : {Q.remplacements_nuit(db)} remplacements cette nuit ; disque des corbeilles (pool) {libre:.0f} Go libres (seuil {seuil}) : {'ok' if ok else 'GARDE D ESPACE : aucun remplacement'}")
    for e in d['films']: print(f"{e['id']:>5} {e.get('titre','?')[:38]:<38} {e['motif']:<15} {e['etat']:<9} {e.get('message','')[:100]}")

def ajouter(ids, motif, prio=5):
    d = charger(); radarr = Q.Arr('radarr'); vus = {e['id'] for e in d['films']}
    for i in ids:
        if i in vus: print(f'{i} deja dans la file'); continue
        f = radarr('GET', f'/movie/{i}')
        d['films'].append({'id': i, 'titre': f['title'], 'motif': motif, 'ajoute': Q.horodatage(), 'etat': 'attente', 'message': '', 'dernier_examen': 0, 'prio': prio})
        print(f"ajoute {i} {f['title']} ({motif})")
    ecrire(d)

def passage(simuler, n, ids=None):
    d = charger()
    if not d['films']: print('file vide'); return
    radarr, sonarr = Q.Arr('radarr'), Q.Arr('sonarr'); db = A.init_db()
    if not simuler:
        if subprocess.run(['systemctl', 'is-active', '--quiet', 'media-qualite-audit.service']).returncode == 0:
            L('audit hebdomadaire en cours : passage ignore'); return
        # coherence-20261225 : la file ne compte plus que SES envois (5 par nuit, 35 sur 7 jours) ; plafond commun et garde d'espace inchangés
        if propres_7j() >= PART_PROPRE: L(f'part de la file atteinte ({propres_7j()}/{PART_PROPRE} sur 7 jours)'); print('part atteinte'); return
        if propres_nuit() >= PAR_NUIT_FILE: L(f'plafond de la nuit de la file atteint ({propres_nuit()}/{PAR_NUIT_FILE})'); print('plafond de la nuit atteint'); return
        ok, libre, seuil = Q.garde_espace_remplacement('file-remux', classe='defaut')   # début de passage : seuil le plus bas des classes de la file
        if not ok: L(f'garde d espace : disque des corbeilles (pool) {libre:.0f} Go libres < {seuil} Go : aucun remplacement'); print('garde d espace'); return
        g = Q.grabs_derniere_heure(radarr)
        if max(g.values() or [0]) > 7 or len(radarr('GET', '/queue?pageSize=200')['records']) > 3: L('grabs/h ou file Radarr trop charges : report'); return
        if A.tickets_actifs(): L('un ticket « meilleure qualite » est actif : report'); return
    ok, det = Q.budget_requetes(8, fond=True)
    if not ok: L(f'budget de fond depasse ({det}) : report'); print('budget', det); return
    maintenant = time.time()
    att = [e for e in d['films'] if e['etat'] == 'attente' or (e['etat'] == 'aucune' and maintenant - e.get('dernier_examen', 0) > RETENTE_J * 86400)]
    if ids: att = [e for e in d['films'] if e['id'] in ids]
    if not simuler and not ids and not any(e.get('motif') not in ('tronque', 'allegee', 'integrite-audio', 'langue', 'pire') for e in att):
        Q.plafond_rendre('file-remux')            # option A : aucune montée à examiner cette nuit : la part garantie revient aux autres
    bt = Q.bientot('file-remux')                    # intelligence-20261224 : à classe égale, ce qui sera regardé bientôt passe d'abord
    att.sort(key=lambda e: (e.get('prio', 5), Q.rang_bientot(bt, e.get('id')), e.get('dernier_examen', 0)))     # prio 1 = langue (P1) / fichier defectueux, 3 = langue inconnue (P3), 4 = gain de qualite (P4)
    examines, envoyes = 0, 0
    for e in att[:(n if simuler else MAX_EXAMENS)]:
        if not simuler and examines:
            ok, det = Q.budget_requetes(8, fond=True)       # budget de fond verifie avant CHAQUE examen supplementaire
            if not ok: L(f'budget de fond depasse ({det}) : arret du passage'); break
            # qualite-decisions-20261224 : apres un envoi, toutes les gardes sont relues avant l'examen suivant
            if propres_nuit() >= PAR_NUIT_FILE or propres_7j() >= PART_PROPRE:
                L('plafond de la nuit (ou des 7 jours) de la file atteint : fin du passage'); break
            ok, libre, seuil = Q.garde_espace_remplacement('file-remux', classe='defaut' if e.get('motif') in ('tronque', 'allegee', 'integrite-audio', 'langue') else 'qualite')
            if not ok: L(f'garde d espace : disque des corbeilles (pool) {libre:.0f} Go libres < {seuil} Go : fin du passage'); break
            g = Q.grabs_derniere_heure(radarr)
            if max(g.values() or [0]) > 7 or len(radarr('GET', '/queue?pageSize=200')['records']) > 3: L('grabs/h ou file Radarr trop charges : fin du passage'); break
            if A.tickets_actifs() and not envoyes: L('un ticket « meilleure qualite » est actif : fin du passage'); break
        if not simuler:                                                                   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
            okc, rc = Q.plafond_autoriser('file-remux', 'film', 0, 'defaut' if e.get('motif') in ('tronque', 'allegee', 'integrite-audio', 'langue') else 'qualite')
            if not okc:
                JE.decision('qualite/file-remux', 'laisse', 'plafond', 'le nombre prévu pour la nuit était atteint', 'film-r%d' % e['id'], titre=e.get('titre'), detail=rc)
                L(rc + ' : fin du passage'); break
        examines += 1
        t, etat, msg = examiner(radarr, sonarr, db, e, simuler)
        print(f"{e['id']} {e.get('titre')} : {etat} : {msg}")
        L(f"{'SIM ' if simuler else ''}film:{e['id']} {e.get('titre')} : {etat} : {msg}")
        if simuler: continue
        e['dernier_examen'] = int(maintenant); e['message'] = msg
        if etat in ('aucune', 'echec'):                    # ia-autour-20261225 : l'envoi et le plafond sont déjà dits par ameliorer.traiter_film
            rai, pq = (('echec', "l'essai n'a pas abouti") if etat == 'echec' else ('a_toi', 'on y perdrait quelque chose') if 'à choisir' in msg
                       else ('pas_pret', "la meilleure version n'était pas disponible tout de suite") if 'rien de complet prêt' in msg
                       else ('pas_mieux', "aucune version meilleure n'a été trouvée"))
            JE.decision('qualite/file-remux', 'laisse', rai, pq, 'film-r%d' % e['id'], titre=e.get('titre'), classe=t.get('classe'), detail=msg)
        if etat == 'envoye':
            e['etat'] = 'envoye'; e['envoye'] = Q.horodatage()
            t['etat'], t['message'] = etat, msg; A.ecrire_ticket(t)           # suivi + ntfy a l'import par media-ameliorer
            noter_envoi(e['id'], t.get('remplacement'))
            if t.get('remplacement'):
                db.execute("UPDATE remplacements SET detail=COALESCE(detail||' ','')||'file-remux' WHERE id=?", (t['remplacement'],)); db.commit()
            Q.ntfy('Remux : ' + e['titre'], msg, 3, 'sparkles', categorie='meilleure', **Q.options_film_id(e['id']))
        elif etat == 'aucune': e['etat'] = 'aucune'
        elif etat in ('refuse',): e['etat'] = 'abandon'
        # quota / echec : reste en attente
        ecrire(d)
        if etat == 'envoye': envoyes += 1               # qualite-decisions-20261224 : on continue jusqu'au plafond de la nuit (gardes relues)
        if etat == 'quota': break                       # limite des indexeurs : on s'arrete

def retour():
    subprocess.run(['systemctl', 'disable', '--now', 'media-remux-file.timer'])
    if os.path.exists(FILE): os.replace(FILE, FILE + '.retour-' + time.strftime('%Y%m%d-%H%M%S'))
    print('minuterie arretee, file mise de cote')

def main():
    a = sys.argv[1:]
    if not a: print(__doc__); return
    try: os.nice(10)
    except OSError: pass
    if a[0] == '--etat': etat_cmd(); return
    if a[0] == '--ajouter':
        motif = a[a.index('--motif') + 1] if '--motif' in a else 'sans-perte'
        ajouter([int(x) for x in a[1].split(',')], motif, int(a[a.index('--prio') + 1]) if '--prio' in a else 5); return
    if a[0] == '--retour': retour(); return
    if a[0] not in ('--simuler', '--appliquer'): print(__doc__); return
    os.makedirs(Q.DONNEES, exist_ok=True)
    lock = open(A.VERROU, 'w')
    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError: print('un autre traitement est en cours'); return
    passage(a[0] == '--simuler', int(a[a.index('--n') + 1]) if '--n' in a else 2,
            {int(x) for x in a[a.index('--ids') + 1].split(',')} if '--ids' in a else None)

if __name__ == '__main__':
    main()
