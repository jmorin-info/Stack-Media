#!/usr/bin/env python3
"""Tests hors ligne de audit-expert-integration-20261224 (lot 1 + réponses de jmorin) : garde du son, contrôle après arrivée, demande et
exécution du retour automatique (Radarr, base et module de retour simulés), piste d'origine. Aucun réseau, aucun fichier de la médiathèque."""
import importlib.util, json, os, sqlite3, sys, tempfile
R = '/srv/media-stack/scripts/qualite'
sys.path.insert(0, R)
import qualite_lib as Q

ok = ko = 0
def verif(nom, cond):
    global ok, ko
    if cond: ok += 1
    else: ko += 1; print('ÉCHEC', nom)

# garde du son
verif('atmos -> dtshdma = perte objets', Q.perte_son(6, 3) is not None)
verif('dtshdma -> ddp atmos = perte sans perte', Q.perte_son(3, 2) is not None)
verif('truehd -> dtshdma : pas une perte', Q.perte_son(4, 3) is None)
verif('ddp atmos -> truehd atmos : pas une perte', Q.perte_son(2, 6) is None)
verif('mp3 -> ddp : pas une perte', Q.perte_son(1, 1) is None)
verif('inconnu : pas de décision', Q.perte_son(None, 1) is None)

# contrôle après arrivée
Q.SOURCES_V2.update(pistes={'Film (2020)/ancien.mkv': {'type': 'film', 'attendue': {'codec': 'TrueHD Atmos'}, 'attendue_enfants': {'codec': 'TrueHD Atmos'}}}, fiches={})
r = {'ancien_chemin': '/data/trident/films/Film (2020)/ancien.mkv', 'release': 'Film.2020.2160p.UHD.BluRay.REMUX.DV.FEL.DTS-HD.MA.5.1-X', 'ancien_dv': '7-MEL', 'id': 7}
verif('FEL réel mesuré après arrivée : pas d alerte', Q.controle_son_apres(r, {'audio': 3, 'audio_meilleure': 3, 'dv': '7-FEL', 'qualite': 'Remux-2160p'}) is None)
verif('FEL annoncé, MEL reçu, son perdu : alerte', 'son servi perdu' in (Q.controle_son_apres(r, {'audio': 3, 'audio_meilleure': 3, 'dv': '7-MEL', 'qualite': 'Remux-2160p'}) or ''))
r2 = dict(r, release='Film.2020.2160p.UHD.BluRay.REMUX.DV.TrueHD.Atmos.7.1-X')
verif('Atmos promis, AC3 reçu : son promis non obtenu', 'son promis' in (Q.controle_son_apres(r2, {'audio': 1, 'audio_meilleure': 1, 'dv': '7-MEL', 'qualite': 'Remux-2160p'}) or ''))
verif('Atmos promis et reçu : rien', Q.controle_son_apres(r2, {'audio': 6, 'audio_meilleure': 6, 'dv': '7-MEL', 'qualite': 'Remux-2160p'}) is None)
r3 = {'ancien_chemin': '/data/trident/films/Film (2020)/Film [Bluray-2160p].mkv', 'release': 'Film.2020.2160p.WEB-DL.DV.DDP5.1-X', 'ancien_dv': 'aucun', 'id': 8}
Q.SOURCES_V2['pistes']['Film (2020)/Film [Bluray-2160p].mkv'] = {'type': 'film', 'attendue': {'codec': 'DTS-HD MA'}}
verif('réponse 5 : WEB DV après encode 4K sans DV : pas d alerte', Q.controle_son_apres(r3, {'audio': 1, 'audio_meilleure': 1, 'dv': '8', 'qualite': 'WEBDL-2160p'}) is None)

# piste d'origine (réponse 2)
avant = [{'codec': 'TrueHD Atmos', 'langue': 'eng', 'canaux': 8}, {'codec': 'FLAC', 'langue': 'eng', 'canaux': 1}, {'codec': 'AC3', 'langue': 'fre', 'canaux': 6}]
verif('piste d origine reconnue', Q.pistes_origine(avant) == {'eng'})
verif('perdue si la nouvelle n a plus de mono', Q.perd_piste_origine(avant, [{'codec': 'TrueHD Atmos', 'langue': 'eng', 'canaux': 8}]))
verif('gardée si mono présente', not Q.perd_piste_origine(avant, [{'codec': 'TrueHD Atmos', 'langue': 'en', 'canaux': 8}, {'codec': 'DTS-HD MA', 'langue': 'eng', 'canaux': 2}]))
verif('pas de piste d origine sans remix', Q.pistes_origine([{'codec': 'FLAC', 'langue': 'eng', 'canaux': 2}]) == set())

# demande de retour (qualite-dv-file) puis exécution (retour-son), tout simulé
tmp = tempfile.mkdtemp()
s = importlib.util.spec_from_file_location('dvf', R + '/qualite-dv-file.py'); DVF = importlib.util.module_from_spec(s); s.loader.exec_module(DVF)
DVF.RETOURS_SON = tmp + '/demandes.json'; DVF.L = lambda m: None
row = {'id': 7, 'film_id': 42, 'titre': 'Film', 'date': '2026-12-25 03:11:00', 'statut': 'ALERTE', 'ancien_chemin': '/data/trident/films/Film (2020)/ancien.mkv',
       'ancien_rang': 90.0, 'ancien_dv': '7-MEL', 'profil_avant': 4, 'monitored_avant': 0, 'release': r['release']}
DVF.demander_retour_son(row, {'id': 42, 'title': 'Film'}, {'fichier_id': 99, 'chemin': '/data/trident/films/Film (2020)/nouveau.mkv'}, 'son servi perdu')
DVF.demander_retour_son(row, {'id': 42, 'title': 'Film'}, {'fichier_id': 99, 'chemin': '/data/trident/films/Film (2020)/nouveau.mkv'}, 'son servi perdu')
d = json.load(open(tmp + '/demandes.json'))
verif('une seule demande par remplacement', len(d['demandes']) == 1 and d['demandes'][0]['statut'] == 'a-faire')

s = importlib.util.spec_from_file_location('rs', R + '/retour-son.py'); RS = importlib.util.module_from_spec(s); s.loader.exec_module(RS)
RS.DEMANDES = tmp + '/demandes.json'
db = tmp + '/etat.db'
c = sqlite3.connect(db); c.execute(Q.SCHEMA if hasattr(Q, 'SCHEMA') else 'CREATE TABLE remplacements(id INTEGER PRIMARY KEY, film_id INTEGER, titre TEXT, date TEXT, statut TEXT, ancien_fichier_id INTEGER, ancien_chemin TEXT, ancien_rang REAL, ancien_langues TEXT, ancien_dv TEXT, release TEXT, release_rang REAL, attendu_dv TEXT, profil_avant INTEGER, monitored_avant INTEGER, profil_pose INTEGER, indexeur TEXT, nouveau_fichier_id INTEGER, nouveau_dv TEXT, detail TEXT, fin TEXT)')
c.execute("INSERT INTO remplacements(id,film_id,titre,date,statut,ancien_chemin,ancien_rang,ancien_dv,profil_avant,monitored_avant,release) VALUES (7,42,'Film','2026-12-25 03:11:00','ALERTE',?,90,'7-MEL',4,0,?)",
          (row['ancien_chemin'], row['release'])); c.commit(); c.close()
Q.DB = db
appels = []
def radarr(m, chemin, corps=None, **k):
    appels.append((m, chemin, corps and {x: corps.get(x) for x in ('qualityProfileId', 'monitored')}))
    return {'id': 42, 'tmdbId': 5, 'hasFile': True, 'movieFile': {'id': 99}, 'qualityProfileId': 9, 'monitored': True}
Q.Arr = lambda nom: radarr
Q.ntfy = lambda *a, **k: None
class FauxRL:
    entrees = []
    def dans_corbeille(self, genre, nom, depuis=0): return '/srv/media/library/.corbeille/radarr/Film (2020)/' + nom
    def journal_ajouter(self, e): self.entrees.append(('journal', e['cle']))
    def retour_entree(self, e, appliquer): self.entrees.append(('retour', e['corbeille'][0]['corbeille'], appliquer)); return dict(e, statut='annule')
rl = FauxRL(); RS.module_rl = lambda: rl
RS.traiter(False)
verif('simulation : rien remis', not [x for x in rl.entrees if x[0] == 'retour'] and not [a for a in appels if a[0] == 'PUT'])
RS.traiter(True)
verif('appliquer : ancienne version remise', ('retour', '/srv/media/library/.corbeille/radarr/Film (2020)/ancien.mkv', True) in rl.entrees)
verif('profil et surveillance d avant remis', ('PUT', '/movie/42', {'qualityProfileId': 4, 'monitored': False}) in appels)
verif('demande marquée faite', json.load(open(tmp + '/demandes.json'))['demandes'][0]['statut'] == 'fait')
verif('remplacement marqué retour-son', sqlite3.connect(db).execute('SELECT statut FROM remplacements WHERE id=7').fetchone()[0] == 'retour-son')
n = len(rl.entrees); RS.traiter(True)
verif('pas de second retour', len(rl.entrees) == n)

# ---- lot 2 : mesure avant la prise (pure ; aucune lecture réelle)
import importlib
MAP = importlib.import_module('mesure_avant_prise')
sortie = json.dumps({'streams': [
    {'index': 0, 'codec_type': 'video', 'codec_name': 'hevc', 'width': 3840, 'height': 2160, 'r_frame_rate': '24000/1001', 'color_transfer': 'smpte2084',
     'side_data_list': [{'side_data_type': 'DOVI configuration record', 'dv_profile': 7}]},
    {'index': 1, 'codec_type': 'audio', 'codec_name': 'dts', 'profile': 'DTS-HD MA', 'channels': 6, 'tags': {'language': 'eng'}},
    {'index': 2, 'codec_type': 'audio', 'codec_name': 'ac3', 'channels': 2, 'tags': {'language': 'eng', 'title': 'Commentary'}}],
    'format': {'duration': '7800.5', 'bit_rate': '75000000'}}) + '\n=====RPU\nSummary:\n  Profile: 7 (FEL)\n=====CADRE\ncrop=3840:1600:0:280\ncrop=3840:2160:0:0\ncrop=3840:1600:0:280\n'
m = MAP.analyser(sortie)
verif('mesure : FEL lu dans le RPU', m['dv'] == '7-FEL')
verif('mesure : cadence 23,976', m['cadence'] == 23.976)
verif('mesure : commentaire ignoré', len(m['pistes']) == 1)
verif('mesure : cadre variable', Q.cadre_variable(m['cadres']) and m['cadres'][0] == 2.4)
verif('mesure : ERREUR lue', 'erreur' in MAP.analyser('ERREUR 404'))
FILM = {'id': 1, 'title': 'F', 'originalLanguage': {'name': 'English'}, 'genres': []}
rel = {'title': 'F.2160p.UHD.BluRay.REMUX.DV.FEL.HDR.DTS-HD.MA.5.1-X', 'quality': {'quality': {'name': 'Remux-2160p', 'resolution': 2160}}, 'infoHash': 'h'}
c = {'rel': rel, 'tier': 100.0, 'dv': '7-FEL', 'audio': 3}
mel_atmos = {'tier': 90.0, 'audio': 6, 'dv': '7-MEL', 'qualite': 'Remux-2160p', 'edition': 'cinema'}
Q.REGLES_V2_FORCE.update(c1_son_garde='actif', c3_dv_selon_master='actif')
v, mo, cm = Q.juger_mesure(FILM, c, m, mel_atmos, 7800)
verif('réponse 1 : vrai FEL mesuré devant MEL Atmos', v == 'remplace')
m_mel = dict(m, dv='7-MEL')
verif('réponse 1 : « FEL » mesuré MEL : jamais pris', Q.juger_mesure(FILM, c, m_mel, mel_atmos, 7800)[0] != 'remplace')
verif('durée différente = autre montage', 'durée' in (Q.juger_mesure(FILM, c, m, mel_atmos, 9000)[1] or ''))
verif('cadence 25 refusée', Q.juger_mesure(FILM, c, dict(m, cadence=25.0), mel_atmos, 7800)[0] == 'non')
web = {'rel': {'title': 'Spider-Man.IMAX.2160p.WEB-DL.TrueHD.Atmos-X', 'quality': {'quality': {'name': 'WEBDL-2160p', 'resolution': 2160}}, 'infoHash': 'h'}, 'tier': 60.5, 'dv': '8', 'audio': 6}
mw = dict(m, dv='8', debit_video=80, pistes=[{'codec': 'truehd', 'profil': 'Dolby TrueHD + Dolby Atmos', 'canaux': 8, 'langue': 'eng'}])
verif('WEB-DL 80 Mb/s + TrueHD = niveau disque', Q.juger_mesure(FILM, web, mw, {'tier': 70.0, 'audio': 6, 'dv': 'aucun', 'qualite': 'Remux-2160p'}, 7800)[2]['tier'] == 80.0)
verif('rang mesuré TrueHD Atmos = 6', Q.rang_piste(mw['pistes'][0]) == 6)
sdr = dict(m, dv='aucun', hdr='SDR', pistes=[{'codec': 'eac3', 'profil': '', 'canaux': 6, 'langue': 'eng'}])
c_sdr = {'rel': {'title': 'F.2160p.WEB-DL.DDP5.1-X', 'quality': {'quality': {'name': 'WEBDL-2160p', 'resolution': 2160}}, 'infoHash': 'h'}, 'tier': 42.5, 'dv': 'aucun', 'audio': 1}
verif('2160p SDR contre remux 1080p sans perte = à choisir', Q.juger_mesure(FILM, c_sdr, sdr, {'tier': 40.0, 'audio': 3, 'dv': 'aucun', 'qualite': 'Remux-1080p'}, 7800)[0] == 'a-choisir')
Q.REGLES_V2_FORCE.clear(); Q.REGLES_V2_FORCE['c5_mesure_avant_prise'] = 'coupe'
verif('interrupteur coupé : rien lu', MAP.confirmer(FILM, c, mel_atmos) == (True, c, ''))

# fichier de règles illisible : protections actives par défaut, ligne pour le bilan
Q.REGLES_V2_FORCE.clear(); Q._REGLES_V2_CACHE.clear()
anc_f, anc_e = Q.REGLES_V2_FICHIER, Q.REGLES_V2_ETAT
Q.REGLES_V2_FICHIER = tmp + '/absent.json'; Q.REGLES_V2_ETAT = tmp + '/regles-etat.json'
verif('fichier absent : garde du son active', Q.regle_v2('c1_son_garde') == 'actif')
verif('fichier absent : garde d édition active', Q.regle_v2('b6_garde_edition') == 'actif' and Q.regle_v2('c2_edition_ordre') == 'actif' and Q.regle_v2('c3_dv_selon_master') == 'actif')
verif('fichier absent : ligne du bilan écrite', 'protections par défaut' in json.load(open(tmp + '/regles-etat.json'))['ligne_bilan'])
open(tmp + '/casse.json', 'w').write('{ pas du json')
Q.REGLES_V2_FICHIER = tmp + '/casse.json'; os.remove(tmp + '/regles-etat.json')
verif('fichier illisible : protections actives', Q.regle_v2('c1_son_controle_apres') == 'actif' and os.path.exists(tmp + '/regles-etat.json'))
Q.REGLES_V2_FICHIER, Q.REGLES_V2_ETAT = anc_f, anc_e

open(tmp + '/src.json', 'w').write('{}'); verif('copie pour la page : atomique, 644', Q.copier_pour_page(tmp + '/src.json', 'c.json', tmp + '/page') and oct(os.stat(tmp + '/page/c.json').st_mode & 0o777) == '0o644')
print(f'audit-expert : {ok} vérifications, {ko} échec(s)')
sys.exit(1 if ko else 0)
