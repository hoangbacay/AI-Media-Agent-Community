"""Exercise generated standalone skills outside the checkout and without site packages."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ai_media_agent import __version__

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("host", ["codex", "claude"])
def test_portable_tools(tmp_path, host):
    folder = tmp_path / "Kỹ năng riêng"
    command = [sys.executable, "-I", str(ROOT / "scripts/export_skills.py"), host, str(folder)]
    result = subprocess.run(command, cwd=tmp_path, capture_output=True)
    assert result.returncode == 0, result.stderr
    skills = sorted(folder.glob("media-*/SKILL.md"))
    assert len(skills) == 11
    for skill in skills:
        text = skill.read_text("utf8")
        assert "CLAUDE_PLUGIN_ROOT" not in text
        assert ("CLAUDE_SKILL_DIR" in text) == (host == "claude")
        assert "scripts/ama.py" in text and __version__ in text
        assert (skill.parent / "LICENSE").is_file()
        assert (skill.parent / "THIRD_PARTY_NOTICES.md").is_file()
        assert not list(skill.parent.rglob("*.db"))
        entry = skill.parent / "scripts" / "ama.py"
        proc = subprocess.run([sys.executable, "-I", "-S", str(entry), "patterns"], cwd=tmp_path, capture_output=True)
        assert proc.returncode == 0 and json.loads(proc.stdout)["data"]["patterns"]
    skills[0].write_text("mine", "utf8")
    assert subprocess.run(command, cwd=tmp_path, capture_output=True).returncode != 0
    assert skills[0].read_text("utf8") == "mine"
