import json
import unicodedata

import pytest

from ai_media_agent.cli import main
from ai_media_agent.core import AmaError, parse_json, parse_number
from ai_media_agent.retention import analyse, load_curve


@pytest.mark.parametrize("heading", ["retention (%)", "retention percent", "Tỷ lệ giữ chân (%)", "retention"])
def test_ret16_low_explicit_percent_is_not_a_ratio(write, heading):
    raw = f"\n\nGiây;{heading}\n0;1,5%\n10;0,9%\n"
    assert load_curve(write("tệp.csv", unicodedata.normalize("NFD", raw))).points == [(0, 1.5), (10, .9)]


def test_ret01_low_percent_heading_without_suffix(write):
    assert load_curve(write("p.csv", "seconds,retention (%)\n0,2\n5,1")).points[-1] == (5, 1)


@pytest.mark.parametrize("value", ["00:60", "1:68:00", "3%%", "9" * 400, '"unfinished'])
def test_ret18_invalid_rows(write, value):
    with pytest.raises(AmaError, match="row"):
        load_curve(write("x.csv", f"seconds,retention\n{value},10\n10,9"))


def test_ret03_no_extrapolation_across_missing_samples(write):
    data = analyse(load_curve(write("partial.csv", "seconds,retention\n0,100\n2,99\n4,97\n6,92\n8,89"), duration=120))
    assert data["opening"]["status"] == data["middle"]["status"] == "not_evaluated"
    assert data["priority"]["kind"] == "incomplete"


@pytest.mark.parametrize("raw", ["NaN", "1e999", "-Infinity", pytest.param("9" * 5000, id="oversized"), r'{"x":"\ud800"}'])
def test_shr17_invalid_json_numbers_and_surrogates(raw):
    with pytest.raises(AmaError):
        parse_json(raw)


def test_shr17_scaled_overflow():
    with pytest.raises(AmaError):
        parse_number("9" * 305 + "tỷ")


def test_ret10_plain_keeps_warnings(write, capsys):
    p = write("x.csv", "seconds,retention\n0,90\n10,85\n20,78\n30,74\n40,70")
    assert main(["retention", str(p), "--plain"]) == 0
    assert "No transcript" in capsys.readouterr().out


def test_edt05_summary_omits_decisions_but_keeps_totals(write, capsys):
    p = write("x.json", [{"start":0,"end":2,"text":"One line"}, {"start":5,"end":8,"text":"Another line"}])
    assert main(["edit", str(p), "--summary"]) == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert "cuts" not in data and data["cut_count"] == 1 and data["totals"]["removed"] > 0


def test_vir03_large_channel_order_statistics():
    from ai_media_agent.viral import _median_range
    lo, hi = _median_range(list(range(2000)))
    assert (lo, hi) == (962, 1037)


def test_shr15_malformed_word_data_does_not_suppress_speech(write):
    from ai_media_agent.transcript import load_transcript
    t = load_transcript(write("x.json", [{"start":0, "end":5, "text":"kept", "words":42}]))
    assert t.segments[0].text == "kept" and t.warnings


def test_chapters_reject_nonfinite_duration(write):
    from ai_media_agent.chapters import segment
    from ai_media_agent.transcript import load_transcript
    t = load_transcript(write("x.json", [{"start":0, "end":50, "text":"kept"}]))
    with pytest.raises(AmaError):
        segment(t, duration=float("nan"))


def test_edt05_partial_word_times_never_turn_speech_into_silence(write):
    from ai_media_agent.edit import analyse
    from ai_media_agent.transcript import load_transcript
    row = {"start": 0, "end": 8, "text": "stay here until tomorrow",
           "words": [{"start": 0, "end": 1, "word": "stay"}, {"start": 7, "end": 8, "word": "tomorrow"}]}
    assert not analyse(load_transcript(write("x.json", [row])))["cuts"]


def test_ret01_percent_positions_are_explicit(write):
    assert load_curve(write("p.csv", "position,retention\n0%,90\n50%,42")).unit == "percent"


def test_ret04_missing_first_tenth_is_not_healthy(write):
    data = analyse(load_curve(write("x.csv", "position %,retention\n30,70\n40,68\n50,67\n60,66\n70,65")))
    assert "first_tenth_loss" not in data["opening"]


def test_shr17_invalid_stdin(monkeypatch, capsys):
    import io
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(bytes([255]))))
    assert main(["script", "-"]) == 1
    assert json.loads(capsys.readouterr().out)["errors"][0]["code"] == "encoding"


def test_ret03_long_video_starting_after_opening(write):
    f = write("late.csv", "seconds,retention\n60,90\n120,89\n240,88\n600,87\n3600,86")
    data = analyse(load_curve(f, duration=3600))
    assert data["opening"]["status"] == "not_evaluated"
    assert data["priority"]["kind"] == "incomplete"


def test_ret01_explicit_percent_in_ratio_column(write):
    raw = "seconds,audienceWatchRatio\n0,1\n10,0.9\n20,80%\n30,0.7\n40,0.6"
    curve = load_curve(write("units.csv", raw))
    assert [v for _, v in curve.points] == [100, 90, 80, 70, 60]
    assert not analyse(curve)["rises"]


def test_ret01_mixed_unlabelled_values_are_ambiguous(write):
    raw = "seconds,retention\n0,1\n10,0.9\n20,80%\n30,0.7\n40,0.6"
    with pytest.raises(AmaError, match="unit"):
        load_curve(write("unknown.csv", raw))
