#!/usr/bin/env python3
"""migration.py : outils de migrer.sh (déménagement d'une pile EXISTANTE vers une nouvelle machine). Bibliothèque standard seulement.

  empreinte  <racine-pile> <sortie.json> [--manifeste FICHIER] [--vivant]
        Empreinte de la pile : films et séries (nombres + empreinte des listes TMDb / TVDB), profils de qualité, formats,
        indexeurs, clients, dossiers racine, profils de langue Bazarr, réglages Recyclarr, données de la page « Mes demandes »,
        ntfy, Homepage, Ombi, fichiers de secrets (empreintes seulement), services du compose, et unités systemd :
          - depuis le MANIFESTE de l'archive (--manifeste) : liste et état des unités de la machine d'origine ;
          - --vivant : état réel des unités sur cette machine (systemctl) et preuve par les API (Radarr, Sonarr, Prowlarr).
        Les bases sont ouvertes en LECTURE SEULE (sqlite mode=ro). Aucune valeur de secret n'est lue pour être affichée :
        seules des empreintes sha256 sont écrites (fichier 600).
  comparer   <origine.json> <arrivee.json> [--titre-origine T] [--titre-arrivee T] [--a-blanc | --sans-unites | --unites-seulement]
        Liste TOUS les écarts, classés : ÉCART (à regarder), ATTENDU (volontaire : adaptation à la machine, minuterie
        désactivée exprès), VIVANT (donnée qui change seule pendant la vie de la pile). Code 0 si aucun ÉCART.
  adapter-unites <dossier-unites> <liste-des-fichiers-posés>
        Rend facultatifs (préfixe « - ») les chemins des directives InaccessiblePaths / ReadWritePaths / ReadOnlyPaths / ExecPaths
        des unités posées : un chemin propre à l'ancienne machine n'existe pas ici et ferait échouer l'unité (226/NAMESPACE).
        Écrit la liste des dossiers ReadWritePaths= à créer.
  unites-manifeste <MANIFESTE.txt>
        Affiche « nom état » des unités de la machine d'origine (lu dans le MANIFESTE de l'archive).
"""
import hashlib, json, os, re, sqlite3, subprocess, sys, urllib.request, xml.etree.ElementTree as ET

# Minuteries et services liés au MATÉRIEL de la machine d'origine : posés mais laissés désactivés sur la nouvelle machine
# (raison affichée ; --garder-tout dans migrer.sh les active quand même). Tout le reste est réactivé à l'identique.
DESACTIVEES_EXPRES = {
    "media-ata5-veille.service": "règle la veille d'un port SATA précis (ata5) de l'ancienne machine : sur une autre carte mère, ce port est un autre disque",
    "media-ecoute-langues.timer": "écoute des pistes audio par le service vocal LOCAL de l'ancienne machine (127.0.0.1:8181), absent ici",
    # nuc-v102 : la traduction des sous-titres passe par le relais Lingarr -> Ollama (qwen4:35b-a3b, GPU de la station d'origine, 12 Go de VRAM exigés) ;
    # sans Ollama ni carte, le relais et les passages de nuit/jour échoueraient chaque soir (alerte ntfy). --garder-tout les réactive.
    "media-lingarr-relais.service": "relais Lingarr -> Ollama (modèle et GPU de la station d'origine) : sans Ollama sur la nouvelle machine, il échouerait en boucle",
    "media-st-traduire.timer": "traduction de nuit des sous-titres par Ollama (qwen4 sur le GPU de la station d'origine), absent ici",
    "media-st-traduire-jour.timer": "traduction de jour des sous-titres par Ollama (qwen4 sur le GPU de la station d'origine), absent ici",
}
# Données qui changent seules quand la pile tourne (jamais un écart de restauration)
VIVANTES = re.compile(r"^(ntfy\.cache|demandes\.data\.(dispo|hote|visionnage|sorties|ia-tv|vus-appliquer|notes-synchro|mobile)|"
                      r"radarr\.(commands|scheduled)|sonarr\.(commands|scheduled)|prowlarr\.(commands|scheduled)|unites\.actives)")


def h(x):
    return hashlib.sha256(x if isinstance(x, bytes) else json.dumps(x, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()[:16]


def base(f):
    if not os.path.isfile(f):
        return None
    c = sqlite3.connect("file:%s?mode=ro" % f, uri=True, timeout=20)
    c.row_factory = sqlite3.Row
    return c


def lignes(c, sql):
    try:
        return [dict(r) for r in c.execute(sql)]
    except sqlite3.Error as e:
        return [{"erreur": str(e)[:60]}]


def tables(c):
    return [t for (t,) in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name")]


def sans(d, *cles):
    return {k: v for k, v in d.items() if k not in cles}


def arr(E, nom, f, genre):
    c = base(f)
    if not c:
        E[nom + ".base"] = "absente"; return
    try:
        if genre == "radarr":
            ids = sorted(r["TmdbId"] for r in lignes(c, "select m.TmdbId from Movies f join MovieMetadata m on m.Id=f.MovieMetadataId") if "TmdbId" in r)
            E["radarr.films"] = len(ids); E["radarr.films.empreinte"] = h(ids)
            E["radarr.films_avec_fichier"] = lignes(c, "select count(*) n from Movies where MovieFileId>0")[0].get("n")
            E["radarr.films_surveilles"] = lignes(c, "select count(*) n from Movies where Monitored=1")[0].get("n")
            E["radarr.fichiers"] = lignes(c, "select count(*) n from MovieFiles")[0].get("n")
        else:
            ids = sorted(r["TvdbId"] for r in lignes(c, "select TvdbId from Series") if "TvdbId" in r)
            E["sonarr.series"] = len(ids); E["sonarr.series.empreinte"] = h(ids)
            E["sonarr.episodes"] = lignes(c, "select count(*) n from Episodes")[0].get("n")
            E["sonarr.episodes_avec_fichier"] = lignes(c, "select count(*) n from Episodes where EpisodeFileId>0")[0].get("n")
            E["sonarr.fichiers"] = lignes(c, "select count(*) n from EpisodeFiles")[0].get("n")
        for t, cles in (("QualityProfiles", "Name"), ("CustomFormats", "Name"), ("Indexers", "Name"), ("DownloadClients", "Name"),
                        ("RootFolders", "Path"), ("Tags", "Label"), ("Notifications", "Name"), ("ImportLists", "Name"),
                        ("DelayProfiles", "Id"), ("ReleaseProfiles", "Id"), ("QualityDefinitions", "Id"), ("AutoTagging", "Name"),
                        ("NamingConfig", "Id"), ("RemotePathMappings", "Id"), ("Metadata", "Id")):
            rs = lignes(c, 'select * from "%s"' % t)
            if rs and "erreur" in rs[0]:
                continue
            noms = sorted(str(r.get(cles)) for r in rs)
            E["%s.%s" % (genre, t)] = len(rs)
            E["%s.%s.noms" % (genre, t)] = h(noms)
            E["%s.%s.contenu" % (genre, t)] = h(sorted((sans(r, "Id") for r in rs), key=lambda r: json.dumps(r, sort_keys=True, default=str)))
        cfg = {r["Key"]: r["Value"] for r in lignes(c, "select Key, Value from Config") if "Key" in r}
        E[genre + ".Config.contenu"] = h(cfg)
    finally:
        c.close()


def prowlarr(E, f):
    c = base(f)
    if not c:
        E["prowlarr.base"] = "absente"; return
    try:
        ix = lignes(c, "select Name, Implementation, Enable, Priority, Settings, Tags, AppProfileId from Indexers")
        E["prowlarr.indexeurs"] = len(ix); E["prowlarr.indexeurs_actifs"] = sum(1 for r in ix if r.get("Enable"))
        E["prowlarr.indexeurs.noms"] = h(sorted(str(r.get("Name")) for r in ix)); E["prowlarr.indexeurs.contenu"] = h(sorted(ix, key=lambda r: str(r.get("Name"))))
        for t in ("Applications", "AppSyncProfiles", "IndexerProxies", "Tags", "Notifications", "DownloadClients"):
            rs = lignes(c, 'select * from "%s"' % t)
            if rs and "erreur" in rs[0]:
                continue
            E["prowlarr.%s" % t] = len(rs); E["prowlarr.%s.contenu" % t] = h(sorted((sans(r, "Id") for r in rs), key=lambda r: json.dumps(r, sort_keys=True, default=str)))
    finally:
        c.close()


def bazarr(E, racine):
    c = base(racine + "/config/bazarr/db/bazarr.db")
    if not c:
        E["bazarr.base"] = "absente"; return
    try:
        p = lignes(c, "select * from table_languages_profiles")
        E["bazarr.profils_langue"] = len(p); E["bazarr.profils_langue.contenu"] = h(sorted(p, key=lambda r: str(r.get("profileId"))))
        E["bazarr.langues_actives"] = h(sorted(r.get("code2") for r in lignes(c, "select code2 from table_settings_languages where enabled=1")))
        for t in ("table_movies", "table_shows", "table_episodes"):
            E["bazarr." + t] = lignes(c, 'select count(*) n from "%s"' % t)[0].get("n")
        E["bazarr.films.profils"] = h(sorted((r.get("tmdbId"), r.get("profileId")) for r in lignes(c, "select tmdbId, profileId from table_movies")))
        E["bazarr.series.profils"] = h(sorted((r.get("tvdbId"), r.get("profileId")) for r in lignes(c, "select tvdbId, profileId from table_shows")))
    finally:
        c.close()


def fichiers(E, cle, dossier, exclure=re.compile(r"(^|/)(logs?|cache|resources|repositories|state|Logs|backup)(/|$)|\.(log|lock|pid)$")):
    if not os.path.isdir(dossier):
        E[cle] = "absent"; return
    d = {}
    for r, ds, fs in os.walk(dossier):
        ds[:] = sorted(x for x in ds if not exclure.search(os.path.relpath(os.path.join(r, x), dossier)))
        for f in sorted(fs):
            rel = os.path.relpath(os.path.join(r, f), dossier)
            if exclure.search(rel) or f.endswith(("-wal", "-shm")):
                continue
            try:
                d[rel] = h(open(os.path.join(r, f), "rb").read())
            except OSError:
                pass
    E[cle] = h(d); E[cle + ".nombre"] = len(d)
    return d


def demandes(E, racine):
    D = racine + "/config/demandes/data"
    for r, ds, fs in os.walk(D):
        ds.sort()
        for f in sorted(fs):
            p = os.path.join(r, f); rel = os.path.relpath(p, D).replace("/", ".")
            if f.endswith(".db"):
                c = base(p)
                if not c:
                    continue
                try:
                    for t in tables(c):
                        rs = lignes(c, 'select * from "%s"' % t)
                        E["demandes.data.%s.%s" % (rel, t)] = len(rs)
                        E["demandes.data.%s.%s.contenu" % (rel, t)] = h(sorted(rs, key=lambda x: json.dumps(x, sort_keys=True, default=str)))
                finally:
                    c.close()
            elif f.endswith(".json") and os.path.getsize(p) < 50 * 1024 * 1024:
                try:
                    E["demandes.data.%s" % rel] = h(json.load(open(p, encoding="utf-8")))
                except (ValueError, OSError):
                    E["demandes.data.%s" % rel] = "illisible"


def divers(E, racine):
    cfg = racine + "/config"
    for nom, f, ts in (("ntfy.auth", "ntfy/auth.db", ("user", "user_access", "user_token")), ("ombi", "ombi/Ombi.db", ("MovieRequests", "TvRequests", "ChildRequests", "AspNetUsers", "Issues")),
                       ("ntfy.cache", "ntfy/cache.db", ("messages",))):
        c = base(os.path.join(cfg, f))
        if not c:
            continue
        try:
            for t in ts:
                rs = lignes(c, 'select * from "%s"' % t)
                if rs and "erreur" in rs[0]:
                    continue
                E["%s.%s" % (nom, t)] = len(rs)
                if nom != "ntfy.cache":
                    # Ombi note la dernière connexion de son compte de service à chaque démarrage : colonnes vivantes, hors empreinte
                    rs = [sans(r, "LastLoggedIn", "ConcurrencyStamp", "SecurityStamp") for r in rs] if t == "AspNetUsers" else rs
                    E["%s.%s.contenu" % (nom, t)] = h(sorted(rs, key=lambda x: json.dumps(x, sort_keys=True, default=str)))
        finally:
            c.close()
    fichiers(E, "recyclarr.reglages", cfg + "/recyclarr")
    fichiers(E, "homepage.reglages", cfg + "/homepage", re.compile(r"(^|/)logs(/|$)"))
    fichiers(E, "qualite.etat", cfg + "/qualite")
    # secrets : NOMS et empreintes seulement (aucune valeur)
    s = fichiers(E, "secrets", racine + "/secrets") or {}
    E["secrets.noms"] = sorted(s)
    for k, v in s.items():
        E["secrets.fichier." + k] = v
    # compose : services et images
    try:
        t = open(racine + "/compose.yaml", encoding="utf-8").read()
        E["compose.empreinte"] = h(t.encode())
        E["compose.images"] = sorted(set(re.findall(r"^\s+image:\s*(\S+)", t, re.M)))
    except OSError:
        E["compose.empreinte"] = "absent"
    try:
        env = {l.split("=", 1)[0]: l.split("=", 1)[1].strip() for l in open(racine + "/.env", encoding="utf-8") if re.match(r"^[A-Z_]+=", l)}
        for k in ("LAN_IP", "PUID", "PGID", "TZ", "LIBRARY_ROOT", "DEBRID_MOUNT"):
            E[".env." + k] = env.get(k, "-")
    except OSError:
        pass


def unites_manifeste(chemin):
    u, dedans = {}, False
    for l in open(chemin, encoding="utf-8"):
        if l.startswith("== "):
            dedans = l.startswith("== unités")
            continue
        p = l.split()
        if dedans and len(p) == 2:
            u[p[0]] = p[1]
    return u


def unites_vivantes():
    r = subprocess.run(["systemctl", "list-unit-files", "--no-legend", "--no-pager", "media-*", "media.slice", "prive-*", "hors-site-*"], capture_output=True, text=True)
    u = {}
    for l in r.stdout.splitlines():
        p = l.split()
        if len(p) >= 2:
            u[p[0]] = p[1]
    r = subprocess.run(["systemctl", "list-units", "--no-legend", "--no-pager", "--plain", "--state=active", "media-*.timer", "media-*.path", "prive-*.timer"], capture_output=True, text=True)
    actives = sorted(l.split()[0] for l in r.stdout.splitlines() if l.strip())
    return u, actives


def cle_api(racine, app):
    # la clé effective vient de secrets/<app>.env (variable <APP>__AUTH__APIKEY, prioritaire) ; sinon config.xml
    try:
        for l in open("%s/secrets/%s.env" % (racine, app), encoding="utf-8"):
            if l.startswith("%s__AUTH__APIKEY=" % app.upper()):
                return l.split("=", 1)[1].strip().strip("'\"")
    except OSError:
        pass
    try:
        return ET.parse("%s/config/%s/config.xml" % (racine, app)).getroot().findtext("ApiKey") or ""
    except (OSError, ET.ParseError):
        return ""


def api(E, racine):
    """Preuve que les applications SERVENT les données restaurées (et pas seulement que les bases sont là)."""
    for app, port, chemin, champ in (("radarr", 7878, "/api/v3/movie", "tmdbId"), ("sonarr", 8989, "/api/v3/series", "tvdbId"), ("prowlarr", 9696, "/api/v1/indexer", "name")):
        k = cle_api(racine, app)
        try:
            q = urllib.request.Request("http://127.0.0.1:%d%s" % (port, chemin), headers={"X-Api-Key": k})
            j = json.load(urllib.request.urlopen(q, timeout=120))
            vals = sorted((x.get(champ) if champ != "name" else str(x.get(champ))) for x in j)
            E["api.%s.nombre" % app] = len(vals); E["api.%s.empreinte" % app] = h(vals)
        except Exception as e:
            E["api.%s.nombre" % app] = "injoignable (%s)" % type(e).__name__


def cmd_empreinte(racine, sortie, manifeste=None, vivant=False):
    E = {}
    arr(E, "radarr", racine + "/config/radarr/radarr.db", "radarr")
    arr(E, "sonarr", racine + "/config/sonarr/sonarr.db", "sonarr")
    prowlarr(E, racine + "/config/prowlarr/prowlarr.db")
    bazarr(E, racine)
    demandes(E, racine)
    divers(E, racine)
    if manifeste and os.path.isfile(manifeste):
        E["unites"] = unites_manifeste(manifeste)
    if vivant:
        u, actives = unites_vivantes()
        E["unites"] = u; E["unites.actives"] = actives
        api(E, racine)
    fd = os.open(sortie, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(E, f, indent=1, sort_keys=True, ensure_ascii=False)
    print("   empreinte : %d mesures, %d unités -> %s" % (len(E), len(E.get("unites", {})), sortie))


def cmd_comparer(fo, fa, to="origine", ta="arrivée", blanc=False, unites_seules=False, sans_unites=False):
    O = json.load(open(fo, encoding="utf-8")); A = json.load(open(fa, encoding="utf-8"))
    ecarts, attendus, vivants, egaux = [], [], [], 0
    # 1. preuve par les API (arrivée) contre les bases de l'origine
    for app, cle in ([] if unites_seules else (("radarr", "radarr.films.empreinte"), ("sonarr", "sonarr.series.empreinte"))):
        if "api.%s.empreinte" % app in A:
            if A["api.%s.empreinte" % app] == O.get(cle):
                egaux += 1
            else:
                ecarts.append(("api." + app, "%s %s" % (O.get(cle.replace(".empreinte", "")), O.get(cle)), "%s %s" % (A.get("api.%s.nombre" % app), A.get("api.%s.empreinte" % app)),
                               "l'API de %s ne sert pas la même liste que la base de l'%s" % (app, to)))
        elif str(A.get("api.%s.nombre" % app, "")).startswith("injoignable"):
            ecarts.append(("api." + app, "-", A["api.%s.nombre" % app], "%s ne répond pas" % app))
    # 2. mesures
    for k in ([] if unites_seules else sorted(set(O) | set(A))):
        if k in ("unites", "unites.actives") or k.startswith("api."):
            continue
        o, a = O.get(k, "-"), A.get(k, "-")
        if o == a:
            egaux += 1; continue
        ligne = (k, json.dumps(o, ensure_ascii=False)[:40], json.dumps(a, ensure_ascii=False)[:40])
        if k == ".env.LAN_IP":
            attendus.append(ligne + ("adresse adaptée à la machine (migrer.sh)",))
        elif VIVANTES.match(k):
            vivants.append(ligne + ("donnée vivante",))
        elif re.match(r"^(radarr|sonarr)\.Tags(\.|$)", k) and isinstance(o, int) and isinstance(a, int) and a < o:
            attendus.append(ligne + ("ménage interne au premier démarrage (étiquettes inutilisées effacées par la tâche Housekeeping, en retard de plus de 24 h)",))
        elif re.match(r"^(radarr|sonarr)\.Tags\.(noms|contenu)$", k) and isinstance(O.get(k.rsplit(".", 1)[0]), int) and isinstance(A.get(k.rsplit(".", 1)[0]), int) \
                and A[k.rsplit(".", 1)[0]] < O[k.rsplit(".", 1)[0]]:
            attendus.append(ligne + ("idem : étiquettes inutilisées effacées au démarrage",))
        elif k.startswith("secrets.fichier."):
            ecarts.append((k, "empreinte", "différente", "fichier de secrets différent"))
        else:
            ecarts.append(ligne + ("",))
    # 3. unités, nom par nom
    uo, ua = ({}, {}) if sans_unites else (O.get("unites") or {}, A.get("unites") or {})
    if sans_unites:
        pass
    elif uo and ua:
        for n in sorted(set(uo) | set(ua)):
            eo, ea = uo.get(n, "absente"), ua.get(n, "absente")
            if eo == ea:
                egaux += 1
            elif n in DESACTIVEES_EXPRES and ea in ("disabled", "absente") and eo == "enabled":
                attendus.append(("unité " + n, eo, ea, "désactivée exprès : " + DESACTIVEES_EXPRES[n]))
            elif blanc and eo == "enabled" and ea == "disabled":
                attendus.append(("unité " + n, eo, ea, "répétition : posée, activée seulement le jour J"))
            elif n.startswith("media-migration") or n == "media-kit-controle.timer":
                attendus.append(("unité " + n, eo, ea, "unité propre à l'outil de migration"))
            else:
                ecarts.append(("unité " + n, eo, ea, "état d'activation différent" if "absente" not in (eo, ea) else ("absente de l'" + (ta if ea == "absente" else to))))
    elif not ua:
        ecarts.append(("unités", "%d" % len(uo), "non relevées", ""))
    print("\n   Contrôle d'équivalence : %s  ->  %s" % (to, ta))
    print("   %d mesures identiques ; %d écart(s) ; %d différence(s) attendue(s) ; %d donnée(s) vivante(s)" % (egaux, len(ecarts), len(attendus), len(vivants)))
    for titre, l in (("ÉCART", ecarts), ("ATTENDU", attendus), ("VIVANT", vivants)):
        for k, o, a, pourquoi in l:
            print("   %-8s %-58s %s : %-18s %s : %-18s %s" % (titre, k[:58], to[:8], str(o)[:18], ta[:8], str(a)[:18], pourquoi))
    return 1 if ecarts else 0


CHEMINS = re.compile(r"^((?:InaccessiblePaths|ReadWritePaths|ReadOnlyPaths|ExecPaths|NoExecPaths)=)(.*)$", re.M)


def cmd_adapter_unites(dossier, liste, sortie_dossiers):
    n, rw = 0, set()
    for rel in [l.strip() for l in open(liste, encoding="utf-8") if l.strip()]:
        p = os.path.join(dossier, rel)
        if not os.path.isfile(p) or os.path.islink(p):
            continue
        try:
            t = open(p, encoding="utf-8").read()
        except UnicodeDecodeError:
            continue
        for m in re.finditer(r"^ReadWritePaths=(.*)$", t, re.M):
            rw.update(x.lstrip("-+") for x in m.group(1).split())
        t2 = CHEMINS.sub(lambda m: m.group(1) + " ".join(x if x[:1] in "-+" else "-" + x for x in m.group(2).split()), t)
        if t2 != t:
            open(p + ".migration", "w", encoding="utf-8").write(t2); os.chmod(p + ".migration", os.stat(p).st_mode & 0o777)
            os.replace(p + ".migration", p); n += 1
    open(sortie_dossiers, "w", encoding="utf-8").write("".join(x + "\n" for x in sorted(rw) if x.startswith("/")))
    print("   unités : %d fichier(s) adaptés (chemins de l'ancienne machine rendus facultatifs)" % n)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["empreinte"] and len(a) >= 3:
        m = a[a.index("--manifeste") + 1] if "--manifeste" in a else None
        cmd_empreinte(a[1], a[2], m, "--vivant" in a)
    elif a[:1] == ["comparer"] and len(a) >= 3:
        to = a[a.index("--titre-origine") + 1] if "--titre-origine" in a else "origine"
        ta = a[a.index("--titre-arrivee") + 1] if "--titre-arrivee" in a else "arrivée"
        sys.exit(cmd_comparer(a[1], a[2], to, ta, "--a-blanc" in a, "--unites-seulement" in a, "--sans-unites" in a))
    elif a[:1] == ["adapter-unites"] and len(a) == 4:
        cmd_adapter_unites(*a[1:])
    elif a[:1] == ["unites-manifeste"] and len(a) == 2:
        for k, v in sorted(unites_manifeste(a[1]).items()):
            print(k, v)
    elif a[:1] == ["desactivees-expres"]:
        for k, v in DESACTIVEES_EXPRES.items():
            print(k)
    else:
        sys.exit(__doc__)
