# -*- coding: utf-8 -*-
"""permissions : table de permissions par profil du foyer (v1.0.2, lot foyer ; stdlib seule, fonction pure, aucune lecture de disque).
HONNÊTETÉ : il n'y a ni mot de passe ni code (décision du 19/12 et du 27/12) et le profil vient d'un simple en-tête X-Profil ou d'un cookie.
Cette table est donc un GARDE-FOU D'USAGE (éviter la fausse manoeuvre d'un enfant ou d'un invité), PAS une sécurité : quiconque est sur le
réseau de la maison peut se dire adulte. Ne jamais la présenter comme un verrou.
Actions : demander, lancer_tv, garder_disque, regler, voir_sante.
Valeurs par défaut = comportement actuel de main (ae36a90) :
  adulte (parent, second adulte, tout profil non enfant) : tout permis ;
  enfant : demander et lancer_tv permis (le filtre Enfants et les heures restent appliqués par filtre_enfants.py / heures_enfants.py, inchangés) ;
           garder_disque refusé (garder_disque.py:534-537, `poster` ; commentaire serveur.py:2053) ; regler refusé (foyer.py:606-620, heures_enfants.py:284) ;
           voir_sante refusé (filtre_enfants.py VIDES « /w/sante », « /w/chaine »).
Un profil inconnu (si `connus` est donné) n'a AUCUNE permission : le serveur actuel le ramène à Parent (foyer.donnees), ce qu'il ne faut pas copier."""
ACTIONS = ("demander", "lancer_tv", "garder_disque", "regler", "voir_sante")
CLASSES = {
    "adulte": {a: True for a in ACTIONS},
    "enfant": {"demander": True, "lancer_tv": True, "garder_disque": False, "regler": False, "voir_sante": False},
    "invite": {"demander": False, "lancer_tv": True, "garder_disque": False, "regler": False, "voir_sante": False},
}


def classe(profil, enfants=(), invites=()):
    """-> 'invite' | 'enfant' | 'adulte' | None (profil vide, ou « inv-… » absent de `invites`). `enfants` : identifiants marqués enfant (foyer.enfant) ; « enfants » l'est toujours.
    `invites` : identifiants des invités actifs (invites.actifs)."""
    p = (profil or "").strip().lower()
    if not p:
        return None
    if p in invites:
        return "invite"
    if p.startswith("inv-"):
        return None          # invité expiré, archivé ou registre abîmé : AUCUN droit (jamais promu adulte)
    return "enfant" if p == "enfants" or p in enfants else "adulte"


def autorise(profil, action, enfants=(), invites=(), connus=None, surcharges=None):
    """Fonction pure -> bool. `connus` : ensemble des profils existants (None = ne pas vérifier). `surcharges` : {profil: {action: bool}}
    (réglage fin par profil ; absent = la classe décide). Action inconnue ou profil inconnu : False."""
    if action not in ACTIONS:
        return False
    p = (profil or "").strip().lower()
    if connus is not None and p not in connus:
        return False
    c = classe(p, enfants, invites)
    if c is None:
        return False
    s = (surcharges or {}).get(p) or {}
    if action in s:
        return bool(s[action])
    return CLASSES[c][action]
