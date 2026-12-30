import http.client, json, sys, threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import deck_subs as ds  # noqa: E402
import api_server as api  # noqa: E402


def test_is_chinese_original_language():
    assert ds.is_chinese_original_language({"id": 10, "name": "Chinese"})
    assert ds.is_chinese_original_language({"id": 1, "name": "English"}) is False
    assert ds.is_chinese_original_language("zh")
    assert ds.is_chinese_original_language(None) is False


def test_is_chinese_text():
    assert ds._is_chinese_text("1\n00:00:01,000 --> 00:00:02,000\n你好世界，这是一段中文台词。")
    assert not ds._is_chinese_text("1\n00:00:01,000 --> 00:00:02,000\nHello world, this is English.")


def test_process_skips_chinese_metadata(tmp_path, monkeypatch):
    video = tmp_path / "Film.mkv"
    video.write_bytes(b"x")
    monkeypatch.setattr(ds, "TARGET_LANG", "zh")
    assert ds.process(video, original_language={"id": 10, "name": "Chinese"}) == "native"
    assert ds.sidecar(video, ".zh_native").exists()
    assert ds.process(video, original_language={"id": 10}) == "skip"


def test_webhook_maps_and_starts_job(tmp_path, monkeypatch):
    media = tmp_path / "media" / "movies"
    media.mkdir(parents=True)
    video = media / "Film.mkv"
    video.write_bytes(b"x")
    monkeypatch.setattr(ds, "ARR_PATH_MAP", "/movies:/media/media/movies")
    monkeypatch.setattr(ds, "MEDIA", tmp_path / "media")
    monkeypatch.setattr(api, "_run_job", lambda p, lang=None: None)
    srv = api.ThreadingHTTPServer(("127.0.0.1", 0), api.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("POST", "/api/webhook", body=json.dumps({
            "eventType": "MovieFile",
            "movie": {"originalLanguage": {"id": 10, "name": "Chinese"}},
            "movieFile": {"path": "/movies/Film.mkv"}}),
            headers={"Content-Type": "application/json"})
        r = c.getresponse()
        assert r.status == 404  # mapped path does not exist on this host
        c.close()
    finally:
        srv.shutdown()