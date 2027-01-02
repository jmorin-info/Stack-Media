#!/usr/bin/env python3
"""disques.py : REGISTRE UNIQUE DES DISQUES (registre-disques-20261229). Lecture, validation et recherche ; aucune écriture, aucun réseau,
aucune commande lancée. Le registre est config/disques.json (généré par scripts/disques-inventaire.py, hors git : il porte les
identifiants réels) ; modèle : config/disques.exemple.json.

Un disque = un VOLUME (une partition qui porte un système de fichiers), reconnu par un identifiant STABLE, jamais par son nom :
  id            « uuid:<UUID du système de fichiers> » ; à défaut « partuuid:… », « serie:<numéro>:<partition> », « by-id:<nom> »
  identifiants  tout ce qui a été relevé : uuid, partuuid, serie, wwn, partition, by_id (liste de noms de /dev/disk/by-id)
  nom           étiquette VUE au dernier relevé : INFORMATIF (deux disques peuvent porter le même nom, un disque peut être renommé)
  nom_attribue  nom ATTENDU, donné une fois pour toutes (box : BOX-01, BOX-02… ; majuscules, chiffres et tiret, 11 caractères au plus,
                jamais réattribué à un autre disque). Ce n'est ni une clé ni un chemin sur lequel compter. Le renommage d'un disque se
                fait côté box seulement, sur proposition : aucun outil d'ici ne renomme. Voir ecart_nom() et scan_autorise().
  alias         nom historique des scripts (« trident ») : pont pour le branchement, facultatif
  role          bibliotheque-perso | pool | box | sauvegarde | a-classer (disque nouveau : rien ne s'en sert tant qu'il n'est pas classé)
  lieu          station | box (où le volume a été vu la dernière fois)
  montage       point de montage (station : /srv/… ; box : /var/media/<étiquette>, qui change si le disque est renommé) ou null
  conteneurs    [{"conteneur": "/data/…", "station": "/srv/…"}] : chemins vus dans les conteneurs (lib_commun.montages_compose)
  pool          point de montage du pool mergerfs dont ce volume est une branche (rôle pool), sinon absent
  seuils        Go libres, repris de config/seuils-espace.json ; une branche n'en porte pas : ils sont sur son pool (voir seuils())
  arborescence  dossiers attendus à la racine du volume (« Films », « Séries »)
  arrivee       jour du premier relevé (AAAA-MM-JJ) ;  vu_le : dernier relevé où le volume était là
  etat          present | absent | quarantaine (la quarantaine n'est jamais levée par l'inventaire)
  box           (lieu box) ce que dit la box : statut (connu, nouveau, refuse, question), ecriture, libre_octets, releve, fichiers_complets
Les pools (montages mergerfs) sont à part, dans « pools » : montage, alias, branches (liste d'id), seuils, conteneurs, arborescence.

Où existe une copie d'un titre (garde « jamais la seule copie », demande de l'orchestration du 29/12) : l'index config/disques-copies.json
(généré, hors git : il porte des titres) : {"version": 1, "copies": [{"titre": "tmdb:603" | "tvdb:81189:S02E05" | "empreinte:<sha256>",
"disque": "<id du registre>", "chemin": "<relatif au volume>", "taille_octets": n, "vu_le": "AAAA-MM-JJ"}]}. Un lien vers le débrideur
n'est PAS une copie : seuls les fichiers réels y entrent. Fonctions : copies_de() et suppression_sure().
copies_connues(titre) réunit TOUS les inventaires disponibles (cet index, les dossiers des disques de la station présents, l'inventaire
que la box écrit elle-même, BOX_INVENTAIRE) et dit sur quels disques le titre existe ; ce qu'on ne peut pas savoir (disque absent,
liste incomplète, relevé vieux, fichiers sans identifiant) est rendu à part, comme « incertain » : jamais compté comme une absence.

Chemins vus par les conteneurs : montages_compose() (lecture de compose.yaml,
variables ${…} prises dans .env, seulement celles qui valent un chemin absolu).

Usage en ligne (lecture seule) : disques.py --valider [FICHIER] | --chercher IDENTIFIANT-OU-CHEMIN [FICHIER] | --copies tmdb:N|tvdb:N
"""
import json, math, os, re, sys, time

RACINE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
FICHIER = os.environ.get("MEDIA_DISQUES", os.path.join(RACINE, "config", "disques.json"))
COPIES = os.environ.get("MEDIA_DISQUES_COPIES", os.path.join(RACINE, "config", "disques-copies.json"))
BOX_INVENTAIRE = os.environ.get("MEDIA_DISQUES_BOX", "/var/lib/media-disques-box/inventaire.json")   # écrit par la box (hors dépôt)
VERSION = 1
ROLES = ("bibliotheque-perso", "pool", "box", "sauvegarde", "a-classer")
ETATS = ("present", "absent", "quarantaine")
LIEUX = ("station", "box")
STATUTS_BOX = ("connu", "nouveau", "refuse", "question")
PREFIXES = ("uuid", "partuuid", "serie", "by-id")
ARBORESCENCE = {"bibliotheque-perso": ["Films", "Séries"], "box": ["Films", "Séries"], "pool": [], "sauvegarde": [], "a-classer": []}
ARBORESCENCE_POOL = ["movies", "tv"]   # dossiers du pool (et donc de chacune de ses branches)
DOSSIERS_SERIES = ("séries", "series", "tv", "séries tv", "series tv", "tv shows")   # racines dont les titres sont des séries (tvdb)
VIDEO = (".mkv", ".mp4", ".m4v", ".avi", ".ts", ".m2ts", ".mts", ".iso", ".webm", ".mov", ".wmv", ".mpg", ".mpeg")
# dcp-20270102 : un DCP (copie de cinéma) est un DOSSIER qui compte pour UN titre : ASSETMAP(.xml) + PKL/CPL + .mxf. Ses .mxf ne sont pas des vidéos
# (pas dans VIDEO), ne sont jamais comptés un par un, ni proposés au renommage ou à la suppression. Rangé à part : <disque>/DCP/<Titre (Année)>/.
DCP_MARQUES = ("assetmap", "assetmap.xml")
DOSSIER_DCP = "DCP"
RELEVE_BOX_MAX_S = 24 * 3600        # relevé de la box plus vieux : affichage seulement
# registre-sante-20261231 : santé d'un disque, contrat convenu le 30/12/2026 avec l'add-on de la box (mes.disques). Champs FACULTATIFS :
# « sante » (SANTES), « sante_mesure_le » (secondes Unix ou null), « sante_raisons » (liste fermée RAISONS_SANTE). « sain » ne se dit
# que d'une vraie mesure SMART ; sans mesure, mesure de plus de 7 jours ou disque absent, la santé lue est « inconnu » (sante_lue).
SANTES = ("inconnu", "sain", "a-surveiller", "en-danger")
RAISONS_SANTE = ("realloc", "pending", "dead", "lost", "path", "spin", "cable", "hot", "failing")
SANTE_MAX_S = 7 * 24 * 3600
_JOUR = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TITRE = re.compile(r"^(tmdb:\d+|tvdb:\d+(:S\d{1,4}E\d{1,4})?|empreinte:[0-9a-f]{16,128})$")
_NOM_ATTRIBUE = re.compile(r"^[A-Z0-9-]{1,11}$")


class Refus(ValueError):
    """Fichier refusé en entier (registre invalide, inventaire de la box d'une version inconnue ou incomplet)."""


def vide():
    return {"version": VERSION, "genere_le": None, "disques": [], "pools": []}


def lire(fichier=None, strict=False):
    """-> registre. Fichier absent : registre vide. Illisible ou invalide : registre vide aussi, sauf strict=True (Refus) : un script
    branché sur le registre doit alors garder son comportement d'avant plutôt que de s'arrêter."""
    f = fichier or FICHIER
    try:
        with open(f, encoding="utf-8") as h:
            r = json.load(h)
    except FileNotFoundError:
        return vide()
    except (OSError, ValueError) as e:
        if strict:
            raise Refus("registre illisible (%s)" % type(e).__name__)
        return vide()
    erreurs = valider(r)
    if erreurs:
        if strict:
            raise Refus("registre invalide : " + " ; ".join(erreurs[:5]))
        return vide()
    return r


def _est_chemin(v):
    return isinstance(v, str) and v.startswith("/") and "\n" not in v


def _seuils_ok(s):
    return isinstance(s, dict) and all(isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0
                                       for k, v in s.items())


def _conteneurs_ok(c):
    return isinstance(c, list) and all(isinstance(x, dict) and _est_chemin(x.get("conteneur")) and _est_chemin(x.get("station")) for x in c)


def _sante_erreurs(d):
    e = []
    if "sante" in d and d["sante"] not in SANTES:
        e.append("« sante » %r inconnue (%s)" % (d["sante"], ", ".join(SANTES)))
    m = d.get("sante_mesure_le")
    if m is not None and (isinstance(m, bool) or not isinstance(m, (int, float)) or not math.isfinite(m) or m < 0):
        e.append("« sante_mesure_le » doit être des secondes Unix ou null")
    r = d.get("sante_raisons", [])
    if not isinstance(r, list) or not all(isinstance(x, str) and x in RAISONS_SANTE for x in r) or len(set(r)) != len(r):
        e.append("« sante_raisons » doit être une liste sans doublon de : " + ", ".join(RAISONS_SANTE))
    if d.get("sante") == "sain" and m is None:
        e.append("« sain » sans « sante_mesure_le » : jamais sans vraie mesure")
    return e


def sante_lue(disque, maintenant=None):
    """(santé, raisons) à afficher : « inconnu » si le disque n'est pas présent, sans mesure, mesure de plus de 7 jours (ou dans le futur),
    ou valeur invalide. Ne mesure rien."""
    maintenant = time.time() if maintenant is None else maintenant
    v, m = disque.get("sante", "inconnu"), disque.get("sante_mesure_le")
    if disque.get("etat") != "present" or v not in SANTES or v == "inconnu" or _sante_erreurs(disque):
        return "inconnu", []
    if m is None or m > maintenant + 300 or maintenant - m > SANTE_MAX_S:
        return "inconnu", []
    return v, list(disque.get("sante_raisons", []))


def valider(r):
    """-> liste d'erreurs (vide = registre valide). Ne lit que la structure : rien n'est comparé à la machine."""
    e = []
    if not isinstance(r, dict):
        return ["le registre n'est pas un objet JSON"]
    if r.get("version") != VERSION:
        e.append("version inconnue (%r, attendu %d)" % (r.get("version"), VERSION))
    disques, pools = r.get("disques"), r.get("pools", [])
    if not isinstance(disques, list) or not isinstance(pools, list):
        return e + ["« disques » et « pools » doivent être des listes"]
    vus, alias, cles, attribues = {}, {}, {}, {}
    for i, d in enumerate(disques):
        ou = "disque %d" % (i + 1)
        if not isinstance(d, dict):
            e.append(ou + " : pas un objet")
            continue
        ident = d.get("id")
        if not isinstance(ident, str) or ident.split(":", 1)[0] not in PREFIXES or not ident.partition(":")[2]:
            e.append(ou + " : « id » absent ou sans préfixe (uuid:, partuuid:, serie:, by-id:)")
            continue
        ou = "disque " + masquer(ident)
        if ident in vus:
            e.append(ou + " : identifiant en double")
        vus[ident] = d
        ids = d.get("identifiants", {})
        if not isinstance(ids, dict):
            e.append(ou + " : « identifiants » doit être un objet")
            ids = {}
        for c in cles_identite(dict(d, identifiants=ids)):
            if c in cles and cles[c] != ident and c.startswith(("uuid:", "partuuid:")):
                e.append(ou + " : même %s qu'un autre disque" % c.split(":")[0])
            cles.setdefault(c, ident)
        if d.get("role") not in ROLES:
            e.append(ou + " : rôle %r inconnu (%s)" % (d.get("role"), ", ".join(ROLES)))
        if d.get("etat") not in ETATS:
            e.append(ou + " : état %r inconnu (%s)" % (d.get("etat"), ", ".join(ETATS)))
        if d.get("lieu") not in LIEUX:
            e.append(ou + " : lieu %r inconnu (%s)" % (d.get("lieu"), ", ".join(LIEUX)))
        if d.get("montage") is not None and not _est_chemin(d.get("montage")):
            e.append(ou + " : « montage » doit être un chemin absolu ou null")
        if d.get("nom") is not None and not isinstance(d.get("nom"), str):
            e.append(ou + " : « nom » doit être un texte ou null")
        na = d.get("nom_attribue")
        if na is not None:
            if not (isinstance(na, str) and _NOM_ATTRIBUE.match(na)):
                e.append(ou + " : « nom_attribue » invalide (majuscules, chiffres et tiret, 11 caractères au plus)")
            elif na in attribues:
                e.append(ou + " : nom attribué « %s » déjà donné à un autre disque (jamais réattribué)" % na)
            else:
                attribues[na] = ident
        if not _conteneurs_ok(d.get("conteneurs", [])):
            e.append(ou + " : « conteneurs » doit être une liste de {conteneur, station}")
        if not _seuils_ok(d.get("seuils", {})):
            e.append(ou + " : « seuils » doit être un objet de nombres positifs")
        a = d.get("arborescence", [])
        if not isinstance(a, list) or not all(isinstance(x, str) and x and "/" not in x and x not in (".", "..") for x in a):
            e.append(ou + " : « arborescence » doit être une liste de noms de dossiers")
        if not (isinstance(d.get("arrivee"), str) and _JOUR.match(d["arrivee"])):
            e.append(ou + " : « arrivee » doit être une date AAAA-MM-JJ")
        if d.get("role") == "pool" and not _est_chemin(d.get("pool")):
            e.append(ou + " : une branche (rôle pool) doit nommer son pool (« pool » : point de montage)")
        if d.get("alias") is not None:
            if not (isinstance(d["alias"], str) and re.match(r"^[a-z][a-z0-9-]{0,30}$", d["alias"])):
                e.append(ou + " : alias invalide")
            elif d["alias"] in alias:
                e.append(ou + " : alias « %s » en double" % d["alias"])
            else:
                alias[d["alias"]] = ident
        e += [ou + " : " + x for x in _sante_erreurs(d)]
        b = d.get("box")
        if b is not None and not (isinstance(b, dict) and b.get("statut") in STATUTS_BOX):
            e.append(ou + " : « box.statut » inconnu (%s)" % ", ".join(STATUTS_BOX))
    for na in r.get("noms_retires", []) if isinstance(r.get("noms_retires", []), list) else []:
        if na in attribues:
            e.append("nom attribué « %s » : retiré, il ne peut pas resservir" % na)
    points = set()
    for i, p in enumerate(pools):
        ou = "pool %d" % (i + 1)
        if not isinstance(p, dict) or not _est_chemin(p.get("montage")):
            e.append(ou + " : « montage » absent")
            continue
        ou = "pool " + p["montage"]
        if p["montage"] in points:
            e.append(ou + " : en double")
        points.add(p["montage"])
        br = p.get("branches")
        if not isinstance(br, list) or not all(isinstance(x, str) for x in br):
            e.append(ou + " : « branches » doit être une liste d'identifiants")
        else:
            for x in br:
                if x not in vus:
                    e.append(ou + " : branche %s absente des disques" % masquer(x))
                elif vus[x].get("role") != "pool" or vus[x].get("pool") != p["montage"]:
                    e.append(ou + " : la branche %s n'a pas le rôle pool de ce pool" % masquer(x))
        if not _seuils_ok(p.get("seuils", {})) or not _conteneurs_ok(p.get("conteneurs", [])):
            e.append(ou + " : seuils ou conteneurs invalides")
        if p.get("alias") is not None:
            if p["alias"] in alias:
                e.append(ou + " : alias « %s » en double" % p["alias"])
            alias[p["alias"]] = p["montage"]
    for d in disques:
        if isinstance(d, dict) and d.get("role") == "pool" and _est_chemin(d.get("pool")) and d["pool"] not in points:
            e.append("disque %s : pool %s absent de « pools »" % (masquer(d.get("id")), d["pool"]))
    return e


# ------------------------------------------------------------------------------------------------ identité
def masquer(ident):
    """Identifiant montrable dans un journal ou un compte rendu : préfixe et quatre derniers caractères."""
    if not ident:
        return "(sans identifiant)"
    p, _, v = str(ident).partition(":")
    if not v:
        p, v = "", p
    return (p + ":" if p else "") + "…" + v[-4:]


def normaliser(ident):
    """Texte donné par un humain ou un script -> clés d'identité à chercher : « uuid:X », « /dev/disk/by-id/ata-… », « ata-… », numéro
    de série nu, UUID nu. Les UUID se comparent sans casse."""
    s = str(ident or "").strip()
    if not s:
        return []
    for d, p in (("/dev/disk/by-id/", "by-id:"), ("/dev/disk/by-uuid/", "uuid:"), ("/dev/disk/by-partuuid/", "partuuid:")):
        if s.startswith(d):
            s = p + s[len(d):]
    s = re.sub(r"^(UUID|PARTUUID)=", lambda m: m.group(1).lower() + ":", s)
    p, sep, v = s.partition(":")
    if sep and p in PREFIXES:
        return [p + ":" + (v.lower() if p in ("uuid", "partuuid") else v)]
    return ["uuid:" + s.lower(), "partuuid:" + s.lower(), "serie:" + s, "by-id:" + s, "wwn:" + s.lower()]


def cles_identite(d):
    """Toutes les clés d'identité d'une entrée du registre (ou d'un volume relevé) : son id et ses identifiants."""
    out = set()
    ident = d.get("id")
    if ident:
        out.update(normaliser(ident))
    ids = d.get("identifiants") or {}
    for k in ("uuid", "partuuid"):
        if ids.get(k):
            out.add(k + ":" + str(ids[k]).lower())
    part = ids.get("partition")
    if ids.get("serie"):
        out.add("serie:%s:%s" % (ids["serie"], part if part is not None else 0))
    if ids.get("wwn"):
        out.add("wwn:%s:%s" % (str(ids["wwn"]).lower(), part if part is not None else 0))
    for n in ids.get("by_id") or []:
        out.add("by-id:" + n)
    return out


def par_identifiant(registre, ident):
    """-> l'entrée du disque, ou None. Accepte l'id, un UUID, un PARTUUID, un nom de /dev/disk/by-id (avec ou sans le dossier), un numéro
    de série (seul s'il ne désigne qu'un volume : un disque à deux partitions n'est pas deviné). Jamais le nom du volume."""
    cherche = set(normaliser(ident))
    if not cherche or not registre:
        return None
    trouves = []
    for d in registre.get("disques", []):
        cles = cles_identite(d)
        nus = {":".join(c.split(":")[:2]) for c in cles if c.startswith(("serie:", "wwn:"))}
        if cherche & (cles | nus):
            trouves.append(d)
    return trouves[0] if len(trouves) == 1 else None


def par_nom(registre, nom):
    """-> LISTE des disques qui portent ce nom, vu ou attribué (zéro, un ou plusieurs) : le nom n'identifie pas un disque."""
    return [d for d in registre.get("disques", []) if nom in (d.get("nom"), d.get("nom_attribue"))]


def par_alias(registre, alias):
    """-> ("disque", entrée) | ("pool", entrée) | (None, None) : pont pour les scripts qui disent encore « trident » ou « pool »."""
    for d in registre.get("disques", []):
        if d.get("alias") == alias:
            return "disque", d
    for p in registre.get("pools", []):
        if p.get("alias") == alias:
            return "pool", p
    return None, None


def par_role(registre, role, etat=None, lieu=None):
    return [d for d in registre.get("disques", []) if d.get("role") == role and (etat is None or d.get("etat") == etat)
            and (lieu is None or d.get("lieu") == lieu)]


def pool_de(registre, montage):
    return next((p for p in registre.get("pools", []) if p.get("montage") == montage), None)


def branches(registre, pool):
    return [d for d in registre.get("disques", []) if d.get("id") in (pool.get("branches") or [])]


def _sous(chemin, racine):
    racine = racine.rstrip("/") or "/"
    return chemin == racine or chemin.startswith(racine + "/") or racine == "/"


def par_chemin(registre, chemin, lieu="station", service=None):
    """Chemin (vu de la station, ou d'un conteneur) -> {"disque": entrée|None, "pool": entrée|None, "relatif": chemin sous le montage,
    "station": le même chemin vu de la station, "vu": "station"|"conteneur"} ou None. Le montage le plus précis gagne. Un chemin sous
    un pool rend le pool (disque None : le fichier peut être sur n'importe quelle branche) ; un chemin sous une branche rend le disque
    ET son pool. Rien n'est lu sur le disque. Un même chemin de conteneur peut désigner deux endroits selon le service (ex.
    /data/trident/films) : `service` (nom compose) ne garde que les chemins de ce service, quand le registre les connaît."""
    def du_service(c):
        return service is None or not c.get("services") or service in c["services"]
    p = os.path.normpath(str(chemin or ""))
    if not p.startswith("/"):
        return None
    candidats = []          # (longueur, ordre, vu, disque, pool, racine, la même racine vue de la station)
    for d in registre.get("disques", []):
        if d.get("lieu", "station") != lieu:
            continue
        pool = pool_de(registre, d["pool"]) if d.get("pool") else None
        if d.get("montage"):
            candidats.append((len(d["montage"]), 0, "station", d, pool, d["montage"], d["montage"]))
        for c in d.get("conteneurs") or []:
            if du_service(c):
                candidats.append((len(c["conteneur"]), 1, "conteneur", d, pool, c["conteneur"], c["station"]))
    if lieu == "station":
        for q in registre.get("pools", []):
            candidats.append((len(q["montage"]), 0, "station", None, q, q["montage"], q["montage"]))
            for c in q.get("conteneurs") or []:
                if du_service(c):
                    candidats.append((len(c["conteneur"]), 1, "conteneur", None, q, c["conteneur"], c["station"]))
    for _, _, vu, d, pool, racine, station in sorted(candidats, key=lambda x: (-x[0], x[1])):
        if _sous(p, racine):
            hote = (station.rstrip("/") + p[len(racine.rstrip("/")):]) or "/"
            base = (d or pool).get("montage") or station
            rel = hote[len(base.rstrip("/")):].lstrip("/") if _sous(hote, base) else ""
            return {"disque": d, "pool": pool, "relatif": rel, "vu": vu, "station": hote}
    return None


def seuils(registre, disque):
    """Seuils d'un disque : les siens ; pour une branche, ceux de son pool (la place libre se juge sur le pool entier)."""
    if disque.get("seuils"):
        return dict(disque["seuils"])
    p = pool_de(registre, disque.get("pool")) if disque.get("pool") else None
    return dict((p or {}).get("seuils") or {})


# ------------------------------------------------------------------------------------------------ noms attribués
def ecart_nom(disque):
    """Contrôle « nom attendu ≠ nom vu » : None si tout va bien (pas de nom attribué, disque absent, ou même nom), sinon la phrase de
    l'écart. Un disque absent garde son dernier nom vu : rien n'est signalé tant qu'il n'est pas revenu."""
    attendu, vu = disque.get("nom_attribue"), disque.get("nom")
    if not attendu or disque.get("etat") == "absent" or attendu == vu:
        return None
    return "nom attendu « %s », nom vu « %s »" % (attendu, vu if vu else "(sans nom)")


def scan_autorise(registre, disque):
    """(oui, raison) : peut-on lire la liste des fichiers de ce disque ? Non si un disque connu revient sous un autre nom que son nom
    attribué, ou si un autre disque PRÉSENT au même endroit porte le même nom (les chemins /var/media/<nom> ne désignent alors plus un
    disque précis). Dans ces cas rien n'est scanné : la box pose une question qui propose de remettre le bon nom."""
    e = ecart_nom(disque)
    if e:
        return False, e
    if disque.get("etat") == "present" and disque.get("nom"):
        memes = [d for d in registre.get("disques", []) if d is not disque and d.get("etat") == "present"
                 and d.get("lieu") == disque.get("lieu") and d.get("nom") == disque.get("nom")]
        if memes:
            return False, "deux disques présents portent le nom « %s »" % disque["nom"]
    return True, ""


def prochain_nom(registre, prefixe="BOX-"):
    """Prochain nom à attribuer (BOX-01, BOX-02…) : un de plus que le plus grand déjà donné, disques absents et noms retirés
    (« noms_retires ») compris : un nom n'est jamais réattribué. Ne fait que proposer : l'attribution est une décision côté box."""
    pris = [d.get("nom_attribue") for d in registre.get("disques", [])] + list(registre.get("noms_retires") or [])
    n = max([int(m.group(1)) for m in (re.match(r"^%s(\d+)$" % re.escape(prefixe), x or "") for x in pris) if m] or [0]) + 1
    return "%s%02d" % (prefixe, n)


def peut_recevoir(registre, disque, maintenant=None):
    """(oui, raison) : ce disque peut-il recevoir une copie ? Jamais en quarantaine ni absent ni « à classer », ni quand son nom n'est pas
    celui attendu. Sur la box : seulement le statut « connu », en écriture, d'après un relevé de moins de 24 h."""
    if disque.get("etat") != "present":
        return False, "disque %s" % disque.get("etat")
    if disque.get("role") == "a-classer":
        return False, "disque pas encore classé"
    if sante_lue(disque, maintenant)[0] == "en-danger":
        return False, "disque en danger (santé mesurée)"
    ok, raison = scan_autorise(registre, disque)
    if not ok:
        return False, raison
    if disque.get("lieu") == "box":
        b = disque.get("box") or {}
        if b.get("statut") != "connu":
            return False, "statut « %s » sur la box" % b.get("statut")
        if not b.get("ecriture"):
            return False, "en lecture seule sur la box"
        if maintenant is not None and (not b.get("releve") or maintenant - b["releve"] > RELEVE_BOX_MAX_S):
            return False, "relevé de la box de plus de 24 h"
    return True, ""


# ------------------------------------------------------------------------------------------------ inventaire de la box
_BOX_HAUT = ("version", "releve", "box", "lecture_en_cours", "disques")
_BOX_DISQUE = ("id", "nom", "montage", "present", "systeme", "ecriture", "taille", "libre", "statut", "vu_le", "fichiers", "fichiers_complets")


def lire_box(fichier):
    """Inventaire écrit par la session de la box (format fixé par elle, pris TEL QUEL) -> dict validé. Refus (exception) : fichier
    illisible, version inconnue, champ manquant, type inattendu, id sans préfixe uuid: / partuuid:, deux disques de même id."""
    try:
        with open(fichier, encoding="utf-8") as h:
            inv = json.load(h)
    except (OSError, ValueError) as e:
        raise Refus("inventaire de la box illisible (%s)" % type(e).__name__)
    return valider_box(inv)


def valider_box(inv):
    if not isinstance(inv, dict):
        raise Refus("inventaire de la box : pas un objet JSON")
    if inv.get("version") != 1 or isinstance(inv.get("version"), bool):
        raise Refus("inventaire de la box : version inconnue (%r)" % (inv.get("version"),))
    manque = [c for c in _BOX_HAUT if c not in inv]
    if manque:
        raise Refus("inventaire de la box : champ manquant (%s)" % ", ".join(manque))
    if not isinstance(inv["releve"], (int, float)) or isinstance(inv["releve"], bool) or not isinstance(inv["disques"], list) \
            or not isinstance(inv["lecture_en_cours"], bool) or not isinstance(inv["box"], str):
        raise Refus("inventaire de la box : type inattendu (releve, box, lecture_en_cours ou disques)")
    vus = set()
    for i, d in enumerate(inv["disques"]):
        ou = "inventaire de la box, disque %d" % (i + 1)
        if not isinstance(d, dict):
            raise Refus(ou + " : pas un objet")
        manque = [c for c in _BOX_DISQUE if c not in d]
        if manque:
            raise Refus(ou + " : champ manquant (%s)" % ", ".join(manque))
        if d["id"] is not None:
            if not isinstance(d["id"], str) or not re.match(r"^(uuid|partuuid):\S+$", d["id"]):
                raise Refus(ou + " : « id » doit commencer par uuid: ou partuuid: (ou valoir null)")
            if d["id"].lower() in vus:
                raise Refus(ou + " : identifiant en double")
            vus.add(d["id"].lower())
        if not isinstance(d["present"], bool) or not isinstance(d["fichiers_complets"], bool) or not isinstance(d["ecriture"], bool):
            raise Refus(ou + " : present, ecriture et fichiers_complets doivent être vrai ou faux")
        if d["statut"] not in STATUTS_BOX:
            raise Refus(ou + " : statut %r inconnu" % (d["statut"],))
        if not isinstance(d["fichiers"], list) or not all(
                isinstance(f, dict) and isinstance(f.get("chemin"), str) and f["chemin"] and not f["chemin"].startswith("/")
                and ".." not in f["chemin"].split("/") and isinstance(f.get("taille"), int) and "modifie" in f for f in d["fichiers"]):
            raise Refus(ou + " : « fichiers » doit lister {chemin relatif au volume, taille, modifie}")
        if d["nom"] is not None and not isinstance(d["nom"], str):
            raise Refus(ou + " : « nom » doit être un texte ou null")
        if d["present"] and not _est_chemin(d["montage"]):
            raise Refus(ou + " : présent sans point de montage")
        for c in ("taille", "libre"):
            if d[c] is not None and (not isinstance(d[c], int) or isinstance(d[c], bool) or d[c] < 0):
                raise Refus(ou + " : « %s » doit être un nombre d'octets ou null" % c)
    return inv


def box_perime(inv, maintenant):
    """Relevé de plus de 24 h (ou daté du futur de plus d'une heure) : affichage seulement, rien n'en est déduit."""
    return maintenant - inv["releve"] > RELEVE_BOX_MAX_S or inv["releve"] - maintenant > 3600


def box_a_fichier(disque_box, chemin):
    """Le disque de la box (entrée de l'inventaire) porte-t-il ce fichier (chemin relatif au volume) ? True, False, ou None quand on ne
    peut PAS le savoir : disque absent (un disque absent n'est jamais un disque vide) ou liste incomplète (aucune absence déduite)."""
    if not disque_box.get("present"):
        return None
    if any(f["chemin"] == chemin for f in disque_box.get("fichiers") or []):
        return True
    return False if disque_box.get("fichiers_complets") else None


# ------------------------------------------------------------------------------------------------ copies d'un titre
def lire_copies(fichier=None):
    """-> liste des copies connues (index config/disques-copies.json). Absent, illisible ou d'une autre version : liste vide, donc
    suppression_sure() refuse tout : sans index, aucune copie n'est « connue ailleurs »."""
    try:
        with open(fichier or COPIES, encoding="utf-8") as h:
            brut = json.load(h)
    except (OSError, ValueError):
        return []
    if not isinstance(brut, dict) or brut.get("version") != 1 or not isinstance(brut.get("copies"), list):
        return []
    return [c for c in brut["copies"] if isinstance(c, dict) and isinstance(c.get("titre"), str) and _TITRE.match(c["titre"])
            and isinstance(c.get("disque"), str) and isinstance(c.get("chemin"), str)]


def copies_de(titre, copies, registre=None, sures=False):
    """Copies connues d'un titre (« tmdb:603 », « tvdb:81189:S02E05 », « empreinte:… ») -> [(copie, disque du registre ou None)].
    sures=True : seulement celles d'un disque du registre à l'état « present » (ni absent, ni en quarantaine, ni inconnu du registre)."""
    out = []
    for c in copies:
        if c["titre"] != titre:
            continue
        d = par_identifiant(registre, c["disque"]) if registre else None
        if sures and not (d and d.get("etat") == "present"):
            continue
        out.append((c, d))
    return out


def suppression_sure(titre, disque_id, registre, copies, taille_octets=None):
    """(oui, raison). Peut-on supprimer la copie de `titre` portée par le disque `disque_id` sans perdre la SEULE copie connue ?
    Oui seulement s'il reste une copie sur un AUTRE disque du registre, à l'état « present », et de la même taille quand les deux
    tailles sont connues (un fichier tronqué n'est pas une copie). Dans le doute, non : titre sans identifiant, index vide, autre copie
    sur un disque absent ou en quarantaine. À appeler par « supprimer après lecture » (box) et « rendre la place » (station)."""
    if not titre or not _TITRE.match(str(titre)):
        return False, "titre sans identifiant (tmdb:, tvdb: ou empreinte:)"
    ici = par_identifiant(registre, disque_id)
    if ici is None:
        return False, "disque inconnu du registre"
    toutes = copies_de(titre, copies, registre)
    ailleurs = [(c, d) for c, d in toutes if d is None or d.get("id") != ici.get("id")]
    if not ailleurs:
        return False, "seule copie connue"
    if taille_octets is None:
        taille_octets = next((c.get("taille_octets") for c, d in toutes if d is ici and c.get("taille_octets")), None)
    raisons = []
    for c, d in ailleurs:
        if c.get("sure") is False:
            raisons.append("autre copie non vérifiable (%s)" % (c.get("raison") or "source incertaine"))
        elif d is None:
            raisons.append("autre copie sur un disque inconnu du registre")
        elif d.get("etat") != "present":
            raisons.append("autre copie sur un disque %s" % d.get("etat"))
        elif taille_octets and c.get("taille_octets") and c["taille_octets"] != taille_octets:
            raisons.append("autre copie d'une autre taille")
        else:
            return True, "autre copie sur %s" % (d.get("nom_attribue") or d.get("nom") or masquer(d.get("id")))
    return False, raisons[0]


# ------------------------------------------------------------------------------------------------ titres dans les chemins
_ID_TMDB = re.compile(r"[{\[]tmdb(?:id)?-(\d+)[}\]]", re.I)
_ID_TVDB = re.compile(r"[{\[]tvdb(?:id)?-(\d+)[}\]]", re.I)
_EPISODE = re.compile(r"(?<![A-Za-z0-9])S(\d{1,4})E(\d{1,4})", re.I)


def normaliser_titre(titre):
    """« tmdb:603 », « TVDB:81189 », « tvdb:81189:s2e5 », (« tmdb », 603) -> forme du registre (« tvdb:81189:S02E05 ») ou None."""
    if isinstance(titre, (tuple, list)) and len(titre) == 2:
        titre = "%s:%s" % titre
    t = str(titre or "").strip()
    m = re.match(r"^(tmdb|tvdb):(\d+)(?::S(\d{1,4})E(\d{1,4}))?$", t, re.I)
    if m:
        base = "%s:%s" % (m.group(1).lower(), int(m.group(2)))
        if m.group(3) is not None:
            if m.group(1).lower() != "tvdb":
                return None
            return "%s:S%02dE%02d" % (base, int(m.group(3)), int(m.group(4)))
        return base
    return t.lower() if _TITRE.match(t.lower()) else None


def titres_du_chemin(chemin):
    """Chemin RELATIF à un volume -> titres qu'il porte : « tmdb:N » pour un film (identifiant {tmdb-N} ou [tmdbid-N] dans le chemin),
    « tvdb:N:SxxEyy » pour un épisode (dossier de série {tvdb-N} et SxxEyy dans le nom du fichier). Sous une racine de séries, un
    identifiant tmdb est ignoré (tmdb n'a pas le même numéro pour un film et une série). Sans identifiant : ensemble vide."""
    parts = [x for x in str(chemin or "").split("/") if x]
    if not parts:
        return set()
    serie = parts[0].casefold() in DOSSIERS_SERIES
    out = set()
    if serie:
        e = _EPISODE.search(parts[-1])
        for i in set(_ID_TVDB.findall(chemin)):
            out.add("tvdb:%d:S%02dE%02d" % (int(i), int(e.group(1)), int(e.group(2))) if e else "tvdb:%d" % int(i))
    else:
        out.update("tmdb:%d" % int(i) for i in _ID_TMDB.findall(chemin))
    return out


def est_dcp_noms(noms):
    """dcp-20270102 : d'après les seuls NOMS d'un dossier (sans rien ouvrir) : un ASSETMAP et au moins un autre .xml (PKL, CPL) -> DCP."""
    bas = {os.path.basename(str(n)).lower() for n in noms}
    return bool(bas & set(DCP_MARQUES)) and any(n.endswith(".xml") and n not in DCP_MARQUES and not n.startswith("volindex") for n in bas)


def dossiers_dcp(chemins):
    """dcp-20270102 : chemins relatifs de fichiers -> ensemble des dossiers qui sont des DCP (d'après les noms)."""
    par = {}
    for c in chemins:
        par.setdefault(os.path.dirname(c), []).append(c)
    return {d for d, fs in par.items() if est_dcp_noms(fs)}


def dans_dcp(chemin, dcps):
    """dcp-20270102 : -> le dossier DCP qui contient ce chemin relatif, ou None."""
    d = os.path.dirname(chemin)
    while d:
        if d in dcps:
            return d
        d = os.path.dirname(d)
    return None


def _titre_couvre(demande, titre):
    """« tvdb:81189 » (la série) couvre chacun de ses épisodes ; sinon l'égalité."""
    return titre == demande or (demande.startswith("tvdb:") and demande.count(":") == 1 and titre.startswith(demande + ":"))


def _titres_box(disque_box):
    """Niveau titres[] FACULTATIF de l'inventaire de la box (format pas encore fixé : accepté sans être exigé). Entrées reconnues :
    {"titre": "tmdb:603"} ou {"tmdb": 603} ou {"tvdb": 81189, "saison": 2, "episode": 5}, avec « chemin » ou « chemins » facultatifs.
    Une entrée illisible est ignorée (jamais un refus de tout l'inventaire)."""
    out = []
    for t in disque_box.get("titres") or [] if isinstance(disque_box.get("titres"), list) else []:
        if not isinstance(t, dict):
            continue
        n = None
        if isinstance(t.get("titre"), str):
            n = normaliser_titre(t["titre"])
        elif isinstance(t.get("tmdb"), int) and not isinstance(t.get("tmdb"), bool):
            n = "tmdb:%d" % t["tmdb"]
        elif isinstance(t.get("tvdb"), int) and not isinstance(t.get("tvdb"), bool):
            n = "tvdb:%d" % t["tvdb"]
            if isinstance(t.get("saison"), int) and isinstance(t.get("episode"), int):
                n += ":S%02dE%02d" % (t["saison"], t["episode"])
        if not n:
            continue
        chemins = t.get("chemins") if isinstance(t.get("chemins"), list) else [t.get("chemin")]
        out.append((n, [c for c in chemins if isinstance(c, str) and c and not c.startswith("/")] or [None]))
    return out


# ------------------------------------------------------------------------------------------------ copies connues
def _copies_station(demande, d, registre, copies, incertains):
    """Dossiers d'un disque de la station présent : seuls les dossiers dont le nom porte l'identifiant demandé sont ouverts (lecture
    seule, os.scandir). Un lien (vers le débrideur) ou un fichier vide n'est pas une copie."""
    pool = pool_de(registre, d.get("pool")) if d.get("pool") else None
    arbo = d.get("arborescence") or (pool or {}).get("arborescence") or ARBORESCENCE.get(d.get("role"), [])
    serie_demandee = demande.startswith("tvdb:")
    for haut in arbo:
        if (haut.casefold() in DOSSIERS_SERIES) != serie_demandee:
            continue
        racine = os.path.join(d["montage"], haut)
        try:
            entrees = [e for e in os.scandir(racine) if e.is_dir(follow_symlinks=False)]
        except OSError as e:
            if not isinstance(e, FileNotFoundError):
                incertains.append({"disque": d.get("id"), "nom": d.get("nom"), "lieu": "station",
                                   "raison": "dossier %s illisible (%s)" % (haut, type(e).__name__)})
            continue
        for e in entrees:
            if not any(_titre_couvre(demande, t) or _titre_couvre(t, demande) for t in titres_du_chemin(haut + "/" + e.name + "/x")):
                continue
            for base, dossiers, fichiers in os.walk(e.path):
                dossiers[:] = [x for x in dossiers if not os.path.islink(os.path.join(base, x))][:200]
                if est_dcp_noms(fichiers):                  # dcp-20270102 : le dossier entier est UNE copie, ses .mxf ne sont pas lus un par un
                    dossiers[:] = []
                    rel = os.path.relpath(base, d["montage"])
                    taille = sum(os.lstat(os.path.join(base, f)).st_size for f in fichiers if os.path.isfile(os.path.join(base, f)))
                    for t in titres_du_chemin(rel + "/x") or {demande}:
                        if _titre_couvre(demande, t):
                            copies.append({"titre": t, "disque": d["id"], "chemin": rel, "taille_octets": taille, "source": "station",
                                           "lieu": "station", "nom": d.get("nom"), "sure": True, "dcp": True})
                    continue
                for f in fichiers:
                    if not f.lower().endswith(VIDEO):
                        continue
                    plein = os.path.join(base, f)
                    try:
                        st = os.lstat(plein)
                    except OSError:
                        continue
                    if not os.path.isfile(plein) or os.path.islink(plein) or st.st_size == 0:
                        continue
                    rel = os.path.relpath(plein, d["montage"])
                    for t in titres_du_chemin(rel) or {demande}:
                        if _titre_couvre(demande, t):
                            copies.append({"titre": t, "disque": d["id"], "chemin": rel, "taille_octets": st.st_size, "source": "station",
                                           "lieu": "station", "nom": d.get("nom"), "sure": True})


def _copies_box(demande, inv, registre, copies, incertains, maintenant):
    vieux = box_perime(inv, maintenant)
    for b in inv["disques"]:
        ou = {"disque": b["id"], "nom": b["nom"], "lieu": "box"}
        if not b["present"]:
            incertains.append(dict(ou, raison="disque de la box absent : son contenu est inconnu (jamais un disque vide)"))
            continue
        raison = None
        if b["id"] is None:
            raison = "disque de la box sans identifiant (lecture seule)"
        elif vieux:
            raison = "relevé de la box de plus de 24 h"
        elif inv["lecture_en_cours"]:
            raison = "lecture de la box en cours"
        trouves, sans_id = {}, 0
        dcps = dossiers_dcp(f["chemin"] for f in b["fichiers"])        # dcp-20270102 : un DCP = une seule entrée (le dossier, taille totale)
        tailles_dcp = {}
        for f in b["fichiers"]:
            x = dans_dcp(f["chemin"], dcps)
            if x is not None:
                tailles_dcp[x] = (tailles_dcp.get(x) or 0) + (f.get("taille") or 0)
        for x, taille in tailles_dcp.items():
            for t in titres_du_chemin(x + "/x"):
                if _titre_couvre(demande, t):
                    trouves[(t, x)] = taille
        for f in b["fichiers"]:
            if dans_dcp(f["chemin"], dcps) is not None:
                continue
            ts = titres_du_chemin(f["chemin"])
            if not ts and f["chemin"].lower().endswith(VIDEO):
                sans_id += 1
            for t in ts:
                if _titre_couvre(demande, t):
                    trouves[(t, f["chemin"])] = f.get("taille")
        for t, chemins in _titres_box(b):
            if _titre_couvre(demande, t):
                for c in chemins:
                    trouves.setdefault((t, c), None)
        for (t, c), taille in sorted(trouves.items(), key=lambda x: (x[0][0], x[0][1] or "")):
            copies.append({"titre": t, "disque": b["id"], "chemin": c, "taille_octets": taille or None, "source": "box", "lieu": "box",
                           "nom": b["nom"], "sure": raison is None, "raison": raison})
        if not b["fichiers_complets"]:
            incertains.append(dict(ou, raison="liste des fichiers incomplète : aucune absence n'en est déduite"))
        elif sans_id:
            incertains.append(dict(ou, raison="%d fichier(s) vidéo sans identifiant tmdb/tvdb dans le chemin" % sans_id))
        if raison and not trouves:
            incertains.append(dict(ou, raison=raison))


def copies_connues(titre, registre=None, inventaires_box=None, index=None, station=True, maintenant=None, details=False):
    """Sur quels disques le titre (« tmdb:603 », « tvdb:81189 », « tvdb:81189:S02E05 ») existe-t-il, d'après les inventaires disponibles ?
    -> liste de copies {titre, disque (id ou None), chemin (relatif au volume), taille_octets, source (index|station|box), lieu, nom,
    sure, raison} ; avec details=True : (copies, incertains), les incertains étant les disques dont on ne PEUT PAS dire s'ils ont le titre.
      registre         défaut : lire() ;
      inventaires_box  liste d'inventaires de la box déjà validés (valider_box) ; défaut : BOX_INVENTAIRE s'il existe (refusé = incertain) ;
      index            liste de lire_copies() ; défaut : COPIES ;
      station          lire les dossiers des disques de la station présents (lecture seule) ; une copie d'un disque absent ou en
                       quarantaine n'est jamais vue ici : le disque est rendu « incertain ».
    Une copie « sure » False (relevé de la box vieux, disque sans identifiant, lecture en cours) est montrée mais ne compte pas pour
    suppression_sure(). Rien n'est écrit, rien n'est appelé sur le réseau."""
    demande = normaliser_titre(titre)
    if not demande:
        raise ValueError("titre attendu : tmdb:N, tvdb:N ou tvdb:N:SxxEyy")
    registre = registre if registre is not None else lire()
    maintenant = time.time() if maintenant is None else maintenant
    copies, incertains = [], []
    for c in (lire_copies() if index is None else index):
        if _titre_couvre(demande, c["titre"]):
            copies.append(dict(c, source="index", sure=c.get("sure", True)))
    if station:
        for d in registre.get("disques", []):
            if d.get("lieu") != "station" or d.get("role") in ("a-classer",):
                continue
            if d.get("etat") != "present" or not d.get("montage") or d.get("monte") is False:
                incertains.append({"disque": d.get("id"), "nom": d.get("nom"), "lieu": "station",
                                   "raison": "disque %s : son contenu n'est pas lu" % (d.get("etat") if d.get("etat") != "present"
                                                                                        else "non monté")})
                continue
            _copies_station(demande, d, registre, copies, incertains)
    if inventaires_box is None:
        inventaires_box = []
        if os.path.exists(BOX_INVENTAIRE):
            try:
                inventaires_box = [lire_box(BOX_INVENTAIRE)]
            except Refus as e:
                incertains.append({"disque": None, "nom": None, "lieu": "box", "raison": str(e)})
    for inv in inventaires_box:
        _copies_box(demande, inv, registre, copies, incertains, maintenant)
    vus, uniques = set(), []
    for c in copies:
        k = (c["titre"], c["disque"], c["chemin"])
        if k not in vus:
            vus.add(k)
            uniques.append(c)
    return (uniques, incertains) if details else uniques


# ------------------------------------------------------------------------------------------------ chemins vus par les conteneurs
def _remplacer_variables(texte, valeurs):
    """${VAR}, ${VAR:-défaut}, $VAR -> valeur ; None si une variable reste inconnue (le montage est alors ignoré, jamais deviné)."""
    manque = []

    def r(m):
        nom, defaut = m.group(1) or m.group(3), m.group(2)
        v = valeurs.get(nom)
        if v in (None, "") and defaut is not None:
            return defaut
        if v in (None, ""):
            manque.append(nom)
            return ""
        return v
    out = re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::?-([^}]*))?\}|\$([A-Za-z_][A-Za-z0-9_]*)", r, texte)
    return None if manque else out


def _variables_chemins(fichiers_env, noms):
    """Lit dans les fichiers .env SEULEMENT les clés demandées, et seulement si leur valeur est un chemin absolu (aucun secret)."""
    out = {}
    for f in fichiers_env:
        try:
            with open(f, encoding="utf-8") as h:
                for l in h:
                    m = re.match(r"""^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*["']?([^"'#\s]*)""", l)
                    if m and m.group(1) in noms and m.group(1) not in out and m.group(2).startswith("/"):
                        out[m.group(1)] = m.group(2)
        except OSError:
            pass
    return out


def montages_compose(compose=None, fichiers_env=None):
    """-> [{"service", "station", "conteneur", "lecture_seule"}] : montages « bind » de compose.yaml dont la source est un chemin absolu
    (après remplacement des variables). Rien n'est lancé (pas de docker compose).
    pose-20261231 : lib_commun.montages_compose (chemins-conteneur-hote-20261229) rend [(conteneur, station)] sans service ni lecture seule,
    filtré sur SERVICES_CHEMINS : ce n'est pas le même contrat, il n'est donc plus repris ici (la lecture propre ci-dessous fait foi)."""
    compose = compose or os.path.join(RACINE, "compose.yaml")
    try:
        import yaml
        with open(compose, encoding="utf-8") as h:
            c = yaml.safe_load(h) or {}
    except Exception:
        return []
    brut = []
    for nom, svc in (c.get("services") or {}).items():
        for v in (svc or {}).get("volumes") or []:
            if isinstance(v, str):
                morceaux = v.split(":")
                if len(morceaux) < 2:
                    continue
                brut.append((nom, morceaux[0], morceaux[1], len(morceaux) > 2 and "ro" in morceaux[2].split(",")))
            elif isinstance(v, dict) and v.get("type", "bind") == "bind" and v.get("source") and v.get("target"):
                brut.append((nom, str(v["source"]), str(v["target"]), bool(v.get("read_only"))))
    noms = set()
    for _, src, cible, _ in brut:
        noms.update(m.group(1) or m.group(2) for m in re.finditer(r"\$\{([A-Za-z_][A-Za-z0-9_]*)|\$([A-Za-z_][A-Za-z0-9_]*)", src + cible))
    if fichiers_env is None:
        fichiers_env = [os.path.join(os.path.dirname(os.path.abspath(compose)), ".env")]
    valeurs = _variables_chemins(fichiers_env, noms)
    out = []
    for nom, src, cible, ro in brut:
        s, t = _remplacer_variables(src, valeurs), _remplacer_variables(cible, valeurs)
        if s and t and s.startswith("/") and t.startswith("/"):
            out.append({"service": nom, "station": os.path.normpath(s), "conteneur": os.path.normpath(t), "lecture_seule": ro})
    return out


def conteneurs_pour(montage, montages, autres=()):
    """Chemins vus par les conteneurs pour un volume monté en `montage` : un montage compose dont la source est sous ce volume (ou le
    contient). Une source qui appartient à un montage plus précis de `autres` (un autre volume) n'est pas comptée ici.
    -> [{"conteneur", "station", "services"}], trié."""
    if not montage:
        return []
    m = montage.rstrip("/") or "/"
    plus_precis = [a.rstrip("/") for a in autres if a and a.rstrip("/") != m and _sous(a.rstrip("/"), m)]
    paires = {}
    for x in montages:
        src, cible = x["station"], x["conteneur"]
        if _sous(src, m):
            if any(_sous(src, a) for a in plus_precis):
                continue
            k = (cible, src)
        elif _sous(m, src) and src != "/":
            k = (os.path.normpath(cible + m[len(src.rstrip("/")):]), m)
        else:
            continue
        paires.setdefault(k, set()).add(x["service"])
    return [{"conteneur": c, "station": s, "services": sorted(v)} for (c, s), v in sorted(paires.items())]


# ------------------------------------------------------------------------------------------------ ligne de commande (lecture seule)
def _principal(a):
    if len(a) >= 1 and a[0] == "--valider":
        f = a[1] if len(a) > 1 else FICHIER
        try:
            with open(f, encoding="utf-8") as h:
                erreurs = valider(json.load(h))
        except (OSError, ValueError) as e:
            erreurs = ["illisible (%s)" % type(e).__name__]
        for x in erreurs:
            print("invalide :", x)
        print("registre %s : %s" % (f, "valide" if not erreurs else "%d erreur(s)" % len(erreurs)))
        return 1 if erreurs else 0
    if len(a) >= 2 and a[0] == "--chercher":
        r = lire(a[2] if len(a) > 2 else None)
        d = par_identifiant(r, a[1])
        t = par_chemin(r, a[1]) if d is None and a[1].startswith("/") else None
        if d is None and t:
            d = t["disque"] or t["pool"]
        if d is None:
            print("inconnu du registre")
            return 1
        print("%s  %s  %s  %s" % (masquer(d.get("id")) if d.get("id") else "pool", d.get("role", "pool"), d.get("montage"), d.get("etat", "")))
        return 0
    if len(a) == 2 and a[0] == "--copies":
        try:
            copies, incertains = copies_connues(a[1], details=True)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        for c in copies:
            print("copie   %-6s %-12s %-20s %s%s" % (c["lieu"], c.get("nom") or "-", masquer(c["disque"]) if c["disque"] else "(sans id)",
                                                   c["chemin"] or "-", "" if c.get("sure", True) else "  [non vérifiable : %s]" % c.get("raison")))
        for i in incertains:
            print("inconnu %-6s %-12s %-20s %s" % (i["lieu"], i.get("nom") or "-", masquer(i["disque"]) if i["disque"] else "-", i["raison"]))
        print("%d copie(s) connue(s), %d disque(s) incertain(s)" % (len(copies), len(incertains)))
        return 0 if copies else 1
    print(__doc__.strip().splitlines()[-1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_principal(sys.argv[1:]))
