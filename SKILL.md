---
name: analyze-fit-files
description: Use when reading or analyzing FIT files, Garmin FIT, Zepp exports, workout records, duplicate or overlapping phone/watch activities, cross-midnight sessions, corrupt FIT data, cloud-only FIT placeholders, or multi-file fitness summaries.
---

# Analyze FIT Files

## Overview

Run the bundled analyzer before inspecting FIT messages manually. It uses Garmin's official Python SDK and emits compact normalized JSON with file types, sessions, duplicates, overlaps, merged activities, warnings, provenance, and totals.

## Workflow

1. Confirm `garmin-fit-sdk` is available in the selected Python runtime:

```powershell
python -c "import garmin_fit_sdk"
```

Install only when missing:

```powershell
python -m pip install garmin-fit-sdk
```

2. Run the analyzer on files, directories, or glob patterns:

```powershell
python scripts/analyze_fit_files.py <inputs...> --timezone Europe/Berlin --pretty --output fit-report.json --markdown fit-summary.md
```

3. Read the compact report, especially:

- `files`: FIT type, device, message inventory, parse status.
- `sessions`: source sessions before reconciliation.
- `duplicate_groups`: byte-identical or semantic duplicates.
- `overlap_groups`: compatible multi-device recordings merged once.
- `activities`: canonical activities with field-level `metric_sources`.
- `warnings`: offline placeholders, decode errors, and suspicious durations.
- `totals`: deduplicated timer duration grouped by local start date.

4. Use `--expanded` only when the user requests raw or developer fields. It can produce very large output.

## Interpretation Rules

- Assign cross-midnight activity to its local start date.
- Keep elapsed, timer, and moving durations distinct; use timer duration for ordinary workout totals.
- Do not infer duplicates from filenames or equal sizes.
- Merge only high-overlap, sport-compatible recordings. Preserve both sources and per-metric provenance.
- Prefer wearable heart-rate coverage and GPS-capable distance/route coverage.
- Keep non-overlapping same-day sessions separate.
- Exclude likely unclosed recordings from totals until reviewed; never silently trim ambiguous endurance sessions.
- Never rename, delete, repair, or overwrite source FIT files.

## Cloud Files

On Windows, offline OneDrive placeholders return `offline_placeholder` without opening the data stream. Pin or hydrate the file, then rerun. Do not repeatedly attempt blocking reads.

## References

- Garmin FIT documentation: https://developer.garmin.com/fit/
- Garmin official Python SDK: https://github.com/garmin/fit-python-sdk
- Microsoft placeholder hydration: https://learn.microsoft.com/windows/win32/api/cfapi/nf-cfapi-cfhydrateplaceholder

