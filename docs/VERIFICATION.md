# Verifying version 0.1.0

Use a clean checkout or an extracted source archive. Follow the [development setup](../CONTRIBUTING.md) for pytest and optional image tests. The Python commands below run at the project root.

## Core tools

```sh
python -I -S scripts/ama.py tools
python -m pytest -q
python scripts/ama.py retention examples/retention.csv --transcript examples/tea.srt --duration 90
```

The first command runs without loading installed site packages. The test suite runs every [starter command](RECIPES.md) against the bundled files. For the last command, inspect `data.drops[0]`. The tea example should return the interval 40 to 45 seconds, a drop of 18 percentage points and the caption containing “tìm quán”.

## Optional integrations

These checks need the corresponding CLIs. Plugin installation changes your local Claude Code settings. Only run the installation steps from the README if you want to install the plugin.

```sh
claude plugin validate .claude-plugin/marketplace.json --strict
claude plugin validate .claude-plugin/plugin.json --profile directory --strict
claude plugin validate skills --strict
python scripts/verify_codex.py
```

The Codex check builds a temporary project, asks the local Codex app server to list skills and verifies the 11 enabled names. It creates no model conversation. The Claude Code checks validate manifests and skill conventions. Neither test evaluates model responses, submits a plugin for review or certifies an integration.

## Reference environment

The initial checks used Linux, Python 3.12.16, Claude Code 2.1.357 and Codex CLI 0.172.0-alpha.2. Python tests used a separate environment. Local plugin installation and skill discovery used a disposable home directory with external network access blocked. No account or paid model call was used for these checks.

The [18-second walkthrough](demo.mp4) visualizes the included data and CLI results. It is a silent illustration. The [English chart](retention.svg) and [Vietnamese chart](retention-vi.svg) show the same data.
