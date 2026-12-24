"""Banc de classement (qualite-preuve-20261223) : noms de release réalistes, rangés à la main du MEILLEUR au moins bon selon la
référence de jmorin (reference.py). Chaque groupe vise un titre réel de la médiathèque (pour que « langue originale » ait un sens)
et les profils qui le servent. Les noms marqués « refus » doivent être REJETÉS par Radarr/Sonarr (score sous le minimum).
Ajouter un cas : un nom par ligne, à sa place dans l'ordre ; relancer banc-classement.py --verifier-reference."""

G = 'QPTEST'   # groupe neutre inconnu (ni bonus ni « No-RlsGroup » : « NOGRP » est puni par TRaSH), pour isoler la dimension testée

GROUPES = [
    # ---------------------------------------------------------------- A. image, source, son (film VO, Dune 2e partie)
    dict(id='A-image-source-son', service='radarr', titre='Dune Part Two 2024', type='vo', profils=[7, 9], noms=[
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.P7.FEL.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.P7.FEL.HDR.HEVC.TrueHD.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.FEL.HDR.HEVC.DTS-HD.MA.5.1-{G}',
        'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-FraMeSToR',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.P7.MEL.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.Hybrid.DV.HDR10.HEVC.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.P8.HDR10.HEVC.DTS-HD.MA.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR10Plus.HEVC.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR.HEVC.DTS-HD.MA.5.1-{G}',
        f'Dune.Part.Two.2024.2160p.BluRay.DV.HDR.x265.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.AMZN.WEB-DL.DV.HDR10.DDP5.1.Atmos.H.265-{G}',
        f'Dune.Part.Two.2024.2160p.MA.WEB-DL.DV.DDP5.1.Atmos.H.265-{G}',
        f'Dune.Part.Two.2024.2160p.BluRay.HDR10.x265.DTS-HD.MA.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.WEB-DL.HDR10.DDP5.1.H.265-{G}',
        f'Dune.Part.Two.2024.2160p.WEBRip.HDR10.DDP5.1.x265-{G}',
        f'Dune.Part.Two.2024.1080p.BluRay.REMUX.AVC.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.1080p.BluRay.x264.DTS-HD.MA.7.1-{G}',
        f'Dune.Part.Two.2024.1080p.AMZN.WEB-DL.DDP5.1.H.264-{G}',
        f'Dune.Part.Two.2024.720p.BluRay.x264.DTS-{G}',
    ]),
    # ---------------------------------------------------------------- B. l'image avant le son et avant le groupe
    dict(id='B-image-avant-son-et-groupe', service='radarr', titre='Dune Part Two 2024', type='vo', profils=[7, 9], noms=[
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.FEL.HDR.HEVC.TrueHD.7.1-{G}',
        'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.MEL.HDR.HEVC.TrueHD.Atmos.7.1-FraMeSToR',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.P8.HDR10.HEVC.DD+.5.1-{G}',
        'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR10.HEVC.TrueHD.Atmos.7.1-FraMeSToR',
        f'Dune.Part.Two.2024.2160p.WEB-DL.DV.HDR10.DDP5.1.H.265-{G}',
        'Dune.Part.Two.2024.2160p.BluRay.HDR10.x265.TrueHD.Atmos.7.1-DON',
    ]),
    # ---------------------------------------------------------------- C. remux contre encode de très haut débit (tailles réelles)
    dict(id='C-remux-contre-encode-haut-debit', service='radarr', titre='Dune Part Two 2024', type='vo', profils=[7, 9], noms=[
        (f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR.HEVC.DTS-HD.MA.5.1-{G}', 62e9),
        ('Dune.Part.Two.2024.2160p.BluRay.DV.HDR.x265.TrueHD.Atmos.7.1-DON', 41e9),
        (f'Dune.Part.Two.2024.2160p.BluRay.HDR.x265.DTS-HD.MA.5.1-{G}', 34e9),
        (f'Dune.Part.Two.2024.2160p.BluRay.HDR.x265.DTS-HD.MA.5.1-{G}', 14e9),
    ]),
    # ---------------------------------------------------------------- C2. home-cinema-v2-20261224, B-5 : deux remux du même disque ont la même
    # vidéo ; la taille ne dit que le nombre de pistes audio : elle ne départage JAMAIS deux remux (ordre écrit : le plus petit d'abord, égalité
    # attendue). Entre deux encodes, le plus gros débit passe devant (cas C).
    dict(id='C2-B5-remux-taille-egale', service='radarr', titre='Dune Part Two 2024', type='vo', profils=[7], noms=[
        (f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR.HEVC.TrueHD.Atmos.7.1-{G}', 58e9),
        (f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR.HEVC.TrueHD.Atmos.7.1-{G}', 71e9),
        (f'Dune.Part.Two.2024.2160p.BluRay.HDR.x265.TrueHD.Atmos.7.1-{G}', 40e9),
        (f'Dune.Part.Two.2024.2160p.BluRay.HDR.x265.TrueHD.Atmos.7.1-{G}', 22e9),
    ]),
    # ---------------------------------------------------------------- C3. B-7 endormie (interrupteur coupé) : l'ordre du son reste celui de jmorin ;
    # HDR10+ = HDR10 (non-régression).
    dict(id='C3-B7-son-et-hdr10plus', service='radarr', titre='Dune Part Two 2024', type='vo', profils=[7], noms=[
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR10Plus.HEVC.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR.HEVC.DTS-X.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR10.HEVC.TrueHD.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR10Plus.HEVC.DTS-HD.MA.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR.HEVC.DTS-HD.MA.5.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR.HEVC.DDP.5.1.Atmos-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR.HEVC.DTS.5.1-{G}',
    ]),
    # ---------------------------------------------------------------- D. langues à qualité égale (film VO)
    dict(id='D-langue-qualite-egale', service='radarr', titre='Dune Part Two 2024', type='vo', profils=[7, 9], noms=[
        f'Dune.Part.Two.2024.MULTi.VFF.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.VOSTFR.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.MULTi.VFQ.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.FRENCH.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
    ]),
    # ---------------------------------------------------------------- E. arbitrages langue / qualité (comptés à part : décision jmorin)
    dict(id='E-arbitrage-langue-qualite', service='radarr', titre='Dune Part Two 2024', type='vo', profils=[7], noms=[
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.P8.HDR10.HEVC.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.MULTi.VFF.2160p.UHD.BluRay.REMUX.HDR10.HEVC.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.FRENCH.2160p.UHD.BluRay.REMUX.HDR10.HEVC.DTS-HD.MA.5.1-{G}',
        f'Dune.Part.Two.2024.MULTi.VFF.2160p.WEB-DL.DV.HDR10.DDP5.1.Atmos.H.265-{G}',
    ]),
    # ---------------------------------------------------------------- F. pièges d'écriture et refus
    dict(id='F-pieges-ecriture', service='radarr', titre='Dune Part Two 2024', type='vo', profils=[7], noms=[
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.HDR.DV.Profile.7.FEL.TrueHD.Atmos.7.1-{G}',
        f'Dune Part Two 2024 2160p UHD BluRay REMUX DoVi FEL HDR10 TrueHD 7.1 Atmos-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.HDR10.DTS-HD.MA.7.1-{G}',
        f'Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.Hybrid.DV.P7.MEL.HDR10.TrueHD.Atmos.7.1-{G}',
        f'Dune.Part.Two.2024.MULTi.VFF.2160p.UHD.BluRay.REMUX.CUSTOM.HEVC.HDR.DV.TrueHD.Atmos.7.1-{G}',
        'Dune.Part.Two.2024.MULTI.VF2.2160p.UHD.BluRay.Remux.DV.HDR.DTS.HD.MA.7.1.HEVC-HYPERION',   # DV ajouté par le groupe : P8 (épreuve du 23/12)
        f'Dune.Part.Two.2024.2160p.WEB-DL.DV.P5.DDP5.1.Atmos.H.265-{G}',
        f'Dune.Part.Two.2024.2160p.WEB-DL.HDR10Plus.DDP5.1.Atmos.H.265-{G}',
        ('Dune.Part.Two.2024.2160p.BluRay.x265.10bit.HDR.TrueHD.Atmos.7.1-YIFY', 'refus'),
        (f'Dune.Part.Two.2024.COMPLETE.UHD.BLURAY-{G}', 'refus'),
        (f'Dune.Part.Two.2024.MULTi.VFF.2160p.4KLight.DV.HDR10.BluRay.DDP.7.1.x265-{G}', 'refus'),   # version allégée
        (f'Dune.Part.Two.2024.MULTi.VFF.1080p.BluRay.HDLight.AC3.5.1.x265-{G}', 'refus'),
        (f'Dune.Part.Two.2024.2160p.WEB-DL.AV1.DDP5.1.Atmos-{G}', 'refus'),
        (f'Dune.Part.Two.2024.2160p.Upscaled.WEB-DL.SDR.DDP5.1.x265-{G}', 'refus'),
        (f'Dune.Part.Two.2024.3D.1080p.BluRay.Half-SBS.x264.DTS-{G}', 'refus'),
    ]),
    # ---------------------------------------------------------------- G. film français (VF = VO)
    dict(id='G-film-francais', service='radarr', titre='Au bout des doigts 2018', type='fr', profils=[7, 9], noms=[
        f'Au.Bout.Des.Doigts.2018.FRENCH.2160p.UHD.BluRay.REMUX.HDR.HEVC.DTS-HD.MA.5.1-{G}',
        f'Au.Bout.Des.Doigts.2018.FRENCH.2160p.WEB-DL.DV.HDR.DDP5.1.H.265-{G}',
        f'Au.Bout.Des.Doigts.2018.MULTi.2160p.WEB-DL.HDR.DDP5.1.H.265-{G}',
        f'Au.Bout.Des.Doigts.2018.FRENCH.1080p.BluRay.REMUX.AVC.DTS-HD.MA.5.1-{G}',
        f'Au.Bout.Des.Doigts.2018.FRENCH.1080p.BluRay.x264.DTS-HD.MA.5.1-{G}',
        f'Au.Bout.Des.Doigts.2018.FRENCH.1080p.WEB-DL.DD5.1.H.264-{G}',
    ]),
    # ---------------------------------------------------------------- H. dessin animé occidental (MULTi voulu)
    dict(id='H-dessin-anime', service='radarr', titre="A Bug's Life 1998", type='dessin', profils=[11], noms=[
        f'A.Bugs.Life.1998.MULTi.VFF.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
        f'A.Bugs.Life.1998.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
        f'A.Bugs.Life.1998.FRENCH.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
        f'A.Bugs.Life.1998.MULTi.VFF.2160p.UHD.BluRay.REMUX.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
        f'A.Bugs.Life.1998.MULTi.VFF.2160p.DSNP.WEB-DL.DV.HDR.DDP5.1.Atmos.H.265-{G}',
        f'A.Bugs.Life.1998.2160p.DSNP.WEB-DL.DV.HDR.DDP5.1.Atmos.H.265-{G}',
        f'A.Bugs.Life.1998.MULTi.VFF.1080p.BluRay.REMUX.AVC.DTS-HD.MA.5.1-{G}',
        f'A.Bugs.Life.1998.MULTi.VFF.1080p.BluRay.x264.AC3.5.1-{G}',
    ]),
    # ---------------------------------------------------------------- I. film d'animation japonais
    dict(id='I-anime-film', service='radarr', titre="Howl's Moving Castle 2004", type='anime', profils=[12, 7], noms=[
        f'Howls.Moving.Castle.2004.MULTi.2160p.UHD.BluRay.REMUX.HDR.HEVC.DTS-HD.MA.5.1-{G}',
        f'Howls.Moving.Castle.2004.MULTi.1080p.BluRay.REMUX.AVC.DTS-HD.MA.5.1-{G}',
        f'Howls.Moving.Castle.2004.VOSTFR.1080p.BluRay.x264.FLAC.2.0-{G}',
        f'Howls.Moving.Castle.2004.1080p.BluRay.x264.FLAC.2.0-{G}',
        f'Howls.Moving.Castle.2004.FRENCH.1080p.BluRay.x264.AC3.5.1-{G}',
        f'Howls.Moving.Castle.2004.1080p.WEB-DL.AAC.2.0.H.264-{G}',
        f'Howls.Moving.Castle.2004.720p.BluRay.x264.AC3-{G}',
    ]),
    # ---------------------------------------------------------------- J. série VO récente (Sonarr)
    dict(id='J-serie-vo', service='sonarr', titre='House of the Dragon', type='vo', profils=[13, 7], noms=[
        f'House.of.the.Dragon.S01.2160p.UHD.BluRay.REMUX.DV.P7.FEL.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
        f'House.of.the.Dragon.S01.2160p.UHD.BluRay.REMUX.HDR.HEVC.TrueHD.Atmos.7.1-{G}',
        f'House.of.the.Dragon.S01.2160p.BluRay.DV.HDR.x265.TrueHD.Atmos.7.1-{G}',
        f'House.of.the.Dragon.S01.2160p.MAX.WEB-DL.DV.HDR10.DDP5.1.Atmos.H.265-{G}',
        f'House.of.the.Dragon.S01.2160p.MAX.WEB-DL.DV.DDP5.1.Atmos.H.265-{G}',
        f'House.of.the.Dragon.S01.2160p.MAX.WEB-DL.HDR10.DDP5.1.Atmos.H.265-{G}',
        f'House.of.the.Dragon.S01.2160p.WEBRip.HDR10.DDP5.1.x265-{G}',
        f'House.of.the.Dragon.S01.1080p.BluRay.REMUX.AVC.TrueHD.Atmos.7.1-{G}',
        f'House.of.the.Dragon.S01.1080p.BluRay.x264.DTS-HD.MA.7.1-{G}',
        f'House.of.the.Dragon.S01.1080p.MAX.WEB-DL.DDP5.1.Atmos.H.264-{G}',
        f'House.of.the.Dragon.S01.720p.MAX.WEB-DL.DDP5.1.H.264-{G}',
    ]),
    dict(id='K-serie-vo-langue', service='sonarr', titre='House of the Dragon', type='vo', profils=[13, 7], noms=[
        f'House.of.the.Dragon.S01.MULTi.VFF.2160p.MAX.WEB-DL.DV.HDR10.DDP5.1.Atmos.H.265-{G}',
        f'House.of.the.Dragon.S01.2160p.MAX.WEB-DL.DV.HDR10.DDP5.1.Atmos.H.265-{G}',
        f'House.of.the.Dragon.S01.FRENCH.2160p.MAX.WEB-DL.DV.HDR10.DDP5.1.Atmos.H.265-{G}',
        (f'House.of.the.Dragon.S01.2160p.MAX.WEB-DL.AV1.DDP5.1-{G}', 'refus'),
    ]),
    # ---------------------------------------------------------------- L. série d'animation japonaise (Sonarr, profil Anime)
    dict(id='L-serie-anime', service='sonarr', titre='Attack on Titan', type='anime', profils=[9], noms=[
        f'Attack.on.Titan.S01.MULTi.1080p.BluRay.REMUX.AVC.TrueHD.5.1-{G}',
        f'Attack.on.Titan.S01.VOSTFR.1080p.BluRay.x264.FLAC.2.0-{G}',
        f'Attack.on.Titan.S01.1080p.BluRay.x264.FLAC.2.0-{G}',
        f'Attack.on.Titan.S01.1080p.CR.WEB-DL.AAC2.0.H.264-{G}',
        f'Attack.on.Titan.S01.FRENCH.1080p.CR.WEB-DL.AAC2.0.H.264-{G}',
        f'Attack.on.Titan.S01.720p.BluRay.x264.FLAC.2.0-{G}',
    ]),
    # ---------------------------------------------------------------- M. série en 1080p montante (profil 14) et série ancienne
    dict(id='M-serie-ancienne', service='sonarr', titre='Lost', type='vo', profils=[14, 7], noms=[
        f'Lost.S01.2160p.UHD.BluRay.REMUX.HDR.HEVC.DTS-HD.MA.5.1-{G}',
        f'Lost.S01.1080p.BluRay.REMUX.AVC.DTS-HD.MA.5.1-{G}',
        f'Lost.S01.1080p.BluRay.x264.DTS-HD.MA.5.1-{G}',
        f'Lost.S01.MULTi.1080p.BluRay.x264.AC3.5.1-{G}',
        f'Lost.S01.1080p.AMZN.WEB-DL.DDP5.1.H.264-{G}',
        f'Lost.S01.720p.BluRay.x264.DTS-{G}',
        f'Lost.S01.DVDRip.XviD.AC3-{G}',
    ]),
]
