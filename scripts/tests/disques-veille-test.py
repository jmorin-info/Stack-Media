#!/usr/bin/env python3
"""Tests hors ligne de scripts/disques-veille.py (fiabilite-disques-20261223) : garde « disques présents », détection d'incident, une alerte par
incident puis « revenu », quarantaine, messages noyau du 20/12, tendance d'espace. Aucun vrai disque touché, aucune notification envoyée
(notifier remplacé), aucun systemctl réel (arreter_ecritures observé) : fausses tables de montage, faux fstab, dossiers temporaires."""
import importlib.util, json, os, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("dv", os.path.join(ICI, "..", "disques-veille.py"))
dv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dv)

OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    if cond:
        OK += 1
    else:
        KO += 1
        print("ÉCHEC :", nom)


tmp = tempfile.mkdtemp(prefix="disques-veille-test-")
etat = os.path.join(tmp, "etat")
os.makedirs(etat)
dv.ETAT_DIR, dv.ETAT, dv.RELEVES, dv.JOURNAL = etat, etat + "/etat.json", etat + "/releves.jsonl", etat + "/evenements.log"
dv.UNITES_DIR = os.path.join(tmp, "unites")
racine = os.path.join(tmp, "trident")
os.makedirs(os.path.join(racine, "Films"))
open(os.path.join(racine, "Films", "un-film.mkv"), "w").close()
vide = os.path.join(tmp, "point-vide")
os.makedirs(os.path.join(vide, "Films"))
dv.DISQUES["trident"]["point"] = racine
dv.SONDE_S = 5

# --- faux environnement : « disque présent » ou non, monté ou non
etat_faux = {"present": True, "monte": True, "ro": False, "ntfs": "clean", "source": "/dev/sdd2"}
dv.peripherique_attendu = lambda point: (etat_faux["source"] if etat_faux["present"] else None) if point == "/srv/media/trident" else "/dev/sdc1"
dv.etat_ntfs = lambda dev: etat_faux["ntfs"]
dv.erreurs_ext4 = lambda dev: 0
dv.port_usb = lambda dev: "6-1" if dev and "sd" in dev else None
dv.erreurs_noyau = lambda cle, info, depuis: list(noyau.get(cle, []))
noyau = {}


def faux_montages(mountinfo=None):
    m = {"/mnt/media/hdd-wd6t": ("/dev/sdc1", "ext4", {"rw"}), "/srv/media/library": ("media-pool", "fuse.mergerfs", {"rw"})}
    if etat_faux["monte"]:
        m[dv.DISQUES["trident"]["point"]] = (etat_faux.get("monte_depuis", etat_faux["source"]), "ntfs3", {"ro" if etat_faux["ro"] else "rw"})
    return m


# 0. table des montages : seul l'état du système de fichiers compte (fausse alerte du 23/12 20:34 : « ro » du bac à sable systemd)
montages_vrai = dv.montages
mi = os.path.join(tmp, "mountinfo")
open(mi, "w").write("741 44 8:50 / /srv/media/trident ro,nosuid,nodev,noatime shared:1818 - ntfs3 /dev/sdd2 rw,uid=985\n"
                    "742 44 8:33 / /mnt/media/hdd-wd6t ro,noatime - ext4 /dev/sdc1 ro,errors=remount-ro\n"
                    "743 44 0:77 / /srv/media/avec\\040espace rw - tmpfs none rw\n")
m0 = montages_vrai(mi)
verifier("montage en ro par le bac à sable, système de fichiers rw : pas « lecture seule »", "ro" not in m0["/srv/media/trident"][2])
verifier("système de fichiers repassé en ro : vu", "ro" in m0["/mnt/media/hdd-wd6t"][2])
verifier("espace dans un chemin", "/srv/media/avec espace" in m0)
dv.montages = faux_montages
dv.sonde = (lambda orig: (lambda chemin, temoin=None: orig(chemin, temoin) if chemin.startswith(tmp) else (True, "lisible")))(dv.sonde)
envois, arrets = [], []
dv.notifier = lambda titre, texte, cle, revenu=False, appliquer=True: envois.append((titre, revenu)) or True
dv.arreter_ecritures = lambda cle, appliquer: arrets.append(cle) or []


def reinit():
    for f in os.listdir(etat):
        os.remove(os.path.join(etat, f))
    envois.clear(); arrets.clear(); noyau.clear()
    etat_faux.update({"present": True, "monte": True, "ro": False, "ntfs": "clean", "source": "/dev/sdd2"})
    etat_faux.pop("monte_depuis", None)
    dv.DISQUES["trident"]["point"] = racine


# 1. garde : disque sain -> 0
reinit()
verifier("garde disque sain", dv.garde("trident") == 0)
verifier("garde pool sain", dv.garde("pool") == 0)
verifier("garde disque inconnu -> 2", dv.garde("autre") == 2)
# 2. garde : disque absent, point de montage vide (les dossiers vides immuables restent visibles) -> 1
etat_faux.update({"present": False, "monte": False})
dv.DISQUES["trident"]["point"] = vide
verifier("garde disque absent", dv.garde("trident") == 1)
# 3. garde : monté mais témoin vide (montage sur un dossier vide) -> 1
etat_faux.update({"present": True, "monte": True})
verifier("garde témoin vide", dv.garde("trident") == 1)
dv.DISQUES["trident"]["point"] = racine
# 4. garde : lecture seule, erreurs NTFS, montage mort (périphérique renommé)
etat_faux["ro"] = True
verifier("garde lecture seule", dv.garde("trident") == 1)
etat_faux["ro"] = False
etat_faux["ntfs"] = "dirty"
verifier("garde erreurs NTFS", dv.garde("trident") == 1)
etat_faux["ntfs"] = "clean"
etat_faux["monte_depuis"] = "/dev/sda2"
verifier("garde montage mort", dv.garde("trident") == 1)
etat_faux.pop("monte_depuis")
# 5. garde : chemin inattendu (point de montage inexistant) -> 1, jamais d'exception
dv.DISQUES["trident"]["point"] = os.path.join(tmp, "n-existe-pas")
verifier("garde chemin inattendu", dv.garde("trident") == 1)
dv.DISQUES["trident"]["point"] = racine

# 6. incident : disque qui disparaît -> UNE alerte, quarantaine, arrêt des écritures ; puis « revenu », quarantaine maintenue
reinit()
verifier("passe saine", dv.passe(True) == 0 and not envois)
etat_faux.update({"present": False, "monte": False})
dv.passe(True)
dv.passe(True)
dv.passe(True)
verifier("une seule alerte par incident", len([e for e in envois if not e[1]]) == 1)
verifier("alerte urgente au bon titre", envois and envois[0][0].startswith("Disque Trident : disque absent"))
verifier("quarantaine posée", os.path.exists(os.path.join(etat, "quarantaine-trident")))
verifier("arrêt des écritures demandé", "trident" in arrets)
etat_faux.update({"present": True, "monte": True})
verifier("garde refusée pendant la quarantaine", dv.garde("trident") == 1)
dv.passe(True)
verifier("message revenu", len(envois) == 2 and envois[1][1] is True and "revenu" in envois[1][0])
dv.passe(True)
verifier("pas de second revenu", len(envois) == 2)
verifier("garde toujours refusée après le retour (quarantaine)", dv.garde("trident") == 1)
# acquittement
verifier("acquitter simulé ne lève rien", dv.main(["--acquitter", "trident"]) == 0 and os.path.exists(os.path.join(etat, "quarantaine-trident")))
verifier("acquitter", dv.main(["--acquitter", "trident", "--appliquer"]) == 0 and not os.path.exists(os.path.join(etat, "quarantaine-trident")))
verifier("garde de nouveau acceptée", dv.garde("trident") == 0)
etat_faux.update({"present": False, "monte": False})
verifier("acquitter refusé si le disque n'est pas sain", dv.main(["--acquitter", "trident", "--appliquer"]) == 1)

# 7. erreurs noyau seules (disque resté monté) : alerte, pas de « revenu », clos après 30 min sans erreur
reinit()
dv.passe(True)
noyau["trident"] = ["2026-12-20T17:17:53+0100 parent kernel: device offline error, dev sdd, sector 0 op 0x1:(WRITE)"]
dv.passe(True)
verifier("alerte sur erreur noyau", len(envois) == 1)
noyau.clear()
dv.passe(True)
verifier("pas de revenu pour un incident d'erreurs", len(envois) == 1)
e = json.load(open(dv.ETAT))
e["trident"]["depuis"] -= 3600
json.dump(e, open(dv.ETAT, "w"))
dv.passe(True)
verifier("incident d'erreurs clos après 30 min", json.load(open(dv.ETAT))["trident"]["etat"] == "ok" and len(envois) == 1)

# 8. changement de nom du périphérique : alerte dans un même démarrage, rien après un redémarrage
reinit()
dv.passe(True)
etat_faux["source"] = "/dev/sde2"
dv.passe(True)
verifier("renommage pendant le démarrage = alerte", len(envois) == 1 and "autre nom" in envois[0][0])
reinit()
dv.passe(True)
e = json.load(open(dv.ETAT)); e["trident"]["boot"] = "autre-demarrage"; json.dump(e, open(dv.ETAT, "w"))
etat_faux["source"] = "/dev/sda2"
dv.passe(True)
verifier("renommage après redémarrage = pas d'alerte", not envois)

# 9. simulation : rien d'écrit
reinit()
etat_faux.update({"present": False, "monte": False})
dv.passe(False)
verifier("simulation n'écrit rien", not os.path.exists(dv.ETAT) and not os.path.exists(os.path.join(etat, "quarantaine-trident")))

# 10. tri des messages noyau réels du 20/12 (journal du Trident, port USB 6-1, périphérique sda)
info = {"source": "/dev/sda2", "port": "6-1"}
lignes = {
    "2026-12-20T17:17:53 parent kernel: usb 6-1: USB disconnect, device number 2": True,
    "2026-12-20T17:17:53 parent kernel: device offline error, dev sda, sector 0 op 0x1:(WRITE) flags 0x800": True,
    "2026-12-20T17:23:05 parent kernel: ntfs3(sda2): failed to read volume at offset 0x13fe7ac68000": True,
    "2026-12-20T18:56:19 parent kernel: ntfs3(sda2): Mark volume as dirty due to NTFS errors": True,
    "2026-12-20T17:06:49 parent kernel: usb 1-2: USB disconnect, device number 2": False,      # la souris
    "2026-12-20T16:55:00 parent kernel: ata5: SATA link up 6.0 Gbps (SStatus 133 SControl 300)": False,
    "2026-12-20T19:10:46 parent kernel: sd 9:0:0:0: [sdd] Attached SCSI disk": False,
}
for l, attendu in lignes.items():
    verifier("noyau : " + l[33:80], (dv.concerne("trident", l, info) and dv.est_erreur(l)) == attendu)
verifier("noyau pool : erreur ext4", dv.concerne("pool", "kernel: EXT4-fs error (device sdc1): ext4_find_entry", {"source": "/dev/sdc1"}))
verifier("noyau pool : pas le Trident", not dv.concerne("pool", "kernel: ntfs3(sdd2): failed to read volume", {"source": "/dev/sdc1"}))

# 11. tendance d'espace
j = 86400
verifier("tendance : trop peu de relevés", dv.tendance([(0, 1e12), (j, 9.9e11)]) is None)
t = dv.tendance([(0, 1000e9), (j, 990e9), (2 * j, 980e9), (3 * j, 970e9)])
verifier("tendance : -10 Go/j, 67 j avant 300 Go, 97 j avant 0", t == (-10.0, 67, 97))
t = dv.tendance([(0, 900e9), (j, 950e9), (2 * j, 1000e9)])
verifier("tendance : l'espace libre monte", t[1] is None and t[0] > 0)
verifier("tendance : disque absent ignoré", dv.tendance([(0, None), (j, 1000e9), (2 * j, 990e9), (3 * j, 980e9)]) == (-10.0, 68, 98))

# 12. unités gardées : lecture des fichiers d'ajustement
os.makedirs(os.path.join(dv.UNITES_DIR, "media-x.service.d"))
open(os.path.join(dv.UNITES_DIR, "media-x.service.d", dv.DROPIN), "w").write(
    "[Unit]\nConditionPathIsMountPoint=/srv/media/trident\n[Service]\nExecCondition=/usr/bin/python3 -I /srv/media-stack/scripts/disques-veille.py --garde trident\n")
os.makedirs(os.path.join(dv.UNITES_DIR, "media-y.service.d"))
open(os.path.join(dv.UNITES_DIR, "media-y.service.d", dv.DROPIN), "w").write("[Service]\nExecCondition=/x/disques-veille.py --garde pool\n")
verifier("unités gardées trident", dv.unites_gardees("trident") == ["media-x.service"])
verifier("unités gardées pool", dv.unites_gardees("pool") == ["media-y.service"])

# 13. bilan du matin : ligne d'incident, quarantaine en point à regarder, tendance du Trident
spec = importlib.util.spec_from_file_location("bm", os.path.join(ICI, "..", "bilan-matin.py"))
bm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bm)
d13 = os.path.join(tmp, "bilan")
os.makedirs(d13)
t0 = time.time() - 3600
json.dump({"trident": {"etat": "ok", "incidents": [{"debut": t0, "fin": t0 + 600, "raisons": ["disque absent (débranché ou hors tension)"]}]}},
          open(d13 + "/etat.json", "w"))
open(d13 + "/quarantaine-trident", "w").write("x")
open(d13 + "/releves.jsonl", "w").write(json.dumps({"date": "2026-12-23", "tendance": {"trident": [-20.0, 10, 50]}, "trident": {"libre": 1e12}}) + "\n")
dvb = bm.disques_veille(t0 - 60, d13)
verifier("bilan : incident relu", dvb and dvb["incidents"] and dvb["quarantaines"] == ["trident"])
sb = {"tests": (10, 0, []), "sauvegarde_age_h": 2, "test_sauvegarde": "ok", "restaurations": [], "trident": (95, 1000), "pool": (25, 4000),
      "controle": None, "unites_ko": [], "disques_veille": dvb}
b13 = bm.composer({"debut": t0, "fin": time.time(), "erreurs": [], "messages": [], "arr": None, "langue": {}, "sante": sb})
verifier("bilan : ligne « Disque Trident : incident »", "Disque Trident : incident de" in b13["texte"])
verifier("bilan : quarantaine = point à regarder", "écritures suspendues sur le Trident" in (b13["action"] or ""))
verifier("bilan : tendance dans la santé", "Trident saturé dans ~50 j" in b13["texte"])
verifier("bilan : veille absente = rien", bm.disques_veille(0, os.path.join(tmp, "n-existe-pas")) is None)

print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
