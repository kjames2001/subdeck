#!/bin/bash
# Build the TinyASR CLI and download the needed language packs into <repo>/tinyasr/.
# Runs in the Docker builder stage; also usable on any x86_64 Linux host
# (cargo + gcc required). The built binary needs only glibc at runtime.
# Usage: bash scripts/fetch-tinyasr.sh [--pin <git-sha>]
set -euo pipefail
PIN="${2:-}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$REPO/tinyasr"
SRC="$(mktemp -d)"
trap 'rm -rf "$SRC"' EXIT

mkdir -p "$OUT/models"
git clone -q --depth 1 --filter=blob:none --sparse \
    https://github.com/dkaraush/tinyasr.git "$SRC/tinyasr"
cd "$SRC/tinyasr"
git sparse-checkout set --skip-checks src include Cargo.toml
[ -n "$PIN" ] && git fetch -q --depth 1 origin "$PIN" && git checkout -q FETCH_HEAD
cargo build --release --features c-api
gcc -O2 -Iinclude "$REPO/scripts/tinyasr-transcribe.c" \
    target/release/libtinyasr.a -lpthread -ldl -lm -o "$OUT/transcribe"

HF="https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models"
for f in silero_vad.onnx tinylid.bin; do
    curl -sL --max-time 300 -o "$OUT/models/$f.gz" "$HF/$f.gz"
    gunzip -f "$OUT/models/$f.gz"
done
python3 - "$OUT" <<'PY'
import json, os, subprocess, sys
out = sys.argv[1]
# Only the packs needed: English, Chinese, Korean, Japanese, French.
# English ships in en-ru-uk; French ships in fr-de.
PACKS = ["en-ru-uk", "zh", "ko", "ja", "fr-de"]
files = [f"models/{p}.tzf.gz" for p in PACKS]
langs = {}
for rf in sorted(files):
    stem = os.path.basename(rf)[:-7]  # strip .tzf.gz
    dest_gz, dest = f"{out}/models/{stem}.tzf.gz", f"{out}/models/{stem}.tzf"
    if not os.path.isfile(dest):
        for attempt in range(6):
            subprocess.run(["curl", "-sL", "--retry", "5", "--retry-all-errors",
                            "--max-time", "600", "-C", "-",
                            "-o", dest_gz,
                            f"https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/{rf}"],
                           check=False)
            if os.path.isfile(dest_gz) and subprocess.run(
                    ["gzip", "-t", dest_gz]).returncode == 0:
                break
        subprocess.run(["gunzip", "-f", dest_gz], check=True)
    got = subprocess.run([f"{out}/transcribe", "langs", dest,
                          f"{out}/models/silero_vad.onnx"],
                         capture_output=True, text=True, check=True).stdout.strip()
    langs[stem] = got.split(",") if got else []
    print(stem, langs[stem])
with open(f"{out}/models/langs.json", "w", encoding="utf-8") as fh:
    json.dump(langs, fh, ensure_ascii=False, indent=1, sort_keys=True)
PY
echo "TinyASR assets ready in $OUT ($(du -sh "$OUT" | cut -f1))"