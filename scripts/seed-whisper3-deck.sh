#!/bin/bash
cd ~/docker/subdeck
docker compose stop whisper whisper-model worker 2>/dev/null
docker run --rm --entrypoint sh -v subgen_subgen-models:/src:ro -v subdeck_subdeck-whisper-models:/dst mccloud/subgen:vulkan -c 'rm -f /dst/*; cp /src/ggml-large-v3-turbo.bin /dst/ && chmod 644 /dst/* && stat -c%s /dst/ggml-large-v3-turbo.bin'
docker compose up -d
sleep 12
docker ps --format "{{.Names}} {{.Status}}" | grep subdeck
docker logs --tail 4 subdeck-whisper 2>&1 | tail -4