"""Errors, result envelope and strict input reading shared by every tool."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import json
import math
import re
from functools import lru_cache
import os

SCHEMA = "ama/1"


class AmaError(Exception):
    """A problem the user can act on. Never carries a stack trace to the user."""

    def __init__(self, code: str, message: str, hint: str = "", **details):
        super().__init__(message)
        self.code, self.message, self.hint, self.details = code, message, hint, details

    def as_dict(self) -> dict:
        out = {"code": self.code, "message": self.message}
        if self.hint:
            out["hint"] = self.hint
        if self.details:
            out["details"] = self.details
        return out


def envelope(tool: str, data, assumptions=None, warnings=None, ok: bool = True, errors=None) -> dict:
    return {"schema": SCHEMA, "tool": tool, "ok": ok, "data": data, "assumptions": list(assumptions or []),
            "warnings": list(warnings or []), "errors": list(errors or [])}


def read_text(path) -> str:
    from pathlib import Path
    p = Path(path)
    try:
        return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except FileNotFoundError:
        raise AmaError("file_not_found", f"File not found: {p}", "Check the path and file name.") from None
    except UnicodeDecodeError:
        raise AmaError("encoding", f"{p.name} is not UTF-8 text.", "Save the file again as UTF-8.") from None
    except OSError as e:
        raise AmaError("file_unreadable", f"Cannot read {p}: {e.strerror or e}") from None


def read_json(path):
    return parse_json(read_text(path), str(path))


def _finite(raw):
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError("non-finite number")
    return value


def parse_json(raw: str, name: str = "input", *, recover_rows=False):
    try:
        # Transcript import validates timestamps per row and salvages valid captions.
        data = json.loads(raw) if recover_rows else json.loads(raw, parse_constant=_finite, parse_float=_finite)
        if "\\u" in raw:
            json.dumps(data, ensure_ascii=False).encode("utf8")
        return data
    except (ValueError, RecursionError) as e:
        raise AmaError("invalid_json", f"{name} is not valid JSON: {e}") from None


@lru_cache(maxsize=None)
def knowledge(name: str):
    with open(os.path.join(os.path.dirname(__file__), "knowledge", f"{name}.json"), encoding="utf8") as stream:
        return json.load(stream)


_SCALE = {"": 1, "k": 1e3, "n": 1e3, "ng": 1e3, "m": 1e6, "tr": 1e6, "b": 1e9, "t": 1e9, "tỷ": 1e9}
_NUMBER = re.compile(r"([+-]?)(\d[\d.,   ]*)\s*(%|k|ng|n|m|tr|b|tỷ|t)?", re.I)


def parse_number(value, locale: str | None = None) -> float:
    """Read a number in English or Vietnamese notation; refuse to guess when both readings are plausible."""
    if isinstance(value, bool) or value is None:
        raise AmaError("invalid_number", f"Not a number: {value!r}")
    if isinstance(value, (int, float)):
        if abs(value) > 1.7976931348623157e308 or not math.isfinite(value):
            raise AmaError("invalid_number", f"Not a finite number: {value!r}")
        return float(value)
    raw = str(value).strip()
    m = _NUMBER.fullmatch(raw)
    if not m:
        raise AmaError("invalid_number", f"Not a number: {raw!r}")
    sign, body, unit = m.group(1), re.sub(r"[\s  ]", "", m.group(2)), (m.group(3) or "").lower()
    number = float(_plain(body, raw, locale, scaled=unit not in ("", "%")))
    scaled = number * _SCALE.get(unit, 1)
    if not math.isfinite(scaled):
        raise AmaError("invalid_number", "Scaled number is out of range.")
    return -scaled if sign == "-" else scaled


def _plain(body: str, raw: str, locale: str | None, scaled: bool) -> str:
    bad = AmaError("invalid_number", f"Not a number: {raw!r}")
    if body[-1] in ".,":
        raise bad
    seps = [c for c in body if c in ".,"]
    if not seps:
        return body
    if len(set(seps)) == 2:
        dec = seps[-1]
        group = "," if dec == "." else "."
        if seps.count(dec) > 1 or not re.fullmatch(rf"\d{{1,3}}(?:{re.escape(group)}\d{{3}})+{re.escape(dec)}\d+", body):
            raise bad
        return body.replace(group, "").replace(dec, ".")
    sep = seps[0]
    grouped = re.fullmatch(rf"[1-9]\d{{0,2}}(?:{re.escape(sep)}\d{{3}})+", body)
    if len(seps) > 1:
        if not grouped:
            raise bad
        return body.replace(sep, "")
    if grouped and not scaled:
        if locale == "vi":
            return body.replace(".", "") if sep == "." else body.replace(",", ".")
        if locale == "en":
            return body.replace(",", "") if sep == "," else body
        if sep == ",":
            return body.replace(",", "")
        raise AmaError("ambiguous_number", f"{raw!r} may mean a decimal or thousands.",
                       "State the number locale: en or vi.")
    return body.replace(",", ".")


def median(values) -> float:
    """Middle value; the standard module costs more start-up time than most tools need to run."""
    v = sorted(values)
    if not v:
        raise ValueError("median of nothing")
    return v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2
