#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""criteres.py (ia-autour-20261225, amélioration 3) : UN SEUL moteur de critères pour la recherche par phrase, sans modèle.

Pur et déterministe (aucun réseau, aucun modèle, aucune écriture hors du mode --appliquer) :
  comprendre(texte, lexique, maintenant) -> {"criteres": {… SCHEMA_CRITERES …}, "compris": [{"champ", "libelle"}], "non_compris": [mots],
                                             "repli_titre": texte|None}
  filtrer(criteres, catalogue, profil, adultes) -> {"items": [...], "n": total, "bloquant": phrase|None, "relachements": [...]}
  chercher(texte, catalogue, lexique, profil, ...) = les deux, plus l'explication (pastilles « ce que j'ai compris »).
Tous les critères se combinent (ET) ; une négation EXCLUT (« pas d'horreur ») ; un mot non compris est DIT (jamais ignoré en silence) ;
une phrase sans aucun critère compris retombe sur une recherche par titre.

Le schéma (SCHEMA_CRITERES) est celui de l'assistant (SCHEMA_REQUETE de config/demandes/app/assistant.py), ÉTENDU : personnes, durée
minimale, années, note, action, sorte, public, langue audio, version originale, sous-titres, « vu » par qui. Le modèle, s'il est
disponible, ne sert qu'à traduire une phrase en une fiche de CE schéma (valider_criteres() la nettoie) ; le filtrage reste ici.

Catalogue (catalogue()) : fiches de la médiathèque (config/demandes/data/fonctions/fiches/index.json : sorte, durée, genres, image, son,
Dolby Vision, langues, sous-titres, vu par profil), personnes et réalisateurs (fiches/<cle>.json), entrées « à demander » et ARTE de
l'index de recherche (intelligence/recherche/index.json), notes et langue d'origine lues dans Radarr / Sonarr (SQLite en lecture seule).
CLI : --simuler "phrase" [--profil P] (affiche ce qui est compris et les 8 premiers résultats) | --appliquer (écrit le catalogue précalculé
config/demandes/data/intelligence/recherche/catalogue-criteres.json, lu par la page) | --retour.
Essais : scripts/tests/criteres-banc-test.py (banc de 60 phrases, hors ligne)."""
import json, os, re, sqlite3, sys, time, unicodedata

# ------------------------------------------------------------------------------------------------------------------- schéma
GENRES = ["Action", "Aventure", "Animation", "Comédie", "Crime", "Documentaire", "Drame", "Familial", "Fantastique", "Histoire", "Horreur",
          "Musique", "Mystère", "Romance", "Science-Fiction", "Thriller", "Guerre", "Western"]
AMBIANCES = {"sombre": {"Thriller", "Horreur", "Crime", "Mystère"}, "angoissant": {"Horreur", "Thriller", "Mystère"},
             "feel-good": {"Comédie", "Familial", "Animation", "Romance", "Aventure"}, "drole": {"Comédie"},
             "spectaculaire": {"Action", "Science-Fiction", "Aventure", "Fantastique"}, "intense": {"Thriller", "Action", "Guerre", "Drame", "Crime"},
             "reflechi": {"Drame", "Mystère", "Science-Fiction", "Histoire"}, "famille": {"Familial", "Animation"}, "romantique": {"Romance"}}
QUALITES = ["4K", "Dolby Vision", "HDR", "Atmos", "DTS:X", "Remux", "Sans perte"]
LANGUES = ["indifferent", "fr", "en", "ja", "ko", "es", "it", "de", "zh", "ru", "nordique"]
INTENTIONS = ["recherche", "similaire", "reprendre", "sorties", "tv_lire", "tv_pause", "tv_reprendre", "tv_stop", "hors_sujet", "ce_soir", "noter", "statut"]
ACTIONS = ["aucune", "demander", "ajouter_liste", "prevenir", "marquer_vu", "pas_pour_moi"]
SORTES = ["film", "serie", "anime", "animation", "documentaire"]
# Studios et marques (amélioration 9). (nom, mots de la phrase, motif sur le studio / la chaîne donnés par Radarr / Sonarr, mots-clés TMDb)
MARQUES = [
    ("Pixar", r"pixar", r"pixar", ()), ("Disney", r"walt disney|disney", r"disney", ()),
    ("Marvel", r"marvel|mcu", r"marvel", ("marvel cinematic universe (mcu)", "marvel comic")), ("Ghibli", r"ghibli", r"ghibli", ()),
    ("DreamWorks", r"dreamworks?|dream works", r"dreamworks", ()), ("Illumination", r"illumination", r"illumination", ()),
    ("Warner", r"warner(?: bros?)?", r"warner", ()), ("Universal", r"universal", r"universal", ()), ("Paramount", r"paramount", r"paramount", ()),
    ("Sony", r"sony|columbia", r"sony|columbia|tristar", ()), ("DC", r"dc comics|dc", r"^dc\b", ("dc comics", "dc extended universe (dceu)")),
    ("Lucasfilm", r"lucasfilm", r"lucasfilm", ()), ("Fox", r"20th century fox|20th century", r"20th century", ()), ("MGM", r"mgm|metro goldwyn mayer", r"metro-goldwyn|\bmgm\b", ()),
    ("Gaumont", r"gaumont", r"gaumont", ()), ("Pathé", r"pathe", r"path[ée]", ()), ("StudioCanal", r"studio ?canal", r"studio ?canal", ()),
    ("Toei", r"toei", r"toei", ()), ("Blue Sky", r"blue sky", r"blue sky", ()), ("Lionsgate", r"lionsgate", r"lionsgate", ()),
    ("Netflix", r"netflix", r"netflix", ()), ("HBO", r"hbo", r"\bhbo\b", ()), ("Prime Video", r"prime video|amazon", r"prime video|amazon", ()),
]
NOMS_MARQUES = [m[0] for m in MARQUES]
TRIS = ["", "recent", "ancien", "long", "court", "note"]
# Sujets libres (ia-autour-20261225, suite) : (nom affiché, mots de la phrase normalisée, mots-clés TMDb de Radarr (mot-clé ENTIER), motif sur le
# résumé pour les séries : Sonarr ne garde aucun mot-clé ; None = pas cherché dans les séries). Un sujet n'est compris que si la médiathèque
# le porte (lexique « sujets ») : sinon le mot reste dit « non compris ». Ordre : le plus précis d'abord (« pirate informatique » avant « pirate »).
SUJETS = [
    ("super-héros", r"super ?heros?|super ?heroines?", r".*superhero.*|super hero|super villain|supervillain", r"super-?hero"),
    ("Noël", r"noel|pere noel", r".*christmas.*|santa claus|santa's workshop", r"christmas"),
    ("catastrophe", r"catastrophes?(?: naturelles?)?", r"disaster(?: movie)?|natural disaster|environmental disaster|earthquake|tsunami|tornado|meteor crash", None),
    ("braquage", r"braquages?|braqueurs?|cambriolages?|cambrioleurs?|casses? de banque|hold ?up", r"(?:.* )?heist|.*robbery|bank robber|robbery gang", r"\bheists?\b|bank robber|biggest robber"),
    ("voyage dans le temps", r"voyages? (?:dans le temps|temporels?)|voyageurs? (?:dans le temps|temporels?)|machine a (?:remonter|voyager dans) le temps|remonter le temps|boucles? temporelles?|paradoxes? temporels?",
     r"time (?:travel|loop|machine|paradox)", r"time[- ]travel|travel(?:s|ling|ing)? (?:back )?(?:in|through) time|time machine"),
    ("espace", r"espace|spatiale?s?|astronautes?|cosmonautes?|vaisseaux? spatiaux?", r"(?:outer |trapped in )?space|space (?:adventure|battle|colony|marine|mission|opera|pirate|program|shuttle|station|travel|war|western|sci-fi)|spacecraft|spaceship.*|astronaut|nasa|alien planet",
     r"\bin(?:to)? (?:deep |outer )?space\b|spaceship|spacecraft|astronaut|interstellar|space station|galaxy"),
    ("zombies", r"zombies?|morts? vivants?", r"zombie.*|undead", r"\bzombies?\b|undead"),
    ("procès", r"proces|tribunal|tribunaux|cour d assises|judiciaires?", r"trial|court|court martial|courtroom.*|courthouse|legal (?:drama|thriller)", r"\bcourtroom|\bon trial\b|\btrials? of\b"),
    ("avocats", r"avocate?s?", r".*lawyer", r"\blawyers?\b|\battorneys?\b"),
    ("vampires", r"vampires?|dracula", r"vampire.*|dracula", r"\bvampires?\b|dracula"),
    ("loup-garou", r"loups? garous?|lycanthropes?", r"werewolf", r"werewol"),
    ("requins", r"requins?", r"(?:killer )?shark(?: attack)?", r"\bsharks?\b"),
    ("hackers", r"hackers?|hacking|pirates? informatiques?|piratage(?: informatique)?", r"hacker|computer virus|cyber terrorism", r"\bhack(?:er|ers|ing)\b"),
    ("pirates", r"pirates?|flibustiers?|corsaires?", r"pirate.*|air pirate|ghost pirates", r"\bpirates?\b"),
    ("espionnage", r"espionnage|espionne?s?|agents? secrets?|contre espionnage", r".*\bspy|espionage|secret agent|british secret service|spycraft|secret intelligence service|mi6|kgb", r"\bspy\b|\bspies\b|espionage|secret agent|\bC\.?I\.?A\b|\bMI6\b"),
    ("boxe", r"boxe|boxeurs?|boxeuses?", r"boxing.*|boxer.*", r"\bbox(?:ing|er|ers)\b"),
    ("dinosaures", r"dinosaures?|dinos?", r".*dinosaur", r"dinosaur"),
    ("prison", r"prisons?|prisonniers?|prisonnieres?|carceral|penitencier|bagne|evasions?", r".*\bprison|prison .*|jail.*|escape from jail|prisoner.*|imprisonment", r"\bprison\b|\binmates?\b|\bjail\b"),
    ("cyborgs", r"cyborgs?", r".*cyborg", r"cyborg"),
    ("robots", r"robots?|androides?", r"robot|.* robot|robot (?:cop|companion|fighting|dinosaur|as menace)|robotics|(?:synthetic )?android|android horror", r"\brobots?\b|\bandroids?\b"),
    ("dragons", r"dragons?", r"dragon|dragon rider|dungeons and dragons", r"\bdragons?\b"),
    ("post-apocalyptique", r"post ?apocalyptiques?|post ?apo|apocalypses?|apocalyptiques?|fin du monde", r".*apocaly.*", r"apocaly"),
    ("dystopie", r"dystopies?|dystopiques?", r"dystopia.*", r"dystopia"),
    ("extraterrestres", r"extra ?terrestres?|aliens?|ovnis?|martiens?", r"alien|alien (?!ation).*|human vs alien|humanoid alien|hostile alien.*|extraterrestrial.*|ufo.*", r"\baliens?\b|extraterrestrial|\bUFOs?\b"),
    ("tueur en série", r"tueu(?:rs?|ses?) en series?|serial ?killers?|serial ?killeuses?", r"serial killer", r"serial (?:killer|murder)"),
    ("tueur à gages", r"tueu(?:rs?|ses?) a gages?|assassins?", r"hitman|.*\bassassin|assassination team", r"\bhit ?m[ae]n\b|\bassassins?\b"),
    ("sous-marin", r"sous ?marins?", r"(?:nuclear )?submarine", r"\bsubmarines?\b"),
    ("samouraïs", r"samourais?|samurais?|ronins?", r"samurai|ronin", r"samurai"),
    ("ninjas", r"ninjas?", r"ninja.*", r"\bninjas?\b"),
    ("arts martiaux", r"arts? martia(?:ux|l)|kung ?fu|karate", r".*martial art.*|kung fu|karate", r"martial art|kung fu|karate"),
    ("vengeance", r"vengeances?|se venger|se venge", r"revenge.*|vengeance|violent revenge|methodical vengeance", r"revenge|vengeance|avenge"),
    ("cuisine", r"cuisines?|cuisiniere?s?|gastronomiques?|gastronomie|restaurants?|grands? chefs? cuisiniers?", r"cooking|chef|(?:french )?restaurant.*", r"\bchefs?\b|\bcooking\b|\brestaurants?\b"),
    ("maison hantée", r"maisons? hantees?|manoirs? hantes?|hotels? hantes?", r"haunted.*", r"\bhaunted\b"),
    ("fantômes", r"fantomes?|revenants?", r"ghost.*", r"\bghosts?\b"),
    ("sorcières", r"sorcieres?|sorcellerie", r".*\bwitch|witch.*|school of witchcraft", r"\bwitch(?:es|craft)?\b"),
    ("magie", r"magie|magiciens?|magiciennes?|sorciers?|mondes? magiques?", r"magic|magic (?!mirror|realism).*|black magic|magical|wizard|magician", r"\bmagic(?:al|ians?)?\b|\bwizards?\b"),
    ("princesses", r"princesses?", r".*\bprincess", r"\bprincess(?:es)?\b"),
    ("contes de fées", r"contes? de fees?|contes?", r"fairy tale|based on fairy tale", r"fairy ?tale"),
    ("sirènes", r"sirenes?", r"mermaid.*", r"mermaid"),
    ("monstres", r"monstres?(?: geants?)?|kaijus?", r"(?:giant |sea )?monsters?|kaiju|monster (?:hunter|island)|monsterverse", r"\bmonsters?\b"),
    ("momies", r"momies?", r"mummy", r"\bmummy\b"),
    ("Égypte", r"egypte|egyptiens?|egyptiennes?|pharaons?|pyramides?", r".*\begypt.*|pyramid", r"\begypt"),
    ("Rome antique", r"gladiateurs?|rome antique|empire romain|romains|peplums?", r"ancient rome|roman empire|roman|gladiator.*", r"gladiator|ancient rome|roman empire"),
    ("vikings", r"vikings?", r"viking.*", r"\bvikings?\b"),
    ("Moyen Âge", r"moyen age|medieva(?:l|ux|le|les)|chevaliers?|roi arthur|table ronde", r"medieval.*|knight.*|king arthur|middle ages.*", r"medieval|\bknights?\b|middle ages"),
    ("mousquetaires", r"mousquetaires?", r".*musketeers?", r"musketeer"),
    ("mythologie", r"mythologies?|mythologiques?|dieux grecs?", r".*mythology", r"mytholog"),
    ("Première Guerre mondiale", r"(?:premiere|1ere|1re) guerre mondiale|guerre de 14(?: 18)?|14 18|poilus|tranchees", r"world war (?:i|1)", r"world war (?:i|one|1)\b|first world war"),
    ("Seconde Guerre mondiale", r"(?:seconde|deuxieme|2eme|2nde|2e) guerre mondiale|39 45|debarquement", r"world war ii|d-day.*", r"world war (?:ii|two|2)\b|second world war|\bWWII\b"),
    ("nazis", r"nazie?s?|nazisme|troisieme reich", r"nazi.*", r"\bnazis?\b"),
    ("Shoah", r"shoah|holocauste|camps? de concentration", r"holocaust.*|concentration camp.*", r"holocaust|concentration camp"),
    ("Vietnam", r"(?:guerre du )?vietnam", r"vietnam.*", r"\bvietnam"),
    ("guerre froide", r"guerre froide", r"cold war.*", r"cold war"),
    ("esclavage", r"esclavage|esclaves?", r".*\bslavery", r"\bslave(?:ry|s)?\b"),
    ("courses de voitures", r"courses? (?:de |d )?(?:voitures?|autos?|automobiles?|formule 1)|courses? poursuites?|formule 1|voitures?|bagnoles?", r"car race|street race|racing|motorsport|cars|sports car", r"car rac|street rac|motorsport|formula one"),
    ("football", r"football|foot|footballeurs?", r"football \(soccer\)|soccer.*", r"\bfootball\b|\bsoccer\b"),
    ("basket", r"basket(?:ball)?|basketteurs?", r"basketball.*", r"basketball"),
    ("sport", r"sports?|sportifs?|sportives?", r"sports|sport|extreme sports|sports (?!car).*", r"\bsports?\b|athlete"),
    ("avions", r"avions?|aviation|aviateurs?|pilotes? de chasse", r"airplane.*|fighter pilot|naval aviation|aviation|test pilot", r"\bairplanes?\b|fighter pilot|\bplane crash|\baviat"),
    ("trains", r"trains?(?! de )", r"train|train robbery", r"\bon (?:a|the) (?:\w+ )?train\b"),
    ("chiens", r"chiens?|chiots?", r"(?:talking |cartoon |boy and )?dog|dog (?:hero|show|sled|man friendship|cat friendship)|sled dogs|chihuahua dog|puppy", r"\bdogs?\b|\bpuppy\b"),
    ("chats", r"chats?|chatons?", r"(?:talking |cartoon )?cat|cat vs dog|dog cat friendship|kitten", r"\bcats?\b(?! and mouse| burglar)|\bkittens?\b"),
    ("chevaux", r"chevaux|cheval|equitation", r"horse|horse (?:race|ranch)|horseback riding|racehorse|wild horse", r"\bhorses?\b"),
    ("animaux", r"animaux|animal|betes sauvages", r"animals|animal .*|talking animal|pets", r"\banimals?\b"),
    ("enlèvement", r"enlevements?|kidnappings?|kidnappes?|kidnappees?", r".*kidnapp.*", r"kidnap|\babduct"),
    ("otages", r"prises? d otages?|otages?", r".*\bhostages?.*", r"\bhostages?\b"),
    ("terrorisme", r"terrorismes?|terroristes?|attentats?", r".*terroris.*", r"terroris"),
    ("drogue", r"drogues?|cartels?|narcos?|trafiquants?|dealers?|trafic de drogue", r"drugs|drug (?!ged).*|.*\bcartel\b.*", r"\bdrugs?\b|\bcartels?\b|\bnarco"),
    ("intelligence artificielle", r"intelligences? artificielles?|ia", r"artificial intelligence.*", r"artificial intelligence|\bA\.?I\.?\b"),
    ("clones", r"clones?|clonage", r"clones?|cloning", r"\bclon(?:es?|ing)\b"),
    ("mondes parallèles", r"(?:mondes?|univers|dimensions?) paralleles?|multivers", r"parallel (?:world|universe)|multiverse", r"parallel (?:world|universe|dimension)|multiverse|alternate (?:world|universe|dimension|realit)"),
    ("épidémie", r"virus|epidemies?|pandemies?|contagion", r"virus|lethal virus|pandemic|epidemic", r"\bvirus|epidemic|pandemic"),
    ("survie", r"survie|survivre|survivants?", r".*\bsurviv.*", r"\bsurviv(?:al|ors?)\b"),
    ("jungle", r"jungles?|foret vierge|amazonie", r"jungle.*", r"\bjungle\b"),
    ("montagne", r"montagnes?|alpinismes?|alpinistes?|escalade", r"mountain.*|.*mountains?(?: range)?|climbing", r"\bmountain"),
    ("chasse au trésor", r"(?:chasses? (?:au|aux) )?tresors?", r".*\btreasure.*", r"\btreasure"),
    ("archéologie", r"archeologues?|archeologie", r"archaeolog.*|egyptologist|egyptology", r"arch[a]?eolog"),
    ("école", r"ecoles?|lycees?|lyceens?|lyceennes?|colleges?|collegiens?|pensionnats?|universites?", r"school|high school.*|(?:elementary|boarding|junior high|new) school|school .*|college", r"high school|\bschool\b|\bcollege\b"),
    ("harcèlement", r"harcelement", r"bullying", r"bully|bullied"),
    ("mariage", r"mariages?", r"wedding.*|.*\bwedding", r"\bwedding"),
    ("divorce", r"divorces?", r"divorc.*", r"divorc"),
    ("road trip", r"road ?trips?|road ?movies?", r"road trip|road movie", r"road trip"),
    ("biopic", r"biopics?|biographies?|biographiques?", r"biograph.*", r"biograph"),
    ("journalistes", r"journalistes?|journalisme", r".*journalis[mt]", r"journalis[mt]|\breporters?\b"),
    ("politique", r"politiques?|politiciens?|presidents?|presidentielles?", r"politic.*|.*\bpolitic.*|(?:.* )?president", r"\bpolitic|\bpresident"),
    ("danse", r"danses?|danseurs?|danseuses?|ballets?", r"danc(?:e|ing).*|ballet.*", r"\bdanc(?:e|er|ers|ing)\b|\bballet\b"),
    ("cirque", r"cirques?", r".*\bcircus", r"\bcircus\b"),
    ("jeux d'argent", r"casinos?|poker|jeux? d argent", r"casino.*|gambl.*|poker", r"\bcasinos?\b|\bpoker\b|gambl"),
    ("jeux vidéo", r"jeux? videos?", r"(?:based on )?video game", r"video ?games?"),
    ("jouets", r"jouets?", r"toy.*|new toy|based on toy|killer toys", r"\btoys?\b"),
    ("poupées", r"poupees?", r".*\bdolls?", r"\bdolls?\b"),
    ("clowns", r"clowns?", r"clown.*|fear of clowns", r"\bclowns?\b"),
    ("démons", r"demons?|demoniaques?", r"demon|demon[io].*|inner demons", r"\bdemons?\b"),
    ("exorcisme", r"exorcismes?|exorcistes?|possessions?|possedes?|possedees?", r"exorcis.*|possession|demonic possession", r"exorcis"),
    ("Halloween", r"halloween", r"halloween.*", r"halloween"),
    ("LGBT", r"lgbt|lgbtq|gays?|lesbiennes?|homosexuel(?:le|s|les)?|queers?", r"lgbt.*|gay .*|lesbian.*", r"\bgay\b|\blesbian|\bqueer\b"),
    ("amnésie", r"amnesies?|amnesiques?|perte de memoire", r"amnesia|memory loss|short-term memory loss", r"amnesia|memory loss"),
    ("racisme", r"racismes?|racistes?|segregation", r"racis.*|segregation", r"\bracis"),
    ("orphelins", r"orphelins?|orphelines?|orphelinats?", r"orphan.*", r"\borphan"),
]
NOMS_SUJETS = [x[0] for x in SUJETS]
SUJETS_CLES = [(n, re.compile(k), re.compile(sy, re.I) if sy else None) for n, _, k, sy in SUJETS]

SCHEMA_CRITERES = {
    "type": "object", "additionalProperties": False,
    "properties": {
        # -- champs de SCHEMA_REQUETE (assistant.py), inchangés
        "intention": {"enum": INTENTIONS},
        "type": {"enum": ["tous", "movie", "tv"]},
        "source": {"enum": ["toutes", "mediatheque", "a_demander", "streaming", "a_venir"]},     # + a_demander (pas chez toi, à demander)
        "genres": {"type": "array", "items": {"enum": GENRES}, "maxItems": 3},
        "exclure_genres": {"type": "array", "items": {"enum": GENRES}, "maxItems": 4},
        "ambiances": {"type": "array", "items": {"enum": list(AMBIANCES)}, "maxItems": 2},
        "duree_max_min": {"type": "integer", "minimum": 0, "maximum": 400},
        "saisons_max": {"type": "integer", "minimum": 0, "maximum": 30},
        "decennie": {"type": "integer", "minimum": 0, "maximum": 2020},
        "vu": {"enum": ["indifferent", "non_vu", "vu"]},
        "qualite": {"type": "array", "items": {"enum": QUALITES}, "maxItems": 4},
        "langue": {"enum": LANGUES},                                   # langue d'ORIGINE (« comédie française », « coréen »)
        "titre_reference": {"type": "string", "maxLength": 80},
        "note": {"enum": ["", "aime_pas", "aime", "adore"]},
        # -- extension ia-autour-20261225
        "personnes": {"type": "array", "items": {"type": "string", "maxLength": 60}, "maxItems": 3},   # noms tels qu'écrits (« Tom Cruise », « Nolan »)
        "duree_min_min": {"type": "integer", "minimum": 0, "maximum": 400},
        "annee_min": {"type": "integer", "minimum": 0, "maximum": 2100},
        "annee_max": {"type": "integer", "minimum": 0, "maximum": 2100},
        "note_min": {"type": "number", "minimum": 0, "maximum": 10},   # note publique sur 10 (« bien noté » = 7)
        "action": {"enum": ACTIONS},
        "sorte": {"enum": ["toutes"] + SORTES},
        "public": {"enum": ["tous", "enfants"]},
        "audio": {"enum": ["indifferent", "fr", "vo"]},                # piste voulue : « en VF » / « en VO »
        "sous_titres": {"enum": ["indifferent", "fr", "sans"]},          # sans : à regarder sans sous-titres à lire (une piste française existe)
        "vu_qui": {"enum": ["moi", "foyer"]},                          # « que je n'ai pas vu » (profil actif) / « qu'on n'a pas vu » (aucun adulte)
        # -- extension amélioration 9 : studio ou marque, saga, tri, exclusions de qualité et de langue, noir et blanc
        "studios": {"type": "array", "items": {"enum": NOMS_MARQUES}, "maxItems": 2},
        "exclure_studios": {"type": "array", "items": {"enum": NOMS_MARQUES}, "maxItems": 2},
        "saga": {"type": "string", "maxLength": 80},                    # « le dernier Star Wars » : nom de la saga tel que compris
        "tri": {"enum": TRIS},                                         # « le dernier » (recent), « le plus vieux », « le plus long », « le plus court », « le mieux noté » (note)
        "limite": {"type": "integer", "minimum": 0, "maximum": 20},    # « le dernier » = 1, « les 3 meilleurs » = 3 ; 0 = pas de limite
        "exclure_qualite": {"type": "array", "items": {"enum": QUALITES}, "maxItems": 4},       # « pas en 4K »
        "exclure_langues": {"type": "array", "items": {"enum": LANGUES[1:]}, "maxItems": 3},    # langue d'ORIGINE exclue (« pas américain » : le pays n'est pas connu)
        "couleur": {"enum": ["indifferent", "noir_blanc"]},
        # -- extension sujets libres : « film de braquage », « avec des dinosaures » (mots-clés déjà présents en local)
        "sujets": {"type": "array", "items": {"enum": NOMS_SUJETS}, "maxItems": 3},
        "exclure_sujets": {"type": "array", "items": {"enum": NOMS_SUJETS}, "maxItems": 3},
    },
    "required": ["intention", "type", "source", "genres", "exclure_genres", "ambiances", "duree_max_min", "saisons_max", "decennie", "vu",
                 "qualite", "langue", "titre_reference", "note", "personnes", "duree_min_min", "annee_min", "annee_max", "note_min", "action",
                 "sorte", "public", "audio", "sous_titres", "vu_qui", "studios", "exclure_studios", "saga", "tri", "limite", "exclure_qualite",
                 "exclure_langues", "couleur", "sujets", "exclure_sujets"]}


def defaut():
    return {"intention": "recherche", "type": "tous", "source": "toutes", "genres": [], "exclure_genres": [], "ambiances": [], "duree_max_min": 0,
            "saisons_max": 0, "decennie": 0, "vu": "indifferent", "qualite": [], "langue": "indifferent", "titre_reference": "", "note": "",
            "personnes": [], "duree_min_min": 0, "annee_min": 0, "annee_max": 0, "note_min": 0, "action": "aucune", "sorte": "toutes",
            "public": "tous", "audio": "indifferent", "sous_titres": "indifferent", "vu_qui": "moi", "studios": [], "exclure_studios": [], "saga": "",
            "tri": "", "limite": 0, "exclure_qualite": [], "exclure_langues": [], "couleur": "indifferent", "sujets": [], "exclure_sujets": []}


def valider_criteres(d):
    """Fiche venue du modèle (ou d'ailleurs) -> fiche propre du schéma : champ inconnu retiré, valeur hors liste remplacée par le défaut."""
    r = defaut()
    if not isinstance(d, dict):
        return r
    for k, spec in SCHEMA_CRITERES["properties"].items():
        if k not in d:
            continue
        v = d[k]
        if "enum" in spec:
            r[k] = v if v in spec["enum"] else r[k]
        elif spec.get("type") == "array":
            if isinstance(v, list):
                it = spec["items"]
                v = [x for x in v if (x in it["enum"] if "enum" in it else isinstance(x, str) and 0 < len(x) <= it.get("maxLength", 80))]
                r[k] = list(dict.fromkeys(v))[:spec.get("maxItems", 5)]
        elif spec.get("type") in ("integer", "number"):
            if isinstance(v, (int, float)) and not isinstance(v, bool) and spec["minimum"] <= v <= spec["maximum"]:
                r[k] = int(v) if spec["type"] == "integer" else float(v)
        elif spec.get("type") == "string" and isinstance(v, str):
            r[k] = v[:spec.get("maxLength", 80)]
    return r


# ------------------------------------------------------------------------------------------------------------------- texte
def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.replace("œ", "oe").replace("æ", "ae")
    s = re.sub(r"[’'`]", " ", s)
    s = re.sub(r"(?<=\d)\s*h\s*(?=\d)", " h ", s)       # 1h30 -> 1 h 30
    s = re.sub(r"(?<=\d)h\b", " h", s)
    s = re.sub(r"\bdts\s*[:\-]?\s*x\b", "dtsx", s)
    s = re.sub(r"\bdts\s*-?\s*hd\b", "dtshd", s)
    s = re.sub(r"\bsci-?fi\b|\bscience[\s-]*fiction\b|\bs\s*-\s*f\b", "sciencefiction", s)
    s = re.sub(r"\bfeel[\s-]*good\b", "feelgood", s)
    s = re.sub(r"\bsous[\s-]*titr\w*", "soustitres", s)
    s = re.sub(r"\bdolby[\s-]*vision\b", "dolbyvision", s)
    s = re.sub(r"[^a-z0-9: ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


VIDES = set("""un une des de du d le la les l a au aux en et ou pour avec sur dans par que qu qui je j me m moi on nous tu te t ce cet cette ces se s
mon ma mes ton ta tes son sa ses notre nos votre vos y est c il elle ils elles quelque chose truc film films regarder voir voudrais veux
aimerais bien plutot ce soir soiree mais surtout tout chose choses envie donne propose trouve cherche montre un peu tres trop plus genre style
sorte type il y svp stp merci alors bon""".split())
NOMBRES = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "dix": 10, "quinze": 15, "vingt": 20, "trente": 30, "quarante": 40,
           "cinquante": 50, "soixante": 60, "quatre vingt": 80, "quatre vingt dix": 90, "cent": 100}
GENRES_MOTS = [
    (r"sciencefiction|anticipation|space opera", "Science-Fiction"), (r"comedies?|comique", "Comédie"), (r"horreurs?|horrifiques?|epouvante|gore", "Horreur"),
    (r"thrillers?|suspense", "Thriller"), (r"drames?|dramatiques?", "Drame"), (r"romances?|histoire d amour|comedie romantique", "Romance"),
    (r"guerres?", "Guerre"), (r"westerns?", "Western"), (r"aventures?", "Aventure"), (r"action", "Action"), (r"polars?|policiers?|policieres?|criminels?|crimes?|mafia|gangsters?", "Crime"),
    (r"animation|dessins? animes?", "Animation"), (r"fantastiques?|fantasy", "Fantastique"), (r"familial|familiaux|famille", "Familial"),
    (r"historiques?|histoire vraie|d epoque", "Histoire"), (r"musicals?|musicaux|comedie musicale|musique", "Musique"), (r"mysteres?|enquetes?", "Mystère"),
    (r"documentaires?|docus?", "Documentaire"),
]
AMBIANCES_MOTS = [(r"feelgood|qui fait du bien|leger|legere|detente", "feel-good"), (r"drole|droles|rigoler|rire|marrant", "drole"),
                  (r"spectaculaire|plein les yeux|pour mon oled|pour l oled|grand spectacle", "spectaculaire"),
                  (r"qui fait reflechir|reflechi|intelligent|cerebral", "reflechi"), (r"sombre|noir", "sombre"),
                  (r"qui fait peur|angoissant|flippant", "angoissant"), (r"intense|haletant", "intense"), (r"romantique", "romantique")]
LANGUES_MOTS = [(r"francais|francaise|franco", "fr"), (r"japonais|japonaise|nippon", "ja"), (r"coreen|coreenne", "ko"),
                (r"americain|americaine|anglais|anglaise|britannique|hollywood", "en"), (r"espagnol|espagnole", "es"), (r"italien|italienne", "it"),
                (r"allemand|allemande", "de"), (r"chinois|chinoise|hong kong", "zh"), (r"russe", "ru"),
                (r"nordique|nordiques|scandinave|scandinaves|suedois|suedoise|danois|danoise|norvegien|norvegienne|finlandais|islandais", "nordique")]
LIBELLES_LANGUE = {"fr": "français", "ja": "japonais", "ko": "coréen", "en": "anglophone", "es": "espagnol", "it": "italien", "de": "allemand",
                   "zh": "chinois", "ru": "russe", "nordique": "nordique"}


def _duree(txt):
    """« 2 h », « 2 h 30 », « 1 h 30 », « 100 minutes », « 2 heures », « une heure et demie », « deux heures » -> minutes, ou None."""
    t = txt.strip()
    for mot, n in sorted(NOMBRES.items(), key=lambda x: -len(x[0])):
        t = re.sub(r"\b%s\b(?= (h|heures?|minutes?|min)\b)" % mot, str(n), t)
    g = re.match(r"^(\d+) (?:h|heures?)(?: et demie| (\d+)(?: min(?:utes?)?)?)?\b", t)
    if g:
        return int(g.group(1)) * 60 + (30 if "et demie" in g.group(0) else int(g.group(2) or 0))
    g = re.match(r"^(\d+) (?:min|minutes?)\b", t)
    return int(g.group(1)) if g else None


STUDIOS = {w for m in MARQUES for alt in m[1].split("|") for w in re.sub(r"[^a-z0-9 ]", "", alt).split()} - {"studio", "walt", "bro", "bros", "video", "century", "sky", "blue", "dream", "works"}
MARQUES_RX = "|".join("(?P<m%d>%s)" % (i, m[1]) for i, m in enumerate(MARQUES))
GENRES_COMPOSES = [(r"comedies? musicales?|films? musical|films? musicaux", ["Musique"]), (r"comedies? romantiques?", ["Comédie", "Romance"]),
                   (r"comedies? dramatiques?", ["Comédie", "Drame"])]
QUALITES_RX = [("4K", r"4k|uhd|ultra hd"), ("Dolby Vision", r"dolbyvision|dv"), ("HDR", r"hdr(?:10)?"), ("Atmos", r"atmos"), ("DTS:X", r"dtsx"), ("Remux", r"remux")]
NB_RX = r"(?:(\d+|deux|trois|quatre|cinq|dix) )?"
TRIS_RX = [("recent", r" (?:le |la |les )?%s(?:tout |toute |tous )?(?:derniers?|dernieres?)(?: sortie?s?| en date)?(?= )" % NB_RX),
           ("recent", r" (?:le |la |les )%splus recente?s?(?= )" % NB_RX),
           ("ancien", r" (?:le |la |les )%splus (?:vieux|vieilles?|anciens?|anciennes?)(?= )" % NB_RX),
           ("ancien", r" (?:le |la |les )%s(?:tout |toute )?(?:premiers?|premieres?)(?= )" % NB_RX),
           ("long", r" (?:le |la |les )%splus longs?(?:ues?)?(?= )" % NB_RX), ("court", r" (?:le |la |les )%splus courte?s?(?= )" % NB_RX),
           ("note", r" (?:le |la |les )%s(?:mieux|plus) (?:notee?s?|cotee?s?)(?= )" % NB_RX), ("note", r" (?:le |la |les )%smeilleure?s?(?= )" % NB_RX),
           ("note", r" (?:le |les )?top (\d+)(?= )")]
LIBELLES_TRI = {"recent": "le plus récent", "ancien": "le plus ancien", "long": "le plus long", "court": "le plus court", "note": "le mieux noté"}
LIBELLES_TRI_PL = {"recent": "les plus récents", "ancien": "les plus anciens", "long": "les plus longs", "court": "les plus courts", "note": "les mieux notés"}
ABREVIATIONS = [(r"\bqq ?(?:chose|ch|c)\b|\bqqchose\b|\bquelquechose\b", "quelque chose"), (r"\bsf\b", "sciencefiction"), (r"\bqq ?un\b", "quelqu un")]


def _litteraux(tables):
    """Mots simples (sans espace) cités par les tables de règles : « comedies? » -> comedie, comedies."""
    v = set()
    for table in tables:
        for rx, _ in table:
            for alt in rx.split("|"):
                g = re.fullmatch(r"([a-z]+)(s\?)?", alt)
                if g:
                    v.add(g.group(1))
                    if g.group(2):
                        v.add(g.group(1) + "s")
    return v


VOCABULAIRE = _litteraux([GENRES_MOTS, AMBIANCES_MOTS, LANGUES_MOTS]) | {"film", "films", "serie", "series"}
_CIBLES = sorted(w for w in VOCABULAIRE if len(w) >= 4 and w not in ("noir", "rire", "docu", "docus", "gore", "crime", "crimes"))
_CACHE_LEX = {}
MOTS_SUJETS = _litteraux([[(x[1], x[0]) for x in SUJETS]]) | {"heros", "superheros", "samourai", "samourais"}
_CIBLES += sorted(w for w in MOTS_SUJETS if len(w) >= 6 and w not in VOCABULAIRE)     # fautes de frappe : mots longs seulement (« vampirs »)
SUJETS_RX = re.compile(r"(?<= )(?:%s)(?= )" % "|".join("(?P<s%d>%s)" % (i, x[1]) for i, x in enumerate(SUJETS)))
# négation qui porte sur un sujet : « sans », « pas de film de », puis éventuellement une liste reliée par « ni » / « ou » / « et » (« sans horreur ni zombies »)
_ARTICLES = r"(?:(?:de|d|du|des|un|une|en|les|le|la|l|avec|sur|dans|films?|series?|histoires?|forcement|specialement|rien) )*"
SUJETS_NEG = re.compile(r" (?:pas|sans|sauf|ni|aucune?|evite|rien) %s(?:(?:§+|%s) (?:(?:ni|ou) %s|et (?:de |d )?))*$" % (_ARTICLES, "|".join(r for r, _ in GENRES_MOTS), _ARTICLES))
SUJETS_NEG_SEUL = re.compile(r" (?:mais |et |surtout |tout )?(?:pas|sans|sauf|ni|aucune?|evite|rien) %s(?:(?:§+|_) (?:(?:ni|ou) %s|et (?:de |d )?))*$" % (_ARTICLES, _ARTICLES))
SUJETS_ANNONCE = {"de", "d", "des", "avec", "sans", "sur", "dans", "pour", "ni", "en", "film", "films", "serie", "series", "au", "aux"}      # avant un mot qui est aussi un titre ou une saga
SUJETS_AMBIGUS = {"alien", "halloween", "dracula", "contagion", "survivant", "vikings"}    # titres très connus, même absents de la médiathèque : « alien » seul reste un titre
SUJETS_LIAISON = {"histoire", "histoires", "parle", "parlent", "parlant", "passe", "passent", "deroule", "autour", "monde"}


def proche(a, b):
    """Vrai si a et b diffèrent d'UNE faute de frappe : une lettre en trop, en moins, changée, ou deux lettres voisines inversées."""
    if a == b or abs(len(a) - len(b)) > 1:
        return a == b
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    if len(a) == len(b):
        return a[i + 1:] == b[i + 1:] or (a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:])
    court, long_ = (a, b) if len(a) < len(b) else (b, a)
    return court[i:] == long_[i + 1:]


def _mots_lexique(lex):
    """Par lexique (mis en cache, le lexique n'est jamais modifié) : mots des noms et des titres, nombre de titres par mot, noms par longueur."""
    cle = (id(lex), len(lex.get("personnes") or ()), len(lex.get("titres") or ()))
    if cle not in _CACHE_LEX:
        _CACHE_LEX.clear()
        mots, dans_titres, par_long, fam_long, multi = set(), {}, {}, {}, {}
        for nom in lex.get("personnes") or ():
            mots.update(nom.split())
            par_long.setdefault(len(nom), []).append(nom)
        for nom in lex.get("noms_famille") or ():
            fam_long.setdefault(len(nom), []).append(nom)
        for ti in lex.get("titres") or ():
            ws = set(ti.split())
            for w in ws:
                dans_titres[w] = dans_titres.get(w, 0) + 1
                if len(ws) >= 2:
                    multi.setdefault(w, []).append(" %s " % ti)
        noms_multi = {}                               # noms de personnes et de sagas qui contiennent un mot de sujet (« Noël Coward », « Dragon Ball »)
        for nom in list(lex.get("personnes") or ()) + list(lex.get("sagas") or ()):
            ws = nom.split()
            for w in ws if len(ws) >= 2 else ():
                if w in MOTS_SUJETS:
                    noms_multi.setdefault(w, []).append(" %s " % nom)
        _CACHE_LEX[cle] = {"noms_multi": noms_multi, "titres": set(lex.get("titres") or ()), "mots": mots | set(dans_titres), "dans_titres": dans_titres, "par_long": par_long, "fam_long": fam_long, "titres_multi": multi}
    return _CACHE_LEX[cle]


def _telephone(t, lex):
    """Texte normalisé tapé au pouce -> même texte, abréviations développées et fautes d'UNE lettre corrigées sur les mots du vocabulaire
    (« flim de guere » -> « film de guerre », « dr0le » -> « drole »). Un mot connu (nom, titre) ou qui suit « avec » n'est jamais touché."""
    for rx, par in ABREVIATIONS:
        t = re.sub(rx, par, t)
    connus = _mots_lexique(lex)["mots"]
    mots = t.split()
    for i, w in enumerate(mots):
        if w in VOCABULAIRE or w in VIDES or w in connus or w in STUDIOS or w in MOTS_SUJETS or len(w) < 4 or (i and mots[i - 1] == "avec"):
            continue
        if re.search(r"\d", w):
            if re.fullmatch(r"\d+[a-z]{0,3}", w) or not re.search(r"[a-z]", w):
                continue                                              # 4k, 90min, 70s, 2023
            x = w.translate(str.maketrans("01345", "oieas"))
            if x in VOCABULAIRE:
                mots[i] = x
            continue
        c = [v for v in _CIBLES if v[0] == w[0] and proche(w, v)] or [v for v in _CIBLES if proche(w, v)]
        if c and len({v.rstrip("s") for v in c}) == 1:
            mots[i] = c[0]
    return " ".join(mots)


DUREE_RX = r"((?:\d+|une?|deux|trois|quatre|cent|quatre vingt dix|quatre vingt|soixante) (?:h|heures?|min|minutes?)(?: et demie| \d+(?: min(?:utes?)?)?)?)"


# ------------------------------------------------------------------------------------------------------------------- compréhension
def comprendre(texte, lexique=None, maintenant=None):
    """Phrase -> critères du schéma, pastilles « ce que j'ai compris », mots non compris, repli sur le titre. Fonction pure."""
    lex = lexique or {}
    annee_ref = time.localtime(maintenant or time.time()).tm_year
    c, compris = defaut(), []
    brut = (texte or "").strip()
    t = " " + _telephone(norm(brut), lex) + " "
    pris, dits = [], []                             # dits : négations que le schéma ne sait pas exprimer (« pas en 4K ») : dites, jamais inversées
    pris = pris                                       # morceaux consommés (pour les mots non compris)

    def prendre(m, libelle=None, champ=None):
        pris.append(m.group(0) if hasattr(m, "group") else m)
        if libelle:
            compris.append({"champ": champ, "libelle": libelle})

    def ote(m):
        return " " + " ".join(["_"] * len(m.group(0).split())) + " "

    # 1. actions et intentions à titre (le reste de la phrase est le titre)
    actions = [
        (r"^ (?:marque|marquer|coche|cocher) (.+?) comme (?:deja )?vus? $", "marquer_vu"), (r"^ j ai deja vu (.+?) (?:coche le|cochez le|marque le) $", "marquer_vu"),
        (r"^ (?:ajoute|ajouter|mets|mettre|met) (.+?) (?:a|dans) ma liste(?: a regarder)? $", "ajouter_liste"),
        (r"^ (?:tu peux )?(?:me )?(?:demande|demander|telecharge|telecharger|recupere|recuperer) (.+?) $", "demander"),
        (r"^ (?:previens moi|previens|previens nous) (?:pour|quand) (.+?)(?: sort| sera disponible| arrive)? $", "prevenir"),
        (r"^ (?:dis moi|dites moi) quand (.+?) (?:sera disponible|sortira|sort|arrive) $", "prevenir"),
        (r"^ (.+?) pas pour moi $", "pas_pour_moi")]
    for rx, act in actions:
        g = re.match(rx, t)
        if g:
            ref = re.sub(r"^(le dernier|la derniere|le|la|les|l) ", "", g.group(1).strip())
            c["action"], c["titre_reference"] = act, ref
            compris.append({"champ": "action", "libelle": {"marquer_vu": "marquer comme vu", "ajouter_liste": "ajouter à ta liste", "demander": "demander",
                                                           "prevenir": "te prévenir", "pas_pour_moi": "pas pour toi"}[act] + " : " + ref})
            return {"criteres": c, "compris": compris, "non_compris": [], "repli_titre": None}
    g = re.match(r"^ (?:lance|mets|joue|lancer) (.+?) (?:sur|a) la (?:tele|tv|television) $", t)
    if g:
        c["intention"], c["titre_reference"] = "tv_lire", g.group(1).strip()
        compris.append({"champ": "intention", "libelle": "lancer sur la TV : " + c["titre_reference"]})
        return {"criteres": c, "compris": compris, "non_compris": [], "repli_titre": None}
    g = re.match(r"^ note (.+?) (j adore|j aime pas|j aime|je n aime pas|bof) $", t)
    if g:
        c["intention"], c["titre_reference"] = "noter", g.group(1).strip()
        c["note"] = {"j adore": "adore", "j aime": "aime"}.get(g.group(2), "aime_pas")
        compris.append({"champ": "intention", "libelle": "noter %s : %s" % (c["titre_reference"], c["note"])})
        return {"criteres": c, "compris": compris, "non_compris": [], "repli_titre": None}
    g = re.search(r" (?:comme|dans le genre de|du genre de|qui ressemble a|similaire a) (.+?) $", t)
    if g and not re.search(r" comme (?:deja )?vus? $", t):
        c["intention"], c["titre_reference"] = "similaire", g.group(1).strip()
        compris.append({"champ": "titre_reference", "libelle": "comme « %s »" % c["titre_reference"]})
        t = t[:g.start()] + " "

    # 2. vu / pas vu (avant la négation générale)
    for rx, val, qui in ((r" (?:que |qu )?(?:on|nous) (?:n )?(?:a|avons) (?:pas|jamais) (?:encore )?(?:vus?|vue|regardee?s?)", "non_vu", "foyer"),
                         (r" (?:que |qu )?(?:je |j )?(?:n )?(?:ai )?(?:pas|jamais) (?:encore )?(?:vus?|vue|vues|regardee?s?|commencee?s?)", "non_vu", "moi"),
                         (r" (?:jamais|pas encore|pas|non) vus?e?s?", "non_vu", "moi"),
                         (r" (?:que |qu )?(?:j ai|on a) deja vus?e?s?(?: et que j aimerais revoir)?| revoir| a revoir| deja vus?", "vu", "moi")):
        g = re.search(rx, t)
        if g:
            c["vu"], c["vu_qui"] = val, qui
            prendre(g, ("pas vu" if val == "non_vu" else "déjà vu") + (" par le foyer" if qui == "foyer" else " par toi"), "vu")
            t = t[:g.start()] + ote(g) + t[g.end():]
            break

    ml0, t0 = _mots_lexique(lex), t
    # 2 ter. sujets libres : AVANT le tri (« première guerre mondiale »), les durées et le type (« tueur en série » n'est pas une série). Seuls les
    #        sujets portés par la médiathèque (lexique) sont compris ; jamais pris dans un titre, un nom ou une saga connus (« Pirates des Caraïbes »).
    if lex.get("sujets"):
        t = _sujets(t, lex, ml0, c, compris, pris)

    # 2 bis. tri et nombre voulu (« le dernier », « le plus long », « les 3 meilleurs ») : avant les durées, les années et la note, qui
    #          liraient « long », « récent », « vieux », « mieux noté » comme des seuils. Jamais pris dans un titre connu (« Le Dernier Samouraï »).
    def dans_un_titre(g):
        return any(ti in t0 for w in g.group(0).split() if w not in VIDES for ti in ml0["titres_multi"].get(w, ()))

    for tri, rx in TRIS_RX:
        g = re.search(rx, t)
        if g and not c["tri"] and not dans_un_titre(g):
            nb = g.group(1)
            pluriel = g.group(0).startswith(" les ") or re.search(r"(?:derniers|dernieres|premiers|premieres|meilleurs|meilleures|notes|notees|recents|recentes|longs|longues|courts|courtes|vieilles|anciens|anciennes)$", g.group(0))
            c["tri"] = tri
            c["limite"] = min(20, int(nb) if nb and nb.isdigit() else NOMBRES.get(nb, 0)) if nb else (0 if pluriel else 1)
            prendre(g, ("les %d %s" % (c["limite"], LIBELLES_TRI_PL[tri][4:]) if c["limite"] > 1 else LIBELLES_TRI_PL[tri] if not c["limite"] else LIBELLES_TRI[tri]), "tri")
            t = t[:g.start()] + ote(g) + t[g.end():]

    # 3. durées
    g = re.search(r" entre %s et %s" % (DUREE_RX, DUREE_RX), t)
    if g and _duree(g.group(1)) and _duree(g.group(2)):
        c["duree_min_min"], c["duree_max_min"] = _duree(g.group(1)), _duree(g.group(2))
        prendre(g, "entre %s et %s" % (h(c["duree_min_min"]), h(c["duree_max_min"])), "duree")
        t = t[:g.start()] + ote(g) + t[g.end():]
    for rx, champ in ((r" (?:de |d )?(?:moins de|moins d|pas plus de|pas plus d|maximum|au plus|max) %s" % DUREE_RX, "duree_max_min"),
                      (r" (?:de |d )?%s (?:max|maximum|au plus|au maximum|grand maximum)" % DUREE_RX, "duree_max_min"),
                      (r" (?:de |d )?(?:plus de|plus d|au moins|minimum|au minimum) %s" % DUREE_RX, "duree_min_min"),
                      (r" (?:de |d )?%s (?:minimum|mini|au moins|au minimum|ou plus)(?= )" % DUREE_RX, "duree_min_min")):
        g = re.search(rx, t)
        if g and _duree(g.group(1)) and not c[champ]:
            c[champ] = _duree(g.group(1))
            prendre(g, ("moins de " if champ == "duree_max_min" else "plus de ") + h(c[champ]), "duree")
            t = t[:g.start()] + ote(g) + t[g.end():]
    serie_mot = re.search(r" (?:series?|feuilletons?|saisons?) ", t)
    g = re.search(r" (?:pas trop longs?u?e?s?|courte?s?|pas long(?:ue)?)(?= )", t)
    if g:
        if serie_mot:
            c["saisons_max"] = 3
            prendre(g, "3 saisons au plus", "saisons_max")
        elif not c["duree_max_min"]:
            c["duree_max_min"] = 120 if "pas" in g.group(0) else 100
            prendre(g, "court (moins de %s)" % h(c["duree_max_min"]), "duree")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(r" (?:tres )?longs?(?= )", t)
    if g and not serie_mot and not c["duree_min_min"]:
        c["duree_min_min"] = 150
        prendre(g, "long (plus de 2 h 30)", "duree")
        t = t[:g.start()] + ote(g) + t[g.end():]

    # 4. années
    g = re.search(r" (?:sortie?s? )?entre (\d{4}) et (\d{4})", t) or re.search(r" (?:de |en )?(\d{4}) ou (\d{4})", t)
    if g:
        c["annee_min"], c["annee_max"] = sorted((int(g.group(1)), int(g.group(2))))
        prendre(g, "de %d à %d" % (c["annee_min"], c["annee_max"]), "annee")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(r" (?:sortie?s? )?(?:apres|depuis) (\d{4})", t)
    if g:
        c["annee_min"] = int(g.group(1)) + (1 if "apres" in g.group(0) else 0)
        prendre(g, "après %s" % g.group(1), "annee")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(r" (?:d |de )?(?:sortie?s? )?avant (\d{4})", t)
    if g:
        c["annee_max"] = int(g.group(1)) - 1
        prendre(g, "avant %s" % g.group(1), "annee")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(r" (?:des |les )?annees (\d{2,4})| (\d{2})s ", t)
    if g:
        a = int(g.group(1) or g.group(2))
        c["decennie"] = a if a > 1000 else (1900 + a if a >= 20 else 2000 + a)
        prendre(g, "années %d" % c["decennie"], "decennie")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(r" (?:de |en |sortie? en )(19\d\d|20\d\d)(?= )", t)
    if g:
        c["annee_min"] = c["annee_max"] = int(g.group(1))
        prendre(g, "de %s" % g.group(1), "annee")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(r" pas (?:trop |tres |si |forcement )?(?:vieux|vieille|ancien|ancienne)s?(?= )", t)      # un âge nié n'est jamais lu à l'envers
    if g and not c["annee_min"]:
        c["annee_min"] = 1990
        prendre(g, "pas trop vieux (depuis 1990)", "annee")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(r" pas (?:trop |tres |si |forcement )?recente?s?(?= )", t)
    if g and not c["annee_max"]:
        c["annee_max"] = annee_ref - 5
        prendre(g, "pas trop récent (jusqu'à %d)" % c["annee_max"], "annee")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(r" (?:tres )?recente?s?| (?:qui vient de|vient de) sortir| nouveaute?s?", t)
    if g:
        c["annee_min"] = annee_ref - 2
        prendre(g, "récent (depuis %d)" % c["annee_min"], "annee")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(r" (?:vieux|ancien|classique)s?(?= )", t)
    if g and not c["annee_max"]:
        c["annee_max"] = 1979
        prendre(g, "ancien (avant 1980)", "annee")
        t = t[:g.start()] + ote(g) + t[g.end():]

    # 5. note publique
    g = re.search(r" (?:tres bien|bien|mieux) notee?s?| (?:chef d oeuvre|culte)s?| (?:note|notee?) (?:plus de|au moins) (\d+(?:[.,]\d)?)", t)
    if g:
        c["note_min"] = float(g.group(1).replace(",", ".")) if g.group(1) else (8.0 if re.search(r"tres bien|chef|culte", g.group(0)) else 7.0)
        prendre(g, "bien noté (%s/10 au moins)" % ("%g" % c["note_min"]), "note_min")
        t = t[:g.start()] + ote(g) + t[g.end():]

    # 5 bis. négation d'un critère que le schéma ne sait pas exclure (qualité, langue, sous-titres) : DITE, jamais appliquée à l'envers ;
    #         « pas pour les enfants » exclut le genre familial
    langues_rx = "|".join(r for r, _ in LANGUES_MOTS)
    g = re.search(r" (?:mais |et |surtout )?pas (?:forcement |specialement )?pour (?:les |des |mes )?(?:enfants|petits|gamins|gosses)(?= )", t)
    if g:
        if "Familial" not in c["exclure_genres"]:
            c["exclure_genres"].append("Familial")
        prendre(g, "pas pour les enfants", "exclure_genres")
        t = t[:g.start()] + ote(g) + t[g.end():]
    NEG = r" (?:mais |et |surtout )?(?:pas (?:forcement |specialement |besoin de |besoin d )?(?:en |de |d |du |des |un |une |les )?|sans |sauf (?:en |les |le |la )?|ni (?:en |de |d )?)"
    for q, rx in QUALITES_RX:                          # « pas en 4K » : exclusion de qualité
        g = re.search(NEG + r"(?:%s)(?= )" % rx, t)
        if g:
            c["exclure_qualite"].append(q)
            prendre(g, "pas en " + q, "exclure_qualite")
            t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(NEG + r"soustitres(?: en)?(?: francais)?(?= )", t)
    if g:                                              # « sans sous-titres » : rien à lire, donc une piste française
        c["sous_titres"] = "sans"
        prendre(g, "sans sous-titres à lire (piste française)", "sous_titres")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(NEG + r"(?:vf|version francaise)(?= )", t)
    if g:
        c["audio"] = "vo"
        prendre(g, "pas en version française", "audio")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(NEG + r"(?:vo(?:st|stfr)?|version originale)(?= )", t)
    if g:
        c["audio"] = "fr"
        prendre(g, "pas en version originale (en français)", "audio")
        t = t[:g.start()] + ote(g) + t[g.end():]
    for rx, lg in LANGUES_MOTS:                        # « pas américain » : le pays n'est pas connu, c'est la langue d'origine qui est exclue (et c'est dit)
        g = re.search(NEG + r"(?:films? |series? |cinema )?(?:%s)(?= )" % rx, t)
        if g and len(c["exclure_langues"]) < 3:
            c["exclure_langues"].append(lg)
            prendre(g, "pas %s (langue d'origine : le pays n'est pas connu)" % LIBELLES_LANGUE[lg], "exclure_langues")
            t = t[:g.start()] + ote(g) + t[g.end():]
    while True:                                        # « pas marvel », « sauf les disney »
        g = re.search(NEG + r"(?:films? |series? )?(?:studios? )?(?:%s)(?= )" % MARQUES_RX, t)
        if not g or dans_un_titre(g):
            break
        nom = next(MARQUES[i][0] for i in range(len(MARQUES)) if g.group("m%d" % i))
        if nom not in c["exclure_studios"] and len(c["exclure_studios"]) < 2:
            c["exclure_studios"].append(nom)
        prendre(g, "pas " + nom, "exclure_studios")
        t = t[:g.start()] + ote(g) + t[g.end():]
    for g in list(re.finditer(r" (?:du |des |de chez |chez |de |d |les |un |une )?(?:studios? )?(?:%s)(?: studios?| pictures| animation)?(?= )" % MARQUES_RX, t)):
        if dans_un_titre(g) or len(c["studios"]) >= 2:  # « un pixar », « du studio ghibli », « les marvel » (pas dans un titre connu : « Captain Marvel »)
            continue
        nom = next(MARQUES[i][0] for i in range(len(MARQUES)) if g.group("m%d" % i))
        if nom not in c["studios"]:
            c["studios"].append(nom)
            prendre(g, nom, "studios")
        t = t.replace(g.group(0), ote(g), 1)
    g = re.search(r" (?:en |d |de )?noir et blanc(?= )", t)
    if g:
        c["couleur"] = "noir_blanc"
        prendre(g, "en noir et blanc", "couleur")
        t = t[:g.start()] + ote(g) + t[g.end():]

    # 6. qualité, langue, sous-titres
    for rx, q in ((r" 4k| uhd| ultra hd", "4K"), (r" dolbyvision| dv(?= )", "Dolby Vision"), (r" hdr(?:10)?", "HDR"), (r" atmos", "Atmos"),
                  (r" dtsx", "DTS:X"), (r" remux", "Remux"), (r" (?:son )?sans perte| lossless| truehd| dtshd", "Sans perte")):
        g = re.search(rx + r"(?= )", t)
        if g:
            c["qualite"].append(q)
            prendre(g, q, "qualite")
            t = t[:g.start()] + ote(g) + t[g.end():]
    for rx in (r" (?:avec (?:du |un )?son|son) ", r" (?:en |avec (?:de l |l )?image) "):
        t = re.sub(rx, "  ", t) if c["qualite"] else t
    g = re.search(r" (?:avec (?:des )?|en )?soustitres(?: en)?(?: francais)?", t)
    if g:
        c["sous_titres"] = "fr"
        prendre(g, "sous-titres français", "sous_titres")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(r" (?:en )?vo(?:st|stfr)?(?= )| en version originale| en v o ", t)
    if g:
        c["audio"] = "vo"
        if "st" in g.group(0):
            c["sous_titres"] = "fr"
        prendre(g, "en version originale", "audio")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(r" (?:en )?vf(?= )| en francais(?= )| version francaise| double(?:e)? en francais", t)
    if g:
        c["audio"] = "fr"
        prendre(g, "en français", "audio")
        t = t[:g.start()] + ote(g) + t[g.end():]
    for rx, lg in LANGUES_MOTS:
        g = re.search(r" (?:%s)(?= )" % rx, t)
        if g:
            c["langue"] = lg
            prendre(g, LIBELLES_LANGUE[lg], "langue")
            t = t[:g.start()] + ote(g) + t[g.end():]
            break

    # 7. public
    g = re.search(r" (?:a regarder |a voir )?(?:avec|pour) (?:les |mes |des )?(?:enfants|petits|gamins|gosses)| pour enfants| en famille", t)
    if g:
        c["public"] = "enfants"
        prendre(g, "pour les enfants", "public")
        t = t[:g.start()] + ote(g) + t[g.end():]

    # 8. négations (genres exclus) : « pas d horreur », « sans guerre ni horreur », « tout sauf un film d animation », « mais pas une comedie »
    NEG_GENRES = [(r"comedies? musicales?", "Musique"), (r"comedies? romantiques?", "Romance")] + GENRES_MOTS
    neg = re.compile(r" (?:surtout |mais |et )?(?:pas (?:de |d |du |des |un |une )?|sans rien (?:de |d )|sans |sauf |tout sauf |ni |rien de |rien d |aucun |aucune |evite (?:les )?)")
    while True:
        g = neg.search(t)
        if not g:
            break
        fin, exclus, k = g.end(), [], g.end()
        while True:
            reste = t[k:]
            m = re.match(r"(?:(?:un |une |le |la |les |des |de |d |du )?(?:films? |series? )?(?:d |de |du )?)?(%s)(?= )" %
                         "|".join(r for r, _ in NEG_GENRES), reste)
            if not m:
                break
            gen = next(gn for r, gn in NEG_GENRES if re.fullmatch(r, m.group(1)))
            exclus.append(gen)
            k += m.end()
            m2 = re.match(r" ?(?:ni |ou |, |et )", t[k:])
            if not m2:
                break
            k += m2.end()
        if exclus:
            for gx in exclus:
                if gx not in c["exclure_genres"]:
                    c["exclure_genres"].append(gx)
            pris.append(t[g.start():k])
            compris.append({"champ": "exclure_genres", "libelle": "sans " + " ni ".join(x.lower() for x in exclus)})
            t = t[:g.start()] + " " + " ".join(["_"] * len(t[g.start():k].split())) + " " + t[k:]
        else:
            t = t[:g.start()] + " ¤ " + t[fin:]          # négation sans genre : laissée (mot non compris si rien d'autre)

    # 9. sorte et type
    for rx, sorte, typ in ((r" (?:un |une |des |les )?films? d animation", "animation", "movie"), (r" (?:un |une |des |les )?dessins? animes?", "animation", "tous"),
                           (r" (?:un |une |des |les )?animes?(?= )(?! japonais)", "anime", "tous"),
                           (r" (?:un |une |des |les )?documentaires?| docus?(?= )", "documentaire", "tous")):
        g = re.search(rx, t)
        if g:
            c["sorte"], c["type"] = sorte, typ
            prendre(g, {"anime": "animé", "documentaire": "documentaire", "animation": "film d'animation"}[sorte], "sorte")
            t = t[:g.start()] + ote(g) + t[g.end():]
            break
    g = re.search(r" (?:un |une |des |les |la |le )?(?:films?|longs? metrages?|cinema)(?= )", t)
    if g and c["sorte"] == "toutes":
        c["type"] = "movie"
        prendre(g, "film", "type")
        t = t[:g.start()] + ote(g) + t[g.end():]
    g = re.search(r" (?:un |une |des |les |la |le )?(?:series?|feuilletons?)(?= )", t)
    if g and c["sorte"] == "toutes":
        c["type"] = "tv"
        prendre(g, "série", "type")
        t = t[:g.start()] + ote(g) + t[g.end():]

    # 10. genres et ambiances (après négation : ce qui reste est voulu) ; les genres composés d'abord (« comédie musicale » n'est pas une comédie)
    for rx, gns in GENRES_COMPOSES:
        g = re.search(r" (?:d |de |du )?(?:%s)(?= )" % rx, t)
        if g:
            for gn in gns:
                if gn not in c["genres"] and gn not in c["exclure_genres"] and len(c["genres"]) < 3:
                    c["genres"].append(gn)
            prendre(g, " + ".join(x.lower() for x in gns) if len(gns) > 1 else "comédie musicale", "genres")
            t = t[:g.start()] + ote(g) + t[g.end():]
    for rx, gn in GENRES_MOTS:
        g = re.search(r" (?:d |de |du )?(?:%s)(?= )" % rx, t)
        if g and gn not in c["exclure_genres"]:
            if gn == "Documentaire":
                c["sorte"] = "documentaire"
                prendre(g, "documentaire", "sorte")
            elif gn == "Familial" and c["public"] == "enfants":
                prendre(g)
            elif len(c["genres"]) < 3:
                c["genres"].append(gn)
                prendre(g, gn.lower(), "genres")
            t = t[:g.start()] + ote(g) + t[g.end():]
    for rx, amb in AMBIANCES_MOTS:
        g = re.search(r" (?:quelque chose de |un truc |de |d )?(?:%s)(?= )" % rx, t)
        if g and len(c["ambiances"]) < 2:
            c["ambiances"].append(amb)
            prendre(g, {"feel-good": "qui fait du bien", "drole": "drôle", "reflechi": "qui fait réfléchir"}.get(amb, amb), "ambiances")
            t = t[:g.start()] + ote(g) + t[g.end():]

    # 10 bis. saga (« le dernier star wars », « la saga harry potter ») : nom connu du lexique, seulement avec un tri ou un mot qui l'annonce
    sagas = lex.get("sagas") or {}
    if sagas:
        ms = t.split()
        for n in (6, 5, 4, 3, 2, 1):
            for i in range(0, len(ms) - n + 1):
                seg = " ".join(ms[i:i + n])
                if seg not in sagas or (n == 1 and len(seg) < 4) or c["saga"]:
                    continue
                j = i - 1 if i and ms[i - 1] in ("le", "la", "les", "l", "du", "des", "de", "d") else i
                annonce = j and ms[j - 1] in ("saga", "sagas", "trilogie", "collection", "serie", "integrale", "tous", "toute", "toutes")
                if c["tri"] or annonce:
                    c["saga"] = (lex.get("sagas_affichage") or {}).get(seg) or seg.title()
                    compris.append({"champ": "saga", "libelle": "saga " + c["saga"]})
                    pris.append(seg)
                    deb = j - 1 if annonce and ms[j - 1] in ("saga", "sagas", "trilogie", "collection", "integrale") else i
                    ms[deb:i + n] = ["_"] * (i + n - deb)
        t = " " + " ".join(ms) + " "

    # 11. personnes (lexique : noms connus de la médiathèque et de l'index ; sinon nom propre écrit avec majuscules après « avec » / « de »)
    noms = (lex.get("personnes") or {})
    famille = (lex.get("noms_famille") or {})
    ml = _mots_lexique(lex)
    mots_t = t.split()
    trouvees, inconnus = [], {}

    def libre(w):                                    # mot encore disponible pour un nom (ni consommé, ni mot de liaison, ni mot du vocabulaire)
        return w.isalpha() and w not in VIDES and w not in VOCABULAIRE and w not in STUDIOS and w not in MOTS_SUJETS

    def seul(k):                                     # le mot k, pris seul, désigne-t-il quelqu'un par son nom de famille ?
        return 0 <= k < len(mots_t) and len(mots_t[k]) >= 4 and mots_t[k] not in VIDES and famille.get(mots_t[k])

    i = 0
    while i < len(mots_t):
        pris_ici = False
        for n in (4, 3, 2, 1):
            if i + n > len(mots_t):
                continue
            seg = " ".join(mots_t[i:i + n])
            if n == 1 and (len(seg) < 4 or seg in VIDES or seg in ("_",) or seg in STUDIOS):
                continue
            nom = None
            avant = mots_t[i - 1] if i else ""
            titre_connu = seg in (lex.get("titres") or ()) and avant not in ("avec", "de", "un", "une", "par", "d")
            if seg in noms and not (titre_connu and n == 1):
                nom = seg
            elif n <= 2 and not titre_connu:
                nom = famille.get(seg)
                if nom and n == 1:
                    # un nom de famille seul ne vaut une personne que s'il est sûr : pas collé à un autre nom de famille d'une AUTRE personne
                    # (« james bond » n'est pas deux personnes), et pas un mot courant des titres porté par un inconnu (« noël », « blanc »)
                    voisin = [famille.get(mots_t[k]) for k in (i - 1, i + 1) if seul(k)]
                    if any(v != nom for v in voisin) or (len(noms.get(nom) or ()) < 2 and ml["dans_titres"].get(seg, 0) >= 2):
                        nom = None
            if not nom and n == 2 and all(libre(w) for w in mots_t[i:i + 2]):
                colle = "".join(mots_t[i:i + 2])     # « di caprio » -> dicaprio ; puis faute d'une lettre sur un nom complet (« scarlett johanson »)
                nom = famille.get(colle) or (colle if colle in noms else None)
                if not nom and len(seg) >= 8:
                    c1 = [x for d in (-1, 0, 1) for x in ml["par_long"].get(len(seg) + d, ()) if x[0] == seg[0] and proche(seg, x)]
                    nom = c1[0] if len(c1) == 1 else None
            if not nom and n == 1 and len(seg) >= 7 and libre(seg) and seg not in ml["mots"]:
                c1 = [x for d in (-1, 0, 1) for x in ml["fam_long"].get(len(seg) + d, ()) if x[0] == seg[0] and proche(seg, x)]
                nom = famille.get(c1[0]) if len(c1) == 1 else None
            if nom:
                trouvees.append(nom)
                pris.append(seg)
                mots_t[i:i + n] = ["_"] * n
                i += n
                pris_ici = True
                break
        if not pris_ici:
            i += 1
    t = " " + " ".join(mots_t) + " "
    if not trouvees:                                 # nom inconnu : majuscules dans la phrase d'origine après « avec » / « de » / « un »
        for g in re.finditer(r"\b(?:avec|de|d'|un|une)\s*((?:[A-ZÉÈ][\w\-éèëêïîôöüç]+)(?:\s+(?:de\s+|du\s+|van\s+|von\s+)?[A-ZÉÈ][\w\-éèëêïîôöüç]+){0,2})", brut):
            nm = g.group(1)
            nn = norm(nm)
            if nn.split()[0] in VIDES or any(re.fullmatch(r, nn) for r, _ in GENRES_MOTS) or nn in ("dolbyvision", "atmos", "remux", "tv"):
                continue
            if not re.search(r"\b%s\b" % re.escape(nn), t):
                continue
            trouvees.append(nn)
            inconnus[nn] = nm
            pris.append(nn)
            t = re.sub(r"\b%s\b" % re.escape(nn), " ".join(["_"] * len(nn.split())), t)
    mots_t = t.split()
    if not trouvees and "avec" in mots_t:                         # « avec louis de funes » tapé sans majuscules : nom inconnu de la médiathèque, pris tel qu'écrit
        k = mots_t.index("avec") + 1
        nm = []
        while k < len(mots_t) and len(nm) < 4 and (libre(mots_t[k]) or (nm and mots_t[k] in ("de", "du", "di", "van", "von", "le", "la"))):
            nm.append(mots_t[k])
            k += 1
        while nm and nm[-1] in ("de", "du", "di", "van", "von", "le", "la"):
            nm.pop()
        if nm and len(nm[0]) >= 3 and not any(w in ml["dans_titres"] and len(nm) == 1 for w in nm):
            nn = " ".join(nm)
            trouvees.append(nn)
            inconnus[nn] = " ".join(w if w in ("de", "du", "di", "van", "von", "le", "la") else w.capitalize() for w in nm)
            pris.append(nn)
            j = mots_t.index("avec") + 1
            mots_t[j:j + len(nm)] = ["_"] * len(nm)
            t = " " + " ".join(mots_t) + " "
    for nm in trouvees[:3]:
        aff = (lex.get("affichage") or {}).get(nm) or inconnus.get(nm) or nm.title()
        if aff not in c["personnes"]:
            c["personnes"].append(aff)
            compris.append({"champ": "personnes", "libelle": ("de " if (lex.get("roles") or {}).get(nm) == "realisateur" else "avec ") + aff})
    t = re.sub(r" (?:et|avec|de|d|un|une) (?=_)", " _ ", t)

    # 12. intention sans critère
    if re.search(r" (?:ce soir|pour ce soir) ", " " + norm(brut) + " ") and not compris:
        c["intention"] = "ce_soir"
        compris.append({"champ": "intention", "libelle": "pour ce soir"})
    restants = [w for w in t.split() if w not in VIDES and w not in ("_", "¤") and not w.isdigit() and len(w) > 1]
    restants = [w for w in restants if w not in ("film", "films", "serie", "series", "quelque", "chose", "soir", "regarder", "voir", "aimerais", "revoir",
                                                  "sorti", "sortie", "sortis", "pas", "jamais", "encore", "notre", "ensemble", "maximum", "max")]
    if c["sujets"] or c["exclure_sujets"]:
        restants = [w for w in restants if w not in SUJETS_LIAISON]
        if restants and {x["champ"] for x in compris} == {"sujets"} and not re.search(
                r" (?:films?|series?|histoires?|truc|chose|avec|sur|dans|envie|veux|voudrais|regarder|voir|cherche|trouve|propose|bon|bonne) ", " " + norm(brut) + " "):
            c, compris = defaut(), []                    # un sujet seul au milieu de mots inconnus (« l'attaque des dragons rouges ») : c'est un titre
    if restants and {x["champ"] for x in compris} <= {"tri", "type"} and c["tri"]:
        c, compris = defaut(), []                        # un tri seul et des mots inconnus (« le dernier samouraï ») : c'est un titre, pas un tri
    restants += dits
    if not compris and not restants:
        return {"criteres": c, "compris": [], "non_compris": [], "repli_titre": None}
    if not compris:
        if re.search(r"\b(quelle?s?|quel|qui|combien|pourquoi|comment|ou est)\b", norm(brut)) and not re.search(r"\b(film|serie|regarder|voir|episode|saison)\b", norm(brut)):
            c["intention"] = "hors_sujet"
            return {"criteres": c, "compris": [{"champ": "intention", "libelle": "hors sujet"}], "non_compris": [], "repli_titre": None}
        c["titre_reference"] = brut[:80]
        return {"criteres": c, "compris": [], "non_compris": restants, "repli_titre": brut}
    return {"criteres": c, "compris": compris, "non_compris": restants, "repli_titre": None}


def _sujets(t, lex, ml, c, compris, pris):
    """Sujets libres et sujets refusés de la phrase t (normalisée, encadrée d'espaces) -> t où ce qui est compris est remplacé par « _ »."""
    portes, vus = lex["sujets"], []
    if t.strip() in ml["titres"]:                         # la phrase entière est un titre connu (« dragons ») : recherche par titre
        return t
    for g in SUJETS_RX.finditer(t):
        nom = NOMS_SUJETS[int(g.lastgroup[1:])]
        mot, mots = g.group(0), g.group(0).split()
        if not portes.get(nom):
            continue
        if any(x in t and x.split() != mots and not set(x.split()) - set(mots) <= VIDES for w in mots for x in ml["titres_multi"].get(w, ())):
            continue
        if any(x in t for w in mots for x in ml["noms_multi"].get(w, ())):
            continue
        avant = t[:g.start()].split()
        while len(avant) > 1 and avant[-1] in ("le", "la", "l", "les", "un", "une"):      # « dans la jungle », « avec un alien »
            avant.pop()
        if (mot in SUJETS_AMBIGUS or mot in ml["titres"] or mot in (lex.get("sagas") or ())) and (
                not avant or avant[-1] not in SUJETS_ANNONCE or (mot in SUJETS_AMBIGUS and avant[-1] in ("film", "films", "serie", "series"))):
            continue
        vus.append((g.start(), g.end(), nom))
    if not vus:
        return t
    marque = list(t)
    for a, b, _ in vus:
        marque[a:b] = "§" * (b - a)
    marque = "".join(marque)
    for a, b, nom in vus:
        nie = SUJETS_NEG.search(marque[:a])
        champ = "exclure_sujets" if nie else "sujets"
        if nom not in c["sujets"] + c["exclure_sujets"] and len(c[champ]) < 3:
            c[champ].append(nom)
            compris.append({"champ": champ, "libelle": ("sans " if nie else "") + nom})
        pris.append(t[a:b])
    for a, b, nom in reversed(vus):                       # de droite à gauche : les positions restent justes
        deb = a
        if nom in c["exclure_sujets"]:
            g = SUJETS_NEG_SEUL.search(marque[:a])        # le mot de négation n'est consommé que s'il ne porte sur rien d'autre (pas de genre entre les deux)
            if g and "§" not in marque[g.start():a]:
                deb = g.start() + 1
        t = t[:deb] + " ".join(["_"] * len(t[deb:b].split())) + t[b:]
        marque = marque[:deb] + " ".join(["_"] * len(marque[deb:b].split())) + marque[b:]
    return t


def h(m):
    return "%d h%s" % (m // 60, (" %02d" % (m % 60)) if m % 60 else "") if m >= 60 else "%d min" % m


# ------------------------------------------------------------------------------------------------------------------- filtre
GENRE_RX = {"Action": r"action", "Aventure": r"aventure|adventure", "Science-Fiction": r"science-fiction", "Fantastique": r"fantastique|fantasy",
            "Guerre": r"guerre", "Crime": r"crime|policier", "Familial": r"familial|kids|enfants", "Animation": r"animation",
            "Comédie": r"com[ée]die", "Drame": r"drame", "Horreur": r"horreur", "Thriller": r"thriller", "Romance": r"romance",
            "Western": r"western", "Histoire": r"histoire", "Musique": r"musique|musical", "Mystère": r"myst[èe]re", "Documentaire": r"documentaire"}
NORDIQUE = {"da", "sv", "no", "fi", "is"}


def _a_genre(it, g):
    return any(re.search(GENRE_RX.get(g, re.escape(g.lower())), x.lower()) for x in it.get("genres") or [])


def _vu(it, profil, qui, adultes):
    v = it.get("vu") or {}
    if qui == "foyer":
        return any(v.get(p) for p in (adultes or [profil]))
    return bool(v.get(profil))


def tests(c, profil, adultes, lex=None):
    """[(nom du critère, libellé, fonction item -> bool)] : un critère par ligne, tous combinés (ET)."""
    L = []
    if c["type"] != "tous":
        L.append(("type", "film" if c["type"] == "movie" else "série", lambda it: it["type"] == c["type"]))
    if c["sorte"] != "toutes":
        L.append(("sorte", c["sorte"], lambda it: it["sorte"] == c["sorte"] or (c["sorte"] == "animation" and _a_genre(it, "Animation"))))
    for g in c["genres"]:
        L.append(("genre", g.lower(), lambda it, g=g: _a_genre(it, g)))
    for g in c["exclure_genres"]:
        L.append(("exclure", "sans " + g.lower(), lambda it, g=g: not _a_genre(it, g)))
    if c["ambiances"]:
        gs = set().union(*(AMBIANCES[a] for a in c["ambiances"]))
        L.append(("ambiance", " / ".join(c["ambiances"]), lambda it: any(_a_genre(it, g) for g in gs)))
    if c["duree_max_min"]:
        L.append(("duree_max", "moins de " + h(c["duree_max_min"]), lambda it: it["type"] == "tv" or (it.get("duree_min") or 999) <= c["duree_max_min"]))
    if c["duree_min_min"]:
        L.append(("duree_min", "plus de " + h(c["duree_min_min"]), lambda it: it["type"] == "movie" and (it.get("duree_min") or 0) >= c["duree_min_min"]))
    if c["saisons_max"]:
        L.append(("saisons", "%d saisons au plus" % c["saisons_max"], lambda it: (it.get("saisons") or 0) and it["saisons"] <= c["saisons_max"]))
    if c["annee_min"]:
        L.append(("annee_min", "depuis %d" % c["annee_min"], lambda it: (it.get("annee") or 0) >= c["annee_min"]))
    if c["annee_max"]:
        L.append(("annee_max", "jusqu'à %d" % c["annee_max"], lambda it: 0 < (it.get("annee") or 0) <= c["annee_max"]))
    if c["decennie"]:
        L.append(("decennie", "années %d" % c["decennie"], lambda it: c["decennie"] <= (it.get("annee") or 0) < c["decennie"] + 10))
    if c["note_min"]:
        L.append(("note", "note %g au moins" % c["note_min"], lambda it: (it.get("note") or 0) >= c["note_min"]))
    q = c["qualite"]
    QT = {"4K": ("4K", "4K", lambda it: (it.get("image") or 0) >= 4), "HDR": ("HDR", "HDR", lambda it: (it.get("image") or 0) >= 5 or bool(it.get("dv"))),
          "Dolby Vision": ("DV", "Dolby Vision", lambda it: bool(it.get("dv")) or (it.get("image") or 0) >= 6),
          "Atmos": ("atmos", "Atmos ou DTS:X", lambda it: (it.get("son") or 0) in (3, 5)), "DTS:X": ("atmos", "Atmos ou DTS:X", lambda it: (it.get("son") or 0) in (3, 5)),
          "Sans perte": ("sans_perte", "son sans perte", lambda it: (it.get("son") or 0) >= 4), "Remux": ("remux", "remux", lambda it: bool(it.get("remux")))}
    for x in ("4K", "HDR", "Dolby Vision", "Atmos" if "Atmos" in q else "DTS:X", "Sans perte", "Remux"):
        if x in q:
            L.append(QT[x])
    for x in c.get("exclure_qualite") or []:            # « pas en 4K » : le contraire exact du critère voulu, sur les titres de la médiathèque
        L.append(("sans_" + QT[x][0], "pas en " + x, lambda it, f=QT[x][2]: not f(it)))
    for m in c.get("studios") or []:
        L.append(("studio", m, lambda it, m=m: m in (it.get("studios") or ())))
    for m in c.get("exclure_studios") or []:
        L.append(("sans_studio", "pas " + m, lambda it, m=m: m not in (it.get("studios") or ())))
    if c.get("saga"):
        cs = set((lex or {}).get("sagas", {}).get(norm(c["saga"])) or [])
        L.append(("saga", "saga " + c["saga"], lambda it: it["cle"] in cs or norm(it.get("saga") or "") == norm(c["saga"])))
    for lg in c.get("exclure_langues") or []:           # langue d'origine inconnue : gardé (on n'écarte pas ce qu'on ne sait pas)
        L.append(("sans_langue", "pas " + LIBELLES_LANGUE.get(lg, lg), lambda it, lg=lg: not ((it.get("langue_orig") in NORDIQUE) if lg == "nordique" else it.get("langue_orig") == lg)))
    for x in c.get("sujets") or []:
        L.append(("sujet", x, lambda it, x=x: x in (it.get("sujets") or ())))
    for x in c.get("exclure_sujets") or []:             # titre sans mot-clé : gardé (on n'écarte pas ce qu'on ne sait pas)
        L.append(("sans_sujet", "sans " + x, lambda it, x=x: x not in (it.get("sujets") or ())))
    if c.get("couleur") == "noir_blanc":
        L.append(("couleur", "en noir et blanc", lambda it: bool(it.get("nb"))))
    if c["sous_titres"] == "sans":
        L.append(("sous_titres", "sans sous-titres à lire (piste française)", lambda it: "fre" in (it.get("langues") or [])))
    if c.get("tri") in ("long", "court"):
        L.append(("tri", "durée connue", lambda it: it["type"] == "movie" and bool(it.get("duree_min"))))
    if c.get("tri") == "note":
        L.append(("tri", "note connue", lambda it: bool(it.get("note"))))
    if c.get("tri") in ("recent", "ancien"):
        L.append(("tri", "année connue", lambda it: bool(it.get("annee"))))
    if c["langue"] != "indifferent":
        lg = c["langue"]
        L.append(("langue", LIBELLES_LANGUE.get(lg, lg), lambda it: (it.get("langue_orig") in NORDIQUE) if lg == "nordique" else it.get("langue_orig") == lg))
    if c["audio"] == "fr":
        L.append(("audio", "en français", lambda it: "fre" in (it.get("langues") or [])))
    if c["audio"] == "vo":
        L.append(("audio", "en VO", lambda it: bool(it.get("langues")) and any(x != "fre" for x in it.get("langues") or [])))
    if c["sous_titres"] == "fr":
        L.append(("sous_titres", "sous-titres français", lambda it: "fre" in (it.get("sous_titres") or [])))
    if c["vu"] != "indifferent":
        voulu = c["vu"] == "vu"
        L.append(("vu", ("déjà vu" if voulu else "pas vu") + (" par le foyer" if c["vu_qui"] == "foyer" else ""),
                  lambda it: it["ou"] == "mediatheque" and _vu(it, profil, c["vu_qui"], adultes) == voulu if voulu
                  else not _vu(it, profil, c["vu_qui"], adultes)))
    if c["public"] == "enfants" or profil == "enfants":
        L.append(("enfants", "pour les enfants", lambda it: bool(it.get("enfants"))))
    if c["source"] == "mediatheque":
        L.append(("source", "chez toi", lambda it: it["ou"] == "mediatheque"))
    elif c["source"] == "a_demander":
        L.append(("source", "à demander", lambda it: it["ou"] == "ailleurs"))
    elif c["source"] == "streaming":
        L.append(("source", "à regarder tout de suite", lambda it: it["ou"] in ("arte", "mediatheque")))
    for nom in c["personnes"]:
        cles = personne_cles(nom, lex or {})
        L.append(("personne", nom, lambda it, cles=cles: it["cle"] in cles))
    return L


def personne_cles(nom, lex):
    n = norm(nom)
    p = lex.get("personnes") or {}
    full = n if n in p else (lex.get("noms_famille") or {}).get(n)
    return set(p.get(full) or [])


TRI_CLES = {"recent": lambda it: -(it.get("annee") or 0), "ancien": lambda it: it.get("annee") or 9999, "long": lambda it: -(it.get("duree_min") or 0),
            "court": lambda it: it.get("duree_min") or 9999, "note": lambda it: -(it.get("note") or 0)}


def _gouts_ecartes(gouts, sorte, champ):
    return [x.get(champ) for x in ((gouts or {}).get(sorte) or {}).get("ecartes") or [] if isinstance(x, dict) and x.get(champ)]


def filtrer(c, catalogue, profil="parent", adultes=None, lex=None, n_max=20, gouts=None):
    """Critères combinés -> résultats (chez toi d'abord, puis le tri demandé, sinon note puis année). Rien trouvé : dit quel critère bloque,
    et combien de résultats si on le retire (ou si on accepte 15 min de plus).
    gouts (facultatif) : contenu de intelligence/gouts/<profil>.json. Un titre écarté n'est jamais proposé ; un genre ou une personne
    écartés sont relégués en fin de liste, sauf s'ils sont demandés dans la phrase. Le bloc « gouts » du résultat dit ce qui a été fait."""
    L = tests(c, profil, adultes, lex)
    ok = [it for it in catalogue if all(f(it) for _, _, f in L)]
    tri = TRI_CLES.get(c.get("tri") or "")
    ok.sort(key=(lambda it: (it["ou"] != "mediatheque", tri(it), -(it.get("note") or 0), it["titre"])) if tri else
            (lambda it: (it["ou"] != "mediatheque", -(it.get("note") or 0), -(it.get("annee") or 0), it["titre"])))
    bloc = None
    if gouts:
        titres = set(_gouts_ecartes(gouts, "titres", "cle"))
        n0 = len(ok)
        ok = [it for it in ok if it["cle"] not in titres]
        demandes = set(c["genres"]) | ({"Animation"} if c["sorte"] in ("animation", "anime") else set()) | ({"Documentaire"} if c["sorte"] == "documentaire" else set()) | \
            ({"Familial"} if c["public"] == "enfants" else set())
        genres = [g for g in _gouts_ecartes(gouts, "genres", "valeur") if g not in demandes]
        voulues = {norm(p) for p in c["personnes"]}
        cles_p = set()
        for p in _gouts_ecartes(gouts, "personnes", "valeur"):
            if norm(p) not in voulues and not any(norm(p) in v or v in norm(p) for v in voulues):
                cles_p |= personne_cles(p, lex or {})
        bas = [it for it in ok if it["cle"] in cles_p or any(_a_genre(it, g) for g in genres)]
        if bas:
            ids = {id(it) for it in bas}
            ok = [it for it in ok if id(it) not in ids] + bas
        bloc = {"retires": n0 - len(ok), "relegues": len(bas),
                "phrase": " ; ".join(x for x in ("%d titre(s) écarté(s) par toi, non proposé(s)" % (n0 - len(ok)) if n0 - len(ok) else "",
                                                 "%d titre(s) mis en fin de liste (genre ou personne que tu as écartés)" % len(bas) if bas else "") if x) or None}
    n_avant = len(ok)
    if c.get("limite"):
        ok = ok[:c["limite"]]
    res = {"items": ok[:n_max], "n": len(ok), "bloquant": None, "relachements": []}
    if c.get("limite"):
        res["n_avant_limite"] = n_avant
    if bloc:
        res["gouts"] = bloc
    if not ok and L:
        for i, (nom, lib, _) in enumerate(L):
            if nom in ("enfants",):
                continue
            n = sum(1 for it in catalogue if all(f(it) for j, (_, _, f) in enumerate(L) if j != i))
            if n:
                res["relachements"].append({"sans": lib, "n": n})
        if c["duree_max_min"]:
            c2 = dict(c, duree_max_min=c["duree_max_min"] + 15)
            n = sum(1 for it in catalogue if all(f(it) for _, _, f in tests(c2, profil, adultes, lex)))
            if n:
                res["relachements"].append({"sans": "moins de %s si on accepte %s" % (h(c["duree_max_min"]), h(c2["duree_max_min"])), "n": n})
        res["relachements"].sort(key=lambda x: -x["n"])
        tout = " · ".join(lib for _, lib, _ in L)
        res["bloquant"] = "Rien ne répond à tout : %s." % tout + (
            " %s." % " ; ".join("%d si on retire « %s »" % (r["n"], r["sans"]) for r in res["relachements"][:2]) if res["relachements"] else "")
        if not res["relachements"]:                  # plusieurs critères bloquent : dire où la liste tombe à zéro
            reste, avant = list(catalogue), None
            for nom, lib, f in L:
                n0 = len(reste)
                reste = [it for it in reste if f(it)]
                if not reste:
                    res["bloquant"] += " Ça bloque à « %s » : %d titre(s) avant ce critère, aucun après." % (lib, n0)
                    break
    return res


def chercher(texte, catalogue, lexique, profil="parent", adultes=None, maintenant=None, n_max=20, gouts=None):
    """Phrase -> compris + résultats + explication. Pour la page et pour l'assistant (même moteur)."""
    r = comprendre(texte, lexique, maintenant)
    if r["repli_titre"] or r["criteres"]["action"] != "aucune" or r["criteres"]["intention"] in ("tv_lire", "noter", "hors_sujet", "similaire"):
        return dict(r, items=[], n=0, bloquant=None, relachements=[])
    f = filtrer(r["criteres"], catalogue, profil, adultes, lexique, n_max, gouts)
    return dict(r, **f)


# ------------------------------------------------------------------------------------------------------------------- catalogue
RACINE = os.environ.get("INTEL_RACINE", "/srv/media-stack")
DATA = os.path.join(RACINE, "config/demandes/data")
CATALOGUE_F = os.path.join(DATA, "intelligence/recherche/catalogue-criteres.json")
LANG_ARR = {1: "en", 2: "fr", 3: "es", 4: "de", 5: "it", 6: "da", 8: "ja", 9: "is", 10: "zh", 11: "ru", 14: "sv", 15: "no", 16: "fi", 21: "ko"}


def _lire(p, d=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return d


def _arr(db, req):
    try:
        c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
        try:
            return c.execute(req).fetchall()
        finally:
            c.close()
    except sqlite3.Error:
        return []


def _note(js):
    try:
        d = json.loads(js or "{}")
    except ValueError:
        return None
    if "value" in d:
        return d.get("value") or None
    for k in ("tmdb", "imdb", "trakt"):
        v = (d.get(k) or {}).get("value")
        if v and (d.get(k) or {}).get("votes", 1):
            return round(float(v), 1)
    return None


def marques_de(studio, mots_cles):
    """Studio (texte de Radarr) ou chaîne (Sonarr) + mots-clés -> marques du schéma (« Walt Disney Pictures » -> Disney)."""
    st = (studio or "").lower()
    return [nom for nom, _, rx, kws in MARQUES if (st and re.search(rx, st)) or any(k in mots_cles for k in kws)]


def sujets_de(mots_cles, resume=None):
    """Mots-clés TMDb (films) ou, à défaut, résumé (séries : Sonarr n'a pas de mots-clés) -> sujets du schéma."""
    if mots_cles:
        return [n for n, rx, _ in SUJETS_CLES if any(rx.fullmatch(k) for k in mots_cles)]
    return [n for n, _, sy in SUJETS_CLES if sy and sy.search(resume)] if resume else []


def construire_catalogue(racine=RACINE):
    """Catalogue et lexique à partir des fichiers de la station (lecture seule). -> {"maj", "items": [...], "lexique": {...}}."""
    data = os.path.join(racine, "config/demandes/data")
    idx = _lire(os.path.join(data, "fonctions/fiches/index.json"), {}) or {}
    rech = _lire(os.path.join(data, "intelligence/recherche/index.json"), {}) or {}
    notes, langs, studios, studio_brut, saga_de, nb, sujets = {}, {}, {}, {}, {}, set(), {}
    for tm, rat, lg, st, col, kw in _arr(os.path.join(racine, "config/radarr/radarr.db"),
                                         "select TmdbId, Ratings, OriginalLanguage, Studio, CollectionTitle, Keywords from MovieMetadata"):
        k = "film-%s" % tm
        notes[k], langs[k] = _note(rat), LANG_ARR.get(lg)
        try:
            mots = set(json.loads(kw or "[]"))
        except ValueError:
            mots = set()
        studios[k], studio_brut[k] = marques_de(st, mots), (st or None)
        sujets[k] = sujets_de(mots)
        if col:
            saga_de[k] = re.sub(r"\s+(?:collection|saga)$", "", col.strip(), flags=re.I)
        if "black and white" in mots:
            nb.add(k)
    nb_saisons = {}
    for tm, rat, lg, ss, net, res in _arr(os.path.join(racine, "config/sonarr/sonarr.db"), "select TmdbId, Ratings, OriginalLanguage, Seasons, Network, Overview from Series"):
        notes["serie-%s" % tm], langs["serie-%s" % tm] = _note(rat), LANG_ARR.get(lg)
        studios["serie-%s" % tm], studio_brut["serie-%s" % tm] = marques_de(net, ()), (net or None)
        sujets["serie-%s" % tm] = sujets_de((), res)
        try:
            nb_saisons["serie-%s" % tm] = sum(1 for x in json.loads(ss or "[]") if (x.get("seasonNumber") or 0) > 0) or None
        except (ValueError, AttributeError):
            pass
    items, vus_cles = [], set()
    roles, affichage, personnes = {}, {}, {}
    for x in idx.get("titres") or []:
        cle = x["cle"]
        f = _lire(os.path.join(data, "fonctions/fiches/%s.json" % cle), {}) or {}
        for nm in f.get("realisateurs") or []:
            k = norm(nm)
            personnes.setdefault(k, set()).add(cle)
            roles[k], affichage[k] = "realisateur", nm
        for nm in (f.get("distribution") or [])[:12]:
            k = norm(nm)
            personnes.setdefault(k, set()).add(cle)
            roles.setdefault(k, "acteur")
            affichage[k] = nm
        typ = "tv" if cle.startswith("serie-") else "movie"
        items.append({"cle": cle, "type": typ, "sorte": x.get("sorte") or ("serie" if typ == "tv" else "film"), "titre": x.get("titre"), "annee": x.get("annee"),
                      "duree_min": x.get("duree_min"), "genres": x.get("genres") or [], "enfants": bool(x.get("enfants")), "image": x.get("image") or 0,
                      "son": x.get("son") or 0, "remux": bool(x.get("remux")), "dv": bool(x.get("dv")), "langues": x.get("langues") or [],
                      "sous_titres": x.get("sous_titres") or [], "vu": x.get("vu") or {}, "ou": "mediatheque", "note": notes.get(cle),
                      "langue_orig": langs.get(cle), "saisons": nb_saisons.get(cle), "affiche": x.get("affiche"),
                      "studios": studios.get(cle) or [], "studio": studio_brut.get(cle), "saga": saga_de.get(cle), "nb": cle in nb,
                      "sujets": sujets.get(cle) or []})
        vus_cles.add(cle)
    for k, ids in (rech.get("personnes") or {}).items():
        for i in ids:
            personnes.setdefault(k, set()).add(i.replace("serie-", "serie-"))
    for e in (rech.get("entrees") or {}).values():
        if e.get("ou") == "mediatheque" or e["id"] in vus_cles:
            continue
        typ = "tv" if e.get("type") == "serie" else "movie"
        items.append({"cle": e["id"], "type": typ, "sorte": {"film": "film", "serie": "serie", "documentaire": "documentaire", "arte": "documentaire"}.get(e.get("type"), "film"),
                      "titre": e.get("titre"), "annee": e.get("annee"), "duree_min": e.get("duree_min"), "genres": e.get("genres") or [],
                      "enfants": bool(e.get("enfants")), "image": 0, "son": 0, "remux": False, "dv": False, "langues": [], "sous_titres": [], "vu": {},
                      "ou": "ailleurs" if e.get("ou") == "ailleurs" else e.get("ou") or "ailleurs", "note": notes.get(e["id"]), "langue_orig": langs.get(e["id"]),
                      "saisons": None, "affiche": None, "studios": studios.get(e["id"]) or [], "studio": studio_brut.get(e["id"]),
                      "saga": saga_de.get(e["id"]), "nb": e["id"] in nb,
                      "sujets": sujets.get(e["id"]) or []})
    sagas, sagas_aff = {}, {}                       # sagas : nom de la collection (Radarr) et nom français tiré du début commun des titres
    par_saga = {}
    for it in items:
        if it.get("saga"):
            par_saga.setdefault(it["saga"], []).append(it)
    for nom, membres in par_saga.items():
        cles = sorted(m["cle"] for m in membres)
        noms = {re.sub(r"^(?:the|le|la|les|l) ", "", norm(nom))}
        if len(membres) >= 2:
            ts = [norm(m["titre"] or "").split() for m in membres]
            for a in ts:                             # début commun à au moins deux titres (« le seigneur des anneaux : … »)
                for b in ts:
                    if a is b:
                        continue
                    k = 0
                    while k < min(len(a), len(b)) and a[k] == b[k]:
                        k += 1
                    pre = re.sub(r"^(?:the|le|la|les|l) ", "", " ".join(a[:k]).rstrip(": ").strip())
                    pre = re.sub(r"(?: \d+| et| :| le| la| les| de| du| des)+$", "", pre)
                    if len(pre) >= 5 and pre not in VIDES:
                        noms.add(pre)
        propre = re.sub(r"^(?:the|le|la|les|l) ", "", norm(nom))
        for n in noms:
            if n and (n not in sagas or len(cles) > len(sagas[n])):
                sagas[n], sagas_aff[n] = cles, (nom if n == propre else n.title())      # nom français : celui des titres (« Seigneur Des Anneaux »)
    familles = {}
    for k, cles in personnes.items():
        mots = k.split()
        if len(mots) >= 2:
            fam = " ".join(mots[1:]) if mots[1] in ("de", "du", "van", "von", "di", "da", "le") or len(mots) == 2 else mots[-1]
            for cand in {fam, mots[-1]}:
                if len(cand) >= 4 and cand not in VIDES:
                    familles.setdefault(cand, []).append(k)
    noms_famille = {}
    for fam, ks in familles.items():
        ks.sort(key=lambda k: (roles.get(k) != "realisateur", -len(personnes[k])))
        noms_famille[fam] = ks[0]
    titres = sorted({norm(it["titre"]) for it in items if it.get("titre")})
    lex = {"personnes": {k: sorted(v) for k, v in personnes.items()}, "noms_famille": noms_famille, "roles": roles, "affichage": affichage,
           "titres": titres, "sagas": sagas, "sagas_affichage": sagas_aff,
           "sujets": {n: k for n in NOMS_SUJETS for k in [sum(1 for it in items if n in it["sujets"])] if k}}
    return {"maj": int(time.time()), "forme": "items[{cle, type movie|tv, sorte, titre, annee, duree_min, genres[], enfants, image 0-6, son 0-5, remux, dv, "
            "langues[], sous_titres[], vu{profil}, ou mediatheque|ailleurs|arte, note /10|null, langue_orig|null, saisons|null, affiche, "
            "studios[marque], studio (texte de Radarr / chaîne de Sonarr)|null, saga|null, nb (noir et blanc), "
            "sujets[] (mots-clés de Radarr ; séries : d'après le résumé)}] ; "
            "lexique{personnes{nom normalisé: [cle]}, noms_famille{nom: nom complet}, roles{nom: realisateur|acteur}, affichage{nom: nom écrit}, titres[], "
            "sagas{nom normalisé: [cle]}, sagas_affichage{nom normalisé: nom écrit}, sujets{nom: nombre de titres}}",
            "items": items, "lexique": lex}


def main(a):
    mode = a[0] if a else "--simuler"
    if mode == "--retour":
        if os.path.exists(CATALOGUE_F):
            os.replace(CATALOGUE_F, CATALOGUE_F + ".retour-%d" % int(time.time()))
        print("catalogue mis de côté")
        return 0
    if mode not in ("--simuler", "--appliquer"):
        print("modes : --simuler \"phrase\" [--profil P] | --appliquer | --retour", file=sys.stderr)
        return 2
    t0 = time.time()
    cat = _lire(CATALOGUE_F) if mode == "--simuler" and os.path.exists(CATALOGUE_F) else construire_catalogue()
    print("catalogue : %d titres, %d personnes (%.1f s)" % (len(cat["items"]), len(cat["lexique"]["personnes"]), time.time() - t0))
    if mode == "--appliquer":
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import intel_commun as ic
        ic.ecrire_json(CATALOGUE_F, cat, indent=None)
        print("écrit : %s" % CATALOGUE_F)
        return 0
    phrase = next((x for x in a[1:] if not x.startswith("--")), "")
    profil = a[a.index("--profil") + 1] if "--profil" in a else "parent"
    if phrase:
        r = chercher(phrase, cat["items"], cat["lexique"], profil, ["parent", "camille"])
        print("compris : %s" % " · ".join(x["libelle"] for x in r["compris"]) or "(rien)")
        if r["non_compris"]:
            print("pas compris : %s" % ", ".join(r["non_compris"]))
        if r["repli_titre"]:
            print("repli : recherche par titre « %s »" % r["repli_titre"])
        print("%d résultat(s)%s" % (r["n"], (" ; " + r["bloquant"]) if r["bloquant"] else ""))
        for it in r["items"][:8]:
            print("  %s (%s) %s min, note %s, %s" % (it["titre"], it["annee"], it.get("duree_min"), it.get("note"), it["ou"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
