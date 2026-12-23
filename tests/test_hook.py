import unicodedata

import pytest

from ai_media_agent.core import AmaError, knowledge
from ai_media_agent.hook import clean_candidates, evaluate, rank
from ai_media_agent.patterns import classify, primary

LIB = knowledge("patterns")["patterns"]
GOOD = "The landlord kept my deposit because of one photo I never took."
STUFFED = "Your 12 ladders fail 5 Mondays, but how and why before you stop?"
EN = "I repaired this leaking tap with a part that cost less than a coffee."
VI = "Tôi sửa vòi nước rò này bằng một món còn rẻ hơn ly cà phê."


def test_library_covers_required_functions_with_unique_ids():
    fams = {p["family"] for p in LIB}
    assert fams == {"evidence", "curiosity", "challenge", "risk", "contrast", "proof", "personal", "scope",
                    "audience", "timeliness"}
    assert len(LIB) >= 21 and len({p["id"] for p in LIB}) == len(LIB)
    for p in LIB:
        assert all(p[k] for k in ("purpose", "use_when", "avoid_when", "needs", "write"))
        assert {"en", "vi"} <= p["write"].keys() and {"en", "vi"} <= p["examples"].keys()


@pytest.mark.parametrize("p", LIB, ids=lambda p: p["id"])
def test_scr18_examples_recognised_and_near_misses_not(p):
    for lang in ("en", "vi"):
        assert p["examples"][lang] and p["near_misses"][lang]
        for s in p["examples"][lang]:
            assert p["id"] in [m["id"] for m in classify(s)], s
        for s in p["near_misses"][lang]:
            assert p["id"] not in [m["id"] for m in classify(s)], s


def test_vietnamese_cause_is_not_an_english_question():
    assert "open-question" not in [m["id"] for m in classify("Do trời mưa nên chợ đóng cửa sớm.")]


def test_primary_has_stable_order_and_may_be_none():
    assert primary("Bread on a shelf") is None
    s = "If you bake, watch this: 3 mistakes in 10 minutes"
    assert classify(s) == classify(s) and len(classify(s)) >= 3


def test_scr02_dimensions_weakest_and_fix():
    r = evaluate(GOOD)
    assert set(r["dimensions"]) == {"clarity", "concreteness", "relevance", "stakes", "curiosity", "length"}
    assert r["weakest"] in r["dimensions"] and r["fix"]
    assert all(0 <= d["level"] <= 3 and d["why"] for d in r["dimensions"].values())


def test_scr11_stuffed_line_does_not_outrank_meaningful_line():
    out = rank([STUFFED, GOOD])
    assert out[0]["text"] == GOOD
    assert evaluate(STUFFED)["band"] == "rework"


@pytest.mark.parametrize("s", [GOOD, "Tôi mất ba triệu tiền cọc chỉ vì một tấm ảnh tôi không chụp."])
def test_scr12_first_person_reaches_top_band(s):
    assert evaluate(s)["band"] == "ready"


def test_scr13_fifteen_seconds_is_not_penalised():
    s = " ".join(["the old bakery on our street lost its oven"] * 5).split()[:37]
    r = evaluate(" ".join(s), rate=150)
    assert r["seconds"] == 14.8 and r["dimensions"]["length"]["level"] == 3
    assert evaluate(" ".join(s + ["more"] * 20), rate=150)["dimensions"]["length"]["level"] == 0


def test_scr14_languages_are_comparable():
    a, b = evaluate(EN), evaluate(VI)
    assert a["band"] == b["band"]
    assert all(abs(a["dimensions"][k]["level"] - b["dimensions"][k]["level"]) <= 1 for k in a["dimensions"])


@pytest.mark.parametrize("variant", ["1. " + GOOD, GOOD.rstrip("."), "- " + GOOD])
def test_scr15_format_does_not_change_result(variant):
    a, b = evaluate(GOOD), evaluate(clean_candidates(variant)[0])
    assert a["dimensions"] == b["dimensions"] and a["band"] == b["band"]


def test_scr15_apostrophes_and_unicode_forms():
    assert evaluate("Don't drain the pasta yet")["dimensions"] == evaluate("Don’t drain the pasta yet")["dimensions"]
    assert evaluate(VI)["dimensions"] == evaluate(unicodedata.normalize("NFD", VI))["dimensions"]


def test_scr16_empty_rejected_and_order_stable():
    for bad in ("", "  ", "...", "1. "):
        with pytest.raises(AmaError):
            evaluate(bad)
    assert [r["text"] for r in rank(["Tea is warm", "Tea is cold"])] == ["Tea is warm", "Tea is cold"]
    with pytest.raises(AmaError):
        clean_candidates("\n\n")


def test_scr17_labelled_heuristic():
    assert "not a prediction" in evaluate(GOOD)["note"]


def test_scr10_title_mismatch():
    assert evaluate(GOOD, title="The photo that saved my deposit")["title_match"]["status"] == "ok"
    assert evaluate(GOOD, title="Best hiking boots for winter")["title_match"]["status"] == "mismatch"
    assert evaluate(GOOD)["title_match"]["status"] == "not_evaluated"
    assert evaluate(GOOD, title="Cách giữ tiền cọc")["title_match"]["status"] == "not_evaluated"


@pytest.mark.parametrize("s", ["Hey guys welcome back to my channel, today we cook rice",
                               "Xin chào các bạn, mình là Nam, hôm nay mình nấu cơm"])
def test_greeting_is_weak(s):
    r = evaluate(s)
    assert r["band"] == "rework" and r["weakest"] == "clarity"


def test_unsupported_language_is_not_scored():
    assert evaluate("今日は新しい鍋を試します")["band"] == "not_evaluated"


def test_digit_alone_does_not_change_band():
    assert evaluate("Bread goes stale 7")["band"] == evaluate("Bread goes stale")["band"]


@pytest.mark.parametrize("s", ["Don't throw away orange peel.", "Đừng vội vứt vỏ cam."])
def test_imperatives_speak_to_the_viewer(s):
    assert evaluate(s)["dimensions"]["relevance"]["level"] == 3
