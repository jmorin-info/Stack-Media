# media-arte (chantier arte-20261224) : outil de récupération des documentaires ARTE, ISOLÉ de la pile et du système.
# yt-dlp ÉPINGLÉ (argument YTDLP_VERSION, valeur courante dans ytdlp.version) + ffmpeg (fusion vidéo / audio SANS réencodage, -c copy).
# Lancé par scripts/arte/arte-telecharger.py : conteneur jetable, utilisateur 985:966, système en lecture seule, aucune capacité,
# réseau « bridge » (Internet seulement, pas le réseau des conteneurs de la pile), un seul dossier de travail monté.
# Construire / mettre à jour / revenir : scripts/arte/arte-image.sh --simuler | --appliquer | --retour
FROM python:3.13.11-alpine3.23
ARG YTDLP_VERSION=2026.12.12
RUN apk add --no-cache ffmpeg \
 && pip install --no-cache-dir "yt-dlp==${YTDLP_VERSION}" \
 && yt-dlp --version && ffmpeg -version | head -1
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
ENTRYPOINT ["yt-dlp"]
