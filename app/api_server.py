#!/usr/bin/env python3
"""Bazarr-style REST API for subdeck.

Arr services (Bazarr, Sonarr, Radarr, Jellyfin plugins, scripts) can
talk to subdeck the same way they talk to Bazarr, instead of only
waiting for the filesystem scan:

    GET  /api/system/status?apikey=KEY
    GET  /api/subtitles/wanted?apikey=KEY[&limit=N]
    GET  /api/subtitles/all?apikey=KEY
    GET  /api/subtitles/{id}?apikey=KEY
    GET  /api/subtitles/{id}/download?apikey=KEY
    POST /api/subtitles/add?apikey=KEY
         JSON body: {"path": "/media/.../Movie.mkv"}  (videoPath also ok)
    POST /api/subtitles/{id}/download?apikey=KEY   (regenerate)

{id} is the base64url encoding of the video path. The language of a
subtitle is TARGET_LANG (default zh). Auth is optional: set API_KEY
and pass ?apikey=KEY or an X-Api-Key header.

Run as a separate process in the worker container (see entrypoint.sh).
"""
import base64, json, os, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import deck_subs as ds

API_PORT = int(os.environ.get("API_PORT", "8098"))
API_KEY = os.environ.get("API_KEY", "")
START = time.time()
JOBS = {}  # path str -> {"status": str, "started": float, "finished": float}
JOBS_LOCK = threading.Lock()


def enc_id(path):
    return base64.urlsafe_b64encode(str(path).encode()).decode().rstrip("=")


def dec_id(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)).decode()


def _run_job(path, original_language=None):
    with JOBS_LOCK:
        JOBS[str(path)] = {"status": "processing", "started": time.time()}
    try:
        result = ds.process(Path(path), original_language=original_language)
    except Exception as e:
        result = f"error: {e}"
    with JOBS_LOCK:
        JOBS[str(path)].update({"status": result, "finished": time.time()})


def _map_arr_path(p):
    for pair in ds.ARR_PATH_MAP.split(","):
        if ":" in pair:
            src, dst = pair.split(":", 1)
            if p == src or p.startswith(src + "/"):
                return str(Path(dst) / p[len(src):].lstrip("/"))
    return p


def _wanted(limit=200):
    out = []
    if not ds.disk_present():
        return out
    for d in ds.media_dirs():
        root = ds.MEDIA / d
        if not root.is_dir():
            continue
        for dirpath, _, files in os.walk(root):
            for f in sorted(files):
                p = Path(dirpath) / f
                if p.suffix.lower() not in ds.VIDEO_EXT:
                    continue
                if ds.sidecar(p, ds.OUT_SUFFIX).exists():
                    continue
                if ds.sidecar(p, f".{ds.TARGET_LANG}_hardcoded").exists():
                    continue
                if ds.sidecar(p, f".{ds.TARGET_LANG}_softsubs").exists():
                    continue
                if ds.sidecar(p, f".{ds.TARGET_LANG}_native").exists():
                    continue
                if ds.is_fresh_fail(p):
                    continue
                out.append({"id": enc_id(p), "path": str(p),
                            "videoPath": str(p),
                            "language": ds.TARGET_LANG,
                            "mediaType": "movie"})
                if len(out) >= limit:
                    return out
    return out


def _all(limit=500):
    out = []
    if not ds.disk_present():
        return out
    for d in ds.media_dirs():
        root = ds.MEDIA / d
        if not root.is_dir():
            continue
        for dirpath, _, files in os.walk(root):
            for f in sorted(files):
                if f.endswith(ds.OUT_SUFFIX):
                    p = Path(dirpath) / f
                    video = p.with_name(p.name[: -len(ds.OUT_SUFFIX)] + ".mkv")
                    out.append({"id": enc_id(video), "path": str(p),
                                "videoPath": str(video),
                                "language": ds.TARGET_LANG,
                                "mediaType": "movie",
                                "modified": p.stat().st_mtime if p.exists() else 0})
                    if len(out) >= limit:
                        return out
    return out


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, obj, ctype="application/json"):
        body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _auth(self, qs):
        if not API_KEY:
            return True
        if qs.get("apikey", [None])[0] == API_KEY:
            return True
        return self.headers.get("X-Api-Key") == API_KEY

    def _dispatch(self, method):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        parts = [unquote(p) for p in u.path.split("/") if p]
        if parts[:2] not in (["api", "subtitles"], ["api", "system"], ["api", "webhook"]):
            return self._send(404, {"error": "not found"})
        if not self._auth(qs):
            return self._send(401, {"error": "unauthorized"})
        if parts == ["api", "system", "status"] and method == "GET":
            return self._send(200, {
                "version": "1.0", "status": "ok",
                "uptime": int(time.time() - START),
                "mediaRoot": str(ds.MEDIA), "targetLang": ds.TARGET_LANG,
                "sttEngine": ds.STT_ENGINE})
        if parts == ["api", "subtitles", "wanted"] and method == "GET":
            return self._send(200, _wanted(int(qs.get("limit", ["200"])[0])))
        if parts == ["api", "subtitles", "all"] and method == "GET":
            return self._send(200, _all(int(qs.get("limit", ["500"])[0])))
        if parts == ["api", "webhook"] and method == "POST":
            try:
                n = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(n) or b"{}")
            except Exception:
                return self._send(400, {"error": "bad JSON body"})
            file_obj = data.get("movieFile") or data.get("episodeFile") or {}
            raw = file_obj.get("path") or file_obj.get("relativePath")
            if not raw:
                return self._send(200, {"status": "ignored", "event": data.get("eventType")})
            path = _map_arr_path(raw)
            lang = ((data.get("movie") or data.get("series") or {}).get("originalLanguage"))
            if not Path(path).is_file():
                return self._send(404, {"error": f"video not found: {path}"})
            threading.Thread(target=_run_job, args=(path, lang), daemon=True).start()
            return self._send(202, {"id": enc_id(path), "status": "processing",
                                    "event": data.get("eventType")})
        if parts == ["api", "subtitles", "add"] and method == "POST":
            try:
                n = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(n) or b"{}")
            except Exception:
                return self._send(400, {"error": "bad JSON body"})
            path = data.get("path") or data.get("videoPath")
            if not path or not Path(path).is_file():
                return self._send(404, {"error": f"video not found: {path}"})
            with JOBS_LOCK:
                job = JOBS.get(str(path))
            if job and job["status"] == "processing":
                return self._send(202, {"id": enc_id(path), "status": "processing"})
            threading.Thread(target=_run_job,
                             args=(path, data.get("originalLanguage")), daemon=True).start()
            return self._send(202, {"id": enc_id(path), "status": "processing"})
        if len(parts) == 4 and parts[:2] == ["api", "subtitles"] and parts[3] == "download":
            try:
                path = Path(dec_id(parts[2]))
            except Exception:
                return self._send(400, {"error": "bad id"})
            out = ds.sidecar(path, ds.OUT_SUFFIX)
            if method == "GET":
                if not out.exists():
                    return self._send(404, {"error": "subtitle not generated yet"})
                return self._send(200, out.read_bytes(), "text/plain; charset=utf-8")
            if method == "POST":  # Bazarr-style: regenerate
                threading.Thread(target=_run_job, args=(str(path),), daemon=True).start()
                return self._send(202, {"id": enc_id(path), "status": "processing"})
        if len(parts) == 3 and parts[:2] == ["api", "subtitles"] and method == "GET":
            try:
                path = Path(dec_id(parts[2]))
            except Exception:
                return self._send(400, {"error": "bad id"})
            out = ds.sidecar(path, ds.OUT_SUFFIX)
            with JOBS_LOCK:
                job = dict(JOBS.get(str(path), {}))
            return self._send(200, {
                "id": enc_id(path), "path": str(path), "videoPath": str(path),
                "language": ds.TARGET_LANG, "exists": out.exists(),
                "status": job.get("status", "done" if out.exists() else "wanted"),
                **({} if out.exists() else {}),
                "modified": out.stat().st_mtime if out.exists() else 0})
        return self._send(404, {"error": "not found"})

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")


def main():
    print(f"[subdeck-api] listening on :{API_PORT} (auth={'on' if API_KEY else 'off'})", flush=True)
    ThreadingHTTPServer(("0.0.0.0", API_PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()