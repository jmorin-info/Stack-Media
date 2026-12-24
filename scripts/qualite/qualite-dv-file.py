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

def traiter_film(radarr, db, film_id, simuler):
    try:
        film = radarr('GET', f'/movie/{film_id}')
    except Exception:
        return
    if not film.get('hasFile'):
        return
    e = Q.etat_film(db, film)
    controle_langues(db, film, simuler)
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
        note = f"attendu {r['attendu_dv']}, reel {e['dv']}"
        if r['attendu_dv'] in ('7-FEL', '7-MEL') and e['dv'] != r['attendu_dv']:
            note += ' (nom trompeur : etiquette posee)'
        statut = 'ALERTE' if pb else 'ok'
        L(f"remplacement #{r['id']} {film['title']} : {statut} ; {note} ; {'; '.join(pb)}")
        if not simuler:
            db.execute('UPDATE remplacements SET statut=?, nouveau_fichier_id=?, nouveau_dv=?, detail=?, fin=? WHERE id=?',
                       (statut, e['fichier_id'], e['dv'], (note + ' ' + '; '.join(pb)).strip(), Q.horodatage(), r['id']))
            db.commit()
            if pb:
                Q.ntfy('Remplacement à vérifier', f"{film['title']} ({film['year']}) : {'; '.join(pb)}. Ancien fichier : corbeille Radarr (14 jours). Retour : python3 -I scripts/qualite/qualite-audit.py --retour {r['id']}", 4, 'warning', categorie='probleme', **Q.options_titre(film))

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
    for fid in films:
        traiter_film(radarr, db, fid, simuler)
    expirer(radarr, db, simuler)
    if not simuler:
        for t in tickets: os.remove(t)
    if films: L(f"{len(films)} films traites ({len(tickets)} tickets)")

if __name__ == '__main__':
    main()
