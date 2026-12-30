#!/bin/bash
docker ps --format "{{.Names}} {{.Status}}" | grep subdeck
docker run --rm -v subdeck_subdeck-models:/models alpine:3.21 stat -c%s /models/*.gguf 2>/dev/null
docker logs --tail 4 subdeck-worker 2>&1 | tail -4