#!/usr/bin/env python3
"""garder-les-deux-20261225 : essais hors ligne de scripts/qualite/garder-les-deux.py (dossiers temporaires, Radarr simulé, aucune requête).
Vérifie : simulation sans effet ; application = renommages seulement (mêmes inodes), fichier principal et fiche Radarr inchangés ; dossier hors de
tout dossier de film Radarr (un rescan ou une montée de qualité, qui n'agissent que dans movie.path, ne la voient pas) ; refus (lien, dossier
Radarr, déjà fait, rien en propre) ; retour EXACT (chemins et inodes d'origine)."""
import importlib.util, json, os, sys, tempfile, time
T = tempfile.mkdtemp()
for d in ('corbeille', 'movies', 'trident/Thor (2017) {tmdb-1}', 'cfg/config/qualite/a-choisir', 'tickets', 'sauv'):
    os.makedirs(os.path.join(T, d), exist_ok=True)
os.environ.update(GLD_RACINE=T + '/cfg', GLD_REGISTRE=T + '/cfg/reg.json', GLD_PAGE=T + '/cfg/page.json', GLD_JOURNAL=T + '/cfg/j.log',
                  GLD_TICKETS=T + '/tickets', GLD_CORBEILLE=T + '/corbeille', GLD_FILMS=T + '/movies', GLD_SAUV=T + '/sauv')
s = importlib.util.spec_from_file_location('gld', '/srv/media-stack/scripts/qualite/garder-les-deux.py'); G = importlib.util.module_from_spec(s); s.loader.exec_module(G)
G.HOTE = (('/data/trident/films', T + '/trident'), ('/data/library', T))
G.seuil_go = lambda: 0.0
G.Q.ntfy = lambda *a, **k: None
ok = ko = 0
def v(n, c, info=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', n, info)

def film(tk, arr, tmdb, dossier, ancien, nouveau, mes, lien=False):
    cd = os.path.join(T, 'corbeille', dossier); os.makedirs(cd, exist_ok=True)
    if lien:
        os.symlink('/mnt/debrid/x.mkv', os.path.join(cd, ancien))
    else:
        open(os.path.join(cd, ancien), 'w').write('vidéo ' * 1000)
        open(os.path.join(cd, ancien[:-4] + '.en.srt'), 'w').write('1\n')
        open(os.path.join(cd, ancien[:-4] + '.nfo'), 'w').write('nfo')
    open(os.path.join(cd, 'autre film.mkv'), 'w').write('x')            # un autre fichier de la corbeille : jamais emporté
    md = os.path.join(T, 'trident', dossier); os.makedirs(md, exist_ok=True)
    p = os.path.join(md, nouveau)
    if not os.path.lexists(p):
        os.symlink('/mnt/debrid/nouveau-%s.mkv' % arr, p)
    json.dump({'id': tk, 'action': 'prendre', 'genre': 'movie', 'etat': 'fini', 'tmdb': tmdb, 'arr_id': arr, 'titre': dossier.split(' (')[0],
               'actuelles': [{'nom': ancien}]}, open(os.path.join(T, 'tickets', tk + '.json'), 'w'))
    MES[tk] = mes
    FILMS[arr] = {'id': arr, 'title': dossier, 'path': '/data/trident/films/' + dossier, 'monitored': False, 'qualityProfileId': 10, 'hasFile': True,
                  'movieFile': {'id': arr * 10, 'path': '/data/trident/films/%s/%s' % (dossier, nouveau), 'relativePath': nouveau, 'size': 1}}
MES, FILMS, APPELS = {}, {}, []
def radarr(meth, chemin, corps=None, **k):
    APPELS.append((meth, chemin))
    if chemin == '/movie':
        return list(FILMS.values())
    if chemin.startswith('/movie/'):
        return json.loads(json.dumps(FILMS[int(chemin.split('/')[-1])]))
    return {}
fa = lambda ed, l: {'edition': ed, 'langues': l, 'vo': 'eng'}
film('20260101-121043-ach06e3', 291, 284053, 'Thor Ragnarok (2017) {tmdb-284053}', 'Thor [WEBDL-1080p].mkv', 'Thor [Remux-2160p].mkv',
     {'ancien': fa('cinema', ['eng', 'fre']), 'nouveau': fa('cinema', ['eng'])})
film('20260101-120918-acha5b3', 244, 429617, 'Spider-Man Far From Home (2019) {tmdb-429617}', 'FFH {edition-IMAX} [WEBDL-2160p].mkv', 'FFH [Remux].mkv',
     {'ancien': fa('imax', ['eng', 'fre']), 'nouveau': fa('cinema', ['eng', 'fre'])})
film('20260101-120606-achaaaa', 139, 299534, 'Avengers Endgame (2019) {tmdb-299534}', 'Endgame [Remux HDR10].mkv', 'Endgame [Remux DV].mkv',
     {'ancien': fa('cinema', ['eng', 'fre']), 'nouveau': fa('cinema', ['eng', 'fre'])})
film('20260101-120857-ach8723', 720, 37834, 'Knight and Day (2010) {tmdb-37834}', 'KD [Bluray-1080p].mkv', 'KD [Remux].mkv',
     {'ancien': fa('cinema', ['eng', 'fre']), 'nouveau': fa('longue', ['eng'])}, lien=True)
json.dump(MES, open(T + '/cfg/config/qualite/a-choisir/retours-mesures.json', 'w'))

v('version : Thor -> VF', G.version_de({'id': '20260101-121043-ach06e3'}, MES) == 'VF')
v('version : FFH -> IMAX', G.version_de({'id': '20260101-120918-acha5b3'}, MES) == 'IMAX')
v('version : Endgame -> rien en propre', G.version_de({'id': '20260101-120606-achaaaa'}, MES) is None)

avant = {p: (os.lstat(p).st_ino, os.lstat(p).st_size, os.lstat(p).st_mtime, os.readlink(p)) for p in
         [os.path.join(r, f) for r, _, fs in os.walk(T + '/trident') for f in fs]}
corb = {os.path.join(r, f): os.lstat(os.path.join(r, f)).st_ino for r, _, fs in os.walk(T + '/corbeille') for f in fs}
G.SIMULER = True
rc = G.garder({'films': {291, 244, 139, 720}}, radarr)
v('simulation : rien déplacé', {os.path.join(r, f): os.lstat(os.path.join(r, f)).st_ino for r, _, fs in os.walk(T + '/corbeille') for f in fs} == corb
  and not os.listdir(T + '/movies') and not os.path.exists(T + '/cfg/reg.json'))

G.SIMULER = False
rc = G.garder({'films': {291, 244, 139, 720}}, radarr)
reg = json.load(open(T + '/cfg/reg.json'))
v('deux films gardés (Thor VF, FFH IMAX), pas Endgame ni le lien', sorted(reg) == ['284053-vf', '429617-imax'], sorted(reg))
dt = os.path.join(T, 'movies', 'Thor Ragnarok (2017) {tmdb-284053} - Version VF')
v('Thor : dossier voisin avec vidéo, .srt et .nfo', sorted(os.listdir(dt)) == ['Thor [WEBDL-1080p].en.srt', 'Thor [WEBDL-1080p].mkv', 'Thor [WEBDL-1080p].nfo'], os.listdir(dt) if os.path.isdir(dt) else None)
v('renommage seulement (mêmes inodes)', all(os.lstat(f['cible']).st_ino == corb[f['source']] for e in reg.values() for f in e['fichiers']))
v('autres fichiers de la corbeille laissés', os.path.exists(os.path.join(T, 'corbeille', 'Thor Ragnarok (2017) {tmdb-284053}', 'autre film.mkv')))
v('aucune écriture sur les fichiers principaux', {p: (os.lstat(p).st_ino, os.lstat(p).st_size, os.lstat(p).st_mtime, os.readlink(p)) for p in avant} == avant)
v('Radarr : lecture seule + un rescan', all(m == 'GET' for m, c in APPELS if c != '/command') and ('POST', '/command') in APPELS)
v('contrôle après application : principal et Radarr inchangés', all(e['etat'] == 'en-place' and 'inchangé' in e['controle'] for e in reg.values()), [e['controle'] for e in reg.values()])
cc = [G.vers_conteneur(e['dossier']) for e in reg.values()]
v('hors de tout dossier de film Radarr (rescan et montée n\'agissent que là)',
  all(not (c + '/').startswith(f['path'] + '/') and not (f['path'] + '/').startswith(c + '/') for c in cc for f in FILMS.values()))
# montée de qualité simulée comme Radarr la fait : l'ancien fichier SUIVI du dossier du film part, rien d'autre
p = G.vers_hote(FILMS[291]['movieFile']['path']); os.remove(p); os.symlink('/mnt/debrid/encore-mieux.mkv', p)
v('après une montée de qualité du principal : seconde version intacte', os.path.exists(os.path.join(dt, 'Thor [WEBDL-1080p].mkv')))
pg = json.load(open(T + '/cfg/page.json'))
v('page : « Version avec piste française » et « Autre version : IMAX »', pg['films']['284053'][0]['libelle'] == 'Version avec piste française'
  and pg['films']['429617'][0]['libelle'] == 'Autre version : IMAX')
rc2 = G.garder({'films': {291}}, radarr)
v('deuxième passage : déjà fait, rien de plus', sorted(json.load(open(T + '/cfg/reg.json'))) == ['284053-vf', '429617-imax'])
FILMS[999] = {'id': 999, 'title': 'piège', 'path': '/data/library/movies/Spider-Man No Way Home (2021) {tmdb-634649} - Version IMAX'}
film('20260101-120940-ach5ebc', 246, 634649, 'Spider-Man No Way Home (2021) {tmdb-634649}', 'NWH {edition-IMAX}.mkv', 'NWH [Remux].mkv',
     {'ancien': fa('imax', ['eng', 'fre']), 'nouveau': fa('cinema', ['eng', 'fre'])})
json.dump(MES, open(T + '/cfg/config/qualite/a-choisir/retours-mesures.json', 'w'))
G.garder({'films': {246}}, radarr)
v('refus : dossier cible = dossier d\'un film Radarr', '634649-imax' not in json.load(open(T + '/cfg/reg.json')))
j = open(T + '/cfg/j.log').read()
v('refus du lien journalisé', 'lien vers le débrideur' in j)
# retour exact
G.retour('tout', radarr)
v('retour : fichiers à leur chemin exact, mêmes inodes', all(os.lstat(f['source']).st_ino == corb[f['source']] for e in reg.values() for f in e['fichiers']))
v('retour : dossiers voisins retirés', not os.path.exists(dt))
v('retour : registre « retiré », page vide', all(e['etat'] == 'retire' for e in json.load(open(T + '/cfg/reg.json')).values()) and json.load(open(T + '/cfg/page.json'))['films'] == {})
# --- version tirée de la décision de la carte (unité media-garder-les-deux@<ticket>), sans mesure des deux fichiers
film('20261225-050000-achbbbb', 500, 500, 'Gladiator (2000) {tmdb-500}', 'Gladiator {edition-Extended}.mkv', 'Gladiator [Remux].mkv', {})
json.dump(dict(MES, **{'20261225-050000-achbbbb': {}}), open(T + '/cfg/config/qualite/a-choisir/retours-mesures.json', 'w'))
json.dump({'500-x': {'ticket': '20261225-050000-achbbbb', 'garder_les_deux': 'longue'}}, open(T + '/prises.json', 'w'))
os.environ['GLD_PRISES'] = T + '/prises.json'
G.garder({'ticket': '20261225-050000-achbbbb'}, radarr)
r3 = json.load(open(T + '/cfg/reg.json'))
v('ticket seul : version « longue » reprise de la décision', r3.get('500-longue', {}).get('etat') == 'en-place'
  and os.path.isdir(os.path.join(T, 'movies', 'Gladiator (2000) {tmdb-500} - Version longue')), sorted(r3))

# --- cartes « À choisir » : troisième action et décision
os.environ.update(ACH_ETAT=T + '/ach/etat', ACH_PAGE=T + '/ach/page', ACH_TICKETS=T + '/tickets', ACH_CORBEILLE=T + '/corbeille',
                  ACH_SANS_SYSTEMCTL='1', ACH_GARDES_DEUX=T + '/cfg/reg.json')
s2 = importlib.util.spec_from_file_location('ach', '/srv/media-stack/scripts/qualite/a-choisir.py'); A = importlib.util.module_from_spec(s2); s2.loader.exec_module(A)
pts_imax = [('edition-imax', "l'édition IMAX", True), ('dv', 'le Dolby Vision', False)]
o = A.offre_garder(pts_imax, '/data/x/inexistant.mkv')
v('offre : IMAX perdu -> « Garder les deux »', o and o['version'] == 'IMAX' and o['libelle'] == 'Garder les deux' and 'IMAX' in o['explication'], o)
v('offre : VF perdue -> version VF', (A.offre_garder([('vf', 'la VF', True)], '/x.mkv') or {}).get('version') == 'VF')
v('offre : seulement le DV ou le son -> rien', A.offre_garder([('dv', 'le DV', False), ('son-vo', 'le TrueHD', True)], '/x.mkv') is None)
os.symlink('/mnt/debrid/z.mkv', T + '/lien.mkv')
v('offre : fichier possédé = lien du débrideur -> rien (v1)', A.offre_garder(pts_imax, T + '/lien.mkv') is None)
os.makedirs(A.DECISIONS); os.makedirs(A.ETAT, exist_ok=True)
json.dump({'429617-aa': {'film_id': 244, 'pertes_graves': ['edition-imax'], 'release': 'r'}, '1-bb': {'film_id': 1, 'pertes_graves': ['son-vo'], 'release': 'r'}},
          open(A.CONNUES, 'w'))
json.dump({'films': []}, open(A.LISTE, 'w'))
for c, t in (('429617-aa', 429617), ('1-bb', 1)):
    open(os.path.join(A.DECISIONS, c + '.json'), 'w').write(json.dumps({'cle': c, 'tmdb': t, 'decision': 'garder_les_deux', 'profil': 'parent'}))
A.decisions()
pr = json.load(open(A.PRISES))
v('décision garder_les_deux : prise en attente, confirmée, version IMAX notée', pr.get('429617-aa', {}).get('etat') == 'attente'
  and pr['429617-aa'].get('confirme_perte') and pr['429617-aa'].get('garder_les_deux') == 'IMAX', pr.get('429617-aa'))
v('décision garder_les_deux sans perte d\'édition ni de VF : refusée', '1-bb' not in pr)
v('b6_garder_les_deux reste « coupe »', A.Q.regle_v2('b6_garder_les_deux') == 'coupe')
print('garder-les-deux : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
