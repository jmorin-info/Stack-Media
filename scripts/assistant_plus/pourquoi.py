# -*- coding: utf-8 -*-
"""assistant_plus.pourquoi (v102) : « pourquoi ce titre n'est-il pas disponible ? » Cause établie par RÈGLES à partir d'états DÉJÀ STOCKÉS ;
aucune requête, aucun modèle, aucune recherche chez les indexeurs. Cause inconnue = on le dit.

pourquoi(titre, faits, profil, profils_adultes, maintenant) -> {cause, certitude ('etablie'|'possible'|'inconnue'), phrase, preuve, suite, action}
  titre  : texte du titre (donnée : nettoyé, jamais interprété) ;
  faits  : dict de ce qui est déjà connu (clés facultatives ; absent = non mesuré), None si le titre est introuvable :
    enfants_ok  bool   filtre commun (ok_enfants_cand) ; sans effet ici : un profil non adulte ne reçoit jamais d'explication ;
    fichier     {attendu: bool (Radarr/Sonarr : fichier présent), present: bool|None (fichier sur le disque), chemin: str|None} ;
    disque      {etat: 'ok'|'incident', raisons: [..], depuis: ts, porte_le_titre: bool|None} ; si `fichier.chemin` est connu, porte_le_titre
                est DÉDUIT du chemin (PREFIXES_DISQUES) ; sinon la cause reste « possible » (formulation conditionnelle) ;
    lien        'pret'|'a-renouveler'|'renouvele'|'introuvable' ;
    arr         {code, texte, maj?}  serveur.etat_titre (telechargement, attente, echec, bloque, import, recherche, introuvable, pause, partiel, disponible) ;
    dispo       dict dispo.composer / statut_cache (code : bib, encours, cinema, bientot, verif, dispo, indispo ; detail ; date_fr ; verifie?/maj?).
  `maj` (arr) ou `verifie` (dispo) : instant de lecture ; trop ancien = ignoré (non mesuré). Absent = lecture faite à l'instant.
  profils_adultes : LISTE BLANCHE fournie par l'appelant. Tout autre profil (ou liste absente) est traité comme Enfants : pour un profil
  restreint reçoit TOUJOURS la même phrase fixe, titre accepté ou non, connu ou non : ni raison de disque, ni texte de file, ni chemin.
États contradictoires (ex. « disponible » et « introuvable ») = cause inconnue. Ne propose jamais de chercher ailleurs, de prendre une autre
version ni de remplacer un fichier."""
import os, sys, time
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import commun as C

ARR_VIEUX_S = 15 * 60
DISPO_VIEUX_S = 36 * 3600
PREFIXES_DISQUES = {"trident": ("/mnt/trident/", "/data/trident/", "/srv/media/trident/"), "pool": ("/data/library/", "/srv/media/library/")}
SANS_RIEN = {"cause": "profil_restreint", "certitude": "etablie", "phrase": "Je ne peux pas répondre à cette question depuis ce profil.", "preuve": "filtre du profil", "suite": None, "action": None}
ABSENT = ("introuvable", "pause", "recherche")
EN_ROUTE = ("echec", "bloque", "import", "attente", "telechargement")


def _r(cause, phrase, preuve="", suite=None, action=None, certitude="etablie"):
    return {"cause": cause, "certitude": certitude, "phrase": phrase, "preuve": preuve, "suite": suite, "action": action}


def _frais(d, cle, limite, now):
    """dict d'état utilisable ? Instant de lecture présent : il doit être récent et fini ; absent : lecture à l'instant."""
    if not isinstance(d, dict):
        return {}
    if cle in d and not C.frais(d.get(cle), now, limite):
        return {}
    return d


def _disque_porte(d, fi):
    """True / False / None : le disque en incident porte-t-il le titre ? Déduit du chemin du fichier quand il est connu."""
    ch = fi.get("chemin")
    nom = d.get("nom")
    if isinstance(ch, str) and ch and nom in PREFIXES_DISQUES:
        return ch.startswith(PREFIXES_DISQUES[nom])
    if isinstance(d.get("porte_le_titre"), bool):
        return d["porte_le_titre"]
    return None


def pourquoi(titre, faits, profil="", profils_adultes=None, maintenant=None):
    now = maintenant if maintenant is not None else time.time()
    f = faits if isinstance(faits, dict) else {}
    adulte = isinstance(profils_adultes, (list, tuple, set, frozenset)) and profil in profils_adultes
    if not adulte:
        return dict(SANS_RIEN)          # tout profil non adulte : UNE phrase fixe (titre refusé, accepté, inconnu, sans faits), jamais de raison ni de détail
    nom = "« %s »" % C.donnee(titre, 80)
    d = f.get("disque") if isinstance(f.get("disque"), dict) else {}
    fi = f.get("fichier") if isinstance(f.get("fichier"), dict) else {}
    a = _frais(f.get("arr"), "maj", ARR_VIEUX_S, now)
    dp = f.get("dispo") if isinstance(f.get("dispo"), dict) else {}
    dp = _frais(dp, "verifie", DISPO_VIEUX_S, now) if dp.get("code") in ("dispo", "indispo") else _frais(dp, "maj", DISPO_VIEUX_S, now)
    ac, at, dc = a.get("code"), C.donnee(a.get("texte"), 100), dp.get("code")
    incident = d.get("etat") == "incident"
    porte = _disque_porte(d, fi) if incident else None
    if incident and porte is True:
        rs = ", ".join(C.donnee(x, 60) for x in (d.get("raisons") or [])[:2]) or "raison non notée"
        return _r("disque_quarantaine", "%s est sur un disque mis en quarantaine (%s) : la lecture est suspendue tant que le disque n'est pas rétabli." % (nom, rs),
                  "état des disques depuis le %s ; chemin du fichier sur ce disque" % C.date_fr(d.get("depuis")), "Attendre le retour du disque ; un adulte peut lire le bilan de santé.", "lire_bilan")
    if fi.get("attendu") is True and fi.get("present") is False:
        return _r("fichier_manquant", "%s est bien dans la médiathèque mais son fichier est introuvable sur le disque." % nom,
                  "la base dit « fichier présent », le disque ne le montre pas", "Vérifier le disque et la corbeille ; si le fichier y est, il peut être remis.", "lire_bilan")
    present = ac == "disponible" or dc == "bib"
    if (ac == "disponible" and dc in ("indispo", "bientot", "cinema", "verif")) or (dc == "bib" and ac in ABSENT) or (ac in ABSENT and dc == "bib"):
        return _r("inconnue", "Je ne sais pas pourquoi %s n'est pas disponible : les états connus se contredisent." % nom,
                  "états contradictoires (file : %s ; disponibilité : %s)" % (ac, dc), None, None, "inconnue")
    res = None
    if ac == "echec":
        res = _r("arrivee_echec", "%s : l'arrivée a échoué (%s)." % (nom, at or "échec"), "file de Radarr/Sonarr : « %s »" % (at or ac), "Un adulte peut lire l'état de la file.", "lire_bilan")
    elif ac == "bloque":
        res = _r("arrivee_non_rangee", "%s est arrivé mais n'est pas rangé : %s." % (nom, at or "rangement bloqué"), "file de Radarr/Sonarr : « %s »" % (at or ac), "Le rangement a besoin d'un coup de main d'un adulte.", "lire_bilan")
    elif ac == "import":
        res = _r("arrivee_rangement", "%s est arrivé, le rangement est en cours." % nom, "file de Radarr/Sonarr : import", "Rien à faire : quelques instants.")
    elif ac == "attente":
        res = _r("arrivee_attente", "%s est demandé : la station attend une meilleure copie (30 minutes au plus)." % nom, "file de Radarr/Sonarr : délai", "Rien à faire.")
    elif ac == "telechargement":
        res = _r("en_cours", "%s est en route : %s." % (nom, at or "téléchargement"), "file de Radarr/Sonarr", "Rien à faire.")
    elif f.get("lien") in ("a-renouveler", "introuvable"):      # après « arrivé / en cours » : un titre qui arrive ne dépend pas d'un ancien lien
        lien = f["lien"]
        res = _r("lien_tombe", "%s : le lien de lecture en streaming est tombé%s." % (nom, " et n'a pas pu être renouvelé" if lien == "introuvable" else ", un renouvellement est prévu"),
                 "veille des liens : état « %s »" % lien, "Attendre le prochain passage de la veille des liens." if lien == "a-renouveler" else "Un adulte peut lire le journal de la veille des liens.", "lire_bilan")
    elif ac == "partiel":
        res = _r("partiel", "%s : des épisodes manquent (%s)." % (nom, at), "Sonarr : épisodes présents/attendus", "Rien à faire : la station complète seule.")
    elif present:
        res = _r("aucune", "%s est disponible : rien ne le bloque d'après les états connus." % nom, "Radarr/Sonarr ou médiathèque", None)
    elif dc in ("bientot", "cinema"):
        res = _r("pas_sorti", "%s n'est pas encore disponible : %s." % (nom, C.donnee(dp.get("detail"), 120) or "pas encore sorti"),
                 "calendrier des sorties (TMDb), date %s" % (C.donnee(dp.get("date_fr")) or "inconnue"), "Rien à faire avant la sortie : la récupération est automatique s'il est demandé.")
    elif ac in ("introuvable", "recherche"):
        res = _r("demande_rien_trouve", "%s est demandé mais rien n'a encore été trouvé%s." % (nom, " (recherche en cours)" if ac == "recherche" else ""),
                 "file de Radarr/Sonarr : « %s »" % (at or ac), "La station réessaie seule à intervalles réguliers.")
    elif ac == "pause":
        res = _r("non_surveille", "%s est en pause : il n'est pas surveillé, donc rien n'est cherché." % nom, "Radarr/Sonarr : non surveillé", None)
    elif dc == "indispo":
        res = _r("sorti_pas_dispo", "%s est sorti mais aucune bonne version n'est encore disponible." % nom, "dernière vérification de disponibilité : négative", "Rien à faire : la vérification est renouvelée seule.")
    elif dc == "verif":
        res = _r("verification", "%s : la disponibilité est en cours de vérification." % nom, "vérification en file", "Redemander dans quelques minutes.")
    elif dc == "encours":
        res = _r("en_cours", "%s est demandé : %s." % (nom, C.donnee(dp.get("detail"), 100) or "en cours"), "état de la demande")
    elif dc == "dispo":
        res = _r("pas_demande", "%s est trouvable mais pas encore dans la médiathèque : il n'a pas été demandé." % nom, "vérification de disponibilité positive, aucune demande", None)
    if res is None or res["cause"] in ("aucune",):
        if incident and porte is None:       # disque en incident, titre non localisé : hypothèse, pas une cause établie
            rs = ", ".join(C.donnee(x, 60) for x in (d.get("raisons") or [])[:2]) or "raison non notée"
            return _r("disque_possible", "Un disque est en quarantaine (%s) ; si %s s'y trouve, c'est peut-être pour cela qu'il ne se lit pas." % (rs, nom),
                      "état des disques ; emplacement du fichier inconnu", "Un adulte peut lire le bilan de santé.", "lire_bilan", "possible")
    if res is not None:
        return res
    return _r("inconnue", "Je ne sais pas pourquoi %s n'est pas disponible : aucun état connu ne l'explique." % nom,
              "états consultés : disque, fichier, lien, file, disponibilité, sans résultat", None, None, "inconnue")


def faits_depuis_donnees(tmdb, liens_etat=None, releve=None, maintenant=None):
    """Lit SEULEMENT les états stockés (lecture seule) : liens (data/liens/etat.json, chemin de la page : /data/liens/etat.json) et disques
    (clé « disques » du relevé expurgé /data/assistant/releve.json, écrit par releve-assistant.py). Relevé absent, illisible ou vieux : la clé manque (non mesuré).
    `releve` : chemin du relevé. Le fait `disque` porte `nom` ; porte_le_titre se déduit du chemin (pourquoi)."""
    out = {}
    L = C.lire_json(liens_etat) if liens_etat else None
    if isinstance(L, dict) and C.frais(L.get("maj"), maintenant, 48 * 3600):
        for v in (L.get("titres") or {}).values():
            if isinstance(v, dict) and v.get("tmdb") == tmdb and v.get("etat"):
                out["lien"] = v["etat"]
                break
    R = C.lire_json(releve) if releve else None
    D = R.get("disques") if isinstance(R, dict) else None
    if isinstance(D, dict):
        for nom, e in D.items():
            if isinstance(e, dict) and e.get("etat") == "incident" and C.frais(e.get("vu"), maintenant, 3600):
                out["disque"] = {"etat": "incident", "raisons": e.get("raisons") or [], "depuis": e.get("depuis"), "porte_le_titre": None, "nom": nom}
                break
    return out
