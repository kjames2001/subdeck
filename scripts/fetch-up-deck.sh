#!/bin/bash
cd ~/docker/subdeck
docker compose stop hy-mt3 worker 2>/dev/null
docker compose run --rm model-fetch
docker compose up -d
sleep 8
docker ps --format "{{.Names}} {{.Status}}" | grep subdeck
docker logs --tail 4 subdeck-worker 2>&1 | tail -4