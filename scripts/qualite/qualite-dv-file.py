#!/usr/bin/env python3
"""Traite les tickets deposes par la connexion Radarr « qualite-dv » (import / mise a niveau) et controle les remplacements en cours.

Pour chaque film importe : lecture du Dolby Vision REEL (ffprobe + dovi_tool), pose des etiquettes dv-fel / dv-mel / dv-reel-p8 / dv-reel-p5 /
dv-nom-trompeur / dv-absent (la mise a niveau vers un vrai FEL reste alors possible), controle apres remplacement :
  - aucune piste VF ou VO presente avant n'a disparu ; - la qualite n'a pas baisse ; - le DV reel est compare au DV annonce par le nom ;
  - (19/12/2026, V3-04) pistes audio reelles lues par ffprobe : film etranger importe en VF seule -> signale (vf-seule.json, ntfy).
Un remplacement « grabbed » sans import apres 36 h est declare expire (profil et surveillance d'avant remis si rien n'est en file).
usage : python3 -I qualite-dv-file.py [--simuler]
"""
import glob, json, os, re, sys, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
import pistes_mesure as P

JOURNAL = Q.DONNEES + '/dv-file.log'
def L(m): Q.log(m, JOURNAL)

# 19/12/2026 (V3-04, B2-14) : controle des pistes audio REELLES (ffprobe) apres CHAQUE import. Un film d'origine non francaise
# importe en VF seule est signale (journal + ntfy) et ajoute a config/qualite/vf-seule.json (examine en tete par qualite-audit.py) ;
# il en sort quand un fichier avec la VO arrive. Un fichier n'est lu qu'une fois (table controle_audio de etat.db).
VF_SEULE = Q.DONNEES + '/vf-seule.json'

def controle_langues(db, film, simuler):
    try:
        f = film['movieFile']
        db.execute('CREATE TABLE IF NOT EXISTS controle_audio(fichier_id INTEGER PRIMARY KEY, film_id INTEGER, langues TEXT, date TEXT)')
        if db.execute('SELECT 1 FROM controle_audio WHERE fichier_id=?', (f['id'],)).fetchone():
            return
        reelles = Q.pistes_audio_reelles(f['path'])
        if reelles is None:
            L(f"film {film['id']} {film['title']} : pistes audio illisibles par ffprobe (controle de langue reporte)")
            return
        vf = Q.vf_seule_etrangere(film, set(reelles))
        L(f"film {film['id']} {film['title']} : pistes reelles {'/'.join(reelles) or '?'}" + (' -> VF SEULE (film etranger) : signale' if vf else ''))
        if simuler:
            return
        try:
            d = json.load(open(VF_SEULE))
        except (OSError, ValueError):
            d = {'vf_seule': [], 'langue_inconnue': []}
        liste = [x for x in d.get('vf_seule', []) if x.get('id') != film['id']]
        if vf:
            orig = Q.code_langue((film.get('originalLanguage') or {}).get('name'))
            liste.append({'id': film['id'], 'titre': film['title'], 'annee': film.get('year'), 'vo': orig, 'profil': film['qualityProfileId'],
                          'surveille': film['monitored'], 'fichier_id': f['id'], 'mediainfo': (f.get('mediaInfo') or {}).get('audioLanguages', ''),
                          'ffprobe': reelles, 'type': 'import ' + Q.horodatage()})
        if vf or len(liste) != len(d.get('vf_seule', [])):
            d['vf_seule'] = liste
            with open(VF_SEULE + '.tmp', 'w') as h:
                json.dump(d, h, ensure_ascii=False, indent=1)
            os.replace(VF_SEULE + '.tmp', VF_SEULE)
        if vf:
            Q.ntfy('Import en VF seule', f"{film['title']} ({film.get('year')}) : film d'origine non française importé avec la seule VF "
                   f"(pistes : {'/'.join(reelles)}). Ajouté à la liste VF seule (audit qualité prioritaire).", 3, 'speech_balloon', categorie='probleme', **Q.options_titre(film))
        db.execute('INSERT OR REPLACE INTO controle_audio VALUES (?,?,?,?)', (f['id'], film['id'], '/'.join(reelles), Q.horodatage()))
        db.commit()
    except Exception as ex:     # le controle de langue ne doit jamais bloquer le traitement DV
        L(f"film {film.get('id')} : controle de langue en echec ({type(ex).__name__})")

# dv-cm-20261224 (dossier home cinéma, vague 1) : A-9 « son appauvri » et A-10 « profil 7 sans couche lisible ». ALERTES SEULEMENT :
# aucune règle de choix, aucun remplacement. Notifications par la politique existante (titre « Meilleure version : … » -> bilan du matin,
# rien de sonnant). État et liste pour la page : config/qualite/signalements-import.json.
SIGNALEMENTS = Q.DONNEES + '/signalements-import.json'
_DVCM = None

def dvcm():
    global _DVCM
    if _DVCM is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location('dvcm', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dv-cm.py'))
        _DVCM = importlib.util.module_from_spec(spec); spec.loader.exec_module(_DVCM)
    return _DVCM

def lire_signalements():
    try:
        d = json.load(open(SIGNALEMENTS))
    except (OSError, ValueError):
        d = {}
    for k in ('son_appauvri', 'son_a_controler', 'p7_sans_couche'):
        d.setdefault(k, {})
    return d

def ecrire_signalements(d):
    d['genere'] = Q.horodatage()
    with open(SIGNALEMENTS + '.tmp', 'w') as h:
        json.dump(d, h, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(SIGNALEMENTS + '.tmp', SIGNALEMENTS)

def controle_p7(film, e, d, simuler):
    """A-10 : un fichier importé en profil 7 dont la couche (FEL / MEL) n'est pas lisible : on distingue « aucune couche / RPU illisible »
    de « couche non identifiée » par une lecture partielle (dv-cm.py), puis alerte une fois par fichier."""
    f = film['movieFile']; cle = str(f['id'])
    if e.get('dv') != '7-?' or cle in d['p7_sans_couche']:
        return False
    try:
        m = dvcm().mesurer({'chemin': f['path'], 'nom_origine': f.get('sceneName') or ''})
    except Exception as ex:
        m = {'erreur': type(ex).__name__, 'couche': None}
    if m.get('couche'):
        L(f"film {film['id']} {film['title']} : profil 7 relu {m['couche']} (la première lecture ne l'avait pas identifié)")
        return False
    nature = 'aucune couche ou RPU illisible' if m.get('erreur') else 'couche non identifiée (ni FEL ni MEL)'
    L(f"film {film['id']} {film['title']} : PROFIL 7 SANS COUCHE LISIBLE ({nature})")
    if simuler:
        return False
    d['p7_sans_couche'][cle] = {'film_id': film['id'], 'titre': film['title'], 'annee': film.get('year'), 'nature': nature, 'date': Q.horodatage()}
    Q.ntfy('Meilleure version : profil 7 sans couche lisible', f"{film['title']} ({film.get('year')}) : fichier Dolby Vision profil 7, {nature}. "
           "Risque d'écran vert ou noir sur la box : à essayer avant de compter dessus.", 3, 'warning', categorie='probleme', **Q.options_titre(film))
    return True

def controle_son(d, simuler, table=None):
    """A-9 : pour chaque film importé en attente, lit la table des pistes (recalculée chaque nuit à 05:50) ; piste servie avec perte alors
    qu'une piste sans perte existe dans une autre langue acceptée -> alerte une fois. Attente au plus 3 jours."""
    if not d['son_a_controler']:
        return False
    M = dvcm()
    try:
        table = table if table is not None else json.load(open(M.PISTES))
    except (OSError, ValueError):
        return False
    change = False
    limite = (Q.maintenant() - datetime.timedelta(days=3)).strftime('%Y-%m-%d %H:%M:%S')
    for cle, x in list(d['son_a_controler'].items()):
        v = M.entree_pistes(x['chemin'], table)
        if v is None:
            if x['depuis'] < limite:
                L(f"film {x['film_id']} {x['titre']} : absent de la table des pistes après 3 jours, contrôle du son abandonné")
                if not simuler: del d['son_a_controler'][cle]; change = True
            continue
        r = M.son_appauvri(v)
        if not simuler:
            del d['son_a_controler'][cle]; change = True
        if not r:
            continue
        texte = ' ; '.join(f"{y['profil']} : {y['servie']} servie, {y['meilleure']} disponible" for y in r)
        L(f"film {x['film_id']} {x['titre']} : SON APPAUVRI ({texte})")
        if simuler:
            continue
        d['son_appauvri'][cle] = dict(x, detail=r, date=Q.horodatage())
        Q.ntfy('Meilleure version : son appauvri', f"{x['titre']} : {texte}. La piste servie est avec perte alors qu'une piste sans perte existe "
               "dans une autre langue acceptée (signalement seulement).", 3, 'loud_sound', categorie='probleme', **Q.options_film_id(x['film_id']))
    return change

def traiter_film(radarr, db, film_id, simuler, sig=None):
    try:
        film = radarr('GET', f'/movie/{film_id}')
    except Exception:
        return
    if not film.get('hasFile'):
        return
    e = Q.etat_film(db, film)
    controle_langues(db, film, simuler)
    if sig is not None:
        try:
            f = film['movieFile']
            if str(f['id']) not in sig['son_a_controler'] and str(f['id']) not in sig['son_appauvri'] and not simuler:
                sig['son_a_controler'][str(f['id'])] = {'film_id': film['id'], 'titre': film['title'], 'chemin': f['path'], 'depuis': Q.horodatage()}
            controle_p7(film, e, sig, simuler)
        except Exception as ex:       # les signalements ne doivent jamais bloquer le traitement DV
            L(f"film {film_id} : signalements en echec ({type(ex).__name__})")
    if 'DV' in (e.get('dr_radarr') or '') and e['dv'] != '?':
        voulues = Q.etiquettes_voulues(e)
        L(f"film {film_id} {film['title']} : DV reel {e['dv']} (nom : {e['annonce']}) etiquettes {sorted(voulues)}")
        if not simuler:
            Q.appliquer_etiquettes(radarr, film, voulues)
        if 'dv-nom-trompeur' in voulues and not simuler:
            Q.ntfy('Nom de release trompeur', f"{film['title']} ({film['year']}) : le nom annonce « {e['annonce']} », le fichier est en réalité « {e['dv']} ». Étiquette Radarr posée.", 3, 'mag', categorie='probleme', **Q.options_titre(film))
    elif not simuler:
        Q.appliquer_etiquettes(radarr, film, set())      # plus de DV : retire d'anciennes etiquettes dv-*
    # controle des remplacements en attente pour ce film
    for r in db.execute("SELECT * FROM remplacements WHERE film_id=? AND statut='grabbed'", (film_id,)).fetchall():
        if e['fichier_id'] == r['ancien_fichier_id']:
            continue
        # coherence-20261225 : un contrôle SANS MESURE ne conclut jamais « ok » (cas réel d'un film : clos « ok » sur le seul
        # avis de Radarr, Dolby Vision absent). Mesure de TOUTES les pistes vidéo (RPU compris) et son : promesses du nom contre le fichier.
        mes = mesurer_remplacement(e['chemin'], film.get('runtime'))
        if not mes or mes.get('erreur') or not mes.get('video'):
            cause = str((mes or {}).get('erreur') or 'aucune piste vidéo lue')[:80]
            vieux = r['date'] < (Q.maintenant() - datetime.timedelta(hours=48)).strftime('%Y-%m-%d %H:%M:%S')
            L(f"remplacement #{r['id']} {film['title']} : mesure impossible ({cause}) : rien conclu" + (' ; 48 h passées : à vérifier' if vieux else ', nouvel essai au passage suivant'))
            if vieux and not simuler:
                db.execute('UPDATE remplacements SET statut=?, nouveau_fichier_id=?, detail=?, fin=? WHERE id=?',
                           ('a-verifier', e['fichier_id'], 'mesure impossible : ' + cause, Q.horodatage(), r['id'])); db.commit()
                Q.ntfy('Remplacement à vérifier', f"{film['title']} ({film['year']}) : le fichier arrivé n'a pas pu être mesuré ({cause}). Rien conclu, rien supprimé.",
                       3, 'warning', categorie='probleme', **Q.options_titre(film))
            continue
        dv_mes, prof_mes = P.dolby_vision(mes)
        ecarts = P.comparer(P.promesses(r['release'] or ''), mes, Q.code_langue((film.get('originalLanguage') or {}).get('name')))
        anciennes = set((r['ancien_langues'] or '').split('/')) - {''}
        perdues = {l for l in anciennes & {'fre', 'eng', 'jpn', 'kor', 'ita', 'spa', 'ger', 'chi'} if l not in e['langues']}
        pb = []
        if perdues: pb.append('pistes perdues : ' + ','.join(sorted(perdues)))
        if e['tier'] < (r['ancien_rang'] or 0): pb.append(f"qualite en baisse (tier {r['ancien_rang']:.0f} -> {e['tier']:.0f})")
        if e['erreur']: pb.append('lecture DV en echec : ' + str(e['erreur'])[:80])
        # 18/12/2026 : remplacement pour GAIN DE LANGUE (detail pose par qualite-audit.py « gain-langue attendu fre/eng ») :
        # alerte si une langue attendue manque dans le fichier importe
        m_gl = re.match(r'gain-langue attendu ([a-z/]+)', r['detail'] or '')
        if m_gl:
            manquantes = {l for l in m_gl.group(1).split('/') if l} - e['langues']
            if manquantes: pb.append('gain de langue non obtenu : ' + ','.join(sorted(manquantes)) + ' absent(s)')
        # audit-expert-integration-20261224 (E1) : le son promis et le son d'avant, tant que l'ancien fichier est en corbeille (Q.corbeille_jours() : 14 jours)
        retour_son = False
        if Q.regle_v2('c1_son_controle_apres') != 'coupe':
            ps = Q.controle_son_apres(r, e)
            if ps:
                pb.append(ps)
                retour_son = Q.regle_v2('c1_son_controle_apres') == 'actif'
        reel = prof_mes if dv_mes == 'principal' else ('aucun (piste séparée %s, lue HDR10)' % prof_mes if dv_mes == 'separe' else 'aucun')
        if r['attendu_dv'] not in (None, '', 'aucun') and dv_mes != 'principal' and not any(x.startswith('Dolby Vision') for x in ecarts):
            ecarts.append('Dolby Vision annoncé, absent du fichier (mesuré)')
        pb += ecarts
        note = f"attendu {r['attendu_dv']}, mesuré {reel}"
        if r['attendu_dv'] in ('7-FEL', '7-MEL') and dv_mes == 'principal' and prof_mes != r['attendu_dv']:
            note += ' (nom trompeur : etiquette posee)'
        statut = 'ALERTE' if pb else 'ok'
        L(f"remplacement #{r['id']} {film['title']} : {statut} ; {note} ; {'; '.join(pb)}")
        if not simuler:
            db.execute('UPDATE remplacements SET statut=?, nouveau_fichier_id=?, nouveau_dv=?, detail=?, fin=? WHERE id=?',
                       (statut, e['fichier_id'], prof_mes if dv_mes == 'principal' else 'aucun', (note + ' ' + '; '.join(pb)).strip(), Q.horodatage(), r['id']))
            db.commit()
            if ecarts:          # promesse manquante : en tête de la file des remux (recherche sous budget, mesure avant prise) ; rien supprimé
                if not P.en_tete_file_remux(film['id'], film['title'], '; '.join(ecarts), False, origine='controle-remplacement'):
                    L(f"remplacement #{r['id']} : file des remux tenue par un autre traitement : mise en tête à refaire (controle-arrivee)")
            if retour_son:
                demander_retour_son(r, film, e, '; '.join(pb))
            autres = [x for x in pb if x not in ecarts]
            if ecarts:
                Q.ntfy('Promesse non tenue : ' + film['title'], f"{film['title']} ({film['year']}) : remplacement n° {r['id']} : {'; '.join(ecarts)} ; "
                       "remis en tête de la file des remux (recherche sous budget, mesure avant prise ; rien supprimé)", 3, 'mag', categorie='probleme', **Q.options_titre(film))
            if autres:
                Q.ntfy('Remplacement à vérifier', f"{film['title']} ({film['year']}) : {'; '.join(autres)}. Ancien fichier : {Q.corbeille_texte()} de Radarr. Retour : python3 -I scripts/qualite/qualite-audit.py --retour {r['id']}", 4, 'warning', categorie='probleme', **Q.options_titre(film))

def mesurer_remplacement(chemin, duree_min):
    """Point d'injection des tests (mesure de toutes les pistes, pistes_mesure.py)."""
    return P.mesurer(chemin, duree_min)

RETOURS_SON = Q.DONNEES + '/retours-son/demandes.json'

def demander_retour_son(r, film, e, motif):
    """audit-expert-integration-20261224 : le retour (fichiers de la médiathèque) n'est pas fait ici (unité sans droit d'écriture sur la
    médiathèque) : demande notée, exécutée par retour-son.py --appliquer (minuterie media-qualite-retour-son, même mécanisme que remplacements-langue)."""
    try:
        os.makedirs(os.path.dirname(RETOURS_SON), exist_ok=True)
        try:
            d = json.load(open(RETOURS_SON))
        except (OSError, ValueError):
            d = {'demandes': []}
        if any(x['remplacement'] == r['id'] for x in d['demandes']):
            return
        d['demandes'].append({'remplacement': r['id'], 'film_id': film['id'], 'titre': film['title'], 'nouveau_fichier_id': e['fichier_id'],
                              'nouveau_chemin': e['chemin'], 'motif': motif, 'demande': Q.horodatage(), 'statut': 'a-faire'})
        tmp = RETOURS_SON + '.tmp'
        json.dump(d, open(tmp, 'w'), ensure_ascii=False, indent=1); os.replace(tmp, RETOURS_SON)
        L(f"remplacement #{r['id']} {film['title']} : retour automatique demandé ({motif})")
    except OSError as ex:
        L(f"remplacement #{r['id']} : demande de retour non écrite ({type(ex).__name__})")

def expirer(radarr, db, simuler):
    lim = (Q.maintenant() - datetime.timedelta(hours=36)).strftime('%Y-%m-%d %H:%M:%S')
    file_attente = {q['movieId'] for q in radarr('GET', '/queue?pageSize=200')['records'] if q.get('movieId')}
    for r in db.execute("SELECT * FROM remplacements WHERE statut='grabbed' AND date<?", (lim,)).fetchall():
        film = radarr('GET', f"/movie/{r['film_id']}")
        if film.get('hasFile') and film['movieFile']['id'] != r['ancien_fichier_id']:
            traiter_film(radarr, db, r['film_id'], simuler); continue
        L(f"remplacement #{r['id']} {r['titre']} : pas d'import apres 36 h -> expire")
        if simuler: continue
        if r['film_id'] not in file_attente:
            film['qualityProfileId'] = r['profil_avant']; film['monitored'] = bool(r['monitored_avant']); radarr('PUT', f"/movie/{film['id']}", film)
        db.execute("UPDATE remplacements SET statut='expire', fin=? WHERE id=?", (Q.horodatage(), r['id'])); db.commit()
        Q.ntfy('Remplacement expiré', f"{r['titre']} : aucun import après 36 h. Profil d'avant remis si le téléchargement n'était plus en file.", 3, 'hourglass')

def main():
    simuler = '--simuler' in sys.argv
    try: os.nice(19)
    except OSError: pass
    radarr = Q.Arr('radarr'); db = Q.base()
    tickets = sorted(glob.glob(Q.FILE_RADARR + '/*.ticket'))
    films = []
    for t in tickets:
        m = re.match(r'.*/(\d+)-(\d+)-(\d+)\.ticket$', t)
        if m and int(m.group(2)) > 0 and int(m.group(2)) not in films: films.append(int(m.group(2)))
    # remplacements en attente : on les regarde aussi sans ticket (au cas ou le ticket aurait manque)
    for r in db.execute("SELECT DISTINCT film_id FROM remplacements WHERE statut='grabbed'").fetchall():
        if r[0] not in films: films.append(r[0])
    sig = lire_signalements()
    avant = json.dumps(sig, sort_keys=True)
    for fid in films:
        traiter_film(radarr, db, fid, simuler, sig)
    try:
        controle_son(sig, simuler)
    except Exception as ex:
        L(f"controle du son en echec ({type(ex).__name__})")
    if not simuler and json.dumps(sig, sort_keys=True) != avant:
        ecrire_signalements(sig)
    expirer(radarr, db, simuler)
    if not simuler:
        for t in tickets: os.remove(t)
    if films: L(f"{len(films)} films traites ({len(tickets)} tickets)")

if __name__ == '__main__':
    main()
