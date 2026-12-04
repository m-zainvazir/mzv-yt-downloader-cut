# MZV YT Downloader, server image (PLAN §18, C7). Builds for amd64 and arm64 (Oracle Ampere).
# Built from the repository root:  docker compose up -d --build   (run in deploy/; see deploy/README.md)

FROM denoland/deno:bin-2.9.8 AS deno

FROM python:3.12-slim

# ffmpeg: cutting, converting, MP3s · tini: passes stop signals on and reaps child processes
# fonts-liberation: "Arial" for burned-in subtitles · ca-certificates: HTTPS to YouTube and PyPI
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg tini fonts-liberation ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Deno runs YouTube's player code for yt-dlp (yt-dlp-ejs).
COPY --from=deno /deno /usr/local/bin/deno

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MZV_PROFILE=server \
    MZV_DATA_DIR=/data \
    HOME=/data \
    DENO_DIR=/data/cache/deno

COPY deploy/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt

# The app runs as an ordinary user. /data (a Docker volume) holds everything it writes: accounts,
# lists, history, files waiting for a browser, yt-dlp updates, logs.
RUN useradd --system --uid 10001 --user-group --home-dir /data --no-create-home mzv \
 && mkdir -p /data && chown mzv:mzv /data

WORKDIR /app
COPY engine ./engine
COPY web ./web

USER mzv
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4)"]
ENTRYPOINT ["tini", "--"]
CMD ["python", "-m", "engine"]
