#!/usr/bin/env python3
"""lumiere_atmos_contrat.py (dv-atmos-station-20261231) : contrat de lecture des sorties de lumiere-atmos.py, pour les routes de la page.

Référence PURE (aucun réseau, aucune écriture), essayée par scripts/tests/lumiere-atmos-test.py. La page peut la recopier
ou l'appeler ; elle n'a pas à lire autre chose que ce que rend ce module. AUCUN chemin venant du navigateur n'est jamais utilisé :
  - le film se désigne par son identifiant <id> de index.json (« r<radarr_id>-f<fichier_id> »), ou par type + tmdb (type « film ») ;
  - l'identifiant est vérifié par motif, puis cherché dans index.json ; les fichiers ouverts sont construits ICI à partir de l'entrée
    trouvée (lumiere/<id>.json, atmos/<id>/NNNN.bin), jamais à partir de la requête ;
  - t (secondes du film) doit être un entier écrit en chiffres, dans [0, duree_s] du film ; sinon refus.
Chaque fonction rend (code HTTP, objet JSON) : 200 et les données, ou 400 / 404 et {"erreur": "..."}.

Routes attendues côté page (lecture seule, même jeton que les autres /api/...) :
  GET /api/film/lumiere?id=<id>            ou  ?type=film&tmdb=<entier>      -> lumiere(racine, requete)
  GET /api/film/atmos?id=<id>&t=<entier>   ou  ?type=film&tmdb=<entier>&t=…  -> atmos(racine, requete)
Toute autre clé de requête (chemin, fichier, dossier…) est refusée (400).

PROFIL ENFANTS (à la charge de la page, rien à changer ici) : la page ne passe le tmdb ou l'id à ce module QU'APRÈS son filtre_enfants ;
un titre refusé au profil reçoit 404, comme un film non calculé, pour que la route ne révèle jamais un titre hors profil.
Index du film illisible ou mal typé (tranche_s, tranches, par_s, objets, duree_s), tranche ou courbe trop grosse (MAX_TRANCHE_O,
MAX_COURBE_O) : 404 « sons illisibles » ou « courbe illisible », jamais une erreur 500."""
import base64, json, math, os, re, stat

# motifs appliqués par fullmatch (jamais « $ », qui admettrait « 12\n ») ; ASCII seulement (pas d'autres chiffres Unicode)
RX_ID = re.compile(r'r[0-9]{1,9}-f[0-9]{1,9}', re.ASCII)
RX_ENTIER = re.compile(r'[0-9]{1,6}', re.ASCII)
RX_TMDB = re.compile(r'[0-9]{1,9}', re.ASCII)
CLES = {'lumiere': {'id', 'type', 'tmdb'}, 'atmos': {'id', 'type', 'tmdb', 't'}}


def refus(code, texte):
    return code, {'erreur': texte}


MAX_INDEX_O = 16 * 1024 * 1024           # index.json général : 16 Mo (environ 1 Ko par film : marge de milliers de films)


def lire_index(racine):
    """Films de index.json (lecture bornée, sans suivre de lien) ; {} si absent, trop gros ou illisible : 404 propre ensuite."""
    texte = lire_borne(os.path.join(racine, 'index.json'), MAX_INDEX_O)
    try:
        d = json.loads(texte) if texte is not None else None
    except ValueError:
        return {}
    films = d.get('films') if isinstance(d, dict) else None
    if not isinstance(films, dict):
        return {}
    return {k: e for k, e in films.items() if entree_valide(e)}


def entree_valide(e):
    """Entrée utilisable : objet, id au bon motif, champs du bon type (sinon ignorée, jamais d'exception)."""
    if not isinstance(e, dict) or not isinstance(e.get('id'), str) or not RX_ID.fullmatch(e['id']):
        return False
    tm = e.get('tmdb_id')
    return ((tm is None or (isinstance(tm, int) and not isinstance(tm, bool)))
            and all(e.get(k) is None or isinstance(e.get(k), dict) for k in ('lumiere', 'atmos'))
            and all(e.get(k) is None or isinstance(e.get(k), str) for k in ('titre', 'erreur')))


def un(requete, cle):
    """Valeur unique d'une clé (dict simple ou dict de listes comme parse_qs) ; None si absente, False si répétée."""
    v = requete.get(cle)
    if isinstance(v, list):
        return v[0] if len(v) == 1 else (None if not v else False)
    return v


def trouver(racine, requete, route):
    """(None, entrée) ou ((code, refus), None)."""
    inconnues = set(requete) - CLES[route]
    if inconnues:
        return refus(400, 'paramètre refusé : ' + ', '.join(sorted(inconnues))), None
    i, ty, tm = un(requete, 'id'), un(requete, 'type'), un(requete, 'tmdb')
    if False in (i, ty, tm):
        return refus(400, 'paramètre répété'), None
    films = lire_index(racine)
    if i is not None:
        if ty is not None or tm is not None:
            return refus(400, 'id, ou type et tmdb, pas les deux'), None
        if not isinstance(i, str) or not RX_ID.fullmatch(i):
            return refus(400, 'identifiant mal formé'), None
        e = next((e for e in films.values() if e.get('id') == i), None)
    elif ty is not None or tm is not None:
        if ty != 'film' or not isinstance(tm, str) or not RX_TMDB.fullmatch(tm):
            return refus(400, 'type ou tmdb mal formé'), None
        e = next((e for e in films.values() if str(e.get('tmdb_id')) == tm and not e.get('erreur')), None)
    else:
        return refus(400, 'identifiant manquant'), None
    if not e or not RX_ID.fullmatch(str(e.get('id') or '')):
        return refus(404, 'pas encore calculé pour ce film'), None
    return None, e


# Bornes de lecture (mesure du 31/12 sur Aladdin 2019, 2 h 08 : courbe 64 Ko, tranche de 30 s 11,7 Ko avec 13 objets ; au plus
# 16 objets x 3 octets x 300 relevés = 14,4 Ko par tranche). Les bornes laissent une très large marge et empêchent toute lecture démesurée.
MAX_TRANCHE_O = 2 * 1024 * 1024          # une tranche .bin : 2 Mo (140 fois le maximum théorique)
MAX_COURBE_O = 8 * 1024 * 1024           # lumiere/<id>.json : 8 Mo (125 fois Aladdin ; un film de 10 h en ferait environ 300 Ko)
MAX_INDEX_FILM_O = 64 * 1024             # atmos/<id>/index.json : quelques centaines d'octets en pratique


def lire_borne(chemin, maximum, binaire=False):
    """Contenu d'un fichier ordinaire d'au plus `maximum` octets, ou None. Ouvert avec O_NOFOLLOW (un lien symbolique est refusé, même vers
    un fichier ordinaire), puis fstat sur le descripteur ouvert (fichier ordinaire, taille) : aucune course entre le contrôle et la lecture ;
    lecture bornée à maximum + 1 octets. O_NONBLOCK : un tube nommé n'immobilise pas la route (refusé par S_ISREG)."""
    try:
        fd = os.open(chemin, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, 'O_CLOEXEC', 0))
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > maximum:
            return None
        morceaux, reste = [], maximum + 1
        while reste > 0:
            m = os.read(fd, min(reste, 1 << 20))
            if not m:
                break
            morceaux.append(m); reste -= len(m)
        b = b''.join(morceaux)
    except OSError:
        return None
    finally:
        os.close(fd)
    if len(b) > maximum:
        return None
    if binaire:
        return b
    try:
        return b.decode('utf-8')
    except UnicodeDecodeError:
        return None


def sans_lien(racine, *dossiers):
    """Vrai si aucun dossier entre la racine et le fichier n'est un lien symbolique (O_NOFOLLOW ne protège que le dernier élément)."""
    p = racine
    for d in dossiers:
        p = os.path.join(p, d)
        if os.path.islink(p):
            return False
    return True


def nombre(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def entier(v):
    return isinstance(v, int) and not isinstance(v, bool)


def courbe_valide(d):
    return (isinstance(d, dict) and nombre(d.get('pas_s')) and d['pas_s'] > 0 and nombre(d.get('debut_s') if 'debut_s' in d else 0)
            and isinstance(d.get('pointe'), list) and isinstance(d.get('moyenne'), list) and len(d['pointe']) == len(d['moyenne'])
            and all(x is None or nombre(x) for x in d['pointe'] + d['moyenne']))


def index_sons_valide(a):
    return (isinstance(a, dict) and nombre(a.get('tranche_s')) and a['tranche_s'] > 0 and entier(a.get('tranches')) and a['tranches'] >= 1
            and entier(a.get('par_s')) and a['par_s'] >= 1 and entier(a.get('objets')) and a['objets'] >= 1
            and nombre(a.get('duree_s')) and a['duree_s'] >= 0 and nombre(a.get('debut_s') if 'debut_s' in a else 0))


def lumiere(racine, requete):
    r, e = trouver(racine, requete, 'lumiere')
    if r:
        return r
    if not e.get('lumiere'):
        return refus(404, 'pas de courbe pour ce film')
    texte = lire_borne(os.path.join(racine, 'lumiere', e['id'] + '.json'), MAX_COURBE_O) if sans_lien(racine, 'lumiere') else None
    try:
        d = json.loads(texte) if texte is not None else None
    except ValueError:
        d = None
    if not courbe_valide(d):
        return refus(404, 'courbe illisible')
    d.update(titre=e.get('titre'), atmos=bool(e.get('atmos')))
    return 200, d


def atmos(racine, requete):
    r, e = trouver(racine, requete, 'atmos')
    if r:
        return r
    if not e.get('atmos'):
        return refus(404, 'pas de sons pour ce film')
    texte = lire_borne(os.path.join(racine, 'atmos', e['id'], 'index.json'), MAX_INDEX_FILM_O) if sans_lien(racine, 'atmos', e['id']) else None
    try:
        a = json.loads(texte) if texte is not None else None
    except ValueError:
        a = None
    if not index_sons_valide(a):
        return refus(404, 'sons illisibles')
    t = un(requete, 't')
    if t is False or not isinstance(t, str) or not RX_ENTIER.fullmatch(t):
        return refus(400, 't doit être un entier positif (secondes)')
    t = int(t)
    if t > int(a['duree_s']):
        return refus(400, 't hors du film')
    debut = float(a.get('debut_s') or 0)
    k = int((t - debut) // a['tranche_s'])
    k = min(max(0, k), a['tranches'] - 1)
    if not 0 <= k <= a['tranches'] - 1:
        return refus(404, 'sons illisibles')
    b = lire_borne(os.path.join(racine, 'atmos', e['id'], '%04d.bin' % k), MAX_TRANCHE_O, binaire=True)
    if b is None:
        return refus(404, 'sons illisibles')
    return 200, {'t0': debut + k * a['tranche_s'], 'par_s': a['par_s'], 'objets': a['objets'],
                 'tranche': k, 'tranches': a['tranches'], 'b64': base64.b64encode(b).decode()}
