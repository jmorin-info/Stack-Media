#!/usr/bin/env python3
"""pwa-retour-liste.py (pwa-suite-20261224) : liste « À ton retour » de la page, construite depuis deux documents de la station.

Sources (lecture seule) :
  - plan/home-cinema-20261224/08-FICHE-REGLAGES-AU-RETOUR.md : réglages TV, box, barre, essais (tableaux « N° | … ») ;
  - plan/produit-20261218/A-FAIRE-BOX-REGISTRE.md : points de la box encore ouverts (« N. [ ] **titre** … État 24/12 : … »).
Sortie : config/demandes/data/retour/liste.json (lu par la page, /data/retour/liste.json dans le conteneur) :
  {"genere", "sources", "sections": [{"cle", "titre", "items": [{"id", "titre", "valeur", "pourquoi", "test", "niveau", "etat"}]}]}
Les cases cochées par jmorin (« Vu » / « Pas bon ») sont dans data/retour/coches.json, écrit par la page : ce script n'y touche pas.
Usage : python3 -I scripts/pwa-retour-liste.py --simuler | --appliquer | --retour
  --simuler   : affiche le nombre de points par section, n'écrit rien ;
  --appliquer : écrit liste.json (copie de l'ancienne en liste.json.avant) ;
  --retour    : remet liste.json.avant (ou retire liste.json s'il n'y en avait pas).
"""
import json, os, re, shutil, sys, time

PILE = "/srv/media-stack"
FICHE = PILE + "/plan/home-cinema-20261224/08-FICHE-REGLAGES-AU-RETOUR.md"
REGISTRE = PILE + "/plan/produit-20261218/A-FAIRE-BOX-REGISTRE.md"
SORTIE = PILE + "/config/demandes/data/retour/liste.json"
NIVEAUX = {"I": "important", "R": "recommandé", "O": "facultatif", "X": "à vérifier, ne pas changer"}


def nettoyer(t):
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t or "")
    # cohérence (constat 10) : pas de noms de scripts ni de fichiers à l'écran ; une seule mention du dossier où est le détail
    avant = t
    t = re.sub(r"`[^`]*(?:/|\.sh|\.py|\.json|\.md|--)[^`]*`", "", t)
    t = re.sub(r"(?<![\w/])(?:scripts|plan|config)/[\w./-]+", "", t)
    t = re.sub(r"\(\s*\)|\(\s*,?\s*\)", "", t)
    t = re.sub(r"\s+([,.;)])", r"\1", t)
    t = re.sub(r"\(\s*[,;]\s*", "(", t)
    t = re.sub(r"\b(puis|et|ou)\s*[,;]", r"\1", t)
    t = re.sub(r",\s*puis\s+et\b", ", puis", t)
    if t != avant:
        t = t.rstrip(" ,;:") + " (détail technique : dossier home cinéma)"
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:400]


def fiche():
    sections, cur = [], None
    for ligne in open(FICHE, encoding="utf-8"):
        m = re.match(r"^## (\d+)\.\s*(.+)$", ligne.strip())
        if m:
            n, titre = int(m.group(1)), m.group(2).replace("—", ":").strip()
            cur = None
            if n <= 8:
                cur = {"cle": "fiche-%d" % n, "titre": titre, "items": []}
                sections.append(cur)
            continue
        m = re.match(r"^### (\d+) bis\.\s*(.+)$", ligne.strip())   # 6 bis : sauvegarde, relevé, essais (N° | Geste | Ce qu'on vérifie | Retour arrière)
        if m:
            cur = {"cle": "fiche-%sbis" % m.group(1), "titre": re.sub(r"\s*\(.*?\)\s*$", "", m.group(2)).replace("—", ":").strip(), "items": []}
            sections.append(cur)
            continue
        if not cur or not ligne.startswith("|"):
            continue
        cols = [c.strip() for c in ligne.strip().strip("|").split("|")]
        cols = [re.sub(r"^\*\*(.+?)\*\*$", r"\1", c) for c in cols]
        if not cols or not re.match(r"^([0-9]+-[0-9]+|[TKSR]-\d+|E\d+( bis)?)$", cols[0]):
            continue
        if cur["cle"].endswith("bis"):       # N° | Geste | Ce qu'on vérifie | Retour arrière
            it = {"id": cols[0], "titre": nettoyer(cols[1]), "valeur": "", "pourquoi": nettoyer(cols[2] if len(cols) > 2 else ""),
                  "test": "", "niveau": ""}
            if len(cols) > 3 and cols[3]:
                it["pourquoi"] += (" · " if it["pourquoi"] else "") + "Retour arrière : " + nettoyer(cols[3])
        elif cur["cle"] == "fiche-8":          # essais : N° | Essai | Fichier ou scène | Ce qu'on fait | Ce qu'on doit voir | Retour arrière
            it = {"id": cols[0], "titre": nettoyer(cols[1]), "valeur": nettoyer(cols[3] if len(cols) > 3 else ""),
                  "pourquoi": nettoyer(cols[4] if len(cols) > 4 else ""), "test": nettoyer(cols[2] if len(cols) > 2 else ""), "niveau": ""}
        elif len(cols) == 4:                 # section 0 : N° | Geste | Pourquoi | Niveau
            it = {"id": cols[0], "titre": nettoyer(cols[1]), "valeur": "", "pourquoi": nettoyer(cols[2]), "test": "", "niveau": cols[3]}
        else:                                # N° | Chemin | Valeur | Pourquoi | Test | Niveau
            it = {"id": cols[0], "titre": nettoyer(cols[1]), "valeur": nettoyer(cols[2] if len(cols) > 2 else ""),
                  "pourquoi": nettoyer(cols[3] if len(cols) > 3 else ""), "test": nettoyer(cols[4] if len(cols) > 4 else ""),
                  "niveau": cols[5] if len(cols) > 5 else ""}
        it["niveau"] = NIVEAUX.get(it["niveau"][:1], "") if it["niveau"] else ""
        it["etat"] = ""
        cur["items"].append(it)
    return [s for s in sections if s["items"]]


def registre():
    items = []
    texte = open(REGISTRE, encoding="utf-8").read()
    for m in re.finditer(r"^(\d+)\. \[ \] (.+?)$", texte, re.M):
        ligne = m.group(2)
        t = re.match(r"\*\*(.+?)\*\*", ligne)
        etat = re.search(r"État 24/12\s*:\s*(.+?)(?:\*\*|\)\.|$)", ligne)
        items.append({"id": "B-%s" % m.group(1), "titre": nettoyer(t.group(1) if t else ligne)[:200], "valeur": "", "pourquoi": "",
                      "test": "", "niveau": "", "etat": nettoyer(etat.group(1)) if etat else ""})
    return [{"cle": "box", "titre": "Box : points encore ouverts (avec l'agent de la box)", "items": items}] if items else []


def construire():
    return {"genere": time.strftime("%Y-%m-%dT%H:%M:%S"), "sources": [os.path.relpath(FICHE, PILE), os.path.relpath(REGISTRE, PILE)],
            "sections": fiche() + registre()}


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("--simuler", "--appliquer", "--retour"):
        print("mode attendu : --simuler | --appliquer | --retour (voir l'en-tête du script)")
        return 2
    if mode == "--retour":
        if os.path.exists(SORTIE + ".avant"):
            os.replace(SORTIE + ".avant", SORTIE)
            print("liste.json remise depuis liste.json.avant")
        elif os.path.exists(SORTIE):
            os.remove(SORTIE)
            print("liste.json retirée")
        return 0
    d = construire()
    for s in d["sections"]:
        print("%-12s %3d  %s" % (s["cle"], len(s["items"]), s["titre"]))
    if mode == "--simuler":
        print("simulation : rien n'est écrit (%s)" % SORTIE)
        return 0
    os.makedirs(os.path.dirname(SORTIE), exist_ok=True)
    if os.path.exists(SORTIE):
        shutil.copy2(SORTIE, SORTIE + ".avant")
    tmp = SORTIE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, SORTIE)
    try:
        os.chown(SORTIE, 985, 966)
        os.chown(os.path.dirname(SORTIE), 985, 966)
    except OSError:
        pass
    print("écrit : %s" % SORTIE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
