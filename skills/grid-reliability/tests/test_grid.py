"""Offline tests for grid.py. Fixtures are synthetic; none of their values are real."""
import contextlib
import io
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
FX = HERE / "fixtures"
sys.path.insert(0, str(HERE.parent))
import grid  # noqa: E402


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = grid.main(argv)
    return code, out.getvalue()


class EagleI(unittest.TestCase):
    def setUp(self):
        self.series, _, self.names = grid.read_eaglei([FX / "eaglei_sample.csv"], ["22089"])

    def test_reads_only_requested_county(self):
        self.assertEqual(list(self.series), ["22089"])
        self.assertEqual(self.names["22089"], "St. Charles")

    def test_events_and_customer_hours(self):
        evs = grid.events(self.series["22089"], min_out=300)
        self.assertEqual(len(evs), 2)
        ida = evs[0]
        self.assertEqual(ida["start"], datetime(2021, 8, 29, 12, 0))
        self.assertEqual(ida["peak"], 22000)
        self.assertAlmostEqual(ida["hours"], 2.0)
        self.assertAlmostEqual(ida["cust_hours"], 93500 * 0.25)

    def test_gap_splits_events(self):
        pts = [(datetime(2021, 1, 1, 0, 0), 500), (datetime(2021, 1, 1, 2, 0), 500)]
        self.assertEqual(len(grid.events(pts, 100)), 2)

    def test_hours_per_customer(self):
        years, _ = grid.summarize(self.series["22089"], 20000, 300)
        self.assertAlmostEqual(years[2021]["hours_per_customer"], 93500 * 0.25 / 20000)
        self.assertEqual(years[2022]["events"], 1)

    def test_cli_report(self):
        code, out = run(["eaglei", str(FX / "eaglei_sample.csv"), "--fips", "22089", "--total", "20000"])
        self.assertEqual(code, 0)
        self.assertIn("| 2021 |", out)
        self.assertIn("2021-08-29 12:00", out)
        self.assertIn("110%", out)  # peak 22,000 of 20,000 shown honestly, not clipped

    def test_blank_reading_is_skipped_not_zero(self):
        self.assertEqual(len(grid.events(self.series["22089"], min_out=300)), 2)
        self.assertNotIn(datetime(2021, 8, 29, 12, 37), dict(self.series["22089"]))

    def test_mcc_totals(self):
        self.assertEqual(grid.read_mcc(FX / "MCC.csv")["22089"], 20000)
        code, out = run(["eaglei", str(FX / "eaglei_sample.csv"), "--fips", "22089", "--mcc", str(FX / "MCC.csv")])
        self.assertIn("Customers served: 20,000", out)

    def test_missing_columns(self):
        code, _ = run(["eaglei", str(FX / "eia861_sample.csv"), "--fips", "22089"])
        self.assertEqual(code, 2)


class EIA861(unittest.TestCase):
    def test_header_and_columns(self):
        rows = grid.read_rows(FX / "eia861_sample.csv")
        i, names = grid.eia_columns(rows)
        self.assertEqual(i, 2)
        self.assertEqual(grid.metric_col(names, "saidi", True), 4)
        self.assertEqual(grid.metric_col(names, "saidi", False), 6)

    def test_state_filter_and_median(self):
        code, out = run(["eia861", str(FX / "eia861_sample.csv"), "--state", "LA"])
        self.assertEqual(code, 0)
        self.assertIn("Sample Electric A", out)
        self.assertNotIn("Sample Muni C |", out)
        self.assertIn("| LA median | | 400.0", out)
        self.assertIn("All utilities in file, median | | 300.0", out)


class Nearest(unittest.TestCase):
    def test_distances(self):
        self.assertAlmostEqual(grid.haversine_km((30, -90), (30, -90)), 0)
        self.assertAlmostEqual(grid.haversine_km((29.95, -90.40), (29.95, -90.30)), 9.64, places=1)
        d = grid.point_segment_km((29.96, -90.40), (29.95, -90.45), (29.95, -90.35))
        self.assertAlmostEqual(d, 1.11, places=1)

    def test_shared_substation_and_line(self):
        code, out = run(["nearest", "--home", "29.951,-90.399", "--site", "29.949,-90.401",
                         "--substations", str(FX / "substations.geojson"),
                         "--lines", str(FX / "lines.geojson"), "--buffer-km", "1"])
        self.assertEqual(code, 0)
        self.assertIn("Same nearest substation:** NAME=Alpha", out)
        self.assertIn("OWNER=Sample Utility", out)
        self.assertNotIn("Far Line", out)

    def test_substations_from_line_ends(self):
        subs = grid.endpoint_substations(grid.load_features(FX / "lines.geojson"))
        names = [f["properties"]["NAME"] for f in subs]
        self.assertIn("WEST SUB", names)
        self.assertNotIn("TAP1234", names)  # taps are not substations
        west = subs[names.index("WEST SUB")]["geometry"]["coordinates"]
        self.assertEqual(west, [-90.45, 29.95])  # SUB_1 sits at the first vertex

    def test_lines_only(self):
        code, out = run(["nearest", "--home", "29.951,-90.449", "--lines", str(FX / "lines.geojson")])
        self.assertEqual(code, 0)
        self.assertIn("NAME=WEST SUB", out)
        self.assertIn("HIFLD transmission lines", out)

    def test_polygon_substation(self):
        rows = grid.nearest_substations(grid.load_features(FX / "substations.geojson"), (30.101, -90.6), 1)
        self.assertIn("Charlie", rows[0][1])


if __name__ == "__main__":
    unittest.main()
