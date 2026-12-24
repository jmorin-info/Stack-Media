#!/usr/bin/env python3
"""Ombi (Médiathèque, port 3579) : réglages « portail propre et pertinent » du 18/12/2026. Idempotent, aucun secret affiché.
  --simuler   : montre ce qui serait changé (aucune écriture)
  --appliquer : réglages ci-dessous + compte « enfants » (créé ou remis en conformité)
  --retour    : remet les réglages sauvegardés avant le chantier (sauvegardes/portails-20261218/ombi/reglages-ombi.avant.json),
                supprime le compte « enfants » et les catégories de signalement créées. Le front (thème, JS) se retire à part :
                voir plan/portails-20261218/ombi.md.
Réglages appliqués :
  - nouveaux comptes : pays de streaming FR (au lieu de US), droits par défaut « demander film / série » ;
  - filtres TMDb de Découvrir : séries « Actualités, Talk-show, Téléréalité, Feuilleton » masquées ; langues d'origine
    limitées (voir LANGUES) pour ne plus voir de titres turcs/thaïs/hindis en tête des listes (la RECHERCHE n'est pas filtrée) ;
  - Sonarr : profil des animés japonais « Anime VO (MULTi/VOSTFR) », dossier /data/library/tv, étiquette « anime »
    (cohérent avec l'attribution automatique de media-demandes) ;
  - signalements (Issues) activés, catégories en français (mauvaise langue, sous-titres, qualité, autre) ;
  - modèles ntfy entièrement en français (demandes, signalements) ;
  - compte « enfants » : NON administrateur, demandes soumises à l'approbation de parent, quota hebdomadaire,
    langue fr, pays FR, profils MULTi (piste VF incluse) ; code d'accès dans secrets/ombi-enfants.env (600, généré si absent).
    Le filtrage « animation / familial / tous publics » est fait par scripts/ombi-enfants.py (minuteur media-ombi-enfants).
Secrets lus dans secrets/apps.env et secrets/ombi-enfants.env, jamais affichés."""
import json, os, secrets, sys, urllib.request, urllib.error
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = "/srv/media-stack"
ENV = PILE + "/secrets/apps.env"
ENV_ENFANTS = PILE + "/secrets/ombi-enfants.env"
SAUVEGARDE = PILE + "/sauvegardes/portails-20261218/ombi/reglages-ombi.avant.json"
OMBI = "http://127.0.0.1:3579"
ENFANT = "enfants"
QUOTA_FILMS, QUOTA_EPISODES, QUOTA_TYPE = 3, 30, 1          # par semaine (RequestLimitType : 0 jour, 1 semaine, 2 mois)
PROFIL_ENFANTS_RADARR, PROFIL_ENFANTS_SONARR = "Animation MULTi", "Animation MULTi"   # MULTi = VF + VO ; VF seule tolérée
PROFIL_ANIME_SONARR = "Anime VO (MULTi/VOSTFR)"
RACINE_FILMS, RACINE_SERIES = "/data/library/movies", "/data/library/tv"
TV_GENRES_EXCLUS = [10763, 10764, 10766, 10767]             # Actualités, Téléréalité, Feuilleton, Talk-show
LANGUES = ["fr", "en", "ja", "ko", "es", "it", "de", "da", "sv", "no", "nb", "fi", "nl", "pt", "zh", "cn", "is", "pl"]
CATEGORIES = ["Mauvaise langue (VF / VO)", "Sous-titres absents ou décalés", "Qualité image ou son", "Autre problème"]
MODELES = {   # type de notification Ombi -> (sujet, message, actif). Sujet « topic » ntfy : media (lu sur le téléphone de parent).
    # Utiles : nouvelle demande (à approuver pour « enfants »), refus, échec d'envoi vers Radarr/Sonarr, signalements.
    # Coupés : « approuvée » (c'est parent qui approuve), « disponible » / « partiellement disponible » (doublon : media-demandes
    # envoie déjà « Disponible » avec l'affiche et les boutons Garder/Supprimer), suppression de demande, signalement en cours/supprimé.
    # Rappel : Ombi n'envoie RIEN pour les demandes d'un administrateur (parent) ; seules celles d'« enfants » produisent ces messages.
    0: ("{ApplicationName} : demande de {UserName}, {Title}",
        "{UserName} a demandé « {Title} » ({Year}). À approuver ou refuser dans la Médiathèque > Demandes.", True),
    3: ("{ApplicationName} : demande approuvée, {Title}", "« {Title} » est approuvé et part vers Radarr/Sonarr (profil choisi automatiquement).", False),
    2: ("{ApplicationName} : {Title} est disponible", "« {Title} » est disponible dans la bibliothèque (Kodi).", False),
    12: ("{ApplicationName} : {Title} partiellement disponible", "Une partie de « {Title} » est disponible dans la bibliothèque.", False),
    6: ("{ApplicationName} : demande refusée, {Title}", "La demande « {Title} » de {UserName} a été refusée (motif visible dans la Médiathèque > Demandes).", True),
    14: ("{ApplicationName} : demande supprimée, {Title}", "La demande « {Title} » a été supprimée.", False),
    7: ("{ApplicationName} : envoi en attente, {Title}", "« {Title} » (demandé par {UserName}) n'a pas pu être envoyé à Radarr/Sonarr ; Ombi réessaiera automatiquement.", True),
    1: ("{ApplicationName} : signalement sur {Title}", "{UserName} signale un problème sur « {Title} » : {IssueCategory}, {IssueSubject}. {IssueDescription}", True),
    10: ("{ApplicationName} : nouveau commentaire, {IssueSubject}", "Nouveau commentaire sur le signalement « {IssueSubject} » : {NewIssueComment}", True),
    15: ("{ApplicationName} : signalement en cours, {Title}", "Le signalement sur « {Title} » est en cours de traitement.", False),
    9: ("{ApplicationName} : signalement résolu, {Title}", "Le signalement sur « {Title} » est résolu.", True),
    16: ("{ApplicationName} : signalement supprimé, {Title}", "Le signalement sur « {Title} » a été supprimé.", False),
}
THEME = PILE + "/scripts/ombi-theme.css"


def lan_ip():
    for l in open(PILE + "/.env"):
        if l.startswith("LAN_IP="): return l.split("=", 1)[1].strip().strip('"')
    return "10.0.0.10"


def lire_env(chemin):
    return lc.lire_env(chemin)   # lib_commun (audit 22/12, migration progressive)


def http(base, chemin, methode="GET", corps=None, entetes=None):
    h = {"Content-Type": "application/json", "Accept": "application/json"}; h.update(entetes or {})
    r = urllib.request.Request(base + chemin, method=methode, data=None if corps is None else json.dumps(corps).encode(), headers=h)
    try:
        with urllib.request.urlopen(r, timeout=60) as f:
            t = f.read()
            try: return f.status, json.loads(t) if t else None
            except ValueError: return f.status, t.decode("utf8", "replace")
    except urllib.error.HTTPError as e:
        t = e.read()[:400].decode("utf8", "replace")
        try: return e.code, json.loads(t)
        except ValueError: return e.code, t


class Ombi:
    def __init__(self, env):
        st, r = http(OMBI, "/api/v1/token", "POST", {"username": env["MEDIA_WEB_USER"], "password": env["MEDIA_WEB_PASSWORD"], "rememberMe": False})
        if st != 200: raise SystemExit("connexion à Ombi impossible (HTTP %s)" % st)
        self.h = {"Authorization": "Bearer " + r["access_token"]}

    def __call__(self, m, c, b=None, attendu=True):
        st, r = http(OMBI, "/api/v1/" + c, m, b, self.h)
        if attendu and st >= 300: raise SystemExit("ERREUR HTTP %s sur %s %s : %s" % (st, m, c, str(r)[:200]))
        return r


def arr(env, port, cle, c):
    st, r = http("http://127.0.0.1:%d" % port, "/api/v3/" + c, "GET", None, {"X-Api-Key": env[cle]})
    if st != 200: raise SystemExit("ERREUR %s sur :%d/%s" % (st, port, c))
    return r


def ecrire_secret(chemin, contenu):
    fd = os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: f.write(contenu)
    os.chmod(chemin, 0o600)


def code_enfants(simul):
    e = lire_env(ENV_ENFANTS)
    if e.get("OMBI_ENFANTS_CODE"): return e["OMBI_ENFANTS_CODE"], False
    if simul: return None, True
    code = "%04d" % secrets.randbelow(10000)
    ecrire_secret(ENV_ENFANTS, "# Ombi (Médiathèque) : code d'accès du compte « enfants » (créé le 18/12/2026 par scripts/ombi-portail.py)\n"
                  "OMBI_ENFANTS_USER=%s\nOMBI_ENFANTS_CODE=%s\n" % (ENFANT, code))
    return code, True


def changer(nom, actuel, voulu, simul, ecrire):
    diff = {k: (actuel.get(k), v) for k, v in voulu.items() if actuel.get(k) != v}
    if not diff:
        print("  %-22s conforme" % nom); return False
    print("  %-22s %s" % (nom, "; ".join("%s : %s -> %s" % (k, json.dumps(a, ensure_ascii=False)[:60], json.dumps(b, ensure_ascii=False)[:60]) for k, (a, b) in diff.items())))
    if not simul:
        nouveau = dict(actuel); nouveau.update(voulu); ecrire(nouveau)
    return True


def appliquer(env, o, simul):
    # 1. Nouveaux comptes
    um = o("GET", "Settings/UserManagement")
    changer("Comptes (défauts)", um, {"defaultStreamingCountry": "FR", "defaultRoles": ["RequestMovie", "RequestTv"]}, simul,
            lambda n: o("POST", "Settings/UserManagement", n))
    # 2. Filtres TMDb de Découvrir
    tm = o("GET", "Settings/themoviedb")
    changer("Filtres TMDb", tm, {"showAdultMovies": False, "excludedTvGenreIds": TV_GENRES_EXCLUS, "originalLanguages": LANGUES}, simul,
            lambda n: o("POST", "Settings/themoviedb", n))
    # 3. Sonarr : animés
    ps = {p["name"]: p["id"] for p in arr(env, 8989, "SONARR_API_KEY", "qualityprofile")}
    rs = {r["path"]: r["id"] for r in arr(env, 8989, "SONARR_API_KEY", "rootfolder")}
    tg = {t["label"]: t["id"] for t in arr(env, 8989, "SONARR_API_KEY", "tag")}
    so = o("GET", "Settings/Sonarr")
    voulu = {"qualityProfileAnime": str(ps[PROFIL_ANIME_SONARR]), "rootPathAnime": str(rs[RACINE_SERIES])}
    if "anime" in tg: voulu["animeTag"] = tg["anime"]
    changer("Sonarr (animés)", so, voulu, simul, lambda n: o("POST", "Settings/Sonarr", n))
    # 4. Signalements
    iss = o("GET", "Settings/Issues")
    changer("Signalements", iss, {"enabled": True, "enableInProgress": True, "deleteIssues": True, "daysAfterResolvedToDelete": 30}, simul,
            lambda n: o("POST", "Settings/Issues", n))
    cats = [c["value"] for c in (o("GET", "Issues/categories") or [])]
    for c in CATEGORIES:
        if c not in cats:
            print("  catégorie de signalement à créer : %s" % c)
            if not simul: o("POST", "Issues/categories", {"value": c})
    # 5. Modèles ntfy en français
    n = o("GET", "Settings/notifications/ntfy")
    a_changer = [t for t in n["notificationTemplates"] if t["notificationType"] in MODELES and
                 (t["subject"], t["message"], t["enabled"]) != MODELES[t["notificationType"]]]
    print("  %-22s %s" % ("Modèles ntfy", "conformes" if not a_changer else "%d modèle(s) à traduire / activer / couper : types %s" % (len(a_changer), sorted(t["notificationType"] for t in a_changer))))
    if a_changer and not simul:
        for t in n["notificationTemplates"]:
            if t["notificationType"] in MODELES:
                t["subject"], t["message"], t["enabled"] = MODELES[t["notificationType"]]
        o("POST", "Settings/notifications/ntfy", n)
    # 6. Personnalisation : thème (CSS natif d'Ombi), entrée de menu « Mes demandes » (lien de don personnalisé détourné,
    #    libellé traduit par config/ombi-init/10-pwa.sh), titres disponibles laissés visibles dans Découvrir.
    cu = o("GET", "Settings/customization")
    css = open(THEME, encoding="utf-8").read()
    changer("Personnalisation", cu, {"customCss": css, "enableCustomDonations": True, "customDonationUrl": "http://%s:8480/" % lan_ip(),
                                     "customDonationMessage": "Suivi des téléchargements (nouvel onglet)", "hideAvailableFromDiscover": False,
                                     "applicationName": "Médiathèque"}, simul, lambda n: o("POST", "Settings/customization", n))
    # 7. Compte « enfants »
    pr = {p["name"]: p["id"] for p in arr(env, 7878, "RADARR_API_KEY", "qualityprofile")}
    rr = {r["path"]: r["id"] for r in arr(env, 7878, "RADARR_API_KEY", "rootfolder")}
    users = o("GET", "Identity/Users")
    u = next((x for x in users if x["userName"].lower() == ENFANT), None)
    code, nouveau_code = code_enfants(simul)
    roles = {"RequestMovie", "RequestTv", "ManageOwnRequests"}
    qp = {"radarrQualityProfile": pr[PROFIL_ENFANTS_RADARR], "radarrRootPath": rr[RACINE_FILMS],
          "sonarrQualityProfile": ps[PROFIL_ENFANTS_SONARR], "sonarrRootPath": rs[RACINE_SERIES],
          "sonarrQualityProfileAnime": ps[PROFIL_ENFANTS_SONARR], "sonarrRootPathAnime": rs[RACINE_SERIES]}
    if u is None:
        print("  compte « %s » à créer (non administrateur, approbation par parent, %d films + %d épisodes / semaine, code %s)" %
              (ENFANT, QUOTA_FILMS, QUOTA_EPISODES, "généré dans secrets/ombi-enfants.env" if nouveau_code else "repris de secrets/ombi-enfants.env"))
        if simul: return
        modele = dict(users[0])     # parent : sert de gabarit de structure (claims complets)
        claims = [{"value": c["value"], "enabled": c["value"] in roles} for c in modele["claims"]]
        corps = {"userName": ENFANT, "alias": "Enfants", "password": code, "emailAddress": "enfants@mediatheque.lan", "userType": 1,
                 "claims": claims, "movieRequestLimit": QUOTA_FILMS, "episodeRequestLimit": QUOTA_EPISODES, "musicRequestLimit": 0,
                 "movieRequestLimitType": QUOTA_TYPE, "episodeRequestLimitType": QUOTA_TYPE, "musicRequestLimitType": QUOTA_TYPE,
                 "language": "fr", "streamingCountry": "FR", "userQualityProfiles": dict(qp)}
        r = o("POST", "Identity", corps, attendu=False)
        if not (isinstance(r, dict) and r.get("successful")):
            raise SystemExit("création du compte « %s » refusée : %s" % (ENFANT, (r or {}).get("errors") if isinstance(r, dict) else str(r)[:200]))
        users = o("GET", "Identity/Users")
        u = next(x for x in users if x["userName"].lower() == ENFANT)
        print("  compte « %s » créé" % ENFANT)
    # remise en conformité (droits, quotas, langue, profils)
    voulu_claims = {c["value"]: (c["value"] in roles) for c in u["claims"]}
    ecarts = [c["value"] for c in u["claims"] if c["enabled"] != voulu_claims[c["value"]]]
    uqp = u.get("userQualityProfiles") or {}
    ecarts += [k for k, v in qp.items() if uqp.get(k) != v]
    for k, v in (("movieRequestLimit", QUOTA_FILMS), ("episodeRequestLimit", QUOTA_EPISODES), ("movieRequestLimitType", QUOTA_TYPE),
                 ("episodeRequestLimitType", QUOTA_TYPE), ("language", "fr"), ("streamingCountry", "FR")):
        if u.get(k) != v: ecarts.append(k)
    if not ecarts:
        print("  compte « %s »        conforme (non admin, approbation parent, quotas, fr/FR, profils MULTi)" % ENFANT)
    else:
        print("  compte « %s » : à corriger : %s" % (ENFANT, ", ".join(ecarts)))
        if not simul:
            for c in u["claims"]: c["enabled"] = voulu_claims[c["value"]]
            u.update(movieRequestLimit=QUOTA_FILMS, episodeRequestLimit=QUOTA_EPISODES, movieRequestLimitType=QUOTA_TYPE,
                     episodeRequestLimitType=QUOTA_TYPE, language="fr", streamingCountry="FR")
            u["userQualityProfiles"] = dict(uqp, **qp); u["userQualityProfiles"]["userId"] = u["id"]
            r = o("PUT", "Identity", u, attendu=False)
            if isinstance(r, dict) and r.get("errors"): raise SystemExit("mise à jour de « %s » refusée : %s" % (ENFANT, r["errors"]))
            # les profils qualité par compte passent par une route dédiée selon les versions : contrôle après coup
            u2 = next(x for x in o("GET", "Identity/Users") if x["userName"].lower() == ENFANT)
            reste = [k for k, v in qp.items() if (u2.get("userQualityProfiles") or {}).get(k) != v]
            print("  compte « %s » mis à jour%s" % (ENFANT, "" if not reste else " (profils non pris : %s)" % ", ".join(reste)))
            if u2.get("language") != "fr" and code:
                # la langue d'interface ne se règle que par le compte lui-même (POST Identity/language) : connexion avec son code
                st, r = http(OMBI, "/api/v1/token", "POST", {"username": ENFANT, "password": code, "rememberMe": False})
                if st != 200: raise SystemExit("connexion du compte « %s » avec son code impossible (HTTP %s)" % (ENFANT, st))
                st, _ = http(OMBI, "/api/v1/Identity/language", "POST", {"lang": "fr"}, {"Authorization": "Bearer " + r["access_token"]})
                print("  compte « %s » : connexion avec le code OK, langue d'interface fr (HTTP %s)" % (ENFANT, st))


def retour(env, o):
    if not os.path.exists(SAUVEGARDE): raise SystemExit("sauvegarde absente : %s" % SAUVEGARDE)
    s = json.load(open(SAUVEGARDE))
    for cle in ("Settings/UserManagement", "Settings/themoviedb", "Settings/Issues", "Settings/LandingPage", "Settings/customization"):
        o("POST", cle, s[cle]); print("  %s : restauré" % cle)
    # ntfy : seuls les modèles reviennent ; la connexion (serveur, sujet, jeton) reste celle d'aujourd'hui (jeton éventuellement renouvelé)
    n = o("GET", "Settings/notifications/ntfy"); n["notificationTemplates"] = s["Settings/notifications/ntfy"]["notificationTemplates"]
    o("POST", "Settings/notifications/ntfy", n); print("  Settings/notifications/ntfy (modèles) : restauré")
    so = o("GET", "Settings/Sonarr")
    for k in ("qualityProfileAnime", "rootPathAnime", "animeTag"): so[k] = s["Settings/Sonarr"].get(k)
    o("POST", "Settings/Sonarr", so); print("  Settings/Sonarr (animés) : restauré")
    avant = {c["value"] for c in s.get("Issues/categories") or []}
    for c in o("GET", "Issues/categories") or []:
        if c["value"] not in avant and c["value"] in CATEGORIES:
            o("DELETE", "Issues/categories/%d" % c["id"], attendu=False); print("  catégorie supprimée : %s" % c["value"])
    u = next((x for x in o("GET", "Identity/Users") if x["userName"].lower() == ENFANT), None)
    if u:
        o("DELETE", "Identity/%s" % u["id"], attendu=False); print("  compte « %s » supprimé" % ENFANT)
    print("  (secrets/ombi-enfants.env conservé ; à supprimer à la main si voulu)")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : ombi-portail.py --simuler|--appliquer|--retour", file=sys.stderr); return 2
    env = lire_env(ENV); o = Ombi(env)
    print("Ombi : %s" % {"--simuler": "simulation (rien écrit)", "--appliquer": "application", "--retour": "retour arrière"}[sys.argv[1]])
    if sys.argv[1] == "--retour": retour(env, o)
    else: appliquer(env, o, sys.argv[1] == "--simuler")
    return 0


if __name__ == "__main__":
    sys.exit(main())
