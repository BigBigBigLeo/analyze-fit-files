from __future__ import annotations

import importlib.util
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts" / "analyze_fit_files.py"
SPEC = importlib.util.spec_from_file_location("analyze_fit_files", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def session(
    source: str,
    start: str,
    end: str,
    *,
    sport: str = "running",
    timer: float = 1200,
    elapsed: float = 1200,
    distance: float = 3000,
    hr_count: int = 100,
    gps_count: int = 0,
    avg_hr: int | None = 130,
    calories: int | None = 200,
    file_hash: str | None = None,
) -> dict:
    return {
        "session_id": source + "#0",
        "source_file": source,
        "file_hash": file_hash or source,
        "start_utc": start,
        "end_utc": end,
        "start_epoch": datetime.fromisoformat(start).timestamp(),
        "end_epoch": datetime.fromisoformat(end).timestamp(),
        "assigned_date": start[:10],
        "sport": sport,
        "sub_sport": None,
        "elapsed_seconds": elapsed,
        "timer_seconds": timer,
        "moving_seconds": None,
        "distance_m": distance,
        "calories_kcal": calories,
        "avg_hr_bpm": avg_hr,
        "max_hr_bpm": 160 if avg_hr else None,
        "record_count": max(hr_count, gps_count),
        "heart_rate_record_count": hr_count,
        "gps_record_count": gps_count,
        "cadence_record_count": 0,
        "power_record_count": 0,
        "record_signature": [1000, 1100, 1200],
        "device": {"product_name": "watch" if hr_count else "phone"},
        "warnings": [],
    }


class NormalizationTests(unittest.TestCase):
    def test_assigns_cross_midnight_session_to_local_start_date(self):
        raw = {
            "start_time": datetime(2026, 6, 30, 21, 26, 51, tzinfo=timezone.utc),
            "timestamp": datetime(2026, 6, 30, 22, 9, 16, tzinfo=timezone.utc),
            "total_elapsed_time": 2545.0,
            "total_timer_time": 2545.0,
            "sport": "fitness_equipment",
        }
        result = MODULE.normalize_session(raw, [], "Europe/Berlin", "late.fit", "abc", {}, 0)
        self.assertEqual(result["assigned_date"], "2026-06-30")
        self.assertEqual(result["start_local"], "2026-06-30T23:26:51+02:00")
        self.assertEqual(result["end_local"], "2026-07-01T00:09:16+02:00")

    def test_keeps_elapsed_timer_and_moving_durations_separate(self):
        raw = {
            "start_time": datetime(2026, 7, 2, 19, 0, tzinfo=timezone.utc),
            "timestamp": datetime(2026, 7, 2, 19, 30, tzinfo=timezone.utc),
            "total_elapsed_time": 1800.0,
            "total_timer_time": 1200.0,
            "total_moving_time": 900.0,
            "sport": "running",
        }
        result = MODULE.normalize_session(raw, [], "Europe/Berlin", "run.fit", "abc", {}, 0)
        self.assertEqual(result["elapsed_seconds"], 1800.0)
        self.assertEqual(result["timer_seconds"], 1200.0)
        self.assertEqual(result["moving_seconds"], 900.0)

    def test_non_activity_file_returns_inventory_without_activity(self):
        messages = {
            "file_id_mesgs": [{"type": "workout"}],
            "workout_mesgs": [{"sport": "running"}],
            "workout_step_mesgs": [{"duration_type": "time"}],
        }
        result = MODULE.normalize_decoded_file(messages, "workout.fit", "abc", "Europe/Berlin")
        self.assertEqual(result["fit_type"], "workout")
        self.assertEqual(result["message_inventory"]["workout_step"], 1)
        self.assertEqual(result["sessions"], [])

    def test_multiple_sessions_in_one_file_are_preserved(self):
        messages = {
            "file_id_mesgs": [{"type": "activity"}],
            "session_mesgs": [
                {"start_time": datetime(2026, 7, 2, 8, tzinfo=timezone.utc), "timestamp": datetime(2026, 7, 2, 8, 10, tzinfo=timezone.utc), "total_timer_time": 600, "sport": "running"},
                {"start_time": datetime(2026, 7, 2, 9, tzinfo=timezone.utc), "timestamp": datetime(2026, 7, 2, 9, 20, tzinfo=timezone.utc), "total_timer_time": 1200, "sport": "cycling"},
            ],
            "record_mesgs": [],
        }
        result = MODULE.normalize_decoded_file(messages, "multi.fit", "abc", "Europe/Berlin")
        self.assertEqual(len(result["sessions"]), 2)
        self.assertEqual([x["sport"] for x in result["sessions"]], ["running", "cycling"])


class ReconciliationTests(unittest.TestCase):
    def test_equal_size_files_are_not_automatically_duplicates(self):
        left = session("a.fit", "2026-07-02T19:00:00+00:00", "2026-07-02T19:20:00+00:00", file_hash="aaa")
        right = session("b.fit", "2026-07-02T20:00:00+00:00", "2026-07-02T20:20:00+00:00", file_hash="bbb")
        decision = MODULE.classify_pair(left, right)
        self.assertEqual(decision["relation"], "separate")

    def test_semantically_identical_sessions_form_duplicate_group(self):
        left = session("a.fit", "2026-07-02T19:00:00+00:00", "2026-07-02T19:20:00+00:00", file_hash="aaa")
        right = session("a-copy.fit", "2026-07-02T19:00:00+00:00", "2026-07-02T19:20:00+00:00", file_hash="bbb")
        decision = MODULE.classify_pair(left, right)
        self.assertEqual(decision["relation"], "semantic_duplicate")

    def test_high_overlap_compatible_sources_merge_once(self):
        watch = session("watch.fit", "2026-07-02T19:00:00+00:00", "2026-07-02T19:20:00+00:00", hr_count=100, gps_count=0)
        phone = session("phone.fit", "2026-07-02T19:01:00+00:00", "2026-07-02T19:19:30+00:00", hr_count=0, gps_count=500, distance=3100)
        activities, duplicates, overlaps = MODULE.reconcile_sessions([watch, phone])
        self.assertEqual(len(activities), 1)
        self.assertEqual(duplicates, [])
        self.assertEqual(overlaps[0]["relation"], "multi_device_overlap")
        self.assertEqual(set(activities[0]["source_files"]), {"watch.fit", "phone.fit"})

    def test_non_overlapping_same_day_sessions_remain_separate(self):
        first = session("first.fit", "2026-07-02T08:00:00+00:00", "2026-07-02T08:20:00+00:00")
        second = session("second.fit", "2026-07-02T18:00:00+00:00", "2026-07-02T18:20:00+00:00")
        activities, _, _ = MODULE.reconcile_sessions([first, second])
        self.assertEqual(len(activities), 2)

    def test_wearable_hr_and_phone_gps_are_selected_with_provenance(self):
        watch = session("watch.fit", "2026-07-02T19:00:00+00:00", "2026-07-02T19:20:00+00:00", hr_count=100, gps_count=0, distance=0)
        phone = session("phone.fit", "2026-07-02T19:00:30+00:00", "2026-07-02T19:19:30+00:00", hr_count=0, gps_count=500, avg_hr=None, calories=None, distance=3100)
        merged = MODULE.reconcile_sessions([watch, phone])[0][0]
        self.assertEqual(merged["avg_hr_bpm"], 130)
        self.assertEqual(merged["distance_m"], 3100)
        self.assertEqual(merged["metric_sources"]["avg_hr_bpm"], "watch.fit")
        self.assertEqual(merged["metric_sources"]["distance_m"], "phone.fit")


class SafetyTests(unittest.TestCase):
    def test_windows_offline_attribute_is_detected(self):
        self.assertTrue(MODULE.attributes_indicate_offline(0x1000))
        self.assertTrue(MODULE.attributes_indicate_offline(0x40000))
        self.assertTrue(MODULE.attributes_indicate_offline(0x400000))
        self.assertFalse(MODULE.attributes_indicate_offline(0x20))

    def test_implausibly_long_indoor_session_is_excluded_from_totals(self):
        item = session(
            "open.fit",
            "2026-07-01T21:48:15+00:00",
            "2026-07-02T12:23:58+00:00",
            sport="fitness_equipment",
            timer=52543,
            elapsed=52543,
            distance=0,
            avg_hr=80,
        )
        item["warnings"] = MODULE.detect_anomalies(item)
        self.assertIn("likely_unclosed_recording", [x["code"] for x in item["warnings"]])
        totals = MODULE.calculate_totals([item])
        self.assertEqual(totals["included_activity_count"], 0)
        self.assertEqual(totals["excluded_activity_count"], 1)

    def test_initial_elevated_hr_window_is_reported_as_candidate(self):
        start = datetime(2026, 7, 1, 21, 48, tzinfo=timezone.utc)
        records = []
        for minute in range(100):
            records.append(
                {
                    "timestamp": start + timedelta(minutes=minute),
                    "heart_rate": 120 if minute < 30 else 80,
                }
            )
        candidate = MODULE.infer_initial_active_window(records, start, "Europe/Berlin")
        self.assertEqual(candidate["method"], "initial_elevated_heart_rate")
        self.assertEqual(candidate["duration_seconds"], 1800)
        self.assertEqual(candidate["confidence"], "candidate_only")
        self.assertEqual(candidate["avg_hr_bpm"], 120.0)
        self.assertEqual(candidate["max_hr_bpm"], 120)


if __name__ == "__main__":
    unittest.main()
