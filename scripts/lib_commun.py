#!/usr/bin/env python3
"""lib_commun.py : fonctions communes de la pile média (audit de cohérence 22/12/2026, proposition 3).

Remplace les copies collées dans une trentaine de scripts : lecture des .env de secrets/, journal horodaté, notification ntfy,
JSON-RPC de Kodi. Bibliothèque seule (aucune action à l'import, aucune dépendance hors bibliothèque standard).
Aucun secret n'est jamais affiché ni journalisé par ces fonctions.

Usage depuis un script lancé en `python3 -I` (le dossier du script n'est pas dans sys.path) :
    import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lib_commun as lc
    lc.env("NTFY_TOKEN") ; lc.journal("message", "/chemin/journal.log") ; lc.ntfy("Titre", "Texte") ; lc.rpc("Player.GetActivePlayers") ; lc.kodi_rpc("Player.GetActivePlayers") ; lc.kodi_libre(120)

Tests : python3 -I scripts/tests/test_lib_commun.py
"""
import base64, datetime, json, os, re, sys, time, urllib.error, urllib.request

RACINE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
SECRETS = RACINE + "/secrets"
FICHIERS_ENV = ("apps.env", "media.env")      # ordre de priorité : le premier fichier qui définit la clé gagne
NTFY_URL = "http://127.0.0.1:2586/"           # ntfy vu de la station


def lire_env(fichier):
    """Lit un fichier KEY=VALEUR (chemin absolu, ou nom relatif à secrets/). Ignore commentaires et lignes vides, enlève guillemets
    et fin de ligne Windows. Fichier absent = dictionnaire vide."""
    chemin = fichier if os.path.isabs(fichier) else os.path.join(SECRETS, fichier)
    d = {}
    try:
        with open(chemin, encoding="utf-8") as f:
            for l in f:
                l = l.strip()
                if not l or l.startswith("#") or "=" not in l:
                    continue
                k, v = l.split("=", 1)
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                    v = v[1:-1]
                d.setdefault(k.strip(), v)
    except OSError:
        pass
    return d


def env(cle, defaut="", fichiers=None):
    """Valeur d'une clé dans les fichiers de secrets/ (apps.env puis media.env par défaut), sinon la variable d'environnement, sinon `defaut`."""
    for fic in (fichiers or FICHIERS_ENV):
        v = lire_env(fic).get(cle)
        if v not in (None, ""):
            return v
    return os.environ.get(cle, defaut)


def horodatage(maintenant=None):
    return (maintenant or datetime.datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def journal(message, fichier=None, afficher=True):
    """Ligne « AAAA-MM-JJ HH:MM:SS message » sur la sortie standard et, si `fichier` est donné, ajoutée à ce fichier (dossier créé en 0700)."""
    ligne = horodatage() + " " + message
    if afficher:
        print(ligne, flush=True)
    if fichier:
        os.makedirs(os.path.dirname(fichier) or ".", mode=0o700, exist_ok=True)
        with open(fichier, "a", encoding="utf-8") as f:
            f.write(ligne + "\n")
    return ligne


PWA_PUBLIC = "https://station.exemple.ts.net:8484"   # page « Mes demandes » en HTTPS (bouton « Ouvrir » des notifications)
HOMEPAGE_PUBLIC = "https://station.exemple.ts.net:3010/"   # page d'accueil Homepage (tuiles Santé) : lien par défaut d'un problème
TMDB_IMG = "https://image.tmdb.org/t/p/w342"
# Catégories de notification (22/12/2026 ; 2e passe homepage-ntfy-20261222 : « à voir », « discret », échelle de priorités unique).
# Échelle : 4 = échec réel ou action requise ; 3 = à voir sans urgence ; 2 = information ; 1 = observation sans action (pas de son).
ICONES_URL = "https://station.exemple.ts.net:3010/icons/"   # PNG 256x256 Lucide (ISC), trait laiton sur noir, servis par Homepage (config/homepage/icons/)
CATEGORIES = {   # categorie : (icône, pluriel d'un message regroupé, priorité par défaut) ; pas d'émoji (22/12/2026)
    "ajout": ("notif-ajout.png", "ajouts", 2),
    "meilleure": ("notif-meilleure.png", "meilleures versions", 2),
    "soustitres": ("notif-soustitres.png", "sous-titres trouvés", 2),
    "probleme": ("notif-probleme.png", "problèmes", 4),
    "avoir": ("notif-avoir.png", "points à voir", 3),
    "repare": ("notif-repare.png", "réparations", 2),
    "nuit": ("notif-nuit.png", None, 2),
    "discret": ("notif-discret.png", "observations", 1),
}
ETIQUETTES = {"ajout": "ajout", "meilleure": "meilleure version", "soustitres": "sous-titres", "probleme": "problème", "avoir": "à voir",
              "repare": "réparé", "nuit": "rapport", "discret": "observation"}   # étiquette lisible affichée par ntfy (la clé reste interne)
GROUPE = ("regroupé", "groupe")   # étiquette d'un message de synthèse (« groupe » : messages d'avant le 22/12 soir)
FENETRE_RAFALE_S = 300     # plusieurs messages de la même catégorie dans cette fenêtre = un seul message mis à jour (60 s avant le 22/12 soir)
FENETRE_DOUBLON_S = 600    # même titre + même texte dans cette fenêtre = ignoré
FENETRE_CLE_S = 1800       # même `cle` dans cette fenêtre = le message précédent est remplacé (ex. « Écran noir » puis « Écran noir résolu »)

# Familles (2e passe 22/12/2026) : UNE table pour toute la pile. Pour un titre reconnu, elle fixe l'étiquette affichée (famille), la catégorie
# (donc l'icône et la priorité) et le lien par défaut ; elle l'emporte sur la catégorie passée par l'appelant. Titre inconnu = catégorie de
# l'appelant, sinon devinée, sinon l'ancien comportement (JSON simple). "auto" = catégorie de l'appelant, sinon probleme s'il demande 4 ou plus, sinon "nuit".
# (motif du titre, motif du texte ou None, famille, catégorie, lien par défaut : "pwa" | "bilan" | "accueil" | "")
FAMILLES = (
    (r"^écran noir (résolu|réparé)", None, "box", "repare", "accueil"),
    (r"^écran noir :", None, "box", "probleme", "accueil"),
    (r"^écran noir persistant", None, "box", "probleme", "accueil"),
    (r"^écran noir", None, "box", "avoir", "accueil"),
    (r"^interface de la box", None, "box", "avoir", "accueil"),
    (r"^kodi : rattrapage", None, "box", "discret", "accueil"),
    (r"^nettoyage kodi", None, "box", "avoir", "accueil"),
    (r"^box\b", None, "box", "auto", "accueil"),
    (r"^(problème : )?échec\b", None, "système", "probleme", "accueil"),
    (r"^tests de la nuit : retour", None, "rapports", "repare", "accueil"),
    (r"^tests de la nuit", None, "rapports", "probleme", "accueil"),
    (r"^(contrôle|rapport) de la nuit", None, "rapports", "auto", "accueil"),
    (r"^contrôle v1-13", None, "rapports", "discret", "accueil"),
    (r"^bilan\b", None, "rapports", "auto", "accueil"),
    (r"^alerte\b", None, "système", "probleme", "accueil"),
    (r"^(certificat|.* (périmé retiré|tenu depuis))", None, "système", "avoir", "accueil"),
    (r"^(usure )?ssd\b", None, "disques", "probleme", "accueil"),
    (r"^santé des fichiers", None, "fichiers", "avoir", "bilan"),
    (r"^meilleure qualité", r"rien ne change", "qualité", "discret", "pwa"),
    (r"^(remplacement à vérifier|remplacement expiré|nom de release trompeur|import en vf seule|langues\b)", None, "qualité", "avoir", "bilan"),
    (r"^promesse non tenue( : |$)", None, "qualité", "avoir", "bilan"),
    (r"^s[ée]ries : saisons [aà] am[ée]liorer", None, "qualité", "discret", "bilan"),
    (r"^(remux|meilleure (qualité|version))", None, "qualité", "meilleure", "pwa"),
    (r"^sous-titres", None, "sous-titres", "soustitres", "pwa"),
    (r"^épisode pas encore trouvé", None, "ajouts", "avoir", "pwa"),
    (r"^(nouvel épisode|version mobile prête|résumé de la semaine|animés : saisons|la séance)", None, "ajouts", "ajout", "pwa"),
    (r"^trident : doublons", None, "trident", "avoir", "accueil"),
    (r"^(trident|corbeille doublons trident)", None, "trident", "auto", "accueil"),
    (r"^media\.slice", None, "système", "auto", "accueil"),
    (r"^(garder sur le disque|sur le disque|retour au streaming)", None, "disque", "auto", "pwa"),
)
# Titres harmonisés (accents, pluriels « (s) », préfixes techniques) : appliqué à tous les titres reconnus par FAMILLES.
_REMPLACEMENTS_TITRE = (
    (r"^Problème : échec de ", "Échec : "), (r"\bmedia-([\w@.:-]+?)\.service\b", r"\1"), (r"\bdepasse\b", "dépassé"),
    (r"\bdefaut", "défaut"), (r"\bprobleme", "problème"), (r"\ba ameliorer\b", "à améliorer"), (r"^Series\b", "Séries"),
    (r"\ba valider\b", "à valider"), (r"\barrete\b", "arrêté"), (r"^media\.slice : ", "Recréation des conteneurs : "), (r"\bmedia\b(?![-._])", "média"),
)
LIENS_LAN = (("http://10.0.0.10:8480", PWA_PUBLIC), ("https://10.0.0.10:8484", PWA_PUBLIC), ("http://10.0.0.10:3010/", HOMEPAGE_PUBLIC),
             ("http://10.0.0.10:3010", HOMEPAGE_PUBLIC))
# liens-tailscale-20261225 : autres services, même port par Tailscale, toujours en HTTPS (même liste que config/homepage/custom.js).
PORTS_TAILSCALE = ("2586", "3579", "6767", "7878", "7889", "8282", "8989", "9696", "11011")


def titre_propre(titre):
    """Titre court et homogène : accents rétablis, « 1 point(s) » -> « 1 point », « 2 point(s) » -> « 2 points », sans « media-…service »,
    60 caractères au plus. Ne touche ni aux noms de films ni aux crochets « [essai] »."""
    t = (titre or "").strip()
    for a, b in _REMPLACEMENTS_TITRE:
        t = re.sub(a, b, t)
    t = re.sub(r"\b(\d+) (\w+?)\((s|x)\)( (\w+?)\((s|x)\))?",
               lambda m: "%s %s%s" % (m.group(1), m.group(2) + (m.group(3) if m.group(1) != "1" else ""),
                                      (" " + m.group(5) + (m.group(6) if m.group(1) != "1" else "")) if m.group(4) else ""), t)
    return t if len(t) <= 60 else t[:59].rstrip() + "…"


def famille(titre, message=""):
    """(famille, catégorie, lien par défaut) d'après FAMILLES, ou None si le titre n'est pas reconnu. « [essai] » est ignoré pour la recherche."""
    t = re.sub(r"\[essai\]\s*", "", (titre or "")).strip().lower()
    for motif, motif_texte, fam, cat, lien in FAMILLES:
        if re.search(motif, t) and (motif_texte is None or re.search(motif_texte, (message or "").lower())):
            return fam, cat, lien
    return None


def lien_public(url):
    """Remplace une adresse du réseau de la maison (inaccessible du téléphone dehors) par son équivalent Tailscale en HTTPS."""
    for lan, pub in LIENS_LAN:
        if url and url.startswith(lan):
            return pub + url[len(lan):]
    g = re.match(r"http://10\.0\.0\.238:(\d+)(?=[/?#]|$)", url or "")
    if g and g.group(1) in PORTS_TAILSCALE:            # liens-tailscale-20261225
        return PWA_PUBLIC.rsplit(":", 1)[0] + ":" + g.group(1) + url[g.end():]
    return url or ""


def deviner_categorie(titre, tags=None, priorite=None):
    """Catégorie probable d'un ancien appel sans `categorie` (None = inconnue : l'ancien comportement est conservé)."""
    t, tg = (titre or "").lower(), set(tags or [])
    if re.search(r"résolu|resolu|réparé|repare|rétabli", t):
        return "repare"
    if tg & {"warning", "rotating_light", "x", "skull"} or re.search(r"échec|echec|erreur|injoignable|à vérifier|a verifier|trompeur|expiré|expire|périmé|defaut|défaut|dépassé|depasse|certificat|pas encore trouvé|refus", t):
        return "probleme"
    if "subtitles" in tg or "sous-titres" in t:
        return "soustitres"
    if "sparkles" in tg or re.search(r"meilleure|remux|remplacements? lancé", t):
        return "meilleure"
    if re.search(r"rapport|bilan|de la nuit", t):
        return "nuit"
    if re.search(r"nouvel épisode|disponible|ajouté|saisons envoyées", t):
        return "ajout"
    return None


def affiche_url(valeur):
    """URL d'affiche : URL complète telle quelle, ou chemin TMDb (« /abc.jpg ») complété. Sinon chaîne vide."""
    v = (valeur or "").strip()
    if v.startswith("http"):
        return v
    return TMDB_IMG + v if v.startswith("/") else ""


def lien_fiche(fiche):
    """Lien de la fiche dans la PWA : ('movie'|'tv', tmdbId) ou « movie/123 »."""
    if not fiche:
        return ""
    g, i = fiche if isinstance(fiche, (tuple, list)) else str(fiche).split("/", 1)
    return "%s/#fiche/%s/%s" % (PWA_PUBLIC, g, i) if str(i).isdigit() else ""


def infos_titre(genre, arr_id):
    """(tmdbId, URL d'affiche) d'un film Radarr (genre « movie ») ou d'une série Sonarr (« tv ») ; ('', '') si indisponible. Jamais d'exception."""
    try:
        port, cle, chemin = (7878, "RADARR_API_KEY", "movie") if genre == "movie" else (8989, "SONARR_API_KEY", "series")
        r = urllib.request.Request("http://127.0.0.1:%d/api/v3/%s/%d" % (port, chemin, int(arr_id)), headers={"X-Api-Key": env(cle)})
        d = json.load(urllib.request.urlopen(r, timeout=6))
        img = next((i.get("remoteUrl", "") for i in d.get("images", []) if i.get("coverType") == "poster"), "")
        return d.get("tmdbId") or "", img
    except Exception:
        return "", ""


def _rfc2047(t):
    return "=?UTF-8?B?" + base64.b64encode(t.encode("utf-8")).decode() + "?="


def _recents(jeton, topic, categorie, base, duree="10m", timeout=8):
    """Messages récents (dernière occurrence de chaque suite de mises à jour) portant l'étiquette de la catégorie (toutes si categorie=None)."""
    filtre = "&tags=%s" % categorie if categorie else ""
    r = urllib.request.Request("%s%s/json?poll=1&since=%s%s" % (base, topic, duree, filtre), headers={"Authorization": "Bearer " + jeton})
    out = {}
    for l in urllib.request.urlopen(r, timeout=timeout).read().decode().splitlines():
        try:
            m = json.loads(l)
        except ValueError:
            continue
        if m.get("event") == "message":
            out[m.get("sequence_id") or m["id"]] = m
    return sorted(out.values(), key=lambda m: m["time"])


# =================================================================================================================================
# notifs-20261223 : POLITIQUE DES NOTIFICATIONS (jmorin en vacances : le téléphone ne sonne que pour ce qui le concerne).
# Une seule table, lue de haut en bas (première règle qui correspond au titre, et au texte si un motif de texte est donné).
# Classe : A = à savoir tout de suite ; B = utile une fois par jour (bilan du matin) ; C = machinerie (jamais sur le téléphone).
# Modes (de jour / pendant les heures calmes 23:00 -> 07:30 de nuit_calme.py) :
#   sonne    : sujet du téléphone, priorité 3 au moins (son) ; une panne garde sa priorité (4 ou 5).
#   discret  : sujet du téléphone, priorité 2 (visible, sans son) : le bilan du matin lui-même.
#   bilan    : sujet SUJET_BILAN (aucun abonnement sur le téléphone, gardé 72 h) ; le bilan du matin en fait une ligne en langage simple.
#   journal  : même sujet hors téléphone ; le bilan ne fait que les compter (machinerie).
#   appelant : rien ne change (règle de l'appelant : heures calmes, urgence, priorité) ; c'est aussi le cas de tout titre absent de la table.
# Garde des essais : titre « [essai…] », « Essai … », « Test … », ou script lancé en simulation (--simuler…), depuis un bac d'essai
# (copie hors de /srv/media-stack/scripts, scripts/tests/, autre racine) -> sujet SUJET_ESSAI (canal muet), jamais le sujet réel.
# La politique ne s'applique qu'aux envois vers le vrai serveur ntfy (NTFY_REELS) : les faux serveurs des tests gardent l'ancien
# comportement (NOTIFS_POLITIQUE=force pour l'essayer contre un faux serveur). Coupure immédiate, sans toucher au code :
# fichier config/notifs-politique.off (ou NOTIFS_POLITIQUE=0) -> comportement d'avant, à l'identique.
# Tests : python3 -I scripts/tests/notifs-politique-tests.py ; rejeu : python3 -I scripts/notifs-politique.py --simuler
# =================================================================================================================================
SUJET_BILAN = "media-nuit"        # nom hérité des heures calmes (bilan-matin-20261223) : même sujet de jour comme de nuit
SUJET_ESSAI = "media-essai"       # canal des essais des agents : aucun abonnement, jamais lu par le bilan
NTFY_REELS = ("http://127.0.0.1:2586/", "http://localhost:2586/", "http://ntfy:8080/")
SCRIPTS_REELS = "/srv/media-stack/scripts/"
FENETRE_OBJET_S = 24 * 3600       # un épisode / un film = une notification qui sonne par 24 h, quelle que soit l'étape qui la déclenche
FENETRE_SERIE_S = 1800            # épisodes d'une même série en 30 min = UNE notification mise à jour (« 8 épisodes de … »)
_A_SONNE_NUIT_BILAN = ("sonne", "bilan")
# (règle, motif du titre, motif du texte ou None, classe, mode de jour, mode de nuit). Titre comparé après titre_propre(), en minuscules.
POLITIQUE = (
    # -- A : à savoir tout de suite (titre demandé disponible ; panne qui empêche de regarder ; disque absent ou plein ; sauvegarde en échec)
    ("disques-garde", r"^disque\b", None, "A", "appelant", "appelant"),                      # garde des disques (alerte URGENTE, priorité 5) : intouchée
    ("panne-pile", r"^échec : (stack|slice-nuit|isolement|sauvegarde)$", None, "A", "sonne", "sonne"),
    ("panne-slice", r"^(media\.slice|recréation des conteneurs) : .*incomplet", None, "A", "sonne", "sonne"),
    ("panne-ecran-noir", r"^écran noir (persistant|: pas de nouveau)", None, "A", "sonne", "sonne"),
    ("controle-nuit", r"^contrôle de la nuit", None, "A", "selon-controles", "selon-controles"),   # même tri que controle-nuit.py (CONTROLES_NON_URGENTS)
    ("usure-ssd", r"^(usure )?ssd\b", None, "A", "sonne", "sonne"),
    ("certificat-expire", r"^certificat", r"\ba expiré\b|\bexpiré\b(?! dans)", "A", "sonne", "sonne"),
    ("alerte", r"^alerte\b", None, "A", "selon-lignes", "selon-lignes"),                     # alertes du matin : chaque ligne est classée (ALERTES_LIGNES)
    ("nouvel-episode", r"^nouvel épisode", None, "A") + _A_SONNE_NUIT_BILAN,
    ("disponible", r"^disponible$", None, "A") + _A_SONNE_NUIT_BILAN,                          # page Mes demandes (hors lib_commun : voir le rapport)
    ("version-allegee", r"^version mobile prête", None, "A") + _A_SONNE_NUIT_BILAN,            # conversion demandée depuis le téléphone
    # -- D : le bilan lui-même, visible sans son
    ("bilan", r"^(bilan du matin|ta semaine\b)", None, "B", "discret", "discret"),         # bilan-profils-20261224 : « Ta semaine » (dimanche)
    # -- C : machinerie, jamais sur le téléphone (le bilan les compte)
    ("ecran-noir-auto", r"^écran noir", None, "C", "journal", "journal"),                    # réparé tout seul (sinon : règle panne-ecran-noir)
    ("tests-vert", r"^tests de la nuit : retour", None, "C", "journal", "journal"),
    ("fausse-alerte", r"^fausse alerte", None, "C", "journal", "journal"),
    ("retour-streaming", r"^retour au streaming", None, "C", "journal", "journal"),
    ("telechargement-lance", r"^(téléchargement lancé|version choisie|demande lancée)", None, "C", "journal", "journal"),   # page (hors lib_commun ; « Version choisie » : pwa-design-20261223b)
    ("slice-echec-repare", r"^(media\.slice|recréation des conteneurs) : échec", None, "B", "bilan", "bilan"),
    ("machinerie", r"^(interface de la box|kodi : rattrapage|nettoyage kodi|contrôle v1-1\d|test v1-|kodi-verrou|réparé : /dev/null|media-[\w-]+ retirée$|.* périmé retiré|.* tenu depuis"
                   r"|recréation des conteneurs|media\.slice|nouvelle version|image republiée|page mes demandes : de nouveau|.* (is available|has been updated)$)",
     None, "C", "journal", "journal"),
    # -- B : utile une fois par jour (bilan du matin)
    ("tests-rouge", r"^tests de la nuit", None, "B", "bilan", "bilan"),
    ("echec-unite", r"^échec : ", None, "B", "bilan", "bilan"),                              # unités relancées toutes seules ; une unité encore en échec est dite au bilan
    ("qualite", r"^(meilleure qualité|meilleure version|remux|remplacements? |remplacement à vérifier|remplacement expiré|nom de release trompeur"
                r"|import en vf seule|langues\b|s[ée]ries : saisons)", None, "B", "bilan", "bilan"),
    ("repli", r"version de repli", None, "B", "bilan", "bilan"),
    ("pas-trouve", r"^épisode pas encore trouvé", None, "B", "bilan", "bilan"),
    ("sous-titres", r"^sous-titres", None, "B", "bilan", "bilan"),
    ("fichiers", r"^santé des fichiers", None, "B", "bilan", "bilan"),
    ("copie-disque", r"^(sur le disque|garder sur le disque)", None, "B", "bilan", "bilan"),
    ("hebdo", r"^(la séance|résumé de la semaine|animés : saisons|\d+ sorties pour toi|bilan de la semaine|bilan m[ée]dia|.* est sorti en 4k)", None, "B", "bilan", "bilan"),
    ("page-defaut", r"^page mes demandes", None, "B", "bilan", "bilan"),
    ("veille-paru", r"^paru cette nuit", None, "B", "bilan", "bilan"),
    ("promesse", r"^promesse non tenue( : |$)", None, "B", "bilan", "bilan"),                       # coherence-20261225 : contrôle après arrivée (nom contre mesure), une ligne au bilan
    ("chaine-image", r"^chaîne image : ", None, "B", "bilan", "bilan"),                         # chaine-image-20261225 (P-4) : la box ne lit plus la FEL (une ligne au bilan)                         # sorties-monde-20261224 : nouveautés qui le concernent (une ligne au bilan, jamais sonnante)
    ("box", r"^(box\b|tv éteinte)", None, "B", "bilan", "bilan"),
    ("trident", r"^(trident|corbeille doublons trident)", None, "B", "bilan", "bilan"),
    ("applis", r"^(sonarr|radarr|prowlarr|bazarr) - ", None, "B", "bilan", "bilan"),           # connexions ntfy de Sonarr / Radarr (arr-ntfy-nuit.py)
    ("mediatheque", r"^médiathèque : ", None, "B", "bilan", "bilan"),                          # Ombi (hors lib_commun : voir le rapport)
    ("certificat", r"^certificat", None, "B", "bilan", "bilan"),
)
# Alertes du matin (bilan-media.sh --alertes) : une ligne par point ; la notification sonne si UNE ligne est « sonne ».
# (motif, mode, phrase simple ; None = phrase d'origine simplifiée). Ligne inconnue = « sonne » (on ne fait jamais taire une alerte inconnue).
ALERTES_LIGNES = (
    (r"alldebrid expire dans 0 j|premium inactif", "sonne", "Le service de streaming est coupé : les titres en streaming ne se lisent plus."),
    (r"alldebrid expire dans \d+ j", "journal", None),                                          # jmorin gère l'abonnement lui-même (18/12)
    (r"^test disque", "journal", None),
    (r"^corbeille radarr", "journal", None),
    (r"copie hors site", "journal", None),
    (r"plantages de kodi", "bilan", "la box de la TV a planté plusieurs fois cette semaine"),
    (r"soc a|/storage presque plein", "bilan", "la box de la TV chauffe ou manque de place"),
    (r"sur le cpl", "bilan", "la box de la TV passe par le câble de secours (le Wi-Fi n'est pas revenu)"),
    (r"sauvegarde (privee|de la box)|verification complete|derniere sauvegarde (privee|de la box)", "bilan", "une sauvegarde secondaire est en retard"),
    (r"aucun conteneur", "sonne", "Tous les services de la médiathèque sont arrêtés : la TV et la page ne marchent pas."),
    (r"conteneur\(s\) non sain", "sonne", "Des services de la médiathèque ne vont pas bien : la lecture peut échouer."),
    (r"pool presque plein", "sonne", "Le grand disque de la médiathèque est presque plein : les nouveaux titres risquent de ne plus arriver."),
    (r"pool de disques non mont", "sonne", "Le grand disque de la médiathèque n'est pas branché : les titres enregistrés ne se lisent plus."),
    (r"^disque trident", "sonne", "Le disque Trident est presque plein."),
    (r"smart non passed", "sonne", "Un disque signale une panne matérielle : il faudra le remplacer."),
    (r"sauvegarde de config|derniere sauvegarde de config", "sonne", "La sauvegarde des réglages ne se fait plus."),
    (r"box am6b\+ injoignable", "sonne", "La box de la TV ne répond plus : vérifie qu'elle est allumée et branchée."),
)
# Contrôle de la nuit : contrôles qui ne sont pas une panne (même tri que controle-nuit.py : groupes Cohérence, Environnement hors espace et
# conteneurs, Téléphone, erreur interne). Tout autre nom (ou un nom inconnu) = panne qui empêche de regarder : la notification sonne.
CONTROLES_NON_URGENTS = (r"^(calendrier des minuteries|fichiers suivis|minuteries à date fixe|unités |budgets des indexeurs|fichiers du trident"
                         r"|lecture vlc|(pages|chaine|environnement|coherence|lecture_telephone|calendrier|adresses_tailscale)$)")
# Contrôle de la nuit : nom du contrôle -> ce que ça change (texte d'une notification qui sonne).
CONTROLES_SIMPLES = (
    (r"box kodi joignable", "la box de la TV ne répond pas"), (r"partage samba", "la box ne voit plus les fichiers de la station"),
    (r"sans jeton", "une page s'ouvre sans mot de passe"), (r"^indexeurs", "la recherche de nouveaux titres est en panne"),
    (r"^santé ", "un des gestionnaires de la médiathèque signale une erreur"), (r"^imports ", "des titres arrivés restent bloqués"),
    (r"montage alldebrid", "le streaming ne marche plus"), (r"media-stream", "la lecture de secours ne marche plus"),
    (r"^adresses par tailscale", "un lien du téléphone ne marche plus hors de la maison"),
    (r"^espace", "un disque est presque plein"), (r"^conteneurs", "des services de la médiathèque sont arrêtés"),
    (r"lecture", "la lecture sur le téléphone ne marche plus"), (r".", "une page de la médiathèque ne répond pas"),
)
# Mots d'outils -> mots de tous les jours (textes A et lignes du bilan).
_MOTS_SIMPLES = (
    (r"\s*\((journalctl|voir|detail|détail|journal)[^)]*\)", ""), (r"\s*\([^)]*[_*][^)]*\)", ""), (r"\s*;?\s*(voir|détail|detail|journal)\s*:?\s*(/|plan/|scripts/)\S+", ""),
    (r"(?<![\w/])(/srv|/var|/mnt|/dev|plan|scripts)/\S+", ""), (r"\bmedia-([\w@.:-]+?)\.service\b", r"\1"),
    (r"\bAllDebrid\b", "le service de streaming"), (r"\bRadarr\b", "le gestionnaire de films"), (r"\bSonarr\b", "le gestionnaire de séries"),
    (r"\bBazarr\b", "le gestionnaire de sous-titres"), (r"\bProwlarr\b", "la recherche"), (r"\bBox AM6B\+", "La box"), (r"\bKodi\b", "la box"),
    (r"\bTrident\b", "Trident"), (r"\s{2,}", " "),
)
LANGUES_CODES = {"ita": "italien", "spa": "espagnol", "fre": "français", "fra": "français", "eng": "anglais", "ger": "allemand", "deu": "allemand",
                 "jpn": "japonais", "por": "portugais"}


def simplifier(texte):
    """Retire chemins, commandes, noms d'unités et noms d'outils d'un texte (pour un message qui atteint le téléphone ou le bilan)."""
    t = texte or ""
    for a, b in _MOTS_SIMPLES:
        t = re.sub(a, b, t)
    return t.strip(" ;,")


def politique_coupee():
    """Vrai si la politique est coupée (fichier config/notifs-politique.off ou NOTIFS_POLITIQUE=0) : comportement d'avant le 23/12 au soir."""
    return os.environ.get("NOTIFS_POLITIQUE") == "0" or os.path.exists(os.path.join(RACINE, "config", "notifs-politique.off"))


def politique_active(base=None):
    """La politique s'applique aux envois vers le vrai serveur ntfy (ou partout avec NOTIFS_POLITIQUE=force), sauf si elle est coupée."""
    if politique_coupee():
        return False
    if os.environ.get("NOTIFS_POLITIQUE") == "force":
        return True
    b = base or NTFY_URL
    return (b if b.endswith("/") else b + "/") in NTFY_REELS


def en_essai(titre=""):
    """Raison (texte court) pour laquelle cet envoi est un essai, ou "" : titre d'essai, simulation, bac d'essai, autre racine."""
    t = (titre or "").strip().lower()
    if re.search(r"\[essai|^(essai|test)\b|^alerte de test", t):
        return "titre d'essai"
    if os.environ.get("NTFY_ESSAI") == "1":
        return "NTFY_ESSAI=1"
    if any(a in ("--simuler", "--simulation", "--dry-run", "--essai") for a in sys.argv[1:]):
        return "lancé en simulation"
    if RACINE != "/srv/media-stack":
        return "autre racine (%s)" % RACINE
    if not os.path.realpath(os.path.abspath(__file__)).startswith(SCRIPTS_REELS):
        return "bibliothèque copiée hors de la pile"
    a0 = sys.argv[0] if sys.argv else ""
    if a0 not in ("", "-c", "-") and os.path.exists(a0):
        r = os.path.realpath(a0)
        if not r.startswith(SCRIPTS_REELS) or r.startswith(SCRIPTS_REELS + "tests/"):
            return "script hors de la pile ou banc d'essai (%s)" % os.path.basename(r)
    return ""


def heures_calmes_maintenant(maintenant=None):
    try:
        import nuit_calme
        return nuit_calme.actif() and nuit_calme.heures_calmes(maintenant)
    except Exception:
        t = maintenant or datetime.datetime.now()
        m = t.hour * 60 + t.minute
        return m >= 23 * 60 or m < 7 * 60 + 30


def regle_de(titre, message=""):
    """(règle, classe, jour, nuit) de la table POLITIQUE pour ce titre, ou None (titre inconnu : rien ne change)."""
    t = titre_propre(re.sub(r"\[essai[^\]]*\]\s*", "", titre or "")).lower()
    for nom, motif, motif_texte, classe, jour, nuit in POLITIQUE:
        if re.search(motif, t) and (motif_texte is None or re.search(motif_texte, (message or "").lower())):
            return nom, classe, jour, nuit
    return None


def mode_alerte(message):
    """Mode d'une alerte du matin d'après ses lignes : « sonne » si une ligne l'est (ou est inconnue), sinon « bilan », sinon « journal »."""
    modes = []
    for l in (message or "").splitlines():
        l = l.strip().lstrip("-• ").strip()
        if not l or l.lower().startswith("info"):
            continue
        modes.append(next((m for motif, m, _ in ALERTES_LIGNES if re.search(motif, l.lower())), "sonne"))
    return "sonne" if "sonne" in modes or not modes else ("bilan" if "bilan" in modes else "journal")


def controles_urgents(message):
    """Noms des contrôles de la nuit (lignes « • Nom : détail ») qui sont une panne (absents de CONTROLES_NON_URGENTS)."""
    noms = [g.group(1).strip() for g in re.finditer(r"^•\s*(.+?) : ", message or "", re.M)]
    return [n for n in noms if not re.search(CONTROLES_NON_URGENTS, n.lower())]


def decider(titre, message="", priorite=None, maintenant=None, urgent=None):
    """Décision de la politique : {"regle", "classe", "mode", "essai"}. Pure (aucune entrée/sortie, hors lecture de nuit_calme)."""
    essai = en_essai(titre)
    if essai:
        return {"regle": "essai", "classe": "C", "mode": "essai", "essai": essai}
    r = regle_de(titre, message)
    if urgent:
        return {"regle": r[0] if r else "urgent", "classe": "A", "mode": "sonne", "essai": ""}
    if not r:
        return {"regle": None, "classe": None, "mode": "appelant", "essai": ""}
    nom, classe, jour, nuit = r
    mode = nuit if heures_calmes_maintenant(maintenant) else jour
    if mode == "selon-lignes":
        mode = mode_alerte(message)
        classe = {"sonne": "A", "bilan": "B"}.get(mode, "C")
    elif mode == "selon-controles":
        mode = "sonne" if controles_urgents(message) or not re.search(r"^•", message or "", re.M) else "bilan"
        classe = "A" if mode == "sonne" else "B"
    return {"regle": nom, "classe": classe, "mode": mode, "essai": ""}


def _nom_serie(s):
    return re.sub(r"\s*\(\d{4}\)\s*$", "", (s or "").strip()).strip().lower()


def objets(titre, message=""):
    """Objets (épisodes « e:série:S:E », films « f:titre ») d'une notification, quel que soit son émetteur : « Nouvel épisode : X S01E08 »,
    sa forme réécrite (« X : nouvel épisode », « saison 1, épisodes 1, 2 et 8 »), « Disponible » de la page (« X (2026) est disponible (S01E08). »,
    « X : 3 envois / • S01E01 … »). Ensemble vide si rien n'est reconnu."""
    t, m, out = (titre or "").strip(), (message or "").strip(), set()
    g = re.match(r"^nouvel épisode : (.+?) S(\d+)E(\d+)", t, re.I)
    if g:
        return {"e:%s:%d:%d" % (_nom_serie(g.group(1)), int(g.group(2)), int(g.group(3)))}
    g = re.match(r"^(.+?) : (?:nouvel épisode|\d+ (?:nouveaux )?épisodes disponibles)$", t, re.I)
    if g:
        for s, eps in re.findall(r"saison (\d+), épisodes? ([\d, et]+)", m, re.I):
            for e in re.findall(r"\d+", eps):
                out.add("e:%s:%d:%d" % (_nom_serie(g.group(1)), int(s), int(e)))
        return out
    if t.lower() == "disponible" or re.search(r" est disponible$", t, re.I):
        g = re.match(r"^(.+?)(?: est disponible| est arrivée?| : \d+ envois)", m) or re.match(r"^(.+?) est disponible$", t, re.I)
        if g:
            nom = _nom_serie(g.group(1))
            eps = re.findall(r"S(\d+)E(\d+)", m)
            out |= {"e:%s:%d:%d" % (nom, int(s), int(e)) for s, e in eps} if eps else {"f:" + g.group(1).strip().lower()}   # film : avec l'année
    return out


def _eps_texte(eps):
    """{saison: [épisodes]} -> « saison 1, épisodes 1, 2 et 8 ; saison 2, épisode 1 »."""
    parts = []
    for s in sorted(eps):
        e = sorted(set(eps[s]))
        liste = ", ".join(str(x) for x in e[:-1]) + (" et " if len(e) > 1 else "") + str(e[-1])
        parts.append("saison %d, épisode%s %s" % (s, "s" if len(e) > 1 else "", liste))
    return " ; ".join(parts)


def reformuler(regle, titre, message):
    """(titre, texte) en français simple pour une notification qui atteint le téléphone ; (titre, message) inchangés si la règle n'a pas de texte."""
    t, m = titre or "", message or ""
    if regle == "nouvel-episode":
        g = re.match(r"^nouvel épisode : (.+?) S(\d+)E(\d+)", t, re.I)
        if g:
            return ("%s : nouvel épisode" % g.group(1).strip(),
                    "%s : arrivé. Tu peux le regarder sur la TV ou sur ton téléphone. Rien à faire."
                    % _eps_texte({int(g.group(2)): [int(g.group(3))]}).capitalize())
    if regle == "version-allegee":
        g = re.match(r"^(.+?) : ([\d,.]+ (?:Go|Mo))", m)
        nom = g.group(1) if g else m.split(" : ")[0]
        taille = g.group(2) if g and not re.match(r"^0([,.]0)? ", g.group(2)) else ""
        return ("Version allégée prête : %s" % nom[:40],
                "La version allégée que tu as demandée est prête%s. Elle reste disponible 7 jours. Rien à faire." % (" (%s)" % taille if taille else ""))
    if regle in ("panne-pile", "panne-slice"):
        u = re.sub(r"^échec : ", "", titre_propre(t).lower())
        textes = {
            "stack": ("La médiathèque ne démarre pas", "Ses services sont arrêtés : la TV et la page Mes demandes ne marchent pas pour l'instant. "
                      "La station réessaie toute seule ; si ça dure plus d'une heure, redémarre la station."),
            "isolement": ("Protection de la médiathèque en panne", "Le pare-feu de la médiathèque n'a pas démarré : la lecture peut être coupée. "
                          "La station réessaie toute seule ; si ça dure, ouvre la page Santé (bouton Ouvrir)."),
            "sauvegarde": ("Sauvegarde en échec", "La sauvegarde automatique des réglages n'a pas pu se faire. Rien n'est perdu ; "
                           "si le bilan de demain matin le redit, ouvre la page Santé (bouton Ouvrir)."),
        }
        return textes.get(u, ("Maintenance de la nuit en échec", "Après la maintenance automatique, des services ne sont pas repartis : la TV ou la page "
                              "peuvent ne pas marcher. Ouvre la page Santé (bouton Ouvrir) pour voir ce qui manque."))
    if regle == "panne-ecran-noir":
        return ("La TV reste sur un écran noir", "L'écran noir de la box n'a pas pu être réparé tout seul. Éteins puis rallume la box ; rien d'autre à faire.")
    if regle == "usure-ssd":
        return ("Le disque interne de la station s'use", "Le disque système de la station approche de sa limite d'usure (relevé du jour). "
                "Rien ne casse aujourd'hui ; prévois de le remplacer à ton retour.")
    if regle == "certificat-expire":
        return ("La page Mes demandes n'est plus sécurisée", "Son certificat a expiré : le téléphone peut refuser de l'ouvrir. "
                "Ouvre la page Santé (bouton Ouvrir) pour le détail.")
    if regle == "controle-nuit":
        dits = []
        for n in controles_urgents(m):
            p = next(ph for motif, ph in CONTROLES_SIMPLES if re.search(motif, n.lower()))
            if p not in dits:
                dits.append(p)
        if dits:
            return ("Panne détectée cette nuit", "Ce que ça change : %s. La station réessaie toute seule ; ouvre la page Santé (bouton Ouvrir) pour le détail."
                    % " ; ".join(dits))
    if regle == "alerte":
        dits = []
        for l in m.splitlines():
            l = l.strip().lstrip("-• ").strip()
            if not l or l.lower().startswith("info"):
                continue
            mo = next(((md, ph) for motif, md, ph in ALERTES_LIGNES if re.search(motif, l.lower())), ("sonne", None))
            if mo[0] == "sonne":
                dits.append(mo[1] or simplifier(l).rstrip(".") + ".")
        if dits:
            return ("Alerte : " + (dits[0][:50].rstrip(" .:") if len(dits) == 1 else "%d problèmes" % len(dits)),
                    "\n".join(dits) + "\nOuvre la page Santé (bouton Ouvrir) pour le détail.")
    return t, m


def ligne_bilan(titre, message=""):
    """Ligne courte, en langage simple, d'un message rendu silencieux (classe B), pour « À voir sans urgence » du bilan. None = déjà dit
    ailleurs dans le bilan (arrivées, meilleures versions, copies, replis, échecs d'unités, tests) ou machinerie."""
    r = regle_de(titre, message)
    nom = r[0] if r else None
    t, m = titre_propre(re.sub(r"\[essai[^\]]*\]\s*", "", titre or "")), message or ""
    if nom in (None, "copie-disque", "repli", "echec-unite", "tests-rouge", "tests-vert", "slice-echec-repare", "bilan") or (r and r[1] == "C"):   # bilan-profils-20261224 : « bilan »
        return None if nom else simplifier(t)
    if nom == "promesse":                                   # coherence-20261225 : le titre est coupé à 60 caractères, le message porte la ligne
        if not m.strip():
            return simplifier(t)
        l = m.splitlines()[0]
        g = re.match(r"^(.+?) : \1 : (.*)$", l)            # message regroupé déplié : « Titre : Titre : détail » -> « Titre : détail »
        l = "%s : %s" % (g.group(1), g.group(2)) if g else l
        if not re.match(r"^promesse non tenue", l, re.I):
            l = "Promesse non tenue : " + l
        l = re.split(r" ; remis en tête", l)[0]               # la suite (file des remux) est de la machinerie
        return simplifier(l)[:160]
    if nom == "qualite":
        if re.match(r"^remplacement à vérifier", t, re.I):
            g = re.match(r"^(.+?) : pistes perdues : ([\w,]+)", m)
            if g:
                return "%s : la nouvelle version a perdu des langues (%s)" % (re.sub(r"\s*\(\d{4}\)$", "", g.group(1)),
                                                                            ", ".join(LANGUES_CODES.get(x, x) for x in g.group(2).split(",")))
            nom_t = re.sub(r"^remplacement à vérifier\s*[—:-]*\s*", "", t, flags=re.I)
            if not nom_t:                                   # coherence-20261225 : message regroupé déplié, le titre du film est dans le texte
                nom_t = re.sub(r"\s*\(.*$", "", m.split(" : ")[0]).strip()
            if re.search(r"prise refusée|^[^:]*\(pri", t + " " + m, re.I):      # titre coupé à 60 caractères : « (pri… »
                return "%s : prise refusée avant le remplacement (rien n'a changé), carte à revoir" % (nom_t or "un film")
            return "%s : nouvelle version à vérifier" % (nom_t or "un film")
        if re.search(r"aucun import après", m, re.I):
            return "%s : la meilleure version n'est pas encore arrivée" % (re.sub(r"^meilleure qualité\s*:?\s*", "", t, flags=re.I) or m.split(" : ")[0])
        g = re.match(r"^langues : (\d+)", t, re.I)
        if g:
            return "%s avec une langue manquante" % g.group(1) + (" titres" if int(g.group(1)) > 1 else " titre")
        return None                                         # meilleures versions et remplacements : déjà dits (historique, fichiers de nuit)
    if nom == "fichiers":
        g, tr = re.search(r"(\d+) nouveau", t + " " + m), re.search(r"tronqué\s*:\s*(\d+)", m, re.I)
        return "%s fichiers à vérifier%s" % (g.group(1) if g else "des", " (dont %s incomplets)" % tr.group(1) if tr else "")
    if nom == "pas-trouve":
        return "%s : sorti, pas encore trouvé (nouvel essai automatique)" % re.sub(r"^épisode pas encore trouvé : ", "", t, flags=re.I)
    if nom == "sous-titres":
        g = re.match(r"^sous-titres français ajoutés : (\d+)", t, re.I)       # coherence-20261225 : films en VO, .srt français par Bazarr
        if g:
            return "Sous-titres français ajoutés : %s" % g.group(1)
        return "sous-titres français trouvés"
    if nom == "hebdo":
        if re.match(r"^la séance", t, re.I):
            return "la séance de la semaine est prête"
        if re.match(r"^résumé", t, re.I):
            return "le résumé de la semaine est prêt"
        if re.match(r"^bilan de la semaine", t, re.I):
            return simplifier(t).lower()
        return simplifier(t)
    if nom == "applis":
        g = re.match(r"^(sonarr|radarr|prowlarr|bazarr) - (.+)", t, re.I)
        qui = {"sonarr": "le gestionnaire de séries", "radarr": "le gestionnaire de films"}.get(g.group(1).lower(), "un gestionnaire") if g else "?"
        return None if g and "manual interaction" in g.group(2).lower() else "%s signale un problème (sans urgence)" % qui
    if nom == "mediatheque":
        g = re.match(r"^médiathèque : demande de (\w+), (.+)", t, re.I)
        return ("demande des %s : %s (à accepter ou refuser)" % (g.group(1), g.group(2))) if g else simplifier(t)
    if nom == "box":
        return "la TV s'est éteinte toute seule (personne ne regardait)" if t.lower().startswith("tv") else "la box : mémoire ou système à surveiller"
    if nom == "page-defaut":
        return "la page Mes demandes a un défaut d'affichage"
    if nom == "certificat":
        return "le certificat de la page Mes demandes est à renouveler bientôt"
    if nom == "alerte":
        ls = []
        for l in m.splitlines():
            l = l.strip().lstrip("-• ").strip()
            if l and not l.lower().startswith("info"):
                ph = next((ph for motif, _, ph in ALERTES_LIGNES if re.search(motif, l.lower())), None)
                ls.append(ph or simplifier(l))
        return "; ".join(x for x in ls if x)[:120] or simplifier(t)
    return simplifier(t)


def sujet_externe(famille, maintenant=None):
    """Sujet ntfy voulu pour un émetteur qui ne passe pas par ntfy() (connexions de Sonarr / Radarr, séance, page) : None = sujet habituel."""
    if politique_coupee():
        return None
    regle = next((p for p in POLITIQUE if p[0] == famille), None)
    if not regle:
        return None
    mode = regle[5] if heures_calmes_maintenant(maintenant) else regle[4]
    return SUJET_BILAN if mode in ("bilan", "journal") else None


def _deja_notifie(jeton, topic, base, objs):
    """Vrai si un des objets a déjà fait l'objet d'une notification sur le sujet du téléphone dans les 24 h (tout émetteur)."""
    for m in _recents(jeton, topic, None, base, "%ds" % FENETRE_OBJET_S):
        if objets(m.get("title"), m.get("message")) & objs:
            return True
    return False


def _serie_en_cours(jeton, topic, base, serie):
    """Dernière notification « X : … épisodes » de la même série (30 min) : (sequence_id, {saison: [épisodes]}) ou None."""
    for m in reversed(_recents(jeton, topic, None, base, "%ds" % FENETRE_SERIE_S)):
        if not str(m.get("sequence_id") or "").startswith("s-"):
            continue
        o = {x for x in objets(m.get("title"), m.get("message")) if x.startswith("e:%s:" % serie)}
        if o:
            eps = {}
            for x in o:
                _, s, e = x.rsplit(":", 2)
                eps.setdefault(int(s), []).append(int(e))
            return m.get("sequence_id") or m["id"], eps
    return None


# ---------------------------------------------------------------------------------------------------------------------------------
# bilan-profils-20261224 : profils du foyer (Parent, Camille ; rien pour un profil enfant). Lecture SEULE de la page Mes demandes
# (routes GET de plan/PROFILS-20261224.md, en-tête X-Profil), sur la station seulement. Sert au bilan du matin par profil et à
# l'adressage des notifications « nouvel épisode » (ADRESSEES) : sujet du profil qui suit la série s'il est déclaré abonné
# (nuit_calme.sujet_profil), sinon sujet commun, comme avant. Tout échec de lecture = sujet commun.
# ---------------------------------------------------------------------------------------------------------------------------------
PAGE_LOCALE = os.environ.get("DEMANDES_URL", "http://127.0.0.1:8480")
ADRESSEES = ("nouvel-episode",)


def _page_json(chemin, profil=None, timeout=6):
    r = urllib.request.Request(PAGE_LOCALE + chemin, headers=dict({"Accept": "application/json"}, **({"X-Profil": profil} if profil else {})))
    return json.load(urllib.request.urlopen(r, timeout=timeout))


def _titre_court(x):
    return {"type": x.get("type"), "tmdb": int(x.get("tmdb") or 0), "titre": x.get("titre") or ""}


def foyer_lire(timeout=6, demandes=True):
    """{"profils": [{"id", "nom", "enfant"}], "demandes": [{"type", "tmdb", "titre", "annee", "par"}],
    "suivis": {profil adulte: {"reprendre": [{"type", "tmdb", "titre"}], "liste": [{… "date", "code"}]}}, "erreurs": [...]}.
    Lève une exception si le registre des profils est illisible ; une liste illisible est seulement notée dans "erreurs"."""
    reg = _page_json("/w/profils", timeout=timeout)
    f = {"profils": [{"id": p["id"], "nom": p.get("nom") or p["id"], "enfant": bool(p.get("enfant"))} for p in reg.get("profils") or [] if p.get("id")],
         "demandes": [], "suivis": {}, "erreurs": []}
    noms = {p["nom"]: p["id"] for p in f["profils"]}
    adultes = [p["id"] for p in f["profils"] if not p["enfant"]]
    for pid in adultes:
        f["suivis"][pid] = {"reprendre": [], "liste": []}
    taches = ([("demandes", None, "/w/vue")] if demandes else []) + [(cle, pid, chemin) for pid in adultes
                                                                     for cle, chemin in (("reprendre", "/w/reprendre"), ("liste", "/w/ma-liste"))]

    def lire(t):
        try:
            return t, _page_json(t[2], t[1], timeout), None
        except Exception as e:
            return t, None, type(e).__name__

    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(taches))) as ex:      # lectures en même temps (une lente ne retarde pas les autres)
        for (cle, pid, _), r, err in ex.map(lire, taches):
            if err:
                f["erreurs"].append("%s%s : %s" % (cle, " de " + pid if pid else "", err))
            elif cle == "demandes":
                f["demandes"] = [dict(_titre_court(x), annee=x.get("annee"), par=noms.get(x.get("par"))) for x in r.get("demandes") or []]
            else:
                f["suivis"][pid][cle] = [dict(_titre_court(x), **({"date": x.get("date") or "", "code": x.get("code") or ""} if cle == "liste" else {}))
                                         for x in r.get("items") or []]
    return f


def _cle_titre(t):
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\s*\(\d{4}\)\s*$", "", (t or "").lower())).strip()


def foyer_destinataires(foyer, genre, tmdb=None, titre=None, admin="parent"):
    """Profils adultes concernés par un titre : ceux qui l'ont en cours (Continuer), dans leur liste, ou qui l'ont demandé ; à défaut, si
    le titre fait partie des demandes sans demandeur connu (tout ce qui date d'avant les profils), l'administrateur ; sinon personne
    (le titre ne compte que dans la ligne « Foyer »). Fonction pure."""
    adultes = [p["id"] for p in (foyer or {}).get("profils") or [] if not p.get("enfant")]
    tmdb, ct = int(tmdb or 0), _cle_titre(titre)
    meme = lambda x: x.get("type") == genre and ((tmdb and x.get("tmdb") == tmdb) or (not tmdb and ct and _cle_titre(x.get("titre")) == ct))
    qui = [p for p in adultes if any(meme(x) for cle in ("reprendre", "liste") for x in ((foyer.get("suivis") or {}).get(p) or {}).get(cle) or [])]
    dem = [x for x in (foyer or {}).get("demandes") or [] if meme(x)]
    qui += [x["par"] for x in dem if x.get("par") in adultes and x["par"] not in qui]
    if not qui and dem and admin in adultes:
        qui = [admin]
    return qui


def sujets_adresses(fiche=None, titre=None, sujet_commun=None):
    """Sujets ntfy où doit sonner une notification liée à un titre (ensemble ; {sujet_commun} si personne n'est abonné à son sujet, si
    le titre n'est suivi par personne ou si la lecture échoue). Aucune requête tant qu'aucun profil n'est déclaré abonné."""
    commun = sujet_commun or env("NTFY_TOPIC", "media")
    try:
        import nuit_calme
        etat = nuit_calme.profils_notifs()
        if not etat or not any(p.get("abonne") for p in etat["profils"].values()):
            return {commun}
        genre, tmdb = (fiche[0], fiche[1]) if fiche and len(fiche) == 2 else ("tv", None)
        nom = re.sub(r"\s+S\d+E\d+.*$", "", re.sub(r"^[^:]+:\s*", "", titre or ""))
        qui = foyer_destinataires(foyer_lire(timeout=4), genre, tmdb, nom, etat.get("admin") or "parent")
        return {nuit_calme.sujet_profil(p, etat) or commun for p in qui} or {commun}
    except Exception:
        return {commun}
# ===================================================================== fin notifs-20261223 (bloc ; trois insertions marquées dans ntfy())


# ia-autour-20261225 : le serveur ntfy relaie CHAQUE message, quel que soit son sujet, vers ntfy.sh (réveil de l'iPhone, accord du 22/12).
# Les sujets sans téléphone abonné (bilan de nuit, essais) y partaient aussi : 75 réveils inutiles sur 80 le 25/12, et 17 refus
# « 429 Too Many Requests » le 23/12 (dont 6 messages du sujet de nuit). En-tête X-UnifiedPush: 1 sur ces sujets : le serveur garde le
# message à l'identique (titre, texte, priorité ; le bilan du matin le relit) mais n'envoie aucun réveil vers ntfy.sh (vérifié sur un ntfy
# jetable de la même image : plan/ia-autour-20261225/AMELIORATION-1.md). Les sujets du téléphone ne changent pas.
SANS_REVEIL = (SUJET_BILAN, SUJET_ESSAI)


def entetes_sans_reveil(topic):
    """En-têtes à ajouter à une publication ntfy pour que ce sujet ne réveille pas l'iPhone par ntfy.sh ({} pour un sujet du téléphone)."""
    return {"X-UnifiedPush": "1"} if topic in SANS_REVEIL else {}


def ntfy(titre, message, priorite=None, tags=None, clic=None, topic=None, url=None, timeout=15, categorie=None,
         affiche=None, fiche=None, ouvrir=None, regrouper=True, cle=None, urgent=None, _sujet_tel=None, jeton=None):
    """Publie une notification ntfy (jeton Bearer lu dans secrets/). Renvoie True si envoyée (ou ignorée comme doublon), False sinon (jamais d'exception).

    Anciens appels : ntfy(titre, message, priorite=3, tags=[...], clic=...) restent valables.
    Nouveautés (22/12/2026) :
      categorie  : ajout | meilleure | soustitres | probleme | avoir | repare | nuit | discret (sinon FAMILLES, puis devinée). Elle donne
                   l'icône (PNG Lucide), l'étiquette ntfy et la priorité (problème 4, à voir 3, information 2, observation 1).
      affiche    : URL d'affiche ou chemin TMDb : envoyée en icône ET en pièce jointe.
      fiche      : ('movie'|'tv', tmdbId) : bouton « Ouvrir » vers la fiche de la PWA (touche aussi la notification). `ouvrir` : URL explicite.
      regrouper  : True = pas de doublon (même texte en 10 min) et les rafales d'une même catégorie (5 min) deviennent UN message mis à jour.
      cle        : (2e passe) un message de même clé envoyé dans les 30 min est REMPLACÉ (ex. l'alerte « Écran noir » par « Écran noir résolu »).
    Titres reconnus par FAMILLES : titre harmonisé (titre_propre), étiquette de famille, lien par défaut (Homepage, PWA, Bilan) ;
    un lien du réseau de la maison est remplacé par l'adresse Tailscale (le téléphone hors de la maison n'atteint pas 10.0.0.10)."""
    jeton = jeton or env("NTFY_TOKEN")                 # ia-autour-20261225 : jeton de l'appelant (bancs d'essai : faux jeton du banc)
    if not jeton:
        return False
    topic_appelant = topic                             # notifs-20261223
    # bilan-profils-20261224 : _sujet_tel = sujet du téléphone d'UN profil (media-parent…) ; il est traité comme le sujet commun
    # (politique, texte simple, doublons, saison regroupée), chacun dans son sujet. Absent : sujet commun, rien ne change.
    sujet_tel = _sujet_tel or env("NTFY_TOPIC", "media")   # sujet du téléphone
    topic = topic or sujet_tel
    # notifs-20261223 (1/3) : politique (table POLITIQUE) -> sujet (téléphone, bilan, essai) ; titre absent de la table : rien ne change
    dec = None
    if politique_active(url):
        dec = decider(titre, message, priorite, urgent=urgent)
        if dec["mode"] == "sonne" and dec["regle"] in ADRESSEES and topic_appelant is None and _sujet_tel is None:
            cibles = sujets_adresses(fiche, titre, sujet_tel)          # bilan-profils-20261224 : ceux qui suivent la série, s'ils sont abonnés
            if cibles != {sujet_tel}:
                return all([ntfy(titre, message, priorite, tags, clic, None, url, timeout, categorie, affiche, fiche, ouvrir, regrouper, cle, urgent,
                                 _sujet_tel=c, jeton=jeton) for c in sorted(cibles)])
        if dec["mode"] == "essai":
            topic, regrouper = SUJET_ESSAI, False
        elif topic_appelant not in (None, sujet_tel):
            dec = None                                 # sujet imposé par l'appelant (heures calmes, autre sujet) : respecté
        elif dec["mode"] in ("bilan", "journal"):
            topic = SUJET_BILAN
    au_tel = bool(dec) and topic == sujet_tel and dec["mode"] in ("sonne", "discret", "appelant") and bool(dec["regle"])
    fam = famille(titre, message)
    if fam:
        cat = fam[1]
        if cat == "auto":                              # catégorie de l'appelant, sinon d'après sa priorité
            cat = categorie if categorie in CATEGORIES else ("probleme" if (priorite or 0) >= 4 else "nuit")
        titre = titre_propre(titre)
    else:
        cat = categorie if categorie in CATEGORIES else deviner_categorie(titre, tags, priorite)
    if au_tel:                                        # notifs-20261223 (2/3) : texte simple pour ce qui atteint le téléphone
        titre, message = reformuler(dec["regle"], titre, message)
    if cat is None:                                   # ancien comportement, inchangé
        corps = {"topic": topic, "title": titre, "message": message, "priority": priorite or 3}
        if au_tel and dec["mode"] in ("sonne", "discret"):   # notifs-20261223
            corps["priority"] = max(corps["priority"], 3) if dec["mode"] == "sonne" else 2
        if tags:
            corps["tags"] = list(tags)
        if clic:
            corps["click"] = lien_public(clic)         # liens-tailscale-20261225 : cette voie envoyait l'adresse de la maison telle quelle
        try:
            r = urllib.request.Request(url or NTFY_URL, json.dumps(corps).encode(), dict({"Authorization": "Bearer " + jeton, "Content-Type": "application/json"},
                                                                                          **entetes_sans_reveil(topic)))
            urllib.request.urlopen(r, timeout=timeout).read()
            return True
        except Exception:
            return False
    icone, pluriel, prio_def = CATEGORIES[cat]
    base = url or NTFY_URL
    if not base.endswith("/"):
        base += "/"
    if fam:
        prio = prio_def                                # table des familles : priorité de la catégorie, quelle que soit celle de l'appelant
    else:
        prio = max(priorite or 0, prio_def) if cat == "probleme" else (prio_def if priorite in (None, 3) else priorite)
    if au_tel and dec["mode"] in ("sonne", "discret"):   # notifs-20261223 : sonne = priorité 3 au moins ; discret = 2 (sans son)
        prio = max(prio, 3) if dec["mode"] == "sonne" else 2
    nom, message = titre.strip()[:80], message[:3600]
    defaut = {"pwa": PWA_PUBLIC + "/", "bilan": PWA_PUBLIC + "/#bilan", "accueil": HOMEPAGE_PUBLIC}.get(fam[2] if fam else "", "")
    lien = lien_public(ouvrir or lien_fiche(fiche) or clic or defaut)
    img = affiche_url(affiche)
    icone_url = img or ICONES_URL + icone                 # affiche du titre si on l'a, sinon l'icône de la catégorie
    seq = "%s-%d" % (cat, int(time.time()))
    etiquette = ETIQUETTES[cat]
    sans = lambda x: re.sub(r"[^a-z]", "", x.replace("é", "e").replace("è", "e"))
    etiquettes = [etiquette] + ([fam[0]] if fam and not sans(fam[0]).startswith(sans(etiquette)[:5]) else [])
    try:
        # notifs-20261223 (3/3) : un objet (épisode, film) = une notification qui sonne par 24 h ; épisodes d'une série regroupés (30 min)
        if au_tel and dec["mode"] == "sonne":
            objs = objets(titre, message)
            if objs and _deja_notifie(jeton, topic, base, objs):
                return True                            # déjà annoncé (par la page ou par un autre script) : pas de deuxième sonnerie
            if dec["regle"] == "nouvel-episode" and objs:
                cle_serie = next(iter(objs)).rsplit(":", 2)[0][2:]
                aff = re.sub(r" : nouvel épisode$", "", nom)
                seq, regrouper = "s-%s-%d" % (re.sub(r"[^a-z0-9]", "", cle_serie)[:20], int(time.time())), False
                en_cours = _serie_en_cours(jeton, topic, base, cle_serie)
                if en_cours:
                    seq, eps = en_cours
                    for x in objs:
                        _, s_, e_ = x.rsplit(":", 2)
                        eps.setdefault(int(s_), []).append(int(e_))
                    n = sum(len(set(v)) for v in eps.values())
                    nom = "%s : %d épisodes disponibles" % (aff, n)
                    message = "%s : arrivés. Tu peux les regarder sur la TV ou sur ton téléphone. Rien à faire." % _eps_texte(eps).capitalize()
                    prio = 2                           # mise à jour de la même notification, sans nouvelle sonnerie
        if cle:
            seq = "c-%s-%d" % (re.sub(r"[^a-z0-9]", "", str(cle).lower())[:24], int(time.time()))
            prec = [m for m in _recents(jeton, topic, None, base, "%ds" % FENETRE_CLE_S)
                    if str(m.get("sequence_id") or "").startswith(seq.rsplit("-", 1)[0] + "-")]
            if prec:
                avant = prec[-1]
                seq = avant.get("sequence_id") or avant["id"]
                h = time.strftime("%H:%M", time.localtime(avant.get("time") or time.time()))
                message = "%s\n(remplace « %s » de %s)" % (message, avant.get("title") or "", h)
            regrouper = False                          # une suite à clé n'est jamais fondue dans une rafale
        if regrouper:
            # dernière version de chaque suite, toutes catégories, puis filtre : une suite remplacée depuis (autre catégorie) ou à clé est écartée
            recents = [m for m in _recents(jeton, topic, None, base)
                       if (etiquette in (m.get("tags") or []) or cat in (m.get("tags") or [])) and not str(m.get("sequence_id") or "").startswith("c-")]
            if any(m.get("title") == nom and m.get("message") == message for m in recents) or \
               any(("• " + titre.strip() + " : " + message.splitlines()[0]) in (m.get("message") or "") for m in recents if set(GROUPE) & set(m.get("tags") or [])):
                return True                            # doublon : déjà notifié
            dernier = recents[-1] if recents else None
            if dernier and pluriel and time.time() - dernier["time"] <= FENETRE_RAFALE_S:
                avant = dernier.get("message") or ""
                deja_groupe = bool(set(GROUPE) & set(dernier.get("tags") or []))
                if not deja_groupe:
                    t0 = dernier.get("title") or ""
                    avant = "• %s : %s" % (t0, avant.splitlines()[0] if avant else "")
                lignes = (avant.splitlines() + ["• %s : %s" % (titre.strip(), message.splitlines()[0] if message else "")])[-20:]
                message, nom = "\n".join(lignes), "%d %s" % (len(lignes), pluriel)
                seq, etiquettes, img = dernier.get("sequence_id") or dernier["id"], [etiquette, GROUPE[0]], ""
                icone_url = ICONES_URL + icone
                lien = lien if deja_groupe else (HOMEPAGE_PUBLIC if cat in ("probleme", "avoir") else PWA_PUBLIC + "/")
                prio = max(prio, dernier.get("priority") or 0) if cat == "probleme" else prio
    except Exception:
        pass                                           # lecture impossible : on publie simplement
    en_tetes = {"Authorization": "Bearer " + jeton, "Title": _rfc2047(nom), "Priority": str(prio), "Tags": _rfc2047(",".join(etiquettes))}
    if lien:
        en_tetes["Click"] = lien
        en_tetes["Actions"] = "view, Ouvrir, " + lien
    en_tetes["Icon"] = icone_url
    en_tetes.update(entetes_sans_reveil(topic))        # ia-autour-20261225
    if img:
        en_tetes["Attach"] = img
    try:
        r = urllib.request.Request("%s%s/%s" % (base, topic, seq), message.encode("utf-8"), en_tetes)
        urllib.request.urlopen(r, timeout=timeout).read()
        return True
    except Exception:
        return False


def kodi_hote():
    """« hôte:port » du JSON-RPC de la box : KODI_RPC_HOTE (essais contre un faux Kodi) sinon COREELEC_HOST de media.env + :8080."""
    return os.environ.get("KODI_RPC_HOTE") or (env("COREELEC_HOST", fichiers=("media.env",)) + ":8080")


def rpc(methode, params=None, hote=None, timeout=8, brut=False):
    """Appel JSON-RPC de Kodi (identifiants KODI_WEB_USER / KODI_WEB_PASSWORD de apps.env). Renvoie « result » (ou la réponse entière si brut=True).
    Lève l'exception réseau telle quelle : l'appelant décide quoi faire d'une box injoignable."""
    auth = "Basic " + base64.b64encode((env("KODI_WEB_USER") + ":" + env("KODI_WEB_PASSWORD")).encode()).decode()
    corps = json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}}).encode()
    r = urllib.request.Request("http://%s/jsonrpc" % (hote or kodi_hote()), corps, {"Content-Type": "application/json", "Authorization": auth})
    rep = json.load(urllib.request.urlopen(r, timeout=timeout))
    return rep if brut else rep.get("result")


# ---------------------------------------------------------------------------------------------------------------------------------
# JSON-RPC de la box Kodi, version unique (22/12/2026) : kodi_rpc / kodi_libre. À préférer à rpc() et aux copies locales des scripts.
# ---------------------------------------------------------------------------------------------------------------------------------
KODI_HOTE_DEFAUT = "10.0.0.20"      # Ugoos AM6B+ (Ethernet) ; repli : liaison CPL, déjà utilisée par kodi-rattrapage, ameliorer, reperes-calcul
KODI_HOTE_REPLI = "10.0.0.21"
KODI_PORT = 8080
# Méthodes refusées par kodi_rpc, sans exception possible : Clean (a déjà supprimé des fiches à tort : Kodi 21 ignore « directory »)
# et changement de profil. Les méthodes System.* d'arrêt ne passent qu'avec autorise_systeme=True. L'arrêt après 30 min de pause est un
# add-on posé SUR la box : aucun script de la station n'a de raison d'appeler System.* aujourd'hui.
KODI_REFUSEES = frozenset(m.lower() for m in ("VideoLibrary.Clean", "Profiles.LoadProfile"))
KODI_SYSTEME = frozenset(m.lower() for m in ("System.Shutdown", "System.Reboot", "System.Suspend", "System.Hibernate"))
_kodi_etat = {"bon": None, "dernier": 0.0}


class KodiErreur(RuntimeError):
    """Refus de la liste noire, identifiants absents, ou erreur renvoyée par Kodi (« methode : message »)."""


class KodiInjoignable(OSError, KodiErreur):
    """Aucune adresse n'a répondu (délai, refus de connexion, réponse illisible). Est aussi une OSError : les anciens `except OSError` restent valables."""


BOX_ABSENTE = "/srv/media-stack/config/BOX-ABSENTE"   # box-absence-20261224 : interrupteur unique de la pause d'absence (scripts/box-absence.py)


def box_absente():
    """True si la box est en pause d'absence : rien ne doit lui être envoyé (ni JSON-RPC, ni SSH, ni ping). BOX_ABSENCE_INTERRUPTEUR : essais."""
    return os.path.exists(os.environ.get("BOX_ABSENCE_INTERRUPTEUR") or BOX_ABSENTE)


def kodi_hotes():
    """Adresses à essayer, dans l'ordre. KODI_RPC_HOTE (essais contre un faux Kodi) = cette adresse seule, sans repli."""
    force = os.environ.get("KODI_RPC_HOTE")
    if force:
        return [force]
    h = env("COREELEC_HOST", fichiers=("media.env",)) or KODI_HOTE_DEFAUT
    liste = ["%s:%d" % (h, KODI_PORT), "%s:%d" % (KODI_HOTE_REPLI, KODI_PORT)]
    if _kodi_etat["bon"] in liste:                        # l'adresse qui a répondu en dernier d'abord (évite d'attendre un délai à chaque appel)
        liste.remove(_kodi_etat["bon"]); liste.insert(0, _kodi_etat["bon"])
    return liste


def kodi_rpc(methode, params=None, timeout=15, autorise_systeme=False, hote=None, brut=False):
    """Appel JSON-RPC de Kodi, version unique. Renvoie « result » (None si absent) ; brut=True renvoie la réponse entière (sans lever KodiErreur).

    - Adresse : COREELEC_HOST (media.env, sinon 10.0.0.20) puis repli CPL 10.0.0.21 si la première est injoignable ; `hote` = « ip[:port] » impose une adresse seule.
    - Identifiants KODI_WEB_USER / KODI_WEB_PASSWORD (apps.env) : jamais affichés, jamais dans un message d'erreur.
    - Erreurs : KodiErreur (refus de garde, identifiants absents, erreur Kodi), KodiInjoignable (réseau ; sous-classe d'OSError et de KodiErreur).
    - Garde : VideoLibrary.Clean et Profiles.LoadProfile sont TOUJOURS refusés ; System.Shutdown/Reboot/Suspend/Hibernate le sont sauf
      autorise_systeme=True (réservé à un script qui a une vraie raison d'arrêter la box ; aucun aujourd'hui).
    - KODI_RPC_PAUSE_S (secondes, défaut 0) : intervalle minimal entre deux appels du même processus (essais à la main : 1 requête/s au plus)."""
    m = (methode or "").strip().lower()
    if m in KODI_REFUSEES or (m in KODI_SYSTEME and not autorise_systeme):
        raise KodiErreur("%s : refusé par la liste noire de lib_commun (garde de la box)" % methode)
    user, mdp = env("KODI_WEB_USER"), env("KODI_WEB_PASSWORD")
    if not user or not mdp:
        raise KodiErreur("%s : identifiants Kodi absents de secrets/apps.env" % methode)
    auth = "Basic " + base64.b64encode((user + ":" + mdp).encode()).decode()
    corps = json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}}).encode()
    try:
        pause = float(os.environ.get("KODI_RPC_PAUSE_S") or 0)
    except ValueError:
        pause = 0.0
    hotes = [hote if ":" in hote else "%s:%d" % (hote, KODI_PORT)] if hote else kodi_hotes()
    if box_absente() and not os.environ.get("KODI_RPC_HOTE") and not all(h.startswith("127.") for h in hotes):
        raise KodiInjoignable("Kodi injoignable pour %s (box en pause d'absence : rien envoyé)" % methode)
    echecs = []
    for h in hotes:
        if pause > 0:
            time.sleep(max(0.0, _kodi_etat["dernier"] + pause - time.time()))
        _kodi_etat["dernier"] = time.time()
        try:
            r = urllib.request.Request("http://%s/jsonrpc" % h, corps, {"Content-Type": "application/json", "Authorization": auth})
            rep = json.load(urllib.request.urlopen(r, timeout=timeout))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise KodiErreur("%s : identifiants Kodi refusés (HTTP %d) par %s" % (methode, e.code, h))
            echecs.append("%s : HTTP %d" % (h, e.code)); continue
        except (OSError, ValueError) as e:                 # délai, refus, hôte absent, réponse non JSON
            echecs.append("%s : %s" % (h, getattr(e, "reason", None) or e)); continue
        _kodi_etat["bon"] = h
        if brut:
            return rep
        if isinstance(rep, dict) and "error" in rep:
            err = rep["error"] if isinstance(rep["error"], dict) else {}
            raise KodiErreur("%s : %s" % (methode, err.get("message") or rep["error"]))
        return rep.get("result") if isinstance(rep, dict) else None
    raise KodiInjoignable("Kodi injoignable pour %s (%s ; délai %ss)" % (methode, " | ".join(echecs), timeout))


def kodi_libre(idle_s=120, hote=None, timeout=10):
    """True si la box est libre : AUCUNE lecture (pause comprise : Player.GetActivePlayers vide) ET aucune activité depuis idle_s secondes
    (XBMC.GetInfoBooleans System.IdleTime). Toute erreur (box éteinte, injoignable) = False : on ne touche pas à une box dont on ne sait rien.
    Lecture seule, deux requêtes. Reprend le contrôle de kodi-attendre-libre.py."""
    try:
        if kodi_rpc("Player.GetActivePlayers", timeout=timeout, hote=hote):
            return False
        cle = "System.IdleTime(%d)" % int(idle_s)
        return bool((kodi_rpc("XBMC.GetInfoBooleans", {"booleans": [cle]}, timeout=timeout, hote=hote) or {}).get(cle))
    except Exception:
        return False


# ---------------------------------------------------------------------------------------------------------------------------------
# Ligne de commande (2e passe 22/12/2026) : permet aux scripts shell (media-notifier.sh, ssd-usure.sh) de passer par ntfy() ci-dessus.
#   python3 -I lib_commun.py ntfy "Titre" [--priorite N] [--categorie C] [--etiquettes a,b] [--lien URL] [--cle K] [--sans-regroupement] < texte
# Le texte est lu sur l'entrée standard ; aucun secret en argument. Code 0 si envoyée (ou doublon ignoré), 1 sinon.
# Rien ne s'exécute à l'import.
# ---------------------------------------------------------------------------------------------------------------------------------
def _principal(args):
    import argparse
    a = argparse.ArgumentParser(prog="lib_commun.py ntfy")
    a.add_argument("titre")
    a.add_argument("--priorite", type=int)
    a.add_argument("--categorie")
    a.add_argument("--etiquettes", default="")
    a.add_argument("--lien")
    a.add_argument("--cle")
    a.add_argument("--sans-regroupement", action="store_true")
    o = a.parse_args(args)
    texte = sys.stdin.read().strip() if not sys.stdin.isatty() else ""
    ok = ntfy(o.titre, texte or o.titre, priorite=o.priorite, tags=[t for t in o.etiquettes.split(",") if t] or None, categorie=o.categorie,
              ouvrir=o.lien, cle=o.cle, regrouper=not o.sans_regroupement)
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "ntfy":
        sys.exit(_principal(sys.argv[2:]))
    print("usage : python3 -I lib_commun.py ntfy TITRE [options] < texte   (bibliothèque : voir l'en-tête du fichier)", file=sys.stderr)
    sys.exit(2)
