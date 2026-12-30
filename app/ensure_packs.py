#!/usr/bin/env python3
"""Ensure the PACKS env list of TinyASR language packs exists in TINYASR_DIR.

Downloads missing <stem>.tzf.gz from the TinyASR HF repo, unpacks, and
regenerates models/langs.json. Idempotent; safe to run on every start.
PACKS is a comma list of pack stems, e.g. "en-ru-uk,zh,ko,ja,fr-de,es-pt".
"""
import gzip, json, os, subprocess, sys, urllib.request
from pathlib import Path

HF = "https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models"


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "subdeck"})
    with urllib.request.urlopen(req, timeout=600) as r, open(dest, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)


def main():
    packs = [p.strip() for p in os.environ.get("PACKS", "en-ru-uk,zh,ko,ja,fr-de").split(",") if p.strip()]
    d = Path(os.environ.get("TINYASR_DIR", "/app/tinyasr"))
    models = d / "models"
    models.mkdir(parents=True, exist_ok=True)
    binary = d / "transcribe"
    for name in ("silero_vad.onnx", "tinylid.bin"):
        if not (models / name).exists():
            print(f"[ensure_packs] downloading {name}")
            download(f"{HF}/{name}.gz", models / f"{name}.gz")
            with gzip.open(models / f"{name}.gz", "rb") as src, open(models / name, "wb") as out:
                out.write(src.read())
            (models / f"{name}.gz").unlink()
    for stem in packs:
        dest = models / f"{stem}.tzf"
        if not dest.exists():
            print(f"[ensure_packs] downloading pack {stem}")
            gz = models / f"{stem}.tzf.gz"
            download(f"{HF}/{stem}.tzf.gz", gz)
            with gzip.open(gz, "rb") as src, open(dest, "wb") as out:
                out.write(src.read())
            gz.unlink()
    langs = {}
    for stem in sorted(packs):
        got = subprocess.run([str(binary), "langs", str(models / f"{stem}.tzf"),
                              str(models / "silero_vad.onnx")],
                             capture_output=True, text=True, check=True).stdout.strip()
        langs[stem] = got.split(",") if got else []
        print(f"[ensure_packs] {stem}: {langs[stem]}")
    (models / "langs.json").write_text(json.dumps(langs, ensure_ascii=False, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())