#!/bin/bash
docker images | grep -i subgen
docker inspect mccloud/subgen:vulkan --format "ENTRY={{json .Config.Entrypoint}} CMD={{json .Config.Cmd}}"
docker run --rm mccloud/subgen:vulkan sh -c 'ls /app /usr/local/bin 2>/dev/null | head -20; which whisper-server whisper-cli 2>/dev/null; find / -maxdepth 3 -name "*whisper*" -type f 2>/dev/null | head -10'