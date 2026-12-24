# Exécuté SUR LA BOX : python3 -I - appliquer|reappliquer|retour|etat < patch-skin.py
# Badges de disponibilité (service media-demandes, add-on plugin.video.mes.suggestions) pour Arctic Fuse 3 :
#   - bandeau en HAUT des affiches (Layout_Poster et Layout_Landscape) : « Dispo », « Bientôt · 12 mars », « Au cinéma », « Dans ta médiathèque », « 45 % »...
#   - bandeau détaillé en tête de la fiche (DialogVideoInfo.xml) : « Disponible maintenant (VO + VF) », « Au cinéma depuis le … (sortie vidéo prévue le …) »...
# Source des valeurs, par ordre : ListItem.Property(DispoCode|DispoLabel|DispoDetail) (rangées de l'add-on), sinon propriétés de la fenêtre Home
# Dispo.<movie|tv>.<tmdb_id>.Code|Label|Detail (publiées par le service de l'add-on) pour les éléments TMDb Helper (ListItem.Property(tmdb_id|tmdb_type)).
# Idempotent. Copies : *.avant-dispo (une mise à jour du skin efface le patch : relancer « appliquer »).
# v2 (18/12/2026) : Kodi 21 n'analyse ni $VAR[...] ni $INFO[...] dans une condition booléenne (« Misplaced [ », condition fausse, badge jamais
#   affiché). Plus aucune <visible> : couleur et fond arrivent comme VALEURS (DispoCouleur / DispoFond, posés par l'add-on et le service
#   seulement quand le badge existe) ; texture vide = rien de dessiné, label vide = rien d'affiché. Les conditions des variables ne portent que
#   sur ListItem.Property(...) en dur. « appliquer » remplace automatiquement un bloc v1 (marqueur de version), « reappliquer » force retour + pose.
import os, re, sys
D = "/storage/.kodi/addons/skin.arctic.fuse.3/1080i/"
FL, FD = D + "Includes_Layouts.xml", D + "DialogVideoInfo.xml"
D1, D2 = "<!-- DISPO-BADGE:debut -->", "<!-- DISPO-BADGE:fin -->"
I1, I2 = "<!-- DISPO-BADGE-APPEL:debut -->", "<!-- DISPO-BADGE-APPEL:fin -->"
F1, F2 = "<!-- DISPO-FICHE:debut -->", "<!-- DISPO-FICHE:fin -->"
V_AFF, V_FICHE = "<!-- DISPO-BADGE:v2 -->", "<!-- DISPO-FICHE:v2 -->"


def var(nom, champ):
    return """    <variable name="%s">
        <value condition="!String.IsEmpty(ListItem.Property(Dispo%s))">$INFO[ListItem.Property(Dispo%s)]</value>
        <value condition="String.IsEqual(ListItem.Property(tmdb_type),movie) + !String.IsEmpty(ListItem.Property(tmdb_id))">$INFO[Window(Home).Property(Dispo.movie.$INFO[ListItem.Property(tmdb_id)].%s)]</value>
        <value condition="String.IsEqual(ListItem.Property(tmdb_type),tv) + !String.IsEmpty(ListItem.Property(tmdb_id))">$INFO[Window(Home).Property(Dispo.tv.$INFO[ListItem.Property(tmdb_id)].%s)]</value>
    </variable>
""" % (nom, champ, champ, champ, champ)


DEFINITION = D1 + "\n    " + V_AFF + "\n" + var("DispoLabelVar", "Label") + var("DispoDetailVar", "Detail") + var("DispoCouleurVar", "Couleur") \
    + var("DispoFondVar", "Fond") + """    <include name="Object_DispoBadge">
        <definition>
            <control type="group">
                <left>10</left>
                <right>10</right>
                <top>10</top>
                <height>34</height>
                <control type="image">
                    <texture colordiffuse="$VAR[DispoCouleurVar]" border="20">$VAR[DispoFondVar]</texture>
                </control>
                <control type="label">
                    <left>6</left>
                    <right>6</right>
                    <font>font_tiny_bold</font>
                    <textcolor>FFFFFFFF</textcolor>
                    <shadowcolor>FF000000</shadowcolor>
                    <align>center</align>
                    <aligny>center</aligny>
                    <scroll>false</scroll>
                    <label>$VAR[DispoLabelVar]</label>
                </control>
            </control>
        </definition>
    </include>
    """ + D2 + "\n    "

APPEL = "\n                    " + I1 + '<include content="Object_DispoBadge" />' + I2

FICHE = "\n        " + F1 + "\n        " + V_FICHE + """
        <control type="group">
            <right>70</right>
            <top>34</top>
            <width>760</width>
            <height>46</height>
            <control type="image">
                <texture colordiffuse="$VAR[DispoCouleurVar]" border="20">$VAR[DispoFondVar]</texture>
            </control>
            <control type="label">
                <left>20</left>
                <right>20</right>
                <font>font_small_bold</font>
                <textcolor>FFFFFFFF</textcolor>
                <shadowcolor>FF000000</shadowcolor>
                <align>center</align>
                <aligny>center</aligny>
                <scroll>false</scroll>
                <label>$VAR[DispoDetailVar]</label>
            </control>
        </control>
        """ + F2


def lire(f):
    return open(f, encoding="utf-8").read()


def ecrire(f, s):
    open(f + ".tmp", "w", encoding="utf-8").write(s)
    os.replace(f + ".tmp", f)


def sauve(f):
    if not os.path.exists(f + ".avant-dispo"):
        ecrire(f + ".avant-dispo", lire(f))


def ancre_layout(s, nom):
    debut = s.index('<include name="%s">' % nom)
    fin = s.index("</include>", s.index("</definition>", debut))
    ancre = s.index('<include content="Object_SelectBox" condition="$PARAM[selected]">', debut)
    assert ancre < fin, "ancre hors de " + nom
    return debut, s.rfind("\n", 0, ancre)


def appliquer():
    s, d = lire(FL), lire(FD)
    if (D1 in s and V_AFF not in s) or (F1 in d and V_FICHE not in d):
        print("ancienne version (v1) détectée : retrait avant pose")
        retour()
    s = lire(FL)
    if D1 not in s:
        sauve(FL)
        for nom in ("Layout_Landscape", "Layout_Poster"):               # de bas en haut : les positions du haut ne bougent pas
            debut, ligne = ancre_layout(s, nom)
            s = s[:ligne] + APPEL + s[ligne:]
        debut = s.index('<include name="Layout_Poster">')
        s = s[:debut] + DEFINITION + s[debut:]
        ecrire(FL, s)
        print("affiches : badge posé")
    else:
        print("affiches : déjà posé")
    d = lire(FD)
    if F1 not in d:
        sauve(FD)
        i = d.index("<controls>") + len("<controls>")
        d = d[:i] + FICHE + d[i:]
        ecrire(FD, d)
        print("fiche : badge posé")
    else:
        print("fiche : déjà posé")


def retour():
    s = lire(FL)
    s = re.sub(re.escape(D1) + r".*?" + re.escape(D2) + r"\n    ", "", s, flags=re.S)
    s = re.sub(r"\n\s*" + re.escape(I1) + r".*?" + re.escape(I2), "", s, flags=re.S)
    ecrire(FL, s)
    d = lire(FD)
    d = re.sub(r"\n\s*" + re.escape(F1) + r".*?" + re.escape(F2), "", d, flags=re.S)
    ecrire(FD, d)
    print("badges retirés")


def reappliquer():
    retour()
    appliquer()


def etat():
    s, d = lire(FL), lire(FD)
    print("affiches :", ("présent v2" if V_AFF in s else "présent v1") if D1 in s and I1 in s else "absent",
          "| fiche :", ("présent v2" if V_FICHE in d else "présent v1") if F1 in d else "absent",
          "| copies :", "oui" if os.path.exists(FL + ".avant-dispo") else "non")


{"appliquer": appliquer, "reappliquer": reappliquer, "retour": retour, "etat": etat}[sys.argv[1]]()
