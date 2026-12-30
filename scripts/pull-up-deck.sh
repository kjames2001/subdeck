#!/bin/bash
cd ~/docker/subdeck
docker compose pull
docker compose up -d
sleep 5
docker ps --format "{{.Names}} {{.Status}}" | grep subdeck
docker logs --tail 5 subdeck-worker 2>&1 | tail -5