#!/bin/bash
cd ~/docker/subdeck
docker compose build --progress plain > ~/subdeck-build.log 2>&1
echo "BUILD_RC=$?" >> ~/subdeck-build.log
tail -5 ~/subdeck-build.log