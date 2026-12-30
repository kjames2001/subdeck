#!/bin/bash
docker volume ls | grep subdeck
docker run --rm -v subdeck_subdeck-state:/state alpine rm -f /state/failures.json
bash ~/docker/subdeck/up-deck.sh