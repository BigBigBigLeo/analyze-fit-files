from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, TimeoutError as FutureTimeoutError
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, median
from typing import Any
from zoneinfo import ZoneInfo

try:
    from garmin_fit_sdk import Decoder, Stream
except ImportError:  # pragma: no cover - exercised by CLI environments only
    Decoder = Stream = None


OFFLINE_ATTRIBUTE = 0x1000
RECALL_ON_OPEN_ATTRIBUTE = 0x40000
RECALL_ON_DATA_ACCESS_ATTRIBUTE = 0x400000
SUSPICIOUS_CODES = {"likely_unclosed_recording", "invalid_duration"}


def json_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def as_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def as_int(value: Any) -> int | None:
    number = as_float(value)
    return int(round(number)) if number is not None else None


def aware_utc(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def attributes_indicate_offline(attributes: int) -> bool:
    cloud_only = OFFLINE_ATTRIBUTE | RECALL_ON_OPEN_ATTRIBUTE | RECALL_ON_DATA_ACCESS_ATTRIBUTE
    return bool(attributes & cloud_only)


def is_offline_placeholder(path: Path) -> bool:
    stat = path.stat()
    attributes = int(getattr(stat, "st_file_attributes", 0))
    return attributes_indicate_offline(attributes)


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fit_header(path: Path) -> dict[str, Any]:
    with path.open("rb") as stream:
        header = stream.read(14)
    if len(header) < 12 or header[8:12] != b".FIT":
        return {"protocol_version": None, "profile_version": None}
    return {
        "protocol_version": f"{header[1] >> 4}.{header[1] & 0x0F}",
        "profile_version": int.from_bytes(header[2:4], "little") / 100,
    }


def decode_fit(path: Path) -> tuple[dict[str, list[dict]], list[str]]:
    if Decoder is None or Stream is None:
        raise RuntimeError("garmin-fit-sdk is required; install with: python -m pip install garmin-fit-sdk")
    messages, errors = Decoder(Stream.from_file(str(path))).read()
    return messages, [str(error) for error in errors]


def message_inventory(messages: dict[str, list[dict]]) -> dict[str, int]:
    inventory = {}
    for key, values in messages.items():
        name = key[:-6] if key.endswith("_mesgs") else key
        inventory[name] = len(values)
    return dict(sorted(inventory.items()))


def records_for_session(records: list[dict], start: datetime | None, end: datetime | None) -> list[dict]:
    if start is None or end is None:
        return records
    selected = []
    for record in records:
        timestamp = aware_utc(record.get("timestamp"))
        if timestamp is not None and start <= timestamp <= end:
            selected.append(record)
    return selected


def count_present(records: list[dict], fields: tuple[str, ...]) -> int:
    return sum(all(record.get(field) is not None for field in fields) for record in records)


def record_signature(records: list[dict]) -> list[dict]:
    if not records:
        return []
    indexes = sorted({0, len(records) // 2, len(records) - 1})
    signature = []
    for index in indexes:
        record = records[index]
        timestamp = aware_utc(record.get("timestamp"))
        signature.append(
            {
                "timestamp": int(timestamp.timestamp()) if timestamp else None,
                "heart_rate": as_int(record.get("heart_rate")),
                "distance_m": as_float(record.get("distance")),
                "speed_mps": as_float(record.get("enhanced_speed", record.get("speed"))),
            }
        )
    return signature


def infer_initial_active_window(
    records: list[dict], start: datetime, timezone_name: str, bin_seconds: int = 600
) -> dict[str, Any] | None:
    points = []
    start = aware_utc(start)
    if start is None:
        return None
    for record in records:
        timestamp = aware_utc(record.get("timestamp"))
        heart_rate = as_int(record.get("heart_rate"))
        if timestamp is not None and heart_rate is not None and timestamp >= start:
            points.append((timestamp, heart_rate))
    if len(points) < 20:
        return None
    points.sort()
    tail_start = max(0, int(len(points) * 0.7))
    baseline = median(heart_rate for _, heart_rate in points[tail_start:])
    threshold = max(90.0, baseline + 15.0)
    bins: dict[int, list[int]] = {}
    for timestamp, heart_rate in points:
        index = int((timestamp - start).total_seconds() // bin_seconds)
        bins.setdefault(index, []).append(heart_rate)
    active_bins = 0
    while active_bins in bins and mean(bins[active_bins]) >= threshold:
        active_bins += 1
    if active_bins < 2:
        return None
    duration = active_bins * bin_seconds
    end = start + timedelta(seconds=duration)
    active_heart_rates = [heart_rate for timestamp, heart_rate in points if timestamp < end]
    zone = ZoneInfo(timezone_name)
    return {
        "method": "initial_elevated_heart_rate",
        "confidence": "candidate_only",
        "start_local": start.astimezone(zone).isoformat(),
        "end_local": end.astimezone(zone).isoformat(),
        "duration_seconds": duration,
        "avg_hr_bpm": round(mean(active_heart_rates), 1),
        "max_hr_bpm": max(active_heart_rates),
        "resting_baseline_bpm": round(float(baseline), 1),
        "active_threshold_bpm": round(float(threshold), 1),
        "note": "Estimated from the initial sustained heart-rate elevation; do not replace recorded duration without review.",
    }


def device_summary(file_id: dict, device_messages: list[dict]) -> dict[str, Any]:
    creator = next((item for item in device_messages if str(item.get("device_index")) == "creator"), None)
    source = creator or (device_messages[0] if device_messages else {})
    return {
        "manufacturer": source.get("manufacturer", file_id.get("manufacturer")),
        "product": source.get("product", file_id.get("product")),
        "product_name": source.get("product_name", file_id.get("product_name")),
        "serial_number": source.get("serial_number", file_id.get("serial_number")),
        "device_type": source.get("device_type"),
    }


def normalize_session(
    message: dict,
    records: list[dict],
    timezone_name: str,
    source_file: str,
    hash_value: str,
    device: dict,
    index: int,
) -> dict[str, Any]:
    zone = ZoneInfo(timezone_name)
    start = aware_utc(message.get("start_time"))
    end = aware_utc(message.get("timestamp"))
    if start is None and records:
        start = min(filter(None, (aware_utc(item.get("timestamp")) for item in records)), default=None)
    if end is None and records:
        end = max(filter(None, (aware_utc(item.get("timestamp")) for item in records)), default=None)
    selected = records_for_session(records, start, end)
    heart_rates = [as_int(item.get("heart_rate")) for item in selected if item.get("heart_rate") is not None]
    heart_rates = [value for value in heart_rates if value is not None]
    start_local = start.astimezone(zone) if start else None
    end_local = end.astimezone(zone) if end else None
    result = {
        "session_id": f"{source_file}#{index}",
        "source_file": source_file,
        "file_hash": hash_value,
        "session_index": index,
        "start_utc": start.isoformat() if start else None,
        "end_utc": end.isoformat() if end else None,
        "start_local": start_local.isoformat() if start_local else None,
        "end_local": end_local.isoformat() if end_local else None,
        "start_epoch": start.timestamp() if start else None,
        "end_epoch": end.timestamp() if end else None,
        "assigned_date": start_local.date().isoformat() if start_local else None,
        "timezone": timezone_name,
        "sport": str(message.get("sport")) if message.get("sport") is not None else None,
        "sub_sport": str(message.get("sub_sport")) if message.get("sub_sport") is not None else None,
        "elapsed_seconds": as_float(message.get("total_elapsed_time")),
        "timer_seconds": as_float(message.get("total_timer_time")),
        "moving_seconds": as_float(message.get("total_moving_time")),
        "distance_m": as_float(message.get("total_distance")),
        "calories_kcal": as_int(message.get("total_calories")),
        "avg_hr_bpm": as_int(message.get("avg_heart_rate")) or (round(mean(heart_rates)) if heart_rates else None),
        "max_hr_bpm": as_int(message.get("max_heart_rate")) or (max(heart_rates) if heart_rates else None),
        "avg_speed_mps": as_float(message.get("enhanced_avg_speed", message.get("avg_speed"))),
        "max_speed_mps": as_float(message.get("enhanced_max_speed", message.get("max_speed"))),
        "total_ascent_m": as_float(message.get("total_ascent")),
        "total_descent_m": as_float(message.get("total_descent")),
        "avg_cadence": as_float(message.get("avg_cadence")),
        "max_cadence": as_float(message.get("max_cadence")),
        "avg_power_w": as_float(message.get("avg_power")),
        "max_power_w": as_float(message.get("max_power")),
        "record_count": len(selected),
        "heart_rate_record_count": count_present(selected, ("heart_rate",)),
        "gps_record_count": count_present(selected, ("position_lat", "position_long")),
        "cadence_record_count": count_present(selected, ("cadence",)),
        "power_record_count": count_present(selected, ("power",)),
        "record_signature": record_signature(selected),
        "device": device,
        "warnings": [],
    }
    result["warnings"] = detect_anomalies(result)
    result["active_window_candidates"] = []
    if any(warning["code"] == "likely_unclosed_recording" for warning in result["warnings"]):
        candidate = infer_initial_active_window(selected, start, timezone_name) if start else None
        if candidate:
            result["active_window_candidates"].append(candidate)
    return result


def normalize_decoded_file(
    messages: dict[str, list[dict]], source_file: str, hash_value: str, timezone_name: str
) -> dict[str, Any]:
    file_id = (messages.get("file_id_mesgs") or [{}])[0]
    fit_type = str(file_id.get("type")) if file_id.get("type") is not None else "unknown"
    device = device_summary(file_id, messages.get("device_info_mesgs", []))
    sessions = []
    if fit_type == "activity" or messages.get("session_mesgs"):
        records = messages.get("record_mesgs", [])
        for index, item in enumerate(messages.get("session_mesgs", [])):
            sessions.append(
                normalize_session(item, records, timezone_name, source_file, hash_value, device, index)
            )
    return {
        "source_file": source_file,
        "file_hash": hash_value,
        "fit_type": fit_type,
        "message_inventory": message_inventory(messages),
        "device": device,
        "sessions": sessions,
    }


def semantic_fingerprint(item: dict) -> tuple[Any, ...]:
    return (
        item.get("sport"),
        round((item.get("start_epoch") or 0) / 5),
        round((item.get("timer_seconds") or 0) / 5),
        round((item.get("distance_m") or 0) / 25),
        json.dumps(item.get("record_signature", []), sort_keys=True),
    )


def overlap_ratio(left: dict, right: dict) -> float:
    starts = (left.get("start_epoch"), right.get("start_epoch"))
    ends = (left.get("end_epoch"), right.get("end_epoch"))
    if any(value is None for value in starts + ends):
        return 0.0
    intersection = max(0.0, min(ends) - max(starts))
    shorter = min(ends[0] - starts[0], ends[1] - starts[1])
    return intersection / shorter if shorter > 0 else 0.0


def compatible_sports(left: str | None, right: str | None) -> bool:
    if not left or not right or "unknown" in {left, right}:
        return True
    aliases = {
        "walking": {"walking", "hiking"},
        "running": {"running"},
        "cycling": {"cycling", "biking"},
        "fitness_equipment": {"fitness_equipment", "training"},
    }
    for values in aliases.values():
        if left in values and right in values:
            return True
    return left == right


def classify_pair(left: dict, right: dict) -> dict[str, Any]:
    evidence = {"overlap_ratio": round(overlap_ratio(left, right), 4)}
    if left.get("file_hash") and left.get("file_hash") == right.get("file_hash"):
        return {"relation": "exact_duplicate", "evidence": evidence}
    start_delta = abs((left.get("start_epoch") or 0) - (right.get("start_epoch") or 0))
    timer_delta = abs((left.get("timer_seconds") or 0) - (right.get("timer_seconds") or 0))
    distance_delta = abs((left.get("distance_m") or 0) - (right.get("distance_m") or 0))
    same_signature = left.get("record_signature") == right.get("record_signature")
    if (
        compatible_sports(left.get("sport"), right.get("sport"))
        and start_delta <= 5
        and timer_delta <= max(5, 0.01 * max(left.get("timer_seconds") or 0, right.get("timer_seconds") or 0))
        and distance_delta <= max(25, 0.01 * max(left.get("distance_m") or 0, right.get("distance_m") or 0))
        and same_signature
    ):
        evidence.update({"start_delta_seconds": start_delta, "timer_delta_seconds": timer_delta})
        return {"relation": "semantic_duplicate", "evidence": evidence}
    if evidence["overlap_ratio"] >= 0.8 and compatible_sports(left.get("sport"), right.get("sport")):
        return {"relation": "multi_device_overlap", "evidence": evidence}
    return {"relation": "separate", "evidence": evidence}


def metric_source(group: list[dict], metric: str) -> dict | None:
    available = [item for item in group if item.get(metric) is not None]
    if not available:
        return None
    if metric in {"avg_hr_bpm", "max_hr_bpm", "calories_kcal"}:
        return max(available, key=lambda item: (item.get("heart_rate_record_count", 0), item.get("record_count", 0)))
    if metric in {"distance_m", "avg_speed_mps", "max_speed_mps", "total_ascent_m", "total_descent_m"}:
        return max(available, key=lambda item: (item.get("gps_record_count", 0), item.get("record_count", 0)))
    if metric in {"avg_cadence", "max_cadence"}:
        return max(available, key=lambda item: item.get("cadence_record_count", 0))
    if metric in {"avg_power_w", "max_power_w"}:
        return max(available, key=lambda item: item.get("power_record_count", 0))
    return max(available, key=lambda item: item.get("record_count", 0))


def choose_metric_sources(group: list[dict]) -> tuple[dict[str, Any], dict[str, str]]:
    metrics = (
        "elapsed_seconds",
        "timer_seconds",
        "moving_seconds",
        "distance_m",
        "calories_kcal",
        "avg_hr_bpm",
        "max_hr_bpm",
        "avg_speed_mps",
        "max_speed_mps",
        "total_ascent_m",
        "total_descent_m",
        "avg_cadence",
        "max_cadence",
        "avg_power_w",
        "max_power_w",
    )
    values, sources = {}, {}
    for metric in metrics:
        source = metric_source(group, metric)
        values[metric] = source.get(metric) if source else None
        if source:
            sources[metric] = source["source_file"]
    return values, sources


def merge_group(group: list[dict]) -> dict[str, Any]:
    ordered = sorted(group, key=lambda item: (item.get("start_epoch") or 0, item["source_file"]))
    base = dict(ordered[0])
    values, sources = choose_metric_sources(ordered)
    base.update(values)
    base["source_files"] = [item["source_file"] for item in ordered]
    base["session_ids"] = [item["session_id"] for item in ordered]
    base["metric_sources"] = sources
    base["start_utc"] = ordered[0].get("start_utc")
    base["start_local"] = ordered[0].get("start_local", ordered[0].get("start_utc"))
    base["end_utc"] = max((item.get("end_utc") for item in ordered if item.get("end_utc")), default=None)
    base["end_local"] = max((item.get("end_local", item.get("end_utc")) for item in ordered if item.get("end_utc")), default=None)
    base["record_count"] = max(item.get("record_count", 0) for item in ordered)
    base["heart_rate_record_count"] = max(item.get("heart_rate_record_count", 0) for item in ordered)
    base["gps_record_count"] = max(item.get("gps_record_count", 0) for item in ordered)
    base["warnings"] = detect_anomalies(base)
    return base


def reconcile_sessions(sessions: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    count = len(sessions)
    parent = list(range(count))

    def find(value: int) -> int:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    def union(left: int, right: int) -> None:
        a, b = find(left), find(right)
        if a != b:
            parent[b] = a

    duplicates, overlaps = [], []
    for left in range(count):
        for right in range(left + 1, count):
            decision = classify_pair(sessions[left], sessions[right])
            relation = decision["relation"]
            if relation == "separate":
                continue
            item = {
                "relation": relation,
                "session_ids": [sessions[left]["session_id"], sessions[right]["session_id"]],
                "source_files": [sessions[left]["source_file"], sessions[right]["source_file"]],
                "evidence": decision["evidence"],
            }
            (duplicates if "duplicate" in relation else overlaps).append(item)
            union(left, right)
    groups: dict[int, list[dict]] = {}
    for index, item in enumerate(sessions):
        groups.setdefault(find(index), []).append(item)
    activities = [merge_group(group) for _, group in sorted(groups.items())]
    return activities, duplicates, overlaps


def detect_anomalies(item: dict) -> list[dict[str, Any]]:
    warnings = []
    timer = item.get("timer_seconds")
    elapsed = item.get("elapsed_seconds")
    if timer is None or timer <= 0:
        warnings.append({"code": "invalid_duration", "message": "Session has no positive timer duration."})
        return warnings
    sport = item.get("sport")
    avg_hr = item.get("avg_hr_bpm")
    indoor_limit = 6 * 3600
    if sport == "fitness_equipment" and timer > indoor_limit and (avg_hr is None or avg_hr < 100):
        warnings.append(
            {
                "code": "likely_unclosed_recording",
                "message": "Long indoor session with low average heart rate; exclude from totals until reviewed.",
                "timer_seconds": timer,
            }
        )
    elif timer > 36 * 3600:
        warnings.append(
            {
                "code": "unusually_long_session",
                "message": "Session exceeds 36 hours and requires review.",
                "timer_seconds": timer,
            }
        )
    if elapsed is not None and elapsed + 1 < timer:
        warnings.append({"code": "duration_inconsistency", "message": "Timer duration exceeds elapsed duration."})
    return warnings


def calculate_totals(activities: list[dict]) -> dict[str, Any]:
    included, excluded = [], []
    for item in activities:
        codes = {warning.get("code") for warning in item.get("warnings", [])}
        (excluded if codes & SUSPICIOUS_CODES else included).append(item)
    by_date: dict[str, dict[str, Any]] = {}
    for item in included:
        date = item.get("assigned_date") or "unknown"
        bucket = by_date.setdefault(date, {"activity_count": 0, "timer_seconds": 0.0})
        bucket["activity_count"] += 1
        bucket["timer_seconds"] += item.get("timer_seconds") or 0
    for bucket in by_date.values():
        bucket["timer_seconds"] = round(bucket["timer_seconds"], 1)
    return {
        "included_activity_count": len(included),
        "excluded_activity_count": len(excluded),
        "timer_seconds": round(sum(item.get("timer_seconds") or 0 for item in included), 1),
        "by_assigned_date": dict(sorted(by_date.items())),
    }


def analyze_file(path_string: str, timezone_name: str, expanded: bool = False) -> dict[str, Any]:
    path = Path(path_string)
    size = path.stat().st_size
    hash_value = file_hash(path)
    header = fit_header(path)
    messages, errors = decode_fit(path)
    result = normalize_decoded_file(messages, path.name, hash_value, timezone_name)
    result.update({"path": str(path), "size_bytes": size, "status": "ok", **header, "decode_errors": errors})
    if expanded:
        result["messages"] = json_value(messages)
    return result


def expand_paths(inputs: list[str]) -> list[Path]:
    found: list[Path] = []
    for value in inputs:
        path = Path(value).expanduser()
        if path.is_dir():
            found.extend(sorted(path.glob("*.fit")))
        elif any(character in value for character in "*?["):
            found.extend(sorted(Path().glob(value)))
        else:
            found.append(path)
    unique = []
    seen = set()
    for path in found:
        resolved = str(path.resolve())
        if resolved not in seen:
            seen.add(resolved)
            unique.append(path)
    return unique


def analyze_paths(
    paths: list[Path], timezone_name: str = "Europe/Berlin", timeout: float = 30.0, expanded: bool = False
) -> dict[str, Any]:
    files, readable = [], []
    for path in paths:
        if not path.exists():
            files.append({"path": str(path), "source_file": path.name, "status": "missing"})
        elif is_offline_placeholder(path):
            files.append(
                {
                    "path": str(path),
                    "source_file": path.name,
                    "size_bytes": path.stat().st_size,
                    "status": "offline_placeholder",
                    "action": "Hydrate or pin the file locally, then rerun.",
                }
            )
        else:
            readable.append(path)
    if readable:
        with ProcessPoolExecutor(max_workers=min(4, len(readable))) as pool:
            futures = {pool.submit(analyze_file, str(path), timezone_name, expanded): path for path in readable}
            for future, path in list(futures.items()):
                try:
                    files.append(future.result(timeout=timeout))
                except FutureTimeoutError:
                    files.append({"path": str(path), "source_file": path.name, "status": "timeout"})
                except Exception as error:
                    files.append(
                        {"path": str(path), "source_file": path.name, "status": "decode_error", "error": str(error)}
                    )
    files.sort(key=lambda item: (item.get("source_file", ""), item.get("path", "")))
    sessions = [session for item in files if item.get("status") == "ok" for session in item.get("sessions", [])]
    activities, duplicates, overlaps = reconcile_sessions(sessions)
    warnings = [
        {"source_file": item["source_file"], **warning}
        for activity in activities
        for item in [activity]
        for warning in activity.get("warnings", [])
    ]
    warnings.extend(
        {"source_file": item.get("source_file"), "code": item["status"], "message": item.get("error", item.get("action", ""))}
        for item in files
        if item.get("status") != "ok"
    )
    return {
        "schema_version": 1,
        "timezone": timezone_name,
        "files": files,
        "sessions": sessions,
        "duplicate_groups": duplicates,
        "overlap_groups": overlaps,
        "activities": activities,
        "warnings": warnings,
        "totals": calculate_totals(activities),
    }


def render_markdown(report: dict) -> str:
    lines = ["# FIT Analysis", "", f"Unique activities: {len(report['activities'])}", ""]
    lines.append("| Date | Start | Sport | Timer | HR avg/max | Distance | Sources |")
    lines.append("|---|---|---|---:|---:|---:|---|")
    for item in report["activities"]:
        timer = item.get("timer_seconds") or 0
        minutes = f"{int(timer // 60)}:{int(timer % 60):02d}"
        hr = f"{item.get('avg_hr_bpm') or '-'} / {item.get('max_hr_bpm') or '-'}"
        distance = f"{item.get('distance_m'):.0f} m" if item.get("distance_m") is not None else "-"
        start = (item.get("start_local") or "")[11:19]
        lines.append(
            f"| {item.get('assigned_date') or '-'} | {start} | {item.get('sport') or '-'} | {minutes} | {hr} | {distance} | {', '.join(item.get('source_files', []))} |"
        )
    if report["warnings"]:
        lines.extend(["", "## Warnings"])
        for warning in report["warnings"]:
            lines.append(f"- {warning.get('source_file')}: {warning.get('code')} - {warning.get('message', '')}")
    return "\n".join(lines) + "\n"


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Decode, summarize, and reconcile FIT files.")
    result.add_argument("inputs", nargs="+", help="FIT files, directories, or glob patterns")
    result.add_argument("--timezone", default="Europe/Berlin")
    result.add_argument("--timeout", type=float, default=30.0, help="Per-file decode timeout in seconds")
    result.add_argument("--output", type=Path, help="Write JSON report to this path")
    result.add_argument("--markdown", type=Path, help="Write concise Markdown summary to this path")
    result.add_argument("--expanded", action="store_true", help="Include all decoded messages; can be very large")
    result.add_argument("--pretty", action="store_true", help="Pretty-print JSON")
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        ZoneInfo(args.timezone)
    except Exception as error:
        parser().error(f"invalid timezone: {error}")
    paths = expand_paths(args.inputs)
    report = analyze_paths(paths, args.timezone, args.timeout, args.expanded)
    payload = json.dumps(report, ensure_ascii=False, indent=2 if args.pretty else None, default=json_value)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(render_markdown(report), encoding="utf-8")
    return 0 if any(item.get("status") == "ok" for item in report["files"]) else 2


if __name__ == "__main__":
    sys.exit(main())
