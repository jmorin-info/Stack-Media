#!/usr/bin/env python3
"""kit.py : outils de l'installateur de la pile média (appelé par installer.sh et mettre-a-jour.sh ; bibliothèque standard seulement).

  poser        <parametres.json> <source> <liste>   pose les fichiers de la source dans la pile, avec les substitutions de la maison
  fichiers     <parametres.json>                    .env, compose.maison.yaml (profil matériel), config/samba/config.yml
  images       <parametres.json>                    télécharge les images (registres de secours, limite de Docker Hub, attente annoncée)
  ntfy         <parametres.json>                    comptes ntfy (applications, téléphone) et jeton d'envoi
  deriver      <parametres.json>                    fichiers de secrets dérivés (*.env lus par les conteneurs)
  applications <parametres.json>                    réglages par API (Radarr, Sonarr, Prowlarr, Bazarr, Recyclarr, webhooks, ntfy)
  minuteries   <parametres.json>                    pose et active les unités systemd du jeu choisi
  verifier     <parametres.json> [--nuit]           auto-contrôle : OK / KO / À FAIRE ; code 0 si aucun KO

Règle : aucune valeur de secret n'est jamais affichée ni écrite dans un journal (seulement des noms de fichiers et de clés).
"""
import base64, hashlib, hmac, ipaddress, json, os, re, shutil, socket, ssl, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

P = {}
PILE = "/srv/media-stack"
SECRETS = PILE + "/secrets"

# ---------------------------------------------------------------------------------------------------------------- outils
def charger(chemin):
    global P, PILE, SECRETS
    P = json.load(open(chemin, encoding="utf-8"))
    PILE = P["pile"]; SECRETS = PILE + "/secrets"


def ok(m): print("   OK      " + m, flush=True)
def info(m): print("   " + m, flush=True)
def afaire(m): print("   À FAIRE " + m, flush=True)
def ko(m): print("   KO      " + m, flush=True)


def lire_env(nom):
    d = {}
    try:
        for l in open(nom if nom.startswith("/") else os.path.join(SECRETS, nom), encoding="utf-8"):
            l = l.strip()
            if l and not l.startswith("#") and "=" in l:
                k, v = l.split("=", 1); d.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except OSError:
        pass
    return d


def ecrire_secret(nom, lignes, proprietaire=None):
    """Écrit secrets/<nom> en 600 si le contenu change ; renvoie True si modifié. Jamais d'affichage des valeurs."""
    chemin = os.path.join(SECRETS, nom)
    texte = "".join(l + "\n" for l in lignes)
    try:
        if open(chemin, encoding="utf-8").read() == texte:
            return False
    except OSError:
        pass
    fd = os.open(chemin + ".nouveau", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(chemin + ".nouveau", 0o600)
    if proprietaire:
        os.chown(chemin + ".nouveau", *proprietaire)
    os.replace(chemin + ".nouveau", chemin)
    return True


def poser_cle(nom, cle, valeur):
    d = lire_env(nom)
    if d.get(cle) == valeur:
        return False
    lignes = [l.rstrip("\n") for l in open(os.path.join(SECRETS, nom), encoding="utf-8") if not l.startswith(cle + "=")]
    return ecrire_secret(nom, lignes + ["%s=%s" % (cle, valeur)])


def sh(*cmd, entree=None, cwd=None, verifier=True, delai=600):
    r = subprocess.run(list(cmd), input=entree, cwd=cwd, capture_output=True, text=True, timeout=delai)
    if verifier and r.returncode != 0:
        raise RuntimeError("%s : code %d : %s" % (" ".join(cmd[:4]), r.returncode, (r.stderr or r.stdout)[-400:]))
    return r


def dc(*args, verifier=True, delai=900):
    return sh("docker", "compose", "-p", "media", *args, cwd=PILE, verifier=verifier, delai=delai)


def services_actifs():
    return set(dc("config", "--services").stdout.split())


def http(url, methode="GET", corps=None, entetes=None, delai=60, forme=None, contexte=None):
    h = dict(entetes or {})
    donnees = None
    if forme is not None:
        donnees = urllib.parse.urlencode(forme, doseq=True).encode(); h["Content-Type"] = "application/x-www-form-urlencoded"
    elif corps is not None:
        donnees = json.dumps(corps).encode(); h["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=donnees, method=methode, headers=h)
    with urllib.request.urlopen(r, timeout=delai, context=contexte) as f:
        t = f.read()
        try:
            return f.status, (json.loads(t) if t else None)
        except ValueError:
            return f.status, t.decode("utf-8", "replace")


def attendre_http(url, entetes=None, delai=600, pas=5):
    fin = time.time() + delai
    while time.time() < fin:
        try:
            s, _ = http(url, entetes=entetes, delai=10)
            if s < 500:
                return True
        except Exception:
            pass
        time.sleep(pas)
    return False


def uid_gid():
    return int(P["media_uid"]), int(P["media_gid"])


# ---------------------------------------------------------------------------------------------------------------- poser
ESSAI_NET = "192.0.2."   # TEST-NET-1 (RFC 5737) : adresse « pas encore de box / de TV », jamais joignable


def substitutions():
    """Liste ordonnée (motif, remplacement) appliquée aux fichiers texte de la source publique.
    La copie publique remplace déjà les valeurs réelles de l'installation d'origine par 10.0.0.10 (serveur), .20/.21 (box),
    .30 (TV), 10.0.0.0/24 (réseau), station.exemple.ts.net (nom Tailscale)."""
    reseau = ipaddress.ip_network(P["reseau_local"])
    nom = P["nom_public"]
    box = P["box_ip"] or ESSAI_NET + "20"
    box2 = P["box_ip_secours"] or P["box_ip"] or ESSAI_NET + "21"
    tv = P["tv_ip"] or ESSAI_NET + "30"
    ip = r"(?<![\d.])%s(?![\d])"
    s = [
        (re.compile(r"https://station\.exemple\.ts\.net:8484"), "https://%s:8484" % nom),
        (re.compile(r"https?://station\.exemple\.ts\.net:(\d+)"), r"http://%s:\1" % nom),
        (re.compile(r"station\.exemple\.ts\.net"), nom),
        (re.compile(ip % r"10\.0\.0\.0/24"), str(reseau)),
        (re.compile(ip % r"10\.0\.0\.10"), P["serveur_ip"]),
        (re.compile(ip % r"10\.0\.0\.20"), box),
        (re.compile(ip % r"10\.0\.0\.21"), box2),
        (re.compile(ip % r"10\.0\.0\.30"), tv),
        (re.compile(ip % r"10\.0\.0\.255"), str(reseau.broadcast_address)),
        (re.compile(ip % r"10\.0\.0\.1"), P["passerelle"] or str(next(reseau.hosts()))),
        (re.compile(r"\benp4s0\b"), P["iface"]),
    ]
    if P["fuseau"] != "Europe/Paris":
        s.append((re.compile(r"Europe/Paris"), P["fuseau"]))
    prefixe = P["reseau_docker"].rsplit(".", 1)[0]
    if prefixe != "172.31.90":
        s.append((re.compile(r"(?<![\d.])172\.31\.90\.(?=\d)"), prefixe + "."))
    return s


CHEMINS_UNITES = re.compile(r"^((?:InaccessiblePaths|ReadWritePaths|ReadOnlyPaths|ExecPaths|NoExecPaths)=)(.*)$", re.M)
# Fichiers où les numéros 985 / 966 sont ceux de l'utilisateur media (substitués seulement si la maison a d'autres numéros)
FICHIERS_UID = {"scripts/diun-preparer.py", "scripts/restauration-essai-complet.sh", "config/trailers/build/Dockerfile",
                "scripts/home-cinema-releve.py"}   # kit-suite-20261224 : relevés home cinéma (fichiers de la page, propriétaire media)
# Listes propres à la bibliothèque d'origine (identifiants Sonarr de séries précises) : vidées chez une autre maison
LISTES_ORIGINE = {"scripts/bazarr-profil-audio.py": [r"^ST_INCRUSTES = \{.*?\}$", r"^ANIMES_VF = \{.*?\}$"]}


# Remplacements ciblés (fichier : [(motif, remplacement)]) ; le motif doit se trouver exactement une fois.
# (La liste des « pièces attendues » de la sauvegarde n'est plus réécrite ici : la pile lit plan/pieces-attendues.txt, écrit par cmd_fichiers.)
REMPLACEMENTS = {}

# Pièces que la sauvegarde de nuit et le test de restauration exigent dans l'archive, chez une maison installée par le kit
# (chemin dans l'archive, taille minimale en octets) : lues par scripts/sauvegarder-configs.sh --verifier et scripts/config-restauration-test.py
PIECES_MAISON = [("srv/media-stack/compose.yaml", 100), ("srv/media-stack/.env", 50), ("srv/media-stack/plan/maison/maison.env", 10),
                 ("srv/media-stack/secrets/apps.env", 50), ("srv/media-stack/config/demandes/data/etat.db", 4096),
                 ("etc/systemd/system/media.slice", 50), ("etc/systemd/system/media-stack.service", 50)]


def remplacer_une_passe(table, texte):
    """Applique la table [(motif, remplacement)] en UNE SEULE passe (audit H6, 23/12/2026) : un texte déjà remplacé n'est jamais
    relu par une autre règle. Avant, les règles s'enchaînaient : dans une maison en 10.0.0.x, l'adresse du serveur écrite par la
    1re règle (ex. 10.0.0.20) était reprise par la règle de la box (10.0.0.20 de la copie publique) et devenait l'adresse de la box.
    À une même position, la première règle de la table qui correspond l'emporte (les plus précises sont en tête)."""
    if not table:
        return texte
    tout = re.compile("|".join("(?P<r%d>%s)" % (i, m.pattern) for i, (m, _) in enumerate(table)))

    def un(m):
        i = next(k for k in range(len(table)) if m.group("r%d" % k) is not None)
        motif, rempl = table[i]
        mm = motif.match(texte, m.start())   # même règle, relue dans son contexte (lookbehind / lookahead), pour \1 éventuels
        return mm.expand(rempl) if mm and mm.end() == m.end() else m.group(0)
    return tout.sub(un, texte)


# ---------------------------------------------------------------- profils du foyer (kit-suite-20261224)
# La page « Mes demandes » crée son registre de profils (config/demandes/data/profils/profils.json) au premier démarrage, à partir de
# la liste SOCLE de config/demandes/app/foyer.py : ce sont les profils de la maison d'origine. Le kit la remplace, à la pose, par les
# prénoms choisis à l'installation (FOYER_ADULTES de maison.env) + « Enfants ». Le PREMIER adulte garde l'identifiant technique du
# profil principal de la copie publique (le filtre « catalogue entier » des routes, protégé contre la suppression) : seul son nom change.
COULEURS_FOYER = {"laiton": "#D4A54A", "prune": "#6E4A6B", "sauge": "#4F7A5A", "cuivre": "#9A5B3C", "ardoise": "#4A5A6E", "bleu": "#2B4A7A"}

FOYER_DEFAUT = "Parent"


def adultes_foyer():
    """Prénoms des adultes (FOYER_ADULTES), dans l'ordre ; défaut : un seul profil « Parent »."""
    noms = [n.strip() for n in (P.get("foyer_adultes") or "").split(",") if n.strip()]
    return noms or [FOYER_DEFAUT]


def slug_profil(nom, pris):
    """Même règle que foyer.slug() de la page : minuscules sans accents, tirets, 20 caractères, unique."""
    import unicodedata
    s = unicodedata.normalize("NFD", nom).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:20] or "profil"
    if not s[0].isalpha():
        s = "p-" + s
    base, n = s, 2
    while s in pris:
        s = "%s-%d" % (base, n); n += 1
    return s


def profils_foyer(id_principal):
    """[{id, nom, couleur, enfant}] : adultes de FOYER_ADULTES (le premier sous l'identifiant principal), puis « Enfants »."""
    teintes = [c for c in COULEURS_FOYER if c != "bleu"]
    out, pris = [], {id_principal, "enfants"}
    for i, nom in enumerate(adultes_foyer()):
        pid = id_principal if i == 0 else slug_profil(nom, pris)
        pris.add(pid)
        out.append({"id": pid, "nom": nom, "couleur": teintes[i % len(teintes)], "enfant": False})
    out.append({"id": "enfants", "nom": "Enfants", "couleur": "bleu", "enfant": True})
    return out


def _foyer_py(texte):
    m = re.search(r"^SOCLE = \[.*?\]\n(?=PROTEGES)", texte, re.M | re.S)
    if not m or len(re.findall(r"^SOCLE = \[", texte, re.M)) != 1:
        raise RuntimeError("adaptation de config/demandes/app/foyer.py : liste SOCLE introuvable : le dépôt a changé, mettre à jour kit.py")
    principal = re.search(r'"id": "([a-z][a-z0-9-]*)"', m.group(0)).group(1)
    lignes = ['{"id": "%s", "nom": %s, "couleur": "%s", "enfant": %s}' % (p["id"], json.dumps(p["nom"], ensure_ascii=False), p["couleur"], p["enfant"])
              for p in profils_foyer(principal)]
    socle = "SOCLE = [" + ",\n         ".join(lignes) + "]   # profils de CETTE maison (kit d'installation, FOYER_ADULTES)\n"
    return texte[:m.start()] + socle + texte[m.end():]


def _profils_js(texte):
    m = re.search(r"const DEF=\[.*?\];", texte, re.S)
    if not m or texte.count("const DEF=[") != 1:
        raise RuntimeError("adaptation de config/demandes/app/profils.js : liste DEF introuvable : le dépôt a changé, mettre à jour kit.py")
    principal = re.search(r'id:"([a-z][a-z0-9-]*)"', m.group(0)).group(1)
    js = ",".join('{id:"%s",nom:%s,teinte:"%s",couleur:"%s",enfant:%s,supprimable:%s}' % (
        p["id"], json.dumps(p["nom"], ensure_ascii=False), COULEURS_FOYER[p["couleur"]], p["couleur"], str(p["enfant"]).lower(),
        "false" if p["id"] == principal else "true") for p in profils_foyer(principal))
    return texte[:m.start()] + "const DEF=[" + js + "];" + texte[m.end():]


# Profil de décodage de la chaîne son (config/home-cinema/chaine-decodage.json) : celui du dépôt décrit le matériel de la maison
# d'origine. Le kit pose à sa place un modèle neutre (installation/serveur/modeles/), rempli avec CHAINE_LECTEUR / CHAINE_TV /
# CHAINE_BARRE de maison.env, ou l'exemple d'une barre connue. Fichier de la MAISON : posé une fois, jamais remplacé ensuite.
CHAINE = "config/home-cinema/chaine-decodage.json"
EXEMPLES_BARRE = {re.compile(r"q990c", re.I): "chaine-decodage.exemple-hw-q990c.json"}


def chaine_maison():
    """Texte JSON du profil de décodage de cette maison (modèle neutre ou exemple d'une barre connue, complété par maison.env)."""
    # modèles : à côté du kit lancé, sinon dans la copie de référence du dépôt (mettre-a-jour.sh lance la copie du kit, sans modeles/)
    modeles = next((d for d in (os.path.join(P.get("kit") or "", "modeles"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "modeles"),
                                os.path.join(P.get("etat", "/var/lib/media-kit"), "source", "installation", "serveur", "modeles"))
                    if os.path.isfile(os.path.join(d, "chaine-decodage.modele.json"))), None)
    if not modeles:
        raise RuntimeError("modèles du profil de décodage introuvables (installation/serveur/modeles/) : kit incomplet")
    barre = (P.get("chaine_barre") or "").strip()
    nom = next((f for motif, f in EXEMPLES_BARRE.items() if motif.search(barre)), "chaine-decodage.modele.json")
    d = json.load(open(os.path.join(modeles, nom), encoding="utf-8"))
    for cle in ("lecteur", "tv", "barre"):
        v = (P.get("chaine_" + cle) or "").strip()
        if v:
            d["chaine"][cle] = v
    d["maj"] = time.strftime("%Y-%m-%d")
    return json.dumps(d, ensure_ascii=False, indent=1) + "\n"


def completer_chaine(texte):
    """Profil déjà posé : ne remplit que les cases VIDES de « chaine » (lecteur, tv, barre) avec maison.env ; si le profil n'a encore
    aucune information (toutes les preuves « a-remplir ») et qu'une barre connue vient d'être déclarée, prend son exemple. Ce que la
    maison a écrit n'est jamais touché. Renvoie le nouveau texte, ou None si rien ne change (ou fichier illisible : laissé tel quel)."""
    try:
        d = json.loads(texte)
        ch = d["chaine"]
    except (ValueError, KeyError, TypeError):
        return None
    vierge = all(f.get("preuves") == ["a-remplir"] for f in (d.get("formats") or {}).values()) and not any(ch.get(k) for k in ("lecteur", "tv", "barre"))
    if vierge and any(m.search(P.get("chaine_barre") or "") for m in EXEMPLES_BARRE):
        return chaine_maison()
    change = False
    for cle in ("lecteur", "tv", "barre"):
        v = (P.get("chaine_" + cle) or "").strip()
        if v and not ch.get(cle):
            ch[cle] = v; change = True
    if not change:
        return None
    d["maj"] = time.strftime("%Y-%m-%d")
    return json.dumps(d, ensure_ascii=False, indent=1) + "\n"


# Réglages propres à une maison installée par le kit, appliqués à la pose (motif cherché exactement une fois)
def _bilan_profils(texte):
    for motif, rempl in ((r'^SAUVEGARDE = "[^"\n]*"', 'SAUVEGARDE = "%s/sauvegardes/bilan-profils"   # kit d\'installation' % P.get("etat", "/var/lib/media-kit")),
                         (r'^COMPTE_SCRIPTS = "[^"\n]*"', 'COMPTE_SCRIPTS = "media"   # kit d\'installation : compte ntfy des scripts (NTFY_USER)')):
        texte, n = re.subn(motif, rempl, texte, count=1, flags=re.M)
        if n != 1:
            raise RuntimeError("adaptation de scripts/bilan-profils.py : %s introuvable : le dépôt a changé, mettre à jour kit.py" % motif[:30])
    return texte


def _reattribuer(texte):
    texte, n = re.subn(r'(A\.add_argument\("--sauvegardes", default=)"[^"\n]*"', r'\1"%s/sauvegardes/profils"' % P.get("etat", "/var/lib/media-kit"), texte, count=1)
    if n != 1:
        raise RuntimeError("adaptation de scripts/profils-reattribuer.py : --sauvegardes introuvable : le dépôt a changé, mettre à jour kit.py")
    return texte


ADAPTATIONS_MAISON = {"config/demandes/app/foyer.py": _foyer_py, "config/demandes/app/profils.js": _profils_js,
                      "scripts/bilan-profils.py": _bilan_profils, "scripts/profils-reattribuer.py": _reattribuer}


def adapter(rel, texte):
    if rel.startswith("scripts/tests/"):
        return texte   # bancs d'essai : valeurs factices volontaires (non installés par le kit)
    if rel in ADAPTATIONS_MAISON:
        texte = ADAPTATIONS_MAISON[rel](texte)
    texte = remplacer_une_passe(substitutions(), texte)
    if rel.startswith("scripts/") and re.search(r"\.(service|timer|path|conf|slice)$", rel):
        # chemins propres à l'installation d'origine (station IA, dossiers datés) : « - » = ignoré s'il n'existe pas
        texte = CHEMINS_UNITES.sub(lambda m: m.group(1) + " ".join(x if x[:1] in "-+" else "-" + x for x in m.group(2).split()), texte)
    if rel in FICHIERS_UID and (P["media_uid"], P["media_gid"]) != (985, 966):
        texte = re.sub(r"\b985\b", str(P["media_uid"]), texte); texte = re.sub(r"\b966\b", str(P["media_gid"]), texte)
    for motif, rempl in REMPLACEMENTS.get(rel, []):
        texte, n = re.subn(motif, rempl, texte, flags=re.S)
        if n != 1:
            raise RuntimeError("adaptation de %s : motif introuvable (%s...) : le dépôt a changé, mettre à jour kit.py" % (rel, motif[:40]))
    for motif in LISTES_ORIGINE.get(rel, []):
        texte = re.sub(motif, lambda m: m.group(0).split("=")[0] + "= {}   # vidé par le kit (liste propre à l'installation d'origine)", texte, flags=re.M | re.S)
    return texte


# audits-20261227 (M12) : scripts de chantier propres à la maison d'origine (scripts/<nom>-AAAAMMJJ….py|sh, scripts/vague-….sh|py,
# scripts/qualite/<nom>-AAAAMMJJ…/) : NON posés chez un tiers, SAUF s'ils sont cités (nom du fichier, ou du dossier) par un fichier posé :
# unité, drop-in, script appelant, essai (ex. durcissement-20261224.sh, cité par les 50-durcissement-*.conf, reste posé). Les citations
# entre scripts de chantier comptent dès que le citant est lui-même gardé. publier-github.sh ne compte pas (il cite pour EXCLURE).
CHANTIER = re.compile(r"^scripts/(?:[^/]*-20\d{6}[^/]*\.(?:py|sh)|vague-[^/]*\.(?:py|sh)|qualite/([^/]*-20\d{6}[^/]*)/.+)$")
CITE_POUR_EXCLURE = {"scripts/publier-github.sh"}


def citant(rel):
    """Fichier dont une citation fait DÉPENDRE la pile d'un script : code, unités, réglages ; pas la documentation (*.md, plan/ hors kit de la box)."""
    if rel in CITE_POUR_EXCLURE or rel.startswith(("secrets/", ".git/")) or rel.endswith((".md", ".txt", ".jsonl", ".log", ".html")):
        return False
    return not rel.startswith("plan/") or rel.startswith("plan/am6b/kit/")


def chantier_a_ecarter(src, fichiers):
    """-> ensemble des chemins de chantier qu'aucun fichier posé ne cite (à ne pas poser)."""
    cand = {}
    for rel in fichiers:
        m = CHANTIER.match(rel)
        if m:
            cand[rel] = m.group(1) or os.path.basename(rel)
    if not cand:
        return set()
    textes = {}

    def texte(rel):
        if rel not in textes:
            try:
                b = open(os.path.join(src, rel), "rb").read(4 * 1024 * 1024)
                textes[rel] = "" if b"\0" in b[:8192] else b.decode("utf-8", "replace")
            except OSError:
                textes[rel] = ""
        return textes[rel]
    cles = set(cand.values())
    citees = set()
    for rel in fichiers:
        if rel in cand or not citant(rel) or not (cles - citees):
            continue
        t = texte(rel)
        citees |= {c for c in cles - citees if c in t}
    while True:          # un chantier gardé peut en citer un autre (design-tv-20261222.py -> design-tv-20261222.sh)
        nouvelles = {c for c in cles - citees for rel, k in cand.items() if k in citees and k != c and c in texte(rel)}
        if not nouvelles:
            break
        citees |= nouvelles
    return {rel for rel, k in cand.items() if k not in citees}


def cmd_poser(src, liste):
    etat = P["etat"]
    fichiers = [l.strip() for l in open(liste, encoding="utf-8") if l.strip()]
    anciens = set()
    if os.path.exists(etat + "/poses.txt"):
        anciens = {l.split(" ", 1)[0] for l in open(etat + "/poses.txt", encoding="utf-8")}
    journal, nb_adapte, nb_ecrit, ecrits = [], 0, 0, []
    ecartes = chantier_a_ecarter(src, fichiers)
    for rel in fichiers:
        if rel.startswith(("secrets/", ".git/")) or rel in (".env",) or rel in ecartes:
            continue
        a, b = os.path.join(src, rel), os.path.join(PILE, rel)
        if not os.path.isfile(a) or os.path.islink(a):
            continue
        brut = open(a, "rb").read()
        sortie, etiquette = brut, "copie"
        if rel == CHAINE:   # kit-suite-20261224 : fichier de la maison, posé une fois (modèle neutre), jamais remplacé ensuite
            if os.path.isfile(b):   # seulement complété : cases vides de « chaine » renseignées depuis dans maison.env
                t = completer_chaine(open(b, encoding="utf-8").read())
                if t is not None:
                    open(b + ".kit-nouveau", "w", encoding="utf-8").write(t); os.replace(b + ".kit-nouveau", b); nb_ecrit += 1; ecrits.append(rel)
                journal.append("%s maison" % rel); continue
            brut, etiquette = chaine_maison().encode("utf-8"), "modele"
            sortie = brut
        elif b"\0" not in brut[:8192]:
            try:
                t = brut.decode("utf-8")
                t2 = adapter(rel, t)
                if t2 != t:
                    sortie, etiquette = t2.encode("utf-8"), "substitue"; nb_adapte += 1
            except UnicodeDecodeError:
                pass
        os.makedirs(os.path.dirname(b), exist_ok=True)
        try:
            actuel = open(b, "rb").read()
        except OSError:
            actuel = None
        mode = os.stat(a).st_mode & 0o777
        if actuel != sortie:
            with open(b + ".kit-nouveau", "wb") as f:
                f.write(sortie)
            os.chmod(b + ".kit-nouveau", mode)
            os.replace(b + ".kit-nouveau", b); nb_ecrit += 1; ecrits.append(rel)
        elif os.stat(b).st_mode & 0o777 != mode:
            os.chmod(b, mode)
        journal.append("%s %s" % (rel, etiquette))
    retires = 0
    for rel in sorted(anciens - set(fichiers)):   # fichiers disparus de la source (mise à jour) : retirés de la pile
        b = os.path.join(PILE, rel)
        if os.path.isfile(b):
            os.remove(b); retires += 1
    open(etat + "/poses.txt", "w", encoding="utf-8").write("\n".join(journal) + "\n")
    ok("pile posée dans %s : %d fichiers (%d écrits, %d adaptés à la maison, %d retirés)" % (PILE, len(journal), nb_ecrit, nb_adapte, retires))
    if 0 < nb_ecrit <= 10:
        info("écrits : " + ", ".join(ecrits))
    if ecartes:
        info("%d script(s) de chantier propres à la maison d'origine non posés (cités par aucun fichier posé)" % len(ecartes))


# ---------------------------------------------------------------------------------------------------------------- fichiers
LIMITES_PI4 = {"radarr": "900m", "sonarr": "1100m", "decypharr": "1g", "bazarr": "512m", "prowlarr": "512m", "samba": "512m",
               "homepage": "256m", "recyclarr": "384m", "demandes": "256m"}
SERVICES_HORS_PI4 = ["byparr", "trailarr", "trailers", "mobile-flux", "ombi", "cleanuparr"]


def cmd_fichiers():
    mu, mg = uid_gid()
    env = ["# .env : généré par installation/serveur/kit.py (réglages de maison.env). Ne pas éditer : relancer installer.sh --appliquer.",
           "LAN_IP=" + P["serveur_ip"], "PUID=%d" % mu, "PGID=%d" % mg, "TZ=" + P["fuseau"],
           "DEBRID_MOUNT=%s/debrid" % P["media"], "LIBRARY_ROOT=%s/library" % P["media"], "MEDIA_CGROUP_PARENT=media.slice",
           "COMPOSE_FILE=compose.yaml:compose.maison.yaml", "COMPOSE_PROFILES=" + ("complet" if P["profil"] == "complet" else "")]
    open(PILE + "/.env", "w", encoding="utf-8").write("\n".join(env) + "\n")
    passerelle_docker = P["reseau_docker"].rsplit(".", 1)[0] + ".1"
    y = ["# compose.maison.yaml : réglages de CETTE maison, superposés à compose.yaml (généré par installation/serveur/kit.py ; ne pas éditer).",
         "# Profil matériel : %s" % P["profil"], "services:",
         "  ntfy:", "    environment:", '      NTFY_BASE_URL: "http://%s:2586"' % P["nom_public"],
         "  samba:", "    ports: !override", '      - "%s:%d:445"' % (P["serveur_ip"], P["samba_port"])]
    if P["profil"] == "pi4-4go":
        for s in SERVICES_HORS_PI4:
            y += ["  %s:" % s, "    profiles: [ complet ]   # écarté du profil pi4-4go (voir installation/PORTABILITE.md)"]
        for s, m in LIMITES_PI4.items():
            y += ["  %s:" % s, "    mem_limit: %s" % m]
    # images tirées d'un registre de secours (même empreinte, donc même contenu octet pour octet) : voir cmd_images
    y += surcharges_images()
    texte = "\n".join(y) + "\n"
    # fusion des entrées répétées d'un même service (YAML n'accepte pas deux fois la même clé)
    blocs, ordre = {}, []
    service = None
    for l in y[3:]:
        if re.match(r"^  [a-z-]+:$", l):
            service = l.strip()[:-1]
            if service not in blocs:
                blocs[service] = []; ordre.append(service)
        else:
            blocs[service].append(l)
    texte = "\n".join(y[:3] + sum((["  %s:" % s] + blocs[s] for s in ordre), [])) + "\n"
    open(PILE + "/compose.maison.yaml", "w", encoding="utf-8").write(texte)
    # « docker compose config » exige que chaque env_file existe : fichiers vides (600) en attendant l'étape « dérivés »
    for nom in re.findall(r"\./secrets/([\w.-]+\.env)", open(PILE + "/compose.yaml", encoding="utf-8").read()):
        chemin = os.path.join(SECRETS, nom)
        if not os.path.exists(chemin):
            os.close(os.open(chemin, os.O_WRONLY | os.O_CREAT, 0o600))
    # Samba (le modèle public contient des marques <...>) : compte kodi, réseau de la maison, mot de passe du secret
    modele = open(PILE + "/config/samba/config.yml.exemple", encoding="utf-8").read()
    mdp = open(SECRETS + "/samba_kodi_password", encoding="utf-8").read().strip()
    conf = (modele.replace("<uid du compte>", str(mu)).replace("<gid de l'utilisateur media>", str(mg))
            .replace("<mot de passe, identique au fichier secrets/samba_kodi_password>", '"%s"' % mdp)
            .replace("<réseau local>/24", P["reseau_local"]).replace("<passerelle du pont br-media>", passerelle_docker))
    if "<" in re.sub(r"#.*", "", conf):
        raise SystemExit("modèle Samba : une marque <...> n'a pas été remplacée")
    chemin = PILE + "/config/samba/config.yml"
    fd = os.open(chemin + ".n", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(conf)
    os.chown(chemin + ".n", mu, mg); os.replace(chemin + ".n", chemin)
    for d in ("lib", "cache"):
        if os.path.isdir(PILE + "/config/samba/" + d):
            sh("chown", "-R", "root:root", PILE + "/config/samba/" + d)
    # liste des pièces attendues dans l'archive de sauvegarde (celle de la station d'origine ne vaut que pour elle)
    os.makedirs(PILE + "/plan", exist_ok=True)
    open(PILE + "/plan/pieces-attendues.txt", "w", encoding="utf-8").write(
        "# Pièces exigées dans l'archive de sauvegarde (installation/serveur/kit.py) : chemin [taille minimale en octets]\n"
        + "".join("%s %d\n" % x for x in PIECES_MAISON))
    ok(".env, compose.maison.yaml (profil %s), config/samba/config.yml (600), plan/pieces-attendues.txt écrits" % P["profil"])


# ---------------------------------------------------------------------------------------------------------------- images
# Docker Hub limite les téléchargements anonymes par adresse Internet (en-têtes ratelimit-limit / ratelimit-remaining).
# Pour l'épargner, une image de Docker Hub est d'abord cherchée chez son registre de secours OFFICIEL (publié par le même
# projet) à la MÊME empreinte sha256 : le contenu est alors identique octet pour octet, l'empreinte le garantit.
# Vérifié le 23/12/2026 pour chaque empreinte épinglée de compose.yaml (requête HEAD du manifeste, réponse 200).
SECOURS = {
    "recyclarr/recyclarr": ["ghcr.io/recyclarr/recyclarr"],
    "crazymax/samba": ["ghcr.io/crazy-max/samba"],
    "crazymax/diun": ["ghcr.io/crazy-max/diun"],
    "cy01/blackhole": ["ghcr.io/sirrobot01/decypharr"],                  # Decypharr : même projet, publié sous deux noms
    "library/python": ["public.ecr.aws/docker/library/python"],           # images officielles Docker, recopiées par Docker sur AWS
}
MIROIR_HUB = "mirror.gcr.io"   # copie de Docker Hub tenue par Google, interrogée par empreinte (dernier recours avant l'attente)
ATTENTE_HUB_MAX = int(os.environ.get("MEDIA_KIT_ATTENTE_HUB_MAX", "3600"))   # attente totale au plus (s) si Docker Hub refuse
ATTENTE_HUB_PAS = int(os.environ.get("MEDIA_KIT_ATTENTE_HUB_PAS", "300"))


def images_originales():
    """{service: image} lu dans compose.yaml de la pile (sans les surcharges de la maison)."""
    res, service, dans = {}, None, False
    for l in open(PILE + "/compose.yaml", encoding="utf-8"):
        l = l.rstrip("\n")
        if not l.strip() or l.lstrip().startswith("#"):
            continue
        if re.match(r"^services:\s*$", l):
            dans = True; continue
        if re.match(r"^\S", l):
            dans = False; continue
        if not dans:
            continue
        m = re.match(r"^  ([A-Za-z0-9_.-]+):\s*$", l)
        if m:
            service = m.group(1); continue
        m = re.match(r"^    image:\s*['\"]?([^'\"\s#]+)", l)
        if m and service:
            res[service] = m.group(1)
    return res


def decomposer(ref):
    """'python:3.13@sha256:x' -> ('docker.io', 'library/python', '3.13', 'sha256:x')"""
    nom, _, emp = ref.partition("@")
    tag = ""
    if ":" in nom.rsplit("/", 1)[-1]:
        nom, tag = nom.rsplit(":", 1)
    premier = nom.split("/", 1)[0]
    if "/" in nom and ("." in premier or ":" in premier or premier == "localhost"):
        reg, depot = nom.split("/", 1)
    else:
        reg, depot = "docker.io", nom if "/" in nom else "library/" + nom
    return reg, depot, tag, emp


def candidats(ref):
    """Références à essayer, dans l'ordre : secours officiel(s), Docker Hub, miroir de Docker Hub."""
    reg, depot, tag, emp = decomposer(ref)
    if reg != "docker.io" or not emp:
        return [ref]
    suite = (":" + tag if tag else "") + "@" + emp
    return [s + suite for s in SECOURS.get(depot, [])] + [ref] + ["%s/%s%s" % (MIROIR_HUB, depot, suite)]


def est_docker_hub(ref):
    return decomposer(ref)[0] == "docker.io"


def surcharges_images():
    """Lignes de compose.maison.yaml : « image: » du registre de secours pour chaque service dont l'image y a été prise."""
    sources, y = images_sources(), []
    if sources:
        for s, ref in sorted(images_originales().items()):
            if sources.get(ref) and sources[ref] != ref:
                y += ["  %s:" % s, "    image: %s   # même empreinte que %s (registre de secours)" % (sources[ref], ref.split("@")[0])]
    return y


def enregistrer_sources(sources):
    f = os.path.join(P["etat"], "images-sources.json")
    open(f + ".n", "w", encoding="utf-8").write(json.dumps(sources, indent=1, sort_keys=True)); os.replace(f + ".n", f)


def images_sources():
    try:
        return json.load(open(os.path.join(P.get("etat", "/var/lib/media-kit"), "images-sources.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def quota_hub():
    """(restant, limite, fenêtre en s) des tirages anonymes Docker Hub pour cette adresse, ou None. Requête HEAD : ne coûte aucun tirage."""
    try:
        q = urllib.parse.urlencode({"service": "registry.docker.io", "scope": "repository:ratelimitpreview/test:pull"})
        jeton = http("https://auth.docker.io/token?" + q, delai=15)[1]["token"]
        r = urllib.request.Request("https://registry-1.docker.io/v2/ratelimitpreview/test/manifests/latest", method="HEAD",
                                   headers={"Authorization": "Bearer " + jeton})
        with urllib.request.urlopen(r, timeout=15) as f:
            h = f.headers
    except Exception:
        return None
    def lire(nom):
        m = re.match(r"\s*(\d+)(?:;w=(\d+))?", h.get(nom, "") or "")
        return (int(m.group(1)), int(m.group(2) or 0)) if m else (None, 0)
    lim, fen = lire("ratelimit-limit"); res, _ = lire("ratelimit-remaining")
    return None if res is None else (res, lim, fen)


def classer_erreur(texte):
    t = texte.lower()
    if "toomanyrequests" in t or "429" in t or "rate limit" in t:
        return "limite"
    if "no space left" in t:
        return "disque"
    if "x509" in t and ("expired" in t or "not yet valid" in t):
        return "heure"
    if "no such host" in t or "server misbehaving" in t or "temporary failure in name resolution" in t:
        return "dns"
    if "manifest unknown" in t or "not found" in t or "denied" in t or "unauthorized" in t:
        return "absente"
    return "reseau"


def tirer(ref, delai=2700):
    """docker pull, avec un signe de vie chaque minute (un Pi peut mettre 10 min sur une image). Renvoie (ok, classe, message)."""
    t0 = time.time()
    p = subprocess.Popen(["ionice", "-c3", "docker", "pull", "-q", ref], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    prochain = 60
    while p.poll() is None:
        time.sleep(2)
        ecoule = time.time() - t0
        if ecoule >= prochain:
            info("   … toujours en cours (%d min) : c'est normal sur un Pi, ne pas couper" % (ecoule // 60)); prochain += 60
        if ecoule > delai:
            p.kill(); return False, "reseau", "délai dépassé (%d min)" % (delai // 60)
    err = p.stderr.read()
    return (True, "", "") if p.returncode == 0 else (False, classer_erreur(err), err.strip()[-300:])


MESSAGES_TIRAGE = {
    "disque": "le disque est plein. Libérer de la place (df -h /) ou utiliser un SSD plus grand, puis relancer la même commande.",
    "heure": "l'heure du serveur est fausse, les certificats des sites sont refusés. Vérifier : timedatectl (il faut « System clock synchronized: yes »). "
             "Si ce n'est pas le cas, attendre 2 minutes que l'heure se règle (le Pi n'a pas d'horloge), puis relancer.",
    "dns": "le serveur ne trouve pas le site des images (problème de nom, DNS). Vérifier que la box Internet est connectée, "
           "puis redémarrer le serveur (sudo reboot) et relancer la même commande.",
    "reseau": "la connexion Internet a coupé pendant le téléchargement. Relancer la même commande : ce qui est déjà téléchargé est gardé.",
    "absente": "l'image demandée n'existe plus sur les registres. Il faut une version plus récente du kit (prévenir la personne qui l'a fourni, avec le fichier de diagnostic.sh).",
}


def cmd_images():
    actifs = services_actifs()
    orig = images_originales()
    refs = sorted({orig[s] for s in actifs if s in orig and not orig[s].startswith("media-")})
    sources = images_sources()
    def present(r):
        return sh("docker", "image", "inspect", r, verifier=False, delai=60).returncode == 0
    # ordre : ce qui ne coûte rien à Docker Hub d'abord ; les images qui n'existent QUE sur Docker Hub en dernier
    refs.sort(key=lambda r: (est_docker_hub(r) and not SECOURS.get(decomposer(r)[1]), r))
    a_tirer = []
    for r in refs:
        deja = next((c for c in ([sources[r]] if r in sources else []) + candidats(r) if present(c)), None)
        if deja:
            sources[r] = deja
        else:
            a_tirer.append(r)
    if not a_tirer:
        ok("toutes les images sont déjà présentes (%d)" % len(refs))
    hub_seul = [r for r in a_tirer if est_docker_hub(r) and not SECOURS.get(decomposer(r)[1])]
    if a_tirer:
        q = quota_hub()
        info("%d image(s) à télécharger, dont %d seulement sur Docker Hub (les autres viennent de registres sans limite gênante)" % (len(a_tirer), len(hub_seul)))
        if q:
            info("Docker Hub : %d téléchargement(s) restant(s) sur %d pour cette adresse Internet%s" % (q[0], q[1], " (par période de %d h)" % (q[2] // 3600) if q[2] >= 3600 else ""))
    tires_hub, t0, n = [], time.time(), 0
    for r in a_tirer:
        n += 1
        reussi = None; classes = []
        info("téléchargement %d/%d : %s" % (n, len(a_tirer), r.split("@")[0]))
        attente_totale = 0
        while reussi is None:
            for c in candidats(r):
                if c == r and est_docker_hub(r):
                    q = quota_hub()
                    if q and q[0] == 0:
                        classes.append("limite"); continue   # inutile d'essayer : on passe au miroir
                for essai in (1, 2, 3):
                    bon, classe, msg = tirer(c)
                    if bon:
                        reussi = c; break
                    classes.append(classe)
                    if classe in ("disque", "heure"):
                        raise SystemExit("téléchargement de %s impossible : %s" % (r.split("@")[0], MESSAGES_TIRAGE[classe]))
                    if classe != "reseau":
                        break   # image absente de ce registre ou limite : registre suivant
                    if essai < 3:
                        info("   connexion instable, nouvel essai dans 30 s (%d/3)" % essai); time.sleep(30)
                if reussi:
                    break
            if reussi:
                break
            if "limite" in classes and attente_totale < ATTENTE_HUB_MAX:
                pas = min(ATTENTE_HUB_PAS, ATTENTE_HUB_MAX - attente_totale)
                q = quota_hub()
                info("")
                info("   PAUSE : Docker Hub (le site qui fournit ce programme) refuse pour l'instant de nouveaux téléchargements depuis")
                info("   cette adresse Internet (limite des comptes anonymes%s). Ce n'est PAS une panne de l'installation." % (", %d restant(s)" % q[0] if q else ""))
                info("   Nouvel essai automatique à %s (attente déjà faite : %d min, au plus %d min). Laisser l'écran ouvert ;"
                     % (time.strftime("%H:%M", time.localtime(time.time() + pas)), attente_totale // 60, ATTENTE_HUB_MAX // 60))
                info("   on peut aussi couper (Ctrl+C) et relancer plus tard la même commande : rien n'est perdu.")
                time.sleep(pas); attente_totale += pas; classes = []
                continue
            if "limite" in classes:
                raise SystemExit("Docker Hub refuse encore les téléchargements après %d min d'attente. Rien n'est perdu : relancer la même commande "
                                 "dans quelques heures (les images déjà téléchargées sont gardées). Pour lever la limite tout de suite : créer un compte "
                                 "gratuit sur hub.docker.com, puis « sudo docker login » et relancer." % (attente_totale // 60))
            cl = next((c for c in ("dns", "reseau", "absente") if c in classes), "reseau")
            raise SystemExit("téléchargement de %s impossible : %s" % (r.split("@")[0], MESSAGES_TIRAGE[cl]))
        sources[r] = reussi
        enregistrer_sources(sources)   # au fur et à mesure : un arrêt plus loin ne perd rien
        if est_docker_hub(reussi):
            tires_hub.append(reussi)
        if reussi != r:
            info("   pris sur %s (même empreinte que l'original)" % reussi.split("/")[0])
    # images retirées de compose.yaml (mise à jour) : oubliées
    sources = {k: v for k, v in sources.items() if k in set(orig.values())}
    enregistrer_sources(sources)
    if tires_hub:
        with open(os.path.join(P["etat"], "tirages-docker-hub.log"), "a", encoding="utf-8") as j:
            for r in tires_hub:
                j.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), r.split("@")[0]))
    if a_tirer:
        ok("images téléchargées en %d min %02d s : %d, dont %d tirage(s) sur Docker Hub ; secours utilisés : %s"
           % ((time.time() - t0) // 60, (time.time() - t0) % 60, len(a_tirer), len(tires_hub),
              ", ".join(sorted({v.split("/")[0] for k, v in sources.items() if v != k})) or "aucun"))


# ---------------------------------------------------------------------------------------------------------------- ntfy
def ntfy_cli(*args, motdepasse=None):
    fichier = None
    cmd = ["docker", "exec", "-i"]
    if motdepasse is not None:
        fichier = "/run/media-kit-ntfy.env"
        fd = os.open(fichier, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write("NTFY_PASSWORD=%s\n" % motdepasse)
        cmd += ["--env-file", fichier]
    try:
        return sh(*cmd, "media-ntfy", "ntfy", *args, verifier=False, delai=60)
    finally:
        if fichier:
            os.remove(fichier)


def cmd_ntfy():
    a = lire_env("apps.env")
    sujet = a["NTFY_TOPIC"]
    utilisateurs = ntfy_cli("user", "list").stdout + ntfy_cli("user", "list").stderr
    for u, mdp in ((a["NTFY_USER"], a["NTFY_PASSWORD"]), (a["NTFY_TEL_USER"], a["NTFY_TEL_PASSWORD"])):
        if re.search(r"^user %s \(" % re.escape(u), utilisateurs, re.M):
            continue
        r = ntfy_cli("user", "add", u, motdepasse=mdp)
        if r.returncode != 0:
            raise SystemExit("ntfy : création du compte %s impossible : %s" % (u, (r.stderr or r.stdout)[-200:]))
    # droits : applications en écriture sur le sujet et le sujet de nuit (scripts/nuit_calme.py : « media-nuit »), téléphone en lecture
    # kit-suite-20261224 : plus un sujet par adulte du foyer (« media-<profil> » : son bilan du matin, ses « nouvel épisode »)
    sujets = {sujet, "media-nuit", sujet + "-nuit"} | set(sujets_profils())
    for u, droit in ((a["NTFY_USER"], "rw"), (a["NTFY_TEL_USER"], "ro")):
        for s in sorted(sujets):
            ntfy_cli("access", u, s, droit)
    jeton = a.get("NTFY_TOKEN", "")
    jetons = ntfy_cli("token", "list", a["NTFY_USER"])
    if not jeton or jeton not in jetons.stdout + jetons.stderr:
        r = ntfy_cli("token", "add", "--label", "pile-media", a["NTFY_USER"])
        m = re.search(r"\btk_[A-Za-z0-9]+", r.stdout + r.stderr)
        if not m:
            raise SystemExit("ntfy : jeton non créé")
        poser_cle("apps.env", "NTFY_TOKEN", m.group(0))
    ok("ntfy : comptes « %s » (écriture) et « %s » (lecture) sur le sujet « %s » et les sujets du foyer (%s) ; jeton d'envoi enregistré dans apps.env"
       % (a["NTFY_USER"], a["NTFY_TEL_USER"], sujet, ", ".join(sujets_profils())))


def id_principal_source():
    """Identifiant du profil principal dans la copie posée (foyer.py, ligne PROTEGES) ; « parent » à défaut (copie publique)."""
    try:
        m = re.search(r'^PROTEGES = \("([a-z][a-z0-9-]*)"', open(PILE + "/config/demandes/app/foyer.py", encoding="utf-8").read(), re.M)
        return m.group(1) if m else "parent"
    except OSError:
        return "parent"


def sujets_profils():
    """Sujets ntfy des adultes du foyer : media-<identifiant> (même règle que scripts/bilan-profils.py) : profils de FOYER_ADULTES, plus
    ceux ajoutés ensuite dans la page (registre config/demandes/data/profils/profils.json, lu s'il existe)."""
    ids = [p["id"] for p in profils_foyer(id_principal_source()) if not p["enfant"]]
    try:
        reg = json.load(open(PILE + "/config/demandes/data/profils/profils.json", encoding="utf-8"))
        ids += [p["id"] for p in reg.get("profils") or [] if p.get("id") and not p.get("enfant") and p["id"] not in ids and p["id"] != "enfants"]
    except (OSError, ValueError, AttributeError):
        pass
    return ["media-" + i for i in ids if re.match(r"^[a-z][a-z0-9-]{1,33}$", i)]


# ---------------------------------------------------------------------------------------------------------------- deriver
def profils_demandes():
    if P["preference_langue"] == "vf":
        films = series = "Animation MULTi"   # profils « [French MULTi.VF] » de Recyclarr (MULTi avec VF préférée)
    elif P["qualite_max"] == "1080p":
        films, series = "1080p Bluray/WEB VO", "WEB-DL 1080p VO"
    else:
        films, series = "2160p Remux VO", "WEB-DL 2160p VO"
    return films, series


def cmd_deriver():
    a, m, j = lire_env("apps.env"), lire_env("media.env"), lire_env("jetons-kit.env")
    mu, mg = uid_gid()
    ip = P["serveur_ip"]
    films, series = profils_demandes()
    modifies = []
    def w(nom, lignes, prop=None):
        if ecrire_secret(nom, lignes, prop):
            modifies.append(nom)
    w("radarr.env", ["RADARR__AUTH__APIKEY=" + a["RADARR_API_KEY"]])
    w("sonarr.env", ["SONARR__AUTH__APIKEY=" + a["SONARR_API_KEY"]])
    w("prowlarr.env", ["PROWLARR__AUTH__APIKEY=" + a["PROWLARR_API_KEY"]])
    dec = ["DECYPHARR_USE_AUTH=true", "DECYPHARR_AUTH_TOKEN_ONLY=true", "DECYPHARR_API_TOKEN=" + a["DECYPHARR_TOKEN"]]
    if m.get("ALLDEBRID_API_KEY"):
        dec = ["DECYPHARR_DEBRIDS__0__NAME=AllDebrid", "DECYPHARR_DEBRIDS__0__PROVIDER=alldebrid",
               "DECYPHARR_DEBRIDS__0__API_KEY=" + m["ALLDEBRID_API_KEY"]] + dec
    w("decypharr.env", dec)
    w("recyclarr.env", ["RADARR_API_KEY=" + a["RADARR_API_KEY"], "SONARR_API_KEY=" + a["SONARR_API_KEY"], "RECYCLARR_API_KEY=" + a["RECYCLARR_API_KEY"]])
    w("homepage.env", ["HOMEPAGE_VAR_RADARR_KEY=" + a["RADARR_API_KEY"], "HOMEPAGE_VAR_SONARR_KEY=" + a["SONARR_API_KEY"],
                       "HOMEPAGE_VAR_PROWLARR_KEY=" + a["PROWLARR_API_KEY"], "HOMEPAGE_VAR_BAZARR_KEY=" + a.get("BAZARR_API_KEY", ""),
                       "HOMEPAGE_VAR_DECYPHARR_TOKEN=" + a["DECYPHARR_TOKEN"]])
    hotes = ",".join(h for h in (P["box_ip"], P["box_ip_secours"]) if h)
    w("demandes.env", [
        "RADARR_API_KEY=" + a["RADARR_API_KEY"], "SONARR_API_KEY=" + a["SONARR_API_KEY"],
        "NTFY_TOKEN=" + a.get("NTFY_TOKEN", ""), "NTFY_TOPIC=" + a["NTFY_TOPIC"],
        "KODI_USER=" + a["KODI_WEB_USER"], "KODI_PASSWORD=" + a["KODI_WEB_PASSWORD"],
        "DEMANDES_SECRET=" + j["DEMANDES_SECRET"], "DEMANDES_API_TOKEN=" + j["DEMANDES_API_TOKEN"],
        "DEMANDES_WEBHOOK_USER=webhook", "DEMANDES_WEBHOOK_PASSWORD=" + j["DEMANDES_WEBHOOK_PASSWORD"],
        "MEDIA_WEB_USER=" + a["MEDIA_WEB_USER"], "MEDIA_WEB_PASSWORD=" + a["MEDIA_WEB_PASSWORD"],
        "TRAILERS_TOKEN=" + j["TRAILERS_TOKEN"], "STREAM_API_TOKEN=" + j["STREAM_API_TOKEN"],
        "# réglages de la maison (pas des secrets)",
        "DEMANDES_RESEAUX_LOCAUX=%s,127.0.0.0/8" % P["reseau_local"], "KODI_HOTES=" + hotes,
        "DEMANDES_URL_PUBLIQUE=http://%s:8480" % ip, "VERSIONS_BASE_BOX=http://%s:8480" % ip, "KODI_PARTAGE_POOL=smb://%s/media/" % ip,
        "PROFIL_DEMANDE_FILMS=" + films, "PROFIL_DEMANDE_SERIES=" + series, "PROFIL_VO_FILMS=" + films, "PROFIL_VO_SERIES=" + series,
        "GOUTS_PROFIL_FILM=" + films, "GOUTS_PROFIL_SERIE=" + series, "PORTAIL_OMBI_DISPO=" + ("1" if P["profil"] == "complet" else "0")])
    w("dispo.env", ["ALLDEBRID_API_KEY=" + m.get("ALLDEBRID_API_KEY", ""), "PROWLARR_API_KEY=" + a["PROWLARR_API_KEY"]])
    w("mobile.env", ["MOBILE_TOKEN=" + j["MOBILE_TOKEN"]])
    w("stream.env", ["STREAM_API_TOKEN=" + j["STREAM_API_TOKEN"], "ALLDEBRID_API_KEY=" + m.get("ALLDEBRID_API_KEY", ""),
                     "PROWLARR_API_KEY=" + a["PROWLARR_API_KEY"], "RADARR_API_KEY=" + a["RADARR_API_KEY"], "SONARR_API_KEY=" + a["SONARR_API_KEY"]])
    w("trailers.env", ["TRAILERS_TOKEN=" + j["TRAILERS_TOKEN"], "TRAILERS_SIGNKEY=" + j["TRAILERS_SIGNKEY"], "RADARR_API_KEY=" + a["RADARR_API_KEY"],
                       "SONARR_API_KEY=" + a["SONARR_API_KEY"], "NTFY_TOPIC=" + a["NTFY_TOPIC"], "NTFY_TOKEN=" + a.get("NTFY_TOKEN", "")])
    w("trailarr.env", ["WEBUI_PASSWORD=" + j["TRAILARR_WEBUI_PASSWORD"]])
    porte = hmac.new(j["DEMANDES_SECRET"].encode(), b"porte|v1", hashlib.sha256).hexdigest()   # même dérivation que secrets.exemple/porte.env.exemple
    w("porte.env", ["PORTE_SECRET=" + porte, "PORTE_RESEAUX_LOCAUX=%s,127.0.0.0/8,%s.1/32" % (P["reseau_local"], P["reseau_docker"].rsplit(".", 1)[0])])
    ok("fichiers de secrets dérivés : %d réécrits (%s) ; valeurs non affichées" % (len(modifies), ", ".join(modifies) or "aucun"))
    if decypharr_config(a, m):
        ok("Decypharr : configuration (Radarr/Sonarr, dossier des liens, %s) et jeton d'API posés" % ("débrideur + montage rclone" if m.get("ALLDEBRID_API_KEY") else "SANS débrideur"))
        if sh("docker", "inspect", "media-decypharr", verifier=False).returncode == 0:
            sh("docker", "restart", "media-decypharr")


def decypharr_config(a, m):
    """config.json / auth.json de Decypharr (l'image n'applique pas DECYPHARR_API_TOKEN) : clés gérées par le kit fusionnées avec
    l'existant (les réglages faits ensuite dans l'interface sont conservés). Renvoie True si un fichier a changé."""
    d = PILE + "/config/decypharr"; os.makedirs(d, exist_ok=True)
    mu, mg = uid_gid()
    def charger_json(f):
        try:
            return json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    c = charger_json(d + "/config.json"); avant = json.dumps(c, sort_keys=True)
    cle = m.get("ALLDEBRID_API_KEY", "")
    gros = P["disque_local"] == "oui"
    c.update({"bind_address": "0.0.0.0", "url_base": "/", "port": "8282", "use_auth": True, "download_folder": "/data/library/.decypharr-symlinks",
              "categories": ["radarr", "sonarr"], "default_download_action": "symlink",
              "arrs": [{"name": "radarr", "host": "http://radarr:7878", "token": a["RADARR_API_KEY"], "download_uncached": False},
                       {"name": "sonarr", "host": "http://sonarr:8989", "token": a["SONARR_API_KEY"], "download_uncached": False}]})
    c.setdefault("log_level", "info")
    if cle:
        c["debrids"] = [{"provider": "alldebrid", "name": "AllDebrid", "api_key": cle, "download_api_keys": [cle], "rate_limit": "200/minute",
                         "unpack_rar": True, "torrents_refresh_interval": "10m", "download_links_refresh_interval": "5m",
                         "workers": 200 if P["profil"] == "pi4-4go" else 1600, "auto_expire_links_after": "3d"}]
        c["mount"] = {"type": "rclone", "mount_path": "/mnt/debrid/alldebrid", "rclone": {
            "port": "5572", "cache_dir": "/cache-vfs",   # chaîne, comme les autres champs de Decypharr (un nombre est refusé au démarrage)
            "vfs_cache_mode": "full", "uid": mu, "gid": mg, "umask": "002",
            # cache de lecture : 500 Go / 100 Go libres sur l'installation d'origine ; réduit sur le disque système
            "vfs_cache_max_size": "200G" if gros else "8G", "vfs_cache_min_free_space": "20G" if gros else "4G", "vfs_cache_max_age": "720h",
            "vfs_cache_poll_interval": "1m", "vfs_read_chunk_size": "32M", "vfs_read_chunk_size_limit": "512M", "vfs_read_ahead": "128M",
            "buffer_size": "32M" if P["profil"] == "pi4-4go" else "64M", "async_read": True, "transfers": 4, "dir_cache_time": "30s", "log_level": "INFO"}}
    else:
        c["debrids"] = []; c.pop("mount", None)
    changes = False
    if json.dumps(c, sort_keys=True) != avant:
        open(d + "/config.json.n", "w", encoding="utf-8").write(json.dumps(c, indent=2))
        os.chmod(d + "/config.json.n", 0o600); os.chown(d + "/config.json.n", mu, mg); os.replace(d + "/config.json.n", d + "/config.json"); changes = True
    au = charger_json(d + "/auth.json"); avant = json.dumps(au, sort_keys=True)
    au.update({"api_token": a["DECYPHARR_TOKEN"], "token_only": True}); au.setdefault("session_version", base64.b32encode(os.urandom(16)).decode().rstrip("="))
    if json.dumps(au, sort_keys=True) != avant:
        open(d + "/auth.json.n", "w", encoding="utf-8").write(json.dumps(au))
        os.chmod(d + "/auth.json.n", 0o600); os.chown(d + "/auth.json.n", mu, mg); os.replace(d + "/auth.json.n", d + "/auth.json"); changes = True
    return changes


# ---------------------------------------------------------------------------------------------------------------- applications
class Arr:
    def __init__(self, nom, port, version, cle):
        self.nom, self.base, self.cle = nom, "http://127.0.0.1:%d/api/%s" % (port, version), cle
    def req(self, methode, chemin, corps=None):
        try:
            return http(self.base + chemin, methode, corps, {"X-Api-Key": self.cle}, delai=120)[1]
        except urllib.error.HTTPError as e:
            raise RuntimeError("%s %s %s -> HTTP %d : %s" % (self.nom, methode, chemin.split("?")[0], e.code, e.read()[:300].decode("utf-8", "replace")))
    def get(self, c): return self.req("GET", c)


def champs(obj, valeurs):
    for f in obj.get("fields", []):
        if f["name"] in valeurs:
            f["value"] = valeurs[f["name"]]
    return obj


def schema(api, ep, impl, filtre=None):
    s = next(x for x in api.get(ep + "/schema") if x["implementation"] == impl and (filtre is None or filtre(x)))
    s.pop("id", None)
    return s


def creer_ou_maj(api, ep, nom, construire, forcer=True):
    ex = next((x for x in api.get(ep) if x.get("name") == nom), None)
    o = construire(ex)
    o["name"] = nom
    q = "?forceSave=true" if forcer else ""
    if ex:
        api.req("PUT", "%s/%d%s" % (ep, ex["id"], q), o)
    else:
        api.req("POST", ep + q, o)


def regler_arr(api, kind, a, m):
    lang = P["langue_interface"]
    host = api.get("/config/host")
    if host.get("username") != a["MEDIA_WEB_USER"] or host.get("authenticationMethod") != "forms":
        host.update({"authenticationMethod": "forms", "authenticationRequired": "enabled", "username": a["MEDIA_WEB_USER"],
                     "password": a["MEDIA_WEB_PASSWORD"], "passwordConfirmation": a["MEDIA_WEB_PASSWORD"]})
        api.req("PUT", "/config/host/%d" % host["id"], host)
    if kind in ("radarr", "sonarr"):
        racine = "/data/library/movies" if kind == "radarr" else "/data/library/tv"
        if not any(r["path"].rstrip("/") == racine for r in api.get("/rootfolder")):
            api.req("POST", "/rootfolder", {"path": racine})
        mm = api.get("/config/mediamanagement")
        mm.update({"skipFreeSpaceCheckWhenImporting": True, "importExtraFiles": True, "extraFileExtensions": "srt,ass,ssa,sub,idx,sup",
                   "setPermissionsLinux": False, "deleteEmptyFolders": True})
        api.req("PUT", "/config/mediamanagement/%d" % mm["id"], mm)
        nm = api.get("/config/naming")   # mêmes formats que scripts/10-relier.py (compatibles Kodi)
        if kind == "radarr":
            nm.update({"renameMovies": True, "replaceIllegalCharacters": True, "movieFolderFormat": "{Movie CleanTitle} ({Release Year})",
                       "standardMovieFormat": "{Movie CleanTitle} ({Release Year}) {edition-{Edition Tags}} [{Quality Full}]{[MediaInfo VideoDynamicRangeType]}{[MediaInfo AudioCodec} {MediaInfo AudioChannels]}{-Release Group}"})
        else:
            nm.update({"renameEpisodes": True, "replaceIllegalCharacters": True, "seriesFolderFormat": "{Series TitleYear}", "seasonFolderFormat": "Season {season:00}",
                       "standardEpisodeFormat": "{Series TitleYear} - S{season:00}E{episode:00} - {Episode CleanTitle} [{Quality Full}]{[MediaInfo VideoDynamicRangeType]}{-Release Group}",
                       "dailyEpisodeFormat": "{Series TitleYear} - {Air-Date} - {Episode CleanTitle} [{Quality Full}]{-Release Group}",
                       "animeEpisodeFormat": "{Series TitleYear} - S{season:00}E{episode:00} - {absolute:000} - {Episode CleanTitle} [{Quality Full}]{-Release Group}"})
        api.req("PUT", "/config/naming/%s" % nm.get("id", 1), nm)
        cat = "movieCategory" if kind == "radarr" else "tvCategory"
        def dc_(ex):
            o = ex or schema(api, "/downloadclient", "QBittorrent")
            o.update({"enable": True, "protocol": "torrent", "priority": 1, "removeCompletedDownloads": True, "removeFailedDownloads": False})
            return champs(o, {"host": "decypharr", "port": 8282, "useSsl": False, "urlBase": "", "username": "decypharr",
                              "password": a["DECYPHARR_TOKEN"], cat: kind})
        creer_ou_maj(api, "/downloadclient", "Decypharr (AllDebrid)", dc_)
        for md in api.get("/metadata"):
            if md["implementation"] == "XbmcMetadata" and not md["enable"]:
                md["enable"] = True; api.req("PUT", "/metadata/%d" % md["id"], md)
        if P["box_ip"]:   # connexion Kodi préparée DÉSACTIVÉE (comme l'origine) ; la page fait les mises à jour ciblées
            def kodi(ex):
                o = ex or schema(api, "/notification", "Xbmc")
                for k in list(o):
                    if k.startswith("on") and isinstance(o[k], bool):
                        o[k] = False
                return champs(o, {"host": P["box_ip"], "port": 8080, "useSsl": False, "urlBase": "/jsonrpc", "username": a["KODI_WEB_USER"],
                                  "password": a["KODI_WEB_PASSWORD"], "notify": False, "updateLibrary": True, "cleanLibrary": False, "alwaysUpdate": True})
            creer_ou_maj(api, "/notification", "Kodi AM6B+", kodi)
        ui = api.get("/config/ui")
        code = 2 if lang == "fr" else 1
        if ui.get("uiLanguage") != code:
            ui["uiLanguage"] = code; api.req("PUT", "/config/ui/%d" % ui["id"], ui)
    else:   # Prowlarr
        ui = api.get("/config/ui")
        if ui.get("uiLanguage") != lang:
            ui["uiLanguage"] = lang; api.req("PUT", "/config/ui/%d" % ui["id"], ui)


def regler_prowlarr(pr, a, m, actifs):
    tags = {t["label"]: t["id"] for t in pr.get("/tag")}
    if "byparr" in actifs:
        if "flaresolverr" not in tags:
            tags["flaresolverr"] = pr.req("POST", "/tag", {"label": "flaresolverr"})["id"]
        creer_ou_maj(pr, "/indexerproxy", "Byparr", lambda ex: champs(dict(ex or schema(pr, "/indexerproxy", "FlareSolverr"), tags=[tags["flaresolverr"]]),
                                                                       {"host": "http://byparr:8191/", "requestTimeout": 60}))
    for impl, url, cle in (("Radarr", "http://radarr:7878", a["RADARR_API_KEY"]), ("Sonarr", "http://sonarr:8989", a["SONARR_API_KEY"])):
        creer_ou_maj(pr, "/applications", impl, lambda ex, impl=impl, url=url, cle=cle: champs(
            dict(ex or schema(pr, "/applications", impl), syncLevel="fullSync"), {"prowlarrUrl": "http://prowlarr:9696", "baseUrl": url, "apiKey": cle}))
    profils = {p["name"]: p["id"] for p in pr.get("/appprofile")}
    auto = profils.get("Standard", next(iter(profils.values()), 1))
    limites = {"baseSettings.queryLimit": 300, "baseSettings.grabLimit": 10, "baseSettings.limitsUnit": 1}
    n = 0
    try:
        if m.get("TORRENTLEECH_USER") and m.get("TORRENTLEECH_PASSWORD"):
            creer_ou_maj(pr, "/indexer", "TorrentLeech", lambda ex: champs(dict(ex or schema(pr, "/indexer", "Cardigann", lambda x: x.get("definitionName") == "torrentleech"),
                         enable=True, appProfileId=auto, priority=25, tags=[tags["flaresolverr"]] if "flaresolverr" in tags else []),
                         {**limites, "username": m["TORRENTLEECH_USER"], "password": m["TORRENTLEECH_PASSWORD"], "exclude_archives": True}))
            n += 1
        if m.get("C411_API_KEY"):
            creer_ou_maj(pr, "/indexer", "C411", lambda ex: champs(dict(ex or schema(pr, "/indexer", "Cardigann", lambda x: x.get("definitionName") == "c411"),
                         enable=True, appProfileId=auto, priority=10, tags=[]), {**limites, "apikey": m["C411_API_KEY"], "multilang": False, "vostfr": False}))
            n += 1
    except (RuntimeError, StopIteration) as e:
        afaire("indexeur non déclaré automatiquement (%s) : l'ajouter dans Prowlarr > Indexeurs" % str(e)[:160])
    return n


def bazarr_cle(a):
    try:
        t = open(PILE + "/config/bazarr/config/config.yaml", encoding="utf-8").read()
    except OSError:
        return ""
    m = re.search(r"^auth:\s*$(.*?)^\S", t + "\nX", re.M | re.S)
    m2 = re.search(r"^\s+apikey:\s*['\"]?([0-9a-f]{20,})", m.group(1) if m else "", re.M)
    return m2.group(1) if m2 else ""


def regler_bazarr(a):
    cle = bazarr_cle(a)
    if not cle:
        raise RuntimeError("clé API de Bazarr introuvable dans config/bazarr/config/config.yaml")
    if poser_cle("apps.env", "BAZARR_API_KEY", cle):
        info("clé API de Bazarr recopiée dans apps.env (valeur non affichée)")
    h = {"X-API-KEY": cle}
    l1, *reste = P["sous_titres"].split(","); l2 = reste[0] if reste else None
    def item(i, lang, forced=False, audio_only=False):
        return {"id": i, "language": lang, "audio_exclude": "False", "audio_only_include": "True" if audio_only else "False", "hi": "False", "forced": "True" if forced else "False"}
    secours = [item(2, l2)] if l2 else []
    # mêmes 5 profils (numéros 1 à 5) que l'installation d'origine : scripts/bazarr-profil-audio.py s'appuie sur ces numéros
    profils = [
        {"profileId": 1, "name": "%s puis %s (secours)" % (l1, l2 or "-"), "cutoff": 1, "items": [item(1, l1)] + secours},
        {"profileId": 2, "name": "VO : %s + forcés %s%s" % (l1, l1, " + " + l2 if l2 else ""), "cutoff": None,
         "items": [item(1, l1), item(2, l1, forced=True, audio_only=True)] + ([item(3, l2)] if l2 else [])},
        {"profileId": 3, "name": "VF seule : forcés %s uniquement" % l1, "cutoff": None, "items": [item(1, l1, forced=True)]},
        {"profileId": 4, "name": "Animé VO : %s, secours %s" % (l1, l2 or "-"), "cutoff": 1, "items": [item(1, l1)] + secours},
        {"profileId": 5, "name": "Rien à chercher", "cutoff": None, "items": []}]
    for p in profils:
        p.update({"mustContain": [], "mustNotContain": [], "originalFormat": 0, "tag": None})
    forme = {"settings-general-use_radarr": "true", "settings-general-use_sonarr": "true",
             "settings-radarr-ip": "radarr", "settings-radarr-port": "7878", "settings-radarr-apikey": a["RADARR_API_KEY"], "settings-radarr-base_url": "",
             "settings-sonarr-ip": "sonarr", "settings-sonarr-port": "8989", "settings-sonarr-apikey": a["SONARR_API_KEY"], "settings-sonarr-base_url": "",
             "settings-general-serie_default_enabled": "true", "settings-general-serie_default_profile": "2",
             "settings-general-movie_default_enabled": "true", "settings-general-movie_default_profile": "2",
             # fournisseurs gratuits sans compte (ceux de l'origine, moins OpenSubtitles qui exige un compte ; subvault = gestdown, renommé en 1.6.3)
             "settings-general-enabled_providers": ["subvault", "yifysubtitles", "subf2m", "soustitreseu", "subsynchro"],
             "languages-enabled": sorted({l1} | ({l2} if l2 else set())), "languages-profiles": json.dumps(profils)}
    http("http://127.0.0.1:6767/api/system/settings", "POST", forme=forme, entetes=h, delai=60)
    s = http("http://127.0.0.1:6767/api/system/settings", entetes=h)[1]
    pr = http("http://127.0.0.1:6767/api/system/languages/profiles", entetes=h)[1]
    if not (s["general"]["use_radarr"] and s["general"]["use_sonarr"] and len(pr) == 5):
        raise RuntimeError("Bazarr : réglages non relus (liaisons %s/%s, %d profils)" % (s["general"]["use_radarr"], s["general"]["use_sonarr"], len(pr)))


CF_MULTI_SAISONS = "Multi-Season Pack (hors Recyclarr)"
CF_MULTI_SAISONS_MOTIFS = [
    ("S01-S02 (plage de saisons)", r"\bS\d{1,2}[ ._]?(?:-|–|to|a|à)[ ._]?S\d{1,2}\b"),
    ("S01-02 (plage courte)", r"\bS\d{1,2}[ ._]?-[ ._]?\d{1,2}(?![ ._]?\d)(?!E)\b"),
    ("S01.S02 (saisons enchaînées)", r"\bS\d{1,2}[ ._]S\d{1,2}\b"),
    ("Seasons 1-3", r"\bSeasons?[ ._]\d{1,2}[ ._]?(?:-|–|to|thru|through|&|and|à|et)[ ._]?(?:Season[ ._]|S)?\d{1,2}\b"),
    ("Saisons 1 à 3", r"\bSaisons?[ ._]\d{1,2}[ ._]?(?:-|–|à|a|et|&)[ ._]?(?:Saison[ ._]|S)?\d{1,2}\b"),
    ("Complete Series (intégrale)", r"\b(?:Complete|Integrale|Intégrale)[ ._](?:Series|Serie|Série)\b"),
    ("Series Complete", r"\b(?:Series|Serie|Série)[ ._]Complete?\b")]


def cmd_applications():
    a, m = lire_env("apps.env"), lire_env("media.env")
    actifs = services_actifs()
    apis = {"radarr": Arr("Radarr", 7878, "v3", a["RADARR_API_KEY"]), "sonarr": Arr("Sonarr", 8989, "v3", a["SONARR_API_KEY"]),
            "prowlarr": Arr("Prowlarr", 9696, "v1", a["PROWLARR_API_KEY"])}
    for k, api in apis.items():
        if not attendre_http(api.base + "/system/status", {"X-Api-Key": api.cle}, delai=900):
            raise SystemExit("%s ne répond pas (API)" % api.nom)
    for k, api in apis.items():
        regler_arr(api, k, a, m)
        ok("%s : compte web, %slangue %s" % (api.nom, "dossier racine, client Decypharr, nommage Kodi, métadonnées NFO, " if k != "prowlarr" else "", P["langue_interface"]))
    n = regler_prowlarr(apis["prowlarr"], a, m, actifs)
    ok("Prowlarr : applications Radarr et Sonarr (synchro complète)%s ; indexeurs déclarés : %d" % (", proxy Byparr" if "byparr" in actifs else "", n))
    if not attendre_http("http://127.0.0.1:6767/", delai=600):
        raise SystemExit("Bazarr ne répond pas")
    for i in range(30):   # la clé n'est écrite qu'au premier démarrage complet
        if bazarr_cle(a):
            break
        time.sleep(10)
    regler_bazarr(a)
    ok("Bazarr : liés à Radarr et Sonarr, sous-titres %s, 5 profils de langue, fournisseurs gratuits" % P["sous_titres"])
    cmd_deriver()   # homepage.env reçoit la clé Bazarr
    dc("up", "-d", "--no-deps", "homepage", delai=300)
    # Format local de Sonarr « Multi-Season Pack (hors Recyclarr) » : cité par config/recyclarr/recyclarr.yml (reset_unmatched_scores.except)
    # mais créé à la main sur l'installation d'origine ; sans lui, Recyclarr refuse les profils de séries. Score -10000 (rejet), comme l'origine.
    son = apis["sonarr"]
    if not any(c["name"] == CF_MULTI_SAISONS for c in son.get("/customformat")):
        son.req("POST", "/customformat", {"name": CF_MULTI_SAISONS, "includeCustomFormatWhenRenaming": False, "specifications": [
            {"name": n, "implementation": "ReleaseTitleSpecification", "negate": False, "required": False, "fields": [{"name": "value", "value": v}]}
            for n, v in CF_MULTI_SAISONS_MOTIFS]})
        info("Sonarr : format « %s » créé (rejet des packs multi-saisons, que Decypharr gère mal)" % CF_MULTI_SAISONS)
    # Recyclarr : profils de qualité et formats (TRaSH) — exige GitHub
    # Machine lente (Pi) : à la création de nombreux formats d'un coup, Radarr/Sonarr répondent parfois une erreur 500
    # (« The given key 'NN' was not present in the dictionary », vu dans l'essai arm64 du 23/12) alors que le format EST créé.
    # Chaque passage avance donc : on recommence tant que c'est le cas, 8 passages au plus.
    def nb_formats():
        try:
            return len(apis["radarr"].get("/customformat")) + len(son.get("/customformat"))
        except Exception:
            return -1
    # Après une de ces erreurs 500, Radarr/Sonarr gardent en mémoire une liste de formats à laquelle il manque le format créé :
    # Recyclarr ne le voit pas, veut le recréer et la base refuse (« UNIQUE constraint failed: CustomFormats.Name », vu dans
    # l'essai arm64 du 23/12). Quand un passage n'avance plus, Radarr et Sonarr sont relancés : ils relisent leur base, et
    # Recyclarr reprend alors à son compte les formats existants (il les reconnaît par leur nom).
    avant, relances = -2, 0
    for essai in range(1, 9):
        r = sh("docker", "exec", "media-recyclarr", "recyclarr", "sync", verifier=False, delai=1200)
        if r.returncode == 0 and " ERR]" not in r.stdout + r.stderr:
            break
        if essai == 8:
            break
        n = nb_formats()
        if n == avant and relances < 3:
            relances += 1
            info("Recyclarr : plus de progrès (%d formats) ; Radarr et Sonarr sont relancés pour relire leur base (%d/3), c'est sans risque" % (n, relances))
            sh("docker", "restart", "media-radarr", "media-sonarr", verifier=False, delai=300)
            for api in (apis["radarr"], son):
                attendre_http(api.base + "/system/status", {"X-Api-Key": api.cle}, delai=600)
        else:
            info("Recyclarr : synchronisation incomplète (passage %d/8, %d formats déjà en place) : nouveau passage dans 30 s, c'est normal sur un Pi" % (essai, n))
            time.sleep(30)
        avant = n
    cf_id = next(c["id"] for c in son.get("/customformat") if c["name"] == CF_MULTI_SAISONS)
    for qp in son.get("/qualityprofile"):
        fi = [f for f in qp.get("formatItems", []) if f["format"] == cf_id]
        if fi and fi[0]["score"] != -10000:
            fi[0]["score"] = -10000; son.req("PUT", "/qualityprofile/%d" % qp["id"], qp)
    prof_r = {p["name"] for p in apis["radarr"].get("/qualityprofile")}
    prof_s = {p["name"] for p in apis["sonarr"].get("/qualityprofile")}
    films, series = profils_demandes()
    erreurs = [l for l in (r.stdout + r.stderr).splitlines() if " ERR]" in l]
    if r.returncode == 0 and films in prof_r and series in prof_s and not erreurs:
        ok("Recyclarr : profils synchronisés (Radarr %d, Sonarr %d) ; profils des demandes : « %s » / « %s »" % (len(prof_r), len(prof_s), films, series))
    else:
        raise SystemExit("Recyclarr : synchronisation incomplète (code %d) : %s" % (r.returncode, "\n".join(erreurs[-5:]) or (r.stdout + r.stderr)[-500:]))
    # liaisons de la page et notifications (scripts de la pile, idempotents)
    for script in ("demandes-relier.py", "ntfy-relier.py"):
        r = sh("python3", "-I", "scripts/" + script, "--appliquer", cwd=PILE, verifier=False, delai=300)
        if r.returncode != 0:
            raise SystemExit("%s : échec : %s" % (script, (r.stdout + r.stderr)[-500:]))
    ok("webhooks Radarr/Sonarr -> page « Mes demandes » ; notifications ntfy des applications (avec message d'essai)")
    profils_bilan()
    if "ombi" in actifs:
        r = sh("python3", "-I", "scripts/ombi-relier.py", "--appliquer", cwd=PILE, verifier=False, delai=600)
        (ok if r.returncode == 0 else afaire)("Ombi : %s" % ("assistant passé, relié à Radarr/Sonarr/ntfy" if r.returncode == 0 else "réglage automatique en échec, à faire dans http://%s:3579" % P["serveur_ip"]))
    # les conteneurs qui lisent des fichiers modifiés après leur démarrage
    dc("up", "-d", delai=900)


def profils_bilan():
    """kit-suite-20261224 : bilan du matin et notifications PAR PROFIL (scripts/bilan-profils.py --appliquer, idempotent) : droits ntfy des
    sujets media-<profil> et état config/bilan-profils.json. Aucun téléphone n'est déclaré abonné : tout reste sur le sujet commun tant
    que personne ne s'abonne à son sujet (LISEZMOI, « Les profils du foyer »). La page doit répondre (registre des profils)."""
    os.makedirs(os.path.join(P["etat"], "sauvegardes", "bilan-profils"), mode=0o700, exist_ok=True)
    if not attendre_http("http://127.0.0.1:8480/w/profils", delai=300):
        afaire("profils du foyer : la page « Mes demandes » ne répond pas ; relancer sudo ./installer.sh --appliquer plus tard")
        return False
    r = sh("python3", "-I", "scripts/bilan-profils.py", "--appliquer", cwd=PILE, verifier=False, delai=300)
    if r.returncode != 0:
        afaire("bilan du matin par profil non mis en place (scripts/bilan-profils.py --appliquer) : %s" % (r.stdout + r.stderr).strip()[-300:])
        return False
    try:
        noms = [p.get("nom") for p in http("http://127.0.0.1:8480/w/profils", delai=15)[1].get("profils") or []]
    except Exception:
        noms = []
    ok("profils du foyer : %s ; bilan du matin et notifications par profil prêts (sujets %s)" % (", ".join(noms) or "?", ", ".join(sujets_profils())))
    return True


# ---------------------------------------------------------------------------------------------------------------- minuteries
ESSENTIEL = ["media-notifier-echec@.service", "media-sauvegarde.timer", "media-homepage-etat.timer", "media-tls-expiration.timer",
             "media-bazarr-profils.timer", "media-config-restauration.timer"]
# Essai de restauration de la sauvegarde (déchiffrement, extraction en mémoire, bases SQLite relues) : quotidien à l'origine,
# HEBDOMADAIRE chez une maison installée par le kit (dimanche 05:10, après la sauvegarde de nuit). Échec = notification ntfy.
HORAIRES_MAISON = {"media-config-restauration.timer": "Sun *-*-* 05:10:00"}
COMPLET = {   # unité : condition
    "media-ameliorer.path": "toujours", "media-ameliorer.timer": "toujours", "media-anime.timer": "toujours",
    "media-versions.path": "toujours", "media-versions.timer": "toujours", "media-repli-demandes.timer": "toujours",
    "media-repli-series.timer": "toujours", "media-collections.timer": "toujours",
    "media-episodes-recents.timer": "toujours",   # scripts/trident/api.py publié depuis le 23/12 (kit-publication-20261223)
    "media-pour-toi.timer": "toujours", "media-pour-toi-digest.timer": "toujours",
    "media-bazarr-synchro-lot.timer": "gros+integrite",   # lit config/integrite/etat.json, écrit par media-integrite
    "media-langues-hebdo.timer": "toujours",
    "media-rapatriement.path": "disque", "media-rapatriement.timer": "disque", "media-rapatriement-surveiller.timer": "disque",
    "media-vus.path": "box", "media-vus.timer": "box", "media-notes-synchro.timer": "box", "media-bazarr-prio.timer": "box",
    "media-kodi-maliste.timer": "box", "media-kodi-nettoyage.timer": "box", "media-kodi-fonds.timer": "box", "media-box-sauvegarde.timer": "box",
    "media-box-restauration.timer": "box", "media-controle-interface.timer": "box", "media-journal-visionnage.timer": "box",
    "media-secours-index.timer": "box", "media-alertes.timer": "box", "media-bilan.timer": "box", "media-nettoyage.timer": "box",
    "media-controle-nuit.timer": "box", "media-bilan-matin.timer": "box",
    "media-ombi-enfants.timer": "ombi", "media-trailers-maj.timer": "trailers", "media-trailarr-kodi.timer": "box+trailarr",
    "media-integrite.timer": "gros", "media-reperes.timer": "gros", "media-reperes-nouveaux.timer": "gros",
    "media-remux-file.timer": "gros", "media-restauration-essai.timer": "gros",
    "media-tv-lg.path": "tv", "media-tv-veille.timer": "tv",
    # kit-suite-20261224 : relevés home cinéma, lecture seule (exposition au DTS, Dolby Vision perdu à la lecture, profil de décodage) ;
    # lit le journal de visionnage de la box : sans box, rien à relever
    "media-home-cinema.timer": "box",
}
# kit-suite-20261224 : unités du dépôt que le kit NE pose PAS, chacune avec sa raison : propres à la station de la maison d'origine
# (matériel, disques, outils non publiés) ou pas encore essayées hors d'elle. Toute unité scripts/media-*.{service,timer,path} du dépôt
# doit être soit posée par le kit (ESSENTIEL, COMPLET, ou service d'une minuterie posée), soit listée ici : vérifié par
# tests/test-kit-suite.py (une unité nouvelle oubliée fait échouer les essais du kit). Le service d'une minuterie listée l'est aussi.
PROPRES_STATION = {
    # bilan-sante-20261227 (27/12/2026) : bilan de santé de toute la pile, page statique pour le téléphone (port 8486, lecture seule)
    "media-bilan-sante.timer": "bilan de santé de la pile (bilan-sante-20261227) : relit les contrôles propres à la station d'origine (disques Trident, SSD, Lingarr, copie GitHub, box), pas encore essayé ailleurs",
    "media-bilan-sante-page.service": "page du bilan de santé en lecture seule sur 127.0.0.1 et 10.0.0.10 (bilan-sante-20261227) : adresse de la station d'origine, pas encore essayée ailleurs",
    "media-assistant.service": "assistant vocal : modèle local (Ollama) de la station d'origine",
    # pgs-ocr-20261227 (27/12/2026) : OCR local des sous-titres en image -> SRT du téléphone
    "media-st-ocr.timer": "OCR de nuit des sous-titres français en image (pgs-ocr-20261227) : Tesseract + modèle tessdata_best posé à la main (outils/pgs-ocr), box Kodi de la maison, pas encore essayé ailleurs",
    # lingarr-20261227 (27/12/2026) : traduction locale des sous-titres (Lingarr + qwen4 de la station)
    "media-lingarr-relais.service": "relais Lingarr -> Ollama de la station d'origine (lingarr-20261227) : écoute sur la passerelle de media-net, modèle qwen4:35b-a3b et GPU de cette station, exception nftables/ufw propre à cette machine, pas encore essayé ailleurs",
    # chaine-langues-20261228 (28/12/2026) : sous-titres à l'arrivée, OCR de jour, rapport de couverture (media-bazarr-arrivees et media-st-ocr-jour : installées le 28/12/2026 sur la station d'origine, accord du propriétaire)
    "media-bazarr-arrivees.timer": "recherche Bazarr ciblée des sous-titres à l'arrivée d'un fichier (chaine-langues-20261228) : états de la station d'origine (séries en cours, Ma liste), box Kodi de la maison, pas encore essayée ailleurs",
    "media-st-ocr-jour.timer": "OCR de jour des sous-titres français en image (chaine-langues-20261228) : même chaîne que media-st-ocr.timer (Tesseract + tessdata_best posé à la main, box Kodi de la maison), pas encore essayé ailleurs",
    "media-st-couverture.timer": "rapport de couverture des sous-titres français (chaine-langues-20261228) : relit les états des files de sous-titres de la station d'origine (traduction locale, OCR, calage), pas encore essayé ailleurs",
    # existant-v102 (01/01/2027) : propositions « Garder sur la station » (garder-intelligent-20261229), calcul seul
    "media-garder-propositions.timer": "propositions « Garder sur la station » (garder-intelligent-20261229) : lit le registre de rapatrier.py, les liens AllDebrid et les disques (Trident, pool) de la station d'origine, écrit propositions.json sans rien copier ; pas encore essayée ailleurs",
    "media-st-calage.timer": "calage sur la parole des sous-titres récents (st-calage-20261228) : lit l'historique de Bazarr et les disques de la station",
    "media-st-suspects.timer": "sous-titres français qui dépassent la vidéo ou tronqués, cas sûrs corrigés (srt-suspects-20261228) : suit le rapport de couverture et le calage de la station d'origine, installée le 28/12/2026 sur la station d'origine (accord du propriétaire), pas encore essayée ailleurs",
    # pistes-nuit-20261229 (29/12/2026) : lot de nuit des drapeaux default / forced (préparé, à poser après la fusion)
    "media-pistes-defaut-lot.timer": "lot de nuit des pistes par défaut (pistes-nuit-20261229) : écrit dans l'en-tête des .mkv du pool et du Trident de la station d'origine, d'après les préférences de langue de ce foyer ; installée le 29/12/2026 sur la station d'origine (accord du propriétaire, scripts/minuteries-20261229-installer.sh), jamais essayée ailleurs",
    "media-st-traduire.timer": "traduction de nuit des sous-titres anglais -> français (lingarr-20261227) : va avec media-lingarr-relais (modèle local de la station d'origine), box Kodi de la maison, pas encore essayé ailleurs",
    "media-st-traduire-jour.timer": "traduction de jour des sous-titres anglais -> français (st-debit-20261229) : même chaîne que media-st-traduire.timer (relais Lingarr et modèle local de la station d'origine, box Kodi de la maison) ; installée le 29/12/2026 sur la station d'origine (accord du propriétaire, scripts/minuteries-20261229-installer.sh), jamais essayée ailleurs",
    # notifs-20261227 (27/12/2026) : bilan du matin des traductions (contrôle de qualité) et « Prêt à regarder » (séries suivies)
    "media-st-traduire-bilan.timer": "bilan de 07:05 des traductions de nuit (notifs-20261227) : suit media-st-traduire.timer, donc la traduction locale (Lingarr + qwen4) de la station d'origine, pas encore essayé ailleurs",
    "media-pret-a-regarder.timer": "notification « Prêt à regarder » (notifs-20261227) : lit les séries suivies de Sonarr et Bazarr, sous-titres de nuit de la station d'origine, pas encore essayée ailleurs",
    "media-precedemment.timer": "« Précédemment dans… » des séries en cours (precedemment-20261227) : modèle local qwen4 de la station d'origine (rien ne sort de la station), 03:00 après la traduction des sous-titres ; pas encore essayée ailleurs",
    "media-maj-images.timer": "Mises à jour prudentes des images Docker (maj-images-20261229) : posée par scripts/maj-images-installer.sh --appliquer, sur accord, jamais par le kit (plan/MAJ-IMAGES.md ; retour : --retour)",
    "media-trident-fusion-demandes.path": "Fusion Trident, demandes déposées par la page (trident-fusion-demandes-20261229) : posée par scripts/trident-fusion-demandes-installer.sh --appliquer, sur accord, jamais par le kit (plan/trident-fusion-20261228/INSTALLER-DEMANDES.md)",
    "media-trident-fusion-demandes.timer": "Fusion Trident, rattrapage des demandes déposées (même installateur que le .path)",
    "media-ata5-veille.service": "veille d'un port SATA précis (ata5) de la station d'origine",
    "media-arr-ntfy-nuit.timer": "heures calmes de Radarr/Sonarr : réglée pour les sujets de la station d'origine, pas encore essayée ailleurs",
    "media-box-telemetrie.timer": "télémétrie de la box de référence (diagnostic du mainteneur)",
    "media-demandes-hote-etat.timer": "budget des indexeurs pour la page : dépend de la file de qualité (scripts/qualite), pas encore essayée ailleurs",
    "media-disques-releve.timer": "espace des disques d'archives (Trident) et du pool de la station d'origine",
    "media-disques-veille.service": "veille des disques d'archives (Trident) et du pool de la station d'origine",
    # dv-atmos-station-20261231 (31/12/2026) : courbe de lumière Dolby Vision et positions Atmos, lues la nuit sur les films
    "media-lumiere-atmos.timer": "lumière Dolby Vision et positions Atmos (dv-atmos-station-20261231) : outil dovi_tool x86-64 non publié, pas installée, pas encore essayée hors de la station",
    "media-lumiere-atmos.service": "lumière Dolby Vision et positions Atmos (dv-atmos-station-20261231) : lancé par sa minuterie, même raison",
    "media-dv-cm.timer": "inventaire Dolby Vision CM 2.9 / 4.0 (chantier du 24/12) : outil dovi_tool x86-64 non publié, pas encore essayé hors de la station",
    "media-ecoute-langues.timer": "langue entendue : service vocal local de la station d'origine",
    "media-ecran-noir.timer": "garde « écran noir » du téléviseur de la maison d'origine",
    "media-garde-devnull.timer": "garde propre à la station d'origine",
    "media-greys-retrait.timer": "règle d'une série précise de la maison d'origine (disques d'archives)",
    "media-greys-saisons.timer": "règle d'une série précise de la maison d'origine (disques d'archives)",
    "media-hors-cache.timer": "versions hors cache du débrideur (liste noire 48 h) : pas encore essayée hors de la station",
    "media-isolement.service": "cloisonnement réseau de la station : script non publié",
    "media-journal-archive.timer": "journal système en mémoire de la station d'origine",
    "media-journal-archive-arret.service": "journal système en mémoire de la station d'origine",
    "media-kodi-biblio.timer": "bibliothèque Kodi par événement : chemins des disques d'archives de la station",
    "media-kodi-scans.timer": "demandes de scan Kodi ciblé (kodi-scans-demandes-20261230) : suit les disques de contenu de la station d'origine et leur registre, pas encore essayé ailleurs",
    "media-kodi-scans.path": "demandes de scan Kodi ciblé (kodi-scans-demandes-20261230) : suit les disques de contenu de la station d'origine et leur registre, pas encore essayé ailleurs",
    # disques-evenements-20261230 (30/12/2026) : réaction aux disques branchés ou retirés (registre, vitrine, quarantaine)
    "media-disques-evenements.timer": "réaction aux disques branchés ou retirés (disques-evenements-20261230) : posée par scripts/disques-evenements-installer.sh --appliquer, sur accord, jamais par le kit ; suit le registre des disques de la station d'origine, pas encore essayée ailleurs",
    "media-disques-evenements.service": "réaction aux disques branchés ou retirés (disques-evenements-20261230) : tirée par la règle udev et la minuterie, même installateur, jamais par le kit",
    "media-vitrine-liaison.service": "liaison et propagation partagée de la racine de la vitrine des disques (vitrine-etape2-20270102) : posée par scripts/vitrine-etape2-installer.sh --appliquer, sur accord, jamais par le kit ; chemin /srv/media/vitrine de la station d'origine",
    "media-kodi-rattrapage.timer": "rattrapage Kodi : chemins des disques d'archives de la station",
    "media-arrivee-disques.timer": "dossier d'arrivée des copies personnelles : chemins des disques de la station",
    "media-arrivee-identifier.service": "reconnaissance et contrôle des copies personnelles (disques-numerises-20261228) : tirée par media-arrivee-disques, va avec elle",
    "media-pistes-observation.timer": "pistes audio observées : table de la station (disques d'archives), pas encore essayée ailleurs",
    "media-pistes-table.timer": "pistes audio : table de la station (disques d'archives), pas encore essayée ailleurs",
    "media-pwa-garde.timer": "garde de livraison de la page (outil du mainteneur)",
    "media-qualite-audit.timer": "meilleure version : Dolby Vision lu par dovi_tool x86-64, non publié",
    "media-qualite-dv.timer": "Dolby Vision réel après import : dovi_tool x86-64, non publié",
    "media-qualite-inventaire.timer": "inventaire de la qualité réelle : dovi_tool x86-64, non publié",
    "media-qualite-preuve.timer": "preuve « meilleure version » : références et fichiers de la station d'origine",
    "media-remplacements-langue.timer": "remplacements de langue : 7,2 Go de mémoire au plus haut",
    "media-resume-hebdo.timer": "résumé de la semaine : disques d'archives de la station (Trident), pas encore essayé ailleurs",
    "media-seance.timer": "séance de la semaine : dossiers et démos de la station d'origine",
    "media-series-montee.timer": "montée de qualité des séries : file de la station d'origine",
    "media-skin-suivi.timer": "suivi quotidien du skin Arctic Fuse 3 (af3-suivi, 27/12/2026) : étude par le modèle local de la station, copie du skin de la box de référence, pas encore essayé ailleurs",
    "media-ssd-usure.timer": "usure du NVMe de la station d'origine",
    "media-tests-nuit.timer": "tests de nuit du mainteneur (bancs d'essai du dépôt)",
    "media-trailarr-fermer.timer": "fenêtre de Trailarr réglée pour la station d'origine",
    "media-trailarr-ouvrir.timer": "fenêtre de Trailarr réglée pour la station d'origine",
    "media-trident-corbeille.timer": "disques d'archives Trident (dossier scripts/trident non publié)",
    "media-trident-hebdo.timer": "disques d'archives Trident (dossier scripts/trident non publié)",
    "media-trident-kodi.timer": "disques d'archives Trident (dossier scripts/trident non publié)",
    # 24/12 au soir (chantiers du jour, jamais essayés hors de la station ; à reprendre dans le kit quand ils auront fait leurs preuves)
    "media-arte-catalogue.timer": "documentaires ARTE (arte-20261224) : nouveau, profils et disque de la station, pas encore essayé ailleurs",
    "media-arte-demandes.path": "documentaires ARTE (arte-20261224) : nouveau, pas encore essayé ailleurs",
    "media-arte-file.timer": "documentaires ARTE (arte-20261224) : téléchargements vers le disque de la station, pas encore essayé ailleurs",
    "media-qualite-retour-son.timer": "filet des remplacements de langue et de qualité, eux-mêmes propres à la station (corbeille du Trident)",
    "media-sante-animes.timer": "santé des fichiers, animés (sante-fichiers-20261224) : script non versionné, chantier en cours",
    "media-son-animation.timer": "son des films d'animation (son-animation-20261224) : remplacements de nuit, pas encore essayé ailleurs",
    "media-box-sonde.timer": "sonde de retour de la pause d'absence de la box (box-absence-20261224) : compare la clé SSH de la box à config/kodi-ssh/known_hosts, que le kit de la box ne remplit pas (il garde la sienne) ; ailleurs elle garderait la pause et alerterait. La pause elle-même (drop-ins ExecCondition) suit les unités posées et se lève à la main (scripts/box-absence.py --retour)",
    "media-qualite-a-choisir.timer": "versions « à choisir » (audit-expert-integration-20261224) : bâtie sur le relevé des versions réelles et l'audit qualité, eux-mêmes propres à la station",
    "media-qualite-a-choisir-decisions.path": "décisions « à choisir » de la page (audit-expert-integration-20261224) : va avec media-qualite-a-choisir",
    "media-versions-retour@.service": "retour d'une version prise, décidé dans la page (coherence-20261225) : lancé par media-qualite-a-choisir-decisions, va avec lui",
    "media-garder-les-deux@.service": "garder l'ancienne version À CÔTÉ de la nouvelle, décidé dans la page (garder-les-deux-20261225) : lancé par media-qualite-a-choisir, va avec lui",
    "media-bazarr-films-vo.timer": "sous-titres français des films en VO (coherence-20261225) : rattrapage du stock de la station (Ma liste, anticiper), pas encore essayé ailleurs",
    "media-bazarr-series-vo.timer": "sous-titres français des épisodes en VO (qualite-lot-20261225, accord jmorin du 25/12 : 30 par jour) : rattrapage du stock de la station, écarte les sous-titres recalés à la main (journal propre à la station), pas encore essayé ailleurs",
    "media-qualite-controle-arrivee.timer": "contrôle après arrivée (coherence-20261225) : sonde Dolby Vision dovi_tool x86-64 non publiée, file des remux et base qualité propres à la station, pas encore essayé ailleurs",
    "media-sorties-monde.timer": "dates de sortie mondiales (sorties-monde-20261224) : unités rangées sous scripts/sorties/ (le kit ne pose que scripts/media-*), passe par Ombi (facultatif dans le kit), pas encore essayé ailleurs ; premier candidat à porter dans le kit",
    "media-veille-nouveautes.timer": "veille des nouveautés des indexeurs (sorties-monde-20261224) : branchée sur les gardes de remplacement de la station (plafond de nuit, garde d'espace, budget des indexeurs de qualite_lib), pas encore essayé ailleurs",
    "media-sorties-dates.timer": "veille des dates de sortie (ia-autour-20261225) : unités rangées sous scripts/sorties/, bâtie sur le cache des dates mondiales, Radarr, Sonarr et le calendrier de la station ; seconde source en ligne des séries accordée par jmorin pour sa station seulement, pas encore essayé ailleurs",
    "media-versions-reelles.timer": "relevé des versions chez les indexeurs (versions-reelles-20261224) : budget d'indexeurs de la station, pas encore essayé ailleurs",
    "media-intelligence-notifications.timer": "centre de notifications (ia-autour-20261225) : unités sous scripts/intelligence/, journal par profil bâti sur les données des fonctions et le cache ntfy de la station, rien n'est envoyé, pas encore essayé ailleurs",
    "media-intelligence-notifications.path": "centre de notifications (ia-autour-20261225) : décisions « lu » et préférences écrites par la page, va avec media-intelligence-notifications.timer",
    "media-intelligence-gouts.path": "goûts corrigeables par profil (ia-autour-20261225) : unités sous scripts/intelligence/, relit les gestes « pas pour moi » et « plus comme ça » que la page dépose sous data/intelligence/gouts/decisions/, pas encore essayé ailleurs",
    "media-intelligence-assistant.timer": "mesures de l'assistant (ia-autour-20261225) : unités sous scripts/intelligence/, lit le journal du conteneur de la page et les compteurs du relais du modèle local, propres à la station, pas encore essayé ailleurs",
    "media-intelligence-decisions.timer": "journal des décisions (intelligence-20261224) : unités rangées sous scripts/intelligence/, relit les traces de la file de qualité (scripts/qualite) propre à la station, pas encore essayé ailleurs",
    "media-intelligence-jour.timer": "goûts, habitudes, anticipation et recherche locale (intelligence-20261224) : unités sous scripts/intelligence/, bâties sur le relevé Kodi, les versions réelles et les disques de la station, pas encore essayé ailleurs",
    "media-intelligence-superviseur.timer": "superviseur de cohérence (intelligence-20261224) : unités sous scripts/intelligence/, rejoue les invariants des minuteries et réglages de la station d'origine, pas encore essayé ailleurs",
    "media-erreurs-unites.timer": "journal des échecs des unités media-* pour le bilan du matin (environnement-20261225) : causes connues écrites pour la station d'origine (scripts/journal-erreurs-causes.json), pas encore essayé ailleurs",
    "media-sonarr-memoire.timer": "passage UNIQUE de la nuit du 26/12/2026 (environnement-20261225) : recrée media-sonarr pour la limite de mémoire 4g, puis se désactive ; propre à cette station et à cette date",
    "media-trailers-preparer.timer": "bandes-annonces de l'accueil préparées à 06:45 par la page elle-même (environnement-20261225) : pas encore essayé ailleurs",
    "media-preparer-suite.timer": "préparer la suite de ce qu'on regarde (intelligence-20261224) : unités sous scripts/intelligence/, branchée sur les gardes de la station (budget des indexeurs de qualite_lib, plafond de nuit, échelle d'espace), pas encore essayé ailleurs",
    "media-saison-suivante.timer": "saison suivante d'une série suivie (ia-autour-20261225) : unités sous scripts/intelligence/, INACTIVE (propositions et simulation seulement), branchée sur le plafond de nuit, le budget des indexeurs et la base Sonarr de la station d'origine, pas encore portée dans le kit",
    "media-fonctions-calcul.timer": "données des fonctions de la page (fonctions-20261225) : unités sous scripts/fonctions/, bâties sur les relevés de la station (qualité, intelligence, veille des liens, dates mondiales), pas encore essayé ailleurs",
    "media-episodes-fr.service": "épisodes en français pour la fiche série (vague 3, lot 7, 26/12) : unité sous scripts/fonctions/, sans minuterie propre, tirée par media-fonctions-calcul (Wants/After, extension episodes-fr-20261226.conf) ; réseau de nuit seulement, cache et budget de la station d'origine, pas encore essayé ailleurs",
    "media-fonctions-ensemble.path": "« À voir ensemble » et « Déjà vu » en lot (fonctions-20261225) : relance media-fonctions-calcul dès que la page dépose une décision sous data/ensemble/decisions/ ou data/vus-lot/decisions/, pas encore essayé ailleurs",
    "media-push-envoi.timer": "notifications de l'application sur le téléphone (push-20261225) : unités sous scripts/push/, clé d'envoi et abonnements propres à la station, journal du centre de notifications (scripts/intelligence) pas encore essayé ailleurs", "media-push-envoi.path": "essai de notification demandé depuis la page (push-20261225) : va avec media-push-envoi.timer",

    # correctifs B du 26/12 : posées sans être classées ici, la série de nuit kit-suite était rouge (2 essais « Unites »)
    "media-garde-canal.timer": "chien de garde du canal d'alerte (correctifs B 26/12, audit B § 2.1) : surveille le ntfy, les conteneurs et le témoin externe « homme mort » de la station d'origine, pas encore essayé ailleurs",
    "media-garde-reparation.timer": "relance bornée des conteneurs malades (auto-reparation-20261226, lot M) : liste blanche, verrous de lecture et conteneurs propres à la station d'origine, mode simulation par défaut, pas encore essayé ailleurs",
    "media-sauvegarde-github.timer": "copie hors station chiffrée des sauvegardes vers le dépôt GitHub privé du mainteneur (correctifs B 26/12) : compte et clé propres à la station d'origine",
    # releve-debrid-20261228 (28/12/2026) : lectures AllDebrid par jour et par lecteur (installé le 28/12)
    "media-debrid-releve.timer": "relevé des lectures AllDebrid toutes les 30 s (releve-debrid-20261228) : API rc du rclone lancé par Decypharr dans media-decypharr et /proc de la station d'origine, chemins du débrideur de cette station, pas encore essayé ailleurs",
    # alertes-veille-20261228 (28/12/2026) : veille de purge de la corbeille, boucles de remplacement, grosses lectures AllDebrid (installé le 28/12)
    "media-alertes-veille.timer": "alertes d'information toutes les 15 min (alertes-veille-20261228) : corbeille Radarr/Sonarr du pool WD, API des *arr et relevé AllDebrid de la station d'origine (media-debrid-releve), pas encore essayé ailleurs",
    # chaine-import-20261228 (28/12/2026) : imports bloqués par un nom de fichier illisible (PAS ENCORE INSTALLÉE : pose à faire après relecture)
    "media-import-noms-debrid.timer": "signalement toutes les 30 min des imports bloqués par un nom de fichier illisible (chaine-import-20261228) : file et historique de Radarr / Sonarr de la station d'origine, noms rendus par son débrideur, règle « jamais le Trident » propre à ses disques ; aucun import fait par l'unité (mode --signaler), pas encore essayé ailleurs",
    # alldebrid-ajout-manuel-20270102 (02/01/2027) : fichier ajouté à la main sur AllDebrid (installée le 02/01 ; épisodes : debrid-ajout-episodes-20270102)
    "media-debrid-ajout-manuel.timer": "rattache au film ou à l'épisode en attente un fichier ajouté à la main sur AllDebrid (alldebrid-ajout-manuel-20270102) : Radarr et montage de la station d'origine, import manuel « auto » d'un seul fichier reconnu ; aucune recherche, pas encore essayé ailleurs",
    # bouton-ranger-20270102 (02/01/2027) : bouton « Ranger quand même » (PAS ENCORE INSTALLÉE : debrid-ranger-installer.sh)
    "media-debrid-ranger.path": "« Ranger quand même », demandes déposées par la page : posée par scripts/debrid-ranger-installer.sh --appliquer, sur accord, jamais par le kit (retour : --retour)",
    "media-debrid-ranger.timer": "relevé toutes les 10 min des fichiers AllDebrid mis de côté (film pas sorti, copie de salle) pour le bouton « Ranger quand même » (bouton-ranger-20270102) : Radarr et montage de la station d'origine, pas encore essayé ailleurs",
    # durees-taches-20261228 (28/12/2026) : durées réelles des tâches media-* (installé le 28/12)
    "media-durees-taches.timer": "relevé des durées des tâches media-* toutes les 15 min (durees-taches-20261228) : systemctl show des unités de la station d'origine, tâches lourdes et horaires de nuit propres à cette station, pas encore essayé ailleurs",
    # chaine-nuit-perf-20261228 (28/12/2026) : ligne « Chaîne complète » du bilan du matin, boucles de redémarrage (PAS ENCORE installé le 28/12)
    "media-chaine-nuit.timer": "chaîne complète toutes les 15 min (chaine-nuit-perf-20261228) : tâches de nuit sous le verrou commun, minuteries et conteneurs de la station d'origine, relevé media-durees-taches de cette station, pas encore essayé ailleurs",
    # audits-20261227 : posée par le lot bibliotheque-reconciliation sans être classée ici, la série de nuit kit-suite était rouge (05:32)
    # menage-systeme-20261228 (28/12/2026) : ménage hebdomadaire du disque système, après le ménage fait à la main le 28/12 au matin (15 Go)
    "media-menage-systeme.timer": "ménage hebdomadaire du disque système, dimanche 13:00 (menage-systeme-20261228) : liste blanche propre à la station d'origine (worktrees de /srv/media-stack/.claude/worktrees, caches pip / apt / Playwright de root, journal persistant, cache de construction Docker), interdits écrits pour ses dossiers (/var/lib/autre-service, /home/parent, /opt/autre-service…) ; PAS ENCORE INSTALLÉE, jamais essayée ailleurs",
    # chaine-kodi-20261228 (28/12/2026) : adresses d'illustrations réparées puis rapport de cohérence station / Kodi (PAS ENCORE INSTALLÉE : accord attendu)
    "media-kodi-resumes-fr.service": "résumés d'épisodes en français repris de TMDb (kodi-resumes-fr-20261228) : box Kodi et clé TMDb de la station d'origine ; PAS ENCORE INSTALLÉE (clé TMDb absente)",
    "media-kodi-resumes-fr.timer": "résumés d'épisodes en français chaque jour à 14:20 (kodi-resumes-fr-20261228) ; PAS ENCORE INSTALLÉE (clé TMDb absente)",
    "media-kodi-coherence.timer": "cohérence station / Kodi chaque nuit à 04:52 (chaine-kodi-20261228) : box Kodi, partages Samba et disques d'archives de la station d'origine ; installée le 28/12/2026 sur la station d'origine (accord du propriétaire : le premier pas écrit des adresses d'illustrations dans la bibliothèque de la box)",
    "media-audit-fichiers.timer": "audit hebdomadaire en lecture seule des fichiers de la bibliothèque (bibliotheque-reconciliation-20261226, reprise-20261227) : PAS ENCORE INSTALLÉE même sur la station d'origine (décision de jmorin en attente) ; bâtie sur le pool WD, les liens du Trident et les chemins du débrideur de la station, jamais essayée ailleurs",
    # assistant-v102 (02/01/2027) : relevé expurgé pour l'assistant de la page (préparé, non posé)
    "media-assistant-releve.timer": "relevé expurgé pour l'assistant de la page (assistant-v102) : lit le bilan de santé, le journal des échecs et les disques de la station, écrit releve.json masqué dans config/demandes/data ; rien n'est copié ni supprimé ; pas encore essayée ailleurs",
}
UNITE_CONTROLE = """[Unit]
Description=Pile media : auto-controle de nuit du kit d'installation (installer.sh --verifier)
After=media-stack.service
OnFailure=media-notifier-echec@%n.service

[Service]
Type=oneshot
Nice=10
ExecStart=/usr/bin/python3 -I {kit}/kit.py verifier {etat}/parametres.json --nuit
TimeoutStartSec=15min
"""
MINUTERIE_CONTROLE = """[Unit]
Description=Pile media : auto-controle de nuit du kit (chaque jour 06:25)

[Timer]
OnCalendar=*-*-* 06:25:00
RandomizedDelaySec=5min
Persistent=true

[Install]
WantedBy=timers.target
"""


def voulues():
    actifs = services_actifs()
    u = list(ESSENTIEL)
    if P["minuteries"] == "complet":
        for unite, cond in COMPLET.items():
            ok_ = all({"toujours": True, "disque": P["disque_local"] == "oui", "box": bool(P["box_ip"]), "ombi": "ombi" in actifs,
                       "trailers": "trailers" in actifs, "trailarr": "trailarr" in actifs, "gros": P["profil"] == "complet", "integrite": "media-integrite.timer" in COMPLET,
                       "tv": P["tv_lg"] == "oui"}[c] for c in cond.split("+"))
            if ok_:
                u.append(unite)
    return u


def a_des_signataires(chemin):
    """Même règle que etq_signataires_valides (etiquettes.sh) : au moins une ligne de clé, hors commentaire."""
    try:
        lignes = open(chemin, encoding="utf-8").read().splitlines()
    except OSError:
        return False
    return any(re.match(r"[^#\s].* (ssh-ed25519|ssh-rsa|ecdsa-sha2-[a-z0-9-]+|sk-ssh-ed25519@openssh\.com) ", l) for l in lignes)


def cmd_minuteries():
    etat = P["etat"]; scripts = PILE + "/scripts"; dest = "/etc/systemd/system"
    # copie du kit hors du dossier de l'archive (le contrôle de nuit et mettre-a-jour.sh s'en servent)
    os.makedirs(etat + "/kit", exist_ok=True)
    for f in ("kit.py", "installer.sh", "mettre-a-jour.sh", "diagnostic.sh", "etiquettes.sh", "signataires-autorises", "maison.env", "secrets-maison.env"):
        if os.path.exists(os.path.join(P["kit"], f)) and os.path.abspath(P["kit"]) != os.path.abspath(etat + "/kit"):
            # kit-signature-20261224 : une liste de clés DÉJÀ en place ne se remplace que par une version signée (mettre-a-jour.sh),
            # jamais par le dossier d'où l'on relance l'installateur (un vieux dossier la viderait et bloquerait les mises à jour)
            if f == "signataires-autorises" and a_des_signataires(etat + "/kit/" + f):
                continue
            shutil.copy2(os.path.join(P["kit"], f), etat + "/kit/" + f)
    # outils apparus dans une version récente du kit : repris de la copie de référence s'ils manquent (mise à jour depuis
    # une version qui ne les connaissait pas encore : son mettre-a-jour.sh ne recopiait que installer.sh, kit.py et lui-même)
    for f in ("diagnostic.sh", "etiquettes.sh"):
        src = os.path.join(etat, "source", "installation", "serveur", f)
        if not os.path.exists(os.path.join(etat, "kit", f)) and os.path.exists(src):
            shutil.copy2(src, os.path.join(etat, "kit", f)); os.chmod(os.path.join(etat, "kit", f), 0o755)
    for f in ("maison.env", "secrets-maison.env"):
        if os.path.exists(etat + "/kit/" + f):
            os.chmod(etat + "/kit/" + f, 0o600)
    unites = voulues()
    a_poser = []
    for u in unites:
        a_poser.append(u)
        if u.endswith((".timer", ".path")):
            a_poser.append(u.rsplit(".", 1)[0] + ".service")
    poses, absents, dossiers = [], [], set()
    for u in a_poser:
        src = os.path.join(scripts, u)
        if not os.path.isfile(src):
            absents.append(u); continue
        shutil.copy2(src, os.path.join(dest, u)); os.chmod(os.path.join(dest, u), 0o644); poses.append(u)
        if os.path.isdir(src + ".d"):
            shutil.rmtree(os.path.join(dest, u + ".d"), ignore_errors=True)
            shutil.copytree(src + ".d", os.path.join(dest, u + ".d"))
        for f in [src] + ([os.path.join(src + ".d", x) for x in os.listdir(src + ".d")] if os.path.isdir(src + ".d") else []):
            for m in re.finditer(r"^ReadWritePaths=(.*)$", open(f, encoding="utf-8").read(), re.M):
                for p in m.group(1).split():
                    p = p.lstrip("-+")
                    if p.startswith(("/var/lib/media-", PILE + "/sauvegardes", PILE + "/plan", PILE + "/config/", PILE + "/cache")) and "*" not in p:
                        dossiers.add(p)
    for u, quand in HORAIRES_MAISON.items():
        if u in poses:
            os.makedirs(os.path.join(dest, u + ".d"), exist_ok=True)
            open(os.path.join(dest, u + ".d", "20-maison.conf"), "w").write(
                "# installation/serveur/kit.py : horaire de cette maison\n[Timer]\nOnCalendar=\nOnCalendar=%s\n" % quand)
    open(dest + "/media-kit-controle.service", "w").write(UNITE_CONTROLE.format(kit=etat + "/kit", etat=etat))
    open(dest + "/media-kit-controle.timer", "w").write(MINUTERIE_CONTROLE)
    poses += ["media-kit-controle.service", "media-kit-controle.timer"]; unites.append("media-kit-controle.timer")
    # dossiers d'état attendus par le bac à sable des unités (ProtectSystem=strict : ils doivent exister avant le lancement)
    for d in sorted(dossiers):
        if not os.path.splitext(d)[1]:
            os.makedirs(d, exist_ok=True)
    with open(etat + "/unites.txt", "a") as f:
        for u in poses:
            f.write(os.path.join(dest, u) + "\n")
    sh("systemctl", "daemon-reload")
    r = sh("systemd-analyze", "verify", *[os.path.join(dest, u) for u in poses if "@" not in u], verifier=False, delai=120)
    erreurs = [l for l in (r.stderr or "").splitlines() if "media" in l and not re.search(r"Unknown key|is not executable|ignoring|is marked", l)]
    # unités d'un jeu précédent (passage de « complet » à « essentiel », box retirée...) : désactivées
    for u in sorted({os.path.basename(l.strip()) for l in open(etat + "/unites.txt")} if os.path.exists(etat + "/unites.txt") else set()):
        if u.endswith((".timer", ".path")) and u not in unites and u != "media-kit-controle.timer":
            if sh("systemctl", "is-enabled", "--quiet", u, verifier=False).returncode == 0:
                sh("systemctl", "disable", "--now", u, verifier=False); info("désactivée (hors du jeu « %s ») : %s" % (P["minuteries"], u))
    actives = []
    for u in unites:
        if u.endswith((".timer", ".path")):   # environnement-20261225 : media-mobile-worker retirée (conversion allégée, accord jmorin 25/12)
            if sh("systemctl", "enable", "--now", u, verifier=False).returncode == 0:
                actives.append(u)
            else:
                ko("activation impossible : %s" % u)
    ok("unités posées : %d (jeu « %s »), minuteries / chemins activés : %d" % (len(poses), P["minuteries"], len(actives)))
    if "media-bazarr-synchro-lot.timer" in actives and not os.path.exists(PILE + "/config/integrite/etat.json"):
        sh("systemctl", "start", "--no-block", "media-integrite.service", verifier=False)   # premier état d'intégrité, lu par bazarr-synchro-lot
    if absents:
        info("absentes de la source (ignorées) : %s" % ", ".join(absents))
    if erreurs:
        for l in erreurs[:10]:
            info("systemd-analyze : " + l[:200])


# ---------------------------------------------------------------------------------------------------------------- verifier
class Bilan:
    def __init__(self):
        self.lignes, self.ko, self.afaire = [], 0, []
    def ok(self, m): self.lignes.append(("OK", m)); ok(m)
    def ko_(self, m): self.lignes.append(("KO", m)); self.ko += 1; ko(m)
    def todo(self, m): self.lignes.append(("À FAIRE", m)); self.afaire.append(m); afaire(m)
    def test(self, cond, m_ok, m_ko):
        (self.ok if cond else self.ko_)(m_ok if cond else m_ko)
        return cond


def port_ouvert(h, p, delai=4):
    try:
        socket.create_connection((h, p), timeout=delai).close(); return True
    except OSError:
        return False


def pret_a_recevoir(a, m):
    """Liste de ce qui manque pour qu'une demande aboutisse (vide = prêt). Chaque ligne dit quoi faire, en clair."""
    manque = []
    cle = m.get("ALLDEBRID_API_KEY", "")
    if not cle:
        manque.append("pas de clé de débrideur : créer un compte PAYANT sur alldebrid.com, copier la clé (Mon compte > Clés API) dans "
                      "DEBRIDEUR_CLE_API de secrets-maison.env, puis : sudo ./installer.sh --appliquer")
    else:
        try:
            try:
                d = http("https://api.alldebrid.com/v4/user", entetes={"Authorization": "Bearer " + cle, "User-Agent": "kit-pile-media"}, delai=20)[1]
            except urllib.error.HTTPError as e:   # clé refusée : réponse JSON avec un code HTTP d'erreur
                d = json.loads(e.read() or b"{}")
            d = d if isinstance(d, dict) else {}
            code = (d.get("error") or {}).get("code", "?")
            if d.get("status") == "success":
                if not d.get("data", {}).get("user", {}).get("isPremium"):
                    manque.append("le compte du débrideur n'est pas payant (premium) : sans abonnement actif, aucun film n'arrive")
            elif code == "AUTH_BLOCKED":
                manque.append("le débrideur bloque la clé (nouvelle adresse) : cliquer sur le lien du courriel envoyé par AllDebrid, puis sudo ./installer.sh --verifier")
            else:
                manque.append("le débrideur refuse la clé (%s) : la recopier depuis alldebrid.com (Mon compte > Clés API) dans secrets-maison.env, "
                              "puis sudo ./installer.sh --appliquer" % code)
        except Exception as e:
            manque.append("débrideur injoignable pour l'instant (%s) : réessayer plus tard (sudo ./installer.sh --verifier)" % type(e).__name__)
    k = {"X-Api-Key": a.get("PROWLARR_API_KEY", "")}
    try:
        idx = [i for i in http("http://127.0.0.1:9696/api/v1/indexer", entetes=k, delai=30)[1] if i.get("enable")]
    except Exception:
        idx = None
    if idx is None:
        manque.append("Prowlarr ne répond pas : voir les lignes KO ci-dessus")
    elif not idx:
        manque.append("aucun indexeur : en ajouter au moins un dans Prowlarr (http://%s:9696 > Indexeurs > Ajouter un indexeur ; voir LISEZMOI.md, « Avant de commencer »)" % P["serveur_ip"])
    else:
        try:
            s, r = http("http://127.0.0.1:9696/api/v1/indexer/testall", methode="POST", entetes=k, delai=120)
            bons = [x for x in (r or []) if x.get("isValid")]
            if not bons:
                manque.append("aucun des %d indexeur(s) ne répond au test : vérifier l'identifiant ou la clé de chacun dans Prowlarr (bouton Test)" % len(idx))
            else:
                s, res = http("http://127.0.0.1:9696/api/v1/search?" + urllib.parse.urlencode({"query": "1080p", "type": "search", "limit": 20}), entetes=k, delai=120)
                if not res:
                    manque.append("%d indexeur(s) répondent, mais une recherche d'essai (« 1080p ») ne renvoie rien : indexeur vide ou mal réglé" % len(bons))
        except Exception as e:
            manque.append("test des indexeurs impossible (%s) : réessayer plus tard" % type(e).__name__)
    return manque


def cmd_verifier(nuit=False):
    b = Bilan()
    a, m, j = lire_env("apps.env"), lire_env("media.env"), lire_env("jetons-kit.env")
    ip = P["serveur_ip"]
    # 0. l'adresse du serveur n'a pas changé (bail DHCP non réservé : la pile ne démarre plus, la box ne trouve plus rien)
    adresses = sh("ip", "-4", "-o", "addr", "show", verifier=False).stdout
    if not re.search(r"\binet %s/" % re.escape(ip), adresses):
        b.ko_("l'adresse du serveur a changé : la pile attend %s, que le serveur n'a plus. Réserver %s pour ce serveur dans la box Internet "
              "(bail DHCP fixe) puis redémarrer le serveur ; sinon mettre la nouvelle adresse dans SERVEUR_IP (maison.env) et relancer installer.sh --appliquer" % (ip, ip))
    # 1. conteneurs
    try:
        actifs = services_actifs()
    except Exception as e:
        b.ko_("docker compose inutilisable : %s" % e); actifs = set()
    etat = {}
    for l in sh("docker", "ps", "-a", "--filter", "label=com.docker.compose.project=media", "--format", "{{.Label \"com.docker.compose.service\"}}\t{{.State}}\t{{.Status}}", verifier=False).stdout.splitlines():
        s, st, stat = (l.split("\t") + ["", ""])[:3]; etat[s] = (st, stat)
    mauvais = [s for s in sorted(actifs) if etat.get(s, ("absent",))[0] != "running" or "unhealthy" in etat.get(s, ("", ""))[1] or "starting" in etat.get(s, ("", ""))[1]]
    b.test(not mauvais and actifs, "conteneurs : %d/%d en marche et sains (profil %s)" % (len(actifs), len(actifs), P["profil"]),
           "conteneurs en défaut : %s" % ", ".join("%s (%s)" % (s, etat.get(s, ("absent", ""))[1] or "absent") for s in mauvais))
    ouverts = [x for x in sh("docker", "ps", "--filter", "label=com.docker.compose.project=media", "--format", "{{.Ports}}", verifier=False).stdout.split(",") if "0.0.0.0:" in x or ":::" in x]
    b.test(not ouverts, "aucun port publié sur toutes les interfaces (seulement %s et 127.0.0.1)" % ip, "ports publiés sur 0.0.0.0 : %s" % ouverts)
    # 2. ports du réseau de la maison
    ports = {"page 8480": 8480, "page HTTPS 8484": 8484, "ntfy 2586": 2586, "Homepage 3010": 3010, "Radarr 7878": 7878, "Sonarr 8989": 8989,
             "Prowlarr 9696": 9696, "Bazarr 6767": 6767, "Samba %d" % P["samba_port"]: P["samba_port"], "lecture de secours 8481": 8481}
    if "ombi" in actifs: ports["Ombi 3579"] = 3579
    fermes = [n for n, p in ports.items() if not port_ouvert(ip, p)]
    b.test(not fermes, "ports joignables sur %s : %s" % (ip, ", ".join(ports)), "ports fermés sur %s : %s" % (ip, ", ".join(fermes)))
    # 3. applications
    def api(port, ver, cle, chemin):
        return http("http://127.0.0.1:%d/api/%s%s" % (port, ver, chemin), entetes={"X-Api-Key": cle}, delai=30)[1]
    try:
        for nom, port, racine, profil in (("Radarr", 7878, "/data/library/movies", profils_demandes()[0]), ("Sonarr", 8989, "/data/library/tv", profils_demandes()[1])):
            k = a["%s_API_KEY" % nom.upper()]
            rf = api(port, "v3", k, "/rootfolder"); dl = api(port, "v3", k, "/downloadclient"); qp = [p["name"] for p in api(port, "v3", k, "/qualityprofile")]
            wh = [n["name"] for n in api(port, "v3", k, "/notification")]
            b.test(any(r["path"].rstrip("/") == racine and r.get("accessible") for r in rf) and any(d["name"].startswith("Decypharr") for d in dl) and profil in qp
                   and "demandes" in wh and "ntfy" in wh,
                   "%s : dossier racine accessible, client Decypharr, %d profils de qualité (dont « %s »), webhook de la page, ntfy" % (nom, len(qp), profil),
                   "%s incomplet : racine %s, client %s, profil « %s » %s, webhook %s, ntfy %s" % (nom, [r["path"] for r in rf], [d["name"] for d in dl], profil, profil in qp, "demandes" in wh, "ntfy" in wh))
        pa = api(9696, "v1", a["PROWLARR_API_KEY"], "/applications"); idx = api(9696, "v1", a["PROWLARR_API_KEY"], "/indexer")
        b.test(len(pa) >= 2, "Prowlarr : %d applications liées" % len(pa), "Prowlarr : applications non liées")
        if not [i for i in idx if i.get("enable")]:
            b.todo("indexeurs : aucun dans Prowlarr (http://%s:9696 > Indexeurs > Ajouter ; ou TORRENTLEECH_*/C411_CLE_API dans secrets-maison.env)" % ip)
        else:
            b.ok("Prowlarr : %d indexeur(s) actif(s)" % len([i for i in idx if i.get("enable")]))
    except Exception as e:
        b.ko_("API Radarr/Sonarr/Prowlarr : %s" % str(e)[:200])
    try:
        h = {"X-API-KEY": a.get("BAZARR_API_KEY", "")}
        s = http("http://127.0.0.1:6767/api/system/settings", entetes=h, delai=30)[1]
        pr = http("http://127.0.0.1:6767/api/system/languages/profiles", entetes=h, delai=30)[1]
        b.test(s["general"]["use_radarr"] and s["general"]["use_sonarr"] and len(pr) == 5, "Bazarr : lié à Radarr et Sonarr, 5 profils de langue",
               "Bazarr : liaisons ou profils absents")
        if "opensubtitlescom" not in s["general"].get("enabled_providers", []):
            b.todo("sous-titres : créer un compte gratuit opensubtitles.com et l'ajouter dans Bazarr > Réglages > Fournisseurs (meilleure couverture)")
    except Exception as e:
        b.ko_("API Bazarr : %s" % str(e)[:200])
    # 4. page « Mes demandes » (HTTP et HTTPS avec l'autorité de la maison), lecture de secours
    try:
        b.test(http("http://%s:8480/health" % ip, delai=15)[0] == 200, "page « Mes demandes » : http://%s:8480 répond" % ip, "page 8480 : réponse anormale")
        ctx = ssl.create_default_context(cafile=SECRETS + "/tls/ca.crt")
        b.test(http("https://%s:8484/health" % ip, delai=15, contexte=ctx)[0] == 200, "page HTTPS https://%s:8484 : certificat de la maison valide" % ip, "page 8484 : réponse anormale")
        r = urllib.request.urlopen("http://%s:8480/ca-maison.crt" % ip, timeout=15)
        b.test(r.status == 200 and b"BEGIN CERTIFICATE" in r.read(4096), "certificat des téléphones téléchargeable : http://%s:8480/ca-maison.crt" % ip,
               "http://%s:8480/ca-maison.crt ne sert pas le certificat" % ip)
    except Exception as e:
        b.ko_("page « Mes demandes » : %s" % str(e)[:200])
    # 5. ntfy : envoi authentifié accepté, lecture anonyme refusée
    try:
        if nuit:   # la nuit : jeton contrôlé par une lecture du sujet, sans message
            st = http("http://127.0.0.1:2586/%s/json?poll=1&since=1m" % a["NTFY_TOPIC"], entetes={"Authorization": "Bearer " + a["NTFY_TOKEN"]}, delai=15)[0]
        else:
            r = urllib.request.Request("http://127.0.0.1:2586/%s" % a["NTFY_TOPIC"], data="Auto-contrôle de l'installation : tout ce qui est automatique est vérifié.".encode(),
                                       method="POST", headers={"Authorization": "Bearer " + a["NTFY_TOKEN"], "Title": "Auto-controle", "Priority": "1"})
            with urllib.request.urlopen(r, timeout=15) as f:
                st = f.status
        try:
            http("http://127.0.0.1:2586/%s/json?poll=1" % a["NTFY_TOPIC"], delai=10); anon = True
        except urllib.error.HTTPError as e:
            anon = e.code not in (401, 403)
        b.test(st == 200 and not anon, "ntfy : envoi avec jeton accepté%s, lecture anonyme refusée" % ("" if nuit else " (message « Auto-controle » envoyé)"), "ntfy : envoi %s, lecture anonyme %s" % (st, "permise" if anon else "refusée"))
    except Exception as e:
        b.ko_("ntfy : %s" % str(e)[:200])
    # 6. minuteries
    unites = []
    if os.path.exists(P["etat"] + "/unites.txt"):
        unites = sorted({os.path.basename(l.strip()) for l in open(P["etat"] + "/unites.txt") if l.strip().endswith((".timer", ".path"))})
        attendues = set(voulues()) | {"media-kit-controle.timer"}
        unites = [u for u in unites if u in attendues]   # les unités d'un jeu précédent sont désactivées volontairement
    inactives = [u for u in unites if sh("systemctl", "is-active", u, verifier=False).stdout.strip() != "active"]
    echouees = [l.split()[0] for l in sh("systemctl", "list-units", "--failed", "--plain", "--no-legend", "media-*", verifier=False).stdout.splitlines() if l.strip()]
    echouees = [u for u in echouees if u != "media-kit-controle.service"]
    b.test(unites and not inactives, "minuteries actives : %d (jeu « %s »)" % (len(unites), P["minuteries"]), "minuteries inactives : %s" % (", ".join(inactives) or "aucune posée"))
    b.test(not echouees, "aucune unité media-* en échec", "unités en échec : %s (journalctl -u <unité>)" % ", ".join(echouees))
    # 7. sauvegarde
    arch = sorted([f for f in os.listdir("/var/lib/media-sauvegardes") if f.endswith(".tar.zst.gpg")]) if os.path.isdir("/var/lib/media-sauvegardes") else []
    if arch:
        age = (time.time() - os.path.getmtime("/var/lib/media-sauvegardes/" + arch[-1])) / 3600
        b.test(age < 30, "sauvegarde chiffrée : %s (%.0f h)" % (arch[-1], age), "dernière sauvegarde trop ancienne : %.0f h" % age)
    else:
        b.ko_("aucune sauvegarde dans /var/lib/media-sauvegardes")
    if not os.path.exists("/var/lib/media-bilan/cle-sauvegarde-hors-station.ok"):
        b.todo("clé des sauvegardes à mettre à l'abri HORS du serveur : sudo ./installer.sh --identifiants l'affiche (ligne « Clé de chiffrement des sauvegardes ») ; "
               "la recopier dans le gestionnaire de mots de passe, puis : sudo touch /var/lib/media-bilan/cle-sauvegarde-hors-station.ok")
    # 8. mémoire
    mem = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo") if l.split(":")[0] in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree")}
    dispo = mem["MemAvailable"] // 1024; swap = (mem["SwapTotal"] - mem["SwapFree"]) // 1024
    b.test(dispo > 300, "mémoire : %d Mo disponibles sur %d, échange utilisé %d Mo" % (dispo, mem["MemTotal"] // 1024, swap), "mémoire trop juste : %d Mo disponibles" % dispo)
    # 8 bis. kit-suite-20261224 : profils du foyer (page), bilan par profil, profil de décodage de la chaîne son
    try:
        pr = [p for p in http("http://127.0.0.1:8480/w/profils", delai=15)[1].get("profils") or [] if p.get("id")]
        b.test(bool(pr), "profils du foyer : %s" % ", ".join(p.get("nom") or p["id"] for p in pr), "profils du foyer : registre vide")
    except Exception as e:
        b.ko_("profils du foyer : la page ne donne pas ses profils (%s)" % type(e).__name__)
    if not os.path.exists(PILE + "/config/bilan-profils.json"):
        b.todo("bilan du matin par profil pas encore en place : sudo ./installer.sh --appliquer (étape des réglages par API) le pose")
    try:
        ch = json.load(open(PILE + "/" + CHAINE, encoding="utf-8"))
        vides = [k for k in ("lecteur", "tv", "barre") if not (ch.get("chaine") or {}).get(k)]
        if vides:
            b.todo("chaîne home cinéma à décrire (%s) : CHAINE_LECTEUR / CHAINE_TV / CHAINE_BARRE dans maison.env, ou directement le fichier "
                   "%s/%s (guide : installation/GUIDE-HOME-CINEMA.md)" % (", ".join({"tv": "téléviseur"}.get(k, k) for k in vides), PILE, CHAINE))
        else:
            b.ok("chaîne home cinéma décrite : %s ; %s ; %s" % (ch["chaine"]["lecteur"], ch["chaine"]["tv"], ch["chaine"]["barre"]))
    except (OSError, ValueError):
        b.todo("profil de la chaîne home cinéma absent (%s) : relancer sudo ./installer.sh --appliquer" % CHAINE)
    # 9. ce qui reste à faire par un humain
    if not m.get("ALLDEBRID_API_KEY"):
        b.todo("débrideur : saisir DEBRIDEUR_CLE_API dans secrets-maison.env puis sudo ./installer.sh --appliquer (sans lui, aucun téléchargement)")
    if not P["box_ip"]:
        b.todo("box : renseigner BOX_IP dans maison.env puis relancer --appliquer ; installer le kit de la box (installation/box/)")
    b.todo("téléphone : application ntfy (serveur http://%s:2586, sujet %s, compte « %s », mot de passe : sudo ./installer.sh --identifiants)" % (ip, a.get("NTFY_TOPIC"), a.get("NTFY_TEL_USER")))
    b.todo("téléphone : ouvrir http://%s:8480/ca-maison.crt sur le téléphone et installer ce certificat (LISEZMOI.md, étape 6) : il sert à la page HTTPS https://%s:8484 (micro, page installée)" % (ip, ip))
    # 10. « installé » n'est pas « prêt à recevoir un film » (audit produit C37, 23/12/2026) : débrideur, indexeur qui répond, recherche d'essai.
    # Pas la nuit : une recherche consomme le quota des indexeurs.
    pret = None if nuit else pret_a_recevoir(a, m)
    # résumé : d'abord « installé », puis « prêt à recevoir un film » (dernière chose lue)
    print()
    if b.ko:
        print("   RÉSULTAT : %d point(s) KO, %d point(s) OK, %d chose(s) à faire par un humain." % (b.ko, len(b.lignes) - b.ko - len(b.afaire), len(b.afaire)))
    else:
        print("   RÉSULTAT : VERT — tout ce qui est automatique fonctionne (%d contrôles). Reste à faire par un humain : %d point(s), listés « À FAIRE »." % (len(b.lignes) - len(b.afaire), len(b.afaire)))
    if pret is not None:
        if not pret:
            print("   PRÊT À RECEVOIR UN FILM : OUI — clé du débrideur acceptée, indexeur(s) qui répondent, une recherche d'essai renvoie des résultats.")
        else:
            print("   PRÊT À RECEVOIR UN FILM : NON — installé, mais une demande n'aboutirait pas encore. À faire, dans l'ordre :")
            for l in pret:
                print("      - " + l)
            print("     Ensuite : sudo ./installer.sh --verifier (guide : LISEZMOI.md, « Avant de commencer » et étape 6).")
    os.makedirs("/var/lib/media-kit-controle", exist_ok=True)
    json.dump({"date": time.strftime("%Y-%m-%d %H:%M:%S"), "ko": b.ko, "lignes": b.lignes, "pret": pret}, open("/var/lib/media-kit-controle/dernier.json", "w"), ensure_ascii=False, indent=1)
    return 1 if b.ko else 0


# ---------------------------------------------------------------------------------------------------------------- principal
def main(a):
    if len(a) < 3:
        print(__doc__); return 2
    charger(a[2])
    c = a[1]
    if c == "poser": cmd_poser(a[3], a[4])
    elif c == "fichiers": cmd_fichiers()
    elif c == "images": cmd_images()
    elif c == "ntfy": cmd_ntfy()
    elif c == "deriver": cmd_deriver()
    elif c == "applications": cmd_applications()
    elif c == "minuteries": cmd_minuteries()
    elif c == "verifier": return cmd_verifier("--nuit" in a)
    else:
        print(__doc__); return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except (RuntimeError, OSError, subprocess.SubprocessError, KeyError, StopIteration) as e:
        print("   ÉCHEC   %s : %s" % (type(e).__name__, str(e)[:600]), flush=True)
        sys.exit(1)
