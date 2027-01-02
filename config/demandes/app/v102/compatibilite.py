# -*- coding: utf-8 -*-
"""compatibilite : ce que la box sait lire, sous-titres compris, puis « meilleure version lisible parmi celles possédées » (lot versions-possedees, v1.0.2).

Enveloppe versions_lib.compat_box (réutilisé tel quel) et ajoute les sous-titres mesurés (PGS, ASS, SRT, absence de français pour une VO).
PGS contre SRT : question OUVERTE chez le propriétaire, jamais tranchée ici : ces lignes sont de l'information et ne changent jamais le niveau
« lisible ou non » ; seule l'absence de français sur une VO passe le niveau à « attention ». Aucune lecture de disque ni de réseau, stdlib seule.
Fiches : mêmes champs que comparer.py, plus facultatifs : codec, bits, rejet, tier, audio_rang, score, langue_niveau, vo (True si version originale).
choisir(fiches, choix_manuel) -> {id, raison, manuel, ouvert, alternatives[ids], classement[{id, niveau, ecartee}]}"""
import os
import sys

import comparer as C

APP = os.path.join(C.RACINE, "config", "demandes", "app")
NIVEAUX = ["ok", "info", "attention", "non"]
COURT = {0: "Lu parfaitement par la box", 1: "Lu par la box (détail ci-dessous)", 2: "Lecture délicate sur la box", 3: "Pas lisible par la box"}
NOTES_ST = {"PGS": "Sous-titres en image (PGS) : affichés tels quels, leur apparence n'est pas modifiable",
            "VobSub": "Sous-titres en image (VobSub, format DVD) : affichés tels quels, leur apparence n'est pas modifiable",
            "ASS": "Sous-titres stylés (ASS) : le rendu des styles et des polices dépend du lecteur",
            "SSA": "Sous-titres stylés (SSA) : le rendu des styles et des polices dépend du lecteur",
            "SRT": "Sous-titres en texte simple (SRT) : apparence réglée par la box"}


def versions_lib():
    if APP not in sys.path:
        sys.path.append(APP)
    import versions_lib as v
    return v


def _audio_compat(f):
    """Piste la mieux classée, dans le vocabulaire de compat_box (DTS:X, FLAC, PCM, Opus...) ; None si non lu."""
    p = C.meilleure_piste(f)
    if not p:
        return str(f["audio"]) if isinstance(f.get("audio"), str) else None
    t = str(p["format"])
    for k, v in (("dts:x", "DTS:X"), ("dts-x", "DTS:X"), ("flac", "FLAC"), ("pcm", "PCM"), ("opus", "Opus"), ("vorbis", "Vorbis")):
        if k in t.lower():
            return v
    return t


def _entree(f):
    """Fiche -> dict de compat_box. Une valeur non mesurée reste absente : aucun avertissement inventé, aucun « tout va bien » déduit."""
    dv, hdr = f.get("dv"), str(f.get("hdr") or "")
    a = {"rejet": bool(f.get("rejet")), "codec": f.get("codec"), "bits": f.get("bits"), "debit": C.nombre(f.get("debit")), "audio": _audio_compat(f),
         "dv": None if dv in (None, "aucun") else dv, "hdr10": hdr.startswith("HDR10"), "hdr10p": hdr == "HDR10+"}
    return a


def notes_sous_titres(f):
    """-> (niveau 0-2, notes). Non lu (st None) : aucune note, niveau 0 (l'appelant le dit dans « non mesuré »)."""
    if not isinstance(f.get("st"), list):
        return 0, []
    notes, niv = [], 0
    formats = []
    for s in f["st"]:
        if isinstance(s, dict):
            k = C.nom_st(s.get("format"))
            if k in NOTES_ST and k not in formats and C.code(s.get("langue")) == "fre":
                formats.append(k)
    notes += [NOTES_ST[k] + " (français)" for k in formats]
    if len(formats) > 1:
        notes.append("Formats de sous-titres français différents dans le même fichier : le choix entre image (PGS) et texte (SRT) reste ouvert, à toi de le dire")
    langues = C.langues_audio(f)
    r = C.st_fr(f)
    vo = f.get("vo") is True or (langues is not None and bool(langues) and "fre" not in langues)
    if r is not None and not r[0] and not r[1] and vo:
        notes.append("Version originale sans sous-titres français : rien à lire si tu ne comprends pas la langue")
        niv = 2
    elif r is not None and not r[0] and r[1] and vo:
        notes.append("Version originale : seulement des sous-titres français forcés (passages étrangers), pas de complets")
        niv = 1
    return niv, notes


def mesure(f):
    """Vrai si AU MOINS une caractéristique lue par compat_box ou les sous-titres est mesurée."""
    a = _entree(f)
    return any(a[k] not in (None, False) for k in ("codec", "bits", "debit", "audio", "dv", "hdr10", "hdr10p", "rejet")) or f.get("dv") == "aucun" \
        or bool(C.nombre(f.get("hauteur"))) or isinstance(f.get("st"), list)


def compat(f):
    """compat_box + sous-titres -> {niveau, notes, court, sous_titres{formats, fr, non_mesure}}.
    Aucune mesure du tout : niveau « non_mesure » (jamais « Lu parfaitement »). Valeurs NaN/infinies écartées ici, avec ou sans correctif de versions_lib."""
    if not mesure(f):
        return {"niveau": "non_mesure", "notes": [], "court": "Non mesuré : rien n'a été lu dans ce fichier",
                "sous_titres": {"formats": None, "fr": None, "non_mesure": True}}
    c = versions_lib().compat_box(_entree(f))
    niv = NIVEAUX.index(c["niveau"])
    n, notes = notes_sous_titres(f)
    niv = max(niv, n)
    a = _entree(f)
    if niv == 0 and not ((a["codec"] or a["debit"]) and a["audio"]):
        return {"niveau": "partiel", "notes": c["notes"] + notes + ["Partiellement mesuré : codec ou débit, ou son, non lu dans ce fichier"],
                "court": "Partiellement mesuré : ne pas en conclure que la box le lit parfaitement",
                "sous_titres": {"formats": None, "fr": None, "non_mesure": not isinstance(f.get("st"), list)}}
    return {"niveau": NIVEAUX[niv], "notes": c["notes"] + notes, "court": COURT[niv],
            "sous_titres": {"formats": sorted({C.nom_st(s.get("format")) for s in f["st"] if isinstance(s, dict)}) if isinstance(f.get("st"), list) else None,
                            "fr": None if C.st_fr(f) is None else bool(C.st_fr(f)[0] or C.st_fr(f)[1]), "non_mesure": not isinstance(f.get("st"), list)}}


def tier(f):
    """Tier donné, sinon calculé par qualite_lib.tier_fichier dès que la définition et la source (nom Radarr « Remux-2160p » : fiche["qualite"]) sont
    connues ; en 2160p, aussi le Dolby Vision et le HDR. Sinon None (non mesuré : jamais un faux 0 présenté comme une mesure)."""
    t = C.nombre(f.get("tier"))
    if t:
        return t
    h, q, lib = C.nombre(f.get("hauteur")), f.get("qualite"), C.qualite_lib()
    dv, hdr = f.get("dv"), f.get("hdr")
    if not (h and q and lib) or (h >= 2000 and (dv is None or (dv == "aucun" and not hdr))):
        return None
    try:
        return lib.tier_fichier(int(h), q, dv if dv is not None else "aucun", "HDR10" if hdr == "HDR10+" else (hdr or "SDR"))
    except Exception:
        return None


def rang_edition(f):
    """Préférence du propriétaire : IMAX puis version longue, à image égale. 2 IMAX+longue, 1 IMAX ou longue, 0 cinéma ou non lue, -1 autre montage."""
    fine = C.edition_fine(f)
    if C.edition_incertaine(f):
        return 0                                # le mot d'édition peut être dans le titre : pas de préférence sur une lecture incertaine
    base = str(fine or "cinema").split(":")[0]
    return {"imax+longue": 2, "imax": 1, "longue": 1, "cinema": 0}.get(base, -1)


def _ligne(f):
    p = C.meilleure_piste(f)
    rang = C.nombre(f.get("audio_rang")) or (C.rang_piste(p) if p else 0)
    return {"id": f["id"], "cache": "local", "langue_niveau": f.get("langue_niveau"), "compat": compat(f), "tier": tier(f) or 0, "audio_rang": rang,
            "score": C.nombre(f.get("score")) or 0, "taille": C.nombre(f.get("taille")) or 0, "_tier_connu": tier(f) is not None,
            "_ed": rang_edition(f), "_base": str(C.edition_fine(f) or "cinema").split(":")[0]}


def choisir(fiches, choix_manuel=None):
    """Meilleure version lisible parmi celles possédées (versions_lib.recommander : langue conforme, compat != non, puis qualité).
    Le choix manuel déjà fait (identifiant) passe TOUJOURS avant, même si la box le lit mal (on le dit)."""
    L = [f for f in (fiches or []) if isinstance(f, dict) and f.get("id")]
    E = C.etiquettes(L)
    V = [_ligne(f) for f in L]
    cl = [{"id": v["id"], "niveau": v["compat"]["niveau"],
           "ecartee": "non mesuré" if v["compat"]["niveau"] == "non_mesure" else "pas lisible par la box" if v["compat"]["niveau"] == "non" else "hors de tes règles de langue" if v["langue_niveau"] == "hors" else ""} for v in V]
    r = {"id": None, "raison": "", "manuel": False, "ouvert": False, "alternatives": [], "classement": cl}
    if not L:
        r["raison"] = "Aucune version possédée."
        return r
    m = next((v for v in V if v["id"] == choix_manuel), None)
    if m:
        r.update(id=m["id"], manuel=True, raison="Ton choix : %s%s." % (E[m["id"]], " (attention : " + m["compat"]["court"].lower() + ")" if m["compat"]["niveau"] in ("attention", "non") else ""))
        return r
    mes = [v for v in V if v["compat"]["niveau"] != "non_mesure"]      # une version jamais mesurée n'est conseillée que faute de mieux
    base = mes or V
    vid = versions_lib().recommander(base)
    if not vid:
        r["raison"] = "Aucune version possédée n'est lisible par la box dans tes règles de langue."
        return r
    # éligibles comme recommander (lisible, langue non « hors », de préférence « conforme »), puis : source et image (tier), ENSUITE l'édition préférée
    el = [v for v in base if v["langue_niveau"] != "hors" and v["compat"]["niveau"] != "non"]
    el = [v for v in el if v["langue_niveau"] == "conforme"] or el
    tmax = max(v["tier"] for v in el)
    top = [v for v in el if v["tier"] == tmax]
    note = ""
    if len(top) > 1 and not all(v["_tier_connu"] for v in top):
        note = " Source ou image non lue pour une partie des versions : édition préférée non appliquée."
    elif len(top) > 1:
        emax = max(v["_ed"] for v in top)
        top2 = [v for v in top if v["_ed"] == emax]
        bases = sorted({v["_base"] for v in top2})
        if emax == 1 and len(bases) > 1:             # IMAX contre version longue, même qualité : ne pas trancher
            alt = [max((v for v in top2 if v["_base"] == b), key=versions_lib().cle_qualite)["id"] for b in bases]
            r.update(ouvert=True, alternatives=alt, raison="IMAX et version longue de même qualité d'image : à toi de choisir (%s)." % " ou ".join(E[i] for i in alt))
            return r
        if emax != min(v["_ed"] for v in top):
            top = top2
            note = " Édition préférée à image égale (%s)." % {"imax": "IMAX", "longue": "version longue", "imax+longue": "IMAX et version longue"}.get(bases[0], "édition préférée")
    vid = versions_lib().recommander(top)
    best = next(v for v in V if v["id"] == vid)
    r["id"] = vid
    r["raison"] = _raison(best, [v for v in V if v["id"] != vid], E) + note
    if not mes:
        r["raison"] = "%s : aucune version n'est mesurée, choix non fiable." % E[vid]
    return r


def _raison(best, autres, E):
    nom = E[best["id"]]
    if not autres:
        return "%s : la seule version possédée." % nom
    lib = versions_lib()
    ok = [v for v in autres if v["compat"]["niveau"] not in ("non", "non_mesure") and v["langue_niveau"] != "hors"]
    ecart = len(autres) - len(ok)
    if not ok:
        return "%s : les autres ne sont pas lisibles par la box ou hors de tes règles de langue." % nom
    suivant = max(ok, key=lib.cle_qualite)
    kb, ks = lib.cle_qualite(best), lib.cle_qualite(suivant)
    if kb[0] != ks[0]:
        p = "meilleure source et meilleure image" if best["_tier_connu"] and suivant["_tier_connu"] else "seule version dont la source et l'image sont lues"
    elif kb[1] != ks[1]:
        p = "meilleur son"
    elif kb[2] != ks[2]:
        p = "meilleur score de la maison"
    elif kb[3] != ks[3]:
        p = "qualité mesurée égale : départagée par la taille"
    else:
        p = "à égalité avec les autres"
    if kb[0] == ks[0] and not (best["_tier_connu"] and suivant["_tier_connu"]):
        p += " (source ou image non lue pour l'une des versions)"
    return "%s : %s%s." % (nom, p, "" if not ecart else " ; %d écartée%s (box ou langue)" % (ecart, "s" if ecart > 1 else ""))
