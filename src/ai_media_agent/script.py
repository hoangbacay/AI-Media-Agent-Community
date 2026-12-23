"""Check a structured script: beats, runtime, payoff, evidence and voice limits."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

from .core import AmaError
from .hook import OPENING_SECONDS, RATES, evaluate, speech_seconds
from .text import content_words, detect_language, words

KINDS = ("hook", "plan", "body", "payoff", "close")
PLAN_BY = 45.0


def find_avoided(text: str, avoid) -> list[str]:
    """Whole-word match that ignores case, spacing, punctuation and Unicode form."""
    hay = " " + " ".join(words(text)) + " "
    return [p for p in avoid or [] if words(p) and f" {' '.join(words(p))} " in hay]


def figures(text: str) -> set[str]:
    return {w.rstrip("%") for w in words(text) if w[0].isdigit()}


def check(s: dict, avoid=None) -> dict:
    beats = s.get("beats") if isinstance(s, dict) else None
    if not isinstance(beats, list) or not beats or not all(isinstance(b, dict) for b in beats):
        raise AmaError("unknown_shape", "A script needs a list of beats.", "Each beat needs kind, spoken and visual.")
    for field in ("language", "title", "promise"):
        if field in s and not isinstance(s[field], str):
            raise AmaError("unknown_shape", f"Provide {field} as text.")
    for field in ("rate", "target_seconds"):
        value = s.get(field)
        if value is not None and (type(value) not in (int, float) or not 0 < value < float("inf")):
            raise AmaError("invalid_setting", f"Provide {field} as a finite positive number.")
    if not isinstance(s.get("claims", []), list) or not all(isinstance(c, dict) for c in s.get("claims", [])):
        raise AmaError("unknown_shape", "Provide claims as a list of records.")
    for index, beat in enumerate(beats, 1):
        for field in ("kind", "spoken", "visual"):
            if field in beat and not isinstance(beat[field], str):
                raise AmaError("unknown_shape", f"Beat {index} needs text for {field}.")
        for field in ("pause", "demo_seconds"):
            value = beat.get(field, 0)
            if type(value) not in (int, float) or not 0 <= value < float("inf"):
                raise AmaError("invalid_setting", f"Beat {index} needs a finite nonnegative {field}.")
    bad = sorted({str(b.get("kind")) for b in beats} - set(KINDS))
    if bad:
        raise AmaError("unknown_beat", f"Unknown beat kind: {', '.join(bad)}", f"Use {', '.join(KINDS)}.")
    said = " ".join(b.get("spoken") or "" for b in beats)
    lang = s.get("language") or detect_language(said)
    rate = s.get("rate") or RATES.get(lang, RATES["en"])
    issues = []

    def add(code, message, beat=None, level="warning"):
        issues.append({"level": level, "code": code, "message": message} | ({"beat": beat} if beat else {}))

    speech = pauses = demos = clock = 0.0
    timeline = []
    for n, b in enumerate(beats, 1):
        spoken, demo = (b.get("spoken") or "").strip(), float(b.get("demo_seconds") or 0)
        pause = float(b.get("pause") or 0)
        if demo < 0 or pause < 0:
            raise AmaError("invalid_setting", f"Beat {n}: pause and demo_seconds cannot be negative.")
        if not spoken and not demo:
            add("missing_spoken", f"Beat {n} has no spoken words and is not a silent demonstration.", n, "error")
        if not (b.get("visual") or "").strip():
            add("missing_visual", f"Beat {n} does not say what the viewer sees.", n, "error")
        sec = speech_seconds(spoken, lang, rate) if spoken else 0.0
        timeline.append({"beat": n, "kind": b["kind"], "start": round(clock, 1), "end": round(clock + sec + pause + demo, 1)})
        speech, pauses, demos, clock = speech + sec, pauses + pause, demos + demo, clock + sec + pause + demo

    by = {k: [(n, b) for n, b in enumerate(beats, 1) if b["kind"] == k] for k in KINDS}
    hook = by["hook"][0][1].get("spoken","") if by["hook"] else ""
    opening = None
    if not hook or beats[0]["kind"] != "hook":
        add("missing_hook", "The script must begin with a hook beat.", level="error")
    else:
        opening = evaluate(hook, s.get("title"), rate, lang)
        if opening["band"] == "rework":
            add("weak_opening", f"The opening needs work on {opening['weakest']}: {opening['fix']}", 1)
        if timeline[0]["end"] > OPENING_SECONDS + 5:
            add("long_opening", f"The opening runs {timeline[0]['end']} s.", 1)
        if opening["title_match"]["status"] == "mismatch":
            add("title_mismatch", opening["title_match"]["why"], 1)
    if not by["plan"]:
        add("missing_plan", "No beat says what the video will do.", level="error")
    elif timeline[by["plan"][0][0] - 1]["end"] > PLAN_BY:
        add("late_plan", f"The plan ends at {timeline[by['plan'][0][0] - 1]['end']} s; aim for {PLAN_BY:g} s.", by["plan"][0][0])
    if not by["payoff"]:
        add("missing_payoff", "The promise is never delivered in a marked beat.", level="error")
    else:
        # The promise is compared with the payoff only; a subject word is required, not identical wording.
        goal = set(content_words(f"{s.get('promise') or hook}", lang))
        got = set(content_words(" ".join(b.get("spoken", "") for _, b in by["payoff"]), lang))
        if goal and not goal & got:
            add("payoff_mismatch", "The payoff does not mention the subject that was promised.", by["payoff"][0][0])
    if not by["close"]:
        add("missing_close", "No closing request.")
    elif len(by["close"]) > 1:
        add("several_closings", f"{len(by['close'])} closing beats; ask for one thing.", by["close"][1][0])
    known = set().union(*(figures(str(c.get("text", ""))) for c in s.get("claims") or [] if c.get("status") in ("user", "source", "computed")), set())
    unknown = sorted(figures(said) - known)
    if unknown:
        add("unsupported_figure", f"Figure(s) without a recorded source: {', '.join(unknown)}.")
    for p in find_avoided(said, avoid):
        add("avoided_phrase", f"The creator avoids “{p}”.", level="error")
    target = s.get("target_seconds")
    if target and abs(clock - target) > 0.15 * target:
        add("off_target", f"Runtime is {clock:.0f} s; the target is {target:g} s (tolerance 15%).")
    return {"ready": not any(i["level"] == "error" for i in issues), "issues": issues, "language": lang, "opening": opening,
            "runtime": {"total": round(clock), "speech": round(speech), "pauses": round(pauses), "demonstrations": round(demos),
                        "rate": rate, "unit": "syllables per minute" if lang == "vi" else "words per minute"},
            "timeline": timeline, "claims": s.get("claims") or []}
