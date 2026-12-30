#!/bin/bash
# Worker loop: ensure TinyASR packs, then scan every INTERVAL seconds.
# The container is started/stopped by deck-stack@subdeck.service (Deck)
# or plain `docker compose up -d` (any host); stopping on SSD eject is
# handled by the host's deck-media machinery on the Deck.
set -u
INTERVAL="${INTERVAL:-300}"
cd /app
python3 ensure_packs.py || echo "[entrypoint] pack check failed, continuing"
# Bazarr-style REST API (app/api_server.py), background, survives loop restarts
if [ "${API_ENABLED:-1}" = "1" ]; then
  python3 api_server.py > /tmp/api.log 2>&1 &
fi
while true; do
  python3 deck_subs.py "$@" || true
  sleep "$INTERVAL"
done