import unicodedata

import pytest

from ai_media_agent.core import AmaError
from ai_media_agent.package import check, check_image, load_pairs, rank


def codes(r, level=None):
    return {i["code"] for i in r["issues"] if level in (None, i["level"])}


def test_pkg03_platform_limits_block():
    assert "title_too_long" in codes(check("a " * 50 + "b"), "error")
    ok = check(("clock " * 17)[:100].strip().ljust(100, "x"))
    assert len(ok["title"]) == 100 and "title_too_long" not in codes(ok)
    r = check("Fixing <b> clocks")
    assert "forbidden_character" in codes(r, "error") and r["verdict"] == "blocked"


def test_pkg04_visible_text_for_both_surfaces():
    r = check("Mẹo gấp áo sơ mi thật gọn trong vali nhỏ khi đi công tác dài ngày ở miền Bắc")
    assert len(r["visible"]["mobile"]) == 40 and r["visible"]["mobile"].endswith("…")
    assert len(r["visible"]["search"]) == 60 and "truncated_mobile" in codes(r, "note")


@pytest.mark.parametrize("title,thumb", [
    ("Fixing Three Broken Clocks", "BROKEN CLOCK"), ("Cách giữ rau tươi cả tuần", "RAU TƯƠI CẢ TUẦN"),
    ("The Cheapest Way to Heat a Room", "LOW COST HEAT")])
def test_pkg05_repetition(title, thumb):
    assert "repeats_title" in codes(check(title, thumb))


@pytest.mark.parametrize("title,thumb", [
    ("Why Grandpa's Clock Runs Backwards", "WRONG GEAR"), ("Mẹo gấp áo gọn trong vali", "TỰ ĐỘNG"),
    ("Cách bán cá tươi", "BÀN GHẾ")])
def test_pkg06_no_false_repetition(title, thumb):
    assert "repeats_title" not in codes(check(title, thumb))


def test_pkg07_thumbnail_word_limit():
    assert "thumbnail_wordy" not in codes(check("Fixing old clocks", "WRONG GEAR INSIDE"))
    assert "thumbnail_wordy" in codes(check("Fixing old clocks", "THE WRONG GEAR INSIDE"))
    vi = check("Vì sao quán nhỏ này luôn đông", "BÍ MẬT Ở BẾP")
    assert vi["thumbnail"]["words"] == 4 and "thumbnail_wordy" not in codes(vi)
    assert "thumbnail_wordy" in codes(check("Vì sao quán nhỏ này luôn đông", "BÍ MẬT Ở BẾP", max_thumb_words=3))


def test_pkg08_named_subject_is_concrete_and_digits_do_not_help():
    assert "not_concrete" not in codes(check("Why Grandpa's Clock Runs Backwards"))
    assert "not_concrete" not in codes(check("Sửa quạt trần kêu to"))
    assert "not_concrete" in codes(check("This is amazing"))
    out = rank([("Fixing a Squeaky Door Hinge", ""), ("Fixing a Squeaky Door Hinge 7", "")])
    assert out[0]["title"] == "Fixing a Squeaky Door Hinge"


def test_pkg09_vague_words_before_punctuation_with_alternative():
    r = check("An Amazing, Cheap Lamp Repair")
    issue = next(i for i in r["issues"] if i["code"] == "vague_word")
    assert "amazing" in issue["message"] and issue["fix"]


def test_pkg10_emphasis_excludes_acronyms():
    assert "too_many_capitals" in codes(check("STOP BUYING CHEAP lamps now"))
    assert "too_many_capitals" not in codes(check("USB HDMI HDR cables compared"))
    assert "too_many_capitals" not in codes(check("DO NOT throw lamps away"))


def test_pkg11_late_subject():
    assert "subject_late" in codes(check("So this is what we did when it was all about to be over: Sourdough"))


def test_pkg13_empty_title():
    with pytest.raises(AmaError):
        check("   ")


def test_pkg14_unicode_forms_equal():
    a = "Cách giữ rau tươi cả tuần"
    assert check(a, "TỦ LẠNH") == check(unicodedata.normalize("NFD", a), unicodedata.normalize("NFD", "TỦ LẠNH"))


def test_pkg15_unsupported_claims_flagged():
    r = check("How We Saved 40% on Heating", content="We lined the curtains and heating fell by 12 percent.")
    assert "claim_not_in_content" in codes(r)
    assert "claim_not_in_content" not in codes(check("How We Saved 12% on Heating", content="heating fell by 12 percent"))
    assert check("How We Saved 12%")["support"]["status"] == "not_evaluated"


def test_pkg02_incomplete_pair_and_question_is_neutral():
    r = check("Fixing Old Clocks")
    assert r["combination"] == "incomplete"
    assert check("Fixing Old Clocks?")["score"] == r["score"]


def test_pkg17_batch_reads_pairs(write):
    p = write("đề xuất.tsv", "Cách giữ rau tươi\tTỦ LẠNH\nFixing Old Clocks\n\n")
    assert load_pairs(p) == [("Cách giữ rau tươi", "TỦ LẠNH"), ("Fixing Old Clocks", "")]


def test_blocked_titles_rank_last():
    out = rank([("Clock <3 repair guide for beginners", ""), ("This is amazing", "")])
    assert out[-1]["verdict"] == "blocked"


def test_pkg16_image_checks_use_the_image(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    from PIL import ImageDraw
    flat, busy = tmp_path / "flat.png", tmp_path / "high.png"
    Image.new("RGB", (1280, 720), (90, 90, 90)).save(flat)
    im = Image.new("RGB", (1280, 720), (10, 10, 30))
    ImageDraw.Draw(im).rectangle((100, 150, 800, 500), fill=(250, 240, 60))
    im.save(busy)
    a, b = check_image(flat), check_image(busy)
    assert a["contrast"] < b["contrast"]
    assert "low_contrast" in codes(a) and "low_contrast" not in codes(b)
    small = tmp_path / "small.png"
    Image.new("RGB", (300, 300)).save(small)
    assert {"wrong_ratio", "low_resolution"} <= codes(check_image(small))
    with pytest.raises(AmaError):
        check_image(tmp_path / "none.png")
