#!/bin/bash
cd ~/docker/subdeck
docker compose stop hy-mt3 worker 2>/dev/null
docker run --rm -v subdeck_subdeck-models:/models alpine:3.21 rm -f /models/*.gguf
docker compose run --rm model-fetch
docker run --rm -v subdeck_subdeck-models:/models alpine:3.21 stat -c%s /models/*.gguf
docker compose up -d
sleep 8
docker ps --format "{{.Names}} {{.Status}}" | grep subdeck