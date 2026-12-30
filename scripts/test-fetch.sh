#!/bin/bash
docker run --rm -e TRANSLATE_REPO=tencent/Hy-MT3-1.8B-GGUF -e TRANSLATE_GGUF=Hy-MT3-1.8B-Q4_K_M.gguf alpine:3.21 sh -c 'echo URL=https://huggingface.co/$TRANSLATE_REPO/resolve/main/$TRANSLATE_GGUF'
docker run --rm -v subdeck_subdeck-models:/models alpine:3.21 ls -lh /models/