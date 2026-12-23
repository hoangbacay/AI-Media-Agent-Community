"""Shortlist self-contained passages for vertical clips. Meaning is confirmed by a reader afterwards."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import re

from .core import AmaError, knowledge
from .hook import evaluate
from .text import content_words, norm, words
from .transcript import Transcript

_LEANS = {
    "en": r"(?:and|but|so|because|or|then|also|that|this|these|those|it|it's|that's|they|he|she|which|as i said|like i said|anyway|however|therefore)\b",
    "vi": r"(?:và|nhưng|nên|vì vậy|vì thế|do đó|cho nên|thế là|rồi|còn|nó|cái đó|cái này|điều đó|điều này|đó|như mình nói|như tôi nói|tuy nhiên|thì)(?!\w)"}
# "This pot" can be seen; "this one" or "cái này" without a noun needs the sentence before it.
_POINTS = {"en": r"(?<!\w)(?:(?:this|that|the other|the second|the first) one|the same thing)(?!\w)",
           "vi": r"(?<!\w)(?:(?:cái|chiếc|con|thứ) (?:này|đó|kia|ấy)|như vậy)(?!\w)"}
_OPEN_END = re.compile(r"(?<!\w)(?:and|but|so|because|or|the|a|to|of|is|và|nhưng|vì|là|hoặc|của|để|thì|mà|nhất là)\W*$")
_TURN = {
    "en": r"but|because|until|instead|turns out|so|now|after|when|then|however|result|proof|days?|weeks?|still",
    "vi": r"nhưng|vì|cho đến khi|thay vì|hóa ra|nên|giờ|bây giờ|sau khi|khi|rồi|kết quả|ngày|tuần|vẫn|còn"}
_GREETING = re.compile(r"^(?:hello|hi|hey|welcome|thanks for|xin chào|chào|cảm ơn các bạn)(?!\w)")


def _sentences(t: Transcript):
    """Whole statements. Without punctuation, a pause ends a statement and confidence drops."""
    punctuated = sum(bool(re.search(r"[.!?…]\W*$", s.text)) for s in t.segments) >= len(t.segments) * 0.2
    out, cur = [], []
    for i, s in enumerate(t.segments):
        cur.append(s)
        nxt = t.segments[i + 1].start if i + 1 < len(t.segments) else None
        done = re.search(r"[.!?…][\"”')\]]*$", s.text) if punctuated else (nxt is None or nxt - s.end >= 0.6)
        if done or nxt is None:
            out.append({"start": cur[0].start, "end": max(x.end for x in cur), "text": " ".join(x.text for x in cur),
                        "complete": bool(done)})
            cur = []
    return out, punctuated


def find(t: Transcript, min_seconds: float = 20, max_seconds: float = 55, count: int = 5) -> dict:
    limit = knowledge("platforms")["youtube"]["shorts"]["max_seconds"]
    if type(count) is not int or count < 1:
        raise AmaError("invalid_setting", "Request at least one highlight.")
    if not 0 < min_seconds < max_seconds:
        raise AmaError("invalid_setting", "The shortest duration must be above zero and below the longest.")
    if max_seconds > limit:
        raise AmaError("platform_limit", f"Shorts may last up to {limit} s; {max_seconds:g} s was requested.")
    if t.language not in _LEANS:
        raise AmaError("unsupported_language", "Moment search supports English and Vietnamese.",
                       "Set the transcript language if it was detected wrongly.")
    sents, punctuated = _sentences(t)
    found = []
    for i, first in enumerate(sents):
        head = norm(first["text"])
        if re.match(_LEANS[t.language], head) or re.search(_POINTS[t.language], head) or _GREETING.match(head) or len(words(head)) < 4:
            continue
        for j in range(i, len(sents)):
            length = sents[j]["end"] - first["start"]
            if length > max_seconds + 1e-6:
                break
            last = sents[j]
            if length < min_seconds - 1e-6 or not last["complete"] or _OPEN_END.search(norm(last["text"])):
                continue
            body = [norm(s["text"]) for s in sents[i + 1:j + 1]]
            turns = [w for b in body for w in re.findall(rf"(?<!\w)(?:{_TURN[t.language]})(?!\w)", b)]
            fresh = set(content_words(" ".join(body), t.language)) - set(content_words(first["text"], t.language))
            if not turns or len(fresh) < 3 or len(set(body)) < len(body):
                continue
            hook = evaluate(first["text"], language=t.language)
            topic = set(content_words(first["text"], t.language)) & set(content_words(" ".join(body), t.language))
            score = hook["points"] + min(3, len(set(turns))) + min(2, len(body)) + (1 if topic else 0) - (0 if punctuated else 2)
            found.append({"start": round(first["start"], 3), "end": round(last["end"], 3), "duration": round(length, 3),
                          "first_line": first["text"], "text": " ".join(s["text"] for s in sents[i:j + 1]), "score": score,
                          "conditions": {"stands_alone": "first line does not lean on earlier speech",
                                         "develops": f"turns on: {', '.join(sorted(set(turns))[:3])}",
                                         "finishes": "ends on a complete sentence" if punctuated else "ends at a pause; confirm by listening"},
                          "opening_band": hook["band"]})
    found.sort(key=lambda c: (-c["score"], c["start"], c["end"]))
    picked = []
    for c in found:
        if len(picked) < count and all(c["end"] <= p["start"] or c["start"] >= p["end"] for p in picked):
            picked.append(c)
    warnings = list(t.warnings)
    if not picked:
        warnings.append("No passage met all three conditions; none was added to fill the list.")
    if not punctuated:
        warnings.append("The transcript has no sentence punctuation, so pauses were used as sentence ends.")
    return {"candidates": [{"rank": n} | c for n, c in enumerate(picked, 1)], "warnings": warnings,
            "settings": {"min_seconds": min_seconds, "max_seconds": max_seconds, "count": count},
            "note": "Read each passage before choosing. Vertical framing is unverified until someone views the picture."}


def check_text(spoken: str, screen: str, language: str | None = None) -> dict:
    a, b = set(content_words(screen, language)), set(content_words(spoken, language))
    issues = []
    if not words(screen):
        issues.append({"level": "warning", "code": "no_screen_text", "message": "The clip opens without any words on the picture."})
    elif a and len(a & b) / len(a) >= 0.6:
        issues.append({"level": "warning", "code": "screen_repeats_line", "message": "Screen text repeats the spoken line."})
    opening = evaluate(spoken, language=language)
    if opening["band"] == "rework":
        issues.append({"level": "warning", "code": "weak_first_line", "message": f"{opening['weakest']}: {opening['fix']}"})
    return {"issues": issues}
