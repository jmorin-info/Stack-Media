# dv-cm-20261224 (A-15 du dossier home cinéma) : image de sonde media-dovi:2 = media-dovi:1 (ffmpeg/ffprobe, Alpine 3.23) + MediaInfo.
# Utilisée SANS réseau par scripts/qualite/dv-cm.py et scripts/qualite/preuve/verite-fichier.py. media-dovi:1 (alias de media-trailers:actuel,
# servie aussi à media-mobile-flux) n'est pas modifiée. Construire : docker build -t media-dovi:2 /srv/media-stack/scripts/qualite/sonde-media-dovi2
# Retour : docker rmi media-dovi:2 (les scripts reviennent seuls à media-dovi:1, sans MediaInfo).
FROM media-dovi:1
USER root
RUN apk add --no-cache mediainfo && mediainfo --Version
