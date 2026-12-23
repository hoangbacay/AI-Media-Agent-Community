"""Unicode-safe text handling for English and Vietnamese."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "＇": "'"})
_WORD = re.compile(r"\d+(?:[.,:]\d+)*%?[^\W\d_]*|[^\W_]+(?:'[^\W_]+)*")
# Vietnamese allows two tone placements in open syllables: hoà/hòa, khoẻ/khỏe, thuỷ/thủy.
_TONES = {"oa": ("oà oá oả oã oạ", "òa óa ỏa õa ọa"), "oe": ("oè oé oẻ oẽ oẹ", "òe óe ỏe õe ọe"),
          "uy": ("uỳ uý uỷ uỹ uỵ", "ùy úy ủy ũy ụy")}
_PLACE = {a: b for old, new in _TONES.values() for a, b in zip(old.split(), new.split())}
_PLACE_RE = re.compile(r"(?<!q)(" + "|".join(_PLACE) + r")(?![^\W\d_])")

_VI_CHARS = set("ăâđêôơư") | {c for c in map(chr, range(0x1EA0, 0x1EFA))}
_VI_SHARED = set("àáãèéìíòóõùúýĩũ")
_VI_PLAIN = set("khong cua nhung duoc nay toi ban lam cach cho voi trong nguoi mot hai minh sao gi thi ma "
                "cung roi den tu va la biet nhu de dung chi sau truoc khi nao dau vay anh chị em".split())
_EN_COMMON = set("the a an and or of to in is are was were i you he she it we they my your this that these those what "
                 "why how when who not with for from on at by as but if so do does did have has had can will "
                 "just than then there here our their me no one".split())
_EN_ONLY = _EN_COMMON - _VI_PLAIN - {"a", "so", "do", "an", "i", "the", "me", "no", "on", "than", "in"}

STOP_EN = _EN_COMMON | set("about into over out up down its it's i'm don't be been being very really also some any "
                           "all more most much many get got make made his her him them us which while because "
                           "now again let's that's there's going go".split())
STOP_VI = set("và là của có cho với trong ngoài một những các này kia đó ấy thì mà để được bị ở từ đến khi nếu như "
              "rồi cũng đã đang sẽ không chưa rất lắm quá tôi mình bạn anh chị em chúng ta họ nó ra vào lên xuống "
              "gì nào sao vì nên hay hoặc nhưng lại nữa đi à ạ nhé nha ơi thôi cái con chiếc người việc sự vẫn chỉ "
              "còn ngay theo về tại do bằng".split())


def norm(s: str) -> str:
    """Canonical lower-case form used for every comparison."""
    if s and s.isascii():
        return s.lower()
    s = unicodedata.normalize("NFC", s or "").translate(_APOSTROPHES).lower()
    return _PLACE_RE.sub(lambda m: _PLACE[m.group(1)], s)


def words(s: str) -> list[str]:
    """Words; for Vietnamese these are syllables."""
    return _WORD.findall(norm(s))


def stem(word: str) -> str:
    """Light English plural folding. Vietnamese words are left alone because they have no inflection."""
    if word.isascii() and word.isalpha() and len(word) > 3:
        if word.endswith("ies") and len(word) > 4:
            return word[:-3] + "y"
        if re.search(r"(ss|x|ch|sh)es$", word):
            return word[:-2]
        if word.endswith("s") and not word.endswith(("ss", "us", "is")):
            return word[:-1]
    return word


def content_words(s: str, language: str | None = None) -> list[str]:
    language = language or detect_language(s)
    stop = STOP_VI if language == "vi" else STOP_EN
    return [w if language == "vi" else stem(w) for w in words(s) if w not in stop]


@lru_cache(maxsize=4096)
def _latin(c: str) -> bool:
    return "LATIN" in unicodedata.name(c, "")


def detect_language(s: str) -> str:
    """Return 'vi', 'en' or 'unknown'. Other Latin languages may be read as English; callers can override."""
    toks = words(s)
    latin = [t for t in toks if any(_latin(c) for c in t)]
    if not latin or len(latin) < len([t for t in toks if not t[0].isdigit()]) / 2:
        return "unknown"
    marked = sum(any(c in _VI_CHARS for c in t) for t in latin)
    shared = sum(any(c in _VI_SHARED for c in t) for t in latin)
    foreign = sum(any(c in "çñüßöäåøœæëïû" for c in t) for t in latin)
    english = sum(t in _EN_ONLY for t in latin)
    if marked and marked + shared >= max(1, len(latin) * 0.15) and marked >= foreign:
        return "vi"
    if foreign:
        return "unknown"
    if shared and not english and shared >= len(latin) * 0.3:
        return "vi"
    plain_vi = sum(t in _VI_PLAIN for t in latin)
    if plain_vi >= 3 and plain_vi > english * 2 and plain_vi >= len(latin) * 0.4:
        return "vi"
    return "en"


def similarity(a, b) -> float:
    """Word-order-aware similarity from 0 to 1. Tone marks matter."""
    a = words(a) if isinstance(a, str) else a
    b = words(b) if isinstance(b, str) else b
    if not a or not b:
        return 0.0
    from difflib import SequenceMatcher  # slow to load and rarely needed
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def overlap(a: set, b: set) -> float:
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def visible(s: str, limit: int) -> str:
    s = unicodedata.normalize("NFC", s)
    return s if len(s) <= limit else s[: limit - 1] + "…"


def strip_marks(s: str) -> str:
    s = unicodedata.normalize("NFD", s.replace("đ", "d").replace("Đ", "D"))
    return unicodedata.normalize("NFC", "".join(c for c in s if not unicodedata.combining(c)))
