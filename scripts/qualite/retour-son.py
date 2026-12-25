#!/usr/bin/env python3
"""Retour automatique des remplacements qui ont PERDU LE SON (audit-expert-integration-20261224, erreur E1 de l'audit expert).

qualite-dv-file.py (contrôle après arrivée, interrupteur c1_son_controle_apres = actif) note une demande dans
config/qualite/retours-son/demandes.json quand le nouveau fichier a perdu le son servi d'avant (sans perte -> avec perte, objets -> sans objets)
ou n'a pas le son promis par le nom. Ce script remet l'ancienne version tant qu'elle est dans la corbeille Radarr (qualite_lib.corbeille_jours() : 14 jours depuis le 25/12), avec le
mécanisme de retour déjà éprouvé de remplacements-langue.py (retour_entree), et remet le profil et la surveillance d'avant (comme
qualite-audit.py --retour) pour que Radarr ne reprenne pas la même version.

Usage :
  python3 -I retour-son.py --simuler      lecture seule : ce qui serait remis
  python3 -I retour-son.py --appliquer    remet les anciennes versions (minuterie media-qualite-retour-son)
  python3 -I retour-son.py --etat         demandes et statuts
Retour arrière d'un retour : aucun fichier n'est supprimé ; la version rangée est dans la corbeille Radarr (retours-langue/<lot>).
"""
import importlib.util, json, os, sqlite3, sys
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import qualite_lib as Q

DOSSIER = Q.DONNEES + '/retours-son'
DEMANDES = DOSSIER + '/demandes.json'


def charger():
    try:
        return json.load(open(DEMANDES))
    except (OSError, ValueError):
        return {'demandes': []}


def ecrire(d):
    tmp = DEMANDES + '.tmp'
    json.dump(d, open(tmp, 'w'), ensure_ascii=False, indent=1)
    os.replace(tmp, DEMANDES)


def module_rl():
    os.environ['RL_DONNEES'] = DOSSIER          # journal, état et nuits du module importé écrits ICI, jamais chez remplacements-langue
    os.makedirs(DOSSIER + '/nuits', exist_ok=True)
    s = importlib.util.spec_from_file_location('rl_retour_son', ICI + '/remplacements-langue.py')
    rl = importlib.util.module_from_spec(s)
    s.loader.exec_module(rl)
    rl.file_remux_marquer = lambda *a, **k: None
    return rl


def entree(rl, r, dm, film):
    corb = rl.dans_corbeille('movie', os.path.basename(r['ancien_chemin']))
    return {'cle': f"film:{r['film_id']}", 'nuit': (r['date'] or '')[:10], 'date': Q.horodatage(), 'titre': r['titre'], 'vague': 0, 'genre': 'movie',
            'tmdb': film.get('tmdbId'), 'avant': {'qualite': f"tier {r['ancien_rang']:.0f} ({r['ancien_dv']})", 'chemin': r['ancien_chemin']},
            'apres': {'qualite': dm['motif'], 'fichiers': [{'id': dm['nouveau_fichier_id'], 'chemin': dm['nouveau_chemin']}]},
            'corbeille': [{'avant': r['ancien_chemin'], 'corbeille': corb}], 'statut': 'fait',
            'retour': 'python3 -I scripts/qualite/retour-son.py --appliquer'}, corb


def traiter(appliquer):
    d = charger()
    a_faire = [x for x in d['demandes'] if x.get('statut') == 'a-faire']
    if not a_faire:
        print('aucune demande de retour')
        return
    db = sqlite3.connect(Q.DB, timeout=60); db.row_factory = sqlite3.Row
    radarr = Q.Arr('radarr')
    rl = module_rl()
    for dm in a_faire:
        r = db.execute('SELECT * FROM remplacements WHERE id=?', (dm['remplacement'],)).fetchone()
        if not r:
            dm['statut'] = 'inconnu'; continue
        film = radarr('GET', f"/movie/{r['film_id']}")
        if not film.get('hasFile') or film['movieFile']['id'] != dm['nouveau_fichier_id']:
            print(f"#{r['id']} {r['titre']} : le fichier a changé depuis la demande : rien n'est fait")
            if appliquer:
                dm['statut'] = 'perime'
            continue
        e, corb = entree(rl, r, dm, film)
        print(f"#{r['id']} {r['titre']} : {dm['motif']} ; ancienne version {'en corbeille : ' + corb if corb else 'ABSENTE de la corbeille'}")
        if not appliquer:
            continue
        if not corb:
            dm['statut'] = 'impossible'; dm['fin'] = Q.horodatage(); continue
        film['qualityProfileId'] = r['profil_avant']; film['monitored'] = bool(r['monitored_avant'])
        radarr('PUT', f"/movie/{r['film_id']}", film)
        rl.journal_ajouter(e)
        fait = rl.retour_entree(e, True)
        dm['statut'] = 'fait' if fait else 'echec'; dm['fin'] = Q.horodatage()
        db.execute("UPDATE remplacements SET statut=?, detail=COALESCE(detail,'') || ?, fin=? WHERE id=?",
                   ('retour-son' if fait else r['statut'], ' ; retour automatique : ' + dm['statut'], Q.horodatage(), r['id']))
        db.commit()
        if fait:
            Q.ntfy('Remplacement défait (son perdu)', f"{r['titre']} : {dm['motif']}. Ancienne version remise ; profil et surveillance d'avant remis.",
                   3, 'leftwards_arrow_with_hook', categorie='probleme')
    if appliquer:
        ecrire(d)


def main():
    a = sys.argv[1:]
    if '--etat' in a:
        for x in charger()['demandes']:
            print(f"#{x['remplacement']} {x['titre']} : {x['statut']} ({x['demande']}) {x['motif']}")
    elif '--appliquer' in a:
        traiter(True)
    elif '--simuler' in a:
        traiter(False)
    else:
        print(__doc__); sys.exit(2)


if __name__ == '__main__':
    main()
