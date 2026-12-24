#!/usr/bin/env python3
"""Vague du 22/12/2026 (« pose tout », lots 3 et 5) : deux retouches d'Arctic Fuse 3, réversibles à l'octet près (remplacements exacts, marqueur VAGUE-2212).
  1) Includes_Labels.xml, variable Label_DialogInfo_PlayButton : l'onglet de la fiche d'une SÉRIE ou d'une SAISON ne dit plus « Parcourir »
     (chaîne native #1024) mais « Saisons et épisodes » / « Épisodes » (la fiche d'un film dit « Lire »).
  2) « Sorti Inconnu » : les variables *_StatusDate n'ont plus « Inconnu » en repli ET la ligne d'état (Includes_Info.xml) est masquée quand
     l'état est « Released » sans aucune date (Premiered, Next_Aired, Last_Aired vides).
  3) icône « NFO » (Includes_Info.xml, pastille de résolution) : la pastille de résolution (repli resolution/nfo.png) n'est plus affichée quand l'élément n'a aucune résolution
     (fiches TMDb, séries, titres pas encore là) : plus d'icône « NFO » ni de pastille vide à côté des étoiles.
usage : patch-vague-2212.py appliquer|retour|verifier Includes_Labels.xml Includes_Info.xml   (copies locales des fichiers de la box)"""
import sys, xml.dom.minidom
M = '<!-- VAGUE-2212 -->'
AV = '        <value condition="$EXP[Exp_IsFolder]">$LOCALIZE[1024]</value>\n        <value>$LOCALIZE[208]</value>'
AP = ('        ' + M + '\n        <value condition="$EXP[Exp_IsFolder] + [String.IsEqual(ListItem.DBType,tvshow) | String.IsEqual(ListItem.Property(tmdb_type),tv)]">Saisons et épisodes</value>\n'
      '        <value condition="$EXP[Exp_IsFolder] + String.IsEqual(ListItem.DBType,season)">Épisodes</value>\n' + AV)
FB_AV, FB_AP = '        <value>$LOCALIZE[1446]</value>', '        ' + M + '\n        <value></value>'
VARS = ('Label_ListItem_StatusDate', 'Label_C7000_StatusDate', 'Label_Player_StatusDate')
SD = (' + ![String.IsEqual($PARAM[status],Released) + String.IsEmpty(Window(Home).Property(TMDbHelper.ListItem.Premiered))'
      ' + String.IsEmpty(Window(Home).Property(TMDbHelper.ListItem.Next_Aired)) + String.IsEmpty(Window(Home).Property(TMDbHelper.ListItem.Last_Aired))]')
I_AV = '!Skin.HasSetting(Ratings.TVShows.DisableStatus)]</param>'
I_AP = '!Skin.HasSetting(Ratings.TVShows.DisableStatus)]' + SD + '</param>'


NFO_AV = '<param name="fallback">flags/$VAR[Color_Directory]/resolution/nfo.png</param>'
NFO_AP = NFO_AV + '<param name="visible">!String.IsEmpty($PARAM[source].VideoResolution)</param><!-- VAGUE-2212 -->'


def bloc(s, nom):
    i = s.index('<variable name="%s">' % nom); return i, s.index('</variable>', i)


def appliquer(l, f):
    if AP not in l:
        assert l.count(AV) == 1, 'ancre onglet introuvable'; l = l.replace(AV, AP)
    for v in VARS:
        i, j = bloc(l, v); b = l[i:j]
        if M not in b:
            assert b.count(FB_AV) == 1, 'repli « Inconnu » introuvable dans ' + v
            l = l[:i] + b.replace(FB_AV, FB_AP) + l[j:]
    if SD not in f:
        assert f.count(I_AV) == 1, "ancre de la ligne d'état introuvable"; f = f.replace(I_AV, I_AP)
    f = f.replace('<param name="fallback">flags/blank.png</param><!-- VAGUE-2212 -->', NFO_AV)   # variante posée à 10:19, remplacée par la pastille masquée
    if NFO_AP not in f:
        assert f.count(NFO_AV) == 1, 'ancre NFO introuvable'; f = f.replace(NFO_AV, NFO_AP)
    return l, f


def retour(l, f):
    l = l.replace(AP, AV)
    for v in VARS:
        i, j = bloc(l, v); l = l[:i] + l[i:j].replace(FB_AP, FB_AV) + l[j:]
    return l, f.replace(I_AP, I_AV).replace(NFO_AP, NFO_AV)


if __name__ == '__main__':
    mode, fl, fi = sys.argv[1:4]
    l, f = open(fl, encoding='utf-8').read(), open(fi, encoding='utf-8').read()
    if mode == 'verifier':
        print('present' if M in l and SD in f and NFO_AP in f else 'absent'); sys.exit(0)
    l, f = (appliquer if mode == 'appliquer' else retour)(l, f)
    open(fl, 'w', encoding='utf-8').write(l); open(fi, 'w', encoding='utf-8').write(f)
    xml.dom.minidom.parse(fl); xml.dom.minidom.parse(fi); print(mode, 'OK (XML bien formés)')
