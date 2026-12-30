#!/bin/bash
cd ~/docker/subdeck
docker compose pull worker 2>&1 | tail -1
docker compose up -d worker 2>&1 | tail -3
sleep 6
curl -s -m 5 -X POST http://127.0.0.1:8098/api/webhook -d "{}"; echo
python3 ~/docker/subdeck/register-arr-webhooks.py