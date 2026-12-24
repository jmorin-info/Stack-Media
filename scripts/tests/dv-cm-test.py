#!/usr/bin/env python3
"""Tests hors ligne de scripts/qualite/dv-cm.py (chantier dv-cm-20261224). Aucun réseau, aucun média lu, aucun service réel.
RPU factices fabriqués par dovi_tool generate (CM v2.9 et v4.0) dans un dossier temporaire, sorties de sonde reconstituées,
gardes avec de faux compteurs, inventaire écrit dans un dossier temporaire."""
import importlib.util, json, os, subprocess, sys, tempfile

TMP = tempfile.mkdtemp(prefix='dv-cm-test-')
os.environ['DVCM_INVENTAIRE'] = TMP + '/dv-cm.json'
os.environ['DVCM_SAUVE'] = TMP + '/sauve'
os.makedirs(TMP + '/sauve')
ICI = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('dvcm', os.path.join(ICI, '..', 'qualite', 'dv-cm.py'))
M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
DOVI = M.Q.DOVI_TOOL
echecs = []


def ok(cond, nom):
    print(('ok    ' if cond else 'ECHEC ') + nom)
    if not cond:
        echecs.append(nom)


def entete(profil=8, compat=1):
    return json.dumps({'streams': [{'codec_name': 'hevc', 'width': 3840, 'height': 2160, 'color_transfer': 'smpte2084',
                                    'side_data_list': [{'side_data_type': 'DOVI configuration record', 'dv_profile': profil,
                                                        'dv_bl_signal_compatibility_id': compat}]}]})


def rpu(nom, cm, blocs):
    cfg = {'cm_version': cm, 'profile': '8.1', 'length': 24,
           'level6': {'max_display_mastering_luminance': 1000, 'min_display_mastering_luminance': 1, 'max_content_light_level': 1000,
                      'max_frame_average_light_level': 400},
           'default_metadata_blocks': blocs}
    j, b = f'{TMP}/{nom}.json', f'{TMP}/{nom}.bin'
    json.dump(cfg, open(j, 'w'))
    subprocess.run([DOVI, 'generate', '-j', j, '-o', b], check=True, capture_output=True)
    resume = subprocess.run([DOVI, 'info', '-i', b, '--summary'], capture_output=True, text=True).stdout
    subprocess.run([DOVI, 'export', '-i', b, '-d', f'all={TMP}/{nom}-all.json'], check=True, capture_output=True)
    niv = subprocess.run([sys.executable, '-I', '-c', M.AGREGE, f'{TMP}/{nom}-all.json'], capture_output=True, text=True).stdout
    return resume, niv


TRIM = dict(trim_slope=2048, trim_offset=2048, trim_power=2048, trim_chroma_weight=2048, trim_saturation_gain=2048, ms_weight=2048)
r29, n29 = rpu('v29', 'V29', [{'Level2': dict(TRIM, target_nits=100)}, {'Level2': dict(TRIM, target_nits=600)},
                               {'Level5': {'active_area_left_offset': 0, 'active_area_right_offset': 0, 'active_area_top_offset': 276, 'active_area_bottom_offset': 276}}])
r40, n40 = rpu('v40', 'V40', [{'Level2': dict(TRIM, target_nits=100)}, {'Level8': dict(TRIM, target_display_index=1)}])
r40n, n40n = rpu('v40-sans-l8', 'V40', [{'Level2': dict(TRIM, target_nits=100)}])

# 1. CM v2.9 (RPU factice réel)
m = M.analyser_sortie(entete() + '\n=====RPU\n' + r29 + '\n=====NIVEAUX\n' + n29)
ok(m['cm'] == '2.9' and m['profil'] == '8.1' and m['erreur'] is None, 'CM v2.9 reconnu, profil 8.1')
ok({'L2', 'L5', 'L6'} <= set(m['niveaux']) and 'L254' not in m['niveaux'], 'niveaux CM 2.9 : L2, L5, L6, pas de L254')
ok(100 in m['l2_nits'], 'trim L2 100 nits lu')
ok(M.phrase(m) == 'Dolby Vision, réglages standard (CM 2.9)', 'phrase CM 2.9')

# 2. CM v4.0 avec L8
m = M.analyser_sortie(entete() + '\n=====RPU\n' + r40 + '\n=====NIVEAUX\n' + n40)
ok(m['cm'] == '4.0' and M.type_cm(m) == '4.0-fin', 'CM v4.0 avec L8 = réglages fins')
ok({'L8', 'L9', 'L254'} <= set(m['niveaux']), 'niveaux CM 4.0 : L8, L9, L254')
ok(M.phrase(m) == 'Dolby Vision, réglages fins (CM 4.0)', 'phrase « Dolby Vision, réglages fins (CM 4.0) »')
ok(m['images'] == 24 and m['images_cm40'] == 24, 'images comptées')
ok(M.court(m) == 'DV P8.1 · CM 4.0 · master 1000 nits', 'étiquette courte (avec le master)')

# 3. CM v4.0 sans L8 (structure 4.0 ajoutée, aucun trim par écran)
m = M.analyser_sortie(entete() + '\n=====RPU\n' + r40n + '\n=====NIVEAUX\n' + n40n)
ok(M.type_cm(m) == '4.0-sans-l8' and 'sans réglage fin' in M.phrase(m), 'CM 4.0 sans L8 distingué')

# 4. P7 FEL, version mixte « 1 + 2 » (résumé reconstitué d'après rpu_info.rs de dovi_tool)
res = 'Summary:\n  Frames: 120\n  Profile: 7 (FEL)\n  DM version: 1 + 2 (CM 2.9 and 4.0)\n  L2 trims: 100 nits, 600 nits\n  L8 trims: 100 nits\n'
m = M.analyser_sortie(entete(7, 6) + '\n=====RPU\n' + res)
ok(m['profil'] == '7' and m['couche'] == 'FEL' and m['cm'] == '4.0' and m['cm40_partiel'], 'P7 FEL, CM mixte -> 4.0 partiel')
ok(M.phrase(m) == 'Dolby Vision du disque, couche complète (FEL), réglages fins (CM 4.0)', 'phrase P7 FEL')
ok(m['l2_nits'] == [100, 600] and m['l8_nits'] == [100], 'listes de trims L2 / L8 lues')
m = M.analyser_sortie(entete(7, 6) + '\n=====RPU\n' + res.replace('FEL', 'MEL').replace('1 + 2 (CM 2.9 and 4.0)', '1 (CM v2.9)').replace('  L8 trims: 100 nits\n', ''))
ok(m['couche'] == 'MEL' and m['cm'] == '2.9' and M.phrase(m) == 'Dolby Vision du disque, réglages standard (CM 2.9)', 'P7 MEL CM 2.9')
m = M.analyser_sortie(entete(5, 0) + '\n=====RPU\n' + 'Summary:\n  Profile: 5\n  DM version: 2 (CM v4.0)\n  L8 trims: 100 nits\n')
ok(m['profil'] == '5' and M.phrase(m).startswith('Dolby Vision (version streaming)'), 'P5')
m = M.analyser_sortie(entete(8, 4) + '\n=====RPU\n' + 'Summary:\n  Profile: 8\n  DM version: 1 (CM v2.9)\n')
ok(m['profil'] == '8.4' and 'HLG' in M.phrase(m), 'P8.4 HLG')

# 4 bis. champs du chapitre 01 : positions, master, L6, mixte, cibles L8, CM 2.9 sans L2
res2 = ('POSITIONS 600 2400 4200\nSummary:\n  Frames: 144\n  Profile: 8\n  DM version: 1 + 2 (CM 2.9 and 4.0)\n  Scene/shot count: 7\n'
        '  RPU mastering display: 0.0050/4000 nits\n  L2 trims: 100 nits, 600 nits, 1000 nits\n  L8 trims: 100 nits, 1000 nits\n')
niv2 = json.dumps({'images': 144, 'images_cm40': 96, 'niveaux': ['L1', 'L2', 'L3', 'L6', 'L8', 'L9', 'L254'], 'l8_index': [1, 7], 'l254': [[0, 2]],
                   'l6': [1000, 50, 980, 280], 'l11': []})
m = M.analyser_sortie(entete() + '\n=====RPU\n' + res2 + '=====NIVEAUX\n' + niv2)
ok(m['positions'] == [600, 2400, 4200] and m['plans'] == 7, 'trois positions et nombre de plans lus')
ok(m['dv_cm'] == 'mixte' and m['dv_l8'] == 2 and m['trims_l2'] == '100,600,1000' and m['trims_l8'] == '100,1000', 'mixte, 2 cibles L8, trims cibles')
ok(m['mastering_max'] == 4000 and m['l6_max'] == 1000 and m['mastering_incoherent'] and 'master-incoherent' in {x['code'] for x in m['signalements']}, 'master 4000 contre L6 1000 : incohérence signalée')
ok(m['l254'] == ['0 2'], 'L254 lu')
m = M.analyser_sortie(entete(7, 6) + '\n=====RPU\nSummary:\n  Profile: 7 (MEL)\n  DM version: 1 (CM v2.9)\n  RPU mastering display: 0.0001/1000 nits\n')
ok(not m['mastering_incoherent'] and 'sans réglage de l' in M.phrase(m), 'CM 2.9 sans L2 : « analyse seule »')
ok("-readrate 1" in M.SCRIPT and M.SCRIPT.count('-frames:v 48') == 1 and 'D*7/10' in M.SCRIPT, 'trois positions de 48 images (10, 40, 70 %)')

# 5. erreurs
ok(M.analyser_sortie('ERREUR lecture\nNo such file')['erreur'].startswith('ERREUR'), 'fichier illisible')
m = M.analyser_sortie(json.dumps({'streams': [{'codec_name': 'hevc'}]}) + '\n=====RPU\n')
ok(m['profil'] == 'aucun' and m['erreur'] is None and M.phrase(m) == 'SDR', 'pas de DV : fiche image seule, sans erreur')
m = M.analyser_sortie(entete() + '\n=====RPU\nSANS RPU\n')
ok(m['erreur'] and m['cm'] is None and 'non lu' in M.phrase(m), 'RPU introuvable')
ok(M.analyser_sortie('')['erreur'] == 'sortie vide', 'sortie vide')

# 6. gardes (faux compteurs, aucun conteneur réel)
compteurs = {101: [0, 10_000_000], 102: [0, 100]}
lire = lambda p: compteurs[p].pop(0)
r = M.lecture_en_cours(('a', 'b'), intervalle=0.01, lire=lire, pid_de=lambda c: {'a': '101', 'b': '102'}[c])
ok(r is not None and 'lecture en cours' in r, 'lecture détectée (débit sortant élevé)')
compteurs = {101: [0, 500], 102: [0, 100]}
ok(M.lecture_en_cours(('a', 'b'), intervalle=0.01, lire=lambda p: compteurs[p].pop(0), pid_de=lambda c: {'a': '101', 'b': '102'}[c]) is None,
   'pas de lecture (débit faible)')
ok(M.lecture_en_cours(('a',), intervalle=0.01, lire=lire, pid_de=lambda c: '') is None, 'conteneur absent ignoré')
ok(M.transfert_en_cours(('u1', 'u2'), actif=lambda u: u == 'u2') == 'transfert ou lecture de fond en cours (u2)', 'transfert détecté')
ok(M.transfert_en_cours(('u1',), actif=lambda u: False) is None, 'aucun transfert')
os.makedirs(TMP + '/disques'); M.DISQUES_ETAT = TMP + '/disques'
M.POINTS = {'trident': ('/', '/'), 'pool': ('/', '/')}
ok(M.garde_disques_legere() is None, 'garde légère : disques sains')
open(TMP + '/disques/quarantaine-pool', 'w').close()
ok('quarantaine' in (M.garde_disques_legere() or ''), 'garde légère : quarantaine refusée')
os.remove(TMP + '/disques/quarantaine-pool'); json.dump({'trident': {'etat': 'incident'}}, open(TMP + '/disques/etat.json', 'w'))
ok('incident' in (M.garde_disques_legere() or ''), 'garde légère : incident refusé')
M.POINTS = {'trident': (TMP + '/disques', TMP + '/disques')}; os.remove(TMP + '/disques/etat.json')
ok('non monté' in (M.garde_disques_legere() or ''), 'garde légère : point non monté refusé')
noms = {'Arrow', 'Reign', 'The Mandalorians'}
ok(M.serie_exclue('/data/trident/series/Arrow/S01/a.mkv', noms), 'série du déplacement exclue')
ok(M.serie_exclue('/data/library/trident-series/Reign/x.mkv', noms), 'copie du pool exclue')
ok(not M.serie_exclue('/data/trident/series/The Expanse/x.mkv', noms), 'autre série gardée')
ok(not M.serie_exclue('/data/trident/films/Arrow (2020)/x.mkv', noms), 'film homonyme gardé')

# 7. sonde : lecture seule, sans réseau, débit plafonné
ok('-readrate 1' in M.SCRIPT and 'timeout 90' in M.SCRIPT, 'lecture partielle au débit d une lecture normale, bornée dans le temps')
import inspect
src = inspect.getsource(M.docker_sonde)
ok("'--network', 'none'" in src and src.count(':ro') >= 5 and src.count("'-v'") == 5, 'conteneur sans réseau, 5 montages tous en lecture seule')
ok(not any(x in M.SCRIPT for x in ('inject-rpu', 'convert', ' mux', '-c:v lib', '> "$F"')), 'aucune conversion ni écriture du média')

# 8. choix des titres
def c(service, prov, titre, i, saison=None):
    return {'cle': f'{service}:{i}:1', 'service': service, 'provenance': prov, 'titre': titre, 'chemin': f'/data/x/{titre}/{i}.mkv',
            'saison': saison, 'nom_origine': ''}
cands = [c('radarr', 'Trident', f'F{i}', i) for i in range(20)] + [c('radarr', 'débrideur', f'D{i}', 100 + i) for i in range(10)] + \
        [c('sonarr', 'Trident', f'S{i % 4}', 200 + i, 1) for i in range(16)]
e = M.choisir(cands, 'echantillon', 30, {}, set(), False)
ok(len(e) == 30 and sum(x['service'] == 'radarr' and x['provenance'] == 'débrideur' for x in e) >= 8, 'échantillon : 30 titres dont 8 chez le débrideur')
ok(all(sum(1 for x in e if x['service'] == 'sonarr' and x['titre'] == t) <= 2 for t in ('S0', 'S1', 'S2', 'S3')), 'échantillon : au plus 2 épisodes par série')
ok(M.choisir(cands, 'echantillon', 30, {}, set(), False) == e, 'échantillon reproductible (graine fixe)')
inv = {'titres': {'radarr:0:1': {'cm': '4.0', 'image': {}}, 'radarr:3:1': {'cm': '2.9'}, 'radarr:1:1': {'erreur': 'délai', 'cm': None, 'date': '2026-01-01', 'image': None},
                  'radarr:2:1': {'erreur': 'délai', 'cm': None, 'date': '2999-01-01', 'image': None}}}
nuit = M.choisir(cands, 'nuit', 100, inv, set(), False)
cles = {x['cle'] for x in nuit}
ok('radarr:0:1' not in cles and 'radarr:1:1' in cles and 'radarr:2:1' not in cles and 'radarr:3:1' in cles, 'nuit : déjà lus sautés, échecs anciens et mesures sans fiche repris')
ok(nuit[0]['service'] == 'radarr' and nuit[-1]['service'] == 'sonarr', 'nuit : films d abord')
ok(len(M.choisir(cands, 'nuit', 5, inv, set(), False)) == 5, 'nuit : plafond --n')

# 8 bis. fiche image (A-2, A-14, A-15), signalements (A-3, A-7, A-10), hybrides (A-8)
MI = {'media': {'track': [
    {'@type': 'General'},
    {'@type': 'Video', 'BitDepth': '10', 'colour_primaries': 'BT.2020', 'HDR_Format': 'SMPTE ST 2086 / SMPTE ST 2094 App 4',
     'MasteringDisplay_Luminance': 'min: 0.0050 cd/m2, max: 4000 cd/m2', 'MaxCLL': '1913 cd/m2', 'MaxFALL': '150 cd/m2', 'BitRate': '18000000',
     'Encoded_Library_Name': 'x265', 'Encoded_Library': 'x265 - 3.5', 'FrameCount': '172800'},
    {'@type': 'Audio', 'Format': 'MLP FBA', 'Format_Commercial_IfAny': 'Dolby TrueHD with Dolby Atmos', 'Channels': '8', 'Language': 'en'},
    {'@type': 'Audio', 'Format': 'E-AC-3', 'Format_Commercial_IfAny': 'Dolby Digital Plus', 'Channels': '6', 'Language': 'fr'},
    {'@type': 'Text', 'Format': 'PGS', 'Language': 'fr', 'Forced': 'Yes', 'Default': 'Yes'},
    {'@type': 'Text', 'Format': 'UTF-8', 'Language': 'fr', 'Forced': 'No'}]}}
ff = json.dumps({'streams': [{'codec_name': 'hevc', 'width': 3840, 'height': 1600, 'pix_fmt': 'yuv420p10le', 'color_primaries': 'bt2020',
                              'color_transfer': 'smpte2084'}], 'format': {'duration': '7200.0'}})
sortie = ff + '\n=====MEDIAINFO\n' + json.dumps(MI) + '\n=====HDR10P\nHDR10P 24 24\n=====RPU\n'
m = M.analyser_sortie(sortie, 'Film.2020.2160p.UHD.BluRay.REMUX.HDR10Plus.TrueHD.Atmos-GRP')
f = m['image']
ok(m['profil'] == 'aucun' and f['transfert'] == 'PQ' and f['bits'] == 10 and f['primaires'] == 'BT.2020', 'fiche : PQ, 10 bits, BT.2020')
ok(f['master_max'] == 4000 and f['maxcll'] == 1913 and f['maxfall'] == 150 and f['hdr10plus'] and f['hdr10plus_images'] == '24/24', 'fiche : master, MaxCLL/FALL, HDR10+ sur 24 images')
ok(f['debit_video'] == 18.0 and f['encodeur'] == 'x265' and f['images_video'] == 172800, 'fiche : débit vidéo, encodeur, nombre d images')
ok(f['audio'][0]['objets'] and f['audio'][0]['sans_perte'] and not f['audio'][1]['sans_perte'], 'son : TrueHD Atmos sans perte, DD+ avec perte')
ok(f['sous_titres'][0] == {'format': 'PGS (image)', 'image': True, 'langue': 'fre', 'force': True, 'defaut': True, 'titre': ''}, 'sous-titres : PGS forcé')
codes = {x['code'] for x in m['signalements']}
ok('faux-remux' in codes, 'faux remux : « Remux » annoncé, vidéo x265')
ok(M.phrase(m) == 'HDR10+, master 4000 nits' and M.court(m) == 'HDR10+ · master 4000 nits', 'phrase et étiquette HDR10+')
MI2 = json.loads(json.dumps(MI)); MI2['media']['track'][1].update(BitDepth='8', colour_primaries='BT.709', MaxCLL='', HDR_Format='SMPTE ST 2086', Encoded_Library_Name='', Encoded_Library='', BitRate='60000000')
m = M.analyser_sortie(ff.replace('yuv420p10le', 'yuv420p') + '\n=====MEDIAINFO\n' + json.dumps(MI2) + '\n=====HDR10P\nHDR10P 0 24\n=====RPU\n', 'Film.REMUX')
codes = {x['code'] for x in m['signalements']}
ok({'hdr-8-bits', 'hdr-rec709', 'maxcll-absent'} <= codes and 'faux-remux' not in codes, 'image douteuse : 8 bits, Rec.709, MaxCLL absent ; vrai remux non signalé')
ok(m['image']['hdr10plus'] is False, 'HDR10+ absent sur 24 images')
m = M.analyser_sortie(ff.replace('smpte2084', 'bt709').replace('3840', '3840') + '\n=====MEDIAINFO\n' + json.dumps(MI) + '\n=====HDR10P\nHDR10P 0 0\n=====RPU\n')
ok('sdr-rec2020' in {x['code'] for x in m['signalements']}, '4K SDR marqué Rec.2020')
m = M.analyser_sortie(entete(7, 6) + '\n=====RPU\nSummary:\n  Profile: 7\n  DM version: 1 (CM v2.9)\n  RPU mastering display: 0.0001/1000 nits\n')
ok('p7-sans-couche' in {x['code'] for x in m['signalements']}, 'profil 7 sans couche identifiée signalé')
m = M.analyser_sortie(entete(7, 6) + '\n=====RPU\nSANS RPU\n')
ok(any('absente ou illisible' in x['texte'] for x in m['signalements']), 'profil 7 sans RPU : couche absente ou illisible')
m = M.analyser_sortie(ff + '\n=====MEDIAINFO\n' + json.dumps(MI) + '\n=====HDR10P\nHDR10P 0 24\n=====RPU\n')
ok(m['image']['hdr10plus'] is True, 'HDR10+ annoncé par MediaInfo malgré 0 image : retenu (MediaInfo lit le début)')
hy = M.analyser_hybride('Summary:\n  Frames: 172000\n  L5 offsets: top=280, bottom=280, left=0, right=0\n=====CADRE\n3840,2160\ncrop=3840:1600:0:280\n', 172800)
ok(hy['images_rpu'] == 172000 and hy['couverture'] == round(172000 / 172800, 4) and hy['l5_coherent'] is True, 'hybride : couverture et cadre L5 cohérent')
hy = M.analyser_hybride('Summary:\n  Frames: 172800\n  L5 offsets: top=0, bottom=0, left=0, right=0\n=====CADRE\n3840,2160\ncrop=3840:1600:0:280\n', 172800)
ok(hy['couverture'] == 1.0 and hy['l5_coherent'] is False and hy['cadre'] == [280, 280, 0, 0], 'hybride : L5 à 0 contre bandes noires mesurées')
ok(M.analyser_hybride('SANS RPU')['erreur'] == 'RPU illisible', 'hybride : RPU illisible')
cands_h = [dict(c('radarr', 'Trident', 'H', 1), categorie='dv', nom_origine='X.2160p.REMUX.HYBRID.DV'), dict(c('radarr', 'débrideur', 'H2', 2), categorie='dv', nom_origine='X.HYBRID'),
           dict(c('radarr', 'Trident', 'N', 3), categorie='dv', nom_origine='X.REMUX.DV')]
ok([x['titre'] for x in M.hybrides_a_lire({}, cands_h, 5)] == ['H'], 'hybrides : locaux seulement, jamais le débrideur')
ok("'-readrate'" not in M.SCRIPT_HYBRIDE and 'dovi_tool extract-rpu' in M.SCRIPT_HYBRIDE and '> "$F"' not in M.SCRIPT_HYBRIDE, 'hybride : lecture seule')

# 9. inventaire (dossier temporaire)
m = M.analyser_sortie(entete() + '\n=====RPU\n' + r40 + '\n=====NIVEAUX\n' + n40)
inv = M.lire_inventaire()
inv['titres']['radarr:9:1'] = dict(M.entree(dict(cands[0], cle='radarr:9:1'), m))
M.ecrire_inventaire(inv)
lu = json.load(open(os.environ['DVCM_INVENTAIRE']))
ok(lu['resume']['cm40_fin'] == 1 and lu['titres']['radarr:9:1']['phrase'] == 'Dolby Vision, réglages fins (CM 4.0)', 'inventaire écrit et relu')
inv['titres']['radarr:10:1'] = M.entree(dict(cands[1], cle='radarr:10:1', nom_origine='Film.2160p.REMUX-GRP'), M.analyser_sortie(sortie, 'Film.2160p.REMUX-GRP'))
M.ecrire_inventaire(inv)
fi = json.load(open(TMP + '/fiche-image.json')); dvj = json.load(open(os.environ['DVCM_INVENTAIRE']))
ok(len(fi['titres']) == 2 and len(dvj['titres']) == 1 and fi['chiffres']['masters_nits'].get('4000') == 1 and fi['chiffres']['hdr10plus'] == 1,
   'fiche-image.json (tous) et dv-cm.json (Dolby Vision seulement), chiffres')
ok(os.path.exists(TMP + '/sauve/dv-cm.json.avant'), 'copie d avant posée')
ok(not os.path.exists(os.environ['DVCM_INVENTAIRE'] + '.tmp'), 'écriture atomique (pas de .tmp restant)')

# 10. A-9 « son appauvri » et A-10 « profil 7 sans couche » (qualite-dv-file.py), ntfy remplacé par un enregistreur, fichiers temporaires
v = {'type': 'film', 'langues_voulues': ['eng', 'fre'], 'langues_enfants': ['fre', 'eng'],
     'attendue': {'langue': 'eng', 'codec': 'TrueHD Atmos', 'famille': 'truehd'}, 'attendue_enfants': {'langue': 'fre', 'codec': 'AC3', 'famille': 'ac3'},
     'pistes': [[0, 'eng', 'TrueHD Atmos', 7.1], [1, 'fre', 'AC3', 6]]}
r = M.son_appauvri(v)
ok(r == [{'profil': 'enfants', 'servie': 'fre AC3', 'meilleure': 'eng TrueHD Atmos'}], 'son appauvri : profil enfants en VF AC3, VO TrueHD disponible')
v2 = dict(v, attendue_enfants={'langue': 'fre', 'codec': 'DTS-HD MA', 'famille': 'dtshd_ma'})
ok(M.son_appauvri(v2) == [], 'son sans perte servi : rien')
v3 = dict(v, pistes=[[0, 'eng', 'EAC3', 6], [1, 'fre', 'AC3', 6]], attendue={'langue': 'eng', 'codec': 'EAC3', 'famille': 'eac3'})
ok(M.son_appauvri(v3) == [], 'aucune piste sans perte ailleurs : rien')
ok(M.entree_pistes('/data/trident/films/A (2000)/A.mkv', {'smb://x/trident/films/A (2000)/A.mkv': v}) is v, 'rapprochement table des pistes par dossier + fichier')
spec2 = importlib.util.spec_from_file_location('qdf', os.path.join(ICI, '..', 'qualite', 'qualite-dv-file.py'))
QDF = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(QDF)
envois = []
QDF.Q.ntfy = lambda *a, **k: envois.append(a[0]) or True
QDF.Q.options_film_id = lambda i: {}; QDF.Q.options_titre = lambda o, g='movie': {}
QDF.SIGNALEMENTS = TMP + '/signalements-import.json'; QDF.JOURNAL = TMP + '/dv-file.log'
d = QDF.lire_signalements()
d['son_a_controler']['5'] = {'film_id': 9, 'titre': 'Film', 'chemin': '/data/trident/films/A (2000)/A.mkv', 'depuis': '2026-12-24 10:00:00'}
d['son_a_controler']['6'] = {'film_id': 10, 'titre': 'Vieux', 'chemin': '/data/x/B/B.mkv', 'depuis': '2000-01-01 00:00:00'}
d['son_a_controler']['7'] = {'film_id': 11, 'titre': 'Récent', 'chemin': '/data/x/C/C.mkv', 'depuis': '2999-01-01 00:00:00'}
QDF.controle_son(d, False, {'smb://x/trident/films/A (2000)/A.mkv': v})
ok('5' in d['son_appauvri'] and '5' not in d['son_a_controler'] and '6' not in d['son_a_controler'] and '7' in d['son_a_controler'],
   'contrôle du son : signalé, abandon après 3 jours, attente sinon')
ok(envois == ['Meilleure version : son appauvri'], 'une alerte « Meilleure version : … » (règle « qualite » -> bilan du matin)')
sys.path.insert(0, os.path.join(ICI, "..")); import lib_commun as LC  # noqa: E402
ok(LC.regle_de('Meilleure version : son appauvri')[0] == 'qualite' and LC.regle_de('Meilleure version : profil 7 sans couche lisible')[0] == 'qualite',
   'politique des notifications : règle « qualite » (bilan, rien de sonnant)')
envois.clear()
QDF.dvcm().mesurer = lambda c: {'erreur': 'RPU introuvable dans les images lues', 'couche': None}
film = {'id': 3, 'title': 'P7', 'year': 2020, 'movieFile': {'id': 77, 'path': '/x.mkv'}}
ok(QDF.controle_p7(film, {'dv': '7-?'}, d, False) and d['p7_sans_couche']['77']['nature'] == 'aucune couche ou RPU illisible', 'profil 7 : aucune couche, signalé')
ok(not QDF.controle_p7(film, {'dv': '7-?'}, d, False) and envois == ['Meilleure version : profil 7 sans couche lisible'], 'profil 7 : une seule alerte par fichier')
QDF.dvcm().mesurer = lambda c: {'erreur': None, 'couche': 'FEL'}
film2 = dict(film, movieFile={'id': 78, 'path': '/y.mkv'})
ok(not QDF.controle_p7(film2, {'dv': '7-?'}, d, False) and '78' not in d['p7_sans_couche'], 'profil 7 relu FEL : pas d alerte')
ok(not QDF.controle_p7(film2, {'dv': '7-FEL'}, d, False), 'FEL lu dès le départ : rien')
QDF.ecrire_signalements(d)
ok(json.load(open(QDF.SIGNALEMENTS))['p7_sans_couche']['77']['titre'] == 'P7', 'signalements-import.json écrit')

# 11. A-3 / A-4 : section de l'inventaire et mediatheque-chiffres.json (fichiers temporaires, aucune lecture de média)
spec3 = importlib.util.spec_from_file_location('qinv', os.path.join(ICI, '..', 'qualite', 'qualite-inventaire.py'))
QI = importlib.util.module_from_spec(spec3); spec3.loader.exec_module(QI)
json.dump({'x': v}, open(TMP + '/pistes.json', 'w'))
L = QI.section_image(TMP + '/fiche-image.json', TMP + '/pistes.json', QDF.SIGNALEMENTS, TMP + '/chiffres.json')
ch = json.load(open(TMP + '/chiffres.json'))
ok(ch['son_appauvri']['films'] == 1 and ch['p7_sans_couche_import'] == 1 and ch['masters_nits'].get('4000') == 1, 'chiffres de la médiathèque écrits')
ok(any('Master à 4000 nits | 1' in l for l in L) and any('« Remux » annoncé, encode réel' in l for l in L), 'section inventaire : chiffres et image douteuse (faux remux)')

import shutil
shutil.rmtree(TMP, ignore_errors=True)
print(f'{len(echecs)} échec(s)')
sys.exit(1 if echecs else 0)
