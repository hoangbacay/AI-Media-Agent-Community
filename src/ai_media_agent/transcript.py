"""The only transcript parser: SRT, WebVTT and speech-recognition JSON to ordered segments."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import html
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from .core import AmaError, parse_json, read_text
from .text import detect_language, words

_TIME = r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"
_ARROW = re.compile(rf"\s*{_TIME}\s*-->\s*{_TIME}(?:\s.*)?")
_INLINE_TIME = re.compile(rf"<{_TIME}>")
_TAG = re.compile(r"</?[a-zA-Z][^>]*>|<[\d:.]+>|\{\\[^}]*\}")


@dataclass(frozen=True)
class Word:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str
    words: tuple[Word, ...] = ()


@dataclass
class Transcript:
    segments: list[Segment]
    language: str = "unknown"
    warnings: list[str] = field(default_factory=list)

    @property
    def end(self) -> float:
        return max((s.end for s in self.segments), default=0.0)

    def between(self, start: float, end: float) -> str:
        return " ".join(s.text for s in self.segments if s.start < end and s.end > start)


def load_transcript(path) -> Transcript:
    p = Path(path)
    kind = p.suffix.lower().lstrip(".")
    if kind not in ("srt", "vtt", "json"):
        raise AmaError("unsupported_format", f"Unsupported transcript type: {p.name}", "Use .srt, .vtt or .json.")
    return parse_transcript(read_text(p), kind, p.name)


def parse_transcript(raw: str, kind: str, name: str = "transcript") -> Transcript:
    warnings: list[str] = []
    raw = raw.lstrip("﻿").replace("\r\n", "\n")
    segs = _json(raw, name, warnings) if kind == "json" else _captions(raw, kind, warnings)
    if not segs:
        raise AmaError("empty_transcript", f"{name} contains no usable timed speech.", problems=warnings[:10])
    ordered = sorted(segs, key=lambda s: (s.start, s.end))
    if ordered != segs:
        warnings.append("Segments were out of order and have been sorted.")
    clashes = sum(b.start < a.end - 0.001 for a, b in zip(ordered, ordered[1:]))
    if clashes:
        warnings.append(f"{clashes} segment(s) overlap the previous one.")
    return Transcript(ordered, detect_language(" ".join(s.text for s in ordered)), warnings)


def _seconds(parts) -> float:
    h, m, s, frac = parts
    if int(s) > 59 or (h and int(m) > 59):
        raise ValueError
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(frac.ljust(3, "0")) / 1000


def _num(v) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise ValueError("time is missing or not a number")
    try:
        f = float(v)
    except OverflowError:
        raise ValueError("time out of range") from None
    if not math.isfinite(f) or f < 0:
        raise ValueError("time is negative or not finite")
    return f


def _span(row) -> tuple[float, float]:
    a, b = _num(row.get("start")), _num(row.get("end"))
    if b < a:
        raise ValueError("end is before start")
    return a, b


def _json(raw: str, name: str, warnings: list[str]) -> list[Segment]:
    data = parse_json(raw, name, recover_rows=True)
    rows = data.get("segments") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise AmaError("unknown_shape", f"{name}: expected a list of segments or an object with 'segments'.",
                       "Each segment needs start, end and text.")
    out = []
    for i, row in enumerate(rows, 1):
        try:
            if not isinstance(row, dict):
                raise ValueError("not an object")
            a, b = _span(row)
            text = row.get("text")
            if not isinstance(text, str):
                raise ValueError("text is missing")
        except ValueError as e:
            warnings.append(f"{name} row {i} skipped: {e}.")
            continue
        if not text.strip():
            continue
        ws = []
        timings = row.get("words") or []
        if not isinstance(timings, list):
            warnings.append(f"{name} row {i}: expected a list of word timings. Using the whole segment.")
            timings = []
        for w in timings:
            try:
                wa, wb = _span(w)
                ws.append(Word(wa, wb, str(w.get("word", w.get("text", ""))).strip()))
            except (ValueError, AttributeError):
                warnings.append(f"{name} row {i}: a word without valid times was ignored.")
        if ws and (any(w.start < a or w.end > b or w.end <= w.start for w in ws)
                   or words(" ".join(w.text for w in ws)) != words(text)):
            warnings.append(f"{name} row {i}: incomplete or conflicting word timings. Using the whole segment.")
            ws = []
        out.append(Segment(a, b, " ".join(text.split()), tuple(ws)))
    return out


def _captions(raw: str, kind: str, warnings: list[str]) -> list[Segment]:
    lines = raw.split("\n")
    marks = [i for i, ln in enumerate(lines) if "-->" in ln]
    cues = []
    for n, i in enumerate(marks, 1):
        stop = marks[n] if n < len(marks) else len(lines)
        body = []
        j = i + 1
        while j < stop and lines[j].strip():
            body.append(lines[j].strip())
            j += 1
        if j == stop and stop < len(lines) and body and body[-1].isdigit():
            body.pop()  # next cue's number, when the blank separator is missing
        rest = [x.strip() for x in lines[j:stop] if x.strip()]
        if kind == "srt":
            if rest and n < len(marks) and rest[-1].isdigit():
                rest.pop()
            if rest:
                warnings.append(f"cue {n}: text after a blank line was kept.")
                body += rest
        m = _ARROW.fullmatch(lines[i])
        try:
            if not m:
                raise ValueError("unreadable time line")
            a, b = _seconds(m.groups()[:4]), _seconds(m.groups()[4:])
            if b < a:
                raise ValueError("end is before start")
        except ValueError as e:
            warnings.append(f"cue {n} (line {i + 1}) skipped: {e or 'invalid time'}.")
            continue
        if body:
            cues.append((a, b, body))
    return _unroll(cues)


def _clean(line: str) -> str:
    return " ".join(html.unescape(_TAG.sub("", line)).split())


def _inline_words(line: str, start: float, end: float) -> tuple[Word, ...]:
    if not _INLINE_TIME.search(line):
        return ()
    pieces, at, pos = [], start, 0
    for m in _INLINE_TIME.finditer(line):
        pieces.append((at, _clean(line[pos:m.start()])))
        at, pos = _seconds(m.groups()), m.end()
    pieces.append((at, _clean(line[pos:])))
    ends = [p[0] for p in pieces[1:]] + [end]
    return tuple(Word(a, max(a, b), t) for (a, t), b in zip(pieces, ends) if t)


def _unroll(cues) -> list[Segment]:
    """Join caption lines. If the file scrolls (a cue repeats the previous last line above a new one), drop repeats."""
    clean = [(a, b, body, [c for c in map(_clean, body)]) for a, b, body in cues]
    rolling = any(len(cur[3]) > 1 and cur[3][0] and cur[3][0] == prev[3][-1] and abs(cur[0] - prev[1]) < 0.5
                  for prev, cur in zip(clean, clean[1:]))
    out, last = [], None
    for a, b, raw, text in clean:
        pairs = [(r, t) for r, t in zip(raw, text) if t]
        if rolling:
            while pairs and pairs[0][1] == last:
                pairs.pop(0)
        if not pairs:
            continue
        last = pairs[-1][1]
        ws = tuple(w for r, _ in pairs for w in _inline_words(r, a, b))
        out.append(Segment(a, b, " ".join(t for _, t in pairs), ws))
    return out
