import importlib.util
import os

spec = importlib.util.spec_from_file_location(
    "file_to_srt", os.path.join(os.path.dirname(__file__), "..", "app", "file_to_srt.py"))
fts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fts)


def test_format_ts():
    assert fts.format_ts(0) == "00:00:00,000"
    assert fts.format_ts(1.5) == "00:00:01,500"
    assert fts.format_ts(3723.456) == "01:02:03,456"
    assert fts.format_ts(-2) == "00:00:00,000"


def test_build_srt_keeps_timestamps_and_drops_empty():
    srt, kept = fts.build_srt([(0.0, 1.5, "Hello"), (1.5, 3.0, "  "), (3.0, 4.25, "World")])
    assert kept == 2
    assert "1\n00:00:00,000 --> 00:00:01,500\nHello" in srt
    assert "2\n00:00:03,000 --> 00:00:04,250\nWorld" in srt


def test_build_srt_dedupes_and_fixes_overlaps():
    srt, kept = fts.build_srt([(0.0, 2.0, "Same"), (1.0, 3.0, "Same"), (1.0, 3.0, "Next")])
    assert kept == 2
    assert "00:00:00,000 --> 00:00:01,000\nSame" in srt


def test_collapse_repeats():
    assert fts.collapse_repeats("thank you thank you thank you")[0] == "thank you"
    assert fts.collapse_repeats("Hello world. Hello world.")[0] == "Hello world."
    assert fts.collapse_repeats("no no")[0] == "no no"
    assert fts.collapse_repeats("Keep this. And this.")[0] == "Keep this. And this."


class _W:
    def __init__(self, start, end, word):
        self.start, self.end, self.word = start, end, word


def test_rechunk_words_splits_on_sentence_end():
    words = [_W(0.0, 0.14, " Good"), _W(0.14, 0.38, " evening."),
             _W(1.0, 1.22, " This"), _W(1.22, 1.36, " is"),
             _W(3.30, 3.44, " a"), _W(3.44, 3.66, " real-time")]
    out = fts.rechunk_words([(0.0, 5.86, "Good evening. This is...", words)])
    assert out[0] == (0.0, 0.38, "Good evening.")
    assert out[1] == (1.0, 1.36, "This is")  # 1.9 s pause splits the cue
    assert out[2] == (3.30, 3.66, "a real-time")
    assert fts.rechunk_words([(0.0, 1.0, "plain", [])]) == [(0.0, 1.0, "plain")]


def test_join_words_cjk_no_spaces():
    words = [_W(0.0, 0.4, "这"), _W(0.4, 0.8, "并"), _W(0.8, 1.2, "不是"),
             _W(1.2, 1.6, "告别。")]
    assert fts._join_words(words) == "这并不是告别。"


def test_pack_for_language(tmp_path):
    models = tmp_path / "models"
    models.mkdir()
    (models / "langs.json").write_text(
        '{"en-ru-uk": ["en", "ru", "uk"], "zh": ["zh"], "fr-de": ["fr", "de"]}',
        encoding="utf-8")
    assert fts.pack_for_language(str(tmp_path), "en") == "en-ru-uk"
    assert fts.pack_for_language(str(tmp_path), "zh") == "zh"
    assert fts.pack_for_language(str(tmp_path), "fr") == "fr-de"
    assert fts.pack_for_language(str(tmp_path), "ja") is None