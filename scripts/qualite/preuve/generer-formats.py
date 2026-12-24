#!/usr/bin/env python3
"""Génère les formats personnalisés locaux de Recyclarr (qualite-preuve-20261223) : config/recyclarr/custom-formats/ et custom-formats-sonarr/.
trash_id = md5(« media-qualite-<clé> »). Après génération : chown -R media:media config/recyclarr ; docker exec media-recyclarr recyclarr sync
(un nouveau « resource provider » de settings.yml demande docker restart media-recyclarr). Usage : python3 -I generer-formats.py --appliquer"""
import sys
if '--appliquer' not in sys.argv:
    print(__doc__); sys.exit(2)
import hashlib, json, os
DV = r'\b(dv|dovi|dolby[ ._]?v(ision)?)\b'
FEL = r'\b(FEL|dual[ ._-]?layer|full[ ._-]?enhancement)\b'
MEL = r'\b(MEL|minimal[ ._-]?enhancement)\b'
P7 = r'\b(p|profile)[ ._-]?7(\.[0-9])?\b'
P8 = r'\b(p|profile)[ ._-]?8(\.[0-9])?\b'
P5 = r'\b(p|profile)[ ._-]?5(\.[0-9])?\b'
HYB = r'\bhybrid(\b|\d)'
HDR = r'\b(HDR(10)?|HDR10(\+|P(lus)?)|HLG|PQ)(\b|\+)'
def t(nom, rx, neg=False): return {'name': nom, 'implementation': 'ReleaseTitleSpecification', 'negate': neg, 'required': True, 'fields': {'value': rx}}
def g(nom, rx, neg=False): return {'name': nom, 'implementation': 'ReleaseGroupSpecification', 'negate': neg, 'required': True, 'fields': {'value': rx}}
def src(nom, v, neg=False, req=True): return {'name': nom, 'implementation': 'SourceSpecification', 'negate': neg, 'required': req, 'fields': {'value': v}}
def mod(nom, v, neg=False): return {'name': nom, 'implementation': 'QualityModifierSpecification', 'negate': neg, 'required': True, 'fields': {'value': v}}
SANS_PROFIL = [t('Pas FEL', FEL, True), t('Pas MEL', MEL, True), t('Pas P7', P7, True), t('Pas P8', P8, True), t('Pas P5', P5, True), t('Pas Hybrid', HYB, True)]
CUSTOM = r'(\bcustom\b|-(HYPERION|TMNL)\b)'   # qualite-preuve-20261223 : remux « DV » de ces groupes = DV ajoute (P8) : TMNL et HYPERION (Inception) lus P8 : DV ajouté
def cf(cle, nom, specs):
    return {'trash_id': hashlib.md5(('media-qualite-' + cle).encode()).hexdigest(), 'trash_scores': {'default': 0}, 'name': nom,
            'includeCustomFormatWhenRenaming': False, 'specifications': specs}
def ecrire(dossier, d, fic):
    os.makedirs(dossier, exist_ok=True)
    json.dump(d, open(os.path.join(dossier, fic), 'w'), indent=2, ensure_ascii=False); open(os.path.join(dossier, fic), 'a').write('\n')
    print(d['trash_id'], d['name'])

RAD = '/srv/media-stack/config/recyclarr/custom-formats'
# qualite-preuve-20261223 : DV P5 explicite = DV + P5, toutes sources (avant : hors WEB), sans profil plus fort
p5 = json.load(open(RAD + '/dv-p5-explicite.json'))
p5['specifications'] = [t('Profil 5', P5), t('Dolby Vision', DV), t('Pas FEL', FEL, True), t('Pas MEL', MEL, True), t('Pas P7', P7, True), t('Pas P8', P8, True)]
ecrire(RAD, p5, 'dv-p5-explicite.json')
ecrire(RAD, cf('dv-sans-profil-hdr', 'DV sans profil (repli HDR, hors remux)', [t('Dolby Vision', DV), t('Mention HDR', HDR), mod('Pas remux', 5, True)] + SANS_PROFIL), 'dv-sans-profil-hdr.json')
ecrire(RAD, cf('dv-sans-profil-remux', 'DV sans profil (remux du disque : P7 mesure)', [t('Dolby Vision', DV), mod('Remux', 5), t('Pas Custom', CUSTOM, True)] + SANS_PROFIL + [g('Pas FraMeSToR', r'\b(FraMeSToR)\b', True)]), 'dv-sans-profil-remux.json')
ecrire(RAD, cf('dv-sans-profil-custom', 'DV sans profil (remux Custom : P8 mesure)', [t('Dolby Vision', DV), mod('Remux', 5), t('Custom', CUSTOM)] + SANS_PROFIL), 'dv-sans-profil-custom.json')
ecrire(RAD, cf('dv-sans-repli', 'DV sans repli HDR (P5 probable)', [t('Dolby Vision', DV), t('Sans mention HDR', HDR, True), mod('Pas remux', 5, True)] + SANS_PROFIL), 'dv-sans-repli.json')
ecrire(RAD, cf('hdr10-sans-dv', 'HDR10 / HDR10+ (sans DV)', [t('HDR sans DV', r'^(?!.*\b(dv|dovi|dolby[ ._]?v(ision)?)\b)(?=.*(\b(HDR(10)?|HDR10(\+|P(lus)?)|HLG|PQ)(\b|\+)|\bFraMeSToR\b.*\b2160p\b|\b2160p\b.*\bFraMeSToR\b))')]), 'hdr10-sans-dv.json')
# qualite-preuve-20261223 : version allégée (HDLight, 4KLight, mHD, MiniHD) = refus (« jamais de version allégée », jmorin)
ALLEGEE = r'\b(hd|4k|fhd|uhd|web|1080p|720p)[ ._-]?light\b|\bmhd\b|\bmini[ ._-]?(hd|4k|1080p|720p)\b'
ecrire(RAD, cf('version-allegee', 'Version allegee (HDLight, 4KLight, mHD)', [t('Allegee', ALLEGEE)]), 'version-allegee.json')
ecrire(RAD, cf('source-encode', 'Source encode Blu-ray ou WEB-DL (pas WEBRip)', [src('Blu-ray', 9, req=False), src('WEB-DL', 7, req=False), mod('Pas remux', 5, True)]), 'source-encode.json')

# Sonarr : mêmes formats (source Sonarr : Web 3, WebRip 4, Bluray 6, BlurayRaw 7 = remux ; pas de « QualityModifier »)
SON = '/srv/media-stack/config/recyclarr/custom-formats-sonarr'
for fic in ('dv-p7-fel.json', 'dv-p7-mel.json', 'dv-p7-explicite.json', 'dv-p7-disque.json', 'dv-p8.json', 'dv-p8-hybride.json'):
    d = json.load(open(RAD + '/' + fic)); d['trash_id'] = hashlib.md5(('media-qualite-sonarr-' + fic).encode()).hexdigest()
    ecrire(SON, d, fic)
d = dict(p5); d['trash_id'] = hashlib.md5(b'media-qualite-sonarr-dv-p5-explicite.json').hexdigest(); ecrire(SON, d, 'dv-p5-explicite.json')
ecrire(SON, cf('sonarr-dv-sans-profil-hdr', 'DV sans profil (repli HDR, hors remux)', [t('Dolby Vision', DV), t('Mention HDR', HDR), src('Pas remux', 7, True)] + SANS_PROFIL), 'dv-sans-profil-hdr.json')
ecrire(SON, cf('sonarr-dv-sans-profil-remux', 'DV sans profil (remux du disque : P7 mesure)', [t('Dolby Vision', DV), src('Remux', 7), t('Pas Custom', CUSTOM, True)] + SANS_PROFIL + [g('Pas FraMeSToR', r'\b(FraMeSToR)\b', True)]), 'dv-sans-profil-remux.json')
ecrire(SON, cf('sonarr-dv-sans-profil-custom', 'DV sans profil (remux Custom : P8 mesure)', [t('Dolby Vision', DV), src('Remux', 7), t('Custom', CUSTOM)] + SANS_PROFIL), 'dv-sans-profil-custom.json')
ecrire(SON, cf('sonarr-dv-sans-repli', 'DV sans repli HDR (P5 probable)', [t('Dolby Vision', DV), t('Sans mention HDR', HDR, True), src('Pas remux', 7, True)] + SANS_PROFIL), 'dv-sans-repli.json')
ecrire(SON, cf('sonarr-hdr10-sans-dv', 'HDR10 / HDR10+ (sans DV)', [t('HDR sans DV', r'^(?!.*\b(dv|dovi|dolby[ ._]?v(ision)?)\b)(?=.*(\b(HDR(10)?|HDR10(\+|P(lus)?)|HLG|PQ)(\b|\+)|\bFraMeSToR\b.*\b2160p\b|\b2160p\b.*\bFraMeSToR\b))')]), 'hdr10-sans-dv.json')
ecrire(SON, cf('sonarr-version-allegee', 'Version allegee (HDLight, 4KLight, mHD)', [t('Allegee', ALLEGEE)]), 'version-allegee.json')
ecrire(SON, cf('sonarr-source-encode', 'Source encode Blu-ray ou WEB-DL (pas WEBRip)', [src('Blu-ray', 6, req=False), src('WEB-DL', 3, req=False)]), 'source-encode.json')
