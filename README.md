# Analyze FIT Files

[![Tests](https://github.com/BigBigBigLeo/analyze-fit-files/actions/workflows/tests.yml/badge.svg)](https://github.com/BigBigBigLeo/analyze-fit-files/actions/workflows/tests.yml)
[![GitHub release](https://img.shields.io/github/v/release/BigBigBigLeo/analyze-fit-files)](https://github.com/BigBigBigLeo/analyze-fit-files/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

An open-source [Agent Skills](https://agentskills.io/) package and standalone CLI for decoding, summarizing, and reconciling Garmin FIT fitness files.

Use it with **Codex**, **Claude Code**, **ChatGPT**, **claude.ai**, **Google Antigravity**, or directly from Python. It is especially useful for Garmin, Zepp, Amazfit, phone/watch duplicate recordings, cross-midnight workouts, and multi-file fitness summaries.

## Why This Exists

FIT exports are compact but awkward to inspect. The same workout may also appear twice when a phone and wearable record it together. This tool produces compact JSON and Markdown while preserving where every merged metric came from.

## Features

- Uses Garmin's official Python FIT SDK.
- Supports activity and non-activity FIT file types.
- Handles multiple sessions, laps, records, events, and developer fields.
- Detects byte-identical and semantic duplicates.
- Reconciles compatible phone/watch recordings with per-metric provenance.
- Assigns cross-midnight activities to their local start date.
- Keeps elapsed, timer, and moving durations distinct.
- Flags cloud placeholders, corrupt data, and likely unclosed recordings.
- Never renames, repairs, deletes, or overwrites source FIT files.

## Quick Start

### Standalone CLI

```shell
git clone https://github.com/BigBigBigLeo/analyze-fit-files.git
cd analyze-fit-files
python -m pip install -r requirements.txt
python scripts/analyze_fit_files.py activity.fit --pretty
```

Analyze a directory and write compact JSON and Markdown reports:

```shell
python scripts/analyze_fit_files.py C:/workouts --timezone Europe/Berlin \
  --output fit-report.json --markdown fit-summary.md
```

Run `python scripts/analyze_fit_files.py --help` for all options. Use `--expanded` only when raw decoded messages are required.

### Agent Skill

| Surface | Installation |
| --- | --- |
| Codex | Clone into `~/.codex/skills/analyze-fit-files` |
| Claude Code | Clone into `~/.claude/skills/analyze-fit-files` |
| Google Antigravity | Clone into `.agents/skills/analyze-fit-files` or its global skills directory |
| ChatGPT | Upload the release ZIP from the Skills page when Skills are available for the account |
| claude.ai | Upload the release ZIP in Settings > Features when custom Skills and code execution are available |

After a local installation, install the Python dependency from the Skill directory:

```shell
python -m pip install -r requirements.txt
```

See the [platform installation guide](docs/platform-installation.md) for exact paths, hosted-runtime limitations, updates, and uninstall instructions.

## Output

The compact report includes:

- decoded file inventory and parse status;
- normalized source sessions;
- duplicate and overlap groups;
- reconciled activities with metric provenance;
- warnings and deduplicated totals.

See the [output schema](docs/output-schema.md) for field definitions and reconciliation rules.

## Requirements

- Python 3.11+
- `garmin-fit-sdk`
- `tzdata` for reliable IANA timezone handling on Windows
- Windows, macOS, or Linux

OneDrive placeholder detection is Windows-specific. Hosted ChatGPT or Claude environments may not provide or permit installation of `garmin-fit-sdk`; local Codex, Claude Code, Antigravity, and standalone CLI use are the most reliable options.

## Privacy

FIT files can contain health and precise location data. Processing is local when you use the CLI or a local coding agent. This repository contains no personal FIT files or generated reports. Review reports before sharing them.

## Contributing

Bug reports, anonymized edge cases, and pull requests are welcome. Do not attach FIT files containing private routes or health data unless they have been deliberately sanitized.

## License

[MIT](LICENSE)
