# Runtime: python + ffmpeg only (TinyASR needs just glibc).
# TinyASR binary + packs are prebuilt into tinyasr/ by scripts/fetch-tinyasr.sh
# (run on any x86_64 host with cargo + gcc, or in CI); the image stays small
# and builds offline.
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
COPY tinyasr/ /app/tinyasr/
COPY app/ /app/
WORKDIR /app
COPY scripts/ /app/scripts/
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh /app/tinyasr/transcribe
ENV TINYASR_DIR=/app/tinyasr PYTHONUNBUFFERED=1
ENTRYPOINT ["/entrypoint.sh"]