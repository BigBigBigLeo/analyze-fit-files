# Output Schema

The default JSON report is intentionally compact.

| Field | Meaning |
|---|---|
| `files` | Decode status, FIT type, device, file hash, and message inventory. |
| `sessions` | Normalized source sessions before reconciliation. |
| `duplicate_groups` | Exact or semantic duplicates with evidence. |
| `overlap_groups` | Compatible overlapping recordings merged as one activity. |
| `activities` | Canonical activities and field-level `metric_sources`. |
| `warnings` | Offline files, decode failures, and suspicious durations. |
| `totals` | Deduplicated timer duration grouped by local start date. |

## Time Rules

- Preserve elapsed, timer, and moving duration separately.
- Use timer duration for normal workout totals.
- Assign cross-midnight sessions to the local date on which they started.
- Exclude likely unclosed recordings from totals until reviewed.

## Reconciliation

- Filenames and equal file sizes do not prove duplication.
- Semantic duplicates require closely matching start time, timer duration, sport, distance, and record signatures.
- Multi-device merging requires compatible sports and at least 80% overlap of the shorter recording.
- Heart rate normally favors the source with better wearable coverage.
- Distance and speed normally favor the source with better GPS coverage.
- Every selected metric retains its source filename in `metric_sources`.

## Status Values

- `ok`: decoded successfully.
- `missing`: input path does not exist.
- `offline_placeholder`: cloud data is not available locally.
- `timeout`: decoding exceeded the per-file limit.
- `decode_error`: invalid, corrupt, or unsupported data.

