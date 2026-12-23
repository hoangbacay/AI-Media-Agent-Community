"""Title and thumbnail checks. Platform limits block; everything else is configurable advice."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import re
import unicodedata

from .core import AmaError, knowledge, read_text
from .hook import concreteness
from .patterns import classify
from .text import content_words, detect_language, norm, stem, visible, words

NOTE = "Heuristic check. It does not predict clicks; only a live test can name a winner."
THUMB_WORDS = {"en": 3, "vi": 5, "unknown": 3}  # Vietnamese counts syllables, which are short to read
SUBJECT_BY = 30
MAX_EMPHASIS = 2
PENALTY = {"warning": 15, "note": 4}

_VAGUE = {
    "en": {"amazing": "say what it does", "awesome": "say what it does", "incredible": "give the fact that is hard to believe",
           "insane": "give the fact that is hard to believe", "best": "name the test it won", "ultimate": "name what it covers",
           "perfect": "name the condition it suits", "secret": "name the step itself", "epic": "describe the event",
           "crazy": "give the fact that is hard to believe", "great": "name the benefit"},
    "vi": {"tuyệt vời": "nói rõ nó làm được gì", "siêu": "nêu mức cụ thể", "cực": "nêu mức cụ thể", "đỉnh": "nói rõ hơn ở điểm nào",
           "hoàn hảo": "nêu điều kiện phù hợp", "bí quyết": "gọi tên bước làm", "bí mật": "gọi tên chi tiết đó",
           "khủng": "nêu con số hoặc so sánh", "tốt nhất": "nêu phép thử đã thắng", "thần thánh": "nói rõ nó làm được gì"}}
_ACRONYMS = set("AI API CPU DIY EU FAQ GPU HD HR ID IT OLED PC PDF RAM SEO SIM SUV TV UK UI URL US USA USB UV VAT VIP "
                "VN AC DC LED OK".split())
# Concepts that read as the same message although the words differ.
_CONCEPTS = [["cheap", "cheaper", "cheapest", "low cost", "budget", "affordable", "rẻ", "giá rẻ", "tiết kiệm"],
             ["fix", "fixing", "fixed", "repair", "repairing", "repaired", "mend", "sửa", "sửa chữa"],
             ["fast", "faster", "quick", "quickly", "rapid", "speedy", "nhanh", "cấp tốc"],
             ["mistake", "mistakes", "error", "errors", "sai lầm", "lỗi"],
             ["easy", "easily", "simple", "simply", "dễ", "đơn giản"],
             ["broken", "busted", "damaged", "hỏng", "hư"], ["hidden", "secret", "unseen", "bí mật", "ẩn"],
             ["lose", "losing", "lost", "loss", "mất"], ["quit", "quitting", "resign", "resigned", "nghỉ việc", "bỏ việc"],
             ["house", "home", "nhà"], ["big", "huge", "giant", "large", "lớn", "khổng lồ"]]


def concept_words(s: str, lang: str) -> set[str]:
    t = " ".join(words(s))
    for i, group in enumerate(_CONCEPTS):
        for phrase in sorted(group, key=len, reverse=True):
            t = re.sub(rf"(?<!\w){re.escape(phrase)}(?!\w)", f"concept{i}q", t)
    # Two thumbnail words are too few to detect a language, so the title's language decides the stop words.
    return {stem(w) if lang != "vi" else w for w in content_words(t, lang)}


def check(title: str, thumbnail: str = "", content: str | None = None, max_thumb_words: int | None = None,
          language: str | None = None) -> dict:
    if max_thumb_words is not None and (type(max_thumb_words) is not int or max_thumb_words < 1):
        raise AmaError("invalid_setting", "Use a positive thumbnail word limit.")
    title = unicodedata.normalize("NFC", (title or "").strip())
    thumbnail = unicodedata.normalize("NFC", (thumbnail or "").strip())
    if not words(title):
        raise AmaError("empty_title", "The title is empty.")
    lang = language or detect_language(title)
    limits = knowledge("platforms")["youtube"]["title"]
    issues: list[dict] = []

    def add(level, code, message, fix=""):
        issues.append({"level": level, "code": code, "message": message, "fix": fix})

    if len(title) > limits["max_chars"]:
        add("error", "title_too_long", f"{len(title)} characters; the platform allows {limits['max_chars']}.", "Shorten the title.")
    if any(c in title for c in limits["forbidden"]):
        add("error", "forbidden_character", "The platform does not accept < or > in titles.", "Remove those characters.")
    shown = {k: visible(title, n) for k, n in limits["visible_estimate"].items()}
    for surface, text in shown.items():
        if text != title:
            add("note", f"truncated_{surface}", f"Probably shown on {surface} as: {text}",
                "Keep the promise inside the visible part.")
    if lang in THUMB_WORDS and lang != "unknown":
        _wording(title, lang, add)
    else:
        add("note", "language_not_evaluated", "Wording checks support English and Vietnamese only.")
    thumb = None
    if thumbnail:
        limit = max_thumb_words or THUMB_WORDS[lang]
        count = len(words(thumbnail))
        thumb = {"text": thumbnail, "words": count, "limit": limit, "unit": "syllables" if lang == "vi" else "words"}
        if count > limit:
            add("warning", "thumbnail_wordy", f"Thumbnail has {count} {thumb['unit']}; the limit in use is {limit}.",
                "Shorten it to the one detail that adds news.")
        a, b = concept_words(thumbnail, lang), concept_words(title, lang)
        if a and len(a & b) / len(a) >= 0.5:
            add("warning", "repeats_title", "The thumbnail mostly repeats the title.",
                "Use the thumbnail for a second piece of information.")
    support = _support(title, content, lang, add)
    blocked = any(i["level"] == "error" for i in issues)
    score = 0 if blocked else max(0, 100 - sum(PENALTY[i["level"]] for i in issues))
    return {"title": title, "language": lang, "length": len(title), "visible": shown, "thumbnail": thumb,
            "combination": "complete" if thumbnail else "incomplete", "issues": issues, "score": score,
            "score_rule": "100 minus 15 per warning and 4 per note; any platform error blocks",
            "verdict": "blocked" if blocked else "revise" if any(i["level"] == "warning" for i in issues) else "usable",
            "patterns": [p["id"] for p in classify(title, lang)], "support": support, "note": NOTE}


# "This chain" names something; "know this about…" does not.
_HIDDEN = {"en": r"(?<!\w)(?:(?:know|see|try|do|hear|watch|believe) (?:this|these)(?= (?:about|before|when|if|now|today)|\W*$)|"
                 r"what happen(?:s|ed) (?:here|next)|(?:won't|will not|wouldn't) believe)(?!\w)",
           "vi": r"(?<!\w)(?:(?:điều|thứ|việc) (?:này|ấy|đó)|không (?:thể )?tin (?:nổi|được))(?!\w)"}


def _wording(title: str, lang: str, add) -> None:
    s = norm(title)
    for word, fix in _VAGUE[lang].items():
        if re.search(rf"(?<!\w){word}(?!\w)", s):
            add("warning", "vague_word", f"'{word}' praises without informing.", fix)
    level, _ = concreteness(title, lang)
    if level < 2:
        add("warning", "not_concrete", "Nothing specific is named.", "Name the object, person, place, time or amount.")
    if re.search(_HIDDEN[lang], s):
        add("warning", "hidden_subject", "The title points at 'this' without saying what it is.", "Name the thing the viewer will see.")
    subject = content_words(title, lang)
    if subject:
        at = next((m.start() for m in re.finditer(r"\w+", s) if stem(m.group()) == subject[0] or m.group() == subject[0]), 0)
        if at > SUBJECT_BY:
            add("warning", "subject_late", f"The subject starts at character {at + 1}.", "Move the subject to the front.")
    caps = [w for w in re.findall(r"[^\W\d_]{2,}", title) if w.isupper() and w not in _ACRONYMS and re.search(r"[AEIOUY]", _ascii(w))]
    if len(caps) > MAX_EMPHASIS:
        add("warning", "too_many_capitals", f"{len(caps)} words are in capitals: {' '.join(caps)}.",
            f"Emphasise at most {MAX_EMPHASIS}.")


def _ascii(w: str) -> str:
    return unicodedata.normalize("NFD", w)


def _support(title: str, content: str | None, lang: str, add) -> dict:
    if not content or not words(content):
        return {"status": "not_evaluated", "why": "no script or transcript supplied"}
    digits = lambda s: {w.rstrip("%") for w in words(s) if w[0].isdigit()}
    missing = sorted(digits(title) - digits(content))
    if missing:
        add("warning", "claim_not_in_content", f"Figure(s) not found in the content: {', '.join(missing)}.",
            "Use the figure from the content or remove it.")
    if detect_language(content) == lang and not set(content_words(title, lang)) & set(content_words(content, lang)):
        add("warning", "subject_not_in_content", "No subject word of the title occurs in the content.",
            "Confirm the video is about this.")
        return {"status": "unsupported"}
    return {"status": "unsupported" if missing else "no_contradiction_found"}


def rank(pairs, **kw) -> list[dict]:
    """Best first; ties keep input order."""
    return sorted((check(t, b, **kw) for t, b in pairs), key=lambda r: (r["verdict"] == "blocked", -r["score"]))


def load_pairs(path) -> list[tuple[str, str]]:
    """One title per line, optionally a tab and its thumbnail text."""
    rows = [ln.split("\t") for ln in read_text(path).splitlines() if ln.strip()]
    if not rows:
        raise AmaError("empty_input", "The file contains no titles.")
    return [(r[0].strip(), r[1].strip() if len(r) > 1 else "") for r in rows]


def check_image(path, layout="landscape") -> dict:
    """Measure the real image at feed size. Does not read text or judge faces."""
    try:
        from PIL import Image, ImageStat, UnidentifiedImageError
    except ImportError:
        raise AmaError("missing_dependency", "Image checks need Pillow.", "pip install pillow") from None
    from pathlib import Path
    if not Path(path).is_file():
        raise AmaError("file_not_found", f"File not found: {path}")
    try:
        with Image.open(path) as im:
            width, height = im.size
            small = im.convert("L").resize((168, max(1, round(168 * height / width))))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise AmaError("unreadable_image", f"Cannot read image: {e}") from None
    issues = []

    def add(level, code, message):
        issues.append({"level": level, "code": code, "message": message})

    levels = sorted(small.tobytes())
    contrast = round((levels[int(len(levels) * 0.95)] - levels[int(len(levels) * 0.05)]) / 255, 3)
    if contrast < 0.4:
        add("warning", "low_contrast", f"Light-dark range at feed size is {contrast}; details will merge.")
    w0, h0, ratio = (720, 1280, "9:16") if layout == "portrait" else (1280, 720, "16:9")
    if abs(width / height - w0 / h0) > 0.02:
        add("warning", "wrong_ratio", f"{width}x{height} is not {ratio}.")
    if width < w0 or height < h0:
        add("warning", "low_resolution", f"Consider {w0}x{h0} or larger for this layout.")
    w, h = small.size
    corner = small.crop((int(w * 0.8), int(h * 0.82), w, h))
    if ImageStat.Stat(corner).stddev[0] > 50:
        add("note", "detail_under_timestamp", "Detail in the lower right may be covered by the duration label.")
    return {"file": str(path), "size": [width, height], "contrast": contrast, "preview_width": 168, "issues": issues,
            "not_evaluated": ["text legibility", "facial expression", "meaning"],
            "note": "Look at the image at small size as well; these are pixel measurements."}
