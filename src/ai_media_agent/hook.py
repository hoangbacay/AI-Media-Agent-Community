"""Opening-line evaluation. Transparent heuristics for spotting weaknesses, not a performance prediction."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import re

from .core import AmaError
from .patterns import classify
from .text import content_words, detect_language, norm, words

NOTE = "Heuristic check of wording. It cannot judge truth or meaning and is not a prediction of views."
# Words per minute; Vietnamese counts syllables. A creator's measured rate should replace these defaults.
RATES = {"en": 150.0, "vi": 210.0}
OPENING_SECONDS = 15.0

_PREFIX = re.compile(r"^\s*(?:\d{1,2}[.)]|[-*•–])(?:\s+|$)")
_GREETING = {
    "en": r"^(?:hey|hi|hello|what's up|welcome)\b|welcome back|my name is|(?:like,? (?:and|&)|don't forget to|remember to|please) subscribe|"
          r"in (?:this|today's) video|hit the (?:like|bell|subscribe)|(?:like|subscribe) (?:and|button)|"
          r"^(?:but )?(?:before (?:we|i) (?:start|begin|get into|get started|show|dive)|first,?)\b.{0,40}"
          r"\b(?:let me|i'll|i want to|a quick|quick word|introduce)|^let me (?:introduce|tell you (?:a (?:bit|little) )?about (?:me|my))",
    "vi": r"^(?:xin chào|chào|hello|hi|alo)\b|chào mừng|(?:mình|tôi|em) là \w+,|đăng ký kênh|trong video (?:này|hôm nay)|"
          r"(?:bấm|nhấn|nhớ|đừng quên) .{0,20}(?:like|đăng ký|chuông)(?!\w)|"
          r"^trước khi (?:vào|bắt đầu|đi vào|xem).{0,40}(?:mình|tôi|em|cho mình|cho tôi) (?:xin |sẽ |muốn )?(?:kể|giới thiệu|nói|chia sẻ)|"
          r"^(?:để|cho) (?:mình|tôi|em) (?:xin )?(?:giới thiệu|kể (?:sơ|qua|một chút))"}
_VAGUE = {
    "en": set("thing things stuff amazing awesome great good nice best better incredible insane crazy ultimate perfect "
              "special everything something anything way life people secret success important interesting topic "
              "idea".split()),
    "vi": set("điều thứ tuyệt vời đỉnh hay tốt đẹp nhất siêu khủng bí quyết mật thành công quan trọng thú vị cực "
              "hoàn hảo đặc biệt mọi tất cả".split())}
_STAKES = {
    "en": r"lose|lost|losing|fail(?:ed|s|ing)?|cost(?:s|ing)?|broken?|break(?:s|ing)?|ruin(?:s|ed)?|wast(?:e|ed|es|ing)|"
          r"sav(?:e|ed|es|ing)|paid|pay(?:s|ing)?|deposit|debt|danger(?:ous)?|hurts?|burn(?:s|ed|t)?|dead|dies|died|dying|"
          r"kill(?:s|ed)?|fired|leak(?:s|ed|ing)?|repair(?:ed|s)?|fix(?:ed|es)?|wrong|mistakes?|stuck|crash(?:ed|es)?|quit|"
          r"refus(?:e|ed)|money|cheaper|rot(?:s|ted|ten)?|sick|safe|afraid|never|stale|banned|illegal|late",
    "vi": r"mất|hỏng|hư|phí|lãng phí|tốn|tiết kiệm|trả giá|cọc|nợ|nguy hiểm|đau|cháy|chết|rò|dột|sửa|sai|sai lầm|kẹt|"
          r"nghỉ việc|từ chối|tiền|rẻ hơn|thối|mốc|ốm|bệnh|an toàn|sợ|không bao giờ|chưa từng|thất bại|lỗ|lãi|khô|cấm|"
          r"phạt|muộn|đuổi"}
_GAP = {
    "en": r"because of (?:one|an?|this|something)|why|how|what happened|until|but|except|instead|even though|turns out|"
          r"never|nobody|no one|less than|only|without|almost|one|before",
    "vi": r"chỉ vì|vì sao|tại sao|làm sao|cho đến khi|nhưng|ngoại trừ|thay vì|dù|hóa ra|không ai|chưa ai|rẻ hơn|ít hơn|"
          r"mà không|suýt|một|trước khi|duy nhất"}
_PERSON = {"en": (r"you|your|yours|yourself", r"i|my|me|we|our|he|she|they|his|her|their"),
           "vi": (r"bạn|các bạn|nhà bạn|anh chị|quý vị", r"tôi|mình|chúng tôi|em|anh|chị|họ|ông|bà|cô|chú")}
_IMPERATIVE = {"en": r"(?:don't|do not|never|stop|watch|look|try|imagine|listen|check|throw|put|take)\b",
               "vi": r"(?:đừng|chớ|hãy|nhìn|thử|tưởng tượng|nghe|xem|để ý)(?!\w)"}
_CUES = {
    "en": r"you|your|yours|how|why|what|when|who|but|before|after|stop|never|secret|and|or|if|until|because|now|every|"
          r"always|\d+",
    "vi": r"bạn|làm sao|vì sao|tại sao|như thế nào|nhưng|trước khi|sau khi|đừng|không bao giờ|bí mật|và|hoặc|nếu|"
          r"cho đến khi|ngay|luôn|mọi|\d+"}
_QUESTION = {"en": r"how|why|what|who|when|where|which", "vi": r"làm sao|vì sao|tại sao|thế nào|cái gì|ở đâu|khi nào"}
_FIX = {
    "clarity": ("Say one thing in one plain sentence; drop greetings and stacked question words.",
                "Nói đúng một ý trong một câu đơn giản; bỏ lời chào và các từ hỏi chồng nhau."),
    "concreteness": ("Replace a general word with the actual object, place, person or amount.",
                     "Thay từ chung chung bằng đồ vật, nơi chốn, con người hoặc mức cụ thể."),
    "relevance": ("Name a situation the viewer recognises, or a person it happened to.",
                  "Nêu hoàn cảnh người xem nhận ra, hoặc người đã trải qua chuyện đó."),
    "stakes": ("Say what is gained, lost or avoided.", "Nói rõ được gì, mất gì hoặc tránh được gì."),
    "curiosity": ("Leave one true, specific detail unresolved.", "Để ngỏ một chi tiết thật và cụ thể."),
    "length": ("Cut it to fit about 15 seconds of speech.", "Rút gọn để nói trong khoảng 15 giây.")}


def _find(rx: str, s: str) -> list[str]:
    return re.findall(rf"(?<!\w)(?:{rx})(?!\w)", s)


def clean_candidates(raw: str) -> list[str]:
    """One candidate per line. List numbers and bullets are not part of the line."""
    out = [_PREFIX.sub("", ln).strip() for ln in raw.splitlines()]
    out = [x for x in out if words(x)]
    if not out:
        raise AmaError("empty_input", "No opening lines were supplied.", "Put one candidate on each line.")
    return out


def speech_seconds(text: str, language: str, rate: float | None = None) -> float:
    rate = RATES.get(language, RATES["en"]) if rate is None else rate
    if not 0 < rate < 1000:
        raise AmaError("invalid_rate", "Speech rate must be between 0 and 1000 words per minute.")
    return len(words(text)) / rate * 60


def evaluate(text: str, title: str | None = None, rate: float | None = None, language: str | None = None) -> dict:
    original = text or ""
    text = _PREFIX.sub("", original).strip()
    if not words(text):
        raise AmaError("empty_input", "The opening line is empty.")
    lang = language or detect_language(text)
    base = {"text": original.strip(), "language": lang, "note": NOTE,
            "seconds": round(speech_seconds(text, lang, rate), 1), "title_match": _title_match(text, title, lang)}
    if lang not in RATES:
        return base | {"band": "not_evaluated", "points": 0, "dimensions": {}, "weakest": None, "fix": None, "patterns": []}
    s, toks = norm(text), words(text)
    gaps = _find(_GAP[lang], s) + (["?"] if "?" in s else [])
    found = {"clarity": _clarity(s, toks, lang), "concreteness": concreteness(text, lang),
             "relevance": _relevance(s, lang), "stakes": _level(_find(_STAKES[lang], s), "consequence"),
             "curiosity": _level(gaps, "open detail"), "length": _length(base["seconds"])}
    dims = {k: {"level": level, "why": why} for k, (level, why) in found.items()}
    weakest = min(dims, key=lambda k: dims[k]["level"])
    points = sum(d["level"] for d in dims.values())
    if min(dims[k]["level"] for k in ("clarity", "length", "concreteness")) == 0 or points < 9:
        band = "rework"
    elif points >= 12 and dims["clarity"]["level"] >= 2 and dims[weakest]["level"] >= 1:
        band = "ready"
    else:
        band = "refine"
    return base | {"band": band, "points": points, "dimensions": dims, "weakest": weakest,
                   "fix": _FIX[weakest][lang == "vi"], "patterns": classify(text, lang)}


def _clarity(s: str, toks: list[str], lang: str):
    if re.search(_GREETING[lang], s):
        return 0, "opens with a greeting, introduction or channel request"
    cues, questions = _find(_CUES[lang], s), _find(_QUESTION[lang], s)
    if len(questions) > 1 or (len(cues) >= 5 and len(cues) / len(toks) > 0.35):
        return 0, "attention words are stacked without a clear statement"
    sentences = [x for x in re.split(r"[.!?…]+\s", s) if words(x)]
    if len(toks) < 3:
        return 1, "too short to carry an idea"
    if max(len(words(x)) for x in sentences) > (30 if lang == "en" else 38) or len(sentences) > 4:
        return 1, "long or divided into many statements"
    if len(cues) >= 4 and len(cues) / len(toks) > 0.3:
        return 1, "many connecting or attention words"
    return 3, "one readable statement"


def concreteness(text: str, lang: str):
    """Level 0-3 from the number of specific words; numbers are neither required nor rewarded."""
    toks = words(text)
    solid = [w for w in content_words(text, lang) if w not in _VAGUE[lang] and not w[0].isdigit()]
    unit = 1 if lang == "en" else 1.5  # Vietnamese words average more than one syllable
    level = 0 if not solid else 1 if len(solid) < 2 * unit else 2 if len(solid) < 4 * unit else 3
    names = [] if text.isupper() else re.findall(r"(?<=[\w,] )[A-ZĐ]\w+", text)
    if names:
        level = min(3, level + 1)
    if len(solid) / len(toks) < 0.2:
        level = min(level, 1)
    return level, f"{len(solid)} specific word(s)" + (f", names: {', '.join(names)}" if names else "")


def _relevance(s: str, lang: str):
    viewer, person = (_find(rx, s) for rx in _PERSON[lang])
    if viewer or re.match(_IMPERATIVE[lang], s):
        return 3, "speaks to the viewer"
    if person:
        return 3, "a person the viewer can follow"
    if _find(_STAKES[lang], s):
        return 2, "a situation with a consequence, but nobody in it"
    return 1, "no person or recognisable situation"


def _level(found: list[str], what: str):
    kinds = sorted(set(found))
    if not kinds:
        return 0, f"no {what} found"
    return min(3, 1 + len(kinds)), f"{what}: {', '.join(kinds[:4])}"


def _length(seconds: float):
    if seconds <= OPENING_SECONDS:
        return 3, f"{seconds} s fits the opening"
    return (1 if seconds <= OPENING_SECONDS * 1.33 else 0), f"{seconds} s is over {OPENING_SECONDS:g} s"


def _title_match(text: str, title: str | None, lang: str) -> dict:
    if not title or not words(title):
        return {"status": "not_evaluated", "why": "no title supplied"}
    if detect_language(title) != lang or lang not in RATES:
        return {"status": "not_evaluated", "why": "title and opening are in different languages; compare their meaning"}
    shared = sorted(set(content_words(text, lang)) & set(content_words(title, lang)))
    if shared:
        return {"status": "ok", "shared": shared}
    return {"status": "mismatch", "why": "no subject word in common; confirm the opening delivers the title's promise"}


def rank(texts: list[str], title: str | None = None, rate: float | None = None) -> list[dict]:
    """Best first. Ties keep the order supplied."""
    order = {"ready": 0, "refine": 1, "rework": 2, "not_evaluated": 3}
    return sorted((evaluate(t, title, rate) for t in texts), key=lambda r: (order[r["band"]], -r["points"]))
