"""The single classifier for opening and title wording. Used by script, package, viral and audit."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import re
from functools import lru_cache

from .core import knowledge
from .text import detect_language, norm


@lru_cache(maxsize=None)
def _compiled(language: str):
    out = []
    for p in knowledge("patterns")["patterns"]:
        for sig in p["signals"].get(language, []):
            # A signal ending in "?" ends on punctuation, where a word boundary would be meaningless.
            tail = "" if sig.endswith(r"\?$") else r"(?!\w)"
            head = "" if sig.startswith(("^", "(?:^")) else r"(?<!\w)"
            out.append((p, re.compile(f"{head}(?:{sig}){tail}")))
    return out


def classify(text: str, language: str | None = None) -> list[dict]:
    """All matching labels. Order: higher library rank first, then id. The same text always gives the same list."""
    language = language or detect_language(text)
    if language not in ("en", "vi"):
        return []
    s = " ".join(norm(text).split()).strip("\"'“” ")
    found = {}
    for p, rx in _compiled(language):
        m = rx.search(s)
        if m and p["id"] not in found:
            found[p["id"]] = {"id": p["id"], "family": p["family"], "rank": p["rank"], "matched": m.group(0).strip(" ,")}
    return sorted(found.values(), key=lambda m: (-m["rank"], m["id"]))


def primary(text: str, language: str | None = None) -> str | None:
    found = classify(text, language)
    return found[0]["id"] if found else None
