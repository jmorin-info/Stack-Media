#!/usr/bin/env python3
"""Tests HORS LIGNE (sante-fichiers-20261224) des règles du contrôle « Santé des fichiers » (scripts/integrite-biblio.py).

Sorties de ffprobe fabriquées, dossiers et .srt dans un dossier temporaire, état d'écoute des langues fourni par le test : aucun
fichier vidéo lu, aucun conteneur lancé, aucun accès à Radarr / Sonarr / Bazarr / ntfy / la box.
Couvre : périmètre (« ... » dans un titre), bonus courts non « tronqués », version longue = information, règle de langue et ses
replis (VF seule = information ; VF absente d'un dessin animé ou d'un film français = à traiter), piste « qaa », étiquette « sp  »,
piste sans étiquette entendue, sous-titres FR / EN, sous-titre décalé d'un fichier VF, niveaux et exceptions dans le rapport,
recontrôle quand un sous-titre change. Lancement : python3 -I sante-fichiers-test.py (code 0 = tout vert)."""
import importlib.util, json, os, shutil, sys, tempfile, time

sys.dont_write_bytecode = True
sys.path.insert(0, "/srv/media-stack/scripts")
sp = importlib.util.spec_from_file_location("integ", "/srv/media-stack/scripts/integrite-biblio.py")
I = importlib.util.module_from_spec(sp)
sp.loader.exec_module(I)

TMP = tempfile.mkdtemp(prefix="sante-fichiers-test-")
I.EXCEPTIONS = TMP + "/exceptions.json"
I.ETAT = TMP + "/etat.json"
I.RAPPORT = TMP + "/rapport.json"
I.JOURNAL = TMP + "/journal.log"
ECHECS = []


def verifier(nom, cond):
    print(("[OK] " if cond else "[ECHEC] ") + nom)
    if not cond:
        ECHECS.append(nom)


def probe(duree, audio=(), soust=(), video=True):
    st = ([{"codec_type": "video", "codec_name": "h264"}] if video else [])
    st += [{"codec_type": "audio", "tags": ({"language": l} if l is not None else {})} for l in audio]
    st += [{"codec_type": "subtitle", "tags": {"language": l}, "disposition": {"forced": 0}} for l in soust]
    return {"format": {"duration": str(duree)}, "streams": st}


def fichier(nom, srt=None, srt_fin=None):
    d = tempfile.mkdtemp(dir=TMP)
    h = os.path.join(d, nom)
    open(h, "w").close()
    if srt:
        with open(os.path.join(d, os.path.splitext(nom)[0] + srt), "w") as f:
            f.write("1\n00:00:01,000 --> 00:00:02,000\nBonjour\n\n2\n%s --> %s\nFin\n\n" % (srt_fin, srt_fin))
    return h


def x_(type_="movie", lang="English", genres=(), serie_type=None, runtime=100, nom="Film.mkv"):
    return {"cle": "m:1", "type": type_, "chemin": "/data/library/movies/" + nom, "taille": 2 * 10 ** 9, "titre": "Essai", "runtime_min": runtime,
            "arr": {"originalLanguage": {"name": lang}, "genres": list(genres), "seriesType": serie_type}}


def analyse(x, pr, hote, ent=None, taille=2 * 10 ** 9, fin=""):
    return I.analyser(x, pr, fin, taille, hote, entendues=ent or {})[0]


def cats(pb, niveau=None):
    return sorted(p["cat"] for p in pb if niveau is None or p.get("niveau", "a-traiter") == niveau)


# 1. périmètre : « ... » dans un titre n'est plus une remontée de dossier
verifier("titre avec « ... » dans le périmètre", I.admis("/srv/media/trident/Séries/Naruto/Season 04/Naruto - S04E14 - Ino, Shika, Chô... La Nouvelle Formation !.mp4"))
verifier("remontée « /../ » toujours refusée", not I.admis("/srv/media/trident/Séries/../Dossier privé 1/x.mkv"))
verifier("dossier privé toujours refusé", not I.admis("/srv/media/trident/Films/Dossier privé 1/x.mkv"))

# 2. tronqué : bonus court entier / film géré minuscule
h = fichier("Extra.mkv")
pb = analyse(dict(x_(), type="hors"), probe(150, ["eng"]), h, taille=4 * 1024 * 1024)
verifier("bonus de 2 min 30 de 4 Mo (hors Arr) : pas « tronqué »", cats(pb) == [])
pb = analyse(dict(x_(), type="hors"), probe(1800, ["eng"]), h, taille=4 * 1024 * 1024)
verifier("fichier hors Arr de 4 Mo qui prétend durer 30 min : tronqué", cats(pb) == ["tronque"])
pb = analyse(x_(), probe(6000, ["eng"], ["fre"]), h, taille=4 * 1024 * 1024)
verifier("film géré minuscule : toujours tronqué", "tronque" in cats(pb))
pb = analyse(x_(), probe(6000, ["eng"], ["fre"]), h, fin="[matroska] Invalid data found when processing input")
verifier("fin illisible : tronqué", "tronque" in cats(pb, "a-traiter"))

# 3. durée
pb = analyse(x_(runtime=179), probe(13691, ["eng", "fre"], ["fre"]), h)
verifier("version longue (3 h 48 pour 2 h 59) : information", cats(pb, "info") == ["duree"] and cats(pb, "a-traiter") == [])
pb = analyse(x_(runtime=132), probe(4637, ["eng", "fre"], ["fre"]), h)
verifier("1 h 17 pour 2 h 12 : à traiter", cats(pb, "a-traiter") == ["duree"])

# 4. langues
pb = analyse(x_(), probe(6000, ["fre"]), fichier("F.mkv"))
verifier("prise de vues réelles VF seule : information (repli admis), pas de sous-titres demandés", cats(pb, "a-traiter") == [] and cats(pb, "info") == ["audio"])
pb = analyse(x_(), probe(6000, ["fre", "qaa"]), fichier("F.mkv"))
verifier("piste « qaa » = VO : rien à signaler sur l'audio", "audio" not in cats(pb))
pb = analyse(x_(lang="Spanish"), probe(6000, ["fre", "sp "]), fichier("F.mkv"))
verifier("étiquette « sp  » = espagnol (VO présente)", "audio" not in cats(pb))
pb = analyse(x_(lang="French"), probe(6000, ["eng"]), fichier("F.mkv"))
verifier("film français sans VF : à traiter, gravité 1", cats(pb, "a-traiter") == ["audio"] and pb[0]["gravite"] == 1)
pb = analyse(x_(genres=["Animation", "Family"]), probe(6000, ["eng"], ["fre"]), fichier("F.mkv"))
verifier("dessin animé sans VF : à traiter, gravité 1 (Enfants)", [p["gravite"] for p in pb if p["cat"] == "audio" and p["niveau"] == "a-traiter"] == [1])
pb = analyse(x_(genres=["Animation"]), probe(6000, ["fre"]), fichier("F.mkv"))
verifier("dessin animé VF seule : MULTi incomplet = information", cats(pb, "info") == ["audio"] and cats(pb, "a-traiter") == [])
sx = dict(x_(type_="episode", lang="Japanese", genres=["Animation", "Family"], serie_type="anime", runtime=23), cle="e:1")
pb = analyse(sx, probe(1400, ["fre"]), fichier("E.mkv"))
verifier("animé familial VF seule : information", cats(pb, "a-traiter") == [] and "Enfants" in pb[0]["texte"])
pb = analyse(sx, probe(1400, ["eng"]), fichier("E.mkv"))
verifier("animé doublé en anglais seulement, sans ST FR : à traiter une fois (audio), sous-titres en information", cats(pb, "a-traiter") == ["audio"] and cats(pb, "info") == ["sous-titres"])
pb = analyse(sx, probe(1400, ["eng", None]), fichier("E.mkv"), ent={1: "jpn"})
verifier("piste sans étiquette entendue en japonais : audio conforme, seuls les ST FR manquent",
         cats(pb, "a-traiter") == ["sous-titres"])
pb = analyse(sx, probe(1400, ["eng", None]), fichier("E.mkv"))
verifier("piste sans étiquette non écoutée : japonais « non confirmé » = information", cats(pb, "info") == ["audio"])
pb = analyse(x_(), probe(6000, ["eng"], ["eng"]), fichier("F.mkv"))
verifier("VO + ST EN sans ST FR : information (repli admis)", cats(pb, "info") == ["sous-titres"] and cats(pb, "a-traiter") == [])
pb = analyse(x_(), probe(6000, ["eng"]), fichier("F.mkv", srt=".en.srt", srt_fin="01:30:00,000"))
verifier("VO + .en.srt externe : information", cats(pb, "info") == ["sous-titres"])
pb = analyse(x_(), probe(6000, ["eng"]), fichier("F.mkv"))
verifier("VO seule sans aucun sous-titre : à traiter", cats(pb, "a-traiter") == ["sous-titres"])
pb = analyse(x_(), probe(6000, ["eng", "fre"]), fichier("F.mkv"))
verifier("VO + VF sans ST FR : information", cats(pb, "info") == ["sous-titres"] and cats(pb, "a-traiter") == [])
pb = analyse(x_(), probe(6000, ["eng"]), fichier("F.mkv", srt=".fr.srt", srt_fin="01:39:00,000"))
verifier("VO + .fr.srt calé : rien", pb == [])

bx = dict(sx, arr=dict(sx["arr"], bazarr_vide="Rien à chercher : ST FR incrustés ou animé en VF"))
pb = analyse(bx, probe(1400, ["jpn"]), fichier("E.mkv"))
verifier("profil Bazarr « rien à chercher » (ST incrustés) : information", cats(pb, "info") == ["sous-titres"] and cats(pb, "a-traiter") == [])

# 5. sous-titres décalés
pb = analyse(x_(), probe(6000, ["eng"]), fichier("F.mkv", srt=".fr.srt", srt_fin="01:44:10,000"))
verifier("dernier sous-titre 4 min après la fin : décalé, à traiter", cats(pb, "a-traiter") == ["desynchro"] and "1:44:10" in pb[0]["texte"])
verifier("le nom complet du sous-titre est gardé (pour le recontrôle)", pb[0].get("fichier_st", "").endswith(".fr.srt"))
pb = analyse(x_(), probe(6000, ["fre"]), fichier("F.mkv", srt=".fr.srt", srt_fin="01:44:10,000"))
verifier("sous-titre décalé d'un fichier VF seule : information", cats(pb, "info") == ["audio", "desynchro"] and cats(pb, "a-traiter") == [])
verifier("hms précis à la seconde", I.hms(2524) == "42:04" and I.hms(7858) == "2:10:58")

# 6. rapport : niveaux, compteurs, exceptions
etat = {"res": {
    "m:1": {"titre": "A", "type": "movie", "pb": [{"cat": "duree", "texte": "x", "niveau": "info", "gravite": 3}]},
    "m:2": {"titre": "B", "type": "movie", "pb": [{"cat": "audio", "texte": "VF absente", "niveau": "a-traiter", "gravite": 1}]},
    "m:3": {"titre": "C", "type": "movie", "pb": [{"cat": "duree", "texte": "fichier de 1 h 48, TMDb annonce 2 h 28"}]},
    "e:4": {"titre": "D S01E01", "type": "episode", "pb": [{"cat": "desynchro", "texte": "ancien format sans niveau"}]}}, "total": 10}
json.dump({"m:3": {"duree": "fiche TMDb erronée (vérifié le 24/12)"}}, open(I.EXCEPTIONS, "w"))
r = I.rapport(etat)
c = {k["cat"]: (k["n"], k["n_info"]) for k in r["compteurs"]}
verifier("n_problemes = à traiter seulement (2 sur 4)", r["n_problemes"] == 2 and r["n_information"] == 2 and r["n_signalements"] == 4)
verifier("compteurs par catégorie : à traiter / information", c["duree"] == (0, 2) and c["audio"] == (1, 0) and c["desynchro"] == (1, 0))
verifier("exception vérifiée : information avec sa raison", any(p.get("verifie") and p["cle"] == "m:3" and p["niveau"] == "info" for p in r["problemes"]))
verifier("à traiter d'abord, par gravité", [p["cle"] for p in r["problemes"]][:2] == ["m:2", "e:4"])
verifier("ancien résultat sans niveau = à traiter (rien caché)", any(p["cle"] == "e:4" and p["niveau"] == "a-traiter" for p in r["problemes"]))

# 7. recontrôle quand un sous-titre arrive ou change
d = tempfile.mkdtemp(dir=TMP)
I.RACINES = I.RACINES + [("/data/test/", d + "/")]
I.INTERDITS = I.INTERDITS
open(os.path.join(d, "S.mkv"), "w").close()
r0 = {"chemin": "/data/test/S.mkv", "t": int(time.time()) + 5, "pb": [{"cat": "sous-titres", "texte": "x"}]}
verifier("rien de neuf : pas de recontrôle", not I.st_change(r0))
open(os.path.join(d, "S.fr.srt"), "w").close()
r0["t"] = int(time.time()) - 5
verifier("nouveau .fr.srt après le contrôle : recontrôle", I.st_change(r0))
verifier("fichier sans problème de sous-titres : pas concerné", not I.st_change(dict(r0, pb=[{"cat": "audio", "texte": "x"}])))

# 7 bis. sous-titres intégrés sans étiquette (langue reconnue par le contenu) et sous-titres français générés (.ia.fr.srt)
EN_T = "1\n00:01:00,000 --> 00:01:02,000\n" + "What are you doing here? I don't know what you want, but this is not the way. " * 4
FR_T = "Dialogue: 0,0:01:00.00,0:01:02.00,Default,,0,0,0,,{\\i1}Qu'est-ce que tu fais là ? Je ne sais pas ce que vous voulez, mais c'est pas la bonne voie.{\\i0}\n" * 4
verifier("texte anglais reconnu", I.langue_texte(EN_T) == "eng")
verifier("texte français (ASS) reconnu", I.langue_texte(FR_T) == "fre")
verifier("texte trop court : indécis", I.langue_texte("Naruto ! Sasuke !") is None)
verifier("texte mêlé à parts égales : indécis", I.langue_texte(EN_T[:200] + FR_T[:300]) in (None, "eng", "fre"))
xa = x_(type_="episode", lang="Japanese", genres=("Animation",), serie_type="anime", runtime=23, nom="Anime.mkv")
pr = probe(1400, audio=("jpn",), soust=(None,))
pr["streams"][-1]["tags"] = {}
pb_und = analyse(xa, pr, fichier("Anime.mkv"))
pr["streams"][-1]["_langue_devinee"] = "eng"
pb_dev, inf_dev = I.analyser(xa, pr, "", 2 * 10 ** 9, fichier("Anime.mkv"), entendues={})
verifier("animé, ST sans étiquette non reconnus : à traiter", "sous-titres" in cats(pb_und, "a-traiter"))
verifier("animé, ST sans étiquette reconnus anglais : repli admis (information)",
         "sous-titres" not in cats(pb_dev, "a-traiter") and any("anglais présents" in p["texte"] for p in pb_dev) and inf_dev["st_devinees"] == ["eng"])
h_ia = fichier("Anime.mkv")
open(h_ia[:-4] + ".ia.fr.srt", "w").close()
pb_ia, inf_ia = I.analyser(xa, probe(1400, audio=("jpn",)), "", 2 * 10 ** 9, h_ia, entendues={})
verifier("ST français généré : information « français généré », pas « français »",
         inf_ia["st_fr_genere"] and any(p.get("genere") and "français généré" in p["texte"] for p in pb_ia) and "sous-titres" not in cats(pb_ia, "a-traiter"))
h_vrai = fichier("Anime.mkv")
open(h_vrai[:-4] + ".ia.fr.srt", "w").close()
open(h_vrai[:-4] + ".fr.srt", "w").close()
pb_v, inf_v = I.analyser(xa, probe(1400, audio=("jpn",)), "", 2 * 10 ** 9, h_vrai, entendues={})
verifier("vrai ST français à côté du généré : français, sans mention « généré »", not inf_v["st_fr_genere"] and not any(p.get("genere") for p in pb_v))

# 8. animes-vo.py (épisodes d'animés en doublage anglais seul) : logique pure, sans Sonarr ni débrideur
sp2 = importlib.util.spec_from_file_location("avo", "/srv/media-stack/scripts/sante-fichiers/animes-vo.py")
AV = importlib.util.module_from_spec(sp2)
sp2.loader.exec_module(AV)
ei = {"res": {
    "e:10": {"type": "episode", "pb": [{"cat": "audio", "niveau": "a-traiter", "texte": "ni japonais ni VF (pistes : eng)"}]},
    "e:2": {"type": "episode", "pb": [{"cat": "audio", "niveau": "info", "texte": "ni japonais ni VF (pistes : eng)"}]},
    "e:3": {"type": "episode", "pb": [{"cat": "sous-titres", "niveau": "a-traiter", "texte": "japonais sans sous-titres"}]},
    "m:4": {"type": "movie", "pb": [{"cat": "audio", "niveau": "a-traiter", "texte": "ni japonais ni VF (pistes : eng)"}]},
    "e:9": {"type": "episode", "pb": [{"cat": "audio", "niveau": "a-traiter", "texte": "ni japonais ni VF (pistes : eng)"}]}}}
verifier("animés : seuls les épisodes « ni japonais ni VF » à traiter", AV.cibles(ei) == ["e:9", "e:10"])
f_, eps = AV.file_de([(91, 15, 1), (91, 15, 2), (76, 3, 5), (91, 17, 1), (91, 17, 2), (91, 17, 3)])
verifier("animés : file par saison, la plus touchée d'abord", f_ == ["serie:91:17", "serie:91:15", "serie:76:3"] and eps["serie:91:15"] == {1, 2})
verifier("animés : japonais + VF accepté", AV.acceptable(["eng", "fre", "jpn"], False)[0])
verifier("animés : japonais + ST FR accepté", AV.acceptable(["jpn"], True)[0])
verifier("animés : japonais sans VF ni ST FR refusé", not AV.acceptable(["jpn", "eng"], False)[0])
verifier("animés : MULTi sans japonais refusé", not AV.acceptable(["eng", "fre"], True)[0])
pj = {"streams": [{"codec_type": "subtitle", "tags": {"language": "fre", "title": "Forced"}}]}
verifier("animés : ST FR forcés seuls = pas de ST FR", not AV.sous_titres_fr(pj))
pj["streams"].append({"codec_type": "subtitle", "tags": {"LANGUAGE": "fra", "title": "Complets"}})
verifier("animés : ST FR complets reconnus", AV.sous_titres_fr(pj))
t0 = 10 ** 9
et_ = {"serie:1:1": {"statut": "fait"}, "serie:1:2": {"statut": "aucune", "t": t0 - 86400}, "serie:1:3": {"statut": "attente", "t": t0 - 3600}}
verifier("animés : « aucune » retentée après 7 jours seulement", AV.prochaine(["serie:1:1", "serie:1:2", "serie:1:3"], et_, t0) is None)
verifier("animés : « aucune » de plus de 7 jours retentée", AV.prochaine(["serie:1:2"], {"serie:1:2": {"statut": "aucune", "t": t0 - 8 * 86400}}, t0) == "serie:1:2")
verifier("animés : saison nouvelle tentée", AV.prochaine(["serie:1:1", "serie:1:4"], et_, t0) == "serie:1:4")
verifier("animés : saison en file = occupée", AV.occupee(91, 17, [{"seasonNumber": 17}], []) != "")
tk = [{"genre": "tv", "id": 91, "etat": "envoye", "saison": None, "faits": [17]}]
verifier("animés : ticket envoyé sur S17 bloque S17", AV.occupee(91, 17, [], tk) != "")
verifier("animés : ticket envoyé sur S17 ne bloque pas S15", AV.occupee(91, 15, [], tk) == "")
verifier("animés : ticket en recherche sur toute la série bloque S15", AV.occupee(91, 15, [], [dict(tk[0], etat="demande", faits=[])]) != "")

shutil.rmtree(TMP, ignore_errors=True)
print("%d échec(s)" % len(ECHECS))
sys.exit(1 if ECHECS else 0)
