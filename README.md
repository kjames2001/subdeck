# subdeck

Chinese subtitle pipeline for the Steam Deck media stack. Replaces SubGen
(whisper.cpp `large-v3-turbo`) with **TinyASR + tinylid** for transcription
and **Hy-MT3** for translation, both running locally on the Deck.

Per video file:

1. Skip if `.zh.srt` already exists, a fresh (< 7 days) failure is recorded,
   or a `.zh_hardcoded` / `.zh_softsubs` marker exists.
2. Skip files with external or embedded subtitle streams.
3. Sample 3 frames, ask a vision LLM (optional, via `VISION_URL`) whether
   subtitles are burned in.
4. Transcribe with TinyASR; auto-detect language with tinylid over the
   `en-ru-uk`, `zh`, `ko`, `ja`, `fr-de` packs. Drop hallucinated credit
   cues and collapse loops.
5. Already Chinese? Keep it. Otherwise translate to Simplified Chinese
   with Hy-MT3 on a local `llama.cpp` Vulkan server, preserving cue
   indices and timestamps exactly.
6. Write `<stem>.<lang>.srt` next to the video; Jellyfin picks it up.

## Quick start (any host)

```bash
git clone https://github.com/kjames2001/subdeck
cd subdeck
cp .env.example .env   # set MEDIA_ROOT to your media directory
docker compose up -d   # pulls images, auto-downloads model + packs
```

Defaults are the ones tuned on the Deck: TinyASR packs
`en-ru-uk,zh,ko,ja,fr-de`, Hy-MT3-1.8B Q4_K_M, output language `zh`.
Change them in `.env` — no rebuild needed:

- `PACKS` — TinyASR packs auto-downloaded into a named volume on first
  start (any pack from the TinyASR HF repo, e.g. `es-pt`, `ar`, `hi-mr-ur`).
- `TRANSCRIBE_MODEL` — force one pack instead of tinylid auto-detect.
- `STT_ENGINE=whisper` + `WHISPER_URL` — use a whisper.cpp `/asr` server
  (e.g. SubGen) instead of TinyASR.
- `TRANSLATE_REPO` / `TRANSLATE_GGUF` — any Hugging Face repo + GGUF
  served by llama.cpp.
- `TARGET_LANG` — output language code (`zh`, `en`, `ja`, `ko`, `fr`, …);
  output files are `<stem>.<lang>.srt`.
- `BAZARR_URL` + `BAZARR_API_KEY` — process Bazarr's
  `/api/movies/wanted` and `/api/episodes/wanted` lists first
  (Bazarr-style, like Sonarr/Radarr integration); falls back to a
  plain filesystem scan when unset or unreachable.

## Deck install (SSD-eject wiring)

The stack is managed by the existing `deck-stack@.service` template
(`WorkingDirectory=/var/home/kjames2001/docker/%i`), so it joins
`deck-media-active.target`: it starts when the download SSD is mounted
and on AC, and **stops automatically on SSD ejection** (via
`deck-media-eject` / `deck-media-ctl`), like the other media stacks.

```bash
git clone https://github.com/kjames2001/subdeck ~/docker/subdeck
cd ~/docker/subdeck
printf 'MEDIA_ROOT=/var/mnt/media\nMEDIA=/media/media\nBAZARR_PATH_MAP=/movies:/media/media/movies,/tv:/media/media/series\n' > .env
# optional: BAZARR_URL=http://bazarr:6767 + BAZARR_API_KEY=...
sudo systemctl enable --now deck-stack@subdeck.service
```

## Measured on the Deck (180 s segment, The Hunting Wives S02E01)

| Stage | Result |
|---|---|
| TinyASR transcription (dialogue section) | 76 cues / 570 words, 5.6 s decode (RTF 0.03) |
| SubGen whisper.cpp large-v3-turbo | 39 cues / 449 words |
| Hy-MT3 Vulkan bench (Q4_K_M) | 514.1 prompt t/s, 41.2 generation t/s |
| Hy-MT3 CPU bench (Q4_K_M) | 299.6 prompt t/s, 9.0 generation t/s |
| Hy-MT3 translation of 76 cues | 59.7 s |

Known weakness: TinyASR's VAD drops speech under a heavy music bed
(the opening 85 s of the test episode). SubGen caught that section.
Keep SubGen as a fallback if that matters.

## Credits

- [OpenDub](https://github.com/rugabunda/OpenDub) (AGPL-3.0) — original
  file-to-SRT cue logic.
- [TinyASR](https://github.com/dkaraush/tinyasr) (GPL-3.0) by dkaraush,
  model packs via [TelegramMessenger/TinyASR](https://huggingface.co/TelegramMessenger/TinyASR).
- [Hy-MT3](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF) by Tencent.
- [llama.cpp](https://github.com/ggml-org/llama.cpp).

## Tests

```bash
python3 -m pytest tests/ -q
```