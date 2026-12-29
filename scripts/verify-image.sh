#!/bin/bash
docker images --format "{{.Repository}}:{{.Tag}} {{.Size}}" | grep subdeck
docker run --rm --entrypoint python3 subdeck-worker:latest -c "import file_to_srt, translate_srt, deck_subs; print('imports OK')"
docker run --rm --entrypoint /app/tinyasr/transcribe subdeck-worker:latest langs /app/tinyasr/models/en-ru-uk.tzf /app/tinyasr/models/silero_vad.onnx