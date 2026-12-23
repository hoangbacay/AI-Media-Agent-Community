"""Discover the exported skills in a temporary project, without a model turn."""

# SPDX-License-Identifier: MIT
import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from export_skills import NAMES, export


def verify(folder):
    project = folder / "sample"
    bundle = project / ".agents" / "skills"
    home = folder / "codex-home"
    home.mkdir()
    export("codex", bundle)
    codex = shutil.which("codex")
    if not codex:
        raise RuntimeError("Codex CLI required for the native discovery test.")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("CODEX", "OPENAI", "ANTHROPIC"))
    }
    env.update(CODEX_HOME=str(home), HOME=str(folder), USERPROFILE=str(folder))
    inbox = queue.Queue()
    with subprocess.Popen(
        [codex, "app-server"],
        cwd=project,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        encoding="utf8",
    ) as proc:

        def reader():
            for line in proc.stdout:
                inbox.put(json.loads(line))
            inbox.put(None)

        def send(method, params, number=None):
            msg = {"method": method, "params": params}
            if number is not None:
                msg["id"] = number
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
            while number is not None:
                reply = inbox.get(timeout=30)
                if reply is None:
                    raise RuntimeError("Codex app-server closed before discovery.")
                if reply.get("id") == number:
                    if "error" in reply:
                        raise RuntimeError(
                            f"{method} failed with {reply['error'].get('code')}"
                        )
                    return reply["result"]

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        try:
            send(
                "initialize",
                {"clientInfo": {"name": "ai_media_agent_test", "version": "0.1.0"}},
                1,
            )
            send("initialized", {})
            result = send(
                "skills/list", {"cwds": [str(project)], "forceReload": True}, 2
            )
            expected = {"media-" + n for n in NAMES}
            found = {
                s["name"]
                for item in result["data"]
                for s in item["skills"]
                if s.get("enabled", True)
                and Path(s["path"]).resolve().is_relative_to(bundle.resolve())
            }
            errors = sum(len(d["errors"]) for d in result["data"])
            print(
                json.dumps(
                    {
                        "found": sorted(found),
                        "errors": errors,
                        "expected": len(expected),
                    }
                )
            )
            if errors or expected != found:
                raise RuntimeError("The exported set failed native discovery.")
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=5)
            thread.join(timeout=3)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ama-native-") as tmp:
        verify(Path(tmp))
