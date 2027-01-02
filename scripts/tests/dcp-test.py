#!/usr/bin/env python3
"""dcp-test.py (dcp-20270102) : essais HORS LIGNE de scripts/dcp.py et de la reconnaissance des DCP par disques.py, rangement-normalise.py,
arrivee-disques.py et disques-evenements.py. Tout se passe dans un dossier temporaire ; titres INVENTÉS ; aucun réseau, aucun vrai disque.

Le DCP d'essai (SMPTE, deux bobines de 2 s en 1998×1080 à 24 i/s) est fabriqué avec /usr/bin/ffmpeg :
  - image : VRAI MXF OP-Atom en JPEG 2000 « digital cinema 2K », xyz12le (libopenjpeg, profil cinema2k) ; la bobine 1 est un aplat du
    blanc de référence D65 à 48 cd/m² (pour contrôler la couleur), la bobine 2 une mire ; la bobine 1 a une image de plus au début
    (EntryPoint 1) pour vérifier le découpage de la CPL ;
  - son : PCM 24 bits 48 kHz en 5.1 (une fréquence par canal). Le muxer MXF de ffmpeg refuse un MXF de son seul à plusieurs canaux
    (« exactly one video stream and it must be the first one » ; OP-Atom n'admet qu'un canal) : le MXF de son de l'essai porte donc en plus
    une image JPEG 2000 minuscule, que dcp.py ignore (il ne prend que la première piste son, -map N:a:0, comme dans un vrai MXF de son) ;
  - sous-titres : FAUX MXF (clé de partition MXF + XML SMPTE 428-7 en clair) : ffmpeg ne sait pas écrire un MXF de sous-titres ; dcp.py en
    extrait le XML comme d'un vrai ;
  - ASSETMAP.xml, VOLINDEX.xml, PKL (vraies empreintes SHA-1 en base64), CPL SMPTE.
Variantes : chiffré (KeyId dans la CPL), incomplet (un MXF manquant), corrompu (une empreinte fausse dans le PKL), Interop (lecture seule).
usage : python3 -I scripts/tests/dcp-test.py    (code 0 = vert)"""
import atexit, base64, hashlib, importlib.util, json, os, shutil, struct, subprocess, sys, tempfile, uuid

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
SCRIPTS = os.path.join(PILE, "scripts")
FFMPEG, FFPROBE = "/usr/bin/ffmpeg", "/usr/bin/ffprobe"
T = tempfile.mkdtemp(prefix="dcp-test-")
atexit.register(shutil.rmtree, T, True)                                  # dossier temporaire retiré même après une erreur
os.environ.update(MEDIA_DISQUES=os.path.join(T, "registre.json"), MEDIA_DISQUES_COPIES=os.path.join(T, "copies.json"),
                  DCP_DONNEES=os.path.join(T, "donnees"), MEDIA_DISQUES_BOX=os.path.join(T, "box-absent.json"))
N, ECHECS = [0], []


def verifier(nom, ok, detail=""):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else "  [%s]" % detail))
    if not ok:
        ECHECS.append(nom)


def charger(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, os.path.join(SCRIPTS, fichier))
    m = importlib.util.module_from_spec(spec)
    sys.path.insert(0, SCRIPTS)
    spec.loader.exec_module(m)
    return m


DCP = charger("dcp", "dcp.py")
D = DCP.D


def ff(*args):
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-y"] + list(args), capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-500:])


def instantane(racine):
    out = []
    for d, ds, fs in os.walk(racine):
        for x in ds + fs:
            p = os.path.join(d, x)
            st = os.lstat(p)
            out.append((p, st.st_size, st.st_mtime_ns))
    return sorted(out)


def lancer(*args, env=None):
    r = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "dcp.py")] + list(args), capture_output=True, text=True, timeout=900,
                       env=dict(os.environ, **(env or {})))
    return r.returncode, r.stdout + r.stderr


# ------------------------------------------------------------------------------------------------------------------ fabrication
W, H, IPS = 1998, 1080, 24
BLANC_XYZ = (0.9505 * 48, 48.0, 1.089 * 48)
CANAUX = ("L", "R", "C", "LFE", "Ls", "Rs")
FREQS = (300, 500, 700, 60, 1100, 1300)
NS_CPL, NS_PKL, NS_AM = ("http://www.smpte-ra.org/schemas/429-7/2006/CPL", "http://www.smpte-ra.org/schemas/429-8/2007/PKL",
                         "http://www.smpte-ra.org/schemas/429-9/2007/AM")
TITRE_DCI = "LEPHAREINVENTE_FTR_F_FR-FR_FR-U_51_2K_ESSAI_20270102_LABO_SMPTE_OV"


def code12(v):
    return round(((v / 52.37) ** (1 / 2.6)) * 4095)


def fabriquer_mxf(modele):
    os.makedirs(modele, exist_ok=True)
    x, y, z = (code12(v) for v in BLANC_XYZ)
    brut = os.path.join(modele, "blanc.raw")
    with open(brut, "wb") as f:
        f.write(struct.pack("<HHH", x << 4, y << 4, z << 4) * (W * H) * 50)
    j2k = ["-c:v", "libopenjpeg", "-cinema_mode", "2k_24", "-profile:v", "cinema2k"]
    ff("-f", "rawvideo", "-pix_fmt", "xyz12le", "-s", "%dx%d" % (W, H), "-framerate", str(IPS), "-i", brut, *j2k, "-f", "mxf_opatom",
       os.path.join(modele, "image1.mxf"))
    os.unlink(brut)
    ff("-f", "lavfi", "-i", "testsrc2=s=%dx%d:r=%d:d=2" % (W, H, IPS), "-pix_fmt", "xyz12le", *j2k, "-f", "mxf_opatom", os.path.join(modele, "image2.mxf"))
    for n, duree in ((1, 50), (2, 48)):
        entrees = ["-f", "lavfi", "-i", "color=c=black:s=64x64:r=24:d=%s" % (duree / 24)]
        for fr in FREQS:
            entrees += ["-f", "lavfi", "-i", "sine=f=%d:r=48000:d=%s" % (fr, duree / 24)]
        ff(*entrees, "-filter_complex", "".join("[%d:a]" % (i + 1) for i in range(6)) + "join=inputs=6:channel_layout=5.1(side)[a]",
           "-map", "0:v", "-map", "[a]", "-c:v", "libopenjpeg", "-numresolution", "3", "-pix_fmt", "xyz12le", "-c:a", "pcm_s24le", "-f", "mxf",
           os.path.join(modele, "son%d.mxf" % n))


def xml_sous_titres(texte, debut, fin, rid):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<SubtitleReel xmlns="http://www.smpte-ra.org/schemas/428-7/2010/DCST">'
            "<Id>urn:uuid:%s</Id><ContentTitleText>%s</ContentTitleText><ReelNumber>1</ReelNumber><Language>fr</Language>"
            "<EditRate>24 1</EditRate><TimeCodeRate>24</TimeCodeRate><StartTime>00:00:00:00</StartTime><SubtitleList>"
            '<Font ID="f" Size="42"><Subtitle SpotNumber="1" TimeIn="%s" TimeOut="%s" FadeUpTime="00:00:00:00" FadeDownTime="00:00:00:00">'
            '<Text Valign="bottom" Vposition="16">%s</Text><Text Valign="bottom" Vposition="8"><Font Italic="yes">seconde ligne</Font></Text>'
            "</Subtitle></Font></SubtitleList></SubtitleReel>" % (rid, TITRE_DCI, debut, fin, texte))


def sha1(p):
    return base64.b64encode(hashlib.sha1(open(p, "rb").read()).digest()).decode()


def fabriquer_dcp(dossier, modele, chiffre=False, titre=TITRE_DCI):
    os.makedirs(dossier)
    ids = {k: str(uuid.uuid4()) for k in ("cpl", "pkl", "i1", "i2", "s1", "s2", "t1", "t2", "r1", "r2", "cle")}
    for k, f in (("i1", "image1.mxf"), ("i2", "image2.mxf"), ("s1", "son1.mxf"), ("s2", "son2.mxf")):
        shutil.copyfile(os.path.join(modele, f), os.path.join(dossier, "%s_%s" % (k, f)))
    for k, (a, b, t) in (("t1", ("00:00:00:12", "00:00:01:12", "Premiere bobine")), ("t2", ("00:00:00:06", "00:00:01:18", "Deuxieme bobine"))):
        with open(os.path.join(dossier, "%s_sous-titres.mxf" % k), "wb") as f:
            f.write(b"\x06\x0e\x2b\x34\x02\x05\x01\x01\x0d\x01\x02\x01\x01\x02\x04\x00" + b"\x00" * 64)       # FAUX MXF : clé de partition
            f.write(xml_sous_titres(t, a, b, ids[k]).encode())
            f.write(b"\x00" * 32)
    fichiers = {"i1": "i1_image1.mxf", "i2": "i2_image2.mxf", "s1": "s1_son1.mxf", "s2": "s2_son2.mxf", "t1": "t1_sous-titres.mxf",
                "t2": "t2_sous-titres.mxf"}
    empreintes = {k: sha1(os.path.join(dossier, f)) for k, f in fichiers.items()}
    cle = "<KeyId>urn:uuid:%s</KeyId>" % ids["cle"] if chiffre else ""

    def actif(balise, k, intr, entree, extra=""):
        return ("<%s><Id>urn:uuid:%s</Id><EditRate>24 1</EditRate><IntrinsicDuration>%d</IntrinsicDuration><EntryPoint>%d</EntryPoint>"
                "<Duration>48</Duration>%s<Hash>%s</Hash>%s</%s>" % (balise, ids[k], intr, entree, cle, empreintes[k], extra, balise))
    reels = ""
    for n, (i, s, t, intr, e) in enumerate((("i1", "s1", "t1", 50, 1), ("i2", "s2", "t2", 48, 0)), 1):
        reels += ("<Reel><Id>urn:uuid:%s</Id><AssetList>" % ids["r%d" % n] +
                  ('<meta:CompositionMetadataAsset xmlns:meta="http://www.smpte-ra.org/schemas/429-16/2014/CPL-Metadata"><meta:MainSoundConfiguration>'
                   "51/L,R,C,LFE,Ls,Rs</meta:MainSoundConfiguration></meta:CompositionMetadataAsset>" if n == 1 else "") +
                  actif("MainPicture", i, intr, e, "<FrameRate>24 1</FrameRate><ScreenAspectRatio>1998 1080</ScreenAspectRatio>") +
                  actif("MainSound", s, intr, e) + actif("MainSubtitle", t, 48, 0, "<Language>fr</Language>") + "</AssetList></Reel>")
    cpl = ('<?xml version="1.0" encoding="UTF-8"?>\n<CompositionPlaylist xmlns="%s"><Id>urn:uuid:%s</Id><AnnotationText>%s</AnnotationText>'
           "<IssueDate>2027-01-02T10:00:00+01:00</IssueDate><ContentTitleText>%s</ContentTitleText><ContentKind>feature</ContentKind>"
           "<ReelList>%s</ReelList></CompositionPlaylist>" % (NS_CPL, ids["cpl"], titre, titre, reels))
    open(os.path.join(dossier, "CPL_%s.xml" % ids["cpl"]), "w").write(cpl)
    fichiers["cpl"] = "CPL_%s.xml" % ids["cpl"]
    empreintes["cpl"] = sha1(os.path.join(dossier, fichiers["cpl"]))
    pkl = '<?xml version="1.0" encoding="UTF-8"?>\n<PackingList xmlns="%s"><Id>urn:uuid:%s</Id><AssetList>' % (NS_PKL, ids["pkl"])
    for k, f in fichiers.items():
        pkl += ("<Asset><Id>urn:uuid:%s</Id><Hash>%s</Hash><Size>%d</Size><Type>%s</Type><OriginalFileName>%s</OriginalFileName></Asset>"
                % (ids[k], empreintes[k], os.path.getsize(os.path.join(dossier, f)), "text/xml" if k == "cpl" else "application/mxf", f))
    open(os.path.join(dossier, "PKL_%s.xml" % ids["pkl"]), "w").write(pkl + "</AssetList></PackingList>")
    fichiers["pkl"] = "PKL_%s.xml" % ids["pkl"]
    am = '<?xml version="1.0" encoding="UTF-8"?>\n<AssetMap xmlns="%s"><Id>urn:uuid:%s</Id><VolumeCount>1</VolumeCount><AssetList>' % (NS_AM, uuid.uuid4())
    for k, f in fichiers.items():
        am += ("<Asset><Id>urn:uuid:%s</Id>%s<ChunkList><Chunk><Path>%s</Path></Chunk></ChunkList></Asset>"
               % (ids[k], "<PackingList>true</PackingList>" if k == "pkl" else "", f))
    open(os.path.join(dossier, "ASSETMAP.xml"), "w").write(am + "</AssetList></AssetMap>")
    open(os.path.join(dossier, "VOLINDEX.xml"), "w").write('<?xml version="1.0"?>\n<VolumeIndex xmlns="%s"><Index>1</Index></VolumeIndex>' % NS_AM)
    return ids, fichiers


MODELE = os.path.join(T, "modele")
fabriquer_mxf(MODELE)
p = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "stream=codec_name,pix_fmt,width,height", "-of", "csv=p=0",
                    os.path.join(MODELE, "image1.mxf")], capture_output=True, text=True).stdout.strip()
verifier("fabrication : vrai MXF JPEG 2000 xyz12le 1998×1080 (ffmpeg)", p == "jpeg2000,1998,1080,xyz12le", p)

BON = os.path.join(T, "arrivee", TITRE_DCI)
IDS, FICHIERS = fabriquer_dcp(BON, MODELE)
CHIFFRE = os.path.join(T, "variantes", "chiffre")
fabriquer_dcp(CHIFFRE, MODELE, chiffre=True)
INCOMPLET = os.path.join(T, "variantes", "incomplet")
_, f_inc = fabriquer_dcp(INCOMPLET, MODELE)
os.unlink(os.path.join(INCOMPLET, f_inc["s2"]))
CORROMPU = os.path.join(T, "variantes", "corrompu")
_, f_cor = fabriquer_dcp(CORROMPU, MODELE)
pk = os.path.join(CORROMPU, f_cor["pkl"])
txt = open(pk).read()
e_i2 = sha1(os.path.join(CORROMPU, f_cor["i2"]))
open(pk, "w").write(txt.replace(e_i2, base64.b64encode(b"\x00" * 20).decode()))

# ------------------------------------------------------------------------------------------------------------------ détection
verifier("est_dcp : DCP SMPTE reconnu (ASSETMAP.xml + CPL)", DCP.est_dcp(BON))
verifier("est_dcp : un dossier ordinaire n'est pas un DCP", not DCP.est_dcp(MODELE))
prive = os.path.join(T, "arrivee", "Dossier privé 1", "X")
shutil.copytree(BON, prive)
shutil.copytree(BON, os.path.join(T, "arrivee", "Dossier privé 2", "Y"))
verifier("est_dcp : jamais dans « Dossier privé 1 »", not DCP.est_dcp(prive))
trouves = DCP.trouver_dcp(os.path.join(T, "arrivee"))
verifier("trouver_dcp : un seul DCP, rien sous les dossiers privés", trouves == [BON], trouves)
verifier("trouver_dcp : les variantes sont trouvées", len(DCP.trouver_dcp(os.path.join(T, "variantes"))) == 3)
try:
    DCP.lire_dcp(prive)
    verifier("lire_dcp : dossier privé refusé", False)
except DCP.Refus:
    verifier("lire_dcp : dossier privé refusé", True)
shutil.rmtree(os.path.join(T, "arrivee", "Dossier privé 1"))
shutil.rmtree(os.path.join(T, "arrivee", "Dossier privé 2"))

# ------------------------------------------------------------------------------------------------------------------ nom DCI
n = DCP.nom_dci(TITRE_DCI)
verifier("nom DCI : titre, type, langues, territoire, audio, résolution, norme, paquet",
         n and (n["titre_brut"], n["type"], n["langue_audio"], n["langue_sous_titres"], n["territoire"], n["format_audio"], n["resolution"],
                n["norme"], n["paquet"], n["date"]) == ("LEPHAREINVENTE", "FTR", "FR", "FR", "FR-U", "51", "2K", "SMPTE", "OV", "2027-01-02"), n)
n2 = DCP.nom_dci("TITRE_FTR_F_FR-XX_51_2K")
verifier("nom DCI court : TITRE_FTR_F_FR-XX_51_2K (sans sous-titres)",
         n2 and (n2["type"], n2["langue_audio"], n2["langue_sous_titres"], n2["format_audio"], n2["resolution"]) == ("FTR", "FR", None, "51", "2K"), n2)
n3 = DCP.nom_dci("OrbiteBasse_TLR-3D-48_S_EN-FR_71-HI-VI_4K_IOP_VF")
verifier("nom DCI : bande-annonce 3D 48 i/s, scope, 7.1, 4K, Interop, VF",
         n3 and n3["type"] == "TLR" and n3["relief_3d"] and n3["hfr"] == 48 and n3["format_audio"] == "71-HI-VI" and n3["resolution"] == "4K"
         and n3["norme"] == "IOP" and n3["paquet"] == "VF" and DCP.titre_lisible(n3["titre_brut"]) == "Orbite Basse", n3)
verifier("nom DCI : un nom libre n'en est pas un", DCP.nom_dci("Le Phare Inventé (2027)") is None)

# ------------------------------------------------------------------------------------------------------------------ lecture
L = DCP.lire_dcp(BON)
verifier("lire_dcp : SMPTE, titre lu dans la CPL (nom DCI)", L["standard"] == "SMPTE" and L["titre"] == "Lephareinvente"
         and L["titre_cpl"] == TITRE_DCI, (L["standard"], L["titre"]))
verifier("lire_dcp : type FTR, audio FR, sous-titres FR, 51, 2K", (L["type"], L["langue_audio"], L["langue_sous_titres"], L["format_audio"], L["resolution"])
         == ("FTR", "FR", "FR", "51", "2K"))
verifier("lire_dcp : deux bobines dans l'ordre de la CPL, EntryPoint lu", [b["image"]["id"] for b in L["bobines"]] == [IDS["i1"], IDS["i2"]]
         and L["bobines"][0]["image"]["entree"] == 1 and L["bobines"][0]["image"]["fichier"].endswith(FICHIERS["i1"]))
verifier("lire_dcp : 96 images, 4,0 s, 24 i/s", (L["images"], L["duree_s"], L["ips"], L["cadence"]) == (96, 4.0, 24.0, "24/1"),
         (L["images"], L["duree_s"], L["ips"]))
verifier("lire_dcp : 6 canaux à 48 kHz, configuration 51/L,R,C,LFE,Ls,Rs", L["canaux"] == 6 and L["echantillonnage"] == 48000
         and L["config_son"] == "51/L,R,C,LFE,Ls,Rs", (L["canaux"], L["config_son"]))
verifier("lire_dcp : non chiffré, 1998×1080, sous-titres présents, ni 3D ni HFR", not L["chiffre"] and (L["largeur"], L["hauteur"]) == (W, H)
         and L["sous_titres"] and not L["relief_3d"] and not L["hfr"])
LC = DCP.lire_dcp(CHIFFRE)
verifier("lire_dcp : KeyId -> chiffré", LC["chiffre"])
inter = os.path.join(T, "variantes-interop", "inter")
os.makedirs(inter)
open(os.path.join(inter, "ASSETMAP"), "w").write('<?xml version="1.0"?><AssetMap xmlns="http://www.digicine.com/PROTO-ASDCP-AM-20040311#"><AssetList>'
                                                 "<Asset><Id>urn:uuid:aaaa</Id><ChunkList><Chunk><Path>cpl.xml</Path></Chunk></ChunkList></Asset>"
                                                 "</AssetList></AssetMap>")
open(os.path.join(inter, "cpl.xml"), "w").write('<?xml version="1.0"?><CompositionPlaylist xmlns="http://www.digicine.com/PROTO-ASDCP-CPL-20040511#">'
                                                "<Id>urn:uuid:aaaa</Id><ContentTitleText>CourtEssai_SHR_F_EN-FR_20_2K_IOP_OV</ContentTitleText>"
                                                "<ReelList><Reel><Id>urn:uuid:r</Id><AssetList><MainPicture><Id>urn:uuid:p</Id><EditRate>25 1</EditRate>"
                                                "<IntrinsicDuration>250</IntrinsicDuration><FrameRate>25 1</FrameRate></MainPicture></AssetList></Reel>"
                                                "</ReelList></CompositionPlaylist>")
LI = DCP.lire_dcp(inter, sonder=False)
verifier("lire_dcp : Interop (ASSETMAP sans extension), court métrage, 10 s à 25 i/s",
         LI["standard"] == "Interop" and LI["type"] == "SHR" and LI["duree_s"] == 10.0 and LI["titre"] == "Court Essai", (LI["standard"], LI["titre"]))

# ------------------------------------------------------------------------------------------------------------------ intégrité
V = DCP.verifier_dcp(BON)
verifier("verifier_dcp : complet, 7 fichiers vérifiés (6 MXF + CPL)", V["etat"] == "complet" and V["verifies"] == 7, V)
VI = DCP.verifier_dcp(INCOMPLET)
verifier("verifier_dcp : un MXF manquant -> incomplet, nommé", VI["etat"] == "incomplet" and any(f_inc["s2"] in x for x in VI["details"]), VI)
VC = DCP.verifier_dcp(CORROMPU)
verifier("verifier_dcp : empreinte fausse -> corrompu, nommé", VC["etat"] == "corrompu" and VC["corrompus"] == [f_cor["i2"]], VC)
tronque = os.path.join(T, "variantes-tronque")
shutil.copytree(BON, tronque)
with open(os.path.join(tronque, FICHIERS["i2"]), "r+b") as f:
    f.truncate(1000)
VT = DCP.verifier_dcp(tronque)
verifier("verifier_dcp : fichier tronqué -> corrompu (taille)", VT["etat"] == "corrompu" and "taille" in " ".join(VT["details"]), VT)
shutil.rmtree(tronque)
c, s = lancer("--verifier", CORROMPU)
verifier("ligne de commande --verifier : code 3 sur un DCP corrompu", c == 3 and "corrompu" in s, s)

# ------------------------------------------------------------------------------------------------------------------ refus
for nom, d, attendu in (("chiffré", CHIFFRE, "chiffré : clé KDM nécessaire, impossible de le lire"), ("incomplet", INCOMPLET, "incomplet"),
                        ("corrompu", CORROMPU, "corrompu")):
    sortie = os.path.join(T, "sorties", nom + ".mkv")
    try:
        DCP.version_de_lecture(d, sortie, simuler=False, dire=lambda x: None)
        verifier("refus : %s" % nom, False, "accepté")
    except DCP.Refus as e:
        verifier("refus : %s (« %s »)" % (nom, str(e)[:60]), str(e).startswith(attendu) and not os.path.exists(sortie), str(e))
c, s = lancer("--dcp", CHIFFRE, "--disque", os.path.join(T, "variantes"), "--annee", "2027")
verifier("ligne de commande : DCP chiffré -> code 3 et message clair", c == 3 and "chiffré : clé KDM nécessaire, impossible de le lire" in s, s)

# ------------------------------------------------------------------------------------------------------------------ couleur (pur)
import numpy as np                                                          # noqa: E402
x, y, z = (code12(v) for v in BLANC_XYZ)
px = np.array([[x << 4, y << 4, z << 4], [0, 0, 0]], dtype="<u2").tobytes()
out = np.frombuffer(DCP.xyz_vers_709(px), dtype="<u2")
verifier("couleur : blanc de référence DCI (48 cd/m², D65) -> blanc BT.709, noir -> noir",
         all(abs(int(v) - 65535) < 200 for v in out[:3]) and all(v == 0 for v in out[3:]), out.tolist())
gris = [code12(v * 0.18) for v in BLANC_XYZ]
og = np.frombuffer(DCP.xyz_vers_709(np.array([[g << 4 for g in gris]], dtype="<u2").tobytes()), dtype="<u2")
attendu = 0.18 ** (1 / 2.4) * 65535
verifier("couleur : gris 18 % -> 0,18^(1/2,4) en BT.1886, neutre", all(abs(int(v) - attendu) < 300 for v in og), (og.tolist(), attendu))
pd, dispo, autres = DCP.disposition_son(6, "51/L,R,C,LFE,Ls,Rs")
verifier("son : 5.1 DCI -> 5.1(side) sans rien mélanger", dispo == "5.1(side)" and [i for i, _ in pd] == [0, 1, 2, 3, 4, 5] and not autres)
pd, dispo, autres = DCP.disposition_son(16, None)
verifier("son : 16 canaux -> 5.1 + 10 pistes à part (HI, VI-N…), aucun canal perdu", dispo == "5.1(side)" and len(pd) + len(autres) == 16
         and autres[0][1].startswith("malentendants"))

# ------------------------------------------------------------------------------------------------------------------ version de lecture
avant = instantane(BON)
SORTIE = os.path.join(T, "sorties", "Le Phare Inventé (2027) [DCP].mkv")
plan = DCP.version_de_lecture(BON, SORTIE, simuler=True, dire=lambda x: None)
verifier("version_de_lecture --simuler : plan sans écriture", not os.path.exists(SORTIE) and not os.path.exists(os.path.dirname(SORTIE))
         and "libx265" in plan["codage"] and "12" in plan["codage"] and "slow" in plan["codage"])
DCP.version_de_lecture(BON, SORTIE, simuler=False, titre="Le Phare Inventé (2027)", dire=lambda x: None)
verifier("version_de_lecture : l'original n'est pas modifié", instantane(BON) == avant)
pr = json.loads(subprocess.run([FFPROBE, "-v", "error", "-count_packets", "-show_entries",
                                "stream=codec_type,codec_name,profile,pix_fmt,color_primaries,color_transfer,color_space,color_range,channels,"
                                "channel_layout,bits_per_raw_sample,nb_read_packets,r_frame_rate:stream_tags=language:format=duration",
                                "-show_chapters", "-of", "json", SORTIE], capture_output=True, text=True).stdout)
vs = [s for s in pr["streams"] if s["codec_type"] == "video"]
aus = [s for s in pr["streams"] if s["codec_type"] == "audio"]
sts = [s for s in pr["streams"] if s["codec_type"] == "subtitle"]
v0 = vs[0] if vs else {}
verifier("lecture : HEVC Main 10, yuv420p10le", v0.get("codec_name") == "hevc" and v0.get("profile") == "Main 10" and v0.get("pix_fmt") == "yuv420p10le", v0)
verifier("lecture : balises BT.709 (primaires, transfert, matrice), plage limitée",
         (v0.get("color_primaries"), v0.get("color_transfer"), v0.get("color_space"), v0.get("color_range")) == ("bt709", "bt709", "bt709", "tv"), v0)
verifier("lecture : 96 images (somme des bobines, à une image près), 24 i/s", abs(int(v0.get("nb_read_packets", 0)) - 96) <= 1
         and v0.get("r_frame_rate") == "24/1", v0.get("nb_read_packets"))
verifier("lecture : durée 4,0 s à une image près", abs(float(pr["format"]["duration"]) - 4.0) <= 1 / 24 + 0.01, pr["format"]["duration"])
a0 = aus[0] if aus else {}
verifier("lecture : une piste FLAC, 6 canaux, 5.1(side), 24 bits, français", len(aus) == 1 and a0.get("codec_name") == "flac"
         and a0.get("channels") == 6 and a0.get("channel_layout") == "5.1(side)" and str(a0.get("bits_per_raw_sample")) == "24"
         and (a0.get("tags") or {}).get("language") == "fra", a0)
ch = pr.get("chapters") or []
verifier("lecture : deux chapitres, aux débuts de bobine (0 s et 2 s)", len(ch) == 2 and abs(float(ch[0]["start_time"])) < 0.01
         and abs(float(ch[1]["start_time"]) - 2.0) < 0.01, ch)
verifier("lecture : sous-titres du DCP en SRT", len(sts) == 1 and sts[0].get("codec_name") in ("subrip", "srt"), sts)
srt_sortie = subprocess.run([FFMPEG, "-v", "error", "-i", SORTIE, "-map", "0:s:0", "-f", "srt", "-"], capture_output=True, text=True).stdout
verifier("lecture : SRT recalé sur chaque bobine (0,5 s ; 2,25 s), italique gardé", "00:00:00,500 --> 00:00:01,500" in srt_sortie
         and "00:00:02,250 --> 00:00:03,750" in srt_sortie and "<i>seconde ligne</i>" in srt_sortie, srt_sortie)
pix = subprocess.run([FFMPEG, "-v", "error", "-i", SORTIE, "-vf", "select=eq(n\\,20)", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "yuv444p16le", "-"],
                     capture_output=True).stdout
if len(pix) == W * H * 6:
    ypix = np.frombuffer(pix, dtype="<u2").reshape(3, H, W)[:, H // 2, W // 2] / 64.0
    verifier("lecture : blanc DCI -> Y' 940, Cb/Cr 512 (10 bits, à 6 près)", abs(ypix[0] - 940) < 6 and abs(ypix[1] - 512) < 6 and abs(ypix[2] - 512) < 6,
             ypix.tolist())
else:
    verifier("lecture : image 20 décodée", False, len(pix))
try:
    DCP.version_de_lecture(BON, SORTIE, simuler=False, dire=lambda x: None)
    verifier("lecture : sortie existante jamais écrasée", False)
except DCP.Refus as e:
    verifier("lecture : sortie existante jamais écrasée", "jamais écrasé" in str(e))

# ------------------------------------------------------------------------------------------------------------------ rangement
DISQUE = os.path.join(T, "disque")
os.makedirs(os.path.join(DISQUE, "Films"))
os.makedirs(os.path.join(DISQUE, "Séries"))
os.makedirs(os.path.join(DISQUE, "Arrivée"))
ORIG = os.path.join(DISQUE, "Arrivée", TITRE_DCI)
shutil.copytree(BON, ORIG)
registre = {"version": 1, "genere_le": "2027-01-02", "pools": [], "disques": [
    {"id": "uuid:dcpessai0001", "identifiants": {"uuid": "dcpessai0001"}, "nom": "Essai-DCP", "role": "bibliotheque-perso", "lieu": "station",
     "etat": "present", "montage": DISQUE, "conteneurs": [], "seuils": {}, "arborescence": ["Films", "Séries"], "arrivee": "2027-01-02"},
    {"id": "uuid:dcpessai0002", "identifiants": {"uuid": "dcpessai0002"}, "nom": "Autre", "role": "bibliotheque-perso", "lieu": "station",
     "etat": "present", "montage": os.path.join(T, "autre"), "conteneurs": [], "seuils": {}, "arborescence": ["Films"], "arrivee": "2027-01-02"}]}
json.dump(registre, open(os.environ["MEDIA_DISQUES"], "w"))
verifier("registre d'essai valide", D.valider(registre) == [], D.valider(registre))
avant_disque = instantane(T)
c, s = lancer("--dcp", ORIG, "--titre", "Le Phare Inventé", "--annee", "2027")
verifier("--simuler (défaut) : dit le rangement et la version de lecture", c == 0 and "[simulation] rangerait" in s and "DCP/Le Phare Inventé (2027)" in s
         and "[simulation] construirait" in s and "Films/Le Phare Inventé (2027)" in s, s)
c2, s2 = lancer("--dcp", ORIG, "--annee", "2027", "--simuler")
verifier("--simuler : rien n'est écrit (ni disque, ni journal, ni index)", c2 == 0 and instantane(T) == avant_disque
         and not os.path.exists(os.environ["DCP_DONNEES"]) and not os.path.exists(os.environ["MEDIA_DISQUES_COPIES"]), s2)
c, s = lancer("--dcp", ORIG, "--titre", "Le Phare Inventé")
verifier("sans année : refus, rien n'est deviné", c == 3 and "--annee" in s, s)
c, s = lancer("--dcp", ORIG, "--titre", "Le Phare Inventé", "--annee", "2027", "--appliquer")
DST = os.path.join(DISQUE, "DCP", "Le Phare Inventé (2027)")
MKV = os.path.join(DISQUE, "Films", "Le Phare Inventé (2027)", "Le Phare Inventé (2027) [DCP].mkv")
verifier("--appliquer : code 0", c == 0, s)
verifier("--appliquer : original déplacé en bloc dans DCP/<Titre (Année)>/ (même disque), plus à l'ancienne place",
         os.path.isdir(DST) and not os.path.exists(ORIG) and sorted(os.listdir(DST)) == sorted(os.listdir(BON) + [".nomedia"]), os.listdir(DISQUE))
verifier("--appliquer : .nomedia dans le DCP et dans DCP/", os.path.isfile(os.path.join(DST, ".nomedia")) and os.path.isfile(os.path.join(DISQUE, "DCP", ".nomedia")))
verifier("--appliquer : original intact (vérification complète après déplacement)", DCP.verifier_dcp(DST)["etat"] == "complet")
verifier("--appliquer : version de lecture dans Films/<Titre (Année)>/<Titre (Année)> [DCP].mkv", os.path.isfile(MKV) and os.path.getsize(MKV) > 0)
verifier("--appliquer : rien dans Films/ ni Séries/ d'autre que la version de lecture",
         [x for b, _, fs in os.walk(os.path.join(DISQUE, "Films")) for x in fs] == [os.path.basename(MKV)] and not os.listdir(os.path.join(DISQUE, "Séries")))
copies = D.lire_copies(os.environ["MEDIA_DISQUES_COPIES"])
orig = [x for x in copies if (x.get("dcp") or {}).get("role") == "original"]
lect = [x for x in copies if (x.get("dcp") or {}).get("role") == "lecture"]
verifier("index des copies : original et lecture liés (même CPL, chemins croisés), lus par lire_copies",
         len(orig) == 1 and len(lect) == 1 and orig[0]["dcp"]["cpl"] == lect[0]["dcp"]["cpl"] == IDS["cpl"]
         and orig[0]["chemin"] == "DCP/Le Phare Inventé (2027)" and orig[0]["dcp"]["lecture"] == lect[0]["chemin"]
         and lect[0]["dcp"]["original"] == orig[0]["chemin"] and orig[0]["disque"] == "uuid:dcpessai0001", copies)
verifier("index des copies : la version de lecture n'est jamais comptée comme une copie de l'original",
         orig[0]["titre"] != lect[0]["titre"] and D.suppression_sure(orig[0]["titre"], "uuid:dcpessai0001", registre, copies)[0] is False)
c, s = lancer("--retour", "dernier", "--simuler")
verifier("--retour --simuler : dit sans rien faire", c == 0 and "[simulation] remet l'original" in s and os.path.isdir(DST), s)
c, s = lancer("--retour", "dernier")
verifier("--retour : original revenu à sa place exacte, intact", c == 0 and os.path.isdir(ORIG) and not os.path.exists(DST)
         and sorted(os.listdir(ORIG)) == sorted(os.listdir(BON)) and DCP.verifier_dcp(ORIG)["etat"] == "complet", s)
verifier("--retour : version de lecture, dossiers créés et lien de l'index retirés", not os.path.exists(os.path.dirname(MKV))
         and not os.path.exists(os.path.join(DISQUE, "DCP")) and D.lire_copies(os.environ["MEDIA_DISQUES_COPIES"]) == [])

# ------------------------------------------------------------------------------------------------------------------ autres scripts
verifier("disques.py : .mxf n'est pas une extension vidéo", ".mxf" not in D.VIDEO)
FILMS_DCP = os.path.join(DISQUE, "Films", "Le Phare Inventé (2027) {tmdb-990001}", TITRE_DCI)
shutil.copytree(BON, FILMS_DCP)
cc = D.copies_connues("tmdb:990001", registre=D.lire(), inventaires_box=[], index=[], maintenant=1798000000)
cl = cc if isinstance(cc, list) else cc.get("copies", [])
verifier("disques.py : un DCP rangé dans un dossier de film compte pour UNE copie (le dossier), pas une par .mxf",
         len(cl) == 1 and cl[0]["chemin"].endswith(TITRE_DCI) and cl[0].get("dcp"), cl)
box = [{"chemin": "Films/Le Phare Inventé (2027) {tmdb-990001}/DCPX/%s" % f, "taille": 10} for f in os.listdir(BON)]
dcps = D.dossiers_dcp(x["chemin"] for x in box)
verifier("disques.py : dans un inventaire de box, les fichiers d'un DCP forment un seul dossier",
         dcps == {"Films/Le Phare Inventé (2027) {tmdb-990001}/DCPX"})
verifier("disques.py : est_dcp_noms (noms seuls) : ASSETMAP + CPL oui, .mxf seuls non",
         D.est_dcp_noms(os.listdir(BON)) and not D.est_dcp_noms(["a.mxf", "b.mxf"]) and not D.est_dcp_noms(["ASSETMAP.xml"]))
RN = charger("rangement_normalise", "rangement-normalise.py")
ent, _ = RN.inventorier(DISQUE)
C, inf = RN.analyser("Essai-DCP", ent, None, False, "disque", "disque/")
mxf = [e for e in C.elements if e["ancien"].lower().endswith((".mxf", ".xml"))]
dc = [e for e in C.elements if e["classe"] == "dcp" and e["ancien"].startswith("Films/")]
dc_arrivee = [e for e in C.elements if e["classe"] == "dcp" and e["ancien"].startswith("Arrivée/")]
verifier("rangement-normalise : DCP sans année lisible dans les noms -> classe « dcp », rien à cocher",
         len(dc_arrivee) == 1 and dc_arrivee[0]["nouveau"] is None and "--annee" in dc_arrivee[0]["raison"], dc_arrivee)
verifier("rangement-normalise : aucun .mxf ni .xml du DCP contrôlé comme vidéo ou sous-titre", not mxf, mxf[:2])
verifier("rangement-normalise : le DCP est proposé EN BLOC, classe « dcp », vers DCP/<Titre (Année)>",
         len(dc) == 1 and dc[0]["ancien"].endswith(TITRE_DCI) and dc[0]["nouveau"] == "DCP/Le Phare Inventé (2027)" and dc[0]["fichiers"] == len(os.listdir(BON)), dc)
verifier("rangement-normalise : aucun film compté pour le DCP", not [e for e in C.elements if e["type"] == "film"])
liste = os.path.join(T, "inventaire-box.json")
json.dump({"version": 1, "disques": [{"nom": "BOX-09", "uuid": "x", "systeme": "exfat", "fichiers": box}]}, open(liste, "w"))
Cb, _ = RN.analyser("BOX-09", RN.lire_liste(liste)[0]["entrees"], None, True, "", "")
verifier("rangement-normalise (inventaire de box) : un DCP = un élément « dcp », aucune vidéo", [e["type"] for e in Cb.elements] == ["dcp"],
         [(e["type"], e["ancien"]) for e in Cb.elements])
shutil.rmtree(os.path.dirname(FILMS_DCP))
AD = charger("arrivee_disques", "arrivee-disques.py")
AD.ARRIVEE = os.path.realpath(os.path.join(DISQUE, "Arrivée"))
videos, refuses, ignores = AD.parcourir()
verifier("arrivee-disques : un DCP déposé est reconnu comme UN titre (une phrase), pas comme N fichiers",
         videos == [] and len(refuses) == 1 and refuses[0][0] == TITRE_DCI and "DCP" in refuses[0][1] and ignores == [], (videos, refuses, ignores))
AI = charger("arrivee_identifier", "arrivee_identifier.py")
verifier("arrivee_identifier : passe par AD.parcourir (aucun .mxf à identifier)", "AD.parcourir()" in open(os.path.join(SCRIPTS, "arrivee_identifier.py")).read())
EV = charger("evt_dcp", "disques-evenements.py")
verifier("disques-evenements : un titre sous DCP/ n'est jamais rescanné", EV.vers_dcp({"hote": os.path.join(DISQUE, "DCP", "X (2027)")})
         and EV.vers_dcp({"hote": ORIG}) and not EV.vers_dcp({"hote": os.path.join(DISQUE, "Films")}))
rac = EV.racines_disque({"id": "uuid:dcpessai0001", "role": "a-classer", "montage": DISQUE, "arborescence": ["Films", "DCP"]}, [])
verifier("disques-evenements : DCP/ jamais compté parmi les racines indexées", [r["hote"] for r in rac] == [os.path.join(DISQUE, "Films")], rac)

shutil.rmtree(T, ignore_errors=True)
print("%d vérification(s), %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
