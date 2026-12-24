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


# bilan-profils-20261224 : un sujet ntfy par profil adulte du foyer (media-parent, media-camille…), pour le bilan du matin de chacun et
# pour « Disponible » adressé à celui qui a fait la demande. Bibliothèque seule (stdlib), lisible aussi depuis le conteneur de la page.
#   État : config/bilan-profils.json, écrit par scripts/bilan-profils.py --appliquer :
#     {"actif": true, "commun": "media", "admin": "parent", "profils": {"camille": {"sujet": "media-camille", "abonne": false}, …}}
#   « abonne » = le téléphone de ce profil est abonné à son sujet (déclaré par bilan-profils.py --appliquer --abonne <profil>). Tant qu'il est
#   faux, rien ne change pour ce profil : ses notifications restent sur le sujet commun (aucune perte).
#   Retour au bilan unique et aux notifications communes : fichier config/bilan-profils.off (ou BILAN_PROFILS=0), ou "actif": false.
ETATS_PROFILS = [x for x in (os.environ.get("BILAN_PROFILS_ETAT"),
                             os.path.join(os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack"), "config", "bilan-profils.json"),
                             "/data/bilan-profils.json") if x]
INTERRUPTEUR_PROFILS = os.environ.get("BILAN_PROFILS_INTERRUPTEUR",
                                      os.path.join(os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack"), "config", "bilan-profils.off"))
DEMANDES_PAR = [x for x in (os.environ.get("FOYER_DEMANDES_PAR"),
                            os.path.join(os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack"), "config", "demandes", "data", "profils", "demandes-par.jsonl"),
                            "/data/profils/demandes-par.jsonl") if x]
SUJETS_RESERVES = (SUJET_NUIT, "media-essai")


def _sujet_valide(s):
    return isinstance(s, str) and 3 <= len(s) <= 40 and s.startswith("media-") and s not in SUJETS_RESERVES \
        and all(c.islower() or c.isdigit() or c == "-" for c in s)


def profils_notifs():
    """État des sujets par profil, ou None : interrupteur posé, fichier absent ou illisible, "actif" faux. Jamais d'exception."""
    if os.environ.get("BILAN_PROFILS", "1") == "0" or os.path.exists(INTERRUPTEUR_PROFILS):
        return None
    import json
    for f in ETATS_PROFILS:
        try:
            with open(f, encoding="utf-8") as h:
                d = json.load(h)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or not d.get("actif") or not isinstance(d.get("profils"), dict):
            return None
        d["profils"] = {k: v for k, v in d["profils"].items() if isinstance(v, dict) and _sujet_valide(v.get("sujet"))}
        return d
    return None


def sujet_profil(pid, etat=None, meme_non_abonne=False):
    """Sujet ntfy du profil s'il est déclaré abonné (ou meme_non_abonne : pour le bilan, publié d'avance), sinon None (= sujet commun)."""
    e = profils_notifs() if etat is None else etat
    p = ((e or {}).get("profils") or {}).get(pid or "")
    return p["sujet"] if p and (p.get("abonne") or meme_non_abonne) else None


def demandeur(genre, tmdb):
    """Profil qui a fait la demande (dernière ligne de demandes-par.jsonl pour ce titre), ou None. Lecture seule, jamais d'exception."""
    import json
    try:
        cle, qui = (str(genre), int(tmdb)), None
    except (TypeError, ValueError):
        return None
    for f in DEMANDES_PAR:
        try:
            with open(f, encoding="utf-8") as h:
                for l in h:
                    try:
                        x = json.loads(l)
                        if (str(x["type"]), int(x["tmdb"])) == cle:
                            qui = x["profil"]
                    except (ValueError, KeyError, TypeError):
                        continue
            return qui
        except OSError:
            continue
    return None


def sujet_demande(sorte, genre=None, tmdb=None, maintenant=None, profil=None):
    """Sujet d'une notification de la page liée à UNE demande (« Disponible ») : comme sujet_page (nuit et journal -> SUJET_NUIT), mais quand
    elle doit sonner, c'est sur le sujet de celui qui a demandé (profil donné, sinon lu dans demandes-par.jsonl) s'il est déclaré abonné.
    Demandeur inconnu, profil non abonné, profil enfant sans sujet, état absent : None = sujet commun, exactement comme avant."""
    s = sujet_page(sorte, maintenant)
    if s is not None:
        return s
    try:
        return sujet_profil(profil or demandeur(genre, tmdb))
    except Exception:
        return None
