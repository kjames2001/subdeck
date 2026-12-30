#!/bin/bash
cd ~/docker/subdeck
# Seed the whisper model volume from the existing subgen volume (1.6G, already downloaded)
docker volume create subdeck_subdeck-whisper-models >/dev/null
docker run --rm -v subgen_subgen-models:/src:ro -v subdeck_subdeck-whisper-models:/dst mccloud/subgen:vulkan sh -c 'cp /src/ggml-large-v3-turbo.bin /dst/ && stat -c%s /dst/ggml-large-v3-turbo.bin'
docker compose up -d
sleep 10
docker ps --format "{{.Names}} {{.Status}}" | grep subdeck
docker logs --tail 4 subdeck-whisper 2>&1 | tail -4