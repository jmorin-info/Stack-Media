#!/usr/bin/env python3
"""Liste des fichiers RÉELS dont l'étiquette de langue audio est fausse ou absente, d'après le fichier d'état de l'écoute
(chantier bazarr-etiquettes-20261223). LECTURE SEULE : ne modifie aucun fichier vidéo, n'interroge ni Kodi ni la box.

Ce que la correction changerait à l'écran (estimation, réglages de Language Preference Manager tels que copiés dans
scripts/tests/lpm-logique/settings.xml ; la box n'est pas interrogée) :
  - audio : LPM préfère la langue d'origine, sinon eng > jpn > kor > chi > ita > spa > ger > por > rus > fre (animation : jpn > eng > fre) ;
    une piste sans étiquette (und) ne peut pas être choisie par sa langue ;
  - sous-titres : audio « fre » -> aucun sous-titre (sauf FR forcés) ; toute autre langue, ou « und » -> ST FR, sinon EN.
usage : python3 -I etiquettes.py sortie.md"""
import collections, json, os, sys

sys.path.insert(0, '/srv/media-stack/scripts')
sys.dont_write_bytecode = True
import importlib.util  # noqa: E402
import langues_entendues as LE  # noqa: E402

_s = importlib.util.spec_from_file_location('ecoute_langues', '/srv/media-stack/scripts/ecoute-langues.py')
EC = importlib.util.module_from_spec(_s)
_s.loader.exec_module(EC)
ORDRE = 'eng jpn kor chi ita spa ger por rus fre'.split()
NOMS = {'fre': 'français', 'eng': 'anglais', 'jpn': 'japonais', 'spa': 'espagnol', 'ger': 'allemand', 'ita': 'italien', 'dan': 'danois',
        'und': 'sans langue', 'cze': 'tchèque', 'kor': 'coréen', 'chi': 'chinois', 'rus': 'russe', 'por': 'portugais', 'dut': 'néerlandais'}


def nom(lg):
    return NOMS.get(lg, lg)


def choix_audio(langues, anime=False):
    """Index de la piste que LPM choisirait (liste des langues des pistes, dans l'ordre) ; None si rien ne correspond (Kodi garde la piste par défaut).
    anime : ordre de l'animation (jpn > eng > fre)."""
    for lg in (['jpn', 'eng', 'fre'] if anime else ORDRE):
        if lg in langues:
            return langues.index(lg)
    return None


def soustitres(lg):
    return 'aucun sous-titre (FR forcés seulement)' if lg == 'fre' else 'ST FR (sinon EN) affichés'


def effet(pistes):
    """Texte : ce que la correction changerait dans Kodi."""
    av = [LE.code3(p.get('etiquette')) or 'und' for p in pistes]
    av = ['und' if x in LE.NON_ETIQUETEE else x for x in av]
    ap = [LE.code3(p['langue']) if (p.get('confiance') == 'haute' and p.get('langue')) else av[i] for i, p in enumerate(pistes)]
    out = []
    if len(pistes) > 1:
        anime = 'jpn' in ap                       # une piste japonaise entendue : on suppose un animé (règle LPM de l'animation)
        a, b = choix_audio(av, anime), choix_audio(ap, anime)
        if a != b:
            out.append('piste audio choisie : %s -> %s' % ('piste par défaut' if a is None else 'n°%d (%s entendu)' % (a, nom(ap[a])),
                                                             'piste par défaut' if b is None else 'n°%d (%s)' % (b, nom(ap[b]))))
        else:
            out.append('même piste audio')
        i = b if b is not None else 0
    else:
        i = 0
    s_av, s_ap = soustitres(av[i]), soustitres(ap[i])
    out.append('sous-titres : %s' % (('%s -> %s' % (s_av, s_ap)) if s_av != s_ap else 'inchangés'))
    return ' ; '.join(out)


def main():
    sortie = sys.argv[1]
    etat = LE.charger()
    fausses, absentes, ignorees = [], collections.defaultdict(list), 0
    for ch, e in sorted(etat.items()):
        ps = e.get('pistes') or []
        if not EC.fichier_reel(ch):
            ignorees += 1
            continue
        if e.get('taille') and EC.vers_hote(ch):
            try:
                if os.path.getsize(EC.vers_hote(ch)) != int(e['taille']):
                    continue                     # fichier changé depuis l'écoute
            except OSError:
                continue
        verdicts = [LE.etiquette_fausse(p) for p in ps]
        if 'fausse' in verdicts:
            fausses.append((e, ch, ps))
        elif 'absente' in verdicts:
            cle = (e.get('type'), e.get('titre') if e.get('type') == 'film' else (e.get('titre') or '').rsplit(' ', 1)[0] + ' ' + (
                (e.get('titre') or '').rsplit(' ', 1)[-1][:3]))
            absentes[cle].append((e, ch, ps))
    L = []
    L.append('# Étiquettes de langue audio fausses ou absentes dans les fichiers (23/12/2026, chantier bazarr-etiquettes-20261223)\n')
    L.append('> Produit par `scripts/qualite/bazarr-etiquettes-20261223/etiquettes.py` à partir du fichier d\'état de l\'écoute '
             '(`sauvegardes/ecoute-langues/langues-entendues.json`). **Aucun fichier vidéo n\'a été modifié** (ni mkvpropedit, ni remux, ni '
             'réencodage) : c\'est à jmorin de décider. Fichiers réels seulement (Trident) : les liens vers le débrideur ne sont pas écoutés. '
             'Seules les écoutes de **confiance haute** (au moins 3 extraits parlés, au moins 3 sur 4 d\'accord) sont retenues ; '
             'un fichier pas encore écouté n\'apparaît pas (la liste s\'allonge avec l\'écoute quotidienne).\n')
    L.append('Effet à l\'écran : estimation d\'après les réglages de Language Preference Manager (LPM) copiés dans '
             '`scripts/tests/lpm-logique/settings.xml` (VO d\'abord, puis anglais … français ; audio français = pas de sous-titres sauf '
             'forcés ; autre langue ou sans langue = ST FR, sinon EN). La box n\'a pas été interrogée.\n')
    n_abs = sum(len(v) for v in absentes.values())
    L.append('## Résumé\n')
    L.append('| | Fichiers |\n|---|---|')
    L.append('| Étiquette **fausse** (la piste dit une langue, on en entend une autre) | %d |' % len(fausses))
    L.append('| Étiquette **absente** (piste « und » ou sans langue, langue entendue sûre) | %d (%d titres / saisons) |' % (n_abs, len(absentes)))
    L.append('| Écoutes hors fichiers réels (liens du débrideur, non comptées) | %d |\n' % ignorees)
    L.append('## 1. Étiquettes fausses\n')
    if fausses:
        L.append('| Titre | Fichier | Pistes : étiquette -> entendu (accord) | Ce que la correction changerait dans Kodi |\n|---|---|---|---|')
        for e, ch, ps in sorted(fausses, key=lambda x: (x[0].get('titre') or '')):
            pp = ', '.join('n°%d %s -> %s (%s)' % (p['n'], p.get('etiquette'), nom(LE.code3(p.get('langue'))) if p.get('langue') else '?', p.get('accord', '-'))
                           for p in ps if not p.get('ignoree'))
            L.append('| %s | `%s` | %s | %s |' % (e.get('titre'), os.path.basename(ch), pp, effet([p for p in ps if not p.get('ignoree')])))
    else:
        L.append('Aucune.')
    L.append('\n## 2. Étiquettes absentes (par titre ou saison)\n')
    L.append('Un .avi ne porte pas de langue par piste : la seule correction serait de changer de conteneur (remux), refusé. '
             'Un .mkv / .mp4 pourrait recevoir l\'étiquette sans réencodage (mkvpropedit modifie l\'en-tête du fichier : c\'est quand même une modification).\n')
    L.append('| Titre / saison | Fichiers | Conteneurs | Langue entendue | Ce que la correction changerait dans Kodi |\n|---|---|---|---|---|')
    for (typ, t), xs in sorted(absentes.items(), key=lambda x: str(x[0][1])):
        ext = collections.Counter(os.path.splitext(ch)[1].lower() for _, ch, _ in xs)
        lg = collections.Counter(nom(LE.code3(p['langue'])) for _, _, ps in xs for p in ps if p.get('confiance') == 'haute' and p.get('langue'))
        ef = collections.Counter(effet([p for p in ps if not p.get('ignoree')]) for _, _, ps in xs)
        L.append('| %s | %d | %s | %s | %s |' % (t, len(xs), ', '.join('%s %d' % (k, v) for k, v in ext.most_common()),
                                                 ', '.join('%s %d' % (k, v) for k, v in lg.most_common()), ' / '.join(k for k, _ in ef.most_common(2))))
    L.append('\n## 3. À décider par jmorin\n')
    L.append('- **Ne rien changer aux fichiers** (situation actuelle) : la station corrige déjà la langue là où elle la lit (profils Bazarr, table '
             'des pistes, remplacements de langue) ; seul Kodi garde l\'erreur à l\'écran (colonne « Ce que la correction changerait »).')
    L.append('- **Corriger l\'étiquette des seuls .mkv / .mp4 à étiquette fausse**, sans réencodage (en-tête du fichier modifié, image et son '
             'identiques) : c\'est une modification du fichier, donc à accorder explicitement (non fait).')
    L.append('- **Remplacer par une version bien étiquetée** (chantier des remplacements de langue) : déjà prévu pour une partie des VF seules.')
    with open(sortie, 'w', encoding='utf-8') as f:
        f.write('\n'.join(L) + '\n')
    print('%d étiquette(s) fausse(s), %d absente(s) (%d titres/saisons) -> %s' % (len(fausses), n_abs, len(absentes), sortie))


if __name__ == '__main__':
    main()
