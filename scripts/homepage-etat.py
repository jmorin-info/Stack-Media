#!/usr/bin/python3 -I
# -*- coding: utf-8 -*-
"""Met à jour la rangée « Santé » de Homepage et les chiffres des tuiles (13/12/2026 ; « salle de cinéma » 22/12 ; 2e passe homepage-ntfy-20261222).

Deux sorties, rien d'autre :
  1. config/homepage/icons/etat.json : les chiffres affichés par les tuiles (widgets customapi lus par Homepage sur http://127.0.0.1:3000/icons/etat.json,
     à l'intérieur de son conteneur). Le fichier doit exister au DÉMARRAGE de Homepage (Next.js ne sert que les fichiers publics présents à ce moment-là) :
     il est réécrit en place à chaque passage, jamais supprimé.
  2. le bloc entre  # >>> ETAT-AUTO  et  # <<< ETAT-AUTO  de config/homepage/services.yaml : le groupe « Santé », une tuile par sujet ; la couleur de
     l'icône donne l'état (vert = rien à faire, orange = à voir, rouge = échec ou action requise, gris = état inconnu) et la description commence par
     le même mot (« OK », « À voir », « Problème », « Inconnu ») pour qui ne distingue pas les couleurs. Homepage recharge le fichier tout seul.
Aucun secret affiché, aucune adresse du réseau professionnel, aucun nom de dossier du disque Trident : seulement des états, des nombres et des durées.
Sources (lecture seule) : /var/lib/media-controle, /var/lib/media-tests-nuit, config/demandes/data (intégrité, versions mobiles), /api/demandes de la PWA
(jeton lu sans l'afficher), /var/lib/prive-sauvegarde, /var/lib/media-sauvegardes, /var/lib/media-bilan, /var/lib/media-ssd-usure, systemd, ntfy (24 h),
plan/resumes/, config/qualite/etat.db, /var/lib/media-bazarr-prio. Aucune requête vers la box (la pastille « Box du salon » est le ping de Homepage).
Usage : --simuler (affiche le bloc et les chiffres, n'écrit rien) | --appliquer.
Retour arrière : copie de /var/lib/autre-service/sauvegardes/homepage-ntfy-20261222/scripts/homepage-etat.py, puis lancer --appliquer.
"""
import datetime, glob, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time, urllib.request

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
CONF = PILE + "/config/homepage/services.yaml"
JSON_ETAT = PILE + "/config/homepage/icons/etat.json"
URL_ETAT = "http://127.0.0.1:3000/icons/etat.json"     # vu de l'intérieur du conteneur Homepage
DEB, FIN = "# >>> ETAT-AUTO", "# <<< ETAT-AUTO"
NOW = int(time.time())
MOTS = {"ok": "OK", "avoir": "À voir", "ko": "Problème", "inconnu": "Inconnu"}
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def lire(f):
    try:
        return open(f, encoding="utf-8").read().strip()
    except OSError:
        return None


def lire_json(f):
    try:
        return json.load(open(f, encoding="utf-8"))
    except (OSError, ValueError):
        return None


def duree(s):
    s = max(0, int(s))
    return f"{s // 86400} j" if s >= 172800 else f"{s // 3600} h" if s >= 3600 else f"{s // 60} min"


def sh(*a):
    try:
        return subprocess.run(a, capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception:
        return ""


def to(octets):
    """Octets -> « 4,3 To » ou « 950 Go » (virgule décimale)."""
    return (f"{octets / 1e12:.1f} To" if octets >= 1e12 else f"{octets / 1e9:.0f} Go").replace(".", ",")


def sujet(etat, desc, **champs):
    return {"etat": etat, "desc": desc, "champs": champs}


# ------------------------------------------------------------------------------------------------ rangée « Santé »
def s_controle():
    d = lire_json("/var/lib/media-controle/dernier.json")
    if not d:
        return sujet("inconnu", "aucun contrôle enregistré", ctl_total="—", ctl_graves="—", ctl_avoir="—")
    vieux = NOW - int(d.get("quand", 0)) > 30 * 3600
    c = d.get("controles", [])
    graves = [x for x in c if not x.get("ok") and x.get("grave")]
    avoir = [x for x in c if not x.get("ok") and not x.get("grave")]
    noms = [x.get("nom", "?") for x in graves + avoir][:2]
    etat = "ko" if graves else "avoir" if (avoir or vieux) else "ok"
    desc = "tout va bien" if not noms else ", ".join(noms) + ("…" if len(graves) + len(avoir) > 2 else "")
    desc += f" · {d.get('quand_fr', '')}" + (" (ancien)" if vieux else "")
    return sujet(etat, desc, ctl_total=d.get("total", 0), ctl_graves=len(graves), ctl_avoir=len(avoir))


def s_tests():
    d = lire_json("/var/lib/media-tests-nuit/dernier.json")
    if not d:
        return sujet("inconnu", "aucun passage enregistré", tst_series="—", tst_rouges="—", tst_heure="—")
    vieux = NOW - int(d.get("quand", 0)) > 30 * 3600
    rouges = d.get("rouges") or []
    etat = "ko" if rouges else "avoir" if vieux else "ok"
    desc = ("rouges : " + ", ".join(rouges[:3]) if rouges else "tout est vert") + f" · {d.get('quand_fr', '')}" + (" (ancien)" if vieux else "")
    return sujet(etat, desc, tst_series=d.get("total", 0), tst_rouges=len(rouges), tst_heure=(d.get("quand_fr") or "")[-5:])


def s_integrite():
    r = lire_json(PILE + "/config/demandes/data/integrite/rapport.json")
    if not r:
        return sujet("inconnu", "aucun rapport", int_pct="—", int_nuit="—", int_graves="—")
    p = r.get("progression") or {}
    n = p.get("derniere_nuit") or {}
    graves = sum(c.get("n", 0) for c in r.get("compteurs", []) if c.get("cat") in ("lien-casse", "illisible", "tronque"))
    age = NOW - int(n.get("debut", 0) or 0)
    etat = "ko" if graves else "avoir" if age > 48 * 3600 else "ok"
    desc = (f"{graves} fichier(s) cassé(s) ou illisible(s)" if graves else "aucun fichier cassé") + \
           (f" · passe il y a {duree(age)}" if n else " · aucune passe")
    return sujet(etat, desc, int_pct=f"{p.get('pct', 0)} %", int_nuit=n.get("nouveaux", 0), int_graves=graves)


def s_sauvegardes():
    ages, etat = {}, "ok"
    t = lire("/var/lib/prive-sauvegarde/derniere-reussite")
    ages["privee"] = NOW - int(t) if t and t.isdigit() else None
    v = lire("/var/lib/prive-sauvegarde/derniere-verif-complete")
    ages["verif"] = NOW - int(v) if v and v.isdigit() else None
    a = sorted(glob.glob("/var/lib/media-sauvegardes/media-config-*.tar.zst"))
    ages["configs"] = NOW - int(os.path.getmtime(a[-1])) if a else None
    seuils = {"configs": (30, 48), "privee": (8 * 24, 9 * 24), "verif": (35 * 24, 45 * 24)}   # heures : orange, rouge (rouge = seuils de bilan-media.sh)
    for k, (o, r) in seuils.items():
        h = None if ages[k] is None else ages[k] / 3600
        if h is None or h > r:
            etat = "ko"
        elif h > o and etat == "ok":
            etat = "avoir"
    test = (lire("/var/lib/media-bilan/config-restauration.etat") or "").split()
    verdict = " ".join(test[1:4]).upper() if len(test) > 1 else ""
    if "ECHEC" in verdict:
        etat = "ko"
    test_txt = "échec" if "ECHEC" in verdict else "OK" if verdict.startswith("OK") else "inconnu"
    fmt = lambda k: "—" if ages[k] is None else duree(ages[k])
    desc = f"test de restauration : {test_txt}"
    return sujet(etat, desc, sv_configs=fmt("configs"), sv_privee=fmt("privee"), sv_verif=fmt("verif"))


def ssd_usure_max():
    try:
        l = open("/var/lib/media-ssd-usure/historique.csv", encoding="utf-8").read().strip().splitlines()
        h, rows = l[0].split(","), [x.split(",") for x in l[1:]]
        j = rows[-1][0]
        return max(int(dict(zip(h, x))["pct_utilise"]) for x in rows if x[0] == j)
    except (OSError, IndexError, KeyError, ValueError):
        return None


def s_disques():
    etat, champs, parts = "ok", {}, []
    try:
        u = shutil.disk_usage("/srv/media/library")
        libre_pct = 100 * u.free / u.total
        champs["dk_pool"] = to(u.free)
        parts.append(f"pool plein à {round(100 - libre_pct)} %")
        etat = "ko" if libre_pct < 10 else "avoir" if libre_pct < 20 else etat
    except OSError:
        champs["dk_pool"], etat = "absent", "ko"
    try:
        if not os.path.ismount("/srv/media/trident"):
            raise OSError
        u = shutil.disk_usage("/srv/media/trident")
        champs["dk_trident"] = to(u.free)
        parts.append(f"Trident à {round(100 * u.used / u.total)} %")
        if u.free < 50e9:
            etat = "ko"
        elif u.free < 300e9 and etat == "ok":
            etat = "avoir"
    except OSError:
        champs["dk_trident"] = "absent"
        parts.append("Trident non monté")
        etat = "avoir" if etat == "ok" else etat
    # fiabilite-disques-20261223 : veille des disques (scripts/disques-veille.py) : incident en cours ou quarantaine = Problème ; tendance d'espace
    dv = lire_json("/var/lib/media-disques/etat.json") or {}
    quar = sorted(os.path.basename(f)[12:] for f in glob.glob("/var/lib/media-disques/quarantaine-*"))
    inc = [k for k, x in dv.items() if isinstance(x, dict) and x.get("etat") == "incident"]
    if inc or quar:
        etat = "ko"
        parts.insert(0, "incident disque (%s)%s" % (", ".join(sorted(set(inc + quar))), " : écritures suspendues" if quar else ""))
    try:
        t = (json.loads(open("/var/lib/media-disques/releves.jsonl", encoding="utf-8").read().splitlines()[-1]).get("tendance") or {}).get("trident")
        if t and t[2] is not None:
            parts.append(f"Trident plein dans ~{t[2]} j")
            if t[1] is not None and t[1] < 14 and etat == "ok":
                etat = "avoir"
    except (OSError, ValueError, IndexError):
        pass
    nv = ssd_usure_max()
    champs["dk_nvme"] = "—" if nv is None else f"{nv} %"
    if nv is not None and nv >= 20:
        etat = "ko"
    return sujet(etat, " · ".join(parts), **champs)


def s_mobiles():
    attente = encours = prets = echecs = 0
    for f in glob.glob(PILE + "/config/demandes/data/mobile/etat/*.json"):
        d = lire_json(f) or {}
        e = d.get("etat")
        if e == "attente":
            attente += 1
        elif e == "en_cours":
            encours += 1
        elif e == "pret":
            prets += 1
        elif e == "echec" and NOW - int(d.get("fin", 0) or 0) < 86400:
            echecs += 1
    actif = sh("systemctl", "is-active", "media-mobile-worker.service")
    etat = "ko" if actif not in ("active", "activating") else "avoir" if echecs else "ok"
    desc = ("convertisseur arrêté" if etat == "ko" else f"{echecs} échec(s) en 24 h" if echecs else
            f"{encours} en cours, {attente} en attente" if attente + encours else "file vide · prêtes 7 jours")
    return sujet(etat, desc, mb_attente=attente, mb_encours=encours, mb_prets=prets)


def s_demandes():
    try:
        import lib_commun as lc
        jeton = lc.env("DEMANDES_API_TOKEN", fichiers=("demandes.env",))
        r = urllib.request.Request("http://127.0.0.1:8480/api/demandes", headers={"Authorization": "Bearer " + jeton})
        d = json.load(urllib.request.urlopen(r, timeout=30)).get("demandes", [])
    except Exception:
        return sujet("inconnu", "page Mes demandes injoignable", dm_encours="—", dm_introuvables="—", dm_bloquees="—")
    codes = [x.get("code") for x in d]
    encours = sum(c in ("recherche", "attente", "telechargement", "import", "pause") for c in codes)
    # 22/12/2026 (demandes-introuvables-20261222) : un titre « Pas encore sorti » / « Au cinéma » n'est pas « pas trouvé » :
    # il est compté à part (« à venir ») ; « Pas trouvées » = titres sortis en vidéo sans version prise.
    a_venir = sum(x.get("code") == "introuvable" and str(x.get("etat") or "").startswith(("Pas encore sorti", "Au cinéma")) for x in d)
    introuv = codes.count("introuvable") - a_venir
    bloq = sum(c in ("echec", "bloque") for c in codes)
    dispo = sum(c in ("disponible", "partiel") for c in codes)
    etat = "avoir" if bloq else "ok"
    desc = f"{bloq} bloquée(s) : voir Mes demandes" if bloq else f"{dispo} arrivée(s) ces derniers jours"
    if a_venir:
        desc += f" · {a_venir} pas encore sortie(s) en vidéo"
    return sujet(etat, desc, dm_encours=encours, dm_introuvables=introuv, dm_bloquees=bloq)


def s_resume():
    f = sorted(glob.glob(PILE + "/plan/resumes/20??-S??.md"))
    if not f:
        return sujet("inconnu", "aucun résumé", rs_films="—", rs_episodes="—", rs_meilleures="—")
    t = lire(f[-1]) or ""
    sem = os.path.basename(f[-1])[5:8]
    age = NOW - int(os.path.getmtime(f[-1]))

    def nombre(section, etiquette):
        m = re.search(r"## " + section + r"[^\n]*\n(.*?)(\n## |\Z)", t, re.S)
        n = re.search(r"\*\*" + etiquette + r"\*\* : (\d+)", m.group(1)) if m else None
        return int(n.group(1)) if n else 0
    essai = "[essai]" in (t.splitlines() or [""])[0]
    etat = "avoir" if age > 8 * 86400 else "ok"
    desc = f"semaine {sem.lstrip('S')}" + (" (essai)" if essai else "") + f" · il y a {duree(age)} · le prochain dimanche 18:30"
    return sujet(etat, desc, rs_films=nombre("Ajouts", "Films"), rs_episodes=nombre("Ajouts", "Épisodes"),
                 rs_meilleures=nombre("Meilleures versions", "Films") + nombre("Meilleures versions", "Épisodes"))


def s_minuteries():
    ko = [l.split()[0] for l in sh("systemctl", "--failed", "--plain", "--no-legend", "--type=service").splitlines() if l.startswith("media-")]
    n = len([l for l in sh("systemctl", "list-timers", "--all", "--plain", "--no-legend").splitlines() if " media-" in l])
    desc = "aucune unité en échec" if not ko else ", ".join(k.replace("media-", "").replace(".service", "") for k in ko[:3])
    return sujet("ko" if ko else "ok", desc, mn_echecs=len(ko), mn_minuteries=n)


def s_notifications():
    try:
        import lib_commun as lc
        jeton = lc.env("NTFY_TOKEN")
        r = urllib.request.Request(f"http://127.0.0.1:2586/{lc.env('NTFY_TOPIC', 'media')}/json?poll=1&since=24h", headers={"Authorization": "Bearer " + jeton})
        suites = {}
        for l in urllib.request.urlopen(r, timeout=8).read().decode().splitlines():
            m = json.loads(l) if l.strip() else {}
            if m.get("event") == "message" and "[essai]" not in m.get("title", ""):
                suites[m.get("sequence_id") or m["id"]] = m           # une suite mise à jour compte une fois
        ms = sorted(suites.values(), key=lambda m: m["time"])
    except Exception:
        return sujet("inconnu", "serveur ntfy injoignable", nt_24h="—", nt_problemes="—", nt_derniere="—")
    pb = sum((m.get("priority") or 3) >= 4 for m in ms)
    der = ms[-1] if ms else None
    desc = der.get("title", "")[:48] if der else "aucune en 24 h"
    return sujet("ok", desc, nt_24h=len(ms), nt_problemes=pb, nt_derniere=duree(NOW - int(der["time"])) if der else "—")


def s_preuve():   # qualite-preuve-20261223 : « N titres sur M dans leur meilleure version prouvée ; écarts de la semaine »
    d = lire_json("/var/lib/media-qualite-preuve/dernier.json")
    if not d:
        return sujet("inconnu", "aucun passage de la preuve (minuterie media-qualite-preuve)", mv_prouves="—", mv_ecarts="—", mv_banc="—")
    vieux = NOW - int(d.get("quand", 0)) > 50 * 3600          # pas de passage le vendredi (audit hebdomadaire)
    nouveaux = d.get("nouveaux") or []
    etat = "avoir" if (nouveaux or d.get("banc_inversions") or vieux) else "ok"
    desc = f"{d.get('prouves', 0)} sur {d.get('total', 0)} prouvés au mieux · {d.get('ameliorables', 0)} améliorables connus" + \
           (f" · nouveau : {nouveaux[0]}" if nouveaux else "") + f" · {d.get('quand_fr', '')}" + (" (ancien)" if vieux else "")
    return sujet(etat, desc, mv_prouves=f"{d.get('prouves', 0)}/{d.get('total', 0)}", mv_ecarts=d.get("ecarts_semaine", 0),
                 mv_banc=f"{d.get('banc_ok', '—')}/{d.get('banc_paires', '—')}")


# ------------------------------------------------------------------------------------------------ chiffres des tuiles « Gérer »
def g_remplacements():
    n = a = "—"
    try:
        c = sqlite3.connect(f"file:{PILE}/config/qualite/etat.db?mode=ro", uri=True, timeout=5)
        n = c.execute("select count(*) from remplacements where statut='ok' and date>=date('now','-7 day','localtime')").fetchone()[0]
        c.close()
    except sqlite3.Error:
        pass
    d = lire_json(f"{PILE}/config/qualite/file-remux.json")
    if d:
        a = len(d.get("films", []))
    return {"gq_semaine": n, "gq_file": a}


def g_sous_titres():
    ep = (lire_json("/var/lib/media-bazarr-prio/etat.json") or {}).get("ep", {})
    j = time.strftime("%Y-%m-%d")
    auj = [e for e in ep.values() if str(e.get("date", "")).startswith(j)]
    return {"st_trouves": sum(e.get("res") == "trouve" for e in auj), "st_recherches": len(auj)}


def g_reperes():
    en_cours = bool(sh("pgrep", "-f", "reperes-calcul.py --appliquer"))
    last = []
    for u in ("media-reperes.service", "media-reperes-nouveaux.service"):
        t = sh("systemctl", "show", u, "-p", "ExecMainExitTimestamp", "--value")
        try:
            last.append(int(datetime.datetime.strptime(t.split(" ", 1)[1].rsplit(" ", 1)[0], "%Y-%m-%d %H:%M:%S").timestamp()))
        except (ValueError, IndexError):
            pass
    return {"rp_etat": "en cours" if en_cours else "au repos", "rp_dernier": duree(NOW - max(last)) if last else "—"}


def s_tv():   # tv-lg-20261222 : TV du salon (état publié par scripts/tv-lg.py : page, minuterie media-tv-veille toutes les 10 min)
    d = lire_json(PILE + "/config/demandes/data/tv-lg/etat.json")
    if not d:
        return sujet("inconnu", "état pas encore publié", tv_etat="—", tv_veille="—", tv_maj="—")
    e = {"allumee": "Allumée", "ecran_coupe": "Écran coupé", "veille": "Éteinte", "injoignable": "Éteinte"}.get(d.get("etat"), "Inconnu")
    veille = (f"{d.get('veille_minutes', 30)} min" if d.get("veille_auto", True) else "coupée")
    vieux = NOW - int(d.get("t", 0) or 0) > 3600
    etat = "inconnu" if vieux else "avoir" if d.get("appairee") is False else "ok"
    desc = f"{e.lower()} · extinction auto {veille}" + (" · non appairée" if d.get("appairee") is False else "") + (" (ancien)" if vieux else "")
    return sujet(etat, desc, tv_etat=e, tv_veille=veille, tv_maj=time.strftime("%H:%M", time.localtime(int(d.get("t", 0) or 0))))


def s_langue():   # remplacements-langue-20261222 : avancement des remplacements VF -> VF + VO (scripts/qualite/remplacements-langue.py, nuit 00:20)
    d = lire_json(PILE + "/config/qualite/remplacements-langue/tuile.json")
    if not d:
        return sujet("inconnu", "pas encore de nuit", rl_films="—", rl_saisons="—", rl_nuit="—")
    nuit = f"{d.get('derniere_nuit_faits', 0)} le {d['derniere_nuit'][6:]}/{d['derniere_nuit'][4:6]}" if d.get("derniere_nuit") else "—"
    etat = "ko" if d.get("arret") else "avoir" if d.get("echecs") else "ok"
    desc = d.get("ligne", "") + (" · ARRÊT : " + d["arret"][:60] if d.get("arret") else "") + (f" · {d['a_part']} à décider" if d.get("a_part") else "")
    return sujet(etat, desc, rl_films=d.get("v1", "—"), rl_saisons=d.get("v2", "—"), rl_nuit=nuit)


# ------------------------------------------------------------------------------------------------ YAML
def widget(*paires):
    """Widget customapi sur etat.json : paires (champ, étiquette)."""
    m = "".join(f"""            - field: {f}
              label: {json.dumps(l, ensure_ascii=False)}
              format: text
""" for f, l in paires)
    return f"""        widget:
          type: customapi
          url: {URL_ETAT}
          refreshInterval: 60000
          mappings:
{m}"""


TUILES = (   # (clé, nom, icône Lucide, lien ou "", champs du widget : 3 au plus, lisibles sur téléphone)
    ("controle", "Contrôle de la nuit", "clipboard-check", "", (("ctl_graves", "Problèmes"), ("ctl_avoir", "À voir"), ("ctl_total", "Contrôles"))),
    ("tests", "Tests de la nuit", "flask-conical", "", (("tst_rouges", "Rouges"), ("tst_series", "Séries"), ("tst_heure", "Passage"))),
    ("integrite", "Intégrité des fichiers", "file-check", "http://10.0.0.10:8480/#bilan",
     (("int_graves", "Cassés"), ("int_nuit", "Nouveaux"), ("int_pct", "Cycle"))),
    ("sauvegardes", "Sauvegardes", "shield-check", "", (("sv_configs", "Configs"), ("sv_privee", "Privée"), ("sv_verif", "Vérif."))),
    ("disques", "Espace des disques", "hard-drive", "", (("dk_pool", "Pool libre"), ("dk_trident", "Trident libre"), ("dk_nvme", "Usure SSD"))),
    ("mobiles", "Versions mobiles", "smartphone", "https://station.exemple.ts.net:8484/",
     (("mb_encours", "En cours"), ("mb_attente", "En attente"), ("mb_prets", "Prêtes"))),
    ("demandes", "Demandes en cours", "inbox", "http://10.0.0.10:8480/",
     (("dm_encours", "En cours"), ("dm_introuvables", "Pas trouvées"), ("dm_bloquees", "Bloquées"))),
    ("resume", "Résumé de la semaine", "newspaper", "", (("rs_films", "Films"), ("rs_episodes", "Épisodes"), ("rs_meilleures", "Meilleures"))),
    ("minuteries", "Minuteries", "timer", "", (("mn_echecs", "En échec"), ("mn_minuteries", "Actives"))),
    ("notifications", "Notifications", "bell", "http://10.0.0.10:2586", (("nt_24h", "En 24 h"), ("nt_problemes", "Problèmes"), ("nt_derniere", "Dernière"))),
    ("tv", "TV du salon", "tv-minimal-play", "http://10.0.0.10:8480/#telecommande", (("tv_etat", "État"), ("tv_veille", "Auto"), ("tv_maj", "Vu à"))),   # tv-lg-20261222
    ("langue", "Remplacements de langue", "languages", "", (("rl_films", "Films"), ("rl_saisons", "Saisons"), ("rl_nuit", "Nuit"))),   # remplacements-langue-20261222
    ("preuve", "Meilleure version", "file-check", "", (("mv_prouves", "Prouvés"), ("mv_ecarts", "Écarts 7 j"), ("mv_banc", "Classement"))),   # qualite-preuve-20261223
)


def etats():
    return {"controle": s_controle(), "tests": s_tests(), "integrite": s_integrite(), "sauvegardes": s_sauvegardes(), "disques": s_disques(),
            "mobiles": s_mobiles(), "demandes": s_demandes(), "resume": s_resume(), "minuteries": s_minuteries(), "notifications": s_notifications(),
            "tv": s_tv(), "langue": s_langue(), "preuve": s_preuve()}   # tv-lg-20261222, remplacements-langue-20261222, qualite-preuve-20261223


def bloc(E):
    q = lambda s: json.dumps(s, ensure_ascii=False)
    t = []
    for cle, nom, icone, lien, champs in TUILES:
        e = E[cle]
        t.append(f"    - {nom}:\n        icon: /icons/etat/{icone}-{e['etat']}.svg\n" + (f"        href: {lien}\n" if lien else "")
                 + f"        description: {q(MOTS[e['etat']] + ' · ' + e['desc'])}\n" + widget(*champs))
    if os.path.exists("/srv/media-stack/config/BOX-ABSENTE"):   # box-absence-20261224 : pause d'absence, plus de ping vers la box
        t.append(f"""    - Box du salon:
        icon: /icons/tv-minimal-play.svg
        description: "En pause d'absence depuis le {time.strftime('%d/%m', time.localtime(os.path.getmtime('/srv/media-stack/config/BOX-ABSENTE')))} : rien ne lui est envoyé"
""")
    else:
        t.append("""    - Box du salon:
        icon: /icons/tv-minimal-play.svg
        href: http://10.0.0.20:8080
        description: "Pastille : la box répond au ping (Wi-Fi 5 GHz)"
        ping: 10.0.0.20
""")
    return f"""{DEB}  (généré par scripts/homepage-etat.py, ne pas modifier à la main ; mis à jour {time.strftime('%d/%m %H:%M')})
- Santé:
{''.join(t)}{FIN}
"""


def chiffres(E):
    d = {"maj": time.strftime("%d/%m %H:%M")}
    for e in E.values():
        d.update({k: str(v) for k, v in e["champs"].items()})
    for f in (g_remplacements, g_sous_titres, g_reperes):
        d.update({k: str(v) for k, v in f().items()})
    return d


def ecrire_atomique(chemin, texte, mode):
    try:
        st = os.stat(chemin)
    except OSError:
        st = os.stat(os.path.dirname(chemin))
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(chemin))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(tmp, mode); os.chown(tmp, st.st_uid, st.st_gid)
    os.replace(tmp, chemin)


def main():
    E = etats()
    nouveau, ch = bloc(E), chiffres(E)
    if "--appliquer" not in sys.argv:
        print(nouveau); print(json.dumps(ch, ensure_ascii=False, indent=1)); return 0
    ecrire_atomique(JSON_ETAT, json.dumps(ch, ensure_ascii=False), 0o644)
    s = open(CONF, encoding="utf-8").read()
    if DEB in s and FIN in s:
        a = s.index(DEB); b = s.index(FIN) + len(FIN)
        b = s.index("\n", b) + 1 if "\n" in s[b:] else len(s)
        s2 = s[:a] + nouveau + s[b:]
    else:
        s2 = s.rstrip("\n") + "\n\n" + nouveau
    sans_date = lambda x: re.sub(r"mis à jour \d\d/\d\d \d\d:\d\d", "", x)   # B3-19 : ne réécrire que si le contenu change
    if sans_date(s2) != sans_date(s):
        ecrire_atomique(CONF, s2, 0o600)
        print("bloc mis à jour")
    return 0


if __name__ == "__main__":
    sys.exit(main())
