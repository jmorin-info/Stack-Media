#!/usr/bin/env python3
"""restaurer-corbeille-20261225 : remet à son chemin EXACT un fichier que la station a mis en corbeille sans remplaçant importé
(series-montee, voie des « épisodes défectueux »). Restauration pure : COPIE depuis la corbeille (la corbeille garde
son exemplaire jusqu'à son nettoyage), seulement si l'emplacement d'origine est vide et le fichier non vide ; puis analyse de la série
par Sonarr et mesure du fichier remis. Rien n'est remplacé ni supprimé.
Usage : restaurer-corbeille-20261225.py --simuler | --appliquer | --retour"""
import json, os, shutil, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q
CAS = [  # (série Sonarr, saison, épisode, exemplaire en corbeille, chemin d'origine vu par Sonarr)
    (1, 1, 1, '/srv/media/library/.corbeille/sonarr/Série exemple/Season 01/Série exemple - S01E01.mkv',
     '/data/trident/series/Série exemple/Season 01/Série exemple - S01E01.mkv'),
]
JOURNAL = '/var/lib/autre-service/sauvegardes/restaurer-corbeille-20261225/remis.json'


def hote(p):
    return p.replace('/data/trident/series/', '/srv/media/trident/Séries/', 1).replace('/data/library/', '/srv/media/library/', 1)


def main(a):
    if not ({'--simuler', '--appliquer', '--retour'} & set(a)):
        print(__doc__); return 2
    s = Q.Arr('sonarr')
    if '--retour' in a:
        for p in json.load(open(JOURNAL)):
            if os.path.exists(p):
                os.remove(p); print('retiré (la corbeille garde son exemplaire) : ' + p)
        return 0
    remis = []
    for sid, sai, num, src, orig in CAS:
        dest = hote(orig)
        e = next((x for x in s('GET', '/episode?seriesId=%d' % sid) if x['seasonNumber'] == sai and x['episodeNumber'] == num), {})
        motif = None
        if e.get('hasFile'):
            motif = 'Sonarr voit déjà un fichier pour cet épisode'
        elif os.path.exists(dest):
            motif = 'emplacement d\'origine occupé'
        elif not os.path.isfile(src):
            motif = 'plus dans la corbeille'
        elif os.path.getsize(src) == 0:
            motif = 'exemplaire de la corbeille vide (0 octet)'
        print('S%02dE%02d (série %d) : %s -> %s : %s' % (sai, num, sid, src, dest, motif or 'à remettre (copie, %d octets)' % os.path.getsize(src)))
        if motif or '--appliquer' not in a:
            continue
        shutil.copy2(src, dest + '.restauration')
        if os.path.getsize(dest + '.restauration') != os.path.getsize(src):
            os.remove(dest + '.restauration'); print('  copie incomplète : abandon'); continue
        st = os.stat(os.path.dirname(dest))
        os.chown(dest + '.restauration', st.st_uid, st.st_gid)           # mêmes propriétaire et groupe que le dossier (lu par les conteneurs)
        os.replace(dest + '.restauration', dest)
        remis.append(dest)
        s('POST', '/command', {'name': 'RescanSeries', 'seriesId': sid})
        print('  remis ; analyse de la série demandée à Sonarr')
    if remis:
        os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
        json.dump(remis, open(JOURNAL, 'w'), ensure_ascii=False, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
