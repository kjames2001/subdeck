import http.client, json, os, sys, threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import deck_subs as ds  # noqa: E402
import api_server as api  # noqa: E402


def _run(tmp_path, monkeypatch, api_key=""):
    media = tmp_path / "media" / "movies"
    media.mkdir(parents=True)
    (media / "Film.mkv").write_bytes(b"x")
    (media / "Done.mkv").write_bytes(b"x")
    (media / "Done.zh.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nhello\n")
    monkeypatch.setattr(ds, "MEDIA", media.parent)
    monkeypatch.setattr(ds, "disk_present", lambda: True)
    monkeypatch.setattr(ds, "is_fresh_fail", lambda p: False)
    monkeypatch.setattr(api, "API_KEY", api_key)
    srv = api.ThreadingHTTPServer(("127.0.0.1", 0), api.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def _get(port, path, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("GET", path, headers=headers or {})
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, body


def test_status_and_wanted(tmp_path, monkeypatch):
    srv, port = _run(tmp_path, monkeypatch)
    try:
        assert _get(port, "/api/system/status")[0] == 200
        status, body = _get(port, "/api/subtitles/wanted")
        assert status == 200
        wanted = json.loads(body)
        assert [w["path"] for w in wanted] == [str(tmp_path / "media" / "movies" / "Film.mkv")]
        assert wanted[0]["language"] == "zh"
        status, body = _get(port, "/api/subtitles/all")
        assert status == 200
        assert [a["videoPath"] for a in json.loads(body)] == [
            str(tmp_path / "media" / "movies" / "Done.mkv")]
    finally:
        srv.shutdown()


def test_auth_and_download(tmp_path, monkeypatch):
    srv, port = _run(tmp_path, monkeypatch, api_key="sekret")
    try:
        assert _get(port, "/api/system/status")[0] == 401
        assert _get(port, "/api/system/status?apikey=sekret")[0] == 200
        done_id = api.enc_id(tmp_path / "media" / "movies" / "Done.mkv")
        status, body = _get(port, f"/api/subtitles/{done_id}/download?apikey=sekret")
        assert status == 200 and b"hello" in body
        status, body = _get(port, f"/api/subtitles/{done_id}?apikey=sekret")
        assert json.loads(body)["exists"] is True
    finally:
        srv.shutdown()


def test_add_unknown_file(tmp_path, monkeypatch):
    srv, port = _run(tmp_path, monkeypatch)
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("POST", "/api/subtitles/add",
                  body=json.dumps({"path": "/nope/x.mkv"}),
                  headers={"Content-Type": "application/json"})
        r = c.getresponse()
        assert r.status == 404
        c.close()
    finally:
        srv.shutdown()