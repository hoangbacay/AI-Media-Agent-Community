import json

import pytest

from ai_media_agent.core import AmaError
from ai_media_agent.edit import TimeMap, analyse, recount
from ai_media_agent.transcript import parse_transcript


def T(*rows):
    return parse_transcript(json.dumps([{"start": a, "end": b, "text": t} for a, b, t in rows]), "json")


def spans(r, kind=None, status=None):
    return [(c["start"], c["end"]) for c in r["cuts"]
            if (kind is None or kind in c["types"]) and (status is None or c["status"] == status)]


def test_edt03_edt11_arithmetic():
    r = analyse(T((0, 4, "first part of the story"), (7, 10, "second part of the story")), duration=10, gap=0.5, breath=0.25)
    assert spans(r) == [(4.25, 6.75)]
    assert r["totals"] == {"source": 10.0, "source_from": "supplied", "removed": 2.5, "remaining": 7.5, "percent": 25.0}


def test_edt02_threshold_is_exclusive():
    t = T((0, 1, "one thing here"), (1.5, 3, "another thing there"))
    assert spans(analyse(t, gap=0.5, breath=0.1)) == []
    assert spans(analyse(t, gap=0.4, breath=0.1)) == [(1.1, 1.4)]


def test_edt12_nested_speakers():
    t = T((0, 20, "long answer about soil and rain"), (5, 6, "really"), (20.2, 22, "thank you for coming"))
    assert spans(analyse(t, gap=0.5), "silence") == []


@pytest.mark.parametrize("text", ["Um, uh...", "Ờ… ừm…", "you know, like", "kiểu như là"])
def test_edt04_hesitation(text):
    r = analyse(T((0, 2, "we plant the seeds here"), (2, 3, text), (3, 5, "then water the whole bed")))
    assert spans(r, "filler") == [(2.0, 3.0)]


@pytest.mark.parametrize("q,a", [("Is the soil wet?", "Right."), ("Đất đã ẩm chưa?", "Ừ."), ("Đất đã ẩm chưa?", "Ừ, đúng rồi.")])
def test_answers_are_protected(q, a):
    r = analyse(T((0, 2, q), (2, 3, a), (3, 5, "then we plant")))
    assert spans(r, "filler", "propose") == []


def test_filler_words_inside_sentences_use_word_times():
    raw = [{"start": 0, "end": 4, "text": "we um plant seeds", "words": [
        {"word": "we", "start": 0, "end": 0.5}, {"word": "um", "start": 1.0, "end": 2.0},
        {"word": "plant", "start": 2.2, "end": 3.0}, {"word": "seeds", "start": 3.0, "end": 4.0}]}]
    assert spans(analyse(parse_transcript(json.dumps(raw), "json")), "filler") == [(1.0, 2.0)]


@pytest.mark.parametrize("rows,cut", [
    ([(0, 2, "Hôm nay tôi sẽ thử cái nồi"), (2, 2.5, "ờ"), (2.5, 5, "Hôm nay tôi sẽ thử cái nồi đất này")], (0.0, 2.5)),
    ([(0, 2, "Today I will test the clay"), (2, 2.5, "um"), (2.5, 5, "Today I will test the clay pot")], (0.0, 2.5))])
def test_edt05_restart_proposes_earlier_take(rows, cut):
    r = analyse(T(*rows))
    assert spans(r) == [cut] and "retake" in r["cuts"][0]["types"]


@pytest.mark.parametrize("a,b", [
    ("Step 1 is to rinse the rice", "Step 2 is to rinse the rice again"),
    ("Bước một là vo gạo thật sạch", "Bước hai là vo gạo thật sạch"),
    ("This pan is good for eggs", "This pan is good for fish"),
    ("Hôm nay mẹ tôi bán ở chợ", "Hôm nay mẹ tôi bàn ở chợ"),
    ("No more waste", "No more noise")])
def test_edt06_edt07_parallel_speech_is_kept(a, b):
    assert spans(analyse(T((0, 2, a), (2, 4, b))), "retake", "propose") == []


def test_edt08_protected_ranges_split_cuts():
    t = T((0, 4, "first part of the story"), (14, 16, "second part of the story"))
    r = analyse(t, gap=0.5, breath=0, protect=[(6, 8)])
    assert spans(r) == [(4.0, 6.0), (8.0, 14.0)]


@pytest.mark.parametrize("cue", ["Now look at the dough rise", "Các bạn nhìn bột nở nhé"])
def test_edt09_demonstration_gap_needs_review(cue):
    t = T((8, 12, cue), (40, 42, "and it doubled"))
    assert analyse(t)["cuts"][-1]["status"] == "review"
    assert recount(analyse(t))["removed"] == 0
    assert analyse(t, silences=[(12, 40)])["cuts"][-1]["status"] == "review", "quiet audio does not prove nothing is shown"


def test_long_gap_without_audio_evidence_is_review():
    r = analyse(T((0, 4, "we are done with that"), (20, 22, "next we plant")))
    assert r["cuts"][0]["status"] == "review"
    assert analyse(T((0, 4, "we are done with that"), (20, 22, "next we plant")), silences=[(4, 20)])["cuts"][0]["status"] == "propose"


def test_audio_that_is_not_silent_blocks_the_cut():
    r = analyse(T((0, 4, "we are done"), (7, 9, "next we plant")), silences=[(5, 6)], breath=0)
    assert spans(r) == [(5.0, 6.0)]


def test_edt10_edt13_sorted_merged_and_order_independent():
    rows = [(0, 2, "we plant the seeds"), (4, 5, "um"), (7, 9, "then water them")]
    a, b = analyse(T(*rows), duration=9), analyse(T(*rows[::-1]), duration=9)
    assert a["cuts"] == b["cuts"]
    s = spans(a)
    assert all(x[1] < y[0] for x, y in zip(s, s[1:])) and len(s) == 1
    assert set(a["cuts"][0]["types"]) == {"silence", "filler"} and len(a["cuts"][0]["reasons"]) == 3


def test_edt14_leading_and_trailing_silence():
    r = analyse(T((3, 5, "hello from the garden")), duration=9, breath=0.5)
    assert spans(r) == [(0.0, 2.5), (5.5, 9.0)]


def test_unknown_duration_is_labelled():
    r = analyse(T((0, 5, "hello from the garden")))
    assert r["totals"]["source_from"] == "last_caption" and any("ending" in w for w in r["warnings"])


def test_edt15_reject_updates_totals():
    r = analyse(T((0, 4, "first part of it"), (7, 10, "second part of it")), duration=10, breath=0.25)
    r["cuts"][0]["status"] = "reject"
    assert recount(r)["removed"] == 0


@pytest.mark.parametrize("kw", [{"gap": -1}, {"gap": float("nan")}, {"breath": -0.1}, {"duration": 0}, {"protect": [(5, 2)]}])
def test_edt17_invalid_settings(kw):
    with pytest.raises(AmaError):
        analyse(T((0, 1, "hello there")), **kw)


def test_duration_shorter_than_speech_is_an_error():
    with pytest.raises(AmaError):
        analyse(T((0, 10, "hello there")), duration=5)


def test_edt18_tiny_cuts_not_listed():
    assert analyse(T((0, 1, "one thing"), (1.6, 3, "other thing")), gap=0.5, breath=0.27)["cuts"] == []


def test_chp14_time_map():
    m = TimeMap([(20, 30), (50, 55)], 100)
    assert m.to_edited(60) == 45 and m.to_edited(25) == 20 and m.to_edited(10) == 10
    assert TimeMap([(20, 30)], 100).to_edited(60) == 50
    assert m.keep == [(0, 20), (30, 50), (55, 100)]


def test_cutting_everything_is_refused():
    with pytest.raises(AmaError):
        TimeMap([(0, 10)], 10)
