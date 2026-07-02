# Analyze FIT Files

A reusable Codex skill and Python CLI for decoding, summarizing, and reconciling FIT files.

## Features

- Uses Garmin's official Python FIT SDK.
- Supports activity and non-activity FIT file types.
- Handles multiple sessions, laps, records, events, and developer fields.
- Detects exact and semantic duplicates.
- Merges compatible phone/watch recordings with per-metric provenance.
- Assigns cross-midnight activities to their local start date.
- Flags cloud placeholders and likely unclosed recordings.
- Never modifies source FIT files.

## Install

```powershell
git clone https://github.com/BigBigBigLeo/analyze-fit-files.git "$HOME/.codex/skills/analyze-fit-files"
python -m pip install -r "$HOME/.codex/skills/analyze-fit-files/requirements.txt"
```

## Use

Analyze files or a directory:

```powershell
python scripts/analyze_fit_files.py activity.fit --pretty
python scripts/analyze_fit_files.py C:/workouts --timezone Europe/Berlin --pretty
```

Write compact JSON and Markdown reports:

```powershell
python scripts/analyze_fit_files.py *.fit --output fit-report.json --markdown fit-summary.md
```

Use `--expanded` only when raw decoded messages are required; the output can be large.

See [output schema](docs/output-schema.md) for report fields and reconciliation rules.

## Requirements

- Python 3.11+
- `garmin-fit-sdk`
- Windows, macOS, or Linux. OneDrive placeholder detection is Windows-specific.

## Privacy

FIT files can contain health and location data. This repository contains no personal FIT files or generated reports. Review output before sharing it.

## License

[MIT](LICENSE)

