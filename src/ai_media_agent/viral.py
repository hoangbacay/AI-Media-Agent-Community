"""Find videos that did unusually well for their own channel, age and format."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import csv
import io
import math
from collections import Counter, defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path

from .core import AmaError, parse_json, parse_number, read_text, median
from .patterns import classify

_ALIASES = {
    "channel_id": ("channel_id", "channelId", "uploader_id"), "channel": ("channel", "channel_name", "channelTitle", "uploader"),
    "title": ("title", "name", "video_title"), "views": ("views", "view_count", "viewCount"),
    "url": ("url", "webpage_url", "link", "id"), "published": ("published", "publishedAt", "published_at", "upload_date", "date"),
    "observed": ("observed", "observed_at", "collected_at"), "duration": ("duration", "duration_seconds", "length"),
    "format": ("format_type", "video_type", "format")}
_FORMATS = {"short": "short", "shorts": "short", "long": "long", "video": "long", "live": "live", "stream": "live"}
NOTE = "Patterns describe title wording only. An outlier shows that a video did well, not why."


def _pick(row, key):
    return next((row[a] for a in _ALIASES[key] if row.get(a) not in (None, "")), None)


def _day(v) -> date | None:
    s = str(v or "").strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10] if "-" in s[:8] else s[:8])
    except ValueError:
        return None


def load_records(path, locale: str | None = None) -> list[dict]:
    raw = read_text(path)
    if Path(path).suffix.lower() == ".json":
        data = parse_json(raw, Path(path).name)
        if isinstance(data, dict):
            data = next((data[k] for k in ("videos", "entries", "items", "records") if isinstance(data.get(k), list)), None)
    else:
        data = list(csv.DictReader(io.StringIO(raw)))
    hint = "Each record needs at least a channel, a title and views. Supported: JSON list, {videos|entries|items: [...]}, CSV."
    if not isinstance(data, list) or not data or not all(isinstance(r, dict) for r in data):
        raise AmaError("unknown_shape", "No list of video records was found.", hint)
    if not any(any(a in r for a in _ALIASES["views"]) for r in data):
        raise AmaError("unknown_shape", f"No views field. Found: {', '.join(sorted(map(str, data[0]))[:12])}", hint)
    out = []
    for r in data:
        views, problem = _pick(r, "views"), None
        if views is None:
            problem = "missing_views"
        else:
            try:
                views = parse_number(views, locale)
                if views < 0:
                    raise AmaError("invalid_number", "negative")
            except AmaError:
                views, problem = None, "unreadable_views"
        seconds = _pick(r, "duration")
        try:
            seconds = float(seconds) if seconds is not None else None
        except (TypeError, ValueError):
            seconds = None
        url = str(_pick(r, "url") or "")
        fmt = _FORMATS.get(str(_pick(r, "format") or "").lower())
        if not fmt:
            fmt = "short" if "/shorts/" in url or (seconds is not None and seconds <= 60) else \
                "long" if seconds is not None and seconds > 180 else "unknown"
        name = str(_pick(r, "channel") or "").strip()
        out.append({"channel": name, "key": str(_pick(r, "channel_id") or name).strip(), "title": str(_pick(r, "title") or ""),
                    "views": views, "problem": problem, "url": url, "published": _day(_pick(r, "published")),
                    "observed": _day(_pick(r, "observed")), "duration": seconds, "format": fmt})
    return out


def _median_range(values: list[float]) -> tuple[float, float]:
    """Order-statistic interval covering the group's median with at least 90% confidence where the sample allows."""
    v, n = sorted(values), len(values)
    k = _median_index(n)
    return v[k], v[n - 1 - k]


@lru_cache(maxsize=128)
def _median_index(n):
    # Exact two-sided binomial tails. Compare integers to avoid 2**(-n) underflow.
    k, term, tail = 0, 1, 1
    limit = (1 << n) // 20
    while k + 1 < n // 2:
        term = term * (n - k) // (k + 1)
        if tail + term > limit:
            break
        tail += term
        k += 1
    return k


def rank_outliers(records: list[dict], min_multiple: float = 1.8, min_sample: int = 5, min_age_days: int = 7, top: int = 5) -> dict:
    if not (isinstance(min_multiple, (int, float)) and math.isfinite(min_multiple) and min_multiple > 0):
        raise AmaError("invalid_setting", "min_multiple must be greater than zero.")
    if type(top) is not int or top < 1 or type(min_age_days) is not int or min_age_days < 0:
        raise AmaError("invalid_setting", "Use a positive top count and a nonnegative minimum age.")
    if min_sample < 2:
        raise AmaError("invalid_setting", "min_sample must be at least 2.")
    skipped, seen, groups, recent = Counter(), set(), defaultdict(list), []
    for r in records:
        if r["problem"]:
            skipped[r["problem"]] += 1
            continue
        if not r["key"]:
            skipped["missing_channel"] += 1
            continue
        mark = r["url"] or (r["key"], r["title"], r["views"])
        if mark in seen:
            skipped["duplicate"] += 1
            continue
        seen.add(mark)
        age = (r["observed"] - r["published"]).days if r["observed"] and r["published"] else None
        row = r | {"age_days": age}
        if age is not None and age < min_age_days:
            recent.append({"channel": r["channel"], "title": r["title"], "url": r["url"], "age_days": age, "views": r["views"]})
            continue
        groups[(r["key"], r["format"])].append(row)
    outliers, ordinary, excluded = [], [], []
    for (key, fmt), rows in sorted(groups.items()):
        label = {"channel": rows[0]["channel"] or key, "format": fmt, "count": len(rows)}
        if len(rows) < min_sample:
            excluded.append(label | {"reason": f"fewer than {min_sample} comparable videos"})
            continue
        views = [r["views"] for r in rows]
        overall = median(views)
        if overall == 0:
            excluded.append(label | {"reason": "the typical view count is zero, so no multiple exists"})
            continue
        bounds = _median_range(views)
        by_age = {}
        for r in rows:
            age = r["age_days"]
            if age not in by_age:
                peers, note = _peers(r, rows, min_sample)
                values = [p["views"] for p in peers] if peers is not rows else views
                base = overall if peers is rows else median(values)
                lo, hi = bounds if peers is rows else _median_range(values)
                by_age[age] = len(peers), note, base, lo, hi
            sample, age_note, base, lo, hi = by_age[age]
            if base == 0:
                continue
            multiple = r["views"] / base
            patterns = [p["id"] for p in classify(r["title"])]
            if multiple < min_multiple:
                ordinary.append({"patterns": patterns})
                continue
            entry = {"channel": label["channel"], "format": fmt, "title": r["title"], "url": r["url"], "views": r["views"],
                     "baseline": base, "multiple": round(multiple, 2), "sample": sample,
                     "multiple_range": [round(r["views"] / hi, 2) if hi else None, round(r["views"] / lo, 2) if lo else None],
                     "age": age_note, "age_days": r["age_days"], "observed": str(r["observed"]) if r["observed"] else "unknown",
                     "confidence": "low" if sample < 8 or age_note == "not adjusted" else "medium",
                     "patterns": patterns, "_m": multiple}
            outliers.append(entry)
    outliers.sort(key=lambda o: (-o["_m"], -o["views"], o["channel"], o["title"]))
    trait = _trait(outliers, ordinary)
    for o in outliers:
        del o["_m"]
    warnings = []
    if not outliers:
        warnings.append("No outlier at this threshold. Add more videos per channel or lower the minimum multiple.")
    return {"outliers": outliers[:top], "found": len(outliers), "compared": len(outliers) + len(ordinary), "shared_trait": trait,
            "excluded_groups": excluded, "too_recent": recent, "skipped": dict(skipped),
            "settings": {"min_multiple": min_multiple, "min_sample": min_sample, "min_age_days": min_age_days,
                         "baseline": "median of the same channel and format, including the video itself",
                         "age_rule": "peers within a factor of 3 in age when enough exist"},
            "warnings": warnings, "note": NOTE}


def _peers(r, rows, min_sample):
    if r["age_days"] is None:
        return rows, "not adjusted"
    near = [p for p in rows if p["age_days"] is not None and 1 / 3 <= (p["age_days"] + 1) / (r["age_days"] + 1) <= 3]
    return (near, "compared with videos of similar age") if len(near) >= min_sample else (rows, "not adjusted")


def _trait(outliers, ordinary) -> dict:
    share = lambda rows: Counter(p for o in rows for p in o["patterns"])
    a, b = share(outliers), share(ordinary)
    compared = {"outliers": len(outliers), "ordinary": len(ordinary)}
    for name, n in sorted(a.items(), key=lambda x: (-x[1], x[0])):
        rate, usual = n / len(outliers), b[name] / len(ordinary) if ordinary else 0
        if n >= 3 and rate >= 0.5 and rate >= 2 * usual:
            return {"status": "associated", "pattern": name, "share_outliers": round(rate, 2), "share_ordinary": round(usual, 2),
                    "comparison": compared, "note": NOTE}
    return {"status": "none_evident", "comparison": compared}
