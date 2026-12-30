#!/bin/bash
docker run --rm -v subgen_subgen-models:/m mccloud/subgen:vulkan sh -c 'ls -lh /m/'
docker run --rm mccloud/subgen:vulkan sh -c 'whisper-server --help 2>&1 | head -20'