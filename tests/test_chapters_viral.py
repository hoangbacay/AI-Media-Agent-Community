import json

import pytest

from ai_media_agent.chapters import parse_list, segment, validate
from ai_media_agent.core import AmaError
from ai_media_agent.edit import TimeMap
from ai_media_agent.hook import evaluate
from ai_media_agent.transcript import parse_transcript
from ai_media_agent.viral import load_records, rank_outliers


def talk(*topics, step=5, gap=0.0):
    """topics: (end_time, [sentences]) spoken in rotation."""
    rows, t = [], 0
    for end, lines in topics:
        i = 0
        while t < end:
            rows.append({"start": t, "end": t + step - gap, "text": lines[i % len(lines)]})
            t, i = t + step, i + 1
    return parse_transcript(json.dumps(rows), "json")


EN = talk((60, ["choose seeds from a dry packet", "old seeds sprout slowly", "seeds need a date on the packet"]),
          (130, ["water the bed at dawn", "a watering can wets the bed evenly", "too much water drowns the bed"]),
          (200, ["harvest the beans by hand", "ripe beans snap when you harvest", "store the harvest of beans in jars"]))
VI = talk((50, ["chọn gạo nếp hạt tròn", "gạo nếp mới thơm hơn", "gạo cũ thì bánh khô"]),
          (110, ["ngâm đậu xanh qua đêm", "đậu ngâm đủ thì bở", "đãi vỏ đậu thật sạch"]),
          (180, ["gói lá dong hai lớp", "lá rách thì bỏ", "buộc lạt quanh lá"]))


def codes(r):
    return {i["code"] for i in r["issues"]}


def test_chp01_valid_list():
    assert validate([(0, "A"), (12, "B"), (30, "C")], 45) == {"ready": True, "issues": [], "lengths": [12, 18, 15]}


@pytest.mark.parametrize("entries,code", [
    ([(0, "A"), (12, "B"), (37, "C")], "too_short"), ([(3, "A"), (15, "B"), (30, "C")], "wrong_start"),
    ([(0, "A"), (20, "B")], "too_few"), ([(0, "A"), (30, "B"), (20, "C")], "not_ascending"),
    ([(0, "A"), (12, "B"), (60, "C")], "after_end"), ([(0, "A"), (12, ""), (30, "C")], "missing_title")])
def test_chp02_chp03_violations(entries, code):
    r = validate(entries, 45)
    assert not r["ready"] and code in codes(r)


def test_displayed_times_obey_rules():
    assert "too_short" in codes(validate([(0, "A"), (9.9, "B"), (20.2, "C")], 60)), "9.9 is displayed as 0:09"


def test_chp03_parses_user_list():
    assert parse_list("0:00 Mở đầu\n1:05 - Ngâm đậu\n1:02:03 Gói lá") == [(0, "Mở đầu"), (65, "Ngâm đậu"), (3723, "Gói lá")]
    with pytest.raises(AmaError):
        parse_list("no times here")


@pytest.mark.parametrize("t,duration,marks", [(EN, 200, (60, 130)), (VI, 180, (50, 110))])
def test_chp04_topic_changes(t, duration, marks):
    r = segment(t, duration=duration)
    starts = [c["start"] for c in r["chapters"]]
    assert starts[0] == 0 and r["ready"]
    assert all(min(abs(s - m) for s in starts) <= 10 for m in marks) and len(starts) == 3


def test_chp05_pause_inside_topic_is_not_a_chapter():
    rows = [{"start": s.start + (30 if s.start >= 30 else 0), "end": s.end + (30 if s.start >= 30 else 0), "text": s.text}
            for s in EN.segments]
    starts = [c["start"] for c in segment(parse_transcript(json.dumps(rows), "json"), duration=230)["chapters"]]
    assert starts == [0, 90, 160]


def test_chp06_no_evidence_returns_no_boundaries():
    r = segment(talk((600, ["we are cooking rice today"])), duration=600)
    assert not r["ready"] and len(r["chapters"]) == 1 and "topic" in r["warnings"][-1]


def test_chp07_count_is_a_maximum():
    assert len(segment(EN, count=2, duration=200)["chapters"]) <= 2
    assert len(segment(EN, count=12, duration=200)["chapters"]) == 3


def test_chp09_chp10_drafts_are_marked_whole_words_and_stable():
    a, b = segment(VI, duration=180), segment(VI, duration=180)
    assert a == b and all(c["title_status"] == "draft" for c in a["chapters"])
    said = " ".join(s.text for s in VI.segments).split()
    assert all(w in said for c in a["chapters"] for w in c["title"].lower().split())


def test_chp11_estimated_ending_is_labelled():
    r = segment(EN)
    assert r["duration_from"] == "last_caption"


def test_chp12_hours_and_chp13_short():
    t = talk((3700, ["choose seeds", "old seeds"]), (7300, ["water the bed", "wet bed"]), (9000, ["harvest beans", "ripe beans"]), step=20)
    assert "1:01:40" in segment(t, duration=9000)["text"]
    with pytest.raises(AmaError) as e:
        segment(talk((20, ["short clip"])), duration=20)
    assert "30" in e.value.message


def test_chp14_uses_edited_timeline():
    r = segment(EN, duration=200, time_map=TimeMap([(20, 30)], 200))
    assert [c["start"] for c in r["chapters"]] == [0, 50, 120]


# --- viral -------------------------------------------------------------------------------------------------

def vids(channel, views, fmt="long", **kw):
    return [{"channel": channel, "title": f"{channel} {fmt} {i}", "views": v, "url": f"https://x/{channel}{fmt}{i}", "format": fmt, **kw}
            for i, v in enumerate(views)]


def run(write, rows, **kw):
    return rank_outliers(load_records(write("v.json", rows)), **kw)


def test_vir01_channel_relative(write):
    r = run(write, vids("A", [100, 110, 90, 100, 400]) + vids("B", [90000, 100000, 110000, 100000, 120000]), min_multiple=1.1)
    assert [(o["channel"], o["multiple"]) for o in r["outliers"]][:2] == [("A", 4.0), ("B", 1.2)]


def test_vir02_formats_have_own_baseline(write):
    r = run(write, vids("C", [50000, 52000, 48000, 51000], "short") + vids("C", [4000, 4200, 3900, 12000]), min_multiple=2, min_sample=4)
    assert [(o["format"], o["multiple"]) for o in r["outliers"]] == [("long", 2.93)]


def test_vir03_recent_and_unknown_age(write):
    rows = vids("A", [100, 110, 90, 100, 105, 400], observed="2026-12-01", published="2026-06-01")
    rows[-1]["published"] = "2026-11-30"
    r = run(write, rows)
    assert r["outliers"] == [] and r["too_recent"][0]["age_days"] == 1
    assert run(write, vids("A", [100, 110, 90, 100, 400]))["outliers"][0]["age"] == "not adjusted"


def test_vir04_small_groups_listed(write):
    r = run(write, vids("A", [10, 100]))
    assert r["outliers"] == [] and r["excluded_groups"][0]["count"] == 2


def test_vir05_missing_views_are_not_zero(write):
    r = run(write, vids("A", [1000, 1000, None, None]), min_sample=2)
    assert r["outliers"] == [] and r["skipped"]["missing_views"] == 2


def test_vir06_duplicates(write):
    rows = vids("A", [100, 110, 90, 100, 400])
    assert run(write, rows + [rows[-1]])["outliers"] == run(write, rows)["outliers"]


def test_vir07_missing_channel_not_merged(write):
    rows = vids("A", [100, 110, 90, 100, 400])
    for r in rows:
        r["channel"] = ""
    r = run(write, rows)
    assert r["outliers"] == [] and r["skipped"]["missing_channel"] == 5


def test_vir08_number_formats(write):
    a = run(write, vids("A", ["316,000", 316000, "316000", "316,000", "948,000"]))
    assert a["outliers"][0]["multiple"] == 3.0
    amb = run(write, vids("A", ["316.000", 316000, 316000, 316000, 316000, 948000]))
    assert amb["skipped"]["unreadable_views"] == 1


def test_vir09_unrounded_threshold(write):
    assert run(write, vids("A", [1000, 1000, 1000, 1000, 1496]), min_multiple=1.5)["outliers"] == []


def test_vir10_zero_baseline(write):
    r = run(write, vids("A", [0, 0, 0, 0, 50]))
    assert r["outliers"] == [] and "zero" in r["excluded_groups"][0]["reason"]


def test_vir11_vir12_evidence_and_shared_labels(write):
    rows = vids("A", [100, 110, 90, 100, 400])
    rows[-1]["title"] = "Tôi mất ba triệu tiền cọc vì một tấm ảnh"
    o = run(write, rows)["outliers"][0]
    assert {"baseline", "sample", "multiple_range", "confidence", "url", "observed"} <= o.keys()
    assert o["patterns"] == [p["id"] for p in evaluate(rows[-1]["title"])["patterns"]]


def test_vir13_vir19_trait_needs_comparison(write):
    r = run(write, vids("A", [100, 110, 90, 100, 400]))
    assert r["shared_trait"]["status"] == "none_evident" and "comparison" in r["shared_trait"]


def test_vir15_unknown_shape(write):
    for bad in ({"foo": 1}, [{"name": "x"}], []):
        with pytest.raises(AmaError):
            load_records(write("b.json", bad))


def test_csv_input_with_aliases(write):
    p = write("v.csv", "channel,title,view_count,webpage_url\nLan,Cách kho cá,\"1,200\",https://x/1\n")
    assert load_records(p)[0]["views"] == 1200


def test_vir18_empty_titles_do_not_fail(write):
    rows = vids("A", [100, 110, 90, 100, 400])
    rows[-1]["title"] = None
    assert run(write, rows)["outliers"][0]["patterns"] == []
