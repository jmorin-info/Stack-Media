#!/usr/bin/env python3
"""Audit « meilleure version disponible » (films Radarr, Trident compris) + propositions pour les series Sonarr.

Pour chaque film : qualite REELLE actuelle (ffprobe/dovi_tool) comparee a la meilleure release des indexeurs (C411, TorrentLeech)
qui (1) respecte les regles de langue, (2) est EN CACHE AllDebrid, (3) est strictement meilleure dans la hierarchie de l'AM6B+ :
  Remux 2160p DV P7 FEL > MEL > P8/HDR10 > WEB-DL 2160p DV > Bluray 2160p encode > Remux 1080p > Bluray 1080p > WEB-DL 1080p ;
  audio : TrueHD Atmos > DTS:X > TrueHD > DTS-HD MA > DD+ Atmos > reste.
GAIN DE LANGUE (18/12/2026, decision de l'orchestrateur) : une release est AUSSI candidate si sa qualite est au moins EGALE
(tier >= et audio >= a tier egal) et qu'elle rend le titre conforme aux regles de langue alors que le fichier actuel ne l'est pas
(VF seule -> MULTi pour la prise de vues reelles et les dessins animes, -> MULTi avec japonais pour les animes ; jamais un film
francais ; aucune piste locale perdue : une VOSTFR seule, qui perdrait la VF, n'est pas retenue). Priorite dans le plafond :
gains de langue des films de PRIORITE_LANGUE (pilote VF clos le 18/12), puis autres gains de langue, puis gains de qualite.
Ces films (profil 10 « Local », non surveilles) sont examines en tete de chaque passage ; le profil adapte n'est pose qu'au grab.
Remplacement : meme methode que le remplacement VF (profil Radarr adapte pose au moment du grab, release choisie envoyee a Radarr,
ancien fichier -> corbeille Radarr (Q.corbeille_jours() : 14 jours), verification apres import par qualite-dv-file.py).

usage : python3 -I qualite-audit.py --simuler | --appliquer [options]
  --max-recherches N     films examines par passage (defaut 400 ; ~25 s par film : les moins recemment examines d'abord)
  --max-remplacements N  plafond sur 7 jours glissants (defaut 30)
  --films ID,ID          limiter a ces films Radarr
  --duree-max H          arret apres H heures (defaut 11)
  --series               propositions Sonarr (saisons en 720p/SD), rien n'est applique
  --retour ID            annule un remplacement (profil/surveillance d'avant) et indique ou est l'ancien fichier
  --etat                 liste les remplacements recents
Limites : <= 9 grabs/h/indexeur AU TOTAL (pilote de remplacement VF inclus) ; 1 recherche toutes les 25 s.
"""
import json, os, re, sys, time, datetime, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
import choix_manuel as CM   # pwa-versions-20261222
try:                                                             # ia-autour-20261225 : la décision est DITE (journal de nuit), jamais devinée
    sys.path.append('/srv/media-stack/scripts/intelligence'); import journal_ecrire as JE
except Exception:                                                # le journal ne doit jamais empêcher la tâche de tourner
    class JE:
        decision = staticmethod(lambda *a, **k: False)

JOURNAL = Q.DONNEES + '/audit.log'
PAUSE_RECHERCHE = 25
# 18/12/2026 : films du pilote VF restes en VF seule (liste A de revue-langues-20261218.py, 34) + Annabelle : La Maison du mal (606,
# piste « und ») + Ratchet et Clank (365, dessin anime VF seule). Examines en premier ; leurs gains de langue passent en tete du plafond.
PRIORITE_LANGUE = {30, 52, 263, 495, 496, 505, 553, 579, 587, 638, 639, 640, 641, 654, 677, 702, 709, 720, 754, 774, 775,
                   781, 782, 798, 816, 823, 829, 833, 846, 906, 907, 915, 917, 935, 606, 365}
# 19/12/2026 (V3-04, B2-14) : + tous les films etrangers en VF seule (pistes reelles mediaInfo/ffprobe), liste tenue par
# arr-donnees-justes.py et qualite-dv-file.py (controle apres chaque import) dans config/qualite/vf-seule.json.
VF_SEULE = Q.DONNEES + '/vf-seule.json'
try:
    PRIORITE_LANGUE = PRIORITE_LANGUE | {int(x['id']) for x in json.load(open(VF_SEULE)).get('vf_seule', [])}
except (OSError, ValueError, KeyError, TypeError):
    pass
PILOTE_CAND = '/srv/media-stack/plan/trident/remplacement-vf-etat/cand2.json'   # films du pilote VF (termine le 15/12/2026 : pilote_actif() renvoie toujours False)

def L(m): Q.log(m, JOURNAL)

def dire(film, effet, raison, pourquoi, **plus):
    """ia-autour-20261225 : décision dite au journal de nuit ; jamais en simulation."""
    if '--appliquer' in sys.argv:
        JE.decision('qualite/audit', effet, raison, pourquoi, 'film-%s' % film['tmdbId'] if film.get('tmdbId') else 'film-r%s' % film['id'], titre=film.get('title'), **plus)

def ids_pilote():
    if not Q.pilote_actif():
        return set()
    try:
        return {int(x['id']) for x in json.load(open(PILOTE_CAND))}
    except Exception:
        return set()

def remplacements_7j(db):
    lim = (Q.maintenant() - datetime.timedelta(days=7)).strftime('%Y-%m-%d %H:%M:%S')
    return db.execute("SELECT COUNT(*) FROM remplacements WHERE date>? AND statut NOT IN ('annule','refuse')", (lim,)).fetchone()[0]

def deja_tente(db, film_id, hash_):
    return db.execute('SELECT 1 FROM tentatives WHERE film_id=? AND release=?', (film_id, hash_)).fetchone() is not None

def en_cours(db, film_id):
    return db.execute("SELECT 1 FROM remplacements WHERE film_id=? AND statut='grabbed'", (film_id,)).fetchone() is not None

def cooldown(db, film_id, jours=45):
    lim = (Q.maintenant() - datetime.timedelta(days=jours)).strftime('%Y-%m-%d %H:%M:%S')
    return db.execute("SELECT 1 FROM remplacements WHERE film_id=? AND date>? AND statut NOT IN ('annule','refuse')", (film_id, lim)).fetchone() is not None

def phase_enquete(radarr, db, films, args):
    """Recherche des meilleures releases pour les films les moins recemment examines ; retourne la liste des propositions."""
    exclus = ids_pilote()
    file_attente = {q['movieId'] for q in radarr('GET', '/queue?pageSize=200')['records'] if q.get('movieId')}
    lignes = {r['film_id']: r for r in db.execute('SELECT * FROM audit')}
    pool = []
    for f in films:
        if not f.get('hasFile') or f['id'] in exclus or f['id'] in file_attente or en_cours(db, f['id']):
            continue
        if CM.film_protege(f['id']):   # pwa-versions-20261222 : « garder mon choix » : version choisie à la main, jamais remplacée
            continue
        if args['films'] and f['id'] not in args['films']:
            continue
        e = Q.etat_film(db, f)
        if e is None or (e['tier'] >= 100 and Q.conforme_langue(f, e['langues'])):
            continue
        l = lignes.get(f['id'])
        derniere = l['derniere_recherche'] if l else '0000'
        pool.append((0 if f['id'] in PRIORITE_LANGUE else 1, derniere, e['tier'], f, e))
    if not args['films']:
        pool.sort(key=lambda x: (x[0], x[1], x[2]))     # films PRIORITE_LANGUE d'abord, puis jamais examines, puis les plus faibles
    pool = pool[:args['max_recherches']]
    L(f"enquete : {len(pool)} films a examiner (sur {len(films)} films)")
    props = []; fin = time.time() + args['duree_max'] * 3600
    diag = []      # diagnostic de langue des films non conformes (rapport)
    for i, (_, _, _, film, etat) in enumerate(pool):
        if time.time() > fin:
            L('duree maximale atteinte, fin de l\'enquete'); break
        t0 = time.time()
        # 18/12/2026 (indexeurs-debit) : tache de fond -> attend que les indexeurs prives soient sous 150 req/h (reserve interactive)
        while not Q.budget_requetes(4, fond=True)[0] and time.time() < fin:
            time.sleep(120)
        if time.time() > fin:
            L('duree maximale atteinte (budget de requetes), fin de l\'enquete'); break
        try:
            rel = radarr('GET', f"/release?movieId={film['id']}", delai=300)
        except Exception as ex:
            L(f"  recherche en echec pour {film['title']} : {type(ex).__name__}"); time.sleep(60); continue
        if not rel:
            # 18/12/2026 : liste vide = le plus souvent indexeurs suspendus (429, limite Prowlarr 300 requetes/h) : on attend 5 min
            # et on reessaie une fois ; sinon le film n'est PAS marque « a jour » (il sera repris au passage suivant)
            L(f"  aucune release pour {film['title']} (indexeurs limites ?) : nouvel essai dans 5 min"); time.sleep(300)
            try: rel = radarr('GET', f"/release?movieId={film['id']}", delai=300)
            except Exception: rel = []
            if not rel:
                L(f"  toujours aucune release pour {film['title']} : non examine")
                if not Q.conforme_langue(film, etat['langues']):
                    diag.append((film, etat, 'non examine : aucune release renvoyee (indexeurs limites ?)', None))
                continue
        cands = Q.candidats(film, etat, rel)
        meilleur = None; motif = None
        if not Q.conforme_langue(film, etat['langues']):
            # (b) gain de langue a qualite au moins egale, sans perte de piste
            langue = [c for c in cands if Q.gain_langue(film, etat['langues'], c['rel'])]
            egales = [c for c in langue if au_moins_egal(c, etat)]
            for c in egales:
                h = c['rel']['infoHash']
                if deja_tente(db, film['id'], h):
                    continue
                if Q.en_cache_alldebrid(h):
                    meilleur = c; motif = 'langue'; break
            if meilleur: d = 'gain de langue en cache'
            elif egales: d = f"{len(egales)} release(s) MULTi de qualite >= mais pas en cache"
            elif langue: d = f"MULTi seulement en qualite inferieure (meilleure : {langue[0]['rel']['quality']['quality']['name']})"
            else:
                vost = vostfr_seule(film, etat, rel)
                d = 'aucune MULTi' + (f" ; VOSTFR seule de qualite >= (perdrait la VF, non retenue) : {vost[:70]}" if vost else '')
            diag.append((film, etat, d, meilleur))
        if not meilleur:
            # (a) strictement meilleure en qualite, langues conformes (comportement d'origine)
            for c in cands:
                if not Q.meilleur_que(c, etat):
                    v_ = Q.verdict_remplacement(c, etat)
                    if v_[0] == 'a-choisir':
                        Q.noter_a_choisir(film, c['rel'], v_[1])   # proposée à jmorin dans la page (a-choisir.py), jamais prise ici
                    continue                 # audit-expert-integration-20261224 : un « à choisir » (son perdu...) n'arrête plus l'examen
                h = c['rel']['infoHash']
                if deja_tente(db, film['id'], h):
                    continue
                cache = Q.en_cache_alldebrid(h)
                if cache:
                    import mesure_avant_prise as MAP   # audit-expert-integration-20261224, lot 2 (c5_mesure_avant_prise) : mesurée avant la prise
                    garder, c, motif_m = MAP.confirmer(film, c, etat)
                    if not garder:
                        L(f"  {film['title']} : {c['rel']['title'][:80]} écartée après mesure ({motif_m})")
                        continue
                    meilleur = c; motif = 'qualite'; break
        verdict = ('gain de langue' if motif == 'langue' else 'meilleure') if meilleur else ('aucune meilleure en cache' if any(Q.meilleur_que(c, etat) for c in cands) else 'a jour')
        if verdict == 'aucune meilleure en cache':
            dire(film, 'laisse', 'pas_pret', "la meilleure version n'était pas disponible tout de suite")
        db.execute('INSERT OR REPLACE INTO audit VALUES (?,?,?,?,?)', (film['id'], Q.horodatage(), etat['tier'] + etat['audio'] / 10,
                   json.dumps({'titre': meilleur['rel']['title'], 'tier': meilleur['tier'], 'dv': meilleur['dv'], 'motif': motif}) if meilleur else None, verdict))
        db.commit()
        if meilleur:
            gain = meilleur['tier'] - etat['tier']
            props.append({'film': film, 'etat': etat, 'cand': meilleur, 'gain': gain, 'motif': motif, 'prio': film['id'] in PRIORITE_LANGUE})
            L(f"  PROPOSITION{' [LANGUE]' if motif == 'langue' else ''} {film['title']} ({film['year']}) : {Q.libelle_etat(etat)} {'/'.join(sorted(etat['langues'])) or '?'} [tier {etat['tier']:.0f}] -> {meilleur['rel']['quality']['quality']['name']} {meilleur['dv']} audio{meilleur['audio']} {'/'.join(sorted(Q.langues_candidat(meilleur['rel'])[0]))} [tier {meilleur['tier']:.0f}] {meilleur['rel']['title'][:90]}")
        if (i + 1) % 25 == 0:
            L(f"  ... {i + 1}/{len(pool)} examines, {len(props)} propositions")
        time.sleep(max(0, PAUSE_RECHERCHE - (time.time() - t0)))
    # priorite dans le plafond : gains de langue des films PRIORITE_LANGUE, autres gains de langue, puis gains de qualite
    props.sort(key=lambda p: (0 if p['motif'] == 'langue' and p['prio'] else 1 if p['motif'] == 'langue' else 2, -p['gain'], p['film']['title']))
    return props, diag

def au_moins_egal(c, etat):
    """Qualite au moins egale : tier superieur, ou meme tier et audio au moins egal."""
    return c['tier'] > etat['tier'] or (c['tier'] == etat['tier'] and c['audio'] >= etat['audio'])

def vostfr_seule(film, etat, releases):
    """Diagnostic seulement : titre de la meilleure release VO+ST FR (sans VF) de qualite >= qui rendrait le titre conforme
    mais perdrait la VF locale ; elle n'est JAMAIS retenue (regle : aucune piste locale perdue)."""
    if 'fre' not in etat['langues']:
        return None
    sans_vf = {**etat, 'langues': set()}
    for c in Q.candidats(film, sans_vf, releases):
        cand, _ = Q.langues_candidat(c['rel'])
        if 'fre' not in cand and Q.conforme_langue(film, cand) and au_moins_egal(c, etat) \
                and re.search(r'\b(VOSTFR|SUBFRENCH)\b', c['rel']['title'], re.I):
            return c['rel']['title']
    return None

def lancer_remplacement(radarr, db, p, seuil):
    """Pose le profil adapte puis envoie la release choisie a Radarr. Retourne (ok, detail)."""
    film = radarr('GET', f"/movie/{p['film']['id']}"); c = p['cand']; r = c['rel']
    h = r['infoHash']; etat = Q.etat_film(db, film, sonder=False)
    profil = Q.profil_cible(film, r)
    avant = (film['qualityProfileId'], int(film['monitored']))
    film['qualityProfileId'] = profil; film['monitored'] = True
    radarr('PUT', f"/movie/{film['id']}", film)
    def revenir():
        f2 = radarr('GET', f"/movie/{film['id']}"); f2['qualityProfileId'] = avant[0]; f2['monitored'] = bool(avant[1]); radarr('PUT', f"/movie/{film['id']}", f2)
    try:
        # recherche fraiche : Radarr note la release avec le NOUVEAU profil ; on refuse tout ce qu'il ne juge pas acceptable
        rel = radarr('GET', f"/release?movieId={film['id']}", delai=300)
        cible = [x for x in rel if x.get('infoHash') == h]
        if not cible:
            revenir(); return False, 'release disparue des indexeurs'
        x = cible[0]
        if x['rejected']:
            revenir(); return False, 'refusee par Radarr : ' + '; '.join(x['rejections'])[:160]
        detail = None
        if p.get('motif') == 'langue':
            if not Q.gain_langue(film, etat['langues'], x):
                revenir(); return False, 'gain de langue non confirme par la recherche fraiche'
            orig = Q.code_langue((film.get('originalLanguage') or {}).get('name'))
            attendu = (Q.langues_candidat(x)[0] & ({'fre', orig} | etat['langues'])) - {'und', 'unk', ''}
            detail = 'gain-langue attendu ' + '/'.join(sorted(attendu))   # controle apres import : qualite-dv-file.py
        db.execute('INSERT INTO tentatives VALUES (?,?,?,?)', (film['id'], h, Q.horodatage(), 'envoyee'))
        radarr('POST', '/release', x)
        Q.plafond_noter('qualite-audit', 'film', x.get('size', 0), film.get('title', ''))   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
        db.execute('''INSERT INTO remplacements(film_id,titre,date,statut,ancien_fichier_id,ancien_chemin,ancien_rang,ancien_langues,ancien_dv,release,release_rang,attendu_dv,
                      profil_avant,monitored_avant,profil_pose,indexeur,detail) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                   (film['id'], film['title'], Q.horodatage(), 'grabbed', etat['fichier_id'], etat['chemin'], etat['tier'], '/'.join(sorted(etat['langues'])), etat['dv'],
                    x['title'], c['tier'], c['dv'], avant[0], avant[1], profil, x['indexer'], detail))
        db.commit()
        return True, f"profil {profil}, {x['indexer']}" + (f", {detail}" if detail else '')
    except Exception as ex:
        revenir(); return False, 'erreur ' + type(ex).__name__

def phase_application(radarr, db, props, args):
    restant = args['max_remplacements'] - remplacements_7j(db)
    # qualite-decisions-20261224 (decision D1 de jmorin) : au plus rythme()['par_nuit'] (3) remplacements par nuit, partages avec la file remux
    restant = min(restant, Q.rythme()['par_nuit'] - Q.remplacements_nuit(db))
    L(f"application : {len(props)} propositions, plafond restant {restant} (nuit {Q.remplacements_nuit(db)}/{Q.rythme()['par_nuit']}, 7 j {remplacements_7j(db)}/{args['max_remplacements']})")
    faits = []
    fin = time.time() + args['duree_max'] * 3600
    def reste_dit(p, raison, pourquoi):                    # le passage s'arrête à p : p et les propositions suivantes sont laissées
        for x in props[props.index(p):]:
            dire(x['film'], 'laisse', raison, pourquoi, go=round((x['cand']['rel'].get('size') or 0) / 1e9, 1))
    for p in props:
        if restant <= 0:
            reste_dit(p, 'plafond', 'le nombre prévu pour la nuit ou la semaine était atteint')
            L('plafond atteint (nuit ou 7 jours)'); break
        ok_esp, libre, seuil = Q.garde_espace_remplacement('qualite-audit')
        if not ok_esp:
            reste_dit(p, 'place', 'il ne restait pas assez de place sur les disques')
            L(f'garde d espace : disque des corbeilles (pool) {libre:.0f} Go libres < {seuil} Go : aucun remplacement'); break
        okc, rc = Q.plafond_autoriser('qualite-audit', 'film', p['cand']['rel'].get('size', 0))   # socle-suite-20261224 (constat 6) : plafond commun de la nuit
        if not okc:
            reste_dit(p, 'plafond_go' if ' Go' in rc else 'plafond', 'la place ou le nombre prévus pour la nuit étaient atteints')
            L(rc + ' : fin du passage'); break
        while True:
            if time.time() > fin:
                L('duree maximale atteinte'); return faits
            g = Q.grabs_derniere_heure(radarr); idx = p['cand']['rel']['indexer']
            seuil = 7       # g <= 7 : apres notre grab le total est <= 8 ; le pilote VF (cap = 9 - grabs) garde 1 de marge
            if g.get(idx, 0) <= seuil and len(radarr('GET', '/queue?pageSize=200')['records']) <= 3:
                break
            time.sleep(300)
        ok, detail = lancer_remplacement(radarr, db, p, seuil)
        L(f"  {'LANCE' if ok else 'ECARTE'} {p['film']['title']} : {detail}")
        dire(p['film'], 'demande' if ok else 'laisse', ('langue' if p['motif'] == 'langue' else 'qualite') if ok else 'echec',
             ('il manquait une langue' if p['motif'] == 'langue' else 'une meilleure version existait') if ok else "l'envoi n'a pas abouti",
             go=round((p['cand']['rel'].get('size') or 0) / 1e9, 1), detail=detail)
        if ok:
            faits.append(p); restant -= 1
            time.sleep(60)
    return faits

def propositions_series(args):
    """Saisons Sonarr en majorite 720p/SD : propose une version meilleure si un pack de saison acceptable existe (rien n'est applique)."""
    sonarr = Q.Arr('sonarr'); db = Q.base(); out = []
    for s in sonarr('GET', '/series'):
        par_saison = {}
        for ef in sonarr('GET', f"/episodefile?seriesId={s['id']}"):
            q = ef['quality']['quality']['name']; num = ef.get('seasonNumber', 0)
            par_saison.setdefault(num, []).append(q)
        for num, qs in par_saison.items():
            faibles = [q for q in qs if re.search(r'720p|480p|576p|SDTV|DVD|Unknown', q)]
            if num > 0 and len(qs) >= 3 and len(faibles) >= 0.7 * len(qs):
                out.append({'serie': s['title'], 'id': s['id'], 'saison': num, 'episodes': len(qs), 'qualite': max(set(qs), key=qs.count), 'profil': s['qualityProfileId']})
    out.sort(key=lambda x: -x['episodes'])
    out = out[:args['max_series']]
    L(f"series : {len(out)} saisons faibles proposees (plafond {args['max_series']}) ; aucune application automatique")
    lignes = ['# Propositions Sonarr : saisons en 720p / SD (14/12/2026, rien n\'est applique)\n',
              f'Genere le {Q.horodatage()} par `qualite-audit.py --series`. Les series du Trident restent en profil « Local » : on ne remplace jamais en masse ; ceci est une liste a valider.\n',
              '| Serie | Saison | Episodes | Qualite dominante |\n|---|---|---|---|']
    for o in out: lignes.append(f"| {o['serie']} | {o['saison']} | {o['episodes']} | {o['qualite']} |")
    open('/srv/media-stack/plan/QUALITE-SERIES-PROPOSITIONS.md', 'w').write('\n'.join(lignes) + '\n')
    if out:
        Q.ntfy('Series : saisons a ameliorer', f"{len(out)} saisons en 720p/SD proposees (plan/QUALITE-SERIES-PROPOSITIONS.md). Aucune action automatique.", 2, 'tv')
    return out

def etat_remplacements(db):
    for r in db.execute('SELECT * FROM remplacements ORDER BY id DESC LIMIT 40'):
        print(f"#{r['id']} {r['date']} {r['statut']:10} film {r['film_id']} {r['titre']} : tier {r['ancien_rang']:.0f} ({r['ancien_dv']}) -> attendu {r['release_rang']:.0f} ({r['attendu_dv']}) reel {r['nouveau_dv']} | {r['detail'] or ''}")

def retour(radarr, db, rid):
    r = db.execute('SELECT * FROM remplacements WHERE id=?', (rid,)).fetchone()
    if not r: print('remplacement inconnu'); return
    f = radarr('GET', f"/movie/{r['film_id']}"); f['qualityProfileId'] = r['profil_avant']; f['monitored'] = bool(r['monitored_avant']); radarr('PUT', f"/movie/{r['film_id']}", f)
    db.execute("UPDATE remplacements SET statut='annule', fin=? WHERE id=?", (Q.horodatage(), rid)); db.commit()
    print(f"profil {r['profil_avant']} et surveillance {r['monitored_avant']} remis pour « {r['titre']} ».")
    nom = os.path.basename(r['ancien_chemin'])
    trouve = glob.glob('/srv/media/library/.corbeille/radarr/**/' + glob.escape(nom), recursive=True)
    print('ancien fichier en corbeille Radarr :' , trouve[0] if trouve else 'introuvable (purge de %d jours passee ?)' % Q.corbeille_jours())
    if trouve:
        print('pour le remettre :  mv', repr(trouve[0]), repr(r['ancien_chemin'].replace('/data/trident/films', '/srv/media/trident/Films').replace('/data/library', '/srv/media/library')), '  puis Radarr > Film > Actualiser et scanner')
    print('(le nouveau fichier reste en place tant que vous ne le supprimez pas dans Radarr)')

def main():
    a = sys.argv[1:]
    def opt(nom, defaut, cast=int):
        return cast(a[a.index(nom) + 1]) if nom in a else defaut
    args = {'max_recherches': opt('--max-recherches', 400), 'max_remplacements': opt('--max-remplacements', 30), 'duree_max': opt('--duree-max', 11, float),
            'films': {int(x) for x in a[a.index('--films') + 1].split(',')} if '--films' in a else set(), 'max_series': opt('--max-series', 15)}
    if not ({'--simuler', '--appliquer', '--series', '--retour', '--etat'} & set(a)):
        print(__doc__); return
    try: os.nice(19)
    except OSError: pass
    radarr = Q.Arr('radarr'); db = Q.base()
    if '--etat' in a: etat_remplacements(db); return
    if '--retour' in a: retour(radarr, db, int(a[a.index('--retour') + 1])); return
    if '--series' in a: propositions_series(args); return
    appliquer = '--appliquer' in a
    L(f"=== audit {'APPLIQUER' if appliquer else 'SIMULER'} (recherches {args['max_recherches']}, plafond {args['max_remplacements']}/7 j) ===")
    films = radarr('GET', '/movie')
    props, diag = phase_enquete(radarr, db, films, args)
    # synthese
    par_dv = {}
    for p in props: par_dv[p['cand']['dv']] = par_dv.get(p['cand']['dv'], 0) + 1
    L(f"{len(props)} films ont une meilleure version EN CACHE : " + ', '.join(f"{k} x{v}" for k, v in sorted(par_dv.items())))
    nl = sum(1 for p in props if p['motif'] == 'langue'); nlp = sum(1 for p in props if p['motif'] == 'langue' and p['prio'])
    L(f"dont {nl} gains de langue ({nlp} parmi les {len(PRIORITE_LANGUE)} films prioritaires) ; {len(props) - nl} gains de qualite")
    rapport = ['# Audit « meilleure version disponible » : propositions\n', f'Genere le {Q.horodatage()} ({"APPLIQUER" if appliquer else "SIMULATION : rien n\'est modifie"}).\n',
               'Ordre = priorite dans le plafond hebdomadaire (gains de langue des films prioritaires, autres gains de langue, gains de qualite).\n',
               '| Film | Actuel | Propose | Motif | Gain | Indexeur |\n|---|---|---|---|---|---|']
    for p in props:
        e, c = p['etat'], p['cand']
        motif = ('langue (prioritaire)' if p['prio'] else 'langue') if p['motif'] == 'langue' else 'qualite'
        rapport.append(f"| {p['film']['title']} ({p['film']['year']}) | {Q.libelle_etat(e)} {'/'.join(sorted(e['langues'])) or '?'} | {c['rel']['title'][:70]} | {motif} | +{p['gain']:.0f} | {c['rel']['indexer'].split(' ')[0]} |")
    if diag:
        rapport += ['\n## Films non conformes aux regles de langue examines\n', '| Film | Prioritaire | Actuel | Diagnostic |\n|---|---|---|---|']
        for film, e, d, _ in sorted(diag, key=lambda x: (x[0]['id'] not in PRIORITE_LANGUE, x[0]['title'])):
            rapport.append(f"| {film['title']} ({film['year']}) [{film['id']}] | {'oui' if film['id'] in PRIORITE_LANGUE else 'non'} | {Q.libelle_etat(e)} {'/'.join(sorted(e['langues'])) or '?'} | {d} |")
    open(Q.DONNEES + '/audit-derniere-simulation.md' if not appliquer else Q.DONNEES + '/audit-dernier-passage.md', 'w').write('\n'.join(rapport) + '\n')
    if not appliquer:
        L('simulation terminee (rien modifie) ; detail : config/qualite/audit-derniere-simulation.md'); return
    faits = phase_application(radarr, db, props, args)
    if faits:
        par = {}
        for p in faits: par[p['cand']['dv']] = par.get(p['cand']['dv'], 0) + 1
        resume = ', '.join(f"{v} en {('DV ' + k.replace('7-', 'P7 ')) if k not in ('aucun',) else 'HDR10/SDR'}" for k, v in par.items())
        nl = sum(1 for p in faits if p['motif'] == 'langue')
        if nl: resume += f" ; dont {nl} pour gain de langue (VF seule -> MULTi)"
        Q.ntfy('Meilleure qualité : remplacements lancés', f"{len(faits)} films remplaces ({resume}). L'ancien fichier est en {Q.corbeille_texte()} de Radarr. Detail : python3 -I scripts/qualite/qualite-audit.py --etat", 3, 'sparkles')
    L(f"fin : {len(faits)} remplacements lances")

if __name__ == '__main__':
    main()
