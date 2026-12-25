"""pwa-suite-20261224 (lot D) : « Tu perds : … » en une ligne lisible, avant tout « Prendre » et pour « Revenir à ma version d'avant ».
Cas réels : des remux ont fait perdre l'édition IMAX ou la VF, sans que ce soit
dit clairement au moment du choix. Sources, par ordre de confiance :
  1. le champ « perd » de la station (phrase mesurée : image, son, édition) ;
  2. la comparaison des pistes fournie par la station (« pistes » : {"perdues": [...]} ou côtés « pistes » / « langues ») ;
  3. les pistes MESURÉES du fichier possédé (/data/pistes-audio.json, son_lib) face aux langues annoncées de l'autre version ;
  4. l'édition des deux côtés (IMAX, version longue…).
Ce qui n'est pas connu est dit (« manque ») : jamais une ligne vide qui laisserait croire qu'on ne perd rien."""
import re
import sys

LANGUE = {"fre": "française", "eng": "anglaise", "jpn": "japonaise", "ger": "allemande", "spa": "espagnole", "ita": "italienne",
          "kor": "coréenne", "chi": "chinoise", "rus": "russe", "por": "portugaise"}
CODES = {"fr": "fre", "fra": "fre", "fre": "fre", "french": "fre", "vf": "fre", "vff": "fre", "vfq": "fre", "en": "eng", "eng": "eng",
         "english": "eng", "ja": "jpn", "jpn": "jpn", "de": "ger", "ger": "ger", "deu": "ger", "es": "spa", "spa": "spa", "it": "ita", "ita": "ita"}


def code(l):
    l = str(l or "").strip().lower()
    return CODES.get(l, l if len(l) == 3 else "")


def _haut_niveau(texte, seps):
    """Découpe sur les séparateurs hors parenthèses."""
    out, prof, cur, i = [], 0, "", 0
    while i < len(texte):
        c = texte[i]
        prof += (c == "(") - (c == ")")
        sep = next((s for s in seps if prof == 0 and texte.startswith(s, i)), None)
        if sep:
            out.append(cur)
            cur, i = "", i + len(sep)
            continue
        cur += c
        i += 1
    return [x.strip(" .") for x in out + [cur] if x.strip(" .")]


def depuis_perd(perd):
    """-> (éléments courts, connu). « Rien de mesuré en moins. » -> ([], True) ; champ absent -> ([], False)."""
    p = str(perd or "").strip()
    if not p:
        return [], False
    if re.match(r"(?i)rien\b", p):
        return [], True
    p = re.sub(r"(?i)^tu perds\s*:?\s*", "", p)
    out = []
    for x in _haut_niveau(p, (" et ", " ; ")):
        if re.match(r"(?i)le son\b", x):
            out.append(x)                                     # garder « (TrueHD devient AC-3, mesuré) » : c'est le fait utile
        else:
            court = re.sub(r"\s*\([^)]*\)", "", x).strip()
            out.append(court or x)
    return out, True


def _ed(e):
    e = str(e or "").strip()
    e = re.sub(r"\s*\((?:mesur|annonc)[^)]*\)", "", e)
    return e if e and not re.match(r"(?i)^(cinéma|cinema|standard|remux|aucune)$", e) else ""


def edition_perdue(ed_avant, ed_apres):
    a, b = _ed(ed_avant), _ed(ed_apres)
    if not a:
        return None
    mot = a.split()[0].lower()
    return None if mot in b.lower() else "l'édition %s" % a


def _langs(x):
    """Ensemble de codes de langue depuis une liste (codes, ou pistes [index, langue, codec, canaux], ou dicts {langue})."""
    if not isinstance(x, (list, tuple, set)):
        return None
    out = set()
    for p in x:
        if isinstance(p, (list, tuple)) and len(p) > 1:
            out.add(code(p[1]))
        elif isinstance(p, dict):
            out.add(code(p.get("langue")))
        else:
            out.add(code(p))
    out.discard("")
    out.discard("und")
    return out


def pistes_perdues(avant, apres):
    """avant, apres : ensembles de codes (None = inconnu). -> (éléments, connu)."""
    if avant is None or apres is None or not avant:
        return [], False
    out = []
    if "fre" in avant and "fre" not in apres:
        out.append("la piste française")
    autres = sorted(avant - apres - {"fre"})
    if autres:
        noms = [LANGUE.get(a, a) for a in autres]
        out.append("des pistes d'autres langues (%s)" % ", ".join(noms))
    return out, True


def langues_mesurees(tmdb):
    """Langues des pistes MESURÉES du fichier possédé (pistes-audio.json via son_lib) ; None si inconnu."""
    sl = sys.modules.get("son_lib")
    try:
        v = sl._index().get(int(tmdb)) if sl else None
    except (TypeError, ValueError, AttributeError):
        v = None
    return _langs((v or {}).get("pistes")) if v else None


def ligne(elements, manque):
    """Phrase d'une ligne. elements : ce qui est perdu ; manque : ce que la station n'a pas comparé."""
    vus, el = set(), []
    for e in elements:
        k = e.lower()
        if k not in vus:
            vus.add(k)
            el.append(e)
    if el:
        t = "Tu perds : " + ", ".join(el) + "."
    elif manque:
        t = "Ce que tu perdrais n'est pas entièrement connu."
    else:
        t = "Tu ne perds rien de ce que la station a mesuré (image, son, édition, langues)."
    if manque:
        t += " Pas encore comparé par la station : " + ", ".join(manque) + "."
    return t


def carte(possede, candidate, perd, tmdb=None, pistes=None, liste=None):
    """Carte « À choisir » (station) -> {"elements", "ligne", "manque", "complet"}."""
    possede, candidate = possede or {}, candidate or {}
    el, connu_perd = depuis_perd(perd)
    manque = [] if connu_perd else ["image, son et édition"]
    e = edition_perdue(possede.get("edition"), candidate.get("edition"))
    if e and not any("édition" in x for x in el):
        el.append(e)
    # pistes : comparaison de la station d'abord, sinon mesure du fichier possédé face à l'autre version
    connu_p = False
    if isinstance(liste, list) and connu_perd:
        pp, connu_p = [], True        # station d1c9cac : « perd » complet (édition, VF, langues, ST FR, DV, son VO) et liste « pertes » mesurée
    elif isinstance(pistes, dict) and isinstance(pistes.get("perdues"), list):
        pp, connu_p = pistes_perdues(_langs(pistes["perdues"]) or set(), set())
        if not pistes["perdues"]:
            pp, connu_p = [], True
    else:
        av = _langs(possede.get("pistes")) or _langs(possede.get("langues")) or (langues_mesurees(tmdb) if tmdb else None)
        ap = _langs(candidate.get("pistes")) or _langs(candidate.get("langues"))
        pp, connu_p = pistes_perdues(av, ap)
    el += pp
    if not connu_p:
        manque.append("les langues")
    return {"elements": el, "ligne": ligne(el, manque), "manque": manque, "complet": not manque}


def versions(actuelle, candidate, tmdb=None):
    """Feuille « Choisir la version » : fichier actuel (enrichi) face à une version trouvée (noms analysés). Langues de l'actuel : mesurées
    si possible, sinon annoncées par le nom ; langues de la candidate : annoncées par son nom."""
    actuelle, candidate = actuelle or {}, candidate or {}
    el, manque = [], []
    e = edition_perdue(actuelle.get("edition"), candidate.get("edition"))
    if e:
        el.append(e)
    a_r, c_r = actuelle.get("audio_rang"), candidate.get("audio_rang")
    if isinstance(a_r, (int, float)) and isinstance(c_r, (int, float)) and c_r < a_r:
        el.append("le meilleur son de ta version")
    av = langues_mesurees(tmdb) if tmdb else None
    if av is None:
        brut = [str(x).lower() for x in actuelle.get("langues_audio") or []]
        av = ({code(x) for x in brut} - {""}) or None    # « VF + VO » : la française est connue, la VO n'est pas nommée
        av_vo = "vo" in brut
    else:
        av_vo = False
    brut = [str(x).lower() for x in candidate.get("langues_audio") or []]
    ap = {code(x) for x in brut} - {""}
    vo = "vo" in brut or not brut                            # « VO » seule : la langue d'origine n'est pas nommée dans le nom
    if not av or not brut:
        manque.append("les langues")                         # une des deux versions sans langues connues : rien n'est affirmé
    else:
        if "fre" in av and "fre" not in ap and (candidate.get("vf") is False or not vo):
            el.append("la piste française")
        if vo or av_vo:
            if (av - {"fre"}) or av_vo:
                manque.append("les autres langues")
        else:
            autres = sorted(av - ap - {"fre"})
            if autres:
                el.append("des pistes d'autres langues (%s)" % ", ".join(LANGUE.get(a, a) for a in autres))
    return {"elements": el, "ligne": ligne(el, manque), "manque": manque, "complet": not manque}
