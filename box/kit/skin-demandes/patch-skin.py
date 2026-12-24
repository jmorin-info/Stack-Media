# Exécuté SUR LA BOX : python3 -I - appliquer|retour|etat < patch-skin.py
# Ajoute à Arctic Fuse 3 (Includes_Layouts.xml) une barre de téléchargement + un libellé court sur les affiches (Layout_Poster) pour les
# éléments qui portent la propriété DemandeLabel (rangée « En cours de téléchargement », liste « Mes demandes » du plugin). Les autres affiches
# (TMDb Helper, bibliothèque) ne sont pas touchées : voir la limite décrite dans _variable.
# Idempotent. Sauvegarde : Includes_Layouts.xml.avant-demandes (une mise à jour du skin efface le patch : relancer « appliquer »).
import os, re, sys
F = "/storage/.kodi/addons/skin.arctic.fuse.3/1080i/Includes_Layouts.xml"
B = F + ".avant-demandes"
D1, D2 = "<!-- DEMANDES-BARRE:debut -->", "<!-- DEMANDES-BARRE:fin -->"
I1, I2 = "<!-- DEMANDES-BARRE-APPEL:debut -->", "<!-- DEMANDES-BARRE-APPEL:fin -->"

def _variable(nom, propre):
    """Variable de skin : valeur de la propriété DemandeXxx posée par le plugin sur l'élément (vide pour toutes les autres affiches : aucun effet).
    Limite connue : Kodi ne sait pas comparer deux infolabels ni imbriquer $INFO/$VAR dans une condition ou un nom de propriété ; la barre ne peut donc
    pas être posée sur les fiches TMDb Helper / bibliothèque à partir d'une table d'identifiants TMDb (essais du 14/12 : « Error parsing boolean expression »)."""
    return "\n".join(['    <variable name="%s">' % nom,
                      '        <value condition="!String.IsEmpty(ListItem.Property(DemandeLabel))">%s</value>' % propre,
                      "    </variable>"])


DEFINITION = D1 + "\n" + "\n".join([
    _variable("DemandeLabelVar", "$INFO[ListItem.Property(DemandeLabel)]"),
    _variable("DemandeBarreVar", "$INFO[ListItem.Property(DemandeBarre)]"),
    _variable("DemandeCouleurVar", "$INFO[ListItem.Property(DemandeCouleur)]"),
    _variable("DemandeBandeauVar", "common/gradient-v.png"),
]) + """
    <!-- Barre de téléchargement sur l'affiche : bandeau sombre en bas, libellé court, barre -->
    <include name="Object_DemandeBarre">
        <definition>
            <control type="group">
                <left>0</left>
                <right>0</right>
                <bottom>0</bottom>
                <height>130</height>
                <control type="image">
                    <texture colordiffuse="FF000000">$VAR[DemandeBandeauVar]</texture>
                </control>
                <control type="textbox">
                    <left>12</left>
                    <right>12</right>
                    <bottom>30</bottom>
                    <height>54</height>
                    <font>font_tiny_bold</font>
                    <textcolor>FFFFFFFF</textcolor>
                    <shadowcolor>FF000000</shadowcolor>
                    <align>center</align>
                    <aligny>center</aligny>
                    <autoscroll>false</autoscroll>
                    <label>$VAR[DemandeLabelVar]</label>
                </control>
                <control type="image">
                    <left>14</left>
                    <right>14</right>
                    <bottom>14</bottom>
                    <height>10</height>
                    <aspectratio>stretch</aspectratio>
                    <colordiffuse>$VAR[DemandeCouleurVar]</colordiffuse>
                    <texture>$VAR[DemandeBarreVar]</texture>
                </control>
            </control>
        </definition>
    </include>
    """ + D2 + "\n    "

APPEL = "\n                    " + I1 + '<include content="Object_DemandeBarre" />' + I2


def lire():
    return open(F, encoding="utf-8").read()


def appliquer():
    s = lire()
    if D1 in s:
        print("déjà appliqué")
        return
    if not os.path.exists(B):
        open(B, "w", encoding="utf-8").write(s)
    debut = s.index('<include name="Layout_Poster">')
    ancre = s.index('<include content="Object_SelectBox" condition="$PARAM[selected]">', debut)
    fin_poster = s.index("</include>", s.index("</definition>", debut))
    assert ancre < fin_poster, "ancre hors de Layout_Poster"
    # ancre : début de la ligne de l'include SelectBox
    ligne = s.rfind("\n", 0, ancre)
    s = s[:ligne] + APPEL + s[ligne:]
    s = s[:debut] + DEFINITION + s[debut:]
    open(F + ".tmp", "w", encoding="utf-8").write(s)
    os.replace(F + ".tmp", F)
    print("patch appliqué (copie : %s)" % B)


def retour():
    s = lire()
    s = re.sub(re.escape(D1) + r".*?" + re.escape(D2) + r"\n    ", "", s, flags=re.S)
    s = re.sub(r"\n\s*" + re.escape(I1) + r".*?" + re.escape(I2), "", s, flags=re.S)
    open(F + ".tmp", "w", encoding="utf-8").write(s)
    os.replace(F + ".tmp", F)
    print("patch retiré")


def etat():
    s = lire()
    print("patch :", "présent" if D1 in s and I1 in s else "absent", "| copie :", "oui" if os.path.exists(B) else "non")


{"appliquer": appliquer, "retour": retour, "etat": etat}[sys.argv[1]]()
