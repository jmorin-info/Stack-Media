#!/usr/bin/env python3
"""guide-sommaire.py : régénère le sommaire de GUIDE.md à partir des titres (## et ###) des trois fichiers du guide
(plan/GUIDE-USAGE.md, plan/GUIDE-EXPLOITATION.md, plan/GUIDE-HISTORIQUE.md). Créé le 22/12/2026 avec la scission du guide.
  --simuler   : affiche le sommaire, n'écrit rien (et dit s'il diffère de celui de GUIDE.md)
  --appliquer : réécrit GUIDE.md entre les repères <!-- SOMMAIRE:DEBUT --> et <!-- SOMMAIRE:FIN --> (copie GUIDE.md.avant-sommaire à côté de /tmp)
Les titres dans des blocs de code (```) sont ignorés. Lancer avec python3 -I. Seul GUIDE.md est modifié."""
import os, re, shutil, sys

RACINE = os.environ.get("GUIDE_RACINE", "/srv/media-stack")   # GUIDE_RACINE : essais sur une copie
FICHIERS = (("plan/GUIDE-USAGE.md", "Partie A. Utiliser"), ("plan/GUIDE-EXPLOITATION.md", "Parties B et C. Exploiter, décider, revenir en arrière"),
            ("plan/GUIDE-HISTORIQUE.md", "Partie D. Historique"))
DEBUT, FIN = "<!-- SOMMAIRE:DEBUT -->", "<!-- SOMMAIRE:FIN -->"


def ancre(titre):
    """Ancre à la façon de GitHub : minuscules, ponctuation retirée, chaque espace devient un tiret."""
    return re.sub(r"[^\w\- ]", "", titre.lower()).strip().replace(" ", "-")


def titres(chemin):
    """-> [(niveau, texte, ancre)] pour les titres de niveau 1 à 3 (hors blocs de code), avec suffixe -1, -2… pour les doublons."""
    res, vus, code = [], {}, False
    for l in open(chemin, encoding="utf-8").read().split("\n"):
        if l.startswith("```"):
            code = not code
        m = None if code else re.match(r"(#{1,3}) +(.+?) *$", l)
        if m:
            a = ancre(m.group(2))
            n = vus.get(a, 0)
            vus[a] = n + 1
            res.append((len(m.group(1)), m.group(2), a if n == 0 else "%s-%d" % (a, n)))
    return res


def sommaire():
    out = []
    for fic, nom in FICHIERS:
        out.append("- **%s** : [`%s`](%s)" % (nom, fic, fic))
        for niv, txt, a in titres(os.path.join(RACINE, fic))[1:]:
            if niv == 1:
                continue
            out.append("%s- [%s](%s#%s)" % ("  " * (niv - 1), txt, fic, a))
    return "\n".join(out)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--simuler"
    p = os.path.join(RACINE, "GUIDE.md")
    s = open(p, encoding="utf-8").read()
    if DEBUT not in s or FIN not in s:
        print("repères de sommaire absents de GUIDE.md", file=sys.stderr)
        return 2
    nouveau = s[:s.index(DEBUT) + len(DEBUT)] + "\n" + sommaire() + "\n" + s[s.index(FIN):]
    print("sommaire : %d lignes ; %s" % (sommaire().count("\n") + 1, "identique" if nouveau == s else "DIFFÉRENT de GUIDE.md"))
    if mode == "--appliquer" and nouveau != s:
        shutil.copy(p, "/tmp/GUIDE.md.avant-sommaire")
        open(p + ".tmp", "w", encoding="utf-8").write(nouveau)
        os.replace(p + ".tmp", p)
        print("GUIDE.md mis à jour (copie : /tmp/GUIDE.md.avant-sommaire)")
    elif mode == "--simuler":
        print(sommaire())
    return 0


if __name__ == "__main__":
    sys.exit(main())
