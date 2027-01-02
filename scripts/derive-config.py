#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""derive-config.py (v102, controle-sante) : contrôle en LECTURE SEULE de la dérive de configuration de la pile média.

Trois comparaisons, aucune correction (rien n'est écrit, rien n'est relancé) :
  1. unités media-* de /etc/systemd/system et fichiers .conf de leurs dossiers .d, contre le dépôt (scripts/, sous-dossiers compris) ;
  2. conteneurs media-* en service (docker ps / docker inspect) contre compose.yaml : image, ports publiés, montages. Les variables
     d'environnement des conteneurs ne sont JAMAIS lues ni affichées ;
  3. fichiers suivis par git modifiés dans l'arbre de production (git status, sans rafraîchir l'index).
Chaque écart : constaté / attendu / connu. « Connu » = présent dans EXCEPTIONS avec un motif ; il ne fait pas passer la ligne du bilan à
l'orange. Ce qui ne peut pas être lu (docker absent, compose.yaml illisible, variable non résolue) est « non mesuré », jamais « conforme ».
Les unités posées à la main par un installateur hors kit (PROPRES_STATION de installation/serveur/kit.py) sont comparées comme les autres :
leur contenu doit rester celui du dépôt.

Usage : derive-config.py --simuler | --verifier | --json
  --verifier sort en code 1 s'il reste un écart non connu ou une mesure impossible. Aucune option n'écrit quoi que ce soit.
Variables (essais) : MEDIA_STACK_RACINE (arbre de production), DERIVE_DEPOT (dépôt de référence), DERIVE_ETC (dossier des unités)."""
import glob, hashlib, json, os, re, subprocess, sys

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
DEPOT = os.environ.get("DERIVE_DEPOT", os.path.dirname(ICI))
ETC = os.environ.get("DERIVE_ETC", "/etc/systemd/system")
EXT_UNITES = (".service", ".timer", ".path", ".socket", ".mount", ".slice")

# Écarts connus et motivés : (sujet, objet) -> motif. Sujets : unite, dropin, conteneur, fichier.
# Objet d'un conteneur : « nom » ou « nom : image|ports|montages ».
EXCEPTIONS = {
    ("fichier", "__pycache__"): "octets compilés Python : réécrits à chaque exécution d'un script, sans valeur de configuration",
}


def sh(*a, delai=30, env=None):
    try:
        r = subprocess.run(a, capture_output=True, text=True, timeout=delai, env=env)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError):
        return None, ""


def ecart(sujet, objet, constate, attendu, connu=None):
    return {"sujet": sujet, "objet": objet, "constate": constate, "attendu": attendu, "connu": connu}


def motif_connu(sujet, objet, exceptions=None):
    ex = EXCEPTIONS if exceptions is None else exceptions
    if (sujet, objet) in ex:
        return ex[(sujet, objet)]
    if sujet == "fichier" and "__pycache__" in objet.split("/"):
        return ex.get(("fichier", "__pycache__"))
    return None


def _empreinte(chemin):
    try:
        return hashlib.sha256(open(chemin, "rb").read()).hexdigest()
    except OSError:
        return None


# ------------------------------------------------------------------------------------------------ 1. unités
def unites_depot(depot):
    """-> {clé : [chemins]} ; clé « nom » (unité) ou « nom.d/fichier.conf » (drop-in). archives/ et tests/ exclus."""
    res = {}
    base = os.path.join(depot, "scripts")
    for r, dossiers, fichiers in os.walk(base):
        rel = os.path.relpath(r, base)
        if rel.split(os.sep)[0] in ("archives", "tests"):
            dossiers[:] = []
            continue
        for n in fichiers:
            if n.startswith("media") and n.endswith(EXT_UNITES):
                res.setdefault(n, []).append(os.path.join(r, n))
            elif n.endswith(".conf") and os.path.basename(r).startswith("media") and os.path.basename(r).endswith(".d"):
                res.setdefault(os.path.basename(r) + "/" + n, []).append(os.path.join(r, n))
    return res


def unites_posees(etc):
    """-> {clé : chemin} des unités media* (fichiers ordinaires, pas de lien) et de leurs drop-ins .conf ; None si le dossier est illisible."""
    res = {}
    try:
        noms = sorted(os.listdir(etc))
    except OSError:
        return None
    for n in noms:
        p = os.path.join(etc, n)
        if not n.startswith("media"):
            continue
        if n.endswith(EXT_UNITES) and os.path.isfile(p) and not os.path.islink(p):
            res[n] = p
        elif n.endswith(".d") and os.path.isdir(p):
            for c in sorted(glob.glob(os.path.join(p, "*.conf"))):
                if os.path.isfile(c) and not os.path.islink(c):
                    res[n + "/" + os.path.basename(c)] = c
    return res


def comparer_unites(posees, depot_unites, exceptions=None):
    ecarts = []
    for cle, chemin in sorted(posees.items()):
        sujet = "dropin" if "/" in cle else "unite"
        refs = depot_unites.get(cle)
        if not refs:
            ecarts.append(ecart(sujet, cle, "installée", "présente dans le dépôt (scripts/)", motif_connu(sujet, cle, exceptions)))
            continue
        h = _empreinte(chemin)
        if h is None or h not in {_empreinte(r) for r in refs}:
            ecarts.append(ecart(sujet, cle, "contenu installé %s" % (h[:10] if h else "illisible"),
                                "contenu du dépôt %s" % ", ".join(sorted({(_empreinte(r) or "?")[:10] for r in refs})), motif_connu(sujet, cle, exceptions)))
    return ecarts


# ------------------------------------------------------------------------------------------------ 2. conteneurs
def lire_env(chemin):
    """.env de la pile (variables NON secrètes). Valeurs jamais affichées. None si illisible."""
    res = {}
    try:
        for l in open(chemin, encoding="utf-8"):
            l = l.strip()
            if l and not l.startswith("#") and "=" in l:
                k, v = l.split("=", 1)
                res[k.strip()] = v.strip().strip("'\"")
    except OSError:
        return None
    return res


def interpoler(t, env):
    """${VAR}, ${VAR:-défaut}, ${VAR-défaut}. Variable inconnue sans défaut : laissée en place (donc non mesurable)."""
    def rempl(m):
        if env.get(m.group(1)):
            return env[m.group(1)]
        return m.group(3) if m.group(2) else m.group(0)
    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:(:?-)([^}]*))?\}", rempl, str(t))


def norme_port(ip, hote, cont, proto="tcp"):
    ip = "" if ip in ("0.0.0.0", "::", None) else ip
    return "%s:%s->%s/%s" % (ip, hote, cont, proto)


def _ports_attendus(ports, env, non_mesures, nom):
    res = set()
    for p in ports or []:
        if isinstance(p, dict):
            if p.get("published") is None:
                continue
            ip, hote, cont, proto = (interpoler(x, env) for x in (p.get("host_ip") or "", p["published"], p.get("target"), p.get("protocol", "tcp")))
        else:
            t, proto = interpoler(p, env), "tcp"
            if "/" in t:
                t, proto = t.rsplit("/", 1)
            m = t.split(":")
            if len(m) == 1:
                continue                      # port interne seul : non publié
            ip, hote, cont = ("", m[0], m[1]) if len(m) == 2 else (":".join(m[:-2]), m[-2], m[-1])
        if "${" in ip + hote + cont or "-" in hote + cont:
            non_mesures.append("%s : port %s:%s non résolu ou en plage" % (nom, hote, cont))
            continue
        res.add(norme_port(ip, hote, cont, proto))
    return res


def _montages_attendus(volumes, env, pile, non_mesures, nom):
    """-> (binds {(source, cible)}, nommés {cible})."""
    binds, nommes = set(), set()
    for v in volumes or []:
        if isinstance(v, dict):
            typ, src, cible = v.get("type", "bind"), v.get("source"), v.get("target")
        else:
            m = str(v).split(":")
            if len(m) < 2:
                continue
            src, cible = m[0], m[1]
            typ = "bind" if src.startswith(("/", ".", "$")) else "volume"
        if typ not in ("bind", "volume") or not cible:
            continue
        src, cible = interpoler(src or "", env), interpoler(cible, env)
        if "${" in src + cible:
            non_mesures.append("%s : montage %s non résolu" % (nom, cible))
            continue
        if typ == "bind":
            binds.add((os.path.normpath(src if os.path.isabs(src) else os.path.join(pile, src)), cible))
        else:
            nommes.add(cible)
    return binds, nommes


def attendus(compose, env, pile):
    """compose.yaml (dictionnaire) -> ({nom de conteneur : {...}}, non_mesures)."""
    res, non = {}, []
    for svc, d in ((compose or {}).get("services") or {}).items():
        nom = d.get("container_name") or "%s-%s-1" % ((compose or {}).get("name", "media"), svc)
        b, n = _montages_attendus(d.get("volumes"), env, pile, non, nom)
        image = interpoler(d.get("image", ""), env)
        if "${" in image:
            non.append("%s : image non résolue" % nom)
            image = None
        res[nom] = {"profil": bool(d.get("profiles")), "service": svc, "image": image, "ports": _ports_attendus(d.get("ports"), env, non, nom), "binds": b, "nommes": n,
                    "reseau_hote": d.get("network_mode") == "host"}
    return res, non


def constate_conteneur(j):
    """Un objet de `docker inspect` -> {image, ports, binds, volumes}. N'extrait QUE ces champs (Config.Env n'est jamais lu)."""
    ports = set()
    for cle, liens in ((j.get("HostConfig") or {}).get("PortBindings") or {}).items():
        cont, _, proto = cle.partition("/")
        for l in liens or []:
            ports.add(norme_port(l.get("HostIp"), l.get("HostPort"), cont, proto or "tcp"))
    binds, volumes = set(), set()
    for m in j.get("Mounts") or []:
        if m.get("Type") == "bind":
            binds.add((os.path.normpath(m.get("Source", "")), m.get("Destination", "")))
        elif m.get("Type") == "volume":
            volumes.add(m.get("Destination", ""))
    return {"image": (j.get("Config") or {}).get("Image"), "ports": ports, "binds": binds, "volumes": volumes}


def _pareil(a, b):
    return a == b or os.path.realpath(a) == os.path.realpath(b)


def comparer_conteneurs(att, reel, exceptions=None, arretes=()):
    """att : sortie d'attendus() ; reel : {nom : constate_conteneur()} des conteneurs media-* en service ; arretes : noms des conteneurs qui existent
    mais ne tournent pas. Un service à « profiles » n'est attendu que s'il tourne (on le compare alors comme les autres). Un arrêt voulu se déclare
    dans EXCEPTIONS (« conteneur », nom)."""
    ecarts = []
    for nom in sorted(set(att) | set(reel)):
        if nom not in reel:
            if att[nom]["profil"] and nom not in arretes:
                continue
            ecarts.append(ecart("conteneur", nom, "arrêté (le conteneur existe)" if nom in arretes else "absent (aucun conteneur)",
                                "en service (compose.yaml)", motif_connu("conteneur", nom, exceptions)))
            continue
        if nom not in att:
            ecarts.append(ecart("conteneur", nom, "en service", "déclaré dans compose.yaml", motif_connu("conteneur", nom, exceptions)))
            continue
        a, r = att[nom], reel[nom]
        if a["image"] and r["image"] != a["image"]:
            ecarts.append(ecart("conteneur", nom + " : image", r["image"] or "inconnue", a["image"], motif_connu("conteneur", nom + " : image", exceptions)))
        if not a["reseau_hote"] and a["ports"] != r["ports"]:
            ecarts.append(ecart("conteneur", nom + " : ports", ", ".join(sorted(r["ports"])) or "aucun", ", ".join(sorted(a["ports"])) or "aucun",
                                motif_connu("conteneur", nom + " : ports", exceptions)))
        manquants = sorted(d for s, d in a["binds"] if not any(_pareil(s, rs) and d == rd for rs, rd in r["binds"]))
        en_trop = sorted(rd for rs, rd in r["binds"] if not rd.startswith("/run/secrets/") and not any(_pareil(s, rs) and d == rd for s, d in a["binds"]))
        manquants += sorted(d for d in a["nommes"] if d not in r["volumes"])
        if manquants or en_trop:
            ecarts.append(ecart("conteneur", nom + " : montages", ("en plus : " + ", ".join(en_trop)) if en_trop else "conforme, sauf les manquants",
                                ("manquants : " + ", ".join(manquants)) if manquants else "aucun montage en plus",
                                motif_connu("conteneur", nom + " : montages", exceptions)))
    return ecarts


def lire_compose(pile):
    try:
        import yaml
    except ImportError:
        return None, ["PyYAML absent : compose.yaml non lu"]
    try:
        return yaml.safe_load(open(os.path.join(pile, "compose.yaml"), encoding="utf-8")), []
    except (OSError, ValueError, yaml.YAMLError):
        return None, ["compose.yaml illisible"]


def conteneurs_en_service(prefixe="media-"):
    """-> ({nom : constate} des conteneurs en service, {noms arrêtés}) ou (None, ()) si docker est injoignable. docker ps -a puis docker inspect."""
    code, out = sh("docker", "ps", "-a", "--format", "{{.Names}}\t{{.State}}")
    if code != 0:
        return None, set()
    etats = dict(l.split("\t", 1) for l in out.splitlines() if "\t" in l and l.startswith(prefixe))
    noms = [n for n, e in etats.items() if e == "running"]
    arretes = {n for n, e in etats.items() if e != "running"}
    if not noms:
        return {}, arretes
    code, out = sh("docker", "inspect", *noms, delai=60)
    try:
        return ({j["Name"].lstrip("/"): constate_conteneur(j) for j in json.loads(out)} if code == 0 else None), arretes
    except (ValueError, KeyError, TypeError):
        return None, set()


# ------------------------------------------------------------------------------------------------ 3. fichiers suivis modifiés
def fichiers_modifies(pile, exceptions=None):
    """git diff HEAD (compare le CONTENU : un simple changement de date, que git status signale tant que l'index n'est pas rafraîchi, n'est pas
    un écart), sans toucher à l'index (GIT_OPTIONAL_LOCKS=0), fichiers suivis seulement. None si illisible."""
    code, out = sh("git", "-C", pile, "diff", "--name-status", "--no-renames", "-z", "HEAD", delai=60, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    if code != 0:
        return None
    t = out.split("\0")
    return [ecart("fichier", t[i + 1], "modifié (%s)" % t[i], "identique à la dernière version enregistrée", motif_connu("fichier", t[i + 1], exceptions))
            for i in range(0, len(t) - 1, 2) if t[i]]


# ------------------------------------------------------------------------------------------------ ensemble
def controler(pile=None, depot=None, etc=None, exceptions=None, conteneurs=None, modifies=None, arretes=()):
    """-> {"ecarts", "non_mesures", "comptes"}. conteneurs / modifies : valeurs toutes prêtes (essais) ; None = lecture réelle."""
    pile, depot, etc = pile or PILE, depot or DEPOT, etc or ETC
    ecarts, non = [], []
    posees = unites_posees(etc)
    if posees is None:
        non.append("unités : %s illisible" % etc)
        posees = {}
    ecarts += comparer_unites(posees, unites_depot(depot), exceptions)
    compose, manque = lire_compose(pile)
    non += manque
    if conteneurs is not None:
        reel = conteneurs
    else:
        reel, arretes = conteneurs_en_service() if compose is not None else (None, ())
    if compose is not None:
        if reel is None:
            non.append("conteneurs : docker injoignable")
        else:
            env = lire_env(os.path.join(pile, ".env"))
            if env is None:
                non.append(".env illisible : variables de compose.yaml non résolues")
                env = {}
            att, n2 = attendus(compose, env, pile)
            non += n2
            ecarts += comparer_conteneurs(att, reel, exceptions, arretes)
    mod = modifies if modifies is not None else fichiers_modifies(pile, exceptions)
    if mod is None:
        non.append("fichiers suivis : git illisible dans %s" % pile)
    else:
        ecarts += mod
    return {"ecarts": ecarts, "non_mesures": non, "comptes": {"unites": len(posees), "conteneurs": len(reel) if reel is not None else None}}


def inconnus(r):
    return [e for e in r["ecarts"] if not e["connu"]]


def texte(r):
    inc = inconnus(r)
    out = ["Dérive de configuration : %d écart(s) dont %d connu(s), %d mesure(s) impossible(s)." % (len(r["ecarts"]), len(r["ecarts"]) - len(inc), len(r["non_mesures"]))]
    for e in r["ecarts"]:
        out.append("  [%s] %s\n      constaté : %s\n      attendu  : %s%s" % (e["sujet"], e["objet"], e["constate"], e["attendu"],
                                                                        "\n      connu    : " + e["connu"] if e["connu"] else ""))
    return "\n".join(out + ["  non mesuré : " + n for n in r["non_mesures"]])


def ligne_bilan(r, ligne, maintenant):
    """UNE ligne du bilan (ligne = bilan-sante.ligne). Vert seulement si tout a été mesuré et qu'aucun écart inconnu ne reste."""
    titre, inc = "Dérive de configuration", inconnus(r)
    court = lambda e: os.path.basename(e["objet"]) if e["sujet"] == "fichier" else e["objet"]      # propre() masque les suites longues sans espace
    det = ["%s : %s (attendu : %s)" % (court(e), e["constate"], e["attendu"]) for e in inc[:8]] + ["non mesuré : " + n for n in r["non_mesures"]]
    if len(inc) < len(r["ecarts"]):
        det.append("%d écart(s) connu(s) et motivé(s) : derive-config.py --simuler" % (len(r["ecarts"]) - len(inc)))
    if inc:
        return ligne("derive", titre, "orange", "%d écart(s) entre la station et le dépôt : %s%s." % (
            len(inc), ", ".join(court(e) for e in inc[:3]), " …" if len(inc) > 3 else ""), maintenant, det)
    if r["non_mesures"]:
        return ligne("derive", titre, "orange", "Contrôle incomplet : %s." % " ; ".join(r["non_mesures"][:2]), maintenant, det)
    return ligne("derive", titre, "vert", "Unités, conteneurs et fichiers suivis conformes au dépôt (%d écart(s) connu(s))." % len(r["ecarts"]), maintenant, det)


def main(a):
    if not ({"--simuler", "--verifier", "--json"} & set(a)):
        print("mode attendu : --simuler | --verifier | --json (lecture seule)", file=sys.stderr)
        return 2
    r = controler()
    print(json.dumps(r, ensure_ascii=False, indent=1, default=sorted) if "--json" in a else texte(r))
    return 1 if "--verifier" in a and (inconnus(r) or r["non_mesures"]) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
