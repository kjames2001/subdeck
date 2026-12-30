#!/bin/bash
cd ~/docker/subdeck
docker compose pull whisper worker 2>&1 | tail -5
docker compose up -d
sleep 10
docker ps --format "{{.Names}} {{.Status}}" | grep subdeck
docker logs --tail 4 subdeck-whisper 2>&1 | tail -4