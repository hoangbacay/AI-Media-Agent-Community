import json

import pytest

from ai_media_agent.core import AmaError
from ai_media_agent.retention import analyse, load_curve
from ai_media_agent.transcript import parse_transcript


def csv(write, rows, head="seconds,retention", name="r.csv"):
    return write(name, head + "\n" + "\n".join(",".join(map(str, r)) for r in rows))


def base(t, d=300):
    """100 -> 70 in 30 s, gentle decline, 20-point fall between 100 and 120 s."""
    if t <= 30:
        return 100 - t
    v = 70 - (t - 30) * 0.05
    return v - 20 * min(1, max(0, (t - 100) / 20))


def test_ret03_interpolates_thirty_seconds(write):
    r = analyse(load_curve(csv(write, [(0, 100), (20, 80), (40, 60), (60, 58), (80, 56), (100, 54)])))
    assert r["opening"]["value_at"] == 70 and r["opening"]["loss"] == 30


def test_ret01_units_are_equivalent(write):
    ts = [i * 3 for i in range(101)]
    clock = lambda t: f"{t // 60}:{t % 60:02d}"
    files = [(csv(write, [(t, base(t)) for t in ts], name="s.csv"), None),
             (csv(write, [(clock(t), base(t)) for t in ts], "time,retention", "c.csv"), 300),
             (csv(write, [(t / 3, base(t)) for t in ts], "video position (%),retention", "p.csv"), 300),
             (csv(write, [(t / 300, base(t) / 100) for t in ts], "elapsedVideoTimeRatio,audienceWatchRatio", "x.csv"), 300)]
    out = [analyse(load_curve(f, duration=d)) for f, d in files]
    for r in out[1:]:
        assert r["opening"]["loss"] == pytest.approx(out[0]["opening"]["loss"], abs=0.11)
        assert [round(d["drop"]) for d in r["drops"]] == [round(d["drop"]) for d in out[0]["drops"]]
        assert r["priority"]["kind"] == out[0]["priority"]["kind"]


def test_ret02_short_video_in_seconds(write):
    rows = [(0, 100), (5, 92), (10, 85), (15, 77), (20, 70), (25, 62), (30, 55), (35, 52), (40, 50), (45, 48), (50, 46), (55, 45)]
    r = analyse(load_curve(csv(write, rows)))
    assert r["unit"] == "seconds" and r["duration"] == 55 and r["opening"]["loss"] == 45 and r["opening"]["rule"] == "short"


def test_ambiguous_position_heading_is_refused(write):
    with pytest.raises(AmaError) as e:
        load_curve(csv(write, [(0, 100), (50, 60), (100, 40)], "position,retention"))
    assert e.value.code == "ambiguous_unit"
    assert load_curve(csv(write, [(0, 100), (50, 60), (100, 40)], "position,retention"), unit="seconds").unit == "seconds"


def test_ret04_percent_without_duration_makes_no_seconds_claim(write):
    r = analyse(load_curve(csv(write, [(i * 10, 100 - i * 5) for i in range(11)], "position %,retention")))
    assert r["opening"]["status"] == "not_evaluated" and r["axis"] == "percent" and "duration" in r["opening"]["why"]


def test_ret05_order_and_conflicting_duplicates(write):
    rows = [(t, base(t)) for t in range(0, 301, 5)]
    a = analyse(load_curve(csv(write, rows)))
    b = analyse(load_curve(csv(write, rows[::-1], name="b.csv")))
    assert a["drops"] == b["drops"] and a["opening"] == b["opening"]
    c = load_curve(csv(write, rows + [(50, 10)], name="c.csv"))
    assert any("50" in w and "conflict" in w for w in c.warnings)


@pytest.mark.parametrize("step", [1, 5, 10])
def test_ret06_ret07_one_event_at_any_density(write, step):
    r = analyse(load_curve(csv(write, [(t, base(t)) for t in range(0, 301, step)])))
    assert len(r["drops"]) == 1
    d = r["drops"][0]
    assert d["drop"] == pytest.approx(21, abs=1.2)
    assert abs(d["start"] - 100) <= step and abs(d["end"] - 120) <= step


def test_ret08_smooth_decline_has_no_sharp_drop(write):
    for step in (1, 10):
        rows = [(t, round(100 * 0.5 ** (t / 400), 3)) for t in range(0, 601, step)]
        assert analyse(load_curve(csv(write, rows)))["drops"] == []


def test_ret09_middle_rate_is_time_weighted(write):
    rows = [(0, 100), (30, 80)] + [(t, 80 - (t - 30) * 0.1) for t in (31, 32, 33, 34, 35, 100, 200, 300)]
    r = analyse(load_curve(csv(write, rows)))
    assert r["middle"]["rate"] == pytest.approx(6.0, abs=0.1) and r["middle"]["unit"] == "points per minute"


def test_ret10_transcript_covers_the_interval(write):
    t = parse_transcript(json.dumps([{"start": 90, "end": 99, "text": "Cho đất vào chậu"},
                                     {"start": 101, "end": 110, "text": "Trước khi vào bài, mình kể chuyện này đã"},
                                     {"start": 111, "end": 119, "text": "Hồi đó tôi ở quê"},
                                     {"start": 130, "end": 140, "text": "Quay lại chậu cây"}]), "json")
    r = analyse(load_curve(csv(write, [(s, base(s)) for s in range(0, 301, 5)])), transcript=t)
    assert r["drops"][0]["said"] == "Trước khi vào bài, mình kể chuyện này đã Hồi đó tôi ở quê"


def test_ret12_ret14_one_priority_separated(write):
    r = analyse(load_curve(csv(write, [(s, base(s)) for s in range(0, 301, 5)])))
    assert set(r["priority"]) == {"kind", "measurement", "hypothesis", "change", "next_skill"}
    assert isinstance(r["priority"]["change"], str)


def test_ret13_healthy_curve(write):
    rows = [(t, 100 - t * 0.4 if t <= 30 else 88 - (t - 30) * 0.05) for t in range(0, 301, 5)]
    r = analyse(load_curve(csv(write, rows)))
    assert r["priority"]["kind"] == "healthy" and r["priority"]["next_skill"] == "media-package"


def test_ret15_rises_and_values_above_hundred(write):
    rows = [(0, 120), (30, 100), (60, 95), (90, 93), (120, 110), (150, 90), (180, 88)]
    r = analyse(load_curve(csv(write, rows)))
    assert r["rises"] and "not new viewers" in r["rises"][0]["note"]


def test_ret16_semicolon_and_decimal_comma(write):
    c = load_curve(write("v.csv", "﻿Thời gian (giây);Tỷ lệ giữ chân (%)\n0;100\n10;45,2%\n20;40,5\n30;39\n40;38\n"))
    assert c.points[1] == (10, 45.2)


def test_ret17_extra_numeric_columns(write):
    c = load_curve(write("e.csv", "row,views,seconds,audience retention (%)\n1,900,0,100\n2,800,10,80\n3,700,20,70\n4,650,30,65\n5,600,40,60\n"))
    assert c.points[1] == (10, 80)


@pytest.mark.parametrize("bad", [(10, "nan"), (10, "inf"), (-1, 50), ("x", 50)])
def test_ret18_bad_rows_named(write, bad):
    with pytest.raises(AmaError) as e:
        load_curve(csv(write, [(0, 100), bad, (20, 60), (30, 50), (40, 45), (50, 44)]))
    assert "row 3" in e.value.message


def test_ret18_zero_duration_and_too_few(write):
    with pytest.raises(AmaError):
        load_curve(csv(write, [(0, 1), (0.5, 0.5), (1, 0.2)], "ratio,retention"), duration=0)
    with pytest.raises(AmaError) as e:
        analyse(load_curve(csv(write, [(0, 100), (10, 50)], name="f.csv")))
    assert e.value.code == "too_few_points"


def test_ret19_long_video_low_resolution(write):
    rows = [(0, 100), (1, 88)] + [(p, 88 - (p - 1) * 0.5) for p in range(2, 101)]
    r = analyse(load_curve(csv(write, rows, "position %,retention"), duration=3600))
    assert r["opening"]["loss"] == 10 and r["opening"]["resolution"] == "low"


def test_ret20_structured_output_and_settings(write):
    r = analyse(load_curve(csv(write, [(s, base(s)) for s in range(0, 301, 5)])))
    assert {"unit", "duration", "thresholds", "priority", "warnings"} <= r.keys()


def test_ret13_short_clip_reports_observed_loss_instead_of_extrapolating(write):
    rows = [(0, 100), (2, 95), (4, 90), (6, 86), (8, 75), (10, 63), (12, 57), (14, 54), (16.61, 47)]
    result = analyse(load_curve(csv(write, rows), duration=16.61))
    assert result["priority"]["kind"] == "steady_loss"
    assert "per minute" not in result["priority"]["measurement"]
    assert "seconds" in result["priority"]["measurement"]
    assert 0 < result["middle"]["measured_loss"] < 53


def test_ret_rise_caption_coverage_excludes_gaps_and_duplicate_time(write):
    from ai_media_agent.transcript import Segment, Transcript
    rows = [(0, 120), (30, 100), (60, 95), (90, 93), (120, 110), (150, 90), (180, 88)]
    captions = Transcript([Segment(85, 100, "Mở"), Segment(95, 105, "nắp"), Segment(150, 155, "Sau")])
    result = analyse(load_curve(csv(write, rows)), captions)
    rise = result["rises"][0]
    assert rise["said"] == "Mở nắp"
    assert rise["caption_coverage_pct"] == 50
    assert result["drops"][0]["said"] is None
    assert result["drops"][0]["caption_coverage_pct"] == 0
    assert "said" not in analyse(load_curve(csv(write, rows)))["rises"][0]


def test_ret_caption_gaps_include_edges_and_nested_cues(write):
    from ai_media_agent.transcript import Segment, Transcript
    rows = [(0, 120), (30, 100), (60, 95), (90, 93), (120, 110), (150, 90), (180, 88)]
    captions = Transcript([Segment(92, 98, "A"), Segment(93, 95, "B"), Segment(100, 115, "C")])
    result = analyse(load_curve(csv(write, rows)), captions)
    assert result["rises"][0]["caption_gaps"] == [
        {"start": 90, "end": 92}, {"start": 98, "end": 100}, {"start": 115, "end": 120}]
    assert result["drops"][0]["caption_gaps"] == [{"start": 120, "end": 150}]


def test_ret_timed_words_are_clipped_to_the_event(write):
    from ai_media_agent.transcript import Segment, Transcript, Word
    rows = [(0, 120), (30, 100), (60, 95), (90, 93), (120, 110), (150, 90), (180, 88)]
    cues = Transcript([Segment(89, 121, "Trước đây sau", (
        Word(89, 90, "Trước"), Word(91, 92, "đây"), Word(120, 121, "sau"))),
        Segment(125, 130, "Không có mốc từ")])
    result = analyse(load_curve(csv(write, rows)), cues)
    assert result["rises"][0]["timed_words"] == [{"start": 91, "end": 92, "text": "đây"}]
    assert result["rises"][0]["said"] == "Trước đây sau"
    assert "timed_words" not in result["drops"][0]
