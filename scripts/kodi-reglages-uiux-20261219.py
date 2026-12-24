#!/usr/bin/env python3
"""kodi-reglages-uiux-20261219.py : réglages OBJECTIFS de l'analyse UI/UX du 19/12 (plan/am6b/ANALYSE-UIUX-20261219.md § 4),
seulement ceux qui ne relèvent pas d'un choix de goût de jmorin. Lancé par l'orchestrateur, jamais par une minuterie.

  kodi-reglages-uiux-20261219.py --simuler                 lit la box (aucune écriture, aucun verrou) et liste les écarts
  kodi-reglages-uiux-20261219.py --appliquer [--attendre MIN]
                                                           corrige les seuls écarts, sous KODI-VERROU, état d'origine sauvé avant
  kodi-reglages-uiux-20261219.py --retour [DOSSIER] [--forcer]
                                                           remet chaque valeur d'avant (dernier dossier de sauvegarde par défaut) ;
                                                           une valeur changée depuis par quelqu'un d'autre est laissée (sauf --forcer)

Cibles (valeur actuelle relue sur la box à chaque passage ; une cible déjà conforme n'est pas touchée) :
  1. Analyse n° 4, partie objective : videolibrary.showemptytvshows = false
     - profil home : JSON-RPC Settings.SetSettingValue (profil chargé) ;
     - profil Enfants (jamais ouvert ici) : ligne de profiles/enfants/guisettings.xml (Kodi ne relit ce fichier qu'à l'ouverture
       du profil et n'y écrit pas tant que home est chargé ; même méthode que les sous-titres du 19/12, CONFIG § 43).
     Non inclus : showunwatchedplots (choix de jmorin).
  2. Analyse n° 5, Up Next (service.upnext, profil home) : customAutoPlayTime = true et durées « secondes avant la fin » par
     taille d'épisode (XS ≤ 10 min, S ≤ 20, M ≤ 40, L ≤ 60, XL > 60 ; api.py notification_time). Méthode du § 16.2 de
     CONFIG-APPLIQUEE : add-on DÉSACTIVÉ (Addons.SetAddonEnabled), settings.xml réécrit, add-on RÉACTIVÉ, puis relu.
     Valeurs : celles posées le 19/12 au matin, qui sont aussi celles de l'analyse pour L (15 / 40 / 60 / 75 / 90 s) ; le
     script ne fait que les CONTRÔLER (déjà conformes sur la box).
     Option NON appliquée (non validée par jmorin) : L = 30 s. Les génériques mesurés (config/demandes/data/reperes.db, 19/12)
     des séries de 40 à 60 min durent 33 à 45 s (Stargate Atlantis 33, Lost 35-41, Castle 38-39, Dr House 43-45, 4 séries) :
     à 75 s, la fenêtre couvre les 30 à 40 dernières secondes de l'épisode. Voir la fiche DEPLOIEMENT-UIUX-20261219-reglages-kodi.md.
  3. Analyse n° 1 (« string.isequal(system.profilename,home ») : RIEN à régler ici. Ces erreurs venaient d'une sonde de
     diagnostic par XBMC.GetInfoBooleans du 19/12 09:49 (« home+ », test de l'opérateur + pour le logo MGM+), pas d'un fichier
     de réglage ni du skin ; absentes de kodi.log et kodi.old.log depuis 10:27.

Garde-fous : hôte CoreELEC vérifié (hostname + os-release), profil chargé = home, aucune lecture (Player.GetActivePlayers vide),
personne ne navigue depuis 120 s, KODI-VERROU absent puis pris (O_EXCL) pendant l'écriture seulement et rendu en sortie
(SIGTERM compris). Copie datée avant écriture : station sauvegardes/uiux-20261219/reglages-kodi/<TS>/ (etat-avant.json + fichiers
entiers), box /storage/backup-claude-<TS>-uiux-reglages/. Aucun ReloadSkin, aucun buildtemplate, aucun redémarrage de Kodi,
aucune commande CEC, aucun changement de profil. Secrets lus dans secrets/*.env, jamais affichés ni passés en argument.
Codes de sortie : 0 fait ou rien à faire, 1 erreur (ou panne une fois l'écriture commencée : état à contrôler), 2 usage,
3 reporté (verrou, lecture, navigation, box injoignable, y compris tombée après la vérification tant que rien n'est écrit)."""
import base64, json, os, re, subprocess, sys, tempfile, time, urllib.request

PILE = "/srv/media-stack"
sys.path.insert(0, PILE + "/scripts")
import verrous  # noqa: E402

VERROU = PILE + "/KODI-VERROU"
PORTEUR = "kodi-reglages-uiux"
SAUV = PILE + "/sauvegardes/uiux-20261219/reglages-kodi"
P_HOME = "/storage/.kodi/userdata/profiles/home"
P_ENF = "/storage/.kodi/userdata/profiles/enfants"
UPNEXT = "service.upnext"
F_UPNEXT = P_HOME + "/addon_data/service.upnext/settings.xml"
F_GUI_ENF = P_ENF + "/guisettings.xml"

# (identifiant, type, détails). type « kodi » : Settings.*SettingValue (profil chargé) ; « ligne » : ligne <setting id=…> d'un
# fichier qu'aucun Kodi n'écrit en ce moment ; « addon » : ligne du settings.xml d'un add-on de service (méthode § 16.2).
CIBLES = [
    ("home.showemptytvshows", "kodi", {"reglage": "videolibrary.showemptytvshows", "valeur": False}),
    ("enfants.showemptytvshows", "ligne", {"fichier": F_GUI_ENF, "cle": "videolibrary.showemptytvshows", "valeur": "false"}),
    ("upnext.customAutoPlayTime", "addon", {"addon": UPNEXT, "fichier": F_UPNEXT, "cle": "customAutoPlayTime", "valeur": "true"}),
    ("upnext.autoPlayTimeXS", "addon", {"addon": UPNEXT, "fichier": F_UPNEXT, "cle": "autoPlayTimeXS", "valeur": "15"}),
    ("upnext.autoPlayTimeS", "addon", {"addon": UPNEXT, "fichier": F_UPNEXT, "cle": "autoPlayTimeS", "valeur": "40"}),
    ("upnext.autoPlayTimeM", "addon", {"addon": UPNEXT, "fichier": F_UPNEXT, "cle": "autoPlayTimeM", "valeur": "60"}),
    ("upnext.autoPlayTimeL", "addon", {"addon": UPNEXT, "fichier": F_UPNEXT, "cle": "autoPlayTimeL", "valeur": "75"}),   # 30 : option non validée
    ("upnext.autoPlayTimeXL", "addon", {"addon": UPNEXT, "fichier": F_UPNEXT, "cle": "autoPlayTimeXL", "valeur": "90"}),
]


class Reporte(Exception):
    """Condition passagère (verrou, lecture, navigation, box injoignable) : rien n'est écrit, code 3."""


ETAT = {"ecriture": False}   # vrai dès qu'un réglage a pu être touché (Settings.Set…, désactivation d'add-on, écriture de fichier)


def joignable():
    """Après une erreur : la box répond-elle encore (Kodi ET SSH) ? Sert à distinguer « box tombée » (report) d'une vraie erreur."""
    try:
        rpc("JSONRPC.Ping", delai=8)
        ssh("true", delai=20)
        return True
    except Exception:
        return False


def log(m):
    print(m, flush=True)


def env(f, k):
    for l in open("%s/secrets/%s" % (PILE, f), encoding="utf-8"):
        if l.startswith(k + "="):
            return l.split("=", 1)[1].strip().strip("\"'")
    sys.exit("secret manquant : " + k)


# ---------------------------------------------------------------- accès box (remplaçables par le banc d'essai)
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); import lib_commun as lc
def rpc(methode, params=None, delai=20):
    return lc.kodi_rpc(methode, params, timeout=delai)      # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire, erreurs claires


def ssh(commande, entree=None, delai=60):
    """Une commande sur la box ; mot de passe fourni par un SSH_ASKPASS éphémère qui le lit dans les secrets (jamais en argument)."""
    fd, ask = tempfile.mkstemp(prefix="askpass.", dir="/dev/shm")
    try:
        os.write(fd, ("#!/bin/sh\ngrep -m1 '^COREELEC_PASSWORD=' %s/secrets/media.env | cut -d= -f2- | tr -d \"\\\"'\"\n" % PILE).encode())
        os.close(fd)
        os.chmod(ask, 0o700)
        e = dict(os.environ, SSH_ASKPASS=ask, SSH_ASKPASS_REQUIRE="force", DISPLAY="none:0")
        opts = ["-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=8", "-o", "PubkeyAuthentication=no",
                "-o", "NumberOfPasswordPrompts=1", "-o", "PreferredAuthentications=password,keyboard-interactive", "-o", "LogLevel=ERROR"]
        p = subprocess.run(["setsid", "-w", "ssh"] + opts + ["root@" + env("media.env", "COREELEC_HOST"), commande],
                           env=e, input=entree, capture_output=True, timeout=delai)
    finally:
        try:
            os.unlink(ask)
        except OSError:
            pass
    if p.returncode != 0:
        raise RuntimeError("ssh (%s…) : code %d %s" % (commande[:40], p.returncode, p.stderr.decode(errors="replace").strip()[:200]))
    return p.stdout


def lire(chemin):
    return ssh("cat '%s'" % chemin).decode("utf-8")


def ecrire(chemin, texte):
    """Écriture atomique (fichier voisin puis mv), relue octet pour octet."""
    ssh("cat > '%s.claude-new' && mv '%s.claude-new' '%s'" % (chemin, chemin, chemin), entree=texte.encode("utf-8"))
    if lire(chemin) != texte:
        raise RuntimeError("relecture différente : " + chemin)


def copier_sur_box(dossier, chemins):
    ssh("mkdir -p '%s' && cp -p %s '%s/'" % (dossier, " ".join("'%s'" % c for c in chemins), dossier))


def attendre(s):
    time.sleep(s)


# ---------------------------------------------------------------- lignes <setting id="…">
def motif(cle):
    return re.compile(r'^([ \t]*)<setting id="%s"(?: default="true")?>([^<]*)</setting>[ \t]*$' % re.escape(cle), re.M)


def lire_ligne(texte, cle):
    """-> (ligne entière ou None si absente, valeur ou None)."""
    m = motif(cle).search(texte)
    return (m.group(0), m.group(2)) if m else (None, None)


def poser_ligne(texte, cle, valeur=None, ligne=None):
    """Remplace (ou ajoute avant </settings>) la ligne de cle : par `ligne` si donnée, sinon par une ligne sans default="true".
    ligne == "" (retour d'une ligne absente au départ) retire la ligne."""
    m = motif(cle).search(texte)
    if ligne is None:
        ind = m.group(1) if m else "    "
        ligne = '%s<setting id="%s">%s</setting>' % (ind, cle, valeur)
    if m:
        if ligne == "":
            return texte[:m.start()] + texte[m.end() + 1 if texte[m.end():m.end() + 1] == "\n" else m.end():]
        return texte[:m.start()] + ligne + texte[m.end():]
    if ligne == "":
        return texte
    i = texte.rindex("</settings>")
    return texte[:i] + ligne.strip(" \t").join(["    ", "\n"]) + texte[i:]


def xml_valide(texte):
    import xml.etree.ElementTree as ET
    ET.fromstring(texte.encode("utf-8"))


# ---------------------------------------------------------------- garde-fous
def lecture_vide():
    return rpc("Player.GetActivePlayers") == []


def verifier_cible():
    try:
        rpc("JSONRPC.Ping", delai=8)
        nom = ssh("hostname; grep -c '^NAME=\"CoreELEC\"' /etc/os-release").decode().split()
    except Exception as e:  # box éteinte ou Kodi arrêté
        raise Reporte("box ou Kodi injoignable (%s)" % type(e).__name__)
    if nom[:2] != ["CoreELEC", "1"]:
        raise RuntimeError("hôte non CoreELEC : arrêt")
    profil = rpc("XBMC.GetInfoLabels", {"labels": ["System.ProfileName"]})["System.ProfileName"]
    if profil != "home":
        raise Reporte("profil chargé « %s » (attendu : home) : rien n'est écrit" % profil)


def gardes_ecriture():
    if not lecture_vide():
        raise Reporte("lecture en cours : rien n'est écrit")
    if not rpc("XBMC.GetInfoBooleans", {"booleans": ["System.IdleTime(120)"]}).get("System.IdleTime(120)"):
        raise Reporte("quelqu'un navigue (moins de 120 s sans appui) : rien n'est écrit")


def prendre_verrou(attente_min):
    fin = time.time() + 60 * attente_min
    while True:
        verrous.surveiller(VERROU, journal=log)   # verrou périmé (pid mort) retiré avec alerte, comme les autres scripts
        try:
            fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            os.write(fd, ("%s pid %d %s\n" % (PORTEUR, os.getpid(), time.strftime("%F %T"))).encode())
            os.close(fd)
            log("KODI-VERROU pris")
            return
        except FileExistsError:
            e = verrous.examiner(VERROU) or {}
            if time.time() >= fin:
                raise Reporte("KODI-VERROU tenu (%s) : rien n'est écrit" % e.get("texte", "?")[:60])
            log("KODI-VERROU tenu (%s) : nouvel essai dans 30 s" % e.get("texte", "?")[:60])
            attendre(30)


def rendre_verrou():
    try:
        if open(VERROU, encoding="utf-8").read().startswith(PORTEUR):
            os.remove(VERROU)
            log("KODI-VERROU rendu")
    except OSError:
        pass


# ---------------------------------------------------------------- état
def etat_actuel():
    """Lit chaque cible sur la box -> {id: {"ligne": …, "valeur": …}} ; fichiers lus une seule fois."""
    fichiers, etat = {}, {}
    for ident, typ, d in CIBLES:
        if typ == "kodi":
            v = rpc("Settings.GetSettingValue", {"setting": d["reglage"]})["value"]
            etat[ident] = {"valeur": v}
        else:
            if d["fichier"] not in fichiers:
                fichiers[d["fichier"]] = lire(d["fichier"])
            ligne, v = lire_ligne(fichiers[d["fichier"]], d["cle"])
            etat[ident] = {"ligne": ligne, "valeur": v}
    return etat, fichiers


def ecarts(etat):
    return [(i, t, d) for i, t, d in CIBLES if etat[i]["valeur"] != d["valeur"]]


def afficher(etat, a_faire):
    ids = {i for i, _, _ in a_faire}
    for i, t, d in CIBLES:
        actuel = etat[i]["valeur"]
        log("  %-28s actuel %-8s cible %-8s %s" % (i, json.dumps(actuel) if t == "kodi" else (actuel if actuel is not None else "(absent)"),
                                                json.dumps(d["valeur"]) if t == "kodi" else d["valeur"],
                                                "À CHANGER" if i in ids else "conforme"))


def addon_actif(addon):
    return bool(rpc("Addons.GetAddonDetails", {"addonid": addon, "properties": ["enabled"]})["addon"]["enabled"])


def reactiver(addon, essais=3):
    """Réactive l'add-on et le CONTRÔLE (Addons.GetAddonDetails) ; une réponse perdue (délai, coupure) est retentée."""
    derniere = None
    for _ in range(essais):
        try:
            rpc("Addons.SetAddonEnabled", {"addonid": addon, "enabled": True})
        except Exception as e:   # la commande a pu prendre effet malgré tout : le contrôle tranche
            derniere = e
        attendre(3)
        try:
            if addon_actif(addon):
                return
        except Exception as e:
            derniere = e
    raise RuntimeError("%s n'est pas réactivé (%s) : Addons.SetAddonEnabled true à refaire" % (addon, derniere or "toujours inactif"))


def ecrire_addon(addon, chemin, texte):
    """Méthode du § 16.2 : désactiver, écrire, réactiver (Kodi garde en mémoire les réglages d'un add-on actif).
    Lot services-reglages : la DÉSACTIVATION est dans le bloc protégé. Si elle prend effet mais que sa réponse se perd, la
    réactivation (contrôlée) a lieu quand même."""
    xml_valide(texte)
    try:
        rpc("Addons.SetAddonEnabled", {"addonid": addon, "enabled": False})
        attendre(2)
        if addon_actif(addon):
            raise RuntimeError("%s toujours actif après désactivation" % addon)
        ecrire(chemin, texte)
    finally:
        reactiver(addon)


def appliquer_groupes(changements):
    """changements : [(ident, type, détails, nouvelle_ligne_ou_valeur)] -> écrit, groupé par fichier."""
    ETAT["ecriture"] = True   # dès ici, une panne n'est plus un simple report (code 1 : état à contrôler)
    par_fichier = {}
    for ident, typ, d, nouveau in changements:
        if typ == "kodi":
            rpc("Settings.SetSettingValue", {"setting": d["reglage"], "value": nouveau})
            log("  %s : Settings.SetSettingValue %s" % (ident, json.dumps(nouveau)))
        else:
            par_fichier.setdefault((d["fichier"], d.get("addon")), []).append((ident, d, nouveau))
    for (chemin, addon), liste in par_fichier.items():
        texte = lire(chemin)
        for ident, d, nouveau in liste:
            texte = poser_ligne(texte, d["cle"], ligne=nouveau["ligne"]) if isinstance(nouveau, dict) else poser_ligne(texte, d["cle"], valeur=nouveau)
        xml_valide(texte)
        if addon:
            ecrire_addon(addon, chemin, texte)
        else:
            ecrire(chemin, texte)
        log("  %s : %s" % (chemin, ", ".join(i for i, _, _ in liste)))


def dernier_dossier():
    try:
        ds = sorted(d for d in os.listdir(SAUV) if os.path.exists(os.path.join(SAUV, d, "etat-avant.json")))
    except OSError:
        ds = []
    return os.path.join(SAUV, ds[-1]) if ds else None


# ---------------------------------------------------------------- modes
def simuler():
    verifier_cible()
    etat, _ = etat_actuel()
    a_faire = ecarts(etat)
    afficher(etat, a_faire)
    log("%d changement(s) à faire ; lecture %s" % (len(a_faire), "aucune" if lecture_vide() else "EN COURS (--appliquer attendrait)"))
    return 0


def appliquer(attente_min):
    verifier_cible()
    etat, fichiers = etat_actuel()
    a_faire = ecarts(etat)
    afficher(etat, a_faire)
    if not a_faire:
        log("rien à faire : tout est conforme")
        return 0
    gardes_ecriture()
    prendre_verrou(attente_min)
    try:
        gardes_ecriture()   # de nouveau, verrou tenu
        etat, fichiers = etat_actuel()   # relu sous verrou : on part de l'état réel
        a_faire = ecarts(etat)
        if not a_faire:
            log("conforme à la relecture sous verrou : rien à faire")
            return 0
        ts = time.strftime("%Y%m%d-%H%M%S")
        dossier = os.path.join(SAUV, ts)
        os.makedirs(dossier, exist_ok=True)
        for chemin, texte in fichiers.items():
            open(os.path.join(dossier, os.path.basename(os.path.dirname(chemin)) + "-" + os.path.basename(chemin) + ".avant"), "w",
                 encoding="utf-8").write(texte)
        boite = "/storage/backup-claude-%s-uiux-reglages" % ts
        copier_sur_box(boite, sorted(fichiers))
        json.dump({"date": ts, "box": boite, "etat": etat, "cibles": {i: d for i, _, d in CIBLES}, "changes": [i for i, _, _ in a_faire]},
                  open(os.path.join(dossier, "etat-avant.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        log("état d'origine : station %s ; box %s" % (dossier, boite))
        appliquer_groupes([(i, t, d, d["valeur"]) for i, t, d in a_faire])
        etat2, _ = etat_actuel()
        reste = ecarts(etat2)
        afficher(etat2, reste)
        if reste:
            log("ÉCART après écriture : %s" % ", ".join(i for i, _, _ in reste))
            return 1
        log("fait : %d réglage(s) ; retour : %s --retour %s" % (len(a_faire), sys.argv[0], dossier))
        return 0
    finally:
        rendre_verrou()


def retour(dossier, forcer, attente_min):
    dossier = dossier or dernier_dossier()
    if not dossier or not os.path.exists(os.path.join(dossier, "etat-avant.json")):
        log("aucun dossier de sauvegarde (etat-avant.json) : rien à remettre")
        return 1
    avant = json.load(open(os.path.join(dossier, "etat-avant.json"), encoding="utf-8"))
    verifier_cible()
    etat, _ = etat_actuel()
    plan = []
    for i, t, d in CIBLES:
        if i not in avant["changes"]:
            continue
        posee = avant["cibles"][i]["valeur"]
        if etat[i]["valeur"] == avant["etat"][i]["valeur"]:
            log("  %-28s déjà à la valeur d'avant" % i)
        elif etat[i]["valeur"] != posee and not forcer:
            log("  %-28s LAISSÉ : changé depuis par quelqu'un d'autre (%s), --forcer pour remettre quand même" % (i, etat[i]["valeur"]))
        else:
            plan.append((i, t, d, avant["etat"][i]["valeur"] if t == "kodi" else {"ligne": avant["etat"][i]["ligne"] or ""}))
            log("  %-28s %s -> %s" % (i, etat[i]["valeur"], avant["etat"][i]["valeur"]))
    if not plan:
        log("rien à remettre")
        return 0
    gardes_ecriture()
    prendre_verrou(attente_min)
    try:
        gardes_ecriture()
        appliquer_groupes(plan)
        etat2, _ = etat_actuel()
        faux = [i for i, _, _, _ in plan if etat2[i]["valeur"] != avant["etat"][i]["valeur"]]
        log("retour %s" % ("fait" if not faux else "INCOMPLET : " + ", ".join(faux)))
        return 1 if faux else 0
    finally:
        rendre_verrou()


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : %s --simuler | --appliquer [--attendre MIN] | --retour [DOSSIER] [--forcer]" % sys.argv[0], file=sys.stderr)
        return 2
    attente, libres, k = 0, [], 1
    while k < len(a):
        if a[k] == "--attendre" and k + 1 < len(a) and a[k + 1].isdigit():
            attente, k = int(a[k + 1]), k + 2
            continue
        if a[k] != "--forcer":
            if a[k].startswith("--"):
                print("option inconnue : " + a[k], file=sys.stderr)
                return 2
            libres.append(a[k])
        k += 1
    if libres and a[0] != "--retour":
        print("argument inattendu : " + libres[0], file=sys.stderr)
        return 2
    verrous.sigterm()
    ETAT["ecriture"] = False
    try:
        if a[0] == "--simuler":
            return simuler()
        if a[0] == "--appliquer":
            return appliquer(attente)
        return retour(libres[0] if libres else None, "--forcer" in a, attente)
    except Reporte as e:
        log("reporté : %s" % e)
        return 3
    except Exception as e:
        # Lot services-reglages : box tombée APRÈS verifier_cible mais avant toute écriture -> report (3), pas erreur (1).
        if not ETAT["ecriture"] and not joignable():
            log("reporté : box ou Kodi devenu injoignable en cours de route (%s) ; rien n'est écrit" % type(e).__name__)
            return 3
        log("ERREUR : %s" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
