"""Propose cuts from a timed transcript. Never touches media; uncertain cuts are marked for review."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
import re

from .core import AmaError
from .text import norm, similarity, words
from .transcript import Transcript

_STRONG = re.compile(r"(?:u+h*m*|e+r+m*|h+m+|m{2,}|a+h+|ờ+m*|ừ+m+|ơ+m*|à+|ưm+)")
_SOFT_WORDS = set("um uh er ah like so well right okay ok yeah basically actually literally anyway just "
                  "ừ ờ à ừm thì là mà kiểu như vậy nói chung cơ bản đại loại".split())
_SOFT_PHRASES = ("you know", "i mean", "sort of", "kind of")
_DEMO = re.compile(r"(?<!\w)(?:look at|watch|see (?:this|how|what)|let me show|as you can see|here it (?:is|goes)|listen|"
                   r"nhìn|xem (?:này|nhé|kỹ)|quan sát|để ý|thấy (?:chưa|không)|nghe (?:này|thử|nhé))(?!\w)")
_RETRY = re.compile(r"(?<!\w)(?:sorry|let me (?:try|say|start)|again|one more time|scratch that|"
                    r"xin lỗi|nói lại|làm lại|quay lại từ đầu|cho mình lại)(?!\w)")
_NUMBERS = set("one two three four five six seven eight nine ten first second third next một hai ba bốn năm sáu bảy tám "
               "chín mười nhất nhì tư".split())


def _is_filler(text: str) -> str | None:
    toks = words(text)
    if not toks:
        return None
    if all(_STRONG.fullmatch(t) for t in toks):
        return "strong"
    s = " ".join(toks)
    for p in _SOFT_PHRASES:
        s = s.replace(p, "like")
    return "soft" if all(t in _SOFT_WORDS or _STRONG.fullmatch(t) for t in s.split()) else None


def _subtract(spans, holes):
    for a, b in holes:
        spans = [p for s, e in spans for p in ((s, min(e, a)), (max(s, b), e)) if p[1] > p[0]]
    return spans


def _union(spans):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _check(name, v, minimum=0.0, strict=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < minimum or (strict and v == minimum):
        raise AmaError("invalid_setting", f"{name} must be a number {'above' if strict else 'of at least'} {minimum:g}.")


def check_ranges(name, ranges):
    out = []
    for r in ranges or []:
        a, b = r
        _check(name, a)
        _check(name, b)
        if b <= a:
            raise AmaError("invalid_range", f"{name}: {a:g}-{b:g} ends before it starts.")
        out.append((a, b))
    return _union(out)


def analyse(t: Transcript, duration: float | None = None, gap: float = 0.5, breath: float = 0.15, min_cut: float = 0.1,
            review_gap: float = 5.0, protect=(), silences=None) -> dict:
    """`silences` are ranges measured in the audio. Without them a transcript gap only means nobody was transcribed."""
    for name, v in (("gap", gap), ("breath", breath), ("min_cut", min_cut), ("review_gap", review_gap)):
        _check(name, v)
    protect = check_ranges("protect", protect)
    quiet = None if silences is None else check_ranges("silences", silences)
    warnings = list(t.warnings)
    end = t.end
    if duration is None:
        total, origin = end, "last_caption"
        warnings.append("Media duration unknown: the last caption is used, so footage after the ending may be missing.")
    else:
        _check("duration", duration, strict=True)
        if duration < end - 0.5:
            raise AmaError("duration_mismatch", f"Speech ends at {end:g} s but the media lasts {duration:g} s.",
                           "Check that the transcript belongs to this file.")
        total, origin = float(duration), "supplied" if silences is None else "media"

    found = []  # (start, end, type, reason, confidence, status)
    fillers = {}
    for i, s in enumerate(t.segments):
        kind = _is_filler(s.text)
        if kind:
            answering = i > 0 and t.segments[i - 1].text.rstrip().endswith("?") and not (kind == "strong")
            fillers[i] = kind
            status = "propose" if kind == "strong" else "review"
            reason = f"only hesitation: “{s.text}”" + (" (may be an answer)" if answering else "")
            found.append((s.start, s.end, "filler", reason, 0.9 if kind == "strong" else 0.3 if answering else 0.5, status))
        else:
            for w in s.words:
                if words(w.text) and all(_STRONG.fullmatch(x) for x in words(w.text)):
                    found.append((w.start, w.end, "filler", f"hesitation inside a sentence: “{w.text}”", 0.8, "propose"))
    found += _retakes(t, fillers)
    found += _silences(t, total, origin, gap, breath, review_gap, quiet)
    cuts = _combine(found, t, fillers, protect, total, breath, min_cut)
    result = {"cuts": cuts, "settings": {"gap": gap, "breath": breath, "min_cut": min_cut, "review_gap": review_gap,
                                         "protect": protect, "audio_checked": quiet is not None},
              "source": {"seconds": round(total, 3), "from": origin}, "warnings": warnings}
    result["totals"] = recount(result)
    result["review_seconds"] = round(sum(c["length"] for c in cuts if c["status"] == "review"), 3)
    return result


def _retakes(t: Transcript, fillers) -> list:
    out, segs = [], t.segments
    for i, a in enumerate(segs):
        ta = words(a.text)
        if i in fillers or len(ta) < 3:
            continue
        between = []
        for j in range(i + 1, min(i + 5, len(segs))):
            b = segs[j]
            if j in fillers or (_RETRY.search(norm(b.text)) and len(words(b.text)) <= 6):
                between.append(b.text)
                continue
            tb = words(b.text)
            if b.start - a.end > 15 or b.start <= a.start:
                break
            n = len(ta)
            restarted = len(tb) >= n and ta[:-1] == tb[:n - 1] and tb[n - 1].startswith(ta[-1])
            if restarted and (len(tb) > n or between or b.text == a.text):
                out.append((a.start, b.start, "retake", f"restarted as “{b.text}”", 0.9 if between else 0.75, "propose"))
            elif between and similarity(ta, tb) >= 0.7 and not (set(ta) ^ set(tb)) & _NUMBERS:
                out.append((a.start, b.start, "retake", f"reworded as “{b.text}”", 0.5, "review"))
            break
    return out


def _silences(t, total, origin, gap, breath, review_gap, quiet) -> list:
    speech = _union([(w.start, w.end) for s in t.segments for w in s.words if s.words]
                    + [(s.start, s.end) for s in t.segments if not s.words])
    edges = [(a[1], b[0], False) for a, b in zip(speech, speech[1:])]
    if origin != "last_caption":
        edges = [(0.0, speech[0][0], True)] + edges + [(speech[-1][1], total, True)]
    out, by_end = [], sorted((s.end, i) for i, s in enumerate(t.segments))
    for a, b, outer in edges:
        if b - a <= gap + 1e-9:
            continue
        lo, hi = a + (breath if a > 0 else 0), b - (breath if b < total else 0)
        near = by_end[bisect_right(by_end, (a - 1.0, len(by_end))):bisect_left(by_end, (a + 1.0, -1))]
        before = " ".join(t.segments[i].text for i in sorted(i for _, i in near))
        demo = bool(_DEMO.search(norm(before))) and b - a > 2 * gap
        parts = [(lo, hi)] if quiet is None else [(max(lo, x), min(hi, y)) for x, y in quiet if x < hi and y > lo]
        for x, y in parts:
            if demo:
                why, conf, status = f"{y - x:.2f} s without speech after a demonstration cue; check the picture", 0.2, "review"
            elif quiet is None and outer and b - a <= review_gap:
                why, conf, status = f"{y - x:.2f} s before the first or after the last words; audio not checked", 0.6, "propose"
            elif quiet is None and b - a > review_gap:
                why, conf, status = f"{y - x:.2f} s without transcribed speech; audio not checked", 0.4, "review"
            else:
                why = f"{y - x:.2f} s " + ("of measured silence" if quiet is not None else "pause between speech")
                conf, status = (0.95 if quiet is not None else 0.8), "propose"
            out.append((x, y, "silence", why, conf, status))
    return out


def _combine(found, t, fillers, protect, total, breath, min_cut) -> list[dict]:
    review = _union([(f[0], f[1]) for f in found if f[5] == "review"])
    kept_speech = [(s.start, s.end) for i, s in enumerate(t.segments) if i not in fillers]
    kept_speech = _union(kept_speech)
    ends = [end for _, end in kept_speech]
    cuts = []
    for status in ("propose", "review"):
        mine = [f for f in found if f[5] == status]
        spans = []
        for a, b in _union([(max(0, f[0]), min(total, f[1])) for f in mine]):
            # Bridge the small breath left around a removed hesitation when nothing worth keeping is in it.
            idx = bisect_right(ends, spans[-1][1]) if spans else 0
            if spans and a - spans[-1][1] <= 2 * breath + 1e-6 and (idx == len(ends) or kept_speech[idx][0] >= a):
                spans[-1] = (spans[-1][0], b)
            else:
                spans.append((a, b))
        spans = _subtract(spans, protect)
        if status == "propose":
            spans = _subtract(spans, review)
        for a, b in spans:
            if b - a < min_cut - 1e-9:
                continue
            why = [f for f in mine if f[0] < b and f[1] > a]
            cuts.append({"start": round(a, 3), "end": round(b, 3), "length": round(b - a, 3),
                         "types": sorted({f[2] for f in why}), "reasons": [f[3] for f in sorted(why)],
                         "confidence": min(f[4] for f in why), "status": status})
    cuts.sort(key=lambda c: c["start"])
    return [{"id": i} | c for i, c in enumerate(cuts, 1)]


def active_cuts(result: dict) -> list[tuple[float, float]]:
    return _union([(c["start"], c["end"]) for c in result["cuts"] if c["status"] in ("propose", "accept")])


def recount(result: dict) -> dict:
    """Totals for the cuts currently proposed or accepted; review and rejected cuts do not count."""
    source = result["source"]["seconds"]
    removed = round(sum(b - a for a, b in active_cuts(result)), 3)
    return {"source": source, "source_from": result["source"]["from"], "removed": removed,
            "remaining": round(source - removed, 3), "percent": round(removed / source * 100, 1) if source else 0.0}


class TimeMap:
    """Translate original times to the edited timeline."""

    def __init__(self, cuts, duration: float):
        _check("duration", duration, strict=True)
        self.duration = duration
        self.cuts = check_ranges("cuts", cuts)
        self.keep = [(round(a, 3), round(b, 3)) for a, b in _subtract([(0, duration)], self.cuts) if b - a > 0.001]
        if not self.keep:
            raise AmaError("nothing_left", "These cuts would remove the entire video.")

    def to_edited(self, at: float) -> float:
        return round(at - sum(min(at, b) - a for a, b in self.cuts if a < at), 3)

    @property
    def edited_duration(self) -> float:
        return round(sum(b - a for a, b in self.keep), 3)
