#!/usr/bin/env python3
"""V3-10 (B3-05) : table des logos de studios pour AF3 (variable Image_CombinedStudio de 1080i/Includes_Images.xml).
Noms TMDb absents du pack resource.images.studios.coloured : alias vers un logo existant, ou logo masqué (valeur vide = aucune
texture demandée, donc plus d'erreur « Direct texture file loading failed »). Patch à marqueurs, idempotent.
usage : patch-logos.py appliquer|retour|verifier FICHIER   (travaille sur une copie locale du fichier de la box)
"""
import sys
R = 'resource://resource.images.studios.coloured/'
ALIAS = {'Apple TV': 'apple tv+.png', 'Prime Video': 'amazon prime video.png', 'Millennium Media': 'millennium.png',
         'MRC': 'media rights capital.png'}   # finitions 19/12 : MRC présent dans le pack sous ce nom
# finitions 19/12 : « MGM+ » ne peut pas s'écrire dans une condition Kodi (« + » = ET, vérifié par XBMC.GetInfoBooleans) :
# tout studio qui COMMENCE par « MGM » (MGM+, MGM Television…) prend le logo MGM, sauf les 3 chaînes qui ont le leur dans le pack.
PREFIXES = {'MGM': ('mgm.png', ['MGM Channel', 'MGM Greece', 'MGM HD', 'MGM'])}
MASQUES = ['Hive Media Corp', 'Key Pix Productions', 'Apache Films', 'Profile Pictures', 'Blow Out Productions', 'Hughes Entertainment',
           'Good One', 'Skyhook Productions', 'Juanita Films', 'Paper Kite Productions', 'Jarowskij', 'Grey Matter Productions',
           'ARRI Film & TV Services', 'MBS']   # finitions 19/12 lot 2 (vu dans kodi.log) ; MBS ajouté le 20/12 (perf-lot1 : 16 erreurs en 30 h)
# 19/12 (M. kodi.log) : studios dont le NOM COMPLET varie (« Geißendörfer Film- und Fernsehproduktion », « Geißendörfer Pictures »…) et sans logo dans le pack :
# tout studio qui COMMENCE par ces débuts prend la valeur vide (aucune texture demandée, donc plus de recherche répétée ni d'erreur).
PREFIXES_MASQUES = ['Geißendörfer', 'Geissendörfer']
DEBUT, FIN = '        <!-- V3-10 LOGOS debut -->\n', '        <!-- V3-10 LOGOS fin -->\n'
ANCRE = '    <variable name="Image_CombinedStudio">\n'
P1, P2, P3 = 'ListItem.Studio', 'Window(Home).Property(TMDbHelper.ListItem.base_first_studio)', 'Window(Home).Property(TMDbHelper.ListItem.Network.1.Name)'

def cond(n):
    from xml.sax.saxutils import escape
    n = escape(n)                      # « & » des noms de studios
    return (f'[!String.IsEmpty({P1}) + String.IsEqual({P1},{n})] | [String.IsEmpty({P1}) + String.IsEqual({P2},{n})] | '
            f'[String.IsEmpty({P1}) + String.IsEmpty({P2}) + String.IsEqual({P3},{n})]')

def cond_debut(n, exclus):
    from xml.sax.saxutils import escape
    n, exclus = escape(n), [escape(x) for x in exclus]
    def un(p, avant):
        return '[' + ' + '.join(avant + [f'String.StartsWith({p},{n})'] + [f'!String.IsEqual({p},{x})' for x in exclus]) + ']'
    return ' | '.join([un(P1, [f'!String.IsEmpty({P1})']), un(P2, [f'String.IsEmpty({P1})']),
                       un(P3, [f'String.IsEmpty({P1})', f'String.IsEmpty({P2})'])])

def bloc():
    L = [DEBUT]
    for n, f in ALIAS.items(): L.append(f'        <value condition="{cond(n)}">{R}{f}</value>\n')
    for n, (f, exclus) in PREFIXES.items(): L.append(f'        <value condition="{cond_debut(n, exclus)}">{R}{f}</value>\n')
    L.append(f'        <value condition="{" | ".join(cond(n) for n in MASQUES)}"></value>\n')
    for n in PREFIXES_MASQUES: L.append(f'        <value condition="{cond_debut(n, [])}"></value>\n')
    L.append(FIN)
    return ''.join(L)

def retirer(s):
    if DEBUT in s:
        a = s.index(DEBUT); b = s.index(FIN) + len(FIN); s = s[:a] + s[b:]
    return s

mode, f = sys.argv[1], sys.argv[2]
s = open(f, encoding='utf-8').read()
if mode == 'verifier': print('present' if DEBUT in s else 'absent'); sys.exit(0)
s = retirer(s)
if mode == 'appliquer':
    if s.count(ANCRE) != 1: sys.exit('ancre Image_CombinedStudio introuvable : rien fait')
    s = s.replace(ANCRE, ANCRE + bloc())
open(f, 'w', encoding='utf-8').write(s)
import xml.dom.minidom; xml.dom.minidom.parse(f); print(mode, 'OK (XML bien formé)')
