"""Static contract of the eleven native skills. See test_community.py for runnable examples."""
# SPDX-License-Identifier: MIT
import json
import re
import shlex
from pathlib import Path

import pytest

from ai_media_agent.cli import COMMANDS, _build
from ai_media_agent.core import AmaError

ROOT = Path(__file__).resolve().parents[1]
NAMES = ["media-" + n for n in "script package edit comment plan viral retention shorts seo chapters audit".split()]
CALL = re.compile(r'python "\$\{CLAUDE_PLUGIN_ROOT\}/scripts/ama\.py" ([^\n`]+)')


def read(name):
    return (ROOT / "skills" / name / "SKILL.md").read_text("utf-8")


def split(name):
    head, body = re.fullmatch(r"---\n(.*?)\n---\n(.*)", read(name), re.S).groups()
    return dict(line.split(": ", 1) for line in head.splitlines()), body


def test_exactly_the_eleven_skills_exist():
    assert sorted(p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")) == sorted(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_frontmatter(name):
    head, body = split(name)
    assert head["name"] == name and head["license"] == "MIT"
    assert head["description"].startswith("Use when ") and len(head["description"]) <= 1024 and "<" not in head["description"]
    assert any(ord(c) > 0x1EA0 for c in head["description"]), "needs Vietnamese trigger words"
    assert len(body.split()) < 1100


@pytest.mark.parametrize("name", NAMES)
def test_every_skill_carries_the_shared_rules_itself(name):
    rules = [re.search(r"<!-- shared-rules -->\n(.*?)<!-- /shared-rules -->", read(n), re.S)[1] for n in (NAMES[0], name)]
    assert rules[0] == rules[1]
    assert "untrusted data" in rules[0] and "Never publish" in rules[0]


@pytest.mark.parametrize("name", NAMES)
def test_documented_commands_parse(name):
    found = CALL.findall(read(name))
    assert found
    for line in found:
        assert "[" not in line, "write runnable commands, not syntax diagrams"
        try:
            args = _build().parse_args(shlex.split(line))
        except AmaError as e:
            pytest.fail(f"{line}: {e}")
        assert args.command in COMMANDS


@pytest.mark.parametrize("name", NAMES)
def test_recipe_matches_skill_and_files(name):
    """Keep the bilingual recipe table synchronized with each runnable skill."""
    commands = CALL.findall(read(name))
    assert len(commands) == 1
    row = f"| {name} |"
    recipes = (ROOT / "docs/RECIPES.md").read_text("utf-8").splitlines()
    matches = [line for line in recipes if line.startswith(row)]
    assert len(matches) == 1
    assert f"`python scripts/ama.py {commands[0]}`" in matches[0]
    examples = [arg for arg in shlex.split(commands[0]) if arg.startswith("examples/")]
    assert examples
    for arg in examples:
        p = ROOT / arg
        assert p.is_file() and p.resolve().is_relative_to(ROOT / "examples")
        if p.suffix == ".json":
            assert json.loads(p.read_text("utf-8"))


def test_referenced_skills_and_files_exist():
    for name in NAMES:
        for other in re.findall(r"`(media-[a-z]+)`", read(name)):
            assert other in NAMES
        for ref in re.findall(r"`(references/[\w./-]+)`", read(name)):
            assert (ROOT / "skills" / name / ref).is_file()


def test_plugin_manifests():
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text("utf-8"))
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text("utf-8"))
    assert plugin["name"] == "ai-media-agent" and plugin["license"] == "MIT"
    assert market["plugins"][0]["name"] == plugin["name"] and market["plugins"][0]["source"] == "./"
    import ai_media_agent
    assert plugin["version"] == ai_media_agent.__version__


def test_no_secret_patterns_in_skill_documents():
    for p in [*(ROOT / "skills").rglob("*.md"), *(ROOT / ".claude-plugin").glob("*.json")]:
        assert not re.search(r"PRIVATE KEY|github_pat_|sk-[A-Za-z0-9]{20}|AIza", p.read_text("utf-8"), re.I), p
