#!/bin/bash
docker run --rm alpine:3.21 sh -c 'apk add --no-cache curl >/dev/null; curl -sL --max-time 30 -C - -o /tmp/x "https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/main/Hy-MT3-1.8B-Q4_K_M.gguf"; echo rc=$?; ls -lh /tmp/x'
echo ===without-C===
docker run --rm alpine:3.21 sh -c 'apk add --no-cache curl >/dev/null; curl -sL --max-time 30 -o /tmp/x "https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/main/Hy-MT3-1.8B-Q4_K_M.gguf"; echo rc=$?; ls -lh /tmp/x'