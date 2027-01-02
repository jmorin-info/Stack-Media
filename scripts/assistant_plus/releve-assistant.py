#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""releve-assistant.py (v102, lot assistant) : relevé EXPURGÉ unique, écrit par la station pour l'assistant de la page (le conteneur media-demandes
ne monte ni media-bilan-sante, ni media-erreurs, ni media-disques : plutôt qu'un montage, un seul fichier dans config/demandes/data, vu par la
page comme /data/assistant/releve.json).

  --simuler   lit les relevés et affiche un résumé (comptes, taille) ; n'écrit rien
  --appliquer écrit config/demandes/data/assistant/releve.json (atomique, 0644) ; relevé vide ou tout illisible : rien n'est écrit (l'ancien reste)
  --retour    renomme le relevé en releve.json.retour-AAAAMMJJ-HHMMSS (jamais supprimé)
Options : --noms a,b (noms à masquer en plus : profils du foyer, comptes de la station et assistant/noms.txt sont lus tout seuls) --noms-fichier F --bilan DOSSIER (/var/lib/media-bilan-sante) --erreurs DOSSIER (/var/lib/media-erreurs) --disques DOSSIER (/var/lib/media-disques)
          --sortie FICHIER (défaut : racine de la pile déduite de l'emplacement de ce fichier + config/demandes/data/assistant/releve.json)

Contenu : {quand, bilan{quand, lignes[{id,titre,etat,phrase,releve,details}]}, erreurs{quand, groupes[…], echecs(nombre seulement)},
etats[{t,id,vers}] (historique des changements d'état du bilan, etats.jsonl du lot controle-sante, 90 jours), disques{nom:{etat,raisons,depuis,vu}}}.
Expurgé : adresses IP (v4 et v6), chemins absolus et ~/, comptes, formes compte/dépôt, hôtes, liens, clés et noms masqués (commun.masquer) ; rien de source/boot/port des disques.
Lecture seule des sources ; NaN et relevés illisibles = absents (jamais une bonne nouvelle). Rien n'est installé : aucune unité, aucune minuterie."""
import json, os, sys, tempfile, time
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import commun as C

RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SORTIE = os.path.join(RACINE, "config/demandes/data/assistant/releve.json")
JOURS_ETATS = 90


def noms_station(racine=None, extra=(), fichier=None, uid_min=1000, uid_max=59999):
    """Noms à masquer, JAMAIS écrits dans le code : ceux de l'argument --noms, du fichier facultatif `assistant/noms.txt` (un par ligne, local à la
    station, hors dépôt), les profils du foyer non enfants (profils.json : id et nom) et les comptes ordinaires de la station (passwd, uid 1000+)."""
    racine = racine or RACINE
    noms = set(x.strip() for x in extra if x and x.strip())
    try:
        with open(fichier or os.path.join(racine, "config/demandes/data/assistant/noms.txt"), encoding="utf-8") as f:
            noms |= {l.strip() for l in f if l.strip() and not l.startswith("#")}
    except OSError:
        pass
    p = C.lire_json(os.path.join(racine, "config/demandes/data/profils/profils.json"))
    for x in (p.get("profils") if isinstance(p, dict) else None) or []:
        if isinstance(x, dict) and not x.get("enfant"):
            noms |= {str(x.get(k)) for k in ("id", "nom") if x.get(k)}
    try:
        import pwd
        noms |= {u.pw_name for u in pwd.getpwall() if uid_min <= u.pw_uid <= uid_max}
    except ImportError:
        pass
    return sorted(n for n in noms if len(n) >= 3)


def expurger(x, noms=()):
    """Masque toute chaîne d'une structure JSON (récursif), noms compris."""
    if isinstance(x, str):
        return C.masquer(x, noms)
    if isinstance(x, list):
        return [expurger(i, noms) for i in x]
    if isinstance(x, dict):
        return {k: expurger(v, noms) for k, v in x.items()}
    return x


def lire_jsonl(chemin):
    out = []
    try:
        with open(chemin, encoding="utf-8") as f:
            for l in f:
                try:
                    out.append(json.loads(l, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c))))
                except ValueError:
                    continue            # ligne tronquée ou non finie : ignorée
    except OSError:
        pass
    return out


def construire(d_bilan, d_erreurs, d_disques, maintenant=None, noms=()):
    now = maintenant if maintenant is not None else time.time()
    bilan = C.lire_json(os.path.join(d_bilan, "www", "bilan.json"))
    err = C.lire_json(os.path.join(d_erreurs, "erreurs.json"))
    dis = C.lire_json(os.path.join(d_disques, "etat.json"))
    rel = {"quand": int(now)}
    if isinstance(bilan, dict) and isinstance(bilan.get("lignes"), list) and C.nombre(bilan.get("quand")) is not None:
        rel["bilan"] = {"quand": bilan["quand"], "lignes": [{k: l.get(k) for k in ("id", "titre", "etat", "phrase", "releve", "details")}
                                                            for l in bilan["lignes"] if isinstance(l, dict)]}
        n = bilan.get("note")        # v102 (lot santé-séance) : note globale sur 100, liste blanche de clés
        if isinstance(n, dict):
            g = C.nombre(n.get("globale"))
            rel["bilan"]["note"] = {"globale": int(g) if g is not None and 0 <= g <= 100 else None,
                                    "composants": {str(k): int(v) for k, v in (n.get("composants") or {}).items() if C.nombre(v) is not None} if isinstance(n.get("composants"), dict) else {},
                                    "raisons": [r for r in (n.get("raisons") or []) if isinstance(r, str)][:40] if isinstance(n.get("raisons"), list) else []}
    if isinstance(err, dict) and C.nombre(err.get("quand")) is not None and isinstance(err.get("groupes"), list):
        g = [{k: x.get(k) for k in ("unite", "classe", "fois", "premier", "dernier", "statut", "cause", "correction", "detail")} for x in err["groupes"] if isinstance(x, dict)]
        rel["erreurs"] = {"quand": err["quand"], "groupes": g, "echecs": [{}] * len(err.get("echecs") or [])}
    ent = [{"t": e["t"], "id": e["id"], "vers": e["vers"], **({"titre": e["titre"]} if isinstance(e.get("titre"), str) else {})} for e in lire_jsonl(os.path.join(d_bilan, "etats.jsonl"))
           if isinstance(e, dict) and C.nombre(e.get("t")) is not None and e["t"] >= now - JOURS_ETATS * 86400 and isinstance(e.get("id"), str) and isinstance(e.get("vers"), str)]
    if ent:
        rel["etats"] = ent
    if isinstance(dis, dict):
        rel["disques"] = {n: {k: e.get(k) for k in ("etat", "raisons", "depuis", "vu")} for n, e in dis.items() if isinstance(e, dict)}
    return expurger(rel, noms)


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : releve-assistant.py --simuler | --appliquer | --retour [--bilan D] [--erreurs D] [--disques D] [--sortie F]", file=sys.stderr)
        return 2
    opt = {k: v for k, v in zip(a[1::2], a[2::2])}
    sortie = opt.get("--sortie", SORTIE)
    if a[0] == "--retour":
        if os.path.exists(sortie):
            os.replace(sortie, sortie + ".retour-" + time.strftime("%Y%m%d-%H%M%S"))
            print("retiré : %s (copie gardée à côté)" % sortie)
        return 0
    noms = noms_station(extra=[x for x in opt.get("--noms", "").split(",")], fichier=opt.get("--noms-fichier"))
    rel = construire(opt.get("--bilan", "/var/lib/media-bilan-sante"), opt.get("--erreurs", "/var/lib/media-erreurs"), opt.get("--disques", "/var/lib/media-disques"), noms=noms)
    parts = [k for k in ("bilan", "erreurs", "etats", "disques") if k in rel]
    texte = json.dumps(rel, ensure_ascii=False, separators=(",", ":"))
    print("relevé : %s ; %d octets ; absents : %s" % (", ".join(parts) or "rien", len(texte.encode()), ", ".join(k for k in ("bilan", "erreurs", "etats", "disques") if k not in rel) or "aucun"))
    if a[0] == "--simuler":
        print("(simulation : rien n'est écrit)")
        return 0
    if not parts:
        print("rien de lisible : rien n'est écrit", file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(sortie), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(sortie), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texte)
        os.chmod(tmp, 0o644)
        os.replace(tmp, sortie)
    except BaseException:
        try:
            os.unlink(tmp)          # écriture ratée : ni fichier temporaire ni relevé à moitié écrit
        except OSError:
            pass
        raise
    print("écrit : %s" % sortie)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
