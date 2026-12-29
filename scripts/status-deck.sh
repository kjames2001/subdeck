#!/bin/bash
pgrep -a -f "docker compose" | head -3
docker images --format "{{.Repository}} {{.Size}}" | grep -E "subdeck|python" | head -5
ls -lh ~/subdeck-build.log
tail -4 ~/subdeck-build.log