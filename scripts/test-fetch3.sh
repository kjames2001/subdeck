#!/bin/bash
docker run --rm -e TRANSLATE_REPO=tencent/Hy-MT3-1.8B-GGUF -e TRANSLATE_GGUF=Hy-MT3-1.8B-Q4_K_M.gguf -v subdeck_subdeck-models:/models alpine:3.21 sh -c '
set -e
EXPECTED=1348432160
if [ -f "/models/$TRANSLATE_GGUF" ] && [ "$(stat -c%s "/models/$TRANSLATE_GGUF")" = "$EXPECTED" ]; then
  echo "model present (size ok)"; exit 0
fi
rm -f "/models/$TRANSLATE_GGUF"
apk add --no-cache curl >/dev/null
curl -sL --retry 5 --retry-all-errors --max-time 3600 -C -
  -o "/models/$TRANSLATE_GGUF"
  "https://huggingface.co/$TRANSLATE_REPO/resolve/main/$TRANSLATE_GGUF"
echo "curl done rc=$?"
ls -lh /models/
'