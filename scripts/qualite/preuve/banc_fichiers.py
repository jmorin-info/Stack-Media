"""Banc des FICHIERS (home-cinema-v2-20261224) : les règles de la vague 2 jugent des fichiers déjà présents (piste servie, fiche image
mesurée, débit, édition), ce qu'aucun nom de release ne porte. Chaque cas fabrique un film Radarr, sa ligne de la table des pistes et sa
fiche image, puis vérifie, pour chaque mode de la règle (coupe / mesure / actif), l'état du fichier (tier, son), les étiquettes et la décision
« strictement meilleur » face à une release. Aucun réseau, aucun fichier lu : sources imposées à qualite_lib (SOURCES_V2, REGLES_V2_FORCE).

Lancé par banc-classement.py --hors-ligne (série de nuit « qualite-classement »). Un cas en défaut = une inversion."""
import sqlite3

SONDE = '''CREATE TABLE sonde(fichier_id INTEGER, film_id INTEGER, chemin TEXT, taille INTEGER, dv TEXT, hdr TEXT, hauteur INTEGER,
    codec TEXT, erreur TEXT, date TEXT, PRIMARY KEY(fichier_id, taille))'''


def film(fid, titre, orig='English', genres=(), q='Remux-2160p', res='3840x2160', dr='HDR10', pistes=(('TrueHD Atmos', 'eng'),),
         taille=60 * 2**30, duree='2:00:00', nom='', chemin=None):
    chemin = chemin or f'/data/library/movies/{titre}/{titre} [{q}].mkv'
    return {'id': fid, 'title': titre, 'tmdbId': fid, 'hasFile': True, 'originalLanguage': {'name': orig}, 'genres': list(genres),
            'movieFile': {'id': fid, 'size': taille, 'path': chemin, 'relativePath': chemin.split('/')[-1], 'sceneName': nom,
                          'quality': {'quality': {'name': q}},
                          'mediaInfo': {'resolution': res, 'videoDynamicRangeType': dr, 'videoDynamicRange': 'HDR' if dr else '',
                                        'runTime': duree, 'audioLanguages': '/'.join(l for _, l in pistes),
                                        'audioStreams': [{'codec': c, 'language': l} for c, l in pistes]}}}


def release(titre, q='Remux-2160p', res=2160, langues=('English',), taille=0, formats=()):
    return {'title': titre, 'protocol': 'torrent', 'infoHash': 'x' * 40, 'quality': {'quality': {'name': q, 'resolution': res}},
            'languages': [{'name': l} for l in langues], 'customFormats': [{'name': f} for f in formats], 'rejections': [],
            'customFormatScore': 0, 'seeders': 10, 'size': taille}


def pistes_ligne(chemin, attendue, enfants=None):
    return {'/'.join(chemin.split('/')[-2:]): {'type': 'film', 'attendue': {'codec': attendue[0], 'langue': attendue[1]},
                                               'attendue_enfants': {'codec': (enfants or attendue)[0], 'langue': (enfants or attendue)[1]}}}


def fiche(f, *codes):
    mf = f['movieFile']
    return {f"radarr:{mf['id']}:{mf['size']}": {'signalements': [{'code': c, 'gravite': 'a-regarder'} for c in codes]}}


DESSIN = film(1, 'Dessin MULTi', genres=['Animation'], pistes=(('TrueHD Atmos', 'eng'), ('AC3', 'fre')))
VO_VF_SP = film(2, 'VO avec perte', pistes=(('AC3', 'eng'), ('TrueHD', 'fre')))
FAUX = film(3, 'Faux remux', dr='HDR10', pistes=(('DTS-HD MA', 'eng'),), nom='Faux.Remux.2160p.UHD.BluRay.REMUX.HDR.x265-QPTEST')
HDR8 = film(4, 'HDR huit bits', q='Bluray-2160p', dr='HDR10', pistes=(('DTS-HD MA', 'eng'),))
INCONNU42 = film(5, 'Inconnu 42', q='Unknown', dr='HDR10', taille=int(42e6 / 8 * 7200), pistes=(('TrueHD', 'eng'),))
LONGUE = film(6, 'Film long', q='Bluray-2160p', dr='HDR10', pistes=(('DTS-HD MA', 'eng'),), nom='Titre.2019.Extended.Cut.2160p.BluRay.HDR.x265-QPTEST')
CINEMA = film(7, 'Version cinema', q='Bluray-2160p', dr='HDR10', pistes=(('DTS-HD MA', 'eng'),))
FEL = film(8, 'FEL mesure', dr='DV HDR10', pistes=(('TrueHD', 'eng'),))
MEL = film(9, 'MEL mesure', dr='DV HDR10', pistes=(('DTS-HD MA', 'eng'),))
# B-6 éditions (décisions de jmorin du 24/12 : IMAX de préférence ; version longue, cinéma proposée)
REMUX_CINE = film(10, 'Remux cinema', pistes=(('DTS-HD MA', 'eng'),))
REMUX_CINE_ATMOS = film(11, 'Remux cinema Atmos', pistes=(('TrueHD Atmos', 'eng'),))
WEB_CINE = film(12, 'Web cinema', q='WEBDL-2160p', pistes=(('EAC3', 'eng'),))
WEB_IMAX = film(13, 'Web IMAX', q='WEBDL-2160p', pistes=(('EAC3', 'eng'),), nom='Titre.2019.IMAX.2160p.DSNP.WEB-DL.HDR.DDP5.1.H.265-QPTEST')
FAUX_IMAX = film(14, 'Faux IMAX', res='3840x1600', pistes=(('DTS-HD MA', 'eng'),), nom='Titre.2019.IMAX.2160p.UHD.BluRay.REMUX.HDR.DTS-HD.MA.5.1-QPTEST')
VRAI_IMAX = film(15, 'IMAX 1.90', q='WEBDL-2160p', res='3840x2020', pistes=(('EAC3', 'eng'),), nom='Titre.2019.IMAX.2160p.DSNP.WEB-DL.HDR.DDP5.1.H.265-QPTEST')
R_LONGUE_REMUX = release('Titre.2019.Extended.Cut.2160p.UHD.BluRay.REMUX.HDR.DTS-HD.MA.5.1-QPTEST')
R_LONGUE_WEB = release('Titre.2019.Extended.2160p.WEB-DL.HDR.DDP5.1.H.265-QPTEST', q='WEBDL-2160p')
R_IMAX_WEB = release('Titre.2019.IMAX.2160p.DSNP.WEB-DL.HDR.DDP5.1.H.265-QPTEST', q='WEBDL-2160p')
R_IMAX_WEB_DV = release('Titre.2019.IMAX.2160p.DSNP.WEB-DL.DV.HDR.DDP5.1.Atmos.H.265-QPTEST', q='WEBDL-2160p')
R_CINE_WEB = release('Titre.2019.2160p.WEB-DL.HDR.DDP5.1.H.265-QPTEST', q='WEBDL-2160p')
R_OPEN_MATTE = release('Titre.2019.Open.Matte.2160p.UHD.BluRay.REMUX.HDR.DTS-HD.MA.5.1-QPTEST')
R_IMAX_LONGUE = release('Titre.2019.Extended.IMAX.2160p.UHD.BluRay.REMUX.HDR.DTS-HD.MA.5.1-QPTEST')
SONDES = [(8, 8, FEL['movieFile']['path'], FEL['movieFile']['size'], '7-FEL', 'HDR10', 2160, 'hevc', None, ''),
          (9, 9, MEL['movieFile']['path'], MEL['movieFile']['size'], '7-MEL', 'HDR10', 2160, 'hevc', None, '')]
PISTES = {}
for f_, a_, e_ in ((DESSIN, ('TrueHD Atmos', 'eng'), ('AC3', 'fre')), (VO_VF_SP, ('AC3', 'eng'), None)):
    PISTES.update(pistes_ligne(f_['movieFile']['path'], a_, e_))
FICHES = {}
FICHES.update(fiche(FAUX, 'faux-remux')); FICHES.update(fiche(HDR8, 'hdr-8-bits'))

R_MULTI_ATMOS = release('Dessin.MULTi.VFF.2160p.UHD.BluRay.REMUX.HDR.TrueHD.Atmos.7.1-QPTEST', langues=('English', 'French'))
R_VO_MA = release('VO.2160p.UHD.BluRay.REMUX.HDR.DTS-HD.MA.5.1-QPTEST', langues=('English', 'French'))
R_CINEMA_REMUX = release('Titre.2019.2160p.UHD.BluRay.REMUX.HDR.DTS-HD.MA.5.1-QPTEST')
R_IMAX_REMUX = release('Titre.2019.IMAX.2160p.UHD.BluRay.REMUX.HDR.DTS-HD.MA.5.1-QPTEST')
R_P8_ATMOS = release('Titre.2160p.UHD.BluRay.REMUX.Hybrid.DV.HDR10.TrueHD.Atmos.7.1-QPTEST')
R_P7NP = release('Titre.2160p.UHD.BluRay.REMUX.DV.HDR.DTS-HD.MA.5.1-FraMeSToR')
R_P7NP_ATMOS = release('Titre.2160p.UHD.BluRay.REMUX.DV.HDR.TrueHD.Atmos.7.1-FraMeSToR')
R_AV1 = release('Titre.2160p.WEB-DL.AV1.DDP5.1.Atmos-QPTEST', q='WEBDL-2160p', formats=('AV1',))
R_ALLEGEE = release('Titre.MULTi.VFF.2160p.4KLight.DV.HDR10.BluRay.DDP.7.1.x265-QPTEST', q='Bluray-2160p', langues=('English', 'French'),
                    formats=('Version allegee (HDLight, 4KLight, mHD)',))

# ---- audit-expert-integration-20261224 (plan/AUDIT-EXPERT-QUALITE-20261224.md), LOT 1 : cas écrits AVANT les règles
#      + réponses de jmorin aux cinq questions de goût (24/12) : 1 vrai FEL mesuré > Atmos ; 3 remux lu par défaut ; 5 WEB-DL DV > encode 4K sans DV
MEL_ATMOS = film(20, 'MEL Atmos', dr='DV HDR10', pistes=(('TrueHD Atmos', 'eng'),))
HDR10_ATMOS = film(21, 'HDR10 Atmos', pistes=(('TrueHD Atmos', 'eng'),))
P8_ATMOS = film(22, 'P8 Atmos', dr='DV HDR10', pistes=(('TrueHD Atmos', 'eng'),))
REMUX1080_MA = film(23, 'Remux 1080 MA', q='Remux-1080p', res='1920x1080', dr='', pistes=(('DTS-HD MA', 'eng'),))
HDR10_TRUEHD = film(24, 'HDR10 TrueHD', pistes=(('TrueHD', 'eng'),))
TOPGUN = film(25, 'Top Gun Maverick (2022)', pistes=(('TrueHD Atmos', 'eng'),),
              chemin='/data/library/movies/Top Gun Maverick (2022)/Top Gun Maverick (2022) {edition-IMAX} [Remux-2160p][HDR10][TrueHD Atmos 7.1].mkv')
WEB1080 = film(26, 'Captain Marvel', q='WEBDL-1080p', res='1920x1080', dr='', pistes=(('EAC3 Atmos', 'eng'),))
SPECIAL = film(27, 'Aliens', pistes=(('DTS-HD MA', 'eng'),), nom='Aliens.1986.Special.Edition.2160p.UHD.BluRay.REMUX.HDR.DTS-HD.MA.5.1-QPTEST')
HDR10_M1000 = film(28, 'HDR10 master 1000', pistes=(('TrueHD Atmos', 'eng'),))
HDR10_M4000 = film(29, 'HDR10 master 4000', pistes=(('TrueHD Atmos', 'eng'),))
P8_DDP = film(30, 'P8 DD+', dr='DV HDR10', pistes=(('EAC3', 'eng'),))
ENCODE_UHD_MA = film(31, 'Encode UHD MA', q='Bluray-2160p', dr='HDR10', pistes=(('DTS-HD MA', 'eng'),))
SONDES += [(20, 20, MEL_ATMOS['movieFile']['path'], MEL_ATMOS['movieFile']['size'], '7-MEL', 'HDR10', 2160, 'hevc', None, ''),
           (22, 22, P8_ATMOS['movieFile']['path'], P8_ATMOS['movieFile']['size'], '8', 'HDR10', 2160, 'hevc', None, ''),
           (30, 30, P8_DDP['movieFile']['path'], P8_DDP['movieFile']['size'], '8', 'HDR10', 2160, 'hevc', None, '')]
for f_, mm_, cll_ in ((HDR10_M1000, 1000, 737), (HDR10_M4000, 4000, 1450)):
    FICHES[f"radarr:{f_['id']}:{f_['movieFile']['size']}"] = {'signalements': [], 'mastering_max': mm_, 'l6': {'mastering_max': mm_, 'maxcll': cll_}}
R_FEL_MA = release('Titre.2160p.UHD.BluRay.REMUX.DV.FEL.HDR.DTS-HD.MA.5.1-QPTEST')
R_FEL_MA_MESURE = dict(release('Titre.2160p.UHD.BluRay.REMUX.DV.FEL.HDR.DTS-HD.MA.5.1-QPTEST'), mesure={'dv': '7-FEL'})   # lot 2 : lu chez le débrideur
R_FEL_MA_VIDE = dict(release('Titre.2160p.UHD.BluRay.REMUX.DV.FEL.HDR.DTS-HD.MA.5.1-QPTEST'), mesure={'dv': '7-MEL'})    # « FEL » de nom, MEL mesuré
R_HYB_DDP = release('Titre.2160p.UHD.BluRay.REMUX.Hybrid.DV.HDR10.DDP.5.1-QPTEST')
R_MEL_DTS = release('Titre.2160p.UHD.BluRay.REMUX.DV.MEL.HDR.DTS.5.1-QPTEST')
R_MEL_ATMOS = release('Titre.2160p.UHD.BluRay.REMUX.DV.MEL.HDR.TrueHD.Atmos.7.1-QPTEST')
R_FEL_ATMOS = release('Titre.2160p.UHD.BluRay.REMUX.DV.FEL.HDR.TrueHD.Atmos.7.1-QPTEST')
R_HDR_MA_4K = release('Titre.2160p.UHD.BluRay.REMUX.HDR.DTS-HD.MA.5.1-QPTEST')
R_WEB_SDR_DDP = release('Titre.2160p.WEB-DL.DDP5.1.H.265-QPTEST', q='WEBDL-2160p')
R_WEB_DV_DDP = release('Titre.2160p.WEB-DL.DV.HDR.DDP5.1.H.265-QPTEST', q='WEBDL-2160p')
R_TOPGUN_DV = release('Top.Gun.Maverick.2022.2160p.UHD.BluRay.REMUX.DV.HDR.TrueHD.Atmos.7.1-QPTEST')
R_IMAX_WEB_DV_ATMOS = release('Captain.Marvel.2019.IMAX.2160p.DSNP.WEB-DL.DV.HDR.DDP5.1.Atmos.H.265-QPTEST', q='WEBDL-2160p')
R_WEB_DV_ATMOS = release('Captain.Marvel.2019.2160p.WEB-DL.DV.HDR.DDP5.1.Atmos.H.265-QPTEST', q='WEBDL-2160p')
R_THEATRICAL = release('Aliens.1986.Theatrical.2160p.UHD.BluRay.REMUX.HDR.DTS-HD.MA.5.1-QPTEST')
R_SPECIAL = release('Titre.2019.Special.Edition.2160p.UHD.BluRay.REMUX.HDR.DTS-HD.MA.5.1-QPTEST')
R_HYB_ATMOS_CONF = release('Titre.2160p.UHD.BluRay.REMUX.Hybrid.DV.HDR10.TrueHD.Atmos.7.1-CONFIANT')
B6A = {'b6_editions': 'actif'}
C2A = {'c2_edition_ordre': 'actif'}
CAS_AUDIT = [
    # E1 : jamais le son servi perdu pour un gain de palier d'image (« à choisir ») ; réponse 1 : sauf devant un VRAI FEL mesuré
    ('C1-mel-atmos-contre-fel-nom-dtshdma', 'c1_son_garde', MEL_ATMOS, {'mesure': {'meilleur': (R_FEL_MA, True)}, 'actif': {'meilleur': (R_FEL_MA, False)}}),
    ('C1-mel-atmos-contre-vrai-fel-mesure', 'c1_son_garde', MEL_ATMOS, {'actif': {'meilleur': (R_FEL_MA_MESURE, True)}}),
    ('C1-mel-atmos-contre-fel-vide-mesure', 'c1_son_garde', MEL_ATMOS, {'actif': {'meilleur': (R_FEL_MA_VIDE, False)}}),
    ('C1-hdr10-atmos-contre-hybride-ddp', 'c1_son_garde', HDR10_ATMOS, {'mesure': {'meilleur': (R_HYB_DDP, True)}, 'actif': {'meilleur': (R_HYB_DDP, False)}}, {'c3_dv_selon_master': 'mesure'}),
    ('C1-p8-atmos-contre-mel-dts', 'c1_son_garde', P8_ATMOS, {'mesure': {'meilleur': (R_MEL_DTS, True)}, 'actif': {'meilleur': (R_MEL_DTS, False)}}, {'c3_dv_selon_master': 'mesure'}),
    ('C1-objets-gardes-fel-atmos', 'c1_son_garde', MEL_ATMOS, {'actif': {'meilleur': (R_FEL_ATMOS, True)}}),
    ('C1-sans-perte-garde-1080-vers-2160', 'c1_son_garde', REMUX1080_MA, {'actif': {'meilleur': (R_HDR_MA_4K, True)}}),
    ('C1-1080-sans-perte-contre-web-2160-ddp', 'c1_son_garde', REMUX1080_MA, {'mesure': {'meilleur': (R_WEB_SDR_DDP, True)}, 'actif': {'meilleur': (R_WEB_SDR_DDP, False)}}),
    ('C1-truehd-vers-dtshdma-pas-une-perte', 'c1_son_garde', HDR10_TRUEHD, {'actif': {'meilleur': (R_P7NP, True)}}),
    ('C1-reponse5-web-dv-devant-encode-uhd', 'c1_son_garde', ENCODE_UHD_MA, {'actif': {'meilleur': (R_WEB_DV_DDP, True)}}),
    ('C1-reponse5-pas-pour-un-web-sdr', 'c1_son_garde', ENCODE_UHD_MA, {'actif': {'meilleur': (R_WEB_SDR_DDP, False)}}),
    # E2 : l'édition ne s'interdit pas sur le nom ; un WEB-DL IMAX ne bloque jamais le remux ; montages manquants ; réponse 3 : remux par défaut
    ('C2-topgun-imax-nom-contre-remux-dv-nu', 'c2_edition_ordre', TOPGUN, {
        'mesure': {'candidat': (R_TOPGUN_DV, False), 'a_choisir': (R_TOPGUN_DV, False)},
        'actif': {'candidat': (R_TOPGUN_DV, False), 'a_choisir': (R_TOPGUN_DV, True)}}),
    ('C2-web-imax-ne-bloque-pas-le-remux', 'c2_edition_ordre', WEB_IMAX, {'actif': {'a_choisir': (R_CINEMA_REMUX, True), 'candidat': (R_CINEMA_REMUX, False)}}),
    ('C2-web-imax-contre-web-cinema-interdit', 'c2_edition_ordre', WEB_IMAX, {'actif': {'a_choisir': (R_CINE_WEB, False), 'candidat': (R_CINE_WEB, False)}}),
    ('C2-captain-marvel-pas-vers-web-imax', 'c2_edition_ordre', WEB1080, {
        'mesure': {'meilleur': (R_IMAX_WEB_DV_ATMOS, True)}, 'actif': {'meilleur': (R_IMAX_WEB_DV_ATMOS, False), 'a_choisir': (R_IMAX_WEB_DV_ATMOS, True)}}, B6A),
    ('C2-captain-marvel-web-2160-toujours', 'c2_edition_ordre', WEB1080, {'actif': {'meilleur': (R_WEB_DV_ATMOS, True)}}, B6A),
    ('C2-remux-imax-du-disque-reste-une-montee', 'c2_edition_ordre', REMUX_CINE, {'actif': {'meilleur': (R_IMAX_REMUX, True)}}, B6A),
    ('C2-special-edition-reconnue', 'c2_edition_ordre', SPECIAL, {'mesure': {'edition': 'cinema', 'candidat': (R_THEATRICAL, True)},
                                                                 'actif': {'edition': 'longue:specialedition', 'candidat': (R_THEATRICAL, False)}}),
    ('C2-cinema-vers-special-a-choisir', 'c2_edition_ordre', REMUX_CINE, {'actif': {'candidat': (R_SPECIAL, False), 'a_choisir': (R_SPECIAL, True)}}, B6A),
    ('C2-reponse3-remux-devant-imax-streaming', 'c2_remux_devant_imax_streaming', WEB_IMAX, {
        'coupe': {'candidat': (R_CINEMA_REMUX, False)}, 'actif': {'meilleur': (R_CINEMA_REMUX, True)}}, C2A),
    ('C2-reponse3-jamais-vers-web-cinema', 'c2_remux_devant_imax_streaming', WEB_IMAX, {'actif': {'candidat': (R_CINE_WEB, False)}}, C2A),
    # E5 / E6 : le Dolby Vision pesé selon le master ; P8 -> MEL jamais seul
    ('C3-hybride-gain-de-son-reste', 'c3_dv_selon_master', HDR10_TRUEHD, {'mesure': {'meilleur': (R_P8_ATMOS, True)}, 'actif': {'meilleur': (R_P8_ATMOS, True)}}),
    ('C3-hybride-meme-son-sans-confiance', 'c3_dv_selon_master', HDR10_ATMOS, {'mesure': {'meilleur': (R_P8_ATMOS, True)}, 'actif': {'meilleur': (R_P8_ATMOS, False), 'a_choisir': (R_P8_ATMOS, True)}}),
    ('C3-hybride-confiance-master-1000', 'c3_dv_selon_master', HDR10_M1000, {'actif': {'meilleur': (R_HYB_ATMOS_CONF, False)}}, {}, {'groupes': ['CONFIANT']}),
    ('C3-hybride-confiance-master-4000', 'c3_dv_selon_master', HDR10_M4000, {'actif': {'meilleur': (R_HYB_ATMOS_CONF, True)}}, {}, {'groupes': ['CONFIANT']}),
    ('C3-hybride-master-4000-sans-confiance', 'c3_dv_selon_master', HDR10_M4000, {'actif': {'meilleur': (R_HYB_ATMOS_CONF, False)}}),
    ('C3-p8-vers-mel-meme-son', 'c3_dv_selon_master', P8_ATMOS, {'mesure': {'meilleur': (R_MEL_ATMOS, True)}, 'actif': {'meilleur': (R_MEL_ATMOS, False)}}),
    ('C3-p8-vers-mel-avec-gain-de-son', 'c3_dv_selon_master', P8_DDP, {'actif': {'meilleur': (R_MEL_ATMOS, True)}}),
    ('C3-hdr10-vers-p7-du-disque', 'c3_dv_selon_master', HDR10_ATMOS, {'actif': {'meilleur': (R_P7NP_ATMOS, True)}}),
]
# E4 / E8 : lecture des noms (rang de son), même lecture dans reference.son ; (id, mode c4_noms_son, mode c4_noms_son_hausse, titre, rang attendu)
CAS_NOMS_SON = [
    ('C4-dtsx-web-coupe', 'mesure', 'coupe', 'Film.IMAX.Enhanced.2160p.DSNP.WEB-DL.DV.DTS-X.5.1-QPTEST', 5),
    ('C4-dtsx-web-avec-perte', 'actif', 'coupe', 'Film.IMAX.Enhanced.2160p.DSNP.WEB-DL.DV.DTS-X.5.1-QPTEST', 2),
    ('C4-dtsx-disque-inchange', 'actif', 'coupe', 'Film.2160p.UHD.BluRay.REMUX.DTS-X.7.1-QPTEST', 5),
    ('C4-truehd-plus-ddp-atmos', 'actif', 'coupe', 'Film.2160p.UHD.BluRay.REMUX.TrueHD.5.1.DDP.5.1.Atmos-QPTEST', 4),
    ('C4-truehd-atmos-plus-ddp', 'actif', 'coupe', 'Film.2160p.UHD.BluRay.REMUX.TrueHD.Atmos.7.1.DDP.5.1-QPTEST', 6),
    ('C4-ddpa-sans-hausse', 'actif', 'coupe', 'Film.2160p.WEB-DL.DDPA5.1.H.265-QPTEST', 1),
    ('C4-ddpa-hausse', 'actif', 'actif', 'Film.2160p.WEB-DL.DDPA5.1.H.265-QPTEST', 2),
    ('C4-atmos-seul-remux-hausse', 'actif', 'actif', 'Film.2160p.UHD.BluRay.REMUX.HDR.Atmos.7.1-QPTEST', 6),
]
# E2 : montages reconnus (c2_edition_ordre actif) ; (nom, édition attendue)
CAS_MONTAGES = [('Aliens.1986.Special.Edition.2160p', 'longue:specialedition'), ('Apocalypse.Now.Redux.2160p', 'longue:redux'),
                ('Alien3.1992.Assembly.Cut.2160p', 'longue:assemblycut'), ('X-Men.Days.of.Future.Past.Rogue.Cut.2160p', 'longue:roguecut'),
                ('Film.Alternate.Cut.2160p', 'longue:alternatecut'), ('The.Hateful.Eight.Roadshow.2160p', 'longue:roadshow'),
                ('Aliens.1986.Theatrical.2160p', 'cinema')]

# (id, règle, film, {mode: attendu}) ; attendu : clés 'tier', 'audio', 'tags' (inclus), 'sans_tags', 'meilleur' (release, bool), 'candidat' (release, bool)
CAS = [
    ('B1-dessin-anime-multi', 'b1_son_servi', DESSIN, {
        'coupe': {'audio': 6, 'meilleur': (R_MULTI_ATMOS, False)},
        'mesure': {'audio': 6, 'audio_servi': 1, 'meilleur': (R_MULTI_ATMOS, False)},
        # actif : la VF servie aux Enfants est de l'AC3 (1) ; la release MULTi ne dit pas le codec de SA VF -> pas de faux gain de son
        'actif': {'audio': 1, 'meilleur': (R_MULTI_ATMOS, False)}}),
    ('B1-vo-servie-avec-perte', 'b1_son_servi', VO_VF_SP, {
        'coupe': {'audio': 4, 'meilleur': (R_VO_MA, False)},
        'mesure': {'audio': 4, 'audio_servi': 1, 'meilleur': (R_VO_MA, False)},
        'actif': {'audio': 1, 'meilleur': (R_VO_MA, True)}}),          # c'est l'effet voulu de B-1 (et la raison de l'accord demandé)
    ('B2-faux-remux-mesure', 'b2_faux_remux', FAUX, {
        'coupe': {'tier': 70.0, 'sans_tags': {'remux-nom-trompeur'}},
        'mesure': {'tier': 70.0, 'faux_remux': True, 'sans_tags': {'remux-nom-trompeur'}},
        'actif': {'tier': 49.0, 'tags': {'remux-nom-trompeur'}, 'meilleur': (R_CINEMA_REMUX, True)}}),
    ('B3-hdr-8-bits', 'b3_hdr_douteux', HDR8, {
        'coupe': {'tier': 49.0},
        'mesure': {'tier': 49.0, 'hdr_douteux': True, 'sans_tags': {'hdr-douteux'}},
        'actif': {'tier': 43.0, 'tags': {'hdr-douteux'}}}),
    ('B6-garde-edition-longue', 'b6_garde_edition', LONGUE, {
        'coupe': {'candidat': (R_CINEMA_REMUX, True)},
        'actif': {'candidat': (R_CINEMA_REMUX, False), 'edition': 'longue:extended'}}),
    ('B6-garde-edition-imax', 'b6_garde_edition', CINEMA, {
        'coupe': {'candidat': (R_IMAX_REMUX, True)},
        'actif': {'candidat': (R_IMAX_REMUX, False), 'edition': 'cinema'}}),
    ('B6-remux-imax-devant-remux', 'b6_editions', REMUX_CINE, {
        'mesure': {'candidat': (R_IMAX_REMUX, False)},                      # garde seule : une autre édition n'est pas proposée
        'actif': {'meilleur': (R_IMAX_REMUX, True)}}),
    ('B6-web-imax-devant-web', 'b6_editions', WEB_CINE, {        # B-6 seule (c2 en mesure) ; avec c2 actif (défaut) : « à choisir » (cas C2)
        'mesure': {'meilleur': (R_IMAX_WEB, False)}, 'actif': {'meilleur': (R_IMAX_WEB, True)}}, {'c2_edition_ordre': 'mesure'}),
    ('B6-web-imax-jamais-devant-remux', 'b6_editions', REMUX_CINE, {
        'mesure': {'meilleur': (R_IMAX_WEB_DV, False)}, 'actif': {'meilleur': (R_IMAX_WEB_DV, False)}}),
    ('B6-imax-sans-perdre-le-son', 'b6_editions', REMUX_CINE_ATMOS, {'actif': {'meilleur': (R_IMAX_REMUX, False)}}),
    ('B6-faux-imax-239', 'b6_editions', FAUX_IMAX, {'mesure': {'faux_imax': True}, 'actif': {'faux_imax': True}}),
    ('B6-vrai-imax-190', 'b6_editions', VRAI_IMAX, {'actif': {'faux_imax': None, 'cadre': 1.9}}),
    ('B6-jamais-imax-vers-cinema', 'b6_editions', VRAI_IMAX, {
        'mesure': {'candidat': (R_CINEMA_REMUX, False)}, 'actif': {'candidat': (R_CINEMA_REMUX, False)}}),
    ('B6-remux-longue-devant-remux-cinema', 'b6_editions', REMUX_CINE, {
        'mesure': {'candidat': (R_LONGUE_REMUX, False)}, 'actif': {'meilleur': (R_LONGUE_REMUX, True)}}),
    ('B6-longue-web-jamais-devant-remux-cinema', 'b6_editions', REMUX_CINE, {'actif': {'meilleur': (R_LONGUE_WEB, False)}}),
    ('B6-longue-toujours-protegee', 'b6_editions', LONGUE, {
        'mesure': {'candidat': (R_CINEMA_REMUX, False)}, 'actif': {'candidat': (R_CINEMA_REMUX, False)}}),
    ('B6-longue-contre-imax-a-choisir', 'b6_editions', LONGUE, {
        'mesure': {'candidat': (R_IMAX_REMUX, False)}, 'actif': {'candidat': (R_IMAX_REMUX, False)}}),
    ('B6-imax-contre-imax-longue-a-choisir', 'b6_editions', VRAI_IMAX, {'actif': {'candidat': (R_IMAX_LONGUE, False)}}),
    ('B6-open-matte-pas-un-imax', 'b6_editions', REMUX_CINE, {
        'mesure': {'candidat': (R_OPEN_MATTE, False)}, 'actif': {'candidat': (R_OPEN_MATTE, False)}}),
    ('B6-web-cinema-ne-remplace-pas-web-imax', 'b6_editions', WEB_IMAX, {'actif': {'candidat': (R_CINE_WEB, False)}}),
    # ---- non-régression (plan 09, « déjà en place ») : même résultat dans TOUS les modes de toutes les règles
    ('NR-fel-jamais-remplace-par-p8', '*', FEL, {'*': {'tier': 100.0, 'meilleur': (R_P8_ATMOS, False)}}),
    ('NR-mel-contre-p7-non-precise', '*', MEL, {'*': {'tier': 90.0, 'meilleur': (R_P7NP, False)}}),
    ('NR-mel-contre-p7-non-precise-son', '*', MEL, {'*': {'meilleur': (R_P7NP_ATMOS, True)}}),
    ('NR-av1-refuse', '*', CINEMA, {'*': {'candidat': (R_AV1, False)}}),
    ('NR-allegee-refusee', '*', CINEMA, {'*': {'candidat': (R_ALLEGEE, False)}}),
] + CAS_AUDIT
# B-4 : dépend d'une constante calculée au chargement (SEUIL_REMUX) : cas jugés par qualite_effective avec les deux seuils
CAS_B4 = [('B4-unknown-42-mbits', INCONNU42, {45.0: 'Unknown', 40.0: 'Remux-2160p'})]
# B-7 et « sans perte avant canaux » : rangs de son
CAS_SON = [
    ('B7-coupe-dtsx-devant-truehd', False, ['DTS-X'], ['TrueHD'], True),
    ('B7-actif-truehd-devant-dtsx', True, ['TrueHD'], ['DTS-X'], True),
    ('B7-actif-dtsx-egal-dtshdma', True, ['DTS-X'], ['DTS-HD MA'], None),
    ('B7-actif-dtshdma-pcm-devant-ddp-atmos', True, ['DTS-HD MA'], ['EAC3 Atmos'], True),
    ('NR-sans-perte-avant-canaux', False, ['DTS-HD MA'], ['EAC3'], True),
]


def jouer(Q):
    """-> (nombre de vérifications, défauts [texte])."""
    db = sqlite3.connect(':memory:'); db.row_factory = sqlite3.Row
    db.execute(SONDE); db.executemany('INSERT INTO sonde VALUES (?,?,?,?,?,?,?,?,?,?)', SONDES)
    anc = (dict(Q.REGLES_V2_FORCE), dict(Q.SOURCES_V2), Q.SECOURS_SANS_DTS_FORCE)
    Q.SOURCES_V2.update(pistes=PISTES, fiches=FICHES)
    n, defauts = 0, []
    regles = list(Q.REGLES_V2_DEFAUT)
    try:
        for cas in CAS:
            ident, regle, f, attendus = cas[:4]
            avec = cas[4] if len(cas) > 4 else {}
            Q.HYBRIDES_CONFIANCE_FORCE = cas[5] if len(cas) > 5 else {}
            combinaisons = []
            if regle == '*':
                for r in regles:
                    for mode in ('coupe', 'mesure', 'actif'):
                        combinaisons.append(({r: mode}, attendus['*'], f'{r}={mode}'))
                combinaisons.append(({r: 'actif' for r in regles}, attendus['*'], 'toutes actives'))
            else:
                for mode, att in attendus.items():
                    combinaisons.append(({regle: mode}, att, f'{regle}={mode}'))
            for force, att, lib in combinaisons:
                Q.REGLES_V2_FORCE.clear(); Q.REGLES_V2_FORCE.update(Q.REGLES_V2_DEFAUT); Q.REGLES_V2_FORCE.update(avec); Q.REGLES_V2_FORCE.update(force)   # indépendant de regles-v2.json
                e = Q.etat_film(db, f)
                for cle in ('tier', 'audio', 'audio_servi', 'faux_remux', 'hdr_douteux', 'edition', 'faux_imax', 'cadre'):
                    if cle in att:
                        n += 1
                        if e.get(cle) != att[cle]:
                            defauts.append(f'{ident} [{lib}] {cle} = {e.get(cle)!r}, attendu {att[cle]!r}')
                tags = Q.etiquettes_voulues(e)
                for t in att.get('tags', ()):
                    n += 1
                    if t not in tags: defauts.append(f'{ident} [{lib}] étiquette {t} absente')
                for t in att.get('sans_tags', ()):
                    n += 1
                    if t in tags: defauts.append(f'{ident} [{lib}] étiquette {t} posée à tort')
                for cle in ('meilleur', 'candidat', 'a_choisir'):
                    if cle in att:
                        r, voulu = att[cle]
                        cands = Q.candidats(f, e, [r])
                        if cle == 'a_choisir':      # « à choisir » : édition écartée et notée, ou gain refusé par une garde (son, Dolby Vision)
                            obtenu = bool(Q.DERNIERS_A_CHOISIR) or bool(cands and Q.verdict_remplacement(cands[0], e)[0] == 'a-choisir')
                        else:
                            obtenu = bool(cands) if cle == 'candidat' else bool(cands and Q.meilleur_que(cands[0], e))
                        n += 1
                        if obtenu != voulu:
                            defauts.append(f'{ident} [{lib}] {cle} {r["title"][:50]} = {obtenu}, attendu {voulu}')
        Q.HYBRIDES_CONFIANCE_FORCE = None
        import reference as R
        for ident, m4, m4h, titre, voulu in CAS_NOMS_SON:
            Q.REGLES_V2_FORCE.clear(); Q.REGLES_V2_FORCE.update(Q.REGLES_V2_DEFAUT); Q.REGLES_V2_FORCE.update(c4_noms_son=m4, c4_noms_son_hausse=m4h)
            n += 1
            obtenu = Q.rang_audio_release(titre)
            if obtenu != voulu: defauts.append(f'{ident} : rang {obtenu}, attendu {voulu}')
            if not ident.endswith('sans-hausse'):   # même lecture (la référence lit déjà « DDPA » en DD+ Atmos : qualite_lib la rejoint au lot 2) dans la référence (classe : 4 objets sans perte, 3 sans perte, 2 objets avec perte, 1 avec perte)
                n += 1
                cl = R.analyser(titre)['son'][0]
                attendu_cl = {6: 4, 5: 4, 4: 3, 3: 3, 2: 2, 1: 1}[voulu]
                if cl != attendu_cl: defauts.append(f'{ident} : référence classe {cl}, attendu {attendu_cl}')
        for nom, voulu in CAS_MONTAGES:
            Q.REGLES_V2_FORCE.clear(); Q.REGLES_V2_FORCE.update(Q.REGLES_V2_DEFAUT); Q.REGLES_V2_FORCE.update(c2_edition_ordre='actif')
            n += 1
            if Q.edition_fine(nom) != voulu: defauts.append(f'C2-montage {nom} : {Q.edition_fine(nom)}, attendu {voulu}')
        Q.REGLES_V2_FORCE.clear()
        for ident, f, att in CAS_B4:
            mf = f['movieFile']; mi = mf['mediaInfo']
            for seuil, voulu in att.items():
                ancien = Q.SEUIL_REMUX[2160]; Q.SEUIL_REMUX[2160] = seuil
                try:
                    obtenu = Q.qualite_effective('Unknown', 2160, mf['size'], mi['runTime'])
                finally:
                    Q.SEUIL_REMUX[2160] = ancien
                n += 1
                if obtenu != voulu: defauts.append(f'{ident} [seuil {seuil}] {obtenu}, attendu {voulu}')
        for ident, sans_dts, a, b, a_devant in CAS_SON:
            ra, rb = Q.rang_audio(a, sans_dts=sans_dts), Q.rang_audio(b, sans_dts=sans_dts)
            n += 1
            if (a_devant is None and ra != rb) or (a_devant and not ra > rb):
                defauts.append(f'{ident} : {a} {ra} / {b} {rb}')
    finally:
        Q.REGLES_V2_FORCE.clear(); Q.REGLES_V2_FORCE.update(anc[0]); Q.SOURCES_V2.clear(); Q.SOURCES_V2.update(anc[1])
        Q.SECOURS_SANS_DTS_FORCE = anc[2]; Q.HYBRIDES_CONFIANCE_FORCE = None
    return n, defauts
