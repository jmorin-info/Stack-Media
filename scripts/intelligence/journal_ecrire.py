#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""journal_ecrire.py (ia-autour-20261225, amélioration 11) : UNE fonction pour qu'une source DISE sa décision au lieu qu'on la devine.

    import sys; sys.path.insert(0, "/srv/media-stack/scripts/intelligence")
    import journal_ecrire
    journal_ecrire.decision("qualite", "laisse", "plafond", "le nombre prévu pour la nuit était atteint", "film-603", titre="Matrix", go=58)

decision(source, effet, raison, pourquoi, cle, **plus) ajoute UNE ligne JSON à un journal propre à la zone de la source. Elle ne lève
jamais d'exception et ne bloque jamais l'appelant (un journal ne doit pas casser une prise) : elle rend True (écrit) ou False.
Bibliothèque standard seulement ; aucune dépendance aux autres scripts ; aucun réseau.

  source    « zone » ou « zone/détail » : qualite, sorties, sous-titres, rapatriement (+ « /file-remux », « /langue »…)
  effet     ameliore | demande | laisse | a_toi | choix | sous_titres (demandés) | sous_titres_trouves | sur_disque
  raison    un code de RAISONS (plafond, pas_pret, pas_mieux, langue…) ; un code inconnu est gardé dans « raison_dite » et compté
            « non_precisee » par le journal de nuit (le trou se voit)
  pourquoi  phrase simple, affichable telle quelle, SANS nom d'outil (« la meilleure version n'était pas disponible tout de suite »)
  cle       film-<tmdb> | serie-<tmdb> (repli accepté : film-r<id radarr>, serie-s<id sonarr>)
  plus      titre, go (taille visée ou écrite), classe (manuel | defaut | qualite), disque (True : pèse sur le disque), saison, episode,
            langue, quand (epoch ; défaut : maintenant), detail (texte technique, peut citer un outil : rangé sous un pli)

Où c'est écrit (un dossier que le bac à sable de chaque zone laisse écrire ; MEDIA_DECISIONS_DITES le remplace, pour les essais ;
un essai de scripts/tests qui l'oublie n'écrit rien) : LIEUX.
Lu par journal-decisions.py (source « dites ») puis par journal_nuit.py : une décision dite remplace la même décision devinée."""
import json, os, re, sys, time

PILE = "/srv/media-stack"
LIEUX = {"qualite": PILE + "/config/qualite/decisions-dites",
         "sorties": PILE + "/config/sorties-monde/decisions-dites",
         "sous-titres": "/var/lib/media-bazarr-vo/decisions-dites",
         "sous-titres-series": "/var/lib/media-bazarr-series-vo/decisions-dites",
         "rapatriement": PILE + "/config/rapatriement/decisions-dites",
         "": PILE + "/config/demandes/data/intelligence/decisions/dites"}          # zone inconnue
EFFETS = ("ameliore", "demande", "laisse", "a_toi", "choix", "sous_titres", "sous_titres_trouves", "sur_disque")
RAISONS = ("langue", "qualite", "demande", "suite", "manquant", "entretien",                                                  # faits
           "plafond", "plafond_go", "place", "pas_pret", "pas_mieux", "autre_edition", "pas_sorti", "budget", "echec", "introuvable",  # laissés
           "a_toi", "choix", "non_precisee")
CLASSES = ("manuel", "defaut", "qualite")
GARDER = 5000          # lignes gardées par fichier (le journal de nuit cumule de son côté)


def dans_un_essai():
    """Vrai si le programme lancé est un essai (scripts/tests/…) : sans dossier d'essai, il n'écrit RIEN (jamais dans les vrais journaux)."""
    m = getattr(sys.modules.get("__main__"), "__file__", None) or (sys.argv[0] if sys.argv else "")
    return "/scripts/tests/" in os.path.abspath(m or "")


def dossier_de(source):
    d = os.environ.get("MEDIA_DECISIONS_DITES")
    if d:
        return d
    return LIEUX.get((source or "").split("/")[0], LIEUX[""])


def ligne(source, effet, raison, pourquoi, cle, **plus):
    """Ligne propre (dict) ou (None, pourquoi elle est refusée). Fonction pure."""
    if not isinstance(source, str) or not re.fullmatch(r"[a-z0-9\-]+(?:/[a-z0-9\-]+)?", source or ""):
        return None, "source attendue : zone ou zone/détail, en minuscules"
    if effet not in EFFETS:
        return None, "effet inconnu : %r" % (effet,)
    if not isinstance(cle, str) or not re.fullmatch(r"(?:film|serie)-[rs]?\d+", cle):
        return None, "clé attendue : film-<tmdb> ou serie-<tmdb>"
    q = plus.get("quand")
    x = {"quand": int(q) if isinstance(q, (int, float)) and not isinstance(q, bool) and q > 0 else int(time.time()), "source": source, "cle": cle,
         "effet": effet, "raison": raison if raison in RAISONS else "non_precisee", "pourquoi": " ".join(str(pourquoi or "").split())[:200]}
    if raison not in RAISONS and raison:
        x["raison_dite"] = str(raison)[:40]
    for k, typ in (("titre", str), ("detail", str), ("langue", str), ("go", (int, float)), ("saison", int), ("episode", int)):
        v = plus.get(k)
        if isinstance(v, typ) and not isinstance(v, bool) and v != "":
            x[k] = v[:300] if isinstance(v, str) else (round(v, 2) if isinstance(v, float) else v)
    if plus.get("classe") in CLASSES:
        x["classe"] = plus["classe"]
    if plus.get("disque") is True or effet == "sur_disque":
        x["disque"] = True
    return x, None


def decision(source, effet, raison, pourquoi, cle, **plus):
    """Écrit la décision. Ne lève jamais ; rend True si la ligne est écrite."""
    try:
        x, refus = ligne(source, effet, raison, pourquoi, cle, **plus)
        if x is None:
            sys.stderr.write("journal_ecrire : décision non écrite (%s)\n" % refus)
            return False
        if dans_un_essai() and not os.environ.get("MEDIA_DECISIONS_DITES"):
            return False
        d = dossier_de(source)
        os.makedirs(d, mode=0o755, exist_ok=True)
        f = os.path.join(d, source.replace("/", "--") + ".jsonl")
        donnees = (json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        fd = os.open(f, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)       # une seule écriture en ajout : pas de ligne mêlée entre deux tâches
        try:
            os.write(fd, donnees)
        finally:
            os.close(fd)
        return True
    except Exception as e:                                                     # disque plein, bac à sable, droits : l'appelant continue
        try:
            sys.stderr.write("journal_ecrire : décision non écrite (%s)\n" % type(e).__name__)
        except Exception:
            pass
        return False


def lire(dossiers=None, limite=GARDER):
    """Toutes les décisions dites, tous lieux (lecture seule ; une ligne illisible est sautée). -> [dict]."""
    d0 = os.environ.get("MEDIA_DECISIONS_DITES")
    out = []
    for d in (dossiers or ([d0] if d0 else sorted(set(LIEUX.values())))):
        try:
            noms = sorted(n for n in os.listdir(d) if n.endswith(".jsonl"))
        except OSError:
            continue
        for n in noms:
            try:
                with open(os.path.join(d, n), encoding="utf-8") as f:
                    lignes = f.readlines()[-limite:]
            except OSError:
                continue
            for l in lignes:
                try:
                    x = json.loads(l)
                except ValueError:
                    continue
                if isinstance(x, dict) and x.get("effet") in EFFETS and isinstance(x.get("cle"), str) and isinstance(x.get("quand"), (int, float)):
                    out.append(x)
    return out
