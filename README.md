# AI Media Agent Community

[Tiếng Việt](README.vi.md) · [18-second demo](docs/demo.mp4) · [All 11 examples](docs/RECIPES.md) · [Test the release](docs/VERIFICATION.md) · [MIT](LICENSE)

**Which sentence was playing when viewers left?** Match a retention CSV to subtitles on your own computer. Use the same tools to check a script, review titles and plan cuts in English or Vietnamese.

![Retention in a fictional 90-second video. From 40 to 45 seconds the audience falls from 78% to 60%.](docs/retention.svg)

## Try it in a terminal

Download and extract this project or clone it. Open a terminal in the folder containing this README. Use Python 3.11 or newer. On Windows, replace `python` with `py -3` if needed. On macOS or Linux you may need `python3`.

```sh
python scripts/ama.py retention examples/retention.csv --transcript examples/tea.srt --duration 90 --plain
```

The [sample subtitles](examples/tea.srt) describe photographing a glass of peach tea. The [fictional curve](examples/retention.csv) falls **18 percentage points** at 00:40–00:45. The presenter pauses the lighting demonstration to tell a story about finding the café.

An edit to try is to show the lighting result first, then tell the story. The chart locates the change. It cannot establish why people left. Compare the next cut with the same interval before drawing a conclusion.

Generate a chart, find a potential short and propose chapters from the same sample.

```sh
python scripts/chart.py examples/retention.csv my-chart.svg --duration 90
python scripts/ama.py shorts examples/tea.srt --count 3 --plain
python scripts/ama.py chapters examples/tea.srt --duration 90 --count 4 --plain
```

The chart command needs a new filename. Use `--lang vi` for Vietnamese labels. Analysis commands write JSON to standard output by default. Use `--plain` for text and `--help` for input options. See the [input notes and sample commands](docs/RECIPES.md) before trying your own data.

For timed drops and rises, `said` shows the intersecting captions. `caption_coverage_pct` measures how much of the interval has captions, counting overlaps once. Low coverage can mean silence or missing subtitles. Use `caption_gaps` to jump to each uncovered interval in seconds.

When all matching cues have word timestamps, `timed_words` lists just the words overlapping the event with their original times. An empty list means no timed word overlapped.

## Use the skills

These eleven guides pair local measurements with questions a human editor can investigate.

| Stage | Skill names |
| --- | --- |
| Plan and write | `media-plan`, `media-script`, `media-package` |
| Edit | `media-edit`, `media-chapters`, `media-shorts` |
| Publish preparation and feedback | `media-seo`, `media-comment` |
| Review results | `media-retention`, `media-viral`, `media-audit` |

### Claude Code

For one session, run `claude --plugin-dir .` from the extracted folder. For a reusable installation, keep the folder in place and run these commands from it.

```sh
claude plugin marketplace add ./
claude plugin install ai-media-agent@ai-media-community
```

Start a fresh Claude Code session. Try `/ai-media-agent:media-retention` and ask it to run the bundled tea example, quote the line around the largest drop and suggest one edit. The bundled examples run with Python on your machine.

### Codex

```sh
python scripts/export_skills.py codex dist/codex
```

Copy the desired `media-*` folders from `dist/codex/` into the working project's `.agents/skills/` directory. Keep each folder intact. Each includes its own Python tools, examples and license. Start Codex there and try `$media-retention`. To export again choose a new target directory. The exporter refuses to overwrite existing directories.

## Data and limits

- The core Python tools work offline, with no model, API key, social account or third-party packages. The optional thumbnail image check uses Pillow. To install the `ama` command with this feature in a virtual environment, run `python -m pip install ".[image]"`.
- Claude Code and Codex are optional. Their own permissions, billing and data policies apply. They can send prompts, file contents or results to a model. Use the Python commands alone for sensitive material.
- Editorial scores and outlier rules are heuristics. Review recommendations against the footage. The tools do not edit media, connect to channels or post replies.
- Examples are synthetic. Keep personal analytics and transcripts outside the checkout. See [security and privacy](SECURITY.md).

## Help improve the tools

A failing caption, ambiguous CSV header or mistranslated Vietnamese phrase makes a useful report. [Contribute a small, anonymized example](CONTRIBUTING.md) with the output you expected. See [credits and dependencies](THIRD_PARTY_NOTICES.md).
