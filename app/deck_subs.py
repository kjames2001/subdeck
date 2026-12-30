#!/usr/bin/env python3
"""subdeck — Chinese subtitles for the Deck media library.

Pipeline per video file:
  1. skip if <name>.zh.srt exists, or a fresh (< 7 days) failure entry is
     recorded in the state DB, or a .zh_hardcoded / .zh_softsubs marker
     exists (markers live next to the video, on the media SSD).
  2. skip files with external subtitle files or embedded subtitle streams.
  3. sample 3 frames -> vision LLM: skip files with hardcoded (burned-in)
     subtitles. Only when VISION_URL is set; failure is non-fatal.
  4. transcribe with TinyASR + tinylid (file_to_srt.py), drop hallucinated
     credit cues and collapse loops.
  5. if the transcript is already Chinese, keep it; else translate to
     Simplified Chinese with Hy-MT3 (llama.cpp server), preserving
     cue indices and timestamps.
  6. write <stem>.zh.srt next to the video; Jellyfin picks it up.

Run by the subdeck worker container (loop, every INTERVAL seconds) or
manually: --file PATH, --limit N, --clean SRT... (re-filter outputs).
"""
import argparse, base64, glob, json, os, re, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import file_to_srt
import translate_srt

MEDIA = Path(os.environ.get("MEDIA", "/media/media"))
def media_dirs():
    explicit = [d for d in os.environ.get("MEDIA_DIRS", "").split(",") if d]
    if explicit:
        return explicit
    try:
        return sorted(p.name for p in MEDIA.iterdir() if p.is_dir())
    except OSError:
        return []
VIDEO_EXT = {".mkv", ".mp4", ".avi", ".mov", ".ts", ".m4v", ".wmv", ".flv", ".webm"}
HYMT3_URL = os.environ.get("HYMT3_URL", "http://hy-mt3:8080/v1/chat/completions")
HYMT3_MODEL = os.environ.get("HYMT3_MODEL", os.environ.get("TRANSLATE_MODEL", "Hy-MT3-1.8B-Q4_K_M"))
STT_ENGINE = os.environ.get("STT_ENGINE", "tinyasr")  # tinyasr | whisper
WHISPER_URL = os.environ.get("WHISPER_URL", "http://whisper:9000")  # subgen-style /asr
TRANSCRIBE_MODEL = os.environ.get("TRANSCRIBE_MODEL", "")  # force a pack, e.g. en-ru-uk
VISION_URL = os.environ.get("VISION_URL", "")  # e.g. seppia chat completions endpoint
VISION_MODEL = os.environ.get("VISION_MODEL", "qwen4-35b-a3b")
TINYASR_DIR = os.environ.get("TINYASR_DIR", "/app/tinyasr")
THREADS = int(os.environ.get("TINYASR_THREADS", "4"))
STATE_DIR = Path(os.environ.get("STATE_DIR", "/state"))
TARGET_LANG = os.environ.get("TARGET_LANG", "zh")  # output language code
OUT_SUFFIX = f".{TARGET_LANG}.srt"                 # <stem>.zh.srt etc.
BAZARR_URL = os.environ.get("BAZARR_URL", "")      # e.g. http://bazarr:6767
BAZARR_API_KEY = os.environ.get("BAZARR_API_KEY", "")
# Bazarr-side mount -> worker-side mount, e.g. "/movies:/media/movies,/tv:/media/series"
BAZARR_PATH_MAP = os.environ.get(
    "BAZARR_PATH_MAP", "/movies:/media/media/movies,/tv:/media/media/series")
FAIL_MARKER_TTL = 7 * 86400

HALLUCINATION = re.compile(
    r"字幕(制作|志愿者|由|提供|翻译|校对|组|:|：)|中文字幕|"
    r"(点赞|订阅|转发|打赏).*(点赞|订阅|转发|打赏)|明镜与点点|请不吝|"
    r"DimaTorzok|Amara\.org|CastingWords|"
    r"(感谢|谢谢)(收看|观看|大家观看)")
LOOP_MAX = 3


def log(msg):
    print(f"[subdeck] {msg}", flush=True)


class Abort(Exception):
    """Disk or Hy-MT3 went away mid-run: stop without writing a fail marker."""


def disk_present():
    """True if the media root is reachable. On the Deck the root is an
    exFAT automount whose mount table entry disappears when unplugged,
    so check the table there instead of stat-ing (which can hang)."""
    try:
        if MEDIA.is_dir():
            with open("/proc/self/mounts") as f:
                if any(p[1] == str(MEDIA.parent) and p[2] == "exfat"
                       for p in (l.split() for l in f) if len(p) > 2):
                    return True
            return True
    except OSError:
        pass
    return False


def sidecar(path, ext):
    return path.with_name(path.stem + ext)


FAIL_DB = STATE_DIR / "failures.json"


def fail_db_load():
    try:
        return json.loads(FAIL_DB.read_text())
    except Exception:
        return {}


def fail_db_save(db):
    FAIL_DB.parent.mkdir(parents=True, exist_ok=True)
    tmp = FAIL_DB.with_name(FAIL_DB.name + ".tmp")
    tmp.write_text(json.dumps(db, ensure_ascii=False, indent=0))
    os.replace(tmp, FAIL_DB)


def set_fail(path, reason):
    db = fail_db_load()
    db[str(path)] = {"reason": str(reason)[:300], "ts": time.time()}
    fail_db_save(db)


def clear_fail(path):
    db = fail_db_load()
    if str(path) in db:
        del db[str(path)]
        fail_db_save(db)


def is_fresh_fail(path):
    e = fail_db_load().get(str(path))
    return bool(e) and time.time() - e["ts"] < FAIL_MARKER_TTL


TS_LINE = re.compile(r"^\d\d:\d\d:\d\d,\d\d\d --> \d\d:\d\d:\d\d,\d\d\d")


def parse_srt(srt):
    """Line-based SRT parser: a cue starts at an index line followed by a
    timestamp line, so cues glued together by a missing blank line are
    split back apart."""
    lines = srt.replace("\r\n", "\n").split("\n")
    cues, i = [], 0
    while i < len(lines):
        if lines[i].strip().isdigit() and i + 1 < len(lines) and TS_LINE.match(lines[i + 1].strip()):
            cues.append([lines[i + 1].strip(), []])
            i += 2
            continue
        if cues and lines[i].strip():
            cues[-1][1].append(lines[i].strip())
        i += 1
    return [(ts, "\n".join(t)) for ts, t in cues]


def clean_srt(srt):
    out, prev, run = [], None, 0
    for ts, text in parse_srt(srt):
        if not text or HALLUCINATION.search(text):
            continue
        run = run + 1 if text == prev else 1
        prev = text
        if run > LOOP_MAX:
            continue
        out.append((ts, text))
    return "".join(f"{i}\n{ts}\n{t}\n\n" for i, (ts, t) in enumerate(out, 1))


def vision_llm(messages, timeout=120, max_tokens=50):
    payload = json.dumps({"model": VISION_MODEL, "messages": messages,
                          "max_tokens": max_tokens, "temperature": 0}).encode()
    req = urllib.request.Request(VISION_URL, data=payload,
                                 headers={"Content-Type": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())["choices"][0]["message"]["content"]
        except Exception:
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))


def has_soft_subs(path):
    base = glob.escape(str(path.with_name(path.stem)))
    for ext in ("srt", "ass", "ssa", "sub", "idx", "vtt"):
        for hit in glob.glob(f"{base}.{ext}") + glob.glob(f"{base}.*.{ext}"):
            if not hit.endswith(OUT_SUFFIX):
                return True
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "s",
                              "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                              str(path)], capture_output=True, text=True, timeout=120)
        return "subtitle" in out.stdout
    except Exception:
        return False


def has_hardcoded_subs(path):
    if not VISION_URL:
        return False
    dur = None
    try:
        out = subprocess.run(["ffprobe", "-v", "error",
                              "-show_entries", "format=duration", "-of", "json",
                              str(path)], capture_output=True, text=True, timeout=60)
        dur = float(json.loads(out.stdout)["format"]["duration"])
    except Exception:
        pass
    imgs = []
    for frac in (0.15, 0.5, 0.8):
        ss = dur * frac if dur else 60 * frac
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
            subprocess.run(["ffmpeg", "-v", "error", "-ss", str(ss), "-i", str(path),
                            "-frames:v", "1", "-q:v", "4", "-y", f.name],
                           capture_output=True, timeout=120)
            imgs.append(f.name)
    try:
        content = [{"type": "text", "text":
                    "These are 3 frames from a movie. Do any of them show hardcoded "
                    "(burned-in) subtitles — text rendered into the picture itself? "
                    'Answer only JSON: {"hardcoded": true/false}'}]
        for p in imgs:
            b64 = base64.b64encode(Path(p).read_bytes()).decode()
            content.append({"type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
        reply = vision_llm([{"role": "user", "content": content}])
        return bool(json.loads(reply.strip().strip("`json \n"))["hardcoded"]) if "hardcoded" in reply else False
    except Exception as e:
        log(f"  hardcode check failed ({e}); treating as no hardcode")
        return False
    finally:
        for p in imgs:
            try:
                os.unlink(p)
            except OSError:
                pass


def transcribe_whisper(path):
    """Extract audio and POST to a whisper.cpp server (subgen-style /asr)."""
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "a.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn",
                        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-y", wav],
                       capture_output=True, timeout=1800, check=True)
        boundary = "subdeck"
        body = (f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="audio_file"; filename="a.wav"\r\n'
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + \
            Path(wav).read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(
            f"{WHISPER_URL.rstrip('/')}/asr?output=srt&task=transcribe",
            data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urllib.request.urlopen(req, timeout=18000) as r:
            return r.read().decode("utf-8", "replace")


def transcribe(path):
    """Transcribe with TinyASR; returns SRT text or ''."""
    if STT_ENGINE == "whisper":
        log(f"  stt=whisper {WHISPER_URL}")
        return transcribe_whisper(path)
    binary = os.path.join(TINYASR_DIR, "transcribe")
    f32 = file_to_srt.extract_audio(str(path), "ffmpeg")
    try:
        if TRANSCRIBE_MODEL and TRANSCRIBE_MODEL in file_to_srt.load_pack_langs(TINYASR_DIR):
            language = file_to_srt.load_pack_langs(TINYASR_DIR)[TRANSCRIBE_MODEL][0]
            pack = TRANSCRIBE_MODEL
        else:
            language, prob, pack = file_to_srt.resolve_language(
                binary, TINYASR_DIR, f32, TRANSCRIBE_MODEL or "auto", THREADS)
        segments, decode_s = file_to_srt.transcribe(
            binary, TINYASR_DIR, pack, language, f32, THREADS)
        segments = file_to_srt.rechunk_words(segments)
        segments = [(s, e, file_to_srt.collapse_repeats(t)[0]) for s, e, t in segments]
        srt, _kept = file_to_srt.build_srt(segments)
        log(f"  tinyasr pack={pack} lang={language} decode={decode_s:.1f}s")
        return srt
    finally:
        try:
            os.unlink(f32)
        except OSError:
            pass


def translate(srt):
    """Translate an SRT to Simplified Chinese via Hy-MT3, timestamps kept.
    One retry: llama-server restarts under memory pressure."""
    cues = translate_srt.parse_cues(srt)
    for attempt in range(2):
        try:
            out = translate_srt.translate_cues(cues, HYMT3_URL, HYMT3_MODEL,
                                               batch=20, target_lang=TARGET_LANG)
            return "\n\n".join(out) + "\n"
        except Exception:
            if attempt == 1:
                raise
            time.sleep(10)


def process(path):
    zh = sidecar(path, OUT_SUFFIX)
    hard = sidecar(path, f".{TARGET_LANG}_hardcoded")
    soft = sidecar(path, f".{TARGET_LANG}_softsubs")
    if zh.exists() or hard.exists() or soft.exists():
        return "skip"
    if is_fresh_fail(path):
        return "skip"
    if has_soft_subs(path):
        soft.touch()
        log(f"soft/embedded subs, skipped: {path}")
        return "softsubs"
    if has_hardcoded_subs(path):
        hard.touch()
        log(f"HARDCODED, skipped: {path}")
        return "hardcoded"
    log(f"transcribing: {path}")
    try:
        srt = transcribe(path)
    except Exception as e:
        if not disk_present():
            raise Abort(f"disk went away during {path.name}: {e}")
        set_fail(path, str(e))
        log(f"transcribe error: {path}: {e}")
        return "error"
    if not srt.strip() or " --> " not in srt:
        set_fail(path, "no speech detected")
        log(f"no speech: {path}")
        return "empty"
    srt = clean_srt(srt)
    if not srt.strip():
        set_fail(path, "only hallucinated cues")
        log(f"only hallucinated cues: {path}")
        return "empty"
    text = re.sub(r"[^\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7a3]", "", srt)
    if TARGET_LANG in ("zh", "ja", "ko") and len(text) / max(len(srt), 1) > 0.3:
        zh.write_text(srt, encoding="utf-8")
        clear_fail(path)
        log(f"already {TARGET_LANG}, saved: {zh}")
        return "done"
    try:
        zh.write_text(clean_srt(translate(srt)), encoding="utf-8")
    except Exception as e:
        set_fail(path, f"translate error: {e}")
        log(f"translate error: {path}: {e}")
        return "error"
    clear_fail(path)
    log(f"done: {zh}")
    return "done"


def bazarr_wanted():
    """Wanted video paths from Bazarr, translated to worker-side mounts.

    Uses /api/movies/wanted and /api/episodes/wanted (entries carry a
    `path` in Bazarr's own mount namespace, e.g. /movies/... or /tv/...).
    Returns None if Bazarr is unreachable or unconfigured, so the caller
    falls back to the plain filesystem scan.
    """
    if not BAZARR_URL or not BAZARR_API_KEY:
        return None
    paths = []
    for kind in ("movies", "episodes"):
        try:
            req = urllib.request.Request(
                f"{BAZARR_URL.rstrip('/')}/api/{kind}/wanted?apikey={BAZARR_API_KEY}")
            with urllib.request.urlopen(req, timeout=60) as r:
                entries = json.load(r)
        except Exception as e:
            log(f"bazarr {kind}/wanted failed ({e}); filesystem scan fallback")
            return None
        for e in entries:
            p = e.get("path")
            if p:
                paths.append(p)
    out = []
    for p in paths:
        for src, dst in (pair.split(":", 1) for pair in BAZARR_PATH_MAP.split(",") if ":" in pair):
            if p == src or p.startswith(src + "/"):
                out.append(Path(dst + p[len(src):]))
                break
    log(f"bazarr wanted: {len(out)} files")
    return out


def scan(args):
    wanted = bazarr_wanted()
    if wanted is not None:
        done = 0
        for p in sorted(wanted):
            if not p.is_file():
                continue
            r = process(p)
            if r in ("done", "hardcoded", "softsubs"):
                done += 1
                if args.limit and done >= args.limit:
                    return
        return
    if not disk_present():
        raise Abort("media disk not mounted")
    done = 0
    for d in media_dirs():
        root = MEDIA / d
        if not root.is_dir():
            continue
        for dirpath, _, files in os.walk(root):
            for f in sorted(files):
                p = Path(dirpath) / f
                if p.suffix.lower() not in VIDEO_EXT:
                    continue
                if not disk_present():
                    raise Abort("media disk went away")
                r = process(p)
                if r in ("done", "hardcoded", "softsubs"):
                    done += 1
                    if args.limit and done >= args.limit:
                        return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--clean", nargs="+", metavar="SRT",
                    help="re-run the hallucination/loop filter on existing .zh.srt files in place")
    args = ap.parse_args()
    if args.clean:
        for s in map(Path, args.clean):
            before = s.read_text(encoding="utf-8", errors="replace")
            after = clean_srt(before)
            n0 = len(re.findall(r" --> ", before)); n1 = len(re.findall(r" --> ", after))
            if after != before:
                s.write_text(after, encoding="utf-8")
            log(f"cleaned {s.name}: {n0} -> {n1} cues{'' if after != before else ' (unchanged)'}")
        return
    if args.file:
        process(Path(args.file))
        return
    try:
        scan(args)
    except Abort as e:
        log(f"aborting run, no fail marker written: {e}")


if __name__ == "__main__":
    main()