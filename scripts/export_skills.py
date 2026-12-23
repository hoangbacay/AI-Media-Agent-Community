"""Build movable skill directories for one host. No install or network access."""

# SPDX-License-Identifier: MIT
import argparse
import tomllib
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = (
    "script package edit comment plan viral retention shorts seo chapters audit".split()
)


def export(host, target):
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"][
        "version"
    ]
    package = ROOT / "src/ai_media_agent"
    runtime = [
        ROOT / name for name in ("LICENSE", "THIRD_PARTY_NOTICES.md", "scripts/ama.py")
    ]
    runtime.extend(
        package / item
        for item in [
            "__init__.py",
            "__main__.py",
            "audit.py",
            "chapters.py",
            "cli.py",
            "comments.py",
            "core.py",
            "edit.py",
            "hook.py",
            "package.py",
            "patterns.py",
            "plan.py",
            "retention.py",
            "script.py",
            "seo.py",
            "shorts.py",
            "text.py",
            "transcript.py",
            "viral.py",
        ]
    )
    runtime.extend(
        package / "knowledge" / name for name in ("patterns.json", "platforms.json")
    )
    runtime.extend(
        ROOT / "examples" / item
        for item in [
            "channel.json",
            "comments.txt",
            "openings.txt",
            "plan.json",
            "retention.csv",
            "script.json",
            "seo.json",
            "tea.srt",
            "titles.tsv",
            "videos.json",
        ]
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staging = Path(tmp)
        for suffix in NAMES:
            name = "media-" + suffix
            folder = staging / name
            for source in runtime:
                dest = folder / source.relative_to(ROOT)
                dest.parent.mkdir(parents=True, exist_ok=True)
                if source.is_symlink() or source.resolve() != source:
                    raise ValueError(f"Unexpected link in runtime: {source.name}")
                shutil.copyfile(source, dest)
            text = (ROOT / "skills" / name / "SKILL.md").read_text("utf8")
            marker = "AI Media Agent Community " + version
            if host == "claude":
                text = text.replace("${CLAUDE_PLUGIN_ROOT}", "${CLAUDE_SKILL_DIR}")
            else:
                text = text.replace("${CLAUDE_PLUGIN_ROOT}/", "").replace(
                    "${CLAUDE_PLUGIN_ROOT}", "the directory containing SKILL.md"
                )
                marker += (
                    ". Resolve scripts/ama.py against the folder containing this SKILL.md. "
                    "Use its quoted absolute path and resolve input files against the caller’s working directory."
                )
            head, body = text.split("\n---\n", 1)
            (folder / "SKILL.md").write_text(
                head + "\n---\n\n" + marker + "\n" + body, encoding="utf8"
            )
        # Only claim an unused destination. Never merge into an existing installation.
        target.mkdir()
        for child in staging.iterdir():
            child.rename(target / child.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=("codex", "claude"))
    parser.add_argument("target", type=Path, help="new directory for all eleven skills")
    args = parser.parse_args()
    try:
        export(args.host, args.target)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
