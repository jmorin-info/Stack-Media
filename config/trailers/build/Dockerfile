# media-trailers : résolveur de bandes-annonces (14/12/2026). Image locale, base et version yt-dlp ÉPINGLÉES (argument YTDLP_VERSION).
# Reconstruction hebdomadaire : scripts/trailers-maj.sh (change YTDLP_VERSION si une version plus récente existe).
FROM python:3.13.11-alpine3.23
ARG YTDLP_VERSION=2026.12.12
RUN apk add --no-cache nodejs ffmpeg \
 && pip install --no-cache-dir "yt-dlp[default]==${YTDLP_VERSION}" \
 && adduser -D -u 985 media 2>/dev/null || true
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
