#!/bin/bash
cd ~/docker/subdeck
docker compose up -d 2>&1 | tail -15
docker ps -a --format "{{.Names}} {{.Status}}" | grep subdeck
docker compose logs --tail 15 2>&1 | tail -15