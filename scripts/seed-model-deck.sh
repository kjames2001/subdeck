#!/bin/bash
cd ~/docker/subdeck
docker compose down 2>/dev/null
docker run --rm -v subdeck_subdeck-models:/models -v /home/kjames2001/hy-mt3:/src alpine:3.21 sh -c 'cp /src/Hy-MT3-1.8B-Q4_K_M.gguf /models/ && stat -c%s /models/Hy-MT3-1.8B-Q4_K_M.gguf'
docker compose up -d
sleep 8
docker ps --format "{{.Names}} {{.Status}}" | grep subdeck
docker logs --tail 5 subdeck-worker 2>&1 | tail -5