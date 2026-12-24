# construire.py : fabrique Inter-{Regular,Light,Bold}-CJK.ttf. Entrées dans le dossier courant : Inter-Regular/Light/Bold.ttf (fonts/ du skin), RobotoCJKSC-Regular/Bold.ttf
# (resource.font.robotocjksc), db-chars.txt (caractères CJK de la base vidéo, facultatif mais lu). Sortie : les 3 *-CJK.ttf (métriques verticales d analyse = celles d Inter).
import sys, io
from fontTools import subset, merge
from fontTools.ttLib import TTFont
def jis1():
    s=set()
    for a in range(0x30,0x75):   # niveaux 1 et 2 (JIS X 0208)
        for b in range(0xA1,0xFF):
            try: s.add(bytes([a|0x80,b]).decode('euc_jp'))
            except Exception: pass
    return s
cp=set()
for a,b in [(0x3000,0x303F),(0x3040,0x30FF),(0x31F0,0x31FF),(0xFF00,0xFFEF),(0x2010,0x2027),(0x2190,0x21FF),(0x25A0,0x25CF)]:
    cp.update(range(a,b+1))
cp.update(ord(c) for c in jis1())
for a in range(0xB0,0xC9):
    for b in range(0xA1,0xFF):
        try: cp.add(ord(bytes([a,b]).decode('euc_kr')))
        except Exception: pass
cp.update(ord(c) for c in open('db-chars.txt',encoding='utf8').read())
# on ne garde que ce qui manque a Inter
def construire(inter,cjk,out):
    base=TTFont(inter); have=set(base.getBestCmap())
    want=sorted(c for c in cp if c not in have)
    o=subset.Options(); o.layout_features=[]; o.hinting=False; o.notdef_outline=False; o.name_IDs=[]; o.drop_tables+=['GSUB','GPOS','GDEF','vhea','vmtx','VORG','BASE','JSTF','MATH','DSIG','kern']
    f=TTFont(cjk); s=subset.Subsetter(o); s.populate(unicodes=want); s.subset(f)
    f.save('/tmp/cjk-sub.ttf')
    m=merge.Merger(); font=m.merge([inter,'/tmp/cjk-sub.ttf'])
    # les métriques verticales sont celles d'Inter d'origine (la fusion prend le maximum des deux polices : interligne du skin agrandi de 6 %, résumé écrêté)
    for t, champs in (('head', ('xMin', 'yMin', 'xMax', 'yMax')), ('hhea', ('ascent', 'descent', 'lineGap')),
                      ('OS/2', ('sTypoAscender', 'sTypoDescender', 'sTypoLineGap', 'usWinAscent', 'usWinDescent'))):
        for c in champs: setattr(font[t], c, getattr(base[t], c))
    font.recalcBBoxes = False; font.save(out)
    print(out,len(want),len(font.getGlyphOrder()))
construire('Inter-Regular.ttf','RobotoCJKSC-Regular.ttf','Inter-Regular-CJK.ttf')
construire('Inter-Light.ttf','RobotoCJKSC-Regular.ttf','Inter-Light-CJK.ttf')
construire('Inter-Bold.ttf','RobotoCJKSC-Bold.ttf','Inter-Bold-CJK.ttf')
