#!/usr/bin/env python3
"""Série de nuit « home-cinema-v2 » (home-cinema-v2-20261224) : règles de la vague 2 du dossier home cinéma, HORS LIGNE.

  - interrupteurs : valeurs livrées (règle d'or : rien d'actif qui puisse rouvrir une recherche ou un remplacement), surcharge par fichier,
    valeur invalide ignorée ;
  - B-7 endormie : profil de décodage livré COUPÉ ; profil copié avec l'interrupteur allumé : ordre du son, table des pistes, référence ;
    jamais de réencodage (aucune commande ffmpeg / encodeur dans le code de la règle) ;
  - banc des fichiers (B-1 à B-7, non-régression) : 0 défaut ;
  - simulation : le simulateur n'écrit dans aucune file (file-remux, series-montee, remplacements-langue, repli) et n'appelle ni POST ni PUT,
    ni recherche d'indexeur (/release, commandes de recherche) ; ses fonctions de comparaison jouées sur des films fabriqués.
Aucun réseau : sources imposées, fichiers temporaires."""
import importlib.util, json, os, re, sys, tempfile

PILE = '/srv/media-stack'
sys.path.insert(0, PILE + '/scripts/qualite'); sys.path.insert(0, PILE + '/scripts/qualite/preuve'); sys.path.insert(0, PILE + '/scripts')
TMP = tempfile.mkdtemp(prefix='hcv2-')
os.environ['QUALITE_REGLES_V2'] = TMP + '/regles-v2.json'          # aucun fichier de surcharge réel n'est lu
import qualite_lib as Q   # noqa: E402

OK, KO = 0, []


def verifier(lib, cond, detail=''):
    global OK
    if cond:
        OK += 1; print('  ok  ', lib)
    else:
        KO.append(lib); print('  ÉCHEC', lib, detail)


def charger(nom, chemin):
    s = importlib.util.spec_from_file_location(nom, chemin); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m


print('== interrupteurs')
livres = dict(Q.REGLES_V2_DEFAUT)
verifier('règles qui rouvriraient une recherche ou un remplacement : pas actives (B-1, B-2, B-3, B-4, B-5 candidats)',
         all(livres[r] != 'actif' for r in ('b1_son_servi', 'b2_faux_remux', 'b3_hdr_douteux', 'b4_seuil_remux_4k', 'b5_debit_candidats')), livres)
verifier('actives : B-5 référence (mesure, ne prend rien) et garde B-6 (retire des candidats)',
         livres['b5_debit_reference'] == 'actif' and livres['b6_garde_edition'] == 'actif')
json.dump({'b1_son_servi': 'actif', 'b2_faux_remux': 'nimporte'}, open(TMP + '/regles-v2.json', 'w'))
verifier('surcharge par fichier lue', Q.regle_v2('b1_son_servi') == 'actif')
verifier('valeur invalide : défaut', Q.regle_v2('b2_faux_remux') == 'mesure')
os.remove(TMP + '/regles-v2.json'); Q._REGLES_V2_CACHE.clear()
verifier('fichier absent : défaut', Q.regle_v2('b1_son_servi') == 'mesure')
verifier('B-4 coupé : seuil 2160p toujours 45 Mb/s', Q.SEUIL_REMUX[2160] == 45.0)
verifier('étiquettes : rien de nouveau tant que B-2 / B-3 ne sont pas actives', Q.tous_tags() == Q.TOUS_TAGS)

print('== B-7 endormie')
livre = json.load(open(PILE + '/config/home-cinema/chaine-decodage.json'))
verifier('profil livré : secours_sans_dts.actif = false', (livre.get('secours_sans_dts') or {}).get('actif') is False)
verifier('lu coupé', Q.secours_sans_dts() is False and Q.rang_audio(['DTS-X']) == 5)
allume = dict(livre, secours_sans_dts=dict(livre['secours_sans_dts'], actif=True))
json.dump(allume, open(TMP + '/chaine.json', 'w'))
Q.CHAINE_DECODAGE = TMP + '/chaine.json'
verifier('profil allumé lu', Q.secours_sans_dts() is True)
verifier('allumé : TrueHD > DTS:X = DTS-HD MA > DD+ Atmos', Q.rang_audio(['TrueHD']) > Q.rang_audio(['DTS-X']) == Q.rang_audio(['DTS-HD MA']) > Q.rang_audio(['EAC3 Atmos']))
verifier('allumé : TrueHD Atmos toujours en tête', Q.rang_audio(['TrueHD Atmos']) == 6)
import reference as REF   # noqa: E402
verifier('référence allumée : DTS:X rendu comme DTS-HD MA', REF.son('Film.2160p.REMUX.DTS-X.7.1') == REF.son('Film.2160p.REMUX.DTS-HD.MA.7.1'))
try:
    PA = charger('pistes_audio', PILE + '/scripts/pistes-audio.py')
    pistes = [(0, 'eng', 'DTS-X', 8), (1, 'eng', 'TrueHD', 8), (2, 'fre', 'AC3', 6)]
    verifier('table des pistes allumée : TrueHD choisi devant DTS:X à langue égale', PA.choisir(pistes, ['eng', 'fre'])[0][2] == 'TrueHD')
    Q.CHAINE_DECODAGE = PILE + '/config/home-cinema/chaine-decodage.json'
    verifier('table des pistes coupée : DTS:X choisi (comportement d\'avant)', PA.choisir(pistes, ['eng', 'fre'])[0][2] == 'DTS-X')
    verifier('sans perte avant nombre de canaux (DTS-HD MA 5.1 devant DD+ 7.1)', PA.choisir([(0, 'eng', 'EAC3', 8), (1, 'eng', 'DTS-HD MA', 6)], ['eng'])[0][2] == 'DTS-HD MA')
except Exception as ex:
    verifier('pistes-audio.py chargeable hors ligne', False, repr(ex))
Q.CHAINE_DECODAGE = PILE + '/config/home-cinema/chaine-decodage.json'
code_b7 = open(PILE + '/scripts/qualite/qualite_lib.py').read()
bloc = code_b7[code_b7.index('def rang_audio'):code_b7.index('RX_DV =')]
verifier('B-7 : aucun réencodage (ni ffmpeg, ni encodeur, ni conversion dans la règle)', not re.search(r'ffmpeg|-c:a|encod(e|er)\b|x26[45]', bloc))

print('== banc des fichiers')
import banc_fichiers as BF   # noqa: E402
n, defauts = BF.jouer(Q)
verifier(f'banc des fichiers : {n} vérifications, 0 défaut', not defauts and n > 150, defauts[:5])

print('== simulation : aucune file ne grossit')
SIM = PILE + '/scripts/qualite/preuve/simuler-regles-v2.py'
src = open(SIM).read()
verifier('aucune écriture vers une file (file-remux, series-montee, remplacements-langue, repli)',
         not re.search(r"(file-remux|series-montee|remplacements-langue|repli(-series)?)\.json['\"]?\s*,\s*['\"][wa]", src) and 'ajouter(' not in src)
verifier("aucun POST / PUT / DELETE ni recherche d'indexeur", not re.search(r"""['"](POST|PUT|DELETE)['"]|/release|MoviesSearch|SeasonSearch|EpisodeSearch|en_cache_alldebrid""", src))
S = charger('simuler', SIM)
f = BF.DESSIN
Q.SOURCES_V2.update(pistes=BF.PISTES, fiches=BF.FICHES)
import sqlite3   # noqa: E402
db = sqlite3.connect(':memory:'); db.row_factory = sqlite3.Row; db.execute(BF.SONDE)
ch = S.changements(Q, db, f)
verifier('B-1 simulé : le dessin animé MULTi change de son (6 -> 1)', ch.get('b1_son_servi', {}).get('audio') == (6, 1), ch)
verifier('B-2 simulé : sans effet sur un fichier sans signalement', 'b2_faux_remux' not in ch)
ch2 = S.changements(Q, db, BF.FAUX)
verifier('B-2 simulé : faux remux rétrogradé et étiqueté', ch2.get('b2_faux_remux', {}).get('tier') == (70.0, 49.0) and 'remux-nom-trompeur' in ch2['b2_faux_remux'].get('etiquettes', ''), ch2)
verifier('défaut rétabli après simulation', Q.REGLES_V2_FORCE == {})

# ---- B-6 éditions (IMAX, version longue ; décisions de jmorin du 24/12)
E = {n: Q.edition_fine(n) for n in ('Film.2019.IMAX.2160p', 'Film.Extended.Cut', 'Film.Directors.Cut', 'Film.Theatrical', 'Film.TV.Cut',
                                    'Film.Open.Matte', 'Film.Uncensored', 'Film.Black.and.White.Chrome', 'Film.Extended.IMAX')}
verifier('éditions lues', E == {'Film.2019.IMAX.2160p': 'imax', 'Film.Extended.Cut': 'longue:extended', 'Film.Directors.Cut': 'longue:directors',
                                'Film.Theatrical': 'cinema', 'Film.TV.Cut': 'autre:tvcut', 'Film.Open.Matte': 'open-matte', 'Film.Uncensored': 'cinema',
                                'Film.Black.and.White.Chrome': 'autre:blackandwhite+chrome', 'Film.Extended.IMAX': 'imax+longue:extended+imax'}, E)
P = Q.passage_edition
verifier('passages d\'édition', (P('cinema', 'imax'), P('cinema', 'longue:extended'), P('imax', 'cinema'), P('longue:extended', 'cinema'),
                                 P('imax', 'longue:extended'), P('longue:directors', 'longue:extended'), P('cinema', 'open-matte'), P('cinema', 'autre:tvcut'))
         == ('montee', 'montee', 'interdit', 'interdit', 'a-choisir', 'a-choisir', 'interdit', 'interdit'))
verifier('« garder les deux » coupée par défaut', Q.REGLES_V2_DEFAUT['b6_garder_les_deux'] == 'coupe')
ref = json.load(open(PILE + '/config/home-cinema/imax-reference.json'))
verifier('liste IMAX publique : sources citées', len(ref['sources']) >= 2 and all(x['url'].startswith('https://') for x in ref['sources']) and len(ref['films']) >= 20)
src = open(PILE + '/scripts/qualite/preuve/simuler-editions.py').read()
verifier('simuler-editions : aucune recherche ni écriture vers les *arr', not re.search(r"'(POST|PUT|DELETE)'|/release|/command", src) and 'mode=ro' in src)

print(f'\n{OK} vérifications vertes, {len(KO)} rouge(s)')
sys.exit(1 if KO else 0)
