/* pwa-suite-20261224 (lot I puis lot F) : TOUS les textes du lexique, du doublage et des pastilles de fiabilité, en un seul fichier à corriger
   librement par jmorin (texte seulement ; garder les guillemets droits et les virgules).
   Référence : plan/lexique-equipes-20261225/lexique.json (66 mots vérifiés, références et certitude). « c » = ce que veut dire le mot ;
   « toi » = ce que cela change chez toi ; « g » = famille ; « nom » = le mot en clair ; « cert » = certitude quand elle n'est pas « sûr »
   (affichée dans la bulle). CUSTOM garde « En général : ». LEXIQUE_VARIANTES : autres écritures rencontrées -> mot du lexique. */
window.LEXIQUE={
"MULTi": {
"g": "langue",
"nom": "Plusieurs langues",
"c": "Le fichier contient plusieurs pistes audio : en pratique la version originale et au moins un doublage français.",
"toi": "Tu choisis la langue pendant la lecture. Chez toi, les 52 fichiers « MULTi » mesurés avaient tous le français et la version originale."
},
"VFF": {
"g": "langue",
"nom": "Version francophone française",
"c": "Doublage français réalisé en France.",
"toi": "C'est le doublage que tu entends au cinéma en France, et celui que la page préfère pour toi."
},
"TRUEFRENCH": {
"g": "langue",
"nom": "Version francophone française (ancien nom)",
"c": "Autre nom de la VFF : doublage français réalisé en France.",
"toi": "Même chose que VFF."
},
"VFQ": {
"g": "langue",
"nom": "Version francophone québécoise",
"c": "Doublage français réalisé au Québec : autres voix, parfois autre titre et autres expressions.",
"toi": "Seule, ce n'est pas le doublage que tu connais : la page lui préfère une version avec la VFF."
},
"VF2": {
"g": "langue",
"nom": "Deux doublages français",
"c": "Le fichier contient deux doublages français, celui de France (VFF) et celui du Québec (VFQ), en plus de la version originale quand il est aussi MULTi.",
"toi": "Choisis la piste « France » (VFF) pendant la lecture. Chez toi, les 13 fichiers « VF2 » mesurés avaient tous les deux doublages."
},
"VFI": {
"g": "langue",
"nom": "Version francophone internationale",
"c": "Un seul doublage français, dit « international » : le même pour tous les pays francophones, sans version France et version Québec séparées.",
"toi": "Une seule piste française, à prendre telle quelle. Chez toi, les 3 fichiers « VFI » mesurés avaient une seule piste française.",
"cert": "usage courant"
},
"VOF": {
"g": "langue",
"nom": "Version originale française",
"c": "Film tourné en français : la piste française est la version originale, pas un doublage.",
"toi": "C'est la bonne piste pour un film français ; il n'y a pas d'autre « version originale » à chercher."
},
"VFB": {
"g": "langue",
"nom": "Version francophone belge",
"c": "Doublage français réalisé en Belgique ; rare.",
"toi": "Aucune version de ce type dans ce que la station a relevé."
},
"FRENCH": {
"g": "langue",
"nom": "Français, sans précision",
"c": "Piste française sans dire quel doublage. Selon les guides, c'est normalement le doublage québécois, mais l'étiquette a longtemps été posée aussi sur des doublages de France.",
"toi": "La page écrit « Français » et ne devine pas le doublage : il n'est connu qu'une fois le fichier arrivé.",
"cert": "usage courant"
},
"VO": {
"g": "langue",
"nom": "Version originale",
"c": "La langue dans laquelle le film a été tourné, sans doublage.",
"toi": "Pas de piste française : pas pour le profil Enfants, sauf si le film est français.",
"cert": "usage courant"
},
"VOSTFR": {
"g": "langue",
"nom": "Version originale sous-titrée en français",
"c": "Son dans la langue d'origine (pas forcément l'anglais), avec des sous-titres français ; aucun doublage.",
"toi": "Pas de piste française : pas pour le profil Enfants."
},
"SUBFRENCH": {
"g": "langue",
"nom": "Sous-titres français",
"c": "Même idée que VOSTFR ; à l'origine, « SUB » voulait dire que les sous-titres sont incrustés dans l'image et ne s'enlèvent pas, mais les deux mots sont souvent mélangés.",
"toi": "Pas de piste française ; les sous-titres peuvent être impossibles à masquer."
},
"FANSUB": {
"g": "langue",
"nom": "Sous-titres d'amateurs",
"c": "Sous-titres faits par des amateurs, pas par un professionnel : la qualité de la traduction varie beaucoup.",
"toi": "À éviter quand une version avec des sous-titres officiels existe."
},
"AD": {
"g": "langue",
"nom": "Audiodescription",
"c": "Le fichier contient en plus une piste où une voix décrit l'image pour les personnes malvoyantes. Rien à voir avec de la publicité.",
"toi": "Sans effet si tu choisis la piste normale ; à vérifier seulement que la lecture ne démarre pas sur cette piste."
},
"Remux": {
"g": "origine",
"nom": "Copie intégrale du film sur le disque",
"c": "L'image et le son du Blu-ray, recopiés tels quels dans un fichier, sans recompression : exactement la qualité du disque, sans les menus ni les bonus.",
"toi": "La meilleure qualité possible. Chez toi : 40 à 85 Go en 4K (médiane 56 Go), environ 35 Go en 1080p."
},
"BluRay": {
"g": "origine",
"nom": "Blu-ray recompressé",
"c": "Sans le mot REMUX : l'image vient du disque mais a été recompressée pour prendre moins de place. La perte va de l'invisible au très visible selon la taille.",
"toi": "Plus la taille est proche de celle d'une copie intégrale, moins tu perds. Chez toi : médiane 20 Go en 4K, 11 Go en 1080p."
},
"COMPLETE BLURAY": {
"g": "origine",
"nom": "Disque Blu-ray entier",
"c": "Le disque complet, non modifié : film, menus et bonus, dans la structure de dossiers du Blu-ray.",
"toi": "Même image et même son qu'une copie intégrale (REMUX), mais ta chaîne ne sait pas le ranger ni le lire simplement : la page ne le prend pas."
},
"BDMV": {
"g": "origine",
"nom": "Dossier de disque Blu-ray",
"c": "Nom du dossier qui contient un disque Blu-ray entier : même chose que COMPLETE BLURAY.",
"toi": "La page ne le prend pas : la copie intégrale (REMUX) porte la même image et le même son."
},
"ISO": {
"g": "origine",
"nom": "Image de disque",
"c": "Un seul gros fichier qui est la copie exacte d'un disque entier (Blu-ray ou DVD), menus compris.",
"toi": "La page ne le prend pas. Chez toi, les disques entiers relevés pèsent 28 à 95 Go."
},
"WEB-DL": {
"g": "origine",
"nom": "Fichier d'un service de streaming",
"c": "Le fichier tel que le service de streaming l'envoie, récupéré sans recompression.",
"toi": "Très propre, mais plus compressé qu'un disque : chez toi, médiane 15 Go en 4K contre 56 Go pour une copie intégrale."
},
"WEBRip": {
"g": "origine",
"nom": "Capture d'un service de streaming",
"c": "Vidéo d'un service de streaming capturée puis, le plus souvent, recompressée : un cran en dessous du WEB-DL.",
"toi": "À qualité annoncée égale, préfère un WEB-DL."
},
"WEB": {
"g": "origine",
"nom": "Streaming, sans précision",
"c": "Vient d'un service de streaming, sans dire s'il s'agit d'un WEB-DL (intact) ou d'un WEBRip (recompressé) ; le plus souvent un WEB-DL.",
"toi": "La page le traite comme un WEB-DL.",
"cert": "usage courant"
},
"DSNP": {
"g": "origine",
"nom": "Service de streaming d'origine",
"c": "Sigle du service de streaming d'où vient le fichier (ici Disney+). D'autres sigles du même genre existent : AMZN, NF, ATVP, iT.",
"toi": "Simple indication de provenance : cela ne change ni l'image ni le son annoncés."
},
"HDLight": {
"g": "origine",
"nom": "Version allégée 1080p",
"c": "Recompression poussée d'un Blu-ray 1080p pour obtenir un petit fichier ; le son est le plus souvent réduit lui aussi.",
"toi": "La page ne la prend pas : tu veux toujours l'original. Chez toi : médiane 4 Go, contre 35 Go pour la copie intégrale.",
"cert": "usage courant"
},
"4KLight": {
"g": "origine",
"nom": "Version allégée 4K",
"c": "Recompression poussée d'une image 4K pour obtenir un petit fichier ; le son est souvent réduit, pas toujours.",
"toi": "La page ne la prend pas. Chez toi : médiane 6,5 Go, contre 56 Go pour la copie intégrale 4K.",
"cert": "usage courant"
},
"mHD": {
"g": "origine",
"nom": "Mini haute définition",
"c": "Ancien nom d'une version très allégée, encore plus petite qu'une HDLight.",
"toi": "La page ne la prend pas.",
"cert": "incertain"
},
"CUSTOM": {
"g": "origine",
"nom": "Fichier assemblé par l'équipe",
"c": "En général : l'équipe a assemblé elle-même le fichier à partir de plusieurs origines : le plus souvent une piste française (ou des sous-titres) ajoutée à une image venue d'ailleurs.",
"toi": "L'image et le son principaux restent ceux annoncés ; la piste française peut venir d'une autre édition et être d'un format plus modeste. Chez toi, les 19 fichiers « CUSTOM » mesurés avaient tous ce qu'ils annonçaient.",
"cert": "usage courant"
},
"HYBRID": {
"g": "origine",
"nom": "Assemblage de plusieurs origines",
"c": "Fichier qui combine le meilleur de plusieurs origines : par exemple l'image d'un disque avec le Dolby Vision ou le son d'une autre édition.",
"toi": "Sur une copie intégrale 4K, cela veut presque toujours dire : Dolby Vision ajouté à l'image du disque (profil 8, sans la couche du disque). Chez toi, c'est le cas de 16 des 19 fichiers « HYBRID » mesurés."
},
"REPACK": {
"g": "origine",
"nom": "Publication corrigée par la même équipe",
"c": "L'équipe republie son fichier pour corriger un défaut de la première publication (son décalé, fichier abîmé, piste manquante).",
"toi": "À préférer à la première publication de la même équipe."
},
"PROPER": {
"g": "origine",
"nom": "Publication corrigée par une autre équipe",
"c": "Une autre équipe republie le film pour corriger le défaut d'une publication précédente.",
"toi": "À préférer à la publication qu'elle corrige."
},
"iNTERNAL": {
"g": "origine",
"nom": "Publication interne d'une équipe",
"c": "Publication qu'une équipe fait hors des règles habituelles de son milieu, souvent avec des réglages plus soignés ou inhabituels.",
"toi": "Ni mieux ni moins bien en soi : la page juge sur l'image et le son annoncés.",
"cert": "usage courant"
},
"NOTAG": {
"g": "origine",
"nom": "Sans nom d'équipe",
"c": "Le fichier n'est signé par aucune équipe : on ne sait pas qui l'a préparé.",
"toi": "Aucun historique possible chez toi : la page ne peut pas dire si cette provenance tient ses promesses.",
"cert": "usage courant"
},
"BONUS": {
"g": "origine",
"nom": "Suppléments seulement",
"c": "Le fichier ne contient que les bonus du disque (coulisses, scènes coupées), pas le film.",
"toi": "Ce n'est pas le film : la page ne le propose pas comme version.",
"cert": "usage courant"
},
"COLLECTION": {
"g": "origine",
"nom": "Plusieurs films ensemble",
"c": "Un seul envoi qui regroupe plusieurs films d'une même saga.",
"toi": "La page prend les films un par un : elle ne propose pas ces lots.",
"cert": "usage courant"
},
"DVD": {
"g": "origine",
"nom": "DVD",
"c": "Image d'un DVD : définition standard (576 lignes), bien en dessous d'un Blu-ray.",
"toi": "Seulement quand rien de mieux n'existe."
},
"REMASTERED": {
"g": "origine",
"nom": "Version restaurée",
"c": "Le film a été rescanné ou retravaillé depuis une meilleure origine : image et son refaits, même montage.",
"toi": "En général meilleure que l'ancienne édition du même film."
},
"DOC": {
"g": "origine",
"nom": "Documentaire",
"c": "Indique seulement que le titre est un documentaire.",
"toi": "Aucun effet sur la qualité.",
"cert": "usage courant"
},
"2160p": {
"g": "image",
"nom": "4K",
"c": "Image de 2160 lignes : la 4K, aussi appelée UHD.",
"toi": "La définition native de ta TV."
},
"1080p": {
"g": "image",
"nom": "Full HD",
"c": "Image de 1080 lignes : la définition du Blu-ray classique.",
"toi": "Ta TV l'agrandit à la 4K ; reste très propre sur une copie intégrale."
},
"720p": {
"g": "image",
"nom": "HD",
"c": "Image de 720 lignes : la petite haute définition.",
"toi": "Nettement moins fin que le 1080p sur ton écran ; seulement quand rien de mieux n'existe."
},
"Dolby Vision": {
"g": "image",
"nom": "Dolby Vision",
"c": "Image HDR réglée scène par scène, voire image par image.",
"toi": "Ta TV l'affiche en Dolby Vision. Sur une copie intégrale du disque c'est le profil 7 (avec la couche du disque) ; sur un streaming ou un HYBRID, le plus souvent le profil 8."
},
"HDR10": {
"g": "image",
"nom": "HDR10",
"c": "Image HDR avec un seul réglage de luminosité pour tout le film.",
"toi": "Ta TV l'affiche ; c'est aussi la base de secours d'un fichier Dolby Vision."
},
"HDR10+": {
"g": "image",
"nom": "HDR10+",
"c": "HDR réglé scène par scène, format concurrent du Dolby Vision.",
"toi": "Ta TV ne le lit pas : elle affiche du HDR10, rien à faire. Pour toi, HDR10+ ne vaut pas plus que HDR10."
},
"HDR": {
"g": "image",
"nom": "HDR, sans précision",
"c": "Image à grande plage de luminosité, sans dire quel format ; presque toujours du HDR10.",
"toi": "La page le traite comme du HDR10.",
"cert": "usage courant"
},
"SDR": {
"g": "image",
"nom": "Image classique, sans HDR",
"c": "Plage de luminosité standard : pas de HDR.",
"toi": "Normal en 1080p ; en 4K, c'est une version moins riche que le HDR."
},
"10bit": {
"g": "image",
"nom": "Couleurs sur 10 bits",
"c": "L'image code les couleurs plus finement (10 bits au lieu de 8) : moins de bandes dans les dégradés.",
"toi": "Toujours le cas en HDR ; aucun réglage à faire."
},
"HEVC": {
"g": "image",
"nom": "Compression H.265",
"c": "Le format de compression vidéo des disques 4K et du streaming 4K. « x265 » désigne un fichier recompressé avec cet outil.",
"toi": "Ta box le lit. Sur une copie intégrale, « HEVC » est normal ; « x265 » à côté de « REMUX » serait une contradiction."
},
"AVC": {
"g": "image",
"nom": "Compression H.264",
"c": "Le format de compression vidéo des Blu-ray 1080p. « x264 » désigne un fichier recompressé avec cet outil.",
"toi": "Lu partout ; normal en 1080p."
},
"AV1": {
"g": "image",
"nom": "Compression AV1",
"c": "Format de compression récent, utilisé surtout pour faire de très petits fichiers.",
"toi": "La page ne le prend pas : ta box ne le décode pas."
},
"MPEG2": {
"g": "image",
"nom": "Compression MPEG-2",
"c": "L'ancien format de compression des DVD.",
"toi": "Seulement sur des DVD."
},
"IMAX": {
"g": "image",
"nom": "Montage IMAX",
"c": "Version où certaines scènes, ou tout le film, montrent plus d'image en haut et en bas : moins de bandes noires.",
"toi": "Sur ta TV, ces scènes remplissent davantage l'écran. C'est le montage que tu préfères ; la station mesure le cadre réel avant de proposer."
},
"EXTENDED": {
"g": "image",
"nom": "Version longue",
"c": "Montage plus long que celui du cinéma, avec des scènes ajoutées.",
"toi": "C'est le montage pris par défaut pour toi ; la version cinéma reste proposée.",
"cert": "usage courant"
},
"UNRATED": {
"g": "image",
"nom": "Version non censurée",
"c": "Montage sorti sans passer par la classification américaine : en général quelques scènes en plus ou moins coupées que la version cinéma.",
"toi": "Proche d'une version longue : la durée peut différer de la version cinéma.",
"cert": "usage courant"
},
"3D": {
"g": "image",
"nom": "Film en relief",
"c": "Fichier en 3D : les deux images (œil gauche, œil droit) sont côte à côte. FSBS = pleine largeur, HSBS = demi-largeur.",
"toi": "La page ne le prend pas : sans écran 3D, tu verrais deux images côte à côte.",
"cert": "usage courant"
},
"TrueHD": {
"g": "son",
"nom": "Dolby TrueHD",
"c": "Le son Dolby du disque, sans perte : identique à l'original du studio.",
"toi": "Transmis tel quel à ta barre de son, qui le décode."
},
"Atmos": {
"g": "son",
"nom": "Dolby Atmos",
"c": "Son avec des effets placés dans l'espace, y compris en hauteur. Il existe en sans-perte (avec TrueHD, sur disque) et en compressé (avec DDP, en streaming).",
"toi": "Ta barre de son le joue. « TrueHD Atmos » est la version sans perte ; « DDP Atmos » la version du streaming."
},
"DTS-HD MA": {
"g": "son",
"nom": "DTS-HD Master Audio",
"c": "Le son DTS du disque, sans perte.",
"toi": "Transmis tel quel à ta barre de son, qui le décode."
},
"DTS-HD HRA": {
"g": "son",
"nom": "DTS-HD High Resolution",
"c": "Son DTS de haute qualité mais compressé avec perte : mieux que le DTS simple, en dessous du DTS-HD MA.",
"toi": "Ta barre le décode. Ne pas le confondre avec le DTS-HD MA, qui est sans perte."
},
"DTS:X": {
"g": "son",
"nom": "DTS:X",
"c": "Son DTS sans perte avec des effets placés dans l'espace, y compris en hauteur ; l'équivalent DTS de l'Atmos.",
"toi": "Il voyage dans le DTS-HD MA, que ta barre décode. Le rendu des effets en hauteur par ta barre reste à vérifier sur son afficheur."
},
"DTS": {
"g": "son",
"nom": "DTS",
"c": "Son multicanal DTS classique, compressé avec perte.",
"toi": "Ta barre le décode ; un cran en dessous des sons sans perte."
},
"DDP": {
"g": "son",
"nom": "Dolby Digital Plus",
"c": "Le son Dolby du streaming : compressé avec perte, jusqu'à 7.1, et peut porter l'Atmos.",
"toi": "Ta barre le décode. Sur une copie intégrale, c'est souvent le format de la piste française ajoutée."
},
"AC3": {
"g": "son",
"nom": "Dolby Digital",
"c": "L'ancien son Dolby des DVD : compressé avec perte, 5.1 au plus.",
"toi": "Lu partout ; le plus modeste des sons 5.1."
},
"AAC": {
"g": "son",
"nom": "AAC",
"c": "Son compressé avec perte, courant en streaming et sur les petits fichiers ; « HE-AAC » en est une variante encore plus compressée.",
"toi": "Le signe d'une version allégée quand il accompagne un Blu-ray."
},
"FLAC": {
"g": "son",
"nom": "FLAC",
"c": "Son compressé sans perte, dans un format libre ; rare sur les films.",
"toi": "Qualité d'un son sans perte, sans effets en hauteur."
},
"Opus": {
"g": "son",
"nom": "Opus",
"c": "Son compressé avec perte, récent et efficace, utilisé surtout sur les très petits fichiers.",
"toi": "Le signe d'une version allégée."
},
"7.1": {
"g": "son",
"nom": "Nombre de canaux",
"c": "7.1 : huit canaux (sept enceintes et un caisson). 5.1 : six canaux. 2.0 : stéréo.",
"toi": "Plus il y a de canaux, plus le son t'entoure ; le nombre ne dit rien de la qualité du format."
}
};
/* lot II (accord de jmorin, 25/12) : pastille d'équipe */
window.LEXIQUE["Équipe fiable"]={"g":"origine","nom":"Équipe fiable chez toi","c":"Fiable veut dire : l'équipe tient ce que son nom annonce (image, son, langues), vérifié sur tes fichiers. Cela ne veut pas dire « meilleure qualité ».","toi":"La pastille dit sur combien de tes titres elle repose. « Équipe à vérifier » : un écart a été constaté, la phrase dit lequel."};
window.LEXIQUE_VARIANTES={"MULTI": "MULTi", "Vff": "VFF", "TrueFrench": "TRUEFRENCH", "VF3": "VF2", "FR2": "VF2", "VOST": "VOSTFR", "SUBFR": "SUBFRENCH", "FASTSUB": "FANSUB", "WiTH AD": "AD", "WITH AD": "AD", "BDRemux": "Remux", "BD Remux": "Remux", "BLURAY": "BluRay", "Bluray": "BluRay", "BDRip": "BluRay", "BRRip": "BluRay", "FULL BLURAY": "COMPLETE BLURAY", "COMPLETE": "COMPLETE BLURAY", "BR-DISK": "COMPLETE BLURAY", "BD25": "COMPLETE BLURAY", "BD50": "COMPLETE BLURAY", "BD66": "COMPLETE BLURAY", "BD100": "COMPLETE BLURAY", "WEBDL": "WEB-DL", "WEB DL": "WEB-DL", "WEBRIP": "WEBRip", "WebRip": "WEBRip", "WEBRiP": "WEBRip", "Web": "WEB", "AMZN": "DSNP", "NF": "DSNP", "ATVP": "DSNP", "iT": "DSNP", "HMAX": "DSNP", "HDLIGHT": "HDLight", "HDlight": "HDLight", "4KLIGHT": "4KLight", "mHDgz": "mHD", "HYBRiD": "HYBRID", "REPACK2": "REPACK", "RERIP": "REPACK", "INTERNAL": "iNTERNAL", "iNT": "iNTERNAL", "INT": "iNTERNAL", "NoTag": "NOTAG", "Notag": "NOTAG", "NOGRP": "NOTAG", "EXTRAS": "BONUS", "INTEGRALE": "COLLECTION", "PACK": "COLLECTION", "DVDRip": "DVD", "DVD-R": "DVD", "576p": "DVD", "480p": "DVD", "SD": "DVD", "4K Remaster": "REMASTERED", "REMASTER": "REMASTERED", "4K": "2160p", "UHD": "2160p", "2160P": "2160p", "1080P": "1080p", "DoVi": "Dolby Vision", "DOVI": "Dolby Vision", "Hdr10": "HDR10", "HDR10Plus": "HDR10+", "HDR10PLUS": "HDR10+", "HDR10P": "HDR10+", "10bits": "10bit", "10 bits": "10bit", "H265": "HEVC", "H.265": "HEVC", "x265": "HEVC", "X265": "HEVC", "H264": "AVC", "H.264": "AVC", "x264": "AVC", "av1": "AV1", "IMAX Enhanced": "IMAX", "EXTENDED CUT": "EXTENDED", "Extended": "EXTENDED", "Version Longue": "EXTENDED", "UNCUT": "UNRATED", "FSBS": "3D", "HSBS": "3D", "SBS": "3D", "TRUEHD": "TrueHD", "True-HD": "TrueHD", "DTS.HD.MA": "DTS-HD MA", "DTS-HDMA": "DTS-HD MA", "DTS HDMA": "DTS-HD MA", "DTS-HD.MA": "DTS-HD MA", "DTS.HD.HRA": "DTS-HD HRA", "DTS-HRA": "DTS-HD HRA", "HRA": "DTS-HD HRA", "DTS-X": "DTS:X", "DTSX": "DTS:X", "DTS.X": "DTS:X", "EAC3": "DDP", "E-AC3": "DDP", "E-AC-3": "DDP", "DD+": "DDP", "DDPlus": "DDP", "DD": "AC3", "AC-3": "AC3", "HE-AAC": "AAC", "HE.AAC": "AAC", "OPUS": "Opus", "5.1": "7.1", "2.0": "7.1", "1.0": "7.1"};
/* doublage dit en clair, d'après l'étiquette du nom (vf_type) ; FRENCH / VF sans précision : « Français », jamais deviné */
window.DOUBLAGE={
 "VFF":"Doublage de France",
 "VFQ":"Doublage du Québec",
 "VF2":"Les deux doublages, France et Québec",
 "VFI":"Doublage international",
 "VOF":"Version originale française",
 "VFB":"Doublage de Belgique",
 "VOQ":"Version originale québécoise",
 "VF":"Français"
};
/* pastilles de fiabilité : jamais de chiffre de partage */
window.FIABILITE={
 verifiee:"Vérifiée à l'arrivée",
 prete:"Prête tout de suite",
 parue:"Parue le {date} (il y a {age})",
 equipe_fiable:"Équipe fiable chez toi",
 equipe_a_verifier:"Équipe à vérifier",
 equipe_sur:"vérifiée sur {n} titre(s) chez toi",
 corrigee:"Publication corrigée",
 rare:"Rare",
 sans_vf:"Pas de piste française : pas pour le profil Enfants",
 seuil_rare:5
};
