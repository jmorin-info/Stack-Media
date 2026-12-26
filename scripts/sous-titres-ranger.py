#!/usr/bin/env python3
"""sous-titres-ranger.py (audit langues du 26/12/2026) : RENOMME les sous-titres EXTERNES posés à côté de leur vidéo pour que Kodi
(et le relevé de la station) en reconnaisse la langue. Ne touche à AUCUNE vidéo, ne supprime rien, n'écrase rien, ne déplace rien
hors du dossier de la vidéo.

Convention Kodi 21 (lecture du nom de la fin vers le début) : « <nom de la vidéo>.[<nom libre>.]<langue>[.hi|.sdh|.cc][.forced].<ext> »,
langue en code court (« fr »), comme les sous-titres déjà posés par Bazarr (« .fr.srt », « .fr.hi.srt »).

Cas traités (sous-titres TEXTE seulement : .srt .ass .ssa .vtt ; le contenu est lu pour reconnaître le français) :
  sans-langue  : « <vidéo>.srt », « <vidéo>.hi.srt », « <vidéo>.1.hi.srt » dont le texte est en français
                 -> « <vidéo>.fr.srt », « <vidéo>.fr.hi.srt », « <vidéo>.1.fr.hi.srt » (le n° reste comme nom libre) ;
  langue-mal-ecrite : « .french. », « .francais. », « .vf. », « .vostfr. », « .FR. », « .fre. », « .fra. » -> « .fr. » (si le texte est
                 bien du français) ;
  autre-nom    : sous-titre au nom d'une ANCIENNE version de la vidéo (Sonarr/Radarr ont renommé ou remplacé la vidéo) : rattaché à la
                 seule vidéo du dossier, ou à la vidéo de même SxxEyy ; langue prise du nom, sinon du texte.
Jamais : renommer si la cible existe déjà, si le texte n'est pas reconnu comme français (option --langues fr,en pour l'anglais),
si deux sous-titres visent le même nom, ou si le dossier ne contient pas la vidéo. Les .idx/.sub/.sup (images) ne sont pas lus.

Usage : sous-titres-ranger.py --simuler   [--racine DOSSIER]... [--liste FICHIER] [--json SORTIE] [--langues fr[,en]]
        sous-titres-ranger.py --appliquer [mêmes options]   (écrit le journal avant chaque renommage)
        sous-titres-ranger.py --retour [--lot ID]            (défait le dernier lot, ou le lot ID, d'après le journal)
Racines par défaut : /srv/media/trident/Films, /srv/media/trident/Séries, /srv/media/library/movies, /srv/media/library/tv.
--liste : un chemin de vidéo par ligne (seuls leurs dossiers sont examinés).
Journal : $SOUS_TITRES_RANGER_JOURNAL (défaut /var/lib/autre-service/sauvegardes/sous-titres-ranger/journal.jsonl), une ligne par renommage :
{lot, quand, de, vers, taille, sha256, cas}. Le retour ne défait un renommage que si « vers » existe, a la même empreinte, et que « de »
est libre ; sinon il le signale et passe au suivant.
Effets de bord à connaître : Bazarr relit les sous-titres externes à son prochain balayage (il verra « fr » là où il voyait une langue
inconnue) ; Sonarr/Radarr ne suivent pas ces fichiers renommés comme « fichiers annexes » (pas de suppression automatique lors d'un
remplacement de la vidéo). Kodi : nouvelle langue visible à la prochaine lecture (rien à rescanner)."""
import datetime, hashlib, json, os, re, sys

RACINES = ['/srv/media/trident/Films', '/srv/media/trident/Séries', '/srv/media/library/movies', '/srv/media/library/tv']
JOURNAL = os.environ.get('SOUS_TITRES_RANGER_JOURNAL', '/var/lib/autre-service/sauvegardes/sous-titres-ranger/journal.jsonl')
VIDEOS = ('.mkv', '.mp4', '.avi', '.m4v', '.ts', '.m2ts', '.wmv', '.mov', '.mpg')
TEXTES = ('.srt', '.ass', '.ssa', '.vtt')
DRAPEAUX = ('hi', 'sdh', 'cc', 'forced', 'default')
LANGUES = {'fr': {'fr', 'fre', 'fra', 'french', 'francais', 'français', 'vf', 'vff', 'vostfr', 'stfr'},
           'en': {'en', 'eng', 'english'}}
CONNUES = {'fr', 'fre', 'fra', 'french', 'en', 'eng', 'english', 'ja', 'jpn', 'japanese', 'es', 'spa', 'spanish', 'de', 'ger', 'deu',
           'german', 'it', 'ita', 'italian', 'pt', 'por', 'ar', 'ara', 'nl', 'dut', 'nld', 'ru', 'rus', 'zh', 'chi', 'zho', 'ko', 'kor',
           'pl', 'pol', 'sv', 'swe', 'da', 'dan', 'no', 'nor', 'fi', 'fin', 'tr', 'tur', 'he', 'heb', 'cs', 'cze', 'hu', 'hun', 'el', 'gre',
           'ro', 'rum', 'und'}
MOTS = {'fr': set('le la les de des du un une et est que qui pas je tu il elle nous vous ils ce cette mais pour avec sur dans au aux on '
                  'ne suis es sont avez ai as été fait bien oui non moi toi lui leur mon ma mes ton ta tes son sa ses'.split()),
        'en': set('the and is are you i he she we they it this that not to of in on with for what have has was were be my your his her do '
                  'does did yes no me him them our their there here just'.split())}


def lire(p, n=200000):
    try:
        b = open(p, 'rb').read(n)
    except OSError:
        return ''
    for enc in ('utf-8-sig', 'utf-16', 'cp1252'):
        try:
            t = b.decode(enc)
            if enc != 'utf-16' or t.count('-->'):
                return t
        except UnicodeDecodeError:
            pass
    return b.decode('latin-1', 'replace')


def langue_texte(txt):
    """'fr' | 'en' | None : mots-outils comptés ; au moins 30 et une langue au moins deux fois plus présente que l'autre."""
    txt = re.sub(r'<[^>]+>|\{[^}]*\}', ' ', txt)
    mots = re.findall(r"[a-zàâçéèêëîïôûùüÿœ']+", txt.lower())
    fr = sum(1 for m in mots if m in MOTS['fr'])
    en = sum(1 for m in mots if m in MOTS['en'])
    if fr + en < 30:
        return None
    return 'fr' if fr >= 2 * en else 'en' if en >= 2 * fr else None


def se_de(n):
    m = re.search(r'S(\d{1,3})E(\d{2,4})', n or '', re.I)
    return m and (int(m.group(1)), int(m.group(2)))


def decouper(reste):
    """« 1.fr.hi.srt » -> (noms libres, langue écrite ou None, drapeaux, extension)."""
    parts = reste.split('.')
    ext, toks = '.' + parts[-1], [t for t in parts[:-1] if t]
    drap = []
    while toks and toks[-1].lower() in DRAPEAUX:
        drap.insert(0, toks.pop().lower())
    lang = None
    if toks and (toks[-1].lower() in CONNUES or any(toks[-1].lower() in v for v in LANGUES.values())):
        lang = toks.pop()
    return toks, lang, drap, ext


def code_de(lang):
    l = (lang or '').lower()
    return next((k for k, v in LANGUES.items() if l in v), None)


def propositions(dossier, langues=('fr',), lister=os.listdir):
    """Liste des renommages proposés dans un dossier : [{de, vers, cas, langue_lue, raison}] + refus [{fichier, raison}]."""
    try:
        tout = sorted(lister(dossier))
    except OSError as e:
        return [], [{'fichier': dossier, 'raison': 'dossier illisible (%s)' % type(e).__name__}]
    videos = [os.path.splitext(f)[0] for f in tout if f.lower().endswith(VIDEOS)]
    subs = [f for f in tout if f.lower().endswith(TEXTES)]
    props, refus = [], []
    for f in subs:
        base = max((v for v in videos if f.startswith(v + '.')), key=len, default=None)
        cas = None
        if base is None:
            if not videos:
                continue                                  # pas de vidéo dans le dossier : on ne devine rien
            se = se_de(f)
            cands = [v for v in videos if se and se_de(v) == se] if se else (videos if len(videos) == 1 else [])
            if len(cands) != 1:
                refus.append({'fichier': os.path.join(dossier, f), 'raison': 'vidéo introuvable ou ambiguë (%d candidates)' % len(cands)})
                continue
            base, cas = cands[0], 'autre-nom'
            # ce qui suit l'ancien nom de vidéo : la fin du nom qui ressemble à « .fr.srt », « .hi.srt »...
            m = re.search(r'((?:\.(?:\d+|[a-z]{2,8}))*)(\.[a-z0-9]+)$', f, re.I)
            reste = (m.group(1) + m.group(2))[1:] if m else os.path.splitext(f)[1][1:]
        else:
            reste = f[len(base) + 1:]
        noms, lang, drap, ext = decouper(reste)
        if cas == 'autre-nom':
            noms = [n for n in noms if n.isdigit()]       # d'un ancien nom, on ne garde que le n° éventuel
        code = code_de(lang)
        lue = langue_texte(lire(os.path.join(dossier, f)))
        if lang and not code:
            continue                                      # autre langue écrite (es, de...) : hors sujet
        if code and lang.lower() == code and cas is None:
            continue                                      # déjà conforme (« .fr. », « .en. »)
        if code is None:
            if lue not in langues:
                if lue is None and cas is None and not lang:
                    refus.append({'fichier': os.path.join(dossier, f), 'raison': 'langue du texte non reconnue'})
                continue
            code, cas = lue, cas or 'sans-langue'
        else:
            if lue and lue != code:
                refus.append({'fichier': os.path.join(dossier, f), 'raison': 'nom « %s » mais texte en %s' % (lang, lue)})
                continue
            if code not in langues:
                continue
            cas = cas or 'langue-mal-ecrite'
        cible = '.'.join([base] + noms + [code] + drap) + ext
        if cible == f:
            continue
        props.append({'de': os.path.join(dossier, f), 'vers': os.path.join(dossier, cible), 'cas': cas, 'langue_lue': lue})
    # garde-fous : cible déjà présente, ou visée deux fois
    vus, ok = {}, []
    for p in props:
        vus.setdefault(p['vers'], []).append(p)
    for cible, ps in vus.items():
        if len(ps) > 1:
            refus += [{'fichier': p['de'], 'raison': 'plusieurs sous-titres visent %s' % os.path.basename(cible)} for p in ps]
        elif os.path.basename(cible) in tout:
            refus.append({'fichier': ps[0]['de'], 'raison': 'la cible existe déjà : %s' % os.path.basename(cible)})
        else:
            ok.append(ps[0])
    return ok, refus


def dossiers(racines, liste):
    if liste:
        vus = []
        for l in open(liste, encoding='utf-8'):
            d = os.path.dirname(l.strip())
            if d and d not in vus:
                vus.append(d)
        return vus
    out = []
    for r in racines:
        for d, ds, fs in os.walk(r):
            ds[:] = [x for x in ds if not x.startswith(('.', '$')) and x != 'System Volume Information']
            if any(f.lower().endswith(TEXTES) for f in fs):
                out.append(d)
    return out


def empreinte(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def lire_journal():
    try:
        return [json.loads(l) for l in open(JOURNAL, encoding='utf-8') if l.strip()]
    except OSError:
        return []


def retour(lot=None):
    j = lire_journal()
    faits = [x for x in j if x.get('sens', 'aller') == 'aller']
    defaits = {(x['lot'], x['vers']) for x in j if x.get('sens') == 'retour'}
    if not faits:
        print('journal vide : rien à défaire'); return 0
    lot = lot or faits[-1]['lot']
    a_defaire = [x for x in faits if x['lot'] == lot and (lot, x['vers']) not in defaits]
    n = e = 0
    os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
    with open(JOURNAL, 'a', encoding='utf-8') as jf:
        for x in reversed(a_defaire):
            if not os.path.exists(x['vers']):
                print('ABSENT  %s' % x['vers']); e += 1; continue
            if os.path.exists(x['de']):
                print('OCCUPÉ  %s' % x['de']); e += 1; continue
            if empreinte(x['vers']) != x['sha256']:
                print('MODIFIÉ %s (contenu changé depuis le renommage : laissé)' % x['vers']); e += 1; continue
            os.rename(x['vers'], x['de'])
            jf.write(json.dumps({'lot': lot, 'sens': 'retour', 'quand': datetime.datetime.now().isoformat(timespec='seconds'),
                                 'de': x['vers'], 'vers': x['de']}, ensure_ascii=False) + '\n')
            jf.flush(); n += 1
    print('lot %s : %d renommage(s) défait(s), %d laissé(s)' % (lot, n, e))
    return 0 if not e else 1


def main(a):
    modes = [m for m in ('--simuler', '--appliquer', '--retour') if m in a]
    if len(modes) != 1:
        print(__doc__); return 2
    val = lambda o: [a[i + 1] for i, x in enumerate(a) if x == o and i + 1 < len(a)]
    if modes[0] == '--retour':
        return retour((val('--lot') or [None])[0])
    langues = tuple((val('--langues') or ['fr'])[0].split(','))
    racines = val('--racine') or RACINES
    liste = (val('--liste') or [None])[0]
    props, refus = [], []
    for d in dossiers(racines, liste):
        p, r = propositions(d, langues)
        props += p; refus += r
    par_cas = {}
    for p in props:
        par_cas[p['cas']] = par_cas.get(p['cas'], 0) + 1
    for p in props:
        print('%-18s %s\n%-18s -> %s' % (p['cas'], p['de'], '', os.path.basename(p['vers'])))
    for r in refus:
        print('LAISSÉ %s : %s' % (r['fichier'], r['raison']))
    print('=> %d renommage(s) proposé(s) %s ; %d laissé(s)' % (len(props), json.dumps(par_cas, ensure_ascii=False), len(refus)))
    if val('--json'):
        json.dump({'genere': datetime.datetime.now().isoformat(timespec='seconds'), 'propositions': props, 'laisses': refus},
                  open(val('--json')[0], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if modes[0] == '--simuler':
        print('(simulation : rien n\'est renommé)')
        return 0
    lot = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
    n = 0
    with open(JOURNAL, 'a', encoding='utf-8') as jf:
        for p in props:
            if os.path.exists(p['vers']) or not os.path.exists(p['de']):
                print('SAUTÉ %s (état changé depuis le calcul)' % p['de']); continue
            jf.write(json.dumps({'lot': lot, 'sens': 'aller', 'quand': datetime.datetime.now().isoformat(timespec='seconds'), 'de': p['de'],
                                 'vers': p['vers'], 'taille': os.path.getsize(p['de']), 'sha256': empreinte(p['de']), 'cas': p['cas']},
                                ensure_ascii=False) + '\n')
            jf.flush()
            os.rename(p['de'], p['vers'])
            n += 1
    print('lot %s : %d renommage(s) ; retour : %s --retour --lot %s' % (lot, n, os.path.abspath(__file__), lot))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
