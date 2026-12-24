#!/usr/bin/env python3
"""Tests HORS LIGNE du chantier bazarr-etiquettes-20261223 : langue ENTENDUE des pistes audio.

Couvre : scripts/langues_entendues.py (confiance, règle de prudence, fichier changé), scripts/ecoute-langues.py (choix des fichiers à
écouter, ordre, positions des extraits, verdict d'une piste, reprise de l'audit, copie et retour du fichier d'état), la décision de
profil de scripts/bazarr-profil-audio.py avec la langue entendue (cas réels : Fragile, Ratz, House, animé en VF, VF marquée « eng »)
et la table de scripts/pistes-audio.py (faux Radarr / Sonarr). Rien n'est lu ni écrit dans la vraie pile : aucun réseau, aucun Docker,
aucun service vocal (fausses fonctions), fichiers dans un dossier temporaire.
Section 5 bis (chantier bazarr-force-series-20261223) : séries en VF (seule ou + VO) sans « FR forcé » (profils 6 / 7), films inchangés.
Lancement : python3 -I ecoute-langues-test.py (code 0 = tout vert)."""
import importlib.util, json, os, shutil, sys, tempfile

sys.dont_write_bytecode = True
S = '/srv/media-stack/scripts'
sys.path.insert(0, S)
TMP = tempfile.mkdtemp(prefix='ecoute-langues-test-')


def charge(nom, chemin):
    sp = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


LE = charge('langues_entendues', S + '/langues_entendues.py')
sys.modules['langues_entendues'] = LE
LE.ETAT = TMP + '/etat/langues-entendues.json'          # jamais le vrai fichier d'état
EC = charge('ecoute_langues', S + '/ecoute-langues.py')
EC.LE = LE
EC.DOSSIER = TMP + '/etat'
EC.JOURNAL = TMP + '/etat/journal.log'
BP = charge('bazarr_profil_audio', S + '/bazarr-profil-audio.py')
BP.LE = LE

OK, KO = [], []


def verif(nom, cond, detail=''):
    (OK if cond else KO).append(nom)
    print(('  ok   ' if cond else '  ÉCHEC ') + nom + ('' if cond else '  ' + str(detail)))


def piste(n, langue, conf='haute', etiquette='und', accord='4/4'):
    return {'n': n, 'etiquette': etiquette, 'langue': langue, 'accord': accord, 'confiance': conf}


# ------------------------------------------------------------------ 1. module commun
print('1. langues_entendues : confiance et règle de prudence')
verif('4/4 : haute', LE.confiance(4, 4) == 'haute')
verif('3/4 : haute', LE.confiance(3, 4) == 'haute')
verif('3/3 : haute', LE.confiance(3, 3) == 'haute')
verif('2/2 : moyenne (trop peu d\'extraits parlés)', LE.confiance(2, 2) == 'moyenne')
verif('1/1 (écoute du 22/12) : basse', LE.confiance(1, 1) == 'basse')
verif('5/8 : basse (désaccord)', LE.confiance(5, 8) == 'basse')
verif('code3 : fr -> fre, French -> fre, en -> eng, ja -> jpn', [LE.code3(x) for x in ('fr', 'French', 'en', 'ja')] == ['fre', 'fre', 'eng', 'jpn'])
etat = {'/data/a.mkv': {'taille': 100, 'pistes': [piste(0, 'fre')]},
        '/data/b.mkv': {'taille': 100, 'pistes': [piste(0, 'fre'), piste(1, 'eng', 'moyenne')]},
        '/data/c.mkv': {'taille': 100, 'pistes': [piste(0, 'fre'), {'n': 1, 'ignoree': 'commentaire', 'langue': None}]},
        '/data/d.mkv': {'taille': 100, 'pistes': [piste(0, None, 'basse', accord='0/0')]}}
verif('fichier écouté (haute) : {fre}', LE.langues_fichier(etat, '/data/a.mkv', 100) == {'fre'})
verif('une piste en confiance moyenne : None (étiquettes gardées)', LE.langues_fichier(etat, '/data/b.mkv', 100) is None)
verif('pistes hautes seulement : {0: fre}', LE.pistes_hautes(etat, '/data/b.mkv', 100) == {0: 'fre'})
verif('commentaire ignoré : {fre}', LE.langues_fichier(etat, '/data/c.mkv', 100) == {'fre'})
verif('aucune parole : None', LE.langues_fichier(etat, '/data/d.mkv', 100) is None)
verif('fichier changé (autre taille) : None', LE.langues_fichier(etat, '/data/a.mkv', 999) is None and LE.pistes_hautes(etat, '/data/a.mkv', 999) == {})
verif('fichier inconnu : None', LE.langues_fichier(etat, '/data/z.mkv', 1) is None)
verif('état absent : {}', LE.charger(TMP + '/absent.json') == {})
open(TMP + '/casse.json', 'w').write('{pas du json')
verif('état illisible : {}', LE.charger(TMP + '/casse.json') == {})
verif('étiquette absente', LE.etiquette_fausse(piste(0, 'fre')) == 'absente')
verif('étiquette fausse (eng entendu fre)', LE.etiquette_fausse(piste(0, 'fre', etiquette='eng')) == 'fausse')
verif('étiquette juste', LE.etiquette_fausse(piste(0, 'fre', etiquette='fra')) is None)
verif('écoute peu sûre : pas jugée', LE.etiquette_fausse(piste(0, 'fre', 'moyenne', etiquette='eng')) is None)

# ------------------------------------------------------------------ 2. choix des fichiers à écouter
print('2. ecoute-langues : fichiers à écouter')
m = EC.motif_ecoute
verif('.avi sans étiquette', m('', 'House.avi') == 'piste sans étiquette')
verif('une piste und sur deux', m('fre/und', 'x.mkv') == 'piste sans étiquette')
verif('Fragile : production française étiquetée eng', m('eng', 'Fragile.S01E01.WEBRip', True) is not None)
verif('nom VFF sans piste fre', m('eng', 'Film.2014.VFF.1080p') is not None)
verif('nom TRUEFRENCH sans piste fre', m('eng', 'Film.TRUEFRENCH.720p') is not None)
verif('nom VOSTFR, pistes toutes fre', m('fre', 'Serie.S01.VOSTFR') is not None)
verif('MULTi fre/eng : fiable', m('fre/eng', 'Film.MULTi.VFF.1080p') is None)
verif('VO anglaise étiquetée : fiable', m('eng', 'Film.2014.1080p.BluRay') is None)
verif('« vf » au milieu d\'un mot ne compte pas', m('eng', 'Wolverine.vfxshow.1080p') is None)
fich = [{'chemin': '/data/trident/films/A/a.avi', 'taille': 1, 'type': 'film', 'id_arr': 1, 'titre': 'A', 'langues': '', 'nom': 'a.avi', 'original_fr': False, 'ajout': '2026-12-01T00:00:00Z'},
        {'chemin': '/data/trident/films/B/b.avi', 'taille': 1, 'type': 'film', 'id_arr': 2, 'titre': 'B', 'langues': '', 'nom': 'b.avi', 'original_fr': False, 'ajout': '2026-12-22T00:00:00Z'},
        {'chemin': '/data/trident/films/C/c.avi', 'taille': 1, 'type': 'film', 'id_arr': 3, 'titre': 'C', 'langues': '', 'nom': 'c.avi', 'original_fr': False, 'ajout': '2026-11-01T00:00:00Z'},
        {'chemin': '/data/trident/series/D/d.avi', 'taille': 1, 'type': 'episode', 'id_arr': 9, 'titre': 'D', 'langues': '', 'nom': 'd.avi', 'original_fr': False, 'ajout': '2026-10-01T00:00:00Z'},
        {'chemin': '/data/library/movies/E/e.mkv', 'taille': 1, 'type': 'film', 'id_arr': 5, 'titre': 'E', 'langues': '', 'nom': 'e.mkv', 'original_fr': False, 'ajout': '2026-12-22T00:00:00Z'},
        {'chemin': '/data/trident/films/F/f.mkv', 'taille': 1, 'type': 'film', 'id_arr': 6, 'titre': 'F', 'langues': 'eng', 'nom': 'f.mkv', 'original_fr': False, 'ajout': '2026-12-22T00:00:00Z'},
        {'chemin': '/data/trident/films/G/g.avi', 'taille': 1, 'type': 'film', 'id_arr': 7, 'titre': 'G', 'langues': '', 'nom': 'g.avi', 'original_fr': False, 'ajout': '2026-12-22T00:00:00Z'},
        {'chemin': '/data/trident/films/H/h.avi', 'taille': 1, 'type': 'film', 'id_arr': 8, 'titre': 'H', 'langues': '', 'nom': 'h.avi', 'original_fr': False, 'ajout': '2026-12-22T00:00:00Z'}]
deja = {'/data/trident/films/G/g.avi': {'taille': 1, 'source': 'ecoute-auto', 'pistes': []},
        '/data/trident/films/H/h.avi': {'taille': 1, 'source': 'audit-20261222', 'pistes': []}}
c = EC.candidats(fich, deja, prio_films={3}, prio_series={9}, maintenant='2026-12-23T09:00:00', reel=lambda p: '/library/' not in p)
ordre = [x['titre'] for x in c]
verif('lien du débrideur écarté', 'E' not in ordre)
verif('étiquette fiable écartée', 'F' not in ordre)
verif('déjà écouté (même taille) écarté', 'G' not in ordre)
verif('écouté seulement par l\'audit du 22/12 : réécouté', 'H' in ordre)
verif('ordre : récents, puis faux manquants Bazarr, puis du plus récent au plus ancien', ordre == ['B', 'H', 'C', 'D', 'A'], ordre)
deja2 = {'/data/trident/films/G/g.avi': {'taille': 2, 'source': 'ecoute-auto', 'pistes': []}}
verif('fichier remplacé (autre taille) : réécouté', 'G' in [x['titre'] for x in EC.candidats(fich, deja2, reel=lambda p: True, maintenant='2026-12-23T09:00:00')])

# ------------------------------------------------------------------ 3. extraits et verdict
print('3. ecoute-langues : extraits et verdict')
pos, orig = EC.fenetres([], 3000)
verif('sans sous-titres : 8 positions réparties entre 8 % et 92 %', orig == 'reparties' and len(pos) == 8 and min(pos) >= 240 and max(pos) <= 2760, pos)
inst = [600 + i * 0.5 for i in range(40)] + [1100 + i for i in range(20)] + [1900 + i for i in range(20)] + [2600 + i for i in range(20)]
pos, orig = EC.fenetres(inst, 3000)
verif('avec .srt : 4 positions dans les passages de dialogue', orig == 'dialogues' and len(pos) == 4 and 590 <= pos[0] <= 620, pos)
verif('srt lu', EC.temps_srt('1\n00:01:02,500 --> 00:01:04,000\nBonjour\n') == [62.5])
r = EC.lire_reponse(10, {'language': 'fr', 'text': 'Tu veux leur montrer que tu es plus fort ?', 'segments': [{'no_speech_prob': 0.1}]})
verif('extrait parlé : langue fre', r['langue'] == 'fre')
r = EC.lire_reponse(10, {'language': 'en', 'text': 'Musique', 'segments': [{'no_speech_prob': 0.9}]})
verif('musique : pas de langue', r['langue'] is None)
appels = []


def faux(lgs):
    def f(chemin, k, p):
        appels.append(p)
        lg = lgs[len(appels) - 1] if len(appels) - 1 < len(lgs) else None
        return {'pos': p, 'langue': lg}
    return f


appels.clear()
v = EC.ecouter_piste('x', 0, list(range(8)), 'reparties', faux(['fre', None, 'fre', 'fre', 'fre', 'fre']))
verif('positions réparties : arrêt dès 4 extraits parlés', len(appels) == 5 and v['langue'] == 'fre' and v['confiance'] == 'haute', (appels, v))
appels.clear()
v = EC.ecouter_piste('x', 0, [100, 200, 300, 400], 'dialogues', faux([None, 'fre', None, None, 'fre', 'fre', 'eng', None]))
verif('dialogues : 4 extraits de plus si moins de 3 parlent', len(appels) == 8 and v['accord'] == '3/4' and v['confiance'] == 'haute', (appels, v))
appels.clear()
v = EC.ecouter_piste('x', 0, [100, 200, 300, 400], 'dialogues', faux(['fre', 'eng', 'fre', 'eng']))
verif('désaccord 2/4 : confiance basse', v['confiance'] == 'basse', v)
appels.clear()
v = EC.ecouter_piste('x', 0, [100, 200, 300, 400], 'dialogues', faux([None] * 8 + ['fre', 'fre', None, 'fre', 'fre']), secours=list(range(8)))
verif('.srt décalé (8 extraits muets) : repli sur les positions réparties', len(appels) == 13 and v['langue'] == 'fre' and v['confiance'] == 'haute', (len(appels), v))
deja3 = {'/data/trident/films/G/g.avi': {'taille': 1, 'source': 'ecoute-auto', 'pistes': [piste(0, 'fre', 'basse')]}}
verif('écoute peu sûre d\'une méthode plus ancienne : réécoutée', 'G' in [x['titre'] for x in EC.candidats(fich, deja3, reel=lambda p: True, maintenant='2026-12-23T09:00:00')])
deja3['/data/trident/films/G/g.avi']['methode'] = EC.METHODE
verif('écoute peu sûre de la méthode actuelle : pas réécoutée', 'G' not in [x['titre'] for x in EC.candidats(fich, deja3, reel=lambda p: True, maintenant='2026-12-23T09:00:00')])
info = {'format': {'duration': '2700'}, 'streams': [{'codec_type': 'video'}, {'codec_type': 'audio', 'codec_name': 'ac3', 'tags': {'language': 'eng'}},
                                                    {'codec_type': 'audio', 'codec_name': 'ac3', 'tags': {'title': 'Commentary'}}]}
appels.clear()
r = EC.traiter({'chemin': '/data/x.mkv', 'taille': 5, 'type': 'film', 'id_arr': 1, 'titre': 'X'}, faux(['fre'] * 8), lambda c: info, lambda c: [])
verif('fichier : piste 0 écoutée (fre, étiquette eng gardée pour le constat), commentaire ignoré',
      r['pistes'][0]['langue'] == 'fre' and r['pistes'][0]['etiquette'] == 'eng' and r['pistes'][1].get('ignoree') and r['source'] == 'ecoute-auto', r)
verif('constat : étiquette fausse', LE.etiquette_fausse(r['pistes'][0]) == 'fausse')

# ------------------------------------------------------------------ 4. reprise de l'audit, copie et retour
print('4. ecoute-langues : reprise de l\'audit, retour')
EC.AUDIT_23 = TMP + '/a23.json'
EC.AUDIT_22 = TMP + '/a22.tsv'
json.dump({'film:35|/data/trident/films/Al/al.avi': {'cle': 'film:35', 'libelle': 'Aladdin', 'chemin': '/data/trident/films/Al/al.avi', 'quand': '2026-12-23 07:00:00',
                                                     'pistes': [{'n': 0, 'etiquette': 'und', 'langue': 'fr', 'accord': '4/4'}]},
           'serie:9:1|/data/trident/series/S/e1.avi': {'cle': 'serie:9:1', 'libelle': 'S', 'chemin': '/data/trident/series/S/e1.avi',
                                                       'pistes': [{'n': 0, 'etiquette': 'und', 'langue': 'fr', 'accord': '2/2'}]}}, open(EC.AUDIT_23, 'w'))
open(EC.AUDIT_22, 'w').write('cle\ttype\tid_arr\ttitre\tpiste\tlangue_entendue\textrait_texte_debut\tchemin\n'
                              'e1\tepisode\t1000\tHouse S06E11\t0\ten\tPeople\t/data/trident/series/H/h.avi\n'
                              'f2\tfilm\t35\tAladdin\t0\tfr\tJe\t/data/trident/films/Al/al.avi\n')
doc = {'version': 1, 'fichiers': {}}
n = EC.importer_audit(doc, stat=lambda h: 42)
f = doc['fichiers']
verif('audit : 3 fichiers repris (doublon du 22/12 ignoré)', n == 3 and len(f) == 3, f.keys())
verif('écoute du 23/12 4/4 : confiance haute', f['/data/trident/films/Al/al.avi']['pistes'][0]['confiance'] == 'haute')
verif('écoute du 23/12 2/2 : moyenne', f['/data/trident/series/S/e1.avi']['pistes'][0]['confiance'] == 'moyenne')
verif('écoute du 22/12 (un extrait) : basse', f['/data/trident/series/H/h.avi']['pistes'][0]['confiance'] == 'basse' and f['/data/trident/series/H/h.avi']['source'] == 'audit-20261222')
verif('reprise idempotente', EC.importer_audit(doc, stat=lambda h: 42) == 0)
os.makedirs(EC.DOSSIER, exist_ok=True)
EC.copie_avant()
EC.ecrire_doc(doc)
verif('état écrit', LE.charger(LE.ETAT).keys() == f.keys())
EC.copie_avant()
doc['fichiers']['/data/nouveau.mkv'] = {'taille': 1, 'pistes': []}
EC.ecrire_doc(doc)
EC.retour()
verif('retour : état d\'avant le dernier passage', '/data/nouveau.mkv' not in LE.charger(LE.ETAT) and len(LE.charger(LE.ETAT)) == 3)
EC.retour()
verif('retour : avant le premier passage, plus de fichier d\'état', not os.path.exists(LE.ETAT))

# ------------------------------------------------------------------ 5. profil Bazarr avec la langue entendue
print('5. bazarr-profil-audio : décision avec la langue entendue')
H = lambda *l: {'taille': 1, 'pistes': [piste(i, x) for i, x in enumerate(l)]}
et = {'/f/frag%d' % i: H('fre') for i in range(10)}
r, vf = BP.bilan_fichiers([('/f/frag%d' % i, 1, 'eng') for i in range(10)], et)
verif('Fragile : pistes « eng », VF entendue partout -> fr, VF entendue', r == {'fr'} and vf)
verif('Fragile : profil 3 (forcés seulement)', BP.cible([{'code2': 'en'}], r, vf_entendue=vf) == BP.P_VF)
r0, vf0 = BP.bilan_fichiers([('/f/frag%d' % i, 1, 'eng') for i in range(10)], {})
verif('sans écoute : comportement d\'avant (VO, profil 2)', r0 == {'eng'} and not vf0 and BP.cible([{'code2': 'en'}], r0, vf_entendue=vf0) == BP.P_VO)
et = {'/r/%d' % i: H('fre') for i in range(52)}
r, vf = BP.bilan_fichiers([('/r/%d' % i, 1, '') for i in range(52)], et)
verif('Ratz : 52 .avi sans étiquette entendus en VF -> profil 3', vf and BP.cible([{'code2': None}], r, vf_entendue=vf) == BP.P_VF)
r, vf = BP.bilan_fichiers([('/r/%d' % i, 1, '') for i in range(53)], et)
verif('un épisode sans étiquette pas encore écouté : rien ne change', not vf and BP.cible([{'code2': None}], r, vf_entendue=vf) == BP.P_VO)
et2 = dict(et)
et2['/r/0'] = {'taille': 1, 'pistes': [piste(0, 'fre', 'moyenne')]}
r, vf = BP.bilan_fichiers([('/r/%d' % i, 1, '') for i in range(52)], et2)
verif('un épisode en confiance moyenne : rien ne change', not vf)
et3 = {'/h/1': H('fre'), '/h/2': H('fre'), '/h/3': H('eng'), '/h/4': H('fre')}
r, vf = BP.bilan_fichiers([(k, 1, '') for k in et3], et3)
verif('House (vu comme un film, sans serie=True) : VF et VO mêlées -> VO (profil 2)', r == {'fr', 'eng'} and not vf and BP.cible([], r, vf_entendue=vf) == BP.P_VO)
r, vf = BP.bilan_fichiers([('/x', 1, 'fre')], {'/x': H('eng')})
verif('VF étiquetée « fre » mais VO entendue -> VO (ST FR voulus)', r == {'eng'} and BP.cible([{'code2': 'fr'}], r, vf_entendue=vf) == BP.P_VO)
r, vf = BP.bilan_fichiers([('/x', 1, '')], {'/x': H('fre')})
verif('film : un seul fichier entendu en VF -> profil 3', vf and BP.cible([{'code2': None}], r, vf_entendue=vf) == BP.P_VF)
r, vf = BP.bilan_fichiers([('/x', 2, '')], {'/x': H('fre')})
verif('film remplacé depuis l\'écoute (autre taille) : rien ne change', not vf)
r, vf = BP.bilan_fichiers([('/a%d' % i, 1, '') for i in range(3)], {'/a%d' % i: H('fre') for i in range(3)})
verif('animé entendu en VF -> profil 5 (rien à chercher)', BP.cible([], r, anime=True, vf_entendue=vf) == BP.P_RIEN)
r, vf = BP.bilan_fichiers([('/a', 1, '')], {'/a': H('jpn', 'fre')})
verif('animé VO japonaise entendue -> profil 4', BP.cible([], r, anime=True, vf_entendue=vf) == BP.P_ANIME)
r, vf = BP.bilan_fichiers([('/m', 1, 'fre/und')], {'/m': H('fre', 'eng')})
verif('MULTi à piste VO non étiquetée -> VO entendue (profil 2)', r == {'fr', 'eng'} and BP.cible([{'code2': 'fr'}], r, vf_entendue=vf) == BP.P_VO)
r, vf = BP.bilan_fichiers([('/s%d' % i, 1, 'fre') for i in range(5)] + [('/t', 1, '')], {'/t': H('fre')})
verif('série : un seul fichier écouté sur 6 (les autres « fre ») : pas assez pour décider', not vf)
r, vf = BP.bilan_fichiers([('/x', 1, 'eng')], {'/x': H('fre')})
verif('production française entendue en VF (Bitcoin Big Bang, étiquette eng) -> profil 5 (forcés sans objet)', BP.cible([], r, original_fr=True, vf_entendue=vf) == BP.P_RIEN)
verif('production française à piste « fre » -> profil 5', BP.cible([], {'fr'}, original_fr=True) == BP.P_RIEN)
verif('production française, langue audio de Bazarr fr, pistes sans étiquette -> profil 5', BP.cible([{'code2': 'fr'}], set(), original_fr=True) == BP.P_RIEN)
verif('production française avec une piste anglaise -> VO (profil 2)', BP.cible([], {'fr', 'eng'}, original_fr=True) == BP.P_VO)
verif('production française, langue inconnue -> profil 2 (comme avant)', BP.cible([{'code2': None}], set(), original_fr=True) == BP.P_VO)
verif('règles d\'avant inchangées (audio Bazarr fr -> 3, anglais -> 2)',
      BP.cible([{'code2': 'fr'}], set()) == BP.P_VF and BP.cible([{'code2': 'en'}], set()) == BP.P_VO)

# ------------------------------------------------------------------ 5 bis. séries en VF : plus de « FR forcé » (bazarr-force-series-20261223)
print('5 bis. bazarr-profil-audio : séries en VF sans « FR forcé », films inchangés')
FR_, EN_ = [{'code2': 'fr'}], [{'code2': 'en'}]
verif('profils 6 et 7 gérés par le script (jamais 1 ni « aucun »)', {BP.P_SERIE_MULTI, BP.P_SERIE_VF} <= BP.GERES and 1 not in BP.GERES and None not in BP.GERES)
verif('série en VF seule (audio Bazarr fr) -> profil 7 (rien à chercher)', BP.cible(FR_, set(), serie=True) == BP.P_SERIE_VF)
verif('film en VF seule (audio Bazarr fr) -> profil 3 (forcés FR gardés)', BP.cible(FR_, set()) == BP.P_VF)
r, vf = BP.bilan_fichiers([('/sg%d' % i, 1, '') for i in range(78)], {'/sg%d' % i: H('fre') for i in range(78)})
verif('Grand Galop : série VF entendue -> profil 7', vf and BP.cible([{'code2': None}], r, vf_entendue=vf, serie=True) == BP.P_SERIE_VF)
verif('film VF entendue -> profil 3 (inchangé)', BP.cible([{'code2': None}], r, vf_entendue=vf) == BP.P_VF)
verif('série VF + VO (pistes fre + eng, Grey\'s Anatomy) -> profil 6', BP.cible(FR_ + EN_, {'fr', 'eng'}, serie=True) == BP.P_SERIE_MULTI)
verif('film VF + VO (pistes fre + eng) -> profil 2 (inchangé)', BP.cible(FR_ + EN_, {'fr', 'eng'}) == BP.P_VO)
verif('série MULTi selon Bazarr, pistes sans étiquette (Castle) -> profil 6', BP.cible(FR_ + EN_, set(), serie=True) == BP.P_SERIE_MULTI)
verif('série à saisons VF (.avi, Bazarr fr) et VO (pistes eng) mêlées (Teen Wolf) -> profil 6', BP.cible(FR_ + EN_, {'eng'}, serie=True) == BP.P_SERIE_MULTI)
r, vf = BP.bilan_fichiers([(k, 1, '') for k in et3], et3)
verif('House : saisons VF et VO mêlées -> profil 6 (ST FR complet toujours voulu pour la VO)', BP.cible([], r, vf_entendue=vf, serie=True) == BP.P_SERIE_MULTI)
verif('série en VO seule (pistes eng, audio Bazarr en) -> profil 2 (inchangé)', BP.cible(EN_, {'eng'}, serie=True) == BP.P_VO)
verif('série sans langue connue -> profil 2 (inchangé)', BP.cible([{'code2': None}], set(), serie=True) == BP.P_VO and BP.cible([], set(), serie=True) == BP.P_VO)
verif('série VF étiquetée « fre » mais VO entendue -> profil 2', BP.cible(FR_, {'eng'}, serie=False) == BP.P_VO and BP.cible([], {'eng'}, serie=True) == BP.P_VO)
verif('animé (série) VO japonaise -> profil 4 (inchangé)', BP.cible(FR_, {'jpn', 'fr'}, anime=True, serie=True) == BP.P_ANIME)
verif('animé (série) en VF -> profil 5 (inchangé)', BP.cible(FR_, {'fr'}, anime=True, serie=True) == BP.P_RIEN)
verif('série à ST incrustés -> profil 5 (inchangé)', BP.cible(FR_ + EN_, {'fr', 'eng'}, incruste=True, serie=True) == BP.P_RIEN)
verif('production française (série) en français -> profil 5 (inchangé)', BP.cible(FR_, {'fr'}, original_fr=True, serie=True) == BP.P_RIEN)
verif('production française (série) avec piste anglaise -> profil 6 (sans forcé)', BP.cible([], {'fr', 'eng'}, original_fr=True, serie=True) == BP.P_SERIE_MULTI)

# ------------------------------------------------------------------ 6. table des pistes (pistes-audio.py)
print('6. pistes-audio : table avec la langue entendue')
sys.modules['lib_commun'] = type(sys)('lib_commun')          # pas de lib_commun réel : aucun accès à la box
PA = charge('pistes_audio', S + '/pistes-audio.py')
PA.LE = LE
verif('corriger : und -> fre', PA.corriger(['und', 'eng'], {0: 'fre'}) == ['fre', 'eng'])


class FauxArr:
    def __init__(self, svc):
        self.svc = svc

    def __call__(self, m, chemin):
        if self.svc == 'radarr':
            return [{'title': 'Lucy', 'year': 2014, 'hasFile': True, 'originalLanguage': {'name': 'English'}, 'genres': [],
                     'movieFile': {'path': '/data/trident/films/Lucy/l.mkv', 'size': 7,
                                   'mediaInfo': {'audioStreams': [{'language': 'eng', 'codec': 'AC3', 'channels': 6}]}}}]
        if chemin == '/series':
            return [{'id': 1, 'title': 'Ratz', 'statistics': {'episodeFileCount': 1}, 'originalLanguage': {'name': 'French'}, 'genres': ['Animation']}]
        return [{'path': '/data/trident/series/Ratz/e1.mkv', 'size': 3, 'mediaInfo': {'audioLanguages': ''}}]


PA.Q.Arr = FauxArr
t = PA.calculer({'/data/trident/films/Lucy/l.mkv': {'taille': 7, 'pistes': [piste(0, 'fre', etiquette='eng')]}, '/data/trident/series/Ratz/e1.mkv': {'taille': 3, 'pistes': [piste(0, 'fre')]}})
lucy = t['smb://10.0.0.10/trident/films/Lucy/l.mkv']
verif('film VF marquée « eng » : piste vue comme fre, repli VF signalé', lucy['pistes'][0][1] == 'fre' and lucy['repli'] and lucy['entendues'] == [0], lucy)
ratz = t['smb://10.0.0.10/trident/series/Ratz/e1.mkv']
verif('épisode sans étiquette : langue fre', ratz['langues'] == ['fre'] and ratz['entendues'] == [0], ratz)
t = PA.calculer({})
verif('sans état : table d\'avant (eng, und ignoré)', t['smb://10.0.0.10/trident/films/Lucy/l.mkv']['pistes'][0][1] == 'eng'
      and t['smb://10.0.0.10/trident/series/Ratz/e1.mkv']['langues'] == [] and 'entendues' not in t['smb://10.0.0.10/trident/films/Lucy/l.mkv'])

shutil.rmtree(TMP, ignore_errors=True)
print('\n%d vérifications, %d en échec' % (len(OK) + len(KO), len(KO)))
sys.exit(1 if KO else 0)
