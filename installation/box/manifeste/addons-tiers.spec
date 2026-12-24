# Add-ons TIERS de la box, au niveau « choisi » (les dépendances sont ajoutées par « kit_box.py figer », d'après l'index officiel Kodi).
# Le kit ne redistribue AUCUN de ces add-ons : il les télécharge à l'installation depuis leur source officielle, à une révision figée,
# et vérifie leur empreinte (manifeste/addons-tiers.lock).
# Format : id|version|URL officielle|note
# Révisions : celles de la box de référence (22/12/2026) quand elles existent encore à la source. Le dépôt jurialmunkey ne garde que
# les 10 dernières versions de chaque add-on (purge du 23/12/2026) : d'où des URL à une révision (commit) précise.
#
# --- Habillage Arctic Fuse 3 et ses compagnons (jurialmunkey, github.com/jurialmunkey)
skin.arctic.fuse.3|3.7.5|https://raw.githubusercontent.com/jurialmunkey/repository.jurialmunkey/8d9dd603f278a417d6b3c29d15350339c9f8376b/omega/zips/skin.arctic.fuse.3/skin.arctic.fuse.3-3.7.5.zip|zip officiel, révision d'avant la purge ; identique à la box de référence hors fichiers patchés
plugin.video.themoviedb.helper|6.22.8|https://github.com/jurialmunkey/plugin.video.themoviedb.helper/archive/4cd6d711218f3d1644d6846ac83cf08bb34afe4d.tar.gz|source officielle (révision 6.22.8) : le zip 6.22.8 n'est plus publié
script.skinvariables|2.3.21|https://github.com/jurialmunkey/script.skinvariables/archive/160cfd3021b36d950e54c59c3a65e9172948147a.tar.gz|source officielle (révision 2.3.21)
script.module.jurialmunkey|0.2.39|https://github.com/jurialmunkey/script.module.jurialmunkey/archive/b0628ab958051d9fad1151fbe47854e2d2e1fd79.tar.gz|source officielle (dernière révision 0.2.39)
script.module.infotagger|0.1.0|https://raw.githubusercontent.com/jurialmunkey/repository.jurialmunkey/949cfd250b1282a84fa68ca637bf57e3e9653e58/repo/zips/script.module.infotagger/script.module.infotagger-0.1.0.zip|TMDb Helper exige 0.1.0 (le dépôt Kodi n'a que 0.0.8)
script.texturemaker|0.2.11|https://raw.githubusercontent.com/jurialmunkey/repository.jurialmunkey/949cfd250b1282a84fa68ca637bf57e3e9653e58/repo/zips/script.texturemaker/script.texturemaker-0.2.11.zip|
resource.font.inter.unicode|0.0.2|https://raw.githubusercontent.com/jurialmunkey/repository.jurialmunkey/949cfd250b1282a84fa68ca637bf57e3e9653e58/repo/zips/resource.font.inter.unicode/resource.font.inter.unicode-0.0.2.zip|
resource.images.arctic.splash|1.2.0|https://raw.githubusercontent.com/jurialmunkey/repository.jurialmunkey/949cfd250b1282a84fa68ca637bf57e3e9653e58/repo/zips/resource.images.arctic.splash/resource.images.arctic.splash-1.2.0.zip|référence : 1.1.4 (plus publiée) ; AF3 3.7.5 demande 1.1.1 ou plus
screensaver.arctic.mirage|1.9|https://raw.githubusercontent.com/jurialmunkey/repository.jurialmunkey/949cfd250b1282a84fa68ca637bf57e3e9653e58/repo/zips/screensaver.arctic.mirage/screensaver.arctic.mirage-1.9.zip|économiseur « ambiance » (design v3)
repository.jurialmunkey|3.8|https://raw.githubusercontent.com/jurialmunkey/repository.jurialmunkey/949cfd250b1282a84fa68ca637bf57e3e9653e58/repo/zips/repository.jurialmunkey/repository.jurialmunkey-3.8.zip|dépôt (avis de mises à jour ; installation automatique gelée)
#
# --- Dépôt officiel Kodi (Omega)
service.upnext|1.4.1|https://mirrors.kodi.tv/addons/omega/service.upnext/service.upnext-1.4.1.zip|enchaînement des épisodes
service.languagepreferencemanager|1.1.0|https://mirrors.kodi.tv/addons/omega/service.languagepreferencemanager/service.languagepreferencemanager-1.1.0.zip|choix des pistes (correctif « régional » du kit écrit pour 1.1.0)
script.module.autocompletion|2.1.1|https://mirrors.kodi.tv/addons/omega/script.module.autocompletion/script.module.autocompletion-2.1.1.zip|suggestions de recherche (correctif client=firefox)
resource.language.fr_fr|11.0.112|https://mirrors.kodi.tv/addons/omega/resource.language.fr_fr/resource.language.fr_fr-11.0.112.zip|
resource.images.studios.coloured|0.0.24|https://mirrors.kodi.tv/addons/omega/resource.images.studios.coloured/resource.images.studios.coloured-0.0.24.zip|
resource.images.weathericons.white|0.0.6|https://mirrors.kodi.tv/addons/omega/resource.images.weathericons.white/resource.images.weathericons.white-0.0.6.zip|
script.module.imdbratings|1.1.0|https://mirrors.kodi.tv/addons/omega/script.module.imdbratings/script.module.imdbratings-1.1.0.zip|dépendance du scraper films fourni par CoreELEC
weather.openmeteo|1.0.29|https://mirrors.kodi.tv/addons/omega/weather.openmeteo/weather.openmeteo-1.0.29.zip|météo de l'accueil (la ville se choisit sur la box : donnée propre au foyer)
