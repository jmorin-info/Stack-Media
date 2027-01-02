#!/usr/bin/env python3
"""Écrans épurés du 29/12/2026 (demande du propriétaire : « moderniser et améliorer le design de la PWA, parfait et épuré »). Garde-fous HORS LIGNE (aucun réseau).
Le changement tient dans UNE feuille de page.html (<style id="epure-20261229">), une section par écran ; une section retirée est sautée.
1. Portée : chaque sélecteur commence par html[data-style="verre"] body:not(.enfants) : Classique et le profil Enfants gardent leur page au pixel ;
   aucun script ne connaît ce bloc (même DOM, même ordre, même texte dans les trois styles ; le changement de style dans Réglages agit à chaud).
2. Rien n'est supprimé : chaque commande ou information déplacée ou repliée est toujours fabriquée par son script, avec son nom accessible, et
   n'est jamais retirée du rendu par display:none (sauf les trois cas listés : ligne « Pour parler » hors focus, chevron décoratif, ligne vide).
3. Les états qui demandent une action ne sont pas déplacés (langue hors préférences, gardé en partie, demandé, supprimé, « Le remettre »).
4. Matière et mouvement : ni flou, ni ombre, ni variable de verre, ni animation ni transition dans ce bloc ; échelle de texte 12/14/16 ; cibles de 44 px.
5. Poids : aucun script touché par ce bloc (rien n'entre dans le premier paquet).
Usage : python3 -I pwa-epure-20261229-tests.py [DOSSIER_APP]"""
import os, re, sys

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0
PORTEE = 'html[data-style="verre"] body:not(.enfants) '


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else " : " + str(detail)[:400]))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


page = lire("page.html")
blocs = re.findall(r'<style id="epure-20261229">(.*?)</style>', page, re.S)
verifier("un seul bloc <style id=\"epure-20261229\"> dans page.html, après la feuille Verre", len(blocs) == 1
         and page.find('<style id="epure-20261229">') > page.find('<style id="verre-20261228">') > 0, len(blocs))
css = blocs[0] if blocs else ""
nu = re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def regles(texte):
    """-> [(sélecteur, déclarations)] ; les blocs @media sont ouverts (un seul niveau)."""
    R, i = [], 0
    while True:
        m = re.compile(r"\s*([^{}]+)\{").match(texte, i)
        if not m:
            break
        tete, j = m.group(1).strip(), m.end()
        if tete.startswith("@"):
            n, k = 1, j
            while n and k < len(texte):
                n += {"{": 1, "}": -1}.get(texte[k], 0)
                k += 1
            R += regles(texte[j:k - 1])
            i = k
        else:
            k = texte.index("}", j)
            R.append((tete, texte[j:k]))
            i = k + 1
    return R


def couper(sel):
    """Sélecteurs d'une liste, sans couper dans les parenthèses."""
    L, n, d = [], 0, 0
    for i, c in enumerate(sel):
        n += {"(": 1, ")": -1}.get(c, 0)
        if c == "," and not n:
            L.append(sel[d:i].strip())
            d = i + 1
    return L + [sel[d:].strip()]


R = regles(nu)
SEL = [s for t, _ in R for s in couper(t)]
verifier("le bloc contient des règles, toutes lues", len(R) >= 5 and nu.count("{") == nu.count("}"), len(R))

# ---------- 1. portée
hors = [s for s in SEL if not s.startswith(PORTEE)]
verifier("chaque sélecteur est borné à Verre, hors profil Enfants (%d sélecteurs)" % len(SEL), SEL and not hors, hors[:3])
verifier("aucune règle sur la racine, le corps ou un sélecteur universel", not [s for s in SEL if re.search(r"(^|[\s>+~])\*", s[len(PORTEE):]) or not s[len(PORTEE):].strip()])
scripts = sorted(n for n in os.listdir(APP) if n.endswith(".js"))
verifier("aucun script ne connaît le bloc (feuille seule : même DOM dans les trois styles, changement de style à chaud)",
         not [n for n in scripts if "epure-20261229" in lire(n)])
dehors = page.replace(blocs[0], "") if blocs else page
verifier("hors du bloc et de son commentaire, page.html ne parle pas des écrans épurés (aucun script en ligne)", dehors.count("epure-20261229") == 1 and "épurés" not in re.sub(r"<!--.*?-->", "", dehors, flags=re.S))
des = lire("design.js")
verifier("le style se pose par un attribut de <html>, lu par la feuille (design.js : data-style, « verre » ou « classique »)",
         'd.setAttribute("data-style",s)' in des and 'localStorage.getItem("style-ui")==="classique"?"classique":"verre"' in des)

# ---------- 4. matière, mouvement, échelle (avant les sections : valable pour tout le bloc)
verifier("aucune matière : ni flou, ni ombre, ni dégradé, ni variable de verre, ni couleur en dur", not re.search(r"backdrop-filter|box-shadow|gradient|--v-|rgba?\(|#[0-9a-fA-F]{3,8}\b", nu),
         re.findall(r"backdrop-filter|box-shadow|gradient|--v-|rgba?\(|#[0-9a-fA-F]{3,8}\b", nu)[:3])
verifier("rien ne bouge : ni animation, ni transition, ni transformation", not re.search(r"animation|transition|transform|@keyframes", nu))
tailles = re.findall(r"font-size:\s*([\d.]+)(px|rem|em|%)?", nu)
verifier("échelle de texte : 14 px seulement (0 pour le libellé remplacé), deux graisses au plus", all((v, u) in (("14", "px"), ("0", "")) for v, u in tailles)
         and set(re.findall(r"font-weight:\s*(\d+)", nu)) <= {"400", "600"}, tailles)
verifier("aucune cible rapetissée sous 44 px", all(int(v) >= 44 for v in re.findall(r"(?:min-height|[^-]height|[^-]width):\s*(\d+)px", nu) if int(v) > 20), re.findall(r"(?:min-height|[^-]height|[^-]width):\s*(\d+)px", nu))
caches = [t for t, d in R if re.search(r"display:\s*none", d)]
PERMIS = ("#as-barre:not(:focus-within) .as-dicter", "#s-cesoir>button>.ic:last-child", ".meta:empty")
verifier("display:none seulement sur : « Pour parler » hors focus, le chevron décoratif, une ligne vide", all(any(t.endswith(p) for p in PERMIS) for t in caches), caches)
verifier("aucun visibility:hidden, opacity:0 ni contenu vidé", not re.search(r"visibility:\s*hidden|opacity:\s*0(?![.\d])|content:\s*(\"\"|none)\s*[;}]", nu))


def section(n):
    m = re.search(r"/\* %s\. (.*?)(?=/\* \d|\Z)" % n, css, re.S)
    return re.sub(r"/\*.*?\*/", "", m.group(0), flags=re.S) if m else None


def sr(decl):
    return "position:absolute" in decl and "width:1px" in decl and "clip-path:inset(50%)" in decl and "display" not in decl


# ---------- Accueil
s = section("1")
if s is None:
    print("  (section 1, Accueil : retirée)")
else:
    assi, soir, acc = lire("assistant.js"), lire("ce_soir.js"), lire("accueil.js")
    verifier("Accueil : le champ de l'assistant est toujours fabriqué et rangé sous la une (assistant.js, accueil.js)",
             'id="as-q0"' in assi and 'aria-label="Demande à l\'assistant"' in assi and 'poser("div","ac-envie")' in acc and "envie.appendChild(b)" in acc)
    verifier("Accueil : « Pour parler… » et son (i) toujours fabriqués (assistant.js), montrés quand le champ a le focus",
             "Pour parler : touche le micro du clavier" in assi and 'aria-controls="as-dicter-i"' in assi and 'p.className="sous as-dicter"' in assi
             and "#ac-envie #as-barre:not(:focus-within) .as-dicter{display:none!important}" in s and ".as-dicter-i{display" not in s)
    verifier("Accueil : l'explication derrière (i) n'est jamais cachée par ce bloc", not [t for t in caches if "as-dicter-i" in t])
    verifier("Accueil : « Que regarder ce soir ? » toujours un bouton qui ouvre la feuille (ce_soir.js), posé après le champ",
             's.id="s-cesoir"' in soir and "Que regarder ce soir" in soir and "Trois idées parmi tes titres" in soir and 'aria-haspopup="dialog"' in soir
             and "if(env)env.after(s)" in soir and 's.firstChild.addEventListener("click"' in soir)
    d = dict((t[len(PORTEE):], x) for t, x in regles(s))
    verifier("Accueil : le libellé de « Ce soir » reste lu (masqué à l'œil seulement), bouton rond de 48 px",
             sr(d.get("#s-cesoir .cs-l", "")) and "width:48px;height:48px;min-height:48px" in d.get("#s-cesoir>button", ""))
    verifier("Accueil : une seule ligne : 48 px pour le champ, 56 px réservés à droite, le rond remonté d'autant",
             "height:48px" in d.get("#ac-envie", "") and "margin:16px 56px 0 0" in d.get("#ac-envie", "") and "margin:-48px 0 0 auto" in d.get("#s-cesoir", ""))
    verifier("Accueil : téléphone et tablette seulement (le grand écran garde sa mise en page)", re.match(r"\s*@media\(max-width:899px\)\{", s) is not None)

# ---------- Fiche (film et série)
s = section("2 et 3")
if s is None:
    print("  (section 2 et 3, Fiche : retirée)")
else:
    aff, notes, vici, rg, vit = lire("affiche.js"), lire("notes.js"), lire("versions_ici.js"), lire("regarder.js"), lire("vitrine.js")
    d = dict((t[len(PORTEE):], x) for t, x in regles(s))
    verifier("Fiche : « Ouvrir dans VLC » toujours un lien posé en tête de fiche avec son texte (affiche.js) ; « Bande-annonce » inchangé",
             'a.className="af-vlc";a.href=u;a.innerHTML=IC_("play")+"Ouvrir dans VLC";h.appendChild(a)' in aff
             and 'class="lire" data-a="ba-ici"' in page and not [t for t in d if ".lire" in t])
    verifier("Fiche : « VLC » : libellé court sans doublon pour VoiceOver, repli sans texte de remplacement, cible de 44 px gardée",
             'content:"VLC";content:"VLC"/""' in d.get("#f-corps .fiche-haut .af-vlc::after", "") and "font-size:0" in d.get("#f-corps .fiche-haut .af-vlc", "")
             and "height" not in d.get("#f-corps .fiche-haut .af-vlc", "") and "min-height:44px;min-width:44px" in aff)
    verifier("Fiche : genres, saga, langue et montages toujours fabriqués (page.html, regarder.js)",
             '<div class="meta">${meta}</div><div class="meta">${esc(genres)}' in page and 'id="f-edlang"' in page and 'p.className="meta rg-mont";p.id="f-montages"' in rg)
    verifier("Fiche : ces lignes passent sous les actions (rang 6, avant le résumé au rang 7), sauf la langue hors préférences",
             "order:6" in d.get("#f-corps .fiche-in .meta+.meta:not(.hors)", "") and "#f-corps>.fiche-txt{order:7" in aff and "#f-corps>.fiche-act{order:4}" in aff
             and 'langue_niveau==="hors"?" hors":""' in page)
    cle = "#f-corps #nt-statut:has(>.nt-stat:is(.garde,.streaming)):not(:has(>button))"
    verifier("Fiche : « Gardé » et « En streaming » sous le résumé (rang 8) ; partiel, demandé, supprimé et « Le remettre » restent sous le titre",
             "order:8" in d.get(cle, "") and len([t for t in d if "nt-statut" in t]) == 1 and "html body #f-corps #nt-statut{order:2" in vit
             and 'class="nt-stat ${esc(s.code)}"' in notes and 'data-nt="remettre"' in notes)
    npy = lire("notes.py")
    verifier("Fiche : « garde » et « streaming » sont de simples constats (notes.py : ni « remettre » ni « garder_possible » pour « garde »)",
             '"garde", "Gardé"' in npy and '"streaming", "En streaming (AllDebrid)"' in npy and '"partiel", "Gardé en partie"' in npy
             and re.search(r'"supprime".*?s\["remettre"\] = profil == "parent"', npy, re.S) is not None)
    verifier("Fiche : « Une seule version chez toi » toujours fabriquée (versions_ici.js), rangée avec l'état du fichier",
             "Une seule version chez toi." in vici and "order:8" in d.get("#f-corps>#vi-une", "") and not [t for t in d if "vi-bloc" in t])
    verifier("Fiche : l'action dorée, sa ligne du dessous et les actions ne sont pas touchées", not [t for t in d if re.search(r"d-principal|d-pr-|fiche-act|vu-ligne|f-titre", t)])
    verifier("Fiche : rien dans les fichiers réservés (garder, versions, bouchons, feuille « Versions et qualité », aperçu) : sélecteurs seulement",
             not [t for t in d if re.search(r"vx-|rg-entree|rg-f|gd-|ap-", t)])

# ---------- Plus
s = section("4")
if s is None:
    print("  (section 4, Plus : retirée)")
else:
    d = dict((t[len(PORTEE):], x) for t, x in regles(s))
    verifier("Plus : l'explication de chaque entrée est masquée à l'œil seulement (lue par VoiceOver), entrées de 48 px",
             sr(d.get("#menu-plus :is(a,.d-ligne,#b-aide) small", "")) and "min-height:48px" in d.get("#menu-plus :is(a,.d-ligne,#b-aide)", "") and len(d) == 2)
    ENTREES = (("page.html", "Gardés<small>Gardés et supprimés récemment</small>"), ("page.html", "Bilan<small>Visionnage, ménage, rétrospective</small>"),
               ("navigation.js", "Demandes<small>Ce qui est en route</small>"), ("notifs.js", '"Notifications","Arrivées, sorties, problèmes"'),
               ("notifs.js", '"Cette nuit","Ce que la station a fait pendant que tu dormais"'), ("gestes.js", "Tes goûts<small>Ce que tu as écarté ou demandé en plus</small>"),
               ("design.js", "Pour toi<small>Suggestions d'après tes goûts, et pourquoi</small>"), ("vus.js", "Mes notes<small>Changer ou retirer une note</small>"),
               ("mes_disques.js", "Mes disques<small>Ranger les copies de tes disques</small>"), ("sante.js", "Santé de la médiathèque<small>Liens, place, qualité, langues</small>"),
               ("design.js", "Catalogue complet<small>Tout le catalogue, dans un nouvel onglet</small>"), ("design.js", "Réglages<small>Apparence (clair, sombre, automatique), profils</small>"),
               ("design_suite.js", "Changer de profil<small>Qui regarde ?</small>"))
    manque = [x for n, x in ENTREES if x not in lire(n)]
    verifier("Plus : les %d entrées et leurs explications sont toujours fabriquées par leurs scripts" % len(ENTREES), not manque, manque)
    verifier("Plus : aucune explication n'est un état (textes fixes dans les sources : pas de gabarit dans <small>)",
             not [x for n, x in ENTREES if "${" in x])
    verifier("Plus : le bouton « Fermer » du bas et l'ordre des entrées ne sont pas touchés", not [t for t in d if re.search(r"d-bas-fermer|data-mv|order", t + d[t])])

# ---------- Réglages
s = section("5")
if s is None:
    print("  (section 5, Réglages : retirée)")
else:
    suite = lire("design_suite.js")
    d = dict((t[len(PORTEE):], x) for t, x in regles(s))
    verifier("Réglages : toutes les règles sont bornées à la feuille des Réglages", all(t.startswith("dialog.d-reglages ") for t in d), list(d))
    verifier("Réglages : ni réglage ni note retiré (aucun display, aucune hauteur imposée)", not re.search(r"display|(?<!line-)height:\s*\d|overflow|clip", "".join(d.values())))
    verifier("Réglages : groupes, segments et notes toujours fabriqués (design_suite.js)",
             all(x in suite for x in ('<h3 class="d-groupe">Apparence</h3>', '<h3 class="d-groupe">Style</h3>', '<h3 class="d-groupe">À la une</h3>', '<h3 class="d-groupe">Profil</h3>',
                                      '<h3 class="d-groupe">Aide</h3>', 'data-style-v="${x}"', '<p class="d-note">Automatique suit le réglage clair ou sombre')))
    verifier("Réglages : titres de groupe à 14 px, graisse 600, texte secondaire ; marge unique (segments et notes sans retrait)",
             "font-size:14px;font-weight:600" in d.get("dialog.d-reglages h3.d-groupe", "") and "color:var(--t2)" in d.get("dialog.d-reglages h3.d-groupe", "")
             and d.get("dialog.d-reglages .d-seg") == "margin:0 0 8px" and d.get("dialog.d-reglages .d-note") == "padding:0 0 4px")
    verifier("Réglages : le choix « Style » agit sans recharger (design_suite.js appelle designStyle.choisir)", "window.designStyle.choisir(sv.dataset.styleV)" in suite)

# ---------- échelle des écarts
ecarts = sorted(set(int(v) for dcl in re.findall(r"(?:margin[a-z-]*|padding[a-z-]*|gap):([^;}]+)", nu) for v in re.findall(r"(\d+)px", dcl)))
verifier("marges et rembourrages sur l'échelle 4/8/12/16/24 (48 et 56 : la ligne d'outils de 48 px et son écart de 8)", set(ecarts) <= {4, 8, 12, 16, 24, 48, 56}, ecarts)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
