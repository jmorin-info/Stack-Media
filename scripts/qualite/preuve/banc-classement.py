#!/usr/bin/env python3
"""Banc de classement (qualite-preuve-20261223) : les noms de banc_noms.py sont analysés par le moteur de Radarr / Sonarr lui-même
(GET /api/v3/parse : aucune recherche d'indexeur, aucune écriture) ; le classement que Radarr / Sonarr en tirent pour chaque profil
(rang de qualité dans le profil, puis score des formats personnalisés, rejet sous le score minimum) est comparé à l'ordre voulu.

Usage (lecture seule partout) :
  python3 -I banc-classement.py --simuler            rejoue le banc, écrit le rapport dans config/qualite/preuve/banc-dernier.{json,md}
  python3 -I banc-classement.py --verifier-reference contrôle que reference.py reproduit l'ordre écrit à la main (sans Radarr/Sonarr)
  python3 -I banc-classement.py --nuit               comme --simuler, code de sortie 1 si une inversion NOUVELLE apparaît (tâche media-qualite-preuve)
  python3 -I banc-classement.py --simuler --figer    idem, et fige les analyses de Radarr / Sonarr dans banc-instantane.json (à côté du script)
  python3 -I banc-classement.py --hors-ligne         SANS RÉSEAU (tests de nuit) : référence + classement des scripts de remplacement
                                                     (qualite_lib) sur les analyses figées ; sortie 1 si inversion ou refus manqué
Paires comptées : pour deux noms rangés a avant b, avec une référence strictement différente :
  ok (a classé devant b), inversion (b devant a, ou a rejeté et b accepté), non départagé (même rang de qualité et même score),
  plafond (a non autorisé par le profil alors que b l'est : la montée est bloquée par le profil), refus manqué (nom à refuser accepté),
  arbitrage (a meilleur techniquement, b meilleur en langue : compté à part, décision de jmorin)."""
import json, os, sys, urllib.parse
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.dirname(ICI))
import reference as REF          # noqa: E402
import banc_noms                 # noqa: E402

SORTIE = '/srv/media-stack/config/qualite/preuve'
FIGE_COURANT = {}
INSTANTANE = os.path.join(ICI, 'banc-instantane.json')


def noms_du_groupe(g):
    out = []
    for x in g['noms']:
        if isinstance(x, tuple):
            nom, extra = x
            out.append({'nom': nom, 'refus': extra == 'refus', 'taille': extra if isinstance(extra, (int, float)) else 0})
        else:
            out.append({'nom': x, 'refus': False, 'taille': 0})
    return out


def verifier_reference():
    """L'ordre écrit à la main doit être reproduit par la référence (clé décroissante ou égale)."""
    erreurs = 0
    for g in banc_noms.GROUPES:
        prec = None
        for n in noms_du_groupe(g):
            a = REF.analyser(n['nom'], g['type'], taille=n['taille'])
            if n['refus'] != bool(a['refus']):
                print(f"[{g['id']}] refus attendu={n['refus']} référence={a['refus']} : {n['nom']}"); erreurs += 1
            if not n['refus'] and prec and a['cle'] > prec['cle']:
                print(f"[{g['id']}] ordre écrit contredit par la référence : {n['nom']} ({a['libelle']}) > {prec['nom']} ({prec['libelle']})")
                erreurs += 1
            if not n['refus']:
                prec = dict(a, nom=n['nom'])
    print(f'référence : {erreurs} écart(s)')
    return erreurs


class Moteur:
    def __init__(self, service):
        import qualite_lib as Q
        self.service = service
        self.api = Q.Arr(service)
        self.cf = {c['id']: c['name'] for c in self.api('GET', '/customformat')}
        self.profils = {p['id']: p for p in self.api('GET', '/qualityprofile')}
        self.orig = {}

    def rangs(self, pid):
        """quality id -> rang (plus grand = meilleur ; les qualités d'un même groupe partagent le rang) ; seules les autorisées."""
        r = {}
        for i, it in enumerate(self.profils[pid]['items']):
            if not it.get('allowed'):
                continue
            if it.get('items'):
                for s in it['items']:
                    r[s['quality']['id']] = i
            else:
                r[it['quality']['id']] = i
        return r

    def analyser(self, nom):
        p = self.api('GET', '/parse?title=' + urllib.parse.quote(nom))
        info = p.get('parsedMovieInfo') or p.get('parsedEpisodeInfo') or {}
        q = (info.get('quality') or {}).get('quality') or {}
        lang = [l['name'] for l in (p.get('languages') or info.get('languages') or [])]
        cible = p.get('movie') or p.get('series') or {}
        self.orig[nom] = (cible.get('originalLanguage') or {}).get('name') or 'English'
        formats = [c['id'] for c in p.get('customFormats') or []]
        # /parse n'a pas le contexte de l'indexeur : C411 et TorrentLeech déclarent « MULTi = Original + Français » (multiLanguages
        # [-2, 2] dans Radarr/Sonarr). On déplie donc MULTi comme le ferait une vraie recherche : « Original + French » au lieu de
        # « Not Original » (émulation documentée ; les épreuves de bout en bout, elles, voient les vraies réponses des indexeurs).
        if REF.R_MULTI.search(nom) and cible:
            par_nom = {v: k for k, v in self.cf.items()}
            orig = (cible.get('originalLanguage') or {}).get('name')
            if orig and orig not in lang:
                lang = [orig] + [l for l in lang if l != 'Unknown']
            formats = [f for f in formats if self.cf.get(f) not in ('Language: Not Original', 'Language: Not French')]
            if 'Language: Original + French' in par_nom and par_nom['Language: Original + French'] not in formats:
                formats.append(par_nom['Language: Original + French'])
        res = {'qualite_id': q.get('id'), 'qualite': q.get('name'), 'resolution': q.get('resolution') or 0, 'formats': formats,
               'formats_noms': sorted(self.cf.get(c, '?') for c in formats), 'langues': lang,
               'titre_trouve': cible.get('title')}
        if self.service == 'radarr':
            FIGE_COURANT[nom] = dict(res, orig=self.orig[nom])
        return res

    def evaluer(self, a, pid):
        if pid == 'audit':
            import qualite_lib as Q
            r = {'title': a['nom'], 'quality': {'quality': {'name': a['qualite'] or 'Unknown', 'resolution': a['resolution']}}}
            tier, _ = Q.tier_release(r)
            film = {'originalLanguage': {'name': self.orig.get(a['nom'], 'English')}, 'genres': []}
            rr = dict(r, languages=[{'name': l} for l in a['langues']])
            lang = Q.preference_langue(film, rr) if hasattr(Q, 'preference_langue') else 0
            # reprises-indexeur-20261225 : même clé que qualite_lib.candidats, doublage compris (VF2 > VFF > VF > VFQ, à qualité égale)
            dbl = Q.cle_doublage(rr) if hasattr(Q, 'cle_doublage') else 0
            cle = (tier, Q.rang_audio_release(a['nom']), lang, dbl)
            # mêmes filtres que qualite_lib.candidats : qualités exclues et formats proscrits (noms des formats de Radarr)
            rejete = (a['qualite'] or 'Unknown') in ('Unknown', 'BR-DISK', 'Raw-HD', 'HDTV-2160p', 'DVD-R') or bool(set(a['formats_noms']) & Q.PROSCRITS) \
                or (hasattr(Q, 'est_allegee') and Q.est_allegee(a['nom']))
            return {'autorise': True, 'rang': cle, 'score': cle, 'rejete': rejete, 'motif': 'proscrit' if rejete else ''}
        prof = self.profils[pid]
        scores = {f['format']: f['score'] for f in prof['formatItems']}
        score = sum(scores.get(i, 0) for i in a['formats'])
        rang = self.rangs(pid).get(a['qualite_id'])
        autorise = rang is not None
        rejete = (not autorise) or score < prof['minFormatScore']
        return {'autorise': autorise, 'rang': rang if autorise else -1, 'score': score, 'rejete': rejete,
                'motif': ('qualité non autorisée' if not autorise else (f'score {score} < minimum {prof["minFormatScore"]}' if rejete else ''))}


class MoteurFige(Moteur):
    """Analyses de Radarr / Sonarr figées (banc-instantane.json) : aucun réseau ; seul le pseudo-profil « audit » est évalué."""
    def __init__(self, service, fige):
        self.service, self.fige, self.cf, self.profils = service, fige, {}, {}
        self.orig = {n: v['orig'] for n, v in fige.items()}

    def analyser(self, nom):
        return {k: v for k, v in self.fige[nom].items() if k != 'orig'}


def jouer(fige=None):
    moteurs = {}
    resultats = []
    totaux = {'paires': 0, 'ok': 0, 'inversion': 0, 'non_departage': 0, 'plafond': 0, 'refus_manque': 0, 'refus_ok': 0,
              'arbitrage': 0, 'arbitrage_qualite_d_abord': 0, 'noms': 0}
    for g in banc_noms.GROUPES:
        m = moteurs.setdefault(g['service'], MoteurFige(g['service'], fige) if fige is not None else Moteur(g['service']))
        if fige is not None and g['service'] != 'radarr':
            continue
        noms = noms_du_groupe(g)
        for n in noms:
            n['arr'] = m.analyser(n['nom'])
            n['arr']['nom'] = n['nom']
            n['ref'] = REF.analyser(n['nom'], g['type'], n['arr']['langues'], n['taille'])
            totaux['noms'] += 1
        for pid in list(g['profils']) + (['audit'] if g['service'] == 'radarr' else []):
            if pid != 'audit' and pid not in m.profils:
                continue
            ev = [m.evaluer(n['arr'], pid) for n in noms]
            lignes = []
            for i, n in enumerate(noms):
                e = ev[i]
                if n['refus']:
                    k = 'refus_ok' if e['rejete'] else 'refus_manque'
                    totaux[k] += 1
                    lignes.append({'type': k, 'a': n['nom'], 'detail': e})
            valides = [i for i, n in enumerate(noms) if not n['refus']]
            for x in range(len(valides)):
                for y in range(x + 1, len(valides)):
                    i, j = valides[x], valides[y]
                    a, b, ea, eb = noms[i], noms[j], ev[i], ev[j]
                    if a['ref']['cle'] == b['ref']['cle']:
                        continue
                    if a['ref']['cle'] < b['ref']['cle']:          # l'ordre écrit est contredit par la référence : on suit la référence
                        a, b, ea, eb = b, a, eb, ea
                    dim = REF.premiere_difference(a['ref'], b['ref'])
                    arbitrage = dim in ('résolution', 'remux', 'image', 'source', 'son (classe)') and \
                        REF.langue(b['nom'], g['type'], b['arr']['langues'])[0] > REF.langue(a['nom'], g['type'], a['arr']['langues'])[0]
                    if not ea['autorise'] and eb['autorise']:
                        t = 'plafond'
                    elif not ea['autorise'] and not eb['autorise']:
                        continue
                    elif ea['rejete'] and not eb['rejete']:
                        t = 'inversion'
                    elif ea['rejete'] and eb['rejete']:
                        continue
                    elif eb['rejete']:
                        t = 'ok'
                    else:
                        ka, kb = (ea['rang'], ea['score']), (eb['rang'], eb['score'])
                        t = 'ok' if ka > kb else ('non_departage' if ka == kb else 'inversion')
                    if arbitrage:
                        totaux['arbitrage'] += 1
                        if t == 'ok':
                            totaux['arbitrage_qualite_d_abord'] += 1
                        lignes.append({'type': 'arbitrage', 'resultat': t, 'a': a['nom'], 'b': b['nom'], 'dimension': dim,
                                       'sa': ea, 'sb': eb})
                        continue
                    totaux['paires'] += 1
                    totaux[t] += 1
                    if t != 'ok':
                        lignes.append({'type': t, 'a': a['nom'], 'b': b['nom'], 'dimension': dim, 'sa': ea, 'sb': eb,
                                       'ref_a': a['ref']['libelle'], 'ref_b': b['ref']['libelle'],
                                       'formats_a': a['arr']['formats_noms'], 'formats_b': b['arr']['formats_noms']})
            ordre_arr = sorted(range(len(noms)), key=lambda i: (not ev[i]['rejete'], ev[i]['rang'], ev[i]['score']), reverse=True)
            resultats.append({'groupe': g['id'], 'service': g['service'], 'profil': pid, 'profil_nom': m.profils[pid]['name'] if pid != 'audit' else 'classement des scripts de remplacement (qualite_lib)',
                              'titre_trouve': {n['arr']['titre_trouve'] for n in noms} != {None},
                              'noms': [{'nom': n['nom'], 'ref': n['ref']['libelle'], 'qualite_arr': n['arr']['qualite'],
                                        'langues_arr': n['arr']['langues'], 'formats': n['arr']['formats_noms'], **ev[i]}
                                       for i, n in enumerate(noms)],
                              'ordre_arr': ordre_arr, 'ecarts': lignes})
    return totaux, resultats


def rapport_md(totaux, resultats):
    t = totaux
    L = [f"# Banc de classement : {t['ok']} paires sur {t['paires']} dans le bon ordre ({t['noms']} noms)", '',
         f"- inversions : **{t['inversion']}** ; non départagées : {t['non_departage']} ; plafonds de profil : {t['plafond']}",
         f"- refus attendus : {t['refus_ok']} rejetés, **{t['refus_manque']} acceptés à tort**",
         f"- arbitrages langue / qualité (décision de jmorin, non comptés) : {t['arbitrage']} (dont {t['arbitrage_qualite_d_abord']} où la qualité passe d'abord, comme le disent les guides)", '']
    for r in resultats:
        ec = [e for e in r['ecarts'] if e['type'] not in ('refus_ok',)]
        L.append(f"## {r['groupe']} : {r['service']} profil {r['profil']} « {r['profil_nom']} » ({len([e for e in ec if e['type'] in ('inversion', 'non_departage', 'refus_manque')])} défaut(s))")
        if not r['titre_trouve']:
            L.append('- attention : titre non reconnu par le moteur (langue originale inconnue)')
        L.append('')
        L.append('| ordre voulu | référence | qualité Arr | score | décision Arr |')
        L.append('|---|---|---|---|---|')
        rang_arr = {i: k for k, i in enumerate(r['ordre_arr'])}
        for i, n in enumerate(r['noms']):
            L.append(f"| {i + 1}. `{n['nom']}` | {n['ref']} | {n['qualite_arr']} | {n['score']} | {'rejeté (' + n['motif'] + ')' if n['rejete'] else 'rang ' + str(rang_arr[i] + 1)} |")
        for e in ec:
            if e['type'] == 'arbitrage':
                L.append(f"- arbitrage ({e['dimension']}, résultat {e['resultat']}) : `{e['a']}` / `{e['b']}`")
            elif e['type'] == 'refus_manque':
                L.append(f"- **refus manqué** : `{e['a']}` (score {e['detail']['score']})")
            else:
                L.append(f"- **{e['type']}** ({e['dimension']}) : `{e['a']}` ({e['sa']['score']}) devrait passer devant `{e['b']}` ({e['sb']['score']})")
        L.append('')
    return '\n'.join(L) + '\n'


def banc_fichiers():
    """home-cinema-v2-20261224 : banc des FICHIERS (règles de la vague 2, cas de non-régression) ; -> nombre de défauts."""
    import qualite_lib as Q
    import banc_fichiers as BF
    n, defauts = BF.jouer(Q)
    print(f"banc des fichiers (vague 2) : {n - len(defauts)} vérifications sur {n} tenues, {len(defauts)} défaut(s)")
    for d in defauts[:30]:
        print('  ', d)
    return len(defauts)


def principal():
    if '--verifier-reference' in sys.argv:
        sys.exit(1 if verifier_reference() else 0)
    if '--hors-ligne' in sys.argv:
        if verifier_reference():
            sys.exit(1)
        try:
            fige = json.load(open(INSTANTANE))
        except (OSError, ValueError):
            print('pas d\'analyses figées : seul le contrôle de la référence a été fait'); sys.exit(0)
        manquants = [n['nom'] for g in banc_noms.GROUPES if g['service'] == 'radarr' for n in noms_du_groupe(g) if n['nom'] not in fige]
        if manquants:
            print(f'{len(manquants)} nom(s) du banc sans analyse figée (relancer --simuler --figer) : {manquants[:3]}'); sys.exit(1)
        totaux, resultats = jouer(fige)
        defauts = [(r['groupe'], e['type'], e.get('a'), e.get('b')) for r in resultats for e in r['ecarts'] if e['type'] in ('inversion', 'refus_manque')]
        print(f"scripts de remplacement : {totaux['ok']} paires sur {totaux['paires']} dans l'ordre, {len(defauts)} défaut(s)")
        for d in defauts[:20]:
            print('  ', d)
        sys.exit(1 if (defauts or banc_fichiers()) else 0)
    if not any(a in sys.argv for a in ('--simuler', '--nuit')):
        print(__doc__); sys.exit(2)
    if verifier_reference():
        print('la référence ne reproduit pas l\'ordre écrit : banc invalide'); sys.exit(3)
    if banc_fichiers():
        print('banc des fichiers en défaut'); sys.exit(3)
    totaux, resultats = jouer()
    os.makedirs(SORTIE, exist_ok=True)
    if '--figer' in sys.argv:
        json.dump(FIGE_COURANT, open(INSTANTANE, 'w'), ensure_ascii=False, indent=1, sort_keys=True)
        print(f'{len(FIGE_COURANT)} analyses figées dans {INSTANTANE}')
    precedent = {}
    try:
        precedent = json.load(open(SORTIE + '/banc-dernier.json'))
    except (OSError, ValueError):
        pass
    sig = lambda res: {(r['groupe'], r['profil'], e['type'], e.get('a'), e.get('b')) for r in res for e in r['ecarts']
                       if e['type'] in ('inversion', 'non_departage', 'refus_manque')}
    nouveaux = sig(resultats) - sig(precedent.get('resultats', []))
    json.dump({'totaux': totaux, 'resultats': resultats}, open(SORTIE + '/banc-dernier.json.tmp', 'w'), ensure_ascii=False, indent=1, default=list)
    os.replace(SORTIE + '/banc-dernier.json.tmp', SORTIE + '/banc-dernier.json')
    with open(SORTIE + '/banc-dernier.md', 'w') as f:
        f.write(rapport_md(totaux, resultats))
    print(json.dumps(totaux, ensure_ascii=False))
    if nouveaux:
        print(f'{len(nouveaux)} défaut(s) NOUVEAU(X) depuis le dernier passage')
        for n in sorted(nouveaux, key=str)[:20]:
            print('  ', n)
    if '--nuit' in sys.argv and nouveaux and precedent:
        sys.exit(1)


if __name__ == '__main__':
    principal()
