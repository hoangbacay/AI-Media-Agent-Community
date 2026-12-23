"""Measurements and priority rules for a channel review."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

from collections import Counter
from datetime import date

from .core import AmaError, median
from .package import check
from .patterns import primary
from .text import words

WANTED = {"titles": 10, "thumbnails": 10, "openings": 3, "dates": 6, "retention": 1}


def rhythm(dates) -> dict:
    try:
        days = sorted({date.fromisoformat(str(d)[:10]) for d in dates})
    except ValueError as e:
        raise AmaError("invalid_date", f"Publication date not understood: {e}") from None
    if len(days) < 4:
        return {"pattern": "not_evaluated", "why": f"{len(days)} publishing day(s); at least 4 are needed"}
    gaps = [(b - a).days for a, b in zip(days, days[1:])]
    typical = median(gaps)
    spread = median(abs(g - typical) for g in gaps)
    regular = spread <= max(1, 0.35 * typical) and max(gaps) <= max(3, 2.5 * typical)
    return {"pattern": "regular" if regular else "irregular", "typical_gap_days": typical, "longest_gap_days": max(gaps),
            "videos_per_30_days": round(30 * len(gaps) / max(1, (days[-1] - days[0]).days), 1),
            "note": "Regularity and volume are separate. A slow steady schedule can be healthy."}


def titles(rows) -> dict:
    rows = [r for r in rows if r and words(r)]
    if not rows:
        raise AmaError("empty_input", "No titles were supplied.")
    checked = [check(r) for r in rows]
    starts = Counter(" ".join(words(r)[:3]) for r in rows if len(words(r)) > 3)
    labels = Counter(p for p in map(primary, rows) if p)
    shape = max([(n, "same first words", k) for k, n in starts.items()] + [(n, "same wording pattern", k) for k, n in labels.items()],
                default=(0, "", ""))
    repeated = len(rows) >= 4 and shape[0] >= max(3, 0.5 * len(rows))
    return {"titles": [{k: c[k] for k in ("title", "verdict", "issues", "patterns")} for c in checked],
            "repeated_shape": {"status": "repeated", "count": shape[0], "of": len(rows), "kind": shape[1], "shape": shape[2],
                               "reading": "a channel format question, not one weak title"} if repeated else
            {"status": "varied" if len(rows) >= 3 else "not_evaluated", "of": len(rows)}}


def coverage(have: dict) -> dict:
    if not isinstance(have, dict) or any(type(v) is not int or v < 0 for v in have.values()):
        raise AmaError("unknown_shape", "Use nonnegative integer counts for audit coverage.")
    missing = [k for k in WANTED if not have.get(k)]
    partial = [k for k, n in WANTED.items() if 0 < have.get(k, 0) < n]
    level = "low" if len(missing) >= 2 or have.get("titles", 0) < 5 else "medium" if missing or partial else "high"
    return {"confidence": level, "missing": missing, "partial": partial, "wanted": WANTED}


def prioritise(findings) -> dict:
    """Order by impact x confidence / effort, each 1 to 3. A finding without observable evidence cannot compete."""
    ready, rejected = [], []
    for f in findings:
        if not isinstance(f, dict) or "id" not in f:
            raise AmaError("unknown_shape", "Give every finding an ID.")
        for k in ("impact", "effort", "confidence"):
            if type(f.get(k)) is not int or f[k] not in (1, 2, 3):
                raise AmaError("invalid_rating", f"{f.get('id')}: {k} must be 1, 2 or 3.")
        if not f.get("evidence"):
            rejected.append(f | {"reason": "no observable evidence"})
        else:
            ready.append(f | {"priority": round(f["impact"] * f["confidence"] / f["effort"], 2)})
    ready.sort(key=lambda f: (-f["priority"], f["effort"], str(f["id"])))
    return {"main": ready[0] if ready else None, "later": ready[1:], "rejected": rejected,
            "rule": "impact x confidence / effort; ties go to the smaller effort"}
