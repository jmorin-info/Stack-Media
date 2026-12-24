#!/usr/bin/env python3
"""Décision 3 de jmorin (23/12/2026, option recommandée) : prendre les versions MULTi EN CACHE qui apportent les sous-titres français
complets à High School Musical S01 (série 17) et à Dr House S07 (série 10). Constat : plan/AUDIT-LANGUES-20261222.md § 9.8 et § 9.9.

Appelle remplacements-langue.py passage() SANS le modifier (comme mediatheque-corrections-20261223/remplacer-chantier.py) : conditions,
budget des indexeurs, prises par heure, verrou commun, « garder mon choix », cache vérifié par le hash, lecture chez le débrideur + ffprobe
avant la prise, prise de LA release, import (manuel si « pas une mise à niveau »), ancienne version dans la corbeille de Sonarr (60 jours),
vérification après import et RETOUR AUTOMATIQUE en cas d'échec, journal et état. Adaptations, en mémoire seulement :
  - les deux saisons ne sont pas au plan des vagues (elles sont déjà en VO) : entrées ajoutées au plan EN MÉMOIRE (plan.json et tuile
    inchangés) ;
  - candidates limitées à LA release identifiée par la sonde du 23/12 (bazarr-force-series-20261223/sonde-versions.json) et dont les ST FR
    complets ont été lus le 23/12 au soir sur un épisode entier (verifier-st.py, sauvegardes/decisions-20261223/d3/) ; le refus général des
    « x265 (HD) » de qualite_lib n'est pas appliqué à ces deux releases (choix explicite de jmorin ; toutes les versions en cache avec ST FR
    sont en x265 ; la version actuelle est en SDTV XviD / x264, aucune descente) ;
  - coût RÉEL déclaré (qualite_lib.cout_recherche_sonarr) au lieu du forfait COUT_SAISON, réservé pendant la recherche ; rien n'est lancé
    si le budget des tâches de fond (qualite_lib.budget_requetes, fond=True) ne couvre pas les deux recherches ;
  - contrôles en plus APRÈS import, sur CHAQUE épisode : piste de ST français non forcée présente (ffprobe) et durée conforme à la durée
    officielle (remplacements-langue.controle_duree) ; sinon retour automatique (remplacements-langue.retour_entree).
Usage : remplacer-st-fr.py --simuler (aucune recherche : budget, coût, releases visées) | --appliquer
Retour : python3 -I scripts/qualite/remplacements-langue.py --retour serie:17:1 --appliquer (idem serie:10:7). Lancer avec python3 -I."""
import importlib.util, json, re, sys, time
sys.dont_write_bytecode = True
_s = importlib.util.spec_from_file_location('rl', '/srv/media-stack/scripts/qualite/remplacements-langue.py')
RL = importlib.util.module_from_spec(_s); _s.loader.exec_module(RL)
A, Q = RL.A, RL.Q

CIBLES = {
    'serie:17:1': ('0d8514aac25779cba853ac9966d065c783e993cb', 'High School Musical: The Musical: The Series S01',
                   'High.School.Musical.La.Comedie.Musicale.La.Serie.2019.S01.MULTI.VFI.1080p.WEBRip.EAC3.5.1.x265-TARDiS'),
    'serie:10:7': ('d39405cf4b6f2f1c278ac0dd2456d4028737c308', 'House S07', 'Dr.House.S07.MULTI.VFF.1080p.WEB.EAC3.5.1.H265-CHiLL'),
}

_plan = RL.charger_plan
def charger_plan():
    p = _plan()
    deja = {x['cle'] for x in p}
    return p + [{'cle': k, 'vague': 0, 'type': 'saison', 'titre': v[1], 'enfants': False, 'classe': 'decision-20261223', 'rang': -1}
                for k, v in CIBLES.items() if k not in deja]
RL.charger_plan = charger_plan
_tuile = RL.ecrire_tuile
RL.ecrire_tuile = lambda plan, etat, bilan=None: _tuile(_plan(), etat, bilan)       # tuile calculée sur le plan réel


def candidats_serie(s, num, releases, etat_s):
    h = CIBLES['serie:%d:%d' % (s['id'], num)][0]
    out = []
    for r in releases:
        if (r.get('infoHash') or '').lower() != h or r.get('protocol') != 'torrent':
            continue
        if not r.get('fullSeason') or r.get('seasonNumber') != num or (r.get('seriesId') and r['seriesId'] != s['id']):
            continue
        if any(('smaller than' in x or 'larger than' in x) for x in r.get('rejections', [])):
            RL.L('      release visée refusée par Sonarr (taille) : %s' % '; '.join(r.get('rejections'))[:200]); continue
        qn = r['quality']['quality']['name']
        RL.L('      release visée trouvée : %s (%s, formats %s)' % (r['title'][:90], qn, ', '.join(c['name'] for c in r.get('customFormats', []))))
        out.append({'rel': r, 'tier': Q.tier_fichier(r['quality']['quality'].get('resolution', 0), qn, None, 'SDR'), 'dv': None,
                    'score': r.get('customFormatScore', 0), 'push': False})
    return out
A.candidats_serie = candidats_serie

COUTS = {}
_examiner = RL.examiner_saison
def examiner_saison(sonarr, db, p, sim):
    rid = Q.reserver_requetes(COUTS.get(p['cle'], RL.COUT_SAISON), 'decision-20261223 ' + p['cle'])
    try:
        return _examiner(sonarr, db, p, sim)
    finally:
        Q.liberer_requetes(rid)
RL.examiner_saison = examiner_saison


def st_fr_complet(chemin):
    """ffprobe du fichier importé (chemin vu des conteneurs) : (piste ST fre non forcée présente, durée en s)."""
    p = RL._docker('read -r U; ' + 'ffprobe -v error -show_entries stream=codec_type:stream_tags=language,title:stream_disposition=forced:'
                   'format=duration -of json "$U"', chemin + '\n', False, RL.MONTAGES_LOCAUX, 240)
    d = json.loads(p.stdout or '{}')
    ok = any(x.get('codec_type') == 'subtitle' and Q.norm_langue((x.get('tags') or {}).get('language')) == 'fre'
             and not (x.get('disposition') or {}).get('forced') and not re.search(r'(?i)forc', (x.get('tags') or {}).get('title') or '')
             for x in d.get('streams') or [])
    return ok, float((d.get('format') or {}).get('duration') or 0)


def controle_final(cle):
    """Contrôle de chaque épisode importé ; retour automatique si un épisode n'a pas de ST FR complet ou une durée hors norme."""
    e = next((x for x in reversed(RL.journal()) if x.get('cle') == cle and x.get('statut') == 'fait'), None)
    if not e or any(x.get('cle') == cle and x.get('statut') == 'retour' and x.get('de') == e['date'] for x in RL.journal()):
        return None
    sonarr = Q.Arr('sonarr')
    sid = int(cle.split(':')[1])
    off = {x['episodeFileId']: (x.get('runtime') or 0) * 60 for x in sonarr('GET', '/episode?seriesId=%d' % sid) if x.get('episodeFileId')}
    pb, n = [], 0
    for f in e['apres']['fichiers']:
        ok, duree = st_fr_complet(f['chemin'])
        n += 1
        okd, rq = RL.controle_duree(int(duree), 0, off.get(f['id'], 0))
        if not ok:
            pb.append('%s : pas de ST FR complet' % f['chemin'].rsplit('/', 1)[-1][:60])
        if not okd:
            pb.append('%s : %s' % (f['chemin'].rsplit('/', 1)[-1][:60], rq))
    RL.L('  contrôle final %s : %d épisode(s) lus, %s' % (cle, n, '; '.join(pb)[:300] if pb else 'ST FR complets et durées conformes partout'))
    if pb:
        RL.L('  RETOUR AUTOMATIQUE de %s' % cle)
        RL.retour_entree(e, True)
        return False
    return True


def main():
    a = sys.argv[1:]
    if a not in (['--simuler'], ['--appliquer']):
        sys.exit(__doc__)
    sonarr = Q.Arr('sonarr')
    for k in CIBLES:
        sid, num = int(k.split(':')[1]), int(k.split(':')[2])
        COUTS[k] = Q.cout_recherche_sonarr(sonarr('GET', '/series/%d' % sid), saison=num)
    RL.COUT_SAISON = max(COUTS.values())
    ok, detail = Q.budget_requetes(cout=sum(COUTS.values()), fond=True)
    print('coût réel des recherches : %s ; budget des tâches de fond : %s -> %s' % (COUTS, detail, 'suffisant' if ok else 'ENTAMÉ'))
    for k, v in CIBLES.items():
        print('  %s : release visée %s (hash %s…)' % (k, v[2], v[0][:12]))
    if not ok:
        print('rien n\'est lancé (budget des tâches de fond)'); return 4
    if a[0] == '--simuler':
        print('[simulation] aucune recherche ni prise'); return 0
    code = RL.passage(True, False, 0, len(CIBLES), set(CIBLES))
    for k in CIBLES:
        controle_final(k)
    return code or 0


if __name__ == '__main__':
    sys.exit(main())
