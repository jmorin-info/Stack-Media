# -*- coding: utf-8 -*-
"""TMDBH-FR (20/12/2026) : francisation de l'affichage des propriétés de TMDb Helper (langues, récompenses OMDb, montants).
Module déposé dans resources/tmdbhelper/lib/addon/fr_format.py de plugin.video.themoviedb.helper et appelé aux 3 points où TMDb Helper
publie ses propriétés (fiche de la bibliothèque : monitor/common.py ; rangées : items/listitem.py ; notes et récompenses : monitor/listitemfinaliser.py).
Les valeurs stockées dans la base de TMDb Helper ne sont pas modifiées : seul l'affichage change ; une valeur déjà française ou inconnue passe inchangée."""
import re

# Langues : code ISO 639-1 (et quelques codes TMDb : cn, xx) et nom anglais -> nom français
_L = [
    ('aa', 'Afar', 'afar'), ('ab', 'Abkhazian', 'abkhaze'), ('ae', 'Avestan', 'avestique'), ('af', 'Afrikaans', 'afrikaans'),
    ('ak', 'Akan', 'akan'), ('am', 'Amharic', 'amharique'), ('an', 'Aragonese', 'aragonais'), ('ar', 'Arabic', 'arabe'),
    ('as', 'Assamese', 'assamais'), ('av', 'Avaric', 'avar'), ('ay', 'Aymara', 'aymara'), ('az', 'Azerbaijani', 'azéri'),
    ('ba', 'Bashkir', 'bachkir'), ('be', 'Belarusian', 'biélorusse'), ('bg', 'Bulgarian', 'bulgare'), ('bi', 'Bislama', 'bichelamar'),
    ('bm', 'Bambara', 'bambara'), ('bn', 'Bengali', 'bengali'), ('bo', 'Tibetan', 'tibétain'), ('br', 'Breton', 'breton'),
    ('bs', 'Bosnian', 'bosnien'), ('ca', 'Catalan', 'catalan'), ('ce', 'Chechen', 'tchétchène'), ('ch', 'Chamorro', 'chamorro'),
    ('co', 'Corsican', 'corse'), ('cr', 'Cree', 'cree'), ('cs', 'Czech', 'tchèque'), ('cu', 'Church Slavic', 'vieux-slave'),
    ('cv', 'Chuvash', 'tchouvache'), ('cy', 'Welsh', 'gallois'), ('da', 'Danish', 'danois'), ('de', 'German', 'allemand'),
    ('dv', 'Divehi', 'maldivien'), ('dz', 'Dzongkha', 'dzongkha'), ('ee', 'Ewe', 'éwé'), ('el', 'Greek', 'grec'),
    ('en', 'English', 'anglais'), ('eo', 'Esperanto', 'espéranto'), ('es', 'Spanish', 'espagnol'), ('et', 'Estonian', 'estonien'),
    ('eu', 'Basque', 'basque'), ('fa', 'Persian', 'persan'), ('ff', 'Fulah', 'peul'), ('fi', 'Finnish', 'finnois'),
    ('fj', 'Fijian', 'fidjien'), ('fo', 'Faroese', 'féroïen'), ('fr', 'French', 'français'), ('fy', 'Western Frisian', 'frison occidental'),
    ('ga', 'Irish', 'irlandais'), ('gd', 'Scottish Gaelic', 'gaélique écossais'), ('gl', 'Galician', 'galicien'), ('gn', 'Guarani', 'guarani'),
    ('gu', 'Gujarati', 'goudjarati'), ('gv', 'Manx', 'mannois'), ('ha', 'Hausa', 'haoussa'), ('he', 'Hebrew', 'hébreu'),
    ('hi', 'Hindi', 'hindi'), ('ho', 'Hiri Motu', 'hiri motu'), ('hr', 'Croatian', 'croate'), ('ht', 'Haitian', 'créole haïtien'),
    ('hu', 'Hungarian', 'hongrois'), ('hy', 'Armenian', 'arménien'), ('hz', 'Herero', 'herero'), ('ia', 'Interlingua', 'interlingua'),
    ('id', 'Indonesian', 'indonésien'), ('ie', 'Interlingue', 'interlingue'), ('ig', 'Igbo', 'igbo'), ('ii', 'Sichuan Yi', 'yi de Sichuan'),
    ('ik', 'Inupiaq', 'inupiaq'), ('io', 'Ido', 'ido'), ('is', 'Icelandic', 'islandais'), ('it', 'Italian', 'italien'),
    ('iu', 'Inuktitut', 'inuktitut'), ('ja', 'Japanese', 'japonais'), ('jv', 'Javanese', 'javanais'), ('ka', 'Georgian', 'géorgien'),
    ('kg', 'Kongo', 'kikongo'), ('ki', 'Kikuyu', 'kikuyu'), ('kj', 'Kuanyama', 'kuanyama'), ('kk', 'Kazakh', 'kazakh'),
    ('kl', 'Kalaallisut', 'groenlandais'), ('km', 'Khmer', 'khmer'), ('kn', 'Kannada', 'kannada'), ('ko', 'Korean', 'coréen'),
    ('kr', 'Kanuri', 'kanouri'), ('ks', 'Kashmiri', 'cachemiri'), ('ku', 'Kurdish', 'kurde'), ('kv', 'Komi', 'komi'),
    ('kw', 'Cornish', 'cornique'), ('ky', 'Kirghiz', 'kirghize'), ('la', 'Latin', 'latin'), ('lb', 'Luxembourgish', 'luxembourgeois'),
    ('lg', 'Ganda', 'ganda'), ('li', 'Limburgan', 'limbourgeois'), ('ln', 'Lingala', 'lingala'), ('lo', 'Lao', 'lao'),
    ('lt', 'Lithuanian', 'lituanien'), ('lu', 'Luba-Katanga', 'luba-katanga'), ('lv', 'Latvian', 'letton'), ('mg', 'Malagasy', 'malgache'),
    ('mh', 'Marshallese', 'marshallais'), ('mi', 'Maori', 'maori'), ('mk', 'Macedonian', 'macédonien'), ('ml', 'Malayalam', 'malayalam'),
    ('mn', 'Mongolian', 'mongol'), ('mr', 'Marathi', 'marathi'), ('ms', 'Malay', 'malais'), ('mt', 'Maltese', 'maltais'),
    ('my', 'Burmese', 'birman'), ('na', 'Nauru', 'nauruan'), ('nb', 'Norwegian Bokmål', 'norvégien bokmål'), ('nd', 'North Ndebele', 'ndébélé du Nord'),
    ('ne', 'Nepali', 'népalais'), ('ng', 'Ndonga', 'ndonga'), ('nl', 'Dutch', 'néerlandais'), ('nn', 'Norwegian Nynorsk', 'norvégien nynorsk'),
    ('no', 'Norwegian', 'norvégien'), ('nr', 'South Ndebele', 'ndébélé du Sud'), ('nv', 'Navajo', 'navajo'), ('ny', 'Chichewa', 'chichewa'),
    ('oc', 'Occitan', 'occitan'), ('oj', 'Ojibwa', 'ojibwé'), ('om', 'Oromo', 'oromo'), ('or', 'Oriya', 'odia'),
    ('os', 'Ossetian', 'ossète'), ('pa', 'Punjabi', 'pendjabi'), ('pi', 'Pali', 'pali'), ('pl', 'Polish', 'polonais'),
    ('ps', 'Pashto', 'pachto'), ('pt', 'Portuguese', 'portugais'), ('qu', 'Quechua', 'quechua'), ('rm', 'Romansh', 'romanche'),
    ('rn', 'Rundi', 'kirundi'), ('ro', 'Romanian', 'roumain'), ('ru', 'Russian', 'russe'), ('rw', 'Kinyarwanda', 'kinyarwanda'),
    ('sa', 'Sanskrit', 'sanskrit'), ('sc', 'Sardinian', 'sarde'), ('sd', 'Sindhi', 'sindhi'), ('se', 'Northern Sami', 'sami du Nord'),
    ('sg', 'Sango', 'sango'), ('sh', 'Serbo-Croatian', 'serbo-croate'), ('si', 'Sinhala', 'cingalais'), ('sk', 'Slovak', 'slovaque'),
    ('sl', 'Slovenian', 'slovène'), ('sm', 'Samoan', 'samoan'), ('sn', 'Shona', 'shona'), ('so', 'Somali', 'somali'),
    ('sq', 'Albanian', 'albanais'), ('sr', 'Serbian', 'serbe'), ('ss', 'Swati', 'swati'), ('st', 'Southern Sotho', 'sotho du Sud'),
    ('su', 'Sundanese', 'soundanais'), ('sv', 'Swedish', 'suédois'), ('sw', 'Swahili', 'swahili'), ('ta', 'Tamil', 'tamoul'),
    ('te', 'Telugu', 'télougou'), ('tg', 'Tajik', 'tadjik'), ('th', 'Thai', 'thaï'), ('ti', 'Tigrinya', 'tigrigna'),
    ('tk', 'Turkmen', 'turkmène'), ('tl', 'Tagalog', 'tagalog'), ('tn', 'Tswana', 'tswana'), ('to', 'Tonga', 'tongien'),
    ('tr', 'Turkish', 'turc'), ('ts', 'Tsonga', 'tsonga'), ('tt', 'Tatar', 'tatar'), ('tw', 'Twi', 'twi'),
    ('ty', 'Tahitian', 'tahitien'), ('ug', 'Uighur', 'ouïghour'), ('uk', 'Ukrainian', 'ukrainien'), ('ur', 'Urdu', 'ourdou'),
    ('uz', 'Uzbek', 'ouzbek'), ('ve', 'Venda', 'venda'), ('vi', 'Vietnamese', 'vietnamien'), ('vo', 'Volapük', 'volapük'),
    ('wa', 'Walloon', 'wallon'), ('wo', 'Wolof', 'wolof'), ('xh', 'Xhosa', 'xhosa'), ('yi', 'Yiddish', 'yiddish'),
    ('yo', 'Yoruba', 'yoruba'), ('za', 'Zhuang', 'zhuang'), ('zh', 'Mandarin', 'mandarin'), ('zu', 'Zulu', 'zoulou'),
    # codes propres à TMDb et noms anglais courants hors ISO 639-1
    ('cn', 'Cantonese', 'cantonais'), ('xx', 'No Language', 'sans dialogue'), ('sh', 'Serbo-Croatian', 'serbo-croate'),
]
_NOMS = {}
_CODES = {}
for _c, _en, _fr in _L:
    _NOMS[_en.lower()] = _fr
    _CODES[_c] = _fr
for _en, _fr in (('Chinese', 'chinois'), ('Mandarin Chinese', 'mandarin'), ('Norwegian Bokmal', 'norvégien bokmål'), ('Filipino', 'filipino'),
                 ('Haitian Creole', 'créole haïtien'), ('Hebrew (modern)', 'hébreu'), ('Persian (Farsi)', 'persan'), ('Farsi', 'persan'),
                 ('Greek, Modern', 'grec'), ('Flemish', 'flamand'), ('Sign Languages', 'langue des signes'), ('American Sign Language', 'langue des signes américaine'),
                 ('Cantonese Chinese', 'cantonais'), ('Kurdish Kurmanji', 'kurde'), ('Aramaic', 'araméen'), ('Ancient Greek', 'grec ancien'),
                 ('Old English', 'vieil anglais'), ('Hawaiian', 'hawaïen'), ('Esperanto', 'espéranto'), ('Klingon', 'klingon'), ('Inuktitut', 'inuktitut')):
    _NOMS[_en.lower()] = _fr


def _maj(s):
    return s[:1].upper() + s[1:]


def langues(valeur):
    """« English / Spanish » -> « Anglais / Espagnol » ; accepte aussi des codes (« en, es »). Jetons inconnus conservés."""
    if not isinstance(valeur, str) or not valeur.strip():
        return valeur
    morceaux = re.split(r'(\s*[/,;]\s*)', valeur)
    sortie = []
    for m in morceaux:
        t = m.strip()
        if not t or re.fullmatch(r'\s*[/,;]\s*', m):
            sortie.append(m)
            continue
        fr = _NOMS.get(t.lower()) or (_CODES.get(t.lower()) if len(t) == 2 else None)
        sortie.append(_maj(fr) if fr else m)
    return ''.join(sortie)


# Récompenses (champ « Awards » d'OMDb)
def _pl(n, un, plusieurs):
    return '%d %s' % (n, un if n <= 1 else plusieurs)


def recompenses(valeur):
    """« Won 1 Oscar. 73 wins & 276 nominations total » -> « 1 Oscar · 73 victoires et 276 nominations »."""
    if not isinstance(valeur, str) or not valeur.strip():
        return valeur
    t = valeur.strip()

    def gagne(m):
        n = int(m.group(1)); nom = m.group(2).strip()
        nom = re.sub(r'^Primetime ', '', nom)      # « Primetime Emmys » -> « Emmys » (la ligne de la fiche est courte)
        return '%d %s' % (n, nom)                  # une récompense nommée en tête = remportée ; « remporté » ferait tronquer la ligne

    def nomme(m):
        return 'Nommé pour %d %s' % (int(m.group(1)), m.group(2).strip())

    def bilan(m):
        v, n = m.group(1), m.group(3)
        morceaux = []
        if v:
            morceaux.append(_pl(int(v), 'victoire', 'victoires'))
        if n:
            morceaux.append(_pl(int(n), 'nomination', 'nominations'))
        return ' et '.join(morceaux)

    t = re.sub(r'\bWon (\d+) ([^.]+?)(?=\.|$)', gagne, t)
    t = re.sub(r'\bNominated for (\d+) ([^.]+?)(?=\.|$)', nomme, t)
    t = re.sub(r'\b(?:(\d+) wins?)?(?:( & ))?(?:(\d+) nominations?)? total\b', lambda m: bilan(m) if (m.group(1) or m.group(3)) else m.group(0), t)
    t = re.sub(r'\b(\d+) wins?\b', lambda m: _pl(int(m.group(1)), 'victoire', 'victoires'), t)
    t = re.sub(r'\b(\d+) nominations?\b', lambda m: _pl(int(m.group(1)), 'nomination', 'nominations'), t)
    t = re.sub(r'\bAnother (\d+) (victoire|nomination)(s?)', lambda m: '%s %s%s' % (m.group(1), 'autre' if m.group(1) == '1' else 'autres', '') + ' ' + m.group(2) + m.group(3), t)
    t = t.replace(' & ', ' et ')
    t = re.sub(r'\.\s+(?=\d)', ' · ', t)       # « 1 Oscar. 73 victoires… » -> « 1 Oscar · 73 victoires… »
    return t.rstrip()


# Montants (« $2,533,083,000 » -> « 2,53 Md$ »)
def _fr_nombre(x, decimales):
    s = ('%.*f' % (decimales, x)).rstrip('0').rstrip('.') if decimales else '%d' % round(x)
    return s.replace('.', ',')


def montant(valeur):
    if not isinstance(valeur, str):
        return valeur
    m = re.fullmatch(r'\s*\$\s*([0-9][0-9,]*)(?:\.\d+)?\s*', valeur)
    if not m:
        return valeur
    v = int(m.group(1).replace(',', ''))
    if v == 0:
        return valeur      # « $0 » : le skin masque le budget nul en le comparant à cette chaîne
    if v >= 10 ** 9:
        return _fr_nombre(v / 1e9, 2) + ' Md$'
    if v >= 10 ** 6:
        return _fr_nombre(v / 1e6, 0 if v >= 10 ** 8 else 1) + ' M$'
    if v >= 10 ** 3:
        return _fr_nombre(v / 1e3, 0) + ' k$'
    return '%d $' % v


# Pays (noms anglais de TMDb -> français ; seuls les noms complets sont traduits, jamais les codes : « US » reste « US »)
_PAYS = {'United States of America': 'États-Unis', 'United States': 'États-Unis', 'United Kingdom': 'Royaume-Uni', 'France': 'France', 'Germany': 'Allemagne',
         'Spain': 'Espagne', 'Italy': 'Italie', 'Japan': 'Japon', 'South Korea': 'Corée du Sud', 'North Korea': 'Corée du Nord', 'China': 'Chine',
         'Hong Kong': 'Hong Kong', 'Taiwan': 'Taïwan', 'India': 'Inde', 'Canada': 'Canada', 'Australia': 'Australie', 'New Zealand': 'Nouvelle-Zélande',
         'Belgium': 'Belgique', 'Switzerland': 'Suisse', 'Netherlands': 'Pays-Bas', 'Luxembourg': 'Luxembourg', 'Ireland': 'Irlande', 'Portugal': 'Portugal',
         'Sweden': 'Suède', 'Norway': 'Norvège', 'Denmark': 'Danemark', 'Finland': 'Finlande', 'Iceland': 'Islande', 'Poland': 'Pologne', 'Czech Republic': 'Tchéquie',
         'Czechia': 'Tchéquie', 'Slovakia': 'Slovaquie', 'Hungary': 'Hongrie', 'Austria': 'Autriche', 'Romania': 'Roumanie', 'Bulgaria': 'Bulgarie',
         'Greece': 'Grèce', 'Turkey': 'Turquie', 'Russia': 'Russie', 'Ukraine': 'Ukraine', 'Serbia': 'Serbie', 'Croatia': 'Croatie', 'Slovenia': 'Slovénie',
         'Lithuania': 'Lituanie', 'Latvia': 'Lettonie', 'Estonia': 'Estonie', 'Belarus': 'Biélorussie', 'Georgia': 'Géorgie', 'Armenia': 'Arménie',
         'Israel': 'Israël', 'Lebanon': 'Liban', 'Iran': 'Iran', 'Iraq': 'Irak', 'Saudi Arabia': 'Arabie saoudite', 'United Arab Emirates': 'Émirats arabes unis',
         'Egypt': 'Égypte', 'Morocco': 'Maroc', 'Algeria': 'Algérie', 'Tunisia': 'Tunisie', 'Senegal': 'Sénégal', 'South Africa': 'Afrique du Sud', 'Nigeria': 'Nigéria',
         'Kenya': 'Kenya', 'Brazil': 'Brésil', 'Argentina': 'Argentine', 'Mexico': 'Mexique', 'Chile': 'Chili', 'Colombia': 'Colombie', 'Peru': 'Pérou',
         'Venezuela': 'Venezuela', 'Cuba': 'Cuba', 'Uruguay': 'Uruguay', 'Thailand': 'Thaïlande', 'Vietnam': 'Viêt Nam', 'Indonesia': 'Indonésie',
         'Malaysia': 'Malaisie', 'Philippines': 'Philippines', 'Singapore': 'Singapour', 'Pakistan': 'Pakistan', 'Bangladesh': 'Bangladesh', 'Sri Lanka': 'Sri Lanka',
         'Nepal': 'Népal', 'Afghanistan': 'Afghanistan', 'Kazakhstan': 'Kazakhstan', 'Mongolia': 'Mongolie', 'Soviet Union': 'Union soviétique',
         'Czechoslovakia': 'Tchécoslovaquie', 'East Germany': 'Allemagne de l\'Est', 'Yugoslavia': 'Yougoslavie', 'Serbia and Montenegro': 'Serbie-et-Monténégro',
         'Cambodia': 'Cambodge', 'Bahamas': 'Bahamas', 'Jamaica': 'Jamaïque', 'Monaco': 'Monaco', 'Malta': 'Malte', 'Cyprus': 'Chypre', 'Bosnia and Herzegovina': 'Bosnie-Herzégovine',
         'North Macedonia': 'Macédoine du Nord', 'Albania': 'Albanie', 'Moldova': 'Moldavie', 'Qatar': 'Qatar', 'Jordan': 'Jordanie', 'Palestine': 'Palestine', 'Syria': 'Syrie'}


def pays(valeur):
    """« United States of America / Spain » -> « États-Unis / Espagne » (noms complets seulement)."""
    if not isinstance(valeur, str) or not valeur.strip():
        return valeur
    return ''.join(_PAYS.get(m.strip(), m) if not re.fullmatch(r'\s*[/,;]\s*', m) else m for m in re.split(r'(\s*[/,;]\s*)', valeur))


_CLES = {'language': langues, 'languages': langues, 'spoken_languages': langues, 'original_language': langues,
         'awards': recompenses, 'budget': montant, 'revenue': montant, 'country': pays, 'countries': pays, 'production_countries': pays}


def fr_val(cle, valeur):
    """Valeur d'une propriété à publier ; ne lève jamais d'exception (en cas de doute, la valeur d'origine)."""
    try:
        f = _CLES.get(str(cle).lower())
        return f(valeur) if f else valeur
    except Exception:
        return valeur


def fr_dict(d):
    """Copie d'un dictionnaire de propriétés avec les clés concernées francisées (d'origine si rien ne change)."""
    try:
        if not isinstance(d, dict) or not any(str(k).lower() in _CLES for k in d):
            return d
        return {k: fr_val(k, v) for k, v in d.items()}
    except Exception:
        return d
