#!/usr/bin/env python3
"""Essai de scripts/fichiers/note_fichier.py : fiches fabriquées, hors ligne."""
import importlib.util, os, sys
RACINE = os.environ.get("MEDIA_STACK_RACINE", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
s = importlib.util.spec_from_file_location("nf", RACINE + "/scripts/fichiers/note_fichier.py"); N = importlib.util.module_from_spec(s); s.loader.exec_module(N)
ok = ko = 0
def verif(nom, c, info=""):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print("ÉCHEC", nom, info)
def piste(fmt, langue="eng", objets=False, sans_perte=False, canaux=6): return {"format": fmt, "langue": langue, "objets": objets, "sans_perte": sans_perte, "canaux": canaux}
def st(langue, image=True): return {"langue": langue, "image": image}
def fiche(nom, couche=None, profil="7", res=2160, audio=None, sts=None, **x):
    f = {"nom_origine": nom, "categorie": "dv", "profil": profil, "couche": couche, "signalements": [],
         "image": {"res": res, "transfert": "PQ", "hdr_format": "Dolby Vision", "audio": audio if audio is not None else [piste("Dolby TrueHD with Dolby Atmos", objets=True, sans_perte=True, canaux=8)],
                   "sous_titres": sts if sts is not None else [st("fre")]}}
    f.update(x); return f
def pts(r, axe): return next(c["points"] for c in r["raisons"] if c["axe"] == axe)

fel = N.note_fichier(fiche("Film.2020.UHD.BluRay.REMUX.DV.TrueHD.Atmos-ABC", "FEL"), {"langue_vo": "eng"})
mel = N.note_fichier(fiche("Film.2020.UHD.BluRay.REMUX.DV.TrueHD.Atmos-ABC", "MEL"), {"langue_vo": "eng"})
verif("FEL > MEL", fel["note"] > mel["note"], (fel["note"], mel["note"]))
verif("remux + FEL + Atmos : A, complète", fel["lettre"] == "A" and not fel["partielle"] and fel["mesure_pct"] == 100, fel)
web = N.note_fichier(fiche("Film.2020.2160p.WEB-DL.DV.DDP5.1-XYZ", "FEL"), {"langue_vo": "eng"})
verif("remux avant WEB", fel["note"] > web["note"])
fel_sans = N.note_fichier(fiche("A.REMUX-X", "FEL", audio=[piste("DTS-HD MA", sans_perte=True)]), {"langue_vo": "eng"})
mel_atmos = N.note_fichier(fiche("A.REMUX-X", "MEL"), {"langue_vo": "eng"})
verif("vrai FEL avant l'Atmos", fel_sans["note"] > mel_atmos["note"], (fel_sans["note"], mel_atmos["note"]))
imax = N.note_fichier(fiche("Film.IMAX.2020.REMUX.DV-X", "MEL"), {"langue_vo": "eng"})
longue = N.note_fichier(fiche("Film.Extended.2020.REMUX.DV-X", "MEL"), {"langue_vo": "eng"})
verif("IMAX >= longue > normale", imax["note"] >= longue["note"] > mel_atmos["note"], (imax["note"], longue["note"], mel_atmos["note"]))
verif("IMAX : raison dite", any("IMAX" in c["texte"] for c in imax["raisons"]))
sd = dict(profil="aucun", res=480, categorie="4k", audio=[piste("AAC", "jpn", canaux=2)], sts=[st("fre", False)])
a43 = N.note_fichier(fiche("Serie.DVDRip-X", **sd), {"anime_43": True, "langue_vo": "jpn"})
a_ = N.note_fichier(fiche("Serie.DVDRip-X", **sd), {"langue_vo": "jpn"})
verif("animé 4:3 ne perd rien en image", pts(a43, "resolution") == 10 and pts(a43, "dynamique") == 22 and a43["note"] > a_["note"], (a43["note"], a_["note"]))
fr = N.note_fichier(fiche("Film.FR.1080p.BluRay-X", profil="aucun", res=1080, audio=[piste("AC-3", "fre")], sts=[]), {"langue_vo": "fra"})
verif("film français en VF : langues complètes, ST non exigés", pts(fr, "langues") == 10 and [c for c in fr["raisons"] if c["axe"] == "sous-titres"][0]["max"] == 0, fr["raisons"])
vo_seule = N.note_fichier(fiche("Film.REMUX-X", "FEL", audio=[piste("TrueHD", "eng", True, True)]), {"langue_vo": "eng"})
verif("film étranger sans VF : langues 6/10", pts(vo_seule, "langues") == 6)
vide = N.note_fichier(None)
verif("aucune mesure : pas de note, lettre ?", vide["note"] is None and vide["lettre"] == "?" and vide["partielle"], vide)
nan = N.note_fichier(fiche("Film.REMUX-X", "FEL", res=float("nan")), {})
verif("NaN : résolution non mesurée, note partielle", "resolution" in nan["non_mesure"] and nan["partielle"], nan["non_mesure"])
verif("plancher <= note quand partielle", nan["plancher"] <= nan["note"])
sans_source = N.note_fichier(fiche(None, "FEL"), {})
verif("source inconnue : non mesurée, plancher sous la note", "source" in sans_source["non_mesure"] and sans_source["plancher"] < sans_source["note"])
faux = N.note_fichier(fiche("Film.REMUX-X", "FEL", signalements=[{"code": "faux-remux"}]), {"langue_vo": "eng"})
verif("faux remux : compté Blu-ray", pts(faux, "source") == 22 and pts(faux, "source") < pts(fel, "source"))
verif("informatif seulement", fel["informatif"] is True)

# --- relecture : langues régionales, langue d'origine, SDR, nf, IMAX Enhanced
reg = N.note_fichier(fiche("Film.REMUX-X", "FEL", audio=[piste("TrueHD", "en-US", True, True), piste("AC-3", "fr-FR")], sts=[st("fr-CA", False)]), {"langue_vo": "en-US"})
verif("fr-FR et en-US reconnus : VO et VF présentes", pts(reg, "langues") == 10, reg["raisons"])
verif("fr-CA reconnu : sous-titres français en texte", pts(reg, "sous-titres") == 7, reg["raisons"])
verif("norm_langue", [N.norm_langue(x) for x in ("fr-fr", "FRA", "French", "en_GB", "zh-hans", "und", "zxx", None)] == ["fre", "fre", "fre", "eng", "chi", None, None, None])
frr = N.note_fichier(fiche("Film.FR.BluRay-X", profil="aucun", res=1080, audio=[piste("AC-3", "fr-FR")], sts=[]), {"langue_vo": "fr-FR"})
verif("film français (fr-FR) en VF : complet", pts(frr, "langues") == 10, frr["raisons"])
f_son = fiche("Film.REMUX-X", "FEL", audio=[piste("TrueHD", "eng", True, True), piste("AC-3", "fre")]); f_son["image"]["son_vo"] = {"langue": "en-us"}
verif("langue_vo absente : image.son_vo.langue", pts(N.note_fichier(f_son, {}), "langues") == 10, N.note_fichier(f_son, {})["raisons"])
sans_vo = N.note_fichier(fiche("Film.REMUX-X", "FEL", audio=[piste("TrueHD", "eng", True, True)]), {})
verif("langue d'origine inconnue : langues non mesurées, pas « VO seule »", "langues" in sans_vo["non_mesure"] and sans_vo["partielle"], sans_vo["raisons"])
sdr = fiche("Film.1080p.BluRay-X", profil="aucun", res=1080, categorie="4k"); sdr["image"]["transfert"] = "SDR"
n1, n2 = N.note_fichier(sdr, {"langue_vo": "eng"}), N.note_fichier(sdr, {"langue_vo": "eng", "version_hdr_connue": True})
verif("SDR sans version HDR connue : neutre, dit en clair", [c for c in n1["raisons"] if c["axe"] == "dynamique"][0]["max"] == 0 and "SDR" in [c for c in n1["raisons"] if c["axe"] == "dynamique"][0]["texte"] and "dynamique" not in n1["non_mesure"], n1["raisons"])
verif("SDR avec version HDR connue : pénalisé", pts(n2, "dynamique") == 0 and [c for c in n2["raisons"] if c["axe"] == "dynamique"][0]["max"] == 22 and n2["note"] < n1["note"], (n1["note"], n2["note"]))
verif("« nf » seulement comme mot", N._source("Film.Infinity.Nfx.1080p", None, set()) == "autre" and N._source("Film.1080p.NF.x264", None, set()) == "web-dl")
enh = N.note_fichier(fiche("Film.IMAX.Enhanced.REMUX-X", "MEL"), {"langue_vo": "eng"})
verif("« IMAX Enhanced » : pas de bonus IMAX", not [c for c in enh["raisons"] if c["axe"] == "edition"], enh["raisons"])
verif("vrai IMAX encore reconnu", [c for c in N.note_fichier(fiche("Film.IMAX.REMUX-X", "MEL"), {"langue_vo": "eng"})["raisons"] if c["axe"] == "edition"])
N.TABLE["son"]["echelle"]["truehd-atmos"] = 0
verif("pondération dans la table", N.note_fichier(fiche("A.REMUX-X", "FEL"), {"langue_vo": "eng"})["note"] < fel["note"])
print("note-fichier-test : %d ok, %d échec(s)" % (ok, ko)); sys.exit(1 if ko else 0)
