#!/bin/bash
cd ~/docker/subdeck
docker compose down 2>&1 | tail -3
docker compose pull 2>&1 | tail -3
docker compose up -d 2>&1 | tail -8
sleep 5
docker ps --format "{{.Names}} {{.Status}}" | grep subdeck
docker logs --tail 5 subdeck-worker 2>&1 | tail -5