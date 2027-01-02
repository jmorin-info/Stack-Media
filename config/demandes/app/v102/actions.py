# -*- coding: utf-8 -*-
"""assistant_plus.actions (v102) : liste FERMÉE des gestes que l'assistant peut PROPOSER. Rien n'est exécuté ici, jamais.
Niveaux : lecture (sans effet) | reversible (se défait). AUCUNE action destructive et aucune action qui déclenche une recherche
(demander un titre, choisir une version) n'est dans la liste.
Une action réversible ne sort que sous forme de PROPOSITION {statut:'proposition', confirmation_requise:True, execute:False} à confirmer par un adulte.
Aucune action ne vient du modèle ni d'un texte : seul le code (pour_diagnostic) choisit, à partir de données structurées ; aucun point
d'entrée ne prend une action « en clair ». Texte de titre, de journal ou de document = DONNÉE : jamais recopié dans l'identifiant ni la cible.
relancer_tache : seulement une unité (1) de la liste fermée UNITES_RELANCABLES, (2) absente des familles exclues (disques, sauvegarde, migration,
retrait, restauration, qualité, remux), (3) réellement en échec « non corrigé » dans le journal des échecs (erreurs.json) récent."""
import os, re, sys
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import commun as C

UNITE = re.compile(r"media-[a-z0-9][a-z0-9-]{0,60}\.service")
# Tâches de calcul ou de relevé, sans effet sur les fichiers vidéo, les disques ni les sauvegardes ; relançables sans risque.
UNITES_RELANCABLES = frozenset("media-%s.service" % n for n in (
    "bilan-sante", "homepage-etat", "collections", "pour-toi", "pour-toi-digest", "episodes-recents", "durees-taches", "erreurs-unites",
    "pret-a-regarder", "debrid-releve"))
EXCLUES = re.compile(r"disque|sauvegarde|migr|retrait|restaur|quarantaine|remux|qualite|nettoyage|menage|corbeille|garder|purge|supprim", re.I)
ERREURS_VIEUX_S = 36 * 3600
CATALOGUE = {
    "lire_bilan":     {"niveau": "lecture",    "libelle": "Lire le bilan de santé"},
    "lire_journal":   {"niveau": "lecture",    "libelle": "Lire le journal d'une tâche"},
    "relancer_tache": {"niveau": "reversible", "libelle": "Relancer une tâche automatique"},
}


def _en_echec(unite, erreurs, maintenant):
    """L'unité figure dans erreurs.json (récent) avec un échec « non corrigé »."""
    if not isinstance(erreurs, dict) or not C.frais(erreurs.get("quand"), maintenant, ERREURS_VIEUX_S):
        return False
    return any(isinstance(g, dict) and g.get("unite") == unite and g.get("statut") == "non corrigé" for g in (erreurs.get("groupes") or []))


def proposer(ident, cible=None, erreurs=None, maintenant=None):
    """-> dict (conseil ou proposition), ou None (identifiant hors liste fermée, cible refusée, unité non relançable ou pas en échec)."""
    a = CATALOGUE.get(ident) if isinstance(ident, str) else None
    if not a:
        return None
    if ident == "lire_bilan":
        if cible not in (None, ""):
            return None
    else:
        if not (isinstance(cible, str) and UNITE.fullmatch(cible)):
            return None
        if ident == "relancer_tache" and (cible not in UNITES_RELANCABLES or EXCLUES.search(cible) or not _en_echec(cible, erreurs, maintenant)):
            return None
    out = {"id": ident, "niveau": a["niveau"], "libelle": a["libelle"], "cible": cible, "execute": False}
    if a["niveau"] == "lecture":
        out["statut"] = "conseil"
    else:
        out.update(statut="proposition", confirmation_requise=True)
    return out


def pour_diagnostic(item, erreurs=None, maintenant=None):
    """Gestes pour une entrée de diagnostic.diagnostiquer : choisis par le CODE selon l'unité reconnue (nom exact du journal) et son statut."""
    u = item.get("unite")
    res = []
    if u:
        res.append(proposer("lire_journal", u))
        if item.get("statut") == "non corrigé":
            res.append(proposer("relancer_tache", u, erreurs, maintenant))
    return [r for r in res if r] or [proposer("lire_bilan")]
