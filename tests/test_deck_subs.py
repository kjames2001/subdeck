import importlib.util
import os

spec = importlib.util.spec_from_file_location(
    "deck_subs", os.path.join(os.path.dirname(__file__), "..", "app", "deck_subs.py"))
ds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ds)


def test_parse_srt_splits_glued_cues():
    srt = ("1\n00:00:01,000 --> 00:00:02,000\nHello\n"
           "2\n00:00:03,000 --> 00:00:04,000\nWorld\n")
    assert ds.parse_srt(srt) == [("00:00:01,000 --> 00:00:02,000", "Hello"),
                                 ("00:00:03,000 --> 00:00:04,000", "World")]


def test_clean_srt_drops_hallucination_and_loops():
    srt = ("1\n00:00:01,000 --> 00:00:02,000\n字幕制作：某组\n\n"
           "2\n00:00:03,000 --> 00:00:04,000\nLoop\n\n"
           "3\n00:00:05,000 --> 00:00:06,000\nLoop\n\n"
           "4\n00:00:07,000 --> 00:00:08,000\nLoop\n\n"
           "5\n00:00:09,000 --> 00:00:10,000\nLoop\n\n"
           "6\n00:00:11,000 --> 00:00:12,000\nReal line\n\n")
    out = ds.clean_srt(srt)
    assert "字幕制作" not in out
    assert out.count("\nLoop\n") == 3  # LOOP_MAX
    assert "Real line" in out
    assert out.startswith("1\n00:00:03,000")


def test_sidecar_keeps_dots():
    from pathlib import Path
    assert str(ds.sidecar(Path("/m/Movie.2026.1080p.mkv"), ".zh.srt")) == \
        "/m/Movie.2026.1080p.zh.srt"