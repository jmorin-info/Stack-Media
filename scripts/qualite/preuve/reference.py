#!/usr/bin/env python3
"""Référence de classement de jmorin (qualite-preuve-20261223) : l'ordre de préférence écrit noir sur blanc, INDÉPENDANT des scores
de Radarr / Sonarr (ses propres expressions régulières, pas les formats personnalisés qu'elle sert à contrôler).

Ordre (clé lexicographique, du plus fort au plus faible) :
  0. refus durs : formats proscrits (LQ, upscale, 3D, AV1 que la box ne décode pas, HDR généré, CAM/TS, Blu-ray complet BDMV/ISO
     inimportable par la chaîne : le remux porte les mêmes flux), langue interdite (film français sans VF)
  1. résolution : 2160p > 1080p > 720p > SD
  2. remux (flux du disque sans réencodage) > tout le reste (encode Blu-ray, WEB)
  3. image : DV P7 FEL > DV P7 non précisé (disque : FEL ou MEL, jamais moins que MEL) > DV P7 MEL > DV P8 (dont hybride) > DV P5 (sans repli, la box le lit) > HDR10 = HDR10+ (la TV
     LG C4 n'a pas le HDR10+) > SDR
  4. source fine : encode Blu-ray > WEB-DL > WEBRip > HDTV
  5. son, classe : sans perte avec objets (TrueHD Atmos, DTS:X) > sans perte (TrueHD, DTS-HD MA, LPCM, FLAC) > avec perte et objets
     (DD+ Atmos) > avec perte (DTS, DD+, DD, AAC)
  6. langue (préférence, À QUALITÉ ÉGALE, comme le disent les guides) : prise de vues réelles étrangère MULTi = VOSTFR > VO > VF seule ;
     film français : VF ; animé japonais : MULTi avec japonais = VOSTFR > japonais > VF ; dessin animé occidental : MULTi > VO > VF
  7. son, ordre fin : TrueHD Atmos > DTS:X ; TrueHD > DTS-HD MA > LPCM/FLAC ; DTS-HD HRA/DTS > DD+ > DD > AAC
  8. départage de langue : VFF/VF2/TRUEFRENCH > VF > VFQ
  9. taille / débit (plus gros = meilleur, seulement si connue ; jamais entre deux remux : B-5, home-cinema-v2-20261224)
 10. groupe : niveau de confiance (liste ci-dessous) ; les groupes à éviter sont des refus durs (0)

Cas tranchés (voir plan/QUALITE-PREUVE-20261223.md § 1) : FEL annoncé mais absent du fichier = classé selon l'ANNONCE avant
téléchargement, puis selon la VÉRITÉ du fichier (vérification après arrivée, relance) ; P5 seul > HDR10 ; remux > encode de très haut
débit ; MULTi de moindre qualité < VO de meilleure qualité (guides : « à qualité égale ») : signalé décision de jmorin.
"""
import re

RX = lambda p: re.compile(p, re.I)
R_2160 = RX(r'\b(2160p|4k|uhd)\b')
R_1080 = RX(r'\b1080[pi]\b')
R_720 = RX(r'\b720p\b')
R_SD = RX(r'\b(480p|576p|dvdrip|dvd|sdtv|xvid)\b')
R_REMUX = RX(r'\b(remux|bdremux)\b')
R_DISQUE = RX(r'\b(complete[ ._-]?(uhd[ ._-]?)?blu-?ray|bdmv|bd(25|50|66|100)|iso)\b')
R_BLURAY = RX(r'\b(blu-?ray|bdrip|brrip|bd)\b')
R_WEBDL = RX(r'\b(web[ ._-]?dl|webdl|amzn|nf|dsnp|atvp|hmax|max|web)\b')
R_WEBRIP = RX(r'\bweb[ ._-]?rip\b')
R_HDTV = RX(r'\b(hdtv|pdtv)\b')
R_DV = RX(r'\b(dv|dovi|dolby[ ._]?vision)\b')
R_FEL = RX(r'\b(fel|dual[ ._-]?layer|full[ ._-]?enhancement)\b')
R_MEL = RX(r'\b(mel|minimal[ ._-]?enhancement)\b')
R_P7 = RX(r'\b(p|profile)[ ._-]?7(\.\d)?\b')
R_P8 = RX(r'\b(p|profile)[ ._-]?8(\.\d)?\b')
R_P5 = RX(r'\b(p|profile)[ ._-]?5(\.\d)?\b')
R_HYB = RX(r'\bhybrid(\b|\d)')
R_HDR = RX(r'\b(hdr(10)?|hdr10(\+|p(lus)?)|hlg|pq)\b')
R_HDRP = RX(r'\bhdr10(\+|p(lus)?)')
R_ATMOS = RX(r'\batmos\b')
R_TRUEHD = RX(r'\btrue[ ._-]?hd\b')
R_DTSX = RX(r'\bdts[ ._:-]?x\b')
R_DTSMA = RX(r'\bdts[ ._-]?hd[ ._-]?ma\b|\bdts[ ._-]?ma\b|\bdtshd[ ._-]?ma\b')
R_LPCM = RX(r'\b(l?pcm|flac)\b')
R_DDPA = RX(r'\b(ddpa|dd\+a|eac3a)\d?')
R_DDP = RX(r'\b(ddp|dd\+|e-?ac-?3)')
R_DTS = RX(r'\bdts(-?hd[ ._-]?hra|-?es|hd)?\b')   # « DTSHD » seul (sans MA) : avec perte par prudence
R_DD = RX(r'\b(dd|ac-?3|dolby[ ._]digital)[ ._]?\d?')
R_AAC = RX(r'\b(aac|opus|mp3)')
R_MULTI = RX(r'\bmulti\b')
R_VOSTFR = RX(r'\b(vostfr|subfrench|stfr)\b')
R_VF = RX(r'\b(french|truefrench|vff|vfq|vfi|vf2|vf|vof)\b')
R_VFF = RX(r'\b(vff|vf2|truefrench|vfi)\b')
R_VFQ = RX(r'\b(vfq|vq)\b')
R_JPN = RX(r'\b(jpn|japanese|jap)\b')
R_PROSCRIT = RX(r'\b(3d|hsbs|h-?ou|cam|ts|telesync|hdcam|upscaled?|ai[ ._-]?upscale|regraded|sing[ ._-]?along|line[ ._-]?dubbed|'
                r'md|ld|extras|sample)\b')
R_ALLEGEE = RX(r'\b(hd|4k|fhd|uhd|web|1080p|720p)[ ._-]?light\b|\bmhd\b|\bmini[ ._-]?(hd|4k|1080p|720p)\b')   # « jamais de version allégée »
R_AV1 = RX(r'\bav1\b')
R_GENERE = RX(r'\b(generated|dynamic)[ ._-]?hdr|hdr[ ._-]?converted|sdr[ ._-]?to[ ._-]?hdr|fake[ ._-]?hdr')
# Groupes : à éviter (encodes très compressés ou trompeurs, liste TRaSH LQ abrégée) ; de confiance (remux / encodes de référence)
GROUPES_EVITER = {'yify', 'yts', 'psa', 'megusta', 'tigole', 'qxr', 'rarbg', 'galaxyrg', 'pahe', 'mkvcage', 'shaanig', 'ettv', 'eztv',
                  'aoc', 'tgx', 'sicario', 'nahom', 'ivy', 'beyondhd-fake', 'tekno3d'}
GROUPES_CONFIANCE = {'framestor': 3, 'bluranium': 3, 'bmf': 3, 'pmp': 3, 'zq': 3, 'wildcat': 3, 'epsilon': 3, 'sicfoi': 3, '3l': 3,
                     'decibel': 3, 'cinephiles': 3, 'kralimarko': 3, 'surcode': 3, 'tri': 3, 'bhdstudio': 2, 'ctrlhd': 3, 'don': 3,
                     'hifi': 3, 'ncmt': 3, 'ntb': 2, 'flux': 2, 'cmrg': 2, 'tepes': 2, 'hone': 2, 'hyperion': 2, 'only': 2, 'oxy': 2,
                     'tfa': 2, 'qtz': 2, 'hds': 2, 'dvt': 2, 'golden': 2}

IMAGE = {'7-FEL': 9, '7-?': 8, '7-MEL': 7, '8': 6, '5': 5, 'HDR10': 3, 'SDR': 1}
LIBELLE_IMAGE = {9: 'DV P7 FEL', 8: 'DV P7 (FEL ou MEL)', 7: 'DV P7 MEL', 6: 'DV P8', 5: 'DV P5', 3: 'HDR10(+)', 1: 'SDR'}


def groupe(nom):
    m = re.search(r'-([A-Za-z0-9]+)(\[[^\]]*\])?(\.(mkv|mp4))?$', nom.strip())
    return (m.group(1) if m else '').lower()


def image(nom, source):
    """Profil d'image ANNONCÉ par le nom. DV sans profil : remux du disque = P7 non précisé (FEL ou MEL, mesuré), remux Hybrid ou
    Custom = P8 (mesuré) ; WEB / encode = P8 avec repli HDR, P5 sans."""
    if R_DV.search(nom) or (R_FEL.search(nom) and R_P7.search(nom)):
        if R_FEL.search(nom): return '7-FEL'
        if R_MEL.search(nom): return '7-MEL'
        if R_P7.search(nom): return '7-?'
        if R_P8.search(nom) or R_HYB.search(nom): return '8'
        if R_P5.search(nom): return '5'
        if source == 'remux':
            # mesure du 23/12 (verite-fichier.py) : remux « DV » sans profil, ni Hybrid ni Custom = P7 (FEL ou MEL) ; Hybrid / Custom = P8
            return '8' if re.search(r'(\bcustom\b|-(HYPERION|TMNL)\b)', nom, re.I) else '7-?'   # TMNL lu P8 ; HYPERION : DV ajouté
        return '8' if R_HDR.search(nom) else '5'
    return 'HDR10' if R_HDR.search(nom) else 'SDR'


def son(nom, source=''):
    """(classe, rang fin) : classe 4 sans perte + objets, 3 sans perte, 2 avec perte + objets, 1 avec perte, 0 inconnu."""
    t = nom.replace('_', '.')
    c4 = _regle('c4_noms_son') == 'actif'     # audit-expert-integration-20261224 (E4 / E8) : mêmes lectures que qualite_lib.rang_audio_release
    if R_TRUEHD.search(t) and R_ATMOS.search(t):
        if not (c4 and R_DDP.search(t) and not re.search(r'\btrue[ ._-]?hd([ ._-]?\d[ ._]\d)?[ ._-]?atmos\b|\batmos[ ._-]?true[ ._-]?hd\b', t, re.I)):
            return 4, 9
        return 3, 7                                 # « TrueHD 5.1 + DDP 5.1 Atmos » : l'Atmos est celui du DD+
    if R_DTSX.search(t) and c4 and source in ('webdl', 'webrip'):
        return 2, 4                                 # DTS:X de streaming (IMAX Enhanced, profil 2) : avec perte et objets
    if R_DTSX.search(t):
        return (3, 6) if _sans_dts() else (4, 8)       # B-7 endormie : sans DTS à la barre, le DTS:X est rendu comme un DTS-HD MA (PCM)
    if R_TRUEHD.search(t): return 3, 7
    if R_DTSMA.search(t): return 3, 6
    if R_LPCM.search(t): return 3, 5
    if R_DDPA.search(t) or (R_DDP.search(t) and R_ATMOS.search(t)): return 2, 4
    if R_ATMOS.search(t): return (4, 9) if source == 'remux' else (2, 4)
    if R_DTS.search(t): return 1, 3
    if R_DDP.search(t): return 1, 3
    if R_DD.search(t): return 1, 2
    if R_AAC.search(t): return 1, 1
    return 0, 0


def langue(nom, type_titre, langues_arr=None):
    """(rang, départage, libellé). type_titre : 'vo' (prise de vues réelles étrangère), 'fr', 'anime', 'dessin'.
    langues_arr : langues lues par Radarr/Sonarr (noms anglais), utilisées en plus du nom."""
    la = {x.lower() for x in (langues_arr or [])}
    multi = bool(R_MULTI.search(nom)) or ('french' in la and len(la - {'unknown', 'any', 'original'}) >= 2)
    vostfr = bool(R_VOSTFR.search(nom))
    vf = bool(R_VF.search(nom)) or 'french' in la
    dep = 1 if R_VFF.search(nom) else (-1 if R_VFQ.search(nom) else 0)
    if multi:
        lib = 'MULTi'
    elif vostfr:
        lib = 'VOSTFR'
    elif vf:
        lib = 'VF'
    else:
        lib = 'VO'
    if type_titre == 'fr':
        return (0 if lib == 'VOSTFR' else 1), dep, lib
    if type_titre == 'dessin':
        return {'MULTi': 3, 'VOSTFR': 2, 'VO': 2, 'VF': 1}[lib], dep, lib
    if type_titre == 'anime':
        return {'MULTi': 3, 'VOSTFR': 3, 'VO': 2, 'VF': 1}[lib], dep, lib
    return {'MULTi': 3, 'VOSTFR': 3, 'VO': 2, 'VF': 1}[lib], dep, lib


def analyser(nom, type_titre='vo', langues_arr=None, taille=0):
    """-> dict(cle, refus, res, source, image, son, langue, groupe, libelle)."""
    n = nom.replace('_', '.')
    res = 2160 if R_2160.search(n) else 1080 if R_1080.search(n) else 720 if R_720.search(n) else 480 if R_SD.search(n) else 0
    if R_REMUX.search(n): source = 'remux'
    elif R_DISQUE.search(n): source = 'disque'
    elif R_WEBRIP.search(n): source = 'webrip'
    elif R_BLURAY.search(n): source = 'bluray'
    elif R_HDTV.search(n): source = 'hdtv'
    elif R_WEBDL.search(n): source = 'webdl'
    else: source = '?'
    img = image(n, source)
    s_cl, s_fin = son(n, source)
    l_rang, l_dep, l_lib = langue(n, type_titre, langues_arr)
    g = groupe(n)
    refus = []
    if R_PROSCRIT.search(n): refus.append('proscrit')
    if R_ALLEGEE.search(n): refus.append('version allégée')
    if R_AV1.search(n): refus.append('AV1 (non décodé par la box)')
    if R_GENERE.search(n): refus.append('HDR généré')
    if source == 'disque': refus.append('Blu-ray complet (inimportable ; le remux porte les mêmes flux)')
    if g in GROUPES_EVITER: refus.append('groupe à éviter')
    if l_rang == 0: refus.append('film français sans VF')
    if res == 2160 and img == 'SDR' and re.search(r'\bx265\b', n) and source != 'remux': refus.append('x265 2160p sans HDR (souvent recompressé)')
    fine = {'remux': 5, 'bluray': 4, 'webdl': 3, 'webrip': 2, 'hdtv': 1}.get(source, 0)
    # home-cinema-v2-20261224, B-5 (interrupteur b5_debit_reference) : deux remux du même disque ont la même vidéo, la taille ne compte que
    # les pistes audio : elle ne départage plus deux remux. Entre deux encodes du même film (même durée), taille = débit : inchangé.
    poids = int((taille or 0) / 2**30)
    if source == 'remux' and _regle('b5_debit_reference') == 'actif':
        poids = 0
    cle = (0 if refus else 1, res, 1 if source == 'remux' else 0, IMAGE[img], fine, s_cl, l_rang, s_fin, l_dep,
           poids, GROUPES_CONFIANCE.get(g, 1))
    return {'cle': cle, 'refus': refus, 'res': res, 'source': source, 'image': img, 'son': (s_cl, s_fin), 'langue': l_lib, 'groupe': g,
            'libelle': f"{res or '?'}p {source} {LIBELLE_IMAGE[IMAGE[img]]} son{s_cl}.{s_fin} {l_lib}"}


# Dimensions de la clé, pour expliquer la première différence entre deux releases
DIMENSIONS = ('refus', 'résolution', 'remux', 'image', 'source', 'son (classe)', 'langue', 'son (fin)', 'départage VF', 'taille', 'groupe')


def _regle(nom):
    """Interrupteur de la vague 2 (qualite_lib.regle_v2) ; qualite_lib introuvable : valeur livrée par défaut."""
    try:
        import qualite_lib
        return qualite_lib.regle_v2(nom)
    except Exception:
        return {'b5_debit_reference': 'actif'}.get(nom, 'coupe')


def _sans_dts():
    try:
        import qualite_lib
        return qualite_lib.secours_sans_dts()
    except Exception:
        return False


def premiere_difference(a, b):
    for i, (x, y) in enumerate(zip(a['cle'], b['cle'])):
        if x != y:
            return DIMENSIONS[i]
    return None
