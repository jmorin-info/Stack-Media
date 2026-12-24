#!/usr/bin/env python3
"""quoi-de-neuf.py : page « Quoi de neuf » de media-demandes (bouton ? de la page 8480), registre-20261219.
Assemble config/demandes/data/nouveautes.json à partir de scripts/quoi-de-neuf-source.json (entrées lisibles, tenues à la main)
et du journal git de /srv/media-stack (les commits qu'aucune entrée ne couvre sont résumés par jour, en « détail technique »).
usage : python3 -I quoi-de-neuf.py --simuler | --appliquer | --retour
  --simuler  affiche ce qui serait écrit (rien n'est écrit)
  --appliquer écrit le fichier (copie de l'ancien en .avant) ; relu à chaud par media-demandes
  --retour   remet la copie .avant
Lecture seule de git ; aucun secret, aucune requête externe."""
import datetime, json, os, shutil, subprocess, sys

PILE = "/srv/media-stack"
SOURCE = PILE + "/scripts/quoi-de-neuf-source.json"
SORTIE = PILE + "/config/demandes/data/nouveautes.json"
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]


def date_fr(d):
    x = datetime.date.fromisoformat(d)
    return "%d %s %d" % (x.day, MOIS[x.month - 1], x.year)


def construire():
    src = json.load(open(SOURCE, encoding="utf-8"))
    log = subprocess.run(["git", "-C", PILE, "log", "--since=30 days ago", "--format=%ad%x09%s", "--date=short"],
                         capture_output=True, text=True, check=True).stdout.splitlines()
    motifs = [m for e in src["entrees"] for m in e.get("commits", [])]
    reste = {}
    for l in log:
        d, _, s = l.partition("\t")
        if not any(m in s for m in motifs):
            reste.setdefault(d, []).append(s.split(" : ")[0][:80])
    ent = []
    for e in src["entrees"]:
        x = {k: v for k, v in e.items() if k != "commits"}
        x["date_fr"] = date_fr(e["date"])
        ent.append(x)
    for d, sujets in reste.items():
        ent.append({"id": "tech-" + d, "date": d, "date_fr": date_fr(d), "titre": "Réglages en coulisses (%d)" % len(sujets),
                    "texte": "Améliorations techniques sans changement visible : " + " ; ".join(sorted(set(sujets))) + "."})
    ent.sort(key=lambda e: (e["date"], not e["id"].startswith("tech-")), reverse=True)
    return {"entrees": ent[:40], "maj": datetime.datetime.now().strftime("%d/%m/%Y %H:%M")}


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("--simuler", "--appliquer", "--retour"):
        print(__doc__)
        return 2
    if mode == "--retour":
        if not os.path.exists(SORTIE + ".avant"):
            print("pas de copie .avant : rien à remettre")
            return 1
        shutil.copy2(SORTIE + ".avant", SORTIE)
        print("remis :", SORTIE)
        return 0
    d = construire()
    if mode == "--simuler":
        for e in d["entrees"]:
            print("%s  %s" % (e["date"], e["titre"]))
        print("(%d entrées ; rien écrit)" % len(d["entrees"]))
        return 0
    if os.path.exists(SORTIE):
        shutil.copy2(SORTIE, SORTIE + ".avant")
    tmp = SORTIE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, SORTIE)
    print("écrit : %s (%d entrées)" % (SORTIE, len(d["entrees"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
