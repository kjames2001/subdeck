#!/bin/bash
cd ~/docker/subdeck
docker compose up -d
sleep 8
docker ps --format "{{.Names}} {{.Status}}" | grep subdeck
docker logs --tail 6 subdeck-worker 2>&1 | tail -6
docker logs --tail 3 subdeck-model-fetch 2>&1 | tail -3