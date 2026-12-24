#!/usr/bin/env python3
"""Complète la traduction française d'Arctic Fuse 3 : ajoute les entrées de strings.po absentes ou vides (affichées en anglais sinon).

  francais.py verifier FR.po EN.po     -> liste ce qui manque encore ; code 1 s'il en reste
  francais.py appliquer FR.po EN.po    -> écrit FR.po complété (copie FR.po.avant-francais créée une seule fois)
N'ajoute que ce qui manque : une entrée déjà traduite n'est jamais modifiée. Rejouable après une mise à jour du skin.
Une entrée anglaise sans traduction dans traductions.json est signalée, jamais inventée. L'anglais doit correspondre (msgid inchangé)."""
import json, os, re, shutil, sys

MOTIF = re.compile(r'msgctxt "#(\d+)"\s*\nmsgid "((?:[^"\\]|\\.)*)"\s*\nmsgstr "((?:[^"\\]|\\.)*)"')


def lire(f):
    return {int(m.group(1)): (m.group(2), m.group(3)) for m in MOTIF.finditer(open(f, encoding="utf-8").read())}


def echapper(t):
    return t.replace("\\", "\\\\").replace('"', '\\"')


def main():
    if len(sys.argv) != 4 or sys.argv[1] not in ("verifier", "appliquer"):
        print(__doc__, file=sys.stderr); return 2
    mode, f_fr, f_en = sys.argv[1:]
    trad = {int(k): v for k, v in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "traductions.json"), encoding="utf-8")).items()}
    en, fr = lire(f_en), lire(f_fr)
    absentes = sorted(k for k in en if k not in fr and en[k][0])
    vides = sorted(k for k, v in fr.items() if not v[1] and k in en and en[k][0])
    sans = [k for k in absentes + vides if k not in trad]
    print("anglais %d entrées, français %d ; absentes %d, vides %d, sans traduction fournie %d" % (len(en), len(fr), len(absentes), len(vides), len(sans)))
    for k in sans:
        print("  sans traduction : #%d %s" % (k, en[k][0][:70]))
    if mode == "verifier":
        return 1 if absentes or vides else 0
    texte = open(f_fr, encoding="utf-8").read()
    n = 0
    for k in vides:
        if k in trad:
            bloc = re.compile(r'(msgctxt "#%d"\s*\nmsgid "(?:[^"\\]|\\.)*"\s*\nmsgstr ")(")' % k)
            texte, c = bloc.subn(lambda m: m.group(1) + echapper(trad[k]) + m.group(2), texte, count=1); n += c
    ajouts = "".join('\nmsgctxt "#%d"\nmsgid "%s"\nmsgstr "%s"\n' % (k, en[k][0], echapper(trad[k])) for k in absentes if k in trad)
    n += sum(1 for k in absentes if k in trad)
    if not n:
        print("rien à ajouter"); return 0
    if not os.path.exists(f_fr + ".avant-francais"):
        shutil.copy2(f_fr, f_fr + ".avant-francais")
    tmp = f_fr + ".tmp"
    open(tmp, "w", encoding="utf-8", newline="\n").write(texte.rstrip("\n") + "\n" + ajouts)
    apres = lire(tmp)
    if len(apres) != len(fr) + sum(1 for k in absentes if k in trad) or any(apres[k] != fr[k] for k in fr if fr[k][1]):
        os.unlink(tmp); print("ERREUR : contrôle après écriture en échec, rien n'est changé"); return 1
    os.replace(tmp, f_fr)
    print("%d entrée(s) ajoutée(s) ou complétée(s)" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
