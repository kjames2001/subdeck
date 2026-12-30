#!/bin/bash
docker run --rm -v subdeck_subdeck-models:/models alpine:3.21 ls -lah /models/
docker logs subdeck-model-fetch 2>&1 | tail -5