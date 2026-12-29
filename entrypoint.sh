#!/bin/bash
# Worker loop: scan the media library every INTERVAL seconds.
# The container is started/stopped by deck-stack@subdeck.service, which is
# bound to deck-media-active.target — so it stops automatically when the
# SSD is ejected or AC is lost, and starts again on re-plug.
set -u
INTERVAL="${INTERVAL:-300}"
cd /app
while true; do
  if python3 deck_subs.py "$@"; then
    :
  fi
  sleep "$INTERVAL"
done