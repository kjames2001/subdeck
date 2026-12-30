#!/bin/bash
docker run --rm -v subdeck_subdeck-models:/models -e TRANSLATE_REPO=tencent/Hy-MT3-1.8B-GGUF -e TRANSLATE_GGUF=Hy-MT3-1.8B-Q4_K_M.gguf alpine:3.21 sh -c '
set -e
echo "GGUF=[$TRANSLATE_GGUF] REPO=[$TRANSLATE_REPO]"
apk add --no-cache curl >/dev/null
curl -sL --retry 2 --max-time 60 -C - -o "/models/$TRANSLATE_GGUF" "https://huggingface.co/$TRANSLATE_REPO/resolve/main/$TRANSLATE_GGUF"
echo curl_rc=$?
ls -lh /models/
'