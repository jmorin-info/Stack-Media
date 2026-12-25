#!/usr/bin/env python3
"""dv-cm.py (chantier dv-cm-20261224) : version des métadonnées Dolby Vision (CM v2.9 / CM v4.0), profil (5, 7 FEL/MEL, 8.x) et niveaux
présents (L1, L2, L3, L5, L6, L8, L9, L10, L11, L254) de chaque film et épisode Dolby Vision ; et (dossier home cinéma, vague 1) fiche image
de chaque fichier Dolby Vision, HDR ou 4K : bits, primaires, courbe, master, MaxCLL/MaxFALL, HDR10+ sur 3 x 8 images, débit vidéo, encodeur,
pistes son (objets, sans perte), sous-titres (format image/texte, drapeau forcé), signalements « image douteuse » et « faux remux » (A-2, A-3,
A-7, A-10, A-14, A-15), mesure des hybrides (A-8, --hybrides : lecture entière, fichiers locaux, de nuit). LECTURE SEULE de la médiathèque.
Sorties : config/qualite/fiche-image.json (tous) et config/qualite/dv-cm.json (Dolby Vision seulement) ; format : plan/DV-CM-20261224.md § 6.

Comment : ffprobe lit l'en-tête (profil, compatibilité 8.1/8.2/8.4), puis ffmpeg copie 3 × 48 images (≈ 6 s de film en tout, prises à 10, 40 et
70 % de la durée car le début peut n'être que des logos ; à la vitesse d'une lecture normale : -readrate 1) vers dovi_tool qui extrait le RPU ; `dovi_tool info --summary` et `dovi_tool export` (agrégé dans le conteneur) donnent
la version de CM et les niveaux. Tout tourne dans le conteneur de sonde SANS réseau de qualite_lib (montages en lecture seule, --cap-drop ALL,
1 cœur, poids disque 10). Jamais : écriture dans un fichier de la médiathèque, conversion, réencodage, requête vers la box ou la TV.

Gardes, relues AVANT CHAQUE titre (sinon le passage s'arrête, sans erreur) :
  - disques-veille.py --garde trident et --garde pool (disque sain, ni incident ni quarantaine) ;
  - aucune lecture en cours : débit sortant des conteneurs media-samba (Kodi), media-stream et media-mobile-flux (téléphone) < 300 ko/s
    (compteurs réseau lus dans /proc, rien n'est envoyé à la box) ;
  - aucun transfert en cours : unités de copie ou de lecture massive (déplacement vers le WD, rapatriement, intégrité, remplacements…) ;
  - séries du déplacement Trident -> WD jamais lues tant qu'il n'est pas fini (état lu dans /var/lib/autre-service/sauvegardes/deplacement-wd-20261224).

Usage :
  dv-cm.py --simuler [--echantillon|--nuit] [--n N]     plan : gardes et titres qui seraient lus ; AUCUNE lecture de média, rien d'écrit
  dv-cm.py --simuler --lire [--echantillon|--nuit|--fichier radarr:FILMID|sonarr:EPISODEFILEID] [--n N]
                                                       lit les titres (mêmes gardes) et affiche le résultat ; n'écrit rien
  dv-cm.py --appliquer [--echantillon|--nuit|--fichier ...] [--n N] [--jusqua HH:MM] [--pause S] [--hybrides N]
                                                       lit et écrit l'inventaire config/qualite/dv-cm.json (fusion, écriture atomique)
  dv-cm.py --etat                                      résumé de l'inventaire (lecture seule)
  dv-cm.py --recalculer [--appliquer]                  (chaine-image-20261225, P-3) recalcule « ce que ta chaîne en fait » de chaque fiche
                                                       d'après config/home-cinema/chaine-decodage.json (clé image) ; aucune lecture de média
  dv-cm.py --retour [--appliquer]                      retour arrière : inventaire mis de côté dans la sauvegarde, minuterie arrêtée et
                                                       retirée ; sans --appliquer, dit ce qui serait fait
--echantillon : 30 titres répartis (12 films du Trident, 8 films chez le débrideur, 10 épisodes), graine fixe 20261224.
--nuit (défaut de --appliquer) : titres jamais mesurés (ou fichier changé), Dolby Vision puis HDR puis 4K, films d'abord ; au plus --n (60)
titres, rien après --jusqua (06:25). --hybrides N : avant le lot, au plus N hybrides locaux lus EN ENTIER (seulement s'il reste le temps).
Codes : 0 fait (ou passage arrêté proprement par une garde), 2 usage.
"""
import datetime, json, os, random, re, shutil, subprocess, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import qualite_lib as Q          # noqa: E402

MARQUEUR = 'dv-cm-20261224'
PILE = '/srv/media-stack'
INVENTAIRE = os.environ.get('DVCM_INVENTAIRE', PILE + '/config/qualite/dv-cm.json')                 # Dolby Vision seulement
FICHE = os.environ.get('DVCM_FICHE', os.path.join(os.path.dirname(INVENTAIRE), 'fiche-image.json'))  # tous les fichiers lus (A-2)
SAUVE = os.environ.get('DVCM_SAUVE', '/var/lib/autre-service/sauvegardes/' + MARQUEUR)
DEPLACEMENT = '/var/lib/autre-service/sauvegardes/deplacement-wd-20261224/etat.json'
UNITE = 'media-dv-cm'
CONTENEURS_LECTURE = ('media-samba', 'media-stream', 'media-mobile-flux')
SEUIL_LECTURE_OCTETS_S = 300_000       # 300 ko/s ≈ 2,4 Mb/s : la plus petite lecture vidéo dépasse ce débit
UNITES_TRANSFERT = ('deplacement-wd-20261224', 'media-rapatriement', 'media-integrite', 'media-remplacements-langue',
                    'media-ecoute-langues', 'media-qualite-preuve', 'media-sauvegarde', 'media-trident-hebdo', 'media-qualite-inventaire')
GRAINE = 20261224
IMAGE_MI = 'media-dovi:2'          # scripts/qualite/sonde-media-dovi2/Dockerfile : media-dovi:1 + MediaInfo

# ------------------------------------------------------------------------------------------------ sonde (conteneur sans réseau)
AGREGE = r'''
import json, sys
L = json.load(open(sys.argv[1]))
niv, l2, l8, l10, l11, l254, l9 = set(), set(), set(), set(), set(), set(), set()
l5 = False; l6 = None; v40 = 0; prof = set()
for f in L:
    prof.add(f.get('dovi_profile'))
    v = f.get('vdr_dm_data') or {}
    for cle in ('cmv29_metadata', 'cmv40_metadata'):
        for b in ((v.get(cle) or {}).get('ext_metadata_blocks') or []):
            for k, x in b.items():
                n = 'L' + k.replace('Level', '')
                niv.add(n)
                if n == 'L2': l2.add(x.get('target_max_pq'))
                elif n == 'L8': l8.add(x.get('target_display_index'))
                elif n == 'L10': l10.add(x.get('target_display_index'))
                elif n == 'L11': l11.add(x.get('content_type'))
                elif n == 'L254': l254.add((x.get('dm_mode'), x.get('dm_version_index')))
                elif n == 'L9': l9.add(x.get('source_primary_index'))
                elif n == 'L5': l5 = l5 or any(x.get(c) for c in ('active_area_left_offset', 'active_area_right_offset', 'active_area_top_offset', 'active_area_bottom_offset'))
                elif n == 'L6': l6 = [x.get('max_display_mastering_luminance'), x.get('min_display_mastering_luminance'), x.get('max_content_light_level'), x.get('max_frame_average_light_level')]
    if v.get('cmv40_metadata'): v40 += 1
print(json.dumps({'images': len(L), 'images_cm40': v40, 'niveaux': sorted(niv, key=lambda s: int(s[1:])), 'l2_pq': sorted(x for x in l2 if x is not None),
                  'l8_index': sorted(x for x in l8 if x is not None), 'l10_index': sorted(x for x in l10 if x is not None),
                  'l11': sorted(x for x in l11 if x is not None), 'l254': sorted(list(x) for x in l254), 'l9': sorted(x for x in l9 if x is not None),
                  'l5_bandes': bool(l5), 'l6': l6, 'profils_rpu': sorted(x for x in prof if x is not None)}))
'''

SCRIPT = r'''
F="$1"
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height,pix_fmt,color_primaries,color_transfer,r_frame_rate,bit_rate:stream_tags=BPS,BPS-eng:stream_side_data_list:format=duration -of json "$F" > /tmp/p.json 2>/tmp/p.err || { echo "ERREUR lecture"; head -c 200 /tmp/p.err; exit 0; }
cat /tmp/p.json
D=$(sed -n 's/.*"duration": *"\([0-9]*\).*/\1/p' /tmp/p.json | head -1); D=${D:-0}
# trois positions (10 %, 40 %, 70 % du film : le début peut n'être que des logos)
if [ "$D" -gt 600 ]; then P="$((D/10)) $((D*4/10)) $((D*7/10))"; else P="60 0"; fi
echo "=====MEDIAINFO"
# MediaInfo (image media-dovi:2) : en-tête seulement (--ParseSpeed=0)
command -v mediainfo >/dev/null 2>&1 && timeout 120 mediainfo --ParseSpeed=0 --Output=JSON "$F" 2>/dev/null | tr -d '\n'
echo
echo "=====HDR10P"
N=0; T=0
if grep -q smpte2084 /tmp/p.json; then
  for SS in $P; do
    c=$(timeout 60 ffprobe -v error -read_intervals "${SS}%+#8" -select_streams v:0 -show_frames -show_entries frame=side_data_list -of compact "$F" 2>/dev/null | grep -c "2094-40")
    N=$((N+${c:-0})); T=$((T+8))
  done
fi
echo "HDR10P $N $T"
# coherence-20261225 : TOUTES les pistes vidéo. Un Dolby Vision rangé dans une 2e piste n'est pas lu par la box (une seule piste vidéo : HDR10)
V0=$(ffprobe -v error -select_streams v:0 -show_entries stream=index -of csv=p=0 "$F" | head -1)
for I in $(ffprobe -v error -select_streams v -show_entries stream=index,codec_name -of csv=p=0 "$F" | sed -n 's/^\([0-9]*\),hevc$/\1/p'); do
  [ "$I" = "$V0" ] && continue
  echo "=====PISTE $I"
  rm -f /tmp/s.hevc /tmp/r2.bin
  timeout 90 ffmpeg -v quiet -ss "${P%% *}" -i "$F" -map 0:$I -c copy -bsf:v hevc_mp4toannexb -frames:v 24 -f hevc /tmp/s.hevc
  dovi_tool extract-rpu /tmp/s.hevc -o /tmp/r2.bin >/dev/null 2>&1 && dovi_tool info -s -i /tmp/r2.bin 2>&1 | grep -m1 Profile
  rm -f /tmp/s.hevc /tmp/r2.bin
done
echo "=====RPU"
grep -q dv_profile /tmp/p.json || exit 0
echo "POSITIONS $P"
rm -f /tmp/rpu.bin
# 48 images par position (≈ 2 s), au débit d'une lecture normale (-readrate 1)
for SS in $P; do
  timeout 90 ffmpeg -v error -readrate 1 -ss $SS -i "$F" -map 0:v:0 -c:v copy -bsf:v hevc_mp4toannexb -frames:v 48 -f hevc - 2>/dev/null
done | dovi_tool extract-rpu -i - -o /tmp/rpu.bin >/dev/null 2>&1
[ -s /tmp/rpu.bin ] || { echo "SANS RPU"; exit 0; }
dovi_tool info -i /tmp/rpu.bin --summary 2>&1 | head -30
echo "=====NIVEAUX"
dovi_tool export -i /tmp/rpu.bin -d all=/tmp/all.json >/dev/null 2>&1 && python3 -I -c "$2" /tmp/all.json
'''

# A-8 : hybrides. Lecture ENTIÈRE du flux vidéo (fichiers locaux seulement, de nuit, un à la fois) : images couvertes par le RPU, cadre L5
# comparé au cadre mesuré (cropdetect sur 3 × 24 images décodées).
SCRIPT_HYBRIDE = r'''
F="$1"
timeout 3000 ffmpeg -v error -i "$F" -map 0:v:0 -c:v copy -bsf:v hevc_mp4toannexb -f hevc - 2>/dev/null | dovi_tool extract-rpu -i - -o /tmp/rpu.bin >/dev/null 2>&1
[ -s /tmp/rpu.bin ] || { echo "SANS RPU"; exit 0; }
dovi_tool info -i /tmp/rpu.bin --summary 2>&1 | head -30
echo "=====CADRE"
D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$F" | cut -d. -f1); D=${D:-0}
ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 "$F"
for SS in $((D/5)) $((D/2)) $((D*4/5)); do
  timeout 300 ffmpeg -v info -ss $SS -i "$F" -map 0:v:0 -frames:v 24 -vf cropdetect=limit=24:round=2:reset=0 -f null - 2>&1 | grep -o 'crop=[0-9:]*' | tail -1
done
'''


def image_sonde():
    """media-dovi:2 (avec MediaInfo, A-15) si elle existe, sinon l'image de sonde commune (sans MediaInfo)."""
    try:
        if subprocess.run(['docker', 'image', 'inspect', IMAGE_MI], capture_output=True, timeout=30).returncode == 0:
            return IMAGE_MI
    except (OSError, subprocess.SubprocessError):
        pass
    return Q.IMAGE_SONDE


def docker_sonde(chemin, delai=600, script=None, tmpfs='96m', memoire='768m'):
    cmd = ['docker', 'run', '--rm', '--network', 'none', '--user', f'{Q.PUID}:{Q.PGID}', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
           '--read-only', '--tmpfs', f'/tmp:size={tmpfs}', '--memory', memoire, '--cpus', '1', '--cpu-shares', '64', '--blkio-weight', '10',
           '-v', f'{Q.DOVI_TOOL}:/usr/local/bin/dovi_tool:ro',
           '-v', '/srv/media/library:/data/library:ro,rslave', '-v', '/srv/media/debrid:/mnt/debrid:ro,rslave',
           '-v', '/srv/media/trident/Films:/data/trident/films:ro', '-v', '/srv/media/trident/Séries:/data/trident/series:ro',
           '--entrypoint', 'sh', image_sonde(), '-c', script or SCRIPT, 'sh', chemin, AGREGE]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=delai)


def nits_liste(ligne):
    return [int(float(x)) for x in re.findall(r'([0-9]+(?:\.[0-9]+)?)\s*nits', ligne)]


def _nombre(v):
    try:
        return float(re.sub(r'[^0-9.]', '', str(v).split('/')[0])) if v not in (None, '') else None
    except ValueError:
        return None


def analyser_fiche(ffjson, mi, hdr10p, nom=''):
    """Fiche image, son et sous-titres (A-2, A-14, A-15) d'après ffprobe (en-tête), MediaInfo (en-tête) et le compte HDR10+. Pure."""
    flux = ((ffjson or {}).get('streams') or [{}])[0]
    pistes = ((mi or {}).get('media') or {}).get('track') or []
    v = next((t for t in pistes if t.get('@type') == 'Video'), {})
    l, h = int(flux.get('width') or 0), int(flux.get('height') or 0)
    ct = flux.get('color_transfer') or ''
    f = {'res': 2160 if (l >= 3000 or h >= 2000) else 1080 if (l >= 1700 or h >= 1000) else 720 if (l >= 1100 or h >= 700) else 480,
         'codec': flux.get('codec_name'), 'pix_fmt': flux.get('pix_fmt'),
         'bits': int(_nombre(v.get('BitDepth')) or 0) or (10 if '10' in (flux.get('pix_fmt') or '') else (12 if '12' in (flux.get('pix_fmt') or '') else 8 if flux.get('pix_fmt') else None)),
         'primaires': v.get('colour_primaries') or {'bt2020': 'BT.2020', 'bt709': 'BT.709'}.get(flux.get('color_primaries'), flux.get('color_primaries')),
         'transfert': 'PQ' if ct == 'smpte2084' else ('HLG' if ct == 'arib-std-b67' else 'SDR'),
         'hdr_format': v.get('HDR_Format'), 'master_max': None, 'master_min': None,
         'maxcll': int(_nombre(v.get('MaxCLL')) or 0) or None, 'maxfall': int(_nombre(v.get('MaxFALL')) or 0) or None,
         'hdr10plus': None, 'hdr10plus_images': None, 'debit_video': None, 'encodeur': None, 'encodeur_detail': None,
         'images_video': int(_nombre(v.get('FrameCount')) or 0) or None, 'audio': [], 'sous_titres': [], 'mediainfo': bool(pistes)}
    lum = re.search(r'min:\s*([0-9.]+).*max:\s*([0-9.]+)', v.get('MasteringDisplay_Luminance') or '')
    if lum:
        f['master_min'], f['master_max'] = float(lum.group(1)), int(float(lum.group(2)))
    m10 = re.search(r'HDR10P (\d+) (\d+)', hdr10p or '')
    if m10 and int(m10.group(2)):
        f['hdr10plus_images'] = f'{m10.group(1)}/{m10.group(2)}'
        f['hdr10plus'] = int(m10.group(1)) > 0
    if 'SMPTE ST 2094 App 4' in (v.get('HDR_Format') or ''):
        f['hdr10plus'] = True
    tags = {k.upper(): x for k, x in (flux.get('tags') or {}).items()}
    deb = _nombre(v.get('BitRate')) or _nombre(flux.get('bit_rate')) or _nombre(tags.get('BPS') or tags.get('BPS-ENG'))
    f['debit_video'] = round(deb / 1e6, 1) if deb else None
    enc = v.get('Encoded_Library_Name') or ''
    det = v.get('Encoded_Library') or ''
    if not enc:
        x = re.search(r'\b(x26[45]|ateme|ATEME|NVENC|SVT|Main Concept|MainConcept|Sony|Ateme)\b', det)
        enc = x.group(1) if x else ''
    f['encodeur'] = enc or None
    f['encodeur_detail'] = det[:80] or None
    for t in pistes:
        if t.get('@type') == 'Audio':
            fmt, com, add = t.get('Format') or '', t.get('Format_Commercial_IfAny') or '', t.get('Format_AdditionalFeatures') or ''
            objets = 'Atmos' in com or 'JOC' in add or 'DTS:X' in com or re.search(r'\bX\b', add) is not None
            sans_perte = fmt in ('MLP FBA', 'TrueHD', 'FLAC', 'PCM', 'ALAC') or 'XLL' in add or 'Master Audio' in com
            f['audio'].append({'format': com or fmt, 'canaux': int(_nombre(t.get('Channels')) or 0) or None, 'langue': Q.norm_langue(t.get('Language')),
                               'objets': bool(objets), 'sans_perte': bool(sans_perte), 'titre': (t.get('Title') or '')[:40],
                               'defaut': t.get('Default') == 'Yes'})
        elif t.get('@type') == 'Text':
            fmt = t.get('Format') or ''
            f['sous_titres'].append({'format': {'PGS': 'PGS (image)', 'VobSub': 'VobSub (image)', 'UTF-8': 'SRT (texte)', 'ASS': 'ASS (texte)',
                                                'SSA': 'SSA (texte)'}.get(fmt, fmt), 'image': fmt in ('PGS', 'VobSub', 'DVB Subtitle'),
                                     'langue': Q.norm_langue(t.get('Language')), 'force': t.get('Forced') == 'Yes', 'defaut': t.get('Default') == 'Yes',
                                     'titre': (t.get('Title') or '')[:40]})
    f['son_vo'] = son_vo_fiche(f['audio'])
    return f


def son_vo_fiche(audio):
    """coherence-20261225 : le son à NOMMER est celui de la VO (langue non française la plus présente), pas la première piste. Pure.
    -> {'langue', 'libelle'} de la meilleure piste de cette langue, ou None."""
    a = [x for x in audio or [] if 'comment' not in (x.get('titre') or '').lower()]
    if not a:
        return None
    langs = [x.get('langue') or 'und' for x in a]
    autres = [l for l in langs if l not in ('fre', 'und')]
    vo = max(sorted(set(autres)), key=autres.count) if autres else langs[0]
    cands = [x for x in a if (x.get('langue') or 'und') == vo]
    b = max(cands, key=lambda x: (bool(x.get('objets')) * 2 + bool(x.get('sans_perte')), x.get('canaux') or 0))
    can = {8: '7.1', 6: '5.1', 2: '2.0', 1: '1.0'}.get(b.get('canaux'), str(b.get('canaux') or '?'))
    return {'langue': vo, 'libelle': '%s %s' % (b.get('format') or '?', can)}


SEUIL_REMUX_MBITS = {2160: 30.0, 1080: 15.0}   # en dessous, un « remux » est suspect (les remux UHD tournent à 40-80 Mb/s)


def signalements(f, m, nom=''):
    """A-3, A-7, A-10 : liste de {code, texte, gravite} ; affichage seulement (aucune règle de choix n'en dépend)."""
    out = []
    def s(code, texte, gravite='a-regarder'):
        out.append({'code': code, 'texte': texte, 'gravite': gravite})
    if not f:
        return out
    if f['transfert'] in ('PQ', 'HLG') and f.get('bits') == 8:
        s('hdr-8-bits', 'HDR annoncé mais image en 8 bits')
    if f['transfert'] in ('PQ', 'HLG') and (f.get('primaires') or '').upper().replace('.', '') == 'BT709':
        s('hdr-rec709', 'HDR annoncé mais couleurs Rec.709')
    if f['transfert'] == 'SDR' and f['res'] == 2160 and 'BT.2020' in (f.get('primaires') or '') and m.get('profil') in (None, 'aucun'):
        s('sdr-rec2020', 'image 4K SDR marquée Rec.2020')
    if f['transfert'] == 'PQ' and not f.get('maxcll') and f.get('mediainfo'):
        s('maxcll-absent', 'MaxCLL absent (HDR10 statique incomplet)', 'info')
    if f['transfert'] == 'HLG':
        s('hlg', 'image HLG (diffusion TV)', 'info')
    mm = m.get('mastering_max'); fm = f.get('master_max')
    if m.get('mastering_incoherent'):            # dans le RPU lui-même : master (L0) contre L6 (cas « fichier D » de la fiche 01)
        s('master-incoherent', f"métadonnées Dolby Vision incohérentes : master {mm} nits contre {m.get('l6_max')} nits (L6)")
    elif mm and fm and abs(mm - fm) > 50:        # HDR10 statique contre RPU : courant (base HDR10 déclarée 1 000, master Dolby 4 000), sans effet en Dolby Vision
        s('master-hdr10-dv', f"master {fm} nits en HDR10 contre {mm} nits dans les métadonnées Dolby Vision", 'info')
    if re.search(r'\bremux\b', nom or '', re.I):
        enc = (f.get('encodeur') or '').lower()
        seuil = SEUIL_REMUX_MBITS.get(f['res'])
        if enc in ('x264', 'x265'):
            s('faux-remux', f'« Remux » annoncé, vidéo réencodée ({enc})')
        elif seuil and f.get('debit_video') and f['debit_video'] < seuil:
            s('faux-remux', f"« Remux » annoncé, débit vidéo bas ({f['debit_video']} Mb/s)")
    if f.get('dv_piste_separee') and m.get('profil') in (None, 'aucun'):
        s('dv-piste-separee', 'Dolby Vision dans une piste séparée (profil %s), lu comme HDR10 par la box' % f['dv_piste_separee'])
    if m.get('profil') == '7' and not m.get('couche'):
        s('p7-sans-couche', 'profil 7 : couche d\'amélioration ' + ('absente ou illisible' if m.get('erreur') else 'non identifiée (ni FEL ni MEL)'))
    return out


def analyser_sortie(sortie, nom=''):
    """Sortie brute du conteneur -> mesure (dict). Pure : testée hors ligne. Fichier sans Dolby Vision : fiche image seule (profil 'aucun')."""
    m = {'erreur': None, 'profil': None, 'couche': None, 'cm': None, 'niveaux': [], 'l2_nits': [], 'l8_nits': [], 'l11': None,
         'l6': None, 'images': 0, 'images_cm40': 0, 'cm40_partiel': False, 'mastering_max': None, 'mastering_min': None, 'plans': None,
         'positions': [], 'l254': [], 'dv_cm': None, 'dv_l8': 0, 'trims_l2': '', 'trims_l8': '', 'l6_max': None, 'mastering_incoherent': False,
         'image': None, 'signalements': []}
    s = sortie or ''
    if s.startswith('ERREUR') or '=====RPU' not in s:
        m['erreur'] = (s.strip()[:200] or 'sortie vide'); return m
    avant, _, reste = s.partition('=====RPU')
    entete, _, apres = avant.partition('=====MEDIAINFO')
    mi_txt, _, hp = apres.partition('=====HDR10P')
    hp, _, autres = hp.partition('=====PISTE ')
    m['dv_separe'] = Q.dv_piste_separee('=====PISTE ' + autres) if autres else None     # coherence-20261225
    try:
        ffj = json.loads(entete)
        flux = (ffj.get('streams') or [{}])[0]
    except ValueError:
        m['erreur'] = 'ffprobe illisible'; return m
    try:
        mi = json.loads(mi_txt.strip()) if mi_txt.strip() else {}
    except ValueError:
        mi = {}
    m['image'] = analyser_fiche(ffj, mi, hp, nom)
    m['image']['dv_piste_separee'] = m['dv_separe']
    dv = [x for x in (flux.get('side_data_list') or []) if 'dv_profile' in x]
    if not dv:
        m['profil'] = 'aucun'
        m['signalements'] = signalements(m['image'], m, nom)
        return m
    p, compat = int(dv[0].get('dv_profile')), dv[0].get('dv_bl_signal_compatibility_id')
    m['profil'] = f'8.{compat}' if p == 8 and compat in (1, 2, 4) else str(p)
    resume, _, niv = reste.partition('=====NIVEAUX')
    pos = re.search(r'POSITIONS ([0-9 ]+)', resume)
    m['positions'] = [int(x) for x in pos.group(1).split()] if pos else []
    if 'SANS RPU' in resume and 'DM version' not in resume:
        m['erreur'] = 'RPU introuvable dans les images lues'
        m['signalements'] = signalements(m['image'], m, nom)
        return m
    for ligne in resume.splitlines():
        t = ligne.strip()
        if t.startswith('Profile'):
            c = re.search(r'\((FEL|MEL)\)', t)
            m['couche'] = c.group(1) if c else None
        elif t.startswith('DM version'):
            if '1 + 2' in t or ('2.9' in t and '4.0' in t):
                m['cm'], m['cm40_partiel'] = '4.0', True
            elif '4.0' in t:
                m['cm'] = '4.0'
            elif '2.9' in t:
                m['cm'] = '2.9'
        elif t.startswith('L2 trims'):
            m['l2_nits'] = nits_liste(t)
        elif t.startswith('RPU mastering display'):
            v = re.search(r'([0-9.]+)\s*/\s*([0-9.]+)\s*nits', t)
            if v:
                m['mastering_min'], m['mastering_max'] = float(v.group(1)), int(float(v.group(2)))
        elif t.startswith('Scene/shot count'):
            v = re.search(r'([0-9]+)', t)
            m['plans'] = int(v.group(1)) if v else None
        elif t.startswith('L8 trims'):
            m['l8_nits'] = nits_liste(t)
    try:
        a = json.loads(niv.strip().splitlines()[-1]) if niv.strip() else {}
    except (ValueError, IndexError):
        a = {}
    if a:
        m['niveaux'] = a.get('niveaux') or []
        m['images'], m['images_cm40'] = a.get('images', 0), a.get('images_cm40', 0)
        m['l11'] = {0: 'défaut', 1: 'cinéma', 2: 'jeu', 3: 'sport', 4: 'vidéo amateur'}.get((a.get('l11') or [None])[0])
        if a.get('l6'):
            m['l6'] = {'mastering_max': a['l6'][0], 'mastering_min': a['l6'][1], 'maxcll': a['l6'][2], 'maxfall': a['l6'][3]}
        m['l254'] = [' '.join(str(y) for y in x) for x in (a.get('l254') or [])]
        if m['cm'] is None:
            m['cm'] = '4.0' if 'L254' in m['niveaux'] else ('2.9' if m['niveaux'] else None)
        if m['cm'] == '4.0' and 0 < m['images_cm40'] < m['images']:
            m['cm40_partiel'] = True
        m['dv_l8'] = len(a.get('l8_index') or []) or len(m['l8_nits'])
    if 'L1' not in m['niveaux'] and m['niveaux']:
        pass                                        # L1 absent du bloc : RPU sans analyse par plan (rare, gardé tel quel)
    if m['cm'] is None:
        m['erreur'] = 'version de CM non lue'
    # champs du chapitre 01 du dossier home cinéma (§ « À intégrer dans la pile »)
    m['dv_cm'] = ('mixte' if m['cm40_partiel'] else m['cm']) if m['cm'] else None
    if not m['dv_l8']:
        m['dv_l8'] = len(m['l8_nits'])
    m['trims_l2'] = ','.join(str(x) for x in m['l2_nits']); m['trims_l8'] = ','.join(str(x) for x in m['l8_nits'])
    m['l6_max'] = (m.get('l6') or {}).get('mastering_max')
    m['mastering_incoherent'] = bool(m['l6_max'] and m['mastering_max'] and abs(m['l6_max'] - m['mastering_max']) > 50)
    m['signalements'] = signalements(m['image'], m, nom)
    return m


def type_cm(m):
    """'4.0-fin' (CM 4.0 avec trims L8), '4.0-sans-l8' (structure 4.0, aucun trim par écran), '2.9', None."""
    if m.get('cm') == '4.0':
        return '4.0-fin' if ('L8' in (m.get('niveaux') or []) or m.get('l8_nits')) else '4.0-sans-l8'
    return m.get('cm')


def phrase(m):
    """Une phrase simple pour la page (ex. « Dolby Vision, réglages fins (CM 4.0) »)."""
    if m.get('profil') == 'aucun':
        f = m.get('image') or {}
        if f.get('transfert') == 'PQ':
            b = 'HDR10+' if f.get('hdr10plus') else 'HDR10'
            return f"{b}, master {f['master_max']} nits" if f.get('master_max') else b
        return 'HLG' if f.get('transfert') == 'HLG' else ('SDR' if f else 'Pas de Dolby Vision dans le fichier')
    if m.get('erreur') and not m.get('cm'):
        return 'Dolby Vision (détail des réglages non lu)'
    p, c = m.get('profil'), m.get('couche')
    base = {'5': 'Dolby Vision (version streaming)', '8.4': 'Dolby Vision (HLG)'}.get(p, 'Dolby Vision')
    if p == '7':
        base = 'Dolby Vision du disque, couche complète (FEL)' if c == 'FEL' else 'Dolby Vision du disque'
    t = type_cm(m)
    suite = {'4.0-fin': 'réglages fins (CM 4.0)', '4.0-sans-l8': 'métadonnées CM 4.0 sans réglage fin', '2.9': 'réglages standard (CM 2.9)'}.get(t)
    if t == '2.9' and not m.get('l2_nits') and 'L2' not in (m.get('niveaux') or []):
        suite = 'analyse seule, sans réglage de l étalonneur (CM 2.9)'.replace('l étalonneur', "l'étalonneur")
    return f'{base}, {suite}' if suite else base


def court(m):
    """Étiquette courte (A-11) : « DV P7 FEL · CM 2.9 · master 4000 nits », « HDR10+ · master 1000 nits »."""
    if m.get('profil') == 'aucun':
        f = m.get('image') or {}
        b = {'PQ': 'HDR10+' if f.get('hdr10plus') else 'HDR10', 'HLG': 'HLG'}.get(f.get('transfert'), 'SDR')
        return b + (f" · master {f['master_max']} nits" if f.get('master_max') else '')
    p = m.get('profil') or '?'
    lp = {'7': 'P7 ' + (m.get('couche') or ''), '5': 'P5'}.get(p, 'P' + p).strip()
    t = f"DV {lp} · CM {m['cm']}" if m.get('cm') else f'DV {lp}'
    return t + (f" · master {m['mastering_max']} nits" if m.get('mastering_max') else '')


# ------------------------------------------------------------------------------------------------ P-3 (chaine-image-20261225) : ce que ta chaîne en fait
CM_APPEND_DIT = {'Off': 'coupé', 'On': 'actif', 'Auto': 'en automatique', 'Auto 2': 'en automatique (Auto 2)'}


def chaine(m, img):
    """Ce que la chaîne de lecture (profil P-2, clé « image » de config/home-cinema/chaine-decodage.json) fait de CE fichier, en mots simples.
    -> {'phrase', 'elements', 'fel', 'releve_du', 'build'} ou None (profil absent). Affichage seulement : rien n'est décidé d'après lui."""
    if not img:
        return None
    build = img.get('build') or 'la box'
    tvled = img.get('mode_dv') == 'TV-led'
    els, fel = [], None
    p, f = m.get('profil'), (m.get('image') or {})
    if p and p != 'aucun':
        if p == '7' and m.get('couche') == 'FEL':
            ft = img.get('fel_traitee')
            fel = {True: 'lue', False: 'non_lue'}.get(ft, 'a_verifier')
            els.append({'lue': f'couche complète (FEL) lue par la box ({build})',
                        'non_lue': f'couche complète (FEL) ignorée par la box ({build}) : seule l\'image de base est affichée',
                        'a_verifier': f'couche complète (FEL) : la box ({build}) sait la lire, pas encore vérifié à l\'écran'}[fel])
        elif p == '7':
            els.append('couche MEL : complément minime, sans différence visible')
        if m.get('cm'):
            ajout = img.get('cmv40_append') or 'Off'
            if m['cm'] == '2.9':
                els.append('réglages Content Mapping v2.9 du fichier transmis tels quels (ajout CM v4.0 %s)' % CM_APPEND_DIT.get(ajout, ajout)
                           if ajout == 'Off' else 'réglages Content Mapping v2.9 du fichier, complétés par la box en v4.0 (ajout CM v4.0 %s)' % CM_APPEND_DIT.get(ajout, ajout))
            else:
                els.append('réglages Content Mapping v4.0 du fichier transmis tels quels')
        els.append('la TV calcule l\'image pour son écran (mode TV-led)' if tvled else f"rendu Dolby Vision fait par la box ({img.get('mode_dv') or '?'})")
    elif f.get('transfert') == 'PQ' and f.get('hdr10plus'):
        els.append('HDR10+ converti en Dolby Vision par la box' if img.get('hdr10plus_convert') is True else
                   'HDR10+ : la TV (sans HDR10+) l\'affiche en HDR10 ; la conversion en Dolby Vision de la box est coupée')
    elif f.get('transfert') == 'PQ':
        els.append('HDR10 envoyé tel quel, affiché en HDR10 par la TV' if img.get('vs10') == 'Off' else 'HDR10 converti en Dolby Vision par la box (VS10)')
    elif f.get('transfert') == 'HLG':
        els.append('HLG envoyé tel quel, affiché en HLG par la TV' if img.get('vs10') == 'Off' else 'HLG converti en Dolby Vision par la box (VS10)')
    elif f:
        els.append('SDR envoyé tel quel' if img.get('vs10') == 'Off' else 'SDR converti par la box (VS10)')
    else:
        return None
    d = img.get('releve_du') or ''
    ddmm = '%s/%s' % (d[8:10], d[5:7]) if len(d) >= 10 else '?'
    ph = 'Ta chaîne : ' + ' ; '.join(els) + ' (réglages de la box relevés le %s).' % ddmm
    return {'phrase': ph, 'elements': els, 'fel': fel, 'releve_du': d or None, 'build': img.get('build')}


# ------------------------------------------------------------------------------------------------ A-9 : son appauvri (table des pistes, lecture seule)
PISTES = PILE + '/config/demandes/data/pistes-audio.json'
SANS_PERTE = {'truehd', 'dtshd_ma', 'flac', 'pcm', 'alac'}


def famille_codec(libelle):
    t = (libelle or '').lower()
    if 'truehd' in t or 'mlp' in t: return 'truehd'
    if 'dts-hd ma' in t or 'dts:x' in t or 'dtshd_ma' in t: return 'dtshd_ma'
    if 'flac' in t: return 'flac'
    if 'pcm' in t: return 'pcm'
    if 'alac' in t: return 'alac'
    return t or None


def son_appauvri(v):
    """Entrée de la table des pistes -> liste de {profil, servie, meilleure} quand la piste servie est avec perte alors qu'une piste
    sans perte existe dans une autre langue acceptée. Pure."""
    out = []
    for cle, profil, langues in (('attendue', 'adultes', 'langues_voulues'), ('attendue_enfants', 'enfants', 'langues_enfants')):
        a = v.get(cle) or {}
        fam = (a.get('famille') or famille_codec(a.get('codec')) or '').lower()
        if not a or fam in SANS_PERTE:
            continue
        voulues = set(v.get(langues) or v.get('langues_voulues') or [])
        mieux = [p for p in (v.get('pistes') or []) if len(p) >= 3 and p[1] in voulues and p[1] != a.get('langue') and famille_codec(p[2]) in SANS_PERTE]
        if mieux:
            out.append({'profil': profil, 'servie': f"{a.get('langue')} {a.get('codec')}", 'meilleure': f'{mieux[0][1]} {mieux[0][2]}'})
    return out


def entree_pistes(chemin, table=None):
    """Entrée de la table des pistes pour un chemin Radarr/Sonarr (rapprochement par dossier + nom de fichier)."""
    if table is None:
        try:
            table = json.load(open(PISTES))
        except (OSError, ValueError):
            return None
    queue = '/'.join(chemin.split('/')[-2:])
    for k, v in table.items():
        if k.endswith('/' + queue):
            return v
    return None


# ------------------------------------------------------------------------------------------------ gardes
DISQUES_ETAT = '/var/lib/media-disques'
POINTS = {'trident': ('/srv/media/trident', '/srv/media/trident/Films'), 'pool': ('/srv/media/library', '/srv/media/library')}


def garde_disques_legere():
    """Sous systemd : la garde complète (disques-veille --garde, hors bac à sable « + ») passe en ExecCondition au démarrage ; dans le bac à
    sable (PrivateDevices) elle verrait le disque « absent ». Entre deux titres : quarantaine, incident, montage et témoin lisible."""
    try:
        etat = json.load(open(DISQUES_ETAT + '/etat.json'))
    except (OSError, ValueError):
        etat = {}
    for d, (point, temoin) in POINTS.items():
        if os.path.exists(f'{DISQUES_ETAT}/quarantaine-{d}'):
            return f'garde des disques ({d}) : quarantaine'
        if (etat.get(d) or {}).get('etat') == 'incident':
            return f'garde des disques ({d}) : incident en cours'
        try:
            if not os.path.ismount(point) or not os.listdir(temoin):
                return f'garde des disques ({d}) : non monté ou vide'
        except OSError as e:
            return f'garde des disques ({d}) : illisible ({type(e).__name__})'
    return None


def garde_disques():
    if os.environ.get('INVOCATION_ID'):
        return garde_disques_legere()
    for d in ('trident', 'pool'):
        r = subprocess.run([sys.executable, '-I', PILE + '/scripts/disques-veille.py', '--garde', d], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            return f'garde des disques ({d}) : ' + (r.stdout.strip().replace('<5>', '')[:160] or 'refusée')
    return None


def octets_sortants(pid):
    tot = 0
    with open(f'/proc/{pid}/net/dev') as f:
        for ligne in f.readlines()[2:]:
            nom, _, v = ligne.partition(':')
            if nom.strip() != 'lo':
                tot += int(v.split()[8])
    return tot


def lecture_en_cours(conteneurs=CONTENEURS_LECTURE, intervalle=4.0, lire=octets_sortants, pid_de=None):
    """Raison (texte) si un des conteneurs de lecture envoie plus de SEUIL_LECTURE_OCTETS_S, sinon None. Conteneur absent : ignoré."""
    pid_de = pid_de or (lambda c: subprocess.run(['docker', 'inspect', '-f', '{{.State.Pid}}', c], capture_output=True, text=True, timeout=20).stdout.strip())
    pids = {}
    for c in conteneurs:
        try:
            p = int(pid_de(c) or 0)
            if p > 0:
                pids[c] = (p, lire(p))
        except (ValueError, OSError, subprocess.SubprocessError):
            continue
    if not pids:
        return None
    time.sleep(intervalle)
    for c, (p, avant) in pids.items():
        try:
            debit = (lire(p) - avant) / intervalle
        except OSError:
            continue
        if debit > SEUIL_LECTURE_OCTETS_S:
            return f'lecture en cours ({c} : {debit / 1e6:.1f} Mo/s)'
    return None


def deplacement_actif():
    """(actif, noms des dossiers de séries concernés)."""
    try:
        e = json.load(open(DEPLACEMENT))
    except (OSError, ValueError):
        return False, set()
    noms = set((e.get('series') or {}).keys())
    fini = all(v.get('etape') == 'fait' for v in (e.get('series') or {}).values())
    actif = subprocess.run(['systemctl', 'is-active', '--quiet', 'deplacement-wd-20261224'], timeout=20).returncode == 0
    return (actif or not fini), noms


def transfert_en_cours(unites=UNITES_TRANSFERT, actif=None):
    actif = actif or (lambda u: subprocess.run(['systemctl', 'is-active', '--quiet', u], timeout=20).returncode == 0)
    for u in unites:
        if actif(u):
            return f'transfert ou lecture de fond en cours ({u})'
    return None


def gardes(lire_lecture=True):
    for f in (garde_disques, transfert_en_cours) + ((lecture_en_cours,) if lire_lecture else ()):
        r = f()
        if r:
            return r
    return None


def serie_exclue(chemin, noms_deplacement):
    """True si le chemin appartient à une série du déplacement (dossier Trident ou copie du pool)."""
    if '/trident-series/' in chemin:
        return True
    m = re.match(r'/data/trident/series/([^/]+)', chemin)
    return bool(m and m.group(1) in noms_deplacement)


# ------------------------------------------------------------------------------------------------ candidats
def est_dv(f):
    dr = (f.get('mediaInfo') or {}).get('videoDynamicRangeType') or ''
    return 'DV' in dr or Q.dv_annonce(f.get('sceneName') or '') not in ('aucun',)


def categorie(f):
    """'dv', 'hdr' (HDR10, HDR10+, HLG), '4k' (4K SDR) ou None (pas de fiche image : 1080p SDR et moins)."""
    if est_dv(f):
        return 'dv'
    mi = f.get('mediaInfo') or {}
    if mi.get('videoDynamicRangeType') or mi.get('videoDynamicRange') == 'HDR':
        return 'hdr'
    return '4k' if str(mi.get('resolution') or '').split('x')[0] in ('3840', '4096') else None


def provenance(chemin):
    hote = chemin.replace('/data/trident/films', '/srv/media/trident/Films').replace('/data/trident/series', '/srv/media/trident/Séries') \
                 .replace('/data/library', '/srv/media/library')
    try:
        if os.path.islink(hote) and os.readlink(hote).startswith('/mnt/debrid'):
            return 'débrideur'
    except OSError:
        pass
    if chemin.startswith('/data/trident/'):
        return 'Trident'
    return 'pool'


def candidats():
    """Liste de dicts : cle, service, chemin, titre, ids (pour la page)."""
    out = []
    R, S = Q.Arr('radarr'), Q.Arr('sonarr')
    for m in R('GET', '/movie'):
        f = m.get('movieFile')
        if not (m.get('hasFile') and f and categorie(f)):
            continue
        out.append({'cle': f"radarr:{f['id']}:{f['size']}", 'service': 'radarr', 'categorie': categorie(f), 'chemin': f['path'], 'titre': m.get('title'), 'annee': m.get('year'),
                    'radarr_id': m['id'], 'tmdb_id': m.get('tmdbId'), 'fichier_id': f['id'], 'nom_origine': f.get('sceneName') or '',
                    'provenance': provenance(f['path'])})
    for s in S('GET', '/series'):
        try:
            efs = S('GET', f"/episodefile?seriesId={s['id']}")
        except Exception:
            continue
        for e in efs:
            if not categorie(e):
                continue
            out.append({'cle': f"sonarr:{e['id']}:{e['size']}", 'service': 'sonarr', 'categorie': categorie(e), 'chemin': e['path'], 'titre': s.get('title'), 'annee': s.get('year'),
                        'sonarr_serie_id': s['id'], 'tvdb_id': s.get('tvdbId'), 'tmdb_id': s.get('tmdbId'), 'saison': e.get('seasonNumber'),
                        'fichier_id': e['id'], 'nom_origine': e.get('sceneName') or '', 'provenance': provenance(e['path']),
                        'relatif': e.get('relativePath') or ''})
    return out


def episodes_de(fichier_id):
    try:
        return sorted(x['episodeNumber'] for x in Q.Arr('sonarr')('GET', f'/episode?episodeFileId={int(fichier_id)}'))
    except Exception:
        return []


def choisir(cands, mode, n, inv, noms_dep, exclure_dep):
    cands = [c for c in cands if not (exclure_dep and serie_exclue(c['chemin'], noms_dep))]
    if mode == 'echantillon':
        cands = [c for c in cands if c.get('categorie', 'dv') == 'dv']
        rnd = random.Random(GRAINE)
        films_t = [c for c in cands if c['service'] == 'radarr' and c['provenance'] != 'débrideur']
        films_d = [c for c in cands if c['service'] == 'radarr' and c['provenance'] == 'débrideur']
        eps = [c for c in cands if c['service'] == 'sonarr']
        for l in (films_t, films_d, eps):
            rnd.shuffle(l)
        par_serie, ep_choisis = {}, []
        for c in eps:                                   # au plus 2 épisodes par série
            if par_serie.get(c['titre'], 0) < 2:
                par_serie[c['titre']] = par_serie.get(c['titre'], 0) + 1; ep_choisis.append(c)
        choix = films_t[:12] + films_d[:8] + ep_choisis[:10]
        reste = [c for c in films_t[12:] + films_d[8:] + ep_choisis[10:]]
        choix += reste[:max(0, 30 - len(choix))]
        return choix[:n or 30]
    deja = (inv.get('titres') or {})
    semaine = (datetime.datetime.now() - datetime.timedelta(days=7)).strftime('%Y-%m-%d')
    def a_refaire(e):
        if 'image' not in e:                        # mesure du premier échantillon (sans fiche image) : refaite une fois
            return True
        rate = e.get('erreur') and not e.get('cm') and e.get('profil') != 'aucun'
        return bool(rate and e.get('date', '') < semaine)
    a_faire = [c for c in cands if c['cle'] not in deja or a_refaire(deja[c['cle']])]
    rang = {'dv': 0, 'hdr': 1, '4k': 2}
    a_faire.sort(key=lambda c: (rang.get(c.get('categorie', 'dv'), 3), c['service'] != 'radarr', c['titre'] or '', c.get('saison') or 0, c['chemin']))
    return a_faire[:n]


# ------------------------------------------------------------------------------------------------ inventaire
def lire_inventaire(chemin=None):
    for c in ([chemin] if chemin else [FICHE, INVENTAIRE]):
        try:
            return json.load(open(c))
        except (OSError, ValueError):
            continue
    return {'version': 1, 'marqueur': MARQUEUR, 'titres': {}}


def resume(titres):
    r = {'mesures': 0, 'cm40_fin': 0, 'cm40_sans_l8': 0, 'cm29': 0, 'non_lus': 0, 'profils': {}, 'niveaux': {}, 'cm40_partiel': 0}
    for t in titres.values():
        if t.get('profil') == 'aucun':
            continue
        if not t.get('cm'):
            r['non_lus'] += 1; continue
        r['mesures'] += 1
        k = {'4.0-fin': 'cm40_fin', '4.0-sans-l8': 'cm40_sans_l8', '2.9': 'cm29'}[type_cm(t)]
        r[k] += 1
        r['cm40_partiel'] += bool(t.get('cm40_partiel'))
        p = 'P7 ' + (t.get('couche') or '?') if t.get('profil') == '7' else 'P' + str(t.get('profil'))
        r['profils'][p] = r['profils'].get(p, 0) + 1
        for n in t.get('niveaux') or []:
            r['niveaux'][n] = r['niveaux'].get(n, 0) + 1
    return r


def chiffres(titres):
    """A-4 : chiffres de la médiathèque (films et épisodes lus), pour l'inventaire et la page."""
    lus = [t for t in titres.values() if t.get('image')]
    masters, cll, h10p, sig = {}, [], 0, {}
    for t in lus:
        f = t['image']
        mm = t.get('mastering_max') or f.get('master_max')
        if mm:
            k = '4000' if mm >= 3000 else ('2000' if mm >= 1500 else ('1000' if mm >= 800 else 'autre'))
            masters[k] = masters.get(k, 0) + 1
        if f.get('maxcll'):
            cll.append(f['maxcll'])
        h10p += bool(f.get('hdr10plus'))
        for x in t.get('signalements') or []:
            sig[x['code']] = sig.get(x['code'], 0) + 1
    cll.sort()
    dv = resume(titres)
    return {'fichiers_lus': len(lus), 'masters_nits': masters, 'maxcll_median': cll[len(cll) // 2] if cll else None, 'maxcll_n': len(cll),
            'hdr10plus': h10p, 'cm': {'2.9': dv['cm29'], '4.0 avec L8': dv['cm40_fin'], '4.0 sans L8': dv['cm40_sans_l8'], 'mixte': dv['cm40_partiel']},
            'profils_dv': dv['profils'], 'signalements': sig}


def ecrire_inventaire(inv, chemin=None):
    """Écrit fiche-image.json (tous les fichiers lus) et dv-cm.json (Dolby Vision seulement), atomiquement."""
    tous = inv.get('titres') or {}
    img = Q.chaine_image()                           # P-3 : profil de la chaîne, recalculé à chaque écriture (un profil changé vaut pour tout)
    for e in tous.values():                         # règles de signalement recalculées à chaque écriture (une règle corrigée vaut pour tout)
        c = chaine(e, img)
        if c:
            e['chaine'] = c
        else:
            e.pop('chaine', None)
        if e.get('image'):
            gardes_h = [x for x in (e.get('signalements') or []) if x.get('code', '').startswith('hybride')]
            e['signalements'] = signalements(e['image'], e, nom_de(e)) + gardes_h
    commun = {'genere': Q.horodatage(), 'marqueur': MARQUEUR, 'version': 2, 'dernier_passage': inv.get('dernier_passage')}
    fiche = dict(commun, titres=tous, chiffres=chiffres(tous), resume=resume(tous), lisez_moi=(
        'Fiche image, son et sous-titres (dv-cm-20261224, A-2/A-3/A-7/A-14/A-15) : une entrée par fichier (clé service:fichier_id:taille), '
        'Dolby Vision, HDR10, HLG et 4K. Champs : voir plan/DV-CM-20261224.md § 6. « phrase » et « court » se montrent tels quels ; '
        '« signalements » = points à regarder (affichage seulement). « chaine » (chaine-image-20261225) = ce que la chaîne de lecture fait '
        'de ce fichier : « phrase » à montrer telle quelle, « elements » (liste), « fel » (lue / a_verifier / non_lue / null), « releve_du ».'))
    _ecrire(fiche, FICHE)
    if FICHE == os.path.join(Q.DONNEES, 'fiche-image.json'):       # copie lue par la page (conteneur media-demandes : data/ seulement)
        Q.copier_pour_page(FICHE, 'fiche-image.json')
    dv = {k: v for k, v in tous.items() if v.get('profil') != 'aucun'}
    inv2 = dict(commun, titres=dv)
    _ecrire_dv(inv2, chemin)


def _ecrire(obj, chemin):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, chemin)


def _ecrire_dv(inv, chemin=None):
    chemin = chemin or INVENTAIRE
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    try:                                            # copie d'avant (une seule fois ; vide = pas d'inventaire avant le chantier)
        if not os.path.exists(os.path.join(SAUVE, 'dv-cm.json.avant')) and os.path.isdir(SAUVE):
            open(os.path.join(SAUVE, 'dv-cm.json.avant'), 'w').write(open(chemin).read() if os.path.exists(chemin) else '')
    except OSError:
        pass                                        # bac à sable de l'unité : la sauvegarde est en lecture seule, déjà posée à la main
    inv['resume'] = resume(inv.get('titres') or {})
    inv['lisez_moi'] = ('Inventaire Dolby Vision (dv-cm-20261224) : une entrée par fichier (clé service:fichier_id:taille). '
                        '« phrase » se montre telle quelle ; « court » est une étiquette ; « cm » vaut 2.9 ou 4.0 ; « type_cm » distingue '
                        '4.0-fin (trims L8 par écran), 4.0-sans-l8 et 2.9. Lecture partielle (3 × 48 images à 10, 40 et 70 % du film) : les niveaux sont ceux de ces extraits.')
    _ecrire(inv, chemin)


def nom_de(c):
    return c.get('nom_origine') or os.path.basename(c.get('chemin') or '')


def mesurer(c):
    debut = time.time()
    try:
        p = docker_sonde(c['chemin'])
        m = analyser_sortie(p.stdout, nom_de(c))
    except subprocess.TimeoutExpired:
        m = analyser_sortie(''); m['erreur'] = 'délai dépassé'
    m['duree_s'] = round(time.time() - debut, 1)
    return m


def entree(c, m):
    e = {k: v for k, v in c.items() if k != 'cle'}
    if c['service'] == 'sonarr':
        e['episodes'] = episodes_de(c['fichier_id'])
    e.update(m)
    e['type_cm'] = type_cm(m); e['phrase'] = phrase(m); e['court'] = court(m); e['date'] = Q.horodatage()
    return e


# ------------------------------------------------------------------------------------------------ A-8 : hybrides (lecture entière, nuit)
def analyser_hybride(sortie, images_video=None):
    """Sortie de SCRIPT_HYBRIDE -> {images_rpu, images_video, couverture, l5, cadre, l5_coherent, erreur}. Pure."""
    h = {'images_rpu': None, 'images_video': images_video, 'couverture': None, 'l5': None, 'cadre': None, 'l5_coherent': None, 'erreur': None}
    s = sortie or ''
    if 'SANS RPU' in s or 'Frames' not in s:
        h['erreur'] = 'RPU illisible'; return h
    resume, _, cadre = s.partition('=====CADRE')
    x = re.search(r'Frames:\s*(\d+)', resume)
    h['images_rpu'] = int(x.group(1)) if x else None
    x = re.search(r'L5 offsets:\s*top=(\d+),\s*bottom=(\d+),\s*left=(\d+),\s*right=(\d+)', resume)
    if x:
        h['l5'] = [int(v) for v in x.groups()]
    lignes = [l.strip() for l in cadre.strip().splitlines() if l.strip()]
    taille = re.match(r'(\d+),(\d+)', lignes[0]) if lignes else None
    crops = [re.match(r'crop=(\d+):(\d+):(\d+):(\d+)', l) for l in lignes[1:]]
    crops = [c for c in crops if c]
    if taille and crops:
        W, H = int(taille.group(1)), int(taille.group(2))
        w, hh, cx, cy = (int(v) for v in crops[-1].groups())     # cadre le plus large vu (reset=0 : cumul)
        h['cadre'] = [cy, H - hh - cy, cx, W - w - cx]
        if h['l5']:
            h['l5_coherent'] = all(abs(a - b) <= 8 for a, b in zip(h['l5'], h['cadre']))
    if h['images_rpu'] and images_video:
        h['couverture'] = round(h['images_rpu'] / images_video, 4)
    return h


def hybrides_a_lire(inv, cands, n):
    """Fichiers Dolby Vision « hybrides » LOCAUX (jamais chez le débrideur), pas encore lus en entier."""
    deja = inv.get('titres') or {}
    out = [c for c in cands if c.get('categorie') == 'dv' and c['provenance'] != 'débrideur'
           and re.search(r'hybrid', nom_de(c) + ' ' + c['chemin'], re.I) and not (deja.get(c['cle']) or {}).get('hybride')]
    return out[:n]


def mesurer_hybride(c, images_video):
    try:
        p = docker_sonde(c['chemin'], delai=3600, script=SCRIPT_HYBRIDE, tmpfs='512m', memoire='1g')
        return analyser_hybride(p.stdout, images_video)
    except subprocess.TimeoutExpired:
        return {'erreur': 'délai dépassé'}


# ------------------------------------------------------------------------------------------------ retour arrière
def retour(appliquer):
    actions = []
    for fic in (INVENTAIRE, FICHE):
        if os.path.exists(fic):
            actions.append(f'{fic} déplacé vers {SAUVE}/{os.path.basename(fic)}.retour-<date>')
    for u in (UNITE + '.timer', UNITE + '.service'):
        if os.path.exists('/etc/systemd/system/' + u):
            actions.append(f'arrêt et retrait de /etc/systemd/system/{u} (copie gardée dans scripts/qualite/)')
    print('Retour arrière dv-cm-20261224' + ('' if appliquer else ' (simulation : rien n\'est fait)'))
    for a in actions or ['rien à faire']:
        print(' -', a)
    if not appliquer:
        return 0
    subprocess.run(['systemctl', 'disable', '--now', UNITE + '.timer'], capture_output=True, timeout=60)
    for u in (UNITE + '.timer', UNITE + '.service'):
        p = '/etc/systemd/system/' + u
        if os.path.exists(p):
            os.remove(p)
    shutil.rmtree('/etc/systemd/system/' + UNITE + '.service.d', ignore_errors=True)
    subprocess.run(['systemctl', 'daemon-reload'], capture_output=True, timeout=60)
    for fic in (INVENTAIRE, FICHE):
        if os.path.exists(fic):
            os.makedirs(SAUVE, exist_ok=True)
            shutil.move(fic, f"{SAUVE}/{os.path.basename(fic)}.retour-{datetime.datetime.now():%Y%m%d-%H%M%S}")
    print('fait (le code reste dans le dépôt : git revert du commit pour le retirer)')
    return 0


# ------------------------------------------------------------------------------------------------ principal
def principal(a):
    def opt(nom, defaut=None):
        return a[a.index(nom) + 1] if nom in a and a.index(nom) + 1 < len(a) else defaut
    if '--etat' in a:
        inv = lire_inventaire()
        print(json.dumps(resume(inv.get('titres') or {}), ensure_ascii=False, indent=1)); return 0
    if '--retour' in a:
        return retour('--appliquer' in a)
    if '--recalculer' in a:                          # P-3 : réécrit les champs calculés (chaine, signalements) sans lire aucun fichier vidéo
        inv = lire_inventaire()
        if '--appliquer' in a:
            ecrire_inventaire(inv)
        n = sum(1 for e in (inv.get('titres') or {}).values() if chaine(e, Q.chaine_image()))
        print(f"{n} fiche(s) avec « ce que ta chaîne en fait »{'' if '--appliquer' in a else ' (simulation : rien écrit)'}"); return 0
    if not ('--simuler' in a or '--appliquer' in a):
        print('usage : voir l\'en-tête du script (--simuler, --appliquer, --etat, --retour)', file=sys.stderr); return 2
    appliquer = '--appliquer' in a
    lire = appliquer or '--lire' in a
    mode = 'echantillon' if '--echantillon' in a else ('fichier' if '--fichier' in a else 'nuit')
    n = int(opt('--n', '30' if mode == 'echantillon' else '60'))
    pause = float(opt('--pause', '10'))
    jusqua = opt('--jusqua', '06:25' if (mode == 'nuit' and appliquer) else None)
    limite = None
    if jusqua:
        h, mi = (int(x) for x in jusqua.split(':'))
        t = datetime.datetime.now()
        limite = t.replace(hour=h, minute=mi, second=0, microsecond=0)
        if limite <= t:
            limite += datetime.timedelta(days=1)
    inv = lire_inventaire()
    dep_actif, noms_dep = deplacement_actif()
    if mode == 'fichier':
        service, ident = opt('--fichier').split(':')
        cands = [c for c in candidats() if c['service'] == service and str(c['radarr_id' if service == 'radarr' else 'fichier_id']) == ident]
        choix = [c for c in cands if not (dep_actif and serie_exclue(c['chemin'], noms_dep))]
    else:
        choix = choisir(candidats(), mode, n, inv, noms_dep, dep_actif)
    Q.log(f'{MARQUEUR} : mode {mode}, {len(choix)} titre(s) retenu(s){" (séries du déplacement exclues)" if dep_actif else ""}'
          f'{", lecture" if lire else ", plan seulement"}{", écriture de l inventaire" if appliquer else ""}')
    if not lire:
        g = gardes()
        print('gardes :', g or 'toutes passées')
        for c in choix:
            print(f"  [{c['service']}/{c['provenance']}] {c['titre']}{' S%02d' % c['saison'] if c.get('saison') is not None else ''} | {c['nom_origine'][:70]}")
        return 0
    nh = int(opt('--hybrides', '0'))
    if nh and mode == 'nuit' and lire:
        cands_h = hybrides_a_lire(inv, candidats(), nh)
        for c in cands_h:
            e = (inv.get('titres') or {}).get(c['cle']) or {}
            taille_go = os.path.getsize(c['chemin'].replace('/data/trident/films', '/srv/media/trident/Films').replace('/data/trident/series', '/srv/media/trident/Séries').replace('/data/library', '/srv/media/library')) / 1e9
            if limite and datetime.datetime.now() + datetime.timedelta(seconds=taille_go * 1e9 / 100e6 + 300) >= limite:
                Q.log(f"hybride {c['titre']} ({taille_go:.0f} Go) : pas le temps avant {jusqua}, remis à une autre nuit"); continue
            g = gardes()
            if g:
                Q.log(f'hybrides : arrêt ({g})'); break
            h = mesurer_hybride(c, ((e.get('image') or {}).get('images_video')))
            h['date'] = Q.horodatage()
            Q.log(f"hybride {c['titre']} : {h}")
            if appliquer and e:
                e['hybride'] = h
                if h.get('couverture') is not None and h['couverture'] < 0.999:
                    e.setdefault('signalements', []).append({'code': 'hybride-incomplet', 'gravite': 'a-regarder',
                                                             'texte': f"hybride : métadonnées Dolby Vision sur {h['couverture'] * 100:.1f} % des images"})
                if h.get('l5_coherent') is False:
                    e.setdefault('signalements', []).append({'code': 'hybride-l5', 'gravite': 'a-regarder',
                                                             'texte': f"hybride : cadre L5 {h['l5']} différent du cadre mesuré {h['cadre']}"})
                ecrire_inventaire(inv)
    faits = 0
    for i, c in enumerate(choix):
        if limite and datetime.datetime.now() >= limite:
            Q.log(f'heure limite {jusqua} atteinte : arrêt ({faits} lu(s))'); break
        g = gardes()
        if g and g.startswith('lecture en cours'):
            Q.log(f'{g} : nouvelle vérification dans 60 s')
            time.sleep(60)
            g = gardes()
        if g:
            Q.log(f'arrêt du passage : {g} ({faits} lu(s))'); break
        m = mesurer(c)
        e = entree(c, m)
        faits += 1
        Q.log(f"{faits:3d} [{c['service']}/{c['provenance']}] {c['titre'][:40]} : {e['court']} ; niveaux {','.join(m['niveaux']) or '-'}"
              f" ; master {m.get('mastering_max')} / L6 {m.get('l6_max')} nits ; L2 {m.get('trims_l2') or '-'} ; L8 {m.get('trims_l8') or '-'}"
              f" ; positions {m.get('positions')}{' ; ' + m['erreur'] if m.get('erreur') else ''} ({m['duree_s']} s)")
        if appliquer:
            inv.setdefault('titres', {})[c['cle']] = e
            ecrire_inventaire(inv)
        if i < len(choix) - 1:
            time.sleep(pause)
    if appliquer:
        inv['dernier_passage'] = {'date': Q.horodatage(), 'mode': mode, 'lus': faits, 'prevus': len(choix)}
        ecrire_inventaire(inv)
        Q.avertir_chaine_image()                    # P-4 : une ligne au bilan si la chaîne déclarée ne lit plus la FEL (rien sinon)
    Q.log(f'{faits} titre(s) lu(s) sur {len(choix)}')
    return 0


if __name__ == '__main__':
    sys.exit(principal(sys.argv[1:]))
