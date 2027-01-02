#!/usr/bin/env python3
"""verre-liquide (29/12/2026, demande du propriétaire : « améliorer le rendu liquid glass ») : garde-fous HORS LIGNE du style Verre de la page (aucun réseau, aucun navigateur).
1. portée : chaque règle des blocs verre-20261228 et verre-liquide-20261229 commence par html[data-style="verre"] ; hors jetons, elle exige body:not(.enfants)
   (Classique et profil Enfants inchangés) ;
2. matière : flou (backdrop-filter) seulement sur les éléments fixes et les feuilles, jamais par filtre SVG (url() : WebKit l'ignore), jamais sur une carte,
   une tuile, une liste ; feuilles à .97 au moins ; plus de halo doré ; contenu sans contour ;
3. replis : prefers-reduced-transparency, @supports not (backdrop-filter), prefers-contrast, prefers-reduced-motion (toute transition et toute pression dedans) ;
   aucune animation, aucune taille de texte, appui long (-webkit-touch-callout) et message (#msg) non touchés ;
4. contrastes AA calculés sur fond composé (page claire, page sombre, image blanche, image noire), avec les valeurs LUES dans la page.
Usage : python3 -I verre-liquide-20261229-tests.py [DOSSIER_APP]"""
import os, re, sys

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else " : " + str(detail)[:400]))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


page, design = lire("page.html"), lire("design.js")


def bloc(ident):
    m = re.search(r'<style id="%s">(.*?)</style>' % re.escape(ident), page, re.S)
    return re.sub(r"/\*.*?\*/", "", m.group(1), flags=re.S) if m else ""


def regles(css, contexte=""):
    """[(contexte @, sélecteur, déclarations)] ; les blocs @media / @supports sont dépliés (un niveau d'imbrication suffit ici, deux acceptés)."""
    r, i = [], 0
    while i < len(css):
        j = css.find("{", i)
        if j < 0:
            break
        tete, n, k = css[i:j].strip(), 1, j + 1
        while n and k < len(css):
            n += {"{": 1, "}": -1}.get(css[k], 0)
            k += 1
        corps = css[j + 1:k - 1]
        if tete.startswith("@"):
            r += regles(corps, (contexte + " " + tete).strip())
        else:
            r.append((contexte, tete, corps))
        i = k
    return r


def selecteurs(tete):
    """découpe sur les virgules de premier niveau (pas celles de :is(), :not())."""
    r, n, d = [], 0, 0
    for i, c in enumerate(tete):
        n += {"(": 1, ")": -1}.get(c, 0)
        if c == "," and not n:
            r.append(tete[d:i].strip())
            d = i + 1
    return r + [tete[d:].strip()]


VERRE, LIQUIDE, IDEES, ERGO = bloc("verre-20261228"), bloc("verre-liquide-20261229"), bloc("idees-ergonomie-20261229"), bloc("ergonomie-20261229")
R = regles(VERRE) + regles(LIQUIDE)
verifier("blocs verre-20261228 et verre-liquide-20261229 présents, le second après les blocs d'ergonomie",
         bool(VERRE) and bool(LIQUIDE) and page.find('id="verre-20261228"') < page.find('id="idees-ergonomie-20261229"') < page.find('id="verre-liquide-20261229"'))

# ---------- 1. portée
JETONS = re.compile(r'^html\[data-style="verre"\](\[data-theme="clair"\])?$')
PORTEE = re.compile(r'^html\[data-style="verre"\](\[data-theme="clair"\]|:not\(\[data-theme="clair"\]\))? body(\.[\w-]+)*:not\(\.enfants\)')
hors = [s for _, t, c in R for s in selecteurs(t) if not (PORTEE.match(s) or (JETONS.match(s) and all(d.strip().startswith("--") for d in c.split(";") if d.strip())))]
verifier("chaque règle est bornée au Verre et écarte le profil Enfants (%d règles)" % len(R), len(R) > 40 and not hors, hors[:3])
verifier("les règles sans body:not(.enfants) ne posent que des jetons --v-*", all(d.strip().startswith("--v-") for _, t, c in R if all(JETONS.match(s) for s in selecteurs(t)) for d in c.split(";") if d.strip()))

# ---------- 2. matière
FLOU_PERMIS = ("#nav5", "dialog.d-feuille", "dialog.vu-feuille", "dialog#d-conf", "#menu-plus", "#d-une .d-une-bt button.d-rond", ".fiche-haut:not(:has(iframe,video))")
flous = [(t, c) for _, t, c in R + regles(IDEES) + regles(ERGO) if "backdrop-filter" in c]
mal = [s for t, c in flous for s in selecteurs(t) if not any(p in s for p in FLOU_PERMIS)]
verifier("flou seulement sur la barre, la loupe, les feuilles, le menu Plus et les boutons posés sur une image (%d règles)" % len(flous), len(flous) >= 4 and not mal, mal[:3])
verifier("aucun flou sur une carte, une tuile, une affiche, une liste, une puce",
         not [t for t, c in flous if re.search(r"\.(carte|tuile|evt|kpi|bloc|opt|d-liste|d-ligne|puce|vis|ac-c|md-t)\b", t.replace(":not(.enfants)", ""))])
tout = VERRE + LIQUIDE
verifier("pas de réfraction simulée : aucun filtre SVG (url()) dans un backdrop-filter ni dans --v-flou*", not re.search(r"(backdrop-filter|--v-flou(-b)?):[^;}]*url\(", tout))
verifier("chaque backdrop-filter a son -webkit-backdrop-filter (WebKit avant 18)", all(c.count("-webkit-backdrop-filter:") * 2 == c.count("backdrop-filter:") for _, c in flous))


def jetons(theme):
    """jetons --v-* et couleurs de la page pour un thème ; les var() sont résolues."""
    v = {}
    if theme == "sombre":
        v.update(re.findall(r"--([\w-]+):([^;}]+)", re.search(r":root,:root:root\{(--s0:[^}]*)\}", design).group(1)))
        v.update(re.findall(r"--([\w-]+):([^;}]+)", re.search(r":root:root\{(--sur-t1:[^}]*)\}", design).group(1)))
    else:
        v.update(re.findall(r"--([\w-]+):([^;}]+)", re.search(r'html\[data-theme="clair"\]:root:root\{([^}]*)\}', design).group(1)))
    for _, t, c in regles(VERRE):
        if t == 'html[data-style="verre"]' or (theme == "clair" and t == 'html[data-style="verre"][data-theme="clair"]'):
            v.update(re.findall(r"--([\w-]+):((?:[^;()]|\([^()]*(?:\([^()]*\)[^()]*)*\))+)", c))
    return {k: x.strip() for k, x in v.items()}


def couleur(txt):
    txt = txt.strip()
    m = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", txt)
    if m:
        h = m.group(1) if len(m.group(1)) == 6 else "".join(x * 2 for x in m.group(1))
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (1.0,)
    m = re.fullmatch(r"rgba?\(([^)]*)\)", txt)
    p = [float(x) for x in m.group(1).split(",")]
    return (p[0], p[1], p[2], p[3] if len(p) > 3 else 1.0)


def sur(dessus, fond):
    """couleur (r,v,b,a) posée sur un fond opaque (r,v,b)."""
    a = dessus[3]
    return tuple(dessus[i] * a + fond[i] * (1 - a) for i in range(3))


def lum(c):
    f = lambda x: (x / 255 / 12.92) if x / 255 <= 0.03928 else ((x / 255 + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])


def contraste(a, b):
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


S, C = jetons("sombre"), jetons("clair")
verifier("vrai noir en sombre (#000) et laiton #D4A54A gardés", couleur(S["s0"])[:3] == (0, 0, 0) and S["laiton"].upper() == "#D4A54A" and S["laiton-fond"].upper() == "#D4A54A" and C["laiton-fond"].upper() == "#D4A54A")
verifier("feuilles presque opaques (.97 au moins) dans les deux thèmes : la lecture avant l'effet", couleur(S["v-feuille"])[3] >= .97 and couleur(C["v-feuille"])[3] >= .97, (S["v-feuille"], C["v-feuille"]))
verifier("plus de halo doré sous les boutons principaux", not re.search(r"box-shadow:[^;}]*\d+px \d+px \d+px rgba\(212,165,74", tout))
cartes = [c for _, t, c in R if ".carte:not(.m-sq)" in t]
verifier("contenu (cartes, listes) sans contour : ombre --v-carte seule, nulle en sombre", len(cartes) == 1 and "box-shadow:var(--v-carte)!important" in cartes[0] and S["v-carte"] == "0 0 transparent")
verifier("contours fins des boutons gardés (validés par le propriétaire) : --v-bord = contour + reflet du haut + ombre du bas",
         S["v-bord"] == "inset 0 0 0 1px var(--v-trait),inset 0 1px 0 var(--v-haut),inset 0 -1px 0 var(--v-bas)" and tout.count("box-shadow:var(--v-bord)") >= 4)
nav = [c for _, t, c in regles(VERRE) if t.endswith("#nav5") and "border-radius" in c][0]
verifier("rayons concentriques : barre 33 px (66 px de haut), marge 5 px, pastille de l'onglet 28 px ; barre sans bordure",
         "border-radius:33px!important" in nav and "padding:5px!important" in nav and "border:" not in nav.replace("border-radius", "") and "#onglet-plus{border-radius:28px!important}" in VERRE)
verifier("bords de défilement : fondu sous l'en-tête (plus de trait) et sous la barre, sur des éléments fixes, sans flou",
         "header::after{" in LIQUIDE and ".d-replie header{box-shadow:none}" in LIQUIDE and 'body:not(.enfants)::after{content:"";position:fixed;' in LIQUIDE and "pointer-events:none" in LIQUIDE and "backdrop-filter" not in LIQUIDE)

# ---------- 3. replis
verifier("repli opaque : prefers-reduced-transparency et @supports not (backdrop-filter) remettent fonds pleins et retirent le flou",
         all(len([1 for x, t, c in regles(VERRE) if cle in x and "--v-barre:var(--s1)" in c and "--v-feuille:var(--s1)" in c and "--v-flou:none" in c and "--v-flou-b:none" in c and "--v-image:rgba(0,0,0,.72)" in c]) == 1
             for cle in ("prefers-reduced-transparency:reduce", "@supports not")))
verifier("prefers-contrast:more : surfaces pleines, contours francs, cartes cernées",
         any("prefers-contrast:more" in x and "--v-barre:var(--s1)" in c and "--v-trait:var(--t3)" in c and "--v-flou:none" in c and "--v-carte:inset" in c for x, t, c in regles(LIQUIDE)))
bouge = [(x, t) for x, t, c in R if re.search(r"(^|;)\s*(transition|transform|animation)[\w-]*:", c) and "prefers-reduced-motion:no-preference" not in x and "transition:none" not in c]
verifier("mouvement réduit : toute transition et toute pression sont sous prefers-reduced-motion:no-preference", not bouge, bouge[:2])
verifier("rien d'animé au repos ni rejoué à la reconstruction d'une liste : aucune animation, aucun @keyframes", "@keyframes" not in tout and not re.search(r"[;{]\s*animation", tout))
durees = [float(x) for x in re.findall(r"transition:[^}]*", tout) for x in re.findall(r"(\.\d+)s", x)]
verifier("transitions courtes (0,2 s au plus)", durees and max(durees) <= .2, durees)
verifier("aucune taille de texte, appui long (-webkit-touch-callout) et user-select non touchés, #msg et dialogues non visés hors feuilles",
         "font-size" not in tout and "touch-callout" not in tout and "user-select" not in tout and "#msg" not in tout)
verifier("aucun émoji ni image externe dans les blocs", not re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", tout) and "http" not in tout.replace("http://www.w3.org/2000/svg", ""))

# ---------- 4. contrastes (WCAG 2, AA : 4,5 pour le texte, 3 pour les icônes)
BLANC, NOIR = (255, 255, 255), (0, 0, 0)
fondu = [float(x) / 100 for x in re.findall(r"var\(--s0\) (\d+)%", [c for _, t, c in regles(LIQUIDE) if t.endswith(":not(.enfants)::after")][0])]   # [sous les libellés, au sommet de la barre]
reflet_i = max(float(x) for x in re.findall(r"rgba\(255,255,255,(\.\d+)\)", S["v-reflet-i"]))
lumin = float(re.search(r"brightness\((\.\d+)\)", S["v-flou-b"]).group(1))
mini = []


def mesure(nom, texte, fond, seuil=4.5):
    c = contraste(couleur(texte)[:3], fond)
    mini.append((round(c, 2), nom))
    verifier("%s : %.2f:1 (seuil %s)" % (nom, c, seuil), c >= seuil)


for nom, J in (("sombre", S), ("clair", C)):
    s0, reflet = couleur(J["s0"])[:3], max(float(x) for x in re.findall(r"rgba\(255,255,255,(\.\d+)\)", J["v-reflet"]))
    for image, quoi in ((BLANC, "image blanche"), (NOIR, "image noire"), (s0, "page")):
        # libellés : zone du fondu plein, reflet presque nul (58 % de la hauteur) ; icônes : fondu entre les deux valeurs, reflet à 20 % de la hauteur
        bas = sur(couleur(J["v-barre"]), sur(s0 + (fondu[0],), image))
        haut = sur((255, 255, 255, reflet * (1 - 20 / 60)), sur(couleur(J["v-barre"]), sur(s0 + (fondu[0] - (fondu[0] - fondu[1]) * 22.7 / 36,), image)))
        mesure("barre %s sur %s, onglet inactif" % (nom, quoi), J["t2"], bas)
        mesure("barre %s sur %s, onglet actif (pastille)" % (nom, quoi), J["laiton"], sur(couleur(J["v-pastille"]), bas))
        mesure("barre %s sur %s, icône inactive" % (nom, quoi), J["t2"], haut, 3)
        mesure("barre %s sur %s, icône active (pastille)" % (nom, quoi), J["laiton"], sur(couleur(J["v-pastille"]), haut), 3)
    for surf, fond_s in (("page", s0), ("feuille sur image blanche", sur(couleur(J["v-feuille"]), BLANC)), ("feuille sur image noire", sur(couleur(J["v-feuille"]), NOIR))):
        for t in ("t1", "t2", "t3"):
            mesure("%s, %s, texte %s" % (nom, surf, t), J[t], fond_s)
        mesure("%s, %s, pilule de verre (t1)" % (nom, surf), J["t1"], sur(couleur(J["v-fond2"]), fond_s))
        mesure("%s, %s, pilule de verre pressée (t1)" % (nom, surf), J["t1"], sur(couleur(J["v-fond3"]), fond_s))
    for t in ("t1", "t2", "t3"):
        mesure("%s, carte sur la page, texte %s" % (nom, t), J[t], sur(couleur(J["v-fond"]), s0))
        mesure("%s, élément d'une carte (fond2 sur carte), texte %s" % (nom, t), J[t], sur(couleur(J["v-fond2"]), sur(couleur(J["v-fond"]), s0)))
    mesure("%s, puce au repos (t1)" % nom, J["t1"], sur(couleur(J["v-fond2"]), s0))
    mesure("%s, segment choisi (t1)" % nom, J["t1"], sur(couleur(J["v-sel"]), sur(couleur(J["v-fond2"]), s0)))
    mesure("%s, champ de l'assistant, texte d'invite (t3)" % nom, J["t3"], sur(couleur(J["v-fond2"]), s0))
    mesure("%s, bouton doré (--sur-laiton sur --laiton-fond)" % nom, J["sur-laiton"], couleur(J["laiton-fond"])[:3])
# boutons posés sur une image (texte clair #F2EEE6, identique dans les deux thèmes) : le flou assombrit l'image (brightness), puis teinte, puis reflet (au plus fort)
for image, quoi in ((BLANC, "image blanche"), (NOIR, "image noire")):
    mesure("bouton sur %s (verre fumé)" % quoi, "#F2EEE6", sur((255, 255, 255, reflet_i), sur(couleur(S["v-image"]), tuple(x * lumin for x in image))))
mesure("bouton sur image blanche, sans flou (repli : teinte .72)", "#F2EEE6", sur((0, 0, 0, .72), BLANC))
mesure("bouton sur image blanche, contraste accru (teinte .8)", "#F2EEE6", sur((0, 0, 0, .8), BLANC))
verifier("valeurs du repli lues dans la page (teinte .72 sans flou, .8 en contraste accru)", "--v-image:rgba(0,0,0,.72)" in VERRE and "--v-image:rgba(0,0,0,.8)" in LIQUIDE)
mini.sort()
print("  (plus faibles : " + " ; ".join("%s %.2f" % (n, c) for c, n in mini[:4]) + ")")

print("\nverre-liquide : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
