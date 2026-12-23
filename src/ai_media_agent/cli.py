"""One command per tool. Always prints one JSON envelope in UTF-8. Exit 0 ok, 1 problem with the content, 2 wrong usage."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__
from .core import AmaError, envelope, parse_json, read_json, read_text


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise AmaError("usage", message, f"Run: ama {self.prog.split(' ', 1)[-1]} --help" if " " in self.prog else "Run: ama --help")


def _json(path):
    if path != "-":
        return read_json(path)
    try:
        return parse_json(sys.stdin.buffer.read().decode("utf-8-sig"), "stdin")
    except UnicodeDecodeError:
        raise AmaError("encoding", "Send UTF-8 JSON on stdin.") from None


def _range(raw: str):
    try:
        a, b = raw.split("-")
        return float(a), float(b)
    except ValueError:
        raise AmaError("usage", f"{raw!r} is not a range such as 12.5-20.") from None


def _avoid(args) -> list[str]:
    return list(getattr(args, "avoid", None) or [])


def _avoided(text: str, avoid: list[str]) -> list[dict]:
    from .script import find_avoided
    return [{"level": "error", "code": "avoided_phrase", "message": f"The creator avoids “{p}”."} for p in find_avoided(text, avoid)]


def _voice(args, text: str) -> list[dict]:
    return _avoided(text, _avoid(args))


def _transcript(args):
    from .transcript import load_transcript
    t = load_transcript(args.file)
    if args.language:
        t.language = args.language
    return t


def hook(a):
    from .hook import clean_candidates, rank
    if a.text is None and a.file is None:
        raise AmaError("usage", "Give --text or a file with one opening per line.")
    if a.text is not None and not a.text.strip():
        raise AmaError("empty_input", "The opening line is empty.")
    rate = a.rate
    rows = rank([a.text] if a.text else clean_candidates(read_text(a.file)), a.title, rate)
    for r in rows:
        r["issues"] = _voice(a, r["text"])
    return {"ranked": rows}, not any(r["issues"] for r in rows)


def patterns(a):
    from .core import knowledge
    from .patterns import classify
    if a.text:
        return {"text": a.text, "patterns": classify(a.text)}
    return {"patterns": [{k: v for k, v in p.items() if k not in ("signals", "near_misses")} for p in knowledge("patterns")["patterns"]]}


def package(a):
    from .package import check, check_image, load_pairs, rank
    if a.image:
        return check_image(a.image)
    content = read_text(a.content) if a.content else None
    if a.file:
        rows = rank(load_pairs(a.file), content=content, max_thumb_words=a.max_thumb_words)
        avoid = _avoid(a)
        for r in rows:
            r["issues"] += _avoided(f"{r['title']} {r['thumbnail']['text'] if r['thumbnail'] else ''}", avoid)
        hit = [any(i["code"] == "avoided_phrase" for i in r["issues"]) for r in rows]
        for r, h in zip(rows, hit):
            if h:
                r["score"], r["verdict"] = 0, "blocked"
        return {"ranked": [r for r, h in sorted(zip(rows, hit), key=lambda x: x[1])]}, not any(hit)
    if a.title is None:
        raise AmaError("usage", "Give --title, --file or --image.")
    r = check(a.title, a.thumbnail, content, a.max_thumb_words)
    voice = _voice(a, f"{a.title} {a.thumbnail}")
    if voice:
        r["issues"] += voice
        r["score"], r["verdict"] = 0, "blocked"
    return r, r["verdict"] != "blocked" and not any(i["level"] == "error" for i in r["issues"])


def edit(a):
    from .edit import analyse
    result = analyse(_transcript(a), a.duration, a.gap, a.breath, protect=[_range(r) for r in a.protect or []])
    if a.summary:
        result["cut_count"] = len(result.pop("cuts"))
    return result


def retention(a):
    from .retention import analyse, load_curve
    curve = load_curve(a.file, a.unit, a.duration, tuple(a.columns) if a.columns else None)
    if a.transcript:
        from .transcript import load_transcript
        return analyse(curve, load_transcript(a.transcript))
    return analyse(curve)


def chapters(a):
    from .chapters import parse_list, segment, validate
    if a.validate:
        r = validate(parse_list(read_text(a.file)), a.duration)
        return r, r["ready"]
    return segment(_transcript(a), a.count, a.duration)


def viral(a):
    from .viral import load_records, rank_outliers
    return rank_outliers(load_records(a.file, a.locale), a.min_multiple, a.min_sample, a.min_age_days, a.top)


def shorts(a):
    from .shorts import check_text, find
    if a.spoken is not None:
        return check_text(a.spoken, a.screen or "")
    if not a.file:
        raise AmaError("usage", "Give a transcript, or --spoken with --screen.")
    return find(_transcript(a), a.min_seconds, a.max_seconds, a.count)


def seo(a):
    from .seo import check
    d = _json(a.file)
    if not isinstance(d, dict):
        raise AmaError("unknown_shape", "Expected an object with title, description, tags and queries.")
    r = check(d.get("title"), d.get("description"), d.get("tags"), d.get("queries"), d.get("duration"))
    r["issues"] += _voice(a, " ".join([d["title"], d["description"], *(d.get("tags") or [])]))
    r["ready"] = not any(i["level"] == "error" for i in r["issues"])
    return r, r["ready"]


def script(a):
    from .script import check
    data = _json(a.file)
    r = check(data, _avoid(a))
    return r, r["ready"]


def plan(a):
    from . import plan as p
    d = _json(a.file)
    if a.action == "slip":
        if not a.item or not a.day:
            raise AmaError("usage", "slip needs --item and --day.")
        r = p.slip(d, a.item, a.day)
    else:
        r = getattr(p, a.action)(d)
    return r, (r if a.action == "check" else r["check"])["ready"]


def comments(a):
    from .comments import check_replies, triage
    if a.file != "-" and os.path.splitext(a.file)[1].lower() == ".txt":
        rows = [ln for ln in read_text(a.file).splitlines() if ln.strip()]
    else:
        rows = _json(a.file)
    if a.replies:
        r = check_replies(rows, a.emoji, a.max_words, _avoid(a))
        return r, r["ready"]
    return triage(rows)


def audit(a):
    from . import audit as u
    d = _json(a.file)
    if not isinstance(d, dict):
        raise AmaError("unknown_shape", "Expected an object with titles, dates, have and findings.")
    for field, kind in (("titles", str), ("dates", str), ("findings", dict)):
        values = d.get(field, [])
        if not isinstance(values, list) or not all(isinstance(v, kind) for v in values):
            raise AmaError("unknown_shape", f"Supply a list of valid {field}.")
    out = {"coverage": u.coverage(d.get("have") or {"titles": len(d.get("titles") or []), "dates": len(d.get("dates") or [])})}
    for key, fn in (("titles", u.titles), ("dates", u.rhythm), ("findings", u.prioritise)):
        if d.get(key):
            out[{"dates": "rhythm", "findings": "priority"}.get(key, key)] = fn(d[key])
    return out


def tools(a):
    return {"tools": sorted(COMMANDS), "version": __version__}


COMMANDS = {f.__name__: f for f in (hook, patterns, package, edit, retention, chapters, viral, shorts, seo, script, plan, comments, audit, tools)}


def _build(selected=None) -> _Parser:
    root = _Parser(prog="ama", description="AI Media Agent Community tools")
    root.add_argument("--plain", action="store_true", help="readable text output, accepted anywhere")
    root.add_argument("--version", action="version", version=__version__)
    sub = root.add_subparsers(dest="command", required=True, parser_class=_Parser)

    def cmd(name, text):
        if selected is None or selected == name:
            return sub.add_parser(name, help=text, description=text)
        return None

    def speech(p):
        p.add_argument("file", help="transcript: .srt, .vtt or .json")
        p.add_argument("--language", choices=("en", "vi"))
        p.add_argument("--duration", type=float, help="true media duration in seconds")

    def voice(p):
        p.add_argument("--avoid", action="append", help="phrase that must not appear")

    if p := cmd("hook", "Evaluate opening lines"):
        p.add_argument("file", nargs="?", help="one candidate per line")
        p.add_argument("--text")
        p.add_argument("--title")
        p.add_argument("--rate", type=float, help="measured words (Vietnamese: syllables) per minute")
        voice(p)
    if p := cmd("patterns", "List opening patterns or label one line"):
        p.add_argument("--text")
    if p := cmd("package", "Check titles with thumbnails"):
        p.add_argument("--title")
        p.add_argument("--thumbnail", default="")
        p.add_argument("--file", help="title<TAB>thumbnail text per line")
        p.add_argument("--content", help="script or transcript text used to check claims")
        p.add_argument("--max-thumb-words", type=int)
        p.add_argument("--image", help="measure a thumbnail image")
        voice(p)
    if p := cmd("edit", "Propose cuts"):
        speech(p)
        p.add_argument("--summary", action="store_true", help="show totals and count without individual cuts")
        p.add_argument("--gap", type=float, default=0.5)
        p.add_argument("--breath", type=float, default=0.15)
        p.add_argument("--protect", action="append", metavar="START-END")
    if p := cmd("retention", "Analyse a retention export"):
        p.add_argument("file")
        p.add_argument("--unit", choices=("seconds", "clock", "percent", "ratio"))
        p.add_argument("--duration", type=float)
        p.add_argument("--transcript")
        p.add_argument("--columns", nargs=2, metavar=("POSITION", "RETENTION"))
    if p := cmd("chapters", "Create or validate chapters"):
        speech(p)
        p.add_argument("--count", type=int, default=7, help="most chapters wanted")
        p.add_argument("--validate", action="store_true", help="the file is a chapter list")
    if p := cmd("viral", "Find channel-relative outliers"):
        p.add_argument("file")
        p.add_argument("--locale", choices=("en", "vi"), help="how 316.000 is read")
        p.add_argument("--min-multiple", type=float, default=1.8)
        p.add_argument("--min-sample", type=int, default=5)
        p.add_argument("--min-age-days", type=int, default=7)
        p.add_argument("--top", type=int, default=5)
    if p := cmd("shorts", "Shortlist standalone moments"):
        p.add_argument("file", nargs="?")
        p.add_argument("--language", choices=("en", "vi"))
        p.add_argument("--min-seconds", type=float, default=20)
        p.add_argument("--max-seconds", type=float, default=55)
        p.add_argument("--count", type=int, default=5)
        p.add_argument("--spoken")
        p.add_argument("--screen")
    for name, text in (("seo", "Check description, tags and queries"), ("script", "Check a structured script")):
        if p := cmd(name, text):
            p.add_argument("file", help="JSON file or - for stdin")
            voice(p)
    if p := cmd("plan", "Check, fit or reschedule a plan"):
        p.add_argument("action", choices=("check", "fit", "slip"))
        p.add_argument("file")
        p.add_argument("--item")
        p.add_argument("--day")
    if p := cmd("comments", "Sort comments, or check drafted replies"):
        p.add_argument("file", help=".json, .txt with one comment per line, or -")
        p.add_argument("--replies", action="store_true", help="the file holds [{id, reply}]")
        p.add_argument("--emoji", action="store_true", help="the creator does use emoji")
        p.add_argument("--max-words", type=int)
        voice(p)
    if p := cmd("audit", "Measure titles, rhythm, coverage and priority"):
        p.add_argument("file")
    cmd("tools", "List tools")
    return root


def _lines(value, depth=0):
    pad = "  " * depth
    if isinstance(value, dict):
        for k, v in value.items():
            if v is None or v == [] or v == {} or v == "":
                continue
            label = str(k).replace("_", " ")
            if isinstance(v, (dict, list)):
                yield f"{pad}{label}:"
                yield from _lines(v, depth + 1)
            else:
                yield f"{pad}{label}: {_word(v)}"
    elif isinstance(value, list):
        for v in value:
            if isinstance(v, (dict, list)):
                rows = list(_lines(v, depth + 1))
                if rows:
                    yield f"{pad}- {rows[0].strip()}"
                    yield from rows[1:]
            else:
                yield f"{pad}- {_word(v)}"


def _word(v) -> str:
    return {True: "yes", False: "no"}[v] if isinstance(v, bool) else str(v).replace("_", " ") if isinstance(v, str) and v.isascii() and " " not in v \
        and "/" not in v and "\\" not in v and "." not in v else str(v)


def plain(result: dict) -> str:
    out = [f"Problem: {e['message']}" + (" " + e["hint"] if e.get("hint") else "") for e in result["errors"]]
    warnings = result["warnings"] + list((result["data"] or {}).get("warnings") or [])
    out += [f"Note: {w}" for w in warnings] + [f"Assumed: {w}" for w in result["assumptions"]]
    return "\n".join(out + list(_lines({k: v for k, v in (result["data"] or {}).items() if k not in ("warnings", "assumptions")})))


def main(argv=None) -> int:
    name, code = "ama", 0
    argv = list(sys.argv[1:] if argv is None else argv)
    readable = "--plain" in argv
    argv = [x for x in argv if x != "--plain"]
    try:
        selected = argv[0] if argv and argv[0] in COMMANDS else None
        args = _build(selected).parse_args(argv)
        args.notes, name = [], args.command
        out = COMMANDS[name](args)
        data, ok = out if isinstance(out, tuple) else (out, True)
        result = envelope(name, data, data.get("assumptions"), args.notes, ok)
        code = 0 if ok else 1
    except AmaError as e:
        code = 2 if e.code == "usage" else 1
        result = envelope(name, None, ok=False, errors=[e.as_dict()])
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # a defect in this program; callers still get one readable answer
        if os.environ.get("AMA_DEBUG"):
            raise
        code = 1
        result = envelope(name, None, ok=False, errors=[{"code": "internal", "message": f"Unexpected {type(e).__name__}: {e}",
                                                         "hint": "This is a defect. Set AMA_DEBUG=1 to see where it happened."}])
    sys.stdout.buffer.write(((plain(result) if readable else json.dumps(result, ensure_ascii=False, separators=(",", ":"))) + "\n").encode("utf-8"))
    sys.stdout.flush()
    return code


if __name__ == "__main__":
    sys.exit(main())
