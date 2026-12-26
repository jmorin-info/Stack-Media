#!/usr/bin/env python3
"""push-20261225 : notifications de l'application sur le téléphone, HORS LIGNE (aucun réseau, aucun abonnement réel, faux service de notification
en mémoire, dossiers temporaires). Vérifie : chiffrement (vecteur de la RFC 8291, aller-retour, taille fixe), signature de l'expéditeur
(RFC 8292), en-têtes, magasin des abonnements (refus : enfant, adresse hors liste, clés fausses), politique (types, heures calmes,
priorités), file, regroupement, résumé du jour, abonnements morts (404 / 410), reprises (429, 5xx), journal sans contenu personnel,
simulation sans écriture, clé d'envoi en droits 600 jamais affichée, accord avec le module de la page (correctif)."""
import importlib.util, json, os, shutil, stat, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(os.path.dirname(ICI))
sys.path.insert(0, PILE + "/scripts/push")
import push_lib as P

ok = ko = 0


def verifier(nom, cond):
    global ok, ko
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    ok, ko = ok + bool(cond), ko + (not cond)


def t(h, m=0, jour=15):
    return int(time.mktime((2027, 1, jour, h, m, 0, 0, 0, -1)))


# ---------------------------------------------------------------- 1. chiffrement : vecteur de la RFC 8291 (annexe A)
print("1. chiffrement RFC 8291")
CLAIR = b"When I grow up, I want to be a watermelon"
UA_PUB = P.b64d("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4")
UA_PRIV = P.b64d("q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94")
AUTH = P.b64d("BTBZMqHH6r4Tts7J_aSIgg")
corps = P.chiffrer(CLAIR, UA_PUB, AUTH, sel=P.b64d("DGv6ra1nlYgDCS1FRnbzlw"), ephemere=P.b64d("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"))
ATTENDU = ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_"
           "yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")
verifier("le corps chiffré est celui de la RFC 8291, octet pour octet", P.b64u(corps) == ATTENDU)
verifier("la clé publique de l'expéditeur du vecteur est dans l'en-tête", corps[21:86] == P.b64d("BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8"))
verifier("le navigateur du vecteur relit le clair", P.dechiffrer(corps, UA_PRIV, AUTH) == CLAIR)
priv_ua, pub_ua = P.nouvelle_cle()
auth = os.urandom(16)
a, b = P.chiffrer(b"court", pub_ua, auth, taille=P.TAILLE_FIXE), P.chiffrer(b"x" * 900, pub_ua, auth, taille=P.TAILLE_FIXE)
verifier("aller-retour avec une clé neuve", P.dechiffrer(a, priv_ua, auth) == b"court" and P.dechiffrer(b, priv_ua, auth) == b"x" * 900)
verifier("taille fixe : un message court et un long ont la même longueur chiffrée", len(a) == len(b) == 16 + 5 + 65 + P.TAILLE_FIXE + 17)
verifier("deux chiffrements du même texte diffèrent (sel et clé neufs)", P.chiffrer(b"court", pub_ua, auth) != P.chiffrer(b"court", pub_ua, auth))
verifier("le corps tient sous 4 Ko", len(a) < 4096)
try:
    P.dechiffrer(a, priv_ua, os.urandom(16)); mauvais = False
except Exception:
    mauvais = True
verifier("un autre secret d'authentification ne déchiffre pas", mauvais)
for nom, args in (("clé publique trop courte", (pub_ua[:64], auth)), ("secret d'authentification trop court", (pub_ua, auth[:8])),
                  ("point hors de la courbe", (b"\x04" + b"\x01" * 64, auth))):
    try:
        P.chiffrer(b"x", *args); leve = False
    except Exception:
        leve = True
    verifier("refus : " + nom, leve)
try:
    P.chiffrer(b"x" * 4000, pub_ua, auth); leve = False
except ValueError:
    leve = True
verifier("refus : charge utile trop longue", leve)

# ---------------------------------------------------------------- 2. signature de l'expéditeur (RFC 8292)
print("2. signature VAPID")
priv_as, pub_as = P.nouvelle_cle()
ent = P.vapid("https://web.push.apple.com/abc/def", priv_as, "https://application.exemple:8484", 1000)
rev = P.vapid_verifier(ent, pub_as)
verifier("signature ES256 vérifiée avec la clé publique", rev["sub"] == "https://application.exemple:8484")
verifier("aud = origine du point de notification, sans chemin", rev["aud"] == "https://web.push.apple.com")
verifier("expiration à moins de 24 h", 1000 < rev["exp"] <= 1000 + 86400)
verifier("forme de l'en-tête : vapid t=…, k=…", ent.startswith("vapid t=") and ", k=" + P.b64u(pub_as) in ent)
try:
    P.vapid_verifier(ent, P.nouvelle_cle()[1]); faux = False
except Exception:
    faux = True
verifier("une autre clé publique ne vérifie pas", faux)
tete = json.loads(P.b64d(ent.split("t=")[1].split(".")[0]))
verifier("en-tête du jeton : JWT, ES256", tete == {"typ": "JWT", "alg": "ES256"})

# ---------------------------------------------------------------- 3. requête et charge utile
print("3. requête, en-têtes, charge utile")
AB = {"profil": "parent", "endpoint": "https://web.push.apple.com/QEx-jeton", "origine": "https://application.exemple:8484",
      "cles": {"p256dh": P.b64u(pub_ua), "auth": P.b64u(auth)}, "cree": 1}
SECRET = {"privee": priv_as, "publique": pub_as, "contact": "https://application.exemple:8484"}
msg = P.message("seul", [{"id": "n1", "type": "episode", "titre": "Série", "phrase": "« Série » : épisode arrivé.", "cle": "serie-1", "lien": "#fiche/tv/1",
                          "affiche": "https://images.exemple/a.jpg", "genre": "tv", "tmdb": 1}])
adresse, entetes, corps = P.requete(AB, msg, SECRET, 1000, pastille=3)
clair = json.loads(P.dechiffrer(corps, priv_ua, auth))
verifier("adresse = celle de l'abonnement", adresse == AB["endpoint"])
verifier("en-têtes exacts", sorted(entetes) == ["Authorization", "Content-Encoding", "Content-Type", "TTL", "Topic", "Urgency"])
verifier("Content-Encoding aes128gcm, TTL 12 h, urgence normale", entetes["Content-Encoding"] == "aes128gcm" and entetes["TTL"] == "43200" and entetes["Urgency"] == "normal")
verifier("Topic : 32 caractères au plus, sans le titre", len(entetes["Topic"]) <= 32 and "erie" not in entetes["Topic"] and all(c.isalnum() or c in "-_" for c in entetes["Topic"]))
verifier("charge utile : forme déclarative 8030", clair["web_push"] == 8030 and set(clair) == {"web_push", "notification"})
n = clair["notification"]
verifier("charge utile minimale : titre, phrase, identifiant, adresse, pastille ; rien d'autre",
         set(n) == {"title", "body", "navigate", "lang", "tag", "data", "app_badge"} and n["data"] == {"id": "serie-1", "k": "episode"})
verifier("ni affiche ni nom de profil dans la charge utile", "images.exemple" not in json.dumps(clair) and "parent" not in json.dumps(clair))
verifier("toucher ouvre la fiche à l'adresse HTTPS de l'application", n["navigate"] == "https://application.exemple:8484/#fiche/tv/1")
verifier("pastille en chiffres", n["app_badge"] == "3")
_, e2, _ = P.requete(AB, P.message("seul", [{"id": "p", "type": "probleme", "titre": "Panne", "phrase": "x", "cle": "panne"}]), SECRET, 1000)
verifier("un problème : urgence haute, TTL 6 h, pas de pastille inventée", e2["Urgency"] == "high" and e2["TTL"] == "21600")
long_ = P.message("seul", [{"id": "l", "type": "arrivee", "titre": "T" * 200, "phrase": "p" * 500, "cle": "film-1"}])
verifier("titre et phrase bornés (60 et 160 caractères)", len(long_["titre"]) <= 60 and len(long_["phrase"]) <= 160)
verifier("un lien qui n'est pas une ancre n'est pas suivi", json.loads(P.charge_utile(dict(msg, lien="https://ailleurs.exemple/"), "https://a.exemple"))["notification"]["navigate"] == "https://a.exemple/")
verifier("compte par type en français", P.compter([{"type": "arrivee"}, {"type": "arrivee"}, {"type": "episode"}, {"type": "montee", "nombre": 82}]) == "2 arrivées, 1 nouvel épisode, 82 meilleures versions")
verifier("message d'essai sans titre de film", P.message("essai", [])["phrase"] == "Les notifications sont actives sur cet appareil.")

# ---------------------------------------------------------------- 4. magasin des abonnements
print("4. magasin des abonnements")
REG = {"parent": {"enfant": False}, "camille": {"enfant": False}, "enfants": {"enfant": True}}
verifier("abonnement Apple d'un adulte : admis", P.abonnement_valide(AB, REG) == (True, ""))
for nom, modif in (("profil Enfants", {"profil": "enfants"}), ("profil inconnu", {"profil": "inconnu"}),
                   ("adresse d'un autre service", {"endpoint": "https://fcm.googleapis.com/fcm/send/x"}),
                   ("adresse en HTTP", {"endpoint": "http://web.push.apple.com/x"}), ("adresse locale", {"endpoint": "https://127.0.0.1/x"}),
                   ("nom piégé", {"endpoint": "https://web.push.apple.com.exemple.org/x"}), ("autre port", {"endpoint": "https://web.push.apple.com:8443/x"}),
                   ("identifiants dans l'adresse", {"endpoint": "https://a:b@web.push.apple.com/x"}),
                   ("clé du navigateur fausse", {"cles": {"p256dh": "AAAA", "auth": P.b64u(auth)}}), ("clés absentes", {"cles": {}}),
                   ("origine en HTTP", {"origine": "http://maison:8480"}), ("origine absente", {"origine": ""})):
    verifier("refus : " + nom, P.abonnement_valide(dict(AB, **modif), REG)[0] is False)
verifier("refus : pas un objet", P.abonnement_valide([], REG)[0] is False)
verifier("un service de plus n'est admis que s'il est nommé", P.abonnement_valide(dict(AB, endpoint="https://fcm.googleapis.com/x"), REG, en_plus=("fcm.googleapis.com",))[0])
verifier("sous-domaines d'Apple admis", all(P.hote_admis(h) for h in ("web.push.apple.com", "api.push.apple.com", "api.sandbox.push.apple.com")) and not P.hote_admis("push.apple.com.evil.org") and not P.hote_admis("apple.com"))


# ---------------------------------------------------------------- 5. politique
print("5. politique : types, heures calmes, priorités")
PR = json.loads(json.dumps(P.PREFS_DEFAUT))
JOUR, NUIT = t(14), t(2)
verifier("heures calmes : 23:00 à 07:30", P.heures_calmes(PR, t(23, 0)) and P.heures_calmes(PR, t(7, 29)) and not P.heures_calmes(PR, t(7, 30)) and not P.heures_calmes(PR, t(22, 59)))
verifier("défauts = contrat du centre (§ 4 et § 6)", PR["sonner"] == {"sortie": True, "episode": True, "arrivee": False, "montee": False, "probleme": True, "info": False, "date": False, "annonce": False, "nuit": False} and PR["types"]["nuit"] is True and PR["types"]["montee"] is True and PR["types"]["date"] is True and PR["types"]["annonce"] is True)
for typ, jour, nuit in (("sortie", "pousser", "resume"), ("episode", "pousser", "resume"), ("arrivee", "resume", "resume"), ("montee", "resume", "resume"), ("date", "resume", "resume"), ("annonce", "resume", "resume"),
                        ("probleme", "pousser", "pousser"), ("info", "rien", "rien"), ("inconnu", "rien", "rien")):
    verifier("défauts, %s : %s le jour, %s la nuit" % (typ, jour, nuit), P.decider({"type": typ}, PR, JOUR) == jour and P.decider({"type": typ}, PR, NUIT) == nuit)
TOUT = json.loads(json.dumps(PR)); TOUT["types"] = dict.fromkeys(P.TYPES, True); TOUT["sonner"] = dict.fromkeys(P.TYPES, True)
verifier("une meilleure version attend toujours le résumé, même réglée « sonne »", P.decider({"type": "montee"}, TOUT, JOUR) == "resume")
verifier("tout sur « sonne » : arrivée poussée le jour, au résumé la nuit", P.decider({"type": "arrivee"}, TOUT, JOUR) == "pousser" and P.decider({"type": "arrivee"}, TOUT, NUIT) == "resume")
verifier("date repoussée et annonce attendent le résumé, même réglées « sonne » ou conseillées « immediat »", all(P.decider({"type": k, "envoi": v}, TOUT, JOUR) == "resume" for k in ("date", "annonce", "montee") for v in ("immediat", None)))
verifier("sans conseil : arrivée demandée ou « Me prévenir » = tout de suite, autre arrivée = résumé", [P.decider(dict({"type": "arrivee"}, **k), PR, JOUR) for k in ({"pour_toi": "demander"}, {"pour_toi": "prevenir"}, {}, {"pour_toi": "autre"})] == ["pousser", "pousser", "resume", "resume"])
verifier("arrivée demandée pendant les heures calmes : au résumé", P.decider({"type": "arrivee", "pour_toi": "demander"}, PR, NUIT) == "resume" and P.decider({"type": "arrivee", "pour_toi": "demander", "envoi": "immediat"}, PR, NUIT) == "resume")
verifier("le conseil du centre passe avant les préférences : immediat", P.decider({"type": "arrivee", "envoi": "immediat"}, PR, JOUR) == "pousser" and P.decider({"type": "info", "envoi": "immediat"}, RIEN_ := dict(PR, types=dict.fromkeys(P.TYPES, False)), JOUR) == "pousser")
verifier("le conseil du centre passe avant les préférences : resume et aucun", P.decider({"type": "episode", "envoi": "resume"}, TOUT, JOUR) == "resume" and P.decider({"type": "episode", "envoi": "aucun"}, TOUT, JOUR) == "rien" and P.decider({"type": "arrivee", "pour_toi": "demander", "envoi": "aucun"}, TOUT, JOUR) == "rien")
verifier("conseil inconnu : la règle d'ici s'applique", P.decider({"type": "episode", "envoi": "bientot"}, PR, JOUR) == "pousser")
verifier("problème : conseil immediat passe la nuit ; grave passe même conseillé « aucun »", P.decider({"type": "probleme", "envoi": "immediat"}, PR, NUIT) == "pousser" and P.decider({"type": "probleme", "grave": True, "envoi": "aucun"}, RIEN_, NUIT) == "pousser")
verifier("compte des types nouveaux en français", P.compter([{"type": "date"}, {"type": "annonce"}, {"type": "annonce"}]) == "1 date repoussée, 2 annonces")
RIEN = json.loads(json.dumps(PR)); RIEN["types"] = dict.fromkeys(P.TYPES, False)
verifier("type coupé : rien, problème compris", P.decider({"type": "probleme"}, RIEN, JOUR) == "rien" and P.decider({"type": "episode"}, RIEN, JOUR) == "rien")
verifier("un problème grave passe même si tout est coupé, la nuit aussi", P.decider({"type": "probleme", "grave": True}, RIEN, NUIT) == "pousser")
SANS = json.loads(json.dumps(PR)); SANS["sonner"]["probleme"] = False
verifier("problème réglé « dans le résumé » : au résumé", P.decider({"type": "probleme"}, SANS, JOUR) == "resume")
bac = tempfile.mkdtemp(prefix="push-test-")
os.makedirs(bac + "/n/preferences")
verifier("préférences absentes : défauts", P.preferences("parent", bac + "/n") == P.PREFS_DEFAUT)
open(bac + "/n/preferences/parent.json", "w").write('{"types": {"montee": true, "sortie": "oui"}, "calme": {"debut": "22:00"}, "resume": {"heure": "08:15"}}')
p = P.preferences("parent", bac + "/n")
verifier("préférences partielles : complétées, valeur d'un mauvais type ignorée", p["types"]["montee"] is True and p["types"]["sortie"] is True and p["calme"] == {"debut": "22:00", "fin": "07:30"} and p["resume"] == {"actif": True, "heure": "08:15"})
open(bac + "/n/preferences/parent.json", "w").write("{abîmé")
verifier("préférences abîmées : défauts", P.preferences("parent", bac + "/n") == P.PREFS_DEFAUT)
verifier("heures calmes égales : jamais calme", not P.heures_calmes({"calme": {"debut": "08:00", "fin": "08:00"}}, t(8)))
verifier("heure illisible : défaut", P.heures_calmes({"calme": {"debut": "zz", "fin": "25:99"}}, t(2)))
shutil.rmtree(bac)


# ---------------------------------------------------------------- 6. passes complètes (faux service de notification)
class Banc:
    def __init__(self, profils_=("parent",), prefs=None):
        self.bac = tempfile.mkdtemp(prefix="push-test-")
        self.d = {"donnees": self.bac + "/donnees", "notifs": self.bac + "/notifs", "profils": self.bac + "/profils.json", "etat": self.bac + "/etat"}
        os.makedirs(self.d["notifs"] + "/preferences"); os.makedirs(self.d["donnees"] + "/abonnements"); os.makedirs(self.d["etat"])
        P.ecrire_json(self.d["profils"], {"profils": [{"id": "parent", "enfant": False}, {"id": "camille", "enfant": False}, {"id": "enfants", "enfant": True}]})
        self.cles, self.recus, self.codes, self.elements = {}, [], [], {}
        for pid in profils_:
            self.abonner(pid, "tel")
        for pid, pr in (prefs or {}).items():
            P.ecrire_json(self.d["notifs"] + "/preferences/%s.json" % pid, pr)

    def abonner(self, pid, appareil, hote="web.push.apple.com"):
        priv, pub = P.nouvelle_cle(); au = os.urandom(16)
        self.cles[(pid, appareil)] = (priv, au)
        P.ecrire_json(self.d["donnees"] + "/abonnements/%s/%s.json" % (pid, appareil), {
            "profil": pid, "endpoint": "https://%s/jeton-%s-%s" % (hote, pid, appareil), "origine": "https://application.exemple:8484",
            "cles": {"p256dh": P.b64u(pub), "auth": P.b64u(au)}, "cree": 1})

    def poser(self, pid, *elements, non_lus=None):
        self.elements.setdefault(pid, [])[:0] = list(reversed(elements))
        P.ecrire_json(self.d["notifs"] + "/%s.json" % pid, {"profil": pid, "genere": 1, "non_lus": len(self.elements[pid]) if non_lus is None else non_lus, "elements": self.elements[pid]})

    def transport(self, adresse, entetes, corps):
        code = self.codes.pop(0) if self.codes else 201
        code, apres = code if isinstance(code, tuple) else (code, "")
        pid, appareil = adresse.rsplit("/jeton-", 1)[1].split("-", 1)
        priv, au = self.cles[(pid, appareil)]
        self.recus.append({"profil": pid, "appareil": appareil, "code": code, "entetes": entetes, "octets": len(corps), "n": json.loads(P.dechiffrer(corps, priv, au))["notification"]})
        return code, apres

    def passe(self, quand, envoyer=True):
        avant = len(self.recus)
        cr = P.passe(maintenant=quand, envoyer=envoyer, transport=self.transport, secret=SECRET, dossiers=self.d)
        return cr, self.recus[avant:]

    def etat(self):
        return P.lire_etat(self.d["etat"])

    def fin(self):
        shutil.rmtree(self.bac, ignore_errors=True)


def el(i, typ, quand, **k):
    return dict({"id": "n-%s" % i, "type": typ, "titre": "Titre %s" % i, "phrase": "Phrase %s." % i, "cle": "cle-%s" % i, "quand": quand, "lu": False, "nombre": 1,
                 "lien": "#fiche/movie/%s" % i}, **k)


print("6. sans abonnement, rien ne part")
B = Banc(profils_=())
B.poser("parent", el(1, "probleme", t(14)))
cr, r = B.passe(t(14, 1))
verifier("aucun abonnement : aucun appel au service de notification", r == [] and cr["envois"] == [] and cr["profils"] == {})
verifier("aucun abonnement : aucun journal d'envoi", not os.path.exists(B.d["etat"] + "/journal.jsonl"))
B.fin()

print("7. activation, file, regroupement")
B = Banc()
B.poser("parent", el(1, "episode", t(13)), el(2, "probleme", t(13, 30)))
cr, r = B.passe(t(14))
verifier("ce qui date d'avant l'activation n'est jamais poussé (même un problème)", r == [] and all(d == "avant l'activation" for _, _, d in cr["profils"]["parent"]["nouveaux"]))
B.poser("parent", el(3, "episode", t(14, 1)))
cr, r = B.passe(t(14, 2))
verifier("un nouvel épisode après l'activation : un message, au bon appareil", len(r) == 1 and r[0]["n"]["title"] == "Titre 3" and r[0]["n"]["data"] == {"id": "cle-3", "k": "episode"})
verifier("le service reçoit la taille fixe et le Topic", r[0]["octets"] == 16 + 5 + 65 + P.TAILLE_FIXE + 17 and len(r[0]["entetes"]["Topic"]) == 32)
verifier("la pastille porte le nombre de non lus du centre", r[0]["n"]["app_badge"] == "3")
with tempfile.TemporaryDirectory() as _d:
    _o = os.path.join(_d, "notifs-ouvert-x.json")
    _j = {"non_lus": 4, "elements": [{"id": "a"}, {"id": "b", "lu": True}, {"id": "c"}, {"id": "p", "grave": True, "lu": True}, {"id": "q", "grave": True, "clos": True, "lu": True}]}
    verifier("pastille : centre jamais ouvert, total des non lus", P.pastille_de(_j, _o) == 4)
    P.ecrire_json(_o, {"ids": ["a", "b", "p", "q"]})
    verifier("pastille : comme la cloche, le nouveau depuis l'ouverture et la panne grave non close", P.pastille_de(_j, _o) == 2)
cr, r = B.passe(t(14, 3))
verifier("le même élément n'est jamais envoyé deux fois", r == [])
B.poser("parent", el(4, "sortie", t(14, 3)))
cr, r = B.passe(t(14, 4))
verifier("moins de 5 min après un envoi : en file, rien ne part", r == [] and cr["profils"]["parent"]["en_attente"] == 1)
B.poser("parent", el(5, "probleme", t(14, 4)))
cr, r = B.passe(t(14, 5))
verifier("un problème passe tout de suite, sans attendre la file", len(r) == 1 and r[0]["n"]["data"]["k"] == "probleme" and r[0]["entetes"]["Urgency"] == "high" and cr["profils"]["parent"]["en_attente"] == 1)
cr, r = B.passe(t(14, 8))
verifier("5 min écoulées : la file part", len(r) == 1 and r[0]["n"]["title"] == "Titre 4")
B.poser("parent", *[el(10 + i, "episode", t(14, 20)) for i in range(5)], el(20, "sortie", t(14, 20)))
cr, r = B.passe(t(14, 30))
verifier("rafale de 6 : UN message qui résume, pas six", len(r) == 1 and r[0]["n"]["body"] == "Du nouveau chez toi : 5 nouveaux épisodes, 1 sortie." and r[0]["n"]["navigate"].endswith("/#notifications"))
B.poser("parent", el(30, "episode", t(14, 40)), el(31, "sortie", t(14, 40)), el(32, "episode", t(14, 40), cle="cle-30", id="n-32b"))
cr, r = B.passe(t(14, 50))
verifier("3 éléments ou moins : un message chacun ; deux éléments du même titre n'en font qu'un", sorted(x["n"]["data"]["id"] for x in r) == ["cle-30", "cle-31"])
B.poser("parent", el(40, "episode", t(15), lu=True))
cr, r = B.passe(t(15, 10))
verifier("un élément déjà lu dans l'application n'est pas poussé", r == [] and cr["profils"]["parent"]["nouveaux"][0][2] == "déjà lu")
B.poser("parent", el(41, "episode", t(15, 20) - 100))
cr, r = B.passe(t(15, 20) + 86400)
verifier("un élément de plus d'un jour n'est pas poussé", r == [] and cr["profils"]["parent"]["nouveaux"][0][2] == "trop ancien")
B.fin()

print("8. heures calmes et résumé du jour")
B = Banc(prefs={"parent": dict(TOUT, resume={"actif": True, "heure": "07:30"})})
B.passe(t(22))
B.poser("parent", el(1, "episode", t(23, 30)), el(2, "arrivee", t(23, 40)), el(3, "montee", t(23, 50), nombre=82, cle="montees-j"))
cr, r = B.passe(t(23, 55))
verifier("heures calmes : rien ne sonne, tout attend le résumé", r == [] and cr["profils"]["parent"]["au_resume"] == 3)
B.poser("parent", el(4, "probleme", t(2, jour=16)))
cr, r = B.passe(t(2, 1, jour=16))
verifier("un problème sonne aussi la nuit", len(r) == 1 and r[0]["n"]["data"]["k"] == "probleme")
cr, r = B.passe(t(7, 29, jour=16))
verifier("07:29 : encore calme, pas de résumé", r == [])
cr, r = B.passe(t(7, 31, jour=16))
verifier("07:31 : UN résumé qui compte tout", len(r) == 1 and r[0]["n"]["title"] == "Ton résumé du jour" and r[0]["n"]["body"] == "1 arrivée, 1 nouvel épisode, 82 meilleures versions.")
verifier("le résumé n'est pas urgent et ouvre le centre", r[0]["entetes"]["Urgency"] == "normal" and r[0]["n"]["navigate"].endswith("/#notifications"))
cr, r = B.passe(t(7, 40, jour=16))
verifier("un seul résumé par jour", r == [])
B.poser("parent", el(5, "montee", t(10, jour=16), nombre=4, cle="montees-k"))
cr, r = B.passe(t(10, 5, jour=16))
verifier("une meilleure version arrivée après le résumé attend celui du lendemain", r == [] and cr["profils"]["parent"]["au_resume"] == 1)
cr, r = B.passe(t(7, 31, jour=17))
verifier("le lendemain : résumé avec les 4 meilleures versions", len(r) == 1 and r[0]["n"]["body"] == "4 meilleures versions.")
cr, r = B.passe(t(7, 31, jour=18))
verifier("rien à dire : pas de résumé vide", r == [])
B.poser("parent", el(6, "episode", t(22, 58, jour=18)))
B.etat()
P.ecrire_json(B.d["etat"] + "/etat.json", dict(B.etat(), profils={"parent": dict(B.etat()["profils"]["parent"], dernier_envoi=t(22, 57, jour=18))}))
cr, r = B.passe(t(22, 59, jour=18))
cr2, r2 = B.passe(t(23, 5, jour=18))
verifier("mis en file juste avant 23:00 : ne sonne pas après 23:00, rejoint le résumé", r == [] and r2 == [] and cr2["profils"]["parent"]["au_resume"] == 1 and cr2["profils"]["parent"]["en_attente"] == 0)
B.fin()
B = Banc(prefs={"parent": dict(TOUT, resume={"actif": False, "heure": "07:30"})})
B.passe(t(9))
B.poser("parent", el(1, "montee", t(9, 30)), el(2, "arrivee", t(9, 30)))
cr, r = B.passe(t(9, 40))
cr2, r2 = B.passe(t(7, 31, jour=16))
verifier("résumé coupé : la meilleure version ne part jamais, l'arrivée sonne", [x["n"]["data"]["k"] for x in r] == ["arrivee"] and r2 == [])
B.fin()

B = Banc()
B.passe(t(9))
B.poser("parent", el(1, "arrivee", t(9, 30), pour_toi="demander", envoi="immediat"), el(2, "arrivee", t(9, 30), envoi="resume"), el(3, "date", t(9, 30), envoi="resume"),
        el(4, "annonce", t(9, 30), envoi="immediat"), el(5, "episode", t(9, 30), envoi="aucun"), el(6, "arrivee", t(9, 30), pour_toi="prevenir"))
cr, r = B.passe(t(9, 40))
verifier("passe complète, réglages par défaut : seules les arrivées demandées ou « Me prévenir » sonnent", sorted(x["n"]["data"]["id"] for x in r) == ["cle-1", "cle-6"])
verifier("autre arrivée, date repoussée, annonce : au résumé ; conseil « aucun » : nulle part", cr["profils"]["parent"]["au_resume"] == 3)
cr, r = B.passe(t(7, 31, jour=16))
verifier("le résumé du lendemain les compte", len(r) == 1 and r[0]["n"]["body"] == "1 arrivée, 1 date repoussée, 1 annonce.")
B.fin()

print("8 bis. « Cette nuit » : toujours au résumé du matin, fusionné avec lui")
verifier("« Cette nuit » ne sonne jamais seul : réglé « sonne », conseillé « immediat », de jour", all(P.decider(dict({"type": "nuit"}, **k), TOUT, JOUR) == "resume" for k in ({}, {"envoi": "immediat"}, {"envoi": "resume"})))
verifier("« Cette nuit » coupé dans les préférences ou conseillé « aucun » : rien", P.decider({"type": "nuit"}, dict(PR, types=dict(PR["types"], nuit=False)), JOUR) == "rien" and P.decider({"type": "nuit", "envoi": "aucun"}, PR, JOUR) == "rien")
B = Banc()
B.passe(t(22))
B.poser("parent", el(1, "arrivee", t(23, 30), envoi="resume"), el(2, "montee", t(23, 50), nombre=12, cle="montees-j", envoi="resume"),
        el(3, "nuit", t(7, 0, jour=16), titre="Cette nuit", phrase="3 films passés en 4K, 1 demande introuvable.", cle="nuit-2027-01-15", lien="#nuit/2027-01-15", envoi="resume"))
cr, r = B.passe(t(7, 5, jour=16))
verifier("07:05, heures calmes : « Cette nuit » ne part pas", r == [] and cr["profils"]["parent"]["au_resume"] == 3)
cr, r = B.passe(t(7, 31, jour=16))
verifier("07:31 : UNE seule notification le matin, pas deux", len(r) == 1)
verifier("elle porte la phrase de la nuit puis le compte du reste", r[0]["n"]["title"] == "Cette nuit" and r[0]["n"]["body"] == "3 films passés en 4K, 1 demande introuvable. Aussi : 1 arrivée, 12 meilleures versions." and r[0]["n"]["navigate"].endswith("/#notifications") and r[0]["n"]["data"]["k"] == "resume")
B.poser("parent", el(4, "nuit", t(7, 0, jour=17), titre="Cette nuit", phrase="Nuit calme : rien à signaler", cle="nuit-2027-01-16", lien="#nuit/2027-01-16"))
cr, r = B.passe(t(7, 31, jour=17))
verifier("« Cette nuit » seule : une notification qui ouvre la nuit ; sans champ envoi, même règle", len(r) == 1 and r[0]["n"]["body"] == "Nuit calme : rien à signaler." and r[0]["n"]["navigate"].endswith("/#nuit/2027-01-16"))
B.fin()
B = Banc(prefs={"parent": dict(PR, types=dict(PR["types"], nuit=False))})
B.passe(t(22))
B.poser("parent", el(1, "nuit", t(7, 0, jour=16), phrase="x", cle="nuit-a"), el(2, "arrivee", t(23, 30)))
cr, r = B.passe(t(7, 31, jour=16))
verifier("« Cette nuit » coupée par le profil : le résumé part sans elle", len(r) == 1 and r[0]["n"]["title"] == "Ton résumé du jour" and r[0]["n"]["body"] == "1 arrivée.")
B.fin()
long_ = P.message("resume", [{"type": "nuit", "phrase": "p" * 400, "quand": 1}, {"type": "arrivee"}, {"type": "montee", "nombre": 82}])
verifier("phrase de nuit trop longue : coupée, le compte du reste reste lisible, 160 caractères au plus", len(long_["phrase"]) <= 160 and long_["phrase"].endswith("… Aussi : 1 arrivée, 82 meilleures versions."))
verifier("resume_court pris en priorité pour la notification du matin", P.message("resume", [{"type": "nuit", "phrase": "p" * 400, "resume_court": "5 films et 1 série améliorés, 6 demandes, 5 laissés", "quand": 1}, {"type": "arrivee"}])["phrase"] == "5 films et 1 série améliorés, 6 demandes, 5 laissés. Aussi : 1 arrivée.")
verifier("resume_court vide ou d'un mauvais type : repli sur la phrase longue", [P.message("resume", [{"type": "nuit", "phrase": "Phrase longue", "resume_court": v, "quand": 1}])["phrase"] for v in ("", "  ", None, 12)] == ["Phrase longue."] * 4)
B = Banc()
B.passe(t(22))
B.poser("parent", el(1, "nuit", t(7, 0, jour=16), phrase="p" * 300, resume_court="2 films améliorés, 1 demande", cle="nuit-c", lien="#nuit/2027-01-15", envoi="resume"), el(2, "montee", t(23, 50), nombre=3, cle="m"))
cr, r = B.passe(t(7, 31, jour=16))
verifier("passe complète : resume_court traverse la file jusqu'au message", len(r) == 1 and r[0]["n"]["body"] == "2 films améliorés, 1 demande. Aussi : 3 meilleures versions.")
B.fin()
verifier("deux nuits en attente : la plus récente", P.message("resume", [{"type": "nuit", "phrase": "ancienne", "quand": 1}, {"type": "nuit", "phrase": "récente", "quand": 2}])["phrase"] == "récente.")

print("9. profils")
B = Banc(profils_=("parent", "camille"), prefs={"camille": RIEN})
B.abonner("parent", "tablette")
os.makedirs(B.d["donnees"] + "/abonnements/enfants")
priv, pub = P.nouvelle_cle()
P.ecrire_json(B.d["donnees"] + "/abonnements/enfants/tel.json", {"profil": "enfants", "endpoint": "https://web.push.apple.com/jeton-enfants-tel", "origine": "https://application.exemple:8484", "cles": {"p256dh": P.b64u(pub), "auth": P.b64u(os.urandom(16))}})
P.ecrire_json(B.d["donnees"] + "/abonnements/parent/intrus.json", {"profil": "camille", "endpoint": "https://web.push.apple.com/jeton-camille-intrus", "origine": "https://application.exemple:8484", "cles": {"p256dh": P.b64u(pub), "auth": P.b64u(os.urandom(16))}})
B.passe(t(9))
for pid in ("parent", "camille", "enfants"):
    B.poser(pid, el("e-" + pid, "episode", t(9, 30)))
cr, r = B.passe(t(9, 40))
verifier("chaque appareil du profil reçoit le message", sorted((x["profil"], x["appareil"]) for x in r) == [("parent", "tablette"), ("parent", "tel")])
verifier("le profil Enfants ne reçoit jamais rien, même avec un fichier d'abonnement", "enfants" not in cr["profils"] and cr["refuses"] == 2)
verifier("un profil qui a tout coupé ne reçoit rien", all(x["profil"] != "camille" for x in r))
verifier("le message d'un profil ne part pas chez l'autre", all(x["n"]["data"]["id"] == "cle-e-parent" for x in r))
B.fin()

print("10. abonnements morts, reprises, refus")
B = Banc()
B.abonner("parent", "ancien")
B.passe(t(9))
B.poser("parent", el(1, "episode", t(9, 30)))
B.codes = [410, 201]
cr, r = B.passe(t(9, 40))
verifier("410 : l'abonnement mort est retiré, l'autre appareil est servi", cr["retires"] == 1 and not os.path.exists(B.d["donnees"] + "/abonnements/parent/ancien.json") and os.path.exists(B.d["donnees"] + "/abonnements/parent/tel.json"))
B.poser("parent", el(2, "episode", t(10)))
B.codes = [(429, "600")]
cr, r = B.passe(t(10, 1))
verifier("429 : mis en reprise, abonnement gardé", cr["reessais"] == 1 and os.path.exists(B.d["donnees"] + "/abonnements/parent/tel.json") and len(B.etat()["reessais"]) == 1)
cr, r = B.passe(t(10, 5))
verifier("Retry-After respecté : pas de reprise avant 10 min", r == [])
cr, r = B.passe(t(10, 12))
verifier("reprise après le délai : remis, file vide", len(r) == 1 and r[0]["n"]["title"] == "Titre 2" and B.etat()["reessais"] == [])
B.poser("parent", el(3, "episode", t(11)))
B.codes = [503, 0, 500, 502, 503, 503]
cr, r = B.passe(t(11, 1)); quand = t(11, 1); total = len(r)
for _ in range(8):
    quand += 3600 // 2
    cr, r = B.passe(quand); total += len(r)
verifier("panne durable du service : 5 essais au plus, puis abandon", total == P.ESSAIS_MAX and B.etat()["reessais"] == [])
B.poser("parent", el(4, "episode", quand + 10))
B.codes = [403]
cr, r = B.passe(quand + 400)
verifier("403 : pas de reprise, abonnement gardé, refus de la clé noté", cr["reessais"] == 0 and os.path.exists(B.d["donnees"] + "/abonnements/parent/tel.json") and B.etat().get("refus_cle") == quand + 400)
B.poser("parent", el(5, "episode", quand + 500))
B.codes = [404]
cr, r = B.passe(quand + 900)
verifier("404 : abonnement retiré", cr["retires"] == 1 and not os.path.exists(B.d["donnees"] + "/abonnements/parent/tel.json"))
cr, r = B.passe(quand + 1000)
verifier("plus aucun appareil : file et curseur du profil oubliés", "parent" not in B.etat()["profils"])
journal = open(B.d["etat"] + "/journal.jsonl", encoding="utf-8").read()
lignes = [json.loads(x) for x in journal.splitlines()]
verifier("journal : une ligne par envoi, avec code et taille", len(lignes) >= 9 and all(set(x) == {"t", "p", "a", "k", "n", "code", "o", "e", "suite"} for x in lignes))
verifier("journal sans contenu personnel : ni titre, ni phrase, ni profil, ni adresse, ni clé", not any(m in journal for m in ("Titre", "Phrase", "parent", "push.apple", "jeton", "cle-", "https")))
verifier("journal et état en droits 600", all(stat.S_IMODE(os.stat(B.d["etat"] + "/" + f).st_mode) == 0o600 for f in ("journal.jsonl", "etat.json")))
verifier("dates du journal en nombres", all(isinstance(x["t"], int) for x in lignes))
B.fin()

print("11. simulation, interrupteur, essai demandé depuis l'application")
B = Banc()
B.passe(t(9))
B.poser("parent", el(1, "episode", t(9, 30)))
avant = open(B.d["etat"] + "/etat.json").read()
cr, r = B.passe(t(9, 40), envoyer=False)
verifier("simulation : dit ce qui partirait, en clair", len(cr["envois"]) == 1 and json.loads(cr["envois"][0]["clair"])["notification"]["title"] == "Titre 1")
verifier("simulation : aucun appel au service, état inchangé, pas de journal", r == [] and open(B.d["etat"] + "/etat.json").read() == avant and not os.path.exists(B.d["etat"] + "/journal.jsonl"))
open(B.d["etat"] + "/push.off", "w").close()
cr, r = B.passe(t(9, 41))
verifier("interrupteur posé : rien ne part", r == [] and cr["arret"] is True)
os.remove(B.d["etat"] + "/push.off")
cr, r = B.passe(t(9, 42))
verifier("interrupteur retiré : l'élément en attente part (rien de perdu)", len(r) == 1)
os.makedirs(B.d["donnees"] + "/essais")
P.ecrire_json(B.d["donnees"] + "/essais/a.json", {"profil": "parent", "appareil": "tel", "quand": t(9, 43)})
P.ecrire_json(B.d["donnees"] + "/essais/b.json", {"profil": "parent", "appareil": "tel", "quand": t(8)})
P.ecrire_json(B.d["donnees"] + "/essais/c.json", {"profil": "enfants", "appareil": "tel", "quand": t(9, 43)})
P.ecrire_json(B.d["donnees"] + "/essais/d.json", {"profil": "parent", "appareil": "autre", "quand": t(9, 43)})
cr, r = B.passe(t(9, 44))
verifier("essai demandé depuis l'application : un message d'essai, à cet appareil seulement", len(r) == 1 and r[0]["n"]["body"] == "Les notifications sont actives sur cet appareil." and "app_badge" not in r[0]["n"])
verifier("demandes d'essai périmée, d'un enfant, d'un appareil inconnu : ignorées ; toutes retirées", os.listdir(B.d["donnees"] + "/essais") == [])
B2 = P.passe(maintenant=t(9, 50), envoyer=True, transport=B.transport, secret=None, dossiers=dict(B.d), sortie=None)
verifier("sans élément nouveau, la clé n'est même pas demandée", B2["envois"] == [])
B.fin()
verifier("aucune redirection suivie par l'envoi réel", P._SansRedirection().redirect_request(None, None, 302, "", {}, "https://ailleurs.exemple/") is None)

# ---------------------------------------------------------------- 12. clé d'envoi
print("12. clé d'envoi")
bac = tempfile.mkdtemp(prefix="push-test-")
env = dict(os.environ, PUSH_SECRET=bac + "/secrets/push-vapid.json", PUSH_DONNEES=bac + "/data/push", PUSH_SAUVEGARDES=bac + "/sauvegardes", PUSH_ETAT=bac + "/etat")
os.makedirs(bac + "/data")


def cles(*a):
    return subprocess.run([sys.executable, "-I", PILE + "/scripts/push/push-cles.py", *a], env=env, capture_output=True, text=True)


r0 = cles("--simuler")
verifier("--simuler n'écrit rien", r0.returncode == 0 and not os.path.exists(env["PUSH_SECRET"]))
verifier("--appliquer sans adresse HTTPS : refus", cles("--appliquer").returncode == 2 and cles("--appliquer", "--origine", "http://maison:8480").returncode == 2)
r1 = cles("--appliquer", "--origine", "https://application.exemple:8484")
s = json.load(open(env["PUSH_SECRET"]))
verifier("clé créée en droits 600", r1.returncode == 0 and stat.S_IMODE(os.stat(env["PUSH_SECRET"]).st_mode) == 0o600)
verifier("la sortie n'affiche aucun secret", s["privee"] not in r1.stdout + r1.stderr and s["publique"] not in r1.stdout)
pub = json.load(open(bac + "/data/push/cle-publique.json"))
verifier("clé publique posée pour la page, sans la partie privée", pub["cle"] == s["publique"] and "privee" not in pub and len(P.b64d(pub["cle"])) == 65 and isinstance(pub["cree"], int))
r2 = cles("--appliquer", "--origine", "https://application.exemple:8484")
verifier("une seule fois : un second --appliquer ne change pas la clé", json.load(open(env["PUSH_SECRET"])) == s and "rien à faire" in r2.stdout)
r3 = cles("--retour")
gardes = os.listdir(bac + "/sauvegardes")
verifier("--retour : clé mise de côté en 600, clé publique retirée", not os.path.exists(env["PUSH_SECRET"]) and len(gardes) == 1 and stat.S_IMODE(os.stat(bac + "/sauvegardes/" + gardes[0]).st_mode) == 0o600 and not os.path.exists(bac + "/data/push/cle-publique.json"))
r4 = subprocess.run([sys.executable, "-I", PILE + "/scripts/push/push-envoi.py", "--simuler", "--exemple"], env=env, capture_output=True, text=True)
verifier("push-envoi --simuler --exemple : montre ce qui partirait, sans rien garder", r4.returncode == 0 and r4.stdout.count("PARTIRAIT") == 4 and "taille fixe" in r4.stdout and not os.path.exists(bac + "/etat"))
r5 = subprocess.run([sys.executable, "-I", PILE + "/scripts/push/push-envoi.py", "--simuler"], env=dict(env, PUSH_NOTIFS=bac + "/n", PUSH_PROFILS=bac + "/p.json"), capture_output=True, text=True)
verifier("push-envoi --simuler sans abonnement : « rien ne partirait »", r5.returncode == 0 and "rien ne partirait" in r5.stdout)
shutil.rmtree(bac)
suivi = subprocess.run(["git", "-C", PILE, "check-ignore", "-q", "secrets/push-vapid.json"]).returncode
verifier("la clé d'envoi est hors de git", suivi == 0)
suivi = subprocess.run(["git", "-C", PILE, "check-ignore", "-q", "config/demandes/data/push/abonnements/parent/x.json"]).returncode
verifier("les abonnements sont hors de git", suivi == 0)

# ---------------------------------------------------------------- 13. accord avec le module de la page (correctif, puis code posé)
print("13. module de la page")
for ch in (PILE + "/config/demandes/app/push.py", PILE + "/plan/ia-autour-20261225/push/correctifs-page/fichiers/push.py"):
    if os.path.exists(ch):
        break
else:
    ch = None
if ch:
    bac = tempfile.mkdtemp(prefix="push-test-")
    os.environ["DEMANDES_ETAT"] = bac + "/data/etat.db"
    spec = importlib.util.spec_from_file_location("push_page", ch); M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
    os.makedirs(bac + "/data/push")
    P.ecrire_json(bac + "/data/push/cle-publique.json", {"cle": P.b64u(pub_as), "cree": 5})
    P.ecrire_json(bac + "/profils.json", {"profils": [{"id": "parent", "enfant": False}, {"id": "enfants", "enfant": True}]})
    abo = {"endpoint": "https://web.push.apple.com/jeton-parent-x", "keys": {"p256dh": P.b64u(pub_ua), "auth": P.b64u(auth)}}
    code, rep = M.abonner("parent", False, abo, "https://application.exemple:8484", maintenant=100)
    bons, refuses = P.abonnements(bac + "/data/push", P.profils(bac + "/profils.json"))
    verifier("l'abonnement écrit par la page est lu et admis par l'envoi", code == 200 and rep["ok"] and len(bons.get("parent", [])) == 1 and refuses == [])
    fichier = bons["parent"][0]["_chemin"]
    verifier("fichier d'abonnement en droits 600, nommé par une empreinte (pas par l'adresse)", stat.S_IMODE(os.stat(fichier).st_mode) == 0o600 and "jeton" not in fichier and bons["parent"][0]["appareil"] == rep["appareil"])
    verifier("dates en nombres", bons["parent"][0]["cree"] == 100)
    verifier("la page refuse le profil Enfants", M.abonner("enfants", True, abo, "https://application.exemple:8484")[0] == 403 and not os.path.exists(bac + "/data/push/abonnements/enfants"))
    verifier("la page refuse une origine en HTTP", M.abonner("parent", False, abo, "http://maison:8480")[0] == 400)
    verifier("la page refuse une adresse hors du service d'Apple", M.abonner("parent", False, dict(abo, endpoint="https://ailleurs.exemple/x"), "https://application.exemple:8484")[0] == 400)
    verifier("la page refuse des clés absentes", M.abonner("parent", False, {"endpoint": abo["endpoint"], "keys": {}}, "https://application.exemple:8484")[0] == 400)
    e = M.etat("parent", False, rep["appareil"])
    verifier("état pour la page : clé publique, abonné, sans rien de l'abonnement", e["cle"] == P.b64u(pub_as) and e["abonne"] is True and e["appareils"] == 1 and "endpoint" not in json.dumps(e))
    verifier("état pour le profil Enfants : indisponible, sans clé", M.etat("enfants", True, "")["disponible"] is False and "cle" not in M.etat("enfants", True, ""))
    code, _ = M.essai("parent", False, rep["appareil"], maintenant=200)
    d = P.lire_json(bac + "/data/push/essais/" + os.listdir(bac + "/data/push/essais")[0], {})
    verifier("demande d'essai déposée au format attendu par l'envoi", code == 200 and d == {"profil": "parent", "appareil": rep["appareil"], "quand": 200})
    verifier("une seule demande d'essai par minute et par appareil", M.essai("parent", False, rep["appareil"], maintenant=210)[0] == 429)
    verifier("essai refusé pour un appareil non abonné", M.essai("parent", False, "0" * 16, maintenant=400)[0] == 404)
    code, _ = M.desabonner("parent", rep["appareil"])
    verifier("désabonnement : fichier retiré, l'envoi ne voit plus rien", code == 200 and P.abonnements(bac + "/data/push", P.profils(bac + "/profils.json"))[0] == {})
    verifier("identifiant d'appareil piégé refusé", M.desabonner("parent", "../../etat")[0] == 400)
    shutil.rmtree(bac)
else:
    print("  (module de la page absent : accord non vérifié)")
    ko += 1

# ---------------------------------------------------------------- 14. service worker (gestionnaires push et notificationclick), avec node
print("14. service worker")
sw = None
for ch in (PILE + "/config/demandes/app/sw.js", PILE + "/plan/ia-autour-20261225/push/correctifs-page/fichiers/sw-ajout.js"):
    if os.path.exists(ch) and "// push-20261225" in open(ch, encoding="utf-8").read():
        src = open(ch, encoding="utf-8").read()
        sw = src[src.index("// push-20261225"):]
        break
if sw and shutil.which("node"):
    banc = r"""
const G = {}, vus = [], pastilles = [], ouverts = [], messages = []; let clients_ = [];
const location = { origin: "https://application.exemple:8484" };
const navigator = { setAppBadge: n => { pastilles.push(n); return Promise.resolve(); }, clearAppBadge: () => { pastilles.push(0); return Promise.resolve(); } };
const self = { navigator, addEventListener: (n, f) => { G[n] = f; }, registration: { showNotification: (t, o) => { vus.push([t, o]); return Promise.resolve(); } },
  clients: { matchAll: () => Promise.resolve(clients_), openWindow: u => { ouverts.push(u); return Promise.resolve(); } } };
%s
async function pousser(texte) { let p; G.push({ data: texte == null ? null : { json: () => JSON.parse(texte) }, waitUntil: x => { p = x; } }); await p; }
async function toucher(lien) { let p, ferme = false; G.notificationclick({ notification: { close: () => { ferme = true; }, data: lien ? { lien } : null }, waitUntil: x => { p = x; } }); await p; return ferme; }
(async () => {
  const R = {};
  await pousser(JSON.stringify({ web_push: 8030, notification: { title: "Titre", body: "Phrase.", navigate: "https://application.exemple:8484/#fiche/tv/1", tag: "abc", app_badge: "3" } }));
  R.normal = vus[0][0] === "Titre" && vus[0][1].body === "Phrase." && vus[0][1].tag === "abc" && vus[0][1].data.lien.endsWith("#fiche/tv/1") && pastilles[0] === 3;
  await pousser("{illisible"); R.illisible = vus.length === 2 && vus[1][0] === "Médiathèque" && vus[1][1].body.length > 0;
  await pousser(null); R.vide = vus.length === 3;
  await pousser(JSON.stringify({ notification: { title: "X", navigate: "https://ailleurs.exemple/piege", app_badge: "0" } }));
  R.etranger = vus[3][1].data.lien === "https://application.exemple:8484/" && pastilles[1] === 0;
  R.ferme = await toucher("https://application.exemple:8484/#fiche/tv/1"); R.ouvre = ouverts[0] === "https://application.exemple:8484/#fiche/tv/1";
  clients_ = [{ url: "https://application.exemple:8484/#accueil", postMessage: m => messages.push(m), focus: () => { messages.push("focus"); return Promise.resolve(); } }];
  await toucher("https://application.exemple:8484/#fiche/tv/1");
  R.deja = ouverts.length === 1 && messages[0].push === "ouvrir" && messages[0].lien === "#fiche/tv/1" && messages[1] === "focus";
  await toucher(null); R.sans = messages.length === 3 && messages[2] === "focus";
  console.log(JSON.stringify(R));
})();
""" % sw
    r = subprocess.run(["node", "-e", banc], capture_output=True, text=True, timeout=30)
    try:
        R = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        R = {}
        print(r.stderr[-400:])
    for cle, nom in (("normal", "message reçu : notification affichée avec titre, phrase, adresse ; pastille posée"),
                     ("illisible", "message illisible : une notification est quand même affichée (jamais de message muet)"),
                     ("vide", "message vide : une notification est quand même affichée"),
                     ("etranger", "adresse d'un autre site ignorée ; pastille à zéro effacée"),
                     ("ferme", "toucher ferme la notification"), ("ouvre", "application fermée : elle s'ouvre sur la fiche"),
                     ("deja", "application déjà ouverte : elle passe devant et va à la fiche, sans seconde fenêtre"),
                     ("sans", "notification sans adresse : l'application passe devant")):
        verifier(nom, R.get(cle) is True)
else:
    print("  (service worker du correctif ou node absent : non vérifié)")
    ko += 1

print("\npush-test : %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
