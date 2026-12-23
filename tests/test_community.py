"""Community edition contracts for every starter example and the published boundary."""

import json
from pathlib import Path
import shlex
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "script": "script examples/script.json",
    "package": "package --file examples/titles.tsv",
    "edit": "edit examples/tea.srt --duration 90 --summary",
    "comment": "comments examples/comments.txt",
    "plan": "plan check examples/plan.json",
    "viral": "viral examples/videos.json",
    "retention": "retention examples/retention.csv --transcript examples/tea.srt",
    "shorts": "shorts examples/tea.srt --count 3",
    "seo": "seo examples/seo.json",
    "chapters": "chapters examples/tea.srt --duration 90 --count 4",
    "audit": "audit examples/channel.json",
}


def run(*args):
    return subprocess.run(
        [sys.executable, "-I", "-S", "scripts/ama.py", *args],
        cwd=ROOT,
        capture_output=True,
        timeout=15,
        encoding="utf-8",
    )


@pytest.mark.parametrize("skill,call", CASES.items())
def test_community_examples(skill, call):
    original = {p: p.read_bytes() for p in (ROOT / "examples").iterdir() if p.is_file()}
    r = run(*shlex.split(call))
    assert r.returncode == 0, (r.stdout, r.stderr)
    result = json.loads(r.stdout)
    assert result["tool"] == call.split()[0] and result["ok"] and result["data"]
    assert call in (ROOT / "skills" / ("media-" + skill) / "SKILL.md").read_text("utf8")
    assert original == {
        p: p.read_bytes() for p in (ROOT / "examples").iterdir() if p.is_file()
    }


def test_community_scope():
    command_names = set(json.loads(run("tools").stdout)["data"]["tools"])
    assert command_names == {c.split()[0] for c in CASES.values()} | {
        "patterns",
        "hook",
        "tools",
    }
    assert run("youtube").returncode == 2
    assert run("edit", "examples/tea.srt", "--media", "input.mp4").returncode == 2


def test_retention_measured_example():
    data = json.loads(run(*shlex.split(CASES["retention"])).stdout)["data"]
    assert data["axis"] == "seconds"
    d = data["drops"][0]
    assert d["drop"] == 18 and (d["start"], d["end"]) == (40, 45)
    assert "quán" in d["said"].lower()


def test_charts_do_not_overwrite(tmp_path):
    dst = tmp_path / "my-chart.svg"
    args = [
        sys.executable,
        "-I",
        "-S",
        "scripts/chart.py",
        "examples/retention.csv",
        str(dst),
    ]
    out = subprocess.run(args, cwd=ROOT, capture_output=True)
    assert out.returncode == 0, out.stderr
    assert "18" in dst.read_text("utf8")
    dst.write_text("do not replace", encoding="utf8")
    assert subprocess.run(args, cwd=ROOT, capture_output=True).returncode != 0
    assert dst.read_text("utf8") == "do not replace"
