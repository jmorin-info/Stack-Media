#!/usr/bin/env python3
"""bazarr-profil-audio.py : profil de sous-titres Bazarr selon la langue AUDIO (préférence jmorin, 13/12/2026).

Règle :
  - audio contenant une autre langue que le français (VO anglaise, MULTI VF+VO, VO japonaise...) ou inconnue
      -> profil 2 « Francais + forces FR + anglais » (FR, FR forcés, EN : Kodi retombe sur EN si pas de FR) ;
  - seule(s) piste(s) audio françaises
      -> profil 3 « VF seule : forces FR uniquement (auto) » (aucun sous-titre complet, seulement FR forcés).
Production française (23/12/2026, chantier bazarr-etiquettes-20261223 : « forcé seulement s'il a un sens ») : un film OU une série de
langue originale française dont l'audio connu n'est que français (pistes réelles, écoute, ou langue audio de Bazarr) passe en profil 5
« Rien à chercher » : un « FR forcé » n'existe pas pour une œuvre déjà en français, il restait « manquant » et cherché à chaque passage.
Une VF d'une œuvre étrangère reste en profil 3 (forcés FR : passages en langue étrangère). La règle du 22/12 ci-dessous (profil 3)
est ainsi remplacée par le profil 5 ; retour : remettre P_VF dans cible() (ligne « production française »).
Correction du 22/12/2026 (décision de jmorin) : un FILM dont la langue originale (Radarr, originalLanguage) est le français et dont
les pistes réelles connues sont uniquement françaises est en profil 3, même si le champ audio_language de Bazarr est vide ou inconnu
(le film est déjà dans sa langue : chercher des ST FR et EN complets est inutile). Retour : --retour (journal) ou profil 2 à la main.
Source des langues (18/12/2026) : le champ audio_language de Bazarr vient du NOM de la version (MULTi/VFF -> French),
pas des pistes réelles. Les pistes réelles sont lues dans Radarr (movieFile.mediaInfo.audioLanguages) et Sonarr
(episodefile.mediaInfo.audioLanguages, tous épisodes de la série) : une piste réelle dans une autre langue que le
français (eng, jpn...) impose le profil 2. Une piste « und » (non étiquetée, cas des .avi) ne prouve rien : elle est
ignorée et la règle retombe sur audio_language de Bazarr. Les pistes réelles ne font donc jamais passer un titre en
profil 3 à elles seules. Radarr ou Sonarr injoignable : le type concerné est sauté (aucun changement), sans échec.
Seuls les titres en profil 2 ou 3 sont gérés : un profil posé à la main (1, aucun, autre) n'est jamais modifié.
Changer de profil ne lance AUCUNE recherche : Bazarr recalcule seulement la liste des manquants ;
la recherche suit son planning normal (toutes les 6 h).

Animés japonais (suites du 23/12/2026, chantier langues-suite-20261223 ; animé = genre Animation ou Anime et langue originale japonaise,
séries Sonarr comme films Radarr) : le « FR forcé » n'existe pas pour un animé, et une VF d'animé ne demande aucun sous-titre :
  - profil 4 « Animé VO : FR, secours EN (sans forcés) » (seuil : FR complet) pour un animé dont l'audio n'est pas que français ;
  - profil 5 « Rien à chercher : ST FR incrustés ou animé en VF » (aucune langue voulue) pour un animé en VF seule (pistes réelles,
    langue audio de Bazarr, ou écoute de l'audit du 22/12 : liste ANIMES_VF, tant qu'aucune piste japonaise n'apparaît) et, sans
    condition, pour les séries à sous-titres FR incrustés dans l'image vues par l'audit (liste ST_INCRUSTES : Bazarr ne peut pas les voir).
Le profil 2 garde le FR forcé, mais seulement quand l'audio connu de Bazarr contient du français (MULTi : passages étrangers d'une VF) ;
ce réglage est dans le profil (Bazarr), pas dans ce script. Les profils 2, 3, 4 et 5 sont gérés ; 1 et « aucun » jamais.

Langue ENTENDUE (chantier bazarr-etiquettes-20261223, 23/12/2026) : beaucoup de pistes sont sans étiquette (.avi) ou mal étiquetées
(VF marquée « eng ») ; l'étape d'écoute (scripts/ecoute-langues.py, minuterie media-ecoute-langues) range la langue réellement
entendue dans un fichier d'état (scripts/langues_entendues.py). Règle de prudence : la langue entendue remplace les étiquettes d'un
fichier seulement si TOUTES ses pistes ont été écoutées avec une confiance HAUTE et que le fichier n'a pas changé (même taille) ;
sinon rien ne change (étiquettes, puis langue audio de Bazarr, comme avant). Un titre passe alors en « VF » (profil 3 ; animé : 5)
sur la foi de l'écoute seulement si tous ses fichiers à pistes inconnues ont été écoutés, qu'au moins un (série : trois, ou tous s'il
y en a moins) l'a été et que rien d'autre que du français n'est entendu ni étiqueté ; une langue étrangère entendue impose la VO.

SÉRIES en VF (chantier bazarr-force-series-20261223, 23/12/2026, décision de jmorin) : le « français forcé » n'est plus réclamé pour une
SÉRIE en VF (il n'existe presque jamais pour une série : 1 047 épisodes le cherchaient en vain à chaque passage) ; il reste voulu
pour les FILMS en VF. Une série non animée dont l'audio est :
  - en VF seule (ce qui donnait le profil 3) -> profil 7 « Série en VF : rien à chercher (sans forcés) » ;
  - en VF + VO (piste française connue, ou langue audio de Bazarr contenant le français, avec une autre langue ; aussi les séries
    à saisons VF et VO mêlées : House, Teen Wolf) -> profil 6
    « Série VF + VO : FR + EN (sans forcés) » (FR complet et EN comme le profil 2, sans le forcé) ;
  - en VO sans français connu -> profil 2 comme avant (le forcé du profil 2 n'y est de toute façon voulu que si l'audio de Bazarr
    contient du français). Animés, ST incrustés et productions françaises : inchangés (profils 4 / 5).
Un forcé déjà présent (intégré ou externe) reste utilisé : changer de profil ne supprime aucun sous-titre.
Retour : remettre P_SERIE_* par P_VF / P_VO dans cible() (lignes « serie »), ou le retour du chantier
(scripts/qualite/bazarr-force-series-20261223/retour.sh).

Option --inclure-sans-profil (réparation ponctuelle du 13/12/2026) : traite aussi les titres SANS profil.
Modes : --simuler (défaut sûr, n'écrit rien) | --appliquer | --retour (remet en profil 2 tout ce que ce
script a passé en profil 3, d'après son journal). Clé API lue dans secrets/apps.env, jamais affichée.
Journal : /srv/media-stack/sauvegardes/bazarr-profil-audio/journal.tsv
Bazarr injoignable à la lecture des listes (redémarrage ou recréation du conteneur, 19/12 11:52 et 22/12 10:28 ; echecs-unites-20261222) :
un nouvel essai 30 s plus tard, puis passage reporté SANS échec (code 0) ; l'échec (code 1, alerte OnFailure) n'est rendu qu'au
3e passage consécutif sans Bazarr (≈ 1 h avec la minuterie de 30 min). Compteur : sauvegardes/bazarr-profil-audio/injoignable.compte
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import langues_entendues as LE  # noqa: E402

PILE = "/srv/media-stack"
URL = "http://10.0.0.10:6767"
RADARR = "http://127.0.0.1:7878/api/v3"
SONARR = "http://127.0.0.1:8989/api/v3"
FR = {"fre", "fra", "fr", "french"}
NEUTRES = {"", "und", "unknown"}
P_VO, P_VF, P_ANIME, P_RIEN = 2, 3, 4, 5
P_SERIE_MULTI, P_SERIE_VF = 6, 7   # séries en VF + VO / en VF seule : sans « FR forcé » (chantier bazarr-force-series-20261223)
GERES = {P_VO, P_VF, P_ANIME, P_RIEN, P_SERIE_MULTI, P_SERIE_VF}
# Séries Sonarr (id) : sous-titres FR incrustés dans l'image (audit du 22/12, vérifié à l'image) -> profil 5 sans condition.
ST_INCRUSTES = {76: "Dragon Ball Super (S05 VOSTFR incrustés ; S01-S04 en VF)", 97: "The Seven Deadly Sins (S03 VOSTFR incrustés)",
                21: "Prison School (S01 VOSTFR incrustés)", 85: "Super Dragon Ball Heroes (VOSTFR incrustés)"}
# Séries Sonarr (id) : animés en VF seule à l'écoute (audit du 22/12 ; pistes non étiquetées) -> profil 5 tant qu'aucune piste réelle
# non française n'apparaît (un remplacement par une VF + VO les fera passer d'eux-mêmes en profil 4).
ANIMES_VF = {96: "Naruto", 75: "Dragon Ball Z", 32: "Pokémon", 30: "Captain Tsubasa", 87: "The Adventures of Tom Sawyer"}
JOURNAL_DIR = f"{PILE}/sauvegardes/bazarr-profil-audio"
JOURNAL = f"{JOURNAL_DIR}/journal.tsv"
MAX_CHANGEMENTS = 500  # garde-fou par passage


def cle(nom="BAZARR_API_KEY"):
    with open(f"{PILE}/secrets/apps.env", encoding="utf-8") as f:
        for ligne in f:
            if ligne.startswith(nom + "="):
                return ligne.split("=", 1)[1].strip()
    sys.exit(f"ERREUR : {nom} absent de secrets/apps.env")


def arr(base, k, chemin):
    req = urllib.request.Request(base + chemin, headers={"X-Api-Key": k})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def pistes(audio_languages):
    """« eng/eng/fre » -> {"eng", "fr"} ; les pistes non étiquetées (und) sont ignorées."""
    s = set()
    for x in (audio_languages or "").split("/"):
        x = x.strip().lower()
        if x in NEUTRES:
            continue
        s.add("fr" if x in FR else x)
    return s


def effectives(audio_languages, entendues):
    """Langues d'un fichier : celles entendues (confiance haute sur toutes les pistes) si connues, sinon les étiquettes (pistes())."""
    if entendues is None:
        return pistes(audio_languages)
    return {"fr" if x == "fre" else x for x in entendues}


def inconnu(audio_languages):
    """Vrai si une piste du fichier est sans étiquette (ou s'il n'y a aucune étiquette)."""
    toks = [x.strip().lower() for x in (audio_languages or "").split("/")]
    return not audio_languages or any(x in NEUTRES for x in toks)


def bilan_fichiers(fichiers, etat):
    """fichiers : [(chemin, taille, audioLanguages)] -> (langues réelles, vf_entendue).
    vf_entendue : seul le français est entendu ou étiqueté, assez de fichiers écoutés (3, ou tous s'il y en a moins), et aucun
    fichier à piste inconnue n'est resté sans écoute de confiance haute (règle de prudence du 23/12)."""
    reelles, ecoutes, inconnus_restants = set(), 0, 0
    for chemin, taille, langues in fichiers:
        ent = LE.langues_fichier(etat, chemin, taille) if etat else None
        if ent is not None:
            ecoutes += 1
        elif inconnu(langues):
            inconnus_restants += 1
        reelles |= effectives(langues, ent)
    vf = bool(fichiers) and reelles == {"fr"} and inconnus_restants == 0 and ecoutes >= min(3, len(fichiers))
    return reelles, vf


def est_anime_ja(t):
    """Animé japonais (même règle que scripts/qualite/ameliorer.py) : genre Animation ou Anime et langue originale japonaise."""
    g = {x.lower() for x in t.get("genres") or []}
    return bool(g & {"animation", "anime"}) and ((t.get("originalLanguage") or {}).get("name") or "").lower() == "japanese"


def pistes_films(etat=None):
    """(radarrId -> (pistes réelles connues, vf_entendue), films de langue originale française, animés japonais) ;
    None si Radarr est injoignable. Les pistes réelles tiennent compte de la langue entendue (bilan_fichiers)."""
    try:
        films = arr(RADARR, cle("RADARR_API_KEY"), "/movie")
    except (OSError, ValueError) as e:
        print(f"Radarr injoignable ({type(e).__name__}) : films sautés")
        return None
    out = {}
    for m in films:
        f = m.get("movieFile") or {}
        langues = (f.get("mediaInfo") or {}).get("audioLanguages")
        out[m["id"]] = bilan_fichiers([(f.get("path"), f.get("size"), langues)], etat) if f.get("path") else (pistes(langues), False)
    return out, \
           {m["id"] for m in films if ((m.get("originalLanguage") or {}).get("name") or "").lower() == "french"}, \
           {m["id"] for m in films if est_anime_ja(m)}


def animes_series(k):
    """(ids Sonarr des séries animées japonaises, ids des séries de langue originale française) ; None si Sonarr ne répond pas
    (règles animé et production française alors non appliquées : rien ne change)."""
    try:
        series = arr(SONARR, k, "/series")
        return {s["id"] for s in series if est_anime_ja(s)}, \
               {s["id"] for s in series if ((s.get("originalLanguage") or {}).get("name") or "").lower() == "french"}
    except (OSError, ValueError, TypeError):
        return None


def pistes_serie(k, sid, etat=None):
    """(pistes réelles de tous les épisodes, vf_entendue) d'une série ; None si Sonarr ne répond pas."""
    try:
        return bilan_fichiers([(e.get("path"), e.get("size"), (e.get("mediaInfo") or {}).get("audioLanguages"))
                               for e in arr(SONARR, k, f"/episodefile?seriesId={int(sid)}")], etat)
    except (OSError, ValueError, TypeError):
        return None


def api(k, chemin, data=None):
    req = urllib.request.Request(URL + chemin, headers={"X-API-KEY": k})
    if data is not None:
        req.data = urllib.parse.urlencode(data, doseq=True).encode()
        req.method = "POST"
    with urllib.request.urlopen(req, timeout=60) as r:
        corps = r.read()
        return json.loads(corps) if corps.strip() else None


COMPTE = f"{JOURNAL_DIR}/injoignable.compte"
SEUIL_INJOIGNABLE = 3   # passages consécutifs sans Bazarr avant de rendre un échec


def lire_bazarr(k, chemin, pause=30):
    """GET d'une liste Bazarr avec un nouvel essai ; None si Bazarr reste injoignable (connexion refusée, délai, 5xx)."""
    for essai in (1, 2):
        try:
            return api(k, chemin)
        except (OSError, ValueError) as e:   # URLError, HTTPError, TimeoutError, ConnectionError sont des OSError
            if isinstance(e, urllib.error.HTTPError) and e.code < 500:
                raise   # 401, 404… : configuration, pas une indisponibilité passagère
            cause = f"{type(e).__name__} {getattr(e, 'code', '') or getattr(e, 'reason', '') or ''}".strip()
            if essai == 1:
                print(f"Bazarr ne répond pas ({cause}) : nouvel essai dans {pause} s", flush=True)
                time.sleep(pause)
    print(f"Bazarr injoignable ({cause})")
    return None


def compte_injoignable(remettre=False):
    """Incrémente (ou remet à zéro) le nombre de passages consécutifs sans Bazarr ; renvoie la nouvelle valeur."""
    try:
        n = int(open(COMPTE).read().strip() or 0)
    except (OSError, ValueError):
        n = 0
    n = 0 if remettre else n + 1
    try:
        if remettre and not os.path.exists(COMPTE):
            return 0
        os.makedirs(JOURNAL_DIR, mode=0o700, exist_ok=True)
        with open(COMPTE, "w") as f:
            f.write(f"{n}\n")
    except OSError:
        pass
    return n


def langs_fr(audio):
    return {a.get("code2") for a in (audio or []) if a.get("code2")} == {"fr"}


def cible(audio, reelles=None, original_fr=False, anime=False, incruste=False, anime_vf=False, vf_entendue=False, serie=False):
    """Profil voulu. serie=True : une série en VF (seule ou + VO) ne réclame plus le « FR forcé » (profils 7 / 6, 23/12/2026)."""
    if incruste:
        return P_RIEN  # sous-titres FR incrustés dans l'image : rien à chercher (liste ST_INCRUSTES)
    if anime:
        langs = {a.get("code2") for a in (audio or []) if a.get("code2")}
        if reelles and reelles - {"fr"}:
            return P_ANIME  # piste réelle japonaise (ou autre) : FR complet voulu, secours EN, pas de forcés
        if anime_vf or vf_entendue or reelles == {"fr"} or langs == {"fr"}:
            return P_RIEN  # animé en VF seule : aucun sous-titre à chercher
        return P_ANIME
    langs = {a.get("code2") for a in (audio or []) if a.get("code2")}
    if reelles and reelles - {"fr"}:
        if serie and ("fr" in reelles or "fr" in langs):
            # série VF + VO (piste française réelle, ou épisodes français selon Bazarr à côté de pistes VO : saisons VF et VO
            # mêlées, Teen Wolf) : FR complet + EN, sans forcé (23/12/2026, avant : profil 2)
            return P_SERIE_MULTI
        return P_VO  # une vraie piste non française (eng, jpn...) : VO
    if original_fr and (reelles == {"fr"} or vf_entendue or langs_fr(audio)):
        return P_RIEN  # production française en français : ni ST complet ni « FR forcés » (sans objet) ; 23/12/2026, avant : profil 3
    if vf_entendue:
        # VF entendue à l'écoute (confiance haute, tous les fichiers à pistes inconnues écoutés ; 23/12/2026)
        return P_SERIE_VF if serie else P_VF
    if langs == {"fr"}:
        return P_SERIE_VF if serie else P_VF  # série en VF seule : rien à chercher (23/12/2026, avant : profil 3 « forcés seulement »)
    if serie and ("fr" in langs or reelles == {"fr"}):
        return P_SERIE_MULTI  # série MULTi selon Bazarr (ou piste FR connue, autres pistes sans étiquette) : sans forcé
    return P_VO


def journaliser(lignes):
    os.makedirs(JOURNAL_DIR, mode=0o700, exist_ok=True)
    with open(JOURNAL, "a", encoding="utf-8") as f:
        for l in lignes:
            f.write("\t".join(str(x) for x in l) + "\n")
    os.chmod(JOURNAL, 0o600)


def main():
    modes = {"--simuler", "--appliquer", "--retour"}
    args = sys.argv[1:]
    sans_profil = "--inclure-sans-profil" in args
    args = [a for a in args if a != "--inclure-sans-profil"]
    if len(args) != 1 or args[0] not in modes:
        sys.exit("usage : bazarr-profil-audio.py --simuler | --appliquer | --retour [--inclure-sans-profil]")
    mode = args[0]
    k = cle()
    types = (("film", "/api/movies", "radarrId", "radarrid"),
             ("serie", "/api/series", "sonarrSeriesId", "seriesid"))
    horo = time.strftime("%Y-%m-%d %H:%M:%S")

    if mode == "--retour":
        if not os.path.exists(JOURNAL):
            print("journal absent : rien à remettre")
            return
        vus = {}
        with open(JOURNAL, encoding="utf-8") as f:
            for l in f:
                c = l.rstrip("\n").split("\t")
                if len(c) >= 5:
                    vus[(c[1], c[2])] = (c[3], c[4])  # (avant, posé) : dernier changement fait par ce script
        for (t, i), (avant, pose) in vus.items():
            if pose == str(P_VO) and avant in ("None", str(P_VO)):
                continue  # rien à défaire de significatif
            remettre = str(P_VO) if pose == str(P_VF) else avant
            _, chemin, _, champ = next(x for x in types if x[0] == t)
            api(k, chemin, {champ: [int(i)], "profileid": [remettre if remettre != "None" else ""]})
            journaliser([(horo, t, i, pose, remettre, "retour")])
            print(f"retour : {t} {i} -> profil {remettre}")
        return

    total, changes = 0, []
    etat = LE.charger()
    r = pistes_films(etat)
    films_pistes, films_fr, films_anime = r if r else (None, set(), set())
    sk = None
    series_anime = series_fr = None
    for t, chemin, idc, champ in types:
        if t == "film" and films_pistes is None:
            continue
        liste = lire_bazarr(k, chemin)
        if liste is None:
            if mode == "--simuler":
                print("[simulation] Bazarr injoignable : rien lu, compteur inchangé")
                return
            n = compte_injoignable()
            if n >= SEUIL_INJOIGNABLE:
                sys.exit(f"ERREUR : Bazarr injoignable depuis {n} passages consécutifs (conteneur media-bazarr à vérifier)")
            print(f"passage reporté sans changement ({n}/{SEUIL_INJOIGNABLE - 1} toléré(s) ; alerte au {SEUIL_INJOIGNABLE}e)")
            return
        for it in (liste or {}).get("data", []):
            total += 1
            actuel = it.get("profileId")
            if actuel not in GERES and not (sans_profil and actuel is None):
                continue
            i = it.get(idc)
            if t == "film":
                reelles, vf_ent = films_pistes.get(i, (set(), False))
                anime, incruste, anime_vf = i in films_anime, False, False
            else:
                sk = sk or cle("SONARR_API_KEY")
                r_s = pistes_serie(sk, i, etat)
                if r_s is None:
                    print(f"  Sonarr sans réponse pour la série {i} : sautée")
                    continue
                reelles, vf_ent = r_s
                if series_anime is None:
                    r_a = animes_series(sk)
                    series_anime, series_fr = r_a if r_a else (None, None)
                    if series_anime is None:
                        print("  Sonarr sans réponse (liste des séries) : séries sautées")
                        break
                anime, incruste, anime_vf = i in series_anime, i in ST_INCRUSTES, i in ANIMES_VF
            ofr = i in films_fr if t == "film" else i in series_fr
            voulu = cible(it.get("audio_language"), reelles, ofr, anime, incruste, anime_vf, vf_ent, serie=(t == "serie"))
            if voulu != actuel:
                langs = ",".join(a.get("code2") or "?" for a in it.get("audio_language") or []) or "inconnue"
                langs += " pistes=" + (",".join(sorted(reelles)) or "?") + (" (VF entendue)" if vf_ent else "")
                changes.append((t, it[idc], it.get("title", "?"), actuel, voulu, langs, chemin, champ))

    if mode != "--simuler":
        compte_injoignable(remettre=True)
    print(f"{total} titres lus ; {len(changes)} changement(s) de profil à faire")
    for t, i, titre, a, v, langs, *_ in changes[:50]:
        print(f"  {t} {i} « {titre} » audio={langs} : profil {a} -> {v}")
    if len(changes) > 50:
        print(f"  ... et {len(changes) - 50} autres")
    if mode == "--simuler":
        print("[simulation] rien n'a été modifié")
        return
    for t, i, titre, a, v, langs, chemin, champ in changes[:MAX_CHANGEMENTS]:
        api(k, chemin, {champ: [i], "profileid": [str(v)]})
        journaliser([(horo, t, i, a, v, "appliquer")])
    print(f"{min(len(changes), MAX_CHANGEMENTS)} changement(s) appliqué(s)")


if __name__ == "__main__":
    main()
