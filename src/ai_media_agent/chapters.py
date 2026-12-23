"""Chapter boundaries from topic change, and validation against published platform rules."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import math
import re
from collections import Counter

from .core import AmaError, knowledge
from .text import content_words, words
from .transcript import Transcript

_LINE = re.compile(r"\s*(?:(\d{1,2}):)?(\d{1,3}):(\d{2})\s*[-–—:|]?\s*(.*)")


def stamp(seconds: float) -> str:
    s = int(seconds)
    h, m = divmod(s // 60, 60)
    return f"{h}:{m:02d}:{s % 60:02d}" if h else f"{m}:{s % 60:02d}"


def parse_list(text: str) -> list[tuple[int, str]]:
    out = []
    for ln in text.splitlines():
        m = _LINE.fullmatch(ln)
        if m and int(m[3]) < 60:
            out.append((int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3]), m[4].strip()))
    if not out:
        raise AmaError("no_timestamps", "No line starts with a time such as 0:00.")
    return out


def validate(entries, duration: float | None) -> dict:
    """Rules apply to whole displayed seconds, because that is what the platform reads."""
    rule = knowledge("platforms")["youtube"]["chapters"]
    if duration is not None and (not math.isfinite(duration) or duration <= 0):
        raise AmaError("invalid_duration", "Supply a finite, positive media duration.")
    at = [int(t) for t, _ in entries]
    issues = []

    def add(code, message):
        issues.append({"level": "error", "code": code, "message": message})

    if not at or at[0] != rule["first"]:
        add("wrong_start", "The first chapter must start at 0:00.")
    if len(at) < rule["min_count"]:
        add("too_few", f"{len(at)} chapter(s); at least {rule['min_count']} are required.")
    if any(b <= a for a, b in zip(at, at[1:])):
        add("not_ascending", "Times must increase from one line to the next.")
    if duration is not None and at and at[-1] >= duration:
        add("after_end", f"{stamp(at[-1])} is not inside a video of {stamp(duration)}.")
    ends = at[1:] + ([int(duration)] if duration is not None else [])
    lengths = [b - a for a, b in zip(at, ends)]
    for (t, title), n in zip(entries, lengths):
        if 0 < n < rule["min_seconds"]:
            add("too_short", f"{stamp(t)} {title} lasts {n} s; the minimum is {rule['min_seconds']} s.")
    for t, title in entries:
        if not words(title):
            add("missing_title", f"{stamp(t)} has no title.")
    return {"ready": not issues, "issues": issues, "lengths": lengths}


def segment(t: Transcript, count: int = 7, duration: float | None = None, time_map=None) -> dict:
    rule = knowledge("platforms")["youtube"]["chapters"]
    if not isinstance(count, int) or count < 1:
        raise AmaError("invalid_setting", "count must be a whole number of at least 1.")
    warnings, origin = list(t.warnings), "media"
    if duration is None:
        duration, origin = t.end, "last_caption"
        warnings.append("Media duration unknown: the last caption is used, so the last chapter length is an estimate.")
    if not math.isfinite(duration) or duration < t.end - 0.5:
        raise AmaError("invalid_duration", "Supply a finite duration covering the transcript.")
    if duration < rule["min_count"] * rule["min_seconds"]:
        raise AmaError("too_short", f"{duration:g} s is too short: {rule['min_count']} chapters of {rule['min_seconds']} s "
                                    f"need at least {rule['min_count'] * rule['min_seconds']} s.")
    units = _units(t, duration)
    starts = _refine(t, _split(units, count, duration, rule["min_seconds"]), units, rule["min_seconds"], duration)
    bags = [Counter(w for u in units if a <= u[0] < b for w in u[2]) for a, b in zip(starts, starts[1:] + [math.inf])]
    chapters = []
    for i, a in enumerate(starts):
        b = starts[i + 1] if i + 1 < len(starts) else duration
        lo, hi = (time_map.to_edited(a), time_map.to_edited(b)) if time_map else (a, b)
        title = _title(t, a, b, bags[i], bags)
        chapters.append({"start": round(lo, 3), "length": round(hi - lo, 3), "title": title, "title_status": "draft",
                         "reason": "opening" if i == 0 else "the vocabulary changes here"})
    total = time_map.edited_duration if time_map else duration
    verdict = validate([(c["start"], c["title"]) for c in chapters], total)
    if len(chapters) < rule["min_count"]:
        warnings.append("Too few clear topic changes were found; no boundary was invented. Choose boundaries by hand if needed.")
    return {"ready": verdict["ready"], "issues": verdict["issues"], "chapters": chapters,
            "text": "\n".join(f"{stamp(c['start'])} {c['title']}" for c in chapters), "duration": total,
            "duration_from": origin, "warnings": warnings,
            "note": "Titles are drafts taken from spoken words. Rewrite each one before publishing, then validate again."}


def _units(t: Transcript, duration: float):
    """Group captions into blocks of roughly equal time so cost depends on duration, not caption count."""
    size = max(4.0, duration / 240)
    out = []
    for s in t.segments:
        if out and s.start - out[-1][0] < size:
            out[-1][1] = max(out[-1][1], s.end)
            out[-1][2].extend(content_words(s.text, t.language))
        else:
            out.append([s.start, s.end, content_words(s.text, t.language)])
    return out


def _split(units, count, duration, min_seconds) -> list[float]:
    """Dynamic programming over a unigram cohesion cost: blocks sharing vocabulary are cheap to keep together."""
    n = len(units)
    vocab = len({w for u in units for w in u[2]}) or 1
    total = sum(len(u[2]) for u in units)
    if n < 2 or not total:
        return [0.0]
    count = min(count, n)
    penalty = 2.0 * math.log(total + 1)
    bounds = [0.0] + [u[0] for u in units[1:]] + [duration]
    inf = math.inf
    best = [[inf] * (n + 1) for _ in range(count + 1)]
    back = [[0] * (n + 1) for _ in range(count + 1)]
    best[0][0] = 0.0
    histograms = [Counter(u[2]) for u in units]
    for i in range(n):
        if all(best[k][i] == inf for k in range(count)):
            continue
        pause = max(0.0, units[i][0] - units[i - 1][1]) if i else 0.0
        enter = penalty - (min(pause, 3.0) / 3.0 if i else 0)  # a pause helps a little, never decides
        freq: Counter = Counter()
        size = 0
        for j in range(i + 1, n + 1):
            freq.update(histograms[j - 1])
            size += len(units[j - 1][2])
            if int(bounds[j]) - int(bounds[i]) < min_seconds:
                continue
            # -sum f*log((f+1)/(N+V)), computed from current counts
            cost = size * math.log(size + vocab) - sum(f * math.log(f + 1) for f in freq.values())
            for k in range(count):
                c = best[k][i] + cost + enter
                if c < best[k + 1][j] - 1e-9:
                    best[k + 1][j], back[k + 1][j] = c, i
    k = min(range(1, count + 1), key=lambda k: (best[k][n], k))
    if best[k][n] == inf:
        return [0.0]
    cuts, j = [], n
    while k:
        j = back[k][j]
        cuts.append(bounds[j])
        k -= 1
    return cuts[::-1]


def _refine(t: Transcript, starts, units, min_seconds, duration) -> list[float]:
    """Blocks are coarse in long videos. Move each boundary to the caption where the vocabulary actually switches."""
    marks = [u[0] for u in units]
    out = list(starts)
    for n in range(1, len(starts)):
        i = marks.index(starts[n])
        lo, hi = marks[i - 1], marks[i + 1] if i + 1 < len(marks) else duration
        left, right = (Counter(w for u in units if a <= u[0] < b and u[0] not in (marks[i - 1], marks[i]) for w in u[2])
                       for a, b in ((out[n - 1], starts[n]), (starts[n], starts[n + 1] if n + 1 < len(starts) else duration)))
        if not left or not right:
            continue
        size = len(set(left) | set(right)) + 1
        left_n, right_n = sum(left.values()) + size, sum(right.values()) + size
        odds = lambda w: math.log((left[w] + 0.5) / left_n) - math.log((right[w] + 0.5) / right_n)
        best, run, choice = -math.inf, 0.0, starts[n]
        for s in (s for s in t.segments if lo <= s.start < hi):
            if run > best + 1e-9 and int(s.start) - int(out[n - 1]) >= min_seconds:
                best, choice = run, s.start
            run += sum(odds(w) for w in content_words(s.text, t.language))
        out[n] = choice
    ends = out[1:] + [duration]
    return out if all(int(b) - int(a) >= min_seconds for a, b in zip(out, ends)) else starts


def _title(t: Transcript, a: float, b: float, bag: Counter, bags: list[Counter]) -> str:
    """The most characteristic short run of words actually spoken in the section."""
    spread = Counter(w for x in bags for w in x)
    weight = {w: f * math.log(1 + len(bags) / spread[w]) for w, f in bag.items()}
    limit = 6 if t.language == "vi" else 5
    best, choice = -1.0, ""
    seen = set()
    for s in t.segments:
        if not a <= s.start < b:
            continue
        if s.text in seen:
            continue
        seen.add(s.text)
        raw = s.text.split()
        keys = [(content_words(w, t.language) or [""])[0] for w in raw]
        for i in range(len(raw)):
            for j in range(i + min(2, len(raw)), min(i + limit, len(raw)) + 1):
                if not keys[i] or not keys[j - 1]:
                    continue
                score = sum(weight.get(k, 0) for k in set(keys[i:j])) / math.sqrt(j - i)
                if score > best + 1e-9:
                    best, choice = score, " ".join(raw[i:j])
    choice = choice.strip(" ,.;:!?…\"“”") or next((s.text for s in t.segments if a <= s.start < b), "")[:40]
    return choice[:1].upper() + choice[1:]
