#!/usr/bin/env python3
"""nuit_calme.py : heures calmes des notifications (chantier bilan-matin-20261223). Bibliothèque seule, aucune action à l'import.

Pendant les heures calmes (23:00 -> heure du bilan du matin, 07:30), une notification NON urgente n'est plus poussée sur le téléphone :
elle part sur le sujet ntfy « media-nuit » (gardé 72 h par le serveur, sans abonnement sur le téléphone) et le bilan du matin
(scripts/bilan-matin.py, 07:30) la reprend dans son résumé. Restent poussées la nuit, sur le sujet habituel : les vraies urgences
(panne qui empêche de regarder, disque plein, sauvegarde en échec deux fois), que l'appelant signale par urgent=True.

Usage (lib_commun.ntfy accepte déjà le paramètre topic= ; None = sujet habituel) :
    import nuit_calme ; lc.ntfy(titre, texte, ..., topic=nuit_calme.sujet(urgent=False))
Désactiver partout sans toucher au code (retour arrière immédiat) : créer le fichier /srv/media-stack/config/nuit-calme.off
(ou NUIT_CALME=0 dans l'environnement d'une unité ou d'un essai).
Réglage : DEBUT_CALME / FIN_CALME ci-dessous. FIN_CALME doit rester l'heure de media-bilan-matin.timer (sinon un message posé entre
les deux ne serait vu ni sur le téléphone, ni dans le bilan). Tests : scripts/tests/bilan-matin-tests.py.
"""
import datetime, os

SUJET_NUIT = "media-nuit"
DEBUT_CALME = "23:00"
FIN_CALME = "07:30"       # = heure de media-bilan-matin.timer
INTERRUPTEUR = os.path.join(os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack"), "config", "nuit-calme.off")


def _minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def actif():
    """Faux si le mécanisme est coupé (fichier interrupteur ou NUIT_CALME=0)."""
    if os.environ.get("NUIT_CALME", "1") == "0":
        return False
    return not os.path.exists(INTERRUPTEUR)


def heures_calmes(maintenant=None):
    """Vrai entre DEBUT_CALME et FIN_CALME (fenêtre qui passe minuit)."""
    t = maintenant or datetime.datetime.now()
    m, d, f = t.hour * 60 + t.minute, _minutes(DEBUT_CALME), _minutes(FIN_CALME)
    return (m >= d or m < f) if d > f else (d <= m < f)


def sujet(urgent=False, maintenant=None):
    """Sujet ntfy à utiliser : SUJET_NUIT pour un message non urgent pendant les heures calmes, sinon None (= sujet habituel)."""
    if urgent or not actif() or not heures_calmes(maintenant):
        return None
    return SUJET_NUIT


# notifs-20261223 : politique des notifications pour la page Mes demandes (serveur.py ne peut pas importer lib_commun : seul ce module est
# monté dans son conteneur). Mêmes modes que lib_commun.POLITIQUE (règles « disponible » et « telechargement-lance ») ; un test vérifie
# qu'elles concordent. (mode de jour, mode de nuit) ; « bilan » / « journal » = SUJET_NUIT (sans abonnement, relu par le bilan du matin).
PAGE = {"Disponible": ("sonne", "bilan"), "Téléchargement lancé": ("journal", "journal"), "Version choisie": ("journal", "journal"),
        "Demande lancée": ("journal", "journal")}
INTERRUPTEUR_POLITIQUE = os.environ.get("NOTIFS_POLITIQUE_INTERRUPTEUR",
                                        os.path.join(os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack"), "config", "notifs-politique.off"))


def sujet_page(sorte, maintenant=None):
    """Sujet d'une notification de la page (« Disponible », « Téléchargement lancé ») : None = sujet du téléphone, sinon SUJET_NUIT.
    Sorte inconnue, ou politique coupée (NOTIFS_POLITIQUE=0, fichier interrupteur) : exactement sujet(urgent=False)."""
    modes = PAGE.get(sorte)
    if not modes or os.environ.get("NOTIFS_POLITIQUE") == "0" or os.path.exists(INTERRUPTEUR_POLITIQUE):
        return sujet(urgent=False, maintenant=maintenant)
    mode = modes[1] if (actif() and heures_calmes(maintenant)) else modes[0]
    return SUJET_NUIT if mode in ("bilan", "journal") else None
