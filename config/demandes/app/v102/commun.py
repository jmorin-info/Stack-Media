# -*- coding: utf-8 -*-
"""assistant_plus.commun (v102, lot assistant) : petits outils communs. Bibliothèque standard seule ; aucune écriture, aucun réseau.
Règle : une donnée absente, illisible, vieille ou non finie (NaN) est « non mesuré », jamais une bonne nouvelle."""
import json, math, os, re, time, unicodedata

VIEUX_S = 6 * 3600            # un relevé plus vieux que 6 h ne prouve plus rien sur l'état présent
MD = re.compile(r"([\\`*_\[\]|#~])")
HTML = {"<": "\u2039", ">": "\u203a", "&": "\uff06"}   # ‹ › ＆ : jamais de balise ni d'entité, même si la page écrivait en innerHTML


def lire_json(chemin):
    """-> objet, ou None (absent, illisible, vide). NaN et Infinity du fichier sont refusés (ValueError)."""
    def refus(c):
        raise ValueError(c)
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f, parse_constant=refus)
    except (OSError, ValueError, TypeError, RecursionError):
        return None


def nombre(x):
    """-> float fini ou None (NaN, infini, texte, booléen : non mesuré)."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(x) if math.isfinite(x) else None


def age_s(quand, maintenant=None):
    q = nombre(quand)
    return None if q is None else (maintenant if maintenant is not None else time.time()) - q


def frais(quand, maintenant=None, max_s=VIEUX_S):
    a = age_s(quand, maintenant)
    return a is not None and -300 <= a <= max_s


def donnee(texte, n=120, noms=None):
    """Texte venu d'un titre, d'un journal ou d'un document : DONNÉE à afficher, jamais une consigne. Retire les caractères de contrôle
    (Cc) et les catégories Unicode Cf (sens d'écriture, largeur nulle), Zl, Zp ; neutralise HTML (< > & remplacés par des signes voisins)
    et Markdown (\\ ` * _ [ ] | # ~ précédés d'une barre oblique inverse, puce ou numéro en tête). Espaces réduits, longueur bornée.
    `noms` (liste, même vide) : le texte est MASQUÉ (masquer) AVANT l'échappement Markdown, qui casserait les motifs (« \\_ » dans un chemin) ;
    None : pas de masquage (titres). Ne décide de rien. À afficher par textContent seulement (jamais innerHTML)."""
    if noms is not None:
        texte = masquer(texte, noms)
    t = "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else "" if unicodedata.category(c) == "Cf" else c
                for c in str(texte if texte is not None else ""))
    t = re.sub(r"\s+", " ", t).strip()
    t = "".join(HTML.get(c, c) for c in t)
    t = MD.sub(r"\\\1", t)
    t = re.sub(r"^([-+>]|\d+[.)])(?=\s|$)", lambda m: "\\" + m.group(1), t)
    if len(t) > n:
        t = t[:n - 1].rstrip("\\") + "…"
    return t


RX_IP4 = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?(?![\d.])")
RX_IP6 = re.compile(r"(?<![\w:])(?:(?:[0-9a-fA-F]{1,4}(?::[0-9a-fA-F]{1,4}){0,6})?::(?:[0-9a-fA-F]{1,4}(?::[0-9a-fA-F]{1,4}){0,6})?"
                    r"|(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4})(?:%[\w.-]+)?(?![\w:])")   # complète ou compressée (::1, fe80::1%eth0, 2001:db8::7)
RX_CHEMIN = re.compile(r"(?<![\w/.:~])/(?:[\w.@+~-]+/)+[\w.@+~-]*|(?<![\w/.:~])/(?:srv|var|etc|home|root|mnt|opt|usr|data|run|tmp|proc|dev)\b[\w./@+~-]*"
                       r"|(?<![\w/.:~])~[\w.-]*/[\w./@+~-]*")
RX_CHEMIN_ESP = re.compile(r"(?<![\w/.:~])/(?:[\w.@+~() -]+/)+(?:[\w.@+~() -]+?\.[A-Za-z0-9]{2,5}(?![\w])|[\w.@+~()-]*)")   # dossiers avec espaces ou parenthèses ; le fichier garde ses espaces s'il a une extension
RX_SECRET = re.compile(r"(?i)\b(token|jeton|key|apikey|api[_-]key|secret|password|passwd|pwd|mdp|motdepasse)(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|\S+)|\bbearer\s+\S+")
RX_COMPTE = re.compile(r"\b[\w.+-]+@[\w.-]+\b|\b[A-Za-z][\w-]*\\[\w.$-]+")
RX_URL = re.compile(r"\bhttps?://\S+")
RX_DEPOT = re.compile(r"(?<![\w/.:-])([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9][\w.-]*-[\w.-]*[A-Za-z0-9])(?![\w/.-])")   # compte/dépôt (dépôt à tiret)
DOSSIERS = {"scripts", "config", "plan", "data", "donnees", "srv", "var", "etc", "docs", "tests", "installation", "outils"}
RX_HOTE = re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.(?:ts\.net|local|lan|home|internal|localhost)\b")
RX_CLE = re.compile(r"\b[A-Za-z0-9_-]{32,}\b")


def masquer(texte, noms=()):
    """Retire d'un texte ce qui ne doit pas sortir du foyer : adresses IP, chemins absolus, adresses et noms de compte, noms d'hôte, URL,
    suites ressemblant à une clé, et les prénoms / noms de profils donnés par l'appelant (`noms`, jamais écrits en dur ici)."""
    t = str(texte)
    t = RX_SECRET.sub(lambda g: "‹secret›" if g.group(1) is None else g.group(1) + g.group(2) + "‹secret›", t)      # token=, key=, secret=, password=, Bearer : avant tout le reste
    t = RX_CHEMIN_ESP.sub("‹chemin›", t)      # avant les chemins simples : « /srv/media/Films (4K)/Mon film.mkv » en un seul bloc
    for rx, m in ((RX_URL, "‹lien›"), (RX_COMPTE, "‹compte›"), (RX_HOTE, "‹hôte›"), (RX_IP4, "‹adresse›"), (RX_CHEMIN, "‹chemin›")):
        t = rx.sub(m, t)
    t = RX_IP6.sub(lambda g: "‹adresse›" if re.search(r"[0-9a-fA-F]", g.group(0)) else g.group(0), t)
    t = RX_DEPOT.sub(lambda g: g.group(0) if g.group(1).lower() in DOSSIERS or re.search(r"\.(py|sh|json|md|conf|service|timer|txt|yaml|jsonl)$", g.group(2), re.I) else "‹dépôt›", t)
    t = RX_CLE.sub("‹clé masquée›", t)
    for n in sorted({str(x).strip() for x in noms if str(x).strip() and len(str(x).strip()) >= 2}, key=len, reverse=True):
        t = re.sub(r"(?<![\w])%s(?![\w])" % re.escape(n), "‹nom›", t, flags=re.I)
    return t


def date_fr(quand):
    q = nombre(quand)
    return "date inconnue" if q is None else time.strftime("%d/%m %H:%M", time.localtime(q))
