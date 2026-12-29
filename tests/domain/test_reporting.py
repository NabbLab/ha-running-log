from datetime import date
import unittest
from uuid import UUID

from custom_components.running_log.domain import Invalid, activity_fields
from custom_components.running_log.reporting import comparisons, filter_values, races, report


def key(n):
    return str(UUID(int=n))


class ReportingTests(unittest.TestCase):
    def setUp(self):
        self.today = date(2028, 3, 31)
        self.runner = {"id": key(1), "display_unit": "km", "week_start": 1}
        self.snapshot = {"runners": {key(1): self.runner, key(2): {**self.runner, "id": key(2)}},
                         "activities": {}, "saved_ranges": {}}

    def add(self, day, distance, unit="km", runner=1, **extra):
        row = key(10 + len(self.snapshot["activities"]))
        self.snapshot["activities"][row] = {"id": row, "created_at": "2028-03-31T00:00:00+00:00",
                                            **activity_fields({"runner_id": key(runner), "date": day,
                                                               "distance": distance, "unit": unit, **extra}, self.today)}
        return row

    def test_inclusive_saved_filter_and_partial_duration(self):
        self.add("2028-03-01", "1", duration_cs=100)
        self.add("2028-03-01", "2", environment="outdoor")
        self.add("2028-03-02", "3", environment="indoor")
        self.add("2028-03-03", "9", runner=2)
        self.snapshot["saved_ranges"][key(3)] = {"start": "2028-03-01", "end": "2028-03-04", "runner_id": key(1), "archived": False}
        body = {"period": "saved", "range_id": key(3), "filters": {"types": ["training"], "environments": ["outdoor", "unspecified"]}, "granularity": "day"}
        out = report(self.snapshot, key(1), body, self.today)
        self.assertEqual((out["count"], out["running_days"], out["weekly_label"], out["average_label"]), (2, 1, "5.25", "1.50"))
        self.assertEqual((out["duration_cs"], out["timed_count"], out["longest"]["label"]), (100, 1, "2.00"))
        self.assertEqual([b["label"] for b in out["buckets"]], ["3.00", "0.00", "0.00", "0.00"])
        self.assertEqual(out["buckets"][-1]["cumulative_label"], "3.00")
        with self.assertRaises(Invalid):
            report(self.snapshot, key(2), body, self.today)

    def test_elapsed_and_clipped_weeks_undefined_all_time_and_empty_selection(self):
        self.runner["week_start"] = 7
        self.add("2028-03-30", "2.000")
        out = report(self.snapshot, key(1), {"period": "custom", "start": "2028-03-29", "end": "2028-04-10", "granularity": "week"}, self.today)
        self.assertEqual([(x["start"], x["end"]) for x in out["buckets"]], [("2028-03-29", "2028-03-31")])
        self.assertEqual(report(self.snapshot, key(1), {}, self.today)["elapsed_days"], 2)
        self.assertIsNone(report(self.snapshot, key(1), {"filters": {"types": []}}, self.today)["weekly_label"])
        future = report(self.snapshot, key(1), {"period": "custom", "start": "2028-04-09", "end": "2028-04-10"}, self.today)
        self.assertEqual((future["end"], future["elapsed_days"], future["count"]), (None, 0, 0))

    def test_periods_comparisons_leap_unequal_and_zero_baseline(self):
        self.add("2028-02-29", "2")
        self.add("2028-03-31", "3")
        self.add("2028-03-25", "9")  # Saturday lies after last week's elapsed Friday
        out = comparisons(self.snapshot, self.runner, filter_values({}), self.today)
        self.assertEqual(out["month"]["previous"]["end"], "2028-02-29")
        self.assertFalse(out["month"]["equal_coverage"])
        self.assertEqual(out["week"]["previous"]["end"], "2028-03-24")
        self.assertIsNone(out["week"]["percent"])
        for period, expected in {"today": "2028-03-31", "last_month": "2028-02-01", "last_year": "2027-01-01",
                                 "this_year": "2028-01-01", "this_week": "2028-03-27", "last_week": "2028-03-20"}.items():
            self.assertEqual(report(self.snapshot, key(1), {"period": period}, self.today)["start"], expected)
        complete_short = comparisons(self.snapshot, self.runner, {}, date(2028, 2, 29))["month"]
        self.assertEqual(complete_short["previous"]["end"], "2028-01-31")

    def test_overlapping_periods_follow_a_prior_year_correction(self):
        first = self.add("2026-12-31", "1600", "m")
        self.add("2027-01-01", "1", "mi")
        self.snapshot["saved_ranges"] = {
            key(3): {"start": "2026-12-30", "end": "2027-01-02", "runner_id": None, "archived": False},
            key(4): {"start": "2027-01-01", "end": "2027-01-04", "runner_id": key(1), "archived": False},
        }
        left = {"period": "saved", "range_id": key(3), "granularity": "year"}
        right = {"period": "saved", "range_id": key(4), "granularity": "month"}
        before = report(self.snapshot, key(1), left, self.today)
        self.assertEqual([b["cumulative_um"] for b in before["buckets"]], ["1600000000", "3209344000"])
        old = self.snapshot["activities"][first]
        self.snapshot["activities"][first] = {**old, "distance": "2000", "distance_um": "2000000000"}
        after = report(self.snapshot, key(1), left, self.today)
        self.assertEqual([b["cumulative_um"] for b in after["buckets"]], ["2000000000", "3609344000"])
        self.assertEqual(report(self.snapshot, key(1), right, self.today)["distance"]["distance_um"], "1609344000")

    def test_pr_exact_distance_sport_tie_untimed_and_recalculate(self):
        first = self.add("2028-03-01", "5", activity_type="race", sport="track", duration_cs=120_000)
        second = self.add("2028-03-02", "5000", "m", activity_type="race", sport="track", duration_cs=120_000)
        xc = self.add("2028-03-02", "5000", "m", activity_type="race", sport="cross_country", duration_cs=121_000)
        mile = self.add("2028-03-02", "1", "mi", activity_type="race", sport="track", duration_cs=32000)
        short = self.add("2028-03-02", "1600", "m", activity_type="race", sport="track", duration_cs=32000)
        self.add("2028-03-04", "5", activity_type="race", sport="track")
        _, rows = races(self.snapshot, key(1), {}, self.today, personal=True)
        self.assertEqual({r["id"] for r in rows}, {first, xc, mile, short})
        old = self.snapshot["activities"][second]
        self.snapshot["activities"][second] = {**old, "duration_cs": 119_999}
        _, rows = races(self.snapshot, key(1), {"distance_um": "5000000000"}, self.today, personal=True)
        self.assertEqual({r["id"] for r in rows}, {second, xc})
        self.snapshot["activities"][second] = old
        del self.snapshot["activities"][first]
        _, rows = races(self.snapshot, key(1), {"distance_um": "5000000000"}, self.today, personal=True)
        self.assertEqual({r["id"] for r in rows}, {second, xc})
