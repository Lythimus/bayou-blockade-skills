"""Offline tests for clearing.py (no network). Fixtures are real Planetary Computer replies saved 2026-12-05."""
import contextlib
import datetime
import io
import json
import math
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
import clearing as c  # noqa: E402


def fx(name):
    with open(os.path.join(HERE, "fixtures", name)) as fh:
        return json.load(fh)


def stats(name):
    return fx(name)["properties"]["statistics"]


ITEMS = fx("stac_items.json")
S2 = c.scene_record("s2", ITEMS["s2"])
LS = c.scene_record("landsat", ITEMS["landsat"])
W1 = {"name": "W1", "role": "target", "geometry": fx("w1_zone.json")["geometry"]}
W1["acres"] = c.area_acres(W1["geometry"])


class Geometry(unittest.TestCase):
    def test_square_area(self):
        # 0.01 deg square at 30 N: 1113.2 m x 963.9 m = 265.1 ac.
        sq = {"type": "Polygon", "coordinates": [[[-90, 30], [-89.99, 30], [-89.99, 30.01], [-90, 30.01], [-90, 30]]]}
        self.assertAlmostEqual(c.area_acres(sq), 265.1, delta=1.0)

    def test_hole_subtracts(self):
        outer = [[-90, 30], [-89.99, 30], [-89.99, 30.01], [-90, 30.01], [-90, 30]]
        hole = [[-89.996, 30.004], [-89.994, 30.004], [-89.994, 30.006], [-89.996, 30.006], [-89.996, 30.004]]
        full = c.area_acres({"type": "Polygon", "coordinates": [outer]})
        holed = c.area_acres({"type": "Polygon", "coordinates": [outer, hole]})
        self.assertAlmostEqual(full - holed, full * 0.04, delta=0.2)

    def test_w1_traced_area(self):
        # The dossier's traced W1 measures 55.5 ac by its own method.
        self.assertAlmostEqual(W1["acres"], 55.6, delta=0.6)

    def test_load_geometry_forms(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "ra.json")
            with open(p, "w") as fh:
                json.dump({"w1": [[-90, 30], [-89.99, 30], [-89.99, 30.01]]}, fh)
            g = c.load_geometry(p + "#w1")
            self.assertEqual(g["coordinates"][0][0], g["coordinates"][0][-1])
            fc = os.path.join(d, "fc.json")
            with open(fc, "w") as fh:
                json.dump({"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": g}] * 2}, fh)
            with self.assertRaises(ValueError):
                c.load_geometry(fc)
            self.assertEqual(c.load_geometry(fc + "@1")["type"], "Polygon")


class Expressions(unittest.TestCase):
    def test_s2_offset_by_baseline(self):
        self.assertEqual(S2["baseline"], "05.13")
        self.assertEqual(c.offset_dn(S2), -1000.0)
        self.assertEqual(c.offset_dn(dict(S2, baseline="02.14")), 0.0)
        self.assertEqual(c.index_expressions(S2)[0], "where(abs(B08-B04)<B08+B04-2000.0000,"
                         "(B08-B04)/(B08+B04-2000.0000),where(B08<B04,-1,where(B08>B04,1,0)))")

    def test_landsat_offset_from_raster_bands(self):
        self.assertAlmostEqual(c.offset_dn(LS), -0.2 / 2.75e-05, places=3)
        self.assertTrue(c.index_expressions(LS)[0].startswith("where(abs(nir08-red)<nir08+red-14545.45"))
        # Planetary Computer refuses an expression parameter over 384 characters with HTTP 400.
        self.assertLessEqual(len(";".join(c.index_expressions(LS))), 384)


class Classes(unittest.TestCase):
    def test_scl_full_swath_all_vegetation(self):
        counts = c.classify_histogram("s2", stats("s2_scl_full.json"))
        self.assertGreater(counts["veg"], 600)
        self.assertEqual(counts["cloud"], 0)

    def test_scl_edge_of_swath_is_not_coverage(self):
        row = c.summarize(S2, W1, {"classes": stats("s2_scl_edge.json"), "indices": None})
        self.assertLess(row["coverage"], 0.05)
        c.gate(row, 0.9, 0.9)
        self.assertFalse(row["usable"])
        self.assertIn("covers", row["reason"])

    def test_qa_bits(self):
        self.assertEqual(c.qa_class(5440), "veg")      # clear, low-confidence bits only
        self.assertEqual(c.qa_class(5440 | 8), "cloud")
        self.assertEqual(c.qa_class(1), "other")       # fill
        self.assertEqual(c.qa_class(1 << 7 | 1 << 6), "water")
        counts = c.classify_histogram("landsat", stats("ls_qa.json"))
        self.assertGreater(counts["veg"], 400)


class Summary(unittest.TestCase):
    def test_full_row_from_fixtures(self):
        raw = {"classes": stats("s2_scl_full.json"), "indices": stats("s2_index.json")}
        row = c.gate(c.summarize(S2, W1, raw), 0.9, 0.9)
        self.assertTrue(row["usable"], row["reason"])
        self.assertGreater(row["ndvi_mean"], 0.8)      # forest in October once the offset is right
        self.assertLess(row["ndvi_lt06"], 0.01)
        self.assertGreater(row["coverage"], 0.9)

    def test_null_index_mean_is_unusable(self):
        classes = stats("s2_scl_full.json")
        indices = stats("s2_index.json")
        for idx in indices.values():
            idx["mean"] = None
            idx["median"] = None
            idx["histogram"] = [[], []]
        raw = {"classes": classes, "indices": indices}
        row = c.gate(c.summarize(S2, W1, raw), 0.9, 0.9)
        self.assertFalse(row["usable"])
        self.assertEqual(row["reason"], "no index statistics")
        self.assertIsNone(row["ndvi_mean"])

    def test_null_median_falls_back_to_mean(self):
        indices = stats("s2_index.json")
        ndvi = indices[list(indices)[0]]
        ndvi["median"] = None
        raw = {"classes": stats("s2_scl_full.json"), "indices": indices}
        row = c.gate(c.summarize(S2, W1, raw), 0.9, 0.9)
        self.assertTrue(row["usable"], row["reason"])
        self.assertEqual(row["ndvi_median"], row["ndvi_mean"])

    def test_empty_histogram_is_unusable(self):
        indices = stats("s2_index.json")
        indices[list(indices)[0]]["histogram"] = [[], []]
        raw = {"classes": stats("s2_scl_full.json"), "indices": indices}
        row = c.gate(c.summarize(S2, W1, raw), 0.9, 0.9)
        self.assertFalse(row["usable"])
        self.assertEqual(row["reason"], "no index statistics")

    def test_null_nbr_mean_is_unusable(self):
        indices = stats("s2_index.json")
        indices[list(indices)[1]]["mean"] = None
        raw = {"classes": stats("s2_scl_full.json"), "indices": indices}
        row = c.gate(c.summarize(S2, W1, raw), 0.9, 0.9)
        self.assertFalse(row["usable"])
        self.assertEqual(row["reason"], "no index statistics")
        self.assertIsNone(row["ndvi_mean"])

    def test_bin_fraction(self):
        s = {"histogram": [[1, 1, 2, 0, 0, 4, 2], c.BINS]}
        self.assertAlmostEqual(c.bin_fraction(s, 0.4), 0.2)
        self.assertAlmostEqual(c.bin_fraction(s, 0.6), 0.4)

    def test_series_roundtrip(self):
        raw = {"classes": stats("s2_scl_full.json"), "indices": stats("s2_index.json")}
        row = c.gate(c.summarize(S2, W1, raw), 0.9, 0.9)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.csv")
            c.write_series([row], p)
            back = c.read_series(p)[0]
        self.assertTrue(back["usable"])
        self.assertAlmostEqual(back["ndvi_mean"], row["ndvi_mean"])


def synth(zone_fn, control_fn, start=datetime.date(2024, 1, 5), n=70, step=12):
    """Rows for a zone and a control every `step` days; fn(date) -> (ndvi_mean, ndvi_lt06)."""
    rows = []
    for i in range(n):
        d = start + datetime.timedelta(days=step * i)
        for name, fn in (("Z", zone_fn), ("C", control_fn)):
            nd, lt = fn(d, i)
            rows.append({"date": d.isoformat(), "zone": name, "usable": True, "ndvi_mean": nd, "ndvi_lt06": lt})
    return rows


def seasonal(d, i):
    # Leaf-off swing: 0.85 in summer, 0.55 in winter, with a little scene noise.
    import math
    s = 0.70 + 0.15 * math.cos((d.timetuple().tm_yday - 200) / 365.0 * 2 * math.pi)
    jitter = ((i * 37) % 7 - 3) * 0.004
    return s + jitter, max(0.0, 0.6 - s) + abs(jitter)


class Detection(unittest.TestCase):
    def test_no_change_with_leaf_off_and_control(self):
        rows = synth(seasonal, seasonal)
        pts = c.paired(rows, "Z", "C")
        res = c.detect(pts, "C", datetime.date(2024, 12, 31))
        self.assertEqual(res["events"], [])
        self.assertGreater(res["tested"], 50)

    def test_clearing_found_and_placed_before_permit(self):
        cut = datetime.date(2025, 6, 1)

        def zone(d, i):
            nd, lt = seasonal(d, i)
            return (nd - 0.35, lt + 0.45) if d >= cut else (nd, lt)
        rows = synth(zone, seasonal)
        pts = c.paired(rows, "Z", "C")
        res = c.detect(pts, "C", datetime.date(2024, 12, 31))
        self.assertEqual(len(res["events"]), 1)
        ev = res["events"][0]
        self.assertLess(c.parse_date(ev["onset_after"]), cut)
        self.assertLessEqual(ev["onset_after"], ev["last_unflagged"])
        self.assertGreaterEqual(c.parse_date(ev["first_seen"]), cut)
        self.assertTrue(ev["ongoing"])
        where = c.place_among_events(ev, [(datetime.date(2025, 10, 8), "Corps JD"),
                                          (datetime.date(2025, 1, 1), "NOI")])
        self.assertTrue(where[0].startswith("before Corps JD"))
        self.assertTrue(where[1].startswith("after NOI"))

    def test_single_bad_scene_is_not_a_change(self):
        def zone(d, i):
            nd, lt = seasonal(d, i)
            return (nd - 0.4, lt + 0.5) if i == 50 else (nd, lt)
        pts = c.paired(synth(zone, seasonal), "Z", "C")
        self.assertEqual(c.detect(pts, "C", datetime.date(2024, 12, 31))["events"], [])

    def test_without_control_uses_same_season(self):
        # Leaf-off alone must not trip the no-control path once a year of history exists.
        pts = c.paired(synth(seasonal, seasonal, n=95), "Z", None)
        res = c.detect(pts, None, datetime.date(2026, 12, 31))
        self.assertEqual(res["events"], [])
        self.assertGreater(res["tested"], 20)

    def test_partial_departure_is_not_the_last_normal_scene(self):
        cut = datetime.date(2025, 6, 1)

        def zone(d, i):
            nd, lt = seasonal(d, i)
            if d >= cut + datetime.timedelta(days=24):
                return nd - 0.35, lt + 0.45
            if d >= cut:
                return nd - 0.07, lt + 0.10   # departing, below the flag
            return nd, lt
        ev = c.detect(c.paired(synth(zone, seasonal), "Z", "C"), "C", datetime.date(2024, 12, 31))["events"][0]
        self.assertLess(c.parse_date(ev["onset_after"]), cut)
        self.assertGreaterEqual(c.parse_date(ev["last_unflagged"]), cut)

    def test_min_detectable_binds_on_the_larger_test(self):
        pts = c.paired(synth(seasonal, seasonal), "Z", "C")
        last, when, lo, hi = c.min_detectable(pts, "C", datetime.date(2024, 12, 31), 100.0)
        # Floors alone: share 3*0.04 = 12%; mean 3*0.03/(ndvi-0.2) is 13-26% depending on season.
        self.assertGreaterEqual(lo, 12.0)
        self.assertGreater(hi, lo)

    def test_straddle_wording(self):
        ev = {"onset_after": "2025-09-01", "first_seen": "2025-10-20"}
        self.assertIn("straddling", c.place_among_events(ev, [(datetime.date(2025, 10, 8), "JD")])[0])

    def test_parse_event(self):
        self.assertEqual(c.parse_event("2026-10-07:CSW NOI: dated")[1], "CSW NOI: dated")
        with self.assertRaises(ValueError):
            c.parse_event("2026-10-07")


MARSH_BASE = {"water_share": 0.05, "fill_share": 0.02, "water": 0.05, "bare_class": 0.03, "nbr_mean": 0.4}


def marsh_rows(zone_fn=None, control_fn=None, tide_days=0.15, start="2020-01-01", end="2021-06-30",
               tide_runs=((datetime.date(2020, 9, 2), 4),), control_tide=True):
    """Zone and control on shared dates every 5 days; tide hits both on the same random dates.

    tide_runs adds forced tide stretches (start date, scene count) so a multi-scene tide is always present.
    control_tide=False leaves the control dry, which exposes what the control subtraction was absorbing.
    """
    import random
    rng = random.Random(20261220)
    d, last, rows, i = datetime.date.fromisoformat(start), datetime.date.fromisoformat(end), [], 0
    forced = set()
    for t0, n in tide_runs:
        forced.update(t0 + datetime.timedelta(days=5 * j) for j in range(n))
    while d <= last:
        tide = rng.random() < tide_days or d in forced
        for name, fn in (("Z", zone_fn), ("C", control_fn)):
            v = dict(MARSH_BASE)
            # Zone and control wobble out of phase so their difference has a small non-zero spread, kept
            # below the floors so the frozen thresholds still govern.
            phase = 7 if name == "Z" else 11
            for j, k in enumerate(sorted(v)):
                v[k] += 0.004 * (((i * phase + j * 3) % 5) - 2)
            if tide and (name == "Z" or control_tide):
                v["water_share"] += 0.3
                v["water"] += 0.3
            if fn:
                fn(d, v)
            rows.append(dict(v, date=d.isoformat(), zone=name, usable=True, ndvi_mean=None, ndvi_lt06=None))
        d += datetime.timedelta(days=5)
        i += 1
    return rows


MARSH_BASELINE = datetime.date(2020, 12, 31)


class MarshDetection(unittest.TestCase):
    def run_marsh(self, rows):
        return c.detect_marsh(c.paired_marsh(rows, "Z", "C"), "C", MARSH_BASELINE)

    def test_tide_cancels_with_control(self):
        rows = marsh_rows()
        res = self.run_marsh(rows)
        self.assertEqual(res["water"]["events"], [])
        self.assertEqual(res["fill"]["events"], [])
        self.assertEqual(res["land"]["events"], [])
        self.assertGreater(res["tested"], 50)
        # The forced tide run must exist in both series and span >= 3 scenes over >= 10 days.
        tide_dates = sorted(r["date"] for r in rows if r["zone"] == "Z" and r["water_share"] > 0.3)
        self.assertGreaterEqual(len(tide_dates), 3)
        self.assertIn("2020-09-02", tide_dates)
        self.assertIn("2020-09-12", tide_dates)
        # Same zone rows against a dry control: the tide is then a real water event.
        dry = self.run_marsh(marsh_rows(control_tide=False))
        self.assertGreaterEqual(len(dry["water"]["events"]), 1)

    def test_baseline_sigma_nonzero_below_floor(self):
        pts = c.paired_marsh(marsh_rows(), "Z", "C")
        band = c.baseline_band(pts, "2021-03-01", "C", MARSH_BASELINE, metrics=c.MARSH_METRICS)
        sigmas = [band[m][1] for m in c.MARSH_METRICS]
        self.assertTrue(any(sg > 0 for sg in sigmas))
        for m in ("fill_share", "bare_class", "water_share"):
            self.assertLess(band[m][1], c.MARSH_FLOORS[m])

    def test_fill_persistent_flagged(self):
        def zone(d, v):
            if d >= datetime.date(2021, 3, 1):
                v["fill_share"] += 0.25
                # Above 3 x the frozen bare_class floor (0.0808), so the step clears both fill tests.
                v["bare_class"] += 0.3
        res = self.run_marsh(marsh_rows(zone))
        self.assertEqual(len(res["fill"]["events"]), 1)
        ev = res["fill"]["events"][0]
        self.assertGreaterEqual(c.parse_date(ev["first_seen"]), datetime.date(2021, 3, 1))
        self.assertLess(c.parse_date(ev["first_seen"]), datetime.date(2021, 3, 6))
        self.assertLess(c.parse_date(ev["onset_after"]), datetime.date(2021, 3, 1))
        self.assertEqual(res["fill"]["validation"], "unvalidated")
        self.assertAlmostEqual(ev["excess_share"], 0.25, delta=0.03)
        self.assertEqual(res["water"]["events"], [])

    def test_burn_greens_up_not_flagged(self):
        burn = datetime.date(2021, 1, 10)

        def zone(d, v):
            n = (d - burn).days
            if 0 <= n < 30:
                f = 1 - n / 30
                v["nbr_mean"] -= 0.3 * f
                v["fill_share"] += 0.1 * f
                v["bare_class"] += 0.1 * f
        res = self.run_marsh(marsh_rows(zone))
        self.assertEqual(res["fill"]["events"], [])
        self.assertTrue(any(datetime.date(2021, 1, 10) <= c.parse_date(r["first_seen"])
                            <= datetime.date(2021, 2, 9) for r in res["burn_like"]))

    def test_water_flagged(self):
        def zone(d, v):
            if d >= datetime.date(2021, 2, 1):
                v["water_share"] += 0.3
                v["water"] += 0.3
        res = self.run_marsh(marsh_rows(zone))
        self.assertEqual(len(res["water"]["events"]), 1)
        self.assertEqual(res["fill"]["events"], [])
        self.assertEqual(res["water"]["events"][0]["first_seen"], "2021-02-04")  # first grid date on or after 02-01
        self.assertEqual(res["water"]["validation"], "unvalidated")

    def test_land_flagged(self):
        # Open water in the zone (and not the control) through the baseline, then land from 2021-03-01.
        def zone(d, v):
            if d < datetime.date(2021, 3, 1):
                v["water_share"] += 0.5
                v["water"] += 0.5
        res = self.run_marsh(marsh_rows(zone))
        self.assertEqual(len(res["land"]["events"]), 1)
        ev = res["land"]["events"][0]
        self.assertGreaterEqual(c.parse_date(ev["first_seen"]), datetime.date(2021, 3, 1))
        self.assertLess(c.parse_date(ev["first_seen"]), datetime.date(2021, 3, 6))
        self.assertLess(c.parse_date(ev["onset_after"]), datetime.date(2021, 3, 1))
        self.assertAlmostEqual(ev["excess_share"], 0.5, delta=0.03)
        self.assertEqual(res["land"]["validation"], "unvalidated")
        self.assertEqual(res["water"]["events"], [])
        self.assertEqual(res["fill"]["events"], [])

    def test_land_needs_three_scenes(self):
        # Two dry scenes 5 days apart: enough for a water event's persistence, not for land's (3 over 15 days).
        def zone(d, v):
            v["water_share"] += 0.5
            v["water"] += 0.5
            if datetime.date(2021, 3, 1) <= d < datetime.date(2021, 3, 10):
                v["water_share"] -= 0.5
                v["water"] -= 0.5
        res = self.run_marsh(marsh_rows(zone))
        self.assertEqual(res["land"]["events"], [])

    def test_low_tide_cancels_with_control(self):
        """A low tide drains zone and control together, so the land flag stays quiet."""
        import random
        rng = random.Random(7)
        low = {d for d in (datetime.date(2020, 1, 1) + datetime.timedelta(days=5 * i) for i in range(110))
               if rng.random() < 0.2}
        low.update(datetime.date(2021, 3, 1) + datetime.timedelta(days=5 * j) for j in range(5))

        def wet(d, v):
            v["water_share"] += 0.5
            v["water"] += 0.5
            if d in low:
                v["water_share"] -= 0.4
                v["water"] -= 0.4
        res = self.run_marsh(marsh_rows(wet, wet, tide_days=0, tide_runs=()))
        self.assertEqual(res["land"]["events"], [])
        self.assertGreater(res["tested"], 50)

        # The same zone against a control that stays wet: the forced low-tide run is then land.
        def steady(d, v):
            v["water_share"] += 0.5
            v["water"] += 0.5
        dry = self.run_marsh(marsh_rows(wet, steady, tide_days=0, tide_runs=()))
        self.assertGreaterEqual(len(dry["land"]["events"]), 1)

    def test_land_onset_window_ignores_partial_drop(self):
        # A scene where the water is already falling, though not yet past the flag, is not "inside" for land.
        pts = c.paired_marsh(marsh_rows(), "Z", "C")
        band = c.baseline_band(pts, "2021-03-01", "C", MARSH_BASELINE, metrics=c.MARSH_BAND_METRICS)
        p = dict(pts[-1])
        t = 3.0 * max(band["water_share"][1], c.MARSH_FLOORS["water_share"])
        p["water_share"] = band["water_share"][0] - 0.75 * t
        fl = c.marsh_flag_point(p, band, 3.0, c.MARSH_FLOORS)
        self.assertFalse(fl["land"])
        self.assertFalse(fl["inside_land"])
        self.assertTrue(fl["inside"])

    def test_flooded_control_is_not_land(self):
        # The control floods from 2021-03-01 (an impoundment held wet) while the zone's own water stays put.
        def ctl(d, v):
            if d >= datetime.date(2021, 3, 1):
                v["water_share"] += 0.6
                v["water"] += 0.6
        res = self.run_marsh(marsh_rows(control_fn=ctl, tide_days=0, tide_runs=()))
        self.assertEqual(res["land"]["events"], [])
        self.assertEqual(res["water"]["events"], [])

    def test_drained_control_is_not_water(self):
        # Zone and control both wet; the control drains from 2021-03-01 while the zone stays wet.
        def wet(d, v):
            v["water_share"] += 0.6
            v["water"] += 0.6

        def ctl(d, v):
            wet(d, v)
            if d >= datetime.date(2021, 3, 1):
                v["water_share"] -= 0.6
                v["water"] -= 0.6
        res = self.run_marsh(marsh_rows(wet, ctl, tide_days=0, tide_runs=()))
        self.assertEqual(res["water"]["events"], [])
        self.assertEqual(res["land"]["events"], [])

    def test_mixed_series_pairs_only_marsh(self):
        rows = marsh_rows(start="2020-01-01", end="2020-03-01")
        forest = dict(rows[0], zone="F", water_share=None, fill_share=None, water=None, bare_class=None,
                      nbr_mean=None, ndvi_mean=0.7, ndvi_lt06=0.1)
        rows.append(forest)
        bad_date = rows[0]["date"]
        for r in rows:
            if r["zone"] == "C" and r["date"] == bad_date:
                r["bare_class"] = None
        pts = c.paired_marsh(rows, "Z", "C")
        self.assertNotIn(bad_date, [p["date"] for p in pts])
        self.assertEqual(c.paired_marsh(rows, "F", "C"), [])
        self.assertIn("raw_fill", pts[0])
        self.assertAlmostEqual(pts[0]["water_share"], 0.0, delta=0.01)

    def test_runs_from_marks_builds_onset_window(self):
        pts = [{"date": "2020-01-%02d" % i} for i in (1, 6, 11, 16)]
        marks = [(pts[0], False, 0.0), (pts[1], True, 0.5), (pts[2], True, 0.7), (pts[3], True, 0.6)]
        ev = c.runs_from_marks(marks, {"2020-01-01": True}, 2, 10)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["first_seen"], "2020-01-06")
        self.assertEqual(ev[0]["onset_after"], "2020-01-01")
        self.assertTrue(ev[0]["ongoing"])

    def test_baseline_band_metrics_kwarg(self):
        pts = c.paired_marsh(marsh_rows(), "Z", "C")
        band = c.baseline_band(pts, "2021-03-01", "C", MARSH_BASELINE, metrics=c.MARSH_METRICS)
        self.assertEqual(set(band), set(c.MARSH_METRICS))

    def test_min_detectable_marsh_binds_on_larger(self):
        pts = c.paired_marsh(marsh_rows(), "Z", "C")
        wide = [dict(p) for p in pts]
        for i, p in enumerate(wide):
            if p["date"] <= "2020-12-31":
                p["bare_class"] += 0.2 * (-1) ** i
        last, when, lo, hi = c.min_detectable_marsh(wide, "C", MARSH_BASELINE, 100.0, "fill")
        band = c.baseline_band(wide, when, "C", MARSH_BASELINE, metrics=c.MARSH_METRICS)
        want = 3.0 * max(band["bare_class"][1], 0.02) * 100.0
        self.assertAlmostEqual(last, want)
        self.assertGreater(want, 3.0 * max(band["fill_share"][1], 0.02) * 100.0)
        self.assertLessEqual(lo, hi)
        self.assertGreaterEqual(lo, 6.0)

    def test_min_detectable_marsh_water_binds_on_larger(self):
        pts = c.paired_marsh(marsh_rows(), "Z", "C")
        wide = [dict(p) for p in pts]
        for i, p in enumerate(wide):
            if p["date"] <= "2020-12-31":
                p["water"] += 0.2 * (-1) ** i
        last, when, lo, hi = c.min_detectable_marsh(wide, "C", MARSH_BASELINE, 100.0, "water")
        band = c.baseline_band(wide, when, "C", MARSH_BASELINE, metrics=c.MARSH_METRICS)
        want = 3.0 * max(band["water"][1], 0.03) * 100.0
        self.assertAlmostEqual(last, want)
        self.assertGreater(want, 3.0 * max(band["water_share"][1], 0.02) * 100.0)

    def test_empty_points(self):
        res = c.detect_marsh([], "C", MARSH_BASELINE)
        self.assertEqual((res["tested"], res["untested"]), (0, 0))
        self.assertEqual(res["water"]["events"], [])
        self.assertEqual(res["fill"]["events"], [])
        self.assertEqual(res["land"]["events"], [])
        self.assertEqual(res["burn_like"], [])
        self.assertIsNone(c.min_detectable_marsh([], "C", MARSH_BASELINE, 100.0, "fill"))


class Png(unittest.TestCase):
    def test_roundtrip_and_outline(self):
        w, h = 20, 10
        rows = [bytearray([10, 20, 30] * w) for _ in range(h)]
        data = c.png_encode(w, h, rows)
        w2, h2, back = c.png_decode(data)
        self.assertEqual((w2, h2), (w, h))
        self.assertEqual(back[3][:3], bytearray([10, 20, 30]))
        zone = {"name": "z", "role": "target",
                "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}}
        c.outline_zones(back, w, h, [0, 0, 1, 1], [zone])
        self.assertEqual(bytes(back[0][:3]), bytes(c.PALETTE[0]))

    def test_paeth_filtered_rgba(self):
        import struct
        import zlib
        # One 2x1 RGBA row with Paeth filter: decoded pixels must equal the raw bytes when the row above is zero.
        # Paeth with no row above reduces to "left"; second pixel stores the difference from the first.
        raw = b"\x04" + bytes([1, 2, 3, 255, 4, 4, 4, 0])

        def chunk(t, d):
            return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 1, 8, 6, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
        w, h, rows = c.png_decode(png)
        self.assertEqual(list(rows[0]), [1, 2, 3, 5, 6, 7])


def radar_rows(step=None, noise=0.15, start="2018-01-04", passes=90, common=None):
    """Synthetic radar rows for zone Z and control C every 12 days; step(date) is added to Z's vh_db,
    common(date) to both bands of both zones."""
    rows, d0 = [], datetime.date.fromisoformat(start)
    for i in range(passes):
        d = d0 + datetime.timedelta(days=12 * i)
        shared = common(d) if common else 0.0
        for zone in ("Z", "C"):
            vh = -13.0 + shared + (noise * (-1) ** i if zone == "Z" else 0.0)
            vv = vh + 6
            if zone == "Z" and step:
                vh += step(d)
            rows.append({"date": d.isoformat(), "item": "i%d" % i, "platform": "sentinel-1a", "zone": zone,
                         "usable": True, "reason": "", "coverage": 1.0, "orbit": "ascending:63",
                         "vv": 10 ** (vv / 10), "vh": 10 ** (vh / 10), "vv_db": vv, "vh_db": vh})
    return rows


def cleared_from(day, drop):
    return lambda d: -drop if d >= datetime.date.fromisoformat(day) else 0.0


class Radar(unittest.TestCase):
    FX = fx("s1_rtc.json")
    SCENE = c.scene_record(c.RADAR, FX["item"])
    ZONE = {"name": "Z", "role": "target", "type": "forest", "geometry": FX["zone"],
            "acres": c.area_acres(FX["zone"])}

    def test_scene_record_carries_the_track(self):
        self.assertRegex(self.SCENE["orbit"], r"^(ascending|descending):\d+$")
        self.assertIsNone(self.SCENE["cloud"])

    def test_search_sends_no_empty_query(self):
        # The STAC service answers 400 to "query": {}.
        with mock.patch.object(c, "http_json", return_value={"features": [self.FX["item"]]}) as call:
            c.search_scenes(c.RADAR, [-93, 31, -92.9, 31.1], "2019-01-01", "2019-12-31", 60)
        body = call.call_args[0][1]
        self.assertNotIn("query", body)
        self.assertEqual(body["collections"], [c.RADAR])

    def test_row_averages_linear_power_then_converts(self):
        row = c.summarize_radar(self.SCENE, self.ZONE, self.FX["reply"])
        self.assertTrue(row["usable"], row["reason"])
        mean = self.FX["reply"]["vh_b1"]["mean"]
        self.assertAlmostEqual(row["vh_db"], 10 * math.log10(mean), places=3)
        self.assertGreaterEqual(row["coverage"], 0.95)

    def test_empty_and_nonpositive_replies_are_unusable(self):
        none = {k: dict(v, mean=None, valid_pixels=0.0) for k, v in self.FX["reply"].items()}
        self.assertEqual(c.summarize_radar(self.SCENE, self.ZONE, none)["reason"], "no data over zone")
        neg = {k: dict(v, mean=-1e-5) for k, v in self.FX["reply"].items()}
        self.assertFalse(c.summarize_radar(self.SCENE, self.ZONE, neg)["usable"])
        self.assertFalse(c.summarize_radar(self.SCENE, self.ZONE, None)["usable"])

    def test_partial_coverage_is_unusable(self):
        part = {k: dict(v, valid_pixels=v["valid_pixels"] / 2) for k, v in self.FX["reply"].items()}
        self.assertIn("covers", c.summarize_radar(self.SCENE, self.ZONE, part)["reason"])

    def test_one_track_is_chosen(self):
        def sc(i, orbit):
            return dict(self.SCENE, item="s%d" % i, date="2019-01-%02d" % (i + 1), orbit=orbit)
        scenes = [sc(i, "ascending:63") for i in range(5)] + [sc(i, "ascending:136") for i in range(3)]
        # Two slices of one pass are one date, so they must not make a track look better sampled.
        scenes += [dict(sc(0, "ascending:136"), item="slice%d" % k) for k in range(9)]
        track, kept, counts = c.choose_track(scenes, [self.ZONE])
        self.assertEqual((track, len(kept)), ("ascending:63", 5))
        self.assertEqual(counts["ascending:136"], 3)
        self.assertEqual(c.choose_track(scenes, [self.ZONE], "ascending:136")[0], "ascending:136")
        with self.assertRaises(ValueError):
            c.choose_track(scenes, [self.ZONE], "descending:70")

    def test_clearing_is_flagged_with_its_window(self):
        pts = c.paired_radar(radar_rows(cleared_from("2020-03-01", 4.0)), "Z", "C")
        res = c.detect_radar(pts, datetime.date(2019, 12, 31))
        self.assertEqual(len(res["events"]), 1)
        ev = res["events"][0]
        self.assertLess(ev["onset_after"], "2020-03-01")
        self.assertGreaterEqual(ev["first_seen"], "2020-03-01")
        self.assertTrue(ev["ongoing"])

    def test_shared_wetting_and_a_rise_are_not_flagged(self):
        wet = radar_rows(common=lambda d: 3.0 if d.month in (1, 2) else 0.0)
        self.assertEqual(c.detect_radar(c.paired_radar(wet, "Z", "C"), datetime.date(2019, 12, 31))["events"], [])
        rise = radar_rows(cleared_from("2020-03-01", -4.0))
        self.assertEqual(c.detect_radar(c.paired_radar(rise, "Z", "C"), datetime.date(2019, 12, 31))["events"], [])

    def test_zone_wetting_in_both_bands_is_not_flagged(self):
        rows = radar_rows()
        for r in rows:
            if r["zone"] == "Z" and r["date"] >= "2020-03-01":
                r["vh_db"] -= 2.0
                r["vv_db"] -= 2.0
        self.assertEqual(c.detect_radar(c.paired_radar(rows, "Z", "C"), datetime.date(2019, 12, 31))["events"], [])

    def test_short_dip_is_not_flagged(self):
        dip = radar_rows(lambda d: -4.0 if datetime.date(2020, 3, 1) <= d <= datetime.date(2020, 3, 20) else 0.0)
        self.assertEqual(c.detect_radar(c.paired_radar(dip, "Z", "C"), datetime.date(2019, 12, 31))["events"], [])

    def test_two_slices_pair_on_the_better_covered(self):
        rows = radar_rows(passes=1)
        rows.append(dict(rows[0], coverage=0.92, vh_db=-30.0))
        self.assertAlmostEqual(c.paired_radar(rows, "Z", "C")[0]["vh_db"], 0.15, places=6)

    def run_check(self, rows, extra=(), ztype="forest"):
        with tempfile.TemporaryDirectory() as d:
            c.write_series(rows, os.path.join(d, "s.csv"))
            Cli.zones_file(os.path.join(d, "z.geojson"), [("Z", "target", ztype), ("C", "control", ztype)])
            rc, out, err = Cli.check_in(d, ["--series", "s.csv", "--zones", "z.geojson", "--event",
                                            "2020-01-01:Permit", "--json-out", "o.json"] + list(extra))
            rep = None
            if rc == 0:
                with open(os.path.join(d, "o.json")) as fh:
                    rep = json.load(fh)
        return rc, out, err, rep

    def test_check_reports_radar_with_its_validation(self):
        rc, out, err, rep = self.run_check(radar_rows(cleared_from("2020-03-01", 4.0)))
        self.assertEqual(rc, 0, err)
        self.assertIn("RADAR CHANGE", out)
        # Radar can lag a clearing by months, so it may say "before" a permit but never "after" one.
        self.assertNotIn("began after", out)
        self.assertNotIn("- after Permit", out)
        self.assertIn("does not show whether the change came before or after Permit", out)
        self.assertNotIn("onset_after", rep["zones"][0]["events"][0])
        self.assertEqual("UNVALIDATED" in out, c.RADAR_VALIDATION == "unvalidated")
        self.assertEqual(rep["zones"][0]["validation"], c.RADAR_VALIDATION)
        self.assertEqual(rep["orbit"], "ascending:63")

    def test_flag_before_an_event_is_placed(self):
        out = self.run_check(radar_rows(cleared_from("2020-03-01", 4.0)),
                             ["--baseline-to", "2019-12-31", "--event", "2020-12-01:Later"])[1]
        self.assertIn("- before Later (2020-12-01)", out)

    def test_check_refusals(self):
        self.assertEqual(self.run_check(radar_rows(), ["--no-control"])[0], 3)
        self.assertEqual(self.run_check(radar_rows(), ztype="marsh")[0], 3)
        mixed = radar_rows()
        mixed[0]["orbit"] = "ascending:136"
        self.assertEqual(self.run_check(mixed)[0], 3)

    def test_series_refuses_marsh_and_skips_small_zones(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "z.geojson")
            args = ["series", "--collection", c.RADAR, "--zones", p, "--from", "2019-01-01", "--out",
                    os.path.join(d, "s.csv")]
            Cli.zones_file(p, [("Z", "target", "marsh")])
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(c.main(args), 3)
            self.assertIn("marsh", err.getvalue())
            small = {"type": "Polygon", "coordinates": [deg_rect(-90.0, 29.6, 100, 100)]}
            with open(p, "w") as fh:
                json.dump({"type": "FeatureCollection", "features": [
                    {"type": "Feature", "properties": {"name": "tiny"}, "geometry": small}]}, fh)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(c.main(args), 3)
            self.assertIn("tiny", err.getvalue())


class Cli(unittest.TestCase):
    def test_check_reports_no_change_on_flat_series(self):
        rows = synth(seasonal, seasonal)
        for r in rows:
            r.update({"item": "x", "platform": "p", "reason": "", "coverage": 1, "clear": 1})
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.csv")
            c.write_series(rows, p)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = c.main(["check", "--series", p, "--control", "C", "--event", "2025-01-15:Permit"])
        self.assertEqual(rc, 0)
        self.assertIn("No persistent change detected", out.getvalue())

    # --- marsh path and controls by type

    @staticmethod
    def zones_file(path, spec):
        """spec: (name, role, type) triples, all on one small rectangle (only the acres matter here)."""
        geom = {"type": "Polygon", "coordinates": [deg_rect(-90.0, 29.6, 500, 500)]}
        feats = [{"type": "Feature", "properties": {"name": n, "role": r, "type": t}, "geometry": geom}
                 for n, r, t in spec]
        with open(path, "w") as fh:
            json.dump({"type": "FeatureCollection", "features": feats}, fh)

    @staticmethod
    def check_in(d, args):
        """Run `check` with the temp dir as cwd so printed paths are bare names."""
        out, err, here = io.StringIO(), io.StringIO(), os.getcwd()
        os.chdir(d)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = c.main(["check"] + args)
        finally:
            os.chdir(here)
        return rc, out.getvalue(), err.getvalue()

    @staticmethod
    def renamed(rows, mapping):
        return [dict(r, zone=mapping[r["zone"]]) for r in rows]

    def fill_step_rows(self):
        def zone(d, v):
            if d >= datetime.date(2021, 3, 1):
                v["fill_share"] += 0.25
                # Above 3 x the frozen bare_class floor (0.0808), so the step clears both fill tests.
                v["bare_class"] += 0.3
        return marsh_rows(zone)

    def test_controls_matched_by_type(self):
        forest = synth(seasonal, lambda d, i: tuple(x + 0.1 for x in seasonal(d, i)),
                       start=datetime.date(2020, 1, 5))
        rows = (self.renamed(forest, {"Z": "F", "C": "FC"}) + self.renamed(self.fill_step_rows(),
                                                                          {"Z": "M", "C": "MC"}))
        with tempfile.TemporaryDirectory() as d:
            c.write_series(rows, os.path.join(d, "s.csv"))
            self.zones_file(os.path.join(d, "z.geojson"), [
                ("FC", "control", "forest"), ("MC", "control", "marsh"), ("F", "target", "forest"),
                ("M", "target", "marsh")])
            rc, out, err = self.check_in(d, ["--series", "s.csv", "--zones", "z.geojson",
                                             "--baseline-to", "2020-12-31", "--json-out", "o.json"])
            self.assertEqual(rc, 0, err)
            with open(os.path.join(d, "o.json")) as fh:
                rep = json.load(fh)
            # A named control applies to its own type only; the other type still takes its first control.
            rc, _, err = self.check_in(d, ["--series", "s.csv", "--zones", "z.geojson", "--control", "MC",
                                           "--baseline-to", "2020-12-31", "--json-out", "o2.json"])
            self.assertEqual(rc, 0, err)
            with open(os.path.join(d, "o2.json")) as fh:
                rep2 = json.load(fh)
        by = {z["zone"]: z for z in rep["zones"]}
        self.assertEqual(set(by), {"F", "M"})
        self.assertNotIn("control", by["F"])
        self.assertNotIn("type", by["F"])
        self.assertEqual(by["F"]["events"], [])
        self.assertGreater(by["F"]["tested"], 20)
        self.assertEqual(by["M"]["control"], "MC")
        self.assertEqual(by["M"]["type"], "marsh")
        self.assertEqual(len(by["M"]["fill"]["events"]), 1)
        self.assertEqual(rep["control"], "FC")
        self.assertEqual({z["zone"]: z.get("control") for z in rep2["zones"]}, {"F": None, "M": "MC"})
        self.assertEqual(rep2["control"], "FC")

    def test_marsh_refuses_no_control(self):
        with tempfile.TemporaryDirectory() as d:
            c.write_series(marsh_rows(), os.path.join(d, "s.csv"))
            self.zones_file(os.path.join(d, "z.geojson"), [("Z", "target", "marsh"), ("C", "control", "marsh")])
            rc, _, err = self.check_in(d, ["--series", "s.csv", "--zones", "z.geojson", "--no-control"])
            self.assertEqual(rc, 3)
            self.assertIn("control marsh", err)
            self.zones_file(os.path.join(d, "z2.geojson"), [("Z", "target", "marsh"), ("K", "control", "forest")])
            rc, _, err = self.check_in(d, ["--series", "s.csv", "--zones", "z2.geojson"])
            self.assertEqual(rc, 3)
            self.assertIn("control marsh", err)
            rc, _, err = self.check_in(d, ["--series", "s.csv", "--zones", "z.geojson", "--control", "C",
                                           "--no-control"])
            self.assertEqual(rc, 3)
            self.assertIn("control marsh", err)
            rc, _, err = self.check_in(d, ["--series", "s.csv"])
            self.assertEqual(rc, 3)
            self.assertIn("marsh series need --zones", err)

    def test_all_masked_marsh_series_still_needs_zones(self):
        rows = marsh_rows()
        for r in rows:
            r.update({"water_share": None, "fill_share": None, "usable": False})
        with tempfile.TemporaryDirectory() as d:
            c.write_series(rows, os.path.join(d, "s.csv"))
            rc, _, err = self.check_in(d, ["--series", "s.csv"])
        self.assertEqual(rc, 3)
        self.assertIn("marsh series need --zones", err)

    def test_series_and_zones_disagree_on_type(self):
        msg = "series and --zones disagree on its type; rerun series with this zones file"
        with tempfile.TemporaryDirectory() as d:
            c.write_series(marsh_rows(), os.path.join(d, "s.csv"))
            self.zones_file(os.path.join(d, "f.geojson"), [("Z", "target", "forest"), ("C", "control", "forest")])
            rc, _, err = self.check_in(d, ["--series", "s.csv", "--zones", "f.geojson"])
            self.assertEqual(rc, 3)
            self.assertIn(msg, err)
            self.assertNotIn("Traceback", err)
            # A zone left out of the zones file counts as forest.
            self.zones_file(os.path.join(d, "o.geojson"), [("C", "control", "marsh")])
            rc, _, err = self.check_in(d, ["--series", "s.csv", "--zones", "o.geojson"])
            self.assertEqual(rc, 3)
            self.assertIn(msg, err)
            forest = synth(seasonal, seasonal)
            for r in forest:
                r.update({"item": "x", "platform": "p", "reason": "", "coverage": 1, "clear": 1})
            c.write_series(forest, os.path.join(d, "fs.csv"))
            self.zones_file(os.path.join(d, "m.geojson"), [("Z", "target", "marsh"), ("C", "control", "marsh")])
            rc, out, err = self.check_in(d, ["--series", "fs.csv", "--zones", "m.geojson"])
            self.assertEqual(rc, 3)
            self.assertIn(msg, err)
            self.assertNotIn("0 paired scenes", out)

    def test_all_masked_marsh_zone_is_consistent_with_marsh(self):
        rows = marsh_rows()
        for r in rows:
            if r["zone"] == "Z":
                r.update({"water_share": None, "fill_share": None, "usable": False})
        with tempfile.TemporaryDirectory() as d:
            c.write_series(rows, os.path.join(d, "s.csv"))
            self.zones_file(os.path.join(d, "z.geojson"), [("Z", "target", "marsh"), ("C", "control", "marsh")])
            rc, out, err = self.check_in(d, ["--series", "s.csv", "--zones", "z.geojson",
                                             "--baseline-to", "2020-12-31"])
        self.assertEqual(rc, 0, err)
        self.assertIn("Not enough baseline scenes", out)

    def test_marsh_only_run_names_no_forest_control(self):
        with tempfile.TemporaryDirectory() as d:
            c.write_series(marsh_rows(), os.path.join(d, "s.csv"))
            self.zones_file(os.path.join(d, "z.geojson"), [("Z", "target", "marsh"), ("C", "control", "marsh")])
            rc, out, err = self.check_in(d, ["--series", "s.csv", "--zones", "z.geojson",
                                             "--baseline-to", "2020-12-31", "--json-out", "o.json"])
            with open(os.path.join(d, "o.json")) as fh:
                rep = json.load(fh)
        self.assertEqual(rc, 0, err)
        self.assertIn("Controls: marsh C.", out)
        self.assertNotIn("forest", out)
        self.assertIsNone(rep["control"])

    def test_marsh_unvalidated_banner(self):
        with tempfile.TemporaryDirectory() as d:
            c.write_series(self.fill_step_rows(), os.path.join(d, "s.csv"))
            self.zones_file(os.path.join(d, "z.geojson"), [("Z", "target", "marsh"), ("C", "control", "marsh")])
            rc, out, err = self.check_in(d, ["--series", "s.csv", "--zones", "z.geojson",
                                             "--baseline-to", "2020-12-31", "--json-out", "o.json"])
            self.assertEqual(rc, 0, err)
            with open(os.path.join(d, "o.json")) as fh:
                rep = json.load(fh)
        banner, change = "UNVALIDATED (fill flag): not a finding", "FILL-LIKE CHANGE: began after"
        self.assertIn("== Z (marsh, ", out)
        self.assertIn("Smallest fill both tests would catch:", out)
        self.assertIn("Smallest new open water both tests would catch:", out)
        self.assertIn(banner, out)
        self.assertLess(out.index(banner), out.index(change))
        self.assertIn("UNVALIDATED (water flag): not a finding", out)
        self.assertEqual(out.count("UNVALIDATED (fill flag)"), 1)
        self.assertIn("UNVALIDATED (land flag): not a finding", out)
        self.assertIn("Smallest new land (water loss) both tests would catch:", out)
        self.assertLess(out.index("== Z (marsh, "), out.index(banner))
        self.assertLess(out.index(banner), out.index("Smallest fill"))
        z = rep["zones"][0]
        self.assertEqual(z["unvalidated"], ["fill", "water", "land"])
        self.assertEqual(z["fill"]["validation"], "unvalidated")
        self.assertEqual(z["water"]["events"], [])
        self.assertEqual(z["land"]["events"], [])
        self.assertEqual(z["land"]["validation"], "unvalidated")
        self.assertEqual(z["min_detectable_acres"].keys(), {"fill", "water", "land"})
        self.assertIn("placement", z["fill"]["events"][0])

    def test_marsh_quiet(self):
        with tempfile.TemporaryDirectory() as d:
            c.write_series(marsh_rows(), os.path.join(d, "s.csv"))
            self.zones_file(os.path.join(d, "z.geojson"), [("Z", "target", "marsh"), ("C", "control", "marsh")])
            rc, out, err = self.check_in(d, ["--series", "s.csv", "--zones", "z.geojson",
                                             "--baseline-to", "2020-12-31"])
        self.assertEqual(rc, 0, err)
        self.assertIn("No persistent fill, open-water or land change detected through", out)
        self.assertIn("UNVALIDATED (fill flag): not a finding", out)
        self.assertIn("UNVALIDATED (water flag): not a finding", out)

    def forest_golden_inputs(self, d):
        def zone(dt, i):
            nd, lt = seasonal(dt, i)
            return (nd - 0.25, lt + 0.3) if i >= 45 else (nd, lt)
        rows = synth(zone, seasonal)
        for r in rows:
            r.update({"item": "x", "platform": "p", "reason": "", "coverage": 1, "clear": 1})
        c.write_series(rows, os.path.join(d, "s.csv"))
        self.zones_file(os.path.join(d, "z.geojson"), [("Z", "target", "forest"), ("C", "control", "forest")])

    def test_forest_check_output_unchanged(self):
        # Goldens were generated from clearing.py at commit 93f0e65, before the marsh path existed.
        with tempfile.TemporaryDirectory() as d:
            self.forest_golden_inputs(d)
            rc, out, err = self.check_in(d, ["--series", "s.csv", "--zones", "z.geojson", "--event",
                                             "2025-01-15:Permit", "--json-out", "o.json"])
            self.assertEqual(rc, 0, err)
            with open(os.path.join(d, "o.json")) as fh:
                got = json.load(fh)
        with open(os.path.join(HERE, "fixtures", "golden_forest_check.txt")) as fh:
            self.assertEqual(out, fh.read())
        self.assertEqual(got, fx("golden_forest_check.json"))
        self.assertTrue(got["zones"][0]["events"])

    def test_source_failure_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            z = os.path.join(d, "z.geojson")
            with open(z, "w") as fh:
                json.dump({"type": "FeatureCollection", "features": [
                    {"type": "Feature", "properties": {"name": "W1"}, "geometry": W1["geometry"]}]}, fh)
            with mock.patch.object(c, "http_json", side_effect=c.SourceError("down")), \
                    contextlib.redirect_stderr(io.StringIO()):
                rc = c.main(["scenes", "--zones", z, "--from", "2026-01-01", "--to", "2026-02-01"])
        self.assertEqual(rc, 2)


def deg_rect(lon0, lat0, w_m, h_m):
    """Closed lon/lat rectangle w_m wide and h_m tall, southwest corner at lon0, lat0."""
    dy = h_m / (math.radians(1) * c.EARTH_R)
    dx = w_m / (math.radians(1) * c.EARTH_R * math.cos(math.radians(lat0)))
    return [[lon0, lat0], [lon0 + dx, lat0], [lon0 + dx, lat0 + dy], [lon0, lat0 + dy], [lon0, lat0]]


def l_line(lat0=29.6, repeat_middle=False):
    """Two 1,000 m legs: due east, then due north."""
    dx = 1000 / (math.radians(1) * c.EARTH_R * math.cos(math.radians(lat0)))
    dy = 1000 / (math.radians(1) * c.EARTH_R)
    mid = [-90.0 + dx, lat0]
    pts = [[-90.0, lat0], mid] + ([mid] if repeat_middle else []) + [[mid[0], lat0 + dy]]
    return {"type": "LineString", "coordinates": pts}


class MarshZones(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.addCleanup(self._d.cleanup)
        self.dir = self._d.name

    def write(self, name, obj):
        path = os.path.join(self.dir, name)
        with open(path, "w") as fh:
            json.dump(obj, fh)
        return path

    def zones_file(self, props, geom=None):
        geom = geom or {"type": "Polygon", "coordinates": [deg_rect(-90, 29.6, 500, 500)]}
        return self.write("z.geojson", {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": dict(props, name="A"), "geometry": geom}]})

    def make(self, *args):
        out = os.path.join(self.dir, "out.geojson")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = c.main(["make", "--out", out] + list(args))
        return rc, buf.getvalue(), out

    def test_corridor_values_validated(self):
        for field, bad in (("width_m", None), ("width_m", float("nan")), ("width_m", 0), ("width_m", -90),
                           ("width_m", c.MIN_MARSH_WIDTH_M - 1), ("length_m", None), ("length_m", float("nan")),
                           ("length_m", 0), ("length_m", -5), ("length_m", "abc")):
            cor = {"length_m": 500, "width_m": 90}
            cor[field] = bad
            with self.subTest(field=field, bad=bad):
                with self.assertRaises(ValueError) as cm:
                    c.load_zones(self.zones_file({"type": "marsh", "corridor": cor}))
                self.assertIn(field, str(cm.exception))
        z = c.load_zones(self.zones_file({"type": "marsh", "corridor": {"length_m": 500, "width_m": 90}}))[0]
        self.assertAlmostEqual(z["acres"], 500 * 90 / c.M2_PER_ACRE)

    def test_type_defaults_to_forest(self):
        z = c.load_zones(self.zones_file({}))[0]
        self.assertEqual(z["type"], "forest")
        self.assertIsNone(z["corridor"])

    def test_bad_type_rejected(self):
        with self.assertRaises(ValueError):
            c.load_zones(self.zones_file({"type": "swamp"}))

    def corridor_zone(self, repeat_middle=False):
        line = self.write("l.geojson", l_line(repeat_middle=repeat_middle))
        rc, out, path = self.make("--add", "R=" + line, "--marsh", "R", "--corridor", "R=60")
        self.assertEqual(rc, 0)
        return c.load_zones(path)[0]

    def test_corridor_area_and_shape(self):
        z = self.corridor_zone()
        self.assertEqual(z["geometry"]["type"], "MultiPolygon")
        self.assertEqual(len(z["geometry"]["coordinates"]), 3)
        self.assertEqual(z["type"], "marsh")
        self.assertAlmostEqual(z["corridor"]["length_m"], 2000, delta=10)
        lon0, lat0 = -90.0, 29.6
        mx = math.radians(1) * c.EARTH_R * math.cos(math.radians(lat0))
        my = math.radians(1) * c.EARTH_R
        for off, inside in ((25, True), (40, False)):
            # Midpoints of the eastward leg (north of it) and the northward leg (east of it).
            east_leg = (lon0 + 500 / mx, lat0 + off / my)
            north_leg = (lon0 + (1000 + off) / mx, lat0 + 500 / my)
            for pt in (east_leg, north_leg):
                self.assertEqual(c.point_in_geom(pt[0], pt[1], z["geometry"]), inside, (off, pt))
        self.assertAlmostEqual(z["acres"], 2000 * 60 / c.M2_PER_ACRE, delta=0.005 * 2000 * 60 / c.M2_PER_ACRE)

    def test_corridor_zero_length_segment(self):
        z = self.corridor_zone(repeat_middle=True)
        self.assertEqual(len(z["geometry"]["coordinates"]), 3)
        self.assertAlmostEqual(z["corridor"]["length_m"], 2000, delta=10)

    def test_corridor_width_floor(self):
        line = self.write("l.geojson", l_line())
        rc, out, path = self.make("--add", "R=" + line, "--corridor", "R=30", "--marsh", "R")
        self.assertEqual(rc, 0)
        self.assertIn("raised to 60", out)
        self.assertEqual(c.load_zones(path)[0]["corridor"]["width_m"], 60)

    def test_corridor_must_be_marsh(self):
        line = self.write("l.geojson", l_line())
        rc, out, path = self.make("--add", "R=" + line, "--corridor", "R=60")
        self.assertEqual(rc, 3)

    def test_multilinestring_corridor(self):
        a = l_line()["coordinates"]
        b = [[p[0], p[1] + 0.05] for p in a]
        ml = self.write("m.geojson", {"type": "MultiLineString", "coordinates": [a, b]})
        rc, out, path = self.make("--add", "R=" + ml, "--marsh", "R", "--corridor", "R=60")
        self.assertEqual(rc, 0)
        z = c.load_zones(path)[0]
        self.assertEqual(len(z["geometry"]["coordinates"]), 6)
        self.assertAlmostEqual(z["corridor"]["length_m"], 4000, delta=20)

    def test_marsh_or_corridor_name_must_match_an_add(self):
        poly = self.write("p.geojson", {"type": "Polygon", "coordinates": [deg_rect(-90, 29.6, 500, 500)]})
        self.assertEqual(self.make("--add", "A=" + poly, "--marsh", "Typo")[0], 3)
        self.assertEqual(self.make("--add", "A=" + poly, "--marsh", "A", "--corridor", "Typo=60")[0], 3)

    def test_corridor_width_must_be_positive_and_finite(self):
        line = self.write("l.geojson", l_line())
        for w in ("nan", "inf", "0", "-60"):
            self.assertEqual(self.make("--add", "R=" + line, "--marsh", "R", "--corridor", "R=" + w)[0], 3, w)

    def test_corridor_on_forest_or_incomplete_rejected(self):
        cor = {"length_m": 100, "width_m": 60}
        with self.assertRaises(ValueError):
            c.load_zones(self.zones_file({"corridor": cor}))
        with self.assertRaises(ValueError):
            c.load_zones(self.zones_file({"type": "marsh", "corridor": {"width_m": 60}}))

    def test_thin_marsh_polygon_rejected(self):
        poly = self.write("p.geojson", {"type": "Polygon", "coordinates": [deg_rect(-90, 29.6, 40, 2000)]})
        rc, out, path = self.make("--add", "T=" + poly, "--marsh", "T")
        self.assertEqual(rc, 3)

    def test_exact_minimum_width_strip_accepted(self):
        poly = self.write("p.geojson", {"type": "Polygon", "coordinates": [deg_rect(-90, 29.6, 60, 2000)]})
        rc, out, path = self.make("--add", "T=" + poly, "--marsh", "T")
        self.assertEqual(rc, 0)

    def test_outside_share_bound(self):
        strip = c.load_zones(self.zones_file(
            {"type": "marsh"}, {"type": "Polygon", "coordinates": [deg_rect(-90, 29.6, 60, 2000)]}))[0]
        self.assertAlmostEqual(c.outside_share_bound(strip), 0.20, delta=0.01)
        square = c.load_zones(self.zones_file(
            {"type": "marsh"}, {"type": "Polygon", "coordinates": [deg_rect(-90, 29.6, 1000, 1000)]}))[0]
        self.assertLess(c.outside_share_bound(square), 0.04)

    def test_corridor_perimeter_from_length_and_width(self):
        z = {"geometry": None, "corridor": {"length_m": 2000, "width_m": 60}}
        self.assertEqual(c.zone_perimeter_m(z), 4120)

    def test_forest_make_properties_unchanged(self):
        a = self.write("a.geojson", {"type": "Polygon", "coordinates": [deg_rect(-90, 29.6, 500, 500)]})
        b = self.write("b.geojson", {"type": "Polygon", "coordinates": [deg_rect(-89.9, 29.6, 500, 500)]})
        rc, out, path = self.make("--add", "A=" + a, "--add", "C=" + b, "--control", "C")
        self.assertEqual(rc, 0)
        with open(path) as fh:
            feats = json.load(fh)["features"]
        for f in feats:
            self.assertEqual(set(f["properties"]), {"name", "role", "source", "acres"})

    def test_zones_prints_type_and_bound_for_marsh(self):
        path = self.zones_file({"type": "marsh"})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(c.main(["zones", path]), 0)
        self.assertIn("marsh", out.getvalue())
        self.assertIn("outside \u2264", out.getvalue())


class Footprint(unittest.TestCase):
    def test_zone_outside_half_swath_is_skipped_without_a_request(self):
        east_half = {"type": "Polygon", "coordinates": [[[-90.0, 29.0], [-89.0, 29.0], [-89.0, 31.0], [-90.0, 31.0],
                                                         [-90.0, 29.0]]]}
        scene = dict(S2, footprint=east_half)
        with mock.patch.object(c, "http_json") as h, mock.patch.object(c, "cache_get", return_value=None):
            raw = c.fetch_stats(scene, W1)
        h.assert_not_called()
        row = c.summarize(scene, W1, raw)
        self.assertTrue(row["reason"].startswith("zone outside"))

    def test_zone_inside_footprint(self):
        box = {"type": "Polygon", "coordinates": [[[-91, 29], [-90, 29], [-90, 31], [-91, 31], [-91, 29]]]}
        self.assertTrue(c.zone_in_footprint(W1, box))
        self.assertTrue(c.zone_in_footprint(W1, None))

    def test_edge_zone_500_becomes_no_data(self):
        # Footprint covering only the zone's east end: the service fails, and that is read as swath-edge no data.
        edge = {"type": "Polygon", "coordinates": [[[-90.415, 29.0], [-89.0, 29.0], [-89.0, 31.0], [-90.415, 31.0],
                                                    [-90.415, 29.0]]]}
        scene = dict(S2, footprint=edge)
        with mock.patch.object(c, "http_json", side_effect=c.SourceError("HTTP 500")), \
                mock.patch.object(c, "cache_get", return_value=None), mock.patch.object(c, "cache_put"):
            raw = c.fetch_stats(scene, W1)
        self.assertTrue(raw["outside"])
        with mock.patch.object(c, "http_json", side_effect=c.SourceError("HTTP 500")), \
                mock.patch.object(c, "cache_get", return_value=None), mock.patch.object(c, "cache_put"):
            with self.assertRaises(c.SourceError):
                c.fetch_stats(dict(S2, footprint=None), W1)


class MarshStats(unittest.TestCase):
    """Marsh statistics. The fixtures are one open-marsh square at lon -92.45, lat 29.66 on 2025-10-14: a fixture
    site only, never a tuning or test zone for thresholds."""

    S2M = dict(S2, item="S2B_MSIL2A_20251014T165159_R026_T15RWN_20251014T204612", baseline="05.11")

    def zone(self, **kw):
        feat = fx("marsh_zone.json")
        z = {"name": "M1", "role": "target", "type": "marsh", "corridor": None, "geometry": feat["geometry"]}
        z["acres"] = c.area_acres(z["geometry"])
        z.update(kw)
        return z

    def raw(self):
        return {"classes": stats("s2_marsh_scl.json"), "indices": stats("s2_marsh_index.json")}

    def test_marsh_row_from_fixtures(self):
        raw = self.raw()
        row = c.gate(c.summarize(self.S2M, self.zone(), raw), 0.9, 0.9)
        self.assertTrue(row["usable"], row["reason"])
        self.assertTrue(0 <= row["water_share"] <= 1)
        fill = list(raw["indices"].values())[3]["mean"]
        self.assertEqual(row["fill_share"], round(fill, 4))
        self.assertIsNone(row["ndvi_lt06"])
        self.assertIsNone(row["ndvi_lt04"])
        self.assertIsNone(row["ndvi_median"])
        self.assertGreaterEqual(row["coverage"], 0.99)

    def test_marsh_expressions_offset(self):
        e = c.marsh_expressions(self.S2M)
        self.assertEqual(len(e), 4)
        self.assertIn("-2000.0000", e[2])
        self.assertIn("(B11-1000.0000)", e[3])
        self.assertIn("+0.0000", ";".join(c.marsh_expressions(dict(self.S2M, baseline="03.01"))))

    def test_marsh_ratios_are_guarded(self):
        # Dark water can put an offset band below zero, so the denominator reaches zero and the server either
        # fails the call or returns means near 1e304; the guarded ratio is exact wherever both bands are positive.
        ndvi, nbr = c.marsh_expressions(self.S2M)[:2]
        self.assertEqual([ndvi, nbr], c.index_expressions(self.S2M))
        self.assertEqual(ndvi, "where(abs(B08-B04)<B08+B04-2000.0000,(B08-B04)/(B08+B04-2000.0000),"
                               "where(B08<B04,-1,where(B08>B04,1,0)))")
        self.assertTrue(nbr.startswith("where(abs(B08-B12)<B08+B12-2000.0000,"))

    def test_marsh_expressions_fit_server_limit(self):
        # Planetary Computer refuses an expression parameter over 384 characters with HTTP 400.
        for base in ("05.11", "03.01"):
            self.assertLessEqual(len(";".join(c.marsh_expressions(dict(self.S2M, baseline=base)))), 384)

    def test_marsh_fill_is_low_ndti_bright_dry(self):
        # Dormant marsh is high in SWIR and bare-soil index all winter; a low SWIR1/SWIR2 tillage index plus a red
        # floor is what separates fill from it, so the fill indicator carries those terms and no NDVI or bare-soil term.
        fill = c.marsh_expressions(self.S2M)[3]
        self.assertIn("(B11-B12)/(B11+B12-2000.0000)<0.1", fill)
        self.assertIn("((B04-1000.0000)>1000.0)", fill)
        self.assertIn("((B11-1000.0000)>2000.0)", fill)
        self.assertNotIn("B02", fill)
        self.assertNotIn("B08", fill)

    def test_marsh_counts_dark_class_as_clear(self):
        # SCL 2 is "dark features": wet marsh and dark water on a flat coast, where there is no terrain shadow.
        classes = {"SCL_b1": {"histogram": [[300, 700], [2, 4]]}}
        mrow = c.summarize(self.S2M, self.zone(), {"classes": classes, "indices": None})
        self.assertEqual(mrow["clear"], 1.0)
        frow = c.summarize(S2, W1, {"classes": classes, "indices": None})
        self.assertEqual(frow["clear"], 0.7)

    def test_marsh_unclassified_and_shadow_stay_unclear(self):
        classes = {"SCL_b1": {"histogram": [[100, 100, 800], [3, 7, 4]]}}
        mrow = c.summarize(self.S2M, self.zone(), {"classes": classes, "indices": None})
        self.assertEqual(mrow["clear"], 0.8)

    def test_marsh_cache_key_separate(self):
        keys = []

        def spy(kind, key):
            keys.append(key)
            return {"classes": None, "indices": None}

        forest = self.zone(type="forest")
        with mock.patch.object(c, "cache_get", side_effect=spy), mock.patch.object(c, "http_json"):
            c.fetch_stats(self.S2M, forest)
            c.fetch_stats(self.S2M, self.zone())
        self.assertNotEqual(keys[0], keys[1])
        gkey = json.dumps(forest["geometry"], sort_keys=True)
        self.assertEqual(keys[0], "|".join([
            "s2", self.S2M["item"], ";".join(c.index_expressions(self.S2M)), "SCL", gkey, json.dumps(c.BINS)]))
        self.assertTrue(keys[1].startswith("marsh|"))

    def test_marsh_null_index_is_unusable(self):
        raw = self.raw()
        for name in list(raw["indices"])[2:]:
            raw["indices"][name]["mean"] = None
        row = c.gate(c.summarize(self.S2M, self.zone(), raw), 0.9, 0.9)
        self.assertFalse(row["usable"])
        self.assertEqual(row["reason"], "no index statistics")

    def test_marsh_masked_or_nonfinite_index_is_unusable(self):
        for mutate in (lambda st: st.update(count=0.0), lambda st: st.update(mean=float("nan"))):
            raw = self.raw()
            mutate(list(raw["indices"].values())[2])
            row = c.gate(c.summarize(self.S2M, self.zone(), raw), 0.9, 0.9)
            self.assertFalse(row["usable"])
            self.assertEqual(row["reason"], "no index statistics")
        raw = {"classes": stats("s2_scl_full.json"), "indices": stats("s2_index.json")}
        list(raw["indices"].values())[0]["count"] = 0.0
        row = c.gate(c.summarize(S2, W1, raw), 0.9, 0.9)
        self.assertFalse(row["usable"])

    def test_forest_series_header_unchanged(self):
        row = c.gate(c.summarize(S2, W1, {"classes": stats("s2_scl_full.json"), "indices": stats("s2_index.json")}),
                     0.9, 0.9)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.csv")
            c.write_series([row], p)
            with open(p) as fh:
                self.assertEqual(fh.readline().strip(), ",".join(c.FIELDS))

    def test_mixed_series_roundtrip(self):
        frow = c.gate(c.summarize(S2, W1, {"classes": stats("s2_scl_full.json"), "indices": stats("s2_index.json")}),
                      0.9, 0.9)
        mrow = c.gate(c.summarize(self.S2M, self.zone(), self.raw()), 0.9, 0.9)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.csv")
            c.write_series([frow, mrow], p)
            back = c.read_series(p)
        self.assertIsNone(back[0]["water_share"])
        self.assertIsNone(back[0]["fill_share"])
        self.assertIsInstance(back[1]["water_share"], float)
        self.assertIsInstance(back[1]["fill_share"], float)
        self.assertIsNone(back[1]["ndvi_lt06"])

    def test_marsh_landsat_refused(self):
        with tempfile.TemporaryDirectory() as d:
            z = os.path.join(d, "z.geojson")
            with open(z, "w") as fh:
                json.dump({"type": "FeatureCollection", "features": [
                    {"type": "Feature", "properties": {"name": "M1", "type": "marsh"},
                     "geometry": fx("marsh_zone.json")["geometry"]}]}, fh)
            err = io.StringIO()
            with mock.patch.object(c, "search_scenes", side_effect=AssertionError("network")), \
                    contextlib.redirect_stderr(err):
                rc = c.main(["series", "--zones", z, "--from", "2025-01-01", "--collection", "landsat",
                             "--out", os.path.join(d, "s.csv")])
        self.assertEqual(rc, 3)
        self.assertIn("marsh zones need --collection s2", err.getvalue())


if __name__ == "__main__":
    unittest.main()
