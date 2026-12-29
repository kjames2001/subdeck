#!/bin/bash
# Download the Hy-MT3 Q4_K_M GGUF into ./models/ (bind-mounted read-only
# into the hy-mt3 container). Run once on the Deck.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p models
URL="https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/main/Hy-MT3-1.8B-Q4_K_M.gguf"
if [ -f models/Hy-MT3-1.8B-Q4_K_M.gguf ] && [ "$(stat -c%s models/Hy-MT3-1.8B-Q4_K_M.gguf)" = 1348432160 ]; then
    echo "already present (1,348,432,160 bytes)"
    exit 0
fi
curl -sL --retry 5 --retry-all-errors --max-time 1800 -C - \
    -o models/Hy-MT3-1.8B-Q4_K_M.gguf "$URL"
[ "$(stat -c%s models/Hy-MT3-1.8B-Q4_K_M.gguf)" = 1348432160 ] \
    || { echo "size mismatch"; exit 1; }
echo "Hy-MT3 Q4_K_M ready in models/"