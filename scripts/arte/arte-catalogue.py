#!/usr/bin/env python3
"""arte-catalogue.py (chantier arte-20261224) : relevé quotidien des documentaires disponibles sur arte.tv et propositions par profil.

Source : l'API publique que le site arte.tv appelle sans connexion (api-cdn.arte.tv/api/emac/v4/fr/web : pages DOR, HIS, SCI, DEC, CPO,
ACT et leurs rangées paginées « Les plus récentes », « Dernière chance »…), une page « programme » par documentaire nouveau (année,
pays, réalisation, série) et les vignettes du CDN d'ARTE. Aucun compte, aucune clé, aucun cookie, en-tête de navigateur générique,
une requête toutes les 3 s, au plus ~110 requêtes par passage. Un passage par jour (media-arte-catalogue.timer).

Usage :
  arte-catalogue.py --simuler [--hors-ligne DOSSIER]    lit les listes (sans les pages « programme » ni les vignettes) et résume ; N'ÉCRIT RIEN
  arte-catalogue.py --appliquer [--hors-ligne DOSSIER]  relevé complet ; écrit config/demandes/data/arte/catalogue.json et propositions.json
  arte-catalogue.py --propositions [--simuler]          recalcule seulement les propositions (aucune requête réseau)
  arte-catalogue.py --etat                              résumé du catalogue en place (lecture seule)
  arte-catalogue.py --retour [--appliquer]              retour arrière : minuterie arrêtée et retirée, fichiers de données mis de côté dans
                                                        /var/lib/autre-service/sauvegardes/arte-20261224/retour-<date>/ ; sans --appliquer, dit ce qui serait fait
Codes : 0 fait, 1 échec du relevé (ARTE injoignable ou format changé : l'ancien catalogue reste en place), 2 usage.
"""
import glob, os, re, shutil, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arte_lib as A          # noqa: E402
import arte_gouts as G        # noqa: E402

CATALOGUE = A.DONNEES + '/catalogue.json'
PROPOSITIONS = A.DONNEES + '/propositions.json'
CACHE = A.CONFIG + '/fiches-cache.json'
ZONES_A_SUIVRE = ('les plus récentes', 'dernière chance', 'les documentaires du moment', 'highlights', 'notre sélection')
GARDER_JOURS = 14           # un programme absent des listes reste au catalogue tant que ses droits courent, 14 jours au plus


def releve_listes(cli, regl, journal=print):
    """{id: entrée} depuis les pages thématiques ; fusion des zones et des thèmes quand un programme apparaît plusieurs fois."""
    vu = A.iso()
    progs, erreurs = {}, []
    for page in A.PAGES:
        try:
            p = cli.json(f'{A.EMAC}/pages/{page}/')
        except A.Refus as e:
            erreurs.append(str(e))
            if cli.echecs >= 3:
                break
            continue
        for z in p.get('zones') or []:
            titre = (z.get('title') or '').strip()
            contenu = z.get('content') or {}
            donnees = list(contenu.get('data') or [])
            pag = contenu.get('pagination') or {}
            liens = pag.get('links') or {}
            if any(titre.lower().startswith(t) for t in ZONES_A_SUIVRE) and liens.get('next', '').startswith(A.EMAC + '/zones/'):
                m = re.search(r'[?&]page=(\d+)', liens.get('last') or '')
                dernier = int(m.group(1)) if m else 2
                for n in range(2, min(int(regl.get('pages_max_zone') or 5), dernier) + 1):
                    try:
                        suite = cli.json(re.sub(r'([?&]page=)\d+', r'\g<1>%d' % n, liens['next']))
                    except A.Refus as e:
                        erreurs.append(str(e))
                        break
                    d = suite.get('data') or []
                    donnees += d
                    if not (suite.get('pagination') or {}).get('links', {}).get('next') or not d:
                        break
            for it in donnees:
                e = A.entree_de_teaser(it, page, titre, vu)
                if not e:
                    continue
                if e['type'] != 'serie' and (e.get('duree_s') or 0) < int(regl.get('duree_min_s') or 0):
                    continue
                if e['id'] in progs:
                    a = progs[e['id']]
                    for t in e['themes']:
                        if t not in a['themes']:
                            a['themes'].append(t)
                    a['themes'] = a['themes'][:3]
                    a['zones'] = sorted(set(a['zones'] + e['zones']))[:6]
                    if a.get('telechargeable_app') is None:
                        a['telechargeable_app'] = e.get('telechargeable_app')
                    if not (a.get('langues') or {}).get('connues') and (e.get('langues') or {}).get('connues'):
                        a['langues'] = e['langues']
                else:
                    progs[e['id']] = e
    journal('relevé des listes : %d documentaires, %d requêtes, %d erreur(s)' % (len(progs), cli.n, len(erreurs)))
    return progs, erreurs


def fusionner(anciens, nouveaux, now):
    """Garde vu_le, les détails déjà lus ; retire ce qui n'est plus disponible ; garde 14 jours un programme sorti des listes."""
    res = {}
    for pid, e in nouveaux.items():
        a = anciens.get(pid) or {}
        e['vu_le'] = a.get('vu_le') or e['vu_le']
        for k in ('annee', 'annee_source', 'pays', 'realisation', 'serie', 'resume_long', 'image_locale', 'fin_publication'):
            if a.get(k) is not None and e.get(k) is None:
                e[k] = a[k]
        e['revu_le'] = A.iso(now)
        res[pid] = e
    for pid, a in anciens.items():
        if pid in res:
            continue
        fin = A.lire_date(a.get('fin'))
        revu = A.lire_date(a.get('revu_le') or a.get('vu_le'))
        if fin and fin > now and revu and (now - revu).days <= GARDER_JOURS:
            a['hors_listes'] = True
            res[pid] = a
    return res


def appliquer_cache(progs, cache):
    for pid, e in progs.items():
        d = cache.get(pid)
        if d:
            for k, v in d.items():
                if v is not None and k != 'lu_le':
                    e[k] = v
            e['type'] = 'episode' if (e.get('episode') and e.get('serie')) else e['type']


def lire_details(cli, progs, cache, maxi, prioritaires, journal=print):
    a_lire = [pid for pid in prioritaires if pid in progs and pid not in cache and not pid.startswith('RC-')]
    a_lire += [pid for pid in sorted(progs, key=lambda p: progs[p].get('debut') or '', reverse=True)
               if pid not in cache and not pid.startswith('RC-') and pid not in a_lire]
    n = 0
    for pid in a_lire[:maxi]:
        try:
            d = A.details_de_programme(cli.json(f'{A.EMAC}/programs/{pid}/'))
        except A.Refus as e:
            journal('détails %s : %s' % (pid, e))
            if cli.echecs >= 3:
                break
            continue
        if d:
            d['lu_le'] = A.iso()
            cache[pid] = d
            n += 1
    journal('détails lus : %d (restent %d à lire les jours suivants)' % (n, max(0, len(a_lire) - n)))


def lire_images(cli, progs, ids, maxi, journal=print):
    dossier = A.DONNEES + '/images'
    os.makedirs(dossier, exist_ok=True)
    A.proprio_media(dossier)
    n = 0
    for pid in ids:
        e = progs.get(pid)
        if not e or not e.get('image'):
            continue
        f = f'{dossier}/{pid}.jpg'
        if os.path.exists(f):
            e['image_locale'] = f'images/{pid}.jpg'
            continue
        if n >= maxi:
            continue
        try:
            b = cli.brut(e['image'], image=True)
        except A.Refus as ex:
            journal('vignette %s : %s' % (pid, ex))
            continue
        if b[:2] != b'\xff\xd8':
            continue
        with open(f + '.tmp', 'wb') as fh:
            fh.write(b)
        os.chmod(f + '.tmp', 0o644)
        A.proprio_media(f + '.tmp')
        os.replace(f + '.tmp', f)
        e['image_locale'] = f'images/{pid}.jpg'
        n += 1
    # ménage des vignettes de programmes sortis du catalogue (fichiers que ce script a lui-même créés)
    for f in glob.glob(dossier + '/*.jpg'):
        if os.path.basename(f)[:-4] not in progs:
            os.remove(f)
    journal('vignettes : %d nouvelles' % n)


def etats_locaux():
    t = A.lire_json(A.DONNEES + '/telechargements.json', {}) or {}
    res = {}
    for x in t.get('file') or []:
        res[x['id']] = x.get('etat')
    for x in t.get('bibliotheque') or []:
        res[x['id']] = 'telecharge'
    return res


def objet_catalogue(progs, erreurs, cli, now):
    from collections import Counter
    return {'version': 1, 'marqueur': A.MARQUEUR, 'genere': A.iso(now), 'source': 'arte.tv (API publique du site, édition française)',
            'requetes': cli.n, 'erreurs': erreurs[:10], 'nb': len(progs),
            'themes': A.THEMES_LIBELLES,
            'compte': {'par_theme': dict(Counter(e['theme'] for e in progs.values())),
                       'par_type': dict(Counter(e['type'] for e in progs.values())),
                       'vf': sum(1 for e in progs.values() if (e.get('langues') or {}).get('vf')),
                       'telechargeable_app': sum(1 for e in progs.values() if e.get('telechargeable_app') is True),
                       'non_telechargeable_app': sum(1 for e in progs.values() if e.get('telechargeable_app') is False)},
            'programmes': dict(sorted(progs.items(), key=lambda kv: kv[1].get('debut') or '', reverse=True))}


def sauvegarde_avant():
    os.makedirs(A.SAUVE, exist_ok=True)
    for f in (CATALOGUE, PROPOSITIONS):
        dest = A.SAUVE + '/avant-' + os.path.basename(f)
        if os.path.exists(f) and not os.path.exists(dest):
            shutil.copy2(f, dest)


def propositions(appliquer=True, catalogue=None):
    regl = A.reglages()
    catalogue = catalogue or A.lire_json(CATALOGUE, {}) or {}
    gouts_arte = A.lire_json(A.CONFIG + '/gouts.json', {}) or {}
    p = G.calculer(catalogue, gouts_arte, etats_locaux(), regl)
    if appliquer:
        A.ecrire_json(PROPOSITIONS, p)
    return p


def resume_texte(cat, prop=None):
    progs = cat.get('programmes') or {}
    now = A.maintenant()
    fin_proche = [e for e in progs.values() if e.get('fin') and 0 <= (A.lire_date(e['fin']) - now).days <= 21]
    lignes = ['catalogue du %s : %d documentaires (%s) ; types %s ; VF %s ; téléchargeables dans l\'appli ARTE %s ; fin des droits dans 21 j : %d'
              % (cat.get('genere'), len(progs), ', '.join('%s %d' % (k, v) for k, v in sorted((cat.get('compte') or {}).get('par_theme', {}).items())),
                 (cat.get('compte') or {}).get('par_type'), (cat.get('compte') or {}).get('vf'),
                 (cat.get('compte') or {}).get('telechargeable_app'), len(fin_proche))]
    for pid, pr in ((prop or {}).get('profils') or {}).items():
        lignes.append('  %s (%s) : pour toi = %s' % (pid, pr['gouts']['origine'],
                      ' | '.join('%s %d' % ((progs.get(x['id']) or {}).get('titre', x['id'])[:40], x['score']) for x in pr['pour_toi'][:5])))
    return '\n'.join(lignes)


def retour(appliquer):
    dest = A.SAUVE + '/retour-' + time.strftime('%Y%m%d-%H%M%S')
    unites = ['media-arte-catalogue.timer', 'media-arte-catalogue.service']
    print('retour arrière du catalogue ARTE :')
    print('  arrêter et retirer : ' + ', '.join(unites) + ' (et leurs ajustements .d)')
    print('  mettre de côté dans %s : catalogue.json, propositions.json, images/, fiches-cache.json' % dest)
    print('  (la file et les documentaires téléchargés : arte-telecharger.py --retour)')
    if not appliquer:
        print('(simulation : rien fait ; relancer avec --retour --appliquer)')
        return 0
    subprocess.run(['systemctl', 'disable', '--now', 'media-arte-catalogue.timer'], check=False)
    for u in unites:
        for f in ('/etc/systemd/system/' + u, '/etc/systemd/system/' + u + '.d'):
            if os.path.isdir(f):
                shutil.rmtree(f)
            elif os.path.exists(f):
                os.remove(f)
    subprocess.run(['systemctl', 'daemon-reload'], check=False)
    os.makedirs(dest, exist_ok=True)
    for f in (CATALOGUE, PROPOSITIONS, A.DONNEES + '/images', CACHE):
        if os.path.exists(f):
            shutil.move(f, dest + '/' + os.path.basename(f))
    print('fait ; remise en place : copier les fichiers de %s et réinstaller les unités (plan/ARTE-20261224.md § 9)' % dest)
    return 0


def main(a):
    modes = [x for x in a if x in ('--simuler', '--appliquer', '--propositions', '--etat', '--retour')]
    if not modes:
        print(__doc__.split('Usage :')[1].split('Codes')[0], file=sys.stderr)
        return 2
    hors_ligne = a[a.index('--hors-ligne') + 1] if '--hors-ligne' in a else None
    if '--retour' in modes:
        return retour('--appliquer' in a)
    if '--etat' in modes:
        print(resume_texte(A.lire_json(CATALOGUE, {}) or {}, A.lire_json(PROPOSITIONS, {})))
        return 0
    if '--propositions' in modes:
        p = propositions(appliquer='--simuler' not in a)
        print(resume_texte(A.lire_json(CATALOGUE, {}) or {}, p))
        print('propositions ' + ('écrites : ' + PROPOSITIONS if '--simuler' not in a else 'calculées (simulation : rien écrit)'))
        return 0
    appliquer = '--appliquer' in modes
    regl = A.reglages()
    now = A.maintenant()
    cli = A.Client(hors_ligne=hors_ligne, pause=0 if hors_ligne else A.PAUSE_API, pause_image=0 if hors_ligne else A.PAUSE_IMAGE,
                   max_requetes=40 + int(regl['details_max_jour']) + int(regl['images_max_jour']) + 10)
    log = (lambda t: A.journal('catalogue : ' + t, appliquer))
    progs, erreurs = releve_listes(cli, regl, log)
    if len(progs) < 20:
        log('ÉCHEC : seulement %d documentaires relevés (ARTE injoignable ou format changé) ; catalogue précédent gardé. %s'
            % (len(progs), '; '.join(erreurs[:3])))
        return 1
    if not appliquer:
        cache = A.lire_json(CACHE, {}) or {}
        appliquer_cache(progs, cache)
        cat = objet_catalogue(progs, erreurs, cli, now)
        print(resume_texte(cat, G.calculer(cat, A.lire_json(A.CONFIG + '/gouts.json', {}) or {}, etats_locaux(), regl, now)))
        print('(simulation : %d requêtes ; rien écrit ; ni pages « programme » ni vignettes lues)' % cli.n)
        return 0
    sauvegarde_avant()
    ancien = (A.lire_json(CATALOGUE, {}) or {}).get('programmes') or {}
    progs = fusionner(ancien, progs, now)
    cache = A.lire_json(CACHE, {}) or {}
    for pid in list(cache):                       # le cache suit le catalogue
        if pid not in progs and pid not in etats_locaux():
            del cache[pid]
    # propositions provisoires -> détails et vignettes en priorité pour ce qui sera montré
    cat = objet_catalogue(progs, erreurs, cli, now)
    prov = G.calculer(cat, A.lire_json(A.CONFIG + '/gouts.json', {}) or {}, etats_locaux(), regl, now)
    montres = []
    for pr in prov['profils'].values():
        for r in ('pour_toi', 'nouveautes', 'bientot'):
            montres += [x['id'] for x in pr[r] if x['id'] not in montres]
    lire_details(cli, progs, cache, int(regl['details_max_jour']), montres, log)
    A.ecrire_json(CACHE, cache, proprio=False)
    appliquer_cache(progs, cache)
    lire_images(cli, progs, montres, int(regl['images_max_jour']), log)
    cat = objet_catalogue(progs, erreurs, cli, now)
    A.ecrire_json(CATALOGUE, cat)
    p = propositions(True, cat)
    log('écrit : %s (%d documentaires, %d requêtes au total)' % (CATALOGUE, len(progs), cli.n))
    print(resume_texte(cat, p))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
