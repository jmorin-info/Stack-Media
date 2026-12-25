#!/usr/bin/env python3
"""notifications-claires-test.py (coherence-20261225, constats 2.1 et 2.2) : alerte jamais coupée au milieu d'une phrase, mots simples, technique
pour Parent seulement, alerte close avec un « rétabli » quand la veille des disques le prouve. Hors ligne, fausse base d'envois, aucun envoi.
usage : python3 -I notifications-claires-test.py"""
import json, os, re, shutil, sqlite3, sys, tempfile, time
ICI = os.path.dirname(os.path.abspath(__file__)); PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
T = tempfile.mkdtemp(prefix="notifs-claires-")
os.environ.update(NOTIFS_NTFY_CACHE=T + "/cache.db", NOTIFS_DISQUES_ETAT=T + "/disques", MEDIA_DECISIONS_DITES=T + "/dites")
sys.dont_write_bytecode = True
sys.path.insert(0, PILE + "/scripts/intelligence")
import notifications as N
os.makedirs(T + "/disques")
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:500] if detail and not cond else ""))


M = 1798230000; A = M - 172800
TEXTE = ("repassé en lecture seule le 23/12/2026 20:34. Fait : écritures de la pile sur ce disque suspendues (quarantaine) ; tâches en cours arrêtées. "
         "À faire : ne pas débrancher à chaud ; contrôle du volume avant toute reprise (plan/FIABILITE.md, § Retour).")
c = sqlite3.connect(T + "/cache.db"); c.execute("create table messages (time int, title text, message text, priority int, topic text)")
c.executemany("insert into messages values (?,?,?,?,?)", [
    (A, "Disque Trident : repassé en lecture seule", TEXTE, 5, "media"), (A, "Disque pool (disque WD) : disque WD absent", "disque WD absent.", 5, "media"),
    (A + 50, "Échec : stack", "Première phrase assez longue pour compter dans le total des caractères. " * 2 + "Dernière phrase qui dépasse largement la limite des deux cents caractères du centre de notifications.", 5, "media"),
    (A + 60, "Échec : sauvegarde", "La sauvegarde de nuit a échoué.", 4, "media")])
c.commit(); c.close()
etat = lambda **k: open(T + "/disques/etat.json", "w").write(json.dumps({"trident": dict({"etat": "ok", "depuis": A + 65, "vu": M - 60}, **k), "pool": {"etat": "incident", "depuis": A, "vu": M - 60}}))
PROF = [{"id": "parent"}, {"id": "camille"}, {"id": "enfants", "enfant": True}]


def journaux():
    J, E = N.calculer(PROF, {}, {}, {}, N.lire_pannes(M), [], {}, M)
    return {p: [x for x in J[p]["elements"] if x["type"] == "probleme"] for p in J}, J, E


etat()
P, J, E = journaux()
par = {x["cle"]: x for x in P["parent"]}
tr = next(x for x in P["parent"] if "Trident" in x["titre"] and not x.get("retabli"))
verif("phrases entières, terminées par un point", all(re.search(r"[.!?]$", x["phrase"]) and len(x["phrase"]) <= 200 for L in P.values() for x in L), [x["phrase"] for x in P["parent"]])
verif("aucun mot de technicien", not re.search(r"\b(pile|pool|quarantaine|volume|à chaud|plan/|stack\.)", " ".join(x["titre"] + " " + x["phrase"] for L in P.values() for x in L if "stack" not in x["titre"]), re.I),
      [x["phrase"] for x in P["parent"]])
verif("alerte du Trident close, plus grave, plus à lire, jamais sonnée", tr.get("clos") and tr["clos_le"] == A + 65 and not tr["grave"] and tr["lu"] and not tr["sonnerait"], tr)
re_ = [x for x in P["parent"] if x.get("retabli")]
verif("un seul « rétabli », daté du rétablissement, sans sonner", len(re_) == 1 and re_[0]["quand"] == A + 65 and "rétabli" in re_[0]["titre"] and not re_[0]["sonnerait"], re_)
wd = next(x for x in P["parent"] if "principal" in x["titre"])
verif("disque encore en panne : alerte ouverte et grave", not wd.get("clos") and wd["grave"], wd)
verif("Camille : aucun détail technique, seulement ce que ça change", P["camille"] and not any(re.search(r"trident|disque principal|écriture|sauvegarde|stack", x["titre"] + x["phrase"], re.I) for x in P["camille"]), P["camille"])
verif("Camille : ni alerte close, ni sauvegarde", len(P["camille"]) == 2, P["camille"])
verif("Enfants : rien", not P["enfants"])
open(T + "/disques/quarantaine-trident", "w").close()
verif("écritures encore suspendues : pas « rétabli »", not any(x.get("clos") for x in journaux()[0]["parent"]))
os.remove(T + "/disques/quarantaine-trident"); etat(vu=M - 7200)
verif("état trop vieux : pas « rétabli »", not any(x.get("clos") for x in journaux()[0]["parent"]))
etat(depuis=A - 500)
verif("« ok » d'avant l'alerte : pas « rétabli »", not any(x.get("clos") for x in journaux()[0]["parent"]))
verif("texte sans fin de phrase : coupé entre deux mots", N.couper("abcd " * 60, 50).endswith("abcd…") and len(N.couper("abcd " * 60, 50)) <= 50)
shutil.rmtree(T)
print("%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
