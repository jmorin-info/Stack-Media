#!/usr/bin/env python3
"""reperes-edl.py : OPTION (non activée) — écrire les repères publiés en fichiers .edl à côté des épisodes (reperes-20261219).

Par défaut les repères vivent dans la base et sont servis par l'API (/api/reperes) : rien n'est écrit à côté des vidéos.
Cette option n'est à lancer que si l'orchestrateur ou jmorin le demande.

Effet dans Kodi 21 (format EDL : « début fin action », secondes) :
  - action 3 (« pause publicitaire ») : Kodi SAUTE AUTOMATIQUEMENT le segment la première fois (petite notification, retour arrière
    possible) ; c'est un saut automatique, contraire à la règle « jamais de saut automatique par défaut » : déconseillé ;
  - action 2 (« repère de scène », choix de ce script) : rien n'est sauté ; les touches « chapitre suivant / précédent » de la
    télécommande sautent au repère (fin de l'intro, début du générique). Aucun bouton à l'écran.
Le bouton « Passer l'intro ▶ » de la box (add-on, via l'API) reste la voie retenue ; l'EDL n'est qu'un secours sans add-on.
Un .edl existant qui n'a pas été écrit par ce script n'est JAMAIS modifié.

usage : reperes-edl.py --simuler [--serie ID_SONARR]        liste ce qui serait écrit
        reperes-edl.py --appliquer [--serie ID_SONARR]      écrit, journal obligatoire dans sauvegardes/reperes-edl/AAAAMMJJ-HHMMSS.jsonl
        reperes-edl.py --retour JOURNAL                     retire les .edl du journal (seulement s'ils sont inchangés)"""
import hashlib, json, os, sqlite3, sys, time

PILE = "/srv/media-stack"
BASE = PILE + "/config/reperes/reperes.db"
SEUIL = 0.60
JOURNAUX = PILE + "/sauvegardes/reperes-edl"


def contenu(reps):
    l = []
    for typ in ("recap", "intro", "generique_fin"):
        r = reps.get(typ)
        if r:
            l.append("%.2f\t%.2f\t2" % (r[0], r[1]))
    return "".join(x + "\n" for x in l)


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print(__doc__)
        return 2
    if a[0] == "--retour":
        n = 0
        for l in open(a[1], encoding="utf-8"):
            e = json.loads(l)
            try:
                if hashlib.sha256(open(e["edl"], "rb").read()).hexdigest() == e["sha256"]:
                    os.unlink(e["edl"])
                    n += 1
                else:
                    print("modifié depuis, laissé : %s" % e["edl"])
            except OSError:
                pass
        print("%d fichier(s) .edl retiré(s)" % n)
        return 0
    c = sqlite3.connect("file:%s?mode=ro" % BASE, uri=True)
    ou, p = "f.genre='ep' AND r.confiance>=?", [SEUIL]
    if "--serie" in a:
        ou += " AND f.sonarr_serie=?"
        p.append(int(a[a.index("--serie") + 1]))
    par = {}
    for ch, typ, deb, fin in c.execute("SELECT r.chemin, r.type, r.debut, r.fin FROM repere r JOIN fichier f USING(chemin) WHERE " + ou, p):
        par.setdefault(ch, {})[typ] = (deb, fin)
    journal = None
    if a[0] == "--appliquer":
        os.makedirs(JOURNAUX, exist_ok=True)
        journal = open("%s/%s.jsonl" % (JOURNAUX, time.strftime("%Y%m%d-%H%M%S")), "w", encoding="utf-8")
    n = 0
    for ch, reps in sorted(par.items()):
        edl = os.path.splitext(ch)[0] + ".edl"
        if os.path.exists(edl):
            continue                      # jamais d'écrasement
        txt = contenu(reps)
        if a[0] == "--simuler":
            print("%s\n%s" % (edl, txt))
        else:
            with open(edl, "x", encoding="utf-8") as f:
                f.write(txt)
            journal.write(json.dumps({"edl": edl, "sha256": hashlib.sha256(txt.encode()).hexdigest()}, ensure_ascii=False) + "\n")
            journal.flush()
        n += 1
    print("%d fichier(s) .edl %s" % (n, "à écrire" if a[0] == "--simuler" else "écrits ; retour : reperes-edl.py --retour %s" % journal.name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
