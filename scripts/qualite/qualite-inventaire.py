#!/usr/bin/env python3
"""Inventaire de la qualite REELLE de la bibliotheque (Radarr = tous les films, Trident compris ; Sonarr = series).
Lecture de l'en-tete seulement (quelques secondes de video, sans reseau), priorite basse. Ecrit plan/QUALITE-INVENTAIRE.md.
usage : python3 -I qualite-inventaire.py [--sans-sonde] [--etiqueter] [--force] [--pause S]
  --etiqueter : pose les etiquettes Radarr dv-fel / dv-mel / dv-reel-p8 / dv-reel-p5 / dv-nom-trompeur / dv-absent
  --force     : relit aussi les fichiers deja sondes
"""
import collections, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qualite_lib as Q

# dv-cm-20261224 (dossier home cinéma, vague 1) : A-3 « image douteuse » et A-4 « chiffres de la médiathèque », SANS nouvelle lecture :
# d'après config/qualite/fiche-image.json (dv-cm.py, nuit), la table des pistes (son appauvri) et config/qualite/signalements-import.json.
# Écrit aussi config/qualite/mediatheque-chiffres.json (lu par la page). Affichage seulement : aucune règle de choix n'en dépend.
CHIFFRES = Q.DONNEES + '/mediatheque-chiffres.json'
LIBELLES = {'hdr-8-bits': 'HDR annoncé, image 8 bits', 'hdr-rec709': 'HDR annoncé, couleurs Rec.709', 'sdr-rec2020': '4K SDR marqué Rec.2020',
            'maxcll-absent': 'MaxCLL absent', 'hlg': 'HLG', 'master-incoherent': 'métadonnées Dolby Vision incohérentes (master contre L6)', 'master-hdr10-dv': 'master HDR10 différent du master Dolby Vision',
            'faux-remux': '« Remux » annoncé, encode réel', 'p7-sans-couche': 'profil 7 sans couche lisible',
            'hybride-incomplet': 'hybride : métadonnées incomplètes', 'hybride-l5': 'hybride : cadre L5 faux'}

def _dvcm():
    import importlib.util
    spec = importlib.util.spec_from_file_location('dvcm', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dv-cm.py'))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m

def section_image(fiche_chemin=None, pistes_chemin=None, sig_chemin=None, chiffres_chemin=None):
    """Lignes Markdown (A-3, A-4) et écriture de mediatheque-chiffres.json. Jamais d'exception (section absente si rien à lire)."""
    M = _dvcm()
    try:
        fi = json.load(open(fiche_chemin or M.FICHE))
    except (OSError, ValueError):
        fi = {'titres': {}}
    titres = fi.get('titres') or {}
    c = M.chiffres(titres)
    try:
        table = json.load(open(pistes_chemin or M.PISTES))
    except (OSError, ValueError):
        table = {}
    appauvris = [(v.get('titre'), r) for v in table.values() for r in M.son_appauvri(v)]
    try:
        sig_imp = json.load(open(sig_chemin or Q.DONNEES + '/signalements-import.json'))
    except (OSError, ValueError):
        sig_imp = {}
    c['son_appauvri'] = {'films': len({t for t, _ in appauvris}), 'enfants': sum(1 for _, r in appauvris if r['profil'] == 'enfants'),
                         'adultes': sum(1 for _, r in appauvris if r['profil'] == 'adultes')}
    c['p7_sans_couche_import'] = len(sig_imp.get('p7_sans_couche') or {})
    c['genere'] = Q.horodatage()
    try:
        with open((chiffres_chemin or CHIFFRES) + '.tmp', 'w') as h:
            json.dump(c, h, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace((chiffres_chemin or CHIFFRES) + '.tmp', chiffres_chemin or CHIFFRES)
    except OSError:
        pass
    L = [f"\n## Image et son : chiffres de la médiathèque (dv-cm-20261224, A-4)\n",
         f"D'après `config/qualite/fiche-image.json` ({c['fichiers_lus']} fichiers Dolby Vision, HDR et 4K lus, en-tête et quelques secondes ; "
         "complété chaque nuit par `media-dv-cm.timer`).\n", '| Mesure | Valeur |', '|---|---|']
    for k, v in sorted(c['masters_nits'].items(), key=lambda kv: kv[0]):
        L.append(f'| Master à {k} nits | {v} |')
    L += [f"| MaxCLL médian | {c['maxcll_median'] or '—'} nits ({c['maxcll_n']} fichiers renseignés) |", f"| HDR10+ présent | {c['hdr10plus']} |"]
    for k, v in c['cm'].items():
        L.append(f'| Dolby Vision CM {k} | {v} |')
    for k, v in sorted(c['profils_dv'].items()):
        L.append(f'| Dolby Vision {k} | {v} |')
    L.append(f"| Son appauvri (piste servie avec perte, sans perte disponible dans une autre langue acceptée) | {c['son_appauvri']['films']} films "
             f"(profil enfants {c['son_appauvri']['enfants']}, adultes {c['son_appauvri']['adultes']}) |")
    douteux = [(t, x) for t in titres.values() for x in (t.get('signalements') or []) if x.get('gravite') != 'info']
    L.append(f"\n## Image douteuse : fichiers à regarder ({len(douteux)}, A-3)\n")
    L.append('Affichage seulement : rien n\'est bloqué ni remplacé. Informations non comptées : '
             + ', '.join(f"{LIBELLES.get(k, k)} {v}" for k, v in sorted(c['signalements'].items()) if k in ('maxcll-absent', 'hlg', 'master-hdr10-dv')) + '.\n')
    for t, x in sorted(douteux, key=lambda tx: (tx[1]['code'], tx[0].get('titre') or ''))[:80]:
        ep = f" S{t['saison']:02d}" if t.get('saison') is not None else ''
        L.append(f"- {LIBELLES.get(x['code'], x['code'])} : {t.get('titre')}{ep} ({x['texte']})")
    return L

def main():
    a = sys.argv[1:]
    sans_sonde = '--sans-sonde' in a; etiqueter = '--etiqueter' in a; force = '--force' in a
    pause = float(a[a.index('--pause') + 1]) if '--pause' in a else 1.0
    try: os.nice(19)
    except OSError: pass
    radarr = Q.Arr('radarr'); db = Q.base()
    films = radarr('GET', '/movie')
    avec = [f for f in films if f.get('hasFile')]
    Q.log(f'{len(films)} films Radarr, {len(avec)} avec fichier')
    classes = collections.Counter(); dvdet = []; erreurs = []; mensonges = []; modifs = 0
    t0 = time.time(); n_sonde = 0
    for i, film in enumerate(avec):
        f = film['movieFile']
        dr = (f.get('mediaInfo') or {}).get('videoDynamicRangeType', '') or ''
        if 'DV' in dr and not sans_sonde:
            deja = db.execute('SELECT 1 FROM sonde WHERE fichier_id=? AND taille=? AND erreur IS NULL', (f['id'], f['size'])).fetchone()
            if force or not deja:
                Q.sonder_si_besoin(db, f, film['id'], force=True); n_sonde += 1; time.sleep(pause)
        e = Q.etat_film(db, film, sonder=not sans_sonde)
        src = 'Trident' if f['path'].startswith('/data/trident') else 'AllDebrid'
        if e['erreur']: erreurs.append((film['title'], film['year'], e['erreur']))
        cle = (e['res'], f['quality']['quality']['name'], e['dv'] if e['dv'] != 'aucun' else e['hdr'])
        classes[(src,) + cle] += 1
        if 'DV' in dr:
            dvdet.append((film['title'], film['year'], src, e['qualite'], e['dv'], e['annonce'], f['relativePath']))
            if e['annonce'] in ('7-FEL', '7-MEL', '8', '5') and e['annonce'] != e['dv'] and e['dv'] != '?':
                mensonges.append((film['title'], film['year'], e['annonce'], e['dv']))
        if etiqueter and 'DV' in dr and e['dv'] != '?':
            if Q.appliquer_etiquettes(radarr, film, Q.etiquettes_voulues(e)): modifs += 1
        if (i + 1) % 200 == 0: Q.log(f'  {i + 1}/{len(avec)} ({n_sonde} sondes, {int(time.time() - t0)} s)')
    # ---- series (Sonarr, sans sonde : metadonnees de Sonarr)
    sonarr = Q.Arr('sonarr'); series = sonarr('GET', '/series'); sc = collections.Counter(); sdv = collections.Counter(); nep = 0
    for s in series:
        for ef in sonarr('GET', f"/episodefile?seriesId={s['id']}"):
            q = ef['quality']['quality']['name']; dr = (ef.get('mediaInfo') or {}).get('videoDynamicRangeType', '') or ''
            sc[q] += 1; nep += 1
            if dr: sdv[(q, dr)] += 1
    # ---- rapport
    ordre = lambda k: (-k[1], k[2], k[3])
    L = []
    L.append('# Inventaire de la qualite reelle (films Radarr et series Sonarr)\n')
    L.append(f"Genere le {Q.horodatage()} par `scripts/qualite/qualite-inventaire.py` (lecture de l'en-tete seulement : ffprobe + dovi_tool 2.3.4 dans un conteneur sans reseau, priorite basse). Le profil Dolby Vision est LU dans le fichier (les noms mentent), pas deduit du nom.\n")
    L.append(f"- Films avec fichier : **{len(avec)}** sur {len(films)} (Trident : {sum(1 for f in avec if f['movieFile']['path'].startswith('/data/trident'))}, AllDebrid : {sum(1 for f in avec if not f['movieFile']['path'].startswith('/data/trident'))}).")
    tot = collections.Counter()
    for (src, res, q, d), n in classes.items():
        if d in ('7-FEL', '7-MEL', '7-?', '8', '5') or d.startswith('autre') or d == '?': tot['DV ' + d.replace('7-', 'P7 ').replace('8', 'P8') if d != '8' else 'DV P8'] += n
        elif res == 2160: tot['2160p HDR10' if d == 'HDR10' else '2160p SDR/autre'] += n
        else: tot[f'{res}p'] += n
    L.append('\n## Synthese films\n\n| Classe | Films |\n|---|---|')
    for k in ('DV P7 FEL', 'DV P7 MEL', 'DV P7 ?', 'DV P8', 'DV 5', '2160p HDR10', '2160p SDR/autre', '1080p', '720p', '480p'):
        kk = {'DV P7 FEL': 'DV P7 FEL', 'DV 5': 'DV 5'}.get(k, k)
        L.append(f'| {k} | {tot.get(k, tot.get(kk, 0))} |')
    autres = {k: v for k, v in tot.items() if k not in ('DV P7 FEL', 'DV P7 MEL', 'DV P7 ?', 'DV P8', 'DV 5', '2160p HDR10', '2160p SDR/autre', '1080p', '720p', '480p')}
    for k, v in sorted(autres.items()): L.append(f'| {k} | {v} |')
    L.append('| (dont) Remux 2160p | %d |' % sum(n for (s_, r, q, d), n in classes.items() if q == 'Remux-2160p'))
    L.append('| Films sans fichier | %d |' % (len(films) - len(avec)))
    L.append('\n## Detail par source, resolution, qualite et DV/HDR reels\n\n| Source | Resolution | Qualite Radarr | DV / HDR reel | Films |\n|---|---|---|---|---|')
    for (src, res, q, d), n in sorted(classes.items(), key=lambda kv: (kv[0][0], -kv[0][1], kv[0][2], kv[0][3])):
        L.append(f'| {src} | {res}p | {q} | {d} | {n} |')
    L.append(f'\n## Films Dolby Vision : profil reel et nom ({len(dvdet)})\n')
    if mensonges:
        L.append(f'**Noms qui mentent ({len(mensonges)})** : le nom de release annonce un profil different du profil reel.\n')
        for t, y, an, re_ in mensonges: L.append(f'- {t} ({y}) : annonce {an}, reel **{re_}**')
        L.append('')
    L.append('| Film | Source | Qualite | DV reel | DV annonce par le nom |\n|---|---|---|---|---|')
    for t, y, src, q, d, an, rel in sorted(dvdet):
        L.append(f'| {t} ({y}) | {src} | {q} | {d} | {an} |')
    if erreurs:
        L.append(f'\n## Lectures en echec ({len(erreurs)})\n')
        for t, y, er in erreurs[:50]: L.append(f'- {t} ({y}) : {er}')
    L.append(f'\n## Series Sonarr ({len(series)} series, {nep} episodes)\n\n| Qualite | Episodes |\n|---|---|')
    for q, n in sc.most_common(): L.append(f'| {q} | {n} |')
    if sdv:
        L.append('\nDynamique HDR/DV declaree par Sonarr (episodes) : ' + ', '.join(f'{q} {d} x{n}' for (q, d), n in sdv.most_common(8)))
    L.append(f'\nDuree de l\'inventaire : {int(time.time() - t0)} s ; fichiers lus cette fois : {n_sonde}. Etiquettes modifiees : {modifs}.')
    try:
        L += section_image()
    except Exception as ex:          # la section image ne doit jamais empêcher l'inventaire
        L.append(f'\n(section image et son indisponible : {type(ex).__name__})')
    open('/srv/media-stack/plan/QUALITE-INVENTAIRE.md', 'w').write('\n'.join(L) + '\n')
    Q.log(f'rapport ecrit : plan/QUALITE-INVENTAIRE.md ({len(dvdet)} DV, {len(mensonges)} noms trompeurs, {len(erreurs)} erreurs)')

if __name__ == '__main__':
    main()
