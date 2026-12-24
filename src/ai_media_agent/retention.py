"""Audience-retention analysis. Measurements, hypotheses and advice stay separate."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import csv
import io
import math
import re
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .transcript import Transcript

from .core import AmaError, read_text, median
from .text import norm


# Engineering defaults, not platform facts. Prefer the channel's own comparable videos.
THRESHOLDS = {"opening_seconds": 30, "opening_loss": 35, "opening_loss_short": 40, "drop_points": 5, "drop_concern": 10,
              "drop_vs_typical": 3, "drop_floor_per_second": 0.1, "middle_loss_per_tenth": 4, "min_points": 5}

_RETENTION = re.compile(r"retention|(?:viewers?|người xem) ?\(?%|watching|watch ?ratio|giữ chân|còn xem|đang xem")
_POSITION = re.compile(r"second|giây|\bsec|elapsed|time|thời gian|thời điểm|position|vị trí|ratio|\bphút")


@dataclass
class Curve:
    points: list[tuple[float, float]]  # seconds when duration is known, otherwise percent of the video
    unit: str
    duration: float | None
    warnings: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)

    @property
    def axis(self) -> str:
        return "seconds" if self.duration else "percent"


def _decimal(raw: str) -> float:
    s = raw.strip().removesuffix("%").strip()
    if not re.fullmatch(r"\d+(?:[.,]\d+)?", s):
        raise ValueError(f"{raw!r} is not a number")
    value = float(s.replace(",", "."))
    if not math.isfinite(value):
        raise ValueError("number out of range")
    return value


def _clock(raw: str) -> float:
    m = re.fullmatch(r"\s*(?:(\d+):)?(\d{1,2}):(\d{2}(?:[.,]\d+)?)\s*", raw)
    if not m or (m[1] and int(m[2]) >= 60) or float(m[3].replace(",", ".")) >= 60:
        raise ValueError(f"{raw!r} is not a clock time")
    return _decimal(m[1] or "0") * 3600 + int(m[2]) * 60 + _decimal(m[3])


def _unit(heading: str, sample: list[str]) -> str:
    if any(":" in x for x in sample):
        return "clock"
    if any(x.strip().endswith("%") for x in sample):
        return "percent"
    if "ratio" in heading:
        return "ratio"
    if "%" in heading or "percent" in heading or "phần trăm" in heading:
        return "percent"
    if re.search(r"second|giây|\bsec|\(s\)", heading):
        return "seconds"
    raise AmaError("ambiguous_unit", f"Column '{heading}' does not say whether positions are seconds or percent.",
                   "State the unit: seconds, clock, percent or ratio.")


def _unit_from_duration(points, duration: float | None) -> str | None:
    values = sorted({x for x, _ in points})
    if not duration or len(values) < 2 or abs(duration - 100) <= 15:
        return None
    last, step = values[-1], max(b - a for a, b in zip(values, values[1:]))
    if 100 - min(step, 10) <= last <= 100.1 and last < duration * 0.8:
        return "percent"
    return "seconds" if duration - min(step, duration * 0.1) <= last <= duration * 1.01 + 1 else None


def load_curve(path, unit: str | None = None, duration: float | None = None, columns: tuple[str, str] | None = None) -> Curve:
    if duration is not None and (not math.isfinite(duration) or duration <= 0):
        raise AmaError("invalid_duration", "Duration must be greater than zero.")
    if unit not in (None, "seconds", "clock", "percent", "ratio"):
        raise AmaError("invalid_unit", f"Unknown unit: {unit}", "Use seconds, clock, percent or ratio.")
    raw = read_text(path).lstrip("\r\n ")
    first = raw.partition("\n")[0]
    delim = max(";\t,", key=first.count)
    reader = csv.reader(io.StringIO(raw), delimiter=delim, strict=True)
    warnings, assumptions, pts = [], [], []
    try:
        heads = [norm(h).strip() for h in next(reader, [])]
        if not heads:
            raise AmaError("empty_input", "The retention file is empty.")
        p, r = _columns(heads, columns)
        percent = any(token in heads[r] for token in ("%", "percent", "phần trăm"))
        ratio = not percent and "ratio" in heads[r]
        marked, largest_bare = False, None
        for row in reader:
            if not row or (len(row) == 1 and not row[0].strip()):
                continue
            if not unit and not pts:
                try:
                    unit = _unit(heads[p], [row[p]])
                except AmaError:
                    if not duration:
                        raise
            pos = _clock(row[p]) if unit == "clock" else _decimal(row[p])
            value = _decimal(row[r])
            if row[r].strip().endswith("%"):
                marked = True
            elif ratio:
                value *= 100
            elif not percent:
                largest_bare = value if largest_bare is None else max(largest_bare, value)
            if not math.isfinite(value):
                raise ValueError("retention out of range")
            pts.append((pos, value))
    except (ValueError, IndexError, csv.Error) as e:
        message = "missing column" if isinstance(e, IndexError) else str(e)
        raise AmaError("invalid_row", f"row {reader.line_num}: {message}.", "Correct or remove that row.") from None
    if not pts:
        raise AmaError("empty_input", "The retention file has headings but no data.")
    if not unit:
        unit = _unit_from_duration(pts, duration)
        if not unit:
            raise AmaError("ambiguous_unit", "Positions may be seconds or percent.", "Specify --unit.")
        assumptions.append(f"Assumed position unit {unit} from the last position and duration of {duration:g} s.")
    scale = 1.0
    if marked and largest_bare is not None and 0 < largest_bare <= 2:
        raise AmaError("ambiguous_unit", "Mixed retention units in the same column.",
                       "Label the heading retention (%) or audienceWatchRatio, or specify % on every value.")
    if not marked and largest_bare is not None and largest_bare <= 2:
        scale = 100.0
        assumptions.append("Retention values are at most 2, so they were read as ratios (1.0 = 100%).")
    if unit in ("percent", "ratio"):
        top = 100 if unit == "percent" else 1
        if max(x for x, _ in pts) > top * 1.001:
            raise AmaError("invalid_position", f"A position exceeds {top}, so the unit cannot be {unit}.")
        factor = (duration or 100) / top
    else:
        factor = 1
        last = max(x for x, _ in pts)
        if duration is None:
            duration = last
            assumptions.append(f"Video duration taken from the last sample ({last:g} s).")
            if not last:
                raise AmaError("invalid_duration", "All positions are zero.")
        elif last > duration * 1.01 + 1:
            raise AmaError("invalid_position", f"A position ({last:g} s) is later than the video duration ({duration:g} s).")
    points = []
    pts.sort(key=lambda pair: pair[0])
    duplicates = []
    for x, v in pts:
        x, v = round(x * factor, 6), v * scale
        if not math.isfinite(x) or not math.isfinite(v):
            raise AmaError("invalid_number", "Scaled retention or position is out of range.")
        if points and x == points[-1][0]:
            if not duplicates:
                duplicates.append(points[-1][1])
            duplicates.append(v)
        else:
            if duplicates:
                _average(points, duplicates, warnings)
                duplicates = []
            points.append((x, v))
    if duplicates:
        _average(points, duplicates, warnings)
    points = [(x, round(v, 6)) for x, v in points]
    return Curve(points, unit, duration, warnings, assumptions)


def _average(points, values, warnings):
    x = points[-1][0]
    if max(values) - min(values) > 0.01:
        warnings.append(f"Position {x:g} has conflicting values ({', '.join(f'{v:g}' for v in values)}); their average is used.")
    points[-1] = (x, sum(v / len(values) for v in values))


def _columns(heads: list[str], chosen) -> tuple[int, int]:
    if chosen:
        labels = [norm(c).strip() for c in chosen]
        if len(labels) != 2 or len(set(labels)) != 2 or any(heads.count(c) != 1 for c in labels):
            raise AmaError("unknown_column", f"Column not found. Available: {', '.join(heads)}") from None
        return tuple(heads.index(c) for c in labels)
    keep = [i for i, h in enumerate(heads) if _RETENTION.search(h) and "relative" not in h]
    pos = [i for i, h in enumerate(heads) if i not in keep and (_POSITION.search(h) or h in ("%", "percent"))]
    if len(keep) != 1 or len(pos) != 1:
        raise AmaError("unknown_column", f"Cannot tell which columns hold position and retention. Found: {', '.join(heads)}",
                       "Name the two columns explicitly.")
    return pos[0], keep[0]


def _at(points, x: float) -> float:
    i = bisect_right(points, x, key=lambda p: p[0])
    if i == 0:
        return points[0][1]
    if i == len(points):
        return points[-1][1]
    (a, u), (b, v) = points[i - 1], points[i]
    return u + (v - u) * (x - a) / (b - a)


def analyse(curve: Curve, transcript: Transcript | None = None, thresholds: dict | None = None) -> dict:
    th = THRESHOLDS | (thresholds or {})
    if any(k not in THRESHOLDS or isinstance(v, bool) or not isinstance(v, (float, int))
           or not math.isfinite(v) or v <= 0 for k, v in th.items()) or th["min_points"] < 2:
        raise AmaError("invalid_setting", "Use positive retention thresholds and at least two points.")
    pts = curve.points
    if len(pts) < th["min_points"]:
        raise AmaError("too_few_points", f"{len(pts)} points supplied; at least {th['min_points']} are needed.")
    seconds = curve.axis == "seconds"
    span = curve.duration or 100.0
    warnings = list(curve.warnings)
    if pts[0][0] > span * 0.02:
        warnings.append(f"The curve starts at {pts[0][0]:g}, not at the beginning.")
    opening, cut = _opening(pts, curve, th)
    events = _events(pts, cut, span, seconds, th)
    drops = sorted((e for e in events if e["drop"] > 0), key=lambda e: (-e["drop"], e["start"]))
    rises = [{"start": e["start"], "end": e["end"], "rise": -e["drop"],
              "note": "Rewatching or skipping ahead; these are not new viewers."} for e in events if e["drop"] < 0]
    if transcript and seconds:
        for event in drops + rises:
            start, end = event["start"], event["end"]
            event["said"] = transcript.between(start, end) or None
            # Count each instant once even when two subtitle tracks overlap.
            cursor, covered = start, 0.0
            gaps = []
            timed_words = []
            complete = True
            for cue in transcript.segments:
                if cue.start >= end:
                    break
                if cue.end <= start:
                    continue
                if not cue.words:
                    complete = False
                for word in cue.words:
                    if max(start, word.start) < min(end, word.end):
                        timed_words.append({"start": word.start, "end": word.end, "text": word.text})
                if cue.start > cursor:
                    gaps.append({"start": cursor, "end": cue.start})
                stop = min(end, cue.end)
                covered += max(0.0, stop - max(cursor, cue.start))
                cursor = max(cursor, stop)
            if cursor < end:
                gaps.append({"start": cursor, "end": end})
            if complete and event["said"]:
                event["timed_words"] = sorted(timed_words, key=lambda word: word["start"])
            event["caption_gaps"] = gaps
            if end > start:
                event["caption_coverage_pct"] = round(100 * covered / (end - start), 2)
    if transcript is None:
        warnings.append("No transcript supplied, so findings are not linked to what was said.")
    elif not seconds:
        warnings.append("Transcript cannot be linked: positions are percentages and the duration is unknown.")
    middle = _middle(pts, cut, span, drops, seconds)
    return {"unit": curve.unit, "axis": curve.axis, "duration": curve.duration, "points": len(pts), "opening": opening,
            "drops": drops, "rises": rises, "middle": middle, "priority": _priority(opening, drops, middle, th),
            "thresholds": th, "assumptions": curve.assumptions, "warnings": warnings,
            "note": "Thresholds are heuristic defaults. A curve shows where viewers left, not why."}


def _opening(pts, curve, th):
    if not curve.duration:
        if pts[0][0] > 2 or pts[-1][0] < 10:
            return {"status": "not_evaluated", "why": "samples do not cover the first tenth"}, 10.0
        return {"status": "not_evaluated", "why": "video duration is unknown, so 30 seconds cannot be located",
                "first_tenth_loss": round(pts[0][1] - _at(pts, 10.0), 1)}, 10.0
    short = curve.duration < 60
    at = float(th["opening_seconds"])
    if short and curve.duration < at * 1.5:
        at = curve.duration / 2
    if not pts[0][0] < at <= pts[-1][0] or pts[0][0] > curve.duration * 0.02:
        return {"status": "not_evaluated", "why": "samples do not cover the opening interval"}, at
    value, start = _at(pts, at), pts[0][1]
    xs = [p[0] for p in pts]
    i = min(max(bisect_right(xs, at), 1), len(xs) - 1)
    exact = at in xs
    width = 0 if exact else xs[i] - xs[i - 1]
    loss = round(start - value, 1)
    return {"status": "measured", "rule": "short" if short else "long", "at": at, "start": start, "value_at": round(value, 1),
            "loss": loss, "resolution": "low" if width > 15 else "ok",
            "concern": loss >= th["opening_loss_short" if short else "opening_loss"]}, at


def _events(pts, cut, span, seconds, th) -> list[dict]:
    """Join neighbouring pieces steeper than the video's own typical decline. Works on slope, so sampling does not matter."""
    end = span * 0.95
    pieces = []
    early = []
    for (a, u), (b, v) in zip(pts, pts[1:]):
        a2, b2 = max(a, cut), min(b, end)
        slope = (u - v) / (b - a)
        if a < cut:
            early.append((a, min(b, cut), slope))
        if b2 > a2:
            pieces.append((a2, b2, slope))
    if not pieces:
        return []
    # Time-weighted median decline: dense sampling of one area must not dominate.
    grid = [(cut + (end - cut) * (i + 0.5) / 400) for i in range(400)]
    slopes, j = [], 0
    for g in grid:
        while j < len(pieces) - 1 and g > pieces[j][1]:
            j += 1
        slopes.append(pieces[j][2])
    floor = th["drop_floor_per_second"] if seconds else th["drop_points"] / 10
    if seconds:
        floor = min(floor, th["drop_points"] / (span * 0.05))  # long videos: five points inside 5% of the runtime
    limit = max(floor, th["drop_vs_typical"] * max(0.0, median(slopes)))
    out = []
    bridge = max(3.0 if seconds else 1.0, span * 0.005)
    for sign in (1, -1):
        bound = limit if sign > 0 else floor
        runs: list[list[float]] = []
        for a, b, s in pieces:
            if s * sign >= bound:
                if runs and a - runs[-1][1] <= bridge:
                    runs[-1][1] = b
                else:
                    runs.append([a, b])
        for a, b in runs:
            continues = a <= cut + 1e-6
            begun = a
            for x, _, s in reversed(early if continues else []):  # it may have begun before the opening ended
                if s * sign < bound:
                    a = begun
                    break
                begun = x
            # Steep all the way back to the first sample is the normal decay of an opening, already measured there.
            tail = continues
            if continues and early and sign > 0:  # clearly steeper than the opening was: an event, not its tail
                before = (pts[0][1] - _at(pts, cut)) / max(cut - pts[0][0], 1e-9)
                tail = (_at(pts, max(a, cut)) - _at(pts, b)) / max(b - max(a, cut), 1e-9) <= 1.5 * max(before, 0.0)
            drop = round(_at(pts, a) - _at(pts, b), 1)
            if drop * sign >= th["drop_points"]:
                out.append({"start": round(a, 2), "end": round(b, 2), "drop": drop, "unit": "seconds" if seconds else "percent",
                            "continues_opening": continues, "tail_of_opening": tail})
    return sorted(out, key=lambda e: e["start"])


def _middle(pts, cut, span, drops, seconds) -> dict:
    end, lost, time = span * 0.9, 0.0, 0.0
    cut, end = max(cut, pts[0][0]), min(end, pts[-1][0])
    # Rate integrates to the difference at the endpoints. Subtract only measured drops.
    if end > cut:
        lost, time = _at(pts, cut) - _at(pts, end), end - cut
        for drop in drops:
            a, b = max(cut, drop["start"]), min(end, drop["end"])
            if a < b:
                lost -= _at(pts, a) - _at(pts, b)
                time -= b - a
    if time <= 0:
        return {"status": "not_evaluated", "why": "no section left between opening, drops and ending"}
    per = lost / time
    return {"status": "measured", "from": round(cut, 1), "to": round(end, 1), "rate": round(per * (60 if seconds else 1), 2),
            "measured_loss": round(lost, 2), "measured_span": round(time, 3),
            "unit": "points per minute" if seconds else "points per 1% of video", "loss_per_tenth": round(per * span / 10, 2)}


def _priority(opening, drops, middle, th) -> dict:
    options = []
    if opening["status"] == "measured":
        bound = th["opening_loss_short" if opening["rule"] == "short" else "opening_loss"]
        options.append((opening["loss"] / bound, "opening", f"{opening['loss']:g} points were lost in the first {opening['at']:g} s.",
                        "The opening may not confirm what the title and thumbnail promised.",
                        "Rewrite the first line so it answers the title's promise at once.", "media-script"))
    early = opening.get("first_tenth_loss", 0)
    options.append((early / th["opening_loss"], "early_loss", f"{early:g} points were lost in the first tenth of the video.",
                    "How early that is depends on the video's duration, which is unknown; the opening is the first place to look.",
                    "Supply the duration, then compare the first 30 seconds with what the title promised.", "media-script"))
    for d in drops:
        if not d["tail_of_opening"]:
            where = f"between {d['start']:g} and {d['end']:g} " + ("s" if d["unit"] == "seconds" else "% of the video")
            options.append((d["drop"] / th["drop_concern"], "sharp_drop", f"{d['drop']:g} points were lost {where}.",
                            "Something at this moment may have delayed, repeated or completed the promise.",
                            "Watch this interval and remove or move what delays the next useful moment.", "media-edit"))
            break
    if middle["status"] == "measured":
        measurement = f"The middle loses {middle['rate']:g} {middle['unit']}."
        if middle["unit"] == "points per minute" and middle["measured_span"] < 60:
            measurement = (f"The middle loses {middle['measured_loss']:g} percentage points "
                           f"over {middle['measured_span']:g} measured seconds, excluding sharp drops.")
        options.append((middle["loss_per_tenth"] / th["middle_loss_per_tenth"], "steady_loss",
                        measurement, "The pace may be slower than viewers expect.",
                        "Cut the section that repeats an earlier point, then compare the next video.", "media-edit"))
    best = max(options, key=lambda o: o[0], default=(0,))
    if best[0] < 1 and opening["status"] != "measured":
        if "first_tenth_loss" not in opening:
            return {"kind": "incomplete", "measurement": opening["why"], "hypothesis": "Insufficient coverage.",
                    "change": "Supply samples covering the opening.", "next_skill": "media-retention"}
        return {"kind": "incomplete", "measurement": "The opening could not be timed.",
                "hypothesis": "None until the duration is known.", "change": "Supply the video's duration and run this again.",
                "next_skill": "media-retention"}
    if best[0] < 1:
        return {"kind": "healthy", "measurement": "Opening, drops and middle are inside the configured range.",
                "hypothesis": "Holding attention is probably not the main limit.",
                "change": "Leave the structure alone and test the title and thumbnail.", "next_skill": "media-package"}
    _, kind, measured, why, change, skill = best
    return {"kind": kind, "measurement": measured, "hypothesis": why, "change": change, "next_skill": skill}
