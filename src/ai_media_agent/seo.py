"""Check descriptions, tags and target queries against published limits and the video itself."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import re
import unicodedata

from .chapters import parse_list, validate
from .core import AmaError, knowledge
from .hook import evaluate
from .package import concept_words
from .text import detect_language, strip_marks, words


def tag_length(tags: list[str]) -> int:
    """Characters as the platform counts them: one separator between tags, two quotation marks for a tag with spaces."""
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)


def _covers(query: str, text: str, lang: str) -> bool:
    want = concept_words(query, lang)
    have = concept_words(text, lang)
    plain = {strip_marks(w) for w in have}
    hit = sum(w in have or (w.isascii() and w in plain) or any(_kin(w, h) for h in have) for w in want)
    return bool(want) and hit / len(want) >= 0.75


def _kin(a: str, b: str) -> bool:
    """English word family: patch/patching, grow/growing."""
    return a.isascii() and b.isascii() and min(len(a), len(b)) >= 4 and a[:max(4, min(len(a), len(b)) - 1)] == b[:max(4, min(len(a), len(b)) - 1)]


def check(title: str, description: str, tags, queries, duration: float | None = None, max_tags: int = 15) -> dict:
    if not isinstance(title, str) or not isinstance(description, str):
        raise AmaError("unknown_shape", "Provide the title and description as text.")
    for name, values in (("tags", tags), ("queries", queries)):
        if values is not None and (not isinstance(values, (list, tuple)) or not all(isinstance(v, str) for v in values)):
            raise AmaError("unknown_shape", f"Provide {name} as a list of strings.")
    if duration is not None and (type(duration) not in (float, int) or not 0 < duration < float("inf")):
        raise AmaError("invalid_duration", "Use a finite, positive media duration.")
    rule = knowledge("platforms")["youtube"]
    title, description = (unicodedata.normalize("NFC", x or "").strip() for x in (title, description))
    tags = [unicodedata.normalize("NFC", t).strip() for t in tags or [] if t.strip()]
    queries = [q.strip() for q in queries or [] if q.strip()]
    if not words(title) or not words(description):
        raise AmaError("empty_input", "Title and description are both required.")
    issues = []

    def add(level, code, message):
        issues.append({"level": level, "code": code, "message": message})

    if len(description) > rule["description"]["max_chars"]:
        add("error", "description_too_long", f"{len(description)} characters; the limit is {rule['description']['max_chars']}.")
    if any(c in title + description for c in "<>"):
        add("error", "forbidden_character", "Titles and descriptions cannot contain < or >.")
    total = tag_length(tags)
    if total > rule["tags"]["max_chars_total"]:
        add("error", "tags_too_long", f"Tags use {total} characters; the limit is {rule['tags']['max_chars_total']}.")
    for t in tags:
        if len(t) > rule["tags"]["max_chars_each"]:
            add("warning", "tag_dropped", f"The platform silently drops tags over {rule['tags']['max_chars_each']} characters: {t[:30]}…")
    if len({t.casefold() for t in tags}) < len(tags):
        add("warning", "duplicate_tag", "Some tags are repeated.")
    if len(tags) > max_tags:
        add("warning", "many_tags", f"{len(tags)} tags; {max_tags} relevant ones are enough.")

    lang = detect_language(title + " " + description)
    lines = [ln for ln in description.splitlines() if ln.strip()]
    opening = " ".join(lines[:2])
    if lang in ("en", "vi") and evaluate(opening, language=lang)["dimensions"]["clarity"]["why"].startswith("opens with a greeting"):
        add("warning", "weak_first_lines", "The first lines greet instead of stating the benefit.")
    prose = [w for ln in lines if not ln.lstrip().startswith(("#", "http")) for w in words(ln)]
    if lang == "vi" and len(prose) >= 8 and sum(not w.isascii() for w in prose) / len(prose) < 0.2:
        add("warning", "missing_diacritics", "The description is written without Vietnamese tone marks.")

    report = []
    for q in queries:
        row = {"query": q, "in_title": _covers(q, title, lang), "in_opening": _covers(q, opening, lang), "evidence": "hypothesis"}
        report.append(row)
    if report and not any(r["in_title"] for r in report):
        add("warning", "title_misses_query", "The title answers none of the target queries. Change the title, not only the description.")
    if report and not any(r["in_opening"] for r in report):
        add("warning", "opening_misses_query", "The first two lines answer none of the target queries.")

    stamped = [ln for ln in lines if re.match(r"\s*\d{1,2}:\d{2}", ln)]
    if stamped:
        verdict = validate(parse_list("\n".join(stamped)), duration)
        if not verdict["ready"]:
            add("error", "invalid_chapters", "; ".join(i["message"] for i in verdict["issues"]))
    return {"ready": not any(i["level"] == "error" for i in issues), "issues": issues, "queries": report, "language": lang,
            "lengths": {"description": len(description), "tags": total}, "first_lines": opening,
            "note": "Queries are hypotheses. No search volume, difficulty or rank has been measured."}
