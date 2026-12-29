# file_to_srt.py - file -> .srt subtitle mode for subdeck
#
# Transcribes a whole media file with Telegram's TinyASR
# (https://github.com/dkaraush/tinyasr) and writes one SRT cue per
# sentence/pause segment, keeping word timestamps. Translation is done
# by deck_subs.py with Hy-MT3 (Tencent) on the Deck's llama.cpp server.
#
# Usage:
#   python app/file_to_srt.py INPUT -o OUT.srt \
#       [--language auto|en|zh|...] [--threads N]
#
#   python app/file_to_srt.py movie.mkv            # -> movie.srt
#   python app/file_to_srt.py clip.wav -o clip.zh.srt --language zh
#
# --language auto (default) runs tinylid over the shipped packs and picks
# the pack containing the detected language. Assets live in
# <repo>/tinyasr/ (binary + models/*.tzf + langs.json); build them with
# scripts/fetch-tinyasr.sh, or point --tinyasr-dir elsewhere.
# Credit: rugabunda/OpenDub https://github.com/rugabunda/OpenDub (AGPL-3.0)
#         dkaraush/tinyasr https://github.com/dkaraush/tinyasr (GPL-3.0)
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

_SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+")


def _alnum_key(s):
    return "".join(ch for ch in s.lower() if ch.isalnum())


def _is_cjk(ch):
    return bool(ch) and ("\u4e00" <= ch <= "\u9fff" or "\u3040" <= ch <= "\u30ff"
                         or "\uac00" <= ch <= "\ud7a3" or "\u1100" <= ch <= "\u11ff")


def collapse_repeats(text):
    """Collapse repetition loops inside one segment.

    Simplified port of opendub.pyw collapse_repeats(): whole-text word
    loops ('thank you thank you' -> 'thank you') and periodic sentence
    loops ('A. B. A. B.' -> 'A. B.'). Returns (cleaned_text, removed_count).
    """
    t = (text or "").strip()
    if not t:
        return t, 0
    removed = 0
    words = t.split()
    n = len(words)
    if n >= 2:
        for u in range(1, min(9, n // 2 + 1)):
            if n % u:
                continue
            k = n // u
            if k < (4 if u == 1 else 2):
                continue
            unit = [_alnum_key(w) for w in words[:u]]
            if any(unit) and all(_alnum_key(words[i]) == unit[i % u] for i in range(n)):
                t = " ".join(words[:u])
                removed += k - 1
                break
    parts = [p.strip() for p in _SENT_SPLIT_RE.split(t) if p.strip()]
    if len(parts) >= 2:
        keys = [_alnum_key(p) for p in parts]
        for u in range(1, len(parts) // 2 + 1):
            if (len(parts) % u == 0 and len(parts) // u >= 2
                    and keys == keys[:u] * (len(parts) // u) and any(keys[:u])):
                removed += len(parts) - u
                parts = parts[:u]
                break
    return " ".join(parts) if parts else t, removed


def format_ts(seconds):
    """Seconds -> SRT timestamp HH:MM:SS,mmm. Negative clamps to zero."""
    seconds = max(0.0, float(seconds))
    ms_total = int(round(seconds * 1000))
    hours, rem = divmod(ms_total, 3600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def build_srt(segments):
    """(start, end, text) tuples -> SRT text.

    Drops empty text, collapses consecutive duplicate cues, fixes
    overlaps (previous cue ends at the next cue's start) and guarantees
    a minimum cue duration of 100 ms. Returns (srt_text, kept_count).
    """
    cues = []
    for start, end, text in segments:
        text = (text or "").strip()
        if not text:
            continue
        if cues and cues[-1][2] == text:
            continue
        cues.append([float(start), float(end), text])
    for i, cue in enumerate(cues):
        if cue[1] <= cue[0]:
            cue[1] = cue[0] + 0.1
        if i + 1 < len(cues) and cue[1] > cues[i + 1][0]:
            cue[1] = max(cue[0] + 0.1, cues[i + 1][0])
    blocks = []
    for i, (start, end, text) in enumerate(cues, 1):
        blocks.append(f"{i}\n{format_ts(start)} --> {format_ts(end)}\n{text}\n\n")
    return "".join(blocks), len(cues)


def extract_audio(src, ffmpeg):
    """Decode any ffmpeg-readable file to raw 16 kHz mono float32 temp file.

    TinyASR's file API wants float32 PCM, not a WAV container.
    """
    tmp = tempfile.NamedTemporaryFile(suffix=".16k.f32", delete=False)
    tmp.close()
    subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", src,
         "-ar", "16000", "-ac", "1", "-f", "f32le", tmp.name],
        check=True)
    return tmp.name


class _Word:
    __slots__ = ("start", "end", "word")

    def __init__(self, start, end, word):
        self.start, self.end, self.word = float(start), float(end), word


def _join_words(words):
    """Join word pieces: no space before a hyphen or between CJK pieces."""
    text = ""
    for w in words:
        piece = w.word.strip()
        if not piece:
            continue
        if not text:
            text = piece
        elif piece.startswith("-") or _is_cjk(piece[0]) or _is_cjk(text[-1]):
            text += piece
        else:
            text += " " + piece
    return text


def rechunk_words(segments):
    """Re-chunk word-timestamped segments into readable SRT cues.

    Split on sentence-ending punctuation, on a >0.3 s pause between words,
    or when a cue would exceed 8 s / 56 characters. Cue times come from
    the first and last word, so trailing silence stays out of the cue.
    Segments without word timestamps fall through unchanged.
    """
    out = []
    for start, end, text, words in segments:
        if not words:
            out.append((start, end, text))
            continue
        cue_words = []
        cue_start = None

        def flush():
            if cue_words:
                out.append((cue_start, cue_words[-1].end, _join_words(cue_words)))

        for w in words:
            if cue_words and (w.start - cue_words[-1].end > 0.3
                              or w.end - cue_start > 8.0
                              or len(_join_words(cue_words + [w])) > 56):
                flush()
                cue_words, cue_start = [], None
            if not cue_words:
                cue_start = w.start
            cue_words.append(w)
            if w.word.strip() and w.word.strip()[-1] in ".!?。！？":
                flush()
                cue_words, cue_start = [], None
        flush()
    return out


def load_pack_langs(tinyasr_dir):
    """{pack stem: [language codes]} from langs.json (generated by fetch script)."""
    path = os.path.join(tinyasr_dir, "models", "langs.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _run_tinyasr(binary, *args):
    return subprocess.run([binary, *args], check=True,
                          capture_output=True, text=True, encoding="utf-8")


def detect_language(binary, tinyasr_dir, f32_path, threads):
    """tinylid over every shipped pack's languages. Returns (lang, prob)."""
    langs = load_pack_langs(tinyasr_dir)
    candidates = sorted({lang for pack in langs.values() for lang in pack})
    out = _run_tinyasr(binary, "lid",
                       os.path.join(tinyasr_dir, "models", "tinylid.bin"),
                       os.path.join(tinyasr_dir, "models", "silero_vad.onnx"),
                       ",".join(candidates), str(threads), f32_path)
    lang, prob = out.stdout.split()
    return lang, float(prob)


def pack_for_language(tinyasr_dir, language):
    """First shipped pack (alphabetical) that can recognise `language`."""
    langs = load_pack_langs(tinyasr_dir)
    wanted = language.lower()
    for stem in sorted(langs):
        for code in langs[stem]:
            if code.lower() == wanted or code.lower().split("-")[0] == wanted:
                return stem
    return None


def resolve_language(binary, tinyasr_dir, f32_path, language, threads):
    """Returns (language, prob or None, pack stem). Detects when auto."""
    if language and language.lower() != "auto":
        stem = pack_for_language(tinyasr_dir, language)
        if stem is None:
            sys.exit(f"no shipped TinyASR pack covers language: {language}")
        return language, None, stem
    lang, prob = detect_language(binary, tinyasr_dir, f32_path, threads)
    stem = pack_for_language(tinyasr_dir, lang)
    if stem is None:
        sys.exit(f"tinylid detected {lang} (p={prob:.2f}) but no shipped pack covers it")
    return lang, prob, stem


def transcribe(binary, tinyasr_dir, pack, language, f32_path, threads):
    """Run TinyASR file mode. Returns ((start, end, text, words), decode_s)."""
    t0 = time.time()
    out = _run_tinyasr(binary, "transcribe",
                       os.path.join(tinyasr_dir, "models", pack + ".tzf"),
                       os.path.join(tinyasr_dir, "models", "silero_vad.onnx"),
                       language, str(threads), f32_path)
    elapsed = time.time() - t0
    words = []
    for line in out.stdout.splitlines():
        line = line.strip()
        if line:
            words.extend(_Word(w["start"], w["end"], w["text"])
                         for w in json.loads(line))
    if not words:
        return [], elapsed
    return [(words[0].start, words[-1].end, _join_words(words), words)], elapsed


def default_tinyasr_dir():
    if os.environ.get("TINYASR_DIR"):
        return os.environ["TINYASR_DIR"]
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(here), "tinyasr")


def main():
    ap = argparse.ArgumentParser(description="OpenDub file -> .srt (TinyASR, timestamps preserved)")
    ap.add_argument("input", help="source audio or video file")
    ap.add_argument("-o", "--output", default=None,
                    help="output .srt (default: <input stem>.srt)")
    ap.add_argument("--language", default="auto",
                    help="source language code, or auto via tinylid (default: auto)")
    ap.add_argument("--threads", type=int, default=max(1, os.cpu_count() or 4),
                    help="TinyASR threads (default: all CPUs)")
    ap.add_argument("--tinyasr-dir", default=None,
                    help="TinyASR assets dir (default: <repo>/tinyasr)")
    a = ap.parse_args()

    ffmpeg = shutil.which("ffmpeg") or os.environ.get("FFMPEG") or "ffmpeg"
    if not os.path.isfile(a.input):
        sys.exit(f"input not found: {a.input}")
    tinyasr_dir = a.tinyasr_dir or default_tinyasr_dir()
    binary = os.path.join(tinyasr_dir, "transcribe")
    if not os.path.isfile(binary):
        sys.exit(f"TinyASR binary not found: {binary} (run scripts/fetch-tinyasr.sh)")
    if not os.path.isfile(os.path.join(tinyasr_dir, "models", "langs.json")):
        sys.exit(f"langs.json not found in {tinyasr_dir}/models (run scripts/fetch-tinyasr.sh)")
    out = a.output or os.path.splitext(a.input)[0] + ".srt"

    t0 = time.time()
    f32 = extract_audio(a.input, ffmpeg)
    try:
        language, prob, pack = resolve_language(binary, tinyasr_dir, f32,
                                                a.language, a.threads)
        segments, decode_s = transcribe(binary, tinyasr_dir, pack, language,
                                        f32, a.threads)
        raw = len(segments)
        segments = rechunk_words(segments)
        segments = [(s, e, collapse_repeats(t)[0]) for s, e, t in segments]
        srt, kept = build_srt(segments)
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(srt)
        audio_secs = os.path.getsize(f32) / (16000 * 4)
        print(f"[file-to-srt] pack={pack} language={language} "
              f"{'p=' + format(prob, '.2f') if prob is not None else ''} "
              f"decode={decode_s:.1f}s audio={audio_secs:.1f}s "
              f"RTF={decode_s / audio_secs if audio_secs else 0:.2f} "
              f"segments={raw} kept={kept} -> {out}")
        return 0
    finally:
        try:
            os.unlink(f32)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())