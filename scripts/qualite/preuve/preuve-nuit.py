#!/usr/bin/env python3
"""Preuve permanente « meilleure version » (qualite-preuve-20261223) : passage de nuit sobre, dans le budget des indexeurs.

Chaque nuit (minuterie media-qualite-preuve, 23:50 sauf le vendredi, jour de l'audit hebdomadaire) :
  1. banc de classement : les 99 noms du banc passent par le moteur de Radarr / Sonarr (/parse, aucune recherche d'indexeur) ;
  2. vérité des fichiers : 4 fichiers tirés au hasard (nom d'origine connu) sont lus en priorité basse (ffprobe + dovi_tool, réseau coupé) ;
  3. épreuve de bout en bout : 2 films tirés au hasard (recherche interactive, rien n'est pris ; budget lu dans Prowlarr et réservé) ;
  4. état de la bibliothèque (aucune recherche) et indicateur « N titres sur M dans leur meilleure version prouvée ; écarts de la semaine ».
Indicateur : /var/lib/media-qualite-preuve/dernier.json (tuile « Meilleure version » de Homepage, ligne du bilan du matin).
Alerte ntfy (catégorie « à voir ») SEULEMENT pour un écart NOUVEAU : inversion du banc, nom mensonger, titre améliorable non connu la veille.

Usage : --simuler (fait tout sauf la notification ; n'écrit pas l'indicateur) | --appliquer (minuterie) | --retour (arrête et retire la minuterie).
Pas de --help : lire ce texte."""
import datetime, json, os, sqlite3, subprocess, sys, time
ICI = os.path.dirname(os.path.abspath(__file__))
PILE = '/srv/media-stack'
sys.path.insert(0, PILE + '/scripts')
SORTIE = PILE + '/config/qualite/preuve'
ETAT = os.environ.get('QUALITE_PREUVE_ETAT', '/var/lib/media-qualite-preuve')
PY = ['/usr/bin/nice', '-n', '15', '/usr/bin/ionice', '-c3', '/usr/bin/python3', '-I']


def etape(nom, args, delai):
    t0 = time.time()
    try:
        p = subprocess.run(PY + [os.path.join(ICI, args[0])] + args[1:], capture_output=True, text=True, timeout=delai)
        rc, sortie = p.returncode, (p.stdout + p.stderr)[-3000:]
    except subprocess.TimeoutExpired:
        rc, sortie = 124, 'délai dépassé'
    print(f'[{nom}] code {rc} en {int(time.time() - t0)} s\n' + '\n'.join(sortie.strip().splitlines()[-6:]), flush=True)
    return rc, sortie


def ecarts_semaine():
    """Écarts des 7 derniers jours : clés stables (pour « nouveau ») et libellés courts."""
    out = {}
    try:
        b = json.load(open(SORTIE + '/banc-dernier.json'))
        for r in b['resultats']:
            for e in r['ecarts']:
                if e['type'] in ('inversion', 'refus_manque'):
                    out[f"banc:{r['groupe']}:{r['profil']}:{e.get('a')}:{e.get('b')}"] = f"classement : {e['type']} ({r['service']} profil {r['profil']})"
    except (OSError, ValueError, KeyError):
        pass
    try:
        c = sqlite3.connect(f'file:{SORTIE}/verite.db?mode=ro', uri=True, timeout=10)
        for cle, titre, m in c.execute("SELECT cle, titre, mensonges FROM verite WHERE date >= datetime('now','-7 days') AND mensonges NOT IN ('', '[]')"):
            ms = [x for x in json.loads(m) if 'peut-être externes' not in x]
            if ms:
                out[f'verite:{cle}'] = f"nom mensonger : {titre} ({ms[0]})"
        for cle, titre, verdict in c.execute("SELECT cle, titre, verdict FROM epreuve e WHERE date = (SELECT max(date) FROM epreuve WHERE cle = e.cle) "
                                             "AND date >= datetime('now','-7 days') AND verdict LIKE 'améliorable%'"):
            out[f'epreuve:{cle}:{verdict}'] = f'{titre} : {verdict}'
        c.close()
    except (sqlite3.Error, ValueError):
        pass
    return out


def indicateur(ecarts):
    b = {}
    try:
        b = json.load(open(SORTIE + '/biblio-etat.json'))
    except (OSError, ValueError):
        pass
    f = b.get('films', {})
    prouves = f.get('prouvé au mieux', 0) + f.get('sommet absolu', 0)
    banc = {}
    try:
        banc = json.load(open(SORTIE + '/banc-dernier.json'))['totaux']
    except (OSError, ValueError, KeyError):
        pass
    return {'quand': int(time.time()), 'quand_fr': time.strftime('%d/%m %H:%M'), 'prouves': prouves, 'total': b.get('films_total', 0),
            'presumes': f.get('présumé au mieux', 0), 'plafonnes': f.get('plafonné (cache)', 0), 'ameliorables': f.get('améliorable connu', 0),
            'inconnus': f.get('inconnu', 0), 'banc_ok': banc.get('ok'), 'banc_paires': banc.get('paires'), 'banc_inversions': banc.get('inversion'),
            'ecarts_semaine': len(ecarts), 'ecarts': sorted(ecarts.values())[:10],
            'texte': f"{prouves} titres sur {b.get('films_total', 0)} dans leur meilleure version prouvée ; écarts de la semaine : {len(ecarts)}"}


def retour():
    for c in (['systemctl', 'disable', '--now', 'media-qualite-preuve.timer'],):
        subprocess.run(c, check=False)
    for f in ('/etc/systemd/system/media-qualite-preuve.timer', '/etc/systemd/system/media-qualite-preuve.service'):
        if os.path.exists(f):
            os.replace(f, f'/var/lib/autre-service/sauvegardes/qualite-preuve-20261223/{os.path.basename(f)}.retire')
    subprocess.run(['systemctl', 'daemon-reload'], check=False)
    print('minuterie arrêtée et unités retirées (copies dans /var/lib/autre-service/sauvegardes/qualite-preuve-20261223/)')


def principal():
    a = sys.argv
    if '--retour' in a:
        retour(); return
    if not any(x in a for x in ('--simuler', '--appliquer')):
        print(__doc__); sys.exit(2)
    rc_banc, _ = etape('banc', ['banc-classement.py', '--nuit'], 900)
    etape('vérité', ['verite-fichier.py', '--nuit', '--n', '4'], 1800)
    etape('épreuve', ['epreuve.py', '--nuit', '--n', '2', '--pause', '30'], 3600)
    etape('bibliothèque', ['etat-biblio.py', '--simuler'], 900)
    ecarts = ecarts_semaine()
    ind = indicateur(ecarts)
    print(ind['texte'])
    if '--appliquer' not in a:
        return
    os.makedirs(ETAT, exist_ok=True)
    try:
        connus = set(json.load(open(ETAT + '/ecarts-connus.json')))
    except (OSError, ValueError):
        connus = None                                    # premier passage : on mémorise sans alerter
    nouveaux = {k: v for k, v in ecarts.items() if connus is not None and k not in connus}
    ind['nouveaux'] = sorted(nouveaux.values())[:10]
    for nom, contenu in (('dernier.json', ind), ('ecarts-connus.json', sorted(ecarts))):
        tmp = os.path.join(ETAT, nom + '.tmp')
        json.dump(contenu, open(tmp, 'w'), ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(ETAT, nom))
    if nouveaux:
        try:
            import lib_commun as lc
            lc.ntfy('Meilleure version : écart nouveau', '\n'.join(sorted(nouveaux.values())[:5]) + ('\n…' if len(nouveaux) > 5 else '')
                    + '\nDétail : config/qualite/preuve/', categorie='avoir', cle='qualite-preuve')
        except Exception as e:
            print('notification impossible :', type(e).__name__)


if __name__ == '__main__':
    principal()
